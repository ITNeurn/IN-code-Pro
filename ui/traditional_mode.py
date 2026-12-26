# -*- coding: utf-8 -*-
"""
传统模式默认界面（工程版）
================
布局（从左到右）：
  - 左侧：文件树侧栏（220px）
  - 中间：多标签编辑器（主区域）
  - 右侧：AI 聊天栏（400px 可折叠）
"""
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QPushButton, QComboBox,
                             QFrame, QSizePolicy, QSplitter)
from PyQt6.QtCore import pyqtSignal, Qt

from .widgets.light_panel import LightPanel
from .widgets.ai_chat_panel import AIChatPanel
from .widgets.file_tree import FileTreePanel
from .widgets.tabbed_editor import TabbedEditor


class TraditionalModePage(QWidget):
    """传统模式页面：文件树 + 多标签编辑器 + 右侧 AI 聊天栏。"""

    ask_ai = pyqtSignal(str, str)
    edit_api = pyqtSignal()
    model_changed = pyqtSignal(str)
    insert_to_editor = pyqtSignal(str)
    file_opened = pyqtSignal(str)              # 文件树里打开了某个文件
    decompile_requested = pyqtSignal(str)      # 反编译单个 .pyc
    decompile_dir_requested = pyqtSignal(str)  # 反编译整个目录

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pageRoot")
        root = QHBoxLayout(self)
        root.setContentsMargins(8, 4, 8, 8)
        root.setSpacing(8)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # ---------------- 左侧：文件树 ----------------
        self._tree_panel = LightPanel()
        self._tree_panel.setMinimumWidth(150)
        self._tree_panel.setMaximumWidth(500)
        tree_lay = QVBoxLayout(self._tree_panel)
        tree_lay.setContentsMargins(4, 4, 4, 4)
        tree_lay.setSpacing(0)
        self.file_tree = FileTreePanel()
        self.file_tree.file_opened.connect(self._on_tree_file_opened)
        self.file_tree.decompile_requested.connect(self.decompile_requested.emit)
        self.file_tree.decompile_dir_requested.connect(self.decompile_dir_requested.emit)
        tree_lay.addWidget(self.file_tree)
        splitter.addWidget(self._tree_panel)

        # ---------------- 中间：多标签编辑器 ----------------
        editor_frame = LightPanel()
        ef = QVBoxLayout(editor_frame)
        ef.setContentsMargins(8, 8, 8, 8)
        ef.setSpacing(6)

        title = QLabel("代码编辑器")
        title.setStyleSheet("font-weight: bold; color: #6366f1;")
        ef.addWidget(title)

        self.tabs = TabbedEditor()
        ef.addWidget(self.tabs, 1)
        splitter.addWidget(editor_frame)

        # ---------------- 右侧：AI 聊天栏 ----------------
        self._ai_panel = LightPanel()
        self._ai_panel.setMinimumWidth(300)
        self._ai_panel.setMaximumWidth(600)
        panel = self._ai_panel
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(4, 4, 4, 4)
        pl.setSpacing(6)

        self.chat_panel = AIChatPanel()
        self.chat_panel.ask_ai.connect(self.ask_ai.emit)
        self.chat_panel.insert_requested.connect(self.insert_to_editor.emit)
        self.chat_panel.set_context_provider(self._get_context)
        self.chat_panel.collapsed_changed.connect(self._on_ai_collapsed)
        pl.addWidget(self.chat_panel, 1)

        model_row = QHBoxLayout()
        model_row.addWidget(QLabel("模型"))
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setSizePolicy(QSizePolicy.Policy.Expanding,
                                       QSizePolicy.Policy.Fixed)
        model_row.addWidget(self.model_combo, 1)
        btn_api = QPushButton("接口…")
        btn_api.setFlat(True)
        btn_api.clicked.connect(self.edit_api.emit)
        model_row.addWidget(btn_api)
        pl.addLayout(model_row)

        splitter.addWidget(panel)

        # 初始比例
        splitter.setSizes([220, 580, 400])
        root.addWidget(splitter)

        self._editor_panel = editor_frame

        self.model_combo.currentTextChanged.connect(self.model_changed.emit)

    # ---------------------------------------------------------------- 文件树
    def _on_tree_file_opened(self, path: str):
        """文件树点击：.pyc 自动反编译后打开，其它按文本打开。"""
        self.open_path(path)
        self.file_opened.emit(path)

    def _open_file(self, path: str):
        self.tabs.open_file(path)

    def open_path(self, path: str):
        """打开任意文件到编辑器标签：.pyc 反编译、二进制给提示、文本原样。"""
        from pathlib import Path as _P
        p = _P(path)
        if p.suffix.lower() == ".pyc":
            from core.decompiler import decompile_pyc
            res = decompile_pyc(p)
            title = p.stem + ".py(反编译)"
            self.open_text_tab(res.text, title, "python")
            return
        if p.suffix.lower() in {".pyd", ".dll", ".so", ".dylib", ".exe", ".bin"}:
            from core.decompiler import decompile_file
            res = decompile_file(p)
            self.open_text_tab(res.text, p.name + "(说明)", "text")
            return
        if p.is_file():
            self.tabs.open_file(str(p))

    def open_text_tab(self, text: str, title: str, lang: str = "text"):
        """把任意文本内容开成一个新标签（已存在同名标签则覆盖内容）。"""
        # 同名标签直接复用
        for i in range(self.tabs.tabs.count()):
            if self.tabs.tabs.tabText(i) == title:
                self.tabs.tabs.setCurrentIndex(i)
                w = self.tabs.tabs.widget(i)
                if hasattr(w, "setPlainText"):
                    w.setPlainText(text)
                return
        self.tabs.add_text_tab(text, title, lang)

    def set_project_root(self, path: str):
        self.file_tree.set_root(path)

    # ---------------------------------------------------------------- AI 栏
    def _on_ai_collapsed(self, collapsed: bool):
        """折叠时收窄、展开时恢复。"""
        if collapsed:
            self._ai_panel.setMinimumWidth(50)
            self._ai_panel.setMaximumWidth(60)
        else:
            self._ai_panel.setMinimumWidth(300)
            self._ai_panel.setMaximumWidth(600)

    def _get_context(self):
        code = self.tabs.current_code()
        # 简化：没有选区操作条了，返回整段代码
        return "", code

    # ---------------------------------------------------------------- 数据接口
    def add_ai_message(self, text: str):
        self.chat_panel.add_ai_message(text)

    def set_models(self, models: list[str], current: str):
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(models)
        self.model_combo.setCurrentText(current)
        self.model_combo.blockSignals(False)

    def set_code(self, code: str):
        """兼容旧接口：把代码塞到当前标签；没有任何标签时自动新建一个，
        避免「点了没反应」（此前没有标签时直接什么都不做）。"""
        w = self.tabs.tabs.currentWidget()
        if hasattr(w, "setPlainText"):
            w.setPlainText(code)
            return
        self.tabs.add_text_tab(code, "未命名", "text")

    def code(self) -> str:
        return self.tabs.current_code()

    def insert_code(self, snippet: str):
        w = self.tabs.tabs.currentWidget()
        if hasattr(w, "textCursor"):
            cur = w.textCursor()
            cur.insertText("\n" + snippet + "\n")
            w.setTextCursor(cur)
            w.setFocus()

    def set_language(self, language: str):
        w = self.tabs.tabs.currentWidget()
        if hasattr(w, "set_language"):
            w.set_language(language)

    def highlight_line(self, line: int):
        w = self.tabs.tabs.currentWidget()
        if hasattr(w, "highlight_exec_line"):
            w.highlight_exec_line(line)
