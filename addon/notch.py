"""
iPhone, full screen: the top bar sits beside the notch.

The clock and battery are gone in full screen, so the strip at the top is empty, and Kioku starts
Anki's pages under it. Here Aether's top bar takes that strip: two buttons each side of the notch,
and in review Decks and Sync with Live Stats across from them. Upright phones only; when the clock,
Anki's menus or another add-on's panel is up there, or on any other device, nothing changes.
"""

from __future__ import annotations

import json

from aqt import gui_hooks, mw
from aqt.qt import QEvent, QObject, Qt, QTimer

from . import top_strip

ISLAND, NOTCH = 126, 209        # how wide the cutout is (the widest of each kind)
MIN_TOP = 40                    # less room than this above the pages: no notch
MAX_W = 520                     # calm_home's phone width

_asked = None       # the window margins Kioku last asked for
_on = 0             # the strip's height while the bar is in it, else 0
_has_others = lambda: False     # another add-on has panels in the top bar (set by __init__)
_cfg = lambda: {}


def on() -> int:
    return _on


def cutout(top: int, width: int) -> tuple:
    """For a screen with that much room at the top: the room on each side of the notch, how far down
    the buttons' middle is (level with the cutout's), and how tall a bar there is: down to the end of
    the buttons. Under a Dynamic Island the room goes a little further, and the page may start in it."""
    island = top >= 55
    middle = top - 30 if island else round(top / 2)
    return max(0, (width - (ISLAND if island else NOTCH)) // 2), middle, middle + 22 if island else top


def side() -> int:
    return cutout(_on, mw.width())[0]


def middle() -> int:
    return cutout(_on, mw.width())[1]


def height() -> int:
    return cutout(_on, mw.width())[2] if _on else 0


def _full_screen() -> bool:
    return bool(mw.windowState() & Qt.WindowState.WindowFullScreen)


def _room(state: str) -> int:
    from . import calm_home
    if not _asked or _asked[1] < MIN_TOP or mw.width() > MAX_W or mw.height() < mw.width():
        return 0
    if not _full_screen():
        return 0
    bar = mw.form.menubar
    if bar.maximumHeight() > 0 and not bar.isHidden():
        return 0
    if not calm_home.enabled(_cfg()) or _has_others() or (state == "review" and mw.pm.hide_top_bar()):
        return 0
    return _asked[1]


# ──────────────────────────────────────────────────────────────
# The pages
# ──────────────────────────────────────────────────────────────
_N = "html.hm-notch.hm-notch.hm-notch.hm-notch.hm-notch body "
CSS = "<style>" + r"""
html.hm-notch.hm-notch, %(b)s { margin: 0 !important; padding: 0 !important; }
%(n)s.header { display: block !important; position: relative; height: var(--nh) !important; margin: 0 !important; padding: 0 !important; }
%(n)s.left-tray, %(n)s.right-tray { display: none !important; }
%(n)s.toolbar { display: grid !important; grid-template: var(--nh) / repeat(2, calc(var(--ns) * .42)) 1fr repeat(2, calc(var(--ns) * .42)); width: 100vw !important; max-width: none !important;
  height: var(--nh) !important; box-sizing: border-box; margin: 0 !important; padding: 0 calc(var(--ns) * .1) !important; border: 0 !important; background: none !important; box-shadow: none !important;
  -webkit-backdrop-filter: none !important; backdrop-filter: none !important; overflow: visible !important; }
%(n)s.toolbar .hitem { display: none !important; }
/* laid out on a grid: Anki's page moves buttons with a fixed place into its side trays */
%(n)s.toolbar .hitem[data-n] { display: flex !important; grid-row: 1; justify-self: center; align-self: start; height: 44px !important; margin: calc(var(--ny) - 22px) 0 0 !important; padding: 0 !important;
  width: 100%% !important; max-width: 48px; border-radius: 12px !important; background: transparent !important; }
%(n)s.toolbar .hitem[data-n]:active { background: color-mix(in srgb, var(--fg) 12%%, transparent) !important; }
%(n)s.toolbar .hitem[data-n]::before { width: 21px !important; height: 21px !important; }
%(n)s.toolbar .hitem[data-n="1"] { grid-column: 1; } %(n)s.toolbar .hitem[data-n="2"] { grid-column: 2; }
%(n)s.toolbar .hitem[data-n="3"] { grid-column: 4; } %(n)s.toolbar .hitem[data-n="4"] { grid-column: 5; }
html.hm-three%(n3)s.toolbar { grid-template-columns: repeat(3, calc(var(--ns) * .3)) 1fr; } html.hm-three%(n3)s.toolbar .hitem[data-n="3"] { grid-column: 3; }
%(n)s#sync.normal-sync::after, %(n)s#sync.full-sync::after { left: calc(50%% + 6px); top: calc(50%% - 13px); }
""" % {"n": _N, "b": _N.strip(), "n3": _N[4:]} + "</style>"

_JS = r"""(function (h, ny, ns, which) {
  var r = document.documentElement; r.classList.toggle('hm-notch', !!h);
  if (!document.querySelector('.toolbar')) return;
  document.querySelectorAll('.toolbar .hitem[data-n]').forEach(function (e) { e.removeAttribute('data-n'); });
  if (!h) return;
  r.style.setProperty('--nh', h + 'px'); r.style.setProperty('--ny', ny + 'px'); r.style.setProperty('--ns', ns + 'px');
  r.classList.toggle('hm-three', which.length === 3);      // review: all on the left, Live Stats is on the right
  which.forEach(function (id, i) {
    var e = document.getElementById(id) || (id === 'elementalbrowse' && document.getElementById('browse'));
    if (e) { e.classList.add('hm-ic'); e.setAttribute('data-n', i + 1); }
  });
})(%d, %d, %d, %s);"""

_BUTTONS = {
    "overview": ["decks", "elementalbrowse", "stats", "sync"],
}
_HOME = ["add", "elementalbrowse", "stats", "sync"]                 # the decks are on the page


def _js(state: str) -> str:
    which = _BUTTONS.get(state, _HOME)
    if state == "review":           # Undo is there on a phone (phone_review.py); beside a wide notch it needs Sync's room
        from . import calm_home
        which = ["decks", "hmundo", "sync"] if "undo" in calm_home._BAR_IDS else ["decks", "sync"]
        if side() < 120:
            del which[2:]
    return _JS % (height(), middle(), side(), json.dumps(which))


# The greeting and a deck's name sit close under the bar. On the deck list, other add-ons' top bar
# buttons sit beside the greeting, as on a wide window
_DECKS_CSS = ("<style>html.hm-notch.hm-notch body.calm .calm-greet, "
              "html.hm-notch.hm-notch body.calm .calm-greet:has(.calm-hi) { margin-top: -22px; } "
              "html.hm-notch.hm-notch body.calm.calm-nogreet .glass-deck-container { margin-top: -10px !important; } "
              "html.hm-notch body.calm .calm-tb:has(.calm-tb-x) { display: flex; } "
              "html.hm-notch body.calm .calm-tb a:not(.calm-tb-x) { display: none; }</style>")


def _on_content(web_content, context) -> None:
    try:
        from aqt.deckbrowser import DeckBrowser
        from aqt.overview import Overview
        from aqt.toolbar import TopToolbar
        if isinstance(context, TopToolbar):
            web_content.head += CSS
            if _on:
                web_content.body += f"<script>{_js(mw.state)}</script>"
        elif isinstance(context, (DeckBrowser, Overview)):
            web_content.head += _DECKS_CSS
            if _on:
                web_content.head += "<script>document.documentElement.classList.add('hm-notch');</script>"
    except Exception:
        pass


# ──────────────────────────────────────────────────────────────
# The window
# ──────────────────────────────────────────────────────────────
def _margins(*args) -> None:
    """In place of the window's own setContentsMargins. Kioku keeps setting the room it wants over
    the pages; with the bar in the strip there's none. (Undoing it afterwards would go round in
    circles: each change makes Kioku set it again.)"""
    global _asked
    if len(args) == 1:
        m = args[0]
        args = (m.left(), m.top(), m.right(), m.bottom())
    _asked = tuple(args)
    check()
    _set_margins()


def _set_margins() -> None:
    left, top, right, bottom = _asked
    type(mw).setContentsMargins(mw, left, 0 if _on else top, right, bottom)


def check(state: str | None = None) -> bool:
    """Take the strip or give it back. state: the screen that's coming. True: it changed."""
    global _on
    if _asked is None:
        return False
    state = state or mw.state
    was, _on = _on, _room(state)
    if not was and not _on:
        return False
    key = (_on, mw.width(), state)
    if key == check.last:
        return False
    check.last = key
    try:
        mw.toolbar.web.eval(_js(state))
    except Exception:
        pass
    if bool(was) == bool(_on) and was == _on:
        return False
    _set_margins()
    try:
        mw.toolbar.web.adjustHeightToFit()
        if state in ("deckBrowser", "overview"):
            mw.web.eval("document.documentElement.classList.toggle('hm-notch', %s);" % ("true" if _on else "false"))
        elif state == "review" and mw.state == "review":
            from . import review_pill
            review_pill.refresh()
    except Exception:
        pass
    return True


check.last = None


def _soon() -> None:
    if not _soon.due:
        _soon.due = True
        QTimer.singleShot(0, _now)


def _now() -> None:
    _soon.due = False
    try:
        check()
    except Exception:
        pass


_soon.due = False


class _Watch(QObject):
    KINDS = (QEvent.Type.WindowStateChange, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide)

    def eventFilter(self, _obj, evt):
        if evt.type() in self.KINDS:
            _soon()
        return False


_watch = None


def setup(cfg, has_others) -> None:
    """Does nothing at all off an iPhone or iPad."""
    global _cfg, _has_others, _watch, _asked
    if not top_strip._phone() or _watch is not None:
        return
    _cfg, _has_others = cfg, has_others
    m = mw.contentsMargins()
    _asked = (m.left(), m.top(), m.right(), m.bottom())
    mw.setContentsMargins = _margins
    _watch = _Watch(mw)
    mw.installEventFilter(_watch)
    mw.form.menubar.installEventFilter(_watch)
    gui_hooks.webview_will_set_content.append(_on_content)
