"""Unit tests for addon/journal.py — past-day rebuild, async caching, and live recording."""

from __future__ import annotations

import datetime
import sqlite3
import types
import zlib

import pytest

from tests.helpers import FakeCollection, load_addon_module, make_fake_col, make_fake_mw

journal = load_addon_module("journal")
estimator = load_addon_module("estimator")
startup_cache = load_addon_module("startup_cache")


def _day_ms(d: datetime.date, hour: int = 12) -> int:
    dt = datetime.datetime(d.year, d.month, d.day, hour, 0, 0)
    return int(dt.timestamp() * 1000)


class _FakeFuture:
    def __init__(self, value=None, exc: Exception | None = None) -> None:
        self._value = value
        self._exc = exc

    def result(self):
        if self._exc is not None:
            raise self._exc
        return self._value


@pytest.fixture(autouse=True)
def _reset_journal(monkeypatch: pytest.MonkeyPatch):
    journal._cache.clear()
    journal._cache_fp.clear()
    journal._active_key.clear()
    journal._wanted_key.clear()
    journal._dirty.clear()
    journal._failed_at.clear()
    journal._running.clear()
    journal._scope_cache = None
    journal._nothing = None
    journal._hooks_ready = False
    yield
    journal._cache.clear()
    journal._cache_fp.clear()
    journal._active_key.clear()
    journal._wanted_key.clear()
    journal._dirty.clear()
    journal._failed_at.clear()
    journal._running.clear()
    journal._scope_cache = None
    journal._nothing = None
    journal._hooks_ready = False


def _insert_card(col: FakeCollection, cid: int, nid: int, did: int = 1, *, queue: int = 2,
                 ctype: int = 2, due: int = 0, odid: int = 0, odue: int = 0) -> None:
    col.conn.execute(
        "INSERT INTO notes (id, guid, mid, mod) VALUES (?, ?, 1, 0) ON CONFLICT(id) DO NOTHING",
        (nid, f"g{nid}"),
    )
    col.conn.execute(
        "INSERT INTO cards (id, nid, did, queue, type, due, odid, odue) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (cid, nid, did, queue, ctype, due, odid, odue),
    )
    col.conn.commit()


def _insert_rev(col: FakeCollection, rid: int, cid: int, rtype: int = 1,
                ivl: int = 1, last_ivl: int = 1, ease: int = 3) -> None:
    col.conn.execute(
        "INSERT INTO revlog (id, cid, ease, ivl, lastIvl, factor, time, type) VALUES (?, ?, ?, ?, ?, 2500, 1000, ?)",
        (rid, cid, ease, ivl, last_ivl, rtype),
    )
    col.conn.commit()


