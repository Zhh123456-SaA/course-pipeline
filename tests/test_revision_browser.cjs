const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {createRequire} = require('node:module');
const {chromium} = createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES, 'qa.cjs'))('playwright');
const [base, width] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({headless:true, executablePath:process.env.READER_BROWSER_EXECUTABLE});
  try {
    const page = await browser.newPage({viewport:{width:+width, height:width==='390'?844:900}});
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    await page.goto(base + '/_drill');
    await page.getByRole('link', {name:/第三章/}).click();
    await page.locator('input[value=B]').check();
    await page.getByRole('button', {name:'提交答案'}).click();
    await page.getByRole('heading', {name:'本题记录'}).waitFor();
    await page.getByRole('link', {name:'题库版本与作答历史'}).click();
    const res = await page.request.get(await page.getByText('下载当前题集').getAttribute('href')
      .then(href => new URL(href, base).href));
    assert.equal(res.status(),200);
    const pack = await res.json();
    Object.assign(pack.items[0], {id:'renumbered', answer:'选A。修订依据', reference:'A'});
    await page.locator('input[type=file]').setInputFiles({name:'修订.json', mimeType:'application/json',
      buffer:Buffer.from(JSON.stringify(pack))});
    await page.getByRole('button', {name:'应用新版题集'}).click();
    await page.getByText(/当前为第 2 版/).waitFor();
    await page.getByRole('link',{name:/第 1 版/}).click();
    await page.getByText(/首次作答 正确/).waitFor();
    await page.getByRole('link',{name:'返回本章练习'}).click();
    await page.getByRole('heading',{name:'判分依据已修订'}).waitFor();
    await page.getByText(/旧版 正确 · 新版 有误/).waitFor();
    await page.reload();
    const heading = page.getByRole('heading',{name:'判分依据已修订'});
    await heading.scrollIntoViewIfNeeded();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth<=innerWidth));
    const out = path.join(__dirname,'../.debug/study-2530/screens');
    await fs.mkdir(out,{recursive:true});
    await page.screenshot({path:path.join(out,width+'-revision.png')});
    assert.deepEqual(errors,[]);
  } finally { await browser.close(); }
})().catch(e=>{console.error(e); process.exitCode=1;});
