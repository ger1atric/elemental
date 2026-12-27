"""
Session wrap: when you stop reviewing, the deck screen (the overview, or Anki's
"Congratulations" page once the deck is done) shows a short summary of that session:
cards, time, retention and focus, your weaker areas, and the cards you keep forgetting.

- A session is everything you answered from entering the review screen to leaving it.
  Fewer than MIN_CARDS answers: no summary.
- Weaker areas: the day view's topics (day_view._topic_keys), only topics with at least
  TOPIC_MIN reviews this session, lowest retention first, at most TOPICS_SHOWN.
- Often forgotten: cards missed this session that have lapsed FORGOT_MIN or more times
  (or carry Anki's leech tag), most lapses first.
- It stays on that deck's screen until you close it, start reviewing again, or the day ends.
- Aether's finished-deck screen shows the same details for the whole day in that deck
  (today), inside its own card (details_html).

Read-only: day_view.collect reads through estimator.connect (SELECTs only), and it runs
after the review screen has closed.
"""

from __future__ import annotations

import html
import json
import math
import time

from aqt import mw, gui_hooks

from . import lowpower
from . import estimator as E


def _dv():
    from . import day_view
    return day_view

from . import lang
from .lang import num, tx, txn

MIN_CARDS = 10
TOPIC_MIN = 5
TOPICS_SHOWN = 3
FORGOT_MIN = 4
FORGOT_SHOWN = 3

_get_config = lambda: {}
_start = None           # (time the review screen opened, deck id)
_wrap = None            # the last session's summary, or None
_closed = False
_data = {}              # today's answers as last read: {"key", "data"}
_shown = None           # the summary whose buttons are on screen (what the clicks act on)
_gen = 0                # monotonic guard against stale async results
_pending = None         # {"gen", "day", "did", "path"} while computing asynchronously
_awaiting_inject = None # generation waiting for #hm-wrap-slot to be populated
_render_theme = None    # (gen, (night, accent, photo, glass)) captured inside _HomeDark
_ready_cb = None        # (gen, fn) optional one-shot callback when async wrap finishes (Aether congrats)

_INJECT_JS = r"""(function(html, fade, gen){
  var slot = document.getElementById('hm-wrap-slot');
  if (!slot) {
    window.__hmWrapPending = {html: html, fade: fade, gen: gen};
    return;
  }
  if (slot.firstChild) return;
  if (slot.dataset.hmWrapGen && Number(slot.dataset.hmWrapGen) !== gen) return;
  window.__hmWrapPending = null;
  slot.innerHTML = html;
  var w = slot.querySelector('#hm-wrap');
  if (w && fade) {
    w.style.opacity = '0';
    w.style.transition = 'opacity .18s ease';
    requestAnimationFrame(function(){
      requestAnimationFrame(function(){ w.style.opacity = '1'; });
    });
  }
})(%s, %s, %d);"""


def setup(get_config) -> None:
    global _get_config
    _get_config = get_config
    # before the new screen is drawn, so the overview already has the summary (or its slot)
    for hook, fn in ((gui_hooks.state_will_change, _on_state),
                     (gui_hooks.profile_will_close, _reset),
                     (gui_hooks.webview_did_inject_style_into_page, _on_page_injected)):
        try:
            hook.remove(fn)
        except Exception:
            pass
        hook.append(fn)


def enabled(cfg: dict) -> bool:
    return bool(cfg.get("session_wrap", True))


def _reset() -> None:
    global _start, _wrap, _closed, _data, _shown, _gen, _pending, _awaiting_inject, _render_theme, _ready_cb
    _gen += 1
    _start, _wrap, _closed, _data, _shown = None, None, False, {}, None
    _pending, _awaiting_inject, _render_theme, _ready_cb = None, None, None, None


def _on_state(new_state: str, old_state: str) -> None:
    global _start, _wrap, _closed, _gen, _pending, _awaiting_inject, _render_theme, _ready_cb
    try:
        if new_state == "review" and old_state != "review":
            _gen += 1
            _start = (time.time(), _deck_id())
            _wrap, _closed, _pending, _awaiting_inject = None, False, None, None
            _render_theme, _ready_cb = None, None
            if enabled(_get_config()):
                mw.progress.timer(3000, _get_ready, False)
        elif old_state == "review" and new_state != "review" and _start:
            start, did = _start
            _start = None
            _gen += 1
            _wrap, _pending, _awaiting_inject = None, None, None
            _render_theme, _ready_cb = None, None
            if new_state in ("overview", "deckBrowser") and enabled(_get_config()):
                _start_async(start, did)
        elif old_state == "overview" and new_state != "overview":
            _awaiting_inject, _render_theme, _ready_cb = None, None, None
    except Exception:
        import traceback
        traceback.print_exc()


