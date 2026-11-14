// Read existing, synthetic or copied editions in an isolated local library.
const assert = require('node:assert/strict');
const path = require('node:path');
const {createRequire} = require('node:module');
const {chromium} = createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES, '_handouts.cjs'))('playwright');
const [base, out] = process.argv.slice(2);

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
      const picture = page.locator('.handout-paper img');
      await picture.evaluate(img=>img.decode());
      assert.ok(await picture.evaluate(img=>img.naturalWidth>0));
      const firstImage = await picture.getAttribute('src');
      const edition = new URL(page.url()).searchParams.get('edition');
      assert.ok(edition && /^[a-f0-9]{24}$/.test(edition));
      await page.getByRole('link',{name:'下一页',exact:true}).first().click();
      await picture.evaluate(img=>img.decode());
      assert.notEqual(await picture.getAttribute('src'),firstImage);
      assert.equal(new URL(page.url()).searchParams.get('page'),'2');
      assert.equal(new URL(page.url()).searchParams.get('edition'),edition);
      await page.getByLabel('页码',{exact:true}).fill('3');
      await page.getByRole('button',{name:'跳转',exact:true}).click();
      assert.equal(new URL(page.url()).searchParams.get('page'),'3');
      await picture.evaluate(img=>img.decode());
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
    console.log('Handouts passed desktop, mobile and no-JavaScript reading, page turns, page jump and original PDF.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
