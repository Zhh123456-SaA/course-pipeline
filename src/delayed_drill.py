from collections import defaultdict
from datetime import date, datetime, timedelta
from html import escape
import re
from urllib.parse import parse_qs, urlencode
from zlib import crc32


_ANSWER_KINDS = {'first', 'assisted', 'correction'}
_FRAP = re.compile(r'(?<![a-z])FRAP(?![a-z])|fluorescence recovery after photobleaching|(?:荧光|光)漂白(?:后)?(?:荧光)?恢复', re.IGNORECASE)
_CONCEPTS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    r'荧光共振能量转移|\bFRET\b',
    r'渗透压|osmotic pressure',
    r'米氏方程|米氏动力学|Michaelis[– -]Menten',
    r'钠钾泵|Na\+/K\+.?ATPase',
    r'电压门控钠通道|voltage.gated sodium channels?',
    r'扩散系数|diffusion coefficient',
    r'光漂白|photobleaching',
    r'双亲性|双链磷脂|疏水效应', r'胆固醇', r'脂筏', r'糖萼', r'膜不对称',
    r'易化扩散|协助扩散', r'主动转运|主动运输', r'协同转运|同向转运', r'水通道蛋白',
    r'紧密连接', r'间隙连接', r'桥粒', r'整合素', r'黏着斑',
    r'内质网信号肽|信号识别颗粒|(?<![a-z])SRP(?![a-z])', r'高尔基体',
    r'COPII|COPⅡ', r'COPI(?!I)|COPⅠ(?!Ⅰ)', r'网格蛋白', r'溶酶体',
    r'微管', r'微丝', r'中间丝', r'驱动蛋白', r'动力蛋白', r'肌球蛋白',
    r'端粒酶', r'核糖体', r'剪接体', r'着丝粒', r'纺锤体',
))
_UNAVAILABLE = '暂无同概念且页码重叠的可用变式。'


def _first_answer(record):
    timestamps = []
    for event in record.get('events', ()):
        if event.get('kind') not in _ANSWER_KINDS:
            continue
        if not str(event.get('text') or '').strip():
            continue
        try:
            timestamps.append(datetime.fromisoformat(event['at']).date())
        except (KeyError, TypeError, ValueError):
            continue
    return min(timestamps, default=None)


def _items(pack):
    items = pack.get('items', ())
    if isinstance(items, dict):
        items = items.values()
    return {item['id']: item for item in items}


def _pages(item):
    pages = item.get('pages') or ()
    if isinstance(pages, (str, int)):
        pages = (pages,)
    return {str(page).strip() for page in pages if page is not None and str(page).strip()}


def _question(item):
    return re.sub(r'^\s*\d+[.、．]\s*', '', ' '.join(str(item.get('question') or '').casefold().split()))


def _concept_keys(item):
    question = _question(item)
    pages = _pages(item)
    return {(index, page) for index, pattern in enumerate(_CONCEPTS)
            if pattern.search(question) for page in pages}


def _frap_item(source):
    seed = crc32(source['id'].encode('utf-8'))
    baseline = 14 + 2 * (seed % 6)
    span = 48 + 2 * (seed % 8)
    step = 1 + seed % 3
    times = [t * step for t in (0, 2, 5, 10, 20, 40, 60)]
    slow = [round(baseline + span * f, 1) for f in (0, .12, .31, .5, .85, 1, 1)]
    fast = [round(baseline + 28 * f, 1) for f in (0, .5, .86, 1, 1, 1, 1)]
    high, rapid = ('甲', '乙') if seed % 2 else ('乙', '甲')
    series = {high: slow, rapid: fast}
    return dict(source, id='delayed:frap:' + source['id'], kind='读图题',
                question='两组样品在相同条件下漂白。哪组的恢复平台更高？哪组达到自身恢复幅度一半的时间更短？请写下读图依据。',
                curve={'times': times, 'series': series},
                reference='各组半恢复水平 = 漂白后起点 +（平台 − 起点）÷ 2。',
                answer=f'{high}组的平台更高（{slow[-1]:g}% 对 {fast[-1]:g}%）。'
                       f'{high}组在 {times[3]} s 达到自身半恢复水平 {slow[3]:g}%，'
                       f'{rapid}组在 {times[1]} s 达到 {fast[1]:g}%，因此{rapid}组半恢复时间更短。')


def chart(curve):
    """Render the same tabulated educational measurements as a labeled line chart."""
    times, series = curve['times'], curve['series']
    x = lambda t: 48 + 350 * t / times[-1]
    y = lambda value: 152 - 1.25 * value
    lines = []
    for label,color,dash in [('甲','#217c92',''),('乙','#bf6230','6 4')]:
        points = ' '.join(f'{x(t):.1f},{y(v):.1f}' for t,v in zip(times,series[label]))
        lines.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3" stroke-dasharray="{dash}"/>')
    ticks = ''.join(f'<text x="40" y="{y(v)+4}" text-anchor="end">{v}</text>' for v in (0,50,100))
    ticks += ''.join(f'<text x="{x(t)}" y="170" text-anchor="middle">{t}</text>' for t in times[::2])
    rows = ''.join(f'<tr><th>{label}（%）</th>' + ''.join(f'<td>{v:g}</td>' for v in series[label]) + '</tr>'
                   for label in ('甲','乙'))
    return ('<figure style="margin:1rem 0"><figcaption>模拟 FRAP 数据 · 甲为实线，乙为虚线</figcaption>'
            '<svg role="img" aria-label="两组相对荧光随时间的恢复曲线，精确值见下表" viewBox="0 0 425 198" '
            'style="display:block;width:100%;max-width:640px;background:white;color:#23323a" fill="currentColor">'
            '<text x="8" y="16" font-size="13">相对漂白前荧光强度（%）</text>'
            '<path d="M48 25V152H400" fill="none" stroke="currentColor"/>'
            + ticks + ''.join(lines) + '<text x="200" y="191">时间（s）</text></svg>'
            '<details><summary>查看曲线数值</summary><div style="overflow:auto"><table><thead><tr><th>时间（s）</th>'
            + ''.join(f'<th>{t}</th>' for t in times) + '</tr></thead><tbody>' + rows + '</tbody></table></div></details></figure>')


