# -*- coding: utf-8 -*-
"""
设置主页面
==========
对照《设置主页面.pptx》：左侧大标题"设置" + 侧边菜单列表，右侧内容区。
菜单项（自上而下）：
  默认存储位置 / API接口管理 / 本地模型管理 / 云端大模型API获取 / 版本信息 / 超能模式
"""
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QPainter, QColor, QPainterPath
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QListWidget,
                             QStackedWidget, QLabel, QWidget, QFrame,
                             QSlider)

from .pages import (StoragePage, ThemePage, QualityPage, CodeImportPage,
                    CustomizePage, ApiPage, LocalModelPage, CloudApiPage,
                    VersionPage, SuperModePage, ExtensionsPage, AiTeamPage)

MENU = ["默认存储位置", "主题设置", "翻译质量", "代码导入", "个性化定制",
        "API接口管理", "AI 团队协同", "本地模型管理", "云端大模型API获取", "扩展管理",
        "版本信息", "超能模式"]


class SettingsDialog(QDialog):
    """设置主对话框：侧边菜单 + 页面堆栈。磨砂半透明背景。"""

    def __init__(self, settings, parent=None, initial: str = None,
                 on_theme_change=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("设置")
        self.resize(860, 560)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("QDialog{background:transparent;}")

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- 左侧：标题 + 侧边菜单
        side = QWidget()
        side.setFixedWidth(190)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 8, 0, 8)
        title = QLabel("设置")
        title.setStyleSheet("font-size:22px;font-weight:bold;padding:4px 16px;")
        sl.addWidget(title)
        self.menu = QListWidget()
        self.menu.setProperty("sidebar", True)
        self.menu.addItems(MENU)
        sl.addWidget(self.menu, 1)
        root.addWidget(side)

        # ---------------- 右侧：页面堆栈
        self.stack = QStackedWidget()
        self.pages = [
            StoragePage(settings),
            ThemePage(settings, on_change=on_theme_change),
            QualityPage(settings),
            CodeImportPage(settings),
            CustomizePage(settings),
            ApiPage(settings),
            AiTeamPage(settings),
            LocalModelPage(settings),
            CloudApiPage(settings),
            ExtensionsPage(),
            VersionPage(settings),
            SuperModePage(settings),
        ]
        for p in self.pages:
            self.stack.addWidget(p)
        root.addWidget(self.stack, 1)

        self.menu.currentRowChanged.connect(self.stack.setCurrentIndex)
        # 支持外部指定初始页（如"AI设置"导航按钮直达 API 接口管理）
        idx = MENU.index(initial) if initial in MENU else 0
        self.menu.setCurrentRow(idx)

    def paintEvent(self, event):
        """磨砂圆角背景 + 青绿描边。"""
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        p.fillPath(path, QColor(16, 18, 22, 230))
        p.setPen(QColor(126, 231, 135, 70))
        p.drawPath(path)
        p.end()

