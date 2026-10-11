# -*- coding: utf-8 -*-
"""视觉模型基准探针：**同一个闸门问题 × 同一批图 × 几个候选模型**。

用途（判据 `../../.ai-memory/web-images-req.md` §7.3 第 3 条）：回答"要不要换个更聪明的
识图 AI" —— **先量再换，不许盲换**。

怎么判好坏：拿一批**已知正主**的图（比如"细胞膜的流动镶嵌示意图"是真要的那张），
看哪个模型给正主的**相关度分最高**、把沾边的压低甚至否掉。**比的是分辨力，不只是会不会答。**

用法：
    python tools\\vision_bench.py --dir "<某课>\\assets\\web" --concept 细胞膜 \
        --must <正主那张的文件名> [--models m1,m2]

注意：本探针**要联网**（走 ppt-deepreader 里配的视觉后端）。它**只读**图、不写账本。

本机实测（2026-10-08，5 张真图：1 张 Wikimedia 细胞膜 + 4 张病毒论文的膜蛋白图）：
    doubao-seed-2-1-pro-260915      正主 1.0/ok；沾边 0.6×3 + 0.2/no；平均 2.7s  ← 现在用的
    doubao-seed-1-6-vision-250815   HTTP 404（**账号没开通**）
    doubao-1.5-vision-pro-250328    HTTP 404（同上）
→ 结论：`/models` 列的是平台目录，**不是账号可用清单**；换模型前先用这个探针试 404 不 404。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
import engine  # noqa: E402
import webimg as W  # noqa: E402

DEFAULT_MODELS = ["doubao-seed-2-1-pro-260915"]


def run(img_dir: str, concept: str, must: str, models: list[str]) -> list[dict]:
    names = sorted(f for f in os.listdir(img_dir)
                   if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")))
    rows: list[dict] = []
    for model in models:
        st = engine.settings()
        st.vision.model = model
        try:
            from src.vision import VisionClient  # noqa: PLC0415
            v = VisionClient(st)
            if not v.enabled:
                rows.append({"model": model, "err": "视觉后端不可用（没配 ARK key）"})
                continue
        except Exception as e:  # noqa: BLE001
            rows.append({"model": model, "err": f"{type(e).__name__}: {e}"})
            continue
        for fn in names:
            t0 = time.time()
            row = {"model": model, "img": fn, "must": fn == must}
            try:
                got = v.followup(os.path.join(img_dir, fn), W.gate_question(concept))
                text = (got.get("explanation") or got.get("transcript") or "").strip()
                obj = engine.parse_json(text)
                if isinstance(obj, dict):
                    row["ok"] = bool(obj.get("ok"))
                    row["score"] = obj.get("score")
                    row["caption"] = str(obj.get("caption") or "")[:48]
            except Exception as e:  # noqa: BLE001
                row["err"] = f"{type(e).__name__}: {str(e)[:60]}"
            row["s"] = round(time.time() - t0, 1)
            rows.append(row)
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="视觉模型基准：同一批图比几个候选模型的分辨力")
    ap.add_argument("--dir", required=True, help="图目录（如 <课>\\assets\\web）")
    ap.add_argument("--concept", required=True, help="要判的概念（如 细胞膜）")
    ap.add_argument("--must", default="", help="正主那张的文件名（已知确实在讲这个概念）")
    ap.add_argument("--models", default=",".join(DEFAULT_MODELS))
    ap.add_argument("--report", default="", help="把逐行结果写成 UTF-8 JSON")
    args = ap.parse_args(argv)

    if not os.path.isdir(args.dir):
        print(f"[error] 目录不存在：{args.dir}")
        return 1
    rows = run(args.dir, args.concept, args.must,
               [m.strip() for m in args.models.split(",") if m.strip()])
    print("=" * 78)
    for model in sorted({r["model"] for r in rows}):
        mine = [r for r in rows if r["model"] == model]
        err = next((r["err"] for r in mine if r.get("err") and "img" not in r), "")
        if err:
            print(f"{model:34} 不可用：{err}")
            continue
        cells = []
        for r in sorted(mine, key=lambda x: (not x.get("must"), x.get("img", ""))):
            sc = r.get("score")
            cells.append(f"{'*' if r.get('must') else ' '}"
                         f"{sc if sc is not None else '-'}/"
                         f"{'ok' if r.get('ok') else ('no' if r.get('ok') is False else '?')}")
        ss = [r["s"] for r in mine if "s" in r]
        print(f"{model:34} {' '.join(cells)}   平均 {sum(ss) / max(1, len(ss)):.1f}s")
    print("=" * 78)
    print("（* = 正主那张；每格 = 相关度分 / gate 结论；`.` 表示这一轮没拿到）")
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
        print("明细 ->", args.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
