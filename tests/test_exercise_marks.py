from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from test_exercises import fixture
import exercises
import exercise_marks as marks


class ExerciseMarksTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = tmp.name
        self.course, self.stem, pack = fixture(self.lib)
        exercises.import_pack(self.lib, self.course, pack)
        self.path = Path(self.lib) / self.course / '.ledger' / 'exercise_marks.json'

    def save(self, qid, mark):
        return marks.save(self.lib, self.course, self.stem, qid, mark)

    def test_retry_switch_and_undo(self):
        self.assertEqual(marks.load(self.lib, self.course, self.stem), {})
        self.save('1-1-1', '')
        self.assertFalse(self.path.exists())
        self.save('1-1-1', 'passed')
        first = self.path.stat().st_mtime_ns
        self.save('1-1-1', 'passed')
        self.assertEqual(self.path.stat().st_mtime_ns, first)
        self.save('1-1-1', 'unfamiliar')
        self.assertEqual(marks.load(self.lib, self.course, self.stem), {'1-1-1': 'unfamiliar'})
        self.assertEqual(marks.load(self.lib, self.course, '其他课件'), {})
        self.save('1-1-1', '')
        self.assertEqual(marks.load(self.lib, self.course, self.stem), {})

    def test_concurrent_marks(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(self.save, ['1-1-1','2-5-1'], ['passed','unfamiliar']))
        self.assertEqual(marks.load(self.lib, self.course, self.stem),
                         {'1-1-1': 'passed', '2-5-1': 'unfamiliar'})

    def test_bad_requests_and_damaged_records(self):
        for qid, value in [('missing','passed'), ('1-1-1',None), ('1-1-1','wrong')]:
            with self.subTest(qid=qid,value=value), self.assertRaises(ValueError):
                self.save(qid, value)
        self.assertFalse(self.path.exists())
        self.path.write_text('{"version":1,"sets":[]}', encoding='utf8')
        with self.assertRaises(ValueError):
            self.save('1-1-1', 'passed')
        self.assertEqual(self.path.read_text('utf8'), '{"version":1,"sets":[]}')

if __name__=='__main__':
    unittest.main(verbosity=2)
