const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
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
const script = ['srvBadge', 'srvPing', 'srvPost', 'sendQ'].map(grab).join('\n');
const flush = async () => { for (let i = 0; i < 15; i++) await Promise.resolve(); };
const response = (json, status = 200) => ({ok:status < 400,status,json:async()=>json});
function setup() {
  const box={value:'question stays here'}, timers=new Map(), requests=[], questions=[], messages=[];
  let serial=0;
  const badge={style:{},textContent:''};
  const c=vm.createContext({SRV:{on:false,note:''},box,AbortController,
    document:{getElementById:id=>id==='qbox'?box:id==='srvbadge'?badge:{value:'explain'},body:{dataset:{lesson:'fixture:slides:slides:survey'}}},
    setTimeout(fn,ms){const id=++serial;timers.set(id,{fn,ms});return id;},
    clearTimeout(id){timers.delete(id);},
    fetch(url,options){return new Promise((resolve,reject)=>requests.push({url,options,resolve,reject}));},
    toast:text=>messages.push(text),marks:()=>[],activeMark:-1,curPage:1,PAGES:[{t:'fixture'}],
    rememberDraft(){},render(){},save(){},
    ladderAsk:(_ctx,_panel,q)=>questions.push(q)
  });
  c.window=c;vm.runInContext(script,c);
  return {c,box,badge,timers,requests,questions,messages};
}
(async()=>{
  let s=setup(),callbacks=0;
  s.c.srvPing(()=>callbacks++);
  s.requests[0].reject(new TypeError('offline'));await flush();
  assert.equal(callbacks,1);assert.equal(s.c.SRV.on,false);
  s.c.sendQ();
  assert.equal(s.requests.length,2,'send after a transient failure must recheck connection');
  assert.equal(s.requests[1].url,'/api/health','local readiness must not depend on AI settings');
  s.requests[1].resolve(response({ok:true,service:'course-pipeline',protocol:1}));await flush();
  assert.equal(s.c.SRV.on,true);assert.equal(s.box.value,'question stays here');
  assert.equal(s.questions.length,0,'reconnect must not silently replay a model request');
  s.c.sendQ();assert.equal(s.questions.length,1,'explicit send makes exactly one question');

  s=setup();callbacks=0;s.c.srvPing(()=>callbacks++);
  const timer=Array.from(s.timers.values())[0];timer.fn();
  assert.equal(callbacks,1);assert.equal(s.c.SRV.on,false);
  s.requests[0].resolve(response({ok:true,service:'course-pipeline'}));await flush();
  assert.equal(callbacks,1,'late response must not callback twice');
  assert.equal(s.c.SRV.on,false,'late response cannot overwrite a timed-out result');
  s.c.srvPing(()=>callbacks++);
  s.requests[1].resolve(response({ok:true,service:'course-pipeline'}));await flush();
  assert.equal(callbacks,2);assert.equal(s.c.SRV.on,true,'same page recovers on next check');

  s=setup();s.c.srvPing();s.c.srvPing();
  s.requests[1].resolve(response({ok:true,service:'course-pipeline'}));await flush();
  s.requests[0].reject(new TypeError('stale failure'));await flush();
  assert.equal(s.c.SRV.on,true,'superseded probe cannot overwrite newer state');
  s.c.srvPing();s.requests[2].resolve(response({ok:true,service:'another-app'}));await flush();
  assert.equal(s.c.SRV.on,false,'an unrelated local server is not the learning library');

  s=setup();s.c.SRV.on=true;let replies=[];
  s.c.fetch=()=>{throw new TypeError('synchronous network error');};
  s.c.srvPost('/api/ask',{question:'private question'},j=>replies.push(j));
  assert.equal(replies.length,1,'synchronous fetch failures must finish the waiting turn');
  assert.equal(replies[0].ok,false);assert.equal(s.box.value,'question stays here');

  s=setup();s.c.SRV.on=true;replies=[];
  s.c.srvPost('/api/ask',{},j=>replies.push(j));
  s.requests[0].reject(new TypeError('failed to fetch'));await flush();
  assert.equal(replies.length,1);assert.equal(s.c.SRV.on,false);
  assert.equal(s.requests.length,1,'failed POST must never be automatically replayed');
  assert.equal(s.timers.size,0,'completed requests must clear deadlines');

  s=setup();s.c.SRV.on=true;replies=[];
  s.c.srvPost('/api/ask',{},j=>replies.push(j));
  Array.from(s.timers.values())[0].fn();
  assert.equal(replies.length,1);assert.equal(replies[0].result_unknown,true);
  s.requests[0].resolve(response({ok:true,text:'late answer'}));await flush();
  assert.equal(replies.length,1,'late POST cannot overwrite timeout or a newer draft');
  assert.equal(s.requests.length,1);
  console.log('PASS connection recovery: failed startup, read-only reconnect, timeout/late/stale responses, server identity, synchronous/network POST failure, no replay');
})().catch(e=>{console.error(e);process.exit(1);});
