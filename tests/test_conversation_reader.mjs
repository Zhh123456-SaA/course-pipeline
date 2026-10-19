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
  'selectMark', 'sendQ', 'rectOfTid', 'delThread', 'loadLadder'].map(grab).join('\n');
const threads = [
  {tid:'old',page:1,title:'旧标题',turns:[{q:'原问题',a:'答案中有 KDEL 位置',sel:''}]},
  {tid:'new',page:2,title:'新标题',turns:[{q:'新问题',a:'独立回答',sel:''}]}
];
function context(view={}, requested='', explicit=null) {
  const box={value:''};
  const ctx = vm.createContext({
    st:{__reader:structuredClone(view)}, initialView:structuredClone(view),
    readerRestored:false, requestedThread:requested, explicitPage:explicit, curPage:explicit?Number(explicit[1]):1,
    document:{getElementById:id=>id==='ladderflow'?flow:box,
      body:{dataset:{lesson:'bio:membrane:membrane:survey'}}},
    saved:[], resumed:[], tabs:[], messages:[], box, activeMark:-1, SRV:{on:true},
    URL, location:{href:'http://127.0.0.1/_study/bio/membrane?lesson=original&thread=old#p1',protocol:'http:'},
    history:{replaceState:(_state,_title,url)=>ctx.address=url},
    PAGES:[{n:1,t:'page one'},{n:2,t:'page two'}], requests:[], confirm:()=>true
  });
  const flow={innerHTML:'old conversation',dataset:{tid:'old'}};
  ctx.window=ctx;
  ctx.__threads=structuredClone(threads);
  ctx.save=()=>ctx.saved.push(JSON.stringify(ctx.st));
  ctx.showTab=name=>ctx.tabs.push(name);
  ctx.toast=text=>ctx.messages.push(text);
  ctx.marks=()=>ctx.testMarks || [];
  ctx.updateCtx=()=>{};
  ctx.jumpTo=page=>{ctx.curPage=page;ctx.rememberReader({page});};
  ctx.ladderAsk=(request,_panel,q)=>ctx.requests.push({request,q});
  vm.runInContext(functions,ctx);
  ctx.resumeThread=(tid)=>{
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
console.log('conversation state, search, restore, drafts and stale links: OK');
