# -*- coding: utf-8 -*-
"""先教学再设计：沙箱内验证教学内容、账本边界及实际页面脚本。"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
PROJ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJ / "src"))
import topic as T


def main() -> None:
    # 先在旧实现上运行：必须因为没有教学正文而失败。
    assert all(T.chapter_of_unit(u, i)["unit"].get("teaching")
               for i, u in enumerate(T.UNITS, 1)), "八个单元都应先有教学正文"
    import topic_teaching as TT
    import kcs
    import study

    temp_base = PROJ / ".debug" / "test-tmp"
    temp_base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="topic-teaching-", dir=temp_base) as tmp:
        os.environ["COURSE_LIB"] = tmp
        course = "架构设计"
        cdir = Path(tmp) / course
        T.build(tmp, course)
        kp = cdir / ".ledger" / "kcs.json"
        first = kp.read_bytes()
        study.save_answer(str(cdir), T.lesson_id(course, "W1"), "design", "我的原始判断")
        sp = cdir / ".ledger" / "study.json"
        personal = sp.read_bytes()
        T.build(tmp, course)
        assert kp.read_bytes() == first, "教学重建必须字节一致"
        assert sp.read_bytes() == personal, "教学重建不许改个人设计"

        for i in range(1, 9):
            uid = f"W{i}"
            chapter = T.unit_of(tmp, course, uid)
            teaching = chapter["unit"]["teaching"]
            assert len(teaching["segments"]) >= 3, uid
            assert all(len("".join(s["paragraphs"])) >= 100 for s in teaching["segments"]), uid
            assert len(teaching["walkthrough"]["frames"]) >= 3, uid
            assert len(teaching["practice"]["choices"]) >= 2, uid
            assert all(c["feedback"] for c in teaching["practice"]["choices"]), uid
            assert teaching["sources"] and all(s["url"].startswith("https://")
                                               and s["scope"] for s in teaching["sources"]), uid
            page = T.render_unit(tmp, course, uid, engine_ok=False)
            assert page.index('id="teaching"') < page.index('id="design-task"'), uid
            assert 'role="img"' in page and '<desc id=' in page, uid
            assert page.count('class="teach-frame"') >= 3, uid
            assert 'data-teach-action="next"' in page and 'data-teach-action="play"' in page, uid
            assert "AI 编写的假想示例" in page, uid
            assert "不计入掌握" in page and 'aria-live="polite"' in page, uid
            assert 'id="teach-fallback"' in page and 'type="button"' in page, uid
            assert 'id="learning-reference"' in page and '<details' in page, uid

        index = T.render_index(tmp, course)
        assert "开始第一课" in index and "先跟着学" in index
        assert 'href="/_t/%E6%9E%B6%E6%9E%84%E8%AE%BE%E8%AE%A1/W1#teaching"' in index

        # 渲染只能吃账本：修改教学后必须立即反映；清空后不能从程序常量偷补。
        data = kcs.load_kcs(str(cdir))
        data["chapters"][0]["unit"]["teaching"]["segments"][0]["title"] = "来自账本的独立标题"
        kcs.save_kcs(str(cdir), data)
        assert "来自账本的独立标题" in T.render_unit(tmp, course, "W1")
        del data["chapters"][0]["unit"]["teaching"]
        kcs.save_kcs(str(cdir), data)
        old = T.render_unit(tmp, course, "W1")
        assert 'id="teaching"' not in old and "设计题" in old
        assert 'id="teaching"' not in T.render_index(tmp, course)
        assert "开始第一课" not in T.render_index(tmp, course)

        # 不把字、图中文字或 source URL 当可执行内容。
        bad = copy.deepcopy(TT.LESSONS["W1"])
        attack = '<script>alert("x")</script>'
        bad["segments"][0]["title"] = attack
        bad["walkthrough"]["frames"][0]["nodes"][0] = attack
        bad["sources"][0]["url"] = 'javascript:alert("x")'
        rendered = TT.render(bad)
        assert attack not in rendered and "&lt;script&gt;" in rendered
        assert 'href="javascript:' not in rendered

        # 单独修改一次返回值，不得污染下次骨架。
        detached = T.skeleton()
        detached[0]["unit"]["teaching"]["segments"][0]["title"] = "被改了"
        assert T.skeleton()[0]["unit"]["teaching"]["segments"][0]["title"] != "被改了"

        node = __import__("shutil").which("node")
        assert node, "需要 Node 验证实际交互脚本"
        js = Path(tmp) / "teaching.js"
        js.write_text(TT.JS, encoding="utf-8")
        subprocess.run([node, "--check", str(js)], check=True, capture_output=True)
        subprocess.run([node, str(PROJ / "tests" / "topic_teaching_harness.cjs"), str(js)], check=True)
        assert sp.read_bytes() == personal, "浏览教学不修改个人学习记录"
    print("PASS 教学内容、八单元渲染、幂等、账本唯一真源、兼容与转义")


if __name__ == "__main__":
    main()
