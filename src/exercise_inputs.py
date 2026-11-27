"""Answer controls and conservative grading shared by the worksheet and single-question view."""
import re
from html import escape

import reference_exercises


SINGLE = {'选择题', '单选题', '单项选择题'}
MULTIPLE = {'多选题', '多项选择题'}
_OPTION = re.compile(r'([A-H])(?:[.．、]|(?=[ \t　]+\S))')
_DOT_OPTION = re.compile(r'([A-H])[.．]')
_LINE_OPTION = re.compile(r'(?m)^[ \t　]*([A-H])(?:[.．、]|[ \t　]+)')
_KEY = re.compile(r'^(?:【答案】\s*|(?:参考答案|答案|应选|选择|选)\s*[:：]?\s*)?'
                  r'([A-H]+(?:[、,，][A-H](?![A-Za-z]))*)'
                  r'(?=$|[\s。．.，,；;：:（()）])')
_BOOL = re.compile(r'^(?:(?:答案|判断)\s*[:：]\s*)?[(（]?\s*'
                   r'(√|×|正确|错误|对|错|[TF])(?=$|[\s。．.，,；;：:()（）])')


def _markers(text):
    # Some exports have one choice per line, some join "ATP" directly to "B.".
    # Prefer a complete line-based sequence so an "A." inside a choice stays text.
    for pattern in (_LINE_OPTION, _DOT_OPTION, _OPTION):
        markers = [m for m in pattern.finditer(text)
                   if not (text[:m.start()].rstrip().endswith(('(', '（')) and
                           re.match(r'\s*[a-z]+\s*[)）]', text[m.end():]))]
        labels = ''.join(m[1] for m in markers)
        if len(labels) >= 2 and labels == 'ABCDEFGH'[:len(labels)]:
            return markers
    return []


def parts(item):
    text = item['question']
    if item['kind'] == '判断题':
        prompt = re.split(r'\n\s*T\s+正确\s*\n', text, maxsplit=1)[0]
        return prompt, [('√', '正确'), ('×', '错误')]
    if item['kind'] in SINGLE | MULTIPLE:
        marks = _markers(text)
        if marks:
            ends = [m.start() for m in marks[1:]] + [len(text)]
            choices = [(m[1], text[m.end():end].strip()) for m, end in zip(marks, ends)]
            if all(label for _, label in choices):
                return text[:marks[0].start()].strip(), choices
    return text, []


def normalize(item, text):
    if item['kind'] in MULTIPLE and re.fullmatch('[A-H]+', text):
        return ''.join(sorted(set(text)))
    return text


def grade(item, text):
    if item.get('review_key'):
        return None
    if item['kind'] == '填空题' and item.get('accepted_answers'):
        return reference_exercises.grade_fill(item, text)
    _, options = parts(item)
    labels = {letter for letter, _ in options}
    multi = item['kind'] in MULTIPLE
    if not text or not set(text) <= labels or (not multi and len(text) != 1):
        return None
    keys = set()
    for field in ('answer', 'reference'):
        value = item.get(field, '').strip()
        if '√' in labels:
            match = _BOOL.match(value)
            if match:
                keys.add('√' if match[1] in ('T', '√', '正确', '对') else '×')
        else:
            match = _KEY.match(value)
            if match:
                key = re.sub('[、,，]', '', match[1])
                if not set(key) <= labels or (not multi and len(key) != 1):
                    return None
                keys.add(normalize(item, key))
    return normalize(item, text) in keys if len(keys) == 1 else None


def question(item, field_id='drill-text', selected=''):
    prompt, choices = parts(item)
    if not choices:
        control = (f'<label for="{field_id}">你的答案</label>'
                   f'<textarea id="{field_id}" name="text" rows="3" maxlength="4000">'
                   f'{escape(selected)}</textarea>')
    else:
        multi = item['kind'] in MULTIPLE
        input_type = 'checkbox' if multi else 'radio'
        legend = '选择答案（可多选）' if multi else '选择答案'
        options = []
        for key, label in choices:
            checked = ' checked' if (key in selected if multi else key == selected) else ''
            caption = label if item['kind'] == '判断题' else key + '. ' + label
            options.append(f'<label><input type="{input_type}" name="choice" value="{escape(key)}"{checked}>'
                           f'<span>{escape(caption)}</span></label>')
        control = f'<fieldset><legend>{legend}</legend>{"".join(options)}</fieldset>'
    return prompt, control
