from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from test_exercises import fixture
from PIL import Image, ImageDraw
import figure_quiz as figures
import ledger


def figure_fixture(lib):
    course, stem, _ = fixture(lib)
    root, record, doc = figures.selfstudy.source(lib,course,stem)
    for p in doc['pages']:
        n = p['no']
        image = Image.new('RGB', (900,640), '#f5f2e9')
        draw = ImageDraw.Draw(image)
        draw.ellipse((180,140,640,500), fill='#d8e6d6', outline='#345747', width=6)
        draw.ellipse((360,245,460,350), fill='#467967')
        draw.text((118,95), 'Figure '+str(n), fill='#30473b')
        p['image'] = f'p{n}.png'
        image.save(root/'assets'/record['slug']/p['image'])
    ledger.atomic_write_json(str(root/'.ledger/pages'/(stem+'.json')),doc)
    ledger.atomic_write_json(str(root/'.ledger/study.json'), {'version':1,'lessons':{
        f'{course}:{stem}:{stem}:survey':{'marks':[{'p':1,'r':[10,12,16,7]}]}}})
    return course,stem,record['sha256']


def copy_reviewed_pages(lib, original):
    seeds = figures.seeds
    src, record, pages = figures.selfstudy.source(original,seeds.COURSE,seeds.STEM)
    root = Path(lib)/seeds.COURSE
    records = [p for p in pages['pages'] if p['no'] in (20,26)]
    root.joinpath('assets',record['slug']).mkdir(parents=True,exist_ok=True)
    for p in records:
        rel = Path('assets',record['slug'],p['image'])
        shutil.copyfile(src/rel, root/rel)
    ledger.atomic_write_json(str(root/'.ledger/source.json'),{'version':1,'sources':{seeds.STEM:record}})
    ledger.atomic_write_json(str(root/'.ledger/pages'/(seeds.STEM+'.json')),dict(pages,pages=records))
    return seeds.COURSE, seeds.STEM


class Figures(unittest.TestCase):
    def setUp(self):
        self.lib=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,COURSE_LIB=self.lib))
        course,stem,sha=figure_fixture(self.lib)
        self.scope=dict(course=course,stem=stem,source_sha=sha)
        self.card=figures.store.create(self.lib,dict(self.scope,label='细胞核',aliases=['nucleus'],
            name_page=1,locate_page=2,mask=[.1,.12,.16,.07],target=[.4,.38,.12,.17]))

    def test_mask_feedback_original_and_two_independent_modes(self):
        data=dict(self.scope,id=self.card['id'],mode='name')
        self.assertNotIn('细胞核',figures.render(self.lib,dict(data,view='play')))
        context=figures.store.get_context(self.lib,self.scope['course'],self.scope['stem'])
        original=Image.open(BytesIO(figures.media.image_bytes(context,self.card,'name','original')))
        front=Image.open(BytesIO(figures.download(self.lib,dict(data,phase='question'))))
        self.assertNotEqual(front.getpixel((120,99)),original.getpixel((120,99)))
        self.assertEqual(front.getpixel((800,560)),original.getpixel((800,560)))
        with self.assertRaises(ValueError):
            figures.download(self.lib,dict(data,phase='feedback'))
        figures.act(self.lib,dict(data,op='answer',revision=0,answer='NUCLEUS'))
        self.assertIn('回答正确',figures.render(self.lib,dict(data,view='play')))
        self.assertNotIn('回答正确',figures.render(self.lib,dict(data,view='play',mode='locate')))
        self.assertTrue(figures.download(self.lib,dict(data,phase='feedback')).startswith(b'\x89PNG'))
        self.assertIn('reader-page-change',figures.reader_link(self.scope['course'],self.scope['stem']))

    def package(self):
        return figures.download(self.lib,dict(self.scope,id=self.card['id']),export=True)

    def test_repeatable_anki_package_has_two_cards_three_embedded_images(self):
        blob=self.package()
        self.assertEqual(blob,self.package())
        with ZipFile(BytesIO(blob)) as archive:
            files=json.loads(archive.read('media'))
            self.assertEqual(len(files),3)
            self.assertTrue(all(archive.read(i).startswith(b'\x89PNG') for i in files))
            db=sqlite3.connect(':memory:')
            self.addCleanup(db.close)
            db.deserialize(archive.read('collection.anki2'))
            self.assertEqual(db.execute('select count(*) from cards').fetchone()[0],2)
            self.assertTrue(any('{{c1::image-occlusion:rect:' in f for f, in db.execute('select flds from notes')))

    @unittest.skipUnless(os.environ.get('FIGURE_ANKI_PYTHON'), '需要隔离的官方 Anki 库')
    def test_official_anki_importer_and_editable_rectangle(self):
        self.enterContext(patch.object(sys, 'path', [os.environ['FIGURE_ANKI_PYTHON'], *sys.path]))
        from anki.collection import Collection
        from anki.import_export_pb2 import ImportAnkiPackageRequest
        path=Path(self.lib,'export.apkg')
        path.write_bytes(self.package())
        collection=Collection(str(Path(self.lib,'isolated.anki2')))
        self.addCleanup(collection.close)
        for _ in range(2):
            collection.import_anki_package(ImportAnkiPackageRequest(package_path=str(path)))
            self.assertEqual((collection.card_count(),collection.note_count()),(2,2))
        self.assertEqual(len(list(Path(collection.media.dir()).glob('*.png'))),3)
        native=next(n for n in collection.find_notes('') if collection.get_note(n).note_type().get('originalStockKind')==6)
        note=collection.get_image_occlusion_note(native).note
        self.assertTrue(note.image_data)
        shape=note.occlusions[0].shapes[0]
        self.assertEqual(shape.shape,'rect')
        self.assertEqual({p.name:float(p.value) for p in shape.properties},
                         dict(left=.1,top=.12,width=.16,height=.07))


if __name__ == '__main__':
    unittest.main()
