# -*- coding: utf-8 -*-
"""学科 / 课程自动归类（只读派生，不写账本）。

判据：`.ai-memory/frontend-bookshelf-req.md` §3。书架要按「学科 → 课程 → 课件」
三层显示，但**不新增目录层级**：课程名在渲染时从账本字段派生。

优先级（从高到低，命中的那条会写进 `classify()["why"]`）：

1. `assign` —— 本机配置 `.catalog.json` 的 `assign[学科][stem]`，人工钉死；
2. `group`  —— 账本里的 `group`（教材名 = 课程名，如 `细胞生物学导论`）；
3. `config` —— 本机配置 `subjects[学科].courses[].keywords` 命中 stem；
4. `default` —— 内置规则（只对物理）：含「实验」→ `普通物理实验`，
   含「大学物理 / 动力学 / 流体力学 / 电磁 / 热学 / 光学 / 振动 / 波动 /
   相对论 / 量子 / 力学」→ `大学物理`；
5. `fallback` —— 课程名 = 学科名。

铁律：本模块**只读派生** —— 不写账本、不改 `source/`、不建目录、不移动文件；
同样的输入调两遍结果必须完全一致。配置是**本机文件** `<库>\\.catalog.json`
（跟 `.sources.json` / `.targets.json` 同一性质：不入库、不进 git）。文件不存在
时规则 4 也让当前库自动分出物理的两个课程。

配置长这样（`sample_config()` 返回的就是这一份）：

    {
      "version": 1,
      "subjects": {
        "物理": {"title": "物理", "order": 1, "courses": [
          {"name": "大学物理", "keywords": ["大学物理", "动力学", "流体力学"]},
          {"name": "普通物理实验", "keywords": ["实验"]}
        ]}
      },
      "assign": {"物理": {"05第五讲-动力学1_2026": "大学物理"}}
    }

`subjects[学科].title/order` 只管书架上的显示名与排序；`courses` 的**声明顺序**
就是课程的渲染顺序（配置顺序优先于内置顺序）。本模块的函数**不自带库根**：
先 `load_config(库根)`，再以 `config=cfg` 传进来；没有配置文件就传 `None` / `{}`。

坏配置一律当「没配」：读不出、不是对象、字段类型不对 —— 都不抛异常
（工作台不能因为一个手写的配置文件打不开整页）。
"""
from __future__ import annotations

import json
import os

#: 本机配置文件名（跟 `.sources.json` 并排放在库根）。
CONFIG_NAME = ".catalog.json"

PHYSICS = "物理"
PHYSICS_MAIN = "大学物理"
PHYSICS_LAB = "普通物理实验"
#: 内置物理课程顺序 = 当前库的默认渲染顺序（大学物理在前，普通物理实验在后）。
PHYSICS_COURSES = (PHYSICS_MAIN, PHYSICS_LAB)
#: 内置规则：先看「实验」（普通物理实验），再看下面这串关键词（大学物理）。
PHYSICS_LAB_MARK = "实验"
PHYSICS_MAIN_MARKS = ("大学物理", "动力学", "流体力学", "电磁", "热学", "光学",
                      "振动", "波动", "相对论", "量子", "力学")

#: 没配 `order` 的学科排在配过的后面。只是排序用的哨兵，不是业务数字。
DEFAULT_SUBJECT_ORDER = 10 ** 6


# ---------------------------------------------------------------- 配置（只读）

def config_path(library_root: str) -> str:
    """本机配置在哪儿：`<库>\\.catalog.json`。"""
    return os.path.join(library_root, CONFIG_NAME)


def load_config(library_root: str) -> dict:
    """软读配置：**没文件 / 坏 JSON / 不是对象一律返回 {}**，绝不抛。

    用 `utf-8-sig` 读是为了吃下记事本写出来的 BOM —— 配置是人手写的，
    BOM 不该让整页退回「没配」。
    """
    if not library_root:
        return {}
    try:
        with open(config_path(library_root), encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def sample_config() -> dict:
    """可以原样写进 `<库>\\.catalog.json` 的示例（每次返回独立的新对象）。

    只演示格式，不会被本模块自动写盘或自动套用。
    """
    return {
        "version": 1,
        "subjects": {
            PHYSICS: {
                "title": PHYSICS,
                "order": 1,
                "courses": [
                    {"name": PHYSICS_MAIN,
                     "keywords": ["大学物理", "动力学", "流体力学"]},
                    {"name": PHYSICS_LAB, "keywords": ["实验"]},
                ],
            },
            "生物": {
                "title": "生物",
                "order": 2,
                "courses": [
                    {"name": "细胞生物学导论",
                     "keywords": ["细胞", "内膜", "核糖体"]},
                ],
            },
        },
        "assign": {
            PHYSICS: {
                "05第五讲-动力学1_2026": PHYSICS_MAIN,
                "基础物理实验数据课2026秋季(1)": PHYSICS_LAB,
            },
        },
    }


def _text(value) -> str:
    """人手写的字段：不是字符串就当没有（顺手去掉首尾空白）。"""
    return value.strip() if isinstance(value, str) else ""


def _subject_cfg(subject: str, config: dict | None) -> dict:
    """`config["subjects"][学科]`；类型不对就当没有。"""
    subjects = config.get("subjects") if isinstance(config, dict) else None
    entry = subjects.get(subject) if isinstance(subjects, dict) else None
    return entry if isinstance(entry, dict) else {}


def _courses(subject: str, config: dict | None) -> list[dict]:
    """配置里声明的课程，**保持声明顺序**（＝渲染顺序）；坏项跳过。"""
    raw = _subject_cfg(subject, config).get("courses")
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("name"))
        if not name:
            continue
        raw_kw = item.get("keywords")
        keywords = ([k for k in (_text(x) for x in raw_kw) if k]
                    if isinstance(raw_kw, list) else [])
        out.append({"name": name, "keywords": keywords})
    return out


