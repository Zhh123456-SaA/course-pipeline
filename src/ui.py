# -*- coding: utf-8 -*-
"""学习库共享界面，提供明暗主题、主导航、栏目导航、工具页和页面骨架。

桌面左栏和移动底栏使用同一组真实链接。课程按名称取稳定书脊色。
"""
from __future__ import annotations

import hashlib
import html
import mathtext
import socket

import engine


def esc(s: object) -> str:
    """一律转义。他写的东西（课名/题面/错因）里什么字符都可能有。"""
    return html.escape(str(s if s is not None else ""), quote=True)


# ---------------------------------------------------------------- 令牌

#: ★ 全站唯一的颜色/圆角/阴影来源。别在页面里再写一份 :root。
TOKENS = """
:root{
  --bg:#f7f8f3; --bg2:#edf0e8; --card:#fffffc; --card2:#f2f4ed;
  --fg:#1b3028; --dim:#53645b; --soft:#627369;
  --line:#d9dfd5; --line2:#b3c1b4;
  --acc:#205941; --acc-dark:#173f30; --acc2:#e5eee4; --on-acc:#fff;
  --wood:#847354; --wood2:#665638; --gold:#a77732; --gold2:#f4ecdc;
  --warn:#885612; --warn2:#fbf0d9; --bad:#a04437; --bad2:#f9eae4;
  --shadow:0 12px 36px rgba(25,47,39,.07); --shadow-sm:0 2px 6px rgba(25,47,39,.04);
  --radius:12px;
}
@media(prefers-color-scheme:dark){
  :root{
    --bg:#151e19; --bg2:#1d2922; --card:#202d26; --card2:#26362b;
    --fg:#e8efe6; --dim:#b3c2b4; --soft:#9dad9e;
    --line:#35483b; --line2:#526956;
    --acc:#9addb5; --acc-dark:#b4e7c8; --acc2:#2c4032; --on-acc:#173323;
    --wood:#c7ae81; --wood2:#9d8560; --gold:#d4b273; --gold2:#342c1d;
    --warn:#e7bd80; --warn2:#362a1d; --bad:#f2ac9e; --bad2:#382521;
    --shadow:none; --shadow-sm:none;
  }
}
"""


#: 书脊/封面配色。只作为**数据**写进 style 变量，不是第二份设计令牌。
COVERS: tuple[tuple[str, str], ...] = (
    ("#7b3b3b", "#542323"),   # 赭红
    ("#2f4a6b", "#1d3049"),   # 藏蓝
    ("#3d5a3a", "#283d27"),   # 深绿
    ("#7a5a2e", "#533c1c"),   # 赭黄
    ("#5d3a5d", "#3c233c"),   # 紫
    ("#2f5a58", "#1e3d3b"),   # 墨青
    ("#7b4a2e", "#53301c"),   # 砖红
    ("#4a4a63", "#2f2f42"),   # 灰蓝
)


def cover_style(key: object) -> str:
    """按名字派生一组稳定的封面色（同一门课每次一样）。"""
    raw = str(key if key is not None else "").encode("utf-8")
    idx = hashlib.sha1(raw).digest()[0] % len(COVERS)
    cover, dark = COVERS[idx]
    return 'style="--cover:%s;--cover-dark:%s"' % (cover, dark)


def progress_html(touched: int, total: int, *, label: str = "学习痕迹",
                  compact: bool = False) -> str:
    """**痕迹进度**，不是掌握度。

    分子 = 账本里能证明「这一页动过手」的页数（提问/标记/笔记/批注/错题/卡片），
    分母 = 课件总页数。页面上永远带一句口径说明（判据
    ../../.ai-memory/frontend-bookshelf-req.md §2/§4）。
    """
    try:
        touched, total = int(touched or 0), int(total or 0)
    except (TypeError, ValueError):
        return ""
    if total <= 0:
        return ""
    touched = max(0, min(touched, total))
    pct = int(round(touched * 100.0 / total))
    cls = "progress compact" if compact else "progress"
    return ('<div class="%s" role="img" aria-label="%s %d/%d 页">'
            '<span class="bar"><i style="width:%d%%"></i></span>'
            '<span class="plabel">%s %d/%d 页 · %d%%</span></div>'
            % (cls, esc(label), touched, total, pct, esc(label), touched, total, pct))


def note_progress() -> str:
    """口径说明只写这一处：任何显示进度条的地方都可以直接拼它。"""
    return '<span class="hint">学习痕迹按有提问、笔记等记录的页数计算，不等于掌握度。</span>'


