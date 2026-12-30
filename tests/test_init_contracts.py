"""Targeted regression contracts for addon/__init__.py loaded in an isolated fixture."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import types

import pytest

from tests import helpers


class _StubDeckBrowser:
    pass


class _StubDeckBrowserBottomBar:
    pass


class _StubOverview:
    pass


class _StubOverviewBottomBar:
    pass


class _StubReviewer:
    pass


class _StubReviewerBottomBar:
    pass


class _StubTopToolbar:
    pass


class _StubDeckCollapseScope:
    REVIEWER = "reviewer"


class _StubRenderDeckNodeContext:
    def __init__(self, current_deck_id=1) -> None:
        self.current_deck_id = current_deck_id


class _FakeOp:
    """Controllable stand-in for Anki's QueryOp / set_deck_collapsed op."""

    def __init__(self, result=None, auto_run=False) -> None:
        self.result = result
        self.auto_run = auto_run
        self.success_cb = None
        self.failure_cb = None
        self.started = False

    def failure(self, fn):
        self.failure_cb = fn
        return self

    def run_in_background(self, *args, **kwargs):
        self.started = True
        if self.auto_run and self.success_cb is not None:
            self.success_cb(self.result)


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


def _make_web():
    web = helpers.FakeWebView()
    web._eval_cb_calls = []
    web._bg_colors = []
    page = types.SimpleNamespace(setBackgroundColor=lambda color: web._bg_colors.append(color))
    web.page = lambda: page

    def _eval_with_cb(js, cb=None):
        web.js_calls.append(js)
        web._eval_cb_calls.append((js, cb))

    web.evalWithCallback = _eval_with_cb
    return web


