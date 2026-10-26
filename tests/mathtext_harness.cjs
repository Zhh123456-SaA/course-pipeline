const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

class Node {
  constructor(type, name = '', value = '') {
    this.nodeType = type; this.tagName = name.toUpperCase(); this.nodeValue = value;
    this.childNodes = []; this.parentNode = null; this.className = ''; this.attrs = {};
  }
  get parentElement() { return this.parentNode && this.parentNode.nodeType === 1 ? this.parentNode : null; }
  get textContent() { return this.nodeType === 3 ? this.nodeValue : this.childNodes.map(x => x.textContent).join(''); }
  set textContent(text) {
    this.childNodes.forEach(x => { x.parentNode = null; });
    this.childNodes = [];
    this.appendChild(new Node(3, '', String(text)));
  }
  appendChild(child) {
    if (child.nodeType === 11) {
      child.childNodes.slice().forEach(x => this.appendChild(x));
      child.childNodes = []; return child;
    }
    child.parentNode = this; this.childNodes.push(child); return child;
  }
  replaceChild(child, old) {
    const index = this.childNodes.indexOf(old);
    const added = child.nodeType === 11 ? child.childNodes.slice() : [child];
    added.forEach(x => { x.parentNode = this; });
    this.childNodes.splice(index, 1, ...added); old.parentNode = null;
    if (child.nodeType === 11) child.childNodes = [];
  }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  matches(selector) {
    if (selector.startsWith('.')) return this.className.split(/\s+/).includes(selector.slice(1));
    if (selector.startsWith('#')) return this.attrs.id === selector.slice(1);
    if (selector.startsWith('[')) return Object.hasOwn(this.attrs, selector.slice(1, -1));
    return this.tagName.toLowerCase() === selector;
  }
  closest(selectors) {
    for (let node = this; node; node = node.parentElement) {
      if (selectors.split(',').some(selector => {
        const parts = selector.trim().split(' ');
        return node.matches(parts.at(-1)) && (parts.length === 1 ||
          (node.parentElement && node.parentElement.closest(parts.slice(0, -1).join(' '))));
      })) return node;
    }
    return null;
  }
}

async function main() {
  const body = new Node(1, 'body');
  function textBox(cls, text, parent = body, tag = 'div') {
    const box = new Node(1, tag); box.className = cls; box.textContent = text; parent.appendChild(box); return box;
  }
  const screenshotFormula = 'r² = r⃗·r⃗，2r dr = 2r⃗·dr⃗；|dr⃗| 不等于 dr';
  const old = textBox('turn ai', screenshotFormula + '\nθ⃗，x̂，v̄，ȧ，ẍ，𝑟⃗，ℓ⃗，u⃖');
  const original = old.textContent;
  const code = textBox('', 'r⃗', old, 'code');
  const typing = textBox('', 'r⃗', old, 'textarea');
  const raw = textBox('', 'v⃗', old); raw.setAttribute('data-no-math', '');
  const outside = textBox('', 'r⃗');
  const language = textBox('turn me', 'näive café é / 中文正常 / 价格 ¥20 / 😀');
  const languageBefore = language.textContent;
  const attack = textBox('ta', '<img src=x onerror=alert(1)> r⃗ <script>bad()</script>');
  const attackBefore = attack.textContent;
  const thread = textBox('thread', '');
  const summary = textBox('a', 'F⃗·dr⃗', thread);
  let observer, observers = 0;
  const document = { body, readyState: 'complete',
    addEventListener() {},
    createElement: tag => new Node(1, tag),
    createTextNode: text => new Node(3, '', text),
    createDocumentFragment: () => new Node(11),
    createTreeWalker(root) {
      const nodes = [];
      function visit(node) { node.childNodes.forEach(x => { if (x.nodeType === 3) nodes.push(x); else visit(x); }); }
      visit(root); let i = 0; return { nextNode: () => nodes[i++] || null };
    },
  };
  const window = { MutationObserver: class {
    constructor(callback) { this.callback = callback; observer = this; observers++; }
    observe() {}
  } };
  const context = vm.createContext({ document, window, Promise });
  const js = fs.readFileSync(process.argv[2], 'utf8');
  vm.runInContext(js, context);
  const all = root => [root, ...root.childNodes.flatMap(all)];
  const accents = root => all(root).filter(x => x.className === 'math-accent');
  assert.equal(old.textContent, original + 'r⃗r⃗v⃗');
  assert.equal(accents(old).length, 13);
  assert.ok(accents(old).every(x => x.attrs.role === 'math' && x.attrs['aria-label']));
  assert.equal(code.textContent, 'r⃗'); assert.equal(accents(code).length, 0);
  assert.equal(accents(typing).length, 0); assert.equal(accents(raw).length, 0);
  assert.equal(accents(outside).length, 0);
  assert.equal(accents(language).length, 0); assert.equal(language.textContent, languageBefore);
  assert.equal(attack.textContent, attackBefore);
  assert.ok(all(attack).every(x => x.tagName !== 'IMG' && x.tagName !== 'SCRIPT'));
  assert.equal(accents(summary).length, 2);
  const firstCount = accents(body).length;
  window.MathText.render(body); window.MathText.render(body);
  assert.equal(accents(body).length, firstCount);

  const dynamic = textBox('turn ai', 'F⃗ = ma⃗');
  observer.callback([{type: 'childList', addedNodes: [dynamic]}]);
  await Promise.resolve();
  assert.equal(accents(dynamic).length, 2);
  const waiting = textBox('turn ai', '…');
  const waitingText = waiting.childNodes[0];
  waitingText.nodeValue = 'r⃗·dr⃗ = r dr';
  observer.callback([{type: 'characterData', target: waitingText}]);
  await Promise.resolve();
  assert.equal(accents(waiting).length, 2);
  assert.equal(waiting.textContent, 'r⃗·dr⃗ = r dr');
  observer.callback([{type: 'childList', addedNodes: dynamic.childNodes}]);
  await Promise.resolve();
  assert.equal(accents(dynamic).length, 2);
  vm.runInContext(js, context);
  assert.equal(observers, 1);
  console.log('PASS actual math script: vectors/accents, raw text, history/live, excluded code, injection, idempotence');
}

main().catch(error => { console.error(error); process.exit(1); });
