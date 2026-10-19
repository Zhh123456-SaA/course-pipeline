# -*- coding: utf-8 -*-
"""学习工作台的测试（纯函数，离线跑）。

用户原话：「让我可以直接进入这个工作台，选择学习什么东西而不是全都要回归 DSH」。
工作台要回答三个每天都会问的问题：**上次学到哪 → 有什么可学 → 学完的在哪**。
这里盯的就是这三件事的数据对不对，以及「课程」和「专题」有没有分对。

跑法：python tests/test_workbench.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "src"))
sys.path.insert(0, HERE)
import ui  # noqa: E402
import workbench as W  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


LIB = os.path.join(tempfile.gettempdir(), "wb-test", str(os.getpid()))
shutil.rmtree(LIB, ignore_errors=True)


def _w(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _wj(path: str, obj) -> None:
    _w(path, json.dumps(obj, ensure_ascii=False))


# ---- 一门普通课程：有原件、两节课页（过课件 + 先问后看）、4 轮对话、3 张卡 ----
_wj(f"{LIB}/生物/.ledger/source.json",
    {"version": 1, "sources": {"ch": {"page_count": 132, "file": "c.pptx"}}})
_wj(f"{LIB}/生物/.ledger/pages/ch.json",
    {"pages": [{"no": 27, "text": "脂筏"}, {"no": 56, "text": "离子表"}]})
_wj(f"{LIB}/生物/.ledger/kcs.json", {"version": 1, "chapters": [
    {"id": "ch", "kcs": [{"id": "K1", "label": "细胞膜"}, {"id": "K2", "label": "脂筏"}]}]})
_wj(f"{LIB}/生物/.ledger/study.json", {"version": 1, "lessons": {
    "生物:ch:ch:survey": {"ladder": [
        {"p": 27, "tid": "m27-1_2_3_4", "q": "脂筏？", "a": "你先说成分。", "at": "2026-09-29 22:23"},
        {"p": 27, "tid": "m27-1_2_3_4", "q": "不知道", "a": "缩小一点。", "at": "2026-09-29 22:24"},
        {"p": 56, "tid": "m56-1", "q": "这表什么意思？", "a": "讲完了。", "at": "2026-10-02 23:00"},
    ]}}})
_wj(f"{LIB}/生物/.ledger/cards.json", {"version": 1, "by_id": {
    "a": {}, "b": {}, "c": {}}})
_w(f"{LIB}/生物/lessons/过课件.html",
   '<body data-mode="survey" data-lesson="生物:ch:ch:survey">')
_w(f"{LIB}/生物/lessons/第一节.html", '<body data-mode="ask-first" data-lesson="y">')

# ---- 一个专题：有知识点骨架、**没有原件**（专题的定义就是这个）----
_wj(f"{LIB}/架构设计/.ledger/kcs.json", {"version": 1, "chapters": [
    {"id": "arch", "kcs": [{"id": f"A{i}", "label": f"单元{i}"} for i in range(1, 9)]}]})

# ---- 一个空目录（应当被跳过）----
os.makedirs(f"{LIB}/没账本也没课页", exist_ok=True)

# ---------------------------------------------------------------- 1 扫库与分类

d = W.scan(LIB)
names = [c["name"] for c in d["courses"]]
check("★ 课程与专题分开了（有原件=课程；只有骨架、没原件=专题）",
      names == ["生物"] and [t["name"] for t in d["topics"]] == ["架构设计"],
      f"courses={names} topics={[t['name'] for t in d['topics']]}")
check("  空目录被跳过（不显示成空课程）", "没账本也没课页" not in names)
check("★ 课程统计取自账本：页数 / 知识点 / 对话段数 / 轮数 / 卡片",
      d["courses"][0]["pages"] == 132 and d["courses"][0]["kcs"] == 2
      and d["courses"][0]["threads"] == 2 and d["courses"][0]["turns"] == 3
      and d["courses"][0]["cards"] == 3,
      json.dumps({k: d["courses"][0][k] for k in
                  ("pages", "kcs", "threads", "turns", "cards")}, ensure_ascii=False))
check("  专题的知识点也数得出来", d["topics"][0]["kcs"] == 8)
check("  卡片总数是各课相加", d["cards"] == 3)

# ---------------------------------------------------------------- 2 继续上次

h = W.home_data(LIB)
r = h["resume"]
check("★ 「继续上次」取**账本里最近动手**的那门课/那一页",
      r and r["course"] == "生物" and r["page"] == 56 and r["at"] == "2026-10-02 23:00",
      json.dumps(r, ensure_ascii=False))
import urllib.parse as _up  # noqa: E402
check("★ 回到原课件动态阅读器，并保留原页与对话（不挑其他静态课页）",
      _up.unquote(r["url"]).startswith("/_study/生物/ch?")
      and r["url"].endswith("#p56") and "thread=m56-1" in r["url"], r["url"])
check("  没有学习记录时不硬编一个「继续」（专题还没开始学 → 没有 resume）",
      W.home_data(os.path.join(LIB, "架构设计"))["resume"] is None,
      str(W.home_data(os.path.join(LIB, "架构设计"))["resume"]))

# ---------------------------------------------------------------- 3 渲染

html = W.render_home(h)
for needle, what in (("学习工作台", "标题"), ("继续上次", "继续那一块"),
                     ("我的课程", "课程栏"), ("专题学习", "专题栏"),
                     ("复习出口", "复习栏"), ("#p56", "继续的链接"),
                     ("/_c/%E7%94%9F%E7%89%A9", "课程卡链接")):
    check(f"★ 首页有{what}", needle in html)
check("★ 首页是书架式：学科书架 + 课程书 + 进度条",
      'class="shelf"' in html and 'class="book"' in html
      and "学习痕迹 2/132 页" in html and "我的书架" in html)
check("★ 两个新入口分得开（导入课件 / AI 生成课程）",
      'href="/_import"' in html and 'href="/_generate"' in html
      and "导入课件 · 边看边问" in html and "AI 生成新课程" in html)
check("★ 课程书卡片上带 AI 对话统计（按课件管理的入口）",
      "💬 2 段对话" in html)
check("★ 没有把页数占比说成掌握度（进度旁边写明「不是掌握度」）",
      "不是掌握度" in html or "不等于掌握度" in html)

# --- P0-1：首屏每个出口都得真的点得动（老版本复习块是个静态 div）---
check("★ 复习出口是真链接（老版本写着「打开 Anki 复习」却点不动）",
      '<a class="btn ghost" href="/_m">打开错题本 →</a>' in html)
check("  四栏导航都在首屏（工作台 / 我的课程 / 专题学习 / 错题与复习）",
      all(f'href="{_h}"' in html for _k, _t, _h, _i in ui.NAV))
check("  不再有「打开 Anki 复习」这种点了没反应的按钮",
      "打开 Anki 复习" not in html)
check("  工作台写明「我们没有网页内的间隔重复」（已定：不做 SRS）",
      "不做 SRS" in html)

# --- P0-3：空状态说人话 ---
_blank = W.render_home({"courses": [], "topics": [], "cards": 0,
                        "resume": None, "mistakes": {}})
check("★ 空库不再写「把讲义拖进来就会出现在这里」（真实流程不是拖拽）",
      "拖进来就会出现" not in _blank)
check("★ 空库给的是**真的下一步**（放进 source/ + 跑哪条命令）",
      "source" in _blank and "run.py --course" in _blank, _blank[:120])
check("  没有专题时给一句人话（不是空白栏）", "还没有专题" in _blank)
_nolesson = W.render_home(
    {"courses": [dict(d["courses"][0], lessons=[])], "topics": [],
     "cards": 0, "resume": None, "mistakes": {}})
check("★ 有账本但没课页：可直接阅读，并有主动导入入口",
      "可直接过课件" in _nolesson and '/_import' in _nolesson and '/_c/' in _nolesson)

# --- P1-1：卡片第一层是行动，统计退到第二层 ---
_card = W.card_html(d["courses"][0])
check("★ 课程卡第一层写「我现在能做什么」",
      "可以继续" in _card and "第 56 页" in _card, _card[:200])
check("  统计退成最后一行（页数不再占据第一层）",
      _card.index("可以继续") < _card.index("132 页"))
_card_text = re.sub(r"<[^>]+>", "", _card)          # 只看可见文字（href 里有 %E7）
check("  课程卡里没有「掌握度百分比」（没有可信口径，不冒充）",
      "%" not in _card_text, _card_text)

check("  课程名/路径里的尖括号会被转义（不把用户的东西当 HTML 执行）",
      "&lt;x&gt;" in W.render_home(
          {"courses": [dict(d["courses"][0], name="<x>", lessons=[])], "topics": [],
           "cards": 0, "resume": None, "mistakes": {}}))

cp = W.render_course(d["courses"][0])
check("★ 课程页：行动在前 + 家底在后 + 各节课页入口 + 能回工作台",
      "开始学" in cp and "这门课的家底" in cp and "过课件" in cp
      and "先问后看" in cp and '<a href="/">工作台</a>' in cp)
check("  课页列表里过课件排最前（那是最常用的入口）",
      cp.index("过课件") < cp.index("先问后看"))
check("★ 课页入口用**行为描述**，不是只报文件名（评估 §04）",
      "翻页看原件" in cp and "先自己回忆" in cp)
check("  家底排在行动后面（统计是次级信息）",
      cp.index("开始学") < cp.index("这门课的家底"))
check("  家底那一段不出现百分比（不拿页数占比冒充掌握率）",
      "%" not in cp.split("这门课的家底")[1])

# _c / _t 两个列表页（四栏导航的落点）
_ci = W.render_courses(d, "", "", engine_ok=False)
check("★ 我的课程页有服务端筛选（链接 + ?f=，关掉 JS 也能用）",
      'href="/_c?f=pending"' in _ci and 'class="chip"' in _ci)
check("  引擎不可用时页面照样打得开（只是状态写「不可用」）",
      "AI 引擎：不可用" in _ci)
check("★ 搜索走 URL（?q=），不是前端过滤",
      'action="/_c"' in _ci and 'name="q"' in _ci)
check("  搜索真能筛：按课名过滤",
      "生物" in W.render_courses(d, "", "生物")
      and "架构设计" not in W.render_courses(d, "", "生物").split("chips")[1][:400])
_ti = W.render_topics(d)
check("★ 专题页列出专题（能进 8 周路线）", "架构设计" in _ti and "/_t/" in _ti)

# ---- 每课件：进度 + 对话（判据 §4：AI 对话按课件管理）----
_c0 = d["courses"][0]
_row = _c0["courseware"][0]
check("★ 每份课件都有独立统计（页数 / 痕迹页 / 对话段 / 轮数）",
      _row["pages"] == 132 and _row["trace_pages"] == 2
      and _row["threads"] == 2 and _row["turns"] == 3,
      json.dumps({k: _row.get(k) for k in ("pages", "trace_pages", "threads", "turns")},
                 ensure_ascii=False))
check("★ 进度是「有痕迹的页 / 总页」，不是掌握度",
      _c0["progress_pct"] == 2
      and "学习痕迹 2/132 页" in W.render_course_group(_c0, _c0["groups"][0]["name"]))
_gp = W.render_course_group(_c0, _c0["groups"][0]["name"])
_cw = W.render_courseware(_c0, _c0["groups"][0]["name"], _row["stem"])
check("★ 课程页列出课件与这门课的对话", "课件" in _gp and "AI 对话" in _gp
      and _row["url"] in _gp)
check("★ 课件页把这份课件的对话收在一起，且能回到原页",
      "这份课件的 AI 对话" in _cw and "脂筏？" in _cw
      and "/_study/%E7%94%9F%E7%89%A9/ch" in _cw)
check("★ 课件页能按关键词筛这段对话（服务端过滤）",
      "脂筏？" in W.render_courseware(_c0, _c0["groups"][0]["name"], _row["stem"],
                                     query="脂筏")
      and "没有匹配" in W.render_courseware(_c0, _c0["groups"][0]["name"], _row["stem"],
                                           query="绝对不存在的词"))


# ---------------------------------------------------------------- 3b 自动分科（物理）
# 判据 ../../.ai-memory/frontend-bookshelf-req.md §3：物理下要自动分出
# 「大学物理」和「普通物理实验」，不移动目录、不写账本。

LIBP = os.path.join(tempfile.gettempdir(), "wb-physics", str(os.getpid()))
shutil.rmtree(LIBP, ignore_errors=True)
_wj(f"{LIBP}/物理/.ledger/source.json", {"version": 1, "sources": {
    "05第五讲-动力学1_2026": {"page_count": 54, "file": "05第五讲-动力学1_2026.pdf"},
    "10第十讲 流体力学1 2026": {"page_count": 48, "file": "10第十讲 流体力学1 2026.pdf"},
    "基础物理实验数据课2026秋季(1)": {"page_count": 81, "file": "基础物理实验数据课2026秋季(1).pdf"},
}})
_wj(f"{LIBP}/物理/.ledger/kcs.json", {"version": 1, "chapters": [
    {"id": "05第五讲-动力学1_2026", "kcs": [{"id": "L1", "label": "动力学"}]},
    {"id": "基础物理实验数据课2026秋季(1)", "kcs": [{"id": "E1", "label": "有效数字"}]},
]})
_dp = W.scan(LIBP)
_phys = next((s for s in _dp["shelves"] if s["subject"] == "物理"), None)
check("★ 物理自动分出两门课程（大学物理 / 普通物理实验）",
      _phys is not None
      and [c["name"] for c in _phys["courses"]] == ["大学物理", "普通物理实验"],
      json.dumps([c["name"] for c in ((_phys or {}).get("courses") or [])],
                 ensure_ascii=False))
check("★ 课件按名字归到课程：实验 → 普通物理实验，其余 → 大学物理",
      [s["stem"] for s in next(c for c in _phys["courses"]
                               if c["name"] == "普通物理实验")["group"]["sources"]]
      == ["基础物理实验数据课2026秋季(1)"]
      and {s["stem"] for s in next(c for c in _phys["courses"]
                                   if c["name"] == "大学物理")["group"]["sources"]}
      == {"05第五讲-动力学1_2026", "10第十讲 流体力学1 2026"})
check("  自动分科不改账本、不移动目录（source.json 还在原处）",
      os.path.isfile(f"{LIBP}/物理/.ledger/source.json")
      and W.course_stats(LIBP, "物理")["groups"][0]["name"] == "大学物理")
check("  物理书架进首页；课程书链到课程页",
      "/_c/%E7%89%A9%E7%90%86/%E5%A4%A7%E5%AD%A6%E7%89%A9%E7%90%86"
      in W.render_home(_dp))
shutil.rmtree(LIBP, ignore_errors=True)


# ---------------------------------------------------------------- 4 五类动手事件（P0-2）

# 评估 §03 P0-2：老实现只遍历 ladder（提问），"只框选 / 只自评 / 只交设计"
# 的动手不会刷新首页「上次」。这里每门课只留**一种**事件，逐类验。
LIB2 = os.path.join(tempfile.gettempdir(), "wb-events", str(os.getpid()))
shutil.rmtree(LIB2, ignore_errors=True)
_wj(f"{LIB2}/标记课/.ledger/study.json", {"version": 1, "lessons": {
    "标记课:s:s:survey": {"marks": [{"p": 9, "r": [1, 2, 3, 4],
                                     "at": "2026-10-01 10:00"}]}}})
_wj(f"{LIB2}/自评课/.ledger/study.json", {"version": 1, "lessons": {
    "自评课:s:s:survey": {"grade_log": [{"q": "C1#0", "to": "ok",
                                         "at": "2026-10-02 10:00"}]}}})
_wj(f"{LIB2}/设计课/.ledger/study.json", {"version": 1, "lessons": {
    "设计课:W1:W1:topic": {"last_form_at": "2026-10-03 10:00"}}})
_wj(f"{LIB2}/作答课/.ledger/study.json", {"version": 1, "lessons": {
    "作答课:s:s:ask-first": {"last_answer_at": "2026-10-04 10:00"}}})
_wj(f"{LIB2}/提问课/.ledger/study.json", {"version": 1, "lessons": {
    "提问课:s:s:survey": {"ladder": [{"p": 3, "q": "?", "a": "。",
                                      "at": "2026-10-05 10:00"}]}}})
for _c in os.listdir(LIB2):
    _w(f"{LIB2}/{_c}/lessons/过课件.html", '<body data-mode="survey" data-lesson="x">')
check("★ 五类动手事件都读得出来（标记 / 自评 / 交设计 / 作答 / 提问）",
      sorted({e["kind"] for e in W._events_of(f"{LIB2}/标记课")}) == ["mark"]
      and sorted({e["kind"] for e in W._events_of(f"{LIB2}/自评课")}) == ["grade"]
      and sorted({e["kind"] for e in W._events_of(f"{LIB2}/设计课")}) == ["design"]
      and sorted({e["kind"] for e in W._events_of(f"{LIB2}/作答课")}) == ["answer"]
      and sorted({e["kind"] for e in W._events_of(f"{LIB2}/提问课")}) == ["ask"])
check("★ 只框选也刷新「上次」（老实现这里读不到）",
      W.course_stats(LIB2, "标记课")["last_kind"] == "mark"
      and W.course_stats(LIB2, "标记课")["last_page"] == 9)
check("  只交设计也刷新（专题的「交设计」不再隐形）",
      W.course_stats(LIB2, "设计课")["last_kind"] == "design")
_h2 = W.home_data(LIB2)
check("★ 「继续上次」取五类事件里最新的那条（这里是最新的提问课）",
      _h2["resume"] and _h2["resume"]["course"] == "提问课"
      and _h2["resume"]["page"] == 3, json.dumps(_h2["resume"], ensure_ascii=False))
check("  首页写明**是哪种**动手（不再笼统说「上次动手」）",
      "第 3 页问了 AI" in W.render_home(_h2))
check("  自评没有页码 → 不硬编 #p 锚点",
      "#p" not in W._resume_of(W.course_stats(LIB2, "自评课"))["url"])
_bad = dict(W.course_stats(LIB2, "提问课"))
_bad.update(last_page=99, lessons=[])
check("★ 落点认不出（页对不上任何课页）→ 退回课程页，不给点进去 404 的链接",
      W._resume_of(_bad)["url"] == "/_c/%E6%8F%90%E9%97%AE%E8%AF%BE",
      W._resume_of(_bad)["url"])
_tp = {"name": "某专题", "kind": "topic", "units": [], "last_page": 7,
       "last_at": "2026-10-05 10:00", "last_kind": "ask", "turns": 1,
       "lessons": []}
check("★ 专题认不出第几周 → 退回专题首页（不给空标题的「继续上次」）",
      W._resume_of(_tp)["url"] == "/_t/%E6%9F%90%E4%B8%93%E9%A2%98",
      W._resume_of(_tp)["url"])
shutil.rmtree(LIB2, ignore_errors=True)

# ---------------------------------------------------------------- 5 极端情况

check("  空库不炸", "工作台" in W.render_home(W.home_data(LIB + "-不存在")))
_w(f"{LIB}/坏账本/.ledger/kcs.json", "{ 这不是 json")          # 语法坏的
_wj(f"{LIB}/坏账本2/.ledger/kcs.json", ["不是对象"])            # 合法 JSON 但不是对象
check("★ 坏账本不炸（工作台不能因为一门课的数据烂掉就打不开）",
      isinstance(W.scan(LIB), dict))
check("  合法但**不是对象**的账本也当「没有」处理",
      W._load(f"{LIB}/坏账本2/.ledger/kcs.json") == {})
_w(f"{LIB}/坏账本2/.ledger/study.json", "{ 也不是 json")
check("  烂 study.json 不影响五类事件的读取（软读，当没有）",
      W._events_of(f"{LIB}/坏账本2") == [])

shutil.rmtree(LIB, ignore_errors=True)

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)

