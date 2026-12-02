"""Import and study a v1 coursepack from its single ledger copy."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
from urllib.parse import quote

import design_materials as materials
from ledger import atomic_write_json, dumps, load_json
from selfstudy import component, contained, course_dir

LIMIT = 10 << 20
LOCK = threading.RLock()
TIERS = ("basic", "apply", "challenge")
TYPES = {"single_choice", "multiple_choice", "true_false", "fill_blank", "short_answer"}


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"缺少有效的{label}")
    return value


def _items(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label}需要列表")
    return value


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", value):
        raise ValueError("单元、题目或来源编号无效")
    return value


def _index(rows, label):
    indexed = {}
    for row in _items(rows, label):
        if not isinstance(row, dict):
            raise ValueError(f"{label}条目格式不正确")
        key = _id(row.get("id"))
        if key in indexed:
            raise ValueError(f"{label}编号重复：{key}")
        indexed[key] = row
    return indexed


def _refs(ids, available, label):
    if any(_id(key) not in available for key in _items(ids, label)):
        raise ValueError(f"{label}引用了不存在的编号")


def questions(unit):
    return [q for tier in TIERS for q in unit["practice"].get(tier, [])]


def _validate_question(q, sources):
    kind = q.get("type")
    if kind not in TYPES:
        raise ValueError("小测题型不受支持")
    _text(q.get("stem"), "题干")
    _text(q.get("explanation"), "解析")
    _refs(q.get("source_ids", []), sources, "小测出处")
    if kind == "short_answer":
        _text(q.get("reference_answer"), "参考答案")
        rubric = _items(q.get("rubric"), "评分要点")
        if not rubric or not all(isinstance(s, str) and s.strip() for s in rubric):
            raise ValueError("简答题缺少评分要点")
        return
    answers = _items(q.get("answer"), "小测答案")
    if not answers or not all(isinstance(k, str) and k.strip() for k in answers):
        raise ValueError("小测答案为空")
    if kind != "fill_blank":
        opts = _items(q.get("options"), "选项")
        keys = [_text(opt.get("key"), "选项编号") for opt in opts]
        for opt in opts:
            _text(opt.get("text"), "选项文字")
        if (len(keys) < 2 or len(set(keys)) != len(keys) or not set(answers) <= set(keys)
                or (kind != "multiple_choice" and len(answers) != 1)):
            raise ValueError("小测选项或答案不匹配")


def _location(lib, ref):
    row = materials.record(lib, ref.get("material_id"))
    _text(ref.get("label"), "主材料章节或分集")
    if row["kind"] == "url":
        materials.web_url(ref.get("url") or row["url"])
    if row.get("pages"):
        n = ref.get("page")
        if type(n) is not int or not 1 <= n <= row["pages"]:
            raise ValueError("主材料 PDF 页码超出范围")
    elif row["kind"] == "book":
        n = ref.get("line")
        if type(n) is not int or not 1 <= n <= row["entries"][-1]["line"]:
            raise ValueError("主材料行号超出范围")
    if row["kind"] in ("video", "captions") or "start" in ref or "end" in ref:
        start, end = ref.get("start"), ref.get("end")
        if not all(type(t) in (int, float) and math.isfinite(t) for t in (start, end)) or not 0 <= start < end:
            raise ValueError("视频需要有效的起止秒数")
        if row.get("duration") and end > row["duration"] + .05:
            raise ValueError("片段超出视频时长")
        if row["kind"] == "captions" and not any(c["end"] > start and c["start"] < end for c in row["entries"]):
            raise ValueError("指定时段没有字幕")


def _validate_block(b, local_questions, sources):
    kind = b.get("type")
    fields = {"prose": "markdown", "callout": "markdown", "code": "code", "svg": "svg",
              "html": "html", "image": "alt", "video": "title", "lab": "title",
              "table": None, "objectives": None}
    if kind not in fields:
        raise ValueError(f"不支持的内容块：{kind}")
    if fields[kind]:
        _text(b.get(fields[kind]), fields[kind])
    if kind in ("image", "video"):
        materials.web_url(b.get("url"))
        if b.get("source_url"):
            materials.web_url(b["source_url"])
        _text(b.get("attribution"), "媒体出处")
        if kind == "image":
            _text(b.get("license"), "图片许可")
        if kind == "video" and ("start" in b or "end" in b):
            start, end = b.get("start"), b.get("end")
            if not all(type(t) in (int, float) and math.isfinite(t) for t in (start, end)) or not 0 <= start < end:
                raise ValueError("视频补充资料的起止时间无效")
    if kind in ("svg", "html") and len(str(b[fields[kind]]).encode("utf-8")) > 200 * 1024:
        raise ValueError("图示或交互内容超过 200 KB")
    if kind == "lab":
        if not _items(b.get("steps"), "实验步骤") or not b.get("check_ids"):
            raise ValueError("实验需要操作步骤和关联小测")
        for step in b["steps"]:
            _text(step, "实验步骤")
        _text(b.get("expected"), "观察或验算目标")
        _refs(b["check_ids"], local_questions, "实验小测")
        if b.get("environment") not in (None, "", "python", "pytorch-cpu"):
            raise ValueError("请选择 Python 或 PyTorch CPU 实验环境")
    if kind == "objectives":
        _items(b.get("items"), "目标")
    if kind == "table":
        _items(b.get("headers"), "表头")
        for row in _items(b.get("rows"), "表格"):
            _items(row, "表格行")
    _refs(b.get("source_ids", []), sources, "内容出处")


def parse(lib, raw):
    if not raw or len(raw) > LIMIT:
        raise ValueError("课程包为空或超过 10 MB")
    try:
        pack = json.loads(raw.decode("utf-8-sig"))
        if pack["format"] != "coursepack" or type(pack["version"]) is not int or pack["version"] != 1:
            raise ValueError("需要 v1 的 .coursepack.json 课程包")
        course = pack["course"]
        component(course["title"])
        _text(course["subject"], "学科")
        sources = _index(pack["sources"], "来源")
        for src in sources.values():
            materials.web_url(src["url"])
            _text(src["title"], "来源标题")
        units = _index(pack["units"], "单元")
        folded_uids = {uid.casefold() for uid in units}
        if len(folded_uids) != len(units):
            raise ValueError("单元编号不可只以大小写区分")
        order = _items(pack["path"]["sequence"], "课程顺序")
        if not units or len(order) != len(units) or set(order) != set(units):
            raise ValueError("课程顺序与单元编号不一致")
        positions = {uid: i for i, uid in enumerate(order)}
        for edge in _items(pack["path"].get("edges", []), "单元前置关系"):
            if positions[edge["from"]] >= positions[edge["to"]]:
                raise ValueError("前置关系与课程顺序冲突")
        all_q = list(_items(pack["diagnostic"]["items"], "课前小测"))
        _index(all_q, "课前小测")
        for u in units.values():
            _text(u["title"], "单元标题")
            _refs(u.get("source_ids", []), sources, "单元出处")
            for ref in _items(u.get("source_refs", []), "主材料定位"):
                _location(lib, ref)
            for tier in TIERS:
                _items(u["practice"].get(tier, []), "练习")
            qq = questions(u)
            local = _index(qq, "单元小测")
            all_q.extend(qq)
            blocks = _items(u["blocks"], "教学内容")
            if not blocks:
                raise ValueError("单元缺少教学内容")
            for b in blocks:
                _validate_block(b, local, sources)
            if (any(b.get("environment") for b in blocks if b["type"] == "lab")
                    and not python_blocks(u)):
                raise ValueError("代码实验缺少本单元的 Python 代码")
            if python_blocks(u):
                component(u["id"])
        for q in _index(all_q, "全课程小测").values():
            _validate_question(q, sources)
    except (KeyError, TypeError, AttributeError, UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError("课程包结构不完整或 JSON 无法读取，请让 Astra 修正后重试") from exc
    return pack


def url(title, unit=""):
    return "/_p/" + quote(title, safe="") + ("/" + quote(unit, safe="") if unit else "")


def accept(lib, raw, *, confirm=False):
    pack = parse(lib, raw)
    course = pack["course"]
    title = course["title"]
    info = {"ok": True, "title": title, "subject": course["subject"],
            "units": [u["title"] for u in pack["units"]], "sources": len(pack["sources"]),
            "questions": len(pack["diagnostic"]["items"]) + sum(len(questions(u)) for u in pack["units"])}
    root = course_dir(lib, title)
    if not confirm:
        return info
    with LOCK:
        if root.exists():
            existing = load_json(str(root / ".ledger" / "coursepack.json"))
            if existing == pack:
                return dict(info, url=url(title), duplicate=True)
            raise ValueError("已有同名课程。请在课程包里更改课程名后重试")
        # 创建完整新课程后一次发布，读者看不到只有目录没有账本的状态。
        with tempfile.TemporaryDirectory(prefix=".pack-", dir=lib) as tmp:
            stage = Path(tmp) / "course"
            atomic_write_json(str(stage / ".ledger" / "coursepack.json"), pack)
            stage.rename(root)
    return dict(info, url=url(title), duplicate=False)


def load(lib, title):
    pack = load_json(str(course_dir(lib, title) / ".ledger" / "coursepack.json"))
    if not pack:
        raise ValueError("课程包不存在")
    return pack


def unit_of(pack, uid):
    for unit in pack["units"]:
        if unit["id"] == uid:
            return unit
    raise ValueError("课程单元不存在")


def grade(q, reply):
    if not isinstance(reply, list) or not reply or len(reply) > 100:
        raise ValueError("请先作答")
    if not all(isinstance(s, str) and s.strip() and len(s) <= 8000 for s in reply):
        raise ValueError("答案为空或过长")
    kind = q["type"]
    if kind in ("fill_blank", "short_answer") and len(reply) != 1:
        raise ValueError("请填写一个答案")
    if kind == "short_answer":
        return {"correct": None, "feedback": q["reference_answer"] + " · " + "、".join(q["rubric"]) + "。 " + q["explanation"]}
    if kind == "fill_blank":
        correct = reply[0].strip().casefold() in {s.strip().casefold() for s in q["answer"]}
    else:
        if not set(reply) <= {o["key"] for o in q["options"]} or (kind != "multiple_choice" and len(reply) != 1):
            raise ValueError("请选择有效选项")
        correct = set(reply) == set(q["answer"])
    return {"correct": correct, "feedback": q["explanation"]}


def answer(lib, data):
    import pack_evidence
    title, uid = data["course"], data.get("unit") or ""
    pack = load(lib, title)
    pool = questions(unit_of(pack, uid)) if uid else pack["diagnostic"]["items"]
    q = next((q for q in pool if q["id"] == data.get("qid")), None)
    if not q:
        raise ValueError("该单元没有这道题")
    reply = data.get("reply")
    action = data.get("action", "answer")
    if action not in ("answer", "hint"):
        raise ValueError("无效的作答操作")
    result = (grade(q, reply) if action == "answer" else
              {"correct": None, "feedback": pack_evidence.hint_text(q)})
    path = str(course_dir(lib, title) / ".ledger" / "coursepack_answers.json")
    with LOCK:
        saved = load_json(path, {})
        previous = saved.get(q["id"])
        record = pack_evidence.record(previous, action, reply or [], result["correct"])
        revision = len(pack_evidence.events(previous))
        if "revision" in data and data["revision"] != revision and record != previous:
            raise ValueError("这道题已有新的作答，请刷新后核对记录")
        if record != previous:
            saved[q["id"]] = record
            atomic_write_json(path, saved)
        if result["correct"] is False:
            import aidd_catalog
            if title in aidd_catalog.titles():
                import mistakes
                mistakes.auto_from_grade(str(course_dir(lib, title)),
                    aidd_catalog.lesson(title, uid or "diagnostic"), q["id"], "no")
        return dict(result, ok=True, history=pack_evidence.history_html(record),
                    revision=len(pack_evidence.events(record)))


def python_blocks(unit):
    return [b for b in unit["blocks"] if b["type"] == "code" and
            str(b.get("language", "")).lower() in {"python", "python3", "py"}]


def notebook(lib, title, uid):
    unit = unit_of(load(lib, title), uid)
    if not python_blocks(unit):
        raise ValueError("本单元没有可导出的 Python 代码")
    cells = []

    def add(kind, text):
        cell = {"cell_type": kind, "id": f"cell-{len(cells) + 1}", "metadata": {},
                "source": text.splitlines(keepends=True)}
        if kind == "code":
            cell.update(execution_count=None, outputs=[])
        cells.append(cell)

    add("markdown", f"# {unit['title']}\n\n{title}")
    code_blocks = python_blocks(unit)
    for b in unit["blocks"]:
        if b["type"] == "lab":
            add("markdown", "## " + b["title"] + "\n\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(b["steps"], 1))
                + "\n\n观察与验算：" + b["expected"])
        elif b in code_blocks:
            if b.get("explain"):
                add("markdown", b["explain"])
            add("code", b["code"])
            if b.get("expected_output") or b.get("debug_task"):
                add("markdown", "预期结果：" + str(b.get("expected_output", "")) + "\n\n动手改一改：" + str(b.get("debug_task", "")))
    nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3 (ipykernel)",
          "language": "python", "name": "python3"}}, "nbformat": 4, "nbformat_minor": 5}
    return dumps(nb).encode("utf-8")


def save_notebook(lib, title, uid):
    raw = notebook(lib, title, uid)
    directory = contained(Path(lib), "课程包", "实验", component(title))
    with LOCK:
        directory.mkdir(parents=True, exist_ok=True)
        path = contained(directory, component(uid) + ".ipynb")
        if path.exists():
            # 学生可能已经修改或运行过这本笔记，打开现有实验即可。
            return {"ok": True, "path": str(path), "existing": True}
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(raw)
            except BaseException:
                f.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    return {"ok": True, "path": str(path), "existing": False}
