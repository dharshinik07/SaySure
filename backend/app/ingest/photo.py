"""G9: clean up phone photos of paper agreements before OCR.

1. Auto-crop: find the bright paper against a darker table or background.
2. Deskew: try small angles and keep the one where text lines are sharpest
   (the projection-profile method: row sums vary most when lines are level).
Large 90/180-degree turns are handled separately by Tesseract's orientation check.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageOps


def auto_crop(img: Image.Image) -> Image.Image:
    g = np.asarray(img.convert("L"), dtype=np.uint8)
    h, w = g.shape
    bright = g > max(150, int(np.percentile(g, 60)) - 20)
    rows = np.where(bright.mean(axis=1) > 0.5)[0]
    cols = np.where(bright.mean(axis=0) > 0.5)[0]
    if len(rows) < h * 0.3 or len(cols) < w * 0.3:
        return img  # no clear paper edge: leave as is
    top, bottom, left, right = rows[0], rows[-1], cols[0], cols[-1]
    if (bottom - top) * (right - left) > 0.97 * h * w:
        return img  # already just the page
    pad = int(0.01 * max(h, w))
    return img.crop((max(0, left - pad), max(0, top - pad), min(w, right + pad), min(h, bottom + pad)))


def whiten_background(img: Image.Image) -> Image.Image:
    """Paint the table/background (connected to the image corners) white, so only
    the page's own text counts as ink."""
    g = img.convert("L")
    w, h = g.size
    for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if g.getpixel(xy) < 200:
            ImageDraw.floodfill(g, xy, 255, thresh=70)
    return g


def find_skew(img: Image.Image, max_angle: float = 8.0, step: float = 0.5) -> float:
    small = whiten_background(img)
    small.thumbnail((900, 900))
    ink = small.point(lambda p: 255 if p < 128 else 0)  # text as white on black for rotation
    best, best_score = 0.0, -1.0
    a = -max_angle
    while a <= max_angle + 1e-9:
        rot = np.asarray(ink.rotate(a, resample=Image.BILINEAR, expand=False, fillcolor=0), dtype=np.float32)
        score = float(np.var(rot.sum(axis=1)))
        if score > best_score:
            best, best_score = a, score
        a += step
    return best


def clean_photo(img: Image.Image) -> Image.Image:
    img = ImageOps.exif_transpose(img).convert("RGB")
    img = auto_crop(img)
    angle = find_skew(img)
    img = whiten_background(img).convert("RGB")
    if abs(angle) >= 0.5:
        img = img.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
    return img