class _Variants:
    def __init__(self, items, state):
        self.items = items
        self.state = state
        seen_ids = {qid for qid, record in state.get('records', {}).items() if record.get('events')}
        for record in state.get('retests', {}).values():
            for event in record.get('events', ()):
                identifier = event.get('variant_id', '')
                if identifier.startswith('delayed:item:'):
                    seen_ids.update(parse_qs(identifier[len('delayed:item:'):]).get('item', ()))
        self.seen_questions = {_question(items[qid]) for qid in seen_ids if qid in items}
        self.by_concept = defaultdict(dict)
        for item in sorted(items.values(), key=lambda item: str(item['id'])):
            question = _question(item)
            if not question or not str(item.get('answer') or '').strip():
                continue
            for key in _concept_keys(item):
                choices = self.by_concept[key]
                choices.setdefault(question, item)

    def for_item(self, source):
        origin = source['id']
        if _FRAP.search(_question(source)):
            return _frap_item(source)
        question = _question(source)
        candidates = [candidate for key in _concept_keys(source)
                      for text, candidate in self.by_concept.get(key, {}).items()
                      if text != question and candidate['id'] != origin]
        def variant_id(item):
            return 'delayed:item:' + urlencode({'origin': origin, 'item': item['id']})
        pinned = {e.get('variant_id') for e in self.state.get('retests', {}).get(origin, {}).get('events', [])}
        existing = next((item for item in candidates if variant_id(item) in pinned), None)
        fresh = [item for item in candidates if _question(item) not in self.seen_questions]
        if not existing and not fresh:
            raise ValueError(_UNAVAILABLE)
        selected = existing or min(fresh, key=lambda item: str(item['id']))
        return dict(selected, id=variant_id(selected))


def _schedule(state, origin, today):
    original = _first_answer(state.get('records', {}).get(origin, {}))
    if original is None:
        return None, None
    due = original + timedelta(days=2)
    completed = _first_answer(state.get('retests', {}).get(origin, {}))
    if completed is not None:
        return 'completed', completed
    return ('due' if today >= due else 'upcoming'), due


def variant(pack, state, origin, today=None):
    today = date.today() if today is None else today
    items = _items(pack)
    if origin not in items:
        raise ValueError('找不到原题。')
    status, when = _schedule(state, origin, today)
    if status is None:
        raise ValueError('提交原题答案后才会安排延迟复测。')
    if status == 'upcoming':
        raise ValueError(f'延迟复测将于 {when.isoformat()} 开放。')
    return _Variants(items, state).for_item(items[origin])


def menu(course, stem, pack, state, today=None):
    today = date.today() if today is None else today
    items = _items(pack)
    if not state.get('records'):
        return ''
    variants = _Variants(items, state)
    groups = {'due': [], 'upcoming': [], 'completed': [], 'unavailable': []}
    for origin, item in items.items():
        status, when = _schedule(state, origin, today)
        if status is None:
            continue
        try:
            variants.for_item(item)
        except ValueError:
            available = False
        else:
            available = True
        groups[status if available else 'unavailable'].append((when, str(origin), item, available))

    if not any(groups.values()):
        return ''
    output = ['<section class="delayed-drill" aria-label="延迟复测"><h2>延迟复测</h2>']
    sections = (
        ('due', '可复测', '暂无到期复测。'),
        ('upcoming', '待开放', '暂无待开放复测。'),
        ('completed', '已完成', '暂无已完成复测。'),
        ('unavailable', '尚无合适的新题', ''),
    )
    for status, heading, empty in sections:
        if not groups[status]:
            continue
        output.append(f'<h3>{heading}</h3>')
        output.append('<ul style="overflow-wrap:anywhere">')
        for when, origin, item, available in sorted(groups[status], key=lambda row: row[:2]):
            label = escape(str(item.get('question') or origin).split('A.')[0][:85])
            timestamp = when.isoformat()
            date_label = {'due': '到期', 'upcoming': '开放', 'completed': '完成', 'unavailable': '原定'}[status]
            details = f'{date_label}日期 <time datetime="{timestamp}">{timestamp}</time>'
            if available and status in {'due', 'completed'}:
                query = urlencode({'course': course, 'stem': stem, 'qid': origin, 'origin': origin})
                href = escape('/_drill?' + query, quote=True)
                action = '开始复测' if status == 'due' else '回顾复测'
                label = f'<a href="{href}">{action}：{label}</a>'
            elif not available:
                details += '。' + _UNAVAILABLE
            output.append(f'<li>{label}<br>{details}</li>')
        output.append('</ul>')
    output.append('</section>')
    return ''.join(output)
