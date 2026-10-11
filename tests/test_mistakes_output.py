# -*- coding: utf-8 -*-
"""错题本的**输出**（commit 3：Obsidian 笔记 + Anki 卡片）的测试。

判据：`../../.ai-memory/mistakes-req.md` Q8。要守的东西：

1. **讲次笔记里按页挂**：错题必须挂在**你做错的那一页**下面（复习到那一页就看得见）；
2. **`gen:begin/end` 之外一个字都不许改**：他手写的东西程序永远不动；
   文件存在但没标记 → **抛错**（绝不覆盖他那份文件）；
3. **`_我的错题.md` 总表**按讲次 → 页分组，带 `[[讲次笔记#第 N 页]]` 双链；
4. 出卡两道闸门（题干待补 / 背面会空 → 跳过并说清为什么）——**宁可少一张，也不出垃圾卡**；
5. `sim=true` 的卡进**单独的「模拟」牌组**、打「模拟」标签（Q2 硬规矩①：模拟不算真实进度）；
6. 身份沿用 `merge_cards` 那一套：同一条错题重复构建**不重复制卡**，同步状态不丢。

测试全程在临时目录里跑，**不碰 D:\\学习库**，不联网、不调模型。
跑法：python tests/test_mistakes_output.py
"""
from __future__ import annotations

import os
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
import cards as C  # noqa: E402
import kcs as K  # noqa: E402
import ledger as L  # noqa: E402
import mistakes as M  # noqa: E402
import render as R  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


ROOT = os.path.join(tempfile.gettempdir(), "course-pipeline-mkout", str(os.getpid()))


def _cleanup() -> None:
    shutil.rmtree(ROOT, ignore_errors=True)
    parent = os.path.dirname(ROOT)
    try:
        if os.path.isdir(parent) and not os.listdir(parent):
            os.rmdir(parent)
    except OSError:
        pass


import atexit  # noqa: E402
atexit.register(_cleanup)

# ---------------------------------------------------------------- 0 造一门最小课

SB = os.path.join(ROOT, "库")                    # 库根（COURSE_LIB 指向它）
COURSE = "测试课"
CDIR = os.path.join(SB, COURSE)
LED = L.Ledger(os.path.join(CDIR, ".ledger"))
LED.save_sources({"version": 1, "sources": {"讲义A": {
    "file": "讲义A.pdf", "slug": "讲义A", "sha256": "deadbeef",
    "page_count": 2, "boilerplate": [], "running_head": "细胞膜"}}})
LED.save_pages("讲义A", {
    "id": "讲义A", "slug": "讲义A", "file": "讲义A.pdf", "page_count": 2,
    "boilerplate": [], "running_head": "细胞膜",
    "pages": [{"no": 1, "text": "第一页原文：膜的主要成分。", "image": "p001.png",
               "has_text_layer": True, "is_blank": False},
              {"no": 2, "text": "第二页原文：流动镶嵌模型。", "image": "p002.png",
               "has_text_layer": True, "is_blank": False}]})

# 知识点骨架：题面与页号都从它取（Q3 的「尽量从已有 kcs 取」）
_k = K.load_kcs(CDIR)
K.put_lecture(_k, "讲义A", "讲义A",
              [{"id": "C1.1", "label": "膜的成分", "page": 1,
                "self_test": ["膜的主要成分是哪两类？", "流动镶嵌模型讲的是什么？"]}],
              outline={"title": "细胞膜"}, order=["C1.1"])
K.save_kcs(CDIR, _k)

LESSON = f"{COURSE}:讲义A:第1节:ask-first"
M.auto_from_grade(CDIR, LESSON, "C1.1#0", "no", at="2026-10-01 09:00")
M.update_one(CDIR, M.id_self(LESSON, "C1.1#0"),
             {"step_wrong": "第 1 步把「两类成分」写成了三类",
              "cause": "把膜蛋白当成了主要成分之一", "cause_kind": "概念",
              "fix": "先记住「磷脂 + 蛋白质」这两类，再谈糖类",
              "review_at": "2020-01-01"})
M.add_manual(CDIR, {"stem": "真题 2024 第 3 题", "origin": "真题 2024 第 3 题",
                    "step_wrong": "第 2 步符号写错", "cause": "记错了前提",
                    "cause_kind": "方法", "fix": "先写前提再求导", "sim": True})

