"""
A small door for other add-ons (Realm Empires uses it): `mw.elemental`.

  theme()                 the accent color, whether the home screen is dark, and the background photo now
  add_live_stats(k, f)    f() -> {"pill": html, "panel": html} added to Live Stats, or None. While it also
                          gives "news": html, that fills the whole pill instead (version 2 on)
  live_stats_on()         whether the Live Stats pill is on
  refresh_live_stats()    draw it again (something in f() changed)

What's added is kept by name, so an add-on that's reloaded replaces its own. One that fails is left
out: it can't take the review screen down with it. (On the home screen another add-on just adds to
deck_browser_will_render_content: render keeps that under the heatmap.)
"""

from __future__ import annotations

import sys
import traceback

from aqt import mw

from . import background, review_pill

VERSION = 2

_is_dark = lambda: False
_live_stats: dict = {}


def theme() -> dict:
    photo = ""
    try:
        photo = background._sky() or ""         # one that follows the sun: two pictures, partly mixed
        if not photo:
            rel = background.current_path()
            photo = f'url("{background.url(rel)}")' if rel else ""
    except Exception:
        traceback.print_exc()
    return {"home_night": bool(_is_dark()), "accent": review_pill._base_color(), "photo": photo,
            "position": background.position() if photo else "center"}


def add_live_stats(key: str, build) -> None:
    _live_stats[key] = build


def live_stats_on() -> bool:
    return review_pill.enabled()


def refresh_live_stats() -> None:
    review_pill._schedule_update()


def live_parts() -> list[dict]:
    """What other add-ons put in Live Stats (review_pill)."""
    out = []
    for build in list(_live_stats.values()):
        try:
            part = build()
            if part and (part.get("pill") or part.get("panel") or part.get("news")):
                out.append(part)
        except Exception:
            traceback.print_exc()
    return out


def setup(is_dark) -> None:
    global _is_dark
    _is_dark = is_dark
    mw.elemental = sys.modules[__name__]
