from html import escape

import coursepack
import pack_evidence


TITLE = 'AIDD 05 训练和检验分子预测模型'
LESSONS = {
    'D1': ('U1', '识别回归任务', 'logS 可以取 −2.3、−1.7 等连续数值。预测具体的 logS 是回归。把同一批分子按一个阈值分成两类，再预测类别，就成了分类。', '如果目标改成预测分子的具体熔点，这是什么任务？为什么？'),
    'D2': ('U1', '计算训练均值', '训练集中三个分子的 logS 为 −2、−4、−3。把三个值相加得 −9，再除以 3，均值为 −3。用均值作为基线时，对每个新分子都预测 −3。', '如果训练标签是 −1、−2、−6，而检验标签是 −8，均值基线对检验分子预测多少？'),
    'D3': ('U2', '先划分，再拟合', '把分子 A、B、C 分给训练集，D 分给验证集，E 留作最终测试。训练标签为 −2、−4、−3 时，均值模型对 D 预测 −3。用 D 的误差比较备选模型，选定后才用 E 估计泛化误差。', '有 10 个分子，6 个用于训练，2 个用于验证，2 个留作测试。计算基线均值时用哪些标签？什么时候读取测试标签？'),
    'D4': ('U1', '区分特征和标签', '一条记录包含分子量 180、氢键供体数 2 和实测 logS −2.6。训练模型预测 logS 时，前两列可作为输入特征，实测 logS 是预测目标，也就是标签。', '如果改为预测熔点，新表中哪一列是标签？'),
}
SPLIT = ('U2', '练习划分数据', '你已掌握训练均值。用训练组的标签算出均值，并给留出的每个分子生成预测，再用留出组的实测值评估误差。', '事先选好的检验组有一个异常值。计算均值基线时，这个值应参与哪一步？')
EXPERIMENT = ('U3', '挑战：在同一检验集上对比模型', '固定一次划分，在同一训练集上拟合均值基线和一个回归模型。用同一检验集计算两者的平均绝对误差，并记录各自误差最大的分子。', '如果回归模型平均误差更小，但对某个分子的误差更大，你会怎样报告两项结果？')
START = ('U1', '从均值基线开始', '用训练标签的算术平均值建立一个常数预测，再用它作为后续回归模型的参照。', '训练标签为 −2 和 −4 时，你会为一个新分子预测哪个值？')


def render(pack, saved, uid='') -> str:
    if not isinstance(pack, dict):
        return ''
    course = pack.get('course')
    if not isinstance(course, dict) or TITLE not in (course.get('title'), course.get('name')):
        return ''
    diagnostic = pack.get('diagnostic')
    items = diagnostic.get('items') if isinstance(diagnostic, dict) else None
    answers = saved if isinstance(saved, dict) else {}
    results = {}
    if isinstance(items, (list, tuple)):
        for question in items:
            if not isinstance(question, dict):
                continue
            qid = question.get('id')
            if not isinstance(qid, str) or qid not in LESSONS:
                continue
            record = answers.get(qid)
            # Old flat records contain only the latest answer. Use those to suggest
            # a topic, and reserve advancement to the experiment for fresh evidence.
            first = next((r for r in pack_evidence.events(record)
                          if r['kind'] in ('first', 'legacy', 'assisted')), {})
            reply = first.get('text')
            if not isinstance(reply, list) or not all(isinstance(value, str) for value in reply):
                continue
            if not any(value.strip() for value in reply):
                continue
            try:
                result = coursepack.grade(question, reply)
            except (KeyError, TypeError, ValueError, IndexError, AttributeError):
                continue
            if isinstance(result, dict):
                verdict = result.get('correct')
                results[qid] = None if verdict and first['kind'] != 'first' else verdict

    if not results:
        return ''

    review = [LESSONS[qid] for qid in ('D3', 'D2', 'D1', 'D4') if results.get(qid) is False]
    if review:
        recommended = review[0][0]
        lessons = review
    else:
        if all(results.get(qid) is True for qid in LESSONS):
            lesson = EXPERIMENT
        elif results.get('D2') is True and results.get('D3') is not True:
            lesson = SPLIT
        else:
            lesson = START
        recommended = lesson[0]
        lessons = [lesson]

    if uid and uid != recommended:
        return ''
    unit_label = next((u['title'] for u in pack.get('units', []) if u.get('id') == recommended), None)
    if not unit_label:
        return ''
    content = ''.join(
        f'<div><h3>{heading}</h3><p>{example}</p><p><strong>迁移练习</strong> {question}</p></div>'
        for unit, heading, example, question in lessons if uid == unit
    )
    entry = escape(coursepack.url(TITLE, recommended), quote=True)
    return (
        '<section class="pack-section diagnostic-guide" aria-label="诊断建议"><h2>建议起点</h2>'
        f'<p>{escape(lessons[0][1])}。根据课前作答，先学'
        f'<a href="{entry}">{escape(unit_label)}</a>。</p>{content}</section>'
    )
