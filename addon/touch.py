"""
Taps and swipes on a phone, as in the official Anki app: tap the card to show the answer, tap the
left or right third of the answer for Again or Good, swipe right to go back to the decks. On the home
screens, pull down to sync.

Phones and tablets only (setup). On a computer nothing here runs and no page gets the script, which
itself listens to fingers only, never to a mouse or a trackpad.
"""

from __future__ import annotations

import json
import sys
import time

from aqt import gui_hooks, mw
from aqt.qt import QTimer

from . import phone_review

MSG = "heatmap:touch:"
SOON = .4           # a tap this soon after the card changed was meant for what was there before (s)

_cfg = lambda: {}
_ready = False
_changed = 0.0
_opened = False


def phone() -> bool:
    """Python itself was built for iOS or Android. (Not asked of the page or guessed from the
    window: a computer must never pass.)"""
    return sys.platform in ("ios", "android")


# It hears a finger before the page's own scripts do (on the window, on the way down). A swipe it
# uses goes no further: Kioku would ask about leaving full screen. Everything else passes through.
JS = r"""(function (TAP, SWIPE, PICS, WHAT) {
  if (window.hmTouch) return; window.hmTouch = 1;
  var ON = { passive: true, capture: true }, s = null, rolled = 0;
  var OWN = 'a,button,input,textarea,select,option,label,summary,audio,video,iframe,ret-marker,[onclick],[contenteditable=""],[contenteditable=true],[role=button]';
  function el(e) { return e.target && e.target.closest ? e.target : e.target && e.target.parentElement; }
  function zoomed() { var v = window.visualViewport; return !!v && v.scale > (window.__kiokuZoom || 1) * 1.01; }
  function chosen() { return !!String(window.getSelection()); }
  // something of its own to press: a link, a button, or anything the card shows a hand over
  function own(t) { return !t || !!t.closest(OWN) || getComputedStyle(t).cursor === 'pointer'; }
  function sideways(t) {
    var page = document.scrollingElement || document.documentElement;
    for (; t && t !== page && t !== document.body; t = t.parentElement) {
      var x = getComputedStyle(t).overflowX;
      if ((x === 'auto' || x === 'scroll') && t.scrollWidth > t.clientWidth + 2) return true;
      if (t.tagName === 'INPUT' && t.type === 'range') return true;
    }
    return page.scrollLeft > 0;
  }
  function typing() { var a = document.activeElement; return !!a && (/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) || a.isContentEditable); }
  function panel() { var m = window.RTMarker; return !!(m && m.isOpen && m.isOpen()); }
  // Back to the decks: the page goes with the finger and off to the right, and the decks are already
  // there under it, as they were when you left them (KEEP). Then the real ones come, in the same place.
  var EASE = 'cubic-bezier(.25,.8,.3,1)', U = null, tried = 0, gone = 0;
  function under() {
    if (tried) return U;
    tried = 1;
    try {
      var k = JSON.parse(sessionStorage.getItem('hmDecks') || 'null');
      if (!k || Date.now() - k.at > 144e5 || Math.abs(k.w - innerWidth) > 1) return null;      // old, or turned on its side
      var o = document.createElement('div'), f = document.createElement('iframe'), d = document.createElement('div');
      o.id = 'hmUnder';
      o.style.cssText = 'position:fixed;left:0;top:0;width:100%%;height:100%%;overflow:hidden;z-index:2147482000;pointer-events:none;visibility:hidden;' +
        'transform:translate3d(-100%%,0,0);background:var(--canvas,#2c2c2c);box-shadow:0 0 22px rgba(0,0,0,.35)';
      f.style.cssText = 'position:absolute;left:0;top:0;width:100%%;height:' + Math.max(k.h, innerHeight) + 'px;border:0;margin:0;background:none';
      d.style.cssText = 'position:absolute;inset:0;background:#000;opacity:.25';
      f.setAttribute('sandbox', 'allow-same-origin'); f.setAttribute('scrolling', 'no'); f.tabIndex = -1; o.setAttribute('aria-hidden', 'true');
      U = { o: o, f: f, d: d, ready: false };
      f.onload = function () {
        try { f.contentDocument.querySelectorAll('[data-hm-left]').forEach(function (e) { e.scrollLeft = +e.getAttribute('data-hm-left'); }); U.ready = !!f.contentDocument.querySelector('tr.deck'); } catch (e) {}
      };
      f.srcdoc = k.html;
      o.appendChild(f); o.appendChild(d); document.documentElement.appendChild(o);
    } catch (e) { U = null; }
    return U;
  }
  window.hmUnder = { drop: function () { if (U && !gone) { U.o.remove(); U = null; } tried = 1; try { sessionStorage.removeItem('hmDecks'); } catch (e) {} }, y: 0 };
  setTimeout(under, 1500);
  // on its way: the bars take their height for the decks, so nothing's out of line any more
  window.addEventListener('resize', function () { if (gone && U && hmUnder.y) { hmUnder.y = 0; put(U.f, 'none', { transform: 'translate3d(0,0,0)' }); } });
  function put(e, x, o) { e.style.transition = x; for (var k in o) e.style[k] = o[k]; }
  function move(x, ms) {
    var t = ms ? 'transform ' + ms + 'ms ' + EASE : 'none', w = window.innerWidth;
    document.querySelectorAll(WHAT).forEach(function (e) { put(e, t, { transform: x ? 'translate3d(' + x + 'px,0,0)' : ms ? 'translate3d(0,0,0)' : '' }); });
    if (!U || !U.ready) return;
    U.o.style.visibility = 'visible';
    put(U.o, t, { transform: 'translate3d(' + (x - w) + 'px,0,0)' });
    put(U.f, t, { transform: 'translate3d(' + (w - x) + 'px,' + (hmUnder.y || 0) + 'px,0)' });      // it stays where it is; only what covers it moves
    put(U.d, ms ? 'opacity ' + ms + 'ms ' + EASE : 'none', { opacity: .25 * (1 - x / w) });
  }
  function clip(on) { [document.documentElement, document.body].forEach(function (e) { e.style.overflowX = on ? 'clip' : ''; }); }      // the page doesn't get wider meanwhile
  function rest() { if (s && s.go) return; move(0, 0); if (U) U.o.style.visibility = 'hidden'; clip(false); }
  function settle(ms) { move(0, ms || 220); setTimeout(rest, (ms || 220) + 30); }
  function leave(from, v, say) {
    var w = window.innerWidth, ms = Math.round(Math.max(150, Math.min(300, (w - from) / Math.max(v, .9) * 1.4))), has = !!(U && U.ready);
    gone = 1; move(w, ms);
    if (has) setTimeout(function () { pycmd(say); }, ms + 20); else pycmd(say);
    setTimeout(function () { gone = 0; settle(); }, 6000);      // still here: put back
    return true;
  }
  // the Decks button goes the same way; false: nothing to show under the page
  window.hmLeave = function () {
    if (gone) return true;
    if (!U || !U.ready) return false;
    s = null; clip(true); move(0, 0); void U.o.offsetWidth;
    return leave(0, 1.6, 'heatmap:touch:home');
  };
  window.addEventListener('scroll', function () { rolled = Date.now(); }, ON);
  function open(e) { var p = window.hmPic; if (!p || !p.on) return false; s = null; e.stopImmediatePropagation(); p.touch(e); return true; }
  window.addEventListener('touchstart', function (e) {
    if (open(e)) return;
    s = null;
    if (gone) return;
    if (e.touches.length !== 1) return;
    var t = e.touches[0];
    s = { x: t.clientX, y: t.clientY, at: Date.now(), ts: e.timeStamp, t: el(e), busy: chosen() || typing() || panel() || zoomed(), still: Date.now() - rolled > 120 };
  }, ON);
  var raf = 0;
  function draw() { raf = 0; if (s && s.go) move(s.d, 0); }
  window.addEventListener('touchmove', function (e) {
    if (open(e)) return;
    if (gone) { e.preventDefault(); return; }
    if (!SWIPE || !s || s.busy || s.no) return;
    var t = e.touches[0], dx = t.clientX - s.x, dy = Math.abs(t.clientY - s.y);
    if (e.touches.length > 1) { s.no = 1; if (s.go) { s.go = 0; settle(); } return; }
    if (!s.go) {
      if (dx < -10 || (dy > 10 && dy >= dx / 2)) { s.no = 1; return; }
      if (dx > 3 && dx > dy) under();
      if (dx < 10 || dy >= dx / 2) return;
      if (rolled > s.at || Date.now() - s.at > 800 || chosen() || sideways(s.t)) { s.no = 1; return; }
      s.go = 1; s.x0 = s.x + 10; s.lx = s.x; s.lt = s.ts; s.v = 0; s.d = 0;      // a quick flick is only a few of these: its start counts
      clip(true);
    }
    e.preventDefault(); e.stopImmediatePropagation();
    var ms = e.timeStamp - s.lt;
    if (ms > 0) { s.v = .6 * (t.clientX - s.lx) / ms + .4 * s.v; s.lx = t.clientX; s.lt = e.timeStamp; }
    s.d = Math.max(0, Math.min(window.innerWidth, t.clientX - s.x0));
    if (!raf) raf = requestAnimationFrame(draw);
  }, { passive: false, capture: true });
  window.addEventListener('touchcancel', function (e) { if (open(e)) return; var b = s; s = null; if (b && b.go) settle(); }, ON);
  window.addEventListener('touchend', function (e) {
    if (open(e)) return;
    var b = s; s = null;
    if (gone) { e.stopImmediatePropagation(); return; }
    var t = e.changedTouches[0], dx = b && t.clientX - b.x, dy = b && t.clientY - b.y, took = b && Date.now() - b.at;
    if (b && b.go) {
      e.stopImmediatePropagation();
      var v = e.timeStamp - b.lt > 90 ? 0 : b.v;            // it had stopped
      if (!e.touches.length && (b.d > window.innerWidth / 3 && v > -.2 || b.d > 24 && v > .35)) leave(b.d, v, 'heatmap:touch:back');
      else settle();
      return;
    }
    if (!b || e.touches.length || b.busy || chosen() || rolled > b.at) return;
    if (!b.still || Math.abs(dx) > 10 || Math.abs(dy) > 10 || took > 400 || own(b.t)) return;
    // the sides are for rating, on a picture too: only its part in the middle opens it
    var x = t.clientX / window.innerWidth, side = x < 1 / 3 ? 'left' : x > 2 / 3 ? 'right' : '';
    var p = PICS && !(TAP && side) && window.hmPic && hmPic.can(b.t);
    if (p) { hmPic.open(p); return; }
    if (TAP) pycmd('heatmap:touch:' + (side || 'middle'));
  }, ON);
})(%s, %s, %s, %s);"""


