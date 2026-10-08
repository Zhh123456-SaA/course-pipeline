# -*- coding: utf-8 -*-
"""自动配图的测试 —— 重点是**版权口径、可达性判据、闸门与幂等**。

判据：`../.ai-memory/web-images-req.md`（用户裁决：三处出口 / 只对概念类自动搜 /
教育百科白名单 + 标出处 / key 放 `.exa.key`）。

为什么逐条钉（这一层的失效形态全是"静默错"）：
  ① **白名单被悄悄放宽** → 图库里混进水印站/图库网（用户明确不要）；
  ② **下不动却当成成功** → 页面上一张破图（本机 Wikimedia 就不通，这不是假设）；
  ③ **闸门否掉的图留在库里** → 以后笔记/卡片会把错图当资料；
  ④ **检索词没剥干净** → `【图】xxx` 这行会出现在你的聊天/笔记正文里；
  ⑤ **同一概念反复搜** → 白花 Exa 额度（缓存键必须内容寻址）。

不联网、不烧额度、不碰真实学习库（全程假 Exa / 假下载 / 假闸门 + 沙箱库）。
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
PROGD = os.path.join(ROOT, "程序")
os.makedirs(os.path.join(CDIR, ".ledger"), exist_ok=True)
os.makedirs(PROGD, exist_ok=True)


def _cleanup() -> None:
    shutil.rmtree(ROOT, ignore_errors=True)
    p = os.path.dirname(ROOT)
    try:
        if os.path.isdir(p) and not os.listdir(p):
            os.rmdir(p)
    except OSError:
        pass


atexit.register(_cleanup)

# 本测试里不能有真的环境变量 key（否则"没 key"那条测不到）
_OLD_ENV = os.environ.pop("EXA_API_KEY", None)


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

check("★ 白名单里的教育/百科站放行",
      all(W.host_allowed(h) for h in ("baike.baidu.com", "x.baike.baidu.com",
                                      "ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov",
                                      "openstax.org", "www.tsinghua.edu.cn")),
      "有该放行的被拦了")
check("★ `upload.wikimedia.org` 不放行（本机实测不通，且不在用户拍的口径里）",
      not W.host_allowed("upload.wikimedia.org"))
check("★ 图库/水印站不放行（用户明确不要）",
      not any(W.host_allowed(h) for h in ("shutterstock.com", "img.58pic.com",
                                          "dreamstime.com", "weibo.com")))
check("  子串伪装不算（`evil-edu.cn` / `notbaike.baidu.com`）",
      not W.host_allowed("evil-edu.cn") and not W.host_allowed("notbaike.baidu.com"))
check("  图床 CDN 在白名单里（页面在白名单 ≠ 图在白名单）",
      W.host_allowed("bkimg.cdn.bcebos.com") and W.host_allowed("media.nature.com"))

urls = W.filter_image_urls([
    "https://bkimg.cdn.bcebos.com/pic/abc.png",
    "https://bkimg.cdn.bcebos.com/pic/abc.png",          # 重复
    "https://upload.wikimedia.org/wikipedia/x.png",      # 不在白名单
    "ftp://baike.baidu.com/x.png",                       # 协议不对
    "https://cdn.ncbi.nlm.nih.gov/pmc/x.jpg",
    "", None,
])
check("★ 只留白名单里的 http(s)、保序去重",
      urls == ["https://bkimg.cdn.bcebos.com/pic/abc.png",
               "https://cdn.ncbi.nlm.nih.gov/pmc/x.jpg"], str(urls))

# ---------------------------------------------------------------- 3 Exa 形状

body = W.build_exa_body("cell membrane", n_links=5)
check("★ 请求体里 `image_links` 是**整数**（SDK 里的类型就是 int）",
      body["contents"]["extras"]["image_links"] == 5, json.dumps(body)[:160])
check("  且限定在教育/百科域名里搜（连搜索都不出白名单）",
      set(body["includeDomains"]) == set(W.PAGE_DOMAINS))

for payload, tag in (
        ({"results": [{"extras": {"image_links": ["https://a.baike.baidu.com/1.png"]}}]},
         "extras.image_links"),
        ({"results": [{"image_links": "https://a.baike.baidu.com/2.png"}]},
         "results[].image_links"),
        ({"image_links": ["https://a.baike.baidu.com/3.png"]}, "顶层"),
        ({"results": [{"extras": {"image_links": ["u1", "u2"]}}]}, "多个"),
):
    got = W.parse_exa_images(payload)
    check(f"  抠得出图 URL（字段在 {tag}）", bool(got), str(got)[:80])
check("  坏输入不炸", W.parse_exa_images(None) == [] and W.parse_exa_images("x") == [])

# ---------------------------------------------------------------- 4 下载纪律

class _FakeResp:
    def __init__(self, raw: bytes, mime: str = "image/png"):
        self._raw = raw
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
    W._open = lambda req, timeout: _FakeResp(_png("z"), "image/png")
    got = W.download("https://a.baike.baidu.com/x.png")
    check("★ 下载成功：算出 sha1 与扩展名",
          got and got["sha1"] == hashlib.sha1(_png("z")).hexdigest()
          and got["ext"] == ".png", str(got)[:100])

    W._open = lambda req, timeout: _FakeResp("<html>不是图</html>".encode("utf-8"),
                                             "text/html")
    check("★ 非图片内容 → 丢（不是硬塞进库里）",
          W.download("https://a.baike.baidu.com/x.html") is None)

    W._open = lambda req, timeout: _FakeResp(b"\xff\xd8\xff" + b"j" * 50,
                                             "application/octet-stream")
    check("  图床把 Content-Type 给成 octet-stream 时按魔数认（jpeg）",
          (W.download("https://a.baike.baidu.com/x") or {}).get("ext") == ".jpg")

    W._open = lambda req, timeout: _FakeResp(b"x" * (W.MAX_BYTES + 10), "image/png")
    check("★ 超过体积上限 → 丢", W.download("https://a.baike.baidu.com/big.png") is None)

    def _boom(req, timeout):
        raise OSError("connection reset")
    W._open = _boom
    check("★ 网络失败返回 None（**不抛**：一张图下不动不该让整批断掉）",
          W.download("https://a.baike.baidu.com/x.png") is None)
finally:
    W._open = _OLD_OPEN

check("  魔数识别覆盖 png/jpg/gif/webp",
      W._sniff_ext(b"\x89PNG\r\n\x1a\n") == ".png"
      and W._sniff_ext(b"\xff\xd8\xff") == ".jpg"
      and W._sniff_ext(b"GIF89a") == ".gif"
      and W._sniff_ext(b"RIFF\x00\x00\x00\x00WEBP") == ".webp"
      and W._sniff_ext(b"nope") == "")

# ---------------------------------------------------------------- 5 落盘内容寻址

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

# ---------------------------------------------------------------- 6 一条龙（全假）

def _fake_search_ok(q, key):
    return ["https://upload.wikimedia.org/不应该出现.png",   # 白名单外 → 由 filter 丢掉
            "https://bkimg.cdn.bcebos.com/a.png",            # 下不动
            "https://bkimg.cdn.bcebos.com/b.png",            # 收
            "https://cdn.ncbi.nlm.nih.gov/c.jpg"]            # 闸门否掉

def _fake_fetch(u):
    if u.endswith("a.png"):
        return None                                          # 模拟"图床不达"
    if u.endswith("b.png"):
        return {"raw": _png("b"), "ext": ".png", "mime": "image/png",
                "sha1": hashlib.sha1(_png("b")).hexdigest()}
    return {"raw": _png("c"), "ext": ".jpg", "mime": "image/jpeg",
            "sha1": hashlib.sha1(_png("c")).hexdigest()}

def _fake_gate(path, concept):
    if path.endswith(".jpg"):
        return {"ok": False, "caption": "", "model": "fake"}   # 明确否掉
    return {"ok": True, "caption": "细胞膜流动镶嵌模型示意图", "model": "fake"}

check("★ 没 key 时给人话（不是 500、不是空白）",
      (lambda r: (not r["ok"]) and ".exa.key" in r["msg"])(
          W.find_images(CDIR, COURSE, "cell membrane", prog_dir=PROGD)),
      str(W.find_images(CDIR, COURSE, "cell membrane", prog_dir=PROGD))[:120])

# 放一个 key 文件（测试用的是假 key，绝不出网）
with open(W.key_path(PROGD), "w", encoding="utf-8") as f:
    f.write("# 测试用的假 key\nfake-key-123\n")
check("★ key 文件按行读、跳过注释", W.load_key(PROGD) == "fake-key-123")

res = W.find_images(CDIR, COURSE, "cell membrane", concept="细胞膜",
                    prog_dir=PROGD, search=_fake_search_ok,
                    fetch=_fake_fetch, gate=_fake_gate)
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

_led_bytes = open(W.ledger_path(CDIR), "rb").read()


def _boom_search(q, key):
    raise AssertionError("命中缓存时**不许**再搜（白花额度）")


res2 = W.find_images(CDIR, COURSE, "cell membrane", prog_dir=PROGD,
                     search=_boom_search, fetch=_fake_fetch, gate=_fake_gate)
check("★ 同一个检索词第二次：命中缓存、不再搜（幂等 + 省额度）",
      res2.get("cached") is True and len(res2["images"]) == 1, str(res2)[:120])
check("  缓存命中时账本一个字节都没变",
      open(W.ledger_path(CDIR), "rb").read() == _led_bytes)
check("  force=True 时会重搜（留一个手动重取的口子）",
      W.find_images(CDIR, COURSE, "cell membrane", prog_dir=PROGD, force=True,
                    search=lambda q, k: [], fetch=_fake_fetch,
                    gate=_fake_gate).get("cached") is False)
check("★ 搜索抛异常 → 给人话（不把 500 甩到页面）",
      (lambda r: (not r["ok"]) and "搜图失败" in r["msg"])(
          W.find_images(CDIR, COURSE, "new query", prog_dir=PROGD,
                        search=_boom_search, fetch=_fake_fetch, gate=_fake_gate)))
check("  空检索词也不搜", W.find_images(CDIR, COURSE, "", prog_dir=PROGD)["ok"] is False)

# ---------------------------------------------------------------- 7 挂进账本 + 三处读同一份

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

check("★ 账本落在**课程目录**下（库的 .gitignore 只放行 /*/.ledger/**；放库根就不入库）",
      os.path.isfile(os.path.join(CDIR, ".ledger", "webimg.json"))
      and not os.path.isfile(os.path.join(LIB, ".ledger", "webimg.json")),
      str(sorted(os.listdir(os.path.join(LIB, ".ledger")))) if os.path.isdir(os.path.join(LIB, ".ledger")) else "无")

# ---------------------------------------------------------------- 8 笔记出口

import render as R  # noqa: E402

LEC = {"id": "01 GC01", "slug": "01-GC01", "file": "01.pptx", "page_count": 2,
       "pages": [{"no": 1, "text": "第一章正文", "image": "p001.png",
                  "has_text_layer": True},
                 {"no": 2, "text": "第二章正文", "image": "p002.png",
                  "has_text_layer": True}]}
IMG_OK = {"file": "ab.png", "caption": "流动镶嵌模型", "domain": "bkimg.cdn.bcebos.com",
          "url": "https://bkimg.cdn.bcebos.com/a.png", "gate": True, "sha1": "ab"}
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
check("★ 同一张图只留一次（它可能在好几轮对话里都被配到）",
      len(_by_stem.get(12) or []) == 1)
check("  别的讲次取不到图", W.images_by_page_for_stem(CDIR, "不存在的讲") == {})

_src_render = open(os.path.join(PROJ, "src", "render.py"), encoding="utf-8").read()
_src_run = open(os.path.join(PROJ, "run.py"), encoding="utf-8").read()
check("★ 渲染管线真的把图传进去（不是写了函数没人调）",
      "images_by_page=img_page" in _src_run
      and "webimg.images_by_page_for_stem(" in _src_run)

# ---------------------------------------------------------------- 9 卡片出口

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
                                          "url": "https://bkimg.cdn.bcebos.com/a.png"}]})
check("  准备：这段出了两张卡（两轮都给了讲解）", len(_c) == 2, str(len(_c)))
check("★ 卡背带上配图与出处（用户拍的版权口径：必须标出处）",
      _c[0]["fields"]["Back"].count("配图来源") == 1
      and "bkimg.cdn.bcebos.com" in _c[0]["fields"]["Back"]
      and "授权请自行确认" in _c[0]["fields"]["Back"], _c[0]["fields"]["Back"][-120:])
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

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
if _OLD_ENV is not None:
    os.environ["EXA_API_KEY"] = _OLD_ENV
raise SystemExit(1 if FAILS else 0)
