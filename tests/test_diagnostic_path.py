import os
from pathlib import Path
import tempfile
import json
import unittest
from unittest.mock import patch

from test_exercises import E
import coursepack as cp
import coursepack_ui as view
import diagnostic_path

TITLE = 'AIDD 05 训练和检验分子预测模型'


def diagnostic_fixture(lib):
    questions = []
    for n, prompt in enumerate(('预测连续的 logS，属于哪类任务？', '训练标签均值是多少？',
                                '拟合模型参数应该使用哪组？', '换数据表时哪列能当目标？'), 1):
        questions.append(dict(id='D'+str(n), type='single_choice', stem=prompt,
                              answer=['B'], options=[dict(key='A', text='选项甲'), dict(key='B', text='选项乙')],
                              explanation='用实测记录核对。'))
    units = [dict(id='U'+str(n), title=t, blocks=[], practice={}, source_ids=[])
             for n, t in enumerate(('训练均值', '训练与测试', '实战'), 1)]
    pack = dict(course=dict(title=TITLE, subject='AIDD'), units=units, path={'sequence':['U1','U2','U3']},
                diagnostic={'items': questions}, sources=[])
    p = Path(lib, TITLE, '.ledger', 'coursepack.json')
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(pack, ensure_ascii=False), encoding='utf-8')
    return pack


class DiagnosticTests(unittest.TestCase):
    def test_diagnostic_changes_the_recommended_lesson_and_content(self):
        with tempfile.TemporaryDirectory() as lib, patch.dict(os.environ, COURSE_LIB=lib):
            p = diagnostic_fixture(lib)
            wrong = {'D3':['A']}
            right = {q['id']:{'events':[{'kind':'first','text':['B'],'correct':True}]}
                     for q in p['diagnostic']['items']}
            self.assertIn(cp.url(TITLE, 'U2'), diagnostic_path.render(p, wrong))
            self.assertIn(cp.url(TITLE, 'U3'), diagnostic_path.render(p, right))
            self.assertNotEqual(diagnostic_path.render(p, wrong, 'U2'),
                                diagnostic_path.render(p, right, 'U2'))
            before = view.render(lib, TITLE, 'U2')
            cp.answer(lib, {'course':TITLE, 'qid':'D3', 'reply':['A']})
            self.assertNotEqual(before, view.render(lib, TITLE, 'U2'))
            for u in p['units']:
                self.assertIn(cp.url(TITLE, u['id']), view.render(lib, TITLE))


if __name__ == '__main__':
    unittest.main()
