"""The reader's page-local question tree and cited follow-ups."""

PANEL = '''
<details id="reader-tree">
  <summary>问答树</summary>
  <nav id="reader-tree-nodes" aria-label="本页问答树"></nav>
</details>
'''

CSS = r'''
#study-workspace{display:flex;flex:1;flex-direction:column;min-height:0;min-width:0}
#reader-tree{flex:none;min-width:0;border-bottom:1px solid #354039;background:#1c2325}
#reader-tree>summary{cursor:pointer;padding:10px 14px;color:#b8dfc7;font-weight:600;font-size:13px}
#reader-tree-nodes{max-height:min(29vh,240px);overflow:auto;overscroll-behavior:contain;padding:0 9px 10px}
#reader-tree-nodes ul{list-style:none;margin:0;padding:0}
#reader-tree-nodes ul ul{padding-left:7px;margin-left:6px;border-left:1px solid #485c53}
#reader-tree-nodes button{display:block;width:100%;border:1px solid transparent;background:transparent;
 color:#b9c9c2;min-height:36px;padding:5px 7px;text-align:left;font-size:12px;line-height:1.5;overflow-wrap:anywhere}
#reader-tree-nodes button:hover{background:#283630}
#reader-tree-nodes button[aria-current]{background:#283e33;color:#e1f9e8;border-color:#496958}
#reader-tree-nodes button span{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
#branch-origin{display:grid;gap:6px;margin:14px 16px 0;padding:10px 12px;border-left:3px solid #7fc9a0;
 background:#23302c;border-radius:0 8px 8px 0;overflow-wrap:anywhere}
#branch-origin[hidden]{display:none}#branch-origin p{margin:0;color:#cadbd2;font-size:13px;line-height:1.6}
#branch-origin button,.reader-branch-button{justify-self:start;min-height:32px;padding:4px 8px;
 color:#ade2c3;background:#24342e;border:1px solid #496456;border-radius:6px;font-size:12px;line-height:1.4;cursor:pointer}
.reader-branch-button{display:block;margin-top:9px}
.reader-branch-button[data-quoted="true"]{background:#305442;color:#e4ffec;border-color:#7fc9a0}
.reader-quote-action{position:fixed;z-index:25;margin:0;padding:7px 11px;box-shadow:0 4px 16px #0006}
.reader-quote-action[hidden]{display:none}
.answer-copy{white-space:pre-wrap}
@media(min-width:1160px){
 body:not(.reader-wide) aside#side:has(#reader-tree[open]){width:clamp(550px,49vw,810px);flex-basis:clamp(550px,49vw,810px)}
 #study-workspace:has(#reader-tree[open]){display:grid;grid-template-columns:minmax(124px,22%) minmax(0,1fr);grid-template-rows:minmax(0,1fr)}
 #reader-tree[open]{display:flex;flex-direction:column;min-height:0;border-right:1px solid #354039;border-bottom:0}
 #reader-tree[open] #reader-tree-nodes{max-height:none;min-height:0;flex:1}
}
@media(max-width:760px){
 #reader-tree>summary,#reader-tree-nodes button{min-height:42px;box-sizing:border-box}
 #branch-origin{margin:9px 12px 0}.reader-branch-button,#branch-origin button{min-height:40px}
}
'''

JS = r'''
window.ReaderTree = (() => {
  const actions = new WeakMap();
  let selected = null;
  const element = (tag, text) => {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    return item;
  };
  const compact = text => text.trim().replace(/\s+/g, ' ');
  const quick = element('button', '追问所选内容');
  quick.type = 'button';
  quick.className = 'reader-branch-button reader-quote-action';
  quick.hidden = true;
  document.body.append(quick);
  quick.addEventListener('mousedown', event => event.preventDefault());
  quick.addEventListener('click', () => selected?.button.click());

  function placeQuoteAction(){
    const selection = window.getSelection();
    const rect = selected?.button.isConnected && selection?.rangeCount && selection.getRangeAt(0).getBoundingClientRect();
    const panel = selected?.button.closest('#explain-scroll')?.getBoundingClientRect();
    quick.hidden = !rect || !panel || rect.bottom < panel.top || rect.top > panel.bottom;
    if (quick.hidden) return;
    quick.style.left = Math.max(8, Math.min(rect.left, innerWidth - quick.offsetWidth - 8)) + 'px';
    quick.style.top = (rect.bottom + quick.offsetHeight + 10 < innerHeight
      ? rect.bottom + 6 : Math.max(8, rect.top - quick.offsetHeight - 6)) + 'px';
  }
  document.addEventListener('scroll', placeQuoteAction, true);
  window.addEventListener('resize', placeQuoteAction);

  document.addEventListener('selectionchange', () => {
    if (selected) delete selected.button.dataset.quoted;
    selected = null;
    quick.hidden = true;
    const selection = window.getSelection();
    const start = selection?.anchorNode;
    const text = (start?.nodeType === 1 ? start : start?.parentElement)?.closest('.branchable-text');
    const action = actions.get(text);
    if (!action || selection.isCollapsed || !text.contains(selection.focusNode)) return;
    const quote = compact(selection.toString()).slice(0, 600);
    if (!quote) return;
    selected = {...action, quote};
    action.button.dataset.quoted = 'true';
    placeQuoteAction();
  });

  function branchButton(host, text, label, onClick) {
    const button = element('button', label);
    button.type = 'button';
    button.className = 'reader-branch-button';
    text.classList.add('branchable-text');
    actions.set(text, {button});
    button.addEventListener('mousedown', event => {
      if (selected?.button === button) event.preventDefault();
    });
    button.addEventListener('click', () => {
      onClick(selected?.button === button ? selected.quote : '');
      window.getSelection()?.removeAllRanges();
    });
    host.append(button);
    return button;
  }

  function draw(rows, active, page, hasGuide, open) {
    const nav = document.getElementById('reader-tree-nodes');
    const scroll = nav.scrollTop;
    const root = element('ul');
    const nodes = new Map();
    const pageTid = 'page:p' + page;
    const savedWhole = rows.find(row => row.tid === pageTid || row.tid === 'guide:p' + page);
    const whole = savedWhole || {tid:pageTid};
    const entries = [whole, ...rows.filter(row => row !== savedWhole)];
    if (hasGuide || entries.some(row => row.branch?.kind === 'guide')) entries.unshift({tid:'@guide', title:'本页导读'});
    entries.forEach(row => {
      const item = element('li');
      const button = element('button');
      button.type = 'button';
      button.dataset.treeTid = row.tid;
      const title = row === whole ? '整页对话' : row.title || row.branch?.quote || row.branch?.label || '新的追问';
      button.append(element('span', title));
      button.title = row.title || title;
      if (row.tid === (active || whole.tid)) button.setAttribute('aria-current', 'location');
      button.addEventListener('click', () => {
        if (!matchMedia('(min-width:1160px)').matches) document.getElementById('reader-tree').open = false;
        open(row.tid);
      });
      item.append(button);
      nodes.set(row.tid, item);
    });
    entries.forEach(row => {
      const parent = row.branch?.kind === 'guide' ? '@guide' : row.branch?.parent_tid;
      const item = nodes.get(row.tid);
      const ancestor = nodes.get(parent);
      if (ancestor && ancestor !== item && !item.contains(ancestor)) {
        let children = ancestor.querySelector(':scope > ul');
        if (!children) { children = element('ul'); ancestor.append(children); }
        children.append(item);
      } else root.append(item);
    });
    nav.replaceChildren(root);
    nav.scrollTop = scroll;
  }

  return {branchButton, draw};
})();
'''
