"""Daily course review, using only a temporary learning library."""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PIL import Image
import course_review as review
import review_handout as handout
from review_textext import tex_text


class CourseReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.lib = Path(temp.name)
        self.enterContext(mock.patch.dict(os.environ, COURSE_LIB=str(self.lib)))
        self.root = self.lib / '物理'
        self.led = self.root / '.ledger'
        self.write('source', {'sources': {'动力学': {'slug': 'lecture', 'file': 'a.pdf'},
                                          '光学实验': {'slug': 'lab', 'file': 'b.pdf'}}})
        self.write('pages/动力学', {'pages': [{'no': 1, 'image': 'p001.png', 'text': '张力\n分析绳两端受力。'}]})
        directory = self.root / 'assets' / 'lecture'
        directory.mkdir(parents=True)
        picture = Image.new('RGB', (160, 80), 'red')
        picture.paste('blue', (80, 0, 160, 80))
        picture.save(directory / 'p001.png')
        self.lesson = '物理:动力学:动力学:survey'
        self.date = '2026-11-13 20:00'
        self.turn = {'p': 1, 'q': '绳子的张力如何判断？', 'a': '确定受力物体，绳沿切线方向拉它。', 'at': self.date,
                     'tid': 'm1-0_0_50_100', 'gave_answer': True}
        self.record = {'marks': [{'p': 1, 'r': [0, 0, 50, 100], 'q': self.turn['q']},
                                 {'p': 1, 'r': [0, 50, 40, 20], 'q': ''}],
                       'ladder': [self.turn, dict(self.turn, q='为什么这样判断？'),
                                  {'p': 1, 'tid': 'page:1', 'q': '功率怎么计算？', 'a': '用功除以所用的时间。', 'gave_answer': True, 'at': self.date}]}
        self.write_study()
        self.write('annotations', {'by_sha1': {'abc': {'lecture_id': '动力学', 'annotations': [
            {'page': 1, 'no': 1, 'bbox': [.5, 0, 1, 1], 'question': '这里的拉力是什么？',
             'explanation': '拉力沿绳。', 'crop_local': 'p001.jpg', 'created_at': self.date}]}}})
        self.qkey = ('物理', '大学物理')

    def write(self, name, value):
        path = self.led / (name + '.json')
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf8')

    def write_study(self):
        self.write('study', {'lessons': {self.lesson: self.record, '物理:光学实验:实验:survey':
                   {'asks': [{'q': '误差怎么算？', 't': self.date}]}}})

    def test_grouping_sources_and_images(self):
        courses = review.collect(self.lib)
        self.assertEqual(set(courses), {self.qkey, ('物理', '普通物理实验')})
        cards = courses[self.qkey]
        self.assertEqual(len(cards), 3)
        combined = next(c for c in cards if len(c['turns']) == 2)
        self.assertEqual([t['q'] for t in combined['turns']], [self.turn['q'], '为什么这样判断？'])
        self.assertEqual(combined['rect'], (0, 0, 50, 100))
        other = next(c for c in cards if c['turns'][0]['q']=='这里的拉力是什么？')
        self.assertNotEqual(other['id'], combined['id'])
        img = Image.open(io.BytesIO(review.crop_bytes(other)))
        self.assertEqual(img.getpixel((5, 10)), (0, 0, 255))
        plain = next(c for c in cards if c['turns'][0]['q']=='功率怎么计算？')
        self.assertIsNone(plain['rect'])
        self.assertIsNone(review.crop_bytes(plain))
        self.assertNotEqual(combined['prompt'], self.turn['q'])
        self.assertTrue(combined['explanation'])
        self.assertEqual(cards, review.collect(self.lib)[self.qkey])

    def test_daily_cutoff_catchup_and_failure(self):
        at = lambda timestamp: datetime.fromisoformat(timestamp).replace(tzinfo=handout.LOCAL)
        self.assertEqual(handout.cutoff(at('2026-11-14 21:59')).isoformat()[:16], '2026-11-13T22:00')
        self.assertEqual(handout.cutoff(at('2026-11-14 22:00')).isoformat()[:16], '2026-11-14T22:00')
        calls = []
        def compiler(directory):
            calls.append(directory)
            (directory / 'handout.pdf').write_bytes(b'%PDF-test')
        handout.refresh(self.lib, at('2026-11-14 08:00'), compiler=compiler)
        path = handout.published(self.lib, *self.qkey)
        self.assertTrue((path / 'handout.pdf').is_file())
        archive = (path / 'source.zip').read_bytes()
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            self.assertIn('handout.tex', bundle.namelist())
            self.assertTrue(any(name.endswith('.png') for name in bundle.namelist()))
        self.record['ladder'].append(dict(self.turn, q='收录在明天的问题', at='2026-11-14 23:10', tid='late'))
        self.write_study()
        handout.refresh(self.lib, at('2026-11-15 09:00'), compiler=compiler)
        self.assertEqual(len(calls), 2)
        self.assertEqual((path / 'source.zip').read_bytes(), archive)
        with self.assertRaises(RuntimeError):
            def fail(directory):
                raise RuntimeError('compiler failed')
            handout.refresh(self.lib, at('2026-11-15 22:00'), compiler=fail)
        self.assertEqual(path, handout.published(self.lib, *self.qkey))
        handout.refresh(self.lib, at('2026-11-15 22:15'), compiler=compiler)
        self.assertEqual(len(calls), 3)
        current = handout.published(self.lib, *self.qkey)
        self.assertIn('收录在明天的问题', (current / 'handout.tex').read_text(encoding='utf8'))

    def test_tex_is_inert(self):
        self.assertIn(r'\%', tex_text('50%'))
        self.assertIn(r'\frac{1}{2}', tex_text(r'速度 \(\frac{1}{2}v\)'))
        self.assertNotIn(r'\input{', tex_text(r'$\input{file}$'))
        self.assertNotIn('^^', tex_text('$^^41$'))

    def test_native_formulas_and_pdf_rebuild(self):
        import hashlib
        import shutil
        if not shutil.which('xelatex'):
            self.skipTest('XeLaTeX is not installed')
        cards = review.collect(self.lib)[self.qkey]
        results = []
        for n in (1,2):
            directory = self.lib / ('compile'+str(n))
            directory.mkdir()
            source = handout.render_tex('大学物理',cards,{})
            (directory/'handout.tex').write_bytes(source.encode('utf8'))
            handout.compile_pdf(directory)
            pdf = (directory/'handout.pdf').read_bytes()
            self.assertTrue(pdf.startswith(b'%PDF-'))
            results.append(hashlib.sha256(pdf).digest())
        self.assertEqual(results[0],results[1])

    def test_reviewed_answer_is_bound_to_the_original_source(self):
        cards = review.collect(self.lib)[self.qkey]
        card = next(c for c in cards if len(c['turns'])==2)
        review.save_explanations(self.lib,'物理',[(card,'对比张力','画出受力图。','先取绳段。',['比较两端受力。'])])
        reread = lambda: next(c for c in review.collect(self.lib)[self.qkey] if c['id']==card['id'])
        self.assertEqual(reread()['prompt'],'画出受力图。')
        self.record['ladder'][0]['q']='比较新的绳段受力'
        self.write_study()
        self.assertNotEqual(reread()['prompt'],'画出受力图。')

    def test_review_hides_history_directory_but_preserves_saved_article(self):
        import review_ui
        import mistakes_html
        home = mistakes_html.render_page(str(self.lib),'',engine_ok=False)
        self.assertNotIn('href="/_review?', home)
        self.assertIn('href="/_handouts"', home)
        cards = review.collect(self.lib)[self.qkey]
        html = review_ui._page(self.lib,*self.qkey,cards,1)
        self.assertIn('<details class="rv-solution"><summary><span class="rv-open">展开解析</span>',html)
        self.assertNotIn('<details class="rv-solution" open',html)
        self.assertNotIn('误差怎么算',html)
        self.assertIn('当时的完整对话',html)


if __name__ == '__main__':
    unittest.main()
