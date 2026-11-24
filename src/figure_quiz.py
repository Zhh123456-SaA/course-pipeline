"""HTTP-facing models for paired exercises made from teacher-provided page images."""
from pathlib import Path
from urllib.parse import quote, urlencode

import figure_quiz_media as media
import figure_quiz_seeds as seeds
import figure_quiz_store as store
import figure_quiz_ui as screen
import ledger
import selfstudy
import study
import ui


def url(course, stem, **params):
    return '/_figure?' + urlencode(dict(course=course, stem=stem, **params))


def _reader(course, stem, sha, page):
    return selfstudy.reader_url(course, stem) + '?' + urlencode({'source_sha256': sha}) + f'#p{page}'


def reader_link(course, stem):
    href = ui.esc(url(course, stem))
    return (f' <a id="figure-quiz-entry" href="{href}">原图识图</a>'
            '<script>(()=>{const a=document.getElementById("figure-quiz-entry"),u=new URL(a.href);'
            'function update(){u.searchParams.set("page",document.body.dataset.readerPage||"1");a.href=u.href}'
            'document.addEventListener("reader-page-change",update);update()})();</script>')


def _library(lib):
    groups, featured = [], ''
    for directory in sorted(Path(lib).iterdir()):
        if not directory.is_dir() or directory.is_symlink() or directory.name.startswith(('.', '_')):
            continue
        try:
            root = selfstudy.course_dir(lib, directory.name)
            manifest = ledger.load_json(str(selfstudy.contained(root, '.ledger', 'source.json')), {})
        except (ValueError, OSError):
            continue
        links = []
        for stem, source in sorted(manifest.get('sources', {}).items()):
            if not isinstance(source, dict) or not source.get('page_count'):
                continue
            if not (root / '.ledger' / 'pages' / (stem+'.json')).is_file():
                continue
            address = ui.esc(url(directory.name, stem))
            links.append(f'<li><a href="{address}">{ui.esc(stem)}</a></li>')
            if seeds.for_source(directory.name, stem, source.get('sha256')):
                featured = f'<p><a class="btn" href="{address}">练习生物第 7 章原图</a></p>'
        if links:
            groups.append(f'<details><summary>{ui.esc(directory.name)} · {len(links)} 份课件</summary>'
                          f'<ul>{"".join(links)}</ul></details>')
    return ui.page('原图识图', 'courses', '<article class="fq"><h1>原图识图</h1>'
                   + featured + (''.join(groups) or '<p>请先导入一份有原图的课件。</p>') + '</article>', css=screen.CSS)


def _asset(course, source, page):
    return '/assets/' + '/'.join(quote(s, safe='') for s in (course, source['slug'], page['image']))


def _marks(root, course, stem, pages):
    lesson = f'{course}:{stem}:{stem}:survey'
    result = []
    for m in study.marks_of(str(root), lesson):
        try:
            number = int(m['p'])
            rect = [float(n) / 100 for n in m['r']]
            rect = store._rect(rect)
        except (KeyError, TypeError, ValueError):
            continue
        if number in pages:
            result.append({'page': number, 'rect': rect})
    return result


def _image_url(course, stem, card, mode, phase):
    return '/_figure/image.png?' + urlencode(dict(course=course, stem=stem, id=card['id'],
                  source_sha=card['source_sha'], mode=mode, phase=phase))


def _export_url(course, stem, card):
    return '/_figure/quiz.apkg?' + urlencode(dict(course=course, stem=stem, id=card['id'],
                                                 source_sha=card['source_sha']))


def _position_text(answer, card):
    if isinstance(answer, list):
        x, y, width, height = media.crop_of(card, 'locate')
        return f'横向 {(answer[0]-x)/width:.0%}，纵向 {(answer[1]-y)/height:.0%}'
    return answer


