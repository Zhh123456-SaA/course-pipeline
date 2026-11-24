import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_exercises import fixture
import figure_quiz_store as store
from PIL import Image


class FigureQuizStoreTest(unittest.TestCase):
    def setUp(self):
        self.lib = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {'COURSE_LIB': self.lib}))
        self.course, self.stem, _ = fixture(self.lib)
        root, source, document = store.selfstudy.source(self.lib, self.course, self.stem)
        self.source_file = root / '.ledger/source.json'
        self.original = self.source_file.read_bytes()
        page = document['pages'][0]
        page['image'] = 'original.png'
        Image.new('RGB', (160, 100), 'white').save(root / 'assets' / source['slug'] / page['image'])
        store.ledger.atomic_write_json(str(root / '.ledger/pages' / (self.stem + '.json')), document)
        self.ledger = self.source_file.with_name('figure_quiz.json')
        self.scope = dict(course=self.course, stem=self.stem, source_sha=source['sha256'])
        self.payload = dict(self.scope, label='  Nerve  ', aliases=[' Cranial Nerve '],
                            name_page=page['no'], locate_page=page['no'],
                            mask=[.1, .1, .2, .2], target=[.1, .1, .2, .2])

    def submit(self, card, mode, revision, value):
        return store.answer(self.lib, dict(self.scope, id=card['id'], mode=mode,
                                           revision=revision, answer=value))

    def test_create_and_independent_histories(self):
        card = store.create(self.lib, self.payload)
        before = self.ledger.read_bytes()
        self.assertEqual(store.create(self.lib, self.payload), card)
        self.assertEqual(self.ledger.read_bytes(), before)
        first = ' ＣＲＡＮＩＡＬ\tNERVE '
        self.assertTrue(self.submit(card, 'name', 0, first)[0]['correct'])
        self.assertTrue(self.submit(card, 'locate', 0, [.3, .3])[0]['correct'])
        history = self.submit(card, 'name', 1, 'ner')
        self.assertFalse(history[-1]['correct'])
        before = self.ledger.read_bytes()
        self.assertEqual(self.submit(card, 'name', 0, first), history)
        with self.assertRaises(ValueError):
            self.submit(card, 'name', 0, 'nerve')
        with self.assertRaises(ValueError):
            self.submit(card, 'name', 3, 'nerve')
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(self.source_file.read_bytes(), self.original)

    def test_invalid_inputs_do_not_write(self):
        for update in ({'source_sha': 'old'}, {'name_page': -1}, {'locate_page': True},
                       {'mask': [0, 0, 0, .1]}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                store.create(self.lib, dict(self.payload, **update))
        self.assertFalse(self.ledger.exists())
        card = store.create(self.lib, self.payload)
        before = self.ledger.read_bytes()
        for value in (float('nan'), float('inf'), True, 10**400, -0.1, 1.1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.submit(card, 'locate', 0, [value, 0])
        with self.assertRaises(ValueError):
            store.get_card(self.lib, self.course, self.stem, '../quiz')
        with self.assertRaises(ValueError):
            store.get_card(self.lib, self.course, self.stem, card['id'], 'old')
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_builtin_history_is_persistent(self):
        card = dict(self.scope, id='builtin-demo', label='Nerve', aliases=[],
                    target=[.1, .1, .2, .2])
        with patch.object(store.figure_quiz_seeds, 'for_source', return_value=[card]):
            self.assertEqual(store.get_cards(self.lib, self.course, self.stem), [card])
            self.assertFalse(self.ledger.exists())
            expected = self.submit(card, 'locate', 0, [.1, .1])
            self.assertEqual(expected, [{'answer': [.1, .1], 'correct': True}])
            loaded = store.get_card(self.lib, self.course, self.stem, card['id'])
            self.assertEqual(store.attempts(self.lib, self.course, self.stem, loaded, 'locate'), expected)


if __name__ == '__main__':
    unittest.main()
