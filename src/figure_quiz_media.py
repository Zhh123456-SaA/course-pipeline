"""Render local source images and export native Anki occlusion with its reverse exercise."""
from io import BytesIO
import hashlib
import itertools
import json
import sqlite3
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from PIL import Image, ImageDraw
import selfstudy
import ui


def crop_of(card, mode):
    return card.get(mode + '_crop', (0, 0, 1, 1))


def _box(rect, size):
    x, y, w, h = rect
    width, height = size
    return (round(x*width), round(y*height), round((x+w)*width), round((y+h)*height))


def image_bytes(context, card, mode, phase, point=None):
    root, source, pages = context
    number = card[mode + '_page']
    if number not in pages:
        raise ValueError('找不到这道题对应的原图')
    path = selfstudy.contained(root, 'assets', source['slug'], pages[number]['image'])
    with Image.open(path) as source_image:
        image = source_image.convert('RGB')
    rect = card['mask' if mode == 'name' else 'locate_mask']
    mark = card['mask' if mode == 'name' else 'target']
    draw = ImageDraw.Draw(image)
    line = max(3, round(image.width / 320))
    if phase == 'question' and rect:
        draw.rectangle(_box(rect, image.size), fill='#284f48', outline='#153d34', width=line)
    if phase == 'feedback':
        bounds = _box(mark, image.size)
        draw.rectangle(bounds, outline='white', width=line*2)
        draw.rectangle(bounds, outline='#207b50', width=line)
        if point is not None:
            px, py = point[0]*image.width, point[1]*image.height
            radius = line*2
            draw.ellipse((px-radius,py-radius,px+radius,py+radius), fill='#963451',
                         outline='white', width=max(1,line//2))
    image = image.crop(_box(crop_of(card, mode), image.size))
    image.thumbnail((2000, 1600))
    out = BytesIO()
    image.save(out, 'PNG')
    return out.getvalue()


def anki_package(context, course, stem, card):
    import genanki

    # The stock kind and field tags let Anki reopen the rectangle in its native IO editor.
    class OcclusionModel(genanki.Model):
        def to_json(self, timestamp, deck_id):
            result = super().to_json(timestamp, deck_id)
            result['originalStockKind'] = 6
            return result

    face = ('{{#Header}}<p>{{Header}}</p>{{/Header}}<div hidden>{{cloze:Occlusion}}</div>'
            '<div id="image-occlusion-container">{{Image}}<canvas id="image-occlusion-canvas"></canvas></div>'
            '<script>anki.imageOcclusion.setup();</script>')
    fields = ['Occlusion', 'Image', 'Header', 'Back Extra', 'Comments']
    style = '.card{font:18px sans-serif;text-align:center}img{max-width:100%;height:auto}'
    occlusion = OcclusionModel(1847610321, '学习库 · 原图遮挡',
        fields=[dict(name=name, tag=i, preventDeletion=i<4) for i, name in enumerate(fields)],
        templates=[dict(name='遮住名称', qfmt=face, afmt=face+'<p>{{Back Extra}}</p>')],
        model_type=genanki.Model.CLOZE, sort_field_index=2,
        css=style+'#image-occlusion-canvas{--active-shape-color:#284f48;--inactive-shape-color:#284f48;'
                  '--active-shape-border:2px #173e32;--highlight-shape-color:transparent;'
                  '--highlight-shape-border:2px #237d54}')
    reverse = genanki.Model(1847610322, '学习库 · 原图定位',
        fields=[{'name':'Prompt'}, {'name':'FrontImage'}, {'name':'Answer'}, {'name':'BackImage'}],
        templates=[dict(name='指出位置', qfmt='{{Prompt}}<br>{{FrontImage}}', afmt='{{Answer}}<br>{{BackImage}}')],
        css=style)
    deck = genanki.Deck(1847610320, '学习库::原图识图')
    identity = json.dumps([course, stem, card['source_sha'], card['id']], ensure_ascii=True)
    tag = hashlib.sha256(identity.encode('ascii')).hexdigest()[:20]
    layers = [('name','original'), ('locate','question'), ('locate','feedback')]
    media = {f'course_figure_{tag}_{mode}_{phase}.png': image_bytes(context, card, mode, phase)
             for mode, phase in layers}
    image_fields = [f'<img src="{filename}">' for filename in media]
    x, y, w, h = card['mask']
    cx, cy, cw, ch = crop_of(card, 'name')
    rect = f'left={(x-cx)/cw:.6f}:top={(y-cy)/ch:.6f}:width={w/cw:.6f}:height={h/ch:.6f}'
    cloze = '{{c1::image-occlusion:rect:' + rect + '}}'
    label = ui.esc(card['label'])
    source = ui.esc(stem)
    deck.add_note(genanki.Note(model=occlusion, guid=genanki.guid_for(identity, 'name'),
        fields=[cloze, image_fields[0], '说出被遮住的结构名称', label,
                f'{source} · 第 {card["name_page"]} 页']))
    prompt = ui.esc(card.get('locate_prompt') or f'请在图中指出{card["label"]}的位置。')
    deck.add_note(genanki.Note(model=reverse, guid=genanki.guid_for(identity, 'locate'),
        fields=[prompt, image_fields[1], f'{label} · {source} 第 {card["locate_page"]} 页', image_fields[2]]))
    # A memory DB also avoids genanki's temporary file. Fixed IDs and ZIP metadata make exports reproducible.
    db = sqlite3.connect(':memory:')
    try:
        stamp = 1700000000
        ids = itertools.count(1650000000000 + int(tag[:10], 16) % 40000000000)
        genanki.Package(deck).write_to_db(db.cursor(), stamp, ids)
        db.commit()
        db_bytes = db.serialize()
    finally:
        db.close()
    entries = {'collection.anki2': db_bytes, 'media': json.dumps(dict(enumerate(media))).encode()}
    entries.update({str(i): content for i, content in enumerate(media.values())})
    out = BytesIO()
    with ZipFile(out, 'w') as package:
        for name, data in entries.items():
            package.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    return out.getvalue()
