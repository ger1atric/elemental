"""Unit tests for addon/startup_cache.py."""

from __future__ import annotations

import os
import pathlib
import pickle
import time

import aqt
import pytest

from tests.helpers import load_addon_module


@pytest.fixture()
def sc(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path):
    mod = load_addon_module("startup_cache")
    cache_dir = tmp_path / "user_files"
    cache_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(mod, "_dir", str(cache_dir))
    mod.reset()
    mod.setup("1.2.3")
    yield mod
    mod.reset()


def _set_profile(name: str) -> None:
    aqt.mw.pm.name = name


class TestStartupCacheHistory:
    def test_exact_roundtrip_and_tuple_restoration(self, sc):
        col = "/tmp/col.anki2"
        base = ["deck:1", "view:rev"]
        rows = [("2026-01-01", 10, 5000), ("2026-01-02", 20, 9000)]
        sc.history_put(col, base, bound=100, fp=(5, 999), rows=rows)

        # Reset memory cache to verify disk reload.
        sc.reset()
        got = sc.history_exact(col, base, bound=100, fp=(5, 999))
        assert got == [tuple(r) for r in rows]
        assert all(isinstance(r, tuple) for r in got)

        # Mismatched boundary or fingerprint returns None.
        assert sc.history_exact(col, base, bound=101, fp=(5, 999)) is None
        assert sc.history_exact(col, base, bound=100, fp=(6, 999)) is None

    def test_history_older_ordering_and_strict_bound(self, sc):
        col = "/tmp/col.anki2"
        base = ["scope:all"]
        # Store entries with distinct keys so they aren't replaced, or inspect direct store
        # Wait: history_put replaces entries with the same base key!
        # Seed multiple bounds for the same base directly in the store to verify sorting & strict < bound.
        with sc._lock:
            st = sc._store("history", col)
            st["entries"] = [
                {"key": base, "bound": 100, "fp": [1, 1], "rows": [[1]], "used": 1},
                {"key": base, "bound": 300, "fp": [3, 3], "rows": [[3]], "used": 3},
                {"key": base, "bound": 200, "fp": [2, 2], "rows": [[2]], "used": 2},
                {"key": base, "bound": 400, "fp": [4, 4], "rows": [[4]], "used": 4},
                {"key": ["other"], "bound": 250, "fp": [9, 9], "rows": [[9]], "used": 5},
            ]

        older = sc.history_older(col, base, bound=300)
        assert [e["bound"] for e in older] == [200, 100]

        older_all = sc.history_older(col, base, bound=999)
        assert [e["bound"] for e in older_all] == [400, 300, 200, 100]

        assert sc.history_older(col, base, bound=100) == []

    def test_history_cap_eviction(self, sc, monkeypatch):
        col = "/tmp/col.anki2"
        t = 1000.0

        def fake_time():
            nonlocal t
            t += 1.0
            return t

        monkeypatch.setattr(time, "time", fake_time)
        for i in range(sc.HISTORY_KEEP + 4):
            sc.history_put(col, [f"scope:{i}"], bound=100 + i, fp=[i, i], rows=[(i,)])

        with sc._lock:
            entries = sc._store("history", col)["entries"]
        assert len(entries) == sc.HISTORY_KEEP
        keys = [e["key"][0] for e in entries]
        assert keys == [f"scope:{i}" for i in range(sc.HISTORY_KEEP + 3, 3, -1)]


