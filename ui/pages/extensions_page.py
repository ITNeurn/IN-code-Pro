# -*- coding: utf-8 -*-
"""扩展管理设置页面"""
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QFileDialog, QMessageBox, QInputDialog,
)
from PyQt6.QtCore import Qt
from pathlib import Path

from core.extensions import (
    list_extensions, install_extension, install_extension_from_url,
    uninstall_extension, extensions_dir,
)


class ExtensionsPage(QWidget):
    """扩展管理页面：列出已装扩展、装新的、卸载。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        title = QLabel("已安装扩展")
        title.setStyleSheet("font-size: 14px; font-weight: bold;")
        layout.addWidget(title)

        self.list = QListWidget()
        layout.addWidget(self.list, 1)

        info = QLabel(f"扩展目录：{extensions_dir()}")
        info.setStyleSheet("color: #666; font-size: 12px;")
        info.setWordWrap(True)
        layout.addWidget(info)

        # 按钮
        btn_row = QHBoxLayout()
        self.btn_install = QPushButton("安装扩展（.zip / .incodeext）")
        self.btn_install.clicked.connect(self._on_install)
        btn_row.addWidget(self.btn_install)

        self.btn_install_url = QPushButton("从 URL 安装")
        self.btn_install_url.clicked.connect(self._on_install_url)
        btn_row.addWidget(self.btn_install_url)

        self.btn_uninstall = QPushButton("卸载选中")
        self.btn_uninstall.clicked.connect(self._on_uninstall)
        btn_row.addWidget(self.btn_uninstall)

        self.btn_refresh = QPushButton("刷新")
        self.btn_refresh.clicked.connect(self._refresh)
        btn_row.addWidget(self.btn_refresh)
        layout.addLayout(btn_row)

        self._refresh()

    def _refresh(self):
        self.list.clear()
        exts = list_extensions()
        if not exts:
            self.list.addItem(QListWidgetItem("（暂无扩展）"))
            return
        for ext in exts:
            text = f"{ext.get('name', '?')}  v{ext.get('version', '?')}\n{ext.get('description', '')}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, ext.get("name"))
            self.list.addItem(item)

    def _on_install(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择扩展包", "", "扩展包 (*.zip *.incodeext)"
        )
        if not path:
            return
        try:
            info = install_extension(Path(path))
            QMessageBox.information(
                self, "安装成功",
                f"已安装扩展：{info.get('name')} v{info.get('version')}\n"
                f"重启软件后生效。"
            )
            self._refresh()
        except Exception as e:
            QMessageBox.critical(self, "安装失败", str(e))

    def _on_install_url(self):
        url, ok = QInputDialog.getText(self, "从 URL 安装", "扩展包 URL（.zip / .incodeext）：")
        if not ok or not url.strip():
            return
        url = url.strip()
        try:
            info = install_extension_from_url(url)
            QMessageBox.information(
                self, "安装成功",
                f"已安装扩展：{info.get('name')} v{info.get('version')}\n"
                f"重启软件后生效。"
            )
            self._refresh()
        except Exception as e:
            QMessageBox.critical(self, "安装失败", str(e))

    def _on_uninstall(self):
        item = self.list.currentItem()
        if not item:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        if not name:
            return
        ret = QMessageBox.question(
            self, "确认卸载", f"确定要卸载扩展「{name}」吗？"
        )
        if ret != QMessageBox.StandardButton.Yes:
            return
        try:
            uninstall_extension(name)
            self._refresh()
        except Exception as e:
            QMessageBox.critical(self, "卸载失败", str(e))
