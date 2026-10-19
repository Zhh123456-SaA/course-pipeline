# -*- coding: utf-8 -*-
"""课程设计向导页面：AI 对话访谈 + 右侧答案摘要 + 生成提示词 md。

判据：../../.ai-memory/frontend-bookshelf-req.md 的后续设计（2026-10-19 第三轮）：
- 优先由现有 DeepSeek 引擎当向导，一次问 1~2 个问题；
- 右侧摘要栏逐项确认；点「生成提示词」才落盘；
- 引擎不可用时退回静态表单，仍然能生成 md；
- 不写账本；md 写到 `<库>\\课程包\\<课程名>.prompt.md`。
"""
from __future__ import annotations

import json

import design
import ui

CSS = """
.wizard{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(330px,.9fr);
  gap:16px;align-items:start;margin-top:20px}
.chat-panel{display:flex;flex-direction:column;gap:12px}
.chat-log{display:flex;flex-direction:column;gap:10px;height:430px;overflow:auto;
  padding:6px 2px;scroll-behavior:smooth}
.msg{max-width:92%;padding:10px 13px;border-radius:13px;font-size:14.5px;
  line-height:1.65;white-space:pre-wrap;overflow-wrap:anywhere}
.msg.assistant{align-self:flex-start;background:var(--card2);border:1px solid var(--line);
  border-bottom-left-radius:4px}
.msg.user{align-self:flex-end;background:var(--acc);color:#fff;
  border-bottom-right-radius:4px}
.chat-input{display:flex;gap:9px;align-items:flex-end}
.chat-input textarea{flex:1;min-height:76px;resize:vertical;padding:10px 12px;
  border:1px solid var(--line2);border-radius:11px;background:var(--card);color:var(--fg)}
.summary-panel{position:sticky;top:84px;max-height:calc(100vh - 108px);overflow:auto}
.summary-panel h3{margin:0 0 8px}
.checklist{display:grid;gap:6px;margin:8px 0;padding:0;list-style:none}
.checklist li{display:flex;gap:8px;align-items:flex-start;font-size:13px;color:var(--dim)}
.checklist li b{color:var(--fg);font-weight:650}
.summary-grid{display:grid;gap:10px}
.summary-grid .field{margin:0 0 4px}
.summary-grid label{font-size:12.5px}
.summary-grid input,.summary-grid select,.summary-grid textarea{padding:8px 10px;
  border-radius:8px;font-size:13.5px}
.summary-actions{display:flex;gap:9px;flex-wrap:wrap;margin-top:12px}
.prompt-result{margin-top:14px;border-top:1px dashed var(--line);padding-top:12px}
.prompt-result pre{max-height:300px;overflow:auto;background:var(--card2);
  border:1px solid var(--line);border-radius:10px;padding:10px 12px;
  font:12px/1.55 Consolas,"Microsoft YaHei",monospace;white-space:pre-wrap;
  overflow-wrap:anywhere;color:var(--dim)}
.mutedbox{background:var(--card2);border:1px solid var(--line);border-radius:11px;
  padding:11px 13px;color:var(--dim);font-size:13px}
@media(max-width:960px){
  .wizard{grid-template-columns:1fr}
  .summary-panel{position:static;max-height:none}
  .chat-log{height:340px}
}
"""


def _field(key: str, label: str, hint: str, value: object, *, kind: str = "text") -> str:
    val = ui.esc(value)
    if kind == "level":
        opts = "".join(
            '<option value="%s"%s>%s</option>'
            % (v, ' selected' if str(value) == v else '', label_one)
            for v, label_one in (("intro", "入门"), ("intermediate", "进阶"),
                                 ("advanced", "高级")))
        control = '<select data-key="%s">%s</select>' % (ui.esc(key), opts)
    elif kind == "int":
        low, high = (3, 12) if key == "units" else (10, 180)
        control = ('<input data-key="%s" type="number" min="%d" max="%d" value="%s">'
                   % (ui.esc(key), low, high, val))
    else:
        extra = ' list="subject-list"' if key == "subject" else ""
        control = ('<input data-key="%s" type="text" value="%s" maxlength="300"%s>'
                   % (ui.esc(key), val, extra))
    return ('<div class="field"><label for="ans-%s">%s</label>%s'
            '<small>%s</small></div>'
            % (ui.esc(key), ui.esc(label), control, ui.esc(hint)))


