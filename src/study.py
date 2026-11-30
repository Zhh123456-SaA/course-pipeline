# -*- coding: utf-8 -*-
"""学习记录 —— 把 HTML 课里的自评、作答、追问、手写解答**收进账本**。

## 为什么必须有这一块

HTML 课里那些交互（三档自评、贴手写解答、框选提问）现在**只活在浏览器的
localStorage 里**。而「账本是唯一真相源」是本项目的铁律之一 ——
一个把学习记录存在浏览器里、导出后无人认领的系统，等于没有记录。

具体缺了什么叫：

1. **掌握度数据**。用户砍掉了「今日学习清单」，根因就是系统压根不知道他学过什么；
   Q17 的结论是"先攒数据"，而数据现在攒在浏览器里。
2. **手写解答**（L2「AI 读你的推导」的输入）。图不落进账本，AI 就读不到。
3. **重复导入的去重**。用户原话：「更新很烦，之前所有内容均重复」——
   每次导出都带全部内容，不做内容哈希去重就会越导越乱。

## 设计

- 账本：`<课程>/.ledger/study.json`（结构化记录）
- 图：`<课程>/study/shots/<sha1>.jpg`（可重建的附件层，与 assets/ 同级）
- 去重：图按**内容 sha1**命名，同一张图重复导入只留一份；
  自评只记**变化**（`grade_log`），所以"什么时候从 ❌ 变成 ✅"是可查的。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import math
import re

from ledger import atomic_write_json, content_hash, load_json


def study_ledger_path(library_root: str) -> str:
    return os.path.join(library_root, ".ledger", "study.json")


def shots_dir(library_root: str) -> str:
    return os.path.join(library_root, "study", "shots")


def load_study(library_root: str) -> dict:
    d = load_json(study_ledger_path(library_root), None)
    if not isinstance(d, dict) or "lessons" not in d:
        return {"version": 1, "lessons": {}}
    d.setdefault("lessons", {})
    return d


def save_study(library_root: str, data: dict) -> None:
    """整份覆盖写。

    ⚠️ **不要拿过期的内存副本调它。** `merge_file` / `import_export` 是自己
    `load → 改 → save` 的；它们跑完之后，你手上那份 `data` 就是过期的，
    再 `save_study` 会把期间的写入**整段抹掉**（实测踩到：测试里拿旧副本写，
    把先前合并进去的两节覆盖没了）。
    要改账本，要么用 `merge_file`，要么先 `load_study` 拿最新的再改。
    """
    data["version"] = 1
    atomic_write_json(study_ledger_path(library_root), data)


# ---------------------------------------------------------------- 图

_DATA_URL = re.compile(r"^data:image/[a-z+]+;base64,", re.I)


def decode_shot(data_url: str) -> bytes | None:
    """把 `data:image/jpeg;base64,...` 解成字节。坏数据返回 None（不炸整轮）。

    为什么是 None 而不是抛错：导出的 JSON 是浏览器生成的，
    一张图坏掉不该让整批学习记录都进不来。
    """
    if not data_url or not isinstance(data_url, str):
        return None
    s = _DATA_URL.sub("", data_url.strip())
    try:
        return base64.b64decode(s, validate=False)
    except (binascii.Error, ValueError):
        return None


def save_shot(library_root: str, raw: bytes) -> tuple[str, bool]:
    """按内容 sha1 存图。返回 (sha1, 是否新写入)。

    ★ 内容寻址是**去重的关键**：用户每次导出都带全部图，
    同一张重复导入时 sha1 一样，直接命中已有文件，不重复写。
    """
    h = hashlib.sha1(raw).hexdigest()
    d = shots_dir(library_root)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, h + ".jpg")
    if os.path.exists(p):
        return h, False
    # 用二进制原子写（atomic_write_text 是给文本用的）
    tmp = p + ".tmp"
    with open(tmp, "wb") as f:
        f.write(raw)
    os.replace(tmp, p)
    return h, True


# ---------------------------------------------------------------- 导入

def find_exports(path: str) -> list[str]:
    """给一个文件或目录，找出其中所有 `study-*.json`。"""
    if os.path.isfile(path):
        return [path]
    out: list[str] = []
    if os.path.isdir(path):
        for fn in sorted(os.listdir(path)):
            if fn.lower().endswith(".json") and fn.lower().startswith("study-"):
                out.append(os.path.join(path, fn))
    return out


def import_export(library_root: str, data: dict, payload: dict) -> list[str]:
    """把一份导出的作答并进账本。`data` 会被原地修改。

    合并规则（每条都对应一个真实需求）：
      - **自评**：同一个问题以**最新一次**为准；只有值**变了**才追加进 `grade_log`
        （这样"什么时候从 ❌ 变成 ✅"是可查的，而日志又不会无限膨胀）
      - **作答文字**：最新覆盖
      - **追问**：按文字去重后追加（同一句话问两遍只留一条）
      - **手写图**：按内容 sha1 去重
    """
    report: list[str] = []
    lesson_key = str(payload.get("lesson") or "").strip()
    if not lesson_key:
        return ["[warn] 这份导出没有 lesson 字段，跳过"]

    lessons = data.setdefault("lessons", {})
    rec = lessons.setdefault(lesson_key, {})
    rec["title"] = payload.get("title") or rec.get("title") or ""
    rec["mode"] = payload.get("mode") or rec.get("mode") or ""
    rec["last_import_at"] = payload.get("exported_at") or ""

    orig = str(payload.get("exported_at") or "")

    # ---- 自评 ----
    grades = payload.get("grades") or {}
    g_cur = rec.setdefault("grades", {})
    g_log = rec.setdefault("grade_log", [])
    n_new = n_chg = 0
    for k, v in grades.items():
        if not isinstance(k, str) or v not in ("ok", "mid", "no"):
            continue
        old = g_cur.get(k)
        if old == v:
            continue
        g_cur[k] = v
        if old is None:
            n_new += 1
        else:
            n_chg += 1
        g_log.append({"q": k, "from": old, "to": v, "at": orig})
    if grades:
        report.append(f"[study] 自评：新增 {n_new} 条、变化 {n_chg} 条"
                      f"（该节累计 {len(g_cur)}/{len(grades)}）")

    # ---- 作答文字 ----
    answers = payload.get("answers") or {}
    if answers:
        a_cur = rec.setdefault("answers", {})
        a_cur.update({str(k): str(v) for k, v in answers.items()})

    # ---- 追问 ----
    asks = payload.get("asks") or []
    a_list = rec.setdefault("asks", [])
    seen = {str(x.get("q") or "") for x in a_list}
    n_ask = 0
    for x in asks:
        q = str((x or {}).get("q") or "").strip()
        if q and q not in seen:
            a_list.append({"q": q, "t": str((x or {}).get("t") or "")})
            seen.add(q)
            n_ask += 1
    if n_ask:
        report.append(f"[study] 追问：新增 {n_ask} 条")

    # ---- 手写解答图 ----
    shots = payload.get("shots") or []
    s_list = rec.setdefault("shots", [])
    have = {x.get("sha1") for x in s_list}
    added = dup = bad = 0
    for it in shots:
        # 兼容两种形态：新的 {d,n} 与老的纯 data URL 字符串
        if isinstance(it, str):
            body, note = it, ""
        elif isinstance(it, dict):
            body, note = it.get("d") or "", str(it.get("n") or "")
        else:
            bad += 1
            continue
        raw = decode_shot(body)
        if not raw:
            bad += 1
            continue
        sha, _is_new_file = save_shot(library_root, raw)
        # 判重看的是**这节课有没有引用过它**，不是"磁盘上是不是新文件"。
        # 文件本身按内容全局去重（省磁盘、也解决"整本重复导出"）；
        # 但同一张图合法地属于两节课时，两边都该留下引用 ——
        # 按"文件是否新"判重会把第二节课的引用悄悄丢掉（实测踩到）。
        if sha in have:
            dup += 1
            if note:
                for x in s_list:
                    if x.get("sha1") == sha and x.get("note") != note:
                        x["note"] = note
            continue
        s_list.append({"sha1": sha, "note": note, "at": orig,
                       "file": f"study/shots/{sha}.jpg"})
        have.add(sha)
        added += 1
    if shots:
        report.append(f"[study] 手写解答：新增 {added} 张、"
                      f"重复跳过 {dup} 张" + (f"、坏数据 {bad} 条" if bad else ""))

    # ---- 过课件的标记与提问（划线信号）----
    # 用户原话：「我希望我可以先看课件，**划线记笔记问问题**」。
    # 划线与提问是两种不同的信号：划线 = 「这里重要」（他的判断，零成本，量最大）；
    # 提问 = 「这里我不懂」（他的缺口，要打字，量小）。两种都收下。
    marks = payload.get("marks") or []
    if marks:
        m_list = rec.setdefault("marks", [])
        seen_m = {(x.get("p"), tuple(x.get("r") or []), x.get("q") or "") for x in m_list}
        tombstones = {mark_identity(x) for x in rec.get("deleted_marks", [])}
        m_add = m_dup = m_bad = 0
        for m in marks:
            if not isinstance(m, dict):
                m_bad += 1
                continue
            try:
                pg = int(m.get("p"))
            except (TypeError, ValueError):
                m_bad += 1
                continue
            r = m.get("r") or []
            if not (isinstance(r, list) and len(r) == 4):
                m_bad += 1
                continue
            try:
                r = [round(float(v), 1) for v in r]
            except (TypeError, ValueError):
                m_bad += 1
                continue
            q = str(m.get("q") or "").strip()
            identity = mark_identity({"p": pg, "r": r})
            if identity is None:
                m_bad += 1
                continue
            if identity in tombstones:
                m_dup += 1
                continue
            key = (pg, tuple(r), q)
            if key in seen_m:
                m_dup += 1
                continue
            m_list.append({"p": pg, "r": r, "q": q, "at": str(m.get("t") or orig)})
            seen_m.add(key)
            m_add += 1
        report.append(f"[study] 课件标记：新增 {m_add} 处"
                      f"（累计提问 {sum(1 for x in m_list if x.get('q'))} 条）、"
                      f"重复跳过 {m_dup} 处"
                      + (f"、坏数据 {m_bad} 条" if m_bad else ""))
    return report


def _now() -> str:
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def append_ladder(library_root: str, lesson: str, page: int, question: str,
                  answer: str, stalls: int = 0, gave_answer: bool = False,
                  tid: str = "", stall: bool = False, sel: str = "",
                  backfill: bool = False, rect: list | None = None, *,
                  context: dict | None = None) -> None:
    """把**一轮追问的来回**记进账本。

    用户原话：「那我在**哪里查看**我和 ai 的交互和反问呢」——
    在这之前，阶梯的来回只活在浏览器的一个小面板里（关掉就没了），
    服务端也只存在内存里（重启就没），**一个字都没进账本**。
    那就又变回"读完就忘"了 —— 正是加阶梯要治的病。

    记「他问了什么 + AI 回了什么」，按时间追加；同样的 (页, 对话, 问题, 回答) 不重复记。

    `tid` 是**子对话编号**（用户原话：「我希望制作成**子对话**的形式……可以之后再调出来读」）。
    光有平铺的来回列表，读起来是一串孤立的问答；带上 tid，同一段对话的
    来回就能重新拼回去，几个月后点开还能从头读到尾、还能接着往下问。

    `backfill=True` 表示这一轮是**事后补讲**（老对话整段只在反问、一次讲解都没给，
    见 `src/backfill.py`）。只在为 True 时才写这个键 —— 免得动到既有账本的字节。
    """
    lesson = (lesson or "").strip()
    if not lesson or not (question or "").strip():
        return
    data = load_study(library_root)
    rec = data.setdefault("lessons", {}).setdefault(lesson, {})
    lst = rec.setdefault("ladder", [])
    key = (int(page or 0), (tid or "").strip(), question.strip(),
           (answer or "").strip())
    for x in lst:
        if context and context.get("request_id"):
            if ((x.get("p"), x.get("tid") or "", (x.get("context") or {}).get("request_id"))
                    == (key[0], key[1], context["request_id"])):
                return
            continue
        if (x.get("p"), x.get("tid") or "", x.get("q"), x.get("a")) == key:
            if rect and len(rect) == 4 and not x.get("rect"):
                x["rect"] = list(rect)
                save_study(library_root, data)
            import billing
            op=billing.CURRENT.get()
            # 旧问答重复得到相同答案时，只补关联本次实际调用费用，保留原回答。
            if op and not x.get('billing_id') and billing.receipts(op.lib).get(op.id):
                x['billing_id']=op.id
                save_study(library_root,data)
            return
    one = {"p": int(page or 0), "tid": (tid or "").strip(),
           "q": question.strip(), "a": (answer or "").strip(),
           "stalls": int(stalls or 0), "gave_answer": bool(gave_answer),
           "stall": bool(stall), "sel": (sel or "").strip()[:2000],
           "at": _now()}
    import billing
    if billing.current_id():one['billing_id']=billing.current_id()
    if backfill:
        one["backfill"] = True
    if rect and len(rect) == 4:
        one["rect"] = list(rect)
    if context:
        one["context"] = context
    lst.append(one)
    save_study(library_root, data)


def save_answer(library_root: str, lesson: str, qid: str, text: str) -> dict:
    """把**你写的一段作答**存进账本（专题里是「我交的设计」）。

    为什么必须落账本，而不是只发给 AI：专题的毕业作品 = 一份完整设计文档（Q7），
    而设计稿是它的原料。只发给 AI 的话，关掉页面就没了 —— 这正是本项目反复踩过的坑
    （"读完就忘"）。

    空文本**不新建记录**：免得点一下保存就在账本里留下一个空壳课时。
    """
    lesson = (lesson or "").strip()
    qid = (qid or "design").strip() or "design"
    if not lesson:
        return {"ok": False, "msg": "缺 lesson"}
    body = str(text or "")
    data = load_study(library_root)
    rec = (data.get("lessons") or {}).get(lesson) or {}
    old = str((rec.get("answers") or {}).get(qid) or "")
    if not body.strip() and not old:
        return {"ok": True, "lesson": lesson, "qid": qid, "chars": 0}
    rec = data.setdefault("lessons", {}).setdefault(lesson, {})
    rec.setdefault("answers", {})[qid] = body
    rec["last_answer_at"] = _now()
    save_study(library_root, data)
    return {"ok": True, "lesson": lesson, "qid": qid, "chars": len(body.strip())}


def answers_of(library_root: str, lesson: str) -> dict:
    """把一节的作答读回来（没有就空表，不炸）。"""
    rec = (load_study(library_root).get("lessons") or {}).get((lesson or "").strip()) or {}
    out = rec.get("answers") or {}
    return {str(k): str(v) for k, v in out.items()} if isinstance(out, dict) else {}


def save_form(library_root: str, lesson: str, qid: str, body: object) -> dict:
    """把一份**结构化设计稿**（专题 ③ 对账层那三段表）存进账本。

    为什么新开一个 `forms` 键，而不是塞进 `answers`：`answers` 是
    `{qid: 字符串}`（自由文本，别处也在用）；表单是 dict，混进去会让每个读它的
    地方都得判类型。两者各管各的，**旧的自由文本稿（`answers.design`）只读保留**，
    不自动改写、更不删除。

    形状由 `src/reconcile.py` 的 `SECTIONS` 声明、`normalize()` 洗 ——
    本函数只负责**存**（账本层不认识具体有几段表，那是内容层的事）。
    """
    lesson = (lesson or "").strip()
    qid = (qid or "design").strip() or "design"
    if not lesson:
        return {"ok": False, "msg": "缺 lesson"}
    payload = dict(body) if isinstance(body, dict) else {}
    payload["at"] = _now()
    doc = load_study(library_root)
    rec = doc.setdefault("lessons", {}).setdefault(lesson, {})
    rec.setdefault("forms", {})[qid] = payload
    rec["last_form_at"] = payload["at"]
    save_study(library_root, doc)
    n_rows = sum(len(v) for v in payload.values() if isinstance(v, list))
    return {"ok": True, "lesson": lesson, "qid": qid, "at": payload["at"],
            "n_rows": n_rows}


def form_of(library_root: str, lesson: str, qid: str = "design") -> dict:
    """读回一份结构化设计稿。**没有就给空表**（页面第一次打开就是这种，不炸）。"""
    rec = (load_study(library_root).get("lessons") or {}).get((lesson or "").strip()) or {}
    key = (qid or "design").strip() or "design"
    got = (rec.get("forms") or {}).get(key) or {}
    return dict(got) if isinstance(got, dict) else {}


def append_images(library_root: str, lesson: str, page: int, tid: str, query: str,
                  images: list) -> int:
    """把**自动配图**挂到这一节（账本里）。返回新增条数。

    为什么也进账本：页面、Obsidian 笔记、Anki 卡片**三处都要读同一份**，
    各存一份必然漂移（本项目的铁律 1：账本是唯一真相源）。

    去重键包含页、对话、sha1 及回答身份：同图可以服务不同轮次，同一轮不重复记。
    **不拿检索词当键** —— 换个说法可能捞到同一张图，那也算重复。
    """
    lesson = (lesson or "").strip()
    if not lesson or not images:
        return 0
    doc = load_study(library_root)
    rec = doc.setdefault("lessons", {}).setdefault(lesson, {})
    lst = rec.setdefault("images", [])
    def provenance(it):
        return (it.get('operation') or ('generate' if it.get('kind') == 'generated' else ''),
                it.get('origin') or '', it.get('source_page') or '', it.get('request_id') or '')
    seen = {(int(x.get("p") or 0), x.get("tid") or "", str(x.get("sha1") or ""),
             x.get("question") or "", x.get("answer_key") or "", provenance(x))
            for x in lst if isinstance(x, dict)}
    n = 0
    for it in images:
        if not isinstance(it, dict) or not it.get("sha1"):
            continue
        key = (int(page or 0), (tid or "").strip(), str(it["sha1"]),
               it.get("question") or "", it.get("answer_key") or "", provenance(it))
        if key in seen:
            continue
        seen.add(key)
        lst.append({"p": int(page or 0), "tid": (tid or "").strip(),
                    "query": (query or "").strip()[:200],
                    "sha1": str(it["sha1"]), "ext": str(it.get("ext") or ".png"),
                    "url": str(it.get("url") or ""),
                    "domain": str(it.get("domain") or ""),
                    "caption": str(it.get("caption") or "")[:300],
                    "gate": it.get("gate"),
                    "at": str(it.get("at") or _now()),
                    **{k: str(it[k])[:600] for k in ("license", "author", "source_page", "kind", "guide",
                                                      "original_sha1", "original_ext", "question", "answer_key",
                                                      "origin", "operation", "request_id") if it.get(k)},
                    **{k: it[k] for k in ('width', 'height') if type(it.get(k)) is int and it[k] > 0},
                    "notes": [{k: str(note.get(k) or "")[:240] for k in ("label", "explanation", "quote")}
                              for note in (it.get("notes") or [])[:6] if isinstance(note, dict)]})
        n += 1
    if n:
        rec["last_image_at"] = _now()
        save_study(library_root, doc)
    return n


def images_of(root: str, lesson: str = "", page: int = 0) -> list[dict]:
    """取出配过的图（给了 `lesson` / `page` 就过滤）。

    `root` 与 `ladder_of` 同一套解析：课程目录或库根都行。
    """
    out: list[dict] = []
    for r in _study_roots(root):
        for k, v in (load_study(r).get("lessons") or {}).items():
            if lesson and k != lesson:
                continue
            for x in v.get("images") or []:
                if not isinstance(x, dict):
                    continue
                if page and int(x.get("p") or 0) != int(page):
                    continue
                out.append(dict(x, lesson=k))
    out.sort(key=lambda x: (x.get("at") or "", x.get("p") or 0))
    return out


def _study_roots(root: str) -> list[str]:
    """把 `root` 解析成"真有 study 账本的那些目录"。

    `root` 既可以是**课程目录**（含 `.ledger/`），也可以是**库根目录** ——
    后者会把每门课都扫一遍。为什么要兼容：实测踩到一次"读回来是空的"——
    服务端在没传 course 时把库根当成了课程目录，于是去找
    `D:\\学习库\\.ledger\\study.json`（不存在），而账本其实在
    `D:\\学习库\\<课>\\.ledger\\study.json`。
    """
    if os.path.isfile(study_ledger_path(root)):
        return [root]
    out: list[str] = []
    if os.path.isdir(root):
        for c in sorted(os.listdir(root)):
            d = os.path.join(root, c)
            if os.path.isdir(d) and os.path.isfile(study_ledger_path(d)):
                out.append(d)
    return out


def course_dirs(root: str) -> list[str]:
    """公开版：把 `root`（课程目录 **或** 库根）解析成「真有账本的那些课程目录」。

    补讲回填（`src/backfill.py`）要按课程逐个备份 + 逐个扫，所以需要它。
    """
    return _study_roots(root)


def lessons_of(root: str) -> list[str]:
    """账本里记过内容的**节 id**（课程目录或库根都行）。"""
    out: list[str] = []
    for r in _study_roots(root):
        out.extend((load_study(r).get("lessons") or {}).keys())
    return sorted(set(out))


def stem_of(lesson: str) -> str:
    """从 lesson id 里抠出**源文件 stem**（讲次笔记的文件名就是它）。

    lesson id 的形状：`<课程>:<stem>:<部分>:<课型>`；
    「过课件」那种整份的没有"部分"那一段，是 `<课程>:<stem>:<stem>:survey`。
    这里只取第 2 段 —— 调用处会拿它去 `sources` 里核对，**对不上就跳过**，
    所以猜错的代价只是"那段对话没出现在笔记里"，不会写错地方。
    """
    parts = (lesson or "").split(":")
    return parts[1] if len(parts) >= 2 else ""


def turn_key(row: dict) -> str:
    request_id = (row.get('context') or {}).get('request_id')
    if isinstance(request_id, str) and request_id:
        return 'r:' + request_id
    return 'h:' + content_hash([row.get(k) for k in ('p', 'tid', 'at', 'q', 'a', 'sel')])


def threads_of(root: str, lesson: str = "", *, page: int | None = None) -> list[dict]:
    """把追问来回**按子对话拼回去**，最新的排最前。

    返回的每一段：
      `{tid, lesson, page, title, n, at, at_end, gave_answer, turns:[{q,a,at,stalls,gave_answer}]}`

    老账本里没有 `tid` 的那几条（功能上线前记的）按**页**归段 ——
    这不是凑数：老界面的会话键就是 `节:第N页`，一页本来就只有一段对话流。
    硬要按 tid 拆成一条一段的话，以前 8 轮对话会变成 8 张单轮卡片，
    比平铺列表还难读。
    """
    rows = ladder_of(root, lesson)
    if page is not None:
        rows = [row for row in rows if row.get("p") == page]
    pictures = images_of(root, lesson)
    groups: dict[tuple, list[dict]] = {}
    order: list[tuple] = []
    for x in rows:
        tid = (x.get("tid") or "").strip()
        page_no = x.get("p") or 0
        key = (x.get("lesson") or "", tid or f"@p{page_no}", page_no)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(x)

    out: list[dict] = []
    for key in order:
        g = sorted(groups[key], key=lambda x: (x.get("at") or "", x.get("p") or 0))
        first = g[0]
        turns = [{"q": x.get("q") or "", "a": x.get("a") or "",
                  "at": x.get("at") or "", "stalls": x.get("stalls") or 0,
                  "stall": bool(x.get("stall")),
                  "sel": x.get("sel") or "",
                  "backfill": bool(x.get("backfill")),
                  "gave_answer": bool(x.get("gave_answer"))} for x in g]
        for index, (turn, row) in enumerate(zip(turns, g)):
            turn['turn_key'] = turn_key(row)
            if row.get('billing_id'):turn['billing_id']=row['billing_id']
            context = row.get('context') or {}
            page_source = context.get('page_source')
            if page_source:
                turn['page_source'] = page_source
            request_id = context.get("request_id") or ""
            if request_id and (context.get("img_query") or context.get("reader_figure")):
                turn["request_id"] = request_id
            answer_key = hashlib.sha1(turn["a"].encode("utf-8")).hexdigest()
            turn["images"] = [pic for pic in pictures
                              if pic.get("lesson") == key[0] and int(pic.get("p") or 0) == int(row.get("p") or 0)
                              and (pic.get("tid") or f"@p{pic.get('p') or 0}") == key[1]
                              and (pic["request_id"] == request_id if pic.get("request_id") else
                                   ((pic.get("question") == turn["q"] and
                                     (not pic.get("answer_key") or pic["answer_key"] == answer_key))
                                    or (not pic.get("question") and index == 0)))]
        branch = (first.get('context') or {}).get('branch')
        out.append({
            "tid": key[1], "lesson": first.get("lesson") or "",
            "page": key[2],
            "rect": next((row["rect"] for row in reversed(g) if row.get("rect")), None),
            "title": (first.get("q") or "").strip(),
            "n": len(turns), "at": first.get("at") or "",
            "at_end": g[-1].get("at") or "",
            "gave_answer": any(t["gave_answer"] for t in turns),
            "backfilled": any(t["backfill"] for t in turns),
            "turns": turns, **({'branch': branch} if branch else {})})
    out.sort(key=lambda t: (t["at_end"], t["at"]))
    out.reverse()
    return out


def ladder_of(root: str, lesson: str = "") -> list[dict]:
    """取出追问来回（给了 lesson 就只取那一节）。

    `root` 既可以是**课程目录**（含 `.ledger/`），也可以是**库根目录** ——
    后者会把每门课都扫一遍（见 `_study_roots`）。
    """
    out: list[dict] = []
    for r in _study_roots(root):
        data = load_study(r)
        for k, v in (data.get("lessons") or {}).items():
            if lesson and k != lesson:
                continue
            for x in v.get("ladder") or []:
                out.append(dict(x, lesson=k))
    out.sort(key=lambda x: (x.get("at") or "", x.get("p") or 0))
    return out


def _match_tid(rec: dict, tid: str, page: int) -> bool:
    """这条记录属不属于要删的那段对话。

    老账本（功能上线前）的来回**没有 tid**，`threads_of` 是按页合成的
    `@p<页>` 编号。删这种段就按「这一节 + 这一页 + 没有 tid」来匹配。
    """
    rec_tid = (rec.get("tid") or "").strip()
    if tid.startswith("@p"):
        return not rec_tid and int(rec.get("p") or 0) == int(page or 0)
    return rec_tid == tid


def delete_thread(root: str, lesson: str, tid: str, page: int = 0) -> int:
    """删掉**一整段对话**（那段来回全部搬走）。返回删掉几条。

    用户原话：「对话删不掉很奇怪 —— 框是临时的能删，对话是永久的反而不能删」。
    删之前**先备份**：账本是唯一真相源，删错了没法重建，
    所以每次删都把原文件另存一份 `.ledger/study.json.bak-<时间>`。
    """
    n = 0
    for r in _study_roots(root):
        p = study_ledger_path(r)
        data = load_study(r)
        rec = (data.get("lessons") or {}).get(lesson)
        if not rec:
            continue
        lst = rec.get("ladder") or []
        keep = [x for x in lst if not _match_tid(x, tid, page)]
        n += len(lst) - len(keep)
        if len(keep) == len(lst):
            continue
        _backup_study(p)
        rec["ladder"] = keep
        save_study(r, data)
    return n


def delete_turn(root: str, lesson: str, tid: str, index: int, page: int = 0) -> int:
    """删掉一段对话里的**某一轮**（1 起数，按时间先后）。返回删掉几条。"""
    for r in _study_roots(root):
        data = load_study(r)
        rec = (data.get("lessons") or {}).get(lesson)
        if not rec:
            continue
        lst = rec.get("ladder") or []
        hit = [x for x in lst if _match_tid(x, tid, page)]
        hit.sort(key=lambda x: (x.get("at") or "", x.get("p") or 0))
        if not (1 <= index <= len(hit)):
            continue
        target = hit[index - 1]
        keep = [x for x in rec["ladder"] if x is not target]
        if len(keep) == len(rec["ladder"]):
            continue
        _backup_study(study_ledger_path(r))
        rec["ladder"] = keep
        save_study(r, data)
        return 1
    return 0


def _backup_study(path: str) -> str:
    """删东西之前留一份副本（账本删错了没法重建）。

    实现搬到了 `ledger.backup_file`（错题本也要同一套），这里只留一个名字 ——
    调用处按老名字叫，行为不变。
    """
    from ledger import backup_file
    return backup_file(path)


def backup_study(root: str) -> str:
    """给 `root`（课程目录或库根）里的每份账本留一份副本，返回最后一份的路径。

    公开入口：凡是要**动**账本的动作，动手前都该先叫它（账本是唯一真相源）。
    """
    out = ""
    for r in _study_roots(root):
        got = _backup_study(study_ledger_path(r))
        out = got or out
    return out


def mark_identity(mark: dict):
    """Match the same visible box even if it has several saved question variants."""
    if not isinstance(mark, dict):
        return None
    pg, rect = mark.get("p"), mark.get("r")
    if not isinstance(rect, (list, tuple)) or len(rect) != 4:
        return None
    try:
        page = int(pg)
        if isinstance(pg, bool) or float(pg) != page or page < 1:
            return None
        coordinates = tuple(round(float(x), 1) for x in rect)
        if not all(math.isfinite(x) and 0 <= x <= 100 for x in coordinates):
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    return page, coordinates


def delete_mark(root: str, lesson: str, mark: dict) -> int:
    """Only remove a rectangle; keep its conversation and all other ledger fields."""
    key = mark_identity(mark)
    if not lesson or key is None:
        raise ValueError("缺少有效的课件、页码或选区")
    data = load_study(root)
    rec = data["lessons"].get(lesson)
    if rec is None:
        return 0
    rows, deleted = rec.get("marks") or [], rec.get("deleted_marks") or []
    kept = [row for row in rows if mark_identity(row) != key]
    if len(kept) == len(rows) and any(mark_identity(row) == key for row in deleted):
        return 0
    if not _backup_study(study_ledger_path(root)):
        raise OSError("未能备份课件账本，已取消删除")
    rec["marks"] = kept
    rec["deleted_marks"] = [row for row in deleted if mark_identity(row) != key] + [
        {"p": key[0], "r": list(key[1])}]
    save_study(root, data)
    return len(rows) - len(kept)


def deleted_marks_of(root: str, lesson: str) -> list[dict]:
    if not lesson:
        return []
    return [mark for r in _study_roots(root)
            for mark in (load_study(r)["lessons"].get(lesson) or {}).get("deleted_marks", [])
            if mark_identity(mark) is not None]


def marks_of(root: str, lesson: str = "") -> list[dict]:
    """取出账本里的**课件标记（框）**。给了 lesson 就只取那一节，否则全取。

    为什么要有这个函数（评审结论 A2）：框以前有**两份真相**——
    页面上那份在浏览器 localStorage 里，账本里也存了一份（`/api/mark` 写进来的），
    而页面**只写不读**。后果：
      ① 换浏览器 / 清缓存 → 课件上的框全没了，右边的对话还在（对话在账本里）
         —— 你会看到"对话在，但不知道当时框的是哪儿"；
      ② 对话卡片上的「回到这一页」只能跳到页，**跳不到那个框**。
    这里把账本那份读出来，让页面在打开时把框画回去（框的真相源 = 账本）。
    """
    out: list[dict] = []
    idx: dict = {}
    for r in _study_roots(root):
        data = load_study(r)
        for k, v in (data.get("lessons") or {}).items():
            if lesson and k != lesson:
                continue
            for m in v.get("marks") or []:
                if not isinstance(m, dict):
                    continue
                rect = m.get("r") or []
                try:
                    key = (int(m.get("p") or 0),
                           tuple(round(float(x), 1) for x in rect[:4]))
                except (TypeError, ValueError):
                    continue
                old = idx.get(key)
                if old is None:
                    one = dict(m, lesson=k)
                    idx[key] = one
                    out.append(one)
                    continue
                # 同一处框被记过两次（实测有：一次没问、一次问了）——
                # **合并**，别把问题丢掉（按 rect 去重时"没问"那条会先到）
                for f in ("q", "a", "t"):
                    if not old.get(f) and m.get(f):
                        old[f] = m[f]
                if not old.get("lesson"):
                    old["lesson"] = k
    out.sort(key=lambda x: (x.get("p") or 0, (x.get("t") or "")))
    return out


def marks_by_page(library_root: str) -> dict[int, dict]:
    """跨全部小节汇总「每页被标记了几处、其中几条是提问」。

    这是**第一遍的产出支配后面流程**的依据：知识点会标注"你在这一页标记过 N 处"，
    问题清单可以按标记数排序 ——「你划过线的地方」比"页序"更能说明该先学什么。
    """
    data = load_study(library_root)
    out: dict[int, dict] = {}
    for v in (data.get("lessons") or {}).values():
        for m in v.get("marks") or []:
            try:
                pg = int(m.get("p"))
            except (TypeError, ValueError):
                continue
            d = out.setdefault(pg, {"n": 0, "q": 0, "marks": []})
            d["n"] += 1
            if m.get("q"):
                d["q"] += 1
            d["marks"].append(m)
    return out


def merge_file(library_root: str, path: str) -> list[str]:
    """导入一个文件或一个目录。返回报告行。"""
    files = find_exports(path)
    if not files:
        return [f"[warn] 在 {path} 下没找到 study-*.json（导出按钮生成的那种）"]
    report: list[str] = []
    data = load_study(library_root)
    for f in files:
        # ★ 这里必须自己兜住异常：`load_json` 遇到坏 JSON 是**抛错**的
        #   （这是对的 —— 账本自己损坏时必须大声报错，不能静默返回默认值）。
        #   但导出的 JSON 是浏览器生成的"外来数据"，一个坏文件不该让整批进不来。
        #   实测：第一版没兜，坏文件直接把整轮导入炸掉。
        try:
            payload = load_json(f, None)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
            report.append(f"[warn] {os.path.basename(f)} 读不出来，跳过："
                          f"{type(e).__name__}")
            continue
        if not isinstance(payload, dict):
            report.append(f"[warn] {os.path.basename(f)} 不是一份作答导出（顶层不是对象），跳过")
            continue
        lines = import_export(library_root, data, payload)
        report.append(f"[file ] {os.path.basename(f)}")
        report += [f"        {x}" for x in lines]
    save_study(library_root, data)
    n_lesson = len(data["lessons"])
    n_shot = sum(len(v.get("shots") or []) for v in data["lessons"].values())
    n_grade = sum(len(v.get("grades") or {}) for v in data["lessons"].values())
    report.append(f"[done ] 学习记录：{n_lesson} 节课 · {n_grade} 条自评 · {n_shot} 张手写图"
                  f"（已写入 .ledger/study.json）")
    return report


# ---------------------------------------------------------------- 统计

def summarize(library_root: str) -> list[str]:
    """给 check 用：一眼看出攒了多少数据、掌握度如何。"""
    data = load_study(library_root)
    lessons = data.get("lessons") or {}
    if not lessons:
        return ["学习记录：还没有（在 HTML 课里自评/作答后点「导出我的作答」，再 import）"]
    cnt = {"ok": 0, "mid": 0, "no": 0}
    for v in lessons.values():
        for g in (v.get("grades") or {}).values():
            if g in cnt:
                cnt[g] += 1
    tot = sum(cnt.values())
    pct = (cnt["ok"] * 100 // tot) if tot else 0
    out = [f"学习记录：{len(lessons)} 节课 · {tot} 条自评"
           f"（会 {cnt['ok']} / 不确定 {cnt['mid']} / 不会 {cnt['no']}，会 {pct}%）"]
    # 划线信号单列 —— 它是数量最大、门槛最低的一类，别混在自评里
    bp = marks_by_page(library_root)
    if bp:
        n_m = sum(v["n"] for v in bp.values())
        n_q = sum(v["q"] for v in bp.values())
        top = sorted(bp.items(), key=lambda kv: -kv[1]["n"])[:5]
        out.append(f"  课件标记：{n_m} 处 · 涉及 {len(bp)} 页 · 其中提问 {n_q} 条"
                   f"（标记最多的页："
                   + "、".join(f"第 {p} 页×{v['n']}" for p, v in top) + "）")
    for k, v in sorted(lessons.items()):
        g = v.get("grades") or {}
        n_ok = sum(1 for x in g.values() if x == "ok")
        out.append(f"  {v.get('title') or k}：{len(g)} 条自评"
                   f"（会 {n_ok}）· 追问 {len(v.get('asks') or [])} · "
                   f"手写 {len(v.get('shots') or [])} 张 · "
                   f"课件标记 {len(v.get('marks') or [])} 处")
    return out
