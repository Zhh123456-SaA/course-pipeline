# -*- coding: utf-8 -*-
"""③ 对账层的测试 —— 重点是**确定性**与**不假装判分**。

判据：`../../.ai-memory/workbench-reconcile-req.md`（用户裁决 A+B 档）。

为什么必须逐条钉（这一层的失效形态全是"静默错"，不报错、只是悄悄说错话）：
  ① 判错了（把"漏写依赖"放过，或把写对的判成错）→ 用户按错的对账改设计；
  ② **假装判了**（"这个职责写得对不对"给个 ✓）→ 比没有对账更坏：他会信；
  ③ 扫不到靶子还硬对 → 一屏假 ✓；
  ④ 老自由稿被吞掉（迁移时丢了内容）→ 他的字没了。

不联网、不碰真实靶子（靶子指到沙箱里的假工程）、不碰真实学习库。
跑法：python tests/test_reconcile.py
"""
from __future__ import annotations

import atexit
import json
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
import reconcile as R  # noqa: E402
import study as S  # noqa: E402
import targets as TG  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


ROOT = os.path.join(tempfile.gettempdir(), "course-pipeline-reconcile", str(os.getpid()))
LIB = os.path.join(ROOT, "架构设计")
FAKE = os.path.join(LIB, "_假靶子")
os.makedirs(os.path.join(LIB, ".ledger"), exist_ok=True)
os.makedirs(os.path.join(FAKE, "js"), exist_ok=True)
os.makedirs(os.path.join(FAKE, "test"), exist_ok=True)


def _cleanup() -> None:
    shutil.rmtree(ROOT, ignore_errors=True)
    p = os.path.dirname(ROOT)
    try:
        if os.path.isdir(p) and not os.listdir(p):
            os.rmdir(p)
    except OSError:
        pass


atexit.register(_cleanup)

# 假靶子：engine.js 用 PRNG，ui.js 用 Engine，孤.js 谁都（关系）没有
# ★ 用假的而不是真靶子：真靶子是用户的项目，测试不该去扫它（见 test_topic 同一决定）。
_FILES = {
    "js/prng.js": "/* 为什么不用 Math.random()：不可复现 */\n"
                  "(function (g) { g.FourYears = g.FourYears || {};\n"
                  "  FourYears.PRNG = { next: function () {} }; })(this);\n",
    "js/engine.js": "(function (g) { g.FourYears = g.FourYears || {};\n"
                    "  FourYears.Engine = { step: function () {\n"
                    "    return FourYears.PRNG.next(); } };\n"
                    "})(this);\n",
    "js/ui.js": "(function (g) { g.FourYears = g.FourYears || {};\n"
                "  FourYears.UI = { draw: function () { FourYears.Engine.step(); } };\n"
                "})(this);\n",
    "js/孤.js": "/* 没人引用它，它也不引用别人 */\n"
                "(function (g) { g.FourYears = g.FourYears || {};\n"
                "  FourYears.Lonely = {}; })(this);\n",
}
for _rel, _txt in _FILES.items():
    with open(os.path.join(FAKE, _rel), "w", encoding="utf-8", newline="\n") as f:
        f.write(_txt)
with open(os.path.join(LIB, ".targets.json"), "w", encoding="utf-8") as f:
    json.dump({"game": {"dir": FAKE}}, f, ensure_ascii=False)

FACTS = TG.scan(FAKE, "game")
check("  假靶子扫得出来（对账的事实源就位）", FACTS.get("ok") and FACTS["n_files"] == 4,
      str(FACTS.get("n_files")))


def _st(items: list[dict], rule: str) -> list[dict]:
    return [x for x in items if x["rule"] == rule]


# ---------------------------------------------------------------- 1 洗形状

wild = R.normalize({"components": [{"name": " a.js ", "duty": "", "坏键": "x"},
                                   {"name": "", "duty": "", "deps": ""}],
                    "tradeoffs": "不是列表", "野段": [1, 2], "notes": " 想说的话 "})
check("★ 只认声明过的段与列（账本里不许长野字段）",
      set(wild) == {"components", "contracts", "tradeoffs", "notes"}, str(sorted(wild)))
check("  整行全空的丢掉（点了「加一行」没填不算数）", len(wild["components"]) == 1,
      str(wild["components"]))
check("  格里的空白掐掉、非列表当空", wild["components"][0]["name"] == "a.js"
      and wild["tradeoffs"] == [] and wild["notes"] == "想说的话", str(wild))
check("  超长单元格截断", len(R.normalize({"notes": "字" * 9999})["notes"]) <= 4000)
check("  行数有上限（防手滑把整篇文章贴进来）",
      len(R.normalize({"components": [{"name": f"f{i}.js"} for i in range(99)]})["components"])
      == R.MAX_ROWS)