def _on_page_injected(web) -> None:
    global _awaiting_inject
    try:
        if web is not mw.web or mw.state != "overview" or _awaiting_inject is None:
            return
        gen = _awaiting_inject
        if gen != _gen:
            _awaiting_inject = None
            return
        w = current(_get_config())
        if w:
            _awaiting_inject = None
            _inject(w, gen)
    except Exception:
        pass


def _start_async(start: float, did: int) -> None:
    """Kick off session wrap calculation off the main thread after the cheap pre-check."""
    global _pending, _awaiting_inject
    if not mw.col or not mw.col.db:
        return
    n = _count_since(start)
    if n is not None and n < MIN_CARDS:
        return
    dv = _dv()
    if hasattr(dv, "_ensure_setup"):
        dv._ensure_setup()
    snap = dv.collect_snapshot()
    ro, path = snap["ro"], snap["path"]
    day = dv._today(ro)
    rev_row = mw.col.db.first("SELECT max(id), count() FROM revlog")
    rev_key = (day, path) + tuple(rev_row) if rev_row else None
    cached = _data["data"] if rev_key is not None and _data.get("key") == rev_key else None
    gen = _gen
    _pending = {"gen": gen, "day": day.isoformat(), "did": did, "path": path}

    def work():
        if cached is not None:
            ans = [a for a in cached["answers"] if a["rid"] >= start * 1000]
            if len(ans) < MIN_CARDS:
                return rev_key, cached, None
            if any(a["ease"] == 1 for a in ans):
                conn = E.connect(path)
                try:
                    return rev_key, cached, _summarize(ans, cached, did, conn=conn)
                finally:
                    conn.close()
            return rev_key, cached, _summarize(ans, cached, did, conn=None)
        conn = E.connect(path)
        try:
            data = dv._collect_from(day, None, snap, conn=conn)
            ans = [a for a in data["answers"] if a["rid"] >= start * 1000]
            if len(ans) < MIN_CARDS:
                return rev_key, data, None
            return rev_key, data, _summarize(ans, data, did, conn=conn)
        finally:
            conn.close()

    def done(fut):
        global _pending, _data, _wrap, _awaiting_inject, _ready_cb
        cb = None
        if _ready_cb is not None and _ready_cb[0] == gen:
            cb = _ready_cb[1]
            _ready_cb = None
        if _pending is not None and _pending["gen"] == gen:
            _pending = None
        exc = fut.exception()
        if gen != _gen:
            return
        if exc is not None:
            if _awaiting_inject == gen:
                _awaiting_inject = None
            import traceback
            traceback.print_exception(type(exc), exc, exc.__traceback__)
            return
        rkey, data, w = fut.result()
        if not mw.col or mw.col.path != path:
            if _awaiting_inject == gen:
                _awaiting_inject = None
            return
        if _closed or not enabled(_get_config()):
            if _awaiting_inject == gen:
                _awaiting_inject = None
            return
        if rkey is not None and data is not None:
            _data = {"key": rkey, "data": data}
        if w is None:
            if _awaiting_inject == gen:
                _awaiting_inject = None
            if cb is not None and mw.state == "overview":
                try:
                    cb()
                except Exception:
                    import traceback
                    traceback.print_exc()
            return
        if w["day"] != dv._today(dv._rollover()).isoformat():
            if _awaiting_inject == gen:
                _awaiting_inject = None
            return
        _wrap = w
        if cb is not None and mw.state == "overview":
            if _awaiting_inject == gen:
                _awaiting_inject = None
            try:
                cb()
            except Exception:
                import traceback
                traceback.print_exc()
            return
        if _awaiting_inject == gen and mw.state == "overview" and (not w["did"] or w["did"] == _deck_id()):
            _inject(w, gen)

    try:
        try:
            mw.taskman.run_in_background(work, done, uses_collection=False)
        except TypeError:       # Anki before 2.1.45
            mw.taskman.run_in_background(work, done)
    except Exception:
        if _pending is not None and _pending["gen"] == gen:
            _pending = None
        if _awaiting_inject == gen:
            _awaiting_inject = None
        raise


