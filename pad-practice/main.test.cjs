"use strict";
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const crypto = require('node:crypto').webcrypto;

function setup(status = 'persisted') {
  const calls = [], files = new Map();
  const view = { file: { path: 'book/page.excalidraw.md' },
    getViewType: () => 'excalidraw',
    excalidrawAPI: { getSceneElements: () => [{ id: 'ink', version: 7, type: 'freedraw' }] },
    saveWithOutcome: async () => { calls.push('save'); return { status, requestedRevision: 7, acknowledgedRevision: 7, currentRevision: 7 }; },
    getScene: () => ({ elements: [{ id: 'new ink' }] }),
    png: async scene => { assert.equal(scene.elements[0].id, 'new ink'); calls.push('export'); return new Blob(['latest png']); }
  };
  const obsidian = { Plugin: class {}, Modal: class {}, Notice: class {}, requestUrl: async data => { calls.push(data); return { status: 200, json: { ok: true } }; } };
  const box = { module: { exports: {} }, require: () => obsidian, crypto, Blob,
    TextEncoder, Uint8Array, ArrayBuffer, btoa: data => Buffer.from(data, 'binary').toString('base64'),
    atob: data => Buffer.from(data, 'base64').toString('binary') };
  vm.runInNewContext(fs.readFileSync(__dirname + '/main.js', 'utf8'), box);
  const p = new box.module.exports();
  p.app = { workspace: { activeLeaf: { view } }, plugins: { plugins: {} }, vault: {
    read: async () => { calls.push('read'); return 'saved latest ink'; },
    getAbstractFileByPath: path => files.get(path),
    createFolder: async path => files.set(path, { path, children: [] }),
    create: async (path, raw) => { files.set(path, { path, raw }); },
    createBinary: async (path, raw) => { files.set(path, { path, raw }); }
  } };
  p.data = { token: 'a'.repeat(64), pages: {}, pending: {}, results: {}, latest: {} };
  p.polling = new Set();
  p.saveData = async () => {};
  return { p, view, calls, files };
}

test('a snapshot saves and exports the live scene instead of reading a stale autoexport', async () => {
  const { p, view, calls, files } = setup();
  const snapshot = await p.capture(view);
  assert.deepEqual(calls, ['save', 'export', 'read']);
  assert.equal(snapshot.original, 'saved latest ink');
  assert.equal(Buffer.from(snapshot.answer, 'base64').toString(), 'latest png');
  assert.equal(files.size, 0);
});

test('an unacknowledged save never exports or uploads', async () => {
  const { p, view, calls } = setup('skipped');
  await assert.rejects(p.capture(view), /保存/);
  assert.deepEqual(calls, ['save']);
});

test('new strokes during export are detected instead of submitting mismatched originals', async () => {
  const { p, view } = setup();
  view.png = async () => { view.excalidrawAPI.getSceneElements = () => [{ id: 'ink', version: 8 }]; return new Blob(['png']); };
  await assert.rejects(p.capture(view), /笔迹/);
});

test('switching pages while saving never pairs a new page with old ink', async () => {
  const { p, view } = setup();
  view.saveWithOutcome = async () => { view.file.path = 'other.md'; return { status: 'persisted' }; };
  await assert.rejects(p.capture(view));
});

test('local snapshots are immutable and duplicate submission is byte idempotent', async () => {
  const { p, view, files } = setup();
  const snapshot = await p.capture(view);
  const a = await p.keepSnapshot(snapshot), b = await p.keepSnapshot(snapshot);
  assert.equal(a, b); assert.equal(files.size, 3);
  assert.ok([...files.keys()].some(x => x.endsWith('.png')));
  assert.ok([...files.keys()].some(x => x.endsWith('.excalidraw.md')));
});

test('requests only use the USB loopback and the installed pairing token', async () => {
  const { p, calls } = setup();
  await p.request('/api/practice-job?course=x&id=y');
  const request = calls.at(-1);
  assert.equal(request.url, 'http://127.0.0.1:8021/api/practice-job?course=x&id=y');
  assert.equal(request.headers.Authorization, 'Bearer ' + 'a'.repeat(64));
  assert.equal(request.throw, false);
});

test('feedback for another page cannot appear on the current page', () => {
  const { p } = setup();
  p.paint = () => assert.fail('must not paint a different page');
  p.show({ state: 'done', result: {} }, 'other.excalidraw.md');
});

test('a delayed older response cannot replace feedback for a newer submission of the same page', async () => {
  const { p, view } = setup(), file = view.file.path;
  p.data.latest[file] = 'newer';
  p.data.results[file] = { id: 'newer', at: '2026-10-26T00:00:00Z' };
  p.request = async () => ({ job: { id: 'older', course: 'physics', state: 'done', at: '2026-10-26T00:00:00Z' } });
  let kept = false; p.keepFeedback = async () => { kept = true; };
  p.paint = () => assert.fail('old result must not be shown');
  await p.watch({ id: 'older', course: 'physics' }, file);
  assert.equal(p.data.results[file].id, 'newer'); assert.equal(kept, true);
});

test('failed capture cannot upload or leave the submit action locked', async () => {
  const { p, calls } = setup('failed');
  p.context = async () => ({ course: 'physics', question: 'Solve 2x=4' }); p.paint = () => {};
  p.request = async () => assert.fail('failed save must not upload');
  await p.submit(); assert.equal(p.sending, false); assert.deepEqual(calls, ['save']);
});

