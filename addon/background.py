"""
Background photo — a photo behind Anki's main screens that changes once a day.

The photos are either one of the built-in ones (builtin_backgrounds/, shipped with the
add-on; credits in CREDITS.txt there) or your own: whatever is in user_files/backgrounds
(that folder survives updates). For your own photos, in "daily" mode the photo changes when Anki's day rolls over (your "next day starts at"
hour), stays the same however often Anki is restarted, and changes even if Anki is left
open overnight: the next screen drawn after the rollover gets the new one. Every photo
is shown once before any is shown again. "launch" changes it each time the profile
opens instead; "fixed" keeps one chosen photo.

The photo is a fixed layer under each page (body::before), faint enough that the text
stays readable: one strength for the deck list, overview and bars, a separate, usually
much lower one for the review screen (and its bars: the top bar switches while you review). One photo a day at one address, so the web view
loads it once and reuses it.

Off by default (background_enabled).
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import sys
import time
from urllib.parse import quote

from aqt import gui_hooks, mw
from aqt.qt import QEvent, QObject, QPoint, Qt, QTimer

from . import photo_copies, top_strip

from . import lang
from .lang import num, tx, txn

PICS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp")
BUILTIN = {             # file stem: name shown in Settings (the first 13 go with photo themes)
    "highland_mist": "Highland Mist",
    "forest_trail": "Forest Trail",
    "rolling_hills": "Rolling Hills",
    "starlight": "Starlight",
    "na_pali": "N\u0101 Pali",
    "wanaka_dusk": "W\u0101naka Dusk",
    "antelope_canyon": "Antelope Canyon",
    "moraine_lake": "Moraine Lake",
    "glenfinnan": "Glenfinnan",
    "yosemite_snow": "Yosemite Snow",
    "mount_fuji": "Mount Fuji",
    "golden_gate": "Golden Gate",
    "poppy_field": "Poppy Field",
    "dusk": "Dusk",
    "glacier_lagoon": "Glacier Lagoon",
    "black_sand": "Black Sand",
    "coast": "Coast",
    "waterfall": "Waterfall",
    "canyon": "Canyon",
}
DEFAULTS = {
    "background_enabled": False,
    "background_source": "builtin:dusk",   # mine (your folder) | builtin:<stem>
    "background_rotation": "daily",        # daily | launch | fixed
    "background_image": "",                # the photo for "fixed"
    "background_opacity_main": 0.6,        # deck list, overview, top and bottom bars
    "background_opacity_review": 0.1,      # review screen
    "background_in_review": True,
    "background_on_bars": True,            # top toolbar and bottom bar
}

_addon_dir = os.path.dirname(__file__)
_dir = os.path.join(_addon_dir, "user_files")
FOLDER = os.path.join(_dir, "backgrounds")
BUILTIN_DIR = os.path.join(_addon_dir, "builtin_backgrounds")
_STATE = os.path.join(_dir, "background_state.json")

_get_config = None
_pkg = ""
_state = None           # {"current", "seen": [...], "until": day cutoff (s)}
_launch_pending = True  # "launch" mode: pick a new photo at the next profile open


def setup(get_config, module_name: str) -> None:
    global _get_config, _pkg
    _get_config = get_config
    _pkg = mw.addonManager.addonFromModule(module_name)
    os.makedirs(FOLDER, exist_ok=True)
    mw.addonManager.setWebExports(module_name, r"(user_files/backgrounds|user_files/photo_copies|user_files/theme_photos|user_files/photos|builtin_backgrounds|builtin_backgrounds/small)/[^/]+")
    gui_hooks.webview_will_set_content.append(_on_set_content)
    gui_hooks.webview_did_inject_style_into_page.append(_on_ts_page)
    gui_hooks.profile_did_open.append(_on_profile_open)
    gui_hooks.state_did_change.append(_on_state_change)
    gui_hooks.reviewer_did_show_question.append(lambda _card: top_strip.match_color())
    _watch_layout()
    _start_sky()
    photo_copies.watch()
    if sys.platform == "darwin":
        gui_hooks.profile_did_open.append(_finish_old)
    gui_hooks.sync_did_finish.append(fetch)         # there's a connection, and maybe a theme from another device


def _finish_old() -> None:
    if sys.platform != "darwin":
        return
    from . import mac_wallpapers
    QTimer.singleShot(8000, mac_wallpapers.finish_old)      # once Anki has settled


def fetch(*_args) -> None:
    """Get the photo in use if it isn't here (photo_packs)."""
    try:
        from . import photo_packs
        photo_packs.ensure(_get_config())
    except Exception:
        pass


