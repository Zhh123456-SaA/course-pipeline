# -*- coding: utf-8 -*-
"""存量补讲的测试 —— 重点是**挑段判据 / 幂等 / 不造垃圾卡**。

为什么必须有（判据 `../../.ai-memory/tutor-answer-first-req.md`，用户裁决「要，先备份再回填」）：
老阶梯让 AI **整段都在反问**，实测有一段 9 轮对话 `gave_answer` 全 false ——
既没有答案，也**出不了卡**（出卡闸门要求 gave_answer）。
所以要把这些旧段**补一次讲解**。而"补"这个动作会：

  ① 动**真实的学习库账本**（唯一真相源）→ 必须先备份、且只有该动的段被动；
  ② 可能**重复补**（同一段补两遍=账本里冒出两条讲解）→ 必须幂等；
  ③ 可能把一句反问当成"答案"写进去 → 那就是**垃圾卡**（本项目为垃圾卡返工过一次）。

这三条都是"静默失效"型：错了不报错，只是账本悄悄变脏。所以逐条钉住。

不启真服务、不联网（引擎都换掉）、不碰真实学习库。
跑法：python tests/test_backfill.py
"""
from __future__ import annotations

import atexit
import glob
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
import backfill as B  # noqa: E402
import cards as C  # noqa: E402
import study as S  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


# ---------------------------------------------------------------- 沙箱

ROOT = os.path.join(tempfile.gettempdir(), "course-pipeline-backfill", str(os.getpid()))
LIB = os.path.join(ROOT, "某课")
os.makedirs(os.path.join(LIB, ".ledger"), exist_ok=True)
LEDGER = S.study_ledger_path(LIB)
L1 = "某课:讲次:节:survey"


def _cleanup() -> None:
    shutil.rmtree(ROOT, ignore_errors=True)
    p = os.path.dirname(ROOT)
    try:
        if os.path.isdir(p) and not os.listdir(p):
            os.rmdir(p)
    except OSError:
        pass


atexit.register(_cleanup)


def _bytes() -> bytes:
    with open(LEDGER, "rb") as f:
        return f.read()


def _th(tid: str) -> dict:
    for t in S.threads_of(LIB, L1):
        if t["tid"] == tid:
            return t
    return {}


def _explode(*a, **kw):
    raise AssertionError("这一步不该调模型")


# ---------------------------------------------------------------- 1 挑段判据
# 段 A 的形状**照抄**真实事故（生物第 16 页那段，tid m16-1_6_98_49）：
# 他问事实题，AI 一路反问，一次讲解都没给。
A_TID = "m16-1_6_98_49"
S.append_ladder(LIB, L1, 16, "整合膜蛋白其实和膜没有作用，只有亲水疏水作用吗",
                "你说的作用是指哪种？共价键、离子键、还是疏水作用？", tid=A_TID)
S.append_ladder(LIB, L1, 16, "对，范德华力",
                "那范德华力和疏水作用是同一个东西吗？", tid=A_TID)
S.append_ladder(LIB, L1, 16, "包含的",
                "那是谁在真正把膜蛋白往膜里推？", tid=A_TID)
# 段 B：讲过一次 → 不用补
S.append_ladder(LIB, L1, 20, "脂筏为什么能当信号转导平台",
                "脂筏富含胆固醇和鞘脂，所以能把信号分子浓缩在一起。", tid="m20-b",
                gave_answer=True)
# 段 C：只有 1 轮 → 不补（没来回，等于重新出题）
S.append_ladder(LIB, L1, 30, "这是什么", "你觉得呢？", tid="m30-c")
# 段 D：已经补过 → 跳过
S.append_ladder(LIB, L1, 40, "老的一段", "你先说说？", tid="m40-d")
S.append_ladder(LIB, L1, 40, "嗯", "再想想？", tid="m40-d")
S.append_ladder(LIB, L1, 40, B.BACKFILL_Q,
                "这是上一次补的讲解正文，够长了够长了够长了够长了。",
                tid="m40-d", gave_answer=True, backfill=True)

check("★ 整段只在反问 → 要补（真实事故那一段的形状）",
      B.needs_backfill(_th(A_TID)))
check("  讲过一次的段 → 不用补", not B.needs_backfill(_th("m20-b")))
check("  只有 1 轮的段 → 不补", not B.needs_backfill(_th("m30-c")))
check("★ 已经补过的段 → 认得出（幂等的判据）",
      not B.needs_backfill(_th("m40-d")) and B.already_backfilled(LIB, _th("m40-d")))