check("★ 空稿认得出（对账要先说这一句，别一股脑报 20 条）",
      R.is_empty({}) and R.is_empty(R.empty_form())
      and not R.is_empty({"notes": "有一句话"}))

# ---------------------------------------------------------------- 2 B 档：取舍完整性

items = R.check_tradeoffs({})
check("★ 一条取舍都没写 → 点名（B0）",
      len(items) == 1 and items[0]["rule"] == "B0" and items[0]["status"] == "bad",
      str(items))
items = R.check_tradeoffs({"tradeoffs": [{"choice": "单进程", "cost": "不能联机"}]})
check("★ 缺「什么条件下相反做法更好」→ 点名（Q8 的硬规矩）",
      any(x["rule"] == "B1" and x["status"] == "bad"
          and "什么条件下相反做法更好" in x["expect"] for x in items),
      str(items))
items = R.check_tradeoffs({"tradeoffs": [{"choice": "单进程"}]})
check("  缺代价也点名", any("代价" in x["expect"] for x in items), str(items))
items = R.check_tradeoffs({"tradeoffs": [{"choice": "单进程",
                                          "alt": "要跨机同步时就该上服务端",
                                          "cost": "不能联机"}]})
check("  三条齐全 → 一条 bad 都没有", not items, str(items))

# ---------------------------------------------------------------- 3 A 档：事实对账

FORM_OK = {
    "components": [
        {"name": "engine.js", "duty": "算分", "deps": "prng.js", "used_by": "ui.js"},
        {"name": "prng.js", "duty": "随机", "deps": "", "used_by": "engine.js"},
    ],
    "contracts": [{"provider": "engine.js", "consumer": "ui.js",
                   "io": "step() 返回一步结果", "on_fail": "抛错"}],
    "tradeoffs": [{"choice": "单进程", "alt": "要跨机同步时上服务端", "cost": "不能联机"}],
    "notes": "要把 engine.js 拆开，得先动 ui.js",
}
items = R.check_facts(FORM_OK, FACTS)
check("★ 名字对、依赖对 → ok（不是一律报错）",
      all(x["status"] == "ok" for x in _st(items, "R1") + _st(items, "R2") + _st(items, "R3")),
      json.dumps(items, ensure_ascii=False)[:200])
check("  R1 认 basename（写 src/engine.js 也算对）",
      all(x["status"] == "ok" for x in R.check_facts(
          {"components": [{"name": "src/engine.js"}]}, FACTS) if x["rule"] == "R1"))

items = R.check_facts({"components": [{"name": "foo.js"}]}, FACTS)
r1 = _st(items, "R1")
check("★ 写了个靶子里没有的组件 → bad 且点名", r1 and r1[0]["status"] == "bad"
      and "foo.js" in r1[0]["got"], str(r1))
check("  bad 的那条**绝不**同时标 ok（不许两头都说）",
      not any(x["rule"] == "R1" and x["status"] == "ok" for x in items))

items = R.check_facts({"components": [{"name": "engine.js", "deps": "ui.js"}]}, FACTS)
r2 = _st(items, "R2")
check("★ 依赖写错 → 既有「多写」也有「漏写」，并附现扫到的",
      r2 and r2[0]["status"] == "bad" and "多写" in r2[0]["got"]
      and "漏写" in r2[0]["got"] and "prng.js" in r2[0]["note"], str(r2))

items = R.check_facts({"components": [{"name": "prng.js", "used_by": ""}]}, FACTS)
r3 = _st(items, "R3")
check("★ 「被谁依赖」留空但现扫确实有 → 漏写点名",
      r3 and r3[0]["status"] == "bad" and "engine.js" in r3[0]["got"], str(r3))

items = R.check_facts({"contracts": [{"provider": "引擎", "consumer": "界面"}]}, FACTS)
r4 = _st(items, "R4")
check("★ 契约里没写文件名 → **unknown**（写文件名才判得了）",
      r4 and all(x["status"] == "unknown" for x in r4), str(r4))
items = R.check_facts({"contracts": [{"provider": "nope.js"}]}, FACTS)
check("  契约里写了不存在的文件 → bad",
      any(x["rule"] == "R4" and x["status"] == "bad" for x in items), str(items))

items = R.check_facts({"notes": "要证明划错了，得改 不存在的.js"}, FACTS)
check("  自由区提到的文件不存在 → bad",
      any(x["rule"] == "R5" and x["status"] == "bad" for x in items), str(items))
