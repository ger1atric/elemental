"""Zero-Anki tests for addon/stats_view.py."""

from __future__ import annotations

import datetime
import json
import pathlib
import re
import sqlite3
import subprocess
from types import SimpleNamespace

import pytest

from tests.helpers import load_addon_module

stats_view = load_addon_module("stats_view")
day_view = load_addon_module("day_view")


def _today(ro: int = 4) -> datetime.date:
    return (datetime.datetime.now() - datetime.timedelta(hours=ro)).date()


def _rid_at(d: datetime.date, hour: int = 12, minute: int = 0) -> int:
    return int(datetime.datetime(d.year, d.month, d.day, hour, minute, 0).timestamp() * 1000)


def _build_db(
    db_path: pathlib.Path,
    *,
    decks: dict[int, str] | None = None,
    cards: list[tuple[int, int, int, int]] | None = None,
    revlog: list[tuple[int, int, int, int, int, int]] | None = None,
) -> str:
    """Create a temporary SQLite collection matching stats_view queries and close it cleanly."""
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            """
            CREATE TABLE col (
                id integer PRIMARY KEY,
                crt integer NOT NULL DEFAULT 1700000000,
                mod integer NOT NULL DEFAULT 0,
                scm integer NOT NULL DEFAULT 0,
                ver integer NOT NULL DEFAULT 18,
                dty integer NOT NULL DEFAULT 0,
                usn integer NOT NULL DEFAULT 0,
                ls integer NOT NULL DEFAULT 0,
                conf text NOT NULL DEFAULT '{}',
                models text NOT NULL DEFAULT '{}',
                decks text NOT NULL DEFAULT '{}',
                dconf text NOT NULL DEFAULT '{}',
                tags text NOT NULL DEFAULT '{}'
            );
            CREATE TABLE decks (
                id integer PRIMARY KEY,
                name text NOT NULL
            );
            CREATE TABLE notes (
                id integer PRIMARY KEY,
                guid text NOT NULL DEFAULT 'g',
                mid integer NOT NULL DEFAULT 1,
                mod integer NOT NULL DEFAULT 0,
                usn integer NOT NULL DEFAULT 0,
                tags text NOT NULL DEFAULT '',
                flds text NOT NULL DEFAULT '',
                sfld text NOT NULL DEFAULT '',
                csum integer NOT NULL DEFAULT 0,
                flags integer NOT NULL DEFAULT 0,
                data text NOT NULL DEFAULT ''
            );
            CREATE TABLE cards (
                id integer PRIMARY KEY,
                nid integer NOT NULL,
                did integer NOT NULL,
                ord integer NOT NULL DEFAULT 0,
                mod integer NOT NULL DEFAULT 0,
                usn integer NOT NULL DEFAULT 0,
                type integer NOT NULL DEFAULT 2,
                queue integer NOT NULL DEFAULT 2,
                due integer NOT NULL DEFAULT 0,
                ivl integer NOT NULL DEFAULT 10,
                factor integer NOT NULL DEFAULT 2500,
                reps integer NOT NULL DEFAULT 1,
                lapses integer NOT NULL DEFAULT 0,
                left integer NOT NULL DEFAULT 0,
                odue integer NOT NULL DEFAULT 0,
                odid integer NOT NULL DEFAULT 0,
                flags integer NOT NULL DEFAULT 0,
                data text NOT NULL DEFAULT '{}'
            );
            CREATE TABLE revlog (
                id integer PRIMARY KEY,
                cid integer NOT NULL,
                usn integer NOT NULL DEFAULT 0,
                ease integer NOT NULL,
                ivl integer NOT NULL,
                lastIvl integer NOT NULL DEFAULT 0,
                factor integer NOT NULL DEFAULT 2500,
                time integer NOT NULL,
                type integer NOT NULL
            );
            """
        )
        conn.execute("INSERT INTO col (id) VALUES (1)")
        for did, name in (decks or {1: "Default"}).items():
            conn.execute("INSERT INTO decks (id, name) VALUES (?, ?)", (did, name))
        seen_nids = set()
        for cid, nid, did, ivl in (cards or []):
            if nid not in seen_nids:
                conn.execute(
                    "INSERT INTO notes (id, guid, sfld, flds) VALUES (?, ?, ?, ?)",
                    (nid, f"g{nid}", f"Front {nid}", f"Front {nid}\x1fBack {nid}"),
                )
                seen_nids.add(nid)
            conn.execute(
                "INSERT INTO cards (id, nid, did, ivl, type, queue) VALUES (?, ?, ?, ?, 2, 2)",
                (cid, nid, did, ivl),
            )
        for rid, cid, ease, ms, rtype, ivl in (revlog or []):
            conn.execute(
                "INSERT INTO revlog (id, cid, ease, ivl, time, type) VALUES (?, ?, ?, ?, ?, ?)",
                (rid, cid, ease, ivl, ms, rtype),
            )
        conn.commit()
    finally:
        conn.close()
    return str(db_path)


# ---------------------------------------------------------------------------
# collect() for "active" and bucket ISO bounds
# ---------------------------------------------------------------------------


