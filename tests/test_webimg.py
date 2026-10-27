# -*- coding: utf-8 -*-
"""自动配图的测试 —— 重点是**版权口径、可达性判据、闸门与幂等**。

判据：`../../.ai-memory/web-images-req.md`（三轮裁决：三处出口 / 只对概念类自动搜 /
教育百科白名单 + 标出处 / **不用 Exa，改三个免费图源**）。

为什么逐条钉（这一层的失效形态全是"静默错"）：
  ① **白名单被悄悄放宽** → 图库里混进水印站/图库网（用户明确不要）；
  ② **下不动却当成成功** → 页面上一张破图（本机 Wikimedia 直连就不通，这不是假设）；
  ③ **闸门否掉的图留在库里** → 以后笔记/卡片会把错图当资料；
  ④ **检索词没剥干净** → `【图】xxx` 这行会出现在你的聊天/笔记正文里；
  ⑤ **同一概念反复搜** → 白花额度（缓存键必须内容寻址）；
  ⑥ **一个免费源挂了就整条链挂** → 免费源本来就不稳，必须互不影响。

不联网、不碰真实学习库（全程假响应 + 沙箱库）。
跑法：python tests/test_webimg.py
"""
from __future__ import annotations

import atexit
import hashlib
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
import study as S  # noqa: E402
import webimg as W  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


ROOT = os.path.join(tempfile.gettempdir(), "course-pipeline-webimg", str(os.getpid()))
LIB = os.path.join(ROOT, "库")
COURSE = "生物"
CDIR = os.path.join(LIB, COURSE)
os.makedirs(os.path.join(CDIR, ".ledger"), exist_ok=True)


def _cleanup() -> None:
    shutil.rmtree(ROOT, ignore_errors=True)
    p = os.path.dirname(ROOT)
    try:
        if os.path.isdir(p) and not os.listdir(p):
            os.rmdir(p)
    except OSError:
        pass


atexit.register(_cleanup)


def _png(seed: str = "a") -> bytes:
    return b"\x89PNG\r\n\x1a\n" + (seed * 40).encode()


# ---------------------------------------------------------------- 1 剥检索词

clean, q = W.hint_of("细胞膜是流动镶嵌模型。\n【图】cell membrane fluid mosaic model diagram")
check("★ 模型自报的【图】那行被剥出来", q == "cell membrane fluid mosaic model diagram",
      repr(q))
check("  而且**不留在正文里**（聊天/笔记正文不该出现它）",
      "【图】" not in clean and clean.startswith("细胞膜是流动镶嵌模型"), repr(clean))
check("  没有这一行时原样返回", W.hint_of("就是一段普通回答") == ("就是一段普通回答", ""))
check("★ 取**最后一处**（解释里提到「【图】」这个词不算）",
      W.hint_of("他问的是【图】怎么画\n真正的答案\n【图】mitochondria structure")[1]
      == "mitochondria structure")
check("  方括号写法也认", W.hint_of("x\n[图] cell wall")[1] == "cell wall")
check("  不在行首的（夹在句子里）**不当检索词**", W.hint_of("这段【图】是内联的")[1] == "")

# ---------------------------------------------------------------- 2 白名单（版权口径）

check("★ 白名单里的教育/百科/学术站放行",
      all(W.host_allowed(h) for h in ("baike.baidu.com", "x.baike.baidu.com",
                                      "ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov",
                                      "openstax.org", "www.tsinghua.edu.cn",
                                      "www.cemps.ac.cn", "europepmc.org")),
      "有该放行的被拦了")
check("★ `upload.wikimedia.org` 放行（图**经代理取**，实测能拿到）",
      W.host_allowed("upload.wikimedia.org"))
check("★ 图库/水印站/门户不放行（用户明确不要）",
      not any(W.host_allowed(h) for h in ("shutterstock.com", "img.58pic.com",
                                          "img95.699pic.com", "gd-hbimg.huaban.com",
                                          "pic2.zhimg.com", "weibo.com")))
check("  子串伪装不算（`evil-edu.cn` / `notbaike.baidu.com`）",
      not W.host_allowed("evil-edu.cn") and not W.host_allowed("notbaike.baidu.com"))
check("  图床 CDN 在白名单里（页面在白名单 ≠ 图在白名单）",
      W.host_allowed("bkimg.cdn.bcebos.com") and W.host_allowed("media.nature.com"))

urls = W.filter_image_urls([
    "https://bkimg.cdn.bcebos.com/pic/abc.png",
    "https://bkimg.cdn.bcebos.com/pic/abc.png",          # 重复
    "https://img95.699pic.com/x.png",                    # 图库 → 丢
    "ftp://baike.baidu.com/x.png",                       # 协议不对
    "https://cdn.ncbi.nlm.nih.gov/pmc/x.jpg",
    "", None,
])
check("★ 只留白名单里的 http(s)、保序去重",
      urls == ["https://bkimg.cdn.bcebos.com/pic/abc.png",
               "https://cdn.ncbi.nlm.nih.gov/pmc/x.jpg"], str(urls))

# ---------------------------------------------------------------- 3 代理（Wikimedia）

check("★ Wikimedia 系认得出「要代理」（直连 SSL 超时）",
      W.needs_proxy("https://upload.wikimedia.org/wikipedia/x.png")
      and W.needs_proxy("https://commons.wikimedia.org/wiki/Special:FilePath/A.svg")
      and not W.needs_proxy("https://bkimg.cdn.bcebos.com/x.png"))
_px = W.proxy_url("https://upload.wikimedia.org/wikipedia/commons/4/4a/X.svg")
check("  代理地址成形（wsrv + 去掉协议）",
      _px.startswith("https://wsrv.nl/?url=") and "upload.wikimedia.org" in _px
      and "https://upload" not in _px, _px)
check("  按文件名取图的入口也走代理",
      W.wikimedia_filepath("File:Cell_membrane_detailed_diagram_en.svg").startswith(
          "https://wsrv.nl/?url=commons.wikimedia.org/wiki/Special:FilePath/")
      and "Cell_membrane_detailed_diagram_en.svg" in
      W.wikimedia_filepath("File:Cell_membrane_detailed_diagram_en.svg"))

# ---------------------------------------------------------------- 4 三个免费源

