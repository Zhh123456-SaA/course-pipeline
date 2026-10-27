"""原件阅读器的本页导读与配套视频界面。"""

CSS = '''
#p-guide{line-height:1.8;margin:12px 16px;border:1px solid #405047;border-radius:10px;padding:0 14px;overflow-wrap:anywhere}
#p-guide>summary{padding:12px 0;color:#b8e0c8;font-size:15px;font-weight:600;cursor:pointer}
#p-guide h3{margin:18px 0 6px;font-size:16px}
#p-guide .guide-box{border:1px solid #526476;border-radius:9px;padding:12px;margin:10px 0}
#p-guide .guide-label{font-size:12px;color:#c0cbd6}#p-guide textarea,#p-guide input,#p-guide select{box-sizing:border-box;max-width:100%;padding:7px;background:#161b20;color:#e8e6e3;border:1px solid #526476;border-radius:6px;font:inherit}
#p-guide textarea{width:100%;resize:vertical}#p-guide video,#p-guide img{width:100%;max-height:280px;object-fit:contain}
#p-guide button{margin:5px 3px 5px 0}#p-guide .guide-reference{white-space:pre-wrap;font:inherit}
#p-guide .guide-warning{color:#ffc98c}#p-guide .guide-transcript{max-height:220px;overflow:auto;font-size:13px}
#p-guide details{margin:12px 0}#p-guide summary{cursor:pointer}#p-guide .guide-times{display:flex;gap:8px}#p-guide .guide-times label{flex:1;min-width:0}
#guide-video-details label{display:block}#guide-status:empty{display:none}
'''

PANEL = '''
<details id="p-guide" open>
 <summary>本页导读 <span id="guide-summary" class="guide-label">· 按需生成</span></summary>
 <p class="guide-label" id="guide-page">正在读取本页…</p>
 <button id="guide-generate" class="primary">用 GPT 讲清本页（订阅额度）</button><button id="guide-load">重新读取</button>
 <p class="guide-label">默认用 GPT 订阅生成（约 20–40 秒）；已有讲解会直接读取。选「Plus 普通 Chat」时才准备材料手动导回；局部疑问在下方同一个框提问。</p>
 <p id="guide-status" role="status" aria-live="polite"></p>
 <div id="guide-content"></div>
 <details id="guide-video-details"><summary>配套视频 · 选择片段关联本页</summary>
  <p class="guide-label">只读取本机视频笔记中已准备的字幕。关联由你选择，内容对应关系仍需核对。</p>
  <button id="guide-jobs-load">读取视频笔记任务</button>
  <div id="guide-video-config" hidden><label>视频笔记工作台文件夹 <input id="guide-workbench" placeholder="例如 D:\\视频笔记\\workbench" style="width:100%"></label><button id="guide-connect">连接此文件夹</button></div>
  <label>已准备的讲解 <select id="guide-job" style="width:100%"><option value="">请先读取任务</option></select></label>
  <label>来源 <select id="guide-source"><option value="unknown">来源待确认</option><option value="teacher">教师回放</option><option value="produced">后制讲解</option><option value="online">其他课程</option></select></label>
  <div class="guide-times"><label>开始（秒）<input id="guide-start" type="number" min="0" step="0.1" style="width:100%"></label><label>结束（秒）<input id="guide-end" type="number" min="0" step="0.1" style="width:100%"></label></div>
  <button id="guide-attach">把这段关联到当前页</button>
 </details>
 <div id="guide-clips"></div>
</details>
'''