def arrived(stem: str) -> None:
    """A built-in photo was downloaded: where its small copy stands in for it, it takes over."""
    conf = _cfg()
    if not conf["background_enabled"] or conf["background_source"] != f"builtin:{stem}":
        return
    _swap([small_rel(stem)], photo_rel(stem))
    top_strip.sync(_above)


def _cfg() -> dict:
    conf = dict(DEFAULTS)
    try:
        conf.update({k: v for k, v in _get_config().items() if k in DEFAULTS})
    except Exception:
        pass
    return conf


# ──────────────────────────────────────────────────────────────
# Which photo
# ──────────────────────────────────────────────────────────────
def photos() -> list[str]:
    try:
        return sorted(f for f in os.listdir(FOLDER)
                      if f.lower().endswith(PICS) and not f.startswith("."))
    except OSError:
        return []


def _load() -> dict:
    global _state
    if _state is None:
        try:
            with open(_STATE, encoding="utf-8") as f:
                _state = json.load(f)
        except Exception:
            _state = {}
    return _state


def _save() -> None:
    try:
        tmp = _STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_state, f)
        os.replace(tmp, _STATE)
    except Exception:
        pass


def _next_cutoff() -> float:
    try:
        return float(mw.col.sched.day_cutoff)
    except Exception:
        return time.time() + 3600       # no collection yet: look again in an hour


def _advance(st: dict, files: list[str]) -> None:
    """Move to a photo not yet shown this round; start a new round once all have been."""
    cur = st.get("current")
    seen = [f for f in st.get("seen", []) if f in files]
    left = [f for f in files if f not in seen and f != cur]
    if not left:
        seen = []
        left = [f for f in files if f != cur] or files
    st["current"] = random.choice(left)
    st["seen"] = seen + [st["current"]]


_credits = None


def credit(stem: str) -> tuple[str, str] | None:
    """(photographer, photo page) for a built-in photo, from builtin_backgrounds/CREDITS.txt
    (lines like "coast.webp   Leo_Visions   https://unsplash.com/photos/…")."""
    global _credits
    if _credits is None:
        _credits = {}
        try:
            with open(os.path.join(BUILTIN_DIR, "CREDITS.txt"), encoding="utf-8") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 3 and parts[0].endswith(".webp") and parts[-1].startswith("http"):
                        _credits[parts[0][:-5]] = (" ".join(parts[1:-1]), parts[-1])
        except OSError:
            pass
    return _credits.get(stem)


def credit_text(stem: str) -> str:
    """The credit line for a named photo, or ""."""
    from . import photo_packs
    if stem in photo_packs.PACKS:
        return tx("Photos: {name}", name=photo_packs.PACKS[stem]["credit"])
    c = credit(stem)
    return tx("Photo: {name} · Unsplash", name=c[0]) if c else ""


def _themes():
    from . import themes
    return themes


def _personal(stem: str) -> dict | None:
    """A personal photo theme's photo (themes.PERSONAL), else None."""
    try:
        return _themes().PERSONAL.get(stem)
    except Exception:
        return None


def _file_now(mine: dict) -> str:
    """A personal theme's photo; for one that follows the sun, the picture nearest to now."""
    if mine.get("frames"):
        try:
            from . import sky
            a, b, p = sky.now(mine["frames"], mine.get("places"))
            return a if p < .5 else b
        except Exception:
            pass
    return mine["file"]


def builtin_file(stem: str) -> str | None:
    """Full path of a named photo: a built-in one, or a personal photo theme's."""
    mine = _personal(stem) if stem not in BUILTIN else None
    if mine:
        path = os.path.join(_themes().PERSONAL_PHOTOS, _file_now(mine))
        return path if os.path.exists(path) else None
    if stem not in BUILTIN:
        return None
    from . import photo_packs
    return next((p for p in (os.path.join(BUILTIN_DIR, stem + ".webp"), photo_packs.photo_file(stem)) if os.path.exists(p)), None)


def small_rel(stem: str) -> str:
    return f"builtin_backgrounds/small/{stem}.jpg"


def card_file(stem: str) -> str | None:
    """A named photo for its card in Settings: a built-in one's small copy, which is there
    before the photo is and is quicker to read."""
    small = os.path.join(_addon_dir, *small_rel(stem).split("/"))
    return small if stem in BUILTIN and os.path.exists(small) else builtin_file(stem)