check("  没补过的段不误判", not B.already_backfilled(LIB, _th(A_TID)))
check("  补讲轮带着 backfill 标记、且算「讲了」",
      _th("m40-d")["backfilled"] and _th("m40-d")["gave_answer"])
check("  普通轮次**原始账本条目**里不带那个键（只在为 True 时写，字节不漂）",
      all("backfill" not in x for x in S.ladder_of(LIB, L1)
          if not x.get("backfill") and x.get("tid") == A_TID))

# ---------------------------------------------------------------- 2 dry-run 是只读的

before = _bytes()
_chat0, _avail0 = B.engine.chat, B.engine.available
B.engine.chat = _explode          # dry-run 要是敢调模型，这里就会炸
B.engine.available = lambda *a, **k: (True, "ok")
try:
    dry = B.backfill(LIB, dry_run=True)
finally:
    B.engine.chat, B.engine.available = _chat0, _avail0
check("★ dry-run 一个字都不写账本", _bytes() == before)
check("  dry-run 也不调模型（拿一个会抛错的引擎顶着跑）", bool(dry))
check("  报告里点名要补哪一段、几轮",
      any(A_TID in x and "3 轮" in x for x in dry), str(dry)[:200])
check("  dry-run 不留备份（没动就不用备）",
      not glob.glob(os.path.join(LIB, ".ledger", "backups", "study.json.*")))
check("  不需要补的段不出现在报告里", not any("m20-b" in x for x in dry))

# ---------------------------------------------------------------- 3 真补讲（引擎换掉）

ANSWER = ("整合膜蛋白和膜之间没有共价键。把它按在膜里的是疏水效应：膜中间的脂肪酸尾是"
          "疏水的，水分子待在疏水侧链旁边会失去一部分氢键，整个体系为了少损失熵，"
          "就把蛋白的疏水段挤进膜内，亲水段留在膜两侧的水里。")
_prompts: list[str] = []
_systems: list[str] = []
_chat, _avail, _strip = B.engine.chat, B.engine.available, B.engine.strip_think
B.engine.available = lambda *a, **k: (True, "ok")
B.engine.strip_think = lambda s: (s or "").strip()
B.engine.chat = (lambda system, prompt, **kw:
                 (_systems.append(system), _prompts.append(prompt), (ANSWER, {}))[2])
try:
    got = B.backfill(LIB)
finally:
    B.engine.chat, B.engine.available, B.engine.strip_think = _chat, _avail, _strip

a_after = _th(A_TID)
check("★ 补讲写进了那一段（不是新起一段）",
      a_after.get("n") == 4 and a_after["turns"][-1]["backfill"], str(a_after.get("n")))
check("  那一轮记成「真的讲了」（出卡的前提）", a_after["turns"][-1]["gave_answer"])
check("  它的提问字段是「（补讲）」—— 他没问这句，不能冒充他的问题",
      a_after["turns"][-1]["q"] == B.BACKFILL_Q)
check("  章节/页号对得上", a_after.get("lesson") == L1 and a_after.get("page") == 16)
check("  讲解正文进账本了", "疏水效应" in a_after["turns"][-1]["a"])
check("★ prompt 带上了整段来回（AI 才知道你们在聊什么）",
      _prompts and "整合膜蛋白" in _prompts[-1] and "对，范德华力" in _prompts[-1],
      (_prompts[-1][:200] if _prompts else ""))
check("  prompt 里明说了「你一次都没讲」",
      _systems and "一次都没有把答案讲出来" in _systems[-1])
check("  报告里有逐段结果", any("补了" in x and A_TID in x for x in got), str(got)[:240])

bak = sorted(glob.glob(os.path.join(LIB, ".ledger", "backups", "study.json.*")))
check("★ 动手前先备份（账本是唯一真相源）", bool(bak), "没找到备份")
if bak:
    with open(bak[-1], encoding="utf-8") as f:
        _raw = f.read()
    # ★ 判据要用**这次新写进去的那段正文**，不能用「（补讲）」——
    #   夹具里本来就有一段早先补过的（段 D），拿它当判据会永远为假。
    check("  备份是**动手前**那一份（这次补的讲解还不在里面）",
          "疏水效应" not in _raw)

