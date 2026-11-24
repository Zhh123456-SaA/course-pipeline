"""Reviewed locations in the existing mitochondria lecture, in original-page coordinates."""
from copy import deepcopy

COURSE = '生物'
STEM = '第7章_线粒体和能量代谢（2026药学） (1)'
SHA = '6131f9309ed7130a245163c254d4cce21bb1909288a9d911363aed2e2923b919'

_CARDS = (
    dict(id='mito-crista', label='线粒体嵴', aliases=['嵴', 'crista', 'cristae'],
         name_page=20, mask=[.321, .503, .035, .038], name_crop=[.002, .19, .624, .485],
         locate_page=20, target=[.930, .342, .036, .043], locate_crop=[.754, .325, .243, .202],
         locate_prompt='请点出示意图中最靠右的一条线粒体嵴。', locate_mask=None),
    dict(id='mito-outer-membrane', label='线粒体外膜', aliases=['外膜', 'outer membrane', 'outer mitochondrial membrane'],
         name_page=20, mask=[.304, .23, .056, .046], name_crop=[.002, .19, .624, .485],
         locate_page=26, target=[.285, .179, .187, .036], locate_crop=[.168, .149, .304, .19],
         locate_prompt='请点出图上方接近水平的一段线粒体外膜。', locate_mask=None),
)


def for_source(course, stem, sha):
    if (course, stem, sha) != (COURSE, STEM, SHA):
        return []
    return [dict(deepcopy(card), source_sha=SHA) for card in _CARDS]
