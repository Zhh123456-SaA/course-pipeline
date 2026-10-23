# -*- coding: utf-8 -*-
"""架构专题的讲解教具；内容经 topic.build 入账，渲染只接收账本中的教学。"""
from __future__ import annotations

import html
import urllib.parse
import topic_visuals


def _source(title: str, url: str, scope: str) -> dict:
    return {"title": title, "url": url, "scope": scope}


C4 = _source("C4：组件是什么", "https://c4model.com/abstractions/component",
             "组件通过明确接口封装相关功能；组件不必能独立部署。")
QUALITY = _source("arc42：质量需求与情境", "https://docs.arc42.org/section-10/",
                 "用具体情境和可度量的响应表达质量要求。")
CONTEXT = _source("C4：系统上下文图", "https://c4model.com/diagrams/system-context",
                 "先说明系统与用户、外部系统的关系，再逐层展开。")
STYLES = _source("Azure：架构风格（中文）", "https://learn.microsoft.com/zh-cn/azure/architecture/guide/architecture-styles/",
                "风格的结构、适用情境与代价；不按技术流行度选型。")
PIPES = _source("Azure：管道与过滤器（中文）", "https://learn.microsoft.com/zh-cn/azure/architecture/patterns/pipes-and-filters",
               "将处理拆成有输入输出契约的可组合步骤。")
EVENTS = _source("Azure：事件驱动（中文）", "https://learn.microsoft.com/zh-cn/azure/architecture/guide/architecture-styles/event-driven",
                "事件生产者、通道与消费者，以及解耦和一致性的代价。")
CONSUMERS = _source("Azure：竞争消费者", "https://learn.microsoft.com/en-us/azure/architecture/patterns/competing-consumers",
                   "队列分工不同于广播；重复投递需要幂等处理。")
MICRO = _source("Lewis / Fowler：微服务", "https://martinfowler.com/articles/microservices.html",
               "围绕业务能力组织、独立部署与自动化运维。")
ADR = _source("Nygard：记录架构决策", "https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions",
             "背景、决策、状态、后果；被替代的旧决策应保留。")
ARC42 = _source("arc42：十二节文档", "https://docs.arc42.org/home/",
               "上下文、构建块、运行时、部署、决策、质量及风险各自回答的问题。")
FENIX = _source("凤凰架构：SOA 时代（中文）", "https://icyfenix.cn/architecture/architect-history/soa.html",
               "插件式组织、服务交互与企业级编排的历史背景。")
PREREQUISITES = _source("凤凰架构：微服务需要的条件（中文）", "https://icyfenix.cn/methodology/forward-msa/prerequest.html",
                       "部署、监控与协作能力也是服务拆分的前提。")
SPACE = _source("GigaSpaces：内存数据网格", "https://docs.gigaspaces.com/16.4/overview/the-in-memory-data-grid.html",
                "基于空间的处理单元、数据分区与复制；仅借概念，不采用产品性能宣传数字。")

