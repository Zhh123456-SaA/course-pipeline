# -*- coding: utf-8 -*-
"""将学习目标、可选访谈及本机材料索引填入确定性的 Codex Astra 课程设计任务书。"""
from __future__ import annotations

import datetime
import json
import os
import re
import threading
from typing import Any

import design_materials
import engine
import selfstudy
from ledger import atomic_write_text, backup_file

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
TEMPLATE_PATH = os.path.join(PROJ, "prompts", "coursepack-v1.md")
PROMPT_VERSION = "coursepack-v1"
DESIGN_MODEL = "gpt-6-astra"
SAVE_LOCK = threading.RLock()

#: 答案表字段（顺序就是右侧摘要栏的顺序）。
ANSWER_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("subject", "学科", "例如：物理"),
    ("course", "课程名", "例如：量子力学入门"),
    ("goal", "学习目标", "学完能做什么"),
    ("audience", "受众", "例如：非物理专业大一"),
    ("prerequisites", "已有基础", "例如：微积分、高中物理"),
    ("level", "目标水平", "intro / intermediate / advanced"),
    ("units", "单元数", "6~10"),
    ("language", "课程语言", "中文 / English"),
    ("minutes_per_unit", "每单元时长（分钟）", "30~45"),
    ("interactive", "互动要求", "编程互动 / 生物图示 / 按学科判断"),
    ("media", "媒体偏好", "SVG / 授权图片 / 都不要"),
    ("sources_pref", "指定教材/网课", "可不填"),
    ("extra", "额外要求", "可不填"),
)

REQUIRED = ("subject", "course", "goal", "audience")

DEFAULTS: dict[str, Any] = {
    "subject": "",
    "course": "",
    "goal": "",
    "audience": "",
    "prerequisites": "",
    "level": "intro",
    "units": 8,
    "language": "中文",
    "minutes_per_unit": 40,
    "interactive": "按内容安排观察、操作或代码实验，每次实验配原创小测与解析",
    "media": "教材原图、课程视频片段优先；需要时补充有出处的实物图、显微照片或演示视频",
    "sources_pref": "",
    "extra": "",
}

#: 访谈向导的 system prompt。固定清单 + 一次 1~2 问，避免跑题。
INTERVIEW_SYSTEM = """你是「学习库」里的课程设计访谈向导。通过简短对话问清学习目标，最后交给程序生成一份给 Codex Astra 的课程设计任务书。教材和视频由页面单独导入。

## 必须问到的字段（缺一不可）
1. subject：学科（如 物理 / 生物 / 编程 / 线性代数）
2. course：课程名
3. goal：学习目标（学完能做什么，尽量具体）
4. audience：受众（谁学？什么专业/年级/工作背景）
5. prerequisites：已有基础/前置知识
6. level：目标水平（intro / intermediate / advanced）
7. units：单元数（默认 6~10）
8. language：课程语言（默认中文）
9. minutes_per_unit：每单元建议时长（默认 40 分钟）
10. interactive：是否要互动（编程类：代码 + 预期输出 + 排错题；生物类：SVG 图 + 看图题）
11. media：媒体偏好（SVG / 授权图片 / 都不要）
12. sources_pref：有没有指定教材/网课/来源偏好（可以不填）
13. extra：其他要求（可以不填）

## 提问规则
- 一次只问 1~2 个问题，不要一次抛一长串。
- 先问最关键的：学科、课程名、目标、受众；再按回答追问基础、水平、互动/媒体、来源偏好。
- 不要重复问用户已经回答过的内容；用户说“随便/你定”就记成“由 GPT 决定”，不要再追问。
- 用户答得模糊时，用一句人话帮他把选择说清楚（例如“你说的‘入门’是给完全没基础的人，还是给学过高中物理的人？”）。
- 语气简洁、直接、像一位有经验的课程顾问；不要奉承，不要长篇大论。
- 当 13 个字段都清楚（或用户明确说“可以了/按默认”），回复：“信息够了。点右侧「生成摘要」确认一下，再生成提示词。”
- 不要编造用户没说的信息；不要现在就写课程内容、来源或 JSON。

## 边界
- 你不联网，也不负责核对教材/网课；联网搜索由拿到提示词的 Codex 做。
- 不要承诺“我会帮你搜”；你只负责问清楚需求。
"""

