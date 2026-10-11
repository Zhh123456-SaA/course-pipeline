# -*- coding: utf-8 -*-
"""错题本的**页面**（commit 2：总表页 + 课页区块 + 首页计数）的测试。

判据：`../../.ai-memory/mistakes-req.md` Q7。要守的东西：

1. **他手写的东西永不当 HTML**：题面里写 `<script>alert(1)</script>` 只能是文字
   （本项目为此返工过）；
2. **账本是唯一真相源**：筛选由服务端算（`?f=due`），页面不自己判"哪条到期"；
3. 没有错题的课**不显示**「❌ 我的错题」区块 / 首页那一行（不给每张卡加噪音）；
4. 页面那段 JS 要**真过一遍语法**（`node --check`）—— 语法错 = 整块不执行，
   而字符串断言照样全绿（见 test_page_js 顶上的事故记录）。

测试全程在临时目录里跑，**不碰 D:\\学习库**，不联网。
跑法：python tests/test_mistakes_page.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "src"))
import lesson_html as L  # noqa: E402
import mistakes as M  # noqa: E402
import mistakes_html as H  # noqa: E402
import serve as V  # noqa: E402
import workbench as W  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


ROOT = os.path.join(tempfile.gettempdir(), "course-pipeline-mkpage", str(os.getpid()))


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

LIB = os.path.join(ROOT, "学习库")
COURSE = "生物"
CDIR = os.path.join(LIB, COURSE)
os.makedirs(os.path.join(CDIR, ".ledger"), exist_ok=True)

# 造三条错题：一条"没做对且缺东西"、一条"到期"、一条"已复做做对（还带模拟标记）"
M.auto_from_grade(CDIR, f"{COURSE}:讲义A:第1节:ask-first", "C1.1#0", "no",
                  at="2026-10-01 09:00")
M.auto_from_grade(CDIR, f"{COURSE}:讲义A:第1节:ask-first", "C1.1#1", "mid",
                  at="2026-10-02 09:00")
_r = M.add_manual(CDIR, {"stem": "真题 2024 第 3 题", "origin": "真题 2024 第 3 题",
                         "step_wrong": "第 2 步符号写错", "cause": "记错了前提",
                         "cause_kind": "概念", "fix": "先写前提再求导",
                         "sim": True})
M.update_one(CDIR, _r["id"], {"review_result": "solo_ok"}, at="2026-10-03 09:00")
M.update_one(CDIR, _r["id"], {"review_at": "2020-01-01"})          # 已做对 → 不算到期
M.update_one(CDIR, M.id_self(f"{COURSE}:讲义A:第1节:ask-first", "C1.1#0"),
             {"review_at": "2020-01-01"})                          # 会被标成到期
_rows = M.list_of(CDIR)
check("准备：临时库里 3 条错题", len(_rows) == 3, str(len(_rows)))

# ---------------------------------------------------------------- 1 总表页

PAGE = H.render_page(LIB, COURSE)
check("★ 总表页出来了（不是空白）", "我的错题" in PAGE and len(PAGE) > 2000, str(len(PAGE)))
check("  题面在页面上", "真题 2024 第 3 题" in PAGE)
check("  状态徽章（待确认 / 已复做做对）",
      ">待确认<" in PAGE and ">已复做做对<" in PAGE)
check("  模拟标记也显示（Q2 的 sim 字段看得见）", ">模拟<" in PAGE)
check("★ 检查清单按 ✓/✗/？ 出（判不了的照实标 ？）",
      "✗" in PAGE and "？" in PAGE and "题面" in PAGE)
check("  计数行报出待确认/待补/到期/已做对",
      all(k in PAGE for k in ("待确认", "待补", "到期", "已复做做对")), PAGE[:80])
check("★ 筛选是**服务端**的链接（关掉 JS 也能用）",
      'href="/_m/' in PAGE and "?f=due" in PAGE)
check("  手工新建的入口在（Q4）", "手工新建" in PAGE and "题面（必填）" in PAGE)
check("★ 每条可展开编辑（details + 表单）",
      PAGE.count("<details") >= 4 and 'name="step_wrong"' in PAGE)
check("  三个复做结果各一个表单（点哪个发哪个，不靠 e.submitter）",
      PAGE.count('name="review_result"') == 3 * len(_rows),
      str(PAGE.count('name="review_result"')))
check("  删掉这一条 + 说明会先备份", "删掉这一条" in PAGE and "先备份" in PAGE)
check("★ 页面那段 JS 一次 innerHTML 都没有（他的手写内容不当 HTML）",
      "innerHTML" not in PAGE)
check("  课程名交给 JS 时是 JSON 编码的（不会被拼进字符串字面量）",
      'window.__MCOURSE__ = "生物"' in PAGE, PAGE[-400:].replace("\n", " ")[:200])

# 筛选（服务端过滤）
# 注意：手工新建表单的**标签**里也写着「真题 2024 第 3 题」（那是 placeholder 例子），
# 所以判"还剩几条"一律数 `<span class="stem">`，别拿那句话当判据。
only_due = H.render_page(LIB, COURSE, "due")
check("★ ?f=due 只留到期的那条",
      only_due.count('<span class="stem">') == 1 and "（题干待补）" in only_due,
      str(only_due.count('<span class="stem">')))
only_done = H.render_page(LIB, COURSE, "done")
check("★ ?f=done 只留已复做做对的",
      only_done.count('<span class="stem">') == 1
      and '<span class="stem">真题 2024 第 3 题</span>' in only_done,
      str(only_done.count('<span class="stem">')))
only_wait = H.render_page(LIB, COURSE, "wait")
check("  ?f=wait 只留待确认的（Q3：mid 默认进、要他来确认）",
      only_wait.count('<span class="stem">') == 1
      and "（题干待补）" in only_wait
      and "真题 2024 第 3 题</span>" not in only_wait,
      str(only_wait.count('<span class="stem">')))
check("  乱传的筛选值当「全部」（不炸、也不给空页）",
      H.render_page(LIB, COURSE, "什么鬼") == PAGE)

# ★ 跨课程那一本（/_m，course 为空）—— 评估 §05 P0：跨课程错题要聚合服务端计数
ALL = H.render_page(LIB, "")
check("★ 全库那一本出得来，标题是「错题与复习」",
      "错题与复习" in ALL and len(ALL) > 2000)
check("  全库计数 = 这门课的计数（库里只有一门课）",
      f'共 <b>{len(_rows)}</b> 条' in ALL)
check("★ 每条能跳回它自己那门课的错题本（跨课程时不至于迷路）",
      '归属 <a href="/_m/%E7%94%9F%E7%89%A9">生物</a>' in ALL
      or "归属 <a href=" in ALL)
check("★ 页面带统一导航（四栏都是真链接，关掉 JS 也能走）",
      all(f'<a class="nav" href="{h}"' in ALL
          for _k, _t, h, _i in [("", "", "/", ""), ("", "", "/_c", ""),
                                ("", "", "/_t", ""), ("", "", "/_m", "")]))
check("  全库那一本的筛选链接指向 /_m（不是 /_m/空）",
      'href="/_m?f=due"' in ALL, ALL[ALL.find("chips"):ALL.find("chips") + 200])

# 空账本
EMPTY = H.render_page(LIB, "没有这门课")
check("  没有错题时给人话 + 两种进法",
      "还没有错题" in EMPTY and "❌ 不会" in EMPTY, EMPTY[:80])

# ★ 手写内容转义（真实事故类别：把他的话当 HTML 执行）
XSS = "真题 <script>alert(1)</script> & \"引号\""
_r2 = M.add_manual(CDIR, {"stem": XSS, "step_wrong": "第 1 步 <b>粗</b>"})
PAGE2 = H.render_page(LIB, COURSE)
check("★ 题面里的 <script> 被转义（不是当代码执行）",
      "<script>alert(1)</script>" not in PAGE2 and "&lt;script&gt;alert(1)" in PAGE2,
      "")
check("  输入框里的值也转义了（textarea 里的 & 与引号都不会破结构）",
      "&amp; &quot;引号&quot;" in PAGE2, "")
check("  错步里的 <b> 也转义", "&lt;b&gt;粗&lt;/b&gt;" in PAGE2)
M.delete_one(CDIR, _r2["id"])

# ---------------------------------------------------------------- 2 页面 JS 真跑语法

tmp = os.path.join(PROJ, ".tmp-mkpage")
shutil.rmtree(tmp, ignore_errors=True)
os.makedirs(tmp, exist_ok=True)
exe = shutil.which("node")
if not exe:
    print("SKIP  这台机器上没有 node —— 页面 JS 的语法检查跳过")
else:
    import re
    blocks = re.findall(r"<script>(.*?)</script>", PAGE, re.S)
    check("  总表页有脚本块（MOCOURSE + 交互）", len(blocks) >= 2, str(len(blocks)))
    bad = []
    for i, body in enumerate(blocks):
        p = os.path.join(tmp, f"mk{i}.js")
        with open(p, "w", encoding="utf-8") as f:
            f.write(body)
        r = subprocess.run([exe, "--check", p], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if r.returncode != 0:
            bad.append(f"块{i}: {(r.stderr or '').strip().splitlines()[:2]}")
    check("★ 每个 <script> 块都过 node --check（语法错 = 整块不执行）", not bad,
          "; ".join(bad))
shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- 3 工作台首页那行

def _with_mistakes(records: bool) -> str:
    """造一个只有账本的课程目录 → 渲染首页卡片 → 返回 HTML。"""
    lib = os.path.join(ROOT, "首页库" + ("有" if records else "无"))
    d = os.path.join(lib, "某课", ".ledger")
    shutil.rmtree(lib, ignore_errors=True)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "study.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "lessons": {}}, f)
    if records:
        M.add_manual(os.path.join(lib, "某课"),
                     {"stem": "书上的题", "step_wrong": "第 1 步单位没换",
                      "cause": "审题跳了条件", "cause_kind": "审题",
                      "fix": "先统一单位", "review_at": "2020-01-01"})
        M.auto_from_grade(os.path.join(lib, "某课"), "某课:讲A:第1节:ask-first",
                          "C9.9#0", "no", at="2026-10-01 09:00")
    return W.render_home(W.home_data(lib))


HOME_Y = _with_mistakes(True)
check("★ 首页课程卡片上加了「❌ 错题 N 条（M 待补 / K 到期）」（Q7）",
      "❌ 错题 2 条" in HOME_Y and "待补" in HOME_Y and "到期" in HOME_Y,
      HOME_Y[HOME_Y.find("❌"):HOME_Y.find("❌") + 80].replace("\n", " "))
HOME_N = _with_mistakes(False)
check("★ 没有错题的课不加那一行（不给每张卡加噪音）", "❌ 错题" not in HOME_N)
_stats = W.course_stats(os.path.join(ROOT, "首页库有"), "某课")
check("  计数从账本现算（course_stats 里带 mistakes）",
      _stats["mistakes"]["n"] == 2 and _stats["mistakes"]["due"] == 1
      and _stats["mistakes"]["pending"] == 1,
      json.dumps(_stats["mistakes"], ensure_ascii=False))
_course = W.render_course(_stats)
check("  课页上有进错题本的入口", "/_m/" in _course and "错题" in _course)
check("  坏账本不让首页打不开（当没有）",
      W.course_stats(os.path.join(ROOT, "首页库无"), "某课")["mistakes"]["n"] == 0)
_bad = os.path.join(ROOT, "坏账本课", ".ledger")
os.makedirs(_bad, exist_ok=True)
open(os.path.join(_bad, "mistakes.json"), "w", encoding="utf-8").write("{ 这不是 json")
check("★ mistakes.json 烂掉时首页照样打开（读页面用软读，写账本才大声报错）",
      W.course_stats(os.path.join(ROOT, "坏账本课"), "坏账本课")["mistakes"]["n"] == 0)

# ---------------------------------------------------------------- 4 课页 / 单元页区块

KC = {"id": "T.1", "label": "细胞膜", "part": "P", "page": 1, "type": "concept",
      "points": ["要点"], "self_test": ["问题？"], "deps": []}
CH = {"id": "测试讲", "label": "测试讲", "kcs": [KC],
      "outline": {"title": "T", "objectives": ["目标"],
                  "parts": [{"label": "P", "from": 1, "to": 20, "summary": "s"}]}}


def _row(stem: str, due: bool, state: str = "待验证") -> dict:
    r = M.normalize({"id": "m:x", "src_kind": "manual", "lesson": "测试课:测试讲:P:ask-first",
                     "stem": stem, "confirmed": True, "at": "2026-10-01 09:00",
                     "review_at": "2020-01-01" if due else "2099-01-01"})
    r["state"] = state
    return r


LESSON = "测试课:测试讲:P:ask-first"
_page = L.build_lesson("测试课", CH, "P", [KC], lambda k: ("../assets/s/p001.jpg", 1),
                       mode="ask-first",
                       mistakes_by_lesson={LESSON: [M.decorate(_row("第 3 题不会做", True)),
                                                    M.decorate(_row("第 4 题也不确定", False))]})
check("★ 课页挂了「❌ 我的错题」区块（Q7）",
      "❌ <b>我的错题</b>" in _page and "/_m/" in _page)
check("  区块报出条数与到期数",
      "2 条" in _page and "1 条到期" in _page,
      _page[_page.find("我的错题") - 40:_page.find("我的错题") + 120].replace("\n", " "))
check("  链接指向**这门课**的错题本",
      H.page_url("测试课") in _page, H.page_url("测试课"))
check("  区块用的是课页已有的样式（没新增 CSS）", 'class="goal"' in _page
      and ".mkblock" not in _page)
_page2 = L.build_lesson("测试课", CH, "P", [KC], lambda k: ("../assets/s/p001.jpg", 1),
                        mode="ask-first")
check("★ 本节没有错题 → 不挂区块（不显示「0 条」）",
      "我的错题" not in _page2)
_page3 = L.build_lesson("测试课", CH, "P", [KC], lambda k: ("../assets/s/p001.jpg", 1),
                        mode="ask-first",
                        mistakes_by_lesson={"别的节": [M.decorate(_row("x", False))]})
check("  别节的错题不会串到这一节（lesson id 对不上就不挂）",
      "我的错题" not in _page3)
check("  unit 区块（专题单元页）共用同一份渲染（不各拼一份）",
      "section_html" in open(os.path.join(PROJ, "src", "topic.py"),
                             encoding="utf-8").read())

# ---------------------------------------------------------------- 5 路由（真起服务）

httpd = V.make_server(LIB, "", "127.0.0.1", 0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{port}"


def get(path: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(BASE + path, timeout=8) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:  # noqa: F821
        return e.code, e.read().decode("utf-8", "replace")


try:
    code, body = get(f"/_m/{urllib.parse.quote(COURSE)}")
    check("★ GET /_m/<课程> 出总表页（200）",
          code == 200 and "我的错题" in body, str(code))
    code, body = get(f"/_m/{urllib.parse.quote(COURSE)}?f=due")
    check("  ?f=due 走服务端过滤（页面上只剩到期的）",
          code == 200 and body.count('<span class="stem">') == 1
          and "（题干待补）" in body, f"{code} {body.count('<span class=\"stem\">')}")
    code, body = get("/_m/%E6%B2%A1%E6%9C%89%E8%BF%99%E9%97%A8%E8%AF%BE")
    check("  不存在的课程也给得出页面（空态，不 500）",
          code == 200 and "还没有错题" in body, str(code))
    code, body = get("/")
    check("  首页上也有错题那一行（真起服务时）",
          code == 200 and "❌ 错题" in body, str(code))
finally:
    httpd.shutdown()
    httpd.server_close()

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
