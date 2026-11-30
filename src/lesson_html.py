# -*- coding: utf-8 -*-
"""HTML 课程生成器 —— 把一节知识点变成**可交互的网页**，而不是要读的 Markdown。

## 为什么不沿用 Markdown 笔记（真实事故）

用户库里有 122 篇知识点 Markdown 笔记、267 个手写批注位，
**一个字都没写过、一篇都没读过**。同期他在逐页精读器里框选提问 12 次。

结论不是"他不想学"，是**形态错了**：
Markdown 把答案直接摊开 → 你读完就以为自己会了（评论区那句「虚假的自信」）；
网页可以**先问你、等你答、再揭晓**，这才是检索练习（retrieval practice）。

## 一节的组织（用户确认：以问题为第一等公民）

    先问 → 你答 → 想看再看展开（要点 + 原片那一页）→ 对照 → 自评「会/不会」

自评不是走过场：它是**唯一能自动产出的学习记录**。
用户的"今日学习清单"被砍掉了，根因就是系统没有任何"你学过什么、掌握到哪"的数据；
自评把这份数据补上，而且不需要他手工打卡。

## 设计约束

- **单文件、离线、双击即开**：不引 CDN、不依赖 Obsidian 插件、不要求起服务。
- **幂等**：同样的输入生成字节一致的 HTML。
- **不碰用户的库**：只写 `<课程>/lessons/`，那是程序独占目录（和 notes/ 同级）。
"""
from __future__ import annotations

import html
import mathtext
import os
import re

from ledger import atomic_write_text

#: 一节课最多放几个知识点（太多就不是一课了）
MAX_KCS = 6

#: 自评的两种状态
GRADED_OK = "ok"
GRADED_NO = "no"

#: 课型（对应用户的两条管道 + 一个前置的"过课件"）
#: - MODE_SURVEY（过课件）：**先看原件**，划线 + 提问，不出题、不给答案
#: - MODE_ASK  （记忆型，如生物）：先问 → 你答 → 看答案   （检索练习）
#: - MODE_TEACH（数理，如物理）：先教 → 你记 → 考你 → 你手写答（有过程）
MODE_SURVEY = "survey"
MODE_ASK = "ask-first"
MODE_TEACH = "teach-first"
MODES = (MODE_SURVEY, MODE_ASK, MODE_TEACH)


# ---------------------------------------------------------------- 工具

def esc(s: object) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def safe_filename(name: str) -> str:
    """把部分名变成安全文件名（去掉 Windows 非法字符）。"""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", str(name or "").strip())
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s or "lesson"


def topo_order(kcs: list[dict]) -> list[dict]:
    """按依赖顺序排（前置在前）。环或缺失一律退化为原顺序，不炸。

    为什么要有：一节课里的知识点必须**先讲地基**。
    直接按页序排会在"前置还没出现就先问它"的地方卡住。
    """
    by_id = {k["id"]: k for k in kcs}
    ids = [k["id"] for k in kcs]
    out: list[str] = []
    state: dict[str, int] = {}      # 0=访问中 1=已完成

    def visit(i: str) -> None:
        if state.get(i) == 1:
            return
        if state.get(i) == 0:       # 环：放弃排序，直接收
            return
        state[i] = 0
        for d in by_id[i].get("deps") or []:
            if d in by_id:
                visit(d)
        state[i] = 1
        out.append(i)

    for i in ids:
        visit(i)
    return [by_id[i] for i in out if i in by_id]


def kcs_of_part(chapter: dict, part: str) -> list[dict]:
    """取某个「部分」下的知识点，按依赖排序，**超过一节课就切成多节**。

    ★ 回归（真实事故）：早先这里直接按上限截断 —— 生物 66 个知识点、5 个部分，
    结果只生成了 30 个，**36 个被静默丢掉**（物理也丢了 8 个）。
    产出少了一半点都不报错，这种"看起来正常的丢数据"最危险。
    正确做法：一节装不下就拆成 1/2、2/2，一个都不许少（见 split_lessons）。
    """
    picked = [k for k in chapter.get("kcs", []) if (k.get("part") or "") == part]
    if not picked:
        return []
    return topo_order(picked)


def split_lessons(ordered: list[dict], limit: int = MAX_KCS) -> list[list[dict]]:
    """把一串（已排好序的）知识点切成若干节，保证**一个都不丢**。"""
    if not ordered:
        return []
    n = max(1, limit)
    return [ordered[i:i + n] for i in range(0, len(ordered), n)]


def lesson_names(part: str, n_chunks: int) -> list[str]:
    """一节时用原名；拆成多节时标 1/2、2/2（文件名与标题都用它）。"""
    if n_chunks <= 1:
        return [part]
    return [f"{part}（{i}/{n_chunks}）" for i in range(1, n_chunks + 1)]


# ---------------------------------------------------------------- 渲染

_CSS = """
:root{
  --bg:#fbfaf7; --fg:#1f2328; --dim:#6b7280; --line:#e5e3dd;
  --card:#fff; --acc:#2f6f4e; --acc2:#eef5f0; --warn:#b45309; --ok:#15803d;
  --shadow:0 1px 2px rgba(0,0,0,.05),0 8px 24px -12px rgba(0,0,0,.18);
}
@media (prefers-color-scheme:dark){
  :root{ --bg:#16181c; --fg:#e8e6e3; --dim:#9aa0a6; --line:#2c3036;
         --card:#1e2126; --acc:#7fc9a0; --acc2:#1d2a23; --shadow:none; }
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
  font:16px/1.75 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;}
.wrap{max-width:820px;margin:0 auto;padding:32px 20px 96px}
a{color:var(--acc)}
header.top{border-bottom:1px solid var(--line);padding-bottom:20px;margin-bottom:28px}
.crumb{font-size:13px;color:var(--dim);letter-spacing:.02em}
h1{font-size:27px;line-height:1.35;margin:8px 0 12px}
.goal{background:var(--acc2);border-left:3px solid var(--acc);border-radius:0 8px 8px 0;
  padding:12px 16px;font-size:15px;margin:14px 0}
.goal b{color:var(--acc)}
.bar{height:6px;background:var(--line);border-radius:99px;overflow:hidden;margin-top:16px}
.bar>i{display:block;height:100%;width:0;background:var(--acc);transition:width .3s}
.stat{font-size:13px;color:var(--dim);margin-top:8px;display:flex;justify-content:space-between}

section.kc{background:var(--card);border:1px solid var(--line);border-radius:14px;
  padding:22px 24px;margin:22px 0;box-shadow:var(--shadow)}
.kcno{font-size:12px;color:var(--dim);letter-spacing:.08em;text-transform:uppercase}
section.kc h2{font-size:20px;margin:6px 0 16px;line-height:1.4}
.tag{display:inline-block;font-size:12px;padding:1px 9px;border-radius:99px;
  background:var(--acc2);color:var(--acc);margin-left:8px;vertical-align:2px}
.tag.hub{background:#fff4e5;color:var(--warn)}
@media (prefers-color-scheme:dark){.tag.hub{background:#33260f}}

.q{border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:14px 0;
  background:var(--bg)}
.q .ask{font-weight:600;margin-bottom:10px}
.q .ask::before{content:"❓ ";color:var(--acc)}
textarea{width:100%;min-height:66px;padding:10px 12px;border:1px solid var(--line);
  border-radius:8px;background:var(--card);color:var(--fg);font:inherit;font-size:15px;
  resize:vertical}
textarea:focus{outline:2px solid var(--acc);outline-offset:1px;border-color:transparent}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:10px}
button{font:inherit;font-size:14px;padding:7px 15px;border-radius:8px;cursor:pointer;
  border:1px solid var(--line);background:var(--card);color:var(--fg)}
button:hover{border-color:var(--acc);color:var(--acc)}
button.primary{background:var(--acc);border-color:var(--acc);color:#fff}
button.primary:hover{opacity:.9;color:#fff}
button.on-ok{background:var(--ok);border-color:var(--ok);color:#fff}
button.on-no{background:var(--warn);border-color:var(--warn);color:#fff}
button.on-mid{background:#6b7280;border-color:#6b7280;color:#fff}

/* 选中答案里的词 → 浮出「问这个」。
   ★ 用户真实的行为是「框选一段 + 提问」（他在逐页精读器里就这么干了 12 次），
   而不是对着空文本框打字。所以提问入口必须长在**答案的文字上**。 */
#askpop{position:absolute;display:none;z-index:60}
#askpop.on{display:block}
#askpop button{background:var(--acc);color:#fff;border-color:var(--acc);
  box-shadow:0 4px 14px rgba(0,0,0,.25);font-size:13px;padding:6px 12px;max-width:320px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.answer::selection,.answer *::selection,ul.points li::selection{background:var(--acc);
  color:#fff}
.selchip{display:inline-block;background:var(--acc2);color:var(--acc);border-radius:6px;
  padding:1px 7px;font-size:13px;margin-right:6px}

/* ---- 数理管道：先教后考 + 手写作答 ----------------------------------------
   用户原话：「你教授我——我记笔记——你出题考我——我用平板做答，有过程」。
   所以数理知识点的讲解**默认展开**（先教），作答区是**贴手写**而不是打字。 */
section.kc.teach h2{margin-bottom:8px}
.lesson-note{font-size:14px;color:var(--dim);margin:6px 0 14px}
.teachbox{border:1px solid var(--line);border-radius:10px;padding:14px 16px;
  margin:14px 0;background:var(--bg)}
.teachbox .lb{font-size:12px;color:var(--dim);letter-spacing:.06em;margin-bottom:8px}
.drop{border:2px dashed var(--line);border-radius:10px;padding:16px;text-align:center;
  color:var(--dim);font-size:14px;cursor:pointer;background:var(--bg);margin-top:10px}
.drop:hover,.drop.over{border-color:var(--acc);color:var(--acc)}
.drop input{display:none}
.shot{margin-top:12px;position:relative}
.shot img{max-width:100%;border:1px solid var(--line);border-radius:8px;cursor:zoom-in;
  display:block;background:#fff}
.shot .del{position:absolute;top:6px;right:6px;font-size:12px;padding:3px 9px;
  background:rgba(0,0,0,.6);color:#fff;border:0;border-radius:6px;cursor:pointer}
.shot .del:hover{background:rgba(180,0,0,.85);color:#fff}
.shotnote{width:100%;margin-top:6px;padding:7px 10px;border:1px solid var(--line);
  border-radius:8px;background:var(--card);color:var(--fg);font:inherit;font-size:14px}
.shotnote:focus{outline:2px solid var(--acc);outline-offset:1px;border-color:transparent}

/* 你在过课件时自己划过的线 —— 与程序判定的"必须掌握/枢纽"并列显示 */
.minebadge{background:#fff8e6;border:1px solid #f0d9a0;border-radius:8px;
  padding:7px 12px;font-size:13px;margin:10px 0;color:#8a6d1f}
@media (prefers-color-scheme:dark){.minebadge{background:#33290f;border-color:#5c4a1a;
  color:#e0c675}}
.minebadge b{color:#b45309}
.mineq{font-size:13px;color:var(--acc);margin:4px 0 0 14px}
.hint{font-size:13px;color:var(--dim)}
.answer{display:none;margin-top:12px;padding:12px 14px;border-left:3px solid var(--acc);
  background:var(--acc2);border-radius:0 8px 8px 0;font-size:15px}
.answer.show{display:block}
.answer .lb{font-size:12px;color:var(--dim);letter-spacing:.06em;text-transform:uppercase}
.answer ol{margin:8px 0 0;padding-left:22px}
.answer li{margin:5px 0}
.graded{font-size:13px;margin-left:auto}

figure{margin:18px 0}
figure img{width:100%;border:1px solid var(--line);border-radius:10px;cursor:zoom-in;
  display:block;background:#fff}
figcaption{font-size:13px;color:var(--dim);margin-top:6px;text-align:center}
ul.points{margin:14px 0 0;padding-left:20px}
ul.points li{margin:7px 0}

details.expand{margin-top:14px;border-top:1px dashed var(--line);padding-top:12px}
details.expand>summary{cursor:pointer;font-size:14px;color:var(--acc);list-style:none}
details.expand>summary::-webkit-details-marker{display:none}
details.expand>summary::before{content:"▸ "}
details.expand[open]>summary::before{content:"▾ "}

section.askbox{background:var(--card);border:1px solid var(--line);border-radius:14px;
  padding:22px 24px;margin:26px 0;box-shadow:var(--shadow)}
section.askbox h2{font-size:18px;margin:0 0 6px}
.mine{margin-top:14px}
.mine .item{border-left:3px solid var(--acc);padding:6px 0 6px 12px;margin:8px 0;
  font-size:14px;white-space:pre-wrap}
footer{color:var(--dim);font-size:13px;text-align:center;margin-top:40px;
  border-top:1px solid var(--line);padding-top:18px}

#lb{position:fixed;inset:0;background:rgba(0,0,0,.88);display:none;z-index:99;
  cursor:zoom-out;padding:24px}
#lb.on{display:flex;align-items:center;justify-content:center}
#lb img{max-width:100%;max-height:100%;border-radius:8px}
"""

