# -*- coding: utf-8 -*-
"""外部素材文件夹 + 教材分层：课件**不复制进库**，程序直接读你自己那份文件夹。

判据 ../../.ai-memory/external-sources-req.md。这份测试盯四件事：

1. **那个文件夹只读** —— 跑完全部流程，它的指纹一个字节不变（那是用户的原件，
   在 `D:\\绩点大战\\细胞生物学导论` 那种地方，不是我们的地盘）；
2. 配置是**本机配置**、坏了不炸（跟 `.targets.json` 同一套脾气）；
3. 课件进账本要带「教材名」—— 页面靠它分四层（生物 → 教材 → 章 → 节）；
4. 同名冲突时 `source\\` 优先，而且**如实报告**（不静默丢一份）。

这份测试**不碰真实库**（沙箱 + COURSE_LIB），也不解析真的 PPT ——
摄取函数被换成假的，验的是"账本记什么、页面怎么分组"。

跑法：python tests/test_extsources.py
"""
from __future__ import annotations

import hashlib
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
# 程序自带 vendor/（pypdfium2 等）—— run.py 自己会加，测试要自己加一遍
sys.path.insert(0, os.path.join(PROJ, "vendor"))
sys.path.insert(0, os.path.join(PROJ, "src"))
sys.path.insert(0, PROJ)          # run.py 在项目根（不在 src/ 里）
sys.path.insert(0, HERE)

ROOT = os.path.join(tempfile.gettempdir(), "extsrc-test", str(os.getpid()))
LIB = os.path.join(ROOT, "lib")
EXT = os.path.join(ROOT, "用户自己那份")
EXTDIR = os.path.join(EXT, "细胞生物学导论")
COURSE = "生物"
shutil.rmtree(ROOT, ignore_errors=True)

# ★ 必须在 import run 之前指沙箱：run 的课程目录走 libroot，测试绝不动真实库
os.environ["COURSE_LIB"] = LIB

import extsources as X        # noqa: E402
import source_ingest          # noqa: E402
import workbench as W         # noqa: E402
import run as R               # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


def _w(path: str, text: str = "x") -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _wj(path: str, obj) -> None:
    _w(path, json.dumps(obj, ensure_ascii=False))


def _fp(d: str) -> str:
    """一个目录的指纹（相对路径 + 内容哈希），用来证明"我们没动过它"。"""
    out = []
    for base, dirs, files in os.walk(d):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(base, f)
            with open(p, "rb") as fh:
                out.append(os.path.relpath(p, d) + ":" + hashlib.sha256(fh.read()).hexdigest())
    return "|".join(out)


# ---------------------------------------------------------------- 假摄取
#: 真的摄取要开 PowerPoint COM、要几百 MB 的页图 —— 测试不该依赖那些。
#: 这里只验"账本记什么、页面怎么分组"，所以把 ingest_any 换掉。
CALLS: list[str] = []


def fake_ingest(path, images_dir=None, scale=1.6, render_images=True):
    CALLS.append(os.path.basename(path))
    stem = os.path.splitext(os.path.basename(path))[0]
    n = 4
    pages = [{"no": i + 1, "text": f"{stem} 第{i + 1}页", "lines_removed": 0}
             for i in range(n)]
    if render_images and images_dir:
        os.makedirs(images_dir, exist_ok=True)
        for i in range(n):
            # Office 出的是 .jpg（照抄真实行为：这里写 .png 就测不出那个老 bug 了）
            _w(os.path.join(images_dir, "p%03d.jpg" % (i + 1)))
    return {"pages": pages, "page_count": n, "boilerplate": [],
            "running_head": stem, "kind": "office", "tables": 0, "warn": ""}


source_ingest.ingest_any = fake_ingest

