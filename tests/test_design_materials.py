"""A real book, subtitle and video pass through the same import as the wizard."""
from __future__ import annotations

from io import BytesIO
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJECT / "src"), str(PROJECT / "vendor")]
import design
import design_materials as materials
from design_subtitles import parse_cues
import coursepack as cp
import coursepack_ui
import serve
import threading
import workbench
from urllib.parse import urlencode

ANSWERS = {"subject": "生物", "course": "细胞观察", "goal": "用图像证据区分细胞结构", "audience": "大一"}
VTT = "WEBVTT\n\nNOTE source\nskip\n\none\n00:02.100 --> 00:06.500 align:start\n<v 讲师>观察 <b>叶绿体</b> &amp; 细胞壁。\n"


def example_pack():
    question = {"id": "U1-Q1", "type": "single_choice", "stem": "训练后损失如何变化？",
                "options": [{"key": "A", "text": "下降"}, {"key": "B", "text": "上升"}],
                "answer": ["A"], "explanation": "比较学习前后的均方误差。", "source_ids": ["S1"]}
    code = ("import torch\ntorch.manual_seed(3)\nx = torch.tensor([[1.], [2.]])\n"
            "y = 2 * x\nnet = torch.nn.Sequential(torch.nn.Linear(1, 4), torch.nn.ReLU(), torch.nn.Linear(4, 1))\n"
            "opt = torch.optim.Adam(net.parameters(), lr=.03)\ncriterion = torch.nn.MSELoss()\n"
            "before = criterion(net(x), y).item()\nfor _ in range(100):\n"
            "    opt.zero_grad()\n    loss = criterion(net(x), y)\n    loss.backward()\n    opt.step()\n"
            "after = criterion(net(x), y).item()\nassert after < before\nprint('Loss decreased', round(before, 4), round(after, 4))")
    return {"format": "coursepack", "version": 1,
            "course": {"title": "第一次训练神经网络", "subject": "计算机",
                       "description": "观察一个两层网络怎样从两组数中学习。", "coverage": "课程材料中的训练和验证部分。"},
            "sources": [{"id": "S1", "url": "https://docs.pytorch.org/tutorials/beginner/basics/quickstart_tutorial.html",
                         "title": "PyTorch Quickstart"}], "path": {"sequence": ["U1"]},
            "diagnostic": {"items": [dict(question, id="D1")]},
            "units": [{"id": "U1", "title": "从两个样本开始训练", "source_ids": ["S1"], "source_refs": [],
                       "blocks": [{"type": "prose", "markdown": "先预测损失变化，再运行一遍训练。"},
                                  {"type": "lab", "title": "比较训练前后", "steps": ["记录初始损失", "训练后比较数值"],
                                   "expected": "损失下降", "environment": "pytorch-cpu", "check_ids": ["U1-Q1"]},
                                  {"type": "code", "language": "python", "code": code,
                                   "expected_output": "Loss decreased", "debug_task": "将学习率设为零，再观察损失。"}],
                       "practice": {"basic": [question], "apply": [], "challenge": []}}]}


