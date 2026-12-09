from datetime import date
from pathlib import Path
import sys
from time import time

from PySide6.QtCore import QLockFile, QSettings, QStandardPaths, QTimer
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QMessageBox, QSystemTrayIcon

from ..packages.character_import import DRAG_CHOICES, IDLE_CHOICES, CharacterImportError, CharacterLibrary, PreparedCharacter
from ..packages.petgen_manifest import FrameAtlas, PetManifest
from .character_dialog import CharacterDialog
from .character_manager import CharacterManager
from .desktop_window import PetWindow
from .session import MODES, OUTFITS, POSES, Session, status_text
from .settings_dialog import SettingsDialog
from .windows_input import WindowsKeyboard


class DeskPet:
    def __init__(self, app: QApplication, manifest: PetManifest, atlas: FrameAtlas, library: CharacterLibrary) -> None:
        self.app = app
        self.store = QSettings()
        self.stored_state = self.store.value("session", "", type=str)
        self.state = Session.load(self.stored_state, date.today(), time())
        self.preferences = self.state.preferences
        self.library = library
        self.builtin_character = manifest, atlas
        if self.preferences.character_id is not None:
            try:
                manifest, atlas = self.library.load(self.preferences.character_id)
            except CharacterImportError:
                self.preferences.character_id = None
        self.window = PetWindow(manifest, atlas, self.preferences, builtin=self.preferences.character_id is None)
        self.dialog: SettingsDialog | None = None
        self.character_dialog: CharacterDialog | None = None
        self.keyboard: WindowsKeyboard | None = None
        self.tray: QSystemTrayIcon | None = None
        self.show_action = None
        self.phase: str | None = None

        if sys.platform == "win32" and app.platformName() == "windows":
            try:
                self.keyboard = WindowsKeyboard(int(self.window.winId()), self._key_pressed,
                                                self.window.clear_key_feedback)
            except OSError:
                pass
            if self.keyboard is not None:
                app.installNativeEventFilter(self.keyboard)

        self.menu = QMenu(self.window)
        self.menu.setStyleSheet("""
            QMenu { color: #352821; background: #fffaf3; border: 1px solid #d4c1b0; padding: 4px; }
            QMenu::item { padding: 6px 23px 6px 21px; }
            QMenu::item:selected { background: #f7e1d1; color: #352821; }
            QMenu::item:disabled { color: #7e6f66; }
        """)
        self._add_choices("陪伴模式", MODES, "mode")
        self.outfit_menu = self._add_choices("更换外观", {key: label for key, (label, _) in OUTFITS.items()}, "outfit")
        self.pose_menu = self.menu.addMenu("待机姿态")
        self.pose_menu.aboutToShow.connect(self._list_idle_poses)
        self.drag_menu = self.menu.addMenu("拖动姿态")
        self.drag_menu.aboutToShow.connect(self._list_drag_poses)
        self.character_menu = self.menu.addMenu("切换角色")
        self.character_menu.aboutToShow.connect(self._list_characters)
        self._list_characters()
        self.menu.addAction("角色管理…", self._open_character_manager)
        self.menu.addAction("角色素材导入…", self._open_character_dialog)
        self._sync_character_actions()
        self.menu.addSeparator()
        self.timer_action = self.menu.addAction("开始番茄钟", self._toggle_timer)
        self.keys_action = self.menu.addAction("开启按键统计", self._toggle_keyboard)
        self.keys_action.setEnabled(self.keyboard is not None)
        self.menu.addAction("设置…", self._open_settings)
        size_menu = self.menu.addMenu("桌宠大小")
        size_menu.addAction("缩小", lambda: self.window.resize_pet(self.preferences.scale / 1.12))
        size_menu.addAction("放大", lambda: self.window.resize_pet(self.preferences.scale * 1.12))
        size_menu.addAction("恢复默认大小", lambda: self.window.resize_pet(1.0))
        self.menu.addSeparator()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.show_action = self.menu.addAction("显示桌宠")
            self.show_action.setCheckable(True)
            self.show_action.setChecked(True)
            self.show_action.triggered.connect(self.window.setVisible)
            self.tray = QSystemTrayIcon(self.window.windowIcon(), self.window)
            self.tray.setToolTip(app.applicationDisplayName())
            self.tray.setContextMenu(self.menu)
            self.tray.show()
        self.menu.addAction("退出", app.quit)
        self.menu.aboutToHide.connect(lambda: self.window.set_menu_open(False))
        self.window.menu_requested.connect(self._open_menu)
        self.window.visibility_changed.connect(self._visibility_changed)

        self.display_timer = QTimer(self.window)
        self.display_timer.timeout.connect(self._update_display)
        self.display_timer.start(250)
        self.save_timer = QTimer(self.window)
        self.save_timer.timeout.connect(self.save)
        self.save_timer.start(5000)
        self._update_display()
        self._sync_keyboard()

    def _add_choices(self, title: str, choices: dict[str, str], field: str) -> QMenu:
        submenu = self.menu.addMenu(title)
        group = QActionGroup(submenu)
        group.setExclusive(True)
        selected = getattr(self.preferences, field)
        for value, label in choices.items():
            action = submenu.addAction(label)
            action.setCheckable(True)
            action.setData(value)
            group.addAction(action)
            action.setChecked(value == selected)
        group.triggered.connect(lambda action: self._choose(field, action.data()))
        return submenu

    def _choose(self, field: str, value: str) -> None:
        setattr(self.preferences, field, value)
        self.window.apply_preferences()
        self.save()

    def _open_menu(self) -> None:
        if self.menu.isVisible():
            self.menu.close()
            return
        self.window.set_menu_open(True)
        self.menu.popup(self.window.menu_position(self.menu.sizeHint()))

    def _list_characters(self) -> None:
        self.character_menu.clear()
        entries = [(None, "内置灯笼"), *self.library.entries()]
        for identifier, name in entries:
            action = self.character_menu.addAction(name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(identifier == self.preferences.character_id)
            action.triggered.connect(lambda _checked=False, key=identifier: self._choose_character(key))

    def _choose_character(self, identifier: str | None) -> None:
        try:
            self._activate_character(identifier)
        except CharacterImportError as error:
            QMessageBox.warning(self.window, "无法切换角色", str(error))

    def _activate_character(self, identifier: str | None) -> None:
        if identifier != self.preferences.character_id:
            if identifier is None:
                manifest, atlas = self.builtin_character
            else:
                manifest, atlas = self.library.load(identifier)
            self.window.set_character(manifest, atlas, builtin=identifier is None)
            self.preferences.character_id = identifier
            self._sync_character_actions()
            if self.tray is not None:
                self.tray.setIcon(self.window.windowIcon())
        self.window.show()
        self.save()

    def _sync_character_actions(self) -> None:
        self.outfit_menu.setEnabled(self.preferences.character_id is None)

    def _list_idle_poses(self) -> None:
        if self.preferences.character_id is None:
            self._list_motion_choices(self.pose_menu, POSES, "pose")
        else:
            available = {key: label for key, label in IDLE_CHOICES.items() if self.window.has_animation(key)}
            self._list_motion_choices(self.pose_menu, available, "character_pose")

    def _list_drag_poses(self) -> None:
        available = {key: label for key, label in DRAG_CHOICES.items() if self.window.has_animation(key)}
        self._list_motion_choices(self.drag_menu, available, "drag_pose")

    def _list_motion_choices(self, menu: QMenu, choices: dict[str, str], field: str) -> None:
        menu.clear()
        selected = getattr(self.preferences, field)
        if selected not in choices:
            selected = next(iter(choices), None)
        for key, label in choices.items():
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(key == selected)
            action.triggered.connect(lambda _checked=False, value=key: self._choose(field, value))

    def _open_character_dialog(self) -> None:
        if self.character_dialog is None:
            self.character_dialog = CharacterDialog(self.window, self._publish_character)
            self.character_dialog.finished.connect(self._close_character_dialog)
        self.character_dialog.show()
        self.character_dialog.raise_()
        self.character_dialog.activateWindow()

    def _open_character_manager(self) -> None:
        dialog = CharacterManager(self.window, self.library, self.preferences.character_id, self._activate_character)
        dialog.exec()
        dialog.deleteLater()
        self._list_characters()

    def _publish_character(self, prepared: PreparedCharacter) -> None:
        self._activate_character(self.library.publish(prepared))

    def _close_character_dialog(self, _result: int) -> None:
        dialog = self.character_dialog
        self.character_dialog = None
        if dialog is not None:
            dialog.deleteLater()

    def _open_settings(self) -> None:
        if self.dialog is None:
            self.dialog = SettingsDialog(self.window, self.preferences, self.keyboard is not None)
            self.dialog.set_counts(self.state.counts)
            self.dialog.finished.connect(self._close_settings)
            self.dialog.reset_statistics.connect(self._reset_counts)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def _close_settings(self, result: int) -> None:
        dialog = self.dialog
        self.dialog = None
        if dialog is None:
            return
        if result == QDialog.DialogCode.Accepted.value:
            dialog.apply_to(self.preferences)
            self.window.apply_preferences()
            self._sync_keyboard()
            self.save()
        dialog.deleteLater()

    def _reset_counts(self) -> None:
        self.state.counts.reset(date.today())
        self._update_display()
        self.save()

    def _toggle_timer(self) -> None:
        timer = self.state.timer
        now = time()
        if timer.current(now) is None:
            timer.start(now, self.preferences.focus_minutes, self.preferences.rest_minutes)
        else:
            timer.stop()
        self._update_display()
        self.save()

    def _toggle_keyboard(self) -> None:
        self.preferences.keyboard_enabled = not self.preferences.keyboard_enabled
        self._sync_keyboard()
        self.save()

    def _sync_keyboard(self) -> None:
        enabled = self.preferences.keyboard_enabled and self.window.isVisible()
        if self.keyboard is not None and not self.keyboard.set_enabled(enabled) and enabled:
            self.preferences.keyboard_enabled = False
            if self.tray is not None:
                self.tray.showMessage("燕云桌宠", "Windows 未能启用按键统计，请从菜单重试。")
        label = "暂停按键统计" if self.preferences.keyboard_enabled else "开启按键统计"
        self.keys_action.setText(label if self.keyboard is not None else "按键统计不可用")

    def _key_pressed(self) -> None:
        self.state.counts.record(date.today())
        self.window.react_to_key()

    def _visibility_changed(self, visible: bool) -> None:
        if self.show_action is not None:
            self.show_action.setChecked(visible)
        self._sync_keyboard()

    def _update_display(self) -> None:
        counts = self.state.counts
        counts.roll_to(date.today())
        timing = self.state.timer.current(time())
        phase = timing[0] if timing is not None else None
        if phase != self.phase:
            if phase == "rest" and self.phase == "focus":
                if self.tray is not None:
                    self.tray.showMessage("番茄钟", "专注结束，可以休息了。")
                else:
                    self.app.beep()
            self.phase = phase
            self.window.set_resting(phase == "rest")
            self.timer_action.setText("开始番茄钟" if phase is None else "结束番茄钟")
        if phase is None and self.state.timer.rest_until:
            self.state.timer.stop()
        self.window.set_status(status_text(counts, timing))
        self.window.update_motion()
        if self.dialog is not None and self.dialog.isVisible():
            self.dialog.set_counts(counts)

    def save(self) -> None:
        self.preferences.position = self.window.x(), self.window.y()
        snapshot = self.state.dump()
        if snapshot != self.stored_state:
            self.store.setValue("session", snapshot)
            self.store.sync()
            if self.store.status() == QSettings.Status.NoError:
                self.stored_state = snapshot

    def close(self) -> None:
        if self.keyboard is not None:
            self.keyboard.close()
            self.app.removeNativeEventFilter(self.keyboard)
        if self.tray is not None:
            self.tray.hide()
        self.save()


def run(manifest: PetManifest, atlas: FrameAtlas) -> int:
    app = QApplication.instance() or QApplication(["yanyun-deskpet"])
    app.setOrganizationName("YanyunDeskpet")
    app.setApplicationName("YanyunDeskpet")
    app.setApplicationDisplayName("燕云桌宠")
    state_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    state_dir.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(state_dir / "runtime.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        return 0
    try:
        pet = DeskPet(app, manifest, atlas, CharacterLibrary(state_dir / "characters"))
        pet.window.show()
        try:
            return app.exec()
        finally:
            pet.close()
    finally:
        lock.unlock()
