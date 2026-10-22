// Execute the shipped teaching script without browser/network/model dependencies.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const script = fs.readFileSync(process.argv[2], 'utf8');

function exercise({ reduced = false, speech = false, voices = [] } = {}) {
  function element(text = '') {
    return { textContent: text, hidden: false, disabled: false, attrs: {}, events: {},
      addEventListener(name, callback) { this.events[name] = callback; },
      setAttribute(name, value) { this.attrs[name] = value; },
      getAttribute(name) { return this.attrs[name]; },
      click() { if (!this.disabled && this.events.click) this.events.click(); },
    };
  }
  const ids = Object.fromEntries(['teaching', 'teach-controls', 'teach-counter', 'teach-fallback',
    'teach-feedback', 'teach-speak', 'teach-silence', 'teach-voice-status'].map(id => [id, element()]));
  ids['teach-controls'].hidden = true;
  const frames = [element('first diagram'), element('second diagram'), element('third diagram')];
  const actions = Object.fromEntries(['prev', 'next', 'play'].map(key => [key, element()]));
  const choices = [element('option A'), element('option B')];
  choices.forEach((choice, i) => {
    choice.attrs['data-teach-choice'] = String(i);
    ids['teach-explain-' + i] = element('explanation ' + i);
  });
  const root = ids.teaching;
  root.querySelector = selector => actions[selector.match(/"(.*?)"/)[1]];
  root.querySelectorAll = selector => selector === '.teach-frame' ? frames : choices;
  const document = { hidden: false, events: {}, getElementById: id => ids[id],
    querySelectorAll: () => {
      const collapsed = element('hidden reasoning should not be read');
      collapsed.closest = () => ({open:false});
      return [element('section one'), element('paragraph one'), collapsed];
    },
    addEventListener(name, callback) { this.events[name] = callback; },
  };
  const intervals = new Map();
  const window = { events: {}, matchMedia: () => ({ matches: reduced }),
    setInterval(callback) { intervals.set(1, callback); return 1; },
    clearInterval(id) { intervals.delete(id); },
    addEventListener(name, callback) { this.events[name] = callback; },
  };
  const spoken = [];
  let cancelled = 0;
  if (speech) {
    window.SpeechSynthesisUtterance = function(text) { this.text = text; };
    window.speechSynthesis = { getVoices: () => voices,
      cancel() { cancelled++; }, speak(utterance) { spoken.push(utterance); },
    };
  }
  vm.runInNewContext(script, { window, document,
    fetch() { throw new Error('Teaching must work without network/model calls'); },
  });
  assert.equal(ids['teach-controls'].hidden, false);
  assert.deepEqual(frames.map(f => f.hidden), [false, true, true]);
  assert.equal(actions.prev.disabled, true);
  actions.next.click();
  assert.deepEqual(frames.map(f => f.hidden), [true, false, true]);
  assert.equal(ids['teach-counter'].textContent, '2 / 3');
  actions.prev.click();
  assert.deepEqual(frames.map(f => f.hidden), [false, true, true]);
  choices[1].click();
  assert.equal(ids['teach-feedback'].textContent, 'explanation 1');
  assert.equal(choices[1].attrs['aria-pressed'], 'true');
  choices[0].click();
  assert.equal(ids['teach-feedback'].textContent, 'explanation 0');
  assert.equal(choices[1].attrs['aria-pressed'], 'false');

  if (reduced) {
    assert.equal(actions.play.disabled, true);
    assert.equal(intervals.size, 0);
    actions.next.click(); // manual controls remain available
    assert.equal(ids['teach-counter'].textContent, '2 / 3');
  } else {
    actions.play.click();
    assert.equal(intervals.size, 1);
    intervals.get(1)();
    assert.equal(ids['teach-counter'].textContent, '2 / 3');
    actions.play.click();
    assert.equal(intervals.size, 0); // explicit stop
    actions.play.click();
    intervals.get(1)();
    assert.equal(ids['teach-counter'].textContent, '3 / 3');
    assert.equal(intervals.size, 0); // automatically stop at last frame
    actions.play.click();
    assert.equal(ids['teach-counter'].textContent, '1 / 3');
    document.hidden = true;
    document.events.visibilitychange();
    assert.equal(intervals.size, 0); // stop when hidden
  }
  if (!speech) {
    assert.equal(ids['teach-speak'].disabled, true);
    assert.match(ids['teach-voice-status'].textContent, /不支持朗读/);
  } else {
    ids['teach-speak'].click();
    const local = voices.find(v => v.localService && /^zh/i.test(v.lang));
    if (!local) {
      assert.equal(spoken.length, 0);
      assert.match(ids['teach-voice-status'].textContent, /暂无可用中文语音/);
    } else {
      assert.equal(spoken.length, 1);
      assert.equal(spoken[0].voice, local);
      assert.equal(ids['teach-silence'].hidden, false);
      spoken[0].onend();
      assert.equal(spoken.length, 2); // paragraph by paragraph
      spoken[1].onend();
      assert.match(ids['teach-voice-status'].textContent, /朗读结束/);
      ids['teach-speak'].click();
      const cancelledUtterance = spoken.at(-1);
      ids['teach-silence'].click();
      assert.equal(ids['teach-silence'].hidden, true);
      assert.ok(cancelled > 0);
      cancelledUtterance.onerror(); // browser cancellation is not a synthesis failure
      assert.equal(ids['teach-voice-status'].textContent, '已停止朗读。');
      const spokenBeforeStaleEnd = spoken.length;
      cancelledUtterance.onend();
      assert.equal(spoken.length, spokenBeforeStaleEnd);
      ids['teach-speak'].click();
      spoken.at(-1).onerror();
      assert.match(ids['teach-voice-status'].textContent, /未能完成/);
    }
  }
  window.events.pagehide();
  assert.equal(intervals.size, 0);
}

exercise();
exercise({ reduced: true });
exercise({ speech: true });
exercise({ speech: true, voices: [{ lang: 'zh-CN', localService: false }] });
exercise({ speech: true, voices: [
  { lang: 'en-US', localService: true }, { lang: 'zh-CN', localService: false },
  { lang: 'zh-CN', localService: true },
] });
console.log('PASS actual JS: navigation, play/stop, feedback, offline, reduced motion, voice fallback');
