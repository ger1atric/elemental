"""
The short line under Aether's greeting ("A year ago you knew 16,000 cards. Now it's 36,000!").

Most come from the review history: totals, the biggest day, how much more you know than a year
ago. They only say good things, and nothing depends on tags, deck names or card text. Reading
the history takes a second or so, so it happens in the background once a day on its own
read-only connection, and the results are saved. The home screen only ever uses saved results,
so it never waits and no line appears on a page that's already up.

The greeting is usually on its own. Now and then, a few seconds after you come to the home
screen, one line comes in under it, stays about ten seconds and fades out (calm_home.py).
Never while you just sit there, and never the same one twice in a day:

- something that just happened (all done, a few cards left, your biggest day) comes up the
  next time you're on the home screen;
- late at night or early in the morning, a line about the hour, up to twice and well apart;
- a day every three weeks, a thumbs up is asked for once (more.turn; the only line you can click);
- otherwise a line from your history, up to two a day and well apart, on about half the
  visits. Each one then rests for a week.
"""

from __future__ import annotations

import datetime
import json
import os
import random
import time

from aqt import mw

from . import lang, more
from .lang import num, tx, txn

_FILE = os.path.join(os.path.dirname(__file__), "user_files", "greetings.json")
_state = None
_running = set()
_home = True        # you've just come to the home screen (or Anki just opened)
_offer = None       # {"msg": [id, text], "at": ms}: waiting to come up on this visit
_last = {"at": 0, "text": ""}       # the last one that came up
_where = None       # (collection, day) the page is showing

FRESH = 2           # days the saved results can be used for
AGAIN = 7           # days before the same history line can come back
LIGHT_AGAIN = 13    # ... and a plain one ("Happy Friday!")
KNOWN = 21          # a card with this interval (days) or longer counts as known
PER_DAY = 2
CHANCE = .5         # how many visits get a history line, when one is left for the day
APART = 45 * 60_000                 # ms after any line before one from your history
STAY, STAY_LINK, SOONEST, LATEST = 10_000, 15_000, 2_500, 9_000      # ms: how long it stays; how long after you arrive
FX = {"known": "count", "record": "shine", "month_best": "shine", "anniversary": "shine"}
COUNTS = (100, 200, 300, 500, 750, 1000, 1500, 2000, 3000)
_ANSWER = "ease > 0 AND type < 4"


# ──────────────────────────────────────────────────────────────
# Saved: {collection: {"facts": {...}, "shown": {line id: day}, "day": day, "picks": [[id, text], ...],
#                      "said": [ids that came up that day]}}
# ──────────────────────────────────────────────────────────────
def _load(path: str) -> dict:
    global _state
    if _state is None:
        try:
            with open(_FILE, encoding="utf-8") as f:
                _state = json.load(f)
            assert isinstance(_state, dict)
        except Exception:
            _state = {}
    return _state.setdefault(os.path.basename(os.path.dirname(path)) or "main", {})


