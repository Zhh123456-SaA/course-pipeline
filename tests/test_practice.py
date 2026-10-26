"""USB practice: temporary libraries and fake reviewers only."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import urllib.error
from unittest.mock import patch

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
from PIL import Image
import practice as P


def png():
    stream = io.BytesIO()
    Image.new('RGB', (64, 64), 'white').save(stream, 'PNG')
    return base64.b64encode(stream.getvalue()).decode()


def payload(**kwargs):
    return dict(course='物理', page_file='手写/第一页.excalidraw.md',
                title='动量题', question='题面与作答在同一页',
                source={'pdf': '习题.pdf', 'page': 3},
                original='original ink', answer=png(), **kwargs)


RESULT = dict(verdict='issue', transcript='2x=4, x=3',
              summary='最后一步除法有误', uncertainty='',
              issues=[dict(location='最后一行', observed='x=3',
                           reason='4 除以 2 不等于 3', hint='重新算一次 4÷2')])


class PracticeTests(unittest.TestCase):
    def setUp(self):
        (PROJ / '.debug').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=PROJ / '.debug', ignore_cleanup_errors=True)
        self.lib = Path(self.temp.name)
        self.env = patch.dict(os.environ, COURSE_LIB=str(self.lib))
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def wait(self, service, row):
        for _ in range(100):
            row = service.get(row['course'], row['id'])
            if row['state'] in ('done', 'failed'):
                return row
            time.sleep(.01)
        self.fail('worker did not finish')

    def test_snapshot_written_before_review_and_source_untouched(self):
        source = self.lib / '物理/source/keep.pdf'
        source.parent.mkdir(parents=True)
        source.write_bytes(b'keep')
        def review(job, directory):
            self.assertEqual((directory / 'original.excalidraw.md').read_text('utf-8'), 'original ink')
            self.assertTrue((directory / 'answer.png').read_bytes().startswith(b'\x89PNG'))
            self.assertEqual(service.get(job['course'], job['id'])['state'], 'running')
            return RESULT
        service = P.Service(str(self.lib), review)
        row = self.wait(service, service.submit(payload()))
        self.assertEqual(row['state'], 'done')
        self.assertEqual(row['result'], RESULT)
        self.assertEqual(source.read_bytes(), b'keep')

    def test_duplicate_completed_content_is_byte_idempotent(self):
        calls = []
        service = P.Service(str(self.lib), lambda *args: calls.append(1) or RESULT)
        row = self.wait(service, service.submit(payload()))
        before = {str(p.relative_to(self.lib)): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()}
        self.assertEqual(service.submit(payload())['id'], row['id'])
        self.assertEqual(calls, [1])
        self.assertEqual(before, {str(p.relative_to(self.lib)): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()})

    def test_changed_question_and_ink_have_separate_attempts(self):
        service = P.Service(str(self.lib), lambda *args: RESULT)
        first = self.wait(service, service.submit(payload()))
        changed = payload(); changed['question'] = '另一道题'
        second = self.wait(service, service.submit(changed))
        changed['original'] = 'corrected ink'
        third = self.wait(service, service.submit(changed))
        self.assertEqual(len({first['id'], second['id'], third['id']}), 3)
        self.assertEqual(service.get(first['course'], first['id'])['original_sha256'], first['original_sha256'])

    def test_failed_attempt_is_preserved_and_only_explicit_retry_calls_model(self):
        calls = []
        def fail(*args):
            calls.append(1)
            raise RuntimeError('quota reached')
        service = P.Service(str(self.lib), fail)
        row = self.wait(service, service.submit(payload()))
        self.assertEqual(row['state'], 'failed')
        service.submit(payload())
        self.assertEqual(len(calls), 1)
        row = self.wait(service, service.submit(dict(payload(), retry=True)))
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(row['failures']), 2)

    def test_restart_keeps_results_without_a_model_call(self):
        service = P.Service(str(self.lib), lambda *args: RESULT)
        row = self.wait(service, service.submit(payload()))
        recovered = P.Service(str(self.lib), lambda *args: self.fail('must not call model'))
        self.assertEqual(recovered.get(row['course'], row['id'])['result'], RESULT)

    def test_busy_duplicate_reuses_job_and_other_job_cannot_spend_quota(self):
        release = threading.Event()
        service = P.Service(str(self.lib), lambda *args: release.wait(3) and RESULT)
        try:
            first = service.submit(payload())
            self.assertEqual(service.submit(payload())['id'], first['id'])
            other = payload(); other['title'] = '另一题'
            with self.assertRaises(P.Busy):
                service.submit(other)
        finally:
            release.set()
        self.wait(service, first)

    def test_reject_path_traversal_and_bad_images_without_writing(self):
        service = P.Service(str(self.lib), lambda *args: self.fail('must not run'))
        for key, value in [('course', '../escape'), ('course', '_程序'),
                           ('answer', base64.b64encode(b'not an image').decode()),
                           ('answer', '!not base64!'), ('question_image', 'bad')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                service.submit(dict(payload(), **{key: value}))
        self.assertFalse((self.lib / '物理/.ledger/practice.json').exists())

    def test_bad_model_result_is_not_a_pass(self):
        service = P.Service(str(self.lib), lambda *args: dict(RESULT, verdict='mastered'))
        row = self.wait(service, service.submit(payload()))
        self.assertEqual(row['state'], 'failed')
        self.assertNotIn('result', row)

    def test_subscription_only_command_and_environment(self):
        env = P.subscription_env(dict(os.environ, OPENAI_API_KEY='secret', CODEX_API_KEY='secret', OPENAI_BASE_URL='other'))
        self.assertNotIn('OPENAI_API_KEY', env)
        self.assertNotIn('CODEX_API_KEY', env)
        self.assertNotIn('OPENAI_BASE_URL', env)
        args = P.codex_command('codex.exe', self.lib, self.lib / 'result.json', 'gpt-6.1-sol')
        text = ' '.join(map(str, args))
        for required in ['--ignore-user-config', 'forced_login_method="chatgpt"',
                         '--sandbox read-only', '--output-schema', '--ephemeral',
                         'model_provider="openai"', 'shell_tool=false', 'multi_agent=false']:
            self.assertIn(required, text)
        self.assertNotIn('dangerously', text)

    def test_api_login_is_refused_without_starting_inference(self):
        completed = subprocess.CompletedProcess([], 0, 'Logged in using an API key', '')
        with patch('practice.subprocess.run', return_value=completed) as run:
            with self.assertRaisesRegex(RuntimeError, 'ChatGPT'):
                P.ensure_subscription('codex.exe')
        self.assertEqual(run.call_count, 1)

    def test_http_pairing_limits_and_valid_usb_submission(self):
        import serve
        server = serve.make_server(str(self.lib), host='127.0.0.1', port=0)
        service = P.Service(str(self.lib), lambda *args: RESULT)
        key = str(self.lib.resolve())
        P._services[key] = service
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = 'http://127.0.0.1:' + str(server.server_address[1])
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            request = urllib.request.Request(base + '/api/practice-submit', data=b'{}', headers={'Authorization': 'Bearer wrong'})
            with self.assertRaises(urllib.error.HTTPError) as caught:
                opener.open(request)
            self.assertEqual(caught.exception.code, 403)
            self.assertFalse((self.lib / '物理').exists())
            request = urllib.request.Request(base + '/api/practice-status', headers={'Authorization': 'Bearer ' + P.token(self.lib)})
            with opener.open(request) as response:
                self.assertEqual(json.load(response)['library_id'], P.library_id(self.lib))
            self.assertNotEqual(P.library_id(self.lib), P.library_id(self.lib / 'other'))
            request = urllib.request.Request(base + '/api/practice-submit', data=json.dumps(payload()).encode(),
                                             headers={'Authorization': 'Bearer ' + P.token(self.lib)})
            with opener.open(request) as response:
                row = json.load(response)['job']
            row = self.wait(service, row)
            request = urllib.request.Request(base + '/api/practice-job?course=' + urllib.parse.quote('物理') + '&id=' + row['id'],
                                             headers={'Authorization': 'Bearer ' + P.token(self.lib)})
            with opener.open(request) as response:
                self.assertEqual(json.load(response)['job']['result']['verdict'], 'issue')
            with opener.open(base + '/_practice') as response:
                self.assertIn('动量题', response.read().decode('utf-8'))
        finally:
            server.shutdown(); server.server_close(); thread.join(3)
            P._services.pop(key, None)

    def test_interrupted_job_becomes_failed_without_automatic_retry(self):
        path = self.lib / '物理/.ledger/practice.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'schema': 1, 'attempts': {'a' * 64: dict(payload(), id='a' * 64, state='running')}}), 'utf-8')
        service = P.Service(str(self.lib), lambda *args: self.fail('must not retry'))
        self.assertEqual(service.get('物理', 'a' * 64)['state'], 'failed')

    def test_corrupt_ledger_is_never_overwritten(self):
        path = self.lib / '物理/.ledger/practice.json'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'broken ledger')
        service = P.Service(str(self.lib), lambda *args: self.fail('must not run'))
        with self.assertRaises(ValueError):
            service.submit(payload())
        self.assertEqual(path.read_bytes(), b'broken ledger')

    def test_corrupt_usb_pairing_is_preserved_instead_of_silently_rotated(self):
        path = self.lib / '.pad-practice.json'
        path.write_text('{"token": "broken"}', 'utf-8')
        with self.assertRaises(ValueError):
            P.token(self.lib)
        self.assertEqual(path.read_text('utf-8'), '{"token": "broken"}')

    def test_desktop_launch_finds_installed_codex_without_app_specific_path(self):
        exe = self.lib / 'OpenAI/Codex/bin/version/codex.exe'
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b'fixture')
        with patch('practice.shutil.which', return_value=None), patch.dict(os.environ, LOCALAPPDATA=str(self.lib)):
            self.assertEqual(P.find_codex(), str(exe))

    def test_display_time_uses_shanghai_even_if_host_time_zone_differs(self):
        self.assertEqual(P.local_time('2026-10-26T08:51:03+00:00'), '2026-10-26 16:51')

    def test_invalid_non_ascii_authorization_is_refused(self):
        self.assertFalse(P.authorized(self.lib, 'Bearer 非法口令'))
        self.assertTrue(P.authorized(self.lib, 'Bearer ' + P.token(self.lib)))

    def test_unbound_answer_or_question_number_cannot_start_review(self):
        service = P.Service(str(self.lib), lambda *args: self.fail('no question must not call model'))
        data = dict(payload(), question='  ', title='第 5 题', source={})
        with self.assertRaisesRegex(ValueError, '原题'):
            service.submit(data)
        self.assertFalse((self.lib / '物理/.ledger/practice.json').exists())

    def test_imported_pdf_page_binds_original_without_retyping_question(self):
        service = P.Service(str(self.lib), lambda *args: RESULT)
        data = dict(payload(), question='', source={'file': '附件/题集.pdf', 'page': 3})
        row = self.wait(service, service.submit(data))
        self.assertEqual(row['source'], data['source'])
        self.assertEqual(row['state'], 'done')
        for page in (0, -1, True, '3'):
            bad = dict(data, source={'file': '附件/题集.pdf', 'page': page})
            with self.subTest(page=page), self.assertRaisesRegex(ValueError, '原题'):
                service.submit(bad)

    def test_separate_question_image_binds_original_without_retyping(self):
        service = P.Service(str(self.lib), lambda *args: RESULT)
        data = dict(payload(), question='', source={}, question_image=png())
        row = self.wait(service, service.submit(data))
        self.assertEqual(row['state'], 'done')
        self.assertTrue((self.lib / '物理' / row['snapshot'] / 'question.png').is_file())

    def test_render_escapes_untrusted_titles_and_keeps_pending_as_pending(self):
        service = P.Service(str(self.lib), lambda *args: RESULT)
        data = payload(); data['title'] = '<script>alert(1)</script>'
        self.wait(service, service.submit(data))
        html = P.render_page(str(self.lib))
        self.assertIn('&lt;script&gt;', html)
        self.assertNotIn('<script>alert', html)
        self.assertIn('不是掌握证明', html)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    unittest.main()
