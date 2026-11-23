"""Homepage concept results on an isolated course, including image-only slides."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_exercises import fixture
import concept_search
import exercises


class ConceptSearchTests(unittest.TestCase):
    def test_query_aliases_return_pages_questions_and_personal_thread(self):
        with tempfile.TemporaryDirectory() as lib, patch.dict(os.environ, COURSE_LIB=lib):
            course, stem, pack = fixture(lib)
            pack['items'][0].update(question='FRAP 检测什么？', answer='膜内的侧向扩散。')
            exercises.import_pack(lib, course, pack)
            led = Path(lib, course, '.ledger')
            lesson = f'{course}:{stem}:{stem}:survey'
            (led / 'study.json').write_text(json.dumps({'version': 1, 'lessons': {
                lesson: {'ladder': [{'tid': 'mark1', 'p': 2, 'q': 'FRAP 为什么会恢复？',
                                    'a': '侧向扩散', 'at': '2026-11-01T09:30:00'}]}}}), encoding='utf-8')
            pagefile = led / 'pages' / (stem + '.json')
            pages = json.loads(pagefile.read_text(encoding='utf-8'))
            pages['pages'][1]['text'] = 'FRAP <script>unsafe()</script>'
            pagefile.write_text(json.dumps(pages), encoding='utf-8')
            before = {p: p.read_bytes() for p in led.rglob('*.json')}
            for query in ['frap', '荧光漂白恢复']:
                result = concept_search.render(lib, query)
                for fragment in ['#p2', '#p3', 'focus=1-1-1', 'thread=mark1']:
                    self.assertIn(fragment, result)
                self.assertNotIn('<script>unsafe()', result)
                self.assertEqual(result, concept_search.render(lib, query))
            self.assertEqual(concept_search.render(lib, '完全无匹配的ABC'), '')
            self.assertEqual(before, {p: p.read_bytes() for p in led.rglob('*.json')})


if __name__ == '__main__':
    unittest.main()
