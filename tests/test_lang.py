"""Unit tests for addon/lang.py."""

from __future__ import annotations

import datetime

import pytest

from tests.helpers import load_addon_module


@pytest.fixture()
def lang():
    mod = load_addon_module("lang")
    mod.use("en")
    yield mod
    mod.use("en")


class TestMatchAndUse:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("es_ES", "es"),
            ("pt-BR", "pt"),
            ("zh_CN", "zh"),
            ("de_AT", "de"),
            ("ES-mx", "es"),
            ("zh_TW", "en"),
            ("zh_HK", "en"),
            ("zh-TW", "en"),
            ("fr_FR", "en"),
            ("", "en"),
            (None, "en"),
        ],
    )
    def test_match(self, lang, raw, expected):
        assert lang.match(raw) == expected

    def test_use_switches_and_restores(self, lang):
        lang.use("de")
        assert lang.code == "de"
        lang.use("en")
        assert lang.code == "en"
        assert lang._table == {}


class TestTranslationHelpers:
    def test_tx_context_stripping_on_fallback(self, lang):
        lang.use("en")
        assert lang.tx("New|cards") == "New"
        assert lang.tx("Plain text") == "Plain text"

    def test_tx_plural_list_lookup(self, lang):
        lang.use("en")
        lang._table["{n} items"] = ["{n} item!", "{n} items!"]
        assert lang.tx("{n} items", n=1) == "1 item!"
        assert lang.tx("{n} items", n=0) == "0 items!"
        assert lang.tx("{n} items", n=5) == "5 items!"

    def test_tx_literal_braces_in_value_are_safe(self, lang):
        assert lang.tx("Deck {name}", name="{alpha} {0}") == "Deck {alpha} {0}"

    def test_tx_double_dot_collapsed_ellipsis_preserved(self, lang):
        assert lang.tx("Done on {d}.", d="28. Dez.") == "Done on 28. Dez."
        assert lang.tx("Wait{dots}", dots="...") == "Wait..."

    def test_txn_thousands_separator(self, lang):
        lang.use("en")
        assert lang.txn(1, "{n} card", "{n} cards") == "1 card"
        assert lang.txn(1234, "{n} card", "{n} cards") == "1,234 cards"

        lang.use("de")
        lang._table = {}  # test fallback formatting under de locale
        assert lang.txn(1234, "{n} card", "{n} cards") == "1.234 cards"

    def test_js_escapes_script_close_and_substitutes_locales(self, lang):
        lang.use("de")
        lang._table["Hello"] = "Hallo </script>"
        src = 'var s = TX("Hello"); var l = "__LANG__"; var nl = __NL__; var dp = __DP__; var dl = __DL__;'
        out = lang.js(src)
        assert r"<\/script>" in out
        assert "</script>" not in out
        assert '"de"' in out
        assert "'de'" in out
        assert "','" in out

    def test_page_replaces_brackets_and_curly_quotes(self, lang):
        lang.use("de")
        lang._table["Say 'hi' \"now\""] = "Sag 'hallo' \"jetzt\""
        out = lang.page('⟦Say \'hi\' "now"⟧ | ⟦New|cards⟧ | ⟦Untranslated|ctx⟧ | __LANG__ | __DP__ | __NL__ | __DL__')
        assert "„jetzt“" in out
        assert "’hallo’" in out
        assert "Neu" in out
        assert "Untranslated" in out
        assert "de" in out
        assert "','" in out
        assert "'de'" in out

    def test_page_preserves_js_template_interpolation(self, lang):
        out = lang.page("⟦${count} left⟧")
        assert out == "${count} left"


class TestFormatting:
    def test_dur_subminute_least_and_padding(self, lang):
        assert lang.dur(10) == "1m"
        assert lang.dur(10, least="<") == "<1m"
        assert lang.dur(3600 + 5 * 60) == "1h 5m"
        assert lang.dur(3600 + 5 * 60, pad=True) == "1h 05m"
        assert lang.dur(120) == "2m"

    def test_clock_12h_vs_24h(self, lang):
        am = datetime.datetime(2026, 5, 1, 9, 5)
        pm = datetime.datetime(2026, 5, 1, 14, 5)
        midnight = datetime.datetime(2026, 5, 1, 0, 7)

        lang.use("en")
        assert lang.clock(am) == "9:05 am"
        assert lang.clock(pm) == "2:05 pm"
        assert lang.clock(pm, big=True) == "2:05 PM"
        assert lang.clock(midnight) == "12:07 am"

        for code in ("de", "es", "pt", "zh"):
            lang.use(code)
            assert lang.clock(pm) == "14:05"
            assert lang.clock(am) == "9:05"

    def test_num_and_dec(self, lang):
        lang.use("en")
        assert lang.num(1234567) == "1,234,567"
        assert lang.dec(8.3) == "8.3"

        for code in ("es", "de", "pt"):
            lang.use(code)
            assert lang.num(1234567) == "1.234.567"
            assert lang.dec(8.3) == "8,3"

        lang.use("zh")
        assert lang.num(1234567) == "1,234,567"
        assert lang.dec(8.3) == "8.3"

    def test_date_helpers_across_locales(self, lang):
        d = datetime.date(2026, 12, 8)  # Tuesday

        lang.use("en")
        assert lang.short_day(d) == "Dec 8"
        assert lang.short_day(d, year=True, weekday=True) == "Tue, Dec 8, 2026"
        assert lang.date_text(d, year=True) == "December 8, 2026"
        assert lang.long_day(d, year=True) == "Tuesday, December 8, 2026"
        assert lang.cap_month(d) == "DEC"
        assert lang.cap_day(d) == "DEC 08"

        lang.use("de")
        assert "Dez." in lang.short_day(d)
        assert "2026" in lang.date_text(d, year=True)
        assert "Dienstag" in lang.long_day(d)
        assert lang.cap_month(d) == "DEZ"
        assert "." not in lang.cap_day(d)

        lang.use("zh")
        assert lang.short_day(d, year=True) == "2026年12月8日"
        assert "星期二" in lang.long_day(d)
        assert lang.date_text(d) == "12月8日"
