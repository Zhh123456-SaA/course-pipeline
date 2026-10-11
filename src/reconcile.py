# -*- coding: utf-8 -*-
"""③ 对账层：把「我写的设计稿」和「靶子工程的现扫事实」**确定性地**比一遍。

判据：`../../.ai-memory/workbench-reconcile-req.md`（用户裁决 **A+B 档**）。

## 为什么必须是"确定性"的

判分不该靠模型。能现扫的事实（哪个文件在、谁依赖谁）由**程序**判 ✓/✗；
判不了的（"这个职责写得对不对"）**老实标 `unknown`**，交给 AI 评审去问。
—— 与刚验收的「按题型分流」同构：**事实交给程序，思考交给 AI**。

## 三种结果，没有第四种

- `ok`：和你写的一致（附"现扫到的"是什么）
- `bad`：对不上（附"你写的 vs 现扫到的"，必须能看出差在哪）
- `unknown`：**判不了**（绝不假装判了 —— 假 ✓ 比没有对账更坏）

## 边界

只读靶子（复用 `targets.scan` + `targets.fingerprint`，跑完带 `untouched`）；
扫不到靶子（没配目录 / 目录不在）就返回一句人话，**不猜**。
"""
from __future__ import annotations

import os
import re

import targets

#: 表单的三段 + 自由区。**页面就照这份声明渲染**（跟 targets.TARGETS 同一性质：
#: 声明式、可评审、可 diff；改这里页面就变，不许在 HTML 里另写一份）。
SECTIONS: list[dict] = [
    {"key": "components", "no": "①", "title": "组件 / 模块表",
     "hint": "一行一个组件。名字写成靶子里的**文件名**（如 engine.js）—— 对账要靠它。",
     "cols": [{"k": "name", "label": "组件 / 文件名"},
              {"k": "duty", "label": "一句话职责"},
              {"k": "deps", "label": "依赖谁"},
              {"k": "used_by", "label": "被谁依赖"}]},
    {"key": "contracts", "no": "②", "title": "契约 / 接口表",
     "hint": "谁给谁提供什么、失败怎么办。写文件名的地方对账会替你验。",
     "cols": [{"k": "provider", "label": "谁提供"},
              {"k": "consumer", "label": "给谁用"},
              {"k": "io", "label": "传什么 / 回什么"},
              {"k": "on_fail", "label": "失败怎么办"}]},
    {"key": "tradeoffs", "no": "③", "title": "取舍记录",
     "hint": "Q8 的硬规矩落在这张表上：每条选择都要写清「什么条件下相反做法更好」和代价。",
     "cols": [{"k": "choice", "label": "选了什么"},
              {"k": "alt", "label": "什么条件下相反做法更好"},
              {"k": "cost", "label": "代价 / 放弃了什么"}]},
]

#: 自由区（不结构化，但对账会去里面找文件名 —— W1 的交付要求"落到文件名上"）
NOTES = {"key": "notes",
         "label": "自由区：还有什么想说的（我认错的那个边界、要证明它错得改哪个文件…）"}

#: 一格里最多留多少字 / 一段最多多少行（防手滑把整篇文章贴进一格）
MAX_CELL = 400
MAX_ROWS = 30

_ROW_KEYS = {s["key"]: [c["k"] for c in s["cols"]] for s in SECTIONS}

#: 认文件名用的（`engine.js` / `src/main.js` / `test/run.js`）
_FILE_RE = re.compile(r"[\w\-./]+\.(?:js|mjs|cjs|ts|py|json|html|css)", re.I)


def empty_form() -> dict:
    """一张空表（页面第一次打开时就是它）。"""
    f: dict = {k: [] for k in _ROW_KEYS}
    f[NOTES["key"]] = ""
    return f


