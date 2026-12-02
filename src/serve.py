# -*- coding: utf-8 -*-
"""本地小服务 —— 让学习页**一键式**工作，并且能做交互式追问。

## 为什么必须有它（用户实测反馈）

用户原话：「**什么意思，我导出了之后需要做什么**，我希望这是一键式的，
同时**交互式必须要做**」。

两句话指的是同一个根因：**HTML 是离线的，所以一切都得靠"导出再手动导入"，
而 AI 追问压根做不成**（交互式追问 = AI 反问 → 你答 → 它再答，必须有人在线等着）。

隔壁 `ppt-deepreader` 早就是这么解的（标准库 `ThreadingHTTPServer`，
`run.py serve`，本地端口），这里照它的写法来 —— 不引框架、不引依赖。

## 路由

    GET  /                      **学习工作台 / 书架**：继续上次 / 需要你处理 / 书架 / 复习出口
    GET  /_c                    我的课程（全部；?f= 筛选、?q= 搜索，服务端过滤）
    GET  /_c/<学科>             学科页：课程书（如 物理 → 大学物理 / 普通物理实验）
    GET  /_c/<学科>/<课程>       课程页：课件卡片 + 这门课的 AI 对话
    GET  /_c/<学科>/<课程>/<课件> 课件页：这份课件的进度 + 全部 AI 对话段
    GET  /_import              导入课件（本机提取，不调模型）
    GET  /_generate            课程设计向导（AI 访谈 → 提示词 md；不联网、不写账本）
    GET  /_design/download     下载课程包/<课程名>.prompt.md（只允许该目录的 .md）
    POST /api/design-chat      课程设计向导的一轮对话（复用现有 DeepSeek 引擎）
    POST /api/design-summary   把访谈整理成严格答案表（缺项返回 missing）
    POST /api/design-prompt    用固定模板生成 md，写到 <库>/课程包/
    GET  /_t                    专题学习（全部）
    GET  /_t/<专题>             8 周路线；/_t/<专题>/<W3> = 单元页（现渲染）
    GET  /_m                    ❌ 错题与复习（**跨课程**那一本）
    GET  /_m/<课程>             ❌ 这门课的错题本（跨讲次的一本书，Q7）
    GET  /lessons/<课>/<文件>    学习页（过课件 / ask-first / teach-first）
    GET  /assets/<课>/<路径>     课件页图
    GET  /api/ping              页面用它探测"服务在不在"+ AI 引擎状态
    GET  /api/mistakes          错题本的 JSON（course 缺省则扫整个库）
    POST /api/mark              标记 / 提问 → **直接进账本**（不再需要导出）
    POST /api/grade             三档自评 → 直接进账本（❌/🤔 同时落一条错题）
    POST /api/mistake           错题：带 id 改一条 / 不带 id 手工新建（Q4）
    POST /api/mistake-del       删一条错题（**先备份再删**）
    POST /api/ask               **交互式追问（阶梯）**
    POST /api/generate-course   AI 生成课程（写 <库>/<课程名>/.ledger/kcs.json，不覆盖同名课）

## 回答策略：按题型分流（2026-10-05 修正）

判据：`.ai-memory/tutor-answer-first-req.md`（用户裁决「C · 按题型分流」）。

- **事实 / 术语 / 查证类** → **先给答案**（他的前提错了就第一句纠正）；
- **为什么 / 怎么做 / 取舍类** → 保留引导式提问，但**第一句必须先给方向**，不许只甩一句反问；
- **硬兜底**：同一段对话连续反问 `ASK_CAP` 轮之后，服务端强制要求给完整讲解。

**为什么改**（原来抄 Flagrare/llm-tutor 的五级提示阶梯：一律先反问、连续卡壳 3 次才给答案）：
实测生物第 16 页那段对话——他问的是**事实题**（「整合膜蛋白只有亲水疏水作用吗」），
AI 揪着「你说的『作用』指哪种」追问了 **9 轮**，`gave_answer` 全 false、
卡壳最高只到 2（而出口要 3）→ **一次讲解都没给出来**，连带 **0 张卡**
（出卡闸门要求 `gave_answer`，见 `cards.py`）。
教训：追问该放在答案**后面**（讲完让他自己说一遍），不该挡在答案**前面**。
"""
from __future__ import annotations

import json
import hashlib
import html
import os
import posixpath
import re
import threading
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import engine
import billing
import visual_cache
import catalog
import design
import design_ui
import design_materials
import coursepack
import coursepack_ui
import generate
import lesson_html
from ledger import content_hash, sha256_file
import mistakes
import mistakes_html
import handouts_ui
import chapter_materials
import chapter_evidence
import reader_figures
import reconcile
import study
import targets
import topic as topic_mod
import topic_tutor
import ui
import webimg
import illustrations
import subscription_images
import workbench
import selfstudy
import selfstudy_ui
import conversations
import page_guide
import video_materials
import practice
import chatgpt_chat
import exercises
import exercise_marks

HERE = os.path.dirname(os.path.abspath(__file__))

#: 卡壳判定：命中这些就算"答不上来"（他要是回了实质内容，立刻重置计数）
_STALL_RE = re.compile(
    r"不知道|不清楚|不明白|不懂|不会|答不上|想不出|没思路|放弃|跳过|不知道啊|"
    r"^[\s。，、？?!.]*$|^.{0,2}$|太难|算了|直接讲|别问了|给答案"
)


def is_stall(text: str) -> bool:
    """这句话算不算"卡壳"。空/极短/表达挫败/明说放弃都算。"""
    t = (text or "").strip()
    return bool(_STALL_RE.search(t))


def wants_answer(text: str) -> bool:
    """他明确说"别问了直接讲" —— 硬开关，立刻给答案。"""
    return bool(re.search(r"直接讲|别问了|给答案|告诉我吧|别绕", text or ""))


# ---------------------------------------------------------------- 回答策略

#: 同一段对话最多**连续反问**几轮 —— 到第 ASK_CAP 轮之后必须给讲解。
#: 这是服务端的硬兜底，不指望模型自觉（老阶梯就是栽在这：出口要求"卡壳 3 次"，
#: 而他一直在**认真回答**，计数永远到不了 → 9 轮一次讲解都没给出来）。
ASK_CAP = 2

#: 兜底那一轮打在 prompt 最前面的**硬指令标记**（测试也认这一条，别改字面量）。
#: 注意它和"（连续反问到 N 轮就必须给完整讲解）"那句提示**不同** ——
#: 那句每轮都在，所以断言必须认这一条带「这一轮」的。
FORCE_MARK = "这一轮必须给完整讲解"

#: 思考型（该他自己想，保留引导式提问）：为什么 / 怎么做 / 怎么取舍
_THINK_RE = re.compile(
    r"为什么|为何|凭什么|怎么|如何|该不该|应该|要不要|取舍|选哪|"
    r"你觉得|你认为|你会怎么做|怎么设计|怎么判断|怎么理解")

#: 事实型（直接给答案）：是不是 / 有没有 / 什么意思 / 区别 / 多少…
_FACT_RE = re.compile(
    r"吗|？|\?|是不是|有没有|是什么|什么是|什么意思|啥意思|定义|区别|差别|"
    r"哪些|多少|属于|叫什么|对吗|对不对")


def classify_question(text: str) -> str:
    """这一问是「事实题」还是「思考题」—— 返回 `"fact"` / `"think"`。

    用户裁决是「**按题型分流**」：事实 / 术语 / 查证类**直接答**；
    为什么 / 怎么做 / 取舍类才保留引导式提问。

    判不准时**默认 `fact`**（先答）：不答的代价（他白问一轮）比多答一句大得多。
    """
    t = (text or "").strip()
    if _THINK_RE.search(t):
        return "think"
    if _FACT_RE.search(t):
        return "fact"
    return "fact"


def consecutive_asks(history: list[dict]) -> int:
    """从这段对话**末尾往前数**：AI 连续多少轮只是在反问、没给讲解。

    服务端的硬兜底靠它（见 `ASK_CAP`）。老账本里没有这个标记的轮次按
    「没给讲解」算 —— 正好让那种「整段都在反问」的老对话自动触发兜底。
    """
    n = 0
    for h in reversed(history or []):
        if h.get("role") != "assistant":
            continue
        if h.get("gave"):
            break
        n += 1
    return n


def looks_like_explanation(text: str, min_chars: int = 30) -> bool:
    """这一段里有没有**真正的讲解**（而不是一句反问兜圈子）。

    判法：把问句刨掉之后还剩多少正文 —— 反问套反问的回复刨完就没了。
    这是记账（`gave_answer`）与出卡共用的判据：它说 true，这段讲解才做得成卡。
    """
    t = (text or "").strip()
    if "反向验证" in t or "再问你一个" in t:
        return True
    body = re.sub(r"[^。！!？?]*[？?]", "", t)
    return len(re.sub(r"\s", "", body)) >= min_chars


LADDER_SYSTEM = """你是一个坐在学生旁边的助教。他框选了课件上的一段并提问。

**先判断这一问属于哪一类**，再按对应的路子回。我会在下面告诉你我判的类型；
你要是觉得我判错了，按你自己的判断来。

【事实 / 术语 / 查证类】（是什么、是不是、有没有、什么意思、区别、多少…）
- **先把答案讲清楚** —— 这正是他要的，哪怕你觉得很简单。
- 他的前提如果本身就错了（例如「A 和 B 没有作用，只有 C 吗」），
  **第一句就纠正**，再补上对的。
- 讲完**可以**补一句自查的小问题，也可以不问。**不许用反问代替回答。**

【为什么 / 怎么做 / 取舍类】
- 这一类该他自己想，保留引导 —— 但**第一句必须先给方向或锚**
  （该往哪想、关键变量是什么、先看哪一处）。**不许只甩一句反问。**
- 一次只问**一个**问题。

铁律：
1. **只输出你要对他说的那句话**。不要复述任务、不要"好的/当然"、不要标题、
   不要 markdown 围栏、不要 JSON。
2. **不许假肯定**（"这是个好问题"这种），不道歉。
3. 用中文，口语一点，像坐在旁边的助教。除完整讲解外不超过 120 字。
4. 他明说"别问了直接讲"→ 直接给完整讲解，末尾再问一个**反向验证**的小问题。
5. 我要是写了「这一轮必须给完整讲解」—— 那一轮**把讲解讲全**，别再用反问挡着。
6. **有助理解时附参考图检索词**：讲看得见的结构、变化过程或空间关系时，
   如果一张图能帮学生看清关键点，或学生明确希望看图，在完整回答的**最后单独一行**写
   `【图】<检索词>`。选一个最贴合本轮的公开概念，用 1～8 个英文词，例如
   `fluid mosaic model`、`sodium potassium pump`、`mitosis diagram`。
   检索词要保留会改变机制的适用条件，例如真核核糖体组装和核孔输出用
   `eukaryotic ribosome biogenesis`，避免搜到细菌核糖体。
   检索词不要包含课件名、个人信息、原话或网址。纯计算、只有符号推导或图不会增加信息时省略。
   正文照常讲清楚，这一行只给程序读取。"""


