"""原件阅读器的阅读布局与大图窗；不保存内容，不调用模型。"""

CSS = r'''
.reader-tools{position:relative}
.reader-tools>summary,#ask-settings>summary{cursor:pointer;color:#c4d9ca;font-size:13px;padding:8px 5px}
.reader-menu{position:absolute;z-index:6;top:100%;right:0;display:grid;min-width:140px;padding:6px;
 background:#20282b;border:1px solid #4d5e56;border-radius:8px;box-shadow:0 5px 15px #0005}
.reader-menu>*{text-align:left;padding:8px 10px}
.reader-menu button{background:transparent;border:0}
.visual-tools{margin:8px 0}
.visual-tools>summary{cursor:pointer;font-size:13px;color:#b9d5c5;padding:7px 0}
#ask-settings .composer-tools{flex-wrap:wrap}
.composer{overflow-y:auto;max-height:60%}
main#main{min-height:0;overflow:hidden}
aside#side{width:clamp(390px,36vw,540px);flex:0 0 clamp(390px,36vw,540px)}
body.reader-wide aside#side{width:min(66vw,960px);flex-basis:min(66vw,960px)}
.reader-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 16px;border-bottom:1px solid #30363e}
.reader-heading strong{font-size:16px}.reader-heading button{font-size:12px}
#side>.tabs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr))}
#side>.tabs button{min-width:0;white-space:nowrap}
.scope-bar{display:flex;gap:8px;align-items:center;padding:10px 14px;border-bottom:1px solid #30363e;background:#20262b}
.scope-bar .qctx{flex:1;min-width:0;border:0;padding:0;background:transparent;font-size:13px;color:#b8e0c8}
.scope-bar button{flex:none;font-size:12px}
#explain-scroll{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable}
#ladderflow{overflow:visible;padding:10px 16px 20px}
#ladderflow:empty{padding:0}
.turn.ai{margin-right:0;font-size:15px;line-height:1.85;overflow-wrap:anywhere}
.turn.figs{padding:12px;overflow-wrap:anywhere}
.turn.figs img{width:100%;cursor:zoom-in}
.turn.figs img:focus-visible{outline:3px solid #7fc9a0;outline-offset:3px}
.fig .image-notes{font-size:14px}
.fig a{color:#9bdbba;text-underline-offset:3px}.fig a:hover{color:#d3ffe5}
.composer{flex:none;padding:10px 14px 12px;border-top:1px solid #30363e;background:#1e2329}
.composer-tools{display:flex;align-items:center;gap:8px;margin-bottom:8px;color:#b2bcc6;font-size:12px}
.composer select{background:#161b20;color:#e8e6e3;border:1px solid #424d58;border-radius:6px;padding:5px;font:inherit;max-width:100%}
.composer .lrow{border:0;padding:0;align-items:flex-end}
#qbox{flex:1;min-width:0;width:100%;resize:vertical;min-height:64px;max-height:180px;border:1px solid #424d58;border-radius:9px;background:#14181d;color:#e8e6e3;font:inherit;font-size:15px;line-height:1.65;padding:9px 11px}
#qbox:focus{outline:2px solid #7fc9a0;border-color:transparent}
#qsend{min-height:44px}button:disabled{opacity:.55;cursor:wait}
#question-status{font-size:12px;line-height:1.6;color:#b2bcc6;margin-top:6px;overflow-wrap:anywhere}
#question-status:empty{display:none}
.turn.ctx{white-space:normal;font-size:13px;line-height:1.8}
dialog#figure-reader{width:calc(100vw - 32px);max-width:1680px;height:calc(100dvh - 32px);max-height:none;margin:auto;padding:0;border:1px solid #58636e;border-radius:14px;color:#e8e6e3;background:#171c22;overflow:hidden}
#figure-reader::backdrop{background:rgba(0,0,0,.82)}
#figure-reader[open]{display:flex;flex-direction:column}
.figure-toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:12px 16px;border-bottom:1px solid #3b4551;flex:none}
.figure-toolbar h2{font-size:16px;line-height:1.6;margin:0 auto 0 0;min-width:0;overflow-wrap:anywhere}
.figure-toolbar button{min-height:38px}.figure-toolbar output{min-width:48px;text-align:center;font-variant-numeric:tabular-nums}
.figure-body{display:flex;flex:1;min-height:0;min-width:0}
#figure-viewport{flex:1;min-width:0;min-height:0;overflow:auto;background:#101318;cursor:grab;overscroll-behavior:contain;outline-offset:-3px}
#figure-viewport.dragging{cursor:grabbing;user-select:none}
#figure-canvas{width:max-content;min-width:100%;min-height:100%;display:flex;align-items:center;justify-content:center;padding:20px}
#figure-image{display:block;max-width:none;max-height:none;flex:none;height:auto;user-select:none;background:white;border-radius:4px}
#figure-notes{width:310px;flex:none;overflow:auto;border-left:1px solid #3b4551;padding:16px 20px;font-size:15px;line-height:1.9;overflow-wrap:anywhere}
#figure-notes h3{font-size:16px;margin:0 0 10px}#figure-notes p{margin:8px 0 16px}
#figure-notes ol{padding-left:22px}#figure-notes li{margin:14px 0}#figure-notes blockquote{font-size:13px;color:#b7c6c0;margin:8px 0;border-left:2px solid #7fc9a0;padding-left:10px}
#figure-notes a{color:#9bdbba}#figure-status{padding:7px 16px;border-top:1px solid #3b4551;color:#b2bcc6;font-size:12px;flex:none}
@media(max-width:760px){
 #srvbadge[data-state="connected"]{display:none}
 .wrap{flex-direction:column;height:100dvh}
 main#main{height:45%;min-height:150px;flex:none}
 main#main .scroller{min-height:0;padding:12px 12px 24px}
 aside#side,body.reader-wide aside#side{width:100%;flex:1;min-height:0;border-left:0;border-top:1px solid #424d58}
 body.reader-wide main#main{display:none}
 .reader-heading{padding:7px 12px}.reader-heading strong{font-size:14px}
 .bar{padding:6px 10px;gap:6px}.bar .hint{font-size:11px}.bar button{padding:3px 7px}
 .bar #pinput,.bar #mkbtn,.bar>.reader-tools>summary,.bar>a{min-height:44px;min-width:44px;box-sizing:border-box}
 .bar>.reader-tools>summary{padding:0 6px;line-height:44px}
 .bar>a{display:inline-flex;align-items:center}
 .scope-bar{padding:8px 12px}.composer{padding:8px 12px}#qbox{min-height:54px}
 dialog#figure-reader{width:100vw;height:100dvh;border-radius:0;border:0}
 .figure-body{flex-direction:column}#figure-viewport{flex:1;min-height:180px}
 #figure-notes{width:100%;max-height:31%;border-left:0;border-top:1px solid #3b4551;padding:10px 16px;font-size:14px}
 .figure-toolbar{gap:6px;padding:8px 10px}.figure-toolbar h2{width:100%;font-size:14px}
 .figure-toolbar button{font-size:12px;padding:4px 8px;min-height:36px}
 #figure-status{padding:5px 10px;font-size:11px}
}
'''

