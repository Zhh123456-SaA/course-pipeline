"""学习台书签和课程卡的纯呈现组件。"""

from __future__ import annotations

import ui

__all__ = ["CSS", "book_card", "home_body"]

CSS = """
.desk-home{width:100%;margin:0 auto;color:var(--fg)}
.desk-home .desk-h1{font:720 clamp(27px,3.2vw,37px)/1.3 Georgia,"Microsoft YaHei",serif;margin:0 0 20px}
.desk-bookmark{position:relative;isolation:isolate;display:grid;grid-template-columns:minmax(0,1.35fr) minmax(175px,1fr);align-items:center;gap:clamp(14px,3vw,48px);padding:clamp(26px,4vw,54px);min-height:264px;background:#184937;color:#f5f5e9;border-radius:16px;overflow:hidden}
.desk-bookmark::before{content:"";position:absolute;inset:0;z-index:-1;background:repeating-radial-gradient(ellipse at 95% 135%,transparent 0 26px,rgba(235,242,216,.10) 27px 28px,transparent 29px 41px);mask-image:linear-gradient(105deg,transparent 23%,#000 75%)}
.desk-bm-main{min-width:0}
.desk-bm-kicker{display:flex;align-items:center;gap:8px;margin:0 0 9px;font-size:13px;letter-spacing:.04em;color:#cfdfca}
.desk-bm-kicker::before{content:"";flex:none;width:16px;height:2px;background:#d4bc7c}
.desk-home .desk-bm-title{display:block;margin:0;font-family:Georgia,"Songti SC","SimSun",serif;font-size:clamp(24px,2.75vw,39px);font-weight:700;line-height:1.4;overflow-wrap:anywhere}
.desk-bm-meta{margin:8px 0 0;font-size:14px;line-height:1.65;color:#dce6d8;overflow-wrap:anywhere}
.desk-primary{display:inline-flex;align-items:center;gap:8px;min-height:44px;margin-top:22px;padding:0 19px;border-radius:8px;background:#f5f5e9;color:#194531;font-size:.92rem;font-weight:600;text-decoration:none}
.desk-primary:hover{background:white;color:#194531;text-decoration:none}.desk-arrow{margin-left:8px}
.desk-bm-art{justify-self:center;width:min(100%,270px);perspective:1000px}
.desk-bm-frame{margin:0;padding:6px;background:#f5f0db;border:1px solid #c9c8ab;border-radius:4px;transform:rotate(-4deg);box-shadow:5px 6px 0 #d6d8bd,9px 11px 0 #829981,0 17px 26px rgba(0,0,0,.22)}
.desk-bm-frame img{display:block;width:100%;aspect-ratio:16/10;background:#faf9f3;object-fit:contain;object-position:top center;border-radius:2px}
.desk-bm-book{position:relative;width:58%;margin:auto;aspect-ratio:4/5;border:1px solid #aeb99b;border-radius:3px 6px 6px 3px;background:linear-gradient(160deg,#1d5a45,var(--acc) 56%,#0f3327);transform:rotate(1.8deg);box-shadow:0 16px 26px -20px rgba(25,47,39,.7);overflow:hidden}
.desk-bm-book::before{content:"";position:absolute;inset:9px 9px 9px 25%;background:rgba(231,239,232,.92);border-radius:1px}
.desk-bm-lines{position:absolute;left:39%;right:18%;top:26%;bottom:16%;background:repeating-linear-gradient(180deg,rgba(25,47,39,.32) 0 1px,transparent 1px 9px)}
.desk-note{margin:12px 0 0;font-size:.8rem;color:var(--dim)}
.desk-review-link{display:inline-flex;align-items:center;min-height:44px;padding:0 12px;margin-left:-12px;border-radius:8px;color:var(--acc);text-underline-offset:4px}
.desk-issues{margin:14px 0 0;padding:12px 14px;background:var(--card);border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;font-size:.84rem;line-height:1.7;overflow-wrap:anywhere}
.desk-home .desk-issues h2,.desk-home .desk-issues h3{display:block;margin:0 0 6px;font-size:.92rem;gap:0}
.desk-issues a{color:var(--acc)}
.desk-courses{margin-top:clamp(24px,3.2vw,42px)}
.desk-sec-head{display:flex;align-items:center;justify-content:space-between;gap:12px;border-bottom:1px solid var(--line);margin-bottom:12px}
.desk-home .desk-sec-title{display:block;margin:0;font-size:22px;font-weight:680;letter-spacing:0;gap:0}
.desk-sec-link{flex:none;display:inline-flex;align-items:center;min-height:44px;font-size:14px;color:var(--acc);text-decoration:none}
.desk-sec-link:hover{color:var(--acc);text-decoration:underline;text-underline-offset:3px}
.desk-course-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.study-card{display:flex;align-items:center;gap:16px;min-height:104px;padding:18px 20px;background:var(--card);border:1px solid var(--line);border-radius:12px;color:var(--fg);text-decoration:none;transition:border-color .18s ease,box-shadow .18s ease}
.study-card:hover{text-decoration:none;border-color:var(--acc);box-shadow:0 14px 22px -20px rgba(25,47,39,.85)}
.study-spine{position:relative;flex:0 0 39px;height:54px;border-radius:3px 6px 6px 3px;border-left:4px solid var(--cover-dark);background:var(--cover);box-shadow:inset -3px -3px 0 rgba(255,255,255,.16)}
.study-spine i{position:absolute;left:7px;right:7px;top:13px;height:5px;border-block:1px solid rgba(255,255,255,.78)}
.study-open{margin-left:auto;color:var(--soft);font-size:23px}
.study-body{display:flex;flex-direction:column;justify-content:center;gap:5px;min-width:0}
.study-title{font-size:17px;font-weight:650;line-height:1.4;overflow-wrap:anywhere}
.study-meta,.study-prog{font-size:13px;line-height:1.5;color:var(--dim);overflow-wrap:anywhere}
.study-card .progress{display:flex;align-items:center;gap:8px}
.study-card .progress .bar{flex:0 1 74px;height:4px;border-radius:2px;background:var(--line);overflow:hidden}
.study-card .progress .bar i{display:block;height:100%;background:var(--acc)}
.study-card .progress .plabel{font-size:.72rem;color:var(--dim);white-space:nowrap}
.desk-home :focus-visible,.study-card:focus-visible{outline:2px solid var(--acc);outline-offset:3px}
.desk-primary:focus-visible{outline:3px solid #edd490;outline-offset:4px}
@media (max-width:620px){.desk-course-grid{grid-template-columns:minmax(0,1fr)}}
@media(max-width:620px){.desk-bookmark{grid-template-columns:minmax(0,1fr);min-height:200px;padding:25px 22px}.desk-bm-art{display:none}.study-card{min-height:85px;padding:14px 16px}.desk-home .desk-h1{margin-bottom:14px}.desk-home .desk-sec-title{font-size:20px}}
@media (prefers-reduced-motion:reduce){.study-card{transition:none}}
"""

