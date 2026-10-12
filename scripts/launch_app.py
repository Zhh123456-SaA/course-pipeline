# -*- coding: utf-8 -*-
"""双击桌面图标 = 进学习工作台（像应用，不像网站）。

用户原话：「那就做成桌面快捷窗口就行」。要做到三件事：

1. **没有黑窗口**：服务用 `pythonw.exe` 静默起来（`print` 在 pythonw 下是安全的：
   CPython 的 print 遇到 `sys.stdout is None` 会直接返回）。
2. **没有地址栏/标签页**：Edge 的 `--app=<url>` 模式开一个"像应用"的窗口。
   ★ 用**独立的 user-data-dir**：这样它和用户平时开的 Edge 是**两个进程**，
   "窗口关掉"就能被可靠地观察到 —— 否则关掉窗口时 Edge 主进程还在（因为
   用户还开着别的网页），我们就永远等不到"关窗"这个信号，服务也就停不下来。
3. **关窗即停服务**：只有**这次由我们起的**服务才停；如果服务本来就在跑
   （比如你双击过 `启动学习库.bat`），我们只开窗、不接管它的生死。

本模块的纯函数（`ping` / `find_edge` / `edge_cmd` / `pythonw`）可以被离线测试；
`main()` 才真的起进程。**测试不要调 main()。**
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PORT = int(os.environ.get("COURSE_PORT") or 8021)
URL = f"http://127.0.0.1:{PORT}/"
#: 应用专用 profile（放在项目下，不污染你平时的浏览器）
PROFILE = os.path.join(ROOT, ".app-profile")
#: ★ 日志是**必须的**：pythonw 没有控制台，出事时唯一的证据就是这两个文件。
LOG = os.path.join(ROOT, ".app-launch.log")
SERVER_LOG = os.path.join(ROOT, ".app-server.log")
FAIL_PAGE = os.path.join(ROOT, ".app-启动失败.html")

EDGE_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


def log(msg: str) -> None:
    """记一行带时间的日志。**绝不抛异常** —— 日志写不了不能影响开窗口。"""
    try:
        import datetime
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  "
                    f"{msg}\n")
    except OSError:
        pass


def ping(timeout: float = 1.0) -> bool:
    """服务在不在？（问一句 /api/ping，不猜端口）"""
    try:
        with urllib.request.urlopen(URL + "api/ping", timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def tcp_open(host: str = "127.0.0.1", port: int = PORT,
             timeout: float = 3.0) -> bool:
    """**只连 TCP、不问 HTTP**：端口后面有没有东西在听？

    ★★ 为什么非要有这一步（2026-10-12 实测事故）：那天「学习库没起来」，
    服务进程其实**一直在跑、一直在监听**（pid 46284 活到现在），可启动器的
    HTTP 探测连 90 秒都探不到 —— 因为启动器只会问「/api/ping 答不答」，
    答不上来就只有一句话：「服务 90 秒内没有响应」，而那页给的三个猜测
    （端口被占 / 机器卡 / Python 坏了）里没有一个是真的。

    加这一路探测，就能把故障**分成两层**，各自给对的处置：
      · TCP 都连不上  → **链路**被拦（本机装着深信服 aTrust 的内核网络过滤驱动
        `SdpNetFilter1.sys`，环回流量也会被它拦）；服务可能完全无辜。
      · TCP 通、HTTP 不答 → **服务自己**卡住了（那才该去看 .app-server.log）。
    探测本身也要能扛住卡顿：连不上时用 1 秒快探（别把 90 秒全耗在一次连接上），
    上面再加一层兜底，保证**绝不抛异常、绝不死等**。
    """
    t0 = time.time()
    budget = max(0.2, float(timeout))
    while True:
        left = t0 + budget - time.time()
        if left <= 0:
            return False
        try:
            with socket.create_connection((host, port), timeout=min(1.0, left)):
                return True
        except OSError:
            if time.time() - t0 >= budget:
                return False


def ping_retry(attempts: int = 3, timeout: float = 1.0,
               gap: float = 0.35) -> tuple[bool, float]:
    """重试版的 HTTP 探测：返回 ``(答上了没, 平均耗时毫秒)``。

    ★★ 为什么必须重试（2026-10-12 实测）：这台机器上 HTTP 探测会**偶发失败几秒**
    （12:13 与 13:26/13:27 四次都是 `ping=False tcp=True`，而我手动请求同一端口是好的；
    之后 10 分钟 1604 次探测又 0 失败）。启动器原来把「服务在不在」压在一次探测上 ——
    一次被掐断，就等于告诉用户「没起来」，然后白白干等 90 秒。
    几秒的重试窗口足以吃掉这种瞬时掐断：**连续 3 次全被掐断**才判它没答话。
    """
    t0 = time.time()
    ok = False
    for i in range(max(1, attempts)):
        if ping(timeout=timeout):
            ok = True
            break
        if i < attempts - 1:
            time.sleep(gap)
    return ok, (time.time() - t0) * 1000 / max(1, attempts)


def probe(tcp_timeout: float = 3.0, http_timeout: float = 3.0,
          http_attempts: int = 3) -> dict:
    """探一次，返回**这一课的证据**（给失败页用，也给判断用）。

    返回 dict：
      · ``link``：TCP 通不通（False 且 ``tcp_ms`` 逼近超时 = 链路被拦的典型形状）
      · ``http``：/api/ping 答不答（**带重试** —— 见 `ping_retry` 的说明）
      · ``tcp_ms`` / ``http_ms``：各花了多久（http_ms 是多次尝试的均值）
    """
    t0 = time.time()
    link = tcp_open(timeout=tcp_timeout)
    tcp_ms = (time.time() - t0) * 1000
    http, http_ms = ping_retry(attempts=http_attempts, timeout=http_timeout)
    return {"link": link, "http": http, "tcp_ms": tcp_ms, "http_ms": http_ms}


def wait_up(seconds: float = 25.0, timeout: float = 3.0,
            tcp_timeout: float = 3.0) -> tuple[bool, dict]:
    """等服务工作（每次探测给 3 秒）。等不到就超时返回，**绝不死等**。

    ★ 2026-10-11 实测事故：启动器连等 90 秒都没等到，于是弹出「学习库没起来」，
    可那时服务**其实已经在监听、/api/ping 17 毫秒就回**。同一台机器上冷启动
    连测 3 次都是 0.5 秒 —— 说明那次是**偶发卡顿**（机器忙、杀软扫描之类），
    而原来 1 秒的探测超时太紧：一卡就永远探不到，白等 90 秒还吓用户一跳。
    所以探测放宽到 3 秒；90 秒仍等不到，再补一次长探测（见 wait_up_hard）。

    返回 ``(起来没, 最后一次探测的证据)`` —— 证据是给失败页用的：
    「TCP 通不通」决定了这次到底该怪服务还是怪链路。
    """
    last = {"link": False, "http": False, "tcp_ms": 0.0, "http_ms": 0.0}
    end = time.time() + seconds
    while time.time() < end:
        last = probe(tcp_timeout=tcp_timeout, http_timeout=timeout)
        if last["http"]:
            return True, last
        time.sleep(0.4)
    return False, last


def wait_up_hard(seconds: float = 90.0,
                 tcp_timeout: float = 3.0) -> tuple[bool, bool, dict]:
    """等服务工作。返回 ``(起来了没, 是不是慢得离谱, 最后一次探测的证据)``。

    最后**再补一次 10 秒的长探测**：只要它还能答，就别把「没起来」那页甩给用户
    —— 用户看到的“失败”，十次里有九次是启动器自己没耐心。
    """
    ok, last = wait_up(seconds=seconds, tcp_timeout=tcp_timeout)
    if ok:
        return True, False, last
    last = probe(tcp_timeout=tcp_timeout, http_timeout=10.0)
    if last["http"]:
        return True, True, last
    return False, False, last


def find_edge() -> str:
    for p in EDGE_CANDIDATES:
        if os.path.isfile(p):
            return p
    return ""


def pythonw() -> str:
    """无控制台的解释器 —— 用它起服务才不会有黑窗口。"""
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return exe if os.path.isfile(exe) else sys.executable


def edge_cmd(edge: str, url: str = URL, profile: str = PROFILE) -> list[str]:
    """Edge 应用窗口的命令行。**独立 profile 是"关窗即停"的前提**。"""
    return [edge, f"--app={url}", f"--user-data-dir={profile}",
            "--no-first-run", "--no-default-browser-check",
            "--window-size=1280,900"]


def server_log_handle():
    """打开服务输出日志。**每次启动一律截断**（不是追加）。

    ★ 为什么要截断（2026-10-11 实测）：这个文件以前是 append 模式，于是
    「学习库没起来」那页的「服务自己的输出」里显示的，是**几个月前**的报错 ——
    路径还写着搬家前那个 deepseek harness 目录（早就不存在了）。
    用户照着它排查只会越看越糊涂。日志的价值在于「**这一次**为什么没起来」。
    """
    try:
        return open(SERVER_LOG, "wb")
    except OSError:
        return subprocess.DEVNULL


def start_server() -> subprocess.Popen | None:
    """起服务，**把它的输出留下来**（App 模式下没有控制台，出事只能靠这个文件）。

    ★ `PYTHONUNBUFFERED=1`（2026-10-12 加）：pythonw 的 stdout 是个**文件**，
    Python 默认块缓冲（攒够一块才落盘）。实测事故：启动失败了，
    `.app-server.log` 却是 **0 字节** —— 失败页上「服务自己的输出」那一栏
    什么都没得显示，等于把唯一一份现场证据丢了。强制不缓冲之后，
    服务走到哪一步、哪一步炸的，日志里立刻就能看见。
    """
    out = server_log_handle()
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    try:
        log(f"起服务：{pythonw()} run.py serve --port {PORT}")
        return subprocess.Popen(
            [pythonw(), os.path.join(ROOT, "run.py"), "serve", "--port", str(PORT)],
            cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        log(f"起服务失败：{type(e).__name__}: {e}")
        return None


def diagnose(ev: dict | None, started_pid: int | None = None,
             context: str = "launch") -> dict:
    """按**探测到的事实**给结论与下一步。**纯函数**（测试直接喂各种失败形状）。

    用户看到「学习库没起来」时，他要的不是三个猜测，而是「这次是哪种、我该做啥」。
    所以要分辨的层次是：**链路**（TCP 通不通）→ **服务**（HTTP 答不答）
    → **进程**（还活着吗）。三层各自结论不同、处置也不同。

    ``context``：`launch` = 启动器探到失败（要给"怎么才能进去"）；
    `probe` = 手动体检（服务好着的时候**不该**说"启动器没探到" —— 那句话在
    体检场景里是错的，结论必须跟场景对得上）。

    ★ 反例（2026-10-12 那次）：服务一直在监听、TCP 一探就通，而旧版只写
    「服务 90 秒内没有响应」+ 三个猜测，全是错的 —— 用户照它排查只会更糊涂。
    """
    ev = ev or {}
    link = bool(ev.get("link"))
    http = bool(ev.get("http"))
    tcp_to = float(ev.get("tcp_ms") or 0) >= 2500   # 逼近 3 秒 = 不是"没人听"，是"被拦住"
    pid = f"pid {started_pid}" if started_pid else "服务进程"

    if http:
        if context == "probe":
            return {"verdict": "一切正常：服务在跑，/api/ping 也答得上",
                    "advice": "没什么要做的。真打不开页面就刷新一下。",
                    "facts": [f"HTTP /api/ping：通（{float(ev.get('http_ms') or 0):.0f} 毫秒）"]}
        return {"verdict": "服务其实是好的（只是启动器刚才没探到）",
                "advice": "直接点下面的按钮就能用；这次不影响你的数据。",
                "facts": [f"HTTP /api/ping：通（{float(ev.get('http_ms') or 0):.0f} 毫秒）"]}

    if link and tcp_to:
        return {"verdict": "端口在听，但连上去要很久 —— 典型的「环回被拦住」",
                "advice": "这台机器上跑着深信服 aTrust（内核网络过滤驱动）。"
                          "先退出/重连 aTrust（或等 1~2 分钟），再双击一次桌面图标；"
                          "服务本身没问题，不用重装。",
                "facts": [f"TCP 连接：拿下了但很慢（{float(ev.get('tcp_ms') or 0):.0f} 毫秒）"]}

    if link:
        return {"verdict": f"服务**正在跑**（{pid}），只是还没答上话"
                           "（像是刚起来、或那一刻机器很卡）",
                "advice": "等半分钟，直接点下面的按钮 —— 服务还在，不用重开。",
                "facts": [f"TCP 连接：通（{float(ev.get('tcp_ms') or 0):.0f} 毫秒）",
                          "HTTP /api/ping：没答上"]}

    why = ("TCP 连接：超时 —— 不像「没人听」，更像**环回流量被拦住**"
           if tcp_to else
           "TCP 连接：被拒绝（这个端口后面大概没有东西在听）")
    advice = ("先退出/重连 aTrust（深信服）或重启电脑，再双击图标；"
              "还不行就看下面的 .app-server.log 有没有报错。"
              if tcp_to else
              "若「服务自己的输出」是**空的**，说明它连一句都没来得及写就被打断了："
              "多半是那一刻机器被占满（杀软扫描 / 别的程序吃满 CPU）——"
              "再双击一次图标通常就好。")
    return {"verdict": "服务没能起来（或者起来前就被打断了）",
            "advice": advice,
            "facts": [why, "HTTP /api/ping：没答上"]}


def fail_page(reason: str, ev: dict | None = None,
              started_pid: int | None = None) -> str:
    """起不来时给一个**本地**说明页（绝不打开一个还没起来的网址 —— 那只会
    显示「拒绝连接」，用户完全不知道发生了什么）。

    ★ 2026-10-12 改：先说清「探测到了什么」（TCP / HTTP / pid），再给**那一种**
    的处置 —— 取代原来那句「服务 90 秒内没有响应」加三个猜测。
    """
    tail = ""
    try:
        with open(SERVER_LOG, encoding="utf-8", errors="replace") as f:
            tail = f.read()[-4000:]
    except OSError:
        tail = "（没有服务输出）"
    d = diagnose(ev, started_pid)
    facts = "".join(f"<li>{f}</li>" for f in d["facts"])
    facts = f"<ul class=facts>{facts}</ul>" if facts else ""
    html = f"""<!DOCTYPE html><html lang=zh-CN><head><meta charset=utf-8>