# 全部例子与数字均为 AI 编写的教学情境，不是用户工程的现场事实。
LESSONS = {
    "W1": {
        "lead": "从一个按钮开始：玩家点了“结束回合”，软件里面发生了什么？这节不要求你先会写代码。",
        "before": "零基础即可。先读三小节，再点图解逐步看；书目留作课后查阅。",
        "segments": [
            {"title": "先把软件想成几个人合作", "paragraphs": [
                "想象你和两位同学办桌游活动：一人接收玩家的选择，一人按规则算结果，一人保管卡牌数据。软件也可以这样分工。这里把负责显示和按钮的一块叫“界面”，按规则计算的一块叫“规则计算”，保存卡牌和数值的一块叫“游戏数据”。这些都是职责，不要求你先认识某个文件名。",
                "“组件”就是对外有清楚用法的一组相关功能。比如规则计算接收“当前状态、玩家动作”，交回“新状态”。这份双方约好的输入和输出叫“接口”。接口不一定是网络地址，也可以只是同一个程序里一次函数调用；一块组件也可能由多个文件组成。",
                "先记住这个完整过程：界面收集动作 → 请规则计算处理 → 得到新状态 → 界面重新显示。我们先用箭头讲这次动作怎么走；如果要讲“谁必须知道谁的接口”，必须另画依赖图，并给箭头写明含义。"]},
            {"title": "再看一个改动会传到哪里", "paragraphs": [
                "现在把按钮从红色改成蓝色。合理的分工下，只需要改界面的显示；计算规则既不用知道颜色，也不用改变结果。再把“每回合加 1 分”改成“加 2 分”，应该去找负责计分规则的地方。判断边界的起点，就是观察一种变化会迫使哪些部分一起改。",
                "“内聚”可以理解为同一块里的人是否围绕同一件事工作；“耦合”是几块之间互相牵动的程度。目标不是让所有部分完全无关，而是把必需的合作约定清楚。例如界面需要规则计算的结果，这是合理依赖；规则计算还必须知道按钮颜色，通常就多知道了一件无关的事。",
                "不要用“改了两个文件”直接判错。新增一种玩家状态，本来就可能需要数据、计算、显示共同支持。要接着问：它们一起变化是业务本身要求，还是同一条规则被重复写在不同地方？后者才提示你可能需要收拢规则。"]},
            {"title": "最后才谈架构与取舍", "paragraphs": [
                "架构设计是在约束下安排这些职责、关系和重要决策。颜色通常容易改；如果所有地方都默认“游戏只在一台电脑上”，后来要加多人联机，就会触及状态归谁管理、动作如何同步、断线怎么办。影响范围和修改成本可以帮助识别重要决策，但不是架构的唯一严格定义。",
                "先示范一次判断：教学情境是“一个人维护，演示现场可能断网，只需单机玩”。候选 A 把规则放本机；候选 B 每步都请求服务器。A 能满足断网约束且运维少，但跨设备同步更难；B 便于集中管理，却需要网络和服务器。此情境下先选 A。",
                "如果情境改成“多人同时竞争、必须由服务器防作弊”，判断就可能改变。写出“为什么选它、付出什么、何时换另一种”，比记住“本地好”更接近架构思考。现在你可以用下面的示范练读图，再尝试把这套问法用到真实项目。"]},
        ],
        "walkthrough": {"title": "看一次变化怎样穿过组件", "legend": "箭头表示调用或读取；高亮框是这一步要观察的部分。",
            "frames": [
                {"title": "1 · 先认分工", "text": "界面接收动作并调用规则；规则读取游戏数据。规则结果返回后，界面再显示。注意：箭头讲的是调用方向，结果可以沿调用关系返回。", "nodes": ["界面", "规则计算", "游戏数据"], "edges": [[0, 1, "调用"], [1, 2, "读取"]], "active": [0, 1, 2]},
                {"title": "2 · 只换按钮颜色", "text": "现在只改界面。输入给规则的动作格式没变，所以规则和数据不用跟着变。这就是把变化限制在边界内的一个例子。", "nodes": ["界面：换颜色", "规则计算", "游戏数据"], "edges": [[0, 1, "接口不变"], [1, 2, "读取"]], "active": [0]},
                {"title": "3 · 改计分规则", "text": "计分算法归规则计算负责，就先改那里；如果只是数值配置，则可能改游戏数据。先确认职责和接口，再决定改动位置，不能只凭文件名字猜。", "nodes": ["界面", "规则：改算法", "数据：数值配置"], "edges": [[0, 1, "输入不变"], [1, 2, "读取配置"]], "active": [1, 2]},
            ]},
        "practice": {"prompt": "跟着想：现在只要增加“深色界面”，哪种设计更容易改？",
            "choices": [
                {"text": "把颜色写进每条计分规则", "feedback": "试着追一次修改：同一个颜色出现在很多计分规则里，换主题就要逐处修改，也容易漏。颜色与计分没有共同变化的理由，可以先把颜色放回界面。"},
                {"text": "界面管理颜色，规则只交回状态", "feedback": "这样界面可以用同一份状态换一套配色，规则接口不变。你刚才用“变化能否留在一个边界内”比较了两种设计。前提是主题确实只影响显示。"},
                {"text": "立刻为颜色另建一个网络服务", "feedback": "独立服务也能提供颜色，但这个单机情境没有独立部署的需要，却增加了网络故障和运维。先有具体收益，再承担这笔成本。"}],
            "takeaway": "请用自己的话补一句：当只改外观时，规则计算应该知道什么、无需知道什么？之后再去现场证据核对真实项目。"},
        "sources": [C4, ADR],
    },
    "W2": {
        "lead": "“能存档”和“断网仍能存档”差在哪里？从一句模糊要求走到可检查的目标。",
        "before": "接着 W1 的职责与接口；这次学习怎样判断一个方案是否满足需要。",
        "segments": [
            {"title": "先分清做什么与做得怎样", "paragraphs": [
                "“玩家能保存进度”描述功能：软件要完成什么。“断网后仍能保存进度”补充了运行条件；“保存后重新打开仍在”补充了可靠性要求。两种方案可能都带保存按钮，却只有一种满足你的使用情境，因此仅列功能不够。",
                "性能、可靠性、可修改性等是讨论质量的词，但“速度要快”还不能用来做决定。先追问谁在什么环境下做什么、期望什么响应。不要把所有品质都写成最高优先级，那会隐藏真正的冲突。"]},
            {"title": "把形容词翻译成一个实验", "paragraphs": [
                "先看示范：“要快” → “在一台约定的测试电脑上，载入这份固定存档时，点击到可操作的耗时达到约定阈值”。这里必须说明设备、样本和测量方式；如果记录多次测试，还要说明看的是平均值还是较慢的尾部。阈值要按真实需求约定，不能把示例数字当行业标准。",
                "“支持离线”也能变成实验：加载完成后断网，执行保存，再关闭并打开，检查状态是否保留。这条实验能提供某个环境下的证据；换了浏览器、设备或存储设置，还需重新验证。可重复的检查比一句自评更有用。"]},
            {"title": "再排序，承认代价", "paragraphs": [
                "现在比较本地存档与云端存档。本地写入不需要每次请求网络，但跨设备同步要另想办法；云端便于多设备共享，却增加了网络依赖。在“现场断网也要演示”的情境里，离线是硬约束；在“换手机必须接着玩”的情境里，同步的重要性上升。",
                "先选最关键的两三条，写清如何检查，再比较方案。质量要求可能冲突，也可能相互支持，不能假设“加了缓存就一定更快更可靠”。最终要用具体工作负载和失败情境检验收益与代价。"]},
        ],
        "walkthrough": {"title": "把同一个存档功能放进不同环境", "legend": "箭头表示存档请求流向；这是架构教学情境。", "frames": [
            {"title": "1 · 只看到功能", "text": "玩家点击保存，程序写入存储。图上有保存路径，只能说明它打算做什么，还不能证明保存成功或满足离线要求。", "nodes": ["玩家点击", "保存逻辑", "存储位置"], "edges": [[0, 1, "保存"], [1, 2, "写入"]], "active": [1]},
            {"title": "2 · 加上断网条件", "text": "如果每次保存都要请求云端，断网时这条路径会中断。先明确断网仍保存是不是硬要求，再决定是否需要本地路径。", "nodes": ["玩家点击", "保存逻辑", "云端：断网不可达"], "edges": [[0, 1, "保存"], [1, 2, "网络中断"]], "active": [2]},
            {"title": "3 · 写成验收实验", "text": "在约定环境里保存到本地，关闭重开，核对状态。通过这次实验只说明该条件下可用；并不自动证明跨设备同步或永久不丢失。", "nodes": ["断网保存", "本地存储", "重开后核对"], "edges": [[0, 1, "写入"], [1, 2, "读回比较"]], "active": [0, 1, 2]},
        ]},
        "practice": {"prompt": "把“这个程序要可靠”改成下一步能执行的工作，先选哪句？", "choices": [
            {"text": "在约定环境断网保存，重开后核对状态", "feedback": "这给出了环境、动作和可观察结果，可以真正执行。接下来还应确定样本和失败时的判据。这只是可靠性的一个情境，不代表覆盖了所有故障。"},
            {"text": "所有时候都不能出错", "feedback": "愿望很明确，但你还不知道要模拟哪些故障，也不知道怎么证明。先挑一个最重要的失败情境，才能设计和检查。"},
            {"text": "换最先进的数据库就会可靠", "feedback": "技术选择不能替代需求。先说要抵抗哪种故障，再查这个数据库与部署方式是否能做到，并测恢复过程。"}], "takeaway": "照这个句式写一条：在……条件下，发生……，系统应……，用……检查。"},
        "sources": [QUALITY],
    },
    "W3": {
        "lead": "画了三个框，就有三个服务吗？先理解边界的层次，再决定是否引入网络。",
        "before": "需要 W1 的组件与接口、W2 的质量情境。",
        "segments": [
            {"title": "从外面看，再向里面放大", "paragraphs": [
                "先把整个游戏画成一个框，旁边是玩家和可能连接的云存档。这张图先回答“谁使用它、它与谁交流”。接着把游戏放大，才看界面、规则、存档等内部职责。若一开始就铺满文件名，读者很难知道系统到底解决什么问题。",
                "同一个软件可以有不同层次的图。组件图讲内部职责与接口；部署图讲程序跑在哪台机器或哪个环境。两张图的框含义不同，不能因为画了三个组件框，就推断存在三台服务器。图例和范围要先讲清。"]},
            {"title": "逻辑分开，不等于分开部署", "paragraphs": [
                "在一个程序里，规则计算和存档也能通过清楚接口合作，仍一起启动、一起发布，这是一种模块化单体的安排。换成两个独立运行的服务后，调用就跨过网络，必须面对超时、连接中断和服务版本不一致。拆成文件与拆成服务的成本不是一回事。",
                "接口可以有助于替换内部实现，但“能替换一块功能”不等于“能单独部署”。例如替换存档格式后仍需重新发布整个程序；只有部署边界也支持独立发布，才得到那项收益。先说清你需要哪一种独立性。"]},
            {"title": "用一个变化验证边界", "paragraphs": [
                "示范：现在把存档从文件换成数据库。若规则只通过“保存状态、载入状态”接口调用存档，实现可以集中变化；若规则到处拼接文件路径，存档细节就渗进了规则。先列出需要改的地方，再判断是否值得收拢。",
                "这不意味着接口越多越好。对一次性实验，多包一层可能只增加理解成本。先判断变化是否真实、影响是否值得隔离；等需要独立扩容或独立发布时，再评估跨网络拆分，不能把“模块多”当成熟度。"]},
        ],
        "walkthrough": {"title": "同样的三个职责，三种观察角度", "legend": "每帧都标明箭头含义；不要把调用图当机器部署图。", "frames": [
            {"title": "1 · 系统外部", "text": "先只看玩家、游戏系统、云存档的关系，暂时不展开文件。这适合先和不写代码的人确认范围。", "nodes": ["玩家", "游戏系统", "云存档系统"], "edges": [[0, 1, "使用"], [1, 2, "同步"]], "active": [1]},
            {"title": "2 · 程序内部", "text": "放大一个游戏程序，看到界面调用规则，规则调用存档接口。这些职责可以都在同一个进程里，箭头是程序内调用。", "nodes": ["界面", "规则", "存档组件"], "edges": [[0, 1, "本地调用"], [1, 2, "本地调用"]], "active": [0, 1, 2]},
            {"title": "3 · 真的拆成服务", "text": "现在规则服务和存档服务分别运行，箭头跨网络。若存档超时，规则必须有处理办法；多一条线，就多了一类可能失败的交互。", "nodes": ["客户端", "规则服务", "存档服务"], "edges": [[0, 1, "网络请求"], [1, 2, "可能超时"]], "active": [1, 2]},
        ]},
        "practice": {"prompt": "只有一人维护，近期只需换一种存档实现。先尝试什么？", "choices": [
            {"text": "先明确存档接口，在原程序里替换实现", "feedback": "这先隔离真实变化，保留一次部署的简单性。之后若出现明确的独立发布或扩容需求，再重新评估服务边界。"},
            {"text": "每个文件都变成网络服务", "feedback": "文件边界未必等于业务边界。这样做马上引入超时和部署协调，却未说明给当前目标带来什么。"},
            {"text": "画三个框就算独立部署完成", "feedback": "图只能描述设计。还要实际具有独立运行、版本兼容和部署流程，才能获得独立部署能力。"}], "takeaway": "用两句话分别解释：组件边界解决什么？部署边界又增加了什么问题？"},
        "sources": [CONTEXT, C4, MICRO],
    },
    "W4": {
        "lead": "分层、管道、微内核为什么形状不同？先看“工作怎么分”，再记名字。",
        "before": "接着 W3：本节的结构首先是逻辑组织方式，不必都拆成网络服务。",
        "segments": [
            {"title": "分层：按职责种类排队", "paragraphs": [
                "想象一次报名：页面接收姓名，业务规则判断是否有资格，数据访问负责读写记录。分层把显示、业务判断、存储访问等不同种类的责任分开。好处是你先知道某类改动应往哪层找；调用方向要有规则，不能让每层随意绕过其他层。",
                "代价是一次业务变化可能跨越多层，例如新增报名条件既改页面又改规则和存储。层数更多不等于边界更好；要看它能否降低当前的变化成本。逻辑上的层，也不必每层部署在不同机器上。"]},
            {"title": "管道：让材料依次被加工", "paragraphs": [
                "把一份讲义变成卡片时，可以先提取文本，再整理结构，再导出卡片。每步接收上一步的结果，产出下一步能读的格式，这就是管道式思路。若每步只依赖明确输入输出，就较容易单独替换某一步或组合出另一条流程。",
                "这种做法适合可拆成加工步骤的任务。若每步都要随时回头修改别人的内部状态，管道的清楚边界就会被破坏。能交换步骤也有前提：前一步的输出必须符合后一步的输入，不能因为画成箭头就随意调换。"]},
            {"title": "微内核：稳定中心接可变扩展", "paragraphs": [
                "再想象一款阅读器：核心负责打开页面与统一操作，各种文件格式由插件处理。核心通过约定的插件接口调用扩展；新增格式时，尽量新增插件而少改核心。这适用于确实存在多类扩展、核心又相对稳定的情境。",
                "代价是你必须设计和维护插件契约，也要考虑插件出错怎么办。只有一种固定输入的小工具，先做插件系统可能过早。三种风格可以组合：系统内部可以分层，其中一条处理任务采用管道，文件支持再通过插件扩展。先选需要隔离的变化，再决定组织方式。"]},
        ],
        "walkthrough": {"title": "三种图，回答三种分工问题", "legend": "箭头表示调用或数据交接，具体含义随帧标明。", "frames": [
            {"title": "1 · 分层", "text": "页面调用业务层，业务层通过数据访问层读写。这里按职责种类分工；添加完整业务可能跨三层。", "nodes": ["页面", "业务规则", "数据访问"], "edges": [[0, 1, "调用"], [1, 2, "读写"]], "active": [1]},
            {"title": "2 · 管道", "text": "提取、整理、导出依次加工同一份材料。关注每步输入输出是否兼容；独立步骤不应偷读彼此内部状态。", "nodes": ["提取文本", "整理结构", "导出卡片"], "edges": [[0, 1, "文本"], [1, 2, "结构化内容"]], "active": [0, 1, 2]},
            {"title": "3 · 微内核", "text": "中间是稳定核心，两边是不同格式插件。箭头从核心指向插件，表示核心通过契约调用扩展；并不表示插件必须运行在其他服务器。", "nodes": ["PDF 插件", "阅读器核心", "DOCX 插件"], "edges": [[1, 0, "调用插件"], [1, 2, "调用插件"]], "active": [1]},
        ]},
        "practice": {"prompt": "任务是“录音 → 转写 → 清理 → 导出”，每步格式清楚，常需替换转写器。先尝试哪种组织？", "choices": [
            {"text": "管道，先约定每步输入输出", "feedback": "这与顺序加工、替换步骤的需求匹配。仍要检查数据格式、错误处理和重跑策略；不能只画四个框就认为已经可靠。"},
            {"text": "因为名字高级，所以全改微内核", "feedback": "插件式扩展可能有用，但当前最明显的关系是顺序加工。先解释需要什么扩展能力，再决定是否额外设计插件契约。"}], "takeaway": "换一个需求再比较：经常新增文件格式时，为什么微内核可能变得划算？"},
        "sources": [STYLES, PIPES, FENIX],
    },
    "W5": {
        "lead": "“保存成功后通知排行榜”一定要当场做完吗？观察等待、解耦与重复消息。",
        "before": "接着 W4 的分工；这里只模拟交互，不连接真实后台。",
        "segments": [
            {"title": "先看同步调用为什么会等待", "paragraphs": [
                "玩家保存后，存档服务立即调用排行榜，并等它回复，再告诉玩家保存成功。路径简单、错误容易沿调用返回，但排行榜变慢时，玩家也可能被拖住。这里要先确认“存档成功”和“排行榜更新完成”是否真是同一件必须一起完成的事。",
                "服务化只是把一部分职责作为服务暴露，不自动等于异步。多个服务还可以彼此同步调用。是否跨网络、是否等待回复、是否独立部署是不同问题，应该分别说明。"]},
            {"title": "用事件说已经发生的事", "paragraphs": [
                "另一种安排是先可靠保存状态，再发布“存档已更新”的事件，排行榜之后处理。事件描述已经发生的事实，和“请替我保存”这种命令含义不同。发布者可以不认识所有订阅者，增加一个统计订阅者时，不必修改原来每个调用点。",
                "换来的代价是排行榜可能暂时落后，事件可能延迟或重复，保存与事件发布之间也可能失败。不能简单假设“保存后随手发一下就不会丢”。真实系统需要选择可靠的交付方式并检查失败恢复；本节先把这些风险在图上标出来。"]},
            {"title": "广播、分工和幂等要分清", "paragraphs": [
                "若排行榜和统计都需要同一条事件，这是订阅不同用途；若三名工作者只为分担同一项任务，希望一条消息由其中一名处理，这是竞争消费。前者关心每类订阅者都收到，后者关心同一类任务如何分工，不能混为“有队列就广播”。",
                "幂等是同一个操作重复执行时，最终业务效果不被重复增加。若“加 10 分”事件重投，直接再加一次会变 20 分；可以用事件编号记录是否处理过，或按版本设置确定状态。幂等要围绕具体操作设计；有了它也不代表所有并发和顺序问题都消失。"]},
            {"title": "进一步：基于空间怎样分散压力", "paragraphs": [
                "假设活动开场瞬间有很多请求，都去同一个数据库读写，那里可能成为瓶颈。一类基于空间的做法把处理逻辑与内存中的数据放在相近的处理单元，用分区和复制把工作分散到多个单元。先理解成“让处理靠近它需要的数据”，不是在原程序前加一个缓存就自动变成这种风格。",
                "代价是副本如何保持一致、机器失效后怎么恢复、内存数据如何持久保存。若当前负载很小，这些复杂度可能大于收益。比较时要问瓶颈是否经过测量、分区是否合适、允许怎样的一致性；不能把“在内存里”误解为既无限快又永不丢失。"]},
        ],
        "walkthrough": {"title": "保存之后，谁在等谁", "legend": "这是简化的消息流程；未画出的可靠发布机制仍需单独设计。", "frames": [
            {"title": "1 · 同步等待", "text": "保存请求还在等排行榜回复。排行榜变慢可能延长整次请求；若两者必须立即一致，这笔等待成本可能合理。", "nodes": ["玩家", "存档服务", "排行榜"], "edges": [[0, 1, "保存请求"], [1, 2, "等待回复"]], "active": [2]},
            {"title": "2 · 改为事件通知", "text": "保存后可靠发布事件，排行榜稍后处理。玩家可先得到保存结果，但界面必须能接受排行榜暂时没更新。", "nodes": ["已保存状态", "事件通道", "排行榜消费者"], "edges": [[0, 1, "发布事实"], [1, 2, "稍后处理"]], "active": [1]},
            {"title": "3 · 同一事件又到一次", "text": "消费者收到相同事件编号，识别为已处理，避免再次加分。重点是业务效果只发生一次；并非假设传输从来不会重复。", "nodes": ["事件 #42 重投", "检查处理记录", "不再重复加分"], "edges": [[0, 1, "检查编号"], [1, 2, "已处理"]], "active": [1, 2]},
        ]},
        "practice": {"prompt": "同一条“奖励 10 分”消息来了两次，哪个处理更稳妥？", "choices": [
            {"text": "按业务事件编号去重，再执行奖励", "feedback": "方向合理，但真实实现还要保证“记录已处理”和“发奖励”不会因中途失败而脱节。先把重复投递当正常可能，再设计原子性与恢复。"},
            {"text": "相信队列，只要收到就加分", "feedback": "网络重试与确认丢失都可能导致重投。这个实现会重复奖励。需要明确交付语义和业务侧防重，不能只依赖一条宣传语。"}], "takeaway": "用自己的话解释：为什么“先返回保存成功”与“排行榜马上更新”是两条不同承诺？"},
        "sources": [EVENTS, CONSUMERS, SPACE],
    },
    "W6": {
        "lead": "从一份程序到多个服务，真正买到的是哪种独立性？先把收益与账单一起算。",
        "before": "需要 W3 的部署边界与 W5 的网络失败。假想报名系统是教具，真实后台未就绪时无需假装已连通。",
        "segments": [
            {"title": "先看集中编排怎样协作", "paragraphs": [
                "假想一次报名需要资格检查、审核、通知三个步骤。集中编排像一位协调员：它记录流程走到哪步，按结果决定下一步，失败时安排补偿或重试。这样流程容易集中看清；但协调员也掌握了更多业务知识，变化可能要经过它，必须考虑它自身的可靠性。",
                "企业级 SOA 经常讨论把多个已有系统整合起来，用统一契约和编排组成流程；它不等于“只要用了某一种协议”。微服务更强调围绕业务能力的独立演进。两者有交集，集中编排也能出现在微服务里，因此先比较协作和治理方式，不要只把名词排成先进与落后。"]},
            {"title": "先按业务问题找边界", "paragraphs": [
                "假想一个校园报名系统：报名负责接受申请，审核负责作出决定，通知负责发送结果。这些边界来自业务责任。直接按“学生表、申请表、消息表”各建一个服务，可能导致每完成一次报名都得跨很多服务，业务规则反而分散。",
                "有界上下文可以先理解为一块内部词义和规则相对一致的业务范围。同一个“用户”，在审核和通知里关注的字段与行为可以不同。边界不是看词是否相同，而是看谁对哪些规则与数据负责；这需要真实需求讨论，不能靠自动分表替代。"]},
            {"title": "独立部署需要实际条件", "paragraphs": [
                "微服务希望服务能围绕业务能力独立发布。假设通知需要经常改渠道，而审核必须稳定，拆分通知可能降低相互等待；但如果每次发布三个服务都必须一起升级，只是把一个发布包拆成三个，还没有得到想要的独立性。",
                "跨服务后，要处理接口兼容、监控、日志关联、部署和回滚。服务之间若共用随意改动的数据库结构，独立发布也可能被破坏。使用多种语言只是可能的选择，不是拆分本身的充分理由。"]},
            {"title": "用条件变化重新选型", "paragraphs": [
                "示范第一轮：一人维护、需求还在变、没有独立扩容压力。先选模块化单体，保持业务边界但一起部署，少承担网络与运维成本。这里的判断来自给定情境，不是“单体永远最好”。",
                "第二轮：通知由另一团队负责、发布频繁，且已有自动部署、监控和回滚能力。现在可考虑拆出通知，并明确接口与失败补偿。仍须写下淘汰的备选和验证条件；团队人数或请求量的一个数字不能单独决定是否微服务。"]},
        ],
        "walkthrough": {"title": "同一需求，随着约束变化选方案", "legend": "框首先表示业务责任；帧中另行说明是否跨网络。", "frames": [
            {"title": "1 · 先在一个程序里分工", "text": "报名、审核、通知有清楚接口，仍一起部署。一人维护时，这是先保留边界、少承担运维的一种选择。", "nodes": ["报名模块", "审核模块", "通知模块"], "edges": [[0, 1, "内部调用"], [1, 2, "内部调用"]], "active": [0, 1, 2]},
            {"title": "2 · 通知有独立发布需求", "text": "通知由独立团队维护，发布频率不同。候选方案是拆出通知服务；此时接口兼容、重试和失败恢复都进入设计。", "nodes": ["报名 / 审核程序", "通知接口", "通知服务"], "edges": [[0, 1, "跨网络"], [1, 2, "独立发布"]], "active": [2]},
            {"title": "3 · 验证独立性", "text": "尝试只升级通知服务，保持原接口并观察结果；若出错要能回滚。没有实际发布与故障证据，就先把收益记成待验证。", "nodes": ["兼容旧接口", "只升级通知", "监控与回滚"], "edges": [[0, 1, "检查兼容"], [1, 2, "观察结果"]], "active": [1, 2]},
        ]},
        "practice": {"prompt": "哪条理由更值得进入“拆出通知服务”的决策记录？", "choices": [
            {"text": "通知团队要独立发布，且已有监控回滚能力", "feedback": "这同时说明收益与承担成本的条件。还应比较在原程序里改善模块边界是否已足够，并验证拆分后的接口和故障处理。"},
            {"text": "微服务比较流行，可以换更多语言", "feedback": "这些没有回答当前瓶颈是什么。先写一个必须独立发布或扩容的具体需求，再比较方案，避免为自由度付出暂时用不到的成本。"}], "takeaway": "补齐一句：我们愿意承担……成本，换取……；如果……不成立，就先保留单体。"},
        "sources": [MICRO, STYLES, FENIX, PREREQUISITES],
    },
    "W7": {
        "lead": "半年后别人问“当时为什么这样做”，你能给他一条可重新判断的记录吗？",
        "before": "把 W1–W6 的比较方法收成决策记录；这里先完整示范一条，再让你写自己的。",
        "segments": [
            {"title": "把结论补成决策", "paragraphs": [
                "“采用本地存档”只给结论。补上背景：“现场可能断网、单人维护、暂不要求跨设备同步”；再列备选：“纯云端存档”；再写选择和代价：“先本地保存，跨设备同步另做”。现在读者才能知道，当需求改变时该重审哪一条。",
                "ADR 是单条重要决策的短记录，通常包括标题、状态、背景、决策、后果。备选可以写在背景或单列一段，不是为了凑字数，而是解释为什么没走另一条可行的路。教具里的选择需要替换成你自己的真实条件。"]},
            {"title": "把风险变成可跟进的行动", "paragraphs": [
                "风险先写成具体事件及其影响：“演示现场断网，纯云存档无法保存”。再讨论发生可能性、影响和缓解动作。估计不确定时就标不确定，不要把相乘得出的一个分数当作精确概率。矩阵帮助排序，不替你做决定。",
                "示范行动是“提前断网走完整条保存与恢复流程”。若项目真有灾难性损失、合规或安全要求，不能仅因概率估计低就忽略；还要考虑可接受损失和强制要求。本课程的普通演示情境不应被套用到所有系统。"]},
            {"title": "画图只留下这次对话需要的细节", "paragraphs": [
                "给活动组织者看，先画玩家、游戏、外部存档，讲网络中断会怎样；给维护者看，再展开保存接口和数据格式。不是外行只能看固定数目的框，而是每个框都应服务于当前问题，读者应能跟着走完一个情境。",
                "决定被新条件推翻时，保留原 ADR，标记为被哪条新记录替代。直接改掉旧理由会让后来的人看不懂迁移过程。每张图也要标范围与箭头含义，避免把部署、调用和依赖混成一张没有图例的线团。"]},
        ],
        "walkthrough": {"title": "老师示范：从一句结论补到可评审", "legend": "箭头表示推理顺序，不是软件调用。", "frames": [
            {"title": "1 · 原来只写了答案", "text": "“采用本地存档”还不知道服务于谁，也不知道放弃了什么。先不要急着评价这个选择好坏。", "nodes": ["背景：未写", "本地存档", "代价：未写"], "edges": [[0, 1, "理由缺失"], [1, 2, "后果缺失"]], "active": [1]},
            {"title": "2 · 补上约束和备选", "text": "背景是断网演示，备选是纯云端。此时本地路径的收益才和需求关联起来，读者也能反驳这个前提。", "nodes": ["断网也要保存", "本地 / 纯云端", "先选本地"], "edges": [[0, 1, "按约束比较"], [1, 2, "记录理由"]], "active": [0, 1]},
            {"title": "3 · 写代价与重审条件", "text": "承认暂不支持跨设备同步；以后若同步成为硬要求，重审并写新 ADR。用断网保存后重开核对，验证当前选择。", "nodes": ["同步要另做", "断网恢复检查", "需求变则重审"], "edges": [[0, 1, "接受代价"], [1, 2, "保留依据"]], "active": [0, 1, 2]},
        ]},
        "practice": {"prompt": "后来“跨设备同步”成为必须需求，旧 ADR 应该怎么处理？", "choices": [
            {"text": "保留旧记录，新增决策并标明替代关系", "feedback": "这样能看见前提如何改变、迁移为何发生。新记录还要说明是否保留离线路径及同步冲突怎么处理，不能只换一个结论。"},
            {"text": "删掉旧记录，只留下最新答案", "feedback": "会丢失当时合理的背景，也让人误以为本地方案从来没有理由。先保留历史与状态，再说明新证据。"}], "takeaway": "照示范给一条自己的决策补齐：背景、备选、选择、代价、验证办法、重审条件。"},
        "sources": [ADR, CONTEXT, ARC42],
    },
    "W8": {
        "lead": "让一个没参与的人能做下一个决定：把已有图、证据和 ADR 组织成能用的文档。",
        "before": "不用一口气重写十二篇文章；先把前七周的材料放到对应问题下。",
        "segments": [
            {"title": "先讲读者为什么需要这份文档", "paragraphs": [
                "假想一位同学明天接手存档功能。他先要知道软件为谁服务、哪些约束不能破坏、改动应从哪里开始。因此文档先说明目标、范围和约束，再解释整体策略。先铺术语和技术栈清单，并不能帮他决定下一步。",
                "arc42 的十二节是问题框架：目标、约束、上下文、策略、构建块、运行时、部署、横切概念、决策、质量、风险、术语。每节只写与当前系统相关的内容；不适用就解释原因，不能用空话把标题填满。"]},
            {"title": "用三个视角讲同一个场景", "paragraphs": [
                "构建块视图回答“由哪些职责组成”；运行时视图回答“一次保存如何经过这些职责”；部署视图回答“这些程序和数据实际在哪儿运行”。把三张图对照，同一个存档模块就不会一会儿被说成文件、一会儿又凭空变成远程服务。",
                "先示范最小讲法：界面把状态交给保存接口，存档实现写入本机存储，再读回核对。这个例子只描述一种假想实现；放进真实文档时必须对照现场证据，不知道的地方写待核实。图和文字都要能追到具体范围。"]},
            {"title": "交接、协作与复盘一起做", "paragraphs": [
                "两个人意见不同，可以先共同确认目标和约束，再比较备选。比如双方都要“演示不中断”，分歧在于是否现在投入同步系统，就可以用成本与真实使用情境讨论。对一个人与 AI 合作的小项目，也需要明确谁作判断、哪些检查由工具执行。",
                "最后让读者回答“加一种存档格式应从哪里改、哪些检查要重跑”。答不上来时，先补缺失的职责、接口或理由。再回看 W1，指出当初哪条前提或判断被新证据改变。完整文档和选对练习都不是掌握证明，独立解释与陌生需求下的设计仍需检验。"]},
        ],
        "walkthrough": {"title": "同一套保存设计，用三张图讲清", "legend": "每帧切换视角；箭头含义与框的层次也随视角改变。", "frames": [
            {"title": "1 · 构建块：谁负责什么", "text": "界面负责交互，存档接口隔离实现细节，存档实现负责具体读写。这是职责结构，还没说明运行在哪台机器。", "nodes": ["界面组件", "存档接口", "存档实现"], "edges": [[0, 1, "使用接口"], [1, 2, "由实现提供"]], "active": [0, 1, 2]},
            {"title": "2 · 运行时：一次保存怎么走", "text": "玩家点击后提交状态，存档实现写入，成功或失败再反馈给界面。沿这个情境补上失败处理，读者才知道实际行为。", "nodes": ["点击保存", "提交并写入", "显示成功或失败"], "edges": [[0, 1, "状态"], [1, 2, "处理结果"]], "active": [1]},
            {"title": "3 · 部署：程序和数据在哪", "text": "本例程序在本机浏览器运行，存档在本机存储，备份由另行约定的动作完成。真实环境、权限和恢复方式需要实际核实。", "nodes": ["本机浏览器", "本机存储", "可选备份位置"], "edges": [[0, 1, "本机读写"], [1, 2, "备份动作"]], "active": [0, 1]},
        ]},
        "practice": {"prompt": "新同学问“保存按钮点下去后，到底发生了什么”，先给他哪份说明？", "choices": [
            {"text": "一次保存的运行时过程，附输入、结果和失败路径", "feedback": "这直接回答他的行为问题。随后可链接到构建块找职责、部署图找运行位置，三个视角互相印证。"},
            {"text": "把全部技术名词列给他", "feedback": "名词表帮助统一词义，却没有解释交互过程。先走一个具体场景，术语在需要时解释。"}], "takeaway": "先合上教程，用自己的话走完一次保存，再拿文档核对遗漏；独立设计和延迟回忆留作真实学习验收。"},
        "sources": [ARC42, CONTEXT, ADR],
    },
}


