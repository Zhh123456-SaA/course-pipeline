# -*- coding: utf-8 -*-
"""界面壳：**设计令牌 + 导航 + 页面骨架** —— 全站唯一一份。

为什么要单独一个模块（判据 ../../.ai-memory/frontend-ux-req.md §2 P1-2）：
用户手上的《学习库体验评估与前端优化方案》把「**不同子系统像不同产品**」列为 P1 ——
首页与错题本写死暗色、900px，课件页与专题页却跟着系统明暗走；
颜色/字号/间距散在四个文件里各写一遍，**必然漂**（本项目已吃过这亏：
「两处各写一份必然漂移」）。所以这里只做三件事：

  1. TOKENS  —— 颜色/圆角/阴影。页面**只许引用，不许重定义** :root。
  2. NAV / nav_html() —— 桌面左侧常驻 + 窄屏底部；每一项都是真 a href，
     **关掉 JS 也能走**（评估 §05 的验收判据之一）。
  3. page()  —— 完整 HTML 骨架（导航 + 面包屑 + 状态条 + 内容）。

颜色取交互原型的调色板（亮色默认：中性浅底 / 白卡 / 深绿主动作 / 暖色提醒），
深色沿用课件页与专题页既有的那套值 —— 亮暗两套都尊重 prefers-color-scheme。
"""
from __future__ import annotations

import html
import socket

import engine


def esc(s: object) -> str:
    """一律转义。他写的东西（课名/题面/错因）里什么字符都可能有。"""
    return html.escape(str(s if s is not None else ""), quote=True)


# ---------------------------------------------------------------- 令牌

#: ★ 全站唯一的颜色/圆角/阴影来源。别在页面里再写一份 :root。
TOKENS = """
:root{
  --bg:#f6f7f5; --card:#fff; --fg:#172522; --dim:#60716b; --soft:#87968f;
  --line:#e4eae5; --acc:#186b52; --acc-dark:#11543f; --acc2:#e9f5ee;
  --warn:#9e5e12; --warn2:#fcf2df; --bad:#ad4b40; --bad2:#fceee9;
  --shadow:0 15px 45px rgba(35,67,51,.06); --radius:12px;
}
@media (prefers-color-scheme:dark){
  :root{
    --bg:#16181c; --card:#1c1f24; --fg:#e8e6e3; --dim:#9aa0a6; --soft:#7c8288;
    --line:#2c3036; --acc:#7fc9a0; --acc-dark:#9fd9b8; --acc2:#1b2a22;
    --warn:#f5c451; --warn2:#2a2416; --bad:#f0a2a2; --bad2:#2c1a1a;
    --shadow:none; --radius:12px;
  }
}
"""

