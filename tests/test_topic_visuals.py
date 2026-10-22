# -*- coding: utf-8 -*-
"""概念图须贴着讲解出现，正文短段，细节和原始账本保持可追溯。"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
PROJ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJ / "src"))
import topic
import topic_teaching as teaching


def main():
    assert all(segment.get("diagram") for lesson in teaching.LESSONS.values()
               for segment in lesson["segments"]), "每个概念旁都需要对应的原创示意图"
    import topic_visuals as visuals
    import kcs
    import study

    folder = PROJ / ".debug" / "test-tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="topic-visuals-", dir=folder) as tmp:
        os.environ["COURSE_LIB"] = tmp
        topic.build(tmp, "架构设计")
        cdir = Path(tmp) / "架构设计"
        kp = cdir / ".ledger" / "kcs.json"
        first = kp.read_bytes()
        study.save_answer(str(cdir), topic.lesson_id("架构设计", "W1"), "design", "保留我的独立判断")
        study_file = cdir / ".ledger" / "study.json"
        original = study_file.read_bytes()
        topic.build(tmp, "架构设计")
        assert kp.read_bytes() == first
        assert study_file.read_bytes() == original
        kinds = set()
        total = 0
        for uid, lesson in teaching.LESSONS.items():
            page = topic.render_unit(tmp, "架构设计", uid, engine_ok=False)
            prose = page.split('<div id="teach-prose">', 1)[1].split('id="teach-demo"', 1)[0]
            assert prose.count('class="teach-inline-figure"') == len(lesson["segments"])
            assert prose.count('class="teach-details"') == len(lesson["segments"])
            assert 'class="teach-details" open' not in prose
            assert "原创示意" in prose
            context = json.loads(re.search(r'<script id="ctx" type="application/json">(.*?)</script>', page, re.S).group(1))
            assert lesson["segments"][0]["diagram"]["title"] in context["ctx"]
            for i, segment in enumerate(lesson["segments"], 1):
                total += 1
                diagram = segment["diagram"]
                kinds.add(diagram["kind"])
                assert len(segment["lead"]) <= 70
                assert all(len(p) <= 95 for p in segment["brief"])
                assert len(segment["example"]) <= 120
                assert diagram["caption"]
                svg = visuals.svg(diagram, f"test-{uid}-{i}")
                tree = ET.fromstring(svg)
                width, height = map(float, tree.attrib["viewBox"].split()[2:])
                assert tree.find("title") is not None and tree.find("desc") is not None
                for rect in tree.iter("rect"):
                    x, y, w, h = (float(rect.attrib[n]) for n in ("x", "y", "width", "height"))
                    assert 0 <= x <= x+w <= width and 0 <= y <= y+h <= height, (uid, diagram["title"])
                for text in tree.iter("text"):
                    assert 0 <= float(text.attrib["x"]) <= width
                    assert 0 <= float(text.attrib["y"]) <= height
            # 每个 article 内均图文穿插，图先于补充解释和完整推理。
            for article in prose.split('<article class="teach-segment"')[1:]:
                assert article.index('class="teach-inline-figure"') < article.index('class="teach-brief"')
                assert article.index('class="teach-example"') < article.index('class="teach-details"')
        assert len(kinds) >= 5, kinds
        assert total == 26, total

        # 显示只认账本，不从程序定义补图。
        ledger = kcs.load_kcs(str(cdir))
        segment = ledger["chapters"][0]["unit"]["teaching"]["segments"][0]
        segment["diagram"]["title"] = "账本中的新图名"
        kcs.save_kcs(str(cdir), ledger)
        assert "账本中的新图名" in topic.render_unit(tmp, "架构设计", "W1")
        for segment in ledger["chapters"][0]["unit"]["teaching"]["segments"]:
            for key in ("diagram", "lead", "brief", "example"):
                segment.pop(key, None)
        kcs.save_kcs(str(cdir), ledger)
        old = topic.render_unit(tmp, "架构设计", "W1")
        assert 'class="teach-inline-figure"' not in old
        assert teaching.LESSONS["W1"]["segments"][0]["paragraphs"][0][:20] in old
        assert study_file.read_bytes() == original

        bad = copy.deepcopy(teaching.LESSONS["W1"]["segments"][0]["diagram"])
        bad["title"] = '<script>alert("x")</script>'
        bad["nodes"][0]["title"] = '<img src=x onerror=alert(1)>'
        result = visuals.svg(bad, "safe")
        assert '<script>' not in result and '<img' not in result
        assert "&lt;script&gt;" in result
        assert visuals.split_paragraph("甲。乙！丙？") == ["甲。", "乙！", "丙？"]
        quoted = '先说“甲。”再说乙。'
        assert ''.join(visuals.split_paragraph(quoted)) == quoted
        assert visuals.split_paragraph(quoted)[0].endswith('。”')
    print(f"PASS {total} 幅内嵌图、{len(kinds)} 类布局、短段/折叠、几何/转义、账本边界与幂等")


if __name__ == "__main__":
    main()
