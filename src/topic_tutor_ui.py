"""专题导师侧栏；安全文本渲染、窄屏折叠、失败保留输入。"""
import billing_ui

CSS = """
body[data-unit] .content{max-width:1520px;padding:26px 24px 80px}
.topic-layout{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:22px;align-items:start}
.topic-layout>.wrap{min-width:0;max-width:820px;width:100%}
.topic-tutor{min-width:0;position:sticky;top:16px;border:1px solid var(--line);border-radius:14px;background:var(--card);overflow:hidden}
.topic-tutor>details>summary{padding:14px 16px;cursor:pointer;font-weight:700;background:var(--acc2)}
.tutor-body{padding:14px;max-height:calc(100dvh - 115px);overflow:auto;overscroll-behavior:contain}
.tutor-body p{font-size:13px;line-height:1.75;margin:7px 0;overflow-wrap:anywhere}
.tutor-body label{display:block;font-size:13px;font-weight:600;margin:8px 0}
.tutor-body select{width:100%;min-width:0;padding:7px;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:7px}
.tutor-actions{display:flex;flex-wrap:wrap;gap:6px;margin:9px 0}
.tutor-actions button,.tutor-clue{font-size:12px;padding:7px 9px;white-space:normal}
.tutor-body textarea{min-height:88px;max-height:200px;font-size:13px}
.tutor-turn{padding:9px 11px;margin:8px 0;border-radius:9px;background:var(--bg);overflow-wrap:anywhere}
.tutor-turn[data-role="user"]{border-left:3px solid var(--acc)}
.tutor-turn>strong{font-size:12px;color:var(--dim)}
.tutor-turn p{white-space:pre-wrap}
.tutor-body details{border-top:1px solid var(--line);padding:9px 0;margin-top:10px}
.tutor-body summary{cursor:pointer;font-size:12px;color:var(--dim)}
.tutor-pending{padding:10px;border:1px solid var(--acc);border-radius:9px;margin:10px 0;background:var(--acc2)}
#tutor-status{min-height:22px;color:var(--dim)}
#tutor-selection{font-size:12px;padding:6px;background:var(--bg);border-radius:6px}
.tutor-clues{padding-left:18px;font-size:12px;line-height:1.7}
.tutor-clues li{margin:8px 0}
@media(max-width:1080px){
 .topic-layout{grid-template-columns:minmax(0,1fr)}
 .topic-tutor{order:-1;top:6px;z-index:4}
 .tutor-body{max-height:70dvh}
 .topic-layout>.wrap{max-width:820px}
}
@media(max-width:600px){body[data-unit] .content{padding:16px 12px 70px}}
"""

HTML = """
<aside class="topic-tutor" aria-label="旁边的AI导师">
<details id="tutor-panel" open><summary>AI 导师 · 答疑与复习</summary>
<div class="tutor-body">
""" + billing_ui.HTML + """
<p>随时问不懂的地方。先讲清楚，再追问一题；想检验自己时，开始一次复习。</p>
<label for="tutor-section">当前讨论的小节</label><select id="tutor-section"></select>
<div class="tutor-actions"><button type="button" id="tutor-capture">引用选中文字</button><button type="button" id="tutor-clear" hidden>清除引用</button></div>
<p id="tutor-selection">可以先在左侧选中文字，再引用到问题里。</p>
<div id="tutor-current" aria-live="polite" data-math-text></div>
<div id="tutor-pending" class="tutor-pending" hidden data-math-text></div>
<form id="tutor-form"><label for="tutor-input" id="tutor-input-label">想问什么？</label>
<textarea id="tutor-input" maxlength="4000" placeholder="例如：图里的箭头为什么这样画？"></textarea>
<div class="tutor-actions"><button class="primary" type="submit" id="tutor-send">发送问题</button><button type="button" id="tutor-ask" hidden>先问个问题</button><button type="button" id="tutor-review">围绕问题复习一题</button></div>
</form><p id="tutor-status" role="status" aria-live="polite"></p>
<details id="tutor-history"><summary id="tutor-history-title">历史对话</summary><div id="tutor-history-turns" data-math-text></div></details>
<details><summary>待练线索与 AI 反馈</summary><ul class="tutor-clues" id="tutor-clues"></ul></details>
<p class="hint">提问只提供线索；复习反馈是 AI 判断，需核对。一次答对后仍可换情境复测。</p>
<noscript><p>启用 JavaScript 后可与导师互动；课程正文仍可直接阅读。</p></noscript>
</div></details></aside>
"""

