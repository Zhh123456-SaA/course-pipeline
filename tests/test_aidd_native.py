"""Exercise the native AIDD routes against a fresh library and a real Python child."""
from email.message import Message
import base64
import html
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / "src"), str(PROJ / "vendor"), str(PROJ)]
import aidd_catalog as curriculum
import aidd_data as data
import aidd_lab as lab
import aidd_web as web
import coursepack
import mistakes
import serve
import workbench

SAMPLE = 'name,smiles,logS\r\n"one, two", CC ,-2\r\nnext,CC,-3\r\nq,CO,-1\r\nq,CO,-1\r\n"two\nlines",CN,?\r\nlast,,\r\n'.encode()


class Route(serve.Handler):
    def __init__(self, library, method, path, payload=None, origin="http://127.0.0.1:8021", token=None):
        self.library_root = library
        self.path = path
        self.client_address = ("127.0.0.1", 12345)
        self.server = SimpleNamespace(server_address=("127.0.0.1", 8021))
        self.headers = Message()
        self.headers["Host"] = "127.0.0.1:8021"
        self.headers["Origin"] = origin
        self.headers["Content-Type"] = "application/json"
        self.headers["X-AIDD-Session"] = token if token is not None else web.SESSION
        body = json.dumps(payload or {}).encode()
        self.headers["Content-Length"] = str(len(body))
        self.rfile = io.BytesIO(body)
        self.command = method
        (self.do_POST if method=="POST" else self.do_GET)()

    def _send(self, code, body, ctype, **kwargs):
        self.code, self.content, self.mime = code, body, ctype

    def result(self):
        return json.loads(self.content)


class AiddTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = tmp.name
        env = patch.dict(os.environ, COURSE_LIB=self.lib)
        env.start()
        self.addCleanup(env.stop)
        curriculum.install(self.lib)
        self.title = curriculum.titles()[3]
        self.unit = {"course":self.title, "unit":"U2"}

    def post(self, endpoint, **fields):
        res = Route(self.lib,"POST","/api/aidd/"+endpoint,dict(self.unit,**fields))
        self.assertEqual(res.code,200,res.content.decode())
        self.assertTrue(res.result()["ok"])
        return res.result()

    def test_hub_pack_materials_and_guard(self):
        self.assertIn('/_aidd', workbench.render_home({"courses":[], "topics":[], "shelves":[]}, engine_ok=False))
        hub = Route(self.lib,"GET","/_aidd")
        self.assertIn("开始 ESOL 全表审计",hub.content.decode())
        self.assertEqual(len(curriculum.titles()),7)
        for title in curriculum.titles():
            p = Path(self.lib, title, ".ledger","coursepack.json")
            before = p.read_bytes()
            pack = coursepack.load(self.lib,title)
            self.assertEqual(len(pack["units"]),3)
            for u in pack["units"]:
                res = Route(self.lib,"GET",coursepack.url(title,u["id"]))
                self.assertEqual(res.code,200)
                for control in ('id="aidd-study"', 'id="aidd-lab"', 'data-pick', 'id="aid-cards"', 'id="q-'):
                    self.assertIn(control,res.content.decode())
            curriculum.install(self.lib)
            self.assertEqual(before,p.read_bytes())
        self.assertEqual(Route(self.lib,"POST","/api/aidd/run",{},origin="https://another.example").code,403)
        self.assertEqual(Route(self.lib,"POST","/api/aidd/run",{},token="wrong").code,403)
        self.assertEqual(Route(self.lib,"POST","/api/aidd/run",{},origin="null").code,403)
        self.assertEqual(Route(self.lib,"GET","/_aidd/assets/workbench.js").code,200)

    def test_real_audit_evidence_and_model_handoff(self):
        key=self.post("upload",bytes=base64.b64encode(SAMPLE).decode(),name="sample.csv")["key"]
        self.assertEqual(key, data.digest(SAMPLE))
        params={"input":key,"columns":{"identity":"smiles","target":"logS"},"mode":"audit","request":"audit-first"}
        r=self.post("run",**params)
        metrics=r["run"]["report"]
        self.assertEqual([metrics[k] for k in ("row_count","column_count","missing_cells","exact_duplicate_excess",
                                               "distinct_ids","duplicate_groups","discordant_groups")],[6,3,2,1,3,2,1])
        self.assertEqual(metrics["groups"][0]["rows"],[2,3])
        self.assertEqual(metrics["invalid_rows"],[6])
        rows=self.post("rows",input=key,rows=[2,3])["rows"]
        self.assertEqual(rows[0]["fields"][0],"one, two")
        self.assertEqual([row["fields"][-1] for row in rows],["-2","-3"])
        before=Path(data.book(self.lib)).read_bytes()
        self.assertEqual(self.post("run",**params),r)
        self.assertEqual(before,Path(data.book(self.lib)).read_bytes())
        next_course={"course":curriculum.titles()[4],"unit":"U3"}
        self.assertEqual(self.post("state",**next_course)["handoff"]["input"],key)
        self.assertEqual(self.post("state",**next_course)["resume_input"],key)
        self.assertIn("use_full_data = True",self.post("state",**next_course)["code"])
        self.assertEqual(self.post("history",id=r["id"],**next_course)["run"]["code"],lab.script_text())
        self.assertEqual(data.snapshot_path(self.lib,key).read_bytes(),SAMPLE)
        other = data.remember(self.lib, b"name,smiles,logS\na,CO,-1\n", "second.csv")
        self.post("run", request="manual-second", mode="manual", input=other, code="print(42)")
        self.assertEqual(self.post("state")["resume_input"], other)
        self.assertEqual(self.post("state", **next_course)["resume_input"], key)

    def test_ai_plan_runs_real_audit_and_failure_does_not_replace_it(self):
        import engine
        key=data.remember(self.lib,SAMPLE,"test.csv")
        fields=dict(mode="ai-audit",input=key,columns={"identity":"name","target":"logS"},goal="按结构复核")
        with patch.object(engine,"chat_json",return_value=({"identity":"smiles","target":"logS","reason":"按结构文本复核"} ,{})) as chat:
            r=self.post("run",request="ai-test-0001",**fields)
            self.post("run",request="ai-test-0001",**fields)
            self.assertEqual(chat.call_count,1)
            self.assertIn("按结构",r["run"]["reason"])
            self.assertEqual(r["run"]["report"]["discordant_groups"],1)
        with patch.object(engine,"chat_json",return_value=({"identity":"absent","target":"logS","reason":"bad"},{})):
            bad=Route(self.lib,"POST","/api/aidd/run",dict(self.unit,request="ai-test-0002",**fields))
            self.assertEqual(bad.code,400)
        self.assertEqual(self.post("state")["handoff"]["id"],"ai-test-0001")

    def test_editing_stdout_error_artifact_and_conflict(self):
        code=('from pathlib import Path\nimport tempfile\nprint("真运行", 7*6)\n'
              'print("temp in experiment", Path(tempfile.gettempdir()) == Path.cwd())\n'
              'Path("result.csv").write_text("n\\n42\\n")')
        rev=self.post("state")["revision"]
        saved=self.post("draft",code=code,revision=rev)
        conflict=Route(self.lib,"POST","/api/aidd/draft",dict(self.unit,code="pass",revision=rev))
        self.assertEqual(conflict.code,400)
        self.assertEqual(self.post("state")["revision"],saved["revision"])
        out=self.post("run",mode="manual",request="python-first",code=code)["run"]
        self.assertIn("42",out["output"])
        self.assertIn("temp in experiment True",out["output"])
        self.assertIn("result.csv",out["files"])
        self.assertEqual(list((data.root(self.lib) / ".work" / "aidd").iterdir()), [])
        failed=self.post("run",mode="manual",request="python-error",code='raise ValueError("lesson error")')["run"]
        self.assertNotEqual(failed["exit"],0)
        self.assertIn("lesson error",failed["output"])

    @unittest.skipUnless(os.environ.get("AIDD_TEST_ESOL"), "Set AIDD_TEST_ESOL to the public ESOL CSV snapshot")
    def test_public_esol_audit_and_model_use_the_same_rows(self):
        import csv
        snapshot = Path(os.environ["AIDD_TEST_ESOL"]).read_bytes()
        self.assertEqual(data.digest(snapshot), data.ESOL_SHA)
        source = data.full_table(self.lib)
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(snapshot)
        audit = self.post("run", request="public-esol-audit", mode="audit", input="esol",
                          columns={"identity": "smiles", "target": data.MEASURED})
        report = audit["run"]["report"]
        self.assertEqual((report["row_count"], report["duplicate_groups"], report["discordant_groups"]),
                         (1128, 5, 3))
        with source.open(encoding="utf-8-sig", newline="") as handle:
            original = list(csv.DictReader(handle))
        for group in report["groups"]:
            returned = self.post("rows", input=audit["run"]["input"], rows=group["rows"])
            for record in returned["rows"]:
                expected = original[record["number"] - 2]
                self.assertEqual(dict(zip(returned["headers"], record["fields"])), expected)
                self.assertEqual(expected["smiles"].strip(), group["identity"])
        target = {"course": curriculum.titles()[4], "unit": "U3"}
        panel = self.post("state", **target)
        model = self.post("run", **target, request="public-esol-model", mode="manual",
                          code=panel["code"], input=panel["handoff"]["input"])["run"]
        self.assertEqual(model["exit"], 0, model["output"])
        self.assertEqual(model["input"], audit["run"]["input"])
        split = next(line.split()[1:] for line in model["output"].splitlines()
                     if line.startswith("train/valid/test "))
        self.assertEqual(sum(map(int, split)), 1128)
        self.assertIn("test MAE", model["output"])

    def test_native_notes_tutor_mistakes_and_cards(self):
        import engine
        at=self.post("learning",page=2)
        self.post("note",page=2,title="实测",text="选实验列",revision=at["revision"])
        self.assertEqual(self.post("learning",page=2)["note"]["text"],"选实验列")
        fields=dict(page=2,thread="thread-001",request="question-001",question="这两个列有什么区别？",quote="实测")
        with patch.object(engine,"chat",return_value=("实验列记录测量，预测列记录计算结果。",{})) as model:
            self.post("ask",**fields);self.post("ask",**fields)
            self.assertEqual(model.call_count,1)
        self.assertEqual(len(self.post("learning",page=2)["threads"]),1)
        self.post("export",page=2,action="notes")
        self.assertIn("选实验列",Path(self.lib,self.title,"notes","_自主学习笔记.md").read_text(encoding="utf8"))
        unit=coursepack.unit_of(coursepack.load(self.lib,self.title),"U2")
        q=next(q for q in coursepack.questions(unit) if q["type"]=="single_choice")
        wrong=next(o["key"] for o in q["options"] if o["key"] not in q["answer"])
        res=Route(self.lib,"POST","/api/pack-answer",dict(self.unit,qid=q["id"],reply=[wrong]))
        self.assertFalse(res.result()["correct"])
        self.assertEqual(mistakes.list_of(str(Path(self.lib,self.title)))[0]["stem"],q["stem"])
        tsv=self.post("export",page=2,action="cards")["tsv"]
        self.assertIn(q["stem"],html.unescape(tsv))
        self.assertIn("回到课程原题",Route(self.lib,"GET","/_m/"+self.title).content.decode())


def browser_server():
    """Serve a disposable course library to the real browser on a private loopback port."""
    import engine
    import threading
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, COURSE_LIB=folder), \
         patch.object(engine, "chat_json", return_value=({"identity":"smiles","target":"logS","reason":"按身份文本复核"}, {})), \
         patch.object(engine, "chat", return_value=("此段测试回答已保存。", {})):
        with serve.make_server(folder, port=0) as server:
            def stop_on_close():
                sys.stdin.buffer.read()
                server.shutdown()
            threading.Thread(target=stop_on_close, daemon=True).start()
            print("http://127.0.0.1:" + str(server.server_port), flush=True)
            server.serve_forever()


if __name__=="__main__":
    if "--browser-server" in sys.argv:
        browser_server()
    else:
        unittest.main()
