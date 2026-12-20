# -*- coding: utf-8 -*-
"""
AI 客户端模块
=============
两套模型方案：
  1. 云端 DeepSeek API（OpenAI 兼容接口 https://api.deepseek.com）
  2. 本地 Ollama 模型（默认 deepseek-r1:7b，需本机已启动 Ollama 服务）

AI 只作为"翻译器"：把用户梳理好的自然语言逻辑流程翻译成标准源代码。
解析协议：
  - 成功：直接输出代码本身（可带 ``` 代码块，客户端负责剥离）。
  - 无法理解：{INX}print：（无法理解的内容）{INY} → 理解故障弹窗。
  - 需要第三方库：{UNX}text：（库名称）{UNY} → 自动安装后重试翻译。
所有网络请求都放在 QThread 工作线程中执行，不阻塞界面。
"""
import re
import sys
import requests
from PyQt6.QtCore import QThread, pyqtSignal

from config.settings import VENV_DIR

# 理解故障标记（旧协议，保留兼容）
FAILURE_MARK = "[[理解故障]]"

# 新协议标记：{INX}…{INY} = 无法理解的内容；{UNX}…{UNY} = 需要安装的第三方库
FAIL_OPEN, FAIL_CLOSE = "{INX}", "{INY}"
LIB_OPEN, LIB_CLOSE = "{UNX}", "{UNY}"

FAIL_RE = re.compile(r"\{INX\}(.*?)\{INY\}", re.S)


def _reasoning_effort(settings) -> str:
    """从设置中读取翻译质量档位，映射为 reasoning_effort。
    low / medium / high，默认 medium。"""
    q = settings.get("translation_quality", "medium")
    return q if q in ("low", "medium", "high") else "medium"
LIB_RE = re.compile(r"\{UNX\}(.*?)\{UNY\}", re.S)

# 系统提示词：约束模型只做"逻辑 → 代码"的翻译，不做自由发挥
SYSTEM_PROMPT = """你是一个编程翻译器。用户会用自然语言给出完整的程序逻辑流程（步骤、条件、循环等），
你的唯一任务是把这些逻辑忠实地翻译成 {lang} 标准源代码，不要添加用户没有描述的功能。

规则：
1. 在输出代码时要直接输出，不能有任何多余内容：不要解释、不要寒暄；
   严禁使用任何代码块包裹标记，包括 ```、~~~、{{python}}、[python]、<python> 等，
   直接输出源代码本身。
2. 在遇到无法理解的内容片段时要输出函数：
{fail_open}print：（无法理解的内容）{fail_close}
3. 只有当你的代码确实 import 了 Python 标准库以外的第三方模块、且该模块不属于内置能力时，
才输出：
{lib_open}text：（pip 包名称）{lib_close}
   注意：print、input、len、range、sum、sorted 等内置函数，以及 json、os、sys、math、
   random、time、re、datetime、collections、itertools、tkinter、csv、sqlite3、pathlib
   等标准库都无需安装，严禁为它们输出该标记；一次只请求真正缺少的库，不确定时不要输出。
4. 自然语言中的动作/控制词必须翻译成对应的语法结构，不能当作字符串内容：
   「输出/打印/显示」→ print；「输入/读入」→ input；「循环/重复」→ for/while；
   「如果/若」→ if；「否则/不然」→ else；「返回」→ return；「定义函数/方法」→ def；
   「列表/数组」→ list/[]；「字典」→ dict/{{}}。只有除去这些动作词之后的名词或数值
   才是字面量内容。例如：「输出飞行」→ print("飞行")，而非 print("输出飞行")；
   「输出你好世界」→ print("你好世界")；「输入姓名」→ input("姓名")。
5. 代码必须可以直接编译/运行，包含必要的入口（如 main）。"""