test('a question number alone cannot stand in for the original question', () => {
  const { p } = setup();
  assert.equal(p.questionReady({ title: 'Question 5', question: ' ', source: {} }), false);
  assert.equal(p.questionReady({ source: { file: 'set.pdf', page: 2 } }), true);
  assert.equal(p.questionReady({ source: { file: 'set.pdf', page: true } }), false);
  assert.equal(p.questionReady({ question: 'Solve 2x=4' }), true);
  assert.equal(p.questionReady({ questionImage: 'question.png' }), true);
});

test('an unbound page opens question settings without exporting or uploading', async () => {
  const { p } = setup(); let prompted = false;
  p.context = async () => ({ course: 'physics', title: 'Question 5' }); p.paint = () => {};
  p.settings = async () => { prompted = true; };
  p.capture = async () => assert.fail('must bind question before capturing');
  p.request = async () => assert.fail('must not send an unbound answer');
  await p.submit(); assert.equal(prompted, true); assert.equal(p.sending, false);
});

test('a PDF question page is sent with its source page without opening settings', async () => {
  const { p, view } = setup(); let sent;
  const source = { file: 'attachments/set.pdf', page: 3 };
  p.context = async () => ({ course: 'physics', title: 'Question 5', question: '', source });
  p.paint = () => {}; p.show = () => {}; p.watch = () => {};
  p.settings = async () => assert.fail('PDF original is already bound');
  p.keepSnapshot = async () => 'snapshot';
  p.request = async (path, data) => { sent = data; return { job: { id: 'job', course: 'physics' } }; };
  await p.submit();
  assert.deepEqual(sent.source, source); assert.equal(sent.page_file, view.file.path);
  assert.equal(Buffer.from(sent.answer, 'base64').toString(), 'latest png');
});

test('input-only mode uploads a bound calculation and never fetches or paints feedback', async () => {
  const { p } = setup(); let sent;
  p.data.inputOnly = true; p.setUploadStatus = () => {};
  p.context = async () => ({ course: 'physics', title: '0911-1', question: '',
    source: { file: 'set.pdf', page: 1 }, question_id: 'calc-123', worksheet_sha256: 'b'.repeat(64) });
  p.keepSnapshot = async () => 'snapshot';
  p.request = async (path, body) => { sent = body; return { job: { id: 'job', course: 'physics', state: 'running' } }; };
  p.show = () => assert.fail('no feedback on Pad'); p.watch = () => assert.fail('no feedback polling on Pad');
  await p.submit();
  assert.equal(sent.question_id, 'calc-123'); assert.equal(sent.worksheet_sha256, 'b'.repeat(64));
  assert.equal(sent.retry, true, 'a manual upload may retry a previously failed review; no background retry');
  assert.equal(Object.keys(p.data.pending).length, 0);
  assert.equal(p.data.uploaded[p.active().file.path].id, 'job');
});

test('input-only mode rejects legacy unregistered pages without opening configuration on Pad', async () => {
  const { p } = setup(); p.data.inputOnly = true; p.setUploadStatus = () => {};
  p.context = async () => ({ course: 'physics', question: 'old conceptual question' });
  p.settings = async () => assert.fail('all setup stays on desktop');
  p.capture = async () => assert.fail('unbound calculation must not upload');
  await p.submit(); assert.equal(p.sending, false);
});

test('a late upload response cannot mark another calculation page as uploaded', async () => {
  const { p, view } = setup(); const statuses = [];
  p.data.inputOnly = true; p.setUploadStatus = value => statuses.push(value);
  p.context = async () => ({ course: 'physics', question_id: 'calc-123', source: { file: 'set.pdf', page: 1 } });
  p.keepSnapshot = async () => 'snapshot';
  p.request = async () => {
    p.active = () => ({ file: { path: 'other-calculation.excalidraw.md' } });
    return { job: { id: 'old-page-job', course: 'physics', state: 'running' } };
  };
  await p.submit();
  p.show({ state: 'running' }, view.file.path);
  assert.equal(statuses.includes('已上传'), false);
  assert.equal(p.data.uploaded[view.file.path].id, 'old-page-job');
  assert.equal(p.data.uploaded['other-calculation.excalidraw.md'], undefined);
});

test('input-only mode never renders answer or explanatory text in a feedback panel', () => {
  const { p } = setup(); p.data.inputOnly = true;
  const shown = []; p.setUploadStatus = value => shown.push(value);
  p.panel = { replaceChildren: () => assert.fail('no explanatory panel on Pad') };
  p.paint('the full solution', false, { state: 'done', result: { summary: 'answer' } });
  assert.equal(shown.includes('the full solution'), false);
});

test('a blank calculation sheet cannot spend quota by treating the printed question as an answer', async () => {
  const { p, view } = setup(); p.data.inputOnly = true; const statuses = [];
  p.setUploadStatus = value => statuses.push(value);
  p.context = async () => ({ course: 'physics', question_id: 'calc-123', source: { file: 'set.pdf', page: 1 } });
  view.excalidrawAPI.getSceneElements = () => [{ id: 'pad-paper-sheet', type: 'rectangle', locked: true }, { id: 'pdf', type: 'image', locked: true }];
  p.capture = async () => assert.fail('empty sheet must not be exported');
  p.request = async () => assert.fail('empty sheet must not call model');
  await p.submit(); assert.equal(statuses.at(-1), '未作答');
});
