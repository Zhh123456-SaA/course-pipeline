"""Connection recovery and failed-answer isolation; temporary data, no paid calls."""
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import engine
import lesson_html
import serve
import study


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        base = PROJ / '.debug' / 'connection-tests'
        base.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=base, ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.lib = self.tmp.name
        for guard in (patch.dict(os.environ, COURSE_LIB=self.lib),
                      patch('urllib.request.urlopen', side_effect=AssertionError('no external network in tests')),
                      patch('engine.available', return_value=(True, 'configured')),
                      patch('engine.strip_think', side_effect=lambda s: s),
                      patch('serve.read_region', return_value={'ok': False, 'msg': 'fixture'}),
                      patch('page_guide.question_support', return_value='')):
            guard.start()
            self.addCleanup(guard.stop)
        serve._SESSIONS.clear()
        self.addCleanup(serve._SESSIONS.clear)
        self.payload = {'course': 'fixture', 'lesson': 'fixture:slides:slides:survey',
                        'session': 'fixture-session', 'tid': 'page:p1', 'page': 1,
                        'question': 'original independent question', 'learning_mode': 'explain'}

    def test_failed_request_does_not_pollute_retry_history(self):
        previous = [{'role': 'assistant', 'text': 'previous explanation'}]
        serve._SESSIONS['fixture-session'] = {'tid': 'page:p1', 'hist': list(previous)}
        with patch('engine.chat', side_effect=TimeoutError('private question detail')):
            result = serve.ask_once(self.lib, self.payload)
        self.assertFalse(result['ok'])
        self.assertEqual(result['code'], 'ai_timeout')
        self.assertNotIn('private question detail', json.dumps(result))
        self.assertEqual(serve._SESSIONS['fixture-session']['hist'], previous)
        with patch('engine.chat', return_value=('explanation', {})) as model:
            result = serve.ask_once(self.lib, self.payload)
        self.assertTrue(result['ok'])
        self.assertEqual(model.call_count, 1)
        hist = serve._SESSIONS['fixture-session']['hist']
        self.assertEqual(sum(h.get('text') == self.payload['question'] for h in hist), 1)
        self.assertEqual(len(study.ladder_of(str(Path(self.lib) / 'fixture'), self.payload['lesson'])), 1)

    def test_wrapped_failures_have_safe_diagnostics(self):
        cases = [(401, 'ai_auth'), (403, 'ai_auth'), (402, 'ai_credit'),
                 (429, 'ai_rate_limit'), (503, 'ai_unavailable')]
        for status, expected in cases:
            with self.subTest(status=status):
                original = HTTPError('https://provider.invalid/private', status, 'private detail', {}, None)
                wrapped = RuntimeError('Bearer sk-secret-and-private-question')
                wrapped.__cause__ = original
                with self.assertLogs('engine', logging.WARNING) as logs:
                    result = engine.error_report(wrapped, stage='text')
                self.assertEqual(result['code'], expected)
                self.assertTrue(result['diagnostic_id'])
                output = json.dumps(result) + ''.join(logs.output)
                self.assertNotIn('sk-secret', output)
                self.assertNotIn('private', output)
                self.assertNotIn('provider.invalid', output)
        self.assertEqual(engine.error_report(URLError('offline'), stage='text')['code'], 'ai_network')

    def test_save_failure_keeps_the_generated_answer(self):
        with patch('engine.chat', return_value=('keep this exact answer', {})) as model, \
             patch('study.append_ladder', side_effect=OSError('disk unavailable')):
            result = serve.ask_once(self.lib, self.payload)
        self.assertTrue(result['ok'])
        self.assertFalse(result['saved'])
        self.assertEqual(result['text'], 'keep this exact answer')
        self.assertTrue(result['save_diagnostic_id'])
        self.assertEqual(model.call_count, 1)

    def test_actual_frontend_recovery_script(self):
        target = Path(self.tmp.name) / 'reader.html'
        target.write_text(lesson_html.build_survey('fixture', {'id': 'slides', 'label': 'fixture'},
                          [{'no': 1, 'src': 'fixture.png'}]), encoding='utf-8')
        subprocess.run(['node', str(PROJ / 'tests/connection_harness.cjs'), str(target)],
                       check=True, timeout=15)


if __name__ == '__main__':
    unittest.main(verbosity=2)