def build_ask_prompt(page_text: str, selection: str, question: str,
                     history: list[dict], page: int,
                     forced: bool | None = None, *, extra_stall: bool = False,
                     has_selection: bool = False) -> str:
    hist = ""
    if history:
        recent = history[-4:]
        remaining = 1800
        rows = []
        for h in reversed(recent):
            text = (h.get("text") or "").strip()
            size = min(len(text), remaining // (len(recent) - len(rows)))
            who = "学生" if h.get("role") == "user" else "之前的讲解（待核对）"
            rows.append(f"- {who}：{text[:size]}" + ("…" if size < len(text) else ""))
            remaining -= size
        hist = "\n【本位置最近的问答】\n" + "\n".join(reversed(rows))
        older = history[:-4][-6:]
        if older:
            excerpts = [("学生：" if h["role"] == "user" else "之前的讲解：")
                        + h["text"].replace("\n", " ")[:60] for h in older]
            hist += "\n【本位置更早的问答摘录，旧解释需核对】\n" + "\n".join(excerpts)
    stalls = int(extra_stall) + sum(1 for h in history if h.get("role") == "user" and h.get("stall"))
    asks = consecutive_asks(history)
    if forced is None:
        forced = asks >= ASK_CAP
    kind = classify_question(question)
    if kind == "fact":
        kind_block = ("【这一问的类型】事实 / 术语 / 查证类 —— "
                      "**先把答案讲清楚**；他的前提要是错了，**第一句就纠正**。"
                      "**不许用反问代替回答。**")
    else:
        kind_block = ("【这一问的类型】为什么 / 怎么做 / 取舍类 —— "
                      "保留引导，但**第一句必须先给方向**，不许只甩一句反问。")
    force_block = ""
    if forced:
        force_block = (f"⚠️ 【{FORCE_MARK}】：把答案讲全（前提错了一起纠正），"
                       "别再用反问挡着；末尾可以补一句反向验证。\n\n")
    sel = (selection or "").strip()
    sel_block = (f"\n【他框选的那一块 —— **这是他真正在问的地方，请以它为主**】\n{sel[:900]}\n"
                 if sel else ("\n（本次针对框选区域）\n" if has_selection else "\n（他没框选，只提了问题）\n"))
    return (f"{force_block}"
            f"【第 {page} 页原文（仅供背景）】\n"
            f"{(page_text or '')[:1200]}\n"
            f"{sel_block}\n"
            f"【他的提问】\n{question}\n"
            f"{hist}\n\n"
            f"{kind_block}\n\n"
            f"【他已经连续卡壳 {stalls} 次】\n"
            f"（达到 3 次就给完整讲解 + 反向验证问题）\n\n"
            f"【这一段对话你已经连续反问了 {asks} 轮】\n"
            f"（连续反问到 {ASK_CAP} 轮就必须给完整讲解 —— 这是硬要求）\n\n"
            f"请给出你这一轮要说的话。")


_ASK_LOCK = threading.Lock()
_ASK_IN_FLIGHT: set[tuple[str, str, str, int, str]] = set()
_STUDY_WRITE_LOCK = threading.Lock()
_REQUEST_ID = re.compile(r"[a-zA-Z0-9_-]{8,96}")


def kcs_flat(library_root: str, course: str, stem: str = "") -> list[dict]:
    """把知识点骨架摊平成列表（带上页码），给侧栏的「知识点」页用。"""
    import json as _json
    p = os.path.join(library_root, course, ".ledger", "kcs.json")
    if not os.path.isfile(p):
        return []
    try:
        d = _json.load(open(p, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    out: list[dict] = []
    for ch in d.get("chapters") or []:
        if stem and ch.get('id') != stem:
            continue
        for k in ch.get("kcs") or []:
            out.append({
                "id": k.get("id"), "label": k.get("label"),
                "page": k.get("page"), "part": k.get("part"),
                "type": k.get("type"), "importance": k.get("importance"),
                "hub": bool(k.get("is_hub")),
                "points": (k.get("points") or [])[:3],
                "questions": [q.get("q") for q in (k.get("questions") or []) if q.get("q")],
                "lecture": ch.get("label") or ch.get("id"),
            })
    out.sort(key=lambda x: (x.get("page") or 0))
    return out


def page_image(library_root: str, course: str, page: int, stem: str = "") -> str:
    """找第 N 页的页图绝对路径（从账本的 pages 记录里取，不猜文件名/扩展名）。"""
    led = os.path.join(library_root, course, ".ledger")
    src = os.path.join(led, "source.json")
    if not (os.path.isfile(src) and os.path.isdir(os.path.join(led, "pages"))):
        return ""
    try:
        with open(src, encoding="utf-8") as f:
            s = json.load(f).get("sources") or {}
        for source_stem, rec in s.items():
            if stem and source_stem != stem:
                continue
            slug = rec.get("slug") or ""
            pf = os.path.join(led, "pages", source_stem + ".json")
            if not (slug and os.path.isfile(pf)):
                continue
            with open(pf, encoding="utf-8") as f:
                d = json.load(f)
            for p in d.get("pages") or []:
                if int(p.get("no") or 0) == int(page):
                    img = p.get("image") or ""
                    if img:
                        full = os.path.join(library_root, course, "assets", slug, img)
                        if os.path.isfile(full):
                            return full
    except Exception:  # noqa: BLE001
        pass
    return ""


def frame_of(library_root: str, lesson: str, page: int,
              rect, course: str = "") -> tuple:
    """把「这次提问该用哪个框」凑齐 —— 客户端没带就**回账本捞**。

    ★ 实测事故（生物 第 32 页，7 轮全中）：这一次的 rect 没送到服务端 →
    `read_region` 压根没跑 → AI 只看得到整页文字。它把「这个图在说什么」
    答成了正文那一段，还编出「图上根本没画 PI3K」（而图上明明写着「PI3 激酶」），
    甚至自己承认「我这边拿不到图片」。可账本里那个框一直躺着（marks 有 p 和 r）。

    客户端（lesson_html.py 的 sendQ）从代码看**是会带 rect 的**，静态读不出它为什么丢 ——
    所以**在唯一汇聚点兜底**：ask_once 是所有入口的必经之路
    （侧栏输入 / 编辑器「问这个」/ 专题评审），一处兜底覆盖全部调用方。

    返回 `(course, rect)`；捞不到就 rect=None（保持原行为，不硬塞）。
    """
    if not course:
        # lesson id 的形状是 `<课程>:<stem>:<部分>:<课型>`（与 study.stem_of 同一口径）
        course = (lesson or "").split(":")[0]
    if isinstance(rect, list) and len(rect) == 4:
        return course, rect
    if not (lesson and page):
        return course, None
    try:
        ms = study.marks_of(library_root, lesson)
    except Exception:  # noqa: BLE001 - 账本坏了不该让追问整条断掉
        return course, None
    for m in reversed(ms):      # marks_of 已按 (页, 时间) 排好，倒着走 = 这一页最近的框
        if int(m.get("p") or 0) != int(page):
            continue
        r = m.get("r")
        if isinstance(r, list) and len(r) == 4:
            return course, [float(v) for v in r]
    return course, None


def crop_region(library_root: str, course: str, page: int, rect: list,
                stem: str = "") -> tuple:
    """把当前页/选区裁成一张本地 PNG，供订阅模型直接看图。

    返回 ``(裁图路径, 原页路径, box, 说明)``；失败时路径为空、说明可读。
    API 通道仍走 read_region 的视觉转写，这里只负责裁图（不调模型）。
    """
    if not (isinstance(rect, list) and len(rect) == 4) or not page:
        return "", "", None, "没有框选区域"
    full = page_image(library_root, course, page, stem)
    if not full:
        return "", "", None, "找不到这一页的页图"
    try:
        from PIL import Image                      # noqa: PLC0415
        im = Image.open(full)
        w, h = im.size
        x, y, bw, bh = [float(v) for v in rect]
        box = (max(0, int(x / 100 * w)), max(0, int(y / 100 * h)),
               min(w, int((x + bw) / 100 * w)), min(h, int((y + bh) / 100 * h)))
        if box[2] - box[0] < 8 or box[3] - box[1] < 8:
            return "", full, None, "框太小了"
        crop = im.crop(box)
        tmp_dir = os.path.join(library_root, course, "study", "crops")
        os.makedirs(tmp_dir, exist_ok=True)
        import hashlib
        from ledger import sha256_file
        source_tag = sha256_file(full)[:16]
        cp = os.path.join(tmp_dir, f"{source_tag}_p{page}_{box[0]}_{box[1]}_{box[2]}_{box[3]}.png")
        if not os.path.isfile(cp):
            crop.save(cp)
        return cp, full, box, ""
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return "", full, None, f"裁剪失败：{type(e).__name__}: {e}"


def read_region(library_root: str, course: str, page: int, rect: list,
                page_text: str, question: str, stem: str = "", single_attempt: bool = False) -> dict:
    """**把框里那一小块裁出来，交给视觉模型读**。

    用户原话：「问的确实很好，**但你的问题和我的划线没关系啊**」。

    根因：他画的框在程序眼里只是**图片上的四个百分比数字** ——
    「框里是什么」程序根本不知道，所以只能拿整页文字去问，自然跟他的框对不上。
    隔壁 deepreader 早就是这么解的（裁剪 → 视觉模型），这里直接复用它的
    `VisionClient.explain_region()`，不重写。

    失败一律返回 `{"ok": False, ...}` —— 读不出来不该让追问整条断掉。
    """
    cp, full, box, why = crop_region(library_root, course, page, rect, stem)
    if not cp:
        return {"ok": False, "msg": why}

    try:
        # ★ 必须**先**拿 settings —— 这一步会把真源 ppt-deepreader 加进 sys.path。
        #   反过来先 import `src.vision` 会 ModuleNotFoundError（实测踩到：
        #   "读框里内容"整条静默失败，AI 只能拿整页文字瞎问）。
        settings = engine.settings()
        vc = engine.vision_client(settings)
        if single_attempt:
            from dataclasses import replace
            vc._llm.settings = replace(vc._llm.settings, llm_retries=0)
        if not vc.enabled:
            return {"ok": False, "msg": "没有配置视觉后端（读不了框里的内容）"}
        def load():
            r = vc.explain_region(cp, page_text=page_text[:1500],
                question="只转写可见文字、公式和标记，描述箭头、方向与位置；具体学习问题由下一步回答。", page_no=page)
            return {"ok": True,
                "transcript": (r.get("transcript") or "").strip(),
                "latex": (r.get("latex") or "").strip(),
                "explanation": (r.get("explanation") or "").strip()}
        result=visual_cache.read(os.path.join(library_root,course),full,box,
            settings.vision.model if hasattr(settings,'vision') else 'fixture',page_text[:1500],load)
        return {**result,'crop':cp}
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return {"ok": False, "msg": f"{type(e).__name__}: {e}"}


def _thread_rows(rows, tid, page=None, revision=""):
    for row in rows:
        row_page = row.get("p") or 0
        if (row.get("tid") or f"@p{row_page}") != tid or (page is not None and row_page != page):
            continue
        version = (row.get("context") or {}).get("revision")
        if version and revision and version != revision:
            continue
        yield row


def _history(rows):
    result = []
    for row in rows:
        question = (row.get("q") or "").strip()
        answer = (row.get("a") or "").strip()
        if not question or not answer:
            continue
        result.append({"role": "user", "text": question,
                       "stall": bool(row.get("stall")) or is_stall(question)})
        result.append({"role": "assistant", "text": answer,
                       "gave": bool(row.get("gave_answer"))})
    return result


def seed_hist(library_root: str, lesson: str, tid: str, page: int | None = None) -> list[dict]:
    """旧入口也使用账本中的已完成问答。"""
    return _history(_thread_rows(study.ladder_of(library_root, lesson), tid, page)) if tid else []


_COMPARE_PAGES = re.compile(r"比较|对比|相比|对照|结合|联系|区别|有什么不同|一样吗|相同吗")
_REFERENCED_PAGES = re.compile(r"上(?:一)?页|下(?:一)?页|前一页|后一页|第\s*(\d{1,5})\s*页")
_IMAGE_QUESTION = re.compile(r"原图|图[中里上]|这[张幅]图|截图|箭头|线条|图示|图例|手写|上标|下标|符号|公式|式子|等号|标注|框内|看图|画面|颜色")


def _referenced_text(question, page, pages):
    if not _COMPARE_PAGES.search(question):
        return ""
    requested = []
    for match in _REFERENCED_PAGES.finditer(question):
        number = int(match[1]) if match[1] else page + (-1 if match[0][0] in "上前" else 1)
        if number != page and number not in requested:
            requested.append(number)
    by_page = {row["no"]: row for row in pages}
    return "\n".join(f"第 {number} 页原文：{str(by_page[number].get('text') or '')[:360] or '该页没有可读文字'}"
                     for number in requested[:2] if number in by_page)


@billing.tracked('问答')
def ask_once(library_root: str, payload: dict) -> dict:
    """回答本页或本选区的一个问题。兼容缺少新请求字段的旧入口。"""
    lesson = str(payload.get("lesson") or "")
    course = str(payload.get("course") or "").strip() or lesson.split(":")[0]
    question = str(payload.get("question") or "").strip()
    try:
        page = int(payload.get("page") or 0)
        cdir = str(selfstudy.course_dir(library_root, course)) if course else library_root
    except (ValueError, OSError, TypeError):
        return {"ok": False, "msg": "课程或页码不正确"}
    if course and lesson and lesson.split(":")[0] != course:
        return {"ok": False, "msg": "课程与对话不一致，请重新打开原课件"}
    if not question:
        return {"ok": False, "msg": "空回复"}
    sid = str(payload.get("session") or "default")
    tid = str(payload.get("tid") or "").strip() or f"{sid}:p{page}"
    request_id = str(payload.get("request_id") or "")
    if request_id and not _REQUEST_ID.fullmatch(request_id):
        return {"ok": False, "msg": "提问标识不正确，请重新发送"}
    key = (os.path.normcase(os.path.abspath(cdir)), lesson, tid, page,
           '' if tid.startswith('branch:') else request_id)
    with _ASK_LOCK:
        if key in _ASK_IN_FLIGHT:
            return {"ok": False, "code": "ask_pending", "msg": "这条提问仍在回答，请稍后查看本页"}
        _ASK_IN_FLIGHT.add(key)
    try:
        return _ask_page(library_root, cdir, course, lesson, page, tid, question, request_id, payload)
    finally:
        with _ASK_LOCK:
            _ASK_IN_FLIGHT.discard(key)


def _ask_page(library_root, cdir, course, lesson, page, tid, question, request_id, payload):
    selection = str(payload.get("selection") or "")
    page_text = str(payload.get("page_text") or "")
    stem = study.stem_of(lesson)
    revision = ""
    source_digest = ""
    pages = []
    try:
        root, rec, data = selfstudy.source(library_root, course, stem)
    except (ValueError, OSError, KeyError, TypeError):
        pass  # 旧静态页仍可使用已包含的页文。
    else:
        pages = data["pages"]
        current = next((row for row in pages if row["no"] == page), None)
        if current is None:
            return {"ok": False, "msg": "页码不在这份课件中，请重新打开课件"}
        page_text = str(current.get("text") or "")
        image_name = current.get("image")
        image_hash = ""
        if image_name and rec.get("slug"):
            try:
                image_path = selfstudy.contained(root, "assets", rec["slug"], image_name)
                if image_path.is_file():
                    image_hash = sha256_file(str(image_path))
            except (ValueError, OSError):
                pass
        revision = content_hash([rec.get("sha256"), data.get("sha256"), current, image_hash])
        source_digest = rec.get("sha256") or ""

    all_rows = study.ladder_of(cdir, lesson) if lesson else []
    rows = list(_thread_rows(all_rows, tid, page))
    import reader_branch
    try:
        branch, branch_rect = reader_branch.resolve(library_root, {**payload, 'course': course},
                                                     tid, page, revision, all_rows, rows)
    except (ValueError, OSError, KeyError) as exc:
        return {'ok': False, 'msg': str(exc)}
    _, rect = frame_of(cdir, lesson, page, branch_rect if branch else payload.get('rect'), course)
    if rect is None and page and course:
        rect = [0, 0, 100, 100]
    if branch:
        selection = branch['quote']
    active_bill = billing.CURRENT.get()
    if active_bill:
        active_bill.metadata.update(lesson=lesson, tid=tid, page=page)
        previous = next((r for r in reversed(rows) if r.get("q") == question and r.get("billing_id")), None)
        if previous:
            active_bill.reuse(previous["billing_id"])
    input_fields = [question, rect, payload.get('attach_image'), payload.get('learning_mode')]
    if branch:
        input_fields.append(branch)
    inputs = content_hash(input_fields)
    if request_id:
        previous = next((row for row in reversed(rows)
                         if (row.get("context") or {}).get("request_id") == request_id), None)
        if previous:
            meta = previous["context"]
            if meta.get("inputs") != inputs:
                return {"ok": False, "msg": "这条提问已处理，请重新发起修改后的问题"}
            return {"ok": True, "text": previous["a"], "tid": tid, "saved": True,
                    "turn_key": study.turn_key(previous),
                    "visual_context": meta.get("visual") or {},
                    "img_query": meta.get("img_query") or "",
                    "reader_figure": meta.get("reader_figure", False),
                    "page_source": meta.get("page_source"), "replayed": True}
    # 老记录此前没有材料指纹，继续按原页接续。新版记录过期后仍可留在账本中。
    versions = {(row.get("context") or {}).get("revision") for row in rows} - {None, ""}
    if revision and (versions - {revision}):
        rows = [row for row in rows if (row.get("context") or {}).get("revision") == revision]
    if payload.get("rect") is not None:
        rows = [row for row in rows if not row.get("rect") or row["rect"] == rect]
    hist = _history(rows[-12:])
    backend = engine.backend_of(payload)
    ok, why = engine.available(backend)
    if not ok:
        return {"ok": False, "code": "ai_config", "channel": backend,
                "msg": f"GPT 订阅暂不可用：{why}"}

    page_picture = ""
    attachment = payload.get("attach_image")
    attach_image = attachment is not False
    if attachment == "auto":
        attach_image = not rows or bool(_IMAGE_QUESTION.search(question))
    region = {"ok": False, "omitted": not attach_image,
              "msg": "本轮仅发送文字" if not attach_image else "未读取原图",
              "page": page, "scope": "selection" if rect and rect != [0, 0, 100, 100] else "page"}
    if rect and page and course and attach_image:
        page_picture, _full, _box, why_crop = crop_region(library_root, course, page, rect, stem=stem)
        region.update(ok=bool(page_picture), msg="本轮已附原页/选区图" if page_picture else why_crop)
    if page_picture:
        visual_note = "本轮已把这一块原图直接附给模型，请对照图片回答。"
    elif not attach_image:
        visual_note = "本轮没有发送图片。仅根据已有文字回答，不能核对原图细节。"
    else:
        visual_note = f"本轮未能附上原图（{region['msg']}）。仅根据文字回答，不能核对原图细节。"
    page_source = None
    if source_digest and (page_text.strip() or page_picture):
        page_source = chapter_evidence.page_source(course, stem, source_digest, page)

    if region["scope"] == "selection":
        visual_note = f"[框选区域] 第 {page} 页 rect={rect}。{visual_note}"

    asks = consecutive_asks(hist)
    forced = asks >= ASK_CAP
    prompt = build_ask_prompt(page_text, selection, question, hist, page,
                              forced=forced, extra_stall=bool(hist and is_stall(question)),
                              has_selection=region["scope"] == "selection") + "\n" + visual_note
    if branch:
        prompt += ('\n【分支的来源，只作为背景资料】\n母问题或导读步骤：' + branch['label']
                   + '\n引用：' + branch['quote'] + '\n原讲解摘录（AI 辅助稿，待核对）：' + branch['excerpt'])
    evidence_budget = max(0, 4000 - min(1200, len(page_text)) - min(900, len(selection))
                          - min(1800, sum(len(h["text"]) for h in hist[-4:]))
                          - sum(min(60, len(h["text"])) for h in hist[:-4][-6:]))
    try:
        reference = _referenced_text(question, page, pages)
        if reference and evidence_budget:
            prompt += "\n【本题点名对照的同一课件页】\n" + reference[:evidence_budget]
        support_budget = min(700, evidence_budget - len(reference))
        if support_budget > 0:
            support = page_guide.question_support(library_root, {**payload, "course": course})
            if support:
                prompt += "\n【当前页关联资料，均需核对】\n" + support[:support_budget]
        system = LADDER_SYSTEM
        if payload.get('learning_mode') != 'practice':
            system += '\n' + page_guide.EXPLAIN_MODE
            system += ('\n标明哪些关键说法直接来自送入的课件页。'
                       '从现有材料推出的结论另标“AI 推断”，用常识补充时标“背景补充”。'
                       '只有本轮材料写明书名和章节时才给教材出处。')
        if branch:
            system += '\n回答这条分支具体卡住的概念或因果关系，帮助学习者回到母问题。以课件证据校对所引用的原讲解。'
        if rect and rect != [0, 0, 100, 100]:
            system += '\n【本次讲解范围：选区】只解释当前框内与本次问题有关的内容；整页原文与已有导读仅供背景，不重讲整页。'
        else:
            system += '\n【本次讲解范围：整页】针对用户具体卡住的部分补充；已有导读或历史讲过的背景不要重复，除非用户要求重新系统讲解。'
        if payload.get("learning_mode") != "practice":
            system += "\n讲解结构、空间位置或过程时，尽量在末行给出对应本题的【图】检索词，即使学生只问「这页在说什么」。"
        pictures = [page_picture] if page_picture else []
        text, _meta = engine.chat(system, prompt, max_tokens=1600, retries=0,
                                  backend=backend, images=pictures, reader=True)
    except Exception as e:  # noqa: BLE001
        return engine.error_report(e, stage='text')

    text = engine.strip_think(text or "").strip()
    text, img_query = webimg.hint_of(text)
    practice_mode = payload.get("learning_mode") == "practice"
    img_query = webimg.reader_query(img_query) if text and not practice_mode else ""
    reviewed_figure = bool(text and not practice_mode and reader_figures.choose(
        source_digest, page, question, text, visual=region, rect=rect))
    stalls = int(bool(hist) and is_stall(question)) + sum(1 for h in hist if h.get("role") == "user" and h.get("stall"))
    # ★ 有没有"真的讲了"**看文本**，不看"这一轮是不是被强制要求讲" ——
    #   强制了它仍可能只反问一句，那种不能记成讲了（否则会做出背面是空的卡）。
    gave = bool(stalls >= 3 or wants_answer(question)
                or looks_like_explanation(text))
    persisted = False
    save_diagnostic_id = ""
    try:
        with _STUDY_WRITE_LOCK:
            study.append_ladder(cdir, lesson, page, question, text,
                                stalls=stalls, gave_answer=gave, tid=tid,
                                stall=is_stall(question), sel=selection, rect=rect,
                                context={"request_id": request_id, "inputs": inputs,
                                         "revision": revision, "visual": region,
                                         "page_source": page_source,
                                         **({"branch": branch} if branch else {}),
                                         **({"learning_mode": "practice"} if practice_mode else {}),
                                         **({"reader_figure": True} if reviewed_figure else {}),
                                         **({"img_query": img_query} if img_query else {})})
        persisted = True
    except Exception as error:  # noqa: BLE001 - preserve the generated answer
        save_diagnostic_id = engine.error_report(error, stage='save')['diagnostic_id']
    return {"ok": True, "text": text, "stalls": stalls, "tid": tid,
            "turn_key": 'r:' + request_id if request_id and persisted else '',
            "gave_answer": bool(gave), "turn": len(hist) + 2,
            "asks": asks, "forced": bool(forced), "kind": classify_question(question),
            "img_query": img_query if persisted else "",
            "reader_figure": bool(persisted and reviewed_figure),
            "channel": backend,
            "visual_context": region,
            "page_source": page_source,
            "saved": persisted,
            "save_diagnostic_id": save_diagnostic_id,
            "answer_key": hashlib.sha1(text.encode("utf-8")).hexdigest()}


_IMAGE_REQUEST_LOCK = threading.RLock()


def reader_figure(library_root: str, payload: dict) -> dict:
    """Find a reference for one saved reader answer, independently of the model response."""
    lesson, course = str(payload.get("lesson") or ""), str(payload.get("course") or "")
    tid, request_id = str(payload.get("tid") or ""), str(payload.get("request_id") or "")
    page = payload.get("page")
    empty = {"ok": False, "images": []}
    if (type(page) is not int or page < 1 or not tid or not _REQUEST_ID.fullmatch(request_id)
            or not study.stem_of(lesson) or lesson.split(":", 1)[0] != course):
        return empty
    cdir = str(selfstudy.course_dir(library_root, course))

    def saved_turn():
        return next((row for row in _thread_rows(study.ladder_of(cdir, lesson), tid, page)
                     if (row.get("context") or {}).get("request_id") == request_id), None)

    def saved_picture(question, answer_key):
        return next((item for item in study.images_of(cdir, lesson, page)
                     if item.get("tid") == tid and (item.get("request_id") == request_id or (
                         not item.get("request_id") and item.get("question") == question
                         and item.get("answer_key") == answer_key))), None)

    with _IMAGE_REQUEST_LOCK:
        turn = saved_turn()
        if not turn:
            return empty
        context = turn.get("context") or {}
        if context.get("learning_mode") == "practice":
            return empty
        answer_key = hashlib.sha1(turn["a"].encode("utf-8")).hexdigest()
        saved = saved_picture(turn["q"], answer_key)
        if saved:
            return {"ok": True, "images": [webimg.image_payload(course, saved)]}
        digest = reader_figures.digest_of(context)
        reference = reader_figures.choose(digest, page, turn["q"], turn["a"],
                                          visual=context.get("visual"), rect=turn.get("rect"))
        item = reader_figures.item_for(library_root, course, study.stem_of(lesson), digest, reference)
        query = webimg.reader_query(context.get("img_query") or "")
        if item is None and query:
            item = webimg.find_reader_image(query)
        if item is None:
            return empty
        item = {**item, "request_id": request_id, "question": turn["q"][:600],
                "answer_key": answer_key}
        with _STUDY_WRITE_LOCK:
            if saved_turn() != turn:
                return empty
            study.append_images(cdir, lesson, page, tid, query, [item])
            item = saved_picture(turn["q"], answer_key) or item
    return {"ok": True, "images": [webimg.image_payload(course, item)]}


@billing.tracked('辅助图搜索')
def find_question_image(library_root,payload):
    # 同时点两次时，后一次复用前一次结果，避免重复视觉费及覆盖图片账本。
    with _IMAGE_REQUEST_LOCK:
        return _find_question_image(library_root,payload)


def _find_question_image(library_root,payload):
    if payload.get('manual') is not True:
        # 读完全文后不自动生图/搜图：一张图可能吃掉几条订阅额度，必须用户主动点。
        return {'ok':False,'deferred':True,'images':[],'msg':'辅助图按需准备：请主动点 AI 生图或找参考图。'}
    course=str(payload.get('course') or '')
    root=str(selfstudy.course_dir(library_root,course))
    lesson=str(payload.get('lesson') or '');page=int(payload.get('page') or 0)
    tid=str(payload.get('tid') or '');question=str(payload.get('concept') or '')
    query=str(payload.get('query') or question).strip()[:200]
    answer=illustrations.answer_of(root,lesson,page,tid,question,str(payload.get('answer_key') or ''))
    if not answer:return {'ok':False,'images':[],'msg':'请先保存当前回答，再为这一轮准备辅助图。'}
    mode=payload.get('mode') or 'search'
    if mode=='import-subscription':
        got=subscription_images.import_image(root,question,answer,payload.get('data_url'),
              action=payload.get('action') or 'generate',metadata=payload.get('metadata'))
        images=[webimg.image_payload(course,it) for it in got['images']]
        study.append_images(root,lesson,page,tid,query,images)
        return {**got,'images':images,'msg':'订阅图片已导入本题；本次本地导入不调用付费模型。'}
    if mode in ('formula','page','subscription','gpt'):
        # 原生位图（公式重排 / 整页重做）只在普通 Chat 里有，仍准备手动交接。
        action={'formula':'formula','page':'page','subscription':'generate','gpt':'generate'}[mode]
        return subscription_images.prepare(question,answer,course,page,action)
    if mode=='render':mode='diagram'
    if mode=='generate':mode='diagram'
    if mode not in ('search','diagram'):
        return {'ok':False,'images':[],'msg':'不认识的图像任务'}
    backend=engine.backend_of(payload)
    if mode=='diagram' and billing.CURRENT.get():billing.CURRENT.get().label='生成示意图'
    def finder(cdir,cname,term,**kwargs):
        return webimg.find_images(cdir,cname,term,**kwargs,limit=1,gate=lambda *_:None)
    got=illustrations.find_for_answer(root,course,query,question,answer,force=payload.get('force') is True,
                                     finder=finder,mode=mode,backend=backend)
    images=[webimg.image_payload(course,it) for it in got.get('images',[])[:1]]
    if got.get('ok') and images:study.append_images(root,lesson,page,tid,query,images)
    return {**got,'images':images}


# ---------------------------------------------------------------- 账本写入

def record(path: str, kind: str, payload: dict, library_root: str) -> dict:
    """把一条交互直接写进账本 —— 页面不再需要"导出"这一步。"""
    lesson = str(payload.get("lesson") or "").strip()
    if not lesson:
        return {"ok": False, "msg": "缺 lesson"}
    with _STUDY_WRITE_LOCK:
        return _record_study(kind, payload, library_root, lesson)


def _record_study(kind: str, payload: dict, library_root: str, lesson: str) -> dict:
    data = study.load_study(library_root)
    if kind == "mark":
        if payload.get("new_box") is True:
            rec = data["lessons"].get(lesson) or {}
            key = study.mark_identity(payload.get("mark"))
            if key and rec.get("deleted_marks"):
                rec["deleted_marks"] = [m for m in rec["deleted_marks"]
                                        if study.mark_identity(m) != key]
        one = {"lesson": lesson, "mode": "survey",
               "exported_at": payload.get("at") or "",
               "marks": [payload.get("mark") or {}]}
        rep = study.import_export(library_root, data, one)
    elif kind == "grade":
        qid = str(payload.get("qid"))
        grade = str(payload.get("grade") or "")
        one = {"lesson": lesson, "mode": payload.get("mode") or "",
               "exported_at": payload.get("at") or "",
               "grades": {qid: grade}}
        rep = study.import_export(library_root, data, one)
        # ★ 错题本的 **A 档入口**（判据 ../../.ai-memory/mistakes-req.md Q3）：
        #   点 ❌/🤔 的**同时**落一条错题骨架。**不调模型**。
        #   记账失败不该让自评本身失败（自评已经进账本了），所以兜住异常。
        try:
            got = mistakes.auto_from_grade(library_root, lesson, qid, grade,
                                           at=str(payload.get("at") or ""))
            if got.get("created"):
                rep.append(f"[错题] 已进错题本（{got.get('state') or '待验证'}）"
                           f"：{got.get('id')}")
            elif got.get("changed"):
                rep.append(f"[错题] 已更新（{got.get('state')}）：{got.get('id')}")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    else:
        return {"ok": False, "msg": f"未知类型 {kind}"}
    study.save_study(library_root, data)
    return {"ok": True, "report": rep}


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "CoursePipeline/1.0"
    library_root = ""
    course = ""

    def handle_one_request(self):
        import ai_config
        token = ai_config.LIBRARY.set(self.library_root)
        try:
            return super().handle_one_request()
        finally:
            ai_config.LIBRARY.reset(token)

    def log_message(self, fmt, *args):  # noqa: A003
        pass          # 静音默认请求日志（太吵）

    # ---- 通用 ----
    def _send(self, code: int, body: bytes, ctype: str, *, filename: str = '') -> None:
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if filename:
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(filename, safe=''))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _json(self, data, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            return json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:  # noqa: BLE001
            return {}

    # ---- 静态 ----
    def _static(self, rel: str, root: str) -> None:
        """把 `<root>/<rel>` 发出去。**防目录穿越**（rel 里不许有 ..）。"""
        rel = posixpath.normpath(rel).lstrip("/")
        if rel.startswith("..") or os.path.isabs(rel):
            return self._json({"ok": False, "msg": "非法路径"}, 400)
        p = os.path.join(root, *rel.split("/"))
        if not os.path.isfile(p):
            generated = re.fullmatch(r"([^/]+)/assets/web/([a-f0-9]{40})(\.(?:svg|png|jpg|webp))", rel)
            if generated:
                course, sha, ext = generated.groups()
                cdir = os.path.join(root, course)
                if not webimg.restore_archived_image(cdir, sha, ext):
                    illustrations.rebuild_asset(cdir, sha)
        if not os.path.isfile(p):
            return self._json({"ok": False, "msg": "找不到 " + rel}, 404)
        ext = os.path.splitext(p)[1].lower()
        ctype = {".html": "text/html; charset=utf-8",
                 ".json": "application/json; charset=utf-8",
                 ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                 ".svg": "image/svg+xml", ".webp": "image/webp", ".gif": "image/gif",
                 ".css": "text/css; charset=utf-8",
                 ".js": "application/javascript; charset=utf-8"}.get(ext,
                                                                     "application/octet-stream")
        with open(p, "rb") as f:
            raw = f.read()
        if ext == '.html':
            text = raw.decode('utf-8', errors='replace')
            identity = re.search(r'data-lesson="([^"]+)"', text)
            if 'data-mode="survey"' in text and identity:
                lesson = html.unescape(identity.group(1))
                course = lesson.split(':')[0]
                stem = study.stem_of(lesson)
                canonical = f'{course}:{stem}:{stem}:survey'
                try:
                    # 服务中重开旧过课件链接也得到当前界面；不重写旧 HTML/账本。
                    body = selfstudy.render_reader(root, course, stem,
                                                   lesson='' if lesson == canonical else lesson)
                    return self._send(200, body.encode('utf-8'), ctype)
                except (ValueError, OSError):
                    pass
            import mathtext
            raw = mathtext.upgrade_generated_page(text).encode('utf-8')
        self._send(200, raw, ctype)

    def _home(self) -> None:
        """续学、选课只需账本；服务状态按需在更多页探测。"""
        d = workbench.home_data(self.library_root)
        body = workbench.render_home(d)
        self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")

    def _courses(self, filt: str = "", query: str = "") -> None:
        """我的课程（全部）。筛选用 URL + 服务端过滤 —— 关掉 JS 也能用。"""
        ok, _why = ui.engine_state()
        from concept_search import render as concept_results
        concepts = concept_results(self.library_root, query) if query.strip() and not filt else ""
        body = workbench.render_courses(workbench.scan(self.library_root),
                                        filt, query, engine_ok=ok, concept_html=concepts)
        self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")

    def _generate(self) -> None:
        """课程设计向导页面（AI 访谈 → 答案表 → 提示词 md）。"""
        scan = workbench.scan(self.library_root)
        subjects = sorted({s["subject"] for s in scan.get("shelves") or []
                           if s["subject"] not in ("专题", "AI 生成课程")}
                          | {c["name"] for c in scan["courses"]})
        ok, why = ui.engine_state()
        body = design_ui.render_page(self.library_root, bool(ok), why, subjects)
        self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")

    def _design_download(self, query: str) -> None:
        """下载已生成的提示词 md；只允许 课程包/ 下的 .md。"""
        q = urllib.parse.parse_qs(query)
        name = (q.get("name") or [""])[0]
        try:
            filename, text = design.read_prompt(self.library_root, name)
        except ValueError as exc:
            return self._json({"ok": False, "msg": str(exc)}, 404)
        raw = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/markdown; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Content-Disposition",
                         "attachment; filename*=UTF-8''%s"
                         % urllib.parse.quote(filename, safe=""))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _topics(self) -> None:
        """专题学习（全部）。"""
        ok, _why = ui.engine_state()
        body = workbench.render_topics(workbench.scan(self.library_root),
                                       engine_ok=ok)
        self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")

    def _course(self, course: str) -> None:
        """一门课（学科）的页面：课程书 + 全部课件与课页入口。

        专题没有课页（单元页在 `/_t/…` 现渲染）—— 手输 `/_c/<专题>` 时
        直接给专题页，别让人看到一句"这门课还没有课页"就以为坏了。
        """
        st = workbench.course_stats(self.library_root, course)
        if st.get("kind") == "pack":
            body = coursepack_ui.render(self.library_root, course)
            return self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")
        if st.get("kind") == "topic":
            return self._topic(course)
        ok, _why = ui.engine_state()
        packs = []
        for entry in os.scandir(self.library_root):
            if entry.name.startswith(('.', '_')) or not os.path.isfile(os.path.join(entry.path, '.ledger', 'coursepack.json')):
                continue
            rec = workbench.course_stats(self.library_root, entry.name)
            if rec.get('kind') == 'pack' and rec['meta']['subject'] == course:
                packs.append(dict(kind='pack', name=entry.name, subject=course, stat=rec))
        body = workbench.render_subject(st, engine_ok=ok, packs=sorted(packs, key=lambda p: p['name']))
        self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")

    def _course_group(self, course: str, group: str) -> None:
        """学科下的一门课程（如 物理 / 大学物理）：课件卡片 + 这门课的对话。"""
        group = catalog.canonical_course(course, group, catalog.load_config(self.library_root))
        st = workbench.course_stats(self.library_root, course)
        if st.get("kind") == "topic":
            return self._topic(course)
        try:
            body = workbench.render_course_group(st, group)
        except KeyError as exc:
            return self._json({"ok": False, "msg": str(exc)}, 404)
        self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")

    def _courseware(self, course: str, group: str, stem: str,
                    query: str = "") -> None:
        """一份课件自己的页面：进度 + 全部 AI 对话段（按课件管理）。"""
        group = catalog.canonical_course(course, group, catalog.load_config(self.library_root))
        st = workbench.course_stats(self.library_root, course)
        try:
            body = workbench.render_courseware(st, group, stem, query=query)
        except KeyError as exc:
            return self._json({"ok": False, "msg": str(exc)}, 404)
        self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")

    def _topic(self, topic: str, unit: str = "") -> None:
        """专题页（8 周路线）与单元页。内容**从账本现渲染**，不落静态 HTML。"""
        try:
            ok0, _why0 = ui.engine_state()
            body = (topic_mod.render_unit(self.library_root, topic, unit, ok0)
                    if unit
                    else topic_mod.render_index(self.library_root, topic, ok0))
        except KeyError as e:
            return self._json({"ok": False, "msg": str(e)}, 404)
        self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")

    def course_root(self) -> str:
        return os.path.join(self.library_root, self.course) if self.course \
            else self.library_root

    # ---- 路由 ----
    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        try:
            if path == '/_aidd' or path.startswith('/_aidd/assets/'):
                import aidd_web
                return aidd_web.get(self, path)
            if path == reader_figures.CROP_PATH:
                params = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
                try:
                    image = reader_figures.page_crop(self.library_root, params)
                except (ValueError, KeyError, OSError, TypeError):
                    return self._json({"ok": False}, 404)
                return self._send(200, image, "image/jpeg")
            if path in ('/_figure', '/_figure/image.png', '/_figure/quiz.apkg'):
                import figure_quiz
                params = {k:v[0] for k,v in urllib.parse.parse_qs(parsed.query).items()}
                try:
                    if path == '/_figure':
                        body = figure_quiz.render(self.library_root, params)
                        return self._send(200, body.encode('utf-8'), 'text/html; charset=utf-8')
                    export = path.endswith('.apkg')
                    data = figure_quiz.download(self.library_root, params, export=export)
                    return self._send(200, data, 'application/octet-stream' if export else 'image/png',
                                      filename='原图识图-'+str(params.get('id',''))+'.apkg' if export else '')
                except (ValueError, OSError, ImportError) as exc:
                    message = ('Anki 导出组件未安装，请运行程序的 scripts/setup_vendor.py。'
                               if isinstance(exc, ImportError) else str(exc))
                    body = ui.page('原图识图', 'courses', '<p>'+ui.esc(message)+'</p><a href="/_figure">选择课件</a>')
                    return self._send(404, body.encode('utf-8'), 'text/html; charset=utf-8')
            if path == '/_drill/pack.json':
                query = urllib.parse.parse_qs(parsed.query)
                try:
                    pack = exercises.load_pack(self.library_root, query.get('course', [''])[0],
                                               query.get('stem', [''])[0])
                    if not pack:
                        raise ValueError('该章节还没有题集')
                except (ValueError, OSError) as exc:
                    return self._json({'ok': False, 'msg': str(exc)}, 404)
                return self._json(pack)
            if path == '/_drill':
                import drill
                params = {k: v[0] for k,v in urllib.parse.parse_qs(parsed.query).items()}
                try:
                    body = drill.render(self.library_root, params)
                except (ValueError, OSError) as exc:
                    body = ui.page('随时练', 'courses', '<p>' + ui.esc(exc) +
                                   '</p><a href="/_drill">选择其他章节</a>')
                    return self._send(404, body.encode('utf-8'), 'text/html; charset=utf-8')
                return self._send(200, body.encode('utf-8'), 'text/html; charset=utf-8')
            if path == '/_handouts':
                return handouts_ui.route(self, urllib.parse.parse_qs(parsed.query))
            if path == '/_chapter-material':
                key = (urllib.parse.parse_qs(parsed.query).get('id') or [''])[0]
                return chapter_materials.route(self, key)
            if chatgpt_chat.route(self, 'GET', path, urllib.parse.parse_qs(parsed.query)):
                return
            if practice.route(self, 'GET', path, urllib.parse.parse_qs(parsed.query)):
                return
            # 首页 = **学习工作台**（用户原话：「让我可以直接进入这个工作台，
            # 选择学习什么东西而不是全都要回归 DSH」）
            if path in ("/", "/index.html"):
                return self._home()
            if path == "/_more":
                ok, why = ui.engine_state()
                body = ui.tools_page(ok, why, ui.anki_open())
                return self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")
            if path in ('/api/study-video-media', '/api/study-video-frame'):
                try:
                    return video_materials.send_asset(self, self.library_root,
                        urllib.parse.parse_qs(parsed.query), frame=path.endswith('-frame'))
                except (ValueError, OSError) as exc:
                    return self._json({'ok': False, 'msg': str(exc)}, 404)
            if path == '/_generate' or path == '/_design':
                return self._generate()
            if path == '/_design/download':
                return self._design_download(parsed.query)
            if path in ('/_design/material', '/_design/notebook') or path.startswith('/_p/'):
                q = urllib.parse.parse_qs(parsed.query)
                val = lambda key: (q.get(key) or [''])[0]
                try:
                    if path == '/_design/material':
                        import mimetypes
                        file = design_materials.original(self.library_root, val('id'))
                        mime = mimetypes.guess_type(file.name)[0] or 'application/octet-stream'
                        if file.suffix in ('.txt', '.md', '.vtt', '.srt'):
                            mime = 'text/plain; charset=utf-8'
                        return video_materials.send_file(self, file, mime)
                    if path == '/_design/notebook':
                        raw = coursepack.notebook(self.library_root, val('course'), val('unit'))
                        self.send_response(200)
                        self.send_header('Content-Type', 'application/x-ipynb+json')
                        self.send_header('Content-Length', str(len(raw)))
                        self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" +
                                         urllib.parse.quote(val('unit') + '.ipynb', safe=''))
                        self.end_headers()
                        self.wfile.write(raw)
                        return
                    match = re.fullmatch(r'/_p/([^/]+)(?:/([^/]+))?', path)
                    if not match:
                        raise ValueError('课程地址无效')
                    body = coursepack_ui.render(self.library_root, match[1], match[2] or '')
                    return self._send(200, body.encode('utf-8'), 'text/html; charset=utf-8')
                except (ValueError, OSError) as exc:
                    return self._json({'ok': False, 'msg': str(exc)}, 404)
            if path == '/_import':
                q = urllib.parse.parse_qs(parsed.query)
                body = selfstudy_ui.render_import(workbench.scan(self.library_root)['courses'],
                                                  (q.get('course') or [''])[0],
                                                  (q.get('group') or [''])[0])
                return self._send(200, body.encode('utf-8'), 'text/html; charset=utf-8')
            reader = re.fullmatch(r'/_study/([^/]+)/([^/]+)', path)
            if reader:
                q = urllib.parse.parse_qs(parsed.query)
                try:
                    body = selfstudy.render_reader(self.library_root, *reader.groups(),
                                                   lesson=(q.get('lesson') or [''])[0],
                                                   exercise=(q.get('exercise') or [''])[0],
                                                   drill_mode=(q.get('drill') or [''])[0],
                                                   source_sha256=(q.get('source_sha256') or [''])[0],
                                                   exercise_from=(q.get('exercise_from') or [''])[0])
                except ValueError as exc:
                    return self._json({'ok': False, 'msg': str(exc)}, 400)
                return self._send(200, body.encode('utf-8'), 'text/html; charset=utf-8')
            exercise_page = re.fullmatch(r'/_exercises/([^/]+)/([^/]+)', path)
            if exercise_page:
                q = urllib.parse.parse_qs(parsed.query)
                try:
                    body = exercises.render_page(self.library_root, *exercise_page.groups(),
                        section=(q.get('section') or [''])[0],
                        kind=(q.get('kind') or [''])[0], query=(q.get('q') or [''])[0],
                        focus=(q.get('focus') or [''])[0], review=(q.get('review') or [''])[0])
                except (ValueError, OSError) as exc:
                    return self._json({'ok': False, 'msg': str(exc)}, 404)
                return self._send(200, body.encode('utf-8'), 'text/html; charset=utf-8')
            if path == '/api/study-import':
                q = urllib.parse.parse_qs(parsed.query)
                job = selfstudy.JOBS.get((q.get('job') or [''])[0])
                return self._json(job or {'ok': False, 'msg': '导入任务不存在或服务已重启，请重新导入'},
                                  200 if job else 404)
            if path == "/api/home":
                return self._json({"ok": True,
                                   "home": workbench.home_data(self.library_root)})
            # 四栏导航的三个列表页（评估 §04：导航项都要是**真链接**，
            # 关掉 JS 也能走 —— 所以它们各有各的路由，不是一个页面里的 JS 切屏）
            if path == "/_c":
                q0 = urllib.parse.parse_qs(parsed.query)
                return self._courses((q0.get("f") or [""])[0],
                                     (q0.get("q") or [""])[0])
            # 书架三层：/_c/<学科> → /_c/<学科>/<课程> → /_c/<学科>/<课程>/<课件>
            m3 = re.match(r"^/_c/([^/]+)/([^/]+)/([^/]+)$", path)
            if m3:
                q3 = urllib.parse.parse_qs(parsed.query)
                return self._courseware(urllib.parse.unquote(m3.group(1)),
                                        urllib.parse.unquote(m3.group(2)),
                                        urllib.parse.unquote(m3.group(3)),
                                        (q3.get("q") or [""])[0])
            m2 = re.match(r"^/_c/([^/]+)/([^/]+)$", path)
            if m2:
                return self._course_group(urllib.parse.unquote(m2.group(1)),
                                          urllib.parse.unquote(m2.group(2)))
            m0 = re.match(r"^/_c/([^/]+)$", path)
            if m0:
                return self._course(urllib.parse.unquote(m0.group(1)))
            if path == "/_t":
                return self._topics()
            if path == "/_m":
                f0 = (urllib.parse.parse_qs(parsed.query).get("f") or [""])[0]
                ok0, why0 = ui.engine_state()
                body = mistakes_html.render_page(self.library_root, "", f0,
                                                 engine_ok=ok0, engine_why=why0)
                return self._send(200, body.encode("utf-8"),
                                  "text/html; charset=utf-8")
            # ❌ 错题本总表页（判据 ../../.ai-memory/mistakes-req.md Q7）：
            #   「我的错题」跨讲次的一本书；`?f=` 是筛选（服务端过滤，关掉 JS 也能用）。
            m0m = re.match(r"^/_m/([^/]+)$", path)
            if m0m:
                f0 = (urllib.parse.parse_qs(parsed.query).get("f") or [""])[0]
                ok0, why0 = ui.engine_state()
                body = mistakes_html.render_page(
                    self.library_root, urllib.parse.unquote(m0m.group(1)), f0,
                    engine_ok=ok0, engine_why=why0)
                return self._send(200, body.encode("utf-8"), "text/html; charset=utf-8")
            # 专题：`/_t/<专题>` = 8 周路线；`/_t/<专题>/<W3>` = 单元页（Q6 的五步）
            m0t = re.match(r"^/_t/([^/]+)/([^/]+)$", path)
            if m0t:
                return self._topic(urllib.parse.unquote(m0t.group(1)),
                                   urllib.parse.unquote(m0t.group(2)))
            m0t = re.match(r"^/_t/([^/]+)$", path)
            if m0t:
                return self._topic(urllib.parse.unquote(m0t.group(1)))
            if path == '/api/health':
                # 启动器的就绪检查不依赖模型配置、Anki、课程账本或外网。
                return self._json({'ok': True, 'service': 'course-pipeline', 'protocol': 1,
                                   'pid': os.getpid(), 'library': self.library_root})
            if path == "/api/ping":
                import codex_cli
                ok, why = engine.available()
                return self._json({"ok": True, "engine": ok, "why": why,
                                   "backend": engine.backend_of({}),
                                   "model": engine.model_name(),
                                   "codex_prepared": codex_cli.reader_ready(),
                                   "reader_effort": codex_cli.READER_EFFORT,
                                   "library": self.library_root})
            # 「我问过 AI 的」—— 用户问「我在哪里查看我和 ai 的交互和反问呢」
            if path == "/api/ladder":
                q = urllib.parse.parse_qs(parsed.query)
                course2 = (q.get("course") or [self.course or ""])[0]
                lesson2 = (q.get("lesson") or [""])[0]
                root2 = os.path.join(self.library_root, course2) if course2 \
                    else self.library_root
                return self._json({"ok": True,
                                   "ladder": study.ladder_of(root2, lesson2)})
            # 账本里的**框**（课件标记）—— 页面打开时读回来画上。
            # 评审结论 A2：以前框只存在浏览器 localStorage，换浏览器/清缓存就全没了，
            # 而右边的对话还在（对话在账本里）→「对话在，但不知道当时框的是哪儿」。
            if path == "/api/marks":
                q = urllib.parse.parse_qs(parsed.query)
                course4 = (q.get("course") or [self.course or ""])[0]
                lesson4 = (q.get("lesson") or [""])[0]
                root4 = os.path.join(self.library_root, course4) if course4 \
                    else self.library_root
                return self._json({"ok": True,
                                   "marks": study.marks_of(root4, lesson4),
                                   "deleted_marks": study.deleted_marks_of(root4, lesson4)})
            # 子对话：用户原话「我希望制作成**子对话**的形式……可以之后再调出来读」。
            # 同一段对话的来回拼回一起，连标题（第一个问题）和轮数一起给出去。
            if path == '/api/budget':
                return self._json({'ok':True,'budget':billing.status(self.library_root)})
            if path == "/api/threads":
                q = urllib.parse.parse_qs(parsed.query)
                course3 = (q.get("course") or [self.course or ""])[0]
                lesson3 = (q.get("lesson") or [""])[0]
                root3 = os.path.join(self.library_root, course3) if course3 \
                    else self.library_root
                page_filter = (q.get("page") or [""])[0]
                if page_filter and not page_filter.isdecimal():
                    return self._json({"ok": False, "msg": "页码不正确"}, 400)
                threads3 = study.threads_of(root3, lesson3, page=int(page_filter) if page_filter else None)
                costs=billing.receipts(self.library_root)
                for thread3 in threads3:
                    for turn3 in thread3["turns"]:
                        turn3['billing']=costs.get(turn3.get('billing_id') or '')
                        turn3["images"] = [webimg.image_payload((thread3.get("lesson") or "").split(":")[0], it)
                                           for it in turn3.get("images") or []]
                return self._json({"ok": True, "threads": threads3})
            # ★ 用 `/c/<课>/…` **镜像课程目录结构**，页面里的相对路径才成立。
            #   实测事故：原来页面在 `/lessons/<课>/x.html`、图是 `../assets/…`，
            #   浏览器解析成 `/lessons/assets/…`，而路由是 `/assets/<课>/…` ——
            #   对不上，于是**课件图全部加载失败**（整页最要紧的那块是空白）。
            #   镜像之后：/c/生物/lessons/x.html 里的 ../assets/… → /c/生物/assets/… ✓
            m = re.match(r"^/c/([^/]+)/(.+)$", path)
            if m:
                return self._static(f"{m.group(1)}/{m.group(2)}", self.library_root)
            # 错题本（判据 ../../.ai-memory/mistakes-req.md）：跨讲次的**一本书**，
            # 所以 course 缺省时按库根扫（每门课各一份 .ledger/mistakes.json）。
            if path == "/api/mistakes":
                q = urllib.parse.parse_qs(parsed.query)
                c9 = (q.get("course") or [self.course or ""])[0]
                lesson9 = (q.get("lesson") or [""])[0]
                root9 = os.path.join(self.library_root, c9) if c9 \
                    else self.library_root
                return self._json({"ok": True,
                                   "mistakes": mistakes.list_of(root9, lesson9),
                                   "counts": mistakes.counts(root9, lesson=lesson9)})
            # 侧栏「知识点」页要用：这门课的知识点骨架（含页码，点了能跳回那一页）
            if path == "/api/kcs":
                q = urllib.parse.parse_qs(parsed.query)
                c3 = (q.get("course") or [self.course or ""])[0]
                lesson3 = (q.get('lesson') or [''])[0]
                return self._json({"ok": True, "kcs": kcs_flat(self.library_root, c3,
                                                              study.stem_of(lesson3))})
            # 兼容旧链接（/lessons/<课>/<文件> 与 /assets/<课>/<路径>）
            m = re.match(r"^/lessons/([^/]+)/(.+)$", path)
            if m:
                return self._static(f"{m.group(1)}/lessons/{m.group(2)}",
                                    self.library_root)
            m = re.match(r"^/assets/([^/]+)/(.+)$", path)
            if m:
                return self._static(f"{m.group(1)}/assets/{m.group(2)}",
                                    self.library_root)
            return self._json({"ok": False, "msg": "未知接口"}, 404)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            if not path.startswith('/api/'):
                message = html.escape(f'{type(exc).__name__}: {exc}')
                retry = html.escape(self.path, quote=True)
                body = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                        '<title>学习库页面暂不可用</title><style>body{font:16px/1.8 sans-serif;'
                        'max-width:800px;margin:40px auto;padding:20px}pre{white-space:pre-wrap;'
                        'overflow-wrap:anywhere}</style><h1>这个页面暂时无法读取</h1>'
                        '<p>本次读取失败未修改原文件。可以先返回书架使用其他课程。</p>'
                        '<p><a href="/">返回书架</a> · <a href="' + retry + '">重新读取</a></p>'
                        '<details><summary>查看原始错误</summary><pre>' + message
                        + '</pre></details></html>')
                return self._send(503, body.encode('utf-8'), 'text/html; charset=utf-8')
            return self._json({"ok": False, "msg": f"{type(exc).__name__}: {exc}"}, 500)

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path.startswith('/api/aidd/'):
            import aidd_web
            return aidd_web.post(self, path)
        if path in ('/api/exercise-mark', '/api/drill', '/api/drill-update', '/api/figure-quiz',
                    '/api/reader-figure'):
            origin = self.headers.get('Origin')
            sheet_form = path == '/api/drill' and self.headers.get_content_type() == 'application/x-www-form-urlencoded'
            if ((origin and urllib.parse.urlsplit(origin).netloc != self.headers.get('Host'))
                    or self.headers.get('Sec-Fetch-Site') == 'cross-site'
                    or (sheet_form and not origin and self.headers.get('Sec-Fetch-Site') != 'same-origin')
                    or (not sheet_form and self.headers.get_content_type() != 'application/json')):
                return self._json({'ok': False, 'msg': '请从学习库页面提交'}, 403)
            try:
                limit = {'/api/drill-update': 13*1024*1024, '/api/drill': 65536}.get(path, 8192)
                if not 0 < int(self.headers.get('Content-Length') or 0) <= limit:
                    return self._json({'ok': False, 'msg': '标记请求大小不符'}, 400)
                if sheet_form:
                    raw = self.rfile.read(int(self.headers['Content-Length'])).decode('utf-8')
                    fields = urllib.parse.parse_qs(raw, keep_blank_values=True, max_num_fields=30)
                    mark = {k: values[0] for k, values in fields.items()}
                    mark.update(surface='sheet', text=''.join(fields.get('choice', ())) or mark.get('text', ''))
                else:
                    mark = self._body()
                if not isinstance(mark, dict):
                    raise ValueError('标记格式不正确')
                if path == '/api/reader-figure':
                    return self._json(reader_figure(self.library_root, mark))
                if path == '/api/drill':
                    import drill
                    result = drill.act(self.library_root, mark)
                    if sheet_form and result['ok']:
                        self.send_response(303)
                        self.send_header('Location', exercises.url(mark['course'], mark['stem'], mark['qid']))
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    if sheet_form:
                        return self._json({'ok': False, 'msg': '本题已有新记录，请返回并刷新后核对。'}, 409)
                    return self._json(result)
                if path == '/api/figure-quiz':
                    import figure_quiz
                    return self._json(figure_quiz.act(self.library_root, mark))
                if path == '/api/drill-update':
                    return self._json(exercises.publish_revision(self.library_root, mark.get('course'),
                                      mark.get('stem'), mark.get('pack'), mark.get('expected')))
                return self._json(exercise_marks.save(self.library_root, mark.get('course'),
                    mark.get('stem'), mark.get('qid'), mark.get('status')))
            except (ValueError, OSError) as exc:
                return self._json({'ok': False, 'msg': str(exc)}, 400)
        if path in ('/api/design-material', '/api/design-link', '/api/design-prompt',
                    '/api/pack-preview', '/api/pack-import', '/api/pack-answer', '/api/pack-notebook'):
            return self._course_design_post(path)
        if chatgpt_chat.route(self, 'POST', path):
            return
        if practice.route(self, 'POST', path):
            return
        if path.startswith('/api/study-'):
            return self._selfstudy_post(path)
        payload = self._body()
        course = str(payload.get("course") or self.course or "")
        try:
            if path=='/api/budget-opening':
                origin=self.headers.get('Origin')
                if origin and urllib.parse.urlparse(origin).netloc!=self.headers.get('Host'):
                    return self._json({'ok':False,'msg':'请从学习库页面操作'},403)
                return self._json(billing.set_opening(self.library_root,payload))
            if path == "/api/mark-del":
                origin = self.headers.get("Origin")
                if ((origin and urllib.parse.urlsplit(origin).netloc != self.headers.get("Host"))
                        or self.headers.get("Sec-Fetch-Site") == "cross-site"
                        or self.headers.get_content_type() != "application/json"):
                    return self._json({"ok": False, "msg": "请从学习库页面操作"}, 403)
                lesson = str(payload.get("lesson") or "").strip()
                root = os.path.realpath(self.library_root)
                course = course or lesson.partition(":")[0]
                if (not course or course in (".", "..") or "/" in course or
                        chr(92) in course or ":" in course or not lesson.startswith(course + ":")):
                    return self._json({"ok": False, "msg": "课件与课程不匹配"}, 400)
                course_root = os.path.realpath(os.path.join(root, course))
                if os.path.dirname(course_root) != root or not os.path.isdir(course_root):
                    return self._json({"ok": False, "msg": "课件与课程不匹配"}, 400)
                try:
                    with _STUDY_WRITE_LOCK:
                        n = study.delete_mark(course_root, lesson, payload.get("mark"))
                except ValueError as exc:
                    return self._json({"ok": False, "msg": str(exc)}, 400)
                return self._json({"ok": True, "removed": n})
            if path == "/api/mark":
                return self._json(record(path, "mark", payload,
                                         os.path.join(self.library_root, course)))
            if path == "/api/grade":
                return self._json(record(path, "grade", payload,
                                         os.path.join(self.library_root, course)))
            # 专题里「我交的设计」→ 账本。不落账本的话，毕业作品就没原料了（Q7）。
            if path == "/api/design":
                root6 = os.path.join(self.library_root, course) if course \
                    else self.library_root
                return self._json(study.save_answer(
                    root6, str(payload.get("lesson") or ""),
                    str(payload.get("qid") or "design"),
                    str(payload.get("text") or "")))
            # ③ 对账层：结构化设计稿（三段表）→ 账本。
            #    形状由 reconcile.SECTIONS 声明，存之前先 normalize ——
            #    账本里**不许长野字段**（页面多传的键一律丢掉）。
            if path == "/api/design-form":
                root7 = os.path.join(self.library_root, course) if course \
                    else self.library_root
                return self._json(study.save_form(
                    root7, str(payload.get("lesson") or ""),
                    str(payload.get("qid") or "design"),
                    reconcile.normalize(payload.get("form") or {})))
            # ③ 对账：拿**账本里那份**设计稿比靶子现扫的事实。**确定性，不调模型**。
            #    读账本而不是读页面传来的表单 —— 否则"对的是没保存的草稿"，口径就乱了。
            if path == "/api/reconcile":
                root8 = os.path.join(self.library_root, course) if course \
                    else self.library_root
                form8 = reconcile.normalize(study.form_of(
                    root8, str(payload.get("lesson") or ""),
                    str(payload.get("qid") or "design")))
                return self._json(reconcile.reconcile(
                    self.library_root, form8, str(payload.get("target") or "game")))
            # 🧪 跑靶子的一条检查（**只跑 targets.py 里白名单的命令**，跑完比对目录指纹）。
            #    带上 course 是为了让 library_root 一致；靶子目录从 <库>\.targets.json 解析。
            if path == "/api/check":
                return self._json(targets.run_check(
                    self.library_root, str(payload.get("target") or "game"),
                    str(payload.get("id") or "")))
            if path == "/api/design-chat":
                try:
                    return self._json(design.interview_reply(payload.get("messages")))
                except ValueError as exc:
                    return self._json({"ok": False, "msg": str(exc)})
            if path == "/api/design-summary":
                try:
                    return self._json(design.summarize(payload.get("messages")))
                except ValueError as exc:
                    return self._json({"ok": False, "msg": str(exc)})
            if path == "/api/topic-tutor":
                try:
                    origin = self.headers.get("Origin")
                    if origin and urllib.parse.urlparse(origin).netloc != self.headers.get("Host"):
                        return self._json({"ok": False, "msg": "请从学习库页面操作"}, 403)
                    return self._json(topic_tutor.respond(self.library_root, payload))
                except ValueError as exc:
                    return self._json({"ok": False, "msg": str(exc),'billing':getattr(exc,'billing',None)})
            if path == "/api/ask":
                # ★ 给 ask_once 的是**库根**（不是 <库>/<课程>）：页图那条路要它。
                #   账本目录由 ask_once 自己按 course 算（见它的说明）。
                #   实测事故：这里传过课程目录，导致"框里的图"静默读不出来。
                payload["course"] = course      # 让 self.course 兜底也能传进去
                return self._json(ask_once(self.library_root, payload))
            # ✨ AI 生成新课程（与「导入课件」是两个功能）：
            #   未配置模型时返回 needs_config，页面据此给配置说明，不假装能生成。
            if path == "/api/generate-course":
                try:
                    return self._json(generate.generate_course(self.library_root, payload))
                except ValueError as exc:
                    status = generate.status(self.library_root)
                    return self._json({"ok": False, "msg": str(exc),
                                       "needs_config": not status.get("ok"),
                                       "config_path": status.get("config_path") or ""})
            # 删掉一段对话 / 一轮来回（用户：「框能删、对话反而不能删，很奇怪」）。
            # 服务端**先备份再删**（见 study._backup_study）—— 账本删错了没法重建。
            if path in ("/api/thread-del", "/api/turn-del"):
                root5 = os.path.join(self.library_root, course) if course \
                    else self.library_root
                lesson5 = str(payload.get("lesson") or "")
                tid5 = str(payload.get("tid") or "")
                page5 = int(payload.get("page") or 0)
                if not (lesson5 and tid5):
                    return self._json({"ok": False, "msg": "缺 lesson/tid"})
                with _STUDY_WRITE_LOCK:
                    if path == "/api/thread-del":
                        n = study.delete_thread(root5, lesson5, tid5, page5)
                    else:
                        n = study.delete_turn(root5, lesson5, tid5,
                                              int(payload.get("index") or 0), page5)
                return self._json({"ok": bool(n), "removed": n,
                                   "msg": "" if n else "没找到那一段（可能已经删过了）"})
            # ★ 错题本（判据 ../../.ai-memory/mistakes-req.md）：
            #   带 id = 改一条（含 `review_result` 记一次复做）；不带 id = 手工新建（Q4）。
            #   **不调模型**：这一层全是确定性的。
            if path == "/api/mistake":
                rootA = os.path.join(self.library_root, course) if course \
                    else self.library_root
                midA = str(payload.get("id") or "").strip()
                if midA:
                    return self._json(mistakes.update_one(rootA, midA, payload))
                got = mistakes.add_manual(rootA, payload)
                if got.get("ok"):
                    # 新建也要算一条复做提醒 —— Q5：默认录入 + 1 天
                    got["counts"] = mistakes.counts(rootA)
                return self._json(got)
            # 删一条错题。服务端**先备份再删**（ledger.backup_file）——
            # 账本是唯一真相源，删错了没法重建。
            if path == "/api/mistake-del":
                rootB = os.path.join(self.library_root, course) if course \
                    else self.library_root
                return self._json(mistakes.delete_one(
                    rootB, str(payload.get("id") or "")))
            return self._json({"ok": False, "msg": "未知接口"}, 404)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._json({"ok": False, "msg": f"{type(exc).__name__}: {exc}",'billing':getattr(exc,'billing',None)}, 500)

    def _course_design_post(self, path):
        origin = self.headers.get('Origin')
        if ((origin and urllib.parse.urlsplit(origin).netloc != self.headers.get('Host'))
                or self.headers.get('Sec-Fetch-Site') == 'cross-site'):
            return self._json({'ok': False, 'msg': '请从学习库页面操作'}, 403)
        try:
            size = int(self.headers.get('Content-Length') or 0)
            if path == '/api/design-material':
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                name = (query.get('name') or [''])[0]
                row = design_materials.upload(self.library_root, name, self.rfile, size)
                return self._json({'ok': True, 'material': row})
            is_pack = path in ('/api/pack-preview', '/api/pack-import')
            if not 0 < size <= (coursepack.LIMIT if is_pack else 256 * 1024):
                return self._json({'ok': False, 'msg': '文件为空或超过大小限制'}, 413)
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError('上传不完整，请重试')
            if is_pack:
                return self._json(coursepack.accept(self.library_root, raw, confirm=path.endswith('-import')))
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('需要 JSON 请求')
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError('请求格式不正确')
            if path == '/api/design-link':
                row = design_materials.add_link(self.library_root, data.get('url'))
                return self._json({'ok': True, 'material': row})
            if path == '/api/design-prompt':
                return self._json(design.save_prompt(self.library_root, data.get('answers') or {},
                    materials=data.get('materials'), overwrite=data.get('overwrite') is True,
                    rename=data.get('rename') is True))
            if path == '/api/pack-answer':
                return self._json(coursepack_ui.submit_answer(self.library_root, data))
            return self._json(coursepack.save_notebook(self.library_root, data['course'], data['unit']))
        except (ValueError, OSError, KeyError, TypeError) as exc:
            return self._json({'ok': False, 'msg': str(exc)}, 400)

    def _selfstudy_post(self, path: str) -> None:
        try:
            origin = self.headers.get('Origin')
            if origin and urllib.parse.urlparse(origin).netloc != self.headers.get('Host'):
                return self._json({'ok': False, 'msg': '请从学习库页面操作'}, 403)
            n = int(self.headers.get('Content-Length') or 0)
            limit = selfstudy.MAX_UPLOAD if path == '/api/study-import' else 256 * 1024
            if n <= 0 or n > limit:
                return self._json({'ok': False, 'msg': '文件或请求为空或超过大小限制'}, 413)
            raw = self.rfile.read(n)
            if len(raw) != n:
                raise ValueError('上传不完整，请重新选择文件')
            if path == '/api/study-import':
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                value = lambda key: (q.get(key) or [''])[0]
                jid = selfstudy.start_import(self.library_root, value('course'), value('filename'), raw, value('group'))
                return self._json({'ok': True, 'job': jid}, 202)
            payload = json.loads(raw.decode('utf-8'))
            if not isinstance(payload, dict):
                raise ValueError('请求必须是对象')
            actions = {'/api/study-note-read': selfstudy.get_note,
                       '/api/study-note-save': selfstudy.save_note,
                       '/api/study-note-draft': selfstudy.draft}
            actions.update(page_guide.ACTIONS)
            if path == '/api/study-note-sync':
                result = selfstudy.sync_notes(self.library_root, payload.get('course') or '')
            elif path in actions:
                result = actions[path](self.library_root, payload)
            else:
                return self._json({'ok': False, 'msg': '未知接口'}, 404)
            return self._json(result, 409 if result.get('conflict') else 200)
        except (ValueError, TypeError, OSError) as exc:
            return self._json({'ok': False, 'msg': str(exc),'billing':getattr(exc,'billing',None)}, 400)
        except Exception:
            return self._json({'ok': False, 'msg': '操作未完成，请检查文件、模型配置或稍后重试'}, 500)


