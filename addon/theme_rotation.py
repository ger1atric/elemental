"""
Theme rotation (Settings → Heatmap, under the themes): moves to another preset theme every
N days or each time Anki opens, the way picking one in Settings does (a photo theme brings
its photo as the background). The pool is the photo themes, all of them, or the ones you
choose; every theme in it is shown once before any repeats.

"days" changes at the day rollover (your "next day starts at" hour), also while Anki is
left open; "launch" changes when the collection loads, before the deck list first draws.
Choosing a theme by hand, or changing these settings, starts the count again from that
theme (restart).

With "Theme and photo" synced (device_sync.py), "days" shows the same theme on every device: each
works today's out from a shared start (the "theme_turn" setting: a day, its theme and the pool), so
they agree before the day's first sync. A photo that isn't on this device yet is downloaded. One that
was removed here is skipped for the next theme.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import random
import time

from aqt import gui_hooks, mw
from aqt.qt import QTimer

from . import themes

MODES = ("off", "days", "launch")
DEFAULTS = {
    "theme_rotation": "off",        # off | days | launch
    "theme_rotation_days": 1,
    "theme_rotation_pool": "photo",  # photo (photo themes) | all (every preset theme) | chosen
    "theme_rotation_themes": [],     # the themes for "chosen"
}

_STATE = os.path.join(os.path.dirname(__file__), "user_files", "theme_rotation.json")
_get_config = None
_write_config = None
_redraw = None


def setup(get_config, write_config, redraw) -> None:
    global _get_config, _write_config, _redraw
    _get_config, _write_config, _redraw = get_config, write_config, redraw
    gui_hooks.collection_did_load.append(_on_load)
    gui_hooks.day_did_change.append(_on_day)
    gui_hooks.state_did_change.append(_on_state)


# Anki draws the top bar once, when the window opens (before the collection loads), and
# never again: after a new theme it's drawn again here, so its photo matches. Not during
# review, where Anki flattens it; then on the way back to the deck list or overview.
_bar_stale = False


def _bar_redraw() -> None:
    global _bar_stale
    if not _bar_stale or getattr(mw, "state", None) == "review":
        return
    tb = getattr(mw, "toolbar", None)
    if tb is None:
        return
    _bar_stale = False
    try:
        tb.draw()
    except Exception:
        pass


def _on_state(new_state, old_state) -> None:
    if old_state == "review":
        try:
            follow()            # a turn that came in during the review; the new screen draws it
        except Exception:
            pass
    _bar_redraw()


def _cfg(conf: dict | None = None) -> dict:
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (conf or _get_config()).items() if k in DEFAULTS})
    return out


def pool(conf: dict) -> list[str]:
    c = _cfg(conf)
    kind = c["theme_rotation_pool"]
    if kind == "chosen":
        chosen = set(c["theme_rotation_themes"] or [])
        return [k for k in themes.THEMES if k in chosen and _here(k)]
    return [k for k, t in themes.THEMES.items() if (t.get("photo") or kind == "all") and _here(k)]


def _here(key: str) -> bool:
    """Its photo is downloaded, or on its way back after an update (color themes always are)."""
    from . import background, photo_packs
    stem = themes.photo(key)
    return not stem or background.builtin_file(stem) is not None or stem in photo_packs.pending()


def _load() -> dict:
    try:
        with open(_STATE, encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def _save(st: dict) -> None:
    try:
        os.makedirs(os.path.dirname(_STATE), exist_ok=True)
        tmp = _STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f)
        os.replace(tmp, _STATE)
    except Exception:
        pass


def _until(days: int) -> float:
    """When a theme picked now is due to change: the rollover `days` days from today's."""
    try:
        cutoff = float(mw.col.sched.day_cutoff)
    except Exception:
        cutoff = time.time() + 86400
    return cutoff + (max(1, int(days)) - 1) * 86400


def restart(conf: dict | None = None) -> None:
    """Count from the theme in use now (it was chosen by hand, or the settings changed)."""
    c = _cfg(conf)
    st = _load()
    st["until"] = _until(c["theme_rotation_days"])
    _save(st)
    if conf is not None and _shared(conf):
        start(conf)


# ── the same theme on every device ────────────────────────────
def _shared(conf: dict) -> bool:
    from . import device_sync
    return _cfg(conf)["theme_rotation"] == "days" and "theme" in device_sync.active()


def _today() -> int:
    """The Anki day, as a number that's the same on every device."""
    try:
        cutoff = float(mw.col.sched.day_cutoff)
    except Exception:
        cutoff = time.time() + 43200
    return datetime.date.fromtimestamp(cutoff - 43200).toordinal()


def start(conf: dict) -> None:
    """Every device counts from here: today, with the theme in use now. (The caller saves conf.)"""
    c = _cfg(conf)
    keys = list(c["theme_rotation_themes"] or []) if c["theme_rotation_pool"] == "chosen" else pool(conf)
    conf["theme_turn"] = {"day": _today(), "theme": str(conf.get("heatmap_theme", themes.CUSTOM)), "keys": sorted(set(keys)),
                          "photo": str(conf.get("background_source") or ""), "on": bool(conf.get("background_enabled"))}


