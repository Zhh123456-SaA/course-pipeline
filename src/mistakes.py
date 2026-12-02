# -*- coding: utf-8 -*-
"""错题本 —— 「我上次错在哪」这本书。

判据：`../../.ai-memory/mistakes-req.md`（用户裁决 **A+B 档**：自评 ❌/🤔 自动进 +
允许手工新建；复做**只做到期提醒**，真正的排期交给 Anki；笔记与卡片两边都要）。

## 为什么这一层必须长在账本里

「哪道题我不会」其实**已经在账本里**了 —— 页面上的三档自评
（`lesson_html._question` 的三个按钮）会写进 `study.json` 的 `lessons[].grades`。
问题是它**散着**：一节一份、按时间平铺，看不出"我现在欠着几道题、哪几道到期了"。
所以这里做的是**跨讲次的一本书**：`.ledger/mistakes.json`（跟 `cards.json` 同级）。

从 good-learning 抄的是 **schema 与两条硬规矩**，不是它的文件流转（它是"文件夹 +
LaTeX PDF 当主交付"，我们这边**账本是唯一真相源**）：

1. **模拟作答必须标"模拟"**，不写入真实进度 → `sim` 字段（出卡时进 `模拟` 标签、
   不进常规牌组）；
2. **未收到反馈时保持"待验证"，不擅自标完成** → `mastery` **不存**，由
   `review_log` 现推（`待验证` / `已订正` / `已复做做对`）—— 存了就会漂。

## 形状（判据 Q2）+ 三处本实现补的字段

Q2 的字段一个不少：`id / src_kind / lesson / page / qid / stem / mine / shots /
step_wrong / cause_kind / cause / fix / redo_stem / redo_answer / review_at /
review_log / sim / at / updated_at`。另外三个是别的条款要的事实、藏不住：

- `origin`：Q4 要求手工条目能写**出处**（"真题 2024 第 3 题"），Q2 那份形状里没地方放；
- `grade`：Q3 的「`mid` 默认也进、但标**待确认**」得记下它是从哪一档进来的；
- `confirmed`：待确认是**用户的决定**，不是能推出来的状态（硬推就成了"存状态"）。

## 幂等（铁律 3）

身份 `id` 只由源数据决定（Q1）：自评来的 `q:<lesson>#<qid>`（同一题反复点 ❌
永远同一条），手工新建的 `m:<sha1(lesson|题干)[:12]>`（内容寻址）。
**同 id 重复写入 = 更新不是追加**；内容真没变就**不写盘**（跑两遍字节一致）。

## 边界

- **不调模型**：自动进来的题干从 `kcs.json` 的 `self_test` 里取（页面上的题号就是
  `<知识点id>#<第几题>`），取不到就**留空**并在检查里标「题干待补」——不编假的。
- **不建 SRS**（Q9）：`review_at` 只是提醒日期，什么时候考由 Anki 定。
- 判不了的（"这个错因对不对"）**老实标 `unknown`**，交给 AI 评审 —— 与
  `src/reconcile.py` 同一套写法：**事实交给程序，思考交给 AI**。
"""
from __future__ import annotations

import datetime
import hashlib
import os

import kcs
import study
from ledger import atomic_write_json, backup_file, load_json

LEDGER = "mistakes.json"

#: 手工条目的落点（Q4：手工条目允许没有任何 lesson 关联）
MANUAL_LESSON = "@manual"

#: 错因分类（Q2）。错因必须落到一类上，否则「错因」是形容词不是诊断。
CAUSE_KINDS = ("概念", "方法", "计算", "审题", "记忆", "时间管理")

#: 复做结果三态（Q2 的 `review_log[].result`）
RESULTS = ("solo_ok", "fixed_ok", "fail")
RESULT_LABEL = {"solo_ok": "独立做对", "fixed_ok": "订正后做对", "fail": "还是没做对"}

