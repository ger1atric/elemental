"""Tests for addon/calm_home.py (Aether home layout, pre-wrap, CSS hoisting, bars)."""

from __future__ import annotations

import json
import math
import re
import types

import pytest

from tests.helpers import load_addon_module


@pytest.fixture()
def ch():
    return load_addon_module("calm_home")


# ---------------------------------------------------------------------------
# enabled / opts / _safe_json
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cfg", "expected"),
    [
        ({}, False),
        ({"home_layout": "classic", "modern_deck_theme": True}, False),
        ({"home_layout": "aether", "modern_deck_theme": True}, True),
        ({"home_layout": "calm", "modern_deck_theme": True}, True),
        ({"home_layout": "aether"}, True),  # modern_deck_theme defaults to True
        ({"home_layout": "aether", "modern_deck_theme": False}, False),
        ({"home_layout": "calm", "modern_deck_theme": False}, False),
    ],
)
def test_enabled(ch, cfg, expected):
    assert ch.enabled(cfg) is expected


def test_opts_flags(ch):
    cfg = {"home_greeting": True, "show_deck_ratio": False, "show_graph": True}
    assert ch.opts(cfg, greet=True) == {
        "greet": True,
        "rings": False,
        "notes": True,
        "trend": True,
    }
    assert ch.opts(cfg, greet=False) == {
        "greet": False,
        "rings": False,
        "notes": True,
        "trend": True,
    }


def test_safe_json_escapes_closing_tags_and_preserves_unicode(ch):
    raw = {
        "script": "</script><script>alert(1)</script>",
        "style": "</style><style>body{display:none}</style>",
        "unicode": "日本語 · café — ✓",
        "empty": "",
        "none": None,
        "list": [],
        "dict": {},
    }
    out = ch._safe_json(raw)
    assert "</script>" not in out
    assert "</style>" not in out
    assert "<\\/" in out
    assert json.loads(out) == raw


# ---------------------------------------------------------------------------
# early_css / PHONE_CSS import-time behavior
# ---------------------------------------------------------------------------


def test_early_css_parity_and_overview_scoping(ch):
    db_css = ch.early_css(overview=False)
    ov_css = ch.early_css(overview=True)

    assert db_css == f'<style id="hm-calm-early">{ch.CSS}{ch.OV_CARD_CSS}{ch.PHONE_CSS}</style>'
    assert ov_css == f'<style id="hm-calm-early">{ch.CSS}{ch.OV_CARD_CSS}{ch._OV_EXTRA_CSS}{ch.PHONE_CSS}</style>'

    assert "html body.calm center > h3:first-child" not in db_css
    assert "html body.calm center > h3:first-child" in ov_css

    # Exactly one closing </style> tag at the end (no unescaped inner </style>)
    assert db_css.count("</style>") == 1 and db_css.endswith("</style>")
    assert ov_css.count("</style>") == 1 and ov_css.endswith("</style>")


def test_phone_css_language_header_visibility():
    lang_mod = load_addon_module("lang")
    prev = lang_mod.code
    marker = "html body.calm .glass-deck-container th:not(:first-child) { visibility: hidden !important; }"
    try:
        lang_mod.code = "en"
        ch_en = load_addon_module("calm_home", reload=True)
        assert marker not in ch_en.PHONE_CSS

        lang_mod.code = "de"
        ch_de = load_addon_module("calm_home", reload=True)
        assert marker in ch_de.PHONE_CSS
    finally:
        lang_mod.code = prev or "en"
        load_addon_module("calm_home", reload=True)


# ---------------------------------------------------------------------------
# early_body_js
# ---------------------------------------------------------------------------


def test_early_body_js_guards_and_classes(ch):
    js = ch.early_body_js(
        {"home_greeting": True, "show_deck_ratio": False, "show_graph": False, "base_color": "#123456"},
        greet=True,
    )
    assert "if(!b)return;" in js
    assert 'b.classList.add("calm","calm-norings","calm-notrend")' in js
    assert "b.style.setProperty('--acc',\"#123456\")" in js

    js_no_greet = ch.early_body_js(
        {"home_greeting": True, "show_deck_ratio": True, "show_graph": True, "base_color": "#abc"},
        greet=False,
    )
    assert 'b.classList.add("calm","calm-nogreet")' in js_no_greet


@pytest.mark.parametrize("base_color", [None, "", 123, ["red"]])
def test_early_body_js_ignores_empty_or_non_string_base_color(ch, base_color):
    js = ch.early_body_js({"home_greeting": True, "show_deck_ratio": True, "show_graph": True, "base_color": base_color})
    assert "setProperty('--acc'" not in js


