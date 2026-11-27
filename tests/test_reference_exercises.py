"""Exercise pack source checks, navigation and answer recording in a throwaway library."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from test_exercises import E, Handler, fixture
import drill
import ledger
import reference_exercises as reference
import selfstudy
import workbench


class ReferenceExercises(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = str(self.root / 'library')
        env = patch.dict(os.environ, COURSE_LIB=self.lib)
        env.start()
        self.addCleanup(env.stop)
        self.course, self.stem, old = fixture(self.lib)
        from pypdfium2 import PdfDocument
        self.source = self.root / '参考书习题.pdf'
        with PdfDocument.new() as doc:
            for _ in range(2):
                doc.new_page(72, 72).close()
            doc.save(self.source)
        self.paths = {self.source.name: self.source}
        pdf = reference.inspect_pdf(self.source)
        origin = {'file': self.source.name, 'pages': [2], 'number': '习题 2'}
        first = dict(old['items'][0], origin=origin)
        fill = dict(first, id='fill-1', kind='填空题', question='结果为 __。', answer='1/3。',
                    reference='', accepted_answers=['1/3'])
        solve = dict(old['items'][1], origin=origin, answer_origin=origin)
        self.pack = dict(old, question_source={'material': reference.MATERIAL, 'stem': self.source.stem,
                         'sha256': pdf['sha256'], 'files': {self.source.name: pdf}}, items=[first, fill, solve])
        self.path = Path(E._path(self.lib, self.course))
        catalog = {'version': 1, 'materials': {self.course: {'sections': [
            {'title': '本季课件', 'stems': [self.stem], 'folded': False}
        ]}}}
        ledger.atomic_write_json(str(Path(self.lib) / '.catalog.json'), catalog)

    def install(self, pack=None, **kwargs):
        return E.import_packs(self.lib, self.course, [pack or self.pack], source_paths=self.paths, **kwargs)

    def test_pdf_preflight_install_and_reload_are_idempotent(self):
        self.assertTrue(self.install(check_only=True)[self.stem]['changed'])
        self.assertFalse(self.path.exists())
        self.assertTrue(self.install()[self.stem]['changed'])
        fingerprint = (self.path.read_bytes(), self.path.stat().st_mtime_ns)
        self.assertFalse(self.install()[self.stem]['changed'])
        self.assertEqual(fingerprint, (self.path.read_bytes(), self.path.stat().st_mtime_ns))
        self.source.unlink()
        self.assertEqual(E.load_pack(self.lib, self.course, self.stem), self.pack)
        self.assertTrue(E.summary(self.lib, self.course)[self.stem]['reference'])

    def test_unverified_files_and_page_ranges_do_not_write(self):
        bad = deepcopy(self.pack)
        bad['items'][0]['origin']['pages'] = [3]
        with self.assertRaises(ValueError):
            self.install(bad)
        with self.assertRaises(ValueError):
            E.import_packs(self.lib, self.course, [self.pack])
        with self.assertRaises(ValueError):
            E.import_packs(self.lib, self.course, [self.pack, self.pack], source_paths=self.paths)
        bad = deepcopy(self.pack)
        bad['question_source']['files'][self.source.name]['page_count'] = 3
        with self.assertRaises(ValueError):
            self.install(bad)
        self.assertFalse(self.path.exists())

    def test_import_conflict_and_source_revision_guard(self):
        self.install()
        original = self.path.read_bytes()
        altered = deepcopy(self.pack)
        altered['title'] = '修改后的题集'
        with self.assertRaises(ValueError):
            self.install(altered)
        self.assertEqual(self.path.read_bytes(), original)
        altered['question_source']['sha256'] = '0' * 64
        altered['question_source']['files'][self.source.name]['sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            E.publish_revision(self.lib, self.course, self.stem, altered, E.pack_version(self.pack))
        self.assertEqual(self.path.read_bytes(), original)

    def test_verified_append_inherits_answers_and_is_idempotent(self):
        from pypdfium2 import PdfDocument

        self.install()
        html = E.render_page(self.lib, self.course, self.stem, focus='fill-1')
        revision = re.search(r'data-revision="([^"]+)"', html)[1]
        response = drill.act(self.lib, dict(course=self.course, stem=self.stem, qid='fill-1',
                                           surface='sheet', action='answer', text='1/3', revision=revision))
        self.assertTrue(response['ok'])
        supplemental = self.root / '补充习题.pdf'
        with PdfDocument.new() as doc:
            doc.new_page(72, 72).close()
            doc.save(supplemental)
        expanded = deepcopy(self.pack)
        expanded['question_source']['files'][supplemental.name] = reference.inspect_pdf(supplemental)
        extra = dict(expanded['items'][1], id='fill-2', number=4, question='新题 __。',
                     origin={'file': supplemental.name, 'pages': [1], 'number': '补充题'})
        expanded['items'].append(extra)
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.install(expanded, append_only=True)
        self.paths[supplemental.name] = supplemental
        with self.assertRaises(ValueError):
            self.install(expanded)
        self.assertTrue(self.install(expanded, append_only=True, check_only=True)[self.stem]['changed'])
        self.assertEqual(before, self.path.read_bytes())
        self.assertTrue(self.install(expanded, append_only=True)[self.stem]['changed'])
        self.assertEqual(E.prior_packs(self.lib, self.course, self.stem), [self.pack])
        reloaded = E.render_page(self.lib, self.course, self.stem)
        self.assertIn('客观题已作答 <strong>1</strong> / 3 题', reloaded)
        self.assertIn('补充习题.pdf · PDF 第 1 页 · 补充题', reloaded)
        fingerprint = (self.path.read_bytes(), self.path.stat().st_mtime_ns)
        self.assertFalse(self.install(expanded, append_only=True)[self.stem]['changed'])
        self.assertEqual(fingerprint, (self.path.read_bytes(), self.path.stat().st_mtime_ns))

    def test_append_rejects_old_item_mutation(self):
        self.install()
        original = self.path.read_bytes()
        expanded = deepcopy(self.pack)
        expanded['items'].append(dict(self.pack['items'][1], id='fill-2', number=4))
        expanded['items'][1]['answer'] = '另一个答案'
        with self.assertRaises(ValueError):
            self.install(expanded, append_only=True)
        self.assertEqual(self.path.read_bytes(), original)

    def test_directory_reader_and_sheet_use_the_same_pack(self):
        self.install()
        listing = workbench.render_course_group(workbench.course_stats(self.lib, self.course), '细胞生物学')
        self.assertIn('本季课件', listing)
        self.assertIn(E.url(self.course, self.stem), listing)
        reader = selfstudy.render_reader(self.lib, self.course, self.stem, exercise='fill-1')
        self.assertIn(E.url(self.course, self.stem, 'fill-1').replace('&', '&amp;'), reader)
        html = E.render_page(self.lib, self.course, self.stem)
        self.assertIn('客观题已作答 <strong>0</strong> / 2 题', html)
        self.assertEqual(html.count('class="sheet-form"'), 2)
        self.assertIn('type="radio"', html)
        self.assertIn('参考书习题.pdf · PDF 第 2 页 · 习题 2', html)
        folded = E.render_page(self.lib, self.course, self.stem, focus='2-5-1')
        self.assertNotIn('class="sheet-form"', folded)
        self.assertNotIn('class="exercise-answer" open', folded)
        self.assertIn('<details class="exercise-answer">', folded)
        self.assertIn('Na+顺势供能。', folded)
        self.assertIn('参考书习题.pdf', drill.render(self.lib, dict(course=self.course, stem=self.stem)))

    def test_fill_checks_exact_values_and_persists(self):
        self.install()
        html = E.render_page(self.lib, self.course, self.stem, focus='fill-1')
        revision = re.search(r'data-revision="([^"]+)"', html)[1]
        request = dict(course=self.course, stem=self.stem, qid='fill-1', surface='sheet',
                       action='answer', text='２／６', revision=revision)
        response = drill.act(self.lib, request)
        self.assertTrue(response['ok'])
        self.assertEqual(response['answered'], 1)
        self.assertIn('正确', response['history'][-1]['label'])
        self.assertFalse(drill._correct(self.pack['items'][1], '2/5'))
        self.assertIsNone(drill._correct(self.pack['items'][1], '三分之一'))
        reloaded = E.render_page(self.lib, self.course, self.stem, focus='fill-1')
        self.assertIn('客观题已作答 <strong>1</strong> / 2 题', reloaded)
        self.assertIn('首次作答', reloaded)
        self.assertIn('２／６', reloaded)

    def test_http_dispatch_records_an_inline_answer(self):
        self.install()
        lib = self.lib

        class InMemoryHandler(Handler):
            library_root = lib

            def log_message(self, *args):
                pass

        class LoopbackRequest:
            def __init__(self, request):
                self.request = BytesIO(request)
                self.response = bytearray()

            def makefile(self, *args):
                return self.request

            def sendall(self, packet):
                self.response.extend(packet)

        def send(method, path, data=b'', content_type='application/json', origin='http://study.local'):
            headers = [f'{method} {path} HTTP/1.1', 'Host: study.local', 'Connection: close']
            if data:
                headers += [f'Content-Type: {content_type}', f'Content-Length: {len(data)}',
                            f'Origin: {origin}']
            raw = ('\r\n'.join([*headers, '', ''])).encode('ascii') + data
            request = LoopbackRequest(raw)
            InMemoryHandler(request, ('127.0.0.1', 41000), None)
            return bytes(request.response).split(b'\r\n\r\n', 1)

        url = E.url(self.course, self.stem, 'fill-1').split('#', 1)[0]
        status, page = send('GET', url)
        self.assertIn(b' 200 ', status.splitlines()[0])
        revision = re.search(rb'data-revision="([^"]+)"', page)[1].decode('ascii')
        answer = dict(course=self.course, stem=self.stem, qid='fill-1', surface='sheet',
                      action='answer', text='2/6', revision=revision)
        payload = json.dumps(answer).encode('utf-8')
        blocked, _ = send('POST', '/api/drill', payload, origin='https://other.invalid')
        self.assertIn(b' 403 ', blocked.splitlines()[0])
        submitted, value = send('POST', '/api/drill', payload)
        self.assertIn(b' 200 ', submitted.splitlines()[0])
        verdict = json.loads(value)
        self.assertEqual(verdict['answered'], 1)
        self.assertIn('正确', verdict['history'][-1]['label'])
        answer.update(revision=verdict['revision'], text='0.5')
        submitted, _ = send('POST', '/api/drill', urlencode(answer).encode('ascii'),
                            'application/x-www-form-urlencoded')
        self.assertIn(b' 303 ', submitted.splitlines()[0])
        self.assertIn(b'Location: ' + E.url(self.course, self.stem, 'fill-1').encode('ascii'), submitted)
        _, reloaded = send('GET', url)
        self.assertIn('订正 有误'.encode('utf-8'), reloaded)

if __name__ == '__main__':
    unittest.main(verbosity=2)
