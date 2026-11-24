import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_exercises import E, fixture
import serve


@unittest.skipUnless(os.environ.get('PLAYWRIGHT_NODE_MODULES'), '需要本机 Playwright')
class RevisionBrowser(unittest.TestCase):
    def test_desktop_and_mobile(self):
        for width in (1440, 390):
            with tempfile.TemporaryDirectory() as lib, patch.dict(os.environ, COURSE_LIB=lib):
                course, stem, pack = fixture(lib)
                E.import_pack(lib, course, pack)
                with serve.make_server(lib, port=0) as server:
                    t = threading.Thread(target=server.serve_forever, daemon=True)
                    t.start()
                    try:
                        subprocess.run(['node', str(Path(__file__).with_suffix('.cjs')),
                            f'http://127.0.0.1:{server.server_port}', str(width)], check=True, timeout=100)
                    finally:
                        server.shutdown()
                        t.join(3)


if __name__ == '__main__':
    unittest.main()
