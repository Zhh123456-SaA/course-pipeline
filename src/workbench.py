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
import coursepack
import desk_home
import selfstudy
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
        if rec.get("pending") or rec.get("due") or rec.get("state") == "待确认":
            trace["needs_review"] = True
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
    pack = _load(os.path.join(led, "coursepack.json"))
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
            "needs_review": bool(trace.get("needs_review")),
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
        static = next((one for one in row["lessons"] if one["mode"] == "survey"), None)
        if os.path.isfile(os.path.join(led, "pages", stem + ".json")):
            row["readable_url"] = row["reader_url"]
        elif static:
            row["readable_url"] = "/c/%s/lessons/%s" % (_q(course), _q(static["file"]))
        else:
            row["readable_url"] = ""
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
    hidden = catalog.hidden_source_stems(course, config)
    for row in rows:
        if row["stem"] in hidden:
            continue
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
            "needs_review": any(s.get("needs_review") for s in sources),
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
    pack_answers = {}
    if pack:
        kind = "pack"
        meta.update(title=pack["course"]["title"], subject=pack["course"]["subject"])
        units = [{"id": u["id"], "label": u["title"]} for u in pack["units"]]
        pack_answers = _load(os.path.join(led, "coursepack_answers.json"))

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
        "pack_answers": len(pack_answers),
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
        if stat["kind"] == "pack":
            meta = stat["meta"]
            bucket(meta["subject"])["courses"].append({"kind": "pack", "subject": meta["subject"],
                "name": meta["title"], "stat": stat})
            continue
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


def _book_html(item: dict) -> str:
    name, subject = item["name"], item["subject"]
    stat = item["stat"]
    if item.get("kind") == "pack":
        return desk_home.book_card(title=name, subject=subject, href=coursepack.url(stat["name"]),
                                   meta=f'{len(stat["units"])} 个单元 · 已作答 {stat["pack_answers"]} 题')
    if item.get("kind") == "topic":
        units = len(stat.get("units") or [])
        return desk_home.book_card(title=name, subject=subject, href="/_t/" + _q(stat["name"]),
                                   meta=f"{units} 个单元", touched=stat.get("units_done") or 0,
                                   total=units, topic=True)
    group = item.get("group") or {}
    rows = group.get("sources") or []
    href = course_group_url(subject, name) if rows else subject_url(subject)
    return desk_home.book_card(title=name, subject=subject, href=href,
                               meta=f"{len(rows)} 份课件" if rows else "课程资料",
                               touched=_int(group.get("trace_pages")), total=_int(group.get("pages")))


# ---------------------------------------------------------------- 兼容：老卡片

def _card_url(c: dict) -> str:
    if c.get("kind") == "pack":
        return coursepack.url(c["name"])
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


def _resume_preview(library_root: str, course: str, stem: str, page: int) -> str:
    """取书签原页的本地图片，无法读取时使用书封。"""
    try:
        root, rec, data = selfstudy.source(library_root, course, stem)
        image = next((p.get("image") for p in data.get("pages") or []
                      if isinstance(p, dict) and _int(p.get("no")) == page), None)
        slug = rec.get("slug")
        if not all(isinstance(s, str) and s and os.path.basename(s) == s
                   and s not in (".", "..") for s in (slug, image)):
            return ""
        if selfstudy.contained(root / "assets", slug, image).is_file():
            return "/assets/%s/%s/%s" % (_q(course), _q(slug), _q(image))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return ""


def home_data(library_root: str) -> dict:
    """以最近一次有时间戳的学习事件生成书签。"""
    data = scan(library_root)
    data["mistakes"] = mistakes.counts(library_root)
    best = max((c for c in data["courses"] + data["topics"] if c["last_at"]),
               key=lambda c: conversations.time_key(c["last_at"]), default=None)
    resume = _resume_of(best) if best else None
    if resume and resume["kind"] == "course" and resume["anchor"]:
        stem = study.stem_of(best.get("last_lesson") or "")
        resume["preview_url"] = _resume_preview(library_root, best["name"], stem, resume["page"])
    data["resume"] = resume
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


# ---------------------------------------------------------------- 首页

