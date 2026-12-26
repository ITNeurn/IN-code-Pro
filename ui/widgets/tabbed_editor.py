# -*- coding: utf-8 -*-
"""工程版 - 多标签编辑器。

每个标签 = 一个已打开文件。
"""
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QTabWidget,
                             QMessageBox)

from .code_editor import CodeEditor


class TabbedEditor(QWidget):
    """多标签编辑器。"""

    tab_changed = pyqtSignal(str)   # 当前标签文件路径

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        lay.addWidget(self.tabs)

        # 记录每个标签对应的文件路径
        self._paths: dict[int, str] = {}

    # ---------------------------------------------------------------- 公共接口
    def open_file(self, path: str):
        """打开文件（如果已打开则切到对应标签）。"""
        # 已打开？
        for idx, p in self._paths.items():
            if Path(p).resolve() == Path(path).resolve():
                self.tabs.setCurrentIndex(idx)
                return

        # 新建标签
        try:
            text = Path(path).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            try:
                text = Path(path).read_text(encoding="gbk")
            except Exception:
                text = Path(path).read_text(encoding="utf-8", errors="replace")

        ext = Path(path).suffix.lower()
        lang = {
            ".py": "python", ".c": "c", ".cpp": "cpp", ".h": "cpp",
            ".java": "java", ".html": "html", ".js": "javascript",
            ".json": "json", ".md": "markdown",
        }.get(ext, "text")

        editor = CodeEditor(lang)
        editor.setPlainText(text)
        idx = self.tabs.addTab(editor, Path(path).name)
        self._paths[idx] = str(Path(path).resolve())
        self.tabs.setCurrentIndex(idx)

    def add_text_tab(self, text: str, title: str, lang: str = "text"):
        """把一段内存文本开成新标签（不关联磁盘文件，用于反编译结果）。"""
        editor = CodeEditor(lang)
        editor.setPlainText(text)
        idx = self.tabs.addTab(editor, title)
        self.tabs.setCurrentIndex(idx)
        return editor

    def current_path(self) -> str | None:
        idx = self.tabs.currentIndex()
        return self._paths.get(idx)

    def current_code(self) -> str:
        w = self.tabs.currentWidget()
        return w.toPlainText() if isinstance(w, CodeEditor) else ""

    def save_current(self) -> bool:
        p = self.current_path()
        if not p:
            return False
        w = self.tabs.currentWidget()
        if not isinstance(w, CodeEditor):
            return False
        try:
            Path(p).write_text(w.toPlainText(), encoding="utf-8")
            return True
        except OSError as e:
            QMessageBox.critical(self, "保存失败", str(e))
            return False

    # ---------------------------------------------------------------- 内部
    def _close_tab(self, idx):
        # 简化：直接关（不提示未保存）
        self.tabs.removeTab(idx)
        # 重建索引
        new_paths = {}
        for i in range(self.tabs.count()):
            if i in self._paths:
                new_paths[i] = self._paths[i]
        self._paths = new_paths

    def _on_tab_changed(self, idx):
        p = self._paths.get(idx)
        if p:
            self.tab_changed.emit(p)
