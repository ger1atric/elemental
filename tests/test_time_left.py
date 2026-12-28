"""Unit tests for addon/time_left.py — cache stamps, lazy rows, overview async, and calibration."""

from __future__ import annotations

import json
import os
import types

import pytest

from tests.helpers import FakeCollection, load_addon_module, make_fake_mw

time_left = load_addon_module("time_left")
estimator = load_addon_module("estimator")


class _FakeFuture:
    def __init__(self, value=None, exc: Exception | None = None) -> None:
        self._value = value
        self._exc = exc

    def result(self):
        if self._exc is not None:
            raise self._exc
        return self._value

    def exception(self):
        return self._exc


def _cost(n: int, mean: float) -> estimator.Cost:
    c = estimator.Cost()
    c.n = n
    c.mean = [mean] * estimator.DAY_NODES
    c.var = [1.0] * estimator.DAY_NODES
    return c


def _sample_est(rev_n: int = 10, new_n: int = 5, counts=(5, 0, 10)) -> dict:
    return {
        "reviews": {"n": rev_n, "mean": 300.0, "lo": 240.0, "hi": 360.0},
        "new": {"n": new_n, "mean": 180.0, "lo": 120.0, "hi": 240.0},
        "all": {"n": rev_n + new_n, "mean": 480.0, "lo": 360.0, "hi": 600.0},
        "counts": counts,
    }


@pytest.fixture(autouse=True)
def _reset_time_left(monkeypatch: pytest.MonkeyPatch, tmp_path):
    time_left._db_cache = None
    time_left._ov_cache.clear()
    time_left._ov_pending = None
    time_left._ov_gen = 0
    time_left._ov_model_seen = None
    time_left._ov_model_seq = 0
    time_left._ov_hooks_ready = False
    time_left._acc = None
    time_left._calib = None
    time_left._model = None
    time_left._model_gen = 0
    time_left._fitting = False
    time_left._last_when = None
    time_left._seen_when = None
    time_left.last_today = None
    monkeypatch.setattr(time_left, "_ACC_FILE", str(tmp_path / "time_accuracy.json"))
    monkeypatch.setattr(time_left, "_CALIB_FILE", str(tmp_path / "time_calib.json"))
    yield
    time_left._db_cache = None
    time_left._ov_cache.clear()
    time_left._ov_pending = None
    time_left._acc = None
    time_left._calib = None
    time_left._model = None
    time_left._last_when = None
    time_left._seen_when = None


