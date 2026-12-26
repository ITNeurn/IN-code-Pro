# -*- coding: utf-8 -*-
"""
多格式程序解包器
================
支持的打包工具：
  1. PyInstaller（4/5/6，onefile / onedir）—— 解析 CArchive，自动解 PYZ、base_library.zip
  2. Electron（asar 归档）—— 解析 resources/app.asar，还原里面的 JS/HTML/CSS 源码
  3. cx_Freeze / py2exe / Nuitka / PyOxidizer —— 识别并给出可操作的处理建议
  4. 普通 PE —— 输出 PE 头信息（位数、子系统、节表），便于判断下一步

设计原则：不论什么格式，都给出有意义的输出，不再出现「不是 PyInstaller 打包的 exe」这种死路。
"""
from __future__ import annotations

import json
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

# PyInstaller CArchive 魔数
PYINST_MAGIC = b"MEI\014\013\012\013\016"
COOKIE_SIZE = 88


@dataclass
class ExtractResult:
    """解包结果。"""
    ok: bool
    packer: str = ""              # 识别出的打包工具
    out_dir: Path | None = None
    files: dict[str, Path] = field(default_factory=dict)
    logs: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str = ""


# ================================================================ PE 基础解析
def pe_info(exe_path: Path) -> dict:
    """轻量 PE 头解析（不依赖 pefile）。失败返回 {}。"""
    try:
        data = exe_path.read_bytes()[:0x400]
    except OSError:
        return {}
    if len(data) < 0x40 or data[:2] != b"MZ":
        return {}
    try:
        pe_off = struct.unpack("<I", data[0x3C:0x40])[0]
        if data[pe_off:pe_off + 4] != b"PE\0\0":
            return {}
        machine, nsec = struct.unpack("<HH", data[pe_off + 4:pe_off + 8])
        opt_magic = struct.unpack("<H", data[pe_off + 24:pe_off + 26])[0]
        subsystem = 0
        if opt_magic == 0x10B:        # PE32
            subsystem = struct.unpack("<H", data[pe_off + 24 + 68:pe_off + 24 + 70])[0]
            bits = 32
        elif opt_magic == 0x20B:      # PE32+
            subsystem = struct.unpack("<H", data[pe_off + 24 + 68:pe_off + 24 + 70])[0]
            bits = 64
        else:
            bits = 0
        return {"bits": bits, "sections": nsec, "subsystem": subsystem,
                "machine": hex(machine)}
    except Exception:
        return {}


def _strings_in(data: bytes, needles: tuple[bytes, ...]) -> bool:
    low = data.lower()
    return any(n.lower() in low for n in needles)


def detect_packer(path: Path) -> tuple[str, list[str]]:
    """识别打包工具。返回 (名称, 说明行)。"""
    notes: list[str] = []
    try:
        data = path.read_bytes()
    except OSError as e:
        return "未知", [f"读取失败：{e}"]

    tail = data[-2_000_000:]

    if PYINST_MAGIC in tail:
        return "PyInstaller", ["检测到 PyInstaller CArchive 归档"]

    # Electron：exe 同级 resources/app.asar
    asar = path.parent / "resources" / "app.asar"
    if asar.is_file():
        return "Electron", [f"检测到 Electron 应用：{asar}"]

    if _strings_in(tail, (b"nuitka", b"__nuitka", b"Nuitka")):
        return "Nuitka", [
            "检测到 Nuitka 打包（Python 被编译成 C 后再编译为机器码）",
            "说明：Nuitka 把 Python 编译为原生机器码，无法还原成 .py 源码，",
            "     可尝试 strings 提取常量，或用 Ghidra / IDA 逆向机器码。",
        ]
    if _strings_in(tail, (b"py2exe", b"PYTHON26.DLL", b"py2exe_")) or \
            (path.parent / "library.zip").is_file():
        kind = "py2exe" if _strings_in(tail, (b"py2exe",)) else "cx_Freeze"
        return kind, [
            f"检测到 {kind} 打包",
            "处理建议：同目录下的 library.zip / *.pyd 里就是 Python 字节码，",
            "         可直接用「反编译整个目录」还原源码。",
        ]
    if _strings_in(tail, (b"pyoxidizer", b"PYOXIDIZER")):
        return "PyOxidizer", [
            "检测到 PyOxidizer 打包（模块被嵌入 exe 的资源段并可能加密）",
            "说明：需要专用工具提取，普通解包难以还原。",
        ]
    if b"python3" in tail.lower() and (path.parent / "python3.dll").exists():
        return "嵌入式 Python", [
            "检测到同目录带 python3.dll 的嵌入式 Python 程序",
            "处理建议：同目录的 *.pyc / *.pyd 可直接反编译。",
        ]

    info = pe_info(path)
    if info:
        notes = [f"普通 {info.get('bits') or '?'} 位 PE 可执行文件",
                 f"节数量 {info.get('sections')}，机器类型 {info.get('machine')}",
                 "未检测到已知的 Python / Electron 打包特征。"]
        return "PE", notes
    return "未知", ["无法识别的文件格式"]


