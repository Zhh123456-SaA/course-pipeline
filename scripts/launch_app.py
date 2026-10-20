"""学习库桌面启动器：单一控制器、真实健康检查、有界恢复与本地诊断。"""
from __future__ import annotations

import html
import json
import os
import re
import socket
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
try:
    PORT = int(os.environ.get('COURSE_PORT') or 8021)
    if not 1 <= PORT <= 65535:
        raise ValueError('port range')
except ValueError:
    PORT = 8021
URL = f'http://127.0.0.1:{PORT}/'
PROFILE = os.path.join(ROOT, '.app-profile')
LOG = os.path.join(ROOT, '.app-launch.log')
SERVER_LOG = os.path.join(ROOT, '.app-server.log')
FAIL_PAGE = os.path.join(ROOT, '.app-启动失败.html')
LOCK_FILE = os.path.join(ROOT, '.app-launch.lock')
STATE_FILE = os.path.join(ROOT, '.app-runtime.json')
READY_FILE = os.path.join(ROOT, '.app-ready.json')
REPORT_FILE = os.path.join(ROOT, '.app-体检.txt')
SERVICE = 'course-pipeline'
EDGE_CANDIDATES = (
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
)


def log(msg: str) -> None:
    try:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S') + '  ' + msg + '\n')
    except OSError:
        pass


def library() -> str:
    src = os.path.join(ROOT, 'src')
    if src not in sys.path:
        sys.path.insert(0, src)
    import libroot
    return libroot.resolve(ROOT)


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def set_target(port: int) -> None:
    global PORT, URL
    if not 1 <= int(port) <= 65535:
        raise ValueError('服务端口无效')
    PORT = int(port)
    URL = f'http://127.0.0.1:{PORT}/'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def http_open(url: str, timeout: float):
    # 仅此本机请求绕过代理，不修改用户或系统代理配置。
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect()).open(url, timeout=timeout)


def inspect_service(timeout: float = 0.7) -> dict:
    for path in ('api/health', 'api/ping'):
        try:
            with http_open(URL + path, timeout) as response:
                if response.status != 200:
                    continue
                raw = response.read(16385)
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeError):
                return {'state': 'foreign', 'detail': '该地址响应了其他网页，未确认是学习库'}
            if (isinstance(data, dict) and data.get('ok') is True
                    and isinstance(data.get('library'), str)
                    and _same_path(data['library'], library())
                    and (data.get('service') == SERVICE
                         or (path == 'api/ping' and 'engine' in data))):
                return {'state': 'ready', 'data': data}
            return {'state': 'foreign', 'detail': '服务身份或学习库路径不匹配'}
        except urllib.error.HTTPError as exc:
            if 300 <= exc.code < 400 or (exc.code == 404 and path == 'api/ping'):
                return {'state': 'foreign', 'detail': '该地址未提供学习库健康接口'}
            if exc.code == 404:
                continue  # 兼容未提供 /api/health 的旧服务。
        except (urllib.error.URLError, OSError, ValueError):
            pass
    return {'state': 'unresponsive'}


def ping(timeout: float = 1.0) -> bool:
    return inspect_service(timeout)['state'] == 'ready'


def tcp_open(host: str = '127.0.0.1', port: int | None = None, timeout: float = 0.3) -> bool:
    try:
        with socket.create_connection((host, int(port or PORT)), timeout=timeout):
            return True
    except OSError:
        return False


def ping_retry(attempts: int = 3, timeout: float = 0.7, gap: float = 0.2) -> tuple[bool, float]:
    start = time.monotonic()
    for i in range(max(1, attempts)):
        if ping(timeout):
            return True, (time.monotonic() - start) * 1000 / (i + 1)
        if i + 1 < attempts:
            time.sleep(gap)
    return False, (time.monotonic() - start) * 1000 / max(1, attempts)


