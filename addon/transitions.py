"""A crossfade between the deck list, a deck's screen and review.

Each of those is a new page in Anki's main web view, so a change used to show the photo
alone for a moment before the new page painted. Here, the moment a screen changes, a
picture of the window is laid over it. The new page loads underneath (clicks and keys
reach it straight away). The new page says when it has drawn (review: when its card is
in), and right then the picture fades out while the new page's panels scale the last 1.5%
into place: growing when going in (deck list -> deck -> review), shrinking when going back.
The fade also waits for the bottom bar's new page and (Aether) the top bar's new height, so
nothing under the picture moves after it has gone.

The picture goes up as a widget inside Anki's own window, painted on the spot, so the
screen can't change before it's there. On macOS and Windows it is then handed to a
borderless window above Anki's, faded by changing that window's opacity: the system blends
it, so no frame of the fade is redrawn. That window can't be used from the start: it isn't
painted until Anki has finished building the next screen, so the new screen showed for a
moment and the old one came back over it (a flash). So it's shown at opacity 0, and takes
over only once it has painted; the widget under it goes a moment later. In full screen and
on Linux (or if the window never paints) the widget does the fade itself.

Before the fade the new page also waits for its background photo to be decoded, and for two
frames drawn after everything has its final size.

A new theme or background photo fades in the same way (cover), slower and without the
scaling: the screen that's up is drawn again under its own picture.

user_files/transition_debug.log keeps the last 30 changes' timings: how long the picture
took, the wait for the new screen, and the gaps between the fade's frames and the page's.

Off with the Animations setting off (or Follow system with reduced motion) and in
low-power mode. Every animation here ends on its own (the Qt web view leaks memory per
frame drawn)."""
from __future__ import annotations

import os as _os
import sys as _sys

_WIN = _sys.platform == "win32"

STATES = ("deckBrowser", "overview", "review")
FADE_MS = 180          # the old screen fading out
SWITCH_MS = 400        # ... and to another theme or background photo
SWITCH_WAIT_MS = 1500  # as MAX_WAIT_MS, for that (a new theme can mean counting the heatmap again)
SCALE_MS = 200         # the new panels scaling into place
DEPTH = 0.015          # how far from full size the new panels start
MAX_WAIT_MS = 700      # a page that never says it's ready gets the fade anyway
PHOTO_WAIT_MS = 250    # the longest the page waits for its photo
SETTLE_MS = 120        # the longest the last two frames are waited for
HANDOVER_MS = 40       # window painted -> shown, and shown -> the widget under it goes
HANDOVER_LIMIT_MS = 120  # Windows: live event-loop wait for first paint before falling back to widget
BOTTOM_GRACE_MS = 40   # after the page is ready: release "bottom" if bottomWeb never started loading
BOTTOM_SEEN_GRACE_MS = 120  # after the page is ready: release "bottom" if seen in _set_content but never reported
# Windows: Chromium's NativeWindowOcclusionTracker marks QWebEngineView occluded behind a
# layered window at alpha 255 (1.0), throttling rAF/loading; alpha 254 looks opaque without occluding.
_WIN_OPAQUE = 254.0 / 255.0
EASE = (0.2, 0.7, 0.2, 1.0)
ORIGIN = "50% 220px"

_get_config = None
_snap = None           # the picture over the window
_pending = None        # {"tok", "state", "fwd", "css", "ready", "holds", "settling", "web_watch", "web_started", "bottom_watch", "bottom_started", ...}
_token = 0
_scale_tok = 0         # latest scaling transition token, so END_JS cleanup can't clobber a newer scale
_wired = set()         # (id(web), signal_name, slot_name) tuples already connected
_win = None            # the picture's own window, kept for reuse (hidden between changes)
_stats = []            # the last changes' timings, for transition_debug.log
LOG_KEEP = 30
_log_dir = _os.path.join(_os.path.dirname(__file__), "user_files")


def setup(get_config) -> None:
    global _get_config
    _get_config = get_config
    from aqt import gui_hooks
    for hook, fn in ((gui_hooks.state_will_change, _will_change),
                     (gui_hooks.webview_will_set_content, _set_content),
                     (gui_hooks.webview_did_receive_js_message, _on_js)):
        try:
            hook.remove(fn)
        except Exception:
            pass
        hook.append(fn)


