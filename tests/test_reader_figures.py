"""Reader figure endpoint using an isolated course and a simulated Commons response."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / "src"), str(PROJ / "vendor")]

from PIL import Image
import serve
import study
import webimg


COURSE, LESSON = "fixture", "fixture:slides:slides:survey"
QUERY = "fluid mosaic model"
ANSWER = "The membrane is a lipid bilayer with proteins embedded in it."
SOURCE = "https://commons.wikimedia.org/wiki/File:Fluid_Mosaic_Model.png"
FIGURE = "https://upload.wikimedia.org/test/Fluid_Mosaic_Model.png"


class InMemoryConnection:
    """Exercise the real HTTP handler without a network connection."""

    def __init__(self, request):
        self.request = io.BytesIO(request)
        self.response = io.BytesIO()

    def makefile(self, *_):
        return self.request

    def sendall(self, data):
        self.response.write(data)


class ReaderFigureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cdir = Path(tmp.name) / COURSE
        self.cdir.mkdir()
        self.stack = patch.dict(os.environ, COURSE_LIB=tmp.name)
        self.stack.start()
        self.addCleanup(self.stack.stop)
        webimg.src_reset()
        self.addCleanup(webimg.src_reset)
        self.requests = []
        output = io.BytesIO()
        Image.new("RGB", (30, 20), "white").save(output, "PNG")
        self.png = output.getvalue()
        self.allow_image = True
        self.response = ANSWER + "\n【图】" + QUERY
        for target, key, replacement in [
            (serve.engine, "available", lambda *_: (True, "")),
            (serve.engine, "chat", self.fake_model),
            (webimg, "_try_get", self.fake_network),
            (webimg, "gate_image", self.no_gate),
        ]:
            mock = patch.object(target, key, replacement)
            mock.start()
            self.addCleanup(mock.stop)
        class Handler(serve.Handler):
            library_root = tmp.name
            course = ""

            def log_message(self, *_):
                pass

        self.handle = Handler
        self.identity = {"course": COURSE, "lesson": LESSON, "page": 1,
                         "tid": "page:p1", "request_id": "question_1"}

    def no_gate(self, *_):
        self.fail("automatic reference search made an extra model call")

    def fake_model(self, *_args, **_kwargs):
        return self.response, {}

    def fake_network(self, url, **_kwargs):
        self.requests.append(url)
        parsed = urlsplit(url)
        if parsed.hostname == "commons.wikimedia.org" and parsed.path == "/w/api.php":
            pages = {}
            for n, (title, link, license_) in enumerate([
                ("Reptile scales.jpg", FIGURE, "CC BY 4.0"),
                ("Fluid_Mosaic_Model.jpg", "https://example.org/foreign.png", "CC BY 4.0"),
                ("Fluid_Mosaic_Model_unclear.png", FIGURE, ""),
                ("Fluid_Mosaic_Model.png", FIGURE, "CC BY-SA 4.0"),
            ], 1):
                if n == 4 and not self.allow_image:
                    break
                pages[n] = {"index": n, "title": "File:" + title, "imageinfo": [{
                    "thumburl": link, "mime": "image/png", "descriptionurl": SOURCE,
                    "extmetadata": {"LicenseShortName": {"value": license_}, "Artist": {"value": "Test Author"}},
                }]}
            return "fixture", {"raw": json.dumps({"query": {"pages": pages}}).encode(), "mime": "application/json"}
        self.assertEqual(url, FIGURE)
        return "fixture", {"raw": self.png, "mime": "image/png"}

    def get(self, path, data=None, *, expect=200, **headers):
        method = "GET" if data is None else "POST"
        body = b"" if data is None else json.dumps(data).encode()
        header_lines = [f"{method} {path} HTTP/1.1", "Host: localhost", "Connection: close",
                        "Content-Type: application/json", f"Content-Length: {len(body)}"]
        header_lines.extend(f"{k}: {v}" for k, v in headers.items())
        connection = InMemoryConnection("\r\n".join(header_lines + ["", ""]).encode() + body)
        self.handle(connection, ("127.0.0.1", 0), None)
        response_headers, _, response_body = connection.response.getvalue().partition(b"\r\n\r\n")
        self.assertEqual(int(response_headers.split(b" ", 2)[1]), expect, response_body)
        return response_body

    def json(self, path, data=None, **headers):
        return json.loads(self.get(path, data, **headers))

    def ask(self, identity=None, **options):
        return self.json("/api/ask", {**(identity or self.identity), "question": "Explain the bilayer",
                                      "attach_image": False, **options})

    def turns(self):
        return self.json(f"/api/threads?lesson={LESSON}&page=1")["threads"][0]["turns"]

    def test_live_reference_is_scoped_archived_and_idempotent(self):
        answer = self.ask()
        self.assertEqual((answer["text"], answer["img_query"], self.requests), (ANSWER, QUERY, []))
        second = {**self.identity, "request_id": "question_2"}
        self.ask(second)
        self.assertEqual(self.turns()[1]["images"], [])

        self.assertFalse(self.json("/api/reader-figure", {**self.identity, "page": 2})["ok"])
        self.assertFalse(self.json("/api/reader-figure", {**self.identity, "tid": "another-selection"})["ok"])
        self.assertFalse(self.json("/api/reader-figure", {**self.identity, "lesson": "another:slides:slides:survey"})["ok"])
        self.json("/api/reader-figure", self.identity, expect=403, Origin="https://example.org")
        self.assertEqual(self.requests, [])

        # Two clients may request the same saved picture at once.
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.json("/api/reader-figure",
                                {**self.identity, "query": "do not trust client text"}), range(2)))
        self.assertEqual(results[0], results[1])
        image, = results[0]["images"]
        self.assertEqual((image["source_page"], image["author"], image["license"], image["caption"]),
                         (SOURCE, "Test Author", "CC BY-SA 4.0", "Fluid Mosaic Model"))
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(parse_qs(urlsplit(self.requests[0]).query)["gsrsearch"], [QUERY])
        self.assertEqual(self.requests[1], FIGURE)
        turns = {turn["request_id"]: turn for turn in self.turns()}
        self.assertEqual(turns["question_1"]["images"][0]["src"], image["src"])
        self.assertEqual(turns["question_2"]["images"], [], "identical text in two different rounds")

        paths = [Path(study.study_ledger_path(str(self.cdir))), Path(webimg.ledger_path(str(self.cdir)))]
        before = [path.read_bytes() for path in paths]
        asset = Path(webimg.web_dir(str(self.cdir))) / image["file"]
        asset.unlink()
        self.assertEqual(self.get(image["src"]), self.png)
        replay = self.ask()
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["img_query"], QUERY)
        self.assertEqual(self.json("/api/reader-figure", self.identity), results[0])
        self.assertEqual(len(self.requests), 2)
        self.assertEqual([path.read_bytes() for path in paths], before)

    def test_empty_or_unusable_lookup_keeps_the_answer(self):
        self.ask()
        self.allow_image = False
        self.assertEqual(self.json("/api/reader-figure", self.identity), {"ok": False, "images": []})
        self.assertEqual(len(self.requests), 2, "each fallback sends only a topic and downloads nothing")
        self.assertEqual(self.turns()[0]["a"], ANSWER)
        self.assertEqual(self.turns()[0]["images"], [])
        self.assertFalse(self.json("/api/reader-figure", self.identity)["ok"])
        self.assertEqual(len(self.requests), 2, "short negative cache prevents repeated lookups")

    def test_no_lookup_for_practice_missing_topic_or_unsaved_answer(self):
        self.assertEqual(self.ask(learning_mode="practice")["img_query"], "")
        self.assertFalse(self.json("/api/reader-figure", self.identity)["ok"])
        other = {**self.identity, "request_id": "question_2"}
        self.response = ANSWER + "\n【图】https://example.org/file"
        self.assertEqual(self.ask(other)["img_query"], "")
        self.assertFalse(self.json("/api/reader-figure", other)["ok"])
        self.response = ANSWER + "\n【图】" + QUERY
        unsaved = {**self.identity, "request_id": "question_3"}
        with patch.object(study, "append_ladder", side_effect=OSError("fixture save failed")):
            self.assertEqual(self.ask(unsaved)["img_query"], "")
        self.assertFalse(self.json("/api/reader-figure", unsaved)["ok"])
        self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