JS = r"""
(function(){
  var dataEl = document.getElementById('tutor-data');
  if (!dataEl) return;
  var D = JSON.parse(dataEl.textContent), state = D.state, busy = false;
  var section = document.getElementById('tutor-section');
  var box = document.getElementById('tutor-input');
  var status = document.getElementById('tutor-status');
  var selection = '', cachedSelection = '', pending = null, retry = null;
  var panel = document.getElementById('tutor-panel');
  if (window.matchMedia && window.matchMedia('(max-width:1080px)').matches) panel.open = false;
  D.sections.forEach(function(s){ var o=document.createElement('option'); o.value=s.id; o.textContent=s.title; section.appendChild(o); });
  var recent=(state.turns || []).slice(-1)[0];
  if(recent && D.sections.some(function(s){return s.id===recent.section;}))section.value=recent.section;
  function paragraphs(parent, text){
    String(text || '').split(/\n\s*\n/).forEach(function(t){
      if (!t.trim()) return;
      var sentences=t.match(/[^。！？]+[。！？]?/g) || [t], chunk='';
      function flush(){var p=document.createElement('p');p.textContent=chunk;parent.appendChild(p);chunk='';}
      sentences.forEach(function(s){if(chunk.length+s.length>140 && chunk)flush();chunk+=s;});
      if(chunk)flush();
    });
  }
  function showTurn(parent, role, text){
    var div=document.createElement('div'); div.className='tutor-turn'; div.setAttribute('data-role', role);
    var b=document.createElement('strong'); b.textContent=role==='user' ? '你' : 'AI 导师'; div.appendChild(b);
    paragraphs(div,text); parent.appendChild(div);
  }
  function render(next, fresh){
    state=next;
    var history=document.getElementById('tutor-history-turns'); history.replaceChildren();
    var turns=state.turns || [], current=document.getElementById('tutor-current');
    current.replaceChildren();
    var showCurrent=fresh && turns.length && turns[turns.length-1].kind!=='review';
    turns.forEach(function(t,i){
      var parent=showCurrent && i===turns.length-1 ? current : history;
      var meta=document.createElement('p');meta.className='hint';
      var title=D.sections.find(function(s){return s.id===t.section;});meta.textContent=(title ? title.title : '本单元')+' · '+(t.at || '');parent.appendChild(meta);
      showTurn(parent,'user',t.q); showTurn(parent,'assistant',t.a);
      if(window.BudgetUI)window.BudgetUI.append(parent,t.billing);
    });
    document.getElementById('tutor-history-title').textContent='历史对话 · '+(showCurrent ? turns.length-1 : turns.length)+' 轮（可展开）';
    pending=(state.reviews || []).find(function(r){return !(r.attempts || []).length;}) || null;
    var task=document.getElementById('tutor-pending'); task.replaceChildren(); task.hidden=!pending;
    if(pending){
      section.value=pending.section;
      if(pending.first_answer && !box.value)box.value=pending.first_answer;
      var heading=document.createElement('strong'); heading.textContent='复习一题 · '+pending.target; task.appendChild(heading);
      paragraphs(task,pending.question);
    }
    document.getElementById('tutor-send').textContent=pending ? '提交本题回答' : '发送问题';
    document.getElementById('tutor-ask').hidden=!pending;
    document.getElementById('tutor-review').hidden=!!pending;
    document.getElementById('tutor-input-label').textContent=pending ? '你的回答（也可以说“不会”，获得补讲）' : '想问什么？';
    box.placeholder=pending ? '先独立想一遍，再写下回答…' : '例如：图里的箭头为什么这样画？';
    var clues=document.getElementById('tutor-clues'); clues.replaceChildren();
    var labels={needs_work:'待补讲',partial:'需补充',uncertain:'待核实',correct:'本次答对 · 可复测'};
    (state.reviews || []).slice().reverse().forEach(function(r){
      var li=document.createElement('li'), a=(r.attempts || [])[0];
      li.textContent=r.target+'：'+(a ? labels[a.verdict] : '待作答');
      if(a) paragraphs(li,'首次回答：'+a.answer+'\n\nAI依据：'+a.reason);
      var button=document.createElement('button');button.type='button';button.className='tutor-clue';button.textContent='针对这一点再练';
      button.addEventListener('click',function(){if(busy)return;selection=a ? a.next_focus : r.target;section.value=r.section;showSelection();request('review');});
      li.appendChild(button);clues.appendChild(li);
    });
    var reviewed=new Set((state.reviews || []).map(function(r){return r.target;}));
    turns.filter(function(t){return t.kind==='ask';}).slice(-5).reverse().forEach(function(t){
      if(reviewed.has(t.target))return;reviewed.add(t.target);
      var li=document.createElement('li');li.textContent=t.target+'：待检验（来自提问）';clues.appendChild(li);
    });
    if(!clues.children.length){var li=document.createElement('li');li.textContent='还没有作答记录。可以从当前小节复习一题。';clues.appendChild(li);}
  }
  function showSelection(){
    document.getElementById('tutor-selection').textContent=selection ? '聚焦：'+selection : '可以先在左侧选中文字，再引用到问题里。';
    document.getElementById('tutor-clear').hidden=!selection;
  }
  document.addEventListener('selectionchange',function(){
    var sel=window.getSelection(), node=sel && sel.anchorNode;
    var parent=node && (node.nodeType===1 ? node : node.parentElement);
    if(parent && parent.closest('.topic-layout>.wrap'))cachedSelection=(window.MathText ? window.MathText.selectionSource(sel) : sel.toString()).trim().slice(0,1600);
  });
  document.getElementById('tutor-capture').addEventListener('click',function(){
    if(!cachedSelection){status.textContent='先在课程正文中选中一段文字。';return;}
    selection=cachedSelection;showSelection();
  });
  document.getElementById('tutor-clear').addEventListener('click',function(){selection='';cachedSelection='';showSelection();});
  section.addEventListener('change',function(){selection='';showSelection();});
  function id(){return window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : 'r'+Date.now()+'_'+Math.random().toString(36).slice(2);}
  async function request(action){
    if(busy)return;
    var value=box.value.trim();
    if(action!=='review' && !value){status.textContent='先写下问题或回答。';return;}
    if(action==='review' && value){status.textContent='输入框还有未发送的内容，请先发送或清空，再开始复习。';return;}
    var payload={course:D.course,unit:D.unit,section:section.value,action:action,text:action==='review' ? '' : value,selection:selection,
      review_id:action==='attempt' && pending ? pending.id : ''};
    var signature=JSON.stringify(payload);
    payload.request_id=retry && retry.signature===signature ? retry.id : id();
    retry={signature:signature,id:payload.request_id};
    busy=true;status.textContent=action==='review' ? '正在针对问题准备一题…' : '导师正在思考…';
    var buttons=Array.from(document.querySelectorAll('.topic-tutor button'));
    buttons.forEach(function(b){b.disabled=true;});box.disabled=true;section.disabled=true;
    try{
      var response=await fetch('/api/topic-tutor',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      var result=await response.json();
      if(window.BudgetUI&&result.billing)window.BudgetUI.showBudget(result.billing.budget);
      if(!result.ok)throw Error(result.msg || '本次未完成');
      box.value='';retry=null;render(result.state,true);
      if(window.BudgetUI)window.BudgetUI.append(document.getElementById('tutor-current'),result.billing);
      status.textContent=result.resumed ? '已恢复未完成的题目。' : '已保存；历史对话可展开。';
      box.focus();
    }catch(error){status.textContent='未完成：'+error.message+'；输入已保留。';}
    finally{busy=false;buttons.forEach(function(b){b.disabled=false;});box.disabled=false;section.disabled=false;}
  }
  document.getElementById('tutor-form').addEventListener('submit',function(e){e.preventDefault();request(pending ? 'attempt' : 'ask');});
  document.getElementById('tutor-ask').addEventListener('click',function(){request('ask');});
  document.getElementById('tutor-review').addEventListener('click',function(){request('review');});
  render(state,false);
  var linked=new URLSearchParams(window.location.search).get('thread');
  if(linked){
    var found=D.sections.find(function(s){return linked==='tutor-'+D.unit+'-'+s.id;});
    if(found){section.value=found.id;panel.open=true;document.getElementById('tutor-history').open=true;}
  }
})();
"""
