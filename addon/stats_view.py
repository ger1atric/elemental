"""
Stats window: your reviews over a month, three months, a year, all time, or
a stretch you pick (the Custom range: "stats_custom_start" to "stats_custom_end", or to
now when the end is blank). Totals,
each day/week/month (what you were adding, answers by kind; retention, focus and speed on hover),
when you study, how well you remember after each gap, how your cards grew, your topics,
and the cards you forgot most.

Read-only like the day view: one pass over the revlog through estimator.connect, in the
background. Colors come from the heatmap's theme (get_config is themed), and the panels
and photo from day_view.theme, so it sits on the same background as the main screen.
Topics use the Day Details setting (day_topic_tag), grouped "stats_topic_level" levels
down (0 = auto: the Day Details level, at most 2); a level named like an exam ("Exam 2",
"Final", "OSPE 3 …") folds into its parent.
"""

from __future__ import annotations

import bisect
import collections
import datetime
import html
import json
import math
import re
import statistics

from aqt import mw
from aqt.qt import QDialog, QVBoxLayout

from . import lang
from .lang import num, tx, txn

try:
    from aqt.webview import AnkiWebView
except ImportError:
    AnkiWebView = None

from . import day_view, lowpower
from . import themes
from . import estimator as E

# The range buttons. "custom" has no button: the date pill beside them is always there, and
# picking a date in it makes the range custom. "week" (7 days) is gone too; its code stays.
RANGES = {"month": tx("30 days"), "quarter": tx("3 months"), "year": tx("Year"), "all": tx("All time"), "active": tx("Active Range")}
TAIL_DAYS = {"week": 7, "month": 7, "quarter": 28, "year": 28, "all": 90}     # the "last …" under the totals
                                            # (7 days compares with the week before instead)
CUSTOM_DEFAULT_DAYS = 60                    # Custom before you've picked a date: the last 60 days
ZOOM_MIN_SPAN = 7                           # bars narrower than a week expand to daily context on zoom
ZOOM_TARGET_DAYS = 14                       # target daily window when expanding a narrow bar
MATURE = 21
TOPICS_SHOWN = 7
HARD_SHOWN = 8                              # Forgot most: shown at first
HARD_MAX = 40                               # ... and after Show all
MEM_BANDS = (14, 30, 60, 120, 240, 480)     # days since first studied, for "around the same time"
MEM_MIN = 20                                # review cards a topic needs for its stability
MEM_CLIP = 1.6                              # a card counts at most ×5 (e^1.6) above or below
MEM_SELF = 0.6                              # topic is this much of its own comparison: no number
GAPS = [(0, 1.5, tx("1d"), tx("1 day")), (1.5, 3.5, tx("2–3d"), tx("2–3 days")), (3.5, 7.5, tx("4–7d"), tx("4–7 days")),
        (7.5, 14.5, tx("1–2 wk"), tx("1–2 weeks")), (14.5, 30.5, tx("2–4 wk"), tx("2–4 weeks")),
        (30.5, 90.5, tx("1–3 mo"), tx("1–3 months")), (90.5, 1e9, tx("3 mo +"), tx("3+ months"))]
GAP_MIN = 30                # reviews before a gap gets a dot
_ASSESS = re.compile(r"^(exam|final|midterm|quiz|test|ospe|shelf|nbme)\b", re.I)

_get_config = lambda: {}
_write_config = None
_win = None
_setup_done = False
_range = "year"
_punch_mode = "cards"                       # When you study: "cards" or "focus"


def setup(get_config, write_config=None) -> None:
    global _get_config, _write_config, _setup_done
    _get_config, _write_config = get_config, write_config
    _setup_done = True
    from aqt import gui_hooks
    gui_hooks.profile_will_close.append(close)


def _ensure_setup() -> None:
    if not _setup_done:
        try:
            from . import _stats_view
            _stats_view()
        except Exception:
            pass


def available() -> bool:
    return AnkiWebView is not None


# ──────────────────────────────────────────────────────────────
# Data
# ──────────────────────────────────────────────────────────────
def _iso(v) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(str(v or ""))
    except ValueError:
        return None


def custom_end(cfg: dict, today: datetime.date) -> datetime.date:
    """The Custom range's last day: the date you picked (never after today), else today
    ("until now")."""
    d = _iso(cfg.get("stats_custom_end"))
    return min(d, today) if d else today


def custom_until_now(cfg: dict, today: datetime.date) -> bool:
    d = _iso(cfg.get("stats_custom_end"))
    return d is None or d >= today


def custom_start(cfg: dict, today: datetime.date) -> datetime.date:
    """The Custom range's first day: the date you picked (never after its last day), else
    CUSTOM_DEFAULT_DAYS days back."""
    end = custom_end(cfg, today)
    d = _iso(cfg.get("stats_custom_start"))
    return min(d, end) if d else end - datetime.timedelta(days=CUSTOM_DEFAULT_DAYS - 1)


def _custom_step(days: int) -> int:
    """Days per bar for a Custom range that long, like the fixed ranges near its length."""
    return 1 if days <= 45 else 2 if days <= 120 else 7 if days <= 400 else 0


def _zoom_bounds(start: datetime.date, end: datetime.date, lo: datetime.date | None,
                 hi: datetime.date | None, today: datetime.date) -> tuple[datetime.date, datetime.date]:
    """Target [start, end] for zooming into a bar: keep week+ bars exact; expand narrower bars
    (e.g. 2-day bars or clipped edge bars) to ZOOM_TARGET_DAYS daily columns within [lo, hi]."""
    if start > end:
        start, end = end, start
    start, end = min(start, today), min(end, today)
    span = (end - start).days + 1
    if span >= ZOOM_MIN_SPAN:
        return start, end
    bound_hi = max(end, min(hi, today) if hi is not None else today)
    bound_lo = min(lo, start) if lo is not None else None
    pad = ZOOM_TARGET_DAYS - span
    before = pad // 2
    after = pad - before
    z_start = start - datetime.timedelta(days=before)
    z_end = end + datetime.timedelta(days=after)
    if z_end > bound_hi:
        shift = (z_end - bound_hi).days
        z_end = bound_hi
        z_start -= datetime.timedelta(days=shift)
    if bound_lo is not None and z_start < bound_lo:
        shift = (bound_lo - z_start).days
        z_start = bound_lo
        z_end = min(bound_hi, z_end + datetime.timedelta(days=shift))
    return z_start, z_end


def _zoom_out_label(prev_rng: str | None) -> str:
    """Button/menu label when zoomed in, naming the view zoom-out returns to."""
    name = RANGES.get(prev_rng) or (tx("Custom") if prev_rng == "custom" else None)
    return tx("Back to {name}", name=name) if name else tx("Zoom out")


def _tail_days(rng: str, span: int) -> int:
    if rng in ("custom", "active"):
        return 7 if span <= 45 else 28 if span <= 400 else 90
    return TAIL_DAYS[rng]


def _step(rng: str, today: datetime.date, first: datetime.date) -> int:
    """Days per bar: daily for 7 and 30 days, every 2 days for 3 months, weekly for a year;
    0 = calendar months for all time. Custom: by its length (first = its start)."""
    if rng in ("custom", "active"):
        return _custom_step((today - first).days + 1)
    return {"week": 1, "month": 1, "quarter": 2, "year": 7}.get(rng, 0)


def _span(s: datetime.date, e: datetime.date) -> str:
    if s == e:
        return lang.short_day(s, weekday=True)
    if s.month == e.month and lang.code == "en":
        return f"{lang.short_day(s)} – {e.day}"
    return f"{lang.short_day(s)} – {lang.short_day(e)}"