#: 骨架与通用组件。页面自己的 CSS 追加在后面（page(..., css=...)）。
CHROME = """
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--fg);
  font:15px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
a{color:var(--acc);text-decoration:none}
a:hover{text-decoration:underline}
button,input,select,textarea{font:inherit}
:focus-visible{outline:3px solid var(--acc);outline-offset:2px;border-radius:6px}

/* ---- 骨架：桌面左侧栏常驻，窄屏换底部导航 ---- */
.app{display:grid;grid-template-columns:236px minmax(0,1fr);min-height:100vh}
.sidebar{position:sticky;top:0;height:100vh;overflow:auto;background:var(--card);
  border-right:1px solid var(--line);padding:26px 13px 20px;display:flex;flex-direction:column}
.brand{display:flex;align-items:center;gap:11px;padding:2px 12px 30px}
.brand .bi{display:grid;place-items:center;width:36px;height:36px;flex:none;
  border-radius:12px;background:var(--acc);color:#fff}
.brand b{font-size:17px;letter-spacing:.02em;display:block;line-height:1.3}
.brand small{color:var(--soft);font-size:11px;font-weight:400}
.navlabel{font-size:11px;letter-spacing:.1em;color:var(--soft);padding:0 13px 10px}
.navlist{display:grid;gap:4px}
.nav{display:flex;align-items:center;gap:11px;min-height:44px;padding:10px 13px;
  border-radius:10px;color:var(--dim);font-weight:550}
.nav:hover{background:var(--acc2);color:var(--fg);text-decoration:none}
.nav[aria-current=page]{background:var(--acc2);color:var(--acc);font-weight:750}
.nav svg{width:19px;height:19px;flex:none;fill:none;stroke:currentColor;
  stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
.nav .n{margin-left:auto;background:var(--bad2);color:var(--bad);border-radius:99px;
  padding:0 7px;font-size:11px;font-variant-numeric:tabular-nums}
.sidefoot{margin-top:auto;border-top:1px solid var(--line);padding:16px 12px 0;
  color:var(--soft);font-size:11.5px;line-height:1.9}
.sidefoot .st{display:flex;align-items:center;gap:7px;color:var(--dim);font-size:12px}
.dot{width:8px;height:8px;flex:none;border-radius:50%;background:var(--acc);
  box-shadow:0 0 0 3px var(--acc2)}
.dot.off{background:var(--bad);box-shadow:0 0 0 3px var(--bad2)}

.main{min-width:0;display:flex;flex-direction:column}
.topbar{display:flex;align-items:center;gap:14px;min-height:68px;padding:10px 30px;
  background:var(--card);border-bottom:1px solid var(--line)}
.crumb{color:var(--dim);font-size:13px;white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis}
.crumb b{color:var(--fg);font-weight:650}
.tbright{margin-left:auto;display:flex;align-items:center;gap:10px}
.badge{display:inline-flex;align-items:center;gap:6px;background:var(--acc2);
  color:var(--acc);border-radius:99px;padding:3px 11px;font-size:11.5px;white-space:nowrap}
.badge.off{background:var(--bad2);color:var(--bad)}
.search{display:flex;align-items:center;gap:7px;background:var(--bg);
  border:1px solid var(--line);border-radius:99px;padding:5px 13px;min-width:200px}
.search svg{width:15px;height:15px;flex:none;fill:none;stroke:var(--soft);stroke-width:2}
.search input{border:0;background:none;color:var(--fg);width:100%;min-width:0;outline:none}

.content{padding:30px 30px 80px;width:100%;max-width:1080px}
.mobnav{display:none}

/* ---- 通用组件 ---- */
h1{font-size:27px;line-height:1.3;letter-spacing:-.02em;margin:0 0 6px}
h2{font-size:16px;margin:34px 0 12px;display:flex;align-items:center;gap:10px;
  flex-wrap:wrap}
h2 .more{margin-left:auto;font-size:13px;font-weight:400}
h3{font-size:15px;margin:0 0 6px}
.lead{color:var(--dim);font-size:14.5px;margin:0 0 4px}
.kicker{font-size:11px;font-weight:800;letter-spacing:.12em;color:var(--acc)}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:16px 18px;box-shadow:var(--shadow)}
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.grid3{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
.btn{display:inline-flex;align-items:center;gap:7px;min-height:44px;padding:0 20px;
  border-radius:10px;background:var(--acc);color:#fff;font-weight:600;border:0;
  cursor:pointer;font-size:14.5px}
.btn:hover{background:var(--acc-dark);text-decoration:none;color:#fff}
.btn.ghost{background:transparent;border:1px solid var(--line);color:var(--fg)}
.btn.ghost:hover{border-color:var(--acc);color:var(--acc);background:transparent}
.pill{display:inline-block;background:var(--acc2);color:var(--dim);border-radius:99px;
  padding:2px 10px;font-size:11.5px;white-space:nowrap}
.pill.warn{background:var(--warn2);color:var(--warn)}
.pill.bad{background:var(--bad2);color:var(--bad)}
.empty{color:var(--dim);font-size:14px;border:1px dashed var(--line);
  border-radius:var(--radius);padding:18px 20px;background:var(--card)}
.empty b{color:var(--fg)}
.empty code,.card code{background:var(--acc2);border-radius:5px;padding:1px 6px;
  font-size:12.5px;font-family:Consolas,"Microsoft YaHei",monospace}
.hint{color:var(--soft);font-size:12.5px}
.num{font-variant-numeric:tabular-nums}
.hero{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:22px 24px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:8px}
.hero.todo{border-color:var(--warn2)}
.hero h2{font-size:21px;margin:0;display:block}
.hero .actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-top:auto;
  padding-top:10px}
.hero .actions .link{font-size:13.5px}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 4px}
.chip{display:inline-flex;align-items:center;min-height:36px;padding:0 15px;
  border-radius:99px;border:1px solid var(--line);background:var(--card);
  color:var(--dim);font-size:13.5px}
.chip:hover{border-color:var(--acc);color:var(--acc);text-decoration:none}
.chip[aria-current=true]{background:var(--acc);border-color:var(--acc);color:#fff}
.rowlink{display:flex;align-items:center;gap:14px;background:var(--card);
  border:1px solid var(--line);border-radius:var(--radius);padding:14px 18px;
  margin:9px 0;color:inherit;box-shadow:var(--shadow)}
a.rowlink:hover{border-color:var(--acc);text-decoration:none;color:inherit}
.rowlink .body{min-width:0;flex:1}
.rowlink .body b{display:block;font-size:15.5px;font-weight:650}
.rowlink .body small{display:block;color:var(--dim);font-size:13px;margin-top:2px}
.rowlink .end{color:var(--acc);font-size:13.5px;white-space:nowrap}
.rowlink .icon{display:grid;place-items:center;width:40px;height:40px;flex:none;
  border-radius:11px;background:var(--acc2);color:var(--acc);font-weight:700}
.ccard{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:16px 18px;display:flex;flex-direction:column;gap:8px;color:inherit;
  box-shadow:var(--shadow);min-height:150px}
a.ccard:hover{border-color:var(--acc);text-decoration:none;color:inherit}
.ccard .ctop{display:flex;align-items:center;gap:10px}
.ccard .cname{font-size:17px;font-weight:700;letter-spacing:-.01em}
.ccard .do{font-size:13.5px;color:var(--fg)}
.ccard .do.wait{color:var(--warn)}
.ccard .stat{margin-top:auto;color:var(--soft);font-size:12px;padding-top:8px;
  border-top:1px solid var(--line);font-variant-numeric:tabular-nums}
details.morelessons{margin:10px 0}
details.morelessons>summary{cursor:pointer;color:var(--acc);font-size:13.5px;
  padding:8px 0;min-height:40px;display:flex;align-items:center}
details.morelessons[open]>summary{margin-bottom:4px}
footer.pagefoot{margin-top:40px;padding-top:14px;border-top:1px solid var(--line);
  color:var(--soft);font-size:12px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}

@media(max-width:980px){
  .app{grid-template-columns:206px minmax(0,1fr)}
  .content{padding:26px 22px 70px}
  .topbar{padding:10px 22px}
}
@media(max-width:820px){
  .app{display:block;padding-bottom:66px}
  .sidebar{display:none}
  .topbar{flex-wrap:wrap;gap:10px;padding:11px 16px}
  .tbright{width:100%;margin-left:0}
  .search{flex:1;min-width:0}
  .content{padding:22px 16px 50px}
  h1{font-size:23px}
  .grid2,.grid3{grid-template-columns:1fr}
  .mobnav{display:grid;position:fixed;z-index:9;left:0;right:0;bottom:0;
    grid-template-columns:repeat(4,1fr);background:var(--card);
    border-top:1px solid var(--line);padding:6px 2px max(6px,env(safe-area-inset-bottom))}
  .mobnav a{position:relative;display:grid;justify-items:center;gap:2px;
    color:var(--dim);font-size:10.5px;padding:4px 0;border-radius:8px}
  .mobnav a[aria-current=page]{color:var(--acc);font-weight:750}
  .mobnav svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.75;
    stroke-linecap:round;stroke-linejoin:round}
  .mobnav .n{position:absolute;top:0;right:calc(50% - 26px);background:var(--bad2);
    color:var(--bad);border-radius:99px;padding:0 6px;font-size:10px}
}
@media(prefers-reduced-motion:reduce){
  *,*:before,*:after{scroll-behavior:auto!important;transition:none!important;
    animation:none!important}
}
"""

