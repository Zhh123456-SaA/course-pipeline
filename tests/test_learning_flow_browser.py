"""Exercise real HTTP/UI interactions on a disposable library at two viewport sizes."""
from datetime import datetime, timedelta
from pathlib import Path
import os
import re
import subprocess
import tempfile
import threading
import unittest
from html import unescape
from unittest.mock import patch

from test_exercises import E, fixture, PROJ
from test_diagnostic_path import TITLE, diagnostic_fixture
import drill
import serve


class BrowserFlow(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('PLAYWRIGHT_NODE_MODULES'), '需要本机 Playwright')
    def test_desktop_and_mobile(self):
        for width, height in ((1440,900),(390,844)):
            with tempfile.TemporaryDirectory() as lib, patch.dict(os.environ, COURSE_LIB=lib):
                course, stem, pack = fixture(lib)
                q = dict(pack['items'][0], id='frap', question='FRAP 如何揭示膜内分子的运动？',
                         answer='未漂白分子在膜内侧向扩散。', kind='简答题')
                pack['items'].append(q)
                pack['items'].append(dict(pack['items'][0], id='sheet-choice'))
                E.import_pack(lib, course, pack)
                diagnostic_fixture(lib)
                args = dict(course=course, stem=stem, qid=q['id'])
                html = drill.render(lib,args)
                revision = unescape(re.search(r'name="revision" value="([^"]+)"',html)[1])
                with patch.object(drill,'datetime') as clock:
                    clock.now.return_value = datetime.now() - timedelta(days=3)
                    drill.act(lib,dict(args, action='answer',text='分子发生侧向扩散',revision=revision))
                server = serve.make_server(lib,port=0)
                thread = threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    subprocess.run(['node',str(PROJ/'tests/test_learning_flow_browser.cjs'),
                                    f'http://127.0.0.1:{server.server_port}', course, stem, TITLE,
                                    str(width),str(height)],check=True,timeout=100)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(2)


if __name__ == '__main__':
    unittest.main()
