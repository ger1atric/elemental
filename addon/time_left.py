"""
Time left — how long today's remaining cards will take, learned from your own
review history (estimator.py), with a daily accuracy check that also corrects it
(accuracy.py).

Shown, when switched on in Settings → Time & focus:
  • a Time column in the deck list,
  • today's total as a pill under the decks (above the heatmap without the modern deck theme),
  • a line on the deck overview,
  • Tools → Time Estimate Accuracy.

Other add-ons (the Retention Tracker's review-screen pill) read it through the
small API at the bottom: enabled(), estimate(), focus(), drifting(), lock_in(),
lock_days(), last_answer(), listeners.

Everything reads the collection through its own read-only sqlite connection
(through col.db on Windows, SELECTs only, which keep Undo; see estimator.connect),
and the model fit and the accuracy check run off the main thread. Off by default.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sys
import threading
import time

from urllib.parse import quote

from aqt import gui_hooks, mw
from aqt.qt import QAction, QDialog, QTimer, QUrl, QVBoxLayout, qconnect

from . import lang
from .lang import num, tx, txn

try:
    # Anki's own web view: the page is served by Anki's local media server, so it
    # has no size limit and isn't blocked like a bare QWebEngineView.setHtml page.
    from aqt.webview import AnkiWebView
except ImportError:     # very old Anki
    AnkiWebView = None
    from aqt.qt import QWebEngineView

from . import config_file, estimator, focus_log, lowpower, startup_cache

TIME_LEFT_API = 1

_get_config = _write_config = None
_addon_name = ""
_dir = os.path.dirname(__file__)

DEFAULTS = {
    "time_estimate_enabled": False,
    "time_deck_column": True,
    "time_today_pill": True,
    "time_overview": True,
    "time_desk_time": True,
    "time_show_as": "finish",      # finish (clock time) | left (hours and minutes)
    "focus_away_is_lookup": False,  # focus score: leaving Anki during a card = a lookup
    "focus_reading_counts": False,  # focus score: judge a card by its question side if you stayed
    "focus_scroll_left_out": True,  # focus score: a card you scrolled (read closely) is left out
}


def setup(get_config, write_config, addon_name: str) -> None:
    """Called once by the heatmap with its config helpers."""
    global _get_config, _write_config, _addon_name
    _get_config, _write_config, _addon_name = get_config, write_config, addon_name
    focus_log.setup(enabled, lookup_key, _scroll_left_out)    # first, so its file is open before the model fit reads it
    estimator.use_anki_when_locked(lambda: mw.col.db if mw.col is not None else None)
    gui_hooks.profile_did_open.append(_on_profile_open)
    gui_hooks.profile_will_close.append(_on_profile_close)
    try:
        gui_hooks.operation_did_execute.append(_on_op)
    except AttributeError:
        pass
    _add_menu()


def _db_col_stamp():
    try:
        if mw.col is None:
            return None
        row = mw.col.db.first("SELECT mod, scm FROM col")
        return (int(row[0]), int(row[1])) if row and row[0] is not None and row[1] is not None else None
    except Exception:
        return None


def _on_op(changes, handler) -> None:
    """Card or deck-preset edits (suspend, bury, reschedule, limits) can change due-card
    costs without touching revlog; deck collapse/expand does not set these flags.
    Anki's synthetic mw.reset() after sync passes handler=None even on a no-op sync:
    keep _db_cache when (col.mod, col.scm) is unchanged."""
    global _db_cache
    if getattr(changes, "card", False) or getattr(changes, "deck_config", False):
        if handler is None and _db_cache is not None:
            cached_stamp = _db_cache[2]
            if cached_stamp is not None and _db_col_stamp() == cached_stamp:
                return
        _db_cache = None


def _conf() -> dict:
    cfg = dict(DEFAULTS)
    try:
        cfg.update(_get_config() or {})
    except Exception:
        pass
    return cfg


def lookup_key() -> str:
    """The review-screen key that leaves a card out of the focus score. "F", the first
    default, is Anki's own Create Filtered Deck key, so it never fired: use X instead."""
    key = str(_conf().get("focus_lookup_key", "x") or "")
    return "x" if key.lower() == "f" else key


def enabled() -> bool:
    return bool(_conf().get("time_estimate_enabled"))


def _desk() -> bool:
    return bool(_conf().get("time_desk_time", True))


def _migrate() -> None:
    """First run: if the Retention Tracker was already showing time left, carry its
    choices over so nothing disappears; everyone else starts with it off."""
    try:
        stored = config_file.read(_addon_name) or {}
    except Exception:
        return
    # Done before, or already on. (A stored False proves nothing: the heatmap writes all
    # its defaults when Settings are saved or it updates.)
    if stored.get("time_left_migrated") or stored.get("time_estimate_enabled"):
        return
    rt = None
    for name in ("retention_tracker",):
        try:
            rt = mw.addonManager.getConfig(name)
        except Exception:
            rt = None
    cfg = _get_config()
    cfg["time_left_migrated"] = True
    if rt and (rt.get("deck_list_time", True) or rt.get("show_time_left", True)):
        cfg.update({"time_estimate_enabled": True,
                    "time_deck_column": bool(rt.get("deck_list_time", True)),
                    "time_today_pill": bool(rt.get("deck_list_time", True)),
                    "time_overview": bool(rt.get("overview_time", True)),
                    "time_desk_time": bool(rt.get("desk_time", True))})
    else:
        cfg["time_estimate_enabled"] = False
    _write_config(cfg)


def _is_night() -> bool:
    try:
        from aqt.theme import theme_manager
        return bool(theme_manager.night_mode)
    except Exception:
        return False


def _new_color() -> str:
    """The heatmap's "new" pill color, so the time pills match the count pills."""
    c = _conf().get("pill_new_color")
    return c if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) else "#4a90e2"


def _glass_opacity() -> float:
    try:
        return float(_conf().get("glass_opacity", 0.45))
    except (TypeError, ValueError):
        return 0.45


def _current_deck_id() -> int:
    try:
        return int(mw.col.decks.get_current_id())
    except Exception:
        return 0


# ──────────────────────────────────────────────────────────────
# The model (fit once per Anki day, off the main thread)
# ──────────────────────────────────────────────────────────────
_model = None       # estimator.Model for the open profile
_model_gen = 0      # monotonic generation bumped whenever _model changes
_fitting = False
_after_fit = None   # a redraw that waited for this fit (the heatmap's, at startup)
deck_refresh = None  # set by the heatmap: redraws the deck list, joining its own pending redraw
listeners = []      # called with no arguments whenever a new day's model lands


def _background(task, done) -> None:
    """Run off the main thread WITHOUT queuing behind (or blocking) Anki's own
    collection work. Our tasks read the collection through their own read-only
    connection, so they don't need — and mustn't hold — Anki's collection queue:
    anything holding it makes answering a card wait, which looks like a freeze.
    (On Windows they read through col.db instead, statement by statement; see
    estimator.connect.)"""
    try:
        mw.taskman.run_in_background(task, done, uses_collection=False)
    except TypeError:       # Anki before 2.1.45 has one queue
        mw.taskman.run_in_background(task, done)


def _get_model():
    """The current day's model; kicks off a background fit when it's missing or stale
    (returns the stale one meanwhile, or None before the first fit lands)."""
    global _fitting, _model, _model_gen, _db_cache
    if mw.col is None or not enabled():
        return None
    estimator.scroll_left_out = _scroll_left_out()     # for the fit and for today's reads
    try:
        cutoff = int(mw.col.sched.day_cutoff)
    except Exception:
        return _model
    if (_model is None or _model.cutoff != cutoff) and not _fitting:
        path = mw.col.path
        log_path, away, reading = focus_log.path(), _away_is_lookup(), _reading_counts()
        # Fitted earlier today (Anki was restarted): the saved model, not ~2 s of fitting
        key = (path, cutoff, log_path, bool(away), bool(reading), estimator.scroll_left_out)
        saved = startup_cache.model_get(key)
        if saved is not None and getattr(saved, "cutoff", None) == cutoff:
            _model = saved
            _model_gen += 1
            _db_cache = None
            return _model
        _fitting = True

        def done(fut) -> None:
            global _model, _model_gen, _fitting, _after_fit, _db_cache
            _fitting = False
            after, _after_fit = _after_fit, None
            try:
                m = fut.result()
            except Exception:
                if after:
                    after()
                return
            if mw.col is None or mw.col.path != path:
                return
            _model = m
            _model_gen += 1
            _db_cache = None
            _background(lambda: startup_cache.model_put(key, m), None)    # for a restart later today
            _refresh_views()
            # A new Anki day: redo the accuracy check once things have settled.
            QTimer.singleShot(90_000, _run_accuracy)

        _background(lambda: estimator.fit(path, cutoff, log_path, away, reading), done)
    return _model


