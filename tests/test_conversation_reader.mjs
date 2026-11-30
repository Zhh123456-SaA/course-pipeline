import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(process.argv[2], 'utf8');
const network = fs.readFileSync(process.argv[3], 'utf8');
const tree = fs.readFileSync(process.argv[4], 'utf8');
function grab(name, script=source) {
  const start = script.indexOf('function ' + name + '(');
  assert.ok(start >= 0, 'missing ' + name);
  const open = script.indexOf('{', start);
  let depth = 0;
  for (let i = open; i < script.length; i++) {
    if (script[i] === '{') depth++;
    if (script[i] === '}' && --depth === 0) return script.slice(start, i + 1);
  }
  throw Error('unclosed ' + name);
}
const functions = ['rememberReader', 'draftKey', 'rememberDraft',
  'restoreDraft', 'restoreReader', 'conversationResult', 'clearReaderTarget',
  'selectMark', 'sendQ', 'rectOfTid', 'loadLadder', 'resumeThread',
  'threadOfMark', 'openMark', 'selectPage', 'markKey', 'markTid', 'savePageScope',
  'clearFlow', 'pageThread', 'showPending', 'enterPageScope', 'changePage', 'showPageHistory', 'askId',
  'publishPage', 'pendingTurn', 'fillMarkAnswers', 'threadOnPage', 'branchDrafts', 'openTreeThread']
  .map(name=>grab(name)).join('\n');
const clickHandler = source.match(/document\.addEventListener\("click", (function\(e\)\{[\s\S]*?)\n  \}\);/)[1]+'\n  }';
const threads = [
  {tid:'old',page:1,title:'旧标题',turns:[{q:'原问题',a:'答案中有 KDEL 位置',sel:''}]},
  {tid:'new',page:2,title:'新标题',turns:[{q:'新问题',a:'独立回答',sel:''}]}
];
function context(view={}, requested='', explicit=null, navigation=false) {
  const box={value:'',focus(){}};
  function element(tag, text) {
  return {tag,textContent:text||'',children:[],dataset:{},attributes:{},handlers:{},
      appendChild(child){this.children.push(child);child.parentNode=this;},
      append(...children){children.forEach(child=>this.appendChild(child));},
      replaceChildren(...children){this.children=[];this.append(...children);},
      setAttribute(key,value){this.attributes[key]=value;},
      addEventListener(type,handler){this.handlers[type]=handler;},
      remove(){if(this.parentNode)this.parentNode.children=this.parentNode.children.filter(n=>n!==this);},
      set innerHTML(value){this.html=value;this.children=[];},get innerHTML(){return this.html;}};
  }
  const ctx = vm.createContext({
    st:{__reader:structuredClone(view)}, initialView:structuredClone(view),
    readerRestored:false, requestedThread:requested, explicitPage:explicit,
    curPage:explicit?Number(explicit[1]):(view.page || 1), threadsPage:1, historyRequest:0,
    document:{dispatchEvent(){},getElementById:id=>id==='ladderflow'?flow:id==='qbox'?box:{value:'',focus(){}},createElement:element,
      body:{dataset:{lesson:'bio:membrane:membrane:survey'}}},
    saved:[], resumed:[], tabs:[], messages:[], box, activeMark:-1, SRV:{on:true},
    URL, Event, location:{href:'http://127.0.0.1/_study/bio/membrane?lesson=original&thread=old#p1',protocol:'http:'},
    history:{replaceState:(_state,_title,url)=>ctx.address=url},
    PAGES:[{n:1,t:'page one'},{n:2,t:'page two'}], requests:[], confirm:()=>true
  });
  const flow=element();flow.innerHTML='';flow.dataset.tid='';
  ctx.window=ctx;
  ctx.__threads=structuredClone(threads);
  ctx.save=()=>ctx.saved.push(JSON.stringify(ctx.st));
  ctx.toast=text=>ctx.messages.push(text);
  ctx.srvPing=done=>done();
  ctx.marks=()=>ctx.testMarks || [];
  ctx.updateCtx=()=>{};
  ctx.updateTree=()=>{};
  ctx.render=()=>{};
  ctx.renderReaderAnswer=(answer,text)=>{answer.textContent=text;};
  ctx.fetch=()=>Promise.resolve({json:()=>Promise.resolve({ok:true,threads:ctx.__threads || []})});
  ctx.focusRect=()=>{};
  ctx.restoredFigures=[];
  ctx.appendTurnFigures=(parent,images)=>{ctx.restoredFigures.push(images);parent.appendChild({images});};
  ctx.jumpTo=page=>{ctx.curPage=page;ctx.rememberReader({page});};
  ctx.ladderAsk=(request,_panel,q)=>ctx.requests.push({request,q});
  vm.runInContext(functions,ctx);
  ctx.click=vm.runInContext('('+clickHandler+')',ctx);
  ctx.flow=flow;
  if (!navigation) ctx.resumeThread=(tid)=>{
    ctx.resumed.push(tid);ctx.__curTid=tid;ctx.curPage=ctx.__threads.find(t=>t.tid===tid).page;
    ctx.restoreDraft();
  };
  return ctx;
}
let c=context({activeTid:'old',tab:'threads',drafts:{'thread:old':'旧段没发出的字'}});
c.restoreReader();c.restoreReader();
assert.deepEqual(c.resumed,['old'],'restore only after first history load');
assert.equal(c.box.value,'旧段没发出的字');
assert.equal(c.address,'/_study/bio/membrane?lesson=original','consume old jump target so refresh follows the current state');
c.box.value='继续打的草稿';c.rememberDraft();
const late=context({activeTid:'old'});
late.box.value='typed before history arrived';late.restoreReader();
assert.equal(late.box.value,'typed before history arrived');
assert.equal(late.resumed.length,0,'late history must not switch away from a new draft');
const reopened=context(c.st.__reader);
reopened.restoreReader();
assert.equal(reopened.box.value,'继续打的草稿','draft survives a fresh reader context');
c=context({activeTid:'old',tab:'notes',page:2});
c.restoreReader();
assert.equal(c.curPage,2,'refresh preserves the reading page independently of the active conversation');