def scenes(stem: str) -> tuple | None:
    """For a photo theme that follows the sun: its sunrise, midday, sunset and night
    pictures (full paths), for its card in Settings. Only day and night for one made from
    two pictures. None for one with a single photo."""
    mine = _personal(stem) if stem not in BUILTIN else None
    if not mine or not mine.get("frames"):
        return None
    from . import sky
    four = sky.scenes(mine["frames"])
    # the pictures mac_wallpapers made to go between the two don't count
    if len({f[0] for f in mine["frames"] if not re.search(r"_[rsme]\d+\.jpg$", f[0])}) == 2:
        four = four[1::2]
    return tuple(os.path.join(_themes().PERSONAL_PHOTOS, f) for f in four)


def photo_rel(stem: str) -> str | None:
    """A named photo's path relative to the add-on folder (with "/"), or None. For a built-in one
    that isn't downloaded, its small copy."""
    path = builtin_file(stem)
    if not path:
        return small_rel(stem) if stem in BUILTIN else None
    mine = _personal(stem) if stem not in BUILTIN else None
    return f"user_files/theme_photos/{_file_now(mine)}" if mine else os.path.relpath(path, _addon_dir).replace(os.sep, "/")


def named_photos() -> list[tuple[str, str]]:
    """(stem, name) of every named photo that's here, for the Photo menu: built-in, then personal."""
    out = [(stem, label) for stem, label in BUILTIN.items() if builtin_file(stem)]
    try:
        t = _themes()
        out += [(k, t.THEMES[k]["name"]) for k in t.PERSONAL if builtin_file(k)]
    except Exception:
        pass
    return out


def position() -> str:
    """Where the photo sits on the main screens: a personal theme can set it (to keep
    something near an edge in view), else centered."""
    src = str(_cfg()["background_source"])
    mine = _personal(src[len("builtin:"):]) if src.startswith("builtin:") else None
    return mine["position"] if mine else "center"


def _merge_cfg(conf: dict | None) -> dict:
    if conf is None:
        return _cfg()
    merged = dict(DEFAULTS)
    merged.update({k: v for k, v in conf.items() if k in DEFAULTS})
    return merged


def current_path(conf: dict | None = None) -> str | None:
    """Path of the photo to show now, relative to the add-on folder (with "/"), or None."""
    conf = _merge_cfg(conf)
    if not conf["background_enabled"]:
        return None
    src = str(conf["background_source"])
    if src.startswith("builtin:"):
        return photo_rel(src[len("builtin:"):])
    name = current(conf)
    if not name:
        return None
    small = photo_copies.lookup(os.path.join(FOLDER, name))     # far larger than the screen: its copy
    return f"user_files/{photo_copies.FOLDER_NAME}/{small}" if small else f"user_files/backgrounds/{name}"


def uses_folder() -> bool:
    conf = _cfg()
    return bool(conf["background_enabled"] and not str(conf["background_source"]).startswith("builtin:"))


def use_copy(path: str, name: str) -> None:
    """A photo's screen-sized copy is ready: pages showing the photo change to it, once it has
    loaded, so nothing blinks. (They look the same; the copy takes far less memory.)"""
    _swap([f"user_files/backgrounds/{os.path.basename(path)}", f"user_files/{photo_copies.FOLDER_NAME}/{name.split('_')[0]}_"],
          f"user_files/{photo_copies.FOLDER_NAME}/{name}")


def _swap(was: list, now: str) -> None:
    """Pages showing was[0] (or anything that starts with was[1]) change to now."""
    if top_strip._phone():
        _phone_push()
        return
    old, new = [url(was[0]), url(was[1]) if len(was) > 1 else "-"], url(now)
    for w in _views():
        try:
            w.eval("(function(a,b){var s=document.getElementById('hm-background');if(!s)return;"
                   "var m=s.textContent.match(/url\\(\"([^\"]+)\"\\)/);if(!m||m[1]===b||(m[1]!==a[0]&&m[1].indexOf(a[1])!==0))return;"
                   "var i=new Image();i.src=b;i.decode().then(function(){s.textContent=s.textContent.split(m[1]).join(b);window.hmGlass&&hmGlass();})"
                   ".catch(function(){});})(%s,%s)" % (json.dumps(old), json.dumps(new)))
        except Exception:
            pass


