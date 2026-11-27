from datetime import datetime
from pathlib import Path
import json
from urllib.parse import urlencode

import exercises
import exercise_inputs
import reference_exercises
import exercise_versions
import delayed_drill
import drill_inheritance
import drill_revisions
import ledger
import selfstudy
import ui


_LOCK = exercises.LOCK
_EVENTS = {'hint': '提示', 'first': '首次作答', 'assisted': '提示后作答',
           'correction': '订正', 'reveal': '查看答案'}
_FEEDBACK = {'first', 'assisted', 'correction', 'reveal'}
_CSS = '''
.drill {max-width: 48rem; margin: auto; padding: clamp(.25rem, 2vw, 1.5rem); overflow-wrap: anywhere}
.drill h1{margin:0 0 1rem}.drill h2{font-size:1.25rem}.drill h3{color:var(--dim);font-size:.98rem}
.drill .drill-copy{line-height:1.7}.drill-actions{margin-top:1rem}.drill button{cursor:pointer}
.drill li{margin:.5rem 0}.drill a{overflow-wrap:anywhere}
.drill nav, .drill-actions {display: flex; flex-wrap: wrap; gap: .75rem; align-items: center}
.drill button, .drill nav a {min-height: 44px; padding: .5rem .8rem; box-sizing: border-box}
.drill textarea {display: block; width: 100%; box-sizing: border-box; margin: .4rem 0 1rem; font: inherit}
.drill fieldset {margin: 0 0 1rem; padding: .5rem .75rem}
.drill fieldset label {display: flex; align-items: center; gap: .6rem; min-height: 44px}
.drill-copy {white-space: pre-wrap}
.drill section {border: 1px solid var(--line);background:var(--card);border-radius: .65rem; padding: 1rem; margin: 1rem 0}
.drill :focus-visible {outline: 2px solid Highlight; outline-offset: 3px}
'''
_SCRIPT = '''
<script>
(() => {
  const form = document.getElementById('drill-form');
  const status = document.getElementById('drill-status');
  if (!form) return;
  let pending = false;
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (pending) return;
    const action = event.submitter?.value || 'answer';
    const data = new FormData(form);
    const payload = Object.fromEntries(data);
    payload.text = data.getAll('choice').join('') || (data.get('text') || '').trim();
    payload.action = action;
    if (action === 'answer' && !payload.text) {
      status.textContent = '请先填写或选择答案。';
      return;
    }
    delete payload.choice;
    pending = true;
    form.setAttribute('aria-busy', 'true');
    status.textContent = '正在保存…';
    try {
      const response = await fetch('/api/drill', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
      });
      const result = await response.json();
      if ((!response.ok || !result.ok) && result.stale) {
        status.textContent = '进度已更新。请刷新页面后继续。';
        return;
      }
      if (!response.ok || !result.ok || typeof result.url !== 'string') throw new Error(result.msg || '保存失败');
      window.location.assign(result.url);
    } catch (err) {
      status.textContent = '暂时未能确认保存。' + (err.message || '请重试。');
    } finally {
      pending = false;
      form.removeAttribute('aria-busy');
    }
  });
})();
</script>
'''


def _url(course='', stem='', qid='', origin=''):
    params = dict(course=course, stem=stem, qid=qid, origin=origin)
    query = urlencode({key: value for key, value in params.items() if value})
    return '/_drill' + ('?' + query if query else '')


def _esc(value):
    return ui.esc(str(value))


def _attr(value):
    return ui.esc(value)


def _link(url, label):
    return f'<a href="{_attr(url)}">{_esc(label)}</a>'


def _path(lib, course):
    return selfstudy.contained(selfstudy.course_dir(lib, course), '.ledger', 'drill.json')


def _versions(path):
    return ledger.load_json(path) if path.exists() else {}


def _blank(pack):
    return {
        'cursor': pack['items'][0]['id'] if pack['items'] else '',
        'finished': False, 'revision': 0, 'records': {}, 'retests': {},
    }


def _state(versions, course, stem, pack, prior=()):
    key = exercises.edition_key(pack, len(prior))
    if key not in versions:
        state = _blank(pack)
        if prior:
            lineage = [*prior, pack]
            for i in range(len(prior)-1, -1, -1):
                old_key = exercises.edition_key(lineage[i], i)
                if old_key in versions:
                    state = versions[old_key]
                    for old, current in zip(lineage[i:], lineage[i+1:]):
                        state = drill_inheritance.inherit(old, current, state, _correct)
                    break
        versions[key] = state
    versions[key]['edition'] = key
    return versions[key]


