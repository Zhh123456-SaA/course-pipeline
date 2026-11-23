"""Retain the first attempt, with honest treatment of pre-upgrade answers."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_exercises import E
import coursepack
import pack_evidence


class EvidenceTests(unittest.TestCase):
    def test_legacy_and_assisted_attempts_are_distinct(self):
        q = {'id':'D1', 'type':'single_choice', 'options':[{'key':'A'}, {'key':'B'}],
             'stem':'选择一个选项', 'answer':['B'], 'explanation':'B 是参考答案。'}
        with tempfile.TemporaryDirectory() as lib, patch.dict(os.environ, COURSE_LIB=lib):
            base = Path(lib, '测试课', '.ledger')
            base.mkdir(parents=True)
            (base / 'coursepack.json').write_text(json.dumps({'diagnostic':{'items':[q]}}), encoding='utf-8')
            path = base / 'coursepack_answers.json'
            data = {'course':'测试课', 'qid':'D1'}
            def send(**values):
                return coursepack.answer(lib, dict(data, **values))
            send(action='hint')
            send(reply=['A'])
            send(reply=['B'])
            before = path.read_bytes()
            send(reply=['B'])
            self.assertEqual(path.read_bytes(), before)
            event = json.loads(before)['D1']
            self.assertEqual([e['kind'] for e in pack_evidence.events(event)], ['hint','assisted','correction'])
            self.assertEqual(pack_evidence.latest(event), ['B'])
            with self.assertRaises(ValueError):
                send(revision=0, reply=['A'])
            old = ['A']
            migrated = pack_evidence.record(old, 'answer', ['B'], True)
            self.assertEqual([e['kind'] for e in pack_evidence.events(migrated)], ['legacy','correction'])
            self.assertEqual(pack_evidence.latest(old), old)


if __name__ == '__main__':
    unittest.main()