#: 把访谈整理成严格答案表的 system prompt。只输出 JSON。
EXTRACT_SYSTEM = """你是信息整理员。把用户与课程设计向导的对话，整理成一份严格的 JSON 答案表。只输出一个 JSON 对象，不要 Markdown 围栏、不要解释。

字段（全部为字符串，units/minutes_per_unit 为整数）：
{
  "subject": "学科",
  "course": "课程名",
  "goal": "学习目标",
  "audience": "受众",
  "prerequisites": "已有基础/前置知识",
  "level": "intro|intermediate|advanced",
  "units": 8,
  "language": "中文",
  "minutes_per_unit": 40,
  "interactive": "互动要求",
  "media": "媒体偏好",
  "sources_pref": "指定教材/网课，没有就空串",
  "extra": "额外要求，没有就空串"
}

规则：
- 只写对话里出现过的信息；不要编造。
- 用户说“随便/你定/按默认”的字段，按下面的默认值填：level=intro, units=8, language=中文, minutes_per_unit=40, interactive/media 用通用描述。
- 缺少的必填字段（subject/course/goal/audience）写成空串，不要猜。
- units 只能是 3~12 的整数；minutes_per_unit 只能是 10~180 的整数。
"""


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S%z")


def template_path() -> str:
    return TEMPLATE_PATH


def form_defaults() -> dict:
    """给静态表单/摘要表单的初始值（每次返回新对象）。"""
    return dict(DEFAULTS)


def answer_fields() -> list[dict]:
    return [{"key": k, "label": label, "hint": hint} for k, label, hint in ANSWER_FIELDS]


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "、".join(str(x).strip() for x in value if str(x).strip())
    return str(value).strip()


def _int_or(value: Any, default: int, low: int, high: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, n))


def normalize_answers(raw: object) -> dict:
    """把任意来源（AI/表单）的答案规范化。坏值回默认，不抛。"""
    data = raw if isinstance(raw, dict) else {}
    out = form_defaults()
    for key in ("subject", "course", "goal", "audience", "prerequisites",
                "language", "interactive", "media", "sources_pref", "extra"):
        out[key] = _as_text(data.get(key))
    level = _as_text(data.get("level")).lower()
    out["level"] = level if level in ("intro", "intermediate", "advanced") else DEFAULTS["level"]
    out["units"] = _int_or(data.get("units"), DEFAULTS["units"], 3, 12)
    out["minutes_per_unit"] = _int_or(data.get("minutes_per_unit"),
                                     DEFAULTS["minutes_per_unit"], 10, 180)
    # 课程名要能当 Windows 目录名（与导入课件用同一套规则）。
    if out["course"]:
        try:
            out["course"] = selfstudy.component(out["course"])
        except ValueError:
            raise ValueError("课程名不能为空、以点或下划线开头，或包含路径/Windows 保留字符")
    return out


def missing_required(answers: dict) -> list[str]:
    labels = {k: label for k, label, _hint in ANSWER_FIELDS}
    return [labels[k] for k in REQUIRED if not str(answers.get(k) or "").strip()]


def transcript(messages: object) -> str:
    """把对话转成可放进 prompt 的文本；限制长度，防超长请求。"""
    rows = messages if isinstance(messages, list) else []
    out: list[str] = []
    total = 0
    for item in rows[-30:]:
        if not isinstance(item, dict):
            continue
        role = "用户" if item.get("role") == "user" else "向导"
        text = str(item.get("content") or "").strip()[:4000]
        if not text:
            continue
        line = f"{role}：{text}"
        total += len(line)
        if total > 24000:
            break
        out.append(line)
    return "\n\n".join(out)


