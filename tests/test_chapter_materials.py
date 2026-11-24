from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from test_exercises import E, fixture
import chapter_materials as materials
import handouts_ui
import ledger
import serve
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
    add_lecture(lib, template, materials.UPPER, 'c' * 64, 70)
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


if __name__ == '__main__':
    unittest.main()