c=context({activeTid:'old',drafts:{'thread:old':'属于旧段','thread:new':'属于新段'}},'new');
c.restoreReader();
assert.deepEqual(c.resumed,['new'],'explicit result link overrides saved conversation');
assert.equal(c.box.value,'属于新段','drafts must not leak across conversations');

c=context({activeTid:'deleted',tab:'ai'});
c.restoreReader();
assert.equal(c.resumed.length,0);
assert.equal(c.__curTid,undefined);

c=context({activeTid:'old'},'', ['#p2','2']);
c.restoreReader();
assert.equal(c.resumed.length,0,'explicit page navigation must not jump to the saved old conversation');
assert.equal(c.curPage,2,'explicit page must remain authoritative');

c=context();c.__curTid='pending';c.curPage=2;c.box.value='';
c.conversationResult('pending',2,{ok:false},'失败的问题','page:2','fixture-ask');
assert.equal(c.box.value,'失败的问题');
assert.equal(c.st.__reader.drafts['page:2'],'失败的问题','failed new request keeps draft under its page');
c.box.value='正在写的新问题';c.__curTid='other';
c.conversationResult('pending',1,{ok:true},'旧问题');
assert.equal(c.box.value,'正在写的新问题','late reply cannot overwrite a different conversation');

c=context();c.__curTid='old';c.__resumeTid='old';c.box.value='第 1 页草稿';
c.changePage(2);c.box.value='第 2 页问题';c.sendQ();
assert.equal(c.requests[0].request.page,2,'new page immediately owns the composer');
assert.equal(c.requests[0].request.tid,'page:p2');
c.changePage(1);
assert.equal(c.box.value,'第 1 页草稿');
c.__threads=[{page:1,tid:'m1-1_2_3_4'}];c.__curTid='m1-1_2_3_4';c.box.value='框选追问';
c.sendQ();
assert.deepEqual(Array.from(c.requests[1].request.rect),[1,2,3,4],'restored frame comes from the original conversation');
c.__curTid='old';
c.box.value='离线保留';c.SRV.on=false;c.sendQ();
assert.equal(c.box.value,'离线保留');
assert.equal(c.requests.length,2);
c.testMarks=[{p:2,r:[1,2,3,4]}];c.SRV.on=true;c.box.value='旧段草稿';
c.selectMark(0);
assert.equal(c.st.__reader.drafts['thread:old'],'旧段草稿');
assert.equal(c.__resumeTid,'','selecting a new frame must not send into the resumed old thread');
assert.equal(c.__curTid,'');
assert.equal(c.curPage,2);

