# -*- coding: utf-8 -*-
"""界面壳：**设计令牌 + 导航 + 页面骨架** —— 全站唯一一份。

为什么单独一个模块（判据 ../../.ai-memory/frontend-ux-req.md §2 P1-2）：
用户手上的《学习库体验评估与前端优化方案》把「**不同子系统像不同产品**」列为 P1 ——
首页与错题本写死暗色、900px，课件页与专题页却跟着系统明暗走；
颜色/字号/间距散在四个文件里各写一遍，**必然漂**（本项目已吃过这亏：
「两处各写一份必然漂移」）。所以这里只做三件事：

  1. TOKENS  —— 颜色/圆角/阴影。页面**只许引用，不许重定义** :root。
  2. NAV / nav_html() —— 桌面左侧常驻 + 窄屏底部；每一项都是真 a href，
     **关掉 JS 也能走**。
  3. page()  —— 完整 HTML 骨架（导航 + 面包屑 + 状态条 + 内容）。

2026-10-19「书架式学习库」：整体从 SaaS 绿改成**书房 / 书架**的暖色纸感。
书脊色不是设计令牌，而是按学科/课程名派生的封面数据（`cover_style`），
所以同一门课每次打开颜色一致，也不会在页面里重定义 :root。

亮暗两套都尊重 prefers-color-scheme；所有动画尊重 prefers-reduced-motion。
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
  --bg:#f3ede2; --bg2:#e9e0d0; --card:#fffdf8; --card2:#faf4e8;
  --fg:#2b2620; --dim:#6c6055; --soft:#998b7b;
  --line:#e3d8c6; --line2:#cbbba3;
  --acc:#2f6b55; --acc-dark:#245443; --acc2:#e5f0e8;
  --wood:#b48052; --wood2:#855a34; --gold:#b8893b; --gold2:#f6ead1;
  --warn:#9c6412; --warn2:#fbf0d9; --bad:#a84a3f; --bad2:#f9e9e3;
  --shadow:0 18px 50px rgba(72,53,32,.08); --shadow-sm:0 7px 20px rgba(72,53,32,.08);
  --radius:16px;
}
@media (prefers-color-scheme:dark){
  :root{
    --bg:#191612; --bg2:#221d17; --card:#241f19; --card2:#2b251e;
    --fg:#efe7db; --dim:#b6a896; --soft:#8f8272;
    --line:#3a3228; --line2:#4c4133;
    --acc:#8fd3b3; --acc-dark:#a8e2c6; --acc2:#1e2d25;
    --wood:#c69a6a; --wood2:#9d7046; --gold:#e1b96f; --gold2:#2f2718;
    --warn:#f0c266; --warn2:#2c2416; --bad:#f0a49c; --bad2:#2d1b18;
    --shadow:0 18px 50px rgba(0,0,0,.38); --shadow-sm:0 7px 20px rgba(0,0,0,.32);
    --radius:16px;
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
    return ('<span class="hint">进度 = 有动手痕迹的页 / 总页数；'
            '只说明“看过哪儿”，不等于掌握度。</span>')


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

/* ---------- 骨架：书房左栏常驻，窄屏换底部导航 ---------- */
.app{display:grid;grid-template-columns:252px minmax(0,1fr);min-height:100vh}
.sidebar{position:sticky;top:0;height:100vh;overflow:auto;
  background:linear-gradient(180deg,var(--card) 0%,var(--card2) 100%);
  border-right:1px solid var(--line);padding:24px 14px 18px;display:flex;flex-direction:column}
.brand{display:flex;align-items:center;gap:12px;padding:0 10px 22px}
.brand .bi{display:grid;place-items:center;width:40px;height:40px;flex:none;border-radius:12px;
  background:linear-gradient(145deg,var(--wood),var(--wood2));color:#fff6e8;
  box-shadow:0 6px 14px rgba(112,72,36,.28)}
.brand b{font:700 19px/1.25 "Palatino Linotype",Georgia,"Songti SC",serif;
  letter-spacing:.03em;display:block}
.brand small{color:var(--soft);font-size:11px;letter-spacing:.08em}
.navlabel{font-size:10.5px;letter-spacing:.16em;color:var(--soft);padding:0 12px 9px}
.navlist{display:grid;gap:4px}
.nav{display:flex;align-items:center;gap:11px;min-height:44px;padding:10px 13px;
  border-radius:11px;color:var(--dim);font-weight:550}
.nav:hover{background:var(--acc2);color:var(--fg);text-decoration:none}
.nav[aria-current=page]{background:var(--acc2);color:var(--acc);font-weight:750;
  box-shadow:inset 3px 0 0 var(--acc)}
.nav svg{width:19px;height:19px;flex:none;fill:none;stroke:currentColor;
  stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
.nav .n{margin-left:auto;background:var(--bad2);color:var(--bad);border-radius:99px;
  padding:0 7px;font-size:11px;font-variant-numeric:tabular-nums}
.sideacts{display:grid;gap:7px;margin:18px 4px 4px;padding:14px 4px 0;
  border-top:1px dashed var(--line2)}
.sidebtn{display:flex;align-items:center;gap:9px;min-height:40px;padding:8px 11px;
  border-radius:10px;border:1px solid var(--line);background:var(--card);
  color:var(--fg);font-size:13.5px;font-weight:600}
.sidebtn:hover{border-color:var(--acc);color:var(--acc);text-decoration:none}
.sidebtn.primary{background:var(--acc);border-color:var(--acc);color:#fff}
.sidebtn.primary:hover{background:var(--acc-dark);color:#fff}
.sidebtn svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.8;
  stroke-linecap:round;stroke-linejoin:round}
.sidefoot{margin-top:auto;border-top:1px solid var(--line);padding:15px 10px 0;
  color:var(--soft);font-size:11.5px;line-height:1.9}
.sidefoot .st{display:flex;align-items:center;gap:7px;color:var(--dim);font-size:12px}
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
.search{display:flex;align-items:center;gap:7px;background:var(--bg);
  border:1px solid var(--line);border-radius:99px;padding:5px 13px;min-width:210px}
.search svg{width:15px;height:15px;flex:none;fill:none;stroke:var(--soft);stroke-width:2}
.search input{border:0;background:none;color:var(--fg);width:100%;min-width:0;outline:none}

.content{padding:34px 32px 90px;width:100%;max-width:1160px}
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
.btn.primary{background:var(--acc);color:#fff}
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

/* ---------- 首页：书签 + 书架 ---------- */
.hero{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:22px 24px;box-shadow:var(--shadow-sm);display:flex;flex-direction:column;gap:8px}
.hero.todo{border-color:var(--gold2);background:linear-gradient(180deg,var(--card),var(--card2))}
.hero.bookmark{position:relative;border-left:5px solid var(--acc);overflow:hidden}
.hero.bookmark::after{content:"";position:absolute;right:20px;top:-10px;width:22px;height:42px;
  background:var(--acc);clip-path:polygon(0 0,100% 0,100% 100%,50% 74%,0 100%);opacity:.9}
.hero h2{font-size:23px;margin:0;display:block;font-family:inherit}
.hero .actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-top:auto;
  padding-top:10px}
.hero .actions .link{font-size:13.5px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(122px,1fr));gap:10px;
  margin:18px 0 4px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:14px;
  padding:12px 15px;box-shadow:var(--shadow-sm)}
.stat b{display:block;font:700 25px/1.15 "Palatino Linotype",Georgia,serif;
  font-variant-numeric:tabular-nums;color:var(--fg)}
.stat span{display:block;color:var(--soft);font-size:11.5px;letter-spacing:.06em;
  margin-top:2px}

.shelf{margin:30px 0 38px}
.shelf-head{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;
  margin:0 2px 14px}
.shelf-head h3{font:700 27px/1.2 "Palatino Linotype",Georgia,"Songti SC",serif;
  margin:0;letter-spacing:.01em}
.shelf-head .meta{color:var(--soft);font-size:12.5px}
.shelf-head .more{margin-left:auto;font-size:13px}
.shelf-row{display:grid;grid-template-columns:repeat(auto-fill,minmax(212px,1fr));
  gap:20px;align-items:end;padding:2px 4px 0}
.shelf-board{height:13px;margin:-3px 0 0;border-radius:4px;
  background:linear-gradient(180deg,var(--wood) 0%,var(--wood2) 70%,#5f3e22 100%);
  box-shadow:0 9px 18px rgba(88,56,28,.22), inset 0 1px 0 rgba(255,238,214,.35)}

.book{position:relative;display:flex;flex-direction:column;min-height:238px;
  padding:18px 18px 15px 32px;border-radius:4px 13px 13px 4px;color:#fff;
  background:linear-gradient(152deg,var(--cover) 0%,var(--cover-dark) 100%);
  box-shadow:var(--shadow-sm), inset -12px 0 20px rgba(0,0,0,.14);
  overflow:hidden;transition:transform .18s ease, box-shadow .18s ease}
.book:hover{transform:translateY(-6px) rotate(-.35deg);text-decoration:none;color:#fff;
  box-shadow:0 20px 34px rgba(72,53,32,.22), inset -12px 0 20px rgba(0,0,0,.14)}
.book::before{content:"";position:absolute;left:0;top:0;bottom:0;width:15px;
  background:linear-gradient(90deg,rgba(0,0,0,.34),rgba(255,255,255,.13));
  border-right:1px solid rgba(255,255,255,.14)}
.book::after{content:"";position:absolute;right:0;top:0;bottom:0;width:7px;
  background:repeating-linear-gradient(180deg,rgba(255,255,255,.55) 0 1px,
    rgba(0,0,0,.08) 1px 3px);opacity:.55}
.book .bk{position:relative;z-index:1;display:flex;flex-direction:column;gap:5px;
  height:100%;min-width:0}
.book-kicker{font-size:10.5px;letter-spacing:.15em;color:rgba(255,255,255,.72);
  text-transform:uppercase}
.book-title{font:700 21px/1.32 "Palatino Linotype",Georgia,"Songti SC","STSong",serif;
  color:#fff;margin:4px 0 2px;overflow-wrap:anywhere}
.book-meta{font-size:12.5px;color:rgba(255,255,255,.78);line-height:1.55}
.book .progress{margin-top:auto;padding-top:12px}
.book .bar{background:rgba(255,255,255,.23)}
.book .bar i{background:linear-gradient(90deg,#fff,#ffe6b8)}
.book .plabel{color:rgba(255,255,255,.84)}
.book-foot{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:8px;
  padding-top:8px;border-top:1px solid rgba(255,255,255,.18);font-size:11.5px;
  color:rgba(255,255,255,.82)}
.book-foot .spacer{margin-left:auto}
.book-badge{display:inline-block;border:1px solid rgba(255,255,255,.4);
  border-radius:99px;padding:0 8px;font-size:10px;letter-spacing:.05em}
.book.emptybook{background:linear-gradient(150deg,var(--card),var(--card2));color:var(--fg);
  border:1px dashed var(--line2);box-shadow:none;min-height:200px;padding-left:22px}
.book.emptybook::before,.book.emptybook::after{display:none}
.book.emptybook .book-meta{color:var(--dim)}
.book.emptybook .btn{margin-top:auto;align-self:flex-start}

.progress{display:flex;align-items:center;gap:10px;margin-top:10px}
.progress .bar{display:block;flex:1;height:8px;background:var(--line);border-radius:99px;
  overflow:hidden;min-width:60px}
.progress .bar i{display:block;height:100%;border-radius:99px;
  background:linear-gradient(90deg,var(--acc),var(--gold))}
.progress .plabel{font-size:11.5px;color:var(--soft);white-space:nowrap;
  font-variant-numeric:tabular-nums}
.progress.compact{margin-top:6px}
.progress.compact .bar{height:6px}
.progress.compact .plabel{font-size:11px}

/* ---------- 两个新入口：导入 vs 生成 ---------- */
.entries{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;
  margin:26px 0 8px}
.entry{display:flex;gap:14px;align-items:flex-start;background:var(--card);
  border:1px solid var(--line);border-radius:var(--radius);padding:17px 18px;
  color:inherit;box-shadow:var(--shadow-sm);transition:transform .16s ease}
.entry:hover{transform:translateY(-3px);text-decoration:none;border-color:var(--acc)}
.entry.import{border-top:4px solid var(--acc)}
.entry.generate{border-top:4px solid var(--gold);
  background:linear-gradient(160deg,var(--card),var(--gold2))}
.entry .eic{display:grid;place-items:center;width:44px;height:44px;flex:none;
  border-radius:13px;background:var(--acc2);color:var(--acc)}
.entry.generate .eic{background:var(--gold2);color:var(--warn)}
.entry .eic svg{width:23px;height:23px;fill:none;stroke:currentColor;stroke-width:1.7;
  stroke-linecap:round;stroke-linejoin:round}
.entry b{display:block;font-size:16px;margin-bottom:3px}
.entry small{display:block;color:var(--dim);font-size:13px;line-height:1.6}
.entry .go{margin-left:auto;color:var(--acc);font-size:20px;line-height:1;flex:none}
.entry.generate .go{color:var(--warn)}

/* ---------- 课程 / 课件 / 对话卡 ---------- */
.subjecthead{display:flex;align-items:flex-start;gap:16px;flex-wrap:wrap;
  margin-bottom:6px}
.subjecthead .icon{display:grid;place-items:center;width:58px;height:58px;flex:none;
  border-radius:16px;background:linear-gradient(150deg,var(--wood),var(--wood2));
  color:#fff5e5;font-size:24px;box-shadow:0 8px 18px rgba(105,67,34,.25)}
.cwlist{display:grid;gap:12px;margin-top:12px}
.cw-card{display:grid;grid-template-columns:44px minmax(0,1fr) auto;gap:14px;
  align-items:center;background:var(--card);border:1px solid var(--line);
  border-left:4px solid var(--cover,#2f6b55);border-radius:14px;padding:14px 17px;
  color:inherit;box-shadow:var(--shadow-sm);transition:transform .16s ease}
.cw-card:hover{transform:translateY(-2px);text-decoration:none;border-color:var(--acc)}
.cw-card .cwi{display:grid;place-items:center;width:42px;height:52px;border-radius:4px 8px 8px 4px;
  background:linear-gradient(150deg,var(--cover,#2f6b55),var(--cover-dark,#1d3049));
  color:#fff;font:700 15px/1 "Palatino Linotype",Georgia,serif;
  box-shadow:inset -4px 0 8px rgba(0,0,0,.18)}
.cw-card .cwb{min-width:0}
.cw-card .cwb b{display:block;font-size:15.5px;overflow-wrap:anywhere}
.cw-card .cwb small{display:block;color:var(--dim);font-size:12.5px;margin-top:3px;
  overflow-wrap:anywhere}
.cw-card .cwend{text-align:right;color:var(--acc);font-size:13px;white-space:nowrap}
.cw-card .cwend .hint{display:block;margin-top:3px;color:var(--soft)}
.cw-card .progress{grid-column:2 / 4;margin-top:2px}
.cw-card .cwprog{display:block;grid-column:2 / 4;min-width:0;width:100%}
.cw-card .threadline{grid-column:2 / 4;color:var(--dim);font-size:12.5px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cw-card .threadline b{color:var(--warn);font-weight:650}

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
.chip[aria-current=true]{background:var(--acc);border-color:var(--acc);color:#fff}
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

@media(max-width:980px){
  .app{grid-template-columns:212px minmax(0,1fr)}
  .content{padding:28px 22px 80px}
  .topbar{padding:10px 22px}
}
@media(max-width:820px){
  .app{display:block;padding-bottom:68px}
  .sidebar{display:none}
  .topbar{flex-wrap:wrap;gap:10px;padding:11px 16px}
  .tbright{width:100%;margin-left:0}
  .search{flex:1;min-width:0}
  .content{padding:22px 16px 54px}
  h1{font-size:25px}
  .grid2,.grid3,.entries{grid-template-columns:1fr}
  .shelf-row{grid-template-columns:repeat(auto-fill,minmax(148px,1fr));gap:13px}
  .book{min-height:206px;padding:15px 13px 13px 25px}
  .book-title{font-size:18px}
  .mobnav{display:grid;position:fixed;z-index:9;left:0;right:0;bottom:0;
    grid-template-columns:repeat(6,1fr);background:var(--card);
    border-top:1px solid var(--line);padding:6px 2px max(6px,env(safe-area-inset-bottom))}
  .mobnav a{position:relative;display:grid;justify-items:center;gap:2px;
    color:var(--dim);font-size:10.5px;padding:4px 0;border-radius:8px}
  .mobnav a[aria-current=page]{color:var(--acc);font-weight:750}
  .mobnav svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.75;
    stroke-linecap:round;stroke-linejoin:round}
  .mobnav .n{position:absolute;top:0;right:calc(50% - 26px);background:var(--bad2);
    color:var(--bad);border-radius:99px;padding:0 6px;font-size:10px}
  .cw-card{grid-template-columns:38px minmax(0,1fr);}
  .cw-card .cwend{grid-column:2;text-align:left}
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
<symbol id="i-arrow" viewBox="0 0 24 24"><path d="M5 12h14m-6-6 6 6-6 6"/></symbol>\
</svg>"""

