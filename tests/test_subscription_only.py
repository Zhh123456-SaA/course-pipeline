"""Regression cases for subscription-only operation. No real calls or course data."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'vendor')]
import codex_cli
import engine
import generate

class SubscriptionOnlyTests(unittest.TestCase):
    def setUp(self):
        (ROOT / '.debug').mkdir(exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=ROOT / '.debug', ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        guard = patch.dict(os.environ, COURSE_LIB=temporary.name)
        guard.start()
        self.addCleanup(guard.stop)
        guard = patch.object(codex_cli, '_execute', side_effect=AssertionError('real subscription forbidden'))
        guard.start()
        self.addCleanup(guard.stop)

    def test_legacy_api_parameter_cannot_start_paid_client(self):
        with patch.object(codex_cli, 'run', return_value=('answer', {'model':'fixture'})) as run:
            self.assertEqual(engine.backend_of({'channel':'api'}), 'codex')
            self.assertEqual(engine.chat('system', 'question', backend='api')[0], 'answer')
            run.assert_called_once()

    def test_legacy_batch_client_keeps_real_usage(self):
        with patch.object(codex_cli, 'run', return_value=('answer', {'model':'fixture', 'tokens':12, 'usage':{'input_tokens':10,'output_tokens':2}})):
            reply=engine.client().chat('system', 'question')
        self.assertEqual(reply.usage['total_tokens'], 12)

    def test_legacy_generator_cannot_use_its_api_configuration(self):
        with patch.object(engine, 'chat', return_value=('course', {})) as chat, patch.object(generate.urllib.request, 'urlopen', side_effect=AssertionError('paid request forbidden')):
            self.assertEqual(generate._openai_chat('s', 'u', {'base_url':'https://invalid', 'api_key_env':'SECRET'}), 'course')
            chat.assert_called_once()

    def test_unknown_usage_is_not_recorded_as_free(self):
        self.assertEqual(codex_cli._usage(b''), {})
        usage=codex_cli._usage(b'{"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":2}}')
        self.assertEqual(usage['output_tokens'], 2)

    def test_network_failure_has_specific_safe_category(self):
        result=subprocess.CompletedProcess([],1,b'',b'error sending request')
        with self.assertRaises(codex_cli.SubscriptionNetworkError) as failure:
            codex_cli._failure(result)
        self.assertEqual(engine.error_report(failure.exception, stage='generate')['code'], 'ai_network')

if __name__ == '__main__':
    unittest.main()
