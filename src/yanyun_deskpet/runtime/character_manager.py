"""Select local characters and move portable packages between computers."""

from collections import Counter
from collections.abc import Callable
from pathlib import Path
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from ..packages.character_import import CHARACTER_PACKAGE_EXTENSION, CharacterImportError, CharacterLibrary

PACKAGE_FILTER = f"燕云角色包 (*{CHARACTER_PACKAGE_EXTENSION})"


class CharacterManager(QDialog):
    def __init__(self, parent, library: CharacterLibrary, active: str | None,
                 activate: Callable[[str | None], None]) -> None:
        super().__init__(parent)
        self.setWindowTitle("角色管理")
        self.resize(500, 380)
        self._library = library
        self._active = active
        self._activate = activate

        self._characters = QListWidget()
        self._characters.setAccessibleName("角色列表")
        self._characters.currentItemChanged.connect(self._update_selection)
        self._characters.itemDoubleClicked.connect(lambda _item: self._use_selected())
        self._use = QPushButton("使用选中角色")
        self._use.clicked.connect(self._use_selected)
        import_button = QPushButton("导入角色包…")
        import_button.clicked.connect(self._import_package)
        self._export = QPushButton("导出选中角色…")
        self._export.clicked.connect(self._export_package)
        actions = QHBoxLayout()
        actions.addWidget(self._use)
        actions.addStretch()
        actions.addWidget(import_button)
        actions.addWidget(self._export)

        self._message = QLabel("导出的角色包可以发给其他使用燕云桌宠的人。")
        self._message.setTextFormat(Qt.TextFormat.PlainText)
        self._message.setWordWrap(True)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        close.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self._characters, 1)
        layout.addLayout(actions)
        layout.addWidget(self._message)
        layout.addWidget(close)
        self._load_list(active)

    def _load_list(self, selected: str | None) -> None:
        entries = [(None, "内置灯笼"), *self._library.entries()]
        names = Counter(name.casefold() for _, name in entries)
        self._characters.clear()
        for identifier, name in entries:
            text = name
            if identifier is not None and names[name.casefold()] > 1:
                text += f" · {identifier[:8]}"
            if identifier == self._active:
                text += "（当前使用）"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, identifier)
            item.setData(Qt.ItemDataRole.UserRole + 1, name)
            self._characters.addItem(item)
            if identifier == selected:
                self._characters.setCurrentItem(item)
        if self._characters.currentItem() is None:
            self._characters.setCurrentRow(0)
        self._update_selection()

    def _update_selection(self) -> None:
        item = self._characters.currentItem()
        identifier = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self._use.setEnabled(item is not None and identifier != self._active)
        self._export.setEnabled(identifier is not None)

    def _use_selected(self) -> None:
        item = self._characters.currentItem()
        if item is None:
            return
        identifier = item.data(Qt.ItemDataRole.UserRole)
        try:
            self._activate(identifier)
        except CharacterImportError as error:
            QMessageBox.warning(self, "无法切换角色", str(error))
            return
        self._active = identifier
        self._load_list(identifier)
        self._message.setText("已切换角色。")

    def _import_package(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "导入角色包", "", PACKAGE_FILTER)
        if not filename:
            return
        try:
            identifier = self._library.import_package(Path(filename))
        except CharacterImportError as error:
            QMessageBox.warning(self, "无法导入角色包", str(error))
            return
        self._load_list(identifier)
        hint = "已定位到当前角色。" if identifier == self._active else "已加入角色库，点「使用选中角色」即可切换。"
        self._message.setText(hint)

    def _export_package(self) -> None:
        item = self._characters.currentItem()
        if item is None or (identifier := item.data(Qt.ItemDataRole.UserRole)) is None:
            return
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", item.data(Qt.ItemDataRole.UserRole + 1)).rstrip(" .")
        chooser = QFileDialog(self, "导出角色包")
        chooser.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        chooser.setFileMode(QFileDialog.FileMode.AnyFile)
        chooser.setNameFilter(PACKAGE_FILTER)
        chooser.setDefaultSuffix(CHARACTER_PACKAGE_EXTENSION.lstrip("."))
        chooser.selectFile(f"燕云角色-{name}{CHARACTER_PACKAGE_EXTENSION}")
        if not chooser.exec():
            return
        try:
            self._library.export_package(identifier, Path(chooser.selectedFiles()[0]))
        except CharacterImportError as error:
            QMessageBox.warning(self, "无法导出角色包", str(error))
            return
        self._message.setText("已导出角色包，可以把文件发给对方。")
