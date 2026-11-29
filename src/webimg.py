# -*- coding: utf-8 -*-
"""自动配图：官方免费检索 → 许可/白名单 → 下载 → 视觉核对 → 账本。

当前方案与国内外接入调研：`docs/web-image-search.md`（2026-10-21）。
Commons / Openverse / Europe PMC 独立并发；源内最多三级降词。
不默认爬受限搜索结果页，也不调用猜文件名模型。最多 24 次下载、8 次视觉核对、5 张图。
下载成功、相关性核对与学习效果是不同层次的证据。
"""
from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import html
import ipaddress
import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

# ---------------------------------------------------------------- 图源

#: Wikimedia 图片的可选兜底。历史上当前网络不通，2026-10-21 已可达；不再强制先走代理。
PROXY = "https://wsrv.nl/?url="
PROXY_HOSTS = ["wikimedia.org", "wikipedia.org"]

#: 旧 Bing HTML 解析入口，保留离线兼容测试；默认检索管线不再调用（robots 限制）。
BING_IMAGES = "https://www.bing.com/images/search?q={q}&form=HDRSC2&first=1"

#: Europe PMC（官方 REST，免费无 key）。先搜开放获取论文，再去 PMC 文章页抠**真图地址**。
EPMC_SEARCH = ("https://www.ebi.ac.uk/europepmc/webservices/rest/search"
               "?query={q}&format=json&pageSize={n}&resultType=core")
#: ★ 真图不在 `europepmc.org/articles/PMC…/bin/…` 里（实测 403，`.jpg` 是 404），
#:   而在 PMC 文章页 HTML 里的 `cdn.ncbi.nlm.nih.gov/pmc/blobs/…`（实测 200 可下）。
EPMC_PMC_PAGE = "https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/"
_BLOB_RE = re.compile(
    r"https://cdn\.ncbi\.nlm\.nih\.gov/pmc/blobs/[^\"'\s<>]+?\.(?:jpg|jpeg|png|webp|gif)",
    re.I)

#: Wikimedia 的"按文件名取图"入口（经代理）。文件名由模型按命名习惯猜。
WIKI_FILEPATH = "https://wsrv.nl/?url=commons.wikimedia.org/wiki/Special:FilePath/{name}"

#: 页面白名单：**这是用户拍的版权口径**，域名都是本机实测可达的教育/百科/学术类。
#: 改宽要用户点头（测试钉住"wikimedia 直连域名不在里面""图库站必须被挡"）。
PAGE_DOMAINS = [
    "baike.baidu.com", "baike.sogou.com", "kepuchina.cn", "cas.cn",
    "ncbi.nlm.nih.gov", "pmc.ncbi.nlm.nih.gov", "nature.com", "openstax.org",
    "medsci.cn", "bioon.com",
    "europepmc.org", "www.ebi.ac.uk",          # Europe PMC（学术，免费）
    # Wikimedia：图**只能经代理取**。两个宿主都要放行 ——
    # `upload.wikimedia.org` 是真图床，`commons.wikimedia.org` 是 Special:FilePath 入口
    # （只放行前者的话，"按文件名取图"这条路会被白名单整条挡掉；测试当场抓到）。
    "upload.wikimedia.org", "commons.wikimedia.org",
]
#: 通配后缀：`*.edu.cn`（高校）、`*.ac.cn`（中国学术网，实测含 www.cemps.ac.cn）、
#: `*.cas.cn`（中科院）
WILD_SUFFIX = ["edu.cn", "ac.cn", "cas.cn"]

#: 图片宿主白名单 = 页面白名单 ∪ 实测图床
IMAGE_HOSTS = PAGE_DOMAINS + [
    "bcebos.com", "bkimg.cdn.bcebos.com", "media.nature.com",
    "media.springernature.com", "cdn.ncbi.nlm.nih.gov", "openstax.org",
    # Wikimedia 的缩略图走**独立宿主**（真跑时才发现的：API 给的 thumburl 在 thumb.wikimedia.org）
    "thumb.wikimedia.org",
]
IMAGE_WILD_SUFFIX = WILD_SUFFIX + ["kepuchina.cn", "openstax.org"]

#: 网络超时。
#: ★ 必须**定义在用到它的 `def` 之前**：`def f(*, timeout: int = TIMEOUT)` 的默认值
#:   在**定义时**求值 —— 放到底下去就是导入期 NameError，整个 `run.py` 都起不来
#:   （实测：下面那几个 API 函数就是这么把 webimg 炸掉的）。
TIMEOUT = 15

#: Wikimedia Commons 的**官方搜索 API**（判据 §9.3 第 1 条）：真检索 + `extmetadata` 给许可。
#: `iiurlwidth=960` 要缩略图 —— 原图常有几十 MB，学习页用不着。
WIKI_API = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&maxlag=5"
            "&generator=search&gsrsearch={q}&gsrnamespace=6&gsrlimit={n}"
            "&prop=imageinfo&iiprop=url|mime|extmetadata&iiurlwidth=960")

#: Openverse：真·CC 图库 API（带 creator / license / 原页）。授权最干净的一档。
OPENVERSE = ("https://api.openverse.org/v1/images/?q={q}&page_size={n}"
             "&license_type=all-cc&mature=false")

#: 明确不收的宿主（图库/水印站；即使用 Openverse 给了 CC 许可也不收 —— 用户口径如此）
BLOCK_HOSTS = ["699pic.com", "shutterstock.com", "gettyimages.com", "alamy.com",
               "dreamstime.com", "58pic.com", "huaban.com", "zhimg.com",
               "qiantucdn.com", "tuchong.com", "vcg.com"]

_TAG_RE = re.compile(r"<[^>]+>")


def _plain(s: str, limit: int = 120) -> str:
    """去掉 HTML 标签并压空白（Commons 的 `Artist` 字段是 HTML）。"""
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub("", str(s or "")))).strip()[:limit]