JS = r'''
(() => {
  const el=id=>document.getElementById(id);
  if(!el('p-guide'))return;
  let loaded='', sequence=0, busy=false, jobRows=[];
  const current=()=>({course:document.body.dataset.course,lesson:document.body.dataset.lesson,page:Number(el('pinput').value)||1});
  const key=c=>c.lesson+'#'+c.page;
  const same=c=>key(current())===key(c);
  const node=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(parent)parent.appendChild(n);return n;};
  const draftKey=(c,name)=>'page-guide:'+key(c)+':'+name;
  const saved=(c,name)=>{try{return localStorage.getItem(draftKey(c,name))||'';}catch(e){return '';}};
  const save=(c,name,value)=>{try{localStorage.setItem(draftKey(c,name),value);}catch(e){}};
  const post=async(path,p)=>{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p)});const j=await r.json();if(!r.ok||!j.ok)throw Error(j.msg||'本次没有完成');return j;};
  const message=t=>{el('guide-status').textContent=t;};
  const channel=()=>((el('q-channel')||{}).value||'codex');
  const actionLabel=()=>channel()==='api'?'原接口讲清本页（可能收费）':channel()==='chatgpt'?'用普通 Chat 讲清本页':'用 GPT 讲清本页（订阅额度）';
  const action=async(fn)=>{if(busy)return;busy=true;const c=current();el('guide-generate').disabled=true;try{await fn(c);}catch(e){if(same(c))message(e.message);}finally{busy=false;el('guide-generate').disabled=false;}};
  const list=(parent,rows,ordered=false)=>{const l=node(ordered?'ol':'ul',undefined,parent);rows.forEach(t=>node('li',t,l));};
  function renderClips(rows){
    const box=el('guide-clips');box.replaceChildren();
    if(!rows.length){node('p','本页尚未关联视频片段。',box).className='guide-label';return;}
    rows.forEach(row=>{
      const card=node('section',undefined,box);card.className='guide-box';
      node('h3',row.source_label+' · '+row.title,card);
      node('p',row.start+'–'+row.end+' 秒 · 手动关联，匹配待核实；字幕未人工校正',card).className='guide-label';
      if(row.playable){
        const video=node('video',undefined,card);video.controls=true;video.preload='none';video.src=row.url+'#t='+row.start+','+row.end;
        video.addEventListener('loadedmetadata',()=>{video.currentTime=row.start;});
        video.addEventListener('play',()=>{if(video.currentTime<row.start||video.currentTime>=row.end)video.currentTime=row.start;});
        video.addEventListener('timeupdate',()=>{if(video.currentTime>=row.end&&!video.paused)video.pause();});
        video.addEventListener('error',()=>node('p','原视频暂不可用，请回视频笔记检查；字幕仍保留。',card));
      }else node('p','原视频暂不可回放；字幕与来源记录仍保留。',card).className='guide-warning';
      const details=node('details',undefined,card);node('summary','查看对应字幕与画面',details);
      const lines=node('div',undefined,details);lines.className='guide-transcript';
      row.segments.forEach(s=>node('p',s.start+'–'+s.end+'秒：'+s.text,lines));
      row.frames.forEach(f=>{const figure=node('figure',undefined,details);const img=node('img',undefined,figure);img.src=f.url;img.alt='原视频第'+f.start+'秒抽样画面';node('figcaption','视频抽样画面 · '+f.start+' 秒，不能代表整课覆盖',figure);});
      const remove=node('button','移除本页关联',card);
      remove.addEventListener('click',()=>action(async c=>{await post('/api/study-video-detach',{...c,binding_id:row.id});if(same(c))await load();}));
    });
  }
  function render(j,c){
    const box=el('guide-content');box.replaceChildren();
    el('guide-page').textContent='第 '+c.page+' 页 · 系统导读';
    el('guide-summary').textContent='· 第 '+c.page+' 页'+(j.guide?(j.stale?' · 旧稿待更新':' · 已有讲解'):' · 按需生成');
    el('guide-generate').textContent=j.guide&&!j.stale?'查看已有本页讲解':actionLabel();
    el('guide-generate').hidden=!!j.guide&&!j.stale;
    if(j.chat_guide){
      el('guide-summary').textContent='· 第 '+c.page+' 页 · 普通 Chat 已导回';
      el('guide-generate').hidden=true;
      const text=node('div',j.chat_guide.text,box);text.className='guide-reference';
      node('p',j.chat_guide.visual_context.msg,box).className='guide-label';
    }
    if(!j.guide&&!j.chat_guide){node('p','尚未生成本页导读。可以先读原图，或用下方同一个提问框问具体问题。',box);}
    else if(j.guide) {
      const g=j.guide;
      node('p','AI辅助讲解 · 待核对',box).className='guide-label';
      if(j.stale)node('p','材料已变化，以下为旧稿；请重新生成后再自查。',box).className='guide-warning';
      node('h3',g.goal,box);node('p',g.visual_status,box).className='guide-label';
      node('h3','必要前置',box);list(box,g.prerequisites.map(x=>x.term+'：'+x.meaning));
      g.figures.forEach(f=>{node('h3','对照原图：'+f.anchor,box);list(box,f.steps,true);});
      node('h3','把机制串起来',box);list(box,g.mechanism,true);
      if(g.uncertainties.length){const details=node('details',undefined,box);node('summary','待核实与讲解边界',details);list(details,g.uncertainties);}
      const check=node('details',undefined,box);node('summary','独立自查 · 先自己答，再看核对要点',check);
      node('p',g.check_prompt,check);const input=node('textarea',undefined,check);input.rows=3;input.maxLength=8000;
      input.value=saved(c,'answer');input.addEventListener('input',()=>save(c,'answer',input.value));
      const button=node('button','保留本次作答并查看核对要点',check);button.disabled=j.stale;
      const result=node('div',undefined,check);
      const showAnswer=r=>{result.replaceChildren();node('p','首次作答：'+r.answer.first,result);node('p','已保留 '+r.answer.attempts.length+' 次不同作答；不会覆盖首次回答。',result).className='guide-label';node('div','AI核对要点（待核实）：'+r.reference,result).className='guide-reference';node('p','这份记录不代表已经掌握，可隔一段时间再独立作答。',result).className='guide-label';};
      if(j.answer)showAnswer(j);
      button.addEventListener('click',()=>action(async captured=>{
        if(!same(c)||key(captured)!==key(c))throw Error('页面已改变，请读取当前页后再作答');
        const r=await post('/api/study-guide-answer',{...c,revision:g.revision,answer:input.value});
        if(same(c)){showAnswer(r);message(r.msg);}
      }));
    }
    if(window.BudgetUI&&j.guide)window.BudgetUI.append(box,j.billing);
    renderClips(j.clips||[]);
  }
  async function load(){
    const c=current(), seq=++sequence;loaded=key(c);
    el('guide-content').replaceChildren();el('guide-clips').replaceChildren();
    el('guide-summary').textContent='· 第 '+c.page+' 页 · 正在读取';
    el('guide-generate').hidden=false;el('guide-generate').textContent=actionLabel();
    el('guide-page').textContent='第 '+c.page+' 页 · 正在读取…';message('');
    try{const j=await post('/api/study-guide-read',c);if(seq===sequence&&same(c))render(j,c);}
    catch(e){if(seq===sequence&&same(c))message(e.message);}
  }
  async function loadJobs(){
    const j=await post('/api/study-video-jobs',{});jobRows=j.jobs;el('guide-video-config').hidden=j.connected;
    const select=el('guide-job');select.replaceChildren();node('option',j.jobs.length?'请选择讲解任务':'没有带有效时间戳的可关联材料',select).value='';
    j.jobs.forEach(r=>{node('option',r.title+' · '+r.start+'–'+r.end+' 秒',select).value=r.id;});
    if(!j.connected)message(j.msg);else if(!j.jobs.length)message('请先在视频笔记工作台准备字幕与画面，再读取任务。');
  }
  el('guide-load').addEventListener('click',()=>load());
  el('guide-generate').addEventListener('click',()=>action(async c=>{
    if(channel()==='chatgpt'){
      if(!window.ChatGPTChat)throw Error('普通 Chat 交接模块未载入，请刷新页面');
      window.ChatGPTChat.run({...c,kind:'guide',question:'请讲清本页',tid:'guide:p'+c.page},async j=>{
        if(!same(c))return;
        try{if(j.ok){const fresh=await post('/api/study-guide-read',c);if(same(c))render(fresh,c);}message(j.ok?'普通 Chat 导读已保存，请对照原图核对':j.msg);}
        catch(e){message(e.message);}
      });
      return;
    }
    message('正在读取原页并整理必要前置与图解…（GPT 订阅约 20–40 秒）');
    const j=await post('/api/study-guide-generate',{...c,channel:channel()});
    if(same(c)){render(j,c);message(j.cached?'已读取现有辅助稿，没有重新生成':'辅助讲解已保存，请对照原图核对');}
    if(window.BudgetUI&&same(c))window.BudgetUI.append(el('guide-content'),j.billing);
  }));
  if(el('q-channel'))el('q-channel').addEventListener('change',()=>{el('guide-generate').textContent=actionLabel();});
  if(window.addEventListener)window.addEventListener('chatgpt-result',event=>{const j=event.detail||{};if(j.kind==='guide'&&j.lesson===current().lesson&&j.page===current().page)load();});
  el('guide-jobs-load').addEventListener('click',()=>action(()=>loadJobs()));
  el('guide-connect').addEventListener('click',()=>action(async()=>{await post('/api/study-video-configure',{workbench:el('guide-workbench').value.trim()});await loadJobs();}));
  el('guide-job').addEventListener('change',()=>{const r=jobRows.find(x=>x.id===el('guide-job').value);if(r){el('guide-start').value=r.start;el('guide-end').value=Math.min(r.end,r.start+300);}});
  el('guide-attach').addEventListener('click',()=>action(async c=>{
    const r=await post('/api/study-video-attach',{...c,job_id:el('guide-job').value,source_kind:el('guide-source').value,start:el('guide-start').value,end:el('guide-end').value});
    if(same(c)){await load();message(r.duplicate?'这段已关联，没有重复保存':'已关联；请核对视频内容是否对应当前课件页');}
  }));
  setInterval(()=>{if(key(current())!==loaded)load();},500);
  load();
})();
'''