def _get_ready() -> None:
    """Your usual day (medians of the last 30) is most of the summary's work, and today's answers
    don't change it: worked out in the background once a day, so leaving review doesn't wait."""
    try:
        if mw.state != "review" or not mw.col:
            return
        dv = _dv()
        path, ro = mw.col.path, dv._rollover()
        start = dv._day_start(dv._today(ro), ro)
        no_new = bool(_get_config().get("exclude_new_cards_from_retention", False))

        def work():
            conn = E.connect(path)      # uses AnkiReader fallback when Windows locks the db
            try:
                dv._usual(conn, start, None, ro, no_new, path)
            finally:
                conn.close()

        done = lambda fut: fut.exception()
        try:
            mw.taskman.run_in_background(work, done, uses_collection=False)
        except TypeError:       # Anki before 2.1.45
            mw.taskman.run_in_background(work, done)
    except Exception:
        pass


def _deck_id() -> int:
    try:
        return int(mw.col.decks.get_current_id())
    except Exception:
        return 0


# ──────────────────────────────────────────────────────────────
# The numbers
# ──────────────────────────────────────────────────────────────
def _count_since(start: float) -> int | None:
    """Cheap indexed upper bound on answers since start (epoch seconds), or None on error."""
    try:
        if not mw.col or not mw.col.db:
            return None
        n = mw.col.db.scalar("SELECT count() FROM revlog WHERE id >= ?", int(start * 1000))
        return int(n or 0)
    except Exception:
        return None


def summary(start: float, did: int = 0, day=None) -> dict | None:
    """The summary of everything answered since start (epoch seconds) on day (today when
    None), or None when that's fewer than MIN_CARDS answers."""
    if day is None:
        n = _count_since(start)
        if n is not None and n < MIN_CARDS:
            return None
    dv = _dv()
    data = _collect(dv._today(dv._rollover())) if day is None else dv.collect(day)
    ans = [a for a in data["answers"] if a["rid"] >= start * 1000]
    if len(ans) < MIN_CARDS:
        return None
    return _summarize(ans, data, did)


def _collect(day) -> dict:
    """The day's answers, read once: leaving review for a finished deck needs them twice."""
    global _data
    rev_row = mw.col.db.first("SELECT max(id), count() FROM revlog")
    key = (day, mw.col.path) + tuple(rev_row) if rev_row else None
    if key is None or _data.get("key") != key:
        _data = {"key": key, "data": _dv().collect(day)}
    return _data["data"]


def has_today_cache() -> bool:
    """True if today's answers are already cached for the current collection/revlog state."""
    try:
        if not mw.col or not mw.col.db:
            return False
        dv = _dv()
        day = dv._today(dv._rollover())
        rev_row = mw.col.db.first("SELECT max(id), count() FROM revlog")
        if not rev_row:
            return False
        return _data.get("key") == (day, mw.col.path) + tuple(rev_row)
    except Exception:
        return False


def today(deck_ids) -> dict | None:
    """The summary of everything answered today in these decks (None: nothing yet). Time and
    retention follow the heatmap's rules, since the heatmap is on the same screen: long idle
    answers left out of the time, relearning answers counted in the retention."""
    dv = _dv()
    data = _collect(dv._today(dv._rollover()))
    ids = {int(d) for d in deck_ids}
    ans = [a for a in data["answers"] if a["did"] in ids]
    if not ans:
        return None
    w = _summarize(ans, data)
    cfg = data["cfg"]
    if cfg.get("exclude_idle_cards", True):
        idle = int(cfg.get("idle_threshold_secs", 60) * 1000)
        w["secs"] = sum(a["ms"] for a in ans if a["ms"] <= idle) / 1000
    learned = bool(cfg.get("exclude_new_cards_from_retention", False))
    kept = [a["ease"] > 1 for a in ans if a["kind"] != "new" and not (learned and a["type"] == 0)]
    w["ret_day"] = sum(kept) / len(kept) if kept else None
    return w