LESSONS = topic_visuals.enrich(LESSONS)


CSS = """
.teach-intro{border:1px solid var(--acc);background:var(--acc2)}
.teach-path{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0;font-size:13px}
.teach-path a{border:1px solid var(--line);padding:5px 10px;border-radius:30px;text-decoration:none}
.teach-segment{scroll-margin-top:24px;margin:24px 0}
.teach-segment p{font-size:15px;line-height:1.9;margin:10px 0}
.teach-segment h3{font-size:17px}
.teach-sources,.teach-solution{border:1px solid var(--line);border-radius:9px;padding:10px 13px;margin:14px 0}
.teach-sources summary,.teach-solution summary,.learning-reference>summary{cursor:pointer;font-weight:600}
.teach-sources li{margin:9px 0;font-size:13px}
.teach-frame{margin:16px 0;padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--bg)}
.teach-frame svg{width:100%;height:auto;display:block;color:var(--fg)}
.teach-frame p{line-height:1.85;margin:7px 0;font-size:14px}
.teach-frame rect{fill:var(--card);stroke:var(--line);stroke-width:2}
.teach-frame .teach-active rect{fill:var(--acc2);stroke:var(--acc);stroke-width:3}
.teach-frame text{fill:currentColor;font-family:inherit;font-size:16px}
.teach-frame .teach-edge-label{font-size:12px;fill:var(--dim)}
.teach-frame line{stroke:var(--dim);stroke-width:2}
.teach-frame marker path{fill:var(--dim)}
.teach-controls[hidden],.teach-frame[hidden]{display:none}
.teach-controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.teach-choices{display:flex;flex-direction:column;align-items:stretch;gap:8px;margin:12px 0}
.teach-choices button{text-align:left;line-height:1.65}
.teach-choices button[aria-pressed=true]{border-color:var(--acc);background:var(--acc2)}
.teach-feedback{line-height:1.85;padding:12px;border-left:3px solid var(--acc);background:var(--acc2)}
.teach-feedback:empty{display:none}
.learning-reference{margin-top:20px;padding:14px 18px;border:1px solid var(--line);border-radius:12px;background:var(--card)}
.learning-reference>.step{border:0;padding:12px 0;margin-bottom:0}
.teach-next{display:inline-block;padding:9px 15px;border-radius:8px;background:var(--acc);color:white;text-decoration:none}
.teach-next:hover{color:white}
.teach-tools{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:12px 0}
.teach-tools button{font-size:13px}
@media(max-width:600px){.teach-frame{padding:8px}.teach-frame svg{min-height:140px}.teach-segment p{font-size:15px}.teach-frame text{font-size:17px}}
""" + topic_visuals.CSS


