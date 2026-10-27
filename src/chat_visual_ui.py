"""Display Chat-authored visual artifacts next to their unchanged source page."""

CSS = '''
#chat-visual-panel{margin:10px 16px;padding:10px 12px;border:1px solid #40545a;border-radius:10px;line-height:1.7}
#chat-visual-panel summary{cursor:pointer;font-weight:600}#chat-visual-panel button,#chat-visual-panel select{margin:5px 5px 5px 0;max-width:100%}
#chat-visual-status{font-size:12px;color:#bad2d6}#chat-visual-gallery{display:grid;gap:12px}
#chat-visual-gallery img{max-width:100%;max-height:230px;object-fit:contain;cursor:zoom-in;background:#fff}
#chat-visual-gallery figure{margin:0}#chat-visual-gallery figcaption{font-size:12px;overflow-wrap:anywhere}
figure.pg[data-chat-replaced="true"] .layer{display:none!important}
figure.pg[data-chat-replaced="true"]>figcaption{color:#b7f4dd;background:#123c31}
'''

PANEL = '''
<details id="chat-visual-panel" open><summary>Chat 重做图页与公式</summary>
 <p><button id="chat-redo-page" type="button">Chat 重做本页</button><button id="chat-redo-formula" type="button">Chat 重排公式</button></p>
 <label for="chat-page-view">本页显示 </label><select id="chat-page-view"><option value="original">原始课件</option><option value="chat" disabled>Chat 重做页 · 待核对</option></select>
 <button id="chat-visual-refresh" type="button">读取导回产物</button>
 <p id="chat-visual-status" role="status">新图页和公式由普通 Chat 处理；导回前显示原件。</p>
 <div id="chat-visual-gallery"></div>
</details>
'''

JS = r'''
(() => {
  const el=id=>document.getElementById(id);
  if(!el('chat-visual-panel'))return;
  let loaded='',sequence=0,images=[];
  const originals=new Map();
  const current=()=>({course:document.body.dataset.course,lesson:document.body.dataset.lesson,page:Number(el('pinput').value)||1});
  const key=c=>c.lesson+'#'+c.page;
  const preference=c=>'chat-page-view:'+key(c);
  const preferred=c=>{try{return localStorage.getItem(preference(c))||'chat';}catch(e){return 'chat';}};
  const labels={generate:'AI教学示意',search:'外部参考图',diagram:'Chat图表',formula:'Chat重排公式',page:'Chat重做页'};
  function showPage(c){
    const figure=el('p'+c.page),img=figure&&figure.querySelector('img');if(!img)return;
    let original=originals.get(c.page);
    if(!original||original.node!==img){original={node:img,src:img.getAttribute('src'),width:img.getAttribute('width'),height:img.getAttribute('height')};originals.set(c.page,original);}
    const chosen=images.filter(image=>image.operation==='page').at(-1),using=el('chat-page-view').value==='chat'&&chosen;
    img.src=using?chosen.src:original.src;
    for(const name of ['width','height']){const value=using?chosen[name]:original[name];if(value)img.setAttribute(name,String(value));else img.removeAttribute(name);}
    img.alt='第 '+c.page+' 页'+(using?' · Chat重做，待核对':' · 原始课件');
    figure.dataset.chatReplaced=using?'true':'false';
    figure.querySelector('figcaption').textContent='第 '+c.page+' 页'+(using?' · Chat重做 · 待核对（切回原件可框选）':' · 原始课件');
    el('mkbtn').disabled=!!using;
  }
  function render(c){
    const hasPage=images.some(image=>image.operation==='page'),selector=el('chat-page-view');
    selector.querySelector('[value="chat"]').disabled=!hasPage;
    selector.value=hasPage&&preferred(c)==='chat'?'chat':'original';
    const gallery=el('chat-visual-gallery');gallery.replaceChildren();
    images.forEach(image=>{
      const figure=document.createElement('figure'),im=document.createElement('img'),caption=document.createElement('figcaption');
      im.src=image.src;im.alt=labels[image.operation]||'Chat导回图稿';im.tabIndex=0;
      im.onclick=()=>{if(window.__openReaderFigure)window.__openReaderFigure(image,im);};
      im.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();im.onclick();}};
      caption.textContent=(labels[image.operation]||'Chat图稿')+' · 用户导入 · '+(image.kind==='reference'?'来源与许可待核实':'内容待核对');
      figure.append(im,caption);gallery.appendChild(figure);
    });
    el('chat-visual-status').textContent=images.length?'第 '+c.page+' 页 · 已导回 '+images.length+' 张产物；Chat重做页可切回原件，公式图可点击放大。':'第 '+c.page+' 页 · 尚未导回Chat图稿；点击上方按钮准备任务。';
    showPage(c);
  }
  async function load(){
    const c=current(),seq=++sequence;loaded=key(c);
    try{const r=await fetch('/api/chatgpt-visuals?'+new URLSearchParams(c));const j=await r.json();if(!r.ok||!j.ok)throw Error(j.msg||'暂时无法读取图稿');
      if(seq!==sequence||key(current())!==key(c))return;images=j.images||[];render(c);
    }catch(e){if(seq===sequence)el('chat-visual-status').textContent=e.message;}
  }
  function prepare(action){
    if(!window.ChatGPTChat){el('chat-visual-status').textContent='请重新打开学习库以载入普通Chat交接。';return;}
    const c=current(),ctx=window.__chatVisualContext?window.__chatVisualContext(c.page):{...c,tid:'visual:p'+c.page,rect:[0,0,100,100]};
    window.ChatGPTChat.run({...ctx,kind:'visual',action,question:action==='page'?'请对照完整原件重做本页，保留全部题设、数值、公式与图中关系':'请对照原件重新排版本页或选区的公式，保留所有符号、变量与适用条件'});
  }
  el('chat-redo-page').addEventListener('click',()=>prepare('page'));
  el('chat-redo-formula').addEventListener('click',()=>prepare('formula'));
  el('chat-visual-refresh').addEventListener('click',load);
  el('chat-page-view').addEventListener('change',()=>{const c=current();try{localStorage.setItem(preference(c),el('chat-page-view').value);}catch(e){}showPage(c);});
  window.addEventListener('chatgpt-image',load);
  window.addEventListener('chatgpt-result',event=>{if(event.detail?.kind==='visual')load();});
  setInterval(()=>{if(key(current())!==loaded)load();},500);
  window.addEventListener('load',load,{once:true});
  load();
})();
'''
