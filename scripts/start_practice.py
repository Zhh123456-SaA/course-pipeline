"""Start the local workbench and pair the existing authorized USB Pad."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

PROJECT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJECT / 'src'), str(PROJECT / 'vendor')]
import libroot
import practice
import serve

VAULT = '/sdcard/Documents/PadHandwritingTrial'
PLUGIN = 'learning-pad-practice'
FILES = ('main.js', 'styles.css', 'manifest.json')


def find_adb(explicit=None):
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise ValueError('指定的 USB 连接工具不存在')
        return str(path)
    installed = shutil.which('adb')
    if installed:
        return installed
    candidates = [Path(os.environ.get('LOCALAPPDATA', '')) / 'Android/Sdk/platform-tools/adb.exe']
    candidates += sorted(Path(tempfile.gettempdir()).parent.glob('Temp/learning-pad-trial-*/platform-tools/adb.exe'), reverse=True)
    candidates += sorted(Path('C:/Temp').glob('learning-pad-trial-*/platform-tools/adb.exe'), reverse=True)
    for path in candidates:
        if path.is_file():
            return str(path)
    raise ValueError('未找到 USB 连接工具。请用 --adb 指定之前连接平板时使用的 adb.exe')


class Pad:
    def __init__(self, executable):
        self.executable = executable
        lines = self.run('devices').decode('utf-8').splitlines()
        devices = [line.split()[0] for line in lines if line.endswith('\tdevice')]
        if len(devices) != 1:
            raise ValueError('请连接并解锁一台已授权平板；设备授权由你在平板上确认')
        self.serial = devices[0]

    def run(self, *args, required=True):
        command = [self.executable] + (['-s', self.serial] if hasattr(self, 'serial') else []) + list(args)
        result = subprocess.run(command, capture_output=True, timeout=30,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode and required:
            raise RuntimeError('USB 连接操作未完成，请检查数据线和设备授权')
        if result.returncode:
            return b''
        return result.stdout

    def read(self, path, required=True):
        # Android exec-out can report a missing file as stdout with exit code 0.
        if not required:
            checked = subprocess.run([self.executable, '-s', self.serial, 'shell', 'test', '-f', path],
                                     capture_output=True, timeout=30,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if checked.returncode:
                return b''
        return self.run('exec-out', 'cat', path, required=required)

    def reverse(self, port):
        self.run('reverse', 'tcp:' + str(port), 'tcp:' + str(port))


def install(pad, pairing_token, port):
    pad.run('shell', 'test', '-d', VAULT)
    config_path = VAULT + '/.obsidian/community-plugins.json'
    before = pad.read(config_path)
    plugins = json.loads(before.decode('utf-8-sig'))
    if not isinstance(plugins, list) or not all(isinstance(x, str) for x in plugins):
        raise ValueError('平板插件列表格式异常，已停止，原文件未改')
    if PLUGIN not in plugins:
        plugins.append(PLUGIN)
    remote = VAULT + '/.obsidian/plugins/' + PLUGIN
    existing_data = pad.read(remote + '/data.json', required=False)
    data = json.loads(existing_data.decode('utf-8-sig')) if existing_data else {}
    if not isinstance(data, dict):
        raise ValueError('已有校对配置无法读取，已停止，原文件未改')
    paired = data.get('token') == pairing_token and data.get('port') == port
    data.update(token=pairing_token, port=port)
    package = {name: (PROJECT / 'pad-practice' / name).read_bytes() for name in FILES}
    package['data.json'] = existing_data if paired else (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    digest = hashlib.sha256(b''.join(package.values())).hexdigest()[:20]
    backup = PROJECT / '.debug/practice-install' / digest
    backup.mkdir(parents=True, exist_ok=True)
    if not (backup / 'community-plugins.before.json').exists():
        (backup / 'community-plugins.before.json').write_bytes(before)
    pad.run('shell', 'mkdir', '-p', remote)
    changed = False
    for name, raw in package.items():
        previous = pad.read(remote + '/' + name, required=False)
        if previous == raw:
            continue
        changed = True
        if previous and not (backup / ('before-' + name)).exists():
            (backup / ('before-' + name)).write_bytes(previous)
        path = backup / name
        path.write_bytes(raw)
        pad.run('push', str(path), remote + '/' + name)
        if pad.read(remote + '/' + name) != raw:
            raise RuntimeError('平板插件写入后校验失败，备份已保留')
    encoded = (json.dumps(plugins, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    if json.loads(before.decode('utf-8-sig')) != plugins:
        path = backup / 'community-plugins.json'
        path.write_bytes(encoded)
        pad.run('push', str(path), config_path)
        if pad.read(config_path) != encoded:
            raise RuntimeError('插件启用列表校验失败，备份已保留')
    return changed


def existing_server(port, lib):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        request = urllib.request.Request(f'http://127.0.0.1:{port}/api/practice-status',
                                         headers={'Authorization': 'Bearer ' + practice.token(lib)})
        with opener.open(request, timeout=3) as response:
            result = json.load(response)
        if result.get('library_id') != practice.library_id(lib):
            raise RuntimeError('另一份学习库正在运行，请先保存并关闭，再启动当前 USB 刷题')
        return True
    except urllib.error.HTTPError as exc:
        raise RuntimeError('电脑学习库仍是旧进程，请先保存并关闭学习库，再启动 USB 刷题') from exc
    except urllib.error.URLError:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--adb')
    parser.add_argument('--port', type=int, default=8021)
    parser.add_argument('--install-only', action='store_true')
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        raise ValueError('端口须在 1024 到 65535 之间')
    lib = libroot.resolve(str(PROJECT))
    executable = practice.find_codex()
    if not executable:
        raise RuntimeError('请先安装并打开电脑 Codex，使用 ChatGPT 登录')
    practice.ensure_subscription(executable)
    pad = Pad(find_adb(args.adb))
    changed = install(pad, practice.token(lib), args.port)
    if args.install_only:
        print('刷题校对插件已安装并校验；原手写插件未改。首次请保存后重开 Obsidian。')
        return
    server = None
    if not existing_server(args.port, lib):
        server = serve.make_server(lib, host='127.0.0.1', port=args.port)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    pad.reverse(args.port)
    print('USB 刷题已连接。Pad 打开计算题页，写完后点“上传”。')
    print(f'电脑查看逐步校对与答案：http://127.0.0.1:{args.port}/_practice')
    print('使用现有 GPT 订阅额度；请保持电脑和此窗口打开。关闭窗口即结束 USB 辅助连接。')
    if changed:
        print('首次安装或更新后，请先保存笔迹，再重开一次 Obsidian。')
    connected = True
    try:
        while True:
            time.sleep(4)
            try:
                pad.reverse(args.port)
                if not connected:
                    print('USB 已重新连接。Pad 可继续上传，逐步校对在电脑查看。')
                connected = True
            except (RuntimeError, subprocess.SubprocessError):
                if connected:
                    print('USB 已断开，手写仍可离线保存；重新插线后会恢复连接。')
                connected = False
    finally:
        pad.run('reverse', '--remove', 'tcp:' + str(args.port), required=False)
        if server:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    try:
        main()
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(str(exc))
        sys.exit(1)