def _esc(s: object) -> str:
    return html.escape(str(s), quote=True)


def _safe_link(url: str) -> bool:
    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme in {"https", "http"} and bool(parsed.netloc)


def _diagram(frame: dict, index: int) -> str:
    """三框的带图例原创教具；不加载外部图，不执行账本里的 HTML。"""
    nodes = frame["nodes"]
    positions = [25 + i * 230 for i in range(len(nodes))]
    out = [f'<svg viewBox="0 0 700 150" role="img" aria-labelledby="teach-title-{index} teach-desc-{index}">',
           f'<title id="teach-title-{index}">{_esc(frame["title"])}</title>',
           f'<desc id="teach-desc-{index}">{_esc(frame["text"])}</desc>',
           f'<defs><marker id="teach-arrow-{index}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z"/></marker></defs>']
    for a, b, label in frame["edges"]:
        right = b > a
        x1 = positions[a] + (190 if right else 0)
        x2 = positions[b] + (0 if right else 190)
        out.append(f'<line x1="{x1}" y1="85" x2="{x2}" y2="85" marker-end="url(#teach-arrow-{index})"/>')
        out.append(f'<text class="teach-edge-label" x="{(x1+x2)/2}" y="40" text-anchor="middle">{_esc(label)}</text>')
    for i, text in enumerate(nodes):
        cls = ' class="teach-active"' if i in frame.get("active", []) else ""
        # 长标签分行，避免把安全转义后的标签挤到框外。
        label = str(text)
        lines = [label[j:j + 11] for j in range(0, len(label), 11)] or [""]
        y = 89 - (len(lines) - 1) * 11
        out.append(f'<g{cls}><rect x="{positions[i]}" y="55" width="190" height="65" rx="10"/>')
        for j, line in enumerate(lines):
            out.append(f'<text x="{positions[i]+95}" y="{y+j*22}" text-anchor="middle">{_esc(line)}</text>')
        out.append('</g>')
    return "".join(out) + '</svg>'