_JS = """
(function(){
  var KEY = "c2md:" + document.body.dataset.lesson;
  var st = {};
  try { st = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch(e) { st = {}; }
  function save(){
    try { localStorage.setItem(KEY, JSON.stringify(st)); } catch(e) {}
  }
  var GRADE_CLASS = { ok: "on-ok", mid: "on-mid", no: "on-no" };
  var GRADE_TEXT  = { ok: "✅ 已标记：会", mid: "🤔 已标记：不确定", no: "❌ 已标记：不会" };

  var total = document.querySelectorAll(".q").length;
  var bar = document.querySelector(".bar > i");
  var txt = document.querySelector(".stat .done");

  function refresh(){
    var n = 0;
    document.querySelectorAll(".q").forEach(function(q){
      var g = st[q.dataset.q];
      if (g) n++;
      q.querySelectorAll("button[data-grade]").forEach(function(b){
        b.classList.toggle(GRADE_CLASS[b.dataset.grade] || "on-no",
                           g === b.dataset.grade);
      });
      var lab = q.querySelector(".graded");
      if (lab) lab.textContent = GRADE_TEXT[g] || "";
    });
    if (bar) bar.style.width = (total ? Math.round(n * 100 / total) : 0) + "%";
    if (txt) txt.textContent = n + " / " + total + " 题已自评";
    renderShots();
    renderMine();
  }

  // ---- 选中答案里的词 → 提问 -------------------------------------------------
  // 用户真实的行为是「框选一段 + 提问」（他在逐页精读器里就这么干了 12 次），
  // 而不是对着空文本框打字。所以提问入口必须长在**答案的文字上**。
  var pop = document.createElement("div");
  pop.id = "askpop";
  pop.innerHTML = '<button type="button" id="askpopbtn"></button>';
  document.body.appendChild(pop);

  function hidePop(){ pop.classList.remove("on"); }
  function showPop(x, y, text, secId, kcLabel){
    var b = pop.querySelector("button");
    b.textContent = "问这个：「" + (text.length > 16 ? text.slice(0, 16) + "…" : text) + "」";
    pop.dataset.text = text; pop.dataset.sec = secId; pop.dataset.kc = kcLabel;
    pop.style.left = Math.max(8, Math.min(x, window.innerWidth - 260)) + "px";
    pop.style.top  = (y + window.scrollY + 10) + "px";
    pop.classList.add("on");
  }

  document.addEventListener("mouseup", function(e){
    if (e.target.closest && e.target.closest("#askpop")) return;
    setTimeout(function(){
      var sel = window.getSelection();
      var t = sel ? String((window.MathText ? window.MathText.selectionSource(sel) : sel.toString()) || "").replace(/\\s+/g, " ").trim() : "";
      if (!t || t.length < 2 || t.length > 300) { hidePop(); return; }
      var node = sel.anchorNode;
      var el = node && node.nodeType === 1 ? node : (node && node.parentElement);
      if (!el || !el.closest) { hidePop(); return; }
      // 只在「知识点区」里允许框选提问，避免在页头/追问区乱弹
      var sec = el.closest("section.kc");
      if (!sec || sec.id === "wrapup") { hidePop(); return; }
      var q = el.closest(".q");
      var h2 = sec.querySelector("h2");
      pop.dataset.qid = q ? (q.dataset.q || "") : "";
      showPop(e.clientX, e.clientY, t, sec.id, h2 ? h2.textContent.trim() : "");
    }, 10);
  });

  document.addEventListener("mousedown", function(e){
    if (!e.target.closest || !e.target.closest("#askpop")) hidePop();
  });

  // 点了「问这个」→ 把选中的词**带进追问框**（保留出处），光标定位好等用户补一句话。
  // 不是替他生成问题：他自己在精读器里也是「框选 + 自己打字」。
  function takeSelection(){
    var text = pop.dataset.text || "";
    var kc = pop.dataset.kc || "";
    if (!text) return;
    var box = document.querySelector("#asktext");
    var cur = (box.value || "").trim();
    var prefix = "关于「" + text + "」（" + kc + "）：";
    box.value = cur ? (cur + "\\n" + prefix) : prefix;
    hidePop();
    box.scrollIntoView({ behavior: "smooth", block: "center" });
    setTimeout(function(){
      box.focus();
      try { box.setSelectionRange(box.value.length, box.value.length); } catch(err) {}
    }, 260);
  }

  // ---- 导出：数据不能困在浏览器里 -------------------------------------------
  // 自评是「下一步学什么」的唯一数据来源（Q17 决定先攒数据），
  // 而 localStorage 出不去。给一个导出按钮，落到下载目录再由程序并回账本。
  function exportLog(){
    var lesson = document.body.dataset.lesson || "lesson";
    var out = { lesson: lesson, title: document.title, mode: document.body.dataset.mode || "",
                exported_at: new Date().toISOString(),
                grades: {}, answers: {}, asks: st.__asks || [] };
    document.querySelectorAll(".q").forEach(function(q){
      var id = q.dataset.q;
      if (st[id]) out.grades[id] = st[id];
      var ta = q.querySelector("textarea");
      var v = ta && ta.value ? ta.value.trim() : "";
      if (v) out.answers[id] = v;
    });
    // 解答图：一个列表，每张带可选标注（"这张是哪几题"）
    var sp = shots();
    if (sp.length) out.shots = sp;
    var blob = new Blob([JSON.stringify(out, null, 1)], { type: "application/json" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "study-" + lesson.replace(/[^0-9A-Za-z\\u4e00-\\u9fff]+/g, "_") + ".json";
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    setTimeout(function(){ URL.revokeObjectURL(a.href); }, 2000);
    var b = document.querySelector("#expbtn");
    if (b) { b.textContent = "已导出（在你浏览器下载目录）";
             setTimeout(function(){ b.textContent = "导出我的作答"; }, 2000); }
  }

  document.addEventListener("click", function(e){
    var t = e.target;
    if (!t.dataset) { t = t.parentElement || t; }
    if (t.id === "askpopbtn" || (t.closest && t.closest("#askpop"))){
      takeSelection(); return;
    }
    if (t.dataset && t.dataset.reveal !== undefined){
      var a = t.closest(".q").querySelector(".answer");
      a.classList.toggle("show");
      t.textContent = a.classList.contains("show") ? "收起答案" : "看答案";
      return;
    }
    if (t.dataset && t.dataset.grade){
      var q = t.closest(".q");
      var qid = q.dataset.q;
      st[qid] = (st[qid] === t.dataset.grade) ? null : t.dataset.grade;
      var nowGrade = st[qid];
      if (!nowGrade) delete st[qid];
      save(); refresh();
      // ★ 错题本的 **A 档入口**（判据 ../../.ai-memory/mistakes-req.md Q3）：
      //   点 ❌/🤔 的**同时**告诉服务端，它会往错题本里落一条骨架（题面从账本现取，
      //   不调模型）；点 ✅ 与「取消标记」都不发 —— **不擅自删**他自己本子里的东西。
      //   注意：这一段脚本是**独立的 IIFE**（跟过课件页的 `srvPost` 互相看不见 ——
      //   本项目因为跨 <script> 块调函数死过一次，见 _NET_JS 顶上的注释），
      //   所以这里直接 fetch。服务没在跑（双击打开的页面）时静默失败，本地自评照旧。
      if (nowGrade === "no" || nowGrade === "mid"){
        var at = new Date().toISOString().slice(0,16).replace("T"," ");
        try {
          fetch("/api/grade", { method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({
                                  course: document.body.dataset.course
                                          || window.__COURSE__ || "",
                                  at: at, mode: document.body.dataset.mode || "",
                                  lesson: document.body.dataset.lesson,
                                  qid: qid, grade: nowGrade }) })
            .then(function(r){ return r.json(); })
            .then(function(j){
              var lab = q.querySelector(".graded");
              if (j && j.ok && lab){
                lab.textContent = (GRADE_TEXT[nowGrade] || "") + " · 已进错题本";
              }
            }).catch(function(){});
        } catch(e){}
      }
      return;
    }
    if (t.id === "addask"){
      var box = document.querySelector("#asktext");
      var v = (box.value || "").trim();
      if (!v) { box.focus(); return; }
      var list = st.__asks || (st.__asks = []);
      list.push({ q: v, t: new Date().toISOString().slice(0,16).replace("T"," ") });
      box.value = ""; save(); renderMine();
      return;
    }
    if (t.id === "copyask"){
      var list = st.__asks || [];
      var text = list.map(function(x){ return "- " + x.q; }).join("\\n");
      if (!text) return;
      if (navigator.clipboard) navigator.clipboard.writeText(text);
      t.textContent = "已复制"; setTimeout(function(){ t.textContent = "复制全部"; }, 1200);
      return;
    }
    if (t.id === "expbtn" || t.id === "expbtn2"){ exportLog(); return; }
    if (t.dataset && t.dataset.delshot){
      var arr = shots();
      arr.splice(parseInt(t.dataset.delshot, 10), 1);
      save(); renderShots();
      return;
    }
    if (t.closest && t.closest("[data-drop]")){
      var inp = t.closest("[data-drop]").querySelector("input[type=file]");
      if (inp) inp.click();
      return;
    }
    if (t.tagName === "IMG" && t.closest("figure")){
      var lb = document.querySelector("#lb");
      lb.querySelector("img").src = t.src; lb.classList.add("on");
      return;
    }
    if (t.id === "lb" || (t.closest && t.closest("#lb"))){
      document.querySelector("#lb").classList.remove("on");
    }
  });

  // ---- 手写解答贴图（数理管道）---------------------------------------------
  // 用户原话：「我用平板做答，**有过程**」。数学物理的解答打字打不出来，
  // 而且**过程本身就是要被看见的东西** —— 所以作答区是贴图，不是文本框。
  //
  // 图存在 localStorage（base64）。有 5MB 上限，所以先压到 ≤1400px / JPEG，
  // 并在接近上限时明确提示先导出，而不是悄悄丢数据。
  var SHOT_BUDGET = 4.2 * 1024 * 1024;

  function usedBytes(){
    var n = 0;
    (st.__shots || []).forEach(function(it){
      n += String(it.d || "").length + String(it.n || "").length;
    });
    return n;
  }

  function shrink(file, cb){
    var fr = new FileReader();
    fr.onload = function(){
      var im = new Image();
      im.onload = function(){
        var max = 1400, w = im.width, h = im.height;
        if (w > max || h > max){
          var s = Math.min(max / w, max / h);
          w = Math.round(w * s); h = Math.round(h * s);
        }
        var cv = document.createElement("canvas");
        cv.width = w; cv.height = h;
        cv.getContext("2d").drawImage(im, 0, 0, w, h);
        cb(cv.toDataURL("image/jpeg", 0.72));
      };
      im.onerror = function(){ cb(null); };
      im.src = fr.result;
    };
    fr.onerror = function(){ cb(null); };
    fr.readAsDataURL(file);
  }

  // ★ 全部解答**一次传完**（用户原话：「我希望所有问题我可以在最后一次上传，
  //   每个问题平板导出很烦很影响效率」）。所以不是每题一个上传框，
  //   而是页面末尾一个统一区，图存成**一个列表**，每张可选用文字标一下对应哪几题。
  function shots(){ return st.__shots || (st.__shots = []); }

  function addShot(dataUrl, note){
    if (!dataUrl) return;
    if (usedBytes() + dataUrl.length > SHOT_BUDGET){
      alert("本机存储快满了（浏览器 5MB 上限）。先点「导出我的作答」把已贴的图导出去，再继续。");
      return;
    }
    shots().push({ d: dataUrl, n: note || "" });
    save(); renderShots();
  }

  function renderShots(){
    var box = document.querySelector("#shotlist");
    if (!box) return;
    var list = shots();
    box.innerHTML = "";
    list.forEach(function(it, i){
      var wrap = document.createElement("div");
      wrap.className = "shot";
      var im = document.createElement("img");
      im.src = it.d; wrap.appendChild(im);
      var del = document.createElement("button");
      del.className = "del"; del.textContent = "删掉这张";
      del.dataset.delshot = String(i);
      wrap.appendChild(del);
      // 可选的标注：不强制对应，他在纸上自己会写题号
      var cap = document.createElement("input");
      cap.type = "text"; cap.className = "shotnote";
      cap.placeholder = "这张是哪几题？（可不填）";
      cap.value = it.n || "";
      cap.dataset.shotnote = String(i);
      wrap.appendChild(cap);
      box.appendChild(wrap);
    });
    var c = document.querySelector("#shotcount");
    if (c) c.textContent = list.length ? ("已贴 " + list.length + " 张") : "";
  }

  function handleFiles(files){
    var n = (files || []).length;
    Array.prototype.forEach.call(files || [], function(f){
      if (!f || !/^image\\//.test(f.type || "")) return;
      shrink(f, function(u){ addShot(u, ""); });   // 注意：不传题号，一次全收
    });
    var tip = document.querySelector("#shottip");
    if (tip && n) tip.textContent = "正在处理 " + n + " 张…";
  }

  // 拖进来 / 粘进来
  document.addEventListener("dragover", function(e){
    var d = e.target.closest && e.target.closest("[data-drop]");
    if (!d) return;
    e.preventDefault(); d.classList.add("over");
  });
  document.addEventListener("dragleave", function(e){
    var d = e.target.closest && e.target.closest("[data-drop]");
    if (d) d.classList.remove("over");
  });
  document.addEventListener("drop", function(e){
    var d = e.target.closest && e.target.closest("[data-drop]");
    if (!d) return;
    e.preventDefault(); d.classList.remove("over");
    handleFiles(e.dataTransfer && e.dataTransfer.files);
  });

  document.addEventListener("paste", function(e){
    var items = (e.clipboardData && e.clipboardData.items) || [];
    var files = [];
    for (var i = 0; i < items.length; i++){
      if (items[i].kind === "file"){
        var f = items[i].getAsFile(); if (f) files.push(f);
      }
    }
    if (!files.length) return;
    if (!document.querySelector("[data-drop]")) return;   // 记忆型课没有上传区
    e.preventDefault();
    handleFiles(files);
  });

  document.addEventListener("change", function(e){
    var inp = e.target;
    if (inp && inp.type === "file" && inp.closest && inp.closest("[data-drop]")){
      handleFiles(inp.files);
      inp.value = "";     // 允许再次选同一张
    }
    if (inp && inp.dataset && inp.dataset.shotnote !== undefined){
      var list = shots();
      var i = parseInt(inp.dataset.shotnote, 10);
      if (list[i]) { list[i].n = inp.value; save(); }
    }
  });

  function renderMine(){
    var box = document.querySelector("#minelist");
    if (!box) return;
    var list = st.__asks || [];
    box.innerHTML = "";
    list.forEach(function(x){
      var d = document.createElement("div");
      d.className = "item"; d.textContent = "· " + x.q;
      box.appendChild(d);
    });
    var c = document.querySelector("#askcount");
    if (c) c.textContent = list.length ? ("已记下 " + list.length + " 条") : "";
  }

  document.addEventListener("keydown", function(e){
    if (e.key === "Escape"){ hidePop();
      document.querySelector("#lb").classList.remove("on"); }
  });

  refresh();
})();
"""


# ---------------------------------------------------------------- 过课件（MODE_SURVEY）
#
# 用户原话：「我还想集成原本那个看课件问问题 —— 我希望我可以**先看课件，划线记笔记
# 问问题**，之后经历现在的流程」。
#
# 为什么这一步重要（有行为数据支撑）：
#   他真实做的只有两件事 —— 框选提问 12 次、平板手写 14/17 页；
#   而我产出的 122 篇 Markdown 笔记、267 个要打字的批注位，**他一个字都没用过**。
#   所以我一直在让他做他不做的事。"先看原件 + 划线 + 提问"才是他的真实动作。
#
# 关键技术决定：**课件页是图片，选不中文字** —— 所以划线只能是**在图上拖一个矩形**。
# 这恰好就是他框选提问的同一个动作，肌肉记忆直接复用：
#     拖一个框        = 标记「这里重要」（零成本，所以他真的会做）
#     框上再点 ❓     = 提问「这里我不懂」（要打字，所以会少很多）
# 两种信号都记下来 —— 划线数量远多于提问，是更密的信号。

