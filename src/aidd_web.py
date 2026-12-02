"""Loopback-only native AIDD actions and the HTML panels on each unit."""
import ipaddress
import json
import secrets
from urllib.parse import urlsplit, quote
from pathlib import Path

import aidd_catalog as collection
import aidd_data as data
import aidd_lab as lab
import aidd_learn as learn
import aidd_review
import coursepack
import ui

SESSION = secrets.token_urlsafe(32)
ASSETS = Path(__file__).resolve().parent / "aidd_assets"


def get(handler, path):
    if path == collection.HUB:
        return handler._send(200, collection.hub(handler.library_root, SESSION).encode(), "text/html; charset=utf-8")
    types = {"workbench.js":"application/javascript", "group_review.js":"application/javascript",
             "workbench.css":"text/css"}
    name = path.rsplit("/", 1)[-1]
    if path == "/_aidd/assets/" + name and name in types:
        return handler._send(200, (ASSETS / name).read_bytes(), types[name] + "; charset=utf-8")
    handler._json({"ok":False}, 404)


def allowed(h):
    try:
        host = urlsplit("http://" + (h.headers.get("Host") or ""))
        port = h.server.server_address[1]
        return (ipaddress.ip_address(h.client_address[0]).is_loopback and
                host.hostname in {"localhost","127.0.0.1","::1"} and host.port==port and
                h.headers.get("Origin")=="http://"+host.netloc and
                h.headers.get("Sec-Fetch-Site", "same-origin")=="same-origin" and
                h.headers.get_content_type()=="application/json" and
                secrets.compare_digest(h.headers.get("X-AIDD-Session",""), SESSION))
    except (ValueError, TypeError):
        return False


def post(h, path):
    if not allowed(h):
        return h._json({"ok":False,"msg":"请从本机学习库页面操作"}, 403)
    try:
        size = int(h.headers.get("Content-Length") or 0)
        if not 0 < size <= 3 * 1024 * 1024:
            return h._json({"ok":False,"msg":"请求大小超出范围"}, 413)
        payload = json.loads(h.rfile.read(size))
        if not isinstance(payload, dict):
            raise ValueError("需要有效的请求")
        lib = h.library_root
        name = path.removeprefix("/api/aidd/")
        if name == "install":
            answer = collection.install(lib)
        elif name in {"rows","upload","history"}:
            lab.unit_key(lib, payload)
            if name == "rows":
                answer = data.rows_page(lib, payload)
            elif name == "upload":
                answer = data.upload(lib, payload)
            else:
                rec = data.state(lib)["runs"].get(str(payload.get("id")))
                if not rec:
                    raise ValueError("找不到这次运行")
                answer = {"ok":True,"id":payload["id"],"run":rec}
        else:
            actions = {"state":lab.panel_state, "draft":lab.save_draft, "run":lab.run,
                       "write-code":lab.generate_code, "learning":learn.snapshot,
                       "note":learn.save_note,"ask":learn.ask, "export":learn.export,
                       "review": aidd_review.save}
            if name not in actions:
                return h._json({"ok":False},404)
            answer = actions[name](lib, payload)
        return h._json(answer)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        return h._json({"ok":False,"msg":str(exc) or "操作未完成"}, 400)
    except Exception as exc:
        # Provider and kernel failures must reach the visible status rather than drop the HTTP connection.
        return h._json({"ok":False,"msg":str(exc)[:800] or "本机服务暂时不可用"}, 503)


def block(number, html, kind):
    crop = '<button type="button" data-crop>框选图片</button>' if kind in ("image","svg") else ""
    return (f'<section class="aidd-block" id="segment-{number}" data-segment="{number}">' + html +
            '<div class="segment-tools"><button type="button" data-pick>提问或记笔记</button>' + crop + '</div></section>')


def section(title, uid, unit):
    url = coursepack.url(collection.titles()[4], "U3") + "#aidd-lab"
    open_lab = " open" if coursepack.python_blocks(unit) else ""
    return f'''
<link rel="stylesheet" href="/_aidd/assets/workbench.css">
<div id="aidd-tools" data-session="{ui.esc(SESSION)}">
<details id="aidd-study" class="aidd-tool"><summary>选段答疑与笔记</summary>
<label>当前材料 <select id="aid-segment"></select></label>
<blockquote id="aid-quote" hidden></blockquote>
<label>对话 <select id="aid-thread"><option value="">新对话</option></select></label>
<div id="aid-turns"></div>
<label>我的问题<textarea id="aid-question" rows="2"></textarea></label>
<button class="btn" id="aid-ask">问 AI</button>
<label>笔记标题<input id="aid-note-title" maxlength="200" disabled></label>
<label>我的理解或批注<textarea id="aid-note" rows="4" disabled></textarea></label>
<div class="aidd-actions"><button class="btn" id="aid-note-save" disabled>保存笔记</button>
<button class="btn ghost" id="aid-obsidian">同步到 Obsidian</button>
<a href="/_m/{quote(title, safe="")}">课程错题本</a>
<button class="btn ghost" id="aid-cards">导出 Anki 卡片</button>
<button class="btn ghost" id="aid-anki">同步到 Anki</button></div>
<p id="aid-study-status" role="status"></p></details>
<details id="aidd-lab" class="aidd-tool"{open_lab}><summary>本机 Python 与数据审计</summary>
<p id="aid-runtime"></p><div id="aid-handoff"></div>
<div class="aidd-fields"><label>实验数据<select id="aid-input"></select></label>
<label>导入本机 CSV<input type="file" id="aid-file" accept=".csv,text/csv"></label></div>
<a href="{data.ESOL_URL}" target="_blank" rel="noopener noreferrer">下载 ESOL 来源 CSV</a>
<div class="aidd-fields"><label>分组身份列<select id="aid-identity"></select></label>
<label>实测数值列<select id="aid-target"></select></label></div>
<details id="aid-source"><summary>查看原始表格</summary>
<div id="aid-table" class="aidd-scroll"></div><div class="aidd-actions">
<button id="aid-prev">上一页</button><button id="aid-next">下一页</button>
<label>跳到原表行 <input type="number" id="aid-goto" min="2"></label><button id="aid-find">定位</button></div></details>
<div class="aidd-actions"><button class="btn" id="aid-manual-mode" aria-pressed="true">我来做</button>
<button class="btn ghost" id="aid-ai-mode" aria-pressed="false">交给 AI</button></div>
<div id="aid-ai-panel" hidden><label>交给 AI 的任务<textarea id="aid-goal" rows="2">审计全表，找出同一身份文本对应不同实测值的记录，列出原始行供我复核。</textarea></label>
<div class="aidd-actions"><button class="btn" id="aid-ai-run">让 AI 跑全表审计</button>
<button class="btn ghost" id="aid-generate">让 AI 起草 Python</button></div></div>
<label>Python 编辑器<textarea id="aid-code" rows="12" spellcheck="false" disabled></textarea></label>
<p>当前表可用 <code>input.csv</code> 读取。脚本可生成 <code>result.csv</code> 或 <code>figure.png</code>。</p>
<div class="aidd-actions"><button class="btn" id="aid-run">运行这段 Python</button>
<button class="btn ghost" id="aid-draft">保存代码</button><button class="btn ghost" id="aid-audit">运行全表审计</button></div>
<p id="aid-lab-status" role="status"></p>
<label>运行记录<select id="aid-history"></select></label><div id="aid-result"></div>
<a href="{url}">到第 5 门使用审计数据建模</a></details></div>
<script defer src="/_aidd/assets/group_review.js"></script>
<script defer src="/_aidd/assets/workbench.js"></script>'''