def render(teaching: dict) -> str:
    if not teaching:
        return ""
    out = ['<section class="step teach-intro" id="teaching">',
           '<div class="hint">先跟着学 · 文字 / 图解 / 分步演示 / 动手尝试</div>',
           '<h2>先把这节讲明白</h2>', f'<p>{_esc(teaching["lead"])}</p>',
           f'<p class="hint">{_esc(teaching["before"])}</p>',
           '<p class="hint">以下为 AI 绘制的原创示意；每幅图紧跟相应概念，完整推理可以展开阅读。</p>',
           '<nav class="teach-path" aria-label="本单元学习顺序">']
    for i, segment in enumerate(teaching["segments"], 1):
        out.append(f'<a href="#teach-segment-{i}">{i} · {_esc(segment["title"])}</a>')
    out += [('<a href="#teach-demo">看图解</a>' if teaching.get("walkthrough") else '')
            + '<a href="#teach-practice">跟着试</a><a href="#design-task">独立练习</a></nav>',
            '<div class="teach-tools"><button type="button" id="teach-speak">朗读讲解</button>',
            '<button type="button" id="teach-silence" hidden>停止朗读</button>',
            '<span class="hint" id="teach-voice-status" role="status">可选浏览器语音；文字始终可读。</span></div>',
            '<div id="teach-prose">']
    for i, segment in enumerate(teaching["segments"], 1):
        out.append(f'<article class="teach-segment" id="teach-segment-{i}"><h3>{i} · {_esc(segment["title"])}</h3>')
        if segment.get("diagram"):
            drawing = segment["diagram"]
            out += [f'<p class="teach-lead">{_esc(segment["lead"])}</p>',
                    '<figure class="teach-inline-figure">',
                    f'<figcaption><span class="tv-origin">原创示意</span>{_esc(drawing["title"])}</figcaption>',
                    '<div class="tv-canvas" tabindex="0" aria-label="示意图，小屏可左右滚动">',
                    topic_visuals.svg(drawing, f"teach-visual-{i}"),
                    f'</div><p>{_esc(drawing["caption"])}</p></figure>',
                    '<div class="teach-brief">']
            out.extend(f'<p>{_esc(p)}</p>' for p in segment["brief"])
            out += ['</div><div class="teach-example"><strong>举个例子</strong>',
                    f'<p>{_esc(segment["example"])}</p></div>',
                    '<details class="teach-details"><summary>展开：完整推理与适用条件</summary>']
            out.extend(f'<p>{_esc(part)}</p>' for p in segment["paragraphs"]
                       for part in topic_visuals.split_paragraph(p))
            out.append('</details>')
        else:
            out.extend(f'<p>{_esc(p)}</p>' for p in segment["paragraphs"])
        out.append('</article>')
    out.append('</div>')
    out += _walkthrough(teaching.get("walkthrough"))
    p = teaching["practice"]
    out += ['<section class="teach-segment" id="teach-practice">',
            '<h3>跟着试 · 看看不同选择会怎样</h3>', f'<p>{_esc(p["prompt"])}</p>',
            '<p class="hint">可以反复比较；这次尝试不计入掌握，也不保存为你的设计。</p>',
            '<div class="teach-choices">']
    for i, choice in enumerate(p["choices"]):
        out.append(f'<button type="button" data-teach-choice="{i}" aria-pressed="false" aria-controls="teach-feedback">{_esc(choice["text"])}</button>')
    out += ['</div><div class="teach-feedback" id="teach-feedback" role="status" aria-live="polite"></div>',
            '<noscript><p class="hint">交互需要 JavaScript；可以展开下方全部讲解继续学习。</p></noscript>',
            '<details class="teach-solution"><summary>展开全部选择的讲解（也可直接阅读）</summary><dl>']
    for i, choice in enumerate(p["choices"]):
        out.append(f'<dt>{_esc(choice["text"])}</dt><dd id="teach-explain-{i}">{_esc(choice["feedback"])}</dd>')
    out += ['</dl></details>', f'<p>{_esc(p["takeaway"])}</p></section>',
            '<details class="teach-sources"><summary>原始依据与示例说明</summary>',
            '<p class="hint">讲解、图解、练习由 AI 编写。下面标明概念依据与待核实内容；示意图不替代原始实验图或原始证据。</p><ul>']
    for source in teaching["sources"]:
        url = str(source["url"])
        title = _esc(source["title"])
        if _safe_link(url):
            title = f'<a href="{_esc(url)}" target="_blank" rel="noopener noreferrer">{title}</a>'
        out.append(f'<li>{title}：{_esc(source["scope"])}</li>')
    out += ['</ul></details><a class="teach-next" href="#design-task">讲解看完了，进入独立练习 →</a></section>']
    return "\n".join(out)