#: 所有页面共用的一段：探测本地服务、直写账本、阶梯式追问。
#:
#: 用户原话：「**什么意思，我导出了之后需要做什么**，我希望这是一键式的，
#: 同时**交互式必须要做**」。两句话是同一个根因：离线页面只能"导出再手动导入"，
#: 而交互式追问（AI 反问 → 你答 → 它再答）**必须有人在线**。
#: 所以：服务在 → 直写 + 真追问；服务不在 → 退回导出（离线仍可用，不强依赖）。
_NET_JS = """
  // ★ 自己带一个转义函数：两个 <script> 块是**各自独立的 IIFE**，互相看不见。
  //   实测事故：这里用了另一个块里的 `esc(...)` → ReferenceError →
  //   AI 的回复渲染到一半就抛错，看起来就是"回复消失了"。
  function esc(s){
    return String(s == null ? "" : s).replace(/[&<>"]/g, function(c){
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c];
    });
  }

  // ---- 本地服务：在了就一键式，不在就退回导出 ----
  var SRV = { on: false, note: "", checking: false, probe: 0 };
  window.__srv = SRV;

  function srvBadge(){
    var b = document.getElementById("srvbadge");
    if (!b) return;
    b.dataset.state = SRV.checking ? "checking" : (SRV.on ? "connected" : "offline");
    if (SRV.checking){
      b.textContent = "正在检查本地连接，输入已保留…";
    } else if (SRV.on){
      b.textContent = "本地已连接";
      b.style.background = "#e7f5ec"; b.style.color = "#15803d";
    } else {
      b.textContent = "○ " + (SRV.note || "本地服务暂未连接") + "；输入已保留，点发送可重新检查连接。";
      b.style.background = "#fff4e5"; b.style.color = "#b45309";
    }
  }

  function srvPing(cb){
    var id = SRV.probe = (SRV.probe || 0) + 1, settled = false;
    var controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    SRV.checking = true; srvBadge();
    function done(on, note){
      if (settled) return;
      settled = true; clearTimeout(t);
      if (id !== SRV.probe) return;
      SRV.on = on; SRV.note = note || ""; SRV.checking = false;
      srvBadge(); if (cb) cb();
    }
    var t = setTimeout(function(){
      done(false, "本地连接检查超时");
      if (controller) controller.abort();
    }, 5000);
    try {
      fetch("/api/health", { cache: "no-store", signal: controller ? controller.signal : undefined })
        .then(function(r){ if (!r.ok) throw Error("health"); return r.json(); })
        .then(function(j){
          var valid = !!(j && j.ok && j.service === "course-pipeline");
          done(valid, valid ? "" : "当前地址未返回学习库服务身份");
        }).catch(function(){ done(false, "暂时无法连接本地学习库"); });
    } catch(e){ done(false, "暂时无法连接本地学习库"); }
  }

  function srvPost(path, obj, cb){
    if (!SRV.on) return false;
    var settled = false;
    var controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    function done(j){
      if (settled) return;
      settled = true; clearTimeout(t); if (cb) cb(j);
    }
    function lost(){
      SRV.on = false; SRV.note = "本次请求连接中断"; srvBadge();
      done({ok:false, code:"service_network", result_unknown:true,
        msg:"本次连接中断，问题已保留。请求可能已到达，可刷新当前页查看结果；不会自动重发。"});
    }
    var t = setTimeout(function(){
      done({ok:false, code:"request_timeout", result_unknown:true,
        msg:"本次请求等待超时，结果可能仍在生成。问题已保留，可刷新当前页查看结果；不会自动重发。"});
      if (controller) controller.abort();
    }, 390000);
    try {
      fetch(path, { method: "POST", headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(obj), signal: controller ? controller.signal : undefined })
        .then(function(r){ return r.json(); })
        .then(done)
        .catch(function(){ if (!settled) lost(); });
      return true;
    } catch(e){ lost(); return true; }
  }

  function appendAnswerSource(turn, source){
    if (!source || !Number.isInteger(source.page) || source.page < 1) return;
    var target;
    try { target = new URL(source.url, location.origin); } catch(e){ return; }
    if (target.origin !== location.origin || !target.pathname.startsWith("/_study/") ||
        !/^[a-f0-9]{64}$/.test(target.searchParams.get("source_sha256") || "") ||
        target.hash !== "#p" + source.page) return;
    var row = document.createElement("div"), link = document.createElement("a");
    link.href = target.href;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = "本轮课件材料 · 第 " + source.page + " 页";
    row.appendChild(link);
    turn.appendChild(row);
  }
  function renderReaderAnswer(turn, text, source, origin){
    var copy = document.createElement('div');
    copy.className = 'answer-copy'; copy.textContent = text;
    turn.replaceChildren(copy);
    appendAnswerSource(turn, source);
    if (origin.turnKey && window.__readerAnswerBranch){
      turn.dataset.turnKey = origin.turnKey;
      window.__readerAnswerBranch(turn, copy, origin);
    }
  }

  // ---- 阶梯式追问（默认不直接给答案）-----------------------------------------
  // 抄 Flagrare/llm-tutor 的五级提示阶梯：先反问他该往哪想；连续卡壳 3 次、
  // 或明说「别问了直接讲」，才给完整讲解，且给完必须再问一个反向验证题。
  function ladderAsk(ctx, box, question, mk){
    // box 参数保留但不再用：对话流固定在侧栏 #ladderflow 里
    // mk = 这次问的是哪个框（拖完自动指向它）。AI 的回话会写回它，悬停就能看。
    var flow = document.getElementById("ladderflow");
    var q = (question || "").trim();
    if (!q) return;
    if (ctx.first === undefined) ctx.first = q;
    // ★ 这段对话属于哪一段（子对话编号）？
    //   用户原话：「我希望制作成**子对话**的形式……可以之后再调出来读」。
    //   ① 点了「接着问」→ 就用指定的那一段；② 调用方给了 → 用它；
    //   ③ 框了某个框 → 那个框就是一段对话（以后问同一个框，还是接在这一段上）；
    //   ④ 都没有 → 新开一段。
    var tid = ctx.tid || (window.__curSid === ctx.session ? window.__resumeTid : '') || "";
    if (!tid && mk && mk.r && mk.r.length >= 4){
      tid = "m" + (mk.p || 0) + "-" + Math.round(mk.r[0]) + "_"
            + Math.round(mk.r[1]) + "_" + Math.round(mk.r[2]) + "_"
            + Math.round(mk.r[3]);
    }
    if (!tid && window.__curTid && window.__curSid === ctx.session) tid = window.__curTid;
    if (!tid) tid = "t" + (ctx.page || 0) + "-" + Date.now().toString(36);
    window.__resumeTid = ""; window.__resumeTitle = "";
    window.__curTid = tid; window.__curSid = ctx.session;
    window.__pendingTids = window.__pendingTids || {};

    // 换了一段对话 → 把面板清空重开（前面那段账本里还在，侧栏随时能翻回来）
    if (flow.dataset.tid !== tid){
      flow.innerHTML = "";
      flow.dataset.tid = tid;
      var fh = document.createElement("div");
      fh.className = "turn ctx";
      fh.textContent = "第 " + (ctx.page || "?") + " 页 · 这一段对话";
      flow.appendChild(fh);
    }
    var tag = "";
    if (mk){
      var all = (typeof marks === "function") ? marks() : [];
      var idx = all.indexOf(mk);
      var no = 0;
      for (var k = 0; k <= idx && idx >= 0; k++){ if (all[k] && all[k].q) no++; }
      tag = "框" + Math.max(1, no) + " · 第 " + (mk.p || "?") + " 页";
    }
    var mine = document.createElement("div");
    mine.className = "turn me";
    mine.innerHTML = (tag ? '<span class="jump" data-gopage="' + (mk.p || 1) + '">'
                            + tag + "</span><br>" : "") + esc(q);
    flow.appendChild(mine);
    var wait = document.createElement("div");
    wait.className = "turn ai"; wait.textContent = "…";
    flow.appendChild(wait);
    var pendingKey = ctx.page + ":" + tid;
    window.__pendingTids[pendingKey] = {mine:mine, wait:wait};
    if (window.__updateReaderContext) window.__updateReaderContext();
    var scroller = document.getElementById("explain-scroll") || flow;
    scroller.scrollTop = scroller.scrollHeight;
    var request = {
      course: window.__COURSE__ || "", session: ctx.session,
      lesson: document.body.dataset.lesson || "",
      page: ctx.page, selection: ctx.selection || "",
      rect: ctx.rect || [0, 0, 100, 100],
      learning_mode: ctx.learningMode || "explain",
      question: q, page_text: ctx.pageText || "",
      request_id: ctx.requestId || "", attach_image: ctx.attachImage,
      tid: tid,                                   // ★ 子对话编号 —— 服务端按它记账
    };
    if (ctx.branch) request.branch = ctx.branch;
    function finish(j){
      delete window.__pendingTids[pendingKey];
      wait.textContent = j && j.ok ? j.text : (j && j.handoff ? j.msg : ("（没能问到："
        + ((j && j.msg) || "未知错误") + "）"));
      if (j && j.ok) renderReaderAnswer(wait, j.text, j.page_source, {
        page:ctx.page, tid:tid, turnKey:j.turn_key, question:q, rect:ctx.rect
      });
      if (window.__conversationResult) window.__conversationResult(tid, ctx.page, j, q, ctx.draftKey, ctx.requestId);
      // ★ ② 写回那个框：鼠标悬停在框上就能看到 AI 说了什么
      if (mk && j && j.ok){
        mk.a = j.text;
        try { localStorage.setItem(KEY, JSON.stringify(st)); } catch(e){}
        if (window.__redraw) window.__redraw();
      }
      if (j && j.ok){
        var d = document.createElement("div");
        d.className = "turn ctx";
        var visual = j.visual_context || {};
        d.textContent = (visual.omitted ? "本轮仅发送文字" : (visual.ok
          ? "本轮已附上原图"
          : "本次未附上原图：" + (visual.msg || "只依据文字回答")))
          + (j.saved === false ? " · 对话保存失败，请复制保留回答"
              + (j.save_diagnostic_id ? " · 诊断编号：" + j.save_diagnostic_id : "") : "");
        if (wait.parentNode) wait.parentNode.insertBefore(d, wait.nextSibling);
      }
      if (j && j.ok && j.saved && (j.img_query || j.reader_figure) && request.request_id){
        requestAnswerFigure(request, wait);
      }
      if (wait.parentNode === flow) scroller.scrollTop = scroller.scrollHeight;
      if (j && j.ok && j.tid && wait.parentNode === flow && window.__curTid === tid){
        window.__curTid = j.tid;
      }
      if (window.__updateReaderContext) window.__updateReaderContext();
      // 追问完同步当前页的选区和续问上下文。
      if (window.__reloadLadder) window.__reloadLadder();
    }
    var sent = srvPost("/api/ask", request, finish);
    if (!sent){
      delete window.__pendingTids[pendingKey];
      wait.textContent = "本地服务暂未连接，问题已保留；点发送可重新检查连接。";
      if (window.__conversationResult) window.__conversationResult(tid, ctx.page, {ok:false}, q, ctx.draftKey, ctx.requestId);
      if (window.__updateReaderContext) window.__updateReaderContext();
    }
  }

  // ---- 参考图独立加载，按原请求归位 ------------------------------------------
  var readerFigureSlots = new Map();
  function answerFigureKey(page, tid, requestId){
    return JSON.stringify([page, tid, requestId]);
  }
  function requestAnswerFigure(request, answer){
    var key = answerFigureKey(request.page, request.tid, request.request_id);
    if (readerFigureSlots.has(key)) return;
    var slot = document.createElement("div");
    readerFigureSlots.set(key, slot);
    if (readerFigureSlots.size > 32) readerFigureSlots.delete(readerFigureSlots.keys().next().value);
    if (answer.parentNode) answer.after(slot);
    function discardSlot(){
      if (readerFigureSlots.get(key) === slot) readerFigureSlots.delete(key);
      slot.remove();
    }
    var identity = {course:request.course, lesson:request.lesson, page:request.page,
                    tid:request.tid, request_id:request.request_id};
    fetch("/api/reader-figure", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify(identity), keepalive:true,
      signal:typeof AbortSignal !== "undefined" && AbortSignal.timeout ? AbortSignal.timeout(40000) : undefined
    }).then(function(r){ return r.json(); }).then(function(j){
      if (j && j.ok && (j.images || []).length){
        appendTurnFigures(slot, j.images);
      } else discardSlot();
    }).catch(discardSlot);
  }

  // 服务端记录配图及出处。模型文本只作为文本插入。
  // 一律 createElement/textContent —— **不走 innerHTML**（模型给的东西永不当代码）。
  function figureOf(it){
    var f = document.createElement("figure");
    f.className = "fig";
    var im = document.createElement("img");
    im.referrerPolicy = "no-referrer";
    if (it.kind === "remote_reference" || it.kind === "course_figure"){
      im.onerror = function(){ f.remove(); };
    }
    im.src = it.src || "";
    im.alt = it.caption || "配图";
    im.loading = "lazy";
    im.tabIndex = 0; im.role = "button";
    im.title = "点击放大阅读，保留说明与注解";
    im.onclick = function(){ if (window.__openReaderFigure) window.__openReaderFigure(it, im); };
    im.onkeydown = function(e){ if (e.key === "Enter" || e.key === " "){ e.preventDefault(); im.onclick(); } };
    var cap = document.createElement("figcaption");
    var bits = [];
    if (it.caption) bits.push(it.caption);
    if (it.kind === "generated") bits.push("AI 教学示意图 · 待核对");
    if (it.kind === "annotated") bits.push("AI 辅助标注 · 待核对");
    if (it.kind === "reference") bits.push("外部参考图 · 用户导入 · 来源待核实");
    if (it.domain) bits.push("来源：" + it.domain + (it.gate === null ? "（未经核对）" : ""));
    // ★ 许可与作者（Wikimedia API / Openverse 给的）：标出处只是底线，标许可是升级
    if (it.license) bits.push("许可：" + it.license);
    if (it.author) bits.push("作者：" + it.author);
    cap.textContent = bits.join(" · ");
    var origin = it.source_page || it.url || "";
    if (String(origin).indexOf("https://") === 0 || String(origin).indexOf("/_study/") === 0){
      var source = document.createElement("a");
      source.href = origin; source.target = "_blank"; source.rel = "noopener noreferrer";
      source.textContent = it.kind === "course_figure" ? " · 查看课件原页" : " · 查看来源";
      cap.appendChild(source);
    }
    f.appendChild(im);
    f.appendChild(cap);
    if (it.guide){
      var guide = document.createElement("p"); guide.className = "image-guide";
      guide.textContent = it.guide; f.appendChild(guide);
    }
    if ((it.notes || []).length){
      var notes = document.createElement("ol"); notes.className = "image-notes";
      (it.notes || []).forEach(function(note){
        var li = document.createElement("li");
        li.textContent = note.label + "：" + note.explanation;
        if (note.quote){
          var quote = document.createElement("blockquote");
          quote.textContent = "对应这轮讲解：“" + note.quote + "”";
          li.appendChild(quote);
        }
        notes.appendChild(li);
      });
      f.appendChild(notes);
    }
    var large = document.createElement("a"); large.href = im.src;
    large.target = "_blank"; large.rel = "noopener noreferrer"; large.textContent = "放大阅读 · 图与注解";
    large.onclick = function(e){ if (window.__openReaderFigure){ e.preventDefault(); window.__openReaderFigure(it, large); } };
    f.appendChild(large);
    if (it.original_src){
      var original = document.createElement("a"); original.href = it.original_src;
      original.target = "_blank"; original.rel = "noopener noreferrer";
      original.textContent = " · 查看原图"; f.appendChild(original);
    }
    return f;
  }
  function appendTurnFigures(parent, images){
    if (!(images || []).length) return;
    var box = document.createElement("div"); box.className = "turn figs";
    var target = box;
    if (images.length > 1){
      target = document.createElement("details");
      var summary = document.createElement("summary"); summary.textContent = "以前保存的 " + images.length + " 张配图 · 按需展开";
      target.appendChild(summary); box.appendChild(target);
    }
    images.forEach(function(it){ target.appendChild(figureOf(it)); });
    parent.appendChild(box);
  }
"""