def is_turn(t) -> bool:
    return (isinstance(t, dict) and type(t.get("day")) is int and 7e5 < t["day"] < 8e5 and isinstance(t.get("theme"), str)
            and isinstance(t.get("keys"), list) and all(isinstance(k, str) for k in t["keys"]))


def pick(turn: dict, today: int, days: int, here) -> str | None:
    """The theme for today: the start's own first, then every other one once in a mixed order, and so on.
    here(key): this device has it."""
    i = max(0, today - turn["day"]) // max(1, int(days))
    first, keys = turn["theme"], sorted(set(turn["keys"]))
    row = [first] + _mixed(turn, 0, [k for k in keys if k != first])
    n = 0
    while i >= len(row) and keys:
        i -= len(row)
        n += 1
        last, row = row[-1], _mixed(turn, n, keys)
        if row[0] == last:
            row.append(row.pop(0))
    return next((k for k in row[i:] + row[:i] if here(k)), None)


def _mixed(turn: dict, n: int, keys: list) -> list:
    return sorted(keys, key=lambda k: hashlib.md5(f"{turn['day']} {turn['theme']} {n} {k}".encode()).hexdigest())


def follow() -> bool:
    """Show the theme whose turn it is on every device. True when that changed something."""
    conf = _get_config()
    turn = conf.get("theme_turn")
    if not is_turn(turn) or not _shared(conf):
        return False
    from . import device_sync, photo_packs
    if device_sync._windows() & {"HeatmapSettingsDialog"}:
        return False            # it would save over it; it comes back here when it's saved
    own = lambda k: k == turn["theme"] and k == themes.CUSTOM
    new = pick(turn, _today(), _cfg(conf)["theme_rotation_days"], lambda k: (k in themes.THEMES and photo_packs.usable(k)) or own(k))
    if new is None or new == conf.get("heatmap_theme", themes.CUSTOM):
        return False
    st = _load()
    st["until"] = _until(_cfg(conf)["theme_rotation_days"])
    _save(st)
    if new == turn["theme"] and "photo" in turn and device_sync._has_theme(new, turn.get("photo"), turn.get("on")):
        conf["background_source"], conf["background_enabled"] = str(turn.get("photo") or ""), bool(turn.get("on"))
        _use(conf, new, photo=False)
    else:
        _use(conf, new)
    return True


def synced() -> bool:
    """After a sync: with no shared start yet, this device's theme is it. A theme only this device has
    joins the turns too (they're all the photo themes, or all themes). True when the start changed."""
    conf = _get_config()
    if not _shared(conf):
        return False
    turn, c = conf.get("theme_turn"), _cfg(conf)
    more = []
    if is_turn(turn):
        more = set(pool(conf)) - {*turn["keys"], turn["theme"]} if c["theme_rotation_pool"] != "chosen" else ()
        if not more:
            return False
    from . import device_sync
    if device_sync._windows() & {"HeatmapSettingsDialog"}:
        return False
    if more:
        conf["theme_turn"] = {"day": _today(), "keys": sorted({*turn["keys"], *more}),
                              "theme": pick(turn, _today(), c["theme_rotation_days"], lambda k: True)}
    else:
        start(conf)
    _write_config(conf, clear_caches=False)
    return True


def rotate(conf: dict | None = None) -> str | None:
    """Move to the next theme now and save it. Returns it, or None when there's none."""
    conf = conf if conf is not None else _get_config()
    c = _cfg(conf)
    keys = pool(conf)
    st = _load()
    cur = str(conf.get("heatmap_theme", themes.CUSTOM))
    seen = [k for k in st.get("seen", []) if k in keys]
    if cur in keys and cur not in seen:
        seen.append(cur)
    left = [k for k in keys if k not in seen]
    if not left:            # every theme shown: a new round, not starting with this one
        seen = [cur] if cur in keys else []
        left = [k for k in keys if k != cur]
    if not left:
        return None
    new = random.choice(left)
    st["seen"] = seen + [new]
    st["until"] = _until(c["theme_rotation_days"])
    _save(st)
    _use(conf, new)
    return new


def _use(conf: dict, new: str, photo: bool = True) -> None:
    conf["heatmap_theme"] = new
    stem = themes.photo(new) if photo else None
    if stem:
        from . import background
        if background.photo_rel(stem):
            conf["background_source"] = f"builtin:{stem}"
            conf["background_enabled"] = True
    _write_config(conf, clear_caches=False)
    from . import background
    background.fetch()          # a theme another device picked may not be here yet
    global _bar_stale
    _bar_stale = True
    QTimer.singleShot(0, _bar_redraw)


def due(opened: bool) -> bool:
    c = _cfg()
    mode = c["theme_rotation"]
    if mode == "launch":
        return opened
    if mode == "days":
        return time.time() >= _load().get("until", 0)
    return False


def _on_load(col) -> None:
    try:
        c = _cfg()
        if c["theme_rotation"] == "days" and "until" not in _load():
            restart()           # turned on in an older version's config: start counting
            return
        if _shared(_get_config()) and is_turn(_get_config().get("theme_turn")):
            follow()
        elif due(opened=True):
            rotate()
    except Exception:
        pass


def _on_day() -> None:
    try:
        conf = _get_config()
        if _shared(conf) and is_turn(conf.get("theme_turn")):
            if follow():
                _redraw()
        elif due(opened=False) and rotate():
            _redraw()
    except Exception:
        pass
