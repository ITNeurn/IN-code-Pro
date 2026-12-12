# -*- coding: utf-8 -*-
"""
扩展系统
========
扩展是放在 ~/.incode_pro/extensions/<name>/ 下的 zip 解压目录，
启动时自动扫描并加载。

每个扩展目录结构：
    ~/.incode_pro/extensions/<name>/
        manifest.json       # {"name": "xxx", "version": "1.0.0", "description": "...", "entry": "main.py"}
        main.py             # 扩展入口（可选）
        ...其他资源文件

启动时所有扩展的 main.py 会被 import，扩展自己注册 UI 钩子即可。
"""
import json
import sys
from pathlib import Path


def extensions_dir() -> Path:
    """扩展根目录。"""
    p = Path.home() / ".incode_pro" / "extensions"
    p.mkdir(parents=True, exist_ok=True)
    return p


def list_extensions() -> list[dict]:
    """列出已安装的所有扩展。"""
    items = []
    for d in sorted(extensions_dir().iterdir()):
        if not d.is_dir():
            continue
        manifest = d / "manifest.json"
        if not manifest.exists():
            continue
        try:
            info = json.loads(manifest.read_text(encoding="utf-8"))
            info["_dir"] = str(d)
            items.append(info)
        except (json.JSONDecodeError, OSError):
            continue
    return items


def install_extension(zip_path: Path) -> dict:
    """
    从本地 zip 安装扩展。

    zip 解压后必须包含一个 manifest.json。
    返回扩展信息。已存在同名扩展会覆盖。
    """
    import zipfile
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        manifest_names = [n for n in names if n.endswith("manifest.json")]
        if not manifest_names:
            raise ValueError("zip 内缺少 manifest.json，不是有效的扩展包")
        manifest_data = json.loads(zf.read(manifest_names[0]).decode("utf-8"))
        ext_name = manifest_data.get("name")
        if not ext_name:
            raise ValueError("manifest.json 缺少 name 字段")
        target = extensions_dir() / ext_name
        if target.exists():
            import shutil
            shutil.rmtree(target)
        target.mkdir(parents=True)
        zf.extractall(target)
        mn = manifest_names[0]
        if "/" in mn:
            subdir = target / mn.split("/")[0]
            import shutil
            for item in subdir.iterdir():
                shutil.move(str(item), str(target / item.name))
            shutil.rmtree(subdir)
        return manifest_data


def install_extension_from_url(url: str, progress_cb=None) -> dict:
    """
    直接从 GitHub Release asset URL 下载并安装扩展。

    复用 updater 的下载逻辑（4 线程 + 进度回调）。
    下载到 ~/.incode_pro/extensions_staging/<ext>.zip 后调用 install_extension。
    progress_cb: 可选回调 (bytes_downloaded, total_bytes) -> None
    """
    import urllib.request
    import shutil
    staging = Path.home() / ".incode_pro" / "extensions_staging"
    staging.mkdir(parents=True, exist_ok=True)
    # 从 URL 推断文件名
    fname = url.split("?")[0].split("/")[-1] or "extension.zip"
    if not fname.endswith((".zip", ".incodeext")):
        fname = fname + ".zip"
    local = staging / fname
    # 复用 updater 的下载实现
    req = urllib.request.Request(url, headers={"User-Agent": "IN-code-Pro"})
    with urllib.request.urlopen(req) as resp, open(local, "wb") as f:
        total = int(resp.headers.get("Content-Length", 0))
        downloaded = 0
        while True:
            chunk = resp.read(64 * 1024)
            if not chunk:
                break
            f.write(chunk)
            downloaded += len(chunk)
            if progress_cb:
                try:
                    progress_cb(downloaded, total)
                except Exception:
                    pass
    try:
        return install_extension(local)
    finally:
        # 下载完的 zip 可以留着做缓存，不删
        pass


def uninstall_extension(name: str):
    """卸载扩展。"""
    import shutil
    target = extensions_dir() / name
    if target.exists():
        shutil.rmtree(target)


def load_all_extensions():
    """启动时调用：把所有扩展目录加进 sys.path，并 import 它们的 entry。"""
    for ext in list_extensions():
        ext_dir = Path(ext["_dir"])
        entry = ext.get("entry", "main.py")
        entry_file = ext_dir / entry
        if not entry_file.exists():
            continue
        # 加进 sys.path
        if str(ext_dir) not in sys.path:
            sys.path.insert(0, str(ext_dir))
        # import
        try:
            module_name = f"ext_{ext['name']}"
            __import__(entry[:-3])   # 去掉 .py
        except Exception as e:
            print(f"[扩展] 加载 {ext['name']} 失败: {e}")
