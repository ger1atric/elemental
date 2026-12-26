"""
The pomodoro's chimes: one when a focus block runs out (the break starts), another when a
break runs out. A few sounds to pick from for each, all made for the add-on (sounds/), played
apart from Anki's own audio (a card's sound isn't stopped or queued).

macOS: always the system's player (afplay, its own process). Qt's sound effect player
crashed Anki on macOS 27 (Qt 6.9: a segfault in QtMultimedia removing a CoreAudio
listener, Nov 2026), so QtMultimedia is never loaded there. Elsewhere: Qt's player.
"""

from __future__ import annotations

import os
import subprocess
import sys

from . import lang
from .lang import num, tx, txn

_dir = os.path.join(os.path.dirname(__file__), "sounds")
# kind: [(sound, name)], the first is the default. Files are sounds/<kind>_<sound>.wav.
SOUNDS = {
    "block": [("bloom", tx("Bloom")), ("pop", tx("Pop")), ("pluck", tx("Pluck")), ("marimba", tx("Marimba"))],
    "break": [("vibes", tx("Vibes")), ("ding", tx("Ding")), ("nudge", tx("Nudge")), ("rise", tx("Rise"))],
}
_fx = {}                # (kind, sound): QSoundEffect, made once and kept (it plays nothing once collected)
_MAC = sys.platform == "darwin"
_procs = []             # afplay runs still going (reaped on the next chime)


def _sound(kind, sound):
    keys = [k for k, _n in SOUNDS[kind]]
    return sound if sound in keys else keys[0]


def _path(kind, sound):
    return os.path.join(_dir, f"{kind}_{_sound(kind, sound)}.wav")


def _effect(kind, sound):
    key = (kind, _sound(kind, sound))
    fx = _fx.get(key)
    if fx is None:
        from PyQt6.QtMultimedia import QSoundEffect
        from aqt import mw
        from aqt.qt import QObject, QUrl
        fx = QSoundEffect(mw if isinstance(mw, QObject) else None)
        fx.setSource(QUrl.fromLocalFile(_path(kind, sound)))
        _fx[key] = fx
    return fx


def preload(block=None, brk=None) -> None:
    """Load the chosen sounds now, so the first chime plays on time."""
    if _MAC:
        return
    for kind, sound in (("block", block), ("break", brk)):
        try:
            _effect(kind, sound)
        except Exception:
            pass


def play(kind: str, volume: float = 0.6, sound: str = None) -> None:
    """kind: "block" (a focus block ran out) or "break" (a break ran out); sound: one of
    SOUNDS[kind] (else the default). volume 0..1."""
    volume = max(0.0, min(1.0, float(volume)))
    if kind not in SOUNDS or volume <= 0:
        return
    if _MAC:
        _afplay(_path(kind, sound), volume)
        return
    try:
        fx = _effect(kind, sound)
        fx.setVolume(volume)
        from PyQt6.QtMultimedia import QSoundEffect
        if fx.status() == QSoundEffect.Status.Ready:
            fx.play()
        else:                               # still loading: play once it's ready
            def ready():
                if fx.status() == QSoundEffect.Status.Ready:
                    try:
                        fx.statusChanged.disconnect(ready)
                    except Exception:
                        pass
                    fx.play()
            fx.statusChanged.connect(ready)
        return
    except Exception:
        pass
    # no Qt sound: the system's own player
    path = _path(kind, sound)
    try:
        if sys.platform.startswith("win"):
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    except Exception:
        pass


def _afplay(path, volume):
    _procs[:] = [p for p in _procs if p.poll() is None]
    try:
        _procs.append(subprocess.Popen(["/usr/bin/afplay", "-v", f"{volume:.2f}", path],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL))
    except Exception:
        pass