def wikimedia_api_urls(concept: str, *, timeout: int = TIMEOUT,
                       limit: int = 4) -> list[dict]:
    """Wikimedia Commons **官方搜索**：真检索 + 直接拿到**许可与作者**。

    比原来"让模型猜文件名 + 200/404 验证"强在两点：① 是真检索；② `extmetadata` 里
    有 `LicenseShortName` / `Artist` / `descriptionurl` → 把"标出处"升级成**标许可**。
    返回 `[{url, title, license, author, source_page}]`。
    """
    q = urllib.parse.quote(concept or "")
    data = json.loads(_get_text(WIKI_API.format(q=q, n=int(limit)),
                                timeout=timeout) or "{}")
    if data.get("error"):
        raise ValueError("Commons API: " + str(data["error"].get("code") or "error"))
    pages = ((data.get("query") or {}).get("pages") or {})
    out: list[dict] = []
    for pg in sorted(pages.values(), key=lambda pg: int(pg.get("index") or 99999)):
        info = (pg.get("imageinfo") or [{}])[0]
        url = str(info.get("thumburl") or info.get("url") or "").strip()
        if not url:
            continue
        # ★ 只收**图**：Commons 里还有 PDF / 视频 / TIFF，它们的 thumburl 下下来浏览器也不认
        #   （真跑时 4 条候选里就有 2 条这么"下不动"）
        mime = str(info.get("mime") or "").lower()
        if mime and not (mime.startswith("image/") and "tiff" not in mime):
            continue
        em = info.get("extmetadata") or {}

        def val(k: str) -> str:
            v = em.get(k) or {}
            return str(v.get("value") or "").strip() if isinstance(v, dict) else ""

        out.append({"url": url,
                    "title": str(pg.get("title") or "").replace("File:", "")[:120],
                    "license": _plain(val("LicenseShortName")),
                    "author": _plain(val("Artist")),
                    **({"description": _plain(val("ImageDescription"), 800)} if val("ImageDescription") else {}),
                    "source_page": str(info.get("descriptionurl") or "")})
    return out[:limit]


def openverse_urls(concept: str, *, timeout: int = TIMEOUT,
                   limit: int = 4) -> list[dict]:
    """Openverse：**真·CC 图库 API**（带 creator / license / 原页链接）。

    返回 `[{url, title, license, author, source_page}]`。
    """
    data = json.loads(_get_text(OPENVERSE.format(q=urllib.parse.quote(concept or ""),
                                                 n=int(limit)), timeout=timeout) or "{}")
    if "results" not in data:
        raise ValueError("Openverse API returned no results field")
    out: list[dict] = []
    for it in (data.get("results") or []):
        if not isinstance(it, dict):
            continue
        u = str(it.get("url") or "").strip()
        if not u:
            continue
        lic = " ".join(x for x in (str(it.get("license") or ""),
                                   str(it.get("license_version") or "")) if x).strip()
        out.append({"url": u, "title": str(it.get("title") or "")[:120],
                    "license": lic, "author": str(it.get("creator") or "")[:120],
                    **({"description": _plain(it["description"], 800)} if it.get("description") else {}),
                    "source_page": str(it.get("foreign_landing_url")
                                       or it.get("detail_url") or "")})
    return out[:limit]


def _license_ok(lic: str) -> bool:
    """这个许可串算不算"明确的可再利用许可"。

    ⚠️ 两种写法都要认：Commons 给的是 `CC BY-SA 4.0`；**Openverse 给的是短码 `by-sa`**
    （不带 `cc` 前缀）—— 只认 `cc` 会把 Openverse 的图全挡掉（测试当场抓到的）。
    """
    t = str(lic or "").strip().lower()
    if not t:
        return False
    if t.startswith("cc") or "public domain" in t or t in ("pdm", "cc0"):
        return True
    return re.split(r"[\s/_-]+", t)[0] == "by"      # by / by-sa / by-nc-sa / by-nd …


def item_allowed(it: dict) -> bool:
    """这一条收不收 —— **版权口径**（用户拍的：教育/百科白名单 + 标出处）。

    规则（两条腿）：
    1. 宿主在白名单里 → 收（原来那条路）；
    2. 宿主**不在**白名单，但带**明确的 CC / 公有领域许可**（Openverse 那种）→ 也收，
       因为"许可明确"比"域名像不像教育站"更强；**水印站/图库站一律不收**（BLOCK_HOSTS）。
       许可原样记进账本并显示出来（NC/ND 这类限制也在，用户自己看得到）。
    """
    u = str((it or {}).get("url") or "")
    if not public_image_url(unwrap_proxy(u)):
        return False
    h = host_of(u)
    if not h:
        return False
    for b in BLOCK_HOSTS:
        if h == b or h.endswith("." + b):
            return False
    if host_allowed(h):
        return True
    return _license_ok(str((it or {}).get("license") or ""))

#: 下载纪律
MAX_BYTES = 8 * 1024 * 1024
UA = "LearningLibrary/1.0 (personal educational image lookup; Python urllib)"

ALLOWED_MIME = {"image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg",
                "image/webp": ".webp", "image/gif": ".gif",
                "image/svg+xml": ".svg"}

#: 候选与上屏张数（用户："实际上你可以多给我几张"）
MAX_CANDIDATES = 8      # 下载 + 打分的上限（每个候选可能一次视觉调用，别放开）
MAX_IMAGES = 5          # 最终上屏/入库张数
MAX_FETCH_ATTEMPTS = 24  # 下载失败可以补位，但视觉调用仍最多 MAX_CANDIDATES 次
NEGATIVE_CACHE_SECONDS = 60

#: 模型自报检索词那一行（**必须单独一行**，取最后一处）
HINT_RE = re.compile(r"^[ \t]*[\[【]图[\]】][ \t]*(.+?)[ \t]*$", re.M)


def _now() -> str:
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def _open(req, timeout: int):
    """薄薄一层：测试可以替换它来喂假响应（不真联网）。"""
    return urllib.request.urlopen(req, timeout=timeout)


#: 本机代理配置文件（**单行**，如 `http://127.0.0.1:7897`；已 gitignore，不入库）。
#: 为什么要个文件而不是只靠环境变量：服务是「启动学习库.bat」起的，改它的环境变量麻烦；
#: 而 Clash 的「系统代理」开关是**全局**的，用户不一定想开。一个单行文件最省事。
PROXY_FILE = ".proxy"

#: 按代理串缓存 opener（opener 里带着 ProxyHandler，换了代理不能复用）
_OPENERS: dict = {}