MODAL = '''
<dialog id="figure-reader" aria-labelledby="figure-title" aria-describedby="figure-status">
 <div class="figure-toolbar">
  <h2 id="figure-title">大图阅读</h2>
  <button id="figure-zoom-out" aria-label="缩小图片">−</button><output id="figure-zoom" aria-live="polite">100%</output>
  <button id="figure-zoom-in" aria-label="放大图片">＋</button>
  <button id="figure-fit">适合窗口</button><button id="figure-actual">原尺寸</button>
  <button id="figure-close" autofocus>返回讲解 · Esc</button>
 </div>
 <div class="figure-body">
  <div id="figure-viewport" tabindex="0" aria-label="图片阅读区，可滚动或拖动查看">
   <div id="figure-canvas"><img id="figure-image" alt="" draggable="false"></div>
  </div>
  <aside id="figure-notes" aria-label="本图说明与编号注解"></aside>
 </div>
 <div id="figure-status" role="status">放大后可拖动或滚动看细节；注解保留在旁边。</div>
</dialog>
'''

JS = r'''
(() => {
  const el = id => document.getElementById(id), dialog = el('figure-reader');
  if (!dialog) return;
  const image = el('figure-image'), viewport = el('figure-viewport');
  image.referrerPolicy = 'no-referrer';
  let zoom = 1, opener = null, drag = null, current = null;
  const node = (tag, text, parent) => {const n=document.createElement(tag);n.textContent=text;parent.appendChild(n);return n;};
  const resize = scale => {
    zoom = Math.max(.2, Math.min(5, scale));
    image.style.width = Math.round((image.naturalWidth || 1000) * zoom) + 'px';
    el('figure-zoom').textContent = Math.round(zoom * 100) + '%';
    el('figure-zoom-out').disabled = zoom <= .2;
    el('figure-zoom-in').disabled = zoom >= 5;
  };
  function fit(){
    if(!dialog.open || !image.naturalWidth)return;
    resize(Math.min(1, (viewport.clientWidth-40)/image.naturalWidth,
      (viewport.clientHeight-40)/image.naturalHeight));
    viewport.scrollTo(0,0);
  }
  function readableSize(){
    if(!dialog.open || !image.naturalWidth)return;
    resize(viewport.clientWidth<600?1:Math.max(.75,Math.min(1,(viewport.clientWidth-40)/image.naturalWidth)));
    viewport.scrollTo(0,0);
  }
  function link(parent, label, url){
    if (!url || !(url.startsWith('/') || url.startsWith('https://'))) return;
    const a=node('a', label, parent);a.href=url;a.target='_blank';a.rel='noopener noreferrer';
  }
  window.__openReaderFigure = (item, source) => {
    opener=source;current=item;drag=null;
    const notes=el('figure-notes');notes.replaceChildren();
    el('figure-title').textContent=item.caption || '大图阅读';
    node('h3','对照这张图读',notes);
    const identity=item.kind==='generated'?'AI 教学示意图 · 待核对 · 非真实比例':item.kind==='annotated'?'AI 辅助标注 · 待核对':'';
    if(identity)node('p',identity,notes);
    if(item.guide)node('p',item.guide,notes);
    if((item.notes||[]).length){
      const list=node('ol','',notes);
      item.notes.forEach(n=>{const li=node('li',n.label+'：'+n.explanation,list);if(n.quote)node('blockquote','对应讲解：“'+n.quote+'”',li);});
    }else node('p',item.caption||'请结合当前回答与原材料核对。',notes);
    if(item.domain)node('p','来源：'+item.domain+(item.gate===null?'（未经核对）':''),notes);
    if(item.author||item.license)node('p',[item.author&&'作者：'+item.author,item.license&&'许可：'+item.license].filter(Boolean).join(' · '),notes);
    link(node('p','',notes),'查看来源页',item.source_page||item.url||'');
    link(node('p','',notes),'查看未标注的原图',item.original_src||'');
    image.alt=item.caption||'当前讲解配图';
    el('figure-status').textContent='放大后可拖动或滚动看细节；注解保留在旁边。';
    image.style.visibility='hidden';
    image.onload=()=>{if(current===item){image.style.visibility='';readableSize();}};
    image.onerror=()=>{if(current===item){image.style.visibility='';el('figure-status').textContent='图片未能读取，请返回讲解后重试；说明与来源仍保留。';}};
    image.src=item.src;
    if(!dialog.open)dialog.showModal();
    if(image.complete&&image.naturalWidth){image.style.visibility='';readableSize();}
    el('figure-close').focus();
  };
  el('figure-close').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{current=null;drag=null;viewport.classList.remove('dragging');if(opener&&opener.isConnected)opener.focus();});
  el('figure-fit').addEventListener('click',fit);
  el('figure-actual').addEventListener('click',()=>resize(1));
  el('figure-zoom-in').addEventListener('click',()=>resize(zoom*1.25));
  el('figure-zoom-out').addEventListener('click',()=>resize(zoom/1.25));
  viewport.addEventListener('wheel',e=>{if(e.ctrlKey){e.preventDefault();resize(zoom*(e.deltaY<0?1.1:1/1.1));}},{passive:false});
  viewport.addEventListener('pointerdown',e=>{
    if(e.pointerType!=='mouse'||e.button!==0)return;
    drag={x:e.clientX,y:e.clientY,left:viewport.scrollLeft,top:viewport.scrollTop};
    viewport.setPointerCapture(e.pointerId);viewport.classList.add('dragging');e.preventDefault();
  });
  viewport.addEventListener('pointermove',e=>{if(drag){viewport.scrollLeft=drag.left+drag.x-e.clientX;viewport.scrollTop=drag.top+drag.y-e.clientY;}});
  const end=()=>{drag=null;viewport.classList.remove('dragging');};
  viewport.addEventListener('pointerup',end);viewport.addEventListener('pointercancel',end);
  window.addEventListener('resize',()=>{if(dialog.open)readableSize();});
  const width=el('reader-width');
  width.addEventListener('click',()=>{
    const wide=document.body.classList.toggle('reader-wide');
    width.textContent=wide?'返回对照':'展开讲解';width.setAttribute('aria-pressed',String(wide));
  });
})();
'''