def enabled() -> bool:
    """Not on phones and tablets: their pages aren't drawn by Qt, so there's no picture of one to
    take, and the new screen would only be held back."""
    try:
        from . import touch
        if touch.phone():
            return False
        from . import brand, lowpower
        return brand.motion_ok(lowpower.motion(_get_config() or {}))
    except Exception:
        return False


def _blank(img) -> bool:
    """A picture that came back empty or all one color (the web views didn't draw into it)."""
    if img.isNull() or img.width() < 10 or img.height() < 10:
        return True
    w, h = img.width(), img.height()
    # a 16 x 16 grid edge to edge, so the top and bottom bars are in it
    seen = {img.pixel(min(w - 1, w * x // 15), min(h - 1, h * y // 15)) for x in range(16) for y in range(16)}
    return len(seen) <= 1


def _fade_anim(owner, ms, apply, done, frames, start=1.0):
    from aqt.qt import QVariantAnimation, QEasingCurve, QPointF
    import time
    a = QVariantAnimation(owner)
    a.setStartValue(float(start))
    a.setEndValue(0.0)
    a.setDuration(ms)
    curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
    curve.addCubicBezierSegment(QPointF(EASE[0], EASE[1]), QPointF(EASE[2], EASE[3]), QPointF(1.0, 1.0))
    a.setEasingCurve(curve)

    def step(v):
        frames.append(time.perf_counter())
        apply(float(v))
    a.valueChanged.connect(step)
    a.finished.connect(done)
    a.start()
    return a


def _window_ok(mw) -> bool:
    """Its own window on macOS and Windows, not in full screen (a window of its own could
    land on another Space there) and not on Linux (Wayland won't place one)."""
    if _sys.platform not in ("darwin", "win32"):
        return False
    try:
        return not mw.isFullScreen()
    except Exception:
        return False


def _no_show_animation(widget) -> None:
    """macOS fades this kind of window in by itself; turn that off (NSWindow animationBehavior)."""
    if _sys.platform != "darwin":
        return
    try:
        from aqt.qt import QGuiApplication
        if QGuiApplication.platformName() != "cocoa":
            return
        import ctypes
        import ctypes.util
        objc = ctypes.CDLL(ctypes.util.find_library("objc"))
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = objc.objc_msgSend
        send.restype, send.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p]
        window = send(int(widget.winId()), objc.sel_registerName(b"window"))
        if window:
            send.restype, send.argtypes = None, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long]
            send(window, objc.sel_registerName(b"setAnimationBehavior:"), 2)      # none
    except Exception:
        pass


def _make_window(owner):
    from aqt.qt import QWidget, QPainter, Qt

    class _SnapWin(QWidget):
        """The picture in a borderless window of its own, above Anki's; faded by its opacity."""
        def __init__(self):
            flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint
                     | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowTransparentForInput)
            super().__init__(owner, flags)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.pm, self.anim, self.painted = None, None, None

        def start(self, pm, rect, painted):
            """Show it at opacity 0 (1/255 on Windows so DWM still dispatches paintEvent);
            painted() is called once the picture is drawn in it."""
            self.pm, self.anim, self.painted = pm, None, painted
            self.setWindowOpacity(1.0 / 255.0 if _WIN else 0.0)
            self.setGeometry(rect)
            _no_show_animation(self)
            self.show()
            self.raise_()
            self.update()

        def paintEvent(self, _e):
            if self.pm is None:
                return
            p = QPainter(self)
            p.drawPixmap(0, 0, self.pm)
            p.end()
            fn, self.painted = self.painted, None
            if fn is not None:
                fn()

        def fade(self, ms, done, frames):
            self.anim = _fade_anim(self, ms, self.setWindowOpacity, done, frames,
                                   start=_WIN_OPAQUE if _WIN else 1.0)

        def drop(self):
            if self.anim is not None:
                self.anim.stop()
                self.anim = None
            self.painted = None
            self.setWindowOpacity(0.0)
            self.hide()
            self.pm = None          # the window stays for the next change; the picture goes

    return _SnapWin()