def prog_dir_of() -> str:
    """程序目录（`.proxy` 放这儿，跟 `.exa.key` 当年同一个位置）。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def proxy_of(prog_dir: str = "") -> str:
    """拿到本机代理：程序目录 `.proxy` 文件优先，其次环境变量（HTTP(S)_PROXY / ALL_PROXY）。

    没有就返回空串 —— 那就是"直连 + 系统代理"的默认行为（Windows 上 urllib 会自动读系统代理）。
    """
    p = os.path.join(prog_dir or prog_dir_of(), PROXY_FILE)
    try:
        with open(p, encoding="utf-8") as f:
            for line in f:
                t = line.strip()
                if t and not t.startswith("#"):
                    return t if "://" in t else "http://" + t
    except OSError:
        pass
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        v = (os.environ.get(k) or "").strip()
        if v:
            return v if "://" in v else "http://" + v
    return ""


def _open_via(req, timeout: int, proxy: str):
    """走**指定的**代理发请求（测试也可以替换它）。"""
    op = _OPENERS.get(proxy)
    if op is None:
        op = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        _OPENERS[proxy] = op
    return op.open(req, timeout=timeout)


def _try_get(url: str, *, timeout: int = TIMEOUT, max_bytes: int = MAX_BYTES,
             headers: dict | None = None, prog_dir: str = "",
             allow_wsrv: bool = True) -> tuple:
    """依次尝试 **直连（含系统代理/TUN）→ 本机代理 →（需要时）wsrv 兜底**。

    返回 `(via, {raw, mime})`；全失败抛最后一个异常（调用方按需吞）。
    `via` ∈ `direct` / `local-proxy` / `wsrv` —— 记进账本，排查"这张图是怎么拿到的"。

    `allow_wsrv=False`：**API/JSON 一律不要走 wsrv** —— 它是**图片**代理，
    拿它去取 `api.php` 只会白等一次失败（TUN 开了以后直连本来就通）。
    """
    hdr = {"User-Agent": UA, **(headers or {})}
    blocked = allow_wsrv and needs_proxy(url) and not is_proxied(url)
    px = proxy_of(prog_dir)
    # 网络会变：2026-10-21 实测 Commons 已能走当前网络，不能永远先碰第三方图片代理。
    attempts = [("direct", url, "")]
    if px:
        attempts.append(("local-proxy", url, px))
    if blocked:
        attempts.append(("wsrv", proxy_url(url), ""))
    last: Exception | None = None
    for via, u, p in attempts:
        try:
            req = urllib.request.Request(u, headers=hdr)
            resp = _open_via(req, timeout, p) if p else _open(req, timeout)
            with resp as r:
                raw = r.read(max_bytes)
            if raw:
                return via, {"raw": raw,
                             "mime": (r.headers.get_content_type() or "").lower()}
        except urllib.error.HTTPError:
            # 已收到服务器拒绝/限流；不通过换代理绕过 403/429，也不重试其他 HTTP 错误。
            raise
        except Exception as e:  # noqa: BLE001 - 传输失败才换下一条路
            last = e
            continue
    if last is not None:
        raise last
    return "", {}


def _get_text(url: str, *, timeout: int = TIMEOUT, prog_dir: str = "") -> str:
    hdr = {"Accept": "application/json,text/html,*/*;q=0.5"}
    # ★ API/JSON **不走 wsrv**（它是图片代理，取 api.php 只会白等一次失败）
    _via, info = _try_get(url, timeout=timeout, max_bytes=2_000_000, headers=hdr,
                          prog_dir=prog_dir, allow_wsrv=False)
    return (info.get("raw") or b"").decode("utf-8", "replace")


# ---------------------------------------------------------------- 白名单

def unwrap_proxy(url: str) -> str:
    """把代理地址还原成**真实源地址**。

    ★ 这条是必须的：白名单要按**真源宿主**判，不能按代理宿主判 ——
    否则 `https://wsrv.nl/?url=upload.wikimedia.org/...` 的宿主会被认成 `wsrv.nl`，
    Wikimedia 的图**全都被白名单挡掉**（测试当场抓到的 bug）。
    """
    u = str(url or "").strip()
    if u.startswith(PROXY):
        bare = u[len(PROXY):].split("&")[0]
        bare = urllib.parse.unquote(bare)
        if bare and not bare.startswith("http"):
            bare = "https://" + bare
        return bare
    return u


def is_proxied(url: str) -> bool:
    return str(url or "").strip().startswith(PROXY)


def host_of(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(unwrap_proxy(url)).hostname or "").lower()
    except ValueError:
        return ""


def public_image_url(url: str) -> bool:
    """只接受公开 HTTP(S) 地址；许可元数据不能放行本机地址或 file://。"""
    try:
        p = urllib.parse.urlsplit(url)
        if p.scheme.lower() not in ("http", "https") or p.username or p.password:
            return False
        h = (p.hostname or "").lower().rstrip(".")
        if not h or h == "localhost" or h.endswith((".localhost", ".local")):
            return False
        try:
            return ipaddress.ip_address(h).is_global
        except ValueError:
            return "." in h
    except ValueError:
        return False


def host_allowed(host: str, hosts: list[str] | None = None,
                 wild: list[str] | None = None) -> bool:
    """这个宿主在白名单里吗（`==` 或 `.` 结尾匹配；通配项按后缀匹配）。"""
    h = (host or "").lower().strip(".")
    if not h:
        return False
    hosts = IMAGE_HOSTS if hosts is None else hosts
    wild = IMAGE_WILD_SUFFIX if wild is None else wild
    for d in list(hosts) + list(wild):
        d = d.lower()
        if h == d or h.endswith("." + d):
            return True
    return False


def needs_proxy(url: str) -> bool:
    """这个宿主必须走代理吗（Wikimedia 系本机直连不通）。已代理的地址不再套一层。"""
    h = host_of(url)
    return any(h == d or h.endswith("." + d) for d in PROXY_HOSTS)


def proxy_url(url: str) -> str:
    """把要代理的地址改写成 `wsrv.nl` 形式（去掉协议，代理自己会取）。"""
    bare = re.sub(r"^https?://", "", url.strip())
    return PROXY + bare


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


# ---------------------------------------------------------------- 三个免费图源

def bing_image_urls(query: str, *, timeout: int = 25,
                    limit: int = 40) -> list[str]:
    """旧版 Bing HTML 解析兼容函数；生产管线已停用，见 docs/web-image-search.md。

    抠的是 Bing 结果里的 `murl` 字段（原图地址）；字段有 `&quot;` 与裸 `"` 两种写法，
    两种都认。**抓到之后一律过白名单** —— 否则图库/花瓣/知乎那些会混进来。
    """
    html = _get_text(BING_IMAGES.format(q=urllib.parse.quote(query)), timeout=timeout)
    urls = re.findall(r"&quot;murl&quot;:&quot;(.*?)&quot;", html)
    urls += re.findall(r'"murl":"(.*?)"', html)
    out: list[str] = []
    for u in urls:
        u = u.replace("\\/", "/").strip()
        if u and u not in out:
            out.append(u)
    return out[:limit]


