# -*- coding: utf-8 -*-
"""外部素材文件夹：课件**不复制进库**，程序直接读你自己那份文件夹。

用户原话（2026-10-12）：

> 我希望在学习库里打开比如生物课程，那我就能打开「细胞生物学导论」文件夹里的所有课程

判据 `../../.ai-memory/external-sources-req.md`。它立了三条硬约束，本模块全照办：

1. **那个文件夹只读** —— 这里的每个函数都只读：不建目录、不写文件、不留临时文件。
   原件住在 `D:\\绩点大战\\细胞生物学导论` 那种地方，不是我们的地盘
   （和精读器同一条规矩：提取/渲染中途对源目录只读）。
2. 位置是**本机配置** `<库>\\.sources.json` —— 跟 `.targets.json` / `library.path`
   同一性质：位置是用户的决定，不入库、不进 git。
3. 账本里只记**教材名**，不记绝对路径 —— 页面渲染只读账本，
   文件夹拔了盘也照样显示四层结构（铁律 1）。

配置长这样（`name` 不写就取文件夹名 —— 用户说的本来就是"那个文件夹"）：

    {
      "version": 1,
      "groups": {
        "生物": [
          {"dir": "D:\\\\绩点大战\\\\细胞生物学导论", "exclude": ["*第5版*.pdf"]}
        ]
      }
    }

`exclude` 是通配符列表，命中的**文件**不收（默认空 = 全收）。
那本 105 MB 的《细胞生物学》教材 PDF 就是靠它挡在外面的：
自动全收会把两千多页渲染成页图（几百 MB、十几分钟），而它不是"课件"。
"""
from __future__ import annotations

import fnmatch
import json
import os

#: 本机配置文件名（跟 `.targets.json` 并排放在库根）。
CONFIG_NAME = ".sources.json"


def _supported(path: str) -> bool:
    """这个文件能不能当课件读（.pdf/.pptx/.ppt/.docx/.doc）。

    ★ **故意在这里延迟导入** `source_ingest`：它会连带拉起 `pdf_source` →
    `pypdfium2`（vendor 里的大件）。而渲染层（`workbench`）也要 import 本模块，
    页面不该因为缺一个渲染库就打不开 —— 实测踩到过：workbench 一 import 本模块，
    6 个不装 vendor 的测试在**导入阶段**就 ModuleNotFoundError 集体崩。
    口径仍然只有 `source_ingest` 一处，没有另写一份后缀表。
    """
    import source_ingest  # noqa: PLC0415
    return source_ingest.supported(path)


def config_path(library_root: str) -> str:
    """本机配置在哪儿。跟 `targets.config_path` 同一个位置、同一个性质。"""
    return os.path.join(library_root, CONFIG_NAME)


def load_config(library_root: str) -> dict:
    """读配置。**坏 JSON / 没文件 / 不是对象一律当"没配"** —— 不让一门课的配置打不开整页。"""
    try:
        with open(config_path(library_root), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def folders(library_root: str, course: str) -> list[dict]:
    """这门课配了哪些外部素材文件夹。

    目录**不在也照样返回**（带 `exists=False`）—— 页面和体检要能说清
    「配了，但那个文件夹现在不在了」，而不是装作没配过。
    """
    raw = (load_config(library_root).get("groups") or {}).get(course) or []
    if isinstance(raw, dict):        # 容错：只配一个时写成 {"dir": …} 也认
        raw = [raw]
    out: list[dict] = []
    for one in (raw if isinstance(raw, list) else []):
        if isinstance(one, str):     # 容错：直接写一个路径字符串也认
            one = {"dir": one}
        if not isinstance(one, dict):
            continue
        d = str(one.get("dir") or "").strip()
        if not d:
            continue
        d = os.path.abspath(os.path.expandvars(os.path.expanduser(d)))
        ex = one.get("exclude") or []
        out.append({
            "dir": d,
            # 教材名默认取文件夹名：用户口中就是「细胞生物学导论那个文件夹」
            "name": str(one.get("name") or "").strip() or os.path.basename(d.rstrip("\\/")),
            "exclude": [str(x) for x in (ex if isinstance(ex, list) else [ex])],
            "include": one.get("include"),
            "exists": os.path.isdir(d),
        })
    return out


def files_in(folder: dict) -> list[dict]:
    """文件夹里**能当课件读**的文件（只扫一层，跟 `source\\` 一个规矩）。

    设置 `include` 时只摄取列出的确切文件名，再应用 `exclude`。
    Office 锁文件及不支持的类型始终跳过。**只读**：不建目录、不写文件。
    """
    d = folder.get("dir") or ""
    if not d or not os.path.isdir(d):
        return []
    pats = folder.get("exclude") or []
    include = folder.get("include")
    allowed = ({item.casefold() for item in include if isinstance(item, str)}
               if isinstance(include, list) else None)
    out: list[dict] = []
    try:
        names = sorted(os.listdir(d))
    except OSError:                  # 盘拔了 / 没权限 —— 当作空，不炸
        return []
    for name in names:
        if name.startswith("~$"):    # Office 打开时的锁文件，不是课件
            continue
        if allowed is not None and name.casefold() not in allowed:
            continue
        p = os.path.join(d, name)
        if not os.path.isfile(p) or not _supported(p):
            continue
        if any(fnmatch.fnmatch(name, pat) for pat in pats):
            continue
        out.append({"path": p, "name": name,
                    "stem": os.path.splitext(name)[0]})
    return out


def scan(library_root: str, course: str) -> tuple[list[dict], list[str]]:
    """这门课所有**外部**课件：`[{path, stem, group}]` + 给人看的提醒。

    同名不在这里去重 —— 那是摄取那一步的活（`source\\` 优先，见 `run.cmd_ingest`）。
    """
    items: list[dict] = []
    warns: list[str] = []
    for f in folders(library_root, course):
        if not f["exists"]:
            warns.append(f"[warn] 外部素材文件夹不在：{f['dir']}"
                         f"（配置写在 <库>\\{CONFIG_NAME}；文件夹改名或挪位置后要跟着改）")
            continue
        got = files_in(f)
        if not got:
            warns.append(f"[warn] 外部素材文件夹里没有可摄取的课件：{f['dir']}")
        for one in got:
            items.append({"path": one["path"], "group": f["name"], "stem": one["stem"]})
    items.sort(key=lambda x: (x["group"], x["stem"]))
    return items, warns


def status(library_root: str, course: str) -> list[dict]:
    """给页面与体检用：每个外部文件夹在不在、有几份课件（**不泄露别的信息**）。"""
    out: list[dict] = []
    for f in folders(library_root, course):
        out.append({"name": f["name"], "dir": f["dir"], "exists": f["exists"],
                    "n_files": len(files_in(f)) if f["exists"] else 0})
    return out
