// Read existing, synthetic or copied editions in an isolated local library.
const assert = require('node:assert/strict');
const path = require('node:path');
const {createRequire} = require('node:module');
const {chromium} = createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES, '_handouts.cjs'))('playwright');
const [base, out] = process.argv.slice(2);

async function waitForReadingPosition(page, predicate, value) {
  for (let attempt=0;attempt<60;attempt++) {
    if (await page.evaluate(predicate,value)) return;
    await new Promise(resolve=>setTimeout(resolve,50));
  }
  assert.fail('The reading position did not reach the requested page');
}

(async () => {
  const browser = await chromium.launch({headless:true, executablePath:process.env.READER_BROWSER_EXECUTABLE});
  try {
    for (const [name,width,height,js] of [['desktop',1440,900,true],['mobile',390,844,true],['mobile-nojs',390,844,false]]) {
      const context = await browser.newContext({viewport:{width,height},colorScheme:'light',javaScriptEnabled:js});
      await context.route('**/*', route => {
        const url = new URL(route.request().url());
        return url.origin === base ? route.continue() : route.abort();
      });
      const page = await context.newPage(), errors=[];
      page.on('pageerror', error=>errors.push(String(error)));
      await page.goto(base+'/_m');
      await page.getByRole('navigation',{name:'主导航'}).getByRole('link',{name:'讲义',exact:true}).click();
      assert.equal(await page.locator('.handout-card').count(),3);
      await page.locator('.handout-preview img').evaluateAll(imgs=>Promise.all(imgs.map(img=>img.decode())));
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
      await page.screenshot({path:path.join(out,name+'-library.png')});
      await page.locator('.handout-card a').first().click();
      const picture = page.locator('#handout-page-1 .handout-paper img');
      await picture.evaluate(img=>img.decode());
      assert.ok(await picture.evaluate(img=>img.naturalWidth>0));
      const firstImage = await picture.getAttribute('src');
      const total = Number(await page.getByLabel('页码',{exact:true}).getAttribute('max'));
      assert.equal(await page.locator('.handout-sheet').count(),total);
      assert.equal(await page.locator('.handout-answer[open]').count(),0);
      const answer = page.locator('#handout-page-1 .handout-answer[data-question="1"]');
      await answer.locator('summary').click();
      assert.equal(await answer.locator('.handout-answer-text').isVisible(),true);
      assert.ok((await answer.locator('.handout-answer-text').innerText()).includes('木块'));
      const paperBox = await picture.boundingBox(), answerBox = await answer.boundingBox();
      assert.ok(width>820 ? answerBox.x >= paperBox.x+paperBox.width : answerBox.y >= paperBox.y+paperBox.height-1);
      await page.screenshot({path:path.join(out,name+'-paired-answer.png')});
      const edition = new URL(page.url()).searchParams.get('edition');
      assert.ok(edition && /^[a-f0-9]{24}$/.test(edition));
      await page.getByRole('link',{name:'下一页',exact:true}).first().click();
      const secondPicture = page.locator('#handout-page-2 .handout-paper img');
      await secondPicture.evaluate(img=>img.decode());
      assert.notEqual(await secondPicture.getAttribute('src'),firstImage);
      assert.equal(new URL(page.url()).searchParams.get('page'),'2');
      assert.equal(new URL(page.url()).searchParams.get('edition'),edition);
      const secondAnswer = page.locator('#handout-page-2 .handout-answer[data-question="2"]');
      await secondAnswer.locator('summary').click();
      assert.ok((await secondAnswer.locator('.handout-answer-text').innerText()).includes('竖直悬挂'));
      if (js) {
        assert.ok(await secondAnswer.locator('.katex').count()>0);
      }
      await page.screenshot({path:path.join(out,name+'-paired-formula.png')});
      const beforeWheel = await page.evaluate(()=>scrollY);
      await page.mouse.move(width/2,Math.min(height-100,550));
      await page.mouse.wheel(0,850);
      try {
        await waitForReadingPosition(page,previous=>scrollY>previous+400,beforeWheel);
      } catch (error) {
        console.error(name,'wheel',beforeWheel,await page.evaluate(()=>({
          y:scrollY,height:innerHeight,scrollHeight:document.scrollingElement.scrollHeight,
          top:document.querySelector('#handout-page-2').getBoundingClientRect().top,
          scrolling:Array.from(document.querySelectorAll('.main,.content,.handout-reader')).map(el=>({
            cls:el.className,top:el.scrollTop,height:el.clientHeight,overflow:getComputedStyle(el).overflowY
          }))
        })));
        throw error;
      }
      if (js) {
        assert.equal(await answer.getAttribute('open'),'');
      }
      await page.getByLabel('页码',{exact:true}).fill('3');
      await page.getByRole('button',{name:'跳转',exact:true}).click();
      assert.equal(new URL(page.url()).searchParams.get('page'),'3');
      await page.locator('#handout-page-3 .handout-paper img').evaluate(img=>img.decode());
      await waitForReadingPosition(page,()=>document.querySelector('#handout-page-3').getBoundingClientRect().top < innerHeight);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
      const pdf = await context.request.get(base+await page.getByRole('link',{name:'打开 PDF',exact:true}).getAttribute('href'));
      assert.equal(pdf.status(),200);
      assert.ok((await pdf.body()).subarray(0,5).equals(Buffer.from('%PDF-')));
      await page.screenshot({path:path.join(out,name+'-reader.png')});
      await page.getByRole('link',{name:'返回讲义',exact:false}).click();
      assert.equal(await page.locator('.handout-card').count(),3);
      assert.deepEqual(errors,[]);
      await context.close();
    }
    console.log('Handouts passed desktop, mobile and no-JavaScript continuous mouse-wheel reading, adjacent folded answers, page jump and original PDF.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