def epmc_figure_urls(query: str, *, timeout: int = 25,
                     n_papers: int = 2, limit: int = 12) -> list[str]:
    """Europe PMC：搜**开放获取**论文 → 去 PMC 文章页抠**真图地址**（免费、无 key、官方）。

    ★ 为什么要绕一次文章页：`europepmc.org/articles/PMC…/bin/xxx.webp` 实测 **403**、
    `.jpg` 是 **404** —— 真正能下的地址是文章页 HTML 里那种
    `https://cdn.ncbi.nlm.nih.gov/pmc/blobs/<hash>/<pmcid>/<hash>/<name>.webp`
    （`cdn.ncbi.nlm.nih.gov` 本来就在白名单里）。**这条是真跑逼出来的，不是文档说的。**
    """
    q = urllib.parse.quote(f"({query}) AND OPEN_ACCESS:Y")
    data = json.loads(_get_text(EPMC_SEARCH.format(q=q, n=int(n_papers)),
                                timeout=timeout) or "{}")
    out: list[str] = []
    for it in ((data.get("resultList") or {}).get("result") or []):
        pmcid = str(it.get("pmcid") or "").strip()
        if not pmcid:
            continue
        try:
            html = _get_text(EPMC_PMC_PAGE.format(pmcid=pmcid), timeout=timeout)
        except Exception:  # noqa: BLE001 - 单篇拿不到不影响别的
            continue
        for u in _BLOB_RE.findall(html):
            if u not in out:
                out.append(u)
        if len(out) >= limit:
            break
    return out[:limit]


def wikimedia_filepath(name: str) -> str:
    """按文件名拼出 Wikimedia 的取图地址（**经代理**，SVG 会被转成 PNG）。"""
    nm = re.sub(r"^File:", "", str(name or "").strip()).replace(" ", "_")
    return WIKI_FILEPATH.format(name=urllib.parse.quote(nm))


def wikimedia_urls(names: list[str], *, timeout: int = 20,
                   limit: int = 4) -> list[str]:
    """拿一批**候选文件名**去 Wikimedia 验证（存在才收）。

    为什么要"猜名"：Wikimedia 的搜索 API 本机**被墙**，必应也搜不到
    `site:commons.wikimedia.org` —— 所以只能让模型按它的命名习惯给候选，
    再用 `Special:FilePath` 的 200/404 当判据。**这里只做验证，不做猜测。**
    """
    out: list[str] = []
    for nm in names or []:
        if len(out) >= limit:
            break
        u = wikimedia_filepath(nm)
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with _open(req, timeout) as r:
                if getattr(r, "status", 200) == 200 and r.read(2048):
                    out.append(u)
        except Exception:  # noqa: BLE001 - 不存在/取不到都当"没有"
            continue
    return out


WIKI_NAME_SYSTEM = """你在帮一个学习工具从 Wikimedia Commons 找示意图。
Commons 的文件名有固定习惯：英文描述 + 下划线 + 类型后缀，例如
`Cell_membrane_detailed_diagram_en.svg`、`Mitochondrion_structure.svg`、
`Animal_cell_structure_en.svg`、`Golgi_apparatus.svg`。
只输出 JSON：{"names": ["文件名1", "文件名2", ...]}（最多 5 个，不要带 File: 前缀）。"""


def guess_wikimedia_names(concept: str, *, chat=None) -> list[str]:
    """让**文本模型**按 Commons 的命名习惯产出候选文件名（免费图源的"发现"这一环）。

    模型不可用时返回空表（调用方照旧走别的源）—— **不让整条链因为这一环失败**。
    """
    try:
        if chat is None:
            import engine as _e
            obj, _meta = _e.chat_json(WIKI_NAME_SYSTEM,
                                      f"概念：{concept}\n请给候选文件名。",
                                      max_tokens=400)
        else:
            obj = chat(WIKI_NAME_SYSTEM, f"概念：{concept}")
        names = (obj or {}).get("names") if isinstance(obj, dict) else obj
        if isinstance(names, list):
            return [str(x).strip() for x in names if str(x).strip()][:5]
    except Exception:  # noqa: BLE001
        return []
    return []


#: 源级冷处理：连着失败几次就跳过一会儿（见 `collect_candidates` 的说明）
SRC_SKIP_AFTER = 2
SRC_SKIP_SECONDS = 600
_SRC_FAILS: dict = {}
_SRC_DOWN: dict = {}


def src_available(name: str, now: float | None = None) -> bool:
    """这个源现在还能试吗（没在冷处理期）。"""
    t = time.time() if now is None else now
    return t >= float(_SRC_DOWN.get(name, 0.0))


def src_failed(name: str, now: float | None = None, error: Exception | None = None) -> None:
    """记一次失败；连着失败够多次就冷处理一段时间。"""
    t = time.time() if now is None else now
    n = int(_SRC_FAILS.get(name, 0)) + 1
    _SRC_FAILS[name] = n
    if n >= SRC_SKIP_AFTER:
        _SRC_DOWN[name] = t + SRC_SKIP_SECONDS
    if isinstance(error, urllib.error.HTTPError) and error.code in (403, 429):
        try:
            retry = error.headers.get("Retry-After", "0")
            try:
                delay = float(retry)
            except ValueError:
                from email.utils import parsedate_to_datetime
                delay = parsedate_to_datetime(retry).timestamp() - t
            delay = max(SRC_SKIP_SECONDS, delay)
        except (TypeError, ValueError, AttributeError, OverflowError):
            delay = SRC_SKIP_SECONDS
        _SRC_DOWN[name] = t + delay


def src_ok(name: str) -> None:
    """这一源跑通了 → 清掉它的失败计数与冷处理（别让它一直被冤枉）。"""
    _SRC_FAILS.pop(name, None)
    _SRC_DOWN.pop(name, None)


def src_reset() -> None:
    """清空源状态（测试用；也让服务重启后从零开始）。"""
    _SRC_FAILS.clear()
    _SRC_DOWN.clear()


def query_variants(query: str) -> list[str]:
    """索引往往按多个词求交集：原词优先，再降到核心术语，最多三次。"""
    q = re.sub(r"\s+", " ", str(query or "")).strip()[:200]
    if not q:
        return []
    out = [q]
    words = re.findall(r"[A-Za-z][A-Za-z0-9-]*", q)
    # 中文不截成任意字；词由现有看图写词环节提供，不再花一次模型猜文件名。
    if not re.search(r"[\u4e00-\u9fff]", q) and len(words) > 3:
        for short in (" ".join(words[:2]), words[0]):
            if short.lower() not in {s.lower() for s in out}:
                out.append(short)
    return out[:3]


def manual_search_links(query: str) -> list[dict]:
    """只供用户点击，不自动请求这些搜索引擎的结果页。"""
    q = urllib.parse.quote(str(query or "")[:200], safe="")
    return [{"label": "百度图片", "url": "https://image.baidu.com/search/index?tn=baiduimage&word=" + q},
            {"label": "搜狗图片", "url": "https://pic.sogou.com/pics?query=" + q},
            {"label": "必应图片", "url": "https://www.bing.com/images/search?q=" + q},
            {"label": "Commons", "url": "https://commons.wikimedia.org/w/index.php?search=" + q + "&title=Special:MediaSearch&type=image"}]


