"""Coursepack reader, source links, experiments and independent quizzes."""
from __future__ import annotations

import base64
from pathlib import Path
import re
from urllib.parse import quote, urlencode

import coursepack as cp
import diagnostic_path
import design_materials as materials
from ledger import load_json
import mathtext
import ui

e = ui.esc
CSS = """
.pack{max-width:850px;margin:auto;overflow-wrap:anywhere}.pack h1{line-height:1.2}
.pack-section{margin:18px 0 26px}.pack-section h2{margin:16px 0 10px}.pack article{
  margin:14px 0;padding:16px 20px;background:var(--card);border:1px solid var(--line);border-radius:12px}
.pack .lab{border-left:4px solid var(--acc)}.pack li{margin:.4em 0}.pack figure{margin:16px 0}
.pack figure img,.pack video{max-width:100%;max-height:560px;object-fit:contain}.pack figcaption{font-size:14px;color:var(--dim)}
.pack pre,.pack .scroll{overflow-x:auto;max-width:100%}.pack pre{padding:12px;background:var(--card2);border-radius:8px}
.pack iframe{width:100%;border:1px solid var(--line)}.pack .q{margin:14px 0;padding:14px;border:1px solid var(--line);border-radius:10px}
.pack .q label{display:block;padding:5px 0}.pack .q textarea,.pack .q input[type=text]{width:100%;padding:9px}
.pack .q p{margin:8px 0}.pack .feedback{white-space:pre-line;color:var(--acc)}
.pack .source-list{padding-left:20px}.pack .source-list li{line-height:1.65}.pack .actions{gap:8px;flex-wrap:wrap}
"""


def _link(url, label, external=False):
    attrs = ' target="_blank" rel="noopener noreferrer"' if external else ""
    return f'<a href="{e(url)}"{attrs}>{e(label)}</a>'


def _items(items, tag="ul"):
    return "<%s>%s</%s>" % (tag, "".join(f"<li>{e(v)}</li>" for v in items), tag)


def _prose(value):
    # 文字始终先转义；支持课程中常见的小标题、粗体、行内代码和段落。
    text = e(value)
    text = re.sub(r"\*\*([^\n*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\x60([^\n\x60]+)\x60", r"<code>\1</code>", text)
    return "".join("<p>" + part.replace("\n", "<br>") + "</p>" for part in text.split("\n\n"))


def _block(b, question_titles):
    kind = b["type"]
    if kind in ("prose", "callout"):
        body = _prose(b["markdown"])
        return f"<details><summary>展开推导</summary>{body}</details>" if b.get("collapsed") else body
    if kind == "objectives":
        return _items(b["items"])
    if kind == "table":
        headers = "".join(f"<th>{e(x)}</th>" for x in b["headers"])
        rows = "".join("<tr>" + "".join(f"<td>{e(x)}</td>" for x in row) + "</tr>" for row in b["rows"])
        return f'<div class="scroll"><table><thead><tr>{headers}</tr></thead><tbody>{rows}</tbody></table></div>'
    if kind == "code":
        return (_prose(b.get("explain", "")) + f'<pre><code>{e(b["code"])}</code></pre>'
                + _prose(b.get("expected_output", "")) + _prose(b.get("debug_task", "")))
    if kind == "lab":
        checks = " · ".join(_link("#q-" + q, question_titles[q]) for q in b["check_ids"])
        return (f'<article class="lab"><h3>{e(b["title"])}</h3>{_items(b["steps"], "ol")}'
                f'<p><b>观察与验算</b>　{e(b["expected"])}</p><p>实验后小测　{checks}</p></article>')
    if kind == "video":
        return (f'<figure>{_link(b["url"], "观看演示 · " + b["title"], True)}'
                f'<figcaption>{e(b.get("caption", ""))} · {e(b["attribution"])}'
                + (f' · {e(b["start"])}–{e(b["end"])} 秒' if "start" in b and "end" in b else "")
                + "</figcaption></figure>")
    if kind in ("image", "svg"):
        url = b["url"] if kind == "image" else "data:image/svg+xml;base64," + base64.b64encode(b["svg"].encode()).decode()
        credit = ""
        if kind == "image":
            credit = ' · ' + _link(b.get("source_url") or b["url"], b["attribution"] + " · " + b["license"], True)
        return (f'<figure><img loading="lazy" referrerpolicy="no-referrer" src="{e(url)}" alt="{e(b.get("alt"))}">'
                f'<figcaption>{e(b.get("caption"))}{credit}</figcaption></figure>')
    csp = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
           "img-src data:; form-action 'none'; base-uri 'none'")
    fragment = f'<meta http-equiv="Content-Security-Policy" content="{csp}">' + b["html"]
    h = b.get("height")
    height = max(120, min(h, 720)) if type(h) is int else 320
    return (f'<iframe sandbox="allow-scripts" referrerpolicy="no-referrer" height="{height}" '
            f'title="{e(b.get("title") or "互动演示")}" srcdoc="{e(fragment)}"></iframe>')


