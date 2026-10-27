import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(process.argv[2], 'utf8');
function grab(name) {
  const start = source.indexOf('function ' + name + '(');
  assert.ok(start >= 0, 'missing ' + name);
  const open = source.indexOf('{', start);
  let depth = 0;
  for (let i = open; i < source.length; i++) {
    if (source[i] === '{') depth++;
    if (source[i] === '}' && --depth === 0) return source.slice(start, i + 1);
  }
  throw Error('unclosed ' + name);
}
const functions = ['rememberReader', 'filterThreads', 'draftKey', 'rememberDraft',
  'restoreDraft', 'restoreReader', 'conversationResult', 'clearReaderTarget',
  'selectMark', 'sendQ', 'rectOfTid', 'delThread', 'loadLadder', 'resumeThread',
  'toggleThread', 'threadOfMark', 'openMark', 'selectPage']
  .map(grab).join('\n');
const openState = source.match(/window\.__openTids = [^;]+;/)[0];
const clickHandler = source.match(/document\.addEventListener\("click", (function\(e\)\{[\s\S]*?)\n  \}\);/)[1]+'\n  }';
const threads = [
  {tid:'old',page:1,title:'旧标题',turns:[{q:'原问题',a:'答案中有 KDEL 位置',sel:''}]},
  {tid:'new',page:2,title:'新标题',turns:[{q:'新问题',a:'独立回答',sel:''}]}
];
function context(view={}, requested='', explicit=null, navigation=false) {
  const box={value:'',focus(){}};
  function element() {
    return {children:[],dataset:{},appendChild(child){this.children.push(child);},
      set innerHTML(value){this.html=value;this.children=[];},get innerHTML(){return this.html;}};
  }
  const ctx = vm.createContext({
    st:{__reader:structuredClone(view)}, initialView:structuredClone(view),
    readerRestored:false, requestedThread:requested, explicitPage:explicit, curPage:explicit?Number(explicit[1]):1,
    document:{getElementById:id=>id==='ladderflow'?flow:id==='qbox'?box:{value:'',focus(){}},createElement:element,
      body:{dataset:{lesson:'bio:membrane:membrane:survey'}}},
    saved:[], resumed:[], tabs:[], messages:[], box, activeMark:-1, SRV:{on:true},
    URL, location:{href:'http://127.0.0.1/_study/bio/membrane?lesson=original&thread=old#p1',protocol:'http:'},
    history:{replaceState:(_state,_title,url)=>ctx.address=url},
    PAGES:[{n:1,t:'page one'},{n:2,t:'page two'}], requests:[], confirm:()=>true
  });
  const flow=element();flow.innerHTML='old conversation';flow.dataset.tid='old';
  ctx.window=ctx;
  ctx.__threads=structuredClone(threads);
  ctx.save=()=>ctx.saved.push(JSON.stringify(ctx.st));
  ctx.showTab=name=>ctx.tabs.push(name);
  ctx.toast=text=>ctx.messages.push(text);
  ctx.srvPing=done=>done();
  ctx.marks=()=>ctx.testMarks || [];
  ctx.updateCtx=()=>{};
  ctx.focusRect=()=>{};
  ctx.restoredFigures=[];
  ctx.appendTurnFigures=(parent,images)=>{ctx.restoredFigures.push(images);parent.appendChild({images});};
  ctx.jumpTo=page=>{ctx.curPage=page;ctx.rememberReader({page});};
  ctx.ladderAsk=(request,_panel,q)=>ctx.requests.push({request,q});
  vm.runInContext(functions+'\n'+openState,ctx);
  ctx.click=vm.runInContext('('+clickHandler+')',ctx);
  ctx.flow=flow;
  if (!navigation) ctx.resumeThread=(tid)=>{
    ctx.resumed.push(tid);ctx.__curTid=tid;ctx.curPage=ctx.__threads.find(t=>t.tid===tid).page;
    ctx.restoreDraft();
  };
  return ctx;
}
let c=context();
assert.deepEqual(Array.from(c.filterThreads(threads,'kdel 位置',0),t=>t.tid),['old']);
assert.deepEqual(Array.from(c.filterThreads(threads,'',2),t=>t.tid),['new']);
assert.equal(c.filterThreads(threads,'不存在',0).length,0);
const before=JSON.stringify(threads);
c.filterThreads(threads,'',0);
assert.equal(JSON.stringify(threads),before,'search must not mutate records');

c=context({activeTid:'old',tab:'threads',drafts:{'thread:old':'旧段没发出的字'}});
c.restoreReader();c.restoreReader();
assert.deepEqual(c.resumed,['old'],'restore only after first history load');
assert.equal(c.box.value,'旧段没发出的字');
assert.equal(c.tabs.at(-1),'threads');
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
assert.equal(c.tabs.at(-1),'notes','refresh preserves the selected notes tab');
assert.equal(c.curPage,2,'refresh preserves the reading page independently of the active conversation');

c=context({activeTid:'old',drafts:{'thread:old':'属于旧段','thread:new':'属于新段'}},'new');
c.restoreReader();
assert.deepEqual(c.resumed,['new'],'explicit result link overrides saved conversation');
assert.equal(c.box.value,'属于新段','drafts must not leak across conversations');

c=context({activeTid:'deleted',tab:'ai'});
c.restoreReader();
assert.equal(c.resumed.length,0);
assert.equal(c.st.__reader.activeTid,'');
assert.equal(c.tabs.at(-1),'threads');

c=context({activeTid:'old'},'', ['#p2','2']);
c.restoreReader();
assert.equal(c.resumed.length,0,'explicit page navigation must not jump to the saved old conversation');
assert.equal(c.st.__reader.activeTid,'','explicit page must remain authoritative on the next refresh too');

