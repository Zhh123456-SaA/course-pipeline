"""阅读器入口和大图阅读契约；仅渲染合成课件，不接触真实账本。"""
import re
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import lesson_html as L
import illustrations


def page():
    return L.build_survey('fixture', {'id': 'slides', 'label': 'Synthetic slides'},
                          [{'no': 1, 'src': '/fixture.png', 'text': 'Synthetic page',
                            'width': 1200, 'height': 800}], lesson_id='fixture:slides:slides:survey')


class ReaderLayoutTests(unittest.TestCase):
    def test_one_composer_and_one_explanation_entry(self):
        html = page()
        self.assertEqual(re.findall(r'<button[^>]+data-tab="([^"]+)"', html),
                         ['ai', 'threads', 'kcs', 'notes'])
        self.assertEqual(html.count('id="qbox"'), 1)
        self.assertNotIn('id="guide-question"', html)
        self.assertNotIn('id="guide-dialogue"', html)
        self.assertIn('id="q-page"', html)
        self.assertIn('id="q-mode"', html)

    def test_guide_and_conversation_share_reading_area(self):
        html = page()
        self.assertIn('<details id="p-guide"', html)
        self.assertLess(html.index('id="explain-scroll"'), html.index('<details id="p-guide"'))
        self.assertLess(html.index('<details id="p-guide"'), html.index('id="ladderflow"'))
        self.assertIn('用普通 Chat 讲清本页', html)

    def test_figure_reader_keeps_controls_and_annotations(self):
        html = page()
        self.assertIn('<dialog id="figure-reader"', html)
        for control in ['figure-zoom-in', 'figure-zoom-out', 'figure-fit', 'figure-actual',
                        'figure-close', 'figure-notes', 'reader-width']:
            self.assertIn(f'id="{control}"', html)

    def test_reader_follows_settings_and_offers_explicit_backends(self):
        html = page()
        self.assertIn('<select id="q-channel"><option value="default">跟随全库设置</option>', html)
        self.assertIn('<option value="codex">GPT 订阅（自动）</option>', html)
        self.assertIn('<option value="deepseek">DeepSeek API（按量计费）</option>', html)
        self.assertIn('<option value="chatgpt">Plus 普通 Chat（手动导回）</option>', html)
        self.assertIn('id="qsend" class="primary">发送</button>', html)
        self.assertIn('id="q-chat-task" aria-label="普通Chat任务" hidden', html)
        self.assertIn('id="chatgpt-resume" type="button" hidden', html)
        self.assertIn('AI 生图', html)
        self.assertIn('找参考图', html)
        self.assertIn('重排公式', html)
        self.assertIn('重做本页', html)

    def test_render_is_byte_identical(self):
        self.assertEqual(page().encode('utf-8'), page().encode('utf-8'))

    @unittest.skipUnless(os.environ.get('PLAYWRIGHT_NODE_MODULES'), 'set PLAYWRIGHT_NODE_MODULES for browser acceptance')
    def test_real_browser_scope_diagram_and_responsive_reading(self):
        debug = PROJ / '.debug' / 'reader-layout'
        debug.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=debug, ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            html = L.build_survey('fixture', {'id':'slides', 'label':'课件阅读 · 交互验收材料'},
                [{'no':n, 'src':'/diagram.svg', 'text':f'Synthetic page {n}', 'width':960, 'height':651}
                 for n in [1,2]], lesson_id='fixture:slides:slides:survey')
            (root / 'index.html').write_text(html, encoding='utf-8')
            plan = {'title':'细胞结构 · 先看边界，再看参与者', 'summary':'从外到内，对照编号读结构与作用。',
                'shapes':[{'shape':'ellipse','box':[.08,.08,.84,.8],'color':'blue'},
                          {'shape':'ellipse','box':[.3,.2,.25,.25],'color':'purple'}],
                'annotations':[{'label':'细胞核','explanation':'储存遗传信息，位于细胞内部。',
                    'quote':'细胞核储存遗传信息。','shape':'ellipse','box':[.3,.2,.25,.25]}]}
            (root / 'diagram.svg').write_bytes(illustrations.render_svg(plan,'generated'))
            class Quiet(SimpleHTTPRequestHandler):
                def log_message(self, *_): pass
            server = ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=tmp))
            worker = threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                result = subprocess.run(['node',str(PROJ/'tests/test_reader_browser.mjs'),
                    f'http://127.0.0.1:{server.server_port}/index.html',str(debug)],
                    capture_output=True,text=True,encoding='utf-8',timeout=90)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                (debug/'result.txt').write_text(result.stdout,encoding='utf-8')
            finally:
                server.shutdown();server.server_close();worker.join(timeout=2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
