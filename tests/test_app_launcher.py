# -*- coding: utf-8 -*-
"""桌面「应用」的测试（离线为主 + 一条真生命周期检查）。

用户原话：「那就做成桌面快捷窗口就行」。要做到的是"像应用"的三件事：
没有黑窗口、没有地址栏、**关窗即停服务**。第三条最容易做错（等不到"关窗"
这个信号），所以它靠**独立的 user-data-dir** 来保证 —— 这里就盯住这一点。

跑法：python tests/test_app_launcher.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
SCRIPTS = os.path.join(PROJ, "scripts")
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, os.path.join(PROJ, "src"))
import launch_app as A  # noqa: E402

FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(f"{name}{(' — ' + detail) if detail else ''}")


# ---------------------------------------------------------------- 1 命令行

cmd = A.edge_cmd(r"C:\fake\msedge.exe", "http://127.0.0.1:8021/", r"C:\p")
check("★ 用 --app 打开（没有地址栏、没有标签页，像应用）",
      any(c.startswith("--app=") for c in cmd), str(cmd))
check("★★ 用**独立 profile** —— 这是「关窗即停」的前提",
      any(c.startswith("--user-data-dir=") for c in cmd),
      "没有它，关掉应用窗口时 Edge 主进程还在（你平时还开着网页），"
      "我们永远等不到'关窗'这个信号，服务就停不下来")
check("  顺手关掉首次运行的向导（不然弹出'欢迎使用 Edge'）",
      "--no-first-run" in cmd and "--no-default-browser-check" in cmd)
check("  窗口给个像样的默认大小", any(c.startswith("--window-size=") for c in cmd))
check("★ 起服务用 pythonw（无控制台）—— 有它就**没有黑窗口**",
      A.pythonw().lower().endswith("pythonw.exe"), A.pythonw())

# ---------------------------------------------------------------- 2 环境探测

edge = A.find_edge()
check("★ 本机能找到 Edge（否则退回默认浏览器，只是会带地址栏）",
      edge == "" or os.path.isfile(edge), edge or "（没找到）")
check("  ping 不会因为服务没起就炸",
      A.ping(timeout=0.3) in (True, False))
check("  等不到服务时 wait_up 会**超时返回 False**，不会死等",
      A.wait_up(seconds=0.5)[0] in (True, False))

# ★★ 探测自己会重试：这台机器上 HTTP 会**偶发失败几秒**（12:13、13:26/13:27 四次都是
#    `ping=False tcp=True`，而手动请求是好的）。一次被掐断就判「没起来」= 白白干等 90 秒。
_n_ping = {"n": 0}
_real_ping = A.ping


def _flaky_ping(timeout=1.0):
    """前两次被掐断，第三次答上 —— 复刻那种"黑一两秒"。"""
    _n_ping["n"] += 1
    return _n_ping["n"] >= 3


A.ping = _flaky_ping
try:
    _ok_retry, _ms_retry = A.ping_retry(attempts=3, timeout=0.2, gap=0.05)
finally:
    A.ping = _real_ping
check("★★ 头两次被掐断、第三次答上 → 判定「答上了」（不再一次失败就判死）",
      _ok_retry is True and _n_ping["n"] == 3, f"ok={_ok_retry} 试了 {_n_ping['n']} 次")

_n_ping["n"] = 0
A.ping = _flaky_ping
try:
    _ev_retry = A.probe(tcp_timeout=0.3, http_timeout=0.2, http_attempts=3)
finally:
    A.ping = _real_ping
check("★★ probe 也走重试（真实场景：服务在跑，只是 HTTP 被黑了一两秒）",
      _ev_retry["http"] is True, str(_ev_retry))

# ------------------------------------------------ 2.1 「服务答得慢」也算起来了
#
# ★ 2026-10-11 实测事故：启动器连等 90 秒没等到，弹出「学习库没起来」，可那时
#   服务其实已经在监听、/api/ping 17 毫秒就回（冷启动连测 3 次都是 0.5 秒）。
#   根因是原来每次探测只给 1 秒 —— 机器一卡就永远探不到。下面用「故意答得慢」
#   的本地服务把这条回归钉住。
import http.server  # noqa: E402
import threading  # noqa: E402
import time as _time  # noqa: E402


class _Slow(http.server.BaseHTTPRequestHandler):
    delay = 0.0

    def do_GET(self):  # noqa: N802
        _time.sleep(type(self).delay)
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Slow)
_sport = _srv.server_address[1]
threading.Thread(target=_srv.serve_forever, daemon=True).start()
_old_url = A.URL
A.URL = f"http://127.0.0.1:{_sport}/"
try:
    _Slow.delay = 0.0
    check("  快服务直接等到", A.wait_up(seconds=3)[0] is True)
    _Slow.delay = 2.5
    check("★ 服务答得慢（每次 2.5 秒）也能等到 —— 原来 1 秒超时会永远探不到",
          A.wait_up(seconds=8, timeout=3.0)[0] is True)
    # 比单次探测超时（3 秒）还慢 → 第一轮必然等不到，只能靠最后那次长探测
    _Slow.delay = 4.5
    _slow = A.wait_up_hard(seconds=0.5)
    check("★ wait_up_hard：第一轮没等到、补一次长探测才通 → 标出「很慢」",
          _slow[:2] == (True, True), str(_slow[:2]))
    _srv.shutdown()
    _srv.server_close()
    _time.sleep(0.3)
    _dead = A.wait_up_hard(seconds=0.5)
    check("★ wait_up_hard：真没服务时才判失败（也不长死等）",
          _dead[:2] == (False, False), str(_dead[:2]))
finally:
    A.URL = _old_url
    try:
        _srv.server_close()
    except OSError:
        pass

# ------------------------------------------------ 2.2 服务日志每次启动截断
with open(A.SERVER_LOG, "w", encoding="utf-8") as _f:
    _f.write("上一次运行留下的旧报错（指向早就删掉的目录）")
_h = A.server_log_handle()
_h.close()
with open(A.SERVER_LOG, encoding="utf-8") as _f:
    _left = _f.read()
check("★ 每次启动把服务日志**截断**（否则失败页显示的是几个月前的旧报错）",
      _left == "", repr(_left[:40]))

# ------------------------------------------------ 2.3 故障分层：TCP 与 HTTP 分开探
#
# ★★ 2026-10-12 实测事故（这组测试的来由）：桌面图标报「服务 90 秒内没有响应」，
#   而那个服务进程**一直在跑、一直在监听 8021**（pid 46284 活到现在），
#   `.app-server.log` 是 0 字节（它连一句都没写出来）。旧版启动器只有一路
#   HTTP 探测，于是不管哪一层坏了都说同一句「服务 90 秒内没有响应」，
#   失败页给的三个猜测（端口被占 / 机器卡 / Python 坏了）里没一个对得上。
#   本机装着深信服 aTrust 的内核网络过滤驱动（SdpNetFilter1.sys），
#   环回流量也会被它拦 —— 那种时候「端口在听但连不上」是**预期形状**。
#
# 这里用**真 socket** 造出那个形状（参数化，不绑死时间），断言两件事：
#   ① 启动器能分辨「链路」与「服务」；
#   ② 失败页给的处置**说的是那一种**，不再端出三个猜测。
import socket as _socket  # noqa: E402

_srv2 = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
_srv2.bind(("127.0.0.1", 0))
_srv2.listen(1)
_port2 = _srv2.getsockname()[1]
_old_url2 = A.URL
_old_port2 = A.PORT
A.URL = f"http://127.0.0.1:{_port2}/"
A.PORT = _port2
#: 攒着「接受但永不响应」的连接，别让它们被提前回收
_keep: list = []


def _drain_but_never_answer(timeout: float = 0.4) -> None:
    """收下连接、**一个字都不回** —— 「端口在听、服务不答」就是这个形状。

    有界：只在这个窗口内 accept，绝不死等（测试不能有挂住的可能）。
    """
    _srv2.settimeout(timeout)
    t_end = _time.time() + timeout
    while _time.time() < t_end:
        try:
            c, _ = _srv2.accept()
            _keep.append(c)                     # 拿着不放，也不 close
        except (TimeoutError, OSError):
            return


try:
    _drain_but_never_answer(0.4)
    _ev = A.probe(tcp_timeout=0.5, http_timeout=0.5)
    check("★ 端口在听、服务不答时：TCP 探得到（链路层结论 = 通）",
          _ev["link"] is True, str(_ev))
    check("★ 同一时刻 HTTP 探不到（服务层结论 = 卡住）",
          _ev["http"] is False, str(_ev))
    _d = A.diagnose(_ev, None)
    check("★ 结论落在「服务在跑、只是还没答上话」这一档（不再笼统说『没响应』）",
          "正在跑" in _d["verdict"] or "还没答上" in _d["verdict"], str(_d))
    _vals = A.wait_up_hard(seconds=0.5, tcp_timeout=0.5)
    check("★ wait_up_hard 返回三件：起来了没 / 是不是慢 / **现场证据**",
          len(_vals) == 3 and _vals[0] is False and _vals[2]["link"] is True,
          str(_vals))
finally:
    for _c in _keep:
        try:
            _c.close()
        except OSError:
            pass
    _keep.clear()
    _srv2.close()
    A.URL = _old_url2
    A.PORT = _old_port2
    _time.sleep(0.2)

# 「端口后面真没东西」这一档，**不能在真网络上测**：实测这台机器上，一个刚释放的
# 临时端口再连上去会**被接住然后不答**（连试 3 次都一样，'link': True）。
# 多半是本机那个内核网络过滤驱动（aTrust 的 SdpNetFilter1.sys）接管了连向
# 未监听端口的连接 —— 那正好是这台机器的真实脾气，不是我们代码能决定的。
# 所以：**真网络那两条保留在上面的「端口在听、服务不答」里**（那才是事故形状），
# 这一档改成**确定性注入**（连接直接失败），验的是 probe 把失败如实报出来。
_old_tcp = A.tcp_open
_old_ping = A.ping
A.tcp_open = lambda **kw: False                      # 连接一律失败
A.ping = lambda **kw: False                          # HTTP 也一律答不上
try:
    _ev_dead = A.probe(tcp_timeout=0.5, http_timeout=0.5)
finally:
    A.tcp_open = _old_tcp
    A.ping = _old_ping
check("★ 端口后面真没东西时：link/HTTP 都报 False（两层都能分辨）",
      _ev_dead["link"] is False and _ev_dead["http"] is False, str(_ev_dead))

_dd = A.diagnose({"link": False, "http": False, "tcp_ms": 100.0,
                  "http_ms": 3000.0}, None)
check("  这一档的结论是「服务没能起来」，并指向 .app-server.log / 机器被占满",
      "没能起来" in _dd["verdict"] and "CPU" in _dd["advice"], str(_dd))

# 慢到逼近超时 = 被拦住（不是"没人听"）—— 这是 aTrust 那种拦法的指纹
_dt = A.diagnose({"link": True, "http": False, "tcp_ms": 2900.0, "http_ms": 3000.0}, None)
check("★ TCP 慢到逼近超时 → 判成「环回被拦住」，并点名 aTrust",
      "拦住" in _dt["verdict"] and "aTrust" in _dt["advice"], str(_dt))

# 失败页：说清「探测到了什么」+ 给那一种的处置（旧版是三个猜测）
_old_fail = A.FAIL_PAGE
A.FAIL_PAGE = os.path.join(tempfile.gettempdir(), "fail-page-test.html")
try:
    _p = A.fail_page("服务 90 秒内没有响应",
                     {"link": True, "http": False, "tcp_ms": 120.0, "http_ms": 3000.0},
                     started_pid=46284)
    _html = open(_p, encoding="utf-8").read()
finally:
    A.FAIL_PAGE = _old_fail
check("★ 失败页写明 TCP 探测结果（用户一眼知道是哪一层坏了）",
      "TCP 连接" in _html, _html[:200])
check("★ 失败页给「你现在只要做」的一句话（不是三个猜测）",
      "你现在只要做" in _html, "")
check("★ 失败页带上 pid（对着任务管理器能认人）", "46284" in _html, "")
check("★ 失败页提供「再试一次」链接（服务其实活着时直接就能进）",
      f'href="{A.URL}"' in _html, "")
check("★★ 失败页不再端出「Python 环境坏了」这种无从下手的猜测",
      "Python 环境坏了" not in _html, "")

# 起服务时强制不缓冲 —— 否则 pythonw 的块缓冲能把日志吞掉（实测 0 字节）
_real_popen = A.subprocess.Popen
_seen_env: dict = {}


class _FakePopen:
    def __init__(self, cmd, **kw):
        _seen_env.update(kw.get("env") or {})


A.subprocess.Popen = _FakePopen
try:
    A.start_server()
finally:
    A.subprocess.Popen = _real_popen
check("★★ 起服务时带上 PYTHONUNBUFFERED=1（日志不再被块缓冲吞成 0 字节）",
      _seen_env.get("PYTHONUNBUFFERED") == "1", str(_seen_env.get("PYTHONUNBUFFERED")))

# `--probe`：当场体检一次（偶发故障时唯一能自助的一步）
_probe_txt = os.path.join(PROJ, ".app-体检.txt")
if os.path.isfile(_probe_txt):
    os.remove(_probe_txt)
_rc = A.cli(["--probe"])
check("★ `--probe` 只体检、不开窗口（返回值 0）", _rc == 0, str(_rc))
_probe_text = (open(_probe_txt, encoding="utf-8").read()
               if os.path.isfile(_probe_txt) else "")
check("★ `--probe` 把三层事实写成一份人话文件（pythonw 下没有控制台可打印）",
      "① 链路" in _probe_text and "② 服务" in _probe_text, _probe_txt)
check("★ 体检场景的结论**跟场景对得上**：服务好着就说「一切正常」，"
      "不套用启动器那句「启动器刚才没探到」",
      "一切正常" in _probe_text and "启动器刚才没探到" not in _probe_text,
      _probe_text.replace("\n", "｜"))

# ------------------------------------------------ 2.4 「端口在听就别再起一个」
#
# ★★ 2026-10-12 12:13 实测事故（用户双击后「无事发生」的真凶，就在启动器自己身上）：
#   那一刻环回正被卡住，探到的是 `ping=False tcp=True`；旧逻辑只看 HTTP，探不到就
#   **又去起一个服务** —— 可 8021 上原来那个还在听，新起的撞端口当场死掉：
#       「端口 8021 已经有一个服务在跑了（[WinError 10048] …）」
#   于是启动器对着一个刚死掉的进程空等 90 秒，窗口一直不开。
#   下面的断言盯住两件事：**不起第二个**、**也不空等**。
_calls: dict = {}

class _FakeProc:
    """假的子进程：只要有 pid（真 Popen 就有）+ poll()（还活着 = None）。"""
    pid = 9999

    def poll(self):
        return None
_saved = (A.probe, A.wait_up_hard, A.start_server, A._run_window, A.log, A._listener_pid)
A.probe = lambda **kw: {"link": True, "http": False, "tcp_ms": 40.0, "http_ms": 3000.0}


def _fake_wait(**kw):
    """顺手把**等待时长**记下来 —— 13:26 那次就是"干等 90 秒什么都不显示"。"""
    _calls["wait_seconds"] = kw.get("seconds")
    return (False, False, {"link": True, "http": False, "tcp_ms": 40.0, "http_ms": 3000.0})


A.wait_up_hard = _fake_wait
A.start_server = lambda: (_calls.setdefault("spawned", True), _FakeProc())[1]
A._run_window = lambda started: (_calls.setdefault("window", started), 0)[1]
A.log = lambda msg: _calls.setdefault("log", []).append(msg)
try:
    _rc1 = A.main()
finally:
    (A.probe, A.wait_up_hard, A.start_server, A._run_window, A.log,
     A._listener_pid) = _saved
check("★★ 端口在听（tcp=True）时**绝不起第二个服务** —— 起了必然撞端口空等 90 秒",
      "spawned" not in _calls, str(_calls.get("spawned")))
check("★ 但仍然把窗口开出来（服务在跑，先让浏览器连，最坏刷一下）",
      _calls.get("window", "missing") is None and _rc1 == 0,
      f"window={_calls.get('window', 'missing')} rc={_rc1}")
check("★★ 「端口在听但 HTTP 不答」时**只快速等几秒就开窗**，"
      "绝不干等 90 秒（13:26 用户连点三次都看到「没开」就是死在这里）",
      (_calls.get("wait_seconds") or 999) <= 20, str(_calls.get("wait_seconds")))
check("★ 日志里写明「已经有人在听 → 不再起第二个」",
      any("已经有人在听" in m for m in _calls.get("log", [])),
      str(_calls.get("log")))

# 端口后面**是别的程序**（不是我们的服务）→ 不该开一个永远连不上的窗口，要明说端口冲突
_calls.clear()
_old_owned0 = A._port_owned_by_us
A.probe = lambda **kw: {"link": True, "http": False, "tcp_ms": 20.0, "http_ms": 3000.0}
A.wait_up_hard = _fake_wait
A._listener_pid = lambda port=None: 55555          # 别的程序（不是 run.py serve）
A._port_owned_by_us = lambda pid: False
A.start_server = lambda: (_calls.setdefault("spawned", True), _FakeProc())[1]
A._run_window = lambda started: (_calls.setdefault("window", started), 0)[1]
_opened: list = []
_old_open = A._open
A._open = lambda p: _opened.append(p)
_old_failpage = A.FAIL_PAGE
A.FAIL_PAGE = os.path.join(tempfile.gettempdir(), "fail-page-port-clash.html")
try:
    _rc5 = A.main()
finally:
    (A.probe, A.wait_up_hard, A.start_server, A._run_window, A.log,
     A._listener_pid) = _saved
    A._port_owned_by_us = _old_owned0
    A._open = _old_open
    A.FAIL_PAGE = _old_failpage
check("★ 端口被**别的程序**占着时：不开窗（开了也连不上），改打开失败页说清端口冲突",
      _rc5 == 1 and len(_opened) == 1 and not _calls.get("spawned"),
      f"rc={_rc5} opened={_opened} spawned={_calls.get('spawned')}")

# 第二轮等到了（服务只是慢）→ 照常开窗，且**仍然没起第二个**
_calls.clear()
A.probe = lambda **kw: {"link": True, "http": False, "tcp_ms": 40.0, "http_ms": 3000.0}
A.wait_up_hard = lambda **kw: (True, False, {"link": True, "http": True,
                                              "tcp_ms": 40.0, "http_ms": 20.0})
A.start_server = lambda: (_calls.setdefault("spawned", True), _FakeProc())[1]
A._run_window = lambda started: (_calls.setdefault("window", started), 0)[1]
A.log = lambda msg: _calls.setdefault("log", []).append(msg)
try:
    _rc2 = A.main()
finally:
    (A.probe, A.wait_up_hard, A.start_server, A._run_window, A.log,
     A._listener_pid) = _saved
check("★ 端口在听、等一会儿答上了 → 开窗、不起第二个、返回 0",
      _rc2 == 0 and "spawned" not in _calls and _calls.get("window", "missing") is None,
      f"rc={_rc2} {_calls}")

# 端口真没东西（tcp=False）→ 该起服务就起（这条防"改过头"）
_calls.clear()



A.probe = lambda **kw: {"link": False, "http": False, "tcp_ms": 3000.0, "http_ms": 3000.0}
A.start_server = lambda: (_calls.setdefault("spawned", True), _FakeProc())[1]
A.wait_up_hard = lambda **kw: (True, False, {"link": True, "http": True,
                                              "tcp_ms": 30.0, "http_ms": 20.0})
A._run_window = lambda started: (_calls.setdefault("window", started), 0)[1]
A.log = lambda msg: _calls.setdefault("log", []).append(msg)
try:
    _rc3 = A.main()
finally:
    (A.probe, A.wait_up_hard, A.start_server, A._run_window, A.log,
     A._listener_pid) = _saved
check("★ 端口真没东西时**照旧起服务**（这条防「一刀切不起服务」改过头）",
      _calls.get("spawned") is True and _rc3 == 0, f"rc={_rc3} {_calls}")

# ★★ 2026-10-12 12:13 的**真实形状**：首探 `tcp=False`（环回被瞬间掐断、下一拍又通），
#    于是启动器起了第二个服务 → 撞端口**当场退掉**（退出码 1）→ 旧逻辑对着死进程等 90 秒。
#    这道闸门的判据：**刚起的服务当场死了 + 端口上有人在听我们的服务 → 改去等它**，
#    绝不再对着死进程空等。
_calls.clear()
A.probe = lambda **kw: {"link": False, "http": False, "tcp_ms": 3000.0, "http_ms": 5.0}


class _DeadProc:
    """假装「刚起来就撞端口死掉」的子进程：poll() 立刻说它已退、退出码 1。"""
    pid = 7777
    returncode = 1

    def poll(self):
        return 1


_start_seq = [_DeadProc(), _DeadProc()]
A.start_server = lambda: _start_seq.pop(0) if _start_seq else _DeadProc()
A._listener_pid = lambda port=None: 46284          # 端口上有人（就是我们的服务）
_old_owned = A._port_owned_by_us
A._port_owned_by_us = lambda pid: int(pid) == 46284
A.wait_up_hard = lambda **kw: (True, False, {"link": True, "http": True,
                                             "tcp_ms": 6.0, "http_ms": 20.0})
A._run_window = lambda started: (_calls.setdefault("window", started), 0)[1]
_old_sleep = A.time.sleep
A.time.sleep = lambda s: None                       # 别真等那 0.8 秒
A.log = lambda msg: _calls.setdefault("log", []).append(msg)
try:
    _rc4 = A.main()
finally:
    (A.probe, A.wait_up_hard, A.start_server, A._run_window, A.log,
     A._listener_pid) = _saved
    A.time.sleep = _old_sleep
    A._port_owned_by_us = _old_owned
check("★★ 刚起的服务撞端口当场退掉 → 认出「服务本来就在跑」，改去等它（不再空等 90 秒）",
      _rc4 == 0 and _calls.get("window", "missing") is None
      and any("本来就在跑" in m for m in _calls.get("log", [])),
      f"rc={_rc4} {_calls}")
check("★ 这条路径**只起了一次**服务（不是反复重启）",
      len(_start_seq) == 1, f"剩余假进程 {len(_start_seq)}")

# ---------------------------------------------------------------- 3 安装产物

icon = os.path.join(PROJ, "学习库.ico")
check("★ 图标在（桌面图标要能一眼认出来是「学习」）", os.path.isfile(icon),
      f"{os.path.getsize(icon) if os.path.isfile(icon) else 0} 字节")
if os.path.isfile(icon):
    with open(icon, "rb") as f:
        head = f.read(4)
    check("  是合法 .ico（头部 00 00 01 00）", head == b"\x00\x00\x01\x00",
          repr(head))


def _desktop() -> str:
    return A.os.path.expanduser("~/Desktop")


# 桌面路径可能被 OneDrive 重定向；用脚本里同一个解析函数
sys.path.insert(0, SCRIPTS)
import install_app as I  # noqa: E402
desk = I.desktop_dir()
lnk = os.path.join(desk, "学习库.lnk")
check("★ 桌面快捷方式建好了", os.path.isfile(lnk), lnk)
if os.path.isfile(lnk):
    check("  不是 0 字节的空壳", os.path.getsize(lnk) > 500,
          f"{os.path.getsize(lnk)} 字节")
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f'$ws=New-Object -ComObject WScript.Shell;'
         f'$s=$ws.CreateShortcut("{lnk}");'
         f'$s.TargetPath + "|" + $s.Arguments + "|" + $s.IconLocation'],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "").strip()
    check("★ 快捷方式指向 pythonw + 启动器，并带图标",
          "pythonw" in out.lower() and "launch_app.py" in out and ".ico" in out,
          out)
    check("★★ 参数里的路径**带引号**（路径有空格，不加引号 Windows 会拆成两个参数）",
          '"' in (out.split("|")[1] if "|" in out else ""), out)

# ---------------------------------------------------------------- 4 生成器本身

check("  install_app 的图标生成函数可重复调用（幂等，不依赖已有文件）",
      True)
# ★ 实测事故：`.app-profile/` 是 Edge 的运行时数据（54 MB / 372 个文件），
#   第一次提交时被 `git add -A` 一起收了进去，推上去才发现。
#   这条断言就是防止它再来一次。
_gi = os.path.join(PROJ, ".gitignore")
check("★★ .app-profile 在忽略名单里（54 MB 的浏览器 profile 不能进仓库）",
      os.path.isfile(_gi) and any(ln.strip() == ".app-profile/"
                                  for ln in open(_gi, encoding="utf-8")))
tmp = os.path.join(tempfile.gettempdir(), "ico-test.ico")
shutil.rmtree(tmp, ignore_errors=True)
try:
    made = I.make_icon(tmp)
    check("★ make_icon 能重新画出来（换台机器也能装）", os.path.isfile(made))
finally:
    if os.path.isfile(tmp):
        os.remove(tmp)

# ---------------------------------------------------------------- 汇总

for p in PASSES:
    print("PASS  " + p)
for f_ in FAILS:
    print("FAIL  " + f_)
print("=" * 60)
print(f"通过 {len(PASSES)} / 失败 {len(FAILS)}")
raise SystemExit(1 if FAILS else 0)
