# -*- coding: utf-8 -*-
"""真实免费检索/下载探针：只写沙箱，永不调用视觉模型或文件名猜测模型。"""
from __future__ import annotations

import argparse
import concurrent.futures
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJ / "src"))
import webimg

QUERIES = ["cell membrane fluid mosaic model diagram",
           "pitot tube stagnation point diagram",
           "Venturi tube vertical standpipes pressure height diagram",
           "streamtube streamline tube fluid flow diagram",
           "centrifugal force rotating disk diagram"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--module-file", type=Path, help="仅做对照：载入本地旧版 webimg.py")
    parser.add_argument("--timeout", type=int, default=8)
    args = parser.parse_args()
    module = webimg
    if args.module_file:
        spec = importlib.util.spec_from_file_location("webimg_baseline", args.module_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    # 对照也不请求 robots.txt 禁止的旧搜索结果页。
    module.bing_image_urls = lambda *a, **kw: []
    module.src_reset()
    output = args.output.resolve()
    sandbox = output.parent / (output.stem + "-sandbox")
    sandbox.mkdir(parents=True, exist_ok=True)
    os.environ["COURSE_LIB"] = str(sandbox)

    def run(pair):
        i, q = pair
        course = sandbox / ("query-" + str(i))
        t = time.monotonic()
        got = module.find_images(str(course), course.name, q, force=True,
            sources=lambda q, c: module.collect_candidates(q, "", namer=lambda _: [], timeout=args.timeout),
            fetch=lambda u: module.download(u, timeout=args.timeout), gate=lambda *a: None)
        return {"query": q, "download_success": bool(got.get("images")),
                "images": [{"title": it.get("title"), "url": it.get("url"),
                            "license": it.get("license"), "via": it.get("via"),
                            "file": str(course / "assets" / "web" / (it["sha1"] + it["ext"]))}
                           for it in got.get("images", [])],
                "tried_by": got.get("tried_by"), "errors": got.get("errors"),
                "queries_by": got.get("queries_by"), "seconds": round(time.monotonic() - t, 2),
                "relevance_verified": False}

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(run, enumerate(QUERIES)))
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in rows:
        print(json.dumps({**row, "images": len(row["images"])}, ensure_ascii=True))


if __name__ == "__main__":
    main()