def _sky() -> str | None:
    """CSS for the background now when it follows the sun: one picture partly faded into
    the next. None for an ordinary photo."""
    got = _sky_now()
    if not got:
        return None
    a, b, p = got
    u = [f'url("{url("user_files/theme_photos/" + f)}")' for f in (a, b)]
    return f"-webkit-cross-fade({u[0]},{u[1]},{100 * p:.1f}%)"


def _sky_now() -> tuple | None:
    """(this picture, the next one, how far between them) when it follows the sun."""
    conf = _cfg()
    src = str(conf["background_source"])
    if not conf["background_enabled"] or not src.startswith("builtin:"):
        return None
    mine = _personal(src[len("builtin:"):])
    if not mine or not mine.get("frames"):
        return None
    try:
        from . import sky
        return sky.now(mine["frames"], mine.get("places"))
    except Exception:
        return None


def _above() -> tuple | None:
    """What goes above the top bar where the window reaches under the clock (see top_strip)."""
    conf = _cfg()
    rel = current_path() if conf["background_on_bars"] else None
    if not rel:
        return None
    sky, folder = _sky_now(), os.path.join(_dir, "theme_photos")
    files = [os.path.join(folder, f) for f in sky[:2]] if sky else [os.path.join(_addon_dir, *rel.split("/"))]
    return files, sky[2] if sky else 0.0, float(conf[_bar_key()]), position()


# Both pictures are loaded before the switch, or the photo would blink away while the new one loads.
# Then, if asked to, it says when the change has been drawn (a folded top bar never draws).
_SKY_JS = """(function(css,say){
  function tell(){var m=say;say='';if(m)try{pycmd(m)}catch(e){}}
  function told(){if(!say)return;requestAnimationFrame(function(){requestAnimationFrame(tell)});
    setTimeout(tell,document.hidden?0:120)}
  if(!document.getElementById('hm-background')){told();return}
  var n=window.hmSkyN=(window.hmSkyN||0)+1,pics=(css.match(/url\\("[^"]+"\\)/g)||[]).map(function(u){
    var i=new Image();i.src=u.slice(5,-2);return i});
  Promise.all(pics.map(function(i){return i.decode().catch(function(){})})).then(function(){
    if(n!==window.hmSkyN)return;
    window.hmSkyPics=pics;
    document.documentElement.style.setProperty('--hm-sky',css);told()})
})(%s,%s)"""
BREAK_S = 600           # not moved on for this long: fade to the time it is now instead of jumping
BREAK_MS = 800


def _push_sky() -> None:
    """Move the sky on in the pages that are up. One small redraw, then nothing until the
    next one; skipped while the window can't be seen. After a break it fades, under a picture
    of the window: many small redraws would each cost the web view memory."""
    try:
        if not mw.isVisible() or mw.isMinimized():
            return
        gap, _push_sky.at = time.time() - _push_sky.at, time.time()
        if top_strip._phone():
            _phone_push()
            return
        css = _sky()
        if not css or css == _push_sky.last:
            return
        _push_sky.last = css
        top_strip.sync(_above)
        views, say = _views(), [""] * 3
        if gap > BREAK_S:
            try:
                from . import transitions
                say = transitions.over(len(views), BREAK_MS) or say
            except Exception:
                pass
        for w, msg in zip(views, say):
            w.eval(_SKY_JS % (json.dumps(css), json.dumps(msg)))
    except Exception:
        pass


def _back(*_args) -> None:
    """Anki is in front again, or its window is back: don't wait for the timer."""
    if top_strip._phone():
        if _args and _args[0] != Qt.ApplicationState.ApplicationActive:
            return
        QTimer.singleShot(60, lambda: _phone_push(True))
        return
    if time.time() - _push_sky.at > 130:
        QTimer.singleShot(60, _push_sky)


_push_sky.last = None
_push_sky.at = 0.0
_sky_timer = None


def _start_sky() -> None:
    global _sky_timer
    try:
        _sky_timer = QTimer(mw if isinstance(mw, QObject) else None)
        _sky_timer.timeout.connect(_push_sky)
        _sky_timer.start(120_000)
        _push_sky.at = time.time()
        from aqt.qt import QApplication
        QApplication.instance().applicationStateChanged.connect(_back)
    except Exception:
        _sky_timer = None


def in_review(conf: dict | None = None) -> bool:
    """Whether a visible photo (opacity > 0) shows behind the cards in review."""
    c = _merge_cfg(conf)
    if not c["background_in_review"] or not c["background_enabled"]:
        return False
    try:
        if float(c["background_opacity_review"]) <= 0:
            return False
    except (TypeError, ValueError):
        return False
    return bool(current_path() if conf is None else current_path(c))