class _Server(ThreadingHTTPServer):
    """**不许两个服务抢同一个端口。**

    实测踩到（评审时发现的运行事故）：Windows 上 `SO_REUSEADDR` 允许
    **多个进程同时 LISTEN 同一个端口**，于是"重启一下服务"根本没生效 ——
    端口上同时挂着 3 个进程，请求随机落到老进程上，我改的代码不出现，
    页面还是旧样子（当时以为是代码没生效，查了半天）。
    这里关掉 reuse（Windows 上 TIME_WAIT 本来也不挡重新 bind），
    第二次启动会**明确报错**，而不是悄悄退化成"两个服务各答各的"。
    """
    allow_reuse_address = False
    daemon_threads = True

    def serve_forever(self, poll_interval=.5):
        from review_handout import start_daily
        import codex_cli
        stop = start_daily(self.RequestHandlerClass.library_root) if self.daily_reviews else None
        try:
            if self.prewarm_codex:
                codex_cli.start_reader_pool()
            return super().serve_forever(poll_interval)
        finally:
            if self.prewarm_codex:
                codex_cli.stop_reader_pool()
            if stop:
                stop.set()


def lan_ip() -> str:
    """本机在局域网里的地址（给平板/手机用）。

    不连外网也能算出来：向一个（不一定通的）地址开个 UDP 套接字，问内核
    "走这张网卡出去时，我的源地址是谁" —— 不会真的发包。
    """
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


