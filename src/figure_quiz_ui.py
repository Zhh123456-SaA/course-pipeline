import json

import ui


def esc(value):
    return ui.esc(value)


def link(url, label):
    return f'<a href="{esc(url)}">{esc(label)}</a>'


def render(model):
    navigation = ([link(model['home'], '返回题目列表')] if model['view'] != 'list' else [link('/_figure', '选择课件')])
    navigation.append(link(model['reader'], '查看课件原页'))
    view = model['view']
    payload = {key: model[key] for key in ('course', 'stem', 'source_sha')}
    if view == 'list':
        body = render_list(model)
        script = ''
    elif view == 'create':
        body = render_create(model)
        payload.update(pages=model['pages'], marks=model.get('marks', []))
        script = CREATE_JS
    elif view == 'play':
        body = render_play(model)
        payload.update({key: model[key] for key in ('id', 'mode', 'revision')})
        script = PLAY_JS
    else:
        raise ValueError(f'Unknown figure quiz view: {view}')
    if script:
        data = json.dumps(payload, ensure_ascii=True).replace('<', '\\u003c')
        body += f'<script type="application/json" id="fq-model">{data}</script>'
        body += f'<script>(() => {{\n{COMMON_JS}\n{script}\n}})();</script>'
    html = f'<article class="fq"><h1>原图识图</h1><nav class="fq-actions" aria-label="题目导航">{"".join(navigation)}</nav>{body}</article>'
    return ui.page('原图识图', 'courses', html, css=CSS)


def render_list(model):
    items = []
    for index, card in enumerate(model['cards'], 1):
        actions = [link(card['name_url'], '看图说名称'), link(card['locate_url'], '按名称找位置')]
        if card.get('export_url'):
            actions.append(link(card['export_url'], '下载 Anki 卡包'))
        items.append(f'<li class="fq-card"><h2>识图练习 {index} · {esc(card["pages_text"])}</h2><div class="fq-actions">{"".join(actions)}</div></li>')
    listing = f'<ul class="fq-list">{"".join(items)}</ul>' if items else '<p>本章还没有识图题。</p>'
    return f'<div class="fq-actions">{link(model["create_url"], "新建识图题")}</div>{listing}'


def render_create(model):
    options = ''.join(
        f'<option value="{esc(page["n"])}"{" selected" if page["n"] == model["initial_page"] else ""}>第 {esc(page["n"])} 页</option>'
        for page in model['pages']
    )
    return f'''
    <form id="fq-form" class="fq-stack">
      <h2>新建识图题</h2>
      <label>结构名称<input id="fq-label" maxlength="80" required></label>
      <label>可接受的别名（选填，每行一个）<textarea id="fq-aliases" rows="2"></textarea></label>
      {editor('name', '看图说名称', options, [('mask', '印刷名称')])}
      {editor('locate', '按名称找位置', options, [('target', '结构位置'), ('locate_mask', '要遮住的印刷名称（选填）')])}
      <div class="fq-actions"><button class="btn" type="submit" id="fq-submit">保存题目</button></div>
      <p id="fq-status" role="status"></p>
    </form>'''


def editor(key, title, options, regions):
    buttons = ''.join(
        f'<button type="button" data-region="{region}" aria-pressed="{str(index == 0).lower()}">{label}</button>'
        for index, (region, label) in enumerate(regions)
    )
    numbers = ''.join(
        f'<label>{label}<input type="number" min="0" max="1" step="any" inputmode="decimal" data-coordinate="{index}" id="fq-{key}-coord-{index}"></label>'
        for index, label in enumerate(('左边', '上边', '宽度', '高度'))
    )
    mirror = ''
    if key == 'locate':
        mirror = '''<label class="fq-check"><input type="checkbox" id="fq-mirror" checked>同页时沿用名称遮挡框</label>'''
    return f'''
    <section class="fq-card fq-stack" id="fq-editor-{key}" aria-labelledby="fq-title-{key}">
      <h3 id="fq-title-{key}">{title}</h3>
      <label>原图页码<select id="fq-{key}-page">{options}</select></label>
      <div class="fq-actions" aria-label="编辑区域">{buttons}</div>
      {mirror}
      <p id="fq-{key}-help">在图上拖出矩形，或依次点选两个对角。</p>
      <div class="fq-image" id="fq-{key}-stage" data-test="{key}-board" aria-describedby="fq-{key}-help">
        <img id="fq-{key}-image" alt="用于框选的讲义原图" draggable="false">
        <div class="fq-overlay" aria-hidden="true"></div>
      </div>
      <details><summary>手动输入框的位置</summary><div class="fq-coordinates">{numbers}</div></details>
      <div class="fq-actions">
        <button type="button" data-clear>清除当前框</button>
        <label>本页原图标记<select id="fq-{key}-mark"><option value="">选择已有标记</option></select></label>
        <button type="button" data-use-mark disabled>使用标记</button>
      </div>
      <p role="status" data-editor-status></p>
    </section>'''