def _summarize(ans: list, data: dict, did: int = 0, conn=None) -> dict:
    cfg = data["cfg"]
    reviews = [a for a in ans if a["type"] == 1]
    ret = sum(a["ease"] > 1 for a in reviews) / len(reviews) if reviews else None
    u = data.get("usual") or {}
    m = data.get("model")
    focus = lohi = None
    if m is not None:
        xs = [a["x"] for a in ans if a["x"] is not None and not math.isnan(a["x"])]
        st = E.lock_stats(xs) if len(xs) >= E.LOCK_MIN else None
        if st is not None:
            focus, lohi = st["score"], tuple(m.lock_range)
    t0 = ans[0]["rid"] / 1000
    t1 = ans[-1]["rid"] / 1000 + ans[-1]["ms"] / 1000
    missed = list(dict.fromkeys(a["cid"] for a in ans if a["ease"] == 1))
    return {"day": data["date"].isoformat(), "did": did, "n": len(ans), "t0": t0, "t1": t1,
            "secs": sum(a["ms"] for a in ans) / 1000,     # answer time, like the day view (breaks left out)
            "pace": sum(a["ms"] for a in ans) / 1000 / len(ans),
            "ret": ret, "usual_ret": u.get("ret"), "focus": focus, "lohi": lohi,
            "areas": weaker_areas(ans, cfg, data["decks"]), "missed": missed,
            "forgot": forgotten(ans, conn=conn)}


def weaker_areas(ans: list, cfg: dict, decks: dict) -> list:
    """[{label, sub, rev, pass}], lowest retention first, among topics with TOPIC_MIN+ reviews."""
    _mode, keys = _dv()._topic_keys(ans, cfg, decks)
    groups = {}
    for a, ks in zip(ans, keys):
        if a["type"] != 1:
            continue
        for k, (label, sub) in ks.items():
            g = groups.setdefault(k, {"label": label, "sub": sub, "rev": 0, "pass": 0})
            g["rev"] += 1
            g["pass"] += a["ease"] > 1
    if len(groups) < 2:             # one topic (or one deck): nothing to compare
        return []
    ok = [g for g in groups.values() if g["rev"] >= TOPIC_MIN]
    ok.sort(key=lambda g: (g["pass"] / g["rev"], -g["rev"]))
    return ok[:TOPICS_SHOWN]


def forgotten(ans: list, conn=None) -> list:
    """[(lapses, cid, text)] for cards missed this session that keep lapsing, most first."""
    missed = {}
    for a in ans:
        if a["ease"] == 1:
            missed.setdefault(a["cid"], a["text"])
    if not missed:
        return []
    own = conn is None
    if own:
        conn = E.connect(mw.col.path)
    try:
        ids = ",".join(str(int(c)) for c in missed)
        rows = conn.execute(f"SELECT c.id, c.lapses, n.tags FROM cards c JOIN notes n ON n.id = c.nid "
                            f"WHERE c.id IN ({ids})").fetchall()
    finally:
        if own:
            conn.close()
    out = []
    for cid, lapses, tags in rows:
        leech = "leech" in str(tags).lower().split()
        if lapses >= FORGOT_MIN or leech:
            out.append((int(lapses), int(cid), missed[cid]))
    out.sort(key=lambda t: (-t[0], t[1]))
    return out


# ──────────────────────────────────────────────────────────────
# The panel
# ──────────────────────────────────────────────────────────────
def current(cfg: dict) -> dict | None:
    """The summary to show on this deck's screen now, or None."""
    if not enabled(cfg) or _closed or not _wrap:
        return None
    dv = _dv()
    if _wrap["day"] != dv._today(dv._rollover()).isoformat():
        return None
    if _wrap["did"] and _wrap["did"] != _deck_id():
        return None
    return _wrap


