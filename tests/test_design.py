# -*- coding: utf-8 -*-
"""课程设计向导的测试：模板/答案表/访谈/摘要/md 保存/页面回退。

判据：../../.ai-memory/frontend-bookshelf-req.md 后续设计（2026-10-19 第三轮）。
全部离线：引擎用注入的假 chat，不联网、不调用真实模型。
跑法：python tests/test_design.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "vendor"))
sys.path.insert(0, os.path.join(PROJ, "src"))
import design  # noqa: E402
import design_ui  # noqa: E402
import serve  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


BASE = {
    "subject": "物理", "course": "量子力学入门", "goal": "理解波函数与测量",
    "audience": "非物理专业大一", "prerequisites": "微积分基础",
    "level": "intro", "units": 8, "language": "中文", "minutes_per_unit": 40,
    "interactive": "每单元一个代码/图示互动", "media": "SVG 优先",
    "sources_pref": "", "extra": "不要讲太深",
}


def fake_chat(system, user, **kw):
    fake_chat.calls.append((system, user, kw))
    return "下一问：你的数学基础到哪一步？", {"model": "fake-model"}


fake_chat.calls = []

# ---------------------------------------------------------------- 1 模板 / 答案表
md1 = design.render_markdown(r"D:\学习库", BASE)
md2 = design.render_markdown(r"D:\学习库", dict(BASE))
check("★ 模板能完整渲染，没有未替换占位符", "{{" not in md1 and len(md1) > 5000)
check("  同一输入渲染两遍字节一致（幂等）", md1 == md2)
check("  提示词含课程包 schema / 失败硬停 / 输出路径",
      '"format": "coursepack"' in md1 and "不要写课程包文件" in md1
      and "课程包" in md1 and ".coursepack.json" in md1)
check("  来源协议包含 YouTube / GitHub / 官方文档",
      "youtube" in md1 and "github" in md1 and "official_docs" in md1)
check("  包含编程/生物的特殊要求与安全沙箱",
      "debug_task" in md1 and "SVG" in md1 and "沙箱" in md1)
check("  用户参数被填进 md", "量子力学入门" in md1 and "非物理专业大一" in md1
      and "不要讲太深" in md1)

_missing = dict(BASE)
_missing["goal"] = ""
try:
    design.render_markdown(r"D:\学习库", _missing)
    check("★ 缺必填项时拒绝渲染", False)
except ValueError as exc:
    check("★ 缺必填项时拒绝渲染", "学习目标" in str(exc), str(exc))
try:
    design.render_markdown(r"D:\学习库", dict(BASE, course="a/b"))
    check("★ 课程名不能当路径（拒绝 ../ 类名字）", False)
except ValueError:
    check("★ 课程名不能当路径（拒绝 ../ 类名字）", True)
_n = design.normalize_answers({"units": 99, "minutes_per_unit": 1,
                               "level": "???", "subject": "x"})
check("  坏值回默认/夹到合法范围", _n["units"] == 12
      and _n["minutes_per_unit"] == 10 and _n["level"] == "intro")

# ---------------------------------------------------------------- 2 访谈 / 摘要（假引擎）
_r = design.interview_reply([{"role": "user", "content": "我想学量子力学"}], chat_fn=fake_chat)
check("★ 访谈把对话发给引擎并返回下一问", _r["ok"] and "下一问" in _r["reply"]
      and _r["model"] == "fake-model")
check("  访谈的 system prompt 含必答清单/一次 1~2 问",
      "subject" in fake_chat.calls[-1][0] and "1~2" in fake_chat.calls[-1][0])
check("  访谈超长对话会被截断（不无限增长）",
      len(design.transcript([{"role": "user", "content": "x" * 5000}])) <= 4100)

_answers_json = json.dumps(dict(BASE), ensure_ascii=False)


def summary_chat(system, user, **kw):
    return "```json\n" + _answers_json + "\n```", {"model": "fake-model"}


_s = design.summarize([{"role": "user", "content": "按这个来"}], chat_fn=summary_chat)
check("★ 摘要能把对话整理成答案表（吃 Markdown 围栏）",
      _s["ok"] and _s["answers"]["course"] == "量子力学入门"
      and _s["missing"] == [])
check("  摘要缺必填项会如实报 missing",
      design.summarize([{"role": "user", "content": "x"}],
                       chat_fn=lambda s, u, **k: ('{"subject":"物理"}', {})
                       )["missing"] != [])
try:
    design.summarize([{"role": "user", "content": "x"}],
                     chat_fn=lambda s, u, **k: ("这不是 JSON", {}))
    check("★ 摘要返回坏 JSON 时明确报错", False)
except ValueError as exc:
    check("★ 摘要返回坏 JSON 时明确报错", "JSON" in str(exc), str(exc))

# ---------------------------------------------------------------- 3 保存 md / 下载
LIB = os.path.join(tempfile.gettempdir(), "design-test", str(os.getpid()))
shutil.rmtree(LIB, ignore_errors=True)
_saved = design.save_prompt(LIB, BASE)
check("★ md 保存到 <库>\\课程包\\<课程名>.prompt.md",
      _saved["ok"] and _saved["path"].endswith(
          os.path.join("课程包", "量子力学入门.prompt.md"))
      and os.path.isfile(_saved["path"]))
check("  保存内容就是渲染内容（UTF-8）",
      open(_saved["path"], encoding="utf-8").read() == _saved["content"])
check("  下载 URL 指向 /_design/download",
      _saved["download_url"].startswith("/_design/download?"))
_name, _text = design.read_prompt(LIB, os.path.basename(_saved["path"]))
check("  下载读取同一条 md", _text == _saved["content"])
for bad in ("../x.md", "..\\x.md", "x.txt", "sub/x.md", ""):
    try:
        design.read_prompt(LIB, bad)
        check(f"  下载拒绝非法文件名 {bad!r}", False)
    except ValueError:
        check(f"  下载拒绝非法文件名 {bad!r}", True)

_collision = design.save_prompt(LIB, BASE)
check("★ 同名默认不覆盖", (not _collision["ok"]) and _collision.get("exists") is True)
_renamed = design.save_prompt(LIB, BASE, rename=True)
check("  同名可以另存为带时间戳的文件",
      _renamed["ok"] and _renamed["path"] != _saved["path"]
      and os.path.isfile(_renamed["path"]))
_over = design.save_prompt(LIB, dict(BASE, extra="覆盖后的内容"), overwrite=True)
check("  允许显式覆盖（并先备份）",
      _over["ok"] and "覆盖后的内容" in open(_over["path"], encoding="utf-8").read()
      and os.path.isdir(os.path.join(LIB, "课程包", "backups")))
check("  保存也是幂等的（同答案同字节）",
      design.save_prompt(LIB, dict(BASE, extra="覆盖后的内容"), overwrite=True)["content"]
      == design.render_markdown(LIB, dict(BASE, extra="覆盖后的内容")))

# ---------------------------------------------------------------- 4 页面 / 静态回退
_page_off = design_ui.render_page(LIB, False, "没有 key")
check("★ 引擎不可用时给静态表单，不让功能不可用",
      "AI 向导暂不可用" in _page_off and 'id="summary-form"' in _page_off
      and 'class="summary-grid"' in _page_off)
check("  静态表单里有全部答案字段",
      all(f'data-key="{k}"' in _page_off for k, _l, _h in design.ANSWER_FIELDS))
_page_on = design_ui.render_page(LIB, True, "ok（model=fake）")
check("★ 引擎可用时显示对话向导 + 隐藏摘要表单",
      'class="card chat-panel"' in _page_on
      and 'class="card chat-panel" hidden' not in _page_on
      and 'id="summary-form" class="summary-grid" hidden' in _page_on)
check("  页面 JS 不写 innerHTML（模型输出只走 textContent）",
      "innerHTML" not in _page_on)
check("  页面带 .prompt.md 下载与复制按钮",
      'id="prompt-download"' in _page_on and 'id="prompt-copy"' in _page_on)
check("  页面不引用外部资源（离线可用）",
      "http://" not in _page_on.replace("http://www.w3.org", "")
      and "https://" not in _page_on)

# ---------------------------------------------------------------- 5 真服务路由（只走提示词）
httpd = serve.make_server(LIB, "", "127.0.0.1", 0)
BASE_URL = "http://127.0.0.1:%d" % httpd.server_address[1]
import threading  # noqa: E402
threading.Thread(target=httpd.serve_forever, daemon=True).start()
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path):
    try:
        with OPENER.open(BASE_URL + path, timeout=10) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def post(path, obj):
    req = urllib.request.Request(BASE_URL + path,
                                 data=json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with OPENER.open(req, timeout=10) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


try:
    code, body = get("/_generate")
    check("★ GET /_generate 出课程设计向导", code == 200 and "课程设计向导" in body)
    code, body = post("/api/design-prompt",
                      {"answers": dict(BASE, extra="路由测试"), "rename": True})
    j = json.loads(body)
    check("★ POST /api/design-prompt 生成 md", code == 200 and j["ok"])
    name = urllib.parse.quote(j["filename"])
    code, text = get("/_design/download?name=" + name)
    check("★ 下载路由返回 md 正文", code == 200 and "课程设计任务书" in text)
    code, text = get("/_design/download?name=..%2Fsecret.md")
    check("  下载路由挡住目录穿越", code == 404)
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
