"""pythonw 的可诊断服务入口：在导入业务模块前接好日志。只读启动，不摄取数据。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--library', required=True)
    parser.add_argument('--log', required=True)
    parser.add_argument('--ready', required=True)
    parser.add_argument('--token', required=True)
    args = parser.parse_args(argv)
    with open(args.log, 'a', encoding='utf-8', buffering=1) as output:
        # pythonw 的 sys.stdout/stderr 可能是 None；显式设置后异常也能留下证据。
        sys.stdout = sys.stderr = output
        print(time.strftime('%Y-%m-%d %H:%M:%S'), 'BOOT', 'pid=' + str(os.getpid()), flush=True)
        httpd = None
        try:
            if not os.path.isdir(args.library):
                raise ValueError('学习库目录不存在：' + args.library)
            os.environ['COURSE_LIB'] = args.library
            sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'vendor')]
            print('正在载入本地服务模块', flush=True)
            import serve
            httpd = serve.make_server(args.library, host='127.0.0.1', port=args.port,
                                      daily_reviews=True, prewarm_codex=True)
            ready = {'service': 'course-pipeline', 'pid': os.getpid(), 'port': httpd.server_port,
                     'library': os.path.abspath(args.library), 'token': args.token}
            temp = args.ready + '.' + args.token + '.tmp'
            with open(temp, 'w', encoding='utf-8') as f:
                json.dump(ready, f, ensure_ascii=False)
            os.replace(temp, args.ready)
            print('READY', 'http://127.0.0.1:' + str(httpd.server_port) + '/', flush=True)
            httpd.serve_forever()
        except KeyboardInterrupt:
            print('服务已停止', flush=True)
            return 0
        except Exception:
            traceback.print_exc()
            output.flush()
            return 1
        finally:
            if httpd is not None:
                httpd.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
