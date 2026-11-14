// The caller supplies an isolated localhost workbench and screenshot directory.
const assert = require('node:assert/strict');
const path = require('node:path');
const {createRequire} = require('node:module');
const {chromium} = createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES, '_review.cjs'))('playwright');
const [base, out] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({executablePath: process.env.READER_BROWSER_EXECUTABLE, headless:true});
  try {
    for (const [name,width,height] of [['desktop',1440,900],['mobile',390,844]]) {
      const context = await browser.newContext({viewport:{width,height},colorScheme:'light',reducedMotion:'reduce'});
      await context.route('**/*', route => {
        const url = new URL(route.request().url());
        return !['http:','https:'].includes(url.protocol) || url.origin === base ? route.continue() : route.abort();
      });
      const page = await context.newPage(), errors=[];
      page.on('pageerror',err=>errors.push(String(err)));
      await page.goto(base+'/_m');
      await page.locator('.rv-choice').first().click();
      await page.locator('.rv-card').first().waitFor();
      assert.equal(await page.locator('.rv-solution[open]').count(),0);
      const first = page.locator('.rv-card').first();
      await first.locator('img').evaluate(img=>img.decode());
      assert.ok(await first.locator('img').evaluate(img=>img.naturalWidth>0));
      await page.evaluate(()=>document.fonts.ready);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
      await page.screenshot({path:path.join(out,name+'.png')});
      await first.locator('summary').first().click();
      assert.equal(await first.locator('.rv-answer').first().isVisible(),true);
      await first.locator('details details summary').click();
      assert.equal(await first.locator('.rv-thread').first().isVisible(),true);
      await page.screenshot({path:path.join(out,name+'-open.png')});
      const pdf=await context.request.get(await page.getByRole('link',{name:'打开 PDF'}).getAttribute('href').then(h=>base+h));
      assert.equal(pdf.status(),200);
      assert.ok((await pdf.body()).subarray(0,5).equals(Buffer.from('%PDF-')));
      const zip=await context.request.get(base+await page.getByRole('link',{name:'下载 LaTeX 源稿和原图'}).getAttribute('href'));
      assert.equal(zip.status(),200);
      assert.equal((await zip.body()).subarray(0,2).toString(),'PK');
      assert.deepEqual(errors,[]);
      await context.close();
    }
    console.log('Desktop and mobile passed: course selection, original image, hidden solution, transcript, PDF and source download.');
  } finally {
    await browser.close();
  }
})().catch(err=>{console.error(err);process.exitCode=1;});
