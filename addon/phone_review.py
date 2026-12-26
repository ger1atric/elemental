"""
On a phone: an Undo button in the top bar while reviewing, with a dot in the color of the rating you
just gave (iOS only), wide answer buttons, low buttons under the home screens, and pictures that open
larger with a tap. (Taps and swipes are in touch.py.)

Phones and tablets only: touch.setup calls setup, which a computer never reaches.
"""

from __future__ import annotations

import json
import sys

from aqt import gui_hooks, mw
from aqt.qt import QTimer

from . import lang
from .lang import num, tx, txn

UNDO = "hmundo"
COLORS = {1: "#ff6b63", 2: "#f2a33c", 3: "#4cc77a", 4: "#5aa9ff"}      # Again, Hard, Good, Easy

_cfg = lambda: {}
_step = 0           # Anki's count of undoable changes, as last seen
_asked = False      # our button started the undo
_mine = 0           # how many of the latest ones were made while reviewing
_rated = None       # the rating just given, until the next answer is shown
_fresh = False      # its own change hasn't been counted yet


# ──────────────────────────────────────────────────────────────
# Undo
# ──────────────────────────────────────────────────────────────
def _css() -> str:
    from . import calm_home
    calm_home.ICON_PATHS["undo"] = '<path d="M8 5 4 9l4 4"/><path d="M4 9h10a5.5 5.5 0 0 1 0 11h-3"/>'
    return ("<style>html body #%(u)s { --ic: %(ic)s; transition: opacity .15s; } html:not(.hm-rv) body #%(u)s { display: none !important; }"
            "html body #%(u)s.hm-off { opacity: .3; pointer-events: none; }"
            # where Sync has its dot (calm_home.py, notch.py)
            "html body #%(u)s { position: relative; }"
            "html body #%(u)s[data-dot]::after { content: ''; position: absolute; top: 4px; left: 19px; width: 6px; height: 6px; border-radius: 50%%; background: var(--dot); animation: hmdot .2s ease-out; }"
            "html body #%(u)s[data-dot]:not(.hm-ic)::after { left: auto; right: 1px; top: 3px; }"
            "@media (max-width: 520px) { html body #%(u)s.hm-ic[data-dot]::after { left: 28px; top: 6px; } }"
            "html.hm-notch.hm-notch body #%(u)s[data-n][data-dot]::after { left: calc(50%% + 6px); right: auto; top: calc(50%% - 13px); }"
            "@keyframes hmdot { from { transform: scale(0); } }</style>" % {"u": UNDO, "ic": calm_home._mask("undo")})


def _links(links, toolbar) -> None:
    try:
        link = toolbar.create_link(UNDO, tx("Undo"), _undo, tip=tx("Undo"), id=UNDO)
        links.insert(next((i + 1 for i, l in enumerate(links) if 'id="decks"' in str(l)), 0), link)
    except Exception:
        pass


def _undo() -> None:
    global _asked
    if mw.state == "review" and _mine > 0:
        _asked = True
        mw.undo()


def _js(state: str) -> str:
    return ("(function(){document.documentElement.classList.toggle('hm-rv',%s);var e=document.getElementById('%s');"
            "if(!e)return;e.classList.toggle('hm-off',%s);var c=%s;"
            "if(c){e.style.setProperty('--dot',c);e.setAttribute('data-dot','');}else e.removeAttribute('data-dot');})();"
            % ("true" if state == "review" else "false", UNDO, "false" if _mine > 0 else "true", json.dumps(COLORS.get(_rated))))


def _show(state: str | None = None) -> None:
    try:
        mw.toolbar.web.eval(_js(state or mw.state))
    except Exception:
        pass


def _on_undo_state(info) -> None:
    """Only what was done while reviewing can be undone from there: a tap by accident shouldn't take
    back the import or the edits from before."""
    global _step, _mine, _asked, _rated, _fresh
    try:
        step = mw.col.undo_status().last_step
    except Exception:
        return
    if not info.can_undo:
        _mine = 0
    elif step != _step:
        if info.can_redo:           # something was undone
            _mine = max(0, _mine - 1)
        else:
            _mine = _mine + 1 if mw.state == "review" else 0
        if not _fresh:              # not the rating: an undo, a card put away, an edit
            _rated = None
        _fresh = False
    _step = step
    _show()
    if _asked and info.can_redo:
        _asked = False
        # Anki waits with the card until its window has the focus, which a tap on the bar may not give it
        QTimer.singleShot(50, _redraw)


