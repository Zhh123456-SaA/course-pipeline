import os
import re
import tempfile
import unittest
from html import unescape
from pathlib import Path
from unittest.mock import patch

from test_exercises import E, fixture
import drill


class DrillTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = tmp.name
        env = patch.dict(os.environ, COURSE_LIB=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.course, self.stem, self.pack = fixture(self.lib)
        E.import_pack(self.lib, self.course, self.pack)
        self.ids = [q['id'] for q in self.pack['items']]

    def page(self, **kw):
        return drill.render(self.lib, dict(course=self.course, stem=self.stem, **kw))

    def payload(self, action, text='', qid=None):
        qid = qid or self.ids[0]
        html = self.page(qid=qid)
        rev = unescape(re.search(r'name="revision" value="([^"]+)"',html)[1])
        return dict(course=self.course, stem=self.stem, qid=qid, action=action, text=text, revision=rev)

    def test_form_uses_real_items_and_persists_first_answer_across_retries(self):
        self.assertIn('第三章 配套习题', drill.render(self.lib, {}))
        html = self.page()
        self.assertIn('name="choice"', html)
        self.assertNotIn(self.pack['items'][0]['answer'], html)
        self.assertIn('#p3', html)
        first = self.payload('answer','B')
        self.assertTrue(drill.act(self.lib,first)['ok'])
        path = Path(self.lib, self.course, '.ledger','drill.json')
        before = path.read_bytes()
        self.assertTrue(drill.act(self.lib,first)['ok'])
        self.assertEqual(before, path.read_bytes())
        self.assertFalse(drill.act(self.lib,dict(first,text='A'))['ok'])
        drill.act(self.lib,self.payload('answer','A'))
        events = drill.progress(self.lib,self.course,self.stem,self.pack)['records'][self.ids[0]]['events']
        self.assertEqual([(e['kind'],e['correct']) for e in events], [('first',True),('correction',False)])
        drill.act(self.lib,self.payload('next'))
        self.assertIn('解释协同转运。', self.page())

    def test_starting_at_last_item_returns_to_unvisited_questions(self):
        last = self.ids[-1]
        drill.act(self.lib, self.payload('reveal', qid=last))
        self.assertIn('继续未做题', self.page(qid=last))
        drill.act(self.lib, self.payload('next', qid=last))
        self.assertEqual(drill.progress(self.lib,self.course,self.stem,self.pack)['cursor'], self.ids[0])
        self.assertIn('name="choice"', self.page())

    def test_preview_of_worked_solution_is_recorded_once_and_keeps_current_position(self):
        qid = self.ids[-1]
        payload = dict(course=self.course, stem=self.stem, qid=qid, action='preview',
                       version=E.pack_version(self.pack))
        with self.assertRaises(ValueError):
            drill.act(self.lib, dict(payload, version='old'))
        for _ in range(2):
            self.assertTrue(drill.act(self.lib, payload)['ok'])
        state = drill.progress(self.lib,self.course,self.stem,self.pack)
        self.assertEqual(state['cursor'], self.ids[0])
        self.assertEqual([e['kind'] for e in state['records'][qid]['events']], ['reveal'])
        drill.act(self.lib, self.payload('answer','梯度',qid=qid))
        self.assertIn('订正', self.page(qid=qid))

    def test_hints_and_reveal_do_not_count_as_independent_answers(self):
        drill.act(self.lib,self.payload('hint'))
        drill.act(self.lib,self.payload('answer','B'))
        qid = self.ids[1]
        drill.act(self.lib,self.payload('reveal',qid=qid))
        drill.act(self.lib,self.payload('answer','梯度',qid=qid))
        rows = drill.progress(self.lib,self.course,self.stem,self.pack)['records']
        self.assertEqual([e['kind'] for e in rows[self.ids[0]]['events']], ['hint','assisted'])
        self.assertEqual([e['kind'] for e in rows[qid]['events']], ['reveal','correction'])
        self.assertIsNone(rows[qid]['events'][-1]['correct'])
        with self.assertRaises(ValueError):
            drill.render(self.lib,dict(course='../other',stem=self.stem))


if __name__ == '__main__':
    unittest.main()