def render_home(d: dict, *, anki: bool | None = None,
                engine_ok: bool | None = None, engine_why: str = "") -> str:
    shelves = d.get("shelves") or _build_shelves(d)
    items = [item for shelf in shelves for key in ("courses", "topics") for item in shelf[key]]
    items.sort(key=lambda item: conversations.time_key(
        (item.get("group") or item["stat"]).get("last_at") or ""), reverse=True)
    cards = [_book_html(item) for item in items[:4]]
    topics_only = bool(cards) and not any(shelf["courses"] for shelf in shelves)
    body = desk_home.home_body(d.get("resume"), cards, issues_html=_issues_html(d),
                               review_counts=d.get("mistakes"), topics_only=topics_only)
    if any(_int((item.get("group") or {}).get("trace_pages")) for item in items[:4]):
        body += '<p>' + ui.note_progress() + '</p>'
    return ui.page("学习台", "shelf", body, css=desk_home.CSS, search=True)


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
    url = s.get("readable_url", study_reader_url(course, s["stem"]))
    direct = ('<a class="btn" href="%s">过课件 · 框选问 AI · 写笔记 →</a>' % ui.esc(url)
              if url else selfstudy_ui.import_link(course, s.get("course") or ""))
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


def render_subject(c: dict, *, engine_ok: bool | None = None, packs=()) -> str:
    """先选课程；已有教材、旧课页和对话也可从这里找回。"""
    name, groups = c["name"], c.get("groups") or []
    out = ['<div class="crumbline"><a href="/_c">课程库</a> / 学科</div>',
           '<div class="directory-head"><h1>%s</h1>%s</div>'
           % (ui.esc(name), selfstudy_ui.import_link(name))]
    if groups or packs:
        out.append('<h2>课程</h2><div class="desk-course-grid">')
        out.extend(_book_html({"name": g["name"], "subject": name, "group": g, "stat": c})
                   for g in groups)
        out.extend(_book_html(p) for p in packs)
        out.append('</div><p>' + ui.note_progress() + '</p>')
    material = _books_html(name, c)
    if material:
        if groups:
            out.append('<details class="fold"><summary>按教材查看全部课页</summary>'
                       + material + '</details>')
        else:
            out.append('<h2>开始学</h2>' + material)
    elif not groups and not packs:
        out.append(prepare_html(name))
    out.append('<details class="fold"><summary>学习记录</summary>')
    out.append('<p>' + ui.esc(_course_stat(c)) + '</p>')
    out.append('<p><a href="/_m/%s">本学科错题</a> · <a href="%s">对话记录</a></p>'
               % (_q(name), ui.esc(conversations.history_link(name))))
    if c.get("recent_threads"):
        out.append(_recent_chat_html(c))
    out.append('</details>')
    return ui.page(name, "courses", "".join(out), css=desk_home.CSS, engine_ok=engine_ok)


def _cw_card(row: dict) -> str:
    title = ui.esc(row["stem"])
    meta = f'{_int(row.get("pages"))} 页'
    if row.get("threads"):
        meta += f' · {row["threads"]} 段对话'
    detail = ui.esc(row["url"])
    read = ui.esc(row.get("readable_url") or row["url"])
    exercise = row.get("exercises") or {}
    links = []
    if exercise:
        label = ui.esc(exercise.get("title") or "配套习题")
        links.append('<a class="exercise-entry" href="%s" aria-label="%s · %d 题">配套习题 · %d 题</a>'
                     % (ui.esc(exercise["url"]), label, exercise["count"], exercise["count"]))
    if row.get("readable_url"):
        links.append(f'<a href="{detail}">记录与问答</a>')
        action = "阅读 →"
    else:
        action = "查看资料 →"
    extra = '<div class="material-links">' + "".join(links) + '</div>' if links else ""
    return (f'<article class="material-row"><span class="cw-icon"><svg aria-hidden="true">'
            f'<use href="#i-book"/></svg></span><a class="material-main" href="{read}">'
            f'<span><b>{title}</b><small>{meta}</small></span><span class="read-label">{action}</span>'
            f'</a>{extra}</article>')