def render(lib, params):
    course, stem = params.get('course'), params.get('stem')
    if not course and not stem:
        return _library(lib)
    root, source, pages = store.get_context(lib, course, stem)
    sha = source['sha256']
    if params.get('source_sha', sha) != sha:
        raise ValueError('课件版本已变化，请从现版课件重新打开')
    if not pages:
        return ui.page('原图识图', 'courses', '<h1>原图识图</h1><p>这份课件没有可用于识图的原始页图。</p>'
                       '<a href="/_figure">选择其他课件</a>')
    page = int(params.get('page') or next(iter(pages)))
    if page not in pages:
        page = next(iter(pages))
    model = dict(course=course, stem=stem, source_sha=sha, view=params.get('view','list'),
                 home=url(course,stem,page=page), reader=_reader(course,stem,sha,page))
    if model['view'] == 'create':
        model.update(initial_page=page, pages=[dict(n=n,url=_asset(course,source,p)) for n,p in pages.items()],
                     marks=_marks(root,course,stem,pages))
    elif model['view'] == 'list':
        cards = []
        for card in store.get_cards(lib,course,stem):
            common = dict(view='play', id=card['id'], source_sha=sha)
            ns = list(dict.fromkeys((card['name_page'],card['locate_page'])))
            cards.append(dict(id=card['id'], pages_text='第 '+'、'.join(map(str, ns))+' 页',
                name_url=url(course,stem,mode='name',**common), locate_url=url(course,stem,mode='locate',**common),
                export_url=_export_url(course,stem,card)))
        model.update(cards=cards, create_url=url(course,stem,view='create',page=page,source_sha=sha))
    elif model['view'] == 'play':
        mode = store._mode(params.get('mode'))
        card = store.get_card(lib,course,stem,params.get('id'),sha)
        history = store.attempts(lib,course,stem,card,mode)
        common = dict(view='play', id=card['id'], source_sha=sha)
        result = (dict(answer=_position_text(history[-1]['answer'],card), correct=history[-1]['correct'],
                  label=card['label'], feedback_url=_image_url(course,stem,card,mode,'feedback')) if history else None)
        model.update(id=card['id'], mode=mode, revision=len(history), result=result,
            history=[dict(e, answer=_position_text(e['answer'],card)) for e in history],
            other_url=url(course,stem,mode=('locate' if mode=='name' else 'name'),**common),
            reader=_reader(course,stem,sha,card[mode+'_page']), image_url=_image_url(course,stem,card,mode,'question'),
            export_url=_export_url(course,stem,card), prompt=card.get('locate_prompt') or f'请在原图中指出{card["label"]}。')
    return screen.render(model)


def act(lib, payload):
    course, stem = payload.get('course'), payload.get('stem')
    if payload.get('op') == 'create':
        card = store.create(lib, payload)
        return {'ok':True,'url':url(course,stem,view='play',mode='name',id=card['id'],source_sha=card['source_sha'])}
    if payload.get('op') != 'answer':
        raise ValueError('未知的识图操作')
    mode = store._mode(payload.get('mode'))
    card = store.get_card(lib,course,stem,payload.get('id'),payload.get('source_sha'))
    if mode == 'locate' and card.get('locate_crop'):
        x, y = store._coordinates(payload.get('answer'), 2)
        left, top, width, height = card['locate_crop']
        payload = dict(payload, answer=[round(left+x*width,6), round(top+y*height,6)])
    store.answer(lib,payload)
    return {'ok':True,'url':url(course,stem,view='play',mode=mode,id=card['id'],source_sha=card['source_sha'])}


def download(lib, params, export=False):
    course, stem, sha = (params.get(k) for k in ('course','stem','source_sha'))
    if not sha:
        raise ValueError('缺少课件版本，请从题目重新打开')
    card = store.get_card(lib,course,stem,params.get('id'),sha)
    context = store.get_context(lib,course,stem)
    if export:
        return media.anki_package(context,course,stem,card)
    mode, phase = store._mode(params.get('mode')), params.get('phase')
    if phase not in ('question','feedback'):
        raise ValueError('题图无效')
    point = None
    if phase == 'feedback':
        history = store.attempts(lib,course,stem,card,mode)
        if not history:
            raise ValueError('请先提交本方向的作答')
        if mode == 'locate':
            point = history[-1]['answer']
    return media.image_bytes(context,card,mode,phase,point)
