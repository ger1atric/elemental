"""
Photos that are downloaded instead of shipped with the add-on (Settings → Theme).

Two kinds, both from the add-on's own release on GitHub, each checked against its SHA-256 here:
- PHOTOS: the built-in photos (background.BUILTIN), one file each, kept in user_files/photos. Only
  Rolling Hills, the look of a new install, ships whole. The rest ship as the small copies in
  builtin_backgrounds/small, for their cards and to stand in while the real one is on its way.
- PACKS: themes with many pictures. Colors and picture times ship in builtin_backgrounds/<key>.json,
  in the format of a personal photo theme (themes.py), with a small <key>_preview.webp for the card.
  One zip, unpacked into user_files/theme_photos. With all its pictures there it's an ordinary theme.

user_files survives updates. A download starts when its card is clicked, and by itself only for a
photo that's already in use: after the update that took the photos out of the add-on, or when a
synced theme comes from another device. What was removed here isn't fetched again for a theme's turn.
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
_RELEASE = "https://github.com/ger1atric/elemental/releases/download/themes/"
PACKS = {
    "earth_us": {
        "file": "earth_us_1.zip",
        "size": 34445794,
        "sha256": "288a21ac32a2ccf9974dc3485827d34d287eb60ae2855862c4cabaccbb29f12c",
        "credit": "NOAA",
        "credit_full": tx("Images: NOAA / NESDIS Center for Satellite Applications and Research. Cropped and resized."),
    },
}
PHOTOS = {              # stem: (bytes, SHA-256) of <stem>_1.webp
    "highland_mist": (343520, "0e8add36111b048bbcdc1adf508417fe5125c638c99f4686e8b8c505e72555af"),
    "forest_trail": (789922, "16242732cb2c9036e56971d44c78df219679bb8d0d30ad429fa8411dde376494"),
    "starlight": (567816, "efa43f83fb6cabc5ff039468dbe8770b00ce4b2a9abf41bf3e7e7c6fe2a40d1d"),
    "na_pali": (399982, "26a9d5f5b7803094afffc96cc12976abd86f82eb538629b03e6bb521b5cead93"),
    "wanaka_dusk": (77074, "1fb07f8eec0a9e5f037cb9f0267298f716a9c057c2d58995e129fbd1cd924851"),
    "antelope_canyon": (232678, "1f42be2888e97cb872246b2fd41a01d779b1dfd25e6c59509a90078c0f259cd5"),
    "moraine_lake": (249050, "2d70b860a3dedc79930ba173befa8b153ac4813eec40fa3a1c70471473912643"),
    "glenfinnan": (604122, "470df98df8739e393c04087ebd45b02dbac40673c0bdde5786a8c33c54ab6d45"),
    "yosemite_snow": (710498, "d457b78283e4dbbdfb0267f917ef68bb713a2f208c00109ce51d482d543c896f"),
    "mount_fuji": (326768, "662076992dc848109927cfefc7bf7fd581706a76cabe6c29aa4d3a1f83af7c95"),
    "golden_gate": (286412, "60b2e6686c50ed7e882f2650f0fbedc959ac4372b6df6633894145ecd9155bb6"),
    "poppy_field": (180236, "16d69684980888b2bf995d7329e723e53eb1f88b3a1cbb4b5db038c881a4e8bf"),
    "dusk": (101396, "320b8e723efe4292ce4dac18f58bddf3811baaa1dd936034a985cdc534bda36e"),
    "glacier_lagoon": (247358, "0a3c605ca8311493a8e72c84ff9637936d4d5548d3f1a078c7fa13f5f9db9a42"),
    "black_sand": (280554, "5f2124378160ef37a1f2182aa9631b95f4b315ba8aa313ed4103d1eb6a53f303"),
    "coast": (295062, "b56d885c74fc27a5bd097f043611fde6eb04b47c62df807e3802ad298d11d702"),
    "waterfall": (258954, "b6eed4737f4166290464c8529fb3ccf99f3d88cfc4538e843fb9acf10ed815ea"),
    "canyon": (490598, "169bcdf34cef5747c0921e7fb384d36888b79450782c47ec1788eff1f23ac3d4"),
}
PHOTO_DIR = os.path.join(_HERE, "user_files", "photos")
_STATE = os.path.join(_HERE, "user_files", "photos.json")   # {"want": [...], "removed": [...]}


# themes with their own way back when they're deleted: these and the Mac wallpapers
def removable(key: str) -> bool:
    return key in PACKS or bool((themes.THEMES.get(key) or {}).get("mac"))


LOOK = ("heatmap_theme", "background_source", "background_enabled")
OFFLINE = tx("Couldn't download. Check your connection.")
MISSING = tx("Couldn't download. Try again later.")
UNSAVED = tx("Couldn't save the pictures.")

# the download under way ("key", bytes "got"); _queue: the keys waiting; _errors: what went wrong, by key
state = {"key": None, "got": 0}
_queue = []
_errors = {}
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


def size(key: str) -> int:
    return PHOTOS[key][0] if key in PHOTOS else PACKS[key]["size"]


def mb_text(n: int) -> str:
    """Bytes as MB: 34, or 0.4 for a small one."""
    return num(round(n / 1e6)) if n >= 9.5e6 else lang.dec(f"{max(n, 5e4) / 1e6:.1f}" if n else "0")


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


def photo_file(stem: str) -> str:
    return os.path.join(PHOTO_DIR, stem + ".webp")


def here(key: str) -> bool:
    """Its pictures are on this computer."""
    if key in PACKS:
        return downloaded(key)
    from . import background
    return background.builtin_file(key) is not None


def usable(key: str) -> bool:
    """A theme or photo that can be shown here: it's here, or it can be fetched and wasn't removed."""
    return key not in PHOTOS or here(key) or key not in _saved()["removed"]


def can_remove(key: str) -> bool:
    return downloaded(key) or (key in PHOTOS and os.path.isfile(photo_file(key)))


def took(key: str) -> int:
    """The bytes a download takes up here."""
    paths = [photo_file(key)] if key in PHOTOS else [os.path.join(themes.PERSONAL_PHOTOS, f) for f in files(key)]
    return sum(os.path.getsize(p) for p in paths if os.path.isfile(p))


# ──────────────────────────────────────────────────────────────
# What's wanted, and what was removed
def _saved() -> dict:
    out = {"want": [], "removed": []}
    try:
        with open(_STATE, encoding="utf-8") as f:
            st = json.load(f)
        out.update({k: [x for x in st[k] if x in PHOTOS] for k in out if isinstance(st.get(k), list)})
    except Exception:
        pass
    return out


def _save(st: dict) -> None:
    try:
        os.makedirs(os.path.dirname(_STATE), exist_ok=True)
        with open(_STATE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(st, f)
        os.replace(_STATE + ".tmp", _STATE)
    except OSError:
        pass


def in_use(conf: dict) -> str | None:
    """The photo that's the background now, if it's one of these."""
    src = str(conf.get("background_source") or "")
    stem = src[len("builtin:"):] if src.startswith("builtin:") else ""
    return stem if conf.get("background_enabled") and stem in PHOTOS else None


def pending() -> list[str]:
    """On its way without being asked for: what an update took away."""
    return [k for k in _saved()["want"] if not here(k)]


def moved_out(conf: dict) -> None:
    """Once, the first time this version runs: the photos that were in the add-on and in use (the
    background, and the themes that take turns) are to come back. Before Settings are written."""
    if os.path.exists(_STATE):
        return
    for key in PHOTOS:                  # copied over an older version by hand: its photos are still here
        old = os.path.join(_SHIPPED, key + ".webp")
        try:
            if os.path.isfile(old):
                os.makedirs(PHOTO_DIR, exist_ok=True)
                os.replace(old, photo_file(key))
        except OSError:
            continue
    from . import theme_rotation
    want = [in_use(conf)]
    if theme_rotation._cfg(conf)["theme_rotation"] != "off":
        kind = theme_rotation._cfg(conf)["theme_rotation_pool"]
        chosen = theme_rotation._cfg(conf)["theme_rotation_themes"] or []
        want += [t["photo"] for k, t in themes.THEMES.items() if t.get("photo") and (kind != "chosen" or k in chosen)]
    _save({"want": [k for k in dict.fromkeys(want) if k in PHOTOS and not here(k)], "removed": []})


def ensure(conf: dict) -> None:
    """Fetch what's in use but not here. Asked at startup, after a sync, and when the theme changes, so
    one that failed (no connection) is tried again."""
    st, now = _saved(), in_use(conf)
    for key in dict.fromkeys([now, *st["want"]]):
        if key in PHOTOS and not here(key) and not busy(key):
            start(key)
    left = [k for k in st["want"] if not here(k)]
    if left != st["want"]:
        _save({**_saved(), "want": left})


# ──────────────────────────────────────────────────────────────
# Download: one at a time, in the order they were clicked
def busy(key: str | None = None) -> bool:
    """Downloading or waiting its turn (any, without a key)."""
    return state["key"] is not None or bool(_queue) if key is None else key == state["key"] or key in _queue


def waiting(key: str) -> bool:
    return key in _queue


def failed(key: str) -> bool:
    return key in _errors


def error(key: str | None = None) -> str:
    return _errors.get(key, "") if key else next(iter(_errors.values()), "")


def forget_error() -> None:
    _errors.clear()


def start(key: str) -> None:
    """Download in the background; what's new is put to use on the main thread."""
    if (key not in PHOTOS and key not in PACKS) or here(key) or busy(key):
        return
    _errors.pop(key, None)
    st = _saved()
    if key in st["removed"]:
        _save({**st, "removed": [k for k in st["removed"] if k != key]})
    _queue.append(key)
    _next()


