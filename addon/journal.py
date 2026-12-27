"""
Journal: the days you finished your reviews and your new cards, for the Journal view's
automatic items ("Finished all reviews", "Finished all new cards").

Scope: all decks, or one deck you pick (with its subdecks), "journal_deck" (0 = all). With
all decks each top-level deck is a group with its own daily limits; a deck whose limit is 0
(a "No Due Cards" preset) is never shown to you, so it's left out. A day counts for a group
when nothing was left to study at its end, or you reached that group's daily limit.

Past days are rebuilt from the review log, worked out once a day in the background on its
own read-only connection:
- reviews: the day a card was due between two answers is the first answer's day plus the
  interval the card had just before the second (the second's lastIvl), so a postpone or
  advance in between (FSRS Helper moves due days without logging it, but the interval moves
  with it) is followed; FSRS's reschedule counts its new interval from the last answer; after
  its last answer, the due day Anki has for it now. A card still
  due and unanswered at the end of a day holds that day up, unless it went on unanswered for
  more than HIDDEN_AFTER days past due: then it was put away (suspending and unsuspending, as
  with AnKing's tags, isn't logged), not left over. Cards you failed and are
  relearning don't (they aren't due reviews until they graduate again), nor does a card on a
  day its sibling was answered (Anki buries siblings), nor a card that's suspended now.
- new cards: a card's id is when it was added, and its first answer is when you studied it,
  so the new cards waiting at the end of each day are known. Suspended-now cards never
  studied are left out (when they were suspended isn't recorded).
A day also needs at least one answer of that kind in scope.

New cards are only rebuilt when almost nothing in scope is suspended unstudied (when a card
was unsuspended isn't logged, so a suspended pile would look like new cards left waiting).

From the day you install it, every day is also recorded as it happens (note_today, on the deck
list, the overview and the congratulations screen): the first time Anki shows no due reviews
(or no new cards) left in scope that day, the day counts, and stays counted. Saved per scope
in "journal_days".
"""

from __future__ import annotations

import bisect
import datetime
import time
import zlib

from aqt import gui_hooks, mw

from . import estimator, startup_cache

from . import lang
from .lang import num, tx, txn

REVIEWS = tx("Finished all reviews")
NEW = tx("Finished all new cards")
HIDDEN_AFTER = 30       # days past due: a card left longer was put away (suspended), not overdue
SUSPENDED_MAX = 0.02    # share of cards in scope suspended unstudied, beyond which new cards aren't rebuilt

_cache = {}         # (collection path, today ISO, scope key, groups_crc) -> (frozenset(rev), frozenset(new))
_cache_fp = {}       # key -> (col_mod, rev_fp) when computed/loaded
_active_key = {}     # path -> cache key currently displayed from _cache
_wanted_key = {}     # path -> most recently requested key
_dirty = set()       # paths dirtied by sync_did_finish
_failed_at = {}      # key -> monotonic timestamp of last failed compute
_RETRY_AFTER_S = 30.0
_running = set()
_scope_cache = None  # ((path, raw_chosen, (col_mod, col_scm)), scope dict)
_hooks_ready = False


def _col_stamp(col):
    try:
        row = col.db.first("SELECT mod, scm FROM col")
        return (int(row[0]), int(row[1])) if row and row[0] is not None and row[1] is not None else None
    except Exception:
        return None


def _revlog_fp(col, bound_ms: int):
    try:
        row = col.db.first(
            f"SELECT (SELECT MAX(id) FROM revlog WHERE id < {int(bound_ms)}), "
            f"(SELECT COUNT(*) FROM revlog) - (SELECT COUNT(*) FROM revlog WHERE id >= {int(bound_ms)})"
        )
        return (row[0], int(row[1])) if row else None
    except Exception:
        return None


def _clear_scope_cache(*_args, **_kwargs) -> None:
    global _scope_cache
    _scope_cache = None


def _on_sync_did_finish(*_args, **_kwargs) -> None:
    _clear_scope_cache()
    if mw.col is not None:
        path = mw.col.path
        _dirty.add(path)
        for k in [k for k in _failed_at if k[0] == path]:
            _failed_at.pop(k, None)


def _on_op_scope(changes, _handler) -> None:
    if getattr(changes, "deck", False) or getattr(changes, "deck_config", False):
        _clear_scope_cache()