#: 图标精灵（内联 SVG，无外部请求）。
_SPRITE = """<svg aria-hidden="true" width="0" height="0" style="position:absolute">\
<symbol id="i-home" viewBox="0 0 24 24"><path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/></symbol>\
<symbol id="i-book" viewBox="0 0 24 24"><path d="M12 6C9 4 5 4 2 5v14c3-1 7-1 10 1 3-2 7-2 10-1V5c-3-1-7-1-10 1zm0 0v14"/></symbol>\
<symbol id="i-map" viewBox="0 0 24 24"><path d="M3 6 10 3l5 2 6-2v15l-6 3-5-2-7 2zm7-3v16m5-14v16"/></symbol>\
<symbol id="i-activity" viewBox="0 0 24 24"><path d="M3 12h4l3-7 4 14 3-7h4"/></symbol>\
<symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m16 16 5 5"/></symbol>\
</svg>"""

#: ★ 四栏导航。**只写这一处** —— 桌面左侧与窄屏底部都从这里生成。
NAV: list[tuple[str, str, str, str]] = [
    ("home", "工作台", "/", "i-home"),
    ("courses", "我的课程", "/_c", "i-book"),
    ("topics", "专题学习", "/_t", "i-map"),
    ("review", "错题与复习", "/_m", "i-activity"),
]