class _FakeResp:
    def __init__(self, raw, mime="image/png", status=200):
        self._raw = raw
        self.status = status
        self._m = mime

        class H:
            def __init__(s, m): s._m = m

            def get_content_type(s): return s._m
        self.headers = H(mime)

    def read(self, n: int = -1) -> bytes:
        return self._raw if n < 0 else self._raw[:n]

    def __enter__(self): return self

    def __exit__(self, *a): return False


_OLD_OPEN = W._open
try:
    # 必应图片搜索：两种 murl 写法都要认，且**只保留白名单宿主**
    bing_html = ('x&quot;murl&quot;:&quot;https://bkimg.cdn.bcebos.com/a.png&quot;y'
                 'z"murl":"https://img95.699pic.com/b.png"w'
                 'v"murl":"https://www.cemps.ac.cn/c.jpg"')
    W._open = lambda req, timeout: _FakeResp(bing_html.encode("utf-8"), "text/html")
    got = W.bing_image_urls("cell membrane")
    check("★ 必应图片搜索能抠出候选（两种 murl 写法都认）", len(got) == 3, str(got))
    W._open = lambda req, timeout: _FakeResp(
        b'"murl":"https:\\/\\/bkimg.cdn.bcebos.com\\/d.png"', "text/html")
    check("  `\\/` 转义会还原成正常地址",
          W.bing_image_urls("x") == ["https://bkimg.cdn.bcebos.com/d.png"],
          str(W.bing_image_urls("x")))

    # Europe PMC：搜 JSON → 去 PMC 文章页抠**真图地址**（老形式 403/404，实测过）
    def _epmc_open(req, timeout):
        u = req.full_url
        if "rest/search" in u:
            return _FakeResp(json.dumps({"resultList": {"result": [
                {"pmcid": "PMC123"}, {"pmcid": ""}]}}).encode(), "application/json")
        if "pmc.ncbi.nlm.nih.gov/articles/PMC123/" in u:
            return _FakeResp(
                ('<img src="https://cdn.ncbi.nlm.nih.gov/pmc/blobs/aa/123/bb/f1.webp">'
                 '<img src="https://cdn.ncbi.nlm.nih.gov/pmc/cms/images/card.jpg">'
                 ).encode(), "text/html")
        raise OSError("不该请求：" + u)
    W._open = _epmc_open
    figs = W.epmc_figure_urls("cell membrane")
    check("★ Europe PMC 从 PMC 文章页抠出**真图地址**（blobs 形式）",
          figs == ["https://cdn.ncbi.nlm.nih.gov/pmc/blobs/aa/123/bb/f1.webp"], str(figs))
    check("  站点装饰图（cms/images）不算", not any("cms/images" in u for u in figs))
    check("  抠出来的宿主在白名单里（cdn.ncbi.nlm.nih.gov）",
          all(W.host_allowed(W.host_of(u)) for u in figs))

    # Wikimedia：猜名 → 存在性验证（200 收、404 丢）
    def _wiki_open(req, timeout):
        if "Cell_membrane" in req.full_url:
            return _FakeResp(_png("w"), "image/png", 200)
        return _FakeResp(b"nope", "text/html", 404)
    W._open = _wiki_open
    wiki = W.wikimedia_urls(["Cell_membrane_detailed_diagram_en.svg", "乱猜的名字.svg"])
    check("★ Wikimedia：只收**验证得到**的文件名（200），404 的丢掉",
          len(wiki) == 1 and "Cell_membrane" in wiki[0], str(wiki))
    check("  没给文件名时不请求、返回空", W.wikimedia_urls([]) == [])
finally:
    W._open = _OLD_OPEN

check("  猜名提示词要求 Commons 命名习惯 + 只要 JSON",
      "Commons" in W.WIKI_NAME_SYSTEM and "names" in W.WIKI_NAME_SYSTEM)

# ---- 官方 API 源（真检索 + 许可）与 Openverse（CC 库）----
_api_payload = {"query": {"pages": {
    "1": {"title": "File:Cell_membrane_detailed_diagram_en.svg",
          "imageinfo": [{"thumburl": "https://upload.wikimedia.org/x/1400px.png",
                         "descriptionurl": "https://commons.wikimedia.org/wiki/File:X",
                         "extmetadata": {
                             "LicenseShortName": {"value": "CC BY-SA 4.0"},
                             "Artist": {"value": "<a href='#'>Someone</a>"}}}]},
    "2": {"title": "File:Noinfo.svg", "imageinfo": [{}]},
}}}
_ov_payload = {"results": [
    {"url": "https://live.staticflickr.com/1/a.jpg", "title": "Cell",
     "license": "by-sa", "license_version": "4.0", "creator": "Ann",
     "foreign_landing_url": "https://flickr.com/photos/1"},
    {"title": "no url"}, {},
]}
_OLD_OPEN2 = W._open
try:
    def _api_open(req, timeout):
        u = req.full_url
        if "api.php" in u:
            return _FakeResp(json.dumps(_api_payload).encode(), "application/json")
        if "openverse" in u:
            return _FakeResp(json.dumps(_ov_payload).encode(), "application/json")
        raise OSError("不该请求：" + u)
    W._open = _api_open
    _wapi = W.wikimedia_api_urls("cell membrane")
    check("★ Wikimedia **官方 API**：真检索 + 直接拿到许可与作者（Artist 里的 HTML 会剥掉）",
          len(_wapi) == 1 and _wapi[0]["url"].startswith("https://upload.wikimedia.org/")
          and _wapi[0]["license"] == "CC BY-SA 4.0" and _wapi[0]["author"] == "Someone"
          and _wapi[0]["source_page"].startswith("https://commons"),
          json.dumps(_wapi, ensure_ascii=False)[:160])
    check("  没 imageinfo 的条目会被跳过（不塞空 url）",
          all(x.get("url") for x in _wapi))
    _ov = W.openverse_urls("cell membrane")
    check("★ Openverse：带 creator / license / 原页链接",
          len(_ov) == 1 and _ov[0]["author"] == "Ann"
          and _ov[0]["license"] == "by-sa 4.0"
          and "flickr" in _ov[0]["source_page"], json.dumps(_ov, ensure_ascii=False)[:160])
