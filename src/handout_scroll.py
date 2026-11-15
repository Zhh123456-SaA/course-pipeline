"""Continuous vertical reader for PDF handouts with folded per-page answers."""

from __future__ import annotations

import re
from contextlib import closing
from pathlib import Path

import ui
from design_materials import PDF_LOCK

_esc = ui.esc

HEADER_RE = re.compile(r'^自\s*测\s*([0-9]+)$')
STOP_RE = re.compile(r'^知\s*识\s*点\s*串\s*讲$')
MATH_INLINE_RE = re.compile(r'(\\\(.*?\\\))', re.DOTALL)
MATH_CMD_RE = re.compile(r'\\(ensuremath|textsuperscript|textsubscript)\s*\{')
PAR_RE = re.compile(r'\\par(?![A-Za-z])')
MARK = '\x00'
PROSE_ESCAPES = (
    ('\\textbackslash{}', '\\'),
    ('\\textasciitilde{}', '~'),
    ('\\textasciicircum{}', '^'),
    ('\\%', '%'),
    ('\\&', '&'),
    ('\\_', '_'),
    ('\\{', '{'),
    ('\\}', '}'),
    ('\\$', '$'),
)
ANSWER_RE = re.compile(
    r'^\\Needspace\{[^}]*\}[ \t]*\r?\n'
    r'\\rubric\{回看第\s*([0-9]+)\s*题\}'
    r'(.*?)'
    r'(?=^\\Needspace\{|^\\end\{document\})',
    re.MULTILINE | re.DOTALL,
)

CSS = """
.handouts.handout-reader{max-width:1160px;margin:0 auto;padding:0 0 48px;color:var(--fg);line-height:1.6}
.handouts.handout-reader a{color:var(--acc);text-decoration:none}
.handouts.handout-reader a:hover{text-decoration:underline}
.handout-reader .handout-back{display:inline-block;min-height:44px;line-height:44px;font-weight:600}
.handout-reader .handout-subject{margin:0;color:var(--dim);font-size:13px}
.handout-reader h1{margin:2px 0 10px;font-size:22px;line-height:1.35}
.handout-reader .handout-actions{display:flex;flex-wrap:wrap;gap:18px;margin:0 0 14px}
.handout-reader .handout-actions a{min-height:44px;line-height:44px;font-weight:600}
.handout-reader .handout-toolbar{position:sticky;top:0;z-index:5;display:flex;flex-wrap:wrap;align-items:center;gap:10px;padding:8px 10px;margin:0 0 14px;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:var(--shadow-sm)}
.handout-reader .handout-counter{font-variant-numeric:tabular-nums;color:var(--dim);font-size:13px}
.handout-reader .handout-jump{display:flex;align-items:center;gap:6px;margin:0}
.handout-reader .handout-jump label{font-size:13px;color:var(--dim)}
.handout-reader .handout-jump input[type=number]{width:78px;min-height:44px;padding:0 8px;font-size:15px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg)}
.handout-reader .handout-jump button,.handout-reader .handout-step{display:inline-flex;align-items:center;justify-content:center;min-height:44px;min-width:44px;padding:0 12px;font-size:14px;font-weight:600;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--acc);cursor:pointer}
.handout-reader #handout-position{scroll-margin-top:96px}
.handout-reader .handout-sheet{display:grid;grid-template-columns:minmax(0,1fr) minmax(250px,320px);gap:20px;align-items:start;min-width:0;padding:20px 0 8px;margin:0 0 12px;border-top:1px solid var(--line);scroll-margin-top:96px}
.handout-reader .handout-sheet.is-blank{grid-template-columns:minmax(0,1fr)}
.handout-reader .handout-paper{margin:0;min-width:0}
.handout-reader .handout-paper img{display:block;width:100%;height:auto;border:1px solid var(--line);border-radius:6px;background:var(--card)}
.handout-reader .handout-answers{position:sticky;top:96px;display:flex;flex-direction:column;gap:10px;min-width:0}
.handout-reader .handout-answer{border:1px solid var(--line);border-radius:8px;background:var(--card);overflow-wrap:anywhere}
.handout-reader .handout-answer summary{min-height:44px;padding:10px;font-size:14px;font-weight:600;cursor:pointer}
.handout-reader .answer-close,.handout-reader details[open] .answer-open{display:none}
.handout-reader details[open] .answer-close{display:inline}
.handout-reader .handout-answer-text{padding:4px 10px 12px;font-size:15px;line-height:1.7;white-space:pre-wrap;overflow-wrap:anywhere}
.handout-reader .handout-answer-missing{padding:4px 10px 12px;margin:0;color:var(--dim);font-size:13px}
.handout-reader .handout-empty{color:var(--dim)}
@media (max-width:820px){
.handouts.handout-reader{padding:0 0 40px}
.handout-reader .handout-sheet{grid-template-columns:minmax(0,1fr)}
.handout-reader .handout-toolbar{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:8px}
.handout-reader .handout-counter{grid-column:1}
.handout-reader .handout-jump{grid-column:2 / 4}
.handout-reader [data-step="prev"]{grid-column:2}
.handout-reader [data-step="next"]{grid-column:3}
.handout-reader .handout-answers{position:static}
}
"""

