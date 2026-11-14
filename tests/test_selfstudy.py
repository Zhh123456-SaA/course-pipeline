"""自主导入、学习与笔记：全程临时库，不调用模型。"""
import os
import sys
import tempfile
import unittest
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.request
import urllib.error
from urllib.parse import urlencode, urlsplit, parse_qs, unquote
from unittest.mock import patch
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
os.environ.setdefault('PYTHONIOENCODING', 'utf-8')
import selfstudy as S
import serve as V
import workbench as W
import study
import selfstudy_ui as UI
from ledger import load_json, atomic_write_json

sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def pdf_bytes(text='Hello cell membrane'):
    """真正可渲染的单页 PDF，避免依赖外网/用户材料。"""
    stream = ('BT /F1 18 Tf 30 150 Td (' + text + ') Tj ET').encode('ascii')
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream']
    out = bytearray(b'%PDF-1.4\n'); offsets = [0]
    for n, obj in enumerate(objects, 1):
        offsets.append(len(out)); out.extend(f'{n} 0 obj\n'.encode() + obj + b'\nendobj\n')
    xref = len(out)
    out.extend(f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode())
    for off in offsets[1:]:
        out.extend(f'{off:010d} 00000 n \n'.encode())
    out.extend(f'trailer\n<< /Root 1 0 R /Size {len(objects)+1} >>\nstartxref\n{xref}\n%%EOF'.encode())
    return bytes(out)


