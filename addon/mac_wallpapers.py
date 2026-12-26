"""
Photo themes made from the dynamic wallpapers already on this Mac (Settings → Theme → From
your Mac). Nothing of Apple's ships with the add-on or is downloaded by it: the wallpapers
macOS has are listed, and picking one saves smaller copies of its pictures for the
background in user_files/theme_photos, with its colors and times in user_files/mac_themes.json.
From then on it's an ordinary photo theme, which works even if macOS moves or removes the
original. Any other .heic dynamic wallpaper can be added from a file.

One that only has a light and a dark picture gets a few more in between, where the sky
changes before the ground (an even fade of the two turns gray halfway). Tahoe is four of
macOS's video wallpapers, one view at four times of day: a still is taken from each.

macOS keeps only a small preview of most wallpapers until one is chosen in System Settings.
Nothing here changes the desktop or System Settings.
"""

from __future__ import annotations

import colorsys
import ctypes
import glob
import json
import math
import os
import plistlib
import re
import shutil
import sys
import tempfile
import threading
import time

from . import sky, themes

from . import lang
from .lang import num, tx, txn

ON = sys.platform == "darwin"
_USER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files")
_FILE = os.path.join(_USER, "mac_themes.json")
_TMP = os.path.join(_USER, "theme_import")
_TMP2 = os.path.join(_USER, "theme_import2")        # for finish_old
SYSTEM = "/System/Library/Desktop Pictures"
FOLDERS = [SYSTEM, "/Library/Desktop Pictures",
           os.path.expanduser("~/Library/Application Support/com.apple.mobileAssetDesktop")]
ASSETS = "/System/Library/AssetsV2/com_apple_MobileAsset_DesktopPicture"
SIZE = (3072, 2048)
PREFIX = "mac_"

# Wallpapers to offer, by macOS's own names, with the hues (OKLCH degrees) of their theme's
# heatmap and of today's outline. The rest of each palette comes from palette().
KNOWN = {
    "Catalina": (250, 46), "Big Sur": (147, 55), "Mojave": (65, 251),
    "The Desert": (300, 60), "The Lake": (165, 40), "The Cliffs": (275, 70), "The Beach": (200, 32),
    "Dome": (45, 235), "Valley": (33, 222), "Peak": (58, 228), "Tree": (225, 75),
    "Monterey Graphic": (320, 262), "Ventura Graphic": (55, 265), "Big Sur Graphic": (18, 285),
    "Sonoma": (130, 280), "Solar Gradients": (268, 70), "Tahoe": (205, 15),
}
# Made of several video wallpapers of one view: (macOS's name, file), when each shows (as
# mac_images.frames), and the second to take the still at. The camera moves slowly, in step
# in all of them, so the same second lines up.
SETS = {
    "Tahoe": {
        "parts": (("Tahoe Morning", "B2FC91ED-6891-4DEB-85A1-268B2B4160B6"), ("Tahoe Day", "4C108785-A7BA-422E-9C79-B0129F1D5550"),
                  ("Tahoe Evening", "52ACB9B8-75FC-4516-BC60-4550CFF3B661"), ("Tahoe Night", "CF6347E2-4F81-4410-8892-4830991B6C5A")),
        "frames": ((3, "rise", -1.4), (0, "rise", -0.35), (0, "rise", 0.15), (1, "rise", 1.7),
                   (1, "set", -1.5), (2, "set", 0.2), (2, "set", 0.7), (3, "set", 1.7)),
        "at": 24.4, "size": (3640, 2048), "card": 1,
    },
}
VIDEOS = [os.path.expanduser("~/Library/Application Support/com.apple.wallpaper/aerials"),
          "/Library/Application Support/com.apple.idleassetsd/Customer"]
STEPS = 5               # pictures in between, for one with only two
UNREADABLE = tx("Couldn't read this wallpaper.")
NOT_DYNAMIC = tx("That isn't a dynamic wallpaper.")
UNSAVED = tx("Couldn't save the pictures.")

