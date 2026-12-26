"""
The Elemental Browser on a phone, in Kioku.

Kioku gives an add-on's window a bar with Back and keeps it off the screen's edges. A window can ask
for neither, and then draws its own way back and keeps clear of the notch itself. The page does that
here: beside the notch in full screen, below the clock otherwise. On a computer, a tablet or an older
Kioku nothing changes.
"""

from __future__ import annotations

import sys

from aqt import mw

from . import notch, top_strip, touch


def _kioku():
    m = sys.modules.get("kioku.windows")
    return m if hasattr(m, "safe_area") and hasattr(m, "EDGE_TO_EDGE") and hasattr(m, "HIDE_TITLE_BAR") else None


def take(win) -> bool:
    """Ask for the whole screen. False: the window stays as it is."""
    try:
        if not touch.phone() or _kioku() is None or min(mw.width(), mw.height()) > notch.MAX_W:
            return False
        win.setProperty(_kioku().HIDE_TITLE_BAR, True)
        win.setProperty(_kioku().EDGE_TO_EDGE, True)
        return True
    except Exception:
        return False


def edges(win) -> dict:
    """For the page: how far to stay from each edge, and the room beside the notch when it's free."""
    safe = _kioku().safe_area(win)
    out = {"top": safe.top(), "right": safe.right(), "bottom": safe.bottom(), "left": safe.left()}
    w, h = (win.width(), win.height()) if win.isVisible() else (mw.width(), mw.height())
    if top_strip._phone() and getattr(mw, "fullscreen", False) and safe.top() >= notch.MIN_TOP and w <= notch.MAX_W and h > w:
        side, middle, height = notch.cutout(safe.top(), w)
        out.update(strip=height, middle=middle, side=side)
    return out
