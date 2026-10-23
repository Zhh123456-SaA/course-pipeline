"""专题导师真实持久化与HTTP；只用假模型和临时库。"""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import subprocess
import shutil
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / x) for x in ("src", "vendor")]
import generate
import kcs
import study
import topic
import topic_tutor as tutor
import topic_tutor_ui as view
import serve
import conversations
from _teaching_fixture import teaching


ANSWER = {"answer": "先看图的图注。\n\n这里的箭头表示观察顺序；顺序本身不能证明因果。", "followup": "怎样比较两个条件？", "target": "观察顺序与因果"}
QUESTION = {"question": "先后出现的两次变化能证明因果吗？说明还缺什么。", "target": "观察顺序与因果", "expected": "PRIVATE_EXPECTED_REFERENCE：须检查混杂条件与额外证据。"}
FEEDBACK = {"verdict": "needs_work", "reason": "首次回答说不会，没有给出区分的依据。", "explanation": "出现的先后顺序只是记录。\n\n还需要比较条件与其他证据，不能直接据此断言因果。", "next_focus": "换一个情境区分观察顺序和因果"}


class TutorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = self.tmp.name
        self.root = str(Path(self.lib) / "比较入门")
        self.lesson = "比较入门:W1:W1:topic"
        self.n = 0
        self.calls = []
        self.reply = ANSWER
        units = [{"label": "学习比较", "goal": "比较两种条件", "points": [{"t": "先看条件"}], "teaching": teaching()}
                 for _ in range(2)]
        chapters, _ = generate.normalize_outline({"units": units}, {}, require_teaching=True)
        kcs.save_kcs(self.root, {"generated": True, "chapters": chapters})
        self.before = Path(self.root, ".ledger", "kcs.json").read_bytes()

    def tearDown(self):
        self.tmp.cleanup()

    def fake(self, system, user, **kwargs):
        self.calls.append((system, user))
        return json.dumps(self.reply, ensure_ascii=False), {}

    def payload(self, action="ask", text="箭头表示因果吗？", **kw):
        self.n += 1
        return dict(course="比较入门", unit="W1", section="s1", action=action,
                    text=text, request_id=f"r{self.n}", **kw)

    def send(self, action="ask", text="箭头表示因果吗？", **kw):
        return tutor.respond(self.lib, self.payload(action, text, **kw), chat=self.fake)

    def start_review(self):
        self.reply = QUESTION
        return self.send("review", "")["state"]["reviews"][-1]

    def test_answer_first_context_and_isolation(self):
        result = self.send(selection="图注中的观察顺序")
        self.assertIn("先看图", result["state"]["turns"][0]["a"])
        self.assertFalse(result["state"]["reviews"])
        prompt = self.calls[0][1]
        self.assertIn("示意图语义", prompt)
        self.assertIn("图注中的观察顺序", prompt)
        self.assertIn("先看情境", prompt)
        self.assertNotIn("最后换条件", prompt)
        self.assertIn("先回答", prompt)
        self.assertIn("最多追问一个", self.calls[0][0])
        self.assertEqual(self.before, Path(self.root, ".ledger", "kcs.json").read_bytes())
        self.assertFalse(tutor.initial(self.lib, "比较入门", "W2")["state"]["turns"])
        self.assertTrue(study.threads_of(self.root, self.lesson))
        self.assertNotIn("answers", study.load_study(self.root)["lessons"][self.lesson])

    def test_review_resume_first_answer_and_variant(self):
        self.send()
        r = self.start_review()
        self.assertNotIn("expected", r)
        self.assertIn("箭头表示因果吗", r["focus"])
        before_calls = len(self.calls)
        self.assertTrue(self.send("review", "")["resumed"])
        self.assertEqual(before_calls, len(self.calls))
        self.assertEqual(r["question"], tutor.initial(self.lib, "比较入门", "W1")["state"]["reviews"][0]["question"])
        self.reply = FEEDBACK
        self.send("attempt", "不会", review_id=r["id"])
        initial = tutor.initial(self.lib, "比较入门", "W1")
        attempt = initial["state"]["reviews"][0]["attempts"][0]
        self.assertEqual(attempt["answer"], "不会")
        self.assertEqual(attempt["verdict"], "needs_work")
        with self.assertRaises(ValueError):
            self.send("attempt", "想覆盖首次回答", review_id=r["id"])
        self.reply = dict(QUESTION, question="换成另一个观察，先发生一定导致后发生吗？")
        self.send("review", "")
        self.assertIn("换一个情境区分", self.calls[-1][1])
        reviews = tutor.initial(self.lib, "比较入门", "W1")["state"]["reviews"]
        self.assertEqual(reviews[0]["attempts"][0]["answer"], "不会")
        self.assertEqual(len(reviews), 2)

    def test_idempotent_retry_and_conflict(self):
        p = self.payload()
        tutor.respond(self.lib, p, chat=self.fake)
        path = Path(self.root, ".ledger", "study.json")
        before = path.read_bytes()
        self.assertTrue(tutor.respond(self.lib, p, chat=self.fake)["replayed"])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(path.read_bytes(), before)
        with self.assertRaises(ValueError):
            tutor.respond(self.lib, dict(p, text="不同内容"), chat=self.fake)

    def test_duplicate_question_rejected(self):
        r = self.start_review()
        self.reply = FEEDBACK
        self.send("attempt", "不会", review_id=r["id"])
        before = Path(self.root, ".ledger", "study.json").read_bytes()
        self.reply = QUESTION
        with self.assertRaisesRegex(ValueError, "重复"):
            self.send("review", "")
        self.assertEqual(before, Path(self.root, ".ledger", "study.json").read_bytes())

    def test_failed_feedback_not_recorded(self):
        r = self.start_review()
        path = Path(self.root, ".ledger", "study.json")
        before = path.read_bytes()
        self.reply = dict(FEEDBACK, verdict="mastered")
        with self.assertRaises(ValueError):
            self.send("attempt", "我的首次尝试", review_id=r["id"])
        pending = tutor.initial(self.lib, "比较入门", "W1")["state"]["reviews"][0]
        self.assertEqual(pending["first_answer"], "我的首次尝试")
        self.assertFalse(pending["attempts"])
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "首次回答已保存"):
            self.send("attempt", "修改首次回答", review_id=r["id"])
        self.assertEqual(before, path.read_bytes())
        self.reply = {"answer": "不是反馈"}
        with self.assertRaises(ValueError):
            self.send("attempt", "我的首次尝试", review_id=r["id"])
        self.assertEqual(before, path.read_bytes())
        with self.assertRaises(ValueError):
            tutor.respond(self.lib, self.payload(), chat=lambda *a, **k: ("bad json", {}))
        self.assertEqual(before, path.read_bytes())

    def test_other_writes_during_model_call_preserved(self):
        def during(system, user, **kw):
            study.save_answer(self.root, self.lesson, "design", "这是用户同期保存的独立作答，不得覆盖。")
            return self.fake(system, user, **kw)
        tutor.respond(self.lib, self.payload(), chat=during)
        self.assertIn("同期保存", study.answers_of(self.root, self.lesson)["design"])

    def test_scope_and_engine_errors(self):
        for changes in ({"course": "../escape"}, {"unit": "unknown"}, {"section": "s999"}, {"request_id": "../"}):
            with self.assertRaises(ValueError):
                tutor.respond(self.lib, dict(self.payload(), **changes), chat=self.fake)
        with patch.object(tutor.engine, "available", return_value=(False, "test-unavailable")):
            self.assertFalse(tutor.respond(self.lib, self.payload())["ok"])
        with self.assertRaises(ValueError):
            tutor.respond(self.lib, self.payload(), chat=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("fail")))
        self.assertFalse(Path(self.root, ".ledger", "study.json").exists())

    def test_shared_history_link_and_deletion(self):
        self.send()
        rows = conversations.collect(self.lib, course="比较入门")
        self.assertIn('/_t/', rows[0]["url"])
        self.assertIn('thread=tutor-W1-s1', rows[0]["url"])
        raw = study.load_study(self.root)["lessons"][self.lesson]
        self.assertNotIn("turns", raw["tutor"])
        self.assertEqual(study.delete_thread(self.root, self.lesson, "tutor-W1-s1"), 1)
        self.assertFalse(tutor.initial(self.lib, "比较入门", "W1")["state"]["turns"])

    def test_render_safe_and_generic(self):
        self.start_review()
        page = topic.render_unit(self.lib, "比较入门", "W1", engine_ok=False)
        self.assertIn('class="topic-layout"', page)
        self.assertIn('id="tutor-panel"', page)
        self.assertIn('独立练习', page)
        self.assertNotIn('id="tb-components"', page)
        self.assertNotIn('id="recon"', page)
        self.assertNotIn('PRIVATE_EXPECTED_REFERENCE', page)
        self.assertNotIn('innerHTML', view.JS)
        self.assertIn('data-math-text', view.HTML)
        self.reply = dict(ANSWER, answer='</script><img src=x onerror=alert(1)>')
        self.send()
        page = topic.render_unit(self.lib, "比较入门", "W1", engine_ok=False)
        self.assertNotIn('</script><img src=x', page)

    def test_http_route_and_origin(self):
        server = serve.make_server(self.lib, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/api/topic-tutor"
        try:
            with patch.object(tutor.engine, "available", return_value=(True, "fake")), patch.object(tutor.engine, "chat", self.fake):
                req = urllib.request.Request(url, json.dumps(self.payload()).encode(), {"Content-Type": "application/json"})
                with urllib.request.urlopen(req) as response:
                    self.assertTrue(json.load(response)["ok"])
                req = urllib.request.Request(url, json.dumps(self.payload()).encode(), {"Content-Type": "application/json", "Origin": "https://example.invalid"})
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(req)
                self.assertEqual(error.exception.code, 403)
                self.assertEqual(len(self.calls), 1)
        finally:
            server.shutdown()
            server.server_close()

    def test_actual_sidebar_script(self):
        node = shutil.which("node")
        self.assertTrue(node)
        path = Path(self.lib, "sidebar.json")
        path.write_text(json.dumps({"js": view.JS, "html": view.HTML,
                                   "data": tutor.initial(self.lib, "比较入门", "W1")}, ensure_ascii=False), encoding="utf-8")
        subprocess.run([node, str(Path(__file__).with_name("topic_tutor_harness.cjs")), str(path)],
                       check=True, capture_output=True, text=True, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