# The deck list, as it looks when you leave it: kept for the page after it to show under itself (JS, under).
# Nothing in it runs or can be pressed.
KEEP = r"""(function () {
  if (window.hmKeep) return; window.hmKeep = 1;
  window.addEventListener('pagehide', function () {
    try {
      if (!document.querySelector('tr.deck')) return;
      document.querySelectorAll('body *').forEach(function (e) { if (e.scrollLeft > 0) e.setAttribute('data-hm-left', e.scrollLeft); });
      var c = document.documentElement.cloneNode(true), st = document.createElement('style');
      c.querySelectorAll('script,noscript,iframe,meta,#hmPullDot,.at-dim,.at-card').forEach(function (e) { e.remove(); });
      c.classList.add('hm-go', 'hm-done');
      st.textContent = '*,*::before,*::after{animation-duration:0s!important;animation-delay:0s!important;transition:none!important}';
      c.querySelector('head').appendChild(st);
      sessionStorage.setItem('hmDecks', JSON.stringify({ at: Date.now(), w: innerWidth, h: innerHeight, html: '<!doctype html>' + c.outerHTML.replace(/ on[a-z]+="[^"]*"/g, '') }));
    } catch (e) { try { sessionStorage.removeItem('hmDecks'); } catch (x) {} }
  });
})();"""


