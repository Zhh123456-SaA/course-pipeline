# -*- coding: utf-8 -*-
"""统一离线公式排版与旧组合重音显示；账本原文始终保留。"""
from __future__ import annotations

import json
import base64
from pathlib import Path
import re


FORMAT_RULES = r"""
数学显示约定：所有公式（包括行内矢量、上下标）用 \(...\) 包围，独立公式用 \[...\]。
矢量写 \vec{r} 或 \overrightarrow{AB}，不要用字母后拼组合箭头代替；标量与矢量必须按原意区分。
公式内部不要放 Markdown 或 HTML；多行推导使用 aligned，矩阵使用 pmatrix/bmatrix。
若输出 JSON，LaTeX 的每个反斜杠必须按 JSON 规则转义成两个反斜杠，不能变成控制字符。
"""

_VENDOR = Path(__file__).with_name("math_vendor")


def _offline_css() -> str:
    css = (_VENDOR / "katex.min.css").read_text(encoding="utf-8")
    def embed(match):
        name = match[1]
        data = base64.b64encode((_VENDOR / "fonts" / name).read_bytes()).decode("ascii")
        return 'src:url(data:font/woff2;base64,' + data + ') format("woff2")'
    # 只留下 woff2，所有字体随 HTML 一起离线携带。
    return re.sub(r'src:url\(fonts/([^()]+\.woff2)\)[^}]+', embed, css)


# 同一份声明供页面匹配与无障碍标签使用；不替换未知组合或普通语言的重音。
ACCENTS = {
    "\u20d7": ["right", "右箭头"],
    "\u20d6": ["left", "左箭头"],
    "\u0302": ["hat", "帽号"],
    "\u0304": ["bar", "横线"],
    "\u0305": ["bar", "横线"],
    "\u0307": ["dot", "上点"],
    "\u0308": ["ddot", "双上点"],
}

CSS = _offline_css() + """
.math-tex{display:inline-block;max-width:100%;vertical-align:baseline;white-space:normal;
  text-indent:0;overflow-wrap:normal;overflow:visible;padding:.12em 0;box-sizing:border-box}
.math-tex.math-scroll{display:block;overflow-x:auto;overflow-y:hidden;padding:.3em 0}
.math-tex.math-display{display:block;overflow-x:auto;overflow-y:hidden;padding:.3em 0;max-width:100%}
.math-tex.math-scroll,.math-tex.math-display{scrollbar-width:thin;scrollbar-color:currentColor transparent}
.math-tex .katex-display{margin:.35em 0;text-align:center}
.math-tex .katex{font-size:1.1em;white-space:nowrap}
.math-error{font:inherit;white-space:pre-wrap;border-bottom:1px dotted #b86e24;cursor:help}
/* 箭头由几何线条画出；组合字符仍保留供复制和原文核对。 */
.math-accent{display:inline-block;position:relative;white-space:nowrap;
  padding:.24em .05em 0;line-height:1.05;vertical-align:baseline;
  font-family:"Cambria Math","STIX Two Math","Segoe UI",serif;font-style:italic}
.math-accent .math-mark{font-size:0;line-height:0}
.math-accent::before,.math-accent::after{content:"";position:absolute;box-sizing:border-box}
.math-accent[data-accent=right]::before,.math-accent[data-accent=left]::before,
.math-accent[data-accent=bar]::before{left:.02em;right:.02em;top:.12em;border-top:.055em solid currentColor}
.math-accent[data-accent=right]::after{right:-.02em;top:.025em;
  border-left:.2em solid currentColor;border-top:.11em solid transparent;border-bottom:.11em solid transparent}
.math-accent[data-accent=left]::after{left:-.02em;top:.025em;
  border-right:.2em solid currentColor;border-top:.11em solid transparent;border-bottom:.11em solid transparent}
.math-accent[data-accent=hat]::before{width:.4em;height:.4em;left:50%;top:.08em;
  border-top:.055em solid currentColor;border-left:.055em solid currentColor;transform:translateX(-50%) rotate(45deg)}
.math-accent[data-accent=dot]::before,.math-accent[data-accent=ddot]::before,
.math-accent[data-accent=ddot]::after{width:.11em;height:.11em;border-radius:50%;background:currentColor;top:.03em}
.math-accent[data-accent=dot]::before{left:calc(50% - .055em)}
.math-accent[data-accent=ddot]::before{left:calc(50% - .2em)}
.math-accent[data-accent=ddot]::after{right:calc(50% - .2em)}
"""

