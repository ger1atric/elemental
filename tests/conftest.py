"""Pytest configuration and shared zero-Anki fixtures for Elemental tests."""

from __future__ import annotations

import pathlib
import sys

import pytest

from tests.helpers import (
    install_anki_stubs,
    make_fake_col,
    make_fake_mw,
    patch_user_files,
    reset_hooks,
)

# Install stubs before test collection so addon modules can be imported cleanly.
install_anki_stubs()


@pytest.fixture(autouse=True)
def _isolate_test_state(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """Isolate hooks, fake mw, language state, and user_files paths between tests."""
    import aqt

    reset_hooks()
    mw = make_fake_mw()
    monkeypatch.setattr(aqt, "mw", mw, raising=False)
    patch_user_files(monkeypatch, tmp_path)

    lang_mod = sys.modules.get("elemental.lang")
    if lang_mod is not None and hasattr(lang_mod, "use"):
        lang_mod.use("en")

    yield

    reset_hooks()
    lang_mod = sys.modules.get("elemental.lang")
    if lang_mod is not None and hasattr(lang_mod, "use"):
        lang_mod.use("en")


@pytest.fixture()
def fake_col(tmp_path: pathlib.Path):
    col = make_fake_col(tmp_path)
    try:
        yield col
    finally:
        col.close()


@pytest.fixture()
def fake_mw(monkeypatch: pytest.MonkeyPatch, fake_col):
    import aqt

    mw = make_fake_mw(col=fake_col)
    monkeypatch.setattr(aqt, "mw", mw, raising=False)
    return mw