# Pull the page down from its top, as to reload one in a browser: a round Sync icon comes along, lights
# up once it's far enough, and letting go then syncs. (The top bar's own icon turns while it does.)
PULL = r"""(function () {
  if (window.hmPull) return; window.hmPull = 1;
  var ON = { passive: true, capture: true }, FAR = 110, s = null, dot = null;
  var ICON = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">%s</svg>';
  function top() { return (document.scrollingElement || document.documentElement).scrollTop <= 0; }
  // a window over the page, or something that scrolls by itself
  function busy(t) {
    var a = document.activeElement, v = window.visualViewport;
    if (a && (/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) || a.isContentEditable) || v && v.scale > (window.__kiokuZoom || 1) * 1.01) return true;
    for (; t && t !== document.body && t !== document.documentElement; t = t.parentElement) {
      var c = getComputedStyle(t);
      if (c.position === 'fixed' || (/auto|scroll/.test(c.overflowY) && t.scrollHeight > t.clientHeight + 2)) return true;
    }
    return !!document.querySelector('.at-dim, .at-card');
  }
  function show(d) {
    if (!dot) {
      dot = document.createElement('div'); dot.id = 'hmPullDot'; dot.innerHTML = ICON;
      dot.style.cssText = 'position:fixed;left:50%%;top:-46px;width:38px;height:38px;margin-left:-19px;border-radius:50%%;z-index:2147483000;display:grid;place-items:center;pointer-events:none;' +
        'background:var(--canvas-elevated,#2c2c2c);color:var(--fg,#eee);box-shadow:0 2px 10px rgba(0,0,0,.35)';
      document.documentElement.appendChild(dot);
    }
    var k = Math.min(1, d / FAR), far = d >= FAR;
    dot.style.transition = 'none'; dot.style.opacity = far ? 1 : .25 + .4 * k;
    dot.style.transform = 'translate3d(0,' + (66 * k + Math.min(14, Math.max(0, d - FAR) * .1)) + 'px,0) rotate(' + 270 * k + 'deg)' + (far ? ' scale(1.12)' : '');
    s.far = far;
  }
  function away(sync) {
    if (!dot) return;
    var e = dot; dot = null; e.removeAttribute('id');
    e.style.transition = 'transform ' + (sync ? 500 : 200) + 'ms ease-in-out, opacity 200ms ' + (sync ? 350 : 0) + 'ms';
    e.style.transform = sync ? 'translate3d(0,66px,0) rotate(630deg)' : 'translate3d(0,0,0) rotate(0deg)'; e.style.opacity = 0;
    setTimeout(function () { e.remove(); }, sync ? 600 : 260);
  }
  window.addEventListener('touchstart', function (e) {
    if (s && s.go) away();
    s = null;
    if (e.touches.length !== 1 || !top()) return;
    var t = e.target && e.target.closest ? e.target : null;
    if (t && !busy(t)) s = { x: e.touches[0].clientX, y: e.touches[0].clientY };
  }, ON);
  window.addEventListener('touchmove', function (e) {
    if (!s || s.no) return;
    var t = e.touches[0], dx = Math.abs(t.clientX - s.x), dy = t.clientY - s.y;
    if (!s.go) {
      if (e.touches.length > 1 || dy < -6 || dx > 10 && dx > dy / 2) { s.no = 1; return; }
      if (dy < 16) return;
      if (!top()) { s.no = 1; return; }
      s.go = 1;
    }
    show(Math.max(0, dy - 16));
  }, ON);
  window.addEventListener('touchend', function () { var b = s; s = null; if (!b || !b.go) return; away(b.far); if (b.far) pycmd('heatmap:touch:sync'); }, ON);
  window.addEventListener('touchcancel', function () { var b = s; s = null; if (b && b.go) away(); }, ON);
})();"""