def _redraw() -> None:
    if mw.state == "review":
        mw.reviewer.refresh_if_needed()


# ──────────────────────────────────────────────────────────────
# The rating's dot
# ──────────────────────────────────────────────────────────────
# It stays until the next answer is shown. (A color that came and went by itself wasn't seen on an
# iPhone, which draws nothing new while the next card is prepared.)
def ios() -> bool:
    return sys.platform == "ios"


def _on_answer(_reviewer, _card, ease) -> None:
    global _rated, _fresh
    _rated = ease if ease in COLORS and _cfg().get("touch_color", True) else None
    _fresh = True
    _show()


def _on_flip(*_args) -> None:
    global _rated, _fresh
    _fresh = False
    if _rated:
        _rated = None
        _show()


# ──────────────────────────────────────────────────────────────
# Answer buttons
# ──────────────────────────────────────────────────────────────
# The whole width of the bar, with the next interval (or the counts) inside the button instead of
# above it, so the bar is as tall as before and the same on both sides of the card. Not on a tablet.
# Kioku pads the page for the home indicator; without one the buttons keep off the edge themselves.
BUTTONS_CSS = """<style>@media (max-width: 520px) {
html body #outer { box-sizing: border-box; min-height: 62px; padding: 8px 12px max(0px, 8px - var(--kioku-safe-bottom, 0px)); }
html body #innertable, html body #innertable > tbody, html body #innertable > tbody > tr, html body #middle, html body #middle > center,
html body #middle table, html body #middle tbody { display: block; width: 100%; padding: 0 !important; }
html body #innertable > tbody > tr > td.stat { display: none !important; }
html body #middle tr { display: flex; gap: 6px; }
html body #middle td { display: block; flex: 1 1 0; min-width: 0; padding: 0 !important; }
html body #middle button { display: flex !important; flex-direction: column; align-items: center; justify-content: center; gap: 1px; box-sizing: border-box;
  width: 100%; min-width: 0 !important; height: 54px !important; margin: 0 !important; padding: 0 4px !important; border-radius: 14px !important; overflow: hidden;
  font-size: 16px !important; font-weight: 600 !important; line-height: 1.2 !important; -webkit-tap-highlight-color: transparent; touch-action: manipulation; }
html body #middle button .nobold, html body #middle button .stattxt { position: static !important; transform: none !important; font-size: 12px !important; line-height: 1.2 !important; }
html body #middle button:active { filter: brightness(1.35); }
html body:not(.nightMode):not(.night_mode) #middle button:active { filter: brightness(.9); }
}</style>"""

# The home screens' three or four buttons: one low row. Kioku makes them taller and leaves all the room
# the home indicator could want under them, about 120 points in all; here it's about 65.
HOME_CSS = """<style>@media (max-width: 520px) {
html { padding-bottom: 0 !important; }
html body, html body #outer { padding: 0 !important; margin: 0 !important; }
html body #header { box-sizing: border-box; margin: 0 auto !important; padding: 7px 6px max(7px, var(--kioku-safe-bottom, 0px) - 14px) !important; border-spacing: 0; }
html body #header, html body #header > tbody, html body #header > tbody > tr { display: block; width: 100%; }
html body #header td { width: 100%; display: flex; justify-content: center; gap: 6px; padding: 0 !important; }
html body #header td:has(button:nth-of-type(5)) { flex-wrap: wrap; }
html body #outer > #header button { flex: 0 1 auto; min-width: 0; height: 36px !important; min-height: 0 !important; margin: 0 !important; padding: 0 min(13px, 2.4vw) !important;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px !important; line-height: 1.2 !important; -webkit-tap-highlight-color: transparent; touch-action: manipulation; }
}</style>"""