<title>学习库没起来</title><style>
body{{font:15px/1.7 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
background:#16181c;color:#e8e6e3;max-width:820px;margin:40px auto;padding:0 20px}}
pre{{background:#1c1f24;border:1px solid #2c3036;border-radius:10px;padding:12px;
overflow:auto;font-size:12.5px;color:#c7cdd4;max-height:50vh}}
b{{color:#e0c675}} code{{color:#7fc9a0}}
.diag{{background:#1c1f24;border:1px solid #2c3036;border-radius:10px;
padding:14px 18px;margin:18px 0}}
.diag h3{{margin:0 0 8px;color:#e8e6e3;font-size:16px}}
.facts{{margin:8px 0 0;padding-left:20px;color:#9aa3ad;font-size:13.5px}}
.try{{display:inline-block;margin-top:10px;padding:10px 18px;border-radius:8px;
background:#2f6f4f;color:#eaf6ef;text-decoration:none;font-weight:600}}
</style></head><body>
<h1>学习库没起来</h1>
<div class=diag>
  <h3>结论：{d['verdict']}</h3>
  <p style="margin:6px 0"><b>你现在只要做</b>：{d['advice']}</p>
  {facts}
  <a class=try href="{URL}">再试一次（打开工作台）</a>
</div>
<p style="color:#9aa3ad">给排查用的一行记录：{reason}</p>
<p>两个日志文件（记事本直接打开就能看）：<br>
<code>{LOG}</code><br><code>{SERVER_LOG}</code></p>
<h3>服务自己的输出（最后 4000 字）</h3><pre>{tail}</pre>
<p><b>注意</b>：上面的输出是<b>这一次</b>启动的（每次启动都会重写它），
不会再拿上一次的旧报错误导你。</p>
</body></html>"""
    try:
        with open(FAIL_PAGE, "w", encoding="utf-8") as f:
            f.write(html)
    except OSError:
        pass
    return FAIL_PAGE


def kill_profile_edges() -> int:
    """清掉**我们这个 profile** 残留的 Edge 进程，返回清了几个。

    ★★ 这条是实测踩出来的真凶：上一次用"杀进程"的方式关掉应用后，
    Edge 的子进程还挂在那个 profile 上；下一次 `--app` 会把窗口**交给那个残留
    实例**，然后自己 0.1 秒退出 —— 启动器以为"窗口关了"，就把服务停掉，
    用户看到的就是**刚打开就「拒绝连接」**。

    只杀命令行里带我们 profile 名的进程 —— **绝不碰用户平时开的浏览器**。
    """
    marker = os.path.basename(PROFILE)          # `.app-profile`
    ps = (
        "$n=0; Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
        f"Where-Object {{ $_.CommandLine -like '*{marker}*' }} | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force "
        "-ErrorAction SilentlyContinue; $n++ }; $n"
    )
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                           capture_output=True, text=True, timeout=30)
        return int((r.stdout or "0").strip() or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0


def stop_server(proc: subprocess.Popen | None) -> None:
    """只停我们自己起的那个进程；停了再确认一次端口真的空了。"""
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=8)
        log(f"服务已停（pid {proc.pid}）")
    except (OSError, subprocess.TimeoutExpired):
        try:
            proc.kill()
            log(f"服务强杀（pid {proc.pid}）")
        except OSError:
            pass


def _port_owned_by_us(pid: int) -> bool:
    """端口背后那个进程，是不是我们自己（同一个 run.py）？

    「TCP 通、HTTP 不答」还分两种：自己的服务卡住了（该等），或者**别的程序
    占着 8021**（该关掉它）。分不清就会给错建议，所以这里问一句命令行。
    拿不到就返回 False（宁可说"不是我们"，也不要瞎认领）。
    """
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-CimInstance Win32_Process -Filter \"ProcessId={int(pid)}\").CommandLine"],
            capture_output=True, text=True, timeout=10, encoding="utf-8",
            errors="replace")
        return "run.py" in (r.stdout or "") and "serve" in (r.stdout or "")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def _listener_pid(port: int | None = None) -> int | None:
    """这个端口背后是谁在听？（拿不到就 None，绝不猜）"""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-NetTCPConnection -State Listen -LocalPort {int(port or PORT)} "
             f"-ErrorAction SilentlyContinue | Select-Object -First 1 "
             f"-ExpandProperty OwningProcess)"],
            capture_output=True, text=True, timeout=15, encoding="utf-8",
            errors="replace")
        txt = (r.stdout or "").strip()
        return int(txt) if txt.isdigit() else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def main() -> int:
    """双击桌面图标走的就这一条。

    ★★ 2026-10-12 12:13 实测事故（这条判据的来由）：用户双击时**环回正被卡住**，
    探到的是 `ping=False tcp=True` —— 而旧逻辑只看 HTTP，探不到就**又去起一个服务**。
    可 8021 上原来那个（pid 46284）还在听，新起的那个撞端口**当场死掉**：

        端口 8021 已经有一个服务在跑了（[WinError 10048] …）

    于是启动器对着一个刚死掉的进程**空等 90 秒**，窗口一直不开，用户看到的就是
    「双击了，无事发生」。**正确处置**：TCP 已经有人在听 → 说明服务是活的，
    别再去起第二个（起了也必然撞端口）；等它答话，等不到就直接开窗
    （最坏是 Edge 先显示"拒绝连接"，刷新一次即可）。
    """
    log("=" * 50)
    ev0 = probe()
    log(f"启动：ping={ev0['http']} tcp={ev0['link']} edge={find_edge() or '（没找到）'}")
    started = None
    if not ev0["http"]:
        if ev0["link"]:
            # 端口后面已经有东西在听了 —— 那多半就是我们的服务（只是还没答上话 /
            # 或被过滤驱动拦住）。**不去起第二个**：起了也会撞端口死掉，白白空等。
            #
            # ★★ 2026-10-12 13:26 实测：用户连点三次图标都是「没开」。
            #    日志三次都是 `ping=False tcp=True`，而我手动请求同一端口是好的
            #    （服务只用了 12 秒 CPU、22MB，根本不忙）。也就是说——
            #    **这台机器上 HTTP 探测会跟 TCP 打架，一黑就是几十秒到几分钟**。
            #    旧行为在这里干等 90 秒**什么也不显示**，用户以为「没事发生」就走了，
            #    等窗口终于开出来时人早不在跟前 —— 这是体验上的死结。
            #    所以：**只快速试几秒**；还是探不到就**立刻开窗**，让浏览器自己去重试。
            #    窗口先出来，服务恢复了刷新一下就能用；这比"等 90 秒后弹出来"强得多。
            log("8021 已经有人在听 → 不再起第二个服务，先快速等它几秒")
            _t0 = time.time()
            ok0, _slow0, ev = wait_up_hard(seconds=6, tcp_timeout=3.0)
            _waited = time.time() - _t0
            if ok0:
                log(f"服务已就绪（它本来就在跑，等了 {_waited:.1f} 秒）")
                return _run_window(None)

            # 等了还是没答话：**先弄清端口后面到底是谁** ——
            #   · 是我们的服务（或查不出来）→ 开窗，让浏览器自己重试（黑障会过去）
            #   · 是**别的程序**占着 → 开窗只会看到一个永远连不上的页面，
            #     不如明说端口冲突，让用户知道该关掉谁（否则他会以为又坏了）
            holder = _listener_pid()
            if holder and not _port_owned_by_us(holder):
                log(f"端口后面是别的程序（pid {holder}）→ 端口冲突，不开窗")
                _open(fail_page("端口被别的程序占着", ev, holder))
                return 1
            log(f"它没答话（等了 {_waited:.1f} 秒；HTTP 探测被拦？服务其实在跑）"
                f"→ 立刻开窗，让浏览器自己重试；服务恢复后刷新即可")
            return _run_window(None)

        started = start_server()
        # ★ 闸门（2026-10-12 12:13 事故的直接教训）：如果刚起的服务**当场就死了**，
        #   十有八九是撞端口 —— 说明服务其实已经在跑，只是刚才那一两秒探不到。
        #   实测环回会**瞬间**把人掐断、下一拍又通（12:13 的日志里「启动」和「起服务」
        #   同一秒：HTTP 被重置、紧接着 TCP 就通），所以 TCP 首探完全可能是 False。
        #   这时**绝不能**继续对着一个死进程等 90 秒：改去等那个真在跑的服务。
        if started is not None:
            time.sleep(0.8)
            if started.poll() is not None:
                holder = _listener_pid()
                log(f"刚起的服务当场退了（退出码 {started.returncode}）"
                    f"｜端口上现在有人在听：{holder if holder else '没有'}")
                if holder and _port_owned_by_us(holder):
                    log("→ 服务本来就在跑（我们起的那个只是撞了端口），改为等它答话")
                    started = None
        # ★ 等久一点：冷启动要加载引擎和真源（实测 0.5 秒，但机器忙时会飘）。
        #   宁可多等，也不要在「快好了」的时候放弃 —— 这正是 wait_up_hard 的理由。
        #   （我们没起成服务、但端口上确实有人在听时，同样要等它 —— 见上面那道闸门。）
        ok2, slow, ev = ((False, False, {"link": False, "http": False, "tcp_ms": 0.0,
                                         "http_ms": 0.0})
                         if (started is None and not _listener_pid())
                         else wait_up_hard(seconds=90, tcp_timeout=5.0))
        if not ok2:
            why = ("启动器没能把服务拉起来" if started is None
                   else "服务 90 秒内没有响应")
            # 「端口后面是谁」再说一次：启动失败页要指**真正在听的那个 pid**，
            # 而不是我们那个已经死掉的子进程（否则 pid 对不上，用户查不到人）。
            pid_holder = started.pid if started else _listener_pid()
            d = diagnose(ev, pid_holder)
            log(f"失败：{why}｜{d['verdict']}｜TCP={ev.get('link')} "
                f"tcp_ms={float(ev.get('tcp_ms') or 0):.0f} "
                f"监听者 pid={pid_holder if pid_holder else '-'}")
            # 首探时链路是**不通**的，可等到这里 TCP 又通了：说明端口后面确实有人在听
            # （我们的服务起来了、或者被别的程序占着），这时**不能再起第二个**。
            if ev.get("link"):
                if pid_holder and not _port_owned_by_us(pid_holder):
                    log(f"端口后面是别的程序（pid {pid_holder}）→ 端口冲突，不重起")
                    _open(fail_page("端口被别的程序占着", ev, pid_holder))
                    return 1
                log("端口后面是我们的服务，但它还没答话 → 再给 90 秒（不打开失败页）")
                ok3, _slow3, ev3 = wait_up_hard(seconds=90, tcp_timeout=5.0)
                if ok3:
                    log("服务已就绪（第二轮才等到）")
                    return _run_window(started)      # started 可能是 None（服务本来就在跑）
                ev = ev3
                d = diagnose(ev, pid_holder)
                log(f"第二轮也没等到｜{d['verdict']}")
                _open(fail_page("服务 180 秒内没有响应", ev, pid_holder))
                return 1
            _open(fail_page(why, ev, pid_holder))
            return 1
        log("服务已就绪" + ("（很慢：第一轮 90 秒没等到，补探测才通）" if slow else ""))

    return _run_window(started)


def _run_window(started: subprocess.Popen | None) -> int:
    """开应用窗口、等它关掉、再停掉我们起的服务。"""
    edge = find_edge()
    if not edge:
        log("没找到 Edge → 退回默认浏览器（会有地址栏）")
        _open(URL)
        if started:
            input("（按回车关掉服务）")
            stop_server(started)
        return 0

    killed = kill_profile_edges()
    if killed:
        log(f"清掉 {killed} 个残留的应用窗口进程（否则新窗口会把窗口交给它们后秒退）")
        time.sleep(1)

    # ★ 兜底：即使清了残留，窗口仍可能秒退（比如交给了一个我们没认出来的实例）。
    #   这时**不能**当成"窗口关了"去停服务 —— 那正是用户看到的「拒绝连接」。
    for attempt in (1, 2):
        t0 = time.time()
        proc = subprocess.Popen(edge_cmd(edge))
        log(f"开窗口（第 {attempt} 次）pid={proc.pid}")
        proc.wait()
        lived = time.time() - t0
        log(f"窗口结束，存活 {lived:.1f} 秒")
        if lived >= 5:
            break
        kill_profile_edges()
        time.sleep(3)
    else:
        log("窗口两次都秒退 → 服务先留着，改用默认浏览器打开")
        _open(URL)
        return 0

    stop_server(started)
    return 0


def _open(path_or_url: str) -> None:
    try:
        os.startfile(path_or_url)  # noqa: S606 - Windows 专用
    except OSError:
        import webbrowser
        webbrowser.open(path_or_url)


def cli(argv: list[str]) -> int:
    """`--probe`：当场体检一次（**不改任何东西**），把三层事实打出来。

    为什么要有它：2026-10-12 那次故障是**偶发**的，手动 curl 一会儿好一会儿坏，
    光靠「双击一下试试」说不清。有了这一条，用户（或我）在觉得不对劲的那一刻
    跑一句就知道是哪一层坏了 —— 比事后翻日志强。

    输出走 `log()` 落进 `.app-launch.log`（pythonw 下没有控制台可 print），
    同时写一份 UTF-8 文本，方便直接读。
    """
    if "--probe" not in argv:
        return main()
    ev = probe()
    d = diagnose(ev, None, context="probe")
    lines = [
        f"时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"目标：{URL}",
        f"① 链路（TCP 连得上吗）：{'通' if ev['link'] else '不通'}"
        f"　耗时 {ev['tcp_ms']:.0f} 毫秒",
        f"② 服务（/api/ping 答得上吗）：{'答得上' if ev['http'] else '答不上'}"
        f"　耗时 {ev['http_ms']:.0f} 毫秒",
        f"③ 结论：{d['verdict']}",
        f"　 该做啥：{d['advice']}",
    ]
    text = "\n".join(lines) + "\n"
    log("体检：" + "｜".join(lines[2:]))
    try:
        path = os.path.join(ROOT, ".app-体检.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return 0
    except OSError:
        return 0


if __name__ == "__main__":
    raise SystemExit(cli(sys.argv[1:]))
