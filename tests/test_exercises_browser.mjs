// Read-only browser acceptance against existing exercise/reader routes. AI routes are mocked.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import path from 'node:path';
import fs from 'node:fs/promises';
const {chromium}=createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES,'_exercise.cjs'))('playwright');
const [base,course,stem,group,output]=process.argv.slice(2);
const q=encodeURIComponent;
const exercises=`${base}/_exercises/${q(course)}/${q(stem)}`;
const browser=await chromium.launch({headless:true,executablePath:process.env.READER_BROWSER_EXECUTABLE||undefined});
const errors=[],blocked=[];
try{
 const context=await browser.newContext({viewport:{width:1440,height:1000}});
 const page=await context.newPage();
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',async route=>{
  const req=route.request(),u=new URL(req.url());
  if(u.origin!==new URL(base).origin)return route.abort();
  if(u.pathname.startsWith('/api/')){
   if(['/api/ask','/api/study-guide-generate','/api/grade','/api/mark','/api/mistake'].includes(u.pathname))blocked.push(u.pathname);
   return route.fulfill({json:{ok:true,service:'course-pipeline',protocol:1,engine:false,settings:{backend:'codex'},marks:[],threads:[],ladder:[],kcs:[],guide:null,note:null,images:[],clips:[],budget:{month:'2026-11',limit_yuan:20,used_yuan:0,remaining_yuan:20,notice:'只读验收模拟数据'}}});
  }
  if(req.method()!=='GET')throw Error('Unexpected write: '+u.pathname);
  return route.continue();
 });
 await page.goto(`${base}/_c/${q(course)}/${q(group)}`);
 await page.getByRole('link',{name:/第三章细胞膜与表面 配套习题/}).click();
 await page.waitForURL(exercises);
 assert.equal(await page.locator('.exercise-row').count(),221);
 assert.equal(await page.locator('.exercise-answer[open]').count(),0);
 assert.equal(await page.locator('.exercise-page').count()>221,true);
 await page.evaluate(()=>document.fonts.ready);
 await page.screenshot({path:path.join(output,'desktop-exercises.png')});
 // Native GET filters keep URLs shareable; display the exact FRAP question.
 await page.locator('[name=q]').fill('FRAP');await page.getByRole('button',{name:'筛选',exact:true}).click();
 assert.ok((await page.locator('.exercise-row').count())<221);
 const question=page.locator('#q1-1-17');await question.scrollIntoViewIfNeeded();
 await question.getByRole('link',{name:'P45',exact:true}).click();
 await page.waitForURL(/#p45$/);
 await page.waitForFunction(()=>document.querySelector('#pinput')?.value==='45');
 await page.waitForFunction(()=>{const p=document.querySelector('#p45'),s=document.querySelector('#scroller');return p&&s&&Math.abs(p.getBoundingClientRect().top-s.getBoundingClientRect().top)<35;});
 await page.waitForFunction(()=>{const i=document.querySelector('#p45 img');return i?.complete&&i.naturalWidth>0;});
 assert.ok(await page.locator('.exercise-return').isVisible());
 await page.screenshot({path:path.join(output,'desktop-reader-p45.png')});
 await page.locator('.exercise-return').click();
 await page.waitForURL(/focus=1-1-17#q1-1-17$/);
 assert.equal(await page.locator('.exercise-row').count(),1);
 await page.locator('.exercise-answer>summary').click();
 assert.match(await page.locator('.exercise-answer').innerText(),/未漂白/);
 await page.screenshot({path:path.join(output,'desktop-return-question.png')});
 // Narrow layout with a genuinely long question/answer.
 await page.setViewportSize({width:390,height:844});
 await page.goto(exercises+'?focus=1-2-11#q1-2-11');
 await page.locator('.exercise-answer>summary').click();
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'mobile overflow');
 await page.locator('#q1-2-11').scrollIntoViewIfNeeded();
 await page.screenshot({path:path.join(output,'mobile-long-question.png')});
 await page.goto(exercises);
 await page.screenshot({path:path.join(output,'mobile-exercises.png')});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.locator('[name=q]').fill('胆固醇');await page.getByRole('button',{name:'筛选',exact:true}).click();
 assert.ok((await page.locator('.exercise-row').count())>0);
 await page.locator('.exercise-page').first().click();
 const expected=new URL(page.url()).hash.slice(2);
 await page.waitForFunction(n=>document.querySelector('#pinput')?.value===n,expected);
 await page.locator('.exercise-return').click();
 assert.equal(await page.locator('.exercise-row').count(),1);
 const noJS=await browser.newContext({javaScriptEnabled:false,viewport:{width:390,height:844}});
 const plain=await noJS.newPage();await plain.goto(exercises+'?kind='+q('判断题'));
 assert.equal(await plain.locator('.exercise-row').count(),35);
 assert.ok(await plain.locator('.exercise-page').first().isVisible());
 await noJS.close();
 assert.deepEqual(blocked,[],'no write/generation requests');assert.deepEqual(errors,[]);
 const report={passed:true,questions:221,desktop:[1440,1000],mobile:[390,844],
  sourceJump:45,returnQuestion:'1-1-17',longQuestion:'1-2-11',jsDisabled:true,
  pageErrors:errors,forbiddenRequests:blocked};
 await fs.writeFile(path.join(output,'browser-result.json'),JSON.stringify(report,null,2));
 console.log(JSON.stringify(report));
 await context.close();
}finally{await browser.close();}
