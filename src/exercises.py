"""Course exercise packs: deterministic ledger import and read-only page links."""
from __future__ import annotations

import re
import threading
from urllib.parse import quote, urlencode

from ledger import atomic_write_json, dumps, load_json, sha256_bytes
import selfstudy
import ui
import exercise_marks
import exercise_versions
import reference_exercises

LOCK = threading.RLock()
ID = re.compile(r'[A-Za-z0-9_-]{1,64}\Z')


def pack_version(pack):
    return sha256_bytes(dumps(pack).encode('utf-8'))


def edition_key(pack, number):
    digest = pack_version(pack)
    return f'{digest}:{number}' if number else digest


def prior_packs(lib, course, stem):
    return _read(lib, course).get('revisions', {}).get(stem, [])


def publish_revision(lib, course, stem, pack, expected):
    """Keep prior packs and the new active pack in the same atomic ledger write."""
    selfstudy.component(stem)
    if not isinstance(expected, str) or not expected:
        raise ValueError('请刷新章节后再更新题库')
    with LOCK:
        data = _read(lib, course)
        active = data['sets'].get(stem)
        if active is None:
            raise ValueError('该章节还没有可更新的题集')
        _validate(lib, course, stem, pack)
        if (reference_exercises.is_pack(active) or reference_exercises.is_pack(pack)) and (
                active['question_source'] != pack['question_source']):
            raise ValueError('题库更新须沿用已核验的 PDF 版本')
        prior = data.setdefault('revisions', {}).setdefault(stem, [])
        current_key = edition_key(active, len(prior))
        if active == pack:
            if expected == current_key or (prior and expected == edition_key(prior[-1], len(prior)-1)):
                return {'ok': True, 'changed': False, 'edition': current_key}
        if expected != current_key:
            raise ValueError('题库已在其他页面更新，请刷新后核对当前版本')
        prior.append(active)
        data['sets'][stem] = pack
        atomic_write_json(_path(lib, course), data)
        return {'ok': True, 'changed': True, 'edition': edition_key(pack, len(prior))}


def url(course, stem, focus=''):
    selfstudy.component(course)
    selfstudy.component(stem)
    base = '/_exercises/' + quote(course, safe='') + '/' + quote(stem, safe='')
    if focus and ID.fullmatch(focus):
        return base + '?' + urlencode({'focus': focus}) + '#q' + focus
    return base


def _path(lib, course):
    return str(selfstudy.contained(selfstudy.course_dir(lib, course), '.ledger', 'exercises.json'))


def _read(lib, course):
    data = load_json(_path(lib, course), {'version': 1, 'sets': {}})
    if not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != 1 or not isinstance(data.get('sets'), dict):
        raise ValueError('习题记录损坏，请核对原导入材料')
    return data


