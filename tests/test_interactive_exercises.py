import copy
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path
from unittest.mock import patch
import re

from test_exercises import E, fixture
import drill


class InteractiveExercises(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = tmp.name
        env = patch.dict(os.environ, COURSE_LIB=self.lib)
        env.start()
        self.addCleanup(env.stop)
        self.course, self.stem, self.pack = fixture(self.lib)
        self.pack['items'].append(dict(self.pack['items'][0], id='multi', kind='多选题',
            question='选出符合条件的选项。\nA. 第一项\nB. 第二项\nC. 第三项', answer='选AC。', reference='AC'))
        E.import_pack(self.lib, self.course, self.pack)
        self.path = Path(self.lib, self.course, '.ledger', 'drill.json')

    def page(self, qid=''):
        return E.render_page(self.lib, self.course, self.stem, focus=qid)

    def submit(self, qid, text):
        revision = unescape(re.search(r'data-revision="([^"]+)"', self.page(qid))[1])
        return dict(course=self.course, stem=self.stem, qid=qid, surface='sheet',
                    action='answer', revision=revision, text=text)

    def test_all_types_inline_read_only_until_submit(self):
        page = self.page()
        self.assertEqual(page.count('class="sheet-form"'), 3)
        self.assertIn('type="checkbox"', page)
        self.assertIn('textarea', self.page('2-5-1'))
        self.assertEqual(self.page(), page)
        self.assertFalse(self.path.exists())
        self.assertIn('type="checkbox"', drill.render(self.lib, dict(course=self.course, stem=self.stem, qid='multi')))

    def test_independent_rows_retry_history_and_restart(self):
        left = self.submit('multi', 'CA')
        right = self.submit('2-5-1', '我自己的推导 <x>')
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda p: drill.act(self.lib, p), [left, right]))
        self.assertTrue(all(r['ok'] for r in results))
        before = self.path.read_bytes()
        self.assertTrue(drill.act(self.lib, left)['ok'])
        self.assertEqual(before, self.path.read_bytes())
        self.assertFalse(drill.act(self.lib, dict(left, text='B'))['ok'])
        self.assertTrue(drill.act(self.lib, self.submit('multi', 'A'))['ok'])
        rows = drill.progress(self.lib, self.course, self.stem, self.pack)['records']
        self.assertEqual([(e['kind'], e['text'], e['correct']) for e in rows['multi']['events']],
                         [('first', 'AC', True), ('correction', 'A', False)])
        self.assertIsNone(rows['2-5-1']['events'][0]['correct'])
        self.assertIn('我自己的推导 &lt;x&gt;', self.page('2-5-1'))
        self.assertIn('首次作答', self.page('multi'))
        self.assertIn('订正', drill.render(self.lib, dict(course=self.course, stem=self.stem, qid='multi')))

    def test_reveal_then_answer_and_stale_edition(self):
        first = self.submit('multi', 'AC')
        preview = dict(first, action='preview', version=E.pack_version(self.pack), text='')
        self.assertTrue(drill.act(self.lib, preview)['ok'])
        self.assertFalse(drill.act(self.lib, first)['ok'])
        self.assertTrue(drill.act(self.lib, self.submit('multi', 'AC'))['ok'])
        row = drill.progress(self.lib, self.course, self.stem, self.pack)['records']['multi']
        self.assertEqual([e['kind'] for e in row['events']], ['reveal', 'correction'])
        pending = self.submit('2-5-1', '上一个版本的答案')
        new_pack = copy.deepcopy(self.pack)
        new_pack['items'][-1]['answer'] = '选A。'
        E.publish_revision(self.lib, self.course, self.stem, new_pack, E.pack_version(self.pack))
        self.assertFalse(drill.act(self.lib, pending)['ok'])

    def test_grade_only_when_keys_agree_and_choices_are_unambiguous(self):
        obj = self.pack['items'][-1]
        self.assertIsNone(drill._correct(dict(obj, reference='BC'), 'AC'))
        self.assertIsNone(drill._correct(dict(obj, reference='A或C', answer=''), 'A'))
        single = dict(obj, kind='单项选择题', answer='【答案】C', reference='C')
        self.assertTrue(drill._correct(single, 'C'))
        self.assertFalse(drill._correct(single, 'A'))
        self.assertIsNone(drill._correct(dict(single, answer='选A，另见解析。'), 'C'))
        self.assertTrue(drill._correct(dict(single, question='成分？A. DNA、RNAB. 脂质C. 胶原'), 'C'))
        self.assertTrue(drill._correct(dict(single, question='生物？\nA. 酵母\nB. 线虫（\nC. elegans）\nC. 植物'), 'C'))


if __name__ == '__main__':
    unittest.main()
