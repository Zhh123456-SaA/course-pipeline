"""隔离课程与合成视频材料；所有模型请求均为可检查替身。"""
import copy
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
import urllib.error
import urllib.request
from unittest.mock import patch

PROJ = Path(os.environ.get('COURSE_PIPELINE_ROOT', Path(__file__).resolve().parents[1]))
FEATURE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(FEATURE / 'src'), str(PROJ / 'src'), str(PROJ / 'vendor')]
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import page_guide as G
import page_guide_ui as UI
import video_materials as M
import serve as V
import selfstudy as S
import engine
import billing
from ledger import atomic_write_json, load_json

GUIDE = {'goal': '看清图A的起点和终点',
         'prerequisites': [{'term': '受体', 'meaning': '接收外部刺激的参与者'}],
         'figures': [{'anchor': '图A左上角至膜下方', 'steps': ['先找外部信号', '再找图中的箭头']}],
         'mechanism': ['外部刺激与膜上的受体相联系', '沿箭头看后续变化'],
         'check': {'prompt': '指出图A箭头的起点和终点', 'reference': '先找图例，再按箭头说明'},
         'uncertainties': ['自动读图需要核对']}


class PageGuideTests(unittest.TestCase):
    def setUp(self):
        self.debug = (FEATURE / '.debug').resolve()
        self.debug.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=self.debug, ignore_cleanup_errors=True)
        self.base = Path(self.tmp.name)
        if self.debug not in self.base.resolve().parents:
            raise RuntimeError('test temporary path escaped project debug directory')
        self.lib = str(self.base / 'library')
        self.root = Path(self.lib) / 'biology'
        self.workbench = self.base / 'video-workbench'
        (self.workbench / 'data' / 'jobs').mkdir(parents=True)
        (self.workbench / 'worker.py').write_text('# synthetic fixture', encoding='utf-8')
        self.manifest = {}
        for stem, text in [('membrane', 'Figure A PI3 kinase; Figure B phospholipase C'), ('other', 'PRIVATE OTHER COURSEWARE')]:
            (self.root / 'assets' / stem).mkdir(parents=True)
            from PIL import Image
            Image.new('RGB', (120, 80), 'white' if stem == 'membrane' else 'blue').save(self.root / 'assets' / stem / 'p001.png')
            self.manifest[stem] = {'slug': stem, 'file': stem + '.pptx', 'sha256': hashlib.sha256(text.encode()).hexdigest()}
            atomic_write_json(str(self.root / '.ledger' / 'pages' / (stem + '.json')),
                              {'pages': [{'no': 1, 'text': text, 'image': 'p001.png'}]})
        atomic_write_json(str(self.root / '.ledger' / 'source.json'), {'sources': self.manifest})
        # 这一组测原 API 通道的两步流程；codex 通道另测，不看图也能跑。
        self.ctx = {'course': 'biology', 'lesson': 'biology:membrane:membrane:survey', 'page': 1,
                    'channel': 'api'}
        self.calls = []
        self.parse = patch('engine.parse_json', side_effect=json.loads); self.parse.start()
        # Tests must fail rather than contact any paid model by accident.
        self.no_chat = patch('engine.chat', side_effect=AssertionError('unexpected paid model request')); self.no_chat.start()
        self.no_vision = patch('serve.read_region', side_effect=AssertionError('unexpected paid vision request')); self.no_vision.start()
        self.no_subscription = patch('codex_cli._execute', side_effect=AssertionError('real subscription forbidden')); self.no_subscription.start()

    def tearDown(self):
        self.no_subscription.stop(); self.no_vision.stop(); self.no_chat.stop(); self.parse.stop(); self.tmp.cleanup()

    def reader(self, *args, **kwargs):
        self.calls.append(('vision', args, kwargs))
        return {'ok': True, 'transcript': 'Figure A PI3 kinase', 'explanation': '图A和图B分别有不同标记'}

    def chat(self, system, prompt, **kwargs):
        self.calls.append(('chat', system, prompt))
        return json.dumps(GUIDE, ensure_ascii=False), {'model': 'fixture-no-network'}

    def generate(self, **kw):
        return G.generate(self.lib, self.ctx, reader=self.reader, chat=self.chat, **kw)

    def video(self, *, timed=True):
        M.configure(self.lib, {'workbench': str(self.workbench)})
        self.jid, uid = 'a' * 32, 'b' * 32
        job = self.workbench / 'data' / 'jobs' / self.jid
        upload = self.workbench / 'data' / 'uploads'
        job.mkdir(); upload.mkdir()
        (upload / 'lecture.mp4').write_bytes(b'0000ftyp' + b'video-fixture' * 30)
        atomic_write_json(str(upload / (uid + '.json')), {'kind': 'video', 'stored': 'lecture.mp4', 'owner': None})
        atomic_write_json(str(job / 'job.json'), {'title': 'Synthetic produced explanation', 'owner': None,
                                                'request': {'video': uid}, 'source_ready': True})
        segments = [{'start': 10, 'end': 20, 'text': 'VIDEO-SOURCE-ONE'},
                    {'start': 20, 'end': 30, 'text': 'VIDEO-SOURCE-TWO'}] if timed else [{'start': None, 'end': None, 'text': 'untimed'}]
        atomic_write_json(str(job / 'materials.json'), {'segments': segments, 'frames': []})
        return dict(self.ctx, job_id=self.jid, source_kind='produced', start=10, end=20)

    def test_guide_uses_correct_image_and_authoritative_page(self):
        result = self.generate()
        vision = self.calls[0]
        self.assertEqual(vision[1][:4], (self.lib, 'biology', 1, [0, 0, 100, 100]))
        self.assertEqual(vision[2]['stem'], 'membrane')
        self.assertTrue(vision[2]['single_attempt'])
        self.assertIn('PI3 kinase', self.calls[1][2])
        self.assertNotIn('PRIVATE OTHER', self.calls[1][2])
        self.assertTrue(result['guide']['image_read'])
        self.assertNotIn('check_reference', result['guide'])
        self.assertEqual(result['reference'], '')
        self.assertFalse((self.root / '.ledger' / 'learning_notes.json').exists())

    def test_same_inputs_reuse_saved_guide_without_model_or_byte_changes(self):
        self.generate(); before = Path(G.path(self.root)).read_bytes()
        with patch.object(G, 'image', wraps=G.image), patch('engine.chat', side_effect=AssertionError('cache called AI')):
            second = G.generate(self.lib, self.ctx, reader=lambda *a, **k: self.fail('cache called vision'))
        self.assertTrue(second['cached'])
        self.assertEqual(before, Path(G.path(self.root)).read_bytes())

    def test_simultaneous_generation_only_calls_models_once(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.generate(), range(2)))
        self.assertEqual(sum(not r['cached'] for r in results), 1)
        self.assertEqual(sum(c[0] == 'vision' for c in self.calls), 1)
        self.assertEqual(sum(c[0] == 'chat' for c in self.calls), 1)

    def test_paid_guide_receipt_survives_read_without_new_spending(self):
        def charged_chat(*args,**kwargs):
            op=billing.CURRENT.get()
            identifier=billing.reserve(self.lib,op.id,'text','deepseek-flash',100_000,op.metadata)
            billing.settle(self.lib,identifier,{'model':'deepseek-flash',
                'usage':{'prompt_tokens':100,'completion_tokens':50}},'https://api.deepseek.com')
            return self.chat(*args,**kwargs)
        one=G.generate(self.lib,self.ctx,reader=self.reader,chat=charged_chat)
        before=Path(G.path(self.root)).read_bytes();fee_before=billing.path(self.lib).read_bytes()
        loaded=G.read(self.lib,self.ctx)
        self.assertEqual(loaded['billing']['id'],one['billing']['id'])
        self.assertEqual(loaded['billing']['amount_yuan'],one['billing']['amount_yuan'])
        self.assertEqual(before,Path(G.path(self.root)).read_bytes())
        self.assertEqual(fee_before,billing.path(self.lib).read_bytes())

    def test_failed_image_is_visible_and_no_figure_claims_saved(self):
        result = G.generate(self.lib, self.ctx, reader=lambda *a, **k: {'ok': False, 'msg': 'vision unavailable'}, chat=self.chat)
        self.assertFalse(result['guide']['image_read'])
        self.assertEqual(result['guide']['figures'], [])
        self.assertIn('未成功读取', result['guide']['uncertainties'][0])

    def test_failure_or_malformed_reply_keeps_existing_data(self):
        for reply in ['not json', json.dumps({'goal': 'incomplete'})]:
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                G.generate(self.lib, self.ctx, reader=self.reader, chat=lambda *a, **k: (reply, {}))
        self.assertFalse(Path(G.path(self.root)).exists())

    def test_first_answer_retries_and_reload(self):
        result = self.generate(); revision = result['guide']['revision']
        first = G.answer(self.lib, dict(self.ctx, revision=revision, answer='My first independent explanation'))
        self.assertIn('图例', first['reference'])
        before = Path(G.path(self.root)).read_bytes()
        G.answer(self.lib, dict(self.ctx, revision=revision, answer='My first independent explanation'))
        self.assertEqual(before, Path(G.path(self.root)).read_bytes())
        G.answer(self.lib, dict(self.ctx, revision=revision, answer='My corrected explanation'))
        state = G.read(self.lib, self.ctx)
        self.assertEqual(state['answer']['first'], 'My first independent explanation')
        self.assertEqual(len(state['answer']['attempts']), 2)

    def test_changed_page_invalidates_guide_and_blocks_stale_answer(self):
        result = self.generate()
        p = self.root / '.ledger/pages/membrane.json'; row = load_json(str(p)); row['pages'][0]['text'] = 'new authoritative page'
        atomic_write_json(str(p), row)
        self.assertTrue(G.read(self.lib, self.ctx)['stale'])
        reply = G.answer(self.lib, dict(self.ctx, revision=result['guide']['revision'], answer='stale'))
        self.assertTrue(reply['conflict'])
        self.assertEqual(G.question_support(self.lib, self.ctx), '')

    def test_attach_is_idempotent_and_kind_not_promoted_to_teacher(self):
        req = self.video(); M.attach(self.lib, req)
        before = Path(M.ledger_path(self.root)).read_bytes()
        self.assertTrue(M.attach(self.lib, req)['duplicate'])
        self.assertEqual(before, Path(M.ledger_path(self.root)).read_bytes())
        clips = M.page_clips(self.lib, self.ctx)
        self.assertEqual(clips[0]['source_label'], '后制讲解')
        support = M.question_context(self.lib, self.ctx)
        self.assertIn('VIDEO-SOURCE-ONE', support)
        self.assertNotIn('VIDEO-SOURCE-TWO', support)
        self.assertNotIn('教师回放', support)
        self.assertNotIn(str(self.workbench), before.decode('utf-8'))

    def test_bad_time_unstamped_material_and_paths_rejected(self):
        req = self.video()
        for start, end in [(-1, 20), (20, 10), (10, 31), (True, 20), ('nan', 20), (11, 'inf')]:
            with self.subTest(start=start), self.assertRaises(ValueError):
                M.attach(self.lib, dict(req, start=start, end=end))
        for jid in ['../escape', 'x' * 32, self.jid + '/..']:
            with self.assertRaises(ValueError): M.attach(self.lib, dict(req, job_id=jid))
        raw = self.workbench / 'data/jobs' / self.jid / 'materials.json'
        atomic_write_json(str(raw), {'segments': [{'start': None, 'text': 'untimed'}]})
        with self.assertRaisesRegex(ValueError, '时间'): M.attach(self.lib, req)

    def test_registered_media_hash_mismatch_is_rejected_not_silently_attached(self):
        req = self.video()
        path = self.workbench / 'data/jobs' / self.jid / 'job.json'
        row = load_json(str(path)); row['source_sha256'] = '0' * 64
        atomic_write_json(str(path), row)
        with self.assertRaisesRegex(ValueError, '指纹'): M.attach(self.lib, req)
        self.assertFalse(Path(M.ledger_path(self.root)).exists())

    def test_timed_frame_is_scoped_and_changed_frame_is_rejected(self):
        req = self.video(); directory = self.workbench / 'data/jobs' / self.jid
        (directory / 'frames').mkdir(); frame = directory / 'frames/frame-01.png'
        frame.write_bytes((self.root / 'assets/membrane/p001.png').read_bytes())
        path = directory / 'materials.json'; raw = load_json(str(path))
        raw['frames'] = [{'id': 'frame-01.png', 'start': 12}, {'id': '../escape.png', 'start': 13}]
        atomic_write_json(str(path), raw); M.attach(self.lib, req)
        clip = M.page_clips(self.lib, self.ctx)[0]
        self.assertEqual(len(clip['frames']), 1)
        self.assertEqual(M.asset(self.lib, 'biology', clip['material'], 'frame-01.png'), frame.resolve())
        frame.write_bytes(b'changed frame')
        with self.assertRaisesRegex(ValueError, '改变'):
            M.asset(self.lib, 'biology', clip['material'], 'frame-01.png')

    def test_clip_context_isolated_from_other_courseware_and_course(self):
        M.attach(self.lib, self.video())
        other = dict(self.ctx, lesson='biology:other:other:survey')
        self.assertEqual(M.page_clips(self.lib, other), [])
        self.assertEqual(M.question_context(self.lib, other), '')
        with self.assertRaises(ValueError): M.asset(self.lib, 'another', 'a' * 24)

    def test_changed_original_video_is_not_served_under_old_source_identity(self):
        M.attach(self.lib, self.video())
        clip = M.page_clips(self.lib, self.ctx)[0]
        (self.workbench / 'data/uploads/lecture.mp4').write_bytes(b'changed media content')
        with self.assertRaisesRegex(ValueError, '改变'):
            M.asset(self.lib, 'biology', clip['material'])

    def test_ui_page_changes_failures_and_source_context(self):
        js = self.base / 'guide-ui.js'; js.write_text(UI.JS, encoding='utf-8')
        result = subprocess.run(['node', str(FEATURE / 'tests/test_page_guide_ui.mjs'), str(js)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_video_changes_invalidate_guide_and_detach_does_not_delete_source(self):
        req = self.video(); binding = M.attach(self.lib, req); self.generate()
        M.detach(self.lib, dict(self.ctx, binding_id=binding['id']))
        self.assertTrue(G.read(self.lib, self.ctx)['stale'])
        self.assertEqual(M.page_clips(self.lib, self.ctx), [])
        self.assertTrue((self.workbench / 'data/uploads/lecture.mp4').exists())

    def test_question_reads_full_page_when_no_frame_and_reopens_same_history(self):
        req = self.video(); M.attach(self.lib, req)
        with patch('engine.available', return_value=(True, '')), patch('engine.chat', return_value=('对照图A左上方，先找信号的起点，再沿箭头找胞内参与者。', {})) as chat, \
                patch('engine.strip_think', side_effect=lambda t:t), patch('serve.read_region', side_effect=self.reader):
            result = V.ask_once(self.lib, dict(self.ctx, question='这张图怎么读', page_text='FORGED-CLIENT-TEXT', tid='guide:p1', session='unit-test', learning_mode='explain'))
        self.assertTrue(result['visual_context']['ok'])
        self.assertEqual(result['visual_context']['scope'], 'page')
        self.assertNotIn('FORGED-CLIENT-TEXT', chat.call_args.args[1])
        self.assertIn('VIDEO-SOURCE-ONE', chat.call_args.args[1])
        self.assertIn('先直接讲清楚', chat.call_args.args[0])
        self.assertIn('本次讲解范围：整页', chat.call_args.args[0])
        self.assertIn('已有导读或历史讲过的背景不要重复', chat.call_args.args[0])
        self.assertEqual(chat.call_args.kwargs['retries'], 0)
        self.assertEqual(G.read(self.lib, self.ctx)['conversation'][0]['q'], '这张图怎么读')

    def add_second_page(self):
        path = self.root / '.ledger/pages/membrane.json'
        data = load_json(str(path))
        data['pages'].append({'no': 2, 'text': 'PAGE_TWO_SOURCE: x 表示速度'})
        atomic_write_json(str(path), data)
        return path

    def test_context_isolated_by_page_even_with_reused_thread_and_session(self):
        self.add_second_page()
        req = dict(self.ctx, session='same-session', tid='legacy-shared', attach_image=False,
                   rect=[0, 0, 100, 100], learning_mode='explain')
        with patch('engine.available', return_value=(True, '')), patch('engine.chat',
                return_value=('合成解释', {})) as chat:
            V.ask_once(self.lib, dict(req, question='PAGE_ONE_QUESTION: x 表示什么'))
            V.ask_once(self.lib, dict(req, page=2, question='PAGE_TWO_QUESTION: x 表示什么'))
            second_prompt = chat.call_args.args[1]
            self.assertIn('PAGE_TWO_SOURCE', second_prompt)
            self.assertNotIn('PAGE_ONE_QUESTION', second_prompt)
            self.assertNotIn('Figure A PI3 kinase', second_prompt)
            V.ask_once(self.lib, dict(req, page=2, question='和上一页的 x 怎么比较？'))
            cross_page = chat.call_args.args[1]
            self.assertIn('第 1 页原文：Figure A PI3 kinase', cross_page)
            self.assertIn('PAGE_TWO_QUESTION', cross_page)
            self.assertNotIn('PAGE_ONE_QUESTION', cross_page)
            V.ask_once(self.lib, dict(req, question='继续问第一页'))
            self.assertIn('PAGE_ONE_QUESTION', chat.call_args.args[1])
            self.assertNotIn('PAGE_TWO_QUESTION', chat.call_args.args[1])
        threads = V.study.threads_of(str(self.root), req['lesson'])
        self.assertEqual({(th['page'], th['n']) for th in threads}, {(1, 2), (2, 2)})
        self.assertEqual([th['page'] for th in V.study.threads_of(str(self.root), req['lesson'], page=2)], [2])

    def test_context_keeps_same_page_frames_independent_and_old_version_out(self):
        path = self.add_second_page()
        req = dict(self.ctx, tid='same-mark', attach_image=False, rect=[10, 20, 30, 40])
        with patch('engine.available', return_value=(True, '')), patch('engine.chat',
                return_value=('合成解释', {})) as chat:
            V.ask_once(self.lib, dict(req, question='FRAME_ONE_HISTORY'))
            V.ask_once(self.lib, dict(req, rect=[12, 20, 30, 40], question='另一块'))
            self.assertNotIn('FRAME_ONE_HISTORY', chat.call_args.args[1])
            V.ask_once(self.lib, dict(req, question='接着说'))
            self.assertIn('FRAME_ONE_HISTORY', chat.call_args.args[1])
            data = load_json(str(path))
            data['pages'][0]['text'] = 'REVISED_PAGE_ONE'
            atomic_write_json(str(path), data)
            V.ask_once(self.lib, dict(req, question='这份新版怎么理解'))
            revised_prompt = chat.call_args.args[1]
            self.assertIn('REVISED_PAGE_ONE', revised_prompt)
            self.assertNotIn('FRAME_ONE_HISTORY', revised_prompt)
            self.assertNotIn('Figure A PI3 kinase', revised_prompt)

    def test_request_retry_replays_saved_reply_and_keeps_ledger_bytes(self):
        req = dict(self.ctx, request_id='reader-test-123', question='解释这一个概念', attach_image=False)
        with patch('engine.available', return_value=(True, '')), patch('engine.chat',
                return_value=('合成解释', {})) as chat:
            first = V.ask_once(self.lib, req)
            ledger = Path(V.study.study_ledger_path(str(self.root)))
            before = ledger.read_bytes()
            replay = V.ask_once(self.lib, req)
            self.assertEqual(first['text'], replay['text'])
            self.assertTrue(replay['replayed'])
            self.assertFalse(V.ask_once(self.lib, dict(req, question='不同的问题'))['ok'])
            self.assertEqual(before, ledger.read_bytes())
        chat.assert_called_once()

    def test_duplicate_inflight_request_calls_model_once(self):
        req = dict(self.ctx, request_id='inflight-test-123', question='解释问题', attach_image=False)
        started, release = threading.Event(), threading.Event()
        def respond(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return '合成解释', {}
        with patch('engine.available', return_value=(True, '')), patch('engine.chat',
                side_effect=respond) as chat, ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(V.ask_once, self.lib, req)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(V.ask_once(self.lib, req)['code'], 'ask_pending')
            finally:
                release.set()
            self.assertTrue(result.result(5)['saved'])
        chat.assert_called_once()

    def test_branches_keep_only_their_anchor_and_own_history(self):
        self.add_second_page()
        request = dict(self.ctx, attach_image=False, rect=[10, 20, 30, 40])
        main = dict(request, tid='main-mark', request_id='reader-main-001', question='母问题')
        with patch('engine.available', return_value=(True, '')), patch('engine.chat',
                return_value=('外部信号先与受体结合，然后活化胞内分子。', {})) as chat:
            parent = V.ask_once(self.lib, main)
            V.ask_once(self.lib, dict(main, request_id='reader-main-002', question='主线后续独立问题'))
            anchor = dict(kind='answer', parent_tid=main['tid'], turn_key=parent['turn_key'], quote='与受体结合')
            branch = dict(request, tid='branch:p1:fixture-01', branch=anchor,
                          request_id='reader-branch-001', question='为什么能结合？', rect=[0, 0, 100, 100])
            self.assertFalse(V.ask_once(self.lib, dict(branch, page=2))['ok'])
            self.assertFalse(V.ask_once(self.lib, dict(branch, branch=dict(anchor, quote='虚构原文')))['ok'])
            first = V.ask_once(self.lib, branch)
            self.assertTrue(first['saved'])
            self.assertEqual(first['visual_context']['scope'], 'selection')
            self.assertIn('与受体结合', chat.call_args.args[1])
            self.assertIn('母问题', chat.call_args.args[1])
            self.assertNotIn('主线后续独立问题', chat.call_args.args[1])
            ledger = Path(V.study.study_ledger_path(str(self.root)))
            before = ledger.read_bytes()
            self.assertTrue(V.ask_once(self.lib, branch)['replayed'])
            self.assertEqual(before, ledger.read_bytes())
            nested_anchor = dict(kind='answer', parent_tid=branch['tid'], turn_key=first['turn_key'], quote='活化胞内分子')
            nested = dict(branch, tid='branch:p1:fixture-02', branch=nested_anchor,
                          request_id='reader-nested-001', question='活化指的是什么？')
            self.assertTrue(V.ask_once(self.lib, nested)['ok'])
            V.ask_once(self.lib, dict(branch, request_id='reader-branch-002', question='顺着分支继续问'))
            self.assertIn('为什么能结合', chat.call_args.args[1])
            self.assertNotIn('活化指的是什么', chat.call_args.args[1])
            self.assertNotIn('主线后续独立问题', chat.call_args.args[1])
        threads = {row['tid']: row for row in V.study.threads_of(str(self.root), request['lesson'], page=1)}
        self.assertEqual(threads[branch['tid']]['branch']['turn_key'], parent['turn_key'])
        self.assertEqual(threads[nested['tid']]['branch']['parent_tid'], branch['tid'])
        self.assertEqual(threads[branch['tid']]['rect'], [10, 20, 30, 40])

    def test_guide_steps_and_repeatable_recall_feedback(self):
        guide = self.generate()['guide']
        self.assertEqual(guide['steps'][0]['text'], '先找外部信号')
        self.assertNotIn('check_reference', guide)
        request = dict(self.ctx, revision=guide['revision'], answer='我只说到了外部信号')
        feedback = {'right': '找到了信号', 'repair': '', 'missing': '说明箭头指向哪儿'}
        failed = G.recall(self.lib, request, chat=lambda *a, **k: ('bad JSON', {}))
        self.assertEqual(failed['answer']['first'], request['answer'])
        self.assertTrue(failed['feedback_msg'])
        with patch('engine.chat', return_value=(json.dumps(feedback), {})) as chat:
            found = G.recall(self.lib, request)
            self.assertEqual(found['feedback'], feedback)
            self.assertIn('我只说到了外部信号', chat.call_args.args[1])
            before = Path(G.path(self.root)).read_bytes()
            self.assertEqual(G.recall(self.lib, request)['feedback'], feedback)
            self.assertEqual(before, Path(G.path(self.root)).read_bytes())
        self.assertEqual(G.read(self.lib, self.ctx)['feedback'], feedback)
        chat.assert_called_once()

    def test_guide_branch_uses_current_step_location_and_text(self):
        steps = [{'title': '顺着箭头', 'text': '先找信号到达的位置', 'box': [20, 30, 40, 10]},
                 {'title': '图外说明', 'text': '说明下游变化', 'box': [99, 0, 5, 5]}]
        guide = G.generate(self.lib, dict(self.ctx, channel='codex'), chat=lambda *a, **k:
                           (json.dumps(dict(GUIDE, visual_steps=steps)), {}))['guide']
        self.assertEqual(guide['steps'][0], steps[0])
        self.assertIsNone(guide['steps'][1]['box'])
        branch = dict(kind='guide', step=0, revision=guide['revision'], quote='信号到达的位置',
                      label='FORGED LABEL')
        req = dict(self.ctx, question='到达哪里？', tid='branch:p1:guide-step',
                   request_id='guide-step-01', branch=branch, attach_image=False)
        with patch('engine.available', return_value=(True, '')), patch('engine.chat',
                return_value=('从原图对照箭头的指向。', {})) as chat:
            self.assertFalse(V.ask_once(self.lib, dict(req, branch=dict(branch, revision='older')))['ok'])
            self.assertTrue(V.ask_once(self.lib, req)['saved'])
            self.assertIn('先找信号到达的位置', chat.call_args.args[1])
            self.assertNotIn('FORGED LABEL', chat.call_args.args[1])
        chat.assert_called_once()
        thread = V.study.threads_of(str(self.root), self.ctx['lesson'])[0]
        self.assertEqual(thread['rect'], steps[0]['box'])
        self.assertEqual(thread['branch']['label'], '顺着箭头')

    def test_auto_images_are_sent_for_first_question_and_visual_followup(self):
        req = dict(self.ctx, tid='page:p1', attach_image='auto')
        with patch('engine.available', return_value=(True, '')), patch('engine.chat',
                return_value=('合成解释', {})) as chat:
            V.ask_once(self.lib, dict(req, question='解释这里'))
            self.assertEqual(len(chat.call_args.kwargs['images']), 1)
            V.ask_once(self.lib, dict(req, question='为什么需要这一步'))
            self.assertEqual(chat.call_args.kwargs['images'], [])
            V.ask_once(self.lib, dict(req, question='箭头指向哪里'))
            self.assertEqual(len(chat.call_args.kwargs['images']), 1)

    def test_text_only_question_skips_image_without_losing_page_text(self):
        with patch('engine.available', return_value=(True, '')), \
             patch('serve.crop_region', side_effect=AssertionError('text-only request cropped image')), \
             patch('engine.chat', return_value=('根据文字可知这是启始信号。', {})) as chat:
            result = V.ask_once(self.lib, dict(self.ctx, question='这里的术语是什么意思',
                attach_image=False, channel='deepseek', session='text-only-test', learning_mode='explain'))
        self.assertTrue(result['ok'])
        self.assertTrue(result['visual_context']['omitted'])
        self.assertEqual(chat.call_args.kwargs['images'], [])
        self.assertEqual(chat.call_args.kwargs['backend'], 'codex')
        self.assertIn('本轮没有发送图片', chat.call_args.args[1])

    def test_selection_followup_does_not_request_another_page_lecture(self):
        self.generate()
        with patch('engine.available', return_value=(True, '')), patch('engine.chat', return_value=('只补充选区内箭头的方向。', {})) as chat, \
                patch('engine.strip_think', side_effect=lambda t:t), patch('serve.read_region', side_effect=self.reader):
            result = V.ask_once(self.lib, dict(self.ctx, question='这个箭头呢', tid='m1-10_20_30_40',
                rect=[10,20,30,40], session='selection-test', learning_mode='explain'))
        self.assertTrue(result['ok'])
        self.assertEqual(result['visual_context']['scope'], 'selection')
        self.assertIn('只解释当前框内', chat.call_args.args[0])
        self.assertIn('不重讲整页', chat.call_args.args[0])
        self.assertIn('已有AI辅助稿，未核实', chat.call_args.args[1])

    def test_codex_guide_attaches_page_image_without_paid_vision(self):
        captured = {}
        def fake_chat(system, prompt, **kw):
            captured.update(kw); captured['prompt'] = prompt
            return json.dumps(GUIDE, ensure_ascii=False), {'model': 'gpt-fixture'}
        with patch('serve.read_region', side_effect=AssertionError('codex must not use paid vision')), \
             patch('engine.chat', side_effect=fake_chat):
            result = G.generate(self.lib, dict(self.ctx, channel='codex'))
        self.assertTrue(result['guide']['image_read'])
        self.assertIn('已随本轮附上原页图', result['guide']['visual_status'])
        self.assertEqual(captured.get('backend'), 'codex')
        self.assertEqual(len(captured.get('images') or []), 1)
        self.assertTrue(str(captured['images'][0]).endswith('p001.png'))

    def test_legacy_backend_value_cannot_retry_or_switch_models(self):
        self.no_chat.stop()
        try:
            with patch('codex_cli.run', side_effect=TimeoutError('fixture')) as run:
                with self.assertRaises(TimeoutError):
                    engine.chat('system', 'user', retries=5, backend='deepseek')
            run.assert_called_once()
        finally:
            self.no_chat.start()

    def test_visual_single_attempt_reads_image_without_retrying(self):
        @dataclass
        class Settings:
            llm_retries: int = 3
        seen = []
        class Vision:
            def __init__(self, _): self._llm=SimpleNamespace(settings=Settings()); self.enabled=True
            def explain_region(self, path, **kwargs):
                seen.append((self._llm.settings.llm_retries, Path(path).read_bytes()))
                return {'transcript':'A', 'explanation':'real crop bytes reached the fixture'}
        self.no_vision.stop()
        try:
            with patch('engine.settings', return_value=Settings()), patch('engine.vision_client', side_effect=Vision):
                value = V.read_region(self.lib, 'biology', 1, [0,0,100,100], '', 'read figure', stem='membrane', single_attempt=True)
        finally:
            self.no_vision.start()
        self.assertTrue(value['ok']); self.assertEqual(seen[0][0], 0)
        self.assertTrue(seen[0][1].startswith(b'\x89PNG'))

    def test_http_origin_range_and_new_panel(self):
        M.attach(self.lib, self.video())
        srv = V.make_server(self.lib, port=0); thread = threading.Thread(target=srv.serve_forever, daemon=True); thread.start()
        base = f'http://127.0.0.1:{srv.server_address[1]}'
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            req = urllib.request.Request(base + '/api/study-guide-read', data=json.dumps(self.ctx).encode(), headers={'Content-Type':'application/json'})
            self.assertTrue(json.loads(opener.open(req).read())['ok'])
            req.add_header('Origin', 'https://untrusted.example')
            with self.assertRaises(urllib.error.HTTPError) as exc: opener.open(req)
            self.assertEqual(exc.exception.code, 403)
            clip = M.page_clips(self.lib, self.ctx)[0]
            req = urllib.request.Request(base + clip['url'], headers={'Range':'bytes=4-11'})
            with opener.open(req) as res:
                self.assertEqual(res.status, 206); self.assertEqual(res.read(), b'ftypvide')
            req = urllib.request.Request(base + clip['url'], headers={'Range':'bytes=99999-'})
            with self.assertRaises(urllib.error.HTTPError) as exc: opener.open(req)
            self.assertEqual(exc.exception.code, 416)
            html = opener.open(base + '/_study/biology/membrane').read().decode()
            self.assertIn('讲清本页', html); self.assertNotIn('id="guide-question"', html)
            self.assertIn('id="qbox"', html); self.assertIn('id="figure-reader"', html)
            self.assertNotIn('study-note-save', html); self.assertIn('后制讲解', html)
        finally:
            srv.shutdown(); srv.server_close(); thread.join(timeout=2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