c=context({},'',null,true);c.testMarks=[{p:1,r:[10,20,30,40],q:'old frame'}];
c.box.value='问整页';c.sendQ();
assert.deepEqual(Array.from(c.requests[0].request.rect),[0,0,100,100],'no selected frame means full page even with old marks');
assert.equal(c.requests[0].request.tid,'page:p1');
c.activeMark=0;c.box.value='选区草稿';c.rememberDraft();
c.selectPage();
assert.equal(c.box.value,'','frame draft cannot leak into page questions');
assert.equal(c.st.__reader.drafts['frame:1:10_20_30_40'],'选区草稿');
c.box.value='整页草稿';c.selectMark(0);
assert.equal(c.box.value,'选区草稿');
assert.equal(c.st.__reader.drafts['page:1'],'整页草稿');
c.box.value='第一页的框草稿';c.changePage(2);
assert.equal(c.box.value,'','scrolling starts the new page without moving the previous frame draft');
assert.equal(c.st.__reader.drafts['frame:1:10_20_30_40'],'第一页的框草稿');
c.box.value='第二页整页';c.sendQ();
assert.equal(c.requests.at(-1).request.page,2);
assert.deepEqual(Array.from(c.requests.at(-1).request.rect),[0,0,100,100]);
c.__pendingTids={'2:page:p2':true};c.box.value='正在等待时的新输入';const count=c.requests.length;c.sendQ();
assert.equal(c.requests.length,count,'repeated send during pending response must not call the model again');
assert.equal(c.box.value,'正在等待时的新输入');

c=context({},'',null,true);c.__threads.push({tid:'guide:p1',page:1,turns:[{q:'旧导读提问',a:'旧回答'}]});
c.selectPage();assert.equal(c.__curTid,'guide:p1','legacy page conversations reopen in the shared composer');
assert.match(c.flow.children[1].textContent,/旧导读提问/);

// Click the real tree node in a compact reader with a saved whole-page conversation.
const nav=c.document.createElement('nav'), disclosure={open:true};
const getElement=c.document.getElementById;
c.document.getElementById=id=>id==='reader-tree-nodes'?nav:id==='reader-tree'?disclosure:getElement(id);
c.element=c.document.createElement;
c.matchMedia=()=>({matches:false});
vm.runInContext(grab('draw',tree),c);
c.testMarks=[{p:1,r:[10,20,30,40]}];
c.selectMark(0);c.box.value='未发送的选区问题';
c.draw(c.__threads.filter(row=>row.page===1),'m1-10_20_30_40',1,true,c.openTreeThread);
const wholePage=nav.children[0].children.map(item=>item.children[0])
  .find(button=>button.children[0].textContent==='整页对话');
assert.equal(wholePage.dataset.treeTid,'guide:p1');
wholePage.handlers.click();
assert.equal(disclosure.open,false);
assert.equal(c.activeMark,-1);
assert.equal(c.__curTid,'guide:p1');
assert.equal(c.requests.length,0,'tree navigation does not send a request');
assert.equal(c.box.value,'');
c.selectMark(0);
assert.equal(c.box.value,'未发送的选区问题');

c=context();const legacy='page-guide:bio:membrane:membrane:survey#1:question';
c.localStorage={getItem:k=>k===legacy?'旧界面未发送的问题':null};c.restoreDraft();
assert.equal(c.box.value,'旧界面未发送的问题');
c.box.value='';c.rememberDraft();c.restoreDraft();
assert.equal(c.box.value,'','a consumed legacy draft must not reappear after sending');