def render_play(model):
    locate = model['mode'] == 'locate'
    picture = f'<img id="fq-play-image" src="{esc(model["image_url"])}" alt="识图题讲义图片" draggable="false">'
    if locate:
        answer = '''<p id="fq-point-help">点选结构位置。用键盘时，先聚焦图片，再用方向键移动定位点，按 Enter 选定。</p>
          <details><summary>手动输入位置</summary>
          <div class="fq-coordinates fq-point-inputs">
            <label>横向<input id="fq-point-x" type="number" min="0" max="1" step="any" inputmode="decimal"></label>
            <label>纵向<input id="fq-point-y" type="number" min="0" max="1" step="any" inputmode="decimal"></label>
          </div>
          </details><p id="fq-point-status" role="status"></p>'''
        picture = f'''<div class="fq-image fq-play-stage" id="fq-point-stage" data-test="locate-image" tabindex="0" role="group" aria-label="结构定位图" aria-describedby="fq-point-help">
          {picture}<span id="fq-pin" class="fq-pin" aria-hidden="true" hidden></span></div>'''
    else:
        answer = '<label>结构名称<input id="fq-answer" name="answer" autocomplete="off" required></label>'
        picture = f'<div class="fq-image">{picture}</div>'
    result = model.get('result')
    feedback = ''
    if result is not None:
        verdict = '回答正确' if result['correct'] else '回答有误'
        feedback_image = ''
        if result.get('feedback_url'):
            feedback_image = f'<div class="fq-image"><img src="{esc(result["feedback_url"])}" alt="带答案标注的讲义原图"></div>'
            if locate:
                feedback_image += '<p>圆点是你选的位置，绿框是题目要求的位置。</p>'
        feedback = f'''<section id="fq-feedback" class="fq-card fq-stack" aria-labelledby="fq-feedback-title">
          <h2 id="fq-feedback-title">{verdict}</h2>
          <p>你的答案　{esc(result['answer'])}</p><p>正确名称　{esc(result['label'])}</p>
          {feedback_image}
        </section>'''
    history = ''
    if model.get('history') and (locate or result is not None):
        rows = []
        for index, entry in enumerate(model['history']):
            title = '首次回答' if index == 0 else f'第 {index} 次修正'
            verdict = '正确' if entry['correct'] else '有误'
            rows.append(f'<li>{title}：{esc(entry["answer"])}（{verdict}）</li>')
        history = '<section><h2>答题记录</h2><ol>' + ''.join(rows) + '</ol></section>'
    actions = [link(model['other_url'], '改练看图说名称' if locate else '改练按名称找位置')]
    if model.get('export_url') and (locate or result is not None):
        actions.append(link(model['export_url'], '下载 Anki 卡包'))
    prompt = model['prompt'] if locate else '观察原图，填写被遮住的结构名称。'
    submit = '重新作答' if result is not None else '提交答案'
    return f'''
    <div class="fq-actions">{"".join(actions)}</div>
    {feedback}
    <form id="fq-form" class="fq-stack">
      <h2>{esc(prompt)}</h2>
      {picture}
      {answer}
      <div class="fq-actions"><button class="btn" type="submit" id="fq-submit">{submit}</button></div>
      <p id="fq-status" role="status"></p>
    </form>
    {history}'''