# ──────────────────────────────────────────────────────────────
# Pictures
# ──────────────────────────────────────────────────────────────
# touch.py hands it every finger while a picture is open (window.hmPic.on), so nothing under it hears them.
PIC = r"""(function () {
  if (window.hmPic) return;
  var SKIP = '#io-wrapper,#io-overlay,#io-original,#image-occlusion-container,mjx-container,.MathJax', BG = '#06080b', MAX = 8;
  var box, img, sheet, w, h, z, x, y, g, last = 0, shut = 0, frame = 0, still = 0, W, H, at0 = [];
  // Fingers never touch the picture itself, only the box around it: an iPhone lifts a picture that's held,
  // to drag it to another app, and shrinks it to do so.
  // The picture and the white sheet behind a see-through one are moved by the phone's graphics
  // chip, once per frame: nothing on the page is laid out or drawn again as the fingers move.
  function draw() { frame = 0; var t = 'translate3d(' + x + 'px,' + y + 'px,0) scale(' + z + ')'; img.style.transform = t; if (sheet) sheet.style.transform = t; }
  function go() { if (!frame) frame = requestAnimationFrame(draw); }
  function glide(ms, ease) {
    if (frame) cancelAnimationFrame(frame);
    still = ms ? Date.now() + ms + 60 : 0;
    var t = ms ? 'transform ' + ms + 'ms ' + (ease || 'cubic-bezier(.2,.8,.3,1)') : 'none';
    img.style.transition = t; if (sheet) sheet.style.transition = t; draw();
  }
  function room() { return { x: Math.max(0, (w * z - W) / 2), y: Math.max(0, (h * z - H) / 2) }; }
  function keep(v, m) { return Math.max(-m, Math.min(m, v)); }
  // no empty room beside a picture that's larger than the screen; past its edge it follows a little
  function pull(v, m) { var k = keep(v, m); return k + (v - k) * .35; }
  function hold() { var r = room(); x = keep(x, r.x); y = keep(y, r.y); }
  function stop() {        // caught while it still moves: go on from where it is
    if (Date.now() > still) return;
    var t = getComputedStyle(img).transform, m = t && t !== 'none' && new DOMMatrixReadOnly(t);
    if (m && m.m11 > .05) { x = m.m41; y = m.m42; z = m.m11; }
    glide(0);
  }
  function mid(t) {
    var a = t[0], b = t[1] || a;
    return { x: (a.clientX + b.clientX) / 2 - W / 2, y: (a.clientY + b.clientY) / 2 - H / 2, d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) };
  }
  function grab(t, moved) { at0 = []; g = t.length ? { m: mid(t), n: Math.min(2, t.length), z: z, x: x, y: y, moved: moved } : null; }
  function speed() {       // of the last tenth of a second, in points per ms
    var b = at0[at0.length - 1], a = at0[0];
    return b && b.t - a.t > 10 && Date.now() - b.t < 60 ? { x: (b.x - a.x) / (b.t - a.t), y: (b.y - a.y) / (b.t - a.t) } : { x: 0, y: 0 };
  }
  function rest() { z = 1; x = y = 0; box.style.backgroundColor = BG; glide(260); }
  function bars(on) { pycmd('heatmap:touch:view:' + (on ? 1 : 0)); }
  var P = window.hmPic = {
    on: false,
    can: function (t) {
      var i = t && t.closest && t.closest('img'); if (!i || i.closest(SKIP) || !i.naturalWidth) return null;
      var r = i.getBoundingClientRect(); return r.width >= 70 && r.height >= 40 || r.height >= 70 && r.width >= 40 ? i : null;
    },
    open: function (i) {
      W = window.innerWidth; H = window.innerHeight;
      var r = i.getBoundingClientRect(), k = Math.min(W / i.naturalWidth, H / i.naturalHeight), at;
      w = i.naturalWidth * k; h = i.naturalHeight * k;
      at = 'position:absolute;display:block;width:' + w + 'px;height:' + h + 'px;left:' + (W - w) / 2 + 'px;top:' + (H - h) / 2 + 'px;';
      if (box) box.remove();
      box = document.createElement('div'); box.id = 'hmPicBox';
      box.style.cssText = 'position:fixed;inset:0;z-index:2147483600;background:' + BG + ';opacity:0;transition:opacity .2s;touch-action:none;overflow:hidden;-webkit-touch-callout:none;-webkit-user-drag:none;-webkit-user-select:none;user-select:none';
      img = document.createElement('img'); img.src = i.currentSrc || i.src; img.draggable = false; sheet = null;
      img.style.cssText = 'all:initial;' + at + 'max-width:none;max-height:none;pointer-events:none;-webkit-touch-callout:none;-webkit-user-drag:none;-webkit-user-select:none;user-select:none';
      if (/\.(svg|png|gif|webp)(\?|$)/i.test(img.src)) { sheet = document.createElement('div'); sheet.style.cssText = 'all:initial;' + at + 'background:#fff;pointer-events:none'; box.appendChild(sheet); }
      box.appendChild(img);
      box.insertAdjacentHTML('beforeend', '<button id="hmPicX" aria-label="Close" style="all:initial;position:absolute;right:10px;top:10px;width:44px;height:44px;border-radius:22px;background:rgba(42,51,65,.85);display:grid;place-items:center;transform:translateZ(0)"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#eef1f5" stroke-width="2" stroke-linecap="round"><path d="M5 5l14 14M19 5 5 19"/></svg></button>');
      box.addEventListener('gesturestart', function (e) { e.preventDefault(); });
      document.documentElement.appendChild(box);
      z = r.width / w; x = r.left + r.width / 2 - W / 2; y = r.top + r.height / 2 - H / 2; glide(0); void img.offsetWidth;
      P.on = true; g = null; last = 0; bars(true);
      box.style.opacity = 1; z = 1; x = y = 0; glide(240);
    },
    close: function (now) {
      if (!P.on) return;
      clearTimeout(shut); if (frame) { cancelAnimationFrame(frame); frame = 0; } bars(false);
      var b = box; b.style.opacity = 0;
      // it stays under the finger until the tap's own click has gone by
      setTimeout(function () { b.remove(); if (box === b) { box = null; } P.on = !!box; }, now ? 0 : 380);
    },
    touch: function (e) {
      if (!box || box.style.opacity === '0') return;
      var k = e.type;
      if (k === 'touchstart') {
        clearTimeout(shut); if (!g) stop();
        var x0 = e.target.closest && e.target.closest('#hmPicX');
        grab(e.touches, g ? 1 : e.touches.length > 1); if (g) g.x0 = x0; return;
      }
      if (k === 'touchmove') {
        if (!g) return;
        var m = mid(e.touches), r;
        if (g.n > 1 && e.touches.length > 1) {
          z = g.z * m.d / (g.m.d || 1);
          z = z < 1 ? Math.max(.6, 1 - (1 - z) * .5) : z > MAX ? Math.min(MAX * 1.3, MAX + (z - MAX) * .3) : z;
          x = m.x - (g.m.x - g.x) * z / g.z; y = m.y - (g.m.y - g.y) * z / g.z;
        } else {
          if (!g.moved) {
            if (Math.hypot(m.x - g.m.x, m.y - g.m.y) <= 8) return;
            g.moved = 1; g.m = m;           // from here on, so it doesn't jump by those 8
          }
          at0.push({ t: Date.now(), x: m.x, y: m.y }); while (at0.length > 2 && at0[at0.length - 1].t - at0[0].t > 100) at0.shift();
          x = g.x + m.x - g.m.x; y = g.y + m.y - g.m.y;
          if (z > 1.02) { r = room(); x = pull(x, r.x); y = pull(y, r.y); }
          else { x *= .5; if (y < 0) y *= .35; box.style.backgroundColor = 'rgba(6,8,11,' + (1 - Math.min(.5, Math.max(0, y) / 500)) + ')'; }
        }
        go(); return;
      }
      if (e.touches.length) { grab(e.touches, 1); return; }
      var o = g, v = speed(); g = null;
      if (!o) return;
      if (k === 'touchcancel') { if (z <= 1.02) rest(); else { z = Math.min(MAX, z); hold(); glide(220); } return; }
      var t = mid(e.changedTouches), at = Date.now();
      if (o.moved || Math.hypot(t.x - o.m.x, t.y - o.m.y) > 10) {
        var was = [x, y, z].join();
        if (z <= 1.02) { if (o.n < 2 && (y > 110 || y > 25 && v.y > .5)) P.close(); else rest(); return; }
        // let go while moving: it glides on and slows down, then stays. From where it is now: the last
        // move may not have been drawn yet
        glide(0); void img.offsetWidth;
        if (z > MAX) { x *= MAX / z; y *= MAX / z; z = MAX; }
        var fast = o.n < 2 && Math.hypot(v.x, v.y) > .15;
        if (fast) { x += v.x * 280; y += v.y * 280; }
        hold(); if ([x, y, z].join() !== was) glide(fast ? 700 : 260, fast ? 'cubic-bezier(.15,.75,.25,1)' : ''); return;
      }
      if (o.x0) { P.close(); return; }
      if (at - last < 300) {
        last = 0;
        if (z > 1.02) { z = 1; x = y = 0; } else { z = 2.5; x = -t.x * 1.5; y = -t.y * 1.5; hold(); }
        glide(260); return;
      }
      last = at; shut = setTimeout(function () { if (z <= 1.02) P.close(); }, 300);
    }
  };
  window.addEventListener('resize', function () { P.close(1); });      // the phone was turned
})();"""

