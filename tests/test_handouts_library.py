"""Read published editions without creating or changing course records."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
import pypdfium2 as pdfium
import handouts_ui as handouts


class Handler:
    def __init__(self, lib):
        self.library_root = str(lib)
        self.wfile = io.BytesIO()
        self.headers = {}

    def _send(self, code, body, content_type):
        self.code, self.body, self.content_type = code, body, content_type

    def _json(self, data, code=200):
        self._send(code, json.dumps(data).encode(), 'application/json')

    def send_response(self, code):
        self.code = code

    def send_header(self, name, value):
        self.headers[name] = value

    def end_headers(self):
        pass


class HandoutsLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.lib = Path(self.temp.name)
        self.enterContext(patch.dict(os.environ, COURSE_LIB=str(self.lib)))
        self.subject, self.course = '物理', '大学物理 & 动力学'
        self.base = self.lib / self.subject / '复习讲义' / self.course
        self.edition = 'a'*24
        self.publish(self.edition)

    def publish(self, edition):
        directory = self.base / '版本' / edition
        directory.mkdir(parents=True, exist_ok=True)
        doc = pdfium.PdfDocument.new()
        for width in (595, 480):
            page = doc.new_page(width, 842)
            page.close()
        doc.save(directory/'handout.pdf')
        doc.close()
        (directory/'handout.tex').write_text('original source', encoding='utf8')
        (directory/'source.zip').write_bytes(b'PK-test-source')
        (self.base/'current.json').write_text(json.dumps({'edition':edition}), encoding='utf8')
        return directory

    def request(self, **params):
        handler = Handler(self.lib)
        handouts.route(handler, {k:[str(v)] for k,v in params.items()})
        return handler

    def test_courses_are_visible_without_question_ledgers_and_reads_are_inert(self):
        before = {p:p.read_bytes() for p in self.lib.rglob('*') if p.is_file()}
        items = handouts.list_handouts(self.lib)
        self.assertEqual([(i['subject'],i['course']) for i in items],[(self.subject,self.course)])
        html = handouts.render_gallery(self.lib)
        self.assertIn('大学物理 &amp; 动力学',html)
        self.assertIn('开始阅读',html)
        self.assertEqual(html,handouts.render_gallery(self.lib))
        self.assertEqual(before,{p:p.read_bytes() for p in self.lib.rglob('*') if p.is_file()})

    def test_reader_page_turning_rendering_and_downloads(self):
        params = dict(subject=self.subject,course=self.course)
        page = self.request(**params)
        self.assertEqual(page.code,200)
        self.assertIn('下一页',page.body.decode('utf8'))
        self.assertIn(f'name="edition" value="{self.edition}"',page.body.decode('utf8'))
        for n in (1,2):
            picture = self.request(**params,asset='page',page=n)
            self.assertEqual(picture.code,200)
            img = __import__('PIL.Image',fromlist=['Image']).open(io.BytesIO(picture.body))
            self.assertLessEqual(img.width,1300)
            self.assertLessEqual(img.height,1800)
            self.assertTrue(picture.body.startswith(b'\x89PNG\r\n\x1a\n'))
        original = self.request(**params,asset='pdf')
        self.assertEqual(original.code,200)
        self.assertTrue(original.wfile.getvalue().startswith(b'%PDF-'))
        self.assertEqual(original.headers['Content-Type'],'application/pdf')
        self.assertTrue(original.headers['Content-Disposition'].startswith('inline;'))
        source = self.request(**params,asset='source')
        self.assertEqual(source.wfile.getvalue(),b'PK-test-source')
        self.assertIn('attachment;',source.headers['Content-Disposition'])

    def test_pinned_reader_survives_a_new_daily_edition(self):
        old = handouts.list_handouts(self.lib)[0]
        self.publish('b'*24)
        self.assertEqual(handouts.list_handouts(self.lib)[0]['edition'],'b'*24)
        pinned = self.request(subject=self.subject,course=self.course,edition=self.edition,page=2)
        self.assertEqual(pinned.code,200)
        self.assertIn(self.edition,pinned.body.decode())
        self.assertEqual(old['edition'],self.edition)

    def test_invalid_names_pages_and_incomplete_publications(self):
        for data in [dict(subject='..',course=self.course),dict(subject=self.subject,course='../../source'),
                     dict(subject=self.subject,course=self.course,edition='bad')]:
            self.assertEqual(self.request(**data).code,404)
        for page in ('0','-1','3','abc','1.5'):
            self.assertEqual(self.request(subject=self.subject,course=self.course,page=page).code,400)
        broken = self.lib/'数学'/'复习讲义'/'待生成'
        broken.mkdir(parents=True)
        (broken/'current.json').write_text('[]',encoding='utf8')
        self.assertEqual(len(handouts.list_handouts(self.lib)),1)
        (self.base/'版本'/self.edition/'handout.pdf').write_bytes(b'broken-pdf')
        self.assertEqual(self.request(subject=self.subject,course=self.course).code,422)

    def test_changing_pages_can_abort_an_inflight_image(self):
        import serve
        handler = Handler(self.lib)
        handler.wfile = Mock()
        handler.wfile.write.side_effect = ConnectionAbortedError()
        serve.Handler._send(handler,200,b'page image','image/png')
        handler.wfile.write.assert_called_once_with(b'page image')


if __name__ == '__main__':
    unittest.main()