#: 骨架与通用组件。页面自己的 CSS 追加在后面（page(..., css=...)）。
CHROME = """
*{box-sizing:border-box}
html{scroll-behavior:smooth}
[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--fg);
  font:15px/1.72 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
a{color:var(--acc);text-decoration:none}
a:hover{text-decoration:underline}
button,input,select,textarea{font:inherit}
:focus-visible{outline:3px solid var(--acc);outline-offset:2px;border-radius:8px}
h1,h2,h3,.serif{font-family:"Palatino Linotype","Book Antiqua",Georgia,"Songti SC","STSong","SimSun",serif}

/* 工作台全局导航 */
.app{display:grid;grid-template-columns:212px minmax(0,1fr);min-height:100vh}
.sidebar{position:sticky;top:0;height:100dvh;overflow:auto;background:var(--card);
  border-right:1px solid var(--line);padding:30px 16px;display:flex;flex-direction:column}
.brand{display:inline-flex;align-items:center;gap:12px;padding:0 10px;min-height:44px;
  width:fit-content;color:var(--fg);font-size:21px;font-weight:720}
.brand:hover{text-decoration:none}
.brand .bi{display:grid;place-items:center;width:38px;height:38px;border-radius:10px;
  background:var(--acc);color:var(--on-acc)}
.brand svg,.navlist svg,.mobnav svg,.search svg,.tool-row svg,.cw-icon svg,.mobile-brand svg{
  width:20px;height:20px;flex:none;fill:none;stroke:currentColor;stroke-width:1.65;
  stroke-linecap:round;stroke-linejoin:round}
.navlist{display:grid;gap:6px;margin-top:46px}
.nav{display:flex;align-items:center;gap:13px;min-height:46px;padding:8px 15px;
  border-radius:8px;color:var(--dim);font-size:15px;font-weight:570}
.nav:hover,.nav[aria-current=page],.nav[aria-current=location]{background:var(--acc2);color:var(--acc);text-decoration:none}
.nav[aria-current]{font-weight:720}
.nav .n{margin-left:auto}
.mobile-brand{display:none}
.dot{width:8px;height:8px;flex:none;border-radius:50%;background:var(--acc);
  box-shadow:0 0 0 3px var(--acc2)}
.dot.off{background:var(--bad);box-shadow:0 0 0 3px var(--bad2)}

.main{min-width:0;display:flex;flex-direction:column}
.topbar{display:flex;align-items:center;gap:14px;min-height:66px;padding:10px 30px;
  background:var(--card);border-bottom:1px solid var(--line)}
.crumb{color:var(--dim);font-size:13px;white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis}
.crumb b{color:var(--fg);font-weight:650}
.tbright{margin-left:auto;display:flex;align-items:center;gap:10px}
.badge{display:inline-flex;align-items:center;gap:6px;background:var(--acc2);
  color:var(--acc);border-radius:99px;padding:3px 11px;font-size:11.5px;white-space:nowrap}
.badge.off{background:var(--bad2);color:var(--bad)}
.search{display:flex;align-items:center;background:var(--bg);width:260px;max-width:100%;
  border:1px solid var(--line);border-radius:9px;padding-left:12px}
.search input{border:0;background:none;color:var(--fg);flex:1;min-width:0;min-height:44px;outline:none}
.search button{display:grid;place-items:center;width:44px;height:44px;flex:none;cursor:pointer;
  background:transparent;border:0;border-radius:8px;color:var(--acc)}
.search button:hover{background:var(--acc2)}

.content{padding:38px clamp(24px,4vw,60px) 70px;width:100%;max-width:1320px;margin:0 auto}
.content h1,.content h2,.content h3{overflow-wrap:anywhere}
.skip{position:absolute;left:16px;top:-100px;z-index:30;background:var(--card);padding:8px 14px}
.skip:focus{top:8px}
.section-nav{display:flex;gap:22px;border-bottom:1px solid var(--line);margin:12px 0 22px}
.section-nav a{display:flex;align-items:center;min-height:44px;color:var(--dim);border-bottom:2px solid transparent}
.section-nav [aria-current]{color:var(--acc);font-weight:700;border-color:var(--acc)}
.directory-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.directory-search{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:16px 0}
.directory-search input[type=search]{min-width:0;width:min(100%,360px);flex:1 1 230px;max-width:480px;border:1px solid var(--line2);background:var(--card);color:var(--fg);border-radius:8px;padding:10px 12px}
.directory-search button{min-height:44px;padding:4px 18px}
.tool-list,.material-list{margin:16px 0;border:1px solid var(--line);border-radius:var(--radius);background:var(--card);overflow:hidden}
.tool-row,.material-row{display:flex;align-items:center;gap:16px;min-height:72px;padding:14px 20px;color:var(--fg)}
.tool-row+.tool-row,.material-row+.material-row{border-top:1px solid var(--line)}
.tool-row:hover,.material-row:hover{background:var(--card2);text-decoration:none}
.tool-row svg,.cw-icon{color:var(--acc);flex:none}
.tool-row b,.tool-row small,.material-main b,.material-main small{display:block}
.tool-row small,.material-main small{font-size:13px;color:var(--dim)}
.tool-arrow{margin-left:auto;color:var(--dim)}
.material-main{display:flex;align-items:center;gap:12px;min-height:44px;flex:1;min-width:0;color:var(--fg);overflow-wrap:anywhere}
.read-label{flex:none;margin-left:auto;color:var(--acc);font-size:13px}
.material-links{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.material-links a{display:inline-flex;align-items:center;min-height:44px;font-size:13px}
.fold{margin:18px 0;padding:4px 0;border-top:1px solid var(--line)}
.fold>summary{padding:12px 0;cursor:pointer;color:var(--dim);font-weight:600}
.tool-list .st{margin:6px 0}
.service-details .st{display:flex;align-items:center;gap:10px}
.section-title{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.section-title h2{margin:22px 0 8px}
.section-title>a{font-size:14px}
@media(max-width:550px){
  .material-row{gap:9px;padding:10px 12px;flex-wrap:wrap}
  .material-main{flex:1 1 100px}
  .material-row:has(.exercise-entry) .material-links{width:100%;padding-left:29px}
  .material-links a{min-width:44px;justify-content:center;padding-inline:5px}
  .material-main{min-height:44px}
}
.mobnav{display:none}

/* ---------- 通用组件 ---------- */
h1{font-size:31px;line-height:1.28;letter-spacing:-.01em;margin:0 0 8px;font-weight:700}
h2{font-size:18px;margin:38px 0 14px;display:flex;align-items:center;gap:10px;
  flex-wrap:wrap;font-weight:700}
h2 .more{margin-left:auto;font-size:13px;font-weight:400;font-family:inherit}
h3{font-size:16px;margin:0 0 6px;font-weight:700}
.lead{color:var(--dim);font-size:14.5px;margin:0 0 4px}
.kicker{font-size:11px;font-weight:800;letter-spacing:.14em;color:var(--acc);
  text-transform:uppercase}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:17px 19px;box-shadow:var(--shadow-sm)}
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.grid3{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
.actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.btn{display:inline-flex;align-items:center;gap:7px;min-height:44px;padding:0 20px;
  border-radius:11px;background:var(--acc);color:#fff;font-weight:650;border:0;
  cursor:pointer;font-size:14.5px;box-shadow:0 6px 16px rgba(47,107,85,.18)}
.btn:hover{background:var(--acc-dark);text-decoration:none;color:#fff}
.btn.ghost{background:transparent;border:1px solid var(--line2);color:var(--fg);
  box-shadow:none}
.btn.ghost:hover{border-color:var(--acc);color:var(--acc);background:transparent}
.btn.gold{background:var(--gold);box-shadow:0 6px 16px rgba(184,137,59,.2)}
.btn.gold:hover{background:var(--wood2)}
.btn:disabled{opacity:.48;cursor:not-allowed;box-shadow:none}
.btn,.btn:hover,.btn.primary{color:var(--on-acc)}
.btn.ghost{color:var(--fg)}
.search:focus-within{outline:2px solid var(--acc);outline-offset:2px}
.pill{display:inline-block;background:var(--acc2);color:var(--dim);border-radius:99px;
  padding:2px 10px;font-size:11.5px;white-space:nowrap}
.pill.warn{background:var(--warn2);color:var(--warn)}
.pill.bad{background:var(--bad2);color:var(--bad)}
.pill.gold{background:var(--gold2);color:var(--warn)}
.empty{color:var(--dim);font-size:14px;border:1px dashed var(--line2);
  border-radius:var(--radius);padding:18px 20px;background:var(--card)}
.empty b{color:var(--fg)}
.empty code,.card code{background:var(--acc2);border-radius:5px;padding:1px 6px;
  font-size:12.5px;font-family:Consolas,"Microsoft YaHei",monospace}
.hint{color:var(--soft);font-size:12.5px}
.num{font-variant-numeric:tabular-nums}
.crumbline{color:var(--dim);font-size:13px;margin:-6px 0 14px}
.crumbline a{color:var(--dim)}
.crumbline a:hover{color:var(--acc)}
.pagehead{margin-bottom:6px}

.shelf{margin:25px 0}
.shelf-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:10px}
.shelf-head h2,.shelf-head h3{margin:0}
.course-match{grid-column:1/-1;border:1px solid var(--line);border-radius:var(--radius);overflow:hidden;background:var(--card)}
.course-match>.study-card{border:0;border-radius:0}
.course-match .material-list{border:0;border-top:1px solid var(--line);border-radius:0;margin:0}
.material-main:hover b{text-decoration:underline}
.shelf-head .more{margin-left:auto;font-size:13px}
.shelf-head .meta{color:var(--dim);font-size:13px}
.progress{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--dim)}
.progress .bar{min-width:40px;max-width:140px;flex:1;height:5px;background:var(--line);border-radius:9px;overflow:hidden}
.progress .bar i{display:block;height:100%;background:var(--acc)}
.thread{background:var(--card);border:1px solid var(--line);border-radius:14px;
  padding:14px 16px;margin:10px 0;box-shadow:var(--shadow-sm)}
.thread .th{display:flex;align-items:baseline;gap:9px;flex-wrap:wrap;
  color:var(--soft);font-size:11.5px}
.thread .th b{color:var(--warn);font-weight:650}
.thread .q{font-size:15.5px;font-weight:650;margin:5px 0 4px;overflow-wrap:anywhere}
.thread .a{color:var(--dim);font-size:13.5px;line-height:1.65;overflow-wrap:anywhere;
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.thread .foot{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:9px;
  font-size:12.5px}
.thread .foot .more{margin-left:auto}
.thread details{margin-top:9px}
.thread details summary{cursor:pointer;color:var(--acc);font-size:12.5px}
.thread .turn{border-top:1px solid var(--line);margin-top:9px;padding-top:9px;
  white-space:pre-wrap;overflow-wrap:anywhere;font-size:13.5px}
.thread .turn b{display:block;color:var(--soft);font-size:11.5px;margin:6px 0 2px}

.chips{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 4px}
.chip{display:inline-flex;align-items:center;min-height:36px;padding:0 15px;
  border-radius:99px;border:1px solid var(--line);background:var(--card);
  color:var(--dim);font-size:13.5px}
.chip:hover{border-color:var(--acc);color:var(--acc);text-decoration:none}
.chip[aria-current=true]{background:var(--acc);border-color:var(--acc);color:var(--on-acc)}
.rowlink{display:flex;align-items:center;gap:14px;background:var(--card);
  border:1px solid var(--line);border-radius:var(--radius);padding:14px 18px;
  margin:9px 0;color:inherit;box-shadow:var(--shadow-sm)}
a.rowlink:hover{border-color:var(--acc);text-decoration:none;color:inherit}
.rowlink .body{min-width:0;flex:1}
.rowlink .body b{display:block;font-size:15.5px;font-weight:650}
.rowlink .body small{display:block;color:var(--dim);font-size:13px;margin-top:2px}
.rowlink .end{color:var(--acc);font-size:13.5px;white-space:nowrap}
.rowlink .icon{display:grid;place-items:center;width:40px;height:40px;flex:none;
  border-radius:11px;background:var(--acc2);color:var(--acc);font-weight:700}
.ccard{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:16px 18px;display:flex;flex-direction:column;gap:8px;color:inherit;
  box-shadow:var(--shadow-sm);min-height:150px}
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
footer.pagefoot{margin-top:46px;padding-top:14px;border-top:1px solid var(--line);
  color:var(--soft);font-size:12px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}

/* ---------- 表单 ---------- */
.field{display:grid;gap:6px;margin:0 0 16px}
.field label{font-size:13.5px;font-weight:650}
.field input,.field select,.field textarea{padding:11px 13px;border:1px solid var(--line2);
  border-radius:11px;background:var(--card);color:var(--fg);width:100%}
.field small{color:var(--soft);font-size:12px}
.sample{background:var(--card2);border:1px solid var(--line);border-radius:12px;
  padding:12px 14px;font:12.5px/1.65 Consolas,"Microsoft YaHei",monospace;
  white-space:pre-wrap;overflow-wrap:anywhere;color:var(--dim)}
.history-search{display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin:20px 0}
.history-search label{display:grid;gap:5px;min-width:180px}
.history-search input,.history-search select{max-width:100%;padding:9px 12px;
  border:1px solid var(--line2);border-radius:9px;background:var(--card);color:var(--fg)}

@media(max-width:980px){.app{grid-template-columns:178px minmax(0,1fr)}.content{padding:26px 24px 70px}}
@media(max-width:820px){
  .app{display:block;padding-bottom:calc(64px + env(safe-area-inset-bottom))}
  .sidebar{display:none}
  .mobile-brand{display:inline-flex;align-items:center;gap:8px;min-height:44px;color:var(--fg);font-weight:700}
  .mobile-brand svg{color:var(--acc)}
  .crumb>a,.crumb .crumb-sep{display:none}
  .crumb{min-width:0;flex:1}
  .topbar{flex-wrap:wrap;gap:12px;min-height:54px;padding:4px 16px}
  .tbright{max-width:100%}
  .tbright:has(.search){flex:0 1 min(61%,300px);min-width:0}
  .search{min-width:0;width:100%}
  .content{padding:22px 16px 34px}
  h1{font-size:26px}
  .grid2,.grid3{grid-template-columns:minmax(0,1fr)}
  .mobnav{display:grid;position:fixed;z-index:9;inset:auto 0 0;grid-template-columns:repeat(5,1fr);
    background:var(--card);border-top:1px solid var(--line);padding:4px 4px max(4px,env(safe-area-inset-bottom))}
  .mobnav a{display:flex;min-height:48px;align-items:center;justify-content:center;flex-direction:column;
    gap:1px;border-radius:8px;color:var(--dim);font-size:11px}
  .mobnav a[aria-current]{color:var(--acc);background:var(--acc2);font-weight:700}
}
@media(prefers-reduced-motion:reduce){
  *,*:before,*:after{scroll-behavior:auto!important;transition:none!important;
    animation:none!important}
}
"""

