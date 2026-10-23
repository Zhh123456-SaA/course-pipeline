"""假模型教学样本；无联网、无真实学业判断。"""
from copy import deepcopy


def teaching():
    segments = []
    for title in ("先看情境", "再看关系", "最后换条件"):
        segments.append({"title": title, "lead": "先看两边的差异，再追踪变化。",
                         "brief": ["示意图把两个位置分开，箭头表示本例的观察顺序。",
                                   "每次只改变一个条件，再比较两次结果。"],
                         "example": "测试例子：记录条件甲的结果，再换条件乙，比较观察记录。",
                         "paragraphs": ["这是测试用教学补充。先明确观察对象、条件和结果，再判断结论的适用范围；不能只凭一幅图推断实际实验结果。"],
                         "diagram": {"kind": "flow", "title": title + "的示意", "caption": "箭头表示观察步骤，不表示因果。",
                                     "nodes": [{"title": "原条件", "detail": "保留初始记录"},
                                               {"title": "改变条件", "detail": "一次改变一项", "focus": True},
                                               {"title": "比较结果", "detail": "检查相同与不同"}],
                                     "links": ["记录", "对照"], "lanes": []}})
    return deepcopy({"lead": "用一个小例子学习怎样比较。", "before": "测试课程：先读图文，再试一题。",
                     "segments": segments,
                     "practice": {"prompt": "比较时先检查什么？", "choices": [
                         {"text": "先看条件是否相同", "feedback": "有共同条件才便于解释差异。"},
                         {"text": "直接认定因果", "feedback": "图中的观察顺序不是因果证据。"}],
                         "takeaway": "合上材料，换一个条件复述比较过程。"},
                     "sources": [{"title": "测试用AI补充", "url": "", "scope": "未核实，只用于程序测试。"}]})
