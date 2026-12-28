"""Unit tests for addon/themes.py."""

from __future__ import annotations

import copy
import pathlib
import re

import pytest

from tests.helpers import ADDON_DIR, load_addon_module

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


@pytest.fixture()
def themes(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path):
    mod = load_addon_module("themes")
    photos_dir = tmp_path / "theme_photos"
    photos_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(mod, "PERSONAL_FILE", str(tmp_path / "photo_themes.json"))
    monkeypatch.setattr(mod, "PERSONAL_PHOTOS", str(photos_dir))
    yield mod


@pytest.fixture()
def background():
    return load_addon_module("background")


def _sample_palette(color: str = "#112233") -> dict:
    return {
        "base": color,
        "today": color,
        "forecast": color,
        "empty": color,
        "reviews": color,
        "time": color,
        "studied": color,
        "retention": color,
        "fcast": color,
        "fsrs": color,
        "time_view": color,
        "new_view": color,
        "new": color,
        "learn": color,
        "due": color,
        "filtered": color,
        "shade": color,
    }


class TestBuiltinThemeSchemas:
    def test_all_builtin_themes_have_valid_hex_palettes_and_shade(self, themes):
        expected_fields = set(themes.FIELDS.keys()) | {"empty"}
        builtin_keys = [k for k, t in themes.THEMES.items() if not t.get("personal")]
        assert len(builtin_keys) > 0

        for key in builtin_keys:
            t = themes.THEMES[key]
            assert isinstance(t.get("name"), str) and t["name"]
            assert key in themes.SHADE, f"Missing SHADE entry for {key}"
            for mode in ("light", "dark"):
                pal = t[mode]
                assert set(pal.keys()) == expected_fields, f"Field mismatch in {key}.{mode}"
                for field, val in pal.items():
                    assert _HEX_RE.fullmatch(val), f"Invalid hex {val!r} for {key}.{mode}.{field}"

    def test_builtin_photo_themes_exist_in_background_and_have_thumbnails(self, themes, background):
        small_dir = ADDON_DIR / "builtin_backgrounds" / "small"
        photo_themes = [(k, t) for k, t in themes.THEMES.items() if not t.get("personal") and t.get("photo")]
        assert len(photo_themes) > 0
        for key, t in photo_themes:
            photo_key = t["photo"]
            assert photo_key in background.BUILTIN, f"{key} photo {photo_key!r} missing from background.BUILTIN"
            assert (small_dir / f"{photo_key}.jpg").is_file(), f"Missing thumbnail for {photo_key}"


class TestApplyAndKeepSaved:
    def test_apply_overlays_without_mutating_themes(self, themes):
        before = copy.deepcopy(themes.THEMES["ocean"])
        conf = {"heatmap_theme": "ocean", "base_color": "#000000"}
        out = themes.apply(conf, night=False)
        assert out is conf
        assert conf["base_color"] == themes.THEMES["ocean"]["light"]["base"]
        assert conf["empty_color"] == themes.THEMES["ocean"]["light"]["empty"]
        assert conf["empty_color_night"] == themes.THEMES["ocean"]["dark"]["empty"]
        assert themes.THEMES["ocean"] == before

    def test_keep_saved_colors_restores_and_pops_absent(self, themes):
        saved = {"base_color": "#abcdef", "today_color": "#123456"}
        conf = {
            "heatmap_theme": "ocean",
            "base_color": "#111111",
            "today_color": "#222222",
            "forecast_color": "#333333",
        }
        themes.keep_saved_colors(conf, saved)
        assert conf["base_color"] == "#abcdef"
        assert conf["today_color"] == "#123456"
        assert "forecast_color" not in conf

        # Custom theme leaves colors untouched.
        custom = {"heatmap_theme": "custom", "base_color": "#999999"}
        themes.keep_saved_colors(custom, saved)
        assert custom["base_color"] == "#999999"


class TestReadableText:
    @pytest.mark.parametrize(
        ("color", "expected"),
        [
            ("#ffffff", "#1e1e1e"),
            ("#f0f0f0", "#1e1e1e"),
            ("#ffff00", "#1e1e1e"),
            ("#000000", "#fff"),
            ("#1e1e1e", "#fff"),
            ("#001144", "#fff"),
            ("not-a-hex", "#fff"),
            ("#12", "#fff"),
        ],
    )
    def test_readable_text(self, themes, color, expected):
        assert themes.readable_text(color) == expected


