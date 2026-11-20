"""Self-reported review marks for one subject's exercise sets."""
import threading
from html import escape
from urllib.parse import urlencode

from ledger import atomic_write_json, load_json
import selfstudy

LOCK = threading.Lock()
LABELS = {'': '全部', 'unfamiliar': '不熟悉', 'passed': '过关', 'unmarked': '未标记'}
MARKS = ('passed', 'unfamiliar')


def _path(lib, course):
    return selfstudy.contained(selfstudy.course_dir(lib, course), '.ledger', 'exercise_marks.json')


def _read(path):
    data = load_json(str(path), {'version': 1, 'sets': {}})
    if (not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != 1
            or not isinstance(data.get('sets'), dict)):
        raise ValueError('复习标记记录格式有误')
    for marks in data['sets'].values():
        if not isinstance(marks, dict) or any(value not in MARKS for value in marks.values()):
            raise ValueError('复习标记记录格式有误')
    return data


def load(lib, course, stem):
    selfstudy.component(stem)
    with LOCK:
        return _read(_path(lib, course))['sets'].get(stem, {})


def save(lib, course, stem, qid, status):
    import exercises
    selfstudy.component(course)
    selfstudy.component(stem)
    if not isinstance(qid, str) or not exercises.ID.fullmatch(qid) or status not in ('', *MARKS):
        raise ValueError('无效的题号或复习标记')
    pack = exercises.load_pack(lib, course, stem)
    if not pack or not any(item['id'] == qid for item in pack['items']):
        raise ValueError('当前题集没有这道题')
    path = _path(lib, course)
    with LOCK:
        data = _read(path)
        marks = data['sets'].get(stem, {})
        if marks.get(qid, '') != status:
            if status:
                marks[qid] = status
            else:
                marks.pop(qid)
            if marks:
                data['sets'][stem] = marks
            else:
                data['sets'].pop(stem, None)
            atomic_write_json(str(path), data)
    return {'ok': True, 'status': status}


def bar(base, course, stem, active, marks, items, params):
    counts = dict.fromkeys(LABELS, 0)
    counts[''] = len(items)
    for item in items:
        counts[marks.get(item['id'], 'unmarked')] += 1
    links = []
    for value, label in LABELS.items():
        query = {k: v for k, v in params.items() if v}
        if value:
            query['review'] = value
        href = base + ('?' + urlencode(query) if query else '')
        current = ' aria-current="page"' if active == value else ''
        links.append(f'<a href="{escape(href)}" data-view="{value}"{current}>{label} '
                     f'<span data-count>{counts[value]}</span></a>')
    return (f'<nav class="exercise-review-bar" aria-label="按复习标记筛选" data-course="{escape(course)}" '
            f'data-stem="{escape(stem)}" data-active="{active}">' + ''.join(links) + '</nav>')


def row(qid, status):
    buttons = []
    for value in MARKS:
        pressed = str(status == value).lower()
        buttons.append(f'<button type="button" data-mark="{value}" aria-pressed="{pressed}">'
                       f'{LABELS[value]}</button>')
    return (f'<div class="exercise-mark-row" role="group" aria-label="本题复习标记" data-qid="{escape(qid)}" '
            f'data-status="{escape(status)}">' + ''.join(buttons)
            + '<span class="mark-message" role="status" aria-live="polite"></span></div>')


CSS = """
.exercise-review-bar,.exercise-mark-row{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.exercise-review-bar{margin:18px 0 8px}
.exercise-review-bar a,.exercise-mark-row button{display:inline-flex;align-items:center;justify-content:center;
  gap:6px;min-height:44px;padding:6px 13px;border:1px solid var(--line);border-radius:8px;background:var(--card);
  color:var(--fg);text-decoration:none;font:inherit;box-sizing:border-box}
.exercise-review-bar a[aria-current="page"]{border-color:var(--acc);color:var(--acc);font-weight:700}
.exercise-review-bar [data-count]{font-size:.84em;font-variant-numeric:tabular-nums}
.exercise-mark-row button{cursor:pointer}
.exercise-mark-row button[aria-pressed="true"]{font-weight:700;border-color:var(--acc);color:var(--acc);background:var(--card2)}
.exercise-mark-row button[aria-pressed="true"]::before{content:"✓";font-weight:bold}
.exercise-mark-row button:disabled{opacity:.65}.mark-message{font-size:14px;color:var(--dim)}
.mark-message[data-error]{color:var(--fg);font-weight:600}
.exercise-review-bar a:focus-visible,.exercise-mark-row button:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
@media(max-width:520px){.exercise-review-bar{gap:5px}.exercise-review-bar a{padding:5px 9px}}
"""
SCRIPT = r"""
<script>
(()=>{
  const bar=document.querySelector('.exercise-review-bar');
  const count=document.querySelector('.exercise-count');
  if(!bar || !count) return;
  window.addEventListener('pageshow',event=>{if(event.persisted)location.reload()});
  const links=Array.from(bar.querySelectorAll('[data-view]'));
  const active=bar.dataset.active;
  const focused=count.textContent.includes('正在返回原题');
  function bump(view,delta){
    const counter=links.find(a=>a.dataset.view===view).querySelector('[data-count]');
    counter.textContent=Number(counter.textContent)+delta;
  }
  function advance(article){
    const next=(article.nextElementSibling?.matches('.exercise-row') ? article.nextElementSibling :
                article.previousElementSibling?.closest('.exercise-row'));
    article.remove();
    const left=document.querySelectorAll('.exercise-row').length;
    count.textContent=count.textContent.replace(/当前\s+\d+/, '当前 '+left);
    if(!left){
      const empty=document.createElement('p'); empty.className='empty';
      empty.textContent='当前筛选下已没有题目。'; count.after(empty);
    }
    (next?.querySelector('.exercise-mark-row button') || bar.querySelector('[aria-current]'))?.focus({preventScroll:true});
  }
  document.addEventListener('click', async event=>{
    const button=event.target.closest('button[data-mark]');
    if(!button)return;
    const group=button.closest('.exercise-mark-row');
    if(!group || group.hasAttribute('aria-busy'))return;
    const old=group.dataset.status;
    const desired=old===button.dataset.mark ? '' : button.dataset.mark;
    const buttons=group.querySelectorAll('button');
    const message=group.querySelector('.mark-message');
    group.setAttribute('aria-busy','true');
    buttons.forEach(b=>{b.disabled=true});
    delete message.dataset.error;message.textContent='保存中…';
    try{
      const response=await fetch('/api/exercise-mark',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({course:bar.dataset.course,stem:bar.dataset.stem,qid:group.dataset.qid,status:desired})});
      const result=await response.json();
      if(!response.ok || !result.ok || result.status!==desired)throw new Error('save');
      group.dataset.status=desired;
      buttons.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mark===desired)));
      bump(old || 'unmarked',-1);bump(desired || 'unmarked',1);
      message.textContent=desired ? '已保存' : '已撤销';
      if(active && active!==(desired || 'unmarked') && !focused)advance(group.closest('.exercise-row'));
    }catch(error){
      message.dataset.error='';message.textContent='未保存，请重试';
    }finally{
      buttons.forEach(b=>{b.disabled=false});group.removeAttribute('aria-busy');
      if(group.isConnected && document.activeElement===document.body)button.focus({preventScroll:true});
    }
  });
})();</script>
"""