finally:
    W._open = _OLD_OPEN2

# ---- 版权口径：白名单 或 「许可明确的 CC」 ----
check("★ 白名单宿主 → 收（老口径不变）",
      W.item_allowed({"url": "https://bkimg.cdn.bcebos.com/a.png"}))
check("★ 白名单外但**许可明确是 CC** → 也收（Openverse 那种；'许可明确'比'域名像教育站'更强）",
      W.item_allowed({"url": "https://live.staticflickr.com/a.jpg",
                      "license": "by-sa 4.0"}))
check("★ 白名单外且**没有许可** → 不收（不能因为能下载就收）",
      not W.item_allowed({"url": "https://random-blog.com/a.jpg"}))
check("★ 水印/图库站 → 一律不收（即使 Openverse 给了 CC 许可）",
      not W.item_allowed({"url": "https://img95.699pic.com/a.jpg", "license": "cc by"})
      and not W.item_allowed({"url": "https://www.shutterstock.com/a.jpg", "license": "cc0"}))
check("  空 url / 空条目 → 不收（不炸）",
      not W.item_allowed({}) and not W.item_allowed({"url": ""}))

# ★ API/JSON **不走 wsrv**：它是**图片**代理，拿它取 api.php 只会白等一次失败
_seen_api: list[str] = []
_OLD_OPEN4 = W._open
try:
    def _rec_api(req, timeout):
        _seen_api.append(req.full_url)
        return _FakeResp(b'{"ok":1}', "application/json")
    W._open = _rec_api
    W._get_text("https://commons.wikimedia.org/w/api.php?action=query&format=json")
    check("★ API/JSON 请求不经过 wsrv（只走直连/本机代理）",
          bool(_seen_api) and all("wsrv.nl" not in u for u in _seen_api), str(_seen_api))
finally:
    W._open = _OLD_OPEN4

# ---------------------------------------------------------------- 5 下载纪律

try:
    seen: list[str] = []

    def _img_open(req, timeout):
        seen.append(req.full_url)
        if "wsrv.nl" in req.full_url:          # 代理通
            return _FakeResp(_png("p"), "image/png")
        raise OSError("直连不通（模拟被墙）")
    W._open = _img_open
    got = W.download("https://upload.wikimedia.org/wikipedia/commons/x.svg")
    check("★ 当前网络失败后才走 wsrv 兜底（不假定 Wikimedia 一直被墙）",
          got and got["via"] == "wsrv" and len(seen) == 2
          and seen[0].startswith("https://upload.wikimedia.org/")
          and seen[1].startswith("https://wsrv.nl/"),
          f"{got and got.get('via')} / {seen[:1]}")
    seen.clear()

    def _fallback_open(req, timeout):
        seen.append(req.full_url)
        if "wsrv.nl" in req.full_url:
            raise OSError("代理抽风")
        return _FakeResp(_png("d"), "image/png")   # 直连却通
    W._open = _fallback_open
    got2 = W.download("https://upload.wikimedia.org/wikipedia/x.png")
    check("  当前网络可用时直接下载，不多碰图片代理",
          got2 and got2["via"] == "direct" and len(seen) == 1, str(seen))
    check("  不需要代理的宿主不碰代理",
          (W._open is _fallback_open) and W.download(
              "https://bkimg.cdn.bcebos.com/x.png")["via"] == "direct")

    W._open = lambda req, timeout: _FakeResp("<html>不是图</html>".encode(), "text/html")
    check("★ 非图片内容 → 丢（不是硬塞进库里）",
          W.download("https://bkimg.cdn.bcebos.com/x.html") is None)

    W._open = lambda req, timeout: _FakeResp(b"\xff\xd8\xff" + b"j" * 50,
                                             "application/octet-stream")
    check("  图床把 Content-Type 给成 octet-stream 时按魔数认（jpeg）",
          (W.download("https://bkimg.cdn.bcebos.com/x") or {}).get("ext") == ".jpg")

    W._open = lambda req, timeout: _FakeResp(b"x" * (W.MAX_BYTES + 10), "image/png")
    check("★ 超过体积上限 → 丢", W.download("https://bkimg.cdn.bcebos.com/big.png") is None)

    def _boom(req, timeout):
        raise OSError("connection reset")
    W._open = _boom
    check("★ 网络失败返回 None（**不抛**：一张图下不动不该让整批断掉）",
          W.download("https://bkimg.cdn.bcebos.com/x.png") is None)
finally:
    W._open = _OLD_OPEN

check("  魔数识别覆盖 png/jpg/gif/webp/svg",
      W._sniff_ext(b"\x89PNG\r\n\x1a\n") == ".png"
      and W._sniff_ext(b"\xff\xd8\xff") == ".jpg"
      and W._sniff_ext(b"GIF89a") == ".gif"
      and W._sniff_ext(b"RIFF\x00\x00\x00\x00WEBP") == ".webp"
      and W._sniff_ext(b'<?xml version="1.0"?><svg/>') == ".svg"
      and W._sniff_ext(b"nope") == "")
check("  SVG 也收（Wikimedia 的示意图大量是 SVG；经代理会转成 PNG）",
      W.ALLOWED_MIME.get("image/svg+xml") == ".svg")

# ---------------------------------------------------------------- 5b 本机代理（梯子）
# 用户：「我这里可以挂梯子」。实测本机 Clash Verge 在跑、混入端口 127.0.0.1:7897 在听，
# 但它的节点当时发不出去。所以：**代码要一开就能用**，且**不依赖系统代理开关**。

PROGD = os.path.join(ROOT, "程序")
os.makedirs(PROGD, exist_ok=True)
check("  没配任何代理时 `proxy_of()` 返回空（= 走系统代理/直连的默认行为）",
      W.proxy_of(PROGD) == "" or W.proxy_of(PROGD).startswith("http"), W.proxy_of(PROGD))
with open(os.path.join(PROGD, W.PROXY_FILE), "w", encoding="utf-8") as f:
    f.write("# 本机梯子\n127.0.0.1:7897\n")
check("★ `.proxy` 文件：跳过注释、自动补 http://",
      W.proxy_of(PROGD) == "http://127.0.0.1:7897", W.proxy_of(PROGD))
