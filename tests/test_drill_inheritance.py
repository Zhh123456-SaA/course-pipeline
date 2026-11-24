import unittest
from copy import deepcopy
from unittest.mock import patch

from test_exercises import PROJ
import drill_inheritance
from drill_inheritance import inherit


def item(qid, question='Prompt\nA. One\nB. Two', answer='A', reference='', kind='choice'):
    return dict(id=qid, question=question, answer=answer, reference=reference, kind=kind)


def pack(*items, title='Original'):
    return dict(items=list(items), title=title)


def grade(question, text):
    if question['kind'] != 'choice' or text not in ('A', 'B'):
        return None
    keys = {value.split()[0] for value in (question['answer'], question['reference']) if value.strip()}
    keys &= {'A', 'B'}
    return text in keys if len(keys) == 1 else None


def event(kind, text, correct=None, **extra):
    return dict(kind=kind, text=text, correct=correct, at='2026-01-01T00:00:00', **extra)


class InheritanceTests(unittest.TestCase):
    def test_renumber_key_changes_accumulate_without_rewriting_events(self):
        old = pack(item('1'))
        middle = pack(item('2', answer='B'))
        new = pack(item('3'))
        events = [event('first', 'A', True), event('hint', ''), event('correction', 'B', False)]
        state = {'cursor': '1', 'revision': 7, 'records': {'1': {
            'events': events, 'history': [{'saved': ['evidence']}],
            'last_submission': {'token': 'old'}, 'receipt': 'old',
        }}}
        inputs = deepcopy((old, middle, new, state))
        inherited = inherit(old, middle, state, grade)
        self.assertEqual(inherited, inherit(old, middle, state, grade))
        final = inherit(middle, new, inherited, grade)
        self.assertEqual(final, inherit(middle, new, inherited, grade))
        self.assertEqual(final['cursor'], '3')
        self.assertEqual(final['revision'], 7)
        self.assertTrue(final['finished'])
        record = final['records']['3']
        self.assertEqual(record['events'], events)
        self.assertEqual([row['new_answer'] for row in record['grade_history']], ['B', 'A'])
        self.assertEqual(record['grade_history'][0]['comparisons'], [
            dict(text='A', old_correct=True, new_correct=False),
            dict(text='B', old_correct=False, new_correct=True),
        ])
        self.assertNotIn('last_submission', record)
        self.assertNotIn('receipt', record)
        record['events'][0]['correct'] = None
        record['history'][0]['saved'].clear()
        record['grade_history'][0]['comparisons'].clear()
        self.assertTrue(inherited['records']['2']['events'][0]['correct'])
        self.assertTrue(inherited['records']['2']['grade_history'][0]['comparisons'])
        self.assertEqual((old, middle, new, state), inputs)

    def test_explanation_change_and_legacy_reference_key(self):
        old = pack(item('1', answer='', reference='A explanation'))
        state = {'records': {'1': {'events': [event('first', 'A', True)]}}}
        revised = pack(item('1', reference='A revised'))
        self.assertNotIn('grade_history', inherit(old, revised, state, grade)['records']['1'])
        changed = pack(item('1', answer='', reference='B explanation'))
        result = inherit(old, changed, state, grade)['records']['1']['grade_history'][0]
        self.assertFalse(result['comparisons'][0]['new_correct'])
        conflict = pack(item('1', reference='B explanation'))
        result = inherit(old, conflict, state, grade)['records']['1']['grade_history'][0]
        self.assertIsNone(result['comparisons'][0]['new_correct'])

    def test_free_text_reference_comparison_is_ambiguous(self):
        old = pack(item('1', kind='written', reference='Old explanation'))
        new = pack(item('1', kind='written', reference='New explanation'))
        state = {'records': {'1': {'events': [event('first', 'My explanation')]}}}
        result = inherit(old, new, state, grade)['records']['1']['grade_history'][0]
        self.assertEqual(result['comparisons'], [dict(text='My explanation', old_correct=None, new_correct=None)])

    def test_reused_id_and_duplicate_text_do_not_receive_other_records(self):
        old = pack(item('1', 'Old prompt'), item('2', 'Duplicate'), item('3', 'Duplicate'))
        new = pack(item('1', 'New prompt'), item('4', 'Duplicate'), item('3', ' Duplicate '))
        state = {'cursor': '1', 'records': {
            qid: {'events': [event('first', qid, True)]} for qid in ('1', '2', '3')
        }}
        inherited = inherit(old, new, state, grade)
        self.assertEqual(set(inherited['records']), {'3'})
        self.assertEqual(inherited['records']['3']['events'][0]['text'], '3')
        self.assertEqual(inherited['cursor'], '1')
        self.assertFalse(inherited['finished'])

    def test_reorder_and_stranded_cursor(self):
        first, second, removed = item('1', 'First'), item('2', 'Second'), item('3', 'Removed')
        old, new = pack(first, second, removed), pack(second, first)
        state = {'cursor': '1', 'records': {'2': {'events': [event('first', 'A', False)]}}}
        self.assertEqual(inherit(old, new, state, grade)['cursor'], '1')
        state.update(cursor='3', finished=True)
        self.assertEqual(inherit(old, new, state, grade)['cursor'], '1')
        self.assertFalse(inherit(old, new, state, grade)['finished'])
        self.assertTrue(inherit(old, pack(second), state, grade)['finished'])

    def test_only_compatible_retests_survive(self):
        questions = [item(name, name) for name in ('frap', 'plain', 'changed', 'legacy')]
        old, new = pack(*questions), pack(*reversed(questions), title='Renamed')
        state = {'records': {}, 'retests': {
            name: {'events': [event('first', 'A', True, variant_id='delayed:' + name)],
                   'last_submission': {'token': name}}
            for name in ('frap', 'plain', 'changed', 'legacy')
        }}
        del state['retests']['legacy']['events'][0]['variant_id']

        def variant(course, snapshot, origin, today):
            result = item('delayed:' + origin, origin)
            if origin == 'frap':
                result['curve'] = {'times': [0, 2], 'series': {'A': [20, 30]}}
            if origin == 'changed' and course['title'] == 'Renamed':
                result['answer'] = 'B'
            return result

        with patch.object(drill_inheritance.delayed_drill, 'variant', side_effect=variant):
            inherited = inherit(old, new, state, grade)
            self.assertEqual(inherited, inherit(old, new, state, grade))
        self.assertEqual(set(inherited['retests']), {'frap', 'plain'})
        self.assertNotIn('last_submission', inherited['retests']['frap'])
        inherited['retests']['frap']['events'].clear()
        self.assertEqual(len(state['retests']['frap']['events']), 1)


if __name__ == '__main__':
    unittest.main()