# the one being made at a time: s = "" | "get" | "error"
state = {"key": None, "name": "", "s": "", "done": 0, "total": 0, "err": ""}


# ──────────────────────────────────────────────────────────────
# Colors
def _color(L: float, c: float, h: float) -> str:
    a = math.radians(h)
    return themes._from_oklab(L, c * math.cos(a), c * math.sin(a))


def palette(base: float, today: float) -> dict:
    """{"light": …, "dark": …} for a theme file, from two hues. Lightness and strength are
    the built-in photo themes' averages, so these read the same way."""
    hues = {"reviews": 250, "time": 58, "studied": 305, "retention": 87, "fsrs": 180, "time_view": 58,
            "new_view": 180, "new": 254, "learn": 22, "due": 82, "filtered": 215, "shade": 312,
            "base": base, "today": today, "forecast": base, "empty": base, "fcast": base}
    light = {"base": (.58, .125), "today": (.57, .12), "forecast": (.86, .016), "empty": (.94, .011),
             "reviews": (.54, .10), "time": (.63, .115), "studied": (.57, .098), "retention": (.71, .12),
             "fcast": (.73, .024), "fsrs": (.59, .085), "time_view": (.63, .115), "new_view": (.58, .09),
             "new": (.57, .15), "learn": (.59, .18), "due": (.67, .137), "filtered": (.60, .087), "shade": (.57, .10)}
    dark = {"base": (.76, .125), "today": (.80, .10), "forecast": (.37, .024), "empty": (.25, .020),
            "reviews": (.77, .087), "time": (.79, .109), "studied": (.77, .085), "retention": (.86, .106),
            "fcast": (.56, .030), "fsrs": (.80, .083), "time_view": (.79, .109), "new_view": (.79, .089),
            "new": (.76, .121), "learn": (.74, .158), "due": (.86, .14), "filtered": (.79, .082), "shade": (.78, .087)}
    return {mode: {f: _color(L, c, hues[f]) for f, (L, c) in table.items()}
            for mode, table in (("light", light), ("dark", dark))}