def _make_snap(parent, pm):
    """The picture as a widget inside Anki's window. to_window() hands it to the window above."""
    from aqt.qt import QWidget, QPainter, Qt, QTimer, QPoint, QRect

    class _Snap(QWidget):
        def __init__(self):
            super().__init__(parent)
            self.pm, self.op, self.fading, self.anim, self.frames, self.mode = pm, 1.0, False, None, [], "widget"
            self.win, self.waiting, self.win_painted, self.gone = None, False, False, False
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setGeometry(parent.rect())
            self.show()
            self.raise_()
            self.repaint()          # on screen now, before anything under it changes

        def paintEvent(self, _e):
            if self.pm is None:
                return
            p = QPainter(self)
            p.setOpacity(self.op)
            p.drawPixmap(0, 0, self.pm)
            p.end()

        def _set(self, v):
            if self.gone:
                return
            self.op = float(v)
            self.update()

        # widget -> window: painted at opacity 0, shown, and only then is the widget hidden
        def to_window(self, win):
            self.win, self.waiting, self.win_painted = win, True, False
            win.start(self.pm, QRect(parent.mapToGlobal(QPoint(0, 0)), parent.size()), self._on_win_painted)
            # Arm the fallback only after the event loop resumes so synchronous HTML build doesn't burn it
            if _WIN and not self.win_painted:
                QTimer.singleShot(0, self._arm_handover_timeout)

        def _arm_handover_timeout(self):
            if self.gone or self.fading or not self.waiting or self.win_painted:
                return
            QTimer.singleShot(HANDOVER_LIMIT_MS, self._handover_timeout)

        def _on_win_painted(self):
            if self.gone or self.fading or not self.waiting:
                return
            self.win_painted = True
            QTimer.singleShot(HANDOVER_MS, self._show_window)

        def _handover_timeout(self):
            if self.gone or self.fading or not self.waiting or self.win_painted:
                return
            # The overlay window didn't paint in time: stay in-widget rather than stalling until MAX_WAIT_MS
            self.waiting = False
            if self.win is not None:
                self.win.drop()
                self.win = None
            release("picture")

        def _show_window(self):
            if self.gone or self.fading or not self.waiting or self.win is None:
                return
            self.win.setWindowOpacity(_WIN_OPAQUE if _WIN else 1.0)
            QTimer.singleShot(HANDOVER_MS, self._hide_widget)

        def _hide_widget(self):
            if self.gone or self.fading or not self.waiting:
                return
            self.waiting, self.mode = False, "window"
            self.hide()
            release("picture")

        def fade(self, ms, done):
            self.fading = True
            if self.mode == "window" and self.win is not None:
                self.win.fade(ms, done, self.frames)
                return
            if self.win is not None:        # the window wasn't ready in time: fade here
                self.win.drop()
                self.win = None
            self.anim = _fade_anim(self, ms, self._set, done, self.frames)

        def drop(self):
            self.gone = True
            if self.anim is not None:
                self.anim.stop()
            if self.win is not None:
                self.win.drop()
            self.pm = None
            self.hide()
            self.deleteLater()

    return _Snap()


def _new_snap(mw, cw, pm, window=True):
    global _win
    snap = _make_snap(cw, pm)
    if window and _window_ok(mw):
        try:
            if _win is None:
                _win = _make_window(mw)
            snap.to_window(_win)
        except Exception:
            snap.win, snap.waiting = None, False
    return snap


def _drop_snap() -> None:
    global _snap
    if _snap is not None:
        try:
            _snap.drop()
        except Exception:
            pass
    _snap = None


def _will_change(new_state, old_state) -> None:
    global _pending
    if new_state != old_state and new_state in STATES and old_state in STATES:
        _put_up(new_state, old_state)
    elif new_state not in STATES and (_pending is not None or _snap is not None):
        had_css = bool(_pending and _pending.get("css"))
        _pending = None
        _drop_snap()
        if had_css:
            _eval_end_js()


def cover() -> None:
    """Call right before the deck list or a deck's screen is drawn again with another theme or
    photo: what shows now stays up and fades out once the new look has drawn. The top bar has
    to be drawn again too."""
    from aqt import mw
    if getattr(mw, "state", None) in ("deckBrowser", "overview"):
        _put_up(mw.state, mw.state)


def over(views: int, ms: int) -> list | None:
    """The same for a change made in the pages that are up, without drawing them again.
    Returns the message each of that many web views has to send once it shows the change, or
    None: no fade (in review too, so nothing is over the card)."""
    from aqt import mw
    if getattr(mw, "state", None) not in ("deckBrowser", "overview") or active() or _snap is not None:
        return None
    _put_up(mw.state, mw.state, views, ms)
    return [f"hmtx:shown:{_token}:{i}" for i in range(views)] if active() else None


