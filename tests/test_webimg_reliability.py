# -*- coding: utf-8 -*-
"""找图可靠性回归：隔离网络、临时课程库，不调用任何模型。"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import webimg as W


def image(seed="a"):
    raw = b"\x89PNG\r\n\x1a\n" + seed.encode() * 20
    return {"raw": raw, "sha1": hashlib.sha1(raw).hexdigest(), "ext": ".png",
            "mime": "image/png", "bytes": len(raw), "via": "direct"}


class Reliability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="webimg-reliability-")
        self.addCleanup(self.tmp.cleanup)
        self.course = str(Path(self.tmp.name) / "sandbox")
        self.env = patch.dict(os.environ, {"COURSE_LIB": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.net = patch.object(W, "_open", side_effect=AssertionError("network forbidden"))
        self.net.start()
        self.addCleanup(self.net.stop)
        self.guesser = patch.object(W, "guess_wikimedia_names", return_value=[])
        self.guesser.start()
        self.addCleanup(self.guesser.stop)
        W.src_reset()
        self.addCleanup(W.src_reset)

    def source(self, q, c):
        return {"items": [{"url": "https://bkimg.cdn.bcebos.com/a.png"}],
                "tried": {"test": 1}, "errors": {}}

    def find(self, q="test", **kw):
        return W.find_images(self.course, "sandbox", q, sources=self.source,
                             fetch=lambda u: image(), gate=lambda *a: None, **kw)

    def test_query_shortening_preserves_the_concept(self):
        variants = W.query_variants("Venturi tube vertical standpipes pressure height diagram")
        self.assertEqual(variants[0], "Venturi tube vertical standpipes pressure height diagram")
        self.assertIn("Venturi tube", variants)
        self.assertIn("streamtube", W.query_variants("streamtube streamline tube fluid flow diagram"))
        self.assertLessEqual(len(variants), 3)

    def test_query_used_instead_of_long_question_and_no_paid_guesser(self):
        calls = []
        def wiki(q, **kw):
            calls.append(q)
            return [{"url": "https://upload.wikimedia.org/a.png"}] if q == "Venturi tube diagram" else []
        with patch.object(W, "wikimedia_api_urls", side_effect=wiki), \
             patch.object(W, "openverse_urls", return_value=[]), \
             patch.object(W, "epmc_figure_urls", return_value=[]), \
             patch.object(W, "bing_image_urls", side_effect=AssertionError("robots")), \
             patch.object(W, "guess_wikimedia_names", side_effect=AssertionError("paid model")):
            got = W.collect_candidates("Venturi tube pressure height diagram", "请解释这张图里液柱高度的原因")
        self.assertIn("Venturi tube", calls)
        self.assertNotIn("请解释这张图里液柱高度的原因", calls)
        self.assertTrue(got["items"])

    def test_api_error_is_not_an_empty_success(self):
        with patch.object(W, "_get_text", return_value='{"error":{"code":"ratelimited"}}'):
            with self.assertRaises(ValueError):
                W.wikimedia_api_urls("cell")

    def test_commons_uses_search_rank(self):
        pages = {"1": {"index": 2, "title": "File:second.png", "imageinfo": [{"url": "https://upload.wikimedia.org/2.png"}]},
                 "9": {"index": 1, "title": "File:first.png", "imageinfo": [{"url": "https://upload.wikimedia.org/1.png"}]}}
        with patch.object(W, "_get_text", return_value=json.dumps({"query": {"pages": pages}})):
            got = W.wikimedia_api_urls("cell")
        self.assertEqual(got[0]["title"], "first.png")

    def test_source_fairness_and_url_deduplication(self):
        wiki = [{"url": f"https://upload.wikimedia.org/{i}.png"} for i in range(12)]
        ov = [{"url": "https://upload.wikimedia.org/0.png"},
              {"url": "https://live.staticflickr.com/ov.jpg", "license": "by-sa"}]
        with patch.object(W, "wikimedia_api_urls", return_value=wiki), \
             patch.object(W, "openverse_urls", return_value=ov), \
             patch.object(W, "epmc_figure_urls", return_value=["https://cdn.ncbi.nlm.nih.gov/p.png"]), \
             patch.object(W, "bing_image_urls", side_effect=AssertionError("robots")):
            got = W.collect_candidates("cell")
        urls = got["urls"]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertIn("https://cdn.ncbi.nlm.nih.gov/p.png", urls[:W.MAX_CANDIDATES])
        self.assertIn("https://live.staticflickr.com/ov.jpg", urls[:W.MAX_CANDIDATES])

    def test_failing_wiki_really_enters_cooldown(self):
        with patch.object(W, "wikimedia_api_urls", side_effect=OSError("offline")), \
             patch.object(W, "openverse_urls", return_value=[]), \
             patch.object(W, "epmc_figure_urls", return_value=[]):
            for _ in range(W.SRC_SKIP_AFTER):
                W.collect_candidates("cell")
        self.assertFalse(W.src_available("wikimedia"))

    def test_download_failures_do_not_use_up_gate_budget(self):
        urls = [f"https://bkimg.cdn.bcebos.com/{i}.png" for i in range(24)]
        fetched, gated = [], []
        def fetch(u):
            fetched.append(u)
            return None if len(fetched) <= 8 else image(str(len(fetched)))
        def gate(*args):
            gated.append(args)
            return {"ok": True, "score": .9}
        got = W.find_images(self.course, "sandbox", "backfill", sources=lambda *a: {"urls": urls},
                            fetch=fetch, gate=gate)
        self.assertEqual(len(got["images"]), W.MAX_IMAGES)
        self.assertEqual(len(gated), W.MAX_CANDIDATES)
        self.assertGreater(len(fetched), W.MAX_CANDIDATES)
        self.assertLessEqual(len(fetched), 24)

    def test_same_bytes_are_evaluated_and_returned_once(self):
        gated = []
        got = W.find_images(self.course, "sandbox", "duplicates",
                            sources=lambda *a: {"urls": [f"https://bkimg.cdn.bcebos.com/{i}.png" for i in range(5)]},
                            fetch=lambda u: image(), gate=lambda *a: gated.append(a))
        self.assertEqual(len(gated), 1)
        self.assertEqual(len(got["images"]), 1)

    def test_legacy_empty_cache_is_retried(self):
        W.save_ledger(self.course, {"by_query": {W.query_key("test"): {"images": [], "at": "2026-01-01"}}, "by_sha1": {}})
        got = self.find()
        self.assertFalse(got.get("cached", False))
        self.assertTrue(got["images"])

    def test_negative_cache_never_claims_success_and_expires(self):
        calls = []
        def no_source(*a):
            calls.append(a)
            return {"urls": [], "errors": {"wikimedia": "offline"}}
        def run():
            return W.find_images(self.course, "sandbox", "nothing", sources=no_source)
        with patch.object(W.time, "time", return_value=1000):
            a, b = run(), run()
        self.assertFalse(a["ok"])
        self.assertFalse(b["ok"])
        self.assertTrue(b["cached"])
        self.assertEqual(b["errors"], a["errors"])
        self.assertEqual(len(calls), 1)
        with patch.object(W.time, "time", return_value=1000 + W.NEGATIVE_CACHE_SECONDS + 1):
            run()
        self.assertEqual(len(calls), 2)

    def test_success_cache_requires_local_file(self):
        a = self.find()
        it = a["images"][0]
        p = Path(W.web_dir(self.course)) / (it["sha1"] + it["ext"])
        p.unlink()
        b = self.find()
        self.assertFalse(b.get("cached", False))
        self.assertTrue(p.exists())

    def test_successful_cache_is_byte_idempotent(self):
        self.find()
        p = Path(W.ledger_path(self.course))
        before = p.read_bytes()
        self.assertTrue(self.find()["cached"])
        self.assertEqual(before, p.read_bytes())

    def test_all_downloads_failed_is_failure(self):
        got = W.find_images(self.course, "sandbox", "failed", sources=self.source,
                            fetch=lambda u: None, gate=lambda *a: None)
        self.assertFalse(got["ok"])
        self.assertTrue(got["dropped"])
        self.assertIn("search_links", got)

    def test_http_denial_does_not_switch_proxies(self):
        with patch.object(W, "proxy_of", return_value="http://127.0.0.1:7897"), \
             patch.object(W, "_open", side_effect=urllib.error.HTTPError("https://upload.wikimedia.org/x", 429, "slow down", {}, None)) as direct, \
             patch.object(W, "_open_via", side_effect=AssertionError("must not bypass")) as proxy:
            self.assertIsNone(W.download("https://upload.wikimedia.org/x"))
        self.assertEqual(direct.call_count, 1)
        proxy.assert_not_called()

    def test_rate_limit_honors_retry_after_on_first_failure(self):
        err = urllib.error.HTTPError("https://commons.wikimedia.org/w/api.php", 429,
                                     "limited", {"Retry-After": "1200"}, None)
        with patch.object(W, "wikimedia_api_urls", side_effect=err) as wiki, \
             patch.object(W, "openverse_urls", return_value=[]), \
             patch.object(W, "epmc_figure_urls", return_value=[]), \
             patch.object(W.time, "time", return_value=1000):
            got = W.collect_candidates("cell membrane diagram")
            W.collect_candidates("cell membrane diagram")
        self.assertEqual(wiki.call_count, 1)
        self.assertEqual(got["queries_by"]["wikimedia"], ["cell membrane diagram"])
        self.assertEqual(W._SRC_DOWN["wikimedia"], 2200)

    def test_false_image_content_type_is_rejected(self):
        with patch.object(W, "_try_get", return_value=("direct", {"raw": b"<html>captcha</html>", "mime": "image/png"})):
            self.assertIsNone(W.download("https://bkimg.cdn.bcebos.com/a.png"))

    def test_non_http_url_is_not_licensed_media(self):
        self.assertFalse(W.item_allowed({"url": "file://example.com/a.png", "license": "cc0"}))
        self.assertFalse(W.item_allowed({"url": "http://127.0.0.1/a.png", "license": "cc0"}))

    def test_manual_links_include_domestic_and_escape_query(self):
        links = W.manual_search_links("细胞膜 & 磷脂")
        self.assertTrue(any("image.baidu.com" in x["url"] for x in links))
        self.assertTrue(any("pic.sogou.com" in x["url"] for x in links))
        self.assertTrue(all(x["url"].startswith("https://") for x in links))
        self.assertTrue(all(" " not in x["url"] for x in links))

    def test_partial_source_results_survive_a_later_timeout(self):
        def wiki(q, **kw):
            if q == "cell membrane detailed model diagram":
                return [{"url": "https://upload.wikimedia.org/cell.png"}]
            raise TimeoutError("later request failed")
        with patch.object(W, "wikimedia_api_urls", side_effect=wiki), \
             patch.object(W, "openverse_urls", return_value=[]), \
             patch.object(W, "epmc_figure_urls", return_value=[]):
            got = W.collect_candidates("cell membrane detailed model diagram")
        self.assertEqual(len(got["items"]), 1)
        self.assertIn("wikimedia", got["errors"])

    def test_short_query_keeps_diagram_intent_before_broadening(self):
        calls = []
        def wiki(q, **kw):
            calls.append(q)
            if q == "Venturi tube diagram":
                return [{"url": "https://upload.wikimedia.org/tube.png"}]
            return []
        with patch.object(W, "wikimedia_api_urls", side_effect=wiki), \
             patch.object(W, "openverse_urls", return_value=[]), \
             patch.object(W, "epmc_figure_urls", return_value=[]):
            got = W.collect_candidates("Venturi tube vertical pressure height diagram")
        self.assertEqual(calls[1:], ["Venturi tube diagram", "Venturi tube"])
        self.assertTrue(got["items"])

    def test_handler_retry_preserves_context_and_does_not_rephrase(self):
        import serve
        handler = object.__new__(serve.Handler)
        handler.path, handler.course, handler.library_root = "/api/find-image", "sandbox", self.tmp.name
        handler.headers = {}
        payload = {"course": "sandbox", "lesson": "sandbox:lecture:lecture:survey", "page": 3,
                   "tid": "original-thread", "query": "Venturi tube", "concept": "为什么", "force": True,"manual":True}
        serve.study.append_ladder(self.course,payload['lesson'],3,'为什么','速度差来自截面变化',tid='original-thread')
        handler._body = lambda: payload
        handler._json = lambda data, *a: data
        result = {"ok": True, "query": "Venturi tube", "images": [{"sha1": "abc", "ext": ".png"}]}
        with patch.object(serve, "page_image", return_value="page.png"), \
             patch.object(W, "query_from_image", side_effect=AssertionError("retry must not call vision")), \
             patch.object(W, "find_images", return_value=result) as find, \
             patch.object(serve.illustrations,'find_for_answer',side_effect=lambda *a,**kw:kw['finder'](*a[:3],concept=a[3],force=kw['force'])), \
             patch.object(serve.study, "append_images") as append:
            got = handler.do_POST()
        self.assertTrue(got["ok"])
        self.assertEqual({k:v for k,v in find.call_args.kwargs.items() if k!='gate'}, {"concept": "为什么", "force": True,'limit':1})
        self.assertEqual(find.call_args.args, (self.course, "sandbox", "Venturi tube"))
        self.assertEqual(append.call_args.args[1:4], (payload["lesson"], 3, "original-thread"))


if __name__ == "__main__":
    unittest.main()
