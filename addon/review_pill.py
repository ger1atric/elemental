"""
Live Stats (once "review pill") — a small live marker on the review screen with your retention for
the deck you're studying and the margin to your target:

  • Above target → how many more cards you can get WRONG before dropping below.
  • Below target → how many more you need to get RIGHT to reach the target.

Hover it for the details and, with Time Left on, when you'll finish and a cue when
you seem to be drifting. Settings → Live Stats. Off by default.

Retention is read straight from the review log for the studied deck and all its
subdecks (today's reviews by default), with the heatmap's graduated-only retention
rule: cards count once they've graduated (no learning-step answers), and "wrong"
means Again.

Everything reads the collection through its own read-only sqlite connection —
never mw.col.db, which clears Anki's Undo during review.
"""

from __future__ import annotations

import datetime
import json
import math
import os
import re
import time


from aqt import mw, gui_hooks
from aqt.qt import QTimer

from . import config_file, estimator, time_left, pomodoro, lowpower, notch, touch
from .icons import icon

from . import lang
from .lang import num, tx, txn

REVIEW_PILL_API = 1
_get_config = _write_config = None
_addon_name = ""

_MARKER_JS = open(os.path.join(os.path.dirname(__file__), "marker.js"), encoding="utf-8").read()
_MARKER_JS = lang.js(_MARKER_JS)


# The heatmap's config keys -> the names used below (and their defaults).
_KEYS = {
    "target_retention": ("review_pill_target", 90),
    "pill_shows": ("review_pill_shows", "graph"),
    "window": ("review_pill_window", "today"),
    "show_time_left": ("review_pill_show_time", True),
    "focus_cue": ("review_pill_focus_cue", True),
    "focus_ring": ("review_pill_focus_ring", True),
    "ring_style": ("review_pill_ring_style", "draw"),
    "position": ("review_pill_position", "top-right"),
    "draggable": ("review_pill_draggable", False),
    "rolling_window": ("review_pill_span", 100),
    "smoothing": ("review_pill_smoothing", 2),
    "min_reviews_to_show": ("review_pill_min_reviews", 1),
    "progress": ("review_pill_progress", True),
}
DEFAULTS = {"review_pill_enabled": False, **{hk: d for hk, d in _KEYS.values()}}


def setup(get_config, write_config, addon_name: str) -> None:
    """Called once by the heatmap with its config helpers."""
    global _get_config, _write_config, _addon_name
    _get_config, _write_config, _addon_name = get_config, write_config, addon_name
    gui_hooks.reviewer_did_answer_card.append(_on_answer)
    gui_hooks.reviewer_did_show_question.append(_on_show_question)
    gui_hooks.reviewer_will_end.append(_remove_marker)
    gui_hooks.webview_will_set_content.append(_on_set_content)
    gui_hooks.profile_did_open.append(_migrate)
    time_left.listeners.append(_schedule_update)
    from . import focus_log
    focus_log.listeners.append(_schedule_update)   # the card on screen was left out of focus, or counted again
    pomodoro.setup(get_config)
    pomodoro.listeners.append(_schedule_update)    # a break offered, started, ended


def _raw() -> dict:
    cfg = dict(DEFAULTS)
    try:
        cfg.update(_get_config() or {})
    except Exception:
        pass
    return cfg


def enabled() -> bool:
    return bool(_raw().get("review_pill_enabled"))


def _cfg() -> dict:
    hm = _raw()
    cfg = {k: hm.get(hk, d) for k, (hk, d) in _KEYS.items()}
    # The pill has two parts you can switch on separately — your retention and when
    # you'll finish — and retention is drawn as a graph or as numbers. Older settings
    # had one "the pill shows" choice; read them the same way until saved anew.
    shows = hm.get("review_pill_shows", "graph")
    if "review_pill_show_retention" in hm:
        cfg["show_retention"] = bool(hm["review_pill_show_retention"])
        cfg["retention_style"] = hm.get("review_pill_retention_style", "graph")
    else:
        cfg["show_retention"] = shows != "time"
        cfg["retention_style"] = "numbers" if shows == "numbers" else "graph"
        cfg["show_time_left"] = bool(hm.get("review_pill_show_time", True)) or shows in ("time", "both")
    # The pill's colors follow the heatmap's own retention scale.
    cfg["gradient_min"] = hm.get("retention_min", 75)
    cfg["gradient_max"] = hm.get("retention_max", 95)
    return cfg


def _migrate() -> None:
    """First run: bring over the separate Retention Tracker add-on's settings and
    switch the pill on, so moving to the heatmap's copy changes nothing you see."""
    try:
        stored = config_file.read(_addon_name) or {}
    except Exception:
        return
    # A marker of its own: the heatmap writes all its defaults (review_pill_enabled
    # included) when you save Settings or update, so that key can't tell us.
    if stored.get("review_pill_migrated"):
        return
    try:
        rt = mw.addonManager.getConfig("retention_tracker")
    except Exception:
        rt = None
    cfg = _get_config()
    cfg["review_pill_migrated"] = True
    if rt:
        cfg["review_pill_enabled"] = True
        for k, (hk, _d) in _KEYS.items():
            if k in rt:
                cfg[hk] = rt[k]
        if "pill_shows" not in rt and "compact" in rt:
            cfg["review_pill_shows"] = "graph" if rt["compact"] else "numbers"
    _write_config(cfg)


# ──────────────────────────────────────────────────────────────
# Retention color gradient — the exact red→yellow→green stops used by
# Interactive Heatmap's get_retention_color(), so a given retention shows
# the same color in both places.
# ──────────────────────────────────────────────────────────────
_GRAD_BAD = (255, 85, 85)   # red    #ff5555
_GRAD_MID = (255, 204, 0)   # yellow #ffcc00
_GRAD_GOOD = (0, 204, 51)   # green  #00cc33


