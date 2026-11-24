from pathlib import Path
import tempfile
import unittest

from test_chapter_materials import add_lecture
from test_exercises import E, fixture
import drill
import exercise_versions as versions
import workbench


def versions_fixture(lib):
    course, template, pack = fixture(lib)
    add_lecture(lib, template, versions.V3, versions.V3_SHA, 105)
    add_lecture(lib, template, versions.V4, versions.V4_SHA, 105)
    pack.update(stem=versions.V3, source_sha256=versions.V3_SHA, title='第四章 内膜系统配套习题')
    E.import_pack(lib, course, pack)
    return course, template, pack


class ExerciseVersionTests(unittest.TestCase):
    def test_linked_rows_and_page_round_trip_from_v4(self):
        with tempfile.TemporaryDirectory() as lib:
            course, _, pack = versions_fixture(lib)
            qid = pack['items'][0]['id']
            record_path = Path(lib, course, '.ledger', 'exercises.json')
            before = record_path.read_bytes()
            stats = workbench.course_stats(lib, course)
            v4 = next(r for r in stats['courseware'] if r['stem'] == versions.V4)
            html = workbench.render_courseware(stats, v4['course'], versions.V4)
            self.assertIn(E.url(course, versions.V3), html)
            self.assertIn('题库登记于 V3', html)
            question = E.render_page(lib, course, versions.V3, focus=qid)
            self.assertIn('V3 P3', question)
            self.assertIn('V4 第 3 页', question)
            nav = E.reader_nav(lib, course, versions.V4, qid)
            self.assertIn(E.url(course, versions.V3, qid), nav)
            self.assertIn('V4 第 3 页', drill.render(lib, dict(course=course, stem=versions.V3, qid=qid)))
            self.assertIn('drill', E.reader_nav(lib, course, versions.V4, qid, 'practice'))
            self.assertIn('origin=' + qid, E.reader_nav(lib, course, versions.V4, qid, 'retest'))
            self.assertEqual(list(E.summary(lib, course)), [versions.V3])
            self.assertEqual(record_path.read_bytes(), before)

    def test_changed_current_version_keeps_original_and_disables_links(self):
        with tempfile.TemporaryDirectory() as lib:
            course, template, pack = versions_fixture(lib)
            qid = pack['items'][0]['id']
            add_lecture(lib, template, versions.V4, 'e' * 64, 105)
            self.assertIsNone(versions.match(lib, course, versions.V4))
            self.assertEqual(E.reader_nav(lib, course, versions.V4, qid), '')
            html = E.render_page(lib, course, versions.V3, focus=qid)
            self.assertIn('V3 P3', html)
            self.assertNotIn('V4 第 3 页', html)

    def test_explicit_link_returns_to_original_if_current_has_its_own_pack(self):
        with tempfile.TemporaryDirectory() as lib:
            course, _, pack = versions_fixture(lib)
            qid = pack['items'][0]['id']
            E.import_pack(lib, course, dict(pack, stem=versions.V4, source_sha256=versions.V4_SHA))
            self.assertIn(E.url(course, versions.V4, qid),
                          E.reader_nav(lib, course, versions.V4, qid))
            self.assertIn(E.url(course, versions.V3, qid),
                          E.reader_nav(lib, course, versions.V4, qid, exercise_from=versions.V3))


if __name__ == '__main__':
    unittest.main()