# 各语言的附加约束（追加在系统提示词末尾）
LANG_RULES = {
    "java": "\n6. Java 代码必须只包含一个 public class Main，"
            "入口为 public static void main(String[] args)；不要输出 package 语句；"
            "不要使用第三方库（{unx}…{uny} 协议仅对 Python 有效）。",
    "h5": "\n6. H5 代码必须是一个完整独立的 HTML 文件：\n"
          "   - 以 <!DOCTYPE html> 开头，包含 <html> <head> <body> 完整结构\n"
          "   - <head> 中必须有 <meta charset=\"utf-8\"> 和 <title>页面标题</title>\n"
          "   - CSS 写在 <style> 中、JavaScript 写在 <script> 中，全部内联\n"
          "   - 不引用任何外部文件（CDN 链接允许，但要在注释里说明）\n"
          "   - 保存后可直接用浏览器打开运行\n"
          "   - 中文文案直接用中文字符串，不要用 unicode 转义",
    "python": "",
    "c": "\n6. 这是 C 语言代码：必须包含所需的标准头文件（如 #include <stdio.h>）"
         "与 int main(void) 或 int main() 入口；输出用 printf、输入用 scanf；"
         "只能使用 C 标准库，禁止使用 C++ 语法（如 cout、cin、class、vector）；"
         "不要输出任何 {unx}…{uny} 安装标记（C 语言没有第三方库安装流程）。"
         "自然语言动作词对应：输出→printf，输入→scanf，循环→for/while，"
         "如果→if，定义函数→函数定义。",
    "cpp": "\n6. 这是 C++ 代码：必须包含所需的标准头文件（如 #include <iostream>）"
           "与 int main() 入口；输出用 std::cout，输入用 std::cin；"
           "只使用 C++ 标准库（std 命名空间），不要依赖任何第三方库；"
           "不要输出任何 {unx}…{uny} 安装标记（C++ 没有第三方库安装流程）。"
           "自然语言动作词对应：输出→std::cout，输入→std::cin，"
           "循环→for/while，如果→if，定义函数→函数定义。",
    "harmony": "\n6. 这是鸿蒙（HarmonyOS）ArkTS 代码，使用 ArkUI 声明式开发范式，"
               "完整可编译。输出必须是一个单文件 .ets 页面源码：\n"
               "   - 顶部 import 必要模块（如 import {{ router }} from '@ohos.router';）\n"
               "   - 用 @Entry @Component struct MyPage {{ ... }}\n"
               "   - build() {{ Column() {{ Text('...') Button('...').onClick(() => {{ ... }}) }} }}\n"
               "   - 状态变量用 @State count: number = 0；列表用 ForEach(arr, (item)=>...)\n"
               "   - 输出/显示 → Text('...')；按钮/点击 → Button('...').onClick(()=>...)\n"
               "   - 循环 → ForEach；条件 → if(...) {{ ... }}\n"
               "   - 输入 → TextInput({{ placeholder: '...' }})\n"
               "   - 不要输出 build-profile.json5 / module.json5 / EntryAbility.ets 等工程模板文件，\n"
               "     只输出业务页面代码本身；项目骨架由软件自动生成。\n"
               "   - 不要输出 {unx}…{uny} 安装标记。",
}


def system_prompt(lang: str) -> str:
    """生成系统提示词（把协议标记与语言专属约束填入模板）。"""
    return SYSTEM_PROMPT.format(lang=lang, fail_open=FAIL_OPEN, fail_close=FAIL_CLOSE,
                                lib_open=LIB_OPEN, lib_close=LIB_CLOSE) + \
        LANG_RULES.get(lang, "").format(unx=LIB_OPEN, uny=LIB_CLOSE)


class AIResult:
    """一次 AI 调用的结果。"""
    def __init__(self, ok: bool, code: str = "", fail_reason: str = "", error: str = "",
                 packages: list[str] | None = None, retry_hint: str = "",
                 commands: list[str] | None = None):
        self.ok = ok                    # 是否成功拿到代码
        self.code = code                # 生成的源代码
        self.fail_reason = fail_reason  # 理解故障原因（AI 主动返回）
        self.error = error              # 网络/接口错误（软件层面）
        self.packages = packages or []  # AI 要求安装的第三方库（{UNX}…{UNY}）
        self.retry_hint = retry_hint    # 非空表示需带着该提示自动重新翻译
        self.commands = commands or []  # AI 高权限模式下发的系统命令（{CMD}…{CMD}）