def _url_key(url: str) -> str:
    p = urllib.parse.urlsplit(unwrap_proxy(url))
    params = [(k, v) for k, v in urllib.parse.parse_qsl(p.query)
              if not k.lower().startswith("utm_")]
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path,
                                   urllib.parse.urlencode(params), ""))


def collect_candidates(query: str, concept: str = "", *, namer=None,
                       timeout: int = 8, include_papers: bool = True) -> dict:
    """官方源独立并发，源内有限降词。稳定轮流分配候选，保留下载失败补位余量。

    query 是专门生成的检索词，concept 是原问题，后者只在没有 query 时兜底。
    不自动爬 Bing/百度/搜狗；不默认调用付费的文件名猜测模型。
    """
    variants = query_variants(query or concept)
    tried, errors, queries_by, pools = {}, {}, {}, {}

    def search(src, fn):
        found, used, seen = [], [], set()
        active = variants
        if src == "europepmc" and variants:
            active = [variants[1] if len(variants) > 1 else variants[0]]
        issue = None
        wants_diagram = bool(re.search(r"\b(diagram|schematic|illustration)s?\b", query, re.I))
        for step, q in enumerate(active):
            if src != "europepmc" and wants_diagram:
                if step == 1:
                    q += " diagram"
                elif step == 2 and found:
                    q = active[1]  # 已有图示候选，再放宽到双词；完全没有则退到首个术语
            used.append(q)
            try:
                got = fn(q) or []
            except Exception as e:
                issue = e  # 保留已拿到的候选及尝试过的词，不因后续失败整批丢掉
                break
            for x in got:
                it = dict(x) if isinstance(x, dict) else {"url": str(x)}
                if not item_allowed(it):
                    continue
                key = _url_key(it["url"])
                if key not in seen:
                    seen.add(key)
                    found.append({**it, "source": src, "search_query": q})
            if len(found) >= MAX_CANDIDATES:
                break
        return found, used, issue

    def wiki(q):
        # 仅为显式注入的旧调用方保留猜名兼容；生产默认不调用模型。
        api_error = None
        try:
            got = wikimedia_api_urls(q, timeout=timeout, limit=8)
        except urllib.error.HTTPError:
            raise
        except Exception as e:
            if namer is None:
                raise
            api_error, got = e, []
        if not got and namer is not None:
            got = [{"url": u} for u in wikimedia_urls(namer(q) or [], timeout=timeout)]
        if not got and api_error is not None:
            raise api_error
        return got

    sources = [("wikimedia", wiki),
               ("openverse", lambda q: openverse_urls(q, timeout=timeout, limit=8))]
    if include_papers:
        # 论文检索采用最短的双词核心，示意图修饰词不应成为全文检索条件。
        sources.append(("europepmc", lambda q: epmc_figure_urls(q, timeout=timeout, limit=8)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {}
        for src, fn in sources:
            if src_available(src):
                jobs[src] = pool.submit(search, src, fn)
            else:
                tried[src] = 0
                errors[src] = "最近连续失败，先冷处理中"
        # 按声明顺序读取，不按线程完成顺序，保留确定性。
        for src, _fn in sources:
            if src not in jobs:
                continue
            try:
                items, used, issue = jobs[src].result()
                pools[src], queries_by[src], tried[src] = items, used, len(items)
                if issue is None:
                    src_ok(src)
                else:
                    errors[src] = f"{type(issue).__name__}: {issue}"
                    if items:
                        errors[src] += " (partial results retained)"
                    src_failed(src, error=issue)
            except Exception as e:  # 单源失败不能连坐
                tried[src] = 0
                errors[src] = f"{type(e).__name__}: {e}"
                src_failed(src, error=e)

    allowed, seen = [], set()
    for i in range(max((len(p) for p in pools.values()), default=0)):
        for src, _fn in sources:
            items = pools.get(src, [])
            if i < len(items):
                it = items[i]
                key = _url_key(it["url"])
                if key not in seen:
                    seen.add(key)
                    allowed.append(it)
    allowed = allowed[:MAX_FETCH_ATTEMPTS]
    return {"items": allowed, "urls": [it["url"] for it in allowed],
            "tried": tried, "errors": errors, "queries_by": queries_by}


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
    head = raw[:400].lstrip()
    if re.search(br"<svg(?:\s|/|>)", head):
        return ".svg"
    return ""


def download(url: str, *, timeout: int = TIMEOUT,
             max_bytes: int = MAX_BYTES, prog_dir: str = "") -> dict | None:
    """真下载一张图。返回 `{raw, mime, ext, sha1, bytes, via}`；**任何失败返回 None，不抛**。

    走哪条路交给 `_try_get`：直连（含系统代理）→ 本机代理（`.proxy`/环境变量）→ wsrv 兜底。
    当前网络优先，传输失败时再用已有代理兜底；HTTP 拒绝不换路重试。
    """
    if not public_image_url(unwrap_proxy(url)):
        return None
    try:
        via, info = _try_get(url, timeout=timeout, max_bytes=max_bytes + 1,
                             headers={"Accept": "image/*,*/*;q=0.5"},
                             prog_dir=prog_dir)
    except Exception:  # noqa: BLE001 - 一张图下不动不该让整批断掉
        return None
    raw = info.get("raw") or b""
    if not raw or len(raw) > max_bytes:
        return None
    mime = info.get("mime") or ""
    ext = _sniff_ext(raw)
    if not ext:
        return None
    return {"raw": raw, "mime": mime, "ext": ext,
            "sha1": hashlib.sha1(raw).hexdigest(), "bytes": len(raw),
            "via": via or "direct"}


def web_dir(course_dir: str) -> str:
    return os.path.join(course_dir, "assets", "web")


#: 「看图写检索词」的提示词。为什么让多模态看图而不是只让文本模型猜：
#: 他问得含糊时（"这个图什么意思"），只有**看着那一页**才知道该搜什么。
QUERY_SYSTEM = """你在帮一个学习工具决定「去网上搜什么图」。

你会看到学生正在看的那一页课件（可能还有他刚问的问题）。请判断：
这一页在讲什么**看得见的结构 / 过程 / 概念**，然后给一个**最可能搜到结构示意图**的检索词。

要求：
- 英文短语优先（Wikipedia / Commons / Europe PMC 都是英文索引），不超过 8 个词；
- 要是**具体结构**（`cell membrane fluid mosaic model diagram`），不要空泛词（`biology`）；
- 这一页要是**没有可视化的东西**（纯推导、纯公式、纯文字），query 给空串。

只输出 JSON，不要别的话：{"query": "cell membrane fluid mosaic model diagram"}"""


def query_from_image(image_path: str, question: str = "", *, ask=None) -> str:
    """让**多模态**看着那一页课件写检索词（判据 §7.3 第 4 条）。

    **判不了、后端不可用、回复不是 JSON → 一律返回空串**（调用方退回文本模型的猜词，
    不让这一环把整条链拖死）。`ask` 是给测试注入的：`ask(path, prompt) -> str`。
    """
    try:
        prompt = QUERY_SYSTEM + (f"\n\n他刚问的是：{question}" if question else "")
        if ask is not None:
            text = ask(image_path, prompt) or ""
        else:
            import engine  # 局部导入：本模块的纯函数不该依赖引擎
            engine.settings()          # ★ 先取 settings：它把真源目录加进 sys.path
            v = engine.vision_client()
            if not v.enabled:
                return ""
            got = v.followup(image_path, prompt)
            text = (got.get("explanation") or got.get("transcript") or "").strip()
            out = engine.parse_json(text)
            return str((out or {}).get("query") or "").strip()[:120] \
                if isinstance(out, dict) else ""
        # 测试注入路径也要走同一套解析（宽容 JSON）
        import engine
        out = engine.parse_json(text)
        if isinstance(out, dict):
            return str(out.get("query") or "").strip()[:120]
        return (text or "").strip()[:120] if text and not out else ""
    except Exception:  # noqa: BLE001 - 这一环坏了不该影响找图
        return ""


_READER_FIGURE_WORDS = frozenset(
    "a an of in the and to diagram diagrams schematic illustration illustrations "
    "model models structure labeled labelled educational simple english".split()
)
_READER_LAYOUT_WORDS = frozenset({"overview", "flowchart"})
_PHASE_LAYOUT_WORDS = frozenset({"branch", "branches", "arrow", "arrows"})
DISPLAY_FIGURE_KINDS = frozenset({"course_figure", "remote_reference"})
_READER_IMAGE_BYTES = 2 * 1024 * 1024
_RASTER_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".webp": "WEBP"}


def _reader_terms(text: str) -> tuple[str, ...]:
    words = re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", text).lower())
    return tuple(dict.fromkeys(word for word in words
                               if word not in _READER_FIGURE_WORDS and word not in _READER_LAYOUT_WORDS))


def reader_query(hint: str) -> str:
    """Only a short public topic goes to Commons."""
    query = " ".join(unicodedata.normalize("NFKC", hint).split())
    if (not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9 '\-]{2,89}", query)
            or len(query.split()) > 8 or not _reader_terms(query)):
        return ""
    return query


def _reader_candidates(query: str, _concept: str) -> dict:
    layout_words = _READER_LAYOUT_WORDS
    if len(set(re.findall(r"\bg[0-2]\b", query.lower()))) >= 2:
        # In a question naming multiple phases, these words describe the drawing.
        layout_words |= _PHASE_LAYOUT_WORDS
    lookup = " ".join(word for word in query.split() if word.lower() not in layout_words)
    terms = set(_reader_terms(lookup))
    candidates = collect_candidates(lookup, timeout=4, include_papers=False)
    scored = []
    for item in candidates["items"]:
        title = re.sub(r"\.[a-z\d]+$", "", item.get("title") or "", flags=re.I).replace("_", " ")
        title_terms = set(_reader_terms(title))
        description_terms = set(_reader_terms(item.get("description") or ""))
        if (terms & {"eukaryotic", "human"} and title_terms & {"bacterial", "prokaryotic"}
                and not title_terms & terms & {"eukaryotic", "human"}):
            continue
        if terms <= title_terms | description_terms and title:
            scored.append((len(terms & title_terms), {**item, "title": title}))
    scored.sort(key=lambda candidate: -candidate[0])
    return {**candidates, "items": [item for _, item in scored]}


def _reader_media_url(url: str) -> bool:
    return url.startswith("https://") and not is_proxied(url) and public_image_url(url) and host_allowed(host_of(url))


def reader_reference(url, source_page, caption, *, author="", license="", guide="", verified=False):
    """Return display metadata without downloading the image."""
    if (not _reader_media_url(url) or not source_page.startswith("https://")
            or not public_image_url(source_page) or not _license_ok(license)):
        return None
    return {"sha1": hashlib.sha1(url.encode()).hexdigest(), "kind": "remote_reference",
            "url": url, "source_page": source_page, "caption": caption,
            "domain": host_of(source_page), "guide": guide,
            "author": author, "license": license, "gate": True if verified else None}


def find_reader_image(query: str) -> dict | None:
    query = reader_query(query)
    if not query:
        return None
    for item in _reader_candidates(query, "")["items"]:
        figure = reader_reference(item["url"], item.get("source_page") or "", item["title"],
                                  author=item.get("author") or "", license=item.get("license") or "")
        if figure:
            return figure
    return None


def _drop_file(course_dir: str, cache: dict, sha: str, name: str,
               keep: bool = False) -> None:
    """不再引用这张图时，把文件删掉 —— **除非别处还在用它**。

    为什么不能直接 `os.remove`：图是**内容寻址**的，同一个文件可能已经被别的检索词
    （甚至上个月那一轮）记进账本并在页面上显示。删掉它会让**那些地方变破图**。
    所以判据是"`by_sha1` 里还有没有它"，而不是"这一次用不用它"。
    """
    if not keep:
        return
    if str(sha) in (cache.get("by_sha1") or {}):
        return
    try:
        os.remove(os.path.join(web_dir(course_dir), name))
    except OSError:
        pass


_ASSET_WRITE_LOCK = threading.Lock()


def store_image(course_dir: str, got: dict) -> str:
    """按内容 sha1 落盘（同图不重复写）。返回文件名。"""
    d = web_dir(course_dir)
    os.makedirs(d, exist_ok=True)
    name = f"{got['sha1']}{got['ext']}"
    p = os.path.join(d, name)
    with _ASSET_WRITE_LOCK:
        if not os.path.exists(p):
            tmp = p + ".tmp"
            with open(tmp, "wb") as f:
                f.write(got["raw"])
            os.replace(tmp, p)
    return name


def image_rel(course: str, name: str) -> str:
    """页面用的地址（serve 的静态路由：`/assets/<课>/<路径>`）。"""
    return f"/assets/{urllib.parse.quote(course)}/web/{name}"


def image_payload(course: str, item: dict) -> dict:
    if item.get("kind") in DISPLAY_FIGURE_KINDS:
        url = str(item.get("url") or "")
        valid = (_reader_media_url(url) if item["kind"] == "remote_reference"
                 else url.startswith("/_reader-figure?"))
        return {**item, "src": url if valid else ""}
    name = str(item.get("sha1") or "") + str(item.get("ext") or ".png")
    out = {**item, "file": name, "src": image_rel(course, name)}
    if item.get("original_sha1"):
        out["original_src"] = image_rel(course, str(item["original_sha1"]) + str(item.get("original_ext") or ".png"))
    return out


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
            "③ 给一个 **0 到 1 的相关度分**：是不是**正中这个概念的核心**（1.0 = 教科书级的\n"
            "   结构示意图；0.6 = 沾边、要拐个弯才用得上；0.2 = 只是同领域的别的图）。\n"
            "④ 顺便给一句**中文图注**（≤40 字，说明图上画的是什么，别吹）。\n"
            '只输出：{"ok": true/false, "score": 0.0~1.0, "caption": "…"}')


