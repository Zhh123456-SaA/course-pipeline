# -*- coding: utf-8 -*-
"""共享引擎：复用真源 ppt-deepreader 的配置与 LLM 客户端。

兑现 R13「两个独立程序，只共享引擎三件套」：
  - **不复制代码**，直接 import 真源 `ppt-deepreader` 的 `src.config.Settings`
    与 `src.llm.LLMClient`；
  - 于是重试/退避/超时/**截断感知**/剥思考链/密钥四级回退全都白拿，
    不用另写 HTTP 客户端，也不会重踩它那 23 条实测坑；
  - 密钥来源实测是 `dsh:credentials.yaml`，**不需要任何额外配置**。

`qa.py`（AI 出题）与 `kcs.py`（知识点提取）都从这里拿引擎。
"""
from __future__ import annotations

import os
import sys
import logging
import re
import uuid
from dataclasses import replace
from datetime import datetime
from typing import Any
from urllib.error import HTTPError, URLError

import codex_cli

HERE = os.path.dirname(os.path.abspath(__file__))
DEEPREADER = os.path.abspath(os.path.join(HERE, "..", "..", "ppt-deepreader"))

_imported = False


def error_report(error: Exception, *, stage: str) -> dict:
    """Safe failure categories; logs never include prompts, URLs or credentials."""
    chain, seen = [], set()
    current = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(current)
        current = current.__cause__ or current.__context__
    status = next((e.code for e in chain if isinstance(e, HTTPError)), None)
    if status is None:
        # The shared transport may wrap the last HTTPError without chaining it.
        match = re.search(r'HTTP(?: Error)?[ :]+(\d{3})\b', str(error), re.I)
        status = int(match[1]) if match else None
    if stage == 'save':
        code, message = 'answer_save_failed', '回答已生成，但保存失败，请先复制保留回答。'
    elif any(type(e).__name__ == 'SubscriptionLimitError' for e in chain):
        code, message = 'ai_quota', 'GPT 订阅额度暂不可用；问题已保留，稍后主动重试，不会自动改用付费 API。'
    elif any(type(e).__name__ == 'SubscriptionLoginError' for e in chain):
        code, message = 'ai_auth', '电脑上的 Codex 没有用 ChatGPT 登录；请先在 Codex 里登录再试。'
    elif any(type(e).__name__ == 'BudgetError' for e in chain):
        code, message = 'ai_budget', '预算或费用记录检查未通过，请查看费用记录；本次不会自动重发。'
    elif status in (401, 403):
        code, message = 'ai_auth', 'AI 服务拒绝了当前请求，请检查服务授权或访问限制。'
    elif status == 402:
        code, message = 'ai_credit', 'AI 服务报告额度或余额不足，请查看该服务账户。'
    elif status == 429:
        code, message = 'ai_rate_limit', 'AI 服务当前请求过多或达到额度限制，请稍后主动重试。'
    elif status and status >= 500:
        code, message = 'ai_unavailable', 'AI 服务暂时异常，请稍后主动重试。'
    elif any(isinstance(e, TimeoutError) for e in chain) or re.search(r'timed?\s*out|timeout', str(error), re.I):
        code, message = 'ai_timeout', 'AI 响应等待超时，问题已保留；本次不会自动重发。'
    elif any(isinstance(e, (URLError, ConnectionError, OSError)) for e in chain) or re.search(r'urlopen error|connection (?:reset|refused)|WinError 100\d+', str(error), re.I):
        code, message = 'ai_network', '本地学习库仍在运行，但当前未能连接 AI 服务，问题已保留。'
    else:
        code, message = 'ai_error', '本次 AI 调用未成功，问题已保留，请根据诊断编号检查。'
    diagnostic_id = uuid.uuid4().hex[:12]
    logging.getLogger(__name__).warning('%s ai_failure id=%s stage=%s code=%s type=%s http=%s',
                                       datetime.now().astimezone().isoformat(timespec='seconds'),
                                       diagnostic_id, stage, code, type(error).__name__, status or '-')
    return {'ok': False, 'code': code, 'msg': message + ' 诊断编号：' + diagnostic_id,
            'diagnostic_id': diagnostic_id}


def _ensure_path() -> None:
    global _imported
    if DEEPREADER not in sys.path:
        sys.path.insert(0, DEEPREADER)
    _imported = True


#: 学习库的交互式回答默认走本机 Codex（ChatGPT 订阅）；原 API 只在用户主动选择时使用。
DEFAULT_BACKEND = 'codex'
BACKENDS = ('codex', 'api')


def backend_of(payload) -> str:
    """前端来源 -> 后台。没给或不认识的一律按默认（codex），不静默回退付费 API。"""
    return 'api' if str((payload or {}).get('channel') or '') == 'api' else DEFAULT_BACKEND


def available(backend: str | None = None) -> tuple[bool, str]:
    """探测指定后端是否可用。返回 ``(可用, 说明)``。不联网。"""
    if (backend or DEFAULT_BACKEND) == 'codex':
        return codex_cli.status()
    if not os.path.isdir(os.path.join(DEEPREADER, "src")):
        return False, f"找不到真源引擎目录：{DEEPREADER}"
    try:
        s = settings()
        if not s.llm_api_key or s.llm_api_key == "not-needed":
            return False, "引擎可用，但没有拿到 API Key（环境变量 / .env / DSH 凭据库都没有）"
        return True, f"ok（model={s.llm_model}, key={s.llm_api_key_source}）"
    except Exception as e:  # noqa: BLE001 - 任何导入/配置失败都算不可用
        return False, f"{type(e).__name__}: {e}"


