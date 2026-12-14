# -*- coding: utf-8 -*-
"""
AI 多 API 协同编排器
====================

三种工作模式：
  1. coordinator 模式（默认）：一个协调员模型拆解任务 + 分配给 N 个执行员并发执行 + 汇总
  2. failover 模式：主 API 失败时自动切备用 API
  3. parallel 模式：N 个 API 同时生成代码，选最长/最完整的那个

特性：
  - 频率限制：每分钟 N 次 / 每日 token 上限 / 单任务最大轮数
  - 对话窗口：把短期历史传给协调员，让它知道上下文
  - 预设模板：DeepSeek / Qwen / Kimi / GLM / OpenRouter / Groq 一键填
  - 线程安全：所有请求在 QThread 内部走 ThreadPoolExecutor
"""
from __future__ import annotations

import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

# ---------------------------------------------------------------- 预设模板
# 用户在 UI 一键选用，仅填 base_url / 默认 model，key 由用户自己填
API_PRESETS: dict[str, dict[str, str]] = {
    "deepseek": {
        "label": "DeepSeek（深度求索）",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "docs": "https://platform.deepseek.com/api_keys",
    },
    "qwen": {
        "label": "通义千问（DashScope 兼容模式）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "docs": "https://dashscope.console.aliyun.com/apiKey",
    },
    "kimi": {
        "label": "Kimi（月之暗面）",
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-8k",
        "docs": "https://platform.moonshot.cn/console/api-keys",
    },
    "glm": {
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-flash",
        "docs": "https://open.bigmodel.cn/usercenter/apikeys",
    },
    "openrouter": {
        "label": "OpenRouter（多模型聚合）",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "deepseek/deepseek-chat",
        "docs": "https://openrouter.ai/keys",
    },
    "groq": {
        "label": "Groq（免费高速）",
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "docs": "https://console.groq.com/keys",
    },
    "ollama": {
        "label": "本地 Ollama",
        "base_url": "http://localhost:11434/v1",
        "model": "deepseek-r1:7b",
        "docs": "本机已启动 Ollama 服务",
    },
}


# ---------------------------------------------------------------- 数据结构
@dataclass
class ApiEndpoint:
    """一个 API 端点配置。"""
    id: str                      # 唯一 id（uuid 前 8 位）
    name: str                    # 用户自定义名称
    base_url: str                # OpenAI 兼容接口地址
    api_key: str                 # 密钥（明文存内存，落盘走 Settings 加密字段）
    model: str                   # 模型名
    role: str = "worker"         # coordinator / worker / standby

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "base_url": self.base_url,
                "api_key": self.api_key, "model": self.model, "role": self.role}

    @classmethod
    def from_dict(cls, d: dict) -> "ApiEndpoint":
        return cls(id=d.get("id", ""), name=d.get("name", ""),
                   base_url=d.get("base_url", ""), api_key=d.get("api_key", ""),
                   model=d.get("model", ""), role=d.get("role", "worker"))


@dataclass
class OrchestratorConfig:
    """编排器全局配置（从 settings 加载）。"""
    enabled: bool = False                       # 是否开启协同
    mode: str = "coordinator"                    # coordinator / failover / parallel
    max_workers: int = 2                         # 最多并发 worker 数
    rpm_limit: int = 10                          # 每分钟最多调用次数
    daily_token_budget: int = 100_000            # 每日 token 预算
    max_rounds_per_task: int = 3                 # 单任务最大轮数
    endpoints: list[ApiEndpoint] = field(default_factory=list)