SCRIPT = r"""
(function () {
  var reader = document.querySelector('.handout-reader');
  if (!reader) { return; }
  var sheets = [].slice.call(reader.querySelectorAll('.handout-sheet'));
  if (!sheets.length) { return; }
  var total = sheets.length;
  var form = reader.querySelector('.handout-jump');
  var input = document.getElementById('handout-page-number');
  var counter = reader.querySelector('.handout-counter');
  var prev = reader.querySelector('[data-step=\"prev\"]');
  var next = reader.querySelector('[data-step=\"next\"]');
  function href(page) {
    var url = new URL(window.location.href);
    ['subject', 'course', 'edition'].forEach(function (name) {
      var field = form && form.elements.namedItem(name);
      if (field) { url.searchParams.set(name, field.value); }
    });
    url.searchParams.set('page', String(page));
    url.hash = '#handout-page-' + page;
    return url.pathname + url.search + url.hash;
  }
  function toPage(page) {
    var target = sheets[page - 1];
    if (!target) { return; }
    target.scrollIntoView({ behavior: 'instant', block: 'start' });
  }
  function atScroll() {
    var found = 1;
    for (var i = 0; i < total; i++) {
      if (sheets[i].getBoundingClientRect().top - 120 <= 0) { found = i + 1; } else { break; }
    }
    return found;
  }
  function sync(page) {
    if (counter) { counter.textContent = '第 ' + page + ' / ' + total + ' 页'; }
    if (input && document.activeElement !== input) { input.value = String(page); }
    if (prev) { prev.setAttribute('href', href(Math.max(1, page - 1))); prev.setAttribute('data-target', String(Math.max(1, page - 1))); }
    if (next) { next.setAttribute('href', href(Math.min(total, page + 1))); next.setAttribute('data-target', String(Math.min(total, page + 1))); }
  }
  function go(page) {
    page = Math.max(1, Math.min(total, page));
    toPage(page);
    sync(page);
    try { history.replaceState(null, '', href(page)); } catch (error) { return; }
  }
  if (form) {
    form.addEventListener('submit', function (event) {
      var page = parseInt(input && input.value, 10);
      if (!page || page < 1) { return; }
      event.preventDefault();
      go(page);
    });
  }
  [prev, next].forEach(function (step) {
    if (!step) { return; }
    step.addEventListener('click', function (event) {
      var page = parseInt(step.getAttribute('data-target'), 10);
      if (!page) { return; }
      event.preventDefault();
      go(page);
    });
  });
  var ticking = false;
  function onScroll() {
    if (ticking) { return; }
    ticking = true;
    window.requestAnimationFrame(function () { ticking = false; sync(atScroll()); });
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll, { passive: true });
  window.addEventListener('hashchange', onScroll, { passive: true });
  var match = /^#handout-page-([0-9]+)$/.exec(window.location.hash);
  var start = match ? parseInt(match[1], 10) : (input ? parseInt(input.value, 10) : 1);
  if (start > 1) { window.requestAnimationFrame(function () { toPage(start); }); }
  sync(atScroll());
})();
"""