_SURVEY_CSS = """
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;background:#16181c;color:#e8e6e3;overflow:hidden;
  font:15px/1.7 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}

/* ★ 左右两栏：左边课件滚动，右边固定侧栏。
   用户原话：「一共 180 多页，滚到最底下不现实，我想你需要搞一个侧边栏」。 */
.wrap{display:flex;height:100vh}
main#main{flex:1;min-width:0;display:flex;flex-direction:column}
aside#side{border-left:1px solid #2c3036;background:#1a1d22;
  display:flex;flex-direction:column;min-height:0}

.bar{display:flex;gap:10px;align-items:center;padding:9px 16px;background:#1e2126;
  border-bottom:1px solid #2c3036;flex-wrap:wrap;flex:0 0 auto}
.bar b{font-variant-numeric:tabular-nums}
button{font:inherit;font-size:13px;padding:5px 12px;border-radius:8px;cursor:pointer;
  border:1px solid #2c3036;background:#262a30;color:#e8e6e3}
button:hover{border-color:#7fc9a0;color:#7fc9a0}
button.primary{background:#2f6f4e;border-color:#2f6f4e;color:#fff}
.hint{font-size:12px;color:#9aa0a6}
#pinput{width:52px;padding:3px 6px;border-radius:6px;border:1px solid #2c3036;
  background:#16181c;color:#e8e6e3;font:inherit;font-size:13px;text-align:center;
  font-variant-numeric:tabular-nums}
#pinput:focus{outline:2px solid #7fc9a0;border-color:transparent}
.qctx{flex:0 0 auto;padding:7px 14px;font-size:12px;color:#9aa0a6;
  border-bottom:1px solid #2c3036;background:#1e2126}
.qctx.on{color:#7fc9a0}
.mk .num{position:absolute;left:-9px;top:-9px;width:18px;height:18px;border-radius:50%;
  background:#2f6f4e;color:#fff;font-size:11px;line-height:18px;text-align:center;
  pointer-events:none}
.mk .tip{position:absolute;left:0;bottom:100%;margin-bottom:6px;max-width:320px;
  background:#1e2126;border:1px solid #2c3036;border-radius:8px;padding:6px 10px;
  font-size:12px;color:#dfe4ea;line-height:1.6;display:none;white-space:normal;
  z-index:5;box-shadow:0 8px 24px -8px rgba(0,0,0,.7)}
.mk:hover .tip{display:block}
.lad .jump{color:#f5c451;cursor:pointer}
#srvbadge{font-size:12px;padding:3px 10px;border-radius:99px;background:#262a30;color:#9aa0a6}

.scroller{flex:1;overflow:auto;padding:16px 18px 60vh}
figure.pg{position:relative;margin:0 0 16px;line-height:0;border-radius:10px;
  overflow:hidden;box-shadow:0 10px 40px -12px rgba(0,0,0,.6)}
figure.pg img{width:100%;height:auto;display:block;background:#fff;user-select:none;-webkit-user-drag:none}
/* ★ 平板/触摸屏：手指拖动默认被浏览器当成**滚页面**，框根本拉不出来
   （`touch-action` 默认是 auto）。所以给一个「标框」开关：开着的时候
   才把这一层的触摸手势交给页面（touch-action:none），画完一个框自动退出，
   滚动立刻恢复 —— 手指滚课件和手指画框都要能用。 */
#stage.marking .layer{touch-action:none}
button.mk-on{background:#2f6f4e;border-color:#2f6f4e;color:#fff}
.slide-surface{position:relative}
figure.pg figcaption{position:static;font-size:12px;line-height:1.6;text-align:center;
  background:#262d31;color:#d5ded9;padding:3px 10px;font-variant-numeric:tabular-nums}
figure.pg.tome figcaption{background:#2f6f4e}
.layer{position:absolute;inset:0;cursor:crosshair}
.mk{position:absolute;border:2px solid #f5c451;background:rgba(245,196,81,.22);
  border-radius:3px;cursor:pointer}
.mk.q{border-color:#7fc9a0;background:rgba(127,201,160,.22)}
.mk.sel{outline:2px solid #fff}
/* 「回到这一页」时闪一下那个框 —— 不然跳到页也不知道当时框的是哪儿 */
.mk.flash{outline:3px solid #7fc9a0;box-shadow:0 0 0 6px rgba(127,201,160,.28);
  animation:mkflash .5s ease-in-out 2}
@keyframes mkflash{0%,100%{box-shadow:0 0 0 6px rgba(127,201,160,.28)}
  50%{box-shadow:0 0 0 14px rgba(127,201,160,.05)}}
.mk .qbtn{position:absolute;right:-2px;bottom:-2px;transform:translateY(100%);
  font-size:11px;padding:1px 6px;background:#2f6f4e;border-color:#2f6f4e;color:#fff;
  border-radius:0 0 6px 6px;line-height:1.4}
.mk .del{position:absolute;left:-2px;bottom:-2px;transform:translateY(100%);
  font-size:11px;padding:1px 6px;background:#7f1d1d;border-color:#7f1d1d;color:#fff;
  border-radius:0 0 6px 6px;line-height:1.4}
.mk .qtext{position:absolute;left:0;top:100%;margin-top:20px;font-size:11px;
  background:#1e2126;border:1px solid #2c3036;border-radius:6px;padding:2px 7px;
  color:#7fc9a0;white-space:nowrap;max-width:360px;overflow:hidden;
  text-overflow:ellipsis;line-height:1.5}

/* ---- 侧栏 ---- */
.tabs{display:flex;border-bottom:1px solid #2c3036;flex:0 0 auto}
.tabs button{flex:1;border:0;border-radius:0;background:transparent;padding:11px 6px;
  color:#9aa0a6;font-size:13px}
.tabs button.on{color:#7fc9a0;box-shadow:inset 0 -2px 0 #7fc9a0}
.panel{flex:1;overflow:auto;padding:12px 14px;display:none;min-height:0}
.panel.on{display:block}
#p-notes label{display:block;margin:12px 0 6px;font-size:13px;color:#cbd2d8}
#p-notes input,#p-notes textarea{display:block;width:100%;box-sizing:border-box;
  margin-top:7px;padding:10px 12px;background:#121519;color:#e8e6e3;border:1px solid #353c44;
  border-radius:8px;font:inherit;font-size:14px;line-height:1.7}
#p-notes textarea{resize:vertical;min-height:180px}
#p-notes input:focus,#p-notes textarea:focus{outline:2px solid #7fc9a0;border-color:transparent}
#p-notes button{margin:4px 3px 4px 0}
#p-notes pre{padding:12px;border:1px solid #353c44;border-radius:8px;font:inherit;font-size:13px;line-height:1.7}
.bar a{color:#7fc9a0;font-size:13px}
#p-ai{display:none;flex-direction:column;padding:0}
#p-ai.on{display:flex}
#ladderflow{flex:1;overflow:auto;padding:12px 14px;min-height:0}
.turn{margin:7px 0;padding:8px 12px;border-radius:10px;line-height:1.65;
  white-space:pre-wrap;font-size:14px}
.turn.me{background:#243026;color:#b8e0c8;margin-left:24px}
.turn.ai{background:#232830;color:#dfe4ea;margin-right:24px}
.turn.ai a{color:#b5d9ff}
.turn.note{background:#33290f;color:#e0c675;font-size:12px}
.turn.ctx{background:#1e2126;color:#9aa0a6;font-size:12px;border:1px dashed #2c3036}
/* ★ 自动配图（判据 .ai-memory/web-images-req.md）：图存在你库里，所以离线也显示。 */
.turn.figs{background:#1a1d22;border:1px solid #2c3036;white-space:normal}
.turn.figs figure.fig{margin:8px 0 10px;padding:0}
.turn.figs img{max-width:100%;height:auto;border-radius:8px;display:block;
  background:#0f1114;border:1px solid #2c3036}
.turn.figs figcaption{font-size:12px;color:#9aa0a6;margin-top:5px;line-height:1.5}
.turn.figs .hint{font-size:11.5px;color:#7f858c;margin-top:6px}
.fig .image-guide{font-size:14px;line-height:1.65;margin:10px 0;color:#dfe4ea}
.fig .image-notes{font-size:13px;line-height:1.65;padding-left:24px;margin:8px 0}
.fig .image-notes li{margin:8px 0}
.fig .image-notes blockquote{margin:4px 0;padding-left:8px;border-left:2px solid #7fc9a0;color:#aeb8b3}
.lrow{display:flex;gap:8px;padding:10px 12px;border-top:1px solid #2c3036;flex:0 0 auto}
.lrow input{flex:1;padding:9px 11px;border-radius:8px;border:1px solid #2c3036;
  background:#16181c;color:#e8e6e3;font:inherit;font-size:14px}
.lrow input:focus{outline:2px solid #7fc9a0;border-color:transparent}
/* 「标记清单」的样式（.mkitem / .mkh / .myq / .aia）已随那份清单一起退休：
   用户原话「那上面这个「标记」功能完全没有任何意义了，去掉吧」。
   别留空规则 —— 后来的人会以为还有一块 UI 在用它们。 */
.histhead{margin:12px 0 4px;font-size:12px;color:#9aa0a6;border-top:1px dashed #2c3036;
  padding-top:10px}

/* ---- 子对话卡片（「我的对话」那段）---- */
.histhead button.mini{float:right;margin-left:8px}
button.mini{font-size:12px;padding:2px 9px;border-radius:6px}
button.mini.danger{color:#e8a1a1;border-color:#5c2b2b}
button.mini.danger:hover{background:#3a1f1f}
button.mini.x{float:right;padding:0 6px;margin-left:6px;line-height:1.5}
.thread{border:1px solid #2c3036;border-radius:9px;margin:7px 0;overflow:hidden;
  background:#1c1f24}
.thread.on{border-color:#2f6f4e}
.thread .thead{display:flex;gap:7px;align-items:baseline;padding:8px 10px;
  cursor:pointer;font-size:13px;line-height:1.5}
.thread .thead:hover{background:#232830}
.thread .thead .caret{color:#7fc9a0;flex:0 0 auto}
.thread .thead .p{color:#9aa0a6;white-space:nowrap;font-size:12px;
  font-variant-numeric:tabular-nums;flex:0 0 auto}
.thread .thead .tt{color:#dfe4ea;overflow:hidden;text-overflow:ellipsis;
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.thread .tmeta{padding:0 10px 8px 27px;font-size:11px;color:#7c8288}
.thread .tbody{display:none;padding:0 10px 10px 10px}
.thread.on .tbody{display:block}
.thread .tq,.thread .ta{margin:6px 0;padding:7px 10px;border-radius:9px;font-size:13px;
  line-height:1.65;white-space:pre-wrap;word-break:break-word}
.thread .tq{background:#243026;color:#b8e0c8;margin-left:18px}
.thread .ta{background:#232830;color:#dfe4ea;margin-right:6px}
.thread .who{display:block;font-size:11px;color:#7c8288;margin-bottom:2px}
.thread .tbar{display:flex;gap:8px;margin-top:8px}
.thread-tools{display:grid;gap:8px;padding:0 0 12px;border-bottom:1px solid #2c3036;margin-bottom:12px}
.thread-tools input[type=search]{width:100%;min-width:0;background:#232830;color:#e8e6e3;
  border:1px solid #3c4541;border-radius:8px;padding:9px 10px;font:inherit}
.thread-tools label{font-size:13px;color:#9aa0a6}
.kci{padding:8px 6px;border-bottom:1px solid #2c3036;cursor:pointer;border-radius:6px}
.kci:hover{background:#232830}
.kci .t{font-size:14px;display:block}
.kci .m{font-size:12px;color:#9aa0a6;margin-top:2px}
.kci .bd{background:#33290f;color:#e0c675;border-radius:99px;padding:0 7px;font-size:11px}
.lad{border-bottom:1px solid #2c3036;padding:9px 4px}
.ladh{font-size:12px;color:#9aa0a6;margin-bottom:5px}
.ladh a{color:#f5c451;cursor:pointer}
.ladh .gave{background:#33290f;color:#e0c675;border-radius:99px;padding:1px 8px}
.lad .turn{margin:4px 0}

#toast{position:fixed;left:50%;bottom:26px;transform:translateX(-50%) translateY(20px);
  background:#2f6f4e;color:#fff;font-size:14px;padding:9px 20px;border-radius:99px;
  opacity:0;transition:opacity .18s,transform .18s;pointer-events:none;z-index:70}
#toast.on{opacity:1;transform:translateX(-50%) translateY(0)}
"""