def _reference(lib, ref):
    mid = ref["material_id"]
    row = materials.record(lib, mid)
    name = e(row["name"])
    href = "/_design/material?" + urlencode({"id": mid})
    label = ref["label"]
    if row.get("pages"):
        return _link(href + "#page=" + str(ref["page"]), f'{label} · PDF 第 {ref["page"]} 页', True)
    if row["kind"] == "url":
        times = f' · {ref["start"]:g}–{ref["end"]:g} 秒' if "start" in ref else ""
        return _link(ref.get("url") or row["url"], label + times, True)
    if row["kind"] == "book":
        return _link(href, f'{label} · 第 {ref["line"]} 行', True)
    start, end = ref["start"], ref["end"]
    title = f'{e(label)} · {name} · {start:g}–{end:g} 秒'
    if row["kind"] == "video":
        return f'{title}<div><video controls preload="metadata" src="{e(href)}#t={start},{end}"></video></div>'
    cues = [c for c in row["entries"] if c["start"] < end and c["end"] > start]
    return title + _prose(" ".join(c["text"] for c in cues)[:1600])


def _quiz(q, saved):
    import pack_evidence
    qid = q["id"]
    record = saved.get(qid)
    selected = pack_evidence.latest(record)
    if q["type"] in ("short_answer", "fill_blank"):
        value = e(selected[0]) if selected else ""
        field = (f'<textarea name="answer" aria-label="你的答案" rows="2" required>{value}</textarea>'
                 if q["type"] == "short_answer" else
                 f'<input type="text" name="answer" aria-label="你的答案" value="{value}" required>')
    else:
        typ = "checkbox" if q["type"] == "multiple_choice" else "radio"
        field = "".join(f'<label><input type="{typ}" name="answer" value="{e(o["key"])}"'
                        + (" checked" if o["key"] in selected else "") + f'> {e(o["text"])}</label>' for o in q["options"])
    feedback = ""
    if selected:
        g = cp.grade(q, selected)
        prefix = "对照评分要点" if g["correct"] is None else "答对了" if g["correct"] else "再看一看"
        feedback = prefix + " · " + g["feedback"]
    if record and not selected:
        feedback = pack_evidence.hint_text(q)
    revision = len(pack_evidence.events(record))
    return (f'<form class="q" id="q-{e(qid)}" data-q="{e(qid)}" data-revision="{revision}">'
            f'<fieldset><legend>{e(q["stem"])}</legend>{field}</fieldset>'
            '<button class="btn ghost" value="answer">检查答案</button> '
            '<button class="btn ghost" value="hint" formnovalidate>给我提示</button>'
            f'<p class="feedback" role="status">{e(feedback)}</p>'
            f'<div class="attempt-history">{pack_evidence.history_html(record)}</div></form>')


JS = r"""
document.querySelectorAll('.pack .q').forEach(form => form.addEventListener('submit', async ev => {
  ev.preventDefault();
  const pack = form.closest('.pack'), status = form.querySelector('[role=status]');
  const buttons = form.querySelectorAll('button'), action = ev.submitter?.value || 'answer';
  const reply = new FormData(form).getAll('answer');
  if (action === 'answer' && !reply.length) {status.textContent = '请先作答'; return;}
  buttons.forEach(b=>b.disabled=true);
  try {
    const res = await fetch('/api/pack-answer', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({course:pack.dataset.course,unit:pack.dataset.unit,qid:form.dataset.q,
                           action,revision:Number(form.dataset.revision),reply})});
    const j = await res.json();
    if (!j.ok) throw Error(j.msg);
    status.textContent = action === 'hint' ? j.feedback :
      (j.correct === null ? '对照评分要点' : j.correct ? '答对了' : '再看一看') + ' · ' + j.feedback;
    form.dataset.revision = j.revision;
    form.querySelector('.attempt-history').innerHTML = j.history;
    const path = document.getElementById('diagnostic-path');
    if(path && typeof j.path_html === 'string') path.innerHTML = j.path_html;
  } catch(err) { status.textContent = err.message; } finally {buttons.forEach(b=>b.disabled=false);}
}));
const saveLab=document.getElementById('save-lab');
if(saveLab) saveLab.onclick=async()=>{
  saveLab.disabled=true;
  const pack=saveLab.closest('.pack'), status=document.getElementById('lab-status');
  try {
    const res=await fetch('/api/pack-notebook',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({course:pack.dataset.course,unit:pack.dataset.unit})});
    const j=await res.json(); if(!j.ok)throw Error(j.msg);
    status.textContent=(j.existing?'已保留现有实验：':'已存入实验目录：')+j.path;
  } catch(err){status.textContent=err.message;} finally{saveLab.disabled=false;}
};
"""