#: 图标精灵（内联 SVG，无外部请求）。
_SPRITE = """<svg aria-hidden="true" width="0" height="0" style="position:absolute">\
<symbol id="i-shelf" viewBox="0 0 24 24"><path d="M4 4v16M20 4v16M4 9h16M4 16h16"/><path d="M7 9V5.5A1.5 1.5 0 0 1 8.5 4h2A1.5 1.5 0 0 1 12 5.5V9M13 9V6.5A1.5 1.5 0 0 1 14.5 5h2A1.5 1.5 0 0 1 18 6.5V9M6 16v-3h4v3M13 16v-2h4v2"/></symbol>\
<symbol id="i-book" viewBox="0 0 24 24"><path d="M12 6C9 4 5 4 2 5v14c3-1 7-1 10 1 3-2 7-2 10-1V5c-3-1-7-1-10 1zm0 0v14"/></symbol>\
<symbol id="i-map" viewBox="0 0 24 24"><path d="M3 6 10 3l5 2 6-2v15l-6 3-5-2-7 2zm7-3v16m5-14v16"/></symbol>\
<symbol id="i-chat" viewBox="0 0 24 24"><path d="M21 12a8 8 0 0 1-8 8H7l-4 3v-7a8 8 0 1 1 18-4z"/><path d="M8 10h8M8 14h5"/></symbol>\
<symbol id="i-activity" viewBox="0 0 24 24"><path d="M3 12h4l3-7 4 14 3-7h4"/></symbol>\
<symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m16 16 5 5"/></symbol>\
<symbol id="i-import" viewBox="0 0 24 24"><path d="M12 3v11m0 0 4-4m-4 4-4-4M4 17v3h16v-3"/></symbol>\
<symbol id="i-spark" viewBox="0 0 24 24"><path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z"/></symbol>\
<symbol id="i-more" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></symbol>\
<symbol id="i-arrow" viewBox="0 0 24 24"><path d="M5 12h14m-6-6 6 6-6 6"/></symbol>\
</svg>"""