def gate_image(path: str, concept: str) -> dict | None:
    """过视觉闸门。返回 `{ok, score, caption, model}`。

    `score` 是**相关度分**（0~1）：用来在多张候选里**排序取前几名** ——
    真跑时发现"先到先得"会把一篇病毒论文里的图当成细胞膜概念图（主题沾边但不是），
    所以改成"全部候选都打分 → 按分排序 → 取前 K"。模型没给分时按 0.5 算（不吃亏也不占便宜）。

    **返回 None 表示"判不了"**（视觉后端没配 / 调用失败 / 不是 JSON）——
    调用方应当**照收但标"未经核对"**，而不是把图丢掉或者假装判过了。
    """
    try:
        import engine  # 局部导入：本模块的纯函数不该依赖引擎
        engine.settings()          # ★ 先取 settings：它把真源目录加进 sys.path
        v = engine.vision_client()
        if not v.enabled:
            return None
        got = v.followup(path, gate_question(concept))
        text = (got.get("explanation") or got.get("transcript") or "").strip()
        obj = engine.parse_json(text)
        if not isinstance(obj, dict) or "ok" not in obj:
            return None
        raw = obj.get("score")
        try:
            score = float(raw) if raw is not None else 0.5
        except (TypeError, ValueError):
            score = 0.5
        score = min(1.0, max(0.0, score))
        return {"ok": bool(obj.get("ok")), "score": round(score, 2),
                "caption": str(obj.get("caption") or "").strip()[:200],
                "model": got.get("model") or ""}
    except Exception:  # noqa: BLE001 - 闸门坏了不该让配图整个瘫掉
        return None