# the bars above and below go dark with it; a tap on one closes the picture
_BARS = """(function (on) {
  var e = document.getElementById('hmDark');
  if (!on) { if (e) { e.style.opacity = 0; e.style.pointerEvents = 'none'; setTimeout(function () { e.remove(); }, 220); } return; }
  if (e) e.remove();
  e = document.createElement('div'); e.id = 'hmDark';
  e.style.cssText = 'position:fixed;inset:0;z-index:2147483600;background:#06080b;opacity:0;transition:opacity .2s;touch-action:none';
  e.onclick = function () { pycmd('heatmap:touch:view:x'); };
  document.documentElement.appendChild(e); void e.offsetWidth; e.style.opacity = 1;
})(%s);"""

_open = False


def view(what: str) -> None:
    """From the page: a picture opened (1) or closed (0), or a bar beside it was tapped (x)."""
    global _open
    if what == "x":
        _close()
        return
    _open = what == "1"
    for web in (mw.toolbar.web, mw.bottomWeb):
        try:
            web.eval(_BARS % ("true" if _open else "false"))
        except Exception:
            pass


def _close(*_args) -> None:
    if _open:
        try:
            mw.web.eval("if (window.hmPic) hmPic.close();")
        except Exception:
            pass


def _on_state(new_state, _old_state) -> None:
    global _rated
    if new_state != "review":
        _rated = None
    if _open:
        view("0")
    _show(new_state)


