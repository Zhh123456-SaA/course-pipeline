# -*- coding: utf-8 -*-
"""课程设计工作台，支持导入主材料、生成 Astra 提示词和预览课程包。"""
from __future__ import annotations

import design
import design_materials
import ui

CSS = """
.wizard{display:grid;gap:16px;align-items:start}
.chat-panel{display:flex;flex-direction:column;gap:12px}
.chat-log{display:flex;flex-direction:column;gap:10px;height:200px;overflow:auto;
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
.summary-grid{display:grid;gap:10px}
.summary-grid .field{margin:0 0 4px}
.summary-grid label{font-size:12.5px}
.summary-grid input,.summary-grid select,.summary-grid textarea{padding:8px 10px;
  border-radius:8px;font-size:13.5px}
.summary-actions{display:flex;gap:9px;flex-wrap:wrap;margin-top:12px}
.prompt-result pre{max-height:300px;overflow:auto;background:var(--card2);
  border:1px solid var(--line);border-radius:10px;padding:10px 12px;
  font:12px/1.55 Consolas,"Microsoft YaHei",monospace;white-space:pre-wrap;
  overflow-wrap:anywhere;color:var(--dim)}
.mutedbox{background:var(--card2);border:1px solid var(--line);border-radius:11px;
  padding:11px 13px;color:var(--dim);font-size:13px}
.designhead,.wizard,.prompt-result,.pack-import{max-width:1050px;margin-left:auto;margin-right:auto}
.designhead .lead{max-width:65ch}.designhead h1{margin-bottom:6px}
.wizard{grid-template-columns:minmax(0,1.15fr) minmax(300px,.85fr);margin-top:18px}
.wizard h2,.pack-import h2,.prompt-result h2{margin:0 0 10px;font-size:20px}
.material-stack{min-width:0;display:grid;gap:16px}.source-actions,.source-entry{
  display:flex;flex-wrap:wrap;align-items:center;gap:8px}.source-entry{margin:8px 0}
.source-entry input{min-width:0;flex:1;padding:9px;background:var(--card);color:var(--fg);border:1px solid var(--line2);border-radius:8px}
.source-actions button,.source-entry button,.pack-import button{min-height:42px}.source-actions{margin:12px 0 8px}
.material-listing{padding:0;list-style:none;margin:8px 0}.material-listing li{display:flex;align-items:center;gap:8px;
  padding:9px 0;border-bottom:1px solid var(--line)}.material-listing li>div{flex:1;min-width:0;overflow-wrap:anywhere}
.material-listing small{display:block;color:var(--dim)}.remove-src{border:0;background:transparent;color:var(--acc);padding:8px;cursor:pointer}
.material-status,.prompt-result code,.pack-import{overflow-wrap:anywhere}
.material-status:empty{display:none}.material-stack details>summary,.pack-import>summary,details.options>summary{cursor:pointer;font-weight:650;padding:8px 0}
.summary-grid .field{min-width:0}
.summary-grid input,.summary-grid select{width:100%;min-width:0}.options .field{margin:10px 0}
.prompt-result{margin-top:18px}.prompt-result code{white-space:pre-wrap}
.pack-import{margin-top:18px}.pack-import .actions{margin-top:10px}.pack-import a{margin-left:6px}
.wizard [hidden],.designhead [hidden],.prompt-result[hidden],.pack-import [hidden]{display:none!important}
@media(max-width:780px){.wizard{grid-template-columns:minmax(0,1fr)}
 .chat-input{flex-wrap:wrap}.source-actions button{flex:1}.wizard .card,.pack-import{padding:16px}}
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
    control = control.replace('data-key=', 'id="ans-' + key + '" ' +
                              ('required ' if key in design.REQUIRED else '') + 'data-key=', 1)
    return ('<div class="field"><label for="ans-%s">%s</label>%s'
            '<small>%s</small></div>'
            % (ui.esc(key), ui.esc(label), control, ui.esc(hint)))


def _summary_form() -> str:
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
    return ('<form id="summary-form" class="summary-grid">%s'
            '<details class="options"><summary>基础、课时与资源偏好</summary>%s</details>'
            '<div class="summary-actions">'
            '<button class="btn" type="submit" id="make-brief">生成 Astra 提示词</button>'
            '<span class="hint" id="summary-status" aria-live="polite"></span>'
            '</div></form>'
            % ("".join(fields[:4]), "".join(fields[4:])))


def _materials_panel() -> str:
    books = ",".join(sorted(design_materials.BOOK))
    videos = ",".join(sorted(design_materials.VIDEO | design_materials.CAPTIONS))
    return f'''<section class="card"><h2>教材与视频</h2>
    <p class="hint">选择一本教材或多集视频。加入同名字幕，可以把讲解定位到具体秒数。</p>
    <div class="source-actions"><button class="btn" type="button" id="pick-book">选择教材</button>
    <button class="btn ghost" type="button" id="pick-video">选择视频或字幕</button></div>
    <input type="file" accept="{books}" multiple id="book-files" hidden>
    <input type="file" accept="{videos}" multiple id="video-files" hidden>
    <p class="hint">PDF、TXT、Markdown · 常见视频格式、SRT、VTT</p>
    <details id="link-entry"><summary>添加网课或播放列表链接</summary>
    <form id="source-link" class="source-entry"><input aria-label="网课链接" type="url" required
    placeholder="粘贴公开视频或播放列表网址"><button class="btn ghost">添加</button></form></details>
    <ul id="material-list" class="material-listing"></ul><p id="material-status" class="hint material-status" role="status"></p></section>'''


def _chat_panel(engine_ok: bool, engine_why: str) -> str:
    if not engine_ok:
        return '<div class="mutedbox">AI 向导暂不可用。仍可填写课程目标并生成 Astra 提示词。</div>'
    return ('<details class="card chat-panel"><summary>和 AI 讨论学习目标</summary>'
            '<div class="chat-log" id="chat-log" aria-live="polite"></div>'
            '<form class="chat-input" id="chat-form">'
            '<textarea id="chat-input" rows="3" maxlength="4000" '
            'placeholder="回答向导的问题；不想答的可以写“你定”"></textarea>'
            '<button class="btn" type="submit" id="chat-send">发送</button></form>'
            '<div class="actions"><button class="btn ghost" type="button" '
            'id="summary-btn">信息够了，生成摘要</button>'
            '<span class="hint" id="chat-status" aria-live="polite"></span></div>'
            '</details>')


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
  let sources = [];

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
  const save = () => { try {
    localStorage.setItem(storeKey, JSON.stringify({messages, sources, answers:readForm()}));
  } catch(e) {} };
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
    ['chat-send', 'summary-btn', 'reset-btn', 'pick-book', 'pick-video', 'make-brief'].forEach(id => {
      const el = $(id); if (el) el.disabled = v;
    });
    $('source-link').querySelector('button').disabled=v;
    for(const button of $('material-list').querySelectorAll('button'))button.disabled=v;
  }
  function loadDraft(){
    try {
      const raw = localStorage.getItem(storeKey);
      if (!raw) return false;
      const got = JSON.parse(raw);
      sources = Array.isArray(got.sources) ? got.sources.filter(x=>x && typeof x.id === 'string') : [];
      if (got.answers) fill(got.answers);
      renderSources();
      const previous = Array.isArray(got) ? got : got.messages || [];
      messages = previous.filter(x => x && (x.role === 'user' || x.role === 'assistant')
        && typeof x.content === 'string').slice(-30);
      if(log) messages.forEach(m => add(m.role, m.content));
      return messages.length > 0;
    } catch(e) { return false; }
  }
  function greeting(){
    const text = '我是课程设计向导。先告诉我：你想学什么学科、课程名叫什么？'
      + '\n\n再说一句：学完这门课，你希望能做什么？';
    messages = [{role: 'assistant', content: text}];
    add('assistant', text); save();
  }

  function renderSources(){
    const list=$('material-list');
    list.replaceChildren();
    for(const s of sources){
      const row=document.createElement('li'), label=document.createElement('div');
      const title=document.createElement('b'), detail=document.createElement('small');
      title.textContent=s.name; detail.textContent=s.detail;
      label.append(title,detail);
      const remove=document.createElement('button');
      remove.type='button'; remove.className='remove-src'; remove.textContent='移除';remove.disabled=busy;
      remove.setAttribute('aria-label','移除 '+s.name);
      remove.onclick=()=>{sources=sources.filter(x=>x.id!==s.id);renderSources();save();promptBox.hidden=true;};
      row.append(label,remove);list.append(row);
    }
  }
  function attach(s){
    if(!sources.some(x=>x.id===s.id)) sources.push(s);
    renderSources();save();promptBox.hidden=true;
  }
  for(const [pick, fileId] of [['pick-book','book-files'],['pick-video','video-files']]){
    $(pick).onclick=()=>$(fileId).click();
    $(fileId).onchange=async()=>{
      const files=Array.from($(fileId).files).sort((a,b)=>a.name.localeCompare(b.name,'zh-CN',{numeric:true}));
      if(!files.length)return;
      setBusy(true);
      const errors=[];
      try{
        for(const [i,f] of files.entries()){
          $('material-status').textContent='正在读取 '+(i+1)+' / '+files.length+' · '+f.name;
          try{
            const res=await fetch('/api/design-material?'+new URLSearchParams({name:f.name}),{
              method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f});
            const j=await res.json();if(!j.ok)throw Error(j.msg);attach(j.material);
          }catch(err){errors.push(f.name+'：'+err.message);}
        }
        $('material-status').textContent=errors.length ? errors.join('；') : '已读取，可继续填写课程目标。';
      }finally{$(fileId).value='';setBusy(false);}
    };
  }
  $('source-link').onsubmit=async ev=>{
    ev.preventDefault();if(busy)return;
    const field=ev.currentTarget.querySelector('input');
    setBusy(true);
    try{const j=await post('/api/design-link',{url:field.value.trim()});attach(j.material);
      field.value='';$('material-status').textContent='已加入链接，Astra 设计时会核对分集。';
    }catch(err){$('material-status').textContent=err.message;}finally{setBusy(false);}
  };
  if (!loadDraft() && ENGINE_OK) greeting();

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
      promptBox.hidden=true;save();
      summaryForm.hidden = false;
      chatStatus.textContent = '';
      if (j.missing && j.missing.length){
        summaryStatus.textContent = '还缺：' + j.missing.join('、') + '；可以继续聊，或直接在下面补。';
      } else {
        summaryStatus.textContent = '请核对课程目标，确认后点「生成 Astra 提示词」。';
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
      }
    });
  }
  function readForm(){
    const out = {};
    summaryForm.querySelectorAll('[data-key]').forEach(el => { out[el.dataset.key] = el.value; });
    return out;
  }
  summaryForm.addEventListener('input', ()=>{promptBox.hidden=true; save();});

  if ($('reset-btn')) $('reset-btn').addEventListener('click', () => {
    if (!window.confirm('清空本次选择的材料、目标和访谈？')) return;
    messages = []; if(log)log.textContent = ''; sources=[]; renderSources();summaryForm.reset();
    promptBox.hidden = true; clear();summaryStatus.textContent='';$('material-status').textContent='';
    if (ENGINE_OK) greeting();
  });

  if (summaryForm) summaryForm.addEventListener('submit', async e => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); summaryStatus.textContent = '正在生成提示词…';
    try {
      const data={answers:readForm(),materials:sources.map(s=>s.id)};
      let j = await postRaw('/api/design-prompt', data);
      if (!j.ok && j.exists) {
        const over = window.confirm(j.msg + '\n\n点“确定”覆盖，点“取消”另存为带时间戳的文件。');
        j = await postRaw('/api/design-prompt',
          {...data, overwrite: over, rename: !over});
      }
      if (!j.ok) throw Error(j.msg || '生成失败');
      promptText.textContent = j.content;
      download.href = j.download_url;
      download.setAttribute('download', j.filename);
      $('astra-command').textContent=j.command;
      promptBox.hidden = false;
      summaryStatus.textContent = '已保存：' + j.path;
      promptBox.scrollIntoView({block: 'nearest', behavior: 'smooth'});
    } catch (err) {
      summaryStatus.textContent = err.message;
    } finally { setBusy(false); }
  });

  async function copyText(button, value){
    const previous=button.textContent;
    try {
      await navigator.clipboard.writeText(value);
      button.textContent = '已复制';
    } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = value;
      document.body.appendChild(ta); ta.select();
      try { if(document.execCommand('copy'))button.textContent = '已复制'; } catch (e2) {}
      document.body.removeChild(ta);
    }
    setTimeout(()=>{button.textContent=previous;},1500);
  }
  copyBtn.onclick=()=>copyText(copyBtn,promptText.textContent);
  $('command-copy').onclick=()=>copyText($('command-copy'),$('astra-command').textContent);
  const packFile=$('pack-file'), packStatus=$('pack-status'), confirmPack=$('pack-confirm');
  let preview=null;
  async function packRequest(action,file){
    const r=await fetch('/api/pack-'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:file});
    const j=await r.json();if(!j.ok)throw Error(j.msg);return j;
  }
  packFile.onchange=async()=>{
    const file=packFile.files[0];preview=null;confirmPack.hidden=true;$('pack-open').hidden=true;
    $('pack-outline').textContent='';if(!file)return;
    packStatus.textContent='正在读取课程包…';packFile.disabled=true;
    try{const j=await packRequest('preview',file);preview=file;
      packStatus.textContent=j.title+' · '+j.units.length+' 个单元 · '+j.questions+' 道题 · '+j.sources+' 项来源';
      $('pack-outline').textContent=j.units.join(' / ');confirmPack.hidden=false;
    }catch(err){packStatus.textContent=err.message;}finally{packFile.disabled=false;}
  };
  confirmPack.onclick=async()=>{
    if(!preview)return;confirmPack.disabled=true;packFile.disabled=true;
    try{const j=await packRequest('import',preview);const open=$('pack-open');open.href=j.url;open.hidden=false;
      confirmPack.hidden=true;packStatus.textContent=j.duplicate?'这份课程已在书架中。':'已加入课程库。';
    }catch(err){packStatus.textContent=err.message;}finally{confirmPack.disabled=false;packFile.disabled=false;}
  };
})();
"""