_SURVEY_JS = """
(function(){
  var KEY = "c2md:" + document.body.dataset.lesson;
  var st = {};
  try { st = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch(e){ st = {}; }
  function save(){ try { localStorage.setItem(KEY, JSON.stringify(st)); } catch(e){} }
  function marks(){ return st.__marks || (st.__marks = []); }

  var PAGES = window.__PAGES__ || [];
  var stage = document.getElementById("stage");
  var drag = null, editorFor = -1, curPage = 1;
  var readerRestored = false, threadsPage = 0, historyRequest = 0;
  var markReadVersion = 0, markDeletes = new Set();
  function removeDrawnMark(index){
    if (activeMark === index) {
      rememberDraft(); activeMark = -1; restoreDraft();
    } else if (activeMark > index) activeMark--;
    if (editorFor === index) hideEditor();
    else if (editorFor > index) editorFor--;
    marks().splice(index, 1);
  }
  function deleteMark(index){
    var m = marks()[index], lesson = document.body.dataset.lesson;
    if (!m || !lesson) return;
    var key = markKey(m);
    if (markDeletes.has(key)) return;
    markDeletes.add(key);
    function done(j){
      markDeletes.delete(key);
      if (!j || !j.ok) {
        toast(j && j.result_unknown ? "删除未确认，请刷新查看后重试" :
          "删除未保存，请连接学习库后重试");
        return;
      }
      markReadVersion++;
      for (var i = marks().length - 1; i >= 0; i--){
        if (markKey(marks()[i]) === key) removeDrawnMark(i);
      }
      save(); render(); updateCtx();
      toast("已删除选区，问答保留");
    }
    if (!srvPost("/api/mark-del", {course: window.__COURSE__ || "",
      lesson: lesson, mark: {p: m.p, r: m.r}}, done)) done(null);
  }
  var initialView = Object.assign({}, st.__reader || {});
  var params = new URLSearchParams(location.search || "");
  var requestedThread = params.get("thread") || "";
  var explicitPage = /^#p(\\d+)$/.exec(location.hash || "");
  // 每次打开默认折叠；手动展开只在本次阅读期间保留。

  function rememberReader(change){
    var view = st.__reader || {};
    Object.keys(change).forEach(function(k){ view[k] = change[k]; });
    st.__reader = view; save();
  }

  function draftKey(tid, page){
    if (tid.startsWith('branch:')) return 'thread:' + tid;
    var mark = marks()[activeMark];
    if (mark && mark.p === page) return "frame:" + page + ":" + mark.r.join("_");
    var rect = rectOfTid(tid);
    if (rect) return "frame:" + page + ":" + rect.join("_");
    if (!tid || /^(guide|page):p/.test(tid)) return "page:" + page;
    return "thread:" + tid;
  }

  function rememberDraft(){
    var box = document.getElementById("qbox");
    if (!box) return;
    var drafts = (st.__reader || {}).drafts || {};
    var key = draftKey(window.__curTid || "", curPage);
    if (box.value) drafts[key] = box.value;
    else delete drafts[key];
    rememberReader({drafts:drafts});
  }

  function restoreDraft(){
    var box = document.getElementById("qbox");
    if (!box) return;
    var drafts = (st.__reader || {}).drafts || {};
    var tid = window.__curTid || "";
    var key = draftKey(tid, curPage), oldKey = "thread:" + tid;
    if (tid && key !== oldKey && drafts[oldKey]){
      if (!drafts[key]) drafts[key] = drafts[oldKey];
      delete drafts[oldKey];
      rememberReader({drafts:drafts});
    }
    box.value = drafts[key] || "";
    // 旧版“读懂本页”的未发送问题仍可在统一提问框找回；不删除原草稿。
    if (box && activeMark < 0 && (!window.__curTid || /^(guide|page):p/.test(window.__curTid))){
      var legacyKey = "page-guide:" + document.body.dataset.lesson + "#" + curPage + ":question";
      var migrated = (st.__reader || {}).legacyDrafts || {};
      if (!migrated[legacyKey]) try {
        if (!box.value) box.value = localStorage.getItem(legacyKey) || "";
        migrated[legacyKey] = true;
        rememberReader({legacyDrafts:migrated}); rememberDraft();
      } catch(e){}
    }
  }

  function clearReaderTarget(){
    // 已按明确链接定位后，刷新继续恢复这次操作的状态，避免被旧链接拉回去。
    if (!window.history || !window.history.replaceState) return;
    if (!/^https?:$/.test(location.protocol)) return;
    var url = new URL(location.href);
    url.searchParams.delete("thread");
    if (/^#p\\d+$/.test(url.hash)) url.hash = "";
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
  }

  function publishPage(){
    var page = String(curPage), previous = document.body.dataset.readerPage;
    document.body.dataset.readerPage = page;
    var input = document.getElementById("pinput");
    if (input && document.activeElement !== input) input.value = page;
    if (page !== previous) document.dispatchEvent(new Event("reader-page-change"));
  }

  function pendingTurn(tid){
    return (window.__pendingTids || {})[curPage + ":" + tid];
  }

  function savePageScope(){
    var scopes = (st.__reader || {}).pageScopes || {};
    var mark = marks()[activeMark];
    scopes[curPage] = {tid:window.__curTid || "", mark:mark ? markKey(mark) : ""};
    rememberReader({activeTid:window.__curTid || "", page:curPage, pageScopes:scopes});
  }

  function clearFlow(){
    var flow = document.getElementById("ladderflow");
    if (!flow) return;
    flow.innerHTML = "";
    flow.dataset.tid = "";
  }

  function pageThread(){
    return (window.__threads || []).find(function(th){
      return th.page === curPage && (th.tid === "page:p" + curPage || th.tid === "guide:p" + curPage);
    });
  }

  function showPending(tid){
    var row = pendingTurn(tid), flow = document.getElementById("ladderflow");
    if (!flow || !row) return;
    flow.dataset.tid = tid;
    flow.appendChild(row.mine); flow.appendChild(row.wait);
  }

  function threadOnPage(tid){
    return (window.__threads || []).find(function(th){ return th.page === curPage && th.tid === tid; });
  }

  function branchDrafts(){ return (st.__reader || {}).branches || {}; }

  function openBranchDraft(tid){
    rememberDraft();
    readerRestored = true; window.__pendingMark = null; activeMark = -1;
    window.__curTid = tid; window.__resumeTid = ''; window.__curSid = '';
    clearFlow(); showPending(tid); savePageScope(); restoreDraft(); updateCtx();
  }

  function startBranch(anchor, rect, label){
    var tid = 'branch:p' + curPage + ':' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
    var drafts = branchDrafts();
    drafts[tid] = {tid:tid, page:curPage, rect:rect, branch:Object.assign({label:label}, anchor)};
    rememberReader({branches:drafts});
    openBranchDraft(tid);
    document.getElementById('qbox').focus();
  }

  function showGuide(step){
    selectPage();
    var guide = document.getElementById('p-guide');
    guide.open = true;
    document.dispatchEvent(new CustomEvent('reader-guide-step', {detail:step || null}));
    guide.scrollIntoView({block:'start', behavior:'instant'});
    guide.querySelector('summary').focus({preventScroll:true});
  }

  function openTreeThread(tid){
    if (tid === '@guide') showGuide();
    else if (threadOnPage(tid)) resumeThread(tid, false, true);
    else if (branchDrafts()[tid]) openBranchDraft(tid);
    else selectPage();
  }

  function updateTree(){
    var tid = window.__curTid || '';
    var rows = (window.__threads || []).filter(function(th){ return th.page === curPage; });
    Object.values(branchDrafts()).forEach(function(draft){
      if (draft.page === curPage && !rows.some(function(th){ return th.tid === draft.tid; })) rows.push(draft);
    });
    if (!tid && marks()[activeMark]) tid = markTid(marks()[activeMark]);
    ReaderTree.draw(rows, tid, curPage, true, openTreeThread);
    var branch = (threadOnPage(tid) || branchDrafts()[tid] || {}).branch;
    var origin = document.getElementById('branch-origin');
    var guide = document.getElementById('p-guide');
    guide.hidden = !!branch;
    origin.hidden = !branch;
    origin.replaceChildren();
    if (!branch) return;
    var button = document.createElement('button');
    button.type = 'button';
    var parent = threadOnPage(branch.parent_tid);
    var hasTurn = parent && parent.turns.some(function(turn){ return turn.turn_key === branch.turn_key; });
    button.textContent = branch.kind === 'guide' ? '返回导读步骤' : hasTurn ? '返回母问题' : '回到整页讲解';
    button.addEventListener('click', function(){
      if (branch.kind === 'guide') showGuide(branch);
      else if (parent) resumeThread(parent.tid, false, true, branch.turn_key);
      else selectPage();
    });
    var citation = document.createElement('p');
    citation.textContent = (branch.quote ? '引用 · ' + branch.quote : '来自 · ' + branch.label)
      + (branch.kind === 'answer' && !hasTurn ? '（原回答已移除）' : '');
    origin.append(button, citation);
  }

  window.__readerAnswerBranch = function(answer, text, origin){
    ReaderTree.branchButton(answer, text, '从这轮追问', function(quote){
      if (origin.page !== curPage) return;
      startBranch({kind:'answer', parent_tid:origin.tid, turn_key:origin.turnKey, quote:quote}, origin.rect, origin.question);
    });
  };
  document.addEventListener('reader-guide-branch', function(event){
    var step = event.detail;
    if (step.page !== curPage) return;
    startBranch({kind:'guide', revision:step.revision, step:step.index, quote:step.quote}, step.box, step.title);
  });

  function enterPageScope(){
    var saved = ((st.__reader || {}).pageScopes || {})[curPage] || {};
    activeMark = saved.mark ? marks().findIndex(function(mark){
      return mark.p === curPage && markKey(mark) === saved.mark;
    }) : -1;
    window.__curTid = saved.tid || "";
    window.__resumeTid = ""; window.__curSid = "";
    clearFlow();
    showPending(window.__curTid);
    restoreDraft(); updateCtx();
  }

  function changePage(page){
    if (curPage === page) return;
    rememberDraft(); savePageScope();
    readerRestored = true; window.__pendingMark = null;
    curPage = page;
    window.__threads = [];
    threadsPage = 0;
    publishPage();
    enterPageScope(); savePageScope(); clearReaderTarget();
    loadLadder();
  }

  function selectMark(index){
    rememberDraft();
    readerRestored = true; window.__pendingMark = null;
    var mark = marks()[index];
    if (mark && mark.p !== curPage) jumpTo(mark.p);
    activeMark = index;
    window.__curTid = ""; window.__resumeTid = ""; window.__curSid = "";
    clearFlow();
    savePageScope(); clearReaderTarget(); restoreDraft(); updateCtx();
  }

  function selectPage(){
    rememberDraft();
    readerRestored = true; window.__pendingMark = null; activeMark = -1;
    var th = pageThread();
    if (th){ resumeThread(th.tid, true, true); return; }
    window.__curTid = ""; window.__resumeTid = ""; window.__curSid = "";
    clearFlow();
    var pendingTid = "page:p" + curPage;
    if (pendingTurn(pendingTid)) window.__curTid = pendingTid;
    showPending(pendingTid);
    savePageScope(); clearReaderTarget(); restoreDraft(); updateCtx();
  }

  function threadOfMark(mark){
    if (!mark || !mark.r || mark.r.length < 4) return null;
    var samePage = (window.__threads || []).filter(function(th){
      return !th.branch && Number(th.page) === Number(mark.p);
    });
    var exact = samePage.find(function(th){
      var rect = th.rect || rectOfTid(th.tid);
      if (!rect || th.tid === "page:p" + mark.p || th.tid === "guide:p" + mark.p) return false;
      return rect.every(function(value, i){
        return value === mark.r[i] || (!th.rect && value === Math.round(mark.r[i]));
      });
    });
    if (exact) return exact;
    // 无坐标的老记录只认同页、原问题完全相同的段，不拿整页对话猜一个框。
    return mark.q ? samePage.find(function(th){
      return th.tid === "@p" + mark.p && (th.turns || []).some(function(turn){
        return turn.q === mark.q;
      });
    }) || null : null;
  }

  function openMark(index){
    var mark = marks()[index], thread = threadOfMark(mark);
    if (thread){
      if (mark.p !== curPage) jumpTo(mark.p);
      else rememberDraft();
      activeMark = index;
      resumeThread(thread.tid, true, true);
      readerRestored = true;
      var input = document.getElementById("qbox");
      if (input) input.focus();
      return;
    }
    selectMark(index);
    if (threadsPage !== curPage) window.__pendingMark = mark;
    var box = document.getElementById("qbox");
    if (box) box.focus();
  }

  function askId(key, question, mode, attach, rect){
    var attempts = (st.__reader || {}).attempts || {};
    var inputs = JSON.stringify([question, mode, attach, rect]);
    if (!attempts[key] || attempts[key].inputs !== inputs){
      var id = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
      attempts[key] = {id:id, inputs:inputs};
      rememberReader({attempts:attempts});
    }
    return attempts[key].id;
  }

  function conversationResult(tid, page, result, question, key, requestId){
    var active = curPage === page && window.__curTid === tid;
    var drafts = (st.__reader || {}).drafts || {};
    var attempts = (st.__reader || {}).attempts || {};
    var box = document.getElementById("qbox");
    if (result && result.ok){
      if (attempts[key] && attempts[key].id === requestId) delete attempts[key];
      if (active){ savePageScope(); clearReaderTarget(); }
    } else {
      if (key && !drafts[key]) drafts[key] = question || "";
      if (active && box && !box.value) box.value = question || "";
    }
    rememberReader({attempts:attempts, drafts:drafts});
  }
  window.__conversationResult = conversationResult;

  function showPageHistory(){
    var flow = document.getElementById("ladderflow");
    if (flow && flow.dataset.tid && !pendingTurn(flow.dataset.tid)) return;
    var box = document.getElementById("qbox");
    var draft = box && box.value;
    if (window.__curTid && window.__curTid.startsWith('branch:') && !threadOnPage(window.__curTid)){
      if (branchDrafts()[window.__curTid]) { showPending(window.__curTid); return; }
      window.__curTid = '';
    }
    var mark = marks()[activeMark];
    var thread = mark ? threadOfMark(mark) : (window.__threads || []).find(function(th){
      return th.page === curPage && th.tid === window.__curTid;
    }) || pageThread();
    if (thread){
      resumeThread(thread.tid, true, true);
      if (draft && box){ box.value = draft; rememberDraft(); }
    }
  }

  function restoreReader(){
    if (readerRestored) return;
    readerRestored = true;
    var box = document.getElementById("qbox");
    var target = requestedThread || (!explicitPage ? initialView.activeTid : "");
    var thread = (window.__threads || []).find(function(th){
      return th.tid === target && (th.page === curPage || (requestedThread && !explicitPage));
    });
    if (thread && !(box && box.value && !requestedThread)){
      resumeThread(thread.tid, true, !requestedThread);
    } else {
      showPageHistory();
    }
    clearReaderTarget();
  }

  function clamp(v,a,b){ return Math.max(a, Math.min(b, v)); }

  // ---- 标框模式（平板/触摸屏用）-------------------------------------------
  // 手指在页面上拖动，浏览器默认理解为"滚页面"，框拉不出来。开着这个模式时
  // 才把触摸手势交给页面；**画完一个框自动退出**，滚动立刻恢复。
  // 桌面鼠标不受影响（鼠标拖动本来就画框，这个开关对鼠标只是多一句话）。
  var markMode = false;
  function setMarkMode(on){
    markMode = !!on;
    var st2 = document.getElementById("stage");
    if (st2) st2.classList.toggle("marking", markMode);
    var b = document.getElementById("mkbtn");
    if (b){
      b.classList.toggle("mk-on", markMode);
      b.textContent = markMode ? "✍️ 标框中（点此退出）" : "✍️ 标框";
    }
    toast(markMode ? "现在手指拖动 = 画框（画完自动退出）" : "已退出标框，手指拖动 = 滚页面");
  }
  function esc(s){
    return String(s).replace(/[&<>"]/g, function(c){
      return ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;" })[c]; });
  }

  function toast(msg){
    var t = document.getElementById("toast");
    if (!t) return;
    t.textContent = msg; t.classList.add("on");
    clearTimeout(t.__h);
    t.__h = setTimeout(function(){ t.classList.remove("on"); }, 1600);
  }

  // ---- 一次性把所有页铺出来（滚轮连着看，不点翻页）----
  function buildAll(){
    var frag = document.createDocumentFragment();
    PAGES.forEach(function(p){
      var fig = document.createElement("figure");
      fig.className = "pg"; fig.dataset.p = String(p.n); fig.id = "p" + p.n;
      var img = document.createElement("img");
      img.src = p.src; img.alt = "第 " + p.n + " 页";
      if (p.w && p.h){ img.width = p.w; img.height = p.h; }
      if (p.n > 3) { img.loading = "lazy"; }     // 前几页立刻出，其余懒加载
      var cap = document.createElement("figcaption");
      cap.textContent = "第 " + p.n + " 页";
      var layer = document.createElement("div");
      layer.className = "layer"; layer.dataset.layer = String(p.n);
      var surface = document.createElement("div");
      surface.className = "slide-surface";
      surface.appendChild(img); surface.appendChild(layer);
      fig.appendChild(surface); fig.appendChild(cap);
      frag.appendChild(fig);
    });
    stage.innerHTML = ""; stage.appendChild(frag);
  }

  function jumpTo(n, initial){
    var f = figOf(n);
    if (!f) return;
    if (initial){
      curPage = n;
      publishPage();
      enterPageScope();
    } else {
      changePage(n);
    }
    var input = document.getElementById("pinput");
    if (input) input.value = String(n);
    f.scrollIntoView({behavior:"instant", block:"start"});
  }

  // 问过的框按时间顺序编号 ①②③ —— 侧栏对话里写「框③」，你就能对上左边那个框
  function askedIndex(i){
    var n = -1;
    marks().forEach(function(m, k){ if (m.q) { n++; if (k === i) n = n; } });
    var c = -1;
    for (var k = 0; k <= i; k++){ if (marks()[k] && marks()[k].q) c++; }
    return c < 0 ? 0 : c;
  }

  function layerOf(n){ return stage.querySelector('.layer[data-layer="' + n + '"]'); }
  function figOf(n){ return stage.querySelector('figure.pg[data-p="' + n + '"]'); }

  function render(){
    // 只重画有标记的那几页，不整段重建（不然滚动位置会跳）
    var byPage = {};
    marks().forEach(function(m, i){ (byPage[m.p] || (byPage[m.p] = [])).push({ m:m, i:i }); });
    PAGES.forEach(function(p){ drawPage(p.n, byPage[p.n] || []); });
  }

  function drawPage(n, list){
    var layer = layerOf(n), fig = figOf(n);
    if (!layer) return;
    layer.innerHTML = "";
    list.forEach(function(x){
      var m = x.m, r = m.r;
      var d = document.createElement("div");
      d.className = "mk" + (m.q ? " q" : "");
      d.dataset.mkidx = String(x.i);       // 点框 = 选中它（清单去掉后它是唯一的把手）
      d.style.left = r[0] + "%"; d.style.top = r[1] + "%";
      d.style.width = r[2] + "%"; d.style.height = r[3] + "%";
      // ★ ① 不再有「❓ 提问」按钮 —— 拖完框直接打字问，少两步。
      //   拖完那一刻光标就进侧栏输入框（见 pointerup）。
      var db = document.createElement("button");
      db.className = "del"; db.textContent = "🗑";
      db.dataset.delmk = String(x.i); d.appendChild(db);
      // ★ ② 问过的框编号 + 悬停显示 AI 那句话，和侧栏对话对得上
      if (m.q){
        var num = document.createElement("div");
        num.className = "num";
        num.textContent = String(askedIndex(x.i) + 1);
        d.appendChild(num);
        var tip = document.createElement("div");
        tip.className = "tip";
        tip.innerHTML = "我问：" + esc(m.q) + (m.a ? "<br><br>AI：" + esc(m.a) : "");
        d.appendChild(tip);
      }
      layer.appendChild(d);
    });
    if (fig) fig.classList.toggle("tome", list.length > 0);
  }

  // ★ 用户原话：「那上面这个「标记」功能完全没有任何意义了，去掉吧」。
  //   上面那份清单（「已标记 N 处」+ 一条条「框1 · 第X页 · 我问：… · AI：…」）
  //   和下面的对话卡片**说的是同一件事**，留着只会让人左右对照。
  //   去掉的只是**清单**：拖框照旧（那是给 AI 指"看这一小块"的方式），
  //   框上的编号、悬停显示的 AI 回话、🗑 删除按钮全都还在课件上。
  // 「接着问」：把这段老对话**摆回面板**，光标进输入框，接着往下说
  // 「回去接着聊」：跳回那一页 + 闪一下当时的框 + 把这段对话摆回面板 + 光标进输入框。
  // （以前是「回到这一页」和「接着问」两个按钮，用户指出功能重复 —— 合并。）
  function resumeThread(tid, restoring, stayOnPage, targetTurn){
    var th = threadOnPage(tid) || (window.__threads || []).find(function(row){ return row.tid === tid; });
    if (!th){ toast("没找到这段对话"); return; }
    window.__pendingMark = null;
    if (!restoring) readerRestored = true;
    if (!restoring) rememberDraft();
    var rect = th.rect || rectOfTid(tid);
    // ① 先回课件：跳到那一页，并闪一下当时框的那一块（坐标藏在对话编号里）
    activeMark = !th.branch && rect ? marks().findIndex(function(mark){
      return mark.p === th.page && mark.r.every(function(value, i){ return value === rect[i]; });
    }) : -1;
    curPage = th.page || 1;
    publishPage();
    if (!stayOnPage) focusRect(curPage, rect);
    var flow = document.getElementById("ladderflow");
    if (flow){
      flow.innerHTML = "";
      flow.dataset.tid = tid;
      var fh = document.createElement("div");
      fh.className = "turn ctx";
      fh.textContent = "第 " + (th.page || "?") + " 页的讲解";
      flow.appendChild(fh);
      (th.turns || []).forEach(function(x){
        var q = document.createElement("div");
        q.className = "turn me"; q.textContent = x.q || "";
        flow.appendChild(q);
        if (x.a){
          var a = document.createElement("div");
          a.className = "turn ai";
          renderReaderAnswer(a, x.a, x.page_source, {
            page:th.page, tid:tid, turnKey:x.turn_key, question:x.q, rect:rect
          });
          flow.appendChild(a);
        }
        var figures = x.images || [];
        if (figures.length) appendTurnFigures(flow, figures);
        if (x.request_id){
          var key = answerFigureKey(th.page, tid, x.request_id);
          if (figures.some(function(item){ return item.request_id === x.request_id; })){
            readerFigureSlots.delete(key);
          } else {
            var slot = readerFigureSlots.get(key);
            if (slot) flow.appendChild(slot);
          }
        }
      });
      showPending(tid);
      var scroller = document.getElementById("explain-scroll") || flow;
      scroller.scrollTop = scroller.scrollHeight;
    }
    window.__curTid = tid; window.__resumeTid = tid;
    window.__curSid = (document.body.dataset.lesson || "") + ":p" + (th.page || 1);
    savePageScope();
    clearReaderTarget();
    updateCtx(); restoreDraft();
    var qb = document.getElementById("qbox");
    if (targetTurn && flow){
      var answer = Array.from(flow.querySelectorAll('[data-turn-key]')).find(function(item){
        return item.dataset.turnKey === targetTurn;
      });
      if (answer){ answer.tabIndex = -1; answer.focus({preventScroll:true}); answer.scrollIntoView({block:'start',behavior:'instant'}); }
    } else if (qb && !restoring) qb.focus();
  }

  // ---- 拖框 ----
  stage.addEventListener("pointerdown", function(e){
    var layer = e.target.closest && e.target.closest(".layer");
    if (!layer || e.target !== layer) return;
    if (layer.closest('.pg').dataset.chatReplaced === 'true') return;
    var b = layer.getBoundingClientRect();
    drag = { n: parseInt(layer.dataset.layer, 10), el: layer,
             x0: (e.clientX - b.left) / b.width * 100,
             y0: (e.clientY - b.top) / b.height * 100, el2: null };
    layer.setPointerCapture(e.pointerId);
  });
  // ★ 手指滚动页面时浏览器会**取消**这个指针序列（pointercancel）。
  //   不处理的话 `drag` 会一直挂着，下一次抬手就会凭空画出一个框。
  stage.addEventListener("pointercancel", function(){ drag = null; });
  stage.addEventListener("pointermove", function(e){
    if (!drag) return;
    var b = drag.el.getBoundingClientRect();
    var x = (e.clientX - b.left) / b.width * 100;
    var y = (e.clientY - b.top) / b.height * 100;
    if (!drag.el2){
      drag.el2 = document.createElement("div");
      drag.el2.className = "mk"; drag.el.appendChild(drag.el2);
    }
    var l = clamp(Math.min(drag.x0, x), 0, 100), t = clamp(Math.min(drag.y0, y), 0, 100);
    var w = clamp(Math.abs(x - drag.x0), 0, 100 - l), h = clamp(Math.abs(y - drag.y0), 0, 100 - t);
    drag.el2.style.left = l + "%"; drag.el2.style.top = t + "%";
    drag.el2.style.width = w + "%"; drag.el2.style.height = h + "%";
    drag.rect = [l, t, w, h];
  });
  stage.addEventListener("pointerup", function(e){
    if (!drag) return;
    var r = drag.rect, n = drag.n;
    var small = !r || r[2] <= 1.5 || r[3] <= 1.5;
    drag = null;
    if (small){ render(); return; }          // 太小的框多半是误触
    var m = { p: n, r: r.map(function(v){ return Math.round(v*10)/10; }), q: "",
              t: new Date().toISOString().slice(0,16).replace("T"," ") };
    marks().push(m); save(); render();
    var ok = srvPost("/api/mark", { course: window.__COURSE__ || "", at: m.t,
                                    lesson: document.body.dataset.lesson, new_box: true,
                                    mark: { p:m.p, r:m.r, q:m.q, t:m.t } },
                     function(j){ toast(j && j.ok ? "已记下（进账本了）" : "已记下（本地，服务没应）"); });
    // ★ ① 光标直接进侧栏输入框 —— 拖完就能打字，不用再点任何按钮
    selectMark(marks().length - 1);
    // 平板：画完一个框自动退出标框模式（滚动立刻恢复，不用手动点回去）
    if (markMode) setMarkMode(false);
    var qb = document.getElementById("qbox");
    if (qb) qb.focus();
    if (!ok) toast("已记下（本地 —— 没连上服务，最后要导出）");
  });

  // ---- 编辑器 ----
  function hideEditor(){ document.getElementById("editor").classList.remove("on"); editorFor = -1; }
  function showEditor(i, x, y){
    var m = marks()[i]; if (!m) return;
    editorFor = i;
    var ed = document.getElementById("editor");
    var ta = ed.querySelector("textarea");
    ta.value = m.q || "";
    ed.style.left = Math.min(x, window.innerWidth - 360) + "px";
    ed.style.top = Math.min(y, window.innerHeight - 220) + "px";
    ed.classList.add("on"); ta.focus();
  }
  function commitEditor(){
    if (editorFor < 0) return;
    var v = document.getElementById("editor").querySelector("textarea").value.trim();
    var m = marks()[editorFor];
    m.q = v; save();
    srvPost("/api/mark", { course: window.__COURSE__ || "", at: m.t,
                           lesson: document.body.dataset.lesson,
                           mark: { p:m.p, r:m.r, q:m.q, t:m.t } },
            function(j){ toast(j && j.ok ? "已进账本" : "存在本地（服务没应）"); });
    hideEditor(); render();
  }

  document.addEventListener("click", function(e){
    var t = e.target;
    if (t.dataset && t.dataset.askmk !== undefined){
      var r = t.closest(".mk").getBoundingClientRect();
      showEditor(parseInt(t.dataset.askmk, 10), r.left, r.bottom + 8); return;
    }
    if (t.dataset && t.dataset.delmk !== undefined){
      deleteMark(parseInt(t.dataset.delmk, 10)); return;
    }
    // 点框（含编号、提示）直接找回对应历史；没有对话的框仍可直接提问。
    var mkb = t.closest && t.closest(".mk");
    if (mkb && mkb.dataset.mkidx !== undefined){
      openMark(parseInt(mkb.dataset.mkidx, 10));
      return;
    }
    if (t.dataset && t.dataset.gopage !== undefined){
      jumpTo(parseInt(t.dataset.gopage, 10));
      return;
    }
    if (t.id === "savemk"){ commitEditor(); return; }
    if (t.id === "mkbtn"){ setMarkMode(!markMode); return; }
    if (t.id === "cancelmk"){ hideEditor(); return; }
    if (t.id === "askai"){
      var v = document.getElementById("editor").querySelector("textarea").value.trim();
      if (!v){ document.getElementById("editor").querySelector("textarea").focus(); return; }
      commitEditor();
      document.getElementById("lrow").style.display = "flex";
      var pg = marks()[Math.max(0, editorFor)] || { p: curPage };
      ladderAsk({ session: (document.body.dataset.lesson||"") + ":p" + pg.p,
                  page: pg.p, selection: "", rect: pg.r || null,
                  pageText: (PAGES[pg.p-1] || {}).t || "" },
                document.getElementById("editor"), v, pg);
      return;
    }
    if (t.id === "lsend"){
      var inp = document.querySelector("#lrow input");
      var q = (inp.value || "").trim(); if (!q) return; inp.value = "";
      var pg2 = (marks()[editorFor] || {}).p || curPage;
      ladderAsk({ session: (document.body.dataset.lesson||"") + ":p" + pg2,
                  page: pg2, selection: "",
                  tid: window.__curTid || "",     // 面板里回一句 = 接着这一段说
                  pageText: (PAGES[pg2-1] || {}).t || "" },
                document.getElementById("editor"), q);
      return;
    }
    if (t.id === "expbtn"){ exportLog(); return; }
    if (t.id === "clrpage"){
      var pn = curPage;
      st.__marks = marks().filter(function(m){ return m.p !== pn; });
      save(); render(); toast("已清空第 " + pn + " 页的标记");
      return;
    }
    if (t.id === "topbtn" && PAGES.length){ jumpTo(PAGES[0].n); return; }
  });

  document.addEventListener("keydown", function(e){
    if (e.target.tagName === "TEXTAREA" && e.target.closest("#editor")){
      if (e.key === "Escape") hideEditor();
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) commitEditor();
    }
  });

  // 当前页 = 滚到屏幕中间那一页（顶栏显示用）
  function watchScroll(){
    var scroller = document.getElementById("scroller"), queued = false;
    scroller.addEventListener("scroll", function(){
      if (queued) return;
      queued = true;
      requestAnimationFrame(function(){
        queued = false;
        var top = scroller.getBoundingClientRect().top + 12;
        var lo = 0, hi = PAGES.length - 1;
        while (lo < hi){
          var middle = (lo + hi) >> 1;
          if (figOf(PAGES[middle].n).getBoundingClientRect().bottom > top) hi = middle;
          else lo = middle + 1;
        }
        if (PAGES[lo] && PAGES[lo].n) changePage(PAGES[lo].n);
      });
    }, {passive:true});
  }

  function exportLog(){
    var lesson = document.body.dataset.lesson || "lesson";
    var out = { lesson:lesson, title:document.title, mode:"survey",
                exported_at:new Date().toISOString(), marks:marks() };
    var blob = new Blob([JSON.stringify(out, null, 1)], { type:"application/json" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "study-" + lesson.replace(/[^0-9A-Za-z\\u4e00-\\u9fff]+/g, "_") + ".json";
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    setTimeout(function(){ URL.revokeObjectURL(a.href); }, 2000);
    toast("已导出到下载目录");
  }

  // ---- 把账本里的框读回来 --------------------------------------------------
  // ★ 评审结论 A2：框以前有**两份真相** —— 页面那份在浏览器 localStorage 里，
  //   账本里也有一份（`/api/mark` 写进去的），而页面**只写不读**。后果：
  //   换浏览器/清缓存 → 课件上的框全没了、右边的对话还在（对话在账本里），
  //   你会看到"对话在，但不知道当时框的是哪儿"；对话卡片上的「回到这一页」
  //   也只能跳到页、跳不到框。现在：**账本 = 框的真相源**，打开页面就画回来。
  function markKey(m){
    var r = (m && m.r) || [];
    return [m && m.p, Math.round((r[0]||0)*10), Math.round((r[1]||0)*10),
            Math.round((r[2]||0)*10), Math.round((r[3]||0)*10)].join("|");
  }
  function loadMarks(){
    var L = document.body.dataset.lesson || "";
    if (!SRV.on || !L) return;
    var readVersion = ++markReadVersion;
    fetch("/api/marks?course=" + encodeURIComponent(window.__COURSE__ || "")
          + "&lesson=" + encodeURIComponent(L), { cache: "no-store" })
      .then(function(r){ return r.json(); })
      .then(function(j){
        if (!j || !j.ok || readVersion !== markReadVersion) return;
        var rows = j.marks || [];
        var deleted = new Set((j.deleted_marks || []).map(markKey));
        rows.forEach(function(m){ deleted.delete(markKey(m)); });
        var pruned = 0;
        for (var i = marks().length - 1; i >= 0; i--){
          if (deleted.has(markKey(marks()[i]))) { removeDrawnMark(i); pruned++; }
        }
        var have = {};
        marks().forEach(function(m){ have[markKey(m)] = true; });
        var added = 0;
        rows.forEach(function(m){
          if (!m || !m.p || !(m.r && m.r.length >= 4)) return;
          if (have[markKey(m)]) return;
          marks().push({ p: m.p, r: m.r, q: m.q || "", t: m.t || "",
                         a: m.a || "" });
          have[markKey(m)] = true; added++;
        });
        if (added || pruned){ save(); render(); updateCtx(); fillMarkAnswers(); }
        if (added) toast("从账本读回了 " + added + " 个框");
      })
      .catch(function(){});
  }
  window.__reloadMarks = loadMarks;

  // 跳到某个框并**闪一下**（「回去接着聊」用）
  function focusRect(pg, r){
    var f = figOf(pg);
    if (f) f.scrollIntoView({ behavior:"instant", block:"start" });
    if (!r || r.length < 4) return false;
    var want = markKey({ p: pg, r: r });
    var all = marks(), hit = -1;
    for (var i = 0; i < all.length; i++){
      if (markKey(all[i]) === want){ hit = i; break; }
    }
    if (hit < 0) return false;
    activeMark = hit; updateCtx();
    setTimeout(function(){
      var el = stage.querySelector('.mk[data-mkidx="' + hit + '"]');
      if (!el) return;
      el.classList.add("flash");
      setTimeout(function(){ el.classList.remove("flash"); }, 1400);
    }, 260);
    return true;
  }

  function markTid(mark){
    return "m" + mark.p + "-" + mark.r.map(function(value){ return Math.round(value * 10) / 10; }).join("_");
  }

  function rectOfTid(tid){
    var m = /^m\\d+-([0-9.]+)_([0-9.]+)_([0-9.]+)_([0-9.]+)$/.exec(String(tid || ""));
    var values = m && m.slice(1).map(Number);
    return values && values.every(Number.isFinite) ? values : null;
  }
  // ---- 从账本把追问历史读回来 ------------------------------------------
  // 用户原话：「那我在哪里查看我和 ai 的交互和反问呢」。
  // 三件事各归各位：`/api/marks` 把**框**画回来（真相源 = 账本），
  // `/api/ladder` 给框补 AI 回话（悬停能看），`/api/threads` 摆「我的对话」那栏。
  // 只在本地没有 AI 回话时补上（本地有就不覆盖，免得把你刚看到的刷掉）。
  function fillMarkAnswers(){
    var changed = false;
    marks().forEach(function(mark){
      if (mark.p !== curPage || mark.a || !mark.q) return;
      var thread = threadOfMark(mark);
      var turn = thread && (thread.turns || []).find(function(item){ return item.q === mark.q && item.a; });
      if (turn){ mark.a = turn.a; changed = true; }
    });
    if (changed){ save(); render(); }
  }

  function loadLadder(){
    var lesson = document.body.dataset.lesson || "";
    if (!SRV.on || !lesson) return;
    var page = curPage, request = ++historyRequest;
    var legacyLink = !readerRestored && requestedThread && !explicitPage;
    fetch("/api/threads?lesson=" + encodeURIComponent(lesson) + (legacyLink ? "" : "&page=" + page),
          {cache:"no-store"})
      .then(function(r){ return r.json(); })
      .then(function(j){
        if (request !== historyRequest || page !== curPage) return;
        if (!j || !j.ok || !Array.isArray(j.threads)) throw new Error("记录暂不可读取");
        window.__threads = legacyLink ? j.threads : j.threads.filter(function(th){ return th.page === page; });
        threadsPage = page;
        var drafts = branchDrafts(), savedDraft = false;
        window.__threads.forEach(function(th){
          if (th.branch && drafts[th.tid]) { delete drafts[th.tid]; savedDraft = true; }
        });
        if (savedDraft) rememberReader({branches:drafts});
        fillMarkAnswers();
        var pending = window.__pendingMark;
        window.__pendingMark = null;
        if (pending && marks()[activeMark] === pending && !document.getElementById("qbox").value){
          openMark(activeMark);
        }
        if (readerRestored) showPageHistory();
        else restoreReader();
        updateTree();
        if (legacyLink && curPage !== page) loadLadder();
      })
      .catch(function(){
        if (request === historyRequest) toast("暂未读到本页讲解，当前输入已保留。");
      });
  }
  window.__reloadLadder = loadLadder;
  window.__redraw = function(){ try { render(); } catch(e){} };

  // 当前正在针对哪个框问（① 拖完自动指向它；点侧栏对话里的「框③」也能切过来）
  var activeMark = -1;
  function updateCtx(){
    var el = document.getElementById("qctx");
    if (!el) return;
    var m = marks()[activeMark];
    var page = curPage;
    var th = threadOnPage(window.__curTid) || branchDrafts()[window.__curTid];
    var rect = m && m.p === page ? m.r : (th && th.rect) || rectOfTid(window.__curTid);
    var selected = rect && !(rect[0] === 0 && rect[1] === 0 && rect[2] === 100 && rect[3] === 100);
    el.className = "qctx on";
    el.textContent = "正在问：第 " + page + " 页 · " + (selected ? "选区" : "整页") + (th && th.branch ? " · 分支" : "");
    var guide = document.getElementById("p-guide");
    var scope = page + ":" + (selected ? rect.join("_") : "page");
    if (guide && document.body.dataset.questionScope !== scope) guide.open = false;
    document.body.dataset.questionScope = scope;
    var send = document.getElementById("qsend");
    var tid = window.__curTid || (m && m.p === page ? markTid(m) : "page:p" + page);
    var pending = !!pendingTurn(tid);
    if (send){ send.disabled = pending; send.textContent = pending ? "回答中…" : "发送"; }
    var status = document.getElementById("question-status");
    if (status) status.textContent = pending ? "正在回答第 " + page + " 页的问题…" : "";
    updateTree();
  }
  window.__updateReaderContext = updateCtx;

  // ---- 侧栏 AI 常驻输入：上下文 = 当前页 ----
  function sendQ(){
    var box = document.getElementById("qbox");
    var q = (box.value || "").trim();
    if (!q) return;
    if (!SRV.on){
      rememberDraft();
      if (SRV.checking){ toast("正在检查连接，输入已保留"); return; }
      srvPing(function(){
        if (SRV.on){
          if (window.__reloadMarks) window.__reloadMarks();
          if (window.__reloadLadder) window.__reloadLadder();
        }
        toast(SRV.on ? "已重新连接，问题已保留；请点发送" : "本地服务暂不可用，输入已保留；可点发送再次检查");
      });
      return;
    }
    var pg = curPage;
    var mark = marks()[activeMark], pm = mark && mark.p === pg ? mark : null;
    var thread = pm ? threadOfMark(pm) : threadOnPage(window.__curTid) || branchDrafts()[window.__curTid];
    var tid = (thread && thread.tid) || (pm ? markTid(pm) : (window.__curTid || "page:p" + pg));
    if (pendingTurn(tid)){ toast("本处讲解正在回答，输入已保留"); return; }
    var rect = (pm && pm.r) || (thread && thread.rect) || rectOfTid(tid) || [0,0,100,100];
    var mode = (document.getElementById("q-mode") || {}).value || "explain";
    var imageChoice = (document.getElementById("q-image") || {}).value || "auto";
    var attach = imageChoice === "on" ? true : imageChoice === "off" ? false : "auto";
    var key = draftKey(window.__curTid || "", pg);
    var requestId = askId(key, q, mode, attach, rect);
    box.value = "";
    rememberDraft();
    if (pm && !pm.q){ pm.q = q; save(); render(); }
    ladderAsk({session:(document.body.dataset.lesson || "") + ":p" + pg,
               page:pg, rect:rect, tid:tid, learningMode:mode,
               pageText:(PAGES.find(function(p){ return p.n === pg; }) || {}).t || "",
               attachImage:attach, draftKey:key, requestId:requestId, branch:thread && thread.branch},
              document.getElementById("p-ai"), q, pm);
    savePageScope();
  }
  var _qs = document.getElementById("qsend");
  if (_qs) _qs.addEventListener("click", sendQ);
  var _qb = document.getElementById("qbox");
  if (_qb) _qb.addEventListener("input", rememberDraft);
  if (_qb) _qb.addEventListener("keydown", function(e){
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229){ e.preventDefault(); sendQ(); }
  });

  // ★ ③ 敲页码直接跳（132 页靠滚太慢）
  var _pi = document.getElementById("pinput");
  if (_pi) _pi.addEventListener("keydown", function(e){
    if (e.key !== "Enter") return;
    var n = parseInt(_pi.value, 10);
    if (n >= 1 && n <= PAGES.length) jumpTo(n);
    else _pi.value = String(curPage);
    _pi.blur();
  });
  // `/` 聚焦输入框（少一次鼠标）
  document.addEventListener("keydown", function(e){
    if (e.key === "/" && e.target.tagName !== "INPUT" && e.target.tagName !== "TEXTAREA"){
      e.preventDefault();
      var b = document.getElementById("qbox");
      if (b) b.focus();
    }
  });

  function start(){
    buildAll(); render();
    var tree = document.getElementById('reader-tree'), desktopTree = matchMedia('(min-width:1160px)');
    tree.open = desktopTree.matches;
    desktopTree.addEventListener('change', function(event){ tree.open = event.matches; });
    var page = explicitPage ? Number(explicitPage[1]) : Number(initialView.page || 1);
    if (page >= 1 && PAGES.some(function(p){ return p.n === page; })) jumpTo(page, true);
    else updateCtx();
    watchScroll();
    srvPing(function(){ if (SRV.on){ loadMarks(); loadLadder(); } });
  }
  if (document.readyState === "loading") window.addEventListener("load", start);
  else start();
})();
"""