def _on_profile_close(*_args) -> None:
    global _scope_cache, _nothing
    _scope_cache = None
    _nothing = None
    _cache.clear()
    _cache_fp.clear()
    _active_key.clear()
    _wanted_key.clear()
    _dirty.clear()
    _failed_at.clear()
    _running.clear()


def _ensure_hooks() -> None:
    global _hooks_ready
    if _hooks_ready:
        return
    _hooks_ready = True
    for name, fn in (
        ("operation_did_execute", _on_op_scope),
        ("sync_did_finish", _on_sync_did_finish),
        ("profile_did_open", _clear_scope_cache),
        ("profile_will_close", _on_profile_close),
    ):
        hook = getattr(gui_hooks, name, None)
        if hook is not None and hasattr(hook, "append"):
            try:
                hook.append(fn)
            except Exception:
                pass


# ──────────────────────────────────────────────────────────────
# Scope
# ──────────────────────────────────────────────────────────────
def scope(cfg: dict) -> dict:
    """{deck id: group id} for the decks in scope, {group: (review limit, new limit)}, and a key
    that changes when either does. Main thread (reads Anki's decks)."""
    global _scope_cache
    _ensure_hooks()
    col = mw.col
    raw_chosen = int(cfg.get("journal_deck", 0) or 0)
    chosen = raw_chosen
    stamp = _col_stamp(col)
    if stamp is not None and _scope_cache is not None and _scope_cache[0] == (col.path, raw_chosen, stamp):
        return _scope_cache[1]
    groups, limits = {}, {}

    def lim(did):
        try:
            c = col.decks.config_dict_for_deck_id(did)
            return int(c["rev"]["perDay"]), int(c["new"]["perDay"])
        except Exception:
            return 9999, 9999

    if chosen and col.decks.get(chosen, default=False):
        ids = [chosen] + [d for _n, d in col.decks.children(chosen)]
        groups = {d: chosen for d in ids}
        limits[chosen] = lim(chosen)
    else:
        chosen = 0
        if hasattr(col.decks, "all"):
            decks = [(int(d["id"]), d["name"], bool(d.get("dyn"))) for d in col.decks.all()]
        else:
            decks = [(d.id, d.name, None) for d in col.decks.all_names_and_ids()]
        by_name = {name: did for did, name, _dyn in decks}
        for did, name, dyn in decks:
            if (col.decks.is_filtered(did) if dyn is None else dyn):
                continue
            top = name.split("::", 1)[0]
            top_id = (by_name.get(top) or col.decks.id_for_name(top)) if "::" in name else did
            if top_id:
                groups[did] = top_id
        for g in set(groups.values()):
            limits[g] = lim(g)
    key = (chosen, tuple(sorted(limits.items())), len(groups))
    res = {"groups": groups, "limits": limits, "key": key, "deck": chosen}
    if stamp is not None:
        _scope_cache = ((col.path, raw_chosen, stamp), res)
    return res


