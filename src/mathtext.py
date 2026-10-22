# -*- coding: utf-8 -*-
"""离线显示数学组合重音；保留原始码位，不改账本，不解释任意 HTML/TeX。"""
from __future__ import annotations

import json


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

CSS = """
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
  var scopes = '.turn,.tq,.ta,.tip,.thread .q,.thread .a,#study-note-draft-text,[data-math-text]';
  var excluded = 'script,style,pre,code,textarea,input,svg,math,.math-accent,[data-no-math]';
  function textNode(node){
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
  }
  window.MathText = {render:render};
  function start(){
    render(document.body);
    if (!window.MutationObserver) return;
    var pending = [], scheduled = false;
    var observer = new window.MutationObserver(function(records){
      records.forEach(function(record){
        if (record.type === 'characterData') pending.push(record.target);
        else Array.prototype.forEach.call(record.addedNodes || [], function(node){ pending.push(node); });
      });
      if (scheduled || !pending.length) return;
      scheduled = true;
      Promise.resolve().then(function(){
        scheduled = false;
        var batch = pending; pending = [];
        batch.forEach(render);
      });
    });
    observer.observe(document.body, {childList:true, characterData:true, subtree:true});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, {once:true});
  else start();
})();
""".replace("__ACCENTS__", json.dumps(ACCENTS, ensure_ascii=True))

SCRIPT = '<script data-mathtext="1">' + JS + '</script>'
