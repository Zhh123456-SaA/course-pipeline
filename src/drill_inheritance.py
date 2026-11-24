from collections import Counter
from copy import deepcopy
from datetime import date

import delayed_drill


_SUBMISSIONS = {'first', 'assisted', 'correction'}
_GRADE_PROBES = tuple('ABCDEFGH√×')
_LOCATION_FIELDS = {'section', 'pages', 'number'}


def _identity(item):
    return item['kind'], item['question'].strip()


def _matches(old_items, new_items):
    old_by_id = {item['id']: item for item in old_items}
    old_counts = Counter(map(_identity, old_items))
    new_counts = Counter(map(_identity, new_items))
    old_by_identity = {_identity(item): item for item in old_items}
    for new in new_items:
        identity = _identity(new)
        old = old_by_id.get(new['id'])
        if old is not None and _identity(old) == identity:
            yield old, new
        elif old_counts[identity] == new_counts[identity] == 1:
            yield old_by_identity[identity], new


def _copy_entry(entry):
    inherited = deepcopy(entry)
    inherited.pop('receipt', None)
    inherited.pop('last_submission', None)
    for variant in inherited.get('variants', {}).values():
        variant.pop('last_submission', None)
    return inherited


def _add_grade_history(record, old, new, grade):
    old_answer, old_reference = (old.get(field, '') for field in ('answer', 'reference'))
    new_answer, new_reference = (new.get(field, '') for field in ('answer', 'reference'))
    if (old_answer, old_reference) == (new_answer, new_reference):
        return

    comparisons = []
    for event in record.get('events', ()):
        if event.get('kind') in _SUBMISSIONS and isinstance(event.get('text'), str):
            text = event['text']
            comparisons.append({
                'text': text,
                'old_correct': grade(old, text),
                'new_correct': grade(new, text),
            })

    old_probes = tuple(grade(old, text) for text in _GRADE_PROBES)
    new_probes = tuple(grade(new, text) for text in _GRADE_PROBES)
    if old_probes == new_probes and any(result is True for result in new_probes):
        if all(row['old_correct'] == row['new_correct'] for row in comparisons):
            return

    record.setdefault('grade_history', []).append({
        'old_answer': deepcopy(old_answer),
        'old_reference': deepcopy(old_reference),
        'new_answer': deepcopy(new_answer),
        'new_reference': deepcopy(new_reference),
        'comparisons': comparisons,
    })


def _variant_content(pack, state, origin):
    try:
        variant = delayed_drill.variant(pack, state, origin, today=date.max)
    except (ValueError, KeyError, TypeError, OverflowError):
        return None
    if not isinstance(variant, dict) or not variant.get('id'):
        return None
    return {key: value for key, value in variant.items() if key not in _LOCATION_FIELDS}


def _prune_retests(old_pack, new_pack, old_state, new_state, origins):
    retests = new_state['retests']
    expected = {
        new_id: _variant_content(old_pack, old_state, old_id)
        for new_id, old_id in origins.items()
    }
    while retests:
        stale = []
        for new_id, entry in retests.items():
            old_variant = expected[new_id]
            if (
                old_variant is None
                or any(event.get('variant_id') != old_variant['id'] for event in entry.get('events', ()))
                or _variant_content(new_pack, new_state, new_id) != old_variant
            ):
                stale.append(new_id)
        if not stale:
            break
        for new_id in stale:
            del retests[new_id]


def inherit(old_pack, new_pack, old_state, grade):
    """Return a fresh current-state snapshot for an explicitly replaced pack."""
    old_records = old_state.get('records', {})
    old_retests = old_state.get('retests', {})
    new_items = new_pack['items']
    records, retests, origins, mapped_ids = {}, {}, {}, {}
    for old, new in _matches(old_pack['items'], new_items):
        old_id, new_id = old['id'], new['id']
        mapped_ids[old_id] = new_id
        if old_id in old_records:
            record = _copy_entry(old_records[old_id])
            _add_grade_history(record, old, new, grade)
            records[new_id] = record
        if old_id in old_retests:
            retests[new_id] = _copy_entry(old_retests[old_id])
            origins[new_id] = old_id

    unfinished = [
        item['id'] for item in new_items
        if not any(
            event.get('kind') in _SUBMISSIONS or event.get('kind') == 'reveal'
            for event in records.get(item['id'], {}).get('events', ())
        )
    ]
    cursor = mapped_ids.get(old_state.get('cursor'))
    if cursor is None or (old_state.get('finished') and unfinished):
        cursor = next(iter(unfinished), '')
    state = {
        'cursor': cursor,
        'finished': not unfinished,
        'revision': old_state.get('revision', 0),
        'records': records,
        'retests': retests,
    }
    _prune_retests(old_pack, new_pack, old_state, state, origins)
    return state