def _css(night: bool, accent: str, photo: bool, glass: float) -> str:
    dv = _dv()
    ink, panel, _ = dv.theme(night, accent, {"url": ""} if photo else None, glass)
    line = ink["line"]
    bad = dv._ease_colors(night)[1]
    hl = accent if night else f"color-mix(in srgb,{accent} 72%,#000)"
    return (
        "#hm-wrap{max-width:620px;margin:16px auto 6px;text-align:left;"
        "font:13px/1.4 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
        f"color:{ink['fg']};-webkit-font-smoothing:antialiased}}"
        "#hm-wrap *{box-sizing:border-box}"
        f"#hm-wrap .sw-box{{{panel}border-radius:16px;padding:12px 14px;"
        + lowpower.blur_css() + "}"
        "#hm-wrap .sw-head{display:flex;align-items:baseline;gap:8px;margin-bottom:8px}"
        "#hm-wrap .sw-title{font-size:13px;font-weight:600}"
        f"#hm-wrap .sw-sub{{font-size:11px;color:{ink['sub']}}}"
        f"#hm-wrap .sw-x{{all:unset;cursor:pointer;margin-left:auto;font-size:16px;line-height:1;"
        f"color:{ink['sub']};padding:0 2px}}#hm-wrap .sw-x:hover{{color:{ink['fg']}}}"
        f"#hm-wrap .sw-stats{{display:grid;padding:8px 0 10px;margin:0 -14px;border-bottom:1px solid rgba({line},.1)}}"
        "#hm-wrap .sw-stat{padding:0 14px}"
        f"#hm-wrap .sw-stat+.sw-stat{{border-left:1px solid rgba({line},.12)}}"
        f"#hm-wrap .sw-cap{{font-size:9px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:{ink['sub']}}}"
        "#hm-wrap .sw-big{font-size:21px;font-weight:600;font-variant-numeric:tabular-nums;margin-top:3px}"
        f"#hm-wrap .sw-sec{{padding-top:10px}}"
        f"#hm-wrap .sw-sec+.sw-sec{{margin:8px -14px 0;padding:10px 14px 0;border-top:1px solid rgba({line},.1)}}"
        "#hm-wrap .sw-topic{display:grid;grid-template-columns:minmax(0,150px) minmax(0,1fr) 38px;gap:10px;"
        "align-items:center;margin:6px 0}#hm-wrap .sw-tname{font-size:12.5px;line-height:1.3}"
        f"#hm-wrap .sw-track{{height:8px;border-radius:4px;background:rgba({line},.08);position:relative}}"
        f"#hm-wrap .sw-fill{{height:100%;border-radius:4px;background:{bad};opacity:.75}}"
        f"#hm-wrap .sw-mark{{position:absolute;top:-3px;bottom:-3px;border-left:1.5px dashed {ink['sub']}}}"
        "#hm-wrap .sw-pct{text-align:right;font-size:12.5px;font-variant-numeric:tabular-nums}"
        "#hm-wrap .sw-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:14px;align-items:center;"
        f"font-size:12.5px;padding:7px 4px;border-top:1px solid rgba({line},.09);cursor:pointer;border-radius:6px}}"
        f"#hm-wrap .sw-head+.sw-row{{border-top:0}}#hm-wrap .sw-row:hover{{background:rgba({line},.06)}}"
        "#hm-wrap .sw-text{overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}"
        f"#hm-wrap .sw-text b{{color:{hl};font-weight:600}}"
        f"#hm-wrap .sw-times{{font-size:11px;color:{ink['sub']};white-space:nowrap;font-variant-numeric:tabular-nums}}"
        f"#hm-wrap .sw-btn{{all:unset;cursor:pointer;font-size:12px;padding:4px 11px;border-radius:8px;"
        f"background:rgba({line},.07);color:{ink['fg']}}}#hm-wrap .sw-btn:hover{{background:rgba({line},.14)}}"
        "#hm-wrap .sw-foot{display:flex;gap:8px;justify-content:flex-end;margin-top:10px}"
    )


def panel_html(w: dict, night: bool, accent: str, photo: bool, glass: float) -> str:
    from . import review_pill
    dv = _dv()
    css = _css(night, accent, photo, glass)
    when = f"{dv._clock(w['t0'])} – {dv._clock(w['t1'])}"

    def tile(cap, val, sub, color=""):
        st = f' style="color:{color}"' if color else ""
        return (f'<div class="sw-stat"><div class="sw-cap">{cap}</div><div class="sw-big"{st}>{val}</div>'
                f'<div class="sw-sub">{sub}</div></div>')

    tiles = [tile(tx("Cards"), num(w["n"]), tx("{n}s each", n=lang.dec(f"{w['pace']:.1f}"))),
             tile(tx("Time"), dv._dur(w["secs"]), when)]
    if w["ret"] is not None:
        tiles.append(tile(tx("Retention"), lang.dec(f"{100 * w['ret']:.1f}%"),
                          tx("usual {x}", x=lang.dec(f"{100 * w['usual_ret']:.1f}%")) if w.get("usual_ret") is not None else ""))
    if w["focus"] is not None:
        lo, hi = w["lohi"]
        color = dv._hex(review_pill._gradient_rgb(w["focus"], lo, hi))
        tiles.append(tile(tx("Focus"), f"{round(100 * w['focus'])}%", tx("usual {x}", x=f"{round(100 * lo)}–{round(100 * hi)}%"), color))

    return (f'<style>{css}</style><div id="hm-wrap"><div class="sw-box">'
            f'<div class="sw-head"><span class="sw-title">{tx("This session")}</span><span class="sw-sub">{when}</span>'
            f'<button class="sw-x" title="{tx("Close")}" onclick="pycmd(\'heatmap:wrap:close\');'
            f'document.getElementById(\'hm-wrap\').remove()">×</button></div>'
            f'<div class="sw-stats" style="grid-template-columns:repeat({len(tiles)},1fr)">{"".join(tiles)}</div>'
            f'{_sections(w)}</div></div>')