def fitting() -> bool:
    return _fitting


def after_fit(fn) -> None:
    """Run fn after the fit in progress (it redraws the screen anyway when it works)."""
    global _after_fit
    _after_fit = fn


def _refresh_views() -> None:
    try:
        if mw.state == "deckBrowser":
            (deck_refresh or mw.deckBrowser.refresh)()
        elif mw.state == "overview":
            mw.overview.refresh()
    except Exception:
        pass
    for fn in list(listeners):
        try:
            fn()
        except Exception:
            pass


def _top_name(did: int) -> str:
    try:
        return str(mw.col.decks.name(did)).split("::")[0]
    except Exception:
        return ""


def _tree_totals(m, tree, costs, ds, visit=None) -> tuple:
    """(reviews+learning, new) Costs for a deck tree, by the scheduler's counts;
    visit(node, work, new) sees every deck's subtree."""
    total_work, total_new = estimator.Cost(), estimator.Cost()

    def walk(node, top):
        rev, lrn = estimator.Cost(), estimator.Cost()
        own = costs.get(node.deck_id)
        if own:
            rev.add(own[0])
            lrn.add(own[1])
        for child in node.children:
            r, l = walk(child, top)
            rev.add(r)
            lrn.add(l)
        work = estimator.Cost().add(lrn)
        if rev.n:
            # Daily limits can hold back some due reviews; cost the ones you'll see.
            work.add(rev, min(1.0, node.review_count / rev.n))
            work.n += node.review_count - rev.n
        new = estimator.new_cost(m, top, node.new_count, ds)
        if visit:
            visit(node, work, new)
        if node.level == 1:
            total_work.add(work)
            total_new.add(new)
        return rev, lrn

    for child in tree.children:
        walk(child, child.name.split("::")[0])
    return total_work, total_new


_left = None    # (path, cutoff, when, predicted seconds left in the whole collection)


def _left_stale(cutoff: int, margin: float = 0.0, path: str | None = None) -> bool:
    snap = _left
    if snap is None or snap[1] != cutoff or time.time() - snap[2] > 60 - margin:
        return True
    return path is not None and snap[0] != path


def _progress(m, conn, cutoff: int, today: int, ds, factor: float, totals=None, tree=None,
              path: str | None = None) -> tuple:
    """(share of today's time already done, predicted seconds left in every deck) —
    what the accuracy correction is keyed on. The collection-wide time left is
    refreshed at most once a minute. tree: the deck tree, when it was read ahead (off
    the main thread there's no asking Anki for it; a refresh without it waits)."""
    global _left
    on_main = threading.current_thread() is threading.main_thread()
    if path is None and on_main and mw.col is not None:
        path = getattr(mw.col, "path", None)
    if totals is not None:
        snap = (path, cutoff, time.time(), (totals[0].total() + totals[1].total()) * factor)
        _left = snap
    else:
        snap = _left
    own = conn is None
    if own:
        conn = _db() if on_main else estimator.connect(path)
    try:
        if _left_stale(cutoff, path=path) and (tree is not None or on_main):
            costs = estimator.card_costs(m, conn, today, cutoff, time.time(), ds)
            w, n = _tree_totals(m, tree if tree is not None else mw.col.sched.deck_due_tree(), costs, ds)
            snap = (path, cutoff, time.time(), (w.total() + n.total()) * factor)
            _left = snap
        done = estimator.done_today(conn, cutoff) * factor
    finally:
        if own:
            conn.close()
    if snap is None or snap[1] != cutoff or (path is not None and snap[0] != path):
        return 0.0, 0.0
    total_left = snap[3]
    share = done / (done + total_left) if done + total_left > 0 else 0.0
    return share, total_left


def _calibration() -> list:
    """The latest accuracy check's correction table, if it was made by this model
    code for this collection and desk-time setting (yesterday's is fine); [] otherwise."""
    cal = _calib_load()
    try:
        path, _cutoff, desk, version = str(cal.get("key", "")).rsplit("|", 3)
    except ValueError:
        return []
    if mw.col is None or path != mw.col.path or version != _acc_version() or desk != str(int(_desk())):
        return []
    return cal.get("calib") or []


def _reviews_first(did: int) -> bool:
    """Whether the deck's preset shows reviews before new cards (Display order →
    New/review order = "Show after reviews"); otherwise they finish together."""
    try:
        return int(mw.col.decks.config_dict_for_deck_id(did).get("newMix", 0)) == 1
    except Exception:
        return False


def estimate(did: int, counts, with_recent: bool = False) -> dict | None:
    """Time left in this deck + subdecks for the scheduler's (new, learn, review)
    counts: {"reviews", "new", "all"} each {mean, lo, hi, n} in seconds (lo–hi = 80%
    range), plus "counts", "reviews_first", "done" (seconds already spent in these
    decks today, counted like the estimate), and with_recent "recent" — the time
    left at your last ~50 cards' pace. None when switched off or not ready yet."""
    return estimate_run(estimate_prep(did, counts), with_recent)


def estimate_prep(did: int, counts):
    """What estimate() needs from Anki, read on the main thread; None when switched off
    or not ready. estimate_run() does the rest, on any thread."""
    m = _get_model()
    if m is None or not m.table1:
        return None
    try:
        dids = [did] + [child_id for _, child_id in mw.col.decks.children(did)]
        cutoff, today = int(mw.col.sched.day_cutoff), int(mw.col.sched.today)
        table = _calibration()
        # the collection-wide time left behind the correction is refreshed once a
        # minute, and needs the deck tree: read it here when it's (nearly) due
        path = mw.col.path
        tree = mw.col.sched.deck_due_tree() if table and _left_stale(cutoff, margin=5, path=path) else None
        return {"m": m, "path": path, "dids": dids, "cutoff": cutoff, "today": today,
                "factor": m.wall if _desk() else 1.0, "counts": tuple(counts), "top": _top_name(did),
                "table": table, "tree": tree, "reviews_first": _reviews_first(did)}
    except Exception:
        return None


def estimate_run(prep, with_recent: bool = False, raise_errors: bool = False) -> dict | None:
    """estimate() from estimate_prep()'s inputs: only the add-on's own read-only
    connection and the model, so it can run off the main thread. When raise_errors
    is True, transient failures propagate instead of returning None."""
    if prep is None:
        return None
    try:
        m, cutoff, today, factor, dids = prep["m"], prep["cutoff"], prep["today"], prep["factor"], prep["dids"]
        conn = estimator.connect(prep["path"])
        try:
            ds, recent = estimator.paces(m, conn, cutoff)
            args = (m, conn, today, cutoff, time.time(), dids, prep["counts"], prep["top"])
            est = estimator.deck_estimate(*args, ds, factor)
            est["recent"] = None
            if with_recent and recent is not None:
                r = estimator.deck_estimate(*args, [recent] * estimator.DAY_NODES, factor)
                est["recent"] = {"reviews": r["reviews"]["mean"], "all": r["all"]["mean"]}
            table = prep["table"]
            if table:
                p, left = _progress(m, conn, cutoff, today, ds, factor, tree=prep["tree"], path=prep["path"])
                c = estimator.correction_at(table, p, left)[0]
                for k in ("reviews", "new", "all"):
                    est[k] = estimator.corrected(est[k], p, left, table)
                if est["recent"]:
                    est["recent"] = {k: v * c for k, v in est["recent"].items()}
            est["done"] = estimator.done_today(conn, cutoff, dids) * factor
            est["reviews_first"] = prep["reviews_first"]
            est["counts"] = prep["counts"]
            return est
        finally:
            conn.close()
    except Exception:
        if raise_errors:
            raise
        return None


def _db():
    """For the short queries on the main thread: Anki's own connection, already open (opening
    ours costs 4 ms each time). Read-only, and its SELECTs leave Undo alone."""
    return estimator.AnkiReader(mw.col.db)