def book_card(*, title, subject, href, meta, touched=0, total=0, topic=False):
    """一门课或一个单元：单个真实链接，正文与属性一律转义。"""
    attributes = ui.cover_style(subject + "/" + title)
    label = "专题" if topic else subject
    details = " · ".join(value for value in (label, meta) if value)
    progress = ""
    if topic and total:
        progress = f'<span class="study-prog">已交设计 {min(touched, total)}/{total} 单元</span>'
    elif touched and total:
        progress = ui.progress_html(touched, total, label="学习痕迹", compact=True)
    return (f'<a class="study-card" href="{ui.esc(href)}" {attributes}>'
            '<span class="study-spine" aria-hidden="true"><i></i></span>'
            f'<span class="study-body"><b class="study-title">{ui.esc(title)}</b>'
            f'<span class="study-meta">{ui.esc(details)}</span>{progress}</span>'
            '<span class="study-open" aria-hidden="true">›</span></a>')


def _block(kicker, title, meta, href, label, preview, esc):
    rows = ['<section class="desk-bookmark"><div class="desk-bm-main">',
            '<p class="desk-bm-kicker">%s</p>' % esc(kicker),
            '<h2 class="desk-bm-title">%s</h2>' % esc(title)]
    if meta:
        rows.append('<p class="desk-bm-meta">%s</p>' % esc(meta))
    rows.append('<a class="desk-primary" href="%s">%s'
                '<span class="desk-arrow" aria-hidden="true">→</span></a></div>'
                % (esc(href), esc(label)))
    if preview:
        rows.append('<div class="desk-bm-art" aria-hidden="true">'
                    '<figure class="desk-bm-frame"><img src="%s" alt="" '
                    'decoding="async"></figure></div>' % esc(preview))
    else:
        rows.append('<div class="desk-bm-art" aria-hidden="true">'
                    '<div class="desk-bm-book">'
                    '<span class="desk-bm-lines"></span></div></div>')
    rows.append("</section>")
    return "\n".join(rows)


