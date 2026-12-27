"""
Focus log — what Anki's review log can't tell. Anki stores one number per answer: the
time on the card, question and answer side together, capped by the deck. This records,
for each answer, the time on the question side and on the answer side, how long Anki
wasn't the active app (you switched to a browser, a PDF, UWorld…), and whether the
editor or the browser was opened during that card, or you pressed the lookup key
(focus_lookup_key, "x") to leave it out yourself, and whether you scrolled the card
yourself (wheel, trackpad, arrow keys; not Anki's own jump to the answer).

The focus score uses it (estimator._focus_x): a card during which you opened the editor
or browser was a lookup and is left out. Leaving Anki is shown ("away") but still counts,
since it may have been a video rather than a lookup — unless the Time Left setting
focus_away_is_lookup says your app switches are lookups. A card you scrolled was read
closely and is left out while focus_scroll_left_out is on (the default). With focus_reading_counts (off
by default), a slow card whose question side took your usual time, with Anki in front
throughout, counts as focused: the extra went into reading the answer.

Stored in user_files/focus_log_<profile>.sqlite, never the collection, so Undo is
untouched: one small row per answer, rows older than KEEP_DAYS dropped at profile open.
Only records while Time Left is on.

Each answer opens and closes its own connection, and SQLite's automatic checkpoint never
runs that way: the -wal file used to grow by every answer, for good (500 MB seen). So the
writer folds it back itself once it passes WAL_LIMIT, and at profile open and close.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time

from aqt import gui_hooks, mw
from aqt.qt import QApplication, Qt

from . import lang
from .lang import num, tx, txn

KEEP_DAYS = 400
WAL_LIMIT = 1 << 20     # fold the -wal file back into the log once it's bigger than this

_dir = os.path.join(os.path.dirname(__file__), "user_files")
_enabled = lambda: False
_lookup_key = lambda: ""
_scroll_out = lambda: False
listeners = []          # called when the card on screen is left out of focus or counted again
_path = None            # the open profile's log file; None when not recording
_cur = None             # the card on screen: {"cid", "q0", "a0", "away", "since", "edit", "scroll"}
                        # edit: 1 = editor or browser opened, 2 = lookup key pressed;
                        # scroll: you scrolled it (stored as edit's SCROLLED bit)
_today = []             # rows answered since the last day cutoff: (cid, t_ms, q, a, away, edit)
_schema_ok = set()      # paths whose WAL/table/indexes have been ensured this session


def setup(enabled, lookup_key=lambda: "", scroll_out=lambda: False) -> None:
    """Called once by Time Left; enabled() says whether to record, lookup_key() is the
    review-screen key that leaves the card on screen out of the focus score, scroll_out()
    whether a card you scrolled is left out."""
    global _enabled, _lookup_key, _scroll_out
    _enabled, _lookup_key, _scroll_out = enabled, lookup_key, scroll_out
    gui_hooks.profile_did_open.append(_open)
    gui_hooks.profile_will_close.append(_close)
    gui_hooks.reviewer_did_show_question.append(_on_question)
    gui_hooks.reviewer_did_show_answer.append(_on_answer_shown)
    gui_hooks.reviewer_did_answer_card.append(_on_answered)
    gui_hooks.reviewer_will_end.append(_drop_current)
    gui_hooks.editor_did_init.append(_on_lookup_window)
    gui_hooks.browser_will_show.append(_on_lookup_window)
    gui_hooks.state_shortcuts_will_change.append(_on_shortcuts)
    gui_hooks.webview_did_receive_js_message.append(_on_js_message)
    try:
        QApplication.instance().applicationStateChanged.connect(_on_app_state)
    except Exception:
        pass


def path() -> str | None:
    return _path


# ──────────────────────────────────────────────────────────────
# Recording
# ──────────────────────────────────────────────────────────────
def _connect(path: str | None = None) -> sqlite3.Connection:
    """A connection for one write. Nothing stays open between answers: Windows can't move
    user_files (Anki does that on every update) while a file in it is open."""
    db = sqlite3.connect(path or _path, timeout=1.0)
    no_ckpt = getattr(sqlite3, "SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE", None)
    if no_ckpt is not None:
        try:
            db.setconfig(no_ckpt, True)     # closing doesn't fold the WAL back (no fsync per answer)
        except Exception:
            pass
    db.execute("PRAGMA synchronous=NORMAL")     # no fsync per answer; safe with WAL
    # Each commit appends a 4 KB page to the WAL; fold it back often and keep the
    # file small instead of letting it grow to SQLite's 4 MB default.
    db.execute("PRAGMA wal_autocheckpoint=64")
    db.execute("PRAGMA journal_size_limit=262144")
    return db


def _open() -> None:
    global _path, _today
    _close()
    try:
        name = re.sub(r"[^\w-]", "_", mw.pm.name or "profile")
        os.makedirs(_dir, exist_ok=True)
        _path = os.path.join(_dir, f"focus_log_{name}.sqlite")
        since = int((mw.col.sched.day_cutoff - 86400) * 1000)
        if os.path.exists(_path):
            db = _connect()
            try:
                _today = list(db.execute("SELECT cid, t, q, a, away, edit FROM log WHERE t >= ?", (since,)))
            except sqlite3.OperationalError:
                _today = []
            finally:
                db.close()
        else:
            _today = []
            _schema_ok.discard(_path)
        _submit(_maintain, _path)
    except Exception:
        _path = None


def _close() -> None:
    global _path, _cur, _today
    if _path:
        _submit(_fold, _path)
    _flush()
    _cur, _today, _path = None, [], None


_writer = None      # one background thread for the writes, so they stay in order


def _wal_size(path: str) -> int:
    try:
        return os.path.getsize(path + "-wal")
    except OSError:
        return 0


def _checkpoint(db, wait: bool = False) -> None:
    """Copy the -wal file's pages into the log and empty it. With a reader on the file (the
    model fit) it can't empty it: after an answer it gives up at once and the next answer
    tries again; at profile open and close (wait) it waits up to the connection's 1 s."""
    try:
        if not wait:
            db.execute("PRAGMA busy_timeout=0")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    except sqlite3.Error:
        pass