def _put_up(new_state, old_state, views: int = 0, ms: int = 0) -> None:
    """The picture goes over the window, and the fade waits for the new screen (or, with
    views, for that many web views to say they've changed)."""
    global _snap, _pending, _token
    same = new_state == old_state
    try:
        if not enabled():
            return
        from aqt import mw
        from aqt.qt import QTimer
        cw = mw.form.centralwidget
        if not cw.isVisible() or mw.isMinimized():
            return
        if _snap is not None and _snap.fading:
            _drop_snap()                     # changed again mid-fade: start from what shows now
        import time
        t0 = time.perf_counter()
        grab_ms = None
        if _snap is None:                    # (still waiting: keep the first picture)
            pm = cw.grab()
            grab_ms = (time.perf_counter() - t0) * 1000
            if _blank(pm.toImage()):
                return
            # not in its own window for a new look: that would go over Settings as it closes
            _snap = _new_snap(mw, cw, pm, window=not same)
        _wire(mw.web, _loaded)
        web_watch = _wire_signal(mw.web, "loadStarted", _web_started)
        holds = {f"view {i}" for i in range(views)}
        bottom = getattr(mw, "bottomWeb", None)
        bottom_watch = False
        if not views and bottom is not None and _wire(bottom, _bottom_loaded):
            bottom_watch = _wire_signal(bottom, "loadStarted", _bottom_started)
            holds.add("bottom")
        if _snap.waiting:
            holds.add("picture")
        top = getattr(mw, "toolbarWeb", None)
        top_watch = False
        if same and not views and top is not None and _wire(top, _top_loaded):
            top_watch = _wire_signal(top, "loadStarted", _top_started)
            holds.add("top")
        _token += 1
        tok = _token
        _pending = {"tok": tok, "state": new_state, "fwd": STATES.index(new_state) > STATES.index(old_state),
                    "css": bool(views), "ready": bool(views), "holds": holds, "settling": False,
                    "web_watch": web_watch, "web_started": False,
                    "bottom_watch": bottom_watch, "bottom_started": False, "bottom_seen": False,
                    "top_watch": top_watch, "top_started": False,
                    "ready_from_js": False, "had_holds_at_ready": False,
                    "same": same, "ms": ms or (SWITCH_MS if same else FADE_MS)}
        _stat(tok, {"tok": tok, "at": time.strftime("%H:%M:%S"), "change": "after a break" if views else f"{old_state}>{new_state}",
                    "t0": t0,
                    "grab_ms": None if grab_ms is None else round(grab_ms, 1),
                    "show_ms": round((time.perf_counter() - t0) * 1000, 1)})
        QTimer.singleShot(SWITCH_WAIT_MS if same and not views else MAX_WAIT_MS, lambda: _reveal(tok, "limit"))
    except Exception:
        _pending = None
        _drop_snap()


def _wire(web, slot) -> bool:
    return _wire_signal(web, "loadFinished", slot)


def _wire_signal(web, sig_name: str, slot) -> bool:
    key = (id(web), sig_name, slot.__name__)
    if key in _wired:
        return True
    try:
        getattr(web, sig_name).connect(slot)
        _wired.add(key)
        return True
    except Exception:
        return False


def active() -> bool:
    """A change is waiting under the picture (anything drawn now is hidden)."""
    return _pending is not None


def hold(name: str):
    """Keep the picture up until release(name, tok) (or the time limit). Returns the active
    transition token, or None when no change is pending."""
    if _pending is not None:
        _pending["holds"].add(name)
        return _pending["tok"]
    return None


_ANY = object()


def release(name: str, tok=_ANY) -> None:
    p = _pending
    if p is not None and (tok is _ANY or p["tok"] == tok):
        p["holds"].discard(name)
        _try(p)


def _try(p) -> None:
    if p["ready"] and not p["holds"] and not p["settling"]:
        p["settling"] = True
        _settle(p["tok"])


# two frames after everything is in place (one when there is no background photo to push); then the picture can go
SETTLE_JS = ("requestAnimationFrame(function(){requestAnimationFrame(function(){"
             "try{pycmd('hmtx:settled:%d');}catch(e){}});});")
SETTLE_1_JS = "requestAnimationFrame(function(){try{pycmd('hmtx:settled:%d');}catch(e){}});"


