import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

class Element {
  constructor(){this.children=[];this.events={};this.value='';this.hidden=false;this.disabled=false;this.textContent='';}
  appendChild(n){this.children.push(n);return n;}
  replaceChildren(...nodes){this.children=nodes;}
  addEventListener(name,fn){(this.events[name]??=[]).push(fn);}
  async fire(name){for(const fn of this.events[name]||[])await fn({target:this});}
}
const ids=['p-guide','pinput','guide-page','guide-status','guide-content','guide-question','guide-image-status',
  'guide-dialogue','guide-clips','guide-generate','guide-ask','guide-load','guide-mode','guide-jobs-load',
  'guide-connect','guide-job','guide-source','guide-start','guide-end','guide-attach','guide-video-config','guide-workbench'];
const elements=Object.fromEntries(ids.map(id=>[id,new Element()]));
elements.pinput.value='1';elements['guide-mode'].value='explain';
const stored=new Map(), requests=[];let interval, delayedAsk, failGeneration=false;
const guide={goal:'<script>do not execute</script>',prerequisites:[{term:'受体',meaning:'必要前置'}],
  figures:[{anchor:'图A左上角',steps:['先找信号','沿箭头看']}],mechanism:['对应原图的步骤'],
  check_prompt:'独立解释箭头',revision:'r1',uncertainties:['待核实'],visual_status:'已读取原图'};
const state=page=>({ok:true,page,guide:page===1?guide:null,stale:false,clips:[],conversation:[],answer:null,reference:''});
const flatten=n=>[n.textContent,...n.children.map(flatten)].join(' ');
const flush=async()=>{for(let i=0;i<8;i++)await new Promise(setImmediate);};
const context=vm.createContext({
  document:{getElementById:id=>elements[id],createElement:()=>new Element(),body:{dataset:{course:'biology',lesson:'biology:membrane:membrane:survey'}}},
  localStorage:{getItem:k=>stored.get(k),setItem:(k,v)=>stored.set(k,v)},
  setInterval:fn=>{interval=fn;},console,
  fetch:async(path,req)=>{
    const body=JSON.parse(req.body);requests.push({path,body});
    if(path==='/api/ask')return await new Promise(resolve=>{delayedAsk=()=>resolve({ok:true,json:async()=>({ok:true,text:'old-page answer',visual_context:{ok:true}})});});
    if(path==='/api/study-guide-generate'&&failGeneration)return {ok:false,json:async()=>({ok:false,msg:'model failed; input preserved'})};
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

elements['guide-question'].value='question for page one';await elements['guide-question'].fire('input');
const pending=elements['guide-ask'].fire('click');await flush();
const sent=requests.find(r=>r.path==='/api/ask').body;
assert.equal(sent.page,1);assert.equal(sent.tid,'guide:p1');
assert.deepEqual(sent.rect,[0,0,100,100]);assert.equal(sent.learning_mode,'explain');
elements.pinput.value='2';interval();await flush();
elements['guide-question'].value='page two draft';await elements['guide-question'].fire('input');
delayedAsk();await pending;await flush();
assert.equal(elements['guide-question'].value,'page two draft','late answer cannot erase the newer page draft');
assert.doesNotMatch(flatten(elements['guide-dialogue']),/old-page answer/,'late answer cannot enter another page');
elements.pinput.value='1';interval();await flush();
assert.equal(elements['guide-question'].value,'question for page one','each page keeps its own failed or pending question');
failGeneration=true;await elements['guide-generate'].fire('click');await flush();
assert.match(elements['guide-status'].textContent,/model failed/);
assert.equal(elements['guide-question'].value,'question for page one');
assert.equal(elements['guide-generate'].disabled,false,'failure releases controls');
assert.equal(elements['guide-ask'].disabled,false);
console.log('guide UI: cache-only open, exact page context, safe text, per-page drafts, late replies and failure recovery passed');