c=context({activeTid:'old',drafts:{'thread:old':'keep this draft'}});
c.fetch=()=>Promise.resolve({json:()=>Promise.resolve({ok:false,msg:'fixture error'})});
c.loadLadder();
await new Promise(setImmediate);
assert.equal(c.readerRestored,false,'failed history read must not erase saved conversation state');
assert.equal(c.st.__reader.activeTid,'old');
c.fetch=url=>Promise.resolve({json:()=>Promise.resolve(url.includes('/api/threads')
  ? {ok:true,threads:structuredClone(threads)} : {ok:true,ladder:[]})});
c.loadLadder();
await new Promise(setImmediate);
assert.equal(c.readerRestored,true);
assert.equal(c.box.value,'keep this draft','retry restores the saved conversation and input');

// Run the real delegated click handler and resume logic, including decimal frames.
function clickMark(ctx,index,child=false) {
  const mark={dataset:{mkidx:String(index)},closest:selector=>selector==='.mk'?mark:null};
  ctx.click({target:child?{dataset:{},closest:mark.closest}:mark});
}
c=context({open:{old:true}},'',null,true);
c.__threads=[
  {tid:'m1-10_20_30_40',page:1,n:1,title:'框一',turns:[{q:'第一问',a:'第一答'}]},
  {tid:'m1-50_20_30_40',page:1,n:1,title:'框二',turns:[{q:'第二问',a:'第二答'}]},
  {tid:'m2-10_20_30_40',page:2,n:1,title:'另一页',turns:[{q:'跨页问',a:'跨页答'}]},
  {tid:'@p2',page:2,n:1,title:'旧问',turns:[{q:'旧问',a:'旧答'}]}
];
c.testMarks=[
  {p:1,r:[10.2,19.8,30.1,39.8],q:'第一问'},
  {p:1,r:[50,20,30,40],q:'第二问'},
  {p:2,r:[10.2,19.8,30.1,39.8],q:'跨页问'},
  {p:2,r:[70,60,10,10],q:'旧问'},
  {p:2,r:[80,60,10,10],q:'完全没有对应的提问'},
  {p:2,r:[90,60,10,10]}
];
const historyBefore=JSON.stringify(c.__threads);
clickMark(c,0,true);
assert.equal(c.__curTid,'m1-10_20_30_40','clicking a frame number restores its exact conversation');
assert.equal(c.flow.dataset.tid,c.__curTid);
assert.equal(c.flow.children.at(-1).textContent,'第一答','old answer is visible without sending a question');
assert.equal(c.st.__reader.activeTid,c.__curTid);
c.box.value='框一的未发草稿';clickMark(c,1);
assert.equal(c.__curTid,'m1-50_20_30_40','different frame on the same page selects its own conversation');
assert.equal(c.flow.children.at(-1).textContent,'第二答');
assert.equal(c.box.value,'','draft from frame one must not leak into frame two');
clickMark(c,0);
assert.equal(c.box.value,'框一的未发草稿');
clickMark(c,2);
assert.equal(c.__curTid,'m2-10_20_30_40','identical coordinates on another page must not select page one');
c.box.value='继续框三';c.sendQ();
assert.equal(c.requests.at(-1).request.tid,'m2-10_20_30_40');
assert.equal(c.requests.at(-1).request.page,2,'an explicit selection belongs to its own page');
clickMark(c,3);
assert.equal(c.__curTid,'@p2','legacy conversation requires an exact question on the same page');
clickMark(c,4);
assert.equal(c.__curTid,'','same page alone cannot claim an unrelated legacy conversation');
assert.equal(c.activeMark,4);
assert.equal(c.flow.innerHTML,'','unmatched frame clears the previously displayed conversation');
clickMark(c,5);
assert.equal(c.activeMark,5);
assert.equal(c.__resumeTid,'','unasked frame remains an ordinary new question');
assert.equal(c.requests.length,1,'clicking frames never sends a model request');
assert.equal(JSON.stringify(c.__threads),historyBefore,'navigation does not mutate history');
const delayedThreads=structuredClone(c.__threads), delayedMarks=structuredClone(c.testMarks);
c=context({activeTid:'old'},'',null,true);
c.__threads=undefined;c.threadsPage=0;c.testMarks=delayedMarks;
clickMark(c,0);
c.fetch=url=>Promise.resolve({json:()=>Promise.resolve(url.includes('/api/threads')
  ? {ok:true,threads:delayedThreads} : {ok:true,ladder:[]})});
