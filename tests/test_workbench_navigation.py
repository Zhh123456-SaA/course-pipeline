"""学习台导航回归。合成课件和笔记只写入临时 COURSE_LIB。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import quote
from unittest.mock import patch

PROJ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PROJ / 'src'), str(PROJ / 'vendor')]
import serve
import workbench

STEM = '向量空间与线性映射'


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def seed(lib):
    from PIL import Image, ImageDraw, ImageFont
    examples = [
        ('数学', '线性代数', [STEM, '线性方程组与矩阵消元']),
        ('生物', '细胞生物学导论', ['细胞结构与功能']),
        ('物理', '大学物理', ['从位置到加速度', '动力学与守恒定律']),
        ('统计学', '概率与统计', ['条件概率与随机变量', '矩阵' * 42]),
    ]
    for course, group, names in examples:
        root = lib / course
        records = {}
        for index, name in enumerate(names):
            slug = f'lecture-{index}'
            records[name] = {'file': name + '.pdf', 'slug': slug, 'group': group, 'page_count': 3}
            save(root / '.ledger' / 'pages' / (name + '.json'), {
                'pages': [{'no': n, 'text': name, 'image': 'slide.png'} for n in (1, 2, 3)]})
            image_dir = root / 'assets' / slug
            image_dir.mkdir(parents=True)
            slide = Image.new('RGB', (640, 400), '#fcfbf5')
            draw = ImageDraw.Draw(slide)
            font_dir = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
            font = font_dir / 'msyh.ttc'
            if font.exists():
                draw.text((32, 20), name, fill='#163d36', font=ImageFont.truetype(str(font), 27))
            draw.line((30, 73, 610, 73), fill='#b8c3b3', width=2)
            draw.line((85, 310, 560, 310), fill='#5e706d', width=3)
            draw.line((220, 360, 220, 107), fill='#5e706d', width=3)
            draw.polygon([(220, 310), (420, 267), (478, 150), (278, 193)], fill='#d6e9da')
            for end in [(420, 267), (278, 193), (478, 150)]:
                draw.line([(220, 310), end], fill='#24614e', width=4)
                draw.ellipse([end[0]-4, end[1]-4, end[0]+4, end[1]+4], fill='#24614e')
            slide.save(image_dir / 'slide.png')
        save(root / '.ledger/source.json', {'version': 1, 'sources': records})
    save(lib / '数学/.ledger/study.json', {'lessons': {f'数学:{STEM}:{STEM}:survey': {
        'ladder': [{'p': 2, 'tid': 'basis', 'q': '如何判断一组向量是基？', 'a': '先检查线性无关。',
                    'at': '2026-11-12T18:20:00'}]}}})
    save(lib / '思维方法/.ledger/kcs.json', {'chapters': [{'id': 'W1', 'label': '建立模型',
         'kcs': [{'id': 'W1.1', 'label': '模型'}], 'unit': {'goal': '建立模型'}}]})


class WorkbenchNavigationTests(unittest.TestCase):
    def test_search_home_terms_stems_and_filtered_counts(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'COURSE_LIB': tmp}):
            seed(Path(tmp))
            data = workbench.home_data(tmp)
            home = workbench.render_home(data)
            self.assertIn('action="/_c" role="search"', home)
            self.assertIn('class="desk-primary"', home)
            for query in ('数学　线性映射', '线性映射 数学', '线性代数 线性映射'):
                with self.subTest(query=query):
                    result = workbench.render_courses(data, query=query)
                    self.assertIn(STEM+'</b>', result)
                    self.assertIn('1 份课件', result.split('清除搜索')[0].rsplit('<p',1)[-1])
            missed = workbench.render_courses(data, query='消元 线性映射')
            self.assertNotIn('class="material-row"', missed)
            for filt,count in [('',2), ('started',1)]:
                result = workbench.render_courses(data, filt=filt, query='矩阵')
                self.assertEqual(result.count('class="material-row"'), count)
                self.assertIn(f'{count} 份课件', result.split('清除搜索')[0].rsplit('<p',1)[-1])
            course = workbench.render_courses(data, query='数学')
            self.assertIn('线性代数', course)
            self.assertNotIn('class="material-row"', course)

    def test_topic_only_and_cross_course_fallback(self):
        topic = {'name':'建模入门', 'kind':'topic', 'units':[{'id':'W1'}], 'units_done':0}
        home = workbench.render_home({'topics':[topic], 'courses':[], 'resume':None})
        self.assertIn('class="desk-primary" href="/_t"', home)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'COURSE_LIB': tmp}):
            lib = Path(tmp)
            seed(lib)
            source = lib / '数学/.ledger/source.json'
            catalog = json.loads(source.read_text(encoding='utf-8'))
            catalog['sources']['旧资料'] = {'file':'old.pdf', 'group':'第二门课', 'page_count':1}
            save(source, catalog)
            data = workbench.course_stats(tmp, '数学')
            with self.assertRaises(KeyError):
                workbench.render_courseware(data, '第二门课', STEM)
            body = workbench.render_courseware(data, '第二门课', '旧资料')
            self.assertIn('原页暂不可读', body)
            self.assertIn('href="/_import?', body)

    def test_three_home_states_and_readonly(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'COURSE_LIB': tmp}):
            lib = Path(tmp)
            empty = workbench.render_home(workbench.home_data(tmp))
            self.assertIn('导入第一份课件', empty)
            seed(lib)
            before = {p: p.read_bytes() for p in lib.rglob('*') if p.is_file()}
            data = workbench.home_data(tmp)
            home = workbench.render_home(data)
            self.assertEqual(home, workbench.render_home(workbench.home_data(tmp)))
            self.assertIn('#p2', home)
            self.assertIn(quote(STEM), home)
            self.assertIn('去选课', workbench.render_home(dict(data, resume=None)))
            self.assertEqual(before, {p: p.read_bytes() for p in lib.rglob('*') if p.is_file()})
            (lib / '数学/assets/lecture-0/slide.png').unlink()
            missing = workbench.render_home(workbench.home_data(tmp))
            self.assertIn('class="desk-bm-book"', missing)
            self.assertNotIn('<figure class="desk-bm-frame">', missing)

    @unittest.skipUnless(os.environ.get('PLAYWRIGHT_NODE_MODULES'), '需要本机 Playwright')
    def test_browser(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'COURSE_LIB': tmp}):
            seed(Path(tmp))
            server = serve.make_server(tmp, port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                subprocess.run(['node', str(PROJ / 'tests/test_workbench_navigation.mjs'),
                                f'http://127.0.0.1:{server.server_port}', STEM],
                               check=True, timeout=150)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == '__main__':
    unittest.main()
