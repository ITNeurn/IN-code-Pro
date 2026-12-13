# -*- coding: utf-8 -*-
"""
pyc_disasm 扩展
================
对 exe 解包出来的 .pyc / code object 做静态反编译：
1. marshal.loads 读 code object
2. 提取所有 consts（字符串、数字、其他 code）
3. 用 dis 反汇编成可读指令
4. 输出到一个 .dis 文本文件，让用户能在编辑器里看

输出格式接近 .py，但不是完整源码（没有控制流重构）。
"""
import marshal
import dis
import io
from pathlib import Path


def _walk_code(co, depth=0):
    """递归列出所有 code object（模块、函数、类、方法）。"""
    pad = "  " * depth
    yield f"{pad}# ── {co.co_name}  ({co.co_filename}, line {co.co_firstlineno})"
    # 字符串常量（用户能看到的所有文本）
    strs = [c for c in co.co_consts if isinstance(c, str) and len(c) < 500]
    if strs:
        yield f"{pad}#   字符串常量: {strs[:20]}"
    # 嵌套 code（函数/类）
    for c in co.co_consts:
        if hasattr(c, "co_code"):
            yield from _walk_code(c, depth + 1)


def decompile(code_obj_path: Path, out_path: Path) -> int:
    """
    把解包出来的 code object 文件反汇编到 out_path。
    返回写入的行数。
    """
    data = code_obj_path.read_bytes()
    # 有的解包产物带 .pyc 头（16 字节），有的是纯 code object
    if data[:4] == b"\x6d\x0d" or data[:2] in (b"\x6d\x0d", b"\x55\x0d"):
        # 带 pyc 头，跳过 16 字节
        data = data[16:]
    co = marshal.loads(data)

    buf = io.StringIO()
    buf.write(f"# 反汇编自: {code_obj_path.name}\n")
    buf.write(f"# 文件大小: {code_obj_path.stat().st_size} 字节\n")
    buf.write(f"# 输出: dis 反汇编 + code object 结构树\n\n")

    # 1) 结构树
    buf.write("=" * 60 + "\n")
    buf.write("# 一、模块结构（函数 / 类 / 方法一览）\n")
    buf.write("=" * 60 + "\n")
    for line in _walk_code(co):
        buf.write(line + "\n")

    # 2) 反汇编
    buf.write("\n" + "=" * 60 + "\n")
    buf.write("# 二、字节码反汇编（dis）\n")
    buf.write("=" * 60 + "\n")
    dis.dis(co, file=buf)

    out_path.write_text(buf.getvalue(), encoding="utf-8")
    return buf.getvalue().count("\n")


def auto_decompile_all(extracted_dir: Path):
    """
    扫描解包目录，把每个"疑似 Python code object"的文件都反编译一份 .dis。
    """
    written = 0
    for f in extracted_dir.rglob("*"):
        if f.is_dir():
            continue
        # 跳过 DLL / PYD / 图片 / 资源
        if f.suffix.lower() in (".dll", ".pyd", ".png", ".jpg", ".ico",
                                 ".ttf", ".otf", ".dat", ".zip", ".exe"):
            continue
        # 试 marshal.loads
        try:
            data = f.read_bytes()
            if data[:2] in (b"\x6d\x0d", b"\x55\x0d", b"\x42\x0d", b"\x4d\x0d",
                            b"\x4f\x0d", b"\x97\x0d", b"\x6d\x0b"):
                data = data[16:]
            co = marshal.loads(data)
            out = f.with_suffix(f.suffix + ".dis")
            n = decompile(f, out)
            print(f"[pyc_disasm] {f.name} → {out.name} ({n} 行)")
            written += 1
        except Exception:
            continue
    return written


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2:
        target = Path(sys.argv[1])
        if target.is_dir():
            n = auto_decompile_all(target)
            print(f"共反编译 {n} 个文件到 {target}")
        elif target.is_file():
            out = target.with_suffix(target.suffix + ".dis")
            n = decompile(target, out)
            print(f"已写出 {out} ({n} 行)")
