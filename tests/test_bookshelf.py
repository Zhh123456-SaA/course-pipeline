# -*- coding: utf-8 -*-
"""书架式前端的集成测试（真起服务，只读临时库）。

判据 ../../.ai-memory/frontend-bookshelf-req.md：
  * 书架三层：学科 → 课程（物理自动分大学物理 / 普通物理实验）→ 课件；
  * 对话按课件管理；课件页能回到原页；
  * 导入课件 / AI 生成课程是两个入口；未配置模型时不假装能生成；
  * 老链接不坏（/_c/<课>、/_t/<专题>、/_threads）。

跑法：python tests/test_bookshelf.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from unittest.mock import patch

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "vendor"))
sys.path.insert(0, os.path.join(PROJ, "src"))
import serve  # noqa: E402
import workbench  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


LIB = os.path.join(tempfile.gettempdir(), "bookshelf-test", str(os.getpid()))
shutil.rmtree(LIB, ignore_errors=True)


def _w(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _wj(path: str, obj) -> None:
    _w(path, json.dumps(obj, ensure_ascii=False))


DYN = "05第五讲-动力学1_2026"
LAB = "基础物理实验数据课2026秋季(1)"
_wj(f"{LIB}/物理/.ledger/source.json", {"version": 1, "sources": {
    DYN: {"page_count": 54, "file": DYN + ".pdf"},
    LAB: {"page_count": 81, "file": LAB + ".pdf"},
}})
_wj(f"{LIB}/物理/.ledger/pages/{DYN}.json", {"pages": [{"no": 10, "text": "张力"}]})
_wj(f"{LIB}/物理/.ledger/kcs.json", {"version": 1, "chapters": [
    {"id": DYN, "label": "动力学", "kcs": [{"id": "L1", "label": "张力"}]},
    {"id": LAB, "label": "实验数据", "kcs": [{"id": "E1", "label": "有效数字"}]},
]})
_wj(f"{LIB}/物理/.ledger/study.json", {"version": 1, "lessons": {
    f"物理:{DYN}:{DYN}:survey": {"ladder": [
        {"p": 10, "tid": "t1", "q": "张力为什么沿绳？",
         "a": "因为绳只能拉不能推。", "at": "2026-10-18 10:00"},
    ]},
}})
# 一份课页，保证「开始学」那层的入口也出现
_w(f"{LIB}/物理/lessons/过课件.html",
   '<body data-mode="survey" data-lesson="物理:%s:%s:survey">' % (DYN, DYN))
# 专题：只有骨架、没有 source.json
_wj(f"{LIB}/专题示例/.ledger/kcs.json", {"version": 1, "chapters": [
    {"id": "W1", "label": "第一单元", "kcs": [{"id": "W1.1", "label": "概念"}],
     "unit": {"read": [], "goal": "目标", "target": "", "targets": [],
              "points": [], "task": {"title": "题", "brief": "说明", "deliver": []},
              "review": [], "adr": ""}},
]})

httpd = serve.make_server(LIB, "", "127.0.0.1", 0)
BASE = "http://127.0.0.1:%d" % httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path: str) -> tuple[int, str]:
    with OPENER.open(BASE + path, timeout=20) as r:
        return r.status, r.read().decode("utf-8", "replace")


def post(path: str, obj: dict) -> tuple[int, str]:
    req = urllib.request.Request(
        BASE + path, data=json.dumps(obj, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with OPENER.open(req, timeout=20) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def q(s: str) -> str:
    return urllib.parse.quote(s)


try:
    # ---- 1 书架首页 ----
    code, home = get("/")
    check("首页显示可点击的书签与课程", code == 200 and 'class="desk-primary"' in home
          and 'class="study-card"' in home)
    check("物理的两门课程均可选", "大学物理" in home and "普通物理实验" in home)
    code, tools_page = get("/_more")
    check("导入与设计有独立入口", code == 200 and 'href="/_import"' in tools_page
          and 'href="/_generate"' in tools_page and "课程设计向导" in tools_page)
    check("课程进度口径可见", "学习痕迹 1/54 页" in home and "不等于掌握度" in home)

    # ---- 2 三层页面 ----
    code, subj = get("/_c/" + q("物理"))
    check("★ 学科页 200，列出两门课程", code == 200
          and "大学物理" in subj and "普通物理实验" in subj)
    code, course = get("/_c/%s/%s" % (q("物理"), q("大学物理")))
    check("★ 课程页列出课件与 AI 对话", code == 200 and DYN in course
          and "张力为什么沿绳？" in course)
    code, cw = get("/_c/%s/%s/%s" % (q("物理"), q("大学物理"), q(DYN)))
    check("★ 课件页收这份课件的对话，能回到原页", code == 200
          and "这份课件的 AI 对话" in cw and "张力为什么沿绳？" in cw
          and "/_study/%E7%89%A9%E7%90%86/" in cw)
    code, cwq = get("/_c/%s/%s/%s?q=%s" % (q("物理"), q("大学物理"), q(DYN),
                                           q("不存在")))
    check("★ 课件内筛选是服务端 GET（空结果说人话）",
          code == 200 and "没有匹配" in cwq)

    # ---- 3 对话记录按课件筛 ----
    code, th = get("/_threads?stem=" + q(DYN))
    check("★ 对话记录页能按课件筛", code == 200 and "张力为什么沿绳？" in th)
    code, th2 = get("/_threads?stem=" + q(LAB))
    check("  不匹配的课件筛不出来", code == 200 and "张力为什么沿绳？" not in th2)
    check("  对话记录页标明所属课件", DYN in th)

    # ---- 4 导入 vs 生成 ----
    code, gen = get("/_generate")
    check("★ 生成页 200，且是「课程设计向导」", code == 200
          and "<h1>课程设计向导</h1>" in gen and 'href="/_import"' in gen)
    check("向导可下载任务书，交给 Astra 后能导回课程包",
          'id="prompt-download"' in gen and "Codex Astra" in gen and 'id="pack-import"' in gen)
    check("★ 有静态表单回退（引擎不可用时也能生成提示词）",
          'id="summary-form"' in gen and 'data-key="subject"' in gen)
    with patch.object(serve.generate, "_openai_chat", side_effect=ValueError("测试引擎未配置")), \
         patch.object(serve.generate, "status", return_value={"ok": False}):
        code, res = post("/api/generate-course",
                         {"subject": "物理", "course": "测试生成课",
                          "goal": "测试目标", "units": 4})
    check("★ 未配置时 POST 生成返回 needs_config，不是 500",
          code == 200 and '"needs_config": true' in res.replace(" ", " ")
          and "测试生成课" not in os.listdir(LIB))
    check("★ 没有配置文件时不会创建课程目录",
          "测试生成课" not in os.listdir(LIB))

    # ---- 5 老链接与 404 ----
    code, legacy = get("/_c/" + q("物理"))
    check("  老链接 /_c/<课> 仍能打开", code == 200)
    code, topic = get("/_t/" + q("专题示例"))
    check("  专题页仍走统一导航", code == 200 and "专题学习" in topic)
    try:
        code, body = get("/_c/%s/%s" % (q("物理"), q("不存在的课程")))
        check("★ 不存在的课程给 404（不是 500）", code == 404, str(code))
    except urllib.error.HTTPError as exc:
        check("★ 不存在的课程给 404（不是 500）", exc.code == 404, str(exc.code))
finally:
    httpd.shutdown()
    shutil.rmtree(LIB, ignore_errors=True)

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