def details_html(w: dict, night: bool, accent: str, photo: bool, glass: float) -> str:
    """The weaker areas, often forgotten cards and buttons alone, for the finished-deck card."""
    return (f'<style>{_css(night, accent, photo, glass)}</style>'
            f'<div id="hm-wrap" class="sw-in">{_sections(w, "today")}</div>')


def _sections(w: dict, period: str = "session") -> str:
    """Weaker areas, often forgotten cards, and the missed cards / Details buttons."""
    global _shown
    _shown = w
    secs = ""
    if w["areas"]:
        overall = 100 * w["ret"] if w["ret"] is not None else None
        lo_ = min([60.0] + [10 * math.floor(10 * g["pass"] / g["rev"]) for g in w["areas"]])
        rows = ""
        for g in w["areas"]:
            r = 100 * g["pass"] / g["rev"]
            bar = max(2.0, (r - lo_) / (100 - lo_) * 100)
            mark = (f'<div class="sw-mark" style="left:{(overall - lo_) / (100 - lo_) * 100:.1f}%"></div>'
                    if overall is not None and overall > lo_ else "")
            sub = f'{html.escape(g["sub"])} · ' if g["sub"] else ""
            rows += (f'<div class="sw-topic"><div class="sw-tname">{html.escape(g["label"])}'
                     f'<div class="sw-sub">{sub}{txn(g["rev"], "{n} reviews", "{n} reviews")}</div></div>'
                     f'<div class="sw-track"><div class="sw-fill" style="width:{bar:.1f}%"></div>{mark}</div>'
                     f'<div class="sw-pct">{r:.0f}%</div></div>')
        # (today's page shows the heatmap's retention above, which counts a little differently: no number)
        line = tx("Dashed line: your average today") if period == "today" else tx("Dashed line: your {pct} this session", pct=f"{overall or 0:.0f}%")
        foot = f'<div class="sw-sub">{line}</div>' if overall is not None else ""
        secs += f'<div class="sw-sec"><div class="sw-title" style="margin-bottom:2px">{tx("Weaker areas")}</div>{rows}{foot}</div>'
    if w["forgot"]:
        rows = "".join(
            f'<div class="sw-row" onclick="pycmd(\'heatmap:wrap:card:{cid}\')" title="{tx("Open in Browser")}">'
            f'<span class="sw-text">{text}</span><span class="sw-times">{tx("{n} times", n=lapses)}</span></div>'
            for lapses, cid, text in w["forgot"][:FORGOT_SHOWN])
        n = len(w["forgot"])
        open_all = (f'<button class="sw-btn" style="margin-left:auto" onclick="pycmd(\'heatmap:wrap:forgot\')">'
                    f'{tx("Open all {n}", n=n)}</button>') if n > 1 else ""
        secs += (f'<div class="sw-sec"><div class="sw-head" style="align-items:center;margin-bottom:2px">'
                 f'<span class="sw-title">{tx("Often forgotten")}</span><span class="sw-sub">{tx("{n} or more times", n=FORGOT_MIN)}</span>'
                 f'{open_all}</div>{rows}</div>')
    nm = len(w["missed"])
    foot = ((f'<button class="sw-btn" onclick="pycmd(\'heatmap:wrap:missed\')">{txn(nm, "{n} missed card", "{n} missed cards")}</button>'
             if nm else "") + f'<button class="sw-btn" onclick="pycmd(\'heatmap:wrap:details\')">{tx("Details")}</button>')
    return f'{secs}<div class="sw-foot">{foot}</div>'


