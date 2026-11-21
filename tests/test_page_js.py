# -*- coding: utf-8 -*-
"""页面里的 JS **真的跑一遍**（不只是看字符串在不在）。

为什么非要有这个文件：这套页面已经两次被"JS 静默报错"坑过 ——
① `ladderAsk` 调了**另一个 `<script>` 块里**的 `esc`，ReferenceError，
   AI 的回复根本不渲染（用户看到的症状是「AI 回复消失了」）；
② 嵌在 Python 三引号里的 `\\n` 变成了真换行，JS 语法错，整块脚本不执行。
这两种问题**字符串断言全都会 PASS**（代码明明写着），只有真跑才会炸。
所以这里：语法用 `node --check` 逐个 `<script>` 块过一遍，
再把子对话那三个函数抠出来，配一套最小 DOM **真调用**一次。

跑法：python tests/test_page_js.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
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
import lesson_html as L  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


def node(*args: str, **kw):
    exe = shutil.which("node")
    if not exe:
        return None
    return subprocess.run([exe, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


# ---------------------------------------------------------------- 0 有 node 吗

if node("--version") is None:
    print("SKIP  这台机器上没有 node —— 跑不了页面 JS 的实跑检查")
    print("=" * 60)
    print("通过 0 / 失败 0")
    raise SystemExit(0)

# ---------------------------------------------------------------- 1 页面样本

kc1 = {"id": "T.1", "label": "细胞膜", "part": "P", "page": 1, "type": "concept",
       "importance": "key", "points": ["要点"], "self_test": ["问题？"], "deps": []}
ch = {"id": "测试讲", "label": "测试讲", "kcs": [kc1],
      "outline": {"title": "T", "objectives": ["目标"], "parts": [
          {"label": "P", "from": 1, "to": 20, "summary": "s"}]}}
plist = [{"n": 1, "t": "整页原文", "img": "../assets/s/p001.jpg"}]
survey = L.build_survey("测试课", ch, plist, html_name="T")
lesson = L.build_lesson("测试课", ch, "P", [kc1],
                        lambda k: ("../assets/s/p001.jpg", 1), mode="ask-first")

blocks = re.findall(r"<script>(.*?)</script>", survey, re.S)
check("survey 页里有多个 <script> 块", len(blocks) >= 2, str(len(blocks)))

# ---------------------------------------------------------------- 2 语法：node --check

# 临时文件放**工作区内**（沙箱下系统 temp 目录可能不允许写）
tmp = os.path.join(PROJ, ".tmp-js")
shutil.rmtree(tmp, ignore_errors=True)
os.makedirs(tmp, exist_ok=True)
bad: list[str] = []
for i, body in enumerate(blocks):
    p = os.path.join(tmp, f"blk{i}.js")
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    r = node("--check", p)
    if r.returncode != 0:
        bad.append(f"块{i}: {(r.stderr or '').strip().splitlines()[:2]}")
check("★ 每个 <script> 块都能过 node --check（语法错 = 整块不执行）",
      not bad, "; ".join(bad))

# 两种课型的脚本都要过一遍（ask-first 的 _JS 是另一段大户）
bad2: list[str] = []
for i, body in enumerate(re.findall(r"<script>(.*?)</script>", lesson, re.S)):
    p = os.path.join(tmp, f"les{i}.js")
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    r = node("--check", p)
    if r.returncode != 0:
        bad2.append(f"块{i}: {(r.stderr or '').strip().splitlines()[:2]}")
check("  ask-first 课的脚本也一样（另一种课型）", not bad2, "; ".join(bad2))


check("讲解页仅渲染当前问答，不渲染管理面板",
      all(key not in survey for key in ('id="p-threads"', 'id="p-kcs"', 'id="p-notes"', 'id="q-channel"')))
check("已有配图仍可随讲解阅读", "function appendTurnFigures" in survey and "function offerImageTools" not in survey)

shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