NAV = [
    ("shelf", "学习台", "/", "i-shelf"),
    ("courses", "课程库", "/_c", "i-book"),
    ("review", "复习", "/_m", "i-activity"),
    ("handouts", "讲义", "/_handouts", "i-book"),
    ("more", "更多", "/_more", "i-more"),
]
_PARENT = {"topics": "courses", "practice": "review", "threads": "more",
           "settings": "more", "import": "more", "design": "more"}
_SECTIONS = {
    "courses": (("courses", "课程", "/_c"), ("topics", "专题学习", "/_t")),
    "review": (("review", "错题本", "/_m"), ("practice", "刷题校对", "/_practice"),
               ("handouts", "复习讲义", "/_handouts")),
}


def section_nav(active: str) -> str:
    items = _SECTIONS[_PARENT.get(active, active)]
    links = []
    for key, label, href in items:
        current = ' aria-current="page"' if key == active else ""
        links.append(f'<a href="{href}"{current}>{label}</a>')
    return '<nav class="section-nav" aria-label="栏目">' + "".join(links) + '</nav>'


def _nav_links(active: str, mobile: bool = False) -> str:
    items = []
    parent = _PARENT.get(active, active)
    cls = "" if mobile else ' class="nav"'
    for key, label, href, icon in NAV:
        current = ""
        if key == parent:
            current = ' aria-current="page"' if key == active else ' aria-current="location"'
        items.append(f'<a{cls} href="{href}"{current}><svg aria-hidden="true">'
                     f'<use href="#{icon}"/></svg>{label}</a>')
    return "".join(items)