def _walkthrough(demo):
    if not demo:
        return []
    out = ['<section class="teach-segment" id="teach-demo">',
            f'<h3>看图解 · {_esc(demo["title"])}</h3>',
            '<p class="hint">AI 编写的假想示例；不是你的工程扫描结果。图与中文说明一起看。</p>',
            f'<p class="hint">{_esc(demo["legend"])}</p>',
            '<div class="teach-controls" id="teach-controls" hidden>',
            '<button type="button" data-teach-action="prev">上一步</button>',
            '<span id="teach-counter" role="status" aria-live="polite"></span>',
            '<button type="button" data-teach-action="next">下一步</button>',
            '<button type="button" data-teach-action="play">播放演示</button></div>',
            '<p class="hint" id="teach-fallback">下方按顺序列出完整图解；启用交互后可逐步切换。文字解释和图解无需模型。</p>']
    for i, frame in enumerate(demo["frames"]):
        out.append(f'<figure class="teach-frame"><figcaption><b>{_esc(frame["title"])}</b></figcaption>')
        out += [_diagram(frame, i), f'<p>{_esc(frame["text"])}</p></figure>']
    return out + ['</section>']


JS = """
(function(){
  var root = document.getElementById('teaching');
  if (!root) return;
  var frames = Array.prototype.slice.call(root.querySelectorAll('.teach-frame'));
  var controls = document.getElementById('teach-controls');
  var counter = document.getElementById('teach-counter');
  var play = root.querySelector('[data-teach-action="play"]');
  var prev = root.querySelector('[data-teach-action="prev"]');
  var next = root.querySelector('[data-teach-action="next"]');
  var position = 0, timer = null, speaking = false, chunks = [], chunkIndex = 0, speechRun = 0;
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function show(i){
    position = Math.max(0, Math.min(i, frames.length - 1));
    frames.forEach(function(frame, n){ frame.hidden = n !== position; });
    counter.textContent = (position + 1) + ' / ' + frames.length;
    prev.disabled = position === 0;
    next.disabled = position === frames.length - 1;
  }
  function stop(){
    if (timer !== null) window.clearInterval(timer);
    timer = null;
    if (play){ play.textContent = '播放演示'; play.setAttribute('aria-pressed', 'false'); }
  }
  if (frames.length){
    controls.hidden = false;
    document.getElementById('teach-fallback').textContent = '可手动切换图解；每一步都有完整文字说明。';
    show(0);
    prev.addEventListener('click', function(){ stop(); show(position - 1); });
    next.addEventListener('click', function(){ stop(); show(position + 1); });
    play.setAttribute('aria-pressed', 'false');
    if (reduced){
      play.disabled = true;
      play.textContent = '已按减少动态偏好停用播放';
    } else {
      play.addEventListener('click', function(){
        if (timer !== null){ stop(); return; }
        if (position === frames.length - 1) show(0);
        play.textContent = '停止演示';
        play.setAttribute('aria-pressed', 'true');
        timer = window.setInterval(function(){
          if (position < frames.length - 1) show(position + 1);
          if (position === frames.length - 1) stop();
        }, 6500);
      });
    }
  }
  var choices = Array.prototype.slice.call(root.querySelectorAll('[data-teach-choice]'));
  choices.forEach(function(button){
    button.addEventListener('click', function(){
      choices.forEach(function(other){ other.setAttribute('aria-pressed', String(other === button)); });
      var explanation = document.getElementById('teach-explain-' + button.getAttribute('data-teach-choice'));
      document.getElementById('teach-feedback').textContent = explanation ? explanation.textContent : '';
    });
  });
  var speak = document.getElementById('teach-speak');
  var silence = document.getElementById('teach-silence');
  var status = document.getElementById('teach-voice-status');
  var synth = window.speechSynthesis;
  function stopSpeech(){
    speaking = false;
    speechRun++;
    if (synth) synth.cancel();
    silence.hidden = true;
    speak.disabled = !synth || !window.SpeechSynthesisUtterance;
  }
  function readChunk(){
    if (!speaking) return;
    if (chunkIndex >= chunks.length){ stopSpeech(); status.textContent = '朗读结束，可以继续看图解。'; return; }
    var utterance = new window.SpeechSynthesisUtterance(chunks[chunkIndex++]);
    var run = speechRun;
    utterance.lang = 'zh-CN'; utterance.rate = 0.95;
    // 仅选设备本地中文声音，不把课程文字发给远程语音服务。
    var voices = synth.getVoices().filter(function(v){ return v.localService && /^zh/i.test(v.lang); });
    if (!voices.length){ stopSpeech(); status.textContent = '本机暂无可用中文语音，请阅读下方完整文字。'; return; }
    utterance.voice = voices[0];
    utterance.onend = function(){ if (speaking && run === speechRun) readChunk(); };
    utterance.onerror = function(){
      if (!speaking || run !== speechRun) return;
      stopSpeech(); status.textContent = '朗读未能完成，请继续阅读文字。';
    };
    synth.speak(utterance);
  }
  if (!synth || !window.SpeechSynthesisUtterance){
    speak.disabled = true;
    status.textContent = '当前浏览器不支持朗读，请阅读下方完整文字。';
  } else {
    speak.addEventListener('click', function(){
      stopSpeech();
      chunks = Array.prototype.slice.call(document.querySelectorAll('#teach-prose h3, #teach-prose p'))
        .filter(function(e){ var detail = e.closest && e.closest('details'); return !detail || detail.open; })
        .map(function(e){ return e.textContent; });
      chunkIndex = 0; speaking = true; speak.disabled = true; silence.hidden = false;
      status.textContent = '正在使用设备本地中文语音朗读。';
      readChunk();
    });
    silence.addEventListener('click', function(){ stopSpeech(); status.textContent = '已停止朗读。'; });
  }
  document.addEventListener('visibilitychange', function(){ if (document.hidden){ stop(); stopSpeech(); } });
  window.addEventListener('pagehide', function(){ stop(); stopSpeech(); });
})();
"""
