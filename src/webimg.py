# -*- coding: utf-8 -*-
"""自动配图：问一个生物概念，联网找**能看的图**，存进你自己的学习库。

判据：`../.ai-memory/web-images-req.md`（用户裁决：对话 + 笔记 + 卡片三处要；
只对概念/结构类问题自动搜；教育/百科白名单 + 标出处；key 放 `.exa.key`）。

## 一条链（每一步都能单独测）

    AI 自报检索词（回答最后单独一行 `【图】…`，见 `serve.LADDER_SYSTEM`）
      → Exa 搜「讲这个概念的页面 + 页面里的图片 URL」（**stdlib，不引 SDK**）
      → **白名单**过滤（用户拍的版权口径：教育/百科才收）
      → 逐个**真下载**（可达性就是判据；下不动就丢，不猜）
      → 内容寻址存进 `<课程>/assets/web/<sha1>.<ext>`
      → **视觉闸门**（复用 ppt-deepreader 的 `VisionClient`）判"这张图在讲这个概念吗"
      → 记账本（`.ledger/webimg.json` 缓存 + `study.json` 的 `lessons[].images[]`）
      → 三个出口：课程页对话 / Obsidian 笔记 / Anki 卡片

## 为什么这么设计

- **不引 SDK**：Exa 的搜索就是一次 POST，项目一贯用 stdlib（连引擎都不引框架）。
- **下载成功是唯一判据**：Exa 给的图 URL 可能挂在不达的图床 —— 本机实测
  `upload.wikimedia.org` 就超时。所以"能不能下下来"比"URL 看着对不对"可靠得多。
- **内容寻址**：同一张图不重复存；同一个检索词不重复搜（缓存键 = query 的 sha1）。
- **闸门默认开**：学习材料**插错图**比省一次模型调用严重得多。
  但视觉后端不可用时**照收并标"未经核对"**，而不是整个功能瘫掉。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

#: Exa 搜索端点（本机实测可达；形状来自 exa-py 的 `ContentsOptions.extras.image_links: int`）
EXA_URL = "https://api.exa.ai/search"

#: 密钥文件（**单行**，放程序目录；已在 .gitignore 里）。环境变量优先。
KEY_FILE = ".exa.key"

#: 页面白名单：**这是用户拍的版权口径**，域名都是本机实测可达的教育/百科类。
#: 改宽要用户点头（测试会钉住"wikimedia 不在里面"这类事实）。
PAGE_DOMAINS = [
    "baike.baidu.com", "baike.sogou.com", "kepuchina.cn", "cas.cn",
    "ncbi.nlm.nih.gov", "pmc.ncbi.nlm.nih.gov", "nature.com", "openstax.org",
    "medsci.cn", "bioon.com",
]
#: 通配后缀（`*.edu.cn` 这类）单独列，避免把 `evil-edu.cn` 也放进来
WILD_SUFFIX = ["edu.cn"]

#: 图片宿主白名单 = 页面白名单 ∪ 实测图床。页面在白名单**不等于**图在白名单。
IMAGE_HOSTS = PAGE_DOMAINS + [
    "bcebos.com", "bkimg.cdn.bcebos.com", "media.nature.com",
    "media.springernature.com", "cdn.ncbi.nlm.nih.gov", "openstax.org",
]
IMAGE_WILD_SUFFIX = WILD_SUFFIX + ["kepuchina.cn", "cas.cn", "openstax.org"]

#: 一次要几张候选图 / 最终最多收几张
EXA_IMAGE_LINKS = 6
MAX_IMAGES = 3
#: 下载纪律
TIMEOUT = 15
MAX_BYTES = 8 * 1024 * 1024
MAX_REDIRECTS = 5
UA = "course-pipeline/1.0 (local study workbench)"

ALLOWED_MIME = {"image/png": ".png", "image/jpeg": ".jpg",
                "image/jpg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}

#: 模型自报检索词那一行（**必须单独一行**，取最后一处）
HINT_RE = re.compile(r"^[ \t]*[\[【]图[\]】][ \t]*(.+?)[ \t]*$", re.M)


def _now() -> str:
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- 密钥

def key_path(prog_dir: str) -> str:
    return os.path.join(prog_dir, KEY_FILE)


def load_key(prog_dir: str) -> str:
    """拿到 Exa 密钥：环境变量 `EXA_API_KEY` 优先，其次程序目录下的 `.exa.key`。

    **永不打印它**。没有就返回空串（调用方给人话，不抛）。
    """
    env = (os.environ.get("EXA_API_KEY") or "").strip()
    if env:
        return env
    p = key_path(prog_dir)
    try:
        with open(p, encoding="utf-8") as f:
            for line in f:
                t = line.strip()
                if t and not t.startswith("#"):
                    return t
    except OSError:
        return ""
    return ""


def no_key_msg(prog_dir: str) -> str:
    return (f"还没有 Exa 密钥：把 key 写成**单行**放进 {key_path(prog_dir)}"
            f"（或设环境变量 EXA_API_KEY）。取 key：https://dashboard.exa.ai/api-keys")


# ---------------------------------------------------------------- 白名单

def host_of(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def host_allowed(host: str, hosts: list[str] | None = None,
                 wild: list[str] | None = None) -> bool:
    """这个宿主在白名单里吗（`==` 或 `.` 结尾匹配；通配项按后缀匹配）。"""
    h = (host or "").lower().strip(".")
    if not h:
        return False
    hosts = IMAGE_HOSTS if hosts is None else hosts
    wild = IMAGE_WILD_SUFFIX if wild is None else wild
    for d in hosts:
        d = d.lower()
        if h == d or h.endswith("." + d):
            return True
    for d in wild:
        d = d.lower()
        if h == d or h.endswith("." + d):
            return True
    return False


def filter_image_urls(urls: list[str]) -> list[str]:
    """只留 `http(s)` + 白名单宿主的图（保序去重）。**不在白名单的一律丢。**"""
    out: list[str] = []
    for u in urls or []:
        u = str(u or "").strip()
        if not u or u in out:
            continue
        sch = urllib.parse.urlsplit(u).scheme.lower()
        if sch not in ("http", "https"):
            continue
        if not host_allowed(host_of(u)):
            continue
        out.append(u)
    return out


# ---------------------------------------------------------------- 模型自报检索词

def hint_of(text: str) -> tuple[str, str]:
    """把模型自报的 `【图】<检索词>` 从正文里**剥出来**。

    返回 `(干净正文, 检索词)`。没有这一行就原样返回、检索词为空。
    取**最后一处**：模型偶尔会在解释里提到"【图】"这个词，最后单独成行的那句才是真的。
    """
    t = text or ""
    last = None
    for m in HINT_RE.finditer(t):
        last = m
    if last is None:
        return t.strip(), ""
    q = (last.group(1) or "").strip()
    clean = (t[:last.start()] + t[last.end():]).strip()
    return clean, q[:200]


# ---------------------------------------------------------------- Exa

def build_exa_body(query: str, n_links: int = EXA_IMAGE_LINKS,
                   num_results: int = 8) -> dict:
    """Exa 的请求体。`extras.image_links` 是**整数**（要几张图），不是布尔。"""
    return {"query": query, "numResults": int(num_results),
            "contents": {"extras": {"image_links": int(n_links)}},
            "includeDomains": list(PAGE_DOMAINS)}


def parse_exa_images(payload: object) -> list[str]:
    """从 Exa 的响应里抠出图片 URL。

    字段位置**不稳**（不同版本可能在 `results[].extras.image_links`、
    `results[].image_links`，甚至结果对象顶层）—— 所以三处都找，别只认一处。
    """
    urls: list[str] = []
    if not isinstance(payload, dict):
        return urls

    def take(v: object) -> None:
        if isinstance(v, str):
            urls.append(v)
        elif isinstance(v, list):
            urls.extend([x for x in v if isinstance(x, str)])
        elif isinstance(v, dict):
            for k in ("image_links", "images", "url", "image"):
                if k in v:
                    take(v[k])

    for r in (payload.get("results") or []):
        if isinstance(r, dict):
            take(r.get("image_links"))
            ex = r.get("extras")
            if isinstance(ex, dict):
                take(ex.get("image_links"))
    take(payload.get("image_links"))
    return urls


def _open(req, timeout: int):
    """薄薄一层：测试可以替换它来喂假响应（不真联网）。"""
    return urllib.request.urlopen(req, timeout=timeout)


def exa_search(query: str, key: str, *, timeout: int = TIMEOUT) -> list[str]:
    """搜一次，返回**过滤后**的图片 URL 列表。网络/HTTP 失败抛异常（调用方兜）。"""
    body = json.dumps(build_exa_body(query), ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        EXA_URL, data=body, method="POST",
        headers={"Content-Type": "application/json", "x-api-key": key,
                 "User-Agent": UA})
    with _open(req, timeout) as r:
        payload = json.loads(r.read().decode("utf-8", "replace") or "{}")
    return filter_image_urls(parse_exa_images(payload))


# ---------------------------------------------------------------- 下载 / 落盘

def _sniff_ext(raw: bytes) -> str:
    """图床有时把 Content-Type 给成 octet-stream —— 按魔数兜一下。"""
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if raw[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return ""


def download(url: str, *, timeout: int = TIMEOUT,
             max_bytes: int = MAX_BYTES) -> dict | None:
    """真下载一张图。返回 `{raw, mime, ext, sha1, bytes}`；**任何失败返回 None，不抛**。"""
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": UA, "Accept": "image/*,*/*;q=0.5"})
        with _open(req, timeout) as r:
            mime = (r.headers.get_content_type() or "").lower()
            raw = r.read(max_bytes + 1)
    except Exception:  # noqa: BLE001 - 一张图下不动不该让整批断掉
        return None
    if not raw or len(raw) > max_bytes:
        return None
    ext = ALLOWED_MIME.get(mime) or _sniff_ext(raw)
    if not ext:
        return None
    return {"raw": raw, "mime": mime, "ext": ext,
            "sha1": hashlib.sha1(raw).hexdigest(), "bytes": len(raw)}


def web_dir(course_dir: str) -> str:
    return os.path.join(course_dir, "assets", "web")


def store_image(course_dir: str, got: dict) -> str:
    """按内容 sha1 落盘（同图不重复写）。返回文件名。"""
    d = web_dir(course_dir)
    os.makedirs(d, exist_ok=True)
    name = f"{got['sha1']}{got['ext']}"
    p = os.path.join(d, name)
    if not os.path.exists(p):
        tmp = p + ".tmp"
        with open(tmp, "wb") as f:
            f.write(got["raw"])
        os.replace(tmp, p)
    return name


def image_rel(course: str, name: str) -> str:
    """页面用的地址（serve 的静态路由：`/assets/<课>/<路径>`）。"""
    return f"/assets/{urllib.parse.quote(course)}/web/{name}"


def image_md(name: str, caption: str) -> str:
    """笔记里的相对地址（`notes/*.md` → `../assets/web/<文件>`）。"""
    return f"![{caption or '配图'}](../assets/web/{name})"


# ---------------------------------------------------------------- 视觉闸门

GATE_SYSTEM = """你在帮一个学习工具筛选配图。用户在看一张**自动搜来的图**，
判断它是不是真的在讲给定的那个概念。只输出 JSON，不要别的话。"""


def gate_question(concept: str) -> str:
    return (f"这张图是不是在讲「{concept}」？\n"
            "① 是相关的**结构图/示意图/显微照片/解剖图** → ok=true；\n"
            "② 是无关的（广告、logo、人脸照、纯文字截图、装饰图）→ ok=false；\n"
            "③ 顺便给一句**中文图注**（≤40 字，说明图上画的是什么，别吹）。\n"
            '只输出：{"ok": true/false, "caption": "…"}')


def gate_image(path: str, concept: str) -> dict | None:
    """过视觉闸门。返回 `{ok, caption, model}`。

    **返回 None 表示"判不了"**（视觉后端没配 / 调用失败 / 不是 JSON）——
    调用方应当**照收但标"未经核对"**，而不是把图丢掉或者假装判过了。
    """
    try:
        import engine  # 局部导入：本模块的纯函数不该依赖引擎
        engine.settings()          # ★ 先取 settings：它把真源目录加进 sys.path
        from src.vision import VisionClient  # noqa: PLC0415
        v = VisionClient(engine.settings())
        if not v.enabled:
            return None
        got = v.followup(path, gate_question(concept))
        text = (got.get("explanation") or got.get("transcript") or "").strip()
        obj = engine.parse_json(text)
        if not isinstance(obj, dict) or "ok" not in obj:
            return None
        return {"ok": bool(obj.get("ok")),
                "caption": str(obj.get("caption") or "").strip()[:200],
                "model": got.get("model") or ""}
    except Exception:  # noqa: BLE001 - 闸门坏了不该让配图整个瘫掉
        return None


# ---------------------------------------------------------------- 账本

def ledger_path(library_root: str) -> str:
    return os.path.join(library_root, ".ledger", "webimg.json")


def load_ledger(library_root: str) -> dict:
    from ledger import load_json
    d = load_json(ledger_path(library_root), None)
    if not isinstance(d, dict):
        return {"version": 1, "by_query": {}, "by_sha1": {}}
    d.setdefault("by_query", {})
    d.setdefault("by_sha1", {})
    d["version"] = 1
    return d


def save_ledger(library_root: str, data: dict) -> None:
    from ledger import atomic_write_json
    os.makedirs(os.path.dirname(ledger_path(library_root)), exist_ok=True)
    atomic_write_json(ledger_path(library_root), data)


def query_key(query: str) -> str:
    """缓存键**内容寻址**：同一个检索词问两遍不重复搜（省钱 + 幂等）。"""
    return hashlib.sha1((query or "").strip().lower().encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- 主流程

def find_images(course_dir: str, course: str, query: str, concept: str = "",
                prog_dir: str = "", *, force: bool = False,
                search=None, fetch=None, gate=None) -> dict:
    """一条龙：搜 → 白名单过滤 → 下载 → 落盘 → 闸门 → 记账。

    ★ 第一个参数是**课程目录**（不是库根）—— 和 `study.*` 的约定一致：
      账本必须落在 `<库>/<课>/.ledger/` 下，因为学习库的 `.gitignore` 只放行
      `/*/.ledger/**`（放在库根 `.ledger/` 的账本**不会入库**）。
      `course` 只用来拼页面地址 `/assets/<课>/web/…`。

    `search/fetch/gate` 是给测试注入的（缺省用真实现）。返回
    `{ok, query, tried, images:[{sha1, ext, url, domain, caption, gate, at}], cached}`。
    """
    q = (query or "").strip()[:200]
    if not q:
        return {"ok": False, "msg": "没有检索词（模型没写【图】那一行？）"}
    prog = prog_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    key = load_key(prog)
    if not key:
        return {"ok": False, "msg": no_key_msg(prog)}

    cache = load_ledger(course_dir)
    ck = query_key(q)
    if not force and ck in (cache.get("by_query") or {}):
        ent = cache["by_query"][ck]
        return {"ok": True, "cached": True, "query": q,
                "tried": ent.get("tried") or 0,
                "images": list(ent.get("images") or [])}

    search = search or exa_search
    fetch = fetch or download
    gate = gate or gate_image
    try:
        urls = filter_image_urls(list(search(q, key) or []))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "msg": f"搜图失败：{type(e).__name__}: {e}"}

    kept: list[dict] = []
    for u in urls:
        if len(kept) >= MAX_IMAGES:
            break
        got = fetch(u)
        if not got:
            continue                     # 下不动就丢（可达性是唯一判据）
        name = store_image(course_dir, got)
        g = gate(os.path.join(web_dir(course_dir), name), concept or q)
        if g is not None and not g.get("ok"):
            # 闸门明确否掉 → **不留文件**（库里只该有核对过的图）
            try:
                os.remove(os.path.join(web_dir(course_dir), name))
            except OSError:
                pass
            continue
        kept.append({"sha1": got["sha1"], "ext": got["ext"], "url": u,
                     "domain": host_of(u),
                     "caption": (g or {}).get("caption") or "",
                     "gate": None if g is None else bool(g.get("ok")),
                     "at": _now()})
        cache.setdefault("by_sha1", {})[got["sha1"]] = {
            "url": u, "domain": host_of(u), "at": _now(),
            "mime": got.get("mime") or "", "bytes": got.get("bytes") or 0}

    cache.setdefault("by_query", {})[ck] = {
        "query": q, "at": _now(), "tried": len(urls), "images": kept}
    save_ledger(course_dir, cache)
    return {"ok": True, "cached": False, "query": q, "tried": len(urls),
            "images": kept}


def images_for_page(library_root: str, lesson: str, page: int = 0) -> list[dict]:
    """页面/笔记/卡片都用它：这一节（或这一页）配过哪些图，带出可直接用的地址。"""
    import study
    out: list[dict] = []
    for it in study.images_of(library_root, lesson, page):
        course = (it.get("lesson") or "").split(":")[0]
        name = f"{it.get('sha1')}{it.get('ext') or '.png'}"
        out.append({**it, "file": name, "src": image_rel(course, name)})
    return out


def images_by_page_for_stem(course_dir: str, stem: str) -> dict:
    """这一**讲**配过的图，按页分组 —— 给 Obsidian 笔记用。

    ★ 第一个参数是**课程目录**（与 `study.*` 一致）。

    为什么按 `stem` 而不是按 lesson id：图挂在**你当时看的那节课**上
    （过课件 = `<课>:<stem>:<stem>:survey`），而笔记是**按讲次**生成的
    （`<课>:<stem>:<讲次>:<课型>`）—— 两边 id 不一样，`stem` 才是一致的那一层。

    **同一张图只留一次**（它可能在好几轮对话里都被配到），否则笔记里会出现同一张图三遍。
    """
    import study
    out: dict = {}
    seen: set = set()
    for it in study.images_of(course_dir):
        if study.stem_of(it.get("lesson") or "") != stem:
            continue
        sha = str(it.get("sha1") or "")
        if not sha or sha in seen:
            continue
        seen.add(sha)
        page = int(it.get("p") or 0)
        out.setdefault(page, []).append(
            {**it, "file": f"{sha}{it.get('ext') or '.png'}"})
    return out