def progress(lib, course, stem, pack):
    with _LOCK:
        return _state(_versions(_path(lib, course)), course, stem, pack,
                      exercises.prior_packs(lib, course, stem))


def _target(state, pack, qid, origin, variant):
    ids = [item['id'] for item in pack['items']]
    if origin:
        if qid != origin or origin not in ids or variant is None or variant['id'] in ids:
            raise ValueError('重测题目无效')
        record = state['retests'].setdefault(origin, {'events': [], 'revision': 0})
        return variant, origin, record
    if variant is not None:
        raise ValueError('重测入口无效')
    qid = qid or state['cursor'] or (ids[0] if ids else '')
    for item in pack['items']:
        if item['id'] == qid:
            return item, qid, state['records'].setdefault(qid, {'events': []})
    raise ValueError('题目不存在')


def _revision(course, stem, pack, state, record, qid, origin, item):
    generation = record.get('revision', 0) if origin else state['revision']
    return json.dumps([state['edition'], qid, origin, item['id'], generation],
                      ensure_ascii=False, separators=(',', ':'))


def _events(record, origin, item):
    if origin:
        return [event for event in record['events'] if event.get('variant_id') == item['id']]
    return record['events']


def _unfinished(pack, state):
    records = state['records']
    return [item['id'] for item in pack['items']
            if not any(event['kind'] in _FEEDBACK
                       for event in records.get(item['id'], {}).get('events', ()))]


_correct = exercise_inputs.grade


def _hint(item):
    if exercise_inputs.parts(item)[1]:
        return '圈出题干中的限定词，再逐一判断选项是否满足这些条件。'
    return '先找出题干中的已知条件和要求，再写下能把它们联系起来的概念或步骤。'


def sheet_revision(state, qid):
    events = state['records'].get(qid, {}).get('events', [])
    return f'{state["edition"]}/{qid}/{len(events)}'


def sheet_items(pack):
    external = reference_exercises.is_pack(pack)
    return {item['id'] for item in pack['items']
            if not external or item['kind'] in reference_exercises.OBJECTIVE_KINDS}


def sheet_count(state, answerable):
    return sum(any(e['kind'] in ('first', 'assisted', 'correction') for e in rec['events'])
               for qid, rec in state['records'].items() if qid in answerable)


def _answer_result(url, state, qid, sheet, pack):
    result = {'ok': True, 'url': url}
    if sheet:
        events = state['records'][qid]['events']
        result.update(revision=sheet_revision(state, qid), generation=state['revision'],
                      answered=sheet_count(state, sheet_items(pack)), history=history_rows(events))
    return result