#: 一格里最多留多少字（防手滑把整篇文章贴进一格）
MAX_TEXT = 4000
MAX_CELL = 400
MAX_SHOTS = 20
#: 复做日志的上限。**从头留**（不是从尾）：掌握状态由最早的 solo_ok 决定，
#: 裁掉它就等于把"已经做对过"这件事抹了。
MAX_LOG = 200

#: 页面上能改的字段。**不含** id / src_kind / at —— 身份与录入时间是事实，
#: 编辑器改了它就不是同一道题了。
EDITABLE = ("lesson", "page", "qid", "stem", "origin", "mine", "shots",
            "step_wrong", "cause_kind", "cause", "fix", "redo_stem",
            "redo_answer", "review_at", "sim", "confirmed")

#: 「无具体步骤」的错步写法（Q6：只写"粗心"这类话 → 提示要落到哪一步）
_COARSE = ("粗心", "马虎", "不小心", "没看清", "看错", "没注意", "大意",
           "手滑", "不认真", "状态不好", "算错")
#: 落到了具体步骤的字样（有这些就**不**算"无步骤"，哪怕它很短）
_STEP_HINTS = ("步", "行", "式", "符号", "单位", "条件", "第", "公式",
               "定义", "结论", "题干", "图", "表")


# ---------------------------------------------------------------- 账本

def ledger_path(root: str) -> str:
    """错题账本的位置：`<课程>/.ledger/mistakes.json`（Q1：课程级，跨讲次）。"""
    return os.path.join(root, ".ledger", LEDGER)


def load_mistakes(root: str) -> dict:
    d = load_json(ledger_path(root), None)
    if not isinstance(d, dict) or not isinstance(d.get("by_id"), dict):
        return {"version": 1, "by_id": {}}
    d.setdefault("by_id", {})
    return d


def save_mistakes(root: str, data: dict) -> None:
    data["version"] = 1
    atomic_write_json(ledger_path(root), data)


def _load_soft(root: str) -> dict:
    """**读页面**用的那份读取：坏账本一律当"没有"。

    为什么与 `load_mistakes` 分开：账本自己损坏时写路径**必须大声报错**
    （见 `ledger.load_json`），但工作台首页/错题本页不能因为一份烂 JSON 就打不开
    —— 与 `workbench._load` 同一个决定（实测踩过：合法 JSON 但不是对象 → 整页 500）。
    """
    try:
        return load_mistakes(root)
    except (OSError, ValueError):
        return {"version": 1, "by_id": {}}


def _roots(root: str) -> list[str]:
    """把 `root` 解析成「真有错题账本的那些目录」。

    与 `study._study_roots` 同一套写法、同一个理由：实测踩到过"读回来是空的" ——
    服务端没传 course 时把**库根**当成了课程目录。这里课程目录与库根两种都吃。
    """
    if os.path.isfile(ledger_path(root)):
        return [root]
    out: list[str] = []
    if os.path.isdir(root):
        for c in sorted(os.listdir(root)):
            d = os.path.join(root, c)
            if os.path.isdir(d) and os.path.isfile(ledger_path(d)):
                out.append(d)
    return out


# ---------------------------------------------------------------- 身份

def id_self(lesson: str, qid: str) -> str:
    """自评来的那条错题的身份：`q:<lesson>#<qid>`（Q1）。

    只由源数据决定 → 同一题反复点 ❌/🤔 永远是同一条，重跑不会翻倍。
    """
    return f"q:{(lesson or '').strip()}#{(qid or '').strip()}"


def id_manual(lesson: str, stem: str) -> str:
    """手工新建的错题的身份：`m:<sha1(lesson|题干)[:12]>`（Q1，内容寻址）。

    为什么用题干算哈希而不是给个流水号：流水号要靠"本子里现在有几条"推，
    删一条就可能撞号；内容寻址天然幂等（同一道题录两遍还是一条）。
    """
    key = f"{(lesson or '').strip()}|{(stem or '').strip()}"
    return "m:" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- 形状

def _s(v: object, n: int = MAX_TEXT) -> str:
    return str(v if v is not None else "").strip()[:n]


