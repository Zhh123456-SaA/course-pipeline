(() => {
  'use strict';
  const tools = document.getElementById('aidd-tools');
  if (!tools) return;
  const pack = tools.closest('.pack');
  const at = {course:pack.dataset.course, unit:pack.dataset.unit};
  const $ = id => document.getElementById('aid-' + id);
  const el = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = String(text);
    return node;
  };
  const option = (value, label) => new Option(label, value);
  function status(section, text, error=false) {
    const p = $(section + '-status'); p.textContent = text; p.dataset.error = String(error);
  }
  async function api(action, fields={}) {
    const response = await fetch('/api/aidd/' + action, {method:'POST',
      headers:{'Content-Type':'application/json','X-AIDD-Session':tools.dataset.session},
      body:JSON.stringify({...at,...fields})});
    const j = await response.json();
    if (!j.ok) throw Error(j.msg || '操作未完成');
    return j;
  }
  function bind(id, section, fn) {
    $(id).addEventListener('click', async () => {
      const button=$(id); button.disabled=true; status(section,'正在处理…');
      try { await fn(); } catch (err) { status(section,err.message,true); }
      finally { button.disabled=false; }
    });
  }
  function download(name, blob) {
    const url=URL.createObjectURL(blob), a=el('a');
    a.href=url; a.download=name; a.click(); setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  const textButton = (label, fn) => {
    const b=el('button',label); b.type='button'; b.addEventListener('click',fn); return b;
  };
  let book=null, revision=null, rowCount=0, offset=0, lastInitial='', sourceVersion=0;
  let initializing=null, selectedRowsKey='';
  const pending=new Map();
  function requestFor(payload) {
    const key=JSON.stringify(payload);
    if (!pending.has(key)) pending.set(key,crypto.randomUUID());
    return {key,id:pending.get(key)};
  }
  function fillInputs(prefer) {
    const select=$('input');
    select.replaceChildren(option('', '不使用数据文件'));
    if (book.esol) select.add(option('esol','ESOL 原表 · delaney-processed.csv'));
    for (const [k,v] of Object.entries(book.inputs)) select.add(option(k,v.name+' · '+k.slice(0,10)));
    select.value=Array.from(select.options).some(o=>o.value===prefer) ? prefer : book.esol?'esol':'';
  }
  async function refreshBook(first=false, preferred=null) {
    const b=await api('state'); book=b;
    if (first) { revision=b.revision; $('code').value=b.code; lastInitial=b.code; $('code').disabled=false; }
    $('runtime').textContent=b.python+' · 本机运行';
    fillInputs(preferred ?? (first ? b.resume_input ?? 'esol' : $('input').value));
    const history=$('history');
    history.replaceChildren(option('','选择一次运行'));
    const modes={manual:'本机 Python',audit:'全表审计','ai-audit':'AI 全表审计'};
    for (const r of b.runs) history.add(option(r.id,'#'+r.sequence+' · '+modes[r.mode]+' · '+(r.name||'无输入表')+(r.exit?' · 运行出错':'')));
    if(b.handoff.id && !b.runs.some(r=>r.id===b.handoff.id))history.add(option(b.handoff.id,'跨课审计 · '+b.handoff.name));
    const h=$('handoff'); h.replaceChildren();
    if (b.handoff.id) h.append(textButton('打开最近的跨课审计 · '+b.handoff.name,
      async()=>{try{fillInputs(b.handoff.input);await loadInput();await openRun(b.handoff.id);}
        catch(e){status('lab',e.message,true);}}));
  }
  async function initialize() {
    if (initializing) return initializing;
    initializing=(async()=>{await refreshBook(true); await loadInput();})();
    try { await initializing; } catch(e) {initializing=null; throw e;}
  }
  function table(container, headers, rows) {
    const t=el('table'), head=el('tr'), body=el('tbody');
    headers.forEach(value=>head.append(el('th',value)));
    const thead=el('thead'); thead.append(head); t.append(thead);
    rows.forEach(values=>{const tr=el('tr'); values.forEach(v=>tr.append(el('td',v ?? '')));body.append(tr);});
    t.append(body);container.replaceChildren(t);
  }
  function showRaw(j) {
    $('source').open=true; selectedRowsKey=j.input;
    table($('table'), ['原表行',...j.headers], j.rows.map(r=>[r.number,...r.fields]));
  }
  async function inspect(input, rows, start=0) {
    const j=await api('rows',{input,rows,offset:start});
    showRaw(j);rowCount=j.total;offset=start;return j;
  }
  async function loadInput() {
    const v=++sourceVersion, input=$('input').value;
    $('identity').replaceChildren(); $('target').replaceChildren(); $('table').replaceChildren();
    $('source').open=false; rowCount=0;offset=0;selectedRowsKey='';
    if (!input) return;
    const j=await api('rows',{input});
    if(v!==sourceVersion)return;
    rowCount=j.total;selectedRowsKey=j.input;
    for (const h of j.headers) { $('identity').add(option(h,h)); $('target').add(option(h,h)); }
    const chosen=book.resume_input===j.input ? book.resume_columns :
                 book.handoff.input===j.input ? book.handoff.columns : {};
    $('identity').value=chosen.identity || j.identity; $('target').value=chosen.target || j.target;
    table($('table'),['原表行',...j.headers],j.rows.map(r=>[r.number,...r.fields]));
    status('lab',j.name+' · '+j.total+' 行 · SHA-256 '+j.input);
  }
  $('input').onchange=()=>loadInput().catch(e=>status('lab',e.message,true));
  $('file').onchange=async()=>{
    try {
      const f=$('file').files[0];if(!f)return;
      if(f.size>2*1024*1024)throw Error('请选择 2 MB 以内的 UTF-8 CSV');
      const encoded=await new Promise((resolve,reject)=>{const rdr=new FileReader();rdr.onerror=()=>reject(Error('读取失败'));rdr.onload=()=>resolve(rdr.result.split(',')[1]);rdr.readAsDataURL(f);});
      const j=await api('upload',{name:f.name,bytes:encoded});
      await refreshBook(false,j.key);await loadInput();status('lab','已导入 '+f.name+' · '+j.key);
    } catch(e){status('lab',e.message,true);} finally{$('file').value='';}
  };
  bind('prev','lab',async()=>{await inspect(selectedRowsKey || $('input').value,null,Math.max(0,offset-25));status('lab','已显示上一页');});
  bind('next','lab',async()=>{await inspect(selectedRowsKey || $('input').value,null,Math.min(Math.max(0,rowCount-1),offset+25));status('lab','已显示原始行');});
  bind('find','lab',async()=>{const n=Number($('goto').value);await inspect(selectedRowsKey || $('input').value,[n],n-2);status('lab','已定位原表行 '+n);});
  function chooseAI(on) {
    $('ai-panel').hidden=!on; $('ai-mode').setAttribute('aria-pressed',String(on));
    $('manual-mode').setAttribute('aria-pressed',String(!on));
  }
  $('ai-mode').onclick=()=>chooseAI(true);$('manual-mode').onclick=()=>chooseAI(false);
  async function saveCode() {
    const code=$('code').value;
    const j=await api('draft',{code,revision});revision=j.revision;lastInitial=code;
  }
  bind('draft','lab',async()=>{await saveCode();status('lab','已保存到本机');});
  bind('generate','lab',async()=>{
    const j=await api('write-code',{goal:$('goal').value,code:$('code').value,input:$('input').value});
    $('code').value=j.code; status('lab','AI 草稿已放入编辑器。可修改后点击「运行这段 Python」。');
  });
  function detail(title, child) {const d=el('details');d.append(el('summary',title),child);return d;}
  async function evidence(rec, numbers) {
    await inspect(rec.input,numbers);$('source').scrollIntoView({block:'center'});
    status('lab','运行时使用的原表 · '+rec.name+' · SHA-256 '+rec.input);
  }
  function renderResult(id, rec) {
    const out=$('result');out.replaceChildren(el('h3','运行 #'+rec.sequence));
    out.append(el('p',rec.python+' · 退出码 '+rec.exit+' · '+(rec.name || '无输入表')));
    if(rec.input)out.append(el('p','输入 SHA-256 '+rec.input));
    if(rec.goal)out.append(el('p','委托任务　'+rec.goal));
    if(rec.reason)out.append(el('p','AI 选列依据　'+rec.reason));
    out.append(detail('查看实际执行的 Python',el('pre',rec.code)));
    const report=rec.report;
    const stdout=el('pre',rec.output || '本次没有文本输出');
    out.append(report ? detail('查看 Python 原始输出',stdout) : stdout);
    if(report) {
      out.append(el('p','按 '+report.columns.identity+' 分组，比较 '+report.columns.target+'。原表共 '+report.row_count+' 行，'+report.duplicate_groups+' 组身份文本重复，'+report.discordant_groups+' 组实测值不一致。'));
      out.append(el('p','空字段 '+report.missing_cells+'，整行完全重复的多余记录 '+report.exact_duplicate_excess+'，有效实测数 '+report.numeric_count+'，均值 '+(report.mean ?? '无可用数值')+'。'));
      const inspectRows=ns=>evidence(rec,ns).catch(e=>status('lab',e.message,true));
      out.append(textButton('核对前五行实测值',()=>inspectRows(report.check_rows.map(r=>r.row))));
      if(report.invalid_rows.length)out.append(textButton('查看非数值记录',()=>inspectRows(report.invalid_rows.slice(0,100))));
      const g=el('div'), more=el('button','更多重复组');let count=0;
      const addGroups=()=>{for(const v of report.groups.slice(count,count+12)){
        const line=el('div');line.append(el('span',(v.disagree?'实测不同　':'实测无已知冲突　')+v.identity+'　'));
        for(let begin=0;begin<v.rows.length;begin+=100){
          const ns=v.rows.slice(begin,begin+100);
          line.append(textButton('原表行 '+(ns.length<8?ns.join('、'):ns[0]+' … '+ns[ns.length-1]),()=>inspectRows(ns)));
        }
        line.append(window.aiddGroupReview(id,rec,v,api));g.append(line);
      }count+=12;more.hidden=count>=report.groups.length;};
      more.onclick=addGroups;addGroups();out.append(g,more);
    }
    for (const [name,value] of Object.entries(rec.files || {})) {
      if(name==='figure.png'){const im=el('img');im.alt='本机 Python 生成的实验图';im.src='data:image/png;base64,'+value;out.append(im);}
      out.append(textButton('下载 '+name,()=>download(name,new Blob([Uint8Array.from(atob(value),c=>c.charCodeAt(0))]))));
    }
    out.append(textButton('把这次代码放入编辑器',()=>{
      if($('code').value!==lastInitial && !window.confirm('用这次运行的代码替换当前未保存编辑？'))return;
      $('code').value=rec.code;
    }));
  }
  async function openRun(id) {const r=await api('history',{id});renderResult(id,r.run);$('history').value=id;}
  $('history').onchange=()=>{if($('history').value)openRun($('history').value).catch(e=>status('lab',e.message,true));};
  async function run(mode) {
    await initialize();
    if(mode==='manual' && $('code').value!==lastInitial)await saveCode();
    const payload={mode,input:$('input').value,columns:{identity:$('identity').value,target:$('target').value}};
    if(mode==='manual')payload.code=$('code').value;
    if(mode==='ai-audit')payload.goal=$('goal').value;
    const ticket=requestFor(payload);
    const j=await api('run',{...payload,request:ticket.id});
    pending.delete(ticket.key);await refreshBook(false,payload.input);renderResult(j.id,j.run);$('history').value=j.id;
    status('lab',j.run.exit===0?'本机运行完成，代码、输入版本和输出已保存。':'本机运行结束，请查看下面的报错。',j.run.exit!==0);
  }
  bind('run','lab',()=>run('manual')); bind('audit','lab',()=>run('audit'));bind('ai-run','lab',()=>run('ai-audit'));
  document.getElementById('aidd-lab').addEventListener('toggle',e=>{if(e.target.open)initialize().catch(err=>status('lab',err.message,true));});
  if(document.getElementById('aidd-lab').open)initialize().catch(e=>status('lab',e.message,true));
  let page=1,threads=[],noteRevision='',noteBaseline='',loadedLearning=false,learningVersion=0;
  let learningPending=false;
  let quote='',region=null,picture='';
  const blocks=Array.from(document.querySelectorAll('[data-segment]'));
  for(const b of blocks) {
    const n=Number(b.dataset.segment);
    const label=(b.querySelector('h3,figcaption,p,pre,li,th')?.textContent||'互动材料').trim().slice(0,40);
    $('segment').add(option(n,n+' · '+label));
    b.querySelector('[data-pick]').addEventListener('pointerdown',e=>e.preventDefault());
    b.querySelector('[data-pick]').onclick=()=>{
      const sel=window.getSelection(), picked=sel?.rangeCount && b.contains(sel.anchorNode) ? sel.toString().slice(0,2000) : '';
      pick(n,picked,null,'');
    };
    const crop=b.querySelector('[data-crop]'),im=b.querySelector('figure img');
    if(crop && im)crop.onclick=()=>armCrop(im,n);
  }
  function armCrop(im,n) {
    im.classList.add('aidd-crop');im.draggable=false;
    im.onpointerdown=e=>{
      e.preventDefault();im.setPointerCapture(e.pointerId);
      const bounds=im.getBoundingClientRect(), fig=im.closest('figure'), fb=fig.getBoundingClientRect();
      const fit=v=>Math.max(0,Math.min(1,v));
      const xy=ev=>[fit((ev.clientX-bounds.left)/bounds.width),fit((ev.clientY-bounds.top)/bounds.height)];
      const [startX,startY]=xy(e); let box=fig.querySelector('.aidd-rect');
      if(!box){box=el('span');box.className='aidd-rect';fig.append(box);}
      const draw=ev=>{const [x,y]=xy(ev), r=[Math.min(x,startX),Math.min(y,startY),Math.abs(x-startX),Math.abs(y-startY)];
        Object.assign(box.style,{left:(bounds.left-fb.left+r[0]*bounds.width)+'px',top:(bounds.top-fb.top+r[1]*bounds.height)+'px',
          width:r[2]*bounds.width+'px',height:r[3]*bounds.height+'px'});return r;};
      im.onpointermove=draw;
      im.onpointerup=ev=>{
        const r=draw(ev);im.onpointerdown=im.onpointermove=im.onpointerup=null;im.classList.remove('aidd-crop');
        if(r[2]<.01||r[3]<.01){box.remove();return;}
        let png='';
        try{const canvas=el('canvas'),w=r[2]*im.naturalWidth,h=r[3]*im.naturalHeight,k=Math.min(1,850/Math.max(w,h));
          canvas.width=Math.max(1,Math.round(w*k));canvas.height=Math.max(1,Math.round(h*k));
          canvas.getContext('2d').drawImage(im,r[0]*im.naturalWidth,r[1]*im.naturalHeight,w,h,0,0,canvas.width,canvas.height);png=canvas.toDataURL('image/png');
        }catch(_){/* External pictures may expose only their caption and coordinates. */}
        pick(n,(im.alt||'配图')+(png?' · 已框选':' · 已记录框选位置'),r,png);
      };
    };
  }
  function showThread() {
    const t=threads.find(v=>v.tid===$('thread').value),out=$('turns');out.replaceChildren();
    for(const v of t?.turns||[]){
      if(v.sel)out.append(el('blockquote',v.sel));
      const a=el('p',v.a);a.className='turn-answer';out.append(el('strong',v.q),a);
    }
  }
  $('thread').onchange=showThread;
  function noteSignature(){return JSON.stringify([$('note-title').value,$('note').value]);}
  async function loadLearning(selected='',preserveDraft=false) {
    const sequence=++learningVersion;
    const editors=[$('note-title'),$('note'),$('note-save')];
    learningPending=true;
    if(!preserveDraft)editors.forEach(control=>{control.disabled=true;});
    let j;
    try { j=await api('learning',{page}); }
    finally { if(sequence===learningVersion)learningPending=false; }
    if(sequence!==learningVersion)return;
    loadedLearning=true;threads=j.threads;
    if(!preserveDraft || noteSignature()===noteBaseline){
      noteRevision=j.revision;
      $('note-title').value=j.note.title||'';$('note').value=j.note.text||'';noteBaseline=noteSignature();
    }
    editors.forEach(control=>{control.disabled=false;});
    $('thread').replaceChildren(option('','开始新对话'));
    for(const t of threads)$('thread').add(option(t.tid,t.title));
    $('thread').value=selected || threads[0]?.tid || '';showThread();
  }
  function pick(n,selection,rect,img) {
    if(loadedLearning && noteSignature()!==noteBaseline && !window.confirm('切换材料会放弃本段未保存的笔记，继续吗？')){$('segment').value=page;return;}
    loadedLearning=false;page=n;quote=selection;region=rect;picture=img;$('segment').value=n;
    $('quote').hidden=!quote;$('quote').textContent=quote;
    const pane=document.getElementById('aidd-study');pane.open=true;
    loadLearning().then(()=>{pane.scrollIntoView({block:'start'});status('study','正在看第 '+page+' 段');}).catch(e=>status('study',e.message,true));
  }
  $('segment').onchange=()=>pick(Number($('segment').value),'',null,'');
  document.getElementById('aidd-study').addEventListener('toggle',e=>{
    if(e.target.open && !loadedLearning && !learningPending)loadLearning().catch(err=>status('study',err.message,true));
  });
  bind('note-save','study',async()=>{
    const savedPage=page, signature=noteSignature();
    const j=await api('note',{page,title:$('note-title').value,text:$('note').value,revision:noteRevision});
    if(page===savedPage){noteRevision=j.revision;noteBaseline=signature;status('study','笔记已保存。');}
  });
  let newThread=crypto.randomUUID();
  bind('ask','study',async()=>{
    const thread=$('thread').value || newThread;
    const fields={page,thread,question:$('question').value,quote,rect:region,image:picture};
    const ticket=requestFor(fields);await api('ask',{...fields,request:ticket.id});pending.delete(ticket.key);
    newThread=crypto.randomUUID();$('question').value='';await loadLearning(thread,true);status('study','问答已保存，可以继续追问。');
  });
  for (const [id,action] of [['obsidian','notes'],['cards','cards'],['anki','anki']])bind(id,'study',async()=>{
    const j=await api('export',{page,action});if(j.tsv)download('anki_import.tsv',new Blob([j.tsv],{type:'text/tab-separated-values;charset=utf-8'}));
    status('study',j.msg);
  });
  const params=new URLSearchParams(location.search), linked=Number(params.get('segment'));
  if(linked>=1 && linked<=blocks.length && params.get('thread')){
    page=linked;$('segment').value=page;loadLearning(params.get('thread')).catch(e=>status('study',e.message,true));
  }
  const reveal=()=>{const id=location.hash.slice(1);if(['aidd-study','aidd-lab'].includes(id))document.getElementById(id).open=true;};
  window.addEventListener('hashchange',reveal);reveal();
})();