def build_survey(course_label: str, chapter: dict, pages: list[dict],
                 html_name: str = "", lesson_id: str = "", *, course_url: str = "",
                 related_links: str = "") -> str:
    """生成「过课件」页：翻页看原件 + 拖框标记 + 框上提问。

    这一页**不出题、不给答案、不提炼** —— 它的唯一目的是让你产生两种信号：
    「这里重要」（划线，零成本）与「这里我不懂」（提问，要打字）。
    这两种信号随后会随导出的 JSON 进账本，并**支配**后面两步：
    知识点会标注"你在这一页标记过 N 处"，问题清单位居库的主入口。
    """
    import json as _json
    from urllib.parse import quote
    import page_guide_ui
    import reader_display
    import reader_tree_ui
    plist = [{"n": p["no"], "src": p["src"], "t": (p.get("text") or "")[:1200],
              "w": p.get("width", 0), "h": p.get("height", 0)}
             for p in pages if p.get("src")]
    if not plist:
        plist = [{"n": 0, "src": "", "t": ""}]
    lesson_id = lesson_id or f"{course_label}:{chapter.get('id')}:{html_name or 'survey'}:survey"
    outline = chapter.get("outline") or {}
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>过课件 · {esc(outline.get('title') or chapter.get('label') or course_label)}</title>
<style>{_SURVEY_CSS}{page_guide_ui.CSS}{reader_display.CSS}{reader_tree_ui.CSS}{mathtext.CSS}</style>
</head>
<body data-lesson="{esc(lesson_id)}" data-mode="survey" data-course="{esc(course_label)}">