def _int(v: object) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _date(v: object) -> str:
    """只留 `YYYY-MM-DD`（复做日期是**日期**，不是时刻）。"""
    s = _s(v, 32)
    return s[:10] if len(s) >= 10 else ""


def normalize(rec: object) -> dict:
    """把页面/账本里来的东西洗成**固定的形状**（账本里不许长野字段）。

    与 `reconcile.normalize` 同一套规矩：不认的键一律丢掉、每格截断、
    坏值退回默认。**只认形状，不猜语义** —— 语义在 `check()` 里判。
    """
    src = rec if isinstance(rec, dict) else {}
    ck = _s(src.get("cause_kind"), 16)
    grade = _s(src.get("grade"), 8)
    log: list[dict] = []
    for x in (src.get("review_log") or [])[:MAX_LOG]:
        if not isinstance(x, dict):
            continue
        r = _s(x.get("result"), 16)
        if r in RESULTS:
            log.append({"at": _s(x.get("at"), 32), "result": r})
    shots = [_s(x, 64) for x in (src.get("shots") or []) if _s(x, 64)][:MAX_SHOTS]
    return {
        "id": _s(src.get("id"), 200),
        "src_kind": "manual" if _s(src.get("src_kind"), 16) == "manual" else "self",
        "lesson": _s(src.get("lesson"), 200),
        "page": _int(src.get("page")),
        "qid": _s(src.get("qid"), 200),
        "stem": _s(src.get("stem")),
        "origin": _s(src.get("origin"), MAX_CELL),
        "mine": _s(src.get("mine")),
        "shots": shots,
        "step_wrong": _s(src.get("step_wrong"), MAX_CELL),
        "cause_kind": ck if ck in CAUSE_KINDS else "",
        "cause": _s(src.get("cause")),
        "fix": _s(src.get("fix")),
        "redo_stem": _s(src.get("redo_stem"), MAX_CELL),
        "redo_answer": _s(src.get("redo_answer")),
        "review_at": _date(src.get("review_at")),
        "review_log": log,
        "sim": bool(src.get("sim")),
        "grade": grade if grade in ("no", "mid") else "",
        "confirmed": bool(src.get("confirmed")),
        "at": _s(src.get("at"), 32),
        "updated_at": _s(src.get("updated_at"), 32),
    }


# ---------------------------------------------------------------- 派生（不存）

def mastery_of(rec: dict) -> str:
    """掌握状态 —— **由 `review_log` 现推，绝不存**（Q2：存了就会漂）。

    - 有 `solo_ok`（独立做对）→ 「已复做做对」；
    - 否则订正写全了 → 「已订正」；
    - 都没有 → 「待验证」（硬规矩②：没收到反馈就不擅自标完成）。

    「fix 为空不许标已订正」这条**不用另判**：订正的判据就是 fix 本身。
    """
    for x in (rec.get("review_log") or []):
        if isinstance(x, dict) and x.get("result") == "solo_ok":
            return "已复做做对"
    if _s(rec.get("fix"), MAX_CELL):
        return "已订正"
    return "待验证"


def state_of(rec: dict) -> str:
    """页面上要显示的那个状态：**待确认**优先，其余就是掌握状态。

    Q3：`mid`（不确定）默认也进本子，但那是"我拿不准是不是真不会"，
    得由他在页面上确认或删掉 —— 所以先待在「待确认」里。
    """
    if rec.get("src_kind") == "self" and rec.get("grade") == "mid" \
            and not rec.get("confirmed"):
        return "待确认"
    return mastery_of(rec)


def is_due(rec: dict, today: str = "") -> bool:
    """到期了没有（Q5：这是**提醒**，不是调度）。

    已经「已复做做对」的条目不再报到期 —— 否则本子上会永远躺着一条催他的记录。
    """
    r = _date(rec.get("review_at"))
    if not r:
        return False
    if mastery_of(rec) == "已复做做对":
        return False
    return r <= (today or _today())


def _item(rule: str, subject: str, status: str, expect: str, got: str,
          note: str = "") -> dict:
    return {"rule": rule, "subject": subject, "status": status,
            "expect": expect, "got": got, "note": note}