def nav_html(active: str = "") -> str:
    return ('<aside class="sidebar"><a class="brand" href="/">'
            '<span class="bi"><svg aria-hidden="true"><use href="#i-book"/></svg></span>'
            '<b>学习库</b></a><nav class="navlist" aria-label="主导航">'
            + _nav_links(active) + '</nav></aside>')


def mobnav_html(active: str = "") -> str:
    return '<nav class="mobnav" aria-label="主导航">' + _nav_links(active, mobile=True) + '</nav>'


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
        if engine_ok and engine.backend_of({}) == 'deepseek':
            eng = '<div class="st"><span class="dot"></span>DeepSeek：已配置，连通待验证</div>'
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
               '<input type="search" name="q" value="%s" '
               'aria-label="搜索课程或课件" placeholder="搜索课程或课件">'
               '<button type="submit" aria-label="搜索"><svg aria-hidden="true">'
               '<use href="#i-search"/></svg></button>'
               '</form>' % esc(query))
    badge = '<span class="badge">%s</span>' % esc(topbar_badge) if topbar_badge else ""
    cr = ('<a class="mobile-brand" href="/"><svg aria-hidden="true">'
          '<use href="#i-book"/></svg>学习库</a><div class="crumb">'
          '<a href="/">学习库</a><span class="crumb-sep"> / </span><b>%s</b></div>' % esc(crumb or title))
    return ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light dark"><title>%s · 学习库</title>'
            '<style>%s%s%s</style></head><body%s>%s'
            '<a class="skip" href="#main-content">跳到正文</a><div class="app">%s'
            '<div class="main"><header class="topbar">%s<div class="tbright">%s%s</div></header>'
            '<main id="main-content" class="content" tabindex="-1">%s</main></div></div>%s%s</body></html>'
            % (esc(title), TOKENS, CHROME, css + mathtext.CSS, (" " + body_attr) if body_attr else "",
               _SPRITE, nav_html(active), cr, box, badge, content, mobnav_html(active), mathtext.SCRIPT))