def test_collect_active_finished_historical_deck(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    first_day = today - datetime.timedelta(days=40)
    last_day = today - datetime.timedelta(days=20)
    study_days = [
        first_day,
        first_day + datetime.timedelta(days=5),
        first_day + datetime.timedelta(days=12),
        last_day,
    ]
    revs = [
        (_rid_at(d, 12, i), 100 + i, 3, 2500, 1, 10)
        for i, d in enumerate(study_days)
    ]
    db = _build_db(
        tmp_path / "hist.anki2",
        cards=[(100 + i, 200 + i, 1, 10) for i in range(len(study_days))],
        revlog=revs,
    )

    data = stats_view.collect("active", [1], {}, None, db, 4)

    assert data["rng"] == "active"
    assert data["lo"] == first_day.isoformat()
    assert data["hi"] == last_day.isoformat()
    assert data["step"] == 1
    assert data["tiles"]["tail_days"] == 7
    assert data["tiles"]["span"] == 21
    assert data["tiles"]["days"] == len(study_days)
    assert len(data["buckets"]) == 21
    assert data["buckets"][0]["s"] == data["lo"]
    assert data["buckets"][-1]["e"] == data["hi"]
    for b in data["buckets"]:
        assert datetime.date.fromisoformat(b["s"]).isoformat() == b["s"]
        assert datetime.date.fromisoformat(b["e"]).isoformat() == b["e"]
        assert b["s"] == b["e"]


def test_collect_active_reviewed_today(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    first_day = today - datetime.timedelta(days=6)
    db = _build_db(
        tmp_path / "today.anki2",
        cards=[(1, 1, 1, 5)],
        revlog=[
            (_rid_at(first_day, 12, 0), 1, 3, 1800, 1, 5),
            (_rid_at(today, 12, 0), 1, 3, 1900, 1, 10),
        ],
    )

    data = stats_view.collect("active", [1], {}, None, db, 4)

    assert data["lo"] == first_day.isoformat()
    assert data["hi"] == today.isoformat()


def test_collect_active_single_day_deck(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    only_day = today - datetime.timedelta(days=10)
    db = _build_db(
        tmp_path / "single.anki2",
        cards=[(1, 1, 1, 5)],
        revlog=[
            (_rid_at(only_day, 10, 0), 1, 3, 1500, 0, 1),
            (_rid_at(only_day, 10, 5), 1, 3, 1200, 1, 3),
        ],
    )

    data = stats_view.collect("active", [1], {}, None, db, 4)

    assert data["tiles"]["span"] == 1
    assert data["step"] == 1
    assert len(data["buckets"]) == 1
    b = data["buckets"][0]
    assert b["s"] == b["e"] == data["lo"] == data["hi"] == only_day.isoformat()


@pytest.mark.parametrize(
    ("span_days", "expected_step", "expected_tail"),
    [
        (10, 1, 7),
        (80, 2, 28),
        (250, 7, 28),
        (500, 0, 90),
    ],
)
def test_collect_active_adaptive_bucketing_matches_custom(
    tmp_path: pathlib.Path,
    span_days: int,
    expected_step: int,
    expected_tail: int,
) -> None:
    today = _today(4)
    end_day = today - datetime.timedelta(days=5)
    start_day = end_day - datetime.timedelta(days=span_days - 1)

    assert stats_view._step("active", end_day, start_day) == expected_step
    assert stats_view._step("custom", end_day, start_day) == expected_step
    assert stats_view._tail_days("active", span_days) == expected_tail
    assert stats_view._tail_days("custom", span_days) == expected_tail

    db = _build_db(
        tmp_path / f"span_{span_days}.anki2",
        cards=[(1, 1, 1, 10)],
        revlog=[
            (_rid_at(start_day, 12, 0), 1, 3, 2000, 1, 5),
            (_rid_at(end_day, 12, 0), 1, 3, 2000, 1, 10),
        ],
    )
    active_data = stats_view.collect("active", [1], {}, None, db, 4)
    custom_cfg = {
        "stats_custom_start": start_day.isoformat(),
        "stats_custom_end": end_day.isoformat(),
    }
    custom_data = stats_view.collect("custom", [1], custom_cfg, None, db, 4)

    assert active_data["step"] == expected_step
    assert active_data["tiles"]["tail_days"] == expected_tail
    assert active_data["step"] == custom_data["step"]
    assert active_data["tiles"]["tail_days"] == custom_data["tiles"]["tail_days"]
    assert active_data["lo"] == start_day.isoformat()
    assert active_data["hi"] == end_day.isoformat()
    assert active_data["buckets"][0]["s"] == active_data["lo"]
    assert active_data["buckets"][-1]["e"] == active_data["hi"]
    assert len(active_data["buckets"]) == len(custom_data["buckets"])


def test_collect_active_excludes_manual_reschedules(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    d_early_resched = today - datetime.timedelta(days=60)
    d_first = today - datetime.timedelta(days=20)
    d_last = today - datetime.timedelta(days=10)
    d_late_resched = today - datetime.timedelta(days=1)

    db = _build_db(
        tmp_path / "resched.anki2",
        cards=[(1, 1, 1, 15)],
        revlog=[
            (_rid_at(d_early_resched, 12, 0), 1, 0, 0, 4, 10),
            (_rid_at(d_first, 12, 0), 1, 3, 2000, 1, 12),
            (_rid_at(d_last, 12, 0), 1, 3, 2000, 1, 15),
            (_rid_at(d_late_resched, 12, 0), 1, 0, 0, 4, 20),
        ],
    )

    data = stats_view.collect("active", [1], {}, None, db, 4)

    assert data["lo"] == d_first.isoformat()
    assert data["hi"] == d_last.isoformat()


def test_collect_active_clamps_future_reviews_and_handles_all_future(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    past_day = today - datetime.timedelta(days=8)
    future_day_1 = today + datetime.timedelta(days=3)
    future_day_2 = today + datetime.timedelta(days=7)

    mixed_db = _build_db(
        tmp_path / "mixed_future.anki2",
        cards=[(1, 1, 1, 10)],
        revlog=[
            (_rid_at(past_day, 12, 0), 1, 3, 2000, 1, 5),
            (_rid_at(future_day_1, 12, 0), 1, 3, 2000, 1, 10),
        ],
    )
    mixed = stats_view.collect("active", [1], {}, None, mixed_db, 4)
    assert mixed["lo"] == past_day.isoformat()
    assert mixed["hi"] <= today.isoformat()
    assert mixed["hi"] == today.isoformat()

    all_future_db = _build_db(
        tmp_path / "all_future.anki2",
        cards=[(1, 1, 1, 10)],
        revlog=[
            (_rid_at(future_day_1, 12, 0), 1, 3, 2000, 1, 5),
            (_rid_at(future_day_2, 12, 0), 1, 3, 2000, 1, 10),
        ],
    )
    all_future = stats_view.collect("active", [1], {}, None, all_future_db, 4)
    assert not all_future.get("empty")
    assert all_future["hi"] <= today.isoformat()
    assert all_future["lo"] <= all_future["hi"]
    assert all_future["tiles"]["n"] == 0


def test_collect_active_empty_deck(tmp_path: pathlib.Path) -> None:
    db = _build_db(tmp_path / "empty.anki2", cards=[(1, 1, 1, 0)], revlog=[])
    assert stats_view.collect("active", [1], {}, None, db, 4) == {"empty": True, "rng": "active"}


def test_collect_active_scoped_deck_ids(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    d1_lo = today - datetime.timedelta(days=30)
    d1_hi = today - datetime.timedelta(days=25)
    d2_lo = today - datetime.timedelta(days=12)
    d2_hi = today - datetime.timedelta(days=5)

    db = _build_db(
        tmp_path / "scoped.anki2",
        decks={1: "Deck A", 2: "Deck B"},
        cards=[(1, 1, 1, 10), (2, 2, 2, 10)],
        revlog=[
            (_rid_at(d1_lo, 12, 0), 1, 3, 1500, 1, 5),
            (_rid_at(d1_hi, 12, 0), 1, 3, 1500, 1, 10),
            (_rid_at(d2_lo, 12, 0), 2, 3, 1500, 1, 5),
            (_rid_at(d2_hi, 12, 0), 2, 3, 1500, 1, 10),
        ],
    )

    a = stats_view.collect("active", [1], {}, None, db, 4)
    b = stats_view.collect("active", [2], {}, None, db, 4)

    assert (a["lo"], a["hi"]) == (d1_lo.isoformat(), d1_hi.isoformat())
    assert (b["lo"], b["hi"]) == (d2_lo.isoformat(), d2_hi.isoformat())


def test_collect_bucket_iso_bounds_daily_and_multiday(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    old_day = today - datetime.timedelta(days=200)
    recent_day = today - datetime.timedelta(days=2)
    db = _build_db(
        tmp_path / "bounds.anki2",
        cards=[(1, 1, 1, 20)],
        revlog=[
            (_rid_at(old_day, 12, 0), 1, 3, 1500, 1, 5),
            (_rid_at(recent_day, 12, 0), 1, 3, 1500, 1, 20),
        ],
    )

    daily = stats_view.collect("month", [1], {}, None, db, 4)
    assert daily["step"] == 1
    assert all(b["s"] == b["e"] for b in daily["buckets"])
    assert daily["buckets"][0]["s"] == daily["lo"]
    assert daily["buckets"][-1]["e"] == daily["hi"]

    yearly = stats_view.collect("year", [1], {}, None, db, 4)
    assert yearly["step"] == 7
    assert all(b["s"] <= b["e"] for b in yearly["buckets"])
    assert yearly["buckets"][0]["s"] == yearly["lo"]
    assert yearly["buckets"][-1]["e"] == yearly["hi"]

    long_active = stats_view.collect("active", [1], {}, None, db, 4)
    assert long_active["step"] == 7
    assert all(b["s"] <= b["e"] for b in long_active["buckets"])
    assert long_active["buckets"][0]["s"] == long_active["lo"]
    assert long_active["buckets"][-1]["e"] == long_active["hi"]


# ---------------------------------------------------------------------------
# shown_dates()
# ---------------------------------------------------------------------------


def test_shown_dates_active_all_and_custom(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(day_view, "_rollover", lambda: 4)
    today = _today(4)

    assert stats_view.shown_dates("active", {}, None, None) == (None, None, False)
    assert stats_view.shown_dates("active", {}, "2025-01-01", "2025-02-01") == (
        datetime.date(2025, 1, 1),
        datetime.date(2025, 2, 1),
        False,
    )
    assert stats_view.shown_dates("active", {}, "2025-01-01", today.isoformat()) == (
        datetime.date(2025, 1, 1),
        today,
        False,
    )

    assert stats_view.shown_dates("all", {}, None, None) == (None, today, True)
    assert stats_view.shown_dates("all", {}, "2024-06-01", today.isoformat()) == (
        datetime.date(2024, 6, 1),
        today,
        True,
    )

    assert stats_view.shown_dates(
        "custom", {"stats_custom_start": "2025-03-01", "stats_custom_end": ""}, None, None
    ) == (datetime.date(2025, 3, 1), today, True)
    assert stats_view.shown_dates(
        "custom", {"stats_custom_start": "2025-03-01", "stats_custom_end": "2025-03-20"}, None, None
    ) == (datetime.date(2025, 3, 1), datetime.date(2025, 3, 20), False)


# ---------------------------------------------------------------------------
# _span_card_ids()
# ---------------------------------------------------------------------------


def test_span_card_ids_rollover_filters_and_deduplication(tmp_path: pathlib.Path) -> None:
    # Use fixed winter dates to avoid DST transition ambiguity around local 04:00.
    d_prev = datetime.date(2025, 1, 14)
    d_curr = datetime.date(2025, 1, 15)

    db = _build_db(
        tmp_path / "span_cids.anki2",
        decks={1: "Deck 1", 2: "Deck 2"},
        cards=[
            (10, 10, 1, 5),
            (11, 11, 1, 5),
            (12, 12, 2, 5),
            (13, 13, 1, 5),
        ],
        revlog=[
            # 03:30 on d_curr belongs to d_prev under ro=4
            (_rid_at(d_curr, 3, 30), 10, 3, 1000, 1, 5),
            # 04:30 on d_curr belongs to d_curr; card 11 reviewed twice in d_curr
            (_rid_at(d_curr, 4, 30), 11, 3, 1000, 1, 5),
            (_rid_at(d_curr, 15, 0), 11, 3, 1000, 1, 8),
            # Deck 2 review on d_curr
            (_rid_at(d_curr, 10, 0), 12, 3, 1000, 1, 5),
            # Manual reschedule (type >= 4) on d_curr must be excluded
            (_rid_at(d_curr, 11, 0), 13, 0, 0, 4, 10),
        ],
    )

    assert stats_view._span_card_ids(db, [1], 4, d_prev, d_prev) == [10]
    assert stats_view._span_card_ids(db, [1], 4, d_curr, d_curr) == [11]
    assert stats_view._span_card_ids(db, [2], 4, d_curr, d_curr) == [12]
    assert stats_view._span_card_ids(db, None, 4, d_curr, d_curr) == [11, 12]
    assert stats_view._span_card_ids(db, [1], 4, d_prev, d_curr) == [10, 11]
    assert stats_view._span_card_ids(db, [1], 4, d_curr, d_prev) == []


# ---------------------------------------------------------------------------
# StatsWindow date-bound helpers
# ---------------------------------------------------------------------------


def _make_win_stub(
    monkeypatch: pytest.MonkeyPatch,
    cfg: dict,
    shown: tuple[str, str | None, str | None],
):
    saved: list[dict] = []
    loaded: list[tuple[str, object, str]] = []
    monkeypatch.setattr(stats_view, "_get_config", lambda: cfg)
    win = stats_view.StatsWindow.__new__(stats_view.StatsWindow)
    win.deck_ids = [1]
    win.scope = "Deck 1"
    win._shown = shown
    win._zoom_stack = []
    win._zoom_override = None
    win._set_dates = lambda **kw: saved.append(kw)
    win.load = lambda rng, deck_ids, scope: loaded.append((rng, deck_ids, scope))
    return win, saved, loaded


def test_stats_window_helpers_preserve_shown_bounds_over_stale_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(day_view, "_rollover", lambda: 4)
    today = _today(4)
    stale_cfg = {
        "stats_custom_start": "2020-01-01",
        "stats_custom_end": "2020-01-10",
    }

    # Year range (now=True)
    year_lo = today - datetime.timedelta(days=363)
    win, saved, _ = _make_win_stub(monkeypatch, stale_cfg, ("year", year_lo.isoformat(), today.isoformat()))
    assert win._shown_bounds(today) == (year_lo, today, True)

    new_start = today - datetime.timedelta(days=30)
    win._set_from(new_start)
    assert saved[-1] == {"start": new_start, "end": None}

    new_end = today - datetime.timedelta(days=5)
    win._set_to(new_end)
    assert saved[-1] == {"start": year_lo, "end": new_end}

    # Active Range (hi < today, now=False)
    act_lo = today - datetime.timedelta(days=40)
    act_hi = today - datetime.timedelta(days=15)
    win, saved, _ = _make_win_stub(monkeypatch, stale_cfg, ("active", act_lo.isoformat(), act_hi.isoformat()))
    assert win._shown_bounds(today) == (act_lo, act_hi, False)

    win._set_from(today - datetime.timedelta(days=25))
    assert saved[-1] == {"start": today - datetime.timedelta(days=25), "end": act_hi}

    win._set_to(today - datetime.timedelta(days=10))
    assert saved[-1] == {"start": act_lo, "end": today - datetime.timedelta(days=10)}

    # Custom range
    c_start = today - datetime.timedelta(days=20)
    c_end = today - datetime.timedelta(days=7)
    custom_cfg = {"stats_custom_start": c_start.isoformat(), "stats_custom_end": c_end.isoformat()}
    win, saved, _ = _make_win_stub(monkeypatch, custom_cfg, ("custom", c_start.isoformat(), c_end.isoformat()))
    assert win._shown_bounds(today) == (c_start, c_end, False)

    win._set_from(today - datetime.timedelta(days=14))
    assert saved[-1] == {"start": today - datetime.timedelta(days=14), "end": c_end}

    win._set_to(today)
    assert saved[-1] == {"start": c_start, "end": None}


def test_stats_window_helpers_inversion_clamping_and_zoom_span(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(day_view, "_rollover", lambda: 4)
    today = _today(4)

    act_lo = today - datetime.timedelta(days=30)
    act_hi = today - datetime.timedelta(days=10)
    win, saved, loaded = _make_win_stub(monkeypatch, {}, ("active", act_lo.isoformat(), act_hi.isoformat()))

    # Start past keep_end clamps end up to start
    late_start = today - datetime.timedelta(days=4)
    win._set_from(late_start)
    assert saved[-1] == {"start": late_start, "end": late_start}

    # Start >= today clears end to None ("until now")
    win._set_from(today + datetime.timedelta(days=2))
    assert saved[-1] == {"start": today, "end": None}

    # End before keep_start clamps start down to end
    early_end = today - datetime.timedelta(days=45)
    win._set_to(early_end)
    assert saved[-1] == {"start": early_end, "end": early_end}

    # _zoom_span swaps inverted args and maps end >= today to None without calling _set_dates
    saved_before_zoom = len(saved)
    s = today - datetime.timedelta(days=12)
    e = today - datetime.timedelta(days=5)
    win._zoom_span(e, s)
    assert len(saved) == saved_before_zoom
    assert win._zoom_override == (s, e)
    assert win._zoom_stack == [("active", None)]
    assert loaded[-1] == ("custom", [1], "Deck 1")

    win._zoom_span(s, today)
    assert len(saved) == saved_before_zoom
    assert win._zoom_override == (s, None)
    assert win._zoom_stack[-1] == ("active", (s, e))

    win._zoom_span(today + datetime.timedelta(days=3), s)
    assert len(saved) == saved_before_zoom
    assert win._zoom_override == (s, None)


# ---------------------------------------------------------------------------
# _zoom_bounds() smart minimum zoom windowing
# ---------------------------------------------------------------------------


def test_zoom_bounds_expands_narrow_bars_and_respects_boundaries() -> None:
    today = datetime.date(2026, 4, 10)
    lo = today - datetime.timedelta(days=89)  # 90-day range [2026-01-11 .. 2026-04-10]
    hi = today

    # 2-day middle bar expands symmetrically to 14 days centered on the 2-day bar
    mid_s = today - datetime.timedelta(days=45)
    mid_e = today - datetime.timedelta(days=44)
    zs, ze = stats_view._zoom_bounds(mid_s, mid_e, lo, hi, today)
    assert (ze - zs).days + 1 == 14
    assert (mid_s - zs).days == 6
    assert (ze - mid_e).days == 6

    # 2-day rightmost bar shifts left to 14 days ending at bound_hi (no overflow past hi or today)
    zs, ze = stats_view._zoom_bounds(today - datetime.timedelta(days=1), today, lo, hi, today)
    assert ze == today
    assert zs == today - datetime.timedelta(days=13)
    assert (ze - zs).days + 1 == 14

    # Even if hi is in the future, bound_hi does not exceed today
    zs, ze = stats_view._zoom_bounds(
        today - datetime.timedelta(days=1),
        today,
        lo,
        today + datetime.timedelta(days=5),
        today,
    )
    assert ze == today
    assert zs == today - datetime.timedelta(days=13)

    # 2-day leftmost bar shifts right to 14 days starting at bound_lo
    zs, ze = stats_view._zoom_bounds(lo, lo + datetime.timedelta(days=1), lo, hi, today)
    assert zs == lo
    assert ze == lo + datetime.timedelta(days=13)
    assert (ze - zs).days + 1 == 14

    # Clipped 3-day bar on an Active Range ending in the past stays inside [lo, hi]
    past_lo = today - datetime.timedelta(days=60)
    past_hi = today - datetime.timedelta(days=20)
    zs, ze = stats_view._zoom_bounds(past_hi - datetime.timedelta(days=2), past_hi, past_lo, past_hi, today)
    assert zs >= past_lo
    assert ze == past_hi
    assert (ze - zs).days + 1 == 14

    # Full 7-day week bar stays exact 7 days
    w_s = today - datetime.timedelta(days=20)
    w_e = today - datetime.timedelta(days=14)
    assert stats_view._zoom_bounds(w_s, w_e, lo, hi, today) == (w_s, w_e)

    # Full 31-day month bar stays exact 31 days
    m_s = datetime.date(2026, 3, 1)
    m_e = datetime.date(2026, 3, 31)
    assert stats_view._zoom_bounds(m_s, m_e, datetime.date(2025, 1, 1), hi, today) == (m_s, m_e)

    # Inverted start > end is normalized cleanly (both narrow and week+ spans)
    assert stats_view._zoom_bounds(mid_e, mid_s, lo, hi, today) == (
        mid_s - datetime.timedelta(days=6),
        mid_e + datetime.timedelta(days=6),
    )
    assert stats_view._zoom_bounds(w_e, w_s, lo, hi, today) == (w_s, w_e)


# ---------------------------------------------------------------------------
# StatsWindow zoom stack & non-destructive override
# ---------------------------------------------------------------------------


def _make_zoom_win(
    monkeypatch: pytest.MonkeyPatch,
    cfg: dict,
    initial_shown: tuple[str, str | None, str | None],
    range_bounds: dict[str, tuple[str | None, str | None]] | None = None,
):
    writes: list[dict] = []
    loads: list[tuple[str, object, str]] = []
    monkeypatch.setattr(stats_view, "_get_config", lambda: cfg)
    monkeypatch.setattr(
        stats_view,
        "_write_config",
        lambda data, clear_caches=False: writes.append(dict(data)),
    )

    bounds_map = dict(range_bounds or {})
    bounds_map.setdefault(initial_shown[0], (initial_shown[1], initial_shown[2]))

    win = stats_view.StatsWindow.__new__(stats_view.StatsWindow)
    win.deck_ids = [1]
    win.scope = "Deck 1"
    win._shown = initial_shown
    win._zoom_stack = []
    win._zoom_override = None

    def fake_load(rng: str, deck_ids, scope: str) -> None:
        loads.append((rng, deck_ids, scope))
        if rng == "custom":
            eff = win._effective_cfg()
            s, e, _ = stats_view.shown_dates("custom", eff, None, None)
            win._shown = ("custom", s.isoformat() if s else None, e.isoformat() if e else None)
        else:
            lo_s, hi_s = bounds_map.get(rng, (None, None))
            win._shown = (rng, lo_s, hi_s)

    win.load = fake_load
    return win, writes, loads


@pytest.mark.parametrize("start_rng", ["year", "active", "custom"])
def test_stats_window_zoom_stack_non_destructive_from_any_range(
    monkeypatch: pytest.MonkeyPatch,
    start_rng: str,
) -> None:
    monkeypatch.setattr(day_view, "_rollover", lambda: 4)
    today = _today(4)

    saved_start = (today - datetime.timedelta(days=100)).isoformat()
    saved_end = (today - datetime.timedelta(days=10)).isoformat()
    cfg = {
        "stats_custom_start": saved_start,
        "stats_custom_end": saved_end,
    }
    if start_rng == "year":
        shown = ("year", (today - datetime.timedelta(days=363)).isoformat(), today.isoformat())
    elif start_rng == "active":
        shown = ("active", (today - datetime.timedelta(days=80)).isoformat(), (today - datetime.timedelta(days=5)).isoformat())
    else:
        shown = ("custom", saved_start, saved_end)

    win, writes, loads = _make_zoom_win(monkeypatch, cfg, shown)

    bar_s = today - datetime.timedelta(days=40)
    bar_e = today - datetime.timedelta(days=34)
    win._zoom_span(bar_s, bar_e)

    assert writes == []
    assert cfg == {"stats_custom_start": saved_start, "stats_custom_end": saved_end}
    assert win._zoom_stack == [(start_rng, None)]
    assert win._zoom_override == (bar_s, bar_e)
    assert loads[-1] == ("custom", [1], "Deck 1")

    eff = win._effective_cfg()
    assert eff["stats_custom_start"] == bar_s.isoformat()
    assert eff["stats_custom_end"] == bar_e.isoformat()
    assert cfg["stats_custom_start"] == saved_start
    assert cfg["stats_custom_end"] == saved_end

    win._zoom_out()
    assert writes == []
    assert win._zoom_stack == []
    assert win._zoom_override is None
    assert loads[-1] == (start_rng, [1], "Deck 1")
    assert win._effective_cfg() == cfg


def test_stats_window_multi_level_zoom_and_reset_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(day_view, "_rollover", lambda: 4)
    today = _today(4)
    all_lo = today - datetime.timedelta(days=400)
    cfg = {"stats_custom_start": "2024-01-01", "stats_custom_end": "2024-02-01"}
    win, writes, loads = _make_zoom_win(
        monkeypatch,
        cfg,
        ("all", all_lo.isoformat(), today.isoformat()),
        range_bounds={
            "all": (all_lo.isoformat(), today.isoformat()),
            "month": ((today - datetime.timedelta(days=29)).isoformat(), today.isoformat()),
        },
    )

    # _zoom_out() on empty stack is a no-op
    win._zoom_out()
    assert loads == []
    assert win._zoom_stack == []
    assert win._zoom_override is None

    # Level 1: zoom into a 31-day month bar
    m_s = today - datetime.timedelta(days=90)
    m_e = today - datetime.timedelta(days=60)
    win._zoom_span(m_s, m_e)
    assert win._zoom_stack == [("all", None)]
    assert win._zoom_override == (m_s, m_e)

    # Level 2: zoom into a 2-day bar inside that month -> expands to 14 days inside [m_s, m_e]
    d_s = today - datetime.timedelta(days=76)
    d_e = today - datetime.timedelta(days=75)
    win._zoom_span(d_s, d_e)
    expected_l2 = (d_s - datetime.timedelta(days=6), d_e + datetime.timedelta(days=6))
    assert win._zoom_stack == [("all", None), ("custom", (m_s, m_e))]
    assert win._zoom_override == expected_l2
    assert writes == []

    # Pop level 2 -> restores level 1
    win._zoom_out()
    assert win._zoom_stack == [("all", None)]
    assert win._zoom_override == (m_s, m_e)
    assert loads[-1] == ("custom", [1], "Deck 1")

    # Pop level 1 -> restores "all" with no override
    win._zoom_out()
    assert win._zoom_stack == []
    assert win._zoom_override is None
    assert loads[-1] == ("all", [1], "Deck 1")

    # _set_dates() clears zoom stack and override while saving new custom dates
    win._zoom_span(m_s, m_e)
    assert win._zoom_stack == [("all", None)]
    new_s = today - datetime.timedelta(days=20)
    new_e = today - datetime.timedelta(days=10)
    win._set_dates(start=new_s, end=new_e)
    assert win._zoom_stack == []
    assert win._zoom_override is None
    assert writes[-1] == {"stats_custom_start": new_s.isoformat(), "stats_custom_end": new_e.isoformat()}
    assert loads[-1] == ("custom", [1], "Deck 1")

    # Switching range via _on_cmd clears zoom stack and override
    win._zoom_span(new_s, new_e)
    assert len(win._zoom_stack) == 1
    assert win._zoom_override is not None
    win._on_cmd("stats:range:month")
    assert win._zoom_stack == []
    assert win._zoom_override is None
    assert loads[-1] == ("month", [1], "Deck 1")


# ---------------------------------------------------------------------------
# page() HTML smoke test
# ---------------------------------------------------------------------------


def test_page_html_smoke_and_escaped_js(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    d1 = today - datetime.timedelta(days=5)
    db = _build_db(
        tmp_path / "page.anki2",
        decks={1: "Deck </script><script>alert(1)</script>"},
        cards=[(1, 1, 1, 5)],
        revlog=[
            (_rid_at(d1, 12, 0), 1, 3, 2000, 0, 1),
            (_rid_at(today, 12, 0), 1, 3, 2000, 1, 5),
        ],
    )
    data = stats_view.collect("active", [1], {}, None, db, 4)
    html_out = stats_view.page(data, night=False, cfg={}, scope="Deck <script>")

    assert "<div id='ctx' role='menu' aria-hidden='true'></div>" in html_out
    assert 'data-r="active"' in html_out
    assert "Active Range" in html_out
    assert "Deck &lt;script&gt;" in html_out

    # Extract <script>...</script> and ensure </script> wasn't broken and JS parses cleanly.
    scripts = re.findall(r"<script>(.*?)</script>", html_out, re.S)
    assert len(scripts) == 1
    assert "</script>" not in scripts[0]
    proc = subprocess.run(
        ["node", "-e", "const vm=require('vm');let s='';process.stdin.on('data',d=>s+=d).on('end',()=>new vm.Script(s));"],
        input=scripts[0],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_page_can_zoom_out_renders_or_omits_zout_button(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    d1 = today - datetime.timedelta(days=5)
    db = _build_db(
        tmp_path / "zout.anki2",
        cards=[(1, 1, 1, 5)],
        revlog=[
            (_rid_at(d1, 12, 0), 1, 3, 2000, 0, 1),
            (_rid_at(today, 12, 0), 1, 3, 2000, 1, 5),
        ],
    )
    data = stats_view.collect("active", [1], {}, None, db, 4)

    html_with_zout = stats_view.page(data, night=False, cfg={}, scope="Deck 1", can_zoom_out=True)
    assert '<button class="btn zout" id="zout">← Zoom out</button>' in html_with_zout
    assert '"can_zoom_out": true' in html_with_zout

    html_without_zout = stats_view.page(data, night=False, cfg={}, scope="Deck 1", can_zoom_out=False)
    assert 'id="zout"' not in html_without_zout
    assert '"can_zoom_out": false' in html_without_zout


def test_page_renders_scope_button_and_descriptive_zoom_out_label(tmp_path: pathlib.Path) -> None:
    today = _today(4)
    d1 = today - datetime.timedelta(days=5)
    db = _build_db(
        tmp_path / "scope_zlabel.anki2",
        cards=[(1, 1, 1, 5)],
        revlog=[
            (_rid_at(d1, 12, 0), 1, 3, 2000, 0, 1),
            (_rid_at(today, 12, 0), 1, 3, 2000, 1, 5),
        ],
    )
    data = stats_view.collect("active", [1], {}, None, db, 4)

    html_out = stats_view.page(
        data,
        night=False,
        cfg={},
        scope="Deck 1",
        can_zoom_out=True,
        zoom_out_label="Back to Active Range",
    )

    assert 'id="hm-scope"' in html_out
    assert '<button class="btn zout" id="zout">← Back to Active Range</button>' in html_out
    assert '"zoom_out_label": "Back to Active Range"' in html_out


# ---------------------------------------------------------------------------
# _zoom_out_label(), _on_cmd(), _zoom_span(), _browse_span(), scope & show()
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("prev_rng", "expected"),
    [
        ("active", "Back to Active Range"),
        ("year", "Back to Year"),
        ("quarter", "Back to 3 months"),
        ("month", "Back to 30 days"),
        ("all", "Back to All time"),
        ("custom", "Back to Custom"),
        (None, "Zoom out"),
        ("unknown", "Zoom out"),
    ],
)
def test_zoom_out_label(prev_rng: str | None, expected: str) -> None:
    assert stats_view._zoom_out_label(prev_rng) == expected


def test_stats_window_on_cmd_routing_and_malformed_payloads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    monkeypatch.setattr(day_view, "_rollover", lambda: 4)
    today = _today(4)
    win, _saved, _loads = _make_win_stub(
        monkeypatch,
        {},
        ("year", (today - datetime.timedelta(days=363)).isoformat(), today.isoformat()),
    )

    events: list[tuple] = []
    win._set_to = lambda d: events.append(("to", d))
    win._zoom_span = lambda s, e, exact=False: events.append(("zoom_span", s, e, exact))
    win._zoom_out = lambda: events.append(("zoom_out",))
    win._browse_span = lambda s, e: events.append(("browse_span", s, e))

    monkeypatch.setattr(day_view, "show", lambda s, dids, sc: events.append(("day", s, dids, sc)))
    monkeypatch.setattr(day_view, "_ensure_setup", lambda: events.append(("ensure_setup",)))
    monkeypatch.setattr(day_view, "_edit_note", lambda s: events.append(("note", s)))
    monkeypatch.setattr(stats_view, "_pick_scope_popup", lambda w: events.append(("pick_scope", w is win)))

    scheduled: list[int] = []

    def fake_single_shot(msec: int, fn) -> None:
        scheduled.append(msec)
        fn()

    monkeypatch.setattr(sys.modules["aqt.qt"].QTimer, "singleShot", fake_single_shot)

    d_start = (today - datetime.timedelta(days=10)).isoformat()
    d_end = (today - datetime.timedelta(days=3)).isoformat()

    win._on_cmd(f"stats:to:{d_end}")
    win._on_cmd(f"stats:zoom:{d_start}:{d_end}")
    win._on_cmd(f"stats:brush:{d_start}:{d_end}")
    win._on_cmd("stats:zoom_out")
    win._on_cmd(f"stats:day:{d_start}")
    win._on_cmd(f"stats:note:{d_start}")
    win._on_cmd(f"stats:browse_span:{d_start}:{d_end}")
    win._on_cmd("stats:pick:scope")

    assert scheduled == [0, 0, 0, 0]
    assert events == [
        ("to", datetime.date.fromisoformat(d_end)),
        ("zoom_span", datetime.date.fromisoformat(d_start), datetime.date.fromisoformat(d_end), False),
        ("zoom_span", datetime.date.fromisoformat(d_start), datetime.date.fromisoformat(d_end), True),
        ("zoom_out",),
        ("day", d_start, [1], "Deck 1"),
        ("ensure_setup",),
        ("note", d_start),
        ("browse_span", datetime.date.fromisoformat(d_start), datetime.date.fromisoformat(d_end)),
        ("pick_scope", True),
    ]

    events.clear()
    scheduled.clear()
    for bad in (
        "stats:day:bad",
        "stats:zoom:onlyone",
        "stats:brush:bad:date",
        "stats:browse_span:bad",
        "stats:to:bad",
    ):
        assert win._on_cmd(bad) is None
    assert events == []
    assert scheduled == []


def test_stats_window_zoom_span_exact_brush_vs_bar_expansion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(day_view, "_rollover", lambda: 4)
    today = _today(4)
    lo = today - datetime.timedelta(days=29)
    win, _saved, loads = _make_win_stub(
        monkeypatch,
        {},
        ("month", lo.isoformat(), today.isoformat()),
    )

    brush_s = today - datetime.timedelta(days=10)
    brush_e = today - datetime.timedelta(days=7)  # 4-day brush
    win._zoom_span(brush_s, brush_e, exact=True)
    assert win._zoom_override == (brush_s, brush_e)
    assert (win._zoom_override[1] - win._zoom_override[0]).days + 1 == 4
    assert loads[-1] == ("custom", [1], "Deck 1")

    bar_s = today - datetime.timedelta(days=15)
    bar_e = today - datetime.timedelta(days=14)  # 2-day bar
    win._zoom_span(bar_s, bar_e, exact=False)
    zs, ze = win._zoom_override
    assert (ze - zs).days + 1 == 14
    assert zs == bar_s - datetime.timedelta(days=6)
    assert ze == bar_e + datetime.timedelta(days=6)


def test_stats_window_browse_span(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
) -> None:
    monkeypatch.setattr(day_view, "_rollover", lambda: 4)
    elemental_browser = load_addon_module("elemental_browser")
    today = _today(4)
    d_single = today - datetime.timedelta(days=3)
    d_multi_start = today - datetime.timedelta(days=8)
    d_empty = today - datetime.timedelta(days=20)

    db = _build_db(
        tmp_path / "browse_span.anki2",
        decks={1: "Deck A", 2: "Deck B"},
        cards=[(101, 201, 1, 10), (102, 202, 2, 10)],
        revlog=[
            (_rid_at(d_single, 12, 0), 101, 3, 1500, 1, 10),
            (_rid_at(d_single, 12, 5), 102, 3, 1500, 1, 10),
            (_rid_at(d_multi_start, 12, 0), 101, 3, 1500, 1, 8),
        ],
    )
    monkeypatch.setattr(stats_view.mw, "col", SimpleNamespace(path=db))

    opened: list[tuple] = []
    monkeypatch.setattr(
        elemental_browser,
        "open_cards",
        lambda cids, label, query=None, ordered=False: opened.append((list(cids), label, query, ordered)),
    )

    win = stats_view.StatsWindow.__new__(stats_view.StatsWindow)
    win.deck_ids = [1, 2]
    win.scope = "Deck A"

    # Single-day with deck_ids set -> prop:rated=-3 + did: prefix
    win._browse_span(d_single, d_single)
    assert len(opened) == 1
    cids, label, query, ordered = opened[-1]
    assert cids == [101, 102]
    assert "Studied on " in label
    assert query == "did:1,2 prop:rated=-3"
    assert ordered is False

    # Multi-day -> empty query + Studied {span} label
    win._browse_span(d_multi_start, d_single)
    assert len(opened) == 2
    cids, label, query, ordered = opened[-1]
    assert cids == [101, 102]
    assert label == f"Studied {stats_view._span(d_multi_start, d_single)}"
    assert query == ""
    assert ordered is False

    # Empty cids -> early return without calling open_cards
    count_before = len(opened)
    win._browse_span(d_empty, d_empty)
    assert len(opened) == count_before


def test_stats_window_set_scope_clears_zoom_and_reloads_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loads: list[tuple[str, object, str]] = []
    monkeypatch.setattr(stats_view, "_range", "quarter")

    win = stats_view.StatsWindow.__new__(stats_view.StatsWindow)
    win.deck_ids = [1]
    win.scope = "Deck 1"
    win._zoom_stack = [("quarter", None)]
    win._zoom_override = (datetime.date(2026, 1, 1), datetime.date(2026, 1, 14))
    win.load = lambda rng, deck_ids, scope: loads.append((rng, deck_ids, scope))

    win._set_scope([2, 3], "Deck 2")

    assert win._zoom_stack == []
    assert win._zoom_override is None
    assert loads == [("quarter", [2, 3], "Deck 2")]


def test_show_clears_zoom_state_when_window_already_visible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple] = []
    fake_win = SimpleNamespace(
        isVisible=lambda: True,
        _zoom_stack=[("year", None)],
        _zoom_override=(datetime.date(2026, 2, 1), datetime.date(2026, 2, 14)),
        load=lambda rng, dids, sc: calls.append(("load", rng, dids, sc)),
        show=lambda: calls.append(("show",)),
        raise_=lambda: calls.append(("raise_",)),
        activateWindow=lambda: calls.append(("activateWindow",)),
    )

    monkeypatch.setattr(stats_view, "_ensure_setup", lambda: None)
    monkeypatch.setattr(stats_view, "AnkiWebView", object)
    monkeypatch.setattr(stats_view, "_win", fake_win)
    monkeypatch.setattr(stats_view, "_alive", lambda w: w is fake_win)
    monkeypatch.setattr(stats_view, "_range", "year")
    monkeypatch.setattr(stats_view.mw, "col", SimpleNamespace(path="dummy.anki2"))
    monkeypatch.setattr(day_view, "_fit_on_screen", lambda w: calls.append(("fit",)))

    stats_view.show([9], "Deck 9")

    assert fake_win._zoom_stack == []
    assert fake_win._zoom_override is None
    assert calls == [
        ("load", "year", [9], "Deck 9"),
        ("show",),
        ("raise_",),
        ("activateWindow",),
    ]


def test_stats_window_load_clears_zoom_override_for_non_custom_range(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
) -> None:
    time_left = load_addon_module("time_left")
    monkeypatch.setattr(day_view, "_rollover", lambda: 4)
    monkeypatch.setattr(stats_view, "_get_config", lambda: {})
    monkeypatch.setattr(stats_view, "_range", "custom")
    monkeypatch.setattr(time_left, "enabled", lambda: False)
    monkeypatch.setattr(time_left, "_is_night", lambda: False)
    monkeypatch.setattr(time_left, "_backdrop", lambda: None)
    monkeypatch.setattr(time_left, "_glass_opacity", lambda: 0.45)

    db = _build_db(tmp_path / "load_clear.anki2", cards=[(1, 1, 1, 5)], revlog=[])
    monkeypatch.setattr(stats_view.mw, "col", SimpleNamespace(path=db))
    bg_tasks: list[tuple] = []
    monkeypatch.setattr(
        stats_view.mw.taskman,
        "run_in_background",
        lambda task, done, uses_collection=False: bg_tasks.append((task, done, uses_collection)),
    )

    win = stats_view.StatsWindow.__new__(stats_view.StatsWindow)
    win.deck_ids = [1]
    win.scope = "Deck 1"
    win._req = 0
    win._shown = ("custom", "2026-01-01", "2026-01-14")
    win._zoom_stack = [("year", None)]
    win._zoom_override = (datetime.date(2026, 1, 1), datetime.date(2026, 1, 14))
    html_calls: list[str] = []
    win.web = SimpleNamespace(setHtml=lambda h: html_calls.append(h))

    win.load("month", [1], "Deck 1")

    assert win._zoom_override is None
    assert stats_view._range == "month"
    assert len(html_calls) == 1
    assert len(bg_tasks) == 1