def on_bars(conf: dict | None = None, state: str | None = None) -> bool:
    """Whether a visible photo (opacity > 0) shows on the top bar."""
    c = _merge_cfg(conf)
    if not c["background_on_bars"] or not c["background_enabled"]:
        return False
    st = getattr(mw, "state", None) if state is None else state
    key = "background_opacity_review" if c["background_in_review"] and st == "review" else "background_opacity_main"
    try:
        if float(c[key]) <= 0:
            return False
    except (TypeError, ValueError):
        return False
    return bool(current_path() if conf is None else current_path(c))


def current(conf: dict | None = None) -> str | None:
    """Today's photo from your folder (file name), or None when off or the folder is
    empty. Moving on to the next photo happens here, the first time it's asked for after
    it's due."""
    global _launch_pending
    conf = conf or _cfg()
    if not conf["background_enabled"]:
        return None
    files = photos()
    if not files:
        return None
    mode = conf["background_rotation"]
    if mode == "fixed" and conf["background_image"] in files:
        return conf["background_image"]
    st = _load()
    had = st.get("current")
    if mode == "launch":
        due = _launch_pending
    else:
        due = time.time() >= st.get("until", 0)
    if due or had not in files:
        _advance(st, files)
        st["until"] = _next_cutoff()
        _launch_pending = False
        _save()
        if had and had != st["current"]:
            # Changed while Anki is open (the day rolled over): the top bar isn't redrawn
            # with each screen, so redraw it to match.
            QTimer.singleShot(0, _redraw_toolbar)
    return st["current"]


def next_photo() -> str | None:
    """Skip to the next photo now; it stays for the rest of the day."""
    files = photos()
    if not files:
        return None
    st = _load()
    _advance(st, files)
    st["until"] = _next_cutoff()
    _save()
    redraw()
    return st["current"]


def _on_profile_open() -> None:
    global _launch_pending
    _launch_pending = True


# ──────────────────────────────────────────────────────────────
# Drawing it
# ──────────────────────────────────────────────────────────────
def url(rel: str) -> str:
    return f"/_addons/{quote(_pkg)}/{quote(rel)}"


def _css(rel: str, opacity: float, position: str = "center", live: bool = False, box=None, shared: bool = False) -> str:
    # live: the strength can change without a redraw (the top bar, on entering and leaving review)
    # box: (top, height) of the whole window area in this page's px; the photo is sized to that
    #   area and this page shows the part behind it, so the top bar, the main screen and the
    #   bottom bar make one picture with no seam. Kept current by _push_boxes.
    op = f"var(--hm-bg-opacity,{float(opacity):.3f});transition:opacity .25s" if live else f"{float(opacity):.3f}"
    if box or shared:
        where = ((f':root{{--hm-ph-top:{box[0]}px;--hm-ph-h:{box[1]}px}}' if box else '') +
                 'body::before{content:"";position:fixed;left:0;right:0;'
                 'top:var(--hm-ph-top,0px);height:var(--hm-ph-h,100%);')
    else:
        where = 'body::before{content:"";position:fixed;top:0;left:0;right:0;bottom:0;'
    if top_strip._phone() and (shared or box):
        return _phone_css(where, position, op, float(opacity))
    sky = _sky() if shared or box else None         # follows the sun; _push_sky moves it on
    pic = f"var(--hm-sky,{sky})" if sky else f'url("{url(rel)}")'
    return (where + 'z-index:-99;'
            f'pointer-events:none;background:{pic} {position}/cover no-repeat;'
            f'opacity:{op}}}')


# On a phone the photo could go missing from a page: an iPhone short of memory lets go of a page's
# pictures, and a cross-fade with one of its two gone draws nothing at all. So there the two are
# plain pictures, one over the other (which together look the same as the cross-fade), the page
# keeps hold of both, asks again for one that didn't load, and draws them again when Anki comes
# back to the front.
def _phone_pics() -> tuple | None:
    """(the photo, the next one or "", how far between them), as page addresses."""
    got = _sky_now()
    if got:
        a, b, p = got
        if a == b:
            b, p = "", 0.0
        return url("user_files/theme_photos/" + a), b and url("user_files/theme_photos/" + b), round(p, 3)
    rel = current_path()
    return (url(rel), "", 0.0) if rel else None


