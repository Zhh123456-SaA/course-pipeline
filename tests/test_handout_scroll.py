import re
import sys
import unittest
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
for base in (ROOT, ROOT / 'src', ROOT / 'vendor'):
    if str(base) not in sys.path:
        sys.path.insert(0, str(base))

from handout_scroll import CSS, SCRIPT, answers_from_tex, pages_from_text, render_body

ITEM = {'subject': '合成学科', 'course': '合成课程', 'edition': '2030', 'directory': ROOT}
TEX = (
    '\\Needspace{4\\baselineskip}\n'
    '\\rubric{回看第 2 题}\n'
    '第二题 50\\% 与 \\ensuremath{x+1} 及 \\(y-1\\)。\n\\par\n'
    '\\Needspace{4\\baselineskip}\n'
    '\\rubric{回看第 1 题}\n'
    '第一题 <script>alert(1)</script> A&B 100\\% \\textbackslash{}ok。\n\\par\n'
    '\\end{document}\n'
)
TEX_LINES = [
    '合成课程 学习库 / 错题与复习\n自测 2\n第二题开头\n自测 1\n第一题开头\n12\n',
    '第一题续写到本页顶部\n知识点串讲\n自测 9\n不该出现\n',
    '只有讲解，没有题号。\n12\n',
    '合成课程 学习库 / 错题与复习\n自测 3\n第三题\n',
]
SIZES = [(600, 800), (600, 800), (600, 800), (600, 800)]


def link(item, **params):
    query = {'subject': item['subject'], 'course': item['course'], 'edition': item['edition']}
    query.update(params)
    return '/_handouts?' + urlencode(query)


class AnswerTests(unittest.TestCase):
    def test_tex_entries(self):
        answers = answers_from_tex(TEX)
        self.assertEqual(sorted(answers), [1, 2])
        self.assertIn('\\(x+1\\)', answers[2])
        self.assertIn('\\(y-1\\)', answers[2])
        self.assertIn('50%', answers[2])
        self.assertIn('A&B', answers[1])
        self.assertIn('100% \\ok', answers[1])
        self.assertNotIn('\\par', answers[1])

    def test_page_mapping(self):
        answers = answers_from_tex(TEX)
        pages = pages_from_text(TEX_LINES, SIZES, answers)
        self.assertEqual([q['number'] for q in pages[0]['questions']], [2, 1])
        self.assertEqual([q['number'] for q in pages[1]['questions']], [1])
        self.assertEqual(pages[1]['questions'][0]['answer'], answers[1])
        self.assertEqual(pages[2]['questions'], [])
        self.assertEqual(pages[3]['questions'], [])

    def test_header_and_footer_do_not_repeat_previous_answer(self):
        pages = pages_from_text(['学习库 / 错题与复习 合成课程\n自 测 1\n题目\n1',
                                 '学习库 / 错题与复习 合成课程\n自测 2\n题目\n2'],
                                answers={1:'第一题',2:'第二题'})
        self.assertEqual([[q['number'] for q in p['questions']] for p in pages],[[1],[2]])


class RenderTests(unittest.TestCase):
    def test_sheets(self):
        pages = pages_from_text(TEX_LINES, SIZES, answers_from_tex(TEX))
        html = render_body(ITEM, 2, pages, link)
        self.assertEqual(html.count('<details'), 3)
        self.assertNotIn('<details open', html)
        self.assertEqual(html.count('<aside class="handout-answers"'), 2)
        self.assertIn('loading="lazy"', html)
        self.assertIn('width="600"', html)
        self.assertIn('height="800"', html)
        self.assertIn('is-blank', html)
        self.assertIn('action="#handout-position"', html)
        self.assertLess(html.index('id="handout-position"'), html.index('id="handout-page-2"'))
        self.assertIn('name="edition" value="2030"', html)
        self.assertIn('data-step="prev"', html)
        self.assertEqual(re.findall(r'<summary>自测 ([0-9]+)', html), ['2', '1', '1'])
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('A&amp;B', html)
        self.assertIn('\\(y-1\\)', html)

    def test_constants(self):
        self.assertIn('requestAnimationFrame', SCRIPT)
        self.assertIn('{ passive: true }', SCRIPT)
        self.assertNotIn('wheel', SCRIPT.lower())
        self.assertIn('position:sticky', CSS)
        self.assertIn('@media (max-width:820px)', CSS)


if __name__ == '__main__':
    unittest.main()