def act(lib, payload):
    course, stem, qid, origin, action, text = (
        payload.get(key, '') for key in ('course', 'stem', 'qid', 'origin', 'action', 'text'))
    if not all(isinstance(value, str) for value in (course, stem, qid, origin, action, text)):
        raise ValueError('提交格式无效')
    if not course or not stem or not qid or action not in {'hint', 'answer', 'reveal', 'next', 'preview'}:
        raise ValueError('练习操作无效')
    sheet = payload.get('surface') == 'sheet'
    if sheet and (origin or action not in ('answer', 'preview')):
        raise ValueError('题单操作无效')
    text = text.strip()
    if action == 'answer' and (not text or len(text) > 4000):
        raise ValueError('请填写答案，最多 4000 字')
    with _LOCK:
        pack = exercises.load_pack(lib, course, stem)
        if not pack:
            raise ValueError('这份课件尚无题集')
        path = _path(lib, course)
        versions = _versions(path)
        state = _state(versions, course, stem, pack, exercises.prior_packs(lib, course, stem))
        variant = delayed_drill.variant(pack, state, origin) if origin else None
        item, qid, record = _target(state, pack, qid, origin, variant)
        if action == 'answer':
            text = exercise_inputs.normalize(item, text)
            if sheet:
                labels = dict(exercise_inputs.parts(item)[1])
                if labels and not (set(text) <= labels.keys() and
                                   (item['kind'] in exercise_inputs.MULTIPLE or len(text) == 1)):
                    raise ValueError('请选择本题列出的选项')
        if action == 'preview':
            if origin or payload.get('version') != state['edition']:
                raise ValueError('题集已更新，请刷新后重试。')
            if not any(event['kind'] in _FEEDBACK for event in record['events']):
                record['events'].append({'kind': 'reveal', 'at': datetime.now().isoformat(timespec='seconds'),
                                         'text': '', 'correct': None})
                state['revision'] += 1
                ledger.atomic_write_json(str(path), versions)
            return _answer_result(_url(course, stem, qid), state, qid, sheet, pack)
        expected = sheet_revision(state, qid) if sheet else _revision(course, stem, pack, state, record, qid, origin, item)
        owner = record if origin else state
        if origin:
            track = record.setdefault('variants', {}).setdefault(item['id'], {})
        else:
            track = record
        request = [payload.get('revision'), action, text if action == 'answer' else '']
        previous = track.get('last_submission')
        if previous and previous['request'] == request:
            return _answer_result(previous['url'], state, qid, sheet, pack)
        if request[0] != expected:
            return {'ok': False, 'stale': True, 'url': _url(course, stem, qid, origin)}
        events = _events(record, origin, item)
        kinds = {event['kind'] for event in events}
        url = _url(course, stem, qid, origin)
        if action == 'next':
            if origin or not kinds.intersection(_FEEDBACK):
                raise ValueError('请先作答或查看答案')
            ids = [entry['id'] for entry in pack['items']]
            index = ids.index(qid) + 1
            pending = _unfinished(pack, state)
            state['cursor'] = ids[index] if index < len(ids) else next(iter(pending), '')
            state['finished'] = not state['cursor']
            url = _url(course, stem, state['cursor'])
        else:
            correct = None
            if action == 'answer':
                if kinds.intersection(_FEEDBACK):
                    kind = 'correction'
                else:
                    kind = 'assisted' if 'hint' in kinds else 'first'
                correct = _correct(item, text)
            elif action == 'hint':
                kind, text = 'hint', _hint(item)
            else:
                kind, text = 'reveal', ''
            if kind not in {'hint', 'reveal'} or kind not in kinds:
                event = {'kind': kind, 'at': datetime.now().isoformat(timespec='seconds'),
                         'text': text, 'correct': correct}
                if origin:
                    event['variant_id'] = item['id']
                record['events'].append(event)
            if not origin and not state['finished']:
                state['cursor'] = qid
        owner['revision'] = owner.get('revision', 0) + 1
        track['last_submission'] = {'request': request, 'url': url}
        path.parent.mkdir(parents=True, exist_ok=True)
        ledger.atomic_write_json(str(path), versions)
        return _answer_result(url, state, qid, sheet, pack)


def _listing(lib, course):
    root = Path(lib)
    courses = [course] if course else sorted(
        entry.name for entry in root.iterdir() if entry.is_dir() and not entry.is_symlink()
        and not entry.name.startswith(('.', '_')) and (entry / '.ledger' / 'exercises.json').is_file())
    groups = []
    for name in courses:
        try:
            directory = selfstudy.course_dir(lib, name)
            if not selfstudy.contained(root, directory):
                continue
            chapters = exercises.summary(lib, name)
        except (ValueError, FileNotFoundError):
            if course:
                raise
            continue
        links = []
        for stem, chapter in sorted(chapters.items(), key=lambda row: (not row[0].startswith('第'), row[0])):
            count = chapter['count']
            if count:
                retests = ''
                if _path(lib, name).is_file():
                    pack = exercises.load_pack(lib, name, stem)
                    state = progress(lib, name, stem, pack)
                    retests = delayed_drill.menu(name, stem, pack, state)
                    if retests:
                        retests = '<details><summary>查看本章复测安排</summary>' + retests + '</details>'
                links.append('<li>' + _link(_url(name, stem),
                                             f"{chapter['title']}（{count} 题）") + retests + '</li>')
        if links:
            groups.append(f'<section><h2>{_esc(name)}</h2><ul>{"".join(links)}</ul></section>')
    return ''.join(groups) or '<p>暂无可练习的章节。</p>'


def history_rows(events):
    rows = []
    for event in events:
        kind = event['kind']
        result = {True: '正确', False: '有误', None: '请对照答案'}[event['correct']] if kind in {'first', 'assisted', 'correction'} else ''
        rows.append(dict(kind=kind, label=(_EVENTS[kind]+' '+result).strip(),
                         text=event['text'], at=event['at'].replace('T',' ')))
    return rows


def history_list(rows):
    return ''.join(f'<li><time>{_esc(row["at"])}</time> {_esc(row["label"])}'
                   f'<div class="drill-copy">{_esc(row["text"])}</div></li>' for row in rows)


def _history(events):
    if not events:
        return ''
    return '<section><h2>本题记录</h2><ol>' + history_list(history_rows(events)) + '</ol></section>'