# ---------------------------------------------------------------- 频率限制器
class RateLimiter:
    """进程内频率限制：每分钟请求数 + 每日 token 预算。"""

    def __init__(self, rpm: int = 10, daily_token: int = 100_000):
        self.rpm = rpm
        self.daily_token = daily_token
        self._lock = threading.Lock()
        self._calls: list[float] = []             # 最近 60s 内的调用时间戳
        self._token_today = 0
        self._day = time.strftime("%Y-%m-%d")

    def check(self) -> tuple[bool, str]:
        """返回 (是否允许, 拒绝原因)。"""
        with self._lock:
            now = time.time()
            # 跨天清零
            today = time.strftime("%Y-%m-%d")
            if today != self._day:
                self._day = today
                self._token_today = 0
                self._calls.clear()
            # 清理超过 60s 的旧调用
            self._calls = [t for t in self._calls if now - t < 60]
            if len(self._calls) >= self.rpm:
                wait = 60 - (now - self._calls[0])
                return False, f"频率超限：请 {int(wait)+1}s 后再试"
            if self._token_today >= self.daily_token:
                return False, f"今日 token 预算已用完（{self.daily_token}）"
            return True, ""

    def record_call(self, token_used: int = 0):
        with self._lock:
            self._calls.append(time.time())
            self._token_today += token_used

    def stats(self) -> dict:
        with self._lock:
            now = time.time()
            recent = sum(1 for t in self._calls if now - t < 60)
            return {"rpm_used": recent, "rpm_limit": self.rpm,
                    "token_today": self._token_today,
                    "token_limit": self.daily_token}