def _hues(raw: bytes) -> tuple[float, float]:
    """The hues for a wallpaper that isn't in KNOWN: the picture's most common strong color,
    and the strongest one well away from it."""
    weight = [0.0] * 36
    for i in range(0, len(raw), 4):
        b, g, r = raw[i], raw[i + 1], raw[i + 2]
        _h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s * v < .12:
            continue
        _l, x, y = themes._oklab("#%02x%02x%02x" % (r, g, b))
        weight[int(math.degrees(math.atan2(y, x)) % 360 // 10)] += math.hypot(x, y)
    if sum(weight) < len(raw) / 4 * .004:       # next to no color
        return 250.0, 65.0
    near = [weight[i - 1] / 2 + weight[i] + weight[(i + 1) % 36] / 2 for i in range(36)]
    a = max(range(36), key=near.__getitem__)
    far = {i: near[i] for i in range(36) if min((i - a) % 36, (a - i) % 36) >= 8}
    b = max(far, key=far.get)
    if far[b] < near[a] * .08:
        b = (a + 18) % 36
    return a * 10 + 5.0, b * 10 + 5.0


# ──────────────────────────────────────────────────────────────
# What's on this Mac
def key_of(name: str) -> str:
    return PREFIX + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:32]


def _assets() -> dict:
    """{wallpaper: file} for the ones macOS has downloaded."""
    out = {}
    for folder in glob.glob(os.path.join(ASSETS, "*.asset")) + glob.glob(os.path.join(ASSETS, "*", "*.asset")):
        pics = glob.glob(os.path.join(folder, "AssetData", "*.heic")) + \
            glob.glob(os.path.join(folder, "AssetData", "*", "*.heic"))
        if not pics:
            continue
        for p in pics:
            out.setdefault(os.path.splitext(os.path.basename(p))[0], p)
        try:
            with open(os.path.join(folder, "Info.plist"), "rb") as f:
                name = plistlib.load(f)["MobileAssetProperties"]["DesktopPictureID"]
            if name not in out and len(pics) == 1:
                out[name] = pics[0]
        except Exception:
            pass
    return out


def _video(ident: str) -> str:
    for folder in VIDEOS:
        for sub in ("videos", "4KSDR240FPS"):
            path = os.path.join(folder, sub, ident + ".mov")
            if os.path.isfile(path) and os.access(path, os.R_OK):
                return path
    return ""


def missing(key: str) -> list[str]:
    """macOS's names of the wallpapers still needed for this one."""
    name = name_of(key)
    if name in SETS:
        return [n for n, ident in SETS[name]["parts"] if not _video(ident)]
    return [] if name is None or name in files() else [name]


def files() -> dict:
    """{wallpaper: its full file} for those in KNOWN that are on this Mac; for one in SETS,
    all of its files."""
    found = {}
    if ON:
        try:
            assets = _assets()
        except Exception:
            assets = {}
        for name in KNOWN:
            if name in SETS:
                parts = tuple(_video(ident) for _n, ident in SETS[name]["parts"])
                if all(parts):
                    found[name] = parts
                continue
            for path in [os.path.join(d, name + ".heic") for d in FOLDERS] + [assets.get(name, "")]:
                if path and os.path.isfile(path) and os.access(path, os.R_OK):
                    found[name] = path
                    break
    return found


def _small(name: str) -> str:
    """macOS's own preview of a wallpaper."""
    if name in SETS:
        ident = SETS[name]["parts"][SETS[name]["card"]][1]
        return next((p for p in (os.path.join(d, "thumbnails", ident + ".png") for d in VIDEOS) if os.path.isfile(p)), "")
    path = os.path.join(SYSTEM, ".thumbnails", name + ".heic")
    return path if os.path.isfile(path) else ""


def listed() -> list[dict]:
    """The wallpapers for the tab: {"key", "name", "colors"(night), "photo", "here"}. The ones
    ready to use come first. One that's already a photo theme under the same name is left out."""
    if not ON:
        return []
    names = {t["name"] for t in themes.THEMES.values() if t.get("photo") and not t.get("mac")}
    got, saved = files(), _saved()
    out = []
    for name, hues in KNOWN.items():
        key = key_of(name)
        photo = _small(name) or ("" if name in SETS else got.get(name, ""))
        if name in names or not (photo or key in themes.THEMES):
            continue
        out.append({"key": key, "name": name, "photo": photo, "here": name in got or key in themes.THEMES,
                    "pals": palette(*hues)})
    known = {e["key"] for e in out}
    out += [{"key": k, "name": t["name"], "photo": "", "here": True, "pals": saved[k]}
            for k, t in themes.THEMES.items() if t.get("mac") and k not in known and k in saved]
    return sorted(out, key=lambda e: not e["here"])


def name_of(key: str) -> str | None:
    return next((n for n in KNOWN if key_of(n) == key), None)


def ready(key: str) -> bool:
    """Its pictures are saved: an ordinary photo theme."""
    return bool((themes.THEMES.get(key) or {}).get("mac"))


# ──────────────────────────────────────────────────────────────
# Saved themes
def _saved() -> dict:
    try:
        with open(_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write(data: dict) -> None:
    tmp = _FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, _FILE)


def load() -> None:
    """At startup: add the saved ones to the themes."""
    for key, t in _saved().items():
        try:
            themes.add_photo_theme(key, t, mac=True)
        except Exception:
            continue


def remove(key: str) -> None:
    """Delete the saved copies. Anything using the theme should be moved off it first."""
    if not ready(key):
        return
    themes.THEMES.pop(key, None)
    themes.PERSONAL.pop(key, None)
    data = _saved()
    t = data.pop(key, None) or {}
    try:
        _write(data)
    except OSError:
        pass
    for name in {str(f[0]) for f in t.get("frames", [])}:
        if re.fullmatch(re.escape(key) + r"_(\d+|[rsme]\d)\.jpg", name):
            try:
                os.remove(os.path.join(themes.PERSONAL_PHOTOS, name))
            except OSError:
                pass


# ──────────────────────────────────────────────────────────────
# Making one
def busy(key: str | None = None) -> bool:
    return state["s"] == "get" and key in (None, state["key"])


def forget_error() -> None:
    if state["s"] == "error":
        state.update(key=None, s="", err="")


def start(key: str) -> bool:
    """Make a listed wallpaper's theme in the background. False if macOS doesn't have the
    full wallpaper yet."""
    name = name_of(key)
    path = files().get(name) if name else None
    if not path or any(time.time() - os.path.getmtime(p) < 3 for p in ([path] if isinstance(path, str) else path)):
        return False                                                # not here, or still being written
    _begin(key, name, path, KNOWN[name])
    return True


def add_file(path: str) -> str:
    """Make a theme from a wallpaper file. Returns its key."""
    name = re.sub(r"[_\s]+", " ", os.path.splitext(os.path.basename(path))[0]).strip()[:40] or "Wallpaper"
    taken = {t["name"] for t in themes.THEMES.values()}
    if name in KNOWN and name not in taken:
        key = key_of(name)
    else:
        n, first = 2, name
        while name in taken or key_of(name) in themes.THEMES or (name in KNOWN):
            name, n = f"{first} {n}", n + 1
        key = key_of(name)
        if key in (PREFIX, PREFIX.rstrip("_")) or key in themes.THEMES:     # no Latin letters in the name
            n = 1
            while f"{PREFIX}file_{n}" in themes.THEMES:
                n += 1
            key = f"{PREFIX}file_{n}"
    _begin(key, name, path, KNOWN.get(name))
    return key


def _begin(key: str, name: str, path, hues) -> None:
    if not ON or busy() or key in themes.THEMES:
        return
    state.update(key=key, name=name, s="get", done=0, total=0, err="")
    shutil.rmtree(_TMP, ignore_errors=True)         # left by one that Anki closed on
    threading.Thread(target=_run, args=(key, name, path, hues), name="elemental-wallpaper", daemon=True).start()


def _behind() -> None:
    """Run this thread behind whatever else the Mac is doing."""
    try:
        ctypes.CDLL(None).pthread_set_qos_class_self_np(0x11, 0)
    except Exception:
        pass


def _pair(frames: list) -> bool:
    """Only two pictures: night until sunrise, day until sunset."""
    f = [tuple(x) for x in frames]
    return len(f) == 4 and [x[1] for x in f] == ["rise", "rise", "set", "set"] and \
        f[0][0] == f[3][0] != f[1][0] == f[2][0]


def _fill_in(key: str, frames: list, folder: str, out: str, step=lambda: None) -> list:
    """The frames of one that _pair is true for, with the pictures in between added. Those are
    made from the two in folder and saved in out."""
    from . import mac_images as mi
    made = []
    for letter, (a, kind, x), (b, _k, y) in (("m", *frames[:2]), ("e", *frames[2:])):
        made.append([a, kind, x])
        for n in range(1, STEPS + 1):
            part, name = n / (STEPS + 1), f"{key}_{letter}{n}.jpg"
            mi.save_mix(os.path.join(folder, a), os.path.join(folder, b), part, os.path.join(out, name))
            made.append([name, kind, round(x + (y - x) * part, 3)])
            step()
        made.append([b, kind, y])
    return made


def _older(frames: list) -> list | None:
    """The two pictures of one saved before the pictures in between were made as they are
    now, with today's times. None for any other."""
    two = [f for f in frames if not re.search(r"_[rs]\d\.jpg$", str(f[0]))]
    if not _pair(two):
        return None
    from . import mac_images as mi
    return [list(f) for f in mi.pair_frames(two[1][0], two[0][0])]


def finish_old() -> None:
    """Two-picture ones saved by an earlier version: make their pictures in between, in the
    background. Any that fail stay as they are."""
    if not ON:
        return
    old = {k: t["frames"] for k, t in _saved().items() if ready(k) and _older(t.get("frames") or [])}
    if old:
        threading.Thread(target=_finish_old, args=(old,), name="elemental-wallpaper-2", daemon=True).start()


def _finish_old(old: dict) -> None:
    _behind()
    from aqt import mw
    for key, frames in old.items():
        tmp = os.path.join(_TMP2, key)
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            os.makedirs(tmp)
            new = _fill_in(key, _older(frames), themes.PERSONAL_PHOTOS, tmp)
            done = threading.Event()
            mw.taskman.run_on_main(lambda k=key, o=frames, n=new, t=tmp, d=done: (_swap(k, o, n, t), d.set()))
            done.wait(60)
        except Exception:
            pass
    shutil.rmtree(_TMP2, ignore_errors=True)


def _swap(key: str, old: list, new: list, folder: str) -> None:
    """Use the new frames, if the theme is still there as it was."""
    try:
        data = _saved()
        if not ready(key) or (data.get(key) or {}).get("frames") != old:
            return
        for f in os.listdir(folder):
            os.replace(os.path.join(folder, f), os.path.join(themes.PERSONAL_PHOTOS, f))
        data[key]["frames"] = new
        _write(data)
        themes.PERSONAL[key].update(themes._frames(data[key]))
        for f in {str(f[0]) for f in old} - {f[0] for f in new}:
            os.remove(os.path.join(themes.PERSONAL_PHOTOS, os.path.basename(f)))
    except Exception:
        pass


def _run(key: str, name: str, path, hues) -> None:
    err, tmp = UNREADABLE, None
    try:
        _behind()
        from . import mac_images as mi
        whole = None if isinstance(path, str) else SETS[name]
        frames = list(whole["frames"]) if whole else mi.frames(path)
        if not frames:
            err = NOT_DYNAMIC if mi.count(path) else UNREADABLE
            raise ValueError(path)
        used = sorted({i for i, _kind, _x in frames})
        between = STEPS * 2 if _pair(frames) else 0
        state["total"] = len(used) + between
        file = {i: f"{key}_{i:02d}.jpg" for i in used}
        times = [[file[i], kind, x] for i, kind, x in frames]
        noon = sky.scenes(times)[1]
        if hues is None:
            hues = _hues(mi.pixels(path, next(i for i in used if file[i] == noon), 96, 64))
        os.makedirs(_TMP, exist_ok=True)
        tmp = tempfile.mkdtemp(dir=_TMP)
        for i in used:
            dest = os.path.join(tmp, file[i])
            if whole:
                mi.save_still(path[i], whole["at"], dest, *whole["size"])
            else:
                mi.save_jpeg(path, i, dest, *SIZE)
            state["done"] += 1
        if between:
            times = _fill_in(key, times, tmp, tmp, lambda: state.update(done=state["done"] + 1))
        err = UNSAVED
        os.makedirs(themes.PERSONAL_PHOTOS, exist_ok=True)
        for f in {t[0] for t in times}:
            os.replace(os.path.join(tmp, f), os.path.join(themes.PERSONAL_PHOTOS, f))
        theme = {"name": name, "photo": noon, "position": "center", "frames": times, **palette(*hues)}
        from aqt import mw
        mw.taskman.run_on_main(lambda: _finish(key, theme))
    except Exception as e:
        state.update(s="error", err=UNSAVED if isinstance(e, OSError) else err)
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)


def _finish(key: str, theme: dict) -> None:
    try:
        _write({**_saved(), key: theme})
        themes.add_photo_theme(key, theme, mac=True)
    except Exception:
        pass
    if ready(key):
        state.update(key=None, s="")
    else:
        state.update(s="error", err=UNSAVED)


def open_settings() -> None:
    """System Settings, on its Wallpaper page."""
    import platform

    from aqt.qt import QDesktopServices, QUrl
    try:
        new = int(platform.mac_ver()[0].split(".")[0]) >= 13
    except ValueError:
        new = True
    QDesktopServices.openUrl(QUrl("x-apple.systempreferences:" + (
        "com.apple.Wallpaper-Settings.extension" if new else "com.apple.preference.desktopscreeneffect")))