def _is_pending(cfg: dict) -> bool:
    if not enabled(cfg) or _closed or not _pending:
        return False
    if not mw.col or _pending["path"] != mw.col.path:
        return False
    if _pending["gen"] != _gen:
        return False
    dv = _dv()
    if _pending["day"] != dv._today(dv._rollover()).isoformat():
        return False
    if _pending["did"] and _pending["did"] != _deck_id():
        return False
    return True


def is_pending(cfg: dict) -> bool:
    """True while an async session wrap matching the current screen/deck/day is in flight."""
    return _is_pending(cfg)


def on_ready(cfg: dict, fn) -> bool:
    """Register a one-shot main-thread callback for when the pending wrap finishes."""
    global _ready_cb
    if not _is_pending(cfg):
        return False
    _ready_cb = (_pending["gen"], fn)
    return True


def _capture_theme(gen: int) -> tuple:
    from . import time_left
    theme = (time_left._is_night(), time_left._new_color(),
             bool(time_left._backdrop()), time_left._glass_opacity())
    global _render_theme
    _render_theme = (gen, theme)
    return theme


def _fade_ok() -> bool:
    try:
        from . import brand
        return bool(brand.motion_ok(lowpower.motion(_get_config() or {})))
    except Exception:
        return False


def _inject(w: dict, gen: int | None = None) -> None:
    if not getattr(mw, "web", None):
        return
    if gen is None:
        gen = _gen
    try:
        if _render_theme is not None and _render_theme[0] == gen:
            night, accent, photo, glass = _render_theme[1]
        else:
            from . import time_left
            night, accent, photo, glass = (time_left._is_night(), time_left._new_color(),
                                           bool(time_left._backdrop()), time_left._glass_opacity())
        markup = panel_html(w, night, accent, photo, glass)
    except Exception:
        import traceback
        traceback.print_exc()
        return
    mw.web.eval(_INJECT_JS % (json.dumps(markup), "true" if _fade_ok() else "false", int(gen)))


def html_for_screen(cfg: dict) -> str:
    """The panel for the deck screen now, an empty slot while loading asynchronously, or ""."""
    global _awaiting_inject, _render_theme
    w = current(cfg)
    if w:
        _awaiting_inject = None
        try:
            night, accent, photo, glass = _capture_theme(_gen)
            markup = panel_html(w, night, accent, photo, glass)
            return f'<div id="hm-wrap-slot">{markup}</div>'
        except Exception:
            import traceback
            traceback.print_exc()
            return ""
    if _is_pending(cfg):
        _awaiting_inject = _pending["gen"]
        try:
            _capture_theme(_awaiting_inject)
        except Exception:
            _render_theme = None
        return f'<div id="hm-wrap-slot" data-hm-wrap-gen="{_awaiting_inject}"></div>'
    _awaiting_inject = None
    _render_theme = None
    return ""


# ──────────────────────────────────────────────────────────────
# Clicks
# ──────────────────────────────────────────────────────────────
def _browse(cids, label: str, focus=None) -> None:
    from . import elemental_browser
    elemental_browser.open_cards(cids, label, focus)


def on_msg(cmd: str) -> bool:
    """heatmap:wrap:… from the panel; True when handled."""
    global _closed, _gen, _pending, _awaiting_inject, _render_theme, _ready_cb
    if not cmd.startswith("heatmap:wrap:"):
        return False
    what = cmd[len("heatmap:wrap:"):]
    w = _shown or _wrap or {}
    if what == "close":
        _closed = True
        _gen += 1
        _pending = None
        _awaiting_inject = None
        _render_theme = None
        _ready_cb = None
    elif what == "missed":
        _browse(w.get("missed"), tx("Missed today") if "ret_day" in w else tx("Missed this session"))
    elif what == "forgot":
        _browse([cid for _l, cid, _t in w.get("forgot") or ()], tx("Often forgotten"))
    elif what.startswith("card:"):      # one row: the whole list, on that card
        cid = int(what[len("card:"):])
        _browse([c for _l, c, _t in w.get("forgot") or ()] or [cid], tx("Often forgotten"), cid)
    elif what == "details":
        dv = _dv()
        dv.show(w.get("day") or dv._today(dv._rollover()).isoformat())
    return True