def _validate(lib, course, stem, pack):
    if not isinstance(pack, dict) or type(pack.get('version')) is not int or pack['version'] != 1 or pack.get('stem') != stem:
        raise ValueError('习题格式或所属课件不符')
    root, rec, pages = selfstudy.source(lib, course, stem)
    digest = pack.get('source_sha256')
    if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest) or digest != rec.get('sha256'):
        raise ValueError('课件版本已改变，请重新核对习题页码')
    for field in ('title', 'provenance'):
        if not isinstance(pack.get(field), str) or not 1 <= len(pack[field]) <= 2000:
            raise ValueError('习题标题或来源说明缺失')
    question_source = pack.get('question_source')
    if (not isinstance(question_source, dict) or not isinstance(question_source.get('stem'), str)
            or not isinstance(question_source.get('sha256'), str)
            or not re.fullmatch('[a-f0-9]{64}', question_source['sha256'])):
        raise ValueError('缺少习题原件标识')
    external = reference_exercises.is_pack(pack)
    if external:
        reference_exercises.validate_sources(question_source)
        source_ok = True
    else:
        manifest = load_json(str(selfstudy.contained(root, '.ledger', 'source.json')), {})
        qrec = manifest.get('sources', {}).get(question_source.get('stem'))
        source_ok = qrec and qrec.get('sha256') == question_source.get('sha256')
    if not source_ok:
        raise ValueError('习题原件版本不符')
    items = pack.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 2000:
        raise ValueError('习题列表为空或超出范围')
    valid_pages = {p['no'] for p in pages.get('pages', []) if isinstance(p, dict) and type(p.get('no')) is int}
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('题目格式不正确')
        qid = item.get('id')
        if not isinstance(qid, str) or not ID.fullmatch(qid) or qid in seen:
            raise ValueError('题号缺失、重复或不安全')
        seen.add(qid)
        for field in ('section', 'kind', 'question', 'answer'):
            value = item.get(field)
            limit = 20000 if field in ('question', 'answer') else 100
            if not isinstance(value, str) or not 1 <= len(value) <= limit:
                raise ValueError('题目内容缺失或过长')
        if not isinstance(item.get('reference', ''), str) or len(item.get('reference', '')) > 20000:
            raise ValueError('原参考答案格式不正确')
        if type(item.get('number')) is not int or item['number'] < 1:
            raise ValueError('题目序号不正确')
        refs = item.get('pages')
        if not isinstance(refs, list) or not refs or any(type(p) is not int or p not in valid_pages or p < 1 for p in refs):
            raise ValueError('题目引用的课件页不存在')
        if len(refs) != len(set(refs)):
            raise ValueError('题目页码重复')
        if external:
            reference_exercises.validate_item(question_source, item)
    return pack


def import_packs(lib, course, packs, *, source_paths=None, check_only=False, append_only=False):
    """Validate the entire course batch before writing a single ledger update."""
    proposed = {}
    for pack in packs:
        stem = pack.get('stem') if isinstance(pack, dict) else ''
        _validate(lib, course, stem, pack)
        if stem in proposed:
            raise ValueError('导入中含有重复课件')
        proposed[stem] = pack
    reference_exercises.verify_files(proposed.values(), source_paths)
    with LOCK:
        data = _read(lib, course)
        changes = {}
        previous_packs = {}
        for stem, pack in proposed.items():
            previous = data['sets'].get(stem)
            if previous is not None and previous != pack:
                if not append_only:
                    raise ValueError(f'该课件已有不同题集，请先核对版本：{stem}')
                reference_exercises.validate_append(previous, pack)
                previous_packs[stem] = previous
            changed = previous != pack
            changes[stem] = {'count': len(pack['items']), 'changed': changed}
        if not check_only and any(entry['changed'] for entry in changes.values()):
            if previous_packs:
                revisions = data.setdefault('revisions', {})
                for stem, previous in previous_packs.items():
                    revisions.setdefault(stem, []).append(previous)
            data['sets'].update(proposed)
            atomic_write_json(_path(lib, course), data)
        return changes


def import_pack(lib, course, pack):
    return next(iter(import_packs(lib, course, [pack]).values()))


def load_pack(lib, course, stem):
    selfstudy.component(stem)
    pack = _read(lib, course)['sets'].get(stem)
    return _validate(lib, course, stem, pack) if pack is not None else None


def summary(lib, course):
    try:
        data = _read(lib, course)
    except (ValueError, OSError):
        return {}
    result = {}
    for stem in data['sets']:
        try:
            pack = load_pack(lib, course, stem)
            result[stem] = {'title': pack['title'], 'count': len(pack['items']), 'url': url(course, stem)}
            if reference_exercises.is_pack(pack):
                result[stem]['reference'] = True
        except (ValueError, OSError, TypeError, KeyError):
            continue
    return result


def reader_nav(lib, course, stem, exercise='', drill_mode='', exercise_from=''):
    pair = exercise_versions.match(lib, course, stem)
    original = (pair.original if pair and stem == pair.current and exercise_from == pair.original
                else stem)
    try:
        pack = load_pack(lib, course, original)
        if pack is None and original == stem and pair and stem == pair.current:
            original = pair.original
            pack = load_pack(lib, course, original)
    except (ValueError, OSError, TypeError, KeyError):
        return ''
    if not pack:
        return ''
    label = '配套习题（题库原属 V3）' if original != stem else '配套习题'
    out = '<a class="exercise-entry" href="%s">%s · %d题</a>' % (
        ui.esc(url(course, original)), label, len(pack['items']))
    if any(q['id'] == exercise for q in pack['items']):
        target = url(course, original, exercise)
        if drill_mode in ('practice','retest'):
            target = '/_drill?' + urlencode({'course':course,'stem':original,'qid':exercise,
                                               'origin':exercise if drill_mode=='retest' else ''})
        out += '<a class="exercise-return" href="%s">返回本题</a>' % ui.esc(target)
    return out


