# -*- coding: utf-8 -*-
"""错题本的界面 —— 总表页 `/_m/<课程>` + 课页/单元页里的那个区块。

判据：`../../.ai-memory/mistakes-req.md` Q7（本轮界面）。账本层在 `src/mistakes.py`，
**这一层只读账本、不写账本**（写走 `/api/mistake`，与页面同一套接口）。

三条硬约束：

1. **他手写的东西一律不当 HTML**：整页**服务端渲染**，每个字段过 `_esc`；
   页面上那点 JS 只做「收集字段 → POST → 刷新」，**一次 innerHTML 都没有**
   （本项目为此返工过：字符串拼 HTML 一遇到 `<` 就出事）。
2. **账本是唯一真相源**：保存成功后**整页 reload**，不做乐观更新 ——
   看到的一定是账本里那一份，省掉一整类「页面和账本不一致」的 bug。
3. 筛选是**链接 + 服务端过滤**（`?f=due`），不是为了省一次刷新而前端藏 DOM：
   关掉 JS 也能用，而且"哪几条到期"永远由服务端按同一条规则算（不会漂）。
"""
from __future__ import annotations

import json
import os
import urllib.parse

import mistakes
import ui

#: 筛选口径（键 → 标题）。**只写这一处**，页面与判据都用它。
FILTERS: list[dict] = [
    {"k": "", "t": "全部"},
    {"k": "wait", "t": "待确认"},
    {"k": "pending", "t": "待补"},
    {"k": "due", "t": "到期"},
    {"k": "done", "t": "已做对"},
]

#: 复做结果三键（页面按钮上的字）
RESULT_BUTTONS = [("solo_ok", "独立做对"), ("fixed_ok", "订正后做对"),
                  ("fail", "还是没做对")]


def page_url(course: str) -> str:
    """这门课错题本的地址。**course 为空 = 全库那一本**（跨课程聚合，评估 §05 P0）。

    两处各拼一遍必然漂，所以地址只在这里生成（页内链接、课页区块都用它）。
    """
    c = str(course or "")
    return "/_m/" + urllib.parse.quote(c) if c else "/_m"


def course_of(rec: dict) -> str:
    """一条错题属于哪门课 —— 从节 id 的前缀取（形状 <课程>:<讲>:<部分>:<课型>）。

    手工新建的那条没有课程前缀（lesson = @manual），返回空串。
    """
    les = str(rec.get("lesson") or "")
    if les and les != mistakes.MANUAL_LESSON and ":" in les:
        return les.split(":", 1)[0]
    return ""