class TestStartupCacheForecastAndJournal:
    def test_forecast_roundtrip_and_band_tuples(self, sc):
        col = "/tmp/col.anki2"
        key = ("deck", (1, 2), True)
        band = {"2026-05-01": (10, 20), "2026-05-02": (15, 25)}
        sc.forecast_put(col, key, 12345.5, [10, 20, 30], band)

        sc.reset()
        when, forecast, got_band = sc.forecast_get(col, key)
        assert when == 12345.5
        assert forecast == [10, 20, 30]
        assert got_band == band
        assert all(isinstance(v, tuple) for v in got_band.values())

    def test_forecast_cap_eviction(self, sc):
        col = "/tmp/col.anki2"
        for i in range(sc.FORECAST_KEEP + 3):
            sc.forecast_put(col, ("k", i), float(i), [i], {})

        for i in range(3):
            assert sc.forecast_get(col, ("k", i)) is None
        for i in range(3, sc.FORECAST_KEEP + 3):
            assert sc.forecast_get(col, ("k", i)) is not None

    def test_journal_roundtrip_and_frozenset(self, sc):
        col = "/tmp/col.anki2"
        key = ("journal", "2026-05-01", "all")
        rev = {30, 10, 20}
        new = {5, 1}
        sc.journal_put(col, key, mod=999, rev=rev, new=new)

        sc.reset()
        mod_val, got_rev, got_new = sc.journal_get(col, key)
        assert mod_val == 999
        assert got_rev == frozenset(rev) and isinstance(got_rev, frozenset)
        assert got_new == frozenset(new) and isinstance(got_new, frozenset)

        with sc._lock:
            raw = sc._store("journal", col)["entries"][0]
        assert raw["rev"] == [10, 20, 30]
        assert raw["new"] == [1, 5]

    def test_journal_cap_eviction(self, sc, monkeypatch):
        col = "/tmp/col.anki2"
        t = 500.0

        def fake_time():
            nonlocal t
            t += 1.0
            return t

        monkeypatch.setattr(time, "time", fake_time)
        for i in range(sc.JOURNAL_KEEP + 3):
            sc.journal_put(col, ("j", i), i, {i}, set())

        assert sc.journal_get(col, ("j", 0)) is None
        assert sc.journal_get(col, ("j", sc.JOURNAL_KEEP + 2)) is not None


class TestStartupCacheModelAndInvalidation:
    def test_model_roundtrip_and_version_invalidation(self, sc):
        payload = {"mu": {("review", 0): 1.5}, "sigma": 0.42, "values": [1, 2, 3]}
        key = ("/tmp/col.anki2", 1000)
        sc.model_put(key, payload)
        assert sc.model_get(key) == payload
        assert sc.model_get(("/tmp/col.anki2", 1001)) is None

        # Changing version invalidates model.
        sc.setup("2.0.0")
        assert sc.model_get(key) is None

    def test_version_and_col_invalidation_clears_json_store(self, sc):
        col_a = "/tmp/a.anki2"
        col_b = "/tmp/b.anki2"
        sc.history_put(col_a, ["k"], 10, (1, 1), [(1,)])
        assert sc.history_exact(col_a, ["k"], 10, (1, 1)) == [(1,)]

        # Different collection clears store.
        assert sc.history_exact(col_b, ["k"], 10, (1, 1)) is None
        assert sc.history_exact(col_a, ["k"], 10, (1, 1)) is None

        # Different version clears store.
        sc.history_put(col_a, ["k"], 10, (1, 1), [(1,)])
        sc.setup("9.9.9")
        assert sc.history_exact(col_a, ["k"], 10, (1, 1)) is None

    def test_corrupt_json_and_pickle_return_none(self, sc):
        col = "/tmp/col.anki2"
        json_path = sc._file("history", "json")
        pathlib.Path(json_path).write_text("{not valid json", encoding="utf-8")
        sc.reset()
        assert sc.history_exact(col, ["k"], 10, (1, 1)) is None

        bin_path = sc._file("model", "bin")
        pathlib.Path(bin_path).write_bytes(b"corrupt\x00pickle\x01bytes")
        assert sc.model_get(("k",)) is None

        # Valid outer pickle with corrupt zlib payload also fails gracefully.
        pathlib.Path(bin_path).write_bytes(pickle.dumps((("1.2.3", "k"), b"bad-zlib")))
        assert sc.model_get(("k",)) is None

    def test_atomic_write_leaves_no_tmp_files(self, sc):
        sc.history_put("/tmp/col.anki2", ["k"], 10, (1, 1), [(1, 2)])
        sc.model_put(("k",), {"ok": True})
        files = os.listdir(sc._dir)
        assert not any(f.endswith(".tmp") for f in files)
        assert any(f.endswith(".json") for f in files)
        assert any(f.endswith(".bin") for f in files)

    def test_profile_name_sanitization(self, sc):
        _set_profile("My Profile: 2026/01 <test>!")
        path = sc._file("history", "json")
        basename = os.path.basename(path)
        assert basename.startswith("startup_")
        assert basename.endswith("_history.json")
        for bad in (" ", ":", "/", "<", ">", "!"):
            assert bad not in basename
