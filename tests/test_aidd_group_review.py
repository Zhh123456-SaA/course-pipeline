import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import aidd_data
import aidd_lab
import aidd_review


class GroupReviewTests(unittest.TestCase):
    def setUp(self):
        self.lib = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {"COURSE_LIB": str(self.lib)}))
        self.validate_unit = self.enterContext(mock.patch.object(aidd_lab, "unit_key"))
        self.original = {
            "inputs": {"input-1": {"rows": [["样本"], ["样本"]]}},
            "runs": {
                "audit-1": {
                    "input": "input-1",
                    "report": {"groups": [
                        {"identity": "样本", "rows": [2, 3], "disagree": False},
                        {"identity": "另一组", "rows": [5, 6], "disagree": True},
                    ]},
                },
                "older-run": {"input": "input-1", "report": {"groups": []}},
                "failed-run": {"input": "input-1", "error": "审计失败"},
            },
            "drafts": {"05/first": {"text": "旧草稿"}},
        }
        aidd_data.commit(self.lib, copy.deepcopy(self.original))

    def payload(self, **overrides):
        data = {
            "course": "05",
            "unit": "first",
            "id": "audit-1",
            "group": 2,
            "previous": "",
            "text": "  保留这组原始记录。  ",
        }
        data.update(overrides)
        return data

    def test_save_and_retry_from_another_unit_preserve_the_ledger(self):
        first = self.payload()
        saved = {"ok": True, "text": "保留这组原始记录。"}
        self.assertEqual(aidd_review.save(self.lib, first), saved)
        self.validate_unit.assert_called_with(self.lib, first)
        expected = copy.deepcopy(self.original)
        expected["runs"]["audit-1"]["reviews"] = {"2": saved["text"]}
        self.assertEqual(aidd_data.state(self.lib), expected)

        path = Path(aidd_data.book(self.lib))
        before = path.read_bytes()
        reopened = self.payload(unit="second")
        with mock.patch.object(aidd_data, "commit", wraps=aidd_data.commit) as commit:
            self.assertEqual(aidd_review.save(self.lib, reopened), saved)
            commit.assert_not_called()
        self.validate_unit.assert_called_with(self.lib, reopened)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(aidd_data.state(self.lib), expected)

    def test_two_editors_conflict_when_their_proposed_text_differs(self):
        first = self.payload(text="第一次保存")
        stale = self.payload(text="来自旧页面的修改")
        aidd_review.save(self.lib, first)
        with self.assertRaisesRegex(ValueError, "已更新"):
            aidd_review.save(self.lib, stale)
        self.assertEqual(aidd_data.state(self.lib)["runs"]["audit-1"]["reviews"], {"2": first["text"]})

        updated = self.payload(unit="second", previous=first["text"], text="核对后更新")
        self.assertEqual(aidd_review.save(self.lib, updated)["text"], updated["text"])
        aidd_review.save(self.lib, self.payload(group=5, text="第二组理由"))
        reviews = aidd_data.state(self.lib)["runs"]["audit-1"]["reviews"]
        self.assertEqual(reviews, {"2": updated["text"], "5": "第二组理由"})

    def test_rejects_invalid_runs_groups_and_text_without_writing(self):
        for overrides in (
            {"id": "missing"}, {"id": []}, {"id": "failed-run"},
            {"group": 3}, {"group": 99}, {"group": True}, {"group": "2"}, {"group": 2.0},
            {"text": " \n "}, {"text": "长" * 1601}, {"text": None}, {"previous": None},
        ):
            with self.subTest(overrides=overrides):
                with mock.patch.object(aidd_data, "commit") as commit:
                    with self.assertRaises(ValueError):
                        aidd_review.save(self.lib, self.payload(**overrides))
                    commit.assert_not_called()
        self.assertEqual(aidd_data.state(self.lib), self.original)

    def test_validates_lesson_before_accessing_storage(self):
        self.validate_unit.side_effect = ValueError("无效的课时")
        with mock.patch.object(aidd_data, "state") as state:
            with self.assertRaisesRegex(ValueError, "课时"):
                aidd_review.save(self.lib, self.payload(id=None))
            state.assert_not_called()


if __name__ == "__main__":
    unittest.main()
