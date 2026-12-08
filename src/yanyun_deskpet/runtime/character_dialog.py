"""Guide external image generation and preview the resulting local character."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ..packages.character_import import (ACTION_LABELS, IMAGE_EXTENSIONS, CharacterImportError, PreparedCharacter,
                                         find_character_sources, generation_instruction, prepare_character)


class CharacterDialog(QDialog):
    def __init__(self, parent, apply_character: Callable[[PreparedCharacter], None]) -> None:
        super().__init__(parent)
        self.setWindowTitle("角色素材生成与导入")
        self.setMinimumWidth(510)
        self._apply_character = apply_character
        self._prepared: PreparedCharacter | None = None
        self._atlas = None
        self._preview_index = 0
        self._last_folder_name = ""

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._advance_preview)
        self.finished.connect(lambda _result: self._timer.stop())

        layout = QVBoxLayout(self)
        guide = QLabel("把指令发给你常用的 AI 助手，按指南选画风、备图。生成后可一次导入整个素材文件夹。")
        guide.setWordWrap(True)
        layout.addWidget(guide)
        shortcuts = QHBoxLayout()
        copy = QPushButton("复制 AI 助手指令")
        copy.clicked.connect(self._copy_instruction)
        shortcuts.addWidget(copy)
        folder = QPushButton("选择素材文件夹…")
        folder.clicked.connect(self._browse_folder)
        shortcuts.addWidget(folder)
        shortcuts.addStretch()
        layout.addLayout(shortcuts)

        fields = QWidget()
        form = QFormLayout(fields)
        self._name = QLineEdit()
        self._name.setMaxLength(48)
        self._name.setPlaceholderText("留空使用立绘文件名")
        self._name.textChanged.connect(self._invalidate)
        form.addRow("角色名称", self._name)
        self._files: dict[str, QLineEdit] = {}
        for action, name in ACTION_LABELS.items():
            path = QLineEdit()
            path.setClearButtonEnabled(True)
            path.setPlaceholderText("必选" if action == "idle" else "可选")
            path.textChanged.connect(self._invalidate)
            self._files[action] = path
            browse = QPushButton("浏览…")
            browse.clicked.connect(lambda _checked=False, key=action: self._browse(key))
            row = QHBoxLayout()
            row.addWidget(path, 1)
            row.addWidget(browse)
            form.addRow(name, row)
        field_area = QScrollArea()
        field_area.setWidgetResizable(True)
        field_area.setMinimumHeight(202)
        field_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        field_area.setWidget(fields)
        layout.addWidget(field_area, 1)

        checks = QLabel("翻页需搭配阅读素材，连续至少 1 秒且至少 8 帧。左／右手按键需搭配工作坐姿。")
        checks.setWordWrap(True)
        layout.addWidget(checks)

        preview_box = QHBoxLayout()
        self._picture = QLabel("素材预览")
        self._picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._picture.setFixedSize(156, 156)
        self._picture.setStyleSheet("QLabel { background: #f1ece7; color: #473831; border: 1px solid #ddd1c4; }")
        preview_box.addWidget(self._picture)
        controls = QVBoxLayout()
        self._preview_action = QComboBox()
        self._preview_action.setAccessibleName("预览动作")
        self._preview_action.setEnabled(False)
        self._preview_action.currentIndexChanged.connect(self._reset_preview)
        controls.addWidget(self._preview_action)
        self._timing = QLabel()
        controls.addWidget(self._timing)
        self._message = QLabel("选择素材后点击「检查并预览」。")
        self._message.setTextFormat(Qt.TextFormat.PlainText)
        self._message.setWordWrap(True)
        controls.addWidget(self._message)
        controls.addStretch()
        preview_box.addLayout(controls, 1)
        layout.addLayout(preview_box)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.rejected.connect(self.reject)
        check = buttons.addButton("检查并预览", QDialogButtonBox.ButtonRole.ActionRole)
        check.clicked.connect(self._prepare)
        self._apply = buttons.addButton("保存并应用", QDialogButtonBox.ButtonRole.ActionRole)
        self._apply.setEnabled(False)
        self._apply.clicked.connect(self._save)
        layout.addWidget(buttons)

    def _copy_instruction(self) -> None:
        installation = Path(sys.executable).parent if getattr(sys, "frozen", False) else None
        QApplication.clipboard().setText(generation_instruction(installation))
        self._message.setText("已复制。请发送给能读取生成指南的 AI 助手。")

    def _browse_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "选择生成素材所在的文件夹")
        if not selected:
            return
        directory = Path(selected)
        try:
            sources = find_character_sources(directory)
        except CharacterImportError as error:
            self._message.setText(str(error))
            return

        self._invalidate()
        if not self._name.text().strip() or self._name.text() == self._last_folder_name:
            self._name.setText(directory.name)
            self._last_folder_name = self._name.text()
        for action, field in self._files.items():
            field.setText(str(sources[action]) if action in sources else "")
        self._prepare()

    def _browse(self, action: str) -> None:
        line = self._files[action]
        patterns = " ".join(f"*{extension}" for extension in IMAGE_EXTENSIONS)
        filename, _ = QFileDialog.getOpenFileName(self, ACTION_LABELS[action], line.text(),
                                                 f"角色素材 ({patterns})")
        if filename:
            line.setText(filename)

    def _invalidate(self) -> None:
        if self._prepared is None:
            return
        self._timer.stop()
        self._prepared = self._atlas = None
        self._apply.setEnabled(False)
        self._preview_action.clear()
        self._preview_action.setEnabled(False)
        self._picture.clear()
        self._picture.setText("素材预览")
        self._timing.clear()
        self._message.setText("素材已修改，请重新检查并预览。")

    def _prepare(self) -> None:
        sources = {action: Path(field.text().strip().strip('"'))
                   for action, field in self._files.items() if field.text().strip().strip('"')}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            prepared = prepare_character(self._name.text(), sources)
        except CharacterImportError as error:
            self._invalidate()
            self._message.setText(str(error))
            return
        finally:
            QApplication.restoreOverrideCursor()

        self._timer.stop()
        self._prepared = prepared
        self._atlas = prepared.preview_atlas()
        self._preview_action.blockSignals(True)
        self._preview_action.clear()
        for action in prepared.animations:
            self._preview_action.addItem(ACTION_LABELS[action], action)
        self._preview_action.blockSignals(False)
        self._preview_action.setEnabled(True)
        self._apply.setEnabled(True)
        frame_count = sum(len(clip.frames) for clip in prepared.animations.values())
        self._message.setText(f"已处理 {len(prepared.animations)} 项素材、{frame_count} 帧。确认预览后保存并应用。")
        self._reset_preview()

    def _reset_preview(self) -> None:
        self._timer.stop()
        self._preview_index = 0
        action = self._preview_action.currentData()
        if self._prepared is not None and action in self._prepared.animations:
            clip = self._prepared.animations[action]
            frame_count = len(clip.frames)
            timing = f"{frame_count} 帧"
            if frame_count > 1:
                timing += f" · {sum(clip.frame_durations_ms) / 1000:.2f} 秒"
            self._timing.setText(timing)
        self._render_preview()

    def _advance_preview(self) -> None:
        self._preview_index += 1
        self._render_preview()

    def _render_preview(self) -> None:
        action = self._preview_action.currentData()
        if self._prepared is None or action not in self._prepared.animations:
            return
        clip = self._prepared.animations[action]
        index = self._preview_index % len(clip.frames)
        frame = self._atlas.crop(clip.frames[index])
        pixels = frame.tobytes()
        image = QImage(pixels, frame.width, frame.height, frame.width * 4, QImage.Format.Format_RGBA8888)
        pixmap = QPixmap.fromImage(image).scaled(QSize(150, 150), Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation)
        self._picture.setPixmap(pixmap)
        if len(clip.frames) > 1:
            self._timer.start(clip.frame_durations_ms[index])

    def _save(self) -> None:
        if self._prepared is None:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._apply_character(self._prepared)
        except CharacterImportError as error:
            self._message.setText(str(error))
        else:
            self.accept()
        finally:
            QApplication.restoreOverrideCursor()