# ---------------------------------------------------------------- 账本

def ledger_path(course_dir: str) -> str:
    return os.path.join(course_dir, ".ledger", "webimg.json")


def load_ledger(course_dir: str) -> dict:
    from ledger import load_json
    d = load_json(ledger_path(course_dir), None)
    if not isinstance(d, dict):
        return {"version": 1, "by_query": {}, "by_sha1": {}}
    d.setdefault("by_query", {})
    d.setdefault("by_sha1", {})
    d["version"] = 1
    return d


def save_ledger(course_dir: str, data: dict) -> None:
    from ledger import atomic_write_json
    os.makedirs(os.path.dirname(ledger_path(course_dir)), exist_ok=True)
    atomic_write_json(ledger_path(course_dir), data)


def restore_archived_image(course_dir: str, sha: str, ext: str, *, cache=None) -> bool:
    if ext not in _RASTER_FORMATS:
        return False
    data = load_ledger(course_dir) if cache is None else cache
    entry = (data.get("by_sha1") or {}).get(sha) or {}
    if entry.get("archive_ext") != ext:
        return False
    try:
        raw = base64.b64decode(entry.get("raw_base64") or "", validate=True)
        if len(raw) > _READER_IMAGE_BYTES or hashlib.sha1(raw).hexdigest() != sha:
            return False
        store_image(course_dir, {"raw": raw, "sha1": sha, "ext": ext})
        return True
    except (ValueError, OSError):
        return False


