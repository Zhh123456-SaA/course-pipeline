import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

class Element {
  constructor(){this.children=[];this.events={};this.value='';this.hidden=false;this.disabled=false;this.textContent='';}
  appendChild(n){this.children.push(n);return n;}
  replaceChildren(...nodes){this.children=nodes;}
  setAttribute(name,value){this[name]=value;}
  addEventListener(name,fn){(this.events[name]??=[]).push(fn);}
  async fire(name){for(const fn of this.events[name]||[])await fn({target:this});}
}
const ids=['p-guide','pinput','guide-page','guide-summary','guide-status','guide-content',
  'guide-clips','guide-generate','guide-load','guide-jobs-load',
  'guide-connect','guide-job','guide-source','guide-start','guide-end','guide-attach','guide-video-config','guide-workbench'];
const elements=Object.fromEntries(ids.map(id=>[id,new Element()]));
elements.pinput.value='1';
const stored=new Map(), requests=[], events={};let delayedGenerate, failGeneration=false;
const guide={goal:'<script>do not execute</script>',prerequisites:[{term:'受体',meaning:'必要前置'}],
  figures:[{anchor:'图A左上角',steps:['先找信号','沿箭头看']}],mechanism:['对应原图的步骤'],
  check_prompt:'独立解释箭头',revision:'r1',uncertainties:['待核实'],visual_status:'已读取原图'};
const state=page=>({ok:true,page,guide:page===1?guide:null,stale:false,clips:[],conversation:[],answer:null,reference:''});
const flatten=n=>[n.textContent,...n.children.map(flatten)].join(' ');
const flush=async()=>{for(let i=0;i<8;i++)await new Promise(setImmediate);};
const context=vm.createContext({
  document:{addEventListener:(name,fn)=>{events[name]=fn;},getElementById:id=>elements[id],createElement:()=>new Element(),body:{dataset:{course:'biology',lesson:'biology:membrane:membrane:survey'}}},
  localStorage:{getItem:k=>stored.get(k),setItem:(k,v)=>stored.set(k,v)},
  console,
  fetch:async(path,req)=>{
    const body=JSON.parse(req.body);requests.push({path,body});
    assert.notEqual(path,'/api/ask','guide must never create a second question channel');
    if(path==='/api/study-guide-generate'&&failGeneration)return {ok:false,json:async()=>({ok:false,msg:'model failed; input preserved'})};
    if(path==='/api/study-guide-generate')return await new Promise(resolve=>{delayedGenerate=()=>resolve({ok:true,json:async()=>state(body.page)});});
    return {ok:true,json:async()=>state(body.page)};
  }
});
context.window=context;
vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),context);
await flush();
assert.equal(requests.length,1,'opening reads cache without generating');
assert.equal(requests[0].path,'/api/study-guide-read');
assert.match(flatten(elements['guide-content']),/do not execute/,'source content uses text nodes');
assert.equal(elements['guide-content'].children.find(n=>n.textContent===guide.goal)?.textContent,guide.goal);

const pending=elements['guide-generate'].fire('click');await flush();
assert.equal(requests.find(r=>r.path==='/api/study-guide-generate').body.page,1);
context.document.body.dataset.readerPage='2';events['reader-page-change']();await flush();
delayedGenerate();await pending;await flush();
assert.doesNotMatch(flatten(elements['guide-content']),/do not execute/,'late guide cannot enter another page');
assert.match(elements['guide-page'].textContent,/第 2 页/);
context.document.body.dataset.readerPage='1';events['reader-page-change']();await flush();
failGeneration=true;await elements['guide-generate'].fire('click');await flush();
assert.match(elements['guide-status'].textContent,/model failed/);
assert.equal(elements['guide-generate'].disabled,false,'failure releases controls');
assert.match(flatten(elements['guide-content']),/do not execute/,'failed generation retains the loaded guide');
console.log('guide UI: cache-only open, shared questions, safe text, late generation and failure recovery passed');
