"""A read-only shelf and page reader for published course handouts."""
from contextlib import closing
from io import BytesIO
import math
from pathlib import Path
import re
from urllib.parse import quote, urlencode

import pypdfium2 as pdfium

from design_materials import PDF_LOCK
import review_handout
from selfstudy import contained
import ui

FILES = ('handout.pdf', 'handout.tex', 'source.zip')
EDITION = re.compile(r'[0-9a-f]{24}')
CSS = """
.handouts{max-width:980px;margin:0 auto;min-width:0}
.handouts h1{margin:10px 0 24px}.handout-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:18px}
.handout-card{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;min-width:0}
.handout-card>a{display:block;padding:18px;color:var(--fg);text-decoration:none;height:100%}
.handout-card>a:hover{background:var(--acc2)}.handout-preview{height:210px;overflow:hidden;margin:0 0 18px;border:1px solid var(--line);background:white}
.handout-preview img{display:block;width:100%;height:auto}.handout-subject{font-size:.85rem;color:var(--dim);margin:0 0 6px}
.handout-card h2{font-size:1.2rem;margin:0 0 18px;overflow-wrap:anywhere}.handout-start{display:inline-flex;align-items:center;min-height:44px;color:var(--acc);font-weight:650}
.handout-toolbar,.handout-actions{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
.handout-actions{margin-bottom:16px}.handout-toolbar{margin:15px 0}
.handout-toolbar a,.handout-toolbar button,.handout-actions a{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:7px 12px}
.handout-toolbar a{border:1px solid var(--line);border-radius:6px;text-decoration:none}
.handout-toolbar span[aria-disabled]{padding:7px 12px;color:var(--dim);opacity:.7;min-height:44px}
.handout-toolbar form{display:flex;align-items:center;flex-wrap:wrap;gap:7px;margin:0}
.handout-toolbar input{width:5.3em;min-height:44px;padding:7px;border:1px solid var(--line);border-radius:5px;background:var(--card);color:var(--fg)}
.handout-toolbar button{border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--acc);cursor:pointer}
.handout-counter{font-size:.9rem;color:var(--dim)}.handout-paper{margin:0 auto;max-width:800px;border:1px solid var(--line);background:white;box-shadow:var(--shadow-sm)}
.handout-paper img{display:block;width:100%;height:auto}.handout-reader h1{margin-bottom:12px}
.handout-back{display:inline-flex;align-items:center;min-height:44px}
@media(max-width:690px){.handout-grid{grid-template-columns:minmax(0,1fr)}.handout-card>a{padding:16px}.handout-preview{height:200px}.handout-toolbar{gap:8px}.handout-paper{margin:0 -8px}}
"""


def url(subject='', course='', **values):
    params = {k:v for k,v in dict(subject=subject,course=course,**values).items() if v != ''}
    return '/_handouts' + ('?' + urlencode(params) if params else '')


def _ready(directory):
    for name in FILES:
        if not contained(directory,name).is_file():
            return False
    return True


def list_handouts(lib):
    base = Path(lib).resolve()
    result = []
    if not base.is_dir():
        return result
    for subject in sorted(base.iterdir()):
        if subject.name.startswith(('.','_')) or subject.is_symlink() or not subject.is_dir():
            continue
        try:
            shelf = contained(subject,'复习讲义')
            if not shelf.is_dir():
                continue
            for course in sorted(shelf.iterdir()):
                if course.name.startswith(('.','_')) or course.is_symlink() or not course.is_dir():
                    continue
                try:
                    directory = review_handout.published(str(base),subject.name,course.name)
                    if not directory:
                        continue
                    directory = contained(base,*directory.relative_to(base).parts)
                    if _ready(directory):
                        result.append(dict(subject=subject.name,course=course.name,
                                           edition=directory.name,directory=directory))
                except (OSError,ValueError,TypeError,AttributeError):
                    continue
        except (OSError,ValueError):
            continue
    return result


def _select(lib, subject, course, edition):
    item = next((dict(item) for item in list_handouts(lib)
                 if (item['subject'],item['course']) == (subject,course)),None)
    if not item:
        raise FileNotFoundError
    if edition:
        if not EDITION.fullmatch(edition):
            raise FileNotFoundError
        directory = contained(item['directory'].parent,edition)
        if not _ready(directory):
            raise FileNotFoundError
        item.update(edition=edition,directory=directory)
    return item


def page_count(path):
    with PDF_LOCK, pdfium.PdfDocument(path) as doc:
        count = len(doc)
        if not count:
            raise ValueError('讲义没有页面')
        return count


def render_png(path, page):
    with PDF_LOCK, pdfium.PdfDocument(path) as doc:
        if not 1 <= page <= len(doc):
            raise IndexError('页码超出讲义范围')
        with closing(doc[page-1]) as source:
            width,height = source.get_size()
            if not all(math.isfinite(v) and v>0 for v in (width,height)):
                raise ValueError('无法读取页面尺寸')
            scale = min(2,1300/width,1800/height)
            with closing(source.render(scale=scale)) as bitmap:
                image = bitmap.to_pil()
                output = BytesIO()
                image.save(output,format='PNG')
                image.close()
                return output.getvalue()


