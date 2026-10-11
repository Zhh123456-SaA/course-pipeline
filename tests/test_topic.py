# -*- coding: utf-8 -*-
"""专题（骨架型学习）的测试 —— 第一个专题是「架构设计」，8 个单元。

这份测试盯的是**四层**，每层都有过真实事故对应：

  1. **学习口径**（Q1~Q13）：8 单元是否真的覆盖官方中文 24 章不重不漏；
     「前 3 周通用打底、第 4 周起转后端/分布式」这条是不是真的（而不是写在文档里）；
     Q8 的三条硬规矩（标出处 / 说相反条件 / 给例子）是不是**逐条**都有。
     —— 这些口径一旦没人守，下次改内容就会悄悄漂掉。
  2. **账本**：`kcs.json` 幂等；重跑骨架**不许**碰到 study.json（你的设计稿在那）。
  3. **页面**：单元页五步齐、设计稿能回填、**别人的 HTML 不许执行**（走 textContent）。
  4. **路由**：真起一个临时端口的服务、真发 HTTP 请求 —— 纯函数测试抓不到
     "路由和链接对不上"（本项目已经栽过一次：课件图全挂、而单测全绿）。

跑法：python tests/test_topic.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "src"))
sys.path.insert(0, HERE)
import kcs as K  # noqa: E402
import serve as V  # noqa: E402
import study as S  # noqa: E402
import topic as T  # noqa: E402
import workbench as W  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


TOPIC = "架构设计"
# 临时库放**项目内**（沙箱下系统 temp 目录不一定能写）
LIB = os.path.join(PROJ, ".tmp-topic-test", str(os.getpid()))
shutil.rmtree(LIB, ignore_errors=True)
os.makedirs(LIB, exist_ok=True)

# ---------------------------------------------------------------- 1 学习口径

U = T.UNITS
check("★ 8 个单元（Q2：8 周）", len(U) == 8, str(len(U)))
check("  单元号是 W1..W8 且不重",
      [u["id"] for u in U] == [f"W{i}" for i in range(1, 9)],
      str([u["id"] for u in U]))

# 24 章：逐个从「第 N 章」里抠出来，看是否 1..24 不重不漏
chs: list[int] = []
for u in U:
    for r in u["read"]:
        m = re.match(r"第\s*(\d+)\s*章", r)
        check(f"  能认出章号：{r}", bool(m), r)
        if m:
            chs.append(int(m.group(1)))
check("★ 覆盖官方中文 24 章，不重不漏（骨架 = 免费可查的官方目录）",
      sorted(chs) == list(range(1, 25)), f"{len(chs)} 章：{chs}")
check("  每周的章号是连续的（读起来不许跳章）",
      all(chs[i] + 1 == chs[i + 1] for i in range(len(chs) - 1)),
      str([(a, b) for a, b in zip(chs, chs[1:]) if a + 1 != b]))
check("  每周 2~4 章（一周三章上下，不许一周塞 6 章）",
      all(2 <= len(u["read"]) <= 4 for u in U), str([len(u["read"]) for u in U]))

# Q5：前 3 周通用软件架构打底，第 4 周起转后端/分布式。
# 判据落在**书自己的分部**上：第一部分（基础）= 1~8 章必须在前 3 周读完；
# 第二部分（架构风格）= 9~18 章，其中第 9 章《基础》是"单体 vs 分布式"的转场，
# 排在 W3 末尾，W4 起正式进入风格（= 后端/分布式）。
def _ch(u: dict) -> set[int]:
    return {int(re.match(r"第\s*(\d+)", r).group(1)) for r in u["read"]}


w123 = set().union(*[_ch(u) for u in U[:3]])
w456 = set().union(*[_ch(u) for u in U[3:6]])
w78 = set().union(*[_ch(u) for u in U[6:]])
check("★ Q5 兑现：前 3 周把书的第一部分（1~8 章，通用打底）读完",
      set(range(1, 9)) <= w123, str(sorted(w123)))
check("★ Q5 兑现：第 4~6 周是书的第二部分（10~18 章 = 架构风格 = 后端/分布式）",
      set(range(10, 19)) <= w456, str(sorted(w456)))
check("  第 9 章《基础》是转场（单体 vs 分布式），排在 W3 末尾",
      9 in _ch(U[2]) and 9 not in w456, str(sorted(_ch(U[2]))))
check("  第 7~8 周是第三部分（19~24 章 = 技巧与软技能）",
      set(range(19, 25)) <= w78, str(sorted(w78)))

# Q10：第 1~5 周靶子是用户自己的游戏项目；第 6 周起加后端系统
check("★ Q10 兑现：第 1~5 周靶子是游戏项目",
      all("游戏项目" in u["target"] for u in U[:5]),
      str([u["target"][:16] for u in U[:5]]))
check("★ Q10 兑现：第 6~8 周加上一个真实后端系统",
      all("后端" in u["target"] for u in U[5:]),
      str([u["target"][:16] for u in U[5:]]))

# Q11：每周一条 ADR（8 条），且编号唯一、都点在收尾上
adrs = [u["adr"] for u in U]
check("★ Q11 兑现：8 条 ADR，编号 ADR-01..08 各一条",
      [re.match(r"ADR-(\d+)", a).group(1) for a in adrs] ==
      [f"{i:02d}" for i in range(1, 9)], str([a[:8] for a in adrs]))
check("  ADR 里写清了要交付什么（不是一句口号）",
      all(len(a) >= 25 for a in adrs), str([len(a) for a in adrs]))
check("★ 第 8 周的毕业作品按 Q7 用 arc42 的 12 节收拢",
      "arc42" in (U[7]["task"]["brief"] + " ".join(U[7]["task"]["deliver"])))
check("★ 第 8 周必须自查「第 1 周的设计哪里幼稚」（Q7 的毕业判据）",
      any("第 1 周" in d or "幼稚" in d for d in U[7]["task"]["deliver"]),
      str(U[7]["task"]["deliver"]))

# Q6：固定五步 —— 每单元都得有 输入 / 设计题 / 评审追问 / ADR
for u in U:
    check(f"  {u['id']} 有设计题（题干 + 交付清单）",
          bool(u["task"]["title"]) and len(u["task"]["brief"]) >= 20
          and len(u["task"]["deliver"]) >= 3, str(u["task"]["title"])[:30])
    check(f"  {u['id']} 有评审追问（≥5 问）", len(u["review"]) >= 5,
          str(len(u["review"])))
    check(f"  {u['id']} 输入 ≥3 条、知识点 ≥3 个",
          len(u["points"]) >= 3 and len(u["kcs"]) >= 3,
          f"{len(u['points'])}/{len(u['kcs'])}")

# Q8 三条硬规矩（这是本任务里最容易"写着写着就没了"的部分）
for u in U:
    for i, p in enumerate(u["points"], 1):
        tag = f"{u['id']}.P{i}"
        check(f"  ★ {tag} 标了出处（书 第 N 章 或 AI 判断）",
              ("书 第" in p["src"]) or ("AI 判断" in p["src"]), p["src"][:36])
        check(f"  ★ {tag} 写了「什么条件下相反做法更好」",
              p["alt"].startswith("反过来：") and len(p["alt"]) >= 25,
              p["alt"][:40])
        check(f"  ★ {tag} 给了可验证的例子", len(p["eg"]) >= 10, p["eg"][:40])
        for f in ("t", "src", "alt", "eg"):
            check(f"  {tag}.{f} 的强调标记 ** 成对",
                  p[f].count("**") % 2 == 0, p[f][:40])
    n_book = sum(1 for p in u["points"] if "书 第" in p["src"])
    n_ai = sum(1 for p in u["points"] if "AI 判断" in p["src"])
    check(f"  {u['id']} 既有「书里的」也有明确标成「AI 判断」的（不许混着冒充出处）",
          n_book >= 1 and n_ai >= 1, f"书 {n_book} / AI {n_ai}")

# 同一句话不许在两条单元里重复（复制粘贴会稀释这套骨架）
texts: list[str] = []
dup: list[str] = []
for u in U:
    for p in u["points"]:
        if p["t"] in texts:
            dup.append(p["t"][:30])
        texts.append(p["t"])
check("  没有两处一字不差的输入（不是复制粘贴凑数）", not dup, str(dup))

# ---------------------------------------------------------------- 2 账本

rep = T.build(LIB, TOPIC)
check("★ topic 动作写出骨架（账本里有 kcs.json）",
      os.path.isfile(os.path.join(LIB, TOPIC, ".ledger", "kcs.json")),
      "\n".join(rep))

# 一个**假靶子工程**：单元页的「现场证据」与检查按钮都拿它来验。
# 为什么用假的：真靶子是用户的项目（`D:\数智作品\signal-commander`），
# 测试不该依赖它在不在、也不该去扫它 —— 真靶子的扫描由 test_targets 有条件下验。
FAKE = os.path.join(LIB, "_假靶子")
os.makedirs(os.path.join(FAKE, "js"), exist_ok=True)
os.makedirs(os.path.join(FAKE, "test"), exist_ok=True)


def _wf(rel: str, text: str) -> None:
    with open(os.path.join(FAKE, rel), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


_wf("index.html", '<!DOCTYPE html>\n<html><body>\n'
                  '<script src="js/prng.js"></script>\n'
                  '<script src="js/engine.js"></script>\n</body></html>\n')
_wf("js/prng.js", "/* 为什么不用 Math.random()：不可复现 */\n"
                  "(function (g) { g.FourYears = g.FourYears || {};\n"
                  "  FourYears.PRNG = { next: function () {} }; })(this);\n")
_wf("js/engine.js", "(function (g) { g.FourYears = g.FourYears || {};\n"
                    "  FourYears.Engine = { step: function () {\n"
                    "    return FourYears.PRNG.next(); } };\n"
                    "})(this);\n")
_wf("js/孤独.js", "/* 没人引用它 */\n"
                 "(function (g) { g.FourYears = g.FourYears || {};\n"
                 "  FourYears.Lonely = {}; })(this);\n")
_wf("test/run.js", 'console.log("假靶子的测试：全过"); process.exit(0);\n')
with open(os.path.join(LIB, ".targets.json"), "w", encoding="utf-8") as f:
    json.dump({"game": {"dir": FAKE}}, f, ensure_ascii=False)
check("  假靶子就位（本机配置把 game 指到沙箱里，不去碰用户的项目）",
      os.path.isfile(os.path.join(LIB, ".targets.json")))
check("★ 专题**没有** source.json（这就是工作台区分课程/专题的判据）",
      not os.path.isfile(os.path.join(LIB, TOPIC, ".ledger", "source.json")))

kp = os.path.join(LIB, TOPIC, ".ledger", "kcs.json")
first = open(kp, "rb").read()
T.build(LIB, TOPIC)
check("★ 幂等：跑两遍字节一致（铁律 3）", first == open(kp, "rb").read())

d = K.load_kcs(os.path.join(LIB, TOPIC))
check("  骨架 8 章 / 34 个知识点", len(d["chapters"]) == 8
      and sum(len(c["kcs"]) for c in d["chapters"]) == 34,
      str([(c["id"], len(c["kcs"])) for c in d["chapters"]]))
ids = [k["id"] for c in d["chapters"] for k in c["kcs"]]
check("  知识点 id 全局唯一（撞 id = 原子笔记互相覆盖）",
      len(ids) == len(set(ids)) and not K.duplicate_kc_ids(d["chapters"]), str(len(ids)))
check("  知识点字段过得了既有闸门（type/importance/points 都是合法值）",
      all(k["type"] in K.TYPE_VALUES and k["importance"] in K.IMPORTANCE_VALUES
          and len(k["points"]) >= 2 for c in d["chapters"] for k in c["kcs"]))
check("  每章带 order（后续渲染/出卡要用）",
      all(c.get("order") == [k["id"] for k in c["kcs"]] for c in d["chapters"]))

# 重跑骨架**不许**碰到学习进度
S.save_answer(os.path.join(LIB, TOPIC), T.lesson_id(TOPIC, "W2"),
              "design", "我的 W2 设计稿：四条特征 + 判据。")
T.build(LIB, TOPIC)
check("★ 重跑骨架不碰 study.json（设计稿还在）",
      S.answers_of(os.path.join(LIB, TOPIC), T.lesson_id(TOPIC, "W2"))
      .get("design") == "我的 W2 设计稿：四条特征 + 判据。")

check("  读不存在的专题 → 空表，不炸（工作台不能因为一个目录坏掉就打不开）",
      T.units_of(LIB, "没有这个专题") == [] and T.unit_of(LIB, TOPIC, "W99") == {})

check("★ 交过的设计稿不进 kcs.json（学习数据只进 study.json，两个文件各管各的）",
      "我的 W2 设计稿" not in open(kp, encoding="utf-8").read())

# ---------------------------------------------------------------- 3 单元页

units = T.units_of(LIB, TOPIC)
check("  从账本读回 8 个单元（含读哪几章）",
      len(units) == 8 and len(units[0]["read"]) == 3, str(units[0]))

pg = T.render_unit(LIB, TOPIC, "W3")
for needle, what in (("①", "①输入"), ("输入：这周读什么", "读哪几章"),
                     ("②", "②设计题"), ("交付：", "交付清单"),
                     ("③", "③交给评审"), ("交给评审", "评审按钮"),
                     ("④", "④评审追问"), ("评审会追问这些", "追问清单"),
                     ("⑤", "⑤收尾"), ("本周 ADR", "ADR")):
    check(f"★ 单元页有{what}", needle in pg)
check("★ 单元页带 lesson id / 课型（账本按它记账）",
      f'data-lesson="{T.lesson_id(TOPIC, "W3")}"' in pg and 'data-mode="topic"' in pg,
      T.lesson_id(TOPIC, "W3"))
check("★ 出处与「反过来」都印在页面上（Q8 ①②不是只躺在数据里）",
      pg.count("出处：") >= 5 and pg.count("反过来：") >= 5
      and "反过来：反过来：" not in pg,
      f"{pg.count('出处：')}/{pg.count('反过来：')}")
check("  「例：」也印出来了（Q8 ③）", pg.count("例：") >= 5, str(pg.count("例：")))
# ★ 回归（口径分叉）：单元页上**给用户看的字**不许再写着老阶梯口径。
#   2026-10-05 用户裁决「按题型分流」（判据 ../../.ai-memory/tutor-answer-first-req.md）：
#   事实/术语类**先给答案**；为什么/怎么做/取舍类保留追问但**先给方向**；连续反问 2 轮必给讲解。
#   事故：这句提示语当时还写着"先追问、不直接给答案…你连续卡壳 3 次…才给完整讲解" ——
#   页面上给用户看的字和刚验收的口径当面矛盾，靠这条钉子挡住。
check("★ 单元页文案跟上了「按题型分流」口径（不许再写老阶梯那套）",
      "卡壳 3 次" not in pg and "先给答案" in pg and "先给方向" in pg,
      "页面文案与已验收口径不一致")

# 交接的课页问题：8 个单元**都**要能渲染（不许某一个少字段就 500）
bad_u = []
for u in units:
    try:
        h = T.render_unit(LIB, TOPIC, u["id"])
        if len(h) < 3000:
            bad_u.append(f"{u['id']}:太短")
    except Exception as e:  # noqa: BLE001
        bad_u.append(f"{u['id']}:{type(e).__name__}")
check("★ 8 个单元页都能渲染", not bad_u, str(bad_u))

try:
    T.render_unit(LIB, TOPIC, "W99")
    check("  不存在的单元要报错（而不是给一张空页）", False)
except KeyError:
    check("  不存在的单元要报错（而不是给一张空页）", True)

# 设计稿转义 + 回填：功能上线前写的老自由稿（answers.design）得**迁进自由区**，
# 而且它必须以**文本**出现在页面上（不把用户写的东西当代码执行）。
# ★ ③ 对账层之后这条路变了：表单内容不再用 `esc()` 拼进 HTML 的 textarea，
#   而是进 ctx 的 JSON、由 JS 用 `.value` 回填（**更安全**：根本不经过 HTML 解析）。
#   所以这里验两件事：页面上不出现可执行的 <script>，且 JSON 里那份内容**一字不改**。
EVIL = '<script>alert(1)</script> & "引号"'
S.save_answer(os.path.join(LIB, TOPIC), T.lesson_id(TOPIC, "W3"), "design", EVIL)
pg2 = T.render_unit(LIB, TOPIC, "W3")
_payload2 = json.loads(re.search(r'type="application/json">(.*?)</script>', pg2, re.S).group(1))
check("★ 老自由稿里的 HTML 不能变成代码（它只进 JSON，由 JS 用 .value 回填）",
      "<script>alert(1)</script>" not in pg2, pg2[:200])
check("★ 老自由稿迁进自由区、内容一字不改（不丢、不转义成实体）",
      _payload2["form"]["notes"] == EVIL, str(_payload2["form"].get("notes"))[:80])
check("  嵌给 AI 的背景是合法 JSON，且带着设计题",
      "设计题" in _payload2["ctx"])
# ★ 这一条是**真危险的**：内容里只要出现一次 `</script>`，整页在那里断掉，
#   后面的 JS 一个都不执行（症状是"按钮点了没反应"，页面看上去完全正常）。
#   所以直接验那个守卫本身，而不是验"当前内容里恰好没有"。
_esc = T.json_script({"ctx": "含有 </script> 的内容"})
check("★ 塞进 <script> 的 JSON 会掐掉 `</`（否则整页 JS 静默不执行）",
      "</" not in _esc and json.loads(_esc)["ctx"] == "含有 </script> 的内容", _esc[:60])

idx = T.render_index(LIB, TOPIC)
check("★ 8 周路线页有 8 个单元入口", idx.count('class="unit"') == 8,
      str(idx.count('class="unit"')))

# ------------------------------------------------- 3b 现场证据（知识与操作集成）

ev = T.render_unit(LIB, TOPIC, "W1")
check("★ 单元页有「现场证据」块 —— 事实是**现扫**的，不是抄进内容的",
      "现场证据" in ev and os.path.basename(FAKE) in ev, ev[ev.index("现场证据"):][:160]
      if "现场证据" in ev else "没有这一块")
check("★ 扫出来的是**真实依赖图**（engine.js → prng.js）",
      "engine.js → prng.js" in ev)
check("★ 而且点出了孤立文件（假靶子里那个没人引用的）",
      "孤立文件" in ev and "孤独.js" in ev,
      ev[ev.index("孤立文件"):][:80] if "孤立文件" in ev else "没有这一条")
check("★ 四条检查都有按钮（id 里带靶子名，多处靶子也不串）",
      all(f'id="ck-game-{c}"' in ev for c in ("deps", "zero-build", "seed", "tests")),
      str([c for c in ("deps", "zero-build", "seed", "tests")
           if f'id="ck-game-{c}"' not in ev]))
check("  每条检查都说清它在验什么（tells）", "验架构特征" in ev or "验「" in ev)
check("  给 AI 的背景里带上了检查清单（前端照着绑事件）",
      len(json.loads(re.search(r'type="application/json">(.*?)</script>',
                               ev, re.S).group(1))["checks"]) == 4)

# W6 起的靶子（后端教具）**还没造** —— 页面必须说实话，而不是摆个空块
e6 = T.render_unit(LIB, TOPIC, "W6")
check("★ 靶子还没造时页面说实话（不摆空块、不假装有数据）",
      "还没就绪" in e6 and "后端教具" in e6,
      e6[e6.index("还没就绪") - 40:][:120] if "还没就绪" in e6 else "没这句")
check("  没就绪的靶子不生成检查按钮（点了也没用）",
      'id="ck-backend-zero-build"' not in e6)
check("★ 每个单元都声明了靶子（Q10 的落位：1~5 周游戏，6 周起后端）",
      all(u.get("targets") for u in T.units_of(LIB, TOPIC))
      and [u["targets"] for u in T.units_of(LIB, TOPIC)[:5]] == [["game"]] * 5
      and T.units_of(LIB, TOPIC)[5]["targets"] == ["backend"],
      str([(u["id"], u.get("targets")) for u in T.units_of(LIB, TOPIC)]))
check("  路线页上有五步节奏与 Q8 的三条硬规矩",
      "每周怎么做" in idx and "什么条件下相反做法更好" in idx)
check("  路线页报进度（交了 2 个：W2 与 W3）", "已交设计" in idx and "2/8" in idx,
      re.search(r"已交设计 <b>\d+/\d+</b>", idx).group(0) if "已交设计" in idx else "")
# 2026-10-11 前端统一（判据 ../../.ai-memory/frontend-ux-req.md §2 P1-2）：
# 专题页以前是"自己一套壳"，现在和首页/课程/错题共用 src/ui.py 那一份。
check("★ 专题路线页走统一导航壳（四栏都是真链接，当前页标高亮）",
      '<a class="nav" href="/_t" aria-current="page">' in idx
      and '<a class="nav" href="/_m"' in idx
      and "--acc:#186b52" in idx)
check("  专题页不再自带那套旧配色（用 ui.py 的令牌，只留自己专有的 --ai）",
      "--bg:#fbfaf7" not in idx and "--acc:#2f6f4e" not in idx
      and "--ai:#1d4ed8" in idx)

# ---------------------------------------------------------------- 4 工作台

h = W.home_data(LIB)
check("★ 工作台把「架构设计」放进**专题**栏（有 kcs.json、没 source.json）",
      [t["name"] for t in h["topics"]] == [TOPIC] and h["courses"] == [],
      str([t["name"] for t in h["topics"]]))
t0 = h["topics"][0]
check("★ 专题卡报的是单元口径（8 单元 / 已交设计 2/8），不是页数",
      len(t0["units"]) == 8 and t0["units_done"] == 2 and t0["pages"] == 0,
      f"units={len(t0['units'])} done={t0['units_done']} pages={t0['pages']}")
html = W.render_home(h)
check("★ 专题卡是**能点进去**的（这就是本阶段的验收点）",
      f'/_t/{urllib.parse.quote(TOPIC)}' in html, html[html.index("专题学习"):][:300])
check("  卡上写清「8 单元」「已交设计 2/8」",
      "8 单元" in html and "已交设计 2/8" in html)

# 「继续上次」：W3 有对话 → 落点是那个单元（专题没有"第几页"）
S.append_ladder(os.path.join(LIB, TOPIC), T.lesson_id(TOPIC, "W3"), 3,
                "我的量子数是 1", "那 prng 算什么？", tid="design-W3")
h2 = W.home_data(LIB)
r = h2["resume"]
check("★ 「继续上次」认得出专题，落点是单元（不是「第 3 页」）",
      r and r["kind"] == "topic" and r["unit"] == "W3"
      and r["url"] == f"/_t/{urllib.parse.quote(TOPIC)}/W3",
      json.dumps(r, ensure_ascii=False))
check("  首页写的是 W3 的单元标题，不是「第 3 页」",
      "W3" in W.render_home(h2) and "第 3 页" not in W.render_home(h2))
check("  study.stem_of 认得专题的节 id（专题键形状与课程一致）",
      S.stem_of(T.lesson_id(TOPIC, "W3")) == "W3")

# 隔一周回来点进同一个单元：**以前跟评审聊过的要能看见**（账本里有 ≠ 你看得到；
# 课件页早就吃过这个亏：对话在、页面却是空的）
S.append_ladder(os.path.join(LIB, TOPIC), T.lesson_id(TOPIC, "W1"), 1,
                "我的设计：量子数一个", "先说你为什么不用客户端算？", tid="design-W1")
pg3 = T.render_unit(LIB, TOPIC, "W1")
check("★ 单元页把以前聊过的从账本读回来（换设备/清缓存也还在）",
      "之前聊过" in pg3 and "先说你为什么不用客户端算？" in pg3
      and "我的设计：量子数一个" in pg3, pg3[pg3.index("之前聊过"):][:120]
      if "之前聊过" in pg3 else "没读到")
check("  没聊过的单元不摆一个空的「之前聊过」",
      "之前聊过" not in T.render_unit(LIB, TOPIC, "W7"))
check("★ 单元页也在同一套壳里，且 body 上的 data-* 没丢（页面 JS 靠它）",
      "<body data-lesson=" in pg3 and '<a class="nav" href="/_t"' in pg3)

# 空库/空专题的老行为不能坏（第一阶段的行为是回归基线）
check("  没有专题时给一句人话（不是空白栏）",
      "还没有专题" in W.render_home({"courses": [], "topics": [], "cards": 0,
                                     "resume": None}))
check("  专题还没交过设计 → 卡上写 0/N，不硬编 1",
      "已交设计 0/8" in W.render_home(
          {"courses": [], "cards": 0, "resume": None,
           "topics": [dict(t0, units_done=0)]}))

# ---------------------------------------------------------------- 5 路由（真起服务、真发请求）

httpd = V.make_server(LIB, "", "127.0.0.1", 0)
port = httpd.server_address[1]
th = threading.Thread(target=httpd.serve_forever, daemon=True)
th.start()
BASE = f"http://127.0.0.1:{port}"


def get(path: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(BASE + path, timeout=8) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def post(path: str, obj: dict) -> dict:
    req = urllib.request.Request(
        BASE + path, data=json.dumps(obj).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


try:
    code, body = get("/")
    check("★ 首页 = 工作台，且专题栏里有「架构设计」",
          code == 200 and "学习工作台" in body and TOPIC in body, str(code))
    code, body = get(f"/_t/{urllib.parse.quote(TOPIC)}")
    check("★ /_t/<专题> = 8 周路线页（200，8 个单元入口）",
          code == 200 and body.count('class="unit"') == 8, str(code))
    code, body = get(f"/_t/{urllib.parse.quote(TOPIC)}/W1")
    check("★ /_t/<专题>/<W1> = 单元页（200，五步齐）",
          code == 200 and all(x in body for x in "①②③④⑤"), str(code))
    # ③ 对账层之后：老自由稿进的是 ctx 的 JSON（由 JS 用 .value 回填），
    # 页面 HTML 里**不会**出现实体转义的那种写法 —— 要验的是"不可执行 + 内容还在"。
    _pgw3 = get(f"/_t/{urllib.parse.quote(TOPIC)}/W3")[1]
    check("  单元页里写回账本的老设计稿（W3 那段 HTML 没变成可执行代码）",
          "<script>alert(1)</script>" not in _pgw3 and "alert(1)" in _pgw3)
    code, body = get(f"/_t/{urllib.parse.quote(TOPIC)}/W99")
    check("  不存在的单元 → 404 且给可读原因（不是 500 堆栈）",
          code == 404 and "没有单元" in body, f"{code} {body[:80]}")
    code, body = get(f"/_c/{urllib.parse.quote(TOPIC)}")
    check("  手输 /_c/<专题> 也落到专题页（不显示「这门课还没有课页」）",
          code == 200 and "8 周路线" in body, str(code))

    j = post("/api/design", {"course": TOPIC, "lesson": T.lesson_id(TOPIC, "W5"),
                             "qid": "design", "text": "W5 的设计：存档要强一致。"})
    check("★ POST /api/design 把设计稿写进账本",
          j.get("ok") and j.get("chars") == 14
          and j.get("lesson") == T.lesson_id(TOPIC, "W5"),
          json.dumps(j, ensure_ascii=False))
    check("  账本里查得到（course 从 payload 取，落对目录）",
          S.answers_of(os.path.join(LIB, TOPIC), T.lesson_id(TOPIC, "W5"))
          .get("design") == "W5 的设计：存档要强一致。")
    check("  而且只落这一个单元（不许串门）",
          S.answers_of(os.path.join(LIB, TOPIC), T.lesson_id(TOPIC, "W1")) == {})
    j2 = post("/api/design", {"course": TOPIC, "lesson": "", "text": "x"})
    check("  缺 lesson 时明确报错、不炸", not j2.get("ok"), json.dumps(j2, ensure_ascii=False))

    # 🧪 现场证据的按钮打的就是这个接口（只跑白名单里的检查）
    j3 = post("/api/check", {"course": TOPIC, "target": "game", "id": "zero-build"})
    check("★ POST /api/check 真跑一条检查并回报结论",
          j3.get("ok") and j3.get("passed") is True
          and "没有 ES Module" in (j3.get("output") or ""),
          json.dumps(j3, ensure_ascii=False)[:200])
    check("★ 结果里带 untouched —— 页面能告诉用户「没动你的项目」",
          j3.get("untouched") is True, str(j3.get("untouched")))
    j4 = post("/api/check", {"target": "game", "id": "rm -rf /"})
    check("★ 不在白名单里的检查一律拒绝（接口不接受命令，只接受 id）",
          not j4.get("ok") and "白名单" in (j4.get("msg") or ""),
          json.dumps(j4, ensure_ascii=False)[:160])
    j5 = post("/api/check", {"target": "根本没有这个靶子", "id": "deps"})
    check("  未知靶子也拒绝", not j5.get("ok") and "未知靶子" in (j5.get("msg") or ""))
finally:
    httpd.shutdown()
    httpd.server_close()

# ---------------------------------------------------------------- 6 页面 JS 真跑

tmp = os.path.join(PROJ, ".tmp-topic-js")
shutil.rmtree(tmp, ignore_errors=True)
os.makedirs(tmp, exist_ok=True)
blocks = re.findall(r"<script>(.*?)</script>", pg, re.S)
check("  单元页有 <script> 块", len(blocks) >= 1, str(len(blocks)))

exe = shutil.which("node")
if not exe:
    # 静默跳过比报错更危险 —— 所以这里**大声**打出来
    print("SKIP  这台机器上没有 node —— 单元页 JS 的实跑检查没跑（不算通过）")
else:
    badjs = []
    for i, b in enumerate(blocks):
        p = os.path.join(tmp, f"b{i}.js")
        with open(p, "w", encoding="utf-8") as f:
            f.write(b)
        rr = subprocess.run([exe, "--check", p], capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
        if rr.returncode != 0:
            badjs.append(f"块{i}: {(rr.stderr or '').strip().splitlines()[:2]}")
    check("★ 每个 <script> 块都过 node --check（语法错 = 整块不执行）",
          not badjs, "; ".join(badjs))

    def grab(js: str, name: str) -> str:
        i = js.index("function " + name + "(")
        j = js.index("{", i)
        depth = 0
        for k in range(j, len(js)):
            if js[k] == "{":
                depth += 1
            elif js[k] == "}":
                depth -= 1
                if depth == 0:
                    return js[i:k + 1]
        raise AssertionError("大括号没配对：" + name)

    js = blocks[-1]
    # ③ 对账层之后，这几个函数才是"存设计稿"那条链：
    #   addRow/specOf/el 建行 → collectForm 收表 → formText 摊成人读的文字 → saveForm 存 → ask 交给评审
    parts = [grab(js, n) for n in ("turn", "el", "specOf", "addRow", "collectForm",
                                   "formText", "saveForm", "ask", "renderRecon")]
    # ★ 用页面里**真那份**表单声明（D.formspec）跑 JS —— 测试里另写一份 spec 的话，
    #   两边一漂测试照样绿（本项目的老毛病）。
    _pj = json.loads(re.search(r'type="application/json">(.*?)</script>',
                               T.render_unit(LIB, TOPIC, "W3"), re.S).group(1))
    harness = """
