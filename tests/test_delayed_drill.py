"""Deterministic due dates, concept matching and source question identity."""
from datetime import date
import unittest

from test_exercises import E
import delayed_drill


def frap_pack():
    return {'items': [dict(id='f1', question='FRAP 实验中为什么会有荧光恢复？',
                           answer='邻近分子侧向扩散。', reference='侧向扩散',
                           pages=[45], section='膜结构', kind='简答题', number=1)]}


class DelayedTests(unittest.TestCase):
    def test_transfer_has_its_own_identity_and_due_date(self):
        pack = frap_pack()
        state = {'records': {'f1': {'events': [{'kind': 'first', 'at': '2026-11-01T23:30:00',
                                                'text': '分子扩散'}]}}, 'retests': {}}
        with self.assertRaises(ValueError):
            delayed_drill.variant(pack, state, 'f1', today=date(2026, 11, 2))
        item = delayed_drill.variant(pack, state, 'f1', today=date(2026, 11, 3))
        self.assertNotEqual(item['id'], 'f1')
        self.assertNotEqual(item['question'], pack['items'][0]['question'])
        self.assertTrue(item['answer'])
        html = delayed_drill.menu('生物', '细胞膜', pack, state, today=date(2026, 11, 3))
        self.assertIn('origin=f1', html)
        self.assertEqual(item, delayed_drill.variant(pack, state, 'f1', today=date(2026, 11, 4)))

    def test_merely_reading_does_not_create_a_due_test(self):
        for kind in ('hint', 'reveal'):
            state = {'records': {'f1': {'events': [{'kind': kind, 'at': '2026-11-01T12:00:00'}]}},
                     'retests': {}}
            with self.assertRaises(ValueError):
                delayed_drill.variant(frap_pack(), state, 'f1', today=date(2026, 12, 1))

    def test_graded_variant_stays_pinned_but_is_not_reused_for_another_origin(self):
        items = [dict(id=qid, question='胆固醇' + end, pages=[3], answer='参考答案')
                 for qid, end in zip('abcd', ['有什么作用？', '位于哪里？', '如何影响流动性？', '如何影响通透性？'])]
        event = dict(kind='first', at='2026-11-01T08:00:00', text='已作答')
        state = {'records': {qid: {'events': [event]} for qid in 'ab'}, 'retests': {}}
        pack, today = {'items': items}, date(2026, 11, 3)
        first = delayed_drill.variant(pack, state, 'a', today)
        self.assertEqual(first['question'], items[2]['question'])
        state['retests']['a'] = {'events': [dict(event, variant_id=first['id'])]}
        self.assertEqual(first, delayed_drill.variant(pack, state, 'a', today))
        self.assertEqual(delayed_drill.variant(pack, state, 'b', today)['question'], items[3]['question'])
        state['records']['d'] = {'events': [event]}
        with self.assertRaisesRegex(ValueError, '暂无'):
            delayed_drill.variant(pack, state, 'b', today)


if __name__ == '__main__':
    unittest.main()
