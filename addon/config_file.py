"""
The add-on's saved settings, without reading them from disk every time.

Anki's addonManager.getConfig opens and parses two files on every call, and drawing one screen
asks for the settings dozens of times. Here they're read again only once the file has changed.
"""

from __future__ import annotations

import os
import pickle

from aqt import mw

_seen = {}          # add-on -> (the files' times and sizes, the settings, pickled)
_hold_checked = set()  # add-on names whose file stamp has been checked during the current hold
_held = 0            # while a page is drawn: don't even look at the files again (hold)


def _stamp(name: str):
    folder = os.path.join(mw.addonManager.addonsFolder(), name)
    out = []
    for f in ("meta.json", "config.json"):
        s = os.stat(os.path.join(folder, f))
        out.append((s.st_mtime_ns, s.st_size))
    return tuple(out)


def read(module: str) -> dict | None:
    """What addonManager.getConfig(module) gives, as a copy the caller may change."""
    name = module.split(".")[0]
    if _held and name in _hold_checked and name in _seen:
        return pickle.loads(_seen[name][1])
    try:
        stamp = _stamp(name)
    except Exception:
        return mw.addonManager.getConfig(module)
    hit = _seen.get(name)
    if hit is None or hit[0] != stamp:
        conf = mw.addonManager.getConfig(module)
        try:
            hit = _seen[name] = (stamp, pickle.dumps(conf, pickle.HIGHEST_PROTOCOL))
        except Exception:
            return conf
    if _held:
        _hold_checked.add(name)
    return pickle.loads(hit[1])


def hold(on: bool) -> None:
    """Between hold(True) and hold(False) the files are checked once at most. They can't change
    meanwhile: a page is drawn in one go, and our own saves call forget()."""
    global _held
    _held = _held + 1 if on else max(0, _held - 1)
    if (on and _held == 1) or (not on and _held == 0):
        _hold_checked.clear()


def forget() -> None:
    """Read them again next time (after saving)."""
    _seen.clear()
    _hold_checked.clear()
