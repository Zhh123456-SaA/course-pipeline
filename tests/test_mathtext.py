# -*- coding: utf-8 -*-
"""数学组合符号：显示层修复，不改变账本和原始数学文本。"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
PROJ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJ / "src"))
import lesson_html
import ui


def main():
    page = ui.page("测试", "topics", '<div class="turn ai">r⃗·dr⃗ = r dr</div>')
    assert 'data-mathtext="1"' in page, "统一页面缺少数学组合符号渲染器"
    import mathtext

    chapter = {"id": "T", "label": "测试", "kcs": []}
    survey = lesson_html.build_survey("测试", chapter, [{"no": 1, "src": "p.png"}])
    lesson = lesson_html.build_lesson("测试", chapter, "P", [], lambda k: ("", 1))
    assert all('data-mathtext="1"' in p for p in (page, survey, lesson))
    assert all(mathtext.CSS in p for p in (page, survey, lesson))
    assert mathtext.JS.count("innerHTML") == 0, "模型文本只允许作为文本节点处理"
    temp_root = PROJ / ".debug" / "test-tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mathtext-", dir=temp_root) as tmp:
        os.environ["COURSE_LIB"] = tmp
        js = Path(tmp) / "mathtext.js"
        js.write_text(mathtext.JS, encoding="utf-8")
        node = shutil.which("node")
        assert node
        subprocess.run([node, "--check", str(js)], check=True)
        subprocess.run([node, str(PROJ / "tests" / "mathtext_harness.cjs"), str(js)], check=True)
    print("PASS 数学组合符号在统一页面与两种课页中共用离线组件")


if __name__ == "__main__":
    main()
