"""One ordinary-Chat handoff panel shared by the reader and calculation page."""
import json

CSS = '''
#chatgpt-handoff{box-sizing:border-box;width:min(900px,96vw);max-height:90vh;overflow:auto;padding:22px;background:#142025;color:#e8eef0;border:1px solid #58747c;border-radius:16px;line-height:1.7;text-align:left}
#chatgpt-handoff::backdrop{background:#061014bb}#chatgpt-handoff h2{margin:0;font-size:21px}
#chatgpt-handoff .chatgpt-top{display:flex;justify-content:space-between;gap:15px;align-items:start;position:sticky;top:-22px;z-index:2;background:#142025;padding:8px 0 10px}
#chatgpt-handoff .chatgpt-step{padding-top:15px;border-top:1px solid #47616b;margin-top:16px}
#chatgpt-handoff .chatgpt-hint{font-size:13px;color:#b8cbd2}#chatgpt-handoff a{color:#8cdbd0}
#chatgpt-handoff label{display:block;margin:10px 0}#chatgpt-handoff textarea{display:block;box-sizing:border-box;width:100%;padding:12px;resize:vertical;min-height:120px;background:#0d171c;color:#edf3f4;border:1px solid #58747c;border-radius:9px;font:14px/1.7 sans-serif}
#chatgpt-handoff button{padding:8px 12px;margin:3px 6px 3px 0;border:1px solid #58747c;border-radius:8px;background:#23404a;color:#f1f5f6;cursor:pointer;font:inherit}
#chatgpt-handoff button:disabled{opacity:.6;cursor:wait}#chatgpt-handoff .chatgpt-images{display:flex;flex-wrap:wrap;gap:14px}
#chatgpt-handoff figure{margin:4px 0;max-width:100%}#chatgpt-handoff img{display:block;max-width:100%;max-height:230px;object-fit:contain;background:#fff;border-radius:8px}
#chatgpt-handoff [hidden]{display:none!important}#chatgpt-status{white-space:pre-wrap;overflow-wrap:anywhere;color:#a8edda}
#chatgpt-handoff input[type=file]{max-width:100%}.composer-tools{flex-wrap:wrap}
@media(max-width:520px){#chatgpt-handoff{padding:14px;width:97vw}#chatgpt-handoff h2{font-size:18px}#chatgpt-handoff .chatgpt-top{top:-14px}}
'''