def query_key(query: str) -> str:
    """缓存键**内容寻址**：同一个检索词问两遍不重复搜（省钱 + 幂等）。"""
    return hashlib.sha1((query or "").strip().lower().encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- 主流程

def find_images(course_dir: str, course: str, query: str, concept: str = "",
                *, force: bool = False, sources=None, fetch=None, gate=None,
                namer=None, limit=None, archive: bool = False) -> dict:
    """一条龙：多源找候选 → 白名单过滤 → 下载 → 落盘 → 闸门 → 记账。

    ★ 第一个参数是**课程目录**（不是库根）—— 和 `study.*` 的约定一致：
      账本必须落在 `<库>/<课>/.ledger/` 下，因为学习库的 `.gitignore` 只放行
      `/*/.ledger/**`（放在库根 `.ledger/` 的账本**不会入库**）。
      `course` 只用来拼页面地址 `/assets/<课>/web/…`。

    `sources/fetch/gate/namer` 是给测试注入的（缺省用真实现）。返回
    `{ok, query, tried, tried_by, errors, images:[…], cached}`。
    """
    q = (query or "").strip()[:200]
    if not q and not (concept or "").strip():
        return {"ok": False, "msg": "没有检索词（模型没写【图】那一行？）"}

    cache = load_ledger(course_dir)
    ck = query_key(("reader-figure-v1:" if archive else "") + (q or concept))
    if not force and ck in (cache.get("by_query") or {}):
        ent = cache["by_query"][ck]
        images = list(ent.get("images") or [])
        ready = bool(images)
        for it in images:
            sha, ext = str(it.get("sha1") or ""), str(it.get("ext") or ".png")
            if not os.path.isfile(os.path.join(web_dir(course_dir), sha + ext)):
                if not archive or not restore_archived_image(course_dir, sha, ext, cache=cache):
                    ready = False
                    break
        fresh_empty = (not images and ent.get("cache_revision") == 2
                       and 0 <= time.time() - float(ent.get("checked_at") or 0)
                       < NEGATIVE_CACHE_SECONDS)
        if ready or fresh_empty:
            return {"ok": bool(images), "cached": True, "query": q,
                    "tried": ent.get("tried") or 0,
                    "tried_by": ent.get("tried_by") or {},
                    "errors": ent.get("errors") or {},
                    "queries_by": ent.get("queries_by") or {},
                    "dropped": ent.get("dropped") or [],
                    "msg": ent.get("msg") or "",
                    "search_links": manual_search_links(concept or q),
                    "images": images}

    collect = collect_candidates
    fetch = fetch or download
    gate = gate or gate_image
    try:
        # 注入的 sources 只签 (query, concept)；真实现还要个 namer（猜 Wikimedia 文件名）
        got_src = sources(q, concept) if sources is not None \
            else collect(q, concept, namer=namer)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "query": q, "images": [],
                "search_links": manual_search_links(concept or q),
                "msg": f"搜图失败：{type(e).__name__}: {e}"}
    # 真源给的是 `items`（带许可/作者/原页）；测试注入的老式 sources 给 `urls` —— 两种都吃
    raw_items = list((got_src or {}).get("items") or [])
    if not raw_items:
        raw_items = [{"url": u} for u in ((got_src or {}).get("urls") or [])]
    items, seen_urls = [], set()
    for it in raw_items:
        if not isinstance(it, dict) or not item_allowed(it):
            continue
        key = _url_key(it["url"])
        if key not in seen_urls:
            seen_urls.add(key)
            items.append(it)
    items = items[:MAX_FETCH_ATTEMPTS]

    scored: list[dict] = []
    dropped: list[dict] = []          # 「为什么只有 1 张」要看得到原因（真跑时最需要这个）
    seen_shas, evaluated, attempted = set(), 0, 0
    for idx, it in enumerate(items):
        if evaluated >= (min(MAX_CANDIDATES,max(1,int(limit))) if limit else MAX_CANDIDATES):
            break
        u = str(it.get("url") or "")
        attempted += 1
        got = fetch(u)
        if not got:
            # 说清可能的原因：真跑时 3 条 Commons **原图**就是栽在体积上限上（不是"不可达"）
            dropped.append({"url": unwrap_proxy(u),
                            "why": f"下不动或不是图（可能：图床不可达 / 非图片 / "
                                   f"超过 {MAX_BYTES // 1024 // 1024}MB 上限）"})
            continue                     # 下不动就丢（可达性是唯一判据）
        if got["sha1"] in seen_shas:
            dropped.append({"url": unwrap_proxy(u), "why": "与已有候选图片内容相同"})
            continue
        seen_shas.add(got["sha1"])
        name = store_image(course_dir, got)
        evaluated += 1
        g = gate(os.path.join(web_dir(course_dir), name), concept or q)
        if g is not None and not g.get("ok"):
            # 闸门明确否掉 → 不再引用它（文件只在**没被别处引用**时才删，见 _drop_file）
            _drop_file(course_dir, cache, got["sha1"], name, keep=True)
            dropped.append({"url": unwrap_proxy(u), "why": "闸门判为不相关"})
            continue
        # 判不了（g is None）→ 照收但标"未经核对"；分数按 0.5 算，不占便宜也不吃亏
        score = 0.5 if g is None else float(g.get("score", 0.5))
        # ★ 把**源条目的元数据**（许可/作者/原页）一起带上：它在这条链上只能活到这里，
        #   下面的排序循环里 `it` 换成打分项了（真跑时许可就是这么丢的）。
        scored.append({"idx": idx, "score": score, "name": name, "url": u, "got": got,
                       "gate": None if g is None else True,
                       "caption": (g or {}).get("caption") or it.get("title") or "",
                       "src_item": it})

    # ★ 多候选**打分排序**：分高的在前；同分保持收集顺序（Wikimedia → EPMC → 必应 的质量序）
    scored.sort(key=lambda x: (-x["score"], x["idx"]))
    kept: list[dict] = []
    for pos, it in enumerate(scored):
        got, u = it["got"], it["url"]
        meta = it.get("src_item") or {}          # ★ 源条目的许可/作者/原页（别丢）
        if pos >= (min(MAX_IMAGES,max(1,int(limit))) if limit else MAX_IMAGES):
            # 排在后面没上屏 → 不再引用它（文件同样只在没被别处引用时才删）
            _drop_file(course_dir, cache, got["sha1"], it["name"], keep=True)
            dropped.append({"url": unwrap_proxy(u),
                            "why": f"打分 {it['score']:.2f} 排在第 {pos + 1}，只上屏前 {MAX_IMAGES} 张"})
            continue
        kept.append({"sha1": got["sha1"], "ext": got["ext"],
                     "url": unwrap_proxy(u),          # 出处：记**真源**地址
                     "fetch_url": u,                  # 实际取图地址（可能是代理，重取靠它）
                     "domain": host_of(u),
                     "via": got.get("via") or "direct",
                     "score": round(float(it["score"]), 2),
                     "caption": it["caption"],
                     "gate": it["gate"],
                     # ★ 许可与作者（Wikimedia API / Openverse 给的）—— 把"标出处"升级成"标许可"
                     "license": str(meta.get("license") or "")[:80],
                     "author": str(meta.get("author") or "")[:80],
                     "source_page": str(meta.get("source_page") or "")[:300],
                     "title": str(meta.get("title") or "")[:120],
                     "at": _now()})
        entry = cache.setdefault("by_sha1", {}).setdefault(got["sha1"], {})
        entry.update({
            "url": unwrap_proxy(u), "fetch_url": u, "domain": host_of(u),
            "license": str(meta.get("license") or "")[:80],
            "author": str(meta.get("author") or "")[:80],
            "at": _now(), "mime": got.get("mime") or "", "bytes": got.get("bytes") or 0})
        if archive:
            entry.update(archive_ext=got["ext"], raw_base64=base64.b64encode(got["raw"]).decode("ascii"))

    msg = "" if kept else "免费图源这次没找到能用的图，可以重试或打开图片搜索。"
    ent = {
        "query": q, "at": _now(), "tried": attempted, "images": kept,
        "cache_revision": 2, "checked_at": time.time(), "msg": msg,
        "evaluated": evaluated,
        "dropped": dropped,
        "errors": (got_src or {}).get("errors") or {},
        "queries_by": (got_src or {}).get("queries_by") or {},
        "tried_by": (got_src or {}).get("tried") or {}}
    cache.setdefault("by_query", {})[ck] = ent
    save_ledger(course_dir, cache)
    return {"ok": bool(kept), "cached": False, "query": q, "tried": attempted,
            "evaluated": evaluated, "msg": msg,
            "search_links": manual_search_links(concept or q),
            "tried_by": (got_src or {}).get("tried") or {},
            "queries_by": (got_src or {}).get("queries_by") or {},
            "errors": (got_src or {}).get("errors") or {},
            "images": kept, "dropped": dropped}


def images_for_page(course_dir: str, lesson: str, page: int = 0) -> list[dict]:
    """页面/笔记/卡片都用它：这一节（或这一页）配过哪些图，带出可直接用的地址。"""
    import study
    out: list[dict] = []
    for it in study.images_of(course_dir, lesson, page):
        if it.get("kind") in DISPLAY_FIGURE_KINDS:
            continue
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
        if it.get("kind") in DISPLAY_FIGURE_KINDS or study.stem_of(it.get("lesson") or "") != stem:
            continue
        sha = str(it.get("sha1") or "")
        if not sha or sha in seen:
            continue
        seen.add(sha)
        page = int(it.get("p") or 0)
        out.setdefault(page, []).append(
            {**it, "file": f"{sha}{it.get('ext') or '.png'}"})
    return out
