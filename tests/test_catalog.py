# -*- coding: utf-8 -*-
"""学科 / 课程自动归类的测试（纯函数，离线跑）。

判据：`.ai-memory/frontend-bookshelf-req.md` §3 —— 书架要自动分出
「物理 → 大学物理 / 普通物理实验」这种两层结构，但**不新增目录层级**。
这里盯三件事：分类优先级对不对、坏配置炸不炸、只读派生是否幂等。

不读真实 `D:\\学习库`：物理三份课件名是照账本抄的常量，配置测试全在临时目录。

跑法：python tests/test_catalog.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "src"))
import catalog as C  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


ROOT = os.path.join(tempfile.gettempdir(), "catalog-test", str(os.getpid()))
shutil.rmtree(ROOT, ignore_errors=True)
os.makedirs(ROOT, exist_ok=True)


def _w(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _wj(path: str, obj) -> None:
    _w(path, json.dumps(obj, ensure_ascii=False))


def _wj_bom(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(json.dumps(obj, ensure_ascii=False))


# 当前库 `物理/.ledger/source.json` 的三份课件（常量照抄，测试不读真实账本）。
PHYS_MAIN_1 = "05第五讲-动力学1_2026"
PHYS_MAIN_2 = "10第十讲 流体力学1 2026"
PHYS_LAB_1 = "基础物理实验数据课2026秋季(1)"
PHYS_STEMS = [PHYS_MAIN_1, PHYS_MAIN_2, PHYS_LAB_1]
BIO_GROUP = "细胞生物学导论"
BIO_STEMS = ["第3章-细胞膜与表面（2026药学）-V3", "第4章_内膜系统（2026药学）-V3",
             "第5章-核糖体和非编码RNA（2026药学）-V2", "第三章细胞膜习题合集-药学院 (1)"]


def _sources(stems: list[str], group: str = "") -> list[dict]:
    """账本一行 → `{"stem","file","group"}`（`group_sources` 的输入形状）。"""
    return [{"stem": s, "file": s + ".pdf", "group": group} for s in stems]


def _names(groups: list[dict]) -> list[str]:
    return [g["name"] for g in groups]


# ------------------------------------------------- 1 当前库真实课件：默认无配置

check("★ 物理·动力学 → 大学物理",
      C.course_of("物理", PHYS_MAIN_1) == "大学物理")
check("★ 物理·流体力学 → 大学物理",
      C.course_of("物理", PHYS_MAIN_2) == "大学物理")
check("★ 物理·实验数据课 → 普通物理实验",
      C.course_of("物理", PHYS_LAB_1) == "普通物理实验")
_cls = C.classify("物理", PHYS_MAIN_1)
check("★ classify 写明命中缘由（内置规则 = default）",
      _cls == {"subject": "物理", "course": "大学物理", "why": "default"},
      json.dumps(_cls, ensure_ascii=False))
check("  course_of 与 classify 同一口径",
      all(C.course_of("物理", s) == C.classify("物理", s)["course"]
          for s in PHYS_STEMS))

check("★ 账本 group = 教材名 = 课程名（生物 → 细胞生物学导论）",
      C.classify("生物", BIO_STEMS[0], BIO_GROUP)
      == {"subject": "生物", "course": BIO_GROUP, "why": "group"},
      json.dumps(C.classify("生物", BIO_STEMS[0], BIO_GROUP), ensure_ascii=False))
check("  线性代数没有 group/关键词/内置规则 → 兜底课程名 = 学科名",
      C.classify("线性代数", "lecture03 初等变换与矩阵的LU分解")
      == {"subject": "线性代数", "course": "线性代数", "why": "fallback"})
check("  物理未知标题沿用已确认的默认课程，不再拆出学科同名课程",
      C.classify("物理", "期末复习安排")["course"] == "大学物理"
      and C.classify("物理", "期末复习安排")["why"] == "default")

# ------------------------------------------------- 2 优先级：assign → group → config → 内置 → 兜底

check("★ group 优先于内置物理规则",
      C.course_of("物理", PHYS_MAIN_1, "普通物理实验") == "普通物理实验")
check("  ……缘由写 group",
      C.classify("物理", PHYS_MAIN_1, "普通物理实验")["why"] == "group")
check("  group 为空串/空白/None 都退回内置规则",
      C.course_of("物理", PHYS_MAIN_1, "") == "大学物理"
      and C.course_of("物理", PHYS_MAIN_1, "   ") == "大学物理"
      and C.course_of("物理", PHYS_MAIN_1, None) == "大学物理")

CFG_KW = {"subjects": {"物理": {"courses": [
    {"name": "物理提高班", "keywords": ["动力学"]}]}}}
check("★ 配置关键词优先于内置规则",
      C.classify("物理", PHYS_MAIN_1, "", CFG_KW)["course"] == "物理提高班"
      and C.classify("物理", PHYS_MAIN_1, "", CFG_KW)["why"] == "config")
check("★ group 优先于配置关键词",
      C.course_of("物理", PHYS_MAIN_1, "普通物理实验", CFG_KW) == "普通物理实验")
CFG_KW2 = {"subjects": {"物理": {"courses": [
    {"name": "甲", "keywords": ["力学"]},
    {"name": "乙", "keywords": ["动力学"]}]}}}
check("  配置关键词按声明顺序取第一个命中",
      C.course_of("物理", PHYS_MAIN_1, "", CFG_KW2) == "甲")

CFG_ASSIGN = {"assign": {"物理": {PHYS_MAIN_1: "大学物理"}}}
check("★ assign 优先于 group（人工钉死最大）",
      C.classify("物理", PHYS_MAIN_1, "普通物理实验", CFG_ASSIGN)
      == {"subject": "物理", "course": "大学物理", "why": "assign"})
CFG_BOTH = {"assign": {"物理": {PHYS_MAIN_1: "大学物理"}},
            "subjects": {"物理": {"courses": [
                {"name": "物理提高班", "keywords": ["动力学"]}]}}}
check("★ assign 优先于配置关键词",
      C.classify("物理", PHYS_MAIN_1, "", CFG_BOTH)["course"] == "大学物理"
      and C.classify("物理", PHYS_MAIN_1, "", CFG_BOTH)["why"] == "assign")
check("  assign 只钉它写的那条 stem，其他课件照常",
      C.course_of("物理", PHYS_MAIN_2, "", CFG_ASSIGN) == "大学物理")
check("  assign 不跨学科（生物同名 stem 不受物理的钉子影响）",
      C.course_of("生物", PHYS_MAIN_1, "", CFG_ASSIGN) == "生物")

# ------------------------------------------------- 3 学科：显示名与排序

CFG_SUB = {"subjects": {
    "物理": {"title": "物理学（书架）", "order": 1},
    "生物": {"title": "生物"}}}
check("★ 学科显示名吃配置，没配就用学科名",
      C.subject_title("物理", CFG_SUB) == "物理学（书架）"
      and C.subject_title("生物", CFG_SUB) == "生物"
      and C.subject_title("化学") == "化学")
check("★ 学科排序键 = (配置 order, 学科名)；没配 order 的排后面",
      C.subject_order("物理", CFG_SUB) == (1, "物理")
      and C.subject_order("生物", CFG_SUB)[0] > 1
      and C.subject_order("生物", CFG_SUB)[1] == "生物",
      f"{C.subject_order('物理', CFG_SUB)} / {C.subject_order('生物', CFG_SUB)}")
check("  按 subject_order 排序就是书架顺序",
      sorted(["生物", "物理"], key=lambda s: C.subject_order(s, CFG_SUB))
      == ["物理", "生物"])
check("  坏 order（字符串 / 布尔）退回默认值，不炸",
      C.subject_order("物理", {"subjects": {"物理": {"order": "一"}}})[0]
      == C.DEFAULT_SUBJECT_ORDER
      and C.subject_order("物理", {"subjects": {"物理": {"order": True}}})[0]
      == C.DEFAULT_SUBJECT_ORDER)

# ------------------------------------------------- 4 group_sources：分桶、排序、空输入

_gs = C.group_sources("物理", _sources(PHYS_STEMS))
check("★ 物理默认课程顺序：大学物理 在前、普通物理实验 在后",
      _names(_gs) == ["大学物理", "普通物理实验"], str(_names(_gs)))
check("  课件分对了：动力学/流体力学 → 大学物理，实验课 → 普通物理实验",
      [s["stem"] for s in _gs[0]["sources"]] == [PHYS_MAIN_1, PHYS_MAIN_2]
      and [s["stem"] for s in _gs[1]["sources"]] == [PHYS_LAB_1])
check("★ 同一课程内按 stem 排序（输入乱序结果一样）",
      _names(_gs) == _names(C.group_sources("物理", list(reversed(_sources(PHYS_STEMS)))))
      and [[s["stem"] for s in g["sources"]] for g in _gs]
      == [[s["stem"] for s in g["sources"]]
          for g in C.group_sources("物理", list(reversed(_sources(PHYS_STEMS))))])
_rich = _sources(PHYS_STEMS)
_rich[0]["page_count"] = 54
check("  原 dict 原样带回（页数等账本字段不丢）",
      C.group_sources("物理", _rich)[0]["sources"][0]["page_count"] == 54)
check("★ 空输入 → []（不硬造课程）",
      C.group_sources("物理", []) == [] and C.group_sources("物理", None) == [])
_unknown = C.group_sources("数学", _sources(["a", "b"]))
check("★ 未知学科兜底成一门课（课程名 = 学科名）",
      _names(_unknown) == ["数学"] and len(_unknown[0]["sources"]) == 2)
check("  没有 group 的生物课件不硬猜课程（退回学科名）",
      _names(C.group_sources("生物", _sources(BIO_STEMS))) == ["生物"])
_bio = C.group_sources("生物", _sources(BIO_STEMS, BIO_GROUP))
check("★ 生物四份带 group 的课件合成一本书，课件按 stem 排序",
      _names(_bio) == [BIO_GROUP]
      and [s["stem"] for s in _bio[0]["sources"]] == sorted(BIO_STEMS),
      str([s["stem"] for s in _bio[0]["sources"]]))

CFG_REV = {"subjects": {"物理": {"courses": [
    {"name": "普通物理实验"}, {"name": "大学物理"}]}}}
check("★ 课程顺序按配置声明顺序（配置可覆盖内置顺序）",
      _names(C.group_sources("物理", _sources(PHYS_STEMS), CFG_REV))
      == ["普通物理实验", "大学物理"])
CFG_TIERS = {"subjects": {"物理": {"courses": [
    {"name": "物理提高班", "keywords": ["动力学"]},
    {"name": "普通物理实验"}]}}}
check("  课程顺序：配置声明 → 内置规则（未声明的大学物理排最后）",
      _names(C.group_sources("物理", _sources(PHYS_STEMS), CFG_TIERS))
      == ["物理提高班", "普通物理实验", "大学物理"],
      str(_names(C.group_sources("物理", _sources(PHYS_STEMS), CFG_TIERS))))

# ------------------------------------------------- 5 幂等 + 只读派生（还没往临时库写过东西）

_src = _sources(PHYS_STEMS)
_before = json.dumps(_src, ensure_ascii=False, sort_keys=True)
_run1 = json.dumps([C.classify("物理", PHYS_MAIN_1, BIO_GROUP),
                    C.group_sources("物理", _src),
                    C.subject_order("物理", CFG_TIERS)],
                   ensure_ascii=False, sort_keys=True)
_run2 = json.dumps([C.classify("物理", PHYS_MAIN_1, BIO_GROUP),
                    C.group_sources("物理", _src),
                    C.subject_order("物理", CFG_TIERS)],
                   ensure_ascii=False, sort_keys=True)
check("★ 同输入跑两遍结果完全一致（幂等）", _run1 == _run2)
check("  分类不写盘、不改输入",
      _before == json.dumps(_src, ensure_ascii=False, sort_keys=True)
      and os.listdir(ROOT) == [],
      str(os.listdir(ROOT)))

# ------------------------------------------------- 6 配置文件：路径与软读

check("★ 配置在库根：`<库>\\.catalog.json`",
      C.CONFIG_NAME == ".catalog.json"
      and C.config_path(ROOT) == os.path.join(ROOT, ".catalog.json"))
check("  没有配置文件的库 → {}（不抛）", C.load_config(ROOT) == {})
check("  库根不存在 / 传空 → {}（不抛）",
      C.load_config(os.path.join(ROOT, "不存在的库")) == {}
      and C.load_config("") == {} and C.load_config(None) == {})

_w(C.config_path(ROOT), "{ 这不是 json")
check("★ 坏 JSON → {}（一个手写配置不能打不开整页）", C.load_config(ROOT) == {})
_wj(C.config_path(ROOT), ["合法 JSON 但不是对象"])
check("  合法 JSON 但不是对象 → {}", C.load_config(ROOT) == {})
_wj(C.config_path(ROOT), {"version": 1,
                          "subjects": {"物理": {"title": "物理"}}})
check("  正常配置读得出来",
      C.load_config(ROOT)["subjects"]["物理"]["title"] == "物理")
_wj_bom(C.config_path(ROOT), {"version": 1,
                              "subjects": {"物理": {"title": "带 BOM 的物理"}}})
check("  记事本写的 BOM 配置也读得出来",
      C.load_config(ROOT)["subjects"]["物理"]["title"] == "带 BOM 的物理")
os.remove(C.config_path(ROOT))

# ------------------------------------------------- 7 sample_config：示例自洽

_sample = C.sample_config()
_sample2 = C.sample_config()
check("★ sample_config 是可直接写盘的完整示例（subjects/assign/order/keywords 都有）",
      isinstance(_sample, dict) and _sample["assign"]
      and _sample["subjects"]["物理"]["order"]
      and _sample["subjects"]["物理"]["courses"][0]["keywords"]
      and json.dumps(_sample, ensure_ascii=False))
check("  sample_config 每次是独立副本（改一份不污染下一次）",
      (_sample["subjects"].clear() or True) and bool(_sample2["subjects"]))
_wj(C.config_path(ROOT), _sample2)
check("★ 示例原样写进库根后读得回来（格式自洽）",
      C.load_config(ROOT) == _sample2)
_loaded = C.load_config(ROOT)
check("  示例里的 assign 真的把人钉住了（why=assign）",
      C.classify("物理", PHYS_MAIN_1, "", _loaded)["why"] == "assign")
check("★ 示例配置下物理三份课件仍是 大学物理 → 普通物理实验",
      _names(C.group_sources("物理", _sources(PHYS_STEMS), _loaded))
      == ["大学物理", "普通物理实验"])
check("  示例配置下生物 group 照旧是课程名",
      C.course_of("生物", BIO_STEMS[0], BIO_GROUP, _loaded) == BIO_GROUP)

# ------------------------------------------------- 8 坏配置不炸

BAD_CONFIGS = [
    {},
    None,
    ["不是对象"],
    {"subjects": []},
    {"subjects": {"物理": []}},
    {"subjects": {"物理": {"title": 123, "order": "第一", "courses": "不是列表"}}},
    {"subjects": {"物理": {"courses": [
        {"name": "", "keywords": None}, {"name": "普通物理实验", "keywords": "实验"}, 3]}}},
    {"assign": []},
    {"assign": {"物理": "不是对象"}},
    {"assign": {"物理": {PHYS_MAIN_1: 5, PHYS_MAIN_2: ""}}},
    {"subjects": {"物理": {"order": True, "courses": [None, []]}},
     "assign": {"物理": []}},
]
_bad_ok = True
_bad_detail = ""
for _bad in BAD_CONFIGS:
    try:
        _r = C.classify("物理", PHYS_MAIN_1, "", _bad)
        _t = C.subject_title("物理", _bad)
        _o = C.subject_order("物理", _bad)
        _g = C.group_sources("物理", _sources(PHYS_STEMS), _bad)
        _ok = (isinstance(_r.get("course"), str) and bool(_r["course"])
               and isinstance(_t, str) and isinstance(_o, tuple) and len(_o) == 2
               and isinstance(_o[0], int) and isinstance(_g, list))
    except Exception as e:      # noqa: BLE001 — 这里就是要证明「什么都接得住」
        _bad_ok, _ok = False, False
        _bad_detail = f"{_bad!r} -> {type(e).__name__}: {e}"
    if not _ok:
        _bad_ok = False
        _bad_detail = _bad_detail or repr(_bad)
        break
check("★ 坏配置一律当「没配」，绝不抛（手写配置不能打不开整页）",
      _bad_ok, _bad_detail)
MIXED = {"subjects": {"物理": {"courses": [
    3, {"name": "", "keywords": ["实验"]},
    {"name": "大学物理", "keywords": ["动力学"]}]}}}
check("  配置数组里的坏项跳过、好项照用",
      C.course_of("物理", PHYS_MAIN_1, "", MIXED) == "大学物理"
      and C.course_of("物理", PHYS_LAB_1, "", MIXED) == "普通物理实验")
check("  坏配置 + 空 sources 不炸", C.group_sources("物理", [], BAD_CONFIGS[5]) == [])

shutil.rmtree(ROOT, ignore_errors=True)

# ------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