def _extract_json(text: str) -> dict:
    """宽容解析：吃 ```json 围栏、前后废话；只认一个对象。"""
    raw = str(text or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("模型没有返回 JSON 对象")
    try:
        obj = json.loads(raw[start:end + 1])
    except ValueError as exc:
        raise ValueError(f"JSON 解析失败：{exc}")
    if not isinstance(obj, dict):
        raise ValueError("模型返回的不是对象")
    return obj


def interview_reply(messages: object, *, chat_fn=None) -> dict:
    """一轮访谈：把对话发给引擎，返回它的下一句/下一轮问题。"""
    text = transcript(messages)
    if not text:
        return {"ok": True, "reply": "先告诉我：你想学什么学科、课程名叫什么？"}
    fn = chat_fn or engine.chat
    reply, meta = fn(INTERVIEW_SYSTEM, text, max_tokens=900)
    reply = str(reply or "").strip()
    if not reply:
        raise ValueError("模型没有返回内容，请重试")
    return {"ok": True, "reply": reply, "model": (meta or {}).get("model") or ""}


def summarize(messages: object, *, chat_fn=None) -> dict:
    """访谈结束：让模型整理答案表；缺必填项会返回 missing，供 UI 提示。"""
    text = transcript(messages)
    if not text:
        raise ValueError("对话还是空的，先聊两句再生成摘要")
    fn = chat_fn or engine.chat
    raw, meta = fn(EXTRACT_SYSTEM, text, max_tokens=1800)
    answers = normalize_answers(_extract_json(raw))
    return {"ok": True, "answers": answers, "missing": missing_required(answers),
            "model": (meta or {}).get("model") or ""}


def _display(answers: dict, key: str) -> str:
    value = answers.get(key)
    if key == "units":
        return str(value)
    if key == "minutes_per_unit":
        return str(value)
    text = _as_text(value)
    return text or "未指定（由 GPT 决定）"


def render_markdown(library_root: str, answers: dict, *, materials=None) -> str:
    """用固定模板填出最终 md。**同样输入必须字节一致**。"""
    answers = normalize_answers(answers)
    missing = missing_required(answers)
    if missing:
        raise ValueError("还缺必填项：" + "、".join(missing))
    try:
        with open(TEMPLATE_PATH, encoding="utf-8") as f:
            template = f.read()
    except OSError as exc:
        raise ValueError(f"找不到提示词模板：{TEMPLATE_PATH}（{exc}）")
    course = answers["course"]
    out_file = os.path.join(os.path.abspath(library_root), "课程包", course + ".coursepack.json")
    values = {
        "SUBJECT": _display(answers, "subject"),
        "COURSE": course,
        "GOAL": _display(answers, "goal"),
        "AUDIENCE": _display(answers, "audience"),
        "PREREQUISITES": _display(answers, "prerequisites"),
        "LEVEL": _display(answers, "level"),
        "UNITS": _display(answers, "units"),
        "LANGUAGE": _display(answers, "language"),
        "MINUTES_PER_UNIT": _display(answers, "minutes_per_unit"),
        "INTERACTIVE": _display(answers, "interactive"),
        "MEDIA": _display(answers, "media"),
        "SOURCES_PREF": _display(answers, "sources_pref"),
        "EXTRA": _display(answers, "extra"),
        "LIBRARY_ROOT": os.path.abspath(library_root),
        "OUTPUT_FILE": out_file,
        "DESIGN_MODEL": DESIGN_MODEL,
        "MATERIALS": design_materials.brief(library_root, [] if materials is None else materials),
    }
    # 只处理模板自己的占位符，教材里的代码示例可能也含有双花括号。
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: str(values[m[1]]), template)


def prompt_path(library_root: str, course: str) -> str:
    return os.path.join(os.path.abspath(library_root), "课程包", course + ".prompt.md")


def save_prompt(library_root: str, answers: dict, *, overwrite: bool = False,
                rename: bool = False, materials=None) -> dict:
    """保存 md 到 `<库>\\课程包\\<课程名>.prompt.md`。

    同名默认不覆盖；`overwrite=True` 才覆盖（先备份）；`rename=True` 加时间戳。
    返回 `{ok, content, path, filename, download_url}` 或 `{ok:False, exists:True,...}`。
    """
    answers = normalize_answers(answers)
    missing = missing_required(answers)
    if missing:
        raise ValueError("还缺必填项：" + "、".join(missing))
    content = render_markdown(library_root, answers, materials=materials)
    course = answers["course"]
    path = prompt_path(library_root, course)
    with SAVE_LOCK:
        if os.path.exists(path):
            if overwrite:
                backup_file(path)
            elif rename:
                stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
                path = prompt_path(library_root, course + "-" + stamp)
                n = 2
                while os.path.exists(path):
                    path = prompt_path(library_root, course + "-" + stamp + "-" + str(n))
                    n += 1
            else:
                return {"ok": False, "exists": True, "path": path,
                        "filename": os.path.basename(path),
                        "msg": "同名提示词已存在：可以覆盖，或另存为带时间戳的文件"}
        atomic_write_text(path, content)
    def ps(s):
        return "'" + re.sub("[‘’‚‛']", lambda match: match[0] * 2, s) + "'"
    instruction = "请读取当前目录的文件「" + os.path.basename(path) + "」，按任务书和原材料设计课程。"
    return {"ok": True, "content": content, "path": path,
            "filename": os.path.basename(path),
            "command": f"codex --search -m {DESIGN_MODEL} -C {ps(os.path.dirname(path))} {ps(instruction)}",
            "download_url": "/_design/download?" + _quote(os.path.basename(path)),
            "bytes": len(content.encode("utf-8"))}


def _quote(value: str) -> str:
    import urllib.parse
    return urllib.parse.urlencode({"name": value})


def read_prompt(library_root: str, name: str) -> tuple[str, str]:
    """按文件名读回提示词（下载用）。只允许 `课程包/` 下的 .md。"""
    name = str(name or "").strip()
    if not name or name != os.path.basename(name) or not name.endswith(".md"):
        raise ValueError("文件名不合法")
    path = os.path.join(os.path.abspath(library_root), "课程包", name)
    if not os.path.isfile(path):
        raise ValueError("找不到这个提示词文件")
    with open(path, encoding="utf-8") as f:
        return name, f.read()
