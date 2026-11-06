# -*- coding: utf-8 -*-
"""本地服务的测试 —— 重点是**阶梯的判定逻辑**，那是"交互式追问"的核心。

为什么必须测：用户原话「**交互式必须要做**」，而交互式的价值全在
"默认不直接给答案、先反问他"这一条上。判定错了（比如把实质回答误判成卡壳），
就会在第二轮直接把答案倒给他 —— 那跟以前没有区别（实测：他那 12 次追问
每次都是直接给答案，读完就忘，只产出 13 张卡、0 条笔记）。

不启真服务：只测纯函数与账本写入，避免测试挂住端口。
跑法：python tests/test_serve.py
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import sys
import tempfile
from unittest.mock import patch

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "src"))
import serve as V  # noqa: E402
import study as S  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


def _try_gbk(raw: bytes) -> str:
    """.bat 能不能按 GBK 解开（cmd 就是按系统 ANSI 码页读它的）。解不开返回空串。"""
    try:
        return raw.decode("gbk")
    except UnicodeDecodeError:
        return ""


# ---------------------------------------------------------------- 1 卡壳判定

for t in ("不知道", "不会", "答不上来", "想不出来", "没思路", "我放弃", "算了",
          "   ", "?", "……", "太难了", "别问了"):
    check(f"算卡壳：{t!r}", V.is_stall(t), f"is_stall={V.is_stall(t)}")

for t in ("脂筏把信号分子浓缩在一起，所以效率高",
          "我猜是因为它富含胆固醇",
          "脂筏上有 GPCR 这类受体",
          "我觉得是浓缩效应，但不确定特异性那部分",
          "能" * 3):
    check(f"不算卡壳（有实质内容）：{t[:16]!r}", not V.is_stall(t),
          f"is_stall={V.is_stall(t)}")

check("★ 「不确定」这种**有内容的犹豫**不算卡壳（否则会把思考误判成放弃）",
      not V.is_stall("我不太确定，可能是浓缩效应吧"), )

# ---------------------------------------------------------------- 2 硬开关

for t in ("别问了直接讲", "直接讲吧", "给答案", "告诉我吧", "别绕了"):
    check(f"硬开关命中：{t!r}", V.wants_answer(t))
check("普通问题不触发硬开关", not V.wants_answer("脂筏为什么能当信号转导平台？"))
check("★ 硬开关优先于阶梯：他明说了就直接给答案，不跟他绕",
      V.wants_answer("太难了，直接讲"))

# ---------------------------------------------------------------- 3 追问 prompt

p1 = V.build_ask_prompt("课件原文……", "他框选的一段", "为什么？", [], 27)
check("prompt 含课件原文（AI 必须有依据）", "课件原文" in p1)
check("prompt 含他框选的那一段", "他框选的一段" in p1)
check("prompt 含他的提问", "为什么？" in p1)
check("首次追问时卡壳数为 0", "连续卡壳 0 次" in p1)

hist = [{"role": "assistant", "text": "你觉得呢？"},
        {"role": "user", "text": "不知道", "stall": True},
        {"role": "assistant", "text": "再想想原文最后一句"},
        {"role": "user", "text": "不会", "stall": True}]
p2 = V.build_ask_prompt("X", "", "还是不会", hist, 27)
check("★ prompt 里报出**连续卡壳次数**（AI 靠它决定该不该给答案）",
      "连续卡壳 2 次" in p2, p2[-120:])
check("  把之前的来回也带进去", "你觉得呢？" in p2 and "再想想原文最后一句" in p2)
check("  没有框选时给兜底文案（不硬塞空串）", "没框选" in V.build_ask_prompt("X", "", "q", [], 1))
check("  历史过长时只取最近 8 条（不无限膨胀）",
      V.build_ask_prompt("X", "", "q",
                         [{"role": "user", "text": f"第{i}轮" * 5, "stall": False}
                          for i in range(20)], 1).count("第0轮") == 0)

# ---------------------------------------------------------------- 4 账本直写

ROOT = os.path.join(tempfile.gettempdir(), "course-pipeline-serve", str(os.getpid()))


def _cleanup() -> None:
    shutil.rmtree(ROOT, ignore_errors=True)
    p = os.path.dirname(ROOT)
    try:
        if os.path.isdir(p) and not os.listdir(p):
            os.rmdir(p)
    except OSError:
        pass


import atexit  # noqa: E402
atexit.register(_cleanup)

LIB = os.path.join(ROOT, "某课")
os.makedirs(LIB, exist_ok=True)
LES = "某课:讲次:节:survey"

r = V.record("/api/mark", "mark", {"lesson": LES, "at": "t1",
                                   "mark": {"p": 27, "r": [1.0, 2.0, 3.0, 4.0],
                                            "q": "脂筏算不算细胞器？"}}, LIB)
check("★ 标记能**直接进账本**（这就是「一键式」）", r.get("ok"), str(r))
d = S.load_study(LIB)
check("  账本里查得到",
      d["lessons"][LES]["marks"][0]["q"] == "脂筏算不算细胞器？",
      json.dumps(d["lessons"], ensure_ascii=False)[:160])

V.record("/api/grade", "grade", {"lesson": LES, "at": "t2", "mode": "ask-first",
                                 "qid": "C03.16#0", "grade": "mid"}, LIB)
d = S.load_study(LIB)
check("★ 自评也能直接进账本",
      d["lessons"][LES]["grades"] == {"C03.16#0": "mid"},
      str(d["lessons"][LES]["grades"]))
# ★ 错题本的 A 档入口（判据 ../../.ai-memory/mistakes-req.md Q3）：🤔/❌ 的**同时**
#   落一条错题骨架 —— 这一层不调模型，题面从账本里的自测题现取（没有就留空）。
import mistakes as MS  # noqa: E402
_mis = MS.list_of(LIB)
check("★ 自评「🤔 不确定」时同时进错题本（待确认）",
      len(_mis) == 1 and _mis[0]["state"] == "待确认",
      str([(x["id"], x["state"]) for x in _mis]))
check("  记下了它是从哪一档进来的（否则推不出「待确认」）",
      _mis[0]["grade"] == "mid" and _mis[0]["src_kind"] == "self", str(_mis[0])[:120])

check("缺 lesson 时明确报错、不炸",
      not V.record("/api/mark", "mark", {"mark": {"p": 1}}, LIB).get("ok"))
check("未知类型明确报错",
      not V.record("/x", "什么鬼", {"lesson": LES}, LIB).get("ok"))

# 直写与"导出再导入"必须落成**同一份账本**（否则一键式与离线两条路会分叉）
one = {"lesson": LES, "mode": "survey", "exported_at": "t3",
       "marks": [{"p": 27, "r": [1.0, 2.0, 3.0, 4.0], "q": "脂筏算不算细胞器？"}]}
d2 = S.load_study(LIB)
rep = S.import_export(LIB, d2, one)
check("★ 直写过的标记再用导出导入一次 → 认得出是重复（两条路同一份账本）",
      any("重复跳过 1 处" in x for x in rep), str(rep))

# ---------------------------------------------------------------- 4b 追问来回要能查看

# 用户原话：「那我在**哪里查看**我和 ai 的交互和反问呢」——
# 在这之前，阶梯的来回只活在浏览器一个小面板里、服务端只在内存里，
# **一个字都没进账本**，关掉就没了（又变回"读完就忘"）。
V.study.append_ladder(LIB, LES, 27, "脂筏为什么能当信号转导平台？",
                      "你框那段里，脂筏富含的是哪两类成分？", stalls=0)
V.study.append_ladder(LIB, LES, 27, "不知道",
                      "那我们缩小一点，先说说细胞膜的主要成分是什么？", stalls=1)
V.study.append_ladder(LIB, LES, 27, "脂筏为什么能当信号转导平台？",
                      "你框那段里，脂筏富含的是哪两类成分？", stalls=0)   # 同一轮重复
got = S.ladder_of(LIB)
check("★ 追问来回能存进账本、也能读回来", len(got) == 2, str(len(got)))
check("★ 记下了「我问的」与「AI 回的」原文",
      any(x["q"] == "不知道" and "缩小一点" in x["a"] for x in got),
      json.dumps(got, ensure_ascii=False)[:180])
check("  带上了卡壳次数（阶梯靠它决定给不给答案）",
      any(x["stalls"] == 1 for x in got))
check("  同一轮重复调用不重复记", len([x for x in got if x["q"] == "不知道"]) == 1)
check("  按 lesson 过滤", len(S.ladder_of(LIB, LES)) == 2
      and S.ladder_of(LIB, "别的课") == [])
V.study.append_ladder(LIB, LES, 1, "  ", "x")
check("空问题不记（不产生垃圾条目）", len(S.ladder_of(LIB)) == 2)

# ★ 实测踩到"读回来是空的"：服务端没传 course 时把**库根**当成课程目录，
#   去找 <库根>/.ledger/study.json（不存在）。库根与课程目录两种都要能吃。
ROOT2 = os.path.join(ROOT, "库根")
shutil.rmtree(ROOT2, ignore_errors=True)
os.makedirs(os.path.join(ROOT2, "课A"), exist_ok=True)
V.study.append_ladder(os.path.join(ROOT2, "课A"), "课A:讲:节:x", 3, "问题甲", "回答甲")
check("★ 传库根也能读到（自动扫每门课）", len(S.ladder_of(ROOT2)) == 1,
      str(S.ladder_of(ROOT2)))
check("  传课程目录也能读到", len(S.ladder_of(os.path.join(ROOT2, "课A"))) == 1)
check("  课程里有 ladder 字段（不是只存在内存）",
      bool(S.load_study(os.path.join(ROOT2, "课A"))["lessons"]["课A:讲:节:x"].get("ladder")))

# ---------------------------------------------------------------- 4b2 子对话
# 用户原话：「我希望制作成**子对话**的形式……**可以之后再调出来读**」。
# 光有平铺的来回列表，读起来是一串孤立的问答；带上 tid，同一段对话的来回
# 才能重新拼回去 —— 几个月后点开还能从头读到尾，还能接着往下问。
V.study.append_ladder(LIB, LES, 27, "那胆固醇在里头干嘛？", "你觉得它凭什么待在膜里？",
                      tid="m27-11_22_33_44")
V.study.append_ladder(LIB, LES, 27, "还是不懂", "那我们缩小一点，先看膜的成分。",
                      stalls=1, tid="m27-11_22_33_44")
V.study.append_ladder(LIB, LES, 40, "另一段对话", "先说第一个。",
                      tid="m40-5_6_7_8")
V.study.append_ladder(LIB, LES, 40, "另一段对话", "先说第一个。", tid="m40-9_9_9_9")
th = S.threads_of(LIB, LES)
check("★ 同一段对话的来回拼回一起（不是平铺的流水账）",
      any(x["tid"] == "m27-11_22_33_44" and x["n"] == 2 for x in th),
      json.dumps(th, ensure_ascii=False)[:200])
check("★ 标题 = 这段对话的**第一个问题**",
      any(x["tid"] == "m27-11_22_33_44"
          and x["title"] == "那胆固醇在里头干嘛？" for x in th))
check("  页号、轮数、首末时间都带上了（卡片上要显示）",
      all(x["page"] and x["n"] and x["at"] and x["at_end"] for x in th))
check("★ 不同的框 = 不同的子对话（不会串成一段）",
      len([x for x in th if x["tid"].startswith("m40-")]) == 2)
check("★ 最新的那段排最前（先看刚聊的）",
      th[0]["tid"] == "m40-9_9_9_9", th[0]["tid"])
check("★ tid 不同的同样问答**各记一条**（去重键里必须含 tid）",
      len([x for x in S.ladder_of(LIB, LES) if x["q"] == "另一段对话"]) == 2)
# 功能上线前记的老账本没有 tid —— 按**页**归段。这不是凑数：老界面的会话键
# 就是「节:第N页」，一页本来就只有一段对话流；硬按"一条一段"拆的话，
# 以前 8 轮对话会变成 8 张单轮卡片，比平铺列表还难读。
check("★ 老账本（没 tid）按**页**归段（对上老界面「一页一段对话」）",
      len([x for x in th if x["tid"] == "@p27" and x["n"] == 2]) == 1,
      str([(x["tid"], x["n"]) for x in th]))
check("  而且标题仍然是这段的第一问",
      any(x["tid"] == "@p27" and x["title"] == "脂筏为什么能当信号转导平台？"
          for x in th))

# 「接着问」靠它：把老对话从账本读回来喂给 AI（内存里的会话重启就没了）
h = V.seed_hist(LIB, LES, "m27-11_22_33_44")
check("★ seed_hist 把一段老对话读回来（隔几个月也能接着问）",
      [x["text"] for x in h] == ["那胆固醇在里头干嘛？", "你觉得它凭什么待在膜里？",
                                 "还是不懂", "那我们缩小一点，先看膜的成分。"],
      json.dumps(h, ensure_ascii=False)[:200])
check("  读回来的来回带着「卡壳」判定（阶梯的计数才不会清零）",
      any(x.get("stall") for x in h if x["role"] == "user"))
check("  要是不存在的 tid → 空表，不炸", V.seed_hist(LIB, LES, "根本没这段") == [])
check("  空 tid → 空表（不去扫整个库）", V.seed_hist(LIB, LES, "") == [])

# ---------------------------------------------------------------- 4b3 接着哪一段问
# 真调 ask_once，但把**引擎换掉** —— 不联网、不烧 key。
# 盯的是「换 tid = 换一段对话」这条：客户端点了「接着问」，
# 服务端必须把**那一段**的来回从账本捞回来喂给 AI，而不是张冠李戴。
_chat, _avail, _strip = V.engine.chat, V.engine.available, V.engine.strip_think
_prompts: list[str] = []
V.engine.available = lambda *a, **k: (True, "ok")
V.engine.strip_think = lambda s: (s or "").strip()


def _fake_chat(system, prompt, **kw):
    _prompts.append(prompt)
    return ("你先说说膜上都有哪些成分？", {})


V.engine.chat = _fake_chat
try:
    r1 = V.ask_once(ROOT, {"session": "s1", "lesson": LES, "page": 27,
                          "question": "那胆固醇到底干嘛的？", "tid": "m27-11_22_33_44"})
    check("★ 追问把这一段对话的编号回给前端（卡片才摆得对）",
          r1.get("ok") and r1.get("tid") == "m27-11_22_33_44", str(r1)[:140])
    check("★ 接着一段**老**对话问：服务端从账本把前面的来回捞回来喂给 AI",
          "那胆固醇在里头干嘛？" in _prompts[-1] and "还是不懂" in _prompts[-1],
          _prompts[-1][-260:])
    check("  新的一轮记进**同一段**（不是另起一段）",
          any(x.get("tid") == "m27-11_22_33_44" and x["q"] == "那胆固醇到底干嘛的？"
              for x in S.ladder_of(LIB, LES)))

    V.ask_once(ROOT, {"session": "s1", "lesson": LES, "page": 40,
                     "question": "换成另一段了", "tid": "m40-9_9_9_9"})
    check("★ 换了编号 = 换了对话：上一段的来回不再跟着（不糊成一团）",
          "那胆固醇在里头干嘛？" not in _prompts[-1], _prompts[-1][-200:])

    V.ask_once(ROOT, {"session": "s1", "lesson": LES, "page": 27,
                     "question": "不知道", "tid": "m27-11_22_33_44"})
    check("  卡壳那句被标进账本（阶梯的 3 次计数后面还要用）",
          any(x.get("stall") for x in S.ladder_of(LIB, LES) if x["q"] == "不知道"))
    check("  换回来时老那段又接上了（前后能来回切）",
          "那胆固醇在里头干嘛？" in _prompts[-1], _prompts[-1][-200:])

    # 老版页面（不带 tid）也不能坏：按「节+页」兜底
    r2 = V.ask_once(ROOT, {"session": "旧页面:p3", "lesson": LES, "page": 3,
                          "question": "没带编号的老客户端"})
    check("  老页面不带 tid 也能用（服务端按「节+页」兜底，不炸）",
          r2.get("ok") and r2.get("tid") == "旧页面:p3:p3", str(r2)[:120])
finally:
    V.engine.chat, V.engine.available, V.engine.strip_think = _chat, _avail, _strip

# ---------------------------------------------------------------- 4b4 框的真相源
# 评审结论 A2：框以前有**两份真相**（页面 localStorage + 账本），而页面**只写不读**。
# 后果①换浏览器/清缓存，课件上的框全没了、右边的对话还在；
# 后果②对话卡片的「回到这一页」只能跳到页、跳不到那个框。
# 这条链子（/api/mark 写 → marks_of 读回来 → 页面画回去）以前从没被测过。
BOX = {"p": 27, "r": [12.0, 34.0, 56.0, 78.0], "q": "我当时框的这一块"}
V.record("/api/mark", "mark", {"lesson": LES, "at": "t9", "mark": BOX}, LIB)
ms = S.marks_of(LIB, LES)
check("★ 账本里的框能读回来（页面打开时据此把框画回去）",
      any(m.get("p") == 27 and m.get("r") == [12.0, 34.0, 56.0, 78.0] for m in ms),
      json.dumps(ms, ensure_ascii=False)[:200])
check("  带上它属于哪一节（跨节汇总时才知道是谁的）",
      all(m.get("lesson") == LES for m in ms))
V.record("/api/mark", "mark", {"lesson": LES, "at": "t10", "mark": dict(BOX)}, LIB)
check("  同一处框重复写只算一个（按 页+矩形 去重）",
      len([m for m in S.marks_of(LIB, LES)
           if m.get("r") == [12.0, 34.0, 56.0, 78.0]]) == 1)
# 实测有这种情况：同一处框记过两次，一次没问、一次问了 ——
# 按矩形去重时"没问"那条会先到，**问题必须保住**，否则框画回来是哑的
DUMB = {"p": 30, "r": [1.0, 1.0, 2.0, 2.0]}
V.record("/api/mark", "mark", {"lesson": LES, "at": "t10b", "mark": dict(DUMB)}, LIB)
V.record("/api/mark", "mark",
         {"lesson": LES, "at": "t10c",
          "mark": {"p": 30, "r": [1.0, 1.0, 2.0, 2.0], "q": "这个框里的图是什么意思"}},
         LIB)
merged = [m for m in S.marks_of(LIB, LES) if m.get("p") == 30]
check("★ 同一处框的两条记录合并，**问题不丢**（画回来才不是哑框）",
      len(merged) == 1 and merged[0].get("q") == "这个框里的图是什么意思",
      json.dumps(merged, ensure_ascii=False))
V.record("/api/mark", "mark",
         {"lesson": "课A:讲:节:x", "at": "t11",
          "mark": {"p": 3, "r": [1.0, 2.0, 3.0, 4.0], "q": "库根那门课的框"}},
         os.path.join(ROOT2, "课A"))
check("  传库根也能读（与 ladder_of 共用同一套根解析）",
      len(S.marks_of(ROOT2)) >= 1, str(S.marks_of(ROOT2))[:120])
check("  没有账本的目录 → 空表，不炸", S.marks_of(os.path.join(ROOT, "没这门课")) == [])

# ---------------------------------------------------------------- 4b5 对话能删
# 用户原话：「那上面这个『标记』功能完全没有任何意义了」之后紧接着的一句：
# 「框是临时的能删，对话是永久的反而不能删，很奇怪。」—— 那就补上。
# 两条铁律：① 删之前**先备份**（账本是唯一真相源，删错了没法重建）；
#          ② 删的是**指定的那一段/那一轮**，别人一条都不能少。
DEL_LES = LES
for i in range(1, 4):
    V.study.append_ladder(LIB, DEL_LES, 60, f"第{i}问", f"第{i}答", tid="m60-1_2_3_4")
V.study.append_ladder(LIB, DEL_LES, 60, "别人的一段", "别人的回答", tid="m60-9_9_9_9")
check("  准备：那一段有 3 轮、另一段 1 轮",
      len([x for x in S.ladder_of(LIB, DEL_LES) if x.get("tid") == "m60-1_2_3_4"]) == 3
      and len([x for x in S.ladder_of(LIB, DEL_LES) if x.get("tid") == "m60-9_9_9_9"]) == 1)

n = S.delete_turn(LIB, DEL_LES, "m60-1_2_3_4", 2, page=60)
left = [x for x in S.ladder_of(LIB, DEL_LES) if x.get("tid") == "m60-1_2_3_4"]
check("★ 删一轮：只少那一轮，剩下的顺序不乱",
      n == 1 and [x["q"] for x in left] == ["第1问", "第3问"],
      str([x["q"] for x in left]))
check("  删某一轮**不动别的对话**",
      len([x for x in S.ladder_of(LIB, DEL_LES) if x.get("tid") == "m60-9_9_9_9"]) == 1)
check("★ 删之前留了备份（账本删错了没法重建）",
      glob.glob(os.path.join(LIB, ".ledger", "backups", "study.json.*")),
      "没找到备份")
check("  备份放在 .ledger/backups/ 里（放在 .ledger/ 下会被 git 收进去）",
      not glob.glob(os.path.join(LIB, ".ledger", "*.bak-*")))

n = S.delete_thread(LIB, DEL_LES, "m60-1_2_3_4", page=60)
check("★ 删整段：那一段全没了、别的段还在",
      n == 2 and not [x for x in S.ladder_of(LIB, DEL_LES)
                      if x.get("tid") == "m60-1_2_3_4"]
      and len([x for x in S.ladder_of(LIB, DEL_LES)
               if x.get("tid") == "m60-9_9_9_9"]) == 1, str(n))
check("  删不存在的段 → 0，不炸也不乱删",
      S.delete_thread(LIB, DEL_LES, "根本没这段", page=60) == 0
      and S.delete_turn(LIB, DEL_LES, "m60-9_9_9_9", 99, page=60) == 0)

# 老账本（功能上线前）的来回没有 tid，页面给的是 `@p<页>` 合成编号 —— 也得能删
V.study.append_ladder(LIB, DEL_LES, 60, "老账本那一问", "老账本那一答")   # 不带 tid
check("  准备：有一条老记录（没 tid）躺在第 60 页", 
      len([x for x in S.ladder_of(LIB, DEL_LES)
           if int(x.get("p") or 0) == 60 and not x.get("tid")]) == 1)
check("★ 老账本那种「没 tid」的段，按页也能删（不然永远删不掉）",
      S.delete_thread(LIB, DEL_LES, "@p60", page=60) == 1
      and not [x for x in S.ladder_of(LIB, DEL_LES)
               if int(x.get("p") or 0) == 60 and not x.get("tid")]
      and len([x for x in S.ladder_of(LIB, DEL_LES)
               if x.get("tid") == "m60-9_9_9_9"]) == 1)

# ---------------------------------------------------------------- 4e 平板能用
# 用户要在平板上学习（数理还要手写）—— 默认只绑 127.0.0.1，平板**根本连不上**；
# 而且他不知道该输哪个网址。所以：绑 0.0.0.0 时要**把局域网地址打出来**。
_src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "src", "serve.py"), encoding="utf-8").read()
check("★ 服务会算出局域网地址（平板要输的就是它）", "def lan_ip(" in _src)
check("★ 绑 0.0.0.0 时把「平板/手机请开：http://…」打出来",
      "平板/手机请开" in _src and "lan_ip()" in _src)
check("  默认仍只绑本机，并提示怎么开给平板",
      'host: str = "127.0.0.1"' in _src and "--host 0.0.0.0" in _src)
_ip = V.lan_ip()
check("  lan_ip() 返回一个像样的地址（或空串，但绝不炸）",
      _ip == "" or (_ip.count(".") == 3), repr(_ip))

# 两个启动器都要在，且都是 GBK（cmd 按系统码页读它）
_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _f, _need in (("启动学习库.bat", "scripts\\launch_app.py"),
                  ("平板访问.bat", "--host 0.0.0.0")):
    _p = os.path.join(_root, _f)
    check(f"★ {_f} 在（用户只会双击，不会敲命令）", os.path.isfile(_p))
    if os.path.isfile(_p):
        _raw = open(_p, "rb").read()
        check(f"  {_f} 能被 GBK 解开、且关键行在",
              bool(_try_gbk(_raw)) and _need in _try_gbk(_raw))
        check(f"  {_f} 没有 UTF-8 BOM", _raw[:3] != b"\xef\xbb\xbf", str(list(_raw[:3])))
        check(f"  {_f} 是 CRLF 行尾（cmd 对 LF 的 .bat 有解析毛病）",
              _raw.count(b"\r\n") > 5 and _raw.count(b"\n") == _raw.count(b"\r\n"),
              f"CRLF={_raw.count(chr(13).encode()+chr(10).encode())} "
              f"LF={_raw.count(chr(10).encode())}")
# 光工作区对没用：`.gitattributes` 里那条 `* text=auto eol=lf` 会让**新克隆**的仓库
# 把 .bat 签出成 LF（"这台机器好好的，换台机器双击就废"）。必须有例外规则。
_ga = os.path.join(_root, ".gitattributes")
check("★ .gitattributes 给 .bat 留了 CRLF 例外（否则新克隆出来的 .bat 是 LF）",
      os.path.isfile(_ga) and any("*.bat" in ln and "crlf" in ln.lower()
                                  for ln in open(_ga, encoding="utf-8")))

# ---------------------------------------------------------------- 4c 知识点接口（侧栏用）

KCSDIR = os.path.join(ROOT, "库K")
os.makedirs(os.path.join(KCSDIR, "生物", ".ledger"), exist_ok=True)
json.dump({"version": 1, "chapters": [{"id": "L1", "label": "第一章", "kcs": [
    {"id": "L1.2", "label": "第二个", "page": 9, "type": "concept",
     "importance": "must", "is_hub": True, "points": ["a", "b", "c", "d"],
     "questions": [{"q": "你问过的问题"}]},
    {"id": "L1.1", "label": "第一个", "page": 3, "type": "principle",
     "importance": "key", "points": [], "questions": []},
]}]}, open(os.path.join(KCSDIR, "生物", ".ledger", "kcs.json"), "w",
          encoding="utf-8"), ensure_ascii=False)
_ks = V.kcs_flat(KCSDIR, "生物")
check("★ /api/kcs：摊平所有知识点", len(_ks) == 2, str(len(_ks)))
check("★ 按页码排序（侧栏里顺序才对）", [k["page"] for k in _ks] == [3, 9],
      str([k["page"] for k in _ks]))
check("  带上了页码/重要度/枢纽标记", _ks[1]["hub"] is True
      and _ks[1]["importance"] == "must")
check("  要点截到前 3 条（侧栏放不下）", len(_ks[1]["points"]) == 3)
check("  带上他在这一页问过的问题", _ks[1]["questions"] == ["你问过的问题"])
check("没有骨架的课返回空表、不炸", V.kcs_flat(KCSDIR, "没有这门课") == [])

# ---------------------------------------------------------------- 4d 框里读出来

# 用户原话：「问的确实很好，**但你的问题和我的划线没关系啊**」。
# 根因：他画的框在程序眼里只是**图片上的四个百分比数字** —— "框里是什么"程序不知道，
# 所以只能拿整页文字去问。修法：把框那一小块裁出来交给视觉模型（抄隔壁 deepreader）。
#
# ★ 这里踩过一个只有实跑才抓得到的坑：`from src.vision import VisionClient` 之前
#   **必须先调一次 engine.settings()** —— 是它把真源目录加进 sys.path 的。
#   顺序反了会 ModuleNotFoundError，整条"读框"静默失败，AI 又只能拿整页瞎问。
_src = __import__("inspect").getsource(V.read_region)
check("★ read_region：先取 settings，再通过带预算计量的视觉工厂调用",
      _src.index("engine.settings()") < _src.index("engine.vision_client(settings)"),
      "顺序反了会 ModuleNotFoundError")
check("★ read_region：没有 rect 时明确拒绝、不炸", not V.read_region(ROOT, "x", 1, None, "", "").get("ok"))
check("★ read_region：rect 长度不对也拒绝", not V.read_region(ROOT, "x", 1, [1, 2], "", "").get("ok"))
check("★ read_region：找不到页图时给出可读的原因",
      "页图" in (V.read_region(ROOT, "没有这门课", 1, [0, 0, 50, 50], "", "").get("msg") or ""),
      str(V.read_region(ROOT, "没有这门课", 1, [0, 0, 50, 50], "", "")))
check("★ read_region：框太小会拒绝（避免拿一条缝去问模型）",
      "太小" in (V.read_region(KCSDIR, "生物", 1, [0, 0, 0.1, 0.1], "", "").get("msg") or "")
      or not V.read_region(KCSDIR, "生物", 1, [0, 0, 0.1, 0.1], "", "").get("ok"))
check("★ page_image：没有账本时返回空串、不炸", V.page_image(ROOT, "没有这门课", 1) == "")
check("★ 追问 prompt 里框选内容是**主角**，整页原文降为背景",
      "以它为主" in V.build_ask_prompt("整页文字", "框里读出来的", "问", [], 1)
      and "仅供背景" in V.build_ask_prompt("整页文字", "框里读出来的", "问", [], 1))
check("  没框选时 prompt 也说得清楚",
      "没框选" in V.build_ask_prompt("整页文字", "", "问", [], 1))

# ---------------------------------------------------------------- 5 目录穿越

check("★ 静态路由拒绝目录穿越（.. 不许逃出库）",
      V.Handler.__dict__.get("_static") is not None)
_src = __import__("inspect").getsource(V.Handler._static)
check("  _static 里有 ../ 与绝对路径的拦截", "startswith(\"..\")" in _src
      and "isabs" in _src, _src[:200])

# ---------------------------------------------------------------- 6 一键启动的 .bat

# ★ 回归（真实事故，用户截图报的）：.bat 写成 UTF-8 → cmd.exe 按 GBK 解析 →
#   每行中文变乱码，**而且乱码行被当成命令执行**，连 `python run.py serve` 都被啃掉，
#   服务压根没起来，用户看到的就是"连不上大模型"。
#   `chcp 65001` 救不了：cmd 是先解析、后执行。
BAT = os.path.join(PROJ, "启动学习库.bat")
check(".bat 放在项目根（跟 run.py 并排，不然 cd %~dp0 后找不到 run.py）",
      os.path.isfile(BAT), BAT)
if os.path.isfile(BAT):
    raw = open(BAT, "rb").read()
    check("★ .bat 能被 **GBK** 解码（cmd 就是按系统 ANSI 码页读它的）",
          True if _try_gbk(raw) else False,
          "解不开 = 中文会变乱码并被当成命令执行")
    txt = _try_gbk(raw) or ""
    check("★ 关键命令行在（字面量，不许被乱码啃掉）",
          "python scripts\\launch_app.py" in txt)
    check("  用 chcp 936（和控制台同码页）", "chcp 936" in txt)
    check("  以 @echo off 开头", txt.lstrip().startswith("@echo off"))
    check("  有 pause（出错时窗口不闪退，用户看得到原因）", "pause" in txt)
    check("  没有 UTF-8 BOM（BOM 会让 cmd 把第一行认成乱码）",
          not raw.startswith(b"\xef\xbb\xbf"), str(list(raw[:3])))

# ---------------------------------------------------------------- 7 按题型分流
# 真实事故（用户截图报的，判据 `../../.ai-memory/tutor-answer-first-req.md`）：
# 他把一段**事实题**丢给阶梯，AI 揪着「你说的『作用』指哪种」追问了 **9 轮** ——
# 账本里 `gave_answer` 全 false、卡壳最高只到 2（而出口要 3），
# **一次讲解都没给出来**，连带 **0 张卡**（出卡闸门要求 gave_answer）。
# 裁决：① 按题型分流（事实类直接答）；② 连续反问 ASK_CAP 轮后服务端硬兜底。

check("★ 事实题（截图原句）→ fact：这一类要**直接给答案**",
      V.classify_question("整合膜蛋白其实和膜没有作用，只有亲水疏水作用吗") == "fact")
check("★「为什么…」→ think：这一类才保留引导式提问",
      V.classify_question("为什么整合膜蛋白能待在膜里") == "think")
check("  名词解释类 → fact", V.classify_question("整合膜蛋白是什么") == "fact")
check("  取舍类 → think", V.classify_question("这两种方案该怎么取舍") == "think")
check("  判不准时默认 fact（先答 —— 不答的代价更大）",
      V.classify_question("膜的流动性") == "fact")

p_fact = V.build_ask_prompt("整页原文", "框里那块", "整合膜蛋白只有疏水作用吗", [], 16)
check("★ 事实题的 prompt 明写「先把答案讲清楚」",
      "先把答案讲清楚" in p_fact, p_fact[:200])
check("  而且禁掉「拿反问代替回答」", "不许用反问代替回答" in p_fact)
check("  还要求前提错了第一句就纠正", "第一句就纠正" in p_fact)
p_think = V.build_ask_prompt("整页原文", "框里那块", "为什么膜蛋白能待在膜里", [], 16)
check("★ 思考题的 prompt 要求**先给方向**（不许只甩一句反问）",
      "第一句必须先给方向" in p_think, p_think[:200])

# ---- 连续反问兜底（服务端保证，不指望模型自觉）
h1 = [{"role": "assistant", "text": "你觉得呢？", "gave": False},
      {"role": "user", "text": "水啊", "stall": True}]
h2 = h1 + [{"role": "assistant", "text": "那你说说看？", "gave": False},
           {"role": "user", "text": "包含的", "stall": False}]
check("  连续反问计数：1 轮", V.consecutive_asks(h1) == 1, str(V.consecutive_asks(h1)))
check("★ 连续反问计数：2 轮", V.consecutive_asks(h2) == 2)
check("  他答的实质内容不打断计数（他一直在认真答也照样数）",
      V.consecutive_asks(h2) == 2)
check("  讲过一次之后计数清零",
      V.consecutive_asks(h2 + [{"role": "assistant", "text": "讲解正文。", "gave": True}]) == 0)
check("  ASK_CAP = 2（第 3 轮必须讲）", V.ASK_CAP == 2)
# ★ 断言认 **FORCE_MARK**（带「这一轮」那条），不能只认「必须给完整讲解」——
#   "（连续反问到 N 轮就必须给完整讲解）"那句每轮都在，会把这个断言架空。
check("★ 到 ASK_CAP 轮 → prompt 里下硬指令",
      V.FORCE_MARK in V.build_ask_prompt("原文", "", "为什么？", h2, 16))
check("  还没到 → 不下硬指令（否则第一轮就把答案倒了）",
      V.FORCE_MARK not in V.build_ask_prompt("原文", "", "为什么？", h1, 16))
check("★ 老账本那种「没有 gave 标记」的整段反问也算数（正是要救的那些段）",
      V.consecutive_asks([{"role": "assistant", "text": "你想想？"},
                          {"role": "user", "text": "嗯"},
                          {"role": "assistant", "text": "再想想？"}]) == 2)

# ---- 「有没有真的讲了」：记账与出卡共用这一条
check("★ 纯反问不算讲（拿它当卡背就是垃圾卡）",
      not V.looks_like_explanation("那范德华力和疏水作用是同一个东西吗？"))
check("  真讲解算讲", V.looks_like_explanation(
    "疏水作用不是一个独立的力，它是水分子之间的氢键网络被疏水侧链打断之后"
    "体系为了少损失熵而把蛋白挤进膜内的结果。范德华力只是其中一部分。"))
check("  一句反问 + 一点铺垫也不算",
      not V.looks_like_explanation("对，方向对了。那你说说看？"))
check("  出现「反向验证」这种收尾标记也算（老判据保留）",
      V.looks_like_explanation("那我说完了。反向验证一下：亲水段会待在哪？"))

# ---- 真调 ask_once（引擎换掉，不联网）：事实题必须被记成「真的讲了」
_chat2, _avail2, _strip2 = V.engine.chat, V.engine.available, V.engine.strip_think
_p2: list[str] = []
V.engine.available = lambda *a, **k: (True, "ok")
V.engine.strip_think = lambda s: (s or "").strip()
ANS = ("整合膜蛋白和膜之间没有共价键。把它按在膜里的是疏水效应："
       "水分子之间的氢键网络被疏水侧链打断，体系为了少损失熵，把蛋白挤进膜内。")
LES2 = "某课:讲次:节2:survey"
try:
    V.engine.chat = lambda system, prompt, **kw: (_p2.append(prompt) or (ANS, {}))
    r_fact = V.ask_once(ROOT, {"session": "sx", "lesson": LES2, "page": 16,
                              "question": "整合膜蛋白只有疏水作用吗", "tid": "m16-fact"})
    check("★ 事实题：这一轮被记成「真的讲了」（出卡的前提）",
          r_fact.get("gave_answer") is True and r_fact.get("kind") == "fact",
          str(r_fact)[:160])
    check("  账本里查得到 gave_answer=True",
          any(x.get("tid") == "m16-fact" and x.get("gave_answer")
              for x in S.ladder_of(LIB, LES2)))
    check("  prompt 里报了题型（AI 才知道该直接答）", "事实 / 术语 / 查证类" in _p2[-1])

    V.engine.chat = lambda system, prompt, **kw: (_p2.append(prompt) or ("那你觉得呢？", {}))
    r_ask = V.ask_once(ROOT, {"session": "sy", "lesson": LES2, "page": 16,
                             "question": "整合膜蛋白只有疏水作用吗", "tid": "m16-ask"})
    check("★ 只反问的那一轮**不算**讲了（不做出背面是空的卡）",
          r_ask.get("gave_answer") is False, str(r_ask)[:140])

    # 硬兜底走一次真实链路：账本里已有 2 轮反问 → 第 3 轮必须讲
    V.study.append_ladder(LIB, LES2, 16, "这一段的第一问", "你先说说看？", tid="m16-cap")
    V.study.append_ladder(LIB, LES2, 16, "包含的", "那再想想？", tid="m16-cap")
    V.engine.chat = lambda system, prompt, **kw: (_p2.append(prompt) or (ANS, {}))
    r_cap = V.ask_once(ROOT, {"session": "sz", "lesson": LES2, "page": 16,
                             "question": "水啊", "tid": "m16-cap"})
    check("★ 他从账本接回一段 2 轮反问的旧对话 → 第 3 轮 prompt 下硬指令（跨会话也数得下去）",
          r_cap.get("forced") is True and V.FORCE_MARK in _p2[-1], str(r_cap)[:170])
    check("  而且兜底那一轮把讲解记进了账本（这样才出得了卡）",
          any(x.get("tid") == "m16-cap" and x.get("gave_answer")
              for x in S.ladder_of(LIB, LES2)))
finally:
    V.engine.chat, V.engine.available, V.engine.strip_think = _chat2, _avail2, _strip2

# ---------------------------------------------------------------- 8 自动配图（对话出口）
# 判据 `../../.ai-memory/web-images-req.md`：模型在回答末尾**自报** `【图】<检索词>`，
# 服务端把那一行**剥掉**再记账/上屏，检索词回给页面去 /api/find-image。
# 为什么要钉：不剥干净的话，「【图】cell membrane diagram」这行会出现在
# 你的聊天正文和 Obsidian 笔记里（模型给程序看的东西漏给人看）。
_chat3, _avail3, _strip3 = V.engine.chat, V.engine.available, V.engine.strip_think
V.engine.available = lambda *a, **k: (True, "ok")
V.engine.strip_think = lambda s: (s or "").strip()
LES3 = "某课:讲次:节3:survey"
try:
    V.engine.chat = lambda system, prompt, **kw: (
        "细胞膜是流动镶嵌模型：脂双层 + 嵌在里面的蛋白。\n"
        "【图】cell membrane fluid mosaic model diagram", {})
    r_img = V.ask_once(ROOT, {"session": "si", "lesson": LES3, "page": 12,
                             "question": "细胞膜长什么样", "tid": "m12-img"})
    check("★ 模型自报的检索词被回给页面（页面据此找图）",
          r_img.get("img_query") == "cell membrane fluid mosaic model diagram",
          str(r_img)[:160])
    check("★ 那一行**不在正文里**（聊天正文不该出现给程序看的东西）",
          "【图】" not in (r_img.get("text") or "")
          and (r_img.get("text") or "").startswith("细胞膜是流动镶嵌模型"),
          repr((r_img.get("text") or "")[-60:]))
    check("  账本里记的也是剥干净的正文",
          all("【图】" not in (x.get("a") or "") for x in S.ladder_of(LIB, LES3)))

    V.engine.chat = lambda system, prompt, **kw: ("就是一段普通回答，没有图。", {})
    r_noimg = V.ask_once(ROOT, {"session": "sn", "lesson": LES3, "page": 12,
                               "question": "这个公式怎么推", "tid": "m12-noimg"})
    check("★ 不需要图的问题：img_query 为空（不该白搜、白烧额度）",
          r_noimg.get("img_query") == "", str(r_noimg)[:120])
finally:
    V.engine.chat, V.engine.available, V.engine.strip_think = _chat3, _avail3, _strip3

check("★ 系统提示里要求「要配图就自报检索词」（否则模型永远不会写那一行）",
      "【图】" in V.LADDER_SYSTEM and "看得见的结构" in V.LADDER_SYSTEM)

_src_serve = open(os.path.join(PROJ, "src", "serve.py"), encoding="utf-8").read()
_src_les = open(os.path.join(PROJ, "src", "lesson_html.py"), encoding="utf-8").read()
check("★ 图像任务：示意图/找图自动出图，公式/整页仍走普通 Chat",
      '"/api/find-image"' in _src_serve and "subscription_images.prepare(" in _src_serve
      and "illustrations.find_for_answer(" in _src_serve)
check("★ 找到的图会挂进账本（笔记与卡片才有得读）",
      "study.append_images(" in _src_serve)
check("★ 页面提供自动生图与手动图像任务",
      'kind:"visual"' in _src_les and '重做本页' in _src_les and 'findImages(' in _src_les)
check("★ 图一律 createElement/textContent（模型给的东西永不当代码）",
      "figureOf" in _src_les and "im.src = it.src" in _src_les
      and "innerHTML" not in _src_les.split("function figureOf")[1][:700],
      "figureOf 里出现了 innerHTML")

# ---------------------------------------------------------------- 4b6 框要真的送到模型
# ★ 实测事故（生物 第 32 页，7 轮全中）：rect 没送到服务端 → read_region 压根没跑
#   → AI 只看得到整页文字，把「这个图在说什么」答成了正文那一段；它甚至编出
#   「图上根本没画 PI3K」（而图上明明写着「PI3 激酶」），并自认「我这边拿不到图片」。
#   可账本里那个框一直躺着。这里钉住：客户端没带 rect 时，服务端必须回账本捞。
_course, _rect = V.frame_of(LIB, LES, 27, None, "某课")
check("★ 客户端没带 rect → 回账本把这一页的框捞回来（否则模型永远看不到图）",
      _rect == [12.0, 34.0, 56.0, 78.0], str(_rect))
check("  客户端带了的以客户端的为准（不拿账本里的旧框覆盖）",
      V.frame_of(LIB, LES, 27, [1.0, 1.0, 2.0, 2.0], "某课")[1] == [1.0, 1.0, 2.0, 2.0])
check("  course 没传 → 从 lesson 第 1 段推（不然 read_region 找不到页图）",
      V.frame_of(LIB, LES, 27, None, "")[0] == "某课",
      V.frame_of(LIB, LES, 27, None, "")[0])
check("  这一页根本没框 → 不硬塞（返回 None，行为与改之前一致）",
      V.frame_of(LIB, LES, 999, None, "某课")[1] is None)

_chat6, _avail6, _strip6 = V.engine.chat, V.engine.available, V.engine.strip_think
V.engine.available = lambda *a, **k: (True, "ok")
V.engine.strip_think = lambda s: (s or "").strip()


def _fake_chat6(system, prompt, **kw):
    _prompts.append(prompt)
    return ("你先说说看", {})


V.engine.chat = _fake_chat6
try:
    V.ask_once(ROOT, {"session": "norect", "lesson": LES, "page": 27,
                     "channel": "api",
                     "question": "这个图在说什么", "tid": "m27-norect"})
    _p6 = _prompts[-1]
    check("★ 不带 rect 提问时，框的坐标仍然进了给模型的上下文（图不再丢）",
          "rect=[12.0, 34.0, 56.0, 78.0]" in _p6, _p6[-320:])
    check("★ 框读不出来时**如实告诉模型**，不让它装作看得见",
          ("没读出来" in _p6 or "原图没有附上" in _p6) and "别装作看得见" in _p6, _p6[-320:])
finally:
    V.engine.chat, V.engine.available, V.engine.strip_think = _chat6, _avail6, _strip6

# ---------------------------------------------------------------- 4b7 库根 vs 课程目录
# ★ 实测事故（2026-10-09 定位，静默了整整一周）：/api/ask 把**课程目录**当 library_root
#   传进 ask_once，页图被拼成 <库>/<课程>/<课程>/.ledger/source.json —— 恒不存在，
#   于是「框里的图」从来没被读过，AI 只能拿整页文字答
#   （用户问「这个图在说什么」被答成了正文那一段）。
#   账本那条路两种基准都能吃，所以**只有页图哑了、还没人发现**。这里把两个基准都钉住。
# ★ 服务端（run.py:23-24）会把 vendor/ 和 src/ 都挂进 sys.path，而这个测试默认
#   只挂了 src/ —— 于是「裁剪页图」那条路在测试里根本走不到（PIL 在 vendor 里）。
#   这正是上面那个 bug 能静默一周的原因：**没有任何测试碰过页图那条路**。
if os.path.join(PROJ, "vendor") not in sys.path:
    sys.path.insert(0, os.path.join(PROJ, "vendor"))

_IMG = os.path.join(ROOT, "某课", "assets", "某讲")
os.makedirs(os.path.join(ROOT, "某课", ".ledger", "pages"), exist_ok=True)
os.makedirs(_IMG, exist_ok=True)
with open(os.path.join(ROOT, "某课", ".ledger", "source.json"), "w", encoding="utf-8") as _f:
    json.dump({"sources": {"某讲": {"slug": "某讲", "page_count": 1}}}, _f, ensure_ascii=False)
with open(os.path.join(ROOT, "某课", ".ledger", "pages", "某讲.json"), "w", encoding="utf-8") as _f:
    json.dump({"pages": [{"no": 27, "image": "p027.jpg"}]}, _f, ensure_ascii=False)
try:
    from PIL import Image as _PILImage
    _PILImage.new("RGB", (400, 300), (210, 210, 210)).save(os.path.join(_IMG, "p027.jpg"))
except Exception:  # noqa: BLE001 - 没装 Pillow 就只跳过下面那条裁剪断言
    pass

check("★ 页图得按**库根**找才找得到",
      V.page_image(ROOT, "某课", 27).endswith("p027.jpg"),
      V.page_image(ROOT, "某课", 27))
check("  拿课程目录当库根 → 恒找不到（把当年那个坑钉成断言）",
      V.page_image(LIB, "某课", 27) == "", V.page_image(LIB, "某课", 27))

_src_all = open(os.path.join(PROJ, "src", "serve.py"), encoding="utf-8").read()
check("★ /api/ask 给 ask_once 的是库根，不是 os.path.join(library_root, course)",
      "ask_once(self.library_root, payload)" in _src_all
      and "ask_once(os.path.join(self.library_root, course)" not in _src_all)

# 端到端：走 ask_once，框里那一块必须**真的被裁出来**。
# settings 打桩拦住视觉调用（裁剪发生在它**之前**）→ 这条不联网、不花钱。
_c8, _a8, _s8, _st8 = (V.engine.chat, V.engine.available,
                       V.engine.strip_think, V.engine.settings)
V.engine.available = lambda *a, **k: (True, "ok")
V.engine.strip_think = lambda s: (s or "").strip()
V.engine.chat = lambda system, prompt, **kw: (_prompts.append(prompt) or ("嗯", {}))


def _no_net_settings():
    raise RuntimeError("测试桩：不联网")


V.engine.settings = _no_net_settings
try:
    _crops = os.path.join(ROOT, "某课", "study", "crops")
    if os.path.isdir(_crops):
        for _cf in os.listdir(_crops):
            if "_p27_" in _cf:
                os.remove(os.path.join(_crops, _cf))
    V.ask_once(ROOT, {"session": "rootbase", "lesson": "某课:某讲:节:survey", "course": "某课",
                      "page": 27, "question": "框里是什么",
                      "rect": [10.0, 20.0, 60.0, 80.0], "tid": "m27-rootbase"})
    _made = os.listdir(_crops) if os.path.isdir(_crops) else []
    check("★ 传库根时，框里那一块真的被裁出来了（框那条路是通的）",
          any("_p27_" in x for x in _made), str(_made))
    # GPT 订阅通道：裁图直接附给模型，不再先跑一次付费视觉转写。
    _seen = {}
    def _capture(system, prompt, **kw):
        _seen.update(kw); _seen['prompt'] = prompt
        return ("图上画的是加速度方向。", {})
    V.engine.chat = _capture
    with patch.object(V, 'read_region', side_effect=AssertionError('codex must not call paid vision')):
        V.ask_once(ROOT, {"session": "codex", "lesson": "某课:某讲:节:survey", "course": "某课",
                          "page": 27, "question": "框里是什么", "channel": "codex",
                          "rect": [10.0, 20.0, 60.0, 80.0], "tid": "m27-codex"})
    check("★ GPT 订阅：裁图随问题一起附给模型",
          bool(_seen.get("images")) and str(_seen["images"][0]).endswith(".png"),
          str(_seen.get("images"))[:120])
    check("★ GPT 订阅：backend=codex，并在上下文说明原图已附",
          _seen.get("backend") == "codex" and "原图直接附给模型" in _seen.get("prompt", ""))
finally:
    V.engine.chat, V.engine.available = _c8, _a8
    V.engine.strip_think, V.engine.settings = _s8, _st8

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
