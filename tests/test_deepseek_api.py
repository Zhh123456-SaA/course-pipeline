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

    def test_old_default_and_explicit_paid_channel_use_subscription(self):
        self.choose_deepseek()
        before = ai_config.path().read_bytes()
        with patch.object(codex_cli, 'run', return_value=(
                '{"answer": "fixture"}', {'model': 'gpt-6.2-sol'})) as subscription:
            with patch.object(deepseek_api.Client, '_post', side_effect=AssertionError('paid request')):
                data, meta = engine.chat_json('system', 'question', backend='deepseek')
        subscription.assert_called_once()
        self.assertEqual(data['answer'], 'fixture')
        self.assertEqual(meta['model'], 'gpt-6.2-sol')
        self.assertEqual(engine.model_name(), 'gpt-6.2-sol')
        self.assertEqual(engine.backend_of({}), 'codex')
        self.assertEqual(engine.vision_client().model, 'gpt-6.2-sol')
        self.assertEqual(before, ai_config.path().read_bytes())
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

    def test_invalid_retired_settings_do_not_block_subscription(self):
        target = ai_config.path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('{invalid', encoding='utf-8')
        with patch.object(codex_cli, 'run', return_value=('fixture', {})):
            self.assertEqual(engine.chat('s', 'q')[0], 'fixture')
        self.assertEqual(target.read_text('utf-8'), '{invalid')

    def test_official_http_payload_auth_and_redirect_protection(self):
        self.choose_deepseek()
        response = io.BytesIO(json.dumps(self.reply).encode())
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.return_value = response
            deepseek_api.Client().chat('system', 'question')
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, ai_config.BASE_URL + '/chat/completions')
        self.assertEqual(request.get_header('Authorization'), 'Bearer sk-synthetic-deepseek-test')
        redirect_handler = opener.call_args.args[0]
        self.assertIsNone(redirect_handler.redirect_request(request, None, 302, '', {}, 'https://other.invalid'))

    def test_removed_management_routes_cannot_switch_backends(self):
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

        self.choose_deepseek()
        before = ai_config.path().read_bytes()
        for method, retired in [('GET', '/_ai'), ('GET', '/_threads'), ('GET', '/_review'),
                                ('POST', '/api/ai-settings'), ('POST', '/api/find-image')]:
            status, _ = request(method, retired, {'backend': 'deepseek'} if method == 'POST' else None)
            self.assertEqual(status, 404, retired)
        with patch.object(codex_cli, 'status', return_value=(True, 'ok')):
            status, body = request('GET', '/api/ping')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['model'], 'gpt-6.2-sol')
        self.assertEqual(json.loads(body)['backend'], 'codex')
        self.assertEqual(ai_config.path().read_bytes(), before)
        self.assertFalse(billing.path(self.lib).exists())


if __name__ == '__main__':
    unittest.main()