def render_page(library_root: str, engine_ok: bool, engine_why: str = "",
                subjects: list[str] | None = None) -> str:
    """从材料或学习目标开始，两种模式均可直接生成 Astra 任务书。"""
    subjects = subjects or []
    options = "".join('<option value="%s"></option>' % ui.esc(s) for s in subjects)
    body = [
        '<div class="pagehead designhead"><h1>课程设计向导</h1>',
        '<p class="lead">用教材、视频或学习目标准备任务书，交给 Codex Astra 设计课程。</p></div>',
        '<datalist id="subject-list">%s</datalist>' % options,
        '<div class="wizard"><div class="material-stack">', _materials_panel(),
        _chat_panel(engine_ok, engine_why), '</div>',
        '<section class="card summary-panel"><h2>课程目标</h2>', _summary_form(),
        '<button class="remove-src" type="button" id="reset-btn">清空本次草稿</button></section></div>',
        '<section class="card prompt-result" id="prompt-result" hidden><h2>交给 Codex Astra</h2>',
        '<p>在本机 Codex 中选择 GPT-6-Astra，复制任务书开始设计。也可以在 PowerShell 运行下方命令。</p>',
        '<div class="actions"><button class="btn" type="button" id="prompt-copy">复制任务书</button>'
        '<a class="btn ghost" id="prompt-download" href="#" download>下载提示词 md</a></div>',
        '<details><summary>启动命令与任务书预览</summary><code id="astra-command"></code> '
        '<button class="btn ghost" type="button" id="command-copy">复制启动命令</button>',
        '<pre id="prompt-text"></pre></details></section>',
        '<details class="card pack-import" id="pack-import"><summary>打开 Astra 生成的课程包</summary>',
        '<p>选择 .coursepack.json，核对单元和题量后即可加入课程库。</p>',
        '<input id="pack-file" type="file" accept=".json" aria-label="选择课程包">',
        '<p id="pack-status" role="status"></p><p id="pack-outline" class="hint"></p>',
        '<div class="actions"><button class="btn" id="pack-confirm" hidden>确认加入课程库</button>',
        '<a class="btn" id="pack-open" hidden>打开课程</a></div></details>',
        '<script>%s</script>' % (_JS.replace("%ENGINE%", "true" if engine_ok else "false")),
        ui.footer('<a href="/_import">普通课件导入与逐页阅读</a>'),
    ]
    return ui.page("课程设计向导", "design", "".join(body), crumb="课程设计向导",
                   engine_ok=engine_ok, engine_why=engine_why, css=CSS)
