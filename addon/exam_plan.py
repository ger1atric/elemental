"""
The numbers behind an exam's plan (exam_window.py, and the countdown on the deck list).

An exam can be linked to a deck or a tag, saved with it as "link": {"deck": id} or {"tag": name},
"lead": how many days before the exam the last new card should be started, and "suspended": False
to leave out new cards that are still suspended (they count otherwise: many people unsuspend a
few lectures at a time). Suspended cards already studied never count. Everything here only reads the collection (statements start with SELECT, so
nothing here clears undo during a review).
"""

from __future__ import annotations

import datetime
import math
import re

MATURE = 21             # days: Anki's own line between young and mature
LEAD = 7
LEADS = (1, 3, 7, 14, 21, 28)
RECALL_DAYS = 30
TOPIC_MIN = 20          # reviews before a topic is listed
TOPICS = 3
LOW = 5                 # this many points under the overall recall is shown in red
FEW = .05               # with this share of the cards or less still new, what you miss matters more than the pace


def clean_link(link) -> dict | None:
    """A saved link, or None when it isn't one."""
    if isinstance(link, dict):
        if isinstance(link.get("tag"), str) and link["tag"].strip(": "):
            return {"tag": link["tag"].strip(": ")}
        try:
            if link.get("deck"):
                return {"deck": int(link["deck"])}
        except (TypeError, ValueError):
            pass
    return None


def clean_lead(lead) -> int:
    try:
        return min(max(int(lead), 1), 365)
    except (TypeError, ValueError):
        return LEAD


def tidy(part: str) -> str:
    """A tag's part as words: "05-Treatment-of-Hyperlipidemia" is "Treatment of Hyperlipidemia"."""
    s = re.sub(r"^[#^!]+", "", part)
    s = re.sub(r"^\d+[\s._-]+(?=\D)", "", s)
    s = re.sub(r"_|-(?!\d)", " ", s)
    return re.sub(r"\s+", " ", s).strip() or part


def name(col, link: dict) -> str:
    """The linked deck or tag by its last two parts; "" when the deck is gone."""
    if "tag" in link:
        return " › ".join(tidy(p) for p in link["tag"].split("::")[-2:])
    full = col.decks.name_if_exists(link["deck"])
    return " › ".join(full.split("::")[-2:]) if full else ""


def _where(col, link: dict) -> tuple:
    """(SQL, its arguments) for the link's cards, for a query over cards c and notes n."""
    if "tag" in link:
        t = re.sub(r"([\\%_])", r"\\\1", link["tag"])
        return r"(n.tags LIKE ? ESCAPE '\' OR n.tags LIKE ? ESCAPE '\')", [f"% {t}::%", f"% {t} %"]
    if not col.decks.name_if_exists(link["deck"]):
        return "0", []
    ids = ",".join(str(int(d)) for d in col.decks.deck_and_child_ids(link["deck"]))
    return f"(c.did IN ({ids}) OR c.odid IN ({ids}))", []


def _started(col, link: dict, since_ms: int) -> list:
    """When each card first studied since then was first answered (ms)."""
    sql, args = _where(col, link)
    firsts = col.db.all("SELECT cid, min(id) FROM revlog WHERE ease > 0 AND cid IN (SELECT DISTINCT cid FROM revlog WHERE id >= ?) "
                        "GROUP BY cid HAVING min(id) >= ?", since_ms, since_ms)
    out = []
    for i in range(0, len(firsts), 900):
        part = dict(firsts[i:i + 900])
        out += [part[c] for c in col.db.list(
            f"SELECT c.id FROM cards c CROSS JOIN notes n ON n.id = c.nid WHERE c.id IN ({','.join(map(str, part))}) "
            f"AND c.type != 0 AND c.queue != -1 AND {sql}", *args)]
    return out


def _day0(col) -> int:
    return (col.sched.day_cutoff - 86400) * 1000


def load(col, link: dict) -> dict:
    """How far along the link's cards are, how many are new, and how many were started today and
    on the seven days before."""
    sql, args = _where(col, link)
    n, new, mature, held, off = col.db.first(
        "SELECT total(c.queue != -1), total(c.queue != -1 AND c.type = 0), "
        f"total(c.queue != -1 AND c.type = 2 AND c.ivl >= {MATURE}), total(c.queue = -1 AND c.type = 0), total(c.queue = -1) "
        f"FROM cards c JOIN notes n ON n.id = c.nid WHERE {sql}", *args)
    day0 = _day0(col)
    firsts = _started(col, link, day0 - 7 * 86400000)
    today = sum(t >= day0 for t in firsts)
    return {"n": int(n), "new": int(new), "mature": int(mature), "young": int(n - new - mature), "held": int(held), "suspended": int(off),
            "today": today, "week": len(firsts) - today, "last6": sum(day0 - 6 * 86400000 <= t < day0 for t in firsts)}


