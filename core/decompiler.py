# -*- coding: utf-8 -*-
"""
完整反编译引擎
==============
支持三级策略（从好到兜底），保证任何情况下都能看到可读内容：

  1. pycdc（Decompyle++）—— 支持到 Python 3.12/3.13，能还原接近原始的源码
     查找顺序：<程序目录>/tools/pycdc/pycdc.exe → ~/.incode_pro/tools/pycdc/pycdc.exe
               → 系统 PATH 中的 pycdc
  2. uncompyle6 / decompyle3 —— 纯 Python 实现，仅支持 Python ≤ 3.8 的 pyc
  3. 内置还原器 —— 基于 dis 字节码反汇编 + 代码对象结构还原，
     与 Python 版本无关，永远可用（输出可读的伪源码 + 完整反汇编）

另外提供 PYZ 归档解包：PyInstaller 把绝大多数模块塞进 PYZ-00.pyz，
不解包就只能看到根目录几个 .pyc，所以「完整反编译」必须先解 PYZ。
"""
from __future__ import annotations

import dis
import importlib.util
import io
import marshal
import struct
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

CODE_TYPE = type((lambda: 0).__code__)

# 二进制扩展名（无法当文本打开，需要特殊处理）
BINARY_EXTS = {".pyd", ".dll", ".so", ".dylib", ".exe", ".bin", ".dat",
               ".pdb", ".lib", ".a", ".o", ".obj", ".zip", ".pyz", ".ico"}

# pyc 魔数（低 16 位）→ Python 版本
_MAGIC_HINT = {
    0x0D33: "3.6", 0x0D42: "3.7", 0x0D55: "3.8", 0x0D61: "3.9",
    0x0D6F: "3.10", 0x0DA7: "3.11", 0x0DCB: "3.12", 0x0DF3: "3.13",
    0xF303: "2.7", 0x0C3B: "3.5", 0x0C2A: "3.4",
}


@dataclass
class DecompileResult:
    """反编译结果。"""
    ok: bool
    text: str = ""
    method: str = ""            # pycdc / uncompyle6 / 内置还原 / 原样文本
    note: str = ""              # 提示信息（失败原因、版本不匹配等）
    py_version: str = ""        # pyc 对应的 Python 版本（能识别时）


# ---------------------------------------------------------------- pycdc 查找
def find_pycdc() -> Path | None:
    """查找 pycdc（Decompyle++）可执行文件。"""
    import shutil
    candidates = []
    # 程序所在目录（打包后 exe 旁边）
    try:
        here = Path(sys.argv[0]).resolve().parent
        candidates += [here / "tools" / "pycdc" / "pycdc.exe",
                       here / "pycdc.exe",
                       here / "_internal" / "tools" / "pycdc" / "pycdc.exe"]
    except Exception:
        pass
    # 用户目录
    home = Path.home() / ".incode_pro" / "tools" / "pycdc" / "pycdc.exe"
    candidates.append(home)
    for c in candidates:
        if c.is_file():
            return c
    # PATH
    found = shutil.which("pycdc")
    return Path(found) if found else None


def pycdc_dir() -> Path:
    """pycdc 存放目录。"""
    d = Path.home() / ".incode_pro" / "tools" / "pycdc"
    d.mkdir(parents=True, exist_ok=True)
    return d


def pycdc_available() -> bool:
    return find_pycdc() is not None


# pycdc 的公开构建仓库（Decompyle++ 官方源码的 Windows 构建）
PYCDC_REPO = "extremecoders-re/decompyle-builds"


