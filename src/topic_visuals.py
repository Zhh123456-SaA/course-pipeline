# -*- coding: utf-8 -*-
"""原创架构示意图与短讲解；语义内容随教学入账，SVG 在页面确定性绘制。"""
from __future__ import annotations

from copy import deepcopy
import html
import re


def _nodes(items):
    return [{"title": item[0], "detail": item[1],
             "focus": bool(item[2]) if len(item) > 2 else False} for item in items]


def diagram(kind, title, caption, items, links=(), lanes=()):
    return {"kind": kind, "title": title, "caption": caption,
            "nodes": _nodes(items), "links": list(links), "lanes": list(lanes)}


def card(lead, brief, example, image):
    return {"lead": lead, "brief": brief, "example": example, "diagram": image}


VISUALS = {
    "W1": [
        card("先看谁负责什么，再看它们怎样合作。",
             ["组件是一组相关功能，文件可以只是它的一部分。",
              "接口约定输入和输出；合作双方只需知道约定好的用法。"],
             "规则计算接收“状态＋动作”，交回“新状态”。界面再把结果显示出来。",
             diagram("flow", "一次玩家操作，三块职责接力",
                     "箭头表示调用或读取；处理结果会返回调用者。框代表职责，未指定实际文件。",
                     [("界面", "收集动作、显示结果"), ("规则计算", "按规则求新状态", True), ("游戏数据", "提供卡牌与数值")],
                     ["调用规则", "读取数据"])),
        card("用一个具体改动，检查变化会传到哪里。",
             ["换按钮颜色时，通常只需改界面。",
              "新增状态维度可能牵动多块职责；一起修改不一定说明边界有错。"],
             "若同一条计分规则被写在两处，改分数时就容易漏改；可以考虑把规则收拢。",
             diagram("compare", "两种变化，影响范围不同",
                     "高亮表示这次需要修改。下排共同变化来自新需求，本身不等于坏设计。",
                     [("界面", "换成深色", True), ("规则计算", "规则不变"), ("游戏数据", "数据不变"),
                      ("界面", "显示新状态", True), ("规则计算", "计算新状态", True), ("游戏数据", "加入新字段", True)],
                     [], ["只改外观", "新增状态"])),
        card("选择要跟着约束变化，并写出接受的代价。",
             ["单机演示要求断网可用，本地计算是一种合适的候选。",
              "如果改成多人竞技、防作弊，集中管理状态的重要性就会上升。"],
             "“先选本地”要同时写下：跨设备同步更难；将来出现多人需求时重新比较。",
             diagram("compare", "同一目标，两种候选安排",
                     "这是给定情境下的方案比较；箭头表示动作处理路径，不是推荐所有项目采用同一方案。",
                     [("玩家操作", "只需单机"), ("本地规则", "无需每步联网", True), ("本地状态", "同步要另做"),
                      ("玩家操作", "需要网络"), ("远程规则", "集中管理状态"), ("服务器状态", "增加运维成本")],
                     ["处理", "更新"], ["候选 A · 本地", "候选 B · 服务器"])),
    ],
    "W2": [
        card("功能回答“做什么”，质量情境补充“在什么条件下做得怎样”。",
             ["“有保存按钮”还不能说明断网是否可用。",
              "把环境、动作和结果连起来，才能比较不同方案。"],
             "同样能存档的两个程序，可能只有一个能在断网后保存并重开恢复。",
             diagram("compare", "给保存功能补上运行条件",
                     "下排比上排多了可核对的条件与结果；这仍只是可靠性的一个情境。",
                     [("点击保存", "发生什么？"), ("程序处理", "怎样处理？"), ("写入位置", "是否成功？"),
                      ("断网保存", "约定环境", True), ("关闭再打开", "执行动作", True), ("状态仍一致", "观察结果", True)],
                     ["执行", "核对"], ["只有功能", "补充质量情境"])),
        card("把“快、可靠”等形容词，翻译成可重复的检查。",
             ["先约定设备、数据样本、操作和测量办法。",
              "再按需求确定阈值；示例数字不能直接当行业标准。"],
             "记录同一份存档从点击到可操作的耗时，并说明统计的是平均值还是较慢的那部分。",
             diagram("flow", "从模糊要求走到可观察结果",
                     "箭头表示定义检查的顺序；条件相同，比较结果才有意义。",
                     [("约定环境", "设备＋固定样本"), ("执行动作", "载入这份存档", True), ("测量响应", "耗时＋结果一致")],
                     ["说明在哪测", "说明看什么"])),
        card("先排清优先级，再接受某个方案的代价。",
             ["“断网也要演示”可能是当前硬约束。",
              "“换设备继续玩”会提高同步需求的优先级。"],
             "本地方案省掉每次联网的等待，但同步要额外设计；云端方案也需要考虑断网。",
             diagram("compare", "两种存档路径，各有代价",
                     "箭头表示存取路径。能否满足要求要在真实环境检查，不能只看框图。",
                     [("断网操作", "当前必须支持", True), ("本机存储", "不依赖当次网络"), ("换设备", "需要额外同步"),
                      ("联网操作", "网络是依赖"), ("云端存储", "便于多设备共享"), ("断网时", "需要备用路径", True)],
                     ["保存", "遇到新条件"], ["本地优先", "云端优先"])),
    ],
    "W3": [
        card("先确认系统范围，再逐层看内部细节。",
             ["外部视角先回答谁使用它、与哪些系统交流。",
              "向里放大后，才讨论组件职责和具体实现。"],
             "给活动组织者先看“玩家—游戏—云存档”；维护计分规则时再看规则组件。",
             diagram("stack", "从整体向内部放大",
                     "箭头表示观察粒度变细；这些层次不表示三台机器。",
                     [("游戏系统", "为玩家提供完整功能"), ("内部组件", "界面／规则／存档", True), ("实现细节", "函数、文件和数据结构")],
                     ["展开职责", "再看实现"])),
        card("组件分开合作，不等于各自独立部署。",
             ["一个程序里也可以有清楚的组件接口。",
              "拆成独立服务后，调用会增加超时、网络中断和版本兼容问题。"],
             "将存档实现换掉后，如果仍需一起发布整个程序，就还没有获得独立部署能力。",
             diagram("compare", "同样的职责，不同的运行边界",
                     "上排是同一程序内的调用，下排跨网络。箭头含义不同，成本也不同。",
                     [("界面组件", "同一个程序"), ("规则组件", "内部调用"), ("存档组件", "一起发布"),
                      ("客户端", "网络请求"), ("规则服务", "独立进程", True), ("存档服务", "要处理超时", True)],
                     ["调用", "调用"], ["逻辑分工", "跨网络拆分"])),
        card("接口帮助把实现变化限制在边界内。",
             ["调用者使用“保存、载入”的约定，不需要知道内部怎样存。",
              "接口也有理解和维护成本；先隔离真实会发生的变化。"],
             "把文件存档换成数据库时，先检查规则里是否到处写着文件路径。",
             diagram("flow", "规则通过约定使用存档",
                     "箭头表示使用关系。文件和数据库是可比较的实现候选，不表示要同时采用。",
                     [("规则组件", "只关心保存与载入"), ("存档接口", "输入、输出与失败约定", True), ("实现候选", "文件／数据库")],
                     ["使用约定", "隔离实现"])),
    ],
    "W4": [
        card("分层按职责种类组织代码，并约束调用方向。",
             ["页面负责交互，业务层处理判断，数据层负责读写。",
              "一次业务变化可能跨多层；层数更多并不自动更好。"],
             "新增报名条件时，可能同时改变页面、资格规则和存储字段。",
             diagram("stack", "分层：把不同职责放在不同层",
                     "箭头表示调用方向；逻辑层不必分别部署到不同机器。",
                     [("表示层", "接收输入、显示结果"), ("业务层", "判断资格、执行规则", True), ("数据访问层", "读写记录")],
                     ["提交业务操作", "请求读写"])),
        card("管道让材料依次被加工，每步都有明确的输入输出。",
             ["每个步骤只接收和产出约定格式。",
              "只有前后格式兼容，步骤才容易重组或替换。"],
             "替换文本提取器时，若输出结构不变，后面的整理与导出就可能继续复用。",
             diagram("flow", "管道：上一段的产出交给下一段",
                     "箭头表示数据交接。不能仅因为画成管道就随意调换步骤。",
                     [("提取文本", "讲义 → 文本"), ("整理结构", "文本 → 知识结构", True), ("导出卡片", "结构 → 卡片文件")],
                     ["交出文本", "交出结构"])),
        card("微内核把稳定核心与可变扩展分开。",
             ["核心通过约定的插件接口使用扩展。",
              "确实需要多种扩展时，这种组织才可能值得付出契约维护成本。"],
             "阅读器新增一种文件格式，可以增加相应插件；同时要处理插件失败。",
             diagram("hub", "稳定核心，通过接口使用插件",
                     "箭头从核心指向插件，表示调用扩展；图中没有要求它们跨网络运行。",
                     [("阅读器核心", "统一页面与操作", True), ("PDF 插件", "处理 PDF"), ("DOCX 插件", "处理 DOCX"), ("其他格式插件", "按契约扩展")],
                     ["调用", "调用", "调用"])),
    ],
    "W5": [
        card("同步调用会等待下游结果，慢的一环可能拖住整条路径。",
             ["先确认保存与排行榜更新是否必须同时完成。",
              "服务化不自动意味着异步，这两个问题要分别讨论。"],
             "如果排行榜很慢，而保存成功也在等它，玩家就会感到保存迟迟不结束。",
             diagram("flow", "同步链：下游变慢，上游也在等",
                     "箭头表示请求方向，结果返回前调用者继续等待。",
                     [("玩家", "等待保存结果"), ("存档服务", "还在等下游"), ("排行榜", "处理变慢", True)],
                     ["请求并等待", "调用并等待"])),
        card("事件描述已经发生的事，后续工作可以各自处理。",
             ["可靠保存后，发布“存档已更新”这一事实。",
              "排行榜可以稍后处理，但要接受延迟，并设计可靠发布与恢复。"],
             "新增统计功能时，可以增加订阅者；不必让存档服务逐个认识所有接收者。",
             diagram("hub", "一个事件，多个用途的订阅者",
                     "箭头表示向不同订阅者分发。图省略了可靠发布机制，真实系统还需设计它。",
                     [("存档已更新", "可靠发布的事件", True), ("排行榜", "更新排名"), ("统计", "累计活动数据"), ("通知", "按需发送消息")],
                     ["分发", "分发", "分发"])),
        card("传输可能重复，业务效果应避免重复增加。",
             ["同一消息到达两次，不能简单执行两次奖励。",
              "去重记录与业务动作还要处理原子性和中途失败。"],
             "事件 #42 已发过 10 分奖励，重投时识别为已处理，不再加第二次。",
             diagram("flow", "用事件身份识别重复处理",
                     "箭头表示处理步骤。这里示范防重思路，不代表所有并发问题都已解决。",
                     [("事件 #42", "相同消息再次到达"), ("处理记录", "检查是否已执行", True), ("业务结果", "避免再次奖励")],
                     ["核对编号", "决定是否执行"])),
        card("基于空间的一类做法，让计算靠近所需数据。",
             ["用处理单元和数据分区分散请求压力。",
              "副本一致性、持久化和故障恢复仍然是要付出的成本。"],
             "先测出数据库瓶颈，再判断分区是否合适；不能把“放进内存”当作永不丢失。",
             diagram("grid", "分散处理，同时补上可靠性安排",
                     "四格表示相关职责与必须考虑的问题；不是对实际系统性能的测量。",
                     [("处理单元 A", "逻辑靠近数据分区 A", True), ("处理单元 B", "逻辑靠近数据分区 B", True),
                      ("复制与协调", "处理副本一致性"), ("持久化与恢复", "处理机器失效")],
                     [], ["分散工作", "承担新成本"])),
    ],
    "W6": [
        card("集中编排像协调员，掌握一项流程的整体进度。",
             ["协调员决定下一步，并处理失败后的重试或补偿。",
              "流程更集中可见，但协调员本身也需要可靠性设计。"],
             "报名流程依次做资格检查、审核、通知；先弄清谁记录当前走到哪一步。",
             diagram("hub", "协调员调度多个业务步骤",
                     "箭头表示调度。这里展示调用关系，步骤的先后和失败处理由流程规则决定。",
                     [("流程协调员", "记录进度与失败状态", True), ("资格检查", "是否符合条件"), ("审核", "作出决定"), ("通知", "发送处理结果")],
                     ["安排检查", "安排审核", "安排通知"])),
        card("先找业务责任，再考虑服务边界。",
             ["按数据库表切服务，可能把一条业务规则拆散。",
              "需要讨论谁负责哪些规则与数据，不能只看名称相同与否。"],
             "“报名”负责接收申请，“审核”负责作出决定；它们关注的数据和规则可以不同。",
             diagram("compare", "同一个报名过程，两种切分思路",
                     "箭头表示完成业务时的协作。下排是供讨论的候选边界，需要真实需求验证。",
                     [("学生表服务", "按数据表命名"), ("申请表服务", "规则可能跨表"), ("消息表服务", "业务路径碎片化"),
                      ("报名职责", "接收申请", True), ("审核职责", "作出决定", True), ("通知职责", "发送结果", True)],
                     ["协作", "协作"], ["按表切分", "按业务切分"])),
        card("独立部署是一项需要实际验证的能力。",
             ["单独升级通知时，要维持旧调用者仍能使用接口。",
              "监控、自动部署和回滚，是承担服务拆分成本的条件。"],
             "若每次修改通知都必须同时升级全部服务，就还需要协调发布。",
             diagram("flow", "试着只升级通知服务",
                     "箭头表示验证顺序；只有真正做过发布与恢复检查，收益才有证据。",
                     [("保持接口兼容", "旧调用者仍可使用"), ("单独升级通知", "其他部分不跟着发布", True), ("观察并能回滚", "识别失败、恢复版本")],
                     ["检查前提", "核对结果"])),
        card("前提变了，原来合适的方案也可以重新选择。",
             ["一人维护、需求还在变化时，可以先保留模块化单体。",
              "出现明确的独立发布需求，且具备运维能力后，再评估拆分。"],
             "不能只凭团队人数或请求量的单个数字，就断定必须采用微服务。",
             diagram("compare", "约束变化，引出不同候选",
                     "箭头表示推理顺序。两排都是教学情境，不是通用选型门槛。",
                     [("一人维护", "需求快速变化"), ("先保留单体", "模块边界清楚", True), ("接受的代价", "一起部署"),
                      ("独立团队", "通知频繁发布"), ("考虑拆出服务", "已有监控回滚", True), ("接受的代价", "网络与协作成本")],
                     ["据此比较", "写明后果"], ["情境 A", "情境 B"])),
    ],
    "W7": [
        card("补上背景和后果，结论才成为可重新判断的决策。",
             ["说明当时的约束，列出至少一个可行备选。",
              "写清选择、状态和代价；条件变了，就知道该重审哪里。"],
             "先选本地存档，因为要断网演示；同时承认跨设备同步要另做。",
             diagram("stack", "一条 ADR，串起理由和后果",
                     "箭头表示推理，不是程序调用。被替代的决策保留历史与替代关系。",
                     [("背景与备选", "要断网演示／也考虑云端"), ("选择与状态", "接受：先采用本地存档", True), ("后果与重审", "同步要另做／需求变则重审")],
                     ["为什么选", "承担什么"])),
        card("把风险放进具体情境，再安排可跟进的行动。",
             ["同时讨论发生可能性与影响，不把估计当精确概率。",
              "低概率也不代表可以忽略重大损失、合规或安全要求。"],
             "对“演示断网无法保存”，可安排一次断网保存与恢复检查。",
             diagram("matrix", "风险矩阵帮助讨论优先级",
                     "坐标是定性示意，不是对你的项目作风险评级。实际行动还要考虑约束与可接受损失。",
                     [("经常的小问题", "考虑减少干扰"), ("较常见的重大问题", "优先讨论缓解", True),
                      ("偶发的小问题", "记录并观察"), ("少见但后果重大", "仍需恢复与预防", True)])),
        card("换读者时，调整图的细节层次。",
             ["面向非技术读者，先讲范围和关键交互。",
              "面向维护者，再补接口、实现和数据细节；箭头始终要有含义。"],
             "解释断网影响时不必铺满文件名；维护存档时再展开保存接口。",
             diagram("compare", "同一系统，面向两种对话",
                     "上排讲外部关系，下排讲内部使用。两张图的框处于不同层次。",
                     [("玩家", "谁在使用"), ("游戏系统", "要完成什么"), ("云存档", "外部依赖"),
                      ("保存调用者", "提交状态"), ("保存接口", "约定输入输出", True), ("具体实现", "文件或数据库")],
                     ["交互", "交互"], ["确认系统范围", "讨论实现改动"])),
    ],
    "W8": [
        card("文档按读者的问题组织，帮助他做下一个决定。",
             ["先说明目标、范围、约束，再组织结构、行为和决策依据。",
              "arc42 提供十二节问题框架；不适用的内容要说明原因。"],
             "接手存档的同学，需要知道从哪里改、哪些约束不能破坏、改完检查什么。",
             diagram("grid", "把材料放到读者要问的问题下",
                     "四格归纳 arc42 中相关内容，不是新增一套文档规范。",
                     [("为什么做", "目标、约束、范围"), ("怎么组成", "策略、构建块与运行时"),
                      ("为什么这样选", "决策、质量与风险", True), ("怎样交接", "部署、约定与术语")],
                     [], ["从问题出发", "用依据回答"])),
        card("构建块、运行时和部署图，各回答一个不同问题。",
             ["构建块讲谁负责什么，运行时讲一次操作怎样走。",
              "部署图讲程序和数据在哪里，三个视角需要互相对得上。"],
             "同一存档组件，在职责图里是一块功能；在部署图里还要说明运行位置。",
             diagram("compare", "同一次保存，切换观察视角",
                     "上排表示职责使用关系，下排表示一次保存的时间过程；部署位置需另外说明。",
                     [("界面组件", "负责交互"), ("存档接口", "隔离实现", True), ("存档实现", "负责读写"),
                      ("点击保存", "起点"), ("提交并写入", "处理状态"), ("显示结果", "成功或失败")],
                     ["使用", "使用"], ["谁负责什么", "这次怎样运行"])),
        card("交接要靠独立解释和核对，让判断回到你自己手中。",
             ["先确认共同目标，再比较备选和代价。",
              "让新读者走完一个具体改动，观察文档缺了哪一环。"],
             "合上教程解释一次保存流程，再回看 W1：哪条判断被新证据改变了？",
             diagram("flow", "从文档走到独立验证",
                     "箭头表示学习与交接步骤。读完、图画全或选对练习，都不直接等于掌握。",
                     [("自己先解释", "不看示例走完流程", True), ("对照文档证据", "找遗漏和错误"), ("修正并再检验", "换一个新情境")],
                     ["暴露疑点", "验证理解"])),
    ],
}