# ================================================================ PyInstaller
def find_cookie(exe_path: Path) -> tuple | None:
    """搜索 PyInstaller cookie，返回 (cookie_offset, toc_offset, toc_size, pyvers)。"""
    data = exe_path.read_bytes()
    idx = data.rfind(PYINST_MAGIC)
    if idx < 0:
        return None
    try:
        pkg_len, toc_offset, toc_size, pyvers = struct.unpack(
            "!iiii", data[idx + 8:idx + 24])
        return (idx, toc_offset, toc_size, pyvers)
    except struct.error:
        return None


def extract_pyinstaller(exe_path: Path, out_dir: Path,
                        progress_cb=None) -> ExtractResult:
    """解包 PyInstaller exe：CArchive → 文件；随后自动解 PYZ 与 base_library.zip。"""
    res = ExtractResult(ok=False, packer="PyInstaller", out_dir=out_dir)
    data = exe_path.read_bytes()
    cookie = find_cookie(exe_path)
    if cookie is None:
        res.error = "找不到 PyInstaller CArchive 魔数"
        return res
    cookie_offset, toc_offset, toc_size, pyvers = cookie
    try:
        pkg_len = struct.unpack("!i", data[cookie_offset + 8:cookie_offset + 12])[0]
    except struct.error:
        res.error = "CArchive cookie 损坏"
        return res

    archive_start = cookie_offset + COOKIE_SIZE - pkg_len
    toc_abs = archive_start + toc_offset
    if toc_abs <= 0 or toc_abs + toc_size > len(data):
        # 兼容 PyInstaller 6：cookie 结构里 pkg_len 位置可能不同，退回用魔数位置推算
        toc_abs = cookie_offset - toc_size
    if toc_abs <= 0 or toc_abs + toc_size > len(data):
        res.error = "TOC 越界，归档结构异常"
        return res

    res.logs.append(f"CArchive：起始 {archive_start}，TOC {toc_abs}（{toc_size} 字节），"
                    f"Python {pyvers // 100}.{pyvers % 100}")

    out_dir.mkdir(parents=True, exist_ok=True)
    pos, end = toc_abs, min(toc_abs + toc_size, len(data))
    count = 0
    while pos + 18 <= end:
        entry_size, entry_offset, comp_size, uncomp_size = struct.unpack(
            "!iiii", data[pos:pos + 16])
        if entry_size <= 0:
            break
        compress_flag = data[pos + 16]
        type_code = chr(data[pos + 17])
        name = data[pos + 18:pos + 82].split(b"\0", 1)[0].decode("utf-8", errors="replace")
        pos += entry_size

        if not name:
            continue
        file_offset = archive_start + entry_offset
        if file_offset < 0 or file_offset + comp_size > len(data):
            continue
        payload = data[file_offset:file_offset + comp_size]
        if compress_flag:
            try:
                payload = zlib.decompress(payload)
            except zlib.error:
                pass   # 标记压缩但实际未压缩

        rel = name.replace("\\", "/").lstrip("/")
        target = out_dir / rel
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
        except OSError as e:
            res.warnings.append(f"写入 {rel} 失败：{e}")
            continue
        res.files[name] = target
        count += 1

        # 入口脚本（type='s'）在 PyInstaller 6 里是无扩展名的 marshal 代码对象，
        # 额外写一份 .pyc，让反编译器和文件树能直接识别
        if type_code == "s" or not Path(rel).suffix:
            try:
                from .decompiler import wrap_marshal_as_pyc
                pyc_bytes = wrap_marshal_as_pyc(payload)
                if pyc_bytes:
                    pyc_target = target.with_name(target.name + ".pyc")
                    pyc_target.write_bytes(pyc_bytes)
                    res.files[name + ".pyc"] = pyc_target
                    result_entry = pyc_target
                    res.logs.append(f"入口脚本：{rel} → {pyc_target.name}")
            except Exception:
                pass

        if progress_cb and count % 50 == 0:
            progress_cb(f"[解包] 已写出 {count} 个文件…")

    res.logs.append(f"CArchive 解出 {count} 个文件")

    # 加密 PYZ 检测
    for name in res.files:
        if "crypto_key" in name.lower():
            res.warnings.append(
                "检测到 pyimod00_crypto_key：该程序使用了 PYZ 加密，"
                "PYZ 里的模块是 AES 加密的，内置解包无法还原，需要专用工具解密。")

    # 自动解 PYZ
    from .decompiler import unpack_pyz
    pyz_files = [p for p in out_dir.rglob("*.pyz")]
    for pyz in pyz_files:
        try:
            written = unpack_pyz(pyz, out_dir / "_pyz")
            res.logs.append(f"PYZ：{pyz.name} → 解出 {len(written)} 个模块")
        except Exception as e:
            res.warnings.append(f"PYZ {pyz.name} 解包失败：{e}")

    # 自动解 base_library.zip（标准库字节码）
    for z in out_dir.rglob("base_library.zip"):
        try:
            import zipfile
            target = out_dir / "_stdlib"
            with zipfile.ZipFile(z) as zf:
                zf.extractall(target)
            res.logs.append(f"stdlib：{z.name} → 解出 {len(list(target.rglob('*.pyc')))} 个 .pyc")
        except Exception as e:
            res.warnings.append(f"base_library.zip 解包失败：{e}")

    res.ok = count > 0
    if not res.ok:
        res.error = "归档里没有可写出的文件"
    return res


