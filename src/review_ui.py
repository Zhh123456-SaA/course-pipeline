"""The course picker, independent self-tests and daily handout downloads."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlencode, quote

import course_review
import review_handout
import ui
from conversations import reader_link
from handouts_ui import url as handout_url
from ledger import load_json

e = ui.esc

CSS = """
.rv{max-width:920px;margin:0 auto;color:var(--fg);overflow-wrap:anywhere}
.rv-home{margin:20px 0 30px}.rv-home h2,.rv h2{font-size:1.22rem;margin:.45em 0 .65em}
.rv-choices{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:10px}
.rv-choice{display:flex;flex-direction:column;justify-content:center;gap:5px;background:var(--card);padding:15px 16px;border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:6px;color:var(--fg);text-decoration:none}
.rv-choice:hover{background:var(--acc2)}.rv-choice span,.rv-small{font-size:.88rem;color:var(--dim)}
.rv-head{display:flex;align-items:end;justify-content:space-between;gap:14px;flex-wrap:wrap}
.rv-head h1{font-size:clamp(1.8rem,4vw,2.5rem);margin:8px 0 4px}
.rv-back{display:inline-block;margin:0 0 6px}.rv-handout{margin:18px 0 24px;padding:15px 19px;border-radius:8px;background:var(--acc2);display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap}
.rv-handout h2{margin:0 0 2px;font-size:1.05rem}.rv-handout p{margin:0}
.rv-actions{display:flex;flex-wrap:wrap;align-items:center;gap:14px}
.rv-button{display:inline-block;text-decoration:none;background:var(--acc);color:var(--on-acc)!important;padding:8px 14px;border-radius:6px;font-weight:650}
.rv-card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:clamp(14px,2.5vw,25px);margin:0 0 18px}
.rv-meta{display:flex;align-items:baseline;justify-content:space-between;gap:8px;flex-wrap:wrap}
.rv-meta a{font-size:.83rem}.rv-card h2{margin:0;font-size:1.08rem}.rv-content{display:grid;grid-template-columns:minmax(0,.88fr) minmax(0,1.3fr);align-items:start;gap:22px;margin:17px 0}
.rv-content.rv-plain{display:block}.rv-image{display:block;border:1px solid var(--line);border-radius:5px;padding:5px;background:white;text-align:center}
.rv-image img{display:block;width:100%;height:auto;max-height:235px;object-fit:contain}
.rv-label{font-size:.81rem;font-weight:650;color:var(--dim);margin:0 0 5px}.rv-words{margin:0 0 9px;line-height:1.6;white-space:pre-line}.rv-prompt{margin:11px 0 3px;font-size:1.07rem;line-height:1.6;font-weight:650;color:var(--fg)}
.rv-card details{border-top:1px solid var(--line);margin-top:12px;padding-top:4px}
.rv-card summary{cursor:pointer;padding:9px 0;color:var(--acc);font-weight:650;min-height:44px}.rv-solution>summary .rv-close,.rv-solution[open]>summary .rv-open{display:none}.rv-solution[open]>summary .rv-close{display:inline}.rv-answer{white-space:pre-line;line-height:1.75}
.rv-thread{margin:10px 0 0;padding:0 0 0 13px;border-left:2px solid var(--line)}
.rv-pagination{display:flex;gap:12px;align-items:center;justify-content:center;margin:18px 0 30px}
@media(max-width:690px){.rv-content{grid-template-columns:1fr;gap:12px}.rv-image img{max-height:200px}.rv-meta{align-items:flex-start}.rv-handout{padding:14px}.rv-card{margin-bottom:12px}.rv-button{min-height:40px}}
"""


def url(subject,course,**values):
    return '/_review?'+urlencode(dict(subject=subject,course=course,**values))


def choices(lib,subject=''):
    courses = course_review.collect(lib,subject=subject or None)
    if not courses:
        return ''
    out = ['<section class="rv-home"><h2>按课程复习</h2><div class="rv-choices">']
    for (sub,name),cards in courses.items():
        out.append(f'<a class="rv-choice" href="{e(url(sub,name))}"><strong>{e(name)}</strong>'
                   f'<span>{len(cards)} 组自测 · {sum(len(c["turns"]) for c in cards)} 条记录</span></a>')
    return ''.join(out)+'</div></section>'


def _card(card,idx,sub,name):
    source = card['stem'] or card['origin'] or '自主练习'
    if card['page']:
        source += ' · 第 %s 页'%card['page']
    if card['stem'] and card['page']:
        rel = reader_link(sub,card['stem'],card['lesson'],card['tid'],card['page'])
        src = f'<a href="{e(rel)}">{e(source)}</a>'
    else:
        src = f'<span class="rv-small">{e(source)}</span>'
    image = ''
    if card['image'] and card['rect']:
        img = e(url(sub,name,image=card['id']))
        image = f'<a class="rv-image" href="{img}" aria-label="放大当时框选的原图"><img loading="lazy" src="{img}" alt="第 {card["page"]} 页的原始选区，可点开放大"></a>'
    originals = ''.join(f'<p class="rv-words">{e(t["q"])}</p>' for t in card['turns'] if t.get('question',True))
    history = []
    for t in card['turns']:
        history.append(f'<div class="rv-thread"><p class="rv-label">你</p><p class="rv-words">{e(t["q"])}</p>'
                       f'<p class="rv-label">当时的答复</p><p class="rv-answer">{e(t["a"] or "当时未保存答复。")}</p>')
        history.extend(f'<p class="rv-label">后来补讲</p><p class="rv-answer">{e(s["a"])}</p>' for s in t.get('supplements',[]))
        history.append('</div>')
    return (f'<article class="rv-card" id="q-{card["id"]}"><div class="rv-meta"><h2>自测 {idx}</h2>{src}</div>'
            f'<div class="rv-content{"" if image else " rv-plain"}">{image}<div><p class="rv-label">你的原问</p>{originals}'
            f'<p class="rv-label">请你作答</p><p class="rv-prompt">{e(card["prompt"])}</p></div></div>'
            f'<details class="rv-solution"><summary><span class="rv-open">展开解析</span><span class="rv-close">收起解析</span></summary><p class="rv-answer">{e(card["explanation"])}</p>'
            f'<details><summary>当时的完整对话</summary>{"".join(history)}</details></details></article>')


def _page(lib,sub,name,cards,part):
    size = 6
    total = max(1,(len(cards)+size-1)//size)
    part = min(total,max(1,part))
    pdf = review_handout.published(lib,sub,name)
    if pdf:
        actions = (f'<a class="rv-button" href="{e(handout_url(sub,name))}">阅读讲义</a>'
                   f'<a href="{e(url(sub,name,file="pdf"))}">打开 PDF</a>'
                   f'<a href="{e(url(sub,name,file="source"))}" download>下载 LaTeX 源稿和原图</a>')
    else:
        actions = '<span class="rv-small">首份讲义待生成</span>'
    errors = load_json(str(Path(lib)/'.review-work'/'daily.json'),{}).get('errors',{})
    error = errors.get(course_review.digest((sub,name)))
    if error:
        actions += f'<span class="rv-small">{e(error)}</span>'
    out = ['<div class="rv"><a class="rv-back" href="/_m">← 全部课程</a><div class="rv-head">',
           f'<div><p class="rv-small">{e(sub)} · 错题与复习</p><h1>{e(name)}</h1></div>',
           f'<span class="rv-small">{len(cards)} 组自测</span></div>',
           '<section class="rv-handout"><div><h2>课程复习讲义</h2><p class="rv-small">每日 22:00 汇总</p></div>',
           f'<div class="rv-actions">{actions}</div></section>']
    start = (part-1)*size
    out.extend(_card(card,i,sub,name) for i,card in enumerate(cards[start:start+size],start+1))
    if total>1:
        out.append('<nav aria-label="复习分页" class="rv-pagination">')
        if part>1:
            out.append(f'<a href="{e(url(sub,name,p=part-1))}">上一页</a>')
        out.append(f'<span class="rv-small">{part} / {total}</span>')
        if part<total:
            out.append(f'<a href="{e(url(sub,name,p=part+1))}">下一页</a>')
        out.append('</nav>')
    out.append('</div>')
    return ui.page(name+' · 错题与复习','review',''.join(out),crumb=name,css=CSS,anki=False)


def route(handler,query):
    value = lambda key: (query.get(key) or [''])[0]
    sub, name = value('subject'),value('course')
    courses = course_review.collect(handler.library_root,subject=sub)
    if (sub,name) not in courses:
        return handler._json({'ok':False,'msg':'未找到这门课的复习记录'},404)
    cards = courses[sub,name]
    if value('image'):
        card = next((c for c in cards if c['id']==value('image')),None)
        data = course_review.crop_bytes(card) if card else None
        if data:
            return handler._send(200,data,'image/png')
        return handler._json({'ok':False,'msg':'无法还原这道题的原图'},404)
    if value('file'):
        resource = {'pdf':('handout.pdf','application/pdf'),'source':('source.zip','application/zip')}.get(value('file'))
        current = review_handout.published(handler.library_root,sub,name)
        if not current or not resource:
            return handler._json({'ok':False,'msg':'讲义尚未备好'},404)
        path,ctype = resource
        data = (current/path).read_bytes()
        handler.send_response(200)
        handler.send_header('Content-Type',ctype)
        disposition = 'inline' if path.endswith('.pdf') else 'attachment'
        handler.send_header('Content-Disposition',disposition+"; filename*=UTF-8''"+quote(name+'-复习讲义'+Path(path).suffix))
        handler.send_header('Content-Length',str(len(data)))
        handler.send_header('Cache-Control','no-store')
        handler.end_headers()
        try:
            handler.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):
            pass
        return
    body = _page(handler.library_root,sub,name,cards,course_review.number(value('p')))
    return handler._send(200,body.encode('utf8'),'text/html; charset=utf-8')