def page_links(course, stem, question, pages, pair=None, drill_mode=''):
    params = {'exercise': question}
    if drill_mode:
        params['drill'] = drill_mode
    original = selfstudy.reader_url(course, stem) + '?' + urlencode(params)
    for page in dict.fromkeys(pages):
        label = f'原文第 {page} 页' if drill_mode else f'P{page}'
        if course == exercise_versions.SUBJECT and stem == exercise_versions.V3:
            label = 'V3 ' + label
        yield f'{original}#p{page}', label
        related = pair.related_reader(course, page, question, drill_mode) if pair else None
        if related:
            address, mapped = related
            yield address, f'V4 第 {mapped} 页'


CSS = '''
.exercise-form{display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin:22px 0}
.exercise-form label{display:grid;gap:6px;min-width:0;flex:1 1 160px}
.exercise-form select,.exercise-form input{width:100%;min-width:0;padding:10px;background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:8px;font:inherit}
.exercise-row{padding:24px 0;border-top:1px solid var(--line);scroll-margin-top:90px;min-width:0}
.exercise-meta{color:var(--dim);font-size:14px}.exercise-stem{font-size:17px;line-height:1.9}
.exercise-text{white-space:pre-wrap;overflow-wrap:anywhere}.exercise-links{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;margin:12px 0}
.exercise-links a{padding:5px 10px;border:1px solid var(--line);border-radius:7px;line-height:1.8}
.exercise-answer{margin:16px 0}.exercise-answer>summary{cursor:pointer;color:var(--acc);font-weight:650;padding:8px 0}
.exercise-reference{color:var(--dim);font-size:14px;padding-left:12px;border-left:2px solid var(--line)}
.exercise-reference summary{cursor:pointer;padding:8px 0}.exercise-form button{align-self:end}
.exercise-provenance summary{cursor:pointer;width:fit-content;padding:3px 0}
.exercise-provenance p{margin:4px 0 12px}
.exercise-citation{margin:4px 0;overflow-wrap:anywhere}
@media(max-width:520px){.exercise-row{padding:20px 0}.exercise-form label{flex-basis:140px}.exercise-stem{font-size:16px}}
'''


