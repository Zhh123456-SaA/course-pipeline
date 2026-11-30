"""Inline answer forms for the existing course exercise list."""
from html import escape

import drill
import exercise_inputs


def row(course, stem, item, state):
    qid = item['id']
    events = state['records'].get(qid, {}).get('events', [])
    history = drill.history_rows(events)
    attempts = [e for e in history if e['kind'] in ('first', 'assisted', 'correction')]
    feedback = bool(attempts) or any(e['kind'] == 'reveal' for e in events)
    last = attempts[-1] if attempts else None
    prompt, control = exercise_inputs.question(item, 'answer-'+qid, last['text'] if last else '')
    revision = drill.sheet_revision(state, qid)
    fields = dict(course=course, stem=stem, qid=qid, surface='sheet', revision=revision, version=state['edition'])
    hidden = ''.join(f'<input type="hidden" name="{k}" value="{escape(v)}">' for k,v in fields.items())
    history_label = f'作答记录（{len(history)}）'
    form = (f'<form class="sheet-form" method="post" action="/api/drill" data-revision="{escape(revision)}"'
            f' data-feedback="{int(feedback)}">{hidden}{control}<div class="sheet-actions">'
            f'<button class="btn" name="action" value="answer">{"提交订正" if feedback else "提交答案"}</button>'
            '<noscript><button name="action" value="preview" formnovalidate>记录并查看答案</button></noscript>'
            f'<span class="sheet-status" role="status">{escape(last["label"]) if last else ""}</span>'
            '</div></form>'
            f'<details class="sheet-history"{"" if history else " hidden"}><summary>{history_label}</summary>'
            f'<ol>{drill.history_list(history)}</ol></details>')
    return prompt, form


CSS = """
.sheet-form{max-width:48rem;margin:10px 0}.sheet-form fieldset{border:0;margin:0;padding:0}
.sheet-form legend,.sheet-form>label{display:block;color:var(--dim);font-size:.92rem;margin:.35rem 0}
.sheet-form fieldset label{display:flex;gap:.7rem;align-items:baseline;min-height:42px;box-sizing:border-box;
 padding:.48rem .7rem;margin:4px 0;border:1px solid var(--line);border-radius:8px;cursor:pointer}
.sheet-form fieldset label:has(:checked){border-color:var(--acc);background:var(--card2)}
.sheet-form fieldset input{flex:none;accent-color:var(--acc)}.sheet-form span{overflow-wrap:anywhere}
.sheet-form textarea{box-sizing:border-box;width:100%;padding:.65rem;font:inherit;color:var(--fg);
 background:var(--card);border:1px solid var(--line);border-radius:8px;resize:vertical}
.sheet-actions{display:flex;align-items:center;flex-wrap:wrap;gap:.8rem;margin:10px 0}
.sheet-status,.sheet-history time{color:var(--dim)}.sheet-history summary{cursor:pointer;width:fit-content}
.sheet-history li{margin:.5rem 0}.sheet-history .drill-copy{white-space:pre-wrap;overflow-wrap:anywhere}
"""

SCRIPT = """
<script>
(() => {
  const progress = document.querySelector('#sheet-progress');
  const inFlight = new WeakMap();
  const seen = new WeakSet();
  function paint(form, result) {
    form.dataset.revision = form.elements.revision.value = result.revision;
    const row = form.closest('.exercise-row');
    const history = row.querySelector('.sheet-history');
    history.hidden = !result.history.length;
    history.querySelector('summary').textContent = '作答记录（'+result.history.length+'）';
    const entries = result.history.map(record => {
      const li = document.createElement('li');
      const time = document.createElement('time');
      const copy = document.createElement('div');
      time.textContent = record.at;
      copy.className = 'drill-copy';
      copy.textContent = record.text;
      li.append(time, ' '+record.label, copy);
      return li;
    });
    history.querySelector('ol').replaceChildren(...entries);
    form.dataset.feedback = '1';
    form.querySelector('[value=answer]').textContent = '提交订正';
    if (result.generation >= Number(progress.dataset.generation)) {
      progress.dataset.generation = result.generation;
      progress.querySelector('strong').textContent = result.answered;
    }
    return result.history.at(-1)?.label || '';
  }
  async function send(form, action) {
    const data = new FormData(form);
    const payload = Object.fromEntries(data);
    payload.action = action;
    payload.text = data.getAll('choice').join('') || (data.get('text') || '').trim();
    delete payload.choice;
    // The native submit buttons are named action and shadow the form's action property.
    const response = await fetch(form.getAttribute('action'), {method:'POST', keepalive:action==='preview',
      headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
    const result = await response.json();
    if (!response.ok || !result.ok) throw Error(result.stale
      ? '本题已有更新，请刷新页面核对记录。' : (result.msg || '保存失败，请重试。'));
    return result;
  }
  function preview(row) {
    const form = row.querySelector('.sheet-form');
    if (!form) return Promise.resolve(true);
    if (inFlight.has(form)) return inFlight.get(form);
    if (form.dataset.feedback === '1') return Promise.resolve(true);
    seen.add(form);
    const status = form.querySelector('.sheet-status');
    const task = send(form, 'preview').then(result => {
      paint(form, result);
      status.textContent = '已记录查看答案';
      return true;
    }).catch(error => {
      status.textContent = '查看记录未能保存。'+error.message;
      return false;
    }).finally(() => inFlight.delete(form));
    inFlight.set(form, task);
    return task;
  }
  document.addEventListener('toggle', event => {
    if (event.target.matches('.exercise-answer') && event.target.open)
      preview(event.target.closest('.exercise-row'));
  }, true);
  document.addEventListener('click', async event => {
    const link = event.target.closest('.exercise-practice');
    if (!link) return;
    const row = link.closest('.exercise-row');
    if (!seen.has(row.querySelector('.sheet-form')) && !row.querySelector('.exercise-answer').open) return;
    event.preventDefault();
    if (await preview(row)) location.assign(link.href);
  });
  document.addEventListener('submit', async event => {
    const form = event.target;
    if (!form.matches('.sheet-form')) return;
    event.preventDefault();
    const button = form.querySelector('[value=answer]');
    if (button.disabled) return;
    const row = form.closest('.exercise-row');
    const detail = row.querySelector('.exercise-answer');
    const status = form.querySelector('.sheet-status');
    if (!new FormData(form).get('choice') && !form.elements.text?.value.trim()) {
      status.textContent = '请先选择或填写答案。';
      return;
    }
    button.disabled = true;
    try {
      if ((detail.open || seen.has(form)) && !await preview(row)) return;
      status.textContent = '正在保存…';
      const result = await send(form, 'answer');
      status.textContent = '已保存 · '+paint(form, result);
      detail.open = true;
    } catch (error) {
      status.textContent = '未能确认保存。'+error.message;
    } finally { button.disabled = false; }
  });
})();
</script>
"""