# ---------------------------------------------------------------- 造现场
# 库内：一份手放进 source\ 的课件（它同时也是"同名冲突"的当事人）
_w(f"{LIB}/{COURSE}/source/本地课.pptx", "本地那份的字节")
# 库内第二份：外头哪儿都没有它 → 它就该是"没归到教材"的那种
_w(f"{LIB}/{COURSE}/source/纯本土课.pptx", "只存在于库里的字节")

# 库外：用户自己那份文件夹 —— 三章 PPT + 一本大教材 + 不是课件的东西
_w(f"{EXTDIR}/第3章-细胞膜.pptx", "3")
_w(f"{EXTDIR}/第4章-内膜系统.pptx", "4")
_w(f"{EXTDIR}/第5章-核糖体.pptx", "5")
_w(f"{EXTDIR}/本地课.pptx", "外部的同名那份（应当让位给 source\\）")
_w(f"{EXTDIR}/细胞生物学_第5版_教材.pdf", "%PDF-1.4 假的")
_w(f"{EXTDIR}/README.md", "# 说明")
_w(f"{EXTDIR}/小测手册.html", "<html></html>")
_w(f"{EXTDIR}/~$第5章-核糖体.pptx", "Office 自己留的锁文件")

_wj(X.config_path(LIB), {"version": 1, "groups": {COURSE: [
    {"dir": EXTDIR, "exclude": ["*教材*"]}]}})

# ---------------------------------------------------------------- 1 配置

cfg = X.load_config(LIB)
check("★ 配置读得出来（<库>\\.sources.json，跟 .targets.json 同一性质）",
      COURSE in (cfg.get("groups") or {}), json.dumps(cfg, ensure_ascii=False)[:120])
check("  配置路径就在库根", X.config_path(LIB) == os.path.join(LIB, ".sources.json"),
      X.config_path(LIB))

folds = X.folders(LIB, COURSE)
check("★ 教材名默认取**文件夹名**（用户说的就是「细胞生物学导论那个文件夹」）",
      len(folds) == 1 and folds[0]["name"] == "细胞生物学导论",
      json.dumps(folds, ensure_ascii=False))
check("  文件夹在不在也如实报（不在就说不在，不编）", folds[0]["exists"] is True)
check("  没配外部文件夹的课程 → 空列表（不是编一个路径）",
      X.folders(LIB, "物理") == [])

items, warns = X.scan(LIB, COURSE)
check("★ 只认课件类型：三章 PPT 进来，README / 小测 html / Office 锁文件一律不认",
      [i["stem"] for i in items] == ["本地课", "第3章-细胞膜", "第4章-内膜系统", "第5章-核糖体"],
      str([i["stem"] for i in items]))
check("★ exclude 通配符真的排除掉了（那本 105 MB 教材不是「课件」）",
      "细胞生物学_第5版_教材" not in [i["stem"] for i in items])
check("★ 每份课件都带着教材名（页面分四层靠它）",
      all(i["group"] == "细胞生物学导论" for i in items), str(items[:1]))

# 坏的 / 缺的配置都不能炸
_w(X.config_path(LIB), "{ 这不是 json")
check("  配置坏了当没配（不炸）", X.folders(LIB, COURSE) == [] and X.load_config(LIB) == {})
os.remove(X.config_path(LIB))
check("  配置不存在也当没配", X.folders(LIB, COURSE) == [])
_wj(X.config_path(LIB), {"version": 1, "groups": {COURSE: [
    {"dir": os.path.join(ROOT, "根本没有这个文件夹"), "exclude": ["*教材*"]}]}})
_missing = X.folders(LIB, COURSE)
check("★ 配了但目录不在 → 仍然是一项，exists=False，扫出来是空的（不炸）",
      len(_missing) == 1 and _missing[0]["exists"] is False
      and X.scan(LIB, COURSE)[0] == [], json.dumps(_missing, ensure_ascii=False))
check("  而且给一句人话（告诉用户该改哪个文件）",
      any(".sources.json" in w for w in X.scan(LIB, COURSE)[1]),
      str(X.scan(LIB, COURSE)[1]))

