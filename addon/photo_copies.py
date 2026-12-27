"""
Screen-sized copies of your own background photos.

A photo straight from a camera has several times the pixels a screen can show, and the browser
keeps every one of them in memory for the top bar, the main screen and the bottom bar: a
48-megapixel photo took about 1.4 GB. So a photo much larger than the screen gets a copy that
just covers it, in user_files/photo_copies, and the pages show that. The photo itself is never
changed, and one that isn't too large (or can't be read here) is shown as it is.

Copies are made one at a time on a thread of their own, and removed when their photo is gone.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading

from aqt import mw
from aqt.qt import QGuiApplication, QImage, QImageIOHandler, QImageReader, QSize, Qt, QTimer

FOLDER_NAME = "photo_copies"
FOLDER = os.path.join(os.path.dirname(__file__), "user_files", FOLDER_NAME)
LEAST = (1920, 1080)        # copies cover at least this much
MARGIN = 1.3                # up to this many times the pixels needed, the photo itself is used
MOST = 300                  # photos looked at in one go

_have = None                # {key: file name} of the copies made
_asked = set()              # keys already looked at or waiting
_busy = False
_want = []                  # full paths to look at first


def _key(path: str) -> str | None:
    """Changes with the photo, so a replaced one gets a new copy."""
    try:
        s = os.stat(path)
    except OSError:
        return None
    return hashlib.sha1(f"{os.path.basename(path)}|{s.st_mtime_ns}|{s.st_size}".encode("utf-8", "replace")).hexdigest()[:16]


def _copies() -> dict:
    global _have
    if _have is None:
        try:
            _have = {f.split("_")[0]: f for f in os.listdir(FOLDER) if f.endswith((".jpg", ".png")) and "_" in f}
        except OSError:
            _have = {}
    return _have


def lookup(path: str) -> str | None:
    """The file name of this photo's copy, if it has one. If not, it's looked at soon."""
    key = _key(path)
    if key is None:
        return None
    name = _copies().get(key)
    if name and os.path.exists(os.path.join(FOLDER, name)):
        return name
    if key not in _asked:
        _asked.add(key)
        _want.append(path)
        QTimer.singleShot(1500, start)
    return None


def _screen() -> tuple[int, int]:
    """The pixels a photo has to cover: the largest screen here (either way up on a phone)."""
    w, h = LEAST
    for s in QGuiApplication.screens():
        g, r = s.size(), s.devicePixelRatio()
        a, b = round(g.width() * r), round(g.height() * r)
        if b > a:
            a = b = max(a, b)
        w, h = max(w, a), max(h, b)
    return w, h


def _covers(name: str, need: tuple[int, int]) -> bool:
    """The copy was made for a screen at least this large (its name says)."""
    m = re.search(r"_(\d+)x(\d+)\.", name)
    return bool(m) and int(m[1]) >= need[0] and int(m[2]) >= need[1]


def _remove(name: str) -> None:
    try:
        os.remove(os.path.join(FOLDER, name))
    except OSError:
        pass


def watch() -> None:
    """Once Anki has settled, and when a screen is plugged in: a larger one needs larger copies."""
    from . import background

    def look(*_args):
        if background.uses_folder():
            QTimer.singleShot(3000, start)
    QTimer.singleShot(12000, look)
    QGuiApplication.instance().screenAdded.connect(look)


def start() -> None:
    """Look at the photos asked for, then the rest of the folder, so tomorrow's is ready too."""
    global _busy
    if _busy:
        return
    from . import background
    need = _screen()            # Qt's screens are only for the main thread
    paths = list(dict.fromkeys(_want + [os.path.join(background.FOLDER, f) for f in background.photos()][:MOST]))
    _want.clear()
    _busy = True

    def work():
        global _busy
        try:
            keep = set()
            for p in paths:
                key = _key(p)
                if not key:
                    continue
                keep.add(key)
                _asked.add(key)
                old = _copies().get(key)
                if old and _covers(old, need) and os.path.exists(os.path.join(FOLDER, old)):
                    continue
                name = make(p, key, need)
                if name:
                    _copies()[key] = name
                    mw.taskman.run_on_main(lambda p=p, name=name: background.use_copy(p, name))
                elif old:
                    _copies().pop(key, None)
                if old and old != name:         # made for a smaller screen
                    _remove(old)
            if len(paths) < MOST:
                for key, name in list(_copies().items()):
                    if key not in keep:
                        _copies().pop(key, None)
                        _remove(name)
        except Exception:
            pass
        finally:
            _busy = False

    threading.Thread(target=work, name="elemental-photo-copies", daemon=True).start()


def make(path: str, key: str, need: tuple[int, int]) -> str | None:
    """Make the copy; None if the photo is fine as it is."""
    r = QImageReader(path)
    r.setAutoTransform(True)                # a photo taken sideways, as the browser shows it
    size = r.size()
    if not size.isValid() or r.imageCount() > 1:        # unreadable here, or it moves
        return None
    turned = bool(r.transformation().value & QImageIOHandler.Transformation.TransformationRotate90.value)
    shown = size.transposed() if turned else size
    fit = shown.scaled(QSize(*need), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
    if shown.width() * shown.height() <= MARGIN * fit.width() * fit.height():
        return None
    r.setScaledSize(fit.transposed() if turned else fit)
    img = r.read()
    if img.isNull():
        return None
    clear = img.hasAlphaChannel()
    if clear and img.format() != QImage.Format.Format_ARGB32:
        img = img.convertToFormat(QImage.Format.Format_ARGB32)
    os.makedirs(FOLDER, exist_ok=True)
    name = f"{key}_{need[0]}x{need[1]}.{'png' if clear else 'jpg'}"
    part = os.path.join(FOLDER, name + ".part")
    if not img.save(part, "PNG" if clear else "JPG", -1 if clear else 93):
        _remove(name + ".part")
        return None
    os.replace(part, os.path.join(FOLDER, name))
    return name