class TestCompute:
    def test_last_ivl_postpone_and_advance(self, fake_col: FakeCollection) -> None:
        today = datetime.date(2025, 1, 20)
        d1 = datetime.date(2025, 1, 10)
        d2 = datetime.date(2025, 1, 15)
        d3 = datetime.date(2025, 1, 18)

        # Card 1: reviewed on d1 with ivl=2 (original due d12), then postponed so d3's lastIvl=8 -> due d18.
        _insert_card(fake_col, cid=101, nid=1, did=1, queue=2, ctype=2, due=105)
        _insert_rev(fake_col, _day_ms(d1), 101, rtype=1, ivl=2, last_ivl=1)
        _insert_rev(fake_col, _day_ms(d3), 101, rtype=1, ivl=10, last_ivl=8)

        # Another card reviewed on d2 so d2 is in rev_any.
        _insert_card(fake_col, cid=102, nid=2, did=1, queue=2, ctype=2, due=105)
        _insert_rev(fake_col, _day_ms(d2), 102, rtype=1, ivl=10, last_ivl=5)

        rev, _ = journal.compute(fake_col.conn, rollover=4, today=today,
                                 groups={1: 1}, limits={1: (200, 20)}, sched_today=100)
        # Because lastIvl=8, card 101 was due on d18 (not d12), so d2 (Jan 15) was NOT held up.
        assert d2.isoformat() in rev

        # Now test advance: lastIvl=3 moves due to d13, holding up d2 (Jan 15) until d3 (Jan 18).
        fake_col.conn.execute("UPDATE revlog SET lastIvl = 3 WHERE id = ?", (_day_ms(d3),))
        fake_col.conn.commit()
        rev_adv, _ = journal.compute(fake_col.conn, rollover=4, today=today,
                                     groups={1: 1}, limits={1: (200, 20)}, sched_today=100)
        assert d2.isoformat() not in rev_adv

    def test_fsrs_reschedule_preserves_last_answer_day(self, fake_col: FakeCollection) -> None:
        today = datetime.date(2025, 1, 20)
        d1 = datetime.date(2025, 1, 10)
        d_resched = datetime.date(2025, 1, 13)
        d_mid = datetime.date(2025, 1, 15)
        d_next = datetime.date(2025, 1, 17)

        # rtype=5 on d13 sets ivl=6 counted from d1 (Jan 10 -> due Jan 16), NOT from d13 (Jan 19).
        _insert_card(fake_col, cid=201, nid=10, did=1, queue=2, ctype=2, due=110)
        _insert_rev(fake_col, _day_ms(d1), 201, rtype=1, ivl=10, last_ivl=5)
        _insert_rev(fake_col, _day_ms(d_resched), 201, rtype=5, ivl=6, last_ivl=10)
        _insert_rev(fake_col, _day_ms(d_next), 201, rtype=1, ivl=12, last_ivl=0)

        # Card 202 answered on d15 so d15 is in rev_any.
        _insert_card(fake_col, cid=202, nid=11, did=1, queue=2, ctype=2, due=110)
        _insert_rev(fake_col, _day_ms(d_mid), 202, rtype=1, ivl=10, last_ivl=5)

        rev, _ = journal.compute(fake_col.conn, rollover=4, today=today,
                                 groups={1: 1}, limits={1: (200, 20)}, sched_today=100)
        # Due from d1 + 6 = Jan 16, so Jan 15 is NOT held up.
        assert d_mid.isoformat() in rev

        # If ivl=4 from d1 (Jan 14), then Jan 15 IS held up until Jan 17.
        fake_col.conn.execute("UPDATE revlog SET ivl = 4 WHERE id = ?", (_day_ms(d_resched),))
        fake_col.conn.commit()
        rev_hold, _ = journal.compute(fake_col.conn, rollover=4, today=today,
                                      groups={1: 1}, limits={1: (200, 20)}, sched_today=100)
        assert d_mid.isoformat() not in rev_hold

    def test_overdue_past_hidden_after_ignored(self, fake_col: FakeCollection) -> None:
        today = datetime.date(2025, 3, 10)
        d_old = today - datetime.timedelta(days=journal.HIDDEN_AFTER + 5)
        d_check = today - datetime.timedelta(days=2)

        _insert_card(fake_col, cid=301, nid=20, did=1, queue=2, ctype=2,
                     due=100 - (journal.HIDDEN_AFTER + 2))
        _insert_rev(fake_col, _day_ms(d_old), 301, rtype=1, ivl=1, last_ivl=1)

        _insert_card(fake_col, cid=302, nid=21, did=1, queue=2, ctype=2, due=105)
        _insert_rev(fake_col, _day_ms(d_check), 302, rtype=1, ivl=10, last_ivl=5)

        rev, _ = journal.compute(fake_col.conn, rollover=4, today=today,
                                 groups={1: 1}, limits={1: (200, 20)}, sched_today=100)
        assert d_check.isoformat() in rev

    def test_sibling_burying_and_zero_limit_excluded(self, fake_col: FakeCollection) -> None:
        today = datetime.date(2025, 1, 20)
        d1 = datetime.date(2025, 1, 10)
        d2 = datetime.date(2025, 1, 12)
        d3 = datetime.date(2025, 1, 15)

        # Siblings share nid=30: 401 answered on d2, 402 was due on d2 (answered on d3).
        _insert_card(fake_col, cid=401, nid=30, did=1, queue=2, ctype=2, due=110)
        _insert_card(fake_col, cid=402, nid=30, did=1, queue=2, ctype=2, due=110)
        _insert_rev(fake_col, _day_ms(d1), 402, rtype=1, ivl=2, last_ivl=1)
        _insert_rev(fake_col, _day_ms(d2), 401, rtype=1, ivl=10, last_ivl=5)
        _insert_rev(fake_col, _day_ms(d3), 402, rtype=1, ivl=10, last_ivl=2)

        # Group 2 has limit 0 and an overdue card; it should be excluded.
        _insert_card(fake_col, cid=403, nid=31, did=2, queue=2, ctype=2, due=90)
        _insert_rev(fake_col, _day_ms(d1) + 1, 403, rtype=1, ivl=1, last_ivl=1)

        rev, _ = journal.compute(fake_col.conn, rollover=4, today=today,
                                 groups={1: 1, 2: 2}, limits={1: (200, 20), 2: (0, 0)},
                                 sched_today=100)
        assert d2.isoformat() in rev

    def test_suspended_max_disables_new_rebuild(self, fake_col: FakeCollection) -> None:
        today = datetime.date(2025, 1, 20)
        d1 = datetime.date(2025, 1, 10)
        # 1 studied new card + 1 unstudied suspended card = 50% > SUSPENDED_MAX (2%).
        _insert_card(fake_col, cid=_day_ms(d1, 1), nid=40, did=1, queue=2, ctype=2, due=110)
        _insert_rev(fake_col, _day_ms(d1, 10), _day_ms(d1, 1), rtype=0, ivl=1, last_ivl=0)
        _insert_card(fake_col, cid=_day_ms(d1, 2), nid=41, did=1, queue=-1, ctype=0, due=0)

        _rev, new = journal.compute(fake_col.conn, rollover=4, today=today,
                                    groups={1: 1}, limits={1: (200, 20)}, sched_today=100)
        assert new == set()

    def test_sched_today_none_disables_review_rebuild(self, fake_col: FakeCollection) -> None:
        today = datetime.date(2025, 1, 20)
        d1 = datetime.date(2025, 1, 10)
        _insert_card(fake_col, cid=_day_ms(d1, 1), nid=50, did=1, queue=2, ctype=2, due=110)
        _insert_rev(fake_col, _day_ms(d1, 10), _day_ms(d1, 1), rtype=1, ivl=5, last_ivl=1)

        rev, _new = journal.compute(fake_col.conn, rollover=4, today=today,
                                    groups={1: 1}, limits={1: (200, 20)}, sched_today=None)
        assert rev == set()

    def test_anki_reader_30_day_chunking_parity(self, fake_col: FakeCollection) -> None:
        today = datetime.date(2025, 4, 10)
        d1 = datetime.date(2025, 1, 1)
        d2 = datetime.date(2025, 2, 15)
        d3 = datetime.date(2025, 3, 25)
        for i, d in enumerate((d1, d2, d3), start=1):
            cid = _day_ms(d, 1) + i
            _insert_card(fake_col, cid=cid, nid=60 + i, did=1, queue=2, ctype=2, due=150)
            _insert_rev(fake_col, _day_ms(d, 12), cid, rtype=1, ivl=10, last_ivl=5)
            _insert_rev(fake_col, _day_ms(d, 13), cid, rtype=0, ivl=1, last_ivl=0)

        direct = journal.compute(fake_col.conn, 4, today, {1: 1}, {1: (200, 20)}, sched_today=100)
        reader = estimator.AnkiReader(fake_col.db)
        chunked = journal.compute(reader, 4, today, {1: 1}, {1: (200, 20)}, sched_today=100)
        assert chunked == direct


