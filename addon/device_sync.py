"""
Exams, the journal and settings on all your devices (off until it's turned on, on each device).

Each device keeps one small file in Anki's media folder, "_elemental_<id>.json", which Anki syncs with
the card pictures. A device writes only its own file and reads everyone's, so two devices never write
the same one: nothing is lost when both change something before syncing. (Anki's own synced settings
keep one device's copy whole; a hidden deck would add cards and make the same day twice.) The leading
underscore keeps Check Media from calling it unused.

What's kept is a list of items, each with the time it was changed: a day's note, an exam, a tag's color,
a setting. The newest change to an item wins; something removed stays in the list as None.

    items    {"note/2026-12-24": [when in ms, value, who]}   (who: only for one that a device brought along
             when it joined; two of those that differ are both kept, for notes)

The module's own state is user_files/sync_state.json: this device's id, what it has joined, all the items
it knows ("view") and what the settings held when last looked at ("here"), which shows what has been
changed on this device since. Nothing is read from or written to the collection.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import uuid

from aqt import gui_hooks, mw
from aqt.qt import QTimer

RECORDS, SETTINGS, THEME = "records", "settings", "theme"
SWITCH = {RECORDS: "sync_records", SETTINGS: "sync_settings", THEME: "sync_theme"}

# The theme and the photo go together: a device without that theme keeps its own.
THEME_KEYS = {"heatmap_theme", "background_enabled", "background_source", "background_opacity_main",
              "background_opacity_review", "background_in_review", "background_on_bars", "home_always_dark",
              "enable_glass", "glass_opacity", "glass_blur", "theme_rotation", "theme_rotation_days",
              "theme_rotation_pool", "theme_rotation_themes", "theme_turn"}
ROTATED = {"heatmap_theme", "background_enabled", "background_source"}      # while themes take turns, theme_turn says whose turn it is

# What belongs to a screen, a machine or this install, or is only where you left off.
LOCAL = {
    "heatmap_width", "deck_list_width", "cell_size", "cell_gap", "weeks_ahead", "weeks_back", "review_pill_position",
    "review_pill_draggable", "anking_text_size", "anking_column", "animations", "low_power", "language",
    "touch_taps", "touch_swipe", "touch_color", "touch_sync", "touch_pics", "touch_full", "pomo_chime_volume",
    "background_rotation", "background_image", "display_mode", "stats_custom_start", "stats_custom_end",
    "fsrs_advanced_expanded", "eb_prefs", "eb_toolbar", "aether_moved", "aether_tour_pending", "thumb_from", "last_seen_version",
    *SWITCH.values(), "sync_profile"}
RECORD_KEYS = {"daily_notes", "exam_days", "daily_done", "journal_days", "tag_colors"}
OWN_ITEMS = ("note/", "exam/", "done/", "seen/", "tag/", "search/")

_dir = os.path.join(os.path.dirname(__file__), "user_files")
_STATE = os.path.join(_dir, "sync_state.json")
_HEX = re.compile(r"#[0-9a-fA-F]{3,8}$")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}$")

_defaults = {}
_read = _write = _applied = None        # the saved settings, saving them, and what to redraw after
_state = None
_pending = None         # a timer while something waits for a window to close or a review to end
_soon = False


# ──────────────────────────────────────────────────────────────
# Settings <-> items (no Anki here)
# ──────────────────────────────────────────────────────────────
def kind(key: str) -> str:
    if key.startswith(OWN_ITEMS):
        return RECORDS
    return THEME if key[4:] in THEME_KEYS else SETTINGS


def _exams(v) -> list:
    """A day's exams as a list, from any of the forms they have been saved in."""
    v = v if isinstance(v, list) else [v]
    return [e if isinstance(e, dict) else {"label": "Exam", "color": "#e74c3c"} for e in v if e]


def _saved_searches(raw: dict) -> list:
    ss = (raw.get("eb_prefs") or {}).get("ss") or {}
    return [s for s in (ss.get("saved") or []) if isinstance(s, dict) and s.get("name")] if isinstance(ss, dict) else []


