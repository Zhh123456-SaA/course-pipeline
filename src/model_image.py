'''Prepare staged images for the Codex subscription bridge.

The source image is never modified.
'''

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

MAX_SIDE = 1600
JPEG_SIZE_THRESHOLD = 160 * 1024
Source = bytes | bytearray | str | os.PathLike[str]


def base64_size(byte_count: int) -> int:
    '''Return the exact number of base64 characters for byte_count bytes.'''
    if byte_count < 0:
        raise ValueError('byte_count must be non-negative')
    return 4 * ((byte_count + 2) // 3)


def _has_alpha(image: Image.Image) -> bool:
    return image.mode in {'RGBA', 'LA', 'RGBa', 'La', 'PA'} or 'transparency' in image.info


def _to_rgb_or_rgba(image: Image.Image) -> Image.Image:
    if _has_alpha(image):
        return image.convert('RGBA')
    return image if image.mode in {'1', 'L', 'RGB'} else image.convert('RGB')


def _fit(image: Image.Image) -> Image.Image:
    width, height = image.size
    longest = max(width, height)
    if longest <= MAX_SIDE:
        return image
    scale = MAX_SIDE / float(longest)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    return image.resize(size, Image.Resampling.LANCZOS)


def _encode(image: Image.Image, format: str, **options) -> bytes:
    target = BytesIO()
    image.save(target, format=format, optimize=True, **options)
    return target.getvalue()


def prepare_image(source: Source, target_stem: str | os.PathLike[str]) -> Path:
    """Stage a smaller image for the request while preserving the source."""
    path = None if isinstance(source, (bytes, bytearray)) else Path(source)
    try:
        raw = bytes(source) if path is None else path.read_bytes()
        with Image.open(BytesIO(raw)) as opened:
            orientation = opened.getexif().get(274, 1)
            original_format = opened.format
            image = _fit(_to_rgb_or_rgba(ImageOps.exif_transpose(opened)))
            png = _encode(image, 'PNG')
            candidates = [(png, '.png')]
            if original_format in {'PNG', 'JPEG'} and orientation == 1 and image.size == opened.size:
                candidates.append((raw, '.jpg' if original_format == 'JPEG' else '.png'))
            if image.mode in {'L', 'RGB'} and min(len(data) for data, _ in candidates) > JPEG_SIZE_THRESHOLD:
                candidates.append((_encode(image, 'JPEG', quality=90, subsampling=0), '.jpg'))
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError('图片无法读取') from exc
    data, suffix = min(candidates, key=lambda item: len(item[0]))
    target = Path(target_stem).with_suffix(suffix)
    if path is not None and target.resolve() == path.resolve():
        raise ValueError('不能覆盖原始图片')
    target.write_bytes(data)
    return target