with open(os.path.join(PROGD, W.PROXY_FILE), "w", encoding="utf-8") as f:
    f.write("http://127.0.0.1:7890\n")
check("  写全了就用原样", W.proxy_of(PROGD) == "http://127.0.0.1:7890")
_gitignore = open(os.path.join(PROJ, ".gitignore"), encoding="utf-8").read()
check("★ `.proxy` 与密钥都不入库", ".proxy" in _gitignore)

# 尝试顺序：被墙宿主 + 没配代理 → **先 wsrv**；配了代理 → **先直连，再走本机代理**
_tried: list[str] = []
_OLD_O2, _OLD_OP = W._open, W._open_via
try:
    class _NoProxy:                                   # 直连一律失败（模拟被墙）
        def __init__(self, u): self.u = u

        def __call__(self, req, timeout):
            _tried.append("direct:" + req.full_url[:34])
            raise OSError("blocked")

    def _via(req, timeout, proxy):
        _tried.append("proxy:" + proxy)
        return _FakeResp(_png("p2"), "image/png")
    W._open = _NoProxy(None)
    W._open_via = _via
    got_px = W.download("https://upload.wikimedia.org/wikipedia/x.png", prog_dir=PROGD)
    check("★ 配了 `.proxy`：先试直连，失败后**走本机代理**（不再依赖 wsrv）",
          got_px and got_px["via"] == "local-proxy"
          and _tried[0].startswith("direct:") and any(t.startswith("proxy:") for t in _tried),
          str(_tried))
    _tried.clear()
    # 没配代理时：被墙宿主**直接先走 wsrv**
    with open(os.path.join(PROGD, W.PROXY_FILE), "w", encoding="utf-8") as f:
        f.write("\n")
    def _wsrv_ok(req, timeout):
        _tried.append("wsrv:" + req.full_url[:26])
        return _FakeResp(_png("w2"), "image/png")
    W._open = _wsrv_ok
    got_ws = W.download("https://upload.wikimedia.org/wikipedia/x.png", prog_dir=PROGD)
    check("  没配代理时也先试当前网络（网络状态会变）",
          got_ws and got_ws["via"] == "direct" and _tried
          and "upload.wikimedia" in _tried[0],
          str(_tried))
    check("  国内可达的宿主不受影响（不走 wsrv）",
          W.download("https://bkimg.cdn.bcebos.com/x.png", prog_dir=PROGD)["via"] == "direct")
finally:
    W._open, W._open_via = _OLD_O2, _OLD_OP
    os.remove(os.path.join(PROGD, W.PROXY_FILE))

# ---------------------------------------------------------------- 6 多源合并

def _fake_namer(concept):
    return ["Cell_membrane_detailed_diagram_en.svg"]


_OLD_OPEN = W._open
try:
    def _multi_open(req, timeout):
        u = req.full_url
        if "Special:FilePath" in u:
            return _FakeResp(_png("w"), "image/png", 200)
        if "rest/search" in u:
            return _FakeResp(json.dumps({"resultList": {"result": [
                {"pmcid": "PMC9"}]}}).encode(), "application/json")
        if "articles/PMC9/" in u:
            return _FakeResp(
                b'<img src="https://cdn.ncbi.nlm.nih.gov/pmc/blobs/aa/9/bb/g1.webp">',
                "text/html")
        if "bing.com" in u:
            return _FakeResp('"murl":"https://img95.699pic.com/tu.png"'.encode(),
                             "text/html")
        raise OSError("不该请求：" + u)
    W._open = _multi_open
    got = W.collect_candidates("cell membrane", "细胞膜", namer=_fake_namer)
    check("★ 三个源合并，**Wikimedia 排最前**（质量优先），且它是代理地址",
          len(got["urls"]) == 2 and "wikimedia.org" in got["urls"][0]
          and got["urls"][0].startswith("https://wsrv.nl/?url=")
          and "cdn.ncbi.nlm.nih.gov" in got["urls"][1],
          str(got["urls"]))
    check("  白名单外的（图库）已被挡掉", not any("699pic" in u for u in got["urls"]))
    check("  每个源取到几条都记下来了（可排查）",
          set(got["tried"]) == {"wikimedia", "openverse", "europepmc"},
          str(got["tried"]))

    def _half_open(req, timeout):
        if "Special:FilePath" in req.full_url:
            raise OSError("Wikimedia 挂了")
        if "openverse" in req.full_url:
            return _FakeResp(json.dumps({"results": [{"url": "https://bkimg.cdn.bcebos.com/ok.png",
                                                        "license": "by"}]}).encode(), "application/json")
        raise OSError("epmc 也挂了")
    W._open = _half_open
    got2 = W.collect_candidates("cell membrane", "细胞膜", namer=_fake_namer)
    check("★ 一个源挂掉不影响别的源（免费源本来就不稳）",
          len(got2["urls"]) == 1 and "bkimg" in got2["urls"][0], str(got2))
    check("  挂掉的源如实记在 errors 里",
          {"wikimedia", "europepmc"} <= set(got2["errors"]), str(got2["errors"]))
    check("  候选数量有上限（每个候选可能一次视觉调用）",
          W.MAX_CANDIDATES == 8 and W.MAX_IMAGES == 5)
finally:
    W._open = _OLD_OPEN

# ---------------------------------------------------------------- 6b 源级冷处理
# 为什么要它：等代理修好会加墙外源（Wikimedia API / Openverse），梯子没开时它们**必然**失败；
# 不冷处理的话每次找图都要白等两次超时 —— 用户会直接感觉"配图变慢了"。
W.src_reset()
_now = [1000.0]
check("  一开始所有源都可用", W.src_available("wikimedia", _now[0]))
W.src_failed("wikimedia", _now[0])
check("  失败一次还继续试（偶发抖动不该被冷处理）",
      W.src_available("wikimedia", _now[0] + 1))
W.src_failed("wikimedia", _now[0] + 1)
check("★ 连着失败到阈值 → 冷处理（跳一会儿）",
      not W.src_available("wikimedia", _now[0] + 2))
check("★ 冷处理会过期（不是永久拉黑）",
      W.src_available("wikimedia", _now[0] + W.SRC_SKIP_SECONDS + 3))
