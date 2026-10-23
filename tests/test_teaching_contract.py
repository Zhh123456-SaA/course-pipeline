"""全课程教学契约；拒绝薄内容、规范图义、安全转义、幂等。"""
import copy
import json
import os
import sys
import unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "vendor"))
import teaching_contract as contract
import topic_teaching
import generate
import design
from _teaching_fixture import teaching


class TeachingContract(unittest.TestCase):
    def test_shared_render(self):
        t = contract.normalize(teaching())
        page = topic_teaching.render(t)
        self.assertEqual(page.count('class="teach-inline-figure"'), 3)
        self.assertLess(page.index('teach-inline-figure'), page.index('teach-brief'))
        self.assertLess(page.index('teach-example'), page.index('teach-details'))
        self.assertNotIn('id="teach-demo"', page)
        self.assertIn('独立练习', page)
        self.assertEqual(t, contract.normalize(copy.deepcopy(t)))
        self.assertEqual(page, topic_teaching.render(t))

    def test_missing_or_thin_rejected(self):
        for value in (None, {}, {"segments": []}):
            with self.assertRaises(ValueError):
                contract.normalize(value)
        for field in ("diagram", "brief", "example", "paragraphs"):
            t = teaching()
            del t["segments"][0][field]
            with self.assertRaises(ValueError, msg=field):
                contract.normalize(t)

    def test_safety_and_layout(self):
        for kind in ("<script>", "matrix", "html"):
            t = teaching()
            t["segments"][0]["diagram"]["kind"] = kind
            with self.assertRaises(ValueError):
                contract.normalize(t)
        t = teaching()
        t["segments"][0]["diagram"]["nodes"].append({"title": "多余", "detail": "越界"})
        with self.assertRaises(ValueError):
            contract.normalize(t)
        t = teaching()
        t["sources"][0]["url"] = "javascript:alert(1)"
        with self.assertRaises(ValueError):
            contract.normalize(t)
        t = teaching()
        t["segments"][0]["lead"] = '<img src=x onerror="alert(1)">'
        t["segments"][0]["diagram"]["html"] = '<script>alert(1)</script>'
        normalized = contract.normalize(t)
        self.assertNotIn('html', normalized["segments"][0]["diagram"])
        self.assertNotIn('<img src=x', topic_teaching.render(normalized))

    def test_actual_generator_requires_teaching(self):
        unit = {"label": "比较", "goal": "比较条件", "points": [{"t": "先看条件"}]}
        with self.assertRaisesRegex(ValueError, "teaching"):
            generate.normalize_outline({"units": [unit]}, {}, require_teaching=True)
        unit["teaching"] = teaching()
        chapters, _ = generate.normalize_outline({"units": [unit]}, {}, require_teaching=True)
        self.assertEqual(len(chapters[0]["unit"]["teaching"]["segments"]), 3)
        self.assertNotIn('架构', json.dumps(chapters, ensure_ascii=False))

    def test_both_generation_prompts(self):
        self.assertIn('先教学再练习', generate.build_prompt({})[0])
        with open(design.TEMPLATE_PATH, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('所有学科统一采用的教学默认', text)
        self.assertIn('一次追问一个问题', text)
        self.assertIn('先教学，再引导练习', text)


if __name__ == '__main__':
    unittest.main()
