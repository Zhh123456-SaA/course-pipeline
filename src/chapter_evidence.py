"""Reviewed explanations and links for the cell-cycle lecture."""
from chapter_materials import SUBJECT, COURSE, UPPER
from urllib.parse import urlencode
import selfstudy
import ui


LECTURE_SHA = 'ddea8389f9e87a869168bcfc02052c7c5d13bf17253bc2a61a3483c94aec9516'
_TEXTBOOK = 'https://openstax.org/books/biology-2e/pages/'
_EXPLANATIONS = (
    ('cycle-copy', 'S 期复制完，为什么还要等到 M 期才能分开？',
     'S 期准备两份 DNA，也复制中心体。新生成的姐妹染色单体靠黏连蛋白保持在一起。要等纺锤体两极建立，并让两条姐妹分别接向两极，后期才能把它们送往不同的子细胞。',
     (9, 19, 27), '10-2-the-cell-cycle', '10.2 The Cell Cycle',
     '如果复制正常、分离失败，两份 DNA 已经产生。要判断分配是否出错，还需要观察姐妹染色单体在两个子细胞中的去向。'),
    ('cycle-checkpoint', '只剩一个动粒还没接好，为什么姐妹染色单体也要等？',
     '未附着动粒维持纺锤体组装检查点。等正确附着后，Cdc20 激活 APC/C，促使 securin 降解，让分离酶切开黏连蛋白。到这时姐妹染色单体才开始分离。',
     (35, 37, 38), '10-3-control-of-the-cell-cycle', '10.3 The M Checkpoint',
     '若这个动粒尚未附着但检查点失效，其他姐妹染色单体可能提前分开。哪一条染色体最终进入哪个子细胞，需要进一步观察。'),
    ('cycle-anaphase', '后期 A 和后期 B 怎么从图上区分？',
     '后期 A 要看染色体与它所朝向的极之间的距离是否缩短。后期 B 要看两个纺锤体极之间的距离是否变长。两个过程可以并行。',
     (39, 40, 41), '10-2-the-cell-cycle', '10.2 The Cell Cycle · Anaphase',
     '若两极位置不变而染色体逐渐靠近各自的极，这组图支持后期 A。单看两团染色体离得越来越远，无法分辨是 A、B 还是两者同时发生。'),
)


def applies(subject, stem, record):
    return (subject, stem, record.get('sha256')) == (SUBJECT, UPPER, LECTURE_SHA)


def page_source(subject, stem, digest, page):
    query = urlencode({'source_sha256': digest})
    return {'url': f'{selfstudy.reader_url(subject, stem)}?{query}#p{page}', 'page': page}


def reader_link(subject, stem, record):
    if not applies(subject, stem, record):
        return ''
    from workbench import courseware_url
    href = courseware_url(SUBJECT, COURSE, UPPER) + '#chapter-evidence'
    return f'<a href="{ui.esc(href)}">带出处的重点讲解</a>'


def render(subject, stem, record):
    if not applies(subject, stem, record):
        return ''
    reader = ui.esc(selfstudy.reader_url(subject, stem))
    rows = []
    for anchor, title, explanation, pages, textbook, section, inference in _EXPLANATIONS:
        links = ' '.join(f'<a href="{reader}#p{page}">课件第 {page} 页</a>' for page in pages)
        rows.append(
            f'<article id="{anchor}"><h3>{title}</h3>'
            f'<p>{explanation} {links}</p>'
            f'<p><strong>教材补充</strong> <a href="{_TEXTBOOK}{textbook}" target="_blank" '
            f'rel="noopener noreferrer">OpenStax Biology 2e · {section}</a></p>'
            f'<p><strong>AI 推断</strong> {inference}</p></article>'
        )
    return '<section id="chapter-evidence"><h2>带出处的重点讲解</h2>' + ''.join(rows) + '</section>'