def _settle(tok) -> None:
    """Everything has loaded: apply the final sizes and the photo's position in each bar, and
    start the fade once the page has drawn that."""
    from aqt import mw
    from aqt.qt import QTimer
    p = _pending
    geom_changed = True
    has_bg = False
    try:
        before_geom = mw.web.geometry() if hasattr(mw.web, "geometry") else None
        lay = mw.form.centralwidget.layout()
        if lay is not None:
            lay.activate()
        after_geom = mw.web.geometry() if hasattr(mw.web, "geometry") else None
        if before_geom is not None and after_geom is not None:
            geom_changed = (before_geom != after_geom)
    except Exception:
        pass
    try:
        from . import background
        has_bg = bool(background.current_path())
        if has_bg:
            background._push_boxes()
    except Exception:
        has_bg = False
    if (not has_bg and not geom_changed and p is not None
            and not p.get("had_holds_at_ready")):
        _reveal(tok, "ready")
        return
    try:
        mw.web.eval((SETTLE_JS if has_bg else SETTLE_1_JS) % tok)
    except Exception:
        pass
    QTimer.singleShot(SETTLE_MS, lambda: _reveal(tok, "settle limit"))


def _ready(tok, from_js: bool = False) -> None:
    p = _pending
    if p is not None and p["tok"] == tok and not p["ready"]:
        p["ready"] = True
        p["ready_from_js"] = bool(from_js)
        p["had_holds_at_ready"] = bool(p["holds"])
        _try(p)
        if _pending is p:
            need_bottom = p["bottom_watch"] and "bottom" in p["holds"] and not p["bottom_started"]
            need_top = p["top_watch"] and "top" in p["holds"] and not p["top_started"]
            if need_bottom or need_top:
                from aqt.qt import QTimer
                if need_bottom and p.get("bottom_seen"):
                    QTimer.singleShot(BOTTOM_SEEN_GRACE_MS, lambda: _check_bars(tok, force_seen=True))
                if (need_bottom and not p.get("bottom_seen")) or need_top:
                    QTimer.singleShot(BOTTOM_GRACE_MS, lambda: _check_bars(tok))


def _check_bars(tok, force_seen: bool = False) -> None:
    """Release "bottom"/"top" if the bar never started loading for this transition."""
    p = _pending
    if p is None or p["tok"] != tok:
        return
    if (p["bottom_watch"] and "bottom" in p["holds"]
            and not p["bottom_started"] and (force_seen or not p.get("bottom_seen"))):
        release("bottom", tok)
    if _pending is p and p["top_watch"] and "top" in p["holds"] and not p["top_started"]:
        release("top", tok)


def _web_started() -> None:
    p = _pending
    if p is not None:
        p["web_started"] = True


def _loaded(_ok=True) -> None:
    """Backup for a page whose ready message didn't come. Not for review: its page finishes
    loading before its card is in. Ignore aborted or stale loads from a previous screen."""
    if not _ok:
        return
    p = _pending
    if p is None or (p["web_watch"] and not p["web_started"] and not p["css"]) or p["state"] == "review" or _finished_page():
        return
    _ready(p["tok"])


def _finished_page() -> bool:
    """Anki's finished-deck page is up: our part of it goes in after it has loaded, and says
    when it's drawn (late_page)."""
    from aqt import mw
    try:
        return _os.path.basename(mw.web.page().url().path()) in ("congrats", "congrats.html")
    except Exception:
        return False


def late_page(selector: str) -> str:
    """For a page we add to after it has loaded: what to put at the end of our html, so the
    fade waits for it. "" when no change is waiting."""
    p = _pending
    if p is None or p["css"] or p["state"] == "review":
        return ""
    p["css"] = True
    return ready_tag(p["tok"]) if p["same"] else scale_css(selector, p["fwd"], p["tok"])


def late_ready() -> None:
    """Nothing to add to that page after all: fade now."""
    p = _pending
    if p is not None and not p["css"] and p["state"] != "review":
        _ready(p["tok"])


def _bottom_started() -> None:
    p = _pending
    if p is not None:
        p["bottom_started"] = True


def _bottom_loaded(_ok=True) -> None:
    if not _ok:
        return
    p = _pending
    if p is not None and (p["bottom_started"] or p.get("bottom_seen") or not p["bottom_watch"]):
        release("bottom", p["tok"])


def _top_started() -> None:
    p = _pending
    if p is not None:
        p["top_started"] = True


def _top_loaded(_ok=True) -> None:
    if not _ok:
        return
    p = _pending
    if p is not None and (p["top_started"] or not p["top_watch"]):
        release("top", p["tok"])


