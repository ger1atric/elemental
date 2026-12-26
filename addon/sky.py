"""
A background that follows the sun: a photo theme with several pictures of one view, each
tied to a point in the day, blended from one into the next (background.py draws it).

Sunrise and sunset are worked out here from the date and a place. The place is the city
the computer's time zone is named after (from the system's own time zone table), or one
given for that zone with the theme. Nothing is looked up online and no location is asked for.

Each picture has a time: ("rise", h) or ("set", h) = h hours after sunrise or sunset,
("day", f) = that fraction of the way from sunrise to sunset, ("night", f) = from sunset to
the next sunrise.
"""

from __future__ import annotations

import datetime
import math
import re
import time

ANCHORS = ("rise", "set", "day", "night")
_table = None


def _zones() -> dict:
    """{time zone: (latitude, longitude)} from the system's table; empty on Windows."""
    global _table
    if _table is None:
        _table = {}
        for path in ("/usr/share/zoneinfo/zone.tab", "/usr/share/zoneinfo/zone1970.tab"):
            try:
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        p = line.rstrip("\n").split("\t")
                        m = re.fullmatch(r"([+-])(\d{2})(\d{2})(\d{2})?([+-])(\d{3})(\d{2})(\d{2})?", p[1]) if len(p) > 2 else None
                        if m:
                            g = m.groups()
                            deg = lambda s, d, mi, se: (-1 if s == "-" else 1) * (int(d) + int(mi) / 60 + int(se or 0) / 3600)
                            _table.setdefault(p[2], (deg(*g[:4]), deg(*g[4:])))
            except OSError:
                pass
            if _table:
                break
    return _table


def zone() -> str:
    try:
        from aqt.qt import QTimeZone
        return bytes(QTimeZone.systemTimeZoneId()).decode()
    except Exception:
        return ""


def place(places: dict | None = None, name: str | None = None) -> tuple[float, float]:
    name = zone() if name is None else name
    if name in (places or {}):
        return places[name]
    if name in _zones():
        return _zones()[name]
    # no table: the middle of the time zone, mid-latitude
    return 40.0, -time.timezone / 240


def sun(day: datetime.date, lat: float, lon: float) -> tuple[float, float]:
    """(sunrise, sunset) of that date at that place, as timestamps. Within a minute or two
    of published times; near the poles the day is kept between 2 and 22 hours."""
    noon = (day - datetime.date(1970, 1, 1)).days * 86400 + 43200 - lon * 240
    n = (noon / 86400 + 2440587.5 - 2451545.0) / 36525
    L = math.radians((280.46646 + n * (36000.76983 + n * 0.0003032)) % 360)
    M = math.radians(357.52911 + n * (35999.05029 - 0.0001537 * n))
    ecc = 0.016708634 - n * 0.000042037
    C = (math.sin(M) * (1.914602 - n * 0.004817) + math.sin(2 * M) * 0.019993 + math.sin(3 * M) * 0.000289)
    om = math.radians(125.04 - 1934.136 * n)
    lam = math.radians(math.degrees(L) + C - 0.00569 - 0.00478 * math.sin(om))
    eps = math.radians(23.439291 - 0.0130042 * n + 0.00256 * math.cos(om))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    y = math.tan(eps / 2) ** 2
    eqt = 240 * math.degrees(y * math.sin(2 * L) - 2 * ecc * math.sin(M) + 4 * ecc * y * math.sin(M) * math.cos(2 * L)
                             - 0.5 * y * y * math.sin(4 * L) - 1.25 * ecc * ecc * math.sin(2 * M))
    la = math.radians(lat)
    c = (math.cos(math.radians(90.833)) - math.sin(la) * math.sin(dec)) / max(1e-9, math.cos(la) * math.cos(dec))
    half = math.degrees(math.acos(max(-1.0, min(1.0, c)))) * 240
    half = max(3600.0, min(39600.0, half))
    return noon - eqt - half, noon - eqt + half


def schedule(frames: list, now: float, where: tuple[float, float]) -> list[tuple[float, str]]:
    """[(timestamp, picture)] from yesterday to tomorrow, in order."""
    day = datetime.date.fromtimestamp(now)
    days = [sun(day + datetime.timedelta(days=i), *where) for i in range(-2, 4)]
    out = []
    for (rise, sett), before, after in zip(days[1:-1], days, days[2:]):
        gap_a, gap_b = rise - before[1], after[0] - sett            # the nights around this day
        for file, kind, x in frames:
            if kind == "day":
                t = rise + x * (sett - rise)
            elif kind == "night":
                t = sett + x * gap_b
            else:
                # dusk and dawn take the same time all year, but squeeze into a short night,
                # and the hours of light around them into a short day
                in_day = x > 0 if kind == "rise" else x < 0
                room = sett - rise if in_day else gap_a if kind == "rise" else gap_b
                t = (rise if kind == "rise" else sett) + x * 3600 * min(1.0, room / 3600 / 6)
            out.append((t, file))
    return sorted(out)


def scenes(frames: list) -> list[str]:
    """The pictures for sunrise, midday, sunset and midnight (on a 12-hour day)."""
    start = {"rise": (6, 1), "set": (18, 1), "day": (6, 12), "night": (18, 12)}
    at = [((start[kind][0] + x * start[kind][1]) % 24, file) for file, kind, x in frames]
    return [min(at, key=lambda a: min((a[0] - h) % 24, (h - a[0]) % 24))[1] for h in (6, 12, 18, 0)]


def now(frames: list, places: dict | None = None, at: float | None = None, name: str | None = None) -> tuple[str, str, float]:
    """(picture, next picture, how far into the next: 0 to 1) for this moment."""
    at = time.time() if at is None else at
    s = schedule(frames, at, place(places, name))
    i = max(k for k, (t, _f) in enumerate(s) if t <= at)
    (t0, a), (t1, b) = s[i], s[i + 1]
    return a, b, min(1.0, max(0.0, (at - t0) / max(1.0, t1 - t0)))
