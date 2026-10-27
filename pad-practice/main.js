"use strict";
const { Plugin, Modal, Notice, requestUrl } = require('obsidian');
const LABELS = { issue: '发现问题', no_issue: '当前未发现明显问题', unclear: '看不清或条件不足' };
const ROOT = '刷题校对';
const element = (parent, tag, value, name) => {
  const node = parent.ownerDocument.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (name) node.className = name;
  parent.appendChild(node); return node;
};
const button = (parent, label, action) => {
  const node = element(parent, 'button', label); node.type = 'button';
  node.setAttribute('aria-label', label); node.addEventListener('click', action); return node;
};
const signature = view => JSON.stringify(view.excalidrawAPI.getSceneElements().map(x => [x.id, x.version, x.versionNonce, x.isDeleted]));
const encoded = buffer => {
  let binary = ''; const bytes = new Uint8Array(buffer);
  for (let offset = 0; offset < bytes.length; offset += 8192) binary += String.fromCharCode(...bytes.subarray(offset, offset + 8192));
  return btoa(binary);
};
const hash = async value => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value)))].map(x => x.toString(16).padStart(2, '0')).join('');

class QuestionModal extends Modal {
  constructor(plugin, view, initial) { super(plugin.app); Object.assign(this, { plugin, view, initial, file: view.file.path }); }
  onOpen() {
    const root = this.contentEl; root.empty(); root.classList.add('practice-question');
    element(root, 'h2', '这页要校对哪道题');
    const pdf = this.initial.source;
    element(root, 'p', pdf?.file && Number.isInteger(pdf.page)
      ? '已关联题集第 ' + pdf.page + ' 页。一页多题时，请在题号中注明当前要校对哪题。'
      : '先关联原题，再校对手写。导入 PDF 题页会自动关联；独立手写页可填原题或选择题图，保存后会记住。');
    const field = (label, value, tag = 'input') => {
      const node = element(element(root, 'label', label), tag); node.value = value || '';
      node.setAttribute('aria-label', label); return node;
    };
    const course = field('学科', this.initial.course), title = field('题号或名称', this.initial.title);
    const question = field('原题文字（没有 PDF 底稿或题图时必填）', this.initial.question, 'textarea'); question.rows = 4;
    const select = element(element(root, 'label', '题图'), 'select'); select.setAttribute('aria-label', '题图');
    const same = element(select, 'option', '不另选题图（PDF 底稿会自动关联）'); same.value = '';
    for (const file of this.app.vault.getFiles().filter(x => x.extension === 'png' && !x.path.startsWith(ROOT + '/')).slice(0, 300)) {
      const option = element(select, 'option', file.path); option.value = file.path;
    }
    select.value = this.initial.questionImage || '';
    button(root, '保存题目设置', () => {
      void this.plugin.guard(async () => {
        if (!course.value.trim() || !title.value.trim()) throw Error('请填写学科和题号');
        const values = { course: course.value.trim(), title: title.value.trim(), question: question.value.trim(), questionImage: select.value };
        if (!this.plugin.questionReady({ ...values, source: this.initial.source })) throw Error('请先填写原题文字或选择题图，题号本身不能代替原题');
        this.plugin.data.pages[this.file] = values;
        await this.plugin.persist(); this.close(); this.plugin.refresh(); new Notice('已记住，这页写完后点“校对”即可');
      });
    });
  }
  onClose() { this.contentEl.empty(); }
}

