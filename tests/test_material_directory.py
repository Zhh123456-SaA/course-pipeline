# -*- coding: utf-8 -*-
"""Course shelf order and exact external source selection."""
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest

PROJECT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJECT / "src"), str(PROJECT / "vendor")]

import catalog
import extsources
import workbench


class MaterialDirectoryTests(unittest.TestCase):
    def test_course_sections_order_and_keep_legacy_detail(self):
        subject = "生物"
        course = "细胞生物学"
        stems = ["第10章 细胞周期", "第3章 细胞膜", "新课件", "旧习题", "补充图册"]
        rows = [
            {"stem": stem, "group": course, "file": stem + ".pdf", "course": course,
             "url": workbench.courseware_url(subject, course, stem),
             "readable_url": workbench.study_reader_url(subject, stem),
             "pages": 2, "trace_pages": 0}
            for stem in stems
        ]
        config = {"materials": {subject: {
            "hide": ["旧习题"],
            "titles": {stems[1]: "细胞膜"},
            "sections": [
                {"title": "主课件", "stems": [stems[1], stems[0]]},
                {"title": "参考图册", "stems": [stems[-1], stems[0]], "folded": True},
                {"title": "未导入", "stems": ["缺失"]},
            ],
        }}}
        groups = catalog.group_sources(subject, rows, config)
        self.assertEqual(groups, catalog.group_sources(subject, list(reversed(rows)), config))
        group = groups[0]
        self.assertEqual([r["stem"] for r in group["sources"]],
                         [stems[1], stems[0], stems[-1], stems[2]])
        self.assertIn("旧习题", [r["stem"] for r in rows])
        self.assertEqual(catalog.material_title(subject, stems[1], config), "细胞膜")
        self.assertEqual(catalog.material_title(subject, stems[0], config), stems[0])
        rows[1]["title"] = catalog.material_title(subject, stems[1], config)
        rows[1]["exercises"] = {"title": "章节练习", "url": "/exercise-fixture", "count": 3}
        stats = {"name": subject, "groups": groups, "courseware": rows}
        html = workbench.render_course_group(stats, course, engine_ok=False)
        self.assertLess(html.index(">细胞膜</b>"), html.index(stems[0]))
        self.assertIn(rows[1]["readable_url"], html)
        self.assertIn('<summary>参考图册', html)
        self.assertNotIn("旧习题", html)
        self.assertNotIn("未导入", html)
        self.assertFalse('<a class="exercise-entry"' in html)
        detail = workbench.render_courseware(stats, course, stems[1], engine_ok=False)
        self.assertTrue('href="/exercise-fixture"' in detail)
        legacy = workbench.render_courseware(stats, course, "旧习题", engine_ok=False)
        self.assertIn("<h1>旧习题</h1>", legacy)
        self.assertEqual(
            [row["stem"] for row in catalog.group_sources(subject, rows)[0]["sources"]],
            sorted(stems),
        )

    def test_external_include_is_exact_and_exclude_still_applies(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            materials = root / "materials"
            materials.mkdir()
            for name in ("第3章[课件].PDF", "第4章.pdf", "未审核.pdf", "第3章课件.PDF"):
                (materials / name).write_bytes(b"fixture")
            configured = {"dir": str(materials), "include": ["第3章[课件].pdf", "第4章.pdf"],
                          "exclude": ["第4章*"]}
            cfg = root / ".sources.json"
            cfg.write_text(json.dumps({"groups": {"生物": [configured]}}), encoding="utf-8")
            found, warns = extsources.scan(folder, "生物")
            self.assertEqual(warns, [])
            self.assertEqual([record["stem"] for record in found], ["第3章[课件]"])
            self.assertEqual(extsources.files_in({**configured, "include": []}), [])
            self.assertEqual(len(extsources.files_in({"dir": str(materials)})), 4)


if __name__ == "__main__":
    unittest.main()
