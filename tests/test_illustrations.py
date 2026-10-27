# -*- coding: utf-8 -*-
"""图文配套、示意图与标注；所有模型和网络均为隔离桩。"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import illustrations as I
import study
import webimg

ANSWER = "细胞核储存遗传信息。线粒体参与 ATP 合成。细胞膜围成细胞边界。"
QUESTION = "细胞器分别在哪里、有什么作用？"


def plan():
    return {"ok": True, "title": "细胞结构示意", "summary": "先辨认边界，再对照编号看细胞器。",
            "shapes": [{"shape": "ellipse", "box": [.08, .08, .84, .8], "color": "blue"},
                       {"shape": "ellipse", "box": [.3, .2, .25, .25], "color": "purple"}],
            "annotations": [{"label": "细胞核", "explanation": "对照本轮回答：储存遗传信息。",
                             "quote": "细胞核储存遗传信息", "confidence": .95,
                             "shape": "ellipse", "box": [.3, .2, .25, .25]}]}


class Illustrations(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="illustrations-")
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.cdir = str(Path(self.root) / "sandbox")
        self.env = patch.dict(os.environ, {"COURSE_LIB": self.root})
        self.env.start(); self.addCleanup(self.env.stop)
        self.no_net = patch.object(webimg, "_open", side_effect=AssertionError("network forbidden"))
        self.no_net.start(); self.addCleanup(self.no_net.stop)
        self.models = patch.object(I, "plan_diagram", side_effect=AssertionError("real model forbidden"))
        self.models.start(); self.addCleanup(self.models.stop)

    def empty(self, *a, **kw):
        return {"ok": False, "images": [], "errors": {"wikimedia": "offline"}}

    def generate(self, **kw):
        return I.find_for_answer(self.cdir, "sandbox", "cell structure", QUESTION, ANSWER,
                                  finder=self.empty, planner=lambda *a: plan(), **kw)

    def original(self):
        from PIL import Image
        import io
        stream = io.BytesIO(); Image.new("RGB", (400, 200), "white").save(stream, format="PNG")
        raw = stream.getvalue(); sha = hashlib.sha1(raw).hexdigest()
        webimg.store_image(self.cdir, {"raw": raw, "sha1": sha, "ext": ".png"})
        return {"sha1": sha, "ext": ".png", "url": "https://upload.wikimedia.org/cell.png",
                "domain": "upload.wikimedia.org", "license": "CC BY-SA 4.0", "author": "Author",
                "source_page": "https://commons.wikimedia.org/wiki/File:Cell.png", "gate": True}

    def test_empty_search_generates_labeled_diagram(self):
        got = self.generate()
        self.assertTrue(got["ok"])
        image = got["images"][0]
        self.assertEqual(image["kind"], "generated")
        self.assertEqual(image["notes"][0]["label"], "细胞核")
        svg = (Path(webimg.web_dir(self.cdir)) / (image["sha1"] + image["ext"])).read_text(encoding="utf-8")
        self.assertIn("<ellipse", svg)
        self.assertIn("细胞核", svg)
        self.assertIn("AI 教学示意图", svg)

    def test_cache_does_not_repeat_search_or_generation_and_rebuilds(self):
        first = self.generate()
        image = first["images"][0]
        asset = Path(webimg.web_dir(self.cdir)) / (image["sha1"] + image["ext"])
        expected = asset.read_bytes()
        before = Path(webimg.ledger_path(self.cdir)).read_bytes()
        asset.unlink()
        def forbidden(*a, **kw): raise AssertionError("cached recipe must rebuild locally")
        second = I.find_for_answer(self.cdir, "sandbox", "cell structure", QUESTION, ANSWER,
                                    finder=forbidden, planner=forbidden)
        self.assertTrue(second["cached"])
        self.assertEqual(asset.read_bytes(), expected)
        self.assertEqual(Path(webimg.ledger_path(self.cdir)).read_bytes(), before)

    def test_same_query_different_answer_does_not_reuse_diagram(self):
        self.generate()
        calls = []
        I.find_for_answer(self.cdir, "sandbox", "cell structure", QUESTION, ANSWER + "再看边界。",
                           finder=self.empty, planner=lambda *a: calls.append(a) or plan())
        self.assertEqual(len(calls), 1)

    def test_damaged_derived_svg_is_rebuilt_without_model(self):
        got = self.generate(); pic = got["images"][0]
        file = Path(webimg.web_dir(self.cdir)) / (pic["sha1"] + ".svg")
        good = file.read_bytes(); file.write_bytes(b"damaged")
        self.assertTrue(self.generate()["cached"])
        self.assertEqual(file.read_bytes(), good)

    def test_generated_diagram_card_keeps_identity_and_numbered_notes(self):
        import cards
        pic = self.generate()["images"][0]
        threads = [{"tid": "thread", "page": 3, "turns": [{"q": QUESTION, "a": ANSWER,
                                                            "gave_answer": True}]}]
        made, _skipped = cards.build_cards_from_threads("sandbox", "sandbox:lecture:lecture:survey",
            "lecture.pdf", "a" * 40, threads, images_by_tid={("thread", 3): [{**pic, "path": "diagram.svg"}]})
        self.assertTrue(made)
        self.assertIn("AI 教学示意图", made[0]["fields"]["Back"])
        self.assertIn("细胞核", made[0]["fields"]["Back"])
        self.assertNotIn("自动搜得", made[0]["fields"]["Back"])

    def test_annotation_keeps_original_and_attribution(self):
        original = self.original()
        source = Path(webimg.web_dir(self.cdir)) / (original["sha1"] + ".png")
        before = source.read_bytes()
        got = I.find_for_answer(self.cdir, "sandbox", "cell", QUESTION, ANSWER,
                                finder=lambda *a, **kw: {"ok": True, "images": [original]},
                                annotator=lambda *a: plan(), planner=lambda *a: self.fail("no generation"))
        image = got["images"][0]
        self.assertEqual(image["kind"], "annotated")
        self.assertEqual(image["original_sha1"], original["sha1"])
        self.assertEqual(image["license"], "CC BY-SA 4.0")
        self.assertEqual(image["source_page"], original["source_page"])
        self.assertEqual(source.read_bytes(), before)
        svg = (source.parent / (image["sha1"] + ".svg")).read_text(encoding="utf-8")
        self.assertIn("data:image/png;base64,", svg)
        self.assertIn("AI 辅助标注", svg)
        study.append_images(self.cdir, "sandbox:lecture:lecture:survey", 3, "thread", "cell", [image])
        saved = study.images_of(self.cdir)[0]
        self.assertEqual(saved["license"], original["license"])
        self.assertEqual(saved["source_page"], original["source_page"])

    def test_same_drawing_can_bind_to_two_different_answers(self):
        lesson = "sandbox:lecture:lecture:survey"
        study.append_ladder(self.cdir, lesson, 3, QUESTION, ANSWER, tid="thread")
        study.append_ladder(self.cdir, lesson, 3, "另一个问题", ANSWER + "补充。", tid="thread")
        a = self.generate()["images"][0]
        b = {**a, "question": "另一个问题", "answer_key": hashlib.sha1((ANSWER + "补充。").encode()).hexdigest()}
        self.assertEqual(study.append_images(self.cdir, lesson, 3, "thread", "cell", [a, b]), 2)
        turns = study.threads_of(self.cdir, lesson)[0]["turns"]
        self.assertEqual([len(t["images"]) for t in turns], [1, 1])

    def test_unmatched_quotes_and_low_confidence_are_not_drawn(self):
        data = plan()
        data["annotations"][0]["quote"] = "这是图里不存在的叶绿体"
        self.assertFalse(I.normalize_plan(data, ANSWER, "annotated")["annotations"])
        data = plan(); data["annotations"][0]["confidence"] = .4
        self.assertFalse(I.normalize_plan(data, ANSWER, "annotated")["annotations"])

    def test_invalid_geometry_is_rejected(self):
        for box in ([0, 0, float('nan'), .3], [-.2, 0, .3, .4], [0, 0, 9, 2], [.9, .9, .4, .4]):
            data = plan(); data["annotations"][0]["box"] = box
            self.assertFalse(I.normalize_plan(data, ANSWER, "annotated")["annotations"])

    def test_svg_is_not_model_markup_and_text_is_escaped(self):
        data = plan(); data["title"] = '<script>alert(1)</script>'
        data["shapes"].append({"shape": "script", "value": "fetch('secret')"})
        normalized = I.normalize_plan(data, ANSWER, "generated")
        svg = I.render_svg(normalized, "generated").decode("utf-8")
        self.assertNotIn("<script", svg)
        self.assertIn("&lt;script&gt;", svg)
        self.assertNotIn("fetch(", svg)

    def test_failed_models_do_not_report_generation_success(self):
        got = I.find_for_answer(self.cdir, "sandbox", "cell", QUESTION, ANSWER,
                                finder=self.empty, planner=lambda *a: None)
        self.assertFalse(got["ok"])
        self.assertFalse(got["images"])
        self.assertIn("visual_error", got)

    def test_presentation_persists_on_exact_turn_in_history(self):
        lesson = "sandbox:lecture:lecture:survey"
        study.append_ladder(self.cdir, lesson, 3, QUESTION, ANSWER, tid="thread")
        study.append_ladder(self.cdir, lesson, 3, "第二问", "另一段回答", tid="thread")
        got = self.generate()
        study.append_images(self.cdir, lesson, 3, "thread", "cell", got["images"])
        pic = study.images_of(self.cdir, lesson)[0]
        self.assertEqual(pic["kind"], "generated")
        self.assertTrue(pic["notes"])
        turns = study.threads_of(self.cdir, lesson)[0]["turns"]
        self.assertEqual(len(turns[0]["images"]), 1)
        self.assertFalse(turns[1]["images"])

    def test_context_comes_from_saved_matching_turn(self):
        lesson = "sandbox:lecture:lecture:survey"
        study.append_ladder(self.cdir, lesson, 3, QUESTION, ANSWER, tid="first")
        study.append_ladder(self.cdir, lesson, 4, QUESTION, "不相关页", tid="second")
        self.assertEqual(I.answer_of(self.cdir, lesson, 3, "first", QUESTION), ANSWER)
        self.assertEqual(I.answer_of(self.cdir, lesson, 3, "second", QUESTION), "")

    def test_answer_fingerprint_resolves_repeated_question(self):
        lesson = "sandbox:lecture:lecture:survey"
        study.append_ladder(self.cdir, lesson, 3, QUESTION, ANSWER, tid="thread")
        study.append_ladder(self.cdir, lesson, 3, QUESTION, "后一次不同回答", tid="thread")
        key = hashlib.sha1(ANSWER.encode("utf-8")).hexdigest()
        self.assertEqual(I.answer_of(self.cdir, lesson, 3, "thread", QUESTION, key), ANSWER)

    def test_notes_export_keeps_generated_identity_and_quotes(self):
        import render
        pic = self.generate()["images"][0]
        text = render.render_images_md([{**pic, "file": pic["sha1"] + ".svg"}])
        self.assertIn("AI 教学示意图", text)
        self.assertIn("细胞核储存遗传信息", text)
        self.assertNotIn("自动搜得", text)

    def test_no_derivatives_original_is_kept_and_not_annotated(self):
        original = self.original(); original["license"] = "by-nc-nd 4.0"
        calls = []
        got = I.find_for_answer(self.cdir, "sandbox", "cell", QUESTION, ANSWER,
                                finder=lambda *a, **kw: {"ok": True, "images": [original]},
                                annotator=lambda *a: calls.append(a), planner=lambda *a: plan())
        self.assertFalse(calls)
        self.assertEqual(got["images"][0]["kind"], "generated")

    def test_arrow_polygon_and_polyline_render_from_bounded_geometry(self):
        data = plan()
        for shape in ("arrow", "polyline", "polygon"):
            pts = [[.1, .2], [.3, .3], [.3, .5]] if shape == "polygon" else [[.1, .2], [.3, .4]]
            data["shapes"].append({"shape": shape, "points": pts, "color": "orange"})
        svg = I.render_svg(I.normalize_plan(data, ANSWER, "generated"), "generated").decode()
        self.assertIn("<polygon", svg)
        self.assertIn("<polyline", svg)
        self.assertIn('marker-end="url(#arrow)"', svg)

    def test_http_chat_handoff_preserves_existing_diagram_asset_and_history(self):
        import serve
        import threading
        import urllib.request
        from urllib.parse import urlencode
        lesson = "sandbox:lecture:lecture:survey"
        study.append_ladder(self.cdir, lesson, 3, QUESTION, ANSWER, tid="thread")
        server = serve.make_server(self.root, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{server.server_address[1]}"
        payload = {"course": "sandbox", "lesson": lesson, "page": 3, "tid": "thread",
                   "manual": True, "mode": "diagram",
                   "query": "cell", "concept": QUESTION, "answer_key": hashlib.sha1(ANSWER.encode()).hexdigest()}
        try:
            with patch.object(webimg, "find_images", side_effect=AssertionError('no automatic search')), \
                 patch.object(I, "plan_diagram", side_effect=AssertionError('no automatic planning')) as planner:
                def post():
                    req = urllib.request.Request(base + "/api/find-image", data=json.dumps(payload).encode(),
                                                 headers={"Content-Type": "application/json"})
                    with opener.open(req, timeout=8) as response: return json.load(response)
                first, second = post(), post()
                self.assertTrue(first["ok"])
                self.assertTrue(first['handoff'])
                self.assertEqual(first['action'], 'diagram')
                self.assertEqual(first['images'], [])
                self.assertEqual(second['prompt'], first['prompt'])
                self.assertEqual(first['billing']['calls'], 0)
                planner.assert_not_called()
            # Pre-existing local diagrams still restore without a model after migration.
            existing = self.generate()['images'][0]
            study.append_images(self.cdir, lesson, 3, 'thread', 'cell', [existing])
            src = webimg.image_payload('sandbox', existing)['src']
            asset = Path(webimg.web_dir(self.cdir)) / (existing['sha1'] + '.svg')
            good = asset.read_bytes(); asset.unlink()
            with opener.open(base + src, timeout=8) as response:
                self.assertEqual(response.headers.get_content_type(), "image/svg+xml")
                self.assertEqual(response.read(), good)
            with opener.open(base + "/api/threads?" + urlencode({"course": "sandbox", "lesson": lesson}), timeout=8) as response:
                history = json.load(response)
            image = history["threads"][0]["turns"][0]["images"][0]
            self.assertEqual(image["src"], src)
            self.assertEqual(image["kind"], "generated")
            self.assertTrue(image["notes"])
        finally:
            server.shutdown(); server.server_close(); thread.join(5)


if __name__ == "__main__":
    unittest.main()
