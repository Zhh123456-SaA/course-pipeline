# -*- coding: utf-8 -*-
"""学习工作台：把「今天学什么」变成点一下，而不是回 DSH 说话。

2026-10-19「书架式学习库」改造（判据 ../../.ai-memory/frontend-bookshelf-req.md）：

  * **三层书架**：学科（库根目录）→ 课程（教材名 / 自动分科）→ 课件 → 课页。
    自动分科只发生在渲染时（`src/catalog.py`），不写账本、不移动目录。
  * **进度 = 学习痕迹**：账本里能证明「这一页动过手」的页数 / 课件总页数
    （提问 / 标记 / 笔记 / 批注 / 错题 / 卡片）。旁边永远写明「不是掌握度」。
  * **AI 对话按课件管理**：每份课件有自己的对话段清单与课件页；对话真源仍只有
    `study.json` 的 `ladder`（`study.threads_of` 的口径）。
  * **导入 vs 生成**：两个独立入口，不挤在同一个「开始学习」按钮里。

**数据全部来自账本**（唯一真相源），本模块不写任何账本、不联网，纯函数 → 可离线测试。
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse

import catalog
import conversations
import exercises
import extsources
import mistakes
import selfstudy_ui
import study
import topic as topic_mod
import ui

#: 课型的短标签（课程页第一层就用它，文件名退到第二层）。
MODE_TAG = {"survey": "📖 过课件", "ask-first": "❓ 先问后看",
            "teach-first": "✍️ 先教后考", "topic": "🧠 单元"}

#: 课型的**行为描述**（评估 §04：「课页列表使用"过课件/先问后看/先教后考"
#: 的行为描述」—— 只报文件名等于让人猜自己会经历什么）。
MODE_DESC = {
    "survey": "翻页看原件 · 拖框标记 · 框上追问",
    "ask-first": "先自己回忆，再展开答案",
    "teach-first": "先讲一遍，再做自测检验",
    "topic": "读依据 → 交设计 → 接受评审",
}

#: 账本里**可信的动手事件** → 人话。口径只写这一处。
EVENT_LABEL = {
    "ask": "问了 AI",
    "mark": "做了标记",
    "shot": "交了手写解答",
    "grade": "做了自评",
    "answer": "写了作答",
    "design": "交了设计",
    "note": "写了笔记",
    "annotate": "写了批注",
    "card": "出了卡片",
    "mistake": "记了错题",
}

#: 复习出口里 Anki 那段 —— **不假装**有网页内的间隔重复
ANKI_NOTE = "间隔重复交给 Anki（它干了十几年了，我们不重造）"


def _do_phrase(kind: str, page: int = 0, unit: str = "页") -> str:
    """「上次动手」的人话。**带得动位置就带上** —— 自评/作答/交设计没有页码，
    那时只说做了什么，不硬编一个页号（评估：误导比不精确更糟）。
    """
    what = EVENT_LABEL.get(kind or "", "动过手")
    return ("在第 %d %s%s" % (page, unit, what)) if page else what


def _load(path: str) -> dict:
    """读账本 JSON。**坏数据一律当"没有"** —— 工作台不能因为一门的账本烂掉就打不开。"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _as_dict(value: object) -> dict:
    """卡片里的 `source` 有时是 dict，有时是 JSON 字符串（老账本）。"""
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            got = json.loads(value)
        except ValueError:
            return {}
        return got if isinstance(got, dict) else {}
    return {}


