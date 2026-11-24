import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_chapter_materials import chapter_fixture, materials
from test_exercise_versions import versions
import exercises
import ledger
import selfstudy
import serve
import workbench


def run_browser(lib, mode):
    course = materials.SUBJECT
    upper = workbench.courseware_url(course, materials.COURSE, materials.UPPER)
    current = workbench.courseware_url(course, materials.COURSE, versions.V4)
    question = ''
    if mode == 'real':
        pack = exercises.load_pack(lib, course, versions.V3)
        item = next(item for item in pack['items'] if 3 in item['pages'])
        question = exercises.url(course, versions.V3, item['id'])
    else:
        upper = selfstudy.reader_url(course, materials.UPPER)
    with serve.make_server(lib, port=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run(['node', str(Path(__file__).with_name('test_chapter_links_browser.cjs')),
                            f'http://127.0.0.1:{server.server_port}', mode, upper, current, question],
                           check=True, timeout=110)
        finally:
            server.shutdown()
            thread.join(5)


@unittest.skipUnless(os.environ.get('PLAYWRIGHT_NODE_MODULES'), '需要 Playwright')
class ChapterBrowserTests(unittest.TestCase):
    def test_tutor_source_survives_refresh(self):
        with tempfile.TemporaryDirectory() as lib, patch.dict(os.environ, COURSE_LIB=lib):
            chapter_fixture(lib)
            from PIL import Image
            root, record, data = selfstudy.source(lib, materials.SUBJECT, materials.UPPER)
            Image.new('RGB', (240, 160), 'white').save(root / 'assets' / record['slug'] / 'qa.png')
            for page in data['pages']:
                page['image'] = 'qa.png'
            ledger.atomic_write_json(str(root / '.ledger/pages' / (materials.UPPER + '.json')), data)
            with patch.object(serve.engine, 'available', return_value=(True, '')), \
                 patch.object(serve.engine, 'chat', return_value=('动粒的附着情况决定要不要继续等待。', {})):
                run_browser(lib, 'fixture')

    @unittest.skipUnless(os.environ.get('CHAPTER_LINKS_READONLY_LIB'), '实际资料只读验收需指定学习库')
    def test_real_chapter_links(self):
        run_browser(os.environ['CHAPTER_LINKS_READONLY_LIB'], 'real')


if __name__ == '__main__':
    unittest.main()
