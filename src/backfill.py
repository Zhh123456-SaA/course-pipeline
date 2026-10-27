# -*- coding: utf-8 -*-
"""存量补讲：把「整段都在反问、一次讲解都没给」的老对话**补一次完整讲解**。

## 为什么需要它（用户裁决，判据 `.ai-memory/tutor-answer-first-req.md`）

老阶梯（抄 Flagrare/llm-tutor）一律**先反问、连续卡壳 3 次才给答案**，
而他**一直在认真回答** —— 卡壳计数到不了 3，于是永远停在反问上。
实测生物第 16 页那段对话（账本 `.ledger/study.json`，tid `m16-1_6_98_49`）：

    9 轮，gave_answer 全 false，卡壳最高只到 2 → 一次讲解都没给出来，
    连带 0 张卡（出卡闸门要求 gave_answer）。

改 prompt（`src/serve.py` 的按题型分流）只救得了**以后**的对话；
账本里这些段要**补讲**：拿整段来回当上下文，让 AI 把该讲的讲一遍，
作为该段**新的一轮**写回账本（`backfill: true` + `gave_answer: true`）——
这样它既能被读到（侧栏「我的对话」/ Obsidian），也能出卡。

## 三条规矩

1. **先备份**：动手前把 `study.json` 备到 `.ledger/backups/`
   （账本是唯一真相源，删错/写错都没法重建）；
2. **幂等**：同一段已经补过就不补（认 `backfill` 标记），重跑不产生新轮次；
3. **只写账本**：不碰 `source/`，也不碰学习库里不是我们的未提交改动。
"""
from __future__ import annotations

import os

import engine
import serve
import study

#: 补讲轮的 `q` 字段。**故意不是一句问题**：他当时没问这句。
#: 出卡时 `cards._front_question` 会退回到「这一段开头那一问」当题面
#: （`（补讲）` 只有 4 个字，过不了它的题面闸门）—— 正好是我们要的那一问。
BACKFILL_Q = "（补讲）"

#: 喂给模型的来回最多多少轮。太长的段落**掐中间留头尾**：
#: 他最开始问的是什么、最后卡在哪，才是补讲要接的地方。
MAX_TURNS = 24

SYSTEM = """你是一位助教。下面是你和这位学生之前的一整段对话：
你从头到尾都在反问他，**一次都没有把答案讲出来**。现在把该讲的补上。

要求：
1. **只输出讲解本身**：不要复述任务、不要「好的/当然」、不要标题、
   不要 markdown 围栏、不要 JSON。
2. 直接回答他**最开始问的那个问题**；他后面几轮答对的、答歪的，一并讲清楚。
3. 中文、口语一点，像坐在旁边的助教。200~400 字。
4. 结尾**不要再问问题** —— 他已经在别处被问够了。"""


def needs_backfill(th: dict) -> bool:
    """这一段要不要补讲：**整段一次讲解都没有**，且轮数 ≥ 2。

    轮数 < 2 的段不补：一问一答里没有来回，补讲等于重新出题，
    交给他在页面上重新问一遍更干净（也省一次模型调用）。
    """
    turns = th.get("turns") or []
    if len(turns) < 2:
        return False
    return not any(t.get("gave_answer") for t in turns)


def already_backfilled(course_dir: str, th: dict) -> bool:
    """这一段是不是**已经补过**了（幂等的判据：认 `backfill` 标记）。"""
    tid = str(th.get("tid") or "")
    page = int(th.get("page") or 0)
    lesson = str(th.get("lesson") or "")
    for x in study.ladder_of(course_dir, lesson):
        if x.get("backfill") and study._match_tid(x, tid, page):
            return True
    return False


def transcript(turns: list[dict], limit: int = MAX_TURNS) -> str:
    """把整段来回排成给模型看的文本（过长则掐中间、留头尾）。"""
    rows = list(turns or [])
    if len(rows) > limit:
        half = limit // 2
        rows = rows[:half] + [{"q": "（中间若干轮略）", "a": ""}] + rows[-half:]
    out: list[str] = []
    for t in rows:
        q = (t.get("q") or "").strip()[:200]
        a = (t.get("a") or "").strip()[:400]
        out.append(f"- 他：{q}\n- 你：{a}")
    return "\n".join(out)


