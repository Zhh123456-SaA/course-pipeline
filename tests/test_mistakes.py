# -*- coding: utf-8 -*-
"""错题本（commit 1：账本层 + 入口 + 接口 + 命令行）的测试。

判据：`../../.ai-memory/mistakes-req.md`。要守的东西（每条都对应一条裁决）：

1. **身份只由源数据决定**（Q1）：同一题反复点 ❌ 永远同一条；同一道手工题录两遍还是一条；
2. **幂等**（铁律 3）：同样的输入跑两遍，账本**字节一致**；内容没变就不写盘；
3. **只补空、不覆盖**（Q3）：重跑一次不能把他自己改过的题面盖掉；
4. **掌握状态不存**（Q2）：`mastery` 由 `review_log` 现推 —— 账本里不许有那个键；
5. **判不了的绝不假装判**（Q6）：错因"对不对"永远 `unknown`，且**不算待补**；
6. **删之前先备份**（账本是唯一真相源，删错了没法重建）。

测试全程在临时目录里跑，**不碰 D:\\学习库**，不联网。
跑法：python tests/test_mistakes.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJ, "src"))
import kcs as K  # noqa: E402
import lesson_html as L  # noqa: E402
import mistakes as M  # noqa: E402
import serve as V  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


ROOT = os.path.join(tempfile.gettempdir(), "course-pipeline-mistakes", str(os.getpid()))


def _cleanup() -> None:
    shutil.rmtree(ROOT, ignore_errors=True)
    parent = os.path.dirname(ROOT)
    try:
        if os.path.isdir(parent) and not os.listdir(parent):
            os.rmdir(parent)
    except OSError:
        pass


import atexit  # noqa: E402
atexit.register(_cleanup)

LIB = os.path.join(ROOT, "生物")
os.makedirs(LIB, exist_ok=True)
#: 课里的 lesson id 形状：`<课程>:<源文件stem>:<部分>:<课型>`（stem 用来找 kcs 章节）
LES = "生物:讲义A:第1节:ask-first"
QID_NO = "C03.16#0"        # 对应的自测题在下面造出来
QID_MID = "C03.16#1"
QID_MISSING = "C99.99#0"   # 账本里没有这个知识点 → 题干只能留空


def _read_ledger() -> str:
    return open(M.ledger_path(LIB), encoding="utf-8").read()


# ---------------------------------------------------------------- 0 空账本 + 身份

check("空账本读出默认结构",
      M.load_mistakes(LIB) == {"version": 1, "by_id": {}},
      str(M.load_mistakes(LIB)))
check("  id（自评）只由源数据决定：lesson + 题号",
      M.id_self(LES, QID_NO) == f"q:{LES}#{QID_NO}", M.id_self(LES, QID_NO))
check("  id（手工）是内容寻址：同一道题 → 同一个 id",
      M.id_manual("@manual", "真题 3") == M.id_manual("@manual", "真题 3")
      and M.id_manual("@manual", "真题 3") != M.id_manual("@manual", "真题 4"))
check("  没有错题时给的是人话（不是空表）",
      "还没有" in M.summary(LIB)[0], str(M.summary(LIB)))

# ---------------------------------------------------------------- 1 A 档：自评自动进

# 造一份知识点骨架 —— 题干就该从它的 self_test 里取（Q3：不调模型）
_k = K.load_kcs(LIB)
K.put_lecture(_k, "讲义A", "讲义A",
              [{"id": "C03.16", "label": "细胞膜", "page": 27,
                "self_test": ["脂筏算不算细胞器？", "膜的主要成分是哪两类？"]}],
              outline={"title": "膜的机构"}, order=["C03.16"])
K.save_kcs(LIB, _k)

r = M.auto_from_grade(LIB, LES, QID_NO, "no", at="2026-10-10 09:00")
check("★ 点「❌ 不会」→ 落一条错题骨架（Q3 A 档入口）",
      r.get("ok") and r.get("created"), json.dumps(r, ensure_ascii=False))
check("  身份 = q:<lesson>#<qid>（重跑不会翻倍）",
      r.get("id") == M.id_self(LES, QID_NO), str(r.get("id")))
rec = M.list_of(LIB)
check("  账本里就这一条", len(rec) == 1, str(len(rec)))
check("★ 题干从账本里的自测题取（不调模型、不编题）",
      rec[0]["stem"] == "脂筏算不算细胞器？", rec[0]["stem"])
check("  页号也从知识点上取", rec[0]["page"] == 27, str(rec[0]["page"]))
check("  ❌ 是他自己点的「我不会」→ 直接算确认过（不进待确认）",
      rec[0]["state"] == "待验证" and rec[0]["confirmed"] is True,
      f"{rec[0]['state']} / {rec[0]['confirmed']}")
check("  复做日期默认 = 录入 + 1 天（Q5：提醒，不是调度）",
      rec[0]["review_at"] == M._plus_days(M._today(), 1), rec[0]["review_at"])

# ★ 幂等：同样的输入再跑一遍，账本**字节一致**
_before = _read_ledger()
r2 = M.auto_from_grade(LIB, LES, QID_NO, "no", at="2026-10-10 23:59")
check("★ 同一题再点一次 ❌ → 不新增、不写盘（账本字节一致）",
      r2.get("changed") is False and _read_ledger() == _before, str(r2))
check("  录入时间不会被后来的点击顶掉", M.list_of(LIB)[0]["at"] == "2026-10-10 09:00",
      M.list_of(LIB)[0]["at"])

# 取不到题干 → 留空并标「题干待补」（**不编一句假的**）
r3 = M.auto_from_grade(LIB, LES, QID_MISSING, "no", at="2026-10-10 09:30")
_miss = [x for x in M.list_of(LIB) if x["id"] == r3["id"]][0]
check("★ 账本里取不到题干时**留空**（留空比编一句强）", _miss["stem"] == "",
      repr(_miss["stem"]))
check("  并被检查标成「题干待补」",
      _miss["pending"] is True
      and any(x["rule"] == "M1" and x["status"] == "bad" for x in _miss["checks"]),
      json.dumps(_miss["checks"], ensure_ascii=False)[:160])

# 点 ✅ 不动错题本（不擅自删）
r4 = M.auto_from_grade(LIB, LES, QID_NO, "ok", at="2026-10-11 09:00")
check("★ 点「✅ 会」不碰错题本（不擅自删他本子里的东西）",
      r4.get("skipped") is True and len(M.list_of(LIB)) == 2, str(r4))

# mid（不确定）默认也进，但标「待确认」
r5 = M.auto_from_grade(LIB, LES, QID_MID, "mid", at="2026-10-11 10:00")
_mid = [x for x in M.list_of(LIB) if x["id"] == r5["id"]][0]
check("★ 🤔 不确定也进本子，但状态是「待确认」（Q3）",
      _mid["state"] == "待确认", _mid["state"])
M.update_one(LIB, r5["id"], {"confirmed": True})
_mid = [x for x in M.list_of(LIB) if x["id"] == r5["id"]][0]
check("  他确认之后就不在「待确认」里了（现推，不用另存状态）",
      _mid["state"] == "待验证", _mid["state"])

# ★ 只补空、不覆盖：他自己改过题面，之后重跑 kcs + 自评也不许盖掉
M.update_one(LIB, r["id"], {"stem": "我自己改的题面"})
M.auto_from_grade(LIB, LES, QID_NO, "no", at="2026-10-12 09:00")
_again = [x for x in M.list_of(LIB) if x["id"] == r["id"]][0]
check("★ 已填的题干不会被后来的自评覆盖（手写优先）",
      _again["stem"] == "我自己改的题面", _again["stem"])

# ---------------------------------------------------------------- 2 B 档：手工新建

rm = M.add_manual(LIB, {"stem": "真题 2024 第 3 题", "origin": "真题 2024 第 3 题",
                        "mine": "我写的是 f'(x)=0 就完事",
                        "step_wrong": "第 2 步符号写错",
                        "cause": "记错了费马引理的前提", "cause_kind": "概念",
                        "fix": "先写「可导 + 极值点」再令 f'(x)=0"})
check("★ 手工新建一条（Q4 B 档入口）", rm.get("ok") and rm.get("created"), str(rm))
check("  身份是内容寻址的 m:<sha1(lesson|题干)[:12]>",
      str(rm.get("id")).startswith("m:") and len(str(rm.get("id"))) == 14, str(rm.get("id")))
_man = [x for x in M.list_of(LIB) if x["id"] == rm["id"]][0]
check("  没给 lesson → 落到 @manual 分组",
      _man["lesson"] == M.MANUAL_LESSON, _man["lesson"])
check("  出处（Q4 的自由文本）有地方放",
      _man["origin"] == "真题 2024 第 3 题", _man["origin"])
check("  校验：题干取自测题之外的原文 —— 填全了就不算待补",
      _man["pending"] is False, json.dumps(_man["checks"], ensure_ascii=False)[:200])

rm2 = M.add_manual(LIB, {"stem": "真题 2024 第 3 题"})
check("★ 同一道题录两遍 → 还是那一条（内容寻址，Q1）",
      rm2.get("created") is False and rm2.get("id") == rm.get("id"), str(rm2))
check("  空题面明确拒绝（没题面没法复做）",
      M.add_manual(LIB, {"stem": "   "}).get("ok") is False)

# ---------------------------------------------------------------- 3 派生：mastery 不存

_man = [x for x in M.list_of(LIB) if x["id"] == rm["id"]][0]
check("★ 订正写全了 → 「已订正」（由 fix 现推）",
      _man["mastery"] == "已订正", _man["mastery"])
M.update_one(LIB, rm["id"], {"review_result": "fail"}, at="2026-10-13 09:00")
_man = [x for x in M.list_of(LIB) if x["id"] == rm["id"]][0]
check("  复做没做出来 → 仍是「已订正」（没做对就不给毕业）",
      _man["mastery"] == "已订正", _man["mastery"])
M.update_one(LIB, rm["id"], {"review_result": "solo_ok"}, at="2026-10-14 09:00")
_man = [x for x in M.list_of(LIB) if x["id"] == rm["id"]][0]
check("★ 独立做对 → 「已复做做对」（Q2 的三个状态之一）",
      _man["mastery"] == "已复做做对", _man["mastery"])
check("  复做历史是**日志**（不是覆盖字段）",
      [x["result"] for x in _man["review_log"]] == ["fail", "solo_ok"],
      json.dumps(_man["review_log"], ensure_ascii=False))

txt = _read_ledger()
check("★ 掌握状态**不落账本**（存了就会漂）",
      '"mastery"' not in txt and '"state"' not in txt and '"pending"' not in txt,
      txt[:120])

# 到期提醒（Q5）
M.update_one(LIB, rm["id"], {"review_at": "2020-01-01"})
_man = [x for x in M.list_of(LIB) if x["id"] == rm["id"]][0]
check("  已「已复做做对」的不再报到期（本子上不留催他的条目）",
      _man["due"] is False, str(_man["due"]))
_rn = [x for x in M.list_of(LIB) if x["id"] == r["id"]][0]
M.update_one(LIB, r["id"], {"review_at": "2020-01-01"})
_rn = [x for x in M.list_of(LIB) if x["id"] == r["id"]][0]
check("★ 复做日期改成昨天 → 标「到期」", _rn["due"] is True, str(_rn["due"]))
check("  汇总里报出到期条数", "到期" in M.summary(LIB)[0], M.summary(LIB)[0])

# ---------------------------------------------------------------- 4 确定性检查（Q6）

_c = {x["rule"]: x["status"] for x in
      M.check({"stem": "题", "step_wrong": "粗心", "cause": "", "fix": ""})}
check("★ 错步只写「粗心」→ ✗ 要落到哪一步", _c.get("M2") == "bad", str(_c))
check("★ 错因为空 → ✗ 错因待定位（必须有证据，不臆造）", _c.get("M3") == "bad", str(_c))
check("★ 订正为空 → ✗（不许标「已订正」）", _c.get("M5") == "bad", str(_c))
check("★ 「错因判断得对不对」永远 unknown（判不了就说判不了）",
      _c.get("M6") == "unknown", str(_c))
_c2 = {x["rule"]: x["status"] for x in
       M.check({"stem": "题", "step_wrong": "第 3 步符号写错",
                "cause": "记错了前提", "cause_kind": "概念", "fix": "先写前提再求导"})}
check("★ 落到具体步骤的错步不算「无步骤」",
      _c2.get("M2") == "ok" and _c2.get("M5") == "ok", str(_c2))
check("  错因没归类 → ✗（归了类才看得出「我总在哪儿栽」）",
      {x["rule"]: x["status"] for x in
       M.check({"stem": "题", "step_wrong": "第 3 步", "cause": "x"})}.get("M4") == "bad")
check("★ 判不了的（unknown）**不算待补** —— 不假 ✓、也不假 ✗",
      M.is_pending({"stem": "题", "step_wrong": "第 3 步符号写错",
                    "cause": "记错了前提", "cause_kind": "概念",
                    "fix": "先写前提再求导"}) is False)

# ---------------------------------------------------------------- 5 服务端入口（record）

LIB2 = os.path.join(ROOT, "某课")
os.makedirs(LIB2, exist_ok=True)
LES2 = "某课:讲A:第1节:ask-first"
got = V.record("/api/grade", "grade", {"lesson": LES2, "at": "t1", "mode": "ask-first",
                                       "qid": "C1.1#0", "grade": "no"}, LIB2)
check("★ POST /api/grade 的自评**同时**进了错题本（Q3 的服务端那一步）",
      got.get("ok") and any("错题" in x for x in (got.get("report") or [])),
      json.dumps(got, ensure_ascii=False)[:200])
check("  账本落在了**课程目录**下（不是库根）",
      os.path.isfile(M.ledger_path(LIB2)), M.ledger_path(LIB2))
V.record("/api/grade", "grade", {"lesson": LES2, "at": "t2", "qid": "C1.1#1",
                                 "grade": "ok"}, LIB2)
check("  点 ✅ 的不会进错题本", len(M.list_of(LIB2)) == 1, str(len(M.list_of(LIB2))))
check("  传库根也能读到（服务端没传 course 时是这种）",
      len(M.list_of(ROOT)) >= 1, str(len(M.list_of(ROOT))))

# ---------------------------------------------------------------- 6 路由（真起服务、真发请求）

LIBROOT3 = os.path.join(ROOT, "路由库")          # 库根
LIB3 = os.path.join(LIBROOT3, "路由课")          # 课程目录（course 从 payload 解析）
os.makedirs(LIB3, exist_ok=True)
COURSE3 = "路由课"

httpd = V.make_server(LIBROOT3, "", "127.0.0.1", 0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{port}"


def get(path: str):
    with urllib.request.urlopen(BASE + path, timeout=8) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def post(path: str, obj: dict) -> dict:
    req = urllib.request.Request(BASE + path, data=json.dumps(obj).encode("utf-8"),
                                headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


try:
    code, j = get(f"/api/mistakes?course={urllib.parse.quote(COURSE3)}")
    check("★ GET /api/mistakes 空本子也回得干净",
          code == 200 and j.get("ok") and j.get("mistakes") == []
          and j.get("counts", {}).get("n") == 0, json.dumps(j, ensure_ascii=False))
    j = post("/api/mistake", {"course": COURSE3, "stem": "书上第 5 题",
                              "step_wrong": "第 1 步单位没换",
                              "cause": "审题跳了条件", "cause_kind": "审题",
                              "fix": "先统一单位"})
    check("★ POST /api/mistake 不带 id = 手工新建（Q4）",
          j.get("ok") and j.get("created") and str(j.get("id")).startswith("m:"),
          json.dumps(j, ensure_ascii=False)[:200])
    mid = j.get("id")
    j2 = post("/api/mistake", {"course": COURSE3, "id": mid,
                               "review_result": "solo_ok"})
    check("★ 带 id = 改一条；review_result 记一次复做",
          j2.get("ok") and j2.get("state") == "已复做做对", json.dumps(j2, ensure_ascii=False)[:200])
    _, j3 = get(f"/api/mistakes?course={urllib.parse.quote(COURSE3)}")
    check("  再读回来能看到它（1 条、无待确认）",
          j3["counts"]["n"] == 1 and j3["counts"]["wait_confirm"] == 0,
          json.dumps(j3["counts"], ensure_ascii=False))
    _, j4 = get("/api/mistakes")      # 不给 course = 整个库
    check("  course 缺省时扫整个库（不会读成空）", j4["counts"]["n"] >= 1,
          json.dumps(j4["counts"], ensure_ascii=False))
    j5 = post("/api/mistake-del", {"course": COURSE3, "id": mid})
    check("★ POST /api/mistake-del 删掉一条", j5.get("ok") and j5.get("removed") == 1,
          json.dumps(j5, ensure_ascii=False))
    bdir = os.path.join(LIB3, ".ledger", "backups")
    check("★ 删之前先备份（账本删错了没法重建）",
          os.path.isfile(M.ledger_path(LIB3)) and os.path.isdir(bdir)
          and any(f.startswith("mistakes.json") for f in os.listdir(bdir)),
          f"{M.ledger_path(LIB3)} | {os.listdir(bdir) if os.path.isdir(bdir) else '没有 backups/'}")
    check("  删不存在的 id → 明确说没人，不炸",
          post("/api/mistake-del", {"course": COURSE3, "id": "m:没有"}).get("ok") is False)
finally:
    httpd.shutdown()
    httpd.server_close()

# ---------------------------------------------------------------- 7 页面接线（入口得真接上）

_kc1 = {"id": "T.1", "label": "细胞膜", "part": "P", "page": 1, "type": "concept",
        "importance": "key", "points": ["要点"], "self_test": ["问题？"], "deps": []}
_ch = {"id": "测试讲", "label": "测试讲", "kcs": [_kc1],
       "outline": {"title": "T", "objectives": ["目标"], "parts": [
           {"label": "P", "from": 1, "to": 20, "summary": "s"}]}}
_page = L.build_lesson("测试课", _ch, "P", [_kc1],
                       lambda k: ("../assets/s/p001.jpg", 1), mode="ask-first")
check("★ 课页 body 上带 data-course（不带就会把错题写进**库根**）",
      'data-course="测试课"' in _page)
check("★ 自评按钮真的上报 /api/grade（不然错题本永远是空的）",
      "/api/grade" in _page and "data-grade=" in _page)
check("  只有 ❌/🤔 会上报（✅ 与取消标记不发 —— 不擅自删）",
      'nowGrade === "no" || nowGrade === "mid"' in _page)

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