def _assign_map(subject: str, config: dict | None) -> dict:
    """`config["assign"][学科]` 里「stem → 课程名」的钉子；空值当没钉。"""
    assign = config.get("assign") if isinstance(config, dict) else None
    per = assign.get(subject) if isinstance(assign, dict) else None
    if not isinstance(per, dict):
        return {}
    return {stem: course for stem, course
            in ((k, _text(v)) for k, v in per.items()) if course}


def _stem_of(source: dict) -> str:
    """一条 source 的键：优先 `stem`，没有就退回 `file`（都只用来分类/排序）。"""
    return _text(source.get("stem")) or _text(source.get("file"))


# ---------------------------------------------------------------- 学科

def subject_title(subject: str, config: dict | None = None) -> str:
    """书架上的学科显示名：配置 `title` 优先，否则就是学科名。"""
    return _text(_subject_cfg(subject, config).get("title")) or _text(subject)


def subject_order(subject: str, config: dict | None = None) -> tuple[int, str]:
    """给学科排序的键：`(配置 order, 学科名)`；没配 order 的排在后面。"""
    order = _subject_cfg(subject, config).get("order")
    rank = order if isinstance(order, int) and not isinstance(order, bool) \
        else DEFAULT_SUBJECT_ORDER
    return (rank, _text(subject))


# ---------------------------------------------------------------- 课程

def _builtin_course(subject: str, stem: str) -> str:
    """内置规则（只对物理）：命中返回课程名，否则空串。"""
    if subject != PHYSICS:
        return ""
    if PHYSICS_LAB_MARK in stem:
        return PHYSICS_LAB
    if any(mark in stem for mark in PHYSICS_MAIN_MARKS):
        return PHYSICS_MAIN
    return ""


def _classify(subject: str, stem: str, group, config: dict | None) -> tuple[str, str]:
    """返回 `(课程名, why)` —— 优先级见模块头，只有这一处实现。"""
    subj = _text(subject)
    stem = _text(stem)
    group = _text(group)

    pinned = _assign_map(subj, config).get(stem)
    if pinned:
        return pinned, "assign"
    if group:                                   # 账本 group = 教材名 = 课程名
        return group, "group"
    folded = stem.casefold()
    for course in _courses(subj, config):       # 配置关键词（声明顺序即优先序）
        if any(kw.casefold() in folded for kw in course["keywords"]):
            return course["name"], "config"
    builtin = _builtin_course(subj, stem)
    if builtin:
        return builtin, "default"
    return subj, "fallback"                     # 兜底：课程名 = 学科名


def course_of(subject: str, stem: str, group="", config: dict | None = None) -> str:
    """这份课件属于哪个课程。空 group / 未知学科 / 坏 config 都有兜底。"""
    return _classify(subject, stem, group, config)[0]


def classify(subject: str, stem: str, group="",
             config: dict | None = None) -> dict:
    """分类结果 + 命中缘由：`{"subject", "course", "why"}`。

    `why` 只会是 assign / group / config / default / fallback 之一。
    """
    course, why = _classify(subject, stem, group, config)
    return {"subject": _text(subject), "course": course, "why": why}


def _course_order(subject: str, name: str, config: dict | None) -> tuple:
    """课程排序键：配置声明顺序 → 内置规则顺序 → 名称。"""
    declared = [c["name"] for c in _courses(subject, config)]
    if name in declared:
        return (0, declared.index(name), "")
    builtin = PHYSICS_COURSES if subject == PHYSICS else ()
    if name in builtin:
        return (1, builtin.index(name), "")
    return (2, 0, name)


def _source_order(source: dict) -> tuple[str, str]:
    """同一课程内的课件顺序：按 stem 排（file 只在 stem 相同时当决胜键）。"""
    return (_stem_of(source), _text(source.get("file")))


def group_sources(subject: str, sources: list[dict],
                  config: dict | None = None) -> list[dict]:
    """把一份 `source.json` 的课件按课程分桶，顺序稳定、可重复渲染。

    `sources` 每项至少 `{"stem", "file", "group"}`（就是账本的一行）。
    返回 `[{"name": 课程名, "sources": [原 dict, 按 stem 排序]}]`；
    课程顺序：配置 courses 声明顺序 → 内置规则顺序 → 名称。
    **原 dict 原样带回**（页数等字段不动），非 dict 项跳过。
    """
    buckets: dict[str, list[dict]] = {}
    for source in sources or []:
        if not isinstance(source, dict):
            continue
        course = course_of(subject, _stem_of(source),
                            source.get("group", ""), config)
        buckets.setdefault(course, []).append(source)
    return [
        {"name": name,
         "sources": sorted(buckets[name], key=_source_order)}
        for name in sorted(buckets,
                           key=lambda n: _course_order(_text(subject), n, config))
    ]