# ★ 只动该动的段：别的段一个轮次都不能多
check("★ 只动该动的段（讲过的段没被塞东西）", _th("m20-b").get("n") == 1)
check("  1 轮的段也没被塞", _th("m30-c").get("n") == 1)
check("  已经补过的段没被补第二遍", _th("m40-d").get("n") == 3)

# 幂等的判据用**字节**，不用"轮数没变"（漏写一个字段它照样能过）
after_first = _bytes()

# ---------------------------------------------------------------- 4 幂等：重跑不再补
B.engine.chat = _explode          # 重跑要是还敢调模型，这里就炸
B.engine.available = lambda *a, **k: (True, "ok")
try:
    again = B.backfill(LIB)
finally:
    B.engine.chat, B.engine.available = _chat, _avail
check("★ 重跑：没有需要补讲的段（幂等）",
      all("没有需要补讲的段" in x for x in again), str(again)[:200])
check("  账本一个字节都没变（幂等是字节级的）", _bytes() == after_first)
check("  那段仍然是 4 轮（没冒出新的一轮）", _th(A_TID).get("n") == 4)

# ---------------------------------------------------------------- 5 质量闸门：反问不当答案
S.append_ladder(LIB, L1, 50, "第五段的第一问", "你先说说？", tid="m50-e")
S.append_ladder(LIB, L1, 50, "嗯", "再想想？", tid="m50-e")
B.engine.available = lambda *a, **k: (True, "ok")
B.engine.strip_think = lambda s: (s or "").strip()
B.engine.chat = lambda system, prompt, **kw: ("那你觉得呢？", {})
try:
    bad = B.backfill(LIB)
finally:
    B.engine.chat, B.engine.available, B.engine.strip_think = _chat, _avail, _strip
check("★ 补出来的是反问 → **不写账本**（宁可少补，也不造垃圾卡）",
      _th("m50-e").get("n") == 2, str(_th("m50-e").get("n")))
check("  报告里如实说了原因", any("不像讲解" in x for x in bad), str(bad)[:240])

# ---------------------------------------------------------------- 6 目的达成：终于出得了卡
cards, skipped = C.build_cards_from_threads("某课", "讲次", "讲义.pdf", "a" * 40,
                                            S.threads_of(LIB, L1))
mine = [c for c in cards if c["source"].get("tid") == A_TID]
check("★ 回填的目的达成：这段对话终于出得了卡（改之前是 0 张）",
      len(mine) == 1, f"{len(mine)} 张")
if mine:
    check("  卡背 = 补的讲解", "疏水效应" in mine[0]["fields"]["Back"],
          mine[0]["fields"]["Back"][:120])
    check("★ 卡面 = **他当时问的那一问**（补讲轮的「（补讲）」绝不能当题面）",
          "整合膜蛋白" in mine[0]["fields"]["Front"], mine[0]["fields"]["Front"][:120])
check("  那些纯反问的轮次仍然不出卡（闸门没被放松）",
      any(s.get("page") == 16 and "只是在反问你" in s.get("reason", "")
          for s in skipped),
      str(skipped)[:240])

# ---------------------------------------------------------------- 7 超长段落掐中间
long_turns = [{"q": f"第{i}问", "a": f"第{i}答"} for i in range(40)]
txt = B.transcript(long_turns)
check("★ 超长段落掐中间留头尾（他最开始问的 + 最后卡在哪）",
      "（中间若干轮略）" in txt and "第0问" in txt and "第39问" in txt
      and "第20问" not in txt)
check("  正常长度不掐", "（中间若干轮略）" not in B.transcript(long_turns[:5]))
p = B.build_prompt({"turns": long_turns[:3], "title": "他最开始那一问"})
check("  补讲 prompt 里有「他最开始问的」", "他最开始问的" in p and "他最开始那一问" in p)
check("  而且要求结尾别再问问题（他已经被问够了）",
      "不要再问问题" in B.SYSTEM)

# ---------------------------------------------------------------- 8 run.py 接线
_src = open(os.path.join(PROJ, "run.py"), encoding="utf-8").read()
check("★ run.py 有 refill 动作（存量补讲靠它跑）",
      '"refill"' in _src and "cmd_refill" in _src and "backfill_mod" in _src)
check("  refill 可以不带 --course（= 整个学习库扫一遍）",
      '("serve", "refill")' in _src)
check("  有 --dry-run（先看清楚要动哪些段再动手）", '"--dry-run"' in _src)

# ---------------------------------------------------------------- 汇总

for p_ in PASSES:
    print("PASS  " + p_)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
