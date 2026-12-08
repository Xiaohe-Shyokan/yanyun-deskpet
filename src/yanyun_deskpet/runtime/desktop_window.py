"""Adapted from PetGen's desktop_window.py. See LICENSES/PetGen-MIT.txt."""

from __future__ import annotations

from collections import OrderedDict
from time import monotonic

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBitmap, QCursor, QIcon, QImage, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from ..packages.character_import import KEY_CLIPS
from ..packages.petgen_manifest import FrameAtlas, PetManifest
from .animation import AnimationScheduler, active_scene, motion_fallbacks, press_clip, work_idle_due
from .scene import BOOK_TURN_SECONDS, PROPS, draw_prop, tint_frame
from .session import OUTFITS, Preferences

CORNER_MARGIN = 24
ROW_HEIGHT = 29
ROW_GAP = 7
CONTROL_GAP = 6
CACHED_FRAMES = 16
SCENE_CLIPS = {"study": "reading", "work": "typing_ready"}


class PetWindow(QWidget):
    menu_requested = Signal()
    visibility_changed = Signal(bool)

    def __init__(self, manifest: PetManifest, atlas: FrameAtlas, preferences: Preferences, *, builtin: bool = True) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setWindowTitle(manifest.display_name)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose)
        self.setMouseTracking(True)

        self._preferences = preferences
        self._cache: OrderedDict[int, tuple[QPixmap, QRegion]] = OrderedDict()
        self._sprite = QRect()
        self._body = QRegion()
        self._hovered = self._menu_open = False
        self._positioned = False
        self._drag_offset: QPoint | None = None
        self._dragging = False
        self._resting = False
        self._scene = ""
        self._animation = ""
        self._reading_seconds = preferences.reading_seconds
        self._scene_started = monotonic()
        self._selected_mode = preferences.mode
        self._keyboard_enabled = preferences.keyboard_enabled
        self._last_work_input = self._scene_started
        self._next_page_at = self._scene_started + self._reading_seconds
        self._typing_until = 0.0
        self._hand = 1
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._advance_animation)
        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(40)
        self._hover_timer.timeout.connect(self._sync_hover)

        self._status = QLabel("今日按键 0", self)
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._status.setStyleSheet("""
            QLabel { color: #30231e; background: #fffaf2;
                     border: 1px solid #cdb8a8; border-radius: 13px; }
        """)
        self._status_width = self._status.fontMetrics().horizontalAdvance("今日按键 999,999,999") + 20

        self._menu_button = QPushButton("⋯ 菜单", self)
        self._menu_button.setAccessibleName("打开桌宠快捷菜单")
        self._menu_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._menu_button.setStyleSheet("""
            QPushButton { color: #39271d; background: #f8eadc;
                          border: 1px solid #cdb8a8; border-radius: 7px; padding: 3px 8px; }
            QPushButton:hover { background: #f8dac3; }
            QPushButton:pressed { background: #efbb9c; }
        """)
        self._menu_button.hide()
        self._menu_button.clicked.connect(lambda: self.menu_requested.emit())
        self._button_width = self._menu_button.sizeHint().width()
        self.set_character(manifest, atlas, builtin=builtin)

    def set_character(self, manifest: PetManifest, atlas: FrameAtlas, *, builtin: bool) -> None:
        corner = self.frameGeometry().bottomRight()
        self._atlas = atlas
        self._builtin = builtin
        animations, self._fallback_frames = motion_fallbacks(manifest.animations, atlas, manifest.frame.frame_count)
        self._scheduler = AnimationScheduler(animations)
        self._frame_size = QSize(manifest.frame.width, manifest.frame.height)
        self._hue = OUTFITS[self._preferences.outfit][1] if builtin else 0
        self._scene = ""
        self.setWindowTitle(manifest.display_name)
        self._update_scale_frames()
        self._update_scene(monotonic())
        if self._positioned:
            self._place_at_corner(corner)
        self.setWindowIcon(QIcon(self._cached_frame(self._scheduler.current_index())[0]))

    def has_animation(self, name: str) -> bool:
        return self._scheduler.has_clip(name)

    def apply_preferences(self) -> None:
        now = monotonic()
        hue = OUTFITS[self._preferences.outfit][1] if self._builtin else 0
        if self._hue != hue:
            self._hue = hue
            self._cache.clear()
            self._refresh()
        if self._reading_seconds != self._preferences.reading_seconds:
            self._reading_seconds = self._preferences.reading_seconds
            self._scene_started = now
            self._next_page_at = now + self._reading_seconds
        self._update_scene(now)

    def set_status(self, text: str) -> None:
        if text != self._status.text():
            self._status.setText(text)

    def set_resting(self, resting: bool) -> None:
        if resting != self._resting:
            self._resting = resting
            now = monotonic()
            if not resting:
                self._last_work_input = now
            self._update_scene(now)

    def react_to_key(self) -> None:
        if self._preferences.mode != "work" or self._resting or self._dragging:
            return
        now = monotonic()
        self._last_work_input = now
        self._update_scene(now)
        self._hand *= -1
        self._typing_until = now + 0.16
        clip = press_clip(self._scheduler, self._hand)
        if clip is not None and self._scheduler.name != clip:
            self._play_clip(clip)
        self.update()

    def clear_key_feedback(self) -> None:
        self._typing_until = 0.0
        if self._scene == "work":
            if self._scheduler.name in KEY_CLIPS:
                self._play_clip("typing_ready")
            self.update()

    def update_motion(self) -> None:
        if not self.isVisible():
            return
        now = monotonic()
        self._update_scene(now)
        if (self._scene == "study" and self._scheduler.name == "reading"
                and self._scheduler.has_clip("page_turn") and now >= self._next_page_at):
            self._play_clip("page_turn")
        if self._typing_until and now >= self._typing_until:
            self._typing_until = 0.0
            self.update()

    def resize_pet(self, scale: float) -> None:
        scale = min(3.0, max(0.5, scale))
        if scale != self._preferences.scale:
            self._preferences.scale = scale
            corner = self.frameGeometry().bottomRight()
            self._update_scale_frames()
            self._place_at_corner(corner)

    def _place_at_corner(self, corner: QPoint) -> None:
        point = QPoint(corner.x() - self.width() + 1, corner.y() - self.height() + 1)
        self.move(self._fit_position(point, self.size(), self.screen().availableGeometry()))

    def _update_scene(self, now: float) -> None:
        prefs = self._preferences
        if prefs.mode != self._selected_mode or prefs.keyboard_enabled != self._keyboard_enabled:
            self._selected_mode = prefs.mode
            self._keyboard_enabled = prefs.keyboard_enabled
            self._last_work_input = now
        idle = work_idle_due(now, self._last_work_input, prefs.work_idle_seconds, prefs.keyboard_enabled)
        scene = active_scene(prefs.mode, dragging=self._dragging, resting=self._resting, idle_after_work=idle)
        animation = SCENE_CLIPS.get(scene, scene)
        preferred = {"idle": prefs.pose if self._builtin else prefs.character_pose,
                     "dragging": prefs.drag_pose}.get(scene)
        if preferred is not None and self._scheduler.has_clip(preferred):
            animation = preferred
        if scene != self._scene or animation != self._animation:
            self._scene, self._animation = scene, animation
            self._scene_started = now
            self._next_page_at = now + self._reading_seconds
            self._typing_until = 0.0
            self._play_clip(animation)

    def _play_clip(self, animation: str) -> None:
        self._scheduler.play(animation)
        if self._timer.isActive():
            self._timer.start(self._scheduler.interval_ms)
        self._refresh()

    def set_menu_open(self, is_open: bool) -> None:
        if self._menu_open == is_open:
            return
        self._menu_open = is_open
        cursor_in_area = self._hover_area().contains(self.mapFromGlobal(QCursor.pos()))
        self._set_hovered(not is_open and self.isVisible() and cursor_in_area)
        self._update_mask()

    def menu_position(self, size: QSize) -> QPoint:
        button = self._menu_button.geometry()
        bottom = self.mapToGlobal(button.bottomLeft())
        top = self.mapToGlobal(button.topLeft())
        area = self.screen().availableGeometry()
        y = bottom.y() + CONTROL_GAP
        if y + size.height() > area.bottom() + 1:
            y = top.y() - size.height() - CONTROL_GAP
        return self._fit_position(QPoint(bottom.x(), y), size, area)

    def _update_scale_frames(self) -> None:
        scale = self._preferences.scale
        sprite_size = QSize(max(1, round(self._frame_size.width() * scale)),
                            max(1, round(self._frame_size.height() * scale)))
        dock = self._status_width + 2 * (CONTROL_GAP + self._button_width)
        width = max(sprite_size.width(), dock)
        self._sprite = QRect(QPoint((width - sprite_size.width()) // 2, 0), sprite_size)
        status_x = (width - self._status_width) // 2
        row_y = sprite_size.height() + ROW_GAP
        self.setFixedSize(width, row_y + ROW_HEIGHT)
        self._status.setGeometry(status_x, row_y, self._status_width, ROW_HEIGHT)
        self._menu_button.setGeometry(status_x + self._status_width + CONTROL_GAP, row_y,
                                      self._button_width, ROW_HEIGHT)
        self._cache.clear()
        self._refresh()

    def _cached_frame(self, index: int) -> tuple[QPixmap, QRegion]:
        cached = self._cache.get(index)
        if cached is not None:
            self._cache.move_to_end(index)
            return cached
        source = self._fallback_frames.get(index)
        frame = tint_frame(self._atlas.crop(index) if source is None else source, self._hue)
        pixels = frame.tobytes()
        rgba = QImage(pixels, frame.width, frame.height, frame.width * 4, QImage.Format.Format_RGBA8888)
        scaled = rgba.scaled(self._sprite.size(), Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        asset = QPixmap.fromImage(scaled), QRegion(QBitmap.fromImage(scaled.createAlphaMask()))
        self._cache[index] = asset
        if len(self._cache) > CACHED_FRAMES:
            self._cache.popitem(last=False)
        return asset

    def _prop_bounds(self) -> QRectF | None:
        if not self._builtin and (self._scene == "work"
                                  or self._scheduler.has_clip(SCENE_CLIPS.get(self._scene, self._scene))):
            return None
        return PROPS.get(self._scene)

    def _refresh(self) -> None:
        _, mask = self._cached_frame(self._scheduler.current_index())
        self._body = mask.translated(self._sprite.topLeft())
        prop = self._prop_bounds()
        if prop is not None:
            sx, sy = self._sprite.width() / 144, self._sprite.height() / 144
            rect = QRectF(self._sprite.x() + prop.x() * sx, self._sprite.y() + prop.y() * sy,
                          prop.width() * sx, prop.height() * sy)
            self._body = self._body.united(QRegion(rect.toAlignedRect()))
        self._update_mask()
        self.update()

    def _update_mask(self) -> None:
        show_button = (self._hovered or self._menu_open) and not self._dragging
        button_is_visible = not self._menu_button.isHidden()
        if button_is_visible != show_button:
            self._menu_button.setVisible(show_button)
        mask = self._body.united(QRegion(self._status.geometry()))
        if show_button:
            mask = mask.united(QRegion(self._menu_button.geometry()))
        if mask != self.mask():
            self.setMask(mask)

    def _hover_area(self) -> QRect:
        # The hover path stays virtual, so clicks in the transparent gap still reach the desktop.
        return self._body.boundingRect().united(self._status.geometry()).united(self._menu_button.geometry())

    def _set_hovered(self, hovered: bool) -> None:
        if hovered != self._hovered:
            self._hovered = hovered
            if hovered:
                self._hover_timer.start()
            else:
                self._hover_timer.stop()
            self._update_mask()

    def _sync_hover(self) -> None:
        if not self._hover_area().contains(self.mapFromGlobal(QCursor.pos())):
            self._set_hovered(False)

    def _consider_hover(self, point: QPoint) -> None:
        if not self._dragging and not self._menu_open and self._body.contains(point):
            self._set_hovered(True)

    @staticmethod
    def _fit_position(point: QPoint, size: QSize, area: QRect) -> QPoint:
        return QPoint(max(area.left(), min(point.x(), area.right() + 1 - size.width())),
                      max(area.top(), min(point.y(), area.bottom() + 1 - size.height())))

    def _restore_position(self) -> None:
        if self._preferences.position is not None:
            point = QPoint(*self._preferences.position)
            screen = QApplication.screenAt(point + self.rect().center())
            if screen is not None:
                self.move(self._fit_position(point, self.size(), screen.availableGeometry()))
                return
        area = self.screen().availableGeometry()
        point = QPoint(area.right() + 1 - self.width() - CORNER_MARGIN,
                       area.bottom() + 1 - self.height() - CORNER_MARGIN)
        self.move(self._fit_position(point, self.size(), area))

    def _advance_animation(self) -> None:
        previous = self._scheduler.name
        self._scheduler.advance()
        if previous == "page_turn" and self._scheduler.name != previous:
            self._next_page_at = monotonic() + self._reading_seconds
        interval = self._scheduler.interval_ms
        if interval != self._timer.interval():
            self._timer.setInterval(interval)
        self._refresh()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        if not self._positioned:
            self._positioned = True
            self._restore_position()
        now = monotonic()
        self._last_work_input = now
        self._scene_started = now
        self._next_page_at = now + self._reading_seconds
        self._update_scene(now)
        self._timer.start(self._scheduler.interval_ms)
        self.visibility_changed.emit(True)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._timer.stop()
        self._drag_offset = None
        self._dragging = False
        self._menu_open = False
        self._set_hovered(False)
        self._scene = ""
        self._update_scene(monotonic())
        self._update_mask()
        super().hideEvent(event)
        self.visibility_changed.emit(False)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        with QPainter(self) as painter:
            picture, _ = self._cached_frame(self._scheduler.current_index())
            has_prop = self._prop_bounds() is not None
            if has_prop and self._scene == "rest":
                self._draw_prop(painter)
            painter.drawPixmap(self._sprite.topLeft(), picture)
            if has_prop and self._scene in ("study", "work"):
                self._draw_prop(painter)

    def _draw_prop(self, painter: QPainter) -> None:
        now = monotonic()
        elapsed = now - self._scene_started
        cycle = elapsed % self._reading_seconds
        turn = cycle / BOOK_TURN_SECONDS if elapsed >= self._reading_seconds and cycle < BOOK_TURN_SECONDS else 0.0
        hand = self._hand if now < self._typing_until else 0
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self._sprite.topLeft())
        painter.scale(self._sprite.width() / 144, self._sprite.height() / 144)
        draw_prop(painter, self._scene, turn, hand)
        painter.restore()

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._consider_hover(event.position().toPoint())
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._hovered:
            self._sync_hover()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() != Qt.MouseButton.LeftButton or not self._body.contains(event.position().toPoint()):
            super().mousePressEvent(event)
            return
        self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        self._dragging = False
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._drag_offset is None or not event.buttons() & Qt.MouseButton.LeftButton:
            self._consider_hover(event.position().toPoint())
            super().mouseMoveEvent(event)
            return
        target = event.globalPosition().toPoint() - self._drag_offset
        distance = (target - self.frameGeometry().topLeft()).manhattanLength()
        if not self._dragging and distance >= QApplication.startDragDistance():
            self._dragging = True
            self._set_hovered(False)
            self._update_scene(monotonic())
        if self._dragging:
            self.move(target)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        self._drag_offset = None
        if self._dragging:
            screen = QApplication.screenAt(event.globalPosition().toPoint()) or self.screen()
            self.move(self._fit_position(self.pos(), self.size(), screen.availableGeometry()))
        self._dragging = False
        self._update_scene(monotonic())
        self._consider_hover(self.mapFromGlobal(event.globalPosition().toPoint()))
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt naming
        delta = event.angleDelta().y()
        if not delta or not self._body.contains(event.position().toPoint()):
            super().wheelEvent(event)
            return
        factor = 1.12 if delta > 0 else 1 / 1.12
        self.resize_pet(self._preferences.scale * factor)
        event.accept()
