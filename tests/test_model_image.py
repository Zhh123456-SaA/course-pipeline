from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / 'src', ROOT / 'vendor'):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from PIL import Image
from model_image import MAX_SIDE, base64_size, prepare_image


def _png_bytes(size=(64, 32), color=(200, 30, 30, 255), mode='RGBA'):
    image = Image.new(mode, size, color)
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return buffer.getvalue()


class Base64SizeTests(unittest.TestCase):
    def test_exact_character_counts(self):
        expected = {0: 0, 1: 4, 2: 4, 3: 4, 4: 8, 5: 8, 6: 8, 7: 12}
        for count, chars in expected.items():
            self.assertEqual(base64_size(count), chars)

    def test_rejects_negative(self):
        with self.assertRaises(ValueError):
            base64_size(-1)


class PrepareImageTests(unittest.TestCase):
    def test_does_not_upscale_and_keeps_aspect_ratio(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = prepare_image(_png_bytes((100, 50)), Path(tmp) / 'image-0')
            with Image.open(out) as image:
                self.assertEqual(image.size, (100, 50))

    def test_downscales_longest_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = prepare_image(_png_bytes((2000, 1000)), Path(tmp) / 'image-0')
            with Image.open(out) as image:
                self.assertEqual(image.size, (MAX_SIDE, MAX_SIDE // 2))

    def test_applies_exif_orientation(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'rotated.jpg'
            image = Image.new('RGB', (40, 20), (10, 200, 10))
            exif = Image.Exif()
            exif[274] = 6
            image.save(source, format='JPEG', exif=exif.tobytes())
            out = prepare_image(source, Path(tmp) / 'staged')
            with Image.open(out) as prepared:
                self.assertEqual(prepared.size, (20, 40))
                self.assertEqual(prepared.getexif().get(274, 1), 1)

    def test_never_rewrites_source_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source.png'
            source.write_bytes(_png_bytes((80, 40)))
            before = source.read_bytes()
            out = prepare_image(source, Path(tmp) / 'staged')
            self.assertNotEqual(out, source)
            self.assertEqual(source.read_bytes(), before)

    def test_rejects_target_that_would_replace_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'same.png'
            source.write_bytes(_png_bytes((40, 40)))
            before = source.read_bytes()
            with self.assertRaises(ValueError):
                prepare_image(source, source.with_suffix(''))
            self.assertEqual(source.read_bytes(), before)

    def test_small_png_is_not_bloated(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = _png_bytes((32, 32), (20, 40, 60, 255))
            out = prepare_image(payload, Path(tmp) / 'image-0')
            self.assertLessEqual(out.stat().st_size, len(payload))

    def test_alpha_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Image.new('RGBA', (32, 32), (255, 0, 0, 255))
            image.putpixel((0, 0), (0, 0, 0, 0))
            buffer = io.BytesIO()
            image.save(buffer, format='PNG')
            out = prepare_image(buffer.getvalue(), Path(tmp) / 'image-0')
            with Image.open(out) as prepared:
                rgba = prepared.convert('RGBA')
                self.assertEqual(rgba.getpixel((0, 0))[3], 0)
                self.assertEqual(rgba.getpixel((1, 1))[3], 255)

    def test_accepts_bytes_and_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = _png_bytes((48, 24))
            source = Path(tmp) / 'input.png'
            source.write_bytes(payload)
            from_bytes = prepare_image(payload, Path(tmp) / 'from-bytes')
            from_path = prepare_image(source, Path(tmp) / 'from-path')
            self.assertTrue(from_bytes.is_file())
            self.assertTrue(from_path.is_file())

    def test_invalid_image_raises_value_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                prepare_image(b'not an image', Path(tmp) / 'bad')


if __name__ == '__main__':
    unittest.main()
