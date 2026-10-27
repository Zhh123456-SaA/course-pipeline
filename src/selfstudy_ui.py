"""自主学习界面，共用工作台与原件阅读器。"""
import urllib.parse
import ui


def import_link(course='', group=''):
    query = urllib.parse.urlencode({'course': course, 'group': group})
    return ('<a class="btn primary" href="/_import?%s">＋ 导入课件 · 边看边问</a>'
            % ui.esc(query))


IMPORT_JS = r"""
(() => {
  const form = document.getElementById('import-form');
  const results = document.getElementById('import-results');
  const button = document.getElementById('import-start');
  let running = false;
  window.addEventListener('beforeunload', e => { if(running){e.preventDefault();e.returnValue='';} });
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const course = document.getElementById('import-course').value.trim();
    const group = document.getElementById('import-group').value.trim();
    const files = Array.from(document.getElementById('import-files').files);
    if(!course || !files.length) return;
    button.disabled = true; running = true; results.textContent = '';
    for(const file of files){
      const row = document.createElement('div'); row.className='card';
      const status = document.createElement('p'); row.appendChild(status); results.appendChild(row);
      status.textContent = file.name + '：正在上传并提取页面…';
      try {
        if(file.size > 120*1024*1024) throw Error('超过 120 MB，请选择较小课件');
        let res = await fetch('/api/study-import?' + new URLSearchParams({course, group, filename:file.name}),
          {method:'POST', headers:{'Content-Type':'application/octet-stream'}, body:file});
        let j = await res.json(); if(!j.ok) throw Error(j.msg || '上传失败');
        const job = j.job;
        while(true){
          await new Promise(r => setTimeout(r, 800));
          res = await fetch('/api/study-import?job=' + encodeURIComponent(job));
          j = await res.json();
          if(j.state === 'running'){status.textContent=file.name+'：正在提取文字与页图，大课件或 Office 文件可能需要数分钟…';continue;}
          if(!j.ok) throw Error(j.msg || '处理失败');
          status.textContent=file.name+'：'+(j.duplicate?'已在学习库中':'导入完成')+' · '+j.pages+' 页';
          const a=document.createElement('a'); a.className='btn';a.href=j.url;a.textContent='打开课件学习 →';row.appendChild(a);
          if(j.warning){const w=document.createElement('p');w.textContent=j.warning;row.appendChild(w);}
          break;
        }
      } catch(err){status.textContent=file.name+'：未完成 — '+err.message;}
    }
    button.disabled=false; running=false;
  });
})();
"""


def render_import(courses, course='', group=''):
    options = ''.join('<option value="%s"></option>' % ui.esc(c['name']) for c in courses)
    names = sorted({g['name'] for c in courses for g in c.get('groups', [])})
    groups = ''.join('<option value="%s"></option>' % ui.esc(name) for name in names)
    body = '''<div class="pagehead"><h1>导入课件 · 边看边问</h1>
<p class="lead">有现成讲义（PDF / PPTX / Word）→ 上传后翻页、框选、问 AI、写笔记。</p>
<p class="hint">这和「AI 生成新课程」是两件事：导入只在本机提取文字和页图，不调用 AI；
没有讲义才去 <a href="/_generate">AI 生成新课程 →</a></p></div>
<form id="import-form" class="card" style="max-width:780px;margin-top:20px">
<label for="import-course">学科（优先选择已有学科，也可填写已有课程名）</label>
<input id="import-course" list="existing-courses" required maxlength="100" value="%s"
 placeholder="例如：物理、生物" style="display:block;width:100%%;margin:8px 0 20px;padding:12px">
<datalist id="existing-courses">%s</datalist>
<label for="import-group">加入课程（可不填；优先沿用已有课程）</label>
<input id="import-group" list="existing-groups" maxlength="100" value="%s" placeholder="例如：大学物理、细胞生物学导论"
 style="display:block;width:100%%;margin:8px 0 20px;padding:12px">
<datalist id="existing-groups">%s</datalist>
<p class="hint">物理课件默认加入大学物理；填写“物理”或“大学物理”都会沿用同一门课。
已有课程请从列表选择，教材或文件夹改名不会另建一门物理课。</p>
<label for="import-files">选择本机课件（可多选）</label>
<input id="import-files" type="file" multiple required accept=".pdf,.pptx,.ppt,.docx,.doc"
 style="display:block;width:100%%;margin:12px 0">
<p class="hint">支持 PDF / PPTX / PPT / DOCX / DOC，每份最多 120 MB。将保存一份本地副本，原文件不改动。
导入只在本机提取文字和页图，不调用 AI；Office 格式需要本机 Office。已有外部文件夹引用照常保留。</p>
<button class="btn primary" id="import-start" type="submit">导入并准备学习</button>
<a class="btn ghost" href="/_c">返回我的课程</a></form>
<div id="import-results" aria-live="polite" style="max-width:780px;margin-top:20px"></div>
<noscript>请启用 JavaScript 后选择课件导入。</noscript>
<script>%s</script>''' % (ui.esc(course), options, ui.esc(group), groups, IMPORT_JS)
    return ui.page('导入课件', 'courses', body, crumb='导入课件')


