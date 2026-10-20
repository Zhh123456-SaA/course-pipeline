"""启动链集成与生命周期：临时库/端口/日志，不操作桌面窗口或真实学习数据。"""
import json
import ast
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import build_opener, ProxyHandler

import test_startup_reliability as fixtures
A = fixtures.A
PROJ = fixtures.PROJ


class LauncherIntegration(unittest.TestCase):
    setUp = fixtures.StartupRegression.setUp
    tearDown = fixtures.StartupRegression.tearDown

    def test_command_and_interpreter(self):
        cmd = A.edge_cmd('fake-edge', 'http://127.0.0.1:1234/', str(self.root / 'profile'))
        self.assertIn('--app=http://127.0.0.1:1234/', cmd)
        self.assertTrue(any(c.startswith('--user-data-dir=') for c in cmd))
        self.assertIn('--no-first-run', cmd)
        self.assertTrue(Path(A.pythonw()).is_file())

    def test_real_pythonw_boot_has_readiness_identity_logs_and_isolated_library(self):
        before = {str(p): p.read_bytes() for p in self.root.rglob('*.json')}
        child = A.start_server(0)
        try:
            self.assertIsNotNone(child)
            ok, evidence = A.wait_service(child, seconds=15)
            self.assertTrue(ok, Path(A.SERVER_LOG).read_text(encoding='utf-8'))
            health = A.inspect_service()['data']
            self.assertEqual(health['pid'], child.pid)
            self.assertEqual(health['library'], str(self.root))
            self.assertEqual(health['service'], A.SERVICE)
            text = Path(A.SERVER_LOG).read_text(encoding='utf-8')
            self.assertIn('BOOT', text)
            self.assertIn('READY', text)
            A.publish_runtime()
            with patch.object(A, 'start_server', side_effect=AssertionError('must reuse healthy server')):
                self.assertIsNone(A.ensure_service())
            self.assertEqual(A.cli(['--probe']), 0)
            self.assertIn('一切正常', Path(A.REPORT_FILE).read_text(encoding='utf-8'))
            self.assertEqual(before, {})
            self.assertFalse((self.root / '.ledger').exists())
        finally:
            A.stop_server(child)
            if child is not None:
                child.wait(timeout=5)

    def test_port_conflict_selects_free_port_and_preserves_other_app(self):
        class Foreign(BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"ok":true,"service":"other-app"}'
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *args):
                pass
        foreign = ThreadingHTTPServer(('127.0.0.1', 0), Foreign)
        worker = threading.Thread(target=foreign.serve_forever, daemon=True)
        worker.start()
        A.set_target(foreign.server_port)
        child = None
        try:
            child = A.ensure_service()
            self.assertIsNotNone(child)
            self.assertNotEqual(A.PORT, foreign.server_port)
            self.assertTrue(A.ping())
            with build_opener(ProxyHandler({})).open(
                    'http://127.0.0.1:' + str(foreign.server_port), timeout=3) as response:
                self.assertEqual(json.load(response)['service'], 'other-app')
        finally:
            A.stop_server(child)
            foreign.shutdown()
            foreign.server_close()
            worker.join(timeout=3)

    def test_lock_is_cross_process_and_os_releases_it_after_crash(self):
        code = ('import sys;sys.path.insert(0,sys.argv[1]);from launch_app import InstanceLock;'
                '\nwith InstanceLock(sys.argv[2]) as lock:\n print(lock.acquired,flush=True);sys.stdin.readline()')
        command = [sys.executable, '-B', '-u', '-c', code, str(PROJ / 'scripts'), A.LOCK_FILE]
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            self.assertEqual(child.stdout.readline().strip(), 'True')
            with A.InstanceLock(A.LOCK_FILE) as busy:
                self.assertFalse(busy.acquired)
            child.terminate()
            child.communicate(timeout=5)
            with A.InstanceLock(A.LOCK_FILE) as free:
                self.assertTrue(free.acquired)
        finally:
            if child.poll() is None:
                child.terminate()
                child.communicate(timeout=5)

    def test_double_launch_reuses_owner_without_starting_server(self):
        A.publish_runtime()
        with A.InstanceLock(A.LOCK_FILE):
            with patch.object(A, 'ping', return_value=True), \
                    patch.object(A, 'find_edge', return_value='fake-edge'), \
                    patch.object(A.subprocess, 'Popen') as browser, \
                    patch.object(A, 'start_server', side_effect=AssertionError('second service')), \
                    patch.object(A, 'stop_server') as stop:
                self.assertEqual(A.main(), 0)
                self.assertEqual(browser.call_count, 1)
                stop.assert_not_called()

    def test_alive_unconfirmed_listener_is_not_killed_or_duplicated(self):
        with patch.object(A, 'inspect_service', return_value={'state':'unresponsive'}), \
                patch.object(A, 'tcp_open', return_value=True), \
                patch.object(A, 'wait_service', return_value=(False, {})), \
                patch.object(A, '_listener_pid', return_value=12345), \
                patch.object(A, '_port_owned_by_us', return_value=True), \
                patch.object(A, 'start_server') as spawn:
            with self.assertRaisesRegex(RuntimeError, '尚未确认就绪'):
                A.ensure_service()
            spawn.assert_not_called()

    def test_only_owned_child_is_stopped(self):
        borrowed = Mock(_course_owned=False)
        A.stop_server(borrowed)
        borrowed.terminate.assert_not_called()
        owned = Mock(_course_owned=True)
        owned.poll.return_value = None
        A.stop_server(owned)
        owned.terminate.assert_called_once()

    def test_window_delegation_does_not_stop_owned_service(self):
        window = Mock()
        window.wait.return_value = 0
        with patch.object(A, 'find_edge', return_value='fake-edge'), \
                patch.object(A.subprocess, 'Popen', return_value=window), \
                patch.object(A, '_open') as fallback, patch.object(A, 'stop_server') as stop:
            A._run_window(Mock(_course_owned=True))
            fallback.assert_called_once_with(A.URL)
            stop.assert_not_called()

    def test_edge_failure_falls_back_and_keeps_service(self):
        with patch.object(A, 'find_edge', return_value='fake-edge'), \
                patch.object(A.subprocess, 'Popen', side_effect=OSError('fixture edge missing')), \
                patch.object(A, '_open') as fallback, patch.object(A, 'stop_server') as stop:
            self.assertEqual(A._run_window(Mock()), 0)
            fallback.assert_called_once_with(A.URL)
            stop.assert_not_called()

    def test_owned_crash_is_restarted_and_window_close_stops_replacement(self):
        window = Mock()
        window.wait.side_effect = subprocess.TimeoutExpired('fixture-edge', 0.8)
        window.poll.side_effect = [None, 0]
        dead = Mock(_course_owned=True)
        dead.poll.return_value = 1
        recovered = Mock(_course_owned=True)
        with patch.object(A, 'find_edge', return_value='fake-edge'), \
                patch.object(A.subprocess, 'Popen', return_value=window), \
                patch.object(A, 'start_server', return_value=recovered) as spawn, \
                patch.object(A, 'wait_service', return_value=(True, {})), \
                patch.object(A, 'publish_runtime'), patch.object(A.time, 'sleep'), \
                patch.object(A, 'stop_server') as stop:
            self.assertEqual(A._run_window(dead), 0)
            spawn.assert_called_once()
            stop.assert_called_once_with(recovered)

    def test_repeated_crashes_stop_at_two_restarts(self):
        window = Mock()
        window.wait.side_effect = subprocess.TimeoutExpired('fixture-edge', 0.8)
        window.poll.return_value = None
        dead = Mock(_course_owned=True)
        dead.poll.return_value = 1
        with patch.object(A, 'find_edge', return_value='fake-edge'), \
                patch.object(A.subprocess, 'Popen', return_value=window), \
                patch.object(A, 'start_server', return_value=dead) as spawn, \
                patch.object(A, 'wait_service', return_value=(True, {})), \
                patch.object(A, 'publish_runtime'), patch.object(A.time, 'sleep'), \
                patch.object(A, '_show_failure', return_value=1):
            self.assertEqual(A._run_window(dead), 1)
            self.assertEqual(spawn.call_count, 2)

    def test_bootstrap_import_error_leaves_real_pythonw_traceback(self):
        fake = self.root / 'fake-project'
        (fake / 'scripts').mkdir(parents=True)
        (fake / 'src').mkdir()
        shutil.copyfile(PROJ / 'scripts/app_server.py', fake / 'scripts/app_server.py')
        (fake / 'src/serve.py').write_text('raise RuntimeError("fixture import failed")', encoding='utf-8')
        ready = self.root / 'failed-ready.json'
        command = [A.pythonw(), '-B', str(fake / 'scripts/app_server.py'), '--port', '0',
                   '--library', str(self.root), '--log', A.SERVER_LOG, '--ready', str(ready),
                   '--token', 'fixture']
        child = subprocess.Popen(command, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.assertEqual(child.wait(timeout=8), 1)
        text = Path(A.SERVER_LOG).read_text(encoding='utf-8')
        self.assertIn('BOOT', text)
        self.assertIn('RuntimeError: fixture import failed', text)
        self.assertFalse(ready.exists())

    def test_previous_logs_and_runtime_are_isolated_and_stale_ready_is_rejected(self):
        Path(A.SERVER_LOG).write_text('previous failure', encoding='utf-8')
        out = A.server_log_handle()
        out.close()
        self.assertEqual(Path(A.SERVER_LOG).read_text(encoding='utf-8'), '')
        self.assertEqual(Path(A.SERVER_LOG + '.previous').read_text(encoding='utf-8'), 'previous failure')
        Path(A.READY_FILE).write_text(json.dumps({'pid':123,'token':'old','service':A.SERVICE,
                                                'port':9,'library':str(self.root)}), encoding='utf-8')
        proc = Mock(_course_token='new')
        proc.pid = 123
        proc.poll.side_effect = [None, 2]
        with patch.object(A.time, 'sleep'), patch.object(A, 'ping') as ping:
            self.assertFalse(A.wait_service(proc)[0])
            ping.assert_not_called()

    def test_proxy_is_bypassed_only_for_health_requests_and_redirect_is_not_followed(self):
        real_opener = A.urllib.request.build_opener
        captured = []
        def build(*handlers):
            captured.extend(handlers)
            return Mock(open=Mock(side_effect=OSError('fixture stop')))
        env_before = dict(os.environ)
        with patch.object(A.urllib.request, 'build_opener', side_effect=build):
            with self.assertRaises(OSError):
                A.http_open('http://127.0.0.1:54321/api/health', 0.1)
        proxy = next(h for h in captured if isinstance(h, A.urllib.request.ProxyHandler))
        self.assertEqual(proxy.proxies, {})
        self.assertEqual(dict(os.environ), env_before)
        self.assertIsNone(A._NoRedirect().redirect_request(None,None,302,'',{},'https://example.com/'))

    def test_foreign_project_is_never_identified_by_run_py_basename(self):
        with patch.object(A.subprocess, 'run', return_value=Mock(
                stdout='python "C:\\other\\run.py" serve',returncode=0)):
            self.assertFalse(A._port_owned_by_us(42))
        with patch.object(A.subprocess, 'run', return_value=Mock(
                stdout='python "'+str(PROJ / 'scripts/app_server.py')+'"',returncode=0)):
            self.assertTrue(A._port_owned_by_us(42))
        with patch.object(A.subprocess, 'run', return_value=Mock(stdout='',returncode=1)):
            self.assertIsNone(A._port_owned_by_us(42))

    def test_controller_error_is_visible_and_lock_is_released(self):
        with patch.object(A, 'ensure_service', side_effect=RuntimeError('fixture cannot start')), \
                patch.object(A, '_show_failure', return_value=1) as failure:
            self.assertEqual(A.cli([]), 1)
            failure.assert_called_once_with('fixture cannot start')
        with A.InstanceLock(A.LOCK_FILE) as released:
            self.assertTrue(released.acquired)

    def test_runtime_record_cannot_send_reopen_to_remote_site(self):
        Path(A.STATE_FILE).write_text(json.dumps({'url':'http://example.com:9999/',
                                                'library':str(self.root)}), encoding='utf-8')
        before = A.URL
        self.assertFalse(A._saved_target())
        self.assertEqual(A.URL, before)

    def test_delegated_window_can_be_supervised_without_killing_existing_edge(self):
        delegated = Mock()
        delegated.wait.return_value = 0
        actual = Mock()
        actual.poll.side_effect = [None, 0]
        own = Mock(_course_owned=True)
        own.poll.return_value = None
        with patch.object(A, 'find_edge', return_value='fake-edge'), \
                patch.object(A.subprocess, 'Popen', return_value=delegated), \
                patch.object(A, '_profile_window', return_value=actual), \
                patch.object(A.time, 'sleep'), patch.object(A, 'kill_profile_edges') as kill, \
                patch.object(A, 'stop_server') as stop:
            self.assertEqual(A._run_window(own), 0)
            kill.assert_not_called()
            stop.assert_called_once_with(own)

    def test_window_matching_requires_exact_profile_not_similar_directory(self):
        self.assertTrue(A._profile_matches('edge --user-data-dir="'+A.PROFILE+'" --app=http://local/'))
        self.assertFalse(A._profile_matches('edge --user-data-dir="'+A.PROFILE+'-other"'))
        self.assertFalse(A._profile_matches('edge --app=http://local/'))
        spaced = str(self.root / 'path with spaces' / 'profile')
        with patch.object(A, 'PROFILE', spaced):
            self.assertTrue(A._profile_matches('edge "--user-data-dir='+spaced+'"'))
            self.assertTrue(A._profile_matches('edge --user-data-dir="'+spaced+'"'))

    def test_manual_launcher_uses_same_controller_and_preserves_gbk(self):
        tree = ast.parse((PROJ / 'scripts/write_launcher.py').read_text(encoding='utf-8'))
        lines = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'LINES' for t in n.targets))
        expected = '\r\n'.join(lines).encode('gbk')
        actual = (PROJ / '启动学习库.bat').read_bytes()
        self.assertEqual(actual, expected)
        self.assertIn('python scripts\\launch_app.py', actual.decode('gbk'))
        self.assertFalse(actual.startswith(b'\xef\xbb\xbf'))


if __name__ == '__main__':
    unittest.main()