def _ensure_schema(db: sqlite3.Connection) -> None:
    mode = (db.execute("PRAGMA journal_mode").fetchone() or ("",))[0]
    if str(mode).lower() != "wal":
        db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS log (cid INTEGER, t INTEGER, q REAL, a REAL, "
               "away REAL, edit INTEGER)")
    db.execute("CREATE INDEX IF NOT EXISTS log_t ON log (t)")
    db.execute("CREATE INDEX IF NOT EXISTS log_cid ON log (cid, t)")     # the model fit's join


def _write(path: str, row) -> None:
    db = _connect(path)
    try:
        if path not in _schema_ok:
            _ensure_schema(db)
            _schema_ok.add(path)
        db.execute("INSERT INTO log VALUES (?, ?, ?, ?, ?, ?)", row)
        db.commit()
        if _wal_size(path) > WAL_LIMIT:
            _checkpoint(db)
    finally:
        db.close()


def _maintain(path: str) -> None:
    """On the writer thread at profile open: ensure schema, prune old rows, and fold WAL."""
    if not path:
        return
    try:
        db = _connect(path)
    except sqlite3.Error:
        return
    try:
        _ensure_schema(db)
        _schema_ok.add(path)
        db.execute("DELETE FROM log WHERE t < ?", (int((time.time() - KEEP_DAYS * 86400) * 1000),))
        db.commit()
        if _wal_size(path) > 0:
            _checkpoint(db, wait=False)
    except sqlite3.Error:
        pass
    finally:
        db.close()


def _fold(path: str) -> None:
    """At profile close: fold back whatever the -wal file holds."""
    if not path or _wal_size(path) == 0:
        return
    try:
        db = _connect(path)
    except sqlite3.Error:
        return
    try:
        _checkpoint(db, wait=True)
    finally:
        db.close()


def _submit(fn, *args) -> None:
    """On the writer thread (in order with the writes); here if that fails."""
    global _writer
    try:
        if _writer is None:
            from concurrent.futures import ThreadPoolExecutor
            _writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="elemental-focus-log")
        _writer.submit(fn, *args)
    except Exception:
        try:
            fn(*args)
        except Exception:
            pass


def _flush() -> None:
    """Wait for the writes still queued (the profile is closing: nothing may stay open)."""
    if _writer is not None:
        try:
            _writer.submit(lambda: None).result(timeout=3)
        except Exception:
            pass


def _on_question(card) -> None:
    global _cur
    if _path is None or not _enabled():
        _cur = None
        return
    now = time.monotonic()
    away_now = QApplication.applicationState() != Qt.ApplicationState.ApplicationActive
    _cur = {"cid": card.id, "q0": now, "a0": None, "away": 0.0,
            "since": now if away_now else None, "edit": 0, "scroll": False}
    try:
        mw.reviewer.web.eval(_SCROLL_JS)
    except Exception:
        pass


def _on_answer_shown(card) -> None:
    if _cur is not None and _cur["cid"] == card.id and _cur["a0"] is None:
        _cur["a0"] = time.monotonic()


def _on_answered(reviewer, card, ease) -> None:
    global _cur
    c, _cur = _cur, None
    if c is None or c["cid"] != card.id or _path is None:
        return
    now = time.monotonic()
    away = c["away"] + (now - c["since"] if c["since"] is not None else 0.0)
    a0 = c["a0"] if c["a0"] is not None else now
    from .estimator import SCROLLED
    row = (card.id, int(time.time() * 1000), round(a0 - c["q0"], 2), round(now - a0, 2),
           round(away, 1), c["edit"] | (SCROLLED if c.get("scroll") else 0))
    # The day's rows are read from memory (today_index), so the file write can happen off
    # the main thread: opening a file can take a while on Windows, with antivirus scanning it.
    _today.append(row)
    _submit(_write, _path, row)