#: ★ 四栏导航。**只写这一处** —— 桌面左侧与窄屏底部都从这里生成。
NAV: list[tuple[str, str, str, str]] = [
    ("shelf", "书架", "/", "i-shelf"),
    ("courses", "我的课程", "/_c", "i-book"),
    ("topics", "专题学习", "/_t", "i-map"),
    ("threads", "对话记录", "/_threads", "i-chat"),
    ("practice", "刷题校对", "/_practice", "i-activity"),
    ("review", "错题与复习", "/_m", "i-activity"),
]

#: 窄屏底部导航只放短标签（列宽不够）。
_SHORT = {"shelf": "书架", "courses": "课程", "topics": "专题",
          "threads": "对话", "practice": "刷题", "review": "复习"}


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
            '<span class="bi"><svg width="22" height="22"><use href="#i-shelf"/></svg></span>'
            '<span><b>学习库</b><small>LIBRARY · 本机书房</small></span></div>'
            '<div class="navlabel">我的书房</div>'
            '<nav class="navlist">' + "".join(items) + '</nav>'
            '<div class="sideacts">'
            '<a class="sidebtn primary" href="/_import">'
            '<svg><use href="#i-import"/></svg>导入课件 · 答疑</a>'
            '<a class="sidebtn" href="/_generate">'
            '<svg><use href="#i-spark"/></svg>AI 生成新课程</a>'
            '<a class="sidebtn" href="/_ai">AI 设置 · DeepSeek / GPT</a></div>'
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
               '<svg><use href="#i-search"/></svg>'
               '<input type="search" name="q" value="%s" '
               'aria-label="搜索课程与专题" placeholder="搜课程 / 课件">'
               '</form>' % esc(query))
    # 顶栏徽章：有探测结果就如实报，没探测就不显示（P2：不拿文案冒充能力）
    if not topbar_badge:
        if engine_ok is True:
            topbar_badge = "DeepSeek 已配置" if engine.backend_of({}) == 'deepseek' else "AI 引擎可用"
        elif engine_ok is False:
            topbar_badge = "AI 引擎不可用"
    badge = ""
    if topbar_badge:
        badge = '<span class="%s">%s</span>' % (
            "badge off" if engine_ok is False else "badge", esc(topbar_badge))
    badge += '<a href="/_ai" class="chip" aria-label="AI 设置">AI 设置</a>'
    cr = ('<div class="crumb">学习库 <span aria-hidden="true">/</span> <b>%s</b></div>'
          % esc(crumb or title))
    return ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light dark">'
            '<title>%s · 学习库</title>'
            '<style>%s%s%s</style></head><body%s>'
            '%s<div class="app">%s<div class="main"><header class="topbar">%s'
            '<div class="tbright">%s%s</div></header>'
            '<main class="content">%s</main></div></div>%s%s</body></html>'
            % (esc(title), TOKENS, CHROME, css + mathtext.CSS,
               (" " + body_attr) if body_attr else "", _SPRITE,
               nav_html(active, review_count, engine_ok, engine_why, anki),
               cr, box, badge, content,
               mobnav_html(active, review_count), mathtext.SCRIPT))


def footer(extra: str = "") -> str:
    """页脚：把「这页的数据从哪来」写清楚（本项目的习惯）。"""
    return ('<footer class="pagefoot">'
            '<span>数据全部来自账本（<code>.ledger/</code>），页面只读不写</span>'
            '%s</footer>' % extra)
