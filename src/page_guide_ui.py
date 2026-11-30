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
#p-guide .guide-step{padding:14px;margin:12px 0;scroll-margin-top:8px;background:#1b2724;border:1px solid #405b4f;border-radius:10px}
#p-guide .guide-step h3{margin:6px 0 4px;color:#eff8f1}#p-guide .guide-step p{margin:0 0 10px}
#p-guide .step-index{color:#a8d9bd;font-size:12px;font-variant-numeric:tabular-nums}
#p-guide .step-image{width:fit-content;max-width:100%;position:relative;overflow:hidden;margin:12px 0 4px;border-radius:6px;background:#eef2ee}
#p-guide .step-image img{display:block;width:auto;height:auto;max-width:100%;max-height:min(33vh,315px);object-fit:contain}
#p-guide .step-highlight{position:absolute;border:2px solid #ecc474;border-radius:4px;box-shadow:0 0 0 200vmax #09140f55;pointer-events:none}
#p-guide .step-controls{display:flex;flex-wrap:wrap;align-items:center;gap:5px 8px;margin-top:10px}
#p-guide .step-controls[hidden]{display:none}
#p-guide .step-controls button{margin:0;min-height:36px}#p-guide .step-controls output{color:#a8d9bd;font-size:12px}
#p-guide .step-controls button:disabled{cursor:default}#p-guide .step-controls .step-next{margin-left:auto}
#p-guide .step-actions{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
#p-guide .step-actions button{margin:5px 0}#p-guide .guide-more{color:#bac9c1;font-size:13px}
.guide-recall{width:min(100vw - 30px,620px);max-height:calc(100dvh - 36px);padding:20px 22px;
 background:#1b2523;color:#edf3ef;border:1px solid #4a6658;border-radius:13px;overflow:auto}
.guide-recall::backdrop{background:#111a18}
#p-guide .guide-recall h3{margin:0;font-size:19px}#p-guide .guide-recall p{margin:10px 0}
.guide-recall-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px}
.guide-recall label{display:block}.guide-recall textarea{display:block;min-height:110px;margin-top:4px}
.guide-recall .recall-result:not(:empty){margin-top:12px;border-left:2px solid #7fc9a0;padding-left:12px}
@media(max-width:760px){
 #p-guide{margin:8px 11px;padding:0 10px}#p-guide .guide-step{padding:10px}
 #p-guide .step-controls button,#p-guide .step-actions button{min-height:41px}
 .guide-recall{padding:14px;width:calc(100vw - 22px)}
}
'''

PANEL = '''
<details id="p-guide">
 <summary>本页导读 <span id="guide-summary" class="guide-label">· 按需生成</span></summary>
 <p class="guide-label" id="guide-page">正在读取本页…</p>
 <button id="guide-generate" class="primary">讲清本页</button><button id="guide-load">重新读取</button>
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
  let sequence=0, busy=false, jobRows=[], currentSteps=null;
  const current=()=>({course:document.body.dataset.course,lesson:document.body.dataset.lesson,page:Number(document.body.dataset.readerPage || el('pinput').value)||1});
  const key=c=>c.lesson+'#'+c.page;
  const same=c=>key(current())===key(c);
  const node=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(parent)parent.appendChild(n);return n;};
  const draftKey=(c,name)=>'page-guide:'+key(c)+':'+name;
  const saved=(c,name)=>{try{return localStorage.getItem(draftKey(c,name))||'';}catch(e){return '';}};
  const save=(c,name,value)=>{try{localStorage.setItem(draftKey(c,name),value);}catch(e){}};
  const post=async(path,p)=>{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p)});const j=await r.json();if(!r.ok||!j.ok)throw Error(j.msg||'本次没有完成');return j;};
  const message=t=>{el('guide-status').textContent=t;};
  const actionLabel=()=>'讲清本页';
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

  function renderSteps(guide, context, host, stale){
    const steps=guide.steps || [];
    if(!steps.length)return;
    const card=node('section',undefined,host);card.className='guide-step';
    const indexLabel=node('div',undefined,card);indexLabel.className='step-index';indexLabel.setAttribute('aria-live','polite');
    const title=node('h3',undefined,card), explanation=node('p',undefined,card);
    const original=(window.__PAGES__ || []).find(page=>page.n===context.page && page.src);
    let highlight=null;
    if(original){
      const figure=node('div',undefined,card);figure.className='step-image';
      const image=node('img',undefined,figure);image.src=original.src;image.alt='第 '+context.page+' 页原件';
      highlight=node('span',undefined,figure);highlight.className='step-highlight';highlight.setAttribute('aria-hidden','true');
    }
    const actions=node('div',undefined,card);actions.className='step-actions';
    if(original){
      const full=node('button','看全图',actions);
      full.addEventListener('click',()=>window.__openReaderFigure({src:original.src,
        caption:'第 '+context.page+' 页原图',kind:'course_figure',guide:steps[index].text},full));
    }
    if(!stale){
      window.ReaderTree.branchButton(actions,explanation,'在这一步追问',quote=>{
        const step=steps[index];
        document.dispatchEvent(new CustomEvent('reader-guide-branch', {detail:{page:context.page,
          revision:guide.revision,index,quote,title:step.title,box:step.box}}));
      });
    }
    let index=0;
    const controls=node('div',undefined,card);controls.className='step-controls';
    const previous=node('button','上一步',controls);
    const position=node('output',undefined,controls);
    const next=node('button','下一步',controls);next.className='primary step-next';
    function select(i){
      index=Math.max(0,Math.min(steps.length-1,i));
      const step=steps[index];
      indexLabel.textContent=highlight && step.box && !stale ? '原图定位 · AI 辅助标注，待核对' : '逐步讲解';
      title.textContent=step.title;explanation.textContent=step.text;
      position.textContent=(index+1)+' / '+steps.length;
      previous.disabled=index===0;next.disabled=index===steps.length-1;
      controls.hidden=steps.length===1;
      if(highlight){
        highlight.hidden=!step.box||stale;
        if(!highlight.hidden){
          const [x,y,width,height]=step.box;
          Object.assign(highlight.style,{left:x+'%',top:y+'%',width:width+'%',height:height+'%'});
        }
      }
      save(context,'step:'+guide.revision,String(index));
    }
    function advance(delta){
      select(index+delta);card.scrollIntoView({block:'start',behavior:'instant'});
    }
    previous.addEventListener('click',()=>advance(-1));next.addEventListener('click',()=>advance(1));
    currentSteps={card,revision:guide.revision,select};
    select(Number(saved(context,'step:'+guide.revision))||0);
  }

  function renderRecall(guide, context, host, previous, stale){
    if(stale)return;
    const open=node('button','闭卷复述',host);open.className='primary';
    const dialog=node('dialog',undefined,host);dialog.className='guide-recall';dialog.setAttribute('aria-labelledby','guide-recall-title');
    const head=node('div',undefined,dialog);head.className='guide-recall-head';
    node('h3','闭卷复述',head).id='guide-recall-title';
    const close=node('button','返回讲解',head);close.addEventListener('click',()=>dialog.close());
    node('p',guide.check_prompt,dialog);
    const label=node('label','用自己的话解释',dialog);
    const input=node('textarea',undefined,label);input.rows=4;input.maxLength=8000;
    input.value=saved(context,'answer');input.addEventListener('input',()=>save(context,'answer',input.value));
    const submit=node('button','提交并请 AI 核对',dialog);submit.className='primary';
    const status=node('p',undefined,dialog);status.setAttribute('role','status');
    const output=node('div',undefined,dialog);output.className='recall-result';
    const history=node('details',undefined,dialog);
    node('summary','上次复述与核对',history);
    const past=node('div',undefined,history);
    let last=previous.answer?previous:null;
    function showAnswer(target,result){
      target.replaceChildren();
      if(result.feedback){
        const sections=[['right','说对的关系'],['repair','需要修正'],['missing','还需补充']];
        sections.forEach(([key,label])=>{
          if(result.feedback[key]){node('strong',label,target);node('p',result.feedback[key],target);}
        });
      }
      const reference=node('details',undefined,target);reference.open=!result.feedback;
      node('summary','核对要点 · AI 辅助稿',reference);
      node('p',result.reference,reference).className='guide-reference';
      node('p','首次作答 · '+result.answer.first,target).className='guide-label';
      node('p','已保留 '+result.answer.attempts.length+' 次不同作答',target).className='guide-label';
    }
    open.addEventListener('click',()=>{
      if(!submit.disabled){output.replaceChildren();status.textContent='';}
      history.hidden=!last;
      if(last)showAnswer(past,last);
      history.open=false;dialog.showModal();input.focus();
    });
    dialog.addEventListener('close',()=>open.focus());
    submit.addEventListener('click',async()=>{
      const answer=input.value.trim();
      if(!answer){status.textContent='请先写下自己的复述。';input.focus();return;}
      submit.disabled=true;status.textContent='正在保存复述并核对…';
      try{
        const result=await post('/api/study-guide-recall',{...context,revision:guide.revision,answer});
        if(!same(context)||!dialog.isConnected)return;
        showAnswer(output,result);last=result;past.replaceChildren();history.hidden=true;
        status.textContent=result.feedback_msg||'复述已保存。';
      }catch(e){if(dialog.isConnected)status.textContent=e.message;}
      finally{submit.disabled=false;}
    });
  }

  function render(j,c){
    const box=el('guide-content');box.replaceChildren();currentSteps=null;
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
      renderSteps(g,c,box,j.stale);
      renderRecall(g,c,box,j,j.stale);
      const details=node('details',undefined,box);details.className='guide-more';node('summary','查看完整导读',details);
      if(g.prerequisites.length){node('h3','必要前置',details);list(details,g.prerequisites.map(x=>x.term+'：'+x.meaning));}
      g.figures.forEach(f=>{node('h3','对照原图 · '+f.anchor,details);list(details,f.steps,true);});
      if(g.mechanism.length){node('h3','把机制串起来',details);list(details,g.mechanism,true);}
      if(g.uncertainties.length){node('h3','待核实',details);list(details,g.uncertainties);}
    }
    renderClips(j.clips||[]);
  }
  async function load(){
    const c=current(), seq=++sequence;
    currentSteps=null;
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
    message('正在读取原页并整理必要前置与图解…');
    const j=await post('/api/study-guide-generate',c);
    if(same(c)){render(j,c);message(j.cached?'已读取现有辅助稿，没有重新生成':'辅助讲解已保存，请对照原图核对');}
  }));
  el('guide-jobs-load').addEventListener('click',()=>action(()=>loadJobs()));
  el('guide-connect').addEventListener('click',()=>action(async()=>{await post('/api/study-video-configure',{workbench:el('guide-workbench').value.trim()});await loadJobs();}));
  el('guide-job').addEventListener('change',()=>{const r=jobRows.find(x=>x.id===el('guide-job').value);if(r){el('guide-start').value=r.start;el('guide-end').value=Math.min(r.end,r.start+300);}});
  el('guide-attach').addEventListener('click',()=>action(async c=>{
    const r=await post('/api/study-video-attach',{...c,job_id:el('guide-job').value,source_kind:el('guide-source').value,start:el('guide-start').value,end:el('guide-end').value});
    if(same(c)){await load();message(r.duplicate?'这段已关联，没有重复保存':'已关联；请核对视频内容是否对应当前课件页');}
  }));
  document.addEventListener('reader-page-change',load);
  document.addEventListener('reader-guide-step',event=>{
    const step=event.detail;
    if(!step)return;
    if(step.revision===currentSteps?.revision){
      currentSteps.select(step.step);
      const card=currentSteps.card;
      requestAnimationFrame(()=>card.scrollIntoView({block:'start',behavior:'instant'}));
    }else message('原导读版本已更新，已打开这一页的导读。');
  });
  load();
})();
'''
