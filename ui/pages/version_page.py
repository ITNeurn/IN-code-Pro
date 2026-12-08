# -*- coding: utf-8 -*-
"""设置 - 版本信息页：显示版本 + 在线检查更新。

更新流程：主程序检测到新版本 → 启动独立 updater.exe → 主程序退出 →
updater 下载/校验/替换/重启主程序。这样主程序 UI 永远不会被下载堵住。
"""
import os
import sys
from pathlib import Path

from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QPushButton,
                             QMessageBox)

from config.settings import APP_VERSION, APP_NAME
from core.updater import UpdateWorker


class VersionPage(QWidget):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._worker: UpdateWorker | None = None

        lay = QVBoxLayout(self)
        lab = QLabel(f"软件版本：{APP_VERSION}")
        lab.setStyleSheet("font-size:15px;")
        lay.addWidget(lab)
        lay.addWidget(QLabel(f"{APP_NAME} —— 用自然语言逻辑学编程"))

        self.check_btn = QPushButton("检查更新")
        self.check_btn.clicked.connect(self._check)
        lay.addWidget(self.check_btn)

        self.stage_label = QLabel("")
        lay.addWidget(self.stage_label)
        lay.addStretch(1)

    def _check(self):
        if not getattr(sys, "frozen", False):
            QMessageBox.information(
                self, "在线更新", "源码运行不支持在线更新，请使用 git pull 获取最新代码。")
            return
        if self._worker and self._worker.isRunning():
            return
        self.check_btn.setEnabled(False)
        self._worker = UpdateWorker(self)
        self._worker.stage.connect(self.stage_label.setText)
        self._worker.no_update.connect(self._on_no_update)
        self._worker.need_update.connect(self._on_need_update)
        self._worker.failed.connect(self._on_failed)
        # ready 信号不再用（下载在主程序内的旧流程）
        self._worker.start()

    def _on_no_update(self):
        self.check_btn.setEnabled(True)
        self.stage_label.setText(f"当前已是最新版本（v{APP_VERSION}）")

    def _on_need_update(self, info: dict):
        asset = info["asset"]
        ret = QMessageBox.question(
            self, "发现新版本",
            f"发现新版本 v{info['latest']}（当前 v{APP_VERSION}）\n\n"
            f"更新包大小：{asset['size'] / 1048576:.1f} MB（增量包）\n\n"
            f"点击\"是\"后将启动独立更新器，主程序会自动退出。\n"
            f"更新过程由更新器独立窗口显示进度，不卡住主程序。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            self._launch_updater(asset["url"], info["latest"])
        else:
            self.check_btn.setEnabled(True)
            self.stage_label.setText("已取消更新")

    def _launch_updater(self, url: str, version: str):
        """启动独立 updater.exe，然后退出主程序。"""
        install_dir = Path(sys.executable).parent
        updater_exe = install_dir / "updater.exe"

        if not updater_exe.exists():
            # 兜底：旧版本没有 updater.exe，回退到旧的 bat 方式
            QMessageBox.warning(
                self, "更新器缺失",
                "未找到独立更新器 updater.exe，将回退到旧更新方式。\n"
                "建议手动下载完整包覆盖安装。")
            self.check_btn.setEnabled(True)
            return

        self.stage_label.setText("正在启动独立更新器…")

        # 启动 updater.exe（独立进程）
        import subprocess
        args = [
            str(updater_exe),
            "--url", url,
            "--version", version,
            "--install-dir", str(install_dir),
            "--exe-name", f"{APP_NAME}.exe",
        ]
        subprocess.Popen(args, cwd=str(install_dir))

        # 退出主程序（给 updater 让路）
        QMessageBox.information(
            self, "更新已启动",
            "独立更新器已启动，主程序将退出。\n"
            "请在更新器窗口中查看进度，更新完成后新版本会自动启动。")
        os._exit(0)

    def _on_failed(self, msg: str):
        self.check_btn.setEnabled(True)
        self.stage_label.setText(f"更新失败：{msg}")