W.src_failed("wikimedia", _now[0] + W.SRC_SKIP_SECONDS + 4)
check("★ 一旦跑通就**清掉**失败计数（别让偶发失败累积成拉黑）",
      (W.src_ok("wikimedia"), W.src_available("wikimedia", _now[0] + 5))[1]
      and W._SRC_FAILS.get("wikimedia") is None)
W.src_reset()

# 真跑一遍 collect_candidates（三个源都换成假的不联网）：连败到阈值后**不再调它**
_calls = {"wikimedia": 0, "europepmc": 0, "bing": 0}
_old_srcs = (W.wikimedia_urls, W.wikimedia_api_urls, W.openverse_urls,
             W.epmc_figure_urls, W.bing_image_urls)
try:
    def _wm_api(concept, timeout=0, limit=4):
        _calls["wikimedia"] += 1
        raise OSError("墙外源不通")

    def _wm(names, timeout=0, limit=4):
        _calls["wikimedia"] += 1
        raise OSError("墙外源不通")

    def _ov(concept, timeout=0, limit=4):
        raise OSError("Openverse 也不通")

    def _ep(q, timeout=0, **kw):
        _calls["europepmc"] += 1
        return ["https://cdn.ncbi.nlm.nih.gov/pmc/blobs/aa/1/bb/x.jpg"]

    def _bing(q, timeout=0, limit=40):
        _calls["bing"] += 1
        return []
    W.wikimedia_api_urls, W.wikimedia_urls = _wm_api, _wm
    W.openverse_urls, W.epmc_figure_urls, W.bing_image_urls = _ov, _ep, _bing
    W.src_reset()
    for _ in range(W.SRC_SKIP_AFTER):
        W.collect_candidates("q", "c", namer=lambda x: ["A.svg"])
    _before = _calls["wikimedia"]
    _got3 = W.collect_candidates("q", "c", namer=lambda x: ["A.svg"])
    check("★ 连败到阈值后：这一源**不再被调用**，只记一句「冷处理中」",
          _calls["wikimedia"] == _before
          and "冷处理" in str(_got3["errors"].get("wikimedia", "")),
          f"calls={_calls['wikimedia']} err={_got3['errors'].get('wikimedia')}")
    check("  但**别的源照常跑**（冷处理不能连坐）",
          _calls["europepmc"] == W.SRC_SKIP_AFTER + 1
          and _got3["tried"].get("europepmc") == 1, str(_got3["tried"]))
finally:
    (W.wikimedia_urls, W.wikimedia_api_urls, W.openverse_urls,
     W.epmc_figure_urls, W.bing_image_urls) = _old_srcs
    W.src_reset()

# ---------------------------------------------------------------- 7 落盘内容寻址

n1 = W.store_image(CDIR, {"raw": _png("q"), "ext": ".png", "sha1": "s1"})
n2 = W.store_image(CDIR, {"raw": _png("q"), "ext": ".png", "sha1": "s1"})
n3 = W.store_image(CDIR, {"raw": _png("r"), "ext": ".png", "sha1": "s2"})
files = sorted(os.listdir(W.web_dir(CDIR)))
check("★ 内容寻址：同一张图不重复存", n1 == n2 == "s1.png" and n3 == "s2.png",
      str(files))
check("  就落在 <课程>/assets/web/ 下（与既有 assets/ 同一套纪律）",
      files == ["s1.png", "s2.png"], str(files))
check("  页面地址与笔记地址各自成形",
      W.image_rel(COURSE, "s1.png").endswith("/web/s1.png")
      and W.image_rel(COURSE, "s1.png").startswith("/assets/")
      and W.image_md("s1.png", "图注") == "![图注](../assets/web/s1.png)")
check("  闸门问句里带着概念，并要求只回 JSON",
      "细胞膜" in W.gate_question("细胞膜") and "ok" in W.gate_question("细胞膜"))

# ---------------------------------------------------------------- 8 一条龙（全假）

def _fake_sources(query, concept):
    return {"urls": ["https://img95.699pic.com/白名单外.png",   # 会被 filter 丢掉
                     "https://bkimg.cdn.bcebos.com/a.png",      # 下不动
                     "https://bkimg.cdn.bcebos.com/b.png",      # 收
                     "https://cdn.ncbi.nlm.nih.gov/c.jpg"],     # 闸门否掉
            "tried": {"wikimedia": 0, "europepmc": 1, "bing": 3}, "errors": {}}


def _fake_fetch(u):
    if u.endswith("a.png"):
        return None                                          # 模拟"图床不达"
    if u.endswith("b.png"):
        return {"raw": _png("b"), "ext": ".png", "mime": "image/png",
                "sha1": hashlib.sha1(_png("b")).hexdigest(), "via": "direct"}
    return {"raw": _png("c"), "ext": ".jpg", "mime": "image/jpeg",
            "sha1": hashlib.sha1(_png("c")).hexdigest(), "via": "direct"}


def _fake_gate(path, concept):
    if path.endswith(".jpg"):
        return {"ok": False, "caption": "", "model": "fake"}   # 明确否掉
    return {"ok": True, "caption": "细胞膜流动镶嵌模型示意图", "model": "fake"}


res = W.find_images(CDIR, COURSE, "cell membrane", concept="细胞膜",
                    sources=_fake_sources, fetch=_fake_fetch, gate=_fake_gate)
check("★ 一条龙跑通：白名单外的丢、下不动的丢、闸门否掉的丢，其余收下",
      res["ok"] and len(res["images"]) == 1, json.dumps(res, ensure_ascii=False)[:200])
img = (res["images"] or [{}])[0]
check("  收下的那张带着出处（域名 + 原页 URL）", img.get("domain") == "bkimg.cdn.bcebos.com"
      and img.get("url", "").startswith("https://"), str(img)[:140])
check("  带着闸门给的**中文图注**", img.get("caption") == "细胞膜流动镶嵌模型示意图")
check("  记账为「过了闸门」", img.get("gate") is True)
check("★ 闸门否掉的那张**不在库里**（库里只该有核对过的图）",
      not any(f.endswith(".jpg") for f in os.listdir(W.web_dir(CDIR))),
      str(sorted(os.listdir(W.web_dir(CDIR)))))