def focus() -> tuple | None:
    """(stalled cards, answers) in the current session's recent window; see
    estimator.focus. None when switched off or not ready yet."""
    m = _get_model()
    if m is None or not m.mu or mw.col is None:
        return None
    try:
        conn = _db()
        try:
            return estimator.focus(m, conn, int(mw.col.sched.day_cutoff))
        finally:
            conn.close()
    except Exception:
        return None


def drifting(f: tuple) -> bool:
    return estimator.drifting(f)


def _away_is_lookup() -> bool:
    return bool(_conf().get("focus_away_is_lookup", False))


def _reading_counts() -> bool:
    return bool(_conf().get("focus_reading_counts", False))


def _scroll_left_out() -> bool:
    return bool(_conf().get("focus_scroll_left_out", True))


def refit() -> None:
    """Drop the day's model so the next use fits it again (a setting it uses changed)."""
    global _model, _model_gen, _db_cache
    _db_cache = None
    if not _fitting:
        _model = None
        _model_gen += 1


def lock_in() -> dict | None:
    """Today's focus-score numbers (estimator.lock_stats) plus 'typical' (a recent day,
    same keys) and 'range' (your 10th/90th percentile day). None when off, not ready,
    or fewer than estimator.LOCK_MIN answers today."""
    m = _get_model()
    if m is None or not m.mu or m.lock_typical is None or mw.col is None:
        return None
    try:
        conn = _db()
        try:
            today = estimator.lock_in(m, conn, int(mw.col.sched.day_cutoff), focus_log.today_index(),
                                      _away_is_lookup(), _reading_counts())
        finally:
            conn.close()
    except Exception:
        return None
    if today is None or today["n"] < estimator.LOCK_MIN:
        return None
    return dict(today, typical=m.lock_typical, range=m.lock_range)


def block_focus(since_ms: int, until_ms: int) -> float | None:
    """The focus score (0..1) of the answers given between since_ms and until_ms (a
    pomodoro block), or None when off, not ready, or too few answers to say."""
    m = _get_model()
    if m is None or not m.mu or mw.col is None:
        return None
    try:
        conn = _db()
        try:
            rows = estimator.today_focus(m, conn, int(mw.col.sched.day_cutoff), focus_log.today_index(),
                                         _away_is_lookup(), _reading_counts())
        finally:
            conn.close()
    except Exception:
        return None
    xs = [x for rid, x, _row in rows if since_ms <= rid <= until_ms and x is not None]
    st = estimator.lock_stats(xs) if len(xs) >= 8 else None
    return st["score"] if st else None


def last_answer():
    """(revlog id, 'focus' | 'slow' | 'lookup') for today's latest answer; None when off
    or not ready. See estimator.last_answer."""
    m = _get_model()
    if m is None or not m.mu or mw.col is None:
        return None
    try:
        conn = _db()
        try:
            return estimator.last_answer(m, conn, int(mw.col.sched.day_cutoff), focus_log.today_index(),
                                         _away_is_lookup(), _reading_counts())
        finally:
            conn.close()
    except Exception:
        return None


def lock_days() -> tuple | None:
    """({'YYYY-MM-DD': (score, answers)} for past days and today, (lo, hi) range) for
    the heatmap's FOCUS view; None when off or not ready."""
    m = _get_model()
    if m is None or not m.mu or not m.lock_days or mw.col is None:
        return None
    first = datetime.date.fromtimestamp(m.cutoff - 86400)      # day -1 = today
    days = {(first + datetime.timedelta(days=d + 1)).isoformat(): v for d, v in m.lock_days.items()}
    today = lock_in()
    if today is not None:
        days[first.isoformat()] = (today["score"], today["n"])
    return days, m.lock_range


def _fmt_dur(sec: float) -> str:
    return lang.dur(sec, "&lt;", pad=True)


def _fmt_clock(sec_from_now: float) -> str:
    t = datetime.datetime.now() + datetime.timedelta(seconds=sec_from_now)
    return lang.clock(t, True)


def show_left() -> bool:
    """Show today's time as hours and minutes left rather than a finish clock."""
    return _conf().get("time_show_as") == "left"


def _fmt_range(s: dict) -> str:
    lo, hi = _fmt_dur(s["lo"]), _fmt_dur(s["hi"])
    if lo.endswith("m") and hi.endswith("m") and "h" not in lo + hi:
        return f"{lo[:-1]}&ndash;{hi}"
    return f"{lo}&ndash;{hi}"


# ──────────────────────────────────────────────────────────────
# Deck list: a Time column, and today's total under the decks
# ──────────────────────────────────────────────────────────────
# A glass capsule in the same family as the count pills (12px/600, 12px radius,
# color at 20%/50% alpha): reviews in neutral glass, the new-card time as a
# segment tinted with the "new" color.
_PILL_CSS = """<style>
.rt-time { text-align: center; white-space: nowrap; }
.rt-pill { display: inline-flex; align-items: stretch; box-sizing: border-box; height: 22px;
  border-radius: 12px; overflow: hidden; vertical-align: middle; white-space: nowrap;
  font-size: 12px; font-weight: 600; line-height: 20px; font-variant-numeric: tabular-nums;
  background: linear-gradient(135deg, rgba(255,255,255,.62), rgba(255,255,255,.34));
  border: 1px solid rgba(0,0,0,.08);
  box-shadow: inset 0 1px 0 rgba(255,255,255,.7), 0 1px 3px rgba(0,0,0,.06);
  -webkit-backdrop-filter: blur(8px); backdrop-filter: blur(8px); }
.night_mode .rt-pill, .nightMode .rt-pill, .night-mode .rt-pill {
  background: linear-gradient(135deg, rgba(255,255,255,.13), rgba(255,255,255,.05));
  border-color: rgba(255,255,255,.14);
  box-shadow: inset 0 1px 0 rgba(255,255,255,.10), 0 1px 3px rgba(0,0,0,.25); }
.rt-pill > span { padding: 0 9px; }
.rt-pill .rt-new { color: NEW; background: NEW38; }
.rt-pill > span + .rt-new { border-left: 1px solid NEW80; }
.rt-pill.rt-only-new { background: NEW38; border-color: NEW80; box-shadow: none; }
.rt-pill .rt-new:only-child { background: none; }
.rt-pill i { font-style: normal; font-weight: 500; opacity: .55; margin-left: 4px; }
.rt-pill .rt-label { font-size: 9.5px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase;
  opacity: .5; margin: 0 5px 0 0; }
.rt-dim { opacity: .15; font-weight: 400; }
.calm-t em { color: NEW; }
.rt-total { display: flex; justify-content: center; margin: 0 auto 14px; max-width: 100%; }
.rt-total > .rt-pill { max-width: 100%; }
.rt-total > .rt-pill > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.glass-deck-container .rt-total { margin: 12px auto 2px; }
.rt-total .rt-pill, .rt-ov .rt-pill { height: 26px; line-height: 24px; border-radius: 13px; font-size: 12.5px; }
.rt-total .rt-pill > span, .rt-ov .rt-pill > span { padding: 0 11px; }
.rt-ov { display: flex; justify-content: center; margin: .5em 0 .9em; }
.rt-ov-cell .rt-ov { margin: 2px 0 0; }
.rt-ov-cell { padding-top: 0 !important; }
/* A phone or slim window: no room for the Time column, so each deck's time sits under its name */
.rt-inline { display: none; }
@media (max-width: 600px) {
  .rt-time, .rt-th { display: none !important; }
  .rt-inline { display: block; margin: 1px 0 0 1.1em; font-size: 11px; font-weight: 600; line-height: 1.3;
    white-space: nowrap; font-variant-numeric: tabular-nums; }
  .rt-inline > span { opacity: .55; }
  .rt-inline .rt-new { color: NEW; opacity: .9; margin-left: 4px; }
}
</style>"""


def _pill_css() -> str:
    return _PILL_CSS.replace("NEW", _new_color())


def _time_title(work: dict, new: dict) -> str:
    parts = []
    if work["n"]:
        parts.append(tx("Reviews {time}", time=_fmt_range(work)))
    if new["n"]:
        parts.append(txn(new["n"], "{n} new cards {time}", "{n} new cards {time}", time=_fmt_range(new)))
    return " · ".join(parts).replace("&ndash;", "–").replace("&lt;", "<")


