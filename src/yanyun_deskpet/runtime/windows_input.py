"""Receive opt-in key transitions through Windows Raw Input."""

from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as win
from collections.abc import Callable

from PySide6.QtCore import QAbstractNativeEventFilter

from .session import PressTracker

WM_INPUT = 0x00FF
WM_INPUT_DEVICE_CHANGE = 0x00FE
WM_WTSSESSION_CHANGE = 0x02B1
WTS_SESSION_LOCK, WTS_SESSION_UNLOCK = 7, 8
GIDC_REMOVAL = 2
RIDEV_REMOVE, RIDEV_INPUTSINK, RIDEV_DEVNOTIFY = 0x0001, 0x0100, 0x2000
RID_INPUT, RIM_TYPEKEYBOARD = 0x10000003, 1
RI_KEY_BREAK, RI_KEY_EXTENDED = 1, 0x06
VK_PAUSE = 0x13
UINT_ERROR = 0xFFFFFFFF


class _Device(ct.Structure):
    _fields_ = [("page", win.USHORT), ("usage", win.USHORT), ("flags", win.DWORD), ("target", win.HWND)]


class _Header(ct.Structure):
    _fields_ = [("kind", win.DWORD), ("size", win.DWORD), ("device", win.HANDLE), ("parameter", win.WPARAM)]


class _Key(ct.Structure):
    _fields_ = [("scan", win.USHORT), ("flags", win.USHORT), ("reserved", win.USHORT),
                ("virtual_key", win.USHORT), ("message", win.UINT), ("extra", win.ULONG)]


def _key_transition(packet: bytes) -> tuple[int, int, bool, bool] | None:
    header_size = ct.sizeof(_Header)
    if len(packet) < header_size + ct.sizeof(_Key):
        return None
    header = _Header.from_buffer_copy(packet)
    if header.kind != RIM_TYPEKEYBOARD:
        return None
    key = _Key.from_buffer_copy(packet, header_size)
    if key.scan == 0xFF or not 0 < key.virtual_key < 0xFF:
        return None
    identity = (key.scan or (0x100 | key.virtual_key)) | (key.flags & RI_KEY_EXTENDED) << 9
    return header.device or 0, identity, bool(key.flags & RI_KEY_BREAK), key.virtual_key == VK_PAUSE


class WindowsKeyboard(QAbstractNativeEventFilter):
    def __init__(self, window_id: int, on_press: Callable[[], None], on_clear: Callable[[], None]) -> None:
        super().__init__()
        self._window_id = window_id
        self._on_press = on_press
        self._on_clear = on_clear
        self._keys = PressTracker()
        self._enabled = self._registered = self._locked = False
        self._user32 = ct.WinDLL("user32", use_last_error=True)
        self._register = self._user32.RegisterRawInputDevices
        self._register.argtypes = [ct.POINTER(_Device), win.UINT, win.UINT]
        self._register.restype = win.BOOL
        self._read = self._user32.GetRawInputData
        self._read.argtypes = [win.HANDLE, win.UINT, win.LPVOID, ct.POINTER(win.UINT), win.UINT]
        self._read.restype = win.UINT

        self._wts = ct.WinDLL("wtsapi32", use_last_error=True)
        self._wts.WTSRegisterSessionNotification.argtypes = [win.HWND, win.DWORD]
        self._wts.WTSRegisterSessionNotification.restype = win.BOOL
        self._wts.WTSUnRegisterSessionNotification.argtypes = [win.HWND]
        self._wts.WTSUnRegisterSessionNotification.restype = win.BOOL
        self._tracking_lock = self._wts.WTSRegisterSessionNotification(self._window_id, 0)

    def set_enabled(self, enabled: bool) -> bool:
        if enabled == self._registered:
            self._enabled = enabled
            return True
        self._keys.clear()
        self._on_clear()
        flags = RIDEV_INPUTSINK | RIDEV_DEVNOTIFY if enabled else RIDEV_REMOVE
        device = _Device(1, 6, flags, self._window_id if enabled else None)
        success = bool(self._register(ct.byref(device), 1, ct.sizeof(device)))
        if success:
            self._registered = enabled
        self._enabled = enabled and success
        return success

    def close(self) -> None:
        self.set_enabled(False)
        if self._tracking_lock:
            self._wts.WTSUnRegisterSessionNotification(self._window_id)
            self._tracking_lock = False

    def nativeEventFilter(self, event_type, message):  # noqa: N802 - Qt naming
        if event_type not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            return False, 0
        address = int(message)
        if not address:
            return False, 0
        msg = win.MSG.from_address(address)
        if msg.hWnd != self._window_id:
            return False, 0
        if msg.message == WM_INPUT and self._enabled and not self._locked:
            self._read_key(msg.lParam)
        elif msg.message == WM_INPUT_DEVICE_CHANGE and msg.wParam == GIDC_REMOVAL:
            self._keys.remove_device(ct.c_void_p(msg.lParam).value or 0)
        elif msg.message == WM_WTSSESSION_CHANGE and msg.wParam in (WTS_SESSION_LOCK, WTS_SESSION_UNLOCK):
            self._locked = msg.wParam == WTS_SESSION_LOCK
            self._keys.clear()
            self._on_clear()
        return False, 0

    def _read_key(self, handle: int) -> None:
        header_size = ct.sizeof(_Header)
        size = win.UINT()
        first = self._read(handle, RID_INPUT, None, ct.byref(size), header_size)
        if first == UINT_ERROR or not header_size + ct.sizeof(_Key) <= size.value <= 1024:
            return
        packet = ct.create_string_buffer(size.value)
        read = self._read(handle, RID_INPUT, packet, ct.byref(size), header_size)
        if not header_size + ct.sizeof(_Key) <= read <= len(packet):
            return
        transition = _key_transition(packet.raw[:read])
        if transition is None:
            return
        device, identity, released, momentary = transition
        if self._keys.accept(device, identity, released, momentary=momentary):
            self._on_press()
