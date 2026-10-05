# -*- coding: utf-8 -*-
"""靶子（target）—— 把「你自己的项目」接到工作台里，**只读**。

## 为什么要有这个模块

架构设计的 8 个单元里，一大半要求「去看代码 / 自己去验」。用户没有编程背景，
而 AI 抄进单元里的「事实」**第二天就会漂** —— 这不是假设，是已经发生的事故：

    骨架里写「prng → data → engine → search → ui → main 单向依赖」，
    实际上那只是 index.html 的**加载顺序**；真实依赖里 search 谁也不引用。
    骨架里写「search.js 是一条管道」，实际上它全文 19 行、plan() 直接抛错（S6 才实现）。

所以本模块的**唯一职责**是：**现扫事实、现跑检查**。
骨架只写「看什么」和「怎么判断」，具体数字一律不写进内容。

## 三条硬约束

1. **只读**：不写、不改、不删靶子目录里的任何东西。检查跑完比对目录指纹，
   结果里带 `untouched`（测试里另有「零改动」断言盯着）。
2. **命令白名单**：能跑的命令写在本文件的 `TARGETS` 里，**不接受外部传入的命令**。
   有超时、有输出截断。
3. **靶子目录是本机配置**（`<库>\\.targets.json`），不写死路径；
   配置缺失或目录不存在时给一句人话，不炸。

> 写这个文件时踩到的坑：中文内容里用了 ASCII 双引号 → 直接把 Python 字符串截断。
> **中文里的引号一律用「」**，别用 ASCII 的。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess

#: 读单个文件的上限（靶子工程里的大文件不该被整份读进内存）
MAX_FILE_BYTES = 2 << 20
#: 扫一个工程最多看多少个文件
MAX_FILES = 2000
#: 命令类检查的输出截断
MAX_OUTPUT = 6000
#: 命令类检查的默认超时（秒）
DEFAULT_TIMEOUT = 180

#: 靶子声明。**这是课程内容**（跟 topic.py 的骨架同一性质）：可评审、可 diff。
#: 每条检查都要说清：它在验哪条架构特征、怎么判。
TARGETS: dict[str, dict] = {
    "game": {
        "label": "游戏项目《四年》（signal-commander）",
        "kind": "js",
        "namespace": "FourYears",
        "why": "第 1~5 周的靶子。选它是因为它的硬约束**恰好就是架构特征**："
               "断网双击可开（可离线）、同种子同结果（可复现）、零构建、算法必须透明。",
        "fallback_dir": r"D:\数智作品\signal-commander",
        "checks": [
            {"id": "deps", "label": "依赖图：谁真的引用了谁",
             "kind": "scan", "tells": "验「依赖方向」—— 加载顺序 ≠ 依赖关系"},
            {"id": "zero-build", "label": "零构建 + 断网可开",
             "kind": "scan",
             "tells": "验架构特征①可离线、②零构建：入口 HTML 里不许有 "
                      "type=module、不许有外链"},
            {"id": "seed", "label": "可复现：有没有 Math.random()",
             "kind": "scan", "tells": "验架构特征③可复现：随机必须走带种子的 PRNG"},
            {"id": "tests", "label": "跑它自己的测试",
             "kind": "cmd", "cmd": ["node", "test/run.js"], "timeout": 300,
             "tells": "验「逻辑层不认识界面层」的收益：测试能在**没有浏览器**的环境跑"},
        ],
    },
    # W6 起要用的后端教具：**由 AI 按「要教的东西」造**，不假设用户能接触到真实系统
    # （用户原话：「基于你要教我的东西造，我应该不会实际接触到什么系统」）。
    "backend": {
        "label": "后端教具（待造：把 W4~W6 的风格差异摆出来）",
        "kind": "js",
        "why": "第 6~8 周的靶子。**还没造** —— 计划是一个几十行、本地能跑的报名/审批"
               "小服务，故意留下「单体 + 脚本堆」的现状，"
               "好让 W6 的「现状诊断 → 风格选择」有真东西可诊断。",
        "fallback_dir": "",
        "checks": [],
    },
}


# ---------------------------------------------------------------- 配置

def config_path(library_root: str) -> str:
    """靶子目录的本机配置（跟 library.path 同一性质：位置是用户的决定，不入库）。"""
    return os.path.join(library_root, ".targets.json")


def load_config(library_root: str) -> dict:
    try:
        with open(config_path(library_root), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def target_dir(library_root: str, tid: str) -> str:
    """这个靶子在本机哪儿：配置优先 → 声明里的兜底位置 → 空串（= 还没告诉我）。"""
    t = TARGETS.get(tid) or {}
    cfg = load_config(library_root).get(tid) or {}
    d = str(cfg.get("dir") or t.get("fallback_dir") or "").strip()
    return d if (d and os.path.isdir(d)) else ""


def available(library_root: str) -> list[dict]:
    """所有靶子的状态（给页面用）：配好没有、目录在不在、有几条检查。"""
    out = []
    for tid, t in TARGETS.items():
        d = target_dir(library_root, tid)
        out.append({"id": tid, "label": t.get("label", tid), "why": t.get("why", ""),
                    "dir": d, "ready": bool(d) and bool(t.get("checks")),
                    "n_checks": len(t.get("checks") or [])})
    return out


# ---------------------------------------------------------------- 扫描

_COMMENT_JS = re.compile(r"/\*.*?\*/|(^|[^:])//[^\n]*", re.S)
_SCRIPT_SRC = re.compile(r"<script[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"'][^>]*>", re.I)
_SCRIPT_TAG = re.compile(r"<script\b[^>]*>", re.I)
_MODULE = re.compile(r"type\s*=\s*[\"']module[\"']", re.I)
_EXTERNAL = re.compile(r"""(?:src|href)\s*=\s*["'](?:https?:)?//[^"']+""", re.I)
_MATH_RANDOM = re.compile(r"\bMath\.random\s*\(")


def namespace_of(tid: str) -> str:
    """这个靶子用的是哪个全局命名空间（传统 script 项目的模块边界就靠它）。

    声明式而不是写死 `FourYears`：换个靶子（比如 W6 的后端教具）只要改声明。
    """
    return str((TARGETS.get(tid) or {}).get("namespace") or "FourYears")


def strip_comments(text: str) -> str:
    """把 JS 注释剥掉再做结构检查。

    ★ 这条是踩过坑的：靶子工程的注释里**明确写着**「为什么不用 Math.random()」，
    朴素的字符串搜索会把这条注释当成「用了 Math.random」而误报。
    """
    return _COMMENT_JS.sub(lambda m: m.group(1) if m.group(1) else "", text)


def _read(path: str) -> str:
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            return ""
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _js_files(d: str) -> list[str]:
    """靶子工程里的 .js（只扫 `js/` 与根目录一层，够用且快）。"""
    out: list[str] = []
    for sub in ("js", ""):
        p = os.path.join(d, sub) if sub else d
        if not os.path.isdir(p):
            continue
        for name in sorted(os.listdir(p)):
            fp = os.path.join(p, name)
            if os.path.isfile(fp) and name.endswith(".js") and len(out) < MAX_FILES:
                out.append(fp)
    return out


def _now() -> str:
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def scan_html(d: str) -> dict:
    """扫入口 HTML：脚本加载顺序、有没有 ES Module、有没有外链。"""
    p = os.path.join(d, "index.html")
    if not os.path.isfile(p):
        return {"ok": False, "msg": "找不到 index.html"}
    raw = _read(p)
    tags = _SCRIPT_TAG.findall(raw)
    return {
        "ok": True,
        "scripts": _SCRIPT_SRC.findall(raw),
        "module": any(_MODULE.search(t) for t in tags),
        "external": _EXTERNAL.findall(raw),
        "has_doctype": raw.lstrip().lower().startswith("<!doctype html"),
    }


def scan(d: str, tid: str = "game") -> dict:
    """现扫靶子工程。**只读**，返回结构化事实（页面直接摆出来）。"""
    if not d or not os.path.isdir(d):
        return {"ok": False,
                "msg": "还没有告诉我这个靶子在本机哪儿（见 <库>\\.targets.json）"}
    files: list[dict] = []
    defines: dict[str, str] = {}
    ns = re.escape(namespace_of(tid))
    define_re = re.compile(rf"{ns}\.(\w+)\s*=")
    use_re = re.compile(rf"{ns}\.(\w+)")
    for fp in _js_files(d):
        raw = _read(fp)
        body = strip_comments(raw)
        name = os.path.basename(fp)
        own = sorted(set(define_re.findall(body)))
        used = sorted({x for x in use_re.findall(body) if x not in own})
        for k in own:
            defines.setdefault(k, name)
        files.append({
            "name": name, "lines": (raw.count("\n") + 1) if raw else 0,
            "defines": own, "uses": used,
            "dom": len(re.findall(r"\bdocument\.|\bwindow\.", body)),
            "random": len(_MATH_RANDOM.findall(body)),
        })
    deps = []
    for f in files:
        for u in f["uses"]:
            src = defines.get(u)
            if src and src != f["name"]:
                deps.append({"from": f["name"], "to": src, "via": u})
    seen, uniq = set(), []
    for e in sorted(deps, key=lambda x: (x["from"], x["to"])):
        k = (e["from"], e["to"])
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    # 「孤立」= 既没人引用它、它也不引用任何人。
    # 不写死"入口文件叫 main.js"：入口天然会引用别人（main → ui），所以它自己会被排除。
    used_by_someone = {e["to"] for e in uniq}
    orphans = [f["name"] for f in files
               if f["name"] not in used_by_someone and not f["uses"]]
    return {
        "ok": True,
        "dir": d,
        "at": _now(),
        "commit": _git_commit(d),
        "files": files,
        "deps": uniq,
        "deps_text": "、".join(f"{e['from']} → {e['to']}" for e in uniq) or "（没有跨文件依赖）",
        "orphans": orphans,
        "html": scan_html(d),
        "n_files": len(files),
        "total_lines": sum(f["lines"] for f in files),
    }


def _git_commit(d: str) -> str:
    """靶子工程自己的 commit（事实要能对上时间点）。失败就空串，不炸。"""
    try:
        r = subprocess.run(["git", "-C", d, "rev-parse", "--short", "HEAD"],
                           capture_output=True, encoding="utf-8", errors="replace",
                           timeout=10)
        return (r.stdout or "").strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def fingerprint(d: str) -> str:
    """靶子目录的指纹（相对路径 + 大小 + mtime）。用来证明**检查没写它**。"""
    rows: list[str] = []
    n = 0
    for root, dirs, fs in os.walk(d):
        dirs[:] = [x for x in dirs if x not in (".git", "node_modules")]
        for f in sorted(fs):
            fp = os.path.join(root, f)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            rows.append(f"{os.path.relpath(fp, d)}|{st.st_size}|{st.st_mtime_ns}")
            n += 1
            if n >= MAX_FILES:
                break
    return hashlib.sha256("\n".join(sorted(rows)).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- 检查

def _join_names(paths: list[str]) -> str:
    return " → ".join(os.path.basename(x) for x in paths)


def _scan_check(tid: str, cid: str, d: str) -> dict:
    """扫描类检查：事实来自 scan()，判据写在这里。"""
    if cid == "deps":
        s = scan(d, tid)
        if not s.get("ok"):
            return {"ok": False, "msg": s.get("msg") or "扫不了"}
        return {"ok": True, "passed": bool(s["deps"]), "output": (
            f"入口 HTML 的加载顺序：{_join_names(s['html'].get('scripts') or [])}\n"
            f"代码里的真实依赖：{s['deps_text']}\n"
            f"孤立文件（没人引用、也不引用别人）：{'、'.join(s['orphans']) or '（没有）'}\n"
            f"{s['n_files']} 个文件 · {s['total_lines']} 行"),
            "detail": "加载顺序和依赖方向是两件事 —— 后半句才决定「改动会波及谁」。"}
    if cid == "zero-build":
        h = scan_html(d)
        if not h.get("ok"):
            return {"ok": False, "msg": h.get("msg") or "扫不了"}
        bad = []
        if h["module"]:
            bad.append("用了 script type=module（file:// 下会被 CORS 拦，断网双击就废）")
        if h["external"]:
            bad.append(f"有外链 {len(h['external'])} 处：{h['external'][:3]}")
        if not h["has_doctype"]:
            bad.append("开头不是 <!DOCTYPE html>")
        return {"ok": True, "passed": not bad, "output": (
            f"脚本 {len(h['scripts'])} 个，按顺序加载：{_join_names(h['scripts'])}\n"
            + ("问题：" + "；".join(bad) if bad else "没有 ES Module、没有外链 ✓")),
            "detail": "判据是「断网双击能开」：不引外链、不用 ES Module。"}
    if cid == "seed":
        s = scan(d, tid)
        if not s.get("ok"):
            return {"ok": False, "msg": s.get("msg") or "扫不了"}
        hits = [f"{f['name']}（{f['random']} 处）" for f in s["files"] if f["random"]]
        return {"ok": True, "passed": not hits, "output": (
            ("用了 Math.random：" + "、".join(hits)) if hits
            else f"{s['n_files']} 个文件里没有 Math.random() ✓"
                 "（注释里提到它不算 —— 检查前先把注释剥掉）"),
            "detail": "判据是「同一个种子 + 同一串选择 → 逐位相同」；"
                      "随机必须走带种子的 PRNG。"}
    return {"ok": False, "msg": f"未知的扫描检查 {cid}"}


def _run_cmd(cmd: list[str], d: str, timeout: int | None) -> dict:
    """跑白名单里的一条命令。cwd = 靶子目录；超时与输出都有上限。"""
    if not cmd:
        return {"ok": False, "msg": "这条检查没写命令"}
    try:
        r = subprocess.run(cmd, cwd=d, capture_output=True, encoding="utf-8",
                           errors="replace", timeout=timeout or DEFAULT_TIMEOUT,
                           shell=False)
    except FileNotFoundError:
        return {"ok": False, "msg": f"跑不了：本机没有 {cmd[0]}"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "msg": f"超过 {timeout or DEFAULT_TIMEOUT} 秒还没跑完，已停"}
    except OSError as e:
        return {"ok": False, "msg": f"跑不了：{type(e).__name__}: {e}"}
    out = (r.stdout or "")
    if (r.stderr or "").strip():
        out += "\n[stderr]\n" + r.stderr
    if len(out) > MAX_OUTPUT:
        out = out[:MAX_OUTPUT] + f"\n…（输出太长，已截到 {MAX_OUTPUT} 字）"
    return {"ok": True, "passed": r.returncode == 0, "exit": r.returncode,
            "output": out.strip() or "（没有任何输出）",
            "detail": "退出码 0 = 它自己的测试全过。"}


def run_check(library_root: str, tid: str, cid: str) -> dict:
    """跑一条检查。**命令只从 TARGETS 白名单里取**，且跑完比对目录指纹。"""
    t = TARGETS.get(tid)
    if not t:
        return {"ok": False, "msg": f"未知靶子 {tid}"}
    spec = next((c for c in t.get("checks") or [] if c.get("id") == cid), None)
    if not spec:
        return {"ok": False, "msg": f"靶子 {tid} 里没有检查 {cid}（只跑白名单里的）"}
    d = target_dir(library_root, tid)
    if not d:
        return {"ok": False,
                "msg": f"还不知道「{t.get('label')}」在本机哪儿 —— "
                       f"在 {config_path(library_root)} 里填 dir"}

    before = fingerprint(d)
    if spec.get("kind") == "scan":
        res = _scan_check(tid, cid, d)
    elif spec.get("kind") == "cmd":
        res = _run_cmd(spec.get("cmd") or [], d, spec.get("timeout"))
    else:
        res = {"ok": False, "msg": f"未知检查类型 {spec.get('kind')}"}
    after = fingerprint(d)
    res.update({"id": cid, "label": spec.get("label") or cid,
                "tells": spec.get("tells") or "", "target": tid, "dir": d,
                "at": _now(), "untouched": before == after,
                "cmd": (" ".join(spec.get("cmd") or [])
                        if spec.get("kind") == "cmd" else "")})
    return res


def summary(library_root: str, tid: str) -> list[str]:
    """给 CLI 用：扫一遍 + 把每条检查跑一遍，返回报告行。"""
    t = TARGETS.get(tid) or {}
    out = [f"[target] {t.get('label', tid)}"]
    d = target_dir(library_root, tid)
    if not d:
        out.append(f"[warn ] 还没配置目录（{config_path(library_root)} 里的 {tid}.dir），"
                   f"声明里的兜底位置是 {t.get('fallback_dir') or '（空）'}")
        return out
    s = scan(d, tid)
    out.append(f"[scan ] {d}")
    if s.get("ok"):
        out.append(f"        {s['n_files']} 个文件 · {s['total_lines']} 行 · "
                   f"commit {s['commit'] or '?'}")
        out.append(f"        依赖：{s['deps_text']}")
        out.append(f"        孤立文件：{'、'.join(s['orphans']) or '（没有）'}")
    else:
        out.append(f"        {s.get('msg')}")
    for c in t.get("checks") or []:
        r = run_check(library_root, tid, c["id"])
        mark = "✓" if r.get("passed") else ("✗" if r.get("ok") else "?")
        flag = "" if r.get("untouched") else " ⚠️ 靶子被改了！"
        out.append(f"[check] {mark} {c['id']}  {c.get('label', '')}{flag}")
    return out
