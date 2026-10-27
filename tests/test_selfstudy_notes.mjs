import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const els = {};
const ids = ['study-note-text','study-note-title','study-note-status','study-note-load',
  'study-note-save','study-note-draft','study-note-append','study-note-sync','pinput',
  'study-note-page','study-note-draft-box','study-note-draft-text','p-notes'];
ids.push('q-channel');
for(const id of ids) els[id] = {value:'',textContent:'',listeners:{},disabled:false,hidden:true,
  addEventListener(name,fn){this.listeners[name]=fn;},querySelectorAll(){return buttons;}};
const buttons=ids.filter(x=>/load|save|draft$|append|sync/.test(x)).map(x=>els[x]);
els['q-channel'].value='api'; // Explicitly exercise the retained API option.
const document={body:{dataset:{course:'课',lesson:'课:讲:讲:survey'}},getElementById:id=>els[id]};
const handlers={};
const window={addEventListener:(name,fn)=>handlers[name]=fn,confirm:()=>true};
let deferSave=null, calls=[];
async function fetch(path, options){
  const payload=JSON.parse(options.body);calls.push({path,payload});
  if(path.endsWith('-read'))return {json:async()=>({ok:true,note:{title:'原标题',text:'自己的理解'},revision:'r1'})};
  if(path.endsWith('-save')){
    await new Promise(resolve=>deferSave=resolve);
    return {json:async()=>({ok:true,revision:'r2'})};
  }
  if(path.endsWith('-draft'))return {json:async()=>({ok:true,text:'【AI 草稿，待核对】'})};
  return {json:async()=>({ok:true,msg:'同步完成'})};
}
vm.runInNewContext(fs.readFileSync(process.argv[2],'utf8'),{document,window,fetch});
els.pinput.value='2';
await els['study-note-load'].listeners.click();
assert.equal(els['study-note-text'].value,'自己的理解');
assert.equal(calls[0].payload.page,2);
// AI 草稿必须另显，绝不能覆盖学生写好的理解。
await els['study-note-draft'].listeners.click();
assert.equal(els['study-note-text'].value,'自己的理解');
assert.equal(els['study-note-draft-text'].textContent,'【AI 草稿，待核对】');
assert.equal(els['study-note-draft-box'].hidden,false);
els['study-note-append'].listeners.click();
assert.equal(els['study-note-text'].value,'自己的理解\n\n【AI 草稿，待核对】');
// 请求提交后继续打字：保存响应不能误清除未保存标记。
const pending=els['study-note-save'].listeners.click();
els['study-note-text'].value+='\n刚刚补写的理解';
els['study-note-text'].listeners.input();
deferSave();await pending;
assert.match(els['study-note-status'].textContent,/仍有未保存/);
await els['study-note-sync'].listeners.click();
assert.match(els['study-note-status'].textContent,/请先保存/);
let prevented=false;
handlers.beforeunload({preventDefault(){prevented=true;}});
assert.equal(prevented,true);
const final=els['study-note-save'].listeners.click();deferSave();await final;
assert.match(els['study-note-status'].textContent,/笔记已保存/);
await els['study-note-sync'].listeners.click();
assert.equal(els['study-note-status'].textContent,'同步完成');
console.log('notes UI behavior passed');