def download_pycdc(progress_cb=None) -> Path:
    """从 GitHub 自动下载 pycdc.exe 到工具目录。

    progress_cb(downloaded_bytes, total_bytes) 可用于显示进度。
    返回 pycdc.exe 路径。
    """
    import json
    import urllib.request

    def _log(msg: str):
        if progress_cb:
            try:
                progress_cb(0, 0, msg)
            except TypeError:
                pass

    # 1) 解析最新 release 里的 pycdc.exe 下载地址
    url = None
    _log("查询 pycdc 最新版本…")
    try:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{PYCDC_REPO}/releases/latest",
            headers={"User-Agent": "IN-code-Pro",
                     "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
        for asset in data.get("assets", []):
            if asset.get("name") == "pycdc.exe":
                url = asset.get("browser_download_url")
                break
    except Exception as e:
        _log(f"查询失败：{e}")
    if not url:
        raise RuntimeError(
            "无法获取 pycdc 下载地址（网络异常或 GitHub 限流）。\n"
            f"可手动下载：https://github.com/{PYCDC_REPO}/releases 里的 pycdc.exe，\n"
            f"放到 {pycdc_dir()} 后重启软件。")

    # 2) 下载
    target = pycdc_dir() / "pycdc.exe"
    tmp = target.with_suffix(".part")
    _log("开始下载 pycdc.exe …")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "IN-code-Pro"})
        with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as f:
            total = int(resp.headers.get("Content-Length", 0) or 0)
            done = 0
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_cb:
                    try:
                        progress_cb(done, total, "")
                    except Exception:
                        pass
        tmp.replace(target)
    except Exception as e:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise RuntimeError(f"下载失败：{e}") from e

    if target.stat().st_size < 500_000:
        raise RuntimeError("下载的文件异常（体积过小），可能被网络拦截，请稍后重试。")
    _log(f"下载完成：{target}")
    return target


# ---------------------------------------------------------------- PYZ 解包
def _pyc_header() -> bytes:
    """当前解释器的标准 pyc 头（magic + flags + mtime + size）。"""
    return (importlib.util.MAGIC_NUMBER + b"\x00" * 4 +
            struct.pack("<I", 0) + struct.pack("<I", 0))


def wrap_marshal_as_pyc(body: bytes) -> bytes | None:
    """把裸 marshal 代码对象包装成标准 pyc；不是代码对象则返回 None。"""
    try:
        obj = marshal.loads(body)
    except Exception:
        return None
    if isinstance(obj, CODE_TYPE):
        return _pyc_header() + body
    return None


