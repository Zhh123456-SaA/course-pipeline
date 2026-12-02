"""只读对话检索：账本现读，回到原 lesson/tid，不建第二份历史。

2026-10-19 书架式改造（判据 ../../.ai-memory/frontend-bookshelf-req.md §4）：
对话**按课件管理** —— 搜索结果多一层「课件」筛选，每条结果显示所属课件；
真源仍然只有 `study.json` 的 `ladder`，页面不另存一份对话。
"""
from __future__ import annotations

from urllib.parse import urlencode, quote

import selfstudy
import study
import ui

PAGE_SIZE = 30


def time_key(value: str) -> str:
    return str(value or '').replace('T', ' ')


def reader_link(course: str, stem: str, lesson: str = '', tid: str = '', page: int = 0) -> str:
    params = {}
    if lesson:
        params['lesson'] = lesson
    if tid:
        params['thread'] = tid
    url = selfstudy.reader_url(course, stem)
    if params:
        url += '?' + urlencode(params)
    return url + (f'#p{int(page)}' if page else '')


def history_link(course: str = '', stem: str = '') -> str:
    params = {}
    if course:
        params['course'] = course
    if stem:
        params['stem'] = stem
    return '/_threads' + ('?' + urlencode(params) if params else '')


def _preview(thread: dict, terms: list[str]) -> str:
    texts = [thread.get('title') or '']
    for turn in thread.get('turns') or []:
        texts.extend(str(turn.get(k) or '') for k in ('q', 'a', 'sel'))
    text = next((t for t in texts if any(s in t.casefold() for s in terms)), '') if terms else ''
    text = text or next((t for t in reversed(texts) if t.strip()), '')
    start = max(0, min((text.casefold().find(t) for t in terms if t in text.casefold()), default=0) - 35)
    return ('…' if start else '') + text[start:start + 180] + ('…' if len(text) > start + 180 else '')


def collect(library_root: str, query: str = '', course: str = '',
            stem: str = '') -> list[dict]:
    terms = query.casefold().split()
    out = []
    for thread in study.threads_of(library_root):
        lesson = thread.get('lesson') or ''
        name = lesson.split(':')[0]
        if course and name != course:
            continue
        one_stem = study.stem_of(lesson)
        if stem and one_stem != stem:
            continue
        texts = [thread.get('title') or '', name, one_stem]
        for turn in thread.get('turns') or []:
            texts.extend(str(turn.get(k) or '') for k in ('q', 'a', 'sel'))
        haystack = '\n'.join(texts).casefold()
        if not all(term in haystack for term in terms):
            continue
        url = ''
        try:
            _root, _rec, data = selfstudy.source(library_root, name, one_stem)
            if any(p['no'] == thread.get('page') for p in data['pages']):
                url = reader_link(name, one_stem, lesson, thread['tid'], thread['page'])
        except (ValueError, OSError, KeyError):
            pass  # 原件暂缺，仍可在记录页读完整历史。
        if not url and lesson.endswith(':aidd:pack'):
            import aidd_catalog
            url = aidd_catalog.return_link(name, one_stem, thread['page'], thread['tid'])
        if not url and lesson.endswith(':topic') and thread['tid'].startswith('tutor-'):
            url = '/_t/' + quote(name, safe='') + '/' + quote(one_stem, safe='')
            url += '?' + urlencode({'thread': thread['tid']}) + '#teaching'
        out.append(dict(thread, course=name, stem=one_stem, url=url,
                        preview=_preview(thread, terms)))
    out.sort(key=lambda t: (time_key(t.get('at_end')), time_key(t.get('at')),
                            t['lesson'], t['tid']), reverse=True)
    return out


def _courseware_options(rows: list[dict], course: str, stem: str) -> str:
    pairs = sorted({(t['lesson'].split(':')[0], study.stem_of(t.get('lesson') or ''))
                    for t in rows}, key=lambda x: (x[0], x[1]))
    options = ['<option value="">全部课件</option>']
    for name, one_stem in pairs:
        if course and name != course:
            continue
        options.append('<option value="%s"%s>%s · %s</option>'
                       % (ui.esc(one_stem), ' selected' if one_stem == stem else '',
                          ui.esc(name), ui.esc(one_stem)))
    return ''.join(options)


