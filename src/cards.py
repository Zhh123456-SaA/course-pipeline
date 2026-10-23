# -*- coding: utf-8 -*-
"""把归档进来的「框选追问」变成 Anki 卡片。

为什么从追问做卡（而不是让 AI 凭空出题）
--------------------------------------
追问是用户**自己真正问过的问题**，附着他当时看不懂的原文与 AI 的解答。
这是质量最高的卡片来源：有真实困惑、有确定答案、有精确出处。

卡片身份（幂等的前提）
--------------------
`<源文件sha1前12>:p<页号>:n<序号>[:t<追问序号>]` —— 全部来自源数据，不依赖题干文字。
所以重跑不会重复制卡、也不怕你改题面。

出处
----
每张卡背面都带出处：《讲次》第 N 页 + 框选区域坐标。以后可以一键跳回原讲义。
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from ledger import atomic_write_text, content_hash, load_json

ANKI_URL = "http://127.0.0.1:8765"
ANKI_VERSION = 6


# ---------------------------------------------------------------- 卡片身份与内容

def card_id(sha1: str, page: int, no: int, thread_idx: int | None = None) -> str:
    """稳定卡片身份：只由源数据决定，与题干文字无关。"""
    base = f"{sha1[:12]}:p{page:03d}:n{no}"
    return base if thread_idx is None else f"{base}:t{thread_idx}"


def thread_card_id(sha: str, page: int, tid: str, turn: int = 1) -> str:
    """从**一段对话**出的卡：`<源哈希前12>:p<页>:th<对话编号短哈希>:t<轮次>`。

    为什么不用"页内第几段"这种序号：**对话是可以删的**（用户明确要的功能）。
    按序号排的话，删掉第 1 段，第 2 段的身份就挪成了原来第 1 段 ——
    卡片 id 没变、内容却换人了，同步到 Anki 就是把一张旧卡悄悄改成别的知识。
    对话编号（tid）是稳定的（由框坐标或会话生成），谁被删都不影响别人，
    所以这里对 tid 取短哈希当身份。
    """
    import hashlib
    h = hashlib.sha1(str(tid or "").encode("utf-8")).hexdigest()[:8]
    return f"{sha[:12]}:p{page:03d}:th{h}:t{turn}"


#: 「别问了直接讲」这类**命令**，以及「不知道」这类**不是问题**的话。
#: 它们出现的那一轮往往正是 AI 终于给出完整讲解的一轮 —— 所以不能因为
#: "它算卡壳"就把这一轮丢掉，但也**绝不能拿它当题面**：实测出过
#: 正面写着「我不知道啊」「别问了直接讲」的卡，那种卡没有任何训练意义。
_GIVE_UP_WORDS = ("直接讲", "别问了", "给答案", "告诉我吧", "别绕")
_NOT_A_QUESTION = ("不知道", "不清楚", "不明白", "不懂", "不会", "不知道啊",
                   "没有", "是的", "对", "嗯", "好的", "算了", "太难")
#: 看起来像问题的字样（没有这些也不一定不是问题，所以只用来"判死"不判生）
_QUESTION_HINTS = ("？", "?", "吗", "呢", "为什么", "怎么", "什么", "如何",
                   "哪些", "哪个", "多少", "是不是", "能不能", "有没有")


def _usable_front(text: str) -> str:
    """这句话能不能当卡面（题干）？能就原样返回，不能返回空串。

    两个都必须满足：
      ① 不是「不知道 / 别问了直接讲 / 是的」这类**表态**（它们不是问题）；
      ② 看起来像个问题（有问号或疑问词）—— 用户实测反馈：拿一句陈述当题面，
         打开卡片会一头雾水"这要我回答什么"。
    """
    t = (text or "").strip()
    if len(t) < 6:
        return ""
    if any(w in t for w in _GIVE_UP_WORDS):
        return ""
    if len(t) <= 8 and any(t.startswith(w) for w in _NOT_A_QUESTION):
        return ""
    if not any(h in t for h in _QUESTION_HINTS):
        return ""
    return t


def _front_question(ask: str, opening: str) -> str:
    """这一轮的题面：能用自己那句就用，不能就退回**开头那一问**（也得能用）。"""
    for cand in (ask, opening):
        got = _usable_front(cand)
        if got:
            return got
    return ""


#: 从对话出卡的闸门：**AI 必须真的讲了**，而且得有一个**像问题的题面**。
#: 为什么要有这道闸门：阶梯追问里大多数轮次 AI 只是在**反问**
#: （「你先说说膜的主要成分是什么？」），把反问当答案做成卡，就是垃圾卡 ——
#: 这个项目已经因为垃圾卡返工过一次（见 build_cards 的 docstring）。
#: 反过来，AI 终于讲了、但你这轮的是一句表态（「不知道啊」「是的」）时，
#: 也不该硬拿它当题面：交给 `question_provider` 从解答**反推一道题**。
def thread_turn_cardable(turn: dict, opening: str = "") -> tuple[bool, str]:
    a = (turn.get("a") or "").strip()
    if not turn.get("gave_answer"):
        return False, "那一轮 AI 只是在反问你，没有给出讲解 —— 做成卡背面会是空的"
    if len(a) < 30:
        return False, "AI 那轮的回答太短，撑不起卡背"
    if not _front_question(turn.get("q") or "", opening):
        return False, ""       # 空理由 = 题面得靠 AI 反推，由调用方决定（见下）
    return True, ""


#: AI 开讲前的口头语（实测：卡背第一句常常是「行，那我讲完你得回答我一个问题。」）
_LEAD_FILLER = ("行", "好", "嗯", "那我", "那我说", "来，", "先", "翻回", "嗯，")


def _strip_lead_filler(text: str) -> str:
    """去掉卡背开头那句**口头语**（很短、且像在接话）。

    只在第一句**短**（< 30 字）且以句末标点收尾时才丢 —— 长句往往就是正文，
    宁可不丢。用户实测看到的卡背第一句是「行，那我讲完你得回答我一个问题。」
    这种话留在 Anki 卡上纯属噪音。
    """
    t = (text or "").strip()
    if "\n" in t.split("。")[0] and not t.split("\n")[0].strip():
        t = t.lstrip()
    head, sep, rest = t.partition("。")
    if sep and rest.strip() and len(head) < 30 and any(
            head.startswith(w) for w in _LEAD_FILLER):
        return rest.strip()
    head2, sep2, rest2 = t.partition("：")
    if sep2 and rest2.strip() and len(head2) < 16 and any(
            head2.startswith(w) for w in _LEAD_FILLER):
        return rest2.strip()
    return t


#: 助教"给完讲解再考你一句"的开头（阶梯规则要求它必须问，见 serve.LADDER_SYSTEM）。
#: 实测出现的写法（少一个都会漏）：反向验证 / 反过来考你 / 现在换你答 …
_TAIL_MARKERS = ("反向验证", "反过来考你", "反过来问你", "反过来考", "换我来考你",
                 "换我考你", "我考考你", "那考考你", "考考你", "再考你",
                 "换个角度考", "那我问你", "再问你一个", "你来回答", "你来想想",
                 "现在换你答", "换你答", "换你来", "该你了", "轮到你", "考你一句")


def _strip_tail_question(text: str) -> tuple[str, str]:
    """去掉卡背**末尾那一句反问**，返回 (卡背, 被砍下来的那句)。

    用户验收原话：「你的卡答案里面还有 ai 的反问，这是不对的」。
    阶梯的规则要求 AI 给完讲解**必须**再问一个反向验证题 —— 那是**上课**的环节；
    搬到 Anki 卡上就变成"背面的最后一句是个没人回答的问题"，纯干扰。

    只砍**末尾**那一段（标记词 + 后面带问号），而且标记词必须落在后半段：
    讲解中间出现的「反过来，如果…」是正文本身，不能动。砍下来的那句不丢，
    存进卡片的 `source.reverse_q`（以后想在网页上接着答还能找到）。
    """
    t = (text or "").strip()
    if not t:
        return "", ""
    # 取**最靠前**的那个合格标记（「我考考你」和「考考你」都命中时，别只砍掉后半个词）
    cands = [i for i in (t.rfind(mk) for mk in _TAIL_MARKERS) if i >= 0]
    cands = [i for i in cands
             if i >= len(t) * 0.4 and ("？" in t[i:] or "?" in t[i:])]
    if not cands:
        return t, ""
    cut = min(cands)
    tail = t[cut:]
    head = t[:cut].rstrip().rstrip("：:，,。；; \n")
    if not head:                      # 全篇都是反问 → 宁可不砍，别把卡背清空
        return t, ""
    return head, tail.strip()


def build_cards_from_threads(course: str, lesson_label: str, source_file: str,
                             sha: str, threads: list[dict],
                             question_provider=None,
                             images_by_tid: dict | None = None) -> tuple[list[dict], list[dict]]:
    """**一段段子对话** → 卡片。

    只在「AI 真的给了讲解」的那一轮出卡（见 `thread_turn_cardable`）：
    正面 = 你当时的问题（+ 框里读出来的原文当语境），背面 = AI 的讲解 + 出处。
    出处里带**对话编号**，以后能回到网页上那段对话继续问。

    题面拿不出来时（你那一轮说的是「不知道啊」「是的」这类表态）：
    给了 `question_provider` 就**用 AI 从解答反推一道题**（复用既有机制与质量闸门），
    没给就跳过并如实说明原因 —— 绝不硬塞一个凑数的题面。

    `images_by_tid`：自动搜来的配图，键 `(对话编号, 页号)` → `[{path, domain, url}]`；
    一段对话的图只挂在**第一张**做出来的卡上（否则同一张图出三张卡）。
    """
    out: list[dict] = []
    skipped: list[dict] = []
    deck = f"课程::{course}"
    _pic_used: set = set()      # 哪些对话的配图已经挂过了（一段只挂第一张卡）

    for th in threads:
        page = int(th.get("page") or 0)
        tid = str(th.get("tid") or "")
        if not (page and tid):
            continue
        source = {"lecture": lesson_label, "file": source_file, "page": page,
                  "bbox": ""}
        opening = str(th.get("title") or "")
        for i, t in enumerate(th.get("turns") or [], start=1):
            ok, why = thread_turn_cardable(t, opening)
            front_q = _front_question(t.get("q") or "", opening)
            # 卡背先洗干净（去掉开头口头语 + 末尾那句反问），**再**拿它去反推题面。
            # 实测踩到：不先洗，AI 会把末尾那句反问当成"这道题该问什么"，
            # 于是卡面问一遍、卡背末尾又问同一句。
            back, rev_q = _strip_tail_question(_strip_lead_filler(t.get("a") or ""))
            if not ok and why:
                skipped.append({"page": page, "no": i, "lecture": lesson_label,
                                "reason": f"对话 `{tid}` 第 {i} 轮：{why}"})
                continue
            front_kind = "user"
            if not front_q:
                if question_provider is None:
                    skipped.append({
                        "page": page, "no": i, "lecture": lesson_label,
                        "reason": f"对话 `{tid}` 第 {i} 轮：你这轮说的是表态"
                                  f"（不是问题），需要 AI 从解答反推题目"
                                  f"（别加 --no-ai 再跑一次）"})
                    continue
                # provider 的契约是**批注字典**（既有的 AI 出题回调就是按它写的），
                # 所以这里把「这一轮」翻译成同样的形状：a → explanation。
                # 实测踩到：直接把 turn 递进去，provider 读不到 explanation，
                # 一律返回"解答太短，不足以出题"，看起来像模型摆烂。
                # ★ 递**洗干净的**正文（不然末尾那句反问会被当成题目）。
                gen = question_provider(dict(t, explanation=back, latex="")) or {}
                front_q = (gen.get("question") or "").strip()
                front_kind = "ai"
                if not front_q:
                    skipped.append({
                        "page": page, "no": i, "lecture": lesson_label,
                        "reason": f"对话 `{tid}` 第 {i} 轮：AI 反推题目失败"
                                  f"（{gen.get('reason') or '未知'}）"})
                    continue
            # 框里读出来的原文当语境（有就用，没有就纯问题 —— 不硬凑）
            ctx = (t.get("sel") or "").strip()
            # ★ 自动搜来的配图（判据 ../../.ai-memory/web-images-req.md）：
            #   一段对话里的图**只挂在第一张做出来的卡**上（否则同一张图出三张卡），
            #   并把出处写进卡背 —— 用户拍的版权口径是"必须标出处"。
            back_txt, card_pic = back, None
            th_pics = (images_by_tid or {}).get((tid, int(page))) or []
            if th_pics and tid not in _pic_used:
                _pic_used.add(tid)
                first_pic = th_pics[0]
                card_pic = first_pic.get("path") or None
                src_bits = []
                if first_pic.get("domain"):
                    src_bits.append(str(first_pic["domain"]))
                if first_pic.get("url"):
                    src_bits.append(str(first_pic["url"]))
                if first_pic.get("license"):
                    src_bits.append("许可：" + str(first_pic["license"]))
                if first_pic.get("author"):
                    src_bits.append("作者：" + str(first_pic["author"])[:40])
                if first_pic.get("kind") in ("generated", "annotated"):
                    label = "AI 教学示意图" if first_pic["kind"] == "generated" else "AI 辅助标注"
                    src_bits.insert(0, label + "，待核对")
                    src_bits.append(str(first_pic.get("guide") or ""))
                    src_bits.extend(f"{i+1}. {note.get('label') or ''}：{note.get('explanation') or ''}"
                                    for i, note in enumerate(first_pic.get("notes") or []))
                ending = "（仅供个人学习）" if first_pic.get("kind") == "generated" else "（自动搜得，仅供个人学习；转载/商用请按上面那条许可执行）"
                back_txt = back + "\n\n配图来源：" + "｜".join(src_bits) + ending
            out.append({
                "id": thread_card_id(sha, page, tid, i),
                "deck": deck,
                "fields": {
                    "Front": render_front(ctx, front_q),
                    "Back": render_back(back_txt, "", source),
                },
                "tags": ["course-pipeline", course, lesson_label, f"p{page}",
                         "对话"] + (["AI出题"] if front_kind == "ai" else []),
                "source": {**source, "kind": "thread", "tid": tid, "turn": i,
                           "front_kind": front_kind, "reverse_q": rev_q},
                "crop": None,
                "img": card_pic,
            })
    return out, skipped


def _esc(s: str) -> str:
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# ---------------------------------------------------------------- ❌ 错题 → 卡片
#
# 判据 `../../.ai-memory/mistakes-req.md` Q8：一条错题一张卡，
# **正面 = 题面（+ 出处）**，**背面 = 错步 + 错因 + 订正** ——
# 「我上次错在哪」比「正确答案」更值钱（这也是用户选 A+B 档的初衷）。
#
# 与别的来源同一个精神：**身份只由源数据决定**（错题 id）、**不出垃圾卡**
# （题干待补 / 背面会空 → 跳过并说清为什么）、**账本里存同步状态**（merge_cards）。
#
# `sim=true` 的卡（模拟/演示）打「模拟」标签，并且**进单独的牌组** ——
# Q2 的硬规矩①：模拟作答不许混进真实复习队列。

def mistake_card_id(mid: str) -> str:
    """错题卡的身份：`mk:<错题 id 的短哈希>`。

    为什么取哈希而不是把 `mid` 原样拿来用：`mid` 里有 `:` 与 `#`
    （`q:<lesson>#<qid>`），而 Anki 的媒体文件名是从卡片 id 派生的
    （`cp_<id>`，见 `sync_to_anki`）；短哈希更省事，也与 `thread_card_id` 一致。
    ★ 与"第几条错题"无关 —— 错题**是可以删的**（Q3/Q7 都能删），
    按序号当身份的话，删掉一条，后面每张卡的身份都会挪位。
    """
    import hashlib
    h = hashlib.sha1(str(mid or "").encode("utf-8")).hexdigest()[:12]
    return f"mk:{h}"


def mistake_cardable(r: dict) -> tuple[bool, str]:
    """这条错题够不够格做成卡（**宁可少一张，也别出一张没法回答的卡**）。

    两道闸门，对应实测踩过的两类垃圾卡：
      - **题干待补**（服务端取不到自测题）→ 正面写着「（题干待补）」，没法回答；
      - **错步/错因/订正一个字都没有** → 背面是空的，等于没有答案。
    两条都是"补完再来"就能过，所以跳过时要**说清缺什么**。
    """
    if not str(r.get("stem") or "").strip():
        return False, "题干待补 —— 先在错题本里补上题面，再跑 cards"
    if not any(str(r.get(k) or "").strip()
               for k in ("step_wrong", "cause", "fix")):
        return False, "错步 / 错因 / 订正一个字都没有 —— 背面会是空的"
    return True, ""


def _mk_list(items: list[tuple[str, str]]) -> str:
    """`[(标签, 内容)]` → `<ul>`，空的不印。"""
    lis = [f"<li><b>{_esc(k)}</b>：{_esc(v).replace(chr(10), '<br>')}</li>"
           for k, v in items if str(v or "").strip()]
    return f"<ul>{''.join(lis)}</ul>" if lis else ""


def render_mistake_front(r: dict) -> str:
    """错题卡正面：**题面 + 出处**（不写答案，也不写"我错过"之外的暗示）。"""
    stem = str(r.get("stem") or "").strip()
    if not stem:
        raise ValueError("render_mistake_front 收到空题面：这种卡应当在 mistake_cardable 被挡掉")
    out = [f"<b>❓ {_esc(stem).replace(chr(10), '<br>')}</b>"]
    where = []
    if str(r.get("origin") or "").strip():
        where.append(str(r["origin"]).strip())
    les = str(r.get("lesson") or "").strip()
    if les and les != "@manual":
        where.append(les)
    if int(r.get("page") or 0):
        where.append(f"第 {r['page']} 页")
    if where:
        out.append(f"<br><small>出处：{_esc(' · '.join(where))}</small>")
    return "\n".join(out)


def render_mistake_back(r: dict) -> str:
    """错题卡背面：**错步 + 错因 + 订正**（+ 再做一题），最后带出处与状态。"""
    out = ["<b>我上次错在哪</b>",
           _mk_list([("错步", str(r.get("step_wrong") or "")),
                     ("错因", (f"（{r['cause_kind']}）" if str(r.get("cause_kind") or "").strip()
                               else "") + str(r.get("cause") or "")),
                     ("订正", str(r.get("fix") or ""))])]
    redo = _mk_list([("再做一题", str(r.get("redo_stem") or "")),
                     ("答案", str(r.get("redo_answer") or ""))])
    if redo:
        out.append("<br><b>再做一题</b>")
        out.append(redo)
    log = r.get("review_log") or []
    if log:
        out.append("<br><small>复做历史：" + _esc(" · ".join(
            f"{x.get('at') or ''} {x.get('result') or ''}" for x in log)) + "</small>")
    out.append("<br><br><hr>")
    bits = [f"《{_esc(r.get('lesson') or '')}》" if str(r.get("lesson") or "").strip()
            else "（手工录入）"]
    if int(r.get("page") or 0):
        bits.append(f"第 {r['page']} 页")
    if str(r.get("origin") or "").strip():
        bits.append(_esc(r["origin"]))
    bits.append("状态：" + _esc(str(r.get("state") or "")))
    if r.get("sim"):
        bits.append("**模拟，不计入真实掌握**")
    out.append("<small>" + " · ".join(bits) + "</small>")
    return "\n".join(out)


def build_cards_from_mistakes(course: str, rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """**错题本** → 卡片（Q8 的第三个来源）。**本函数不联网、不调模型**。

    一条错题一张卡；`sim=true` 的进 `课程::<课程>::模拟` 牌组并打「模拟」标签
    （Q2 硬规矩①：模拟作答不许写进真实进度/常规队列）。
    """
    out: list[dict] = []
    skipped: list[dict] = []
    for r in rows or []:
        mid = str(r.get("id") or "")
        if not mid:
            continue
        ok, why = mistake_cardable(r)
        if not ok:
            skipped.append({"lecture": r.get("lesson") or "", "page": r.get("page") or 0,
                            "no": 0, "reason": f"错题 `{mid}`：{why}"})
            continue
        page = int(r.get("page") or 0)
        deck = f"课程::{course}::模拟" if r.get("sim") else f"课程::{course}"
        source = {"lecture": str(r.get("lesson") or ""), "file": "", "page": page,
                  "bbox": "", "kind": "mistake", "mid": mid,
                  "state": str(r.get("state") or ""), "sim": bool(r.get("sim"))}
        out.append({
            "id": mistake_card_id(mid),
            "deck": deck,
            "fields": {"Front": render_mistake_front(r),
                       "Back": render_mistake_back(r)},
            "tags": ["course-pipeline", course, str(r.get("lesson") or ""),
                     f"p{page}", "错题"] + (["模拟"] if r.get("sim") else []),
            "source": source,
            "crop": None,
            "img": None,
        })
    return out, skipped


# ---------------------------------------------------------------- 转写清洗
#
# 背景（用户实测发现）：ppt-deepreader 的 transcript 里**散文与公式混在一起**，而且
# 公式是「半成品记号」—— 它的 prompt 明确要求「向量就写『向量P』，不要用组合附加
# 符号（浏览器会渲染成方块）」，那是**为它自己的网页显示**做的妥协。实例：
#
#   当物体在转动参考系中还有相对运动时，除[惯性离心力外还会]出现科里奥利力。
#   向量F科 = -2m 向量ω × 向量v′ = 2m 向量v′ × 向量ω
#   F科 = 2m ω v′ sinθ
#
# 这串东西直接印在卡片正面很难看；而同一个批注的 `latex` 字段**是干净的**：
#   \vec{F}_{\text{科}}=-2m\,\vec{\omega}\times\vec{v}'=2m\,\vec{v}'\times\vec{\omega}
# 所以：把转写拆成「散文行 / 公式行」，公式行丢掉、改用 latex 渲染。

#: 公式行里常见的符号。
#: **刻意不含括号** —— `[` `]` `(` `)` 在中文散文里太常见
#: （deepreader 用 `[...]` 标记不确定处），算进去会把散文误判成公式。
_MATH_CHARS = set("=×·÷±∓∑∫√∞≈≠≤≥→←↔∂∆∇^_/\\|<>+-−*'′″")
#: 出现这些词就基本确定是公式行（deepreader 用「向量X」代替 \vec{X}）
_MATH_WORDS = ("向量", "sin", "cos", "tan", "cot", "log", "ln", "lim", "max", "min")
#: LaTeX 片段（\\hat / \\vec / \\frac …）—— 出现了必然是公式
_LATEX_CMD = re.compile(r"\\[a-zA-Z]{2,}")


def _is_combining(ch: str) -> bool:
    """组合附加符号。

    重点：U+20D7（组合右箭头）是「向量箭头」——deepreader 的 prompt 要求尽量别用
    （浏览器会渲染成方块），但它仍然会漏出来，实测就有「即 P⃗ = m g⃗」这种。
    不认它，这一行就会被误当成散文。
    """
    o = ord(ch)
    return 0x0300 <= o <= 0x036F or 0x20D0 <= o <= 0x20FF or 0x1AB0 <= o <= 0x1AFF


def looks_like_formula(line: str) -> bool:
    """判断转写里的一行是不是「公式行」而非散文。"""
    s = (line or "").strip()
    if not s:
        return False
    if any(w in s for w in _MATH_WORDS):
        return True
    if _LATEX_CMD.search(s):
        return True
    math = sum(1 for ch in s if ch in _MATH_CHARS or _is_combining(ch))
    if math == 0:
        return False
    cjk = sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff")
    if cjk <= 4:
        return True
    # 中文更多时：数学符号足够密（≥3）仍然算公式行
    # （例如「(x_i,y_i) y_i-\hat y_i（紫色箭头向右）」这种带中文标注的公式）
    return math >= 3


def split_transcript(transcript: str) -> tuple[str, list[str]]:
    """把转写拆成 ``(散文, [公式行, ...])``。

    散文保留给正面当语境；公式行只用于判断"有没有公式"——
    真正要显示时用 `latex` 字段（那是规范的 LaTeX）。
    """
    prose_lines: list[str] = []
    formula_lines: list[str] = []
    for raw in (transcript or "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        (formula_lines if looks_like_formula(line) else prose_lines).append(line)
    return "\n".join(prose_lines), formula_lines


def latex_blocks(latex: str) -> list[str]:
    """把 latex 字段拆成一条条独立公式（deepreader 用空行分隔多条）。"""
    out: list[str] = []
    for chunk in (latex or "").split("\n\n"):
        c = chunk.strip()
        if c:
            out.append(c)
    return out


def render_front(transcript: str, question: str, latex: str = "") -> str:
    """正面：语境（散文 + 规范公式）+ 当时的问题。

    **绝不再伪造通用问题**。第一版在 question 为空时塞了一句
    「❓ 这一块讲的是什么？」，配上模型对模糊图片的描述 →
    做出无法作答的垃圾卡（用户实测发现）。现在 question 为空直接报错，
    由 build_cards 的闸门提前挡掉。
    """
    q = (question or "").strip()
    if not q:
        raise ValueError(
            "render_front 收到空问题：没有题目的卡片没有训练意义，"
            "应当在 build_cards 里就被 has_question() 挡掉。"
        )
    prose, formula_lines = split_transcript(transcript)
    blocks = latex_blocks(latex)

    out: list[str] = []
    if prose:
        out.append(f'<div class="ctx">{_esc(prose).replace(chr(10), "<br>")}</div>')
        out.append("<br>")
    if blocks:
        # 有规范 LaTeX 就用它；转写里的「向量F科」那种半成品记号不再上卡面
        for b in blocks:
            out.append(f"\\[{_esc(b)}\\]")
        out.append("<br>")
    elif not prose and formula_lines:
        # 没有 latex 可用时的退路：至少把公式行原样给出，别让正面空着
        out.append(f'<div class="ctx">{_esc(chr(10).join(formula_lines)).replace(chr(10), "<br>")}</div>')
        out.append("<br>")
    out.append(f"<b>❓ {_esc(q)}</b>")
    return "\n".join(out)


def render_back(explanation: str, latex: str, source: dict, thread_qa: dict | None = None) -> str:
    """背面：解答（+ 公式 + 出处）。追问卡把上一轮的解答也带上，保持自足。"""
    out: list[str] = []
    if thread_qa and thread_qa.get("prefix_answer"):
        out.append(f'<div class="ctx">{_esc(thread_qa["prefix_answer"])}</div><br>')
    out.append(_esc(explanation).replace("\n", "<br>"))
    if latex:
        out.append("<br><br>")
        out.append(f"\\[{_esc(latex)}\\]")
    out.append("<br><br><hr>")
    out.append(f'<small>出处：《{_esc(source.get("lecture", ""))}》'
               f'第 {source.get("page", "?")} 页'
               + (f' · 框选 {_esc(source.get("bbox", ""))}' if source.get("bbox") else "")
               + f'</small>')
    return "\n".join(out)


#: 「这段 transcript 其实是模型在描述画面、而不是在转写原文」的信号词。
#: 实测样本：第 34 页的 transcript 是「画面上部是前序内容的截断局部…无法辨认完整公式…」——
#: 模型自己都说读不出来，把它当语境放进正面毫无意义。
_DESC_MARKERS = (
    "无法辨认", "无法完整辨认", "无法看清", "残段", "截断局部",
    "画面最右", "画面左上", "可见文字为", "露出",
)


def is_descriptive(transcript: str) -> bool:
    """判断转录是不是「对画面的描述」而非原文。"""
    t = transcript or ""
    return any(m in t for m in _DESC_MARKERS)


def has_question(ann: dict) -> bool:
    """这条批注有没有**真问题**。

    ppt-deepreader 允许留空提问（＝"解释这一块"）。那种批注没有题目，
    硬做成卡就会出现「❓ 这一块讲的是什么？」配一段模糊图片描述 —— 无法作答。
    实测踩过：9 张卡里有 2 张是这种垃圾卡（question 均为空）。
    """
    return bool((ann.get("question") or "").strip())


def build_cards(course: str, lecture_id: str, source_file: str,
                annotations: list[dict], slug: str,
                crop_dir: str | None = None,
                question_provider=None) -> tuple[list[dict], list[dict]]:
    """一组批注 → (卡片列表, 被跳过的批注列表)。**本函数不联网**。

    两类批注两种处理：

      1. **有真问题**（用户自己问的）→ 直接用他的问题，语境优先用讲义原文。
      2. **没有真问题**（「留空＝解释这块」）→ 若给了 `question_provider`，
         就**用 AI 从解答反推一道题**；反推失败（或没给 provider）就跳过。

    `question_provider(ann) -> dict | None`，应返回 `{"question": str, ...}`。
    把它做成注入的回调而不是在这里直接调 API，是为了让 build_cards 保持纯函数、
    测试可以离线跑。
    """
    out: list[dict] = []
    skipped: list[dict] = []
    deck = f"课程::{course}"

    for ann in annotations:
        page = int(ann.get("page", 0))
        no = int(ann.get("no", 0))
        bbox = ann.get("bbox") or []
        bbox_s = "[" + ", ".join(f"{float(x):.3f}" for x in bbox) + "]" if bbox else ""
        tr = ann.get("transcript", "")
        expl = ann.get("explanation", "")
        latex = ann.get("latex", "")
        source = {"lecture": lecture_id, "file": source_file, "page": page, "bbox": bbox_s}
        crop = os.path.join(crop_dir, f"p{page:03d}.jpg") if crop_dir else None

        # 转录是「画面描述」时不当语境（否则会把模型对模糊图的描述塞进题面）
        context = "" if is_descriptive(tr) else tr

        if has_question(ann):
            # ---- 用户自己问的 ----
            out.append({
                "id": card_id(ann.get("_sha1", ""), page, no),
                "deck": deck,
                "fields": {
                    "Front": render_front(context, ann.get("question", ""), latex),
                    "Back": render_back(expl, latex, source),
                },
                "tags": ["course-pipeline", course, lecture_id, f"p{page}"],
                "source": {**source, "kind": "user"},
                "crop": crop if (crop and os.path.exists(crop)) else None,
            })
        elif question_provider is not None:
            # ---- 没提问 → 用 AI 从解答反推 ----
            gen = question_provider(ann) or {}
            q = (gen.get("question") or "").strip()
            if not q:
                skipped.append({"page": page, "no": no, "lecture": lecture_id,
                                "reason": "AI 反推题目失败：" + (gen.get("reason") or "未知")})
                continue
            out.append({
                "id": card_id(ann.get("_sha1", ""), page, no),
                "deck": deck,
                "fields": {
                    "Front": render_front("", q),        # 出题卡不给语境，避免泄题
                    "Back": render_back(expl, latex, source),
                },
                "tags": ["course-pipeline", course, lecture_id, f"p{page}", "AI出题"],
                "source": {**source, "kind": "ai",
                           "model": gen.get("model", ""), "tokens": gen.get("tokens", 0)},
                "crop": None,
            })
        else:
            skipped.append({"page": page, "no": no, "lecture": lecture_id,
                            "reason": "无提问（留空＝解释这块）且未启用 AI 出题"})
            continue

        # 追问也各成一张卡（有真问题的才做）
        for i, t in enumerate(ann.get("thread") or [], start=1):
            if not isinstance(t, dict):
                continue
            if not (t.get("q") or "").strip():
                skipped.append({"page": page, "no": no, "lecture": lecture_id,
                                "reason": f"追问 #{i} 无提问"})
                continue
            out.append({
                "id": card_id(ann.get("_sha1", ""), page, no, i),
                "deck": deck,
                "fields": {
                    "Front": render_front(context, t.get("q", ""), latex),
                    "Back": render_back(t.get("a", ""), "", source),
                },
                "tags": ["course-pipeline", course, lecture_id, f"p{page}", "追问"],
                "source": {**source, "kind": "user"},
                "crop": None,
            })
    return out, skipped


# ---------------------------------------------------------------- 账本

def cards_ledger_path(library_root: str) -> str:
    return os.path.join(library_root, ".ledger", "cards.json")


def load_cards(library_root: str) -> dict:
    d = load_json(cards_ledger_path(library_root), None)
    return d if d else {"version": 1, "by_id": {}}


def save_cards(library_root: str, data: dict) -> None:
    data["version"] = 1
    from ledger import atomic_write_json
    atomic_write_json(cards_ledger_path(library_root), data)


#: 这些字段是「同步状态」，不是卡片内容 —— 重新构建的卡里没有它们，
#: 合并时必须原样保留。丢掉的话每次都会误判"内容变了"而重复更新 Anki（踩过）。
_SYNC_STATE_KEYS = ("anki_note_id", "synced_fields")


def merge_cards(library_root: str, new_cards: list[dict]) -> tuple[dict, list[str]]:
    """把新卡并入账本。

    两条铁律：
      - **保留同步状态**（`anki_note_id` / `synced_fields`）——否则重跑会重复制卡、
        或每次都误判内容变化；
      - **其余字段一律以新构建的为准** —— 早先版本在"字段没变"时保留旧条目，
        结果新加的元数据（如 source.kind）永远进不去，账本和代码脱节（也踩过）。
    """
    data = load_cards(library_root)
    by_id = data.setdefault("by_id", {})
    report: list[str] = []
    added = updated = 0
    for c in new_cards:
        old = by_id.get(c["id"]) or {}
        merged = dict(c)
        for k in _SYNC_STATE_KEYS:
            if old.get(k) is not None:
                merged[k] = old[k]
        if not old:
            added += 1
        elif old != merged:
            updated += 1
        else:
            continue
        by_id[c["id"]] = merged
    report.append(f"[cards] 新增 {added} 张，更新 {updated} 张，账本共 {len(by_id)} 张")
    return data, report


def remembered_notetype(data: dict) -> str:
    """账本里记住的上次同步实际用的笔记类型；没记过返回 ""。

    为什么需要：`export_tsv` 的 `#notetype` 必须与目标 Anki 里真实存在的
    类型一致。中文版 Anki 没有 `Basic`（叫「问答题」），Anki 没开的时候
    探不到 —— 但「上次同步成功用的是哪个类型」这件事账本知道，不该丢。
    """
    v = data.get("notetype")
    return v if isinstance(v, str) and v.strip() else ""


def export_tsv(cards: list[dict], path: str, notetype: str = "Basic",
               deck: str = "课程") -> None:
    """导出成 Anki 可直接导入的文本（制表符分隔）。

    手工导入是 AnkiConnect 不可用时的退路 —— 不联网、不开 Anki 也能用。

    `notetype` 必须与目标 Anki 里真实存在的笔记类型一致：中文版 Anki 没有
    `Basic` 这个名字（叫「问答题」），表头写错导入会失败或建出错误的类型。
    调用方应先用 AnkiConnect 探测；探测不到才退回 `Basic`。
    """
    lines = ["#separator:tab", "#html:true",
             f"#notetype:{notetype}",
             f"#deck:{deck}",
             "#tags column:4"]
    for c in cards:
        front = c["fields"]["Front"].replace("\t", " ").replace("\n", " ")
        back = c["fields"]["Back"].replace("\t", " ").replace("\n", " ")
        tags = " ".join(c["tags"]).replace("\t", " ")
        lines.append(f"{front}\t{back}\t{c['deck']}\t{tags}")
    atomic_write_text(path, "\n".join(lines) + "\n")


def prune_cards(library_root: str, valid_ids: set[str]) -> list[dict]:
    """把「按当前规则不该存在」的卡从账本里删掉，返回被删的条目。

    为什么需要：规则会演进（例：实测发现「没有提问的批注不该制卡」，
    于是 2 张垃圾卡必须退场）。不清理的话账本和 Anki 会永远留着它们。
    """
    data = load_cards(library_root)
    by_id = data.get("by_id", {})
    removed = [by_id[k] for k in list(by_id) if k not in valid_ids]
    for k in [k for k in by_id if k not in valid_ids]:
        del by_id[k]
    if removed:
        save_cards(library_root, data)
    return removed


def reset_deck(library_root: str, deck: str) -> int:
    """清空牌组并重置账本里的 note id，返回删除的卡片数。

    用途：制卡规则变更后做**彻底重建**。因为 Anki 的 note id 只在推送成功那一刻
    才写进账本 —— 如果账本里的 id 中途丢了（实测被一个写坏的测试毁掉过一条），
    就没法按 id 精确删除，只能整组重建。
    """
    ac = AnkiConnect()
    if not ac.available():
        raise AnkiError("AnkiConnect 不可用，无法重建牌组")
    ids = ac.invoke("findNotes", query=f'"deck:{deck}"') or []
    ac.delete_notes(ids)
    data = load_cards(library_root)
    for v in data.get("by_id", {}).values():
        v.pop("anki_note_id", None)
    save_cards(library_root, data)
    return len(ids)


# ---------------------------------------------------------------- AnkiConnect

class AnkiError(RuntimeError):
    pass


class AnkiConnect:
    """AnkiConnect 的极简客户端（标准库，无依赖）。

    只在 Anki 运行时可用 —— 它监听 127.0.0.1:8765。
    """

    def __init__(self, url: str = ANKI_URL, timeout: float = 15.0):
        self.url = url
        self.timeout = timeout

    def invoke(self, action: str, **params: Any) -> Any:
        payload = json.dumps({"action": action, "version": ANKI_VERSION,
                              "params": params}).encode("utf-8")
        req = urllib.request.Request(self.url, data=payload,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                res = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, OSError) as e:
            raise AnkiError(f"连不上 AnkiConnect（{self.url}）：{e}。Anki 开了吗？") from e
        if res.get("error"):
            raise AnkiError(f"AnkiConnect 报错：{res['error']}")
        return res.get("result")

    def available(self) -> bool:
        try:
            self.invoke("version")
            return True
        except AnkiError:
            return False

    def model_names(self) -> list[str]:
        return self.invoke("modelNames") or []

    def model_field_names(self, model: str) -> list[str]:
        return self.invoke("modelFieldNames", modelName=model) or []

    def pick_basic_model(self, preferred: str | None = None) -> tuple[str | None, dict[str, str]]:
        """挑一个「正/反两面」的笔记类型，并返回**字段名映射**。

        两个实测踩到的坑（中文版 Anki）：
          1. **类型名不是 Basic** —— 叫「问答题」，还有「填空题」「图片遮盖」等；
          2. **字段名也不是 Front/Back** —— 是「正面/背面」。

        所以：按**字段**判断（中英都认），并把我们的 Front/Back 映射到实际字段名。
        返回 (类型名, {"Front": 实际字段, "Back": 实际字段})；找不到返回 (None, {})。
        """
        #: 逻辑字段 → 各语言下的实际字段名（按优先级）
        aliases = {
            "Front": ("Front", "正面"),
            "Back": ("Back", "背面"),
        }

        names = self.model_names()
        if not names:
            return None, {}

        order = ([preferred] if preferred and preferred in names else []) + names
        for cand in order:
            try:
                fns = set(self.model_field_names(cand))
            except AnkiError:
                continue
            mapping: dict[str, str] = {}
            for logical, alts in aliases.items():
                for a in alts:
                    if a in fns:
                        mapping[logical] = a
                        break
            if len(mapping) == 2:
                return cand, mapping
        return None, {}

    def ensure_deck(self, name: str) -> None:
        self.invoke("createDeck", deck=name)

    def store_media(self, filename: str, path: str) -> bool:
        try:
            self.invoke("storeMediaFile", filename=filename, path=path)
            return True
        except AnkiError:
            return False

    def add_notes(self, notes: list[dict]) -> list:
        return self.invoke("addNotes", notes=notes) or []

    def update_note_fields(self, note_id: int, fields: dict[str, str]) -> None:
        """更新已有 note 的字段。

        为什么必须有：只推新卡远远不够 —— **卡片内容是会随规则改进而变化的**
        （实测：正面从「向量F科 = -2m 向量ω × …」这种半成品记号，
         改成用 latex 字段渲染的规范公式）。不做这一步的话，账本更新了、
        Anki 里却永远停在旧版，用户看到的是过期内容。
        """
        self.invoke("updateNoteFields", note={"id": int(note_id), "fields": fields})

    def delete_notes(self, note_ids: list[int]) -> None:
        if note_ids:
            self.invoke("deleteNotes", notes=list(note_ids))


def fields_fingerprint(card: dict) -> str:
    """卡片内容指纹：用来判断「Anki 里那张是不是已经过时了」。

    只算正反面文字，**不算 deck/tags** —— 那些改了不值得动 Anki 里的 note；
    配图名由卡片 id 决定，也不会变。
    """
    return content_hash(card.get("fields") or {})


def to_anki_note(card: dict, model: str, field_map: dict[str, str],
                 media_name: str | None = None) -> dict:
    """卡片 → AnkiConnect 的 note。字段名按 field_map 映射（中文版是 正面/背面）。"""
    front = card["fields"]["Front"]
    back = card["fields"]["Back"]
    if media_name:
        back = back + f'<br><img src="{media_name}">'
    fields = {
        field_map["Front"]: front,
        field_map["Back"]: back,
    }
    return {
        "deckName": card["deck"],
        "modelName": model,
        "fields": fields,
        "tags": card["tags"],
        "options": {"allowDuplicate": False, "duplicateScope": "deck"},
    }


def sync_to_anki(library_root: str, cards: list[dict], model: str | None = None,
                 with_images: bool = True) -> list[str]:
    """把还没推过的卡送进 Anki。返回报告行。"""
    report: list[str] = []
    ac = AnkiConnect()
    if not ac.available():
        return ["[warn] AnkiConnect 不可用 —— 请先打开 Anki（它监听 127.0.0.1:8765）"]

    models = ac.model_names()
    use_model, field_map = ac.pick_basic_model(model)
    if not use_model:
        return ["[error] Anki 里找不到「有正反两面字段」的笔记类型"
                f"（现有：{', '.join(models) or '无'}）—— 先在 Anki 里建一个"]
    report.append(f"[anki ] 笔记类型：**{use_model}**"
                  f"（字段映射 {'/'.join(field_map.values())}）"
                  f"  ← 按字段自动挑，不靠名字猜（中文版没有 Basic 这个名）")

    data = load_cards(library_root)
    by_id = data["by_id"]

    # 记住这次实际用的笔记类型。Anki 不开时导出的 TSV 全靠它 ——
    # 否则中文版用户只能拿到 `Basic`（中文 Anki 里根本没这个类型，导入会踩坑）。
    notetype_changed = data.get("notetype") != use_model
    data["notetype"] = use_model

    # 分三堆：新卡（推）、内容变了的旧卡（更新）、没变的（跳过）
    to_add: list[dict] = []
    to_update: list[dict] = []
    for c in cards:
        rec = by_id.get(c["id"], {})
        nid = rec.get("anki_note_id")
        if not nid:
            to_add.append(c)
        elif rec.get("synced_fields") != fields_fingerprint(c):
            # 账本里内容变了，但 Anki 里还是旧的 —— 必须更新过去
            to_update.append(c)

    if not to_add and not to_update:
        if notetype_changed:
            save_cards(library_root, data)   # 没啥可推，但类型得留下
        report.append("[anki ] 没有新卡、也没有内容变化（都已同步过）")
        return report

    for deck in sorted({c["deck"] for c in to_add + to_update}):
        ac.ensure_deck(deck)

    # ---- 新建 ----
    ok = fail = 0
    if to_add:
        notes = []
        for c in to_add:
            media = None
            # ★ 卡的配图：优先用**自动搜来的那张**（webimg），其次才是框选裁剪图。
            #   媒体名用卡 id 派生 —— 与既有 crop 行为一致（幂等、不重名）。
            pic = c.get("img") or c.get("crop")
            if with_images and pic:
                ext = os.path.splitext(str(pic))[1].lower() or ".jpg"
                fname = f"cp_{c['id'].replace(':', '_')}{ext}"
                if ac.store_media(fname, pic):
                    media = fname
            notes.append(to_anki_note(c, use_model, field_map, media))
        try:
            ids = ac.add_notes(notes)
        except AnkiError as e:
            return report + [f"[error] 推送失败：{e}"]
        for c, nid in zip(to_add, ids):
            if nid:
                by_id[c["id"]]["anki_note_id"] = nid
                by_id[c["id"]]["synced_fields"] = fields_fingerprint(c)
                ok += 1
            else:
                fail += 1

    # ---- 更新内容变了的旧卡 ----
    upd = upd_fail = 0
    for c in to_update:
        nid = by_id[c["id"]]["anki_note_id"]
        fields = to_anki_note(c, use_model, field_map)["fields"]
        try:
            ac.update_note_fields(nid, fields)
            by_id[c["id"]]["synced_fields"] = fields_fingerprint(c)
            upd += 1
        except AnkiError:
            upd_fail += 1

    save_cards(library_root, data)
    if to_add:
        report.append(f"[anki ] 新建 {ok} 张" + (f"，失败 {fail} 张" if fail else ""))
    if to_update:
        report.append(f"[anki ] 更新 {upd} 张内容变化过的旧卡"
                      + (f"，失败 {upd_fail} 张" if upd_fail else ""))
    return report
