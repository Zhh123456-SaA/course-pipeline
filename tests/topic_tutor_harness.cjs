// Run the shipped sidebar script: input retention, retry IDs, pending-question mode.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const pack = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));

function element(tag='div') {
  return {tag, textContent:'', children:[], value:'', hidden:false, disabled:false, open:false,
    events:{}, attrs:{}, appendChild(x){this.children.push(x);return x;},
    replaceChildren(...xs){this.children=xs;this.textContent='';},
    setAttribute(k,v){this.attrs[k]=v;}, addEventListener(k,fn){this.events[k]=fn;},
    focus(){}, click(){if(!this.disabled)this.events.click?.();},
  };
}
const ids = {};
for(const m of pack.html.matchAll(/<([a-z]+)[^>]*id="([^"]+)"[^>]*>/g)) {
  ids[m[2]]=element(m[1]);ids[m[2]].hidden=m[0].includes(' hidden');
}
ids['tutor-data']=element('script');
ids['tutor-data'].textContent=JSON.stringify(pack.data);
const events={};
const document={getElementById:id=>ids[id],createElement:element,
  addEventListener(k,fn){events[k]=fn;},
  querySelectorAll(){return Object.values(ids).filter(e=>e.tag==='button');}};
let selectionText='';
const window={location:{search:''},matchMedia:()=>({matches:false}),getSelection:()=>({toString:()=>selectionText,
  anchorNode:{nodeType:1,closest:()=>true}}),crypto:{randomUUID:()=>`id${++serial}`}};
let serial=0;
const calls=[],waiting=[];
vm.runInNewContext(pack.js,{window,document,Set,Date,Math,JSON,Array,String,Error,URLSearchParams,
  fetch(url,options){calls.push({url,payload:JSON.parse(options.body)});return new Promise(resolve=>waiting.push(resolve));}});
const flush=()=>new Promise(resolve=>setImmediate(resolve));
async function finish(result){waiting.shift()({json:async()=>result});await flush();}
const submit=()=>ids['tutor-form'].events.submit({preventDefault(){}});

(async()=>{
  assert.equal(ids['tutor-history'].open,false);
  assert.match(ids['tutor-send'].textContent,/发送问题/);
  section=ids['tutor-section'];section.value='s1';
  selectionText='原图说明';events.selectionchange();ids['tutor-capture'].click();
  assert.match(ids['tutor-selection'].textContent,/原图说明/);
  ids['tutor-input'].value='我不懂箭头';submit();
  assert.equal(calls.length,1);assert.equal(calls[0].payload.section,'s1');
  assert.equal(calls[0].payload.selection,'原图说明');
  assert.equal(ids['tutor-input'].disabled,true);
  submit();assert.equal(calls.length,1,'ignore concurrent clicks');
  await finish({ok:false,msg:'fake failure'});
  assert.equal(ids['tutor-input'].value,'我不懂箭头');
  assert.equal(ids['tutor-input'].disabled,false);
  assert.match(ids['tutor-status'].textContent,/输入已保留/);
  submit();assert.equal(calls[1].payload.request_id,calls[0].payload.request_id,'retry uses same ID');
  const state={turns:[{id:'a1',kind:'ask',section:'s1',q:'我不懂箭头',a:'第一段。\n\n第二段。',target:'概念'}],reviews:[]};
  await finish({ok:true,state});
  assert.equal(ids['tutor-input'].value,'');
  assert.ok(ids['tutor-current'].children.length>1);
  section.events.change();assert.match(ids['tutor-selection'].textContent,/可以先/);
  ids['tutor-review'].click();assert.equal(calls[2].payload.action,'review');
  const question={id:'quiz1',section:'s1',target:'概念',question:'一道独立题？',attempts:[]};
  await finish({ok:true,state:{...state,reviews:[question]}});
  assert.equal(ids['tutor-pending'].hidden,false);
  assert.match(ids['tutor-send'].textContent,/提交本题回答/);
  ids['tutor-input'].value='不会';submit();
  assert.equal(calls[3].payload.action,'attempt');
  assert.equal(calls[3].payload.review_id,'quiz1');
  assert.equal(calls[3].payload.text,'不会');
  await finish({ok:true,state:{...state,reviews:[{...question,attempts:[{answer:'不会',verdict:'needs_work',reason:'未给依据',next_focus:'变式'}]}]}});
  assert.equal(ids['tutor-pending'].hidden,true);
  assert.equal(ids['tutor-review'].hidden,false);
  assert.equal(ids['tutor-input'].disabled,false);
  console.log('PASS actual tutor JS: context, busy guard, input retention, retry ID, quiz/answer mode');
})().catch(error=>{console.error(error);process.exitCode=1;});