def _esc(s) -> str:
    return (str(s if s is not None else "").replace("&", "&amp;")
            .replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def _json(s) -> str:
    return json.dumps(str(s or ""), ensure_ascii=False).replace("</", "<\\/")


def _match(r: dict, f: str) -> bool:
    """这一条在不在某个筛选里（口径**只写这一处**）。"""
    if f == "wait":
        return r.get("state") == "待确认"
    if f == "pending":
        return bool(r.get("pending"))
    if f == "due":
        return bool(r.get("due"))
    if f == "done":
        return r.get("mastery") == "已复做做对"
    return True


_CSS = """
/* 错题页自己的样式。**颜色一律走 ui.py 的令牌**（全站唯一一份 :root），
   这里再写死一遍颜色就是"两个子系统像两个产品"的老毛病（评估 §03 P1-2）。 */
.wrap{max-width:880px}
h2{display:block;font-size:14px;color:var(--dim);font-weight:600;margin:26px 0 10px;
  letter-spacing:.06em}
.sub{color:var(--dim);font-size:13px;margin:0 0 16px}
.pill.wait{background:var(--warn2);color:var(--warn)}
.pill.todo{background:var(--bg);color:var(--dim)}
.pill.fixed,.pill.done{background:var(--acc2);color:var(--acc)}
.pill.due{background:var(--bad2);color:var(--bad)}
.mk{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:13px 15px;margin:10px 0;box-shadow:var(--shadow)}
.mk .stem{font-size:15.5px;font-weight:600;display:block;margin-bottom:4px;
  word-break:break-word}
.mk .meta{color:var(--soft);font-size:12.5px;margin:2px 0 8px;word-break:break-word}
.checks{list-style:none;margin:6px 0 8px;padding:0;font-size:13px}
.checks li{margin:2px 0;color:var(--dim)}
.checks li.bad{color:var(--bad)}
.checks li.unknown{color:var(--soft)}
.checks .r{display:inline-block;min-width:66px;color:var(--soft)}
details{margin-top:6px}
summary{cursor:pointer;color:var(--acc);font-size:13.5px;padding:6px 0}
form.mf{display:grid;gap:8px;margin:10px 0 4px}
label{display:block;font-size:12.5px;color:var(--dim);margin-bottom:2px}
input[type=text],textarea,select,input[type=date]{width:100%;background:var(--bg);
  color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:8px 10px;
  font:14px/1.5 inherit}
textarea{min-height:64px;resize:vertical}
button{background:var(--acc);color:#fff;border:0;border-radius:9px;padding:9px 16px;
  font-size:14px;cursor:pointer;min-height:40px}
button:hover{background:var(--acc-dark)}
button.ghost{background:transparent;border:1px solid var(--line);color:var(--fg)}
button.ghost:hover{border-color:var(--acc);color:var(--acc);background:transparent}
button.danger{background:var(--bad2);color:var(--bad);
  border:1px solid var(--bad)}
button.danger:hover{background:var(--bad);color:#fff}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:4px}
.msg{color:var(--acc);font-size:13px;margin-left:6px}
.newbox{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:14px 16px}
.small{color:var(--soft);font-size:12px}
@media(max-width:620px){.grid2{grid-template-columns:1fr}}
"""

#: 页面上**唯一**那段 JS：把表单收成 JSON 发给接口，成功就整页刷新。
#: 刻意不往 DOM 里写任何东西 —— 渲染全在服务端，这里就无从"把他的字当 HTML"。
_JS = """
(function(){
  var COURSE = window.__MCOURSE__ || "";
  function collect(f){
    var out = {course: COURSE};
    var els = f.querySelectorAll("[name]");
    for (var i = 0; i < els.length; i++){
      var el = els[i];
      if (el.type === "checkbox") out[el.name] = el.checked;
      else out[el.name] = el.value;
    }
    return out;
  }
  document.addEventListener("submit", function(e){
    var f = e.target;
    if (!f || !f.classList || !f.classList.contains("mf")) return;
    e.preventDefault();
    var msg = f.querySelector(".msg");
    var isDel = f.dataset.del === "1";
    var body = isDel
      ? {course: COURSE, id: f.querySelector("[name=id]").value}
      : collect(f);
    if (msg) msg.textContent = "…";
    fetch(isDel ? "/api/mistake-del" : "/api/mistake", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function(r){ return r.json(); }).then(function(j){
      if (j && j.ok){
        if (msg) msg.textContent = "已保存";
        setTimeout(function(){ location.reload(); }, 250);
      } else if (msg){
        msg.textContent = "没保存成：" + ((j && j.msg) || "服务没应");
      }
    }).catch(function(){
      if (msg) msg.textContent = "没连上本地服务（用「启动学习库.bat」打开才行）";
    });
  });
})();
"""


def _pills(r: dict) -> str:
    s = str(r.get("state") or "")
    cls = {"待确认": "wait", "已订正": "fixed", "已复做做对": "done"}.get(s, "todo")
    out = [f'<span class="pill {cls}">{_esc(s)}</span>']
    if r.get("due"):
        out.append('<span class="pill due">⏰ 到期</span>')
    if r.get("sim"):
        out.append('<span class="pill">模拟</span>')
    return "".join(out)


def _checks_html(r: dict) -> str:
    """确定性检查的 ✓/✗/？ 清单（Q6）—— 与 ③ 对账层同一个写法。

    ✓ 只留一行（细节不重复印）；✗ 一定带上"缺什么"；**？照实标出来**（判不了就说判不了）。
    """
    marks = {"ok": "✓", "bad": "✗", "unknown": "？"}
    lis = []
    for it in r.get("checks") or []:
        st = str(it.get("status") or "")
        if st == "ok":
            tail = ""
        elif st == "bad":
            tail = str(it.get("note") or it.get("got") or "")
        else:
            tail = str(it.get("note") or "")
        lis.append(f'<li class="{_esc(st)}"><span class="r">{marks.get(st, "?")}'
                   f' {_esc(it.get("subject"))}</span>{_esc(tail)}</li>')
    return f'<ul class="checks">{"".join(lis)}</ul>'


def _where(r: dict) -> str:
    bits = []
    les = str(r.get("lesson") or "")
    if les and les != mistakes.MANUAL_LESSON:
        bits.append(les)
    if int(r.get("page") or 0):
        bits.append(f'第 {r["page"]} 页')
    if str(r.get("origin") or ""):
        bits.append("出处：" + str(r["origin"]))
    if str(r.get("at") or ""):
        bits.append("录入 " + str(r["at"]))
    if str(r.get("review_at") or ""):
        bits.append("复做 " + str(r["review_at"]))
    return " · ".join(bits)


def _field(name: str, label: str, value, kind: str = "text", extra: str = "") -> str:
    """一个字段。**值一律转义**（他写的题面/错因里什么字符都可能有）。"""
    v = _esc(value)
    if kind == "area":
        box = f'<textarea name="{name}" {extra}>{v}</textarea>'
    elif kind == "select":
        opts = "".join(
            f'<option value="{_esc(k)}"{" selected" if str(value or "") == k else ""}>'
            f'{_esc(k) or "（还没归类）"}</option>'
            for k in ("",) + mistakes.CAUSE_KINDS)
        box = f'<select name="{name}" {extra}>{opts}</select>'
    elif kind == "date":
        box = f'<input type="date" name="{name}" value="{v}" {extra}>'
    elif kind == "check":
        box = (f'<input type="checkbox" name="{name}" value="1"'
               f'{" checked" if value else ""} {extra}>')
    else:
        box = f'<input type="text" name="{name}" value="{v}" {extra}>'
    return f'<div><label>{_esc(label)}</label>{box}</div>'


def _editor(r: dict, i: int) -> str:
    """一条错题的展开编辑区（Q7「每条可展开编辑」+ 记一次复做）。"""
    mid = _esc(r.get("id"))
    fields = "".join([
        f'<input type="hidden" name="id" value="{mid}">',
        _field("stem", "题面", r.get("stem"), "area"),
        _field("origin", "出处（书上的题 / 真题几几年第几题）", r.get("origin")),
        _field("mine", "我的作答（原貌，别美化）", r.get("mine"), "area"),
        _field("step_wrong", "错步：具体错在哪一步", r.get("step_wrong")),
        '<div class="grid2">',
        _field("cause_kind", "错因归类", r.get("cause_kind"), "select"),
        _field("review_at", "复做日期（只是提醒，排期交给 Anki）",
               r.get("review_at"), "date"),
        "</div>",
        _field("cause", "错因（要看得出依据）", r.get("cause"), "area"),
        _field("fix", "订正：正确第一步 + 完整订正", r.get("fix"), "area"),
        _field("redo_stem", "再做一题（题面，可空）", r.get("redo_stem")),
        _field("redo_answer", "再做一题（答案，可空）", r.get("redo_answer"), "area"),
        '<div><label>这一条是模拟 / 演示（不计入真实掌握、卡片打「模拟」标签）</label>'
        f'<input type="checkbox" name="sim" value="1"'
        f'{" checked" if r.get("sim") else ""}></div>',
    ])
    log = r.get("review_log") or []
    log_html = " · ".join(
        f'{_esc(x.get("at"))} '
        f'{_esc(mistakes.RESULT_LABEL.get(x.get("result"), x.get("result")))}'
        for x in log) or "还没记过复做"
    # 三个复做结果**各一个表单**：每个表单自带隐藏的 review_result，点哪个发哪个。
    # （不用一个表单 + 三个提交按钮：那种要靠 `e.submitter` 才知道点的哪个，
    #   老浏览器上会静默丢掉"复做结果"，而这正是本子上最值钱的那一格。）
    results = "".join(
        f'<form class="mf"><input type="hidden" name="id" value="{mid}">'
        f'<input type="hidden" name="review_result" value="{k}">'
        f'<button type="submit" class="ghost">{_esc(t)}</button>'
        f'<span class="msg"></span></form>'
        for k, t in RESULT_BUTTONS)
    return f"""<details id="m{i}">
  <summary>展开编辑 / 记一次复做</summary>
  <form class="mf">
    {fields}
    <div class="row">
      <button type="submit">保存到账本</button>
      <span class="msg"></span>
    </div>
  </form>
  <div class="row" style="align-items:flex-start">
    <span class="hint">记一次复做（历史是日志，不会被覆盖）：</span>
    {results}
  </div>
  <div class="small">复做历史：{log_html}</div>
  <form class="mf" data-del="1">
    <input type="hidden" name="id" value="{mid}">
    <div class="row">
      <button type="submit" class="danger">删掉这一条</button>
      <span class="msg"></span>
      <span class="small">（删之前服务端会先备份账本）</span>
    </div>
  </form>
</details>"""


def _new_form() -> str:
    """手工新建（Q4）：书上的题 / 真题都能录；不选讲次就落到 `@manual`。"""
    return f"""<details class="newbox">
  <summary>＋ 手工新建一条（书上的题 / 真题里的）</summary>
  <form class="mf">
    {_field("stem", "题面（必填）", "", "area", "required")}
    {_field("origin", "出处（如：真题 2024 第 3 题）", "")}
    {_field("mine", "我的作答（原貌）", "", "area")}
    <div class="grid2">
      {_field("step_wrong", "错步：具体错在哪一步", "")}
      {_field("cause_kind", "错因归类", "", "select")}
    </div>
    {_field("cause", "错因（要看得出依据）", "", "area")}
    {_field("fix", "订正", "", "area")}
    {_field("redo_stem", "再做一题（可空）", "")}
    <div class="row"><button type="submit">建这一条</button>
      <span class="msg"></span></div>
  </form>
</details>"""


def _tabs(course: str, cur: str, rows: list[dict]) -> str:
    """四个筛选。**链接 + 服务端过滤**，关掉 JS 也能用（评估 §05 的验收判据）。"""
    out = []
    base = page_url(course)
    for f in FILTERS:
        n = sum(1 for r in rows if _match(r, f["k"]))
        label = f'{f["t"]} {n}'
        if f["k"] == cur:
            out.append(f'<span class="chip" aria-current="true">{_esc(label)}</span>')
        else:
            href = base + (f'?f={f["k"]}' if f["k"] else "")
            out.append(f'<a class="chip" href="{href}">{_esc(label)}</a>')
    return f'<div class="chips">{"".join(out)}</div>'


def _home_of(r: dict) -> str:
    """跨课程那一本里，每条要能**跳回它自己那门课的错题本**（否则读着读着就迷路）。"""
    c = course_of(r)
    if not c:
        return ""
    if str(r.get("lesson", "")).endswith(":aidd:pack"):
        import aidd_catalog
        uid = r["lesson"].split(":")[1]
        href = aidd_catalog.return_link(c, uid) + "#q-" + urllib.parse.quote(str(r["qid"]), safe="")
        return ' · <a href="%s">回到课程原题</a>' % _esc(href)
    return ' · 归属 <a href="%s">%s</a>' % (page_url(c), _esc(c))


def render_page(library_root: str, course: str, filt: str = "",
                engine_ok: bool | None = None,
                engine_why: str = "") -> str:
    """错题本页。**只读账本**。

    /_m/<课程> = 这门课的一本；**/_m（course 为空）= 全库那一本**
    （跨课程聚合，评估 §05 P0：「跨课程的错题需聚合 /api/mistakes 的服务端计数，
    不在前端发明到期算法」—— 这里走的就是同一个 mistakes.counts()）。

    界面壳（导航 / 配色 / 骨架）一律走 ui.page —— 见 src/ui.py 的说明。
    """
    cdir = os.path.join(library_root, str(course or ""))
    rows = mistakes.list_of(cdir)
    c = mistakes.counts(cdir)
    if filt not in [f["k"] for f in FILTERS if f["k"]]:
        filt = ""
    shown = [r for r in rows if _match(r, filt)]
    title = f"我的错题 · {course}" if course else "错题与复习"

    back = (f'<p><a href="/_c/{urllib.parse.quote(str(course))}">返回这门课</a></p>'
            if course else '')
    out = ['<div class="wrap">',
           f'<h1>{_esc(title)}</h1>', ui.section_nav("review"), back,
           f'<div class="card">共 <b>{c["n"]}</b> 条 · 待确认 {c["wait_confirm"]} · '
           f'待补 {c["pending"]} · 到期 {c["due"]} · 已复做做对 {c["mastered"]}</div>']

    if not rows:
        empty = '还没有错题。'
        out.append('<div class="empty">' + empty +
                   '① 在课里做自测题时点「❌ 不会」或「🤔 不确定」（自动进来，'
                   '题干从账本里的自测题取）；② 下面手工新建一条。</div>')
    else:
        out.append(_tabs(course, filt, rows))
        for i, r in enumerate(shown):
            out.append(f'<div class="mk"><span class="stem">'
                       f'{_esc(r.get("stem") or "（题干待补）")}</span>'
                       f'<div>{_pills(r)}</div>'
                       f'<div class="meta">{_esc(_where(r))}{_home_of(r)}</div>'
                       f'{_checks_html(r)}{_editor(r, i)}</div>')
        if not shown:
            out.append('<div class="empty">这个筛选下没有条目。'
                       f'换一个筛选，或者 <a href="{page_url(course)}">看全部</a>。</div>')

    out.append('<details class="fold"><summary>手工新建错题</summary>'
               + _new_form() + '</details>')
    out.append('<details class="fold"><summary>Anki 卡片复习</summary>'
               '<p>在 Anki 中复习已导出的卡片。可以导入课程 cards 目录中的 TSV 文件。</p></details>')
    out.append(f'<script>window.__MCOURSE__ = {_json(course)};</script>')
    out.append(f'<script>{_JS}</script>')
    out.append('</div>')
    return ui.page(title, "review", "".join(out), crumb=title,
                   review_count=c["pending"] + c["due"],
                   engine_ok=engine_ok, engine_why=engine_why)


def section_html(course: str, rows: list[dict]) -> str:
    """课页 / 单元页里的那个区块（Q7）：条数 + 到期数 + 进总表页的链接。

    没有条目就返回空串 —— 每个课页都挂一行「0 条」只是噪音。
    用 `class="goal"`：课页与单元页**都已经有**这个样式（不新增 CSS，免得两处漂）。
    """
    if not rows:
        return ""
    bits = [f"{len(rows)} 条"]
    due = sum(1 for r in rows if r.get("due"))
    wait = sum(1 for r in rows if r.get("state") == "待确认")
    if due:
        bits.append(f"<b>{due} 条到期</b>")
    if wait:
        bits.append(f"{wait} 条待确认")
    return ('<div class="goal">❌ <b>我的错题</b>：' + " · ".join(bits)
            + f' —— <a href="{page_url(course)}">去错题本改 / 记复做 →</a>'
            + '<div class="hint">这里只算本节那几条；整本书（含手工新建的）在错题本里。</div>'
            + '</div>')
