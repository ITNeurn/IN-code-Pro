# -*- coding: utf-8 -*-
"""设置 - 代码导入页（工程版）
================================
开关：打开代码文件时，自动调用 AI 把代码翻译成自然语言描述，
填入 AI 模式的描述编辑区。

写入 config.json 的 code_import_translate 字段（bool）。
"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QCheckBox


class CodeImportPage(QWidget):
    """代码导入设置：自动翻译开关。"""

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 28, 20)
        lay.setSpacing(16)

        title = QLabel("代码导入")
        title.setStyleSheet("font-size: 20px; font-weight: 600; color: #e8eaed;")
        lay.addWidget(title)

        desc = QLabel("打开 .py / .c / .cpp / .java 等源码文件时的行为")
        desc.setStyleSheet("color: #888; font-size: 12px;")
        lay.addWidget(desc)

        # 开关
        self.cb = QCheckBox("自动调用 AI，把代码翻译成自然语言描述")
        self.cb.setStyleSheet("font-size: 14px; spacing: 8px;")
        self.cb.setChecked(bool(settings.get("code_import_translate", False)))
        self.cb.toggled.connect(self._on_toggle)
        lay.addWidget(self.cb)

        hint = QLabel(
            "开启后：用「文件 → 打开」载入源码时，软件会自动调用 AI 模型，\n"
            "把代码逻辑翻译成自然语言描述，填入 AI 模式的描述框。\n"
            "关闭后：源码只载入传统模式的代码编辑器，不做翻译。"
        )
        hint.setStyleSheet("color: #666; font-size: 12px; line-height: 1.6;")
        hint.setAlignment(Qt.AlignmentFlag.AlignTop)
        lay.addWidget(hint)

        lay.addStretch()

    def _on_toggle(self, checked: bool):
        self.settings.set("code_import_translate", checked)
