# -*- coding: utf-8 -*-
"""工程版 - 文件树侧栏。

显示项目目录，支持：
  - 浏览目录结构
  - 双击打开文件
  - 右键新建文件 / 文件夹
  - 右键重命名 / 删除
"""
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal, QDir
from PyQt6.QtGui import QFileSystemModel, QAction
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QTreeView, QMenu, QFileDialog,
                             QInputDialog, QMessageBox)


class FileTreePanel(QWidget):
    """文件树侧栏。"""

    file_opened = pyqtSignal(str)          # 打开文件时发出绝对路径
    decompile_requested = pyqtSignal(str)  # 右键反编译单个文件
    decompile_dir_requested = pyqtSignal(str)  # 右键反编译整个目录

    def __init__(self, parent=None):
        super().__init__(parent)
        self._root: Path | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        # 标题 + 工具栏
        top = QHBoxLayout()
        title = QLabel("项目文件")
        title.setStyleSheet("font-weight: bold; color: #6366f1; font-size: 12px;")
        top.addWidget(title)
        top.addStretch()

        self.btn_open = QPushButton("打开目录…")
        self.btn_open.setFlat(True)
        self.btn_open.setStyleSheet("font-size: 11px; color: #aaa;")
        self.btn_open.clicked.connect(self.pick_root)
        top.addWidget(self.btn_open)

        lay.addLayout(top)

        # 模型 + 视图
        self.model = QFileSystemModel()
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files |
                             QDir.Filter.NoDotAndDotDot)

        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setHeaderHidden(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.doubleClicked.connect(self._on_double_click)
        # 单击也能打开（用户最直接的预期），双击同样有效
        self.tree.clicked.connect(self._on_clicked)

        # 只显示第一列（文件名）
        for i in range(1, 4):
            self.tree.hideColumn(i)

        lay.addWidget(self.tree, 1)

    # ---------------------------------------------------------------- 公共接口
    def set_root(self, path: str | Path):
        """设置项目根目录。"""
        self._root = Path(path).resolve()
        self.model.setRootPath(str(self._root))
        self.tree.setRootIndex(self.model.index(str(self._root)))

    def pick_root(self):
        d = QFileDialog.getExistingDirectory(self, "选择项目目录")
        if d:
            self.set_root(d)

    # ---------------------------------------------------------------- 交互
    def _on_clicked(self, index):
        """单击：文件直接打开到编辑器。"""
        path = Path(self.model.filePath(index))
        if path.is_file():
            self.file_opened.emit(str(path))

    def _on_double_click(self, index):
        path = Path(self.model.filePath(index))
        if path.is_file():
            self.file_opened.emit(str(path))

    def _context_menu(self, pos):
        index = self.tree.indexAt(pos)
        menu = QMenu(self)

        if not index.isValid():
            # 空白处：新建 + 反编译整个目录
            a_new_file = QAction("新建文件", self)
            a_new_file.triggered.connect(lambda: self._new_file(self._root))
            menu.addAction(a_new_file)
            a_new_dir = QAction("新建文件夹", self)
            a_new_dir.triggered.connect(lambda: self._new_dir(self._root))
            menu.addAction(a_new_dir)
            if self._root:
                menu.addSeparator()
                a_dd = QAction("反编译整个目录（解 PYZ + 全部 .pyc）", self)
                a_dd.triggered.connect(
                    lambda: self.decompile_dir_requested.emit(str(self._root)))
                menu.addAction(a_dd)
        else:
            path = Path(self.model.filePath(index))
            a_open = QAction("打开", self)
            a_open.triggered.connect(lambda: self.file_opened.emit(str(path)))
            menu.addAction(a_open)
            if path.is_file() and path.suffix.lower() == ".pyc":
                a_dc = QAction("反编译此 .pyc", self)
                a_dc.triggered.connect(
                    lambda: self.decompile_requested.emit(str(path)))
                menu.addAction(a_dc)
            if path.is_dir():
                a_dd = QAction("反编译此目录（解 PYZ + 全部 .pyc）", self)
                a_dd.triggered.connect(
                    lambda: self.decompile_dir_requested.emit(str(path)))
                menu.addAction(a_dd)
            menu.addSeparator()
            if path.is_dir():
                a_nf = QAction("新建文件", self)
                a_nf.triggered.connect(lambda: self._new_file(path))
                menu.addAction(a_nf)
                a_nd = QAction("新建文件夹", self)
                a_nd.triggered.connect(lambda: self._new_dir(path))
                menu.addAction(a_nd)
            a_rename = QAction("重命名", self)
            a_rename.triggered.connect(lambda: self._rename(path))
            menu.addAction(a_rename)
            a_del = QAction("删除", self)
            a_del.triggered.connect(lambda: self._delete(path))
            menu.addAction(a_del)

        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _new_file(self, parent: Path | None):
        if not parent:
            return
        name, ok = QInputDialog.getText(self, "新建文件", "文件名：")
        if not ok or not name.strip():
            return
        p = parent / name.strip()
        if p.exists():
            QMessageBox.warning(self, "已存在", f"{p.name} 已存在")
            return
        p.write_text("", encoding="utf-8")

    def _new_dir(self, parent: Path | None):
        if not parent:
            return
        name, ok = QInputDialog.getText(self, "新建文件夹", "文件夹名：")
        if not ok or not name.strip():
            return
        p = parent / name.strip()
        if p.exists():
            QMessageBox.warning(self, "已存在", f"{p.name} 已存在")
            return
        p.mkdir(parents=True)

    def _rename(self, path: Path):
        name, ok = QInputDialog.getText(self, "重命名", "新名字：",
                                         text=path.name)
        if not ok or not name.strip():
            return
        new = path.parent / name.strip()
        if new.exists():
            QMessageBox.warning(self, "已存在", "目标名已被占用")
            return
        try:
            path.rename(new)
        except OSError as e:
            QMessageBox.critical(self, "失败", str(e))

    def _delete(self, path: Path):
        ret = QMessageBox.question(self, "确认删除",
                                    f"确定删除 {path.name}？\n（不可恢复）",
                                    QMessageBox.StandardButton.Yes |
                                    QMessageBox.StandardButton.No)
        if ret != QMessageBox.StandardButton.Yes:
            return
        try:
            if path.is_dir():
                import shutil
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError as e:
            QMessageBox.critical(self, "失败", str(e))
