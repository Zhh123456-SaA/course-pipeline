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
                           reason='4 除以 2 不等于 3', hint='重新算一次 4÷2')],
              steps=[dict(number=1, location='第一行', written='2x=4', status='correct',
                          reason='题设等式保持正确', hint='', depends_on=None),
                     dict(number=2, location='第二行', written='x=3', status='incorrect',
                          reason='除法错误', hint='重新计算4÷2', depends_on=None)],
              first_error_step=2)


class PracticeTests(unittest.TestCase):
    def setUp(self):
        (PROJ / '.debug').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=PROJ / '.debug', ignore_cleanup_errors=True)
        self.lib = Path(self.temp.name)
        self.env = patch.dict(os.environ, COURSE_LIB=str(self.lib))
        self.env.start()
        self.no_subscription = patch('codex_cli._execute', side_effect=AssertionError('real subscription forbidden'))
        self.no_subscription.start()

    def tearDown(self):
        self.no_subscription.stop()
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

    def test_deepseek_worker_keeps_source_and_paid_receipt_even_on_failure(self):
        import ai_config
        import engine
        import billing
        with patch.object(ai_config, 'credential', return_value=('sk-synthetic-test', 'fixture')):
            ai_config.save(self.lib, {'backend': 'deepseek'})
        def reviewer(*args):
            self.assertEqual(engine.backend_of({}), 'deepseek')
            operation = billing.CURRENT.get()
            billing.reserve(self.lib, operation.id, 'text', ai_config.MODEL, 1000, operation.metadata)
            raise TimeoutError('synthetic')
        service = P.Service(str(self.lib), reviewer)
        row = self.wait(service, service.submit(payload()))
        self.assertEqual(row['state'], 'failed')
        self.assertEqual(row['channel'], 'deepseek')
        self.assertEqual(row['billing']['calls'], 1)
        self.assertEqual(row['billing']['uncertain_calls'], 1)
        self.assertIn('DeepSeek API', P.render_page(str(self.lib)))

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

    def calculation(self):
        return P.register_calculation(str(self.lib), '物理', source_name='题集.html', source_bytes=b'original html',
            qid='0911-1', title='运动方程', question_text='x=2t, y=2-t^2; 求速度',
            reference_text='v=(2,-2t), a=(0,-2)', worksheet_sha256='b' * 64)

    def test_calculation_reference_registration_preserves_source_and_is_idempotent(self):
        row = self.calculation()
        before = {str(p.relative_to(self.lib)): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()}
        self.assertEqual(self.calculation(), row)
        self.assertEqual(before, {str(p.relative_to(self.lib)): p.read_bytes() for p in self.lib.rglob('*') if p.is_file()})
        self.assertEqual(row['kind'], 'calculation')
        self.assertEqual((self.lib / '物理' / row['source_copy']).read_bytes(), b'original html')

    def test_registered_question_and_reference_are_frozen_with_submission(self):
        question = self.calculation()
        def review(job, directory):
            self.assertEqual(job['question'], question['question_text'])
            self.assertEqual(job['reference_answer'], question['reference_text'])
            return RESULT
        service = P.Service(str(self.lib), review)
        row = self.wait(service, service.submit(dict(payload(), question_id=question['id'], worksheet_sha256='b' * 64)))
        self.assertEqual(row['question_id'], question['id'])
        self.assertEqual(row['state'], 'done')

    def test_unknown_calculation_or_wrong_worksheet_cannot_call_model(self):
        question = self.calculation()
        service = P.Service(str(self.lib), lambda *args: self.fail('must not call model'))
        for qid, digest in [(question['id'], 'c' * 64), ('unknown', 'b' * 64)]:
            with self.assertRaises(ValueError):
                service.submit(dict(payload(), question_id=qid, worksheet_sha256=digest))

    def test_desktop_shows_full_reference_and_refreshes_only_when_data_changes(self):
        before = P.revision(str(self.lib))
        question = self.calculation()
        after = P.revision(str(self.lib))
        self.assertNotEqual(before, after)
        self.assertEqual(after, P.revision(str(self.lib)))
        html = P.render_page(str(self.lib), question['id'])
        self.assertIn('0911-1', html)
        self.assertIn('v=(2,-2t), a=(0,-2)', html)
        self.assertIn('参考答案与步骤', html)
        self.assertIn('/_practice/version', html)
        self.assertIn('电脑', html)

    def test_model_receives_only_bound_question_reference(self):
        work = self.lib / 'work'; work.mkdir()
        job = dict(id='test', title='计算题', question='求速度', source={}, reference_answer='v=(2,-2t)')
        def run(system, prompt, **kwargs):
            self.assertIn('v=(2,-2t)', prompt)
            for required in ('depends_on_error', 'first_error_step', '等价', '未写'):
                self.assertIn(required, prompt)
            self.assertEqual(kwargs['output_schema'], P.SCHEMA)
            return json.dumps(RESULT), {}
        with patch('codex_cli.run', side_effect=run), patch('practice.configured_model', return_value=None):
            self.assertEqual(P._codex_review('codex.exe', job, self.lib, work)['verdict'], 'issue')

    def test_step_review_keeps_correct_steps_and_distinguishes_carried_errors(self):
        result = json.loads(json.dumps(RESULT))
        result['steps'].append(dict(number=3, location='第三行', written='2x=6',
            status='depends_on_error', reason='代入方法正确，数值沿用第2步错误', hint='先改第2步', depends_on=2))
        checked = P.checked_result(result)
        self.assertEqual(checked, result)
        self.assertEqual(checked['steps'][0]['written'], '2x=4')
        self.assertEqual(checked['first_error_step'], 2)

    def test_step_review_rejects_inconsistent_first_error_and_future_dependencies(self):
        for change in ('first_error', 'future_dependency', 'no_issue', 'no_steps', 'numbering', 'wrong_dependency'):
            result = json.loads(json.dumps(RESULT))
            if change == 'first_error': result['first_error_step'] = 1
            if change == 'future_dependency':
                result['steps'][0].update(status='depends_on_error', depends_on=2)
            if change == 'no_issue': result['verdict'] = 'no_issue'
            if change == 'no_steps': result.pop('steps')
            if change == 'numbering': result['steps'][0]['number'] = True
            if change == 'wrong_dependency':
                result['steps'].append(dict(number=3, location='第三行', written='2x=6',
                    status='depends_on_error', reason='沿用前错', hint='', depends_on=1))
            with self.subTest(change=change), self.assertRaises(ValueError):
                P.checked_result(result)

    def test_unclear_handwriting_is_not_a_wrong_step(self):
        result = dict(RESULT, verdict='unclear', issues=[], first_error_step=None,
            steps=[dict(number=1, location='第一行', written='[看不清]', status='unclear',
                reason='无法辨认指数', hint='请确认指数', depends_on=None)])
        self.assertEqual(P.checked_result(result), result)
        with self.assertRaises(ValueError):
            P.checked_result(dict(result, verdict='no_issue'))

    def test_partial_correct_work_is_not_marked_wrong_for_unwritten_parts(self):
        result = dict(RESULT, verdict='no_issue', issues=[], first_error_step=None,
            steps=RESULT['steps'][:1], summary='已写这一步正确；后续未写，尚未核对')
        self.assertEqual(P.checked_result(result), result)
        self.assertEqual(P.checked_result(dict(result, verdict='unclear', steps=[]))['steps'], [])

    def test_student_process_is_shown_before_collapsed_reference_solution(self):
        question = self.calculation()
        result = json.loads(json.dumps(RESULT))
        result['steps'][0]['written'] = '<img src=x onerror=alert(1)>'
        service = P.Service(str(self.lib), lambda *args: result)
        self.wait(service, service.submit(dict(payload(), question_id=question['id'], worksheet_sha256='b' * 64)))
        html = P.render_page(str(self.lib), question['id'])
        self.assertIn('逐步核对你的过程', html)
        self.assertIn('正确', html)
        self.assertIn('先看第 2 步', html)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', html)
        self.assertNotIn('<img src=x', html)
        self.assertLess(html.index('逐步核对你的过程'), html.index('参考答案与步骤'))
        self.assertIn('<details class="practice-reference">', html)
        self.assertNotIn('class="practice-reference" open', html)

    def test_legacy_feedback_is_preserved_without_inventing_step_judgments(self):
        service = P.Service(str(self.lib), lambda *args: RESULT)
        row = self.wait(service, service.submit(payload()))
        path = service.path(row['course'])
        data = P.read_ledger(path)
        data['attempts'][row['id']]['result'].pop('steps')
        data['attempts'][row['id']]['result'].pop('first_error_step')
        P.atomic_write_json(str(path), data)
        before = path.read_bytes()
        html = P.render_page(str(self.lib))
        self.assertIn('最后一行', html)
        self.assertNotIn('逐步核对你的过程', html)
        self.assertEqual(before, path.read_bytes())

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