def _on_js(handled, message, _context):
    """The new page's "drawn" message: hmtx:ready:<change number>; and its frame timings
    while its panels scale: hmtx:frames:<change number>:<frames>:<longest gap ms>."""
    if isinstance(message, str) and message.startswith("hmtx:ready:"):
        try:
            _ready(int(message.rsplit(":", 1)[1]), from_js=True)
        except Exception:
            pass
        return (True, None)
    if isinstance(message, str) and message.startswith("hmtx:bottom:"):
        try:
            release("bottom", int(message.rsplit(":", 1)[1]))
        except Exception:
            pass
        return (True, None)
    if isinstance(message, str) and message.startswith("hmtx:settled:"):
        try:
            _reveal(int(message.rsplit(":", 1)[1]), "ready")
        except Exception:
            pass
        return (True, None)
    if isinstance(message, str) and message.startswith("hmtx:shown:"):
        try:
            tok, view = message.split(":")[2:4]
            release("view " + view, int(tok))
        except Exception:
            pass
        return (True, None)
    if isinstance(message, str) and message.startswith("hmtx:frames:"):
        try:
            tok, n, gap = message.split(":")[2:5]
            _stat(int(tok), {"page_frames": int(n), "page_gap_ms": int(gap)}, write=True)
        except Exception:
            pass
        return (True, None)
    return handled


def _stat(tok, fields, write=False) -> None:
    for s in _stats:
        if s.get("tok") == tok:
            s.update(fields)
            break
    else:
        _stats.append(dict(fields))
        del _stats[:-LOG_KEEP]
    if write:
        _write_log()


def _write_log() -> None:
    import json
    import os
    try:
        os.makedirs(_log_dir, exist_ok=True)
        with open(os.path.join(_log_dir, "transition_debug.log"), "w", encoding="utf-8") as f:
            for s in _stats:
                f.write(json.dumps({k: v for k, v in s.items() if k != "t0"}) + "\n")
    except Exception:
        pass


# Says "ready" once the page (review: its card) is in and its background photo is decoded
# (a big photo is otherwise drawn a frame or more after the rest). Review watches #qa for
# its content with a MutationObserver, given up after 1.5 s; nothing here runs per frame.
READY_JS = """(function(tok, review){
  var sent = false, told = false;
  function tell(){ if (told) return; told = true;
    requestAnimationFrame(function(){ try { pycmd('hmtx:ready:' + tok); } catch (e) {} }); }
  function ready(){ if (sent) return; sent = true;
    var u = null;
    try { u = /url\\(["']?(.*?)["']?\\)/.exec(getComputedStyle(document.body, '::before').backgroundImage); } catch (e) {}
    if (!u) { tell(); return; }
    setTimeout(tell, %d);
    var im = new Image(); im.src = u[1];
    im.decode().then(tell, tell); }
  function start(){
    var qa = review && document.getElementById('qa');
    if (!qa || qa.childNodes.length) { ready(); return; }
    var mo = new MutationObserver(function(){ if (qa.childNodes.length) { mo.disconnect(); ready(); } });
    mo.observe(qa, {childList: true});
    setTimeout(function(){ mo.disconnect(); ready(); }, 1500);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})(%d, %s);"""


def ready_tag(tok: int, review: bool = False) -> str:
    return "<script>" + READY_JS % (PHOTO_WAIT_MS, int(tok), "true" if review else "false") + "</script>"


BOTTOM_READY_JS = """(function(tok){
  var told = false;
  function tell(){ if (told) return; told = true;
    try { pycmd('hmtx:bottom:' + tok); } catch (e) {} }
  function start(){
    var u = null;
    try {
      if (document.getElementById('hm-background'))
        u = /url\\(["']?(.*?)["']?\\)/.exec(getComputedStyle(document.body, '::before').backgroundImage);
    } catch (e) {}
    if (!u) { tell(); return; }
    setTimeout(tell, %d);
    var im = new Image(); im.src = u[1];
    im.decode().then(tell, tell);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})(%d);"""


def bottom_ready_tag(tok: int) -> str:
    return "<script>" + BOTTOM_READY_JS % (PHOTO_WAIT_MS, int(tok)) + "</script>"