def unpack_pyz(pyz_path: Path, out_dir: Path) -> list[Path]:
    """解包 PyInstaller 的 PYZ 归档（PYZ-00.pyz / PYZ.pyz），把每个模块写成 .pyc。

    PYZ 结构：
        b"PYZ\\0" + pyc_magic(4) + toc_offset(4, 大端)
        之后是各模块数据（每段可能是 zlib 压缩的 marshal）
        TOC 位于 toc_offset：PyInstaller 5 是 zlib 压缩的 marshal，
        PyInstaller 6 改为**未压缩**的 marshal，两种都要兼容。
    返回写出的 .pyc 文件列表。
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    data = pyz_path.read_bytes()
    if data[:4] != b"PYZ\x00":
        raise ValueError(f"{pyz_path.name} 不是 PyInstaller PYZ 归档")

    toc_off = struct.unpack("!i", data[8:12])[0]
    if not (0 < toc_off < len(data)):
        raise ValueError(f"{pyz_path.name} TOC 偏移越界：{toc_off}")

    tail = data[toc_off:]
    toc = None
    # 先按未压缩 marshal（PyInstaller 6）
    try:
        toc = marshal.loads(tail)
    except Exception:
        pass
    # 再按 zlib 压缩（PyInstaller 5 及更早）
    if toc is None:
        try:
            toc = marshal.loads(zlib.decompress(tail))
        except Exception as e:
            raise ValueError(f"PYZ 目录解析失败：{e}") from e
    if not isinstance(toc, (list, tuple)):
        raise ValueError("PYZ 目录格式异常")

    header = _pyc_header()   # PyInstaller 6 的 PYZ 里 magic 可能不一致，统一用当前版本头
    written: list[Path] = []
    for item in toc:
        try:
            name, entry = item
            _typ, pos, length = entry
            name = name.decode() if isinstance(name, bytes) else str(name)
        except Exception:
            continue
        body = data[pos:pos + length]
        try:
            body = zlib.decompress(body)
        except zlib.error:
            pass    # PyInstaller 6 里部分模块未压缩
        # 确认是代码对象，不是的话跳过
        if not _looks_like_code(body):
            continue
        target = out_dir / (name.replace("/", "_") + ".pyc")
        try:
            target.write_bytes(header + body)
            written.append(target)
        except OSError:
            continue
    return written


def _looks_like_code(body: bytes) -> bool:
    """判断字节流是否是 marshal 的 code object（避免写出垃圾文件）。"""
    for off in (0, 16):
        if len(body) <= off:
            continue
        try:
            if isinstance(marshal.loads(body[off:]), CODE_TYPE):
                return True
        except Exception:
            continue
    return False


# ---------------------------------------------------------------- pyc 载入
def _load_code_object(data: bytes) -> tuple[object | None, int]:
    """从 pyc 字节流里载入 code object，返回 (code, 头长度)。

    兼容：标准 pyc（16 / 12 字节头）、PyInstaller 裸 marshal 段、无头数据。
    """
    # 先识别版本
    for off in (16, 12, 8, 0):
        if len(data) <= off:
            continue
        try:
            obj = marshal.loads(data[off:])
        except Exception:
            continue
        if isinstance(obj, CODE_TYPE):
            return obj, off
    return None, -1


def _magic_version(data: bytes) -> str:
    """从 pyc 头部 4 字节魔数推断 Python 版本。

    CPython 的 pyc 魔数是 `0x0D0A` 位于高 16 位、版本码在低 16 位
    （如 3.12 = 0x0DCB、3.11 = 0x0DA7），按低 16 位查表识别。
    """
    if len(data) < 4:
        return ""
    low = struct.unpack("<H", data[:2])[0]
    ver = _MAGIC_HINT.get(low, "")
    if not ver:
        # 与当前解释器对比（可能是更新的小版本）
        if data[:4] == importlib.util.MAGIC_NUMBER:
            ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    return ver


# ---------------------------------------------------------------- 内置还原器
def _collect_structure(code) -> list[str]:
    """扫描指令，抽取导入 / 顶层定义 / 类与方法结构，生成可读骨架。"""
    imports: list[str] = []
    defs: list[str] = []
    classes: list[str] = []

    ins_list = list(dis.get_instructions(code))
    # 收集 import xxx / from xxx import yyy
    for i, ins in enumerate(ins_list):
        if ins.opname == "IMPORT_NAME":
            # 前一条 LOAD_CONST 是级别，再前一条 LOAD_CONST 是模块名
            mod = ""
            for j in range(i - 1, max(-1, i - 4), -1):
                if ins_list[j].opname == "LOAD_CONST" and isinstance(ins_list[j].argval, str):
                    mod = ins_list[j].argval
                    break
            froms = []
            for j in range(i + 1, min(len(ins_list), i + 6)):
                if ins_list[j].opname == "IMPORT_FROM":
                    froms.append(str(ins_list[j].argval))
                elif ins_list[j].opname in ("STORE_NAME", "STORE_FAST", "POP_TOP"):
                    continue
                elif ins_list[j].opname == "IMPORT_NAME":
                    break
            if froms and mod:
                imports.append(f"from {mod} import {', '.join(froms)}")
            elif mod:
                imports.append(f"import {mod}")

    # 函数 / 类：MAKE_FUNCTION 后面紧跟 STORE_NAME / MAKE_FUNCTION 上层是 LOAD_BUILD_CLASS
    for i, ins in enumerate(ins_list):
        if ins.opname == "STORE_NAME" and isinstance(ins.argval, str):
            name = ins.argval
            # 往回找最近一次 MAKE_FUNCTION 或 LOAD_BUILD_CLASS
            for j in range(i - 1, max(-1, i - 12), -1):
                if ins_list[j].opname == "MAKE_FUNCTION":
                    # MAKE_FUNCTION 之前最近的 code const
                    for k in range(j - 1, max(-1, j - 6), -1):
                        if ins_list[k].opname == "LOAD_CONST" and \
                                isinstance(ins_list[k].argval, CODE_TYPE):
                            c = ins_list[k].argval
                            args = _arg_names(c)
                            defs.append(f"def {name}({args})")
                            break
                    break
                if ins_list[j].opname == "LOAD_BUILD_CLASS":
                    classes.append(f"class {name}")
                    break

    lines = []
    if imports:
        lines.append("# ---- 导入 ----")
        lines.extend(imports)
        lines.append("")
    if classes or defs:
        lines.append("# ---- 顶层定义 ----")
        lines.extend(classes)
        lines.extend(defs)
        lines.append("")
    return lines


def _arg_names(code) -> str:
    """还原函数参数列表（含默认值占位）。"""
    n_pos = code.co_argcount
    n_kwonly = code.co_kwonlyargcount
    names = list(code.co_varnames[:n_pos + n_kwonly])
    if not names:
        return ""
    if code.co_flags & 0x04:      # CO_VARARGS
        names.append("*args")
    if code.co_flags & 0x08:      # CO_VARKEYWORDS
        names.append("**kwargs")
    return ", ".join(names)


def _render_disassembly(code, depth: int = 0, max_lines: int = 100000) -> list[str]:
    """递归输出代码对象的反汇编明细。"""
    out: list[str] = []
    ind = "    " * depth
    sig = f"{code.co_name}({_arg_names(code)})"
    out.append(f"{ind}# ------------------------------------------------------------")
    out.append(f"{ind}# 代码对象：{sig}")
    out.append(f"{ind}# 局部变量：{', '.join(code.co_varnames) or '无'}")
    out.append(f"{ind}# ------------------------------------------------------------")
    buf = io.StringIO()
    try:
        dis.dis(code, file=buf, depth=0)
    except Exception as e:
        out.append(f"{ind}# 反汇编失败：{e}")
        buf = None
    if buf is not None:
        for line in buf.getvalue().splitlines():
            if len(out) > max_lines:
                out.append(f"{ind}# ...（已截断）")
                return out
            out.append(f"{ind}  {line}")
    out.append("")
    # 递归嵌套代码对象
    for const in code.co_consts:
        if isinstance(const, CODE_TYPE):
            out.extend(_render_disassembly(const, depth, max_lines))
            if len(out) > max_lines:
                break
    return out


def builtin_decompile(data: bytes, filename: str = "") -> DecompileResult:
    """内置还原器：字节码级还原，与 Python 版本无关。"""
    code, hdr = _load_code_object(data)
    ver = _magic_version(data)
    if code is None:
        # 载入失败：给出头部信息 + 十六进制预览，保证不是白屏
        hex_preview = data[:512].hex(" ")
        return DecompileResult(
            ok=False,
            text=(f"# 无法解析该 .pyc\n"
                  f"# 文件：{filename}\n"
                  f"# 大小：{len(data)} 字节\n"
                  f"# 识别到的 Python 版本：{ver or '未知'}\n"
                  f"# 当前软件内置 Python：{sys.version.split()[0]}\n"
                  f"#\n"
                  f"# 可能原因：\n"
                  f"#   1. 该 pyc 由其它 Python 版本生成，字节码格式不兼容；\n"
                  f"#   2. 文件不完整或已加密。\n"
                  f"#\n"
                  f"# 建议：把 pycdc.exe 放到 {Path.home() / '.incode_pro' / 'tools' / 'pycdc'}"
                  f" 目录，重启软件后可获得接近原始的源码。\n"
                  f"#\n"
                  f"# 文件前 512 字节（十六进制）：\n"
                  + "\n".join("#   " + hex_preview[i:i + 80]
                              for i in range(0, len(hex_preview), 80))),
            method="十六进制预览",
            note="字节码无法载入",
            py_version=ver,
        )

    header = [
        "# ============================================================",
        f"# 反编译结果：{filename or '未命名.pyc'}",
        f"# 方式：内置字节码还原（未检测到 pycdc）",
        f"# Python 版本：{ver or '未知'}    当前解释器：{sys.version.split()[0]}",
        f"# 提示：将 pycdc.exe 放入 ~/.incode_pro/tools/pycdc/ 可获得接近原始的源码",
        "# ============================================================",
        "",
    ]
    lines = header + _collect_structure(code) + ["# ---- 完整反汇编 ----", ""]
    lines += _render_disassembly(code)
    text = "\n".join(lines)
    if len(text) > 400_000:
        text = text[:400_000] + "\n# ...（输出过长，已截断）"
    return DecompileResult(ok=True, text=text, method="内置还原",
                           py_version=ver)


# ---------------------------------------------------------------- 主入口
def decompile_pyc(pyc_path: Path) -> DecompileResult:
    """反编译单个 .pyc 文件（三级策略）。"""
    try:
        data = pyc_path.read_bytes()
    except OSError as e:
        return DecompileResult(ok=False, note=f"读取失败：{e}")

    # 1) pycdc
    pycdc = find_pycdc()
    if pycdc:
        try:
            import subprocess
            proc = subprocess.run([str(pycdc), str(pyc_path)],
                                  capture_output=True, text=True,
                                  encoding="utf-8", errors="replace",
                                  timeout=120,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            out = (proc.stdout or "").strip()
            if out and "Unsupported Python version" not in out and "Error" not in out[:200]:
                return DecompileResult(ok=True, text=out, method="pycdc",
                                       py_version=_magic_version(data))
            fallback_note = (proc.stderr or out or "").strip()[:300]
        except Exception as e:
            fallback_note = str(e)[:300]
    else:
        fallback_note = ""

    # 2) uncompyle6 / decompyle3（仅旧版本）
    for mod_name in ("decompyle3", "uncompyle6"):
        try:
            mod = __import__(mod_name)
        except Exception:
            continue
        try:
            import io as _io
            buf = _io.StringIO()
            old = sys.stdout
            sys.stdout = buf
            try:
                if mod_name == "decompyle3":
                    mod.decompile(3, pyc_path, buf)
                else:
                    mod.decompile_file(str(pyc_path), buf)
            finally:
                sys.stdout = old
            out = buf.getvalue().strip()
            if out:
                return DecompileResult(ok=True, text=out, method=mod_name,
                                       py_version=_magic_version(data))
        except Exception:
            continue

    # 3) 内置还原器
    res = builtin_decompile(data, pyc_path.name)
    if fallback_note and res.ok:
        res.text = (f"# 注：pycdc 反编译失败（{fallback_note}），已回退到内置还原\n"
                    + res.text)
    return res


def decompile_file(path: Path) -> DecompileResult:
    """反编译任意文件：.py 原样读、.pyc 走反编译、二进制给提示。"""
    ext = path.suffix.lower()
    if ext == ".py":
        for enc in ("utf-8", "gbk"):
            try:
                return DecompileResult(ok=True, text=path.read_text(encoding=enc),
                                       method="原样文本")
            except UnicodeDecodeError:
                continue
        return DecompileResult(ok=True,
                               text=path.read_text(encoding="utf-8", errors="replace"),
                               method="原样文本")
    if ext == ".pyc":
        return decompile_pyc(path)
    if ext in BINARY_EXTS:
        try:
            size = path.stat().st_size
        except OSError:
            size = -1
        return DecompileResult(
            ok=False,
            text=(f"# 二进制文件：{path.name}\n"
                  f"# 大小：{size} 字节\n"
                  f"#\n"
                  f"# 该文件不是 Python 字节码，无法反编译成源码。\n"
                  f"# 如果是 .pyd / .dll（C 扩展），需要逆向工具（IDA / Ghidra）分析机器码。"),
            method="二进制提示",
            note="二进制文件",
        )
    # 其它文本
    try:
        return DecompileResult(ok=True,
                               text=path.read_text(encoding="utf-8", errors="replace"),
                               method="原样文本")
    except OSError as e:
        return DecompileResult(ok=False, note=str(e))


def count_targets(path: Path, max_depth: int = 3) -> int:
    """统计目录下可反编译的目标数（.pyc + .pyz），用于自动定位。"""
    path = Path(path)
    if not path.is_dir():
        return 0
    n = 0
    base_depth = len(path.parts)
    for p in path.rglob("*"):
        if "_decompiled" in p.parts:
            continue
        if len(p.parts) - base_depth > max_depth:
            continue
        if p.suffix.lower() in (".pyc", ".pyz"):
            n += 1
    return n


def count_direct(path: Path) -> int:
    """统计目录**本级**的可反编译目标数（不递归），用于定位真正的代码层。"""
    try:
        return sum(1 for p in path.iterdir()
                   if p.is_file() and p.suffix.lower() in (".pyc", ".pyz"))
    except OSError:
        return 0


def find_compile_root(path: Path, max_depth: int = 3) -> tuple[Path, int]:
    """自动定位真正该反编译的目录。

    用户经常选到安装根目录（里面只有 _internal/ 或 lib/），本函数向下搜索，
    返回**本级**含 .pyc/.pyz 最多的那一层。返回 (目录, 目标数)。
    """
    path = Path(path)
    best, best_n = path, count_direct(path)
    queue = [(path, 0)]
    while queue:
        cur, depth = queue.pop(0)
        if depth >= max_depth:
            continue
        try:
            children = [c for c in cur.iterdir() if c.is_dir()]
        except OSError:
            continue
        for child in children:
            if child.name.startswith(".") or child.name == "_decompiled":
                continue
            n = count_direct(child)
            if n > best_n:
                best, best_n = child, n
            queue.append((child, depth + 1))
    return best, (best_n or count_targets(path, max_depth))


def list_extract_dirs() -> list[Path]:
    """列出本软件解包过的程序目录（~/.incode_pro/extracted/*）。"""
    root = Path.home() / ".incode_pro" / "extracted"
    if not root.is_dir():
        return []
    out = []
    for d in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0,
                    reverse=True):
        if d.is_dir() and count_targets(d) > 0:
            out.append(d)
    return out


def decompile_dir(src_dir: Path, progress_cb=None) -> tuple[int, int, list[str]]:
    """批量反编译目录：先解包 PYZ，再反编译所有 .pyc。

    会自动定位到真正含 .pyc/.pyz 的子目录（如 _internal/），
    结果写到 <定位目录>/_decompiled/ 下。
    返回 (成功数, 失败数, 日志行)。
    """
    src_dir = Path(src_dir)
    logs: list[str] = []
    root, n = find_compile_root(src_dir)
    if n and root != src_dir:
        logs.append(f"[自动定位] {src_dir} → {root}（发现 {n} 个可反编译目标）")
    src_dir = root
    out_root = src_dir / "_decompiled"
    out_root.mkdir(parents=True, exist_ok=True)
    ok_cnt = fail_cnt = 0

    # 1) 解包所有 PYZ 归档（递归，覆盖 _internal/ 这类子目录）
    pyz_files = [p for p in src_dir.rglob("*.pyz") if "_decompiled" not in p.parts]
    pyz_dir = out_root / "_pyz"
    for pyz in pyz_files:
        try:
            written = unpack_pyz(pyz, pyz_dir)
            msg = f"[PYZ] {pyz.name} → 解出 {len(written)} 个模块"
        except Exception as e:
            msg = f"[PYZ] {pyz.name} 解包失败：{e}"
        logs.append(msg)
        if progress_cb:
            progress_cb(msg)

    # 2) 反编译所有 .pyc（含刚解出来的）
    pyc_files = []
    for d in (src_dir, pyz_dir):
        if d.is_dir():
            pyc_files += [p for p in d.rglob("*.pyc")
                          if "_decompiled" not in p.parts]

    total = len(pyc_files)
    if total == 0:
        logs.append("[反编译] 没有找到任何 .pyc —— 该目录可能不是 Python 打包产物。")
        return 0, 0, logs

    for i, pyc in enumerate(pyc_files, 1):
        res = decompile_pyc(pyc)
        try:
            rel = pyc.relative_to(src_dir)
        except ValueError:
            rel = Path(pyc.name)
        target = out_root / rel.with_suffix(".py")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            header = (f"# 反编译方式：{res.method}\n"
                      f"# Python 版本：{res.py_version or '未知'}\n"
                      f"# 原始文件：{rel}\n\n")
            target.write_text(header + res.text, encoding="utf-8")
            if res.ok:
                ok_cnt += 1
            else:
                fail_cnt += 1
        except OSError:
            fail_cnt += 1
        if progress_cb and (i % 10 == 0 or i == total):
            progress_cb(f"[反编译] {i}/{total} …")

    logs.append(f"[反编译] 完成：成功 {ok_cnt}，失败 {fail_cnt}，输出目录 {out_root}")
    return ok_cnt, fail_cnt, logs