def probe(tcp_timeout: float = 0.3, http_timeout: float = 0.7, http_attempts: int = 2) -> dict:
    start = time.monotonic()
    link = tcp_open(timeout=tcp_timeout)
    tcp_ms = (time.monotonic() - start) * 1000
    healthy, http_ms = ping_retry(http_attempts, http_timeout)
    return {'link': link, 'http': healthy, 'tcp_ms': tcp_ms, 'http_ms': http_ms}


def _read(path: str) -> dict:
    try:
        with open(path, encoding='utf-8') as f:
            value = json.load(f)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: str, value: dict) -> None:
    tmp = path + '.' + uuid.uuid4().hex + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(value, f, ensure_ascii=False, sort_keys=True)
        os.replace(tmp, path)
    finally:
        if os.path.isfile(tmp):
            os.remove(tmp)


class InstanceLock:
    """锁文件可留在磁盘；互斥由操作系统持有，进程退出自动释放。"""
    def __init__(self, path: str):
        self.path, self.file, self.acquired = path, None, False

    def __enter__(self):
        self.file = open(self.path, 'a+b')
        if os.path.getsize(self.path) == 0:
            self.file.write(b'0')
            self.file.flush()
        self.file.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.acquired = True
        except OSError:
            pass
        return self

    def __exit__(self, *args):
        if self.file:
            if self.acquired:
                self.file.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.file.fileno(), fcntl.LOCK_UN)
            self.file.close()


def find_edge() -> str:
    return next((p for p in EDGE_CANDIDATES if os.path.isfile(p)), '')


def pythonw() -> str:
    exe = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
    return exe if os.path.isfile(exe) else sys.executable


def edge_cmd(edge: str, url: str | None = None, profile: str | None = None) -> list[str]:
    return [edge, '--app=' + (url or URL), '--user-data-dir=' + (profile or PROFILE),
            '--no-first-run', '--no-default-browser-check', '--window-size=1280,900']


def server_log_handle():
    # 每次输出独立；保留上一轮证据，避免反复启动把故障日志擦掉。
    try:
        if os.path.isfile(SERVER_LOG):
            import shutil
            shutil.copyfile(SERVER_LOG, SERVER_LOG + '.previous')
        return open(SERVER_LOG, 'wb')
    except OSError:
        return subprocess.DEVNULL