INNER = '''
<div class="chatgpt-top"><div><h2>交给普通 ChatGPT Chat</h2><p id="chatgpt-context" class="chatgpt-hint"></p></div><button id="chatgpt-close" type="button">关闭</button></div>
<p class="chatgpt-hint">这里准备材料。请亲自在普通 Chat 中发送、上传图片，再导回结果。Chat 自己的使用限制以它的界面为准。</p>
<div class="chatgpt-step"><strong>1 · 复制说明，附上图片</strong>
 <textarea id="chatgpt-prompt" rows="6" readonly aria-label="复制到普通Chat的任务说明"></textarea>
 <p><button id="chatgpt-copy" type="button">复制任务说明</button> <a id="chatgpt-open" href="https://chatgpt.com/" target="_blank" rel="noopener noreferrer">打开普通 ChatGPT</a></p>
 <div id="chatgpt-attachments" class="chatgpt-images"></div>
 <p id="chatgpt-attachment-note" class="chatgpt-hint"></p>
</div>
<div class="chatgpt-step"><strong>2 · 导回这次回答</strong>
 <label><input id="chatgpt-attached" type="checkbox"> 我已把上面的配套图片上传到普通 Chat</label>
 <label id="chatgpt-answer-label" for="chatgpt-answer">粘贴 Chat 回答</label>
 <textarea id="chatgpt-answer" rows="7" maxlength="40000" placeholder="在普通Chat中复制回答，再粘贴到这里。不会自动改写你的笔记或作答。"></textarea>
 <p><button id="chatgpt-import" type="button">保存到这次任务</button> <a id="chatgpt-task-link">这次任务的本地链接</a></p>
</div>
<div id="chatgpt-image-tools" class="chatgpt-step" hidden><strong>导回 Chat 图稿或参考图</strong>
 <p class="chatgpt-hint">生图、找图、图表、公式与课件页重做均在普通 Chat 中处理。专门的图像任务可以先导回图片，文字说明稍后保存。</p>
 <label>导回产物类型 <select id="chatgpt-image-action"><option value="generate">AI教学示意图</option><option value="search">Chat找到的外部参考图</option><option value="diagram">Chat绘制的图表</option><option value="formula">Chat重排的公式</option><option value="page">Chat重做的课件页</option></select></label>
 <div id="chatgpt-source-fields" hidden><p class="chatgpt-hint">仅记录你从 Chat 带回的信息，尚未核实。未说明的字段可留空。</p>
  <label>来源页 <input id="chatgpt-source-page" type="url" maxlength="1200" style="width:100%"></label>
  <label>图片链接 <input id="chatgpt-source-image" type="url" maxlength="1200" style="width:100%"></label>
  <label>作者 <input id="chatgpt-source-author" maxlength="200"></label><label>许可 <input id="chatgpt-source-license" maxlength="200"></label>
 </div>
 <label>选择 PNG / JPEG / WebP <input id="chatgpt-generated-image" type="file" accept="image/png,image/jpeg,image/webp"></label>
 <div id="chatgpt-imported-images" class="chatgpt-images"></div>
</div>
<p id="chatgpt-status" role="status" aria-live="polite"></p>
'''
MODAL = '<dialog id="chatgpt-handoff" aria-label="普通Chat任务交接">' + INNER + '</dialog>'

