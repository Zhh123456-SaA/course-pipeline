"""The local AIDD course collection and its reproducible teaching packages."""
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode
import json

import coursepack
import ui
from ledger import load_json

MATERIALS = Path(__file__).resolve().parents[1] / "materials" / "aidd"
HUB = "/_aidd"


@lru_cache(maxsize=1)
def titles():
    return tuple(json.loads(path.read_text(encoding="utf-8"))["course"]["title"]
                 for path in sorted(MATERIALS.glob("*.coursepack.json")))


def installed(lib, title):
    return (coursepack.course_dir(lib, title) / ".ledger" / "coursepack.json").is_file()


def install(lib):
    for path in sorted(MATERIALS.glob("*.coursepack.json")):
        raw = path.read_bytes()
        title = json.loads(raw)["course"]["title"]
        if not installed(lib, title):
            coursepack.accept(lib, raw, confirm=True)
    return {"ok": True}


def lesson(title, uid):
    return f"{title}:{uid}:aidd:pack"


def return_link(title, uid, page=0, thread=""):
    link = coursepack.url(title, "" if uid == "diagnostic" else uid)
    if thread:
        return link + "?" + urlencode({"segment":page, "thread":thread}) + "#aidd-study"
    return link + (f"#segment-{int(page)}" if page else "")


def unit_context(lib, title, uid, page=1):
    if title not in titles():
        raise ValueError("请选择 AIDD 课程")
    unit = coursepack.unit_of(coursepack.load(lib, title), uid)
    if type(page) is not int or not 1 <= page <= len(unit["blocks"]):
        raise ValueError("请选择本单元的一段材料")
    return unit, unit["blocks"][page - 1]


def block_text(block):
    keys = ("title", "markdown", "alt", "caption", "explain", "code", "headers", "rows",
            "items", "steps", "expected", "expected_output", "debug_task")
    return "\n".join(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                     for key in keys if (value := block.get(key)))


def link(url, label):
    return f'<a href="{ui.esc(url)}">{ui.esc(label)}</a>'


def hub(lib, token):
    courses = titles()
    ready = [installed(lib, title) for title in courses]
    out = ['<main class="aidd-hub"><div class="crumbline">' + link("/", "学习台") +
           '</div><h1>AIDD 学习与实验</h1><h2>成长规划</h2>']
    if not all(ready):
        out.append('<button class="btn" id="install-aidd">安装缺少的课程</button>'
                   '<span role="status" id="install-status"></span>')
    goals = ("画出小分子到达细胞靶点的路径", "比较结构相近分子的性质",
             "读懂对照、重复和实验误差", "在本机审计一张分子表",
             "用已审计的输入比较基准模型", "用原论文完成一页组会报告", "选修结构筛选与生成")
    out.append('<ol class="aidd-path">')
    for title, available, goal in zip(courses, ready, goals):
        if not available:
            out.append(f'<li><b>{ui.esc(title)}</b> · 待安装</li>')
            continue
        pack = coursepack.load(lib, title)
        root = coursepack.course_dir(lib, title)
        answers = load_json(str(root / ".ledger" / "coursepack_answers.json"), {})
        out.append('<li><h3>' + link(coursepack.url(title), title) + '</h3><p>' +
                   ui.esc(goal) + f' · 已留作答记录 {len(answers)} 题</p><div class="aidd-units">')
        for uid in pack["path"]["sequence"]:
            unit = coursepack.unit_of(pack, uid)
            out.append(link(coursepack.url(title, uid), unit["title"]))
        out.append('</div></li>')
    out.append('</ol>')
    if ready[3] and ready[4]:
        out.insert(2, '<nav class="aidd-jump">' + link(coursepack.url(courses[3], "U2") + "#aidd-lab", "开始 ESOL 全表审计")
                   + '　' + link(coursepack.url(courses[4], "U3") + "#aidd-lab", "用审计数据建模") + '</nav>')
    out.append('</main>')
    if not all(ready):
        out.append('<script>document.querySelector("#install-aidd").onclick=async function(){'
                   'this.disabled=true;try{const r=await fetch("/api/aidd/install",{method:"POST",'
                   'headers:{"Content-Type":"application/json","X-AIDD-Session":' + json.dumps(token) +
                   '},body:"{}"});const j=await r.json();if(!j.ok)throw Error(j.msg);location.reload()}'
                   'catch(e){document.querySelector("#install-status").textContent=e.message;this.disabled=false}}</script>')
    css = ".aidd-hub{max-width:900px;margin:auto}.aidd-path{padding-left:1.8rem}.aidd-path li{padding:0 0 1rem .5rem;border-bottom:1px solid var(--line)}.aidd-path h3{margin-bottom:.25rem}.aidd-path p{margin:.3rem 0;color:var(--dim)}.aidd-units,.aidd-jump{display:flex;gap:.5rem 1.2rem;flex-wrap:wrap}.aidd-jump{padding:1rem 0}"
    return ui.page("AIDD 学习与实验", "courses", "".join(out), css=css)