def _summary_form(engine_ok: bool) -> str:
    d = design.form_defaults()
    fields = [
        _field("subject", "学科", "例如：物理 / 生物 / 编程 / 线性代数", d["subject"]),
        _field("course", "课程名", "会作为学习库里的课程目录名", d["course"]),
        _field("goal", "学习目标", "学完能做什么；尽量具体", d["goal"]),
        _field("audience", "受众", "谁学？专业/年级/工作背景", d["audience"]),
        _field("prerequisites", "已有基础", "前置知识；没有可写“零基础”", d["prerequisites"]),
        _field("level", "目标水平", "入门 / 进阶 / 高级", d["level"], kind="level"),
        _field("units", "单元数", "3~12；默认 6~10", d["units"], kind="int"),
        _field("language", "课程语言", "默认中文", d["language"]),
        _field("minutes_per_unit", "每单元时长（分钟）", "10~180；默认 40",
               d["minutes_per_unit"], kind="int"),
        _field("interactive", "互动要求", "编程类/生物类可以写具体要求",
               d["interactive"]),
        _field("media", "媒体偏好", "SVG / 授权图片 / 都不要", d["media"]),
        _field("sources_pref", "指定教材/网课", "可不填；Codex 会自己搜权威来源",
               d["sources_pref"]),
        _field("extra", "额外要求", "可不填", d["extra"]),
    ]
    return ('<form id="summary-form" class="summary-grid"%s>%s'
            '<div class="summary-actions">'
            '<button class="btn gold" type="submit">生成提示词 md</button>'
            '<button class="btn ghost" type="button" id="resume-chat"%s>继续聊</button>'
            '<span class="hint" id="summary-status" aria-live="polite"></span>'
            '</div></form>'
            % (" hidden" if engine_ok else "", "".join(fields),
               "" if engine_ok else " hidden"))


def _checklist() -> str:
    rows = []
    for key, label, hint in design.ANSWER_FIELDS:
        rows.append('<li data-need="%s"><span>○</span><span><b>%s</b>'
                    '<br><span class="hint">%s</span></span></li>'
                    % (ui.esc(key), ui.esc(label), ui.esc(hint)))
    return '<ul class="checklist" id="checklist">%s</ul>' % "".join(rows)


def _chat_panel(engine_ok: bool, engine_why: str) -> str:
    notice = ""
    if not engine_ok:
        notice = ('<div class="mutedbox">AI 向导暂不可用（%s）。'
                  '先用右边的表单填写，同样能生成提示词；配好引擎后刷新即可聊天。'
                  '</div>' % ui.esc(engine_why or "没有探测到可用引擎"))
    return ('<section class="card chat-panel"%s>%s'
            '<div class="chat-log" id="chat-log" aria-live="polite"></div>'
            '<form class="chat-input" id="chat-form">'
            '<textarea id="chat-input" rows="3" maxlength="4000" '
            'placeholder="回答向导的问题；不想答的可以写“你定”"></textarea>'
            '<button class="btn" type="submit" id="chat-send">发送</button></form>'
            '<div class="actions"><button class="btn ghost" type="button" '
            'id="summary-btn">信息够了，生成摘要</button>'
            '<button class="btn ghost" type="button" id="reset-btn">重来</button>'
            '<span class="hint" id="chat-status" aria-live="polite"></span></div>'
            '</section>' % ("" if engine_ok else " hidden", notice))


