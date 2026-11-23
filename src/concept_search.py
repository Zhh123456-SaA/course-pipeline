import re
import unicodedata
from pathlib import Path
from urllib.parse import quote, urlencode

import conversations
import exercises
import ledger
import selfstudy
import study
from ui import esc


_LIMIT = 12
_FRAP = (
    'frap', 'fluorescence recovery after photobleaching',
    '荧光漂白后恢复', '光漂白后荧光恢复', '荧光光漂白恢复',
    '荧光漂白恢复', '光漂白荧光恢复', '荧光漂白后荧光恢复',
    '荧光光漂白后恢复', '荧光光漂白后荧光恢复', '光漂白恢复', '荧光漂白自恢复',
)
_FRAP_PATTERN = re.compile(r'(?<![a-z0-9_])frap(?![a-z0-9_])')


def _normalize(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def _has_frap(text):
    return bool(_FRAP_PATTERN.search(text)) or any(alias in text for alias in _FRAP[1:])


def _match(query, text):
    if not isinstance(text, str):
        return False
    text = _normalize(text)
    if query in _FRAP:
        return _has_frap(text)
    if query.isascii():
        return bool(re.search(r'(?<![a-z0-9_])' + re.escape(query) + r'(?![a-z0-9_])', text))
    return query in text


def _records(value):
    if isinstance(value, list):
        return (record for record in value if isinstance(record, dict))
    return ()


def _load(root, path):
    try:
        safe = selfstudy.contained(root, path)
        return ledger.load_json(safe)
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _component(value):
    try:
        selfstudy.component(value)
        return True
    except ValueError:
        return False


def _page(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 9:
        value = int(value)
    return value if type(value) is int and value > 0 else 0


def _snippet(value, query):
    text = ' '.join(value.split())
    folded = text.casefold()
    needles = (query,) + _FRAP if query in _FRAP else (query,)
    positions = [folded.find(needle) for needle in needles]
    start = max(0, min((pos for pos in positions if pos >= 0), default=0) - 45)
    end = start + 180
    return ('…' if start else '') + text[start:end] + ('…' if end < len(text) else '')


def _section(title, rows):
    if not rows:
        return ''
    items = []
    for href, label, context in rows:
        items.append(
            '<li style="overflow-wrap:anywhere">'
            f'<a href="{esc(href)}">{esc(label)}</a>'
            f'<div class="hint">{esc(context)}</div></li>'
        )
    count = f'前 {_LIMIT} 条' if len(rows) == _LIMIT else f'{len(rows)} 条'
    return (f'<section class="concept-section"><h2>{esc(title)} <small>{count}</small></h2>'
            f'<ul>{"".join(items)}</ul></section>')


def render(lib, query):
    if not isinstance(query, str) or len(query) > 200:
        return '<p class="hint">请输入 200 字以内的搜索词。</p>'
    query = _normalize(query)
    if not query:
        return ''

    root = Path(lib).resolve()
    try:
        directories = sorted(root.iterdir(), key=lambda path: path.name.casefold())
    except OSError:
        directories = []

    courses_by_stem = {}
    direct_pages = {}
    evidence_pages = {}
    questions = []
    for directory in directories:
        course = directory.name
        if (
            not _component(course) or directory.is_symlink() or not directory.is_dir()
            or not (directory / '.ledger' / 'source.json').is_file()
        ):
            continue
        manifest = _load(directory, directory / '.ledger' / 'source.json')
        sources = manifest.get('sources') if isinstance(manifest, dict) else None
        sources = sources if isinstance(sources, dict) else {}
        for stem in sorted(sources):
            if not _component(stem):
                continue
            courses_by_stem.setdefault(stem, []).append(course)
            if len(direct_pages) >= _LIMIT:
                continue
            index = _load(directory, directory / '.ledger' / 'pages' / (stem + '.json'))
            pages = index.get('pages') if isinstance(index, dict) else index
            for record in _records(pages):
                number = _page(record.get('no'))
                text = record.get('text')
                if number and _match(query, text):
                    direct_pages.setdefault((course, stem, number), _snippet(text, query))
                    if len(direct_pages) >= _LIMIT:
                        break

        if len(questions) >= _LIMIT and len(evidence_pages) >= _LIMIT:
            continue
        try:
            packs = exercises._read(lib, course)['sets']
        except (OSError, ValueError):
            continue
        if not isinstance(packs, dict):
            continue
        for stem in sorted(packs):
            if not _component(stem):
                continue
            try:
                pack = exercises.load_pack(lib, course, stem)
                items = (pack or {}).get('items', [])
            except (OSError, ValueError, TypeError, KeyError):
                continue
            for item in _records(items):
                question = item.get('question')
                if not isinstance(question, str) or not question.strip():
                    continue
                if not any(_match(query, item.get(field)) for field in ('question', 'answer', 'reference')):
                    continue
                if len(questions) < _LIMIT:
                    focus = item.get('id')
                    href = exercises.url(course, stem, focus if isinstance(focus, str) else '')
                    questions.append((href, _snippet(question, query), f'{course} · {stem}'))
                pages = item.get('pages')
                if stem not in sources or not isinstance(pages, list):
                    continue
                for value in pages:
                    if len(evidence_pages) >= _LIMIT:
                        break
                    number = _page(value)
                    if number:
                        evidence_pages.setdefault((course, stem, number), '由匹配的章节题目关联')
            if len(questions) >= _LIMIT and len(evidence_pages) >= _LIMIT:
                break

    page_rows = []
    ranked = sorted(direct_pages, key=lambda key: key not in evidence_pages)
    ranked.extend(key for key in evidence_pages if key not in direct_pages)
    for course, stem, number in ranked[:_LIMIT]:
        key = (course, stem, number)
        context = direct_pages.get(key) or evidence_pages.get(key, '')
        href = conversations.reader_link(course, stem, page=number)
        page_rows.append((href, f'{course} · {stem} · 第 {number} 页', context))

    personal = []
    try:
        threads = study.threads_of(lib)
    except (OSError, ValueError):
        threads = []
    for thread in _records(threads):
        lesson, tid = thread.get('lesson'), thread.get('tid')
        if not isinstance(lesson, str) or not isinstance(tid, str) or not lesson or not tid:
            continue
        try:
            stem = study.stem_of(lesson)
        except (ValueError, KeyError):
            continue
        if not _component(stem):
            continue
        courses = courses_by_stem.get(stem, [])
        course = lesson.split(':', 1)[0]
        topic = lesson.endswith(':topic') and tid.startswith('tutor-') and _component(course)
        if not topic and course not in courses:
            course = courses[0] if len(courses) == 1 else None
        if course is None:
            continue
        for turn in _records(thread.get('turns')):
            question = turn.get('q')
            if _match(query, question):
                href = conversations.reader_link(course, stem, lesson, tid, _page(thread.get('page')))
                if topic:
                    href = '/_t/' + quote(course, safe='') + '/' + quote(stem, safe='')
                    href += '?' + urlencode({'thread': tid}) + '#teaching'
                personal.append((href, _snippet(question, query), f'{course} · {stem}'))
                if len(personal) >= _LIMIT:
                    break
        if len(personal) >= _LIMIT:
            break

    return (
        _section('原文页', page_rows)
        + _section('章节题目', questions)
        + _section('我的提问', personal)
    ) or '<p class="hint">未找到匹配的原文、题目或提问。</p>'
