from datetime import datetime
from html import escape


_LABELS = {'first': '首次独立作答', 'assisted': '提示后作答', 'correction': '订正', 'hint': '查看提示', 'legacy': '旧版作答', 'solution': '查看解析'}
_ANSWERS = {'first', 'assisted', 'correction', 'legacy'}


def _reply(value):
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return []
    return list(value) if any(item.strip() for item in value) else []


def events(record) -> list[dict]:
    if isinstance(record, list):
        text = _reply(record)
        return [{'kind': 'legacy', 'text': text, 'correct': None, 'at': None}] if text else []
    raw = record.get('events') if isinstance(record, dict) else None
    if not isinstance(raw, list):
        return []
    rows = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = item.get('kind')
        if not isinstance(kind, str) or kind not in _LABELS:
            continue
        text = _reply(item.get('text')) if kind in _ANSWERS else []
        if kind in _ANSWERS and not text:
            continue
        correct = item.get('correct')
        at = item.get('at')
        rows.append({'kind': kind, 'text': text,
                     'correct': correct if kind in _ANSWERS and isinstance(correct, bool) else None,
                     'at': at if isinstance(at, str) and at else None})
    return rows


def latest(record) -> list[str]:
    return next((event['text'] for event in reversed(events(record)) if event['kind'] in _ANSWERS), [])


def record(previous, action, reply, correct, now=None) -> dict:
    rows = events(previous)
    if action in ('hint', 'solution', 'seen_solution'):
        kind = 'hint' if action == 'hint' else 'solution'
        if any(event['kind'] == kind for event in rows):
            return {'events': rows}
        text, correct = [], None
    elif action in ('answer', 'submit'):
        text = _reply(reply)
        if not text or (rows and rows[-1]['kind'] in _ANSWERS and rows[-1]['text'] == text):
            return {'events': rows}
        if any(event['kind'] in _ANSWERS or event['kind'] == 'solution' for event in rows):
            kind = 'correction'
        elif any(event['kind'] == 'hint' for event in rows):
            kind = 'assisted'
        else:
            kind = 'first'
    else:
        return {'events': rows}
    if isinstance(now, datetime):
        at = now.isoformat(timespec='seconds')
    elif isinstance(now, str) and now:
        at = now
    else:
        at = datetime.now().astimezone().isoformat(timespec='seconds')
    rows.append({'kind': kind, 'text': text, 'correct': correct if isinstance(correct, bool) else None, 'at': at})
    return {'events': rows}


def history_html(record) -> str:
    rows = []
    for event in events(record):
        answer = escape('、'.join(event['text']))
        correct = event['correct']
        verdict = ' · 正确' if correct is True else ' · 有误' if correct is False else ''
        at = escape(event['at'] or '时间未知')
        detail = f'<div>{answer}</div>' if answer else ''
        rows.append(f'<li><strong>{_LABELS[event["kind"]]}</strong>{verdict} · {at}{detail}</li>')
    if not rows:
        return ''
    return '<details><summary>作答记录</summary><ol>' + ''.join(rows) + '</ol></details>'


def hint_text(q) -> str:
    if not isinstance(q, dict):
        return '回到题干，找出已知条件和要回答的问题。'
    stem = ' '.join(q[key] for key in ('prompt', 'stem', 'question', 'text', 'title') if isinstance(q.get(key), str)).casefold()
    qid = q.get('id')
    if qid == 'D1' and 'logs' in stem and ('预测' in stem or '任务' in stem):
        return '想一想模型要输出的值可以怎样记录，再按输出形式判断任务。'
    if qid == 'D2' and ('均值' in stem or '平均' in stem):
        return '先圈出题目指定的数据组，再检查有几个值参与计算。'
    if qid == 'D3' and ('拟合模型参数' in stem or ('训练' in stem and '划分' in stem)):
        return '把建立预测规则和评价预测效果写成两个步骤，想想每一步需要哪些数据。'
    if qid == 'D4' and ('标签' in stem or '目标' in stem):
        return '设想要对一个新样本做预测，分别想想事先能拿到什么，以及希望得到什么。'
    if qid == 'D5' and any(word in stem for word in ('反思', '经历', '准备', '计划')):
        return '可以选一个具体情境，写下你的判断依据和下一步。'
    kind = q.get('type', q.get('kind'))
    if kind == 'fill_blank':
        return '列出题目给出的数值，检查单位，再写出计算式。'
    if kind == 'short_answer':
        return '先用一句话写出你的想法，再举一个具体例子。'
    if kind in ('single', 'multiple', 'choice', 'single_choice', 'multiple_choice'):
        return '用题干中的条件逐个检查选项。'
    return '回到题干，找出已知条件和要回答的问题。'
