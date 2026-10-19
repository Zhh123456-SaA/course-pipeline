# -*- coding: utf-8 -*-
"""学习工作台：把「今天学什么」变成点一下，而不是回 DSH 说话。

用户原话：「你能否做一个强化的工作台，让我可以直接进入这个工作台，选择学习
什么东西而不是全都要回归 DSH？相当于就是做一个前端和 UI 的包装优化」

工作台要回答三个每天都会问的问题：

  1. 我上次学到哪了？     → 「继续上次」
  2. 我有什么可学的？     → 课程卡片（有课件）+ 专题卡片（没课件，AI 按骨架带）
  3. 学完的东西去哪了？   → 复习出口（错题 + Anki）

**数据全部来自账本**（唯一真相源），本模块不写任何账本、不联网，纯函数 → 可离线测试。

## 2026-10-11：按《体验评估与前端优化方案》重做渲染层

判据 ../../.ai-memory/frontend-ux-req.md（用户拍板范围 A）。改了三件事：

  * **「继续上次」的口径**（评估 §03 P0-2）—— 老实现只遍历 ladder（提问），
    于是「只框选 / 只自评 / 只交设计」的动手不会刷新首页；注释却写着
    「最近一次来回/标记」。现在走 _events_of()：把账本里**五类带时间戳的
    动手事件**全收进来（提问 / 标记 / 自评 / 作答 / 交设计）。
    ★ 时间戳全部来自账本字段，**不从文件修改时间猜** —— 评估明说不许猜。
  * **入口可达性**（P0-1）—— 复习出口从静态 div 变成真链接；错题提到首屏。
  * **空状态说人话**（P0-3）—— 不再写「把讲义拖进来就会出现在这里」
    （真实流程是放进 source/ 再跑命令），而是给出**真的下一步**。
  * **卡片先答「我现在能做什么」**（P1-1），页数/知识点等统计退到次级。

界面壳（导航 / 配色 / 骨架）一律走 src/ui.py —— 见那里的说明。
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse

import extsources
import mistakes
import study
import topic as topic_mod
import ui
import selfstudy_ui
import conversations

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
}


def _do_phrase(kind: str, page: int = 0, unit: str = "页") -> str:
    """「上次动手」的人话。**带得动位置就带上** —— 自评/作答/交设计没有页码，
    那时只说做了什么，不硬编一个页号（评估：误导比不精确更糟）。

    ★ 专题的「页」是**第几周**（topic.py 里 page = week_no）：说成「第 3 页」
    会让专题页看起来像个课件页，所以单位由调用方给。
    """
    what = EVENT_LABEL.get(kind or "", "动过手")
    return ("在第 %d %s%s" % (page, unit, what)) if page else what

#: 复习出口里 Anki 那段 —— **不假装**有网页内的间隔重复
#: （workbench-and-arch-design-req.md §六：用户已否决自建 SRS）。
ANKI_NOTE = "间隔重复交给 Anki（它干了十几年了，我们不重造）"


def _load(path: str) -> dict:
    """读账本 JSON。**坏数据一律当"没有"** —— 工作台不能因为一门的账本烂掉就打不开。

    实测踩到：文件里是合法 JSON 但**不是对象**（比如一个字符串/数组）时，
    后面 .get(...) 直接 AttributeError，整个首页 500。所以这里连类型一起校验。
    """
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _lessons_of(course_dir: str) -> list[dict]:
    """这节课生成了哪些 HTML 课（按课型排序：过课件排最前）。

    ★ 必须**整份读**再找 data-mode：实测踩到 —— 只读前 4000 字符的话，
    那段还在 style/script 里打转，body data-mode=... 根本还没出现，
    于是每一节都被认成"未知课型"（老的索引页因此给每一节都标了「?」）。

    一并把 data-lesson（账本里的节 id）读出来：有它才能把
    「上次自评/作答」这类**不带页码**的事件定位回具体那一节课页；
    也才能靠 `study.stem_of()` 认出**它属于哪份课件**（页面分四层要用）——
    这里刻意复用那一个函数，不在渲染层另写一份拆 id 的代码（两处必然漂移）。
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
    """一门课/专题账本里的**全部动手事件**，按时间升序。**只读**。

    为什么要它（评估 §03 P0-2）：老实现只遍历 ladder（提问），于是
    「只框选、只自评、只读资料、只提交设计」的学习不会刷新首页「上次」，
    而卡片上却写着「上次动手」—— 口径和注释不一致。

    这些时间戳**都在账本里**（见 src/study.py::import_export 与
    save_answer / save_form），不是从文件修改时间推断的（评估明说不许推断）。
    """
    study = _load(os.path.join(cdir, ".ledger", "study.json"))
    out: list[dict] = []
    #: (账本键, 事件类型)；这些列表里的每一条都自带时间，多数还带页码
    lists = (("ladder", "ask"), ("asks", "ask"), ("marks", "mark"),
             ("shots", "shot"), ("grade_log", "grade"))
    #: (账本键, 事件类型)；这两个是节级摘要时间戳，**没有页码**
    stamps = (("last_answer_at", "answer"), ("last_form_at", "design"))
    for lesson, rec in (study.get("lessons") or {}).items():
        if not isinstance(rec, dict):
            continue
        for key, kind in lists:
            for x in rec.get(key) or []:
                if not isinstance(x, dict):
                    continue
                at = str(x.get("at") or x.get("t") or "")
                if not at:
                    continue
                try:
                    pg = int(x.get("p") or 0)
                except (TypeError, ValueError):
                    pg = 0
                out.append({"kind": kind, "at": at, "page": pg,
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
                out.append({'kind': 'note', 'at': row['at'], 'page': int(page), 'lesson': row['lesson']})
    out.sort(key=lambda x: (conversations.time_key(x["at"]), x["page"], x["kind"]))
    return out


def course_stats(library_root: str, course: str) -> dict:
    """一门课（或专题）的账本统计。**只读**。"""
    cdir = os.path.join(library_root, course)
    led = os.path.join(cdir, ".ledger")
    src = _load(os.path.join(led, "source.json"))
    kcs = _load(os.path.join(led, "kcs.json"))
    cards = _load(os.path.join(led, "cards.json"))
    study = _load(os.path.join(led, "study.json"))

    n_pages = sum(int(v.get("page_count") or 0)
                  for v in (src.get("sources") or {}).values())
    n_kcs = sum(len(c.get("kcs") or []) for c in (kcs.get("chapters") or []))
    # 「对话 N 段 / M 轮」仍然只数 ladder —— 它就是"和 AI 的来回"。
    threads = turns = 0
    for v in (study.get("lessons") or {}).values():
        if not isinstance(v, dict):
            continue
        rows = [x for x in (v.get("ladder") or []) if isinstance(x, dict)]
        turns += len(rows)
        tids: dict = {}
        for x in rows:
            tids.setdefault((x.get("tid") or "").strip()
                            or "@p%d" % int(x.get("p") or 0), []).append(x)
        threads += len(tids)
    ev = _events_of(cdir)
    last = ev[-1] if ev else {}
    kind = "topic" if (n_kcs and not n_pages) else "course"
    # 专题要多两样东西：有几个单元、交了设计的有几个。
    # 「单元」的口径**只写在 topic.py 一处**（workspace 的教训：两处各写一份必然漂移）。
    units = topic_mod.units_of(library_root, course) if kind == "topic" else []
    prog = topic_mod.progress(library_root, course) if kind == "topic" else {}

    # ---- 四层：课程 → 教材(group) → 课件(stem) → 课页 -------------------------
    # 判据 ../../.ai-memory/external-sources-req.md（用户要「打开生物 → 打开
    # 『细胞生物学导论』文件夹里的所有课程」）。归属**只认账本**：
    # 课页的 stem 来自 data-lesson（study.stem_of），课件来自 source.json，
    # 教材名来自 source.json 里的 group。页面**不读外部文件夹** ——
    # 文件夹拔了盘，这四层照样显示（铁律 1）。
    src_recs = src.get("sources") or {}
    lessons = _lessons_of(cdir)
    by_stem: dict[str, list[dict]] = {}
    loose: list[dict] = []          # 认不出属于哪份课件的课页（第三态：判不了就不猜）
    for one in lessons:
        if one["stem"] and one["stem"] in src_recs:
            by_stem.setdefault(one["stem"], []).append(one)
        else:
            loose.append(one)
    books: list[dict] = []
    by_book: dict[str, dict] = {}
    ungrouped: list[dict] = []
    for stem in sorted(src_recs):
        rec = src_recs[stem]
        row = {"stem": stem, "file": str(rec.get("file") or ""),
               "pages": int(rec.get("page_count") or 0),
               "group": str(rec.get("group") or ""),
               # 过课件排最前 —— 与 _lessons_of 的排序同一份口径
               "lessons": by_stem.get(stem) or []}
        if not row["group"]:
            ungrouped.append(row)
            continue
        if row["group"] not in by_book:
            by_book[row["group"]] = {"name": row["group"], "sources": []}
            books.append(by_book[row["group"]])
        by_book[row["group"]]["sources"].append(row)
    return {
        "name": course,
        "dir": cdir,
        "kind": kind,
        "lessons": lessons,
        #: 教材分层（只有配了外部素材文件夹的课才有）
        "books": books,
        #: 没归到任何教材的课件（手放进 source\ 的那些 —— 照旧平铺）
        "ungrouped_sources": ungrouped,
        #: 认不出归属的课页（第三态，单独收着，不混进教材）
        "loose_lessons": loose,
        #: 外部素材文件夹在不在（课件不复制进库，路径是本机配置）
        "ext": extsources.status(library_root, course),
        "units": units,
        "units_done": sum(1 for u in units if (prog.get(u["id"]) or {}).get("done")),
        "pages": n_pages,
        "kcs": n_kcs,
        "threads": threads,
        "turns": turns,
        "cards": len((cards.get("by_id") or {})),
        # 错题本（判据 ../../.ai-memory/mistakes-req.md Q7）：卡片上要多一行
        # 「❌ N 条（M 待补 / K 到期）」。派生状态（掌握/到期）**只在 mistakes 里算**，
        # 这里不重写一遍 —— 两处各写一份必然漂。
        "mistakes": mistakes.counts(cdir),
        # ★ 上次动手：五类事件里最新的那一条（口径见 _events_of）
        "last_at": str(last.get("at") or ""),
        "last_page": int(last.get("page") or 0),
        "last_kind": str(last.get("kind") or ""),
        "last_lesson": str(last.get("lesson") or ""),
        "last_tid": str(last.get('tid') or ''),
    }


def scan(library_root: str) -> dict:
    """扫库：所有课程 + 专题。跳过没有账本、也没有课页的目录。"""
    courses: list[dict] = []
    topics: list[dict] = []
    if os.path.isdir(library_root):
        for name in sorted(os.listdir(library_root)):
            if name.startswith(".") or name.startswith("_"):
                continue
            d = os.path.join(library_root, name)
            if not os.path.isdir(d):
                continue
            has_ledger = os.path.isdir(os.path.join(d, ".ledger"))
            st = course_stats(library_root, name)
            if not (has_ledger or st["lessons"]):
                continue
            (topics if st["kind"] == "topic" else courses).append(st)
    return {"courses": courses, "topics": topics,
            "cards": sum(c["cards"] for c in courses + topics)}


# ---------------------------------------------------------------- 渲染

def _q(s: object) -> str:
    return urllib.parse.quote(str(s if s is not None else ""))


def _card_url(c: dict) -> str:
    """这门口的**可点落点**；没有落点返回空串（那时卡片不是链接）。

    为什么要有它（评估 §03 P0-3）：以前"有账本但没课页"的课程卡是个
    点了没反应的 div，用户看不出下一步。
    """
    if c.get("kind") == "topic" and c.get("units"):
        return "/_t/" + _q(c["name"])
    if c["lessons"] or c.get("pages"):
        return "/_c/" + _q(c["name"])
    return ""


def _course_do(c: dict) -> tuple[str, bool]:
    """课程卡第一层：「我现在能做什么」+ 是不是待处理（暖色）。

    评估 §03 P1-1：「课程卡主要铺页数/知识点/…，但缺"我现在可做什么、
    有什么阻塞、将从哪继续"；统计应退到次级信息，卡片优先显示清晰的任务入口。」
    """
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
            # 专题没有"页数"，它的口径就是"交了几个设计"
            bits.append("已交设计 %d/%d" % (int(c.get("units_done") or 0), n_u))
    else:
        if c["pages"]:
            bits.append("%d 页" % c["pages"])
        # 有几份课件（含外部文件夹里那些）—— 用户问的就是「那个文件夹里的课都进来了吗」
        if c.get("books") or c.get("ungrouped_sources"):
            bits.append("%d 份课件" % (
                len(c.get("ungrouped_sources") or [])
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
    """错题那一行（判据 mistakes-req.md Q7）。**一条都没有就不显示**。"""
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
    """一张课程/专题卡：**第一层是"我现在能做什么"**，统计退到最下面。"""
    do, wait = _course_do(c)
    inner = ('<div class="ctop"><span class="icon">%s</span>'
             '<span class="pill">%s</span></div>'
             % (ui.esc(c["name"][:1]), "专题" if c.get("kind") == "topic" else "课程")
             + '<div class="cname">%s</div>' % ui.esc(c["name"])
             + '<div class="do%s">%s</div>' % (" wait" if wait else "", ui.esc(do))
             + _mistake_line(c)
             + '<div class="stat">%s</div>' % ui.esc(_course_stat(c)))
    url = _card_url(c)
    if url:
        return '<a class="ccard" href="%s">%s</a>' % (url, inner)
    return '<div class="ccard">%s</div>' % inner


def _needs_prepare(rows: list[dict]) -> bool:
    """这批课程里有没有「有账本但还没生成课页」的 —— 有就在列表下面挂准备说明。"""
    return any(not c["lessons"] and c.get("kind") != "topic" for c in rows)


def prepare_html(course: str = "") -> str:
    """「怎么把课弄进来」——**真的下一步**，不是「拖进来就会出现」（评估 §03 P0-3）。"""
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
        '</details></div>' % (selfstudy_ui.import_link(course), ui.esc(name), ui.esc(name), ui.esc(name)))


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
        # ★ 认不出第几周（老数据 / 手改过账本）也不能给一个空标题的「继续上次」：
        #   退回专题首页，至少点得进去（评估：无法可靠恢复时回退）。
        if uid and lbl:
            r.update(unit=uid, unit_label=lbl, anchor=True,
                     url="/_t/%s/%s" % (_q(c["name"]), _q(uid)))
        else:
            r["url"] = r["home"]
        return r
    r["home"] = "/_c/" + _q(c["name"])
    lessons = c["lessons"]
    stem = study.stem_of(c.get('last_lesson') or '')
    sources = [s for b in c.get('books', []) for s in b['sources']] + c.get('ungrouped_sources', [])
    if (page and stem and any(s['stem'] == stem for s in sources)
            and os.path.isfile(os.path.join(c.get('dir', ''), '.ledger', 'pages', stem + '.json'))):
        r.update(anchor=True, lesson_title=stem,
                 url=conversations.reader_link(c['name'], stem, c.get('last_lesson') or '',
                    c.get('last_tid') if c.get('last_kind') == 'ask' else '', page))
        return r
    # 无法打开原件时，只回同一节/同一课件；别拿另一份课件凑一个能点的链接。
    one = next((x for x in lessons
                if x["lesson"] and x["lesson"] == c.get("last_lesson")), None)
    if one is None:
        one = next((x for x in lessons if x["mode"] == "survey" and x.get('stem') == stem), None)
    if not one:
        r["url"] = r["home"]          # 没课页 → 课程页（那里有准备说明）
        return r
    r["lesson_title"] = one["title"]
    if page:
        r.update(anchor=True, url="/c/%s/lessons/%s#p%d"
                 % (_q(c["name"]), _q(one["file"]), page))
    else:
        # 事件没有页码（自评/作答/交设计）→ 直接给那一节课页，**不硬编锚点**
        # （评估：「多份原件/课页时应先校验落点对应哪一讲」）。
        r["url"] = "/c/%s/lessons/%s" % (_q(c["name"]), _q(one["file"]))
    return r


def home_data(library_root: str) -> dict:
    """工作台第一屏要的全部数据（**从账本现算**，不缓存）。"""
    data = scan(library_root)
    # 跨课程的错题聚合：口径**只在 mistakes.py 一处**（服务端算法，不在前端发明）。
    data["mistakes"] = mistakes.counts(library_root)
    # 「继续上次」：账本里最近一次**真正动手**落在哪门课的哪一页。
    # 为什么不用"最后打开的文件"：文件时间戳会被重跑覆盖，
    # 而账本里的时间是**你真正动手**的时间。
    best = None
    for c in data["courses"] + data["topics"]:
        if c["last_at"] and (best is None or conversations.time_key(c["last_at"]) > conversations.time_key(best["last_at"])):
            best = c
    data["resume"] = _resume_of(best) if best else None
    return data


def _lesson_row(course: str, one: dict) -> str:
    """一节课页的入口行：**行为描述在前**，文件名退到第二层。

    评估 §04：「课页列表使用"过课件/先问后看/先教后考"的行为描述」——
    只报文件名等于让人猜自己会经历什么。
    """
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


def _hero_resume(d: dict) -> str:
    r = d.get("resume")
    if not r:
        return ('<section class="hero"><span class="kicker">继续上次</span>'
                '<h2>还没有学习记录</h2>'
                '<p class="lead">下面挑一门课开始；学过一次之后，'
                '这里会记住你停在哪。</p>'
                '<div class="actions"><a class="btn" href="/_c">挑一门课 →</a>'
                '<a class="link" href="/_t">没有课件？走专题</a></div></section>')
    if r["kind"] == "topic":
        where = ("%s %s" % (r["unit"], r["unit_label"])).strip() or "专题首页"
        title = "%s · %s" % (ui.esc(r["course"]), ui.esc(where))
    else:
        title = "%s · %s" % (ui.esc(r["course"]),
                             "第 %d 页" % r["page"] if r["page"] else "课页")
    note = "上次%s：%s" % (r["what"], ui.esc(r["at"]))
    if r.get("lesson_title"):
        note += " · %s" % ui.esc(r["lesson_title"])
    if not r.get("anchor") and r["kind"] != "topic":
        note += " · 这条记录没有页码，只能回到课页"
    return ('<section class="hero"><span class="kicker">继续上次</span>'
            '<h2>%s</h2><p class="lead">%s</p>'
            '<div class="actions"><a class="btn" href="%s">继续学习 →</a>'
            '<a class="link" href="/_c">看看其他课程</a></div></section>'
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
                '<h2>错题 %d 条</h2><p class="lead">%s</p>'
                '<div class="actions"><a class="btn" href="/_m">去处理 →</a>'
                '<a class="link" href="/_m?f=due">只看到期的</a></div></section>'
                % (mk["n"], ui.esc(" · ".join(bits)) if bits else "在错题本里过一遍"))
    return ('<section class="hero"><span class="kicker">需要你处理</span>'
            '<h2>没有待处理的错题</h2>'
            '<p class="lead">自测时点「❌ 不会」或「🤔 不确定」的题'
            '会自动进错题本。</p>'
            '<div class="actions"><a class="btn ghost" href="/_m">打开错题本 →</a>'
            '</div></section>')


def _review_panel(d: dict, *, anki: bool | None) -> str:
    """复习出口：**错题在这里处理，间隔重复在 Anki** —— 两个系统各说各的职责。

    评估 §04：「Anki 卡片作为明确的同步/导出说明与外部去向，若未接入就说明原因，
    **绝不做无效的『立即复习』按钮**。」
    """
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
    """第一屏：继续上次 / 需要你处理 → 我的课程 → 专题学习 → 复习出口。"""
    out = [_head("工作台", "先完成眼前这一步，再决定接下来学什么。"),
           '<div class="grid2" style="margin-top:18px">',
           _hero_resume(d), _hero_todo(d), "</div>",
           '<div class="actions" style="margin-top:18px">' + selfstudy_ui.import_link()
           + '<a class="btn ghost" href="/_threads">对话记录 · 找回之前的问题</a></div>']

    out.append('<h2>📚 我的课程<span class="more">'
               '<a href="/_c">查看全部 →</a></span></h2>')
    if d["courses"]:
        out.append('<div class="grid3">%s</div>'
                   % "".join(card_html(c) for c in d["courses"]))
        # 卡片上说「见下面的准备说明」——那就真的得有那一段（评估 §03 P0-3）
        if _needs_prepare(d["courses"]):
            out.append(prepare_html())
    else:
        out.append(prepare_html())

    out.append('<h2>🧠 专题学习<span class="pill">没有课件，AI 按骨架带你学</span>'
               '<span class="more"><a href="/_t">查看全部 →</a></span></h2>')
    if d["topics"]:
        out.append('<div class="grid3">%s</div>'
                   % "".join(card_html(c) for c in d["topics"]))
    else:
        out.append('<div class="empty">还没有专题。专题 = 没有课件、按单元路线学：'
                   '读依据 → 交设计 → 接受评审。<br>'
                   '<span class="hint">建一个：在终端里跑 '
                   '<code>python run.py --course 架构设计 topic</code>。</span></div>')

    out.append(_review_panel(d, anki=anki))
    out.append(ui.footer("<span>没有缓存：每次打开都从账本现算</span>"))
    mk = d.get("mistakes") or {}
    return ui.page("工作台", "home", "".join(out), crumb="工作台",
                   engine_ok=engine_ok, engine_why=engine_why, anki=anki,
                   review_count=int(mk.get("pending") or 0) + int(mk.get("due") or 0))


def _lesson_rows(course: str, rows: list[dict]) -> str:
    """一组课页：**主要入口摆在明面**，其余收进一个 details。

    评估 §03 P1-1：「面对多份课页会难选」—— 十几行几乎一样的长标题不该铺满一屏。
    口径与老版本完全一致，只是现在**按课件分组**后再套一遍。
    """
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


def _source_html(course: str, s: dict) -> str:
    """一份课件那一块：章节名 + 页数 + 它名下的课页（多了就先折起来）。

    一章十几节课页平铺会把别的章淹掉，所以**默认折叠**：先让人看见有哪几章，
    要进哪一章再展开。只有一节课页时不套这层壳（没必要多点一次）。
    """
    head = ('📄 %s <span class="pill">%d 页课件</span>'
            % (ui.esc(s["stem"]), s["pages"]))
    direct = ('<a class="btn" href="/_study/%s/%s">过课件 · 框选问 AI · 写笔记 →</a>'
              % (_q(course), _q(s["stem"])))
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


def _loose_lessons_html(course: str, rows: list[dict]) -> str:
    """认不出属于哪份课件的课页：**收着但要说清**，绝不混进教材里（第三态）。"""
    if not rows:
        return ""
    return ('<details class="morelessons"><summary>❓ 未归类 %d 节课页'
            '（账本里找不到它们属于哪份课件）</summary>%s</details>'
            % (len(rows), _lesson_rows(course, rows)))


def _books_html(course: str, c: dict) -> str:
    """「开始学」那一节：教材 → 课件 → 课页（**四层里的后三层**）。

    判据 ../../.ai-memory/external-sources-req.md X1。用户要的是：
    点开「生物」先看见「细胞生物学导论」，点进去才是第 3/4/5 章，再往下才是小节。
    
    库内那份**不属于任何教材**的课件（手放进 source\\ 的）照旧平铺在教材之前 —— 
    没有教材就硬塞一个分组，反而会让人以为课件来源变了。
    """
    ext_by_name = {e["name"]: e for e in (c.get("ext") or [])}
    out: list[str] = []
    for s in c.get("ungrouped_sources") or []:
        out.append(_source_html(course, s))
    for b in c.get("books") or []:
        out.append('<h2>📚 %s<span class="pill">教材 · %d 份课件</span></h2>'
                   % (ui.esc(b["name"]), len(b["sources"])))
        e = ext_by_name.get(b["name"])
        # 文件夹不在要说出来：课件已在账本里、课照上，但**摄取不到新东西**了。
        if e and not e["exists"]:
            out.append('<div class="empty">⚠️ 这个教材的文件夹现在不在本机：'
                       '<code>%s</code><br>已经摄进来的课件照常能学；要再摄取新课件，'
                       '把它放回原处，或改 <code>%s</code>。</div>'
                       % (ui.esc(e["dir"]), ui.esc(extsources.CONFIG_NAME)))
        for s in b["sources"]:
            out.append(_source_html(course, s))
    out.append(_loose_lessons_html(course, c.get("loose_lessons") or []))
    return "".join(out)


def render_course(c: dict, *, engine_ok: bool | None = None) -> str:
    """一门课：**先把"我现在能做什么"放最上面**，家底统计退到最下面。

    评估 §03 P1-1：「统计应退到次级信息，卡片优先显示清晰的任务入口。」
    """
    name = c["name"]
    do, _wait = _course_do(c)
    out = ['<div class="crumbline"><a href="/">工作台</a> / '
           '<a href="/_c">我的课程</a> / %s</div>' % ui.esc(name),
           _head(name, do), '<div class="actions">' + selfstudy_ui.import_link(name)
           + '<a class="btn ghost" href="%s">对话记录</a></div>' % conversations.history_link(name)]
    mk = c.get("mistakes") or {}
    out.append('<div class="grid2" style="margin-top:18px">')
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
    if c.get("kind") == "topic" and c.get("units"):
        out.append('<a class="card" href="/_t/%s" style="display:block;color:inherit">'
                   '<h3>🧠 8 周路线</h3><p class="lead">%d 个单元 · 已交设计 %d/%d'
                   '</p></a>' % (_q(name), len(c["units"]), c.get("units_done", 0),
                                 len(c["units"])))
    out.append("</div>")

    out.append('<h2>📖 开始学</h2>')
    if c["lessons"]:
        out.append(_books_html(name, c))
    elif c.get("books") or c.get("ungrouped_sources"):
        # 课件已经摄进来了，只是还没出课页 —— 也要先把「有哪几章」摆出来，
        # 不然「所有课程」看上去还是少几章（这正是用户要的那件事）。
        out.append(_books_html(name, c))
        out.append(prepare_html(name))
    else:
        out.append(prepare_html(name))

    out.append('<h2>📊 这门课的家底</h2>')
    out.append('<div class="card"><p class="lead">%s</p>'
               '<p class="hint">这些是账本里的原始计数，不是"掌握度" —— '
               '掌握度不做百分比（评估 §04：目前没有可信的完成率口径）。</p></div>'
               % ui.esc(_course_stat(c)))
    out.append(ui.footer())
    return ui.page(name, "courses", "".join(out), crumb=name, engine_ok=engine_ok)


#: 课程列表的筛选口径（键 → 标题）。**服务端过滤**，关掉 JS 也能用。
COURSE_FILTERS = [
    {"k": "", "t": "全部课程"},
    {"k": "started", "t": "有学习记录"},
    {"k": "pending", "t": "待处理"},
]


def _course_match(c: dict, f: str) -> bool:
    if f == "started":
        return bool(c.get("last_at"))
    if f == "pending":
        mk = c.get("mistakes") or {}
        return bool(mk.get("pending") or mk.get("due")) or not _card_url(c)
    return True


def render_courses(d: dict, filt: str = "", query: str = "", *,
                   engine_ok: bool | None = None) -> str:
    """我的课程页：筛选用 URL + 服务端过滤（和错题本同一套写法）。"""
    rows = d["courses"]
    if query:
        rows = [c for c in rows if query.lower() in c["name"].lower()]
    shown = [c for c in rows if _course_match(c, filt)]
    chips = []
    for f in COURSE_FILTERS:
        n = sum(1 for c in rows if _course_match(c, f["k"]))
        qs = urllib.parse.urlencode({k: v for k, v in (("f", f["k"]), ("q", query)) if v})
        href = "/_c" + ("?" + qs if qs else "")
        cur = ' aria-current="true"' if f["k"] == filt else ""
        chips.append('<a class="chip" href="%s"%s>%s %d</a>'
                     % (href, cur, ui.esc(f["t"]), n))
    out = [_head("我的课程", "先选课程，再选「过课件 / 先问后看 / 先教后考」。"),
           '<div class="actions">' + selfstudy_ui.import_link() + '</div>',
           '<div class="chips">%s</div>' % "".join(chips)]
    if query:
        out.append('<p class="hint">搜索「%s」：命中 %d 门 · '
                   '<a href="/_c">清空</a></p>' % (ui.esc(query), len(shown)))
    if shown:
        out.append('<div class="grid3" style="margin-top:14px">%s</div>'
                   % "".join(card_html(c) for c in shown))
        if _needs_prepare(shown):
            out.append(prepare_html())
    elif rows:
        out.append('<div class="empty" style="margin-top:14px">'
                   '这个筛选下没有课程。换一个筛选，或者 <a href="/_c">看全部</a>。'
                   '</div>')
    else:
        out.append('<div style="margin-top:14px">%s</div>' % prepare_html())
    out.append(ui.footer())
    return ui.page("我的课程", "courses", "".join(out), crumb="我的课程",
                   search=True, query=query, engine_ok=engine_ok)


def render_topics(d: dict, *, engine_ok: bool | None = None) -> str:
    """专题学习页：没有课件的学习路线。"""
    out = [_head("专题学习", "没有课件的学习路线 —— 按单元读依据、交设计、接受评审。"),
           '<div class="card" style="margin-top:16px">'
           '<b>和课程有什么不同？</b> 课程以页和知识点为主；'
           '专题以「单元 → 设计 → 评审」为主。两条路共用同一本账本。</div>']
    if d["topics"]:
        out.append('<div class="grid3" style="margin-top:16px">%s</div>'
                   % "".join(card_html(c) for c in d["topics"]))
    else:
        out.append('<div class="empty" style="margin-top:16px">还没有专题。'
                   '专题 = 没有课件、按单元路线学。<br>'
                   '<span class="hint">建一个：在终端里跑 '
                   '<code>python run.py --course 架构设计 topic</code>。</span></div>')
    out.append(ui.footer())
    return ui.page("专题学习", "topics", "".join(out), crumb="专题学习",
                   engine_ok=engine_ok)