def items_of(raw: dict, defaults: dict, on) -> dict:
    """{item: value} of everything in the settings that this device shares."""
    out = {}
    if RECORDS in on:
        for d, t in (raw.get("daily_notes") or {}).items():
            if t:
                out[f"note/{d}"] = t
        for d, v in (raw.get("exam_days") or {}).items():
            n = {}
            for e in _exams(v):
                label = str(e.get("label") or "Exam")
                n[label] = n.get(label, 0) + 1
                out[f"exam/{d}/{label}" + (f"\t{n[label]}" if n[label] > 1 else "")] = e
        for d, v in (raw.get("daily_done") or {}).items():
            if v:
                out[f"done/{d}"] = v
        for scope, days in (raw.get("journal_days") or {}).items():
            for d, v in (days or {}).items():
                if v:
                    out[f"seen/{scope}/{d}"] = sorted(v)
        for t, c in (raw.get("tag_colors") or {}).items():
            out[f"tag/{t}"] = c
        for s in _saved_searches(raw):
            out[f"search/{s['name']}"] = s
    for k, v in raw.items():
        if k in defaults and k not in LOCAL and k not in RECORD_KEYS and (THEME if k in THEME_KEYS else SETTINGS) in on:
            if k in ROTATED and raw.get("theme_rotation", "off") != "off":
                continue
            out[f"set/{k}"] = v
    return out


def fits(key: str, v, defaults: dict) -> bool:
    """A value from another device is one this version can use."""
    if v is None:
        return key.startswith(OWN_ITEMS)
    p = key.split("/")
    if p[0] in ("note", "exam", "done", "seen"):
        if not _DAY.match(p[2] if p[0] == "seen" else p[1]):
            return False
        if p[0] == "note":
            return isinstance(v, str)
        if p[0] == "exam":
            return isinstance(v, dict) and isinstance(v.get("label", ""), str) and bool(_HEX.match(str(v.get("color", "#000"))))
        return isinstance(v, list) and all(isinstance(x, str) for x in v)
    if p[0] == "tag":
        return isinstance(v, str) and bool(_HEX.match(v))
    if p[0] == "search":
        return isinstance(v, dict) and isinstance(v.get("s"), dict) and isinstance(v.get("lab"), list)
    k = key[4:]
    if p[0] != "set" or k not in defaults or k in LOCAL:
        return False
    if k == "theme_turn":
        from . import theme_rotation
        return theme_rotation.is_turn(v)
    d = defaults[k]
    if d is None:
        return isinstance(v, (bool, int, float, str))
    if isinstance(d, bool) or isinstance(v, bool):
        return isinstance(d, bool) and isinstance(v, bool)
    if isinstance(d, (int, float)):
        return isinstance(v, (int, float))
    if isinstance(d, str) and _HEX.match(d):
        return isinstance(v, str) and bool(_HEX.match(v))
    return type(v) is type(d)


def put(raw: dict, changes: dict) -> dict:
    """The settings with these items changed (None: removed)."""
    raw = dict(raw)
    gone = {}
    for name in ("daily_notes", "exam_days", "daily_done", "tag_colors"):
        raw[name] = dict(raw.get(name) or {})
    raw["journal_days"] = {s: dict(d or {}) for s, d in (raw.get("journal_days") or {}).items()}
    plain = {"note": "daily_notes", "done": "daily_done"}
    exams, searches = {}, {}
    for key, v in changes.items():
        k, _, rest = key.partition("/")
        if k in plain:
            raw[plain[k]].pop(rest, None) if v is None else raw[plain[k]].__setitem__(rest, v)
        elif k == "tag":
            raw["tag_colors"].pop(rest, None) if v is None else raw["tag_colors"].__setitem__(rest, v)
        elif k == "seen":
            scope, _, d = rest.partition("/")
            if v:
                raw["journal_days"].setdefault(scope, {})[d] = v
        elif k == "exam":
            exams.setdefault(rest.partition("/")[0], {})[key] = v
        elif k == "search":
            searches[key] = v
        else:
            raw[rest] = v
    for d, ch in exams.items():
        have = {k: e for k, e in items_of({"exam_days": {d: raw["exam_days"].get(d) or []}}, {}, {RECORDS}).items()}
        have.update(ch)
        left = [e for e in have.values() if e is not None]
        if left:
            raw["exam_days"][d] = left
        else:
            raw["exam_days"].pop(d, None)
    if searches:
        have = {f"search/{s['name']}": s for s in _saved_searches(raw)}
        have.update(searches)
        prefs = dict(raw.get("eb_prefs") or {})
        ss = prefs.get("ss") if isinstance(prefs.get("ss"), dict) else {}
        prefs["ss"] = {**ss, "saved": [s for s in have.values() if s is not None]}
        raw["eb_prefs"] = prefs
    for name in RECORD_KEYS:            # nothing there before or now: leave it out
        if not raw.get(name):
            raw.pop(name, None)
            gone[name] = {}
    return {**gone, **raw}