# 代码块围栏匹配（支持 ```lang、~~~lang、{lang}、[lang]、<lang> 等多种模型输出风格）
_OPEN_FENCE = re.compile(r"^(`{3,}|~{3,})\s*[\w.+-]*\s*$")
_CLOSE_FENCE = re.compile(r"^(`{3,}|~{3,})\s*[\w.+-]*\s*$")
# 块级标签只认 {lang} [lang] <lang> 这种"代码块包裹"，HTML 常见标签不算
_HTML_BLOCK_TAGS = {"html", "head", "body", "style", "script", "div", "span",
                    "p", "a", "img", "ul", "li", "table", "tr", "td", "button",
                    "input", "form", "label", "section", "header", "footer",
                    "main", "nav", "canvas", "svg", "link", "meta", "title",
                    "h1", "h2", "h3", "h4", "h5", "h6"}
_TAG_OPEN = re.compile(r"^\{[\w.]+\}$|^\[[\w.]+\]$|^<([\w.]+)>$")
_TAG_CLOSE = re.compile(r"^\{/[\w.]+\}$|^\[/[\w.]+\]$|^</([\w.]+)>$")
_TRAILING_TAG = re.compile(r"\s*(\{/[\w.]+\}|\[/[\w.]+\]|</[\w.]+>)\s*$")


def _is_html_block_tag(name: str) -> bool:
    return name.lower() in _HTML_BLOCK_TAGS


