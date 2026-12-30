"""Unit tests for addon/card_milestones.py — today_count cache, picks, coalesced timers, chips."""

from __future__ import annotations

import types

import pytest

from tests.helpers import FakeCollection, load_addon_module, make_fake_mw

cm = load_addon_module("card_milestones")
moments = load_addon_module("moments")
lowpower = load_addon_module("lowpower")


@pytest.fixture(autouse=True)
def _reset_cm(monkeypatch: pytest.MonkeyPatch, tmp_path):
    cm._pending = False
    cm._pending_gen = 0
    cm._pending_cid = None
    cm._pending_col = None
    cm._last_card_deck = None
    cm._today_cache = None
    cm._answer_op_pending = False
    cm._answer_op_tok = 0
    cm._get_config = lambda: {}
    cm._facts = lambda: {}
    monkeypatch.setattr(moments, "_STATE", str(tmp_path / "moments.json"))
    moments._data = {}
    yield
    cm._pending = False
    cm._today_cache = None
    cm._answer_op_pending = False
    moments._data = {}


def _add_rev_today(col: FakeCollection, cid: int, did: int = 1, rtype: int = 1) -> None:
    col.conn.execute(
        "INSERT INTO notes (id, guid, mid, mod) VALUES (?, ?, 1, 0) ON CONFLICT(id) DO NOTHING",
        (cid, f"g{cid}"),
    )
    col.conn.execute(
        "INSERT INTO cards (id, nid, did) VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING",
        (cid, cid, did),
    )
    rid = (int(col.sched.day_cutoff) - 100) * 1000 + cid
    col.conn.execute(
        "INSERT INTO revlog (id, cid, ease, ivl, lastIvl, factor, time, type) VALUES (?, ?, 3, 1, 1, 2500, 500, ?)",
        (rid, cid, rtype),
    )
    col.conn.commit()


