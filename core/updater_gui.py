# -*- coding: utf-8 -*-
"""
IN-code 独立更新器
==================
作为独立进程运行，主程序退出后由它接管：下载 → 校验 → 备份 → 替换 → 重启主程序。

用法：
    updater.exe --url <下载地址> --version <版本号> --install-dir <安装目录>

打包：PyInstaller 打成独立的 updater.exe，放在主程序同目录。
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import threading
import time
import zipfile
from pathlib import Path

import requests
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (QApplication, QDialog, QVBoxLayout, QHBoxLayout,
                             QLabel, QProgressBar, QPushButton, QTextEdit)

# 复用主程序的下载器和 DNS 补丁
sys.path.insert(0, str(Path(__file__).parent.parent))
from core.updater import Downloader, apply_dns_override, verify_package, backup_and_stage  # noqa: E402


def read_windows_proxy() -> str | None:
    """读 Windows 系统代理设置（注册表 HKCU Internet Settings）。

    返回 "http://127.0.0.1:7890" 形式的代理 URL；未启用返回 None。
    HypoMux / Clash / v2ray 等工具开"系统代理"模式时都会写到这里。
    """
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        )
        enable, _ = winreg.QueryValueEx(key, "ProxyEnable")
        if not enable:
            return None
        server, _ = winreg.QueryValueEx(key, "ProxyServer")
        winreg.CloseKey(key)
        # ProxyServer 可能是 "127.0.0.1:7890" 或 "http=127.0.0.1:7890;https=..."
        if "=" in server:
            # 分别提取 http/https
            parts = dict(p.split("=", 1) for p in server.split(";") if "=" in p)
            for scheme in ("https", "http"):
                if scheme in parts:
                    return f"http://{parts[scheme]}"
            return None
        return f"http://{server}"
    except Exception:
        return None


def apply_proxy_to_env():
    """把系统代理写到环境变量，requests 自动识别。"""
    proxy = read_windows_proxy()
    if proxy:
        os.environ["HTTP_PROXY"] = proxy
        os.environ["HTTPS_PROXY"] = proxy
        os.environ["http_proxy"] = proxy
        os.environ["https_proxy"] = proxy
    return proxy


def build_mirror_urls(original_url: str) -> list[str]:
    """把原始 GitHub 下载 URL 展开成多条镜像链路，按优先级排列。

    常用 GitHub 加速镜像（国内可直连）：
      - https://ghproxy.com/https://github.com/...
      - https://gh-proxy.com/github.com/...
      - https://mirror.ghproxy.com/https://github.com/...
      - https://ghfast.top/https://github.com/...
    """
    urls = [original_url]   # 原始链路永远第一个尝试
    # 只处理 github.com 的 release 下载链接
    if "github.com" not in original_url:
        return urls

    # 把原始 URL 变形
    u = original_url
    mirrors = [
        "https://ghproxy.com/",
        "https://mirror.ghproxy.com/",
        "https://gh-proxy.com/",
        "https://ghfast.top/",
    ]
    for prefix in mirrors:
        if "gh-proxy.com" in prefix:
            # gh-proxy.com 格式不同：直接接 github.com
            urls.append(prefix + u)
        else:
            # 其他代理：https://ghproxy.com/https://github.com/...
            urls.append(prefix + u)
    return urls


class UpdateThread(QThread):
    """下载 + 校验 + 备份 + 暂存，全部在后台线程跑。"""

    progress = pyqtSignal(int, int)        # 已下载, 总字节
    stage = pyqtSignal(str)                # 阶段提示
    log = pyqtSignal(str)                  # 详细日志
    finished_ok = pyqtSignal(Path)         # 暂存目录就绪
    failed = pyqtSignal(str)

    def __init__(self, url: str, version: str, install_dir: Path, parent=None):
        super().__init__(parent)
        self.url = url
        self.version = version
        self.install_dir = Path(install_dir)

    def run(self):
        try:
            apply_dns_override()
            staging = self.install_dir / "_update_staging"
            if staging.exists():
                shutil.rmtree(staging)
            staging.mkdir(parents=True, exist_ok=True)
            pkg = staging / "update.zip"

            # 多链路自动切换：原始链路失败时尝试镜像
            urls = build_mirror_urls(self.url)
            last_error = None
            for idx, url in enumerate(urls):
                tag = f"[{idx+1}/{len(urls)}]" + ("" if idx == 0 else " [镜像]")
                try:
                    self.stage.emit(f"{tag} 正在下载…")
                    self.log.emit(f"{tag} 尝试链路: {url[:80]}...")

                    # ---- 下载 ----
                    last = [0.0]
                    def _progress(done: int, total: int):
                        now = time.monotonic()
                        if done < total and now - last[0] < 0.1:
                            return
                        last[0] = now
                        self.progress.emit(done, total)

                    # 每次尝试前清空目标文件
                    if pkg.exists():
                        pkg.unlink()
                    dl = Downloader(url, pkg, on_progress=_progress)
                    dl.start()
                    self.log.emit(f"下载完成：{pkg.stat().st_size / 1024 / 1024:.1f} MB")
                    last_error = None
                    break   # 成功，跳出循环
                except Exception as e:
                    last_error = e
                    self.log.emit(f"{tag} 失败: {e}")
                    continue

            if last_error:
                raise last_error

            # ---- 校验 ----
            self.stage.emit("正在校验更新包…")
            files = verify_package(pkg, staging / "files")
            self.log.emit(f"校验通过：{len(files)} 个文件")

            # ---- 备份 + 暂存 ----
            self.stage.emit("正在比对本地文件…")
            changed, skipped = backup_and_stage(files, self.install_dir)
            self.log.emit(f"需替换 {changed} 个文件，跳过 {skipped} 个未变化文件")

            if changed == 0:
                self.failed.emit("更新包内容与本地文件一致，无需更新")
                return

            self.finished_ok.emit(staging)
        except Exception as e:
            self.failed.emit(str(e))


class ApplyThread(QThread):
    """主程序退出后，替换文件并重启主程序。"""

    progress = pyqtSignal(int, int)
    stage = pyqtSignal(str)
    finished_ok = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, staging: Path, install_dir: Path, exe_name: str, parent=None):
        super().__init__(parent)
        self.staging = Path(staging)
        self.install_dir = Path(install_dir)
        self.exe_name = exe_name

    def run(self):
        try:
            src = self.staging / "files"
            # 逐个文件复制（带进度）
            files = [p for p in src.rglob("*") if p.is_file()]
            total = len(files)
            for i, f in enumerate(files):
                rel = f.relative_to(src)
                dst = self.install_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst)
                self.progress.emit(i + 1, total)

            # 清理暂存
            shutil.rmtree(self.staging, ignore_errors=True)

            # 重启主程序
            self.stage.emit("正在启动新版本…")
            exe = self.install_dir / self.exe_name
            if exe.exists():
                import subprocess
                subprocess.Popen([str(exe)], cwd=str(self.install_dir))
            self.finished_ok.emit()
        except Exception as e:
            self.failed.emit(str(e))


class UpdaterWindow(QDialog):
    """独立更新器窗口：进度条 + 阶段提示 + 日志。"""

    def __init__(self, url: str, version: str, install_dir: str, exe_name: str):
        super().__init__()
        self.setWindowTitle(f"IN-code 更新器 v{version}")
        self.setFixedSize(520, 360)
        self.install_dir = Path(install_dir)
        self.exe_name = exe_name
        self._staging: Path | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # 标题
        title = QLabel(f"正在更新到 v{version}")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        layout.addWidget(title)

        # 阶段提示
        self.stage_label = QLabel("准备中…")
        self.stage_label.setStyleSheet("color: #888;")
        layout.addWidget(self.stage_label)

        # 下载进度条
        self.dl_progress = QProgressBar()
        self.dl_progress.setRange(0, 100)
        self.dl_progress.setValue(0)
        layout.addWidget(self.dl_progress)

        # 替换进度条
        self.apply_progress = QProgressBar()
        self.apply_progress.setRange(0, 100)
        self.apply_progress.setValue(0)
        self.apply_progress.setVisible(False)
        layout.addWidget(self.apply_progress)

        # 日志区
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setStyleSheet("background: rgba(0,0,0,0.3); font-size: 11px;")
        layout.addWidget(self.log_view, 1)

        # 按钮行
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_close = QPushButton("关闭")
        self.btn_close.clicked.connect(self.close)
        self.btn_close.setVisible(False)
        btn_row.addWidget(self.btn_close)
        layout.addLayout(btn_row)

        # 启动下载线程
        self.worker = UpdateThread(url, version, self.install_dir, self)
        self.worker.progress.connect(self._on_dl_progress)
        self.worker.stage.connect(self.stage_label.setText)
        self.worker.log.connect(self._append_log)
        self.worker.finished_ok.connect(self._on_ready_to_apply)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_dl_progress(self, done: int, total: int):
        pct = int(done * 100 / total) if total else 0
        self.dl_progress.setValue(pct)
        mb_done = done / 1024 / 1024
        mb_total = total / 1024 / 1024
        self.stage_label.setText(f"正在下载… {mb_done:.1f} / {mb_total:.1f} MB ({pct}%)")

    def _on_ready_to_apply(self, staging: Path):
        """下载校验完成，等主程序退出后替换。"""
        self._staging = staging
        self.stage_label.setText("更新包就绪，请等待主程序退出后自动替换…")
        self.dl_progress.setVisible(False)
        self.apply_progress.setVisible(True)

        # 启动替换线程
        self.applier = ApplyThread(staging, self.install_dir, self.exe_name, self)
        self.applier.progress.connect(
            lambda d, t: self.apply_progress.setValue(int(d * 100 / t)))
        self.applier.stage.connect(self.stage_label.setText)
        self.applier.finished_ok.connect(self._on_apply_done)
        self.applier.failed.connect(self._on_failed)
        self.applier.start()

    def _on_apply_done(self):
        self.stage_label.setText("更新完成！新版本已启动。")
        self.btn_close.setVisible(True)
        # 3 秒后自动关闭
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(3000, self.close)

    def _on_failed(self, msg: str):
        self.stage_label.setText(f"更新失败：{msg}")
        self._append_log(f"[错误] {msg}")
        self._append_log("")
        self._append_log("提示：国内直连 GitHub CDN 经常被墙。")
        self._append_log("请手动下载更新包：")
        self._append_log(f"  {self.worker.url}")
        self._append_log("")
        self._append_log("已为你打开浏览器到 Release 页面，并复制了下载链接。")

        # 复制下载链接到剪贴板
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.worker.url)

        # 自动打开浏览器到 Release 页面
        import webbrowser
        release_url = self.worker.url.replace(
            "/releases/download/", "/releases/tag/").rsplit("/", 1)[0]
        webbrowser.open(release_url)

        self.btn_close.setVisible(True)

    def _append_log(self, line: str):
        self.log_view.append(line)


def is_admin() -> bool:
    """检测当前进程是否有管理员权限。"""
    try:
        import ctypes
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    """用 ShellExecuteW 以管理员身份重新启动自己。"""
    import ctypes
    params = " ".join(f'"{a}"' for a in sys.argv[1:])
    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, params, None, 1)  # SW_SHOWNORMAL
    if ret <= 32:
        # 用户取消了 UAC 或提权失败
        sys.exit(1)
    sys.exit(0)


def main():
    # 安装在 Program Files 时需要管理员权限才能替换文件
    if not is_admin():
        relaunch_as_admin()

    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--install-dir", required=True)
    parser.add_argument("--exe-name", default="IN-code.exe")
    args = parser.parse_args()

    # 启动时读取系统代理并注入环境变量（必须在 requests 任何调用之前）
    proxy = apply_proxy_to_env()

    app = QApplication(sys.argv)
    win = UpdaterWindow(args.url, args.version, args.install_dir, args.exe_name)
    if proxy:
        win._append_log(f"[代理] 已启用系统代理: {proxy}")
    else:
        win._append_log("[代理] 未检测到系统代理，直连 GitHub")
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