def make_server(library_root: str, course: str = "", host: str = "127.0.0.1",
                port: int = 8021, *, daily_reviews: bool = False,
                prewarm_codex: bool = False) -> ThreadingHTTPServer:
    """建好（但**不启动**）服务对象。

    ★ 为什么要单独一个函数：路由这种事只有**真发一次请求**才测得准 ——
    本项目已经在这上面栽过一次（页面里的相对路径和路由对不上，
    结果课件图**全部**加载失败，而纯函数测试全绿）。
    测试用 `port=0` 拿一个临时端口，跑完就关，不占你日常用的 8021。
    """
    Handler.library_root = os.path.abspath(library_root)
    Handler.course = course
    server = _Server((host, port), Handler)
    server.daily_reviews = daily_reviews
    server.prewarm_codex = prewarm_codex
    return server


def serve(library_root: str, course: str = "", host: str = "127.0.0.1",
          port: int = 8021, open_browser: bool = False) -> None:
    try:
        httpd = make_server(library_root, course, host, port, daily_reviews=True, prewarm_codex=True)
    except OSError as e:
        raise SystemExit(
            f"端口 {port} 已经有一个服务在跑了（{e}）。\n"
            f"  · 想关掉它：把那个开着「学习库服务」的黑窗口关掉，或重启电脑；\n"
            f"  · 或者换个端口：python run.py serve --port 8022\n"
            f"（**不能**两个一起跑：请求会随机落到老的那个上，你会以为"
            f"「改了没生效」。）") from e
    url = f"http://{host}:{port}/"
    print(f"学习库服务已启动：{url}")
    print(f"  库目录：{Handler.library_root}")
    # ★ 平板/手机要连上来，得绑 0.0.0.0 并且**告诉用户该输哪个地址**
    #   （用户不会去查 IP；不给这一步，"平板上试试"就无从下手）。
    if host not in ("127.0.0.1", "localhost"):
        ip = lan_ip()
        if ip:
            print(f"  ★ 平板/手机请开：http://{ip}:{port}/")
            print(f"    （和电脑连同一个 Wi-Fi；打完收工按 Ctrl+C 关掉，"
                  f"关掉前同一网络的人都能打开这个页面 —— 别在公共 Wi-Fi 上开着）")
        else:
            print("  （要平板连：把上面的地址换成这台电脑的局域网 IP，端口不变）")
    else:
        print("  （只有本机能连。要让平板连：python run.py serve --host 0.0.0.0）")
    print("  Ctrl+C 停止")
    if open_browser:
        import webbrowser
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        httpd.server_close()