COMMON_JS = r'''
const model = JSON.parse(document.getElementById('fq-model').textContent);
const form = document.getElementById('fq-form');
const submit = document.getElementById('fq-submit');
const status = document.getElementById('fq-status');
const clamp = value => Math.max(0, Math.min(1, value));
function point(event, image) {
    if (!image.complete || !image.naturalWidth) return null;
    const bounds = image.getBoundingClientRect();
    if (!bounds.width || !bounds.height) return null;
    return [clamp((event.clientX - bounds.left) / bounds.width),
            clamp((event.clientY - bounds.top) / bounds.height)];
}
function submitWith(build) {
    let pending = false;
    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (pending) return;
        status.textContent = '';
        try {
            const body = build();
            pending = true;
            submit.disabled = true;
            form.setAttribute('aria-busy', 'true');
            status.textContent = '正在提交…';
            const response = await fetch('/api/figure-quiz', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({course: model.course, stem: model.stem,
                                      source_sha: model.source_sha, ...body})
            });
            const result = await response.json().catch(() => null);
            if (!response.ok || !result?.ok || typeof result.url !== 'string' || !result.url) {
                throw new Error(result?.msg || '提交失败，请重试。');
            }
            const destination = new URL(result.url, location.href);
            if (destination.origin !== location.origin || !['http:', 'https:'].includes(destination.protocol)) {
                throw new Error('服务器返回的页面地址无效。');
            }
            status.textContent = '提交成功，正在打开页面…';
            location.assign(destination.href);
        } catch (error) {
            status.textContent = error instanceof TypeError ? '提交失败，请检查连接后重试。' : error.message;
            pending = false;
            submit.disabled = false;
            form.removeAttribute('aria-busy');
        }
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted) {
            pending = false;
            submit.disabled = false;
            form.removeAttribute('aria-busy');
            status.textContent = '';
        }
    });
}
'''


