"""Resolve a reader branch to a saved answer or a current guide step."""
import re

import page_guide
import study


_BRANCH_ID = re.compile(r'branch:p([1-9][0-9]*):[a-zA-Z0-9_-]{8,64}')
_FULL_PAGE = [0, 0, 100, 100]
_FRAME_ID = re.compile(r'm[0-9]+-([0-9.]+)_([0-9.]+)_([0-9.]+)_([0-9.]+)')


def _compact(text):
    return ' '.join(text.split())


def _anchor(data):
    if not isinstance(data, dict):
        raise ValueError('请选择一轮回答或一个导读步骤，再开追问分支')
    quote = data.get('quote', '')
    if not isinstance(quote, str) or len(quote) > 600:
        raise ValueError('追问引用过长，请选中一句正在读的原话')
    kind = data.get('kind')
    if kind == 'answer':
        fields = ('parent_tid', 'turn_key')
        if all(isinstance(data.get(k), str) and 0 < len(data[k]) <= 160 for k in fields):
            return {'kind': kind, **{k: data[k] for k in fields}, 'quote': _compact(quote)}
    if kind == 'guide':
        revision, step = data.get('revision'), data.get('step')
        if (isinstance(revision, str) and 0 < len(revision) <= 100
                and type(step) is int and 0 <= step < 8):
            return {'kind': kind, 'revision': revision, 'step': step, 'quote': _compact(quote)}
    raise ValueError('追问位置不完整，请从原处重新打开')


def _rect(row):
    if row.get('rect'):
        return row['rect']
    match = _FRAME_ID.fullmatch(row.get('tid') or '')
    return [float(v) for v in match.groups()] if match else list(_FULL_PAGE)


def _origin(anchor, title, text):
    text = _compact(text)
    quote = anchor['quote']
    position = text.find(quote) if quote else 0
    if position < 0:
        raise ValueError('没有在原讲解找到这段引用，请重新选中文字')
    start = max(0, position - 130)
    end = min(len(text), position + len(quote) + 450)
    return {**anchor, 'label': _compact(title)[:180], 'excerpt': text[start:end][:1000]}


def resolve(lib, payload, tid, page, revision, all_rows, current_rows):
    """Return the validated anchor and authoritative frame for an ask."""
    requested = payload.get('branch')
    if not tid.startswith('branch:'):
        if requested is not None:
            raise ValueError('请在新分支中发送这条追问')
        return None, None
    match = _BRANCH_ID.fullmatch(tid)
    if not match or match[1] != str(page) or not payload.get('request_id'):
        raise ValueError('追问分支与当前页不一致，请重新打开')
    if current_rows:
        original = current_rows[0]
        context = original.get('context') or {}
        saved = context.get('branch')
        if not saved or (requested is not None and _anchor(requested) != _anchor(saved)):
            raise ValueError('这条分支已关联到另一个问题')
        if revision and context.get('revision') not in (None, '', revision):
            raise ValueError('原页已换版本，请在新版课件重新开分支')
        return saved, _rect(original)

    anchor = _anchor(requested)
    if anchor['kind'] == 'guide':
        state = page_guide.read(lib, payload)
        guide = state.get('guide') or {}
        steps = guide.get('steps') or []
        if state['stale'] or anchor['revision'] != guide.get('revision') or anchor['step'] >= len(steps):
            raise ValueError('导读已更换，请从当前步骤重新开分支')
        step = steps[anchor['step']]
        branch = _origin(anchor, step['title'], step['text'])
        return branch, step.get('box') or list(_FULL_PAGE)

    parent = next((row for row in all_rows if row.get('p') == page
                   and (row.get('tid') or f'@p{page}') == anchor['parent_tid']
                   and study.turn_key(row) == anchor['turn_key']), None)
    if not parent or not parent.get('a'):
        raise ValueError('未找到同一课件页的母问题，请从原回答重新打开')
    parent_revision = (parent.get('context') or {}).get('revision')
    if revision and parent_revision and parent_revision != revision:
        raise ValueError('母问题所用课件版本已变化，请在本页重新提问')
    return _origin(anchor, parent.get('q') or '', parent['a']), _rect(parent)