def _coarse_step(text: str) -> bool:
    """错步是不是"只写了粗心这类话"（Q6：那种话没落到步骤上，等于没写）。"""
    t = _s(text, MAX_CELL)
    if not t:
        return False
    if any(h in t for h in _STEP_HINTS):
        return False
    return any(w in t for w in _COARSE)


def check(rec: dict) -> list[dict]:
    """一条错题的确定性检查（Q6，**不调模型**），写法与 `reconcile.check_*` 一致。

    三种结果，没有第四种：`ok` / `bad` / `unknown`。
    「错因判断得对不对」永远是 `unknown` —— 假 ✓ 比没有检查更坏。
    """
    out: list[dict] = []

    stem = _s(rec.get("stem"))
    out.append(_item("M1", "题干", "ok" if stem else "bad",
                     "这道题问的是什么",
                     stem[:60] if stem else "（空）",
                     "" if stem else "题干待补：自测题里取不到，请自己补一句"))

    step = _s(rec.get("step_wrong"), MAX_CELL)
    if not step:
        out.append(_item("M2", "错步", "bad", "具体错在哪一步",
                         "（空）", "只写「错了」没有用 —— 要落到哪一步"))
    elif _coarse_step(step):
        out.append(_item("M2", "错步", "bad", "具体错在哪一步",
                         step[:60],
                         "「粗心 / 看错」这类话没落到步骤上 —— 要落到哪一步"))
    else:
        out.append(_item("M2", "错步", "ok", "具体错在哪一步", step[:60]))

    cause = _s(rec.get("cause"))
    out.append(_item("M3", "错因", "ok" if cause else "bad",
                     "错因要看得出依据（**不臆造**）",
                     cause[:60] if cause else "（空）",
                     "" if cause else "错因待定位：想清楚是概念没懂还是算错了"))

    if cause and not _s(rec.get("cause_kind"), 16):
        out.append(_item("M4", "错因分类", "bad",
                         "归类到 " + " / ".join(CAUSE_KINDS),
                         "（空）", "归了类才能看出「我总在哪儿栽」"))
    elif cause:
        out.append(_item("M4", "错因分类", "ok", "归类到 " + " / ".join(CAUSE_KINDS),
                         str(rec.get("cause_kind"))))

    fix = _s(rec.get("fix"))
    out.append(_item("M5", "订正", "ok" if fix else "bad",
                     "正确第一步 + 完整订正（写全了才算已订正）",
                     fix[:60] if fix else "（空）",
                     "" if fix else "没有订正 → 不许标「已订正」"))

    out.append(_item("M6", "错因判断得对不对", "unknown",
                     "这个错因是不是真的原因",
                     "判不了（这是判断题）",
                     "这一格交给 AI 评审追问 —— 程序不冒充判分"))
    return out


def is_pending(rec: dict) -> bool:
    """要不要补东西（Q7 的「待补」筛选）：上面那些检查里还有 ✗。"""
    return any(x["status"] == "bad" for x in check(rec))


def decorate(rec: dict, today: str = "") -> dict:
    """读出去的时候带上现推的派生字段（**不落账本**）。"""
    out = dict(rec)
    out["mastery"] = mastery_of(rec)
    out["state"] = state_of(rec)
    out["due"] = is_due(rec, today)
    out["pending"] = is_pending(rec)
    out["checks"] = check(rec)
    return out


# ---------------------------------------------------------------- 读

def list_of(root: str, lesson: str = "", today: str = "") -> list[dict]:
    """取出错题（给了 `lesson` 就只取那一段）。`root` 课程目录或库根都行。

    排序：先按讲次、再按页、最后按录入时间 —— 读起来就是"这本书"的顺序。
    """
    out: list[dict] = []
    for r in _roots(root):
        for _k, v in (_load_soft(r).get("by_id") or {}).items():
            if not isinstance(v, dict):
                continue
            rec = normalize(v)
            if rec["id"] and not rec["lesson"]:
                rec["lesson"] = MANUAL_LESSON
            if lesson and rec["lesson"] != lesson:
                continue
            out.append(decorate(rec, today))
    out.sort(key=lambda x: (x.get("lesson") or "", int(x.get("page") or 0),
                            x.get("at") or "", x.get("id") or ""))
    return out


