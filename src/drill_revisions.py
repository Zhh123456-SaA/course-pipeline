"""Chapter revision controls and read-only evidence from previous editions."""
from urllib.parse import urlencode

import exercises
import ui


def url(course, stem, number=None):
    params = {'course': course, 'stem': stem, 'versions': 'all' if number is None else str(number)}
    return '/_drill?' + urlencode(params)


def _verdict(value):
    return {True: '正确', False: '有误', None: '需对照原文'}.get(value, '需对照原文')


def comparisons(record):
    rows = []
    for change in record.get('grade_history', []):
        old = ' '.join(dict.fromkeys(filter(None, (change['old_answer'], change['old_reference']))))
        new = ' '.join(dict.fromkeys(filter(None, (change['new_answer'], change['new_reference']))))
        items = ''.join('<li>原答「' + ui.esc(row['text']) + '」 · 旧版 ' + _verdict(row['old_correct'])
                        + ' · 新版 ' + _verdict(row['new_correct']) + '</li>' for row in change['comparisons'])
        rows.append(f'<p>旧版依据　{ui.esc(old)}</p><p>新版依据　{ui.esc(new)}</p><ul>{items}</ul>')
    return '<section><h2>判分依据已修订</h2>' + ''.join(rows) + '</section>' if rows else ''


_UPDATE = """
<script>
(() => {
  const form = document.querySelector('#pack-update'), status = document.querySelector('#pack-status');
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const file = form.elements.file.files[0], button = form.querySelector('button');
    if (!file || button.disabled) return;
    button.disabled = true;
    try {
      if (file.size > 12*1024*1024) throw Error('题集文件超过 12 MB');
      const pack = JSON.parse((await file.text()).replace(/^\uFEFF/, ''));
      const payload = {course:form.dataset.course, stem:form.dataset.stem, expected:form.dataset.edition, pack};
      const response = await fetch('/api/drill-update', {method:'POST',
        headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
      const result = await response.json();
      if (!response.ok || !result.ok) throw Error(result.msg || '更新失败');
      if (result.changed) location.assign(form.dataset.back);
      else status.textContent = '这份文件与当前题库相同。';
    } catch(err) { status.textContent = '题库未更新。' + err.message; }
    finally { button.disabled = false; }
  });
})();
</script>"""


def panel(lib, course, stem, params, get_state, states, render_events):
    pack = exercises.load_pack(lib, course, stem)
    if not pack:
        raise ValueError('这份课件尚无题集')
    prior = exercises.prior_packs(lib, course, stem)
    back = '/_drill?' + urlencode({'course': course, 'stem': stem})
    heading = (f'<nav><a href="{ui.esc(back)}">返回本章练习</a></nav>'
               f'<h2>{ui.esc(pack["title"])} · 题库版本</h2>')
    selected = params.get('versions')
    if selected != 'all':
        if not selected.isascii() or not selected.isdecimal() or not 1 <= int(selected) <= len(prior):
            raise ValueError('找不到这个历史版本')
        index = int(selected) - 1
        old = prior[index]
        state = get_state(states, course, stem, old, prior[:index])
        rows = []
        for item in old['items']:
            qid = item['id']
            events = state['records'].get(qid, {}).get('events', [])
            retests = state['retests'].get(qid, {}).get('events', [])
            if events or retests:
                rows.append(f'<article><h3>{ui.esc(item["question"])}</h3>' + render_events(events)
                            + (f'<h3>该题的复测</h3>{render_events(retests)}' if retests else '') + '</article>')
        return (heading + f'<a href="{ui.esc(url(course, stem))}">返回版本清单</a>'
                f'<h2>第 {selected} 版作答记录</h2>' + (''.join(rows) or '<p>本版还没有作答记录。</p>'))
    edition = exercises.edition_key(pack, len(prior))
    download = '/_drill/pack.json?' + urlencode({'course': course, 'stem': stem})
    links = ''.join(f'<li><a href="{ui.esc(url(course, stem, i+1))}">第 {i+1} 版 · {ui.esc(v["title"])}</a></li>'
                    for i, v in reversed(list(enumerate(prior))))
    return (heading + f'<p>当前为第 {len(prior)+1} 版，共 {len(pack["items"])} 题。</p>'
            + ('<section><h2>往期作答</h2><ul>' + links + '</ul></section>' if links else '')
            + f'<section><h2>更新本章题库</h2><p><a href="{ui.esc(download)}" download="题集.json">下载当前题集</a></p>'
            '<p>选入修订后的同章 JSON 题集。相同题目继承作答，旧版记录可以随时回看。</p>'
            f'<form id="pack-update" data-course="{ui.esc(course)}" data-stem="{ui.esc(stem)}" '
            f'data-edition="{ui.esc(edition)}" data-back="{ui.esc(url(course, stem))}">'
            '<label>修订后的题集 <input required name="file" type="file" accept=".json,application/json"></label>'
            '<div class="drill-actions"><button class="btn">应用新版题集</button></div></form>'
            '<p id="pack-status" role="status"></p></section>' + _UPDATE)
