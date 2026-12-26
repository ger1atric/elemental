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

import datetime

from aqt import mw

from . import estimator

from . import lang
from .lang import num, tx, txn

REVIEWS = tx("Finished all reviews")
NEW = tx("Finished all new cards")
HIDDEN_AFTER = 30       # days past due: a card left longer was put away (suspended), not overdue
SUSPENDED_MAX = 0.02    # share of cards in scope suspended unstudied, beyond which new cards aren't rebuilt

_cache = {}         # (collection path, today ISO, scope key) -> (review days, new days) as ISO sets
_running = set()


# ──────────────────────────────────────────────────────────────
# Scope
# ──────────────────────────────────────────────────────────────
def scope(cfg: dict) -> dict:
    """{deck id: group id} for the decks in scope, {group: (review limit, new limit)}, and a key
    that changes when either does. Main thread (reads Anki's decks)."""
    col = mw.col
    chosen = int(cfg.get("journal_deck", 0) or 0)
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
        for d in col.decks.all_names_and_ids():
            if col.decks.is_filtered(d.id):
                continue
            top = d.name.split("::")[0]
            top_id = col.decks.id_for_name(top) if "::" in d.name else d.id
            if top_id:
                groups[d.id] = top_id
        for g in set(groups.values()):
            limits[g] = lim(g)
    key = (chosen, tuple(sorted(limits.items())), len(groups))
    return {"groups": groups, "limits": limits, "key": key, "deck": chosen}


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

    rev_left, new_left = {}, {}         # (group, day) -> cards still waiting at the day's end

    def wait(store, c, a, b):
        nid, g = c[0], c[1]
        for o in range(max(a, 0), min(b, today_o - 1) + 1):
            if (nid, o) not in note_days:
                store[(g, o)] = store.get((g, o), 0) + 1

    # reviews: the days each card sat due and unanswered
    def after_last(cid):
        due = real_due.get(cid)         # Anki's due day now (review cards only; none if suspended)
        if due is not None and today_o - due <= HIDDEN_AFTER:
            wait(rev_left, cards[cid], due, today_o - 1)

    prev = None                         # (cid, day, interval) since the card's last answer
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
                wait(rev_left, c, due, d - 1)
        if rtype == 5 and prev is not None:
            # FSRS's reschedule: a new interval counted from the last answer, not from today
            prev = (cid, prev[1], ivl)
        else:
            prev = (cid, d, ivl)        # an answer, or Set due date / Forget (counted from today)
    if prev is not None:
        after_last(prev[0])
    trusted = sched_today is not None
    unstudied_suspended = sum(1 for cid, c in cards.items() if c[2] == -1 and cid not in first_seen)
    new_trusted = unstudied_suspended <= SUSPENDED_MAX * max(1, len(cards))

    # new cards: waiting from the day added until the day first studied (or still, if new now)
    for cid, c in cards.items():
        start = day_of_secs(cid // 1000)
        if cid in first_seen:
            if first_seen[cid] > start:
                wait(new_left, c, start, first_seen[cid] - 1)
        elif c[2] == 0:                 # never studied and still new (not suspended)
            wait(new_left, c, start, today_o - 1)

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
    """Work out the past days in the background if they aren't yet; then() once ready."""
    if mw.col is None:
        return
    try:
        sc = scope(cfg)
    except Exception:
        return
    path = mw.col.path
    sched_today = int(mw.col.sched.today)
    key = (path, today.isoformat(), sc["key"])
    if key in _cache or key in _running:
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
        try:
            rev, new = fut.result()
        except Exception:
            rev, new = set(), set()
        for k in [k for k in _cache if k[0] == path]:
            _cache.pop(k, None)
        _cache[key] = (frozenset(rev), frozenset(new))
        if then is not None:
            then()

    try:
        mw.taskman.run_in_background(task, done, uses_collection=False)
    except TypeError:       # Anki before 2.1.45
        mw.taskman.run_in_background(task, done)


def _past(path: str) -> tuple:
    for k, v in _cache.items():
        if k[0] == path:
            return v
    return frozenset(), frozenset()


# ──────────────────────────────────────────────────────────────
# Today, and what a day shows
# ──────────────────────────────────────────────────────────────
def note_today(cfg: dict, tree, today: datetime.date, write_config) -> None:
    """Today counts the first time Anki shows nothing left of that kind in scope (within its
    limits; cards you failed still coming back don't matter) after at least one answer of that
    kind today. Saved for good in "journal_days" under the scope."""
    col = mw.col
    sc = scope(cfg)
    node = tree
    if sc["deck"]:
        node = _find(tree, sc["deck"])
        if node is None:
            return
    dids = ",".join(str(int(d)) for d in sc["groups"]) or "0"
    start = (int(col.sched.day_cutoff) - 86400) * 1000
    got = []
    if not node.review_count and col.db.scalar(
            f"SELECT 1 FROM revlog r JOIN cards c ON c.id = r.cid WHERE r.type IN (1, 3) AND r.id >= {start} "
            f"AND (c.did IN ({dids}) OR c.odid IN ({dids})) LIMIT 1"):
        got.append("reviews")
    if not node.new_count and col.db.scalar(
            f"SELECT 1 FROM revlog r JOIN cards c ON c.id = r.cid WHERE r.type = 0 AND r.id >= {start} "
            f"AND (c.did IN ({dids}) OR c.odid IN ({dids})) "
            f"AND NOT EXISTS (SELECT 1 FROM revlog p WHERE p.cid = r.cid AND p.id < r.id) LIMIT 1"):
        got.append("new")
    if not got:
        return
    days = dict(cfg.get("journal_days") or {})
    mine = dict(days.get(str(sc["deck"])) or {})
    ds = today.isoformat()
    have = set(mine.get(ds) or [])
    if have.issuperset(got):
        return                          # already counted today: it stays counted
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