def _phone_css(where: str, position: str, op: str, opacity: float) -> str:
    got = _phone_pics()
    if not got:
        return ""
    a, b, p = got
    strength, _, fade = op.partition(";")       # the top bar's can change, with a short fade
    look = f"pointer-events:none;{fade + ';' if fade else ''}background-position:{position};background-size:cover;background-repeat:no-repeat;"
    under = where.replace("body::before", "html::before")
    # over the photo at o·p; the one under it so that the two add up to o
    o, q = strength, "var(--hm-mix)"
    return (f":root{{--hm-mix:{min(p, .999)}}}"
            + under + f'z-index:-99;{look}background-image:var(--hm-pic-a,url("{a}"));'
            f"opacity:calc({o}*(1 - {q})/(1 - {o}*{q}))}}"
            + where.split("}")[-1] + f'z-index:-99;{look}background-image:var(--hm-pic-b,{f"""url("{b}")""" if b else "none"});'
            f"opacity:calc({o}*{q})}}")


_PHONE_JS = r"""(function (a, b, p) {
  if (!window.hmPhoto) {
    var now = null, held = {}, turn = 0, seen = 0, css = document.documentElement.style;
    // the picture, loaded and ready to draw; one that doesn't load is asked for again, by another name
    function get(u, n, me) {
      return new Promise(function (done) {
        var i = new Image(), src = u + (n ? '?again=' + Date.now() : '') + (me ? '#' + me : '');
        i.onload = function () { i.decode().catch(function () {}).then(function () { done({ i: i, src: src, n: n }); }); };
        i.onerror = function () { if (n < 5) setTimeout(function () { get(u, n + 1, me).then(done); }, 400 << n); else done(null); };
        i.src = src;
      });
    }
    function draw(first) {
      if (!now) return;
      var me = ++turn, w = now, us = [w.a, w.b].filter(Boolean);
      Promise.all(us.map(function (u) { return get(u, 0, first ? 0 : me); })).then(function (got) {
        if (me !== turn || got.indexOf(null) >= 0) return;
        held = got;                     // held on to, so they aren't let go of
        if (first && !got.some(function (g) { return g.n; })) return;       // the page has them already
        // a new name for the same picture: the page draws it again
        var name = function (g) { return g ? 'url("' + g.src + '")' : 'none'; };
        css.setProperty('--hm-pic-a', name(got[0])); css.setProperty('--hm-pic-b', name(got[1]));
        css.setProperty('--hm-mix', Math.min(w.p, .999));
      });
    }
    function back() { if (document.hidden || Date.now() - seen < 1000) return; seen = Date.now(); draw(); }
    window.hmPhoto = function (a, b, p, again) {
      var first = !now, same = now && now.a === a && now.b === b;
      now = { a: a, b: b, p: p };
      if (again) back(); else if (!same) draw(first); else css.setProperty('--hm-mix', Math.min(p, .999));
    };
    window.hmPhoto.held = function () { return held; };
    document.addEventListener('visibilitychange', back);
    window.addEventListener('pageshow', function (e) { if (e.persisted) back(); });
  }
  window.hmPhoto(a, b, p, %s);
})(%s);"""


def _phone_js(again: bool = False) -> str:
    got = _phone_pics()
    return _PHONE_JS % ("true" if again else "false", ", ".join(json.dumps(x) for x in got)) if got else ""


def _phone_push(again: bool = False) -> None:
    """Move the photo on with the sun in the pages that are up, or have them draw it again."""
    if not again and _sky_now() is None:
        return
    js = _phone_js(again)
    if not js:
        return
    top_strip.sync(_above)
    # only pages that show the photo (not review with it turned off there)
    js = "if(document.getElementById('hm-background')){%s}" % js
    for w in _views():
        w.eval(js)


# ──────────────────────────────────────────────────────────────
# One picture across the window: each web view (top bar, main screen, bottom bar) knows where
# it sits in the window area, and that is pushed again whenever any of them moves or resizes
# (the top bar folding away, the bottom bar growing, the window resizing).

def _views():
    return [w for w in (getattr(mw, "toolbarWeb", None), getattr(mw, "web", None), getattr(mw, "bottomWeb", None)) if w]


def _box(web):
    """(top, height) of the window area as seen from this view, in its page's px."""
    try:
        area = mw.form.centralwidget
        z = float(web.zoomFactor() or 1)
        y = web.mapTo(area, QPoint(0, 0)).y()
        h = area.height()
        if h <= 0:
            return None
        over = top_strip.height()           # on a phone the photo starts above the top bar
        if over and _cfg()["background_on_bars"]:
            y, h = y + over, h + over
        return -round(y / z), round(h / z)
    except Exception:
        return None