def _time_pill(segments: list, only_new: bool = False) -> str:
    cls = "rt-pill rt-only-new" if only_new else "rt-pill"
    return f'<span class="{cls}">' + "".join(segments) + "</span>"


def _time_inline(work: dict, new: dict) -> str:
    """The same time as a little line under the deck's name, shown instead of the column on
    narrow screens."""
    if not work["n"] and not new["n"]:
        return ""
    bits = ([f"<span>{_fmt_dur(work['mean'])}</span>"] if work["n"] else []) + \
        ([f'<span class="rt-new">+{_fmt_dur(new["mean"])}</span>'] if new["n"] else [])
    return f'<span class="rt-inline" title="{_time_title(work, new)}">{"".join(bits)}</span>'


def _time_beside(work: dict, new: dict) -> str:
    """Aether layout: the time as quiet text at the right of the deck's name."""
    if not work["n"] and not new["n"]:
        return ""
    text = (_fmt_dur(work["mean"]) if work["n"] else "") + \
        (f'<em>+{_fmt_dur(new["mean"])}</em>' if new["n"] else "")
    return f'<span class="calm-t" title="{_time_title(work, new)}">{text}</span>'


def _time_cell(work: dict, new: dict) -> str:
    if not work["n"] and not new["n"]:
        return '<td class="rt-time"><span class="rt-dim">&ndash;</span></td>'
    segs = []
    if work["n"]:
        segs.append(f"<span>{_fmt_dur(work['mean'])}</span>")
    if new["n"]:
        segs.append(f'<span class="rt-new">+{_fmt_dur(new["mean"])}</span>')
    pill = _time_pill(segs, only_new=not work["n"])
    return f'<td class="rt-time" title="{_time_title(work, new)}">{pill}</td>'


# The Today pill's time rolls from the old value to the new one when you come back and it
# moved by ROLL_MIN minutes or more since the last deck list you saw. deck_browser notes what
# it shows; finish_roll(), called only for the final deck list (not the dimmed one drawn
# first), commits it and returns the script, so a redraw never replays it.
ROLL_MIN = 5
_last_when = None       # (mode, minutes, text) at the last final deck list
_seen_when = None       # the same for the deck list being drawn
last_today = None       # seconds today's cards would take, from the last deck list (Aether layout's top line)
_FINISH_ROLL = """<script>(function(){
  var FROM = %s, TO = %s;
  function wrap() {
    var el = document.querySelector('#rt-today .rt-when');
    if (!el || el.dataset.roll || (window.hmStill && window.hmStill())) return;
    // the window is one line of the pill tall (its line height, not just the text's), so the
    // numbers sit where the text does; once rolled, the plain text goes back
    var h = parseFloat(getComputedStyle(el).lineHeight) || el.offsetHeight;
    if (!h) return;
    el.dataset.roll = '1';
    el.innerHTML = '<span style="display:inline-block;vertical-align:top;overflow:hidden;height:' + h +
      'px;line-height:' + h + 'px"><span style="display:block;text-align:center">' + FROM + '<br>' + TO + '</span></span>';
    var inner = el.firstChild.firstChild;
    function play() {
      var t0 = null;
      function step(now) {
        if (t0 === null) t0 = now;
        var p = Math.min(1, (now - t0) / 550), e = 1 - Math.pow(1 - p, 3);
        inner.style.transform = 'translateY(' + (-h * e) + 'px)';
        if (p < 1) requestAnimationFrame(step);
        else el.innerHTML = TO;
      }
      setTimeout(function () { requestAnimationFrame(step); }, 250);
    }
    // In the reminders carousel it rolls when its side first comes round
    function shown() { var s = el.closest('.hm-car-s'); return !s || s.className === 'hm-car-s'; }
    (window.hmWhenShown || function (f) { f(); })(function () {
      if (shown()) return play();
      var mo = new MutationObserver(function () { if (shown()) { mo.disconnect(); setTimeout(play, 300); } });
      mo.observe(el.closest('.hm-car-s'), { attributes: true, attributeFilter: ['class'] });
    });
  }
  (window.hmAfterGlass = window.hmAfterGlass || []).push(wrap);
})();</script>"""


def finish_roll() -> str:
    """For the final deck list: the script that rolls the Today pill's time, if it moved
    enough since the last one, and remember what this one shows."""
    global _last_when
    last, _last_when = _last_when, _seen_when
    if not (last and _seen_when and last[0] == _seen_when[0] and last[2] != _seen_when[2]
            and abs(last[1] - _seen_when[1]) >= ROLL_MIN):
        return ""
    import html as _h
    return _FINISH_ROLL % (json.dumps(_h.escape(last[2])), json.dumps(_h.escape(_seen_when[2])))


_db_cache = None        # (key, payload, col_stamp) for deck_browser redraws
_ROW_ID_RE = re.compile(r"<tr class='deck[^']*' id='(\d+)'")


def _tree_sig(node) -> tuple:
    """Compact signature of every deck's scheduler counts and top-level hierarchy."""
    out = []

    def walk(n):
        for ch in n.children:
            out.append((ch.deck_id, ch.level, ch.name if ch.level == 1 else "",
                        ch.review_count, ch.learn_count, ch.new_count))
            if ch.children:
                walk(ch)

    walk(node)
    return tuple(out)


