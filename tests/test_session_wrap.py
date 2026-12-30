"""Unit tests for addon/session_wrap.py — async _gen lifecycle, summary rules, and HTML escaping."""

from __future__ import annotations

import datetime
import types

import pytest

from tests.helpers import FakeCollection, load_addon_module, make_fake_mw

sw = load_addon_module("session_wrap")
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


def _fake_dv(today: datetime.date = datetime.date(2025, 1, 20), path: str = "p"):
    return types.SimpleNamespace(
        _rollover=lambda: 4,
        _today=lambda ro: today,
        _day_start=lambda d, ro: 1_700_000_000,
        _topic_keys=lambda ans, cfg, decks: ("deck", [{a["did"]: (f"Deck {a['did']}", "")} for a in ans]),
        _ease_colors=lambda night: ("#000", "#ff5555", "#000", "#000"),
        theme=lambda night, accent, photo, glass: (
            {"fg": "#fff", "sub": "#aaa", "line": "255,255,255"}, "", ""
        ),
        _clock=lambda t: "12:00",
        _dur=lambda s: f"{int(s)}s",
        _hex=lambda rgb: "#11aa33",
        collect_snapshot=lambda: {"ro": 4, "path": path},
        _collect_from=lambda day, rng, snap, conn=None: {"answers": [], "date": day, "cfg": {}, "decks": {}},
        collect=lambda day: {"answers": [], "date": day, "cfg": {}, "decks": {}},
        show=lambda day: None,
    )


@pytest.fixture(autouse=True)
def _reset_sw(monkeypatch: pytest.MonkeyPatch):
    sw._reset()
    sw._get_config = lambda: {"session_wrap": True}
    yield
    sw._reset()


