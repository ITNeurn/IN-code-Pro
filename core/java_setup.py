# -*- coding: utf-8 -*-
"""JDK 环境自动安装。

检测顺序：PATH → JAVA_HOME → runtime/jdk
缺失时从 Adoptium Temurin 21 下载免安装 zip（Windows x64），解压到 runtime/jdk。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import urllib.request
import zipfile
from pathlib import Path

# Adoptium Temurin 21 LTS Windows x64 zip（免安装）
JDK_URL = (
    "https://api.adoptium.net/v3/binary/latest/21/ga/windows/x64/jdk/hotspot/normal/eclipse"
)

RUNTIME_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "runtime"
JDK_DIR = RUNTIME_DIR / "jdk"


def bundled_java() -> tuple[str | None, str | None]:
    """找内置 runtime/jdk 下的 javac / java。"""
    bin_dir = JDK_DIR / "bin"
    javac = bin_dir / "javac.exe"
    java = bin_dir / "java.exe"
    return (str(javac) if javac.exists() else None,
            str(java) if java.exists() else None)


def find_java() -> tuple[str | None, str | None]:
    """查找 JDK：先 PATH，再 JAVA_HOME，最后内置 runtime/jdk。"""
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    home = os.environ.get("JAVA_HOME")
    if home:
        bin_dir = Path(home) / "bin"
        javac = javac or (str(bin_dir / "javac.exe") if (bin_dir / "javac.exe").exists() else None)
        java = java or (str(bin_dir / "java.exe") if (bin_dir / "java.exe").exists() else None)
    if javac and java:
        return javac, java
    return bundled_java()


def is_java_ready() -> bool:
    """Java 环境是否就绪。"""
    javac, java = find_java()
    return bool(javac and java)


def ensure_java(on_log=None) -> bool:
    """确保 JDK 可用：已就绪返回 True；否则下载并解压到 runtime/jdk。"""
    def _log(msg: str):
        if on_log:
            try:
                on_log(msg)
            except Exception:
                pass

    if is_java_ready():
        _log("Java 环境已就绪。")
        return True

    if JDK_DIR.exists() and (JDK_DIR / "bin" / "javac.exe").exists():
        _log("内置 JDK 已解压。")
        return True

    _log("未检测到 JDK，开始自动下载 Eclipse Temurin 21（约 190 MB）…")
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = RUNTIME_DIR / "jdk.zip"

    try:
        urllib.request.urlretrieve(JDK_URL, zip_path)
        _log("下载完成，解压中…")
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(RUNTIME_DIR)
        # 解压后是 jdk-21.x.x+y 目录，重命名为 jdk
        for d in RUNTIME_DIR.iterdir():
            if d.is_dir() and d.name.lower().startswith("jdk-"):
                if JDK_DIR.exists():
                    shutil.rmtree(JDK_DIR)
                d.rename(JDK_DIR)
                break
        zip_path.unlink(missing_ok=True)
        ok = is_java_ready()
        _log("Java 环境安装完成。" if ok else "Java 安装失败，请手动安装 JDK 17+。")
        return ok
    except Exception as e:
        _log(f"Java 自动安装失败：{e}")
        return False


def ensure_java_async(on_log=None, on_done=None):
    """异步安装（不阻塞 UI）。"""
    def _run():
        ok = ensure_java(on_log=on_log)
        if on_done:
            try:
                on_done(ok)
            except Exception:
                pass
    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t