def normalize(data: object) -> dict:
    """把页面/账本里来的东西洗成**固定的形状**。

    - 只认 `SECTIONS` 里声明的段与列（多出来的键一律丢掉 —— 账本里不许长野字段）；
    - 每格 `str()` 后截到 `MAX_CELL`；
    - **整行全空的行丢掉**（页面上点"加一行"又没填，不该算数）；
    - 最多 `MAX_ROWS` 行。
    """
    src = data if isinstance(data, dict) else {}
    out: dict = {}
    for key, cols in _ROW_KEYS.items():
        rows: list[dict] = []
        for r in (src.get(key) or [])[:MAX_ROWS]:
            if not isinstance(r, dict):
                continue
            one = {c: str(r.get(c) or "").strip()[:MAX_CELL] for c in cols}
            if any(one.values()):
                rows.append(one)
        out[key] = rows
    out[NOTES["key"]] = str(src.get(NOTES["key"]) or "").strip()[:4000]
    return out


def is_empty(form: dict) -> bool:
    """整份设计稿是不是一个字都没有（对账要先说这一句，别一股脑报 20 条）。"""
    f = normalize(form)
    return not any(f[k] for k in _ROW_KEYS) and not f[NOTES["key"]]


def _item(rule: str, subject: str, status: str, expect: str, got: str,
          note: str = "") -> dict:
    return {"rule": rule, "subject": subject, "status": status,
            "expect": expect, "got": got, "note": note}


def _names(cell: str) -> list[str]:
    """从一格文字里抠出文件名（保序去重，只留 basename）。"""
    out: list[str] = []
    for m in _FILE_RE.findall(cell or ""):
        b = os.path.basename(m)
        if b and b not in out:
            out.append(b)
    return out


def check_tradeoffs(form: dict) -> list[dict]:
    """**B 档**：取舍记录填全了没有（只查填没填，不查填得对不对）。

    这一条不是形式主义：Q8 的硬规矩就是"说一个做法好，必须同时说**什么条件下相反做法更好**"。
    缺了 alt 的取舍 = 只有结论没有条件，评审时最该被问的就是它。
    """
    rows = normalize(form).get("tradeoffs") or []
    if not rows:
        return [_item("B0", "取舍记录", "bad", "至少写一条取舍（选了什么 + 什么条件下相反更好 + 代价）",
                      "一条都没写", "这一周的决策一个都没落下来 —— 评审没有东西可问")]
    out: list[dict] = []
    for i, r in enumerate(rows, 1):
        who = f"取舍第 {i} 行"
        for k, what in (("choice", "选了什么"),
                        ("alt", "什么条件下相反做法更好"),
                        ("cost", "代价 / 放弃了什么")):
            if not str(r.get(k) or "").strip():
                out.append(_item("B1", who, "bad", f"{what}：必须写",
                                 "（空）",
                                 "Q8 硬规矩：只讲好处、不讲条件的取舍不算取舍"))
    return out


