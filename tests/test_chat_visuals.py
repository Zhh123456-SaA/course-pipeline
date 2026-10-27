"""All new visuals use manual Chat, including formula and page redraws."""
import base64
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor'), str(PROJ / 'tests')]
import test_chatgpt_chat as fixtures
import chatgpt_chat as C
import illustrations
from ledger import atomic_write_json, load_json
import serve
import study
import webimg


class ChatVisualTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ChatHandoffTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.lib, self.root, self.ctx = self.fixture.lib, self.fixture.root, self.fixture.ctx
        self.raw = (self.root / 'assets' / 'motion' / 'p001.png').read_bytes()
        self.url = 'data:image/png;base64,' + base64.b64encode(self.raw).decode('ascii')

    def prepare(self, action='generate', **extra):
        return C.prepare(str(self.lib), {**self.ctx, 'kind': 'visual', 'action': action, **extra})

    def upload(self, job, **extra):
        return C.import_image(str(self.lib), {'course': 'physics', 'id': job['id'], 'data_url': self.url, **extra})

    def test_all_five_actions_prepare_chat_without_models(self):
        for action in ('generate', 'search', 'diagram', 'formula', 'page'):
            with self.subTest(action=action):
                job = self.prepare(action)
                self.assertIn('普通 Chat', job['prompt'])
                self.assertEqual(job['target']['action'], action)
                self.assertEqual(job['state'], 'prepared')
                self.assertNotIn('我提出需要时再', job['prompt'])
                self.assertEqual(job['attachments'][0]['name'], 'page-1-selection.png')
                before = self.fixture.files()
                self.assertEqual(self.prepare(action), job)
                self.assertEqual(self.fixture.files(), before)
        self.assertFalse((self.lib / '_费用' / '.ledger' / 'billing.json').exists())

    def test_page_redraw_always_uses_full_original_page(self):
        job = self.prepare('page', rect=[25, 25, 50, 50])
        self.assertEqual(job['target']['rect'], [0, 0, 100, 100])
        formula = self.prepare('formula', rect=[25, 25, 50, 50])
        self.assertEqual(formula['target']['rect'], [25, 25, 50, 50])

    def test_native_bitmap_modes_still_use_handoff(self):
        question, answer = 'An existing question', 'An existing answer.'
        study.append_ladder(str(self.root), self.ctx['lesson'], 1, question, answer, tid='legacy')
        for mode in ('subscription', 'gpt', 'formula', 'page'):
            with self.subTest(mode=mode):
                reply = serve.find_question_image(str(self.lib), {'course': 'physics', 'lesson': self.ctx['lesson'],
                    'page': 1, 'tid': 'legacy', 'concept': question, 'manual': True, 'mode': mode})
                self.assertTrue(reply['handoff'])
                self.assertEqual(reply['images'], [])
                self.assertEqual(reply['billing']['calls'], 0)
                self.assertIn('普通 Chat', reply['prompt'])

    def test_search_and_diagram_are_automatic(self):
        question, answer = 'An existing question', 'An existing answer.'
        study.append_ladder(str(self.root), self.ctx['lesson'], 1, question, answer, tid='legacy')
        with patch.object(webimg, 'find_images', return_value={'ok':True,'images':[]}):
            search = serve.find_question_image(str(self.lib), {'course': 'physics', 'lesson': self.ctx['lesson'],
                'page': 1, 'tid': 'legacy', 'concept': question, 'manual': True, 'mode': 'search'})
        self.assertFalse(search.get('handoff'))
        plan = {"ok": True, "title": "示意", "summary": "对照本轮回答",
                "shapes": [{"shape": "ellipse", "box": [.1, .1, .5, .5], "color": "blue"}],
                "annotations": [{"shape": "rect", "box": [.2, .2, .2, .2], "label": "答案",
                                 "explanation": "对照本轮回答", "quote": "An existing answer",
                                 "confidence": .9}]}
        with patch.object(illustrations, 'plan_diagram', return_value=plan):
            diagram = serve.find_question_image(str(self.lib), {'course': 'physics', 'lesson': self.ctx['lesson'],
                'page': 1, 'tid': 'legacy', 'concept': question, 'manual': True, 'mode': 'diagram'})
        self.assertFalse(diagram.get('handoff'))
        self.assertEqual(diagram['images'][0]['kind'], 'generated')

    def test_image_can_arrive_before_text_without_fabricating_an_answer(self):
        job = self.prepare('page')
        before_study = (self.root / '.ledger' / 'study.json').read_bytes()
        original = (self.root / 'source' / 'original.pdf').read_bytes()
        one = self.upload(job)
        self.assertEqual((self.root / '.ledger' / 'study.json').read_bytes(), before_study)
        read = C.read(str(self.lib), 'physics', job['id'])
        self.assertEqual(read['answer'], '')
        self.assertEqual(read['state'], 'images_imported')
        self.assertEqual(len(read['result_images']), 1)
        self.assertEqual(read['result_images'][0]['operation'], 'page')
        self.assertEqual((self.root / 'source' / 'original.pdf').read_bytes(), original)
        before = self.fixture.files()
        self.upload(job)
        self.assertEqual(before, self.fixture.files())
        self.assertEqual(one['images'][0]['kind'], 'generated')
        C.import_answer(str(self.lib), {'course': 'physics', 'id': job['id'], 'answer': 'An actual imported explanation.'})
        self.assertEqual(len(C.read(str(self.lib), 'physics', job['id'])['result_images']), 1)

    def test_searched_images_are_references_with_unverified_sources(self):
        job = self.prepare('search')
        reply = self.upload(job, metadata={'source_page': 'https://example.org/figure',
            'image_url': 'https://example.org/image.png', 'author': 'Example author', 'license': 'CC BY 4.0'})
        image = reply['images'][0]
        self.assertEqual(image['kind'], 'reference')
        self.assertEqual(image['origin'], 'chat_search_user_import_unverified')
        self.assertIsNone(image['gate'])
        self.assertEqual(image['source_page'], 'https://example.org/figure')
        self.assertEqual(image['license'], 'CC BY 4.0')
        before = self.fixture.files()
        with self.assertRaises(ValueError):
            self.upload(job, metadata={'source_page': 'javascript:alert(1)'})
        self.assertEqual(before, self.fixture.files())

    def test_changed_material_refuses_image_import(self):
        job = self.prepare('formula')
        data = load_json(str(self.fixture.pages))
        data['pages'][0]['text'] = 'changed original formula'
        atomic_write_json(str(self.fixture.pages), data)
        before = self.fixture.files()
        with self.assertRaises(ValueError):
            self.upload(job)
        self.assertEqual(before, self.fixture.files())

    def test_visual_list_only_uses_this_page_and_current_version(self):
        job = self.prepare('page')
        self.upload(job)
        current = C.visuals_for(str(self.lib), self.ctx)
        self.assertEqual(len(current['images']), 1)
        self.assertEqual(current['images'][0]['operation'], 'page')
        self.assertEqual(C.visuals_for(str(self.lib), {**self.ctx, 'page': 2})['images'], [])
        data = load_json(str(self.fixture.pages))
        data['pages'][0]['text'] = 'new content version'
        atomic_write_json(str(self.fixture.pages), data)
        self.assertEqual(C.visuals_for(str(self.lib), self.ctx)['images'], [])

    def test_latest_import_is_last_even_when_task_ids_sort_differently(self):
        jobs = sorted([self.prepare('page', question=q) for q in ('first version', 'second version')],
                      key=lambda job: job['id'], reverse=True)
        for job in jobs:
            self.upload(job)
        images = C.visuals_for(str(self.lib), self.ctx)['images']
        self.assertEqual(images[-1]['task_id'], jobs[-1]['id'])
        before = self.fixture.files()
        self.upload(jobs[0])
        self.assertEqual(before, self.fixture.files())
        self.assertEqual(C.visuals_for(str(self.lib), self.ctx)['images'][-1]['task_id'], jobs[-1]['id'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