def enrich(lessons):
    """只用于生成定义；页面不能调用它给旧账本补内容。"""
    result = deepcopy(lessons)
    for uid, cards in VISUALS.items():
        segments = result[uid]["segments"]
        if len(cards) != len(segments):
            raise ValueError(f"{uid} 的图解与概念小节数量不一致")
        for segment, visual in zip(segments, cards):
            segment.update(deepcopy(visual))
    return result


def split_paragraph(text):
    """按完整句子分段，保持文字和顺序，不靠截断缩减推理。"""
    return re.findall(r'.+?(?:[。！？][”’」』）"]*|$)', str(text), flags=re.S)


def geometry(data):
    """给语义图确定性排版；全部尺寸在 viewBox 内。"""
    kind = data["kind"]
    n = len(data["nodes"])
    if kind == "flow":
        return 640, 170, [(20 + i * 215, 55, 170, 82) for i in range(n)]
    if kind == "compare":
        return 640, 310, [(20 + (i % 3) * 215, 45 + (i // 3) * 145, 170, 82) for i in range(n)]
    if kind == "stack":
        return 640, 330, [(160, 12 + i * 116, 320, 82) for i in range(n)]
    if kind == "hub":
        return 640, 255, [(235, 12, 170, 82)] + [(20 + i * 215, 158, 170, 82) for i in range(n - 1)]
    if kind == "grid":
        return 640, 340, [(65 + (i % 2) * 292, 57 + (i // 2) * 155, 265, 98) for i in range(n)]
    if kind == "matrix":
        return 640, 325, [(65 + (i % 2) * 292, 57 + (i // 2) * 125, 265, 98) for i in range(n)]
    raise ValueError(f"未知示意图布局：{kind}")


def describe(data):
    """无障碍说明和提问背景共用同一份图义。"""
    return str(data["caption"]) + " 图中各块：" + "；".join(
        str(node["title"]) + "，" + str(node.get("detail") or "")
        + ("，本次关注" if node.get("focus") else "") for node in data["nodes"])


def svg(data, prefix):
    """受控 SVG；账本中的标题/节点/连线始终作为文本转义。"""
    e = lambda text: html.escape(str(text), quote=True)
    width, height, boxes = geometry(data)
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-labelledby="{e(prefix)}-title {e(prefix)}-desc">',
           f'<title id="{e(prefix)}-title">{e(data["title"])}</title>',
           f'<desc id="{e(prefix)}-desc">{e(describe(data))}</desc>',
           f'<defs><marker id="{e(prefix)}-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z"/></marker></defs>']

    def line(x1, y1, x2, y2, label, tx, ty):
        out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" marker-end="url(#{e(prefix)}-arrow)"/>')
        if label:
            out.append(f'<text class="tv-link" x="{tx}" y="{ty}" text-anchor="middle">{e(label)}</text>')

    kind = data["kind"]
    links = data.get("links") or []
    if kind in ("flow", "compare"):
        rows = 2 if kind == "compare" else 1
        for row in range(rows):
            for i in range(2):
                a, b = boxes[row * 3 + i], boxes[row * 3 + i + 1]
                label = links[i] if i < len(links) else ""
                if label:
                    line(a[0]+a[2]+2, a[1]+a[3]/2, b[0]-3, b[1]+b[3]/2,
                         label, (a[0]+a[2]+b[0])/2, a[1]-9)
        if kind == "compare":
            for i, lane in enumerate(data.get("lanes") or []):
                out.append(f'<text class="tv-lane" x="20" y="{21+i*145}">{e(lane)}</text>')
    elif kind == "stack":
        for i in range(len(boxes)-1):
            a, b = boxes[i], boxes[i+1]
            line(320, a[1]+a[3]+2, 320, b[1]-4, links[i] if i < len(links) else "",
                 420, a[1]+a[3]+22)
    elif kind == "hub":
        a = boxes[0]
        for i, b in enumerate(boxes[1:]):
            line(a[0]+a[2]/2, a[1]+a[3]+2, b[0]+b[2]/2, b[1]-4,
                 links[i] if i < len(links) else "", b[0]+b[2]/2, b[1]-16)
    elif kind == "matrix":
        out += ['<text class="tv-axis" x="5" y="25">可能性</text>',
                '<text class="tv-lane" x="190" y="25" text-anchor="middle">影响较小</text>',
                '<text class="tv-lane" x="490" y="25" text-anchor="middle">影响较大</text>',
                '<text class="tv-axis" x="5" y="105">较常见</text>',
                '<text class="tv-axis" x="5" y="230">较少见</text>']
    elif kind == "grid":
        for i, lane in enumerate(data.get("lanes") or []):
            out.append(f'<text class="tv-lane" x="65" y="{30+i*155}">{e(lane)}</text>')

    for node, (x, y, w, h) in zip(data["nodes"], boxes):
        out.append(f'<g class="tv-node{" tv-focus" if node.get("focus") else ""}">')
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12"/>')
        out.append(f'<text class="tv-node-title" x="{x+w/2}" y="{y+32}" text-anchor="middle">{e(node["title"])}</text>')
        # 细节逐行显示，避免强行缩小整张图。
        detail = str(node.get("detail") or "")
        limit = max(8, int(w/16))
        for i, start in enumerate(range(0, len(detail), limit)):
            out.append(f'<text class="tv-node-detail" x="{x+w/2}" y="{y+58+i*19}" text-anchor="middle">{e(detail[start:start+limit])}</text>')
        out.append('</g>')
    return "".join(out) + '</svg>'


CSS = """
.teach-segment{border-top:1px solid var(--line);padding-top:22px;margin:26px 0}
.teach-segment:first-child{border-top:0;padding-top:0}
.teach-lead{font-size:16px!important;font-weight:650;color:var(--fg);margin:10px 0 14px!important}
.teach-inline-figure{margin:16px 0 18px;padding:14px 14px 10px;border:1px solid var(--line);
  border-radius:12px;background:var(--bg);min-width:0}
.teach-inline-figure figcaption{font-weight:650;font-size:14.5px;margin-bottom:8px}
.tv-origin{color:var(--acc);font-size:12px;font-weight:500;margin-right:7px}
.tv-canvas{overflow-x:auto;max-width:100%;overscroll-behavior-x:contain}
.tv-canvas:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.teach-inline-figure svg{display:block;width:100%;min-width:520px;height:auto;color:var(--fg)}
.teach-inline-figure p{font-size:12.5px!important;color:var(--dim);line-height:1.7!important;margin:8px 0 0!important}
.tv-node rect{fill:var(--card);stroke:var(--line);stroke-width:1.8}
.tv-focus rect{fill:var(--acc2);stroke:var(--acc);stroke-width:2.6}
.teach-inline-figure text{fill:currentColor;font-family:inherit}
.tv-node-title{font-size:20px;font-weight:650}
.tv-node-detail{font-size:16px;fill:var(--dim)!important}
.teach-inline-figure line{stroke:var(--dim);stroke-width:2}
.teach-inline-figure marker path{fill:var(--dim)}
.tv-link{font-size:14px;fill:var(--dim)!important}
.tv-lane{font-size:18px;font-weight:650;fill:var(--acc)!important}
.tv-axis{font-size:15px;fill:var(--dim)!important}
.teach-brief{margin:12px 0}
.teach-brief p{margin:9px 0!important;line-height:1.85!important}
.teach-example{border-left:3px solid var(--acc);padding:9px 13px;background:var(--acc2);
  border-radius:0 8px 8px 0;margin:14px 0}
.teach-example strong{font-size:12px;color:var(--acc)}
.teach-example p{margin:4px 0 0!important;font-size:14px!important;line-height:1.8!important}
.teach-details{margin:14px 0 22px;color:var(--dim)}
.teach-details>summary{font-size:13px;cursor:pointer;padding:5px 0}
.teach-details p{font-size:14px!important;line-height:1.85!important;margin:10px 0!important}
@media(max-width:600px){.teach-inline-figure{padding:10px}.teach-inline-figure svg{min-width:510px}
 .teach-example{padding:8px 10px}.teach-lead{font-size:15.5px!important}}
"""
