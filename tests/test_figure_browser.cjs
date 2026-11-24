const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {createRequire} = require('node:module');
const {chromium} = createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES,'qa.cjs'))('playwright');
const [base,width,reader,sample] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({headless:true,executablePath:process.env.READER_BROWSER_EXECUTABLE});
  try {
    const touch = width==='390';
    const page = await browser.newPage({viewport:{width:+width,height:touch?844:900},hasTouch:touch});
    const errors = [];
    page.on('pageerror', e=>errors.push(e.message));
    const out = path.join(__dirname,'../.debug/study-2530/screens');
    await fs.mkdir(out,{recursive:true});
    async function shot(name) {
      await page.evaluate(()=>document.fonts.ready);
      await page.locator('.fq img').evaluateAll(imgs=>Promise.all(imgs.map(img=>img.decode())));
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth), name+' overflow');
      await page.screenshot({path:path.join(out,width+'-'+name+'.png')});
    }
    async function point(selector,x,y) {
      const image=page.locator(selector);
      await image.scrollIntoViewIfNeeded();
      await page.waitForFunction(s=>{const im=document.querySelector(s);return im.complete&&im.naturalWidth>0},selector);
      const box=await image.boundingBox();
      const position={x:box.width*x,y:box.height*y};
      if(touch) await image.tap({position}); else await image.click({position});
    }
    await page.goto(base+reader+'#p2');
    await page.waitForFunction(()=>document.body.dataset.readerPage==='2');
    await page.locator('#figure-quiz-entry').click();
    await page.getByRole('link',{name:'新建识图题'}).click();
    assert.equal(await page.locator('#fq-name-page').inputValue(),'2');
    await page.locator('#fq-label').fill('细胞核');
    await page.locator('#fq-name-page').selectOption('1');
    await page.locator('#fq-name-mark').selectOption('0');
    await page.locator('#fq-editor-name [data-use-mark]').click();
    await point('#fq-locate-image',.4,.35);
    await point('#fq-locate-image',.55,.55);
    await shot('author');
    await page.getByRole('button',{name:'保存题目'}).click();
    await page.locator('#fq-answer').waitFor();
    await page.locator('#fq-answer').fill('细胞核');
    await page.getByRole('button',{name:'提交答案'}).click();
    await page.getByRole('heading',{name:'回答正确'}).waitFor();
    await page.getByRole('link',{name:'改练按名称找位置'}).click();
    await point('#fq-play-image',.1,.8);
    await page.getByRole('button',{name:'提交答案'}).click();
    await page.getByRole('heading',{name:'回答有误'}).waitFor();
    if(touch) await point('#fq-play-image',.46,.46);
    else {
      await page.locator('#fq-play-image').evaluate(im=>im.decode());
      await page.locator('#fq-point-stage').focus();
      await page.keyboard.press('ArrowLeft');
      await page.keyboard.press('Enter');
    }
    await page.getByRole('button',{name:'重新作答'}).click();
    await page.getByRole('heading',{name:'回答正确'}).waitFor();
    await page.reload();
    await page.getByText(/第 1 次修正/).waitFor();
    const original=page.getByRole('link',{name:'查看课件原页'});
    assert.ok((await original.getAttribute('href')).endsWith('#p2'));
    const download=page.waitForEvent('download');
    await page.getByRole('link',{name:'下载 Anki 卡包'}).click();
    assert.ok((await download).suggestedFilename().endsWith('.apkg'));
    if(sample) {
      await page.goto(base+sample);
      await page.getByRole('link',{name:'看图说名称'}).first().click();
      await page.waitForFunction(()=>document.getElementById('fq-play-image')?.naturalWidth>0);
      assert.ok(!(await page.locator('.fq').innerText()).includes('线粒体嵴'));
      await shot('name');
      await page.locator('#fq-answer').fill('嵴');
      await page.locator('#fq-submit').click();
      await page.getByRole('heading',{name:'回答正确'}).waitFor();
      await page.goto(base+sample);
      await page.getByRole('link',{name:'按名称找位置'}).nth(1).click();
      await point('#fq-play-image',.72,.24);
      await shot('locate');
      await page.locator('#fq-submit').click();
      await page.getByRole('heading',{name:'回答正确'}).waitFor();
      assert.ok((await page.getByRole('link',{name:'查看课件原页'}).getAttribute('href')).endsWith('#p26'));
      await shot('feedback');
    }
    assert.deepEqual(errors,[]);
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
