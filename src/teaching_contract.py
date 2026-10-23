"""所有学科共用的生成教学契约；只接收语义数据，绝不执行模型代码。"""
from __future__ import annotations

DIAGRAM_COUNTS = {"flow": 3, "compare": 6, "stack": 3, "hub": 4, "grid": 4}

PROMPT = """
每个单元必须先教学再练习，由浅入深；不能只有目标、知识清单与考题。
unit.teaching 必须符合下列结构（适用于所有学科）：
{
  "lead": "从一个具体问题引入，最多100字",
  "before": "所需基础与本节学习路线，最多150字",
  "segments": [{
    "title": "小节标题，最多24字",
    "lead": "一句主旨，最多70字",
    "diagram": {"kind": "flow", "title": "原创示意图，最多30字",
      "caption": "解释框、箭头的含义及简化条件，最多180字",
      "nodes": [{"title": "节点名", "detail": "节点解释", "focus": false}],
      "links": ["箭头含义"], "lanes": []},
    "brief": ["短解释一，最多95字", "短解释二，最多95字"],
    "example": "一个具体且讲完过程的例子，最多120字",
    "paragraphs": ["可展开的完整推理与适用条件，每段最多400字"]
  }],
  "practice": {"prompt": "讲完后才给引导练习，最多250字",
    "choices": [{"text": "选项", "feedback": "针对该选项解释原因"}],
    "takeaway": "邀请合上材料复述或做变式；一次答对不代表掌握"},
  "sources": [{"title": "依据名称", "url": "确知的http(s)链接或空串",
    "scope": "依据支持什么；未核实的写AI补充，待核实"}]
}
segments 必须有3~6节，顺序固定为「主旨 → 示意图 → 短解释 → 具体例子」，
每节都必须有图，完整推理默认折叠。术语首次出现用普通中文解释。
图由程序绘制；不要输出SVG/HTML/JavaScript。kind仅允许flow/compare/stack/hub/grid，
nodes数量分别严格为3/6/3/4/4，节点title最多8字、detail最多20字，
links每条最多8字、lanes每条最多16字。图表示的关系必须准确，不强行把无因果关系画成流程。
practice.choices必须有2~4项，每项都给针对性的反馈。知识清单和独立练习放在教学之后。
sources至少一条；不要编造出处、链接、实验数据。明确区分原始依据、AI补充和假想示例。
如果不能核实来源，明确写“AI补充，待核实”，不得冒充已查证。
公式用清晰的Unicode上下标/向量标记或普通文字，不输出未渲染的TeX命令。
"""


def _text(value, name, limit, *, empty=False):
    if not isinstance(value, str) or (not value.strip() and not empty):
        raise ValueError(f"教学缺少 {name}")
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"教学 {name} 超过 {limit} 字，请分段后再生成")
    return value


def _texts(value, name, count, limit):
    if not isinstance(value, list) or not count[0] <= len(value) <= count[1]:
        raise ValueError(f"教学 {name} 需要 {count[0]}~{count[1]} 项")
    return [_text(x, name, limit) for x in value]


def normalize(value):
    """逐字段重建，限制图形规模和段落长度；不补编学科内容。"""
    if not isinstance(value, dict):
        raise ValueError("缺少 teaching 教学正文；只有知识清单的课程不能生成")
    out = {"lead": _text(value.get("lead"), "lead", 100),
           "before": _text(value.get("before"), "before", 150)}
    segments = value.get("segments")
    if not isinstance(segments, list) or not 3 <= len(segments) <= 6:
        raise ValueError("教学 segments 需要3~6个由浅入深的小节")
    out["segments"] = []
    for s in segments:
        if not isinstance(s, dict):
            raise ValueError("教学小节必须是对象")
        segment = {k: _text(s.get(k), k, limit) for k, limit in
                   (("title", 24), ("lead", 70), ("example", 120))}
        segment["brief"] = _texts(s.get("brief"), "brief", (2, 2), 95)
        segment["paragraphs"] = _texts(s.get("paragraphs"), "paragraphs", (1, 4), 400)
        d = s.get("diagram")
        if not isinstance(d, dict) or d.get("kind") not in DIAGRAM_COUNTS:
            raise ValueError("教学需要受支持的语义示意图 diagram")
        count = DIAGRAM_COUNTS[d["kind"]]
        nodes = d.get("nodes")
        if not isinstance(nodes, list) or len(nodes) != count:
            raise ValueError(f"教学 {d['kind']} 图需要 {count} 个节点")
        drawing = {"kind": d["kind"], "title": _text(d.get("title"), "diagram.title", 30),
                   "caption": _text(d.get("caption"), "diagram.caption", 180), "nodes": []}
        for node in nodes:
            if not isinstance(node, dict):
                raise ValueError("图节点必须是对象")
            drawing["nodes"].append({"title": _text(node.get("title"), "node.title", 8),
                                     "detail": _text(node.get("detail"), "node.detail", 20),
                                     "focus": node.get("focus") is True})
        drawing["links"] = _texts(d.get("links", []), "links", (0, 3), 8)
        drawing["lanes"] = _texts(d.get("lanes", []), "lanes", (0, 2), 16)
        segment["diagram"] = drawing
        out["segments"].append(segment)
    practice = value.get("practice")
    if not isinstance(practice, dict):
        raise ValueError("教学缺少带反馈的引导练习 practice")
    choices = practice.get("choices")
    if not isinstance(choices, list) or not 2 <= len(choices) <= 4:
        raise ValueError("引导练习需要2~4个带讲解的选项")
    out["practice"] = {"prompt": _text(practice.get("prompt"), "practice.prompt", 250),
                       "takeaway": _text(practice.get("takeaway"), "practice.takeaway", 250),
                       "choices": []}
    for choice in choices:
        if not isinstance(choice, dict):
            raise ValueError("练习选项必须是对象")
        out["practice"]["choices"].append({"text": _text(choice.get("text"), "choice.text", 100),
                                             "feedback": _text(choice.get("feedback"), "choice.feedback", 350)})
    sources = value.get("sources")
    if not isinstance(sources, list) or not 1 <= len(sources) <= 12:
        raise ValueError("教学需要明确依据与AI补充的 sources")
    out["sources"] = []
    from urllib.parse import urlsplit
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("教学来源必须是对象")
        url = _text(source.get("url", ""), "source.url", 2048, empty=True)
        parsed = urlsplit(url)
        if url and (parsed.scheme not in ("https", "http") or not parsed.netloc):
            raise ValueError("教学来源链接只允许 http/https")
        out["sources"].append({"title": _text(source.get("title"), "source.title", 200),
                               "url": url, "scope": _text(source.get("scope"), "source.scope", 400)})
    return out