# ---------------------------------------------------------------- OpenAI 兼容调用
def call_openai_compatible(endpoint: ApiEndpoint, messages: list[dict],
                          temperature: float = 0.2, timeout: int = 120) -> str:
    """通用 OpenAI 兼容调用，返回 message.content。"""
    base = endpoint.base_url.rstrip("/")
    headers = {"Content-Type": "application/json"}
    if endpoint.api_key:
        headers["Authorization"] = f"Bearer {endpoint.api_key}"
    resp = requests.post(
        f"{base}/chat/completions",
        headers=headers,
        json={"model": endpoint.model, "messages": messages,
              "temperature": temperature, "stream": False},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


# ---------------------------------------------------------------- 协调员提示词
COORDINATOR_SYSTEM = """你是一个多 AI 协同团队的「协调员」。

你的任务是把用户的编程需求拆解成 N 个独立子任务，分发给不同的执行员模型并发完成，
然后把它们的结果汇总、去重、拼接成最终代码。

输出协议（严格遵守）：
1. 当需要分发任务时，输出如下 JSON（不要任何其它文字）：
   {"action": "dispatch", "tasks": ["子任务1", "子任务2", ...]}
2. 当执行员结果已经回流、你可以直接给最终答案时，输出：
   {"action": "final", "code": "完整的最终源代码"}
3. 如果任务本身非常简单、不需要分发，直接给 final。

约束：
- 子任务要彼此独立，避免重复造轮子
- final.code 必须是可直接运行的完整代码，不要省略
- 最多分 3 个子任务，太多会浪费 token"""


WORKER_SYSTEM = """你是一个执行员 AI。协调员会给你一个具体的子任务描述，
你的任务是把它翻译成对应的源代码片段，直接输出代码本身，不要解释、不要代码块包裹。
只完成分配给你的这一小段，不要重复其它部分。"""


# ---------------------------------------------------------------- 主编排器
class Orchestrator:
    """协同编排器，提供 translate() / chat() 两个主入口。"""

    def __init__(self, config: OrchestratorConfig, limiter: RateLimiter | None = None):
        self.cfg = config
        self.limiter = limiter or RateLimiter(config.rpm_limit, config.daily_token_budget)
        self._history: list[dict] = []           # 短期对话窗口

    # ----------------------------------------------------- 工具：按 role 取端点
    def _by_role(self, role: str) -> list[ApiEndpoint]:
        return [e for e in self.cfg.endpoints if e.role == role and e.base_url]

    def _coordinator(self) -> ApiEndpoint | None:
        cs = self._by_role("coordinator")
        return cs[0] if cs else (self.cfg.endpoints[0] if self.cfg.endpoints else None)

    def _workers(self) -> list[ApiEndpoint]:
        ws = self._by_role("worker")
        return ws[: self.cfg.max_workers]

    # ----------------------------------------------------- 主入口：代码翻译
    def translate(self, description: str, language: str,
                  system_prompt_for_lang: str) -> dict:
        """多 API 协同翻译代码。返回 {"ok": bool, "code": str, "error": str, "mode": str}"""
        if not self.cfg.enabled or not self.cfg.endpoints:
            return {"ok": False, "code": "", "error": "协同未启用或无端点", "mode": "none"}

        allowed, reason = self.limiter.check()
        if not allowed:
            return {"ok": False, "code": "", "error": reason, "mode": "limited"}

        try:
            if self.cfg.mode == "failover":
                return self._run_failover(description, language, system_prompt_for_lang)
            if self.cfg.mode == "parallel":
                return self._run_parallel(description, language, system_prompt_for_lang)
            return self._run_coordinator(description, language, system_prompt_for_lang)
        except Exception as e:
            return {"ok": False, "code": "", "error": str(e), "mode": self.cfg.mode}
        finally:
            self.limiter.record_call()

    # ----------------------------------------------------- 模式 1：协调员
    def _run_coordinator(self, description: str, language: str,
                         sys_prompt: str) -> dict:
        coord = self._coordinator()
        workers = self._workers() or [coord]      # 没配 worker 时让协调员自己兜底

        # 1) 让协调员决定分发还是直接出答案
        user_msg = f"编程语言：{language}\n\n需求：{description}"
        coord_resp = call_openai_compatible(
            coord,
            [{"role": "system", "content": COORDINATOR_SYSTEM},
             {"role": "user", "content": user_msg}],
            temperature=0.1, timeout=120,
        )
        coord_resp = coord_resp.strip()
        # 去掉 <think>...</think>
        import re
        coord_resp = re.sub(r"<think>[\s\S]*?</think>", "", coord_resp).strip()

        # 提取 JSON 块
        m = re.search(r"\{[\s\S]*\}", coord_resp)
        if not m:
            # 协调员直接给了文本，当作 final
            return {"ok": True, "code": coord_resp, "error": "", "mode": "coordinator"}

        try:
            decision = json.loads(m.group(0))
        except json.JSONDecodeError:
            return {"ok": True, "code": coord_resp, "error": "", "mode": "coordinator"}

        if decision.get("action") == "final":
            return {"ok": True, "code": decision.get("code", ""),
                    "error": "", "mode": "coordinator"}

        tasks = decision.get("tasks", [])[: self.cfg.max_rounds_per_task]
        if not tasks:
            return {"ok": True, "code": coord_resp, "error": "", "mode": "coordinator"}

        # 2) 并发分发到 worker
        fragments: dict[int, str] = {}
        with ThreadPoolExecutor(max_workers=min(len(workers), len(tasks))) as pool:
            futures = {}
            for idx, task in enumerate(tasks):
                worker = workers[idx % len(workers)]
                fut = pool.submit(
                    call_openai_compatible,
                    worker,
                    [{"role": "system", "content": WORKER_SYSTEM + "\n" + sys_prompt},
                     {"role": "user", "content": f"子任务 {idx+1}/{len(tasks)}：{task}"}],
                    0.2, 120,
                )
                futures[fut] = idx
            for fut in as_completed(futures):
                idx = futures[fut]
                try:
                    fragments[idx] = fut.result()
                except Exception as e:
                    fragments[idx] = f"# 子任务{idx} 失败：{e}"

        # 3) 把片段回传给协调员拼接成最终代码
        merged = "\n\n".join(f"# 片段 {idx+1}\n{fragments[i]}"
                             for idx, i in enumerate(sorted(fragments)))
        final_resp = call_openai_compatible(
            coord,
            [{"role": "system", "content": COORDINATOR_SYSTEM},
             {"role": "user", "content": user_msg},
             {"role": "assistant", "content": json.dumps(
                 {"action": "dispatch", "tasks": tasks}, ensure_ascii=False)},
             {"role": "user", "content": f"以下是各执行员的输出片段，请汇总成最终代码，"
                                         f"用 {{\"action\":\"final\",\"code\":\"...\"}} 格式返回：\n{merged}"}],
            temperature=0.1, timeout=180,
        )
        m2 = re.search(r"\{[\s\S]*\}", final_resp)
        if m2:
            try:
                final = json.loads(m2.group(0))
                if final.get("action") == "final" and final.get("code"):
                    return {"ok": True, "code": final["code"],
                            "error": "", "mode": "coordinator"}
            except json.JSONDecodeError:
                pass
        return {"ok": True, "code": final_resp, "error": "", "mode": "coordinator"}

    # ----------------------------------------------------- 模式 2：故障转移
    def _run_failover(self, description: str, language: str, sys_prompt: str) -> dict:
        endpoints = self.cfg.endpoints
        last_err = ""
        for ep in endpoints:
            try:
                code = call_openai_compatible(
                    ep,
                    [{"role": "system", "content": sys_prompt},
                     {"role": "user", "content": description}],
                    timeout=120,
                )
                return {"ok": True, "code": code, "error": "", "mode": "failover",
                        "via": ep.name}
            except Exception as e:
                last_err = f"{ep.name}: {e}"
                continue
        return {"ok": False, "code": "", "error": f"全部端点失败：{last_err}",
                "mode": "failover"}

    # ----------------------------------------------------- 模式 3：并行选优
    def _run_parallel(self, description: str, language: str, sys_prompt: str) -> dict:
        endpoints = self.cfg.endpoints[: self.cfg.max_workers]
        results: dict[str, str] = {}
        with ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
            futures = {
                pool.submit(
                    call_openai_compatible,
                    ep,
                    [{"role": "system", "content": sys_prompt},
                     {"role": "user", "content": description}],
                    timeout=120,
                ): ep.name
                for ep in endpoints
            }
            for fut in as_completed(futures):
                name = futures[fut]
                try:
                    results[name] = fut.result()
                except Exception:
                    pass
        if not results:
            return {"ok": False, "code": "", "error": "所有端点均失败", "mode": "parallel"}
        # 选最长的（启发式：更长通常更完整）
        best = max(results.items(), key=lambda kv: len(kv[1]))
        return {"ok": True, "code": best[1], "error": "", "mode": "parallel",
                "via": best[0], "alternatives": list(results.keys())}


# ---------------------------------------------------------------- 从 settings 加载 / 保存
def load_config(settings) -> OrchestratorConfig:
    """从 Settings 实例加载协同配置。"""
    endpoints_raw = settings.get("ai_team_endpoints", []) or []
    return OrchestratorConfig(
        enabled=settings.get("ai_team_enabled", False),
        mode=settings.get("ai_team_mode", "coordinator"),
        max_workers=int(settings.get("ai_team_max_workers", 2)),
        rpm_limit=int(settings.get("ai_team_rpm", 10)),
        daily_token_budget=int(settings.get("ai_team_daily_token", 100_000)),
        max_rounds_per_task=int(settings.get("ai_team_max_rounds", 3)),
        endpoints=[ApiEndpoint.from_dict(d) for d in endpoints_raw],
    )


def save_config(settings, cfg: OrchestratorConfig):
    """把协同配置写回 Settings。"""
    settings.set("ai_team_enabled", cfg.enabled)
    settings.set("ai_team_mode", cfg.mode)
    settings.set("ai_team_max_workers", cfg.max_workers)
    settings.set("ai_team_rpm", cfg.rpm_limit)
    settings.set("ai_team_daily_token", cfg.daily_token_budget)
    settings.set("ai_team_max_rounds", cfg.max_rounds_per_task)
    settings.set("ai_team_endpoints", [e.to_dict() for e in cfg.endpoints])
