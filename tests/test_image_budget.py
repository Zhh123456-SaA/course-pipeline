"""按需一张图、失败不加付费后备、原页读图缓存；所有模型与网络均为替身。"""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import time

PROJ=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(PROJ/'src'),str(PROJ/'vendor'),str(PROJ/'tests')]
sys.stdout.reconfigure(encoding='utf-8',errors='replace')
import illustrations as I
import serve
import study
import webimg
import visual_cache
from test_illustrations import plan,ANSWER,QUESTION


class ImageBudgetTests(unittest.TestCase):
    def setUp(self):
        base=PROJ/'.debug'/'image-budget';base.mkdir(parents=True,exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=base,ignore_cleanup_errors=True);self.addCleanup(self.tmp.cleanup)
        self.lib=self.tmp.name;self.root=Path(self.lib)/'sandbox';self.root.mkdir()
        self.env=patch.dict(os.environ,COURSE_LIB=self.lib);self.env.start();self.addCleanup(self.env.stop)
        self.lesson='sandbox:s:s:survey'
        study.append_ladder(str(self.root),self.lesson,1,QUESTION,ANSWER,tid='t')
        self.payload={'course':'sandbox','lesson':self.lesson,'page':1,'tid':'t','query':'cell','concept':QUESTION,'manual':True}

    def test_automatic_requests_never_search_or_generate(self):
        with patch.object(webimg,'find_images',side_effect=AssertionError('automatic search forbidden')),patch.object(I,'plan_diagram',side_effect=AssertionError('automatic diagram forbidden')):
            reply=serve.find_question_image(self.lib,{**self.payload,'manual':False})
        self.assertTrue(reply['deferred']);self.assertEqual(reply['billing']['calls'],0)

    def test_search_uses_free_sources_without_handoff(self):
        with patch.object(webimg,'find_images',return_value={'ok':True,'images':[]}) as search, \
             patch.object(I,'annotate_image',side_effect=AssertionError('no paid annotation')) as annotate, \
             patch.object(I,'plan_diagram',side_effect=AssertionError('search must not draw')):
            one=serve.find_question_image(self.lib,{**self.payload,'mode':'search'})
            two=serve.find_question_image(self.lib,{**self.payload,'mode':'search'})
        self.assertFalse(one.get('handoff'));self.assertEqual(one['images'],[])
        self.assertEqual(one['billing']['calls'],0)
        self.assertEqual(annotate.call_count,0);self.assertEqual(search.call_count,1)
        self.assertFalse(two.get('handoff'));self.assertEqual(two['billing']['calls'],0)

    def test_explicit_diagram_is_generated_locally_from_gpt_plan(self):
        def planner(question, answer, **kw):
            self.assertEqual(kw.get('backend'),'codex')
            return plan()
        with patch.object(webimg,'find_images',side_effect=AssertionError('diagram must not search')), \
             patch.object(I,'plan_diagram',side_effect=planner) as draw:
            one=serve.find_question_image(self.lib,{**self.payload,'mode':'diagram'})
            before=(self.root/'.ledger/study.json').read_bytes()
            two=serve.find_question_image(self.lib,{**self.payload,'mode':'diagram'})
        self.assertTrue(one['ok']);self.assertFalse(one.get('handoff'))
        self.assertEqual(one['images'][0]['kind'],'generated')
        self.assertEqual(draw.call_count,1)
        self.assertEqual(one['billing']['calls'],0);self.assertEqual(two['billing']['calls'],0)
        self.assertEqual(before,(self.root/'.ledger/study.json').read_bytes())

    def test_simultaneous_diagram_requests_share_cache(self):
        def planner(question, answer, **kw):
            return plan()
        with patch.object(I,'plan_diagram',side_effect=planner) as draw:
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:serve.find_question_image(self.lib,{**self.payload,'mode':'diagram'}),range(2)))
        self.assertTrue(all(r['ok'] and not r.get('handoff') for r in results))
        self.assertTrue(all(r['billing']['calls']==0 for r in results))
        self.assertEqual(draw.call_count,1)

    def test_visual_read_cache_changes_only_with_original_region_or_model(self):
        image=self.root/'page.png';image.write_bytes(b'first synthetic original')
        calls=[]
        def loader():calls.append(1);return {'ok':True,'transcript':'r increases outward','explanation':'position and direction'}
        def read(box=[0,0,100,100],model='vision-v1'):
            return visual_cache.read(str(self.root),str(image),box,model,'page text',loader)
        self.assertFalse(read()['cached']);before=(self.root/'.ledger/visual_reads.json').read_bytes()
        self.assertTrue(read()['cached']);self.assertEqual(len(calls),1)
        self.assertEqual(before,(self.root/'.ledger/visual_reads.json').read_bytes())
        read([1,2,30,40]);read(model='vision-v2');image.write_bytes(b'changed original');read()
        self.assertEqual(len(calls),4)


if __name__=='__main__':unittest.main(verbosity=2)