class TestScope:
    def test_scope_caches_by_path_chosen_and_stamp_and_filters_dyn(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        import aqt

        mw = make_fake_mw(col=fake_col)
        calls = {"all": 0}

        def all_decks():
            calls["all"] += 1
            return [
                {"id": 1, "name": "Default", "dyn": 0},
                {"id": 2, "name": "Default::Sub", "dyn": 0},
                {"id": 3, "name": "Cram", "dyn": 1},
            ]

        fake_col.decks.all = all_decks
        fake_col.decks.id_for_name = lambda name: 1 if name == "Default" else None
        monkeypatch.setattr(aqt, "mw", mw)
        monkeypatch.setattr(journal, "mw", mw)

        s1 = journal.scope({"journal_deck": 0})
        s2 = journal.scope({"journal_deck": 0})
        assert s1 == s2
        assert calls["all"] == 1
        assert 1 in s1["groups"] and 2 in s1["groups"]
        assert 3 not in s1["groups"]

        # Bump col.mod -> cache misses.
        fake_col.conn.execute("UPDATE col SET mod = mod + 1")
        fake_col.conn.commit()
        journal.scope({"journal_deck": 0})
        assert calls["all"] == 2


class TestEnsureAsyncLifecycle:
    def _setup_mw(self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection):
        import aqt

        mw = make_fake_mw(col=fake_col)
        mw.col.decks.all = lambda: [{"id": 1, "name": "Default", "dyn": 0}]
        monkeypatch.setattr(aqt, "mw", mw)
        monkeypatch.setattr(journal, "mw", mw)
        monkeypatch.setattr(estimator, "connect", lambda path: sqlite3.connect(path))
        return mw

    def test_ensure_persists_when_snapshot_ok_and_hydrates_from_disk(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = self._setup_mw(monkeypatch, fake_col)
        today = datetime.date(2025, 1, 20)
        put_calls = []
        monkeypatch.setattr(startup_cache, "journal_get", lambda p, k: None)
        monkeypatch.setattr(startup_cache, "journal_put", lambda *a: put_calls.append(a))

        def run_bg(task, done, uses_collection=False):
            done(_FakeFuture(task()))

        mw.taskman.run_in_background = run_bg
        monkeypatch.setattr(journal, "compute", lambda *a, **kw: ({"2025-01-19"}, {"2025-01-18"}))

        then_calls = []
        journal.ensure({}, 4, today, then=lambda: then_calls.append(1))
        assert len(put_calls) == 1
        assert len(then_calls) == 1

        # Re-hydrate from disk with matching col_mod -> skips compute.
        journal._cache.clear()
        journal._cache_fp.clear()
        journal._active_key.clear()
        col_mod = journal._col_stamp(fake_col)[0]
        monkeypatch.setattr(
            startup_cache, "journal_get",
            lambda p, k: (col_mod, frozenset({"2025-01-19"}), frozenset({"2025-01-18"})),
        )
        compute_called = False
        def fail_compute(*a, **kw):
            nonlocal compute_called
            compute_called = True
            return set(), set()

        monkeypatch.setattr(journal, "compute", fail_compute)
        journal.ensure({}, 4, today, then=lambda: then_calls.append(2))
        assert compute_called is False
        assert journal.auto_items({}, "2025-01-19", fake_col.path) == [journal.REVIEWS]

    def test_ensure_does_not_persist_when_snapshot_changes(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = self._setup_mw(monkeypatch, fake_col)
        today = datetime.date(2025, 1, 20)
        put_calls = []
        monkeypatch.setattr(startup_cache, "journal_get", lambda p, k: None)
        monkeypatch.setattr(startup_cache, "journal_put", lambda *a: put_calls.append(a))

        def run_bg(task, done, uses_collection=False):
            res = task()
            # Mutate col.mod mid-flight so snapshot_ok is False.
            fake_col.conn.execute("UPDATE col SET mod = mod + 10")
            fake_col.conn.commit()
            done(_FakeFuture(res))

        mw.taskman.run_in_background = run_bg
        monkeypatch.setattr(journal, "compute", lambda *a, **kw: ({"2025-01-19"}, set()))
        journal.ensure({}, 4, today)
        assert put_calls == []
        assert fake_col.path in journal._dirty

    def test_ensure_skips_noop_then_when_value_unchanged(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = self._setup_mw(monkeypatch, fake_col)
        today = datetime.date(2025, 1, 20)
        monkeypatch.setattr(startup_cache, "journal_get", lambda p, k: None)
        monkeypatch.setattr(startup_cache, "journal_put", lambda *a: None)
        mw.taskman.run_in_background = lambda task, done, uses_collection=False: done(_FakeFuture(task()))
        monkeypatch.setattr(journal, "compute", lambda *a, **kw: ({"2025-01-19"}, set()))

        then_calls = []
        journal.ensure({}, 4, today, then=lambda: then_calls.append(1))
        assert len(then_calls) == 1

        # Trigger recompute via sync_did_finish, same result -> then() skipped.
        journal._on_sync_did_finish()
        fake_col.conn.execute("UPDATE col SET mod = mod + 1")
        fake_col.conn.commit()
        journal.ensure({}, 4, today, then=lambda: then_calls.append(2))
        assert len(then_calls) == 1

    def test_stale_failure_does_not_dirty_active_scope_and_backoff_clears_on_sync(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = self._setup_mw(monkeypatch, fake_col)
        today = datetime.date(2025, 1, 20)
        monkeypatch.setattr(startup_cache, "journal_get", lambda p, k: None)
        monkeypatch.setattr(startup_cache, "journal_put", lambda *a: None)

        captured_done = []
        mw.taskman.run_in_background = lambda task, done, uses_collection=False: captured_done.append(done)
        journal.ensure({}, 4, today)
        assert len(captured_done) == 1

        # Pretend user requested a different key before the first task failed.
        journal._wanted_key[fake_col.path] = (fake_col.path, "other", (), 0)
        captured_done[0](_FakeFuture(exc=RuntimeError("boom")))
        assert fake_col.path not in journal._dirty
        assert len(journal._failed_at) == 1

        # Active failure respects _RETRY_AFTER_S backoff.
        journal._wanted_key.clear()
        journal.ensure({}, 4, today)
        assert len(captured_done) == 1  # skipped due to backoff

        # _on_sync_did_finish clears backoff & scope cache.
        journal._scope_cache = ("x", {})
        journal._on_sync_did_finish()
        assert journal._failed_at == {}
        assert journal._scope_cache is None

        journal.ensure({}, 4, today)
        assert len(captured_done) == 2

    def test_result_discarded_on_collection_close_or_switch(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection, tmp_path
    ) -> None:
        mw = self._setup_mw(monkeypatch, fake_col)
        today = datetime.date(2025, 1, 20)
        monkeypatch.setattr(startup_cache, "journal_get", lambda p, k: None)
        monkeypatch.setattr(startup_cache, "journal_put", lambda *a: None)

        captured_done = []
        mw.taskman.run_in_background = lambda task, done, uses_collection=False: captured_done.append(done)
        journal.ensure({}, 4, today)

        other = make_fake_col(tmp_path, filename="other.anki2")
        try:
            mw.col = other
            captured_done[0](_FakeFuture(({"2025-01-19"}, set())))
            assert journal._cache == {}

            mw.col = None
            captured_done[0](_FakeFuture(({"2025-01-19"}, set())))
            assert journal._cache == {}
        finally:
            other.close()


class TestNoteTodayAndAutoItems:
    def _tree(self, review_count=0, new_count=0, deck_id=0):
        return types.SimpleNamespace(
            deck_id=deck_id, review_count=review_count, new_count=new_count, children=[]
        )

    def test_note_today_early_exits_and_nothing_short_circuit(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        mw.col.decks.all = lambda: [{"id": 1, "name": "Default", "dyn": 0}]
        monkeypatch.setattr(journal, "mw", mw)
        today = datetime.date(2025, 1, 20)
        writes = []

        # Both counts remaining -> early exit.
        journal.note_today({}, self._tree(review_count=5, new_count=3), today,
                           lambda cfg, **kw: writes.append((cfg, kw)))
        assert writes == []

        # Already recorded both -> early exit.
        cfg = {"journal_days": {"0": {today.isoformat(): ["reviews", "new"]}}}
        journal.note_today(cfg, self._tree(0, 0), today, lambda c, **kw: writes.append((c, kw)))
        assert writes == []

        # Zero counts, no revlog rows -> sets _nothing and short-circuits on repeat.
        cfg2 = {}
        journal.note_today(cfg2, self._tree(0, 0), today, lambda c, **kw: writes.append((c, kw)))
        assert writes == []
        assert journal._nothing is not None

        scope_calls = []
        orig_scope = journal.scope
        monkeypatch.setattr(journal, "scope", lambda c: (scope_calls.append(1), orig_scope(c))[1])
        journal.note_today(cfg2, self._tree(0, 0), today, lambda c, **kw: writes.append((c, kw)))
        assert scope_calls == []

    def test_note_today_requires_first_revlog_for_new_and_caps_at_2000(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        mw.col.decks.all = lambda: [{"id": 1, "name": "Default", "dyn": 0}]
        monkeypatch.setattr(journal, "mw", mw)
        today = datetime.date(2025, 1, 20)
        cutoff = int(fake_col.sched.day_cutoff)
        start_ms = (cutoff - 86400) * 1000

        # Card 1 has a prior revlog before today, then rtype=0 today -> should NOT qualify as "new".
        _insert_card(fake_col, cid=1, nid=1, did=1)
        _insert_rev(fake_col, start_ms - 5000, 1, rtype=0, ivl=1, last_ivl=0)
        _insert_rev(fake_col, start_ms + 1000, 1, rtype=0, ivl=1, last_ivl=0)

        writes = []
        journal.note_today({}, self._tree(review_count=1, new_count=0), today,
                           lambda c, clear_caches=True: writes.append((dict(c), clear_caches)))
        assert writes == []

        # Card 2 has NO prior revlog, rtype=0 today -> qualifies as "new".
        _insert_card(fake_col, cid=2, nid=2, did=1)
        _insert_rev(fake_col, start_ms + 2000, 2, rtype=0, ivl=1, last_ivl=0)

        # Pre-seed 2005 days to verify the 2000-entry cap.
        old_days = {
            (datetime.date(2019, 1, 1) + datetime.timedelta(days=i)).isoformat(): ["reviews"]
            for i in range(2005)
        }
        cfg = {"journal_days": {"0": old_days}}
        journal.note_today(cfg, self._tree(review_count=1, new_count=0), today,
                           lambda c, clear_caches=True: writes.append((c, clear_caches)))
        assert len(writes) == 1
        saved_cfg, clear_caches = writes[0]
        assert clear_caches is False
        mine = saved_cfg["journal_days"]["0"]
        assert len(mine) == 2000
        assert today.isoformat() in mine
        assert mine[today.isoformat()] == ["new"]

    def test_auto_items_merges_rebuilt_and_recorded(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        monkeypatch.setattr(journal, "mw", mw)
        key = (fake_col.path, "2025-01-20", (), 0)
        journal._cache[key] = (frozenset({"2025-01-19"}), frozenset())
        journal._active_key[fake_col.path] = key
        cfg = {"journal_deck": 0, "journal_days": {"0": {"2025-01-19": ["new"]}}}
        assert journal.auto_items(cfg, "2025-01-19", fake_col.path) == [journal.REVIEWS, journal.NEW]
