"""USB installation preserves the existing Pad configuration; no real device."""
import json
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / 'scripts'))
import start_practice as S


class FakePad:
    def __init__(self):
        self.files = {S.VAULT + '/.obsidian/community-plugins.json': b'["excalidraw", "learning-pad-notebook"]'}
        self.writes = []

    def run(self, *args, **kwargs):
        if args[0] == 'push':
            self.files[args[2]] = Path(args[1]).read_bytes()
            self.writes.append(args[2])
        return b''

    def read(self, path, required=True):
        return self.files.get(path, b'')


class UsbTests(unittest.TestCase):
    def test_startup_and_reconnection_keep_explanations_on_desktop(self):
        output = io.StringIO()
        with patch.object(S, 'Pad') as pad_type, patch.object(S, 'install', return_value=False), \
             patch.object(S, 'find_adb', return_value='adb.exe'), \
             patch.object(S.practice, 'find_codex', return_value='codex.exe'), \
             patch.object(S.practice, 'ensure_subscription'), patch.object(S.practice, 'token', return_value='pair'), \
             patch.object(S.libroot, 'resolve', return_value='temporary-library'), \
             patch.object(S, 'existing_server', return_value=True), \
             patch.object(S.time, 'sleep', side_effect=[None, None, KeyboardInterrupt]), \
             patch('sys.argv', ['start_practice.py']), patch('sys.stdout', output):
            pad = pad_type.return_value
            pad.reverse.side_effect = [None, RuntimeError('disconnected'), None]
            with self.assertRaises(KeyboardInterrupt):
                S.main()
            pad.run.assert_called_once_with('reverse', '--remove', 'tcp:8021', required=False)
        self.assertIn('上传', output.getvalue())
        self.assertIn('电脑', output.getvalue())
        self.assertNotIn('上次反馈', output.getvalue())
        self.assertNotIn('点“校对”', output.getvalue())

    def test_optional_missing_file_does_not_parse_exec_out_error_as_json(self):
        pad = object.__new__(S.Pad)
        pad.executable, pad.serial = 'adb.exe', 'serial'
        with patch('start_practice.subprocess.run', return_value=subprocess.CompletedProcess([], 1, b'', b'')) as run:
            self.assertEqual(pad.read('missing', required=False), b'')
            self.assertEqual(run.call_count, 1)

    def test_install_preserves_other_plugins_and_per_page_settings_and_is_idempotent(self):
        pad = FakePad()
        data = dict(pages={'mine': {'question': 'keep'}}, pending={'mine': {'id': 'keep'}})
        config = S.VAULT + '/.obsidian/plugins/' + S.PLUGIN + '/data.json'
        pad.files[config] = json.dumps(data).encode()
        self.assertTrue(S.install(pad, 'a' * 64, 8021))
        installed = json.loads(pad.files[config])
        self.assertEqual(installed['pages'], data['pages'])
        self.assertEqual(installed['pending'], data['pending'])
        plugins = json.loads(pad.files[S.VAULT + '/.obsidian/community-plugins.json'])
        self.assertEqual(plugins, ['excalidraw', 'learning-pad-notebook', S.PLUGIN])
        before = dict(pad.files)
        pad.writes.clear()
        self.assertFalse(S.install(pad, 'a' * 64, 8021))
        self.assertEqual(before, pad.files)
        self.assertEqual(pad.writes, [])
        self.assertTrue(all('/learning-pad-practice/' in p or p.endswith('community-plugins.json') for p in before if p != S.VAULT + '/.obsidian/community-plugins.json'))

    def test_bad_existing_config_is_preserved_without_any_push(self):
        pad = FakePad()
        config = S.VAULT + '/.obsidian/plugins/' + S.PLUGIN + '/data.json'
        pad.files[config] = b'broken'
        with self.assertRaises(ValueError):
            S.install(pad, 'a' * 64, 8021)
        self.assertEqual(pad.files[config], b'broken')
        self.assertEqual(pad.writes, [])


if __name__ == '__main__':
    unittest.main()
