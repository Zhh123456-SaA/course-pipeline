"""坏课程不能拖死书架，恢复页/健康检查也不依赖模型。全程临时库。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler
from urllib.error import HTTPError

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import serve
import workbench


class DataIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=PROJ / '.debug')
        self.lib = Path(self.tmp.name)
        self.env = patch.dict(os.environ, COURSE_LIB=str(self.lib))
        self.env.start()
        self.no_ai = patch('engine.chat', side_effect=AssertionError('no model'))
        self.no_ai.start()
        for course, doc in [('正常课程', {'sources': {'one': {'file': 'one.pdf', 'page_count': 2}}}),
                            ('坏课程', {'sources': ['invalid shape']})]:
            led = self.lib / course / '.ledger'
            led.mkdir(parents=True)
            (led / 'source.json').write_text(json.dumps(doc), encoding='utf-8')

    def tearDown(self):
        self.no_ai.stop()
        self.env.stop()
        self.tmp.cleanup()

    def test_service_prepares_reader_before_first_request_and_releases_on_exit(self):
        with serve.make_server(str(self.lib), port=0, prewarm_codex=True) as server, \
             patch('codex_cli.start_reader_pool') as start, patch('codex_cli.stop_reader_pool') as stop, \
             patch('http.server.ThreadingHTTPServer.serve_forever', side_effect=lambda _: start.assert_called_once()):
            server.serve_forever()
        stop.assert_called_once()

    def test_bad_shape_does_not_break_other_courses_or_look_like_empty_data(self):
        before = {str(p): p.read_bytes() for p in self.lib.rglob('*.json')}
        data = workbench.home_data(str(self.lib))
        self.assertEqual([c['name'] for c in data['courses']], ['正常课程'])
        self.assertIn('坏课程', json.dumps(data['issues'], ensure_ascii=False))
        page = workbench.render_home(data)
        self.assertIn('暂时无法读取', page)
        self.assertIn('坏课程', page)
        self.assertEqual(page, workbench.render_home(data))
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.lib.rglob('*.json')})

    def test_invalid_json_is_reported_instead_of_zero_progress(self):
        path = self.lib / '坏课程/.ledger/source.json'
        path.write_text('{broken', encoding='utf-8')
        data = workbench.scan(str(self.lib))
        self.assertEqual(len(data['issues']), 1)
        self.assertIn('source.json', data['issues'][0]['reason'])
        self.assertEqual(path.read_text(encoding='utf-8'), '{broken')
        with self.assertRaisesRegex(ValueError, 'source.json'):
            workbench.course_stats(str(self.lib), '坏课程')

    def test_http_health_and_human_recovery_page(self):
        server = serve.make_server(str(self.lib), port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        base = 'http://127.0.0.1:' + str(server.server_port)
        opener = build_opener(ProxyHandler({}))
        try:
            with patch('engine.available', side_effect=RuntimeError('fixture engine broken')):
                with opener.open(base + '/api/health', timeout=5) as response:
                    health = json.load(response)
                self.assertEqual(health['service'], 'course-pipeline')
                self.assertEqual(health['library'], str(self.lib))
                with opener.open(base + '/', timeout=5) as response:
                    self.assertIn('正常课程', response.read().decode('utf-8'))
            with opener.open(base + '/', timeout=5) as response:
                self.assertIn('正常课程', response.read().decode('utf-8'))
            with patch('workbench.render_courses', side_effect=RuntimeError('<script>fixture</script>')):
                with self.assertRaises(HTTPError) as failure:
                    opener.open(base + '/_c', timeout=5)
                self.assertEqual(failure.exception.code, 503)
                text = failure.exception.read().decode('utf-8')
                self.assertIn('返回书架', text)
                self.assertNotIn('<script>fixture</script>', text)
                self.assertIn('&lt;script&gt;', text)
            with opener.open(base + '/api/health', timeout=5) as response:
                self.assertTrue(json.load(response)['ok'])
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