_JS = r"""
(() => {
  const ENGINE_OK = %ENGINE%;
  const $ = id => document.getElementById(id);
  const log = $('chat-log'), input = $('chat-input'), chatForm = $('chat-form');
  const chatStatus = $('chat-status'), summaryForm = $('summary-form');
  const summaryStatus = $('summary-status'), promptBox = $('prompt-result');
  const promptText = $('prompt-text'), download = $('prompt-download');
  const copyBtn = $('prompt-copy'), storeKey = 'coursepipeline.design.v1';
  let messages = [];
  let busy = false;
  const confirmed = new Set();

  const post = async (path, body) => {
    const res = await fetch(path, {method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)});
    const j = await res.json();
    if (!j.ok) throw Error(j.msg || '操作未完成');
    return j;
  };
  const postRaw = async (path, body) => {
    const res = await fetch(path, {method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)});
    return await res.json();
  };
  const save = () => { try { localStorage.setItem(storeKey, JSON.stringify(messages)); } catch(e) {} };
  const clear = () => { try { localStorage.removeItem(storeKey); } catch(e) {} };

  function add(role, text){
    const row = document.createElement('div');
    row.className = 'msg ' + (role === 'user' ? 'user' : 'assistant');
    row.textContent = text;
    log.appendChild(row);
    log.scrollTop = log.scrollHeight;
    return row;
  }
  function setBusy(v){
    busy = v;
    ['chat-send', 'summary-btn', 'reset-btn'].forEach(id => {
      const el = $(id); if (el) el.disabled = v;
    });
  }
  function loadDraft(){
    try {
      const raw = localStorage.getItem(storeKey);
      if (!raw) return false;
      const got = JSON.parse(raw);
      if (!Array.isArray(got) || !got.length) return false;
      messages = got.filter(x => x && (x.role === 'user' || x.role === 'assistant')
        && typeof x.content === 'string').slice(-30);
      messages.forEach(m => add(m.role, m.content));
      return messages.length > 0;
    } catch(e) { return false; }
  }
  function greeting(){
    const text = '我是课程设计向导。先告诉我：你想学什么学科、课程名叫什么？'
      + '\n\n再说一句：学完这门课，你希望能做什么？';
    messages = [{role: 'assistant', content: text}];
    add('assistant', text); save();
  }

  if (ENGINE_OK) {
    if (!loadDraft()) greeting();
  }

  if (chatForm) chatForm.addEventListener('submit', async e => {
    e.preventDefault();
    if (busy) return;
    const text = input.value.trim();
    if (!text) return;
    input.value = '';
    messages.push({role: 'user', content: text}); add('user', text); save();
    setBusy(true); chatStatus.textContent = '向导正在想下一问…';
    try {
      const j = await post('/api/design-chat', {messages});
      messages.push({role: 'assistant', content: j.reply}); add('assistant', j.reply); save();
      chatStatus.textContent = '';
    } catch (err) {
      chatStatus.textContent = err.message;
      add('assistant', '（这一轮没接上：' + err.message + '）');
    } finally { setBusy(false); input.focus(); }
  });

  if ($('summary-btn')) $('summary-btn').addEventListener('click', async () => {
    if (busy) return;
    setBusy(true); chatStatus.textContent = '正在把对话整理成答案表…';
    try {
      const j = await post('/api/design-summary', {messages});
      fill(j.answers || {});
      summaryForm.hidden = false;
      chatStatus.textContent = '';
      if (j.missing && j.missing.length){
        summaryStatus.textContent = '还缺：' + j.missing.join('、') + '；可以继续聊，或直接在下面补。';
      } else {
        summaryStatus.textContent = '请核对右侧摘要；没问题就点「生成提示词 md」。';
      }
    } catch (err) {
      chatStatus.textContent = err.message;
      summaryForm.hidden = false;
      summaryStatus.textContent = 'AI 整理失败：' + err.message + '；可以直接在下面填。';
    } finally { setBusy(false); }
  });

  function fill(answers){
    const keys = ['subject','course','goal','audience','prerequisites','level','units',
      'language','minutes_per_unit','interactive','media','sources_pref','extra'];
    keys.forEach(k => {
      const el = summaryForm.querySelector('[data-key="' + k + '"]');
      if (el && Object.prototype.hasOwnProperty.call(answers, k)) {
        el.value = answers[k];
        if (String(el.value || '').trim()) confirmed.add(k);
      }
    });
    syncChecklist();
  }
  function readForm(){
    const out = {};
    summaryForm.querySelectorAll('[data-key]').forEach(el => { out[el.dataset.key] = el.value; });
    return out;
  }
  function syncChecklist(){
    if (!summaryForm) return;
    document.querySelectorAll('#checklist li').forEach(li => {
      const key = li.dataset.need;
      const el = summaryForm.querySelector('[data-key="' + key + '"]');
      const done = confirmed.has(key) && !!(el && String(el.value || '').trim());
      const mark = li.firstElementChild;
      if (mark) mark.textContent = done ? '✓' : '○';
      li.style.color = done ? 'var(--acc)' : '';
    });
  }
  if (summaryForm) {
    summaryForm.addEventListener('input', e => {
      const el = e.target.closest('[data-key]');
      if (el) confirmed.add(el.dataset.key);
      syncChecklist();
    });
    summaryForm.addEventListener('change', e => {
      const el = e.target.closest('[data-key]');
      if (el) confirmed.add(el.dataset.key);
      syncChecklist();
    });
    syncChecklist();
  }

  if ($('resume-chat')) $('resume-chat').addEventListener('click', () => {
    summaryForm.hidden = true;
    if (input) input.focus();
  });

  if ($('reset-btn')) $('reset-btn').addEventListener('click', () => {
    if (!window.confirm('清空这次访谈和草稿？')) return;
    messages = []; log.textContent = ''; summaryForm.hidden = true;
    promptBox.hidden = true; clear(); confirmed.clear(); syncChecklist();
    if (ENGINE_OK) greeting();
  });

  if (summaryForm) summaryForm.addEventListener('submit', async e => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); summaryStatus.textContent = '正在生成提示词…';
    try {
      let j = await postRaw('/api/design-prompt', {answers: readForm()});
      if (!j.ok && j.exists) {
        const over = window.confirm(j.msg + '\n\n点“确定”覆盖，点“取消”另存为带时间戳的文件。');
        j = await postRaw('/api/design-prompt',
          {answers: readForm(), overwrite: over, rename: !over});
      }
      if (!j.ok) throw Error(j.msg || '生成失败');
      promptText.textContent = j.content;
      download.href = j.download_url;
      download.setAttribute('download', j.filename);
      promptBox.hidden = false;
      summaryStatus.textContent = '已保存：' + j.path;
      promptBox.scrollIntoView({block: 'nearest', behavior: 'smooth'});
    } catch (err) {
      summaryStatus.textContent = err.message;
    } finally { setBusy(false); }
  });

  if (copyBtn) copyBtn.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(promptText.textContent);
      copyBtn.textContent = '已复制';
      setTimeout(() => { copyBtn.textContent = '复制全文'; }, 1500);
    } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = promptText.textContent;
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); copyBtn.textContent = '已复制'; } catch (e2) {}
      document.body.removeChild(ta);
    }
  });
})();
"""


