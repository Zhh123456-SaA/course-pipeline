# -*- coding: utf-8 -*-
"""Codex 订阅传输层：全部用假 runner，不发起真实模型调用。"""
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
import codex_cli
import engine
from PIL import Image


class Done:
    def __init__(self, code=0, out=b'', err=b''):
        self.returncode, self.stdout, self.stderr = code, out, err


def fake(output_text='答案', code=0, out=b'', err=b'', seen=None):
    def run(args, prompt, env, timeout):
        if seen is not None:
            seen.append({'args': list(args), 'prompt': prompt, 'env': dict(env)})
        target = Path(args[args.index('--output-last-message') + 1])
        if code == 0:
            target.write_text(output_text, 'utf-8')
        return Done(code, out, err)
    return run


class CodexTransportTests(unittest.TestCase):
    def setUp(self):
        (PROJ / '.debug').mkdir(exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=PROJ / '.debug', ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.env = patch.dict(os.environ, {'COURSE_CODEX_EXE': __file__, 'COURSE_LIB': temporary.name}, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_windows_subscription_inherits_existing_loopback_proxy(self):
        local = 'http://127.0.0.1:8123'
        settings = {'http': local, 'https': local}
        with patch('urllib.request.getproxies_registry', return_value=settings, create=True), \
             patch('urllib.request.proxy_bypass_registry', return_value=False, create=True):
            original = {'OPENAI_API_KEY': 'unused'}
            result = codex_cli.subscription_env(original)
            self.assertEqual(result['HTTPS_PROXY'], local)
            self.assertEqual(result['HTTP_PROXY'], local)
            self.assertIn('localhost', result['NO_PROXY'])
            self.assertNotIn('OPENAI_API_KEY', result)
            self.assertEqual(original, {'OPENAI_API_KEY': 'unused'})
            self.assertEqual(codex_cli.subscription_env(result), result)
            for key in ('https_proxy', 'ALL_PROXY', 'no_proxy'):
                self.assertEqual(codex_cli.subscription_env({key: 'custom'}), {key: 'custom'})

    def test_no_proxy_change_for_direct_remote_or_bypassed_connections(self):
        for settings, bypass in [({}, False), ({'https': 'http://proxy.example:8000'}, False),
                                 ({'https': 'http://127.0.0.1:8123'}, True)]:
            with patch('urllib.request.getproxies_registry', return_value=settings, create=True), \
                 patch('urllib.request.proxy_bypass_registry', return_value=bypass, create=True):
                self.assertEqual(codex_cli.subscription_env({}), {})

    def test_returns_last_message_and_meta(self):
        seen = []
        with patch.object(codex_cli, '_execute', fake('第一行\n第二行', seen=seen)):
            with patch.dict(os.environ, COURSE_GPT_MODEL='legacy-model', COURSE_GPT_EFFORT='low'):
                text, meta = codex_cli.run('系统', '问题', max_tokens=1200, model='another-model')
        self.assertEqual(text, '第一行\n第二行')
        self.assertEqual(meta['model'], 'gpt-6.2-sol')
        self.assertEqual(meta['channel'], 'chatgpt_subscription')
        self.assertFalse(meta['truncated'])
        args = seen[0]['args']
        self.assertIn('exec', args)
        self.assertEqual(args[args.index('-m')+1], 'gpt-6.2-sol')
        self.assertIn('model_reasoning_effort="high"', args)
        self.assertIn('--json', args)
        self.assertIn('features.apps=false', args)
        self.assertIn('features.plugins=false', args)
        self.assertIn('features.hooks=false', args)
        self.assertIn('--ephemeral', args)
        self.assertIn('forced_login_method="chatgpt"', args)
        self.assertIn('model_max_output_tokens=1200', args)
        self.assertNotIn('OPENAI_API_KEY', seen[0]['env'])
        self.assertIn('系统', seen[0]['prompt'].decode('utf-8'))
        self.assertIn('问题', seen[0]['prompt'].decode('utf-8'))

    def test_attaches_images(self):
        paths = []
        def run(args, prompt, env, timeout):
            for index, value in enumerate(args):
                if value == '--image':
                    path = Path(args[index + 1])
                    self.assertTrue(path.is_file())
                    paths.append(path.read_bytes())
            Path(args[args.index('--output-last-message') + 1]).write_text('看图了', 'utf-8')
            return Done()
        buf = io.BytesIO()
        Image.new('RGB', (48, 32), 'white').save(buf, format='PNG')
        with patch.object(codex_cli, '_execute', run):
            text, meta = codex_cli.run('系统', '问题', images=(buf.getvalue(),))
        self.assertEqual(text, '看图了')
        self.assertEqual(len(paths), 1)
        with Image.open(io.BytesIO(paths[0])) as staged:
            self.assertEqual(staged.size, (48, 32))
        self.assertEqual(meta['image_request_base64_bytes'], 4 * ((len(paths[0]) + 2) // 3))

    def test_sidebar_uses_medium_for_prepared_and_cold_answers(self):
        seen = []
        with patch.object(codex_cli, '_reader_pool') as pool, patch.object(codex_cli, '_execute', fake(seen=seen)):
            pool.answer.return_value = None
            engine.chat('系统', '提问', max_tokens=1600, reader=True)
            self.assertEqual(pool.answer.call_args.kwargs['effort'], 'medium')
            self.assertIn('model_reasoning_effort="medium"', seen[-1]['args'])
            engine.chat('系统', '其它任务', max_tokens=1600)
            self.assertEqual(pool.answer.call_args.kwargs['effort'], 'high')
            self.assertIn('model_reasoning_effort="high"', seen[-1]['args'])

    def test_reader_uses_warm_answer_and_does_not_resend_after_failure(self):
        with patch.object(codex_cli, '_reader_pool') as pool, patch.object(codex_cli, '_execute') as cold:
            pool.answer.return_value = ('预备连接的回答', {'input_tokens': 20, 'output_tokens': 6})
            text, meta = codex_cli.run('讲解', '提问')
            self.assertEqual(text, '预备连接的回答')
            self.assertEqual(meta['tokens'], 26)
            pool.answer.side_effect = TimeoutError('连接中断')
            with self.assertRaises(TimeoutError):
                codex_cli.run('讲解', '提问')
            cold.assert_not_called()

    def test_reader_falls_back_before_send_and_schema_uses_supported_transport(self):
        with patch.object(codex_cli, '_reader_pool') as pool, patch.object(codex_cli, '_execute', fake()):
            pool.answer.return_value = None
            self.assertEqual(codex_cli.run('讲解', '提问')[0], '答案')
            self.assertEqual(codex_cli.run('讲解', '测验', output_schema='x.json')[0], '答案')
            pool.answer.assert_called_once()

    def test_quota_and_login_failures_are_readable(self):
        with patch.object(codex_cli, '_execute',
                          fake(code=1, err=b'usage limit reached')):
            with self.assertRaises(codex_cli.SubscriptionLimitError):
                codex_cli.run('系统', '问题')
        with patch.object(codex_cli, '_execute',
                          fake(code=1, err=b'not logged in')):
            with self.assertRaises(codex_cli.SubscriptionLoginError):
                codex_cli.run('系统', '问题')
        with patch.object(codex_cli, '_execute',
                          fake(code=1, err=b'something else')):
            with self.assertRaises(codex_cli.SubscriptionError):
                codex_cli.run('系统', '问题')

    def test_timeout_is_timeout_error(self):
        def slow(*_args, **_kwargs):
            raise subprocess.TimeoutExpired('codex.exe', 1)
        with patch.object(codex_cli, '_execute', slow):
            with self.assertRaises(TimeoutError):
                codex_cli.run('系统', '问题')

    def test_calls_are_serialized(self):
        state = {'now': 0, 'max': 0}
        lock = threading.Lock()
        def run(args, prompt, env, timeout):
            with lock:
                state['now'] += 1
                state['max'] = max(state['max'], state['now'])
            time.sleep(0.05)
            with lock:
                state['now'] -= 1
            Path(args[args.index('--output-last-message') + 1]).write_text('好', 'utf-8')
            return Done()
        with patch.object(codex_cli, '_execute', run):
            threads = [threading.Thread(target=lambda: codex_cli.run('系统', '问题')) for _ in range(3)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(state['max'], 1)

    def test_empty_output_is_an_error(self):
        with patch.object(codex_cli, '_execute', fake('   ')):
            with self.assertRaises(codex_cli.SubscriptionError):
                codex_cli.run('系统', '问题')

    def test_engine_backend_routing_and_status(self):
        self.assertEqual(engine.backend_of({}), 'codex')
        self.assertEqual(engine.backend_of({'channel': 'codex'}), 'codex')
        self.assertEqual(engine.backend_of({'channel': 'chatgpt'}), 'codex')
        self.assertEqual(engine.backend_of({'channel': 'api'}), 'codex')
        with patch.object(codex_cli, 'status', return_value=(True, 'ok')),              patch.object(codex_cli, '_execute', fake('答案')):
            self.assertEqual(engine.available(), (True, 'ok'))
            text, meta = engine.chat('系统', '问题', backend='codex')
        self.assertEqual(text, '答案')
        self.assertEqual(meta['channel'], 'chatgpt_subscription')

    def test_login_status_reads_cli_output(self):
        fake_exe = Path(tempfile.gettempdir()) / 'fake-codex.exe'
        fake_exe.write_bytes(b'')
        done = subprocess.CompletedProcess([], 0, 'Logged in using ChatGPT\n', '')
        with patch.object(codex_cli, 'find_executable', return_value=str(fake_exe)), \
             patch.object(codex_cli.subprocess, 'run', return_value=done):
            ok, why = codex_cli.status(refresh=True)
        self.assertTrue(ok)
        self.assertIn('ChatGPT', why)
        done = subprocess.CompletedProcess([], 1, 'not logged in', '')
        with patch.object(codex_cli, 'find_executable', return_value=str(fake_exe)), \
             patch.object(codex_cli.subprocess, 'run', return_value=done):
            ok, why = codex_cli.status(refresh=True)
        self.assertFalse(ok)
        self.assertIn('登录', why)


if __name__ == '__main__':
    unittest.main(verbosity=2)