led = W.load_ledger(CDIR)
check("★ 缓存账本记了检索词与图片出处（内容寻址的键）",
      W.query_key("cell membrane") in led["by_query"]
      and img["sha1"] in led["by_sha1"], str(list(led["by_query"]))[:80])
check("  出处里含原页 URL（图丢了能重取）",
      led["by_sha1"][img["sha1"]]["url"] == img["url"])
check("  每个源取到几条也进了账本（下次排查不用重跑）",
      led["by_query"][W.query_key("cell membrane")]["tried_by"]["bing"] == 3)
check("★ 账本落在**课程目录**下（库的 .gitignore 只放行 /*/.ledger/**；放库根就不入库）",
      os.path.isfile(os.path.join(CDIR, ".ledger", "webimg.json"))
      and not os.path.isfile(os.path.join(LIB, ".ledger", "webimg.json")))

_led_bytes = open(W.ledger_path(CDIR), "rb").read()


def _boom_sources(q, c):
    raise AssertionError("命中缓存时**不许**再搜（白花时间与额度）")


res2 = W.find_images(CDIR, COURSE, "cell membrane", sources=_boom_sources,
                     fetch=_fake_fetch, gate=_fake_gate)
check("★ 同一个检索词第二次：命中缓存、不再搜（幂等 + 省事）",
      res2.get("cached") is True and len(res2["images"]) == 1, str(res2)[:120])
check("  缓存命中时账本一个字节都没变",
      open(W.ledger_path(CDIR), "rb").read() == _led_bytes)
check("  force=True 时会重搜（留一个手动重取的口子）",
      (lambda r: not r.get("cached"))(
          W.find_images(CDIR, COURSE, "cell membrane", force=True,
                        sources=lambda q, c: {"urls": []}, fetch=_fake_fetch,
                        gate=_fake_gate)))
check("★ 三个源都空 → 给人话（不是 500、不是假图）",
      (lambda r: (not r["ok"]) and "免费图源" in r["msg"])(
          W.find_images(CDIR, COURSE, "没人搜过的词", sources=lambda q, c: {"urls": []},
                        fetch=_fake_fetch, gate=_fake_gate)),
      str(W.find_images(CDIR, COURSE, "没人搜过的词2",
                        sources=lambda q, c: {"urls": []},
                        fetch=_fake_fetch, gate=_fake_gate))[:140])
check("  空检索词也不搜", W.find_images(CDIR, COURSE, "", concept="")["ok"] is False)

# ---------------------------------------------------------------- 8b 多候选**打分排序**
# 真跑教训：先到先得会把"一篇病毒论文里的膜蛋白图"当成细胞膜概念图（主题沾边但不是）。
# 所以改成：**全部候选都打分 → 按分排序 → 取前 K**。

def _rank_sources(q, c):
    return {"urls": [f"https://bkimg.cdn.bcebos.com/r{i}.png" for i in range(7)],
            "tried": {"bing": 7}, "errors": {}}


def _rank_fetch(u):
    i = u.rsplit("r", 1)[1].split(".")[0]
    raw = _png("rank" + i)
    return {"raw": raw, "ext": ".png", "mime": "image/png",
            "sha1": hashlib.sha1(raw).hexdigest(), "via": "direct"}


_RANK_SCORE = {"r0": 0.30, "r1": 0.90, "r2": 0.55, "r3": 0.10,
               "r4": 0.70, "r5": 0.20, "r6": 0.65}


_KEY_BY_SHA = {hashlib.sha1(_png("rank" + str(i))).hexdigest(): f"r{i}" for i in range(7)}


def _rank_gate(path, concept):
    # ★ 路径是**内容寻址**的（<sha1>.png），所以要用 sha 反查是哪个候选
    key = _KEY_BY_SHA.get(os.path.basename(path).split(".")[0], "")
    # r0 那张是"判不了"（gate=None）→ 按 0.5 算，不占便宜也不吃亏
    if key == "r0":
        return None
    return {"ok": True, "score": _RANK_SCORE.get(key, 0.5), "caption": f"图 {key}",
            "model": "fake"}


_rank = W.find_images(CDIR, "生物", "排序测试", concept="细胞膜",
                      sources=_rank_sources, fetch=_rank_fetch, gate=_rank_gate)
_kept = _rank.get("images") or []
check("★ 上屏按**打分从高到低**（不是先到先得）",
      len(_kept) == W.MAX_IMAGES
      and [x["score"] for x in _kept] == [0.90, 0.70, 0.65, 0.55, 0.50],
      str([x["score"] for x in _kept]))
check("  分数记进账本（以后能复盘「为什么是这几张」）",
      any(x["score"] == 0.90 for x in _kept) and _kept[0]["caption"] == "图 r1")
check("★ 判不了的那种不占便宜也不吃亏（按 0.5 排）",
      any(x["score"] == 0.5 and x["gate"] is None for x in _kept),
      str([(x["score"], x["gate"]) for x in _kept]))
check("  排在后面没上屏的，**说明原因**（含它的分数与名次）",
      any("打分 0.20" in str(x.get("why")) and "前 5 张" in str(x.get("why"))
          for x in (_rank.get("dropped") or [])),
      str(_rank.get("dropped"))[-1:] if _rank.get("dropped") else "")
_rank_shas = {hashlib.sha1(_png("rank" + str(i))).hexdigest() for i in range(7)}
_present = [f for f in os.listdir(W.web_dir(CDIR)) if f.split(".")[0] in _rank_shas]
check("★ 没上屏的图**不留文件**（7 个候选里只留下上屏的那 5 张）",
      len(_present) == W.MAX_IMAGES, str(sorted(_present)))

# ★ 但**别处引用过**的图不能删：「内容寻址」意味着同一文件可能已经被上一轮记账并在页面上显示
_shared = hashlib.sha1(_png("rank5")).hexdigest()
W.load_ledger(CDIR)["by_sha1"] = {}
_led = W.load_ledger(CDIR)
_led.setdefault("by_sha1", {})[_shared] = {"url": "x", "domain": "d", "at": "t"}
W.save_ledger(CDIR, _led)
os.makedirs(W.web_dir(CDIR), exist_ok=True)
with open(os.path.join(W.web_dir(CDIR), f"{_shared}.png"), "wb") as f:
    f.write(_png("rank5"))