def tools_page(engine_ok: bool | None = None, engine_why: str = "",
               anki: bool | None = None) -> str:
    tools = [
        ("/_threads", "i-chat", "对话记录", "按课程、课件或关键词找回问答"),
        ("/_import", "i-import", "导入课件", "从本机添加 PDF、PPT 或 Word 讲义"),
        ("/_generate", "i-spark", "课程设计向导", "从教材、视频或学习目标设计 Astra 课程"),
        ("/_ai", "i-more", "AI 设置", "选择默认模型，管理连接"),
    ]
    rows = "".join(
        f'<a class="tool-row" href="{href}"><svg aria-hidden="true"><use href="#{icon}"/></svg>'
        f'<span><b>{label}</b><small>{detail}</small></span><span class="tool-arrow" aria-hidden="true">›</span></a>'
        for href, icon, label, detail in tools)
    body = ('<h1>更多</h1><div class="tool-list">' + rows + '</div>'
            '<details class="fold service-details"><summary>服务状态</summary>'
            + status_html(engine_ok, engine_why, anki) + '</details>')
    return page("更多", "more", body)


def footer(extra: str = "") -> str:
    """页脚：把「这页的数据从哪来」写清楚（本项目的习惯）。"""
    return ('<footer class="pagefoot">'
            '<span>数据全部来自账本（<code>.ledger/</code>），页面只读不写</span>'
            '%s</footer>' % extra)
