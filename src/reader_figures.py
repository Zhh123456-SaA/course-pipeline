"""Find a figure in the cited course material or a reviewed public reference."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import math
import re
from urllib.parse import parse_qs, urlencode, urlsplit

import chapter_evidence
import selfstudy
import webimg

CROP_PATH = "/_reader-figure"
RIBOSOME_DECK = "20b2f97e103658e663f74e8649bd3ae00c7e2ee6484afda80572330fb175fd4c"
_CYCLE_DECK = "e565c8d306d5773419471cb00c4caef30e396d92ba2efd311ecad20610239789"
_ELECTRIC_FIELD_DECK = "d84d96ec61dd92acf17e7bf353b3a1c89d5eb05a0d8231cc7c6c0a15daa9dc48"
ENTIRE_PAGE = (0, 0, 100, 100)


@dataclass(frozen=True)
class CourseFigure:
    page: int
    area: tuple[float, ...]
    title: str
    guide: str = ""


@dataclass(frozen=True)
class PublishedFigure:
    url: str
    source_page: str
    title: str
    guide: str
    author: str
    license: str


_NUCLEOLUS = CourseFigure(10, (5.8, 53.3, 18, 45.4), "核仁在细胞核内",
                         "先认出外侧的核膜，再找标为 nucleolus 的内部结构。")
_ASSEMBLY = CourseFigure(12, (24.8, 54.6, 44, 45), "核糖体亚基的组装和核输出",
                         "先找蓝色核内的组装区域，再沿下方两条箭头看 40S 和 60S 亚基如何穿过核膜。")
_LOADING = CourseFigure(15, (68.8, 0.3, 30.8, 99.5), "核糖体加载到 mRNA",
                        "从 43S 被招募至 mRNA 看起，再看下方 60S 加入。每发生一轮起始，才有一个新的核糖体开工。")
_POLYSOMES = CourseFigure(20, (19.5, 13.2, 65, 78.8), "多聚核糖体示意图与电镜图",
                          "在左图沿蓝色 mRNA 找到 AUG，再数这条线上同时工作的核糖体。")
_STRESS = CourseFigure(21, (62.2, 28, 37.4, 70.4), "应激抑制起始与 ATF4 优先翻译",
                       "先看 eIF2α 上的磷酸标记，再沿向下的箭头找到 ATF4。")
_PBODY = CourseFigure(24, (6.4, 36.9, 44, 59), "mRNA 去向与 P 小体",
                      "从中央的 mRNA 出发。向右通往翻译，向左和 P-body 之间有双向箭头。")
_COLLISION = CourseFigure(25, (11.5, 49.6, 84.4, 49), "正常翻译与核糖体停滞、碰撞",
                          "比较上下两行。下图右侧的闪电标出停滞的位置，后方核糖体追上来时形成碰撞。")
_RIBOZYME = CourseFigure(27, (66.7, 64.1, 33, 35.8), "RNA 自切割的核酶示例",
                         "先找中间的蓝色 RNA，再看两侧标出的切割点。沿箭头往下看释放后的产物。")
_NONCODING = CourseFigure(31, (3, 15, 94, 64), "直接发挥作用的非编码 RNA",
                         "看左栏的 rRNA 和 tRNA。它们是基因表达的 RNA 产物，分别参与催化和运送氨基酸。")
_G0 = CourseFigure(4, (72, 8, 25, 33), "从 G₁ 进入 G₀ 的分支",
                   "沿主环找到 G₁，再看右下方离开主环的箭头。G₀ 位于主环外。")
_RADIAL_VECTOR = CourseFigure(28, (42, 12, 29, 42), "从点电荷指向场点的位矢",
                              "先沿蓝色位矢从场源电荷找到场点。取长度为 1 的同方向向量，就是 r̂。")
_NUCLEAR_PORE = PublishedFigure(
    "https://thumb.wikimedia.org/wikipedia/commons/thumb/1/1b/"
    "Diagram_human_cell_nucleus_%28zh-cn%29.svg/960px-Diagram_human_cell_nucleus_%28zh-cn%29.svg.png",
    "https://commons.wikimedia.org/wiki/File:Diagram_human_cell_nucleus_(zh-cn).svg",
    "核孔在核膜上的位置", "找核膜边缘标为「核孔」的位置，再沿两层核膜看核内外的分界。",
    "Mariana Ruiz (LadyofHats) / Shakiestone", "Public domain",
)
_LOCAL_TRANSLATION = PublishedFigure(
    "https://cdn.ncbi.nlm.nih.gov/pmc/blobs/6506/8317219/f15500dcb311/fcell-09-711446-g001.jpg",
    "https://www.frontiersin.org/journals/cell-and-developmental-biology/articles/10.3389/fcell.2021.711446/full#F1",
    "神经元的突触附近也能翻译", "看 B 图突触附近的核糖体。「局部」描述合成位置，同一条 mRNA 可以由一个或多个核糖体翻译。",
    "Rajgor, Welle & Smith (2021), Fig. 1", "CC BY",
)

_THIS_PAGE = r"这[一]?[页张]|这[幅个]图|看不[清懂到]|讲[的得]?什么"
_RIBOSOME_FIGURES = {
    10: ((r"生物发生|怎么造核糖体", _ASSEMBLY), (r"核仁", _NUCLEOLUS)),
    11: ((r"组装[因英]子|输出因子|亚基.*[出装]", _ASSEMBLY), (r"核孔", _NUCLEAR_PORE)),
    12: ((r"核孔是什么|什么是核孔", _NUCLEAR_PORE),
         (r"装配|组装|输出|成熟|" + _THIS_PAGE, _ASSEMBLY)),
    15: ((r"起始|加载|招募|" + _THIS_PAGE, _LOADING),),
    19: ((r"局部|突触|一个核糖体", _LOCAL_TRANSLATION),
         (r"起始|加载", _LOADING), (r"多聚|" + _THIS_PAGE, _POLYSOMES)),
    20: ((r"多聚|核糖体|电镜|" + _THIS_PAGE, _POLYSOMES),),
    21: ((r"应激|ATF4|eIF2|磷酸|解聚|" + _THIS_PAGE, _STRESS),),
    24: ((r"P\s*小体|P[- ]?bod|mRNA.*翻译|" + _THIS_PAGE, _PBODY),),
    25: ((r"停滞|碰撞|RQC|质量控制|" + _THIS_PAGE, _COLLISION),),
    27: ((r"RNA|核酶|切割|" + _THIS_PAGE, _RIBOZYME),),
    30: ((r"非编码|编码.*(?:体现|表达|发挥作用|产物|蛋白质)", _NONCODING),),
    31: ((r"非编码|编码.*(?:体现|表达|发挥作用|产物|蛋白质)", _NONCODING),),
}
_DECK_FIGURES = {
    RIBOSOME_DECK: _RIBOSOME_FIGURES,
    _CYCLE_DECK: {4: ((r"G[ _-]?[0₀]|静止期", _G0),)},
    _ELECTRIC_FIELD_DECK: {28: ((r"r\s*hat|r̂|单位向量|位矢", _RADIAL_VECTOR),)},
}

_FIGURE_LOCATION = re.compile(
    r"(?:课件|本页|这(?:一)?页|原页)(?:[的中上]|[ \t])*"
    r"(左上|右上|左下|右下|左侧|右侧|上方|下方)(?:角)?的?(?:小图|插图|图示|示意图|图)"
)
_MISSING_FIGURE = re.compile(
    r"没(?:有)?(?:看[到见]|收到|画出)|看不到|看不清|未(?:能)?(?:看到|收到|显示)|"
    r"(?:仅|只(?:能)?)(?:显示|呈现|看到|读到|有)[了到]*(?:一些|几行)?(?:文字|公式)"
)
_PAGE_REGIONS = {
    "左上": (0, 0, .57, .57), "右上": (.43, 0, .57, .57),
    "左下": (0, .43, .57, .57), "右下": (.43, .43, .57, .57),
    "左侧": (0, 0, .57, 1), "右侧": (.43, 0, .57, 1),
    "上方": (0, 0, 1, .57), "下方": (0, .43, 1, .57),
}


def digest_of(context: dict) -> str:
    url = (context.get("page_source") or {}).get("url") or ""
    try:
        digest = parse_qs(urlsplit(url).query).get("source_sha256", [""])[0]
    except ValueError:
        return ""
    return digest if re.fullmatch(r"[a-f0-9]{64}", digest) else ""


def _area(value):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("裁剪区域格式错误")
    x, y, w, h = (float(n) for n in value)
    if not (all(math.isfinite(n) for n in (x, y, w, h)) and x >= 0 and y >= 0
            and w > 0 and h > 0 and x + w <= 100.001 and y + h <= 100.001):
        raise ValueError("裁剪区域超出原页")
    return x, y, w, h


def choose(digest, page, question, answer, *, visual=None, rect=None):
    """Prefer an exact match to a reviewed slide or publication."""
    if not digest:
        return None
    for pattern, figure in _DECK_FIGURES.get(digest, {}).get(page, ()):
        if re.search(pattern, question, re.I):
            return figure
    if not (visual or {}).get("ok"):
        return None
    evidence = "\n".join(sentence for sentence in re.split(r"[。！？\n]", answer)
                         if not _MISSING_FIGURE.search(sentence))
    positions = set(_FIGURE_LOCATION.findall(evidence))
    asked_about_figure = re.search(_THIS_PAGE + r"|图[中里上]|图例|箭头", question)
    described_figure = re.search(r"(?:课件|原)[^。\n]{0,14}图|图[中里上]|[左右上下]图", evidence)
    if not positions and not (asked_about_figure and described_figure):
        return None
    try:
        x, y, w, h = _area(rect or ENTIRE_PAGE)
    except (ValueError, TypeError):
        return None
    # For a close-up, retain the seen area rather than guessing the slide position.
    if len(positions) == 1 and w >= 85 and h >= 85:
        px, py, pw, ph = _PAGE_REGIONS[positions.pop()]
        x, y, w, h = x + w * px, y + h * py, w * pw, h * ph
    return CourseFigure(page, (x, y, w, h), f"课件第 {page} 页 · 讲解区域")


def _page_file(library_root, course, stem, digest, page):
    root, record, document = selfstudy.source(library_root, course, stem)
    if record.get("sha256") != digest:
        raise ValueError("课件版本已更新")
    row = next((row for row in document["pages"] if row["no"] == page), None)
    if not row or not row.get("image"):
        raise ValueError("找不到课件页图")
    path = selfstudy.contained(root, "assets", record["slug"], row["image"])
    if not path.is_file():
        raise ValueError("找不到课件页图")
    return path


def item_for(library_root, course, stem, digest, figure):
    if isinstance(figure, PublishedFigure):
        return webimg.reader_reference(figure.url, figure.source_page, figure.title,
                                       author=figure.author, license=figure.license,
                                       guide=figure.guide, verified=True)
    if figure is None:
        return None
    try:
        _page_file(library_root, course, stem, digest, figure.page)
    except (OSError, ValueError, KeyError):
        return None
    query = urlencode({"course": course, "stem": stem, "sha": digest, "page": figure.page,
                       "area": ",".join(f"{n:g}" for n in figure.area)})
    url = CROP_PATH + "?" + query
    return {"sha1": hashlib.sha1(url.encode()).hexdigest(), "url": url, "kind": "course_figure",
            "source_page": chapter_evidence.page_source(course, stem, digest, figure.page)["url"],
            "caption": figure.title, "guide": figure.guide, "gate": True}


def page_crop(library_root, params: dict) -> bytes:
    from PIL import Image
    page = int(params["page"])
    if page < 1:
        raise ValueError("页码不正确")
    x, y, w, h = _area(params["area"].split(","))
    path = _page_file(library_root, params["course"], params["stem"], params["sha"], page)
    with Image.open(path) as image:
        width, height = image.size
        box = (round(width * x / 100), round(height * y / 100),
               min(width, round(width * (x + w) / 100)), min(height, round(height * (y + h) / 100)))
        if box[2] <= box[0] or box[3] <= box[1]:
            raise ValueError("裁剪区域太小")
        output = io.BytesIO()
        image.crop(box).convert("RGB").save(output, "JPEG", quality=94, subsampling=0, optimize=True)
        return output.getvalue()