def _push_boxes() -> None:
    _push.pending = False
    top_strip.sync(_above)
    try:
        if not current_path():
            return
    except Exception:
        return
    for w in _views():
        b = _box(w)
        if b:
            try:
                w.eval("(function(s){s.setProperty('--hm-ph-top','%dpx');s.setProperty('--hm-ph-h','%dpx');})"
                       "(document.documentElement.style)" % b)
            except Exception:
                pass


def _push() -> None:
    if not _push.pending:
        _push.pending = True
        QTimer.singleShot(0, _push_boxes)


_push.pending = False


class _LayoutWatch(QObject):
    KINDS = (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show, QEvent.Type.Hide)

    def eventFilter(self, obj, evt):
        try:
            if obj is mw:
                if evt.type() == QEvent.Type.WindowStateChange:
                    _back()
                if evt.type() in (QEvent.Type.ContentsRectChange, QEvent.Type.WindowStateChange) or (
                        evt.type() == QEvent.Type.Resize and top_strip.height()):
                    _push()
            elif evt.type() in self.KINDS:
                _push()
        except Exception:
            pass
        return False


_watcher = None
UNDER = 2           # how far the main view goes on under the bottom bar (points)


def _tuck(*_args) -> None:
    """Now and then the main view's last row isn't painted (Qt's doing) and stays a black line
    above the bottom bar. So the view goes on a little under the bar, which covers that row."""
    try:
        lay, bar = mw.mainLayout, mw.bottomWeb
        i = lay.indexOf(bar)
        if i < 1:
            return
        if lay.itemAt(i - 1).spacerItem() is None:
            lay.insertSpacing(i, -UNDER)
            i += 1
        # what's above the bar: the main view, or another add-on's splitter that holds it
        above = lay.itemAt(i - 2).widget() if i > 1 else None
        kids = bar.parentWidget().children()
        if above is not None and kids.index(above) > kids.index(bar):
            above.stackUnder(bar)
    except Exception:
        pass


def _watch_layout() -> None:
    global _watcher
    _tuck()
    try:
        if _watcher is None:
            _watcher = _LayoutWatch(mw if isinstance(mw, QObject) else None)
        for w in [mw.form.centralwidget] + _views():
            w.installEventFilter(_watcher)
        mw.installEventFilter(_watcher)
    except Exception:
        pass


def _bar_key() -> str:
    """The top bar matches the screen under it: the review strength while you review."""
    conf = _cfg()
    return "background_opacity_review" if conf["background_in_review"] and mw.state == "review" else "background_opacity_main"


def _layer_for(context) -> tuple[str, str] | None:
    """(strength key, position) for the screens that get the photo, else None."""
    from aqt.deckbrowser import DeckBrowser, DeckBrowserBottomBar
    from aqt.overview import Overview, OverviewBottomBar
    from aqt.reviewer import Reviewer, ReviewerBottomBar
    from aqt.toolbar import TopToolbar
    conf = _cfg()
    if isinstance(context, (DeckBrowser, Overview)):
        return "background_opacity_main", "center"
    if isinstance(context, Reviewer):
        return ("background_opacity_review", "center") if conf["background_in_review"] else None
    if not conf["background_on_bars"]:
        return None
    if isinstance(context, TopToolbar):
        return _bar_key(), "top"
    if isinstance(context, (DeckBrowserBottomBar, OverviewBottomBar)):
        return "background_opacity_main", "bottom"
    if isinstance(context, ReviewerBottomBar):
        key = "background_opacity_review" if conf["background_in_review"] else "background_opacity_main"
        return key, "bottom"
    return None


def _web_for(context):
    from aqt.toolbar import TopToolbar
    from aqt.deckbrowser import DeckBrowserBottomBar
    from aqt.overview import OverviewBottomBar
    from aqt.reviewer import ReviewerBottomBar
    if isinstance(context, TopToolbar):
        return getattr(mw, "toolbarWeb", None)
    if isinstance(context, (DeckBrowserBottomBar, OverviewBottomBar, ReviewerBottomBar)):
        return getattr(mw, "bottomWeb", None)
    return getattr(mw, "web", None)