#: 窄屏底部导航只放短标签（列宽不够）。
_SHORT = {"home": "工作台", "courses": "课程", "topics": "专题", "review": "复习"}


def nav_html(active: str = "", review_count: int = 0,
             engine_ok: bool | None = None, engine_why: str = "",
             anki: bool | None = None) -> str:
    """桌面左侧栏。每一项都是真 a href（关掉 JS 也能走）。"""
    items = []
    for key, label, href, icon in NAV:
        cur = ' aria-current="page"' if key == active else ""
        n = ('<span class="n num">%d</span>' % int(review_count)
             if (key == "review" and review_count) else "")
        items.append('<a class="nav" href="%s"%s><svg><use href="#%s"/></svg>%s%s</a>'
                     % (href, cur, icon, esc(label), n))
    return ('<aside class="sidebar"><div class="brand">'
            '<span class="bi"><svg width="20" height="20" fill="none" stroke="currentColor"'
            ' stroke-width="1.8"><path d="M2 4c4-1 7-.4 9 2 2-2.4 5-3 9-2v14c-4-1-7-.4-9 2'
            '-2-2.4-5-3-9-2zM11 6v14"/></svg></span>'
            '<span><b>学习库</b><small>本机学习工作台</small></span></div>'
            '<div class="navlabel">开始学习</div>'
            '<nav class="navlist">' + "".join(items) + '</nav>'
            '<div class="sidefoot">'
            + status_html(engine_ok, engine_why, anki) + '</div></aside>')


def mobnav_html(active: str = "", review_count: int = 0) -> str:
    """窄屏底部导航（评估：窄屏保留四栏）。"""
    items = []
    for key, label, href, icon in NAV:
        cur = ' aria-current="page"' if key == active else ""
        n = ('<span class="n num">%d</span>' % int(review_count)
             if (key == "review" and review_count) else "")
        items.append('<a href="%s"%s><svg><use href="#%s"/></svg>%s%s</a>'
                     % (href, cur, icon, esc(_SHORT.get(key, label)), n))
    return '<nav class="mobnav" aria-label="主导航">' + "".join(items) + '</nav>'


# ---------------------------------------------------------------- 状态（P2）

def engine_state() -> tuple[bool, str]:
    """AI 引擎在不在。**探测失败一律当不可用** —— 绝不因为「页面能打开」就暗示 AI 可用。

    评估 §03 P2 原话：「首页只显示"本机·离线"，没有清楚区分"服务已连上"和
    "AI 引擎可用"。前者可以本地成立，后者需要探测。」
    """
    try:
        ok, why = engine.available()
        return bool(ok), str(why or "")
    except Exception as exc:  # noqa: BLE001
        return False, "%s: %s" % (type(exc).__name__, exc)