class TestOnOpDbCache:
    def test_preserves_db_cache_on_synthetic_reset_when_stamp_unchanged(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        monkeypatch.setattr(time_left, "mw", mw)
        stamp = time_left._db_col_stamp()
        sentinel = ("k", {"raw": {}}, stamp)
        time_left._db_cache = sentinel

        # Synthetic reset after no-op sync: handler=None, same (mod, scm).
        changes = types.SimpleNamespace(card=True, deck_config=False)
        time_left._on_op(changes, handler=None)
        assert time_left._db_cache is sentinel

        # Unrelated op ignored even with non-None handler.
        unrelated = types.SimpleNamespace(card=False, deck_config=False)
        time_left._on_op(unrelated, handler=object())
        assert time_left._db_cache is sentinel

        # Stamp change invalidates even when handler=None.
        fake_col.conn.execute("UPDATE col SET mod = mod + 1")
        fake_col.conn.commit()
        time_left._on_op(changes, handler=None)
        assert time_left._db_cache is None

        # Non-None handler with card/deck_config invalidates even if stamp unchanged.
        stamp2 = time_left._db_col_stamp()
        time_left._db_cache = ("k", {}, stamp2)
        time_left._on_op(types.SimpleNamespace(card=False, deck_config=True), handler=object())
        assert time_left._db_cache is None


class TestLazyRowFormatting:
    def test_row_format_helpers_zero_work_and_learning_only(self) -> None:
        empty = {"n": 0, "mean": 0, "lo": 0, "hi": 0}
        work = {"n": 5, "mean": 180, "lo": 120, "hi": 240}
        new = {"n": 3, "mean": 90, "lo": 60, "hi": 120}

        assert time_left._time_inline(empty, empty) == ""
        assert time_left._time_beside(empty, empty) == ""
        assert "rt-dim" in time_left._time_cell(empty, empty)

        only_new_cell = time_left._time_cell(empty, new)
        assert "rt-only-new" in only_new_cell
        assert "rt-inline" in time_left._time_inline(work, new)
        assert "calm-t" in time_left._time_beside(work, new)

    def test_deck_browser_formats_only_visible_rows_and_respects_layout(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        monkeypatch.setattr(time_left, "mw", mw)
        cfg = {
            "time_estimate_enabled": True,
            "time_deck_column": True,
            "time_today_pill": True,
            "modern_deck_theme": True,
            "home_layout": "classic",
        }
        monkeypatch.setattr(time_left, "_get_config", lambda: dict(cfg))

        fake_model = types.SimpleNamespace(table1={1: 1}, wall=1.0, cutoff=fake_col.sched.day_cutoff)
        monkeypatch.setattr(time_left, "_get_model", lambda: fake_model)
        monkeypatch.setattr(estimator, "pace", lambda *a: [1.0] * estimator.DAY_NODES)
        monkeypatch.setattr(
            estimator, "card_costs",
            lambda *a: {
                1: (_cost(5, 60.0), _cost(2, 20.0)),
                2: (_cost(3, 30.0), _cost(0, 0.0)),  # collapsed subdeck
                3: (_cost(0, 0.0), _cost(2, 25.0)),   # learning-only deck
            },
        )
        monkeypatch.setattr(estimator, "new_cost", lambda m, top, cnt, ds: _cost(cnt, cnt * 10.0))
        monkeypatch.setattr(time_left, "_progress", lambda *a, **kw: (0.0, 0.0))

        sub = types.SimpleNamespace(deck_id=2, level=2, name="Parent::Hidden",
                                    review_count=3, learn_count=0, new_count=1, children=[])
        parent = types.SimpleNamespace(deck_id=1, level=1, name="Parent",
                                       review_count=5, learn_count=2, new_count=1, children=[sub])
        learn_only = types.SimpleNamespace(deck_id=3, level=1, name="LearnOnly",
                                           review_count=0, learn_count=2, new_count=0, children=[])
        tree = types.SimpleNamespace(deck_id=0, level=0, name="", children=[parent, learn_only])
        browser = types.SimpleNamespace(_render_data=types.SimpleNamespace(tree=tree))
        content = types.SimpleNamespace(
            tree=(
                "<table><tr><th class=optscol></th></tr>"
                "<tr class='deck current' id='1'><td>Parent</td><td align=center class=opts></td></tr>"
                "<tr class='deck' id='3'><td>LearnOnly</td><td align=center class=opts></td></tr>"
                "</table>"
            )
        )

        out = time_left.deck_browser(browser, content)
        assert "rt-today" in out
        assert "rt-time" in content.tree
        # Subdeck 2 was collapsed (absent from content.tree) -> not formatted lazily.
        assert 1 in time_left._db_cache[1]["cells"]
        assert 3 in time_left._db_cache[1]["cells"]
        assert 2 not in time_left._db_cache[1]["cells"]
        # Deck 3 had review_count == 0 -> zero work.
        assert time_left._db_cache[1]["raw"][3][0].n == 0

        # Aether layout places calm-t beside deck name instead of Time column.
        cfg["home_layout"] = "aether"
        content_aether = types.SimpleNamespace(
            tree="<tr class='deck' id='1'><td>Parent</td><td align=center class=opts></td></tr>"
        )
        time_left.deck_browser(browser, content_aether)
        assert "calm-t" in content_aether.tree
        assert "rt-th" not in content_aether.tree


class TestOverviewAsync:
    def _setup_ov(self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection, counts=(5, 0, 10)):
        mw = make_fake_mw(col=fake_col)
        mw.state = "overview"
        mw.col.sched.counts = lambda: counts
        mw.col.decks.get_current_id = lambda: 1
        monkeypatch.setattr(time_left, "mw", mw)
        monkeypatch.setattr(time_left, "_get_config", lambda: {
            "time_estimate_enabled": True, "time_overview": True, "time_desk_time": True,
        })
        return mw

    def test_overview_skips_when_only_learning_cards(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        self._setup_ov(monkeypatch, fake_col, counts=(0, 7, 0))
        content = types.SimpleNamespace(table="<table><tr><td>x</td></tr></table>")
        time_left.overview(None, content)
        assert "rt-ov-row" not in content.table

    def test_overview_rereads_tokens_after_prep_and_reserves_hidden_row(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = self._setup_ov(monkeypatch, fake_col)
        pending_done = []
        mw.taskman.run_in_background = lambda task, done, uses_collection=False: pending_done.append(done)

        def fake_prep(did, counts):
            # Simulate lazy model + calib load during estimate_prep().
            time_left._model_gen += 5
            time_left._calib = {"key": "lazy|1|1|v1", "calib": [[0.5, 1.0]]}
            return {"did": did, "counts": counts}

        monkeypatch.setattr(time_left, "estimate_prep", fake_prep)
        content = types.SimpleNamespace(table="<table><tr><td>counts</td></tr></table>")
        time_left.overview(None, content)
        assert 'id="rt-ov-row" style="visibility:hidden"' in content.table
        assert len(pending_done) == 1

        pending_done[0](_FakeFuture(_sample_est()))
        expected_key = (
            fake_col.path, 1, (5, 0, 10), int(fake_col.sched.day_cutoff), True,
            time_left._ov_model_token(), time_left._ov_cal_key(),
        )
        assert expected_key in time_left._ov_cache

    def test_overview_stale_gen_dropped_and_transient_error_keeps_cache(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = self._setup_ov(monkeypatch, fake_col)
        pending_done = []
        mw.taskman.run_in_background = lambda task, done, uses_collection=False: pending_done.append(done)
        monkeypatch.setattr(time_left, "estimate_prep", lambda did, counts: {"did": did, "counts": counts})

        # First call succeeds and populates cache.
        c1 = types.SimpleNamespace(table="<table><tr><td>x</td></tr></table>")
        time_left.overview(None, c1)
        gen1 = time_left._ov_gen
        pending_done[0](_FakeFuture(_sample_est()))
        assert len(time_left._ov_cache) == 1

        # Expire TTL so next call refreshes with stale pill visible.
        key = next(iter(time_left._ov_cache))
        ts, est = time_left._ov_cache[key]
        time_left._ov_cache[key] = (ts - 120.0, est)

        c2 = types.SimpleNamespace(table="<table><tr><td>x</td></tr></table>")
        time_left.overview(None, c2)
        assert "rt-ov" in c2.table
        # Transient error should NOT poison _ov_cache.
        pending_done[1](_FakeFuture(exc=RuntimeError("db locked")))
        assert time_left._ov_cache[key][1] == est

        # Stale gen result dropped.
        c3 = types.SimpleNamespace(table="<table><tr><td>x</td></tr></table>")
        time_left.overview(None, c3)
        assert time_left._ov_gen != gen1
        size_before = len(time_left._ov_cache)
        pending_done[0](_FakeFuture(_sample_est(rev_n=99)))
        assert len(time_left._ov_cache) == size_before

    def test_overview_op_invalidation_and_cache_max(self) -> None:
        for i in range(time_left._OV_CACHE_MAX):
            time_left._ov_cache[(i,)] = (0.0, _sample_est())
        assert len(time_left._ov_cache) == time_left._OV_CACHE_MAX

        time_left._ov_on_op(types.SimpleNamespace(card=True), None)
        assert time_left._ov_cache == {}


class TestFinishRollCalibAndLookupKey:
    def test_finish_roll_threshold_mode_and_escaping(self) -> None:
        time_left._last_when = ("left", 30, "30m")
        time_left._seen_when = ("left", 30 + time_left.ROLL_MIN - 1, "34m")
        assert time_left.finish_roll() == ""

        # Mode mismatch -> no roll.
        time_left._last_when = ("finish", 100, "10:00")
        time_left._seen_when = ("left", 120, "20m")
        assert time_left.finish_roll() == ""

        # Valid roll escapes HTML.
        time_left._last_when = ("left", 10, "<10m")
        time_left._seen_when = ("left", 25, "25m&")
        js = time_left.finish_roll()
        assert "&lt;10m" in js
        assert "25m&amp;" in js

    def test_calib_save_and_load_checks_mtime_and_size(self, tmp_path) -> None:
        acc_path = time_left._ACC_FILE
        calib_path = time_left._CALIB_FILE
        with open(acc_path, "w", encoding="utf-8") as f:
            json.dump({"key": "col|1|1|v", "result": {"calib": [[0.2, 1.1]]}}, f)

        time_left._calib_save("col|1|1|v", [[0.2, 1.1]])
        assert os.path.exists(calib_path)

        # Reset in-memory caches; matching stat loads from calib file.
        time_left._calib = None
        time_left._acc = None
        loaded = time_left._calib_load()
        assert loaded["calib"] == [[0.2, 1.1]]

        # Alter acc file size -> stale calib ignored and re-read from acc file.
        with open(acc_path, "w", encoding="utf-8") as f:
            json.dump({"key": "col|2|1|v", "result": {"calib": [[0.9, 0.85]]}}, f)
        time_left._calib = None
        time_left._acc = None
        reloaded = time_left._calib_load()
        assert reloaded["key"] == "col|2|1|v"
        assert reloaded["calib"] == [[0.9, 0.85]]

    def test_lookup_key_remaps_legacy_f_to_x(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(time_left, "_get_config", lambda: {"focus_lookup_key": "f"})
        assert time_left.lookup_key() == "x"
        monkeypatch.setattr(time_left, "_get_config", lambda: {"focus_lookup_key": "F"})
        assert time_left.lookup_key() == "x"
        monkeypatch.setattr(time_left, "_get_config", lambda: {"focus_lookup_key": "l"})
        assert time_left.lookup_key() == "l"
