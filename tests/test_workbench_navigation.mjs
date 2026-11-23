import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const {chromium} = createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES, '_test.cjs'))('playwright');
const [base, stem] = process.argv.slice(2);
const out = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../.debug/workbench-redesign');
const browser = await chromium.launch({executablePath:process.env.READER_BROWSER_EXECUTABLE || undefined});
const errors = [];
const requests = [];
const report = [];
await fs.mkdir(out, {recursive:true});

async function capture(page, name) {
  await page.evaluate(() => document.fonts.ready);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name + ' 横向溢出');
  await page.screenshot({path:path.join(out, name + '.png')});
}

async function checkTargetSizes(...controls) {
  for (const control of controls) {
    const box = await control.first().boundingBox();
    assert.ok(box && box.width >= 44 && box.height >= 44, '常用触控区域至少 44×44');
  }
}

try {
  for (const [label, width, height] of [['desktop',1440,900], ['mobile',390,844]]) {
    const context = await browser.newContext({viewport:{width,height}, colorScheme:'light',reducedMotion:'reduce'});
    const page = await context.newPage();
    page.on('pageerror', e => errors.push(String(e)));
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if(url.origin !== base) return route.abort();
      // Feed reader services deterministic local responses. Never generate or save a learner submission.
      if (url.pathname.startsWith('/api/')) {
        if (/generate|\/ask$|\/mark$|note-save|\/grade$/.test(url.pathname)) requests.push(url.pathname);
        return route.fulfill({json:{ok:true,service:'course-pipeline',protocol:1,engine:true,text:'这是测试讲解。',tid:'basis',
          settings:{backend:'codex'},marks:[],threads:[{tid:'basis',page:2,title:'如何判断一组向量是基？',
            n:1,turns:[{q:'如何判断一组向量是基？',a:'先检查线性无关。'}]}],ladder:[],kcs:[],guide:null,note:null,images:[],
          clips:[],budget:{month:'2026-11',limit_yuan:20,used_yuan:0,remaining_yuan:20,opening_confirmed:true}}});
      }
      return route.continue();
    });
    await page.goto(base);
    const nav = page.getByRole('navigation',{name:'主导航'});
    assert.equal(await nav.getByRole('link').count(), 5);
    assert.equal(await nav.getByRole('link',{name:'讲义',exact:true}).getAttribute('href'),'/_handouts');
    assert.equal(await page.locator('main .desk-primary').count(),1);
    const homeSearch=page.getByRole('searchbox',{name:'搜索课程、课件或知识点'});
    assert.ok(await homeSearch.isVisible());
    const firstCourse = await page.locator('main .study-card').first().boundingBox();
    assert.ok(firstCourse.y + 30 < height - (label === 'mobile' ? 58 : 0), '首屏可选课');
    if (label === 'desktop') {
      assert.ok(await page.locator('.desk-bm-frame img').evaluate(i => i.complete && i.naturalWidth > 0));
      await page.keyboard.press('Tab');
      assert.equal(await page.locator(':focus').getAttribute('href'),'#main-content');
      await page.keyboard.press('Enter');
      assert.equal(await page.locator(':focus').getAttribute('id'),'main-content');
      await page.locator(':focus').blur();
    }
    await capture(page, label + '-home');
    await homeSearch.fill('数学 线性映射');
    await page.getByRole('button',{name:'搜索',exact:true}).click();
    assert.equal(await page.locator('.material-row').count(),1);
    assert.match(await page.locator('main p').first().innerText(),/1 门课程 · 1 份课件/);
    await page.locator('.material-main').click();
    assert.equal(decodeURIComponent(new URL(page.url()).pathname),'/_study/数学/'+stem);
    await page.goto(base);
    await page.locator('.desk-primary').click();
    assert.equal(new URL(page.url()).hash,'#p2');
    assert.equal(new URL(page.url()).searchParams.get('thread'),'basis');
    await page.waitForFunction(() => document.querySelector('#pinput')?.value === '2');
    if(label==='mobile') await checkTargetSizes(page.locator('#pinput'),page.locator('#mkbtn'),
                                               page.locator('.reader-tools>summary'));
    assert.equal(await page.locator('[data-tab], #p-threads, #p-kcs, #p-notes, #q-channel, #chat-visual-panel').count(), 0);
    assert.ok(await page.locator('#qbox').isVisible());
    await page.locator('#ask-settings>summary').click();
    assert.equal(await page.locator('#q-image').inputValue(), 'auto');
    await page.locator('#q-image').selectOption('off');
    await page.locator('#ask-settings>summary').click();
    await page.locator('#qbox').fill('这个符号是什么意思？');
    const [ask] = await Promise.all([
      page.waitForRequest(req => new URL(req.url()).pathname === '/api/ask'),
      page.locator('#qsend').click(),
    ]);
    assert.equal(ask.postDataJSON().attach_image, false);
    await page.getByText('阅读工具',{exact:true}).click();
    assert.ok(await page.locator('#expbtn').isVisible());
    await page.getByText('阅读工具',{exact:true}).click();
    await page.waitForFunction(() => {
      const top = s => document.querySelector(s).getBoundingClientRect().top;
      return Math.abs(top('#p2')-top('#scroller')) < 36
        && document.querySelector('#guide-summary').textContent.includes('第 2 页');
    });
    await capture(page, label + '-reader');
    assert.equal(await page.locator('#pinput').inputValue(),'2','阅读工具开合后仍定位到原页');
    assert.ok(await page.locator('#p2').evaluate(figure => {
      const rect = selector => figure.querySelector(selector).getBoundingClientRect();
      const image = rect('img'), layer = rect('.layer');
      return rect('figcaption').top >= image.bottom - 1 && Math.abs(image.top-layer.top) < 1
        && Math.abs(image.height-layer.height) < 1 && Math.abs(image.width-layer.width) < 1;
    }), '页码让出整张原图，标框坐标仍与图像一致');
    await page.getByText('阅读工具',{exact:true}).click();
    await page.locator('#topbtn').click();
    await page.waitForFunction(() => document.querySelector('#pinput').value==='1'
      && document.querySelector('#scroller').scrollTop<25);
    await page.getByText('阅读工具',{exact:true}).click();
    await page.getByRole('link',{name:'返回课程',exact:true}).click();
    assert.equal(decodeURIComponent(new URL(page.url()).pathname),'/_c/数学/线性代数');
    assert.equal(await page.locator('.material-row').count(),2);
    if(label==='mobile') await checkTargetSizes(page.locator('.material-main'),page.locator('.material-links a'));
    await capture(page, label + '-course');
    await nav.getByRole('link',{name:'课程库'}).click();
    await page.getByRole('searchbox',{name:'搜索课程、课件或知识点'}).fill('线性映射');
    await page.getByRole('button',{name:'搜索',exact:true}).click();
    assert.equal(await page.locator('.material-row').count(),1);
    await capture(page, label + '-search');
    await page.locator('.material-row').getByRole('link',{name:'课件详情',exact:true}).click();
    assert.ok(await page.getByRole('heading',{name:stem,exact:true}).isVisible());
    assert.equal(await page.getByRole('heading',{name:/这份课件的 AI 对话/}).count(), 0);
    await page.getByRole('link',{name:'阅读课件',exact:true}).click();
    assert.ok(decodeURIComponent(new URL(page.url()).pathname).endsWith(stem));
    await page.goBack();
    await nav.getByRole('link',{name:'复习',exact:true}).click();
    await page.getByRole('link',{name:'刷题校对'}).click();
    assert.equal(new URL(page.url()).pathname,'/_practice');
    await page.getByRole('link',{name:'错题本',exact:true}).click();
    await nav.getByRole('link',{name:'更多'}).click();
    await capture(page, label + '-more');
    assert.equal(await page.locator('a[href="/_threads"], a[href="/_ai"]').count(), 0);
    for (const [name, dest] of [['导入课件','/_import'], ['课程设计向导','/_generate']]) {
      const response = page.waitForResponse(res => res.request().isNavigationRequest() && new URL(res.url()).pathname === dest);
      await page.locator('.tool-row').filter({hasText:name}).click();
      assert.equal((await response).status(),200);
      await page.goBack();
    }
    report.push({viewport:[width,height],firstCourseTop:Math.round(firstCourse.y),restoredPage:2});
    await context.close();
  }
  const context = await browser.newContext({viewport:{width:320,height:720},javaScriptEnabled:false,colorScheme:'dark'});
  const page = await context.newPage();
  await page.goto(base);
  await capture(page,'narrow-dark-home');
  await page.getByRole('navigation',{name:'主导航'}).getByRole('link',{name:'课程库'}).click();
  await page.getByRole('link',{name:/有学习记录/}).click();
  await page.getByRole('searchbox').fill('完全无匹配的ABC');
  await page.getByRole('button',{name:'搜索',exact:true}).click();
  assert.equal(new URL(page.url()).searchParams.get('f'),'started');
  assert.equal(await page.locator('.study-card').count(),0);
  await page.getByRole('link',{name:'清除搜索',exact:true}).first().click();
  assert.equal(new URL(page.url()).searchParams.get('f'),'started');
  assert.ok(await page.locator('.study-card').count()>0);
  await page.goto(base + '/_c?q=' + encodeURIComponent('矩阵矩阵'));
  assert.equal(await page.locator('.material-main b').innerText(), '矩阵'.repeat(42));
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.getByRole('link',{name:'专题学习',exact:true}).click();
  assert.ok(await page.getByRole('link',{name:/思维方法/}).count()>0);
  await context.close();
  assert.deepEqual(errors,[]);
  assert.deepEqual(requests,['/api/ask','/api/ask']);
  await fs.writeFile(path.join(out,'browser-result.json'),JSON.stringify({report,noJS:true,errors,requests},null,2));
  console.log(JSON.stringify(report));
} finally {
  await browser.close();
}