class TestTodayCountCache:
    def test_answer_increments_cache_without_requerying_sql(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        monkeypatch.setattr(cm, "mw", mw)
        _add_rev_today(fake_col, 1, did=1)

        assert cm.today_count([1]) == 1
        assert cm._today_cache is not None

        orig_scalar = fake_col.db.scalar
        sql_calls = []
        fake_col.db.scalar = lambda sql, *a: (sql_calls.append(sql), orig_scalar(sql, *a))[1]

        cm._last_card_deck = (2, 1)
        cm._on_answer(mw.reviewer, types.SimpleNamespace(id=2, did=1), ease=3)
        assert cm.today_count([1]) == 2
        assert sql_calls == []

    def test_deck_change_and_filtered_deck_invalidate_cache(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        fake_col.decks._decks[99] = {"id": 99, "name": "Filtered", "dyn": 1, "conf": 1}
        fake_col.decks.get_current_id = lambda: 99
        monkeypatch.setattr(cm, "mw", mw)
        _add_rev_today(fake_col, 1, did=1)

        assert cm.today_count([1]) == 1
        cm._last_card_deck = (1, 99)
        cm._on_answer(mw.reviewer, types.SimpleNamespace(id=1, did=1), ease=3)
        assert cm._today_cache is None

        # Without _last_card_deck while inside a filtered deck -> invalidate.
        assert cm.today_count([1]) == 1
        cm._last_card_deck = None
        cm._on_answer(mw.reviewer, types.SimpleNamespace(id=1, did=1), ease=3)
        assert cm._today_cache is None

    def test_on_op_ignores_reviewer_answer_op_and_token_guards(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        mw.reviewer.state = "question"
        monkeypatch.setattr(cm, "mw", mw)
        cm._today_cache = ((fake_col.path, int(fake_col.sched.day_cutoff), None), 5)

        cm._answer_op_pending = True
        cm._answer_op_tok = 10
        own_changes = types.SimpleNamespace(card=True, deck=False, note=False, notetype=False, importer=False)
        cm._on_op(own_changes, handler=mw.reviewer)
        assert cm._answer_op_pending is False
        assert cm._today_cache is not None

        # Real op with deck change invalidates.
        cm._on_op(types.SimpleNamespace(card=False, deck=True), handler=mw.reviewer)
        assert cm._today_cache is None

        # Undo invalidates and resets answer_op.
        cm._today_cache = ((fake_col.path, int(fake_col.sched.day_cutoff), None), 5)
        cm._answer_op_pending = True
        cm._on_undo()
        assert cm._today_cache is None
        assert cm._answer_op_pending is False

        # Profile reset invalidates.
        cm._today_cache = ((fake_col.path, int(fake_col.sched.day_cutoff), None), 5)
        cm._on_profile_reset()
        assert cm._today_cache is None

        # Token guards on _expire_answer_op / _clear_answer_op.
        cm._answer_op_pending = True
        cm._answer_op_tok = 20
        cm._expire_answer_op(19)  # stale token ignored
        assert cm._answer_op_pending is True
        cm._clear_answer_op(19)
        assert cm._answer_op_pending is True
        cm._expire_answer_op(20)
        assert cm._answer_op_pending is False


class TestMilestoneSelection:
    def test_clean_steps_and_steps_upto(self) -> None:
        assert cm.clean_steps([500, "100", -5, "bad", float("nan"), 100.4, 2000], 1, 1000) == [100, 500]
        assert cm.steps_upto(2500, (100, 250, 500, 1000)) == [100, 250, 500, 1000, 2000]
        assert cm.step_for(99, (100, 250)) is None

    def test_best_before_rules_and_tie_breaker(self) -> None:
        # Fewer than BEST_DAYS (14) -> None.
        small = {f"2025-01-{i:02d}": 100 for i in range(1, 10)}
        assert cm.best_before(small, "2025-01-20") is None

        # Best below BEST_MIN (50) -> None.
        low = {f"2025-01-{i:02d}": 40 for i in range(1, 16)}
        assert cm.best_before(low, "2025-01-20") is None

        # Tie -> latest day; excludes today.
        hist = {f"2025-01-{i:02d}": 60 for i in range(1, 16)}
        hist["2025-01-05"] = 120
        hist["2025-01-12"] = 120
        hist["2025-01-20"] = 999
        assert cm.best_before(hist, "2025-01-20") == (120, "2025-01-12")

    def test_pick_prefers_best_over_step_and_marks_played(self) -> None:
        hist = {f"2025-01-{i:02d}": 80 for i in range(1, 16)}
        facts = {"hist": hist, "today_str": "2025-01-20"}
        res = cm._pick(120, facts, day="10", steps=(100, 250))
        assert res == {"kind": "best", "n": 120, "prev": 80}
        assert moments.played("best_chip", "10") is True
        assert moments.played("cards_100", "10") is True
        assert cm._pick(120, facts, day="10", steps=(100, 250)) is None

    def test_prog_pick_min_cards_and_no_replay_on_drop(self) -> None:
        assert cm.prog_pick(1, 10, cm.PROG_MIN - 1, day="10") is None
        first = cm.prog_pick(1, 15, 20, day="10")
        assert first == {"kind": "prog", "pct": 75, "left": 5}
        # Percentage drops back to 50% -> no replay.
        assert cm.prog_pick(1, 10, 20, day="10") is None

    def test_check_question_short_circuits_when_motion_off(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        monkeypatch.setattr(cm, "mw", mw)
        monkeypatch.setattr(lowpower, "motion", lambda cfg: "off")
        cm._get_config = lambda: {"card_milestones": True}
        cm._check_question()
        assert mw.reviewer.web.js_calls == []


class TestCoalescingAndChipJs:
    def test_on_question_coalesces_to_latest_cid_and_discards_stale_gen(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        mw.state = "review"
        mw.reviewer.state = "question"
        monkeypatch.setattr(cm, "mw", mw)

        scheduled = []
        monkeypatch.setattr(cm.QTimer, "singleShot", lambda ms, fn: scheduled.append(fn))
        checked = []
        monkeypatch.setattr(cm, "_check_question", lambda: checked.append(mw.reviewer.card.id))

        c1 = types.SimpleNamespace(id=101, did=1)
        c2 = types.SimpleNamespace(id=102, did=1)
        mw.reviewer.card = c2
        cm._on_question(c1)
        cm._on_question(c2)
        assert len(scheduled) == 1
        scheduled[0]()
        assert checked == [102]

        # Stale gen after reviewer_will_end is discarded.
        cm._on_question(c1)
        cm._on_reviewer_end()
        scheduled[-1]()
        assert checked == [102]

    def test_chip_js_gold_thresholds_and_motion(self) -> None:
        js_small = cm.chip_js({"kind": "step", "n": 100}, "on")
        assert '"gold": false' in js_small
        assert '"sparks": 0' in js_small

        js_mid = cm.chip_js({"kind": "step", "n": 250}, "on")
        assert '"sparks": 6' in js_mid

        js_big = cm.chip_js({"kind": "step", "n": 500}, "on")
        assert '"gold": true' in js_big
        assert '"sparks": 12' in js_big

        js_best = cm.chip_js({"kind": "best", "n": 150, "prev": 100}, "system")
        assert '"gold": true' in js_best
        assert '"mode": "system"' in js_best

        js_prog = cm.chip_js({"kind": "prog", "pct": 75, "left": 5}, "on")
        assert '"gold": true' in js_prog