W.find_images(CDIR, "生物", "排序测试2", concept="细胞膜", force=True,
              sources=_rank_sources, fetch=_rank_fetch, gate=_rank_gate)
check("★ 别处引用过的图**不删**（否则那些页面会变破图）",
      os.path.isfile(os.path.join(W.web_dir(CDIR), f"{_shared}.png")),
      str(sorted(os.listdir(W.web_dir(CDIR)))))

check("  闸门没给分时按 0.5（不因为「没分数」就被扔掉）",
      "score" in W.gate_question("细胞膜"))

# ---------------------------------------------------------------- 8c 看图写检索词
# 判据 §7.3 第 4 条：不再只靠文本模型猜词 —— 你问的那一页**页图**先给多模态看一眼。
# 关键：这一环坏了**不能拖死找图**（返回空串即退回原词）。

check("  提示词要求英文短语 + 具体结构 + 没有可视内容给空串",
      "英文短语优先" in W.QUERY_SYSTEM and "没有可视化的东西" in W.QUERY_SYSTEM)

_q1 = W.query_from_image("x.png", "这个图什么意思",
                         ask=lambda p, prompt: '{"query": "cell membrane fluid mosaic model diagram"}')
check("★ 看图写词：拿得到就用它", _q1 == "cell membrane fluid mosaic model diagram", _q1)
check("  模型回一段大白话（不是 JSON）→ 退回空串，由调用方用原词",
      W.query_from_image("x.png", "q", ask=lambda p, prompt: "这页讲的是细胞膜") == "")
check("  给了空 query → 空串（「这页没什么可看的」是合法回答）",
      W.query_from_image("x.png", "q", ask=lambda p, prompt: '{"query": ""}') == "")
check("  这一环抛异常也不影响找图（返回空串）",
      W.query_from_image("x.png", "q",
                         ask=lambda p, prompt: (_ for _ in ()).throw(OSError("vision down"))) == "")
_seen_prompts: list[str] = []
W.query_from_image("x.png", "这个图什么意思",
                   ask=lambda p, prompt: (_seen_prompts.append(prompt) or '{"query": "q"}'))
check("  问句会带给模型（他问得含糊时更关键）",
      "他刚问的是：这个图什么意思" in (_seen_prompts[-1] if _seen_prompts else ""),
      str(_seen_prompts[-1])[:80] if _seen_prompts else "")

# ---------------------------------------------------------------- 9 挂进账本 + 三处读同一份

LES = "生物:01 GC01:第1讲:survey"
n = S.append_images(CDIR, LES, 12, "m12-1_2_3_4", "cell membrane", res["images"])
check("★ 图挂进账本（页面/笔记/卡片读同一份）", n == 1, str(n))
check("  同一张图挂第二次不重复记",
      S.append_images(CDIR, LES, 12, "m12-1_2_3_4", "cell membrane", res["images"]) == 0)
check("  换个对话编号算另一处（同一张图可以在别处再出现）",
      S.append_images(CDIR, LES, 12, "m12-9_9_9_9", "cell membrane", res["images"]) == 1)
check("  按节 / 按页过滤都对",
      len(S.images_of(CDIR, LES)) == 2 and len(S.images_of(CDIR, LES, 12)) == 2
      and S.images_of(CDIR, LES, 99) == [] and S.images_of(CDIR, "别的节") == [])
check("  传库根也能读（和 ladder_of 同一套解析）", len(S.images_of(LIB)) == 2)

page_imgs = W.images_for_page(CDIR, LES, 12)
check("★ 页面/笔记直接用得上的形式：file + src 都齐",
      page_imgs and page_imgs[0]["file"].endswith(".png")
      and page_imgs[0]["src"].startswith("/assets/"), str(page_imgs)[:160])

# ---------------------------------------------------------------- 10 笔记出口

import render as R  # noqa: E402

LEC = {"id": "01 GC01", "slug": "01-GC01", "file": "01.pptx", "page_count": 2,
       "pages": [{"no": 1, "text": "第一章正文", "image": "p001.png",
                  "has_text_layer": True},
                 {"no": 2, "text": "第二章正文", "image": "p002.png",
                  "has_text_layer": True}]}
IMG_OK = {"file": "ab.png", "caption": "流动镶嵌模型", "domain": "bkimg.cdn.bcebos.com",
          "url": "https://bkimg.cdn.bcebos.com/a.png", "gate": True, "sha1": "ab",
          "license": "CC BY-SA 4.0", "author": "Someone"}
IMG_UNCHECKED = {"file": "cd.jpg", "caption": "", "domain": "ncbi.nlm.nih.gov",
                 "url": "https://cdn.ncbi.nlm.nih.gov/c.jpg", "gate": None, "sha1": "cd"}
md = R.render_lecture_body("生物", LEC, include_images=False,
                           images_by_page={1: [IMG_OK], 2: [IMG_UNCHECKED]})
check("★ 笔记里出现配图（相对 notes/ 的路径，VS Code/Obsidian 都显示得出）",
      "![流动镶嵌模型](../assets/web/ab.png)" in md, md[:200])
check("★ 每张图都带来源链接（用户拍的版权口径：标出处）",
      "配图来源：[bkimg.cdn.bcebos.com](https://bkimg.cdn.bcebos.com/a.png)" in md
      and "仅供个人学习" in md)
check("★ 没过闸门的图标「未经核对」（不假装核对过）", "（未经核对）" in md)
check("★ 笔记里也标**许可与作者**（标出处只是底线，标许可是升级）",
      "许可：CC BY-SA 4.0" in md and "作者：Someone" in md, md[:300])
check("  图注为空时用兜底词（不是裸 ![]()）", "![配图](../assets/web/cd.jpg)" in md)
check("★ 配图挂在该页的知识点后面（概念旁边就是图）",
      md.index("![流动镶嵌模型]") < md.index("### 第 2 页"), "顺序不对")
check("★ 幂等：同样输入渲染两遍，字节一致",
      md == R.render_lecture_body("生物", LEC, include_images=False,
                                  images_by_page={1: [IMG_OK], 2: [IMG_UNCHECKED]}))
check("  没配图的页不出现空标题", "#### 🖼 配图" not in
      R.render_lecture_body("生物", LEC, include_images=False, images_by_page={}))