# ──────────────────────────────────────────────────────────────
# Past days
# ──────────────────────────────────────────────────────────────
def compute(conn, rollover: int, today: datetime.date, groups: dict, limits: dict, sched_today=None) -> tuple:
    """(ISO days you finished your reviews, ISO days you finished your new cards), before today.
    sched_today: Anki's day number for today, to place each card's due day now (without it,
    reviews aren't rebuilt)."""
    off = rollover * 3600
    today_o = today.toordinal()
    memo = {}

    def day_of_secs(secs):
        h = (secs - off) // 3600        # every moment in an hour has the same local day
        o = memo.get(h)
        if o is None:
            o = memo[h] = datetime.date.fromtimestamp(h * 3600).toordinal()
        return o

    cards = {}      # cid -> (nid, group, queue)
    real_due = {}   # review cards: Anki's due day now, as an ordinal
    for cid, nid, did, odid, queue, ctype, due, odue in conn.execute(
            "SELECT id, nid, did, odid, queue, type, due, odue FROM cards").fetchall():
        g = groups.get(odid or did)
        if g is not None:
            cards[int(cid)] = (nid, g, queue)
            if sched_today is not None and ctype == 2 and queue in (2, -2, -3):
                real_due[int(cid)] = today_o + int(odue if odid else due) - int(sched_today)
    if isinstance(conn, estimator.AnkiReader):
        # Anki's own connection (Windows): a month at a time, so no one statement holds it long
        rows, first = [], conn.execute("SELECT MIN(id), MAX(id) FROM revlog").fetchone() or (None, None)
        if first[0] is not None:
            step, lo = 30 * 86400 * 1000, int(first[0])
            while lo <= int(first[1]):
                rows += conn.execute("SELECT cid, id, type, ivl, lastIvl FROM revlog WHERE id >= ? AND id < ?",
                                     (lo, lo + step)).fetchall()
                lo += step
        rows.sort()
    else:
        rows = conn.execute("SELECT cid, id, type, ivl, lastIvl FROM revlog ORDER BY cid, id").fetchall()

    note_days = set()                   # (note, day) with an answer: its other cards were buried
    rev_done, new_done = {}, {}         # (group, day) -> reviews answered / new cards first studied
    rev_any, new_any = set(), set()     # days with a review / a new card studied, in scope
    first_seen = {}
    for cid, rid, rtype, ivl, _last in rows:
        c = cards.get(cid)
        if c is None:
            continue
        d = day_of_secs(rid // 1000)
        note_days.add((c[0], d))
        if rtype in (1, 3):
            rev_done[(c[1], d)] = rev_done.get((c[1], d), 0) + 1
            rev_any.add(d)
        if cid not in first_seen:
            first_seen[cid] = d
            if rtype == 0:
                new_done[(c[1], d)] = new_done.get((c[1], d), 0) + 1
                new_any.add(d)

    trusted = sched_today is not None
    rev_left = {}                       # (group, day) -> review cards still waiting at the day's end
    if trusted and rev_any:
        def wait_rev(c, a, b):
            nid, g = c[0], c[1]
            for o in range(max(a, 0), min(b, today_o - 1) + 1):
                if o in rev_any and (nid, o) not in note_days:
                    rev_left[(g, o)] = rev_left.get((g, o), 0) + 1

        # reviews: the days each card sat due and unanswered
        def after_last(cid):
            due = real_due.get(cid)     # Anki's due day now (review cards only; none if suspended)
            if due is not None and today_o - due <= HIDDEN_AFTER:
                wait_rev(cards[cid], due, today_o - 1)

        prev = None                     # (cid, day, interval) since the card's last answer
        for cid, rid, rtype, ivl, last in rows:
            c = cards.get(cid)
            if c is None:
                continue
            d = day_of_secs(rid // 1000)
            if prev is not None and prev[0] != cid:
                after_last(prev[0])
                prev = None
            if prev is not None and prev[2] > 0 and rtype in (0, 1, 2, 3):
                # due the day of the last answer plus the interval the card had by now (a postpone,
                # advance or reschedule since moved it, and lastIvl shows it)
                due = prev[1] + (last if (last > 0 and rtype in (1, 3)) else prev[2])
                if due < d <= due + HIDDEN_AFTER:
                    wait_rev(c, due, d - 1)
            if rtype == 5 and prev is not None:
                # FSRS's reschedule: a new interval counted from the last answer, not from today
                prev = (cid, prev[1], ivl)
            else:
                prev = (cid, d, ivl)    # an answer, or Set due date / Forget (counted from today)
        if prev is not None:
            after_last(prev[0])

    unstudied_suspended = sum(1 for cid, c in cards.items() if c[2] == -1 and cid not in first_seen)
    new_trusted = unstudied_suspended <= SUSPENDED_MAX * max(1, len(cards))

    # new cards: waiting from the day added until the day first studied (or still, if new now).
    # Count only on days with a new card studied (new_days) via a difference array, subtracting
    # sibling-buried days — O(cards * log D) instead of O(cards * span_days).
    new_left = {}
    if new_trusted and new_any:
        new_days = sorted(o for o in new_any if 0 <= o < today_o)
        if new_days:
            n_days = len(new_days)
            day_set = set(new_days)
            note_new_days = {}
            for nid, o in note_days:
                if o in day_set:
                    note_new_days.setdefault(nid, []).append(o)
            for nd in note_new_days.values():
                if len(nd) > 1:
                    nd.sort()
            diff = {}
            buried = {}
            for cid, c in cards.items():
                start = day_of_secs(cid // 1000)
                if cid in first_seen:
                    end = first_seen[cid] - 1
                    if end < start:
                        continue
                elif c[2] == 0:         # never studied and still new (not suspended)
                    end = today_o - 1
                else:
                    continue
                a = max(start, 0)
                b = min(end, today_o - 1)
                if a > b:
                    continue
                lo = bisect.bisect_left(new_days, a)
                hi = bisect.bisect_right(new_days, b)
                if lo < hi:
                    g = c[1]
                    arr = diff.get(g)
                    if arr is None:
                        arr = diff[g] = [0] * (n_days + 1)
                    arr[lo] += 1
                    arr[hi] -= 1
                    nd = note_new_days.get(c[0])
                    if nd:
                        i0 = bisect.bisect_left(nd, a)
                        i1 = bisect.bisect_right(nd, b)
                        for idx in range(i0, i1):
                            o = nd[idx]
                            buried[(g, o)] = buried.get((g, o), 0) + 1
            for g, arr in diff.items():
                run = 0
                for i, o in enumerate(new_days):
                    run += arr[i]
                    v = run - buried.get((g, o), 0)
                    if v > 0:
                        new_left[(g, o)] = v

    def finished(days_any, left, done, which):
        out = set()
        for o in days_any:
            if o >= today_o:
                continue
            ok = True
            for g, lims in limits.items():
                limit = lims[which]
                if limit <= 0:
                    continue            # never shown to you
                if left.get((g, o), 0) and done.get((g, o), 0) < limit:
                    ok = False
                    break
            if ok:
                out.add(datetime.date.fromordinal(o).isoformat())
        return out

    return (finished(rev_any, rev_left, rev_done, 0) if trusted else set(),
            finished(new_any, new_left, new_done, 1) if new_trusted else set())


def ensure(cfg: dict, rollover: int, today: datetime.date, then=None) -> None:
    """Work out the past days in the background if they aren't yet; then() once ready
    if the result differs from what was already shown."""
    if mw.col is None:
        return
    try:
        sc = scope(cfg)
    except Exception:
        return
    path = mw.col.path
    sched_today = int(mw.col.sched.today)
    stamp = _col_stamp(mw.col)
    col_mod = stamp[0] if stamp is not None else None
    bound_ms = (int(mw.col.sched.day_cutoff) - 86400) * 1000
    rev_fp = _revlog_fp(mw.col, bound_ms)
    groups_crc = zlib.crc32(repr(sorted(sc["groups"].items())).encode("utf-8"))
    key = (path, today.isoformat(), sc["key"], groups_crc)
    _wanted_key[path] = key
    if key in _running:
        return
    is_dirty = path in _dirty
    if key in _cache:
        _active_key[path] = key
        fp = _cache_fp.get(key)
        # Recompute only when pre-today revlog changed, or after sync_did_finish with a new col.mod.
        rev_ok = (fp is not None and rev_fp is not None and fp[1] == rev_fp)
        sync_ok = (not is_dirty) or (fp is not None and col_mod is not None and fp[0] == col_mod)
        if rev_ok and sync_ok:
            _dirty.discard(path)
            return
        if is_dirty and fp is not None and col_mod is not None and fp[0] == col_mod:
            _dirty.discard(path)
    last_fail = _failed_at.get(key)
    if last_fail is not None and (time.monotonic() - last_fail) < _RETRY_AFTER_S:
        return
    disk_key = None
    if rev_fp is not None:
        disk_key = [today.isoformat(), int(rollover), sched_today, repr(sc["key"]), groups_crc, list(rev_fp)]
        if key not in _cache:
            saved = startup_cache.journal_get(path, disk_key)
            if saved is not None:
                saved_mod, saved_rev, saved_new = saved
                _cache[key] = (saved_rev, saved_new)
                _cache_fp[key] = (saved_mod, rev_fp)
                _active_key[path] = key
                # If col.mod is unchanged since we saved, nothing affecting real_due/suspended changed.
                if col_mod is not None and saved_mod == col_mod:
                    _dirty.discard(path)
                    return
    _running.add(key)

    def task():
        conn = estimator.connect(path)
        try:
            return compute(conn, rollover, today, sc["groups"], sc["limits"], sched_today)
        finally:
            conn.close()

    def done(fut):
        _running.discard(key)
        if mw.col is None or mw.col.path != path:
            return
        try:
            rev, new = fut.result()
        except Exception:
            _failed_at[key] = time.monotonic()
            if _wanted_key.get(path) == key:
                _dirty.add(path)
            return
        _failed_at.pop(key, None)
        cur_stamp = _col_stamp(mw.col)
        cur_mod = cur_stamp[0] if cur_stamp is not None else None
        cur_rev_fp = _revlog_fp(mw.col, bound_ms)
        snapshot_ok = (col_mod is not None and cur_mod == col_mod and rev_fp is not None and cur_rev_fp == rev_fp)
        if snapshot_ok and disk_key is not None:
            startup_cache.journal_put(path, disk_key, col_mod, rev, new)
        new_val = (frozenset(rev), frozenset(new))
        is_wanted = (_wanted_key.get(path) == key)
        if not is_wanted:
            return
        old_val = _cache.get(key)
        if old_val is None:
            old_val = _past(path)
        for k in [k for k in _cache if k[0] == path and k != key]:
            _cache.pop(k, None)
            _cache_fp.pop(k, None)
        _cache[key] = new_val
        _active_key[path] = key
        if snapshot_ok:
            _cache_fp[key] = (col_mod, rev_fp)
            _dirty.discard(path)
        else:
            _dirty.add(path)
        if then is not None and new_val != old_val:
            then()

    try:
        mw.taskman.run_in_background(task, done, uses_collection=False)
    except TypeError:       # Anki before 2.1.45
        mw.taskman.run_in_background(task, done)


def _past(path: str) -> tuple:
    ak = _active_key.get(path)
    if ak is not None and ak in _cache:
        return _cache[ak]
    for k, v in _cache.items():
        if k[0] == path:
            return v
    return frozenset(), frozenset()


# ──────────────────────────────────────────────────────────────
# Today, and what a day shows
# ──────────────────────────────────────────────────────────────
_nothing = None         # what the last check that found nothing to record was made on


def note_today(cfg: dict, tree, today: datetime.date, write_config) -> None:
    """Today counts the first time Anki shows nothing left of that kind in scope (within its
    limits; cards you failed still coming back don't matter) after at least one answer of that
    kind today. Saved for good in "journal_days" under the scope."""
    global _nothing
    col = mw.col
    # This runs on every deck list: leave before the slower part when it can't add anything
    chosen = int(cfg.get("journal_deck", 0) or 0)
    if chosen and not col.decks.get(chosen, default=False):
        chosen = 0
    node = _find(tree, chosen) if chosen else tree
    if node is None:
        return
    ds = today.isoformat()
    days = cfg.get("journal_days") or {}
    mine = days.get(str(chosen)) or {}
    have = set(mine.get(ds) or ())
    need_rev = (not node.review_count) and ("reviews" not in have)
    need_new = (not node.new_count) and ("new" not in have)
    if not need_rev and not need_new:
        return
    now = (col.path, today, chosen, need_rev, need_new, col.db.scalar("SELECT max(id) FROM revlog"))
    if now == _nothing:
        return                          # no answer since the last look
    sc = scope(cfg)
    dids = ",".join(str(int(d)) for d in sc["groups"]) or "0"
    start = (int(col.sched.day_cutoff) - 86400) * 1000
    got = []
    if need_rev and col.db.scalar(
            f"SELECT 1 FROM revlog r JOIN cards c ON c.id = r.cid WHERE r.type IN (1, 3) AND r.id >= {start} "
            f"AND (c.did IN ({dids}) OR c.odid IN ({dids})) LIMIT 1"):
        got.append("reviews")
    if need_new and col.db.scalar(
            f"SELECT 1 FROM revlog r JOIN cards c ON c.id = r.cid WHERE r.type = 0 AND r.id >= {start} "
            f"AND (c.did IN ({dids}) OR c.odid IN ({dids})) "
            f"AND NOT EXISTS (SELECT 1 FROM revlog p WHERE p.cid = r.cid AND p.id < r.id) LIMIT 1"):
        got.append("new")
    if not got:
        _nothing = now
        return
    days = dict(days)
    mine = dict(mine)
    mine[ds] = sorted(have | set(got))
    if len(mine) > 2000:
        for k in sorted(mine)[:len(mine) - 2000]:
            mine.pop(k)
    days[str(sc["deck"])] = mine
    cfg["journal_days"] = days
    write_config(cfg, clear_caches=False)


def _find(node, did):
    if getattr(node, "deck_id", None) == did:
        return node
    for ch in getattr(node, "children", []):
        hit = _find(ch, did)
        if hit is not None:
            return hit
    return None


def auto_items(cfg: dict, ds: str, path: str | None = None) -> list:
    """The automatic items for day ds: recorded as it happened, or rebuilt from the review log."""
    path = path or (mw.col.path if mw.col else "")
    rev, new = _past(path)
    seen = set(((cfg.get("journal_days") or {}).get(str(int(cfg.get("journal_deck", 0) or 0))) or {}).get(ds) or [])
    out = []
    if ds in rev or "reviews" in seen:
        out.append(REVIEWS)
    if ds in new or "new" in seen:
        out.append(NEW)
    return out
