const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {createRequire} = require('node:module');
const {chromium} = createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES,'qa.cjs'))('playwright');
const [base, mode, upper, current, question] = process.argv.slice(2);
const output = path.join(__dirname,'../.debug/study-789');

async function capture(page, width, name) {
  await page.evaluate(() => document.fonts.ready);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name);
  await page.screenshot({path:path.join(output, width+'-'+name+'.png')});
}

async function realPages(page, width) {
  await page.goto(base + upper);
  await page.getByRole('heading',{name:'章节资料',exact:true}).waitFor();
  const pdf = await page.getByRole('link',{name:'初学图解（上）',exact:true}).getAttribute('href');
  const response = await page.request.get(base + pdf, {headers:{range:'bytes=0-4'}});
  assert.equal(response.status(),206);
  assert.equal(await response.text(),'%PDF-');
  await capture(page,width,'chapter');
  await page.locator('#cycle-checkpoint').scrollIntoViewIfNeeded();
  await capture(page,width,'evidence');
  await page.locator('#cycle-checkpoint').getByRole('link',{name:'课件第 35 页',exact:true}).click();
  await page.waitForFunction(() => document.querySelector('#pinput')?.value==='35');
  await page.waitForFunction(() => {
    const figure = document.querySelector('figure[data-p="35"] img');
    return figure?.complete && figure.naturalWidth>0;
  });
  await page.goto(base+upper);
  await page.getByRole('link',{name:'第 10 章复习题',exact:true}).click();
  await page.getByRole('heading',{name:/本章完整原题.*77 道/}).waitFor();
  assert.ok(page.url().endsWith('#bank10'));
  await page.goto(base+current);
  await page.getByRole('link',{name:/配套习题 · 277 题/}).click();
  assert.match(decodeURIComponent(page.url()), /-V3$/);
  await page.goto(base+question);
  assert.match(await page.locator('main').innerText(), /题库登记于 V3/);
  await capture(page,width,'versions');
  await page.getByRole('link',{name:'V4 第 3 页',exact:true}).click();
  await page.waitForFunction(() => document.querySelector('#pinput')?.value==='3');
  await page.getByRole('link',{name:'返回本题',exact:true}).click();
  assert.equal(decodeURIComponent(page.url()),decodeURIComponent(base+question));
}

async function ask(page) {
  await page.goto(base+upper+'#p35');
  await page.waitForFunction(() => document.querySelector('#pinput')?.value==='35');
  await page.locator('#qbox').fill('这一页为什么要等？');
  await page.locator('#qsend').click();
  const citation=page.getByRole('link',{name:'本轮课件材料 · 第 35 页',exact:true});
  await citation.waitFor();
  const href=await citation.getAttribute('href');
  assert.match(href,/source_sha256=[a-f0-9]{64}#p35$/);
  await page.reload();
  await citation.waitFor();
  assert.equal(await citation.getAttribute('href'),href);
}

(async () => {
  await fs.mkdir(output,{recursive:true});
  const browser=await chromium.launch({headless:true,executablePath:process.env.READER_BROWSER_EXECUTABLE});
  try {
    for (const width of mode==='real' ? [1440,390] : [1440]) {
      const context=await browser.newContext({viewport:{width,height:width===390?844:960}});
      await context.route('**/*', route => {
        const request=route.request();
        const local=new URL(request.url()).origin===base;
        return local && (mode==='fixture' || request.method()==='GET') ? route.continue() : route.abort();
      });
      const page=await context.newPage();
      if (mode==='real') await realPages(page,width);
      else await ask(page);
      await context.close();
      console.log(mode+' '+width+' passed');
    }
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