# 恢复成正确配置
_wj(X.config_path(LIB), {"version": 1, "groups": {COURSE: [
    {"dir": EXTDIR, "exclude": ["*教材*"]}]}})

EXT_BEFORE = _fp(EXTDIR)

# ---------------------------------------------------------------- 2 摄取 + 账本

rep = "\n".join(R.cmd_ingest(COURSE))
src = json.load(open(f"{LIB}/{COURSE}/.ledger/source.json", encoding="utf-8"))["sources"]
check("★ 外部文件夹里的课件进了账本", "第3章-细胞膜" in src and "第4章-内膜系统" in src,
      str(sorted(src)))
check("★ 账本里记着教材名（页面渲染只读账本 → 拔了盘也照样显示四层）",
      src["第3章-细胞膜"].get("group") == "细胞生物学导论",
      json.dumps(src["第3章-细胞膜"], ensure_ascii=False))
check("★ 同名冲突：**内容**用 source\\ 那份，但教材名照记（否则这一章会掉在教材外面）",
      "本地课" in src and src["本地课"].get("group") == "细胞生物学导论",
      json.dumps(src.get("本地课"), ensure_ascii=False))
check("★ 冲突要**如实报告**，不能静默丢一份",
      "本地课" in rep and "source" in rep and "[dup" in rep, rep[:200])
check("  exclude 掉的文件根本没进账本", "细胞生物学_第5版_教材" not in src)
check("  报告里认得出哪几份来自外部文件夹",
      "[ingest]" in rep and "第3章-细胞膜" in rep, rep[:200])
check("★ 库外那个文件夹**一个字节没动**（那是用户的原件）", _fp(EXTDIR) == EXT_BEFORE,
      f"跑完指纹：{_fp(EXTDIR)[:60]}")

# ---------------------------------------------------------------- 3 幂等

first = open(f"{LIB}/{COURSE}/.ledger/source.json", "rb").read()
rep2 = "\n".join(R.cmd_ingest(COURSE))
second = open(f"{LIB}/{COURSE}/.ledger/source.json", "rb").read()
check("★ 幂等：再跑一遍，账本字节完全一致", first == second,
      f"{len(first)} → {len(second)} 字节")
check("★ 源没变就跳过重算（含 Office 课件 —— 老代码只数 .png，"
      "于是 PPTX 课每次都要重新转换一遍）",
      rep2.count("[skip]") == 5, rep2[:300])
check("  跳过时也不动外部文件夹", _fp(EXTDIR) == EXT_BEFORE)

# ---------------------------------------------------------------- 4 页面四层

# 课页：文件名与 data-lesson 都按 lesson_html 的真实规则造
_w(f"{LIB}/{COURSE}/lessons/第3章-细胞膜 - 物质的跨膜运输（1-2）.html",
   '<body data-mode="survey" data-lesson="生物:第3章-细胞膜:第3章-细胞膜:survey">')
_w(f"{LIB}/{COURSE}/lessons/第3章-细胞膜 - 细胞膜的组成（1-2）.html",
   '<body data-mode="ask-first" data-lesson="生物:第3章-细胞膜:细胞膜的组成:ask-first">')
# 认不出属于哪份课件的课页（账本里没有这份课件）→ 第三态，不许猜
_w(f"{LIB}/{COURSE}/lessons/没主的课（1-1）.html",
   '<body data-mode="ask-first" data-lesson="生物:没有这份课件:x:ask-first">')

st = W.course_stats(LIB, COURSE)
books = st.get("books") or []
check("★ 课页分到了它那份课件名下（靠 data-lesson → stem，不是猜文件名）",
      len(books) == 1 and books[0]["name"] == "细胞生物学导论"
      and [s["stem"] for s in books[0]["sources"]]
      == ["本地课", "第3章-细胞膜", "第4章-内膜系统", "第5章-核糖体"],
      json.dumps([[s["stem"] for s in b["sources"]] for b in books], ensure_ascii=False))