def _resume(resume, esc):
    topic = resume.get("kind") == "topic"
    title = (resume.get("unit_label") if topic else resume.get("lesson_title"))
    title = title or resume.get("group") or resume["course"]
    if topic and resume.get("unit"):
        title = f'{resume["unit"]} · {title}'
    context = resume.get("group") or resume["course"]
    when = str(resume.get("at") or "")[:16].replace("T", " ")
    info = [context] if context != title else []
    info.extend(v for v in (resume.get("what"), when) if v)
    if topic:
        label = "继续这个单元" if resume.get("anchor") else "打开专题"
    elif resume.get("anchor"):
        label = "继续学习"
    else:
        label = "打开课件" if resume.get("lesson_title") else "打开课程"
    return _block("继续上次", title, " · ".join(info), resume["url"], label,
                  resume.get("preview_url", ""), esc)


def _note(counts, esc):
    if not counts:
        return ""
    due = counts.get("due") or 0
    if due:
        href, text = "/_m?f=due", "有 %d 道错题到期，去复习 →" % due
    elif counts.get("pending") or counts.get("wait_confirm"):
        href, text = "/_m", "查看待处理的错题 →"
    else:
        return ""
    return ('<p class="desk-note"><a class="desk-review-link" href="%s">%s</a></p>'
            % (esc(href), esc(text)))


def home_body(resume, cards, *, issues_html="", review_counts=None, topics_only=False):
    """首页 body 片段：不含页面外壳，也不含 CSS。"""
    esc = ui.esc
    shown = cards[:4]
    if resume:
        block = _resume(resume, esc)
    elif topics_only:
        block = _block("首次学习", "选一个专题开始", "打开专题后可以按单元学习。",
                       "/_t", "选择专题", "", esc)
    elif shown:
        block = _block("首次学习", "挑一门课开始",
                       "从课程目录里选一份材料开始学习。",
                       "/_c", "去选课", "", esc)
    else:
        block = _block("首次学习", "先放进第一份课件",
                       "可以导入 PDF、PPT 或 Word 讲义。",
                       "/_import", "导入第一份课件", "", esc)
    out = ['<section class="desk-home">',
           '<h1 class="desk-h1">学习台</h1>',
           block,
           '<p class="desk-shortcuts"><a class="btn ghost" href="/_aidd">AIDD 学习与实验</a></p>']
    note = _note(review_counts, esc)
    if note:
        out.append(note)
    if issues_html:
        out.append('<div class="desk-issues">%s</div>' % issues_html)
    if shown:
        heading, target, label = ("我的专题", "/_t", "查看全部专题") if topics_only else (
            "我的课程", "/_c", "查看全部课程")
        out.append('<section class="desk-courses"><div class="desk-sec-head">'
                   '<h2 class="desk-sec-title">%s</h2>'
                   '<div><a class="desk-sec-link" href="/_drill">随时练</a>　'
                   '<a class="desk-sec-link" href="%s">%s →</a></div></div>'
                   '<div class="desk-course-grid">%s</div></section>'
                   % (heading, target, label, "\n".join(shown)))
    out.append("</section>")
    return "\n".join(out)