# ──────────────────────────────────────────────────────────────
# Merging (no Anki here)
# ──────────────────────────────────────────────────────────────
def _rank(item) -> tuple:
    return item[0], item[1] is not None, json.dumps(item[1], sort_keys=True, ensure_ascii=False)


def _both(a: str, b: str) -> str:
    """Two notes for the same day, as one."""
    if a in b or b in a:
        return max(a, b, key=len)
    return "\n".join(sorted((a, b)))


def newer(key: str, a: list, b: list) -> list:
    """Which of two versions of an item stands; the same answer whichever way round they come."""
    if a == b:
        return a
    top, low = (a, b) if _rank(a) >= _rank(b) else (b, a)
    if key.startswith("seen/") and a[1] and b[1]:
        return [top[0], sorted({*a[1], *b[1]})]             # only ever added to
    if len(a) > 2 and len(b) > 2 and key.startswith("note/") and a[1] and b[1]:
        who = {*a[2].split("+")}, {*b[2].split("+")}
        if not (who[0] & who[1]):                           # each brought its own when it joined
            return [top[0] + 1, _both(a[1], b[1]), "+".join(sorted(who[0] | who[1]))]
    return top


def merge(view: dict, other: dict) -> dict:
    out = dict(view)
    for k, it in other.items():
        out[k] = newer(k, out[k], it) if k in out else it
    return out


def changed(view: dict, here: dict, cur: dict, on, now: int, defaults: dict) -> tuple[dict, dict]:
    """(view, here) after what was changed on this device since "here". A whole kind of record gone at
    once is a lost or reset settings file, not something removed: it comes back."""
    view, here = dict(view), dict(here)
    had = {p: sum(k.startswith(p) for k in here) for p in OWN_ITEMS}
    lost = {p for p, n in had.items() if n and not any(k.startswith(p) for k in cur)}
    if not any(had[p] >= 4 for p in lost):
        lost = set()
    for k in {*cur, *here}:
        if kind(k) not in on:
            continue
        v = cur.get(k)
        if k in here and here[k] == v:
            continue
        if k not in cur:
            if not k.startswith(OWN_ITEMS):
                continue                # a setting that isn't saved anywhere just has its usual value
            here.pop(k)
            if not k.startswith(tuple(lost)):
                view[k] = [max(now, view.get(k, [0])[0] + 1), None]
            continue
        new = k not in here
        here[k] = v
        if new and k.startswith("set/") and v == defaults.get(k[4:]):
            continue                    # came with an update of the add-on, not chosen
        if k in view and view[k][1] == v:
            continue
        view[k] = [max(now, view.get(k, [0])[0] + 1), v]
    return view, here


def join(view: dict, cur: dict, what: str, now: int, me: str, defaults: dict) -> dict:
    """The first time: this device's own things beside what the others already have. Both notes are kept
    where a day has two; for the rest the others come first."""
    view = dict(view)
    for k, v in cur.items():
        if kind(k) != what:
            continue
        old = view.get(k)
        if old is not None and old[1] is not None:
            if k.startswith("note/") and old[1] != v and not (v in old[1]):
                view[k] = [max(now, old[0] + 1), _both(v, old[1]), "+".join(sorted({*(old[2].split("+") if len(old) > 2 else []), me}))]
            elif k.startswith("done/") and old[1] != v:
                view[k] = [max(now, old[0] + 1), old[1] + [x for x in v if x not in old[1]]]
            elif k.startswith("seen/"):
                view[k] = newer(k, old, [now, v])
            continue
        if k.startswith("set/") and (old is not None or v == defaults.get(k[4:])):
            continue
        view[k] = [max(now, (old or [0])[0] + 1), v, me]
    return view


def valid(items) -> dict:
    """The items of a file from another device, leaving out anything that isn't one."""
    out = {}
    for k, it in (items.items() if isinstance(items, dict) else ()):
        if (isinstance(it, list) and 2 <= len(it) <= 3 and isinstance(it[0], int) and not isinstance(it[0], bool)
                and (len(it) == 2 or isinstance(it[2], str)) and "/" in k):
            out[k] = it
    return out