def by_lesson(root: str, today: str = "") -> dict[str, list[dict]]:
    """按 lesson id 分组 —— 课页要「本节那几条」，生成时一次性取好。

    为什么不让调用方自己拼 lesson id：那个形状（`<课程>:<stem>:<部分>:<课型>`）
    已经写在 `lesson_html.build_lesson` 一处，这里再拼一遍就是两处漂。
    """
    out: dict[str, list[dict]] = {}
    for r in list_of(root, "", today):
        out.setdefault(r.get("lesson") or MANUAL_LESSON, []).append(r)
    return out


def counts(root: str, today: str = "", lesson: str = "") -> dict:
    """一眼看得懂的四个数（工作台首页/总表页/命令行都用它）。"""
    rows = list_of(root, lesson, today)
    return {
        "n": len(rows),
        "pending": sum(1 for r in rows if r["pending"]),
        "due": sum(1 for r in rows if r["due"]),
        "wait_confirm": sum(1 for r in rows if r["state"] == "待确认"),
        "mastered": sum(1 for r in rows if r["mastery"] == "已复做做对"),
    }


def summary(root: str) -> list[str]:
    """给 `run.py mistakes` 与 `check` 用：一眼看出欠着几道、哪几道到期。"""
    rows = list_of(root)
    if not rows:
        return ["错题本：还没有 —— 在课里点某题的「❌ 不会」会自动进来，"
                "也可以在 /_m/<课程> 手工新建一条"]
    c = counts(root)
    out = [f"错题本：{c['n']} 条（待确认 {c['wait_confirm']} · 待补 {c['pending']} · "
           f"到期 {c['due']} · 已复做做对 {c['mastered']}）"]
    by_lesson: dict[str, list[dict]] = {}
    for r in rows:
        by_lesson.setdefault(r["lesson"] or MANUAL_LESSON, []).append(r)
    for ls, rs in sorted(by_lesson.items()):
        pend = sum(1 for x in rs if x["pending"])
        out.append(f"  {ls}：{len(rs)} 条" + (f"（待补 {pend}）" if pend else ""))
    due = [r for r in rows if r["due"]]
    if due:
        out.append("  ⏰ 到期：" + "、".join(_brief(r) for r in due[:5]))
    return out


def _brief(rec: dict, n: int = 24) -> str:
    s = _s(rec.get("stem"), MAX_CELL) or "（题干待补）"
    s = s.replace("\n", " ")
    return s[:n] + ("…" if len(s) > n else "")


# ---------------------------------------------------------------- 写

def _same(a: dict, b: dict) -> bool:
    """两条记录内容是否一样（**忽略 updated_at**）。"""
    return ({k: v for k, v in a.items() if k != "updated_at"}
            == {k: v for k, v in b.items() if k != "updated_at"})


def _write_if_changed(root: str, mid: str, new: dict, old: dict | None) -> bool:
    """真变了才写盘（铁律 3：同样的输入跑两遍，产物字节一致）。"""
    if old is not None and _same(normalize(old), new):
        return False
    doc = load_mistakes(root)
    doc.setdefault("by_id", {})[mid] = new
    save_mistakes(root, doc)
    return True


