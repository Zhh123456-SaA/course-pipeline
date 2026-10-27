"""Ordinary Chat handoff: isolated evidence, no models, immutable imports."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import chatgpt_chat as C
import engine
from ledger import atomic_write_json, load_json
import practice
import study
REAL_RUN = subprocess.run


class ChatHandoffTests(unittest.TestCase):
    def setUp(self):
        debug = PROJ / '.debug' / 'chatgpt-tests'
        debug.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=debug, ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.lib = Path(self.tmp.name)
        self.root = self.lib / 'physics'
        (self.root / 'assets' / 'motion').mkdir(parents=True)
        from PIL import Image
        im = Image.new('RGB', (200, 100), 'white')
        for x in range(100):
            for y in range(100):
                im.putpixel((x, y), (255, 0, 0))
        im.save(self.root / 'assets' / 'motion' / 'p001.png')
        atomic_write_json(str(self.root / '.ledger' / 'source.json'),
                          {'sources': {'motion': {'slug': 'motion', 'sha256': 'a' * 64}}})
        self.pages = self.root / '.ledger' / 'pages' / 'motion.json'
        atomic_write_json(str(self.pages), {'pages': [{'no': 1, 'text': 'SOURCE-PAGE-ONE', 'image': 'p001.png'},
                                                     {'no': 2, 'text': 'PRIVATE-PAGE-TWO'}]})
        self.ctx = {'course': 'physics', 'lesson': 'physics:motion:motion:survey',
                    'page': 1, 'tid': 'selected-thread', 'question': 'Explain the red part'}
        study.append_ladder(str(self.root), self.ctx['lesson'], 1, 'previous question', 'selected history', tid='selected-thread')
        study.append_ladder(str(self.root), self.ctx['lesson'], 1, 'private', 'PRIVATE-OTHER-THREAD', tid='other')
        self.notes = self.root / '.ledger' / 'learning_notes.json'
        atomic_write_json(str(self.notes), {'private': 'PRIVATE-HUMAN-NOTE'})
        self.original = self.root / 'source' / 'original.pdf'
        self.original.parent.mkdir()
        self.original.write_bytes(b'original-read-only-evidence')
        for guard in [patch.dict(os.environ, COURSE_LIB=str(self.lib)),
                      patch.object(engine, 'client', side_effect=AssertionError('paid text forbidden')),
                      patch.object(engine, 'vision_client', side_effect=AssertionError('paid vision forbidden')),
                      patch('subprocess.run', side_effect=AssertionError('Codex forbidden')),
                      patch('urllib.request.urlopen', side_effect=AssertionError('network forbidden'))]:
            guard.start()
            self.addCleanup(guard.stop)

    def prepare(self, **extra):
        return C.prepare(str(self.lib), {**self.ctx, **extra})

    def files(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_prepare_uses_only_selected_evidence_and_is_idempotent(self):
        one = self.prepare()
        before = self.files()
        two = self.prepare()
        self.assertEqual(one, two)
        self.assertEqual(before, self.files())
        self.assertIn('SOURCE-PAGE-ONE', one['prompt'])
        self.assertIn('selected history', one['prompt'])
        for private in ['PRIVATE-PAGE-TWO', 'PRIVATE-OTHER-THREAD', 'PRIVATE-HUMAN-NOTE']:
            self.assertNotIn(private, one['prompt'])
        self.assertIn('普通 Chat', one['prompt'])
        self.assertIn('不要切换', one['prompt'])
        self.assertEqual(one['state'], 'prepared')
        self.assertEqual(len(one['attachments']), 1)
        self.assertFalse((self.lib / '_费用' / '.ledger' / 'billing.json').exists())

    def test_selected_image_is_cropped_locally_and_restorable(self):
        job = self.prepare(rect=[0, 0, 50, 100])
        raw, mime, name = C.attachment(str(self.lib), 'physics', job['id'], 0)
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as im:
            self.assertEqual(im.size, (100, 100))
            self.assertEqual(im.getpixel((99, 99)), (255, 0, 0))
        self.assertEqual(mime, 'image/png')
        self.assertTrue(name.endswith('.png'))
        self.assertEqual(C.read(str(self.lib), 'physics', job['id'])['attachments'], job['attachments'])
        self.assertNotIn('raw_base64', json.dumps(job))

    def test_nonzero_origin_uses_existing_xy_width_height_contract(self):
        job = self.prepare(rect=[25, 25, 50, 50])
        from PIL import Image
        with Image.open(io.BytesIO(C.attachment(str(self.lib), 'physics', job['id'], 0)[0])) as im:
            self.assertEqual(im.size, (100, 50))
            self.assertEqual(im.getpixel((0, 0)), (255, 0, 0))
            self.assertEqual(im.getpixel((99, 49)), (255, 255, 255))

    def test_plain_answer_import_is_saved_once_without_overwriting_personal_notes(self):
        job = self.prepare()
        payload = {'course': 'physics', 'id': job['id'], 'answer': 'This is the explanation.', 'images_attached': True}
        note = self.notes.read_bytes()
        result = C.import_answer(str(self.lib), payload)
        self.assertTrue(result['saved'])
        self.assertIn('待核对', result['text'])
        self.assertIn('用户确认', result['visual_context']['msg'])
        self.assertFalse(result['visual_context']['ok'])
        before = self.files()
        C.import_answer(str(self.lib), payload)
        self.assertEqual(before, self.files())
        self.assertEqual(self.notes.read_bytes(), note)
        self.assertEqual(self.original.read_bytes(), b'original-read-only-evidence')
        selected = next(t for t in study.threads_of(str(self.root), self.ctx['lesson']) if t['tid'] == self.ctx['tid'])
        self.assertEqual(len(selected['turns']), 2)
        with self.assertRaises(ValueError):
            C.import_answer(str(self.lib), {**payload, 'answer': 'Overwrite first answer'})
        self.assertEqual(before, self.files())

    def test_material_changes_refuse_import_without_any_new_write(self):
        job = self.prepare()
        data = load_json(str(self.pages))
        data['pages'][0]['text'] = 'CHANGED-SOURCE'
        atomic_write_json(str(self.pages), data)
        before = self.files()
        with self.assertRaises(ValueError):
            C.import_answer(str(self.lib), {'course': 'physics', 'id': job['id'], 'answer': 'old answer'})
        self.assertEqual(before, self.files())

    def test_task_reopen_restores_images_from_existing_turn_ledger(self):
        import serve
        job = self.prepare()
        result = C.import_answer(str(self.lib), {'course': 'physics', 'id': job['id'], 'answer': 'The direction points left.'})
        data_url = 'data:image/png;base64,' + base64.b64encode((self.root / 'assets' / 'motion' / 'p001.png').read_bytes()).decode('ascii')
        uploaded = serve.find_question_image(str(self.lib), {'course': 'physics', 'lesson': result['lesson'],
            'page': 1, 'tid': result['tid'], 'concept': result['question'], 'answer_key': result['answer_key'],
            'mode': 'import-subscription', 'manual': True, 'data_url': data_url})
        before = self.files()
        restored = C.read(str(self.lib), 'physics', job['id'])
        self.assertEqual(len(restored['result_images']), 1)
        for key in ('sha1', 'src', 'origin', 'question', 'answer_key', 'notes'):
            self.assertEqual(restored['result_images'][0][key], uploaded['images'][0][key])
        self.assertEqual(before, self.files())

    def test_draft_and_quiz_never_change_human_answers_or_mastery(self):
        for kind in ('note', 'quiz', 'guide'):
            job = self.prepare(kind=kind)
            reply = C.import_answer(str(self.lib), {'course': 'physics', 'id': job['id'], 'answer': kind + ' output'})
            self.assertTrue(reply['saved'])
        self.assertEqual(load_json(str(self.notes)), {'private': 'PRIVATE-HUMAN-NOTE'})
        data = study.load_study(str(self.root))
        self.assertFalse(data['lessons'][self.ctx['lesson']].get('answers'))
        self.assertFalse(data['lessons'][self.ctx['lesson']].get('grades'))

    def test_invalid_target_and_rect_are_rejected_before_write(self):
        for extra in ({'course': '../physics'}, {'lesson': 'other:motion:motion:survey'},
                      {'page': True}, {'page': 999}, {'rect': [50, 0, 0, 100]},
                      {'rect': [0, 0, 101, 100]}, {'rect': [0, 0, float('nan'), 100]}):
            before = self.files()
            with self.assertRaises(ValueError):
                self.prepare(**extra)
            self.assertEqual(before, self.files())

    def practice_attempt(self):
        raw = (self.root / 'assets' / 'motion' / 'p001.png').read_bytes()
        return practice.Service(str(self.lib)).submit({'course': 'physics', 'page_file': 'calculation.excalidraw.md',
            'title': 'Synthetic calculation', 'question': 'Solve 2x=4.', 'source': {},
            'original': 'immutable original ink', 'answer': base64.b64encode(raw).decode('ascii')})

    def review(self):
        return {'verdict': 'issue', 'transcript': '2x=4; x=3', 'summary': 'The division is incorrect.', 'uncertainty': '',
                'issues': [{'location': 'line 2', 'observed': 'x=3', 'reason': '4/2=2', 'hint': 'Recalculate 4/2'}],
                'steps': [{'number': 1, 'location': 'line 1', 'written': '2x=4', 'status': 'correct', 'reason': 'Given condition', 'hint': '', 'depends_on': None},
                          {'number': 2, 'location': 'line 2', 'written': 'x=3', 'status': 'incorrect', 'reason': '4/2=2', 'hint': 'Recalculate', 'depends_on': None}],
                'first_error_step': 2}

    def test_pad_default_only_saves_snapshot_then_chat_import_preserves_original(self):
        row = self.practice_attempt()
        self.assertEqual(row['state'], 'awaiting_chat')
        before_original = (self.root / row['snapshot'] / 'original.excalidraw.md').read_bytes()
        job = C.prepare(str(self.lib), {'kind': 'practice', 'course': 'physics', 'attempt_id': row['id']})
        self.assertIn('Solve 2x=4.', job['prompt'])
        self.assertEqual(job['attachments'][0]['name'], 'answer.png')
        payload = {'course': 'physics', 'id': job['id'], 'answer': '```json\n' + json.dumps(self.review()) + '\n```'}
        before = self.files()
        with self.assertRaises(ValueError):
            C.import_answer(str(self.lib), payload)
        self.assertEqual(before, self.files())
        C.import_answer(str(self.lib), {**payload, 'images_attached': True})
        saved = practice.read_ledger(self.root / '.ledger' / 'practice.json')['attempts'][row['id']]
        self.assertEqual(saved['state'], 'done')
        self.assertEqual(saved['result']['first_error_step'], 2)
        self.assertEqual(saved['channel'], 'chatgpt-chat-user-handoff')
        self.assertEqual((self.root / row['snapshot'] / 'original.excalidraw.md').read_bytes(), before_original)
        before = self.files()
        C.import_answer(str(self.lib), {**payload, 'images_attached': True})
        self.assertEqual(before, self.files())

    def test_invalid_step_review_leaves_attempt_pending(self):
        row = self.practice_attempt()
        job = C.prepare(str(self.lib), {'kind': 'practice', 'course': 'physics', 'attempt_id': row['id']})
        invalid = self.review()
        invalid['first_error_step'] = 1
        before = self.files()
        with self.assertRaises(ValueError):
            C.import_answer(str(self.lib), {'course': 'physics', 'id': job['id'],
                                           'answer': json.dumps(invalid), 'images_attached': True})
        self.assertEqual(before, self.files())
        self.assertEqual(practice.read_ledger(self.root / '.ledger' / 'practice.json')['attempts'][row['id']]['state'], 'awaiting_chat')

    def test_imported_guide_is_restored_only_for_matching_page_version(self):
        job = self.prepare(kind='guide')
        C.import_answer(str(self.lib), {'course': 'physics', 'id': job['id'], 'answer': 'Plain language guide'})
        self.assertIn('Plain language guide', C.guide_for(str(self.lib), self.ctx)['text'])
        data = load_json(str(self.pages))
        data['pages'][0]['text'] = 'a new evidence version'
        atomic_write_json(str(self.pages), data)
        self.assertIsNone(C.guide_for(str(self.lib), self.ctx))

    def test_routes_reject_foreign_sites_and_remote_clients(self):
        class Handler:
            library_root = str(self.lib)
            client_address = ('127.0.0.1', 1234)
            headers = {'Host': '127.0.0.1:8021', 'Content-Type': 'application/json'}
            def _json(self, data, code=200):
                self.result, self.status = data, code
        for headers, address in [({'Origin': 'https://other.invalid'}, '127.0.0.1'),
                                 ({'Content-Type': 'text/plain'}, '127.0.0.1'),
                                 ({}, '192.0.2.1'), ({'Host': 'attacker.invalid:8021'}, '127.0.0.1')]:
            h = Handler()
            h.headers = {**h.headers, **headers}
            h.client_address = (address, 1234)
            before = self.files()
            self.assertTrue(C.route(h, 'POST', '/api/chatgpt-prepare'))
            self.assertEqual(h.status, 403)
            self.assertEqual(before, self.files())

    @unittest.skipUnless(os.environ.get('PLAYWRIGHT_NODE_MODULES'), 'set PLAYWRIGHT_NODE_MODULES for browser acceptance')
    def test_real_browser_prepare_draft_restore_import_and_practice(self):
        import serve
        atomic_write_json(str(self.notes), {'version': 1, 'sources': {'motion': {'1': {'title': 'My note', 'text': 'PRIVATE-HUMAN-NOTE'}}}})
        original_note = self.notes.read_bytes()
        row = self.practice_attempt()
        server = serve.make_server(str(self.lib), host='127.0.0.1', port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            output = PROJ / '.debug' / 'chat-checks'
            output.mkdir(parents=True, exist_ok=True)
            result = REAL_RUN(['node', str(PROJ / 'tests' / 'test_chatgpt_browser.mjs'),
                               f'http://127.0.0.1:{server.server_port}', str(output), row['id']],
                              capture_output=True, text=True, encoding='utf-8', timeout=100)
            self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-6000:])
            self.assertEqual(self.notes.read_bytes(), original_note)
            self.assertEqual(self.original.read_bytes(), b'original-read-only-evidence')
            self.assertFalse((self.lib / '_费用' / '.ledger' / 'billing.json').exists())
            self.assertEqual(practice.read_ledger(self.root / '.ledger' / 'practice.json')['attempts'][row['id']]['state'], 'done')
            (output / 'browser-result.txt').write_text(result.stdout, encoding='utf-8')
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
