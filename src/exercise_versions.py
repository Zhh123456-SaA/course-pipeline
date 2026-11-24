"""Reviewed page correspondence for exercise packs owned by an earlier lecture."""
from dataclasses import dataclass
from urllib.parse import urlencode

import ledger
import selfstudy


SUBJECT = '生物'
V3 = '第4章_内膜系统（2026药学）-V3'
V4 = '第4章_内膜系统（2026药学）-V4'
V3_SHA = '8abee717d91a9acb9b1eef81ce989368936b1f2c5b44ad446edc2f200adab788'
V4_SHA = 'b86cf15f1c9708dd8fad947a250e0c93f046d5cb1be9991f24044b6395f88971'


@dataclass(frozen=True)
class ExerciseVersions:
    original: str
    current: str
    pages: dict[int, int]

    def related_reader(self, course, page, question, drill_mode=''):
        mapped = self.pages.get(page)
        if mapped is None:
            return None
        params = {'exercise': question, 'exercise_from': self.original, 'source_sha256': V4_SHA}
        if drill_mode:
            params['drill'] = drill_mode
        return f'{selfstudy.reader_url(course, self.current)}?{urlencode(params)}#p{mapped}', mapped


# P1–3: equal text, and the only differing pixels belong to the V3 speaker icon.
# P4–105: equal rendered files and equal text. Both source hashes bind this map.
_INNER_MEMBRANES = ExerciseVersions(V3, V4, {p: p for p in range(1, 106)})


def match(lib, course, stem, records=None):
    if course != SUBJECT or stem not in (V3, V4):
        return None
    if records is None:
        try:
            root = selfstudy.course_dir(lib, course)
            manifest = ledger.load_json(selfstudy.contained(root, '.ledger', 'source.json'), {})
            records = manifest.get('sources', {})
        except (OSError, ValueError, AttributeError):
            return None
    for version, digest in ((V3, V3_SHA), (V4, V4_SHA)):
        record = records.get(version) if isinstance(records, dict) else None
        if not isinstance(record, dict) or record.get('sha256') != digest or record.get('page_count') != 105:
            return None
    return _INNER_MEMBRANES


DESCRIPTION = '题库登记于 V3。V3、V4 的第 1–105 页已逐页核对图文，页码一一对应。'