<div class="wrap">
<main id="main">
  <div class="bar">
    <span class="hint">第</span>
    <input id="pinput" value="1" inputmode="numeric" aria-label="跳到第几页">
    <span class="hint">/ {len(plist)} 页</span>
    <button id="mkbtn" title="打开后，在课件上拖动以标记选区">标框提问</button>
    <a href="{esc(course_url or '/_c/' + quote(course_label, safe=''))}">返回课程</a>
    {related_links}
    <details class="reader-tools"><summary>阅读工具</summary><div class="reader-menu">
      <button id="topbtn">回顶部</button>
      <button id="expbtn">导出</button>
    </div></details>
    <span id="srvbadge"></span>
  </div>
  <div class="scroller" id="scroller">
    <div id="stage"></div>
  </div>
</main>

<aside id="side">
  <div class="reader-heading"><strong>讲解</strong><button id="reader-width" aria-pressed="false">展开讲解</button></div>
  <div class="panel on" id="p-ai">
    <div class="scope-bar"><div id="qctx" class="qctx" role="status" aria-live="polite"></div></div>
    <div id="study-workspace">
      {reader_tree_ui.PANEL}
      <div id="explain-scroll">
        {page_guide_ui.PANEL}
        <div id="branch-origin" hidden></div>
        <div id="ladderflow">
          <div class="turn ctx">提问当前页，或拖框询问具体内容。</div>
        </div>
      </div>
    </div>
    <div class="composer">
      <details id="ask-settings"><summary>提问选项</summary>
      <div class="composer-tools"><label for="q-mode">回答方式</label><select id="q-mode"><option value="explain">直接讲清楚</option><option value="practice">先给提示，让我试试</option></select></div>
      <label class="composer-tools" for="q-image">原图 <select id="q-image"><option value="auto">按需附图</option><option value="on">附上原图</option><option value="off">只发文字</option></select></label></details>
      <div class="lrow">
        <textarea id="qbox" rows="2" maxlength="4000" aria-label="向 AI 提问" placeholder="这里哪里没看懂？Enter 发送，Shift+Enter 换行"></textarea>
        <button id="qsend" class="primary">发送</button>
      </div>
      <div id="question-status" role="status" aria-live="polite"></div>
    </div>
  </div>

</aside>
</div>

<div id="toast"></div>
{reader_display.MODAL}

