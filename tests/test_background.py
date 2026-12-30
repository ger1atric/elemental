"""Unit tests for addon/background.py — visibility gating, rotation, fallbacks, and DOM layers."""

from __future__ import annotations

import os
import types

import pytest

from tests.helpers import load_addon_module, make_fake_mw

bg = load_addon_module("background")
top_strip = load_addon_module("top_strip")
photo_packs = load_addon_module("photo_packs")


@pytest.fixture(autouse=True)
def _isolate_bg(monkeypatch: pytest.MonkeyPatch, tmp_path):
    uf = tmp_path / "user_files"
    folder = uf / "backgrounds"
    builtin = tmp_path / "builtin_backgrounds"
    folder.mkdir(parents=True, exist_ok=True)
    builtin.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(bg, "_dir", str(uf))
    monkeypatch.setattr(bg, "FOLDER", str(folder))
    monkeypatch.setattr(bg, "BUILTIN_DIR", str(builtin))
    monkeypatch.setattr(bg, "_STATE", str(uf / "background_state.json"))
    monkeypatch.setattr(bg, "_pkg", "my_addon")
    bg._state = None
    bg._credits = None
    bg._launch_pending = True
    monkeypatch.setattr(top_strip, "_phone", lambda: False)
    monkeypatch.setattr(bg, "_get_config", lambda: {})
    yield
    bg._state = None
    bg._credits = None