c=context();c.__curTid='pending';c.curPage=2;c.box.value='';
c.conversationResult('pending',2,{ok:false},'失败的问题');
assert.equal(c.box.value,'失败的问题');
assert.equal(c.st.__reader.drafts['page:2'],'失败的问题','failed new request keeps draft under its page');
c.box.value='正在写的新问题';c.__curTid='other';
c.conversationResult('pending',1,{ok:true},'旧问题');
assert.equal(c.box.value,'正在写的新问题','late reply cannot overwrite a different conversation');

c=context();c.__curTid='old';c.__resumeTid='old';c.curPage=2;c.box.value='继续原对话';
c.sendQ();
assert.equal(c.requests[0].request.page,1,'reading another page must not change resumed conversation context');
assert.equal(c.requests[0].request.tid,'old');
c.__threads[0].tid='m1-1_2_3_4';c.__curTid='m1-1_2_3_4';c.box.value='框选追问';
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
c.curPage=2;c.box.value='仍问第一页的框';c.rememberDraft();
assert.equal(c.st.__reader.drafts['frame:1:10_20_30_40'],'仍问第一页的框','scrolling must not move selected-frame drafts into another page');
c.selectPage();c.box.value='第二页整页';c.sendQ();
assert.equal(c.requests.at(-1).request.page,2);
assert.deepEqual(Array.from(c.requests.at(-1).request.rect),[0,0,100,100]);
c.__pendingTids={'page:p2':true};c.box.value='正在等待时的新输入';const count=c.requests.length;c.sendQ();
assert.equal(c.requests.length,count,'repeated send during pending response must not call the model again');
assert.equal(c.box.value,'正在等待时的新输入');

c=context({},'',null,true);c.__threads.push({tid:'guide:p1',page:1,turns:[{q:'旧导读提问',a:'旧回答'}]});
c.selectPage();assert.equal(c.__curTid,'guide:p1','legacy page conversations reopen in the shared composer');
assert.match(c.flow.children[1].textContent,/旧导读提问/);

c=context();const legacy='page-guide:bio:membrane:membrane:survey#1:question';
c.localStorage={getItem:k=>k===legacy?'旧界面未发送的问题':null};c.restoreDraft();
assert.equal(c.box.value,'旧界面未发送的问题');
c.box.value='';c.rememberDraft();c.restoreDraft();
assert.equal(c.box.value,'','a consumed legacy draft must not reappear after sending');

c=context({activeTid:'old',drafts:{'thread:old':'old draft','page:1':'new page draft'}});
c.__curTid='old';c.__resumeTid='old';c.__openTids={old:true};
c.srvPost=(_url,_payload,done)=>done({ok:true,removed:2});
c.delThread('old',1);
assert.equal(c.__curTid,'');assert.equal(c.__resumeTid,'');
assert.equal(c.st.__reader.activeTid,'');
assert.equal(c.st.__reader.drafts['thread:old'],undefined);
assert.equal(c.box.value,'new page draft','deleted conversation does not keep its input or resume state');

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
assert.equal(Object.keys(c.__openTids).length,0,'reopening defaults to collapsed cards even with old saved expansion');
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
assert.equal(c.tabs.at(-1),'ai');
assert.equal(c.st.__reader.activeTid,c.__curTid);
assert.equal(Object.keys(c.__openTids).length,0,'resuming does not expand the history cards');
c.box.value='框一的未发草稿';clickMark(c,1);
assert.equal(c.__curTid,'m1-50_20_30_40','different frame on the same page selects its own conversation');
assert.equal(c.flow.children.at(-1).textContent,'第二答');
assert.equal(c.box.value,'','draft from frame one must not leak into frame two');
clickMark(c,0);
assert.equal(c.box.value,'框一的未发草稿');
clickMark(c,2);
assert.equal(c.__curTid,'m2-10_20_30_40','identical coordinates on another page must not select page one');
c.curPage=1;c.box.value='继续框三';c.sendQ();
assert.equal(c.requests.at(-1).request.tid,'m2-10_20_30_40');
assert.equal(c.requests.at(-1).request.page,2,'follow-up retains the original page after scrolling');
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
c.toggleThread('m1-10_20_30_40');
assert.equal(c.__openTids['m1-10_20_30_40'],true,'manual expansion still works');
c.toggleThread('m1-10_20_30_40');
assert.equal(c.__openTids['m1-10_20_30_40'],false,'manual collapse still works');
c.__curTid='m1-10_20_30_40';
c.conversationResult(c.__curTid,1,{ok:true},'后续问题');
assert.equal(c.__openTids[c.__curTid],false,'successful replies do not reopen collapsed history cards');
const refreshed=context(c.st.__reader,'',null,true);
assert.equal(Object.keys(refreshed.__openTids).length,0,'refresh defaults to collapsed cards');

const delayedThreads=structuredClone(c.__threads), delayedMarks=structuredClone(c.testMarks);
c=context({activeTid:'old'},'',null,true);
c.__threads=undefined;c.testMarks=delayedMarks;
clickMark(c,0);
c.fetch=url=>Promise.resolve({json:()=>Promise.resolve(url.includes('/api/threads')
  ? {ok:true,threads:delayedThreads} : {ok:true,ladder:[]})});
c.loadLadder();await new Promise(setImmediate);
assert.equal(c.__curTid,'m1-10_20_30_40','frame click made before history loads is fulfilled when it arrives');
assert.equal(c.flow.children.at(-1).textContent,'第一答');

c=context({activeTid:'old'},'',null,true);
c.__threads=undefined;c.testMarks=delayedMarks;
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
console.log('conversation state, search, restore, drafts, frame clicks, illustrations and default collapse: OK');