def counted(d: dict, exam: dict) -> dict:
    """load()'s numbers with the new cards still suspended among the new ones, unless this exam leaves them out."""
    held = d["held"] if exam.get("suspended", True) else 0
    return {**d, "n": d["n"] + held, "new": d["new"] + held}


def plan(d: dict, today: datetime.date, exam: datetime.date, lead: int) -> dict | None:
    """d: counted(). New cards a day so the last one is started `lead` days before the exam (or the day before
    it, once that day has passed). None when there's nothing to start or no day left to do it."""
    if not d["new"] or exam <= today:
        return None
    end = exam - datetime.timedelta(days=lead)
    if end < today:
        end, lead = exam - datetime.timedelta(days=1), 1
    days, n = (end - today).days + 1, d["new"] + d["today"]     # today's count, however far into it you are
    per = math.ceil(n / days)
    # fewer cards than days: nothing has to be started today
    return {"per": per, "end": end, "lead": lead, "few": n < days,
            "left": 0 if n < days else min(d["new"], max(0, per - d["today"]))}


def pace(d: dict, today: datetime.date) -> dict:
    """What you started this past week (today counts once it adds to it), and when the new cards
    would run out at that rate; end is None when nothing was started."""
    n = max(d["week"], d["last6"] + d["today"])
    if not n:
        return {"week": 0, "end": None}
    rate = n / 7
    days = math.ceil(max(0.0, d["new"] - max(0.0, rate - d["today"])) / rate - 1e-9)
    return {"week": n, "end": today + datetime.timedelta(days=min(days, 36500))}


def left_today(col, exams: list, today: datetime.date, exam: datetime.date) -> tuple:
    """(new cards still to start today, started so far) over the linked exams of one day.
    Quick enough to work out each time the deck list is drawn."""
    left = done = 0
    seen = []
    for e in exams:
        link = clean_link(e.get("link"))
        if link is None or link in seen:
            continue
        seen.append(link)
        off = "" if e.get("suspended", True) else "AND c.queue != -1"
        sql, args = _where(col, link)
        new = col.db.scalar("SELECT count() FROM cards c CROSS JOIN notes n ON n.id = c.nid "      # few cards are new: those first
                            f"WHERE c.type = 0 {off} AND {sql}", *args) or 0
        if not new:
            continue
        d = {"new": new, "today": len(_started(col, link, _day0(col)))}
        p = plan(d, today, exam, clean_lead(e.get("lead", LEAD)))
        if p:
            left += p["left"]
            done += d["today"]
    return left, done


_SYSTEM = re.compile(r"^#AK_Step\d+_v\d+::\^Systems::(.+)", re.I)


def _by_part(paths: list, label) -> dict:
    """{topic: [its name, cards]}: cards grouped by the first part where their paths differ.
    paths: (card, the parts below the link)"""
    depth = 0
    while True:
        out = {}
        for card, parts in paths:
            if len(parts) > depth:
                g = out.setdefault(parts[depth].lower(), [label(parts[depth]), {}])
                g[1][card[0]] = card        # once per topic, however many of its tags a card has
        if len(out) != 1:
            return out
        depth += 1


