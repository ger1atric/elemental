"""Unit tests for addon/review_pill.py — config fallback, gradients, smoothing, and preview safety."""

from __future__ import annotations

import math
import re

import pytest

from tests.helpers import load_addon_module, make_fake_mw

rp = load_addon_module("review_pill")
touch = load_addon_module("touch")
calm_home = load_addon_module("calm_home")


@pytest.fixture(autouse=True)
def _reset_rp(monkeypatch: pytest.MonkeyPatch):
    rp._get_config = lambda: {}
    rp._shown_asked = 0
    rp._shown_done = 0
    rp._bar_page = False
    rp._bar_on = False
    rp._bar_fits = True
    monkeypatch.setattr(rp, "_write_ring_log", lambda stamped: None)
    monkeypatch.setattr(rp, "ring_log", lambda line: None)
    yield
    rp._bar_page = False
    rp._bar_on = False
    rp._bar_fits = True


class TestConfigAndGating:
    def test_cfg_legacy_fallback_vs_new_keys(self) -> None:
        rp._get_config = lambda: {"review_pill_shows": "time"}
        c = rp._cfg()
        assert c["show_retention"] is False
        assert c["show_time_left"] is True

        rp._get_config = lambda: {"review_pill_shows": "numbers"}
        c = rp._cfg()
        assert c["show_retention"] is True
        assert c["retention_style"] == "numbers"

        rp._get_config = lambda: {
            "review_pill_shows": "time",
            "review_pill_show_retention": True,
            "review_pill_retention_style": "hover",
        }
        c = rp._cfg()
        assert c["show_retention"] is True
        assert c["retention_style"] == "hover"

    def test_noblur_gating_in_bar_update(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mw = make_fake_mw()
        monkeypatch.setattr(rp, "mw", mw)

        monkeypatch.setattr(rp, "_low_power", lambda: False)
        monkeypatch.setattr(rp, "_bg_on_bars", lambda: False)
        rp._bar_update({"pill": "x"}, "top-right")
        assert '"noblur": true' in mw.toolbar.web.js_calls[-1]

        monkeypatch.setattr(rp, "_bg_on_bars", lambda: True)
        rp._bar_update({"pill": "x"}, "top-right")
        assert '"noblur": false' in mw.toolbar.web.js_calls[-1]

        monkeypatch.setattr(rp, "_low_power", lambda: True)
        rp._bar_update({"pill": "x"}, "top-right")
        assert '"noblur": true' in mw.toolbar.web.js_calls[-1]

    def test_level_bar_mode_gating(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mw = make_fake_mw()
        mw.pm.hide_top_bar = lambda: False
        monkeypatch.setattr(rp, "mw", mw)
        monkeypatch.setattr(load_addon_module("calm_home"), "enabled", lambda cfg: True)
        monkeypatch.setattr(load_addon_module("touch"), "narrow", lambda: False)

        assert rp._level({"position": "bottom-right", "draggable": False}) is False
        assert rp._level({"position": "top-right", "draggable": True}) is False
        assert rp._level({"position": "top-right", "draggable": False}) is True


class TestMathAndSparkline:
    def test_gradient_rgb_and_target_fraction_clamping(self) -> None:
        assert rp._gradient_rgb(0.5, 0.75, 0.95) == rp._GRAD_BAD
        assert rp._gradient_rgb(0.99, 0.75, 0.95) == rp._GRAD_GOOD
        assert rp._gradient_rgb(0.85, 0.75, 0.95) == pytest.approx(rp._GRAD_MID)
        assert rp._gradient_rgb(0.90, 0.90, 0.90) == rp._GRAD_GOOD
        assert rp._gradient_rgb(0.80, 0.90, 0.90) == rp._GRAD_BAD

        assert rp._target_fraction({"target_retention": 0}) == pytest.approx(0.01)
        assert rp._target_fraction({"target_retention": 120}) == pytest.approx(0.99)
        assert rp._target_fraction({"target_retention": 90}) == pytest.approx(0.90)

    def test_soften_preserves_endpoints(self) -> None:
        src = [10.0, 20.0, 80.0, 30.0, 95.0]
        out = rp._soften(src, 2)
        assert out[0] == src[0]
        assert out[-1] == src[-1]
        assert rp._soften(src, 0) == src

    def test_smooth_path_monotone_no_nan_no_overshoot(self) -> None:
        pts = [(0.0, 10.0), (10.0, 10.0), (20.0, 2.0), (30.0, 2.0), (40.0, 12.0)]
        d = rp._smooth_path(pts)
        assert "nan" not in d.lower()
        assert "inf" not in d.lower()
        # Check all numeric y-values stay within [min_y, max_y] (no overshoot).
        coords = [float(x) for x in re.findall(r"-?\d+\.\d+", d)]
        ys = coords[1::2]
        assert all(2.0 - 1e-6 <= y <= 12.0 + 1e-6 for y in ys)
        assert math.isfinite(sum(coords))


class TestSequencesAndPreview:
    def test_card_shown_stale_and_duplicate_guard(self, monkeypatch: pytest.MonkeyPatch) -> None:
        updates = []
        monkeypatch.setattr(rp, "_schedule_update", lambda: updates.append(1))
        rp._shown_asked = 5
        rp._shown_done = 3

        rp.card_shown("bad")
        rp.card_shown(4)   # stale
        rp.card_shown(3)   # duplicate
        assert updates == []

        rp.card_shown(5)
        assert updates == [1]
        rp.card_shown(5)   # duplicate after handling
        assert updates == [1]

    def test_on_bar_message_variants(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mw = make_fake_mw()
        mw.state = "review"
        monkeypatch.setattr(rp, "mw", mw)
        updates = []
        monkeypatch.setattr(rp, "_schedule_update", lambda: updates.append(1))

        rp._bar_on = True
        for msg, expected in (("0", "false"), ("1", "true"), ("tap", "'tap'")):
            rp.on_bar_message(msg)
            assert f"peek({expected})" in mw.reviewer.web.js_calls[-1]

        rp._bar_page = True
        rp.on_bar_message("missing")
        assert rp._bar_page is False
        assert len(updates) == 1

        rp.on_bar_message("fit:0")
        assert rp._bar_fits is False
        assert len(updates) == 2
        rp.on_bar_message("fit:0")  # unchanged -> no extra schedule
        assert len(updates) == 2
        rp.on_bar_message("fit:1")
        assert rp._bar_fits is True
        assert len(updates) == 3

    def test_preview_payload_restores_globals_on_exception(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        orig_cfg = rp._cfg
        orig_night = rp._is_night
        orig_lock = rp._lock_in

        def boom():
            raise RuntimeError("preview boom")

        monkeypatch.setattr(rp, "_build_payload", boom)
        with pytest.raises(RuntimeError, match="preview boom"):
            rp.preview_payload({"show_retention": True}, night=True, show_left=False)

        assert rp._cfg is orig_cfg
        assert rp._is_night is orig_night
        assert rp._lock_in is orig_lock
