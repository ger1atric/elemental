"""
Elemental in other languages. lang/<code>.json maps each English text to its translation; one that
isn't there stays English. The language is Anki's own unless Settings says otherwise, and is read
once as Anki starts, like Anki's.

    tx("Add exam")                          the text
    tx("Missed in {name}", name=x)          with values put in
    tx("New|cards")                         after the |: a note telling apart texts that are the same in English
    txn(n, "{n} card left", "{n} cards left")     one or many; looked up by the second
    num(1234), short_day(d), long_day(d), day_name(d), month(d)

Names people typed (decks, tags, exams) are never looked up.
"""

from __future__ import annotations

import json
import os
import re

LANGS = {"es": "Español", "zh": "简体中文", "de": "Deutsch", "pt": "Português (Brasil)"}
_DAYS = {"es": ("lunes martes miércoles jueves viernes sábado domingo", "lun mar mié jue vie sáb dom"),
         "de": ("Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag", "Mo Di Mi Do Fr Sa So"),
         "pt": ("segunda-feira terça-feira quarta-feira quinta-feira sexta-feira sábado domingo", "seg ter qua qui sex sáb dom"),
         "zh": ("星期一 星期二 星期三 星期四 星期五 星期六 星期日", "周一 周二 周三 周四 周五 周六 周日")}
_MONTHS = {"es": ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
                  "ene feb mar abr may jun jul ago sept oct nov dic"),
           "de": ("Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
                  "Jan. Feb. März Apr. Mai Juni Juli Aug. Sept. Okt. Nov. Dez."),
           "pt": ("janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro",
                  "jan. fev. mar. abr. mai. jun. jul. ago. set. out. nov. dez."),
           "zh": ("1月 2月 3月 4月 5月 6月 7月 8月 9月 10月 11月 12月",) * 2}

code = "en"
_table: dict = {}


def match(name: str) -> str:
    """Anki's language code (es_ES, zh_CN, pt_BR...) as one of ours, or "en"."""
    name = str(name or "").replace("-", "_").lower()
    if name in ("zh_tw", "zh_hk"):          # Traditional: not translated yet
        return "en"
    return name[:2] if name[:2] in LANGS else "en"


def use(which: str | None = None) -> None:
    """which: a code, or None for Anki's language."""
    global code, _table
    if which not in LANGS and which != "en":
        try:
            import anki.lang
            which = match(anki.lang.current_lang)
        except Exception:
            which = "en"
    code, _table = which, {}
    if which == "en":
        return
    try:
        with open(os.path.join(os.path.dirname(__file__), "lang", which + ".json"), encoding="utf-8") as f:
            _table = json.load(f)
    except (OSError, ValueError) as e:
        print("Elemental: no texts for", which, e)
        code = "en"


def _fill(s: str, kw: dict) -> str:
    for k, v in kw.items():         # not str.format: a value may hold braces, and a bad translation mustn't stop a page
        s = s.replace("{" + k + "}", str(v))
    return re.sub(r"(?<!\.)\.\.(?!\.)", ".", s) if ".." in s else s       # "... am 28. Dez." + "."


def tx(s: str, **kw) -> str:
    got = _table.get(s)
    if isinstance(got, list):       # one or many: many, unless n says one
        got = got[0 if str(kw.get("n")) == "1" else 1]
    elif not isinstance(got, str):
        got = s.split("|", 1)[0]
    return _fill(got, kw) if kw else got


def txn(n, one: str, many: str, **kw) -> str:
    """{n} is the number, with its thousands separated."""
    got = _table.get(many, None)
    if isinstance(got, list):
        got = got[0 if n == 1 else 1]
    elif not isinstance(got, str):
        got = (one if n == 1 else many).split("|", 1)[0]
    return _fill(got, {"n": num(n), **kw})


def js(source: str) -> str:
    """A page's script with each TX("text") in it swapped for its translation."""
    return re.sub(r'TX\("((?:[^"\\]|\\.)*)"\)', lambda m: json.dumps(tx(json.loads(f'"{m[1]}"')), ensure_ascii=False).replace("</", "<\\/"), _locales(source))


_QUOTES = {"en": "“”", "es": "“”", "zh": "“”", "de": "„“", "pt": "“”"}


def _in_page(s: str) -> str:
    """Safe inside any quotes of a page's script or HTML."""
    q = _QUOTES[code]
    s = re.sub(r'"([^"]*)"', lambda m: q[0] + m[1] + q[1], s)
    return s.replace("'", "’").replace('"', q[1])