def recall(col, link: dict) -> dict | None:
    """The last 30 days' reviews of the link's cards: the share remembered, the topics (the
    level under the tag or deck) with the lowest, and the cards missed. None without any."""
    sql, args = _where(col, link)
    # a row per card: its id, reviews, misses, tags and deck
    cards = col.db.all("SELECT c.id, count(), total(r.ease = 1), n.tags, CASE WHEN c.odid != 0 THEN c.odid ELSE c.did END "
                       "FROM revlog r CROSS JOIN cards c ON c.id = r.cid CROSS JOIN notes n ON n.id = c.nid "
                       f"WHERE r.id >= ? AND r.type = 1 AND r.ease > 0 AND c.queue != -1 AND {sql} GROUP BY c.id",
                       _day0(col) - (RECALL_DAYS - 1) * 86400000, *args)
    if not cards:
        return None
    if "tag" in link:
        pre = link["tag"].lower() + "::"
        groups = _by_part([(c, t[len(pre):].split("::")) for c in cards for t in c[3].split() if t.lower().startswith(pre)], tidy)
    else:
        n = len(col.decks.name(link["deck"]).split("::"))
        names = {d: col.decks.name(d).split("::")[n:] for d in {c[4] for c in cards}}
        groups = _by_part([(c, names[c[4]]) for c in cards], str)
        if len(groups) < 2:         # no subdecks: AnKing cards by system
            groups = _by_part([(c, m.group(1).split("::")) for c in cards for t in c[3].split() if (m := _SYSTEM.match(t))], tidy)

    def sums(name, cs):
        n = sum(c[1] for c in cs)
        return {"name": name, "n": n, "recall": 1 - sum(c[2] for c in cs) / n, "missed": [c[0] for c in cs if c[2]]}
    every = sums("", cards)
    topics = [t for t in (sums(label, list(cs.values())) for label, cs in groups.values()) if t["n"] >= TOPIC_MIN]
    topics = sorted(topics, key=lambda t: (t["recall"], -t["n"])) if len(topics) > 1 else []
    topics = [{**t, "low": round(100 * t["recall"]) <= round(100 * every["recall"]) - LOW} for t in topics if t["missed"]][:TOPICS]
    ids = list(dict.fromkeys(c for t in topics for c in t["missed"])) if topics else every["missed"]
    return {"recall": every["recall"], "topics": topics, "missed": ids}


def choices(col) -> tuple:
    """(decks as (id, name), tags) to link to, in order. A tag's parents are in it too, even
    where no note has the parent itself."""
    natural = lambda s: [p.zfill(6) if p.isdigit() else p for p in re.split(r"(\d+)", s.lower().replace("::", "\x00"))]
    decks = [(d.id, d.name) for d in col.decks.all_names_and_ids(skip_empty_default=True, include_filtered=False)]
    tags = set(col.tags.all())
    for t in list(tags):
        while "::" in t:
            t = t.rsplit("::", 1)[0]
            if t in tags:
                break           # its own parents are added in its turn
            tags.add(t)
    return sorted(decks, key=lambda d: natural(d[1])), sorted(tags, key=lambda t: t.lower().replace("::", "\x00"))


def find(names: list, text: str, most: int) -> list:
    """Indexes of the names that have every word typed: words in the last part first, then the
    shallowest."""
    words = text.lower().split()
    out = []
    for i, n in enumerate(names):
        low = n.lower()
        if all(w in low for w in words):
            leaf = low.rsplit("::", 1)[-1]
            out.append((not all(w in leaf for w in words), low.count("::"), i))
    return [i for *_k, i in sorted(out)[:most]]


def tree_ancestors(name: str) -> list[str]:
    """All ancestor names of a `::`-delimited deck or tag path, nearest parent first."""
    out = []
    while "::" in name:
        name = name.rsplit("::", 1)[0]
        out.append(name)
    return out


def deck_ancestors(name: str) -> list[str]:
    """All ancestor deck names of `name`, nearest parent first."""
    return tree_ancestors(name)


def tree_descendant_counts(names: list[str]) -> dict[str, int]:
    """Count of descendants in `names` under each ancestor also present in `names`."""
    present = set(names)
    counts: dict[str, int] = {}
    for n in names:
        for anc in tree_ancestors(n):
            if anc in present:
                counts[anc] = counts.get(anc, 0) + 1
    return counts


def tree_parents(names: list[str]) -> set[str]:
    """Names in `names` that have at least one descendant in `names`."""
    return set(tree_descendant_counts(names))


def deck_parents(decks: list) -> set[str]:
    """Deck names in `decks` that have at least one descendant in `decks`."""
    return tree_parents([n for _did, n in decks])


def visible_decks(decks: list, collapsed: set[str]) -> list:
    """Decks in `decks` not hidden under any ancestor in `collapsed`."""
    if not collapsed:
        return list(decks)
    return [(did, n) for did, n in decks if not any(anc in collapsed for anc in tree_ancestors(n))]


def visible_tags(tags: list[str], collapsed: set[str]) -> list[str]:
    """Tags in `tags` not hidden under any ancestor in `collapsed`."""
    if not collapsed:
        return list(tags)
    return [t for t in tags if not any(anc in collapsed for anc in tree_ancestors(t))]