def to_apply(view: dict, cur: dict, on, defaults: dict, has_theme) -> dict:
    """What has to change in the settings for them to match."""
    out = {}
    for k, it in view.items():
        if kind(k) in on and it[1] != cur.get(k) and fits(k, it[1], defaults) and (it[1] is not None or k in cur):
            out[k] = it[1]
    theme = {k for k in out if k.startswith("set/") and k[4:] in THEME_KEYS}
    if theme:
        get = lambda k: view[k][1] if k in view else cur.get(k, defaults.get(k[4:]))
        rotating = get("set/theme_rotation") not in (None, "off")
        if rotating or not has_theme(get("set/heatmap_theme"), get("set/background_source"), get("set/background_enabled")):
            for k in theme:
                if not rotating or k[4:] in ROTATED:
                    out.pop(k)
    return out


# ──────────────────────────────────────────────────────────────
# Files
# ──────────────────────────────────────────────────────────────
def _where() -> str:
    """Tells a computer from the one its Anki folder was copied from. (Not on a phone, whose folders
    move with every update, and which nobody copies like that.)"""
    import platform
    if sys.platform in ("ios", "android"):
        return "phone"
    return uuid.uuid5(uuid.NAMESPACE_URL, platform.node() + _dir).hex[:12]


def _load() -> dict:
    global _state
    if _state is None:
        try:
            with open(_STATE, encoding="utf-8") as f:
                _state = json.load(f)
            assert isinstance(_state["view"], dict) and isinstance(_state["here"], dict) and isinstance(_state["joined"], list)
        except Exception:
            _state = {"id": "", "where": "", "joined": [], "view": {}, "here": {}}
        if not _state.get("id") or _state.get("where") != _where():
            _state["id"], _state["where"] = uuid.uuid4().hex[:10], _where()
    return _state


def _dump(data, path: str) -> None:
    """Written beside the state file and then moved: a sync must never see half a file."""
    tmp = _STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    try:
        os.replace(tmp, path)
    except OSError:                     # the media folder is on another disk
        shutil.copyfile(tmp, path)
        os.remove(tmp)


def _save() -> None:
    try:
        _dump(_state, _STATE)
    except Exception as e:
        print("Elemental: couldn't save the sync state:", e)


def _file(st: dict) -> str:
    return os.path.join(mw.col.media.dir(), f"_elemental_{st['id']}.json")


_FILE_RE = re.compile(r"_elemental_[0-9a-f]{10}\.json")
_win_find_api = None


def _win_find_files(folder: str) -> list[str] | None:
    """Windows: let the filesystem filter _elemental_*.json in kernel (avoids enumerating
    tens of thousands of media files in Python). Returns None to fall back to os.scandir."""
    pattern = os.path.join(folder, "_elemental_*.json")
    if len(pattern) >= 248:
        return None
    global _win_find_api
    try:
        import ctypes
        import ctypes.wintypes as wt
        if _win_find_api is None:
            class _FindData(ctypes.Structure):
                _fields_ = [
                    ("dwFileAttributes", wt.DWORD), ("ftCreationTime", wt.FILETIME),
                    ("ftLastAccessTime", wt.FILETIME), ("ftLastWriteTime", wt.FILETIME),
                    ("nFileSizeHigh", wt.DWORD), ("nFileSizeLow", wt.DWORD),
                    ("dwReserved0", wt.DWORD), ("dwReserved1", wt.DWORD),
                    ("cFileName", wt.WCHAR * 260), ("cAlternateFileName", wt.WCHAR * 14),
                ]
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.FindFirstFileW.argtypes = [wt.LPCWSTR, ctypes.POINTER(_FindData)]
            k32.FindFirstFileW.restype = wt.HANDLE
            k32.FindNextFileW.argtypes = [wt.HANDLE, ctypes.POINTER(_FindData)]
            k32.FindNextFileW.restype = wt.BOOL
            k32.FindClose.argtypes = [wt.HANDLE]
            k32.FindClose.restype = wt.BOOL
            _win_find_api = (k32, _FindData, wt.HANDLE(-1).value)
        k32, FindData, invalid = _win_find_api
        data = FindData()
        h = k32.FindFirstFileW(pattern, ctypes.byref(data))
        if not h:
            return None
        if h == invalid:
            return [] if ctypes.get_last_error() in (2, 3, 18) else None
        out = []
        try:
            while True:
                name = data.cFileName
                if _FILE_RE.fullmatch(name):
                    out.append(os.path.join(folder, name))
                if not k32.FindNextFileW(h, ctypes.byref(data)):
                    if ctypes.get_last_error() != 18:
                        return None
                    break
        finally:
            k32.FindClose(h)
        return out
    except Exception:
        return None