def _next() -> None:
    global _stop
    if state["key"] is not None or not _queue:
        return
    if _stop is None:                   # left by a download that Anki closed on
        shutil.rmtree(_TMP, ignore_errors=True)
    _stop = threading.Event()
    state.update(key=_queue.pop(0), got=0)
    threading.Thread(target=_run, args=(state["key"], _stop), name="elemental-theme-download", daemon=True).start()


def cancel(key: str) -> None:
    if key in _queue:
        _queue.remove(key)
    elif key == state["key"]:
        _stop.set()
        state.update(key=None, got=0)
        _next()
    st = _saved()
    if key in st["want"]:
        _save({**st, "want": [k for k in st["want"] if k != key]})


def _fetch(key: str, dest: str, stop) -> None:
    from .ai_search import _UA, _ssl
    h, got, most = hashlib.sha256(), 0, size(key)
    name, sha = (f"{key}_1.webp", PHOTOS[key][1]) if key in PHOTOS else (PACKS[key]["file"], PACKS[key]["sha256"])
    req = urllib.request.Request(_RELEASE + name, headers=_UA)
    with urllib.request.urlopen(req, timeout=20, context=_ssl()) as r, open(dest, "wb") as f:
        while True:
            if stop.is_set():
                raise _Cancelled()
            chunk = r.read(1 << 16)
            if not chunk:
                break
            got += len(chunk)
            if got > most:
                break
            f.write(chunk)
            h.update(chunk)
            if not stop.is_set():
                state["got"] = got
    if h.hexdigest() != sha:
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
        if key in PHOTOS:
            os.makedirs(PHOTO_DIR, exist_ok=True)
            os.replace(path, photo_file(key))
        else:
            _unpack(key, path, stop)
        err = ""
    except _Cancelled:
        pass
    except Exception:
        pass
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        try:
            os.rmdir(_TMP)              # empty unless another download has started
        except OSError:
            pass
        from aqt import mw
        mw.taskman.run_on_main(lambda: _finish(key, err, stop))