def _link(item, **values):
    return url(item['subject'],item['course'],edition=item['edition'],**values)


def render_gallery(lib):
    items = list_handouts(lib)
    out = ['<div class="handouts"><h1>复习讲义</h1>']
    if items:
        out.append('<div class="handout-grid">')
        for item in items:
            out.append('<article class="handout-card">'
                       f'<a href="{ui.esc(_link(item))}"><figure class="handout-preview">'
                       f'<img loading="lazy" src="{ui.esc(_link(item,asset="page",page=1))}" '
                       f'alt="{ui.esc(item["course"])}讲义第一页预览"></figure>'
                       f'<p class="handout-subject">{ui.esc(item["subject"])}</p>'
                       f'<h2>{ui.esc(item["course"])}</h2><span class="handout-start">开始阅读 →</span></a></article>')
        out.append('</div>')
    else:
        out.append('<div class="empty">还没有复习讲义。<a href="/_m">查看课程错题与提问</a></div>')
    out.append('</div>')
    return ui.page('复习讲义','handouts',''.join(out),crumb='复习讲义',css=CSS,anki=False)


def _turn_links(item, page, count):
    links = ['<nav class="handout-toolbar" aria-label="讲义翻页">']
    for text, target in [('上一页',page-1),('下一页',page+1)]:
        links.append(f'<a href="{ui.esc(_link(item,page=target))}">{text}</a>'
                     if 1<=target<=count else f'<span aria-disabled="true">{text}</span>')
    links.append('</nav>')
    return ''.join(links)


def render_reader(item, page, count):
    form = ('<form action="/_handouts" method="get">'
            + ''.join(f'<input type="hidden" name="{k}" value="{ui.esc(item[k])}">'
                      for k in ('subject','course','edition'))
            + f'<label for="handout-page-number">页码</label><input id="handout-page-number" name="page" '
              f'type="number" min="1" max="{count}" value="{page}" required>'
              '<button type="submit">跳转</button></form>')
    out = ('<div class="handouts handout-reader"><a class="handout-back" href="/_handouts">← 返回讲义</a>'
           f'<p class="handout-subject">{ui.esc(item["subject"])}</p>'
           f'<h1>{ui.esc(item["course"])}复习讲义</h1><div class="handout-actions">'
           f'<a href="{ui.esc(_link(item,asset="pdf"))}">打开 PDF</a>'
           f'<a href="{ui.esc(_link(item,asset="source"))}" download>下载源稿</a></div>'
           f'<div class="handout-toolbar"><span class="handout-counter">第 {page} / {count} 页</span>{form}</div>'
           + _turn_links(item,page,count)
           + f'<figure class="handout-paper"><img src="{ui.esc(_link(item,asset="page",page=page))}" '
             f'alt="{ui.esc(item["course"])}复习讲义第 {page} 页"></figure>'
           + _turn_links(item,page,count)+'</div>')
    return ui.page(item['course']+'复习讲义','handouts',out,crumb=item['course']+'复习讲义',css=CSS,anki=False)


def _download(handler,item,asset):
    filename,content_type = {'pdf':('handout.pdf','application/pdf'),
                             'source':('source.zip','application/zip')}[asset]
    data = contained(item['directory'],filename).read_bytes()
    handler.send_response(200)
    handler.send_header('Content-Type',content_type)
    disposition = 'inline' if asset=='pdf' else 'attachment'
    handler.send_header('Content-Disposition',disposition+"; filename*=UTF-8''"
                        + quote(item['course']+'-复习讲义'+Path(filename).suffix,safe=''))
    handler.send_header('Content-Length',str(len(data)))
    handler.send_header('Cache-Control','no-store')
    handler.end_headers()
    try:
        handler.wfile.write(data)
    except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
        pass


def route(handler,query):
    value = lambda name:(query.get(name) or [''])[0]
    subject,course,asset = value('subject'),value('course'),value('asset')
    if not subject and not course and not asset:
        return handler._send(200,render_gallery(handler.library_root).encode('utf8'),'text/html; charset=utf-8')
    try:
        item = _select(handler.library_root,subject,course,value('edition'))
        if asset in ('pdf','source'):
            return _download(handler,item,asset)
        if asset and asset!='page':
            return handler._json({'ok':False,'msg':'没有这类讲义文件'},404)
        count = page_count(item['directory']/'handout.pdf')
        page = value('page') or '1'
        if not re.fullmatch(r'[1-9][0-9]{0,6}',page) or int(page)>count:
            return handler._json({'ok':False,'msg':f'请输入 1 到 {count} 的页码'},400)
        page = int(page)
        if asset=='page':
            return handler._send(200,render_png(item['directory']/'handout.pdf',page),'image/png')
        body = render_reader(item,page,count)
        return handler._send(200,body.encode('utf8'),'text/html; charset=utf-8')
    except FileNotFoundError:
        return handler._json({'ok':False,'msg':'没有找到这份复习讲义'},404)
    except (OSError,ValueError,pdfium.PdfiumError):
        return handler._json({'ok':False,'msg':'这份讲义暂时无法读取，请稍后再试'},422)