def page(source: str) -> str:
    """A page with each ⟦text⟧ in it swapped for its translation, and the numbers and dates in the
    page's scripts written the language's way (__NL__, __DL__: locales; __DP__: the decimal point)."""
    def one(m):
        s = m[1]
        got = _table.get(s.replace("\\'", "'"))
        got = got[-1] if isinstance(got, list) else got
        return _in_page(got) if isinstance(got, str) else s if "${" in s else s.split("|", 1)[0]
    return re.sub("⟦([^⟦⟧]*)⟧", one, _locales(source))


def _locales(source: str) -> str:
    eu = code in ("es", "de", "pt")
    for k, v in (("__NL__", "'de'" if eu else "'en-US'" if code == "zh" else "undefined"), ("__DP__", "','" if eu else "'.'"),
                 ("__DL__", {"en": "undefined", "zh": "'zh-CN'", "pt": "'pt-BR'"}.get(code, f"'{code}'")), ("__LANG__", code),
                 ("__DUE__", "104" if eu else "86"), ("__COL__", "72" if code == "en" else "84")):      # column widths: "48 T überfällig"
        source = source.replace(k, v)
    return source


def dur(sec: float, least: str = "", pad: bool = False) -> str:
    """1h 5m. least: what to say under a minute (else 1m); pad: 1h 05m."""
    m = int(round(sec / 60))
    if m < 1:
        if least:
            return least + tx("{m}m", m=1)
        m = 1
    return tx("{h}h {m}m", h=m // 60, m=f"{m % 60:02d}" if pad else m % 60) if m >= 60 else tx("{m}m", m=m)


def clock(d, big: bool = False) -> str:
    """2:05 pm (big: 2:05 PM), or 14:05 where that's usual."""
    half = "am" if d.hour < 12 else "pm"
    return f"{d.hour % 12 or 12}:{d.minute:02d} {half.upper() if big else half}" if code == "en" else f"{d.hour}:{d.minute:02d}"


def num(n) -> str:
    s = f"{n:,}"
    return s.translate(str.maketrans(",.", ".,")) if code in ("es", "de", "pt") else s


def month(d, short: bool = False) -> str:
    return (f"{d:%b}" if short else f"{d:%B}") if code == "en" else _MONTHS[code][short].split()[d.month - 1]


def dec(n) -> str:
    """A number with a decimal, written 8,3 where that's usual."""
    return str(n).replace(".", ",") if code in ("es", "de", "pt") else str(n)


def cap_month(d) -> str:
    """DEC, for the calendar page and the month names over the heatmap"""
    return month(d, True).rstrip(".").upper()


def cap_day(d) -> str:
    """DEC 08"""
    return d.strftime("%b %d").upper() if code == "en" else short_day(d).replace(".", "").upper()


def day_name(d, short: bool = False) -> str:
    return (f"{d:%a}" if short else f"{d:%A}") if code == "en" else _DAYS[code][short].split()[d.weekday()]


def short_day(d, year: bool = False, weekday: bool = False) -> str:
    """Dec 28, with the year or the day of the week when asked."""
    m = month(d, True)
    if code == "en":
        s = f"{m} {d.day}" + (f", {d.year}" if year else "")
        return f"{day_name(d, True)}, {s}" if weekday else s
    if code == "zh":
        return (f"{d.year}年" if year else "") + f"{m}{d.day}日" + (f" {day_name(d, True)}" if weekday else "")
    s = {"es": f"{d.day} {m}", "de": f"{d.day}. {m}", "pt": f"{d.day} de {m}"}[code]
    if year:
        s += f" de {d.year}" if code == "pt" else f" {d.year}"
    return f"{day_name(d, True)}, {s}" if weekday else s


def date_text(d, year: bool = False) -> str:
    """January 4, 2024"""
    m = month(d)
    if code == "en":
        return f"{m} {d.day}" + (f", {d.year}" if year else "")
    if code == "zh":
        return (f"{d.year}年" if year else "") + f"{m}{d.day}日"
    return f"{d.day}{'.' if code == 'de' else ' de'} {m}" + ((f" {d.year}" if code == "de" else f" de {d.year}") if year else "")


def long_day(d, year: bool = False) -> str:
    """Monday, January 4"""
    m, w = month(d), day_name(d)
    if code == "en":
        return f"{w}, {m} {d.day}" + (f", {d.year}" if year else "")
    if code == "zh":
        return (f"{d.year}年" if year else "") + f"{m}{d.day}日{w}"
    return f"{w}, {d.day}{'.' if code == 'de' else ' de'} {m}" + ((f" {d.year}" if code == "de" else f" de {d.year}") if year else "")