def _buckets(rng: str, today: datetime.date, first: datetime.date) -> tuple:
    """([(start, end, name, tick)] oldest first, days per bar). For Custom, first is the
    range's start: the oldest bar is cut to begin there."""
    step = _step(rng, today, first)
    out = []
    if step:
        if rng in ("custom", "active"):
            count = -(-((today - first).days + 1) // step)
        else:
            count = {"week": 7, "month": 30, "quarter": 46, "year": 52}[rng]
        prev = None
        for k in range(count - 1, -1, -1):
            e = today - datetime.timedelta(days=step * k)
            s = e - datetime.timedelta(days=step - 1)
            if rng in ("custom", "active"):
                s = max(s, first)
            if count <= 7 and step == 1:          # 7 days: each bar its weekday
                tick = lang.day_name(e, True)
            elif step < 7:          # a date every 7 bars: weekly for daily bars, fortnightly for 2-day ones
                tick = lang.short_day(e) if k % 7 == 0 and k < count - 1 else ""
            else:
                tick = "" if prev is None or e.month == prev else lang.month(e, True)
                prev = e.month
            out.append((s, e, _span(s, e), tick))
        return out, step
    y, m = first.year, first.month
    months = (today.year - y) * 12 + today.month - m + 1
    for _ in range(months):
        s = max(datetime.date(y, m, 1), first)
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        e = min(today, datetime.date(ny, nm, 1) - datetime.timedelta(days=1))
        tick = str(y) if m == 1 else ""
        out.append((s, e, f"{y}年{m}月" if lang.code == "zh" else f"{lang.month(datetime.date(y, m, 1), True)} {y}", tick if out else ""))
        y, m = ny, nm
    return out, 0


def _grouper(cfg: dict, decks: dict, all_tags: dict):
    """(mode, fn(tags, did) -> (key, label, sub, rest) | None); mode is "tag", "anking" or "deck".
    all_tags is {tags: reviews} over the cards in scope.
    rest is the path below the topic (raw tag parts or subdeck names), for expanding its row."""
    prefix = [p.lower() for p in str(cfg.get("day_topic_tag", "") or "").strip().strip(":").split("::") if p]
    if prefix:
        n = len(prefix)
        level = int(cfg.get("stats_topic_level", 0) or 0) or min(2, max(1, int(cfg.get("day_topic_level", 1) or 1)))

        def by_tag(tags, did):
            for t in sorted(tags.split()):
                parts = t.split("::")
                if len(parts) <= n or [p.lower() for p in parts[:n]] != prefix:
                    continue
                sub = parts[n:n + level]
                if not sub[0][:1].isalnum():
                    continue                    # "(✏️)-Tagged-by-…" and such
                if len(sub) > 1 and _ASSESS.match(day_view._tidy(sub[-1])):
                    sub = sub[:-1]
                return (tuple(p.lower() for p in sub), day_view._tidy(sub[-1]),
                        day_view._tidy(sub[-2]) if len(sub) > 1 else "", tuple(parts[n + len(sub):]))
            return None
        return "tag", by_tag
    # AnKing systems only when cards carrying them get most of your reviews; a few AnKing
    # cards in your own decks shouldn't stand in for all of them
    with_ak = sum(n for tags, n in all_tags.items() if any(day_view._ANKING_SYSTEM.match(t) for t in tags.split()))
    if with_ak and 2 * with_ak >= sum(all_tags.values()):
        def by_system(tags, did):
            for t in tags.split():
                m = day_view._ANKING_SYSTEM.match(t)
                if m:
                    return (m.group(1).lower(), day_view._tidy(m.group(1)), "", tuple(t.split("::")[3:]))
            return None
        return "anking", by_system

    def by_deck(tags, did):
        parts = decks.get(did, "").split("::")
        if len(parts) > 1:
            return (parts[1].lower(), parts[1], parts[0], tuple(parts[2:]))
        return (parts[0].lower(), parts[0], "", ()) if parts[0] else None
    return "deck", by_deck


def _focus(xs: list) -> float | None:
    return sum(1 for x in xs if x <= E.LOCK_SD) / len(xs) if len(xs) >= E.LOCK_MIN else None


def collect(rng: str, deck_ids, cfg: dict, m, path: str, ro: int, today_args=None) -> dict:
    """Everything the page shows. Runs in the background: no mw.col here.
    today_args = (day cutoff, focus-log index, away_is_lookup, reading_counts), for today's
    focus (the model's numbers stop at yesterday). Below, "today" is the range's last day:
    for a Custom range that ends earlier, answers after it are left out everywhere."""
    now_day = (datetime.datetime.now() - datetime.timedelta(hours=ro)).date()
    today = custom_end(cfg, now_day) if rng == "custom" else now_day
    exclude_new = bool(cfg.get("exclude_new_cards_from_retention", False))
    dsql = day_view._deck_sql(deck_ids)
    conn = E.connect(path)
    try:
        rows = conn.execute("SELECT r.id, r.cid, r.ease, r.time, r.type, r.ivl FROM revlog r "
                            f"JOIN cards c ON c.id = r.cid WHERE r.type < 4{dsql} ORDER BY r.cid, r.id").fetchall()
        cards = conn.execute(f"SELECT c.id, n.tags, c.did, c.ivl, c.type, c.queue, c.data FROM cards c JOIN notes n ON n.id = c.nid "
                             f"WHERE 1{dsql}").fetchall()
        decks = {int(i): str(n).replace("\x1f", "::") for i, n in conn.execute("SELECT id, name FROM decks")}
    finally:
        conn.close()
    if not rows:
        return {"empty": True, "rng": rng}

    day_of = lambda rid: datetime.date.fromtimestamp(rid / 1000 - ro * 3600)
    first_day = min(day_of(min(r[0] for r in rows)), now_day)
    if rng == "active":
        today = max(first_day, min(day_of(max(r[0] for r in rows)), now_day))
    B, step = _buckets(rng, today, custom_start(cfg, today) if rng == "custom" else first_day)
    nb = len(B)
    lo_day = B[0][0]
    starts = [b[0] for b in B]
    span = (today - lo_day).days + 1
    tail_lo = today - datetime.timedelta(days=_tail_days(rng, span) - 1)
    week = rng == "week"
    prev_lo = lo_day - datetime.timedelta(days=7)      # 7 days: the week before, for comparison
    prev_rids = set()

    revs = collections.Counter(r[1] for r in rows)
    tag_revs = collections.Counter()
    for c in cards:
        tag_revs[c[1]] += revs[c[0]]
    mode, group_of = _grouper(cfg, decks, tag_revs)
    gcache, card_group, card_ivl, card_mem, card_nodes = {}, {}, {}, {}, {}
    for cid, tags, did, ivl, ctype, queue, cdata in cards:
        k = (tags, did)
        if k not in gcache:
            g = group_of(tags, did)
            below = []                      # (node key, label) for each level below the topic
            if g is not None:
                for i, part in enumerate(g[3]):
                    label = day_view._tidy(part)
                    if not label:
                        break
                    below.append(((g[0],) + tuple(q.lower() for q in g[3][:i + 1]), label))
            gcache[k] = (g, below)
        card_group[cid], card_nodes[cid] = gcache[k]
        card_ivl[cid] = ivl
        if ctype == 2 and queue >= 0 and ivl > 0:
            try:
                stab = float(json.loads(cdata).get("s") or 0) if cdata else 0.0
            except (ValueError, TypeError, AttributeError):
                stab = 0.0
            card_mem[cid] = (stab, ivl)

    def bucket(d):
        return bisect.bisect_right(starts, d) - 1

    kinds = [[0, 0, 0] for _ in range(nb)]          # review, new + learning, relearn
    firsts = [0] * nb                               # first views, grouped or not
    ms_b = [0] * nb
    times_b = [[] for _ in range(nb)]
    ret_b = [[0, 0] for _ in range(nb)]
    days_seen = set()
    punch = [[[0, 0, 0, 0] for _ in range(24)] for _ in range(7)]   # answers, retention rows, passed, ms
    gaps = [[0, 0] for _ in GAPS]
    growth_diff = [[0, 0, 0] for _ in range(nb)]     # learning, young, mature: changes in each bucket
    groups, nodes = {}, {}
    again, seen = {}, {}
    rid_bucket = {}
    tot = {"n": 0, "ms": 0, "rn": 0, "rp": 0, "new": 0}
    tail = {"rn": 0, "rp": 0}
    prev = {"n": 0, "rn": 0, "rp": 0}

    first_seen = {}
    prev_cid, fid, prev_rid, state = None, 0, 0, -1
    for rid, cid, ease, ms, rtype, ivl in rows:
        d = day_of(rid)
        if cid != prev_cid:
            prev_cid, fid, prev_rid, state = cid, rid, 0, -1
            first_seen[cid] = d
        new_state = 2 if ivl >= MATURE else (1 if ivl > 0 else 0)
        if new_state != state and d <= today:
            k = max(0, bucket(d))
            if state >= 0:
                growth_diff[k][state] -= 1
            growth_diff[k][new_state] += 1
            state = new_state
        if week and prev_lo <= d < lo_day:
            prev_rids.add(rid)
            prev["n"] += 1
            if not ((rid == fid and rtype == 0) or (exclude_new and rtype == 0)):
                prev["rn"] += 1
                prev["rp"] += ease > 1
        if lo_day <= d <= today:
            k = bucket(d)
            first_view = rid == fid and rtype == 0
            firsts[k] += first_view
            kinds[k][0 if rtype in (1, 3) else (2 if rtype == 2 else 1)] += 1
            ms = min(ms, 60000)
            ms_b[k] += ms
            times_b[k].append(ms)
            days_seen.add(d)
            tot["n"] += 1
            tot["ms"] += ms
            tot["new"] += first_view
            rid_bucket[rid] = k
            t = datetime.datetime.fromtimestamp(rid / 1000)
            cell = punch[d.weekday()][t.hour]
            cell[0] += 1
            cell[3] += ms
            g = card_group.get(cid)
            if g is not None:
                gr = groups.get(g[0])
                if gr is None:
                    gr = groups[g[0]] = {"label": g[1], "sub": g[2], "n": 0, "ms": 0, "rn": 0, "rp": 0,
                                         "vol": [0] * nb, "nw": [0] * nb}
                gr["n"] += 1
                gr["ms"] += ms
                gr["vol"][k] += 1
                gr["nw"][k] += first_view
                nds = []
                for nk, label in card_nodes[cid]:
                    nd = nodes.get(nk)
                    if nd is None:
                        nd = nodes[nk] = {"label": label, "n": 0, "ms": 0, "rn": 0, "rp": 0, "vol": [0] * nb}
                    nd["n"] += 1
                    nd["ms"] += ms
                    nd["vol"][k] += 1
                    nds.append(nd)
            counted = not (first_view or (exclude_new and rtype == 0))
            if counted:
                ok = ease > 1
                ret_b[k][0] += 1
                ret_b[k][1] += ok
                tot["rn"] += 1
                tot["rp"] += ok
                cell[1] += 1
                cell[2] += ok
                if d >= tail_lo:
                    tail["rn"] += 1
                    tail["rp"] += ok
                if g is not None:
                    gr["rn"] += 1
                    gr["rp"] += ok
                    for nd in nds:
                        nd["rn"] += 1
                        nd["rp"] += ok
                seen[cid] = seen.get(cid, 0) + 1
                if not ok:
                    again[cid] = again.get(cid, 0) + 1
            if rtype == 1 and prev_rid:
                el = (rid - prev_rid) / 86400000
                for j, (g_lo, g_hi, _, _) in enumerate(GAPS):
                    if g_lo <= el < g_hi:
                        gaps[j][0] += 1
                        gaps[j][1] += ease > 1
                        break
        prev_rid = rid

    # Focus: the model's per-answer numbers (its last HISTORY_DAYS), then today's so far
    focus_b = [[] for _ in range(nb)]
    all_x, tail_x, prev_x = [], [], []
    punch_f = [[[0, 0] for _ in range(24)] for _ in range(7)]      # answers scored, focused
    if m is not None:
        pairs = [(rid, x) for rids, xs in m.lock_answers.values() for rid, x in zip(rids, xs)]
        if today_args is not None:
            try:
                conn = E.connect(path)
                try:
                    pairs += [(rid, float("nan") if x is None else x)
                              for rid, x, _row in E.today_focus(m, conn, *today_args)]
                finally:
                    conn.close()
            except Exception:
                pass
        done = set()
        for rid, x in pairs:
            if rid in done or math.isnan(x):
                continue
            done.add(rid)
            if rid in prev_rids:
                prev_x.append(x)
                continue
            k = rid_bucket.get(rid)
            if k is None:
                continue
            focus_b[k].append(x)
            all_x.append(x)
            d = day_of(rid)
            if d >= tail_lo:
                tail_x.append(x)
            cell = punch_f[d.weekday()][datetime.datetime.fromtimestamp(rid / 1000).hour]
            cell[0] += 1
            cell[1] += x <= E.LOCK_SD

    run = best = 0
    d = lo_day
    while d <= today:
        run = run + 1 if d in days_seen else 0
        best = max(best, run)
        d += datetime.timedelta(days=1)

    growth, cum = [], [0, 0, 0]
    for k in range(nb):
        cum = [c + g for c, g in zip(cum, growth_diff[k])]
        growth.append({"learning": cum[0], "young": cum[1], "mature": cum[2]})

    sizes = {}
    for cid, cg in card_group.items():
        if cg is not None:
            mature = card_ivl[cid] >= MATURE
            for key in [cg[0]] + [nk for nk, _ in card_nodes[cid] if nk in nodes]:
                sz = sizes.setdefault(key, [0, 0])
                sz[0] += 1
                sz[1] += mature
    # Stability by topic: each review card's FSRS stability (its interval without FSRS) against
    # your cards first studied around the same time, so a newer topic isn't low just for being
    # new. A topic's number averages its cards on a log scale (capped, centered on the average
    # card that age), so the cards you forgot count: a median misses them in young topics, where
    # most cards have the same few Good answers and so the same stability.
    use_s = len(card_mem) > 0 and 2 * sum(1 for st, _ in card_mem.values() if st > 0) >= len(card_mem)
    pool = []
    for cid, (st, ivl) in card_mem.items():
        v, f = (st if use_s else ivl), first_seen.get(cid)
        if v > 0 and f is not None:
            pool.append((cid, bisect.bisect_left(MEM_BANDS, (today - f).days), v))
    by_band = {}
    for _, b, v in pool:
        by_band.setdefault(b, []).append(v)
    band_med = {b: statistics.median(vs) for b, vs in by_band.items()}
    clip = lambda x: max(-MEM_CLIP, min(MEM_CLIP, x))
    band_mid = {b: statistics.fmean(clip(math.log(v / band_med[b])) for v in vs) for b, vs in by_band.items()}
    mem = {}
    for cid, b, v in pool:
        g = card_group.get(cid)
        if g is not None:
            x = clip(math.log(v / band_med[b])) - band_mid[b]
            for key in [g[0]] + [nk for nk, _ in card_nodes[cid] if nk in nodes]:
                mem.setdefault(key, []).append((x, v, b))

    def stability(mm):
        """(ratio vs same-age cards, median days, compared mostly with itself)"""
        if len(mm) < MEM_MIN:
            return None, None, False
        mine = {}
        for _, _, b in mm:
            mine[b] = mine.get(b, 0) + 1
        self_share = sum(n * n / len(by_band[b]) for b, n in mine.items()) / len(mm)
        if self_share > MEM_SELF:
            return None, statistics.median(v for _, v, _ in mm), True
        return math.exp(statistics.fmean(x for x, _, _ in mm)), statistics.median(v for _, v, _ in mm), False

    def row(key, g):
        n_cards, mature = sizes.get(key, (0, 0))
        rel, days, alone = stability(mem.get(key, []))
        return {"label": g["label"], "n": g["n"], "hours": g["ms"] / 3.6e6,
                "ret": g["rp"] / g["rn"] if g["rn"] else None, "cards": n_cards,
                "mature": mature / n_cards if n_cards else None, "vol": g["vol"],
                "mem": rel, "mem_days": days, "mem_alone": alone}

    kids_of = {}
    for nk in nodes:
        kids_of.setdefault(nk[:-1], []).append(nk)

    def kids(parent):
        out = []
        for nk in sorted(kids_of.get(parent, []), key=lambda c: -nodes[c]["n"]):
            r = row(nk, nodes[nk])
            r["kids"] = kids(nk)
            out.append(r)
        # a lone child ("Lecture › Class Content") adds nothing to open: skip that level
        return out[0]["kids"] if len(out) == 1 else out

    topics = []
    for key, g in sorted(groups.items(), key=lambda kv: -kv[1]["n"]):
        t = row(key, g)
        t.update(sub=g["sub"], nw=g["nw"], kids=kids((key,)))
        topics.append(t)
    # one deck, no tags (or one group with nearly everything): topics say nothing, so leave them out
    solo = not topics or topics[0]["n"] >= 0.9 * sum(t["n"] for t in topics)
    if solo:
        topics = []

    hard = []
    top = sorted(again.items(), key=lambda kv: (-kv[1], -seen.get(kv[0], 0)))[:HARD_MAX]
    if top:
        conn = E.connect(path)
        try:
            text = {cid: day_view._card_text(sfld, flds) for cid, sfld, flds in conn.execute(
                "SELECT c.id, n.sfld, n.flds FROM cards c JOIN notes n ON n.id = c.nid "
                f"WHERE c.id IN ({','.join(str(int(c)) for c, _ in top)})")}
        finally:
            conn.close()
        for cid, k in top:
            g = card_group.get(cid)
            hard.append({"cid": cid, "again": k, "seen": seen.get(cid, 0), "text": text.get(cid, ""),
                         "ivl": card_ivl.get(cid, 0), "topic": g[1] if g else ""})

    lo, hi = m.lock_range if m is not None else (0.6, 0.85)
    return {
        "rng": rng, "step": step, "bridge": {1: 3, 2: 2}.get(step, 1), "mode": mode, "lo": lo_day.isoformat(), "hi": today.isoformat(),
        "has_focus": m is not None,
        "tiles": {"n": tot["n"], "hours": tot["ms"] / 3.6e6, "span": span, "days": len(days_seen),
                  "streak": best, "new": tot["new"],
                  "ret": tot["rp"] / tot["rn"] if tot["rn"] else None,
                  "tail_ret": tail["rp"] / tail["rn"] if tail["rn"] else None,
                  "focus": _focus(all_x), "tail_focus": _focus(tail_x), "tail_days": _tail_days(rng, span),
                  "prev": {"n": prev["n"], "ret": prev["rp"] / prev["rn"] if prev["rn"] else None,
                           "focus": _focus(prev_x)} if week else None,
                  "focus_lo": lo, "focus_hi": hi},
        "buckets": [{"name": B[k][2], "tick": B[k][3], "s": B[k][0].isoformat(), "e": B[k][1].isoformat(),
                     "rev": kinds[k][0], "new": kinds[k][1], "bad": kinds[k][2],
                     "ret": ret_b[k][1] / ret_b[k][0] if ret_b[k][0] >= 20 else None,
                     "focus": _focus(focus_b[k]),
                     "spc": statistics.median(times_b[k]) / 1000 if times_b[k] else None,
                     "hours": ms_b[k] / 3.6e6, "nw": firsts[k]} for k in range(nb)],
        "punch": punch, "punch_f": punch_f, "ro": ro,
        "gaps": [{"short": s, "long": l, "n": n, "ret": p / n if n >= GAP_MIN else None}
                 for (_, _, s, l), (n, p) in zip(GAPS, gaps)],
        "growth": growth, "topics": topics, "solo": solo, "mem_kind": tx("Stability") if use_s else tx("Interval"), "hard": hard,
    }


def _span_card_ids(path: str, deck_ids, ro: int, start: datetime.date, end: datetime.date) -> list[int]:
    """Distinct card IDs with a real review (type < 4) on rollover-adjusted days in [start, end]."""
    if end < start:
        return []
    lo_ms = int((datetime.datetime(start.year, start.month, start.day).timestamp() + ro * 3600) * 1000)
    end_next = end + datetime.timedelta(days=1)
    hi_ms = int((datetime.datetime(end_next.year, end_next.month, end_next.day).timestamp() + ro * 3600) * 1000)
    dsql = day_view._deck_sql(deck_ids)
    conn = E.connect(path)
    try:
        return [int(r[0]) for r in conn.execute(
            f"SELECT DISTINCT r.cid FROM revlog r JOIN cards c ON c.id = r.cid "
            f"WHERE r.type < 4 AND r.id >= ? AND r.id < ?{dsql} ORDER BY r.cid",
            (lo_ms, hi_ms),
        ).fetchall()]
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────
# Page
# ──────────────────────────────────────────────────────────────
_JS = r"""
var D = %DATA%, C = D.colors, B = D.buckets, N = B.length;
var tip = document.getElementById('tip');
var ctx = document.getElementById('ctx');
function closeCtx() { if (ctx) { ctx.style.display = 'none'; ctx.setAttribute('aria-hidden', 'true'); } }
function ctxOpen() { return !!(ctx && ctx.style.display === 'block'); }
var cancelDrag = null;
function showTip(e, h) { tip.innerHTML = h; tip.style.display = 'block';
  var w = tip.offsetWidth, ht = tip.offsetHeight, x = e.clientX + 14, y = e.clientY + 14;
  if (x + w > innerWidth - 8) x = e.clientX - w - 14; if (y + ht > innerHeight - 8) y = e.clientY - ht - 14;
  tip.style.left = x + 'px'; tip.style.top = y + 'px'; }
function hideTip() { tip.style.display = 'none'; }
function hover(svg, sel, fn, leave) {
  svg.querySelectorAll(sel).forEach(function (el) {
    el.addEventListener('mousemove', function (e) { fn(el, e); });
    el.addEventListener('mouseleave', function () { hideTip(); if (leave) leave(); });
  });
}
var f0 = function (n) { return Math.round(n).toLocaleString(__NL__ || 'en-US'); };
var pct = function (v, d) { return v == null ? '–' : (v * 100).toFixed(d || 0).replace('.', __DP__) + '%'; };
var dot = function (c, o) { return '<i style="background:' + c + (o ? ';opacity:' + o : '') + '"></i>'; };
var shortName = function (t) { return t.label.replace(/\s+block$/i, ''); };
function tick(x, y, t, right, w) {     // a date under the chart, kept inside its right edge
  if (w > 40) return '<text x="' + (x + w / 2) + '" y="' + y + '" class="tk" text-anchor="middle">' + t + '</text>';
  var end = x + t.length * 6 > right;
  return '<text x="' + (end ? right : x) + '" y="' + y + '" class="tk"' + (end ? ' text-anchor="end"' : '') + '>' + t + '</text>';
}
function nice(lo, hi, steps, most) {    // at most `most` (3) gridlines inside [lo, hi]
  for (var i = 0; i < steps.length; i++) {
    var s = steps[i], a = Math.ceil(lo / s) * s, out = [];
    for (var v = a; v <= hi + 1e-9; v += s) out.push(+v.toFixed(4));
    if (out.length <= (most || 3)) return out;
  }
  return [lo, hi];
}

// ---- each day / week / month
(function () {
  var VW = 840, L = 46, R = 8, PW = VW - L - R, bw = PW / N, x = function (i) { return L + i * bw; };
  var barDays = function (b) {
    return Math.round((new Date(b.e + 'T00:00:00Z') - new Date(b.s + 'T00:00:00Z')) / 86400000) + 1;
  };
  var s = '', y0 = 4;
  // what you were adding: every topic with a real share of new cards, packed into lanes
  var tot = B.map(function (b) { return b.nw; });        // all new cards, tagged or not
  var win = function (a, i) { return (a[i - 1] || 0) + a[i] + (a[i + 1] || 0); };
  var busy = tot.filter(function (v) { return v; }).sort(function (p, q) { return p - q; });
  var typical = busy[Math.floor(busy.length / 2)] || 0, runs = [];
  D.topics.forEach(function (t) {
    var on = t.nw.map(function (_, i) { var v = win(t.nw, i); return v > 0 && v >= 0.2 * win(tot, i) && v >= 0.25 * typical; });
    var bridge = D.bridge;                            // fill short gaps inside a run
    for (var i = 1; i < N; i++) if (!on[i] && on[i - 1]) {
      var j = i; while (j < N && !on[j] && j - i < bridge) j++;
      if (j < N && on[j]) for (var q = i; q < j; q++) on[q] = true;
    }
    var st = -1;
    for (var i = 0; i <= N; i++) {
      if (i < N && on[i]) { if (st < 0) st = i; }
      else if (st >= 0) {
        if (i - st >= 2) runs.push({t: t, start: st, end: i - 1, n: t.nw.slice(st, i).reduce(function (p, q) { return p + q; }, 0)});
        st = -1;
      }
    }
  });
  runs.sort(function (p, q) { return p.start - q.start || q.n - p.n; });
  // Each topic is a tag over exactly the weeks you added cards from it, its name inside;
  // a name too long for its tag is cut short with "…" (hover shows it whole). Rows are
  // packed so tags never overlap, up to 4 rows.
  var LH = 15, LG = 3, CW = 5.9, lanes = [];
  var free = function (k, a, b) { return (lanes[k] || []).every(function (o) { return b + 2 <= o[0] || a >= o[1] + 2; }); };
  runs.forEach(function (r) {
    var x0 = x(r.start) + 1, w = Math.max(4, (r.end - r.start + 1) * bw - 2);
    for (var k = 0; k < 4; k++) {
      if (free(k, x0, x0 + w)) { (lanes[k] = lanes[k] || []).push([x0, x0 + w]); r.lane = k; r.x0 = x0; r.w = w; break; }
    }
  });
  var fitName = function (t, w) {
    var n = Math.floor((w - 10) / CW);
    if (t.length <= n) return t;
    return n >= 3 ? t.slice(0, n - 1).replace(/[\s&]+$/, '') + '…' : '';
  };
  if (lanes.length) s += '<text x="' + (L - 8) + '" y="' + (y0 + 11) + '" class="lab" text-anchor="end">' + TX("NEW|a row of new cards") + '</text>';
  runs.forEach(function (r, ri) {
    if (r.lane == null) return;
    var ly = y0 + r.lane * (LH + LG), label = fitName(shortName(r.t), r.w);
    s += '<g data-run="' + ri + '"><rect x="' + r.x0 + '" y="' + ly + '" width="' + r.w + '" height="' + LH + '" rx="5" class="lane"/>' +
         (label ? '<text x="' + (r.x0 + r.w / 2) + '" y="' + (ly + 10.8) + '" text-anchor="middle" class="lanet">' + label + '</text>' : '') + '</g>';
  });
  var yy = y0 + lanes.length * (LH + LG);
  if (lanes.length) y0 = yy - LG + 8;
  var RB = y0 - 6;
  // answers, stacked
  var BH = 150, max = Math.max.apply(null, B.map(function (b) { return b.rev + b.new + b.bad; })) || 1;
  var step = nice(0, max, [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000]);
  var top = Math.max(max, step[step.length - 1]);
  var by = function (v) { return y0 + BH - v / top * BH; };
  var lab = function (v) { return v >= 1000 ? (v / 1000) + 'k' : v; };
  step.forEach(function (v) {
    s += '<line x1="' + L + '" x2="' + (VW - R) + '" y1="' + by(v) + '" y2="' + by(v) + '" class="grid"/>' +
         '<text x="' + (L - 8) + '" y="' + (by(v) + 3.5) + '" class="tk" text-anchor="end">' + lab(v) + '</text>';
  });
  var gap = Math.max(bw > 6 ? 1.5 : 0.5, (bw - 56) / 2);      // 7 days: bars at most 56 wide
  B.forEach(function (b, i) {
    var segs = [[b.rev, C.reviews], [b.new, C.new], [b.bad, C.forgot]], acc = 0, bx = x(i) + gap, ww = bw - 2 * gap;
    segs.forEach(function (sg, j) {
      var v = sg[0]; if (!v) return;
      var h = v / top * BH, yy = by(acc + v), isTop = segs.slice(j + 1).every(function (q) { return !q[0]; });
      var g = acc ? 1 : 0, rr = Math.min(3, ww / 2, h);
      s += isTop ? '<path d="M' + bx + ',' + (yy + h - g) + ' V' + (yy + rr) + ' q0,-' + rr + ' ' + rr + ',-' + rr + ' h' + (ww - 2 * rr) +
                   ' q' + rr + ',0 ' + rr + ',' + rr + ' V' + (yy + h - g) + ' Z" fill="' + sg[1] + '"/>'
                 : '<rect x="' + bx + '" y="' + (yy + 1) + '" width="' + ww + '" height="' + Math.max(0, h - 1 - g) + '" fill="' + sg[1] + '"/>';
      acc += v;
    });
  });
  y0 += BH + 22;
  B.forEach(function (b, i) { if (b.tick) s += tick(x(i), y0 - 4, b.tick, VW - R, bw); });
  var H = y0;
  s += '<line id="xh" y1="' + RB + '" y2="' + (H - 14) + '" class="xh" style="display:none"/>';
  s += '<rect id="brush" y="' + RB + '" height="' + (H - 12 - RB) + '" rx="3" class="brush" style="display:none;pointer-events:none"/>';
  B.forEach(function (b, i) { s += '<rect x="' + x(i) + '" y="' + RB + '" width="' + bw + '" height="' + (H - 12 - RB) + '" fill="transparent" data-i="' + i + '"/>'; });
  var svg = document.getElementById('buckets');
  svg.setAttribute('viewBox', '0 0 ' + VW + ' ' + H); svg.innerHTML = s;
  var xh = svg.querySelector('#xh');
  var brush = svg.querySelector('#brush'), dragStart = -1, dragCur = -1, dragging = false;
  cancelDrag = function () { if (dragStart < 0) return false; var was = dragging; dragStart = -1; dragCur = -1; dragging = false; brush.style.display = 'none'; if (was) hideTip(); return was; };
  hover(svg, '[data-run]', function (el, e) {
    var r = runs[+el.dataset.run];
    showTip(e, '<b>' + r.t.label + '</b>' + (r.t.sub ? ' · ' + r.t.sub : '') + '<br>' + B[r.start].name.split(' – ')[0] +
      ' – ' + (B[r.end].name.split(' – ')[1] || B[r.end].name) + '<br>' + TX("{n} new cards").replace('{n}', f0(r.n)));
  });
  hover(svg, 'rect[data-i]', function (el, e) {
    if (ctxOpen() || dragging) return;
    var i = +el.dataset.i, b = B[i], cx = x(i) + bw / 2;
    xh.setAttribute('x1', cx); xh.setAttribute('x2', cx); xh.style.display = '';
    var h = '<b>' + b.name + '</b><br>' + dot(C.reviews) + TX("Reviews") + ' ' + f0(b.rev) + '<br>' + dot(C.new) + TX("New &amp; learning") + ' ' +
      f0(b.new) + '<br>' + dot(C.forgot) + TX("Forgot|reviews on a day") + ' ' + f0(b.bad) + '<br>' + TX("Retention") + ' ' + pct(b.ret, 1);
    if (D.has_focus) h += ' · ' + TX("Focus") + ' ' + pct(b.focus);
    if (b.spc != null) h += '<br>' + TX("{n} s a card").replace('{n}', b.spc.toFixed(1).replace('.', __DP__)) + ' · ' + (b.hours < 1 ? TX("{n} min").replace('{n}', Math.round(b.hours * 60)) : TX("{n} h").replace('{n}', b.hours.toFixed(1)));
    h += '<br><span style="opacity:.65">' + (b.s === b.e ? TX("Double-click for details · Right-click for options") : TX("Double-click to zoom · Right-click for options")) + '</span>';
    showTip(e, h);
  }, function () { xh.style.display = 'none'; });
  svg.addEventListener('mousedown', function (e) {
    if (e.button !== 0 || ctxOpen()) return;
    var el = e.target.closest('rect[data-i]');
    if (!el) return;
    e.preventDefault();
    dragStart = dragCur = +el.dataset.i;
    dragging = false;
  });
  svg.addEventListener('mousemove', function (e) {
    if (dragStart < 0) return;
    var el = e.target.closest('rect[data-i]');
    if (!el) return;
    var i = +el.dataset.i;
    if (i !== dragStart) dragging = true;
    if (!dragging) return;
    dragCur = i;
    var a = Math.min(dragStart, dragCur), c = Math.max(dragStart, dragCur);
    brush.setAttribute('x', x(a));
    brush.setAttribute('width', (c - a + 1) * bw);
    brush.style.display = '';
    xh.style.display = 'none';
    var spanName = B[a].name.split(' – ')[0] + ' – ' + (B[c].name.split(' – ')[1] || B[c].name);
    showTip(e, '<b>' + spanName + '</b>');
  });
  window.addEventListener('mouseup', function () {
    if (dragStart < 0) return;
    var a = Math.min(dragStart, dragCur), c = Math.max(dragStart, dragCur), wasDrag = dragging;
    dragStart = -1; dragCur = -1; dragging = false;
    brush.style.display = 'none';
    if (wasDrag && a !== c) {
      hideTip(); closeCtx();
      pycmd('stats:brush:' + B[a].s + ':' + B[c].e);
    }
  });
  svg.addEventListener('dblclick', function (e) {
    var el = e.target.closest('rect[data-i]');
    if (!el) return;
    hideTip(); closeCtx();
    var b = B[+el.dataset.i];
    if (b.s === b.e) pycmd('stats:day:' + b.s);
    else pycmd('stats:zoom:' + b.s + ':' + b.e);
  });
  svg.addEventListener('contextmenu', function (e) {
    var el = e.target.closest('rect[data-i]');
    if (!el) return;
    e.preventDefault(); hideTip(); xh.style.display = 'none';
    var b = B[+el.dataset.i];
    ctx.innerHTML = '';
    var cap = document.createElement('div');
    cap.className = 'ctx-cap';
    cap.textContent = b.name;
    ctx.appendChild(cap);
    function addItem(label, cmd, disabled) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'ctx-it';
      btn.setAttribute('role', 'menuitem');
      btn.textContent = label;
      btn.disabled = !!disabled;
      if (!disabled) {
        btn.dataset.cmd = cmd;
        btn.onclick = function () { closeCtx(); pycmd(cmd); };
      }
      ctx.appendChild(btn);
    }
    var isDay = b.s === b.e, isNarrow = !isDay && barDays(b) < 7;
    if (isDay) addItem(TX("Open Daily Details"), 'stats:day:' + b.s);
    else if (isNarrow) addItem(TX("Zoom to daily view"), 'stats:zoom:' + b.s + ':' + b.e);
    else addItem(TX("Zoom to this period"), 'stats:zoom:' + b.s + ':' + b.e);
    if (D.can_zoom_out) addItem(D.zoom_out_label || TX("Zoom out"), 'stats:zoom_out');
    addItem(TX("Set as start date"), 'stats:from:' + b.s);
    addItem(TX("Set as end date"), 'stats:to:' + b.e);
    var sep = document.createElement('div');
    sep.className = 'ctx-sep';
    sep.setAttribute('role', 'separator');
    ctx.appendChild(sep);
    addItem(TX("Open reviewed cards in Browser"), 'stats:browse_span:' + b.s + ':' + b.e, (b.rev + b.new + b.bad) === 0);
    if (isDay) addItem(TX("Edit day note"), 'stats:note:' + b.s);
    ctx.style.display = 'block';
    ctx.setAttribute('aria-hidden', 'false');
    var w = ctx.offsetWidth, h = ctx.offsetHeight;
    ctx.style.left = Math.max(8, Math.min(e.clientX, innerWidth - w - 8)) + 'px';
    ctx.style.top = (e.clientY + h > innerHeight - 8 ? Math.max(8, e.clientY - h) : Math.max(8, e.clientY)) + 'px';
  });
})();

// ---- when you study (weekday x hour, from the day's start): cards, or focus
(function () {
  var P = D.punch, PF = D.punch_f, FC = D.punch_fc, DAYS = TX("Mon Tue Wed Thu Fri Sat Sun").split(' '), D1 = TX("M T W T F S S").split(' '), H24 = TX("12|hours") === '24';
  var VW = 470, L = 30, cw = (VW - L - 4) / 24, ch = 17, top = 4;
  var hours = []; for (var j = 0; j < 24; j++) hours.push((j + D.ro) % 24);
  // Smooth dark-to-bright scale, placed by rank so every shade gets used (see themes.glow)
  var xs = []; P.forEach(function (row) { row.forEach(function (c) { if (c[0] > 0) xs.push(c[0]); }); });
  xs.sort(function (a, b) { return a - b; });
  var rankOf = function (v) {
    if (xs.length < 2) return 1;
    var lo = 0, hi = xs.length; while (lo < hi) { var m = (lo + hi) >> 1; if (xs[m] < v) lo = m + 1; else hi = m; }
    var a = lo; hi = xs.length; while (lo < hi) { var m2 = (lo + hi) >> 1; if (xs[m2] <= v) lo = m2 + 1; else hi = m2; }
    return ((a + lo - 1) / 2) / (xs.length - 1);
  };
  var hex = function (c) { return [1, 3, 5].map(function (i) { return parseInt(c.substr(i, 2), 16); }); };
  var G = C.glow.map(hex), mixc = function (a, b, t) {
    return 'rgb(' + a.map(function (x, i) { return Math.round(x + (b[i] - x) * t); }).join(',') + ')';
  };
  var glowAt = function (t) {     // the heatmap's scale, sampled in Python (themes.glow_lut)
    var x = Math.max(0, Math.min(1, t)) * (G.length - 1), i = Math.min(G.length - 2, Math.floor(x));
    return mixc(G[i], G[i + 1], x - i);
  };
  var lab = function (h) { return H24 ? h + TX("h|clock") : h === 0 ? '12a' : h === 12 ? '12p' : h < 12 ? h + 'a' : (h - 12) + 'p'; };
  var svg = document.getElementById('punch'), note = document.getElementById('punchnote');
  // busiest / most focused two hours (most focused: only hours with enough answers to say)
  var busy = '', calm = '', tot = 0, ftot = 0, best = 0, bh = 0, bf = -1, fh = 0;
  for (var h = 0; h < 24; h++) P.forEach(function (row, r) { tot += row[h][0]; ftot += PF[r][h][0]; });
  for (var h = 0; h < 24; h++) {
    var n = 0, fn = 0, fk = 0;
    P.forEach(function (row, r) { var h2 = (h + 1) % 24; n += row[h][0] + row[h2][0];
      fn += PF[r][h][0] + PF[r][h2][0]; fk += PF[r][h][1] + PF[r][h2][1]; });
    if (n > best) { best = n; bh = h; }
    if (fn >= Math.max(40, 0.03 * ftot) && fk / fn > bf) { bf = fk / fn; fh = h; }
  }
  if (tot) busy = TX("Busiest: {hours} · {pct} of cards").replace('{hours}', lab(bh) + '–' + lab((bh + 2) % 24)).replace('{pct}', pct(best / tot));
  if (bf >= 0) calm = TX("Most focused: ") + lab(fh) + '–' + lab((fh + 2) % 24) + ' · ' + pct(bf);
  function draw(mode) {
    var s = '', foc = mode === 'focus';
    DAYS.forEach(function (dn, r) {
      s += '<text x="' + (L - 6) + '" y="' + (top + r * ch + ch / 2 + 3.5) + '" class="tk" text-anchor="end">' + D1[r] + '</text>';
      hours.forEach(function (h, j) {
        var c = P[r][h], fill = foc ? (FC[r][h] || C.empty) : (c[0] ? glowAt(rankOf(c[0])) : C.empty);
        s += '<rect x="' + (L + j * cw + 1) + '" y="' + (top + r * ch + 1) + '" width="' + (cw - 2) + '" height="' + (ch - 2) +
             '" rx="3" fill="' + fill + '" data-r="' + r + '" data-h="' + h + '"/>';
      });
    });
    [0, 4, 8, 12, 16, 20].forEach(function (j) { s += '<text x="' + (L + j * cw) + '" y="' + (top + 7 * ch + 13) + '" class="tk">' + lab(hours[j]) + '</text>'; });
    svg.setAttribute('viewBox', '0 0 ' + VW + ' ' + (top + 7 * ch + 18)); svg.innerHTML = s;
    hover(svg, 'rect[data-r]', function (el, e) {
      var r = +el.dataset.r, h = +el.dataset.h, c = P[r][h], f = PF[r][h], t = '<b>' + DAYS[r] + ' ' + lab(h) + '–' + lab((h + 1) % 24) + '</b><br>';
      if (foc) showTip(e, t + (FC[r][h] ? TX("Focus") + ' ' + pct(f[1] / f[0]) + ' · ' + TX("{n} cards").replace('{n}', f0(f[0])) : f[0] ? TX("Too few cards ({n})").replace('{n}', f0(f[0])) : TX("No cards")));
      else showTip(e, t + TX("{n} cards").replace('{n}', f0(c[0])) +
        (c[0] ? '<br>' + TX("Retention") + ' ' + pct(c[1] ? c[2] / c[1] : null) + ' · ' + TX("{n} s a card").replace('{n}', (c[3] / c[0] / 1000).toFixed(1).replace('.', __DP__)) : ''));
    });
    note.textContent = foc ? calm : busy;
  }
  var mode = D.punch_mode;
  draw(mode);
  document.querySelectorAll('#pmode button').forEach(function (b) {
    b.onclick = function () {
      if (b.dataset.m === mode) return;
      mode = b.dataset.m; hideTip(); draw(mode);
      document.querySelectorAll('#pmode button').forEach(function (o) { o.classList.toggle('on', o === b); });
      pycmd('stats:punch:' + mode);
    };
  });
})();

// ---- remembered, by time since last seen
(function () {
  var M = D.gaps, VW = 330, L = 34, R = 10, top = 12, PH = 120;
  var vals = M.filter(function (m) { return m.ret != null; }).map(function (m) { return m.ret; });
  var svg = document.getElementById('gaps');
  if (!vals.length) { svg.parentNode.style.display = 'none'; return; }
  var lo = Math.min(0.8, Math.floor(Math.min.apply(null, vals) * 10) / 10), hi = 1;
  var xw = (VW - L - R) / M.length, y = function (v) { return top + PH - (v - lo) / (hi - lo) * PH; }, s = '';
  var ticks = [lo, (lo + hi) / 2, hi];
  ticks.forEach(function (t) {
    s += '<line x1="' + L + '" x2="' + (VW - R) + '" y1="' + y(t) + '" y2="' + y(t) + '" class="grid"/>' +
         '<text x="' + (L - 6) + '" y="' + (y(t) + 3.5) + '" class="tk" text-anchor="end">' + pct(t) + '</text>';
  });
  if (D.tiles.ret != null) s += '<line x1="' + L + '" x2="' + (VW - R) + '" y1="' + y(D.tiles.ret) + '" y2="' + y(D.tiles.ret) + '" class="ref"/>';
  M.forEach(function (m, i) {
    var cx = L + xw * i + xw / 2;
    s += '<text x="' + cx + '" y="' + (top + PH + 15) + '" class="tk" text-anchor="middle">' + m.short + '</text>';
    s += '<rect x="' + (L + xw * i) + '" y="0" width="' + xw + '" height="' + (top + PH + 20) + '" fill="transparent" data-i="' + i + '"/>';
    if (m.ret == null) return;
    s += '<line x1="' + cx + '" x2="' + cx + '" y1="' + y(lo) + '" y2="' + y(m.ret) + '" stroke="' + C.reviews + '" stroke-opacity=".35" stroke-width="2"/>' +
         '<circle cx="' + cx + '" cy="' + y(m.ret) + '" r="5" fill="' + C.reviews + '" stroke="' + C.page + '" stroke-width="2"/>' +
         '<text x="' + cx + '" y="' + (y(m.ret) - 10) + '" class="val" text-anchor="middle">' + Math.round(m.ret * 100) + '</text>';
  });
  svg.setAttribute('viewBox', '0 0 ' + VW + ' ' + (top + PH + 22)); svg.innerHTML = s;
  hover(svg, 'rect[data-i]', function (el, e) {
    var m = M[+el.dataset.i];
    showTip(e, '<b>' + TX("Last seen {time} before").replace('{time}', m.long) + '</b><br>' + (m.ret != null ? TX("Remembered {pct}").replace('{pct}', pct(m.ret, 1)) + '<br>' : '') + TX("{n} reviews").replace('{n}', f0(m.n)));
  });
})();

// ---- your cards
(function () {
  var G = D.growth, VW = 840, L = 46, R = 8, top = 6, PH = 110, bw = (VW - L - R) / N;
  var x = function (i) { return L + i * bw + bw / 2; };
  var tot = function (g) { return g.mature + g.young + g.learning; };
  var max = Math.max.apply(null, G.map(tot)) || 1;
  var step = nice(0, max, [100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000]);
  var top2 = Math.max(max, step[step.length - 1]), y = function (v) { return top + PH - v / top2 * PH; }, s = '';
  step.forEach(function (v) {
    s += '<line x1="' + L + '" x2="' + (VW - R) + '" y1="' + y(v) + '" y2="' + y(v) + '" class="grid"/><text x="' + (L - 8) + '" y="' +
         (y(v) + 3.5) + '" class="tk" text-anchor="end">' + (v >= 1000 ? (v / 1000) + 'k' : v) + '</text>';
  });
  var pts = function (f) { return G.map(function (g, i) { return x(i).toFixed(1) + ',' + y(f(g)).toFixed(1); }); };
  var area = function (fa, fb) { return 'M' + pts(fa).join('L') + 'L' + pts(fb).reverse().join('L') + 'Z'; };
  if (N === 1) {
    var g1 = G[0], t1 = tot(g1);
    if (t1 > 0) {
      var gw = Math.min(44, Math.max(12, bw * 0.15)), gbx = x(0) - gw / 2;
      if (g1.mature > 0) s += '<rect x="' + gbx.toFixed(1) + '" y="' + y(g1.mature).toFixed(1) + '" width="' + gw.toFixed(1) + '" height="' + (top + PH - y(g1.mature)).toFixed(1) + '" rx="3" fill="' + C.base + '"/>';
      if (g1.young + g1.learning > 0) s += '<rect x="' + gbx.toFixed(1) + '" y="' + y(t1).toFixed(1) + '" width="' + gw.toFixed(1) + '" height="' + Math.max(0, y(g1.mature) - y(t1)).toFixed(1) + '" rx="3" fill="' + C.base + '" fill-opacity=".38"/>';
    }
  } else {
    s += '<path d="' + area(function (g) { return g.mature; }, function () { return 0; }) + '" fill="' + C.base + '"/>';
    s += '<path d="' + area(tot, function (g) { return g.mature; }) + '" fill="' + C.base + '" fill-opacity=".38"/>';
    s += '<path d="M' + pts(function (g) { return g.mature; }).join('L') + '" fill="none" stroke="' + C.page + '" stroke-width="2"/>';
  }
  B.forEach(function (b, i) { if (b.tick) s += tick(L + i * bw, top + PH + 15, b.tick, VW - R, bw); });
  s += '<line id="xh2" y1="' + top + '" y2="' + (top + PH) + '" class="xh" style="display:none"/>';
  G.forEach(function (g, i) { s += '<rect x="' + (L + i * bw) + '" y="0" width="' + bw + '" height="' + (top + PH) + '" fill="transparent" data-i="' + i + '"/>'; });
  var svg = document.getElementById('growth');
  svg.setAttribute('viewBox', '0 0 ' + VW + ' ' + (top + PH + 20)); svg.innerHTML = s;
  var xh = svg.querySelector('#xh2');
  hover(svg, 'rect[data-i]', function (el, e) {
    var i = +el.dataset.i, g = G[i];
    xh.setAttribute('x1', x(i)); xh.setAttribute('x2', x(i)); xh.style.display = '';
    showTip(e, '<b>' + B[i].name + '</b><br>' + dot(C.base) + TX("Mature") + ' ' + f0(g.mature) + '<br>' + dot(C.base, .45) + TX("Young") + ' ' + f0(g.young + g.learning));
  }, function () { xh.style.display = 'none'; });
  var g = G[N - 1], g0 = G[0];
  document.getElementById('growthnote').textContent = TX("{n} mature · {change} in this range").replace('{n}', f0(g.mature)).replace('{change}', (g.mature >= g0.mature ? '+' : '−') +
    f0(Math.abs(g.mature - g0.mature)));
})();

// ---- stability chips
var rel = function (v) { if (v == null) return '–'; var p = Math.round((v - 1) * 100); return (p > 0 ? '+' : p < 0 ? '−' : '') + Math.abs(p) + '%'; };
// a tinted chip once a topic is 10% or more off cards started around the same time
var memChip = function (v) {
  if (v == null) return '<div class="memc"><span class="chip">–</span></div>';
  var p = Math.round((v - 1) * 100), on = Math.abs(p) >= 10;
  var st = !on ? '' : ' style="background:' + (p < 0 ? C.weak_bg + ';color:' + C.weak_text : C.strong_bg + ';color:' + C.strong_text) + '"';
  return '<div class="memc"><span class="chip' + (on ? ' on' : '') + '"' + st + '>' + rel(v) + '</span></div>';
};

// ---- topics
(function () {
  var T = D.topics, el = document.getElementById('topics');
  if (!T.length) { el.parentNode.style.display = 'none'; return; }
  var peak = function (rows) { return Math.max.apply(null, rows.map(function (t) { return Math.max.apply(null, t.vol); })) || 1; };
  function spark(t, vmax) {
    var w = 150, h = 22, bw = w / N, s = '';
    t.vol.forEach(function (v, i) { if (!v) return; var bh = Math.max(1.5, Math.sqrt(v / vmax) * h);
      s += '<rect x="' + (i * bw).toFixed(1) + '" y="' + (h - bh).toFixed(1) + '" width="' + Math.max(0.8, bw - 1).toFixed(1) + '" height="' + bh.toFixed(1) + '" rx="1" fill="' + C.base + '"/>'; });
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" width="' + w + '" height="' + h + '" style="display:block">' + s + '</svg>';
  }
  // Rows open in place to show the tags (or subdecks) below them; siblings share a spark scale.
  // Click a header to sort every level by it, again to flip. It starts on Reviews, most first.
  var byId = {}, open = {}, more = {}, KIDS = 8;
  var FIRST = {label: 1, n: -1, hours: -1, mem: 1, mature: 1};    // first click: A–Z, most, weakest, least mature
  var sortKey = 'n', sortDir = -1;
  var CHEV = '<svg width="9" height="9" viewBox="0 0 9 9" style="display:block"><path d="M3 1.5 L6 4.5 L3 7.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  (function tag(list, pre) { list.forEach(function (t, i) { t.id = pre + i; t.ord = i; byId[t.id] = t; tag(t.kids, t.id + '.'); }); })(T, '');
  var order = function (list) {
    var k = sortKey, d = sortDir;
    return list.slice().sort(function (p, q) {
      var a = p[k], b = q[k];
      if (a == null || b == null) return (a == null) - (b == null) || p.ord - q.ord;     // no number: last
      return d * (k === 'label' ? String(a).localeCompare(String(b)) : a - b) || p.ord - q.ord;
    });
  };
  var head = function (k, text, cls) {
    var on = sortKey === k;
    return '<span class="' + cls + ' sort' + (on ? ' on' : '') + '" data-sort="' + k + '"><span class="lbl">' + text +
      (on ? '<span class="arr">' + (sortDir > 0 ? '↑' : '↓') + '</span>' : '') + '</span></span>';
  };
  var row = function (t, depth, vmax) {
    var m = t.mature || 0, has = t.kids.length > 0;
    return '<div class="row' + (depth ? ' kid' : '') + (has ? ' has' : '') + (open[t.id] ? ' open' : '') + '" data-id="' + t.id + '">' +
      '<div class="tname" style="padding-left:' + depth * 16 + 'px"><span class="chev">' + (has ? CHEV : '') + '</span><div class="clip">' +
      '<div class="clip">' + t.label + '</div>' + (t.sub && !depth ? '<div class="was">' + t.sub + '</div>' : '') + '</div></div><div>' + spark(t, vmax) + '</div>' +
      '<div class="num">' + f0(t.n) + '</div><div class="num">' + (t.hours < 1 ? TX("{m}m").replace('{m}', Math.round(t.hours * 60)) : TX("{n}h").replace('{n}', f0(t.hours))) + '</div>' + memChip(t.mem) +
      '<div class="mbar"><div class="track"><div class="mfill" style="width:' + (m * 100).toFixed(0) + '%"></div></div><span class="num" style="width:30px">' + pct(t.mature) + '</span></div></div>' +
      (open[t.id] ? rows(t.kids, t.id, depth + 1) : '');
  };
  var rows = function (list, pid, depth) {
    list = order(list);
    var vmax = peak(list), cut = depth && !more[pid] && list.length > KIDS + 2 ? KIDS : list.length;
    return list.slice(0, cut).map(function (t) { return row(t, depth, vmax); }).join('') +
      (cut < list.length ? '<div class="row kid" data-more="' + pid + '"><div class="tname" style="padding-left:' + depth * 16 + 'px">' +
        '<span class="chev"></span><span class="lnk">+ ' + TX("{n} more").replace('{n}', list.length - cut) + '</span></div></div>' : '');
  };
  var hdr = function () {
    return '<div class="row hdr">' + head('label', D.topic_word, '') + '<span>' + TX("Reviews over time") + '</span>' + head('n', TX("Reviews"), 'num') +
      head('hours', TX("Time"), 'num') + head('mem', D.mem_kind, 'mid') + head('mature', TX("Mature"), '') + '</div>';
  };
  var btn = document.getElementById('moret'), all = false;
  var draw = function () {
    var top = order(T);
    el.innerHTML = hdr() + rows(top.slice(0, all ? T.length : D.topics_shown), '', 0);
    btn.textContent = all ? TX("Show fewer") : TX("Show all {n}").replace('{n}', T.length); btn.style.display = T.length > D.topics_shown ? '' : 'none'; };
  btn.onclick = function () { all = !all; draw(); }; draw();
  el.addEventListener('click', function (e) {
    var sh = e.target.closest('[data-sort]');
    if (sh) { var k = sh.dataset.sort; if (k === sortKey) sortDir = -sortDir; else { sortKey = k; sortDir = FIRST[k]; } draw(); return; }
    var mr = e.target.closest('[data-more]'); if (mr) { more[mr.dataset.more] = true; draw(); return; }
    var r = e.target.closest('.row.has'); if (!r) return;
    open[r.dataset.id] = !open[r.dataset.id]; hideTip(); draw();
  });
  el.addEventListener('mousemove', function (e) {
    var r = e.target.closest('.row[data-id]'); if (!r) { hideTip(); return; }
    var t = byId[r.dataset.id], k = D.mem_kind.toLowerCase();
    showTip(e, '<b>' + t.label + '</b><br>' + TX("Retention") + ' ' + pct(t.ret) +
      (t.mem != null ? '<br>' + TX("{kind} {change} vs cards you started around the same time").replace('{kind}', D.mem_kind).replace('{change}', rel(t.mem)) :
       t.mem_alone ? '<br>' + TX("Little else started around the same time to compare") : '') +
      (t.mem_days != null ? '<br>' + TX("Median {kind} {n} d").replace('{kind}', k).replace('{n}', f0(t.mem_days)) : ''));
  });
  el.addEventListener('mouseleave', hideTip);
})();

// ---- forgot most
(function () {
  var H = D.hard, el = document.getElementById('hard');
  if (!H.length) { el.parentNode.style.display = 'none'; return; }
  var cls = D.solo ? 'crow solo' : 'crow', btn = document.getElementById('morehard'), all = false;
  var shown = function () { return all ? H : H.slice(0, D.hard_shown); };
  var draw = function () {
    el.innerHTML = '<div class="' + cls + ' hdr"><span>' + TX("Card") + '</span>' + (D.solo ? '' : '<span>' + D.topic_one + '</span>') + '<span class="num">' + TX("Forgot|times, over a column") + '</span><span class="num">' + TX("Interval") + '</span></div>' +
      shown().map(function (h) {
        return '<div class="' + cls + '" data-cid="' + h.cid + '"><div class="ctext">' + h.text + '</div>' + (D.solo ? '' : '<div class="was clip">' + (h.topic || '–') + '</div>') +
          '<div class="forgot">' + h.again + ' <span class="was">' + TX("of {n}").replace('{n}', h.seen) + '</span></div><div class="num was">' + h.ivl_s + '</div></div>';
      }).join('');
    btn.textContent = all ? TX("Show fewer") : TX("Show all {n}").replace('{n}', H.length); btn.style.display = H.length > D.hard_shown ? '' : 'none';
  };
  btn.onclick = function () { all = !all; draw(); }; draw();
  el.addEventListener('click', function (e) { var r = e.target.closest('.crow[data-cid]'); if (r) browse(r.dataset.cid); });
  var browse = function (on) { pycmd('stats:browse:' + shown().map(function (h) { return h.cid; }).join(',') + ':' + (on || '')); };
  document.getElementById('openhard').onclick = function () { browse(); };
})();

document.querySelectorAll('.head .seg button').forEach(function (b) { b.onclick = function () { pycmd('stats:range:' + b.dataset.r); }; });
[['hm-from','from'],['hm-to','to']].forEach(function(p){var b=document.getElementById(p[0]);if(b)b.onclick=function(){pycmd('stats:pick:'+p[1])};});
var scBtn = document.getElementById('hm-scope'); if (scBtn) scBtn.onclick = function () { closeCtx(); pycmd('stats:pick:scope'); };
var zoutBtn = document.getElementById('zout');
if (zoutBtn) zoutBtn.onclick = function () { closeCtx(); pycmd('stats:zoom_out'); };
document.addEventListener('mousedown', function (e) { if (ctxOpen() && !ctx.contains(e.target)) closeCtx(); });
window.addEventListener('scroll', closeCtx, true);
window.addEventListener('resize', closeCtx);
document.addEventListener('keydown', function (e) {
  if (e.key === 'Escape') {
    if (cancelDrag && cancelDrag()) return;
    if (ctxOpen()) { closeCtx(); return; }
    if (D.can_zoom_out) { pycmd('stats:zoom_out'); return; }
    pycmd('stats:close');
  } else if (D.can_zoom_out && (e.key === 'Backspace' || (e.altKey && e.key === 'ArrowLeft'))) {
    e.preventDefault();
    closeCtx();
    pycmd('stats:zoom_out');
  }
});
"""


def _css(night: bool, cfg: dict, backdrop, glass) -> tuple:
    from . import themes
    accent = cfg.get("pill_new_color", "#4a90e2")
    ink, panel, photo = day_view.theme(night, accent, backdrop, glass)
    base = cfg.get("base_color", "#4fb3fb")
    line = ink["line"]
    css = (f"html,body{{margin:0;min-height:100%}}body{{padding:14px 18px 18px;background:{ink['base']};"
           f"color:{ink['fg']};font:13px/1.4 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
           "-webkit-font-smoothing:antialiased;box-sizing:border-box}" + photo +
           f".glass{{{panel}border-radius:16px;padding:12px 14px;margin-bottom:12px;"
           + lowpower.blur_css() + "}"
           ".head{display:flex;align-items:center;gap:10px;margin:0 2px 12px;white-space:nowrap}"
           ".head h1{font-size:18px;font-weight:600;margin:0;flex:none}"
           ".head>svg,.head .seg,.head .dates{flex:none}"
           # the dates and deck give way first: cut short with … rather than wrapping
           ".head>.scope{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:4px;flex:0 1 auto;"
           f"min-width:0;max-width:260px;padding:3px 7px;border-radius:7px;font-size:11.5px;color:{ink['sub']}}}"
           f".head>.scope:hover{{background:rgba({line},.08);color:{ink['fg']}}}"
           ".sc-txt{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.sc-chev{flex:none;font-size:10px;opacity:.75}"
           f".seg{{display:flex;gap:2px;background:rgba({line},.07);border-radius:9px;padding:2px;margin-left:auto}}"
           f".seg button{{all:unset;cursor:pointer;font-size:12px;padding:3px 11px;border-radius:7px;color:{ink['sub']}}}"
           f".seg button:hover{{color:{ink['fg']}}}"
           f".dates{{display:flex;align-items:center;background:rgba({line},.07);border-radius:9px;padding:2px;"
           f"font-size:12px;color:{ink['sub']}}}"
           f".dates button{{all:unset;cursor:pointer;padding:3px 9px;border-radius:7px;color:{ink['fg']}}}"
           f".dates button:hover{{background:rgba({line},.1)}}"
           f".dates.on{{background:{base};color:{themes.readable_text(base)};box-shadow:0 1px 4px rgba(0,0,0,.2)}}"
           f".dates.on button{{color:{themes.readable_text(base)}}}"
           ".dates.on button:hover{background:rgba(255,255,255,.16)}"
           ".seg.mini{margin-left:0;align-self:center}.seg.mini button{font-size:11px;padding:1px 8px;font-weight:400}"
           f".seg button.on{{background:{base};color:{themes.readable_text(base)};box-shadow:0 1px 4px rgba(0,0,0,.2)}}"
           f".btn{{all:unset;cursor:pointer;font-size:12px;padding:4px 11px;border-radius:8px;"
           f"background:rgba({line},.07)}}.btn:hover{{background:rgba({line},.14)}}"
           ".zout{font-size:11px;padding:2px 9px;font-weight:500;align-self:center}"
           ".stats{display:grid;padding:12px 4px}"
           f".stat{{padding:0 12px}}.stat+.stat{{border-left:1px solid rgba({line},.12)}}"
           f".cap{{font-size:9px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:{ink['sub']}}}"
           ".big{white-space:nowrap;font-size:21px;font-weight:600;font-variant-numeric:tabular-nums;margin-top:3px}"
           f".was{{font-size:11px;color:{ink['sub']}}}"
           ".title{font-size:13px;font-weight:600;margin:0 0 8px;display:flex;align-items:baseline;gap:12px}"
           ".title .r{margin-left:auto;font-weight:400}"
           ".keys{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:11.5px;font-weight:400}"
           ".keys i,#tip i{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:5px}"
           ".two{display:grid;grid-template-columns:1.25fr 1fr;gap:12px}.two>.glass{margin-bottom:12px}"
           f".tk{{fill:{ink['sub']};font-size:10px;font-weight:600}}"
           f".lab{{fill:{ink['sub']};font-size:9px;font-weight:700;letter-spacing:.5px}}"
           f".val{{fill:{ink['fg']};font-size:10.5px;font-weight:600}}"
           f".grid{{stroke:rgba({line},.1);stroke-width:1}}"
           f".ref{{stroke:rgba({line},.4);stroke-width:1;stroke-dasharray:3 3}}"
           f".xh{{stroke:rgba({line},.4);stroke-width:1}}"
           f".lane{{fill:rgba({line},.09)}}.lanet{{font-size:10px;fill:{ink['fg']};opacity:.8;pointer-events:none}}"
           ".row{display:grid;grid-template-columns:minmax(0,1.5fr) 150px 64px 48px 78px 92px;gap:10px;"
           f"align-items:center;padding:6px 4px;border-top:1px solid rgba({line},.09);font-size:12.5px;border-radius:6px}}"
           f".row:hover{{background:rgba({line},.05)}}"
           ".row.has{cursor:pointer}.row.kid{border-top:0;padding:4px;font-size:12px}"
           f".row.kid .tname{{color:{ink['sub']}}}.row.kid .num{{opacity:.85}}"
           ".tname{display:flex;align-items:center;min-width:0}"
           f".chev{{flex:none;width:14px;color:{ink['sub']}}}.chev svg{{transition:transform .15s}}"
           f".lnk{{color:{accent};cursor:pointer}}"
           ".memc{display:flex;justify-content:center}.mid{text-align:center}"
           ".sort .lbl{position:relative}.sort .arr{position:absolute;left:100%;padding-left:4px}"
           ".num.sort .arr{left:auto;right:100%;padding:0 4px 0 0}"
           f".chip{{font-variant-numeric:tabular-nums;font-size:12px;padding:1px 8px;border-radius:999px;color:{ink['sub']}}}"
           ".chip.on{font-weight:600}"
           f".sort{{cursor:pointer}}.sort:hover,.sort.on{{color:{ink['fg']}}}"
           ".row.open>.tname .chev svg{transform:rotate(90deg)}"
           ".row.hdr,.crow.hdr{border-top:0;padding:2px 4px;font-size:9px;font-weight:700;letter-spacing:.5px;"
           f"text-transform:uppercase;color:{ink['sub']};cursor:default}}.row.hdr:hover,.crow.hdr:hover{{background:none}}"
           ".num{text-align:right;font-variant-numeric:tabular-nums}"
           ".mbar{display:flex;align-items:center;gap:6px}"
           f".track{{flex:1;height:6px;border-radius:3px;background:rgba({line},.09)}}"
           f".mfill{{height:100%;border-radius:3px;background:{base}}}"
           f".more{{all:unset;cursor:pointer;font-size:12px;color:{accent};margin:8px 4px 0;display:inline-block}}"
           ".crow{display:grid;grid-template-columns:minmax(0,1fr) 160px 70px 58px;gap:10px;align-items:center;"
           f"font-size:12.5px;padding:7px 4px;border-top:1px solid rgba({line},.09);cursor:pointer;border-radius:6px}}"
           ".crow.solo{grid-template-columns:minmax(0,1fr) 70px 58px}"
           f".crow:hover{{background:rgba({line},.06)}}"
           ".clip{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}"
           ".ctext{overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}"
           f".ctext b{{color:{accent};font-weight:600}}"
           f".forgot{{color:{cfg.get('pill_learn_color', '#e74c3c')};font-variant-numeric:tabular-nums;text-align:right}}"
           f".empty{{text-align:center;color:{ink['sub']};padding:48px 0}}"
           "::-webkit-scrollbar{width:12px;height:12px;background:transparent}"
           "::-webkit-scrollbar-track,::-webkit-scrollbar-corner{background:transparent}"
           f"::-webkit-scrollbar-thumb{{background:rgba({line},.28);border-radius:8px;"
           "border:3px solid transparent;background-clip:padding-box}"
           f"::-webkit-scrollbar-thumb:hover{{background:rgba({line},.45);background-clip:padding-box}}"
           "#tip{position:fixed;display:none;background:rgba(0,0,0,.92);color:#fff;padding:7px 10px;"
           "border-radius:6px;font-size:11px;line-height:1.5;pointer-events:none;z-index:9;"
           "box-shadow:0 4px 10px rgba(0,0,0,.3);border:1px solid rgba(255,255,255,.1);max-width:260px}"
           "#tip b{font-weight:600}"
           "#buckets rect[data-i]{cursor:pointer}"
           "#buckets{user-select:none;-webkit-user-select:none}"
           f".brush{{fill:{base};fill-opacity:.18;stroke:{base};stroke-opacity:.55;stroke-width:1}}"
           f"#ctx{{position:fixed;display:none;z-index:20;background:{'#26272c' if night else '#ffffff'};"
           f"border:1px solid rgba({line},.12);border-radius:10px;padding:4px;min-width:190px;"
           f"box-shadow:0 8px 24px rgba(0,0,0,{'.35' if night else '.18'});" + lowpower.blur_css() + "}"
           f".ctx-cap{{font-size:10px;font-weight:600;color:{ink['sub']};padding:5px 10px 4px;}}"
           f".ctx-it{{all:unset;box-sizing:border-box;display:flex;align-items:center;width:100%;padding:6px 10px;"
           f"border-radius:6px;font-size:12px;color:{ink['fg']};cursor:pointer;}}"
           f".ctx-it:hover{{background:rgba({line},.09);}}"
           ".ctx-it:disabled{opacity:.42;cursor:default;pointer-events:none;}"
           f".ctx-sep{{height:1px;background:rgba({line},.1);margin:4px 6px;}}"
           # A phone (Anki on iOS through Kioku) or a slim window: the header wraps, totals go two
           # across, the paired panels stack, and the tables drop their widest columns (the
           # sparkline and time for topics, the topic for forgotten cards)
           "@media (max-width:600px){"
           "body{padding:10px 8px 14px}"
           ".head{flex-wrap:wrap;white-space:normal;row-gap:8px}.head .seg{margin-left:0}"
           ".head>.scope{max-width:100%}"
           ".seg button{padding:3px 8px}"
           ".stats{grid-template-columns:repeat(2,minmax(0,1fr))!important;row-gap:12px}"
           ".stat{padding:0 10px}.stat+.stat{border-left:0}.big{font-size:19px}"
           ".two{grid-template-columns:minmax(0,1fr)}"
           ".row{grid-template-columns:minmax(0,1fr) 50px 64px 44px;gap:6px}"
           ".row>:nth-child(2),.row>:nth-child(4){display:none}.row .track{display:none}"
           ".crow{grid-template-columns:minmax(0,1fr) 62px 46px;gap:6px}.crow>:nth-child(2){display:none}"
           ".crow.solo>:nth-child(2){display:block}"
           "}")
    return ink, css


def shown_dates(rng: str, cfg: dict, lo: str = None, hi: str = None) -> tuple:
    """(first day or None, last day or None, until now) the date pill shows for a range:
    the page's own dates when known, else worked out (All time and Active Range need the review log)."""
    today = (datetime.datetime.now() - datetime.timedelta(hours=day_view._rollover())).date()
    if rng == "custom":
        return custom_start(cfg, today), custom_end(cfg, today), custom_until_now(cfg, today)
    if lo:
        return datetime.date.fromisoformat(lo), datetime.date.fromisoformat(hi), rng != "active"
    if rng == "active":
        return None, None, False
    if rng == "all":
        return None, today, True
    return _buckets(rng, today, today)[0][0][0], today, True


def _head(rng: str, sub: str, cfg: dict = None, night: bool = False, lo: str = None, hi: str = None) -> str:
    from . import brand
    seg = "".join(f'<button data-r="{k}"{" class=on" if k == rng else ""}>{v}</button>' for k, v in RANGES.items())
    logo = brand.svg((cfg or {}).get("base_color", "#8e44ad"), night, 22, style="margin-right:-1px")
    a, b, now = shown_dates(rng, cfg or {}, lo, hi)
    fmt = lambda d: lang.short_day(d, True) if d else "…"
    # always there; picking a date makes the range custom. Buttons that open a Qt calendar:
    # the web view's own date picker crashed Anki
    dates = (f'<div class="dates{" on" if rng == "custom" else ""}"><button id="hm-from">{fmt(a)}</button>'
             f'<span>–</span><button id="hm-to">{tx("Now") if now else fmt(b)}</button></div>')
    return (f'<div class="head">{logo}<h1>{tx("Your stats")}</h1>'
            f'<button id="hm-scope" class="scope" title="{html.escape(tx("Switch deck"))}"><span class="sc-txt">{sub}</span><span class="sc-chev">▾</span></button>'
            f'<div class="seg">{seg}</div>{dates}</div>')


def loading_page(rng: str, night: bool, cfg: dict, backdrop, glass, scope: str) -> str:
    from . import brand
    _, css = _css(night, cfg, backdrop, glass)
    still = brand.still_js(lowpower.motion(cfg))
    spin = brand.svg(cfg.get("base_color", "#8e44ad"), night, 40, style="margin:0 auto 10px")
    return (f"<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body>"
            f"{_head(rng, html.escape(scope), cfg, night)}<div class='glass empty' id='hm-load'>{spin}{tx('Loading…')}</div>"
            f"<script>{brand.SCRIPT}window.hmLogo(document.querySelector('#hm-load svg'),true,{still});</script>"
            f"</body></html>")


FROM_JS = "[['hm-from','from'],['hm-to','to']].forEach(function(p){var b=document.getElementById(p[0]);if(b)b.onclick=function(){pycmd('stats:pick:'+p[1])};});var sc=document.getElementById('hm-scope');if(sc)sc.onclick=function(){pycmd('stats:pick:scope')};"


def _mix(a: str, b: str, t: float) -> str:
    """a moved a share t of the way toward b."""
    try:
        pa = [int(a.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
        pb = [int(b.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return a
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


def page(data: dict, night: bool, cfg: dict, backdrop=None, glass: float = 0.45, scope: str = "", can_zoom_out: bool = False, zoom_out_label: str = "") -> str:
    from . import review_pill
    ink, css = _css(night, cfg, backdrop, glass)
    rng = data["rng"]
    if data.get("empty"):
        return (f"<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body>"
                f"{_head(rng, html.escape(scope), cfg, night)}<div class='glass empty'>{tx('No reviews yet.')}</div>"
                f"<script>document.querySelectorAll('.seg button').forEach(function(b){{b.onclick=function()"
                f"{{pycmd('stats:range:'+b.dataset.r)}}}});{FROM_JS}</script></body></html>")
    t = data["tiles"]
    sub = html.escape(scope)
    last = tx("last {n} days", n=t["tail_days"]) if t["tail_days"] < 28 else (
        tx("last 4 wk") if t["tail_days"] == 28 else tx("last 3 mo"))
    pv = t.get("prev")
    if pv:          # 7 days: the small line is the week before
        last, t = tx("prev week"), dict(t, tail_ret=pv["ret"], tail_focus=pv["focus"])

    def tile(cap, big, small, color=""):
        st = f' style="color:{color}"' if color else ""
        return f'<div class="stat"><div class="cap">{cap}</div><div class="big"{st}>{big}</div><div class="was">{small}</div></div>'

    pc = lambda v, d=0: "–" if v is None else lang.dec(f"{100 * v:.{d}f}%")
    tiles = [tile(tx("Reviews"), num(t["n"]), tx("{n} a day", n=num(round(t["n"] / t["span"])))),
             tile(tx("Time"), tx("{n} h", n=num(round(t["hours"])) if t["hours"] >= 10 else lang.dec(f"{t['hours']:.1f}")),
                  tx("{n} h a day", n=lang.dec(f"{t['hours'] / max(1, t['days']):.1f}"))),
             tile(tx("Retention"), pc(t["ret"], 1), f"{last} {pc(t['tail_ret'], 1)}")]
    if data["has_focus"]:
        col = ("#%02x%02x%02x" % tuple(int(v) for v in review_pill._gradient_rgb(t["focus"], t["focus_lo"], t["focus_hi"]))
               if t["focus"] is not None else "")
        tiles.append(tile(tx("Focus"), pc(t["focus"]), f"{last} {pc(t['tail_focus'])}" if t["focus"] is not None
                          else tx("not enough data"), col))
    tiles.append(tile(tx("New cards"), num(t["new"]), tx("{n} a day", n=num(round(t["new"] / t["span"])))))
    tiles.append(tile(tx("Days studied"), f"{num(t['days'])} / {num(t['span'])}", tx("streak {n}", n=num(t["streak"]))))
    tiles_html = f'<div class="glass stats" style="grid-template-columns:repeat({len(tiles)},1fr)">{"".join(tiles)}</div>'

    base = cfg.get("base_color", "#4fb3fb")
    # Bars in the heatmap's own color: reviews solid, new cards a softer tint of it (like
    # Young under Your cards), forgotten cards the theme's learning color, toned down.
    colors = {"reviews": base, "new": _mix(base, ink["base"], 0.45 if night else 0.55),
              "forgot": _mix(cfg.get("pill_learn_color", "#e74c3c"), ink["base"], 0.3), "base": base,
              "empty": cfg.get("empty_color_night" if night else "empty_color", "#282c34" if night else "#ebedf0"),
              "glow": themes.glow_lut(base, night, cfg.get("glow_contrast", themes.GLOW_CONTRAST),
                                      cfg.get("glow_inverted", cfg.get("color_gradient_mode") == "shade_inverted")),
              "fg": ink["fg"], "page": ink["base"]}
    # stability chips: a tint of the forgot / base color, its text pulled toward white or black to read
    for k, c in (("weak", colors["forgot"]), ("strong", base)):
        colors[k + "_bg"] = c + ("40" if night else "30") if re.fullmatch(r"#[0-9a-fA-F]{6}", c) else "transparent"
        colors[k + "_text"] = _mix(c, "#ffffff", 0.45) if night else _mix(c, "#1a1a1a", 0.4)
    # When you study, by focus: each hour's share of focused answers, in the Focus tile's colors
    lo_f, hi_f = data["tiles"]["focus_lo"], data["tiles"]["focus_hi"]
    pfc = [["#%02x%02x%02x" % tuple(int(v) for v in review_pill._gradient_rgb(c[1] / c[0], lo_f, hi_f))
            if c[0] >= E.LOCK_MIN else None for c in row] for row in data.get("punch_f", [])]
    has_pf = data["has_focus"] and any(c for row in pfc for c in row)
    mode = _punch_mode if has_pf else "cards"
    pseg = ('<span class="seg mini" id="pmode">' + "".join(
        f'<button data-m="{k}"{" class=on" if k == mode else ""}>{v}</button>' for k, v in (("cards", tx("Cards")), ("focus", tx("Focus"))))
        + '</span>') if has_pf else ""
    word = {1: tx("Each day"), 2: tx("Every 2 days"), 7: tx("Each week"), 0: tx("Each month")}[data["step"]]
    key = (f'<span class="keys r"><span><i style="background:{colors["reviews"]}"></i>{tx("Reviews")}</span>'
           f'<span><i style="background:{colors["new"]}"></i>{tx("New &amp; learning")}</span>'
           f'<span><i style="background:{colors["forgot"]}"></i>{tx("Forgot|reviews on a day")}</span></span>')
    topic_word = {"tag": tx("Topic"), "anking": tx("System"), "deck": tx("Deck")}[data["mode"]]
    topic_words = {"tag": tx("Topics"), "anking": tx("Systems"), "deck": tx("Decks")}[data["mode"]]
    shown = sum(t["n"] for t in data["topics"]) / data["tiles"]["n"] if data["tiles"]["n"] else 1
    cover = f'<span class="was r">{tx("{pct} of your reviews", pct=f"{max(1, round(shown * 100))}%")}</span>' if data["topics"] and shown < 0.5 else ""
    zlabel = zoom_out_label or tx("Zoom out")
    zout = f'<button class="btn zout" id="zout">← {html.escape(zlabel)}</button>' if can_zoom_out else ""
    body = (tiles_html +
            f'<div class="glass"><div class="title">{word}{zout}{key}</div><svg id="buckets" width="100%" style="display:block"></svg></div>'
            '<div class="two">'
            f'<div class="glass"><div class="title">{tx("When you study")}<span class="was r" id="punchnote"></span>{pseg}</div>'
            '<svg id="punch" width="100%" style="display:block"></svg></div>'
            f'<div class="glass"><div class="title">{tx("Remembered, by time since last seen")}</div>'
            '<svg id="gaps" width="100%" style="display:block"></svg></div></div>'
            f'<div class="glass"><div class="title">{tx("Your cards")}<span class="keys"><span><i style="background:{colors["base"]}"></i>{tx("Mature")}</span>'
            f'<span><i style="background:{colors["base"]};opacity:.45"></i>{tx("Young")}</span></span>'
            '<span class="was r" id="growthnote"></span></div><svg id="growth" width="100%" style="display:block"></svg></div>'
            f'<div class="glass"><div class="title">{topic_words}{cover}</div><div id="topics"></div>'
            '<button class="more" id="moret"></button></div>'
            f'<div class="glass"><div class="title">{tx("Forgot most")}<span class="r"><button class="btn" id="openhard">'
            f'{tx("Open in Browser")}</button></span></div><div id="hard"></div><button class="more" id="morehard"></button></div>')
    for h in data["hard"]:
        h["ivl_s"] = day_view._ivl(h["ivl"]) if h["ivl"] > 0 else "–"
    blob = dict(data, punch_fc=pfc, punch_mode=mode, colors=colors, topic_word=topic_word, topic_one=topic_word, topics_shown=TOPICS_SHOWN, hard_shown=HARD_SHOWN, can_zoom_out=bool(can_zoom_out), zoom_out_label=zlabel)
    def esc(rows):
        for tp in rows:
            tp["label"], tp["sub"] = html.escape(tp["label"]), html.escape(tp.get("sub", ""))
            esc(tp["kids"])
    esc(blob["topics"])
    for h in blob["hard"]:
        h["topic"] = html.escape(h["topic"])
    js = lang.js(_JS).replace("%DATA%", json.dumps(blob).replace("</", "<\\/"))
    return (f"<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body>"
            f"{_head(rng, sub, cfg, night, data['lo'], data['hi'])}{body}<div id='tip'></div><div id='ctx' role='menu' aria-hidden='true'></div>"
            f"<script>{js}</script></body></html>")


# ──────────────────────────────────────────────────────────────
# Window
# ──────────────────────────────────────────────────────────────
class StatsWindow(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        from . import time_left
        self.setWindowTitle(tx("Your Stats"))
        try:
            from . import brand
            self.setWindowIcon(brand.icon((mw.addonManager.getConfig(__name__.rsplit(".", 1)[0]) or {})
                                          .get("base_color", "#8e44ad"), time_left._is_night()))
        except Exception:
            pass
        self.setStyleSheet(f"QDialog {{ background: {'#1f1f1f' if time_left._is_night() else '#ffffff'}; }}")
        self.resize(920, 900)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.web = AnkiWebView(self, title="your stats")
        self.web.set_bridge_command(self._on_cmd, self)
        lay.addWidget(self.web)
        self.deck_ids, self.scope, self._req = None, "", 0
        self._shown = None          # (range, first day, last day) on screen, for the date pill
        self._zoom_stack = []
        self._zoom_override = None

    def _effective_cfg(self) -> dict:
        cfg = dict(_get_config())
        ov = getattr(self, "_zoom_override", None)
        if ov is not None:
            s, e = ov
            cfg["stats_custom_start"] = s.isoformat()
            cfg["stats_custom_end"] = e.isoformat() if e else ""
        return cfg

    def load(self, rng: str, deck_ids, scope: str) -> None:
        from . import time_left
        global _range
        if getattr(self, "_shown", None) is not None and deck_ids != self.deck_ids:
            self._zoom_stack = []
            self._zoom_override = None
        if rng != "custom" and getattr(self, "_zoom_override", None) is not None:
            self._zoom_override = None
        if not getattr(self, "_zoom_override", None):
            _range = rng
        self.deck_ids, self.scope = deck_ids, scope
        self._req += 1
        req = self._req
        cfg = self._effective_cfg()
        night, backdrop, glass = time_left._is_night(), time_left._backdrop(), time_left._glass_opacity()
        from . import lowpower
        self.web.setHtml(lowpower.into(loading_page(rng, night, cfg, backdrop, glass, scope)))
        m = time_left._get_model() if time_left.enabled() else None
        if m is not None and not m.mu:
            m = None
        path, ro = mw.col.path, day_view._rollover()
        today_args = None
        if m is not None:
            try:
                from . import focus_log
                today_args = (int(mw.col.sched.day_cutoff), focus_log.today_index(),
                              time_left._away_is_lookup(), time_left._reading_counts())
            except Exception:
                today_args = None

        def done(fut) -> None:
            if req != self._req or not _alive(self):
                return
            try:
                data = fut.result()
                self._shown = (rng, data.get("lo"), data.get("hi"))
                stack = getattr(self, "_zoom_stack", None) or []
                zlabel = _zoom_out_label(stack[-1][0]) if stack else ""
                html_ = page(data, night, cfg, backdrop, glass, scope, can_zoom_out=bool(stack), zoom_out_label=zlabel)
            except Exception as e:      # show what went wrong rather than a blank window
                import traceback
                html_ = (f"<body style='font:13px -apple-system,sans-serif;padding:20px;color:#999'>"
                         f"Stats couldn't be shown: {html.escape(str(e))}"
                         f"<pre style='font-size:11px'>{html.escape(traceback.format_exc())}</pre></body>")
            self.web.setHtml(lowpower.into(html_))

        # Its own read-only connection (Anki's on Windows, a statement at a time): it doesn't
        # need Anki's collection queue, and holding it made opening a deck wait while it loaded
        task = lambda: collect(rng, deck_ids, cfg, m, path, ro, today_args)
        try:
            mw.taskman.run_in_background(task, done, uses_collection=False)
        except TypeError:       # Anki before 2.1.45
            mw.taskman.run_in_background(task, done)

    def _set_scope(self, deck_ids, scope: str) -> None:
        self._zoom_stack = []
        self._zoom_override = None
        self.load(_range, deck_ids, scope)

    def _set_dates(self, **dates) -> None:
        """Custom range dates picked (stats_custom_start / stats_custom_end, "" = until now):
        save them and show the range."""
        self._zoom_stack = []
        self._zoom_override = None
        if _write_config is not None:
            cfg = _get_config()
            for k, v in dates.items():
                cfg[f"stats_custom_{k}"] = v.isoformat() if v else ""
            _write_config(cfg, clear_caches=False)
        self.load("custom", self.deck_ids, self.scope)

    def _shown_bounds(self, today: datetime.date):
        cfg = self._effective_cfg()
        shown = getattr(self, "_shown", None) or (_range, None, None)
        a, b, now = shown_dates(shown[0], cfg, shown[1], shown[2])
        b = b or today
        a = a or b - datetime.timedelta(days=CUSTOM_DEFAULT_DAYS - 1)
        return a, b, now

    def _set_from(self, day: datetime.date) -> None:
        today = (datetime.datetime.now() - datetime.timedelta(hours=day_view._rollover())).date()
        day = min(day, today)
        _a, b, now = self._shown_bounds(today)
        keep_end = None if (now or b >= today) else b
        if keep_end is not None and day > keep_end:
            keep_end = None if day >= today else day
        self._set_dates(start=day, end=keep_end)

    def _set_to(self, day: datetime.date) -> None:
        today = (datetime.datetime.now() - datetime.timedelta(hours=day_view._rollover())).date()
        day = min(day, today)
        a, _b, _now = self._shown_bounds(today)
        keep_start = min(a, day)
        self._set_dates(start=keep_start, end=None if day >= today else day)

    def _zoom_span(self, start: datetime.date, end: datetime.date, exact: bool = False) -> None:
        today = (datetime.datetime.now() - datetime.timedelta(hours=day_view._rollover())).date()
        if exact:
            if start > end:
                start, end = end, start
            z_start, z_end = min(start, today), min(end, today)
        else:
            a, b, _now = self._shown_bounds(today)
            z_start, z_end = _zoom_bounds(start, end, a, b, today)
        prev_rng = (getattr(self, "_shown", None) or (_range, None, None))[0]
        prev_ov = getattr(self, "_zoom_override", None)
        if not hasattr(self, "_zoom_stack"):
            self._zoom_stack = []
        self._zoom_stack.append((prev_rng, prev_ov))
        self._zoom_override = (z_start, None if z_end >= today else z_end)
        self.load("custom", self.deck_ids, self.scope)

    def _zoom_out(self) -> None:
        stack = getattr(self, "_zoom_stack", None)
        if not stack:
            return
        prev_rng, prev_ov = stack.pop()
        self._zoom_override = prev_ov
        self.load(prev_rng, self.deck_ids, self.scope)

    def _browse_span(self, start: datetime.date, end: datetime.date) -> None:
        if mw.col is None:
            return
        if start > end:
            start, end = end, start
        ro = day_view._rollover()
        today = (datetime.datetime.now() - datetime.timedelta(hours=ro)).date()
        cids = _span_card_ids(mw.col.path, self.deck_ids, ro, start, end)
        if not cids:
            return
        if start == end:
            label = tx("Studied on {date}", date=lang.short_day(start, True))
            n = (start - today).days
            did_prefix = f"did:{','.join(str(int(d)) for d in self.deck_ids)} " if self.deck_ids else ""
            query = f"{did_prefix}prop:rated={n}"
        else:
            label = tx("Studied {span}", span=_span(start, end))
            query = ""
        from . import elemental_browser
        elemental_browser.open_cards(cids, label, query=query, ordered=False)

    def _on_cmd(self, cmd: str):
        if cmd.startswith("stats:range:"):
            rng = cmd.split(":")[2]
            if rng in RANGES:
                self._zoom_stack = []
                self._zoom_override = None
                self.load(rng, self.deck_ids, self.scope)
        elif cmd == "stats:zoom_out":
            self._zoom_out()
        elif cmd.startswith("stats:from:"):
            try:
                day = datetime.date.fromisoformat(cmd[11:])
            except ValueError:
                return None
            self._set_from(day)
        elif cmd.startswith("stats:to:"):
            try:
                day = datetime.date.fromisoformat(cmd[9:])
            except ValueError:
                return None
            self._set_to(day)
        elif cmd.startswith("stats:zoom:"):
            parts = cmd[11:].split(":")
            if len(parts) != 2:
                return None
            try:
                s, e = datetime.date.fromisoformat(parts[0]), datetime.date.fromisoformat(parts[1])
            except ValueError:
                return None
            self._zoom_span(s, e)
        elif cmd.startswith("stats:brush:"):
            parts = cmd[12:].split(":")
            if len(parts) != 2:
                return None
            try:
                s, e = datetime.date.fromisoformat(parts[0]), datetime.date.fromisoformat(parts[1])
            except ValueError:
                return None
            self._zoom_span(s, e, exact=True)
        elif cmd.startswith("stats:day:"):
            s_str = cmd[10:]
            try:
                datetime.date.fromisoformat(s_str)
            except ValueError:
                return None
            from aqt.qt import QTimer
            QTimer.singleShot(0, lambda s=s_str: day_view.show(s, self.deck_ids, self.scope))
        elif cmd.startswith("stats:note:"):
            s_str = cmd[11:]
            try:
                datetime.date.fromisoformat(s_str)
            except ValueError:
                return None
            from aqt.qt import QTimer
            QTimer.singleShot(0, lambda s=s_str: (day_view._ensure_setup(), day_view._edit_note(s)))
        elif cmd.startswith("stats:browse_span:"):
            parts = cmd[18:].split(":")
            if len(parts) != 2:
                return None
            try:
                s, e = datetime.date.fromisoformat(parts[0]), datetime.date.fromisoformat(parts[1])
            except ValueError:
                return None
            from aqt.qt import QTimer
            QTimer.singleShot(0, lambda a=s, b=e: self._browse_span(a, b))
        elif cmd in ("stats:pick:from", "stats:pick:to"):
            from aqt.qt import QTimer
            which = cmd.rsplit(":", 1)[1]
            QTimer.singleShot(0, lambda: _pick_date_popup(self, which))   # out of the bridge call first
        elif cmd == "stats:pick:scope":
            from aqt.qt import QTimer
            QTimer.singleShot(0, lambda: _pick_scope_popup(self))
        elif cmd.startswith("stats:punch:"):
            global _punch_mode
            if cmd[12:] in ("cards", "focus"):
                _punch_mode = cmd[12:]
        elif cmd.startswith("stats:browse:"):
            ids, on = (cmd.split(":")[2:] + [""])[:2]
            from . import elemental_browser
            elemental_browser.open_cards([c for c in ids.split(",") if c.isdigit()], tx("Forgot most"),
                                         on if on.isdigit() else None)
        elif cmd == "stats:close":
            self.close()
        return None


def _pick_date_popup(win, which: str = "from") -> None:
    """A calendar under the pointer for the Custom range's first day (which="from") or
    last day ("to", with Until now). Picking a day saves it and reloads the range."""
    from aqt.qt import QCursor
    from . import time_left
    today = (datetime.datetime.now() - datetime.timedelta(hours=day_view._rollover())).date()
    cfg = win._effective_cfg() if hasattr(win, "_effective_cfg") else _get_config()
    shown = getattr(win, "_shown", None) or (_range, None, None)
    a, b, now = shown_dates(shown[0], cfg, shown[1], shown[2])
    b = b or today
    a = a or b - datetime.timedelta(days=CUSTOM_DEFAULT_DAYS - 1)
    keep_end = None if now else b
    night, accent = time_left._is_night(), cfg.get("base_color", "#8e44ad")
    if which == "to":
        pop = _DatePopup(win, tx("End date"), b, a, today, night, accent, now_button=True)
        pop.picked = lambda d: win._set_dates(start=a, end=None if d is None or d >= today else d)
    else:
        pop = _DatePopup(win, tx("Start date"), a, None, b, night, accent)
        pop.picked = lambda d: win._set_dates(start=d, end=keep_end)
    pop.open_at(QCursor.pos())
    win._cal = pop          # kept so it isn't collected while open


def _pick_scope_popup(win) -> None:
    """Deck switcher popup for the Stats window header, reusing LinkPopup's collapsible tree."""
    if mw.col is None:
        return
    from aqt.qt import QCursor
    from . import exam_plan, exam_window, time_left
    cfg = _get_config()
    night, accent = time_left._is_night(), cfg.get("base_color", "#8e44ad")
    pal = ({
        "card": "#26272c", "win": "#1f2024", "text": "#ececf0", "sub": "#9a9ca5",
        "border": "rgba(255,255,255,.10)", "border2": "rgba(255,255,255,.12)",
        "hover": "rgba(255,255,255,.08)", "accent": accent,
        "accent_soft": _mix(accent, "#26272c", 0.72),
    } if night else {
        "card": "#ffffff", "win": "#ffffff", "text": "#1d2733", "sub": "#7b8490",
        "border": "rgba(29,39,51,.12)", "border2": "rgba(29,39,51,.12)",
        "hover": "rgba(29,39,51,.06)", "accent": accent,
        "accent_soft": _mix(accent, "#ffffff", 0.84),
    })
    decks = exam_plan.choices(mw.col)[0]
    if not win.deck_ids:
        current = {"deck": None}
    elif set(win.deck_ids) == set(mw.col.decks.deck_and_child_ids(win.deck_ids[0])):
        current = {"deck": win.deck_ids[0]}
    else:
        current = None
    pop = exam_window.LinkPopup(win, (decks, []), False, pal, night, current=current, all_decks=True)
    def picked(link) -> None:
        if mw.col is None:
            return
        if not link or link.get("deck") is None:
            win._set_scope(None, tx("All decks"))
            return
        did = int(link["deck"])
        ids = list(mw.col.decks.deck_and_child_ids(did))
        name = mw.col.decks.name_if_exists(did) or tx("All decks")
        win._set_scope(ids, name)
    pop.picked = picked
    pop.open_at(QCursor.pos(), width=300)
    win._scope_pop = pop


def _date_popup_class():
    from aqt.qt import (QCalendarWidget, QColor, QDate, QFont, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
                        QLabel, QPainter, QPalette, QPushButton, QRectF, QStyle, QStyledItemDelegate, QTableView,
                        QTextCharFormat, Qt, QVBoxLayout)
    from . import themes

    class DayCell(QStyledItemDelegate):
        """Draws the day grid: weekday letters, round pill for the picked day, a ring for
        today, faded days from the months around it or out of range, a soft hover."""

        def __init__(self, cal, colors):
            super().__init__(cal)
            self.cal, self.c = cal, colors

        def _date(self, row: int, day: int):
            y, m = self.cal.yearShown(), self.cal.monthShown()
            if row == 1 and day > 7:
                m -= 1
            elif row >= 5 and day < 15:
                m += 1
            if m < 1:
                y, m = y - 1, 12
            elif m > 12:
                y, m = y + 1, 1
            return datetime.date(y, m, day), (y, m) == (self.cal.yearShown(), self.cal.monthShown())

        def paint(self, p, opt, idx):
            c = self.c
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = QRectF(opt.rect)
            p.fillRect(r, c["bg"])
            text = str(idx.data(Qt.ItemDataRole.DisplayRole) or "")
            f = QFont(opt.font)
            if idx.row() == 0:                          # weekday letters
                f.setPointSizeF(f.pointSizeF() * 0.85)
                f.setWeight(QFont.Weight.DemiBold)
                p.setFont(f)
                p.setPen(c["sub"])
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
                p.restore()
                return
            try:
                day, this_month = self._date(idx.row(), int(text))
            except ValueError:
                p.restore()
                return
            enabled = bool(idx.flags() & Qt.ItemFlag.ItemIsEnabled)
            sel = bool(opt.state & QStyle.StateFlag.State_Selected)
            d = min(r.width(), r.height()) - 6
            dot = QRectF(r.center().x() - d / 2, r.center().y() - d / 2, d, d)
            pen = c["fg"] if this_month else c["faded"]
            if sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c["accent"])
                p.drawEllipse(dot)
                pen = c["on"]
                f.setWeight(QFont.Weight.DemiBold)
            elif enabled and opt.state & QStyle.StateFlag.State_MouseOver:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c["hover"])
                p.drawEllipse(dot)
            if not sel and day == c["today"]:
                ring = c["accent"]
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(ring)
                p.drawEllipse(dot.adjusted(1, 1, -1, -1))
                pen = ring
                f.setWeight(QFont.Weight.Bold)
            if not enabled:
                pen = c["off"]
            p.setFont(f)
            p.setPen(pen)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
            p.restore()

    class DatePopup(QFrame):
        """A small themed calendar: title, month with arrows, a clean day grid (today ringed in
        the theme color, days out of range faded), and an Until now button for end dates."""

        def __init__(self, parent, title, current, lo, hi, night, accent, now_button=False):
            super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.picked = lambda d: None
            fg, sub = ("#ececf0", "#9a9ca5") if night else ("#1d2733", "#7b8490")
            bg, line = ("#26272c", "255,255,255") if night else ("#ffffff", "29,39,51")
            on = themes.readable_text(accent)
            outer = QVBoxLayout(self)
            outer.setContentsMargins(14, 10, 14, 18)        # room for the shadow
            card = QFrame(self)
            card.setObjectName("hmDateCard")
            shadow = QGraphicsDropShadowEffect(card)
            shadow.setBlurRadius(28)
            shadow.setOffset(0, 6)
            shadow.setColor(QColor(0, 0, 0, 120 if night else 60))
            card.setGraphicsEffect(shadow)
            outer.addWidget(card)
            card.setStyleSheet(f"""
                #hmDateCard {{ background: {bg}; border: 1px solid rgba({line},.10); border-radius: 14px; }}
                QLabel {{ color: {fg}; background: transparent; }}
                QLabel#hmDateTitle {{ color: {sub}; font-size: 11px; font-weight: 600; letter-spacing: .5px; }}
                QLabel#hmDateMonth {{ font-size: 14px; font-weight: 600; }}
                QPushButton {{ border: none; background: transparent; color: {fg}; border-radius: 8px; }}
                QPushButton#hmNav {{ font-size: 16px; min-width: 28px; min-height: 26px; }}
                QPushButton#hmNav:hover, QPushButton#hmLink:hover {{ background: rgba({line},.08); }}
                QPushButton#hmNav:disabled {{ color: rgba({line},.2); }}
                QPushButton#hmLink {{ color: {sub}; padding: 5px 10px; font-size: 12px; }}
                QPushButton#hmNow {{ background: {accent}; color: {on}; padding: 6px 14px; font-size: 12px;
                                     font-weight: 600; }}
                QPushButton#hmNow:hover {{ background: {_mix(accent, "#ffffff", .14)}; }}
                QCalendarWidget QAbstractItemView {{ background: {bg}; outline: 0; border: none; font-size: 12px; }}
                QCalendarWidget QWidget {{ alternate-background-color: {bg}; background: {bg}; }}
            """)
            v = QVBoxLayout(card)
            v.setContentsMargins(14, 12, 14, 12)
            v.setSpacing(8)
            t = QLabel(title.upper())
            t.setObjectName("hmDateTitle")
            v.addWidget(t)

            nav = QHBoxLayout()
            self.month = QLabel()
            self.month.setObjectName("hmDateMonth")
            self.prev, self.next = QPushButton("‹"), QPushButton("›")
            for btn in (self.prev, self.next):
                btn.setObjectName("hmNav")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            nav.addWidget(self.month)
            nav.addStretch()
            nav.addWidget(self.prev)
            nav.addWidget(self.next)
            v.addLayout(nav)

            cal = self.cal = QCalendarWidget()
            cal.setNavigationBarVisible(False)
            cal.setGridVisible(False)
            cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
            cal.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.SingleLetterDayNames)
            cal.setFirstDayOfWeek(Qt.DayOfWeek.Monday if (_get_config() or {}).get("week_start") == "mon" else Qt.DayOfWeek.Sunday)
            q = lambda d: QDate(d.year, d.month, d.day)
            if lo:
                cal.setMinimumDate(q(lo))
            cal.setMaximumDate(q(hi))
            cal.setSelectedDate(q(current))
            now = datetime.datetime.now().date()
            alpha = lambda col, a: (lambda q: (q.setAlpha(a), q)[1])(QColor(col))
            colors = {"bg": QColor(bg), "fg": QColor(fg), "sub": QColor(sub), "accent": QColor(accent),
                      "on": QColor(on), "faded": alpha(fg, 95), "off": alpha(fg, 45),
                      "hover": alpha("#ffffff" if night else "#1d2733", 22), "today": now}
            view = cal.findChild(QTableView)
            if view is not None:
                view.setItemDelegate(DayCell(cal, colors))
                view.setMouseTracking(True)
                view.viewport().setMouseTracking(True)
                view.setShowGrid(False)
            cal.setMinimumSize(266, 214)
            v.addWidget(cal)

            foot = QHBoxLayout()
            go_today = QPushButton(tx("Today"))
            go_today.setObjectName("hmLink")
            go_today.setCursor(Qt.CursorShape.PointingHandCursor)
            go_today.clicked.connect(lambda: cal.setCurrentPage(now.year, now.month))
            foot.addWidget(go_today)
            foot.addStretch()
            if now_button:
                until = QPushButton(tx("Until now"))
                until.setObjectName("hmNow")
                until.setCursor(Qt.CursorShape.PointingHandCursor)
                until.clicked.connect(lambda: self._done(None))
                foot.addWidget(until)
            v.addLayout(foot)

            self.prev.clicked.connect(cal.showPreviousMonth)
            self.next.clicked.connect(cal.showNextMonth)
            cal.currentPageChanged.connect(lambda *_a: self._page())
            cal.clicked.connect(lambda d: self._done(datetime.date(d.year(), d.month(), d.day())))
            cal.activated.connect(lambda d: self._done(datetime.date(d.year(), d.month(), d.day())))
            self._page()

        def _page(self) -> None:
            y, m = self.cal.yearShown(), self.cal.monthShown()
            self.month.setText(f"{y}年{m}月" if lang.code == "zh" else f"{lang.month(datetime.date(y, m, 1))} {y}")
            lo, hi = self.cal.minimumDate(), self.cal.maximumDate()
            self.prev.setEnabled((y, m) > (lo.year(), lo.month()))
            self.next.setEnabled((y, m) < (hi.year(), hi.month()))

        def _done(self, day) -> None:
            self.close()
            self.picked(day)

        def open_at(self, pos) -> None:
            self.adjustSize()
            x, y = pos.x() - self.width() // 2, pos.y() + 8
            scr = self.parent().screen().availableGeometry() if self.parent() and self.parent().screen() else None
            if scr is not None:
                x = max(scr.left(), min(x, scr.right() - self.width()))
                if y + self.height() > scr.bottom():
                    y = pos.y() - self.height() - 8
            self.move(x, y)
            self.show()

    return DatePopup


def _DatePopup(*a, **k):
    global _DatePopupCls
    _ensure_setup()
    if _DatePopupCls is None:
        _DatePopupCls = _date_popup_class()
    return _DatePopupCls(*a, **k)


_DatePopupCls = None


def _alive(w) -> bool:
    return day_view._alive(w)


def show(deck_ids=None, scope: str = "") -> None:
    """Open the stats window (its own window, like the day view)."""
    global _win
    _ensure_setup()
    if mw.col is None or AnkiWebView is None:
        return
    if _win is None or not _alive(_win):
        _win = StatsWindow(mw)
    first = not _win.isVisible()
    _win._zoom_stack = []
    _win._zoom_override = None
    _win.load(_range, deck_ids, scope)
    _win.show()
    if first:
        day_view._fit_on_screen(_win)
    _win.raise_()
    _win.activateWindow()


def close() -> None:
    global _win
    if _win is not None and _alive(_win):
        _win.close()
    _win = None