def render_page(library_root: str, query: str = '', course: str = '',
                stem: str = '', page: int = 1) -> str:
    rows = collect(library_root, query, course, stem)
    all_threads = study.threads_of(library_root)
    courses = sorted({t['lesson'].split(':')[0] for t in all_threads})
    pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(1, min(int(page), pages))
    options = ['<option value="">全部课程</option>']
    for name in sorted(set(courses + ([course] if course else []))):
        options.append('<option value="%s"%s>%s</option>' % (
            ui.esc(name), ' selected' if name == course else '', ui.esc(name)))
    body = ['<div class="pagehead"><span class="kicker">按课件管理</span>',
            '<h1>对话记录</h1><p class="lead">按问题或回答里的词查找，'
            '回到当时的课件接着聊。每条记录都标了它属于哪份课件。</p>',
            '<form action="/_threads" method="get" role="search" class="history-search">',
            '<label>课程<select name="course">' + ''.join(options) + '</select></label>',
            '<label>课件<select name="stem">'
            + _courseware_options(all_threads, course, stem) + '</select></label>',
            '<label>问题或回答<input type="search" name="q" aria-label="搜索对话记录" '
            'placeholder="例如：脂筏、连续性方程" value="%s"></label>' % ui.esc(query),
            '<button class="btn" type="submit">查找</button>',
            '<a class="btn ghost" href="/_threads">清除筛选</a></form>',
            '<p class="hint">找到 %d 段对话 · 最近交谈在前 · 第 %d / %d 页'
            '%s</p>' % (len(rows), page, pages,
                        " · 课件：%s" % ui.esc(stem) if stem else "")]
    if not rows:
        body.append('<div class="card"><h2>没有找到匹配的对话</h2>'
                    '<p>换一个问题或回答中的词，或清除筛选查看全部记录。</p></div>')
    for row in rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]:
        body.append('<article class="thread conversation-result">'
                    '<div class="th"><b>%s</b><span>·</span><span>%s</span>'
                    '<span>·</span><span>第 %d 页</span><span>·</span>'
                    '<span>%s</span></div>'
                    '<div class="q">%s</div><p class="hint">%d 轮</p>'
                    '<p class="preview">%s</p>' % (
                        ui.esc(row.get('course')), ui.esc(row.get('stem')),
                        int(row.get('page') or 0),
                        ui.esc(row.get('at_end') or row.get('at')),
                        ui.esc(row.get('title') or '未命名对话'), row['n'],
                        ui.esc(row['preview'])))
        if row['url']:
            body.append('<p><a class="btn" href="%s">回到课件接着聊 →</a></p>'
                        % ui.esc(row['url']))
        else:
            body.append('<p class="hint">原课件暂不可打开，仍可在下面查看历史。</p>')
        body.append('<details><summary>展开原对话（%d 轮）</summary>' % row['n'])
        for turn in row['turns']:
            body.append('<div class="history-turn"><b>我问</b><div>%s</div>'
                        '<b>AI</b><div>%s</div></div>'
                        % (ui.esc(turn['q']), ui.esc(turn['a'])))
        body.append('</details></article>')
    if pages > 1:
        body.append('<div class="actions">')
        for number, label in [(page - 1, '上一页'), (page + 1, '下一页')]:
            if 1 <= number <= pages:
                url = '/_threads?' + urlencode({'course': course, 'stem': stem,
                                                'q': query, 'page': number})
                body.append('<a class="btn ghost" href="%s">%s</a>'
                            % (ui.esc(url), label))
        body.append('</div>')
    css = '''.history-search{display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin:20px 0}
.history-search label{display:grid;gap:5px;min-width:160px}
.history-search input,.history-search select{max-width:100%;padding:9px;
  border:1px solid var(--line2);border-radius:9px;background:var(--card);color:var(--fg)}
.conversation-result{margin:14px 0;overflow-wrap:anywhere}
.conversation-result .q{font-size:17px;margin:7px 0 3px}
.preview,.history-turn div{white-space:pre-wrap;overflow-wrap:anywhere}
.history-turn{border-top:1px solid var(--line);margin-top:12px;padding-top:12px}
.history-turn b{display:block;color:var(--dim);margin:8px 0 3px}
@media(max-width:600px){.history-search label{width:100%;min-width:0}}'''
    return ui.page('对话记录', 'threads', ''.join(body), crumb='对话记录', css=css)