def _on_content(web_content, context) -> None:
    try:
        from aqt.deckbrowser import DeckBrowserBottomBar
        from aqt.overview import OverviewBottomBar
        from aqt.reviewer import ReviewerBottomBar
        from aqt.toolbar import TopToolbar
        if isinstance(context, TopToolbar):
            web_content.head += _css()
            web_content.body += f"<script>{_js(mw.state)}</script>"
        elif isinstance(context, ReviewerBottomBar):
            web_content.head += BUTTONS_CSS
        elif isinstance(context, (DeckBrowserBottomBar, OverviewBottomBar)):
            web_content.head += HOME_CSS
    except Exception:
        pass


def setup(cfg) -> None:
    global _cfg
    _cfg = cfg
    from . import calm_home
    calm_home._BAR_IDS["undo"] = UNDO       # one of ours, drawn as an icon
    gui_hooks.top_toolbar_did_init_links.append(_links)
    gui_hooks.webview_will_set_content.append(_on_content)
    gui_hooks.state_did_change.append(_on_state)
    gui_hooks.undo_state_did_change.append(_on_undo_state)
    if ios():
        gui_hooks.reviewer_did_answer_card.append(_on_answer)
        gui_hooks.reviewer_did_show_answer.append(_on_flip)
    gui_hooks.reviewer_did_show_question.append(_close)
    gui_hooks.reviewer_did_show_answer.append(_close)
