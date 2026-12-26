"""
Photo themes that are downloaded instead of shipped with the add-on (Settings → Theme).

A pack's colors and picture times ship in builtin_backgrounds/<key>.json, in the format of
a personal photo theme (themes.py), with a small <key>_preview.webp for its card. Only the
pictures are downloaded: one zip, checked against its SHA-256 here, unpacked into
user_files/theme_photos (which survives updates). Nothing is downloaded until its card is
clicked. A pack with all its pictures there is an ordinary photo theme.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile

from . import themes

from . import lang
from .lang import num, tx, txn

_HERE = os.path.dirname(os.path.abspath(__file__))
_SHIPPED = os.path.join(_HERE, "builtin_backgrounds")
_TMP = os.path.join(_HERE, "user_files", "theme_download")
_BEFORE = os.path.join(_HERE, "user_files", "theme_before.json")
PACKS = {
    "earth_us": {
        "url": "https://github.com/ger1atric/elemental/releases/download/themes/earth_us_1.zip",
        "size": 34445794,
        "sha256": "288a21ac32a2ccf9974dc3485827d34d287eb60ae2855862c4cabaccbb29f12c",
        "credit": "NOAA",
        "credit_full": tx("Images: NOAA / NESDIS Center for Satellite Applications and Research. Cropped and resized."),
    },
}
# themes whose pictures can be deleted again in Settings: these and the Mac wallpapers
def removable(key: str) -> bool:
    return key in PACKS or bool((themes.THEMES.get(key) or {}).get("mac"))


LOOK = ("heatmap_theme", "background_source", "background_enabled")
OFFLINE = tx("Couldn't download. Check your connection.")
MISSING = tx("Couldn't download. Try again later.")
UNSAVED = tx("Couldn't save the pictures.")

# the one download at a time: s = "" | "get" | "error"
state = {"key": None, "s": "", "got": 0, "err": ""}
_stop = None            # the running download's: set to cancel it
_defs = {}


class _Cancelled(Exception):
    pass


def definition(key: str) -> dict:
    if key not in _defs:
        with open(os.path.join(_SHIPPED, key + ".json"), encoding="utf-8") as f:
            _defs[key] = json.load(f)
    return _defs[key]


def preview(key: str) -> str:
    return os.path.join(_SHIPPED, key + "_preview.webp")


def files(key: str) -> list[str]:
    t = definition(key)
    return sorted({t["photo"], *(f for f, _kind, _x in t["frames"])})


def mb(key: str, n: int | None = None) -> int:
    return round((PACKS[key]["size"] if n is None else n) / 1e6)


def _here(key: str) -> bool:
    return all(os.path.isfile(os.path.join(themes.PERSONAL_PHOTOS, f)) for f in files(key))


def load() -> None:
    """At startup: add the downloaded packs to the themes."""
    for key in PACKS:
        try:
            if key not in themes.THEMES and _here(key):
                themes.add_photo_theme(key, definition(key), pack=True)
        except Exception:
            continue


def offered() -> list[str]:
    """Packs to show as a download: not here yet (nor a personal theme with the same key)."""
    out = []
    for key in PACKS:
        try:
            if key not in themes.THEMES and definition(key) and os.path.isfile(preview(key)):
                out.append(key)
        except Exception:
            continue
    return out


def downloaded(key: str) -> bool:
    return key in PACKS and bool((themes.THEMES.get(key) or {}).get("pack"))


def busy(key: str | None = None) -> bool:
    return state["s"] == "get" and key in (None, state["key"])


def failed(key: str) -> bool:
    return state["s"] == "error" and state["key"] == key


def forget_error() -> None:
    if state["s"] == "error":
        state.update(key=None, s="", err="")


# ──────────────────────────────────────────────────────────────
# Download
def start(key: str) -> None:
    """Download and unpack in the background; the theme is added on the main thread."""
    global _stop
    if key not in PACKS or key in themes.THEMES or busy():
        return
    if _stop is None:                   # left by a download that Anki closed on
        shutil.rmtree(_TMP, ignore_errors=True)
    _stop = threading.Event()
    state.update(key=key, s="get", got=0, err="")
    threading.Thread(target=_run, args=(key, _stop), name="elemental-theme-download", daemon=True).start()


def cancel() -> None:
    if busy():
        _stop.set()
        state.update(key=None, s="", got=0)


def _fetch(key: str, dest: str, stop) -> None:
    from .ai_search import _UA, _ssl
    pack, h, got = PACKS[key], hashlib.sha256(), 0
    req = urllib.request.Request(pack["url"], headers=_UA)
    with urllib.request.urlopen(req, timeout=20, context=_ssl()) as r, open(dest, "wb") as f:
        while True:
            if stop.is_set():
                raise _Cancelled()
            chunk = r.read(1 << 16)
            if not chunk:
                break
            got += len(chunk)
            if got > pack["size"]:
                break
            f.write(chunk)
            h.update(chunk)
            if not stop.is_set():
                state["got"] = got
    if h.hexdigest() != pack["sha256"]:
        raise ValueError("checksum")


def _unpack(key: str, path: str, stop) -> None:
    """The pack's own pictures, by name; anything else in the zip is ignored."""
    names = files(key)
    out = os.path.dirname(path)
    with zipfile.ZipFile(path) as z:
        for name in names:
            with z.open(name) as src, open(os.path.join(out, name), "wb") as dst:
                shutil.copyfileobj(src, dst)
    if stop.is_set():
        raise _Cancelled()
    os.makedirs(themes.PERSONAL_PHOTOS, exist_ok=True)
    for name in names:
        os.replace(os.path.join(out, name), os.path.join(themes.PERSONAL_PHOTOS, name))