# ================================================================ Electron ASAR
def extract_asar(asar_path: Path, out_dir: Path,
                 progress_cb=None) -> ExtractResult:
    """解析 Electron 的 app.asar 归档，还原前端源码（JS/HTML/CSS/JSON）。"""
    res = ExtractResult(ok=False, packer="Electron", out_dir=out_dir)
    try:
        raw = asar_path.read_bytes()
    except OSError as e:
        res.error = f"读取 asar 失败：{e}"
        return res

    # ASAR 头：4 字节(固定 4) + 4 字节(头部长度) + 4 字节(固定 4) + 4 字节(JSON 长度)
    if len(raw) < 16:
        res.error = "asar 文件过短"
        return res
    try:
        header_len = struct.unpack("<I", raw[4:8])[0]
        json_len = struct.unpack("<I", raw[12:16])[0]
        index = json.loads(raw[16:16 + json_len].decode("utf-8"))
    except Exception as e:
        res.error = f"asar 头解析失败：{e}"
        return res

    data_start = 8 + header_len          # 文件数据区起点
    out_dir.mkdir(parents=True, exist_ok=True)
    res.logs.append(f"asar：头部 {header_len} 字节，数据区起点 {data_start}")

    written = 0

    def walk(node: dict, rel: str):
        nonlocal written
        for name, meta in (node.get("files") or {}).items():
            path_str = f"{rel}/{name}" if rel else name
            if "files" in meta:
                walk(meta, path_str)
                continue
            target = out_dir / path_str
            target.parent.mkdir(parents=True, exist_ok=True)
            if meta.get("unpacked"):
                # 真实文件在 app.asar.unpacked/ 下
                src = asar_path.parent / (asar_path.name + ".unpacked") / path_str
                try:
                    target.write_bytes(src.read_bytes())
                    written += 1
                except OSError:
                    res.warnings.append(f"未找到 unpacked 文件：{path_str}")
                continue
            try:
                offset = int(meta.get("offset", 0))
                size = int(meta.get("size", 0))
                target.write_bytes(raw[data_start + offset:data_start + offset + size])
                written += 1
            except Exception as e:
                res.warnings.append(f"提取 {path_str} 失败：{e}")

    walk(index, "")
    res.logs.append(f"asar 解出 {written} 个文件")
    res.ok = written > 0
    if not res.ok:
        res.error = "asar 内没有文件"
    return res


# ================================================================ 统一入口
def extract_any(path: Path, out_dir: Path, progress_cb=None) -> ExtractResult:
    """识别格式并解包。"""
    path = Path(path)
    kind, notes = detect_packer(path)
    if progress_cb:
        progress_cb(f"[识别] {kind}")
    for n in notes:
        if progress_cb:
            progress_cb(f"[识别] {n}")

    if kind == "PyInstaller":
        res = extract_pyinstaller(path, out_dir, progress_cb)
    elif kind == "Electron":
        asar = path.parent / "resources" / "app.asar"
        res = extract_asar(asar, out_dir, progress_cb)
    else:
        res = ExtractResult(ok=False, packer=kind, out_dir=out_dir)
        res.logs.extend(notes)
        res.error = (f"这是 {kind} 打包的程序，内置解包器不支持直接还原。"
                     if kind != "未知" else "无法识别的文件格式。")
        if kind in ("py2exe", "cx_Freeze", "嵌入式 Python"):
            res.error += "\n提示：同目录下的 .pyc / library.zip 可以直接用「反编译整个目录」处理。"

    res.packer = kind
    res.logs = notes + res.logs
    return res


# ---------------------------------------------------------------- 兼容旧接口
def extract_exe(exe_path: Path, out_dir: Path) -> dict:
    """旧接口：仅 PyInstaller，返回 {文件名: Path}。"""
    res = extract_pyinstaller(Path(exe_path), Path(out_dir))
    if not res.ok:
        raise ValueError(res.error or "解包失败")
    return res.files


def find_python_main(extracted: dict[str, Path]) -> Path | None:
    """从解包结果中找最可能的用户入口 .pyc。"""
    candidates = []
    for name, path in extracted.items():
        if not name.endswith(".pyc"):
            continue
        base = Path(name).name
        if base.startswith(("pyi-", "_pyi", "pyiboot", "pyimod")):
            continue
        if "base_library" in name:
            continue
        candidates.append((name, path))
    if not candidates:
        return None
    for name, path in candidates:
        if "/" not in name:
            return path
    return candidates[0][1]
