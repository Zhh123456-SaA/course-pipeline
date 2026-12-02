/* Exercise the shelf and the Python runner through the same loopback HTTP flow as the desktop app. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {spawn} = require('node:child_process');
const path = require('node:path');
const readline = require('node:readline');
const {createRequire} = require('node:module');
const {chromium} = process.env.PLAYWRIGHT_NODE_MODULES
  ? createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES, '_test.cjs'))('playwright')
  : require('playwright');

async function main() {
  const child=spawn(process.env.PYTHON || 'python',[path.join(__dirname,'test_aidd_native.py'),'--browser-server'],
    {stdio:['pipe','pipe','inherit'],env:{...process.env,PYTHONIOENCODING:'utf-8'}});
  const lines=readline.createInterface({input:child.stdout});
  const address=new Promise((resolve,reject)=>{
    lines.on('line',line=>{if(/^http:\/\/127\.0\.0\.1:\d+$/.test(line))resolve(line);});
    child.once('error',reject);
    child.once('exit',code=>reject(Error('fixture exit '+code)));
  });
  let browser=null, page=null;
  async function capture(name, locator) {
    const directory=process.env.AIDD_TEST_SCREENSHOTS;
    if(!directory)return;
    fs.mkdirSync(directory,{recursive:true});
    if(locator)await locator.scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(directory,name+'.png')});
  }
  try {
    const origin=await address;
    browser=await chromium.launch({executablePath:process.env.READER_BROWSER_EXECUTABLE || undefined,
      headless:true, args:['--disable-gpu','--disable-crash-reporter']});
    page=await browser.newPage({viewport:{width:1440,height:900}});
    const errors=[];page.on('pageerror',e=>errors.push(String(e)));
    await page.route('**/*',route=>new URL(route.request().url()).origin===origin
      ? route.continue() : route.abort());
    const by = id=>page.locator('#aid-'+id);
    await page.goto(origin+'/');
    await page.getByRole('link',{name:'AIDD 学习与实验',exact:true}).click();
    await page.getByRole('button',{name:'安装缺少的课程'}).click();
    await page.getByRole('link',{name:'开始 ESOL 全表审计'}).waitFor();
    await capture('desktop-courses');
    await page.getByRole('link',{name:'开始 ESOL 全表审计'}).click();
    const block=page.locator('[data-segment]').nth(1);
    await block.getByRole('button',{name:'提问或记笔记'}).click();
    await by('note').fill('浏览器核对的实测列');
    await by('note-save').click();
    await page.waitForFunction(()=>document.querySelector('#aid-study-status').textContent.includes('已保存'));
    await by('question').fill('这一段在讲什么？');
    await by('ask').click();
    await page.getByText('此段测试回答已保存。',{exact:true}).waitFor();
    const csv=Buffer.from('id,smiles,logS\na,CC,-2\nb,CC,-3\nc,CO,-1\n');
    await by('file').setInputFiles({name:'browser.csv',mimeType:'text/csv',buffer:csv});
    await page.waitForFunction(()=>document.querySelector('#aid-input').value.length===64);
    await by('ai-mode').click();await by('ai-run').click();
    await page.getByText(/1 组身份文本重复，1 组实测值不一致/).waitFor();
    await capture('desktop-audit',by('result').getByRole('heading'));
    await page.getByRole('button',{name:'原表行 2、3',exact:true}).click();
    await page.waitForFunction(()=>document.querySelectorAll('#aid-table tbody tr').length===2);
    assert.equal(await by('table').locator('tbody tr').nth(1).locator('td').last().innerText(),'-3');
    const reason = '实测值不同，先保留两行，核对实验条件后再决定。';
    const groupReview = by('result').locator('details').filter({has:page.getByText('处理理由',{exact:true})}).first();
    await groupReview.locator('summary').click();
    await groupReview.getByLabel('我的处理理由').fill(reason);
    await groupReview.getByRole('button',{name:'保存处理理由'}).click();
    await groupReview.getByText('处理理由已保存。',{exact:true}).waitFor();
    await by('manual-mode').click();
    await by('code').fill('import csv\nwith open("input.csv", encoding="utf8") as f:\n    print("rows =",len(list(csv.DictReader(f))))');
    await by('run').click();
    await page.getByText('rows = 3',{exact:true}).waitFor();
    await page.reload();
    await page.waitForFunction(()=>document.querySelector('#aid-code').value.includes('csv.DictReader'));
    await block.getByRole('button',{name:'提问或记笔记'}).click();
    await page.waitForFunction(()=>document.querySelector('#aid-note').value==='浏览器核对的实测列');
    await page.getByRole('link',{name:'到第 5 门使用审计数据建模'}).click();
    await page.getByRole('button',{name:/打开最近的跨课审计/}).click();
    await page.getByText(/1 组身份文本重复，1 组实测值不一致/).waitFor();
    assert.match(await by('history').locator('option:checked').innerText(),/跨课审计/);
    await groupReview.locator('summary').click();
    assert.equal(await groupReview.getByLabel('我的处理理由').inputValue(),reason);
    await page.setViewportSize({width:390,height:844});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'mobile overflow');
    await capture('mobile-audit',by('result').getByRole('heading'));
    assert.deepEqual(errors,[]);
    console.log('PASS shelf, course installation, contextual Q&A, notes, CSV upload, AI plan, real Python, source rows, reload, course 05 and mobile');
  } catch(error) {
    if(page) {
      console.error(await page.locator('#aid-lab-status, #aid-result, #aid-study-status').allTextContents());
      await capture('failed-step');
    }
    throw error;
  } finally {if(browser)await browser.close();child.stdin.end();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
