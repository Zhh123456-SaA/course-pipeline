"""课程归属回归：临时库、离线提取，不改真实课件或调用模型。"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ), str(PROJ / 'src'), str(PROJ / 'vendor')]
import catalog as C
import generate
import selfstudy
import selfstudy_ui
import serve
import workbench
import run as cli
from test_selfstudy import pdf_bytes

sys.stdout.reconfigure(encoding='utf-8', errors='replace')


class CourseIdentityTests(unittest.TestCase):
    def setUp(self):
        (PROJ / '.debug').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=PROJ / '.debug', ignore_cleanup_errors=True)
        self.lib = Path(self.tmp.name)
        self.env = patch.dict(os.environ, COURSE_LIB=str(self.lib))
        self.env.start()
        self.ai = patch('engine.chat', side_effect=AssertionError('no paid model in tests'))
        self.ai.start()

    def tearDown(self):
        self.ai.stop()
        self.env.stop()
        self.tmp.cleanup()

    def write(self, relative, data):
        p = self.lib / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def physics(self):
        self.write('物理/.ledger/source.json', {'version': 1, 'sources': {
            '动力学': {'file': '动力学.pdf', 'page_count': 2},
            '刚体的定轴转动': {'file': '刚体的定轴转动.pdf', 'page_count': 3},
            '功与能': {'file': '功与能.pdf', 'page_count': 4},
            '新课件2027': {'file': '新课件2027.pdf', 'page_count': 5, 'group': '物理'},
            '实验数据': {'file': '实验数据.pdf', 'page_count': 6},
        }})
        self.write('物理/.ledger/study.json', {'version': 1, 'lessons': {
            '物理:功与能:功与能:survey': {'ladder': [
                {'p': 1, 'tid': 'energy', 'q': '功与能的关系？', 'a': '示例', 'at': '2026-10-22 10:00'}]}}})

    def test_unknown_titles_and_textbook_do_not_split_physics(self):
        for stem in ('刚体的定轴转动', '功与能', '期末复习安排', '新课件2027'):
            for group in ('', '物理', '大学物理', '教材下册'):
                with self.subTest(stem=stem, group=group):
                    self.assertEqual(C.course_of('物理', stem, group), '大学物理')
        self.assertEqual(C.course_of('物理', '实验数据'), '普通物理实验')
        self.assertEqual(C.course_of('物理', '习题', '普通物理实验'), '普通物理实验')

    def test_aliases_apply_to_explicit_assignments_and_keywords(self):
        self.assertEqual(C.course_of('物理', '功与能', '',
                                    {'assign': {'物理': {'功与能': '物理'}}}), '大学物理')
        cfg = {'subjects': {'物理': {'courses': [{'name': '物理', 'keywords': ['新课']}]}}}
        self.assertEqual(C.course_of('物理', '新课', '', cfg), '大学物理')

    def test_configured_default_and_alias_are_subject_scoped(self):
        cfg = {'subjects': {'生物': {'default_course': '细胞生物学导论', 'courses': [
            {'name': '细胞生物学导论', 'aliases': ['细胞生物', '生物']},
            {'name': '遗传学', 'keywords': ['遗传']}]}}}
        self.assertEqual(C.course_of('生物', '未知标题', '', cfg), '细胞生物学导论')
        self.assertEqual(C.course_of('生物', '第六章', '细胞生物', cfg), '细胞生物学导论')
        self.assertEqual(C.course_of('生物', '遗传作业', '', cfg), '遗传学')
        self.assertEqual(C.course_of('生物', '第三章', '另一门明确的课程', cfg), '另一门明确的课程')
        self.assertEqual(C.course_of('其他', '第六章', '细胞生物', cfg), '细胞生物')
        self.assertEqual(C.course_of('其他', '未知标题'), '其他')

    def test_grouping_preserves_bytes_progress_and_dialogue(self):
        self.physics()
        before = {str(p.relative_to(self.lib)): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()}
        first = workbench.scan(str(self.lib))
        groups = first['courses'][0]['groups']
        self.assertEqual([g['name'] for g in groups], ['大学物理', '普通物理实验'])
        self.assertEqual([g['pages'] for g in groups], [14, 6])
        self.assertEqual(groups[0]['threads'], 1)
        self.assertEqual(groups[0]['trace_pages'], 1)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(workbench.scan(str(self.lib)), sort_keys=True))
        self.assertEqual(before, {str(p.relative_to(self.lib)): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()})

    def test_import_course_alias_reuses_storage_and_is_idempotent(self):
        result = selfstudy.import_file(str(self.lib), '大学物理', '功与能.pdf', pdf_bytes())
        self.assertTrue(result['ok'])
        self.assertTrue((self.lib / '物理/.ledger/source.json').is_file())
        self.assertFalse((self.lib / '大学物理').exists())
        self.assertEqual(urllib.parse.unquote(result['url']), '/_study/物理/功与能')
        before = {str(p.relative_to(self.lib)): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()}
        self.assertTrue(selfstudy.import_file(str(self.lib), '物理', '功与能.pdf', pdf_bytes())['duplicate'])
        self.assertEqual(before, {str(p.relative_to(self.lib)): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()})

    def test_existing_course_name_reuses_subject_and_ambiguous_name_is_rejected(self):
        rec = {'sources': {'第三章': {'file': '第三章.pdf', 'group': '细胞生物学导论'}}}
        self.write('生物/.ledger/source.json', rec)
        self.assertEqual(C.import_target(str(self.lib), '细胞生物学导论'), ('生物', '细胞生物学导论'))
        self.assertEqual(C.import_target(str(self.lib), '生物'), ('生物', '细胞生物学导论'))
        self.write('另一个学科/.ledger/source.json', rec)
        with self.assertRaisesRegex(ValueError, '多个学科'):
            C.import_target(str(self.lib), '细胞生物学导论')
        self.assertFalse((self.lib / '细胞生物学导论').exists())

    def test_conflicting_alias_directory_is_not_silently_merged(self):
        self.physics()
        (self.lib / '大学物理').mkdir()
        with self.assertRaisesRegex(ValueError, '目录'):
            selfstudy.import_file(str(self.lib), '大学物理', '功与能.pdf', pdf_bytes())
        with self.assertRaisesRegex(ValueError, '目录'):
            selfstudy.import_file(str(self.lib), '物理', '新课件.pdf', pdf_bytes())
        self.write('大学物理/.ledger/source.json', {'sources': {}})
        with self.assertRaisesRegex(ValueError, '目录'):
            C.storage_subject(str(self.lib), '大学物理')

    def test_cli_uses_the_same_storage_identity(self):
        self.physics()
        with patch.object(cli, 'cmd_check', return_value=[]) as check:
            self.assertEqual(cli.main(['--course', '大学物理', 'check']), 0)
            check.assert_called_once_with('物理')
        self.assertFalse((self.lib / '大学物理').exists())

    def test_bad_manifest_does_not_block_diagnosis_but_blocks_new_import(self):
        self.write('生物/.ledger/source.json', [])
        with patch.object(cli, 'cmd_check', return_value=[]) as check:
            self.assertEqual(cli.main(['--course', '生物', 'check']), 0)
            check.assert_called_once_with('生物')
        with self.assertRaisesRegex(ValueError, '来源清单'):
            selfstudy.import_file(str(self.lib), '新课', '讲义.pdf', pdf_bytes())
        self.assertFalse((self.lib / '新课').exists())

    def test_generation_cannot_recreate_existing_course_under_an_alias(self):
        self.physics()
        for name in ('物理', '大学物理'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, '已存在'):
                generate.validate(str(self.lib), {'subject': '物理', 'course': name, 'goal': '复习', 'units': 4})
        self.assertFalse((self.lib / '大学物理').exists())

    def test_old_group_links_and_import_form(self):
        self.physics()
        server = serve.make_server(str(self.lib), port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = 'http://127.0.0.1:' + str(server.server_port)
        def get(path):
            for attempt in range(4):
                try:
                    with opener.open(base + urllib.parse.quote(path, safe='/?=&'), timeout=15) as r:
                        return r.read().decode('utf-8')
                except urllib.error.HTTPError:
                    raise
                except OSError:
                    if attempt == 3:
                        raise
                    time.sleep(.1)
        try:
            self.assertIn('功与能', get('/_c/物理/物理'))
            self.assertIn('功与能的关系？', get('/_c/物理/物理/功与能'))
            form = get('/_import?course=物理')
            self.assertIn('学科', form)
            self.assertIn('大学物理', form)
            self.assertIn('existing-groups', form)
            lab = get('/_import?course=物理&group=普通物理实验')
            self.assertIn('value="普通物理实验"', lab)
            query = urllib.parse.urlencode({'course': '大学物理', 'filename': '2027新课.pdf'})
            req = urllib.request.Request(base + '/api/study-import?' + query, data=pdf_bytes(),
                                         headers={'Content-Type': 'application/octet-stream'})
            with opener.open(req, timeout=15) as response:
                self.assertEqual(response.status, 202)
                job = json.load(response)['job']
            deadline = time.monotonic() + 15
            while True:
                status = json.loads(get('/api/study-import?job=' + job))
                if status.get('state') != 'running':
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.05)
            self.assertTrue(status['ok'], status)
            self.assertIn('/物理/', urllib.parse.unquote(status['url']))
            self.assertFalse((self.lib / '大学物理').exists())
            groups = workbench.scan(str(self.lib))['courses'][0]['groups']
            self.assertEqual([g['name'] for g in groups], ['大学物理', '普通物理实验'])
            self.assertIn('2027新课', [s['stem'] for s in groups[0]['sources']])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