def deck_browser(browser, content, done: bool = False) -> str:
    """Adds the Time column to the deck list (if on) and returns today's total pill
    (with its CSS) for the heatmap to place above itself; "" when off or not ready.
    done: nothing left to study today, after studying some; the pill says so."""
    global _seen_when, last_today, _db_cache
    _seen_when = None
    last_today = None
    _sync_menu()
    cfg = _conf()
    if not cfg.get("time_estimate_enabled") or not (cfg.get("time_deck_column") or cfg.get("time_today_pill")):
        return ""
    m = _get_model()
    tree = getattr(getattr(browser, "_render_data", None), "tree", None)
    if m is None or not m.table1 or tree is None:
        return ""
    calm = cfg.get("home_layout") in ("aether", "calm") and cfg.get("modern_deck_theme", True)
    want_col = bool(cfg.get("time_deck_column"))
    try:
        cutoff, today = int(mw.col.sched.day_cutoff), int(mw.col.sched.today)
        desk = _desk()
        cal_key = str(_calib_load().get("key", ""))
        rev_max = mw.col.db.scalar("SELECT MAX(id) FROM revlog")
        col_stamp = _db_col_stamp()
        cache_key = (mw.col.path, _model_gen, cutoff, today, desk, _tree_sig(tree), rev_max, cal_key, lang.code, col_stamp)
        if _db_cache is not None and _db_cache[0] == cache_key:
            payload = _db_cache[1]
        else:
            factor = m.wall if desk else 1.0
            conn = _db()
            try:
                ds = estimator.pace(m, conn, cutoff)
                costs = estimator.card_costs(m, conn, today, cutoff, time.time(), ds)
            finally:
                conn.close()

            raw, shown = {}, (estimator.Cost(), estimator.Cost())

            def visit(node, work, new):
                # A deck is done once its green reviews are; red learning cards alone don't count.
                if not node.review_count:
                    work = estimator.Cost()
                raw[node.deck_id] = (work, new)
                if node.level == 1:
                    shown[0].add(work)
                    shown[1].add(new)

            total_work, total_new = _tree_totals(m, tree, costs, ds, visit)
            table = _calibration()
            p, left = _progress(m, None, cutoff, today, ds, factor, (total_work, total_new))
            fix = lambda c: estimator.corrected(estimator.summarize(c, factor), p, left, table)
            w, n = fix(shown[0]), fix(shown[1])
            tot_today = ((w["mean"] if w["n"] else 0) + (n["mean"] if n["n"] else 0)) or None
            payload = {
                "raw": raw, "factor": factor, "p": p, "left": left, "table": table,
                "fixed": {}, "cells": {}, "inline": {}, "beside": {},
                "w": w, "n": n, "last_today": tot_today,
            }
            _db_cache = (cache_key, payload, col_stamp)
        w, n, last_today = payload["w"], payload["n"], payload["last_today"]
        cells, inline, beside = payload["cells"], payload["inline"], payload["beside"]
        if want_col:
            raw, fixed = payload["raw"], payload["fixed"]
            factor, p, left, table = payload["factor"], payload["p"], payload["left"], payload["table"]
            for s_did in _ROW_ID_RE.findall(content.tree or ""):
                did = int(s_did)
                if did not in raw:
                    continue
                pair = fixed.get(did)
                if pair is None:
                    rw, rn = raw[did]
                    pair = (
                        estimator.corrected(estimator.summarize(rw, factor), p, left, table),
                        estimator.corrected(estimator.summarize(rn, factor), p, left, table),
                    )
                    fixed[did] = pair
                if did not in inline:
                    inline[did] = _time_inline(pair[0], pair[1])
                if calm:
                    if did not in beside:
                        beside[did] = _time_beside(pair[0], pair[1])
                else:
                    if did not in cells:
                        cells[did] = _time_cell(pair[0], pair[1])
    except Exception:
        return ""

    if want_col and calm:
        # Aether layout: no column; the time sits at the right of the deck's name (shown on hover
        # and for the current deck), with the narrow-screen line under it
        def add_beside(mo):
            did = int(mo.group(2))
            row = mo.group(1)
            if beside.get(did):
                row = row.replace("</td>", beside[did] + inline.get(did, "") + "</td>", 1)
            return row + mo.group(3)

        content.tree = re.sub(r"(<tr class='deck[^']*' id='(\d+)'.*?)(<td align=center class=opts>)",
                              add_beside, content.tree, flags=re.S)
    elif want_col:
        html = content.tree.replace(
            "<th class=optscol></th>", "<th class='count rt-th'>" + tx("Time") + "</th><th class=optscol></th>", 1)

        def add_cell(mo):
            did = int(mo.group(2))
            cell = cells.get(did)
            row = mo.group(1)
            if inline.get(did):     # the narrow-screen label, at the end of the name cell
                row = row.replace("</td>", inline[did] + "</td>", 1)
            return row + (cell or "<td></td>") + mo.group(3)

        # Each deck row ends with its options cell; the Time cell goes just before it.
        content.tree = re.sub(r"(<tr class='deck[^']*' id='(\d+)'.*?)(<td align=center class=opts>)",
                              add_cell, html, flags=re.S)

    out = _pill_css()
    # Into the deck list's glass box (built by the heatmap's script) when there is one,
    # under the decks; otherwise it stays here, above the heatmap.
    # (run by the heatmap right after it builds that box, so the page first shows it in place;
    # the timer is for a page without the heatmap)
    move = ("<script>(function(){var n=0;function move(){"
            "var p=document.getElementById('rt-today'),b=document.querySelector('.glass-deck-container');"
            "if(!p)return;if(b){if(p.parentNode!==b)b.appendChild(p);return;}if(++n<60)setTimeout(move,50);}"
            "(window.hmAfterGlass=window.hmAfterGlass||[]).push(move);setTimeout(move,0);})();</script>")
    if not cfg.get("modern_deck_theme", True):     # a reminder, so only with the modern deck theme
        pill = False
    elif cfg.get("home_layout") in ("aether", "calm"):       # Aether's top line already gives the time
        pill = False
    else:
        pill = cfg.get("time_today_pill")
    if pill and done:
        out += (f'<div class="rt-total" id="rt-today" title="{tx("Nothing left to study today")}">'
                + _time_pill([f'<span><span class=rt-label>{tx("Today")}</span>{tx("Done")}</span>']) + "</div>" + move)
    elif pill and (w["n"] or n["n"]):
        segs = []
        left = show_left()
        if w["n"]:
            # When today's reviews would be done if you started now, or how long they'd take.
            text = _fmt_dur(w['mean']) if left else _fmt_clock(w['mean'])
            _seen_when = ("left" if left else "finish",
                          w['mean'] / 60 if left else (time.time() + w['mean']) / 60, text)
            text = f'<span class="rt-when">{text}</span>'
            when = tx("~{time} left", time=text) if left else tx("Finish ~{time}", time=text)
            segs.append(f'<span><span class="rt-label">{tx("Today")}</span>{when}</span>')
        if n["n"]:
            label = "" if w["n"] else f'<span class="rt-label">{tx("Today")}</span>'
            segs.append(f'<span class="rt-new">{label}{tx("+{time} new", time=_fmt_dur(n["mean"]))}</span>')
        other = tx("finish ~{time}", time=_fmt_clock(w["mean"])) if left else tx("~{time} of reviews", time=_fmt_dur(w["mean"]))
        title = _time_title(w, n) + (f" · {other}" if w["n"] else "")
        out += (f'<div class="rt-total" id="rt-today" title="{title}">'
                f'{_time_pill(segs, only_new=not w["n"])}</div>' + move)
    return out


# ──────────────────────────────────────────────────────────────
# Deck overview: one line under the counts
# ──────────────────────────────────────────────────────────────
_ov_gen = 0
_ov_cache = {}   # (path, did, counts, cutoff, desk, model_tok, cal_key) -> (ts, est)
_OV_TTL = 60.0
_OV_CACHE_MAX = 128
_ov_pending = None   # (gen, col_ref, path, did, pill)
_ov_model_seen = None
_ov_model_seq = 0
_ov_hooks_ready = False

_OV_SLOT_JS = r"""(function (gen, html) {
  var el = document.getElementById('rt-ov-slot');
  if (!el) return;
  var g = el.dataset.gen;
  if (g && Number(g) !== gen) return;
  var row = document.getElementById('rt-ov-row');
  if (html) {
    el.innerHTML = html;
    if (row) { row.style.visibility = ''; row.style.display = ''; }
    else { el.style.visibility = ''; el.style.display = ''; }
  } else {
    el.innerHTML = '';
    if (row) { row.style.visibility = ''; row.style.display = 'none'; }
    else { el.style.visibility = ''; el.style.display = 'none'; }
  }
})(%d, %s);"""


def _ov_model_token():
    global _ov_model_seen, _ov_model_seq
    mg = globals().get("_model_gen")
    if mg is not None:
        return mg
    _ov_ensure_hooks()
    m = _model
    if m is not _ov_model_seen:
        _ov_model_seen = m
        _ov_model_seq += 1
    return _ov_model_seq


def _ov_cal_key() -> tuple:
    src = globals().get("_calib") or globals().get("_acc")
    if not isinstance(src, dict):
        return ("", False)
    res = src.get("result")
    has_cal = bool(src.get("calib") or (isinstance(res, dict) and res.get("calib")))
    return (str(src.get("key", "")), has_cal)


def _ov_cancel() -> None:
    global _ov_gen, _ov_pending
    _ov_gen += 1
    _ov_pending = None


def _ov_clear(*_args, **_kwargs) -> None:
    global _ov_model_seen
    _ov_cancel()
    _ov_cache.clear()
    _ov_model_seen = None


def _ov_on_state(new_state, old_state) -> None:
    if old_state == "overview" and new_state != "overview":
        _ov_cancel()


def _ov_on_op(changes, _handler) -> None:
    if changes is None or any(getattr(changes, k, False) for k in (
        "card", "deck", "deck_config", "study_queues", "notetype", "importer"
    )):
        _ov_cache.clear()


def _ov_inject_on_load(web) -> None:
    p = _ov_pending
    if p is None or web is not getattr(mw, "web", None) or mw.state != "overview":
        return
    gen, col_ref, path, did, pill = p
    if gen != _ov_gen or mw.col is None or mw.col is not col_ref or getattr(mw.col, "path", None) != path:
        return
    if _current_deck_id() != did:
        return
    _ov_inject(gen, pill)


def _ov_ensure_hooks() -> None:
    global _ov_hooks_ready
    if _ov_hooks_ready:
        return
    for name, fn in (
        ("webview_did_inject_style_into_page", _ov_inject_on_load),
        ("state_will_change", _ov_on_state),
        ("operation_did_execute", _ov_on_op),
        ("sync_did_finish", _ov_clear),
        ("profile_will_close", _ov_clear),
        ("profile_did_open", _ov_clear),
    ):
        hook = getattr(gui_hooks, name, None)
        if hook is None:
            continue
        try:
            hook.remove(fn)
        except Exception:
            pass
        hook.append(fn)
    _ov_hooks_ready = True


