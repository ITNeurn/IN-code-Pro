# -*- coding: utf-8 -*-
"""扩展管理设置页面"""
import json
import urllib.request
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QFileDialog, QMessageBox, QInputDialog,
    QTabWidget,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from pathlib import Path

from core.extensions import (
    list_extensions, install_extension, install_extension_from_url,
    uninstall_extension, extensions_dir,
)

# 远程扩展目录：先试 raw（最新），失败回退 jsDelivr CDN（国内能访问）
CATALOG_URLS = [
    # jsDelivr CDN，国内友好
    "https://cdn.jsdelivr.net/gh/ITNeurn/IN-code-Pro@main/extensions_built/catalog.json",
    # raw，官方最新
    "https://raw.githubusercontent.com/ITNeurn/IN-code-Pro/main/extensions_built/catalog.json",
]


class _CatalogFetcher(QThread):
    """后台拉取远程扩展目录。"""
    done = pyqtSignal(list)
    failed = pyqtSignal(str)

    def run(self):
        last_err = None
        for url in CATALOG_URLS:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "IN-code-Pro"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                self.done.emit(data.get("extensions", []))
                return
            except Exception as e:
                last_err = e
                continue
        self.failed.emit(str(last_err))


class ExtensionsPage(QWidget):
    """扩展管理页面：两个标签（已装 / 可装）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        tabs = QTabWidget()
        layout.addWidget(tabs, 1)

        # === Tab 1: 已安装 ===
        installed_tab = QWidget()
        il = QVBoxLayout(installed_tab)
        self.list = QListWidget()
        il.addWidget(self.list, 1)

        info = QLabel(f"扩展目录：{extensions_dir()}")
        info.setStyleSheet("color: #666; font-size: 12px;")
        info.setWordWrap(True)
        il.addWidget(info)

        btn_row = QHBoxLayout()
        self.btn_install = QPushButton("本地安装（.zip / .incodeext）")
        self.btn_install.clicked.connect(self._on_install)
        btn_row.addWidget(self.btn_install)

        self.btn_install_url = QPushButton("粘贴 URL 安装")
        self.btn_install_url.clicked.connect(self._on_install_url)
        btn_row.addWidget(self.btn_install_url)

        self.btn_uninstall = QPushButton("卸载选中")
        self.btn_uninstall.clicked.connect(self._on_uninstall)
        btn_row.addWidget(self.btn_uninstall)
        il.addLayout(btn_row)
        tabs.addTab(installed_tab, "已安装")

        # === Tab 2: 可装（远程目录）===
        catalog_tab = QWidget()
        cl = QVBoxLayout(catalog_tab)
        self.catalog_list = QListWidget()
        cl.addWidget(self.catalog_list, 1)

        btn_row2 = QHBoxLayout()
        self.btn_install_catalog = QPushButton("安装选中")
        self.btn_install_catalog.clicked.connect(self._on_install_catalog)
        btn_row2.addWidget(self.btn_install_catalog)

        self.btn_refresh_catalog = QPushButton("刷新列表")
        self.btn_refresh_catalog.clicked.connect(self._fetch_catalog)
        btn_row2.addWidget(self.btn_refresh_catalog)
        cl.addLayout(btn_row2)

        self.catalog_status = QLabel("正在加载扩展目录…")
        self.catalog_status.setStyleSheet("color: #666; font-size: 12px;")
        cl.addWidget(self.catalog_status)
        tabs.addTab(catalog_tab, "可装扩展")

        self._catalog_data: list = []
        self._refresh()
        self._fetch_catalog()

    # --------------------------------------------------------- 已装列表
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

    # --------------------------------------------------------- 远程目录
    def _fetch_catalog(self):
        self.catalog_status.setText("正在加载扩展目录…")
        self._fetcher = _CatalogFetcher()
        self._fetcher.done.connect(self._on_catalog_done)
        self._fetcher.failed.connect(self._on_catalog_failed)
        self._fetcher.start()

    def _on_catalog_done(self, exts: list):
        self._catalog_data = exts
        self.catalog_list.clear()
        if not exts:
            self.catalog_status.setText("目录为空")
            return
        installed = {e.get("name") for e in list_extensions()}
        for ext in exts:
            name = ext.get("name", "?")
            installed_flag = "✓ 已装" if name in installed else "可安装"
            text = f"[{installed_flag}] {name}  v{ext.get('version', '?')}\n{ext.get('description', '')}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, ext)
            self.catalog_list.addItem(item)
        self.catalog_status.setText(f"共 {len(exts)} 个可用扩展")

    def _on_catalog_failed(self, err: str):
        self.catalog_status.setText(f"加载失败：{err}")

    def _on_install_catalog(self):
        item = self.catalog_list.currentItem()
        if not item:
            return
        ext = item.data(Qt.ItemDataRole.UserRole)
        url = ext.get("url") if isinstance(ext, dict) else None
        if not url:
            QMessageBox.warning(self, "没有 URL", "该扩展缺少下载地址")
            return
        try:
            info = install_extension_from_url(url)
            QMessageBox.information(
                self, "安装成功",
                f"已安装扩展：{info.get('name')} v{info.get('version')}\n"
                f"重启软件后生效。"
            )
            self._refresh()
            self._on_catalog_done(self._catalog_data)
        except Exception as e:
            QMessageBox.critical(self, "安装失败", str(e))

    # --------------------------------------------------------- 安装/卸载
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
            self._on_catalog_done(self._catalog_data)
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
            self._on_catalog_done(self._catalog_data)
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
            self._on_catalog_done(self._catalog_data)
        except Exception as e:
            QMessageBox.critical(self, "卸载失败", str(e))