NOTES_PANEL = '''
<div class="panel" id="p-notes">
  <p class="hint">先读取当前页，再写自己的理解。AI 草稿需核对后保存。</p>
  <button id="study-note-load">读取当前页笔记</button>
  <p id="study-note-page" class="hint">尚未读取页面</p>
  <label>知识点标题 <input id="study-note-title" maxlength="200" disabled style="width:100%%"></label>
  <label>我的理解 <textarea id="study-note-text" rows="8" maxlength="40000" disabled
    placeholder="用自己的话写：是什么、与其他知识点的联系、仍不理解的地方。"
    style="width:100%%;box-sizing:border-box"></textarea></label>
  <button id="study-note-draft">用 GPT 整理本页草稿</button>
  <div id="study-note-draft-box" hidden><p class="hint">以下是 AI 草稿，可能有误。核对后可追加到笔记继续修改。</p>
    <pre id="study-note-draft-text" style="white-space:pre-wrap"></pre>
    <button id="study-note-append">追加草稿到笔记</button></div>
  <p><button id="study-note-save" class="primary">保存笔记</button>
    <button id="study-note-sync">同步到 Obsidian</button></p>
  <p id="study-note-status" class="hint" aria-live="polite"></p>
</div>
'''.replace('100%%', '100%')

NOTES_JS = r"""
(() => {
  const el=id=>document.getElementById(id);
  const text=el('study-note-text'), title=el('study-note-title'), status=el('study-note-status');
  let ctx=null, revision='', dirty=false, busy=false, draft='';
  const message=t=>{status.textContent=t;};
  const channel=()=>((el('q-channel')||{}).value||'codex');
  const label=()=>{el('study-note-draft').textContent=channel()==='api'?'原接口整理本页（可能收费）':channel()==='chatgpt'?'用普通 Chat 整理本页草稿':'用 GPT 整理本页草稿';};
  if(el('q-channel'))el('q-channel').addEventListener('change',label);label();
  const post=async(path,p)=>{
    const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p)});
    const j=await r.json();if(!j.ok)throw Error(j.msg||'操作未完成');return j;
  };
  const run=async(fn)=>{
    if(busy)return;busy=true;
    const buttons=Array.from(el('p-notes').querySelectorAll('button')); buttons.forEach(b=>b.disabled=true);
    try{await fn();}catch(e){message(e.message);}finally{busy=false;buttons.forEach(b=>b.disabled=false);}
  };
  [text,title].forEach(e=>e.addEventListener('input',()=>{dirty=true;message('有未保存修改');}));
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
  el('study-note-load').addEventListener('click',()=>run(async()=>{
    if(dirty && !window.confirm('有未保存的笔记，确定放弃修改并读取另一页？'))return;
    const page=Number(el('pinput').value)||1;
    const next={course:document.body.dataset.course,lesson:document.body.dataset.lesson,page};
    text.disabled=title.disabled=true;
    let j;
    try { j=await post('/api/study-note-read',next); }
    finally { text.disabled=title.disabled=!ctx; }
    ctx=next;revision=j.revision;title.value=j.note.title||'';text.value=j.note.text||'';dirty=false;
    text.disabled=title.disabled=false;
    draft='';el('study-note-draft-box').hidden=true;
    el('study-note-page').textContent='正在编辑第 '+page+' 页的笔记（翻页后需重新读取）';message('已读取');
  }));
  el('study-note-save').addEventListener('click',()=>run(async()=>{
    if(!ctx)throw Error('请先读取当前页笔记');
    const submittedTitle=title.value, submittedText=text.value;
    const j=await post('/api/study-note-save',{...ctx,title:submittedTitle,text:submittedText,revision});
    revision=j.revision;dirty=title.value!==submittedTitle || text.value!==submittedText;
    message(dirty?'已保存提交时的内容，当前仍有未保存修改':'笔记已保存到学习库；点击同步即可在 Obsidian 查看');
  }));
  el('study-note-draft').addEventListener('click',()=>run(async()=>{
    if(!ctx)throw Error('请先读取当前页笔记');
    if((el('q-channel')||{}).value==='chatgpt'){
      if(!window.ChatGPTChat)throw Error('普通 Chat 交接模块未载入，请刷新页面');
      const captured=ctx;
      window.ChatGPTChat.run({...ctx,kind:'note',question:'整理本页为AI笔记草稿',tid:'note:p'+ctx.page},j=>{
        if(ctx!==captured)return;
        if(j.ok){draft=j.text;el('study-note-draft-text').textContent=draft;el('study-note-draft-box').hidden=false;message('AI草稿已导回，核对后可主动追加到个人笔记');}
        else message(j.msg);
      });
      return;
    }
    message('AI 正在整理第 '+ctx.page+' 页，原笔记已保留…');
    const j=await post('/api/study-note-draft',{...ctx,channel:(el('q-channel')||{}).value||'codex'});
    draft=j.text;el('study-note-draft-text').textContent=draft;
    el('study-note-draft-box').hidden=false;message('草稿已生成，请核对原课件后使用');
  }));
  el('study-note-append').addEventListener('click',()=>{
    if(!draft)return;text.value+=(text.value?'\n\n':'')+draft;dirty=true;
    el('study-note-draft-box').hidden=true;draft='';message('已追加草稿，可修改后保存');
  });
  el('study-note-sync').addEventListener('click',()=>run(async()=>{
    if(dirty)throw Error('请先保存笔记，再同步');
    message('正在同步原文、知识点、对话与已保存笔记…');
    const j=await post('/api/study-note-sync',{course:document.body.dataset.course});message(j.msg);
  }));
})();
"""
