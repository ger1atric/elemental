"""Unit tests for addon/transitions.py — state gating, holds, Windows handover, and scale CSS."""

from __future__ import annotations

import types

import pytest

from tests.helpers import load_addon_module, make_fake_mw

tx = load_addon_module("transitions")
touch = load_addon_module("touch")
brand = load_addon_module("brand")
lowpower = load_addon_module("lowpower")


@pytest.fixture(autouse=True)
def _reset_tx(monkeypatch: pytest.MonkeyPatch, tmp_path):
    tx._snap = None
    tx._pending = None
    tx._token = 0
    tx._scale_tok = 0
    tx._wired.clear()
    tx._win = None
    tx._stats.clear()
    tx._get_config = lambda: {}
    monkeypatch.setattr(tx, "_log_dir", str(tmp_path))
    yield
    tx._snap = None
    tx._pending = None
    tx._wired.clear()
    tx._stats.clear()


class _DummySnap:
    def __init__(self) -> None:
        self.dropped = False
        self.faded = False
        self.waiting = False
        self.frames = []
        self.mode = "widget"

    def drop(self) -> None:
        self.dropped = True

    def fade(self, ms, done) -> None:
        self.faded = True
        done()


class TestStateGatingAndCleanup:
    def test_enabled_false_on_phone_or_reduced_motion(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(touch, "phone", lambda: True)
        monkeypatch.setattr(brand, "motion_ok", lambda mode: True)
        assert tx.enabled() is False

        monkeypatch.setattr(touch, "phone", lambda: False)
        monkeypatch.setattr(lowpower, "motion", lambda cfg: "off")
        monkeypatch.setattr(brand, "motion_ok", lambda mode: mode != "off")
        assert tx.enabled() is False

        monkeypatch.setattr(lowpower, "motion", lambda cfg: "on")
        assert tx.enabled() is True

    def test_will_change_between_states_and_outside_states(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import aqt

        mw = make_fake_mw()
        monkeypatch.setattr(aqt, "mw", mw)
        calls = []
        monkeypatch.setattr(tx, "_put_up", lambda new, old: calls.append((new, old)))

        tx._will_change("overview", "deckBrowser")
        assert calls == [("overview", "deckBrowser")]

        # Leaving STATES clears _pending, drops _snap, and runs END_JS if css was applied.
        snap = _DummySnap()
        tx._snap = snap
        tx._pending = {"tok": 1, "css": True, "holds": set(), "ready": False, "settling": False}
        tx._will_change("addons", "overview")
        assert tx._pending is None
        assert tx._snap is None
        assert snap.dropped is True
        assert tx.END_JS in mw.web.js_calls

    def test_hold_and_release_are_token_scoped_and_bottom_grace(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        tx._pending = {
            "tok": 5, "state": "overview", "fwd": True, "css": False,
            "ready": False, "holds": {"toolbar", "card colour", "picture", "bottom", "top"},
            "settling": False, "web_watch": False, "web_started": False,
            "bottom_watch": True, "bottom_started": False,
            "top_watch": True, "top_started": False,
            "same": False, "ms": 180,
        }
        assert tx.hold("extra") == 5
        assert "extra" in tx._pending["holds"]

        # Stale token ignored.
        tx.release("toolbar", tok=4)
        assert "toolbar" in tx._pending["holds"]

        # Matching token releases.
        tx.release("toolbar", tok=5)
        assert "toolbar" not in tx._pending["holds"]

        scheduled = []
        import aqt.qt
        monkeypatch.setattr(aqt.qt.QTimer, "singleShot", lambda ms, fn: scheduled.append((ms, fn)))
        tx._ready(5)
        assert any(ms == tx.BOTTOM_GRACE_MS for ms, _ in scheduled)

        # _check_bars releases bottom and top when neither started loading.
        settled = []
        monkeypatch.setattr(tx, "_settle", lambda tok: settled.append(tok))
        tx._pending["holds"] = {"bottom", "top"}
        tx._check_bars(5)
        assert settled == [5]
        assert tx._pending["holds"] == set()

    def test_loaded_ignores_review_and_congrats(self, monkeypatch: pytest.MonkeyPatch) -> None:
        ready_calls = []
        monkeypatch.setattr(tx, "_ready", lambda tok: ready_calls.append(tok))

        tx._pending = {"tok": 7, "state": "review", "web_watch": False, "web_started": False}
        tx._loaded(True)
        assert ready_calls == []

        tx._pending = {"tok": 8, "state": "overview", "web_watch": False, "web_started": False}
        monkeypatch.setattr(tx, "_finished_page", lambda: True)
        tx._loaded(True)
        assert ready_calls == []

        monkeypatch.setattr(tx, "_finished_page", lambda: False)
        tx._loaded(True)
        assert ready_calls == [8]


class TestWindowsHandover:
    def test_make_snap_windows_handover_timeout_and_win_painted(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import aqt.qt

        # Build lightweight fake Qt widget/window classes for _make_snap.
        class _FakeWidget:
            def __init__(self, parent=None) -> None:
                self.visible = False

            def setAttribute(self, *a) -> None:
                pass

            def setFocusPolicy(self, *a) -> None:
                pass

            def setGeometry(self, *a) -> None:
                pass

            def show(self) -> None:
                self.visible = True

            def hide(self) -> None:
                self.visible = False

            def raise_(self) -> None:
                pass

            def repaint(self) -> None:
                pass

            def update(self) -> None:
                pass

            def deleteLater(self) -> None:
                pass

        class _FakeWin:
            def __init__(self) -> None:
                self.dropped = False
                self.opacity = None

            def start(self, pm, rect, painted) -> None:
                self.painted_cb = painted

            def setWindowOpacity(self, v) -> None:
                self.opacity = v

            def drop(self) -> None:
                self.dropped = True

        scheduled = []
        monkeypatch.setattr(aqt.qt, "QWidget", _FakeWidget, raising=False)
        monkeypatch.setattr(aqt.qt.QTimer, "singleShot", lambda ms, fn: scheduled.append((ms, fn)))
        monkeypatch.setattr(tx, "_WIN", True)

        released = []
        monkeypatch.setattr(tx, "release", lambda name, *a: released.append(name))

        parent = types.SimpleNamespace(
            rect=lambda: None, mapToGlobal=lambda p: p, size=lambda: None
        )
        snap = tx._make_snap(parent, pm=object())
        win = _FakeWin()
        snap.to_window(win)
        # SingleShot(0, _arm_handover_timeout) queued on Windows.
        assert scheduled and scheduled[0][0] == 0
        scheduled[0][1]()
        assert scheduled[1][0] == tx.HANDOVER_LIMIT_MS
        # Timeout drops overlay window and releases "picture".
        scheduled[1][1]()
        assert win.dropped is True
        assert snap.win is None
        assert released == ["picture"]

        # Painted path uses _WIN_OPAQUE.
        scheduled.clear()
        win2 = _FakeWin()
        snap2 = tx._make_snap(parent, pm=object())
        snap2.to_window(win2)
        snap2._on_win_painted()
        assert scheduled[-1][0] == tx.HANDOVER_MS
        scheduled[-1][1]()
        assert win2.opacity == pytest.approx(tx._WIN_OPAQUE)


class TestScaleCssSetContentAndJs:
    def test_scale_css_forward_and_backward(self) -> None:
        fwd = tx.scale_css("#qa", fwd=True, tok=3, review=True)
        bwd = tx.scale_css("#qa", fwd=False, tok=3, review=False)
        assert f"scale({1 - tx.DEPTH:g})" in fwd
        assert f"scale({1 + tx.DEPTH:g})" in bwd

    def test_set_content_selects_qa_vs_body_and_same_uses_ready_tag(self) -> None:
        from aqt.deckbrowser import DeckBrowser
        from aqt.overview import Overview
        from aqt.reviewer import Reviewer

        for ctx, expected_sel, same in (
            (Reviewer(), "#qa", False),
            (DeckBrowser(), "body > *:not(script):not(style):not(link)", False),
            (Overview(), "body > *:not(script):not(style):not(link)", True),
        ):
            tx._pending = {"tok": 11, "css": False, "same": same, "fwd": True}
            wc = types.SimpleNamespace(head="")
            tx._set_content(wc, ctx)
            assert tx._pending["css"] is True
            if same:
                assert "<style id='hm-tx'>" not in wc.head
                assert "hmtx:ready:" in wc.head
            else:
                assert expected_sel in wc.head

    def test_on_js_parsing_and_malformed_messages(self, monkeypatch: pytest.MonkeyPatch) -> None:
        events = []
        monkeypatch.setattr(tx, "_ready", lambda tok, from_js=False: events.append(("ready", tok, from_js)))
        monkeypatch.setattr(tx, "_reveal", lambda tok, cause: events.append(("settled", tok, cause)))
        monkeypatch.setattr(tx, "release", lambda name, tok: events.append(("shown", name, tok)))

        assert tx._on_js((False, None), "hmtx:ready:42", None) == (True, None)
        assert tx._on_js((False, None), "hmtx:settled:42", None) == (True, None)
        assert tx._on_js((False, None), "hmtx:shown:42:1", None) == (True, None)
        assert tx._on_js((False, None), "hmtx:frames:42:10:16", None) == (True, None)
        # Malformed messages still handled safely without crashing.
        assert tx._on_js((False, None), "hmtx:ready:notanint", None) == (True, None)
        assert tx._on_js((False, None), "hmtx:shown:bad", None) == (True, None)
        assert tx._on_js((False, None), "other:msg", None) == (False, None)
        assert events == [("ready", 42, True), ("settled", 42, "ready"), ("shown", "view 1", 42)]

    def test_end_scale_token_guard(self, monkeypatch: pytest.MonkeyPatch) -> None:
        ended = []
        monkeypatch.setattr(tx, "_eval_end_js", lambda: ended.append(1))
        tx._scale_tok = 9
        tx._pending = None
        tx._end_scale(8)  # stale token
        assert ended == []
        tx._end_scale(9)
        assert ended == [1]

    def test_set_content_injects_bottom_ready_after_main_css_and_handles_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from aqt.deckbrowser import DeckBrowserBottomBar
        from aqt.overview import OverviewBottomBar
        from aqt.reviewer import ReviewerBottomBar

        for cls in (DeckBrowserBottomBar, OverviewBottomBar, ReviewerBottomBar):
            tx._pending = {
                "tok": 21, "state": "overview", "fwd": True, "css": True,
                "ready": False, "holds": {"bottom"}, "settling": False,
                "web_watch": True, "web_started": True,
                "bottom_watch": True, "bottom_started": False, "bottom_seen": False,
                "top_watch": False, "top_started": False,
                "ready_from_js": False, "had_holds_at_ready": False,
                "same": False, "ms": 180,
            }
            wc = types.SimpleNamespace(head="")
            tx._set_content(wc, cls())
            assert tx._pending["bottom_seen"] is True
            assert "hmtx:bottom:" in wc.head

        # Malformed / stale / matching hmtx:bottom messages
        released = []
        monkeypatch.setattr(tx, "release", lambda name, tok: released.append((name, tok)))
        assert tx._on_js((False, None), "hmtx:bottom:21", None) == (True, None)
        assert tx._on_js((False, None), "hmtx:bottom:bad", None) == (True, None)
        assert released == [("bottom", 21)]

    def test_check_bars_respects_bottom_seen_and_uses_shorter_grace(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert tx.BOTTOM_GRACE_MS == 40
        released = []
        monkeypatch.setattr(tx, "release", lambda name, tok: released.append((name, tok)))

        # bottom_seen=True must NOT be prematurely released by _check_bars
        tx._pending = {
            "tok": 30, "holds": {"bottom"},
            "bottom_watch": True, "bottom_started": False, "bottom_seen": True,
            "top_watch": False, "top_started": False,
        }
        tx._check_bars(30)
        assert released == []

        # bottom_seen=False and bottom_started=False SHOULD be released
        tx._pending["bottom_seen"] = False
        tx._check_bars(30)
        assert released == [("bottom", 30)]

        # _ready from JS tracks ready_from_js and schedules BOTTOM_SEEN_GRACE_MS (not BOTTOM_GRACE_MS) when bottom_seen=True
        import aqt.qt
        scheduled = []
        monkeypatch.setattr(aqt.qt.QTimer, "singleShot", lambda ms, fn: scheduled.append((ms, fn)))
        tx._pending = {
            "tok": 31, "ready": False, "holds": {"bottom"}, "settling": False,
            "bottom_watch": True, "bottom_started": False, "bottom_seen": True,
            "top_watch": False, "top_started": False,
            "ready_from_js": False, "had_holds_at_ready": False,
        }
        tx._ready(31, from_js=True)
        assert tx._pending["ready_from_js"] is True
        assert tx._pending["had_holds_at_ready"] is True
        assert len(scheduled) == 1 and scheduled[0][0] == tx.BOTTOM_SEEN_GRACE_MS
        released.clear()
        scheduled[0][1]()
        assert released == [("bottom", 31)]

    def test_loaded_and_bottom_loaded_reject_stale_before_load_started(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(tx, "_finished_page", lambda: False)
        ready_calls = []
        monkeypatch.setattr(tx, "_ready", lambda tok, from_js=False: ready_calls.append((tok, from_js)))

        # Stale loadFinished before loadStarted is ignored even when css=True
        for css_flag in (False, True):
            tx._pending = {
                "tok": 50, "state": "deckBrowser", "css": css_flag, "ready": False,
                "web_watch": True, "web_started": False,
            }
            tx._loaded(True)
            assert ready_calls == []

        # Token-scoped JS message handles coalesced loads even when web_started=False
        assert tx._on_js((False, None), "hmtx:ready:50", None) == (True, None)
        assert ready_calls == [(50, True)]

        # _bottom_loaded(True) ignores stale loads while bottom_started=False even when bottom_seen=True
        released = []
        monkeypatch.setattr(tx, "release", lambda name, tok: released.append((name, tok)))
        tx._pending = {"tok": 51, "bottom_watch": True, "bottom_started": False, "bottom_seen": True}
        tx._bottom_loaded(True)
        assert released == []

        # Token-scoped bottom JS message releases "bottom" safely
        assert tx._on_js((False, None), "hmtx:bottom:51", None) == (True, None)
        assert released == [("bottom", 51)]

    def test_settle_fast_path_single_raf_and_double_raf(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import aqt
        import aqt.qt

        bg = load_addon_module("background")
        mw = make_fake_mw()
        mw.form.centralwidget = types.SimpleNamespace(layout=lambda: types.SimpleNamespace(activate=lambda: None))
        mw.web.geometry = lambda: (0, 0, 800, 600)
        monkeypatch.setattr(aqt, "mw", mw)

        scheduled = []
        monkeypatch.setattr(aqt.qt.QTimer, "singleShot", lambda ms, fn: scheduled.append((ms, fn)))
        revealed = []
        monkeypatch.setattr(tx, "_reveal", lambda tok, cause="ready": revealed.append((tok, cause)))

        # 1. Fast path: no bg, unchanged geometry, had_holds_at_ready=False (works for both JS and loadFinished)
        monkeypatch.setattr(bg, "current_path", lambda: None)
        tx._pending = {"tok": 40, "ready_from_js": True, "had_holds_at_ready": False}
        tx._settle(40)
        assert revealed == [(40, "ready")]
        assert mw.web.js_calls == []

        revealed.clear()
        tx._pending = {"tok": 43, "ready_from_js": False, "had_holds_at_ready": False}
        tx._settle(43)
        assert revealed == [(43, "ready")]
        assert mw.web.js_calls == []

        # 2. Single-rAF path: no bg, holds existed when ready fired
        revealed.clear()
        mw.web.js_calls.clear()
        tx._pending = {"tok": 41, "ready_from_js": True, "had_holds_at_ready": True}
        tx._settle(41)
        assert revealed == []
        assert mw.web.js_calls == [tx.SETTLE_1_JS % 41]
        assert any(ms == tx.SETTLE_MS for ms, _ in scheduled)

        # 3. Double-rAF path: background photo enabled
        pushed = []
        monkeypatch.setattr(bg, "current_path", lambda: "builtin_backgrounds/dusk.webp")
        monkeypatch.setattr(bg, "_push_boxes", lambda: pushed.append(True))
        mw.web.js_calls.clear()
        tx._pending = {"tok": 42, "ready_from_js": True, "had_holds_at_ready": False}
        tx._settle(42)
        assert pushed == [True]
        assert mw.web.js_calls == [tx.SETTLE_JS % 42]

