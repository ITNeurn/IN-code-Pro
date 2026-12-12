# -*- coding: utf-8 -*-
"""
PyInstaller exe 解包器
=====================
解析 PyInstaller 自解压 exe 的 CArchive 结构，把所有文件解出来到指定目录。

不依赖 pyinstxtractor 外部库，纯标准库实现，支持 PyInstaller 4+/5+/6+ 生成的 onefile / onedir exe。

CArchive 结构（简化版）：
    exe 尾部有一个 "MEI\014\013\012\013\016" 魔数 + TOC 偏移 + TOC 大小
    TOC 是一系列定长记录（每条 88 字节），每条描述一个文件：
        - 原始文件名（相对路径）
        - 在归档中的偏移
        - 压缩大小
        - 未压缩大小
        - 压缩标志
        - 类型标识（PYSOURCE/PYZ/BINARY/DATA）
"""
import struct
import zlib
from pathlib import Path

# PyInstaller CArchive 魔数（末尾 24 字节中的定位标记）
PYINST_MAGIC = b"MEI\014\013\012\013\016"
# TOC 每条记录长度（PyInstaller 4+）
# (entry_size:4) (entry_offset:4) (compressed_size:4) (uncompressed_size:4) (compress_flag:1) (type_code:1) (name:64) = 82
# 实际是 88 字节（6 字节对齐）
TOC_ENTRY_SIZE = 88
# 末尾 cookie 长度（PyInstaller 4+）
# (magic:8) (package_len:4) (toc_offset:4) (toc_size:4) (pyvers:4) (pylibname:64) ≈ 88
COOKIE_SIZE = 88


def find_cookie(exe_path: Path) -> tuple | None:
    """在 exe 末尾搜索 PyInstaller cookie，返回 (cookie_offset, toc_offset, toc_size, pyvers)。"""
    data = exe_path.read_bytes()
    idx = data.rfind(PYINST_MAGIC)
    if idx < 0:
        return None
    # cookie 从 magic 开始解析
    cookie_start = idx
    try:
        magic = data[cookie_start:cookie_start + 8]
        pkg_len, toc_offset, toc_size, pyvers = struct.unpack("!iiii", data[cookie_start + 8:cookie_start + 24])
        # PyInstaller 6 的 cookie 结构略不同，但 magic + 4 个 int 基本一致
        return (cookie_start, toc_offset, toc_size, pyvers)
    except struct.error:
        return None


def extract_exe(exe_path: Path, out_dir: Path) -> dict:
    """
    把 exe 解包到 out_dir。

    返回 {文件名: Path} 字典，失败抛 ValueError。
    """
    data = exe_path.read_bytes()
    cookie = find_cookie(exe_path)
    if cookie is None:
        raise ValueError("不是 PyInstaller 打包的 exe（找不到 CArchive 魔数）")
    cookie_offset, toc_offset, toc_size, pyvers = cookie

    # TOC 起点 = exe 头(0) + toc_offset（相对整个 CArchive 起点，CArchive 起点在 exe 头的某个位置）
    # 在 PyInstaller 里，CArchive 起点 = cookie_offset + COOKIE_SIZE - pkg_len
    pkg_len = struct.unpack("!i", data[cookie_offset + 8:cookie_offset + 12])[0]
    archive_start = cookie_offset + COOKIE_SIZE - pkg_len

    toc_abs = archive_start + toc_offset
    if toc_abs + toc_size > len(data):
        raise ValueError("TOC 越界，不是有效的 PyInstaller exe")

    out_dir.mkdir(parents=True, exist_ok=True)
    extracted: dict[str, Path] = {}

    pos = toc_abs
    end = toc_abs + toc_size
    while pos + TOC_ENTRY_SIZE <= end:
        entry_size, entry_offset, comp_size, uncomp_size = struct.unpack("!iiii", data[pos:pos + 16])
        compress_flag = data[pos + 16]
        type_code = chr(data[pos + 17])
        name = data[pos + 18:pos + 18 + 64].split(b"\0", 1)[0].decode("utf-8", errors="replace")
        if entry_size == 0:
            break
        # 解出文件
        file_offset = archive_start + entry_offset
        payload = data[file_offset:file_offset + comp_size]
        if compress_flag:
            try:
                payload = zlib.decompress(payload)
            except zlib.error:
                # 有些条目压缩但实际没压，跳过
                pass
        # 写盘
        rel_name = name.replace("\\", "/").lstrip("/")
        if not rel_name:
            pos += entry_size
            continue
        target = out_dir / rel_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        extracted[name] = target
        pos += entry_size

    return extracted


def find_python_main(extracted: dict[str, Path]) -> Path | None:
    """从解包结果中找最可能的"用户入口 .pyc"（一般在根目录、名字非 'pyi-' 开头）。"""
    candidates = []
    for name, path in extracted.items():
        if not name.endswith(".pyc"):
            continue
        base = Path(name).name
        if base.startswith(("pyi-", "_pyi", "pyiboot", "pyimod")):
            continue
        candidates.append((name, path))
    # 优先：不是 base_library.zip、不是 PYZ 内部的
    candidates = [c for c in candidates if "base_library" not in c[0]]
    if not candidates:
        return None
    # 优先返回根目录的（最像 main.pyc）
    for name, path in candidates:
        if "/" not in name:
            return path
    return candidates[0][1]