def _lerp(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _gradient_rgb(fraction: float, lo: float, hi: float):
    """Map a retention fraction to a red→yellow→green rgb (heatmap logic)."""
    if hi <= lo:
        ratio = 1.0 if fraction >= hi else 0.0
    elif fraction <= lo:
        ratio = 0.0
    elif fraction >= hi:
        ratio = 1.0
    else:
        ratio = (fraction - lo) / (hi - lo)
    if ratio < 0.5:
        return _lerp(_GRAD_BAD, _GRAD_MID, ratio * 2)
    return _lerp(_GRAD_MID, _GRAD_GOOD, (ratio - 0.5) * 2)


def _retention_text_color(fraction: float, cfg: dict, night: bool) -> str:
    lo = float(cfg.get("gradient_min", 75)) / 100.0
    hi = float(cfg.get("gradient_max", 95)) / 100.0
    rgb = _gradient_rgb(fraction, lo, hi)
    if not night:
        # Darken toward ink for legibility on the light marker background,
        # keeping the same hue.
        rgb = _lerp(rgb, (26, 26, 26), 0.28)
    return "#%02x%02x%02x" % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def _target_fraction(cfg: dict) -> float:
    # Clamp to a sane, division-safe range [1, 99].
    t = float(cfg.get("target_retention", 90))
    return max(1.0, min(99.0, t)) / 100.0


def _current_deck_id() -> int:
    try:
        return int(mw.col.decks.get_current_id())
    except Exception:
        return 0


# ──────────────────────────────────────────────────────────────
# Retention from the review log
# ──────────────────────────────────────────────────────────────
# For a time window, read the window's revlog rows once (an id range) and look
# each card up, instead of SQLite's default of walking every card in the deck
# and probing its revlog — tens of thousands of probes for a big deck. NOT
# INDEXED + CROSS JOIN pin that plan (left alone, SQLite scans the whole revlog
# through its cid index) and MATERIALIZED stops `win` being re-run inside
# `firsts`. Same rows either way; ~9 ms instead of ~22 ms on AnKing.
import sqlite3 as _sqlite3

if _sqlite3.sqlite_version_info >= (3, 35):
    _WINDOW_JOIN, _WIN_AS = "NOT INDEXED CROSS JOIN", "AS MATERIALIZED"
else:
    _WINDOW_JOIN, _WIN_AS = "JOIN", "AS"


def _deck_stats(did: int) -> tuple[int, int]:
    """(correct, wrong) retention reviews for this deck + subdecks in the window.

    The heatmap's retention rule with exclude_new_cards_from_retention: only cards
    that have graduated count, i.e. review, relearn and filtered answers (types
    1-3), never learning-step ones (type 0) or manual ones. "Correct" is ease > 1
    (Hard/Good/Easy); "wrong" is Again.
    """
    try:
        dids = [did] + [child_id for _, child_id in mw.col.decks.children(did)]
    except Exception:
        dids = [did]
    if not dids:
        return 0, 0

    cfg = _cfg()
    did_list = ",".join(str(int(d)) for d in dids)
    try:
        roll = int(mw.col.conf.get("rollover", 4)) * 3600 * 1000
    except Exception:
        roll = 4 * 3600 * 1000

    try:
        # Start of the current Anki day (respects the rollover hour).
        cutoff_ms = int((mw.col.sched.day_cutoff - 86400) * 1000)
    except Exception:
        cutoff_ms = 0
    today = _stats_query(did_list, roll, _WINDOW_JOIN, _WIN_AS, f"AND r.id >= {cutoff_ms}")
    if cfg.get("window", "today") != "all" or today is None:
        return today or (0, 0)
    # All time = everything before today, counted once per day (about a second on a
    # big deck), plus today's answers. Earlier answers' counting never changes later.
    key = (mw.col.path, did_list, cutoff_ms)
    before = _before_today.get(key)
    if before is None:
        before = _stats_query(did_list, roll, "JOIN", "AS", f"AND r.id < {cutoff_ms}")
        if before is None:
            return 0, 0
        _before_today.clear()
        _before_today[key] = before
    return before[0] + today[0], before[1] + today[1]


_before_today = {}      # (collection, decks, day start) -> (correct, wrong) before today


def _stats_query(did_list: str, roll: int, join: str, win_as: str, time_clause: str):
    """(correct, wrong) for the heatmap's retention rule over the rows time_clause
    picks; None when the query fails."""

    sql = f"""
        SELECT COUNT(*), COALESCE(SUM(CASE WHEN r.ease > 1 THEN 1 ELSE 0 END), 0)
        FROM revlog r {join} cards c ON r.cid = c.id
        WHERE r.type BETWEEN 1 AND 3 AND c.did IN ({did_list}) {time_clause}
    """
    row = _readonly_query(sql)
    if not row:
        return None
    total = int(row[0] or 0)
    correct = int(row[1] or 0)
    return correct, total - correct


def _readonly_query(sql: str, many: bool = False):
    """Run a read-only SELECT against the collection, keeping Undo intact.

    Anki's own connection comes first: it's open already with these pages in memory (3 ms
    where opening ours took 10, for every card). It's Undo-safe only for SQL that starts with
    SELECT. Anything else, or an error, goes through our own read-only connection.
    """
    sql = sql.strip()
    if sql[:6].upper() == "SELECT":
        try:
            rows = mw.col.db.all(sql)
            return rows if many else (rows[0] if rows else None)
        except Exception:
            pass
    try:
        conn = estimator.connect(mw.col.path)
        try:
            cur = conn.execute(sql)
            return cur.fetchall() if many else cur.fetchone()
        finally:
            conn.close()
    except Exception:
        return [] if many else None


def _session_eases(did: int) -> list:
    """Today's qualifying reviews for this deck + subdecks, as an ordered list of
    ease values (1 = Again, >1 = correct). Same graduated-only retention rule as
    _deck_stats, always scoped to the current day (the 'session'), read-only."""
    try:
        dids = [did] + [child_id for _, child_id in mw.col.decks.children(did)]
    except Exception:
        dids = [did]
    if not dids:
        return []
    did_list = ",".join(str(int(d)) for d in dids)
    try:
        roll = int(mw.col.conf.get("rollover", 4)) * 3600 * 1000
    except Exception:
        roll = 4 * 3600 * 1000
    try:
        cutoff = int((mw.col.sched.day_cutoff - 86400) * 1000)
    except Exception:
        cutoff = 0
    sql = f"""
        SELECT r.ease FROM revlog r {_WINDOW_JOIN} cards c ON r.cid = c.id
        WHERE r.type BETWEEN 1 AND 3 AND c.did IN ({did_list}) AND r.id >= {cutoff}
        ORDER BY r.id
    """
    return [int(r[0]) for r in (_readonly_query(sql, many=True) or [])]


_prog_last = None       # (what it was worked out for, when, the result): asked for twice per card


def _progress(did: int):
    """_count_progress, worked out once for the card on screen."""
    global _prog_last
    try:
        card = mw.reviewer.card
        key = (mw.col.path, int(did), int(card.id), int(card.reps), tuple(int(c) for c in _reviewer_counts()), mw.col.mod)
    except Exception:
        return _count_progress(did)
    now = time.monotonic()
    if _prog_last is None or _prog_last[0] != key or now - _prog_last[1] > 5:
        _prog_last = (key, now, _count_progress(did))
    return _prog_last[2]


def _count_progress(did: int):
    """(cards done, cards in all, cards left) today in this deck + subdecks: done = cards
    answered today with no learning step left today; left = the reviewer's own counts; in all
    also has the cards on a step too far ahead for Anki to count as left yet."""
    counts = _reviewer_counts()
    if counts is None:
        return None
    left = sum(int(c) for c in counts)
    try:
        dids = [did] + [child_id for _, child_id in mw.col.decks.children(did)]
        cutoff = int((mw.col.sched.day_cutoff - 86400) * 1000)
    except Exception:
        return None
    did_list = ",".join(str(int(d)) for d in dids)
    row = _readonly_query(f"""
        SELECT COUNT(DISTINCT r.cid) FROM revlog r {_WINDOW_JOIN} cards c ON r.cid = c.id
        WHERE r.type < 4 AND c.did IN ({did_list}) AND r.id >= {cutoff} AND c.queue != 1
    """)
    done = int(row[0] or 0) if row else 0
    try:
        soon = int(time.time()) + int(mw.col.get_config("collapseTime", 1200) or 0)
        row = _readonly_query(f"SELECT COUNT(*) FROM cards WHERE queue = 1 AND did IN ({did_list}) "
                              f"AND due > {soon} AND due < {int(mw.col.sched.day_cutoff)}")
        waiting = int(row[0] or 0) if row else 0
    except Exception:
        waiting = 0
    total = done + left + waiting
    return (done, total, left) if total else None


def _base_color() -> str:
    c = _raw().get("base_color")
    return c if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) else "#4fb3fb"


def _ring_svg(frac: float, color: str, cls: str = "", size: int = 15) -> str:
    """A ring filled to frac, like the deck list's."""
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 20 20" aria-hidden="true">'
            '<circle cx="10" cy="10" r="8" fill="none" stroke="var(--tr)" stroke-width="3.2"/>'
            f'<circle class="{cls}" cx="10" cy="10" r="8" fill="none" stroke="{color}" stroke-width="3.2" '
            f'{"stroke-linecap=round " if frac > .02 else ""}transform="rotate(-90 10 10)" '
            f'stroke-dasharray="{_ARC * min(1, max(0, frac)):.2f} {_ARC}"/></svg>')


# ──────────────────────────────────────────────────────────────
# Margin math
# ──────────────────────────────────────────────────────────────
def _compute(correct: int, wrong: int, target: float):
    """Return (retention_pct, above_target, margin_count) or (None, None, None)."""
    n = correct + wrong
    if n == 0:
        return None, None, None
    r = correct / n
    above = r >= target
    # Epsilon absorbs floating-point noise (e.g. 1/0.1 == 10.000000000000002)
    # so exact boundaries don't spuriously gain/lose a card.
    eps = 1e-9
    if above:
        # Max additional wrong k such that correct / (n + k) >= target.
        margin = max(int(math.floor(correct / target - n + eps)), 0)
    else:
        # Min additional correct k such that (correct + k) / (n + k) >= target.
        margin = max(int(math.ceil((target * n - correct) / (1.0 - target) - eps)), 1)
    return r * 100.0, above, margin


# ──────────────────────────────────────────────────────────────
# Marker rendering
# ──────────────────────────────────────────────────────────────
_POSITIONS = {
    "top-right": "top:12px;right:14px;",
    "top-left": "top:12px;left:14px;",
    "bottom-right": "bottom:12px;right:14px;",
    "bottom-left": "bottom:12px;left:14px;",
}


def _is_night() -> bool:
    try:
        from aqt.theme import theme_manager
        return bool(theme_manager.night_mode)
    except Exception:
        return False


