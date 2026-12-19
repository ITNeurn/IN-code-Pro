# -*- coding: utf-8 -*-
"""设置 - 个性化定制页（工程版）
================================
让用户自定义软件的外观和行为：
- 默认模式 / 默认语言 / 启动终端
- 导航栏按钮显示哪些
- 代码字体大小
- 运行前自动保存 / Git 面板默认显示
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QComboBox, QCheckBox, QSlider, QGroupBox)

# 可定制的导航栏按钮（key, 显示名）
NAV_BUTTONS = [
    ("open",    "打开文件"),
    ("save",    "保存文件"),
    ("run",     "运行"),
    ("export",  "导出"),
    ("git",     "Git 面板"),
    ("settings", "设置"),
]


class CustomizePage(QWidget):
    """个性化定制页面。"""

    changed = pyqtSignal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings

        # 读现有配置（默认值）
        cfg = settings.get("customize", {}) or {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 28, 20)
        lay.setSpacing(14)

        title = QLabel("个性化定制")
        title.setStyleSheet("font-size: 20px; font-weight: 600; color: #e8eaed;")
        lay.addWidget(title)

        desc = QLabel("定制你的软件外观和行为，所有改动立即生效")
        desc.setStyleSheet("color: #888; font-size: 12px;")
        lay.addWidget(desc)

        # ---------- 启动组 ----------
        g1 = QGroupBox("启动")
        g1.setStyleSheet("QGroupBox { color: #e8eaed; font-weight: 600; }")
        g1_lay = QVBoxLayout(g1)
        g1_lay.setSpacing(10)

        # 默认模式
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("默认进入模式"))
        self.cb_mode = QComboBox()
        self.cb_mode.addItem("AI 模式", "ai")
        self.cb_mode.addItem("传统模式", "trad")
        cur_mode = cfg.get("default_mode", "ai")
        idx = 1 if cur_mode == "trad" else 0
        self.cb_mode.setCurrentIndex(idx)
        self.cb_mode.currentIndexChanged.connect(self._save)
        row1.addWidget(self.cb_mode, stretch=1)
        g1_lay.addLayout(row1)

        # 默认语言
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("默认语言"))
        self.cb_lang = QComboBox()
        self.cb_lang.addItem("Python", "python")
        self.cb_lang.addItem("C", "c")
        self.cb_lang.addItem("C++", "cpp")
        self.cb_lang.addItem("Java", "java")
        self.cb_lang.addItem("HTML", "html")
        self.cb_lang.addItem("HarmonyOS ArkTS", "harmony")
        cur_lang = cfg.get("default_lang", "python")
        for i in range(self.cb_lang.count()):
            if self.cb_lang.itemData(i) == cur_lang:
                self.cb_lang.setCurrentIndex(i)
                break
        self.cb_lang.currentIndexChanged.connect(self._save)
        row2.addWidget(self.cb_lang, stretch=1)
        g1_lay.addLayout(row2)

        # 启动时显示终端
        self.chk_terminal = QCheckBox("启动时自动显示终端面板")
        self.chk_terminal.setChecked(cfg.get("show_terminal_on_start", False))
        self.chk_terminal.stateChanged.connect(self._save)
        g1_lay.addWidget(self.chk_terminal)

        lay.addWidget(g1)

        # ---------- 界面组 ----------
        g2 = QGroupBox("界面")
        g2.setStyleSheet("QGroupBox { color: #e8eaed; font-weight: 600; }")
        g2_lay = QVBoxLayout(g2)
        g2_lay.setSpacing(10)

        # 代码字体大小
        row3 = QHBoxLayout()
        row3.addWidget(QLabel("代码字体大小"))
        self.slider_font = QSlider(Qt.Orientation.Horizontal)
        self.slider_font.setRange(10, 22)
        self.slider_font.setValue(cfg.get("font_size", 12))
        self.slider_font.valueChanged.connect(self._save)
        row3.addWidget(self.slider_font, stretch=1)
        self.lbl_font = QLabel(str(self.slider_font.value()))
        self.lbl_font.setFixedWidth(20)
        self.slider_font.valueChanged.connect(
            lambda v: self.lbl_font.setText(str(v)))
        row3.addWidget(self.lbl_font)
        g2_lay.addLayout(row3)

        # 导航栏按钮
        row4 = QHBoxLayout()
        row4.addWidget(QLabel("导航栏显示哪些按钮"))
        g2_lay.addLayout(row4)

        self.nav_checks = {}
        visible = cfg.get("nav_visible", {k: True for k, _ in NAV_BUTTONS})
        for key, name in NAV_BUTTONS:
            chk = QCheckBox(name)
            chk.setChecked(visible.get(key, True))
            chk.stateChanged.connect(self._save)
            self.nav_checks[key] = chk
            g2_lay.addWidget(chk)

        lay.addWidget(g2)

        # ---------- 行为组 ----------
        g3 = QGroupBox("行为")
        g3.setStyleSheet("QGroupBox { color: #e8eaed; font-weight: 600; }")
        g3_lay = QVBoxLayout(g3)
        g3_lay.setSpacing(10)

        self.chk_autosave = QCheckBox("运行前自动保存代码")
        self.chk_autosave.setChecked(cfg.get("autosave_before_run", True))
        self.chk_autosave.stateChanged.connect(self._save)
        g3_lay.addWidget(self.chk_autosave)

        self.chk_git = QCheckBox("Git 面板默认显示")
        self.chk_git.setChecked(cfg.get("git_panel_visible", False))
        self.chk_git.stateChanged.connect(self._save)
        g3_lay.addWidget(self.chk_git)

        lay.addWidget(g3)

        # ---------- AI 高权限模式 ----------
        g4 = QGroupBox("AI 权限（请谨慎开启）")
        g4.setStyleSheet(
            "QGroupBox { color: #ffb86b; font-weight: 600; }"
            "QCheckBox { color: #e8eaed; }"
            "QLabel { color: #aaa; font-size: 11px; }")
        g4_lay = QVBoxLayout(g4)
        g4_lay.setSpacing(8)

        self.chk_ai_privileged = QCheckBox("开启 AI 高权限模式")
        self.chk_ai_privileged.setChecked(cfg.get("ai_privileged_mode", False))
        self.chk_ai_privileged.stateChanged.connect(self._save)
        g4_lay.addWidget(self.chk_ai_privileged)

        warn = QLabel(
            "开启后，AI 可以在生成代码的同时下发系统命令（通过 {CMD}...{CMD} 标记），\n"
            "软件会先做安全校验：黑名单命令（rm -rf、格式化、关机、改注册表等）一律拒绝；\n"
            "白名单命令（pip/npm/git/winget install 等）自动放行；\n"
            "其它命令需用户手动确认后才执行。仅在信任当前 AI 模型时开启。")
        warn.setWordWrap(True)
        g4_lay.addWidget(warn)

        self.chk_allow_large_model = QCheckBox("允许 AI 使用较大参数的模型（不主动降级）")
        self.chk_allow_large_model.setChecked(cfg.get("ai_allow_large_model", True))
        self.chk_allow_large_model.stateChanged.connect(self._save)
        g4_lay.addWidget(self.chk_allow_large_model)

        lay.addWidget(g4)
        lay.addStretch()

    def _save(self):
        """把所有选项打包写回 settings.customize。"""
        cfg = {
            "default_mode": self.cb_mode.currentData(),
            "default_lang": self.cb_lang.currentData(),
            "show_terminal_on_start": self.chk_terminal.isChecked(),
            "font_size": self.slider_font.value(),
            "nav_visible": {k: chk.isChecked() for k, chk in self.nav_checks.items()},
            "autosave_before_run": self.chk_autosave.isChecked(),
            "git_panel_visible": self.chk_git.isChecked(),
            "ai_privileged_mode": self.chk_ai_privileged.isChecked(),
            "ai_allow_large_model": self.chk_allow_large_model.isChecked(),
        }
        self.settings.set("customize", cfg)
        self.changed.emit()