module.exports = class Practice extends Plugin {
  async onload() {
    this.data = { pages: {}, pending: {}, results: {}, latest: {}, uploaded: {}, inputOnly: true, ...await this.loadData() };
    this.polling = new Set(); this.sending = false; this.unloaded = false;
    this.addCommand({ id: 'review-page', name: this.data.inputOnly ? '上传当前作答' : '校对当前手写页（GPT 订阅）', callback: () => { void this.submit(); } });
    if (!this.data.inputOnly) this.addCommand({ id: 'question-settings', name: '设置当前页题目', callback: () => { void this.settings(); } });
    for (const event of ['active-leaf-change', 'file-open', 'layout-change']) {
      this.registerEvent(this.app.workspace.on(event, () => this.refresh()));
    }
    this.app.workspace.onLayoutReady(() => this.refresh());
    if (!this.data.inputOnly) for (const [file, row] of Object.entries(this.data.pending)) void this.watch(row, file);
    if (!this.data.inputOnly) this.registerInterval(setInterval(() => {
      const file = this.active()?.file.path, row = this.data.pending[file];
      if (row) void this.watch(row, file);
    }, 5000));
  }
  onunload() { this.unloaded = true; this.root?.remove(); this.modal?.close(); }
  active() { const view = this.app.workspace.activeLeaf?.view; return view?.getViewType?.() === 'excalidraw' ? view : null; }
  async guard(action) { try { return await action(); } catch (error) { new Notice(error.message, 9000); } }
  persist() { this.writes = (this.writes || Promise.resolve()).catch(() => {}).then(() => this.saveData(this.data)); return this.writes; }
  questionReady(meta) {
    if (this.data.inputOnly && !meta.question_id) return false;
    return !!(meta.question?.trim() || meta.questionImage ||
      (typeof meta.source?.file === 'string' && /\.pdf$/i.test(meta.source.file) && Number.isInteger(meta.source.page) && meta.source.page > 0));
  }
  async context(view) {
    const notebook = this.app.plugins.plugins['learning-pad-notebook'];
    const snapshot = (await notebook?.store.context(view.file.path))?.snapshot;
    const page = snapshot?.book.pages.find(x => x.file === view.file.path);
    return { course: snapshot?.book.subject || '刷题', title: page?.title || view.file.basename || '当前页',
      question: '', source: page?.source || {}, ...this.data.pages[view.file.path] };
  }
  async settings() {
    if (this.data.inputOnly) { this.setUploadStatus('未选题'); return; }
    await this.guard(async () => {
      const view = this.active(); if (!view) throw Error('请先打开一道题的手写页');
      this.modal?.close(); this.modal = new QuestionModal(this, view, await this.context(view)); this.modal.open();
    });
  }
  async capture(view) {
    if (!view?.file || !view.excalidrawAPI || typeof view.png !== 'function' || typeof view.getScene !== 'function') throw Error('请先打开加载完成的手写页');
    const path = view.file.path, before = signature(view);
    if (typeof view.saveWithOutcome !== 'function') throw Error('当前 Excalidraw 没有可验证的保存接口，请更新后再校对');
    const outcome = await view.saveWithOutcome();
    if (!['persisted', 'window-migration-persisted'].includes(outcome?.status) ||
        !Number.isInteger(outcome.acknowledgedRevision) || !Number.isInteger(outcome.currentRevision) ||
        outcome.acknowledgedRevision < outcome.currentRevision) throw Error('尚未确认保存，请停笔后再点校对');
    const blob = await view.png(view.getScene(), 'light', false);
    if (!blob || blob.size > 12 * 1024 * 1024) throw Error('当前页图太大，请将题目和作答分到单独一页');
    const original = await this.app.vault.read(view.file);
    if (view.file.path !== path || signature(view) !== before) throw Error('提交过程中笔迹或页面已改变，请停笔后再点一次校对');
    return { page_file: path, original, answer: encoded(await blob.arrayBuffer()) };
  }
  async keepSnapshot(snapshot) {
    const identity = await hash(snapshot.original + '\0' + snapshot.answer);
    if (!this.app.vault.getAbstractFileByPath(ROOT)) await this.app.vault.createFolder(ROOT);
    const prefix = ROOT + '/' + identity;
    if (!this.app.vault.getAbstractFileByPath(prefix + '.png')) {
      const binary = Uint8Array.from(atob(snapshot.answer), x => x.charCodeAt(0));
      await this.app.vault.createBinary(prefix + '.png', binary.buffer);
    }
    if (!this.app.vault.getAbstractFileByPath(prefix + '.excalidraw.md')) await this.app.vault.create(prefix + '.excalidraw.md', snapshot.original);
    return prefix;
  }
  async request(path, payload) {
    if (!/^[a-f0-9]{64}$/.test(this.data.token || '')) throw Error('请先在电脑启动“启动USB刷题”，完成一次连接');
    const port = Number.isInteger(this.data.port) && this.data.port >= 1024 && this.data.port <= 65535 ? this.data.port : 8021;
    let response;
    try {
      response = await requestUrl({ url: `http://127.0.0.1:${port}` + path, method: payload ? 'POST' : 'GET',
        headers: { Authorization: 'Bearer ' + this.data.token, 'Content-Type': 'application/json' },
        ...(payload ? { body: JSON.stringify(payload) } : {}), throw: false });
    } catch { throw Error('USB 未连接或电脑学习库未启动；手写原稿与提交快照已保留'); }
    if (!response.json?.ok) throw Error(response.json?.msg || '电脑未返回结果，请检查 USB 连接');
    return response.json;
  }
  async submit(retry = false) {
    if (this.sending) return;
    this.sending = true;
    let file;
    try {
      const view = this.active(); if (!view) throw Error('请先打开手写页');
      file = view.file.path;
      const meta = await this.context(view);
      if (view.file.path !== file) throw Error('提交前已切换页面，请回到题页重新点校对');
      if (!this.questionReady(meta)) {
        if (this.data.inputOnly) { this.setUploadStatus('未选题'); return; }
        this.paint('还未关联原题。请先在题目设置中关联题集或题图，再校对手写。');
        await this.settings(); return;
      }
      const elements = view.excalidrawAPI?.getSceneElements();
      if (this.data.inputOnly && Array.isArray(elements) && !elements.some(x => !x.isDeleted && !x.locked &&
          !String(x.id).startsWith('pad-paper-') && ['freedraw', 'text', 'line', 'arrow', 'rectangle', 'ellipse', 'diamond'].includes(x.type))) {
        this.setUploadStatus('未作答'); return;
      }
      this.paint('正在保存并提交…');
      const snapshot = await this.capture(view);
      await this.keepSnapshot(snapshot);
      const payload = { ...snapshot, course: meta.course, title: meta.title,
        question: meta.question, source: meta.source, retry: this.data.inputOnly || retry };
      if (meta.question_id) Object.assign(payload, { question_id: meta.question_id, worksheet_sha256: meta.worksheet_sha256 });
      if (meta.questionImage) {
        const question = this.app.vault.getAbstractFileByPath(meta.questionImage);
        if (!question) throw Error('绑定的题图已不存在，请打开“题目设置”重新选择');
        payload.question_image = encoded(await this.app.vault.readBinary(question));
        payload.source = { ...payload.source, question_image: meta.questionImage };
      }
      const { job } = await this.request('/api/practice-submit', payload);
      if (this.data.inputOnly) {
        (this.data.uploaded ||= {})[file] = { course: job.course, id: job.id };
        (this.data.latest ||= {})[file] = job.id;
        await this.persist();
        if (this.active()?.file.path === file) this.setUploadStatus('已上传');
        return;
      }
      this.data.pending[file] = { course: job.course, id: job.id };
      (this.data.latest ||= {})[file] = job.id;
      await this.persist(); this.show(job, file); void this.watch(job, file);
    } catch (error) {
      if (!file || this.active()?.file.path === file) this.paint(error.message, true);
      new Notice(this.data.inputOnly ? '上传未完成' : error.message, this.data.inputOnly ? 3000 : 9000);
    } finally { this.sending = false; }
  }
  async watch(row, file) {
    if (this.data.inputOnly) return;
    const key = row.course + ':' + row.id;
    if (this.polling.has(key) || this.unloaded) return;
    this.polling.add(key);
    try {
      for (let n = 0; n < 180 && !this.unloaded; n++) {
        const { job } = await this.request('/api/practice-job?course=' + encodeURIComponent(row.course) + '&id=' + row.id);
        if (['done', 'failed'].includes(job.state)) {
          const latest = this.data.pending[file];
          if ((this.data.latest?.[file] && this.data.latest[file] !== job.id) ||
              (latest && latest.id !== job.id) || (this.data.results[file]?.at > job.at)) {
            if (job.state === 'done') await this.keepFeedback(job);
            return;
          }
          this.data.results[file] = job;
          if (this.data.pending[file]?.id === job.id) delete this.data.pending[file];
          await this.persist();
          if (job.state === 'done') await this.keepFeedback(job);
          if (this.data.results[file]?.id === job.id) this.show(job, file);
          return;
        }
        this.show(job, file);
        await new Promise(resolve => setTimeout(resolve, 1500));
      }
    } catch (error) { if (this.active()?.file.path === file) this.paint(error.message, true); }
    finally { this.polling.delete(key); }
  }
  async keepFeedback(job) {
    const path = ROOT + '/结果-' + job.id + '.md';
    if (this.app.vault.getAbstractFileByPath(path)) return;
    if (!this.app.vault.getAbstractFileByPath(ROOT)) await this.app.vault.createFolder(ROOT);
    const r = job.result, quote = value => String(value || '').split('\n').map(x => '> ' + x).join('\n');
    let body = '# ' + job.title.replace(/[\r\n]/g, ' ') + '\n\n提交页：[[' + job.page_file + ']]\n\n' +
      'AI 校对建议，针对本次快照，不代表已掌握。\n\n## ' + LABELS[r.verdict] + '\n\n' + quote(r.summary) + '\n\n';
    for (const item of r.issues) body += quote(item.location + '：' + item.observed + '\n' + item.reason + '\n提示：' + item.hint) + '\n\n';
    body += quote(r.uncertainty) + '\n\n## 识别稿（待核对）\n\n' + quote(r.transcript) + '\n';
    await this.app.vault.create(path, body);
  }
  show(row, file) {
    if (this.active()?.file.path !== file) return;
    if (this.data.inputOnly) { this.setUploadStatus('已上传'); return; }
    if (row.state === 'running') return this.paint('正在用 GPT 校对…可以继续写，结果针对刚才提交的快照。');
    if (row.state === 'failed') return this.paint(row.error || '校对未完成，原稿已保存', true);
    this.paint(row.result?.summary || '', false, row);
  }
  paint(message, failed = false, row) {
    if (this.data.inputOnly) { this.setUploadStatus(failed ? '上传失败' : row ? '已上传' : '上传中…'); return; }
    if (!this.panel) return;
    this.panel.hidden = false; this.panel.replaceChildren();
    button(this.panel, '收起反馈', () => { this.panel.hidden = true; });
    element(this.panel, 'strong', row ? LABELS[row.result.verdict] : failed ? '未完成校对' : '校对进度');
    if (row) element(this.panel, 'p', '校对题目：' + row.title, 'practice-result-question');
    element(this.panel, 'p', message);
    if (row) {
      element(this.panel, 'small', '对应这次提交的快照；之后新写的内容尚未校对。AI 建议需核对。');
      for (const item of row.result.issues) {
        element(this.panel, 'h4', item.location + ' · ' + item.observed);
        element(this.panel, 'p', item.reason); element(this.panel, 'p', '提示：' + item.hint);
      }
      if (row.result.uncertainty) element(this.panel, 'p', row.result.uncertainty);
      const details = element(this.panel, 'details'); element(details, 'summary', '识别稿（待核对）');
      element(details, 'p', row.result.transcript);
    }
    if (failed) button(this.panel, '主动重试校对', () => { void this.submit(true); });
  }
  setUploadStatus(value) { if (this.uploadButton) this.uploadButton.textContent = value; }
  refresh() {
    const view = this.active();
    if (!view) { this.root?.remove(); this.root = null; return; }
    if (this.owner !== view || !this.root?.isConnected) {
      this.root?.remove(); this.owner = view;
      this.root = element(view.containerEl, 'div', undefined, 'practice-controls');
      const actions = element(this.root, 'div', undefined, 'practice-actions');
      this.uploadButton = button(actions, this.data.inputOnly ? '上传' : '校对', () => { void this.submit(); });
      if (!this.data.inputOnly) {
      button(actions, '题目设置', () => { void this.settings(); });
      button(actions, '上次反馈', () => {
        const row = this.data.results[view.file.path];
        if (row) this.show(row, view.file.path);
        else {
          const pending = this.data.pending[view.file.path];
          if (pending) void this.watch(pending, view.file.path);
          else new Notice('这页还没有提交校对');
        }
      });
      this.binding = button(this.root, '正在读取关联题目…', () => { void this.settings(); });
      this.binding.className = 'practice-binding';
      this.panel = element(this.root, 'section', undefined, 'practice-feedback'); this.panel.hidden = true;
      }
    }
    if (this.data.inputOnly) return;
    const label = this.binding, file = view.file.path;
    void this.context(view).then(meta => {
      if (!label.isConnected || this.owner !== view || view.file.path !== file) return;
      label.textContent = this.questionReady(meta) ? '当前题目：' + meta.title : '未关联原题 · 点此设置';
      label.title = label.textContent;
    }).catch(() => { if (label.isConnected) label.textContent = '题目关联待核对 · 点此设置'; });
  }
};
