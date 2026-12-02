"""Run in the experiment directory with input.csv and columns.json, using Python 3."""
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

with open("columns.json", encoding="utf-8") as settings:
    columns = json.load(settings)
identity, target = columns["identity"], columns["target"]
with open("input.csv", encoding="utf-8-sig", newline="") as source:
    reader = csv.DictReader(source)
    headers = reader.fieldnames or []
    rows = list(reader)
if identity not in headers or target not in headers or identity == target:
    raise ValueError("请选择身份列和不同的实测列")

counts = Counter(tuple(row[h] for h in headers) for row in rows)
groups = defaultdict(list)
numbers = []
checks = []
invalid = []
identity_missing = 0
for number, row in enumerate(rows, 2):
    key = row[identity].strip()
    raw = row[target].strip()
    try:
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError("非有限值")
    except ValueError:
        value = None
        if raw:
            invalid.append(number)
    if value is not None:
        numbers.append(value)
    if key:
        groups[key].append((number, value))
    else:
        identity_missing += 1
    if len(checks) < 5:
        checks.append({"row": number, "value": value})

duplicates = []
for key, entries in groups.items():
    if len(entries) > 1:
        values = {value for _, value in entries if value is not None}
        duplicates.append({"identity": key, "rows": [n for n, _ in entries],
                           "disagree": len(values) > 1})

report = {
    "columns": columns, "row_count": len(rows), "column_count": len(headers),
    "missing_cells": sum(not field.strip() for row in rows for field in row.values()),
    "exact_duplicate_excess": sum(n - 1 for n in counts.values()),
    "distinct_ids": len(groups), "missing_ids": identity_missing,
    "duplicate_groups": len(duplicates),
    "discordant_groups": sum(group["disagree"] for group in duplicates),
    "numeric_count": len(numbers), "mean": mean(numbers) if numbers else None,
    "invalid_rows": invalid, "check_rows": checks, "groups": duplicates
}
Path("audit-result.json").write_text(json.dumps(report, ensure_ascii=False, allow_nan=False), encoding="utf-8")
print("数据行", report["row_count"], "  字段", report["column_count"])
print("空字段", report["missing_cells"], "  整行完全重复的多余记录", report["exact_duplicate_excess"])
print("身份文本重复组", report["duplicate_groups"], "  实测不一致的组", report["discordant_groups"])
print("有效实测值", report["numeric_count"], "  均值", report["mean"])