def _ov_pill_html(est) -> str:
    if not est:
        return ""
    rv, nw = est["reviews"], est["new"]
    if not est["counts"][2]:
        rv = dict(rv, n=0)      # green reviews done: red learning cards alone don't count
    segs = []
    if rv["n"]:
        segs.append(f'<span>{tx("Reviews ~{time}", time=_fmt_dur(rv["mean"]))}</span>')
    if nw["n"]:
        segs.append(f'<span class="rt-new">{tx("{n} new ~{time}", n=nw["n"], time=_fmt_dur(nw["mean"]))}</span>')
    if not segs:
        return ""
    # Spans only: the overview's numeric <b> tags get restyled into count pills.
    # The likely range is in the tooltip.
    return (f'<div class="rt-ov" title="{_time_title(rv, nw)}">'
            f'{_time_pill(segs, only_new=not rv["n"])}</div>')


def _ov_inject(gen: int, pill: str) -> None:
    web = getattr(mw, "web", None)
    if web is None:
        return
    try:
        web.eval(_OV_SLOT_JS % (int(gen), json.dumps(pill)))
    except Exception:
        pass


def overview(overview_, content) -> None:
    global _ov_pending
    _ov_ensure_hooks()
    _ov_cancel()
    cfg = _conf()
    if not cfg.get("time_estimate_enabled") or not cfg.get("time_overview"):
        return
    if mw.col is None:
        return
    gen = _ov_gen
    col_ref = mw.col
    path = getattr(col_ref, "path", None)
    did = _current_deck_id()
    try:
        counts = tuple(int(x) for x in mw.col.sched.counts())
        cutoff = int(mw.col.sched.day_cutoff)
    except Exception:
        return
    if not counts[0] and not counts[2]:
        return      # learning cards alone never render an overview pill
    key = (path, did, counts, cutoff, bool(cfg.get("time_desk_time", True)), _ov_model_token(), _ov_cal_key())
    cached = _ov_cache.get(key)
    fresh = cached is not None and (time.monotonic() - cached[0]) < _OV_TTL
    pill = _ov_pill_html(cached[1]) if cached is not None else ""
    waiting = False
    if not fresh:
        try:
            prep = estimate_prep(did, counts)
        except Exception:
            prep = None
        if prep is None and cached is None:
            return
        if prep is not None:
            # estimate_prep() may lazily load _acc/_calib on the first visit after startup.
            key = (path, did, counts, cutoff, bool(cfg.get("time_desk_time", True)), _ov_model_token(), _ov_cal_key())
            had_cached = cached is not None

            def work():
                return estimate_run(prep, raise_errors=True)

            def done(fut) -> None:
                global _ov_pending
                if gen != _ov_gen:
                    try:
                        fut.exception()
                    except Exception:
                        pass
                    return
                ok = True
                try:
                    est = fut.result()
                except Exception:
                    if had_cached:
                        return      # transient failure: keep stale pill and don't poison cache
                    est = None
                    ok = False
                if mw.col is None or mw.col is not col_ref or getattr(mw.col, "path", None) != path:
                    return
                if ok:
                    if len(_ov_cache) >= _OV_CACHE_MAX:
                        _ov_cache.clear()
                    _ov_cache[key] = (time.monotonic(), est)
                if mw.state != "overview" or _current_deck_id() != did:
                    return
                new_pill = _ov_pill_html(est)
                if had_cached and new_pill == pill:
                    return
                _ov_pending = (gen, col_ref, path, did, new_pill)
                _ov_inject(gen, new_pill)

            try:
                _background(work, done)
                waiting = not had_cached
            except Exception:
                if not had_cached:
                    return
    # Inside the counts + Study Now box, as a last row under both.
    end = "</td></tr></table>"
    table = content.table or ""
    if pill:
        slot_html = pill
        slot_style = ""
    elif waiting:
        # Reserve the pill row's height so PR 1's crossfade does not jump on arrival.
        slot_html = '<div class="rt-ov"><span class="rt-pill">&nbsp;</span></div>'
        slot_style = ' style="visibility:hidden"'
    else:
        slot_html = ""
        slot_style = ' style="display:none"'
    i = table.find(end)
    if i >= 0:
        i += len("</td></tr>")
        slot = f'<div id="rt-ov-slot" data-gen="{gen}">{slot_html}</div>'
        content.table = (table[:i]
                         + f'<tr id="rt-ov-row"{slot_style}><td colspan=2 align=center class="rt-ov-cell">{slot}</td></tr>'
                         + table[i:] + _pill_css())
    else:
        slot = f'<div id="rt-ov-slot" data-gen="{gen}"{slot_style}>{slot_html}</div>'
        content.table = table + _pill_css() + slot


# ──────────────────────────────────────────────────────────────
# Accuracy window (Tools menu): a backtest of the estimate on your recent days,
# redone in the background once per Anki day and kept in user_files.
# ──────────────────────────────────────────────────────────────
_ACC_FILE = os.path.join(_dir, "user_files", "time_accuracy.json")
_CALIB_FILE = os.path.join(_dir, "user_files", "time_calib.json")
# Results are only reused while the model code is unchanged.
_acc_ver = None
_acc = None             # {"key": ..., "result": ...} from the last run
_calib = None           # {"key": ..., "calib": [...]} tiny summary for startup
_acc_running = False
_acc_dialog = None
_menu_action = None


def _acc_version() -> str:
    global _acc_ver
    if _acc_ver is None:
        h = hashlib.sha1()
        for p in (estimator.__file__, os.path.join(_dir, "accuracy.py")):
            with open(p, "rb") as f:
                h.update(f.read())
        _acc_ver = h.hexdigest()[:10]
    return _acc_ver


def _acc_key() -> str | None:
    try:
        return f"{mw.col.path}|{int(mw.col.sched.day_cutoff)}|{int(_desk())}|{_acc_version()}"
    except Exception:
        return None


def _acc_stat():
    try:
        st = os.stat(_ACC_FILE)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def _calib_save(key: str, calib: list, st=None) -> None:
    global _calib
    if st is None:
        st = _acc_stat()
    data = {"key": key, "calib": calib or []}
    if st is not None:
        data["acc_mtime_ns"], data["acc_size"] = st
    _calib = data
    try:
        os.makedirs(os.path.dirname(_CALIB_FILE), exist_ok=True)
        tmp = _CALIB_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, _CALIB_FILE)
    except Exception:
        pass