def _matching_brace(text, start):
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                return index
    return -1


def _protect_math_commands(text):
    out = []
    cursor = 0
    while True:
        match = MATH_CMD_RE.search(text, cursor)
        if not match:
            out.append(text[cursor:])
            return ''.join(out)
        out.append(text[cursor:match.start()])
        end = _matching_brace(text, match.end() - 1)
        if end < 0:
            out.append(text[match.start():])
            return ''.join(out)
        body = text[match.end():end]
        name = match.group(1)
        if name == 'ensuremath':
            out.append(MARK + body + MARK)
        elif name == 'textsuperscript':
            out.append(MARK + '{}^{' + body + '}' + MARK)
        else:
            out.append(MARK + '{}_{' + body + '}' + MARK)
        cursor = end + 1


def _decode_escapes(text):
    text = PAR_RE.sub('\n\n', text)
    for needle, value in PROSE_ESCAPES:
        text = text.replace(needle, value)
    return text


def _decode_tex(text):
    pieces = MATH_INLINE_RE.split(text)
    out = []
    for index, piece in enumerate(pieces):
        out.append(piece if index % 2 else _decode_escapes(_protect_math_commands(piece)))
    text = ''.join(out)
    while MARK in text:
        first = text.index(MARK)
        second = text.find(MARK, first + 1)
        if second < 0:
            text = text[:first] + text[first + 1:]
            break
        text = text[:first] + '\\(' + text[first + 1:second] + '\\)' + text[second + 1:]
    return text


def answers_from_tex(source):
    answers = {}
    for match in ANSWER_RE.finditer(source or ''):
        number = int(match.group(1))
        body = match.group(2).strip()
        if body.endswith('\\par'):
            body = body[:-4].rstrip()
        if number in answers or not body:
            continue
        answers[number] = _decode_tex(body)
    return answers


def pages_from_text(texts, sizes=None, answers=None, course=''):
    answers = answers or {}
    pages = []
    carry = None
    lecture = False
    for index, text in enumerate(texts):
        width, height = sizes[index] if sizes and index < len(sizes) else (0, 0)
        lines = [line.strip() for line in (text or '').splitlines()]
        content = [line for line in lines if line and line != course
                   and not ('学习库' in line and '错题与复习' in line)]
        if content and content[-1] == str(index+1):
            content.pop()
        stop_at = next((i for i, line in enumerate(content) if STOP_RE.match(line)), None)
        head = [] if lecture else content if stop_at is None else content[:stop_at]
        incoming = carry
        current = carry
        found = []
        first_header = None
        for position,line in enumerate(head):
            match = HEADER_RE.match(line)
            if not match:
                continue
            value = int(match.group(1))
            if first_header is None:
                first_header = position
            if value not in found:
                found.append(value)
            current = value
        if found:
            if incoming is not None and incoming not in found and first_header:
                found.insert(0, incoming)
        elif incoming is not None and head and not HEADER_RE.match(head[0]):
            found.append(incoming)
        lecture = lecture or stop_at is not None
        carry = None if lecture else current
        pages.append({
            'number': index + 1,
            'width': int(round(width or 0)),
            'height': int(round(height or 0)),
            'questions': [{'number': value, 'answer': answers.get(value, '')} for value in found],
        })
    return pages


def read_pages(directory, course=''):
    directory = Path(directory)
    try:
        answers = answers_from_tex((directory / 'handout.tex').read_text(encoding='utf-8', errors='replace'))
    except OSError:
        answers = {}
    import pypdfium2 as pdfium

    texts = []
    sizes = []
    with PDF_LOCK:
        document = pdfium.PdfDocument(str(directory / 'handout.pdf'))
        try:
            for index in range(len(document)):
                page = document[index]
                try:
                    width, height = page.get_size()
                    with closing(page.get_textpage()) as textpage:
                        texts.append(textpage.get_text_range())
                finally:
                    page.close()
                sizes.append((width, height))
        finally:
            document.close()
    return pages_from_text(texts, sizes, answers, course)


