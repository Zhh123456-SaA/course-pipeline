"""Read course-specific revision questions from existing ledgers. No model or writes."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import math
from pathlib import Path
import re

from PIL import Image

import catalog
import mistakes
import study
from ledger import atomic_write_json, dumps, load_json
from selfstudy import contained

LOCAL = timezone(timedelta(hours=8))


def digest(value):
    return sha256(dumps(value).encode('utf8')).hexdigest()


def stamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return dt.astimezone(LOCAL) if dt.tzinfo else dt.replace(tzinfo=LOCAL)
    except (ValueError, TypeError):
        return None


def number(value):
    try:
        return max(int(value), 0)
    except (ValueError, TypeError, OverflowError):
        return 0


def rectangle(values, corners=False):
    """Legacy reader bboxes are relative corners; workbench marks are percent xywh."""
    if not isinstance(values, (list, tuple)) or len(values) != 4:
        return None
    try:
        x, y, w, h = (float(v) for v in values)
    except (ValueError, TypeError):
        return None
    if corners:
        x, y, w, h = x * 100, y * 100, (w - x) * 100, (h - y) * 100
    if not (0 <= x < 100 and 0 <= y < 100 and 0 < w <= 100.15 and 0 < h <= 100.15
            and x + w <= 100.15 and y + h <= 100.15):
        return None
    return tuple(round(v, 6) for v in (x, y, min(w, 100-x), min(h, 100-y)))


def crop_bytes(card):
    if not card.get('image') or not card.get('rect'):
        return None
    try:
        with Image.open(card['image']) as source:
            w, h = source.size
            x, y, rw, rh = card['rect']
            box = (int(x*w/100), int(y*h/100), min(w, math.ceil((x+rw)*w/100)),
                   min(h, math.ceil((y+rh)*h/100)))
            crop = source.crop(box).convert('RGB')
            out = BytesIO()
            crop.save(out, format='PNG')
            return out.getvalue()
    except (OSError, ValueError):
        return None


def _words(text):
    text = re.sub(r'为什么|是什么|什么|怎么|如何|这个|这里|这一|那个|可以|一下|解释|理解|问题|请问|是否|一个|其中|我们', ' ', text.lower())
    runs = re.findall(r'[\u3400-\u9fff]+|[a-z0-9]+', text)
    return {w for s in runs for w in ([s] if s.isascii() else [s[i:i+2] for i in range(len(s)-1)])}


def _score(left, right):
    common = left & right
    return len(common) / max(1, min(len(left), len(right)))**.5


def _tid(page, rect):
    return 'm%d-%s' % (page, '_'.join(str(math.floor(v+.5)) for v in rect))


def _sentences(text):
    text = re.sub(r'(?m)^【(?:框里读出来的内容|ChatGPT 普通Chat[^】]*)】\s*', '', text or '')
    return [s.strip(' \t\r\n-*#•').replace('**','') for s in re.split(r'\n+|(?<=[。！？])', text)
            if s.strip(' \t\r\n-*#•')]


def question_turn(text):
    """Short acknowledgements stay in their dialogue, without becoming standalone questions."""
    stripped = text.strip().lower().rstrip('。！.!')
    return not re.fullmatch(r'(?:我)?(?:也)?(?:不知道(?:啊)?|不会|不能|可以|是的|不是|我会|好[的吧]?|不懂|对|嗯|明白了|直接讲|你直接告诉我|你直接将把|这个我会[，,]?(?:直接讲)?|no|yes|前者|后者)', stripped)


class Material:
    def __init__(self, root, config):
        self.root = root
        self.config = config
        self.sources = self.read('source').get('sources') or {}
        self.chapters = {ch['id']: ch.get('kcs') or [] for ch in self.read('kcs').get('chapters', [])
                         if isinstance(ch, dict) and ch.get('id')}
        self.pages = {}

    def read(self, name):
        return load_json(str(self.root / '.ledger' / (name+'.json')), {}) or {}

    def content(self, stem, pg):
        if not pg or stem not in self.sources:
            return '', ''
        if stem not in self.pages:
            pages = load_json(str(contained(self.root / '.ledger' / 'pages', stem+'.json')), {}) or {}
            self.pages[stem] = {number(p.get('no')): p for p in pages.get('pages', [])}
        row = self.pages[stem].get(pg, {})
        slug = self.sources[stem].get('slug')
        path = contained(self.root / 'assets', slug, row['image']) if slug and row.get('image') else None
        return row.get('text') or '', str(path) if path and path.is_file() else ''

    def course(self, stem):
        return catalog.course_of(self.root.name, stem, self.sources.get(stem, {}).get('group', ''), self.config)

    def knowledge(self, stem, pg, turn):
        words = _words(turn['q'])
        context = _words(turn['sel'][:300] + ' ' + turn['a'][:180])
        choices = []
        for k in self.chapters.get(stem, []):
            pages = [number(p) for p in (k.get('pages') or [k.get('page')])]
            exact = bool(pg and pg in pages)
            nearby = pg and any(abs(p-pg) == 1 for p in pages)
            label = k.get('label') or ''
            evidence = _words(label + ' ' + ' '.join(k.get('points') or []))
            topical = _score(words, evidence) + .55*_score(context, _words(label))
            direct = _score(words, _words(label))
            if exact or nearby and topical >= 1.2 or direct >= 1.35:
                choices.append((int(exact)*.7 + direct*2 + topical, k))
        return max(choices, key=lambda item:item[0])[1] if choices else {}


def _raw_records(mat):
    """Preserve turn order and identify copies by their source; never infer a selection by page alone."""
    results = []
    def add(stem, lesson, tid, pg, rect, key, row, *, at='', reference='', origin=''):
        q = (row.get('q') or '').strip()
        if not q:
            return
        results.append(dict(stem=stem, lesson=lesson, tid=tid, page=number(pg), rect=rect, key=key,
                            q=q, a=str(row.get('a') or '').strip(), at=str(row.get('at') or row.get('t') or at),
                            sel=str(row.get('sel') or ''), guided=row.get('guided', False), reference=reference, origin=origin))

    for sha, doc in (mat.read('annotations').get('by_sha1') or {}).items():
        stem = doc.get('lecture_id') or ''
        if not stem:
            continue
        for index, ann in enumerate(doc.get('annotations') or []):
            key = ('annotation', sha, ann.get('no', index), ann.get('page'), tuple(ann.get('bbox') or ()))
            rect = rectangle(ann.get('bbox'), corners=True)
            first = dict(q=ann.get('question'), a=ann.get('explanation'), sel=ann.get('transcript'))
            for turn in [first, *(ann.get('thread') or [])]:
                add(stem, '', '', ann.get('page'), rect, key, turn, at=ann.get('created_at') or '',
                    reference=ann.get('transcript') or '')

    lessons = mat.read('study').get('lessons') or {}
    tasks = mat.read('chatgpt_chat').get('tasks') or {}
    chat_rects = {}
    for task in tasks.values():
        t = task.get('target') or {}
        if t.get('kind') != 'explain' or not t.get('question'):
            continue
        key = (t.get('lesson'), t.get('tid'), number(t.get('page')), t['question'])
        rect = rectangle(t.get('rect'))
        # The plain chat path records a full-page rectangle even when there was no selection.
        chat_rects[key] = rect if rect != (0, 0, 100, 100) else None
        if not any(x.get('q') == key[3] and number(x.get('p')) == key[2] and x.get('tid') == key[1]
                   for x in lessons.get(key[0], {}).get('ladder', [])):
            add(study.stem_of(key[0]), key[0], key[1], key[2], chat_rects[key], ('study', key[0], key[1], key[2]),
                dict(q=key[3], a=(task.get('result') or {}).get('text'), sel=t.get('selection')), at=task.get('at',''))

    for lesson, row in lessons.items():
        stem = study.stem_of(lesson) or lesson
        ladder = row.get('ladder') or []
        marks = [(number(m.get('p')), rectangle(m.get('r')), m) for m in row.get('marks') or []]
        used_marks = set()
        seen_q = set()
        for turn in ladder:
            if ':serve-test:' in lesson and str(turn.get('q') or '').startswith('（服务直写测试）'):
                continue
            if turn.get('backfill'):
                # Keep the supplementary explanation with the original dialogue.
                previous = next((r for r in reversed(results) if r['lesson'] == lesson
                                 and r['tid'] == (turn.get('tid') or '') and r['page'] == number(turn.get('p'))),None)
                if previous and turn.get('a'):
                    previous.setdefault('supplements',[]).append({'a':turn['a'],'at':turn.get('at','')})
                continue
            pg, q, tid = number(turn.get('p')), turn.get('q') or '', turn.get('tid') or ''
            rect = rectangle(turn.get('rect')) or chat_rects.get((lesson, tid, pg, q))
            same_tid = [(idx, r) for idx,(p,r,m) in enumerate(marks) if p == pg and r and _tid(p,r) == tid]
            same_q = [(idx, r) for idx,(p,r,m) in enumerate(marks) if p == pg and r and m.get('q') == q]
            matches = same_tid or same_q
            if not rect and len({r for _,r in matches}) == 1:
                rect = matches[0][1]
            if not rect and not same_tid:
                encoded = re.fullmatch(r'm(\d+)-(\d+)_(\d+)_(\d+)_(\d+)', tid)
                if encoded and int(encoded[1]) == pg:
                    rect = rectangle(encoded.groups()[1:])
            used_marks.update(idx for idx,r in same_q if r == rect)
            identity = tid or (str(rect) if rect else f'legacy-{pg}')
            key = ('study', lesson, identity, pg)
            add(stem, lesson, tid, pg, rect, key, dict(turn, guided=turn.get('gave_answer') is False))
            seen_q.add(q)
        for idx,(pg,rect,m) in enumerate(marks):
            if idx in used_marks or not m.get('q'):
                continue
            q = m['q']
            tid = _tid(pg,rect) if rect else ''
            key = ('study', lesson, tid or f'mark-{idx}', pg)
            add(stem, lesson, tid, pg, rect, key, m)
            seen_q.add(q)
        for i, ask in enumerate(row.get('asks') or []):
            if ask.get('q') not in seen_q:
                add(stem, lesson, '', ask.get('p'), None, ('ask',lesson,i), ask)

    for m in mistakes.list_of(str(mat.root)):
        if m.get('sim') or not m.get('stem'):
            continue
        lesson = m.get('lesson') or ''
        stem = study.stem_of(lesson) or ('' if lesson == '@manual' else lesson)
        add(stem, lesson, '', m.get('page'), None, ('mistake',m['id']),
            dict(q=m['stem'], a=m.get('fix'), at=m.get('at')), reference=m.get('redo_stem') or '', origin=m.get('origin') or '')
    return results


def _heading(text):
    for line in text.splitlines()[:3]:
        line = re.split(r'§|\s{3,}', line)[0].strip()
        clean = re.match(r'[\u3400-\u9fff\dA-Za-z·：、（）()与的和]{3,32}', line)
        if clean and re.search(r'[\u3400-\u9fff]{2}', clean[0]):
            return clean[0].rstrip('：')
    return ''


def _explain(turns, kc):
    points = list(kc.get('points') or [])
    pieces = []
    for t in turns:
        for supplement in t.get('supplements',[]):
            for line in _sentences(supplement['a'])[:5]:
                if line not in pieces:
                    pieces.append(line)
    for t in turns:
        parts = _sentences(t['a'])
        if t['guided']:
            parts = [s for s in parts if not s.endswith(('？','?')) and len(s) > 18]
        if not parts:
            continue
        # Keep the reason and any explicitly requested example or final step.
        chosen = [s for s in parts if not re.match(r'^(?:这页在讲|这一栏是在概括|看着[这那]|先别急|先别管)',s)][:3] or parts[:2]
        for i,s in enumerate(parts):
            if any(tag in s for tag in ('反例','例如','因此','所以','结论')) and s not in chosen:
                chosen.extend(parts[i:i+2])
                break
        for line in chosen:
            if line not in pieces:
                pieces.append(line)
    if not pieces:
        pieces.extend(points[:3])
    return '\n'.join(pieces) or '现有记录只保存了问题，尚缺可核对的解题依据。'


def _prompt(turns, topic, kc):
    questions = [t['q'] for t in turns if question_turn(t['q'])] or [turns[0]['q']]
    joined = ' '.join(questions)
    if any('反例' in q for q in questions):
        return f'关于「{topic}」，图中结论成立需要哪些条件？改变其中一个条件，举出反例并解释结果。'
    options = [q for q in kc.get('self_test', []) if isinstance(q,str) and q.strip()]
    anchor = next((s.strip() for t in turns for s in t['sel'].splitlines()
                   if 4 <= len(s.strip()) <= 80 and not s.startswith(('【','['))), '')
    context = '图中' if any(t['rect'] for t in turns) else '题中'
    signal = next((q.strip('？?。 ') for q in questions if any(w in q for w in ('符号','定义','什么意思','是什么','怎么定义'))), '')
    if signal:
        symbol = re.search(r'(?:的|里|这)([A-Za-z][A-Za-z_0-9]{0,7})(?:是什么|是什么意思|是啥|什么意思)',signal)
        if symbol:
            return f'在「{topic}」中，{context}的 {symbol[1]} 表示什么？写出它在该关系式中的作用。'
        term = re.match(r'(?:什么是(.{2,32})|(.{2,32}?)(?:的定义是什么|怎么定义))$',signal)
        if term:
            term = term[1] or term[2]
            return f'用自己的话定义「{term}」，再说明怎样在本题中识别或使用它。'
        if '方向' in signal:
            return f'选定一个受力物体，画出{context}的力箭头。怎样判断“{re.sub("[“”「」？?]", "", signal).replace("怎么定义","")}”？'
    if options:
        words = _words(joined)
        question = max(options, key=lambda q:_score(words, _words(q)))
        if question not in questions and _score(words,_words(question)) >= 1.1:
            return question
    meaningful = next((q for q in questions if len(_words(q)) >= 3
                       and re.search(r'为什么|如何|怎么|谁|什么|哪里|区别|能否|对吗|[？?]',q)
                       and not q.startswith(('这个是怎么','这是什么意思','我没看懂','这是','这句话','我框','你看','你直接','这里近似'))), '')
    if meaningful and len(meaningful) < 170:
        if any(x in joined for x in ('推导','推出来','公式','计算')):
            return f'对于「{topic}」中的关系式，先列出各符号和假设，再独立推导。用结果回答“{meaningful}”。'
        if meaningful.startswith('为什么') and len(meaningful)>4:
            return f'在「{topic}」中，什么条件能解释“{meaningful[3:].strip("？?。 ")}”？写出从依据到结论的两步推理。'
        return f'结合「{topic}」回答“{meaningful}”。先给出判断，再用图或定义说明理由。'
    if any(x in joined for x in ('推导','公式','推出来','计算')):
        return f'从已知条件出发，自己推导「{topic}」中的关系式，并说明每一步的依据。'
    if anchor:
        return f'在「{topic}」中，怎样解释“{anchor}”？给出判断它成立的一项条件，并说明理由。'
    if options:
        return options[0]
    return f'用自己的话解释「{topic}」中原问指的现象或关系，再举一个能检验你解释的例子。'


def collect(library, through=None, subject=None):
    """Map (subject, shelf course) to cards, including historical and text-only records."""
    lib = Path(library)
    config = catalog.load_config(str(lib))
    out = defaultdict(list)
    for folder in sorted(lib.iterdir()):
        if folder.name.startswith(('.','_')) or (subject and folder.name != subject) or not (folder/'.ledger').is_dir():
            continue
        mat = Material(folder,config)
        revisions = mat.read('review_lessons').get('by_id') or {}
        streams = defaultdict(list)
        rows = _raw_records(mat)
        archive_copies = {(r['stem'], r['page'], r['rect'], r['q'], r['a']) for r in rows if r['key'][0]=='annotation' and r['rect']}
        for r in rows:
            when = stamp(r['at'])
            if through and when and when > through:
                continue
            signature = (r['stem'],r['page'],r['rect'],r['q'],r['a'])
            if r['key'][0]!='annotation' and signature in archive_copies:
                continue
            if not any((t['q'],t['a'],t['at'])==(r['q'],r['a'],r['at']) for t in streams[r['key']]):
                streams[r['key']].append(r)
        for key, turns in streams.items():
            head = turns[0]
            stem, pg = head['stem'], head['page']
            page_text, image = mat.content(stem, pg)
            groups = []
            for t in turns:
                kc = mat.knowledge(stem,pg,t) if not groups or question_turn(t['q']) else groups[-1][0]
                if groups and (not kc or not groups[-1][0] or kc.get('id')==groups[-1][0].get('id')) and t['rect']==groups[-1][1][-1]['rect']:
                    old, members = groups[-1]
                    members.append(t)
                    if kc and not old:
                        groups[-1] = kc, members
                else:
                    groups.append((kc,[t]))
            for idx,(kc,members) in enumerate(groups):
                first = members[0]
                if not any(question_turn(t['q']) for t in members):
                    continue
                topic = kc.get('label') or _heading(page_text) or _heading(first['reference'] or first['sel']) or stem or '自主练习'
                ident = digest([key,idx])[:24]
                course = mat.course(stem)
                for t in members:
                    if through and t.get('supplements'):
                        t['supplements'] = [s for s in t['supplements'] if not stamp(s['at']) or stamp(s['at'])<=through]
                card = dict(id=ident, subject=folder.name, course=course, stem=stem, page=pg, lesson=head['lesson'],
                            tid=head['tid'], rect=first['rect'], image=image if first['rect'] else '', topic=topic,
                            origin=first['origin'], turns=[dict(q=t['q'],a=t['a'],at=t['at'],question=question_turn(t['q']),
                                                               supplements=t.get('supplements',[])) for t in members],
                            prompt=_prompt(members,topic,kc), explanation=_explain(members,kc),
                            principles=list(kc.get('points') or [])[:3])
                card['source_key'] = digest([stem,pg,card['rect'],[(t['q'],t['a'],t['sel']) for t in members]])
                saved = revisions.get(ident,{})
                if saved.get('source_key') == card['source_key']:
                    card.update({k:saved[k] for k in ('topic','prompt','explanation','principles') if k in saved})
                out[(folder.name,course)].append(card)
    for cards in out.values():
        cards.sort(key=lambda c:(c['stem'],c['page'],c['turns'][0]['at'],c['id']))
    return dict(out)


def save_explanations(library, subject, entries):
    """Save reviewed teaching text against a stable question and the exact source it explains."""
    path = contained(contained(Path(library),subject),'.ledger','review_lessons.json')
    current = load_json(str(path),{}) or {'version':1,'by_id':{}}
    by_id = current['by_id']
    for card, topic, prompt, explanation, principles in entries:
        if card['subject'] != subject or not all(isinstance(x,str) and x.strip() for x in (topic,prompt,explanation)):
            raise ValueError('讲解缺少对应的课程、知识点、自测题或解析')
        by_id[card['id']] = dict(source_key=card['source_key'],topic=topic,prompt=prompt,
                                 explanation=explanation,principles=list(principles))
    if entries:
        atomic_write_json(str(path),current)