def settings():
    _ensure_path()
    from src.config import Settings  # noqa: PLC0415
    return Settings.load()


def client():
    _ensure_path()
    from src.llm import LLMClient  # noqa: PLC0415
    import billing
    import libroot
    return billing.attach(LLMClient(settings()), 'text', libroot.resolve(os.path.dirname(HERE)))


def vision_client(settings_value=None):
    """视觉调用也经同一预算闸门，沿用现有传输与模型配置。"""
    import billing
    import libroot
    configured=settings_value or settings()
    _ensure_path()
    from src.vision import VisionClient
    result=VisionClient(configured)
    result._llm=billing.attach(result._llm,'vision',libroot.resolve(os.path.dirname(HERE)))
    return result


def model_name(backend: str | None = None) -> str:
    if (backend or DEFAULT_BACKEND) == 'codex':
        return codex_cli.model_name()
    try:
        return getattr(settings(), "llm_model", "") or "?"
    except Exception:  # noqa: BLE001
        return "?"


def strip_think(text: str) -> str:
    _ensure_path()
    from src.llm import strip_think as f  # noqa: PLC0415
    return f(text)


def parse_json(text: str) -> Any:
    """宽容 JSON 解析（deepreader 的实现：围栏/废话/尾随逗号/中文引号都能吃）。"""
    _ensure_path()
    from src.llm import parse_json_lenient  # noqa: PLC0415
    return parse_json_lenient(strip_think(text or ""))


def chat(system: str, user: str, *, max_tokens: int = 4096,
         retries: int | None = None, backend: str | None = None,
         images: tuple | list = ()) -> tuple[str, dict[str, Any]]:
    """发一轮对话，返回 ``(文本, 元信息)``。元信息含真实模型名与 token 用量。

    backend='codex'（默认）走本机 Codex 的 ChatGPT 订阅，不产生 API 费用；
    backend='api' 走原有的 DeepSeek/方舟接口（批量流程与用户主动选择时使用）。
    注意：**必须读响应里的 model 字段**才知道真实使用的模型 ——
    网关会把某些 id 静默改写（deepreader 实测踩过）。
    """
    if (backend or DEFAULT_BACKEND) == 'codex':
        from mathtext import FORMAT_RULES  # noqa: PLC0415
        return codex_cli.run(system + '\n' + FORMAT_RULES, user,
                             images=tuple(images or ()), max_tokens=max_tokens)
    caller = client()
    if retries is not None:
        # Per-request client only; do not mutate the user's shared configuration.
        caller.settings = replace(caller.settings, llm_retries=max(0, int(retries)))
    from mathtext import FORMAT_RULES
    res = caller.chat(system + '\n' + FORMAT_RULES, user, max_tokens=max_tokens)
    meta = {
        "model": res.model or model_name(),
        "tokens": int((res.usage or {}).get("total_tokens") or 0),
        "usage": dict(res.usage or {}),
        "finish_reason": res.finish_reason,
        "truncated": res.truncated,
        "elapsed_s": round(res.elapsed_s, 1),
    }
    return res.text or "", meta


def chat_json(system: str, user: str, *, max_tokens: int = 4096,
              cap: int = 32000, backend: str | None = None,
              images: tuple | list = ()) -> tuple[Any, dict[str, Any]]:
    """发一轮对话并解析 JSON。

    **截断时逐级 ×2 抬升重试** —— 这是 deepreader 用真金白银换来的结论：
    同上限重发必然再截断一次（等于白烧一次推理）。本机实测模型思考链很长，
    6000 token 会被思考吃光、正文为空，所以这里必须抬升。

    抬到上限还不够就**明确报错**，并区分「上限不够」与「模型写不对」。
    """
    if (backend or DEFAULT_BACKEND) == 'codex':
        # 订阅调用没有 token 用量可读，也没有截断标记；只解析一轮，失败交给调用方处理。
        text, meta = chat(system, user, max_tokens=max_tokens, backend='codex', images=images)
        meta.update(attempts=1, tokens_escalation=[], max_tokens_used=max_tokens)
        return parse_json(text), meta
    mt = max_tokens
    ladder: list[int] = []
    last_meta: dict[str, Any] = {}
    while True:
        # 这一支只跑原 API：必须显式传 backend，否则会掉回默认的 codex。
        text, meta = chat(system, user, max_tokens=mt, backend='api')
        last_meta = meta
        if not meta.get("truncated"):
            obj = parse_json(text)
            meta["attempts"] = len(ladder) + 1
            meta["tokens_escalation"] = ladder
            meta["max_tokens_used"] = mt
            return obj, meta
        ladder.append(mt)
        if mt >= cap:
            raise ValueError(
                f"输出被截断且已抬升到上限 {cap}（抬升过程 {ladder}）—— "
                f"this 说明单次请求要吐的内容确实太大：请把 window 调小，"
                f"或降低单条输出量。**不要**把它误判成「模型写不对」。"
            )
        mt = min(mt * 2, cap)