@pytest.fixture()
def addon_env(monkeypatch, tmp_path):
    """Load addon/__init__.py in full isolation and restore global state on teardown."""
    saved_modules = dict(sys.modules)
    saved_hooks = {name: list(hook._callbacks) for name, hook in helpers._FAKE_HOOKS.items()}
    import aqt

    saved_mw = getattr(aqt, "mw", None)
    lang_before = sys.modules.get("elemental.lang")
    saved_lang_code = getattr(lang_before, "code", None) if lang_before is not None else None

    pkg_name = "elemental_init_test"
    # Clean any stale copy
    for key in list(sys.modules):
        if key == pkg_name or key.startswith(pkg_name + "."):
            del sys.modules[key]

    qt = sys.modules["aqt.qt"]
    src = (helpers.ADDON_DIR / "__init__.py").read_text(encoding="utf-8")
    added_qt_attrs = []
    for name in set(re.findall(r"\b(Q[A-Z][A-Za-z0-9]*|Qt)\b", src)):
        if not hasattr(qt, name):
            setattr(qt, name, helpers._DummyBase)
            added_qt_attrs.append(name)

    # Wire real class types for isinstance checks
    db_mod = sys.modules["aqt.deckbrowser"]
    ov_mod = sys.modules["aqt.overview"]
    rv_mod = sys.modules["aqt.reviewer"]
    tb_mod = sys.modules["aqt.toolbar"]
    colors_mod = types.ModuleType("aqt.colors")
    colors_mod.CANVAS = {"dark": "#2c2c2c", "light": "#f5f5f5"}
    sys.modules["aqt.colors"] = colors_mod
    aqt.colors = colors_mod

    db_mod.DeckBrowser = _StubDeckBrowser
    db_mod.DeckBrowserBottomBar = _StubDeckBrowserBottomBar
    db_mod.DeckCollapseScope = _StubDeckCollapseScope
    db_mod.RenderDeckNodeContext = _StubRenderDeckNodeContext
    db_mod.set_deck_collapsed = lambda **kw: _FakeOp()
    ov_mod.Overview = _StubOverview
    ov_mod.OverviewBottomBar = _StubOverviewBottomBar
    rv_mod.Reviewer = _StubReviewer
    rv_mod.ReviewerBottomBar = _StubReviewerBottomBar
    tb_mod.TopToolbar = _StubTopToolbar

    col = helpers.make_fake_col(tmp_path)
    mw = helpers.make_fake_mw(col=col)
    mw.web = _make_web()
    mw.bottomWeb = _make_web()
    mw.toolbar.web = _make_web()
    mw.deckBrowser.web = _make_web()
    mw.overview.web = _make_web()
    mw.addonManager.addonFromModule = lambda name: name.split(".")[0]
    mw.addonManager.setConfigUpdatedAction = lambda *a, **kw: None
    mw.addonManager.setConfigAction = lambda *a, **kw: None
    mw.addonManager.getConfig = lambda name, default=None: {}
    mw.addonManager.writeConfig = lambda name, data: None
    mw.progress.timer = lambda *a, **kw: None
    aqt.mw = mw

    spec = importlib.util.spec_from_file_location(
        pkg_name,
        helpers.ADDON_DIR / "__init__.py",
        submodule_search_locations=[str(helpers.ADDON_DIR)],
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[pkg_name] = mod
    try:
        spec.loader.exec_module(mod)
        # Ensure no test accidentally reads/writes real addon/user_files or addon/meta.json
        monkeypatch.setattr(mod.config_file, "read", lambda name: {}, raising=False)
        monkeypatch.setattr(mod, "write_config", lambda cfg, clear_caches=True: None, raising=False)
        yield mod, mw, col
    finally:
        col.close()
        for key in list(sys.modules):
            if key == pkg_name or key.startswith(pkg_name + "."):
                del sys.modules[key]
        for attr in added_qt_attrs:
            if hasattr(qt, attr):
                delattr(qt, attr)
        # Restore modules that were replaced or added
        for key in list(sys.modules):
            if key not in saved_modules:
                del sys.modules[key]
        sys.modules.update(saved_modules)
        # Restore hooks exactly
        for name, hook in helpers._FAKE_HOOKS.items():
            hook._callbacks[:] = saved_hooks.get(name, [])
        aqt.mw = saved_mw
        if lang_before is not None and saved_lang_code is not None:
            lang_before.code = saved_lang_code


def _wc(head="", body=""):
    return types.SimpleNamespace(head=head, body=body)


# ---------------------------------------------------------------------------
# _calm_bars
# ---------------------------------------------------------------------------


def test_calm_bars_deck_browser_and_overview_and_fallback(addon_env, monkeypatch):
    mod, mw, _ = addon_env
    cfg = {"home_layout": "aether", "modern_deck_theme": True, "home_greeting": True, "base_color": "#224466"}
    monkeypatch.setattr(mod, "get_config", lambda: cfg)

    wc_db = _wc(body='<style>#studiedToday { display: none !important; }</style><table></table><div id="heatmap-root"><style>.x{}</style></div>')
    mod._calm_bars(wc_db, _StubDeckBrowser())
    assert "hm-heatmap-head" in wc_db.head
    assert 'id="hm-calm-early"' in wc_db.head
    assert "center > h3:first-child" not in wc_db.head
    assert wc_db.body.startswith("<script>(function(){var b=document.body;if(!b)return;")

    wc_ov = _wc(body="<h3>Deck</h3>")
    mod._calm_bars(wc_ov, _StubOverview())
    assert 'id="hm-calm-early"' in wc_ov.head
    assert "center > h3:first-child" in wc_ov.head
    assert '"calm-nogreet"' in wc_ov.body

    # _calm_fallback skips early injection and clears the screen entry
    mod._calm_fallback.add("deckBrowser")
    wc_fb = _wc(body="<p>classic</p>")
    mod._calm_bars(wc_fb, _StubDeckBrowser())
    assert wc_fb.head == ""
    assert wc_fb.body == "<p>classic</p>"
    assert "deckBrowser" not in mod._calm_fallback


def test_calm_bars_classic_and_disabled_modern_untouched(addon_env, monkeypatch):
    mod, _, _ = addon_env
    for cfg in (
        {"home_layout": "classic", "modern_deck_theme": True},
        {"home_layout": "aether", "modern_deck_theme": False},
    ):
        monkeypatch.setattr(mod, "get_config", lambda c=cfg: c)
        wc = _wc(body="<table></table>")
        mod._calm_bars(wc, _StubDeckBrowser())
        assert wc.head == ""
        assert wc.body == "<table></table>"


def test_calm_bars_top_toolbar_and_reviewer_bottom_bar(addon_env, monkeypatch):
    mod, mw, _ = addon_env
    cfg = {"home_layout": "aether", "modern_deck_theme": True, "home_greeting": True}
    monkeypatch.setattr(mod, "get_config", lambda: cfg)
    monkeypatch.setattr(mod.calm_home, "toolbar_blur", lambda c=None, state=None: False)
    mw.state = "review"
    mod._rv_base = "rgb(12, 34, 56)"

    wc_tb = _wc(
        body='<div class="left-tray"><span>L</span></div>'
        '<div class="toolbar"><a id="decks">Decks</a><a title="Ext">X</a></div>'
        '<div class="right-tray"></div>'
    )
    mod._calm_bars(wc_tb, _StubTopToolbar())
    assert mod._bar_has_others is True
    assert len(mod._bar_extras) == 1
    assert mod.calm_home.TOOLBAR_CSS in wc_tb.head
    assert "classList.toggle('hm-noblur',true)" in wc_tb.body

    wc_rb = _wc()
    mod._calm_bars(wc_rb, _StubReviewerBottomBar())
    assert mod.calm_home.REVIEW_BOTTOM_CSS in wc_rb.head
    assert "rgb(12, 34, 56)" in wc_rb.head


# ---------------------------------------------------------------------------
# _home_dark_page / _home_dark_congrats
# ---------------------------------------------------------------------------


def test_home_dark_page_and_congrats(addon_env, monkeypatch):
    mod, mw, _ = addon_env
    theme_mod = sys.modules["aqt.theme"]
    monkeypatch.setattr(theme_mod.theme_manager, "night_mode", False, raising=False)
    monkeypatch.setattr(mod, "_home_always_dark", lambda: True)

    wc_db = _wc(body="<div>decks</div>")
    mod._home_dark_page(wc_db, _StubDeckBrowser())
    assert "night-mode" in wc_db.head
    assert "nightMode" in wc_db.body
    assert mw.web._hm_forced is True

    wc_rv = _wc(body="<div>card</div>")
    mod._home_dark_page(wc_rv, _StubReviewer())
    assert "night-mode" not in wc_rv.head
    assert "nightMode" not in wc_rv.body
    assert mw.web._hm_forced is False

    # Congrats page skips webview_will_set_content and gets _home_dark_congrats
    mw.state = "overview"
    mw.web._hm_forced = False
    mw.web.js_calls.clear()
    mod._home_dark_congrats(mw.web)
    assert mw.web._hm_forced is True
    assert any("nightMode" in js for js in mw.web.js_calls)


# ---------------------------------------------------------------------------
# _calm_handle_collapse / _calm_expand_rows_html / on_msg("collapse:<did>")
# ---------------------------------------------------------------------------


def test_collapse_gating_and_invalid_did(addon_env, monkeypatch):
    mod, mw, _ = addon_env
    cfg = {"home_layout": "aether", "modern_deck_theme": True}
    monkeypatch.setattr(mod, "get_config", lambda: cfg)
    monkeypatch.setattr(mod.touch, "phone", lambda: False)
    mw.state = "deckBrowser"

    # Invalid did returns unhandled
    assert mod.on_msg("SENTINEL", "collapse:not-an-int", None) == "SENTINEL"

    # node is None -> False without mutating state
    mw.deckBrowser._render_data = types.SimpleNamespace(tree=types.SimpleNamespace(children=[]), current_deck_id=1)
    mw.col.decks.find_deck_in_tree = lambda tree, did: None
    assert mod._calm_handle_collapse(999, cfg) is False
    assert mod.on_msg("SENTINEL", "collapse:999", None) == "SENTINEL"

    # Phone mode -> skipped
    monkeypatch.setattr(mod.touch, "phone", lambda: True)
    assert mod.on_msg("SENTINEL", "collapse:1", None) == "SENTINEL"


def test_collapse_rapid_double_toggle_and_failure_revert(addon_env, monkeypatch):
    mod, mw, _ = addon_env
    cfg = {"home_layout": "aether", "modern_deck_theme": True}
    node = types.SimpleNamespace(deck_id=10, name="Parent", collapsed=False, new_count=1, learn_count=0, review_count=0, children=[
        types.SimpleNamespace(deck_id=11, name="Child", collapsed=False, new_count=0, learn_count=0, review_count=0, children=[])
    ])
    tree = types.SimpleNamespace(deck_id=0, name="", collapsed=False, children=[node])
    mw.state = "deckBrowser"
    mw.deckBrowser._render_data = types.SimpleNamespace(tree=tree, current_deck_id=1)
    refreshes = []
    mw.deckBrowser.refresh = lambda: refreshes.append(True)
    mw.col.decks.find_deck_in_tree = lambda t, did: node if did == 10 else None

    ops = []

    def _fake_set_collapsed(**kw):
        op = _FakeOp()
        ops.append(op)
        return op

    monkeypatch.setattr(sys.modules["aqt.deckbrowser"], "set_deck_collapsed", _fake_set_collapsed)

    # First toggle: collapse -> collapsed=True, _last_rows updated
    assert mod._calm_handle_collapse(10, cfg) is True
    assert node.collapsed is True
    assert mod._last_rows == ["10"]

    # Second toggle: expand -> collapsed=False, _last_rows includes child 11
    assert mod._calm_handle_collapse(10, cfg) is True
    assert node.collapsed is False
    assert mod._last_rows == ["10", "11"]

    # Stale failure from FIRST op is dropped by _collapse_gen guard
    ops[0].failure_cb(RuntimeError("stale"))
    assert node.collapsed is False
    assert refreshes == []

    # Current failure from SECOND op reverts node.collapsed, _last_rows, and refreshes
    ops[1].failure_cb(RuntimeError("boom"))
    assert node.collapsed is True
    assert mod._last_rows == ["10"]
    assert len(refreshes) == 1


def test_calm_expand_rows_html_lazy_time_left_and_refresh_fallback(addon_env, monkeypatch):
    mod, mw, _ = addon_env
    cfg = {"home_layout": "aether", "modern_deck_theme": True, "time_deck_column": True, "show_deck_ratio": True}
    child = types.SimpleNamespace(deck_id=22, name="Child", collapsed=False, children=[])
    node = types.SimpleNamespace(deck_id=20, name="Parent", collapsed=True, children=[child])
    raw_row = (
        "<tr class='deck' id='22'><td class=decktd><a class=deck>Child</a></td>"
        "<td align=end><span class=new-count>1</span></td>"
        "<td align=end><span class=zero-count>0</span></td>"
        "<td align=end><span class=zero-count>0</span></td>"
        "<td align=center class=opts></td></tr>"
    )
    mw.deckBrowser._render_data = types.SimpleNamespace(tree=node, current_deck_id=1)
    mw.deckBrowser._render_deck_node = lambda c, ctx: raw_row
    mw.col.decks.find_deck_in_tree = lambda t, did: node if did == 20 else None
    mw.state = "deckBrowser"
    refreshes = []
    mw.deckBrowser.refresh = lambda: refreshes.append(True)

    payload = {
        "beside": {},
        "inline": {},
        "raw": {22: ([1], [2])},
        "factor": 1.0,
        "p": 0.9,
        "left": 1,
        "table": {},
    }
    monkeypatch.setattr(mod.time_left, "_db_cache", ("k", payload), raising=False)
    monkeypatch.setattr(mod.time_left.estimator, "summarize", lambda r, f: r, raising=False)
    monkeypatch.setattr(mod.time_left.estimator, "corrected", lambda s, p, l, t: s, raising=False)
    monkeypatch.setattr(mod.time_left, "_time_inline", lambda a, b: "<span class='rt-inline'>2m</span>", raising=False)
    monkeypatch.setattr(mod.time_left, "_time_beside", lambda a, b: "<span class='calm-t'>2m</span>", raising=False)

    out = mod._calm_expand_rows_html(mw.deckBrowser, node, cfg)
    assert "<span class='calm-t'>2m</span>" in out
    assert "<span class='rt-inline'>2m</span>" in out
    assert 22 in payload["beside"] and 22 in payload["inline"]

    # If hmDeckInsert returns False, _calm_handle_collapse falls back to deckBrowser.refresh()
    assert mod._calm_handle_collapse(20, cfg) is True
    assert len(mw.web._eval_cb_calls) == 1
    _js1, cb1 = mw.web._eval_cb_calls[0]
    cb1(False)  # hmDeckToggle returned false -> triggers _calm_expand_rows_html + hmDeckInsert
    assert len(mw.web._eval_cb_calls) == 2
    _js2, cb2 = mw.web._eval_cb_calls[1]
    cb2(False)  # hmDeckInsert returned false -> triggers refresh()
    assert len(refreshes) == 1


# ---------------------------------------------------------------------------
# _main_heatmap_args
# ---------------------------------------------------------------------------


def test_main_heatmap_args_calls_all_names_and_ids_once(addon_env):
    mod, mw, _ = addon_env
    calls = 0

    def _all_names_and_ids():
        nonlocal calls
        calls += 1
        return [
            types.SimpleNamespace(id=1, name="Bio"),
            {"id": 2, "name": "Bio::Cell"},
            types.SimpleNamespace(id=3, name="Chem"),
            {"id": 4, "name": "Bio::Genetics::RNA"},
        ]

    mw.col.decks.all_names_and_ids = _all_names_and_ids
    cfg = {
        "heatmap_deck_filter_enabled": True,
        "heatmap_filtered_decks": [1],
        "retention_deck_scope_enabled": True,
        "retention_scope_decks": [1, 3],
    }
    args = mod._main_heatmap_args(cfg)
    assert calls == 1
    assert args["deck_ids"] == [1]
    assert args["retention_deck_ids"] == [1, 2, 3, 4]


# ---------------------------------------------------------------------------
# _on_refresh_timer
# ---------------------------------------------------------------------------


def test_on_refresh_timer_syncs_head_style_and_removes_inline(addon_env, monkeypatch):
    mod, mw, _ = addon_env
    mw.state = "deckBrowser"
    mod._drawn_key = "old"
    monkeypatch.setattr(mod, "_refresh_key", lambda: "new")
    monkeypatch.setattr(mod, "get_config", lambda: {})
    monkeypatch.setattr(
        mod,
        "get_html_body_content",
        lambda **kw: '<div id="heatmap-root"><style>.a{}</style></div>',
    )
    mw.deckBrowser.web.js_calls.clear()
    mod._on_refresh_timer()
    assert mod._drawn_key == "new"
    assert len(mw.deckBrowser.web.js_calls) == 1
    js = mw.deckBrowser.web.js_calls[0]
    assert "hm-heatmap-head" in js
    assert "ns.remove()" in js


# ---------------------------------------------------------------------------
# _quiet_refresh
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("reason", ["rows_changed", "page_key_changed", "to_zero", "from_zero"])
def test_quiet_refresh_fallbacks_to_full(addon_env, monkeypatch, reason):
    mod, mw, col = addon_env
    mw.state = "deckBrowser"
    mod._page_key = "pk1"
    mod._PLACEHOLDER.clear()
    mod._WARMING.clear()
    mod._last_rows = ["1"]
    mod._last_counts = {"1": [0, 0, 0]} if reason == "from_zero" else {"1": [1, 0, 0]}
    monkeypatch.setattr(mod, "_refresh_key", lambda: "pk2" if reason == "page_key_changed" else "pk1")
    monkeypatch.setattr(mod, "get_config", lambda: {})

    child = types.SimpleNamespace(
        deck_id=2 if reason == "rows_changed" else 1,
        name="D",
        collapsed=False,
        new_count=0 if reason == "to_zero" else 1,
        learn_count=0,
        review_count=0,
        children=[],
    )
    tree = types.SimpleNamespace(deck_id=0, name="", collapsed=False, children=[child])
    col.sched.deck_due_tree = lambda: tree

    full_calls = []
    mod._quiet_refresh(lambda: full_calls.append(True))
    assert full_calls == [True]


# ---------------------------------------------------------------------------
# _start_calm_ov_estimate
# ---------------------------------------------------------------------------


def test_start_calm_ov_estimate_guards_and_fallback(addon_env, monkeypatch):
    mod, mw, col = addon_env
    mw.state = "overview"
    col.decks._current_id = 1
    mod._CALM_OV_EST_CACHE.clear()
    mod._CALM_OV_GEN = 5

    captured = []
    mw.taskman.run_in_background = lambda work, done, **kw: captured.append((work, done))

    # Fallback path when estimate_run returns None
    monkeypatch.setattr(mod.time_left, "estimate_run", lambda prep, raise_errors=True: None)
    monkeypatch.setattr(mod, "_calm_ov_fallback_secs", lambda left, cutoff, path=None: 123.0)
    assert mod._start_calm_ov_estimate(5, "k1", col.path, 1, 10, 1_700_000_000, {}, False, False, False) is True
    work, done = captured.pop()
    assert work() == 123.0

    # Stale generation ignored
    mod._CALM_OV_GEN = 6
    done(_FakeFuture(123.0))
    assert "k1" not in mod._CALM_OV_EST_CACHE

    # Transient error with had_cached=True does NOT poison cache
    assert mod._start_calm_ov_estimate(6, "k2", col.path, 1, 10, 1_700_000_000, {}, False, False, True) is True
    _w2, done2 = captured.pop()
    done2(_FakeFuture(exc=RuntimeError("transient")))
    assert "k2" not in mod._CALM_OV_EST_CACHE

    # Valid completion caches and injects finish text
    mw.web.js_calls.clear()
    assert mod._start_calm_ov_estimate(6, "k3", col.path, 1, 10, 1_700_000_000, {}, False, False, False) is True
    _w3, done3 = captured.pop()
    done3(_FakeFuture(120.0))
    assert mod._CALM_OV_EST_CACHE["k3"][1] == 120.0
    assert any("hm-ov-fin" in js for js in mw.web.js_calls)

    # Wrong collection identity ignored
    assert mod._start_calm_ov_estimate(6, "k4", col.path, 1, 10, 1_700_000_000, {}, False, False, False) is True
    _w4, done4 = captured.pop()
    mw.col = types.SimpleNamespace(path=col.path, decks=col.decks)
    done4(_FakeFuture(90.0))
    assert "k4" not in mod._CALM_OV_EST_CACHE

    # Wrong current deck id does not inject
    mw.col = col
    col.decks._current_id = 999
    mw.web.js_calls.clear()
    assert mod._start_calm_ov_estimate(6, "k5", col.path, 1, 10, 1_700_000_000, {}, False, False, False) is True
    _w5, done5 = captured.pop()
    done5(_FakeFuture(90.0))
    assert mw.web.js_calls == []


# ---------------------------------------------------------------------------
# config_file.hold preserves _seen across unchanged stamps
# ---------------------------------------------------------------------------


def test_config_file_hold_preserves_seen_and_reloads_on_change(addon_env, monkeypatch, tmp_path):
    mod, mw, _ = addon_env
    cf = mod.config_file
    # Restore real read function (addon_env patches it to return {})
    import importlib
    cf = importlib.reload(cf)

    addon_dir = tmp_path / "pkg"
    addon_dir.mkdir()
    meta_f = addon_dir / "meta.json"
    cfg_f = addon_dir / "config.json"
    meta_f.write_text("{}", encoding="utf-8")
    cfg_f.write_text('{"v": 1}', encoding="utf-8")

    monkeypatch.setattr(mw.addonManager, "addonsFolder", lambda name="": str(tmp_path))
    reads = []
    current_val = {"v": 1}

    def _get_config(name, default=None):
        reads.append(name)
        return dict(current_val)

    monkeypatch.setattr(mw.addonManager, "getConfig", _get_config)
    cf.forget()

    # First hold reads once; second read inside hold skips disk completely
    cf.hold(True)
    assert cf.read("pkg") == {"v": 1}
    assert cf.read("pkg") == {"v": 1}
    cf.hold(False)
    assert len(reads) == 1

    # Second hold with unchanged file stamp reuses _seen without calling getConfig
    cf.hold(True)
    assert cf.read("pkg") == {"v": 1}
    cf.hold(False)
    assert len(reads) == 1

    # Mutate file mtime/size -> next hold detects changed stamp and reloads
    current_val = {"v": 2}
    cfg_f.write_text('{"v": 22}', encoding="utf-8")
    cf.hold(True)
    assert cf.read("pkg") == {"v": 2}
    cf.hold(False)
    assert len(reads) == 2

    # forget() forces reload even with unchanged stamp
    current_val = {"v": 3}
    cf.forget()
    assert cf.read("pkg") == {"v": 3}
    assert len(reads) == 3


# ---------------------------------------------------------------------------
# _DECK_STATS_CACHE parity, invalidation, and need_deck_stats
# ---------------------------------------------------------------------------


def test_deck_stats_cache_parity_invalidation_and_intraday_learn(addon_env, monkeypatch):
    mod, mw, col = addon_env
    # Build parent/child/filtered decks and cards covering n, l (intraday & day-learn), d, done
    now_s = 1_700_000_000
    today_int = 100
    day_cutoff = now_s + 3600
    monkeypatch.setattr(mod.time, "time", lambda: float(now_s))
    col.conf = {"rollover": 4}
    col.sched.today = today_int
    col.sched.day_cutoff = day_cutoff
    col.db.execute("UPDATE col SET mod = 10")
    col.db.execute("INSERT INTO cards (id, nid, did, queue, type, due) VALUES (101, 1, 2, 0, 0, 0)")          # new in child
    col.db.execute("INSERT INTO cards (id, nid, did, queue, type, due) VALUES (102, 2, 2, 1, 1, ?)", (now_s - 10,))  # learn due now
    col.db.execute("INSERT INTO cards (id, nid, did, queue, type, due) VALUES (103, 3, 2, 1, 1, ?)", (now_s + 600,)) # learn due later today
    col.db.execute("INSERT INTO cards (id, nid, did, queue, type, due) VALUES (104, 4, 2, 2, 2, ?)", (today_int,))   # due review
    col.db.execute("INSERT INTO cards (id, nid, did, queue, type, due) VALUES (105, 5, 2, 2, 2, ?)", (today_int + 1,)) # done today
    col.db.execute("INSERT INTO cards (id, nid, did, queue, type, due) VALUES (106, 6, 3, 0, 0, 0)")          # filtered deck
    col.db.execute("INSERT INTO revlog (id, cid, usn, ease, ivl, lastIvl, factor, time, type) VALUES (?, 105, 0, 3, 2, 1, 2500, 3000, 1)", ((day_cutoff - 100) * 1000,))
    col.decks.all_names_and_ids = lambda: [
        types.SimpleNamespace(id=1, name="Parent"),
        types.SimpleNamespace(id=2, name="Parent::Child"),
        types.SimpleNamespace(id=3, name="Filtered"),
    ]

    mod._invalidate_deck_stats()
    eng = mod.FastEngine(cache_only=True)
    # need_deck_stats=False returns empty dict without computing
    assert eng.get_data(need_deck_stats=False)[17] == {}

    # First call computes & caches
    res1 = eng._compute_deck_stats(today_int, day_cutoff, now_s)
    assert res1["2"] == {"n": 1, "l": 1, "d": 1, "done": 1}
    assert res1["1"] == {"n": 1, "l": 1, "d": 1, "done": 1}  # rolled up from child
    assert res1["3"] == {"n": 1, "l": 0, "d": 0, "done": 0}
    assert mod._DECK_STATS_CACHE is not None
    assert mod._DECK_STATS_CACHE[1] == now_s + 600

    # Cache hit before intraday learn card becomes due
    orig_all = col.db.all
    queries = []
    monkeypatch.setattr(col.db, "all", lambda sql, *a: (queries.append(sql) or orig_all(sql, *a)))
    res_hit = eng._compute_deck_stats(today_int, day_cutoff, now_s + 599)
    assert res_hit is res1
    assert queries == []

    # Cache auto-expires the exact second now_int >= next_learn_due
    res_exp = eng._compute_deck_stats(today_int, day_cutoff, now_s + 600)
    assert res_exp["2"]["l"] == 2
    assert res_exp["1"]["l"] == 2
    assert len(queries) > 0

    # Invalidation on operation_did_execute, sync_did_finish, profile_will_close, write_config
    for trigger in (
        lambda: mod._on_deck_count_op(types.SimpleNamespace(card=True), None),
        lambda: mod._invalidate_render_caches(),
    ):
        mod._DECK_STATS_CACHE = ("x", None, {})
        trigger()
        assert mod._DECK_STATS_CACHE is None


# ---------------------------------------------------------------------------
# _note_journal_today fast-path
# ---------------------------------------------------------------------------


def test_note_journal_today_fast_paths(addon_env, monkeypatch):
    mod, mw, col = addon_env
    col.db.execute("UPDATE col SET mod = 42")
    today_int = 100
    day_cutoff = 1_700_000_000
    col.conf = {"rollover": 4}
    col.sched.today = today_int
    col.sched.day_cutoff = day_cutoff
    col.sched.counts = lambda: [5, 0, 10]
    ds = mod.datetime.datetime.fromtimestamp(day_cutoff - 86400).date().isoformat()

    tree_calls = []
    fake_tree = types.SimpleNamespace(deck_id=0, new_count=5, review_count=10, children=[])
    col.sched.deck_due_tree = lambda: (tree_calls.append(1) or fake_tree)
    note_calls = []
    monkeypatch.setattr(mod.journal, "note_today", lambda cfg, tree, today, wc: note_calls.append(1))
    mod._invalidate_journal_today()

    # 1. Both already recorded today -> returns without calling deck_due_tree or note_today
    monkeypatch.setattr(mod, "get_config", lambda: {"journal_deck": 0, "journal_days": {"0": {ds: ["new", "reviews"]}}})
    mod._note_journal_today(None)
    assert tree_calls == [] and note_calls == []

    # 2. Non-filtered current deck with new > 0 and rev > 0 -> skips deck_due_tree
    col.decks.current = lambda: {"id": 1, "name": "Main", "dyn": 0}
    monkeypatch.setattr(mod, "get_config", lambda: {"journal_deck": 0, "journal_days": {}})
    mod._invalidate_journal_today()
    mod._note_journal_today(None)
    assert tree_calls == [] and note_calls == []

    # 3. Filtered deck must NOT trust sched.counts() -> calls deck_due_tree
    col.decks.current = lambda: {"id": 2, "name": "Filt", "dyn": 1}
    mod._invalidate_journal_today()
    mod._note_journal_today(None)
    assert len(tree_calls) == 1 and len(note_calls) == 1

    # 4. Repeat call with same col.mod & rev_max hits _JOURNAL_TODAY_CACHE
    mod._note_journal_today(None)
    assert len(tree_calls) == 1 and len(note_calls) == 1

    # 5. New=0 triggers deck_due_tree after cache invalidation
    col.decks.current = lambda: {"id": 1, "name": "Main", "dyn": 0}
    col.sched.counts = lambda: [0, 0, 10]
    mod._invalidate_journal_today()
    mod._note_journal_today(None)
    assert len(tree_calls) == 2 and len(note_calls) == 2


def test_caches_bypassed_without_operation_did_execute(addon_env, monkeypatch):
    mod, mw, col = addon_env
    col.db.execute("UPDATE col SET mod = 77")
    col.conf = {"rollover": 4}
    col.sched.today = 100
    col.sched.day_cutoff = 1_700_000_000
    col.decks.current = lambda: {"id": 2, "name": "Filt", "dyn": 1}
    monkeypatch.setattr(mod, "get_config", lambda: {"journal_deck": 0, "journal_days": {}})

    tree_calls = []
    col.sched.deck_due_tree = lambda: (tree_calls.append(1) or types.SimpleNamespace(children=[]))
    monkeypatch.setattr(mod.journal, "note_today", lambda cfg, tree, today, wc: None)

    monkeypatch.setattr(mod, "gui_hooks", types.SimpleNamespace())
    mod._invalidate_deck_stats()
    mod._invalidate_journal_today()

    eng = mod.FastEngine()
    eng._compute_deck_stats(100, 1_700_000_000, 1_699_999_000)
    assert mod._DECK_STATS_CACHE is None

    mod._note_journal_today(None)
    mod._note_journal_today(None)
    assert mod._JOURNAL_TODAY_CACHE is None
    assert len(tree_calls) == 2


# ---------------------------------------------------------------------------
# Payload contracts: Overview vs DeckBrowser, compact cells, _calm_toolbar_state
# ---------------------------------------------------------------------------


def test_heatmap_payload_contracts_overview_vs_deck_browser(addon_env, monkeypatch):
    mod, mw, col = addon_env
    cfg = {
        **mod.DEFAULT_CONFIG,
        "home_layout": "aether",
        "modern_deck_theme": True,
        "show_deck_ratio": True,
        "enable_glass": False,
        "base_color": "#8e44ad",
        "empty_color": "#ebedf0",
        "today_color": "#2ecc71",
    }
    monkeypatch.setattr(mod, "get_config", lambda: cfg)
    col.conf = {"rollover": 4}
    monkeypatch.setattr(mod.FastEngine, "get_data", lambda self, deck_ids=None, retention_deck_ids=None, need_deck_stats=True: (
        {"2026-12-01": 10}, {}, {}, {}, {}, {}, 0, 0.0, 0.0, 0, 0, 0, 0, 0, 0, "2026-12-30",
        mod.date(2026, 1, 1),
        {"1": {"n": 2, "l": 0, "d": 3, "done": 0}, "2": {"n": 0, "l": 0, "d": 0, "done": 0}} if need_deck_stats else {},
        "year",
    ))

    # Overview omits deck_css, applyDeckGlass, and fullDeckStats entries
    ov_html = mod.get_html_body_content(deck_ids=[1], is_overview=True, cache_only=True)
    assert ".glass-deck-container tr.deck:hover > td {" not in ov_html
    assert ".ring-seg {" not in ov_html
    assert ".overview-glass-container td:first-child {" in ov_html
    assert "function applyDeckGlass()" not in ov_html
    assert "const fullDeckStats = {};" in ov_html
    assert 'onclick="hmDay(' not in ov_html
    assert "scrollBox.onclick = function(e)" in ov_html
    # Empty cells have no inline style or data-bgs; active day cell has data-bgs
    assert 'data-day="2026-12-02"></div>' in ov_html
    assert 'data-day="2026-12-01" data-bgs=' in ov_html
    # _rgba_css compacts alpha 1.0 hex and trims trailing zero on 0.40
    assert mod._rgba_css("#8e44ad", "1.00") == "#8e44ad"
    assert mod._rgba_css("#ebedf0", "0.40") == "rgba(235,237,240,0.4)"

    # DeckBrowser emits compact non-zero fullDeckStats and deck_css + applyDeckGlass
    db_html = mod.get_html_body_content(deck_ids=None, is_overview=False, cache_only=True)
    assert ".glass-deck-container tr.deck:hover > td {" in db_html
    assert ".ring-seg {" in db_html
    assert ".overview-glass-container td:first-child {" not in db_html
    assert "function applyDeckGlass()" in db_html
    assert 'const fullDeckStats = {"1":{"n":2,"d":3}};' in db_html

    # _calm_bars strips duplicate Aether styles on overview
    ov_body = mod.calm_home.layer(cfg) + mod.calm_home.overview_html(cfg, "A::B", 5, (1, 0, 2), 1, 60, False) + ov_html
    wc_ov = _wc(body=ov_body)
    mod._calm_bars(wc_ov, _StubOverview())
    assert f"<style>{mod.calm_home.CSS}</style>" not in wc_ov.body
    assert mod.calm_home.OV_CSS not in wc_ov.body
    assert mod.calm_home._PHONE_STYLE not in wc_ov.body


def test_calm_toolbar_state_uses_single_eval_with_callback_during_transition(addon_env, monkeypatch):
    mod, mw, _ = addon_env
    cfg = {"home_layout": "aether", "modern_deck_theme": True, "home_greeting": True}
    monkeypatch.setattr(mod, "get_config", lambda: cfg)
    monkeypatch.setattr(mod.transitions, "active", lambda: True)
    monkeypatch.setattr(mod.transitions, "hold", lambda name: 99)
    released = []
    monkeypatch.setattr(mod.transitions, "release", lambda name, tok: released.append((name, tok)))

    heights = []
    mw.toolbar.web._onHeight = lambda h: heights.append(h)
    mw.toolbar.web.js_calls.clear()
    mw.toolbar.web._eval_cb_calls.clear()

    mod._calm_toolbar_state("overview", "deckBrowser")
    assert len(mw.toolbar.web.js_calls) == 1
    assert len(mw.toolbar.web._eval_cb_calls) == 1
    js, cb = mw.toolbar.web._eval_cb_calls[0]
    assert 'min-height' in js and 'offsetHeight' in js
    cb(42)
    assert heights == [42]
    assert released == [("toolbar", 99)]