def _finish(key: str, err: str, stop) -> None:
    if key in PACKS:
        load()
    if stop.is_set():                   # canceled; if it was here by then, it stays
        return
    if err or not here(key):
        _errors[key] = err or UNSAVED
    state.update(key=None, got=0)
    if key in PHOTOS and here(key):
        from . import background
        background.arrived(key)
    _next()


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
        src = str(look["background_source"])
        if src.startswith("builtin:") and src[len("builtin:"):] in PHOTOS and not here(src[len("builtin:"):]):
            raise ValueError("its photo was removed")
        if (look["heatmap_theme"] == themes.CUSTOM or look["heatmap_theme"] in themes.THEMES) \
                and not removable(look["heatmap_theme"]) and not removable(str(look["background_source"]).split(":")[-1]):
            return {k: look[k] for k in LOOK}
    except Exception:
        pass
    return {"heatmap_theme": "rolling_hills", "background_source": "builtin:rolling_hills", "background_enabled": True}


def used_by(key: str, conf: dict) -> bool:
    return conf.get("heatmap_theme") == key or conf.get("background_source") == f"builtin:{key}"


def remove(key: str) -> None:
    """Delete a download. Anything using it should be moved off it first."""
    if not can_remove(key):
        return
    names = [photo_file(key)] if key in PHOTOS else [os.path.join(themes.PERSONAL_PHOTOS, f) for f in files(key)]
    if key in PACKS:
        themes.THEMES.pop(key, None)
        themes.PERSONAL.pop(key, None)
    for path in names:
        try:
            os.remove(path)
        except OSError:
            pass
    if key in PHOTOS:
        st = _saved()
        _save({"want": [k for k in st["want"] if k != key], "removed": sorted({*st["removed"], key})})
