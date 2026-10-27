// Real local HTTP and production UI; synthetic source and manually supplied replies only.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import path from 'node:path';
const require=createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES,'_chatgpt_test.cjs'));
const {chromium}=require('playwright');
const [origin,output,attempt]=process.argv.slice(2);
const browser=await chromium.launch({headless:true,executablePath:process.env.READER_BROWSER_EXECUTABLE||undefined});
const errors=[],calls=[];
try{
  const context=await browser.newContext({viewport:{width:1400,height:1000}});
  const page=await context.newPage();
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(r.method()==='POST')calls.push({path:new URL(r.url()).pathname,body:r.postDataJSON()});});
  await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
  await page.goto(origin+'/_study/physics/motion',{waitUntil:'networkidle'});
  assert.equal(await page.locator('#q-channel').inputValue(),'chatgpt');
  await page.locator('#qbox').fill('Explain the red part');
  await page.locator('#qsend').click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-prompt').value.includes('SOURCE-PAGE-ONE'));
  assert.match(await page.locator('#chatgpt-context').innerText(),/第 1 页/);
  assert.doesNotMatch(await page.locator('#chatgpt-prompt').inputValue(),/PRIVATE-HUMAN-NOTE|PRIVATE-PAGE-TWO|PRIVATE-OTHER-THREAD/);
  assert.equal(await page.locator('#chatgpt-attachments img').count(),1);
  await page.locator('#chatgpt-answer').fill('unfinished reply draft');
  await page.reload({waitUntil:'networkidle'});
  await page.locator('#chatgpt-resume').click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-answer').value==='unfinished reply draft');
  const taskUrl=await page.locator('#chatgpt-task-link').getAttribute('href');
  const imageUrl=await page.locator('#chatgpt-attachments a').getAttribute('href');
  const imageResponse=await context.request.get(origin+imageUrl);
  assert.equal(imageResponse.status(),200);
  const sourcePng=await imageResponse.body();
  await page.locator('#chatgpt-answer').fill('The red part is on the left. <script>window.handoffXss=true</script>');
  await page.locator('#chatgpt-attached').check();
  await page.locator('#chatgpt-import').click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-status').textContent.includes('已导回并保存'));
  assert.equal(await page.evaluate(()=>window.handoffXss),undefined);
  await page.locator('#chatgpt-generated-image').setInputFiles({name:'synthetic-generated.png',mimeType:'image/png',buffer:sourcePng});
  await page.waitForFunction(()=>document.querySelector('#chatgpt-imported-images img')?.complete);
  await page.screenshot({path:path.join(output,'chat-desktop.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:path.join(output,'chat-narrow.png'),fullPage:true});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));
  await page.setViewportSize({width:1400,height:1000});
  await page.locator('#chatgpt-close').click();
  await page.waitForFunction(()=>document.querySelector('#ladderflow').textContent.includes('The red part is on the left'));
  assert.match(await page.locator('#ladderflow').innerText(),/The red part is on the left/);

  await page.locator('[data-tab="notes"]').click();
  await page.locator('#study-note-load').click();
  await page.waitForFunction(()=>document.querySelector('#study-note-text').value==='PRIVATE-HUMAN-NOTE');
  await page.locator('#study-note-draft').click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-prompt').value.includes('笔记草稿'));
  await page.locator('#chatgpt-answer').fill('A separate AI note draft.');
  await page.locator('#chatgpt-import').click();
  await page.waitForFunction(()=>document.querySelector('#study-note-draft-text').textContent.includes('A separate AI note draft'));
  assert.equal(await page.locator('#study-note-text').inputValue(),'PRIVATE-HUMAN-NOTE');
  await page.locator('#chatgpt-close').click();

  await page.locator('[data-tab="ai"]').click();
  await page.locator('#guide-generate').click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-prompt').value.includes('任务：本页导读'));
  await page.locator('#chatgpt-answer').fill('A plain-language page guide.');
  await page.locator('#chatgpt-import').click();
  await page.waitForFunction(()=>document.querySelector('#guide-content').textContent.includes('A plain-language page guide'));
  await page.locator('#chatgpt-close').click();

  await page.locator('#q-chat-task').selectOption('quiz');
  await page.locator('#qbox').fill('请出一道题检查我对这页的理解');
  await page.locator('#qsend').click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-prompt').value.includes('任务：一道自测题'));
  assert.match(await page.locator('#chatgpt-prompt').inputValue(),/先不给答案/);
  await page.locator('#chatgpt-answer').fill('Synthetic self-check question, with no answer supplied.');
  await page.locator('#chatgpt-import').click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-status').textContent.includes('已导回并保存'));
  await page.locator('#chatgpt-close').click();

  await page.goto(origin+taskUrl,{waitUntil:'networkidle'});
  await page.waitForFunction(()=>document.querySelector('#chatgpt-answer').readOnly);
  assert.match(await page.locator('#chatgpt-answer').inputValue(),/The red part is on the left/);
  assert.equal(await page.locator('#chatgpt-imported-images img').count(),1);
  await page.goto(origin+'/_practice',{waitUntil:'networkidle'});
  await page.getByRole('link',{name:'用普通 Chat 校对这次作答'}).click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-prompt').value.includes('Solve 2x=4.'));
  const review={verdict:'issue',transcript:'2x=4; x=3',summary:'Synthetic review: division error.',uncertainty:'',
    issues:[{location:'line 2',observed:'x=3',reason:'4/2=2',hint:'Recalculate'}],
    steps:[{number:1,location:'line 1',written:'2x=4',status:'correct',reason:'Given',hint:'',depends_on:null},
           {number:2,location:'line 2',written:'x=3',status:'incorrect',reason:'4/2=2',hint:'Recalculate',depends_on:null}],first_error_step:2};
  await page.locator('#chatgpt-answer').fill('```json\n'+JSON.stringify(review)+'\n```');
  await page.locator('#chatgpt-import').click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-status').textContent.includes('确认已把手写图片上传'));
  await page.locator('#chatgpt-attached').check();
  await page.locator('#chatgpt-import').click();
  await page.waitForFunction(()=>document.querySelector('#chatgpt-status').textContent.includes('已导回并保存'));
  await page.goto(origin+'/_practice',{waitUntil:'networkidle'});
  assert.equal(await page.locator('.practice-step-correct').count(),1);
  assert.equal(await page.locator('.practice-step-incorrect').count(),1);
  assert.match(await page.locator('.content').innerText(),/普通 Chat 用户导入/);
  const forbidden=new Set(['/api/ask','/api/study-guide-generate','/api/study-note-draft','/api/generate-course','/api/design-chat','/api/topic-tutor']);
  assert.deepEqual(calls.filter(c=>forbidden.has(c.path)),[]);
  assert.ok(calls.filter(c=>c.path==='/api/find-image').every(c=>c.body.mode==='import-subscription'));
  assert.deepEqual(errors,[]);
  console.log('PASS real browser: default Chat, scoped evidence, image download, draft recovery, text/image import, immutable notes, restored guide, structured practice, desktop/narrow layout, no model endpoints; '+calls.length+' local POST requests.');
}finally{await browser.close();}