def _pull_js() -> str:
    from . import calm_home
    return PULL % calm_home.ICON_PATHS["sync"] if _cfg().get("touch_sync", True) else ""


# An iPhone zooms the page when you type in a box whose text it draws smaller than 16, which Kioku's
# interface size can make of any size. Not when the page may not be zoomed at all.
NO_ZOOM = ("""<script>if (/iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1)) (function () {
  var m = document.querySelector('meta[name=viewport]');
  if (!m) { m = document.createElement('meta'); m.name = 'viewport'; m.content = 'width=device-width, initial-scale=1'; document.head.appendChild(m); }
  m.content += ', maximum-scale=1';
})();</script>""")


def narrow() -> bool:
    """A phone, upright: not a tablet."""
    return phone() and mw.width() <= 520


def _js(tap: bool) -> str:
    cfg = _cfg()
    b = lambda on: "true" if on else "false"
    what = "#qa" if tap else "body > *:not(script):not(style):not(link)"
    pics = bool(tap and cfg.get("touch_pics", True))
    js = JS % (b(tap and cfg.get("touch_taps", True)), b(cfg.get("touch_swipe", True)), b(pics), json.dumps(what))
    return phone_review.PIC + js if pics else js


def _on_content(web_content, context) -> None:
    try:
        from aqt.deckbrowser import DeckBrowser
        from aqt.overview import Overview
        from aqt.reviewer import Reviewer
        if isinstance(context, (DeckBrowser, Overview)):
            web_content.head += f"<script>{_pull_js()}</script>"
        if isinstance(context, DeckBrowser):
            web_content.head += f"<script>{KEEP}</script>"
        if isinstance(context, (Reviewer, Overview)):
            web_content.head += f"<script>{_js(isinstance(context, Reviewer))}</script>"
    except Exception:
        pass