def test_early_body_js_missing_base_color_uses_default(ch):
    js = ch.early_body_js({"home_greeting": True, "show_deck_ratio": True, "show_graph": True})
    assert "b.style.setProperty('--acc',\"#8e44ad\")" in js


# ---------------------------------------------------------------------------
# style_deck_rows / _ring_svg / pre_wrap_deck_browser / hoist_heatmap_style
# ---------------------------------------------------------------------------


def test_style_deck_rows_counts_bury_collapse_quiet_and_rings(ch):
    rows = (
        '<tr class="deck" id="10">'
        '<td class="decktd"><a class="collapse" href="#">-</a><a class="deck">ASCII</a></td>'
        '<td align=end><span class=new-count>3</span></td>'
        '<td align="right"><span class="learn-count">0</span></td>'
        '<td align=\'end\'><span class="review-count">5</span><span class="bury-count">+2</span></td>'
        '<td class="opts"></td></tr>'
        '<tr class="deck" id="20">'
        '<td class="decktd"><a class="collapse open" href="#">\u2212</a><a class="deck">Unicode</a></td>'
        '<td align=end><span class=zero-count>0</span></td>'
        '<td align=end><span class=zero-count>0</span></td>'
        '<td align=end><span class=zero-count>0</span></td>'
        '<td class="opts"></td></tr>'
        '<tr class="deck" id="30">'
        '<td class="decktd"><a class=collapse href="#">&minus;</a><a class="deck">Entity</a></td>'
        '<td align=end><span class=zero-count>0</span></td>'
        '<td align=end><span class=zero-count>0</span></td>'
        '<td align=end><span class=zero-count>0</span></td>'
        '<td class="opts"></td></tr>'
    )
    full_stats = {"10": {"n": 3, "l": 0, "d": 5, "done": 2}, "20": {"n": 0, "l": 0, "d": 0, "done": 4}}
    out = ch.style_deck_rows(rows, cfg={"pill_new_color": "#111111"}, show_ratio=True, full_stats=full_stats)

    # Collapse glyphs marked .open without duplicating .open
    assert 'class="collapse open" href="#">-</a>' in out
    assert 'class="collapse open" href="#">\u2212</a>' in out
    assert "open open" not in out
    assert 'class="collapse open" href="#">&minus;</a>' in out

    # Quoted & unquoted count badges, bury-count preserved
    assert '<span class="stat-badge badge-new">3</span>' in out
    assert '<span class="stat-badge badge-dim">0</span>' in out
    assert '<span class="stat-badge badge-due">5</span><span class="bury-count">+2</span>' in out

    # calm-quiet added ONLY when all 3 counts are 0
    assert 'class="deck" id="10"' in out
    assert 'class="deck calm-quiet" id="20"' in out
    assert 'class="deck calm-quiet" id="30"' in out

    # Ring cells pre-rendered with data-hm-ring="1"
    assert out.count('class="heatmap-ring-cell" data-hm-ring="1"') == 3
    assert "#111111" in out
    assert "ring-checkmark" in out  # deck 20 has done=4, remaining=0

    # Empty cell when full_stats=None
    out_empty = ch.style_deck_rows(rows, show_ratio=True, full_stats=None)
    assert out_empty.count('<td class="heatmap-ring-cell"></td>') == 3
    assert "data-hm-ring=" not in out_empty


def test_ring_svg_handles_empty_and_cleared_stats(ch):
    assert ch._ring_svg(None, [0, 0, 0], "#111", "#222", "#333") == '<svg class="activity-ring-svg" viewBox="0 0 36 36"></svg>'
    svg = ch._ring_svg({"n": 5, "l": 2, "d": 3, "done": 4}, [0, 0, 0], "#111", "#222", "#333")
    assert "ring-checkmark" in svg
    assert "#111" not in svg  # cleared by known=[0, 0, 0]


