"""Independent preferences window opened from the desktop menu."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QMessageBox, QPushButton, QSpinBox)

from .session import KeyCounts, Preferences


class SettingsDialog(QDialog):
    reset_statistics = Signal()

    def __init__(self, parent, preferences: Preferences, keyboard_available: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle("燕云桌宠设置")
        self.setMinimumWidth(330)

        self.reading = self._duration(5, 600, preferences.reading_seconds, " 秒")
        self.work_idle = self._duration(0, 600, preferences.work_idle_seconds, " 秒")
        self.work_idle.setSpecialValueText("关闭自动待机")
        self.focus = self._duration(1, 120, preferences.focus_minutes, " 分钟")
        self.rest = self._duration(1, 60, preferences.rest_minutes, " 分钟")
        self.keyboard = QCheckBox("启用按键统计与打字反馈")
        self.keyboard.setChecked(preferences.keyboard_enabled and keyboard_available)
        self.keyboard.setEnabled(keyboard_available)
        self.counts = QLabel()
        self.counts.setWordWrap(True)
        reset = QPushButton("重置按键统计")
        reset.clicked.connect(self._confirm_reset)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        form = QFormLayout(self)
        form.addRow("阅读翻页间隔", self.reading)
        form.addRow("工作无输入后进入待机", self.work_idle)
        form.addRow("番茄钟专注时长", self.focus)
        form.addRow("番茄钟休息时长", self.rest)
        form.addRow(self.keyboard)
        form.addRow("按键统计", self.counts)
        form.addRow(reset)
        form.addRow(buttons)

    @staticmethod
    def _duration(low: int, high: int, value: int, unit: str) -> QSpinBox:
        control = QSpinBox()
        control.setRange(low, high)
        control.setValue(value)
        control.setSuffix(unit)
        return control

    def set_counts(self, counts: KeyCounts) -> None:
        text = f"今日 {counts.today:,}\n本次启动 {counts.current_run:,}\n历史累计 {counts.total:,}"
        if self.counts.text() != text:
            self.counts.setText(text)

    def apply_to(self, preferences: Preferences) -> None:
        preferences.reading_seconds = self.reading.value()
        preferences.work_idle_seconds = self.work_idle.value()
        preferences.focus_minutes = self.focus.value()
        preferences.rest_minutes = self.rest.value()
        preferences.keyboard_enabled = self.keyboard.isChecked()

    def _confirm_reset(self) -> None:
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        if QMessageBox.question(self, "重置按键统计", "确定清空今日、本次启动和历史累计的按键次数吗？",
                                yes | no, no) == yes:
            self.reset_statistics.emit()
