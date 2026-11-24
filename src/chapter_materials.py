"""Curated chapter links to existing lecture and study materials."""
from urllib.parse import urlencode

import selfstudy
import ui
import video_materials


SUBJECT = '生物'
COURSE = '细胞生物学导论'
UPPER = '第10章_细胞分裂与细胞周期_(上)'
LOWER = '第10章_细胞分裂与细胞周期（下）'
TITLES = {
    UPPER: '第 10 章 细胞分裂与细胞周期（上）',
    LOWER: '第 10 章 细胞分裂与细胞周期（下）',
}
_FILES = {
    'cell-cycle-illustrated': (
        '初学图文讲义', '第10章_细胞分裂与细胞周期（上）.pdf', 'application/pdf'),
    'cell-cycle-rewrite': (
        '第10章重写版', '第10章_细胞分裂与细胞周期（上）_重写版.pdf', 'application/pdf'),
    'cell-cycle-questions': (
        '初学图文讲义', '第03至10章_课件与原题核对册.html', 'text/html; charset=utf-8'),
}
_WORKBOOK_POLICY = (
    "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'"
)


def file_url(key, fragment=''):
    return '/_chapter-material?' + urlencode({'id': key}) + fragment


def _file(lib, key):
    folder, filename, mime = _FILES[key]
    root = selfstudy.course_dir(lib, SUBJECT)
    path = selfstudy.contained(root, folder, filename)
    if not path.is_file():
        raise FileNotFoundError(filename)
    return path, mime


def route(handler, key):
    try:
        path, mime = _file(handler.library_root, key)
    except (KeyError, OSError, ValueError):
        return handler._json({'ok': False, 'msg': '找不到这份章节资料'}, 404)
    headers = {'Content-Security-Policy': _WORKBOOK_POLICY} if path.suffix == '.html' else None
    return video_materials.send_file(handler, path, mime, extra_headers=headers)


def links(lib, subject, stem, sources):
    if subject != SUBJECT or stem not in (UPPER, LOWER):
        return []
    import handouts_ui
    result = []
    for other, label in [(UPPER, '老师课件（上）'), (LOWER, '老师课件（下）')]:
        if other != stem and other in sources:
            result.append((label, selfstudy.reader_url(subject, other), '课堂原页'))
    materials = (
        ('cell-cycle-illustrated', '初学图解（上）', '从结构、分裂步骤到染色体计数', ''),
        ('cell-cycle-rewrite', '第 10 章重写版（上）', '按分裂中的关键环节重新组织', ''),
        ('cell-cycle-questions', '第 10 章复习题', '本章 77 道原题和讲义回读位置', '#bank10'),
    )
    for key, label, detail, fragment in materials:
        try:
            _file(lib, key)
        except (OSError, ValueError):
            continue
        result.append((label, file_url(key, fragment), detail))
    if any(row['subject'] == subject and row['course'] == COURSE
           for row in handouts_ui.list_handouts(lib)):
        result.append(('细胞生物学复习讲义', handouts_ui.url(subject, COURSE), '全课程的错题与提问汇总'))
    return result


def render(items):
    if not items:
        return ''
    rows = ''.join(f'<li><a href="{ui.esc(url)}">{ui.esc(title)}</a>'
                   f' <small class="hint">{ui.esc(detail)}</small></li>'
                   for title, url, detail in items)
    return f'<section class="chapter-materials" id="chapter-materials"><h2>章节资料</h2><ul>{rows}</ul></section>'
