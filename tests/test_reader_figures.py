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
from ledger import atomic_write_json
import reader_figures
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
                ("Reptile scales.jpg", "https://upload.wikimedia.org/test/scales.png", "CC BY 4.0"),
                ("Fluid_Mosaic_Model.jpg", "https://example.org/foreign.png", "CC BY 4.0"),
                ("Fluid_Mosaic_Model_unclear.png", "https://upload.wikimedia.org/test/unclear.png", ""),
                ("Fluid_Mosaic_Model.png", FIGURE, "CC BY-SA 4.0"),
            ], 1):
                if n == 4 and not self.allow_image:
                    break
                pages[n] = {"index": n, "title": "File:" + title, "imageinfo": [{
                    "thumburl": link, "mime": "image/png", "descriptionurl": SOURCE,
                    "extmetadata": {"LicenseShortName": {"value": license_}, "Artist": {"value": "Test Author"}},
                }]}
            return "fixture", {"raw": json.dumps({"query": {"pages": pages}}).encode(), "mime": "application/json"}
        if parsed.hostname == "api.openverse.org":
            return "fixture", {"raw": b'{"results":[]}', "mime": "application/json"}
        self.fail("Reference previews must not download image files")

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

    def test_live_reference_is_scoped_linked_and_idempotent(self):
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
        sent = {urlsplit(url).hostname: parse_qs(urlsplit(url).query) for url in self.requests}
        self.assertEqual(sent["commons.wikimedia.org"]["gsrsearch"], [QUERY])
        self.assertEqual(sent["api.openverse.org"]["q"], [QUERY])
        self.assertEqual(image["src"], FIGURE)
        self.assertNotIn("file", image)
        turns = {turn["request_id"]: turn for turn in self.turns()}
        self.assertEqual(turns["question_1"]["images"][0]["src"], image["src"])
        self.assertEqual(turns["question_2"]["images"], [], "identical text in two different rounds")

        path = Path(study.study_ledger_path(str(self.cdir)))
        before = path.read_bytes()
        self.assertFalse(Path(webimg.web_dir(str(self.cdir))).exists())
        self.assertFalse(Path(webimg.ledger_path(str(self.cdir))).exists())
        self.assertEqual(webimg.images_by_page_for_stem(str(self.cdir), "slides"), {})
        self.assertEqual(webimg.images_for_page(str(self.cdir), LESSON), [])
        replay = self.ask()
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["img_query"], QUERY)
        self.assertEqual(self.json("/api/reader-figure", self.identity), results[0])
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(path.read_bytes(), before)

    def test_empty_or_unusable_lookup_keeps_the_answer(self):
        self.ask()
        self.allow_image = False
        self.assertEqual(self.json("/api/reader-figure", self.identity), {"ok": False, "images": []})
        self.assertEqual(len(self.requests), 2, "each fallback sends only a topic and downloads nothing")
        self.assertEqual(self.turns()[0]["a"], ANSWER)
        self.assertEqual(self.turns()[0]["images"], [])
        self.assertFalse(Path(webimg.web_dir(str(self.cdir))).exists())

    def test_page_figure_needs_no_model_hint_and_renders_from_the_original(self):
        digest = reader_figures.RIBOSOME_DECK
        source = self.cdir / ".ledger/source.json"
        atomic_write_json(str(source), {"sources": {"slides": {"sha256": digest, "slug": "slides"}}})
        pages = self.cdir / ".ledger/pages/slides.json"
        atomic_write_json(str(pages), {"sha256": digest, "pages": [
            {"no": 11, "text": "rRNA processing"},
            {"no": 12, "text": "Ribosome assembly", "image": "p012.png"},
        ]})
        asset = self.cdir / "assets/slides/p012.png"
        asset.parent.mkdir(parents=True)
        Image.new("RGB", (200, 100), "#154a9f").save(asset)
        original = asset.read_bytes()

        identity = {**self.identity, "page": 11, "tid": "page:p11"}
        self.response = "组装发生在核内。亚基前体经核孔到达胞质。"
        answer = self.ask(identity, question="什么叫输出因子、组装因子")
        self.assertEqual(answer["img_query"], "")
        self.assertTrue(answer["reader_figure"])
        image, = self.json("/api/reader-figure", identity)["images"]
        self.assertEqual(image["kind"], "course_figure")
        self.assertEqual(urlsplit(image["source_page"]).fragment, "p12")
        with Image.open(io.BytesIO(self.get(image["src"]))) as crop:
            self.assertEqual(crop.size, (88, 45))
        self.assertEqual(original, asset.read_bytes())
        self.assertFalse(Path(webimg.web_dir(str(self.cdir))).exists())
        self.assertEqual(self.requests, [])
        self.assertEqual(self.ask(identity, question="什么叫输出因子、组装因子")["reader_figure"], True)

        atomic_write_json(str(source), {"sources": {"slides": {"sha256": "a" * 64, "slug": "slides"}}})
        self.get(image["src"], expect=404)

    def test_caption_can_supply_topic_but_cannot_override_incompatible_title(self):
        right = {"url": FIGURE, "source_page": SOURCE, "title": "Nuclear assembly",
                 "license": "CC BY 4.0", "description": "Eukaryotic ribosome biogenesis overview"}
        wrong = {**right, "url": "https://upload.wikimedia.org/test/bacteria.png",
                 "title": "Bacterial ribosome biogenesis"}
        with patch.object(webimg, "collect_candidates", return_value={"items": [wrong, right]}) as search:
            image = webimg.find_reader_image("eukaryotic ribosome biogenesis")
        self.assertEqual(image["url"], FIGURE)
        self.assertFalse(search.call_args.kwargs["include_papers"])

    def test_answer_naming_an_original_figure_beats_external_query(self):
        digest = "b" * 64
        atomic_write_json(str(self.cdir / ".ledger/source.json"),
                          {"sources": {"slides": {"sha256": digest, "slug": "slides"}}})
        atomic_write_json(str(self.cdir / ".ledger/pages/slides.json"),
                          {"sha256": digest, "pages": [{"no": 1, "text": "Cell cycle", "image": "p001.png"}]})
        asset = self.cdir / "assets/slides/p001.png"
        asset.parent.mkdir(parents=True)
        original = Image.new("RGB", (200, 120), "white")
        original.paste("#164a9e", (120, 10, 195, 60))
        original.save(asset)
        original_bytes = asset.read_bytes()
        self.response = ("G0 是 G1 期时可以离开细胞周期的一条岔路。"
                         "看课件右上角的小图，G0 的箭头从主环指向外面。\n"
                         "【图】cell cycle G0 G1 branch diagram")
        answer = self.ask(question="G0期在哪两个时期之间", attach_image=True, rect=[1, 3, 98, 96])
        self.assertTrue(answer["reader_figure"])
        image, = self.json("/api/reader-figure", self.identity)["images"]
        self.assertEqual(image["kind"], "course_figure")
        with Image.open(io.BytesIO(self.get(image["src"]))) as crop:
            self.assertLess(crop.width, original.width)
            self.assertLess(crop.height, original.height)
            red, _, blue = crop.getpixel((crop.width // 2, crop.height // 2))
            self.assertGreater(blue, red + 70)
        self.assertEqual(asset.read_bytes(), original_bytes)
        self.assertFalse(Path(webimg.web_dir(str(self.cdir))).exists())
        self.assertEqual(self.requests, [])
        before = Path(study.study_ledger_path(str(self.cdir))).read_bytes()
        self.assertEqual(self.json("/api/reader-figure", self.identity)["images"], [image])
        self.assertEqual(Path(study.study_ledger_path(str(self.cdir))).read_bytes(), before)

    def test_missing_figure_evidence_does_not_repeat_formula_or_text(self):
        for answer in ("没看到课件右上角的小图，只读到了公式。",
                       "图里只显示公式，没画出作用方向。"):
            self.assertIsNone(reader_figures.choose("b" * 64, 1, "这页在说什么", answer,
                                                   visual={"ok": True}, rect=[0, 0, 100, 100]))

    def test_close_up_keeps_the_seen_region(self):
        rect = [61, 13, 30, 34]
        figure = reader_figures.choose("b" * 64, 1, "G0期是什么",
                                       "看课件右上角的小图，G0 的箭头在主环外。",
                                       visual={"ok": True}, rect=rect)
        self.assertEqual(figure.area, tuple(rect))

    def test_caption_subscripts_and_query_layout_words(self):
        right = {"url": FIGURE, "source_page": SOURCE, "title": "Cell cycle",
                 "license": "CC BY 4.0", "description": "Path from G₀ back to G₁"}
        wrong = {**right, "url": "https://upload.wikimedia.org/test/mitosis.png",
                 "description": "G₁ phase and mitosis"}
        with patch.object(webimg, "collect_candidates", return_value={"items": [wrong, right]}) as search:
            image = webimg.find_reader_image("cell cycle G₀ G₁ branch diagram")
        self.assertEqual(image["url"], FIGURE)
        self.assertEqual(search.call_args.args[0], "cell cycle G0 G1 diagram")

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