def _build_payload() -> dict | None:
    """The marker's pill and hover panel: retention and/or when you'll finish."""
    cfg = _cfg()
    show_ret, show_time_part = cfg["show_retention"], cfg.get("show_time_left", True)
    graph = cfg["retention_style"] == "graph"
    # "hover": retention stays in the hover panel but out of the pill itself.
    ret_in_pill = cfg["retention_style"] != "hover"
    did = _current_deck_id()
    night = _is_night()

    retention, eases = None, []
    if show_ret:
        eases = _session_eases(did)
        if cfg.get("window", "today") != "all":
            # Same reviews as _deck_stats selects for "today" — count them here
            # rather than running the query twice.
            correct = sum(1 for e in eases if e > 1)
            wrong = len(eases) - correct
        else:
            correct, wrong = _deck_stats(did)
        if correct + wrong >= max(0, int(cfg["min_reviews_to_show"])):
            r_pct, above, margin = _compute(correct, wrong, _target_fraction(cfg))
            if r_pct is not None:
                retention = (r_pct, above, margin)
    est = _reviewer_estimate(did) if show_time_part else None
    pomo = _pomo_state()
    from . import companions
    others = companions.live_parts()        # another add-on's part (Realm Empires)
    if retention is None and est is None and pomo is None and not others:
        return None

    focus = _focus() if cfg.get("focus_cue", True) else None
    drift = bool(focus) and time_left.drifting(focus)
    lock = _lock_in() if show_time_part else None

    # The panel's pieces: what's left today, retention beside focus, then the pomodoro.
    ret_text = ret_col = ret_note = spark = time_bit = time_line = time_other = time_head = ""
    if retention is not None:
        r_pct, above, margin = retention
        # Session trajectory: the cumulative retention % over today's recent
        # reviews (new cards excluded), ending on the headline number.
        if graph:
            spark = _sparkline(eases, cfg, night, _retention_text_color(r_pct / 100.0, cfg, night), drift)
        target = round(_target_fraction(cfg) * 100)
        if above:
            under = f'<span class="sub">{tx("can miss {n} more", n=num(margin))}</span>' if margin else f'<span class="sub">{tx("no misses to spare")}</span>'
        else:
            under = f'<span class="sub am">{tx("below {pct}", pct=f"{target}%")}</span>'
            ret_note = f'<div class="sub note">{tx("{n} right in a row to reach {pct}", n=num(margin), pct=f"{target}%")}</div>'
        ret_col = (tx("Retention"), lang.dec(f"{r_pct:.1f}%"), under)
        ret_text = (f'<span class="grp"><b>{lang.dec(round(r_pct, 1))}%</b>'
                    f'<span class="{"up1" if above else "dn1"}">{"&#9650;" if above else "&#9660;"} {num(margin)}</span></span>')
    # Green reviews done: only new cards (if any) keep a finish time.
    reviews_done = est is not None and _reviews_finished(est)
    show_time = bool(est is not None and est["all"]["n"] and (not reviews_done or est["new"]["n"]))
    if show_time:
        a, rv, nw = est["all"], est["reviews"], est["new"]
        # Reviews get their own finish time when they come before the new cards;
        # mixed in (or after), they finish with everything else.
        split = bool(rv["n"] and nw["n"] and est.get("reviews_first")) and not reviews_done
        head = rv if split else a
        kind = "reviews" if rv["n"] and (split or not nw["n"]) else "all"
        if reviews_done:
            head, kind = nw, "new"
        dur = _fmt_dur(head["mean"])
        clock = _fmt_clock(datetime.datetime.now() + datetime.timedelta(seconds=head["mean"]))
        # Once only new cards are left, the time takes the "new" blue the count pills use.
        tint = f' style="color:{_new_color()}"' if reviews_done and not drift else ""
        # The panel says what the pill shows (finish time or time left), with the other one
        # under it.
        if _show_left():
            left_ = tx("{time} left").replace("{time}", f'<b class="t"{tint}>{dur}</b>')
            time_bit = f"<span>{left_}</span>"
            time_line = tx({"reviews": "About {time} of reviews left", "all": "About {time} left", "new": "About {time} of new cards left"}[kind], time=dur)
            time_other = tx("done by {time}", time=clock)
            time_head = (tx({"reviews": "Reviews left", "all": "All cards left", "new": "New cards left"}[kind]), dur)
        else:
            by = tx("Done by {time}").replace("{time}", f'<b class="t"{tint}>{clock}</b>')
            time_bit = f"<span>{by}</span>"
            time_line = tx({"reviews": "Reviews done by about {time}", "all": "All cards done by about {time}",
                            "new": "New cards done by about {time}"}[kind], time=clock)
            time_other = tx("{time} left", time=dur)
            time_head = (tx({"reviews": "Reviews done by", "all": "All cards done by", "new": "New cards done by"}[kind]), clock)

    pomo_bits = _pomo_bits(pomo, night, drift) if pomo else None
    on_break = bool(pomo_bits and pomo_bits["replace"])
    prog = _progress(did) if cfg.get("progress", True) else None

    # The pill: today's progress, retention (graph or numbers), the finish time, the pomodoro.
    parts = [p for p in (spark or (ret_text if ret_in_pill else ""), time_bit) if p]
    slim = [f'<b class="t"{tint}>{dur if _show_left() else clock}</b>' if show_time else ret_text]
    if not parts and ret_text:
        parts = [ret_text]              # nothing else to show: the numbers, so there's a pill to hover
    if on_break:                        # the pill is the break
        parts = [pomo_bits["pill"]]
    elif pomo_bits and pomo_bits["pill"]:
        parts.append(pomo_bits["pill"])
    added = [] if on_break else [f'<span class="grp xt">{o["pill"]}</span>' for o in others if o.get("pill")]
    # News from another add-on has the whole pill for as long as it's given; a break keeps it.
    news = "" if on_break else next((o["news"] for o in others if o.get("news")), "")
    if not parts and not added and not news:
        return None
    # The added parts go last, and first when there's no room for them (marker.js: xt).
    pill = '<i class="dv"></i>'.join(parts) + "".join(('<i class="dv xt"></i>' if parts or i else "") + a for i, a in enumerate(added))
    if not slim[0] and not parts and added:
        slim = [added[0]]
    ring = ""
    if prog and not on_break:
        ring = _ring_svg(prog[0] / prog[1], _base_color())
        pill = ring + pill
    # beside an iPhone's notch: the ring and the time, and the pomodoro's own ring without its time
    timer = pomo_bits["pill"] if pomo_bits and pomo_bits["pill"] else ""
    if on_break:
        slim = slimmer = timer
    elif timer:
        timer = f'<span class="nt">{timer}</span>' if slim[0] else timer
        slim, slimmer = ring + slim[0] + timer, slim[0] + timer
    else:
        slim = slimmer = ring + slim[0]

    panel = []
    if prog:
        done, total, left = prog
        waiting = total - done - left       # learning cards that come back later today
        more = "" if not waiting else ", " + tx("{n} later today" if total < 1000 else "{n} later", n=num(waiting))
        panel.append(
            f'<div class="row"><b class="big">{txn(left, "{n} left", "{n} left") if waiting else txn(left, "{n} left today", "{n} left today")}</b>'
            f'<span class="sub">{tx("{n} done", n=num(done))}{more}</span></div>'
            f'<div class="bar"><i style="width:{100 * done / total:.1f}%;background:{_base_color()}"></i></div>'
            + (f'<div class="label">{time_line}</div><div class="sub">{time_other}</div>' if show_time else ""))
    elif show_time:
        panel.append(f'<div class="row"><span class="label">{time_head[0]}</span><b class="big">{time_head[1]}</b></div>'
                     f'<div class="sub">{time_other}</div>')
    cols = [c for c in (ret_col, _focus_col(lock) if lock else None) if c]
    notes = ret_note + (_drift_row(focus) if drift else "")
    if len(cols) == 2:
        panel.append('<div class="two">' + "".join(
            f'<div><span class="label">{n}</span><b class="big">{v}</b>{u}</div>' for n, v, u in cols) + "</div>" + notes)
    elif cols:
        n, v, u = cols[0]
        panel.append(f'<div class="row"><span class="label">{n}</span><b class="big">{v}</b></div><div>{u}</div>' + notes)
    elif notes:
        panel.append(notes.replace(" note", "", 1))
    if pomo_bits and pomo_bits["sec"]:
        panel.append(pomo_bits["sec"])
    panel += [o["panel"] for o in others if o.get("panel")]
    panel = "".join(f'<div class="sec">{p}</div>' for p in panel)
    from . import focus_log
    low = _low_power()
    return {"pill": news or pill, "news": news, "slim": slim, "slimmer": slimmer, "panel": panel, "night": night, "focus": "drift" if drift else "",
            "ring": None if low else _ring(cfg), "paused": focus_log.marked(), "lite": low,
            "noblur": low or not _bg_in_review(),
            "pomo": pomo_bits["cls"] if pomo_bits else "", "pomo_title": pomo_bits["title"] if pomo_bits else ""}


