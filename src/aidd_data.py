"""Immutable local CSV inputs and the shared 04/05 experiment record."""
from __future__ import annotations

import base64
import binascii
import csv
import hashlib
import io
import os
from pathlib import Path
import re
import tempfile
import threading

import aidd_catalog as curriculum
from ledger import atomic_write_json, load_json
from selfstudy import contained, course_dir

LOCK = threading.RLock()
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 12000
ESOL_SHA = "8c06a76f0c6487d29ab0f903e6a7a7139f189ab3c1178f159c8be8964602f189"
ESOL_URL = "https://raw.githubusercontent.com/deepchem/deepchem/2.8.0/datasets/delaney-processed.csv"
MEASURED = "measured log solubility in mols per litre"


def root(lib):
    return course_dir(lib, curriculum.titles()[3])


def book(lib):
    return str(contained(root(lib), ".ledger", "aidd_lab.json"))


def state(lib):
    return load_json(book(lib), {"inputs": {}, "runs": {}, "drafts": {}})


def commit(lib, data):
    atomic_write_json(book(lib), data)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def parse(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("请选择 2 MB 以内的 UTF-8 CSV")
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        headers = next(reader, [])
        if not 2 <= len(headers) <= 120 or not all(h.strip() for h in headers) or len(set(headers)) != len(headers):
            raise ValueError("表头需要 2 至 120 个互不重复的非空列名")
        if max(map(len, headers)) > 200:
            raise ValueError("列名超过 200 个字符")
        rows = []
        for row in reader:
            if not row:
                continue
            if len(row) != len(headers):
                raise ValueError(f"第 {len(rows)+2} 条表格记录的列数与表头不同")
            if len(rows) >= MAX_ROWS:
                raise ValueError("此课页每次支持 12,000 条记录")
            rows.append(row)
        if not rows:
            raise ValueError("表中没有数据行")
        return headers, rows
    except (UnicodeError, csv.Error) as exc:
        raise ValueError("无法读取 UTF-8 CSV，请核对编码、逗号和引号") from exc


def snapshot_path(lib, key):
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("数据版本无效")
    return contained(root(lib), ".imports", "aidd", key + ".csv")


def full_table(lib):
    return contained(Path(lib), "课程包", "实验", curriculum.titles()[4], "delaney-processed.csv")


def input_bytes(lib, key):
    if key == "esol":
        saved = snapshot_path(lib, ESOL_SHA)
        path = saved if saved.is_file() else full_table(lib)
        if not path.is_file():
            raise ValueError("本机还没有 ESOL 全表。请在数据区下载原表后导入。")
        key, name = ESOL_SHA, "delaney-processed.csv"
    else:
        path = snapshot_path(lib, key)
        name = state(lib)["inputs"].get(key, {}).get("name")
        if not name:
            raise ValueError("没有这个已导入的数据版本")
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("原始快照缺失或大小有变，请重新导入")
    raw = path.read_bytes()
    if digest(raw) != key:
        raise ValueError("原表的 SHA-256 已改变，请按新数据重新导入")
    return key, name, raw


def remember(lib, raw, name):
    parse(raw)
    key = digest(raw)
    name = re.split(r"[\\/]", str(name))[-1].strip()[:160] or "input.csv"
    path = snapshot_path(lib, key)
    with LOCK:
        if not path.is_file() or digest(path.read_bytes()) != key:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
                tmp = Path(handle.name)
            try:
                tmp.write_bytes(raw)
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
        data = state(lib)
        if key not in data["inputs"]:
            data["inputs"][key] = {"name": name}
            commit(lib, data)
    return key


def upload(lib, payload):
    try:
        raw = base64.b64decode(payload["bytes"], validate=True)
    except (binascii.Error, ValueError, TypeError, KeyError) as exc:
        raise ValueError("文件上传不完整") from exc
    return {"ok": True, "key": remember(lib, raw, payload.get("name", ""))}


def rows_page(lib, payload):
    digest_id, name, raw = input_bytes(lib, payload.get("input", "esol"))
    headers, rows = parse(raw)
    offset = max(0, min(int(payload.get("offset", 0)), len(rows) - 1))
    wanted = payload.get("rows")
    if wanted is None:
        numbers = range(offset + 2, min(offset + 25, len(rows)) + 2)
    else:
        if not isinstance(wanted, list) or len(wanted) > 100:
            raise ValueError("一次最多核对 100 行")
        if any(type(n) is not int or n < 2 or n > len(rows) + 1 for n in wanted):
            raise ValueError("原始行号超出范围")
        numbers = wanted
    return {"ok": True, "input": digest_id, "name": name, "headers": headers, "total": len(rows),
            "rows": [{"number": n, "fields": rows[n-2]} for n in numbers],
            "identity": "smiles" if "smiles" in headers else headers[0],
            "target": MEASURED if MEASURED in headers else headers[-1]}
