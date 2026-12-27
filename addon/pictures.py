"""
Pictures Qt can't read.

Kioku's Qt comes without WebP, which every photo here is. Pages still show them, but anything
Qt draws itself (the theme cards, the photo behind the top bar) came out empty. This is asked
only after Qt has failed: small JPEG copies of the add-on's own photos, or else iOS or macOS
reads the file. Where Qt can read WebP, nothing here runs.
"""

from __future__ import annotations

import os
import sys

from aqt.qt import QImage, QImageReader, QRect, QSize, Qt

SMALL = "small"         # builtin_backgrounds/small: the same photos, 540 wide
SMALL_W = 640           # and good enough for anything up to this wide


def read(path: str, w: int = 0, h: int = 0, x: float = .5, y: float = .5, rows: int = 0) -> QImage | None:
    """The picture covering w x h (its own size if they're left out), lined up x and y of the
    way across and down, as CSS cover does. rows: only that many from the top."""
    if not path or not os.path.exists(path):
        return None
    if w and w <= SMALL_W and h <= SMALL_W:
        img = _small(path, w, h, x, y, rows)
        if img is not None:
            return img
    if sys.platform in ("ios", "darwin"):
        try:
            from . import mac_images
            raw, w2, h2 = mac_images.part(path, w, h, x, y, rows)
            return QImage(raw, w2, h2, w2 * 4, QImage.Format.Format_RGB32).copy()
        except Exception:
            pass
    return _small(path, w, h, x, y, rows)


def _small(path: str, w: int, h: int, x: float, y: float, rows: int) -> QImage | None:
    stem = os.path.splitext(os.path.basename(path))[0]
    folder = os.path.dirname(path)
    if os.path.basename(folder) == "photos":        # one that was downloaded (photo_packs)
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "builtin_backgrounds")
    r = QImageReader(os.path.join(folder, SMALL, stem + ".jpg"))
    size = r.size()
    if not size.isValid():
        return None
    if w:
        full = size.scaled(QSize(w, h), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        r.setScaledSize(full)
        r.setScaledClipRect(QRect(round((full.width() - w) * x), round((full.height() - h) * y), w, rows or h))
    img = r.read()
    return None if img.isNull() else img