# ──────────────────────────────────────────────────────────────
# Pomodoro (pomodoro.py): a countdown at the end of the pill, a section in the panel.
# A break offered or under way takes the pill over. The page counts the time down
# itself (data-end), so nothing is redrawn every second.
# ──────────────────────────────────────────────────────────────
_ARC = 50.27        # the ring's circumference (r = 8)


def _pomo_state() -> dict | None:
    return pomodoro.state() if pomodoro.enabled() else None


def _pomo_time(sec: float, end_ms, total: int = 0, cls: str = "") -> str:
    live = (f' data-end="{end_ms}"' + (f' data-total="{total}"' if total else "")) if end_ms else ""
    return f'<b class="{cls} pomo-t"{live}>{pomodoro.mmss(sec)}</b>'


def _pomo_act(act: str, text: str) -> str:
    """A link in the panel (the panel takes clicks while it holds one)."""
    return f'<span class="pomo-act" data-act="{act}">{text}</span>'


_block_cache = {}


def _pomo_block(start_ms: int, end_ms: int) -> dict:
    """Cards answered in a finished block, % right of its review cards, its focus score."""
    key = (start_ms, end_ms)
    if key not in _block_cache:
        row = _readonly_query(
            "SELECT count(), sum(CASE WHEN type = 1 THEN 1 ELSE 0 END), "
            "sum(CASE WHEN type = 1 AND ease > 1 THEN 1 ELSE 0 END) "
            f"FROM revlog WHERE id BETWEEN {int(start_ms)} AND {int(end_ms)}") or (0, 0, 0)
        n, rv, ok = (int(v or 0) for v in row)
        api = _time_api()
        fn = getattr(api, "block_focus", None) if api else None
        _block_cache.clear()
        _block_cache[key] = {"n": n, "right": round(100 * ok / rv) if rv >= 5 else None,
                             "focus": fn(start_ms, end_ms) if fn else None}
    return _block_cache[key]


def _pomo_bits(st: dict, night: bool, drift: bool) -> dict | None:
    """The pill's piece, the panel's section, whether the break takes the pill over, the
    pill's extra class (click: clicking it does something) and its tooltip."""
    ph = st.get("phase")
    if ph == "idle":
        return None
    block, of = st.get("block", 1), st.get("of", 4)

    def cup(color):
        return f'<span style="display:flex;color:var({color})">{icon("coffee", "14px", 2.2)}</span>'

    def sec(label, timer, under, act="stop", text=""):
        return (f'<div class="row"><span class="label">{label}</span>{timer}</div>'
                f'<div class="row"><span class="sub">{under}</span>{_pomo_act(act, text or tx("End session"))}</div>')

    def bits(pill, section, cls="", title="", replace=False):
        return {"pill": f'<span class="grp">{pill}</span>' if pill else "", "sec": section, "replace": replace,
                "cls": cls, "title": title}
    if ph == "focus":
        left, total, held = st["left"], st["total"], bool(st.get("held"))
        offer = bool(drift and not held and pomodoro.cfg().get("pomo_drift_break"))
        pomodoro.offering(offer)
        ring = _ring_svg(left / total if total else 0, "var(--teal)", "pomo-arc")
        if held:                        # paused from the pill: bars, the time dimmed
            pill = ('<span class="pz"><i></i><i></i></span><span class="grp" style="opacity:.5">'
                    f'{ring}{_pomo_time(left, None)}</span>')
        else:
            pill = ring + _pomo_time(left, st.get("end_ms"), total)
        if offer:
            pill += cup("--am")
        under = (tx("paused, click to resume") if held else tx("click for a break now") if offer
                 else tx("break at {time}", time=pomodoro.clock(time.time() + left)) if st.get("running") else "")
        what = tx("Take a break now") if offer else tx("Resume") if held else tx("Pause")
        html = sec(tx("Focus block {n} of {of}", n=block, of=of),
                   _pomo_time(left, None if held else st.get("end_ms"), 0, "tm held" if held else "tm"), under)
        if notch.on():      # there a tap on the pill opens the panel, so what a click does is a link in it
            html = html.replace(f'<span class="sub">{under}</span>', _pomo_act("click", what), 1)
        return bits(pill, html, "click", what)
    if ph == "brk":
        end = st["brk_end_ms"]
        left = max(0, end / 1000 - time.time())
        html = sec(tx("Long break") if st.get("long") else tx("Break"), _pomo_time(left, end, 0, "tm"),
                   tx("back at {time}", time=pomodoro.clock(end / 1000)))
        if st.get("start_ms"):          # how the block that just ended went
            bl = _pomo_block(st["start_ms"], st["end_ms"])
            how = [txn(bl["n"], "{n} card", "{n} cards")]
            if bl["focus"] is not None:
                how.append(tx("focus {pct}", pct=f"{round(100 * bl['focus'])}%"))
            if bl["right"] is not None:
                how.append(tx("{pct} right", pct=f"{bl['right']}%"))
            html += f'<div class="label note">{tx("Block {n} of {of} done", n=block, of=of)}</div><div class="sub">{" · ".join(how)}</div>'
        return bits(cup("--teal") + "<b>" + tx("Break") + "</b>" + _pomo_time(left, end), html, "brk click", tx("End the break"), True)
    if ph == "off":                     # stopped: one row at the end of the panel, with Start
        return bits("", f'<div class="row"><span class="label">{tx("Pomodoro timer")}</span>{_pomo_act("start", tx("Start"))}</div>')
    if ph == "over":
        return bits(_ring_svg(1, "var(--teal)") + _pomo_time(st["total"], None),
                    sec(tx("Focus block {n} of {of}", n=st.get("next", 1), of=of), _pomo_time(st["total"], None, 0, "tm"),
                        tx("starts with your next card")))
    return None


RING_FRESH_MS = 5000        # ring only for an answer this recent (not after undo or a pause)


def _low_power() -> bool:
    """Low-power mode (lowpower.py): no blur behind the pill, no ring after each answer."""
    return lowpower.chosen(_raw().get("low_power"))


def _bg_in_review() -> bool:
    """Whether a visible background photo is currently shown behind the review screen."""
    try:
        from . import background
        return bool(background.in_review())
    except Exception:
        return False


def _bg_on_bars() -> bool:
    """Whether a visible background photo is currently shown on the top bar."""
    try:
        from . import background
        return bool(background.on_bars())
    except Exception:
        return False


def _ring(cfg: dict) -> dict | None:
    """A brief ring around the pill for the answer just given: green when it was focused
    (within one SD of that card's usual time), amber when it wasn't, none for a lookup.
    The id lets the page play it once, though the pill redraws more than once per card."""
    if not cfg.get("focus_ring", True):
        return None
    api = _time_api()
    fn = getattr(api, "last_answer", None) if api else None
    last = fn() if fn else None
    if not last:
        ring_log("no ring: no answer or model yet")
        return None
    age = time.time() * 1000 - last[0]
    if last[1] == "lookup" or age > RING_FRESH_MS:
        if last[0] != _ring_log_seen[0]:        # once per answer, not every redraw
            _ring_log_seen[0] = last[0]
            ring_log(f"no ring: {'lookup' if last[1] == 'lookup' else f'latest answer {age / 1000:.1f} s old'}")
        return None
    return {"id": last[0], "kind": last[1], "style": cfg.get("ring_style", "draw")}


# A short log of how the after-answer rings went (the page reports each one), to
# diagnose rings that stop partway. user_files/ring_debug.log, last RING_LOG_KEEP lines.
RING_LOG_KEEP = 300
_ring_log_seen = [0]


_log_writer = None


def ring_log(line: str) -> None:
    """Add a line, off the main thread: this runs on every answer, and opening a file can
    take a while on Windows with antivirus scanning it."""
    global _log_writer
    stamped = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {line}\n"
    try:
        if _log_writer is None:
            from concurrent.futures import ThreadPoolExecutor
            _log_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="elemental-ring-log")
        _log_writer.submit(_write_ring_log, stamped)
    except Exception:
        pass


