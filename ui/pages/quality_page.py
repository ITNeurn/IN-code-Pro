# -*- coding: utf-8 -*-
"""设置 - 翻译质量页（工程版）
================================
三档滑块：效率 / 平衡 / 质量。
写入 config.json 的 translation_quality 字段（"low" / "medium" / "high"）。
"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QSlider)

# 滑块档位：index -> (配置值, 显示名, 说明)
LEVELS = [
    ("low",    "效率", "响应最快，适合简单需求"),
    ("medium", "平衡", "速度与质量兼顾（推荐）"),
    ("high",   "质量", "思考更深，适合复杂项目"),
]


class QualityPage(QWidget):
    """翻译质量设置：三档滑块。"""

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings

        # 读取当前值（默认 medium）
        cur = settings.get("translation_quality", "medium")
        try:
            self._index = [lv[0] for lv in LEVELS].index(cur)
        except ValueError:
            self._index = 1

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 28, 20)
        lay.setSpacing(16)

        title = QLabel("翻译质量")
        title.setStyleSheet("font-size: 20px; font-weight: 600; color: #e8eaed;")
        lay.addWidget(title)

        desc = QLabel("调节 AI 翻译时的思考深度（影响响应速度与代码质量）")
        desc.setStyleSheet("color: #888; font-size: 12px;")
        lay.addWidget(desc)

        # 滑块
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setMinimum(0)
        self.slider.setMaximum(len(LEVELS) - 1)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(1)
        self.slider.setValue(self._index)
        self.slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider.setTickInterval(1)
        lay.addWidget(self.slider)

        # 档位标签：效率  平衡  质量
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        for i, (_, name, _) in enumerate(LEVELS):
            lab = QLabel(name)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setStyleSheet("color: #888; font-size: 11px;")
            row.addWidget(lab, 1)
        lay.addLayout(row)

        # 当前档位说明
        self.cur_label = QLabel()
        self.cur_label.setStyleSheet("color: #a0e0a0; font-size: 13px;")
        lay.addWidget(self.cur_label)
        self._refresh_label()

        self.slider.valueChanged.connect(self._on_change)
        lay.addStretch()

    def _refresh_label(self):
        _, name, hint = LEVELS[self._index]
        self.cur_label.setText(f"当前：{name}（{hint}）")

    def _on_change(self, v: int):
        self._index = v
        value = LEVELS[v][0]
        self.settings.set("translation_quality", value)
        self._refresh_label()