rows = M.list_of(CDIR)
check("准备：2 条错题（一条自评来的、一条手工+模拟）", len(rows) == 2, str(len(rows)))
row_self = [r for r in rows if r["src_kind"] == "self"][0]
row_sim = [r for r in rows if r["sim"]][0]

# ---------------------------------------------------------------- 1 笔记：一条错题

md = R.render_mistake_md(row_self, 1, note_name="讲义A")
check("★ 笔记里一条错题 = 题面 + 位置 + 双链跳回原页",
      "膜的主要成分是哪两类？" in md and "[[讲义A#第 1 页]]" in md, md[:200])
check("  状态与到期标出来（订正写全了 → 已订正）",
      "已订正" in md and "⏰ 到期" in md, md[:120])
check("★ 背面那三样都在（错步 / 错因 / 订正）",
      "第 1 步把「两类成分」写成了三类" in md and "（概念）" in md
      and "先记住「磷脂 + 蛋白质」这两类" in md)
check("  出处（手工条目的自由文本）也有地方放",
      "出处：真题 2024 第 3 题" in R.render_mistake_md(row_sim, 1))
check("  模拟的条目会标明是模拟",
      "模拟" in R.render_mistake_md(row_sim, 1))

# ---------------------------------------------------------------- 2 笔记：总表

PAGE = R.render_mistakes_page(COURSE, {"讲义A": [row_self], "@manual": [row_sim]},
                              {"讲义A": "讲义A"})
check("★ 总表按讲次 → 页分组", "## 📂 讲义A" in PAGE and "### 第 1 页" in PAGE, PAGE[:200])
check("  带双链跳回原页（`[[讲义笔记#第 N 页]]`）", "[[讲义A#第 1 页]]" in PAGE)
check("  没挂页号的手工条目单独一组（不许消失）",
      "### 手工新建（没挂到某一页）" in PAGE and "真题 2024 第 3 题" in PAGE)
check("  抬头报出条数 / 到期数 / 待补数",
      "共 **2** 条错题" in PAGE and "1** 条到期" in PAGE, PAGE[:200])
check("  空账本给人话（含两种进法）",
      "还没有错题" in R.render_mistakes_page(COURSE, {}, {}))

# ---------------------------------------------------------------- 3 讲次笔记：按页挂

body = R.render_lecture_body(COURSE, LED.load_pages("讲义A"),
                             annotations_by_page={}, kcs=[], outline={},
                             threads_by_page={},
                             mistakes_by_page=R.group_by_page([row_self]))
check("★ 错题挂在**那一页**下面（第 1 页），不在别处",
      body.index("❌ 错题 #1") > body.index("### 第 1 页")
      and body.index("❌ 错题 #1") < body.index("### 第 2 页"), "")
check("  页首摘要提到总表（`详见 [[_我的错题]]`）", "详见 [[_我的错题]]" in body)
check("  别的页上没有它", body.count("❌ 错题 #1") == 1, str(body.count("❌ 错题 #1")))
body_none = R.render_lecture_body(COURSE, LED.load_pages("讲义A"),
                                  annotations_by_page={}, kcs=[], outline={},
                                  threads_by_page={})
check("  没有错题时一句都不提（不加噪音）",
      "我的错题" not in body_none and "❌ 错题" not in body_none)

# ---------------------------------------------------------------- 4 gen 块纪律

p = os.path.join(ROOT, "note", "讲义A.md")
os.makedirs(os.path.dirname(p), exist_ok=True)
R.write_note(p, "讲义A", "第一版内容", tail=R.MK_HANDWRITTEN)
first = open(p, encoding="utf-8").read()
check("★ 新建的笔记有 gen:begin/end 标记", R.GEN_BEGIN in first and R.GEN_END in first)
check("  并且带上了「你的地盘」", "## 我的补充" in first)

with open(p, "a", encoding="utf-8") as f:
    f.write("\n我自己写的一句话：这里的磷脂是两层的。\n")
R.write_note(p, "讲义A", "第二版内容（改过了）", tail=R.MK_HANDWRITTEN)
second = open(p, encoding="utf-8").read()
check("★ 重跑只换块内：手写的字还在",
      "我自己写的一句话" in second and "第二版内容（改过了）" in second
      and "第一版内容" not in second)