def render_page(library_root: str, engine_ok: bool, engine_why: str = "",
                subjects: list[str] | None = None) -> str:
    """课程设计向导页。engine_ok=False 时隐藏对话，直接给静态表单。"""
    subjects = subjects or []
    options = "".join('<option value="%s"></option>' % ui.esc(s) for s in subjects)
    body = [
        '<div class="pagehead"><span class="kicker">课程设计向导</span>',
        '<h1>AI 生成新课程</h1>',
        '<p class="lead">先由学习库里的 AI 向导问你几个问题；确认摘要后，'
        '生成一份 <code>.prompt.md</code>，你交给 Codex / GPT 去联网设计课程。</p>',
        '<p class="hint">这一步**不调用联网搜索、不生成课程内容**：向导只负责问清楚；'
        '真正查全球课程/教材/YouTube/GitHub 的是拿到提示词之后的 Codex。'
        '<a href="/_import">已有课件？去导入 · 边看边答 →</a></p></div>',
        '<datalist id="subject-list">%s</datalist>' % options,
        '<div class="wizard">', _chat_panel(engine_ok, engine_why),
        '<aside class="card summary-panel"><span class="kicker">已确认</span>'
        '<h3>课程摘要</h3>'
        '<p class="hint">AI 问到的内容会逐项填进来；也可以直接在表里改。'
        '标了「必填」的四项不能空。</p>',
        _checklist(), _summary_form(engine_ok),
        '<div class="prompt-result" id="prompt-result" hidden>',
        '<h3>提示词 md 已生成</h3>',
        '<p class="hint">把它交给 Codex / GPT；不要直接改 JSON 课程包。</p>',
        '<div class="actions"><a class="btn" id="prompt-download" href="#" download>下载 md</a>'
        '<button class="btn ghost" type="button" id="prompt-copy">复制全文</button></div>',
        '<pre id="prompt-text" style="margin-top:10px"></pre></div>',
        '</aside></div>',
        '<script>%s</script>' % (_JS.replace("%ENGINE%", "true" if engine_ok else "false")),
        ui.footer("<span>答案只存浏览器本地，不写账本；提示词写到 课程包\\ 目录</span>"),
    ]
    return ui.page("AI 生成新课程", "shelf", "".join(body), crumb="AI 生成课程",
                   engine_ok=engine_ok, engine_why=engine_why, css=CSS)
