"""Source citations and fill-in keys for reviewed exercises from external PDFs."""
from fractions import Fraction
from pathlib import Path
import re

import ledger
import selfstudy
import ui


MATERIAL = 'reference-exercises'
OBJECTIVE_KINDS = {'选择题', '单选题', '单项选择题', '多选题', '多项选择题', '判断题', '填空题'}
_DIGEST = re.compile(r'[a-f0-9]{64}\Z')
_NUMERIC = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3}|/\d+)?\Z')
_INPUT_CHARS = str.maketrans('０１２３４５６７８９＋－−．／，、；;（）', '0123456789+--./,,,,()')


def is_pack(pack):
    source = pack.get('question_source')
    return isinstance(source, dict) and source.get('material') == MATERIAL


def validate_sources(source):
    files = source.get('files')
    if not isinstance(files, dict) or not 1 <= len(files) <= 30:
        raise ValueError('缺少习题 PDF 来源')
    for filename, meta in files.items():
        selfstudy.component(filename)
        if (Path(filename).suffix.lower() != '.pdf' or not isinstance(meta, dict)
                or not isinstance(meta.get('sha256'), str) or not _DIGEST.fullmatch(meta['sha256'])
                or type(meta.get('page_count')) is not int or meta['page_count'] < 1):
            raise ValueError('习题 PDF 版本或总页数无效')
    primary = source['stem'] + '.pdf'
    if files.get(primary, {}).get('sha256') != source['sha256']:
        raise ValueError('题集主来源与 PDF 版本不符')


def validate_append(previous, proposed):
    if not is_pack(previous) or not is_pack(proposed):
        raise ValueError('追加导入需要已核验的参考习题题集')
    old_items = previous['items']
    source = proposed['question_source']
    retained_source = dict(source, files={
        name: source['files'].get(name) for name in previous['question_source']['files']
    })
    retained = dict(proposed, items=proposed['items'][:len(old_items)], question_source=retained_source)
    if len(proposed['items']) <= len(old_items) or retained != previous:
        raise ValueError(f'已有题目、课件或题源发生变化，无法追加：{proposed["stem"]}')


def validate_item(source, item):
    for field in ('origin', 'answer_origin'):
        if field == 'answer_origin' and field not in item:
            continue
        ref = item.get(field)
        if not isinstance(ref, dict) or not isinstance(ref.get('file'), str):
            raise ValueError('缺少原题或原答案的 PDF 页码')
        meta = source['files'].get(ref['file'])
        pages, number = ref.get('pages'), ref.get('number')
        if (not meta or not isinstance(number, str) or not 1 <= len(number.strip()) <= 80
                or not isinstance(pages, list) or not pages
                or any(type(n) is not int or not 1 <= n <= meta['page_count'] for n in pages)
                or sorted(set(pages)) != pages):
            raise ValueError('原题或原答案的页码、题号无效')
    if 'accepted_answers' in item:
        keys = item['accepted_answers']
        if (item['kind'] != '填空题' or not isinstance(keys, list) or not 1 <= len(keys) <= 30
                or any(not isinstance(k, str) or len(k) > 120 or not _normalize(k) for k in keys)):
            raise ValueError('填空题判分答案无效')


def inspect_pdf(path):
    from pypdfium2 import PdfDocument
    before = path.stat()
    with PdfDocument(str(path)) as pdf:
        count = len(pdf)
    digest = ledger.sha256_file(path)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f'习题 PDF 在校验期间改变：{path.name}')
    return {'sha256': digest, 'page_count': count}


def verify_files(packs, paths):
    checked = {}
    for pack in packs:
        if not is_pack(pack):
            continue
        for name, expected in pack['question_source']['files'].items():
            if name not in checked:
                path = Path(paths[name]) if paths and name in paths else None
                if path is None or path.name != name:
                    raise ValueError(f'请提供待核对的习题 PDF：{name}')
                checked[name] = inspect_pdf(path)
            if checked[name] != expected:
                raise ValueError(f'习题 PDF 版本或页数不符：{name}')


def _normalize(text):
    return ''.join(text.translate(_INPUT_CHARS).split()).rstrip('。')


def _number(text):
    if len(text) <= 50 and _NUMERIC.fullmatch(text):
        try:
            return Fraction(text)
        except (ValueError, ZeroDivisionError):
            pass
    return None


def grade_fill(item, text):
    """Check listed forms and exact numeric equivalents without evaluating formulas."""
    candidate = _normalize(text)
    values = [_number(token) for token in candidate.split(',')]
    numeric_match = False
    for key in item.get('accepted_answers', []):
        expected = _normalize(key)
        if candidate == expected:
            return True
        numbers = [_number(token) for token in expected.split(',')]
        if len(numbers) == len(values) and None not in numbers and None not in values:
            if numbers == values:
                return True
            numeric_match = True
    return False if numeric_match else None


def citation(item, field='origin'):
    ref = item.get(field)
    if not ref:
        return ''
    pages = '、'.join(map(str, ref['pages']))
    prefix = '题源' if field == 'origin' else '原答案'
    return (f'<div class="hint exercise-citation">{prefix} · {ui.esc(ref["file"])} · '
            f'PDF 第 {pages} 页 · {ui.esc(ref["number"])}</div>')