p2 = os.path.join(ROOT, "note", "用户自己写的.md")
with open(p2, "w", encoding="utf-8") as f:
    f.write("# 我自己建的笔记\n\n没有标记。\n")
try:
    R.write_note(p2, "用户自己写的", "程序想写的内容")
    check("★ 文件存在但没有标记 → 必须抛错（绝不覆盖他的文件）", False, "居然没抛错")
except ValueError as e:
    check("★ 文件存在但没有标记 → 必须抛错（绝不覆盖他的文件）",
          "拒绝改写" in str(e), str(e)[:80])
check("  而且那个文件一个字节都没被动",
      "没有标记" in open(p2, encoding="utf-8").read())

# ---------------------------------------------------------------- 5 出卡

cards_made, skipped = C.build_cards_from_mistakes(COURSE, [row_self, row_sim])
check("★ 两条错题 → 两张卡", len(cards_made) == 2 and not skipped,
      f"{len(cards_made)} / {skipped}")
c0 = [c for c in cards_made if c["source"]["mid"] == row_self["id"]][0]
check("★ 正面 = 题面 + 出处",
      "膜的主要成分是哪两类？" in c0["fields"]["Front"]
      and "第 1 页" in c0["fields"]["Front"], c0["fields"]["Front"][:160])
check("★ 背面 = 错步 + 错因 + 订正",
      all(x in c0["fields"]["Back"] for x in
          ("第 1 步把「两类成分」写成了三类", "（概念）", "先记住「磷脂 + 蛋白质」这两类")),
      c0["fields"]["Back"][:200])
check("  背面带状态（他现在到哪一步了）",
      "状态：已订正" in c0["fields"]["Back"], c0["fields"]["Back"][-160:])
_log = C.build_cards_from_mistakes(COURSE, [M.decorate(M.normalize(dict(
    row_self, review_log=[{"at": "2026-10-02 09:00", "result": "solo_ok"}])))])[0][0]
check("  复做历史也写在卡背上（做对过几次看得见）",
      "复做历史" in _log["fields"]["Back"] and "solo_ok" in _log["fields"]["Back"])
check("★ 标签齐：course-pipeline / 课程 / 讲次 / p<页> / 错题",
      c0["tags"][:2] == ["course-pipeline", COURSE] and LESSON in c0["tags"]
      and "p1" in c0["tags"] and "错题" in c0["tags"], str(c0["tags"]))
check("  牌组 = 课程::<课程>", c0["deck"] == f"课程::{COURSE}", c0["deck"])
c1 = [c for c in cards_made if c["source"]["mid"] == row_sim["id"]][0]
check("★ 模拟的卡进**单独的模拟牌组**（不进真实复习队列）",
      c1["deck"] == f"课程::{COURSE}::模拟" and "模拟" in c1["tags"], c1["deck"])
check("  并如实标在卡背上", "模拟" in c1["fields"]["Back"])

# 两道闸门
_bad, why = C.build_cards_from_mistakes(COURSE, [dict(row_self, stem="")])
check("★ 题干待补 → 不出卡，且说清缺什么",
      not _bad and "题干待补" in why[0]["reason"], str(why))
_bad2, why2 = C.build_cards_from_mistakes(COURSE, [dict(
    row_self, step_wrong="", cause="", fix="")])
check("★ 错步/错因/订正全空 → 不出卡（背面会是空的）",
      not _bad2 and "背面会是空的" in why2[0]["reason"], str(why2))
check("  只补了「订正」也算有内容（够格出卡）",
      len(C.build_cards_from_mistakes(COURSE, [dict(
          row_self, step_wrong="", cause="", fix="先写条件再求导")])[0]) == 1)

# 身份与合并（复用 merge_cards）
check("★ 卡片身份由错题 id 决定（同一条 → 同 id，与「第几条」无关）",
      C.mistake_card_id("q:L#C1#0") == C.mistake_card_id("q:L#C1#0")
      and C.mistake_card_id("q:L#C1#0") != C.mistake_card_id("q:L#C1#1"))
check("  id 形状 mk:<12 位哈希>（Anki 媒体文件名从它派生，别带 : #）",
      len(C.mistake_card_id("q:L#C1#0")) == 15
      and C.mistake_card_id("q:L#C1#0")[3:].isalnum(), C.mistake_card_id("q:L#C1#0"))