def test_pre_wrap_deck_browser_wraps_and_drops_duplicate_style(ch):
    data = {"greet": "<b>Hi</b>", "phone": "", "head": "<div class='w'>Head</div>"}
    dup_style = f"<style>{ch.CSS}{ch.OV_CARD_CSS}{ch.PHONE_CSS}</style>"
    body = (
        '<table cellspacing="0">'
        '<tr><th>Deck</th><th class="optscol"></th></tr>'
        '<tr class="deck" id="1"><td class="decktd"><a class="collapse">-</a><a class="deck">Bio</a></td>'
        '<td align=end><span class=new-count>2</span></td>'
        '<td align=end><span class=zero-count>0</span></td>'
        '<td align=end><span class=review-count>4</span></td>'
        '<td class="opts"></td></tr></table>'
        '<script>const showRatio = true; const fullDeckStats = {"1":{"n":2,"l":0,"d":4,"done":1}};</script>'
        f'{dup_style}<script>window.hmCalm = {json.dumps(data)};</script>'
        '<div id="heatmap-root"></div>'
    )
    out = ch.pre_wrap_deck_browser(body, cfg={})
    assert '<div class="calm-greet"><b>Hi</b></div>' in out
    assert '<div class="glass-deck-container"><div class="calm-head"><div class=\'w\'>Head</div></div><table' in out
    assert '<th class="heatmap-ratio-header"></th><th class="optscol">' in out
    assert 'data-hm-ring="1"' in out
    assert dup_style not in out
    assert '<script>window.hmCalm = ' in out


def test_pre_wrap_deck_browser_skips_conversion_when_prev_counts_present(ch):
    body = (
        '<table><tr class="deck" id="1"><td class="decktd"><a class="deck">Bio</a></td>'
        '<td align=end><span class=new-count>2</span></td>'
        '<td align=end><span class=zero-count>0</span></td>'
        '<td align=end><span class=review-count>4</span></td>'
        '<td class="opts"></td></tr></table>'
        '<script>window.hmPrevCounts = {}; const showRatio = true;</script>'
        '<script>window.hmCalm = {"greet":"","head":""};</script>'
    )
    out = ch.pre_wrap_deck_browser(body)
    assert "stat-badge" not in out
    assert '<span class=new-count>2</span>' in out
    assert '<td class="heatmap-ring-cell"></td>' in out


@pytest.mark.parametrize(
    "body",
    [
        '<div class="glass-deck-container"><table></table></div><script>window.hmCalm = {};</script>',
        '<table><tr><td><table></table></td></tr></table><script>window.hmCalm = {};</script>',
        '<table><tr><td>no marker</td></tr></table>',
    ],
)
def test_pre_wrap_deck_browser_bails_safely(ch, body):
    assert ch.pre_wrap_deck_browser(body) == body


def test_hoist_heatmap_style_window_and_order(ch):
    studied = "<style>#studiedToday { display: none !important; }</style>"
    hm_style = "<style>.hud { color: red; }</style>"
    body = f'{studied}<div id="heatmap-root">x{hm_style}</div>'
    hoisted, rest = ch.hoist_heatmap_style(body)
    assert studied in hoisted
    assert '<style id="hm-heatmap-head">.hud { color: red; }</style>' in hoisted
    assert hoisted.index(studied) < hoisted.index("hm-heatmap-head")
    assert studied not in rest
    assert hm_style not in rest

    # Outside the 8 KB window: not hoisted
    far_body = f'<div id="heatmap-root">{"a" * 8001}{hm_style}</div>'
    hoisted_far, rest_far = ch.hoist_heatmap_style(far_body)
    assert hoisted_far == ""
    assert rest_far == far_body


# ---------------------------------------------------------------------------
# overview_html / finished_html / finish_text
# ---------------------------------------------------------------------------


def test_overview_html_escaping_ring_cap_and_fin_pending(ch):
    html_out = ch.overview_html(
        {},
        "Parent<X>::Child&Y",
        total_cards=42,
        counts=(1, 0, 0),
        done=999,
        secs=None,
        finish_clock=False,
        waiting=0,
        fin_id="hm-ov-fin",
        fin_pending=True,
        fin_gen=7,
    )
    assert "<b>Child&amp;Y</b>" in html_out
    assert "Parent&lt;X&gt; · 42 cards" in html_out
    # 999 / (999 + 1) rounds to 100%, capped at 99% while left + waiting > 0
    assert "<b>99<span>%</span></b>" in html_out
    assert 'class="ovfin wait" id="hm-ov-fin" data-gen="7"' in html_out

    # 100% when nothing is left and nothing waiting
    assert "<b>100<span>%</span></b>" in ch._ring(10, 0, waiting=0)
    # Capped at 99% when left == 0 but waiting > 0
    assert "<b>99<span>%</span></b>" in ch._ring(999, 0, waiting=1)