CREATE_JS = r'''
const mirror = document.getElementById('fq-mirror');
const editors = [];
function validRect(rect) {
    return Array.isArray(rect) && rect.length === 4 &&
        rect.every(value => Number.isFinite(value) && value >= 0 && value <= 1) &&
        rect[2] > 0 && rect[3] > 0 && rect[0] + rect[2] <= 1 && rect[1] + rect[3] <= 1;
}
function round(value) {
    return Number(value.toFixed(6));
}
function corners(a, b) {
    const left = round(Math.min(a[0], b[0]));
    const top = round(Math.min(a[1], b[1]));
    return [left, top, round(round(Math.max(a[0], b[0])) - left),
            round(round(Math.max(a[1], b[1])) - top)];
}
function renderBoxes() {
    for (const editor of editors) editor.draw();
}
function makeEditor(key) {
    const root = document.getElementById(`fq-editor-${key}`);
    const page = root.querySelector(`#fq-${key}-page`);
    const image = root.querySelector('img');
    const stage = root.querySelector('.fq-image');
    const overlay = root.querySelector('.fq-overlay');
    const inputs = [...root.querySelectorAll('[data-coordinate]')];
    const regions = [...root.querySelectorAll('[data-region]')];
    const marks = root.querySelector(`#fq-${key}-mark`);
    const useMark = root.querySelector('[data-use-mark]');
    const message = root.querySelector('[data-editor-status]');
    const saved = new Map();
    let active = regions[0].dataset.region;
    let anchor = null;
    let drag = null;
    const pageNumber = () => page.value === '' ? NaN : Number(page.value);
    const boxKey = region => `${page.value}/${region}`;
    const entry = region => saved.get(boxKey(region));
    const rect = region => {
        const values = entry(region);
        if (!values || values.some(value => value === '')) return null;
        const parsed = values.map(Number);
        return validRect(parsed) ? parsed : null;
    };
    function syncInputs() {
        const values = entry(active) || [];
        inputs.forEach((input, index) => { input.value = values[index] ?? ''; });
    }
    function addBox(values, style, label) {
        const [x, y, w, h] = values;
        const box = document.createElement('span');
        box.className = `fq-box ${style}`;
        Object.assign(box.style, {left: `${x * 100}%`, top: `${y * 100}%`,
                                  width: `${w * 100}%`, height: `${h * 100}%`});
        if (label) box.textContent = label;
        overlay.append(box);
    }
    function draw() {
        overlay.replaceChildren();
        if (!image.complete || !image.naturalWidth) return;
        for (const button of regions) {
            const region = button.dataset.region;
            const values = rect(region);
            if (values) addBox(values, region === active ? 'fq-current' : '', button.textContent);
        }
        if (key === 'locate' && !rect('locate_mask') && mirror.checked &&
            editors[0].pageNumber() === pageNumber()) {
            const copied = editors[0].rect('mask');
            if (copied) addBox(copied, 'fq-mirror', '沿用名称遮挡框');
        }
        if (drag?.moved) addBox(corners(drag.start, drag.end), 'fq-current', '');
        else if (anchor) {
            const pin = document.createElement('span');
            pin.className = 'fq-pin';
            pin.style.left = `${anchor[0] * 100}%`;
            pin.style.top = `${anchor[1] * 100}%`;
            overlay.append(pin);
        }
    }
    function setRect(values) {
        saved.set(boxKey(active), values.map(String));
        syncInputs();
        anchor = null;
        message.textContent = '框选已更新。';
        renderBoxes();
    }
    function loadPage() {
        anchor = null;
        drag = null;
        syncInputs();
        const source = model.pages.find(item => item.n === pageNumber());
        message.textContent = source ? '' : '没有可用的讲义图片。';
        if (source) image.src = source.url;
        else image.removeAttribute('src');
        marks.replaceChildren(new Option('选择已有标记', ''));
        model.marks.forEach((mark, index) => {
            if (mark.page === pageNumber() && validRect(mark.rect)) {
                marks.add(new Option(`标记 ${marks.options.length}`, String(index)));
            }
        });
        useMark.disabled = true;
        renderBoxes();
    }
    page.addEventListener('change', loadPage);
    image.addEventListener('load', renderBoxes);
    image.addEventListener('error', () => {
        message.textContent = '原图加载失败。';
        renderBoxes();
    });
    for (const button of regions) {
        button.addEventListener('click', () => {
            active = button.dataset.region;
            anchor = null;
            drag = null;
            regions.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
            syncInputs();
            message.textContent = '';
            renderBoxes();
        });
    }
    inputs.forEach(input => input.addEventListener('input', () => {
        saved.set(boxKey(active), inputs.map(field => field.value));
        anchor = null;
        message.textContent = rect(active) ? '框选已更新。' : '请填写位于图内且宽高大于零的矩形。';
        renderBoxes();
    }));
    root.querySelector('[data-clear]').addEventListener('click', () => {
        saved.delete(boxKey(active));
        anchor = null;
        drag = null;
        syncInputs();
        message.textContent = '已清除当前框。';
        renderBoxes();
    });
    marks.addEventListener('change', () => { useMark.disabled = marks.value === ''; });
    useMark.addEventListener('click', () => {
        if (marks.value !== '') setRect(model.marks[Number(marks.value)].rect);
    });
    stage.addEventListener('pointerdown', event => {
        if (!event.isPrimary || event.button !== 0) return;
        const start = point(event, image);
        if (!start) return;
        drag = {id: event.pointerId, start, end: start, x: event.clientX, y: event.clientY, moved: false};
        stage.setPointerCapture(event.pointerId);
    });
    stage.addEventListener('pointermove', event => {
        if (drag?.id !== event.pointerId) return;
        const end = point(event, image);
        if (!end) return;
        drag.end = end;
        drag.moved ||= Math.hypot(event.clientX - drag.x, event.clientY - drag.y) >= 6;
        if (drag.moved) draw();
    });
    stage.addEventListener('pointerup', event => {
        if (drag?.id !== event.pointerId) return;
        const gesture = drag;
        drag = null;
        const end = point(event, image);
        if (!end) {
            draw();
            return;
        }
        const moved = gesture.moved || Math.hypot(event.clientX - gesture.x, event.clientY - gesture.y) >= 6;
        const start = moved ? gesture.start : anchor;
        if (start) {
            const values = corners(start, end);
            if (validRect(values)) {
                setRect(values);
                return;
            }
            message.textContent = '请选取横向和纵向均有间距的两个对角。';
        } else {
            anchor = end;
            message.textContent = '已选第一个角，请点选另一角。';
        }
        draw();
    });
    for (const eventName of ['pointercancel', 'lostpointercapture']) {
        stage.addEventListener(eventName, event => {
            if (drag?.id === event.pointerId) {
                drag = null;
                draw();
            }
        });
    }
    return {pageNumber, loadPage, draw, rect, entry};
}
const naming = makeEditor('name');
const locator = makeEditor('locate');
editors.push(naming, locator);
editors.forEach(editor => editor.loadPage());
mirror.addEventListener('change', renderBoxes);
submitWith(() => {
    const label = document.getElementById('fq-label').value.trim();
    const aliases = document.getElementById('fq-aliases').value.split(/\r?\n/).map(text => text.trim()).filter(Boolean);
    const mask = naming.rect('mask');
    const target = locator.rect('target');
    const namePage = naming.pageNumber();
    const locatePage = locator.pageNumber();
    if (!label) throw new Error('请填写答案名称。');
    if (!Number.isInteger(namePage) || !Number.isInteger(locatePage)) throw new Error('请选择两张题图的页码。');
    if (!mask) throw new Error('请在名称题原图上框出印刷名称。');
    if (!target) throw new Error('请在定位题原图上框出结构位置。');
    const explicitMask = locator.rect('locate_mask');
    if (!explicitMask && locator.entry('locate_mask')?.some(value => value !== '')) {
        throw new Error('请补全定位题的名称遮挡框，或清除该框。');
    }
    const locateMask = explicitMask || (mirror.checked && namePage === locatePage ? mask : null);
    return {op: 'create', label, name_page: namePage, locate_page: locatePage, mask, target,
            ...(aliases.length ? {aliases: [...new Set(aliases)]} : {}),
            ...(locateMask ? {locate_mask: locateMask} : {})};
});
'''