def _clamp(value, total):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 1
    return max(1, min(total, number))


def _toolbar(item, selected, total, link):
    prev = max(1, selected - 1)
    nxt = min(total, selected + 1)
    return (
        '<div class="handout-toolbar">'
        '<span class="handout-counter">第 %d / %d 页</span>'
        '<form class="handout-jump" action="#handout-position" method="get">'
        '<input type="hidden" name="subject" value="%s">'
        '<input type="hidden" name="course" value="%s">'
        '<input type="hidden" name="edition" value="%s">'
        '<label for="handout-page-number">页码</label>'
        '<input id="handout-page-number" name="page" type="number" inputmode="numeric"'
        ' min="1" max="%d" value="%d" required>'
        '<button type="submit">跳转</button></form>'
        '<a class="handout-step" data-step="prev" data-target="%d" href="%s" rel="prev">上一页</a>'
        '<a class="handout-step" data-step="next" data-target="%d" href="%s" rel="next">下一页</a>'
        '</div>'
    ) % (
        selected, total,
        _esc(item.get('subject') or ''), _esc(item.get('course') or ''), _esc(item.get('edition') or ''),
        total, selected,
        prev, _esc(link(item, page=prev) + '#handout-page-%d' % prev),
        nxt, _esc(link(item, page=nxt) + '#handout-page-%d' % nxt),
    )


def _sheet(item, page, number, link, anchor):
    width = int(page.get('width') or 0)
    height = int(page.get('height') or 0)
    size = ' width="%d" height="%d"' % (width, height) if width and height else ''
    alt = '%s复习讲义第 %d 页' % (item.get('course') or '', number)
    image = '<figure class="handout-paper"><img src="%s" alt="%s" loading="lazy"%s></figure>' % (
        _esc(link(item, asset='page', page=number)), _esc(alt), size)
    rows = []
    for question in page.get('questions') or []:
        label = _clamp(question.get('number'), 10 ** 6)
        answer = str(question.get('answer') or '').strip()
        body = ('<div class="handout-answer-text" data-math-text>%s</div>' % _esc(answer)) if answer \
            else '<p class="handout-answer-missing">答案未提供</p>'
        rows.append('<details class="handout-answer" data-question="%d"><summary>自测 %d · '
                    '<span class="answer-open">展开答案</span><span class="answer-close">收起答案</span>'
                    '</summary>%s</details>' % (label, label, body))
    aside = '<aside class="handout-answers" aria-label="本页对应答案">%s</aside>' % ''.join(rows) if rows else ''
    cls = 'handout-sheet' if rows else 'handout-sheet is-blank'
    return '%s<section class="%s" id="handout-page-%d" data-page="%d">%s%s</section>' % (
        anchor, cls, number, number, image, aside)


def render_body(item, selected, pages, link):
    course = str(item.get('course') or '')
    subject = str(item.get('subject') or '')
    total = max(1, len(pages))
    current = _clamp(selected, total)
    out = [
        '<div class="handouts handout-reader" data-total="%d">' % total,
        '<a class="handout-back" href="/_handouts">← 返回讲义</a>',
        '<p class="handout-subject">%s</p>' % _esc(subject),
        '<h1>%s</h1>' % _esc(course + '复习讲义'),
        '<div class="handout-actions"><a href="%s">打开 PDF</a><a href="%s" download>下载源稿</a></div>'
        % (_esc(link(item, asset='pdf')), _esc(link(item, asset='source'))),
        _toolbar(item, current, total, link),
    ]
    for page in pages:
        number = _clamp(page.get('number'), total)
        anchor = '<div id="handout-position" aria-hidden="true"></div>' if number == current else ''
        out.append(_sheet(item, page, number, link, anchor))
    if not pages:
        out.append('<p class="handout-empty">暂无讲义页面</p>')
    out.append('</div>')
    return ''.join(out)