def render_course_group(c: dict, group_name: str, *, engine_ok: bool | None = None) -> str:
    group = next((g for g in c.get("groups") or [] if g.get("name") == group_name), None)
    if group is None:
        raise KeyError("这门课不在当前学科里：" + group_name)
    name = c["name"]
    rows = group.get("sources") or []
    out = ['<div class="crumbline"><a href="/_c">课程库</a> / <a href="%s">%s</a></div>'
           % (subject_url(name), ui.esc(name)),
           '<div class="directory-head"><h1>%s</h1>%s</div>'
           % (ui.esc(group_name), selfstudy_ui.import_link(name, group_name)),
           '<h2>课件目录 <span class="hint">%d 份</span></h2>' % len(rows)]
    sections = group.get("material_sections") or []
    if sections:
        for section in sections:
            label = ui.esc(section["title"])
            items = '<div class="material-list">' + "".join(
                _cw_card(r) for r in section["sources"]) + '</div>'
            if section["folded"]:
                count = len(section["sources"])
                out.append(f'<details class="fold"><summary>{label} · {count} 份</summary>'
                           f'{items}</details>')
            else:
                out.append(f'<section aria-label="{label}"><h3>{label}</h3>{items}</section>')
    elif rows:
        out.append('<div class="material-list">' + "".join(_cw_card(r) for r in rows) + '</div>')
    else:
        out.append(prepare_html(name))
    out.append('<details class="fold"><summary>学习记录与 AI 对话</summary>')
    out.append(_progress_or_start(group.get("trace_pages") or 0, group.get("pages") or 0))
    out.append('<p>%s</p>' % ui.note_progress())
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
    out.append('</details>')
    return ui.page(group_name, "courses", "".join(out), crumb=group_name,
                   engine_ok=engine_ok)


def render_courseware(c: dict, group_name: str, stem: str, *,
                      query: str = "", engine_ok: bool | None = None) -> str:
    """课件页：这份课件自己的进度 + 全部 AI 对话段（可按关键词筛）。"""
    group = next((g for g in c.get("groups") or [] if g.get("name") == group_name), None)
    row = next((r for r in (group or {}).get("sources") or [] if r.get("stem") == stem), None)
    if row is None:
        row = next((r for r in c.get("courseware") or []
                    if r.get("stem") == stem and r.get("course") == group_name), None)
    if row is None:
        raise KeyError("找不到这份课件")
    terms = [x for x in (query or "").casefold().split() if x]
    read_url = row.get("readable_url") or ""
    threads = []
    for thread in row.get("chat_list") or []:
        hay = " ".join([str(thread.get("title") or "")] + [
            str(turn.get(k) or "") for turn in (thread.get("turns") or [])
            for k in ("q", "a", "sel")]).casefold()
        if all(term in hay for term in terms):
            threads.append(thread)
    out = ['<div class="crumbline"><a href="/_c">课程库</a> / <a href="%s">%s</a> / '
           '<a href="%s">%s</a></div>'
           % (subject_url(c["name"]), ui.esc(c["name"]), course_group_url(c["name"], group_name),
              ui.esc(group_name)), '<h1>%s</h1>' % ui.esc(stem),
           '<p class="lead">%d 页</p><div class="actions">' % row["pages"]]
    if read_url:
        out.append('<a class="btn" href="%s">阅读课件</a>' % ui.esc(read_url))
    else:
        out.append('<span class="hint">原页暂不可读，可重新导入课件。</span>'
                   + selfstudy_ui.import_link(c["name"], group_name))
    exercise = row.get("exercises") or {}
    if exercise:
        out.append('<a class="btn ghost exercise-entry" href="%s">配套习题 · %d 题 →</a>'
                   % (ui.esc(exercise["url"]), exercise["count"]))
    out.append('</div>')
    if row.get("lessons"):
        out.append('<details class="fold"><summary>其他课页与学习方式</summary>'
                   + _lesson_rows(c["name"], row["lessons"]) + '</details>')
    out.append('<details class="fold"><summary>学习记录</summary>%s<p>%s</p>'
               '<p class="hint">笔记 %d 页 · 批注 %d 条 · 卡片 %d 张 · 错题 %d 条</p></details>'
               % (_progress_or_start(row["trace_pages"], row["pages"]), ui.note_progress(),
                  row.get("notes", 0), row.get("annotations", 0), row.get("cards", 0), row.get("mistakes", 0)))
    out.append('<h2>这份课件的 AI 对话<span class="more">%d 段</span></h2>' % len(threads))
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
            out.append('<div class="empty">这份课件还没有 AI 对话。</div>')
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
    if c.get("kind") == "pack":
        return bool(c.get("pack_answers")) if f == "started" else f != "pending"
    if f == "started":
        return bool(c.get("last_at") or c.get("trace_pages"))
    if f == "pending":
        if "needs_review" in c:
            return c["needs_review"] or not (c.get("lessons") or c.get("pages"))
        mk = c.get("mistakes") or {}
        return bool(mk.get("wait_confirm") or mk.get("pending") or mk.get("due")
                    or not (c.get("lessons") or c.get("pages")))
    return True


