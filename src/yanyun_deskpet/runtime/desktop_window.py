"""Adapted from PetGen's desktop_window.py. See LICENSES/PetGen-MIT.txt."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QBitmap, QIcon, QImage, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from ..packages.petgen_manifest import FrameAtlas, PetManifest
from .animation import AnimationScheduler, frame_interval_ms

CORNER_MARGIN = 24


class PetWindow(QWidget):
    def __init__(self, manifest: PetManifest, atlas: FrameAtlas) -> None:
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

        self._scheduler = AnimationScheduler(manifest.animations)
        self._frame_size = manifest.frame.width, manifest.frame.height
        self._frames: dict[int, QImage] = {}
        indices = {index for animation in manifest.animations.values() for index in animation.frames}
        for index in indices:
            image = atlas.crop(index)
            self._frames[index] = QImage(
                image.tobytes(), image.width, image.height, image.width * 4,
                QImage.Format.Format_RGBA8888,
            ).copy()

        self._positioned = False
        self._drag_offset: QPoint | None = None
        self._dragging = False
        self._scale = 1.0
        self.setFixedSize(*self._frame_size)
        self._update_scale_frames()
        self.setWindowIcon(QIcon(self._pixmaps[self._scheduler.current_index()]))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance_animation)

    def _update_scale_frames(self) -> None:
        self._pixmaps = {}
        self._masks = {}
        for index, image in self._frames.items():
            scaled = image.scaled(
                self.size(), Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._pixmaps[index] = QPixmap.fromImage(scaled)
            self._masks[index] = QRegion(QBitmap.fromImage(scaled.createAlphaMask()))
        self._refresh()

    def _refresh(self) -> None:
        self.setMask(self._masks[self._scheduler.current_index()])
        self.update()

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
            available = self.screen().availableGeometry()
            self.move(
                max(available.left(), available.right() + 1 - self.width() - CORNER_MARGIN),
                max(available.top(), available.bottom() + 1 - self.height() - CORNER_MARGIN),
            )
        self._timer.start(frame_interval_ms(self._scheduler.current_fps))

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._timer.stop()
        self._drag_offset = None
        self._dragging = False
        super().hideEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        with QPainter(self) as painter:
            painter.drawPixmap(self.rect(), self._pixmaps[self._scheduler.current_index()])

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        self._dragging = False
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._drag_offset is None or not event.buttons() & Qt.MouseButton.LeftButton:
            super().mouseMoveEvent(event)
            return
        target = event.globalPosition().toPoint() - self._drag_offset
        distance = (target - self.frameGeometry().topLeft()).manhattanLength()
        if self._dragging or distance >= QApplication.startDragDistance():
            self._dragging = True
            self.move(target)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        self._drag_offset = None
        self._dragging = False
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt naming
        delta = event.angleDelta().y()
        if not delta:
            super().wheelEvent(event)
            return
        factor = 1.12 if delta > 0 else 1 / 1.12
        scale = min(3.0, max(0.5, self._scale * factor))
        if scale != self._scale:
            self._scale = scale
            corner = self.frameGeometry().bottomRight()
            width, height = (max(1, round(length * scale)) for length in self._frame_size)
            self.setFixedSize(width, height)
            self.move(corner.x() - width + 1, corner.y() - height + 1)
            self._update_scale_frames()
        event.accept()