def _on_set_content(web_content, context) -> None:
    try:
        layer = _layer_for(context)
        if layer is None:
            return
        rel = current_path()
        if rel:
            from aqt.toolbar import TopToolbar
            live = isinstance(context, TopToolbar)
            web = _web_for(context)
            box = _box(web) if web is not None else None
            # one picture: every view uses the photo's own position (a view not laid out yet
            # gets its box from the push that follows)
            web_content.head += (f"<style id='hm-background'>"
                                 f"{_css(rel, _cfg()[layer[0]], position(), live, box, shared=True)}</style>")
            if top_strip._phone():
                web_content.head += f"<script>{_phone_js()}</script>"
            _push()
    except Exception:
        pass


def _on_ts_page(web) -> None:
    # The "Congratulations, you've finished" screen is a separate page Anki loads itself.
    try:
        if os.path.basename(web.page().url().path()) not in ("congrats", "congrats.html"):
            return
        rel = current_path()
        if not rel:
            return
        css = _css(rel, _cfg()["background_opacity_main"], position(), box=_box(web), shared=True)
        web.eval("(() => { const s = document.createElement('style'); s.id = 'hm-background'; s.textContent = %s;"
                 " document.head.appendChild(s); })();" % json.dumps(css))
        if top_strip._phone():
            web.eval(_phone_js())
    except Exception:
        pass


def _on_state_change(new_state: str, old_state: str) -> None:
    _tuck()             # an add-on may have put its own splitter in since
    if "review" not in (new_state, old_state):
        return
    top_strip.sync(_above)
    try:
        conf = _cfg()
        if conf["background_enabled"] and conf["background_on_bars"]:
            mw.toolbar.web.eval("document.documentElement.style.setProperty('--hm-bg-opacity', %s)"
                                % json.dumps(f"{float(conf[_bar_key()]):.3f}"))
    except Exception:
        pass


def _redraw_toolbar() -> None:
    _push()
    try:
        mw.toolbar.draw()
    except Exception:
        pass


def look(conf: dict) -> tuple:
    """What the background shows: the theme and the photo."""
    keys = ["heatmap_theme", "background_enabled", "background_source"]
    if conf.get("background_source") == "mine":
        keys += ["background_image", "background_rotation"]
    return tuple(conf.get(k) for k in keys)


def redraw_now() -> None:
    """Anki leaves a reset for later while another window is in front (Settings, closing):
    draw the deck list or the deck's screen now, so the fade isn't left waiting."""
    try:
        page = {"deckBrowser": mw.deckBrowser, "overview": mw.overview}.get(mw.state)
        if page is not None and page._refresh_needed:
            page.refresh_if_needed()
    except Exception:
        pass


def redraw() -> None:
    """Show a changed photo or theme on the screens that are up now."""
    from . import transitions
    transitions.cover()
    _redraw_toolbar()
    try:
        if mw.state == "deckBrowser":
            mw.deckBrowser.refresh()
        elif mw.state == "overview":
            mw.overview.refresh()
        else:
            mw.reset()
    except Exception:
        pass


def backdrop() -> dict | None:
    """Today's photo for windows that draw their own page (Time Estimate Accuracy)."""
    rel = current_path()
    if not rel:
        return None
    return {"url": url(rel), "path": os.path.join(_addon_dir, *rel.split("/")),
            "opacity": _cfg()["background_opacity_main"], "size": "cover", "position": position()}


# ──────────────────────────────────────────────────────────────
# Photos from the Custom Background add-on
# ──────────────────────────────────────────────────────────────
def other_addon() -> dict | None:
    """The Custom Background Image add-on, if installed: {"folder", "photos", "enabled",
    "name"} with the photos this folder doesn't have yet."""
    for name, mod in list(sys.modules.items()):
        if not (name.endswith(".adjust_css") and hasattr(mod, "add_bg_img")):
            continue
        pkg = name.split(".")[0]
        try:
            folder = os.path.join(mw.addonManager.addonsFolder(pkg), "user_files", "background")
            theirs = [f for f in os.listdir(folder) if f.lower().endswith(PICS) and not f.startswith(".")]
            meta = mw.addonManager.addonMeta(pkg) or {}
        except Exception:
            continue
        mine = set(photos())
        return {"folder": folder, "photos": sorted(f for f in theirs if f not in mine),
                "enabled": not meta.get("disabled", False),
                "name": meta.get("name") or "Custom Background Image"}
    return None


def copy_from_other() -> int:
    other = other_addon()
    if not other:
        return 0
    n = 0
    for f in other["photos"]:
        try:
            shutil.copy2(os.path.join(other["folder"], f), os.path.join(FOLDER, f))
            n += 1
        except OSError:
            pass
    return n
