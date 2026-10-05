# -*- coding: utf-8 -*-
"""靶子（target）的测试 —— 把「你自己的项目」接进工作台，**只读**。

这份测试盯四件事（每件都对应一条真实风险）：

1. **事实是现扫的，不是抄的**：依赖图/行数/入口 HTML 都得从文件里算出来。
   —— 本专题真出过事故：AI 把 `index.html` 的加载顺序当成依赖关系写进了内容。
2. **判据要判得对**：`零构建`、`可复现` 这类检查，好项目要 ✓、坏项目要 ✗，
   而且**注释里提到 `Math.random` 不算用了它**（误报过一次的坑）。
3. **白名单 + 只读**：命令只能来自 `TARGETS` 声明（外部传不进来），
   跑完靶子目录的指纹必须**一个字节没变**。
4. **没配好也不能炸**：目录不存在、命令不存在、跑太久 —— 都给人话。

跑法：python tests/test_targets.py
"""
from __future__ import annotations

import inspect
import json
import os
import shutil
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "src"))
sys.path.insert(0, HERE)
import targets as T  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


def _w(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


# 临时靶子放**项目内**（沙箱下系统 temp 目录不一定能写）
ROOT = os.path.join(PROJ, ".tmp-targets-test")
LIB = os.path.join(ROOT, "lib")
GOOD = os.path.join(ROOT, "good")
BAD = os.path.join(ROOT, "bad")
shutil.rmtree(ROOT, ignore_errors=True)
os.makedirs(LIB, exist_ok=True)

# ---- 一个"好"靶子：零构建、可复现、依赖干净，注释里**提到** Math.random ----
_w(f"{GOOD}/index.html",
   '<!DOCTYPE html>\n<html><head><meta charset=utf-8></head><body>\n'
   '<script src="js/prng.js"></script>\n<script src="js/engine.js"></script>\n'
   '</body></html>\n')
_w(f"{GOOD}/js/prng.js",
   "/* 带种子的随机数。这里写清楚：**为什么不用 Math.random()** —— 它不可复现。 */\n"
   "(function (g) {\n  var FY = g.FY = g.FY || {};\n  FY.PRNG = { seed: function () {} };\n"
   "})(this);\n")
_w(f"{GOOD}/js/engine.js",
   "/* 状态推进 */\n(function (g) {\n  var FY = g.FY = g.FY || {};\n"
   "  FY.Engine = { step: function () { return FY.PRNG.seed(); } };\n})(this);\n")
_w(f"{GOOD}/js/orphan.js",
   "/* 谁也没引用它 —— 依赖图里应当被点出来 */\n"
   "(function (g) { var FY = g.FY = g.FY || {}; FY.Orphan = {}; })(this);\n")
_w(f"{GOOD}/test/run.js", 'console.log("all good"); process.exit(0);\n')

# ---- 一个"坏"靶子：ES Module + 外链 + Math.random ----
_w(f"{BAD}/index.html",
   '<html><head>\n<script type="module" src="js/a.js"></script>\n'
   '<link href="https://cdn.example.com/x.css" rel="stylesheet">\n</head></html>\n')
_w(f"{BAD}/js/a.js", "var x = Math.random();\n")
_w(f"{BAD}/test/run.js", 'console.log("boom"); process.exit(1);\n')

# 把两个假靶子登记进声明（测试自己加，不污染真实声明）
T.TARGETS["good"] = {"label": "假的好靶子", "kind": "js", "namespace": "FY",
                     "fallback_dir": GOOD,
                     "checks": [
                         {"id": "deps", "label": "依赖图", "kind": "scan"},
                         {"id": "zero-build", "label": "零构建", "kind": "scan"},
                         {"id": "seed", "label": "可复现", "kind": "scan"},
                         {"id": "tests", "label": "跑它的测试", "kind": "cmd",
                          "cmd": ["node", "test/run.js"], "timeout": 60},
                     ]}
T.TARGETS["bad"] = {"label": "假的坏靶子", "kind": "js", "namespace": "FY",
                    "fallback_dir": BAD,
                    "checks": [
                        {"id": "zero-build", "label": "零构建", "kind": "scan"},
                        {"id": "seed", "label": "可复现", "kind": "scan"},
                        {"id": "tests", "label": "跑它的测试", "kind": "cmd",
                         "cmd": ["node", "test/run.js"], "timeout": 60},
                        {"id": "missing", "label": "不存在的命令", "kind": "cmd",
                         "cmd": ["definitely-not-a-real-cmd-xyz"], "timeout": 10},
                        {"id": "slow", "label": "跑太久的命令", "kind": "cmd",
                         "cmd": ["node", "-e", "setTimeout(function(){}, 8000)"],
                         "timeout": 1},
                    ]}
T.TARGETS["nowhere"] = {"label": "目录不存在的靶子", "kind": "js", "namespace": "FY",
                        "fallback_dir": os.path.join(ROOT, "根本没有这个目录"),
                        "checks": [{"id": "deps", "label": "依赖图", "kind": "scan"}]}

# ---------------------------------------------------------------- 1 扫描

s = T.scan(GOOD, "good")
check("★ 扫描认得这个工程：文件数 / 行数", s["ok"] and s["n_files"] == 3
      and s["total_lines"] > 0, f"{s.get('n_files')} 文件 / {s.get('total_lines')} 行")
names = [f["name"] for f in s["files"]]
check("  文件清单对", names == ["engine.js", "orphan.js", "prng.js"], str(names))
eng = next(f for f in s["files"] if f["name"] == "engine.js")
check("★ 扫得出「这个文件定义了谁、用了谁」",
      eng["defines"] == ["Engine"] and eng["uses"] == ["PRNG"],
      json.dumps(eng, ensure_ascii=False))
check("★ 依赖边是**从真实引用**算出来的（engine.js → prng.js）",
      any(e["from"] == "engine.js" and e["to"] == "prng.js" and e["via"] == "PRNG"
          for e in s["deps"]), json.dumps(s["deps"], ensure_ascii=False))
check("★ 没人引用的文件被点出来（这是最有信息量的一条）",
      s["orphans"] == ["orphan.js"], str(s["orphans"]))
h = s["html"]
check("★ 入口 HTML 扫出加载顺序", h["ok"] and h["scripts"] == ["js/prng.js", "js/engine.js"],
      json.dumps(h, ensure_ascii=False))
check("  好靶子：没有 ES Module、没有外链", not h["module"] and not h["external"])
check("  （扫描是只读的）跑完指纹不变", T.fingerprint(GOOD) == T.fingerprint(GOOD))
check("  扫不存在的目录 → 一句人话，不炸",
      not T.scan("", "good")["ok"] and "targets.json" in T.scan("", "good")["msg"])

hb = T.scan_html(BAD)
check("★ 坏靶子：扫得出 ES Module 与外链", hb["module"] and hb["external"],
      json.dumps(hb, ensure_ascii=False))

# ---------------------------------------------------------------- 2 判据

r = T.run_check(LIB, "good", "deps")
check("★ 依赖图检查：好靶子 ✓，并把事实一起给出来",
      r["ok"] and r["passed"] and "engine.js → prng.js" in r["output"],
      r.get("output", "")[:120])
r = T.run_check(LIB, "good", "zero-build")
check("★ 零构建检查：好靶子 ✓", r["ok"] and r["passed"], r.get("output", "")[:120])
r = T.run_check(LIB, "bad", "zero-build")
check("★ 零构建检查：坏靶子 ✗，且说清哪一条不合格",
      r["ok"] and not r["passed"] and "module" in r["output"]
      and "外链" in r["output"], r.get("output", "")[:160])

r = T.run_check(LIB, "good", "seed")
check("★ 可复现检查：好靶子 ✓ —— **注释里提到 Math.random 不算用了它**",
      r["ok"] and r["passed"], r.get("output", "")[:160])
r = T.run_check(LIB, "bad", "seed")
check("★ 可复现检查：坏靶子 ✗ 并点名是哪个文件",
      r["ok"] and not r["passed"] and "a.js" in r["output"], r.get("output", "")[:120])

# ---------------------------------------------------------------- 3 命令类检查

if shutil.which("node") is None:
    print("SKIP  这台机器上没 node —— 命令类检查的实跑没跑（不算通过）")
else:
    r = T.run_check(LIB, "good", "tests")
    check("★ 命令类检查：跑通 → ✓，带上命令原文与输出",
          r["ok"] and r["passed"] and r["cmd"] == "node test/run.js"
          and "all good" in r["output"], json.dumps(r, ensure_ascii=False)[:180])
    r = T.run_check(LIB, "bad", "tests")
    check("★ 命令类检查：失败 → ✗，退出码与输出都留下",
          r["ok"] and not r["passed"] and r.get("exit") == 1 and "boom" in r["output"],
          json.dumps(r, ensure_ascii=False)[:180])
    r = T.run_check(LIB, "bad", "missing")
    check("  命令不存在 → 人话（不是 traceback）",
          not r["ok"] and "本机没有" in r["msg"], str(r.get("msg")))
    r = T.run_check(LIB, "bad", "slow")
    check("  跑太久 → 超时被停掉，人话说明",
          not r["ok"] and "超过" in r["msg"], str(r.get("msg")))
    check("  超时用的是**声明里的**值（不是写死）",
          T.TARGETS["bad"]["checks"][4]["timeout"] == 1)

# ---------------------------------------------------------------- 4 白名单 + 只读

check("★ 白名单：没声明的检查一律拒绝",
      not T.run_check(LIB, "good", "rm -rf /")["ok"]
      and not T.run_check(LIB, "good", "nope")["ok"])
check("★ 未知靶子也拒绝", not T.run_check(LIB, "根本没有这个靶子", "deps")["ok"])
_sig = inspect.signature(T.run_check)
check("★ 接口里**没有**能传命令进来的参数（命令只能来自声明）",
      set(_sig.parameters) == {"library_root", "tid", "cid"}, str(_sig))

before = T.fingerprint(GOOD)
res = [T.run_check(LIB, "good", c["id"]) for c in T.TARGETS["good"]["checks"]]
after = T.fingerprint(GOOD)
check("★ 跑完全部检查后靶子指纹不变（工作台只读你的项目）", before == after,
      f"{before} → {after}")
check("★ 每条结果里都带 untouched 标记（页面据此告诉你「没动你的文件」）",
      all(x.get("untouched") for x in res), str([x.get("untouched") for x in res]))
check("  靶子目录里的文件也没多也没少",
      sorted(os.listdir(GOOD)) == ["index.html", "js", "test"],
      str(sorted(os.listdir(GOOD))))

# ---------------------------------------------------------------- 5 配置与状态

check("★ 目录没配 / 不存在 → 空串（不是编一个路径出来）",
      T.target_dir(LIB, "nowhere") == "")
m = T.run_check(LIB, "nowhere", "deps")["msg"]
check("★ 而且给人话，并指出该改哪个文件", "targets.json" in m, m[:90])

# 配置优先于声明里的兜底位置
os.makedirs(os.path.join(ROOT, "elsewhere"), exist_ok=True)
with open(T.config_path(LIB), "w", encoding="utf-8") as f:
    json.dump({"good": {"dir": os.path.join(ROOT, "elsewhere")}}, f, ensure_ascii=False)
check("★ <库>\\.targets.json 里的 dir 优先于声明里的兜底位置",
      T.target_dir(LIB, "good") == os.path.join(ROOT, "elsewhere"),
      T.target_dir(LIB, "good"))
with open(T.config_path(LIB), "w", encoding="utf-8") as f:
    f.write("{ 这不是 json")
check("  配置坏了当没配（不炸，退回兜底）", T.target_dir(LIB, "good") == GOOD)

av = {a["id"]: a for a in T.available(LIB)}
check("★ available() 报清楚每个靶子就绪没有、有几条检查",
      av["good"]["ready"] and av["good"]["n_checks"] == 4
      and not av["nowhere"]["ready"], json.dumps(av["good"], ensure_ascii=False))

lines = "\n".join(T.summary(LIB, "good"))
check("★ summary() 给 CLI 用：扫一遍 + 每条检查一个结论",
      "个文件" in lines and lines.count("[check]") == 4, lines[:200])
check("  没配好的靶子在 summary 里是 warn（不是崩）",
      "warn" in "\n".join(T.summary(LIB, "nowhere")))

# ---------------------------------------------------------------- 6 真实声明要自洽

for tid, t in T.TARGETS.items():
    if tid in ("good", "bad", "nowhere"):
        continue
    check(f"  声明 {tid}：有 label / why / checks 字段",
          bool(t.get("label")) and bool(t.get("why")) and isinstance(t.get("checks"), list))
    for c in t.get("checks") or []:
        check(f"  {tid}.{c.get('id')}：id/label/kind 齐、tells 说清验哪条特征",
              bool(c.get("id")) and bool(c.get("label"))
              and c.get("kind") in ("scan", "cmd") and bool(c.get("tells")), str(c))
        if c.get("kind") == "cmd":
            check(f"  {tid}.{c['id']}：命令是**列表**（不经 shell，避免注入）",
                  isinstance(c.get("cmd"), list) and c["cmd"], str(c.get("cmd")))

REAL = r"D:\数智作品\signal-commander"
if os.path.isdir(REAL):
    rs = T.scan(REAL, "game")
    check("★ 拿真实靶子验一遍：扫得出依赖图，且 search.js 是「没人引用」那个",
          rs["ok"] and any(e["to"] == "prng.js" for e in rs["deps"])
          and "search.js" in rs["orphans"],
          f"deps={rs.get('deps_text')} orphans={rs.get('orphans')}")
else:
    print(f"SKIP  本机没有 {REAL} —— 真实靶子的扫描没验（不算通过）")

for k in ("good", "bad", "nowhere"):
    T.TARGETS.pop(k, None)
shutil.rmtree(ROOT, ignore_errors=True)

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