def check_facts(form: dict, facts: dict) -> list[dict]:
    """**A 档**：拿设计稿比现扫的事实（这一层全是确定性的）。"""
    f = normalize(form)
    files = {x.get("name") for x in (facts.get("files") or [])}
    dep_from: dict[str, set] = {}
    dep_to: dict[str, set] = {}
    for e in facts.get("deps") or []:
        dep_from.setdefault(e.get("from") or "", set()).add(e.get("to") or "")
        dep_to.setdefault(e.get("to") or "", set()).add(e.get("from") or "")
    items: list[dict] = []

    # ---- R1~R3 组件表
    for i, r in enumerate(f.get("components") or [], 1):
        raw = str(r.get("name") or "").strip()
        name = os.path.basename(raw) if raw else ""
        who = f"组件表第 {i} 行"
        if not name:
            items.append(_item("R1", who, "bad", "组件名：要写成靶子里的文件名",
                               "（空）", "没名字就没法对账，也没法在靶子里指认它"))
            continue
        if name not in files:
            items.append(_item("R1", who, "bad", "靶子里有这个名字的文件",
                               f"你写的：{raw} —— 现扫到的 {len(files)} 个 js 文件里没有它",
                               "名字写错 / 或者你把它拆成了还不存在的模块"))
            continue
        items.append(_item("R1", who, "ok", "组件存在", name))
        for rule, key, label, real in (("R2", "deps", "依赖谁", dep_from.get(name, set())),
                                       ("R3", "used_by", "被谁依赖", dep_to.get(name, set()))):
            written = set(_names(str(r.get(key) or "")))
            if written == real:
                items.append(_item(rule, who, "ok", label,
                                   "、".join(sorted(real)) or "（确实没有）"))
            else:
                bits = []
                if real - written:
                    bits.append("漏写：" + "、".join(sorted(real - written)))
                if written - real:
                    bits.append("多写（现扫的依赖图里没有）：" + "、".join(sorted(written - real)))
                items.append(_item(rule, who, "bad", label, "；".join(bits),
                                   "现扫到的是：" + ("、".join(sorted(real)) or "（没有）")))

    # ---- R4 契约表里出现的文件名
    for i, r in enumerate(f.get("contracts") or [], 1):
        who = f"契约表第 {i} 行"
        found: list[tuple[str, str]] = []
        for key, label in (("provider", "谁提供"), ("consumer", "给谁用")):
            for nm in _names(str(r.get(key) or "")):
                found.append((label, nm))
        if not found:
            items.append(_item("R4", who, "unknown", "提供方 / 使用方是不是靶子里的文件",
                               "（这格里没写文件名）",
                               "写文件名（如 engine.js）程序才能替你验；否则交给评审问"))
            continue
        for label, nm in found:
            if nm in files:
                items.append(_item("R4", who, "ok", f"{label}：{nm}", nm))
            else:
                items.append(_item("R4", who, "bad", f"{label}：{nm}",
                                   f"靶子里没有 {nm} 这个文件"))

    # ---- R5 自由区里提到的文件名（W1 的交付要求"落到文件名上"）
    notes = f.get(NOTES["key"]) or ""
    if not notes:
        items.append(_item("R5", "自由区", "unknown", "里面提到的文件名是否真的存在",
                           "（自由区是空的）",
                           "W1 的交付要求「证明它错得改哪个文件」—— 那条得写在自由区里"))
    else:
        mentioned = _names(notes)
        if not mentioned:
            items.append(_item("R5", "自由区", "unknown", "里面提到的文件名是否真的存在",
                               "（没提到任何文件名）", "写到文件名上，程序才能替你验"))
        for nm in mentioned:
            if nm in files:
                items.append(_item("R5", f"自由区提到的 {nm}", "ok", "这个文件存在", nm))
            else:
                items.append(_item("R5", f"自由区提到的 {nm}", "bad", "这个文件存在",
                                   f"靶子里没有 {nm}"))

    # ---- R6 判不了的那一格（**必须显式说"判不了"**，不许假 ✓）
    if f.get("components"):
        items.append(_item("R6", "组件表的「一句话职责」列", "unknown",
                           "职责写得对不对", "判不了（这是判断题）",
                           "这一格交给 AI 评审追问 —— 程序不冒充判分"))
    return items


def reconcile(library_root: str, form: dict, target: str = "game") -> dict:
    """跑一次对账：现扫靶子 → 比对 → 返回清单。**只读**，不动靶子一个字节。"""
    f = normalize(form)
    if is_empty(f):
        return {"ok": True, "empty": True, "items": [], "summary": {"ok": 0, "bad": 0, "unknown": 0},
                "msg": "设计稿还是空的 —— 先填点东西，对账才有对象可对"}
    d = targets.target_dir(library_root, target)
    if not d:
        return {"ok": False,
                "msg": "这个靶子还没告诉我它在哪儿（见 <库>\\.targets.json）—— 对账不猜"}
    before = targets.fingerprint(d)
    try:
        facts = targets.scan(d, target)
    finally:
        after = targets.fingerprint(d)
    if not facts.get("ok"):
        return {"ok": False, "msg": facts.get("msg") or "扫不了这个靶子"}
    items = check_facts(f, facts) + check_tradeoffs(f)
    summary = {s: sum(1 for x in items if x["status"] == s)
               for s in ("ok", "bad", "unknown")}
    return {"ok": True, "empty": False, "target": target, "dir": d,
            "at": facts.get("at") or "", "commit": facts.get("commit") or "",
            "n_files": facts.get("n_files") or 0, "items": items,
            "summary": summary, "untouched": before == after}