def _on_congrats(web) -> None:
    """The "Congratulations" page, which Anki loads another way."""
    try:
        if web is mw.web and mw.state == "overview":
            web.eval(_js(False))
            web.eval(_pull_js())
    except Exception:
        pass


def _on_change(*_args) -> None:
    global _changed
    _changed = time.monotonic()
    QTimer.singleShot(400, _line_up)        # once the bars have their height


# ──────────────────────────────────────────────────────────────
# Back to the decks (the pages' part is in JS and KEEP)
# ──────────────────────────────────────────────────────────────
_home_top = None        # how far down the window the page starts on the deck list
_line = 0               # what the page up now was last told
_going = 0              # the Decks button's last press


def _top() -> int:
    from aqt.qt import QPoint
    return mw.web.mapTo(mw, QPoint(0, 0)).y()


def _will_leave(new, old) -> None:
    global _home_top, _line, _going
    _going += 1
    try:
        if old == "deckBrowser":
            _home_top = _top()
        _line = 0
    except Exception:
        pass


def _line_up() -> None:
    """The decks under the page go where they'll really be: outside full screen the bar above can
    be taller there than here."""
    global _line
    try:
        y = 0 if _home_top is None else _home_top - _top()
        if y != _line:
            _line = y
            mw.web.eval("if(window.hmUnder)hmUnder.y=%d" % y)
    except Exception:
        pass


def forget_decks(*_args) -> None:
    """The kept deck list no longer looks right: another theme or other settings."""
    if _ready:
        try:
            mw.web.eval("window.hmUnder?hmUnder.drop():sessionStorage.removeItem('hmDecks')")
        except Exception:
            pass


