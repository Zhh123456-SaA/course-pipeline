"""Formula integration with the real bundled engine; synthetic data only."""
import html
import os
from pathlib import Path
import subprocess
import sys
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import patch

PROJ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJ / 'src'))
import mathtext

def fixture():
    def box(id, text, cls='turn'):
        return f'<div id="{id}" class="{cls}" data-original="{html.escape(text, quote=True)}">{html.escape(text)}</div>'
    return ('<!doctype html><meta charset="utf-8"><style>body{margin:20px;font:18px/1.9 sans-serif}main{min-width:0} .turn{margin:15px 0;white-space:pre-wrap;overflow-wrap:anywhere}'
        '#screenshot{max-width:620px;background:#232830;color:#dfe4ea;padding:16px;font-size:18px;line-height:1.85}'
        + mathtext.CSS + '</style><main><h1>公式离线验收</h1>'
        + box('screenshot', r'方向由右手定则确定：四指从 \(\vec{\omega}\) 的方向弯向 \(\vec{r}\) 的方向，拇指的指向就是速度方向。大小是 \(\omega r\sin\theta\)（\(\theta\) 为 \(\vec{\omega}\) 与 \(\vec{r}\) 的夹角），它等于 \(\omega\) 乘以该点到转轴的垂距，因此离转轴越远，这一项越大。', 'turn ai')
        + '<div id="baseline" class="turn">前 <span id="wrapped">\\(x\\)</span> 后 <span id="native" data-no-math></span></div>'
        + box('vectors', r'矢量 \(\vec{r}\cdot d\vec{r}=r\,dr\)，$\overrightarrow{AB}$，\(\boldsymbol{\omega}\times\vec{r}\)')
        + box('blocks', r'$$\frac{d\vec{r}}{dt}=\vec{v}_0$$'+'\n'+r'\[\begin{pmatrix}1&2\\3&4\end{pmatrix}\]'+'\n'+r'\[\begin{aligned}a&=\sqrt{x^2+y^2}\\b&=\sum_{i=1}^{n}i\end{aligned}\]')
        + box('bare', r'旧回答：\vec{r}，\hat y_i。'+'\n'+r'\vec{F}_{\text{科}}=-2m\,\vec{\omega}\times\vec{v}')
        + box('english',r'Here is the vector \vec{x}.')
        + box('unicode','r⃗，θ⃗，𝑟⃗；标量 dr 保持不变')
        + box('guide-content',r'本页导读 \(\frac{1}{2}mv^2\)','')
        + box('tutor',r'导师 \(\hat{n}\)','tutor-turn')
        + '<div id="excluded" class="turn"><code>\\(\\vec{x}\\)</code><textarea>$x$</textarea><pre>$$x$$</pre><span data-no-math>$x$</span>`$x$`</div>'
        + box('cash',r'价格 $5 和 $10，文件 C:\vector\new，普通 näive。')
        + box('cash-math',r'价格 $5。公式 \(\vec{x}\)，$ x^2 $，$0$。')
        + box('bad',r'\(\frac{1}{\) 后续正常 \(x^2\)')
        + box('attack',r'<img src=x onerror="window.pwned=1"> \(\href{javascript:alert(1)}{x}\)')
        + box('long',r'\['+'+'.join(['\\overrightarrow{AB}_{123}']*18)+r'\]')
        + box('inline-long',r'行内 $'+'+'.join(['\\overrightarrow{AB}_{123}']*18)+'$')
        + '</main>'+mathtext.SCRIPT)

def main():
    debug=PROJ/'.debug'/'latex-audit';debug.mkdir(parents=True,exist_ok=True)
    os.environ['COURSE_LIB']=str(debug/'isolated-library')
    first=fixture();assert first.encode()==fixture().encode()
    old='<html><head></head><body data-lesson="fixture" data-mode="teach-first"><div class="wrap">$x$</div><script data-mathtext="1">window.MathText={old:true};</script></body></html>'
    upgraded=mathtext.upgrade_generated_page(old)
    assert 'old:true' not in upgraded and upgraded.count('data-mathtext="1"')==1
    assert mathtext.upgrade_generated_page(upgraded)==upgraded
    assert mathtext.upgrade_generated_page('<html>ordinary page</html>')=='<html>ordinary page</html>'
    prior_engine = old.replace('<script data-mathtext="1">', '<script data-math-engine="katex-0.19.1">window.katex={old:true};</script><script data-mathtext="1">')
    refreshed = mathtext.upgrade_generated_page(prior_engine)
    assert 'old:true' not in refreshed, 'same KaTeX version must still receive layout and script fixes'
    assert refreshed.count('data-math-engine=') == 1 and refreshed.count('data-mathtext=') == 1
    assert mathtext.upgrade_generated_page(refreshed) == refreshed
    import serve
    legacy=debug/'legacy.html';legacy.write_text(old,'utf-8')
    delivered=[]
    handler=SimpleNamespace(_send=lambda *args:delivered.append(args))
    serve.Handler._static(handler,'legacy.html',str(debug))
    assert delivered[0][0]==200 and delivered[0][1].decode('utf-8')==upgraded
    assert legacy.read_text('utf-8')==old, 'serving must not rewrite old files'
    manifest=json.loads((PROJ/'src/math_vendor/manifest.json').read_text('utf-8'))
    for name,digest in manifest['files'].items():
        assert hashlib.sha256((PROJ/'src/math_vendor'/name).read_bytes()).hexdigest()==digest
    assert 'url(fonts/' not in mathtext.CSS, 'font must be bundled, including fallback styles'
    import engine
    response=SimpleNamespace(text='fixture',model='fixture',usage={},finish_reason='stop',truncated=False,elapsed_s=0)
    with patch('engine.client') as client:
        client.return_value.chat.return_value=response
        engine.chat('original instructions', 'question', backend='api')
        sent=client.return_value.chat.call_args.args[0]
        assert sent.startswith('original instructions') and mathtext.FORMAT_RULES in sent
    target=debug/'fixture.html';target.write_text(first,'utf-8')
    if not os.environ.get('PLAYWRIGHT_NODE_MODULES'):
        print('PASS offline bundle integrity, shared prompt policy and byte-identical HTML; browser SKIPPED (set PLAYWRIGHT_NODE_MODULES)')
        return
    subprocess.run(['node',str(PROJ/'tests/test_latex_browser.cjs'),str(target),str(debug)],check=True,timeout=60)

if __name__=='__main__':main()