class TestAddPhotoThemeAndFrames:
    def test_add_photo_theme_valid_and_cleanup(self, themes, monkeypatch):
        photos_dir = pathlib.Path(themes.PERSONAL_PHOTOS)
        (photos_dir / "day.jpg").write_bytes(b"img")
        (photos_dir / "night.jpg").write_bytes(b"img")

        key = "test_personal_theme_xyz"
        monkeypatch.setitem(themes.THEMES, key, None)
        themes.THEMES.pop(key, None)
        monkeypatch.delitem(themes.PERSONAL, key, raising=False)

        spec = {
            "name": "Test Personal",
            "photo": "day.jpg",
            "position": "center 30%",
            "light": _sample_palette("#224466"),
            "dark": _sample_palette("#88aacc"),
            "frames": [["day.jpg", "day", 0.5], ["night.jpg", "night", 0.5]],
            "places": {"UTC": [51.5, -0.1]},
        }
        try:
            themes.add_photo_theme(key, spec)
            assert key in themes.THEMES
            assert key in themes.PERSONAL
            assert themes.PERSONAL[key]["file"] == "day.jpg"
            assert themes.PERSONAL[key]["position"] == "center 30%"
            assert len(themes.PERSONAL[key]["frames"]) == 2
            assert themes.PERSONAL[key]["places"] == {"UTC": (51.5, -0.1)}
        finally:
            themes.THEMES.pop(key, None)
            themes.PERSONAL.pop(key, None)

    def test_add_photo_theme_rejects_bad_keys_hex_and_missing_photo(self, themes):
        spec = {
            "name": "Bad",
            "photo": "missing.jpg",
            "light": _sample_palette("#224466"),
            "dark": _sample_palette("#88aacc"),
        }
        # Bad key is ignored silently.
        themes.add_photo_theme("Bad Key!", spec)
        assert "Bad Key!" not in themes.THEMES

        # Missing photo is ignored silently.
        themes.add_photo_theme("missing_photo_test_key", spec)
        assert "missing_photo_test_key" not in themes.THEMES

        # Bad hex raises ValueError.
        bad_hex = dict(spec, light=_sample_palette("#zzzzzz"))
        with pytest.raises(ValueError):
            themes.add_photo_theme("bad_hex_test_key", bad_hex)

    def test_frames_validation_bounds(self, themes):
        photos_dir = pathlib.Path(themes.PERSONAL_PHOTOS)
        (photos_dir / "a.jpg").write_bytes(b"img")
        (photos_dir / "b.jpg").write_bytes(b"img")

        # Too few frames -> {}
        assert themes._frames({"frames": [["a.jpg", "day", 0.5]]}) == {}
        # Invalid kind -> {}
        assert themes._frames({"frames": [["a.jpg", "noon", 0.5], ["b.jpg", "night", 0.5]]}) == {}
        # Out-of-bounds hour/fraction offset -> {}
        assert themes._frames({"frames": [["a.jpg", "rise", 13.0], ["b.jpg", "set", 0.0]]}) == {}
        # Missing file -> {}
        assert themes._frames({"frames": [["a.jpg", "day", 0.5], ["nope.jpg", "night", 0.5]]}) == {}

        # Invalid lat/lon entries are filtered out while valid ones are kept.
        res = themes._frames({
            "frames": [["a.jpg", "day", 0.5], ["b.jpg", "night", 0.5]],
            "places": {"BadLat": [95, 0], "BadLon": [0, 190], "Good": [40.0, -74.0]},
        })
        assert res["places"] == {"Good": (40.0, -74.0)}


class TestGlowScale:
    def test_glow_stops_and_glow(self, themes):
        stops_light = themes.glow_stops("#3366cc", night=False)
        stops_dark = themes.glow_stops("#3366cc", night=True)
        assert len(stops_light) == 3
        assert len(stops_dark) == 3
        assert stops_light[1] == "#3366cc"
        assert stops_dark[1] == "#3366cc"
        assert all(_HEX_RE.fullmatch(c) for c in stops_light + stops_dark)

        c0 = themes.glow("#3366cc", 0.0, night=False)
        c1 = themes.glow("#3366cc", 1.0, night=False)
        assert _HEX_RE.fullmatch(c0) and _HEX_RE.fullmatch(c1)
        assert c0 != c1

    def test_glow_lut_inverted_reverses(self, themes):
        normal = themes.glow_lut("#2da44e", night=True, inverted=False, n=17)
        inv = themes.glow_lut("#2da44e", night=True, inverted=True, n=17)
        assert len(normal) == 17
        assert inv == list(reversed(normal))

    def test_glow_ranker_edge_cases(self, themes):
        assert themes.glow_ranker([])(5) == 1.0
        assert themes.glow_ranker([0, -3])(10) == 1.0
        assert themes.glow_ranker([7])(7) == 1.0

        r = themes.glow_ranker([0, -5, 10, 20, 20, 30])
        assert r(10) == pytest.approx(0.0)
        assert r(30) == pytest.approx(1.0)
        assert r(20) == pytest.approx(0.5)
        assert 0.0 <= r(0) <= 1.0