def test_finished_html_variants_and_finish_text(ch):
    assert ch.finish_text(None, False) == ""
    assert ch.finish_text(0, True) == ""
    assert "left" in ch.finish_text(120, False).lower()
    assert "done by about" in ch.finish_text(120, True).lower()

    # w=None, filtered=True (no Custom Study), waiting>0, learn>0, limits, can_unbury with buried=0
    out1 = ch.finished_html(
        "Top::Filtered <Deck>",
        w=None,
        info={
            "done": 5,
            "waiting": 2,
            "filtered": True,
            "learn": 2,
            "learn_due": 1_700_000_000,
            "learn_ahead": 1200,
            "new_limit": True,
            "review_limit": True,
            "can_unbury": True,
            "buried": 0,
        },
    )
    assert "<b>Filtered &lt;Deck&gt;</b>" in out1
    assert "No cards studied today" in out1
    assert "customStudy" not in out1
    assert "dlearn" in out1
    assert "new card and review limits" in out1
    assert "Some cards are buried until tomorrow." in out1
    assert "ovring" in out1 and 'class="ck"' not in out1  # waiting > 0 uses progress ring

    # w present, not filtered, buried > 0
    out2 = ch.finished_html(
        "Plain",
        w={"n": 12, "secs": 180, "ret": 0.912, "focus": 0.88},
        info={"done": 12, "waiting": 0, "filtered": False, "can_unbury": True, "buried": 3, "tomorrow": 7},
    )
    assert "customStudy" in out2
    assert "3 cards are buried until tomorrow." in out2
    assert "91.2" in out2
    assert "88" in out2
    assert 'class="ck"' in out2


# ---------------------------------------------------------------------------
# review_bar_base_css / bar_has_others / bar_extras
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("color", "accepted"),
    [
        ("#fff", True),
        ("#1a2b3c", True),
        ("#1a2b3cff", True),
        ("rgb(10, 20, 30)", True),
        ("rgba(10, 20, 30, 0.5)", True),
        ("rgb(10% 20% 30%)", True),
        ("", False),
        (None, False),
        ("red; } body { display: none", False),
        ("url(javascript:alert(1))", False),
        ("#fff</style><script>", False),
    ],
)
def test_review_bar_base_css_validation(ch, color, accepted):
    out = ch.review_bar_base_css(color)
    assert bool(out) is accepted
    if accepted:
        assert f"background-color: {color.strip()} !important;" in out


def test_bar_has_others_and_bar_extras(ch):
    plain = (
        '<div class="left-tray">   </div>'
        '<div class="toolbar">'
        '<a id="decks" href="#">Decks</a>'
        '<a id="add" href="#">Add</a>'
        '<a id="other1" aria-label="1 > 0" title="Custom Tool"><span>Go</span></a>'
        '<a id="hidden" style="display: none" title="Hidden">Hide</a>'
        '</div>'
        '<div class="right-tray"></div>'
    )
    assert ch.bar_has_others(plain) is False
    tagged, extras = ch.bar_extras(plain)
    assert 'data-hmx="0"' in tagged
    assert 'data-hmx="1"' in tagged
    assert len(extras) == 1
    assert extras[0][0] == 0
    assert extras[0][2] == "Custom Tool"
    assert "Go" in extras[0][1]

    with_tray = plain.replace('<div class="right-tray"></div>', '<div class="right-tray"><span>XP</span></div>')
    assert ch.bar_has_others(with_tray) is True


# ---------------------------------------------------------------------------
# toolbar_blur / toolbar_state_js / spin_end
# ---------------------------------------------------------------------------


def test_toolbar_blur(ch, monkeypatch):
    lp = load_addon_module("lowpower")
    bg = load_addon_module("background")

    monkeypatch.setattr(lp, "on", lambda cfg=None: True)
    monkeypatch.setattr(bg, "on_bars", lambda cfg=None, state=None: True)
    assert ch.toolbar_blur({}, state="review") is False

    monkeypatch.setattr(lp, "on", lambda cfg=None: False)
    monkeypatch.setattr(bg, "on_bars", lambda cfg=None, state=None: False)
    assert ch.toolbar_blur({}, state="review") is False

    monkeypatch.setattr(bg, "on_bars", lambda cfg=None, state=None: True)
    assert ch.toolbar_blur({}, state="review") is True


def test_toolbar_state_js(ch):
    js_home = ch.toolbar_state_js("deckBrowser", gone=True, blur=True)
    assert "b.classList.toggle('hm-home',true)" in js_home
    assert "classList.toggle('hm-gone',true)" in js_home
    assert "d.classList.toggle('hm-on',true)" in js_home
    assert "classList.toggle('hm-noblur',false)" in js_home
    assert '"elementalbrowse"' in js_home

    js_rev_noblur = ch.toolbar_state_js("review", gone=False, blur=False)
    assert "b.classList.toggle('hm-home',false)" in js_rev_noblur
    assert "classList.toggle('hm-gone',false)" in js_rev_noblur
    assert "d.classList.toggle('hm-on',false)" in js_rev_noblur
    assert "classList.toggle('hm-noblur',true)" in js_rev_noblur

    js_none = ch.toolbar_state_js("overview", gone=False, blur=None)
    assert "hm-noblur" not in js_none

    js_inst = ch.toolbar_state_js("review", gone=False, instant=True, blur=True)
    assert "classList.add('hm-notx')" in js_inst
    assert js_inst.count("requestAnimationFrame") == 2
    assert "classList.remove('hm-notx')" in js_inst


