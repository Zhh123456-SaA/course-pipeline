# -*- coding: utf-8 -*-
"""界面壳（src/ui.py）的测试。

判据 ../../.ai-memory/frontend-ux-req.md §2 P1-2。评估里
「**不同子系统像不同产品**」是这次要修的 P1，所以这里守三件事：

1. **令牌只有一份**：workbench / mistakes_html / topic 里再写一遍颜色变量
   （--bg / --card / --acc / --fg / --line / --dim）= ui.py 白建，必须拦住；
   （课件页 src/lesson_html.py 是**本轮明确不动**的，它自带一套，不算违规。）
2. **导航是真链接**：四栏导航的每一项都得是 a href，关掉 JS 也能走
   （评估 §05 的验收判据）。
3. **状态只报探测到的事实**：AI 引擎 / Anki 没探测就说没探测，
   不许拿文案冒充能力（评估 §03 P2）。

跑法：python tests/test_ui.py
"""
from __future__ import annotations

import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "src"))
import ui  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


# ---------------------------------------------------------------- 1 令牌

PAGE = ui.page("测试页", "courses", "<p>正文</p>", crumb="我的课程",
               search=True, query="生物")

check("★ 页面带设计令牌（亮色默认 + 深色跟随系统）",
      "--acc:#205941" in PAGE and "--bg:#f7f8f3" in PAGE
      and "prefers-color-scheme:dark" in PAGE)
check("  令牌与骨架都来自 ui.py（别处再写一份就漂）",
      ui.TOKENS in PAGE and ui.CHROME in PAGE)
check("  窄屏底部导航的样式在（820px 断点 + .mobnav）",
      "max-width:820px" in PAGE and ".mobnav" in PAGE)
check("  尊重系统「减弱动效」设置", "prefers-reduced-motion" in PAGE)
check("  亮暗两套都声明了 color-scheme（表单控件不会瞎跑）",
      'name="color-scheme"' in PAGE)

# 「只写一处」的硬约束：这三份页面代码里不许再定义颜色令牌
TOKENS_BAN = ("--bg:", "--fg:", "--card:", "--acc:", "--line:", "--dim:")
for fn in ("workbench.py", "mistakes_html.py", "topic.py"):
    src = open(os.path.join(PROJ, "src", fn), encoding="utf-8").read()
    hit = [t for t in TOKENS_BAN if t in src]
    check(f"★ {fn} 不再自己定义颜色令牌（令牌只在 ui.py 一处）",
          not hit, "、".join(hit))
_lh = open(os.path.join(PROJ, "src", "lesson_html.py"), encoding="utf-8").read()
check("  课件页本轮不动（它自带令牌，是**已知例外**，不是漏改）",
      "--bg:#fbfaf7" in _lh)

# ---------------------------------------------------------------- 2 导航

check("主要入口包含讲义并保持固定顺序", [n[1] for n in ui.NAV] == ["学习台", "课程库", "复习", "讲义", "更多"])
for key, label, href, _icon in ui.NAV:
    check(f"  导航「{label}」是真链接（href={href}）",
          f'<a class="nav" href="{href}"' in PAGE)
check("★ 当前页那栏被标成 aria-current（读屏与样式共用这一处）",
      '<a class="nav" href="/_c" aria-current="page">' in PAGE)
check("  非当前页没有 aria-current",
      PAGE.count('aria-current="page"') == 2,      # 桌面 + 窄屏各一个
      str(PAGE.count('aria-current="page"')))
check("窄屏底部同样有五个入口", "repeat(5,1fr)" in PAGE and len(ui.NAV) == 5)
check("专题在课程库下，刷题在复习下", 'href="/_c" aria-current="location"' in ui.nav_html("topics")
      and 'href="/_m" aria-current="location"' in ui.nav_html("practice"))

_off = ui.page("测试页", "courses", "<p>x</p>", search=False)
check("★ 关掉 JS 也能搜：搜索框是纯表单 GET /_c，不是 JS 切屏",
      '<form class="search" method="get" action="/_c"' in PAGE
      and "<form" not in _off)
check("  页面里一个 onclick / onchange 都没有（不让 JS 变成必需品）",
      "onclick=" not in PAGE and "onchange=" not in PAGE)
check("  也没有 rel=preload/外链资源（本机离线也要能用）",
      "http://" not in PAGE.replace("http://www.w3.org", "")
      and "<link" not in PAGE)

# ---------------------------------------------------------------- 3 状态（P2）

_unknown = ui.status_html()
check("★ 没探测就写「未探测」——不写「可用」也不写「不可用」",
      "未探测" in _unknown and "可用</div>" not in _unknown)
from unittest.mock import patch
with patch.object(ui.engine, "backend_of", return_value="codex"):
    _ok = ui.status_html(engine_ok=True)
with patch.object(ui.engine, "backend_of", return_value="deepseek"):
    check("DeepSeek 状态表明是否已验证", "已配置，连通待验证" in ui.status_html(engine_ok=True))
check("  引擎在线 → 可用", "AI 引擎：可用" in _ok and " off" not in _ok)
_bad = ui.status_html(engine_ok=False, engine_why="没配 llm_api_key")
check("★ 引擎不在 → 不可用 + 说清原因（不假装正常）",
      "AI 引擎：不可用" in _bad and "没配 llm_api_key" in _bad
      and 'class="dot off"' in _bad)
check("  本机服务那一行永远在（页面能渲染出来就是通）",
      "本机服务：已连上" in _ok)
check("  Anki 没探测就不出现那一行（不拿文案冒充能力）",
      "Anki" not in _ok)
check("  Anki 探测了才出现，且给出退路",
      "Anki：没开" in ui.status_html(anki=False)
      and "TSV" in ui.status_html(anki=False))

_r = ui.anki_open(timeout=0.05)
check("★ anki_open() 永远返回 bool（Anki 没开也不许抛异常）",
      isinstance(_r, bool), str(_r))

# ---------------------------------------------------------------- 4 转义与骨架

check("★ esc() 把用户内容转义（课名/题面里什么字符都可能有）",
      ui.esc('<script>alert(1)&"') == "&lt;script&gt;alert(1)&amp;&quot;")
check("  esc(None) 不炸，给空串", ui.esc(None) == "")
_fake = {"courses": [], "topics": [], "cards": 0, "resume": None,
         "mistakes": {}}
import workbench as W  # noqa: E402
_home = W.render_home(_fake)
check("★ 首页走的是同一套壳（导航在、令牌在）",
      '<a class="nav" href="/" aria-current="page">' in _home
      and ui.TOKENS in _home)
check("  首页不吃 anki 参数时，不出现「Anki 已打开/没开」这类断言",
      "Anki 已打开" not in _home and "Anki：没开" not in _home)
check("★ 页脚写清数据来源（账本、只读）", "账本" in ui.footer() and "只读" in ui.footer())
check("  转义函数对页面标题也生效",
      "&lt;x&gt;" in ui.page("<x>", "home", ""))

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