var __els = {};
function El(tag){
  this.tagName = String(tag || "div").toUpperCase(); this.children = [];
  this.className = ""; this._html = ""; this._text = ""; this.value = "";
  this.attrs = {}; this.type = ""; this.placeholder = ""; this.parentNode = null;
}
Object.defineProperty(El.prototype, "innerHTML",
  { set: function(v){ this._html = String(v); }, get: function(){ return this._html; } });
Object.defineProperty(El.prototype, "textContent",
  { set: function(v){ this._text = String(v); }, get: function(){ return this._text; } });
El.prototype.appendChild = function(c){ c.parentNode = this; this.children.push(c); return c; };
El.prototype.removeChild = function(c){
  var i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); return c; };
El.prototype.setAttribute = function(k, v){ this.attrs[k] = String(v); };
El.prototype.getAttribute = function(k){ return (k in this.attrs) ? this.attrs[k] : null; };
El.prototype.addEventListener = function(){};
El.prototype.scrollIntoView = function(){};
El.prototype.getElementsByTagName = function(t){
  var want = String(t).toUpperCase(), out = [];
  (function walk(n){
    for (var i = 0; i < n.children.length; i++){
      var c = n.children[i];
      if (c.tagName === want) out.push(c);
      walk(c);
    }
  })(this);
  return out;
};
El.prototype.getElementsByClassName = function(t){
  var out = [];
  (function walk(n){
    for (var i = 0; i < n.children.length; i++){
      var c = n.children[i];
      if (String(c.className).split(" ").indexOf(t) >= 0) out.push(c);
      walk(c);
    }
  })(this);
  return out;
};
global.document = {
  createElement: function(t){ return new El(t); },
  getElementById: function(id){ return __els[id] || (__els[id] = new El("div")); },
  getElementsByClassName: function(t){ return []; }
};
var D = __PAYLOAD__;
var flow = document.getElementById("flow");
var msg  = document.getElementById("savemsg");
var srv  = document.getElementById("srv");
var tid  = "design-" + D.unit;
var SPEC = D.formspec;
var __posts = [];
function post(path, obj, cb){
  __posts.push({ path: path, obj: obj });
  cb && cb(path === "/api/design-form"
    ? { ok: true, n_rows: 2 }
    : { ok: true, text: "你凭什么说只有一个量子？", tid: tid, gave_answer: false });
}
""".replace("__PAYLOAD__", json.dumps(_pj, ensure_ascii=False)) + "\n\n".join(parts) + """
// ---- 真调用：① 填三张表 → 存设计稿 ----
addRow("components", { name: "engine.js", duty: "算分", deps: "data.js", used_by: "ui.js" });
addRow("tradeoffs", { choice: "单进程", alt: "要跨机同步时就该上服务端", cost: "不能联机" });
__els["notes"] = document.getElementById("notes");
document.getElementById("notes").value = "量子数=1；理由是单进程、无网络。";
saveForm();
var out = { post0: __posts[0], msg: msg.textContent, formText: formText() };

