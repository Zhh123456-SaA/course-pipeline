"""启动故障回归：全部临时路径/端口，不开真实窗口、不调用模型。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'scripts'), str(PROJ / 'src'), str(PROJ / 'vendor')]
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import launch_app as A


class StartupRegression(unittest.TestCase):
    def setUp(self):
        (PROJ / '.debug').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=PROJ / '.debug')
        self.root = Path(self.tmp.name)
        self.env = patch.dict(os.environ, COURSE_LIB=str(self.root))
        self.env.start()
        self.patches = [patch.object(A, key, str(self.root / name), create=True) for key, name in {
            'LOG': 'launch.log', 'SERVER_LOG': 'server.log', 'FAIL_PAGE': 'failed.html',
            'LOCK_FILE': 'launch.lock', 'STATE_FILE': 'runtime.json', 'READY_FILE': 'ready.json',
            'REPORT_FILE': 'probe.txt', 'PROFILE': 'browser-profile',
        }.items()]
        for p in self.patches:
            p.start()
        self.patches.extend([patch.object(A, 'PORT', A.PORT), patch.object(A, 'URL', A.URL)])
        for p in self.patches[-2:]:
            p.start()
        self.patches.append(patch.object(A, '_profile_window', return_value=None))
        self.patches[-1].start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.env.stop()
        self.tmp.cleanup()

    def test_reopening_must_not_kill_old_window_or_its_service(self):
        # 现场反例：杀旧 Edge 会唤醒旧启动器的 stop_server，切断新窗口复用的服务。
        edge = Mock()
        edge.poll.return_value = 0
        edge.wait.return_value = 0
        with patch.object(A, 'find_edge', return_value='fake-edge'), \
                patch.object(A, 'kill_profile_edges') as kill, \
                patch.object(A.subprocess, 'Popen', return_value=edge), \
                patch.object(A, '_open'), patch.object(A.time, 'sleep'):
            A._run_window(None)
        kill.assert_not_called()

    def test_no_edge_does_not_read_pythonw_stdin(self):
        child = Mock()
        with patch.object(A, 'find_edge', return_value=''), patch.object(A, '_open'), \
                patch('builtins.input', side_effect=AssertionError('pythonw has no stdin')), \
                patch.object(A, 'stop_server') as stop:
            self.assertEqual(A._run_window(child), 0)
        stop.assert_not_called()

    def test_lock_excludes_other_controller_and_releases_after_error(self):
        with A.InstanceLock(A.LOCK_FILE) as first:
            self.assertTrue(first.acquired)
            with A.InstanceLock(A.LOCK_FILE) as second:
                self.assertFalse(second.acquired)
        with A.InstanceLock(A.LOCK_FILE) as third:
            self.assertTrue(third.acquired)

    def test_healthy_other_http_app_is_not_our_service(self):
        reply = Mock()
        reply.status = 200
        reply.read.return_value = b'<html>other application</html>'
        reply.__enter__ = Mock(return_value=reply)
        reply.__exit__ = Mock(return_value=False)
        with patch.object(A, 'http_open', return_value=reply, create=True), \
                patch.object(A.urllib.request, 'urlopen', return_value=reply):
            self.assertFalse(A.ping(timeout=0.1))

    def test_child_early_exit_does_not_wait_three_minutes(self):
        proc = Mock()
        proc.poll.return_value = 7
        proc.pid = 42
        with patch.object(A.time, 'sleep') as sleep:
            ok, _evidence = A.wait_service(proc, seconds=25)
        self.assertFalse(ok)
        sleep.assert_not_called()

    def test_failure_page_escapes_exception_and_does_not_invent_a_cause(self):
        path = A.fail_page('<img src=x onerror=alert(1)>',
                           {'link': True, 'http': False, 'tcp_ms': 20, 'http_ms': 30})
        html = Path(path).read_text(encoding='utf-8')
        self.assertNotIn('<img src=x', html)
        self.assertIn('&lt;img', html)
        self.assertNotIn('服务本身没问题', html)
        self.assertNotIn('先退出/重连 aTrust', html)


if __name__ == '__main__':
    unittest.main()