c.loadLadder();await new Promise(setImmediate);
assert.equal(c.__curTid,'m1-10_20_30_40','frame click made before history loads is fulfilled when it arrives');
assert.equal(c.flow.children.at(-1).textContent,'第一答');

c=context({activeTid:'old'},'',null,true);
c.__threads=undefined;c.threadsPage=0;c.testMarks=delayedMarks;
clickMark(c,0);c.selectMark(5);
c.fetch=url=>Promise.resolve({json:()=>Promise.resolve(url.includes('/api/threads')
  ? {ok:true,threads:delayedThreads} : {ok:true,ladder:[]})});
c.loadLadder();await new Promise(setImmediate);
assert.equal(c.activeMark,5,'a later new selection cancels the pending frame navigation');
assert.equal(c.__curTid,'','late history cannot restore the previous saved conversation over a new selection');
c=context({activeTid:'old'},'',null,true);
c.__threads[0].turns[0].images=[{kind:'annotated',src:'/assets/bio/web/example.svg',notes:[{label:'细胞膜'}]}];
c.resumeThread('old');
assert.equal(c.restoredFigures.length,1,'resuming a thread restores its turn-specific illustrations');
assert.equal(c.restoredFigures[0][0].kind,'annotated');
c.resumeThread('new');
assert.equal(c.restoredFigures.length,1,'another thread cannot inherit the previous illustrations');

c=context({},'',null,true);
vm.runInContext('var readerFigureSlots = new Map();\n'+
  ['answerFigureKey','requestAnswerFigure'].map(name=>grab(name,network)).join('\n'),c);
const identity={course:'bio',lesson:'bio:membrane:membrane:survey',page:1,tid:'old',request_id:'question_1'};
const figure={src:'/assets/bio/web/test.png',caption:'讲解参考图',request_id:identity.request_id};
const turn=c.__threads[0].turns[0];
turn.request_id=identity.request_id;
let completeLookup, lookups=0;
c.fetch=(url, options)=>{
  assert.equal(url,'/api/reader-figure');
  assert.deepEqual(JSON.parse(options.body),identity);
  lookups++;
  return new Promise(resolve=>{completeLookup=resolve;});
};
c.resumeThread('old',true,true);
const answer=c.flow.children.at(-1);
answer.after=node=>c.flow.appendChild(node);
c.requestAnswerFigure({...identity,question:'not sent to the lookup'},answer);
c.requestAnswerFigure(identity,answer);
assert.equal(lookups,1);
assert.match(answer.textContent,/答案中有 KDEL/);
assert.equal(c.flow.children.at(-1).children.length,0,'pending reference lookup adds no message');
c.resumeThread('new',true,true);
completeLookup({json:async()=>({ok:true,images:[figure]})});
await new Promise(setImmediate);
assert.equal(c.flow.children.at(-1).textContent,'独立回答');
c.resumeThread('old',true,true);
assert.equal(c.flow.children.at(-1).children[0].images[0],figure);
turn.images=[figure];
c.resumeThread('old',true,true);
assert.equal(c.flow.children.at(-1).images[0],figure);
assert.equal(lookups,1,'restoring a saved image never starts another lookup');

c.resumeThread('new',true,true);
const plainAnswer=c.flow.children.at(-1);
plainAnswer.after=node=>c.flow.appendChild(node);
for (const outcome of [async()=>({ok:false,images:[]}), async()=>{throw Error('fixture network');}]){
  const noMatch={...identity,page:2,tid:'new',request_id:'question_2'};
  c.fetch=(_url, options)=>{
    assert.deepEqual(JSON.parse(options.body),noMatch);
    return Promise.resolve({json:outcome});
  };
  c.requestAnswerFigure(noMatch,plainAnswer);
  await new Promise(setImmediate);
  assert.equal(c.flow.children.at(-1),plainAnswer,'no matching or available image leaves no message');
}
console.log('page isolation, restore, drafts, frame clicks and illustrations: OK');