JS = r"""
(function(){
  if (window.MathText) return;
  var accents = __ACCENTS__;
  var markers = Object.keys(accents).join('');
  var pattern = new RegExp('([A-Za-z\u0370-\u03ff\u2100-\u214f\u{1D400}-\u{1D7ff}])([' + markers + '])', 'gu');
  var scopes = 'main,.wrap,.turn,.tq,.ta,.tip,.thread .q,.thread .a,#study-note-draft-text,#guide-content,.tutor-turn,[data-math-text]';
  var excluded = 'script,style,pre,code,textarea,input,select,option,svg,math,.math-accent,.math-tex,.katex,[data-no-math],[contenteditable]';
  var strong = /\\(?:vec|overrightarrow|overleftarrow|overline|underline|hat|widehat|bar|dot|ddot|frac|dfrac|tfrac|sqrt|mathbf|boldsymbol|mathbb|mathrm|begin)\b/;
  var arity = {vec:1,overrightarrow:1,overleftarrow:1,overline:1,underline:1,hat:1,widehat:1,bar:1,dot:1,ddot:1,
    frac:2,dfrac:2,tfrac:2,sqrt:1,mathbf:1,boldsymbol:1,mathbb:1,mathrm:1,text:1};
  // An inline scroll container uses its bottom edge as its baseline. Only
  // genuinely wide formulae may scroll; normal inline math keeps its baseline.
  var layoutFrame = 0;
  function scheduleLayout(){
    if(layoutFrame || !window.requestAnimationFrame)return;
    layoutFrame=window.requestAnimationFrame(function(){
      layoutFrame=0;
      var changes=Array.from(document.querySelectorAll('.math-tex:not(.math-display):not(.math-error)')).map(function(el){
        var math=el.querySelector('.katex');
        var width=el.getBoundingClientRect().width;
        return {el:el,wide:!!(math && width && math.getBoundingClientRect().width>width+1)};
      });
      changes.forEach(function(item){item.el.classList.toggle('math-scroll',item.wide);});
    });
  }
  var layoutObserver=window.ResizeObserver ? new window.ResizeObserver(scheduleLayout) : null;
  function escaped(s,i){var n=0;while(i>0 && s[--i]==='\\')n++;return n%2===1;}
  function groupEnd(s,i,depth){
    if(depth>24)return -1;
    while(s[i]===' ' || s[i]==='\t')i++;
    if(s[i]==='{'){
      var level=1,j=i+1;
      for(;j<s.length;j++)if(!escaped(s,j)){if(s[j]==='{')level++;if(s[j]==='}' && --level===0)return j+1;}
      return -1;
    }
    if(s[i]==='\\')return commandEnd(s,i,depth+1);
    return /[A-Za-z0-9\u0370-\u03ff]/.test(s[i] || '') ? i+1 : -1;
  }
  function commandEnd(s,i,depth){
    var m=/^\\([A-Za-z]+)/.exec(s.slice(i));if(!m)return -1;
    var n=arity[m[1]];if(!n)return -1;
    var end=i+m[0].length;
    // Optional root index is part of the same formula.
    if(m[1]==='sqrt' && s[end]==='['){var right=s.indexOf(']',end+1);if(right<0)return -1;end=right+1;}
    for(var k=0;k<n;k++){end=groupEnd(s,end,depth);if(end<0)return -1;}
    while(s[end]==='_' || s[end]==='^'){var next=groupEnd(s,end+1,depth);if(next<0)break;end=next;}
    return end;
  }
  function tokens(s){
    var result=[],raw='';
    function flush(){if(raw){result.push({raw:raw});raw='';}}
    for(var i=0;i<s.length;){
      // Leave inline/fenced source examples untouched, even in plain-text answers.
      if(s[i]==='`'){
        var ticks=/^`+/.exec(s.slice(i))[0],close=s.indexOf(ticks,i+ticks.length);
        if(close<0){raw+=s.slice(i);break;}
        raw+=s.slice(i,close+ticks.length);i=close+ticks.length;continue;
      }
      var left='',right='',display=false;
      if(!escaped(s,i)){
        if(s.startsWith('$$',i)){left=right='$$';display=true;}
        else if(s.startsWith('\\[',i)){left='\\[';right='\\]';display=true;}
        else if(s.startsWith('\\(',i)){left='\\(';right='\\)';}
        else if(s[i]==='$'){left=right='$';}
      }
      if(left){
        var j=i+left.length,end=-1;
        for(;j<s.length;j++){
          // A malformed formula can still close; its error stays local.
          if(s.startsWith(right,j) && !escaped(s,j)){end=j;break;}
        }
        if(end<0){
          if(left==='$'){raw+='$';i++;continue;}
          raw+=s.slice(i);break;
        }
        var tex=s.slice(i+left.length,end),whole=s.slice(i,end+right.length);
        // Prices and ordinary prose between dollar signs are not mathematics.
        if(left==='$' && (!tex.trim() || /\n/.test(tex)
            || /\\[\[(]/.test(tex)
            || (/^\d/.test(tex.trim()) && /[\u3400-\u9fff]|\s[A-Za-z]{2,}\b/.test(tex)
                && !/\\text\b/.test(tex)))){raw+=left;i+=left.length;continue;}
        flush();result.push({raw:whole,tex:tex,display:display});i=end+right.length;continue;
      }
      // Legacy standalone formula lines have no prose outside \text{...}.
      if(i===0 || s[i-1]==='\n'){
        var nl=s.indexOf('\n',i),line=s.slice(i,nl<0?s.length:nl);
        var plain=line.replace(/\\text\{[^{}]*\}/g,'');
        if(strong.test(line) && !/[\u3400-\u9fff`$]/.test(plain) && !/\\[\[(]/.test(line)
            && !/[A-Za-z]{3,}/.test(plain.replace(/\\[A-Za-z]+/g,''))){
          flush();result.push({raw:line,tex:line.trim(),display:false});i+=line.length;continue;
        }
      }
      if(s[i]==='\\' && strong.test(s.slice(i)) && !escaped(s,i)){
        var stop=commandEnd(s,i,0);
        if(stop>i){flush();result.push({raw:s.slice(i,stop),tex:s.slice(i,stop),display:false});i=stop;continue;}
      }
      raw+=s[i++];
    }
    flush();return result;
  }
  function formulaNode(part){
    var el=document.createElement('span');el.className='math-tex'+(part.display?' math-display':'');
    el.setAttribute('data-math-source',part.raw);
    try{
      window.katex.render(part.tex,el,{displayMode:part.display,throwOnError:true,trust:false,
        strict:'ignore',maxSize:20,maxExpand:500,output:'htmlAndMathml'});
    }catch(error){
      el.className+=' math-error';el.textContent=part.raw;
      el.setAttribute('title','公式暂未排版，原文已保留：'+String(error.message || error).slice(0,220));
    }
    if(layoutObserver)layoutObserver.observe(el);
    return el;
  }
  function texNode(node){
    var parent=node.parentElement;
    if(!window.katex || !parent || !parent.closest(scopes) || parent.closest(excluded) || !node.parentNode)return false;
    var first=node;while(first.previousSibling && first.previousSibling.nodeType===3)first=first.previousSibling;
    var run=[],text='',n=first;
    while(n && n.nodeType===3){run.push(n);text+=n.nodeValue || '';n=n.nextSibling;}
    var parts=tokens(text);if(!parts.some(function(p){return p.tex!==undefined;}))return false;
    var fragment=document.createDocumentFragment();
    parts.forEach(function(p){fragment.appendChild(p.tex===undefined?document.createTextNode(p.raw):formulaNode(p));});
    parent.replaceChild(fragment,first);
    run.slice(1).forEach(function(x){if(x.parentNode===parent)parent.removeChild(x);});
    return true;
  }
  function textNode(node){
    if(texNode(node))return;
    var parent = node.parentElement;
    if (!parent || !parent.closest(scopes) || parent.closest(excluded)) return;
    var text = node.nodeValue || '', matches = [], match;
    pattern.lastIndex = 0;
    while ((match = pattern.exec(text)) !== null){
      // 普通语言中间的分解重音（例如 näive）不当成数学变量。
      if (accents[match[2]][0] !== 'right' && accents[match[2]][0] !== 'left'
          && /[A-Za-z]/.test((text[match.index - 1] || '') + (text[match.index + match[0].length] || ''))) continue;
      matches.push({index:match.index, raw:match[0], base:match[1], mark:match[2]});
    }
    if (!matches.length) return;
    var fragment = document.createDocumentFragment(), at = 0;
    matches.forEach(function(m){
      if (m.index > at) fragment.appendChild(document.createTextNode(text.slice(at, m.index)));
      var token = document.createElement('span');
      token.className = 'math-accent';
      token.setAttribute('data-accent', accents[m.mark][0]);
      token.setAttribute('role', 'math');
      token.setAttribute('aria-label', '带' + accents[m.mark][1] + '的 ' + m.base);
      token.appendChild(document.createTextNode(m.base));
      var mark = document.createElement('span');
      mark.className = 'math-mark'; mark.setAttribute('aria-hidden', 'true');
      mark.textContent = m.mark;
      token.appendChild(mark);
      fragment.appendChild(token);
      at = m.index + m.raw.length;
    });
    if (at < text.length) fragment.appendChild(document.createTextNode(text.slice(at)));
    node.parentNode.replaceChild(fragment, node);
  }
  function render(root){
    if (!root) return;
    if (root.nodeType === 3){ textNode(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 11) return;
    var walker = document.createTreeWalker(root, 4), nodes = [], node;
    while ((node = walker.nextNode())) nodes.push(node);
    nodes.forEach(textNode);
    scheduleLayout();
  }
  function source(root){
    if(root.nodeType===3)return root.nodeValue || '';
    if(root.nodeType===1 && root.hasAttribute('data-math-source'))return root.getAttribute('data-math-source');
    if(root.nodeType===1 && root.tagName==='BR')return '\n';
    return Array.prototype.map.call(root.childNodes || [],source).join('');
  }
  function selectionSource(selection){
    if(!selection || !selection.rangeCount)return '';
    var range=selection.getRangeAt(0),root=range.commonAncestorContainer;
    if(root.nodeType===3)root=root.parentElement;
    if(root && root.closest('.math-tex'))return source(root.closest('.math-tex'));
    var fragment=range.cloneContents();
    return fragment.querySelector('.math-tex') ? source(fragment) : selection.toString();
  }
  window.MathText = {render:render, source:source, selectionSource:selectionSource, tokens:tokens};
  function start(){
    render(document.body);
    if(window.addEventListener)window.addEventListener('resize',scheduleLayout);
    if(document.fonts){
      document.fonts.ready.then(scheduleLayout);
      document.fonts.addEventListener('loadingdone',scheduleLayout);
    }
    // Keep copied answers faithful to the stored source, including partial selections.
    document.addEventListener('copy',function(event){
      var selection=window.getSelection && window.getSelection();
      if(!event.clipboardData || !selection || !selection.rangeCount || selection.isCollapsed)return;
      var range=selection.getRangeAt(0),root=range.commonAncestorContainer;
      if(root.nodeType===3)root=root.parentElement;
      if(!root || !root.closest(scopes) || root.closest('textarea,input,[contenteditable]'))return;
      var fragment=range.cloneContents();
      if(!(root.closest('.math-tex') || fragment.querySelector('.math-tex')))return;
      event.clipboardData.setData('text/plain',selectionSource(selection));
      event.preventDefault();
    });
    if (!window.MutationObserver) return;
    var pending = [], scheduled = false;
    var observer = new window.MutationObserver(function(records){
      records.forEach(function(record){
        if(record.type==='characterData')pending.push(record.target.parentElement || record.target);
        else Array.prototype.forEach.call(record.addedNodes || [], function(node){pending.push(node.parentElement || node);});
      });
      if (scheduled || !pending.length) return;
      scheduled = true;
      Promise.resolve().then(function(){
        scheduled = false;
        var batch = pending; pending = [];
        Array.from(new Set(batch)).forEach(render);
      });
    });
    observer.observe(document.body, {childList:true, characterData:true, subtree:true});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, {once:true});
  else start();
})();
""".replace("__ACCENTS__", json.dumps(ACCENTS, ensure_ascii=True))

LAYOUT_VERSION = '2'

SCRIPT = ('<script data-math-engine="katex-0.19.1">'
          + (_VENDOR / "katex.min.js").read_text(encoding="utf-8").replace('</script', r'<\/script')
          + '</script><script data-mathtext="1" data-math-layout="' + LAYOUT_VERSION + '">' + JS + '</script>')


def upgrade_generated_page(text: str) -> str:
    """打开旧的课页时采用当前显示组件；不重写派生文件或账本。"""
    if 'data-lesson="' not in text or 'data-math-layout="' + LAYOUT_VERSION + '"' in text:
        return text
    text = re.sub(r'<script\b[^>]*\bdata-(?:mathtext|math-engine)="[^"]*"[^>]*>.*?</script>', '', text,
                  flags=re.S | re.I)
    text = re.sub(r'<style\b[^>]*\bdata-math-styles="[^"]*"[^>]*>.*?</style>', '', text,
                  flags=re.S | re.I)
    text = text.replace('</head>', '<style data-math-styles="' + LAYOUT_VERSION + '">' + CSS + '</style></head>', 1)
    return text.replace('</body>', SCRIPT + '</body>', 1)
