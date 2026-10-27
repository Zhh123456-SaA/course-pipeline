// Integration: rendered production scripts in Chromium, all AI/data endpoints replaced with in-memory fixtures.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import path from 'node:path';
const require=createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES,'_reader_test.cjs'));
const {chromium}=require('playwright');
const [url,output]=process.argv.slice(2);
const browser=await chromium.launch({headless:true,executablePath:process.env.READER_BROWSER_EXECUTABLE||undefined});
const image={src:'/diagram.svg',kind:'generated',caption:'细胞结构 · 先看边界，再看参与者',
  guide:'先辨认细胞边界，再看细胞内部的细胞核。编号与这轮讲解对应。',
  notes:[{label:'细胞核',explanation:'储存遗传信息，位于细胞内部。',quote:'细胞核储存遗传信息。'}]};
const guide={goal:'这一页先弄清谁在哪里、起什么作用',prerequisites:[{term:'细胞核',meaning:'储存遗传信息的结构'}],
  figures:[{anchor:'原图中央紫色椭圆',steps:['先找到细胞边界','再定位内部的细胞核']}],
  mechanism:['对照编号看结构与作用'],check_prompt:'请指出细胞核在哪里',revision:'test',uncertainties:['图为合成验收材料'],visual_status:'隔离材料，不代表真实模型结果'};
const marks=[{p:1,r:[10,20,30,40],q:'细胞核在哪里？'},{p:1,r:[55,20,25,30],q:'边界有什么作用？'}];
const threads=[{tid:'m1-10_20_30_40',page:1,title:marks[0].q,n:1,turns:[{q:marks[0].q,a:'细胞核储存遗传信息。',images:[image]}]},
  {tid:'m1-55_20_25_30',page:1,title:marks[1].q,n:1,turns:[{q:marks[1].q,a:'这是另一段独立对话。'}]},
  {tid:'guide:p1',page:1,title:'本页整体怎么理解？',n:1,turns:[{q:'本页整体怎么理解？',a:'先定位结构，再看各自作用。'}]}];
const errors=[],calls=[],pending=[];
const budget={month:'2026-10',limit_yuan:20,used_yuan:1.2,remaining_yuan:18.8,notice:'隔离验收材料，费用为模拟数据'};
const receipt={id:'fixture-bill',amount_yuan:.0123,new_amount_yuan:.0123,calls:2,uncertain_calls:0,
  components:[{kind:'text',amount_yuan:.0023},{kind:'vision',amount_yuan:.01}],budget};
