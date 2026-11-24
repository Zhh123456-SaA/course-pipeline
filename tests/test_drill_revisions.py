import copy
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from test_exercises import E, fixture
import drill


class Revisions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = tmp.name
        env = patch.dict(os.environ, COURSE_LIB=self.lib)
        env.start()
        self.addCleanup(env.stop)
        self.course, self.stem, self.pack = fixture(self.lib)
        E.import_pack(self.lib, self.course, self.pack)
        self.pack_path = Path(E._path(self.lib, self.course))
        self.states = Path(self.lib, self.course, '.ledger', 'drill.json')
        self.ids = [q['id'] for q in self.pack['items']]
        self.old_key = E.pack_version(self.pack)

    def state(self, pack):
        return drill.progress(self.lib, self.course, self.stem, pack)

    def publish(self, pack, expected):
        return E.publish_revision(self.lib, self.course, self.stem, pack, expected)

    def test_legacy_history_survives_multiple_editions_and_stale_submissions(self):
        original_event = dict(kind='first', text='B', correct=True, at='2026-11-21T12:00:00')
        self.states.write_text(json.dumps({self.old_key: dict(records={self.ids[0]: {'events':[original_event]}},
                                retests={}, revision=1, cursor=self.ids[1], finished=False)}), encoding='utf-8')
        before = self.states.read_bytes()
        changed = copy.deepcopy(self.pack)
        q = changed['items'][0]
        q.update(id='renumbered', answer='选A。已核对。', reference='A')
        edition = self.publish(changed, self.old_key)['edition']
        durable = self.pack_path.read_bytes()
        self.assertFalse(self.publish(changed, self.old_key)['changed'])
        self.assertEqual(self.pack_path.read_bytes(), durable)
        params = dict(course=self.course, stem=self.stem)
        html = drill.render(self.lib, dict(params, qid=q['id']))
        self.assertIn('判分依据已修订', html)
        self.assertIn('旧版 正确 · 新版 有误', html)
        self.assertEqual(self.states.read_bytes(), before)
        self.assertEqual(self.state(changed)['records'][q['id']]['events'], [original_event])
        self.assertIn('旧版', html)
        with self.assertRaises(ValueError):
            self.publish(self.pack, self.old_key)
        next_pack = copy.deepcopy(changed)
        next_pack['items'][1]['question'] = '另一道不同的问题'
        self.publish(next_pack, edition)
        self.assertEqual(self.state(next_pack)['records'][q['id']]['events'], [original_event])
        self.assertIn('首次作答', drill.render(self.lib, dict(params, versions='1')))
        self.assertEqual(self.states.read_bytes(), before)
        # Returning to identical content still starts a distinct edition with the latest evidence.
        latest_key = self.state(next_pack)['edition']
        reverted_key = self.publish(self.pack, latest_key)['edition']
        self.assertNotEqual(self.old_key, reverted_key)
        self.assertFalse(drill.act(self.lib, dict(params, qid=self.ids[0], action='answer', text='B',
            revision=json.dumps([self.old_key, self.ids[0], '', self.ids[0], 1], separators=(',', ':'))))['ok'])
        self.assertEqual(self.states.read_bytes(), before)

    def test_concurrent_explicit_updates_and_failed_validation(self):
        original = self.pack_path.read_bytes()
        with self.assertRaises(ValueError):
            self.publish(dict(self.pack, stem='其他'), self.old_key)
        self.assertEqual(self.pack_path.read_bytes(), original)
        choices = [dict(self.pack, title=title) for title in ('修订甲', '修订乙')]
        def submit(pack):
            try:
                return self.publish(pack, self.old_key)['changed']
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=2) as ex:
            self.assertEqual(sorted(ex.map(submit, choices)), [False, True])
        self.assertEqual(len(E.prior_packs(self.lib, self.course, self.stem)), 1)
        self.assertFalse(self.states.exists())


if __name__ == '__main__':
    unittest.main()