def _calib_load() -> dict:
    """Read the tiny calibration summary without parsing the full time_accuracy.json,
    falling back (and backfilling) when missing, corrupt, or stale relative to it."""
    global _calib
    if _calib is not None:
        return _calib
    if _acc is not None:
        _calib = {"key": str(_acc.get("key", "")), "calib": (_acc.get("result") or {}).get("calib") or []}
        return _calib
    st = _acc_stat()
    if st is not None:
        try:
            with open(_CALIB_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if (isinstance(data, dict) and "key" in data and isinstance(data.get("calib"), list)
                    and data.get("acc_mtime_ns") == st[0] and data.get("acc_size") == st[1]):
                _calib = data
                return _calib
        except Exception:
            pass
    acc = _acc_load()
    key = str(acc.get("key", ""))
    calib = (acc.get("result") or {}).get("calib") or []
    if key and st is not None:
        _calib_save(key, calib, st)
    else:
        _calib = {"key": key, "calib": calib}
    return _calib


def _acc_load() -> dict:
    global _acc
    if _acc is None:
        try:
            with open(_ACC_FILE, encoding="utf-8") as f:
                _acc = json.load(f)
        except Exception:
            _acc = {}
    return _acc


def _run_accuracy() -> None:
    """Start today's check in the background, unless it's done, running, or off.
    It holds while you review, so it never competes with the reviewer."""
    global _acc_running
    if not enabled():
        return
    key = _acc_key()
    if key is None or _acc_running or _calib_load().get("key") == key:
        return
    _acc_running = True
    path, cutoff, desk = mw.col.path, int(mw.col.sched.day_cutoff), _desk()

    def done(fut) -> None:
        global _acc, _calib, _acc_running, _db_cache
        _acc_running = False
        _db_cache = None
        try:
            res = fut.result()
            _acc = {"key": key, "result": res}
        except Exception:
            _acc = {"key": key, "result": None, "error": True}
            _calib = None
        else:
            wrote = False
            try:
                os.makedirs(os.path.dirname(_ACC_FILE), exist_ok=True)
                tmp = _ACC_FILE + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(_acc, f)
                os.replace(tmp, _ACC_FILE)
                wrote = True
            except Exception:
                _calib = None
            if wrote:
                _calib_save(key, (res or {}).get("calib") or [])
        _render_accuracy()

    # Days scored by the last run (same model code and desk setting) are reused.
    prev = _acc_load()
    same = str(prev.get("key", "")).rsplit("|", 3)
    mine = key.rsplit("|", 3)
    cache = None
    if len(same) == 4 and same[0] == mine[0] and same[2:] == mine[2:]:
        cache = (prev.get("result") or {}).get("day_cache")
    from . import accuracy
    _background(lambda: accuracy.run(path, cutoff, desk, pause=lambda: mw.state == "review", cache=cache), done)


def _alive(d) -> bool:
    try:
        d.isVisible()
        return True
    except (RuntimeError, AttributeError):     # closed with the window it opened from
        return False


def _render_accuracy() -> None:
    d = _acc_dialog
    if d is None or mw.col is None or not _alive(d):
        return
    acc = _acc_load()
    mine = str(acc.get("key", "")).startswith(f"{mw.col.path}|")
    res = acc.get("result") if mine else None
    if _acc_running:
        status = tx("updating…") if res else tx("Working it out — about a minute.")
    elif mine and acc.get("error"):
        status = tx("Couldn't run the check.")
    else:
        status = ""
    try:
        from . import accuracy
        html = accuracy.page(res, _is_night(), _new_color(), status, _backdrop(), _glass_opacity())
    except Exception as e:      # show what went wrong rather than a blank window
        import html as _h, traceback
        html = (f"<body style='font:13px -apple-system,sans-serif;padding:20px;color:#999;background:"
                f"{'#1f1f1f' if _is_night() else '#fff'}'>The accuracy page couldn't be drawn: "
                f"{_h.escape(str(e))}<pre style='font-size:11px'>{_h.escape(traceback.format_exc())}</pre></body>")
    html = lowpower.into(html)
    if AnkiWebView is not None:
        d.web.setHtml(html)
    else:
        d.web.setHtml(html, QUrl.fromLocalFile(_dir + os.sep))


def _backdrop() -> dict | None:
    """The photo behind the main screen, so the window sits on the same background:
    the heatmap's own background photo, else the one the Custom Background add-on
    picked for this session. None when there's neither."""
    try:
        from . import background
        own = background.backdrop()
    except Exception:
        own = None
    if own:
        if AnkiWebView is None:
            own["url"] = QUrl.fromLocalFile(own["path"]).toString()
        return own
    for name, mod in list(sys.modules.items()):
        img = getattr(mod, "imgname", None)
        if not (name.endswith(".adjust_css") and img and hasattr(mod, "add_bg_img")):
            continue
        pkg = name.split(".")[0]
        try:
            path = os.path.join(mw.addonManager.addonsFolder(pkg), "user_files", "background", img)
            conf = mw.addonManager.getConfig(pkg) or {}
            opacity = float(conf.get("background opacity main", 1))
        except Exception:
            continue
        if os.path.exists(path):
            # Custom Background exports its user_files, so Anki's media server serves the photo.
            url = (f"/_addons/{quote(pkg)}/user_files/background/{quote(img)}" if AnkiWebView is not None
                   else QUrl.fromLocalFile(path).toString())
            return {"url": url, "opacity": opacity,
                    "size": conf.get("background-size", "cover"),
                    "position": conf.get("background-position", "center")}
    return None


def show_accuracy(parent=None) -> None:
    """Open the accuracy window: its own window over the main one, whoever asks.
    Never open it from inside a modal dialog's exec(): on macOS a web view created
    there ends that dialog's event loop but leaves it registered as modal, and then
    no window in Anki takes clicks. (`parent` is accepted for older callers.)"""
    global _acc_dialog
    if mw.col is None:
        return
    if _acc_dialog is None or not _alive(_acc_dialog):
        _acc_dialog = _new_accuracy_dialog(mw)
    _run_accuracy()
    _render_accuracy()
    _acc_dialog.show()
    _acc_dialog.raise_()
    _acc_dialog.activateWindow()


def _new_accuracy_dialog(parent) -> QDialog:
    d = QDialog(parent)
    d.setWindowTitle(tx("Time Estimate Accuracy"))
    # Match the page's base color so there's no white flash while it loads.
    d.setStyleSheet(f"QDialog {{ background: {'#1f1f1f' if _is_night() else '#ffffff'}; }}")
    d.resize(780, 520)
    lay = QVBoxLayout(d)
    lay.setContentsMargins(0, 0, 0, 0)
    d.web = AnkiWebView(d, title="time estimate accuracy") if AnkiWebView else QWebEngineView(d)
    lay.addWidget(d.web)
    return d


def _add_menu() -> None:
    global _menu_action
    try:
        _menu_action = QAction(tx("Time Estimate Accuracy"), mw)
        qconnect(_menu_action.triggered, lambda: show_accuracy())
        mw.form.menuTools.addAction(_menu_action)
        _menu_action.setVisible(False)
    except Exception:
        _menu_action = None


def _sync_menu() -> None:
    if _menu_action is not None:
        _menu_action.setVisible(enabled())


def _on_profile_open() -> None:
    _migrate()
    _sync_menu()
    _get_model()


def _on_profile_close() -> None:
    global _model, _model_gen, _acc_dialog, _left, _acc, _calib, _db_cache
    _model = _left = _acc = _calib = _db_cache = None
    _model_gen += 1
    if _acc_dialog is not None and _alive(_acc_dialog):
        _acc_dialog.close()
    _acc_dialog = None


# ──────────────────────────────────────────────────────────────
# Settings preview
# ──────────────────────────────────────────────────────────────
_RING_D = 'd="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831" stroke-width="4"'


def _preview_ring(parts) -> str:
    """The deck list's ratio ring: (count, color) segments, done first."""
    total = sum(n for n, _c in parts)
    segs, off = [], 0.0
    for n, c in parts:
        if n and total:
            pct = 100 * n / total
            segs.append(f'<path class="rseg" stroke="{c}" stroke-dasharray="{pct:.1f}, 100" '
                        f'stroke-dashoffset="-{off:.1f}" {_RING_D}/>')
            off += pct
    return f'<svg class="ring" viewBox="0 0 36 36"><path class="rbg" {_RING_D}/>{"".join(segs)}</svg>'


def preview_page(column: bool, today_pill: bool, overview_line: bool, show_left_: bool, night: bool,
                 counts_colors: tuple, photo: tuple | None = None, glass: tuple = (True, 0.4),
                 focus: str = "") -> str:
    """Where Time Left shows up, drawn with sample numbers the way the home screen draws it:
    the deck list (Time column, today's pill), a deck's overview, and focus (focus: the Live
    stats focus section's HTML). counts_colors: the theme's (new, learn, due); photo: (path
    relative to the add-on folder, strength) of the home screen's photo; glass: (on, opacity)."""
    w = {"n": 120, "mean": 2900, "lo": 2400, "hi": 3500}
    n = {"n": 20, "mean": 820, "lo": 600, "hi": 1100}
    new_c, learn_c, due_c = counts_colors
    done_c = "#2ecc71"

    def badge(v, kind):
        return f'<span class="b {kind if v else "dim"}">{v}</span>'

    rows = [("AnKing Step Deck", 20, 4, 120, w, n, 60),
            ("Cardio", 6, 1, 38, dict(w, mean=950), dict(n, mean=240), 10),
            ("Renal", 0, 0, 0, dict(w, n=0), dict(n, n=0), 0)]
    trs = "".join(
        f'<tr><td class="dk"><span class="ex">+</span>{name}</td><td>{badge(a, "new")}</td>'
        f'<td>{badge(b, "lrn")}</td><td>{badge(c, "due")}</td>{_time_cell(ww, nn) if column else ""}'
        f'<td>{_preview_ring(((done, done_c), (a, new_c), (b, learn_c), (c, due_c)))}</td></tr>'
        for name, a, b, c, ww, nn, done in rows)
    head = (f'<tr><th class="l">{tx("Deck")}</th><th>{tx("New")}</th><th>{tx("Learn")}</th><th>{tx("Due")}</th>'
            + (f'<th>{tx("Time")}</th>' if column else "") + f'<th>{tx("Ratio")}</th></tr>')
    today = ""
    if today_pill:
        when = tx("~{time} left", time=_fmt_dur(w["mean"])) if show_left_ else tx("Finish ~{time}", time=_fmt_clock(w["mean"]))
        today = '<div class="rt-total">' + _time_pill([
            f'<span><span class="rt-label">{tx("Today")}</span>{when}</span>',
            f'<span class="rt-new">{tx("+{time} new", time=_fmt_dur(n["mean"]))}</span>']) + "</div>"
    decks = f'<div class="lbl">{tx("Deck list")}</div><div class="glass"><table class="dl">{head}{trs}</table>{today}</div>'

    ov_pill = ""
    if overview_line:
        ov_pill = ('<tr><td colspan=2 class="ovp"><div class="rt-ov">' + _time_pill([
            f'<span>{tx("Reviews ~{time}", time=_fmt_dur(w["mean"]))}</span>',
            f'<span class="rt-new">{tx("{n} new ~{time}", n=n["n"], time=_fmt_dur(n["mean"]))}</span>']) + "</div></td></tr>")
    overview = (f'<div class="lbl">{tx("Deck overview")}</div><div class="ovname">AnKing Step Deck</div>'
                '<div class="glass ovg"><table class="ovt"><tr><td><table class="cnt">'
                f'<tr><td>{tx("New:")}</td><td><span class="op new">20</span></td></tr>'
                f'<tr><td>{tx("Learning:")}</td><td><span class="op lrn">4</span></td></tr>'
                f'<tr><td>{tx("To Review:")}</td><td><span class="op due">120</span></td></tr></table></td>'
                f'<td class="st"><span class="study">{tx("Study Now")}</span></td></tr>{ov_pill}</table></div>')
    lower = f"<div>{overview}</div>"
    if focus:
        lower += (f'<div><div class="lbl">{tx("Focus score")}</div><div class="lspanel{"" if night else " light"}">'
                  f'<div class="sec">{focus}</div></div></div>')

    on, op = glass[:2]          # then the blur in px (left out: the saved setting)
    if photo and photo[0]:
        if on:
            panel = (f"background:linear-gradient(135deg,rgba(30,30,30,{op}) 0%,rgba(10,10,10,{max(0, op - .2)}) 100%);"
                     "border:1px solid rgba(255,255,255,.08);box-shadow:0 8px 32px rgba(0,0,0,.4);" if night else
                     f"background:linear-gradient(135deg,rgba(255,255,255,{op}) 0%,rgba(255,255,255,{max(0, op - .2)}) 100%);"
                     "border:1px solid rgba(255,255,255,.18);box-shadow:0 8px 32px rgba(0,0,0,.1);")
            panel += lowpower.blur_css(glass[2] if len(glass) > 2 else None)
        else:
            panel = (f"background:rgba(30,30,30,{op});border:1px solid rgba(255,255,255,.1);" if night else
                     f"background:rgba(255,255,255,{op});border:1px solid rgba(0,0,0,.08);")
        back = (f'body::before{{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;'
                f'background:url("{photo[0]}") center/cover no-repeat;opacity:{float(photo[1]):.3f}}}'
                ".lbl,.ovname{color:#fff;text-shadow:0 1px 3px rgba(0,0,0,.55)}")
    else:
        panel = ("background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.09);"
                 "box-shadow:0 2px 6px rgba(0,0,0,.2);" if night else
                 "background:#fff;border:1px solid rgba(0,0,0,.08);box-shadow:0 2px 6px rgba(0,0,0,.05);")
        back = ""
    bg, fg, sub = ("#2c2c2c", "#ececee", "#9a9ea6") if night else ("#f5f5f5", "#222222", "#7b808a")
    btn = ("border:1px solid rgba(255,255,255,.15);background:rgba(255,255,255,.07)" if night
           else "border:1px solid #c8c8cc;background:#fff")
    css = (
        f"html{{background:{bg}}}html,body{{margin:0;color:{fg};font:13px -apple-system,BlinkMacSystemFont,"
        "'Segoe UI',Roboto,sans-serif;overflow-x:hidden}"
        ".wrap{padding:8px 14px 8px;display:flex;flex-direction:column;gap:4px}"
        f".lbl{{font-size:10.5px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:{sub};margin:2px 2px 3px}}"
        f".glass{{{panel}border-radius:16px;padding:10px 12px}}"
        "table.dl{border-collapse:separate;border-spacing:0 1px;width:100%}"
        ".dl th{font-size:9.5px;font-weight:700;letter-spacing:1px;text-transform:uppercase;opacity:.5;"
        "padding:0 5px 7px;border-bottom:1px solid rgba(140,140,140,.15);text-align:center}"
        ".dl th.l{text-align:left;padding-left:8px}.dl td{padding:4px 5px;text-align:center}"
        ".dl td.dk{text-align:left;padding-left:8px;font-weight:600;font-size:13.5px;white-space:nowrap}"
        ".ex{opacity:.55;margin-right:6px;font-weight:500}"
        ".b{display:inline-block;width:38px;padding:2px 0;border-radius:11px;font-size:11.5px;font-weight:600}"
        ".b.dim{opacity:.18;font-weight:400}"
        f".new{{color:{new_c};background:{new_c}38;border:1px solid {new_c}80}}"
        f".lrn{{color:{learn_c};background:{learn_c}38;border:1px solid {learn_c}80}}"
        f".due{{color:{due_c};background:{due_c}38;border:1px solid {due_c}80}}"
        ".ring{width:20px;height:20px;display:block;margin:auto;transform:rotate(-90deg)}"
        ".rbg{fill:none;stroke:currentColor;opacity:.12}.rseg{fill:none;stroke-linecap:round}"
        ".glass .rt-total{margin:10px auto 2px}"
        ".lower{display:flex;gap:12px;align-items:flex-start}.lower>div{flex:1;min-width:0}"
        ".ovname{text-align:center;font-size:15px;font-weight:700;margin:0 0 5px}"
        ".ovg{width:fit-content;max-width:100%;box-sizing:border-box;margin:0 auto;padding:10px 16px}"
        ".ovt{border-collapse:collapse}.cnt td{padding:3px 6px;font-size:13px}"
        ".cnt td:first-child{opacity:.8;font-weight:500;white-space:nowrap}"
        ".op{display:inline-block;padding:2px 9px;border-radius:12px;font-size:12px;font-weight:700;"
        "min-width:30px;text-align:center}"
        f".st{{padding-left:14px;vertical-align:middle}}.study{{display:inline-block;padding:5px 14px;"
        f"border-radius:7px;{btn};font-weight:600;white-space:nowrap}}"
        ".ovp{text-align:center;padding-top:6px}.ovp .rt-ov{margin:0}"
        # the Live stats panel (marker.js), as the focus section sits in it
        ".lspanel{font:13px/1.3 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:rgba(255,255,255,.93);"
        "width:224px;margin:0 auto;padding:14px;box-sizing:border-box;border-radius:14px;"
        "background:rgba(24,24,30,.84);border:1px solid rgba(255,255,255,.08);box-shadow:0 10px 30px rgba(0,0,0,.3)}"
        ".lspanel.light{color:#1a1e26;background:rgba(255,255,255,.9);border-color:rgba(20,26,40,.09);"
        "box-shadow:0 10px 30px rgba(20,26,40,.14)}"
        ".lspanel .row{display:flex;justify-content:space-between;align-items:baseline;gap:12px}"
        ".lspanel .label{font-size:12.5px;color:rgba(255,255,255,.68)}.lspanel.light .label{color:#555d6b}"
        ".lspanel .sub,.lspanel .desc{font-size:11.5px;color:rgba(255,255,255,.5)}"
        ".lspanel.light .sub,.lspanel.light .desc{color:#717986}"
        ".lspanel .big{font-size:17px;font-weight:600;letter-spacing:-.01em;font-variant-numeric:tabular-nums}"
        ".lspanel .desc{line-height:1.35;margin:8px 0 0}"
        "@media (max-width:560px){.lower{flex-direction:column}.lower>div{width:100%}}"
        f"{back}")
    pills = _PILL_CSS.replace("NEW", new_c)       # the time pills in the theme's "new" color
    return (f"<!doctype html><html><head><meta charset='utf-8'>{pills}<style>{css}</style></head>"
            f"<body class='{'nightMode' if night else ''}'><div class='wrap'>{decks}"
            f"<div class='lower'>{lower}</div></div></body></html>")