def _decks_button(original):
    """The Decks button slides the page off as a swipe does, where there's something to show under it."""
    def go(toolbar):
        global _going
        if mw.state not in ("review", "overview") or not _moving():
            return original(toolbar)
        _going += 1
        mine = _going

        def told(sliding):
            if not sliding and mine == _going and mw.state in ("review", "overview"):
                original(toolbar)
        mw.web.evalWithCallback("!!(window.hmLeave&&hmLeave())", told)
        QTimer.singleShot(1500, lambda: told(False))      # no word from the page
    return go


def _moving() -> bool:
    try:
        from . import brand, lowpower
        return brand.motion_ok(lowpower.motion(_cfg()))
    except Exception:
        return False


def _on_message(handled, message, _context):
    if not isinstance(message, str) or not message.startswith(MSG):
        return handled
    try:
        _act(message[len(MSG):])
    except Exception:
        import traceback
        print(traceback.format_exc())
    return True, None


def _act(what: str) -> None:
    cfg, rv = _cfg(), mw.reviewer
    if what.startswith("view:"):
        phone_review.view(what[5:])
        return
    if what == "sync":
        # not over a sync that's still running (Anki would open its log)
        if cfg.get("touch_sync", True) and mw.state in ("deckBrowser", "overview") and not mw.media_syncer.is_syncing():
            mw.on_sync_button_clicked()
        return
    if what in ("back", "home"):
        if (what == "home" or cfg.get("touch_swipe", True)) and mw.state in ("review", "overview"):
            from . import moments
            moments.quiet_return()          # the decks are on screen already: nothing draws itself again
            mw.moveToState("deckBrowser")
        return
    if not cfg.get("touch_taps", True) or mw.state != "review" or time.monotonic() - _changed < SOON:
        return
    if rv.state == "question":
        rv._getTypedAnswer()            # Show Answer, with anything typed
    elif rv.state == "answer" and what in ("left", "right"):
        rv._answerCard(1 if what == "left" else 3)


# ──────────────────────────────────────────────────────────────
# Full screen
# ──────────────────────────────────────────────────────────────
def can_fill() -> bool:
    """An iPhone in Kioku. (An iPad's full screen only hides Anki's bars, and its menu bar is the
    way back.)"""
    try:
        s = mw.screen().size()
        return sys.platform == "ios" and min(s.width(), s.height()) <= 520
    except Exception:
        return False


def _open_full() -> None:
    """Once, when Anki opens: Anki's own View → Full Screen, which Kioku says how to leave."""
    global _opened
    first, _opened = not _opened, True
    if first and can_fill() and _cfg().get("touch_full", True):
        QTimer.singleShot(0, _fill)


def _fill() -> None:
    try:
        if mw.fullscreen or not mw.isVisible():
            return
        app = mw.app
        app.activeWindow = lambda: mw       # Anki switches the window in front: not a message over it
        try:
            mw.on_toggle_full_screen()
        finally:
            del app.activeWindow
        meta = mw.pm.meta
        if meta.get("elemental_full_told"):
            from aqt.utils import closeTooltip
            closeTooltip()                  # how to leave it: said the first time only
        else:
            meta["elemental_full_told"] = True
    except Exception:
        pass


def setup(cfg) -> None:
    global _cfg, _ready
    if _ready or not phone():
        return
    _ready, _cfg = True, cfg
    gui_hooks.webview_will_set_content.append(_on_content)
    gui_hooks.webview_did_inject_style_into_page.append(_on_congrats)
    gui_hooks.webview_did_receive_js_message.append(_on_message)
    gui_hooks.reviewer_did_show_question.append(_on_change)
    gui_hooks.reviewer_did_show_answer.append(_on_change)
    gui_hooks.profile_did_open.append(_open_full)
    gui_hooks.state_will_change.append(_will_leave)
    gui_hooks.theme_did_change.append(forget_decks)
    try:
        from aqt.toolbar import Toolbar
        Toolbar._deckLinkHandler = _decks_button(Toolbar._deckLinkHandler)
    except Exception:
        pass
    phone_review.setup(cfg)