def render_courses(d: dict, filt: str = "", query: str = "", *,
                   engine_ok: bool | None = None) -> str:
    """按同一个查询集合计算筛选计数，资料名直接链接到命中的课件。"""
    shelves = d.get("shelves") or _build_shelves(d)
    q = (query or "").strip()
    terms = q.casefold().split()
    if filt not in {f["k"] for f in COURSE_FILTERS}:
        filt = ""

    def query_url(kind="", text=""):
        qs = urllib.parse.urlencode({k: v for k, v in (("f", kind), ("q", text)) if v})
        return ui.esc("/_c" + ("?" + qs if qs else ""))

    counts = {f["k"]: 0 for f in COURSE_FILTERS}
    matched_materials = 0
    sections = []
    for shelf in shelves:
        subject = shelf["subject"]
        title = shelf.get("title") or subject
        entries = []
        for item in shelf["courses"]:
            group = item.get("group") or {}
            names = (subject.casefold(), title.casefold(), item["name"].casefold())
            remaining = [term for term in terms if not any(term in name for name in names)]
            # 课程名可解释一部分关键词；其余必须同时出现于同一份课件。
            # 如果有课件自身完整命中，也保留它的直达入口（包括课件与课程同名时）。
            matches = [row for row in group.get("sources") or []
                       if terms and all(term in row["stem"].casefold() for term in (remaining or terms))]
            if remaining and not matches:
                continue
            stat = group or item["stat"]
            for kind in counts:
                if _course_match(stat, kind):
                    counts[kind] += 1
            if not _course_match(stat, filt):
                continue
            card = _book_html(item)
            if matches:
                matched_materials += len(matches)
                material = "".join(_cw_card(row) for row in matches)
                card = '<div class="course-match">' + card + '<div class="material-list">' + material + '</div></div>'
            entries.append(card)
        if entries:
            sections.append('<section class="shelf"><div class="shelf-head"><h2>%s</h2>'
                            '<a class="more" href="%s">查看学科 →</a></div>'
                            '<div class="desk-course-grid">%s</div></section>'
                            % (ui.esc(title), subject_url(subject), "".join(entries)))

    hidden = '<input type="hidden" name="f" value="%s">' % ui.esc(filt) if filt else ""
    search = ('<form class="directory-search" method="get" action="/_c" role="search">'
              '<input type="search" name="q" aria-label="搜索课程或课件" value="%s" '
              'placeholder="搜索学科、课程或课件">%s<button class="btn" type="submit">搜索</button></form>'
              % (ui.esc(q), hidden))
    chips = []
    for f in COURSE_FILTERS:
        kind = f["k"]
        current = ' aria-current="true"' if kind == filt else ""
        chips.append('<a class="chip" href="%s"%s>%s %d</a>'
                     % (query_url(kind, q), current, ui.esc(f["t"]), counts[kind]))
    out = ['<div class="directory-head"><h1>课程库</h1>%s</div>' % selfstudy_ui.import_link(),
           ui.section_nav("courses"), _issues_html(d), search, '<div class="chips">' + "".join(chips) + '</div>']
    if q:
        summary = f'{counts[filt]} 门课程'
        if matched_materials:
            summary += f' · {matched_materials} 份课件'
        out.append('<p>“%s” · %s　<a href="%s">清除搜索</a></p>' % (ui.esc(q), summary, query_url(filt)))
    out.extend(sections)
    if sections:
        out.append('<p>' + ui.note_progress() + '</p>')
    elif q or filt:
        out.append('<p class="empty">没有匹配的课程或课件。<a href="/_c">查看全部课程</a></p>')
    else:
        out.append(prepare_html())
    return ui.page("课程库", "courses", "".join(out), css=desk_home.CSS, engine_ok=engine_ok)


def render_topics(d: dict, *, engine_ok: bool | None = None) -> str:
    out = ['<div class="directory-head"><h1>专题学习</h1>'
           '<a class="btn ghost" href="/_generate">设计新课程</a></div>', ui.section_nav("topics")]
    topics = [item for shelf in (d.get("shelves") or _build_shelves(d)) for item in shelf["topics"]]
    if topics:
        out.append('<div class="desk-course-grid">' + "".join(_book_html(item) for item in topics) + '</div>')
    else:
        out.append('<p class="empty">还没有专题。可以通过课程设计向导规划第一门课。</p>')
    return ui.page("专题学习", "topics", "".join(out), css=desk_home.CSS,
                   engine_ok=engine_ok)