PLAY_JS = r'''
let readPoint;
if (model.mode === 'locate') {
    const stage = document.getElementById('fq-point-stage');
    const image = document.getElementById('fq-play-image');
    const pin = document.getElementById('fq-pin');
    const message = document.getElementById('fq-point-status');
    const inputs = ['x', 'y'].map(axis => document.getElementById(`fq-point-${axis}`));
    let cursor = null;
    readPoint = () => {
        if (inputs.some(input => input.value === '' || !input.validity.valid)) return null;
        return inputs.map(input => input.valueAsNumber);
    };
    function draw(position) {
        pin.hidden = !position;
        if (!position) return;
        pin.style.left = `${position[0] * 100}%`;
        pin.style.top = `${position[1] * 100}%`;
    }
    function choose(position) {
        inputs.forEach((input, index) => { input.value = Number(position[index].toFixed(6)); });
        cursor = null;
        draw(readPoint());
        message.textContent = '已选定位置，可以提交答案。';
    }
    stage.addEventListener('click', event => {
        const position = point(event, image);
        if (position) choose(position);
    });
    stage.addEventListener('keydown', event => {
        const directions = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
        const direction = directions[event.key];
        if (!direction && event.key !== 'Enter') return;
        event.preventDefault();
        if (!image.complete || !image.naturalWidth) return;
        const position = cursor || readPoint() || [0.5, 0.5];
        if (event.key === 'Enter') {
            choose(position);
        } else {
            const step = event.shiftKey ? 0.05 : 0.01;
            cursor = position.map((value, index) => clamp(value + direction[index] * step));
            draw(cursor);
            message.textContent = `横向 ${Math.round(cursor[0] * 100)}%，纵向 ${Math.round(cursor[1] * 100)}%。按 Enter 选定。`;
        }
    });
    stage.addEventListener('blur', () => {
        if (cursor) {
            cursor = null;
            const selected = readPoint();
            draw(selected);
            message.textContent = selected ? '已保留选定的位置。' : '请选择一个位置。';
        }
    });
    inputs.forEach(input => input.addEventListener('input', () => {
        cursor = null;
        const position = readPoint();
        draw(position);
        message.textContent = position ? '已选定位置，可以提交答案。' : '';
    }));
    draw(readPoint());
}
const quizImage = document.getElementById('fq-play-image');
if (!quizImage.complete || !quizImage.naturalWidth) {
    submit.disabled = true;
    status.textContent = '正在载入题图…';
    quizImage.addEventListener('load', () => { submit.disabled = false; status.textContent = ''; }, {once:true});
}
quizImage.addEventListener('error', () => {
    submit.disabled = true;
    status.textContent = '题图加载失败，请刷新重试。';
});
submitWith(() => {
    const answer = model.mode === 'locate' ? readPoint() : document.getElementById('fq-answer').value.trim();
    if (!answer) throw new Error(model.mode === 'locate' ? '请选择一个位置。' : '请填写结构名称。');
    return {op: 'answer', id: model.id, mode: model.mode, revision: model.revision, answer};
});
'''


