"""Saved reader box deletion; all data lives in a temporary fixture."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
from urllib.parse import urlencode
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vendor"))
import serve
import study


class SavedBoxTests(unittest.TestCase):
    def test_only_one_visual_identity_removed_and_retry_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            lesson = "test:deck:survey:survey"
            box = {"p": 1, "r": [12.5, 20, 30, 25]}
            other = {"p": 1, "r": [12.6, 20, 30, 25], "q": "keep"}
            ladder = [{"p": 1, "q": "keep Q/A", "a": "answer", "rect": box["r"]}]
            keep = {"drafts": {"other": "keep this draft"}, "ladder": ladder}
            rec = {**keep, "marks": [box, {**box, "q": "same rectangle"}, other]}
            neighbor = {"marks": [box]}
            study.save_study(td, {"lessons": {lesson: rec, "test:other": neighbor}})
            self.assertEqual(study.delete_mark(td, lesson, box), 2)
            ledger = Path(study.study_ledger_path(td))
            first = ledger.read_bytes()
            self.assertEqual(study.delete_mark(td, lesson, box), 0)
            self.assertEqual(first, ledger.read_bytes())
            self.assertEqual([x["q"] for x in study.marks_of(td, lesson)], ["keep"])
            self.assertEqual(study.deleted_marks_of(td, lesson), [box])
            data = study.load_study(td)
            self.assertEqual(data["lessons"]["test:other"], neighbor)
            for k, v in keep.items():
                self.assertEqual(data["lessons"][lesson][k], v)
            serve.record("/api/mark", "mark", {"lesson": lesson, "mark": box}, td)
            self.assertEqual(len(study.marks_of(td, lesson)), 1)
            serve.record("/api/mark", "mark", {"lesson": lesson, "mark": box, "new_box": True}, td)
            self.assertEqual(len(study.marks_of(td, lesson)), 2)
            self.assertEqual(study.deleted_marks_of(td, lesson), [])
            self.assertTrue(list((ledger.parent / "backups").glob("study.json.*")))

    def test_http_delete_and_reload_use_the_same_ledger(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "fixture"
            lesson = "fixture:slides:slides:survey"
            first = {"p": 1, "r": [10, 20, 30, 40]}
            second = {"p": 1, "r": [55, 20, 25, 30]}
            study.save_study(str(root), {"lessons": {lesson: {"marks": [first, second]}}})

            class FixtureHandler(serve.Handler):
                library_root = td

            with ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler) as server:
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    def send(course, headers=None):
                        conn.request("POST", "/api/mark-del",
                                     json.dumps({"course": course, "lesson": lesson, "mark": first}),
                                     headers or {"Content-Type": "application/json"})
                        reply = conn.getresponse()
                        return reply.status, json.loads(reply.read())
                    self.assertEqual(send("fixture", {"Content-Type": "text/plain"})[0], 403)
                    self.assertEqual(send("fixture", {"Content-Type": "application/json",
                                                      "Origin": "https://example.invalid"})[0], 403)
                    self.assertEqual(send("another")[0], 400)
                    self.assertEqual(send("fixture"), (200, {"ok": True, "removed": 1}))
                    conn.request("GET", "/api/marks?" + urlencode({"course": "fixture", "lesson": lesson}))
                    reply = conn.getresponse()
                    self.assertEqual(reply.status, 200)
                    response = json.loads(reply.read())
                    self.assertEqual(response["marks"], [{**second, "lesson": lesson}])
                    self.assertEqual(response["deleted_marks"], [first])
                finally:
                    conn.close()
                    server.shutdown()
                    worker.join(timeout=2)

    def test_invalid_selection_cannot_mutate(self):
        with tempfile.TemporaryDirectory() as td:
            study.save_study(td, {"lessons": {"test:one": {"marks": []}}})
            ledger = Path(study.study_ledger_path(td))
            before = ledger.read_bytes()
            for mark in (None, {"p": 0, "r": [1, 2, 3, 4]},
                         {"p": 1, "r": [1, 2, 3, float("nan")]}):
                with self.assertRaises(ValueError):
                    study.delete_mark(td, "test:one", mark)
            self.assertEqual(before, ledger.read_bytes())


if __name__ == "__main__":
    unittest.main()