def _save() -> None:
    try:
        os.makedirs(os.path.dirname(_FILE), exist_ok=True)
        with open(_FILE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(_state, f)
        os.replace(_FILE + ".tmp", _FILE)
    except Exception:
        pass


# ──────────────────────────────────────────────────────────────
# Reading the history (background thread)
# ──────────────────────────────────────────────────────────────
def compute(conn, today: datetime.date, day_start: int, rollover: int, sched_today: int) -> dict:
    """Everything the lines need. day_start: when today began (seconds)."""
    ms = lambda days: int((day_start - days * 86400) * 1000)
    at = f"id/1000 - {int(rollover) * 3600}, 'unixepoch', 'localtime'"
    days = {d: (n, t or 0, g or 0) for d, n, t, g in conn.execute(
        f"SELECT date({at}) d, COUNT(*), SUM(time), SUM(ease = 3) FROM revlog WHERE {_ANSWER} GROUP BY d")}
    f = {"on": today.isoformat(), "days": len(days)}
    if not days:
        return f
    f["first"] = min(days)
    f["hours"] = sum(v[1] for v in days.values()) / 3.6e6
    f["good"] = sum(v[2] for v in days.values())
    past = {d: v[0] for d, v in days.items() if d < today.isoformat()}      # today isn't over
    if past:
        best = max(past, key=lambda d: past[d])
        f["best"] = [best, past[best]]
        months = {}
        for d, n in past.items():
            months[d[:7]] = months.get(d[:7], 0) + n
        f["month"], f["months"] = max(months, key=lambda m: months[m]), len(months)

    recent = [past.get((today - datetime.timedelta(k)).isoformat(), 0) for k in range(1, 31)]
    recent = [n for n in recent if n]
    if len(recent) >= 10:
        f["usual"], f["top_month"] = round(sum(recent) / len(recent)), max(recent)

    # days in a row up to yesterday
    streak, d = 0, today - datetime.timedelta(1)
    while d.isoformat() in days:
        streak, d = streak + 1, d - datetime.timedelta(1)
    f["streak"] = streak

    def known(before):
        return conn.execute(
            f"SELECT COUNT(*) FROM (SELECT cid, MAX(id), ivl FROM revlog WHERE {_ANSWER} AND id < ? GROUP BY cid) "
            f"WHERE ivl >= {KNOWN}", (before,)).fetchone()[0]
    f["known"], f["known_half"], f["known_year"] = known(1 << 60), known(ms(182)), known(ms(365))
    f["new_month"] = conn.execute(
        f"SELECT COUNT(*) FROM (SELECT MIN(id) m FROM revlog WHERE {_ANSWER} GROUP BY cid) WHERE m >= ?",
        (ms(30),)).fetchone()[0]

    # the weekday with the most reviews on average, over the past year
    week = {}
    since = (today - datetime.timedelta(365)).isoformat()
    for d, n in past.items():
        if d >= since:
            week.setdefault(datetime.date.fromisoformat(d).weekday(), []).append(n)
    if len(week) == 7 and min(len(v) for v in week.values()) >= 20:
        mean = {k: sum(v) / len(v) for k, v in week.items()}
        top = max(mean, key=lambda k: mean[k])
        if mean[top] >= 1.1 * sum(v for k, v in mean.items() if k != top) / 6:
            f["weekday"] = top

    # the part of the day with the best recall, over the past year
    part = {}
    for h, n, right in conn.execute(
            "SELECT CAST(strftime('%H', id/1000, 'unixepoch', 'localtime') AS INTEGER) h, COUNT(*), SUM(ease > 1) "
            "FROM revlog WHERE type = 1 AND ease > 0 AND id >= ? GROUP BY h", (ms(365),)):
        k = "morning" if 5 <= h < 12 else "afternoon" if 12 <= h < 17 else "evening" if 17 <= h < 22 else "night"
        a = part.setdefault(k, [0, 0])
        a[0] += n
        a[1] += right
    part = {k: v for k, v in part.items() if v[0] >= 1000}
    if len(part) >= 2:
        rate = {k: v[1] / v[0] for k, v in part.items()}
        top = max(rate, key=lambda k: rate[k])
        rest = [v for k, v in part.items() if k != top]
        if rate[top] - sum(v[1] for v in rest) / sum(v[0] for v in rest) >= .01:
            f["part"] = top

    # a card missed many times that has been right at every review since
    for cid, misses, last in conn.execute(
            "SELECT cid, COUNT(*) n, MAX(id) FROM revlog WHERE type = 1 AND ease = 1 AND cid IN "
            "(SELECT id FROM cards WHERE queue = 2) GROUP BY cid HAVING n >= 5 ORDER BY n DESC LIMIT 60").fetchall():
        n, end = conn.execute("SELECT COUNT(*), MAX(id) FROM revlog WHERE cid = ? AND id > ? AND type = 1 AND ease > 1",
                              (cid, last)).fetchone()
        if n >= 3 and end - last >= 14 * 86400 * 1000:
            f["comeback"] = misses
            break

    # the furthest away of the cards answered right in the past week
    due = conn.execute("SELECT MAX(due) FROM cards WHERE queue = 2 AND odue = 0 AND id IN "
                       "(SELECT cid FROM revlog WHERE id >= ? AND type = 1 AND ease > 1)", (ms(7),)).fetchone()[0]
    if due:
        f["far"] = (today + datetime.timedelta(max(0, min(int(due) - sched_today, 36500)))).year
    return f


def _refresh(path: str, today: datetime.date, day_start: int, sched_today: int) -> None:
    """Read the history again if that hasn't been done today. Ready for the next home screen."""
    from . import estimator
    key = (path, today.isoformat())
    if key in _running or (_load(path).get("facts") or {}).get("on") == today.isoformat():
        return
    _running.add(key)
    rollover = datetime.datetime.fromtimestamp(day_start).hour

    def task():
        conn = estimator.connect(path)
        try:
            return compute(conn, today, day_start, rollover, sched_today)
        finally:
            conn.close()

    def done(fut):
        try:
            _load(path)["facts"] = fut.result()
            _save()
            _running.discard(key)
        except Exception as e:      # stays in _running: not tried again until Anki restarts
            print("Elemental: greeting line:", e)

    try:
        mw.taskman.run_in_background(task, done, uses_collection=False)
    except TypeError:       # Anki before 2.1.45
        mw.taskman.run_in_background(task, done)


# ──────────────────────────────────────────────────────────────
# The lines
# ──────────────────────────────────────────────────────────────
def _round(n: int) -> str:
    """Rounded: 35,973 -> 36,000."""
    k = 1000 if n >= 10000 else 100 if n >= 1000 else 10 if n >= 100 else 1
    return num((n + k // 2) // k * k)


def _date(iso: str, today: datetime.date) -> str:
    d = datetime.date.fromisoformat(iso)
    return lang.date_text(d, d.year != today.year)


def _one(day: str, key: str, *ways: str) -> str:
    """One of the wordings, the same all day."""
    return random.Random(f"{day} {key}").choice(ways)


def history(f: dict, today: datetime.date, studied_yesterday: bool) -> dict:
    """{id: line} for what's true and worth saying."""
    out = {}
    if not f or not f.get("first"):
        return out

    def say(key, *ways):
        out[key] = _one(today.isoformat(), key, *ways)
    first = datetime.date.fromisoformat(f["first"])
    now, half, year = f.get("known", 0), f.get("known_half", 0), f.get("known_year", 0)
    for then, ago in ((year, 1), (half, 0)):
        if then >= 200 and now >= 1.25 * then:
            say("known", tx("A year ago you knew {a} cards. Now it's {b}!" if ago else "Six months ago you knew {a} cards. Now it's {b}!",
                            a=_round(then), b=_round(now)),
                tx("You know {b} cards now. A year ago it was {a}." if ago else "You know {b} cards now. Six months ago it was {a}.",
                   a=_round(then), b=_round(now)))
            break
    if f.get("best") and f["days"] >= 60 and f["best"][1] >= 100:
        d, n = _date(f["best"][0], today), num(f["best"][1])
        say("best", tx("Your biggest day ever was {d}, with {n} reviews", d=d, n=n), tx("You did {n} reviews on {d}, your most in a day", d=d, n=n))
    if f.get("months", 0) >= 4:
        m = datetime.date.fromisoformat(f["month"] + "-01")
        if (m.year, m.month) == (today.year, today.month):
            say("month", tx("This is already your busiest month ever!"))
        else:
            m = lang.month(m) + ("" if (today - m).days < 330 else f" {m.year}")
            say("month", tx("{m} was your busiest month ever", m=m), tx("Your busiest month ever was {m}", m=m))
    if (today - first).days >= 180:
        say("first", tx("You did your very first review on {d}", d=_date(f["first"], today)),
            tx("You saw your first card on {d}", d=_date(f["first"], today)))
    if f.get("comeback"):
        say("comeback", tx("You missed one card {n} times. You've gotten it right ever since!", n=f["comeback"]),
            tx("You missed one card {n} times, but not once lately", n=f["comeback"]))
    if f.get("far", 0) >= today.year + 2:
        say("far", tx("One card you got right recently won't be back until {y}", y=f["far"]),
            tx("You won't see one of your recent cards again until {y}", y=f["far"]))
    if f.get("streak", 0) >= 366 and studied_yesterday:
        say("streak", tx("You haven't missed a day in over a year!"), tx("It's been over a year since you missed a day"))
    if f.get("hours", 0) >= 48:
        h, d = num(int(f["hours"])), num(int(f["hours"] // 24))
        say("hours", tx("You've spent {h} hours on cards. That's {d} full days!", h=h, d=d), tx("You've spent {h} hours on cards so far", h=h))
    if f.get("new_month", 0) >= 100:
        say("new", tx("You learned {n} new cards this past month", n=num(f["new_month"])), tx("{n} new cards in the past month!", n=num(f["new_month"])))
    if f["days"] >= 100:
        say("days", tx("You've studied on {n} different days", n=num(f["days"])), tx("{n} days of studying so far", n=num(f["days"])))
    if f.get("weekday") is not None:
        day = (tx("Mondays"), tx("Tuesdays"), tx("Wednesdays"), tx("Thursdays"), tx("Fridays"), tx("Saturdays"), tx("Sundays"))[f["weekday"]]
        say("weekday", tx("{day} are your biggest days", day=day), tx("You do the most reviews on {day}", day=day))
    if f.get("part"):
        part = tx("at night" if f["part"] == "night" else "in the morning" if f["part"] == "morning" else
                  "in the afternoon" if f["part"] == "afternoon" else "in the evening")
        say("part", tx("You remember the most {part}", part=part), tx("Your memory is at its best {part}", part=part))
    if f.get("good", 0) >= 1000:
        say("good", tx("You've pressed Good {n} times", n=num(f["good"])), tx("You've answered Good {n} times so far", n=num(f["good"])))
    return out


def _light(today: datetime.date) -> dict:
    return {"weekend": tx("Happy {day}!", day=lang.day_name(today))} if today.weekday() >= 4 else {}


def pick(st: dict, today: datetime.date, studied_yesterday: bool) -> list:
    """Today's lines, [[id, text], ...]: chosen once, then kept until the day is over."""
    day = today.isoformat()
    if st.get("day") == day and "said_day" in st:
        return st["picks"]
    facts = st.get("facts") or {}
    if not facts.get("on"):
        return []           # the first day: wait for the history
    age = (today - datetime.date.fromisoformat(facts["on"])).days
    shown = st.setdefault("shown", {})

    def rested(i, days):
        return i not in shown or abs((today - datetime.date.fromisoformat(shown[i])).days) >= days
    hist = history(facts, today, studied_yesterday) if 0 <= age <= FRESH else {}
    out = []
    if facts.get("first"):
        first = datetime.date.fromisoformat(facts["first"])
        n = today.year - first.year
        if n >= 1 and (first.month, first.day) == (today.month, today.day):
            out.append(["anniversary", txn(n, "You did your very first review {n} year ago today!", "You did your very first review {n} years ago today!")])
            hist.pop("first", None)
    pool = ([(i, t, 1) for i, t in hist.items() if rested(i, AGAIN)]
            + [(i, t, .6) for i, t in _light(today).items() if rested(i, LIGHT_AGAIN)])
    rnd = random.Random(day)
    while pool and len(out) < PER_DAY:
        got = rnd.choices(pool, [w for _i, _t, w in pool])[0]
        pool.remove(got)
        out.append([got[0], got[1]])
    st["day"], st["picks"] = day, out
    return out


def _hour(now: datetime.datetime, today: datetime.date, sunrise: float | None) -> list:
    """[[id, text]] late at night (11 pm to 4 am) or early in the morning (4:30 to 6, or to 7 if
    the sun isn't up), else []. Two for the day, and never the same as the day before."""
    at, dark = now.hour + now.minute / 60, bool(sunrise) and now.timestamp() < sunrise
    if at >= 23 or at < 4:
        kind, ways = "late", (tx("It's nice and quiet at this hour"), tx("Just you and your cards tonight"),
                              tx("Nice and quiet out there"), tx("Some late-night studying!"))
    elif 4.5 <= at < 6 or (4.5 <= at < 7 and dark):
        kind = "early"
        ways = ((tx("You're up before the sun!"), tx("An early start today!"), tx("The sun isn't even up yet!"), tx("You're up early!"))
                if dark else (tx("You're up early!"), tx("An early start today!")))
    else:
        return []
    k = today.toordinal()
    out = [[kind, ways[k % len(ways)]], [kind + "2", ways[(k + 2) % len(ways)]]]
    return out if out[0][1] != out[1][1] else out[:1]


def happened(st: dict, now: datetime.datetime, today: datetime.date, left: int, did: int, done: bool,
             away: int, exams) -> list:
    """What's going on or just happened, most worth saying first: [[id, text], ...]. left / did:
    cards left and answered today; away: days since the last study day before today; exams: the
    days (iso) with an exam."""
    day, out = today.isoformat(), []

    def say(key, *ways):
        out.append([key, _one(day, key, *ways)])
    if day in exams and not done:
        say("exam", tx("Today's the day. Good luck!"), tx("Good luck today!"))
    if (today + datetime.timedelta(1)).isoformat() in exams:
        say("exam", tx("You've put in the work. Good luck tomorrow!"), tx("Good luck tomorrow!"))
    f = st.get("facts") or {}
    if f.get("on") == day:          # up to and including yesterday
        if f.get("best") and f["days"] >= 60 and did > f["best"][1] >= 100:
            say("record", tx("This is your biggest day ever!"), tx("You just beat your biggest day ever!"))
        elif f.get("top_month", 0) >= 50 and did > f["top_month"]:
            say("month_best", tx("This is your biggest day in a month!"), tx("That's your most reviews in a day this past month!"))
    if done:
        say("done", tx("That's everything for today. Nice work!"), tx("All done for today. Nice work!"), tx("You're all caught up. Well done!"))
    if away >= 4:
        say("back", tx("Welcome back!"))
    if 0 < left <= 20 and did >= 20:
        say("almost", txn(left, "Just {n} card to go!", "Just {n} cards to go!"), txn(left, "Only {n} card left", "Only {n} cards left"),
            txn(left, "{n} more card and you're done for today", "{n} more cards and you're done for today"))
    if f.get("on") == day and f.get("usual") and not done:
        goal = next((n for n in COUNTS if n >= f["usual"]), None)       # a good day for you
        if goal and did >= goal:
            say("count", tx("You've passed {n} reviews today!", n=num(goal)),
                tx("That's over {n} reviews today!" if did > goal else "That's {n} reviews today!", n=num(goal)))
    return out


def came_home() -> None:
    """You're coming to the home screen from another one."""
    global _home
    _home = True


def lines(cfg: dict, left: int, done: bool, now: datetime.datetime | None = None) -> dict | None:
    """What the page needs to show a line under the greeting, or None when they're off. Main
    thread; quick. msg / at: the line for this visit, if any, and when (ms); last / cur: when the
    last one came up and what it said, so a redrawn page keeps it up; fx: how it comes in."""
    global _home, _offer, _where
    if not cfg.get("home_greeting", True) or not cfg.get("greeting_line", True) or mw.col is None:
        return None
    col, now = mw.col, now or datetime.datetime.now()
    start = int(col.sched.day_cutoff) - 86400
    today = datetime.datetime.fromtimestamp(start + 7200).date()
    st = _load(col.path)
    before = json.dumps(st, sort_keys=True)
    did = col.db.scalar(f"SELECT COUNT() FROM revlog WHERE id >= ? AND {_ANSWER}", start * 1000) or 0
    last = col.db.scalar(f"SELECT id FROM revlog WHERE id < ? AND {_ANSWER} ORDER BY id DESC LIMIT 1", start * 1000)
    away = (start - last // 1000 + 86399) // 86400 if last else 0        # 1 = yesterday
    sunrise = None
    try:
        from . import sky
        if sky.zone() in sky._zones():
            sunrise = sky.sun(now.date(), *sky.place())[0]
    except Exception:
        pass
    picks = pick(st, today, away == 1)
    if st.get("said_day") != today.isoformat():
        st["said_day"], st["said"] = today.isoformat(), []
    said, ms = st["said"], int(time.time() * 1000)
    if _where != (col.path, today.isoformat()):
        _where, _offer = (col.path, today.isoformat()), None
    new = [m for m in happened(st, now, today, left, did, done, away, cfg.get("exam_days") or {})
           if m[0] not in said]
    hour = _hour(now, today, sunrise)
    words = more.ask_words()
    thumb = ["thumb", " ".join(words)]
    ask = [thumb] if more.turn(cfg, today) == "greeting" and "thumb" not in said else []
    if cfg.get("thumb_done") and _last["text"] == thumb[1]:
        _last["text"] = ""         # just clicked: a redrawn page doesn't keep it up
    due, apart = max(ms + random.randint(SOONEST, LATEST), _last["at"] + 60_000), ms - _last["at"] >= APART
    if new:
        if not _offer or _offer["msg"] != new[0]:
            _offer = {"msg": new[0], "at": max(ms + SOONEST, _last["at"] + 60_000)}
    elif _home:         # one roll of the dice per visit; a redraw keeps the answer
        rest = [m for m in picks if m[0] not in said]
        late = [m for m in hour if m[0] not in said]
        if ask and apart:
            _offer = {"msg": thumb, "at": due}
        elif late and (apart or len(late) == len(hour)):      # the first one doesn't have to wait
            _offer = {"msg": late[0], "at": due}
        else:
            _offer = {"msg": rest[0], "at": due} if rest and apart and random.random() < CHANCE else None
    elif _offer and _offer["msg"] not in picks + hour + ask:
        _offer = None   # it was about something that's no longer so
    _home = False
    if json.dumps(st, sort_keys=True) != before:
        _save()
    _refresh(col.path, today, start, int(col.sched.today))
    return {"msg": _offer and _offer["msg"], "at": _offer["at"] if _offer else 0,
            "last": _last["at"], "cur": _last["text"], "link": words,
            "stay": STAY_LINK if thumb[1] in (_last["text"], _offer and _offer["msg"][1]) else STAY,
            "fx": FX.get(_offer["msg"][0], "") if _offer else ""}


def popped(what: str) -> None:
    """The page showed a line: "id:text". Not again today; one from the history rests."""
    global _offer
    i, _, text = what.partition(":")
    _last.update(at=int(time.time() * 1000), text=text)
    _offer = None
    if _where:
        st = _load(_where[0])
        st.setdefault("said", []).append(i)
        st.setdefault("shown", {})[i] = _where[1]
        _save()