// ---- 真调用：② 交给评审 ----
ask("这是我的设计，请当评审。");
out.post1 = __posts[1];
out.flowKids = flow.children.length;
out.turn0 = { cls: flow.children[0].className, text: flow.children[0].textContent,
              html: flow.children[0].innerHTML };
out.turn1 = { cls: flow.children[1].className, text: flow.children[1].textContent,
              html: flow.children[1].innerHTML };

// ---- 真调用：③ 对账结果的渲染 ----
// 「判不了」必须显式标 ？—— 假装判了（给个 ✓）比没有对账更坏，所以这条要真跑出来看。
renderRecon({ ok: true, empty: false, at: "2026-10-05 18:00", commit: "abc1234",
  n_files: 4, untouched: true, summary: { ok: 1, bad: 1, unknown: 1 },
  items: [ { status: "ok", subject: "组件表第 1 行", expect: "组件存在",
             got: "engine.js", note: "" },
           { status: "bad", subject: "组件表第 2 行", expect: "靶子里有这个名字的文件",
             got: "你写的：foo.js", note: "" },
           { status: "unknown", subject: "组件表的「一句话职责」列",
             expect: "职责写得对不对", got: "判不了（这是判断题）",
             note: "交给 AI 评审" } ] });
out.recon = document.getElementById("reconout").textContent;
renderRecon({ ok: false, msg: "这个靶子还没告诉我它在哪儿（见 <库>\\.targets.json）—— 对账不猜" });
out.reconFail = document.getElementById("reconout").textContent;
console.log(JSON.stringify(out));
"""
    hp = os.path.join(tmp, "harness.js")
    with open(hp, "w", encoding="utf-8") as f:
        f.write(harness)
    rr = subprocess.run([exe, hp], capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    if rr.returncode != 0:
        check("★ 单元页的「存设计 / 交给评审」能真跑（不报 ReferenceError）", False,
              (rr.stderr or "").strip()[:300])
        got = {}
    else:
        check("★ 单元页的「存设计 / 交给评审」能真跑（不报 ReferenceError）", True)
        got = json.loads(rr.stdout.strip().splitlines()[-1])

    if got:
        p0 = got.get("post0") or {}
        check("★ 存设计稿打的是 /api/design-form，带三段表（不是一个大文本框）",
              p0.get("path") == "/api/design-form"
              and p0["obj"]["course"] == TOPIC
              and p0["obj"]["lesson"] == "架构设计:W3:W3:topic"
              and p0["obj"]["qid"] == "design"
              and (p0["obj"]["form"]["components"] or [{}])[0].get("name") == "engine.js"
              and (p0["obj"]["form"]["tradeoffs"] or [{}])[0].get("cost") == "不能联机",
              json.dumps(p0, ensure_ascii=False)[:200])
        check("  存完给出人话回执（含行数）", "账本" in (got.get("msg") or ""),
              str(got.get("msg")))
        check("★ 表能摊成人读的文字（评审看的是设计本身，不是表格结构）",
              "组件 / 文件名：engine.js" in (got.get("formText") or "")
              and "量子数=1" in (got.get("formText") or ""),
              (got.get("formText") or "")[:160])
        p1 = got.get("post1") or {}
        o = p1.get("obj") or {}
        check("★ 交给评审打的是 /api/ask，且带上这一节/这一周/子对话编号",
              p1.get("path") == "/api/ask" and o.get("lesson") == "架构设计:W3:W3:topic"
              and o.get("page") == 3 and o.get("tid") == "design-W3",
              json.dumps(o, ensure_ascii=False)[:200])
        check("★ 我的设计稿（摊平后的表）作为 selection 一起发过去（AI 才有东西可评审）",
              "engine.js" in (o.get("selection") or "")
              and "量子数" in (o.get("selection") or ""), str(o.get("selection"))[:80])
        check("  背景带上设计题（page_text）", "设计题" in (o.get("page_text") or ""))
        check("★ 聊了两句：我问 + 它答（回话替换掉「…」）",
              got.get("flowKids") == 2
              and (got.get("turn1") or {}).get("text") == "你凭什么说只有一个量子？",
              json.dumps(got.get("turn1"), ensure_ascii=False)[:160])
        check("★ AI 的回话走 textContent（**不走 innerHTML** —— 它说了什么都不会变成代码）",
              not (got.get("turn1") or {}).get("html")
              and not (got.get("turn0") or {}).get("html"),
              json.dumps(got.get("turn1"), ensure_ascii=False)[:120])
        _recon = got.get("recon") or ""
        check("★ 对账结果三种状态都**印出来**（✓/✗/？），不是只报错的那几条",
              "✓ 1" in _recon and "✗ 1" in _recon and "？ 1" in _recon, _recon[:160])
        check("★ 「判不了」显式标 ？并说清交给评审（不许假装判了）",
              "？ 组件表的「一句话职责」列" in _recon and "交给 AI 评审" in _recon,
              _recon[:200])
        check("  附上扫描时间与靶子 commit（事实要对得上时间点）",
              "18:00" in _recon and "abc1234" in _recon)
        check("  对完明说靶子没被动过", "一个字节都没动" in _recon)
        check("  扫不到靶子时给人话（不是空白、也不是假 ✓）",
              "还没告诉我它在哪儿" in (got.get("reconFail") or ""),
              str(got.get("reconFail"))[:120])

shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- 7 真库那一份

# 交付物是**真实学习库**里的那个专题（不是测试沙箱里的）。
# 这一条只查"在不在、结构对不对"，不写它 —— 免得测试去动用户的库。
try:
    import libroot  # noqa: E402
    REAL = libroot.resolve(PROJ)
    real_units = T.units_of(REAL, TOPIC)
    check("★ 真实学习库里「架构设计」专题已就位（8 单元）",
          len(real_units) == 8, f"{REAL} → {len(real_units)} 单元")
    check("  真实库里它**没有** source.json（是专题，不是课程）",
          not os.path.isfile(os.path.join(REAL, TOPIC, ".ledger", "source.json")))
except Exception as e:  # noqa: BLE001
    check("  真实学习库检查", False, f"{type(e).__name__}: {e}")

shutil.rmtree(LIB, ignore_errors=True)
shutil.rmtree(os.path.join(PROJ, ".tmp-topic-test"), ignore_errors=True)

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
