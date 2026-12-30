"""Unit tests for addon/estimator.py."""

from __future__ import annotations

import json
import math
import pathlib

import pytest

from tests.helpers import load_addon_module, make_fake_col


@pytest.fixture()
def est():
    mod = load_addon_module("estimator")
    mod._mem_cache.clear()
    yield mod
    mod._mem_cache.clear()


def _make_simple_model(est, cutoff: int = 1_700_086_400):
    m = est.Model()
    m.cutoff = cutoff
    m.mu = {
        ("review", 0): math.log(8.0),
        ("review", 1): math.log(12.0),
        ("new", 0): math.log(10.0),
        ("new", 1): math.log(14.0),
        ("learn", 0): math.log(6.0),
        ("learn", 1): math.log(9.0),
        ("relearn", 0): math.log(7.0),
        ("relearn", 1): math.log(10.0),
    }
    m.sigma = 0.5
    m.level = 0.0
    m.innov_sd = 0.1
    m.pool_level = 0.0
    m.table1 = [min(math.exp(est.GRID_LO + i * est.GRID_STEP), est.CAP) for i in range(est.GRID_N)]
    m.table2 = [v * v for v in m.table1]
    m.lapse = (15.0, 225.0)
    m.learn = (20.0, 450.0)
    m.new_all = (30.0, 1000.0)
    m.new = {"Default": (25.0, 700.0)}
    m.fail_rate = 0.1
    return m