class SelfStudyTests(unittest.TestCase):
    def setUp(self):
        (PROJ / '.debug').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=PROJ / '.debug', ignore_cleanup_errors=True)
        self.lib = self.tmp.name
        self.root = Path(self.lib) / '自主学习'
        self.env = patch.dict(os.environ, COURSE_LIB=self.lib)
        self.env.start()
        self.no_ai = patch('engine.chat', side_effect=AssertionError('tests must not call paid model'))
        self.no_ai.start()

    def tearDown(self):
        self.no_ai.stop(); self.env.stop(); self.tmp.cleanup()

    def upload(self, filename='细胞膜.pdf', text='Hello cell membrane'):
        return S.import_file(self.lib, '自主学习', filename, pdf_bytes(text), '细胞生物学')

    def context(self, stem='细胞膜'):
        return dict(course='自主学习', lesson=f'自主学习:{stem}:{stem}:survey', page=1)

    def test_reject_paths(self):
        for name in ('../escape', 'C:escape', '_程序', '.obsidian', 'CON', 'x/y', 'aux.pdf', 'x.'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                S.course_dir(self.lib, name)

    def test_import_real_pdf_and_idempotent(self):
        self.assertTrue(self.upload()['ok'])
        snapshot = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertTrue(self.upload()['duplicate'])
        self.assertEqual(snapshot, {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        self.assertFalse((self.root / 'source').exists())
        data = load_json(str(self.root / '.ledger/pages/细胞膜.json'))
        self.assertIn('cell membrane', data['pages'][0]['text'])
        self.assertTrue(list((self.root / 'assets').rglob('*.png')))

    def test_collision_keeps_original(self):
        self.upload()
        manifest = (self.root / '.ledger/source.json').read_bytes()
        with self.assertRaisesRegex(ValueError, '同名'):
            self.upload(text='Different lecture')
        self.assertEqual(manifest, (self.root / '.ledger/source.json').read_bytes())

    def test_bad_file_not_published(self):
        for filename, raw in [('bad.pdf', b'invalid'), ('bad.exe', b'x'), ('bad.pdf', b'')]:
            with self.subTest(filename=filename), self.assertRaises(Exception):
                S.import_file(self.lib, '自主学习', filename, raw)
        self.assertFalse((self.root / '.ledger/source.json').exists())

    def test_same_page_different_lecture_image(self):
        self.upload(); self.upload('核糖体.pdf', 'Ribosome')
        a = V.page_image(self.lib, '自主学习', 1, '细胞膜')
        b = V.page_image(self.lib, '自主学习', 1, '核糖体')
        self.assertTrue(a and b and a != b)
        self.assertNotEqual(Path(a).read_bytes(), Path(b).read_bytes())
        self.assertEqual(V.page_image(self.lib, '自主学习', 1, '不存在'), '')
        atomic_write_json(str(self.root / '.ledger/kcs.json'), {'chapters':[
            {'id':'细胞膜','kcs':[{'id':'M.1','label':'膜结构','page':1}]},
            {'id':'核糖体','kcs':[{'id':'R.1','label':'核糖体结构','page':1}]}]})
        self.assertEqual([k['id'] for k in V.kcs_flat(self.lib, '自主学习', '核糖体')], ['R.1'])
        with patch('serve.read_region', side_effect=AssertionError('direct image must not use a second vision call')), \
                patch('serve.crop_region', wraps=V.crop_region) as crop, \
                patch('engine.available', return_value=(True, '')), \
                patch('engine.chat', return_value=('细胞膜是由磷脂与蛋白构成的结构。' * 5, {})) as chat, \
                patch('engine.strip_think', side_effect=lambda t:t):
            V.ask_once(self.lib, dict(self.context('核糖体'), question='是什么', rect=[0,0,30,30],
                                      channel='deepseek', session='image-test'))
            self.assertEqual(crop.call_args.kwargs['stem'], '核糖体')
            self.assertEqual(chat.call_args.kwargs['backend'], 'deepseek')
            self.assertEqual(len(chat.call_args.kwargs['images']), 1)

    def test_reader_and_workbench_entry(self):
        self.upload()
        html = S.render_reader(self.lib, '自主学习', '细胞膜')
        self.assertIn('data-lesson="自主学习:细胞膜:细胞膜:survey"', html)
        self.assertIn('study-note-save', html)
        self.assertIn('/assets/', html)
        data = W.home_data(self.lib)
        self.assertIn('/_more', W.render_home(data))
        self.assertIn('/_import', W.render_courses(data))
        self.assertIn('/_study/', W.render_course(data['courses'][0]))
        self.assertEqual(W._card_url(data['courses'][0]), '/_c/' + S.quote('自主学习', safe=''))

    def test_notes_reload_conflict_and_idempotence(self):
        self.upload(); ctx = self.context()
        first = S.get_note(self.lib, ctx)
        req = dict(ctx, title='膜结构', text='我的理解\n[[细胞]]', revision=first['revision'])
        saved = S.save_note(self.lib, req)
        self.assertTrue(saved['ok'])
        path = self.root / '.ledger/learning_notes.json'
        before = path.read_bytes()
        self.assertTrue(S.save_note(self.lib, dict(req, revision=saved['revision']))['ok'])
        self.assertEqual(before, path.read_bytes())
        resume = W.home_data(self.lib)['resume']
        self.assertEqual(resume['event'], 'note')
        parsed = urlsplit(resume['url'])
        self.assertEqual(unquote(parsed.path), '/_study/自主学习/细胞膜')
        self.assertEqual(parsed.fragment, 'p1')
        self.assertEqual(parse_qs(parsed.query), {'lesson': [ctx['lesson']]})
        # 首次只写笔记、还没问过 AI 时，study.json 没这节，继续入口也必须可打开。
        self.assertIn('study-note-save', S.render_reader(self.lib, '自主学习', '细胞膜',
                                                       lesson=parse_qs(parsed.query)['lesson'][0]))
        self.assertEqual(S.get_note(self.lib, ctx)['note']['text'], req['text'])
        self.assertTrue(S.save_note(self.lib, dict(req, text='stale'))['conflict'])
        self.assertEqual(before, path.read_bytes())
        with self.assertRaises(ValueError):
            S.get_note(self.lib, dict(ctx, page=99))

    def test_sync_preserves_handwriting_and_exports_dialog(self):
        self.upload(); ctx = self.context()
        S.save_note(self.lib, dict(ctx, title='细胞膜', text='自己的理解', revision=S.get_note(self.lib, ctx)['revision']))
        study.append_ladder(str(self.root), ctx['lesson'], 1, '是什么', '这是一条已保存的解释', tid='one')
        S.sync_notes(self.lib, '自主学习')
        note = self.root / 'notes/_自主学习笔记.md'
        text = note.read_text(encoding='utf-8')
        self.assertIn('自己的理解', text)
        self.assertIn('第 1 页', text)
        self.assertIn('已保存的解释', (self.root / 'notes/细胞膜.md').read_text(encoding='utf-8'))
        note.write_text(text + '\n我的手写区域不能覆盖\n', encoding='utf-8')
        S.sync_notes(self.lib, '自主学习')
        before = note.read_bytes()
        self.assertIn('我的手写区域不能覆盖', note.read_text(encoding='utf-8'))
        S.sync_notes(self.lib, '自主学习')
        self.assertEqual(before, note.read_bytes())

    def test_ingest_rebuilds_imported_assets(self):
        self.upload()
        png = next((self.root / 'assets').rglob('*.png')); png.unlink()
        r = subprocess.run([sys.executable, str(PROJ / 'run.py'), '--course', '自主学习', 'ingest'],
                           env=dict(os.environ), capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stdout+r.stderr)
        self.assertTrue(png.exists())
        self.assertTrue(load_json(str(self.root / '.ledger/source.json'))['sources']['细胞膜']['imported'])

    def test_ai_draft_only_uses_current_source_and_no_save(self):
        self.upload(); self.upload('核糖体.pdf', 'Ribosome private other lecture')
        with patch('engine.chat', return_value=('关键概念：磷脂双层。', {'model': 'fake-test'})) as chat, \
                patch('engine.strip_think', side_effect=lambda t:t):
            result = S.draft(self.lib, dict(self.context(), page_text='forged client evidence'))
        self.assertIn('待核对', result['text'])
        prompt = chat.call_args.args[1]
        self.assertIn('cell membrane', prompt)
        self.assertNotIn('private other lecture', prompt)
        self.assertNotIn('forged client evidence', prompt)
        self.assertFalse((self.root / '.ledger/learning_notes.json').exists())

    def test_scripts_parse(self):
        self.upload()
        html = S.render_reader(self.lib, '自主学习', '细胞膜')
        scripts = re.findall(r'<script>(.*?)</script>', html, re.S) + [UI.IMPORT_JS]
        for i, script in enumerate(scripts):
            path = Path(self.lib) / f'block{i}.js';path.write_text(script, encoding='utf-8')
            r = subprocess.run(['node', '--check', str(path)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_notes_script_preserves_edits_and_ai_is_draft(self):
        script = Path(self.lib) / 'notes.js'
        script.write_text(UI.NOTES_JS, encoding='utf-8')
        r = subprocess.run(['node', str(PROJ / 'tests/test_selfstudy_notes.mjs'), str(script)],
                           capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_http_upload_status_reader_and_origin(self):
        server = V.make_server(self.lib, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True);thread.start()
        base = 'http://127.0.0.1:' + str(server.server_port)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def request(path, data=None, origin=None):
            headers={'Content-Type':'application/octet-stream'}
            if origin: headers['Origin']=origin
            req=urllib.request.Request(base+path, data=data, headers=headers)
            for attempt in range(4):
                try:
                    with opener.open(req, timeout=15) as r:return r.status, r.read()
                except urllib.error.HTTPError: raise
                except OSError:
                    if attempt==3:raise
                    time.sleep(.1)
        try:
            self.assertIn('import-files', request('/_import')[1].decode())
            q = urlencode(dict(course='自主学习', filename='细胞膜.pdf', group='细胞生物学'))
            status, raw = request('/api/study-import?'+q, pdf_bytes())
            self.assertEqual(status, 202)
            job = json.loads(raw)['job']
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                j=json.loads(request('/api/study-import?job='+job)[1])
                if j.get('state')!='running':break
                time.sleep(.05)
            self.assertEqual(j['state'], 'done', j)
            self.assertIn('study-note-save', request(j['url'])[1].decode())
            with self.assertRaises(urllib.error.HTTPError) as err:
                request('/api/study-note-sync', b'{}', 'https://untrusted.example')
            self.assertEqual(err.exception.code, 403)
            with self.assertRaises(urllib.error.HTTPError) as err:
                request('/api/study-import?'+q, b'')
            self.assertEqual(err.exception.code, 413)
        finally:
            server.shutdown();server.server_close();thread.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