def _files() -> list[str]:
    folder = mw.col.media.dir()
    if sys.platform == "win32":
        hit = _win_find_files(folder)
        if hit is not None:
            return hit
    try:
        with os.scandir(folder) as it:
            return [e.path for e in it
                    if e.name.startswith("_elemental_") and _FILE_RE.fullmatch(e.name)]
    except OSError:
        return []


def _others(st: dict) -> list[dict]:
    out = []
    for f in _files():
        if f == _file(st):
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                d = json.load(fh)
            if d.get("v") == 1:
                out.append(valid(d.get("items")))
        except Exception:
            pass                        # not readable: the next sync brings it again
    return out


def _publish(st: dict) -> bool:
    """This device's file, if it isn't up to date. True when it was written."""
    f = _file(st)
    try:
        with open(f, encoding="utf-8") as fh:
            if json.load(fh).get("items") == st["view"]:
                return False
    except Exception:
        pass
    try:
        before = int(os.stat(f).st_mtime)
    except OSError:
        before = 0
    _dump({"v": 1, "items": st["view"]}, f)
    if int(os.stat(f).st_mtime) <= before:      # Anki looks at whole seconds: a second change within one went unseen
        os.utime(f, (before + 1, before + 1))
    return True


# ──────────────────────────────────────────────────────────────
# When
# ──────────────────────────────────────────────────────────────
def _on(raw: dict | None = None) -> set:
    """What's switched on. Only for the Anki profile it was turned on in: another one is another
    AnkiWeb account."""
    raw = raw if raw is not None else (_read() or {})
    try:
        if raw.get("sync_profile") != mw.pm.name:
            return set()
    except Exception:
        return set()
    return {k for k, name in SWITCH.items() if raw.get(name) is True}


def active() -> set:
    """What this device shares now."""
    return _on() & set(_load()["joined"]) if _read is not None else set()


def _now() -> int:
    return int(time.time() * 1000)


def note_changes(raw: dict | None = None) -> bool:
    """Put a time to what was changed on this device since last asked."""
    raw = raw if raw is not None else (_read() or {})
    st = _load()
    if st["joined"]:
        switched(raw)
    on = _on(raw) & set(st["joined"])
    if not on:
        return False
    view, here = changed(st["view"], st["here"], items_of(raw, _defaults, on), on, _now(), _defaults)
    if view == st["view"] and here == st["here"]:
        return False
    st["view"], st["here"] = view, here
    _save()
    return True


def _has_theme(theme, source, enabled) -> bool:
    from . import background, photo_packs, themes
    if theme not in (None, themes.CUSTOM) and theme not in themes.THEMES:
        return False
    if not enabled:
        return True
    source = str(source or "")
    if source == "mine":
        return bool(background.photos())
    stem = source[len("builtin:"):]
    return background.photo_rel(stem) is not None and photo_packs.usable(stem)      # downloaded once it's in use (_apply)


def _windows() -> set:
    """The open windows of ours that hold a copy of what would change."""
    from aqt.qt import QApplication
    names = {type(w).__name__ for w in QApplication.topLevelWidgets()
             if type(w).__module__.startswith(__name__.split(".")[0]) and w.isVisible()}
    return names & {"HeatmapSettingsDialog", "ExamWindow", "BrowserWindow"}


def _apply() -> None:
    """Bring this device's settings up to date. Waits while you review, and while Settings or the exam
    window is open: they'd save over it."""
    global _pending
    if _pending is not None:
        _pending.stop()
        _pending = None
    if mw.col is None:
        return
    raw = _read() or {}
    st = _load()
    on = _on(raw) & set(st["joined"])
    if not on:
        return
    note_changes(raw)
    todo = to_apply(st["view"], items_of(raw, _defaults, on), on, _defaults, _has_theme)
    if not todo:
        return
    wins = _windows()
    wait = mw.state == "review" or bool(wins - {"BrowserWindow"})
    later = {k for k in todo if k.startswith("search/")} if "BrowserWindow" in wins else set()   # it keeps those itself
    if wait or later:
        _pending = QTimer(mw)
        _pending.setSingleShot(True)
        _pending.timeout.connect(_guard(_apply))
        _pending.start(5000)
    if wait:
        return
    todo = {k: v for k, v in todo.items() if k not in later}
    if not todo:
        return
    new = put(raw, todo)
    _write(new)
    st["here"] = {**{k: v for k, v in st["here"].items() if kind(k) not in on}, **items_of(new, _defaults, on)}
    _save()
    _applied(todo)
    from . import background
    background.fetch()