JS = r'''
(() => {
  const el=id=>document.getElementById(id), root=el('chatgpt-handoff');
  if(!root)return;
  let current=null, callback=null, sequence=0, busy=false;
  const message=t=>{el('chatgpt-status').textContent=t;};
  const stored=k=>{try{return localStorage.getItem(k)||'';}catch(e){return '';}};
  const save=(k,v)=>{try{localStorage.setItem(k,v);}catch(e){}};
  const draftKey=j=>'chatgpt:answer:'+j.id;
  const remember=()=>{if(current&&!current.answer)save(draftKey(current),el('chatgpt-answer').value);};
  const open=()=>{root.hidden=false;if(root.showModal&&!root.open)root.showModal();};
  const locked=v=>{busy=v;el('chatgpt-copy').disabled=v;el('chatgpt-import').disabled=v;el('chatgpt-generated-image').disabled=v;el('chatgpt-image-action').disabled=v||!!(current&&current.target.kind==='visual');};
  const post=async(path,p)=>{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p)});const j=await r.json();if(!r.ok||!j.ok)throw Error(j.msg||'操作没有完成');return j;};
  const node=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(parent)parent.appendChild(n);return n;};
  const asset=(j,i)=>'/api/chatgpt-attachment?'+new URLSearchParams({course:j.target.course,id:j.id,index:String(i)});
  function showImages(images){
    const box=el('chatgpt-imported-images');box.replaceChildren();
    (images||[]).forEach(image=>{const f=node('figure',undefined,box);const link=node('a',undefined,f);link.href=image.src;link.target='_blank';link.rel='noopener';const im=node('img',undefined,link);im.src=image.src;im.alt=image.kind==='reference'?'外部参考图，来源待核实':'Chat图稿，待核对';node('figcaption',image.kind==='reference'?'外部参考图 · 用户导入 · 来源待核实 · 作者：'+(image.author||'未说明')+' · 许可：'+(image.license||'未说明'):'Chat重做 · 用户导入 · 待核对',f);if(image.kind==='reference'&&image.source_page){const source=node('a','查看提供的来源页',f);source.href=image.source_page;source.target='_blank';source.rel='noopener noreferrer';}});
  }
  function show(j){
    current=j;
    const t=j.target, practical=t.kind==='practice';
    el('chatgpt-context').textContent=t.course+' · '+(practical?'这次手写计算过程':'第 '+t.page+' 页 · '+(t.rect.join(',')==='0,0,100,100'?'整页':'选区'))+' · '+(j.state==='imported'?'已导回':j.state==='images_imported'?'图片已导回，文字说明可稍后保存':'材料已准备，待你发送');
    el('chatgpt-prompt').value=j.prompt;
    el('chatgpt-answer').value=j.answer||stored(draftKey(j));
    el('chatgpt-answer').readOnly=j.state==='imported';
    el('chatgpt-attached').checked=!!j.images_attached_user_reported;
    el('chatgpt-attached').disabled=j.state==='imported';
    el('chatgpt-answer-label').textContent=practical?'粘贴 Chat 回答末尾的完整校对 JSON 代码块':t.kind==='visual'?'文字说明（可选，可先在下方导回图片）':'粘贴 Chat 回答（普通文字即可）';
    el('chatgpt-import').textContent=j.state==='imported'?'再次核对已保存结果':'保存到这次任务';
    const images=el('chatgpt-attachments');images.replaceChildren();
    (j.attachments||[]).forEach((a,i)=>{const f=node('figure',undefined,images);const image=node('img',undefined,f);image.src=asset(j,i);image.alt=a.name;const link=node('a','下载 '+a.name,f);link.href=asset(j,i);link.download=a.name;});
    el('chatgpt-attachment-note').textContent=j.attachments.length?'请下载并上传这些图片；只复制说明不会自动附图。':'这次没有可用原图，仅依据提取文字。';
    el('chatgpt-task-link').href='/_chatgpt?'+new URLSearchParams({course:t.course,id:j.id});
    el('chatgpt-image-tools').hidden=practical||(!j.result&&t.kind!=='visual');
    el('chatgpt-image-action').value=t.action||'generate';
    el('chatgpt-image-action').disabled=t.kind==='visual';
    el('chatgpt-source-fields').hidden=el('chatgpt-image-action').value!=='search';
    ['page','image','author','license'].forEach(name=>{el('chatgpt-source-'+name).value='';});
    showImages(j.result_images);
    save('chatgpt:last:'+document.body.dataset.lesson,JSON.stringify({course:t.course,id:j.id}));
    message(j.state==='imported'?'首次导回结果已保存。继续提问请准备下一次任务。':j.state==='images_imported'?'图片已保存，可在阅读区查看。文字说明尚未导回。':'尚未向 ChatGPT 发送，也尚未生成回答。');
  }
  async function load(course,id){
    remember();const seq=++sequence;callback=null;open();locked(true);message('正在读取保存的交接任务…');
    try{const r=await fetch('/api/chatgpt-read?'+new URLSearchParams({course,id}));const j=await r.json();if(!r.ok||!j.ok)throw Error(j.msg||'无法读取');if(seq===sequence)show(j);}
    catch(e){if(seq===sequence)message(e.message);}finally{if(seq===sequence)locked(false);}
  }
  window.ChatGPTChat={
    run(payload,cb){
      remember();const seq=++sequence;callback=cb||null;open();locked(true);message('正在用本地材料准备任务…');
      post('/api/chatgpt-prepare',payload).then(j=>{if(seq!==sequence)return;show(j);if(cb)cb(j.result||{ok:false,handoff:true,msg:'材料已准备，等待你在普通 Chat 发送并导回。',task_id:j.id});})
        .catch(e=>{if(seq!==sequence)return;message(e.message);if(cb)cb({ok:false,msg:e.message});}).finally(()=>{if(seq===sequence)locked(false);});
      return true;
    },load,
    enabled(){return (el('q-channel')||{}).value!=='api';}
  };
  el('chatgpt-close').addEventListener('click',()=>{remember();if(root.close)root.close();else root.hidden=true;});
  el('chatgpt-answer').addEventListener('input',remember);
  el('chatgpt-image-action').addEventListener('change',()=>{el('chatgpt-source-fields').hidden=el('chatgpt-image-action').value!=='search';});
  el('chatgpt-copy').addEventListener('click',async()=>{try{await navigator.clipboard.writeText(el('chatgpt-prompt').value);message('已复制。请在普通 Chat 粘贴、附图并亲自发送。');}catch(e){el('chatgpt-prompt').focus();el('chatgpt-prompt').select();message('请按 Ctrl+C 复制已选说明。');}});
  el('chatgpt-import').addEventListener('click',async()=>{
    if(busy||!current)return;remember();const task=current,seq=sequence;locked(true);
    try{
      const j=await post('/api/chatgpt-import',{course:task.target.course,id:task.id,answer:el('chatgpt-answer').value,images_attached:el('chatgpt-attached').checked});
      if(seq!==sequence)return;
      const r=await fetch('/api/chatgpt-read?'+new URLSearchParams({course:task.target.course,id:task.id}));const updated=await r.json();
      if(!r.ok||!updated.ok)throw Error('结果已保存，任务详情暂未读取；可稍后重新打开本地链接。');
      show(updated);message('已导回并保存。AI内容待核对；原笔记和首次作答保留。');
      if(callback)callback(j);
      window.dispatchEvent(new CustomEvent('chatgpt-result',{detail:j}));
      if(window.__reloadLadder)window.__reloadLadder();
    }catch(e){if(seq===sequence)message(e.message);}finally{if(seq===sequence)locked(false);}
  });
  el('chatgpt-generated-image').addEventListener('change',async()=>{
    const file=el('chatgpt-generated-image').files[0],task=current,seq=sequence;
    if(!file||!task||(!task.result&&task.target.kind!=='visual')||busy)return;
    if(file.size>16*1024*1024){message('请选择16MB以内的图片。');return;}
    remember();const action=el('chatgpt-image-action').value;
    const metadata=action==='search'?{source_page:el('chatgpt-source-page').value,image_url:el('chatgpt-source-image').value,author:el('chatgpt-source-author').value,license:el('chatgpt-source-license').value}:{};
    locked(true);
    try{
      const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(Error('图片读取失败'));reader.readAsDataURL(file);});
      const j=await post('/api/chatgpt-import-image',{course:task.target.course,id:task.id,action,metadata,data_url:data});
      if(seq!==sequence)return;
      const r=await fetch('/api/chatgpt-read?'+new URLSearchParams({course:task.target.course,id:task.id}));const updated=await r.json();
      if(!r.ok||!updated.ok)throw Error('图片已保存，任务详情暂未读取；可重新打开本地链接。');
      show(updated);message('图片已保存，可在阅读区查看或点击原尺寸。内容与来源仍待核对。');
      window.dispatchEvent(new CustomEvent('chatgpt-image',{detail:j}));if(window.__reloadLadder)window.__reloadLadder();
    }catch(e){if(seq===sequence)message(e.message);}finally{if(seq===sequence)locked(false);el('chatgpt-generated-image').value='';}
  });
  const resume=el('chatgpt-resume');if(resume)resume.addEventListener('click',()=>{try{const last=JSON.parse(stored('chatgpt:last:'+document.body.dataset.lesson));load(last.course,last.id);}catch(e){open();message('还没有保存的交接任务，请先准备材料。');}});
})();
'''


def page(course, identity='', attempt_id=''):
    import ui
    # JSON embedded in script is escaped independently from HTML attributes.
    args = json.dumps([course, identity, attempt_id], ensure_ascii=False).replace('<', '\\u003c')
    start = ('const [course,id,attempt]=' + args + ';'
             'if(id)window.ChatGPTChat.load(course,id);'
             'else if(attempt)window.ChatGPTChat.run({kind:"practice",course,attempt_id:attempt});')
    body = '<h1>普通 Chat 交接</h1><p>准备材料、亲自发送、再导回学习库。</p>'
    body += '<section id="chatgpt-handoff">' + INNER + '</section><script>' + JS + start + '</script>'
    return ui.page('普通 Chat 交接', 'practice' if attempt_id else 'courses', body, css=CSS)