def start_server(port: int | None = None) -> subprocess.Popen | None:
    out = server_log_handle()
    token = uuid.uuid4().hex
    env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8')
    command = [pythonw(), '-B', os.path.join(HERE, 'app_server.py'),
               '--port', str(PORT if port is None else port), '--library', library(),
               '--log', SERVER_LOG, '--ready', READY_FILE, '--token', token]
    try:
        proc = subprocess.Popen(command, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                                env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        proc._course_owned = True
        proc._course_token = token
        log(f'起服务 pid={proc.pid} port={PORT if port is None else port}')
        return proc
    except OSError as exc:
        log(f'起服务失败：{exc}')
        return None
    finally:
        if hasattr(out, 'close'):
            out.close()


def wait_service(proc=None, seconds: float = 25) -> tuple[bool, dict]:
    end = time.monotonic() + seconds
    evidence = {'link': False, 'http': False}
    while time.monotonic() < end:
        if proc is not None:
            code = proc.poll()
            if code is not None:
                return False, dict(evidence, exit_code=code)
            ready = _read(READY_FILE)
            if (ready.get('pid') != proc.pid or ready.get('token') != proc._course_token
                    or ready.get('service') != SERVICE
                    or not isinstance(ready.get('library'), str)
                    or not _same_path(ready['library'], library())):
                time.sleep(0.15)
                continue
            set_target(ready['port'])
        if ping(timeout=min(0.6, max(0.05, end - time.monotonic()))):
            return True, {'link': True, 'http': True}
        time.sleep(0.15)
    return False, dict(evidence, link=tcp_open())


def wait_up(seconds: float = 25, timeout: float = 3, tcp_timeout: float = 3):
    return wait_service(seconds=seconds)


def wait_up_hard(seconds: float = 25, tcp_timeout: float = 3):
    ok, evidence = wait_service(seconds=seconds)
    return ok, False, evidence


def _listener_pid(port: int | None = None) -> int | None:
    try:
        result = subprocess.run(['powershell', '-NoProfile', '-Command',
            f'(Get-NetTCPConnection -State Listen -LocalPort {int(port or PORT)} '
            '-ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess)'],
            capture_output=True, text=True, timeout=5)
        return int(result.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _port_owned_by_us(pid: int) -> bool | None:
    try:
        result = subprocess.run(['powershell', '-NoProfile', '-Command',
            '[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); '
            f'(Get-CimInstance Win32_Process -Filter "ProcessId={int(pid)}").CommandLine'],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=5)
        command = (result.stdout or '').strip().replace('/', '\\').casefold()
        if result.returncode or not command:
            return None
        paths = [os.path.join(ROOT, 'run.py'), os.path.join(HERE, 'app_server.py')]
        return any(p.replace('/', '\\').casefold() in command for p in paths)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def kill_profile_edges() -> int:
    """兼容旧调用方；不再终止应用窗口或清理浏览器 profile。"""
    return 0


def stop_server(proc) -> None:
    if proc is None or getattr(proc, '_course_owned', False) is not True or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
        log(f'已停自建服务 pid={proc.pid}')
    except (OSError, subprocess.TimeoutExpired):
        log(f'自建服务 pid={proc.pid} 停止超时，未强杀以免打断数据保存')


def _saved_target() -> bool:
    state = _read(STATE_FILE)
    try:
        url = urllib.parse.urlsplit(state.get('url') or '')
        if (url.scheme != 'http' or url.hostname != '127.0.0.1'
                or not _same_path(state.get('library') or '', library())):
            return False
        set_target(url.port)
        return True
    except (TypeError, ValueError):
        return False


def publish_runtime() -> None:
    _write(STATE_FILE, {'url': URL, 'library': library(), 'controller_pid': os.getpid()})


def ensure_service():
    if not os.path.isdir(library()):
        raise RuntimeError('学习库目录不存在，请检查 library.path：' + library())
    requested_port = PORT
    if _saved_target() and ping():
        return None
    set_target(requested_port)
    found = inspect_service()
    if found['state'] == 'ready':
        return None
    occupied = tcp_open()
    if occupied and found['state'] != 'foreign':
        if wait_service(seconds=5)[0]:
            return None
        pid = _listener_pid()
        if not pid or _port_owned_by_us(pid) is not False:
            raise RuntimeError(f'端口 {PORT} 在监听，但服务尚未确认就绪；未终止未知/现有进程。')
    port = 0 if occupied or found['state'] == 'foreign' else PORT
    if port == 0:
        log('端口被其他服务占用，改用系统分配的本机空闲端口，不结束占用者')
    child = start_server(port)
    if child is None:
        raise RuntimeError('无法创建服务进程，详见启动日志')
    ok, evidence = wait_service(child)
    if ok:
        return child
    if child.poll() is not None and ping():
        return None  # 首次探测与 bind 之间另一个学习库已先启动成功。
    stop_server(child)
    raise RuntimeError('服务进程提前退出，退出码 ' + str(evidence['exit_code'])
                       if 'exit_code' in evidence else '服务在 25 秒内未就绪，详见本次服务日志')


def diagnose(ev: dict | None, started_pid: int | None = None, context: str = 'launch') -> dict:
    ev = ev or {}
    if ev.get('http'):
        verdict = '一切正常：已确认学习库服务与库目录' if context == 'probe' else '学习库服务已就绪'
        advice = '点下面的按钮打开工作台；已有窗口可刷新。'
    elif ev.get('link'):
        verdict = '端口可以连接，但尚未确认学习库服务正常'
        advice = '再次双击学习库重试；仍失败时查看下面的本次日志。'
    else:
        verdict = '未连接到学习库服务'
        advice = '再次双击学习库；如果仍失败，下面会保留启动错误和日志位置。'
    facts = [f'TCP 连接：{"通" if ev.get("link") else "不通"}',
             f'HTTP 学习库身份：{"已确认" if ev.get("http") else "未确认"}']
    if started_pid:
        facts.append(f'服务进程 pid {started_pid}')
    if 'exit_code' in ev:
        facts.append('进程退出码：' + str(ev['exit_code']))
    return {'verdict': verdict, 'advice': advice, 'facts': facts}


def fail_page(reason: str, ev: dict | None = None, started_pid: int | None = None) -> str:
    try:
        with open(SERVER_LOG, encoding='utf-8', errors='replace') as f:
            tail = f.read()[-6000:]
    except OSError:
        tail = '（还没有服务输出，请查看启动日志）'
    diagnosis = diagnose(ev, started_pid)
    esc = html.escape
    body = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<title>学习库启动诊断</title><style>body{font:16px/1.8 "Microsoft YaHei",sans-serif;'
            'max-width:850px;margin:40px auto;padding:20px;background:#f6f7f5;color:#172522}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#fff;padding:16px;border:1px solid #ddd}'
            'a{color:#186b52}code{overflow-wrap:anywhere}</style><h1>学习库暂未打开</h1>'
            '<h2>' + esc(diagnosis['verdict']) + '</h2><p><b>原始错误：</b>' + esc(reason) + '</p>'
            '<p><b>你现在只要做：</b>' + esc(diagnosis['advice']) + '</p><ul>'
            + ''.join('<li>' + esc(f) + '</li>' for f in diagnosis['facts']) + '</ul>'
            + '<p><a href="' + esc(URL, quote=True) + '">再试一次（打开工作台）</a></p>'
            + '<p>启动日志：<code>' + esc(LOG) + '</code><br>本次服务日志：<code>'
            + esc(SERVER_LOG) + '</code></p><pre>' + esc(tail) + '</pre></html>')
    with open(FAIL_PAGE, 'w', encoding='utf-8') as f:
        f.write(body)
    return FAIL_PAGE


def _open(path_or_url: str) -> None:
    try:
        os.startfile(path_or_url)
    except (OSError, AttributeError):
        import webbrowser
        if not webbrowser.open(path_or_url):
            raise RuntimeError('系统浏览器无法打开：' + path_or_url)


def _show_failure(reason: str, evidence: dict | None = None) -> int:
    log(reason)
    try:
        _open(fail_page(reason, evidence))
    except Exception as exc:
        log(f'无法展示诊断页面：{exc}')
        if os.name == 'nt':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, '学习库暂未打开。\n' + reason + '\n日志：' + LOG,
                                            '学习库启动诊断', 0)
    return 1


def _profile_matches(command: str) -> bool:
    match = re.search(r'(?:"--user-data-dir=([^"]+)"|--user-data-dir(?:=|\s+)"([^"]+)"'
                      r'|--user-data-dir(?:=|\s+)([^\s"]+))', command)
    return bool(match and _same_path(next(v for v in match.groups() if v is not None), PROFILE))


def _profile_window():
    """Edge 委派窗口时，只等待该完整 profile 的主进程，不终止或接管别的浏览器。"""
    if os.name != 'nt':
        return None
    literal = PROFILE.replace("'", "''")
    query = ("[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); "
             "ConvertTo-Json -Compress -InputObject @(Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
             "Where-Object { $_.CommandLine -and $_.CommandLine -notmatch '--type=' "
             f"-and $_.CommandLine.Contains('{literal}') }} | "
             'Select-Object ProcessId,CommandLine)')
    try:
        result = subprocess.run(['powershell', '-NoProfile', '-Command', query],
                                capture_output=True, text=True, encoding='utf-8', timeout=5)
        rows = json.loads(result.stdout)
        if not isinstance(rows, list):
            rows = [rows]
        hit = next((p for p in rows if isinstance(p, dict)
                    and _profile_matches(p.get('CommandLine') or '')), None)
        if hit is None:
            return None
        pid = int(hit['ProcessId'])
        # .NET WaitForExit 持有进程对象；该辅助进程只等待，不执行 Stop-Process。
        wait = (f'try {{ $p=Get-Process -Id {pid} -ErrorAction Stop; '
                '$p.WaitForExit(); exit 0 } catch { exit 1 }')
        return subprocess.Popen(['powershell', '-NoProfile', '-WindowStyle', 'Hidden', '-Command', wait],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _run_window(started) -> int:
    edge = find_edge()
    if not edge:
        log('未找到 Edge，使用默认浏览器；服务保留，不读取 pythonw 的空 stdin')
        _open(URL)
        return 0
    try:
        browser = subprocess.Popen(edge_cmd(edge))
    except OSError as exc:
        log(f'Edge 启动失败，改用默认浏览器：{exc}')
        _open(URL)
        return 0
    try:
        browser.wait(timeout=0.8)
    except subprocess.TimeoutExpired:
        pass
    else:
        # 委派给已有 Edge 实例不等于用户关窗，绝不杀实例或停共享服务。
        adopted = _profile_window()
        if adopted is None:
            log('Edge 将窗口交给已有实例；保留服务并打开工作台')
            _open(URL)
            return 0
        browser = adopted
        log('Edge 已委派窗口，等待本应用完整 profile 的现有主进程')
    restarts = 0
    while browser.poll() is None:
        if started is not None and started.poll() is not None:
            if restarts >= 2:
                return _show_failure('自建服务连续退出，已停止自动重启以保留错误现场')
            restarts += 1
            log(f'自建服务异常退出，恢复第 {restarts}/2 次')
            started = start_server(PORT)
            if started is None or not wait_service(started)[0]:
                stop_server(started)
                return _show_failure('自建服务未能恢复，请查看本次服务日志')
            publish_runtime()
            log('自建服务已恢复，原窗口刷新即可；未自动刷新以保留正在输入的内容')
        time.sleep(0.5)
    stop_server(started)
    return 0


def _reopen_existing() -> int:
    end = time.monotonic() + 6
    while time.monotonic() < end:
        if _saved_target() and ping(timeout=0.4):
            edge = find_edge()
            if edge:
                try:
                    subprocess.Popen(edge_cmd(edge))
                except OSError:
                    _open(URL)
            else:
                _open(URL)
            log('重复打开：复用现有服务/窗口，未清理旧窗口、未启动第二个控制器')
            return 0
        time.sleep(0.2)
    return _show_failure('已有启动器正在启动或恢复，请稍后再试；未结束任何已有进程')


def main() -> int:
    log('启动控制器 pid=' + str(os.getpid()))
    with InstanceLock(LOCK_FILE) as lock:
        if not lock.acquired:
            return _reopen_existing()
        started = ensure_service()
        publish_runtime()
        log('服务已就绪：' + URL)
        return _run_window(started)


def cli(argv: list[str]) -> int:
    try:
        if '--probe' in argv:
            _saved_target()
            evidence = probe()
            diagnosis = diagnose(evidence, context='probe')
            text = (time.strftime('时间：%Y-%m-%d %H:%M:%S') + '\n目标：' + URL
                    + '\n① 链路：' + ('通' if evidence['link'] else '不通')
                    + '\n② 服务：' + ('已确认' if evidence['http'] else '未确认')
                    + '\n③ 结论：' + diagnosis['verdict'] + '\n' + diagnosis['advice'] + '\n')
            with open(REPORT_FILE, 'w', encoding='utf-8') as f:
                f.write(text)
            log('体检：' + diagnosis['verdict'])
            return 0 if evidence['http'] else 1
        return main()
    except Exception as exc:
        log(traceback.format_exc())
        return _show_failure(str(exc))


if __name__ == '__main__':
    raise SystemExit(cli(sys.argv[1:]))
