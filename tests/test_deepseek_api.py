"""Optional DeepSeek backend: isolated libraries and fake paid transport only."""
import sys
from pathlib import Path
import unittest
import base64
import http.client
import io
import json
import os
import tempfile
import threading
import subprocess
from unittest.mock import patch
from urllib.error import HTTPError

PROJECT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJECT / 'src'), str(PROJECT / 'vendor')]
import engine
import ai_config
import billing
import codex_cli
import deepseek_api


class DeepSeekRoutingTests(unittest.TestCase):
    def test_explicit_deepseek_is_a_distinct_backend(self):
        self.assertEqual(engine.backend_of({'channel': 'deepseek'}), 'deepseek')


class DeepSeekTests(unittest.TestCase):
    def setUp(self):
        (PROJECT / '.debug').mkdir(exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=PROJECT / '.debug', ignore_cleanup_errors=True)
        self.lib = temporary.name
        self.addCleanup(temporary.cleanup)
        for guard in [patch.dict(os.environ, COURSE_LIB=self.lib, DEEPSEEK_API_KEY='sk-synthetic-deepseek-test',
                                 LLM_API_KEY='', DSH_CREDENTIALS_PATH=str(Path(self.lib) / 'no-credentials')),
                      patch.object(ai_config, 'LEGACY_ENV', Path(self.lib) / 'no-env'),
                      patch.object(codex_cli, '_execute', side_effect=AssertionError('real subscription forbidden')),
                      patch('urllib.request.build_opener', side_effect=AssertionError('external network forbidden'))]:
            guard.start()
            self.addCleanup(guard.stop)
        self.reply = {'model': ai_config.MODEL, 'choices': [{'finish_reason': 'stop', 'message': {'content': 'Answer'}}],
                      'usage': {'prompt_tokens': 1000, 'prompt_cache_hit_tokens': 200,
                                'completion_tokens': 100, 'total_tokens': 1100}}

    def choose_deepseek(self):
        return ai_config.save(self.lib, {'backend': 'deepseek'})

    def test_existing_credentials_do_not_enable_paid_calls(self):
        self.assertEqual(engine.backend_of({}), 'codex')
        self.assertFalse(ai_config.path(self.lib).exists())
        self.assertTrue(ai_config.public()['deepseek_configured'])
        self.assertEqual(engine.backend_of({'channel': 'api'}), 'codex')
        with patch.object(codex_cli, 'run', return_value=('subscription', {})) as subscription:
            self.assertEqual(engine.chat('s', 'q')[0], 'subscription')
        subscription.assert_called_once()
        self.assertFalse(billing.path(self.lib).exists())

    def test_saved_default_routes_text_and_records_actual_usage(self):
        self.choose_deepseek()
        self.assertEqual(engine.model_name(), ai_config.MODEL)
        self.assertTrue(engine.available()[0])
        with patch.object(deepseek_api.Client, '_post', return_value=self.reply) as paid, \
             patch.object(codex_cli, 'run', side_effect=AssertionError('must not call subscription')):
            text, meta = engine.chat('system', 'question')
        self.assertEqual(text, 'Answer')
        self.assertEqual(meta['usage'], self.reply['usage'])
        paid.assert_called_once()
        self.assertEqual(paid.call_args.args[0], 'https://api.deepseek.com/chat/completions')
        self.assertEqual(paid.call_args.args[1]['thinking'], {'type': 'disabled'})
        self.assertAlmostEqual(billing.status(self.lib)['used_yuan'], .002408)

    def test_explicit_subscription_is_preserved_with_deepseek_default(self):
        self.choose_deepseek()
        for backend in ['codex', 'api']:
            with patch.object(codex_cli, 'run', return_value=('subscription', {})) as subscription:
                self.assertEqual(engine.chat('s', 'q', backend=backend)[0], 'subscription')
            subscription.assert_called_once()
        with patch.object(codex_cli, 'run', return_value=('subscription', {'model': 'gpt-fixture'})):
            self.assertEqual(engine.client('codex').chat('s', 'q').text, 'subscription')

    def test_json_mode_and_default_images_reach_same_paid_backend(self):
        self.choose_deepseek()
        from PIL import Image
        picture = io.BytesIO()
        Image.new('RGB', (80, 60), 'white').save(picture, format='PNG')
        self.reply['choices'][0]['message']['content'] = '{"answer": "verified fixture"}'
        with patch.object(deepseek_api.Client, '_post', return_value=self.reply) as paid:
            data, meta = engine.chat_json('system', 'question', images=[picture.getvalue()])
        self.assertEqual(data['answer'], 'verified fixture')
        self.assertEqual(meta['attempts'], 1)
        payload = paid.call_args.args[1]
        self.assertEqual(payload['response_format'], {'type': 'json_object'})
        self.assertIn('JSON', payload['messages'][0]['content'])
        self.assertEqual(payload['messages'][1]['content'][1]['type'], 'image_url')
        self.assertTrue(payload['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(len(billing._read(self.lib)['calls']), 1)

    def test_shared_batch_and_vision_clients_follow_saved_default(self):
        self.choose_deepseek()
        with patch.object(deepseek_api.Client, '_post', return_value=self.reply):
            response = engine.client().chat('system', 'question')
        self.assertEqual(response.usage['total_tokens'], 1100)
        self.assertEqual(engine.vision_client().model, ai_config.MODEL)
        self.assertEqual(engine.settings().vision.model, ai_config.MODEL)

    def test_failure_or_truncation_never_retries_or_switches(self):
        self.choose_deepseek()
        for error, code in [(TimeoutError('synthetic'), 'ai_timeout'),
                            (HTTPError(ai_config.BASE_URL, 402, 'private body', {}, None), 'ai_credit')]:
            with patch.object(deepseek_api.Client, '_post', side_effect=error) as paid, \
                 patch.object(codex_cli, 'run', side_effect=AssertionError('no fallback')):
                with self.assertRaises(type(error)) as caught:
                    engine.chat('s', 'q', retries=3)
            paid.assert_called_once()
            self.assertEqual(engine.error_report(caught.exception, stage='text')['code'], code)
        self.reply['choices'][0]['finish_reason'] = 'length'
        with patch.object(deepseek_api.Client, '_post', return_value=self.reply) as paid:
            with self.assertRaises(deepseek_api.ResponseError):
                engine.chat_json('s', 'q')
        paid.assert_called_once()
        self.assertEqual(billing._read(self.lib)['calls'][0]['status'], 'reserved')

    def test_budget_blocks_before_any_paid_transport(self):
        self.choose_deepseek()
        billing.set_opening(self.lib, {'amount': 20, 'confirmed': True})
        with patch.object(deepseek_api.Client, '_post', return_value=self.reply) as paid:
            with self.assertRaises(billing.BudgetError):
                engine.chat('s', 'q')
        paid.assert_not_called()

    def test_missing_key_is_actionable_and_does_not_activate(self):
        with patch.dict(os.environ, DEEPSEEK_API_KEY=''):
            with self.assertRaises(ai_config.ConfigError):
                self.choose_deepseek()
            self.assertFalse(ai_config.path().exists())
            with self.assertRaises(ai_config.ConfigError) as caught:
                engine.chat('s', 'q', backend='deepseek')
        self.assertEqual(engine.error_report(caught.exception, stage='text')['code'], 'ai_config')
        self.assertFalse(billing.path(self.lib).exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows user encryption')
    def test_key_is_encrypted_never_echoed_and_saves_idempotently(self):
        key = 'sk-synthetic-private-saved-key'
        result = ai_config.save(self.lib, {'backend': 'deepseek', 'api_key': key})
        before = ai_config.path().read_bytes()
        self.assertNotIn(key.encode(), before)
        self.assertNotIn(key, json.dumps(result))
        self.assertNotIn(key, json.dumps(ai_config.public()))
        self.assertEqual(ai_config.credential()[0], key)
        ai_config.save(self.lib, {'backend': 'deepseek', 'api_key': key})
        self.assertEqual(before, ai_config.path().read_bytes())
        ai_config.save(self.lib, {'backend': 'deepseek', 'api_key': ''})
        self.assertEqual(before, ai_config.path().read_bytes())
        self.assertFalse(billing.path(self.lib).exists())

    def test_legacy_key_reuse_requires_named_deepseek_or_official_host(self):
        with patch.dict(os.environ, DEEPSEEK_API_KEY='', LLM_API_KEY='sk-other-provider', LLM_BASE_URL='https://third.invalid'), \
             patch.object(ai_config, '_env_file', return_value={}):
            self.assertEqual(ai_config.credential()[0], '')
        with patch.dict(os.environ, DEEPSEEK_API_KEY='', LLM_API_KEY='', LLM_BASE_URL=''), \
             patch.object(ai_config, '_env_file', return_value={'LLM_BASE_URL': ai_config.BASE_URL, 'LLM_API_KEY': 'sk-legacy-official'}):
            self.assertEqual(ai_config.credential()[0], 'sk-legacy-official')

    def test_invalid_settings_stop_calls_and_explicit_save_repairs(self):
        target = ai_config.path()
        target.parent.mkdir(parents=True)
        target.write_text('{invalid', encoding='utf-8')
        with self.assertRaises(ai_config.ConfigError):
            engine.chat('s', 'q')
        self.assertTrue(ai_config.public()['settings_error'])
        ai_config.save(self.lib, {'backend': 'codex'})
        self.assertEqual(ai_config.load()['backend'], 'codex')
        self.assertFalse(billing.path(self.lib).exists())

    def test_official_http_payload_auth_and_redirect_protection(self):
        self.choose_deepseek()
        response = io.BytesIO(json.dumps(self.reply).encode())
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.return_value = response
            engine.chat('system', 'question', backend='deepseek')
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, ai_config.BASE_URL + '/chat/completions')
        self.assertEqual(request.get_header('Authorization'), 'Bearer sk-synthetic-deepseek-test')
        redirect_handler = opener.call_args.args[0]
        self.assertIsNone(redirect_handler.redirect_request(request, None, 302, '', {}, 'https://other.invalid'))

    def test_local_http_settings_save_switch_and_protect_credentials(self):
        import serve
        server = serve.make_server(self.lib, port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(method, path, data=None, headers=None):
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=10)
            try:
                connection.request(method, path, body=json.dumps(data) if data is not None else None,
                                   headers={'Content-Type': 'application/json', **(headers or {})})
                response = connection.getresponse()
                return response.status, response.read().decode('utf-8')
            finally:
                connection.close()

        status, body = request('GET', '/_ai')
        self.assertEqual(status, 200)
        self.assertIn('type="password"', body)
        self.assertNotIn('sk-synthetic-deepseek-test', body)
        status, body = request('POST', '/api/ai-settings', {'backend': 'deepseek'})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['settings']['backend'], 'deepseek')
        status, body = request('GET', '/api/ping')
        self.assertEqual(json.loads(body)['backend'], 'deepseek')
        self.assertEqual(json.loads(body)['model'], ai_config.MODEL)
        before = ai_config.path().read_bytes()
        for headers in [{'Origin': 'https://untrusted.invalid'}, {'Host': 'untrusted.invalid'},
                        {'Content-Type': 'text/plain'}, {'Sec-Fetch-Site': 'cross-site'}]:
            status, body = request('POST', '/api/ai-settings', {'backend': 'codex'}, headers)
            self.assertEqual(status, 403)
            self.assertEqual(ai_config.path().read_bytes(), before)
        self.assertFalse(billing.path(self.lib).exists())

    def test_calculation_review_uses_deepseek_images_without_codex_login(self):
        import practice
        self.choose_deepseek()
        directory = Path(self.lib) / 'snapshots'
        directory.mkdir()
        from PIL import Image
        Image.new('RGB', (60, 40), 'white').save(directory / 'answer.png')
        with patch.object(engine, 'chat_json', return_value=({'verdict': 'unclear'}, {})) as chat, \
             patch.object(tempfile, 'tempdir', self.lib), \
             patch.object(practice, 'ensure_subscription', side_effect=AssertionError('no Codex login check')), \
             patch.object(codex_cli, 'run', side_effect=AssertionError('no Codex request')):
            result = practice.codex_review({'title': 'fixture', 'question': '2x=4'}, directory)
        self.assertEqual(result['verdict'], 'unclear')
        self.assertEqual(chat.call_args.kwargs['backend'], 'deepseek')
        self.assertEqual(len(chat.call_args.kwargs['images']), 1)

    @unittest.skipUnless(os.environ.get('PLAYWRIGHT_NODE_MODULES'), 'set PLAYWRIGHT_NODE_MODULES for browser acceptance')
    def test_browser_settings_then_reader_uses_real_deepseek_route(self):
        import serve
        from PIL import Image
        from ledger import atomic_write_json
        root = Path(self.lib) / 'fixture'
        assets = root / 'assets' / 'slides'
        assets.mkdir(parents=True)
        Image.new('RGB', (960, 650), 'white').save(assets / 'p001.png')
        atomic_write_json(str(root / '.ledger' / 'source.json'), {'sources': {
            'slides': {'slug': 'slides', 'file': 'slides.pdf', 'sha256': 'synthetic', 'page_count': 1}}})
        atomic_write_json(str(root / '.ledger' / 'pages' / 'slides.json'), {'pages': [
            {'no': 1, 'text': 'Synthetic slide: 2x=4, x=2.', 'image': 'p001.png'}]})
        server = serve.make_server(self.lib, port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        output = PROJECT / '.debug' / 'deepseek-browser'
        output.mkdir(exist_ok=True)
        with patch.object(deepseek_api.Client, '_post', return_value=self.reply) as paid:
            process = subprocess.run(['node', str(PROJECT / 'tests' / 'test_deepseek_browser.mjs'),
                f'http://127.0.0.1:{server.server_port}', str(output)],
                capture_output=True, text=True, encoding='utf-8', timeout=65)
        self.assertEqual(process.returncode, 0, (process.stdout + process.stderr)[-4000:])
        paid.assert_called_once()
        self.assertEqual(ai_config.load()['backend'], 'deepseek')
        self.assertEqual(len(billing._read(self.lib)['calls']), 1)
        self.assertTrue(paid.call_args.args[1]['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/'))


if __name__ == '__main__':
    unittest.main()
