# -*- coding: utf-8 -*-
"""设置 - 主题设置页（工程版）
================================
去掉沉浸光感，改成简单的强调色选择。
提供 6 个预设色板 + 自定义色按钮。
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QColorDialog, QGridLayout)

# 预设强调色（id, 显示名, 颜色）
PRESET_COLORS = [
    ("indigo",  "靛蓝",   "#6366f1"),
    ("purple",  "紫",     "#a855f7"),
    ("emerald", "翡翠",   "#10b981"),
    ("amber",   "琥珀",   "#f59e0b"),
    ("rose",    "玫瑰",   "#f43f5e"),
    ("sky",     "天蓝",   "#0ea5e9"),
]


class ThemePage(QWidget):
    """主题设置：强调色选择。"""

    changed = pyqtSignal(str)   # 颜色 hex

    def __init__(self, settings, on_change=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._on_change = on_change
        if on_change:
            self.changed.connect(on_change)

        self._current = settings.get("accent_color", "#6366f1")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 28, 20)
        lay.setSpacing(16)

        title = QLabel("主题色")
        title.setStyleSheet("font-size: 20px; font-weight: 600; color: #e8eaed;")
        lay.addWidget(title)

        desc = QLabel("选择软件的强调色（按钮、高亮、进度条）")
        desc.setStyleSheet("color: #888; font-size: 12px;")
        lay.addWidget(desc)

        # 预设色板
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, (cid, name, hex_color) in enumerate(PRESET_COLORS):
            btn = QPushButton()
            btn.setFixedSize(60, 60)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: {hex_color};
                    border: 2px solid {'#fff' if self._current.lower() == hex_color.lower() else 'transparent'};
                    border-radius: 12px;
                }}
                QPushButton:hover {{ opacity: 0.85; }}
            """)
            btn.setToolTip(name)
            btn.clicked.connect(lambda _, c=hex_color: self._pick(c))

            label = QLabel(name)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet("color: #aaa; font-size: 11px;")

            cell = QVBoxLayout()
            cell.addWidget(btn)
            cell.addWidget(label)
            grid.addLayout(cell, i // 3, i % 3)
        lay.addLayout(grid)

        # 当前选中 + 自定义
        cur_row = QHBoxLayout()
        cur_row.addWidget(QLabel("当前："))
        self.cur_label = QLabel(self._current)
        self.cur_label.setStyleSheet(f"color: {self._current}; font-weight: bold;")
        cur_row.addWidget(self.cur_label)
        cur_row.addStretch()

        custom = QPushButton("自定义颜色…")
        custom.clicked.connect(self._custom)
        cur_row.addWidget(custom)
        lay.addLayout(cur_row)

        lay.addStretch()

    def _pick(self, hex_color: str):
        self._current = hex_color
        self.cur_label.setText(hex_color)
        self.cur_label.setStyleSheet(f"color: {hex_color}; font-weight: bold;")
        self.settings.set("accent_color", hex_color)
        self.changed.emit(hex_color)
        # 触发重绘高亮边框
        self.update()

    def _custom(self):
        c = QColorDialog.getColor(QColor(self._current), self, "选择主题色")
        if c.isValid():
            self._pick(c.name())
