"""对话找回：临时课程、只读搜索、正确来源与浏览器状态契约。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit, unquote
from urllib.request import build_opener, ProxyHandler
from urllib.error import HTTPError

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import lesson_html
import reader_tree_ui
import selfstudy
import workbench
import serve


class ConversationTests(unittest.TestCase):
    def setUp(self):
        (PROJ / '.debug').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=PROJ / '.debug', ignore_cleanup_errors=True)
        self.lib = Path(self.tmp.name)
        self.env = patch.dict(os.environ, COURSE_LIB=str(self.lib))
        self.env.start()
        self.no_ai = patch('engine.chat', side_effect=AssertionError('no paid model in tests'))
        self.no_ai.start()
        self.a = '生物:膜:膜:survey'
        self.b = '生物:核:核:survey'
        self.c = '物理:流体:流体:survey'
        self.course('生物', ['膜', '核'], {
            self.a: {'ladder': [
                {'p': 1, 'tid': 'same', 'q': '磷脂是什么', 'a': '旧答案', 'at': '2026-10-18 08:00'},
                {'p': 1, 'tid': 'same', 'q': '追加问题', 'a': '答案中才有 KDEL 独特词', 'at': '2026-10-18 10:00'},
                {'p': 2, 'q': '没有 tid 的旧问题', 'a': '旧记录', 'at': '2026-10-17 09:00'}]},
            self.b: {'ladder': [
                {'p': 1, 'tid': 'same', 'q': '<img src=x onerror=alert(1)>', 'a': '核糖体', 'at': '2026-10-19T09:00'}]}})
        self.course('物理', ['动力', '流体'], {
            self.c: {'ladder': [
                {'p': 1, 'tid': 'fluid', 'q': '流量是什么', 'a': '体积流量', 'at': '2026-10-19 11:00'}]}})

    def tearDown(self):
        self.no_ai.stop()
        self.env.stop()
        self.tmp.cleanup()

    def write(self, rel, obj):
        p = self.lib / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')

    def course(self, name, stems, lessons):
        self.write(f'{name}/.ledger/source.json', {'version': 1, 'sources': {
            s: {'file': s + '.pdf', 'slug': s, 'page_count': 2} for s in stems}})
        self.write(f'{name}/.ledger/study.json', {'version': 1, 'lessons': lessons})
        for s in stems:
            self.write(f'{name}/.ledger/pages/{s}.json', {'pages': [
                {'no': 1, 'text': s, 'image': 'p1.png'},
                {'no': 2, 'text': '第二页', 'image': 'p2.png'}]})

    def module(self):
        import conversations
        return conversations

    def test_resume_keeps_source_when_only_other_static_lesson_exists(self):
        p = self.lib / '物理/lessons/动力总结.html'
        p.parent.mkdir()
        p.write_text('<body data-mode="teach-first" data-lesson="物理:动力:总结:teach-first">', encoding='utf-8')
        resume = workbench._resume_of(workbench.course_stats(str(self.lib), '物理'))
        self.assertIn('/_study/物理/流体', unquote(resume['url']))
        self.assertEqual(urlsplit(resume['url']).fragment, 'p1')
        self.assertEqual(parse_qs(urlsplit(resume['url']).query)['thread'], ['fluid'])

    def test_reader_exposes_search_and_history_without_regeneration(self):
        html = selfstudy.render_reader(str(self.lib), '生物', '膜')
        self.assertNotIn('id="thread-search"', html)
        self.assertNotIn('id="thread-current-page"', html)
        self.assertNotIn('/_threads', html)

    def test_find_in_answer_and_keep_same_tid_in_different_lessons(self):
        rows = self.module().collect(str(self.lib))
        self.assertEqual(len(rows), 4)
        found = self.module().collect(str(self.lib), query='kdel 独特词', course='生物')
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['lesson'], self.a)
        self.assertIn('KDEL', found[0]['preview'])
        self.assertEqual(rows[0]['course'], '物理')
        self.assertEqual(rows[1]['stem'], '核')
        legacy = next(x for x in rows if x['tid'] == '@p2')
        self.assertEqual(legacy['page'], 2)

    def test_result_link_keeps_exact_lesson_tid_and_page(self):
        row = self.module().collect(str(self.lib), query='KDEL')[0]
        parsed = urlsplit(row['url'])
        self.assertIn('/_study/生物/膜', unquote(parsed.path))
        self.assertEqual(parse_qs(parsed.query), {'lesson': [self.a], 'thread': ['same']})
        self.assertEqual(parsed.fragment, 'p1')

    def test_history_is_escaped_deterministic_and_does_not_write_data(self):
        before = {str(p): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()}
        html = self.module().render_page(str(self.lib), course='生物')
        self.assertNotIn('<img src=x onerror=', html)
        self.assertIn('&lt;img', html)
        self.assertEqual(html, self.module().render_page(str(self.lib), course='生物'))
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()})
        empty = self.module().render_page(str(self.lib), query='无匹配')
        self.assertIn('没有找到', empty)
        self.assertIn('清除筛选', empty)

    def test_deep_link_can_restore_non_default_lesson_but_cannot_mix_source(self):
        doc = json.loads((self.lib / '生物/.ledger/study.json').read_text(encoding='utf-8'))
        old = '生物:膜:旧小节:ask-first'
        doc['lessons'][old] = {'ladder': []}
        self.write('生物/.ledger/study.json', doc)
        html = selfstudy.render_reader(str(self.lib), '生物', '膜', lesson=old)
        self.assertIn('data-lesson="' + old + '"', html)
        with self.assertRaises(ValueError):
            selfstudy.render_reader(str(self.lib), '生物', '膜', lesson=self.b)

    def test_history_pagination_retains_search_and_course(self):
        doc = {'version': 1, 'lessons': {self.a: {'ladder': [
            {'p': 1, 'tid': str(i), 'q': '共同词', 'a': str(i), 'at': f'2026-10-18 12:{i:02d}'}
            for i in range(55)]}}}
        self.write('生物/.ledger/study.json', doc)
        html = self.module().render_page(str(self.lib), course='生物', query='共同词')
        self.assertIn('下一页', html)
        self.assertIn('page=2', html)
        self.assertIn('course=', html)
        self.assertIn('q=', html)

    def test_reader_state_behavior(self):
        js = self.lib / 'reader.js'
        js.write_text(lesson_html._SURVEY_JS, encoding='utf-8')
        net = self.lib / 'reader-network.js'
        net.write_text(lesson_html._NET_JS, encoding='utf-8')
        tree = self.lib / 'reader-tree.js'
        tree.write_text(reader_tree_ui.JS, encoding='utf-8')
        out = subprocess.run(['node', str(PROJ / 'tests/test_conversation_reader.mjs'), str(js), str(net), str(tree)],
                             capture_output=True, encoding='utf-8')
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_http_search_legacy_reader_and_invalid_lesson(self):
        path = self.lib / '生物/lessons/旧过课件.html'
        path.parent.mkdir()
        path.write_text(f'<body data-mode="survey" data-lesson="{self.a}">旧界面', encoding='utf-8')
        server = serve.make_server(str(self.lib), port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        opener = build_opener(ProxyHandler({}))
        base = 'http://127.0.0.1:' + str(server.server_port)
        from urllib.parse import quote, urlencode
        def get(url):
            with opener.open(base + url, timeout=8) as response:
                return response.read().decode('utf-8')
        try:
            html = get('/c/' + quote('生物') + '/lessons/' + quote(path.name))
            self.assertIn('id="p-ai"', html)
            # HTML 属性里的 &amp; 还原后，仍应认回原课件身份。
            import html as html_module
            lesson = '符号课:A&B:A&B:survey'
            self.course('符号课', ['A&B'], {lesson: {'ladder': []}})
            escaped = self.lib / '符号课/lessons/旧页.html'
            escaped.parent.mkdir()
            escaped.write_text('<body data-mode="survey" data-lesson="'
                               + html_module.escape(lesson) + '">OLD', encoding='utf-8')
            upgraded = get('/c/' + quote('符号课') + '/lessons/' + quote(escaped.name))
            self.assertIn('id="p-ai"', upgraded)
            url = '/_study/' + quote('生物') + '/' + quote('膜')
            with self.assertRaises(HTTPError) as err:
                get(url + '?' + urlencode({'lesson': self.b}))
            self.assertEqual(err.exception.code, 400)
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