def _drop_current(*_args) -> None:
    global _cur
    _cur = None


def _on_app_state(state) -> None:
    if _cur is None:
        return
    now = time.monotonic()
    if state == Qt.ApplicationState.ApplicationActive:
        if _cur["since"] is not None:
            _cur["away"] += now - _cur["since"]
            _cur["since"] = None
    elif _cur["since"] is None:
        _cur["since"] = now


def _on_lookup_window(*_args) -> None:
    # The editor (Edit during review, Add) or the browser opened while a card is up.
    if _cur is not None and mw.state == "review":
        was = _cur["edit"]
        _cur["edit"] = 1
        if not was:
            _notify()


def marked() -> bool:
    """Whether the card on screen is left out of the focus score."""
    return _cur is not None and (bool(_cur["edit"]) or _scrolled_out())


def _scrolled_out() -> bool:
    return _cur is not None and bool(_cur.get("scroll")) and bool(_scroll_out())


# You scrolling the card yourself: a scroll within a moment of a wheel, trackpad, touch,
# scroll key or mouse press, adding up to SCROLL_PX. Anki's own scrolls (to the top for
# a question, to the answer) come with no input and don't count. Installed once per
# page; each new question starts the count again.
SCROLL_PX = 100
_SCROLL_JS = """
(function(){
  var S = window.__hmScroll;
  if (S) { S.px = 0; S.sent = false; return; }
  S = window.__hmScroll = {px: 0, sent: false, input: 0, tops: new WeakMap()};
  function mark(e){       // where everything under the pointer stands as you start
    S.input = Date.now();
    for (var el = e && e.target; el && el.nodeType === 1; el = el.parentElement)
      if (!S.tops.has(el)) S.tops.set(el, el.scrollTop);
    var root = document.scrollingElement || document.documentElement;
    if (!S.tops.has(root)) S.tops.set(root, root.scrollTop);
  }
  ['wheel', 'touchmove', 'mousedown'].forEach(function(t){
    window.addEventListener(t, mark, {capture: true, passive: true});
  });
  window.addEventListener('keydown', function(e){
    if (/^(ArrowUp|ArrowDown|PageUp|PageDown|Home|End)$/.test(e.key)) mark();
  }, true);
  document.addEventListener('scroll', function(e){
    var el = (e.target === document) ? (document.scrollingElement || document.documentElement) : e.target;
    var top = el.scrollTop, last = S.tops.get(el);
    S.tops.set(el, top);
    if (last === undefined || S.sent || Date.now() - S.input > 400) return;
    S.px += Math.abs(top - last);
    if (S.px >= %d && typeof pycmd === 'function') { S.sent = true; pycmd('elemental:scrolled'); }
  }, true);
})();
""" % SCROLL_PX


def _on_js_message(handled, message, context):
    if message != "elemental:scrolled":
        return handled
    if _cur is not None and mw.state == "review" and not _cur.get("scroll"):
        was = marked()
        _cur["scroll"] = True
        if marked() != was:
            _notify()
    return True, None


def _notify() -> None:
    for fn in listeners:
        try:
            fn()
        except Exception:
            pass


def toggle_lookup() -> bool | None:
    """Leave the card on screen out of the focus score, or count it again. The new
    state; None when nothing is being recorded."""
    if _cur is None:
        return None
    if _cur["edit"] == 1:           # the editor or browser already left it out
        return True
    if _cur["edit"] == 0 and _scrolled_out():   # left out for scrolling: count it after all
        _cur["scroll"] = False
        return False
    _cur["edit"] = 0 if _cur["edit"] == 2 else 2
    return _cur["edit"] == 2


def _on_shortcuts(state, shortcuts) -> None:
    key = _lookup_key() if state == "review" and _enabled() else ""
    if key:
        shortcuts.append((key, _on_lookup_key))


def _on_lookup_key() -> None:
    now = toggle_lookup()
    if now is not None:
        from aqt.utils import tooltip
        tooltip(tx("Not counted toward focus") if now else tx("Counted toward focus again"), period=1200)
        _notify()


# ──────────────────────────────────────────────────────────────
# Reading it back
# ──────────────────────────────────────────────────────────────
def today_index() -> dict:
    """{cid: [(t_ms, q, a, away, edit)]} for today's answers so far (main thread)."""
    out = {}
    for cid, t, q, a, away, edit in _today:
        out.setdefault(cid, []).append((t, q, a, away, edit))
    return out