def submit_answer(lib, data):
    result = cp.answer(lib, data)
    if not data.get('unit') and data['course'] == diagnostic_path.TITLE:
        pack = cp.load(lib, data['course'])
        directory = cp.course_dir(lib, data['course'])
        saved = load_json(str(directory / '.ledger' / 'coursepack_answers.json'), {})
        result['path_html'] = diagnostic_path.render(pack, saved)
    return result


def render(lib, title, uid=""):
    import aidd_catalog
    import aidd_web
    aidd = title in aidd_catalog.titles()
    pack = cp.load(lib, title)
    saved = load_json(str(cp.course_dir(lib, title) / ".ledger" / "coursepack_answers.json"), {})
    course = pack["course"]
    heading = cp.unit_of(pack, uid)["title"] if uid else title
    out = [f'<div class="pack" data-course="{e(title)}" data-unit="{e(uid)}"><div class="crumbline">',
           _link("/_c", "课程库"), " / ", _link(cp.url(title), title) if uid else e(course["subject"]),
           f'</div><h1>{e(heading)}</h1>']
    if aidd:
        links = [_link(aidd_catalog.HUB, "AIDD 成长规划")]
        if uid:
            links.extend([_link("#aidd-study", "选段答疑与笔记"), _link("#aidd-lab", "本机实验")])
        out.append('<nav class="actions">' + '　'.join(links) + '</nav>')
    if not uid:
        out.append('<div id="diagnostic-path" aria-live="polite">' +
                   diagnostic_path.render(pack, saved) + '</div>')
        out.extend([_prose(course.get("description", "")), _prose(course.get("coverage", "")),
                    '<section class="pack-section"><h2>课程单元</h2><ol>'])
        for i in pack["path"]["sequence"]:
            unit = cp.unit_of(pack, i)
            out.append("<li>" + _link(cp.url(title, i), unit["title"]) + "</li>")
        out.append("</ol></section>")
        if pack["diagnostic"]["items"]:
            out.append("<details><summary>课前诊断</summary>" +
                       "".join(_quiz(q, saved) for q in pack["diagnostic"]["items"]) + "</details>")
        sources = pack["sources"]
    else:
        unit = cp.unit_of(pack, uid)
        out.append(diagnostic_path.render(pack, saved, uid))
        if unit.get("objectives"):
            out.append(_items(unit["objectives"]))
        if unit.get("source_refs"):
            out.append('<section class="pack-section"><h2>回到教材与视频</h2><ul class="source-list">' +
                       "".join("<li>" + _reference(lib, ref) + "</li>" for ref in unit["source_refs"]) + "</ul></section>")
        question_titles = {q["id"]: q["stem"] for q in cp.questions(unit)}
        blocks = [_block(b, question_titles) for b in unit["blocks"]]
        if aidd:
            blocks = [aidd_web.block(index, html, b["type"]) for index, (b, html) in
                      enumerate(zip(unit["blocks"], blocks), 1)]
        out.append('<section class="pack-section">' + "".join(blocks) + "</section>")
        if aidd:
            out.append(aidd_web.section(title, uid, unit))
        if cp.python_blocks(unit):
            query = urlencode({"course": title, "unit": uid})
            cmd = "python &quot;" + e(str(Path(__file__).resolve().parents[1] / "scripts" / "course_lab.py")) + "&quot; "
            out.extend(['<section class="pack-section"><h2>代码实验</h2><div class="actions">',
                        '<button class="btn" id="save-lab">保存到本机实验目录</button>',
                        _link("/_design/notebook?" + query, "下载 Jupyter 笔记本"), "</div>",
                        '<p id="lab-status" role="status"></p><details><summary>在电脑上运行实验</summary>',
                        '<p>保存后，双击学习库的「_程序 / course-pipeline / 打开课程实验.bat」。'
                        '在 JupyterLab 中打开课程文件夹，按 Shift + Enter 逐格运行。也可以在 PowerShell 启动。</p>',
                        "<pre>" + cmd + "open</pre><p>首次在其他电脑使用时，先配置环境。</p><pre>" + cmd + "setup</pre></details></section>"])
        for tier, name in zip(cp.TIERS, ("基础小测", "应用小测", "挑战小测")):
            qq = unit["practice"].get(tier)
            if qq:
                out.append("<h2>" + name + "</h2>" + "".join(_quiz(q, saved) for q in qq))
        sources = [s for s in pack["sources"] if s["id"] in unit.get("source_ids", [])]
        order = pack["path"]["sequence"]
        n = order.index(uid)
        out.append('<nav class="actions">' + (_link(cp.url(title, order[n + 1]), "下一单元") if n + 1 < len(order) else "")
                   + "　" + _link(cp.url(title), "课程目录") + "</nav>")
    if sources:
        out.append('<details class="pack-section"><summary>资料出处</summary><ul>' +
                   "".join("<li>" + _link(s["url"], s["title"], True) + "</li>" for s in sources) + "</ul></details>")
    out.append("</div><script>" + JS + "</script>" + mathtext.SCRIPT)
    return ui.page(heading, "courses", "".join(out), css=CSS + mathtext.CSS)