def flush_log() -> None:
    """Wait for log lines still being written (Anki is about to move user_files)."""
    if _log_writer is not None:
        try:
            _log_writer.submit(lambda: None).result(timeout=3)
        except Exception:
            pass


def _write_ring_log(stamped: str) -> None:
    path = os.path.join(os.path.dirname(__file__), "user_files", "ring_debug.log")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(stamped)
        if os.path.getsize(path) > RING_LOG_KEEP * 200:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()[-RING_LOG_KEEP:]
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(lines)
    except OSError:
        pass


def on_ring_report(data: str) -> None:
    """From the page: how one ring went (frames drawn, how many by the fallback timer,
    the longest pause between frames, how it ended, any error)."""
    try:
        r = json.loads(data)
    except ValueError:
        return
    flag = "  <-- stalled" if r.get("timer") or r.get("gap", 0) > 100 or r.get("how") != "done" or r.get("err") else ""
    ring_log(f"ring {r.get('kind')}: {r.get('how')}, {r.get('frames')} frames ({r.get('timer')} by timer), "
             f"longest pause {r.get('gap')} ms, {r.get('ms')} ms{', error: ' + r['err'] if r.get('err') else ''}{flag}")


def _reviews_finished(est: dict) -> bool:
    """Reviews count as finished once the green (review) count is 0: red learning
    cards still to come don't keep their time showing — on most days they're under
    two minutes. New cards left still get their own finish time."""
    return est["counts"][2] == 0


def _amber(night: bool) -> str:
    """The retention gradient's yellow, deepened in light mode so it reads on white."""
    rgb = _GRAD_MID if night else _lerp(_GRAD_MID, (29, 39, 51), 0.28)
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb)


def _drift_row(focus: tuple) -> str:
    return f'<div class="sub am note">{tx("{n} of your last {of} cards took much longer", n=focus[0], of=focus[1])}</div>'


def _focus() -> tuple | None:
    """(stalled cards, answers) in the current session's recent window, from the heatmap."""
    api = _time_api()
    return api.focus() if api else None


def _new_color() -> str:
    """The heatmap's "new" pill color, so the bar matches the Time pills."""
    c = _raw().get("pill_new_color")
    return c if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) else "#4a90e2"


def _lock_in() -> dict | None:
    """Today's focus-score numbers from the heatmap's Time Left (see time_left.lock_in)."""
    api = _time_api()
    fn = getattr(api, "lock_in", None) if api else None
    return fn() if fn else None


def _focus_col(lock: dict) -> tuple:
    """Today's focus score, with your usual one under it. (Day Details has the chart.)"""
    typical = lock["typical"]
    under = tx("usually {pct}", pct=f"{round(100 * typical['score'])}%") if typical else txn(lock["n"], "{n} card", "{n} cards")
    return (tx("Focus"), f"{round(100 * lock['score'])}%", f'<span class="sub">{under}</span>')


# Viridis, for the density of the answer dots.
_VIRIDIS = ((68, 1, 84), (71, 45, 123), (59, 82, 139), (44, 114, 142), (33, 145, 140),
            (40, 174, 128), (94, 201, 98), (173, 220, 48), (253, 231, 37))


def _density_rgb(t: float, night: bool) -> tuple:
    """Density 0..1 to a viridis color, the densest dots always the most contrasting:
    toward yellow on the dark panel, toward deep purple on the light one."""
    u = 0.15 + 0.85 * t if night else 0.85 * (1.0 - t)
    f = max(0.0, min(1.0, u)) * (len(_VIRIDIS) - 1)
    i = min(int(f), len(_VIRIDIS) - 2)
    return _lerp(_VIRIDIS[i], _VIRIDIS[i + 1], f - i)


