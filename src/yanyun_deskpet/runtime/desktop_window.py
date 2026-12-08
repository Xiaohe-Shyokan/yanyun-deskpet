"""Adapted from PetGen's desktop_window.py. See LICENSES/PetGen-MIT.txt."""

from __future__ import annotations

from time import monotonic

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBitmap, QCursor, QIcon, QImage, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from ..packages.petgen_manifest import FrameAtlas, PetManifest
from .animation import AnimationScheduler, frame_interval_ms
from .scene import PROPS, draw_prop, tint_frame
from .session import OUTFITS, Preferences

CORNER_MARGIN = 24
ROW_HEIGHT = 29
ROW_GAP = 7
CONTROL_GAP = 6


class PetWindow(QWidget):
    menu_requested = Signal()
    visibility_changed = Signal(bool)

    def __init__(self, manifest: PetManifest, atlas: FrameAtlas, preferences: Preferences) -> None:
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
        self._scheduler = AnimationScheduler(manifest.animations)
        self._frame_size = QSize(manifest.frame.width, manifest.frame.height)
        indices = {index for animation in manifest.animations.values() for index in animation.frames}
        self._original_frames = {index: atlas.crop(index) for index in indices}
        self._frames: dict[int, QImage] = {}
        self._pixmaps: dict[int, QPixmap] = {}
        self._masks: dict[int, QRegion] = {}
        self._sprite = QRect()
        self._body = QRegion()
        self._hovered = self._menu_open = False
        self._positioned = False
        self._drag_offset: QPoint | None = None
        self._dragging = False
        self._resting = False
        self._scene = ""
        self._animation = ""
        self._outfit = ""
        self._reading_seconds = preferences.reading_seconds
        self._scene_started = monotonic()
        self._typing_until = 0.0
        self._hand = -1
        self._timer = QTimer(self)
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
        self.apply_preferences()
        self.setWindowIcon(QIcon(self._pixmaps[self._scheduler.current_index()]))

    def apply_preferences(self) -> None:
        if self._outfit != self._preferences.outfit:
            self._outfit = self._preferences.outfit
            hue = OUTFITS[self._outfit][1]
            for index, original in self._original_frames.items():
                image = tint_frame(original, hue)
                self._frames[index] = QImage(image.tobytes(), image.width, image.height, image.width * 4,
                                             QImage.Format.Format_RGBA8888).copy()
            self._update_scale_frames()
        if self._reading_seconds != self._preferences.reading_seconds:
            self._reading_seconds = self._preferences.reading_seconds
            self._scene_started = monotonic()
        self._update_scene()

    def set_status(self, text: str) -> None:
        if text != self._status.text():
            self._status.setText(text)

    def set_resting(self, resting: bool) -> None:
        if resting != self._resting:
            self._resting = resting
            self._update_scene()

    def react_to_key(self) -> None:
        if self._scene == "work":
            self._hand *= -1
            self._typing_until = monotonic() + 0.16
            self.update()

    def clear_key_feedback(self) -> None:
        self._typing_until = 0.0
        if self._scene == "work":
            self.update()

    def resize_pet(self, scale: float) -> None:
        scale = min(3.0, max(0.5, scale))
        if scale != self._preferences.scale:
            self._preferences.scale = scale
            corner = self.frameGeometry().bottomRight()
            self._update_scale_frames()
            point = QPoint(corner.x() - self.width() + 1, corner.y() - self.height() + 1)
            self.move(self._fit_position(point, self.size(), self.screen().availableGeometry()))

    def _update_scene(self) -> None:
        scene = "dragging" if self._dragging else "rest" if self._resting else self._preferences.mode
        animation = self._preferences.pose if scene == "idle" else scene
        if scene != self._scene or animation != self._animation:
            self._scene, self._animation = scene, animation
            self._scheduler.play(animation)
            self._scene_started = monotonic()
            self._typing_until = 0.0
            if self._timer.isActive():
                self._timer.setInterval(frame_interval_ms(self._scheduler.current_fps))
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
        for index, image in self._frames.items():
            scaled = image.scaled(
                sprite_size, Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._pixmaps[index] = QPixmap.fromImage(scaled)
            self._masks[index] = QRegion(QBitmap.fromImage(scaled.createAlphaMask()))
        self._refresh()

    def _refresh(self) -> None:
        self._body = self._masks[self._scheduler.current_index()].translated(self._sprite.topLeft())
        prop = PROPS.get(self._scene)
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
        self._scheduler.advance()
        interval = frame_interval_ms(self._scheduler.current_fps)
        if interval != self._timer.interval():
            self._timer.setInterval(interval)
        self._refresh()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        if not self._positioned:
            self._positioned = True
            self._restore_position()
        self._scene_started = monotonic()
        self._timer.start(frame_interval_ms(self._scheduler.current_fps))
        self.visibility_changed.emit(True)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._timer.stop()
        self._drag_offset = None
        self._dragging = False
        self._menu_open = False
        self._set_hovered(False)
        self._update_scene()
        self._update_mask()
        super().hideEvent(event)
        self.visibility_changed.emit(False)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        with QPainter(self) as painter:
            index = self._scheduler.current_index()
            if self._scene == "rest":
                self._draw_prop(painter)
            painter.drawPixmap(self._sprite.topLeft(), self._pixmaps[index])
            if self._scene in ("study", "work"):
                self._draw_prop(painter)

    def _draw_prop(self, painter: QPainter) -> None:
        now = monotonic()
        elapsed = now - self._scene_started
        cycle = elapsed % self._reading_seconds
        turn = cycle / 0.65 if elapsed >= self._reading_seconds and cycle < 0.65 else 0.0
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
            self._update_scene()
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
        self._update_scene()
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