_by = {s["stem"]: s for s in books[0]["sources"]}
check("★ 第3章名下有 2 节课页", len(_by["第3章-细胞膜"]["lessons"]) == 2,
      json.dumps([x["title"] for x in _by["第3章-细胞膜"]["lessons"]], ensure_ascii=False))
check("★ 还没生成课页的课件照样出现（不然「所有课程」就少了几章）",
      _by["第4章-内膜系统"]["lessons"] == [])
check("★ 外头哪儿都没有的那份课件不硬塞进教材（没有教材名就是没有）",
      [s["stem"] for s in (st.get("ungrouped_sources") or [])] == ["纯本土课"],
      json.dumps([s["stem"] for s in (st.get("ungrouped_sources") or [])], ensure_ascii=False))
check("★ 认不出归属的课页进「未归类」，**不猜**",
      [x["title"] for x in st.get("loose_lessons") or []]
      == ["没主的课（1-1）"],
      json.dumps([x["title"] for x in (st.get("loose_lessons") or [])], ensure_ascii=False))

cp = W.render_course(st)
check("★ 四层都在页面上：教材 → 章 → 节",
      "细胞生物学导论" in cp and "第3章-细胞膜" in cp
      and "物质的跨膜运输（1-2）" in cp)
check("  顺序是 教材 → 章 → 节",
      cp.index("细胞生物学导论") < cp.index("第3章-细胞膜")
      and cp.index("第3章-细胞膜") < cp.index("物质的跨膜运输（1-2）"),
      "教材=%d 章=%d 节=%d" % (cp.index("细胞生物学导论"), cp.index("第3章-细胞膜"),
                               cp.index("物质的跨膜运输（1-2）")))
check("★ 没课页的那一章也列出来，并写清下一步（不是空着让人以为坏了）",
      "第4章-内膜系统" in cp and "还没" in cp.split("第4章-内膜系统")[1][:200])
check("★ 未归类的课页收在一个折叠里，不混进教材",
      "未归类" in cp and cp.index("细胞生物学导论") < cp.index("未归类"))
check("  课页是老行为描述优先（过课件在前）",
      cp.index("翻页看原件") < cp.index("先自己回忆"))
check("  首页/课程页该有的东西一个没丢",
      "开始学" in cp and "这门课的家底" in cp and '<a href="/">工作台</a>' in cp)
check("  教材名里的尖括号被转义（不把用户的东西当 HTML 执行）",
      "&lt;x&gt;" in W.render_course(dict(st, books=[
          {"name": "<x>", "sources": []}])))

# 老账本（课件没有 group）→ 照旧平铺，不炸
_wj(f"{LIB}/老课/.ledger/source.json",
    {"version": 1, "sources": {"ch": {"page_count": 9, "file": "c.pdf"}}})
_w(f"{LIB}/老课/lessons/过课件.html", '<body data-mode="survey" data-lesson="老课:ch:ch:survey">')
_old = W.course_stats(LIB, "老课")
check("★ 老账本（课件没有教材名）照旧平铺，页面不炸",
      not _old.get("books") and "过课件" in W.render_course(_old),
      json.dumps(_old.get("books"), ensure_ascii=False))

# ---------------------------------------------------------------- 5 体检

lines = R.cmd_check(COURSE)
check("★ 体检报告里有「外部素材文件夹」这一节（文件夹挪了要能一眼看出）",
      any("素材文件夹" in x for x in lines), "\n".join(lines[:6]))
check("  体检里也标出教材名", any("细胞生物学导论" in x for x in lines))

# ---------------------------------------------------------------- 清理与汇总

shutil.rmtree(ROOT, ignore_errors=True)
check("  沙箱与「用户自己那份」都清干净了（测试不留下污染）", not os.path.isdir(ROOT))

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