def status_html(engine_ok: bool | None = None, engine_why: str = "",
                anki: bool | None = None) -> str:
    """三态：本机服务 / AI 引擎 / Anki。

    engine_ok=None = 没探测（不写「可用」也不写「不可用」，只说自己知道的）。
    anki=None 同理 —— **探测不到就不写**，不拿文案冒充能力。
    """
    if engine_ok is None:
        eng = '<div class="st"><span class="dot off"></span>AI 引擎：未探测</div>'
    else:
        eng = ('<div class="st"><span class="dot%s"></span>AI 引擎：%s</div>'
               % ("" if engine_ok else " off", "可用" if engine_ok else "不可用"))
    bits = ['<div class="st"><span class="dot"></span>本机服务：已连上</div>', eng]
    if anki is not None:
        bits.append('<div class="st"><span class="dot%s"></span>Anki：%s</div>'
                    % ("" if anki else " off", "已打开" if anki else "没开"))
    tail = ""
    if engine_ok is False and engine_why:
        tail = '<div>%s</div>' % esc(engine_why[:90])
    elif anki is False:
        tail = '<div>卡片仍可导出 TSV 手工导入</div>'
    return "".join(bits) + tail


def anki_open(timeout: float = 0.25) -> bool:
    """AnkiConnect 在不在（Anki 开着才监听 127.0.0.1:8765）。

    **只探不假装**：连不上就是连不上 —— 评估里「若未接入就说明原因，
    绝不做无效的『立即复习』按钮」。任何异常一律当 False，页面不能因为
    Anki 没开就打不开。
    """
    try:
        with socket.create_connection(("127.0.0.1", 8765), timeout=timeout):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- 页面骨架

def page(title: str, active: str, content: str, *, crumb: str = "",
         engine_ok: bool | None = None, engine_why: str = "",
         anki: bool | None = None, review_count: int = 0,
         search: bool = False, query: str = "", css: str = "",
         topbar_badge: str = "", body_attr: str = "") -> str:
    """一整页 HTML。导航/面包屑/状态条/骨架全在这里，页面只负责 content。

    search=True 时右上角给一个**纯表单**搜索框（GET /_c?q=）——
    刻意不用 JS：关掉 JS 也能搜（评估 §05 的验收判据）。
    """
    box = ""
    if search:
        box = ('<form class="search" method="get" action="/_c" role="search">'
               '<svg><use href="#i-search"/></svg>'
               '<input type="search" name="q" value="%s" '
               'aria-label="搜索课程与专题" placeholder="搜索课程">'
               '</form>' % esc(query))
    # 顶栏徽章：有探测结果就如实报，没探测就不显示（P2：不拿文案冒充能力）
    if not topbar_badge:
        if engine_ok is True:
            topbar_badge = "AI 引擎可用"
        elif engine_ok is False:
            topbar_badge = "AI 引擎不可用"
    badge = ""
    if topbar_badge:
        badge = '<span class="%s">%s</span>' % (
            "badge off" if engine_ok is False else "badge", esc(topbar_badge))
    cr = ('<div class="crumb">学习库 <span aria-hidden="true">/</span> <b>%s</b></div>'
          % esc(crumb or title))
    return ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light dark">'
            '<title>%s · 学习库</title>'
            '<style>%s%s%s</style></head><body%s>'
            '%s<div class="app">%s<div class="main"><header class="topbar">%s'
            '<div class="tbright">%s%s</div></header>'
            '<main class="content">%s</main></div></div>%s</body></html>'
            % (esc(title), TOKENS, CHROME, css,
               (" " + body_attr) if body_attr else "", _SPRITE,
               nav_html(active, review_count, engine_ok, engine_why, anki),
               cr, box, badge, content,
               mobnav_html(active, review_count)))


def footer(extra: str = "") -> str:
    """页脚：把「这页的数据从哪来」写清楚（本项目的习惯）。"""
    return ('<footer class="pagefoot">'
            '<span>数据全部来自账本（<code>.ledger/</code>），页面只读不写</span>'
            '%s</footer>' % extra)
