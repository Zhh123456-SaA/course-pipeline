"""Isolated exercise/reader integration: no real ledgers or model calls."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from unittest.mock import patch

PROJ=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(PROJ/'src'),str(PROJ/'vendor')]
if os.environ.get('EXERCISE_BASE_PROJECT'):
    sys.path.extend([str(Path(os.environ['EXERCISE_BASE_PROJECT'])/'src'),str(Path(os.environ['EXERCISE_BASE_PROJECT'])/'vendor')])
import exercises as E
import selfstudy
import workbench
from serve import Handler


def fixture(lib):
    course='生物';stem='第3章-细胞膜';root=Path(lib)/course
    (root/'.ledger/pages').mkdir(parents=True)
    def write(name,data):
        (root/'.ledger'/name).write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    write('source.json',{'version':1,'sources':{stem:{'file':stem+'.pptx','slug':'slides','sha256':'a'*64,'page_count':3,'group':'细胞生物学'},'题库':{'file':'题库.docx','slug':'questions','sha256':'b'*64,'page_count':1}}})
    write('pages/'+stem+'.json',{'pages':[{'no':n,'text':'合成页'+str(n),'image':str(n)+'.svg'} for n in [1,2,3]]})
    write('study.json',{'version':1,'lessons':{}})
    images=root/'assets/slides';images.mkdir(parents=True)
    for n in [1,2,3]:
        (images/(str(n)+'.svg')).write_text('<svg xmlns="http://www.w3.org/2000/svg" width="960" height="651"><rect width="960" height="651" fill="#f5eee0"/><text x="200" y="300" font-size="80">Page '+str(n)+'</text></svg>',encoding='utf-8')
    pack={'version':1,'stem':stem,'title':'第三章 配套习题','source_sha256':'a'*64,
       'question_source':{'stem':'题库','sha256':'b'*64},'provenance':'AI整理；合成验收材料',
       'items':[{'id':'1-1-1','section':'膜结构','kind':'选择题','number':1,'question':'哪项正确？A. ATPB. 脂质C. 通道D. 胶原','answer':'选B。双亲性形成双层。','reference':'B','pages':[1,3]},
                {'id':'2-5-1','section':'跨膜运输','kind':'简答题','number':1,'question':'解释协同转运。','answer':'Na+顺势供能。','reference':'梯度','pages':[2]}]}
    return course,stem,pack


class ExerciseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.lib=self.tmp.name
        self.course,self.stem,self.pack=fixture(self.lib)
        self.protected={p:p.read_bytes() for p in Path(self.lib).rglob('*') if p.is_file()}

    def test_import_idempotence_preserves_source_and_study(self):
        self.assertTrue(E.import_pack(self.lib,self.course,self.pack)['changed'])
        target=Path(E._path(self.lib,self.course));before=target.read_bytes();mtime=target.stat().st_mtime_ns
        self.assertFalse(E.import_pack(self.lib,self.course,self.pack)['changed'])
        self.assertEqual(before,target.read_bytes());self.assertEqual(mtime,target.stat().st_mtime_ns)
        for p,raw in self.protected.items():self.assertEqual(raw,p.read_bytes())

    def test_rejects_invalid_without_writes(self):
        for field,value in [('pages',[0]),('pages',[True]),('pages',[4]),('pages',[1,1]),('id','../x'),('question',None),('number',False)]:
            bad=copy.deepcopy(self.pack);bad['items'][0][field]=value
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):E.import_pack(self.lib,self.course,bad)
        bad=copy.deepcopy(self.pack);bad['items'].append(bad['items'][0])
        with self.assertRaises(ValueError):E.import_pack(self.lib,self.course,bad)
        self.assertFalse(Path(E._path(self.lib,self.course)).exists())

    def test_stale_fingerprint_and_different_pack_rejected(self):
        for key in ['source_sha256','question_source']:
            bad=copy.deepcopy(self.pack);bad[key]='c'*64 if key=='source_sha256' else {'stem':'题库','sha256':'c'*64}
            with self.assertRaises(ValueError):E.import_pack(self.lib,self.course,bad)
        E.import_pack(self.lib,self.course,self.pack)
        bad=copy.deepcopy(self.pack);bad['title']='unexpected replacement'
        before=Path(E._path(self.lib,self.course)).read_bytes()
        with self.assertRaises(ValueError):E.import_pack(self.lib,self.course,bad)
        self.assertEqual(before,Path(E._path(self.lib,self.course)).read_bytes())

    def test_render_filters_escape_and_source_link_outside_answer(self):
        self.pack['items'][0]['question']='<script>bad()</script>A. ATPB. 脂质C. 通道D. 胶原'
        E.import_pack(self.lib,self.course,self.pack)
        page=E.render_page(self.lib,self.course,self.stem)
        self.assertEqual(page,E.render_page(self.lib,self.course,self.stem))
        self.assertIn('&lt;script&gt;',page);self.assertNotIn('<script>bad()',page)
        self.assertIn('<span>A. ATP</span>',page);self.assertIn('<span>B. 脂质</span>',page)
        self.assertLess(page.index('class="exercise-page"'),page.index('<details class="exercise-answer"'))
        self.assertNotIn('<details class="exercise-answer" open',page)
        self.assertIn('?exercise=1-1-1#p3',page)
        filtered=E.render_page(self.lib,self.course,self.stem,section='跨膜运输',query='Na+')
        self.assertNotIn('id="q1-1-1"',filtered);self.assertIn('id="q2-5-1"',filtered)
        focused=E.render_page(self.lib,self.course,self.stem,section='bad',focus='1-1-1')
        self.assertIn('id="q1-1-1"',focused);self.assertNotIn('id="q2-5-1"',focused)

    def test_course_reader_entry_return_and_no_pack_compatibility(self):
        before=selfstudy.render_reader(self.lib,self.course,self.stem)
        self.assertNotIn('exercise-entry',before)
        E.import_pack(self.lib,self.course,self.pack)
        reader=selfstudy.render_reader(self.lib,self.course,self.stem,exercise='1-1-1')
        self.assertIn('class="exercise-return"',reader);self.assertIn('focus=1-1-1#q1-1-1',reader)
        self.assertNotIn('exercise-return',selfstudy.render_reader(self.lib,self.course,self.stem,exercise='http://evil'))
        stats=workbench.course_stats(self.lib,self.course)
        self.assertIn('配套习题',workbench.render_course_group(stats,'细胞生物学',engine_ok=False))
        self.assertIn('配套习题 · 2 题',workbench.render_courseware(stats,'细胞生物学',self.stem,engine_ok=False))
        other=workbench.render_courseware(stats,'生物','题库',engine_ok=False)
        self.assertIn('原页暂不可读', other)
        self.assertNotIn('>阅读课件</a>', other)

    def test_http_routes_and_missing_pack(self):
        E.import_pack(self.lib,self.course,self.pack)
        class H(Handler):library_root=self.lib
        server=ThreadingHTTPServer(('127.0.0.1',0),H)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try:
            base='http://127.0.0.1:'+str(server.server_port)
            with urlopen(base+E.url(self.course,self.stem)) as response:
                self.assertIn('当前 2 / 2 题',response.read().decode())
            mark = dict(course=self.course, stem=self.stem, qid='1-1-1', status='unfamiliar')
            endpoint = base + '/api/exercise-mark'
            raw = json.dumps(mark).encode()
            with self.assertRaises(HTTPError) as blocked:
                urlopen(Request(endpoint, data=raw, headers={'Content-Type':'application/json','Origin':'https://other.invalid'}))
            self.assertEqual(blocked.exception.code, 403)
            with urlopen(Request(endpoint, data=raw, headers={'Content-Type':'application/json'})) as response:
                self.assertEqual(json.load(response)['status'], 'unfamiliar')
            with urlopen(base+E.url(self.course,self.stem)+'?review=unfamiliar') as response:
                page = response.read().decode()
                self.assertIn('当前 1 / 2 题', page)
                self.assertIn('id="q1-1-1"', page)
                self.assertNotIn('id="q2-5-1"', page)
            with urlopen(base+E.url(self.course,self.stem)+'?review=passed&focus=2-5-1') as response:
                self.assertIn('id="q2-5-1"', response.read().decode())
            path=selfstudy.reader_url(self.course,self.stem)+'?exercise=1-1-1'
            with urlopen(base+path) as response:self.assertIn('exercise-return',response.read().decode())
            with self.assertRaises(HTTPError) as caught:urlopen(base+E.url(self.course,'题库'))
            self.assertEqual(caught.exception.code,404)
        finally:
            server.shutdown();server.server_close();worker.join(2)


if __name__=='__main__':unittest.main(verbosity=2)
