// Real offline browser regression; never calls a model or writes course data.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {createRequire} = require('node:module');
const {chromium} = createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES, '_math.cjs'))('playwright');
(async () => {
  const browser = await chromium.launch({headless:true, executablePath:process.env.READER_BROWSER_EXECUTABLE || undefined});
  try {
    const page = await browser.newPage({viewport:{width:1100,height:900}});
    const errors=[], requests=[];
    page.on('pageerror', e=>errors.push(e.message));
    await page.route('**/*', r=>{requests.push(r.request().url());r.abort();});
    await page.setContent(fs.readFileSync(process.argv[2],'utf8'));
    await page.waitForTimeout(100);
    await page.evaluate(()=>document.fonts.ready);
    await page.evaluate(()=>{
      const native=document.querySelector('#native');
      katex.render('x',native);
      native.querySelector('.katex').style.fontSize=getComputedStyle(document.querySelector('#wrapped .katex')).fontSize;
    });
    const layout = await page.evaluate(()=>{
      const wrapped=document.querySelector('#wrapped .katex-html .mord').getBoundingClientRect();
      const native=document.querySelector('#native .katex-html .mord').getBoundingClientRect();
      return {baselineDifference:Math.abs(wrapped.top-native.top), shortFormulaOverflow:
        Array.from(document.querySelectorAll('#screenshot .math-tex')).map(n=>({
          source:n.dataset.mathSource, overflow:getComputedStyle(n).overflowX,
          scrollbar:n.offsetHeight-n.clientHeight}))};
    });
    fs.writeFileSync(path.join(process.argv[3],'inline-layout.json'),JSON.stringify(layout,null,2));
    await page.locator('#screenshot').screenshot({path:path.join(process.argv[3],'inline-answer.png')});
    assert.ok(layout.baselineDifference<1,`inline math must keep the native math baseline: ${JSON.stringify(layout)}`);
    assert.ok(layout.shortFormulaOverflow.every(n=>n.overflow==='visible' && n.scrollbar===0),'short vectors must not become miniature scroll containers');
    assert.equal(await page.locator('#vectors .katex').count(),3,'LaTeX vectors must actually typeset');
    assert.equal(await page.locator('#blocks .katex').count(),3);
    assert.equal(await page.locator('#bare .katex').count(),3);
    assert.equal(await page.locator('#english .math-tex').getAttribute('data-math-source'),String.raw`\vec{x}`,'prose must not be swallowed into a legacy formula');
    assert.equal(await page.locator('#guide-content .katex').count(),1);
    assert.equal(await page.locator('.tutor-turn .katex').count(),1);
    assert.equal(await page.locator('#unicode .math-accent').count(),3);
    assert.equal(await page.locator('#excluded .katex').count(),0);
    assert.equal(await page.locator('#cash .katex').count(),0);
    assert.equal(await page.locator('#cash-math .katex').count(),3,'currency must not swallow later math, including a numeric formula');
    assert.equal(await page.locator('#bad .math-error').count(),1);
    assert.equal(await page.locator('#bad .katex').count(),1,'one bad formula must not block its neighbour');
    assert.equal(await page.locator('#attack img,#attack a,#attack iframe').count(),0);
    assert.equal(await page.evaluate(()=>window.pwned),undefined);
    const original=await page.locator('#vectors').getAttribute('data-original');
    assert.equal(await page.locator('#vectors').evaluate(n=>window.MathText.source(n)),original);
    const before=await page.locator('#vectors').innerHTML();
    await page.evaluate(()=>{MathText.render(document.body);MathText.render(document.body);});
    assert.equal(await page.locator('#vectors').innerHTML(),before,'idempotent DOM');
    await page.evaluate(()=>{
      const d=document.createElement('div');d.className='turn';d.id='live';d.textContent=String.raw`新回答 \(\vec{v}_0\)`;document.querySelector('main').append(d);
    });
    await page.waitForFunction(()=>document.querySelector('#live .katex'));
    await page.evaluate(()=>{document.querySelector('#live').textContent=String.raw`\[\frac{d\vec{r}}{dt}\]`;});
    await page.waitForFunction(()=>document.querySelector('#live .katex-display'));
    // Streaming adjacent text nodes must finish a formula once the closing delimiter arrives.
    await page.evaluate(()=>{const d=document.createElement('div');d.id='stream';d.className='turn';d.textContent=String.raw`\(\vec{a}`;document.querySelector('main').append(d);});
    await page.waitForTimeout(30);
    await page.evaluate(()=>document.querySelector('#stream').append(document.createTextNode(String.raw`=\vec{F}/m\)`)));
    await page.waitForFunction(()=>document.querySelector('#stream .katex'));
    // Copy selection returns exactly the original TeX rather than duplicated accessibility text.
    const copied=await page.locator('#vectors').evaluate(n=>{
      const range=document.createRange();range.selectNodeContents(n);const s=getSelection();s.removeAllRanges();s.addRange(range);
      if(window.MathText.selectionSource(s)!==n.dataset.original)throw Error('selection source is not original TeX');
      const data=new DataTransfer();document.dispatchEvent(new ClipboardEvent('copy',{clipboardData:data,bubbles:true,cancelable:true}));
      s.removeAllRanges();return data.getData('text/plain');
    });
    assert.equal(copied,original);
    await page.evaluate(()=>document.fonts.ready);
    assert.ok(await page.evaluate(()=>Array.from(document.fonts).some(f=>f.family==='KaTeX_Main' && f.status==='loaded')),'bundled fonts loaded offline');
    await page.screenshot({path:path.join(process.argv[3],'desktop.png'),fullPage:true});
    await page.setViewportSize({width:390,height:844});
    await page.waitForFunction(()=>{
      const n=document.querySelector('#inline-long .math-tex');
      return n.scrollWidth>n.clientWidth && ['auto','scroll'].includes(getComputedStyle(n).overflowX);
    });
    await page.screenshot({path:path.join(process.argv[3],'mobile.png'),fullPage:true});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1),'formula must not widen page');
    for (const zoom of [1.25,1.75,2]) {
      await page.evaluate(z=>{document.body.style.zoom=z;},zoom);
      await page.waitForTimeout(50);
      assert.ok(await page.locator('#screenshot .math-tex').evaluateAll(nodes=>nodes.every(n=>getComputedStyle(n).overflowX==='visible')),'zoomed short vectors must not grow scrollbars');
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'zoomed formulas must stay within the page');
    }
    await page.evaluate(()=>{document.body.style.zoom=1;});
    await page.setViewportSize({width:3000,height:900});
    await page.waitForFunction(()=>getComputedStyle(document.querySelector('#inline-long .math-tex')).overflowX==='visible');
    assert.deepEqual(errors,[]);assert.deepEqual(requests,[],'no CDN, font or model network requests');
    console.log('PASS offline browser: delimiters, vectors, matrices, bare legacy math, scopes, errors, copy, dynamic/streaming, security, fonts, 390px');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