class TestVisibilityGating:
    def test_in_review_and_on_bars_gating(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(bg, "current_path", lambda conf=None: "builtin_backgrounds/dusk.webp")

        base = {"background_enabled": True, "background_in_review": True, "background_on_bars": True}
        assert bg.in_review(dict(base, background_enabled=False)) is False
        assert bg.in_review(dict(base, background_opacity_review=0)) is False
        assert bg.in_review(dict(base, background_opacity_review=-0.1)) is False
        assert bg.in_review(dict(base, background_opacity_review="bad")) is False
        assert bg.in_review(dict(base, background_opacity_review=None)) is False
        assert bg.in_review(dict(base, background_opacity_review=0.2)) is True

        assert bg.on_bars(dict(base, background_opacity_main=0), state="deckBrowser") is False
        assert bg.on_bars(dict(base, background_opacity_main="bad"), state="deckBrowser") is False
        assert bg.on_bars(
            dict(base, background_opacity_main=0.6, background_opacity_review=0.0),
            state="review",
        ) is False
        assert bg.on_bars(
            dict(base, background_opacity_main=0.0, background_opacity_review=0.2),
            state="review",
        ) is True

        monkeypatch.setattr(bg, "current_path", lambda conf=None: None)
        assert bg.in_review(dict(base, background_opacity_review=0.2)) is False
        assert bg.on_bars(dict(base, background_opacity_main=0.6), state="deckBrowser") is False

    def test_merge_cfg_does_not_mutate_input(self) -> None:
        inp = {"background_enabled": True, "extra": 123}
        merged = bg._merge_cfg(inp)
        assert merged["background_enabled"] is True
        assert "extra" not in merged
        assert "background_opacity_main" not in inp


class TestSelectionRotationAndFallback:
    def _create_photos(self, names: list[str]) -> None:
        for n in names:
            (bg.FOLDER and os.path.join(bg.FOLDER, n))
            with open(os.path.join(bg.FOLDER, n), "wb") as f:
                f.write(b"x")

    def test_current_fixed_launch_and_daily(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._create_photos(["a.jpg", "b.jpg", "c.jpg"])
        base = {"background_enabled": True, "background_image": "b.jpg"}

        assert bg.current(dict(base, background_rotation="fixed")) == "b.jpg"

        # Launch mode rotates once per _launch_pending flag.
        bg._state = None
        bg._launch_pending = True
        first = bg.current(dict(base, background_rotation="launch"))
        assert first in ("a.jpg", "b.jpg", "c.jpg")
        assert bg.current(dict(base, background_rotation="launch")) == first

        # Daily mode keeps current until cutoff passes.
        bg._state = {"current": "a.jpg", "seen": ["a.jpg"], "until": 9_999_999_999}
        assert bg.current(dict(base, background_rotation="daily")) == "a.jpg"

        bg._state = {"current": "a.jpg", "seen": ["a.jpg"], "until": 0}
        nxt = bg.current(dict(base, background_rotation="daily"))
        assert nxt in ("b.jpg", "c.jpg")

    def test_advance_cycles_all_photos_without_immediate_repeat(self) -> None:
        files = ["a.jpg", "b.jpg", "c.jpg"]
        st = {"current": "a.jpg", "seen": ["a.jpg"]}
        seen = ["a.jpg"]
        for _ in range(5):
            prev = st["current"]
            bg._advance(st, files)
            assert st["current"] != prev
            seen.append(st["current"])
        assert set(seen[:3]) == set(files)

    def test_photo_rel_fallback_and_forward_slashes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(photo_packs, "photo_file", lambda stem: os.path.join(bg.BUILTIN_DIR, f"missing_{stem}.webp"))
        # Undownloaded built-in falls back to small_rel with forward slashes.
        rel = bg.photo_rel("dusk")
        assert rel == bg.small_rel("dusk")
        assert "\\" not in rel

    def test_credit_parsing(self) -> None:
        with open(os.path.join(bg.BUILTIN_DIR, "CREDITS.txt"), "w", encoding="utf-8") as f:
            f.write("coast.webp   Leo Visions   https://unsplash.com/photos/abc\n")
            f.write("ignored line\n")
        assert bg.credit("coast") == ("Leo Visions", "https://unsplash.com/photos/abc")
        assert bg.credit("missing") is None


class TestDomSwapAndLayers:
    def test_layer_for_screens_and_bars(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from aqt.deckbrowser import DeckBrowser, DeckBrowserBottomBar
        from aqt.overview import Overview
        from aqt.reviewer import Reviewer, ReviewerBottomBar
        from aqt.toolbar import TopToolbar

        monkeypatch.setattr(bg, "_get_config", lambda: {"background_in_review": True, "background_on_bars": True})
        assert bg._layer_for(DeckBrowser()) == ("background_opacity_main", "center")
        assert bg._layer_for(Overview()) == ("background_opacity_main", "center")
        assert bg._layer_for(Reviewer()) == ("background_opacity_review", "center")
        assert bg._layer_for(DeckBrowserBottomBar()) == ("background_opacity_main", "bottom")
        assert bg._layer_for(TopToolbar())[1] == "top"
        assert bg._layer_for(ReviewerBottomBar())[0] == "background_opacity_review"

        monkeypatch.setattr(bg, "_get_config", lambda: {"background_in_review": False, "background_on_bars": False})
        assert bg._layer_for(Reviewer()) is None
        assert bg._layer_for(TopToolbar()) is None

    def test_on_ts_page_only_injects_on_congrats(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(bg, "current_path", lambda conf=None: "builtin_backgrounds/dusk.webp")
        web = make_fake_mw().web
        web.page = lambda: types.SimpleNamespace(url=lambda: types.SimpleNamespace(path=lambda: "/other.html"))
        bg._on_ts_page(web)
        assert web.js_calls == []

        web.page = lambda: types.SimpleNamespace(url=lambda: types.SimpleNamespace(path=lambda: "/congrats.html"))
        bg._on_ts_page(web)
        assert len(web.js_calls) == 1
        assert "hm-background" in web.js_calls[0]

    def test_swap_phone_path_and_url_encoding(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert bg.url("user_files/backgrounds/my photo.jpg") == "/_addons/my_addon/user_files/backgrounds/my%20photo.jpg"

        pushed = []
        monkeypatch.setattr(top_strip, "_phone", lambda: True)
        monkeypatch.setattr(bg, "_phone_push", lambda again=False: pushed.append(again))
        bg._swap(["a.jpg"], "b.jpg")
        assert pushed == [False]

    def test_css_live_and_box(self) -> None:
        css = bg._css("builtin_backgrounds/dusk.webp", 0.5, position="top", live=True, box=(-40, 800))
        assert "--hm-bg-opacity" in css
        assert "transition:opacity .25s" in css
        assert "--hm-ph-top:-40px" in css
        assert "--hm-ph-h:800px" in css
