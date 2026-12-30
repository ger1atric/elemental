"""Tier 2 smoke & catalog integrity tests for the Elemental Anki add-on."""

from __future__ import annotations

import hashlib
import json
import pathlib
import py_compile
import re

import pytest

from tests.helpers import ADDON_DIR, REPO_ROOT, THEMES_DIR, load_addon_module

LANG_CODES = ("de", "es", "pt", "zh")
REQUIRED_THEME_FIELDS = (
    "key",
    "name",
    "by",
    "page",
    "version",
    "size",
    "sha256",
    "small_size",
    "small_sha256",
)
# Pure / low-dependency modules that must import cleanly without Anki/Qt.
HEADLESS_IMPORT_MODULES = (
    "accuracy",
    "brand",
    "card_milestones",
    "changelog",
    "config_file",
    "day_view",
    "estimator",
    "exam_plan",
    "forecast_band",
    "graph_marks",
    "greetings",
    "help_text",
    "icons",
    "journal",
    "lang",
    "lowpower",
    "moments",
    "photo_copies",
    "sky",
    "startup_cache",
    "theme_rotation",
    "themes",
)
PLACEHOLDER_RE = re.compile(r"\{[^{}]+\}|%[sd]")


def test_py_compile_all_addon_and_add_theme(tmp_path: pathlib.Path) -> None:
    targets = sorted(ADDON_DIR.glob("*.py")) + [THEMES_DIR / "add_theme.py"]
    assert len(targets) >= 60, f"Expected >= 60 Python files, found {len(targets)}"
    for src in targets:
        cfile = tmp_path / f"{src.stem}.pyc"
        py_compile.compile(str(src), cfile=str(cfile), doraise=True)


@pytest.mark.parametrize(
    "rel_path",
    [
        "addon/config.json",
        "addon/manifest.json",
        "addon/lang/de.json",
        "addon/lang/es.json",
        "addon/lang/pt.json",
        "addon/lang/zh.json",
        "themes/list.json",
    ],
)
def test_json_files_valid(rel_path: str) -> None:
    path = REPO_ROOT / rel_path
    assert path.is_file(), f"Missing JSON file: {path}"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)


def _load_langs() -> dict[str, dict]:
    return {
        code: json.loads((ADDON_DIR / "lang" / f"{code}.json").read_text(encoding="utf-8"))
        for code in LANG_CODES
    }


def test_lang_key_parity_and_plural_structure() -> None:
    langs = _load_langs()
    ref_keys = set(langs["de"])
    for code in LANG_CODES:
        assert set(langs[code]) == ref_keys, (
            f"Locale {code} key mismatch: "
            f"missing={ref_keys - set(langs[code])}, extra={set(langs[code]) - ref_keys}"
        )
        for key, value in langs[code].items():
            if isinstance(value, list):
                assert len(value) == 2, f"{code}[{key!r}] plural list must have length 2"
                assert all(isinstance(s, str) and s.strip() for s in value), (
                    f"{code}[{key!r}] plural list entries must be non-empty strings"
                )
            else:
                assert isinstance(value, str) and value.strip(), (
                    f"{code}[{key!r}] must be a non-empty string"
                )


def test_lang_placeholder_consistency() -> None:
    langs = _load_langs()
    for key in sorted(langs["de"]):
        # Compare placeholders across locales that use the same value shape
        # (zh has no plural inflection so 63 keys are strings; de uses strings for
        # 4 keys whose singular and plural forms are identical).
        list_vals = {}
        str_vals = {}
        for code in LANG_CODES:
            val = langs[code][key]
            if isinstance(val, list):
                list_vals[code] = val
            else:
                str_vals[code] = val

        if len(list_vals) > 1:
            for idx in (0, 1):
                found = {c: sorted(PLACEHOLDER_RE.findall(v[idx])) for c, v in list_vals.items()}
                assert len({tuple(x) for x in found.values()}) == 1, (
                    f"Placeholder mismatch in {key!r}[{idx}]: {found}"
                )

        if len(str_vals) > 1:
            found = {c: sorted(PLACEHOLDER_RE.findall(v)) for c, v in str_vals.items()}
            assert len({tuple(x) for x in found.values()}) == 1, (
                f"Placeholder mismatch in {key!r}: {found}"
            )

        # Even where a locale collapses a plural list to a single string, it must
        # preserve the plural form's placeholders.
        if list_vals and str_vals:
            ref_ph = sorted(PLACEHOLDER_RE.findall(next(iter(list_vals.values()))[1]))
            for code, val in str_vals.items():
                got_ph = sorted(PLACEHOLDER_RE.findall(val))
                assert got_ph == ref_ph, (
                    f"Placeholder mismatch in {code}[{key!r}] (str vs plural): {got_ph} != {ref_ph}"
                )


def test_themes_catalog_and_thumbnails_integrity() -> None:
    themes_mod = load_addon_module("themes")
    builtin_keys = set(themes_mod.THEMES.keys())

    catalog = json.loads((THEMES_DIR / "list.json").read_text(encoding="utf-8"))
    entries = catalog["themes"]
    assert isinstance(entries, list) and entries

    seen_keys: set[str] = set()
    small_dir = THEMES_DIR / "small"
    for entry in entries:
        for field in REQUIRED_THEME_FIELDS:
            assert field in entry, f"Theme entry missing {field!r}: {entry.get('key')}"
        key = entry["key"]
        assert key not in seen_keys, f"Duplicate theme key in list.json: {key!r}"
        seen_keys.add(key)
        assert key not in builtin_keys, f"list.json key collides with built-in theme: {key!r}"

        thumb = small_dir / f"{key}.jpg"
        assert thumb.is_file(), f"Missing thumbnail for theme {key!r}: {thumb}"
        raw = thumb.read_bytes()
        assert len(raw) == entry["small_size"], (
            f"Thumbnail size mismatch for {key!r}: {len(raw)} != {entry['small_size']}"
        )
        digest = hashlib.sha256(raw).hexdigest()
        assert digest == entry["small_sha256"], (
            f"Thumbnail sha256 mismatch for {key!r}: {digest} != {entry['small_sha256']}"
        )

    actual_jpgs = {p.stem for p in small_dir.glob("*.jpg")}
    orphans = actual_jpgs - seen_keys
    assert not orphans, f"Orphan thumbnails in themes/small/: {sorted(orphans)}"


@pytest.mark.parametrize("mod_name", HEADLESS_IMPORT_MODULES)
def test_headless_import_smoke(mod_name: str) -> None:
    mod = load_addon_module(mod_name)
    assert mod is not None


@pytest.mark.anki_integration
def test_real_anki_integration_placeholder() -> None:
    """Placeholder proving the ``anki_integration`` marker is registered and excluded by default."""
    import aqt

    assert hasattr(aqt, "QMainWindow")
    assert False, "Requires a real Anki/Qt runtime"