def from_source(root: str, lesson: str, qid: str) -> dict:
    """从**已有账本**里取题干与页号（Q3：题干尽量从已有 kcs/qa 取）。**不调模型**。

    题面本来就在 `kcs.json` 的 `self_test` 里：页面上的题号就是
    `<知识点 id>#<第几题>`（见 `lesson_html._kc_section`）。取不到就返回空 ——
    留空会在检查里被标成「题干待补」，比编一句假的强。
    """
    if lesson.endswith(":aidd:pack"):
        import coursepack
        from pathlib import Path
        title, uid = lesson.split(":")[:2]
        pack = coursepack.load(str(Path(root).parent), title)
        pool = (pack["diagnostic"]["items"] if uid == "diagnostic" else
                coursepack.questions(coursepack.unit_of(pack, uid)))
        return next(({"stem": q["stem"], "page": 0} for q in pool if q["id"] == qid), {})
    kcid, _sep, idx = (qid or "").rpartition("#")
    if not kcid:
        return {}
    data = kcs.load_kcs(root)
    chapters = list(data.get("chapters") or [])
    stem = study.stem_of(lesson)
    picked = [c for c in chapters if c.get("id") == stem] or chapters
    for ch in picked:
        for k in ch.get("kcs") or []:
            if str(k.get("id") or "") != kcid:
                continue
            qs = list(k.get("self_test") or [])
            n = int(idx) if idx.isdigit() else -1
            return {"stem": str(qs[n]) if 0 <= n < len(qs) else "",
                    "page": _int(k.get("page"))}
    return {}


def auto_from_grade(root: str, lesson: str, qid: str, grade: str,
                    at: str = "") -> dict:
    """**A 档入口**（Q3）：自评点 ❌/🤔 时同时落一条错题骨架。**不调模型**。

    三条边界（都是刻意的）：

    - 只收 `no` / `mid`：点 ✅ 不动错题本 —— **不擅自删**他本子里的东西，
      真录错了由他在页面上删（Q3 的原话就是"确认或删掉"）；
    - **只补空、不覆盖**：题干/页号只在这两格还空的时候填。他可能自己改过题面，
      重跑一次 `kcs` 就把它盖掉是最坏的（本项目反复踩过"生成覆盖手写"）；
    - 内容没变就**不写盘**（`updated_at` 是唯一会被它动的东西，而那条不该动）。
    """
    grade = _s(grade, 8)
    if grade not in ("no", "mid"):
        return {"ok": True, "skipped": True, "created": False,
                "why": "只有「❌ 不会 / 🤔 不确定」才进错题本"}
    lesson = _s(lesson, 200)
    qid = _s(qid, 200)
    if not lesson or not qid:
        return {"ok": False, "msg": "缺 lesson 或 qid"}

    mid = id_self(lesson, qid)
    old = load_mistakes(root).get("by_id", {}).get(mid)
    src = from_source(root, lesson, qid)
    now = _now()
    if old is None:
        base = normalize({
            "id": mid, "src_kind": "self", "lesson": lesson, "qid": qid,
            "page": src.get("page") or 0, "stem": src.get("stem") or "",
            "grade": grade,
            # ❌ 是他自己点的"我不会"（已经算确认过）；🤔 只是拿不准（Q3：待确认）
            "confirmed": grade == "no",
            "at": _s(at, 32) or now,
            # Q5：默认复做日期 = 录入 + 1 天（提醒，不是调度）
            "review_at": _plus_days(_today(), 1),
        })
    else:
        base = normalize(old)
        base["grade"] = grade
        if grade == "no":
            base["confirmed"] = True
        if not _s(base.get("stem")) and _s(src.get("stem")):
            base["stem"] = _s(src.get("stem"))
        if not _int(base.get("page")) and _int(src.get("page")):
            base["page"] = _int(src.get("page"))
        if not _date(base.get("review_at")):
            base["review_at"] = _plus_days(_today(), 1)
    base["updated_at"] = now
    changed = _write_if_changed(root, mid, base, old)
    return {"ok": True, "id": mid, "created": old is None, "changed": changed,
            "state": state_of(base), "stem": base.get("stem") or ""}