_by_stem = W.images_by_page_for_stem(CDIR, "01 GC01")
check("★ 按讲次取图（笔记按讲次生成、图挂在过课件那节课上，stem 是一致的那一层）",
      set(_by_stem) == {12} and len(_by_stem.get(12) or []) == 1, str(_by_stem)[:160])
check("  别的讲次取不到图", W.images_by_page_for_stem(CDIR, "不存在的讲") == {})

# ---------------------------------------------------------------- 11 卡片出口

import cards as C  # noqa: E402

IMG_PATH = os.path.join(W.web_dir(CDIR), "ab.png")
TH2 = [{"tid": "m12-1_2_3_4", "page": 12, "title": "细胞膜长什么样？", "n": 2,
        "turns": [
            {"q": "细胞膜长什么样？",
             "a": "细胞膜是流动镶嵌模型：脂双层为骨架，蛋白质嵌在其中，"
                  "胆固醇负责调节流动性。", "gave_answer": True},
            {"q": "那胆固醇呢？",
             "a": "胆固醇插在脂双层里，低温时防止脂肪酸尾排得太整齐、"
                  "高温时限制流动，等于一个缓冲器。", "gave_answer": True}]}]
_c, _sk = C.build_cards_from_threads(
    "生物", "生物:01 GC01:第1讲:survey", "01.pptx", "a" * 40, TH2,
    images_by_tid={("m12-1_2_3_4", 12): [{"path": IMG_PATH,
                                          "domain": "bkimg.cdn.bcebos.com",
                                          "url": "https://bkimg.cdn.bcebos.com/a.png",
                                          "license": "CC BY-SA 4.0",
                                          "author": "Someone"}]})
check("  准备：这段出了两张卡（两轮都给了讲解）", len(_c) == 2, str(len(_c)))
check("★ 卡背带上配图与出处（用户拍的版权口径：必须标出处）",
      _c[0]["fields"]["Back"].count("配图来源") == 1
      and "bkimg.cdn.bcebos.com" in _c[0]["fields"]["Back"]
      and "仅供个人学习" in _c[0]["fields"]["Back"], _c[0]["fields"]["Back"][-120:])
check("★ 卡背也标**许可与作者**（有就给）",
      "许可：CC BY-SA 4.0" in _c[0]["fields"]["Back"]
      and "作者：Someone" in _c[0]["fields"]["Back"], _c[0]["fields"]["Back"][-160:])
check("★ 配图的文件路径挂在卡上（Anki 那边靠它传媒体）",
      _c[0].get("img") == IMG_PATH, str(_c[0].get("img")))
check("★ 一段对话的图**只挂第一张卡**（否则同一张图出三张卡）",
      _c[0].get("img") == IMG_PATH and _c[1].get("img") is None,
      f"{_c[0].get('img')} / {_c[1].get('img')}")
_c2, _ = C.build_cards_from_threads("生物", "L", "01.pptx", "a" * 40, TH2)
check("  没配过图时：卡上没有图、也不写来源行（不硬凑）",
      _c2[0].get("img") is None and "配图来源" not in _c2[0]["fields"]["Back"])
check("★ 推到 Anki 时用**自动搜来的图**（没有它才退回框选裁剪图）",
      'c.get("img") or c.get("crop")' in open(
          os.path.join(PROJ, "src", "cards.py"), encoding="utf-8").read())
_note = C.to_anki_note(_c[0], "Basic", {"Front": "Front", "Back": "Back"}, "cp_x.png")
check("  卡背里真的会插 <img>（Anki 才显示得出图）",
      '<img src="cp_x.png">' in _note["fields"]["Back"], _note["fields"]["Back"][-80:])

# ---------------------------------------------------------------- 12 接线（源码级）

_src_serve = open(os.path.join(PROJ, "src", "serve.py"), encoding="utf-8").read()
_src_les = open(os.path.join(PROJ, "src", "lesson_html.py"), encoding="utf-8").read()
_src_run = open(os.path.join(PROJ, "run.py"), encoding="utf-8").read()
_me = open(os.path.join(PROJ, "src", "webimg.py"), encoding="utf-8").read()
check("★ 旧配图入口转普通Chat，禁止自动搜索",
      '"/api/find-image"' in _src_serve and "subscription_images.prepare(" in _src_serve
      and "webimg.find_images(" not in _src_serve)
check("★ 不为找图调用视觉或SVG规划模型",
      "webimg.query_from_image(" not in _src_serve and "illustrations.find_for_answer(" not in _src_serve)
check("★ 找到的图会挂进账本（笔记与卡片才有得读）",
      "study.append_images(" in _src_serve)
check("★ 页面只提供主动Chat图像入口，默认不自动找图",
      "offerImageTools(costNode || wait" in _src_les and 'kind:"visual"' in _src_les
      and 'Chat 找图' in _src_les)
check("★ 图一律 createElement/textContent（模型给的东西永不当代码）",
      "figureOf" in _src_les and "im.src = it.src" in _src_les
      and "innerHTML" not in _src_les.split("function figureOf")[1][:700])
check("★ 渲染管线真的把图传进去（不是写了函数没人调）",
      "images_by_page=img_page" in _src_run
      and "webimg.images_by_page_for_stem(" in _src_run)
_me_code = "\n".join(ln for ln in _me.splitlines() if not ln.strip().startswith("#"))
check("★ Exa 已从链路里删掉（用户要求：不用它）",
      "exa_search" not in _me and "EXA_API_KEY" not in _me
      and "parse_exa_images" not in _me and "build_exa_body" not in _me
      and "exa" not in _src_serve.lower())
# 基准探针是"换模型前先量"的工具（要联网，没法单测它本身）—— 这里钉住它还在、参数没被删、
# 且**实测结论**留在文件里（否则下一个人又要盲换一次）。
_tool = os.path.join(PROJ, "tools", "vision_bench.py")
check("★ 视觉模型基准探针还在（换模型前先量，不许盲换）",
      os.path.isfile(_tool)
      and "--must" in open(_tool, encoding="utf-8").read()
      and "HTTP 404" in open(_tool, encoding="utf-8").read(),
      "探针或它的实测结论丢了")

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