def _chapter(lib, course, stem, qid, origin):
    pack = exercises.load_pack(lib, course, stem)
    if not pack:
        raise ValueError('这份课件尚无题集')
    state = progress(lib, course, stem, pack)
    retest_menu = delayed_drill.menu(course, stem, pack, state) if not origin else ''
    variant = delayed_drill.variant(pack, state, origin) if origin else None
    nav = '<nav aria-label="练习导航">' + _link(_url(), '所有章节')
    if origin:
        nav += _link(_url(course, stem), '返回本章练习')
    nav += '</nav>'
    heading = nav + f'<h2>{_esc(pack["title"])}</h2>'
    if not origin:
        heading += _link(drill_revisions.url(course, stem), '题库版本与作答历史')
    pair = exercise_versions.match(lib, course, stem)
    if pair:
        heading += f'<p class="hint">{exercise_versions.DESCRIPTION}</p>'
    if not pack['items']:
        return heading + '<p>本章暂无题目。</p>' + retest_menu
    if state['finished'] and not qid and not origin:
        pending = _unfinished(pack, state)
        if pending:
            qid = pending[0]
        else:
            return heading + '<p>已逐题练习或查看答案。</p>' + _link(
                _url(course, stem, pack['items'][0]['id']), '回看题目') + retest_menu
    item, qid, record = _target(state, pack, qid, origin, variant)
    events = _events(record, origin, item)
    feedback = any(event['kind'] in _FEEDBACK for event in events)
    sources = ' '.join(_link(address, label) for address, label in exercises.page_links(
        course, stem, qid, item['pages'], pair, 'retest' if origin else 'practice'))
    prompt_text, control = exercise_inputs.question(item)
    prompt = f'<p class="drill-copy">{_esc(prompt_text)}</p>'
    if reference_exercises.is_pack(pack) and not origin:
        prompt += reference_exercises.citation(item)
    if item.get('curve') and origin:
        prompt += delayed_drill.chart(item['curve'])
    fields = dict(course=course, stem=stem, qid=qid, origin=origin,
                  revision=_revision(course, stem, pack, state, record, qid, origin, item))
    hidden = ''.join(f'<input type="hidden" name="{key}" value="{_attr(value)}">' for key, value in fields.items())
    position = next(i for i, entry in enumerate(pack['items'], 1) if entry['id'] == qid)
    heading += f'<h3>{_esc(item["section"])} · {_esc(item["kind"])} · {position} / {len(pack["items"])}</h3>'
    if origin:
        heading += '<p>延迟复测 · 变式题</p>'
    answer_label = '提交订正' if feedback else '提交答案'
    buttons = f'<button class="btn" type="submit" value="answer">{answer_label}</button>'
    if not feedback:
        if not any(event['kind'] == 'hint' for event in events):
            buttons += '<button type="submit" value="hint">获取提示</button>'
        buttons += '<button type="submit" value="reveal">查看答案</button>'
    elif not origin:
        last = pack['items'][-1]['id'] == qid
        next_label = ('继续未做题' if _unfinished(pack, state) else '结束本章') if last else '下一题'
        buttons += f'<button type="submit" value="next">{next_label}</button>'
    solution = ''
    if feedback:
        solution = f'<section><h2>参考答案</h2><p class="drill-copy">{_esc(item["answer"])}</p>'
        if item['reference']:
            solution += f'<p class="drill-copy">{_esc(item["reference"])}</p>'
        if reference_exercises.is_pack(pack) and not origin:
            solution += reference_exercises.citation(item, 'answer_origin')
        solution += '</section>'
    revisit = ''
    if not origin:
        links = ' '.join(_link(_url(course, stem, entry['id']), f'第 {index} 题')
                         for index, entry in enumerate(pack['items'], 1) if entry['id'] != qid)
        if links:
            revisit = f'<details><summary>跳转到其他题目</summary><nav aria-label="题目">{links}</nav></details>'
    return (heading + prompt + f'<nav aria-label="原文页码">{sources}</nav>'
            '<form id="drill-form" method="post" action="/api/drill">' + hidden + control
            + f'<div class="drill-actions">{buttons}</div></form><p id="drill-status" role="status"></p>'
            + solution + _history(events)
            + (drill_revisions.comparisons(record) if feedback and not origin else '')
            + revisit + retest_menu + _SCRIPT)


def render(lib, params: dict[str, str]):
    course, stem, qid, origin = (params.get(key, '') for key in ('course', 'stem', 'qid', 'origin'))
    if course and stem:
        with _LOCK:
            content = (drill_revisions.panel(lib, course, stem, params, _state, _versions(_path(lib, course)), _history)
                       if 'versions' in params else _chapter(lib, course, stem, qid, origin))
    else:
        content = '<p><a href="/_figure">原图识图</a></p>' + _listing(lib, course)
    return ui.page('随时练', 'courses', '<article class="drill"><h1>随时练</h1>' + content + '</article>', css=_CSS)