def _densities(xs: list, width: float) -> list:
    """Each point's local density, 0..1 (1 = the densest spot): a 2-px histogram of
    the dots' x positions, smoothed with a small Gaussian, read back at each dot."""
    nb = int(width // 2) + 1
    counts = [0] * nb
    for v in xs:
        counts[min(nb - 1, max(0, int(v // 2)))] += 1
    kernel = [math.exp(-0.5 * (k / 1.5) ** 2) for k in range(-4, 5)]
    smooth = [sum(counts[i + k - 4] * kernel[k] for k in range(9) if 0 <= i + k - 4 < nb) for i in range(nb)]
    top = max(smooth) or 1.0
    return [smooth[min(nb - 1, max(0, int(v // 2)))] / top for v in xs]


def _lock_box(today: tuple, typical, night: bool, points=None) -> str:
    """Two horizontal box plots of answer times in each card's own SDs from its usual
    time (−3 to +5): a typical day (faint, top) and today. Whiskers 5th–95th percentile,
    box the middle half, a tick at the median; the dashed line at +1 is where an answer
    stops counting as focused, the same for every card.
    Today's answers show as dots behind its box, spread up and down more where they crowd
    and colored by how crowded their spot is (viridis), densest on top."""
    w, h = 200.0, 47.0
    lo, hi = -3.0, 5.0              # axis ends, in SDs from the card's usual time

    def x(v):
        return 1 + (max(min(v, hi), lo) - lo) / (hi - lo) * (w - 2)

    ink = "#ffffff" if night else "#1d2733"
    faint = "rgba(255,255,255,.35)" if night else "rgba(29,39,51,.3)"
    grid = "rgba(255,255,255,.10)" if night else "rgba(29,39,51,.10)"

    def box(b, y, bh, stroke, fill, med):
        p5, q1, q2, q3, p95 = (x(v) for v in b)
        mid = y + bh / 2
        return (
            f'<line x1="{p5:.1f}" y1="{mid}" x2="{q1:.1f}" y2="{mid}" stroke="{stroke}" stroke-width="1"/>'
            f'<line x1="{q3:.1f}" y1="{mid}" x2="{p95:.1f}" y2="{mid}" stroke="{stroke}" stroke-width="1"/>'
            f'<line x1="{p5:.1f}" y1="{y + 2}" x2="{p5:.1f}" y2="{y + bh - 2}" stroke="{stroke}" stroke-width="1"/>'
            f'<line x1="{p95:.1f}" y1="{y + 2}" x2="{p95:.1f}" y2="{y + bh - 2}" stroke="{stroke}" stroke-width="1"/>'
            f'<rect x="{q1:.1f}" y="{y}" width="{max(q3 - q1, 2):.1f}" height="{bh}" rx="2" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
            f'<line x1="{q2:.1f}" y1="{y - 1}" x2="{q2:.1f}" y2="{y + bh + 1}" stroke="{med}" '
            'stroke-width="2" stroke-linecap="round"/>'
        )

    svg = (f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}" '
           'style="display:block;margin:6px 0 3px;overflow:visible;">')
    ticks = ((-2, "−2"), (-1, "−1"), (0, tx("usual")), (1, "+1"), (2, "+2"), (3, "+3"), (4, tx("+4 SD")))
    for v, label in ticks:
        svg += (f'<line x1="{x(v):.1f}" y1="0" x2="{x(v):.1f}" y2="33" stroke="{grid}" stroke-width="1"/>'
                f'<text x="{x(v):.1f}" y="44" font-size="8.5" text-anchor="middle" fill="{ink}" '
                f'fill-opacity=".5">{label}</text>')
    svg += (f'<line x1="{x(estimator.LOCK_SD):.1f}" y1="0" x2="{x(estimator.LOCK_SD):.1f}" y2="33" stroke="{ink}" '
            'stroke-opacity=".35" stroke-width="1" stroke-dasharray="2 2"/>')
    if typical:
        svg += box(typical, 3, 8, faint, "none", faint)
    top, bh = 16, 15
    xs = [x(v) for v in points or ()]
    dots = []
    mid = top + bh / 2
    for i, (cx, d) in enumerate(zip(xs, _densities(xs, w))):
        jitter = (i * 0.6180339887) % 1.0 - 0.5    # evenly spread, the same every redraw
        # Crowded stretches spread to the box's full height, sparse ones stay near the
        # middle line, so the cloud's outline traces the density (like a violin).
        dots.append((d, cx, mid + jitter * (bh - 3) * (0.15 + 0.85 * d)))
    for d, cx, cy in sorted(dots):
        fill = "#%02x%02x%02x" % tuple(int(c) for c in _density_rgb(d, night))
        svg += f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="1.2" fill="{fill}" fill-opacity=".85"/>'
    outline = "rgba(255,255,255,.8)" if night else "rgba(29,39,51,.75)"
    svg += box(today, top, bh, outline, "none", ink)
    return svg + "</svg>"


def _show_left() -> bool:
    """Time Left's "Show as" choice: hours and minutes left rather than a finish clock."""
    return _raw().get("time_show_as") == "left"


def _sparkline(eases: list, cfg: dict, night: bool, accent: str, drift: bool = False) -> str:
    """Sparkline of the overall (cumulative) retention % over the last N cards,
    auto-zoomed tight to that range.

    This plots the same number shown in the headline — your whole-session
    retention % — and how it has drifted over the recent `rolling_window` cards,
    so the line's endpoint equals the displayed %. The y-axis fits just the
    min–max of those recent values (plus a little pad), so the small movements
    are visible. The percentage only moves on the current card (a correct nudges
    it up a hair, a wrong drops it more), so there are no sliding-window
    artefacts — no flat-on-correct, no jumps from old mistakes aging out.
    """
    span = max(5, int(cfg.get("rolling_window", 20)))
    cum_c = cum_n = 0
    cum = []
    for e in eases:
        cum_n += 1
        if e > 1:
            cum_c += 1
        cum.append(cum_c / cum_n * 100.0)
    series = cum[-span:]
    if len(series) < 2:
        return ""

    k = 120  # keep per-card detail for the default 100-card span
    if len(series) > k:
        series = [series[round(i * (len(series) - 1) / (k - 1))] for i in range(k)]
    series = _soften(series, max(0, int(cfg.get("smoothing", 2))))

    target_pct = round(_target_fraction(cfg) * 100)
    line = _retention_text_color(series[-1] / 100.0, cfg, night)
    w, h = 60.0, 16.0

    # Tight autoscale: fit just the recent range so the drift is visible. Pad is
    # proportional to the range, so as the session converges (range shrinking to
    # a few tenths of a percent) the view keeps zooming in and the line still
    # fills the height. The tiny floor only matters for a perfectly flat run.
    lo, hi = min(series), max(series)
    pad = max(0.02, (hi - lo) * 0.12)
    ylo, yhi = lo - pad, hi + pad
    rng = (yhi - ylo) or 1.0

    def _x(i):
        return i / (len(series) - 1) * w

    def _y(v):
        return h - (v - ylo) / rng * h

    path = _smooth_path([(_x(i), _y(v)) for i, v in enumerate(series)])
    svg = (
        f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}" '
        f'style="display:block;flex:0 0 auto;overflow:visible;">'
    )
    if ylo <= target_pct <= yhi:  # only show the target line if it's in view
        ty = _y(target_pct)
        svg += (
            f'<line x1="0" y1="{ty:.1f}" x2="{w:.0f}" y2="{ty:.1f}" stroke="#6f819b" '
            f'stroke-width="0.8" stroke-dasharray="2 2" opacity="0.6"></line>'
        )
    svg += (
        f'<path d="{path}" fill="none" stroke="{line}" stroke-width="1.6" '
        f'stroke-linejoin="round" stroke-linecap="round"></path>'
        f'<circle cx="{_x(len(series) - 1):.1f}" cy="{_y(series[-1]):.1f}" r="1.9" fill="{line}"></circle>'
    )
    if drift:
        # Drifting: a soft amber ring around the endpoint (the hover panel says why).
        cx, cy = _x(len(series) - 1), _y(series[-1])
        svg += (f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4.6" fill="none" stroke="{_amber(night)}" '
                f'stroke-width="1.2" opacity="0.9"></circle>'
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="7.2" fill="none" stroke="{_amber(night)}" '
                f'stroke-width="1" opacity="0.28"></circle>')
    svg += '</svg>'
    return svg


def _soften(series: list, k: int) -> list:
    """Light centered moving average (±k points). The window shrinks toward the
    ends, so the first and last points are left exactly as they are — the line
    still ends on the true current percentage."""
    if k <= 0:
        return series
    n = len(series)
    out = []
    for i in range(n):
        r = min(k, i, n - 1 - i)
        window = series[i - r:i + r + 1]
        out.append(sum(window) / len(window))
    return out


def _smooth_path(pts: list) -> str:
    """SVG path through the points using monotone cubic interpolation
    (Fritsch–Carlson): rounded corners, but no overshoot past the real values."""
    n = len(pts)
    if n < 3:
        return "M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in pts)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    d = [(ys[i + 1] - ys[i]) / ((xs[i + 1] - xs[i]) or 1e-9) for i in range(n - 1)]
    m = [d[0]] + [
        0.0 if d[i - 1] * d[i] <= 0 else (d[i - 1] + d[i]) / 2 for i in range(1, n - 1)
    ] + [d[-1]]
    for i in range(n - 1):
        if d[i] == 0:
            m[i] = m[i + 1] = 0.0
            continue
        a, b = m[i] / d[i], m[i + 1] / d[i]
        s = a * a + b * b
        if s > 9:
            t = 3 / math.sqrt(s)
            m[i], m[i + 1] = t * a * d[i], t * b * d[i]
    out = f"M{xs[0]:.2f},{ys[0]:.2f}"
    for i in range(n - 1):
        dx = (xs[i + 1] - xs[i]) / 3
        out += (
            f" C{xs[i] + dx:.2f},{ys[i] + m[i] * dx:.2f}"
            f" {xs[i + 1] - dx:.2f},{ys[i + 1] - m[i + 1] * dx:.2f}"
            f" {xs[i + 1]:.2f},{ys[i + 1]:.2f}"
        )
    return out


_marker_page = None     # the reviewer page marker.js was last sent to (it stays across cards)


def marker_missing() -> None:
    """The reviewer page lost the script (reloaded): send it again with the next update."""
    global _marker_page
    _marker_page = None
    _schedule_update()


# Level with the top bar (Aether): the pill sits in the top bar's own page and its panel in the
# card's, since neither page can draw over the other. Python passes the hover along.
_bar_page = False       # marker.js is on the top bar's page
_bar_on = False         # ...and shows the pill there
_bar_fits = True        # there's room beside the bar's buttons (its page measures this)
_BAR_CORNERS = {"top-right": "top:9px !important;right:14px !important;",
                "top-left": "top:9px !important;left:14px !important;"}
_SHEET_CORNERS = {"top-right": "top:0 !important;right:14px !important;",
                  "top-left": "top:0 !important;left:14px !important;"}


def _beside_notch(payload: dict) -> dict:
    """What the pill has where the top bar sits beside an iPhone's notch: no glass, just the ring
    and the time (or retention)."""
    side, mid = notch.side(), notch.middle()
    return {"notch": True, "news": "", "tight": side < 100, "pill": payload["slim" if side >= 100 else "slimmer"],
            "corner": f"top:{mid - 17}px !important;right:0 !important;width:{side}px !important;"}


def _level(cfg) -> bool:
    """Should the pill sit level with the top bar? Only in a top corner, with Aether's bar on
    screen. A pill that can be dragged stays on the card: it couldn't leave the bar's page. (On a
    phone it can't be dragged: the handle needs a mouse.)"""
    if cfg["position"] not in _BAR_CORNERS or (cfg.get("draggable") and not touch.narrow()):
        return False
    try:
        from . import calm_home
        return calm_home.enabled(_get_config()) and not mw.pm.hide_top_bar()
    except Exception:
        return False


def _bar_remove() -> None:
    global _bar_on
    if _bar_on:
        _bar_on = False
        try:
            mw.toolbar.web.eval("if (window.RTMarker) window.RTMarker.remove();")
        except Exception:
            pass


def _bar_update(payload: dict, position: str) -> None:
    global _bar_page, _bar_on
    data = dict(payload, mode="bar", panel="", corner=_BAR_CORNERS[position], draggable=False,
                noblur=_low_power() or not _bg_on_bars())
    if notch.on():
        data.update(_beside_notch(payload))
    data = json.dumps(data)
    if _bar_page:
        mw.toolbar.web.eval(f"if (window.RTMarker) window.RTMarker.update({data}); else pycmd('heatmap:ls:missing');")
    else:
        mw.toolbar.web.eval(_MARKER_JS + "\nwindow.RTMarker.update(" + data + ");")
        _bar_page = True
    _bar_on = True


def on_bar_message(m: str) -> None:
    """From the pill in the top bar: hovered (1) or left (0), room or not (fit:1, fit:0), or
    its page lost the script (missing)."""
    global _bar_page, _bar_fits
    if m in ("0", "1", "tap"):
        if _bar_on and mw.state == "review" and mw.reviewer is not None and mw.reviewer.web is not None:
            mw.reviewer.web.eval("if (window.RTMarker) window.RTMarker.peek(%s);" % {"0": "false", "1": "true", "tap": "'tap'"}[m])
    elif m == "missing":
        _bar_page = False
        _schedule_update()
    elif m.startswith("fit:"):
        fits = m == "fit:1"
        if fits != _bar_fits:
            _bar_fits = fits
            _schedule_update()


def _on_set_content(web_content, context) -> None:
    # The reviewer page is drawn anew (entering review, a theme change): no script on it yet
    global _marker_page, _bar_page, _bar_on
    try:
        from aqt.reviewer import Reviewer
        from aqt.toolbar import TopToolbar
        if isinstance(context, Reviewer):
            _marker_page = None
        elif isinstance(context, TopToolbar):
            _bar_page = False
            if _bar_on:         # redrawn while reviewing: put the pill back
                _bar_on = False
                _schedule_update()
    except Exception:
        pass


def _remove_marker() -> None:
    """Remove the marker from whatever page the reviewer web is showing, and the top bar."""
    _bar_remove()
    try:
        if mw.reviewer is not None and mw.reviewer.web is not None:
            mw.reviewer.web.eval(
                "(function(){var e=document.getElementById('ret-marker');"
                "if(e)e.remove();e=document.getElementById('hm-pill-top');if(e)e.textContent='';})();"
            )
    except Exception:
        pass


# ──────────────────────────────────────────────────────────────
# Time left comes from the Interactive Heatmap (Settings → Time Left), which
# fits the model, runs the daily accuracy check and corrects the estimate.
# ──────────────────────────────────────────────────────────────
def _time_api():
    """Time Left, when it's switched on (Settings → Time Left), else None."""
    return time_left if time_left.enabled() else None


def _reviewer_counts():
    try:
        # The reviewer's own queue counts (what the top bar shows) — no extra
        # scheduler work, and the card on screen still counts as left.
        return mw.reviewer._v3.counts()[1]
    except Exception:
        try:
            return mw.col.sched.counts()
        except Exception:
            return None


_est_ready = None       # (deck id, estimate) worked out off the main thread for the next build


def _reviewer_estimate(did: int) -> dict | None:
    global _est_ready
    if _est_ready is not None and _est_ready[0] == did:
        est, _est_ready = _est_ready[1], None
        return est
    api = _time_api()
    if api is None:
        return None
    counts = _reviewer_counts()
    if counts is None:
        return None
    return api.estimate(did, counts)


def _fmt_dur(sec: float) -> str:
    return lang.dur(sec, "&lt;", pad=True)


def _fmt_clock(dt: datetime.datetime) -> str:
    return lang.clock(dt, True)


# ──────────────────────────────────────────────────────────────
# Reviewer marker
# ──────────────────────────────────────────────────────────────
_pending = False


def _schedule_update() -> None:
    """Update the pill once the current event is done. Answering a card fires the answer
    hook and then the next card's question hook in the same pass, so the two share one
    update instead of building the pill twice."""
    global _pending
    if _pending:
        return
    _pending = True
    QTimer.singleShot(0, _run_update)


_est_busy = False       # a background estimate is running
_est_again = False      # and another update was asked for meanwhile


def _run_update() -> None:
    global _pending, _est_busy, _est_again
    _pending = False
    if _est_busy:           # the running one is for an older card: redo it when it lands
        _est_again = True
        return
    # Time left is the slow part (every due card at every pace, ~30 ms on a big deck):
    # work it out off the main thread, so the next card never waits on it, then draw
    # the pill once with it.
    prep = None
    try:
        if (enabled() and mw.state == "review" and getattr(mw.reviewer, "card", None) is not None
                and _cfg().get("show_time_left", True) and _time_api() is not None):
            counts = _reviewer_counts()
            if counts is not None:
                did = _current_deck_id()
                prep = (did, time_left.estimate_prep(did, counts))
    except Exception:
        prep = None
    if prep is None or prep[1] is None:
        _draw_update()
        return
    _est_busy = True
    did, inputs = prep

    def work():
        return time_left.estimate_run(inputs)

    def landed(fut):
        global _est_busy, _est_again, _est_ready
        _est_busy = False
        if _est_again:      # answered again meanwhile: this one's out of date
            _est_again = False
            _schedule_update()
            return
        try:
            _est_ready = (did, fut.result())
        except Exception:
            _est_ready = None
        _draw_update()
        _est_ready = None

    try:
        # its own read-only connection, not Anki's: no waiting behind Anki's collection work
        mw.taskman.run_in_background(work, landed, uses_collection=False)
    except Exception:
        _est_busy = False
        _draw_update()


def _draw_update() -> None:
    hold = getattr(_get_config, "hold", None)
    if hold:
        hold(True)
    try:
        _update_marker()
    finally:
        if hold:
            hold(False)


def _update_marker() -> None:
    if not enabled() or mw.state != "review" or mw.reviewer is None or mw.reviewer.web is None:
        return
    # No current card means reviews are finished (Anki is about to move to the
    # deck overview) — the number can't change, so take the marker away rather
    # than letting an async re-inject land on the overview page.
    if getattr(mw.reviewer, "card", None) is None:
        _remove_marker()
        return
    payload = _build_payload()
    if payload is None:
        _remove_marker()
        return
    cfg = _cfg()
    # `corner` is the DEFAULT spot; a dragged position (saved in the webview's
    # localStorage) overrides it and persists across cards/restarts.
    payload["corner"] = _POSITIONS.get(cfg["position"], _POSITIONS["top-right"])
    small = touch.narrow()
    payload["draggable"] = bool(cfg.get("draggable")) and not small
    if _level(cfg):
        _bar_update(payload, cfg["position"])       # without room there it's hidden, but still measured
        if notch.on():
            payload.update(mode="sheet", corner=_SHEET_CORNERS["top-right"], left=False)
        elif _bar_fits:
            payload.update(mode="sheet", corner=_SHEET_CORNERS[cfg["position"]], left=cfg["position"] == "top-left")
    else:
        _bar_remove()
    if small and not payload.get("mode"):       # on the card of a phone: just the numbers, and room above the text
        payload.update(small=True, news="", pill=payload["slim"], push=cfg["position"].startswith("top"))
    global _marker_page
    data = json.dumps(payload)
    page = id(mw.reviewer.web.page())
    if _marker_page == page:
        # the script is already on this page (it stays across cards): just the numbers; if
        # the page was reloaded some other way, it asks for the script again
        mw.reviewer.web.eval(f"if (window.RTMarker) window.RTMarker.update({data}); "
                             "else pycmd('heatmap:rt:missing');")
    else:
        mw.reviewer.web.eval(_MARKER_JS + "\nwindow.RTMarker.update(" + data + ");")
        _marker_page = page


# ──────────────────────────────────────────────────────────────
# Hooks
# ──────────────────────────────────────────────────────────────
# The card comes first: Anki plays its audio and then draws it in the page, and anything
# done on the main thread or in the page meanwhile holds the card back. So the pill (and
# the ring after an answer) waits until the card is on screen. Anki's page shows each card
# through a queue (images, the card's HTML, MathJax, then visible); a step added to the
# end of it runs once the card is up, and a frame later the page tells us
# (heatmap:rt:shown:<n>). If that never comes (an older Anki, a page reload), a timer
# updates it anyway.
SHOWN_FALLBACK_MS = 1500
_SHOWN_JS = ("(function(){function go(){requestAnimationFrame(function(){setTimeout(function(){"
             "pycmd('heatmap:rt:shown:%d');},0);});}"
             "if(window._queueAction)_queueAction(go);else go();})();")
_shown_asked = 0        # the latest card we're waiting on
_shown_done = 0         # the latest one handled
_questions = 0          # question hooks so far (did one follow an answer?)


def _wait_for_card() -> None:
    global _shown_asked
    _shown_asked += 1
    n = _shown_asked
    try:
        mw.reviewer.web.eval(_SHOWN_JS % n)
    except Exception:
        card_shown(n)
        return
    QTimer.singleShot(SHOWN_FALLBACK_MS, lambda: card_shown(n))


def card_shown(n) -> None:
    """The card is on screen (from the page, or the fallback timer): update the pill."""
    global _shown_done
    try:
        n = int(n)
    except (TypeError, ValueError):
        return
    if n != _shown_asked or n <= _shown_done:
        return              # an older card, or already done
    _shown_done = n
    _schedule_update()


def _on_answer(reviewer, card, ease: int) -> None:
    # The next card's question hook follows in the same pass and waits for that card to be
    # drawn. Without one (reviews finished), update now: that takes the pill away.
    if not enabled():
        return
    seen = _questions
    QTimer.singleShot(0, lambda: _questions == seen and _schedule_update())


def _on_show_question(card) -> None:
    # Webview reloads each card, wiping the marker div — re-inject, once the card is up.
    global _questions
    _questions += 1
    if enabled():
        _wait_for_card()
    else:
        _bar_remove()


def refresh() -> None:
    """Settings were saved: show the change on the card that's up."""
    if mw.state != "review":
        return
    if enabled():
        _schedule_update()
    else:
        _remove_marker()


# ──────────────────────────────────────────────────────────────
# Settings preview
# ──────────────────────────────────────────────────────────────
def _sample_eases() -> list:
    """A session at about 91% that dips mid-way and recovers."""
    out = []
    for i in range(90):
        miss = (i % 17 == 8) or (40 <= i <= 48 and i % 3 == 0)
        out.append(1 if miss else 3)
    return out


def _sample_pomo() -> dict:
    """Block 2 of 4 with 18:42 left, counting down."""
    left = 18 * 60 + 42
    return {"phase": "focus", "block": 2, "of": 4, "total": 25 * 60, "left": left, "running": True,
            "end_ms": int((time.time() + left) * 1000)}


def _sample_lock() -> dict:
    """A focus score of 86% over 96 answers, with a typical day of 81%."""
    import math
    xs = sorted(1.15 * math.sin(2.39996 * i) * (0.4 + i / 96) for i in range(96))
    xs = [x + (1.6 if i > 88 else 0) for i, x in enumerate(xs)]
    return {"score": 0.86, "n": 96, "box": (-1.25, -0.5, 0.05, 0.62, 2.1), "points": xs,
            "lookups": 2, "away": 1, "typical": {"score": 0.81, "box": (-1.3, -0.55, 0.0, 0.72, 2.6)},
            "range": (0.72, 0.89)}


def focus_preview() -> str:
    """The focus score as the Live Stats panel shows it, with sample numbers and a line on what
    it counts, for the Time & focus page's preview."""
    name, value, under = _focus_col(_sample_lock())
    return (f'<div class="row"><span class="label">{name}</span><span class="big">{value}</span></div>{under}'
            f'<div class="desc">{tx("Cards you answered in about the time they usually take you.")}</div>')


def preview_payload(overrides: dict, night: bool, show_left: bool) -> dict | None:
    """The pill and its hover panel drawn from sample numbers, with the Settings window's
    current choices (overrides: _cfg keys) — for the preview on the Review Pill page."""
    g = globals()
    est = {"all": {"n": 140, "mean": 3720, "lo": 3100, "hi": 4400},
           "reviews": {"n": 120, "mean": 2900, "lo": 2400, "hi": 3500},
           "new": {"n": 20, "mean": 820, "lo": 600, "hi": 1100},
           "done": 1500, "reviews_first": True, "counts": (20, 4, 120)}
    cfg = dict(_cfg(), **overrides)     # read before the swap below replaces _cfg
    swap = {
        "_cfg": lambda: dict(cfg),
        "_is_night": lambda: night,
        "_current_deck_id": lambda: 0,
        "_session_eases": lambda did: _sample_eases(),
        "_deck_stats": lambda did: (1180, 132),
        "_reviewer_estimate": lambda did: est,
        "_focus": lambda: None,
        "_lock_in": _sample_lock,
        "_ring": lambda cfg: None,
        "_show_left": lambda: show_left,
        "_pomo_state": lambda: _sample_pomo() if cfg.get("pomo") else None,
        "_progress": lambda did: (312, 540, 228),
    }
    saved = {k: g[k] for k in swap}
    g.update(swap)
    try:
        return _build_payload()
    finally:
        g.update(saved)


def preview_page(payload: dict | None, corner: str, night: bool, photo: tuple | None = None) -> str:
    """A small review screen with the pill on it, its panel held open. photo: (path relative
    to the add-on folder, strength) of the background photo shown behind reviews, if any;
    the page is loaded with the add-on folder as its base."""
    bg, fg = ("#2c2c2c", "#ececee") if night else ("#ffffff", "#333333")      # Anki's dark canvas
    photo_css = ""
    if photo and photo[0]:
        photo_css = (f'body::before{{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;'
                     f'background:url("{photo[0]}") center/cover no-repeat;opacity:{float(photo[1]):.3f}}}')
    if payload is None:
        body = '<div class="empty">' + tx("Switch on Retention or When you'll finish to see the pill.") + "</div>"
        script = ""
    else:
        payload = dict(payload, corner=_POSITIONS.get(corner, _POSITIONS["top-right"]), draggable=False, preview=True)
        script = (f"<script>{_MARKER_JS}\nwindow.RTMarker.update(window.__hmLastPayload = {json.dumps(payload)});\n"
                  # hold the hover panel open for the preview
                  "(function(){var h=document.querySelector('ret-marker');if(!h||!h.shadowRoot)return;"
                  "var s=document.createElement('style');s.textContent='.panel{opacity:1!important;"
                  "visibility:visible!important;transform:none!important}';h.shadowRoot.appendChild(s);})();"
                  "</script>")
        # A cloze card and Anki's answer bar, on the side away from the pill's panel
        side = "right:0" if "left" in corner else "left:0"
        body = (f'<div class="side" style="{side}">'
                '<div class="card">' + tx("S1 (“lub”) is the sound of the {cloze} valves closing").replace(
                    "{cloze}", '<span class="cloze">[...]</span>') + "</div>"
                f'<div class="hint">{tx("Cardiology · Heart sounds")}</div>'
                '<div class="bar"><div class="counts"><span class="n">20</span> + '
                '<span class="l">4</span> + <span class="r">120</span></div>'
                f'<div class="btn">{tx("Show Answer")}</div></div></div>')
    # clozes as the Clean Reading card style draws them: blue on a faint blue tint
    cloze, tint, muted = ("#0a84ff", "rgba(10,132,255,.12)", "#8e8e93") if night else ("#0a6cff", "rgba(10,108,255,.07)", "#8a8a8e")
    new_c, lrn_c, rev_c = ("#93c5fd", "#fca5a5", "#86efac") if night else ("#2563eb", "#dc2626", "#16a34a")
    btn_bg, btn_bd, bar_bd = (("rgba(255,255,255,.07)", "rgba(255,255,255,.12)", "rgba(255,255,255,.10)") if night
                              else ("#ffffff", "#c8c8cc", "#e5e5ea"))
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>"
            f"html{{background:{bg}}}html,body{{margin:0;height:100%;color:{fg};overflow:hidden;"
            f"font-family:-apple-system,'Segoe UI',Roboto,sans-serif}}"
            f".side{{position:absolute;top:0;bottom:0;width:56%;display:flex;flex-direction:column;"
            f"align-items:center;justify-content:center;text-align:center}}"
            f".card{{font-size:20px;line-height:1.45;max-width:78%}}"
            f".cloze{{color:{cloze};font-weight:650;background:{tint};border-radius:.3em;padding:0 .2em}}"
            f".hint{{margin-top:14px;font-size:11px;letter-spacing:.02em;color:{muted}}}"
            f".bar{{position:absolute;left:12%;right:12%;bottom:0;padding:8px 0 12px;"
            f"border-top:1px solid {bar_bd};display:flex;flex-direction:column;align-items:center;gap:6px}}"
            f".counts{{font-size:12px;color:{muted}}}"
            f".counts .n{{color:{new_c}}} .counts .l{{color:{lrn_c}}} .counts .r{{color:{rev_c}}}"
            f".counts span{{font-weight:600}}"
            f".btn{{font-size:13px;padding:5px 18px;border-radius:6px;background:{btn_bg};"
            f"border:1px solid {btn_bd};color:{fg}}}"
            f".empty{{padding:40px;text-align:center;opacity:.6;font-size:13px}}"
            f"{photo_css}</style></head><body class='{'nightMode' if night else ''}'>{body}{script}</body></html>")


def preview_ring_js(kind: str, style: str, n: int) -> str:
    """Replays the after-answer ring on the preview page."""
    return (f"window.RTMarker && window.RTMarker.update(Object.assign({{}}, window.__hmLastPayload || {{}}, "
            f"{{ring: {json.dumps({'id': n, 'kind': kind, 'style': style})}}}));")
