"""费用展示：公开单价估算、分项费用和月度上限。"""

CSS='''
.budget-box{font-size:12px;line-height:1.6;margin:6px 0 8px;color:inherit}
.budget-box summary{cursor:pointer;color:#82b99d}.budget-box p{font-size:12px;margin:6px 0}
.turn.cost,.question-cost{font-size:12px;line-height:1.7;color:#9db9aa;white-space:normal;overflow-wrap:anywhere}
.image-actions{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}.image-actions small{width:100%;color:#aeb8b3;font-size:12px}
.image-actions>div{flex-basis:100%;min-width:0}
.subscription-handoff{font-size:13px;overflow-wrap:anywhere}
.subscription-handoff textarea{display:block;width:100%;min-height:170px;resize:vertical;padding:10px;border:1px solid #526476;border-radius:7px;background:transparent;color:inherit;font:inherit;line-height:1.6}
.subscription-handoff a{margin-left:12px;color:#9bdbba}.subscription-handoff label{display:block}
.subscription-handoff input{display:block;max-width:100%;margin-top:8px}
.budget-box input{max-width:95px;padding:4px;border:1px solid #526476;border-radius:5px;background:transparent;color:inherit}
'''
HTML='''<details id="budget-meter" class="budget-box"><summary id="budget-summary">每月预算 ￥20 · 正在读取费用</summary><p id="budget-details"></p><label>本月此前已花（元） <input id="budget-opening" type="number" min="0" max="20" step="0.01" placeholder="尚未核对"></label> <button id="budget-confirm-opening">保存已核对金额</button><p id="budget-opening-status" role="status"></p></details>'''
JS=r'''
(() => {
  const money=n=>Number(n)>0&&Number(n)<.0001?'＜￥0.0001':'￥'+Number(n||0).toFixed(4);
  function showBudget(b){
    if(!b)return;
    const summary=document.getElementById('budget-summary'),detail=document.getElementById('budget-details');
    if(summary)summary.textContent=b.month+' API估算 '+money(b.used_yuan)+' / ￥20 · 预算余量 '+money(b.remaining_yuan)+(b.opening_confirmed?'':' · 此前待核对');
    if(detail)detail.textContent=(b.notice||'从启用起记录，按公开单价估算。')
      +(b.opening_confirmed?' 已计入此前费用 '+money(b.opening_yuan)+'。':' 启用前金额尚未核对，可在下方补录。')
      +(b.uncertain_calls?' 有 '+b.uncertain_calls+' 次用量未核实，已保守预留。':'')+(b.blocked?' '+b.blocked:'');
  }
  function label(r){
    if(!r)return '旧记录 · 当时费用未记录';
    const names={text:'文字',vision:'读图',image:'辅助图'};
    return '本题API累计估算 '+money(r.amount_yuan)+(r.calls?' · '+(r.components||[]).map(c=>(names[c.kind]||c.kind)+' '+money(c.amount_yuan)).join(' / '):' · 本次没有新增收费调用')
      +(r.new_amount_yuan!==undefined?' · 此次新增 '+money(r.new_amount_yuan):'')
      +(r.uncertain_calls?' · 含未核实用量的保守预留':'');
  }
  function append(parent,r){
    if(!parent)return;
    if(r&&r.id){
      const existing=Array.from(document.querySelectorAll('[data-billing-id]')).filter(n=>n.dataset.billingId===r.id);
      existing.forEach(n=>n.textContent=label(r));
      const own=existing.find(n=>n.parentNode===parent);
      if(own){showBudget(r.budget);return own;}
    }
    const p=document.createElement('p');p.className='question-cost';p.textContent=label(r);
    if(r&&r.id)p.dataset.billingId=r.id;
    parent.appendChild(p);if(r)showBudget(r.budget);return p;
  }
  function update(r){
    if(!r)return false;
    const rows=Array.from(document.querySelectorAll('[data-billing-id]')).filter(n=>n.dataset.billingId===r.id);
    rows.forEach(n=>n.textContent=label(r));showBudget(r.budget);return !!rows.length;
  }
  async function refresh(){
    try{const r=await fetch('/api/budget',{cache:'no-store'});const j=await r.json();if(j.ok)showBudget(j.budget);else throw Error(j.msg||'读取失败');}
    catch(e){const s=document.getElementById('budget-summary');if(s)s.textContent='费用暂未读取 · 预算上限 ￥20';}
  }
  window.BudgetUI={append,update,label,refresh,showBudget};refresh();
  const opening=document.getElementById('budget-confirm-opening');
  if(opening)opening.addEventListener('click',async()=>{
    const status=document.getElementById('budget-opening-status');opening.disabled=true;
    try{
      const response=await fetch('/api/budget-opening',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({amount:document.getElementById('budget-opening').value,confirmed:true})});
      const result=await response.json();if(!result.ok)throw Error(result.msg||'本次未保存');
      showBudget(result.budget);status.textContent='已计入本月预算，已记录的调用费用继续保留。';
    }catch(e){status.textContent=e.message;}finally{opening.disabled=false;}
  });
})();
'''
