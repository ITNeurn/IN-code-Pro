# -*- coding: utf-8 -*-
"""
安全命令校验器
==============
AI 高权限模式开启后，允许 AI 通过 {CMD}...{CMD} 协议下发系统命令。
本模块负责校验每条命令：
  - 命中黑名单 → 直接拒绝
  - 命中白名单 → 放行
  - 都不命中 → 由 UI 弹窗让用户手动确认
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- 协议标记
CMD_OPEN, CMD_CLOSE = "{CMD}", "{CMD}"

# ---------------------------------------------------------------- 危险命令黑名单（一律拒绝）
# 匹配命令关键字 / 参数，避免误伤
DENY_PATTERNS = [
    # 文件系统破坏
    r"\brm\s+-rf\s+/",
    r"\brm\s+-fr\s+/",
    r"\bformat\s+[a-zA-Z]:",
    r"\bdel\s+/[sfq]",
    r"\brmdir\s+/s",
    r"\brmdir\s+/q",
    # 关机 / 重启
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bhalt\b",
    # 注册表修改
    r"\breg\s+delete\b",
    r"\breg\s+add\s+HKLM",
    r"\breg\s+add\s+HKCR",
    # 用户/组提权
    r"\bnet\s+user\b.*\/add",
    r"\bnet\s+localgroup\s+administrators\b.*\/add",
    # 执行策略绕过 / 远程代码
    r"Set-ExecutionPolicy\s+Bypass",
    r"\bInvoke-Expression\b",
    r"\biex\s",
    # 下载并执行可疑脚本
    r"curl[^\n]+\|\s*(bash|sh|powershell)",
    r"wget[^\n]+\|\s*(bash|sh)",
    # 自删/系统盘清空
    r"\bRemove-Item\b.*-Recurse.*[A-Za-z]:\\",
    # 磁盘擦除
    r"\bdd\s+if=.*\sof=/dev/(sd|nvme)",
    # 添加开机启动（高权限模式不允许自动添加，需用户手动）
    r"\bcrontab\b",
    r"\breg\s+add\s+.*\\Run\b",
]

# ---------------------------------------------------------------- 安全命令白名单（直接放行）
ALLOW_PREFIXES = (
    "pip install", "pip3 install", "python -m pip install",
    "python3 -m pip install", "py -m pip install",
    "winget install", "choco install",
    "npm install", "npm i", "yarn add", "pnpm add",
    "git clone", "git pull", "git fetch", "git status",
    "apt-get install", "apt install",
    "brew install",
)


def validate_command(cmd: str) -> tuple[bool, str]:
    """校验命令安全性。返回 (是否允许, 原因/说明)。

    规则：
      1. 空命令 → 拒绝
      2. 命中黑名单 → 拒绝（原因）
      3. 命中白名单前缀 → 放行
      4. 都不命中 → 需要用户手动确认（返回 ok=False, reason="需要确认"）
    """
    cmd = cmd.strip()
    if not cmd:
        return False, "空命令"

    # 黑名单检查
    for pat in DENY_PATTERNS:
        if re.search(pat, cmd, re.IGNORECASE):
            return False, f"命中危险命令黑名单：{pat}"

    # 白名单前缀
    low = cmd.lower()
    for pref in ALLOW_PREFIXES:
        if low.startswith(pref.lower()):
            return True, f"白名单命令：{pref}"

    # 其它：需要用户确认
    return False, "需要用户手动确认"


def extract_commands(text: str) -> list[str]:
    """从 AI 输出中提取 {CMD}...{CMD} 标记内的命令。"""
    out = []
    pattern = re.compile(r"\{CMD\}(.*?)\{CMD\}", re.S)
    for m in pattern.finditer(text):
        c = m.group(1).strip()
        if c:
            out.append(c)
    return out