CSS = '''
.fq { width: 100%; max-width: 60rem; margin-inline: auto; padding: 1rem; overflow-wrap: anywhere; }
.fq, .fq * { box-sizing: border-box; }
.fq h1, .fq h2, .fq h3, .fq p { margin: 0; }
.fq > * + *, .fq-stack > * + * { margin-top: 1rem; }
.fq-card { background: var(--card); border: 1px solid var(--line, #aaa); border-radius: .65rem; padding: 1rem; min-width: 0; }
.fq-list { display: grid; gap: .75rem; padding: 0; list-style: none; }
.fq-list h2 { margin-bottom: .5rem; }
.fq-actions { display: flex; flex-wrap: wrap; align-items: end; gap: .5rem .85rem; }
.fq-actions > * { max-width: 100%; }
.fq-actions a { display: inline-flex; align-items: center; min-height: 44px; }
.fq label { display: grid; gap: .25rem; min-width: 0; }
.fq .fq-check { display: flex; align-items: center; min-height: 44px; gap: .5rem; }
.fq-check input { width: 1.25rem; height: 1.25rem; }
.fq button, .fq input:not([type=checkbox]), .fq select, .fq textarea { min-height: 44px; max-width: 100%; font: inherit; }
.fq input:not([type=checkbox]), .fq select, .fq textarea { width: 100%; min-width: 0; }
.fq textarea { resize: vertical; }
.fq button[aria-pressed=true] { outline: 2px solid currentColor; outline-offset: -3px; }
.fq :focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }
.fq-coordinates { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .5rem; }
.fq-point-inputs { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.fq .fq-image { position: relative; width: fit-content; max-width: 100%; margin-inline: auto; padding: 0; border: 0; }
.fq .fq-image img { display: block; width: auto; height: auto; max-width: 100%; max-height: 65vh; padding: 0; border: 0; margin: 0; border-radius: 0; }
@media (min-width: 900px) { .fq #fq-play-image { max-height: 43vh; } }
.fq [data-test$="-board"] { touch-action: none; cursor: crosshair; user-select: none; }
.fq .fq-play-stage { cursor: crosshair; touch-action: manipulation; }
.fq-overlay { pointer-events: none; position: absolute; inset: 0; overflow: hidden; }
.fq-box { position: absolute; border: 2px dashed #075baf; background: #187af430; color: #fff; font-size: .75rem; text-shadow: 0 0 3px #000, 0 1px 2px #000; overflow: hidden; }
.fq-box.fq-current { border: 2px solid #007b4b; background: #00a66a30; }
.fq-box.fq-mirror { border-color: #8736ac; background: #8736ac30; }
.fq-pin { position: absolute; width: 14px; height: 14px; border-radius: 50%; background: #b51933; border: 2px solid #fff; box-shadow: 0 0 0 1px #772033; transform: translate(-50%, -50%); pointer-events: none; }
.fq [role=status] { color: var(--dim, inherit); }
.fq [role=status]:empty { margin: 0; }
@media (max-width: 32rem) {
  .fq { padding: .75rem; }
  .fq-coordinates { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .fq-card { padding: .75rem; }
}
'''
