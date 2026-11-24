from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from test_exercises import E, fixture
import chapter_materials as materials
import chapter_evidence
import handouts_ui
import ledger
import serve
import selfstudy
import study
import workbench


def add_lecture(lib, template, stem, digest, page_count=3):
    root = Path(lib, materials.SUBJECT, '.ledger')
    path = root / 'source.json'
    manifest = ledger.load_json(path)
    record = dict(manifest['sources'][template], file=stem + '.pdf', sha256=digest,
                  group=materials.COURSE, page_count=page_count)
    manifest['sources'][stem] = record
    ledger.atomic_write_json(str(path), manifest)
    data = ledger.load_json(root / 'pages' / (template + '.json'))
    data['pages'] = [dict(data['pages'][0], no=i) for i in range(1, page_count + 1)]
    ledger.atomic_write_json(str(root / 'pages' / (stem + '.json')), data)


def chapter_fixture(lib):
    _, template, _ = fixture(lib)
    add_lecture(lib, template, materials.UPPER, chapter_evidence.LECTURE_SHA, 70)
    add_lecture(lib, template, materials.LOWER, 'd' * 64)
    for key, (folder, filename, mime) in materials._FILES.items():
        path = Path(lib, materials.SUBJECT, folder, filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        if mime == 'application/pdf':
            path.write_bytes(b'%PDF-1.4')
        else:
            path.write_text('<h3 id="bank10">本章完整原题</h3>', encoding='utf-8')
    return template


class ChapterMaterialsTests(unittest.TestCase):
    def test_existing_material_links_in_both_lecture_details(self):
        with tempfile.TemporaryDirectory() as lib:
            chapter_fixture(lib)
            base = Path(lib, materials.SUBJECT, '复习讲义', materials.COURSE)
            edition = base / '版本' / ('a' * 24)
            edition.mkdir(parents=True)
            for filename in handouts_ui.FILES:
                (edition / filename).touch()
            ledger.atomic_write_json(str(base / 'current.json'), {'edition': edition.name})
            paths = tuple(Path(lib).rglob('*.json'))
            before = {path: path.read_bytes() for path in paths}
            for stem in (materials.UPPER, materials.LOWER):
                stats = workbench.course_stats(lib, materials.SUBJECT)
                html = workbench.render_courseware(stats, materials.COURSE, stem)
                self.assertEqual(html, workbench.render_courseware(stats, materials.COURSE, stem))
                for value in ('阅读课件', '初学图解（上）', '第 10 章重写版（上）', '77 道原题',
                              '全课程的错题与提问汇总', '#bank10'):
                    self.assertIn(value, html)
                self.assertIn('老师课件（下）' if stem == materials.UPPER else '老师课件（上）', html)
            self.assertEqual(before, {path: path.read_bytes() for path in paths})

    def test_allowlisted_files_and_streaming(self):
        with tempfile.TemporaryDirectory() as lib:
            chapter_fixture(lib)
            with serve.make_server(lib, port=0) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                origin = f'http://127.0.0.1:{server.server_port}'
                try:
                    with urlopen(Request(origin + materials.file_url('cell-cycle-illustrated'),
                                         headers={'Range': 'bytes=0-4'})) as response:
                        self.assertEqual((response.status, response.read()), (206, b'%PDF-'))
                    with urlopen(origin + materials.file_url('cell-cycle-questions')) as response:
                        self.assertIn('sandbox allow-scripts', response.headers['Content-Security-Policy'])
                        self.assertIn(b'bank10', response.read())
                    with self.assertRaises(HTTPError) as missing:
                        urlopen(origin + materials.file_url('../source.json'))
                    self.assertEqual(missing.exception.code, 404)
                finally:
                    server.shutdown()
                    thread.join(3)

    def test_evidence_is_linked_to_the_reviewed_lecture_version(self):
        with tempfile.TemporaryDirectory() as lib:
            template = chapter_fixture(lib)
            stats = workbench.course_stats(lib, materials.SUBJECT)
            html = workbench.render_courseware(stats, materials.COURSE, materials.UPPER)
            self.assertIn('#p35">课件第 35 页', html)
            self.assertIn('10.3 The M Checkpoint', html)
            self.assertIn('AI 推断', html)
            add_lecture(lib, template, materials.UPPER, 'e' * 64, 70)
            changed = workbench.course_stats(lib, materials.SUBJECT)
            self.assertNotIn('chapter-evidence', workbench.render_courseware(changed, materials.COURSE, materials.UPPER))

    def test_answer_material_is_replayed_and_bound_to_its_version(self):
        with tempfile.TemporaryDirectory() as lib:
            template = chapter_fixture(lib)
            stem, course = materials.UPPER, materials.SUBJECT
            lesson = f'{course}:{stem}:{stem}:survey'
            payload = dict(course=course, lesson=lesson, page=35, question='这里为什么要等？',
                           attach_image=False, request_id='fixture-request', tid='page:p35')
            with patch.object(serve.engine, 'available', return_value=(True, '')), \
                 patch.object(serve.engine, 'chat', return_value=('先检查动粒的附着。', {})) as chat:
                first = serve.ask_once(lib, payload)
                replay = serve.ask_once(lib, payload)
                self.assertEqual(chat.call_count, 1)
            citation = first['page_source']
            self.assertTrue(replay['replayed'])
            self.assertEqual(citation, replay['page_source'])
            self.assertEqual(citation, study.threads_of(lib, lesson)[0]['turns'][0]['page_source'])
            self.assertTrue(citation['url'].endswith(chapter_evidence.LECTURE_SHA + '#p35'))
            html = selfstudy.render_reader(lib, course, stem, source_sha256=chapter_evidence.LECTURE_SHA)
            self.assertTrue('data-p="35"' in html or '"n": 35' in html)
            add_lecture(lib, template, stem, 'e'*64, 70)
            with self.assertRaisesRegex(ValueError, '课件版本已改变'):
                selfstudy.render_reader(lib, course, stem, source_sha256=chapter_evidence.LECTURE_SHA)


if __name__ == '__main__':
    unittest.main()