def add_manual(root: str, fields: dict, at: str = "") -> dict:
    """**B 档入口**（Q4）：手工新建一条（书上的题 / 真题都能录）。

    身份是**内容寻址**的（`id_manual`）：同一道题录两遍还是一条，
    但页面回传 `id` 时一律按 id 处理（改了题面仍是同一条，不新开一条）。
    """
    src = fields if isinstance(fields, dict) else {}
    stem = _s(src.get("stem"), MAX_CELL)
    if not stem:
        return {"ok": False, "msg": "题面不能空 —— 没题面就没法复做"}
    lesson = _s(src.get("lesson"), 200) or MANUAL_LESSON
    mid = _s(src.get("id"), 200) or id_manual(lesson, stem)
    old = load_mistakes(root).get("by_id", {}).get(mid)
    now = _now()
    rec = normalize(old) if old else normalize({
        "id": mid, "src_kind": "manual", "lesson": lesson, "stem": stem,
        "confirmed": True, "at": _s(at, 32) or now,
        "review_at": _plus_days(_today(), 1),
    })
    rec["id"] = mid
    rec["src_kind"] = "manual"
    # 手工条目的 at 不做成"从源算出来"的：它没有源，就是第一次录进来的时间
    rec["at"] = _s(rec.get("at"), 32) or now
    for k in EDITABLE:
        if k in src:
            rec[k] = src[k]
    rec = normalize(rec)
    if not _date(rec.get("review_at")):
        rec["review_at"] = _plus_days(_today(), 1)
    rec["updated_at"] = now
    changed = _write_if_changed(root, mid, rec, old)
    return {"ok": True, "id": mid, "created": old is None, "changed": changed,
            "state": state_of(rec), "record": decorate(rec)}


def update_one(root: str, mid: str, patch: dict, at: str = "") -> dict:
    """改一条错题（页面上展开编辑 / 记一次复做结果）。**已订正的不许被清空**。

    `patch` 里能带 `review_result`（`solo_ok`/`fixed_ok`/`fail`）——
    它是**追加一条复做日志**，不是覆盖字段（复做历史是记录，不是状态）。
    """
    mid = _s(mid, 200)
    if not mid:
        return {"ok": False, "msg": "缺 id"}
    src = patch if isinstance(patch, dict) else {}
    for r in _roots(root):
        doc = load_mistakes(r)
        old = (doc.get("by_id") or {}).get(mid)
        if not isinstance(old, dict):
            continue
        rec = normalize(old)
        for k in EDITABLE:
            if k in src:
                rec[k] = src[k]
        rr = _s(src.get("review_result"), 16)
        if rr in RESULTS:
            now = at or _now()
            log = list(rec.get("review_log") or [])
            last = log[-1] if log else {}
            # 同一分钟里点两下同一个结果，不该记成两次复做
            if not (last.get("result") == rr and last.get("at") == now):
                log.append({"at": now, "result": rr})
            rec["review_log"] = log[:MAX_LOG]
        rec = normalize(rec)
        rec["id"] = mid
        rec["at"] = _s(old.get("at"), 32) or rec.get("at")   # 录入时间不许改
        rec["updated_at"] = at or _now()
        changed = _write_if_changed(r, mid, rec, old)
        return {"ok": True, "id": mid, "changed": changed,
                "state": state_of(rec), "record": decorate(rec)}
    return {"ok": False, "msg": f"没有这条错题：{mid}"}


def delete_one(root: str, mid: str) -> dict:
    """删掉一条错题。**删之前先备份账本**（账本是唯一真相源，删错了没法重建）。"""
    mid = _s(mid, 200)
    if not mid:
        return {"ok": False, "msg": "缺 id"}
    for r in _roots(root):
        doc = load_mistakes(r)
        if mid not in (doc.get("by_id") or {}):
            continue
        backup_file(ledger_path(r))
        del doc["by_id"][mid]
        save_mistakes(r, doc)
        return {"ok": True, "id": mid, "removed": 1,
                "course": os.path.basename(os.path.abspath(r))}
    return {"ok": False, "msg": f"没有这条错题：{mid}"}


# ---------------------------------------------------------------- 时间

def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def _today() -> str:
    return datetime.date.today().strftime("%Y-%m-%d")


def _plus_days(day: str, n: int) -> str:
    """`YYYY-MM-DD` + N 天。解析不了就退回今天 + N（不让一条坏日期炸整轮）。"""
    try:
        d = datetime.datetime.strptime(day, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        d = datetime.date.today()
    return (d + datetime.timedelta(days=n)).strftime("%Y-%m-%d")