class MaterialTest(unittest.TestCase):
    def setUp(self):
        scratch = PROJECT / ".debug" / "design-tests"
        scratch.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.lib = Path(tmp.name)
        env = patch.dict(os.environ, {"COURSE_LIB": tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def upload(self, name, data):
        return materials.upload(self.lib, name, BytesIO(data), len(data))

    def test_subtitle_and_book(self):
        self.assertEqual(parse_cues(VTT), [{"start": 2.1, "end": 6.5, "text": "观察 叶绿体 & 细胞壁。"}])
        cue = parse_cues("1\r\n00:00:01,200 --> 00:00:03,900\r\nx < y\r\n")[0]
        self.assertEqual((cue["start"], cue["end"], cue["text"]), (1.2, 3.9, "x < y"))
        with self.assertRaises(ValueError):
            parse_cues("1\n00:02.000 --> 00:01.000\n倒序")
        raw = "# 第1章 细胞组成\n细胞器 {{保留材料原文}}。\n# 第2章 显微图像\n动植物细胞比较。".encode()
        book = self.upload("细胞.md", raw)
        subs = self.upload("第2讲.vtt", VTT.encode())
        self.assertEqual(book, self.upload("细胞.md", raw))
        ids = [book["id"], subs["id"]]
        md = design.render_markdown(str(self.lib), ANSWERS, materials=ids)
        self.assertEqual(md, design.render_markdown(str(self.lib), ANSWERS, materials=ids))
        for word in ("gpt-6-astra", "第1章", "第2讲", "2.1", "叶绿体", "{{保留材料原文}}", "source_refs", "notebook", "check_ids"):
            self.assertIn(word, md)
        self.assertEqual(materials.original(self.lib, book["id"]).read_bytes(), raw)

    def test_scanned_pdf(self):
        from PIL import Image
        out = BytesIO()
        Image.new("RGB", (400, 500), "skyblue").save(out, "PDF")
        item = self.upload("扫描教材.pdf", out.getvalue())
        row = materials.record(self.lib, item["id"])
        self.assertEqual(row["pages"], 1)
        self.assertIn("扫描", item["detail"])
        self.assertTrue((materials.original(self.lib, item["id"]).parent / row["frames"][0]["file"]).is_file())

    def test_invalid_uploads_and_link(self):
        for name, data in [("../outside.pdf", b"x"), ("bad.srt", b"notes"),
                           ("bad.pdf", b"wrong"), ("run.exe", b"x")]:
            with self.assertRaises(ValueError):
                self.upload(name, data)
        with self.assertRaises(ValueError):
            materials.upload(self.lib, "partial.txt", BytesIO(b"x"), 5)
        with self.assertRaises(ValueError):
            design.render_markdown(str(self.lib), ANSWERS, materials=["f" * 64])
        link = materials.add_link(self.lib, "https://example.org/playlist?list=10")
        self.assertIn("待", link["detail"])
        with self.assertRaises(ValueError):
            materials.add_link(self.lib, "file:///private")

    def test_video_and_frames(self):
        ffmpeg = materials._binary("ffmpeg")
        if not ffmpeg or not materials._binary("ffprobe"):
            self.skipTest("需要 ffmpeg 和 ffprobe")
        path = self.lib / "test.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=blue:s=96x64:d=2",
                        "-c:v", "mpeg4", str(path)], check=True)
        item = self.upload("第2讲.mp4", path.read_bytes())
        row = materials.record(self.lib, item["id"])
        self.assertAlmostEqual(row["duration"], 2, places=1)
        self.assertEqual(len(row["frames"]), 3)
        sub = self.upload("第2讲.vtt", VTT.encode())
        note = json.loads(materials.brief(self.lib, [item["id"], sub["id"]]))
        self.assertEqual(note[1]["video_id"], item["id"])
        self.assertIn("口述", item["detail"])
        server = serve.make_server(str(self.lib), port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            connection.request("GET", "/_design/material?" + urlencode({"id":item["id"]}),
                               headers={"Range":"bytes=0-31"})
            response = connection.getresponse()
            self.assertEqual(response.status, 206)
            self.assertEqual(response.read(), path.read_bytes()[:32])
        finally:
            connection.close()
            server.shutdown()
            server.server_close()
            thread.join()

    def test_preview_confirm_grade_and_edit(self):
        p = example_pack()
        src = self.upload("原始教材.md", "# 学习操作\n梯度更新".encode())
        u = p["units"][0]
        u["source_refs"] = [dict(material_id=src["id"], label="训练操作", line=2)]
        raw = json.dumps(p).encode()
        title = p["course"]["title"]
        self.assertEqual(cp.accept(self.lib, raw)["questions"], 2)
        self.assertFalse((self.lib / title).exists())
        cp.accept(self.lib, raw, confirm=True)
        self.assertTrue(cp.accept(self.lib, raw, confirm=True)["duplicate"])
        p["course"]["coverage"] = "另一本教材"
        with self.assertRaisesRegex(ValueError, "同名"):
            cp.accept(self.lib, json.dumps(p).encode(), confirm=True)
        for choice, expect in (("B", False), ("A", True)):
            self.assertEqual(cp.answer(self.lib, {"course":title, "unit":"U1", "qid":"U1-Q1", "reply":[choice]})["correct"], expect)
        page = coursepack_ui.render(self.lib, title, "U1")
        self.assertIn("答对了", page)
        self.assertIn("训练操作 · 第 2 行", page)
        before = cp.notebook(self.lib, title, "U1")
        self.assertEqual(cp.notebook(self.lib, title, "U1"), before)
        self.assertTrue(any(c["cell_type"] == "code" for c in json.loads(before)["cells"]))
        file = Path(cp.save_notebook(self.lib, title, "U1")["path"])
        file.write_bytes(b"student changes")
        self.assertTrue(cp.save_notebook(self.lib, title, "U1")["existing"])
        self.assertEqual(file.read_bytes(), b"student changes")
        shelf = workbench.scan(str(self.lib))
        self.assertIn(cp.url(title), workbench.render_courses(shelf, query=title))
        self.assertIn(cp.url(title), workbench.render_home(workbench.home_data(str(self.lib))))
        u["source_refs"][0]["line"] = 40
        with self.assertRaisesRegex(ValueError, "行号"):
            cp.accept(self.lib, json.dumps(p).encode())

    def test_pack_validation(self):
        p = example_pack()
        p["units"][0]["blocks"][1]["check_ids"] = ["missing"]
        with self.assertRaisesRegex(ValueError, "小测"):
            cp.parse(self.lib, json.dumps(p).encode())
        p = example_pack()
        p["sources"][0]["url"] = "javascript:alert(1)"
        with self.assertRaises(ValueError):
            cp.accept(self.lib, json.dumps(p).encode(), confirm=True)
        self.assertFalse((self.lib / p["course"]["title"]).exists())
        q = {"type":"short_answer", "reference_answer":"观察变化", "rubric":["比较"], "explanation":"同条件"}
        self.assertIsNone(cp.grade(q, ["我做了比较"])["correct"])
        self.assertTrue(cp.grade({"type":"fill_blank", "answer":["CPU"], "explanation":"设备"}, ["cpu"])["correct"])

    @unittest.skipUnless(os.environ.get("COURSE_LAB_ACCEPTANCE"), "设置 COURSE_LAB_ACCEPTANCE 后运行真实教学内核")
    def test_generated_notebook_in_jupyter(self):
        pack = example_pack()
        cp.accept(self.lib, json.dumps(pack).encode(), confirm=True)
        result = cp.save_notebook(self.lib, pack["course"]["title"], "U1")
        env_python = PROJECT / ".lab-env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        script = ("import nbformat,sys\nfrom nbclient import NotebookClient\n"
                  "nb = nbformat.read(sys.argv[1], as_version=4)\nnbformat.validate(nb)\n"
                  "NotebookClient(nb, timeout=80, kernel_name='python3').execute()\n"
                  "outputs=[o.get('text','') for c in nb.cells if c.cell_type=='code' for o in c.outputs]\n"
                  "assert any('Loss decreased' in out for out in outputs), outputs\nprint(''.join(outputs))")
        env = dict(os.environ, JUPYTER_RUNTIME_DIR=str(self.lib / "jupyter-runtime"),
                   IPYTHONDIR=str(self.lib / "ipython"))
        result = subprocess.run([str(env_python), "-c", script, result["path"]], cwd=self.lib,
                                env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=110)
        self.assertEqual(result.returncode, 0, result.stderr[-2500:])
        print(result.stdout.strip())

    @unittest.skipUnless(os.environ.get("PLAYWRIGHT_NODE_MODULES"), "设置 Playwright 路径后运行浏览器验收")
    def test_browser(self):
        server = serve.make_server(str(self.lib), port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        pack = self.lib / "fixture.json"
        pack.write_text(json.dumps(example_pack(), ensure_ascii=False), encoding="utf-8")
        with patch("ui.engine_state", return_value=(True, "test")):
            thread.start()
            try:
                subprocess.run(["node", str(PROJECT / "tests/test_design_wizard.mjs"),
                                f"http://127.0.0.1:{server.server_port}", str(pack)], check=True, timeout=100)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