let failed=false,questionNumber=0,healthChecks=0;
try {
 const context=await browser.newContext({viewport:{width:1440,height:1000}});
 const page=await context.newPage();
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',route=>new URL(route.request().url()).origin===new URL(url).origin?route.continue():route.abort());
 await page.route('**/api/**',async route=>{
  const request=route.request(), u=new URL(request.url()), body=request.postDataJSON()||{};
  calls.push({path:u.pathname,body});
  const json=data=>route.fulfill({json:{ok:true,...data}});
  if(u.pathname==='/api/ping')return json({engine:true});
  if(u.pathname==='/api/health')return json({ok:++healthChecks>1,service:'course-pipeline',protocol:1});
  if(u.pathname==='/api/budget')return json({budget});
  if(u.pathname==='/api/marks')return json({marks});
  if(u.pathname==='/api/threads')return json({threads});
  if(u.pathname==='/api/ladder')return json({ladder:[]});
  if(u.pathname==='/api/study-guide-read'||u.pathname==='/api/study-guide-generate')return json({guide:body.page===1?guide:null,stale:false,clips:[],answer:null});
  if(u.pathname==='/api/study-note-read')return json({note:null});
  if(u.pathname==='/api/ask'){
   if(failed)return json({ok:false,msg:'模拟失败，保留草稿'});
   const bill={...receipt,id:'fixture-bill-'+(++questionNumber)};
   pending.push(async()=>{
    const th=threads.find(t=>t.tid===body.tid);if(th){th.turns.push({q:body.question,a:'稍晚到达的整页回答',billing:bill});th.n=th.turns.length;}
    await json({tid:body.tid,text:'稍晚到达的整页回答',saved:true,visual_context:{ok:true},img_query:'cell nucleus',billing:bill});
   });return;
  }
  if(u.pathname==='/api/find-image'){
   assert.equal(body.manual,true);assert.ok(['search','subscription','import-subscription'].includes(body.mode));
   const kept={...receipt,id:body.billing_parent,amount_yuan:.0323,new_amount_yuan:0,
    components:[...receipt.components,{kind:'image',amount_yuan:.02}]};
   const turn=threads.find(t=>t.tid===body.tid)?.turns.at(-1);if(turn)turn.billing=kept;
   if(body.mode==='subscription')return json({subscription:true,images:[],prompt:'只生成当前问题的教学示意图。使用已有订阅额度，额度不足就停止，禁止API。',
    msg:'已准备，尚未生成图片。复制到订阅会话，再导回本题。',quota_note:'订阅额度以ChatGPT/Codex显示为准。',billing:kept});
   if(body.mode==='import-subscription'){
    assert.match(body.data_url,/^data:image\/png;base64,/);
    if(turn)turn.images=[image];
    return json({subscription:true,images:[image],msg:'订阅图片已导入本题；此次新增API费用0元。',billing:kept});
   }
   return json({images:[image],billing:{...kept,new_amount_yuan:.02,
    components:[...receipt.components,{kind:'image',amount_yuan:.02}]}});
  }
  return json({note:null,ladder:[],kcs:[]});
 });
 await page.goto(url);
 await page.locator('#q-channel').selectOption('api'); // The retained API workflow is explicitly selected.
 await page.waitForFunction(()=>window.__srv && !window.__srv.checking && !window.__srv.on);
 await page.locator('#qbox').fill('连接恢复前的草稿');await page.locator('#qsend').click();
 await page.waitForFunction(()=>window.__srv.on && window.__threads?.length===3);
 assert.equal(await page.locator('#qbox').inputValue(),'连接恢复前的草稿','read-only reconnect preserves the question');
 assert.equal(calls.filter(c=>c.path==='/api/ask').length,0,'reconnect never automatically sends the question');
 await page.locator('#qbox').fill('');
 await page.reload();await page.waitForFunction(()=>window.__threads?.length===3);
 await page.locator('#q-channel').selectOption('api');
 assert.equal(await page.locator('.tabs button').count(),4);
 assert.equal(await page.locator('#qbox').count(),1);
 assert.match(await page.locator('#budget-summary').innerText(),/1.2000.*20/);
 assert.match(await page.locator('#qctx').innerText(),/整页/);
 assert.equal(calls.filter(c=>c.path==='/api/ask'||c.path==='/api/study-guide-generate').length,0);
 assert.match(await page.locator('#ladderflow').innerText(),/先定位结构/,'opening restores the existing page conversation');
 await page.locator('[data-mkidx="0"]').click();
 assert.match(await page.locator('#qctx').innerText(),/选区/);
 assert.equal(await page.locator('#p-guide').evaluate(n=>n.open),false);
 const small=await page.locator('#ladderflow .fig img').boundingBox();
 await page.waitForFunction(()=>!document.querySelector('#toast').classList.contains('on'));
 await page.screenshot({path:path.join(output,'desktop-reader.png')});
 await page.locator('#ladderflow .fig img').click();
 await page.waitForFunction(()=>document.getElementById('figure-image').naturalWidth>0);
 assert.equal(await page.locator('#figure-reader').evaluate(n=>n.open),true);
 assert.match(await page.locator('#figure-notes').innerText(),/细胞核.*储存遗传信息/s);
 assert.match(await page.locator('#figure-notes').innerText(),/待核对.*非真实比例/s);
 const large=await page.locator('#figure-image').boundingBox();
 assert.ok(large.width>small.width*1.8,`large image ${large.width} vs thumbnail ${small.width}`);
 await page.locator('#figure-actual').click();assert.equal(await page.locator('#figure-zoom').innerText(),'100%');
 await page.locator('#figure-zoom-in').click();assert.equal(await page.locator('#figure-zoom').innerText(),'125%');
 await page.locator('#figure-zoom-in').click();
 const view=await page.locator('#figure-viewport').boundingBox();
 await page.mouse.move(view.x+view.width*.7,view.y+100);await page.mouse.down();
 await page.mouse.move(view.x+view.width*.3,view.y+100,{steps:5});await page.mouse.up();
 assert.ok(await page.locator('#figure-viewport').evaluate(n=>n.scrollLeft)>0,'drag pans the magnified image');
 await page.locator('#figure-fit').click();
 await page.screenshot({path:path.join(output,'desktop-large.png')});
 await page.keyboard.press('Escape');
 assert.equal(await page.locator('#figure-reader').evaluate(n=>n.open),false);
 assert.equal(await page.evaluate(()=>document.activeElement===document.querySelector('#ladderflow .fig img')),true,'focus returns to originating image');
 await page.keyboard.press('Enter');assert.equal(await page.locator('#figure-reader').evaluate(n=>n.open),true);
 await page.locator('#figure-close').click();
 await page.locator('#qbox').fill('局部草稿');
 await page.locator('#q-page').click();
 assert.match(await page.locator('#qctx').innerText(),/整页/);
 assert.match(await page.locator('#ladderflow').innerText(),/先定位结构/,'legacy page history uses shared conversation');
 await page.locator('#qbox').fill('整页的新问题');await page.locator('#qsend').click();
 await page.waitForFunction(()=>document.querySelector('#qsend').disabled);
 assert.equal(calls.at(-1).body.tid,'guide:p1');assert.deepEqual(calls.at(-1).body.rect,[0,0,100,100]);
 await page.locator('[data-mkidx="1"]').click();await page.locator('#qbox').fill('另一段的新草稿');
 await pending.shift()();await page.waitForFunction(()=>!Object.keys(window.__pendingTids||{}).length);
 assert.equal(await page.locator('#qbox').inputValue(),'另一段的新草稿');
 assert.doesNotMatch(await page.locator('#ladderflow').innerText(),/稍晚到达/);
 assert.equal(await page.locator('.thread.on').count(),0,'responses do not expand history cards');
 await page.reload();await page.waitForFunction(()=>window.__threads?.length===3);
 await page.locator('#q-channel').selectOption('api');
 assert.equal(await page.locator('#qbox').inputValue(),'另一段的新草稿');
 const before=calls.filter(c=>c.path==='/api/ask').length;
 await page.locator('#qbox').dispatchEvent('keydown',{key:'Enter',isComposing:true});
 await page.locator('#qbox').dispatchEvent('keydown',{key:'Enter',shiftKey:true});
 await page.locator('#qbox').press('Escape');
 assert.equal(calls.filter(c=>c.path==='/api/ask').length,before,'IME and newline never submit');
 failed=true;await page.locator('#qsend').click();
 await page.waitForFunction(()=>document.querySelector('#ladderflow').textContent.includes('模拟失败'));
 assert.equal(await page.locator('#qbox').inputValue(),'另一段的新草稿','failed request restores the input');
 failed=false;
 await page.locator('#qbox').fill('只解释这个变量的方向');await page.locator('#qsend').click();
 await page.waitForFunction(()=>document.querySelector('#qsend').disabled);
 await pending.shift()();await page.waitForFunction(()=>!Object.keys(window.__pendingTids||{}).length);
 assert.equal(calls.filter(c=>c.path==='/api/find-image').length,0,'answers must never automatically search for images');
 assert.match(await page.locator('#ladderflow').innerText(),/本题API累计估算.*0.0123/);
 await page.getByRole('button',{name:'找一张辅助图',exact:true}).last().click();
 try { await page.waitForFunction(()=>document.querySelector('#ladderflow').textContent.includes('0.0323'),{},{timeout:5000}); }
 catch(e){ await page.screenshot({path:path.join(output,'cost-failure.png')});console.error(JSON.stringify({errors,calls:calls.slice(-5),flow:await page.locator('#ladderflow').innerText()}));throw e; }
 assert.equal(calls.filter(c=>c.path==='/api/find-image').length,1,'one explicit click creates one image request');
 await page.getByRole('button',{name:'普通 Chat 画图',exact:true}).last().click();
 await page.waitForFunction(()=>!document.querySelector('#ladderflow .image-actions button:disabled'));
 assert.equal(calls.filter(c=>c.path==='/api/find-image').at(-1).body.mode,'subscription');
 assert.match(await page.getByLabel('复制到订阅会话的画图内容').last().inputValue(),/已有订阅/);
 assert.equal(await page.getByLabel('复制到订阅会话的画图内容').last().getAttribute('readonly'),'');
 const handoff=page.locator('#ladderflow .subscription-handoff').last();
 assert.match(await handoff.innerText(),/尚未生成.*导回/s);
 assert.equal(await handoff.getByRole('link',{name:'打开ChatGPT'}).getAttribute('href'),'https://chatgpt.com/');
 const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aF2kAAAAASUVORK5CYII=','base64');
 await page.getByLabel('导入订阅生成的图片').last().setInputFiles({name:'subscription.png',mimeType:'image/png',buffer:png});
 await page.waitForFunction(()=>document.querySelector('.subscription-result img'));
 assert.equal(calls.filter(c=>c.path==='/api/find-image').at(-1).body.mode,'import-subscription');
 assert.match(await page.locator('#ladderflow [data-billing-id]').last().innerText(),/0.0323.*此次新增 ￥0.0000/);
 await handoff.scrollIntoViewIfNeeded();
 await page.screenshot({path:path.join(output,'subscription-handoff.png')});
 await page.setViewportSize({width:390,height:844});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'subscription handoff fits a narrow reader');
 assert.ok(await page.evaluate(()=>{const side=document.getElementById('side').getBoundingClientRect();return !!document.elementFromPoint(40,side.top+75)?.closest('#side');}),'original pages cannot paint over the explanation panel');
 await page.locator('#reader-width').click();await handoff.scrollIntoViewIfNeeded();
 await page.screenshot({path:path.join(output,'subscription-mobile.png')});
 await page.locator('#reader-width').click();
 await page.setViewportSize({width:1440,height:1000});
 await page.locator('#ladderflow [data-billing-id]').last().scrollIntoViewIfNeeded();
 await page.screenshot({path:path.join(output,'cost-panel.png')});
 await page.reload();await page.waitForFunction(()=>window.__threads?.length===3);
 assert.match(await page.locator('#ladderflow').innerText(),/本题API累计估算.*0.0323/,'fees survive history recovery');
 await page.setViewportSize({width:390,height:844});
 await page.locator('[data-mkidx="0"]').click();
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'narrow reader has no horizontal overflow');
 await page.locator('#reader-width').click();
 assert.equal(await page.locator('#main').isVisible(),false);
 await page.waitForFunction(()=>!document.querySelector('#toast').classList.contains('on'));
 await page.screenshot({path:path.join(output,'mobile-reader.png')});
 await page.locator('#ladderflow .fig img').click();
 await page.waitForFunction(()=>document.getElementById('figure-image').naturalWidth>0);
 assert.equal(await page.locator('#figure-zoom').innerText(),'100%','mobile opens at a readable size instead of shrinking all text');
 assert.ok(await page.locator('#figure-notes').isVisible());
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.screenshot({path:path.join(output,'mobile-large.png')});
 await page.keyboard.press('Escape');await page.locator('#reader-width').click();
 assert.equal(await page.locator('#main').isVisible(),true);
 assert.deepEqual(errors,[],'no browser script errors');
 console.log(JSON.stringify({passed:true,thumbnailWidth:small.width,largeWidth:large.width,scopeSwitch:true,legacyHistory:true,lateReply:true,failedDraft:true,keyboard:true,mobileWidth:390,network:'fixture only'},null,2));
 await context.close();
} finally {await browser.close();}