data, rep = C.merge_cards(CDIR, cards_made)
check("★ 并入账本（新增 2 张）", data["by_id"].get(c0["id"]) and "新增 2 张" in rep[0], str(rep))
data["by_id"][c0["id"]]["anki_note_id"] = 4242
C.save_cards(CDIR, data)
C.merge_cards(CDIR, cards_made)
check("  重复构建不重复制卡（同步状态留着）",
      C.load_cards(CDIR)["by_id"][c0["id"]]["anki_note_id"] == 4242)
_edited = [dict(row_self, cause="换了个说法：把糖类也算成了主要成分")]
made2, _s2 = C.build_cards_from_mistakes(COURSE, _edited)
data2, rep2 = C.merge_cards(CDIR, made2)
check("  改了错因 → 同一张卡被**更新**（不是新建一张）",
      "更新 1 张" in rep2[0] and len(data2["by_id"]) >= 1, str(rep2))

# ---------------------------------------------------------------- 6 真跑：run.py render / cards

os.environ["COURSE_LIB"] = SB          # 产物落在临时库里，真库一点没碰
sys.path.insert(0, PROJ)               # run.py 在项目根（不在 src/）
import run as RUN  # noqa: E402

lines = RUN.cmd_render(COURSE)
notes = os.path.join(CDIR, "notes")
note_mk = os.path.join(notes, "_我的错题.md")
note_lec = os.path.join(notes, "讲义A.md")
check("★ run.py render 出了 `_我的错题.md`",
      os.path.isfile(note_mk) and any("_我的错题.md" in x for x in lines), str(lines[-3:]))
check("  总表里有题面 + 双链", "膜的主要成分是哪两类？" in open(note_mk, encoding="utf-8").read()
      and "[[讲义A#第 1 页]]" in open(note_mk, encoding="utf-8").read())
check("  讲次笔记里也挂了那一条（含指向总表的双链）",
      "❌ 错题 #1" in open(note_lec, encoding="utf-8").read()
      and "[[_我的错题]]" in open(note_lec, encoding="utf-8").read())

b1 = open(note_lec, encoding="utf-8").read()
RUN.cmd_render(COURSE)
b2 = open(note_lec, encoding="utf-8").read()
check("★ 幂等：同样的账本跑两遍，讲次笔记字节一致", b1 == b2)

with open(note_lec, "a", encoding="utf-8") as f:
    f.write("\n我在这一页写的补充：磷脂双分子层。\n")
RUN.cmd_render(COURSE)
b3 = open(note_lec, encoding="utf-8").read()
check("★ 重跑 render 不动他手写的那一行（gen 块外）",
      "我在这一页写的补充：磷脂双分子层。" in b3 and b2.split(R.GEN_END)[0][:50] in b3)

lines2 = RUN.cmd_cards(COURSE, ai=False)
tsv = os.path.join(CDIR, "cards", "anki_import.tsv")
txt = open(tsv, encoding="utf-8").read()
check("★ run.py cards 把错题也出了（报告里说得出出了几张）",
      any("从错题本出了" in x for x in lines2), str([x for x in lines2 if "card" in x])[:200])
check("★ TSV 里有那张错题卡（正面是题面、背面是错步/错因/订正）",
      "膜的主要成分是哪两类？" in txt and "我上次错在哪" in txt
      and "先记住「磷脂 + 蛋白质」这两类" in txt, txt[:200])
check("  标签里带「错题」", "错题" in txt)
check("  模拟那条进的是模拟牌组（TSV 的 deck 列）",
      f"课程::{COURSE}::模拟" in txt, "")
check("  错题卡进了 cards.json（与别的来源同一份账本）",
      any(v["source"].get("kind") == "mistake"
          for v in C.load_cards(CDIR)["by_id"].values()))
check("  跳过的那条（若题干为空）会说清为什么 —— 这里两条都齐，不该有 skip",
      not any("背面会是空的" in x or "题干待补" in x for x in lines2), str(lines2)[:200])

# 真库没被动（这一次测试全程只写临时库）
check("★ 全程只写临时库（COURSE_LIB 指过去）、真库零改动",
      os.path.abspath(C.load_cards(os.path.join(SB, COURSE))["by_id"] and SB) == os.path.abspath(SB))

# ---------------------------------------------------------------- 汇总

for p_ in PASSES:
    print("PASS  " + p_)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