def test_spin_end_edge_cases(ch):
    t0 = 10_000
    assert ch.spin_end(t0, t0) == t0 + ch.SPIN_IN
    assert ch.spin_end(t0, t0 - 500) == t0 + ch.SPIN_IN
    assert ch.spin_end(t0, t0 + ch.SPIN_IN) == t0 + ch.SPIN_IN
    assert ch.spin_end(t0, t0 + ch.SPIN_IN + 1) == t0 + ch.SPIN_IN + ch.SPIN_TURN
    assert ch.spin_end(t0, t0 + ch.SPIN_IN + ch.SPIN_TURN) == t0 + ch.SPIN_IN + ch.SPIN_TURN
    assert ch.spin_end(t0, t0 + ch.SPIN_IN + ch.SPIN_TURN + 1) == t0 + ch.SPIN_IN + 2 * ch.SPIN_TURN


# ---------------------------------------------------------------------------
# layer / OV_LAYER_JS / strip_overview_dup_styles
# ---------------------------------------------------------------------------


def test_layer_uses_ov_layer_js_without_deck_browser_helpers(ch):
    out = ch.layer({"home_greeting": True, "show_deck_ratio": True, "show_graph": True, "base_color": "#336699"})
    assert f"<style>{ch.CSS}</style>" in out
    assert f"<script>{ch.OV_LAYER_JS}</script>" in out
    assert '"greet": false' in out
    for excluded in ("hmDeckToggle", "hmDeckInsert", "hmCalmSync", "hmCalmSyncActive", "hmSpin", "hmNarrowOn", "hiLines"):
        assert excluded not in out


def test_strip_overview_dup_styles_removes_each_duplicate_once_and_preserves_congrats(ch):
    cfg = {"base_color": "#8e44ad"}
    body = ch.layer(cfg) + ch.overview_html(cfg, "Parent::Deck", 10, (1, 2, 3), 4, 60, False) + '<div id="hm-wrap">keep</div>'
    stripped = ch.strip_overview_dup_styles(body)
    assert f"<style>{ch.CSS}</style>" not in stripped
    assert ch.OV_CSS not in stripped
    assert ch._PHONE_STYLE not in stripped
    assert "<script>window.hmCalm = " in stripped
    assert f"<script>{ch.OV_LAYER_JS}</script>" in stripped
    assert '<div id="hm-wrap">keep</div>' in stripped

    # Non-matching CSS without <script>window.hmCalm = marker is left intact
    congrats = f"<style>{ch.CSS}</style><div class='congrats'>Done</div>"
    assert ch.strip_overview_dup_styles(congrats) == congrats


def test_pre_wrap_deck_browser_ignores_stats_css_reference_within_first_4kb(ch):
    data = {"greet": "<b>Hi</b>", "phone": "", "head": "<div class='w'>Head</div>"}
    dup_style = f"<style>{ch.CSS}{ch.OV_CARD_CSS}{ch.PHONE_CSS}</style>"
    body = (
        '<table>'
        '<tr><th>Deck</th><th class="optscol"></th></tr>'
        '<tr class="deck" id="1"><td class="decktd"><a class="collapse">+</a><a class="deck">Bio</a></td>'
        '<td align=end><span class=new-count>2</span></td>'
        '<td align=end><span class=zero-count>0</span></td>'
        '<td align=end><span class=review-count>4</span></td>'
        '<td class="opts"></td></tr></table>'
        '<script>window.hmDeckCounts = {"1":[2,0,4]};</script>'
        '<style>.glass-deck-container .hm-notes { margin: 10px auto 2px; }</style>'
        f'{dup_style}<script>window.hmCalm = {json.dumps(data)};</script>'
        '<script>const showRatio = true; const fullDeckStats = {"1":{"n":2,"d":4}};</script>'
        '<div id="heatmap-root"></div>'
    )
    out = ch.pre_wrap_deck_browser(body, cfg={})
    assert '<div class="calm-greet"><b>Hi</b></div><div class="glass-deck-container">' in out
    assert 'data-hm-ring="1"' in out
    assert dup_style not in out
    assert '<script>window.hmCalm = ' in out