def build_prompt(th: dict) -> str:
    turns = th.get("turns") or []
    return (f"【这段对话一共 {len(turns)} 轮】\n"
            f"{transcript(turns)}\n\n"
            f"【他最开始问的】\n{(th.get('title') or '').strip()}\n\n"
            f"请把该讲的完整讲一遍。")


def backfill_one(course_dir: str, th: dict, dry_run: bool = False) -> dict:
    """给一段对话补一次讲解（真调模型）。返回 `{ok, tid, chars, msg}`。"""
    tid = str(th.get("tid") or "")
    if not needs_backfill(th):
        return {"ok": False, "tid": tid, "msg": "这一段不需要补讲"}
    if already_backfilled(course_dir, th):
        return {"ok": False, "tid": tid, "msg": "已经补过了（幂等跳过）"}
    if dry_run:
        return {"ok": False, "tid": tid, "msg": "dry-run：只看要不要补，不调模型"}
    ok, why = engine.available('api')
    if not ok:
        return {"ok": False, "tid": tid, "msg": f"引擎不可用：{why}"}
    try:
        # 批量补讲不是「自动回复」，继续走原 API；订阅额度留给阅读器。
        text, _meta = engine.chat(SYSTEM, build_prompt(th), max_tokens=1600, backend='api')
    except Exception as e:  # noqa: BLE001 - 一段补失败不该让整批断掉
        return {"ok": False, "tid": tid, "msg": f"{type(e).__name__}: {e}"}
    text = engine.strip_think(text or "").strip()
    # ★ 质量闸门：补出来的必须**真的是讲解**。宁可少补一段，
    #   也不能把一句反问当成"答案"写进账本 —— 那就是垃圾卡。
    if not serve.looks_like_explanation(text):
        return {"ok": False, "tid": tid,
                "msg": f"补出来的不像讲解（{len(text)} 字），不写账本"}
    sel = ""
    for t in th.get("turns") or []:
        if (t.get("sel") or "").strip():
            sel = t["sel"]
            break
    study.append_ladder(course_dir, str(th.get("lesson") or ""),
                        int(th.get("page") or 0), BACKFILL_Q, text,
                        gave_answer=True, tid=tid, sel=sel, backfill=True)
    return {"ok": True, "tid": tid, "chars": len(text), "text": text}


def backfill(root: str, dry_run: bool = False) -> list[str]:
    """扫 `root`（课程目录或库根），把该补讲的段补上。返回报告行。

    `dry_run=True` 只列出要补哪些段，**不调模型、不写账本**。
    """
    report: list[str] = []
    dirs = study.course_dirs(root)
    if not dirs:
        return [f"[补讲] 没找到带账本的课程目录：{root}"]
    for cdir in dirs:
        name = os.path.basename(cdir.rstrip("\\/")) or cdir
        todo = [th for th in study.threads_of(cdir)
                if needs_backfill(th) and not already_backfilled(cdir, th)]
        if not todo:
            report.append(f"[补讲] {name}：没有需要补讲的段")
            continue
        heads = "、".join(f"{th.get('tid')}（{len(th.get('turns') or [])} 轮）"
                          for th in todo[:6])
        report.append(f"[补讲] {name}：{len(todo)} 段要补 —— {heads}"
                      + ("…" if len(todo) > 6 else ""))
        if dry_run:
            continue
        # ★ 动手前先备份（这一门课的账本一份）
        got = study.backup_study(cdir)
        report.append(f"[补讲] {name}：已备份账本 → {os.path.basename(got) if got else '（无账本可备）'}")
        done = 0
        for th in todo:
            r = backfill_one(cdir, th)
            if r.get("ok"):
                done += 1
                report.append(f"[补讲]   {r['tid']}：补了 {r['chars']} 字")
            else:
                report.append(f"[补讲]   {r.get('tid')}：跳过 —— {r.get('msg')}")
        report.append(f"[补讲] {name}：补了 {done}/{len(todo)} 段")
    return report