def strip_code_fence(text: str) -> str:
    """剥离模型可能输出的各种代码块包裹，避免围栏标记混入源码。

    支持 ``` ```、~~~ ~~~、{lang}…{/lang}、[lang]…[/lang]、<lang>…</lang>
    等格式；对首尾残留的单独围栏行也会清理。
    注意：HTML 代码（<head> <script> </script></body></html>）不是围栏，不能误删。
    """
    text = text.strip()

    def _is_fence_open_line(line: str) -> bool:
        line = line.strip()
        if _OPEN_FENCE.match(line):
            return True
        m = re.match(r"^<([\w.]+)>$", line)
        if m and not _is_html_block_tag(m.group(1)):
            return True
        return bool(re.match(r"^[\{\[][\w.]+[\}\]]$", line))

    def _is_fence_close_line(line: str) -> bool:
        line = line.strip()
        if _CLOSE_FENCE.match(line):
            return True
        m = re.match(r"^</([\w.]+)>$", line)
        if m and not _is_html_block_tag(m.group(1)):
            return True
        return bool(re.match(r"^[\{\[][/][\w.]+[\}\]]$", line))

    # 没有任何围栏行时，原样返回（避免误剥 HTML）
    lines = text.splitlines()
    if not any(_is_fence_open_line(l) or _is_fence_close_line(l) for l in lines):
        return text
    # 优先从三反引号围栏中提取正文
    m = re.search(r"```(?:\w+)?\s*\n(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
        lines = text.splitlines()
    # 行级清理：去掉首尾的围栏行
    while lines and _is_fence_open_line(lines[0]):
        lines.pop(0)
    while lines and _is_fence_close_line(lines[-1]):
        lines.pop()
    return "\n".join(lines).strip()


def _clean_inner(s: str) -> str:
    """清洗协议标记内的文本：去掉 print：/text： 前缀与外层括号。"""
    s = s.strip()
    s = re.sub(r"^\s*(print|text)\s*[：:]\s*", "", s, flags=re.I).strip()
    if len(s) >= 2 and s[0] in "（(" and s[-1] in "）)":
        s = s[1:-1].strip()
    return s


def _extract_packages(text: str) -> list[str]:
    """从 {UNX}…{UNY} 中提取库名（支持逗号/顿号/空格分隔的多个库）。"""
    out: list[str] = []
    for m in LIB_RE.finditer(text):
        for part in re.split(r"[，,、;；\s]+", _clean_inner(m.group(1))):
            p = part.strip()
            if p and re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", p) and p not in out:
                out.append(p)
    return out


# 常见「导入名 → pip 包名」映射：模型常写成 import 名，直接 pip 会装不上
MODULE_TO_PIP = {
    "cv2": "opencv-python", "pil": "Pillow", "sklearn": "scikit-learn",
    "bs4": "beautifulsoup4", "yaml": "PyYAML", "serial": "pyserial",
    "crypto": "pycryptodome", "dateutil": "python-dateutil", "fitz": "PyMuPDF",
    "docx": "python-docx", "pptx": "python-pptx", "win32api": "pywin32",
    "psycopg2": "psycopg2-binary", "telebot": "pyTelegramBotAPI",
    "telegram": "python-telegram-bot", "opengl": "PyOpenGL", "usb": "pyusb",
    "jwt": "PyJWT", "dotenv": "python-dotenv", "grpc": "grpcio",
    "mpl_toolkits": "matplotlib", "google": "google-api-python-client",
}
_PIP_TO_MODULE = {v.replace("-", "_").lower(): k for k, v in MODULE_TO_PIP.items()}

_IMPORT_RE = re.compile(
    r"^\s*(?:from\s+([A-Za-z_][\w.]*)\s+import|import\s+([^\n#]+))", re.M)


def _code_imports(code: str) -> set[str]:
    """提取代码中 import 的顶层模块名（小写）。"""
    mods: set[str] = set()
    for m in _IMPORT_RE.finditer(code):
        if m.group(1):
            mods.add(m.group(1).split(".")[0].lower())
        else:
            for part in m.group(2).split(","):
                name = part.strip().split(" as ")[0].strip().split(".")[0]
                if re.fullmatch(r"[A-Za-z_]\w*", name):
                    mods.add(name.lower())
    return mods


def _venv_has_module(name: str) -> bool:
    """检查隔离 venv 的 site-packages 中是否已有该模块（避免误判为缺失）。"""
    sp = VENV_DIR / "Lib" / "site-packages"
    if not sp.is_dir():
        return False
    key = name.replace("-", "_").lower()
    try:
        for p in sp.iterdir():
            n = p.name.lower()
            if n == key or n.startswith(key + "-") or n.startswith(key + "."):
                return True
    except OSError:
        return False
    return False


def _filter_packages(packages: list[str], code: str) -> list[str]:
    """过滤 AI 的装库请求：剔除幻觉、标准库、已安装、代码未真正 import 的模块。

    只有「代码中确实 import 了、且当前隔离环境里确实没有」的模块才需要安装；
    没有代码可交叉验证时一律不安装。
    """
    if not code:
        return []
    imports = _code_imports(code)
    out: list[str] = []
    for pkg in packages:
        key = pkg.replace("-", "_").split(".")[0].lower()
        if key in MODULE_TO_PIP:            # 模型写的是导入名（cv2 → opencv-python）
            module, pip_name = key, MODULE_TO_PIP[key]
        elif key in _PIP_TO_MODULE:         # 模型写的是 pip 名（opencv-python → cv2）
            module, pip_name = _PIP_TO_MODULE[key], pkg
        else:
            module, pip_name = key, pkg
        if module in sys.stdlib_module_names or _venv_has_module(module):
            continue                       # 标准库 / 已装好，无需安装
        if module not in imports:
            continue                       # 代码根本没用到这个库（模型幻觉/无效请求）
        if pip_name not in out:
            out.append(pip_name)
    return out


def _unwrap_json_code(text: str) -> str:
    """AI 偶尔会返回 {"action":"final","code":"..."} 这种 JSON 包裹格式，
    甚至因为输出被截断导致 JSON 不完整。

    本函数检测这种情况，尽量还原真正的代码：
      1. 完整 JSON：json.loads 成功 → 取 code 字段
      2. 截断 JSON：以 {"...","code":" 开头，code 字段被截断
         → 截取 code 之后到末尾的内容，把 \\n 还原成换行、\" 还原成引号
      3. 不匹配 → 原样返回
    """
    t = text.strip()
    if not t.startswith("{"):
        return t

    # 完整 JSON 尝试
    try:
        import json
        data = json.loads(t)
        if isinstance(data, dict) and "code" in data and isinstance(data["code"], str):
            return data["code"]
    except Exception:
        pass

    # 截断 JSON：检测 {"xxx":"...","code":" 这种开头
    m = re.match(r'^\s*\{\s*"(?:action|type|status|result)"\s*:\s*"[^"]*"\s*,\s*"code"\s*:\s*"', t)
    if not m:
        return t

    # 从 code 字段开始，截取到末尾（去掉最后的 " 或 "}）
    body = t[m.end():]
    # 去掉末尾的 "}} 或 "} 或 "（如果有）
    body = re.sub(r'"?\s*\}?\s*\}?\s*$', '', body)
    # 反转 JSON 字符串转义
    body = body.replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\').replace("\\'", "'")
    return body


def parse_ai_reply(text: str, lang: str) -> AIResult:
    """把模型原始回复解析成 AIResult（理解故障 / 库请求 / 命令请求 / 正常代码）。"""
    text = text.strip()
    # DeepSeek-R1 系列会先输出 <think>…</think> 推理过程，剥离掉
    text = re.sub(r"<think>[\s\S]*?</think>", "", text).strip()

    # 0) AI 偶尔返回 JSON 包裹的代码（{"action":"final","code":"..."}），解包还原
    text = _unwrap_json_code(text)

    # 0) 提取 {CMD}...{CMD} 系统命令（AI 高权限模式）
    commands: list[str] = []
    try:
        from .safe_exec import extract_commands
        commands = extract_commands(text)
    except Exception:
        pass
    # 从文本里把 {CMD} 块删除，避免污染代码段
    text = re.sub(r"\{CMD\}.*?\{CMD\}", "", text, flags=re.S).strip()

    # 1) 无法理解的内容：{INX}print：（原因）{INY}
    m = FAIL_RE.search(text)
    if m:
        return AIResult(ok=False, fail_reason=_clean_inner(m.group(1)) or "描述不完整",
                        commands=commands)
    # 旧协议兼容：[[理解故障]]原因
    if text.startswith(FAILURE_MARK):
        return AIResult(ok=False,
                        fail_reason=text[len(FAILURE_MARK):].strip() or "描述不完整",
                        commands=commands)

    # 2) 取出代码（先删掉库标记，避免标记混进源码）
    raw_packages = _extract_packages(text)
    code = strip_code_fence(LIB_RE.sub("", text))

    # 3) 需要安装第三方库：只保留代码真正 import 且环境里确实缺少的库
    packages = _filter_packages(raw_packages, code) if raw_packages else []
    if packages:
        return AIResult(ok=False, code=code, packages=packages, commands=commands)
    if raw_packages:
        if code:
            # 请求无效（幻觉/标准库/已安装/代码没用到）：直接用代码
            return AIResult(ok=True, code=code, commands=commands)
        # 只有库标记、没有代码：无法判断是否真需要，交给 pip 装可能装到幻觉库
        bad = "、".join(raw_packages)
        return AIResult(ok=False, retry_hint=(
            f"你上一次只输出了库安装标记（{bad}），没有输出代码。"
            "请直接输出完整可运行的代码；只有当代码确实 import 了第三方模块时，"
            "才在代码之后附带库安装标记。标准库和内置函数绝不需要安装。"),
            commands=commands)

    # 4) 正常代码
    if not code:
        return AIResult(ok=False, fail_reason="模型未返回任何代码", commands=commands)
    return AIResult(ok=True, code=code, commands=commands)


class AIWorker(QThread):
    """后台 AI 请求线程。

    信号：
      finished_ok(AIResult)  请求完成（无论成功或理解故障，看 result.ok）
    """
    finished_ok = pyqtSignal(object)

    def __init__(self, settings, description: str, language: str, parent=None,
                 extra_hint: str = ""):
        super().__init__(parent)
        self.settings = settings
        self.description = description
        self.language = language
        self.extra_hint = extra_hint

    @property
    def user_content(self) -> str:
        """用户消息：描述 + 可选的补充提示（如"这些库已安装"）。"""
        if self.extra_hint:
            return f"{self.description}\n\n{self.extra_hint}"
        return self.description

    # ------------------------------------------------------------ 主流程
    def run(self):
        try:
            # 多 API 协同模式（如果用户在设置中启用）
            try:
                from .ai_orchestrator import Orchestrator, load_config
                cfg = load_config(self.settings)
                if cfg.enabled and cfg.endpoints:
                    orch = Orchestrator(cfg)
                    result = orch.translate(
                        self.user_content, self.language,
                        system_prompt(self.language))
                    if result.get("ok"):
                        ai_result = parse_ai_reply(result["code"], self.language)
                        self._handle_privileged(ai_result)
                        self.finished_ok.emit(ai_result)
                    else:
                        self.finished_ok.emit(AIResult(ok=False, error=result.get("error", "")))
                    return
            except Exception:
                # 协同路径出任何问题都回退到原来的单 API 路径
                pass

            if self.settings.get("model_mode") == "local":
                raw = self._call_ollama()
            else:
                raw = self._call_deepseek()
            ai_result = parse_ai_reply(raw, self.language)
            self._handle_privileged(ai_result)
            self.finished_ok.emit(ai_result)
        except Exception as e:  # 网络错误、服务未启动等统一走 error
            self.finished_ok.emit(AIResult(ok=False, error=str(e)))

    # ------------------------------------------------------------ AI 高权限命令处理
    def _handle_privileged(self, result):
        """根据 AI 高权限模式开关，决定如何处理 AI 下发的系统命令。

        - 未开启高权限 → 清空 commands，不让上层执行
        - 开启高权限 → 校验每条命令：白名单自动放行执行；黑名单丢弃；其它命令保留在
          result.commands 里由上层（主窗口）弹窗让用户手动确认
        """
        cfg = self.settings.get("customize", {}) or {}
        privileged = cfg.get("ai_privileged_mode", False)
        if not privileged:
            result.commands = []
            return

        if not result.commands:
            return

        from .safe_exec import validate_command
        import subprocess
        auto_run: list[str] = []
        pending: list[str] = []
        for cmd in result.commands:
            allowed, _reason = validate_command(cmd)
            if allowed:
                auto_run.append(cmd)
            else:
                # 黑名单被 reason 命中会在这里落到 pending，让上层区分；
                # 简单起见：所有未自动放行的都给上层处理
                pending.append(cmd)
        # 自动执行白名单命令（后台静默）
        for cmd in auto_run:
            try:
                subprocess.Popen(cmd, shell=True)
            except Exception:
                pass
        # 把需要用户确认 / 黑名单的命令透传给上层
        result.commands = pending

    # ------------------------------------------------------------ 云端 DeepSeek
    def _call_deepseek(self) -> str:
        api_key = self.settings.get("api_key", "").strip()
        if not api_key:
            raise RuntimeError("尚未配置云端 API 密钥，请到 设置 → API接口管理 中填写")
        base = self.settings.get("api_base", "https://api.deepseek.com").rstrip("/")
        # 显式传 max_tokens：DeepSeek 默认 4096，长 HTML/项目代码会被截断
        # 自动检测：H5 / harmony 这种长输出语言用 8192，其它用 4096
        max_tokens = 8192 if self.language in ("h5", "harmony") else 4096
        resp = requests.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": self.settings.get("cloud_model", "deepseek-chat"),
                "messages": [
                    {"role": "system",
                     "content": system_prompt(self.language)},
                    {"role": "user", "content": self.user_content},
                ],
                "temperature": 0.2,
                "max_tokens": max_tokens,
                "reasoning_effort": _reasoning_effort(self.settings),
                "stream": False,
            },
            timeout=180,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        finish = data["choices"][0].get("finish_reason", "")

        # 检测输出被长度截断，自动多轮续传（最多 3 轮）
        # 放宽判断：finish_reason 为 length / 空 / 或内容缺少 </html> </script> 都算截断
        def _looks_truncated(text: str) -> bool:
            low = text.lower()
            if "</html>" not in low:
                return True
            if "<script" in low and "</script>" not in low:
                return True
            return False

        max_rounds = 3
        for round_no in range(max_rounds):
            if finish not in ("length", "") and not _looks_truncated(content):
                break
            # 已经续过一轮还是被截断，再续
            try:
                resp2 = requests.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": self.settings.get("cloud_model", "deepseek-chat"),
                        "messages": [
                            {"role": "system",
                             "content": system_prompt(self.language)},
                            {"role": "user", "content": self.user_content},
                            {"role": "assistant", "content": content},
                            {"role": "user", "content":
                             "你的上一次输出被截断了（代码不完整，缺少 </script></body></html>）。"
                             "请从被截断的地方接着输出剩余代码，不要重复已输出的内容，"
                             "直接续接代码片段，不要任何解释或前后缀。"},
                        ],
                        "temperature": 0.2,
                        "max_tokens": max_tokens,
                        "stream": False,
                    },
                    timeout=180,
                )
                resp2.raise_for_status()
                d2 = resp2.json()
                chunk = d2["choices"][0]["message"]["content"]
                finish = d2["choices"][0].get("finish_reason", "")
                if not chunk.strip():
                    break
                content += chunk
            except Exception:
                break  # 续传失败就用已生成的部分

        return content

    # ------------------------------------------------------------ 本地模式
    def _call_ollama(self) -> str:
        """本地模式：优先使用软件内嵌推理引擎（llama-server + 内置 GGUF），
        内嵌引擎不可用时回退到本机 Ollama 服务。"""
        backend = self.settings.get("local_backend", "embedded")
        if backend == "embedded":
            try:
                return self._call_embedded()
            except Exception:
                # 内嵌引擎失败时尝试 Ollama 兜底
                return self._call_ollama_http()
        return self._call_ollama_http()

    def _call_embedded(self) -> str:
        """通过内嵌 llama-server（OpenAI 兼容接口）推理。"""
        from .local_engine import LocalEngine
        engine = LocalEngine(self.settings)
        base = engine.start()
        resp = requests.post(
            f"{base}/chat/completions",
            json={
                "model": "embedded",
                "messages": [
                    {"role": "system",
                     "content": system_prompt(self.language)},
                    {"role": "user", "content": self.user_content},
                ],
                "temperature": 0.2,
                "reasoning_effort": _reasoning_effort(self.settings),
                "stream": False,
            },
            timeout=1800,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    def _call_ollama_http(self) -> str:
        """调用本机 Ollama 服务（需用户已安装并启动 Ollama）。"""
        host = self.settings.get("ollama_host", "http://localhost:11434").rstrip("/")
        model = self.settings.get("local_model", "deepseek-r1:7b")
        try:
            resp = requests.post(
                f"{host}/api/chat",
                json={
                    "model": model,
                    "messages": [
                        {"role": "system",
                         "content": system_prompt(self.language)},
                        {"role": "user", "content": self.user_content},
                    ],
                    "options": {"reasoning_effort": _reasoning_effort(self.settings)},
                    "stream": False,
                },
                timeout=600,
            )
            resp.raise_for_status()
        except requests.ConnectionError:
            raise RuntimeError("内嵌引擎不可用，且无法连接本地 Ollama 服务，请先在本机启动 Ollama")
        return resp.json()["message"]["content"]


class ChatWorker(QThread):
    """自由问答线程（传统模式"向AI提问"），不做代码翻译约束。

    支持流式输出：stream_delta(str) 增量推送，done(str) 推完整文本。
    """
    done = pyqtSignal(str)            # 完整回复文本
    stream_delta = pyqtSignal(str)    # 流式增量
    error = pyqtSignal(str)

    def __init__(self, settings, question: str, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.question = question

    def run(self):
        try:
            if self.settings.get("model_mode") == "local":
                # 本地模式：内嵌引擎优先，Ollama 兜底
                if self.settings.get("local_backend", "embedded") == "embedded":
                    try:
                        from .local_engine import LocalEngine
                        base = LocalEngine(self.settings).start()
                        self._stream_openai_compatible(
                            f"{base}/chat/completions",
                            headers={},
                            payload={"model": "embedded",
                                     "messages": [{"role": "user", "content": self.question}],
                                     "reasoning_effort": _reasoning_effort(self.settings),
                                     "stream": True},
                            timeout=1800)
                        return
                    except Exception:
                        pass  # 回退 Ollama
                host = self.settings.get("ollama_host", "http://localhost:11434").rstrip("/")
                self._stream_ollama(
                    f"{host}/api/chat",
                    payload={"model": self.settings.get("local_model", "deepseek-r1:7b"),
                             "messages": [{"role": "user", "content": self.question}],
                             "options": {"reasoning_effort": _reasoning_effort(self.settings)},
                             "stream": True},
                    timeout=600)
            else:
                api_key = self.settings.get("api_key", "").strip()
                if not api_key:
                    raise RuntimeError("尚未配置云端 API 密钥")
                base = self.settings.get("api_base", "https://api.deepseek.com").rstrip("/")
                self._stream_openai_compatible(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    payload={"model": self.settings.get("cloud_model", "deepseek-chat"),
                             "messages": [{"role": "user", "content": self.question}],
                             "reasoning_effort": _reasoning_effort(self.settings),
                             "stream": True},
                    timeout=120)
        except Exception as e:
            self.error.emit(str(e))

    # ------------------------------------------------------------------ 流式接收
    def _stream_openai_compatible(self, url: str, headers: dict, payload: dict, timeout: int):
        """OpenAI 兼容 SSE：data: {...}\n\n  逐行解析，提取 choices[0].delta.content。"""
        full = []
        resp = requests.post(url, headers=headers, json=payload, stream=True, timeout=timeout)
        resp.raise_for_status()
        for raw in resp.iter_lines(decode_unicode=True):
            if not raw:
                continue
            line = raw.strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                import json as _json
                chunk = _json.loads(data)
                delta = chunk["choices"][0].get("delta", {}).get("content", "")
                if delta:
                    full.append(delta)
                    self.stream_delta.emit(delta)
            except Exception:
                continue
        self.done.emit("".join(full))

    def _stream_ollama(self, url: str, payload: dict, timeout: int):
        """Ollama /api/chat 流式：每行一个 JSON，含 message.content。"""
        full = []
        resp = requests.post(url, json=payload, stream=True, timeout=timeout)
        resp.raise_for_status()
        for raw in resp.iter_lines(decode_unicode=True):
            if not raw:
                continue
            try:
                import json as _json
                chunk = _json.loads(raw)
                delta = chunk.get("message", {}).get("content", "")
                if delta:
                    full.append(delta)
                    self.stream_delta.emit(delta)
                if chunk.get("done"):
                    break
            except Exception:
                continue
        self.done.emit("".join(full))


# ---------------------------------------------------------------- 辅助接口
def fetch_balance(settings) -> str:
    """查询 DeepSeek API 余额（OpenAI 兼容的 /user/balance 接口）。"""
    api_key = settings.get("api_key", "").strip()
    if not api_key:
        return "未配置 API 密钥"
    base = settings.get("api_base", "https://api.deepseek.com").rstrip("/")
    try:
        resp = requests.get(f"{base}/user/balance",
                            headers={"Authorization": f"Bearer {api_key}"}, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        infos = data.get("balance_infos", [])
        if infos:
            return f"{infos[0].get('total_balance', '?')} {infos[0].get('currency', '')}"
        return "查询成功，但无余额信息"
    except Exception as e:
        return f"查询失败：{e}"


def list_ollama_models(settings) -> list[str]:
    """列出本机 Ollama 已安装的模型。"""
    host = settings.get("ollama_host", "http://localhost:11434").rstrip("/")
    resp = requests.get(f"{host}/api/tags", timeout=10)
    resp.raise_for_status()
    return [m["name"] for m in resp.json().get("models", [])]