def cycle() -> bool:
    """Everyone's changes into the list, this device's file, and the settings. True when the file changed."""
    raw = _read() or {}
    st = _load()
    if st["joined"]:
        switched(raw)           # settings lost or reset while Anki was closed: nothing of ours goes out
    if not _on(raw) & set(st["joined"]) or mw.col is None:
        return False
    note_changes(raw)
    view = st["view"]
    for other in _others(st):
        view = merge(view, other)
    if view != st["view"]:
        st["view"] = view
        _save()
    wrote = _publish(st)
    _apply()
    return wrote


def _join_new() -> bool:
    """After the first sync with a switch on: now it's known what the other devices have."""
    raw = _read() or {}
    st = _load()
    new = _on(raw) - set(st["joined"])
    if not new:
        return False
    view = st["view"]
    for other in _others(st):
        view = merge(view, other)
    cur = items_of(raw, _defaults, new)
    for what in sorted(new):
        view = join(view, cur, what, _now(), st["id"], _defaults)
    st["view"], st["joined"] = view, sorted({*st["joined"], *new})
    st["here"] = {**st["here"], **cur}
    st["profile"] = mw.pm.name
    _save()
    return True


def _guard(f):
    def run(*args):
        try:
            f(*args)
        except Exception:
            import traceback
            print(traceback.format_exc())
    return run


def _sync_starts(*_args) -> None:
    note_changes()
    if _on() & set(_load()["joined"]):
        _publish(_load())


def _media_synced(progress) -> None:
    """The end of a sync of the pictures that worked: only then is it known what the others have. (Anki
    says so in words; it also says when one stops with an error.)"""
    from aqt.utils import tr
    if progress != tr.sync_media_complete() or mw.col is None or not _on():
        return
    from . import theme_rotation
    joined = _join_new()
    wrote = cycle()
    if theme_rotation.synced():
        wrote = joined = cycle() or wrote
    elif mw.state != "review" and theme_rotation.follow():
        theme_rotation._redraw()
    if wrote and joined:
        # this device's file goes up right away, or the next device to join wouldn't find it
        QTimer.singleShot(500, _guard(lambda: mw.media_syncer.start()))


def touched() -> None:
    """The settings were saved: note what changed, and when, once things are quiet."""
    global _soon
    if _soon or _read is None:
        return
    _soon = True

    def go():
        global _soon
        _soon = False
        if mw.col is not None:
            note_changes()
    QTimer.singleShot(1200, _guard(go))


def switched(raw: dict | None = None) -> None:
    """What was turned off (or lost, with the rest of the settings) leaves the list of things joined, and
    this device's file goes once nothing is on. What was turned on joins after the next sync. Turned on in
    another Anki profile instead: a fresh start, as that's another AnkiWeb account."""
    raw = raw if raw is not None else (_read() or {})
    st = _load()
    who = raw.get("sync_profile")
    want = [k for k, name in SWITCH.items() if raw.get(name) is True and who == st.get("profile", who)]
    keep = [k for k in st["joined"] if k in want]
    if keep != st["joined"]:
        st["joined"] = keep
        st["here"] = {k: v for k, v in st["here"].items() if kind(k) in keep}
        st["view"] = {k: v for k, v in st["view"].items() if kind(k) in keep}
        _save()
    if not keep and who in (mw.pm.name, None, "") and not _on(raw):
        try:
            os.remove(_file(st))
        except OSError:
            pass


def status(on: bool) -> tuple[str, int]:
    """For Settings: (off | account | media | waiting | on, how many other devices), when anything's switched on there."""
    if not on:
        return "off", 0
    if not mw.pm.sync_auth():
        return "account", 0
    if not mw.pm.media_syncing_enabled():
        return "media", 0
    if not _on() or _on() - set(_load()["joined"]):
        return "waiting", 0
    return "on", len(_others(_load()))


def setup(defaults: dict, read, write, applied) -> None:
    """read() gives the saved settings (a copy), write(conf) saves them as they are, applied(items) redraws."""
    global _defaults, _read, _write, _applied
    _defaults, _read, _write, _applied = defaults, read, write, applied
    gui_hooks.sync_will_start.append(_guard(_sync_starts))
    gui_hooks.media_sync_did_progress.append(_guard(_media_synced))
    # what came in while Anki was closing
    gui_hooks.profile_did_open.append(lambda: QTimer.singleShot(3000, _guard(cycle)))