def _seed_synthetic_revlog(col, cutoff: int, n_reviews: int = 260, include_manual: bool = True):
    """Populate col with cards & revlog spanning 20 past days for _fit()."""
    today_ms = (cutoff - 86400) * 1000
    for cid in range(1, 21):
        col.conn.execute(
            "INSERT INTO cards (id, nid, did, type, queue, due, data) VALUES (?, ?, 1, 2, 2, 1, ?)",
            (cid, cid, json.dumps({"s": 10.0, "decay": 0.5, "lrt": cutoff - 5 * 86400})),
        )
    rid = today_ms - 25 * 86400 * 1000
    for i in range(n_reviews):
        cid = (i % 20) + 1
        day_offset = (i // 13)
        t_ms = today_ms - (22 - day_offset) * 86400 * 1000 + (i % 13) * 10_000
        if t_ms >= today_ms:
            t_ms = today_ms - 1000 - (i * 10)
        rtype = 0 if i < 20 else (2 if i % 11 == 0 else 1)
        ease = 1 if i % 7 == 0 else 3
        ms = 5000 + (i % 5) * 1500
        col.conn.execute(
            "INSERT INTO revlog (id, cid, ease, ivl, lastIvl, factor, time, type) VALUES (?, ?, ?, 5, 3, 2500, ?, ?)",
            (t_ms, cid, ease, ms, rtype),
        )
    if include_manual:
        # type == 4 (manual/reschedule) should be ignored by _fit and done_today.
        col.conn.execute(
            "INSERT INTO revlog (id, cid, ease, ivl, lastIvl, factor, time, type) VALUES (?, 1, 0, 10, 5, 2500, 60000, 4)",
            (today_ms - 500,),
        )
    col.conn.commit()


class TestCostAndSummarize:
    def test_cost_add_scaling_and_variance(self, est):
        a = est.Cost()
        a.n = 2
        a.mean = [10.0] * est.DAY_NODES
        a.var = [4.0] * est.DAY_NODES

        b = est.Cost()
        b.n = 3
        b.mean = [5.0] * est.DAY_NODES
        b.var = [2.0] * est.DAY_NODES

        a.add(b, scale=2.0)
        assert a.n == 5
        assert a.mean[0] == pytest.approx(20.0)
        assert a.var[0] == pytest.approx(8.0)

    def test_summarize_empty_and_monotonic(self, est):
        empty = est.summarize(est.Cost())
        assert empty == {"mean": 0.0, "lo": 0.0, "hi": 0.0, "n": 0}

        c = est.Cost()
        c.n = 10
        c.mean = [100.0 + i for i in range(est.DAY_NODES)]
        c.var = [400.0] * est.DAY_NODES
        s = est.summarize(c)
        assert s["n"] == 10
        assert 0.0 <= s["lo"] <= s["mean"] <= s["hi"]


class TestCorrectionAndMathHelpers:
    def test_correction_at_empty_interp_and_clamp(self, est):
        assert est.correction_at([], 0.5, 100.0) == (1.0, -est.Z80, est.Z80)
        assert est.correction_at([(0.0, 0.0, 0.0, 0.0, 1.0, -1.2, 1.2, 2.0, 8.0)], 0.5, 0.0) == (
            1.0,
            -est.Z80,
            est.Z80,
        )

        # Two-point table: level interpolates from 0.0 to 0.2.
        table = [
            (0.2, 0.0, 0.0, 4.0, 1.0, -1.0, 1.0, 2.0, 8.0),
            (0.8, 0.2, 0.0, 4.0, 1.0, -1.5, 1.5, 2.0, 8.0),
        ]
        mult_mid, zlo_mid, zhi_mid = est.correction_at(table, 0.5, math.exp(4.0))
        assert mult_mid == pytest.approx(math.exp(0.1))
        assert zlo_mid == pytest.approx(-1.25)
        assert zhi_mid == pytest.approx(1.25)

        # Clamped below and above progress range.
        mult_lo, _, _ = est.correction_at(table, -1.0, math.exp(4.0))
        mult_hi, _, _ = est.correction_at(table, 2.0, math.exp(4.0))
        assert mult_lo == pytest.approx(1.0)
        assert mult_hi == pytest.approx(math.exp(0.2))

    def test_corrected_passthrough_and_scaling(self, est):
        s = {"mean": 100.0, "lo": 80.0, "hi": 125.0, "n": 5}
        assert est.corrected(s, 0.5, 100.0, []) is s
        assert est.corrected({"mean": 0.0, "lo": 0.0, "hi": 0.0, "n": 0}, 0.5, 100.0, [(0.0, 0.1, 0.0, 4.0, 1.0, -1.2, 1.2, 2.0, 8.0)])["n"] == 0

        table = [(0.0, math.log(1.5), 0.0, 4.0, 1.0, -1.0, 1.0, 2.0, 8.0)]
        out = est.corrected(s, 0.5, math.exp(4.0), table)
        assert out["mean"] == pytest.approx(150.0)
        assert out["lo"] < out["mean"] < out["hi"]

    def test_log_sd(self, est):
        sd = est.log_sd(100.0, 80.0, 125.0)
        assert sd > 0
        # Floors lo at 5% of mean.
        sd_floored = est.log_sd(100.0, 0.0, 100.0)
        assert sd_floored > 0

    def test_memory_and_retrievability_edge_cases(self, est):
        assert est._memory(1, "") is None
        assert est._memory(2, "{bad json") is None
        assert est._memory(3, json.dumps({"s": 12.0, "decay": 0.5, "lrt": 1000})) == (12.0, 0.5, 1000)

        # Missing data / zero stability fall back to default.
        assert est._retrievability("{}", 1000, 2000, 0.85) == 0.85
        assert est._retrievability(json.dumps({"s": 0.0, "lrt": 1000}), None, 2000, 0.85) == 0.85
        # Negative elapsed days clamps elapsed to 0 -> retrievability 1.0.
        assert est._retrievability(json.dumps({"s": 10.0, "lrt": 5000}), None, 1000, 0.85) == pytest.approx(1.0)
        # Positive elapsed days lowers retrievability below 1.0.
        r = est._retrievability(json.dumps({"s": 10.0, "lrt": 1000}), None, 1000 + 10 * 86400, 0.85)
        assert r == pytest.approx(0.9, abs=1e-4)

    def test_day_rollover(self, est):
        cutoff = 1_700_086_400
        assert est._day((cutoff - 1) * 1000, cutoff) == -1
        assert est._day((cutoff - 86400) * 1000, cutoff) == -1
        assert est._day((cutoff - 86401) * 1000, cutoff) == -2


class TestFitAndCollectionQueries:
    def test_fit_empty_and_synthetic_collection(self, est, tmp_path: pathlib.Path):
        cutoff = 1_700_086_400
        empty_col = make_fake_col(tmp_path, filename="empty.anki2", day_cutoff=cutoff)
        try:
            m_empty = est._fit(empty_col.conn, cutoff)
            assert m_empty.mu == {}
            assert m_empty.table1 == []
        finally:
            empty_col.close()

        col = make_fake_col(tmp_path, filename="synth.anki2", day_cutoff=cutoff)
        try:
            _seed_synthetic_revlog(col, cutoff, n_reviews=260)
            m = est._fit(col.conn, cutoff)
            assert ("review", 0) in m.mu
            assert len(m.table1) == est.GRID_N
            assert len(m.table2) == est.GRID_N
            assert m.wall >= 1.0
            assert 0.0 <= m.fail_rate <= 1.0
            # Direct fit() via read-only sqlite connection works too.
            m2 = est.fit(col.path, cutoff)
            assert len(m2.table1) == est.GRID_N
        finally:
            col.close()

    def test_card_costs_new_cost_pace_and_done_today(self, est, tmp_path: pathlib.Path):
        cutoff = 1_700_086_400
        col = make_fake_col(tmp_path, filename="costs.anki2", day_cutoff=cutoff, today=10)
        try:
            col.conn.execute(
                "INSERT INTO cards (id, nid, did, type, queue, due, data) VALUES (1, 1, 1, 2, 2, 10, ?)",
                (json.dumps({"s": 10.0, "decay": 0.5, "lrt": cutoff - 5 * 86400}),),
            )
            col.conn.execute(
                "INSERT INTO cards (id, nid, did, type, queue, due, data) VALUES (2, 2, 1, 1, 1, ?, '{}')",
                (cutoff - 100,),
            )
            # Today's answers (including one manual type==4 which must be excluded).
            today_start_ms = (cutoff - 86400) * 1000
            col.conn.execute(
                "INSERT INTO revlog (id, cid, ease, ivl, lastIvl, factor, time, type) VALUES (?, 1, 3, 5, 3, 2500, 10000, 1)",
                (today_start_ms + 1000,),
            )
            col.conn.execute(
                "INSERT INTO revlog (id, cid, ease, ivl, lastIvl, factor, time, type) VALUES (?, 1, 0, 5, 3, 2500, 60000, 4)",
                (today_start_ms + 2000,),
            )
            col.conn.commit()

            m = _make_simple_model(est, cutoff=cutoff)
            ds = est.pace(m, col.conn, cutoff)
            assert len(ds) == est.DAY_NODES

            costs = est.card_costs(m, col.conn, today=10, cutoff=cutoff, now=float(cutoff), ds=ds, dids=[1])
            assert 1 in costs
            rev_c, lrn_c = costs[1]
            assert rev_c.n == 1
            assert lrn_c.n == 1

            nc = est.new_cost(m, "Default", 4, ds)
            assert nc.n == 4
            assert nc.total() > 0

            assert est.done_today(col.conn, cutoff) == pytest.approx(10.0)
            assert est.done_today(col.conn, cutoff, dids=[1]) == pytest.approx(10.0)
            assert est.done_today(col.conn, cutoff, dids=[999]) == pytest.approx(0.0)
        finally:
            col.close()

    def test_lock_stats_lock_in_focus_and_drifting(self, est, tmp_path: pathlib.Path):
        assert est.lock_stats([]) is None
        st = est.lock_stats([0.1, 0.2, 1.5, 0.3], points=True)
        assert st["n"] == 4
        assert st["score"] == pytest.approx(0.75)
        assert len(st["box"]) == 5
        assert len(st["points"]) == 4

        assert est.is_lookup(0.0, 1) is True
        assert est.is_lookup(0.0, 2) is True
        assert est.is_lookup(0.0, est.SCROLLED) is True
        assert est.is_lookup(5.0, 0, away_is_lookup=False) is False
        assert est.is_lookup(5.0, 0, away_is_lookup=True) is True

        assert est.drifting((4, 20)) is True
        assert est.drifting((3, 20)) is False
        assert est.drifting((4, 19)) is False

        cutoff = 1_700_086_400
        col = make_fake_col(tmp_path, filename="focus.anki2", day_cutoff=cutoff, today=10)
        try:
            today_ms = (cutoff - 86400) * 1000
            for i in range(est.FOCUS_WINDOW):
                # Slow stalled answers (> 3x 8s and >= 25s)
                col.conn.execute(
                    "INSERT INTO revlog (id, cid, ease, ivl, lastIvl, factor, time, type) VALUES (?, 1, 3, 5, 3, 2500, 40000, 1)",
                    (today_ms + (i + 1) * 60_000,),
                )
            col.conn.commit()
            m = _make_simple_model(est, cutoff=cutoff)
            f = est.focus(m, col.conn, cutoff)
            assert f == (est.FOCUS_WINDOW, est.FOCUS_WINDOW)
            assert est.drifting(f) is True

            # Lookup log marks the first answer as excluded.
            rid0 = today_ms + 60_000
            log = {1: [(rid0, 10.0, 30.0, 0.0, 1)]}
            li = est.lock_in(m, col.conn, cutoff, log=log)
            assert li["lookups"] == 1
            assert li["n"] == est.FOCUS_WINDOW - 1
        finally:
            col.close()