def render_page(lib, course, stem, *, section='', kind='', query='', focus='', review=''):
    import drill
    import exercise_sheet
    with LOCK:
        pack = load_pack(lib, course, stem)
        if not pack:
            raise ValueError('这份课件尚未导入配套习题')
        state = drill.progress(lib, course, stem, pack)
    _root, record, _pages = selfstudy.source(lib, course, stem)
    pair = exercise_versions.match(lib, course, stem)
    base = url(course, stem)
    items = pack['items']
    external = reference_exercises.is_pack(pack)
    answerable = drill.sheet_items(pack)
    marks = exercise_marks.load(lib, course, stem)
    review = review if review in ('passed', 'unfamiliar', 'unmarked') else ''
    focus = focus if any(q['id'] == focus for q in items) else ''
    terms = query.casefold().split()
    rows = [q for q in items if (q['id'] == focus if focus else
        (not review or marks.get(q['id'], 'unmarked') == review) and
        (not section or q['section'] == section) and (not kind or q['kind'] == kind) and
        all(t in ('\n'.join([q['question'], q['answer'], q.get('reference', '')])).casefold() for t in terms))]
    quote_course = '/_c/' + quote(course, safe='') + '/' + quote(record.get('group') or course, safe='')
    body = ['<div class="crumbline"><a href="/">书架</a> / <a href="%s">%s</a> / 配套习题</div>' % (quote_course, ui.esc(record.get('group') or course)),
        '<h1>%s</h1>' % ui.esc(pack['title']),
        (f'<p class="lead" id="sheet-progress" data-generation="{state["revision"]}">'
         f'{"客观题" if external else ""}已作答 <strong>{drill.sheet_count(state, answerable)}</strong> / {len(answerable)} 题</p>'
         if answerable else ''),
        '<noscript><style>.exercise-row:has(.sheet-form[data-feedback="0"]) .exercise-answer{display:none}</style></noscript>',
        f'<p>{exercise_versions.DESCRIPTION}</p>' if pair else '',
        '<details class="hint exercise-provenance"><summary>题库来源与说明</summary><p>%s</p></details>' % ui.esc(pack['provenance']),
        '<div class="actions"><a class="btn ghost" href="%s">打开课件</a><a class="btn ghost" href="%s">返回课程</a></div>' % (selfstudy.reader_url(course, stem), quote_course),
        exercise_marks.bar(base, course, stem, review, marks, items, {'section':section, 'kind':kind, 'q':query}),
        '<form class="exercise-form" method="get" action="%s">' % ui.esc(base)]
    if review:
        body.append('<input type="hidden" name="review" value="%s">' % ui.esc(review))
    for name, label, current in [('section', '章节', section), ('kind', '题型', kind)]:
        values = list(dict.fromkeys(q[name] for q in items))
        body.append('<label>%s<select name="%s"><option value="">全部</option>' % (label, name))
        body.extend('<option value="%s"%s>%s</option>' % (ui.esc(v), ' selected' if v == current else '', ui.esc(v)) for v in values)
        body.append('</select></label>')
    body += ['<label>搜索题目或解析<input type="search" name="q" value="%s"></label>' % ui.esc(query),
        '<button class="btn" type="submit">筛选</button>' +
        ('<a class="btn ghost" href="%s">清除筛选</a>' % ui.esc(base) if any((review, section, kind, query, focus)) else '') + '</form>',
        '<p class="hint exercise-count">当前 %d / %d 题%s</p>' % (len(rows), len(items), ' · 正在返回原题' if focus else '')]
    if not rows:
        body.append('<p class="empty">没有匹配的题目，请调整筛选条件或返回全部题目。</p>')
    for q in rows:
        solution_only = q['id'] not in answerable
        text, answer_form = (q['question'], '') if solution_only else exercise_sheet.row(course, stem, q, state)
        body += ['<article class="exercise-row" id="q%s"><div class="exercise-meta">%s · %s %d</div><p class="exercise-stem exercise-text">%s</p>' % (q['id'], ui.esc(q['section']), ui.esc(q['kind']), q['number'], ui.esc(text)),
            answer_form,
            '<div class="exercise-links"><span>回看课件</span>']
        for link, label in page_links(course, stem, q['id'], q['pages'], pair):
            body.append('<a class="exercise-page" href="%s">%s</a>' % (ui.esc(link), ui.esc(label)))
        practice_link = '/_drill?' + urlencode({'course':course, 'stem':stem, 'qid':q['id']})
        if not solution_only:
            body.append('<a class="exercise-practice" href="%s">练本题</a>' % ui.esc(practice_link))
        body.append('</div>')
        if external:
            body.append(reference_exercises.citation(q))
        body.append('<details class="exercise-answer"><summary>查看答案与详解</summary>'
                    '<p class="exercise-text">%s</p>' % ui.esc(q['answer']))
        if q.get('reference') or not external:
            body.append('<details class="exercise-reference"><summary>对照原参考答案（可能有误，请结合详解核对）</summary>'
                        '<p class="exercise-text">%s</p></details>' % ui.esc(q.get('reference', '')))
        if external:
            body.append(reference_exercises.citation(q, 'answer_origin'))
        body += ['</details>', exercise_marks.row(q['id'], marks.get(q['id'], '')), '</article>']
    body.append(exercise_sheet.SCRIPT + exercise_marks.SCRIPT)
    return ui.page(pack['title'], 'courses', ''.join(body), css=CSS + exercise_marks.CSS + exercise_sheet.CSS, crumb=pack['title'])
