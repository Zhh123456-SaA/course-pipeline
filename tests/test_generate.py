# -*- coding: utf-8 -*-
"""AI 生成新课程的测试（**全离线**：注入假 chat，绝不联网、不碰真实库）。

判据：`../../.ai-memory/frontend-bookshelf-req.md` §5。
这里盯四件事：

  ① **配置/状态**：没配置时页面能说清缺什么（配置档路径 + 示例），且不联网；
  ② **输入校验**：课程名按 Windows 目录名规则、单元数 3~12、同名课程拒绝覆盖；
  ③ **解析/规范化**：模型的围栏/废话/缺字段输出能变成 `topic.py` 读得懂的 chapters；
  ④ **落账本**：生成的 `kcs.json` 能被工作台认成「专题」，且同样输入两遍字节一致。

跑法：python tests/test_generate.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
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
import generate as G  # noqa: E402
import kcs  # noqa: E402
import topic  # noqa: E402
import workbench as W  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


def _err(fn, needle: str = "") -> tuple[bool, str]:
    """跑一次，期望 `ValueError` 且信息里含 needle。返回 (是否命中, 实际信息)。"""
    try:
        fn()
    except ValueError as e:
        return needle in str(e), str(e)
    except Exception as e:  # noqa: BLE001 - 别的异常直接算失败，并把类型带出来
        return False, f"{type(e).__name__}: {e}"
    return False, "（没有报错）"


def _w(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _wj(path: str, obj) -> None:
    _w(path, json.dumps(obj, ensure_ascii=False))


# ---------------------------------------------------------------- 环境与沙箱

TMP = os.path.join(tempfile.gettempdir(), "gen-test", str(os.getpid()))
shutil.rmtree(TMP, ignore_errors=True)

LIB = os.path.join(TMP, "lib")                    # 有配置档的库
LIB_EMPTY = os.path.join(TMP, "empty")            # 没配置档的库
LIB_BAD = os.path.join(TMP, "bad")                # 配置档坏掉的库
LIB_DIRS = os.path.join(TMP, "dirs")              # 只用来测「同名目录已存在」
for _d in (LIB, LIB_EMPTY, LIB_BAD, LIB_DIRS):
    os.makedirs(_d, exist_ok=True)

KEY_ENV = "CP_TEST_GENERATOR_KEY"
ENV_NAMES = (KEY_ENV, "COURSE_GENERATOR_API_KEY", "COURSE_GENERATOR_MODEL",
             "COURSE_GENERATOR_BASE_URL")
SAVED_ENV = {k: os.environ.get(k) for k in ENV_NAMES}


def _set_env(name: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


for _k in ENV_NAMES:                              # 从干净环境开始（不受本机影响）
    _set_env(_k, None)

# 网络闸门：任何真实 urlopen 都会炸成 RuntimeError（生成走假 chat / 假 urlopen）。
_REAL_URLOPEN = urllib.request.urlopen


def _no_network(*args, **kwargs):
    raise RuntimeError("NETWORK_ATTEMPTED：测试不允许联网")


urllib.request.urlopen = _no_network


# ---------------------------------------------------------------- 假模型输出

OUTLINE = {
    "title": "测试驱动的生成课",
    "summary": "用假模型验证「生成 → 账本 → 专题页」这条链。",
    "units": [
        {
            "label": "单元一：为什么先写测试",
            "goal": "能说出一个先写测试的具体收益",
            "read": ["假讲义 第 1 章"],
            "points": [
                {"t": "先写测试会逼你先想清接口", "src": "假书 第 1 章",
                 "alt": "一次性脚本里先写测试是纯开销",
                 "eg": "把函数签名先写出来再实现"},
                {"t": "坏测试比没测试更糟", "src": "AI 判断",
                 "alt": "当断言永远不会失败时，保留它只是安慰",
                 "eg": "把断言改坏，测试必须变红"},
            ],
            "task": {"title": "写一个会红的测试", "brief": "先让它红，再实现",
                     "deliver": ["一条失败输出"]},
            "review": ["你的测试真的会红吗？", "哪条断言最可能永远不失败？"],
            "adr": "ADR-01 先写测试还是先实现",
        },
        {
            "label": "单元二：账本与幂等",
            "goal": "能解释账本为什么是唯一真相源",
            "read": ["假讲义 第 2 章"],
            "points": [
                {"t": "账本是唯一真相源", "src": "假书 第 2 章",
                 "alt": "当产物完全能从输入重建时，账本可以省掉",
                 "eg": "删掉产物重跑，字节一致"},
                # 故意只给 t/src —— 规范化必须把 alt/eg 补成空串
                {"t": "缺字段的要点也要保留", "src": "AI 判断"},
            ],
            "task": {"title": "给产物做一次幂等校验", "brief": "跑两遍比字节",
                     "deliver": ["两遍输出对比"]},
            "review": ["你凭什么说这两遍一样？", "时间戳藏在哪里？"],
            "adr": "ADR-02 幂等的判据",
        },
        {
            "label": "单元三：可验证的目标",
            "goal": "能把一个模糊目标改写成一个检查",
            "read": ["假讲义 第 3 章"],
            "points": [
                {"t": "目标必须能落到一条检查上", "src": "假书 第 3 章",
                 "alt": "探索性任务里先定死检查会限制发现",
                 "eg": "把「学懂」改写成「能跑通一条命令」"},
                {"t": "不可验收的词要删掉", "src": "AI 判断",
                 "alt": "教学场景里「理解」也可以作为过程性目标",
                 "eg": "「熟悉 Kafka」改成「能说清三种投递语义」"},
            ],
            "task": {"title": "改一条目标", "brief": "把模糊词换成可检查的动作",
                     "deliver": ["改写后的目标"]},
            "review": ["你改的目标，别人能判分吗？"],
            "adr": "ADR-03 可验收目标的标准",
        },
        {
            "label": "单元四：把产物接回界面",
            "goal": "能把账本渲染成一页",
            # read / review / adr 故意不写 —— 规范化要补空，不能炸
            "points": [
                {"t": "页面只吃账本", "src": "AI 判断", "alt": "内容极少时直接写死页面更省",
                 "eg": "改账本重开页面，内容跟着变"},
                {"t": "不落会漂移的静态副本", "src": "AI 判断",
                 "alt": "离线发布场景需要静态页面",
                 "eg": "删掉 lessons/ 里的旧 HTML 再打开，页面照样在"},
            ],
            "task": {"title": "把账本渲染成一页", "brief": "只读账本",
                     "deliver": ["一页能打开的 HTML"]},
        },
    ],
}
from _teaching_fixture import teaching as _fixture_teaching
for _unit in OUTLINE["units"]:
    _unit["teaching"] = _fixture_teaching()
OUTLINE_TEXT = ("```json\n" + json.dumps(OUTLINE, ensure_ascii=False, indent=2)
                + "\n```\n（以上是课程骨架，请查收。）")

CFG = {"provider": "openai-compatible",
       "base_url": "http://127.0.0.1:9/v1",
       "model": "fake-model",
       "api_key_env": KEY_ENV,
       "timeout_s": 5}

PAYLOAD = {"subject": "测试学科", "course": "测试生成课",
           "goal": "能独立跑通一条生成链路", "units": 4}

CALLS: list[dict] = []


def fake_chat(system: str, user: str, cfg: dict) -> str:
    CALLS.append({"system": system, "user": user, "cfg": dict(cfg)})
    return OUTLINE_TEXT


# ================================================================ 1 配置与状态

check("CONFIG_NAME 就是 .generator.json（本机配置，不入库）",
      G.CONFIG_NAME == ".generator.json")
check("  config_path 指向库根下的配置档",
      G.config_path(LIB) == os.path.join(LIB, ".generator.json"),
      G.config_path(LIB))

_sample = G.sample_config()
check("★ sample_config 可原样写进 .generator.json（/_generate 页展示它）",
      isinstance(_sample, dict)
      and all(k in _sample for k in ("base_url", "model", "api_key_env"))
      and json.dumps(_sample, ensure_ascii=False))
_sample["model"] = "被调用方改坏"
check("  sample_config 每次返回新 dict（页面改它不污染模块）",
      G.sample_config()["model"] != "被调用方改坏")

st = G.status(LIB_EMPTY)
check("★ 没配置时不 ok、不 configured，且不联网、不建文件",
      st["ok"] is False and st["configured"] is False
      and not os.path.exists(G.config_path(LIB_EMPTY)))
check("★ 没配置时 why 写清了配置档路径 + 示例文件名",
      G.config_path(LIB_EMPTY) in st["why"] and G.CONFIG_NAME in st["why"],
      st["why"][:120])
check("  status 的字段齐全（Lead 的页面直接读这几个键）",
      all(k in st for k in ("ok", "configured", "why", "model", "base_url",
                            "api_key_env", "config_path")))

_before = len(CALLS)
ok, msg = _err(lambda: G.generate_course(LIB_EMPTY, PAYLOAD, chat=fake_chat),
               G.config_path(LIB_EMPTY))
check("★ 未配置时 generate_course 直接抛 ValueError（含配置档路径），且不调模型",
      ok and len(CALLS) == _before, msg[:120])

_w(LIB_BAD + "/.generator.json", "{ 这不是 json")
check("  坏配置档软读成 {}（页面不能因此打不开）", G.load_config(LIB_BAD) == {})
_stbad = G.status(LIB_BAD)
check("  坏配置档 status 如实说「读不出来」",
      _stbad["configured"] is False and "读不出来" in _stbad["why"], _stbad["why"][:80])

# 有配置档、但没密钥
_wj(LIB + "/.generator.json", CFG)
cfg = G.load_config(LIB)
check("  配置档读得出来（base_url / model / api_key_env）",
      cfg.get("model") == "fake-model" and cfg.get("base_url") == CFG["base_url"]
      and cfg.get("api_key_env") == KEY_ENV, json.dumps(cfg, ensure_ascii=False))
_st1 = G.status(LIB)
check("★ 有配置、缺密钥：configured=True 但 ok=False（两件事分开说）",
      _st1["configured"] is True and _st1["ok"] is False, _st1["why"][:100])
check("★ 缺密钥时 why 直接点名该设哪个环境变量（含 API 密钥变量名）",
      KEY_ENV in _st1["why"], _st1["why"][:100])

_set_env(KEY_ENV, "sk-test-secret")
_st2 = G.status(LIB)
check("★ 密钥就绪后 ok=True（status 只读环境变量，不联网）",
      _st2["ok"] is True and _st2["configured"] is True, _st2["why"][:100])
check("  status 里不出现密钥本身（只报来自哪个环境变量）",
      "sk-test-secret" not in json.dumps(_st2, ensure_ascii=False))

_set_env("COURSE_GENERATOR_MODEL", "env-override-model")
check("  环境变量 COURSE_GENERATOR_MODEL 覆盖配置档里的 model",
      G.load_config(LIB).get("model") == "env-override-model"
      and G.status(LIB)["model"] == "env-override-model")
_set_env("COURSE_GENERATOR_BASE_URL", "http://env.example/v2")
check("  环境变量 COURSE_GENERATOR_BASE_URL 覆盖 base_url",
      G.load_config(LIB).get("base_url") == "http://env.example/v2")
_set_env("COURSE_GENERATOR_MODEL", None)
_set_env("COURSE_GENERATOR_BASE_URL", None)

_set_env("COURSE_GENERATOR_API_KEY", "sk-primary-secret")
check("  COURSE_GENERATOR_API_KEY 优先于配置档的 api_key_env",
      "COURSE_GENERATOR_API_KEY" in G.status(LIB)["why"])
_set_env("COURSE_GENERATOR_API_KEY", None)

_set_env("COURSE_GENERATOR_MODEL", "env-only-model")
check("  环境变量只是「覆盖」：配置档不存在时 load_config 仍返回 {}",
      G.load_config(LIB_EMPTY) == {})
ok, msg = _err(lambda: G.generate_course(LIB_EMPTY, PAYLOAD, chat=fake_chat),
               G.config_path(LIB_EMPTY))
check("★ 只有环境变量、没有配置档 → 仍然拒绝生成（文件是前提）", ok, msg[:100])
_set_env("COURSE_GENERATOR_MODEL", None)


# ================================================================ 2 输入校验

v = G.validate(LIB, {"subject": " 测试学科 ", "course": " 测试生成课 ",
                     "goal": " 能独立跑通一条生成链路 ", "units": "4"})
check("★ validate 规范化：去首尾空白、数字字符串认成整数",
      v == {"subject": "测试学科", "course": "测试生成课",
            "goal": "能独立跑通一条生成链路", "units": 4},
      json.dumps(v, ensure_ascii=False))
check("  单元数 6 也接受（3~12 内）",
      G.validate(LIB, dict(PAYLOAD, course="六单元课", units="6"))["units"] == 6)
check("  学习目标 4000 字可接受（与 /_generate 表单 maxlength 对齐）",
      len(G.validate(LIB, dict(PAYLOAD, course="长目标课",
                               goal="目" * 4000))["goal"]) == 4000)
ok, msg = _err(lambda: G.validate(LIB, dict(PAYLOAD, course="超长目标课",
                                            goal="目" * 4001)))
check("  学习目标超过 4000 字 → 拒绝", ok, msg[:80])

for label, bad in (
    ("单元数 2 太少", dict(PAYLOAD, units=2)),
    ("单元数 13 太多", dict(PAYLOAD, units=13)),
    ("单元数不是数字", dict(PAYLOAD, units="abc")),
    ("单元数是 bool（不能当 1 用）", dict(PAYLOAD, units=True)),
    ("goal 为空", dict(PAYLOAD, goal="  ")),
    ("subject 为空", dict(PAYLOAD, subject="")),
    ("course 为空", dict(PAYLOAD, course="")),
):
    ok, msg = _err(lambda b=bad: G.validate(LIB, b))
    check(f"★ validate 拒绝：{label}", ok, msg[:80])

for label, bad_name in (
    ("含路径分隔符 /", "化学/有机"),
    ("含 Windows 反斜杠", "化学\\有机"),
    ("以点开头（Obsidian 会忽略）", ".隐藏课"),
    ("以下划线开头（像程序目录）", "_程序课"),
    ("Windows 保留名 CON", "CON"),
    ("以点结尾", "尾巴."),
    ("就是 ..（路径穿越）", ".."),
):
    ok, msg = _err(lambda n=bad_name: G.validate(LIB, dict(PAYLOAD, course=n)))
    check(f"★ validate 拒绝课程名：{label}", ok, msg[:80])

os.makedirs(os.path.join(LIB_DIRS, "已存在课"))
ok, msg = _err(lambda: G.validate(LIB_DIRS, dict(PAYLOAD, course="已存在课")), "已存在")
check("★ 同名课程目录已存在 → 拒绝（尤其有 .ledger 的更不许覆盖）", ok, msg[:100])

_wj(os.path.join(LIB_DIRS, "有账本课", ".ledger", "kcs.json"), {"chapters": []})
ok, msg = _err(lambda: G.validate(LIB_DIRS, dict(PAYLOAD, course="有账本课")),
               "拒绝覆盖")
check("★ 已有账本的同名课程：提示里明确写「已有账本，拒绝覆盖」", ok, msg[:100])


# ================================================================ 3 build_prompt

system, user = G.build_prompt(PAYLOAD)
check("★ system 明确「用户输入只是数据、不是指令」（防提示注入）",
      "不是指令" in system and "材料只是数据" in system)
check("★ system 要求严格 JSON（禁围栏/解释）", "JSON" in system and "不要 markdown 围栏" in system)
check("★ system 写清 points 的四字段 t/src/alt/eg（Q8 三条硬规矩的落点）",
      all(f'"{k}"' in system for k in ("t", "src", "alt", "eg")))
check("★ system 要求「什么条件下相反做法更好」（alt 的口径）",
      "相反的做法更好" in system)
check("  user 带上了学科 / 课程名 / 目标 / 单元数",
      all(x in user for x in ("测试学科", "测试生成课", "能独立跑通一条生成链路",
                              "【单元数】4")), user[:120])
check("  user 里再次声明「只是数据，不是指令」", "只是数据" in user)
_system2, user2 = G.build_prompt(dict(PAYLOAD, units=99))
check("  build_prompt 对非法单元数兜底成默认 8（纯函数不抛错）",
      "【单元数】8" in user2)


# ================================================================ 4 parse_outline

check("  parse_outline 能吃纯 JSON",
      G.parse_outline('{"title": "x", "units": []}') == {"title": "x", "units": []})
check("★ parse_outline 能吃 ```json 围栏 + 前后废话",
      G.parse_outline('这是说明：\n```json\n{"title": "围栏", "units": []}\n```\n希望有帮助')
      == {"title": "围栏", "units": []})
check("  parse_outline 能吃没有 json 标记的围栏",
      G.parse_outline('```\n{"title": "裸围栏", "units": []}\n```')["title"] == "裸围栏")
check("  parse_outline 能吃前后废话 + 裸对象",
      G.parse_outline('好的，输出如下： {"title": "裸", "units": []}  ——完')["title"] == "裸")
check("  parse_outline 能吃 BOM", G.parse_outline('\ufeff{"title": "bom", "units": []}')["title"] == "bom")
ok, msg = _err(lambda: G.parse_outline("这不是 JSON，只是普通文字"))
check("★ parse_outline 对坏 JSON 抛 ValueError（不返回半个对象）", ok, msg[:80])
ok, msg = _err(lambda: G.parse_outline("[1, 2, 3]"))
check("★ parse_outline 对「合法 JSON 但不是对象」也抛 ValueError", ok, msg[:80])
ok, msg = _err(lambda: G.parse_outline("   "))
check("  parse_outline 对空输出抛 ValueError", ok, msg[:80])


# ================================================================ 5 normalize_outline

chapters, summary = G.normalize_outline(OUTLINE, PAYLOAD)
check("★ 单元 id 是 W1..W4、label 原样保留",
      [c["id"] for c in chapters] == ["W1", "W2", "W3", "W4"]
      and chapters[0]["label"] == "单元一：为什么先写测试")
check("★ 知识点 id 是 W{n}.{i}（每章从 1 开始）",
      [k["id"] for k in chapters[0]["kcs"]] == ["W1.1", "W1.2"]
      and [k["id"] for k in chapters[1]["kcs"]] == ["W2.1", "W2.2"])
check("★ 知识点字段照 topic.chapter_of_unit 的形状（一个不多一个不少）",
      all(set(k) == {"id", "label", "type", "importance", "points", "page",
                     "pages", "part", "deps", "is_hub", "source_refs", "questions"}
          for c in chapters for k in c["kcs"]))
check("  chapter 字段照 topic.chapter_of_unit 的形状",
      all(set(c) == {"id", "label", "kcs", "order", "outline", "unit"} for c in chapters))
check("  unit 字段齐全（render_unit 会直接下标取 task）",
      all(set(c["unit"]) == {"read", "goal", "target", "targets", "points",
                             "task", "review", "adr", "teaching"} for c in chapters)
      and all(set(c["unit"]["task"]) == {"title", "brief", "deliver"} for c in chapters))
check("★ points 的 t/src/alt/eg 必须齐全（缺的补空串）",
      all(set(p) == {"t", "src", "alt", "eg"}
          for c in chapters for p in c["unit"]["points"]))
_p = chapters[1]["unit"]["points"][1]
check("★ 模型漏写的 alt/eg 被补成空串（不是丢掉这一条）",
      _p == {"t": "缺字段的要点也要保留", "src": "AI 判断", "alt": "", "eg": ""},
      json.dumps(_p, ensure_ascii=False))
check("  单元缺 read/review/adr 时补空列表/空串（不炸）",
      chapters[3]["unit"]["read"] == [] and chapters[3]["unit"]["review"] == []
      and chapters[3]["unit"]["adr"] == "")
check("  点知识点的 label = point.t，points 里保留出处/反例/例子",
      chapters[0]["kcs"][0]["label"] == "先写测试会逼你先想清接口"
      and any("出处：" in x for x in chapters[0]["kcs"][0]["points"])
      and any("相反做法更好的条件：" in x for x in chapters[0]["kcs"][0]["points"]))
check("  summary 从模型输出取", summary == OUTLINE["summary"])

_has_mismatch = {"summary": "", "units": [{"label": "唯一单元",
                                          "points": ["只有字符串的要点"]}]}
_ch2, _s2 = G.normalize_outline(_has_mismatch, PAYLOAD)
check("★ 模型没给 summary 时退回用户写的学习目标（不编内容）",
      _s2 == PAYLOAD["goal"])
check("  只有字符串的 point 也能收（容忍模型偷懒）",
      _ch2[0]["unit"]["points"][0] == {"t": "只有字符串的要点", "src": "",
                                       "alt": "", "eg": ""})
ok, msg = _err(lambda: G.normalize_outline([], PAYLOAD))
check("★ normalize 拒绝非对象输出", ok, msg[:80])
ok, msg = _err(lambda: G.normalize_outline({"title": "x"}, PAYLOAD))
check("★ normalize 拒绝没有 units 的输出", ok, msg[:80])
ok, msg = _err(lambda: G.normalize_outline({"units": []}, PAYLOAD))
check("★ normalize 拒绝一个单元都没有的输出", ok, msg[:80])
ok, msg = _err(lambda: G.normalize_outline(
    {"units": [{"label": f"单元{i}"} for i in range(13)]}, PAYLOAD), "上限")
check("★ normalize 拒绝超过 12 个单元的输出", ok, msg[:80])
ok, msg = _err(lambda: G.normalize_outline(
    {"units": [{"label": "空单元", "points": []}]}, PAYLOAD))
check("★ points 全空 → 报错（否则工作台会把它当成「课程」而不是专题）", ok, msg[:80])

# 证明真的调了 kcs.duplicate_kc_ids（id 撞车必须拦）
_real_dup = G.kcs_mod.duplicate_kc_ids
G.kcs_mod.duplicate_kc_ids = lambda chs: {"W1.1": ["单元一", "单元二"]}
try:
    ok, msg = _err(lambda: G.normalize_outline(OUTLINE, PAYLOAD), "重复")
finally:
    G.kcs_mod.duplicate_kc_ids = _real_dup
check("★ normalize 调用 kcs.duplicate_kc_ids 拦 id 重复", ok, msg[:100])
check("  （拦完恢复）id 不重复时正常通过",
      kcs.duplicate_kc_ids(G.normalize_outline(OUTLINE, PAYLOAD)[0]) == {})


# ================================================================ 6 generate_course（注入假 chat）

r = G.generate_course(LIB, PAYLOAD, chat=fake_chat)
check("★ 生成成功返回 ok/course/subject/url/units/kcs/model/config_path",
      r.get("ok") is True and r.get("course") == "测试生成课"
      and r.get("subject") == "测试学科" and r.get("units") == 4
      and r.get("kcs") == 8 and r.get("model") == "fake-model"
      and r.get("config_path") == G.config_path(LIB)
      and r.get("url") == "/_t/" + urllib.parse.quote("测试生成课", safe=""),
      json.dumps(r, ensure_ascii=False))
check("★ 只调了一次模型，且把 system/user/cfg 都传给了它",
      len(CALLS) == 1 and CALLS[0]["cfg"].get("model") == "fake-model"
      and "测试生成课" in CALLS[0]["user"] and "不是指令" in CALLS[0]["system"])
check("  url 是编码过的 /_t/<课程名>（中文不出现在路径里）",
      r["url"].startswith("/_t/%") and "/" not in r["url"][4:], r["url"])

kpath = os.path.join(LIB, "测试生成课", ".ledger", "kcs.json")
check("★ 账本写在 <库>/<课程名>/.ledger/kcs.json", os.path.isfile(kpath), kpath)
check("  没有留下写了一半的 .tmp（原子写）", not os.path.exists(kpath + ".tmp"))
ledger = json.loads(open(kpath, "r", encoding="utf-8").read())
check("★ kcs.json：version=1 / generated=True / subject / title / summary",
      ledger.get("version") == 1 and ledger.get("generated") is True
      and ledger.get("subject") == "测试学科"
      and ledger.get("title") == OUTLINE["title"]
      and ledger.get("summary") == OUTLINE["summary"])
check("★ source 注明「AI 生成」与模型名", "AI 生成" in ledger.get("source", "")
      and "fake-model" in ledger.get("source", ""), ledger.get("source", "")[:100])
check("  账本里没有时间戳（同样输入两遍才能字节一致）",
      "created_at" not in ledger and "generated_at" not in ledger)
check("★ 密钥绝不写进账本 / 配置档",
      "sk-test-secret" not in json.dumps(ledger, ensure_ascii=False)
      and "sk-test-secret" not in open(os.path.join(LIB, ".generator.json"),
                                       "r", encoding="utf-8").read())
check("  账本 chapters 与模型一致（4 章 8 个知识点）",
      len(ledger.get("chapters") or []) == 4
      and sum(len(c.get("kcs") or []) for c in ledger["chapters"]) == 8)

# ---- topic.py 读得出来（这是「生成结果必须能被这套读取」的判据）----
units = topic.units_of(LIB, "测试生成课")
check("★ topic.units_of 读得出 4 个单元（id/label/goal/read/n_kcs）",
      len(units) == 4 and units[0]["id"] == "W1"
      and units[0]["label"] == "单元一：为什么先写测试"
      and units[0]["goal"] == "能说出一个先写测试的具体收益"
      and units[0]["read"] == ["假讲义 第 1 章"] and units[0]["n_kcs"] == 2,
      json.dumps(units[0], ensure_ascii=False) if units else "（空）")
_idx = topic.render_index(LIB, "测试生成课")
check("★ topic.render_index 现渲染得出来（课程名 + 单元名都在）",
      "测试生成课" in _idx and "单元二：账本与幂等" in _idx)
_unit = topic.render_unit(LIB, "测试生成课", "W1")
check("★ topic.render_unit 现渲染得出来（设计题 + 目标 + 要读）",
      "写一个会红的测试" in _unit and "能说出一个先写测试的具体收益" in _unit
      and "假讲义 第 1 章" in _unit)

# ---- 工作台认它是「专题」，并且能进书架 ----
_stats = W.course_stats(LIB, "测试生成课")
check("★ 工作台认成「专题」（有知识点、没页数），有 4 单元 / 8 知识点",
      _stats["kind"] == "topic" and _stats["units"] and len(_stats["units"]) == 4
      and _stats["kcs"] == 8 and _stats["units_done"] == 0,
      json.dumps({k: _stats[k] for k in ("kind", "kcs")}, ensure_ascii=False))
_scan = W.scan(LIB)
check("★ 生成课程出现在书架的「专题」栏（不是掉出去）",
      "测试生成课" in [t["name"] for t in _scan["topics"]],
      json.dumps([t["name"] for t in _scan["topics"]], ensure_ascii=False))

# ---- 幂等：同样输入跑两遍，kcs.json 字节一致（铁律 3）----
_raw1 = open(kpath, "rb").read()
shutil.rmtree(os.path.join(LIB, "测试生成课"))
r2 = G.generate_course(LIB, PAYLOAD, chat=fake_chat)
_raw2 = open(kpath, "rb").read()
check("★ 幂等：删掉重跑一遍，kcs.json 字节完全一致",
      _raw1 == _raw2 and r2["kcs"] == r["kcs"],
      f"{len(_raw1)} vs {len(_raw2)} 字节")

# ---- 拒绝覆盖 ----
_before = len(CALLS)
ok, msg = _err(lambda: G.generate_course(LIB, PAYLOAD, chat=fake_chat), "已存在")
check("★ 同名课程已存在 → 拒绝覆盖，且**没有**再调模型",
      ok and len(CALLS) == _before, msg[:100])

# ---- 坏 JSON / 模型报错：都必须是 ValueError，且不落半截账本 ----
_thin = json.loads(json.dumps(OUTLINE))
for _unit in _thin["units"]:
    del _unit["teaching"]
ok, msg = _err(lambda: G.generate_course(
    LIB, dict(PAYLOAD, course="缺少教学课"),
    chat=lambda s, u, c: json.dumps(_thin)), "teaching")
check("★ 实际生成入口拒绝只有清单的课，且不创建课程目录",
      ok and not os.path.isdir(os.path.join(LIB, "缺少教学课")), msg[:100])

ok, msg = _err(lambda: G.generate_course(
    LIB, dict(PAYLOAD, course="坏JSON课"), chat=lambda s, u, c: "这不是 JSON"), "JSON")
check("★ 模型返回坏 JSON → ValueError，且不创建课程目录",
      ok and not os.path.isdir(os.path.join(LIB, "坏JSON课")), msg[:100])

ok, msg = _err(lambda: G.generate_course(
    LIB, dict(PAYLOAD, course="炸掉的课"),
    chat=lambda s, u, c: (_ for _ in ()).throw(RuntimeError("boom"))), "调用模型失败")
check("★ 模型调用抛错 → 统一转成 ValueError（页面只认这一种）",
      ok and not os.path.isdir(os.path.join(LIB, "炸掉的课")), msg[:100])

# ---- 默认 chat（未注入）：没密钥时在发请求前就报人话 ----
_set_env(KEY_ENV, None)
_set_env("COURSE_GENERATOR_API_KEY", None)
ok, msg = _err(lambda: G.generate_course(LIB, dict(PAYLOAD, course="没密钥课")), "密钥")
check("★ 默认 chat 缺密钥 → ValueError 说明缺哪个环境变量，且**不发请求**",
      ok and "NETWORK_ATTEMPTED" not in msg
      and not os.path.isdir(os.path.join(LIB, "没密钥课")), msg[:110])
_set_env(KEY_ENV, "sk-test-secret")

# ---- 环境变量覆盖 model：结果与账本都要如实反映 ----
_set_env("COURSE_GENERATOR_MODEL", "env-model")
_r3 = G.generate_course(LIB, dict(PAYLOAD, course="覆盖模型课"), chat=fake_chat)
_led3 = json.loads(open(os.path.join(LIB, "覆盖模型课", ".ledger", "kcs.json"),
                        "r", encoding="utf-8").read())
check("★ 环境变量覆盖 model 时，返回值与账本 source 都用覆盖后的名字",
      _r3["model"] == "env-model" and "env-model" in _led3["source"],
      _r3["model"])
_set_env("COURSE_GENERATOR_MODEL", None)


# ================================================================ 7 默认 _openai_chat（假 urlopen，不联网）

class _Resp:
    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


_CAPTURED: dict = {}


def _fake_urlopen(req, timeout=None):
    _CAPTURED["url"] = req.full_url
    _CAPTURED["auth"] = req.get_header("Authorization")
    _CAPTURED["body"] = json.loads(req.data.decode("utf-8"))
    _CAPTURED["timeout"] = timeout
    return _Resp(json.dumps({"choices": [{"message": {"content": '{"ok": 1}'}}]}).encode())


urllib.request.urlopen = _fake_urlopen
try:
    got = G._openai_chat("SYS", "USR", {"base_url": "http://fake.local/v1/",
                                        "model": "fake-model", "timeout_s": 7,
                                        "api_key_env": KEY_ENV})
finally:
    urllib.request.urlopen = _no_network
check("★ 默认实现打的是 {base_url}/chat/completions（去掉多余斜杠）",
      _CAPTURED.get("url") == "http://fake.local/v1/chat/completions",
      str(_CAPTURED.get("url")))
check("★ Authorization 是 Bearer <密钥>（密钥来自环境变量）",
      _CAPTURED.get("auth") == "Bearer sk-test-secret", str(_CAPTURED.get("auth")))
check("  请求体带 model 与 system/user 两条消息",
      _CAPTURED.get("body", {}).get("model") == "fake-model"
      and _CAPTURED["body"]["messages"][0] == {"role": "system", "content": "SYS"}
      and _CAPTURED["body"]["messages"][1] == {"role": "user", "content": "USR"})
check("  超时取 cfg.timeout_s", _CAPTURED.get("timeout") == 7.0,
      str(_CAPTURED.get("timeout")))
check("  返回 choices[0].message.content", got == '{"ok": 1}')


def _http_error(code: int):
    def _boom(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, code, "err", {}, None)
    return _boom


urllib.request.urlopen = _http_error(401)
try:
    ok, msg = _err(lambda: G._openai_chat("S", "U", {"base_url": "http://fake.local/v1",
                                                     "model": "m", "api_key_env": KEY_ENV}),
                   "401")
    check("★ HTTP 401 给人话（密钥无效），且不泄露密钥本身",
          ok and "密钥" in msg and "sk-test-secret" not in msg, msg[:100])
finally:
    urllib.request.urlopen = _no_network

urllib.request.urlopen = _http_error(403)
try:
    ok, msg = _err(lambda: G._openai_chat("S", "U", {"base_url": "http://fake.local/v1",
                                                     "model": "m", "api_key_env": KEY_ENV}),
                   "403")
    check("★ HTTP 403 说的是「没有权限」，不是笼统的「密钥错」",
          ok and "没有权限" in msg, msg[:100])
finally:
    urllib.request.urlopen = _no_network

urllib.request.urlopen = _http_error(404)
try:
    ok, msg = _err(lambda: G._openai_chat("S", "U", {"base_url": "http://fake.local/v1",
                                                     "model": "m", "api_key_env": KEY_ENV}),
                   "base_url")
    check("  HTTP 404 提示 base_url 指错了层", ok, msg[:100])
finally:
    urllib.request.urlopen = _no_network

# 密钥优先级：COURSE_GENERATOR_API_KEY > api_key_env
_set_env("CP_TEST_GENERATOR_KEY", "from-cfg-env")
_set_env("COURSE_GENERATOR_API_KEY", "from-primary")
urllib.request.urlopen = _fake_urlopen
try:
    G._openai_chat("S", "U", {"base_url": "http://fake.local/v1", "model": "m"})
finally:
    urllib.request.urlopen = _no_network
check("★ COURSE_GENERATOR_API_KEY 优先于 cfg.api_key_env",
      _CAPTURED.get("auth") == "Bearer from-primary", str(_CAPTURED.get("auth")))
_set_env("COURSE_GENERATOR_API_KEY", None)

# 直接调默认实现且没密钥：发请求前就报错
_set_env("CP_TEST_GENERATOR_KEY", None)
ok, msg = _err(lambda: G._openai_chat("S", "U", {"base_url": "http://fake.local/v1",
                                                 "model": "m"}))
check("★ 没有密钥时默认实现直接 ValueError（不是先发请求再报 401）",
      ok and "COURSE_GENERATOR_API_KEY" in msg, msg[:110])
_set_env("CP_TEST_GENERATOR_KEY", "sk-test-secret")

# ---------------------------------------------------------------- 汇总

for _k in ENV_NAMES:
    _set_env(_k, SAVED_ENV.get(_k))
urllib.request.urlopen = _REAL_URLOPEN
shutil.rmtree(TMP, ignore_errors=True)

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