<script>window.__PAGES__ = {_json.dumps(plist, ensure_ascii=False).replace('<', chr(92) + 'u003c')};
window.__COURSE__ = {_json.dumps(course_label, ensure_ascii=False).replace('<', chr(92) + 'u003c')};</script>
<script>{_NET_JS}</script>
<script>{reader_tree_ui.JS}</script>
<script>{_SURVEY_JS}</script>
<script>{page_guide_ui.JS}</script>
<script>{reader_display.JS}</script>
{mathtext.SCRIPT}
</body>
</html>
"""


def clean_orphans(lessons_dir: str, produced: set[str], mode: str) -> int:
    """删掉 `lessons/` 里**同一课型**的孤儿课文件，返回删除个数。

    ★ 回归（真实事故）：早先的逻辑是"本次没产出的一律删"。跑一次
    `--mode survey`（整讲只出 1 页）时，它**把 15 节 ask-first 课全删了**。

    多种课型是**并存互不覆盖**的设计（文件名与 localStorage 键都带课型），
    所以清理也必须按课型分开 —— 课型写在每个文件自己的 `data-mode` 上。
    只读文件头 4KB 判断，不去解析整个 HTML。
    """
    n = 0
    if not os.path.isdir(lessons_dir):
        return 0
    tag = f'data-mode="{mode}"'
    for fn in sorted(os.listdir(lessons_dir)):
        fp = os.path.join(lessons_dir, fn)
        if not fn.lower().endswith(".html"):
            continue
        if os.path.normcase(os.path.abspath(fp)) in produced:
            continue
        try:
            head = open(fp, encoding="utf-8", errors="replace").read(4000)
        except OSError:
            continue
        if tag in head:
            os.remove(fp)
            n += 1
    return n


def _answer_block(k: dict) -> str:
    pts = k.get("points") or []
    if not pts:
        return ""
    lis = "".join(f"<li>{esc(p)}</li>" for p in pts)
    return (f'<div class="answer"><div class="lb">参考答案</div>'
            f"<ol>{lis}</ol></div>")


def _question(qtext: str, qid: str, answer_html: str, mode: str = MODE_ASK) -> str:
    """一道题。

    两种形态（对应两条管道）：

    - `ask-first`（记忆型，如生物）：**先答 → 揭晓 → 自评**。
      检索练习：答案默认藏起来，逼你先回忆。
    - `teach-first`（数理）：讲解已经先展开了，这里是**出题考你**，
      作答区是**贴手写解答**而不是打字 ——
      用户原话：「我用平板做答，**有过程**」。
      数学物理的解答打字打不出来，而且过程本身就是要被看见的东西。

    「不知道/不确定」永不算错（抄 amosblomqvist/learn 的 correct|wrong|dont_know）。
    """
    if mode == MODE_TEACH:
        # 数理：作答**不在这里贴**。用户原话：「我希望所有问题我可以在最后一次上传，
        # 每个问题平板导出很烦很影响效率」——
        # 每题一个上传框 = 每做一题就得从平板导出一次，把学习切成碎步。
        # 所以贴图区移到页面末尾，**全部写完一次性传**（见 _upload_section）。
        answer_area = answer_html
    else:
        # ★ 这里必须带上 answer_html。第一版只放了 textarea，
        #   结果背记课的「看答案」点开是空的 —— 答案块整个没生成（实测抓到）。
        answer_area = ('<textarea placeholder="先自己答一遍（哪怕只写关键词）'
                       '—— 直接看答案等于没学"></textarea>\n  ' + answer_html)

    return f"""<div class="q" data-q="{esc(qid)}">
  <div class="ask">{esc(qtext)}</div>
  {answer_area}
  <div class="row">
    <button data-reveal>看答案</button>
    <span class="hint">答完再点。想不起来也算正常，那正是你该复习的地方。</span>
  </div>
  <div class="row">
    <span class="hint">刚才那题：</span>
    <button data-grade="ok">✅ 会</button>
    <button data-grade="mid">🤔 不确定</button>
    <button data-grade="no">❌ 不会</button>
    <span class="graded"></span>
  </div>
  <div class="hint" style="margin-top:6px">
    💡 <b>答案里看到不懂的词，直接用鼠标选中它</b> —— 会浮出一个「问这个」按钮。
  </div>
</div>"""


def _kc_section(i: int, k: dict, img_rel: str | None, page: int,
                mode: str = MODE_ASK, mk: dict | None = None) -> str:
    label = esc(k.get("label"))
    tags = []
    imp = {"must": "必须掌握", "key": "重点", "freq": "常考"}.get(k.get("importance") or "")
    if imp:
        tags.append(f'<span class="tag">{esc(imp)}</span>')
    if k.get("is_hub"):
        tags.append('<span class="tag hub">枢纽</span>')

    # ★ 第一遍的产出支配这一步：你在过课件时对这一页划过线 / 提过问，
    #   就显示在这里。让他一眼看到"这块是我自己觉得重要的"，
    #   而不是只有程序判定的"必须掌握/枢纽"。
    badge = ""
    if mk and mk.get("n"):
        q = mk.get("q") or 0
        badge = (f'<div class="minebadge">✍️ 你在第 {page} 页标记过 '
                 f'<b>{mk["n"]}</b> 处'
                 + (f'，其中提问 <b>{q}</b> 条' if q else "")
                 + "</div>")
        for m in (mk.get("marks") or []):
            if m.get("q"):
                badge += f'<div class="mineq">❓ {esc(m["q"])}</div>'

    qs = list(k.get("self_test") or [])
    ans = _answer_block(k)
    qhtml = "".join(_question(q, f"{k['id']}#{n}", ans, mode) for n, q in enumerate(qs))
    if not qhtml:
        qhtml = ('<div class="hint">这一条暂时没有自测题 —— 你自己试着说出它的定义，'
                 '再展开对答案。</div>')

    fig = ""
    if img_rel:
        # 说明里写"PDF 第 N 页"而不是"课件第 N 页"：课件自己印的页码常与 PDF
        # 物理页序差 1（封面无页码）。实测用户看到"课件第 19 页"而图上写着 18，
        # 会以为程序找错了页。
        fig = (f'<figure><img src="{esc(img_rel)}" alt="PDF 第 {page} 页" loading="lazy">'
               f'<figcaption>原课件 PDF 第 {page} 页 · 点图放大 · 答案以这一页为准'
               f'</figcaption></figure>')
    points = ''.join(f'<li>{esc(p)}</li>' for p in (k.get('points') or []))

    if mode == MODE_TEACH:
        # 数理：**先教**（讲解默认展开）→ 再考。用户原话「你教授我——我记笔记——
        # 你出题考我——我用平板做答」。所以不能像记忆型那样一上来就出题。
        body = f"""<div class="teachbox">
    <div class="lb">先看这一节要讲什么</div>
    {fig}
    <ul class="points">{points}</ul>
  </div>
  <div class="lesson-note">
    看完先别急着往下 —— <b>在平板上把这一页自己推一遍 / 记一遍</b>，再回来做题。
  </div>
  <div class="lb" style="font-size:12px;color:var(--dim);letter-spacing:.06em">
    下面考你（把解答过程写在平板上，再贴上来）</div>
  {qhtml}"""
    else:
        body = f"""{qhtml}
  <details class="expand">
    <summary>展开：课件原页 + 要点（想不出来的时候再看）</summary>
    {fig}
    <ul class="points">{points}</ul>
  </details>"""

    cls = "kc teach" if mode == MODE_TEACH else "kc"
    return f"""<section class="{cls}" id="kc{i}">
  <div class="kcno">第 {i} 个知识点 · {esc(k.get('type') or '')}</div>
  <h2>{label}{''.join(tags)}</h2>
  {badge}
  {body}
</section>"""


def _upload_section(n_kc: int, n_q: int) -> str:
    """数理课的**统一作答上传区** —— 放在页面末尾，全部写完一次传。

    ★ 用户原话：「我希望所有问题我可以在最后一次上传，**每个问题平板导出很烦
    很影响效率**」。所以不做"每题一个上传框"：从平板导出一次已经够烦，
    让他每做一题导出一次，等于把连续的学习切成碎步。

    每张图可以**可选**地标一下对应哪几题（不标也能用）—— 他在纸上自己会写题号，
    程序不强制建立对应关系（用户也明确说过"我觉得没必要对应"）。
    """
    return f"""<section class="askbox" id="mywork">
  <h2>✍️ 我的解答 —— 写完了再一次性传上来</h2>
  <div class="hint">
    这一节共 <b>{n_kc} 个知识点、{n_q} 道题</b>。建议：<b>在平板上按顺序把解答写完整</b>
    （写清题号、保留推导过程），全部写完后再回到这里，<b>一次性</b>把图传上来。
    不用一题一题传。
  </div>
  <div class="drop" data-drop>
    📎 <b>点这里选图</b>，或把图<b>拖进这个框</b>，也可以直接 <b>Ctrl+V</b> 粘贴<br>
    <span style="font-size:13px">可以一次选多张；分几次传也行，都会攒在这里。</span>
    <input type="file" accept="image/*" multiple>
  </div>
  <div class="hint" id="shottip" style="margin-top:8px"></div>
  <div class="shotlist" id="shotlist"></div>
  <div class="row">
    <span class="hint" id="shotcount"></span>
    <button id="expbtn2">导出我的作答</button>
  </div>
</section>"""


def build_lesson(course_label: str, chapter: dict, part: str,
                 kc_list: list[dict], img_rel_of, mode: str = MODE_ASK,
                 marks_by_page: dict | None = None,
                 mistakes_by_lesson: dict | None = None) -> str:
    """生成一节 HTML 课。`img_rel_of(kc) -> (相对路径 or None, 页号)`。

    `mistakes_by_lesson`：账本里的错题按节分好（键 = lesson id，值 = 那几条）。
    本节有错题时，页头挂一个「❌ 我的错题」区块（判据
    `../../.ai-memory/mistakes-req.md` Q7）—— 做错过的题就在眼前这一页上，
    不用再回工作台翻。没有就不挂（每页都来一行「0 条」只是噪音）。
    """
    if mode not in MODES:
        mode = MODE_ASK
    outline = chapter.get("outline") or {}
    title = f"{part}"
    goals = outline.get("objectives") or []
    n_q = sum(len(k.get("self_test") or []) for k in kc_list)
    lesson_id = f"{course_label}:{chapter.get('id')}:{part}:{mode}"

    goal_html = ""
    if goals:
        goal_html = ('<div class="goal"><b>这一讲课件写明要你会：</b>'
                     + esc("；".join(goals)) + "</div>")

    secs = []
    n_marked = 0
    for i, k in enumerate(kc_list, 1):
        rel, page = img_rel_of(k)
        mk = (marks_by_page or {}).get(int(page or 0))
        if mk:
            n_marked += 1
        secs.append(_kc_section(i, k, rel, page, mode, mk))

    # 你自己划过线的页 —— 放在最上面。第一遍的产出**支配**这一步，
    # 而不是被埋在笔记第 40 行（这正是用户说"先看课件"时真正想要的东西）。
    mine_html = ""
    if marks_by_page:
        rows = []
        for k in kc_list:
            _rel, page = img_rel_of(k)
            mk = marks_by_page.get(int(page or 0))
            if mk:
                rows.append((page, k.get("label"), mk))
        if rows:
            mine_html = ('<div class="goal" style="border-left-color:#b45309">'
                         '<b>你自己划过的线（过课件时标记的）：</b>'
                         + "；".join(f'第 {p} 页 {esc(lb)}（{m["n"]} 处'
                                     + (f'，提问 {m["q"]} 条' if m.get("q") else "")
                                     + "）" for p, lb, m in rows)
                         + "</div>")

    # ❌ 本节那几条错题（判据 mistakes-req.md Q7）。区块的 HTML 由 mistakes_html 出，
    # 免得课页与单元页各拼一份、日后漂掉；这里只负责"取本节那几条"。
    mk_html = ""
    if mistakes_by_lesson:
        rows = mistakes_by_lesson.get(lesson_id) or []
        if rows:
            import mistakes_html
            mk_html = mistakes_html.section_html(course_label, rows)

    # 收尾：把这一节的问题再列一遍（问题为第一等公民）
    all_q = [(k.get("label"), q) for k in kc_list for q in (k.get("self_test") or [])]
    checklist = "".join(
        f'<li><b>{esc(lb)}</b>：{esc(q)}</li>' for lb, q in all_q)

    if mode == MODE_TEACH:
        howto = (f"{len(kc_list)} 个知识点 · {n_q} 道题。<b>顺序是先教后考</b> —— "
                 f"先把每节的讲解看一遍、在平板上自己推一遍，再看下面的题，"
                 f"把解答过程写在平板上贴上来。")
    else:
        howto = (f"{len(kc_list)} 个知识点 · {n_q} 道题。"
                 f"<b>顺序是先问后看</b> —— 先自己答，答完再揭晓；"
                 f"答不上来的地方才是你真正要学的地方。")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · {esc(course_label)}</title>
<style>{_CSS}{mathtext.CSS}</style>
</head>
<body data-lesson="{esc(lesson_id)}" data-mode="{esc(mode)}" data-course="{esc(course_label)}">
<div class="wrap">

<header class="top">
  <div class="crumb">{esc(course_label)} · {esc(outline.get('title') or chapter.get('label') or '')}</div>
  <h1>{esc(title)}</h1>
  <div class="hint">{howto}</div>
  {goal_html}
  {mine_html}
  {mk_html}
  <div class="bar"><i></i></div>
  <div class="stat"><span class="done">0 / {n_q} 题已自评</span>
    <span>进度只存在本机浏览器里</span></div>
</header>

{''.join(secs)}

{_upload_section(len(kc_list), n_q) if mode == MODE_TEACH else ""}

<section class="askbox">
  <h2>还是要问？</h2>
  <div class="hint">这一节里没讲清楚、或者你想深挖的地方，写在这里。
  <b>答案里看到不懂的词，直接用鼠标选中它</b>，会浮出一个「问这个」按钮，点了就把那个词带到这里来。
  它会存在本机；导出后可以让程序把它并进你的账本（和你在逐页精读器里的框选追问同一套）。</div>
  <textarea id="asktext" placeholder="例如：质点在圆弧内表面下滑时，法向方程里的 N 为什么不能直接写成 mg？"></textarea>
  <div class="row">
    <button id="addask" class="primary">记下这个问题</button>
    <button id="copyask">复制全部</button>
    <button id="expbtn">导出我的作答</button>
    <span class="hint" id="askcount"></span>
  </div>
  <div class="mine" id="minelist"></div>
</section>

<section class="kc" id="wrapup">
  <div class="kcno">收尾</div>
  <h2>这一节学完，你应该能答出这 {len(all_q)} 个问题</h2>
  <ul class="points">{checklist}</ul>
  <div class="hint" style="margin-top:12px">
    任何一条答不上来，就回到上面那一条重做一遍 —— 不用重读整节。
  </div>
</section>

<footer>
  由 course-pipeline 生成 · 这一页完全离线，双击即可打开<br>
  内容来自课件原文与程序提取，<b>以课件原页为准</b>
</footer>

</div>
<div id="lb"><img alt=""></div>
<script>{_JS}</script>
{mathtext.SCRIPT}
</body>
</html>
"""


def write_lesson(course_root: str, filename: str, html_text: str) -> str:
    """写到 `<课程>/lessons/<filename>.html`，返回路径。"""
    d = os.path.join(course_root, "lessons")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, filename + ".html")
    atomic_write_text(p, html_text)
    return p