items = R.check_facts({"notes": "得先动 ui.js"}, FACTS)
check("  自由区提到真文件 → ok",
      any(x["rule"] == "R5" and x["status"] == "ok" for x in items), str(items))

items = R.check_facts(FORM_OK, FACTS)
r6 = _st(items, "R6")
check("★「一句话职责」判不了 → **显式标 unknown**（绝不假装判了）",
      r6 and r6[0]["status"] == "unknown" and "AI 评审" in r6[0]["note"], str(r6))
check("★ 对账里没有第四种状态（ok/bad/unknown）",
      {x["status"] for x in items} <= {"ok", "bad", "unknown"},
      str({x["status"] for x in items}))

# ---------------------------------------------------------------- 4 跑一次（只读）

before = TG.fingerprint(FAKE)
out = R.reconcile(LIB, FORM_OK, "game")
after = TG.fingerprint(FAKE)
check("★ 对账跑得通，带扫描时间与靶子 commit（事实要对得上时间点）",
      out.get("ok") and out.get("at") and out.get("n_files") == 4, str(out)[:200])
check("★ 跑完靶子**一个字节都没动**（untouched）", out.get("untouched") is True
      and before == after)
check("  三种状态都统计了", set(out["summary"]) == {"ok", "bad", "unknown"},
      str(out["summary"]))

out2 = R.reconcile(LIB, {}, "game")
check("★ 空稿：只给一句话，不硬报一堆", out2.get("ok") and out2.get("empty")
      and out2["items"] == [], str(out2)[:160])

# 没配靶子 / 配了个不存在的目录 → 一句人话，**绝不给假 ✓**
# ★ 这一类**不能**拿 game 在"没配置的库"里试：game 的兜底位置是**用户的真项目**
#   （targets.TARGETS["game"]["fallback_dir"] = D:\数智作品\signal-commander），
#   测试绝不去碰它 —— 连扫都不扫（第一次写这条时就被它抓到了）。
NOWHERE = os.path.join(ROOT, "配了个不存在的目录")
os.makedirs(NOWHERE, exist_ok=True)
with open(os.path.join(NOWHERE, ".targets.json"), "w", encoding="utf-8") as f:
    json.dump({"game": {"dir": os.path.join(NOWHERE, "根本没有这个工程")}}, f,
              ensure_ascii=False)
out3 = R.reconcile(NOWHERE, FORM_OK, "game")
check("★ 扫不到靶子（目录不在）→ 明确说「没告诉我它在哪儿」，而不是假 ✓",
      (not out3.get("ok")) and "靶子" in (out3.get("msg") or "")
      and not out3.get("items"), str(out3))
out4 = R.reconcile(LIB, FORM_OK, "backend")
check("  还没造的靶子（backend 教具，兜底为空）也给一句人话", not out4.get("ok"),
      str(out4)[:120])

# ---------------------------------------------------------------- 5 存 / 读（账本）

LES = "架构设计:W3:W3:topic"
r = S.save_form(LIB, LES, "design", R.normalize(FORM_OK))
check("★ 结构化设计稿进账本", r.get("ok") and r.get("n_rows") == 4, str(r))
got = S.form_of(LIB, LES)
check("  读回来的形状能直接喂给对账（normalize 后一致）",
      R.normalize(got) == R.normalize(FORM_OK), json.dumps(got, ensure_ascii=False)[:160])
check("  带上了保存时间（页面显示用）", bool(got.get("at")))
check("  没存过的节 → 空表，不炸", S.form_of(LIB, "别的节") == {})
check("★ 老自由稿（answers.design）不被这个新键碰",
      S.answers_of(LIB, LES) == {}, str(S.answers_of(LIB, LES)))

# ---------------------------------------------------------------- 6 接线（源码级）

_serve = open(os.path.join(PROJ, "src", "serve.py"), encoding="utf-8").read()
_topic = open(os.path.join(PROJ, "src", "topic.py"), encoding="utf-8").read()
check("★ 服务端有 /api/design-form（存表单）与 /api/reconcile（对账）",
      '"/api/design-form"' in _serve and '"/api/reconcile"' in _serve)
check("★ 存之前先 normalize（账本里不许长野字段）",
      "reconcile.normalize(payload.get(\"form\")" in _serve)
check("★ 对账读的是**账本里那份**（不是页面传来的草稿）",
      "study.form_of(" in _serve and "reconcile.reconcile(" in _serve)
check("★ 单元页由 reconcile.SECTIONS 驱动（不是 HTML 里另写一份表头）",
      "for s in reconcile.SECTIONS" in _topic and "form_html()" in _topic)
check("★ 老的大文本框（id=\"design\"）已经不在了（③ 就是把它换掉）",
      'id="design"' not in _topic)

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