def _int(value: object) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _lessons_of(course_dir: str) -> list[dict]:
    """这节课生成了哪些 HTML 课（按课型排序：过课件排最前）。

    ★ 必须**整份读**再找 data-mode：实测踩到 —— 只读前 4000 字符的话，
    那段还在 style/script 里打转，body data-mode=... 根本还没出现。
    """
    ld = os.path.join(course_dir, "lessons")
    if not os.path.isdir(ld):
        return []
    out: list[dict] = []
    for f in sorted(os.listdir(ld)):
        if not f.endswith(".html"):
            continue
        text = ""
        try:
            with open(os.path.join(ld, f), encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            pass
        m = re.search(r'data-mode="([^"]+)"', text)
        lid = re.search(r'data-lesson="([^"]*)"', text)
        lesson = lid.group(1) if lid else ""
        out.append({"file": f, "title": f[:-5], "mode": m.group(1) if m else "",
                    "lesson": lesson, "stem": study.stem_of(lesson)})
    out.sort(key=lambda x: (x["mode"] != "survey", x["title"]))
    return out


def _events_of(cdir: str) -> list[dict]:
    """一门课/专题账本里的**全部动手事件**，按时间升序。**只读**。"""
    study_data = _load(os.path.join(cdir, ".ledger", "study.json"))
    out: list[dict] = []
    lists = (("ladder", "ask"), ("asks", "ask"), ("marks", "mark"),
             ("shots", "shot"), ("grade_log", "grade"))
    stamps = (("last_answer_at", "answer"), ("last_form_at", "design"))
    for lesson, rec in (study_data.get("lessons") or {}).items():
        if not isinstance(rec, dict):
            continue
        for key, kind in lists:
            for x in rec.get(key) or []:
                if not isinstance(x, dict):
                    continue
                at = str(x.get("at") or x.get("t") or "")
                if not at:
                    continue
                out.append({"kind": kind, "at": at, "page": _int(x.get("p")),
                            "lesson": str(lesson), "tid": str(x.get('tid') or '')})
        for key, kind in stamps:
            at = str(rec.get(key) or "")
            if at:
                out.append({"kind": kind, "at": at, "page": 0,
                            "lesson": str(lesson)})
    notes = _load(os.path.join(cdir, '.ledger', 'learning_notes.json'))
    for pages in (notes.get('sources') or {}).values():
        if not isinstance(pages, dict):
            continue
        for page, row in pages.items():
            if isinstance(row, dict) and row.get('at') and row.get('lesson') and str(page).isdigit():
                out.append({'kind': 'note', 'at': row['at'], 'page': int(page),
                            'lesson': row['lesson']})
    out.sort(key=lambda x: (conversations.time_key(x["at"]), x["page"], x["kind"]))
    return out


# ---------------------------------------------------------------- 每课件的痕迹

def _empty_trace() -> dict:
    return {"pages": set(), "last_at": "", "last_kind": "", "notes": 0,
            "annotations": 0, "cards": 0, "mistakes": 0,
            "threads": [], "turns": 0}


def _bump(trace: dict, at: object, kind: str) -> None:
    at = str(at or "")
    if at and conversations.time_key(at) >= conversations.time_key(trace["last_at"]):
        trace["last_at"] = at
        trace["last_kind"] = kind


def _traces_of(cdir: str, src_recs: dict, study_data: dict,
               file_to_stem: dict) -> dict[str, dict]:
    """按课件汇总「学习痕迹」——页面只认账本里的字段，**不从文件时间猜**。"""
    traces = {stem: _empty_trace() for stem in src_recs}

    def trace_for(stem: str) -> dict | None:
        return traces.get(stem)

    # ① study.json：提问 / 标记 / 手写解答 / 作答 / 交设计
    for lesson, rec in (study_data.get("lessons") or {}).items():
        if not isinstance(rec, dict):
            continue
        stem = study.stem_of(str(lesson))
        trace = trace_for(stem)
        if trace is None:
            continue
        for key, kind in (("ladder", "ask"), ("asks", "ask"), ("marks", "mark"),
                          ("shots", "shot")):
            for x in rec.get(key) or []:
                if not isinstance(x, dict):
                    continue
                page = _int(x.get("p"))
                if page:
                    trace["pages"].add(page)
                _bump(trace, x.get("at") or x.get("t"), kind)
        for key, kind in (("last_answer_at", "answer"), ("last_form_at", "design")):
            _bump(trace, rec.get(key), kind)

    # ② 自主学习笔记：learning_notes.json（按 stem + 页存）
    notes = _load(os.path.join(cdir, ".ledger", "learning_notes.json"))
    for stem, pages in (notes.get("sources") or {}).items():
        trace = trace_for(str(stem))
        if trace is None or not isinstance(pages, dict):
            continue
        for page, row in pages.items():
            if not isinstance(row, dict):
                continue
            pg = _int(page)
            if pg:
                trace["pages"].add(pg)
            trace["notes"] += 1
            _bump(trace, row.get("at"), "note")

    # ③ 精读器批注：annotations.json（按 lecture_id / 页）
    ann = _load(os.path.join(cdir, ".ledger", "annotations.json"))
    for _sha, rec in (ann.get("by_sha1") or {}).items():
        if not isinstance(rec, dict):
            continue
        lec = str(rec.get("lecture_id") or "")
        stem = lec if lec in traces else study.stem_of(lec)
        trace = trace_for(stem)
        if trace is None:
            continue
        rows = [a for a in (rec.get("annotations") or []) if isinstance(a, dict)]
        pages = rec.get("pages")
        if isinstance(pages, list):
            for p in pages:
                pg = _int(p)
                if pg:
                    trace["pages"].add(pg)
        for a in rows:
            pg = _int(a.get("page") or a.get("no"))
            if pg:
                trace["pages"].add(pg)
            trace["annotations"] += 1
            _bump(trace, a.get("created_at"), "annotate")

    # ④ Anki 卡片：cards.json（source.file / source.lecture / page）
    cards = _load(os.path.join(cdir, ".ledger", "cards.json"))
    for _cid, card in (cards.get("by_id") or {}).items():
        if not isinstance(card, dict):
            continue
        src = _as_dict(card.get("source"))
        stem = file_to_stem.get(str(src.get("file") or ""), "")
        if not stem:
            lec = str(src.get("lecture") or "")
            stem = lec if lec in traces else study.stem_of(lec)
        trace = trace_for(stem)
        if trace is None:
            continue
        pg = _int(src.get("page"))
        if pg:
            trace["pages"].add(pg)
        trace["cards"] += 1

    # ⑤ 错题：mistakes.json（有 stem 就按 stem，没有就从 lesson 拆）
    for rec in mistakes.list_of(cdir):
        stem = str(rec.get("stem") or "")
        if stem not in traces:
            stem = study.stem_of(str(rec.get("lesson") or ""))
        trace = trace_for(stem)
        if trace is None:
            continue
        pg = _int(rec.get("page"))
        if pg:
            trace["pages"].add(pg)
        trace["mistakes"] += 1
        _bump(trace, rec.get("at"), "mistake")

    # ⑥ 对话段：threads_of 的口径（同一 tid 的来回拼回一段）
    for thread in study.threads_of(cdir):
        stem = study.stem_of(str(thread.get("lesson") or ""))
        trace = trace_for(stem)
        if trace is None:
            continue
        pg = _int(thread.get("page"))
        if pg:
            trace["pages"].add(pg)
        trace["threads"].append(thread)
        trace["turns"] += _int(thread.get("n"))
        _bump(trace, thread.get("at_end") or thread.get("at"), "ask")
    for trace in traces.values():
        trace["threads"].sort(key=lambda t: conversations.time_key(t.get("at_end") or t.get("at")),
                              reverse=True)
    return traces


# ---------------------------------------------------------------- 一门课（学科）的统计

def course_stats(library_root: str, course: str) -> dict:
    """一门课（或专题）的账本统计。**只读**。

    返回里同时保留两套字段：
      * 老字段（`books` / `ungrouped_sources` / `loose_lessons`）—— 既有页面与测试在用；
      * 新字段（`courseware` / `groups` / `progress`）—— 书架式三层页面在用。
    """
    cdir = os.path.join(library_root, course)
    problem = _ledger_problem(cdir)
    if problem:
        raise ValueError(problem)
    led = os.path.join(cdir, ".ledger")
    src = _load(os.path.join(led, "source.json"))
    kcs = _load(os.path.join(led, "kcs.json"))
    cards = _load(os.path.join(led, "cards.json"))
    study_data = _load(os.path.join(led, "study.json"))
    exercise_sets = exercises.summary(library_root, course)

    n_pages = sum(_int(v.get("page_count")) for v in (src.get("sources") or {}).values())
    n_kcs = sum(len(c.get("kcs") or []) for c in (kcs.get("chapters") or []))
    # 「对话 N 段 / M 轮」仍然只数 ladder —— 它就是"和 AI 的来回"。
    threads = turns = 0
    for v in (study_data.get("lessons") or {}).values():
        if not isinstance(v, dict):
            continue
        rows = [x for x in (v.get("ladder") or []) if isinstance(x, dict)]
        turns += len(rows)
        tids: dict = {}
        for x in rows:
            tids.setdefault((x.get("tid") or "").strip()
                            or "@p%d" % _int(x.get("p")), []).append(x)
        threads += len(tids)
    ev = _events_of(cdir)
    last = ev[-1] if ev else {}
    kind = "topic" if (n_kcs and not n_pages) else "course"
    units = topic_mod.units_of(library_root, course) if kind == "topic" else []
    prog = topic_mod.progress(library_root, course) if kind == "topic" else {}

    # ---- 课件行：账本字段 + 每课件痕迹 --------------------------------------
    src_recs = src.get("sources") or {}
    lessons = _lessons_of(cdir)
    by_stem: dict[str, list[dict]] = {}
    loose: list[dict] = []
    for one in lessons:
        if one["stem"] and one["stem"] in src_recs:
            by_stem.setdefault(one["stem"], []).append(one)
        else:
            loose.append(one)
    file_to_stem = {str(rec.get("file") or ""): stem for stem, rec in src_recs.items()
                    if rec.get("file")}
    traces = _traces_of(cdir, src_recs, study_data, file_to_stem)
    kcs_by_stem = {str(c.get("id")): c for c in (kcs.get("chapters") or [])
                   if isinstance(c, dict)}
    config = catalog.load_config(library_root)

    rows: list[dict] = []
    for stem in sorted(src_recs):
        rec = src_recs[stem]
        trace = traces.get(stem) or _empty_trace()
        chapter = kcs_by_stem.get(stem) or {}
        threads_list = trace["threads"]
        last_chat = threads_list[0] if threads_list else {}
        touched = len(trace["pages"])
        pages = _int(rec.get("page_count"))
        group = str(rec.get("group") or "")
        course_name = catalog.course_of(course, stem, group, config)
        row = {
            "stem": stem, "file": str(rec.get("file") or ""), "pages": pages,
            "group": group, "course": course_name,
            # 老字段
            "lessons": by_stem.get(stem) or [],
            # 新字段
            "kcs": len(chapter.get("kcs") or []),
            "threads": len(threads_list),
            "turns": _int(trace["turns"]),
            "trace_pages": touched,
            "progress_pct": int(round(touched * 100.0 / pages)) if pages else 0,
            "notes": _int(trace["notes"]),
            "annotations": _int(trace["annotations"]),
            "cards": _int(trace["cards"]),
            "mistakes": _int(trace["mistakes"]),
            "last_at": str(trace["last_at"] or ""),
            "last_kind": str(trace["last_kind"] or ""),
            "last_chat": {
                "title": str(last_chat.get("title") or ""),
                "at": str(last_chat.get("at_end") or last_chat.get("at") or ""),
                "page": _int(last_chat.get("page")),
                "n": _int(last_chat.get("n")),
                "lesson": str(last_chat.get("lesson") or ""),
                "tid": str(last_chat.get("tid") or ""),
            } if last_chat else {},
            "chat_list": threads_list,
            "reader_url": study_reader_url(course, stem),
            "exercises": exercise_sets.get(stem, {}),
            "url": courseware_url(course, course_name, stem),
        }
        row["continue_url"] = row["url"]
        if last_chat:
            row["continue_url"] = conversations.reader_link(
                course, stem, row["last_chat"]["lesson"],
                row["last_chat"]["tid"], row["last_chat"]["page"])
        rows.append(row)

    # ---- 老的四层：课程 → 教材(group) → 课件 → 课页（保留兼容）--------------
    books: list[dict] = []
    by_book: dict[str, dict] = {}
    ungrouped: list[dict] = []
    for row in rows:
        if not row["group"]:
            ungrouped.append(row)
            continue
        if row["group"] not in by_book:
            by_book[row["group"]] = {"name": row["group"], "sources": []}
            books.append(by_book[row["group"]])
        by_book[row["group"]]["sources"].append(row)

    # ---- 新：自动分出的课程（教材名 / 关键词规则 / 兜底）--------------------
    groups = catalog.group_sources(course, rows, config)
    for group in groups:
        sources = group["sources"]
        touched = sum(_int(s.get("trace_pages")) for s in sources)
        pages = sum(_int(s.get("pages")) for s in sources)
        latest = max(sources, key=lambda s: conversations.time_key(s.get("last_at") or ""),
                     default={})
        group.update({
            "pages": pages, "trace_pages": touched,
            "progress_pct": int(round(touched * 100.0 / pages)) if pages else 0,
            "kcs": sum(_int(s.get("kcs")) for s in sources),
            "lessons": sum(len(s.get("lessons") or []) for s in sources),
            "threads": sum(_int(s.get("threads")) for s in sources),
            "turns": sum(_int(s.get("turns")) for s in sources),
            "cards": sum(_int(s.get("cards")) for s in sources),
            "notes": sum(_int(s.get("notes")) for s in sources),
            "annotations": sum(_int(s.get("annotations")) for s in sources),
            "mistakes": sum(_int(s.get("mistakes")) for s in sources),
            "last_at": str(latest.get("last_at") or ""),
            "last_kind": str(latest.get("last_kind") or ""),
            "last_source": str(latest.get("stem") or ""),
            "url": course_group_url(course, group["name"]),
        })

    recent_threads: list[dict] = []
    for row in rows:
        for thread in row["chat_list"]:
            item = dict(thread)
            item.update(stem=row["stem"], course=course, course_name=row["course"],
                        url=conversations.reader_link(
                            course, row["stem"], thread.get("lesson") or "",
                            thread.get("tid") or "", _int(thread.get("page"))))
            recent_threads.append(item)
    recent_threads.sort(
        key=lambda t: conversations.time_key(t.get("at_end") or t.get("at")),
        reverse=True)

    # 课件之间页码会重复（每份都从第 1 页开始），所以只能逐课件相加，不能跨课件去重。
    total_touched = sum(_int(s.get("trace_pages")) for s in rows)
    total_pages = sum(_int(s.get("pages")) for s in rows)

    meta = {
        "generated": bool(kcs.get("generated")),
        "title": str(kcs.get("title") or ""),
        "subject": str(kcs.get("subject") or ""),
        "summary": str(kcs.get("summary") or ""),
    }

    return {
        "name": course,
        "dir": cdir,
        "kind": kind,
        "lessons": lessons,
        # 老字段
        "books": books,
        "ungrouped_sources": ungrouped,
        "loose_lessons": loose,
        "ext": extsources.status(library_root, course),
        # 新字段
        "courseware": rows,
        "groups": groups,
        "meta": meta,
        "units": units,
        "units_done": sum(1 for u in units if (prog.get(u["id"]) or {}).get("done")),
        "pages": n_pages,
        "trace_pages": total_touched,
        "progress_pct": int(round(total_touched * 100.0 / total_pages)) if total_pages else 0,
        "kcs": n_kcs,
        "threads": threads,
        "turns": turns,
        "cards": len((cards.get("by_id") or {})),
        "mistakes": mistakes.counts(cdir),
        "recent_threads": recent_threads,
        # ★ 上次动手：五类事件里最新的那一条（口径见 _events_of）
        "last_at": str(last.get("at") or ""),
        "last_page": _int(last.get("page")),
        "last_kind": str(last.get("kind") or ""),
        "last_lesson": str(last.get("lesson") or ""),
        "last_tid": str(last.get('tid') or ''),
    }


def _ledger_problem(course_dir: str) -> str:
    """只读校验页面统计所需的根结构，损坏不能伪装成零进度。写路径仍严格读取。"""
    fields = {'source.json': ('sources', dict), 'kcs.json': ('chapters', list),
              'study.json': ('lessons', dict), 'cards.json': ('by_id', dict),
              'mistakes.json': ('by_id', dict), 'learning_notes.json': ('sources', dict)}
    for name, (key, kind) in fields.items():
        path = os.path.join(course_dir, '.ledger', name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                value = json.load(f)
            if not isinstance(value, dict) or (key in value and not isinstance(value[key], kind)):
                return f'{path}：结构异常，未修改原文件'
        except (OSError, ValueError) as exc:
            return f'{path}：{type(exc).__name__}: {exc}'
    return ''


def _issues_html(data: dict) -> str:
    issues = data.get('issues') or []
    if not issues:
        return ''
    items = ''.join('<li><b>%s</b>：%s</li>' % (ui.esc(x['course']), ui.esc(x['reason']))
                    for x in issues)
    return ('<section class="card" role="alert" style="border-color:var(--warn)">'
            '<h2>部分课程暂时无法读取</h2><p>正常课程仍可使用。以下课程未计入统计，'
            '原文件保留未改动；修复后刷新即可重新读取。</p>'
            '<details><summary>查看课程与错误位置</summary><ul>' + items + '</ul></details></section>')


def scan(library_root: str) -> dict:
    """扫库：所有课程 + 专题 + 书架。跳过没有账本、也没有课页的目录。"""
    courses: list[dict] = []
    topics: list[dict] = []
    issues: list[dict] = []
    if os.path.isdir(library_root):
        for name in sorted(os.listdir(library_root)):
            if name.startswith(".") or name.startswith("_"):
                continue
            d = os.path.join(library_root, name)
            if not os.path.isdir(d):
                continue
            has_ledger = os.path.isdir(os.path.join(d, ".ledger"))
            try:
                st = course_stats(library_root, name)
            except Exception as exc:  # 页面隔离；不修复或写回损坏的课程。
                issues.append({'course': name, 'reason': f'{type(exc).__name__}: {exc}'})
                continue
            if not (has_ledger or st["lessons"]):
                continue
            (topics if st["kind"] == "topic" else courses).append(st)
    data = {"courses": courses, "topics": topics, "issues": issues,
            "cards": sum(c["cards"] for c in courses + topics)}
    data["shelves"] = _build_shelves(data, library_root)
    data["totals"] = _totals_of(data, data["shelves"])
    return data


def _totals_of(data: dict, shelves: list[dict]) -> dict:
    cw = [s for c in data["courses"] for s in c.get("courseware") or []]
    return {
        "subjects": len(shelves),
        "courses": sum(len(s.get("courses") or []) for s in shelves),
        "courseware": len(cw),
        "pages": sum(_int(s.get("pages")) for s in cw),
        "trace_pages": sum(_int(s.get("trace_pages")) for s in cw),
        "threads": sum(_int(s.get("threads")) for s in cw),
        "turns": sum(_int(s.get("turns")) for s in cw),
        "cards": int(data.get("cards") or 0),
    }


def _build_shelves(data: dict, library_root: str = "") -> list[dict]:
    """把「课程（学科目录）」与「专题/生成课程」收成书架。

    学科名默认 = 库根目录名；生成课程可以在 `kcs.json` 的 `subject` 里声明
    要挂到哪个学科下（显示层合并，数据仍在自己目录里）。
    """
    try:
        config = catalog.load_config(library_root) if library_root else {}
    except Exception:  # noqa: BLE001 - 配置坏了也不能让首页打不开
        config = {}
    buckets: dict[str, dict] = {}

    def bucket(subject: str) -> dict:
        one = buckets.get(subject)
        if one is None:
            one = {"subject": subject,
                   "title": catalog.subject_title(subject, config),
                   "order": catalog.subject_order(subject, config),
                   "courses": [], "topics": [], "pages": 0,
                   "trace_pages": 0, "threads": 0, "courseware": 0}
            buckets[subject] = one
        return one

    for stat in data.get("courses") or []:
        one = bucket(stat["name"])
        for group in stat.get("groups") or []:
            one["courses"].append({"kind": "course", "subject": stat["name"],
                                   "name": group["name"], "group": group,
                                   "stat": stat})
            one["pages"] += _int(group.get("pages"))
            one["trace_pages"] += _int(group.get("trace_pages"))
            one["threads"] += _int(group.get("threads"))
            one["courseware"] += len(group.get("sources") or [])
        # 没有 source 的课程（有课页但还没账本）也放一本书，别让它消失。
        if not (stat.get("groups") or []):
            one["courses"].append({"kind": "course", "subject": stat["name"],
                                   "name": stat["name"], "group": {},
                                   "stat": stat})

    for stat in data.get("topics") or []:
        meta = stat.get("meta") or {}
        subject = str(meta.get("subject") or "").strip()
        if not subject:
            subject = "AI 生成课程" if meta.get("generated") else "专题"
        one = bucket(subject)
        one["topics"].append({"kind": "topic", "subject": subject,
                              "name": str(meta.get("title") or "") if meta.get("generated")
                              else stat["name"],
                              "stat": stat})
        one["threads"] += _int(stat.get("threads"))

    out = list(buckets.values())
    for one in out:
        one["is_topic"] = not one.get("courses")
    out.sort(key=lambda s: (bool(s.get("is_topic")), s["order"], s["title"]))
    return out


# ---------------------------------------------------------------- URL / 小工具

def _q(s: object) -> str:
    return urllib.parse.quote(str(s if s is not None else ""))


def subject_url(subject: str) -> str:
    return "/_c/" + _q(subject)


def course_group_url(subject: str, group: str) -> str:
    return "/_c/%s/%s" % (_q(subject), _q(group))


def courseware_url(subject: str, group: str, stem: str) -> str:
    return "/_c/%s/%s/%s" % (_q(subject), _q(group), _q(stem))


def study_reader_url(course: str, stem: str) -> str:
    return "/_study/%s/%s" % (_q(course), _q(stem))


def _short(text: object, n: int = 18) -> str:
    value = re.sub(r"\s+", " ", str(text if text is not None else "")).strip()
    return value if len(value) <= n else value[:n] + "…"


def _when(value: object) -> str:
    """账本时间是 `YYYY-MM-DD HH:MM` 或 ISO；只取到分钟给人看。"""
    text = conversations.time_key(str(value or ""))
    return text[:16] if len(text) >= 16 else text


def _progress_or_start(touched: int, total: int, *, label: str = "学习痕迹") -> str:
    if total <= 0:
        return '<span class="hint">还没有课件页数</span>'
    if int(touched or 0) <= 0:
        return '<span class="hint">还没开始 · 共 %d 页</span>' % total
    return ui.progress_html(touched, total, label=label)


def _cover(key: object) -> str:
    return ui.cover_style(key)


# ---------------------------------------------------------------- 书架 / 书卡

def _book_html(item: dict) -> str:
    kind = item.get("kind")
    if kind == "topic":
        stat = item["stat"]
        meta = stat.get("meta") or {}
        generated = bool(meta.get("generated"))
        title = item["name"]
        units = len(stat.get("units") or [])
        done = _int(stat.get("units_done"))
        label = "AI 生成课程" if generated else "专题"
        bits = ["%d 单元" % units]
        if units:
            bits.append("已交设计 %d/%d" % (done, units))
        if stat.get("threads"):
            bits.append("对话 %d 段" % stat["threads"])
        prog = (_progress_or_start(done, units, label="已交设计")
                if units else '<span class="hint">还没有单元</span>')
        foot = []
        if stat.get("turns"):
            foot.append("💬 %d 轮 AI 对话" % stat["turns"])
        if stat.get("last_at"):
            foot.append("上次 %s" % _when(stat["last_at"]))
        if not foot:
            foot.append("还没有学习记录")
        return ('<a class="book" href="/_t/%s" %s>'
                '<span class="bk"><span class="book-kicker">%s</span>'
                '<span class="book-title">%s</span>'
                '<span class="book-meta">%s</span>'
                '%s<span class="book-foot">%s<span class="spacer"></span>'
                '<span class="book-badge">%s</span></span></span></a>'
                % (_q(stat["name"]), _cover(title), ui.esc(label), ui.esc(title),
                   ui.esc(" · ".join(bits)), prog, ui.esc(" · ".join(foot)), ui.esc(label)))

    group = item.get("group") or {}
    stat = item.get("stat") or {}
    name = item["name"]
    pages = _int(group.get("pages"))
    touched = _int(group.get("trace_pages"))
    cw = len(group.get("sources") or [])
    if not cw and stat.get("pages"):
        pages, touched = _int(stat.get("pages")), _int(stat.get("trace_pages"))
        cw = len(stat.get("courseware") or [])
    bits = []
    if cw:
        bits.append("%d 份课件" % cw)
    if pages:
        bits.append("%d 页" % pages)
    if group.get("kcs"):
        bits.append("%d 个知识点" % _int(group["kcs"]))
    if group.get("lessons"):
        bits.append("%d 节课页" % _int(group["lessons"]))
    prog = _progress_or_start(touched, pages)
    foot = []
    if not (stat.get("lessons") or []) and pages:
        foot.append("可直接过课件 · 框选问 AI")
    if group.get("threads"):
        foot.append("💬 %d 段对话" % _int(group["threads"]))
    if group.get("mistakes"):
        foot.append("❌ %d 条错题" % _int(group["mistakes"]))
    if group.get("last_at"):
        foot.append("上次 %s" % _when(group["last_at"]))
    if not foot:
        foot.append("还没开始" if cw else "还没导入课件")
    badge = "课程" if cw else "待准备"
    href = (course_group_url(item["subject"], name) if cw
            else subject_url(item["subject"]))
    return ('<a class="book" href="%s" %s>'
            '<span class="bk"><span class="book-kicker">课程</span>'
            '<span class="book-title">%s</span>'
            '<span class="book-meta">%s</span>'
            '%s<span class="book-foot">%s<span class="spacer"></span>'
            '<span class="book-badge">%s</span></span></span></a>'
            % (href, _cover(item["subject"] + "/" + name),
               ui.esc(name), ui.esc(" · ".join(bits) or "还没有课件"), prog,
               ui.esc(" · ".join(foot)), badge))


def _shelf_html(shelf: dict, *, limit: int = 0) -> str:
    items = list(shelf.get("courses") or []) + list(shelf.get("topics") or [])
    if limit:
        items = items[:limit]
    books = "".join(_book_html(item) for item in items)
    if not books:
        return ""
    n_courses = len(shelf.get("courses") or [])
    n_topics = len(shelf.get("topics") or [])
    bits = []
    if n_courses:
        bits.append("%d 门课程" % n_courses)
    if n_topics:
        bits.append("%d 个专题" % n_topics)
    if shelf.get("courseware"):
        bits.append("%d 份课件" % shelf["courseware"])
    if shelf.get("pages"):
        bits.append("%d 页" % shelf["pages"])
    if shelf.get("threads"):
        bits.append("%d 段对话" % shelf["threads"])
    more = ""
    if shelf.get("courses") and shelf["subject"] not in ("专题", "AI 生成课程"):
        more = '<a class="more" href="%s">学科详情 →</a>' % subject_url(shelf["subject"])
    elif shelf.get("topics"):
        more = '<a class="more" href="/_t">专题列表 →</a>'
    return ('<section class="shelf"><div class="shelf-head"><h3>%s</h3>'
            '<span class="meta">%s</span>%s</div>'
            '<div class="shelf-row">%s</div><div class="shelf-board" aria-hidden="true"></div>'
            '</section>'
            % (ui.esc(shelf.get("title") or shelf["subject"]),
               ui.esc(" · ".join(bits)), more, books))


def _shelves_html(d: dict, *, limit: int = 0) -> str:
    shelves = d.get("shelves") or _build_shelves(d)
    return "".join(_shelf_html(s, limit=limit) for s in shelves)


def _entries_html() -> str:
    """两个入口必须一眼分得开：导入课件答疑 / AI 生成新课程。"""
    return (
        '<div class="entries">'
        '<a class="entry import" href="/_import">'
        '<span class="eic"><svg><use href="#i-import"/></svg></span>'
        '<span><b>导入课件 · 边看边问</b>'
        '<small>有现成讲义（PDF / PPTX / Word）→ 上传后翻页、框选、问 AI、写笔记。'
        '只在本机提取文字和页图，不调用 AI。</small></span>'
        '<span class="go">→</span></a>'
        '<a class="entry generate" href="/_generate">'
        '<span class="eic"><svg><use href="#i-spark"/></svg></span>'
        '<span><b>AI 生成新课程</b>'
        '<small>没有讲义？给学科 / 课程名 / 目标，让聪明的模型生成单元骨架。'
        '需要先配置模型接口；没配置会写清缺什么。</small></span>'
        '<span class="go">→</span></a></div>')


def _stats_strip(d: dict) -> str:
    t = d.get("totals") or {}
    cards = [("学科", t.get("subjects")), ("课程", t.get("courses")),
             ("课件", t.get("courseware")), ("页", t.get("pages")),
             ("对话段", t.get("threads"))]
    return '<div class="stats">%s</div>' % "".join(
        '<div class="stat"><b class="num">%s</b><span>%s</span></div>'
        % (ui.esc(v if v is not None else 0), ui.esc(k)) for k, v in cards)


# ---------------------------------------------------------------- 兼容：老卡片

def _card_url(c: dict) -> str:
    if c.get("kind") == "topic" and c.get("units"):
        return "/_t/" + _q(c["name"])
    if c.get("lessons") or c.get("pages"):
        return "/_c/" + _q(c["name"])
    return ""


def _course_do(c: dict) -> tuple[str, bool]:
    """课程卡第一层：「我现在能做什么」+ 是不是待处理（暖色）。"""
    if c.get("kind") == "topic":
        n_u = len(c.get("units") or [])
        if not n_u:
            return "还没有单元骨架", True
        if c.get("last_at"):
            return ("可以继续 · 上次%s"
                    % _do_phrase(c["last_kind"], c["last_page"], "周")), False
        return ("%d 个单元 · 已交设计 %d/%d"
                % (n_u, int(c.get("units_done") or 0), n_u)), False
    if not c["lessons"]:
        if c.get("pages"):
            return "可直接过课件 · 框选问 AI · 写笔记", False
        return "还没生成课页 —— 见下面的准备说明", True
    if c.get("last_at"):
        return ("可以继续 · 上次%s"
                % _do_phrase(c["last_kind"], c["last_page"])), False
    return "%d 节课页可选 · 还没开始" % len(c["lessons"]), False


def _course_stat(c: dict) -> str:
    """课程卡第二层：统计（次级信息）。"""
    bits = []
    if c.get("kind") == "topic":
        n_u = len(c.get("units") or [])
        bits.append("%d 单元" % n_u)
        if n_u:
            bits.append("已交设计 %d/%d" % (int(c.get("units_done") or 0), n_u))
    else:
        if c["pages"]:
            bits.append("%d 页" % c["pages"])
        if c.get("courseware") or c.get("books") or c.get("ungrouped_sources"):
            bits.append("%d 份课件" % (len(c.get("courseware") or [])
                                       or len(c.get("ungrouped_sources") or [])
                                       + sum(len(b["sources"]) for b in (c.get("books") or []))))
        if c["kcs"]:
            bits.append("%d 知识点" % c["kcs"])
        if c["lessons"]:
            bits.append("%d 节课页" % len(c["lessons"]))
    bits.append("对话 %d 段" % c["threads"] if c["threads"] else "还没开始")
    if c["cards"]:
        bits.append("卡 %d 张" % c["cards"])
    if c.get("last_at"):
        bits.append("上次 " + c["last_at"])
    return " · ".join(bits)


def _mistake_line(c: dict) -> str:
    mk = c.get("mistakes") or {}
    if not mk.get("n"):
        return ""
    extra = []
    if mk.get("pending"):
        extra.append("%d 待补" % mk["pending"])
    if mk.get("due"):
        extra.append("%d 到期" % mk["due"])
    return ('<div class="do wait">❌ 错题 %d 条%s —— 待处理</div>'
            % (mk["n"], "（%s）" % " / ".join(extra) if extra else ""))


def card_html(c: dict) -> str:
    """一张课程/专题卡（老口径，专题页与回退页还在用）。"""
    do, wait = _course_do(c)
    generated = bool((c.get("meta") or {}).get("generated"))
    tip = "AI 生成" if generated else ("专题" if c.get("kind") == "topic" else "课程")
    inner = ('<div class="ctop"><span class="icon">%s</span>'
             '<span class="pill">%s</span></div>'
             % (ui.esc(c["name"][:1]), tip)
             + '<div class="cname">%s</div>' % ui.esc(c["name"])
             + '<div class="do%s">%s</div>' % (" wait" if wait else "", ui.esc(do))
             + _mistake_line(c)
             + '<div class="stat">%s</div>' % ui.esc(_course_stat(c)))
    url = _card_url(c)
    if url:
        return '<a class="ccard" href="%s">%s</a>' % (url, inner)
    return '<div class="ccard">%s</div>' % inner


# ---------------------------------------------------------------- 准备说明

def _needs_prepare(rows: list[dict]) -> bool:
    return any(not c["lessons"] and c.get("kind") != "topic" for c in rows)


def prepare_html(course: str = "") -> str:
    """「怎么把课弄进来」——**真的下一步**，不是「拖进来就会出现」。"""
    name = course or "课程名"
    return (
        '<div class="empty">%s<p>选择文件即可开始翻页、框选与记笔记。</p>'
        '<details><summary>高级：已有命令行流程</summary>'
        '① 把讲义（PDF / PPTX）放进 <code>%s&#92;source&#92;</code>；<br>'
        '② <code>python run.py --course %s all</code> —— 摄取 + 抽图 + 生成课页；<br>'
        '③ 回到这个页面刷新。<br>'
        '<span class="hint">只重新生成课页：'
        '<code>python run.py --course %s lesson</code>；'
        '先体检看缺什么：<code>... check</code>。</span>'
        '</details></div>' % (selfstudy_ui.import_link(course), ui.esc(name),
                              ui.esc(name), ui.esc(name)))


# ---------------------------------------------------------------- 继续上次 / 待办

def _group_of_stem(c: dict, stem: str) -> str:
    for group in c.get("groups") or []:
        if any(s.get("stem") == stem for s in group.get("sources") or []):
            return str(group.get("name") or "")
    # 老数据兜底：按教材 group
    for book in c.get("books") or []:
        if any(s.get("stem") == stem for s in book.get("sources") or []):
            return str(book.get("name") or "")
    return ""


def _resume_of(c: dict) -> dict:
    """把「上次动手的那门课」变成一张可点的卡（落点认不出就退回首页）。"""
    page = int(c.get("last_page") or 0)
    kind = c.get("kind")
    r = {"course": c["name"], "page": page, "at": c["last_at"],
         "turns": c["turns"], "kind": kind,
         "what": _do_phrase(c.get("last_kind") or "", page,
                            "周" if kind == "topic" else "页"),
         "event": c.get("last_kind") or "",
         "unit": "", "unit_label": "", "lesson_title": "", "url": "",
         "anchor": False, "home": ""}
    if kind == "topic":
        r["home"] = "/_t/" + _q(c["name"])
        uid = "W%d" % page if page else ""
        lbl = next((u["label"] for u in c["units"] if u["id"] == uid), "")
        if uid and lbl:
            r.update(unit=uid, unit_label=lbl, anchor=True,
                     url="/_t/%s/%s" % (_q(c["name"]), _q(uid)))
        else:
            r["url"] = r["home"]
        return r
    stem = study.stem_of(c.get('last_lesson') or '')
    group_name = _group_of_stem(c, stem) if stem else ""
    r["group"] = group_name
    r["home"] = (course_group_url(c["name"], group_name) if group_name
                 else subject_url(c["name"]))
    sources = c.get("courseware") or [s for b in c.get('books', []) for s in b['sources']] \
        + c.get('ungrouped_sources', [])
    if (page and stem and any(s['stem'] == stem for s in sources)
            and os.path.isfile(os.path.join(c.get('dir', ''), '.ledger', 'pages', stem + '.json'))):
        r.update(anchor=True, lesson_title=stem,
                 url=conversations.reader_link(c['name'], stem, c.get('last_lesson') or '',
                    c.get('last_tid') if c.get('last_kind') == 'ask' else '', page))
        return r
    one = next((x for x in c["lessons"]
                if x["lesson"] and x["lesson"] == c.get("last_lesson")), None)
    if one is None:
        one = next((x for x in c["lessons"] if x["mode"] == "survey" and x.get('stem') == stem), None)
    if not one:
        r["url"] = r["home"]
        return r
    r["lesson_title"] = one["title"]
    if page:
        r.update(anchor=True, url="/c/%s/lessons/%s#p%d"
                 % (_q(c["name"]), _q(one["file"]), page))
    else:
        r["url"] = "/c/%s/lessons/%s" % (_q(c["name"]), _q(one["file"]))
    return r


def home_data(library_root: str) -> dict:
    """工作台第一屏要的全部数据（**从账本现算**，不缓存）。"""
    data = scan(library_root)
    data["mistakes"] = mistakes.counts(library_root)
    best = None
    for c in data["courses"] + data["topics"]:
        if c["last_at"] and (best is None or conversations.time_key(c["last_at"])
                             > conversations.time_key(best["last_at"])):
            best = c
    data["resume"] = _resume_of(best) if best else None
    return data


def _lesson_row(course: str, one: dict) -> str:
    mode = one["mode"] or ""
    tag = MODE_TAG.get(mode, mode or "课页")
    desc = MODE_DESC.get(mode, "打开这一节")
    title = one["title"]
    small = desc if title in tag else "%s · %s" % (ui.esc(title), desc)
    return ('<a class="rowlink" href="/c/%s/lessons/%s">'
            '<span class="icon">%s</span>'
            '<span class="body"><b>%s</b><small>%s</small></span>'
            '<span class="end">打开 →</span></a>'
            % (_q(course), _q(one["file"]), ui.esc(tag.split(" ")[0]),
               ui.esc(tag), small))


def _head(title: str, lead: str) -> str:
    return ('<h1>%s</h1><p class="lead">%s</p>'
            % (ui.esc(title), ui.esc(lead)))


# ---------------------------------------------------------------- 首页

def _hero_resume(d: dict) -> str:
    r = d.get("resume")
    if not r:
        return ('<section class="hero bookmark"><span class="kicker">继续上次</span>'
                '<h2>还没有学习记录</h2>'
                '<p class="lead">下面挑一本书开始；学过一次之后，'
                '这里会记住你停在哪一页、哪一段对话。</p>'
                '<div class="actions"><a class="btn" href="/_c">去书架挑一门 →</a>'
                '<a class="link" href="/_threads">看旧对话</a></div></section>')
    if r["kind"] == "topic":
        where = ("%s %s" % (r["unit"], r["unit_label"])).strip() or "专题首页"
        title = "%s · %s" % (ui.esc(r["course"]), ui.esc(where))
    else:
        bits = [r.get("group") or r["course"]]
        if r.get("lesson_title") and r["lesson_title"] not in bits:
            bits.append(r["lesson_title"])
        if r["page"]:
            bits.append("第 %d 页" % r["page"])
        title = " · ".join(ui.esc(x) for x in bits)
    note = "上次%s：%s" % (r["what"], ui.esc(r["at"]))
    if r.get("lesson_title"):
        note += " · %s" % ui.esc(r["lesson_title"])
    if not r.get("anchor") and r["kind"] != "topic":
        note += " · 这条记录没有页码，只能回到课页"
    return ('<section class="hero bookmark"><span class="kicker">继续上次</span>'
            '<h2>%s</h2><p class="lead">%s</p>'
            '<div class="actions"><a class="btn" href="%s">继续学习 →</a>'
            '<a class="link" href="/_c">看看其他书</a></div></section>'
            % (title, note, ui.esc(r["url"])))


def _hero_todo(d: dict) -> str:
    """首屏第二格：「需要你处理的事」。没有就说没有 —— 不编一个 0 条的任务。"""
    mk = d.get("mistakes") or {}
    if mk.get("n"):
        bits = []
        if mk.get("wait_confirm"):
            bits.append("%d 待确认" % mk["wait_confirm"])
        if mk.get("pending"):
            bits.append("%d 待补" % mk["pending"])
        if mk.get("due"):
            bits.append("%d 到期" % mk["due"])
        return ('<section class="hero todo"><span class="kicker">需要你处理</span>'
                '<h2>❌ 错题 %d 条</h2><p class="lead">%s</p>'
                '<div class="actions"><a class="btn gold" href="/_m">去处理 →</a>'
                '<a class="link" href="/_m?f=due">只看到期的</a></div></section>'
                % (mk["n"], ui.esc(" · ".join(bits)) if bits else "在错题本里过一遍"))
    return ('<section class="hero"><span class="kicker">需要你处理</span>'
            '<h2>没有待处理的错题</h2>'
            '<p class="lead">自测时点「❌ 不会」或「🤔 不确定」的题'
            '会自动进错题本。</p>'
            '<div class="actions"><a class="btn ghost" href="/_m">打开错题本 →</a>'
            '</div></section>')


def _review_panel(d: dict, *, anki: bool | None) -> str:
    mk = d.get("mistakes") or {}
    left = ('<div class="card"><span class="kicker">错题</span><h3>%s</h3>'
            '<p class="lead">待确认 / 待补 / 到期 / 已做对 —— 四个筛选用的是'
            '同一套服务端口径，页面上写的就是账本里算的。</p>'
            '<div class="actions" style="margin-top:12px">'
            '<a class="btn ghost" href="/_m">打开错题本 →</a></div></div>'
            % ("%d 条在错题本里" % mk["n"] if mk.get("n") else "错题本是空的"))
    cards = int(d.get("cards") or 0)
    if cards:
        if anki is True:
            st = ('<p class="lead">Anki 已打开（AnkiConnect 在 127.0.0.1:8765）。'
                  '推进去：<code>python run.py --course &lt;课&gt; cards --sync</code>'
                  '</p>')
        elif anki is False:
            st = ('<p class="lead">Anki 现在没开 —— 卡片仍然导出了，'
                  '也可以手工导入 TSV。</p>')
        else:
            st = ""
        body = ('<h3>%d 张卡片</h3><p class="lead">%s。</p>%s'
                '<p class="hint">工作台不内置间隔重复（已定：不做 SRS）。</p>'
                % (cards, ANKI_NOTE, st))
    else:
        body = ('<h3>还没有卡片</h3><p class="lead">学过一轮、AI 给过完整讲解'
                '之后会自动出卡。</p>')
    return ('<h2>🔁 复习出口</h2><div class="grid2">%s'
            '<div class="card"><span class="kicker">Anki 卡片</span>%s</div></div>'
            % ("".join(left), body))


def render_home(d: dict, *, anki: bool | None = None,
                engine_ok: bool | None = None, engine_why: str = "") -> str:
    """第一屏：书签 / 书架 / 两个新入口 / 复习出口。"""
    shelves = d.get("shelves")
    if not shelves:
        shelves = _build_shelves(d)
        d = dict(d, shelves=shelves, totals=_totals_of(d, shelves))
    out = ['<div class="pagehead"><span class="kicker">学习工作台</span>',
           _head("我的书架", "上次停在哪一页、接下来点哪本书 —— 都在这一页。"),
           _issues_html(d),
           '<div class="actions" style="margin-top:12px">'
           '<a class="btn ghost" href="/_c">查看全部课程</a>'
           '<a class="btn ghost" href="/_threads">对话记录</a></div></div>',
           '<div class="grid2" style="margin-top:20px">',
           _hero_resume(d), _hero_todo(d), "</div>",
           _stats_strip(d),
           '<p class="hint">进度条 = 有动手痕迹的页 / 总页数（提问 / 标记 / 笔记 / '
           '批注 / 错题 / 卡片），不等于掌握度。</p>',
           _entries_html()]
    if shelves:
        out.append('<h2>📚 书架<span class="more"><a href="/_c">我的课程 →</a></span></h2>')
        out.append(_shelves_html(d))
        if _needs_prepare(d.get("courses") or []):
            out.append(prepare_html())
    else:
        out.append('<h2>📚 书架</h2>')
        out.append(prepare_html())
        out.append('<p class="hint">还没有专题；没有课件也可以让 AI 生成一门课程。</p>')
    out.append(_review_panel(d, anki=anki))
    out.append(ui.footer("<span>没有缓存：每次打开都从账本现算</span>"))
    mk = d.get("mistakes") or {}
    return ui.page("我的书架", "shelf", "".join(out), crumb="书架",
                   engine_ok=engine_ok, engine_why=engine_why, anki=anki,
                   review_count=int(mk.get("pending") or 0) + int(mk.get("due") or 0))


# ---------------------------------------------------------------- 学科页 / 课程页 / 课件页

def _books_html(course: str, c: dict) -> str:
    """老的四层详细入口：教材 → 课件 → 课页。**保留**（测试与深入入口在用）。"""
    ext_by_name = {e["name"]: e for e in (c.get("ext") or [])}
    out: list[str] = []
    for s in c.get("ungrouped_sources") or []:
        out.append(_source_html(course, s))
    for b in c.get("books") or []:
        out.append('<h2>📚 %s<span class="pill">教材 · %d 份课件</span></h2>'
                   % (ui.esc(b["name"]), len(b["sources"])))
        e = ext_by_name.get(b["name"])
        if e and not e["exists"]:
            out.append('<div class="empty">⚠️ 这个教材的文件夹现在不在本机：'
                       '<code>%s</code><br>已经摄进来的课件照常能学；要再摄取新课件，'
                       '把它放回原处，或改 <code>%s</code>。</div>'
                       % (ui.esc(e["dir"]), ui.esc(extsources.CONFIG_NAME)))
        for s in b["sources"]:
            out.append(_source_html(course, s))
    out.append(_loose_lessons_html(course, c.get("loose_lessons") or []))
    return "".join(out)


def _source_html(course: str, s: dict) -> str:
    head = ('📄 %s <span class="pill">%d 页课件</span>'
            % (ui.esc(s["stem"]), s["pages"]))
    direct = ('<a class="btn" href="%s">过课件 · 框选问 AI · 写笔记 →</a>'
              % study_reader_url(course, s["stem"]))
    n = len(s["lessons"])
    if not n:
        return ('<div class="card" style="margin:9px 0">%s<p>%s</p>'
                '<p class="hint">还没有课页中的知识点小节；可先直接阅读并整理本页。</p></div>'
                % (head, direct))
    body = direct + _lesson_rows(course, s["lessons"])
    if n == 1:
        return '<div style="margin:9px 0">%s</div>%s' % (head, body)
    return ('<details class="morelessons" style="margin:9px 0">'
            '<summary>%s —— %d 节课页</summary>%s</details>' % (head, n, body))


def _lesson_rows(course: str, rows: list[dict]) -> str:
    main = [x for x in rows if x["mode"] in ("survey", "topic")]
    rest = [x for x in rows if x not in main]
    out = "".join(_lesson_row(course, one) for one in main)
    if rest:
        if len(rest) <= 5:
            out += "".join(_lesson_row(course, one) for one in rest)
        else:
            out += ('<details class="morelessons">'
                    '<summary>其余 %d 节课页（先问后看 / 先教后考）</summary>%s'
                    '</details>'
                    % (len(rest), "".join(_lesson_row(course, one) for one in rest)))
    return out


def _loose_lessons_html(course: str, rows: list[dict]) -> str:
    if not rows:
        return ""
    return ('<details class="morelessons"><summary>❓ 未归类 %d 节课页'
            '（账本里找不到它们属于哪份课件）</summary>%s</details>'
            % (len(rows), _lesson_rows(course, rows)))


def _recent_chat_html(c: dict, *, limit: int = 6) -> str:
    rows = (c.get("recent_threads") or [])[:limit]
    if not rows:
        return ('<div class="empty">这门课还没有 AI 对话。打开任一课件，'
                '框一段或直接提问，记录会按课件收在这里。</div>')
    return "".join(_thread_html(t, course=c["name"], subject=c["name"]) for t in rows)


def _thread_html(t: dict, *, course: str, subject: str = "") -> str:
    stem = str(t.get("stem") or study.stem_of(str(t.get("lesson") or "")))
    group = t.get("course_name") or ""
    turns = t.get("turns") or []
    first = turns[0] if turns else {}
    url = t.get("url") or conversations.reader_link(
        course, stem, str(t.get("lesson") or ""), str(t.get("tid") or ""),
        _int(t.get("page")))
    more = ""
    if len(turns) > 1:
        more = ('<details><summary>展开这段对话（%d 轮）</summary>%s</details>'
                % (len(turns), "".join(
                    '<div class="turn"><b>我问</b>%s<b>AI</b>%s</div>'
                    % (ui.esc(x.get("q") or ""), ui.esc(x.get("a") or ""))
                    for x in turns)))
    return ('<article class="thread"><div class="th">'
            '<b>%s</b><span>·</span><span>第 %d 页</span><span>·</span>'
            '<span>%s</span><span>·</span><span>%d 轮</span></div>'
            '<div class="q">%s</div><div class="a">%s</div>'
            '<div class="foot"><a class="btn ghost" href="%s">回到那一页接着聊 →</a>'
            '<span class="hint">%s%s</span>'
            '<a class="more" href="%s">这份课件的全部对话 →</a></div>%s</article>'
            % (ui.esc(stem), _int(t.get("page")), ui.esc(_when(t.get("at_end") or t.get("at"))),
               len(turns), ui.esc(t.get("title") or "未命名对话"),
               ui.esc((first.get("a") or "")[:220]), ui.esc(url),
               ui.esc(group + " · " if group and group != stem else ""), ui.esc(stem),
               courseware_url(subject or course, group, stem) if group else
               "/_threads?" + urllib.parse.urlencode({"course": course, "q": stem}),
               more))


def render_subject(c: dict, *, engine_ok: bool | None = None) -> str:
    """学科页：一本书的封面 + 下面几门课程 + 全部课件入口。"""
    name = c["name"]
    out = ['<div class="crumbline"><a href="/">工作台</a> / 书架 / %s</div>' % ui.esc(name),
           '<div class="subjecthead"><span class="icon">📚</span><div>',
           _head(name, "按课程分开看；每本书下面才是课件与 AI 对话。"),
           '</div></div>',
           '<div class="actions" style="margin:14px 0">'
           + selfstudy_ui.import_link(name)
           + ('<a class="btn ghost" href="%s">对话记录</a>'
              '<a class="btn ghost" href="/_generate">AI 生成新课程</a></div>'
              % conversations.history_link(name)),
           '<div class="stats"><div class="stat"><b class="num">%d</b><span>课程</span></div>'
           '<div class="stat"><b class="num">%d</b><span>课件</span></div>'
           '<div class="stat"><b class="num">%d</b><span>页</span></div>'
           '<div class="stat"><b class="num">%d</b><span>对话段</span></div></div>'
           % (len(c.get("groups") or []) if c.get("groups") else 1,
              len(c.get("courseware") or []), c["pages"], c["threads"])]
    if c.get("groups"):
        out.append('<h2>📖 课程<span class="pill">按课件名 / 教材名自动分开</span></h2>')
        out.append('<div class="shelf-row">%s</div><div class="shelf-board" aria-hidden="true"></div>'
                   % "".join(_book_html({"kind": "course", "subject": name,
                                         "name": g["name"], "group": g, "stat": c})
                             for g in c["groups"]))
    out.append('<h2>📖 开始学</h2>')
    if c["lessons"] or c.get("courseware") or c.get("books") or c.get("ungrouped_sources"):
        out.append(_books_html(name, c))
    else:
        out.append(prepare_html(name))
    mk = c.get("mistakes") or {}
    if mk.get("n"):
        out.append('<a class="card" href="/_m/%s" style="display:block;color:inherit">'
                   '<h3>❌ 我的错题 %d 条</h3>'
                   '<p class="lead">待确认 %d · 待补 %d · 到期 %d · 已复做做对 %d</p>'
                   '</a>' % (_q(name), mk["n"], mk["wait_confirm"], mk["pending"],
                             mk["due"], mk["mastered"]))
    else:
        out.append('<div class="card"><h3>❌ 我的错题</h3>'
                   '<p class="lead">这门课还没有错题 —— 自测时点「❌ 不会」'
                   '或「🤔 不确定」会自动进来。</p></div>')
    out.append('<h2>💬 最近对话</h2>')
    out.append(_recent_chat_html(c))
    out.append('<h2>📊 这门课的家底</h2><div class="card"><p class="lead">%s</p>'
               '<p class="hint">这些是账本里的原始计数，不是"掌握度" —— '
               '进度只按「有动手痕迹的页」算。</p></div>'
               % ui.esc(_course_stat(c)))
    out.append(ui.footer())
    return ui.page(name, "courses", "".join(out), crumb=name, engine_ok=engine_ok)


def _cw_card(subject: str, group: str, row: dict) -> str:
    bits = ["%d 页" % row["pages"]]
    if row.get("kcs"):
        bits.append("%d 个知识点" % row["kcs"])
    if row.get("exercises"):
        bits.append("%d 道配套习题" % row["exercises"]["count"])
    if row.get("lessons"):
        bits.append("%d 节课页" % len(row["lessons"]))
    chat = (row.get("last_chat") or {})
    if row.get("threads"):
        line = ('<span class="threadline">💬 %d 段对话%s</span>'
                % (row["threads"], (" · 最近：" + _short(chat.get("title"), 26))
                   if chat.get("title") else ""))
    else:
        line = '<span class="threadline">还没有 AI 对话</span>'
    return ('<a class="cw-card" href="%s" %s>'
            '<span class="cwi">%s</span><span class="cwb"><b>%s</b>'
            '<small>%s</small></span>'
            '<span class="cwend">打开 →<br><span class="hint">%s</span></span>'
            '<span class="cwprog">%s</span>%s</a>'
            % (row["url"], _cover(row["stem"]), ui.esc(row["stem"][:2]),
               ui.esc(row["stem"]), ui.esc(" · ".join(bits)),
               ui.esc(_when(row.get("last_at")) if row.get("last_at") else "还没开始"),
               _progress_or_start(row["trace_pages"], row["pages"]), line))


def render_course_group(c: dict, group_name: str, *, engine_ok: bool | None = None) -> str:
    """课程页：这门课下面的课件 + 每份课件的对话段。"""
    group = next((g for g in c.get("groups") or [] if g.get("name") == group_name), None)
    if group is None:
        raise KeyError("这门课不在当前学科里：%s" % group_name)
    rows = group.get("sources") or []
    out = ['<div class="crumbline"><a href="/">书架</a> / '
           '<a href="%s">%s</a> / %s</div>'
           % (subject_url(c["name"]), ui.esc(c["name"]), ui.esc(group_name)),
           '<div class="subjecthead"><span class="icon">📖</span><div>',
           _head(group_name, "先选课件，再决定「过课件 / 先问后看 / 先教后考」。"),
           '</div></div>',
           '<div class="actions" style="margin:14px 0">'
           + selfstudy_ui.import_link(c["name"], group_name)
           + ('<a class="btn ghost" href="%s">对话记录</a>'
              '<a class="btn ghost" href="%s">返回学科</a></div>'
              % (conversations.history_link(c["name"]),
                 subject_url(c["name"]))),
           '<div class="card"><span class="kicker">学习进度</span>'
           '<h3>%s</h3><p class="lead">%s</p>%s<p class="hint">%s</p></div>'
           % (("已动过 %d / %d 页" % (group.get("trace_pages"), group.get("pages")))
              if group.get("pages") else "还没有课件页",
              "进度只算「这一页有没有动手痕迹」（提问 / 标记 / 笔记 / 批注 / 错题 / 卡片），"
              "不冒充掌握度。",
              _progress_or_start(group.get("trace_pages"), group.get("pages")),
              "对话 %d 段 · %d 轮 · 卡片 %d 张 · 错题 %d 条"
              % (group.get("threads", 0), group.get("turns", 0),
                 group.get("cards", 0), group.get("mistakes", 0)))]
    sets = [r["exercises"] for r in rows if r.get("exercises")]
    if sets:
        out.append('<h2>配套习题</h2><p class="lead">先独立作答，'
                   '再看详解；题目后的页码可直接回到原课件。</p><div class="actions">')
        for one in sets:
            out.append('<a class="btn ghost" href="%s">%s · %d 题 →</a>'
                       % (ui.esc(one["url"]), ui.esc(one["title"]), one["count"]))
        out.append('</div>')
    if rows:
        out.append('<h2>📄 课件<span class="more">%d 份 · %d 页</span></h2>'
                   % (len(rows), group.get("pages", 0)))
        out.append('<div class="cwlist">%s</div>'
                   % "".join(_cw_card(c["name"], group_name, row) for row in rows))
    else:
        out.append('<h2>📄 课件</h2>')
        out.append(prepare_html(c["name"]))
    out.append('<h2>💬 这门课的 AI 对话</h2>')
    recent = []
    for row in rows:
        for thread in row.get("chat_list") or []:
            item = dict(thread)
            item.update(stem=row["stem"], course=c["name"], course_name=group_name,
                        url=conversations.reader_link(
                            c["name"], row["stem"], thread.get("lesson") or "",
                            thread.get("tid") or "", _int(thread.get("page"))))
            recent.append(item)
    recent.sort(key=lambda t: conversations.time_key(t.get("at_end") or t.get("at")),
                reverse=True)
    if recent:
        out.append("".join(_thread_html(t, course=c["name"], subject=c["name"])
                           for t in recent[:8]))
    else:
        out.append('<div class="empty">这门课还没有 AI 对话。打开任一份课件，'
                   '框一段或直接提问，记录会按课件收在这里。</div>')
    out.append(ui.footer())
    return ui.page(group_name, "courses", "".join(out), crumb=group_name,
                   engine_ok=engine_ok)


def render_courseware(c: dict, group_name: str, stem: str, *,
                      query: str = "", engine_ok: bool | None = None) -> str:
    """课件页：这份课件自己的进度 + 全部 AI 对话段（可按关键词筛）。"""
    group = next((g for g in c.get("groups") or [] if g.get("name") == group_name), None)
    row = next((r for r in (c.get("courseware") or []) if r.get("stem") == stem), None)
    if group is None or row is None:
        raise KeyError("找不到这份课件")
    terms = [x for x in (query or "").casefold().split() if x]
    cw_bits = ["%d 页" % row["pages"]]
    if row.get("kcs"):
        cw_bits.append("%d 个知识点" % row["kcs"])
    if row.get("lessons"):
        cw_bits.append("%d 节课页" % len(row["lessons"]))
    threads = []
    for thread in row.get("chat_list") or []:
        hay = " ".join([str(thread.get("title") or "")] + [
            str(turn.get(k) or "") for turn in (thread.get("turns") or [])
            for k in ("q", "a", "sel")]).casefold()
        if all(term in hay for term in terms):
            threads.append(thread)
    out = ['<div class="crumbline"><a href="/">书架</a> / '
           '<a href="%s">%s</a> / <a href="%s">%s</a> / %s</div>'
           % (subject_url(c["name"]), ui.esc(c["name"]),
              course_group_url(c["name"], group_name), ui.esc(group_name),
              ui.esc(stem)),
           '<div class="subjecthead"><span class="icon">📄</span><div>',
           _head(stem, "这份课件自己的进度、课页与 AI 对话；聊天记录只从账本读。"),
           '</div></div>',
           '<div class="actions" style="margin:14px 0">'
           '<a class="btn" href="%s">打开课件 · 翻页 / 框选 / 提问 →</a>'
           '<a class="btn ghost" href="%s">返回课程</a>'
           '<a class="btn ghost" href="/_threads?%s">在全部对话里搜</a>%s</div>'
           % (row["reader_url"], course_group_url(c["name"], group_name),
              urllib.parse.urlencode({"course": c["name"], "stem": stem}),
              (('<a class="btn ghost exercise-entry" href="%s">配套习题 · %d 题 →</a>'
                % (ui.esc(row["exercises"]["url"]), row["exercises"]["count"]))
               if row.get("exercises") else '')),
           '<div class="grid2" style="margin-top:16px">',
           '<div class="card"><span class="kicker">学习进度</span>'
           '<h3>痕迹 %d / %d 页</h3><p class="lead">提问 / 标记 / 笔记 / 批注 / '
           '错题 / 卡片都算“动过手”；不是掌握度。</p>%s</div>'
           % (row["trace_pages"], row["pages"],
              _progress_or_start(row["trace_pages"], row["pages"])),
           '<div class="card"><span class="kicker">这份课件的家底</span>'
           '<h3>%s</h3>'
           '<p class="lead">对话 %d 段 · %d 轮 · 笔记 %d 页 · 批注 %d 条 · '
           '卡片 %d 张 · 错题 %d 条</p>'
           '<p class="hint">最近动手：%s</p></div>'
           % (ui.esc(" · ".join(cw_bits)),
              row.get("threads", 0), row.get("turns", 0), row.get("notes", 0),
              row.get("annotations", 0), row.get("cards", 0), row.get("mistakes", 0),
              ui.esc(_when(row.get("last_at")) if row.get("last_at") else "还没开始")),
           '</div>']
    out.append('<h2>💬 这份课件的 AI 对话<span class="more">%d 段</span></h2>'
               % len(threads))
    out.append('<form class="history-search" action="%s" method="get" role="search">'
               '<label>问题或回答<input type="search" name="q" value="%s" '
               'placeholder="例如：脂筏、连续性方程"></label>'
               '<button class="btn" type="submit">查找</button>'
               '<a class="btn ghost" href="%s">清除筛选</a></form>'
               % (courseware_url(c["name"], group_name, stem), ui.esc(query),
                  courseware_url(c["name"], group_name, stem)))
    if threads:
        for thread in threads:
            item = dict(thread)
            item.update(stem=stem, course=c["name"], course_name=group_name,
                        url=conversations.reader_link(
                            c["name"], stem, thread.get("lesson") or "",
                            thread.get("tid") or "", _int(thread.get("page"))))
            out.append(_thread_html(item, course=c["name"], subject=c["name"]))
        if query:
            out.append('<p class="hint">搜索「%s」：命中 %d 段 · '
                       '<a href="%s">清空</a></p>'
                       % (ui.esc(query), len(threads),
                          courseware_url(c["name"], group_name, stem)))
    else:
        if query:
            out.append('<div class="empty">这份课件里没有匹配「%s」的对话。'
                       '<a href="%s">清空筛选</a></div>'
                       % (ui.esc(query), courseware_url(c["name"], group_name, stem)))
        else:
            out.append('<div class="empty">这份课件还没有 AI 对话。'
                       '<a href="%s">打开课件</a>，框一段或直接提问。</div>'
                       % row["reader_url"])
    out.append(ui.footer())
    return ui.page(stem, "courses", "".join(out), crumb=stem, engine_ok=engine_ok)


def render_course(c: dict, *, engine_ok: bool | None = None) -> str:
    """兼容入口：老代码/测试把「一门课」传进来时给学科页。"""
    return render_subject(c, engine_ok=engine_ok)


# ---------------------------------------------------------------- 我的课程 / 专题

COURSE_FILTERS = [
    {"k": "", "t": "全部课程"},
    {"k": "started", "t": "有学习记录"},
    {"k": "pending", "t": "待处理"},
]


def _course_match(c: dict, f: str) -> bool:
    if f == "started":
        return bool(c.get("last_at") or c.get("trace_pages"))
    if f == "pending":
        mk = c.get("mistakes") or {}
        return (bool(mk.get("pending") or mk.get("due"))
                or bool(not (c.get("lessons") or c.get("pages"))))
    return True


def render_courses(d: dict, filt: str = "", query: str = "", *,
                   engine_ok: bool | None = None) -> str:
    """我的课程页：筛选用 URL + 服务端过滤（和错题本同一套写法）。"""
    shelves = d.get("shelves") or _build_shelves(d)
    q = (query or "").casefold().strip()
    shown: list[dict] = []
    for shelf in shelves:
        items = []
        for item in shelf.get("courses") or []:
            hay = " ".join([shelf["subject"], item.get("name") or ""]).casefold()
            if q and q not in hay:
                continue
            stat = item.get("group") or item.get("stat") or {}
            if not _course_match(dict(stat, name=item.get("name")), filt):
                continue
            items.append(item)
        if items:
            shown.append(dict(shelf, courses=items, topics=[]))
    chips = []
    total_items = sum(len(s.get("courses") or []) for s in shelves)
    for f in COURSE_FILTERS:
        n = 0
        for shelf in shelves:
            for item in shelf.get("courses") or []:
                stat = item.get("group") or item.get("stat") or {}
                if _course_match(dict(stat, name=item.get("name")), f["k"]):
                    n += 1
        qs = urllib.parse.urlencode({k: v for k, v in (("f", f["k"]), ("q", query)) if v})
        href = "/_c" + ("?" + qs if qs else "")
        cur = ' aria-current="true"' if f["k"] == filt else ""
        chips.append('<a class="chip" href="%s"%s>%s %d</a>'
                     % (href, cur, ui.esc(f["t"]), n))
    out = ['<div class="pagehead"><span class="kicker">我的课程</span>',
           _head("全部课程与课件", "自动按学科（库根目录）和课程（教材名 / 课件名）排好。"),
           _issues_html(d),
           '<div class="actions" style="margin-top:12px">'
           + selfstudy_ui.import_link()
           + '<a class="btn ghost" href="/_generate">✨ AI 生成新课程</a></div>',
           '<div class="chips">%s</div>' % "".join(chips)]
    if query:
        out.append('<p class="hint">搜索「%s」：命中 %d 本 · <a href="/_c">清空</a></p>'
                   % (ui.esc(query), sum(len(s.get("courses") or []) for s in shown)))
    if shown:
        out.append("".join(_shelf_html(s) for s in shown))
    elif total_items:
        out.append('<div class="empty" style="margin-top:14px">'
                   '这个筛选下没有课程。换一个筛选，或者 <a href="/_c">看全部</a>。'
                   '</div>')
    else:
        out.append('<div style="margin-top:14px">%s</div>' % prepare_html())
    out.append(ui.footer())
    return ui.page("全部课程", "courses", "".join(out), crumb="我的课程",
                   search=True, query=query, engine_ok=engine_ok)


def render_topics(d: dict, *, engine_ok: bool | None = None) -> str:
    """专题/生成课程页：没有课件的学习路线。"""
    out = ['<div class="pagehead"><span class="kicker">专题</span>',
           _head("专题与 AI 生成课程",
                 "没有课件的学习路线 —— 按单元读依据、交设计、接受评审。"),
           '<div class="card" style="margin-top:16px">'
           '<b>和课程有什么不同？</b> 课程以页和课件为主；专题以'
           '「单元 → 设计 → 评审」为主。两条路共用同一本账本。</div>',
           '<div class="actions" style="margin-top:14px">'
           '<a class="btn" href="/_generate">✨ AI 生成新课程</a>'
           '<a class="btn ghost" href="/_import">导入现成课件</a></div>']
    if d["topics"]:
        out.append('<div class="grid3" style="margin-top:16px">%s</div>'
                   % "".join(card_html(c) for c in d["topics"]))
    else:
        out.append('<div class="empty" style="margin-top:16px">还没有专题。'
                   '专题 = 没有课件、按单元路线学；也可以让 AI 生成一门。<br>'
                   '<span class="hint">手工建一个：在终端里跑 '
                   '<code>python run.py --course 架构设计 topic</code>。</span></div>')
    out.append(ui.footer())
    return ui.page("专题与生成课程", "shelf", "".join(out), crumb="专题",
                   engine_ok=engine_ok)
