import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_figure_quiz import figure_fixture, copy_reviewed_pages
import figure_quiz
import serve


@unittest.skipUnless(os.environ.get('PLAYWRIGHT_NODE_MODULES'), '需要本机 Playwright')
class FigureBrowser(unittest.TestCase):
    def test_desktop_and_touch(self):
        for width in (1440,390):
            with tempfile.TemporaryDirectory() as lib, patch.dict(os.environ,COURSE_LIB=lib):
                course,stem,_ = figure_fixture(lib)
                sample=''
                # Copy the two original pages into this disposable library for the seeded questions.
                real=os.environ.get('FIGURE_SOURCE_LIB')
                if real:
                    original_manifest=Path(lib,course,'.ledger/source.json')
                    import ledger
                    original=ledger.load_json(str(original_manifest))
                    rc,rs=copy_reviewed_pages(lib,real)
                    current=ledger.load_json(str(original_manifest))
                    current['sources'].update(original['sources'])
                    ledger.atomic_write_json(str(original_manifest),current)
                    sample=figure_quiz.url(rc,rs)
                with serve.make_server(lib,port=0) as server:
                    thread=threading.Thread(target=server.serve_forever,daemon=True)
                    thread.start()
                    try:
                        subprocess.run(['node',str(Path(__file__).with_suffix('.cjs')),
                          f'http://127.0.0.1:{server.server_port}',str(width),
                          figure_quiz.selfstudy.reader_url(course,stem),sample],check=True,timeout=110)
                    finally:
                        server.shutdown()
                        thread.join(3)


if __name__=='__main__':
    unittest.main()