def scale_css(selector: str, fwd: bool, tok: int = 0, review: bool = False) -> str:
    start = (1 - DEPTH) if fwd else (1 + DEPTH)
    ease = "cubic-bezier(%s,%s,%s,%s)" % EASE
    return (f"<style id='hm-tx'>"
            f"html.hm-tx:not(.hm-tx-go) {selector} {{ transform: scale({start:g}); transform-origin: {ORIGIN}; }}"
            f"html.hm-tx.hm-tx-go {selector} {{ transform-origin: {ORIGIN}; transition: transform {SCALE_MS}ms {ease}; }}"
            f"</style><script>document.documentElement.classList.add('hm-tx');</script>" + ready_tag(tok, review))


def _set_content(web_content, context) -> None:
    """The new page of a pending change starts its panels slightly off full size."""
    p = _pending
    if p is None:
        return
    try:
        from aqt.deckbrowser import DeckBrowser, DeckBrowserBottomBar
        from aqt.overview import Overview, OverviewBottomBar
        from aqt.reviewer import Reviewer, ReviewerBottomBar
        if isinstance(context, (DeckBrowserBottomBar, OverviewBottomBar, ReviewerBottomBar)):
            if "bottom" in p["holds"] and not p.get("bottom_seen"):
                p["bottom_seen"] = True
                web_content.head += bottom_ready_tag(p["tok"])
            return
        if p["css"]:
            return
        review = isinstance(context, Reviewer)
        if review:
            sel = "#qa"
        elif isinstance(context, (DeckBrowser, Overview)):
            sel = "body > *:not(script):not(style):not(link)"
        else:
            return
        web_content.head += ready_tag(p["tok"]) if p["same"] else scale_css(sel, p["fwd"], p["tok"], review)
        p["css"] = True
    except Exception:
        pass


GO_JS = "document.documentElement.classList.add('hm-tx-go');"
# the page's own frame gaps while its panels scale; stops when the scale ends
FRAMES_JS = ("(function(t){var last=performance.now(),n=0,mx=0,end=last+%d;"
             "function f(now){var g=now-last;last=now;n++;if(g>mx)mx=g;"
             "if(now<end)requestAnimationFrame(f);else{try{pycmd('hmtx:frames:'+t+':'+n+':'+Math.round(mx));}catch(e){}}}"
             "requestAnimationFrame(f);})(%d);")
END_JS = "document.documentElement.classList.remove('hm-tx', 'hm-tx-go')"


def _eval_end_js() -> None:
    try:
        from aqt import mw
        mw.web.eval(END_JS)
    except Exception:
        pass


def _end_scale(tok: int) -> None:
    if _scale_tok == tok and not (_pending is not None and _pending["css"] and not _pending["same"]):
        _eval_end_js()


def _reveal(tok, cause="ready") -> None:
    """Fade now (ready with nothing held, or the time limit)."""
    global _pending, _scale_tok
    p = _pending
    if p is None or p["tok"] != tok:
        return
    _pending = None
    try:
        import time
        from aqt import mw
        from aqt.qt import QTimer
        t0 = next((s["t0"] for s in _stats if s.get("tok") == tok), None)
        info = {"wait_ms": None if t0 is None else round((time.perf_counter() - t0) * 1000), "cause": cause,
                "mode": getattr(_snap, "mode", None)}
        if cause in ("limit", "settle limit"):
            info["holds"] = sorted(p["holds"])
            info["ready"] = bool(p["ready"])
            info["settling"] = bool(p["settling"])
            if "bottom" in p["holds"]:
                info["bottom_started"] = bool(p["bottom_started"])
                info["bottom_seen"] = bool(p.get("bottom_seen"))
            if "top" in p["holds"]:
                info["top_started"] = bool(p["top_started"])
        _stat(tok, info)
        if p["css"] and not p["same"]:
            _scale_tok = tok
            mw.web.eval(GO_JS + FRAMES_JS % (SCALE_MS + 40, tok))
            QTimer.singleShot(SCALE_MS + 80, lambda: _end_scale(tok))
        if _snap is not None:
            snap = _snap

            def done():
                global _snap
                f = snap.frames
                gaps = [round((b - a) * 1000) for a, b in zip(f, f[1:])]
                _stat(tok, {"fade_frames": len(f), "fade_gap_ms": max(gaps) if gaps else None}, write=True)
                if _snap is snap:
                    _drop_snap()
            snap.fade(p["ms"], done)
        else:
            _write_log()
    except Exception:
        _drop_snap()
