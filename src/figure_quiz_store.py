import hashlib
import json
import math
import unicodedata
from pathlib import Path
from threading import RLock

import ledger
import selfstudy
import figure_quiz_seeds


_LOCK = RLock()
_IMAGE_SUFFIXES = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp', '.tif', '.tiff', '.avif'}


def get_context(lib, course, stem):
    selfstudy.component(course)
    selfstudy.component(stem)
    root, source, document = selfstudy.source(lib, course, stem)
    assets = selfstudy.contained(root, 'assets')
    directory = selfstudy.contained(assets, selfstudy.component(source['slug']))
    pages = {}
    for page in document.get('pages', []):
        number = page.get('no')
        try:
            image = selfstudy.component(page.get('image'))
            path = selfstudy.contained(directory, image)
        except ValueError:
            continue
        if (type(number) is int and number > 0 and
                Path(image).suffix.lower() in _IMAGE_SUFFIXES and path.is_file()):
            pages[number] = page
    return root, source, pages


def _state(root, course, stem, sha):
    path = str(selfstudy.contained(root, '.ledger', 'figure_quiz.json'))
    data = ledger.load_json(path, {'version': 1, 'courses': {}})
    if data.get('version') != 1:
        raise ValueError('识图记录格式不正确，请核对账本')
    quizzes = (data['courses'].setdefault(course, {}).setdefault(stem, {})
               .setdefault(sha, {}))
    return path, data, quizzes


def _builtins(course, stem, sha):
    return [card for card in figure_quiz_seeds.for_source(course, stem, sha)
            if card.get('source_sha') == sha]


def _cards(course, stem, sha, quizzes):
    stored = {key: entry['card'] for key, entry in quizzes.items() if 'card' in entry}
    cards = {card['id']: card for card in _builtins(course, stem, sha)}
    cards.update({key: card for key, card in stored.items() if card['source_sha'] == sha})
    return cards


def get_cards(lib, course, stem):
    with _LOCK:
        root, source, _ = get_context(lib, course, stem)
        sha = source['sha256']
        _, _, quizzes = _state(root, course, stem, sha)
        return list(_cards(course, stem, sha, quizzes).values())


def _lookup(course, stem, sha, quizzes, card_id):
    selfstudy.component(card_id)
    card = _cards(course, stem, sha, quizzes).get(card_id)
    if card is None:
        raise ValueError('找不到这道识图题，请从列表重新打开')
    return card


def get_card(lib, course, stem, card_id, source_sha=None):
    with _LOCK:
        root, source, _ = get_context(lib, course, stem)
        sha = source['sha256']
        if source_sha is not None and source_sha != sha:
            raise ValueError('课件版本已变化，请返回列表核对原图')
        _, _, quizzes = _state(root, course, stem, sha)
        return _lookup(course, stem, sha, quizzes, card_id)


def _coordinates(value, size):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError('坐标格式不正确')
    for number in value:
        # Check range before converting integers to floats.
        if type(number) not in (int, float) or not 0 <= number <= 1 or not math.isfinite(number):
            raise ValueError('位置须在图像内')
    return value


def _rect(value):
    x, y, width, height = _coordinates(value, 4)
    rect = [round(float(number), 6) or 0.0 for number in value]
    left, top, w, h = (round(number * 1_000_000) for number in rect)
    if (min(width, height) < 0.001 or x + width > 1 or y + height > 1 or
            left + w > 1_000_000 or top + h > 1_000_000):
        raise ValueError('请在图内选择一个清晰可见的矩形')
    return rect


def _text(value, limit):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise ValueError('名称或答案为空或过长')
    return value.strip()


def _payload_context(lib, payload):
    course, stem = payload.get('course'), payload.get('stem')
    root, source, pages = get_context(lib, course, stem)
    sha = source['sha256']
    if payload.get('source_sha') != sha:
        raise ValueError('课件版本已变化，请返回列表核对原图')
    return course, stem, root, sha, pages


def create(lib, payload):
    with _LOCK:
        course, stem, root, sha, pages = _payload_context(lib, payload)
        aliases = payload.get('aliases', [])
        if not isinstance(aliases, list) or len(aliases) > 20:
            raise ValueError('别名最多可填 20 个')
        card = {'source_sha': sha, 'label': _text(payload.get('label'), 80),
                'aliases': [_text(alias, 80) for alias in aliases]}
        for field in ('name_page', 'locate_page'):
            number = payload.get(field)
            if type(number) is not int or number not in pages:
                raise ValueError('所选页没有可用的原图')
            card[field] = number
        card['mask'] = _rect(payload.get('mask'))
        card['target'] = _rect(payload.get('target'))
        mask = payload.get('locate_mask')
        card['locate_mask'] = _rect(mask) if mask is not None else None
        identity = json.dumps([course, stem, card], sort_keys=True, ensure_ascii=True)
        card_id = 'fq-' + hashlib.sha256(identity.encode('ascii')).hexdigest()
        card['id'] = card_id
        path, data, quizzes = _state(root, course, stem, sha)
        if card_id in quizzes:
            if quizzes[card_id].get('card') != card:
                raise ValueError('题目标识冲突，请重新打开题目列表')
            return quizzes[card_id]['card']
        if any(seed['id'] == card_id for seed in _builtins(course, stem, sha)):
            raise ValueError('题目标识冲突，请重新打开题目列表')
        quizzes[card_id] = {'card': card}
        ledger.atomic_write_json(path, data)
        return card


def _mode(value):
    if value not in ('name', 'locate'):
        raise ValueError('请选择一种识图练习')
    return value


def attempts(lib, course, stem, card, mode):
    mode = _mode(mode)
    with _LOCK:
        root, source, _ = get_context(lib, course, stem)
        sha = source['sha256']
        if card.get('source_sha') != sha:
            raise ValueError('课件版本已变化，请返回列表核对原图')
        _, _, quizzes = _state(root, course, stem, sha)
        _lookup(course, stem, sha, quizzes, card.get('id'))
        return quizzes.get(card['id'], {}).get('attempts', {}).get(mode, [])


def _normalize(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def answer(lib, payload):
    with _LOCK:
        course, stem, root, sha, _ = _payload_context(lib, payload)
        path, data, quizzes = _state(root, course, stem, sha)
        card_id = payload.get('id')
        card = _lookup(course, stem, sha, quizzes, card_id)
        mode = _mode(payload.get('mode'))
        revision = payload.get('revision')
        if type(revision) is not int or revision < 0:
            raise ValueError('答题版本无效，请刷新后重试')
        value = payload.get('answer')
        if mode == 'name':
            _text(value, 1000)
            correct = _normalize(value) in {_normalize(label) for label in [card['label'], *card['aliases']]}
        else:
            px, py = _coordinates(value, 2)
            value = [px, py]
            x, y, w, h = card['target']
            correct = x <= px <= round(x + w, 6) and y <= py <= round(y + h, 6)
        history = quizzes.setdefault(card_id, {}).setdefault('attempts', {}).setdefault(mode, [])
        if revision < len(history) and history[revision]['answer'] == value:
            return history
        if revision != len(history):
            raise ValueError('这道题已在别处提交，请刷新后继续')
        history.append({'answer': value, 'correct': correct})
        ledger.atomic_write_json(path, data)
        return history