def _run(key: str, stop) -> None:
    err, tmp = UNSAVED, None
    try:
        os.makedirs(_TMP, exist_ok=True)
        tmp = tempfile.mkdtemp(dir=_TMP)
        path = os.path.join(tmp, "pack.zip")
        try:
            _fetch(key, path, stop)
        except _Cancelled:
            raise
        except (urllib.error.HTTPError, ValueError):    # not there, or not the file it should be
            err = MISSING
            raise
        except Exception:
            err = OFFLINE
            raise
        _unpack(key, path, stop)
        from aqt import mw
        mw.taskman.run_on_main(lambda: _finish(key))
    except _Cancelled:
        pass
    except Exception:
        if not stop.is_set():
            state.update(s="error", err=err)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        try:
            os.rmdir(_TMP)              # empty unless another download has started
        except OSError:
            pass


def _finish(key: str) -> None:
    load()
    if state["key"] == key:
        state.update(key=None, s="", got=0) if key in themes.THEMES else state.update(s="error", err=UNSAVED)


# ──────────────────────────────────────────────────────────────
# Remove
def remember(old: dict, new: dict) -> None:
    """On Save: keep the look a removable theme replaces, to go back to if it's removed."""
    if removable(new.get("heatmap_theme")) and not removable(old.get("heatmap_theme")):
        try:
            os.makedirs(os.path.dirname(_BEFORE), exist_ok=True)
            with open(_BEFORE, "w", encoding="utf-8") as f:
                json.dump({k: old.get(k) for k in LOOK}, f)
        except OSError:
            pass


def look_before() -> dict:
    """The theme and background in use before the pack, or a built-in photo theme's."""
    try:
        with open(_BEFORE, encoding="utf-8") as f:
            look = json.load(f)
        if (look["heatmap_theme"] == themes.CUSTOM or look["heatmap_theme"] in themes.THEMES) \
                and not removable(look["heatmap_theme"]) and not removable(str(look["background_source"]).split(":")[-1]):
            return {k: look[k] for k in LOOK}
    except Exception:
        pass
    return {"heatmap_theme": "rolling_hills", "background_source": "builtin:rolling_hills", "background_enabled": True}


def in_use(key: str, conf: dict) -> bool:
    return conf.get("heatmap_theme") == key or conf.get("background_source") == f"builtin:{key}"


def remove(key: str) -> None:
    """Delete a pack's pictures. Anything using it should be moved off it first."""
    if not downloaded(key):
        return
    themes.THEMES.pop(key, None)
    themes.PERSONAL.pop(key, None)
    for name in files(key):
        try:
            os.remove(os.path.join(themes.PERSONAL_PHOTOS, name))
        except OSError:
            pass
