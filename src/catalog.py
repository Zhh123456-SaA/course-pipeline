# -*- coding: utf-8 -*-
"""学科 / 课程自动归类（只读派生，不写账本）。

判据：`.ai-memory/frontend-bookshelf-req.md` §3。书架要按「学科 → 课程 → 课件」
三层显示，但**不新增目录层级**：课程名在渲染时从账本字段派生。

优先级（从高到低，命中的那条会写进 `classify()["why"]`）：

1. `assign` —— 本机配置 `.catalog.json` 的 `assign[学科][stem]`，人工钉死；
2. `group`  —— 课程名/别名；物理只采纳已声明课程，其余教材名不另拆课；
3. `config` —— 本机配置 `subjects[学科].courses[].keywords` 命中 stem；
4. `default` —— 显式默认课程；物理含「实验」→ `普通物理实验`，其余默认
   `大学物理`，不再依赖主课关键词。旧名称「物理」统一为「大学物理」；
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
#: 内置规则：先看「实验」（普通物理实验），其余进入已确认的大学物理。
PHYSICS_LAB_MARK = "实验"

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
        aliases = item.get("aliases")
        out.append({"name": name, "keywords": keywords,
                    "aliases": [x for x in map(_text, aliases) if x]
                    if isinstance(aliases, list) else []})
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

def canonical_course(subject: str, name: str, config: dict | None = None) -> str:
    """只合并明确声明的同义名称，绝不靠相似度猜测。别名只在本学科生效。"""
    name = _text(name)
    for course in _courses(subject, config):
        if name == course["name"] or name in course["aliases"]:
            name = course["name"]
            break
    return PHYSICS_MAIN if subject == PHYSICS and name == PHYSICS else name


def default_course(subject: str, config: dict | None = None) -> str:
    """显式默认课程，避免未知课件又造出一个学科同名课程。"""
    name = _text(_subject_cfg(subject, config).get("default_course"))
    return canonical_course(subject, name, config) if name else (
        PHYSICS_MAIN if subject == PHYSICS else "")


def _known_names(subject: str, config: dict | None) -> set[str]:
    names = {canonical_course(subject, c["name"], config) for c in _courses(subject, config)}
    if subject == PHYSICS:
        names.update(PHYSICS_COURSES)
    names.add(default_course(subject, config))
    return names - {""}


def _builtin_course(subject: str, stem: str) -> str:
    """内置规则（只对物理）：命中返回课程名，否则空串。"""
    if subject != PHYSICS:
        return ""
    if PHYSICS_LAB_MARK in stem:
        return PHYSICS_LAB
    return PHYSICS_MAIN


def _classify(subject: str, stem: str, group, config: dict | None) -> tuple[str, str]:
    """返回 `(课程名, why)` —— 优先级见模块头，只有这一处实现。"""
    subj = _text(subject)
    stem = _text(stem)
    group = _text(group)

    pinned = _assign_map(subj, config).get(stem)
    if pinned:
        return canonical_course(subj, pinned, config), "assign"
    group = canonical_course(subj, group, config)
    default = default_course(subj, config)
    if group and (subj != PHYSICS or group in _known_names(subj, config)):
        return group, "group"
    folded = stem.casefold()
    for course in _courses(subj, config):       # 配置关键词（声明顺序即优先序）
        if any(kw.casefold() in folded for kw in course["keywords"]):
            return canonical_course(subj, course["name"], config), "config"
    builtin = _builtin_course(subj, stem)
    if builtin == PHYSICS_LAB:
        return builtin, "default"
    if default or builtin:
        return default or builtin, "default"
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
    declared = [canonical_course(subject, c["name"], config) for c in _courses(subject, config)]
    if name in declared:
        return (0, declared.index(name), "")
    builtin = PHYSICS_COURSES if subject == PHYSICS else ()
    if name in builtin:
        return (1, builtin.index(name), "")
    return (2, 0, name)


def _source_order(source: dict) -> tuple[str, str]:
    """同一课程内的课件顺序：按 stem 排（file 只在 stem 相同时当决胜键）。"""
    return (_stem_of(source), _text(source.get("file")))


def _materials(subject: str, config: dict | None) -> dict:
    raw = config.get("materials") if isinstance(config, dict) else None
    entry = raw.get(subject) if isinstance(raw, dict) else None
    return entry if isinstance(entry, dict) else {}


def hidden_source_stems(subject: str, config: dict | None = None) -> set[str]:
    """从课程目录中隐藏的旧资料，原账本及其阅读入口仍可用。"""
    raw = _materials(subject, config).get("hide")
    return {_text(stem) for stem in raw if _text(stem)} if isinstance(raw, list) else set()


def material_title(subject: str, stem: str, config: dict | None = None) -> str:
    """列表显示名可以缩短，详情和阅读地址仍使用原始课件标识。"""
    titles = _materials(subject, config).get("titles")
    return (_text(titles.get(stem)) if isinstance(titles, dict) else "") or stem


def material_sections(subject: str, rows: list[dict], config: dict | None = None) -> list[dict]:
    """指定的分节和课件顺序。未指定的课件有稳定的默认顺序。"""
    rules = _materials(subject, config).get("sections")
    if not isinstance(rules, list):
        return []
    remaining: dict[str, list[dict]] = {}
    for row in sorted(rows, key=_source_order):
        remaining.setdefault(_stem_of(row), []).append(row)
    sections = []
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        title = _text(rule.get("title"))
        stems = rule.get("stems")
        if not title or not isinstance(stems, list):
            continue
        selected = []
        for stem in map(_text, stems):
            if stem:
                selected.extend(remaining.pop(stem, []))
        if selected:
            sections.append({"title": title, "sources": selected,
                             "folded": rule.get("folded") is True})
    if sections and remaining:
        sections.append({"title": "其他课件", "folded": False,
                         "sources": [row for bucket in remaining.values() for row in bucket]})
    return sections


def group_sources(subject: str, sources: list[dict],
                  config: dict | None = None) -> list[dict]:
    """把一份 `source.json` 的课件按课程分桶，顺序稳定、可重复渲染。

    `sources` 每项至少 `{"stem", "file", "group"}`（就是账本的一行）。
    返回各课程的 sources，有配置时同时带上 material_sections。
    课程顺序：配置 courses 声明顺序 → 内置规则顺序 → 名称。
    **原 dict 原样带回**（页数等字段不动），非 dict 项跳过。
    """
    buckets: dict[str, list[dict]] = {}
    hidden = hidden_source_stems(subject, config)
    for source in sources or []:
        if not isinstance(source, dict) or _stem_of(source) in hidden:
            continue
        course = course_of(subject, _stem_of(source),
                            source.get("group", ""), config)
        buckets.setdefault(course, []).append(source)
    groups = []
    for name in sorted(buckets, key=lambda n: _course_order(_text(subject), n, config)):
        rows = sorted(buckets[name], key=_source_order)
        group = {"name": name, "sources": rows}
        sections = material_sections(subject, rows, config)
        if sections:
            group["material_sections"] = sections
            group["sources"] = [row for section in sections for row in section["sources"]]
        groups.append(group)
    return groups


def _library_courses(library_root: str, config: dict, *, strict: bool = False) -> dict[str, set[str]]:
    """只读来源清单和显式配置，供导入/生成复用课程身份，不读取学习内容。"""
    subjects = config.get("subjects")
    result = {s: _known_names(s, config) for s in subjects
              if isinstance(s, str)} if isinstance(subjects, dict) else {}
    result.setdefault(PHYSICS, set()).update(PHYSICS_COURSES)
    try:
        entries = sorted(os.listdir(library_root))
    except FileNotFoundError:
        return result
    for subject in entries:
        if subject.startswith((".", "_")):
            continue
        path = os.path.join(library_root, subject, ".ledger", "source.json")
        if not os.path.isfile(path):
            continue
        names = result.setdefault(subject, _known_names(subject, config))
        try:
            with open(path, encoding="utf-8-sig") as f:
                data = json.load(f)
        except (OSError, ValueError):
            if strict:  # 写入前硬读；诊断命令则仍需能处理损坏的清单。
                raise
            continue
        sources = data.get("sources") if isinstance(data, dict) else None
        if not isinstance(sources, dict):
            if strict:
                raise ValueError("课程来源清单格式错误：%s" % subject)
            continue
        for stem, rec in sources.items():
            if not isinstance(rec, dict):
                if strict:
                    raise ValueError("课程来源记录格式错误：%s" % subject)
                continue
            names.add(course_of(subject, stem, rec.get("group"), config))
    return result


def _selection(library_root: str, name: str, config: dict,
               courses: dict[str, set[str]]) -> tuple[str, str]:
    subject, selected = name, ""
    matches = [(s, canonical_course(s, name, config)) for s, names in courses.items()
               if canonical_course(s, name, config) in names]
    if name in courses and any(s != name for s, _ in matches):
        raise ValueError("课程名与已有学科目录冲突，请先核对目录归属：%s" % name)
    if name not in courses:
        if len(matches) > 1:
            raise ValueError("该课程名属于多个学科，请填写学科名称并选择课程")
        if matches:
            subject, selected = matches[0]
    aliases = set(courses.get(subject, set()))
    for c in _courses(subject, config):
        aliases.update(c['aliases'])
    if any(alias != subject and os.path.exists(os.path.join(library_root, alias))
           for alias in aliases):
        raise ValueError("课程别名目录已存在，请先核对目录归属：%s" % subject)
    return subject, selected


def storage_subject(library_root: str, name: str, *, strict: bool = False) -> str:
    """导入、生成、命令行共用的课程目录解析，不改目录或学习记录。"""
    config = load_config(library_root)
    return _selection(library_root, name, config,
                      _library_courses(library_root, config, strict=strict))[0]


def import_target(library_root: str, name: str, group: str = "", stem: str = "") -> tuple[str, str]:
    """解析为 (数据目录名, 课程名)；歧义/别名目录冲突时拒绝写入。

    不移动目录、不写配置/账本；路径安全仍由 selfstudy.component/contained 校验。
    """
    config = load_config(library_root)
    courses = _library_courses(library_root, config, strict=True)
    subject, selected = _selection(library_root, name, config, courses)
    if group:
        return subject, canonical_course(subject, group, config)
    if selected:
        return subject, selected
    inferred = course_of(subject, stem, config=config)
    if default_course(subject, config) or inferred != subject:
        return subject, inferred
    names = courses.get(subject, set())
    if len(names) == 1:
        return subject, next(iter(names))
    if len(names) > 1 and subject not in names:
        raise ValueError("该学科有多门课程，请选择已有课程或明确填写新课程名")
    return subject, ""