class TestAsyncLifecycleAndGen:
    def test_on_state_and_start_async_respects_min_cards_and_drops_stale_gen(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        mw.state = "overview"
        mw.col.decks.get_current_id = lambda: 1
        mw.progress.timer = lambda *a, **kw: None
        monkeypatch.setattr(sw, "mw", mw)
        monkeypatch.setattr(sw, "_dv", lambda: _fake_dv(path=fake_col.path))

        # Fewer than MIN_CARDS -> no async task queued.
        bg_calls = []
        mw.taskman.run_in_background = lambda work, done, uses_collection=False: bg_calls.append((work, done))
        monkeypatch.setattr(sw, "_count_since", lambda start: sw.MIN_CARDS - 1)
        sw._start_async(1000.0, 1)
        assert bg_calls == []

        # Enough cards -> starts async, sets _pending, renders slot with data-hm-wrap-gen.
        monkeypatch.setattr(sw, "_count_since", lambda start: sw.MIN_CARDS + 2)
        sw._start_async(1000.0, 1)
        assert len(bg_calls) == 1
        gen1 = sw._pending["gen"]
        slot = sw.html_for_screen({"session_wrap": True})
        assert 'id="hm-wrap-slot"' in slot
        assert f'data-hm-wrap-gen="{gen1}"' in slot

        # on_ready fires even when result is None.
        ready_fired = []
        assert sw.on_ready({"session_wrap": True}, lambda: ready_fired.append(1)) is True
        bg_calls[0][1](_FakeFuture((("k",), {"answers": []}, None)))
        assert ready_fired == [1]

        # Rapid re-entry / close increments _gen and drops stale result.
        sw._start_async(1000.0, 1)
        stale_done = bg_calls[1][1]
        assert sw.on_msg("heatmap:wrap:close") is True
        stale_wrap = {
            "day": "2025-01-20", "did": 1, "n": 12, "t0": 0, "t1": 60,
            "secs": 60, "pace": 5.0, "ret": 0.9, "usual_ret": None,
            "focus": None, "lohi": None, "areas": [], "missed": [], "forgot": [],
        }
        stale_done(_FakeFuture((("k",), {"answers": []}, stale_wrap)))
        assert sw._wrap is None

    def test_on_page_injected_gating_and_collection_switch_discard(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection, tmp_path
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        mw.state = "overview"
        mw.col.decks.get_current_id = lambda: 1
        monkeypatch.setattr(sw, "mw", mw)
        monkeypatch.setattr(sw, "_dv", lambda: _fake_dv())

        inject_calls = []
        monkeypatch.setattr(sw, "_inject", lambda w, g: inject_calls.append((w, g)))
        w = {"day": "2025-01-20", "did": 1, "n": 10}
        sw._wrap = w
        sw._awaiting_inject = sw._gen

        # Wrong webview ignored.
        sw._on_page_injected(object())
        assert inject_calls == []

        # Wrong state ignored.
        mw.state = "deckBrowser"
        sw._on_page_injected(mw.web)
        assert inject_calls == []

        # Stale gen clears _awaiting_inject and does not inject.
        mw.state = "overview"
        sw._awaiting_inject = sw._gen - 1
        sw._on_page_injected(mw.web)
        assert inject_calls == []
        assert sw._awaiting_inject is None

        # Matching web, state, gen injects once.
        sw._awaiting_inject = sw._gen
        sw._on_page_injected(mw.web)
        assert len(inject_calls) == 1

    def test_on_msg_commands(self, monkeypatch: pytest.MonkeyPatch) -> None:
        browsed = []
        shown_days = []
        monkeypatch.setattr(sw, "_browse", lambda cids, label, focus=None: browsed.append((cids, label, focus)))
        dv = _fake_dv()
        dv.show = lambda day: shown_days.append(day)
        monkeypatch.setattr(sw, "_dv", lambda: dv)

        sw._shown = {
            "day": "2025-01-20",
            "missed": [11, 22],
            "forgot": [(5, 33, "card 33"), (4, 44, "card 44")],
        }
        assert sw.on_msg("other:cmd") is False
        assert sw.on_msg("heatmap:wrap:missed") is True
        assert browsed[-1][0] == [11, 22]
        assert sw.on_msg("heatmap:wrap:forgot") is True
        assert browsed[-1][0] == [33, 44]
        assert sw.on_msg("heatmap:wrap:card:44") is True
        assert browsed[-1][2] == 44
        assert sw.on_msg("heatmap:wrap:details") is True
        assert shown_days == ["2025-01-20"]


class TestSummaryAndHtmlContracts:
    def test_today_excludes_idle_and_new_cards(
        self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection
    ) -> None:
        mw = make_fake_mw(col=fake_col)
        monkeypatch.setattr(sw, "mw", mw)
        ans = [
            {"rid": 1000, "did": 1, "cid": 1, "ease": 3, "ms": 5000, "type": 1, "kind": "rev", "text": "a", "x": None},
            {"rid": 2000, "did": 1, "cid": 2, "ease": 1, "ms": 120000, "type": 1, "kind": "rev", "text": "b", "x": None},
            {"rid": 3000, "did": 1, "cid": 3, "ease": 3, "ms": 4000, "type": 0, "kind": "new", "text": "c", "x": None},
        ]
        data = {
            "date": datetime.date(2025, 1, 20),
            "answers": ans,
            "cfg": {"exclude_idle_cards": True, "idle_threshold_secs": 60, "exclude_new_cards_from_retention": False},
            "decks": {},
        }
        monkeypatch.setattr(sw, "_collect", lambda day: data)
        monkeypatch.setattr(sw, "forgotten", lambda *a, **kw: [])
        monkeypatch.setattr(sw, "weaker_areas", lambda *a, **kw: [])
        monkeypatch.setattr(sw, "_dv", lambda: _fake_dv())

        w = sw.today([1])
        assert w["secs"] == pytest.approx(9.0)  # 120s idle answer excluded
        assert w["ret_day"] == pytest.approx(0.5)  # new card excluded from ret_day

    def test_weaker_areas_rules(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sw, "_dv", lambda: _fake_dv())
        # Single group -> [].
        one = [{"did": 1, "type": 1, "ease": 3}] * 6
        assert sw.weaker_areas(one, {}, {}) == []

        # Four groups with TOPIC_MIN=5; lowest retention first, capped at TOPICS_SHOWN=3.
        ans = (
            [{"did": 1, "type": 1, "ease": 1}] * 4 + [{"did": 1, "type": 1, "ease": 3}]  # 20%
            + [{"did": 2, "type": 1, "ease": 3}] * 5  # 100%
            + [{"did": 3, "type": 1, "ease": 1}] * 2 + [{"did": 3, "type": 1, "ease": 3}] * 3  # 60%
            + [{"did": 4, "type": 1, "ease": 1}] * 3 + [{"did": 4, "type": 1, "ease": 3}] * 2  # 40%
            + [{"did": 5, "type": 1, "ease": 1}] * 3  # below TOPIC_MIN
        )
        out = sw.weaker_areas(ans, {}, {})
        assert [g["label"] for g in out] == ["Deck 1", "Deck 4", "Deck 3"]

    def test_forgotten_lapses_and_leech(self, fake_col: FakeCollection) -> None:
        fake_col.conn.executemany(
            "INSERT INTO notes (id, guid, mid, mod, tags) VALUES (?, ?, 1, 0, ?)",
            [(1, "g1", ""), (2, "g2", "Leech vocab"), (3, "g3", "")],
        )
        fake_col.conn.executemany(
            "INSERT INTO cards (id, nid, did, lapses) VALUES (?, ?, 1, ?)",
            [(10, 1, sw.FORGOT_MIN), (20, 2, 1), (30, 3, 2)],
        )
        fake_col.conn.commit()
        ans = [
            {"cid": 10, "ease": 1, "text": "a"},
            {"cid": 20, "ease": 1, "text": "b"},
            {"cid": 30, "ease": 1, "text": "c"},
        ]
        got = sw.forgotten(ans, conn=fake_col.conn)
        assert [(l, c) for l, c, _t in got] == [(4, 10), (1, 20)]

    def test_current_and_html_escaping(self, monkeypatch: pytest.MonkeyPatch, fake_col: FakeCollection) -> None:
        mw = make_fake_mw(col=fake_col)
        mw.col.decks.get_current_id = lambda: 1
        monkeypatch.setattr(sw, "mw", mw)
        monkeypatch.setattr(sw, "_dv", lambda: _fake_dv())

        w = {
            "day": "2025-01-20", "did": 1, "n": 10, "t0": 0, "t1": 60,
            "secs": 60, "pace": 6.0, "ret": 0.75, "usual_ret": 0.85,
            "focus": None, "lohi": None,
            "areas": [{"label": "<script>x</script>", "sub": "<b>s</b>", "rev": 6, "pass": 3}],
            "missed": [1],
            "forgot": [(5, 1, "front")],
        }
        sw._wrap = w
        assert sw.current({"session_wrap": True}) is w
        assert sw.current({"session_wrap": False}) is None

        panel = sw.panel_html(w, night=True, accent="#4a90e2", photo=False, glass=0.4)
        details = sw.details_html(w, night=True, accent="#4a90e2", photo=False, glass=0.4)
        for html_out in (panel, details):
            assert "<script>x</script>" not in html_out
            assert "&lt;script&gt;x&lt;/script&gt;" in html_out
            assert "&lt;b&gt;s&lt;/b&gt;" in html_out
