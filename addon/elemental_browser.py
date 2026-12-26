"""
Elemental Browser (beta): a separate card browser, opened from Tools → Elemental Browser.
Anki's own browser is left as it is.

Built around finding cards to suspend and unsuspend: decks or tags on the left, a card list
in the middle (suspended cards in yellow), and the card's Front, Back and Extra on the right.

Data: one deck's cards are read once (one search plus one query for their rows) and kept,
with the deck's tag tree, until something changes; filters, counts and sorting then run on
that copy. The tag tree can be large (AnKing: ~30,000 branches), so the page only ever gets
the branches that are open, and counts are worked out only for those.

Every change goes through Anki's own undoable operations (Edit → Undo works), and the window
refreshes after any change, including ones made elsewhere in Anki.
"""

from __future__ import annotations

import bisect
import html as _html
import json
import re
import threading
import time

from aqt import gui_hooks, mw
from aqt.qt import QAction, QDialog, QEvent, QTimer, QVBoxLayout, Qt, qconnect

from . import lang
from .lang import num, tx, txn

try:
    from aqt.webview import AnkiWebView
except Exception:       # pragma: no cover
    AnkiWebView = None

_get_config = None
_write_config = None
_families = {}          # Elemental's browser theme families (name, dark and light variant)
_variants = {}          # their colors
_win = None
_set = None             # cards opened from elsewhere in Elemental: {"key", "ids"} (open_cards)
_action = None
_setup_done = False
_lock = threading.Lock()
_mark_pfx = None    # the tag suggestions' parent tag ("base::", lowercased): rows under it get a stripe

ID_MIN_DIGITS = 3       # a tag's last part with at least this many digits is a question ID


def _ensure_setup() -> None:
    if not _setup_done:
        try:
            from . import _eb
            _eb()
        except Exception:
            pass


def setup(get_config, write_config, families=None, variants=None) -> None:
    global _get_config, _write_config, _families, _variants, _setup_done
    _get_config, _write_config = get_config, write_config
    _families, _variants = families or {}, variants or {}
    _setup_done = True
    for hook, fn in ((gui_hooks.operation_did_execute, _on_op), (gui_hooks.theme_did_change, _on_theme),
                     (gui_hooks.profile_will_close, let_go)):
        try:
            hook.remove(fn)
        except Exception:
            pass
        hook.append(fn)
    try:
        from . import ai_search
        if ai_search._get_config is None:
            ai_search.setup(get_config, write_config)
    except Exception:
        import traceback
        traceback.print_exc()


# ──────────────────────────────────────────────────────────────
# Themes: Elemental's own look, or one of its browser theme families
# ──────────────────────────────────────────────────────────────
def _rgb(h: str):
    h = (h or "").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (128, 128, 128)


def _mix(a: str, b: str, t: float) -> str:
    """a moved a share t of the way to b."""
    x, y = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(round(x[i] + (y[i] - x[i]) * t) for i in range(3))


def _lum(h: str) -> float:
    r, g, b = _rgb(h)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


def _contrast(a: str, b: str) -> float:
    def L(h):
        out = []
        for c in _rgb(h):
            c /= 255
            out.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]
    x, y = sorted((L(a), L(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def _ensure(color: str, against: str, minimum: float) -> str:
    """color moved toward white (on a dark background) or black (on a light one) until it
    reads against the background at least this well (WCAG contrast)."""
    target = "#ffffff" if _lum(against) < 0.5 else "#000000"
    t, out = 0.0, color
    while _contrast(out, against) < minimum and t < 1:
        t = min(1.0, t + 0.05)
        out = _mix(color, target, t)
    return out


def _gold(color: str, against: str, minimum: float) -> str:
    """A suspended color deep enough to read on a light background, kept saturated (mixing in
    black turns it muddy brown) and turned toward gold when it's in the yellow/orange range."""
    import colorsys
    r, g, b = _rgb(color)
    h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    deg = h * 360
    if 20 <= deg <= 62:
        deg = min(max(deg, 43), 47)
    s = max(s, 0.92)
    out = color
    while l > 0.2:
        out = "#%02x%02x%02x" % tuple(round(v * 255) for v in colorsys.hls_to_rgb(deg / 360, l, s))
        if _contrast(out, against) >= minimum:
            break
        l -= 0.01
    return out


def theme_key() -> str:
    _ensure_setup()
    try:
        k = (_get_config() or {}).get("eb_theme") or "elemental"
    except Exception:
        k = "elemental"
    return k if k == "elemental" or k in _families else "elemental"


def theme_tokens(key: str, night: bool):
    """The page's colors for a theme family in Anki's current mode; None = Elemental's own look.
    Lines and grey text are mixed from the theme's background and text, so every theme keeps
    the same contrast; suspended rows take the theme's own suspended (gold) color."""
    _ensure_setup()
    fam = _families.get(key)
    if not fam:
        return None
    v = _variants.get(fam["dark" if night else "light"]) or {}
    panel, fg = v.get("bg_primary", "#ffffff"), v.get("text_normal", "#202124")
    dark = _lum(panel) < 0.5
    accent = v.get("selection", "#3657d6")
    sus = v.get("text_suspended", "#b8860b")
    if key == "default" and night:
        sus = "#ffb547"     # honey, like Elemental's own dark look (the Default theme's gold turns olive)
    t = {
        "panel": panel, "fg": fg,
        "bg": _mix(panel, "#000000", 0.35 if dark else 0.06),
        "sunk": _mix(panel, fg, 0.04 if dark else 0.035),
        "line": _mix(panel, fg, 0.12), "line2": _mix(panel, fg, 0.19),
        "fg2": _mix(fg, panel, 0.32), "fg3": _mix(fg, panel, 0.55),
        # selection: mostly grey, with only a hint of the theme's color
        "accent": accent, "accent-soft": _mix(_mix(panel, fg, 0.10 if dark else 0.07), accent, 0.06 if dark else 0.05),
        "accent-fg": "#0b0b0b" if _lum(accent) > 0.6 else "#ffffff",
        "susp-bg": _mix(panel, sus, 0.16 if dark else 0.20), "susp-hover": _mix(panel, sus, 0.22 if dark else 0.28),
        "susp-sel": _mix(panel, sus, 0.30 if dark else 0.38), "susp-line": _mix(panel, sus, 0.55),
        "susp-chip": _mix(panel, sus, 0.26 if dark else 0.32), "susp-fg": sus if dark else _gold(sus, panel, 3.0),
        "susp-icon": sus if dark else _gold(sus, panel, 2.3),
        "ok": v.get("flag_3", "#1f8a5f"), "bad": v.get("flag_1", "#d6453c"), "warn": v.get("flag_2", "#b26a00"),
        "scroll": _mix(panel, fg, 0.2), "scroll-hover": _mix(panel, fg, 0.36),
    }
    # every theme stays readable, whatever its own contrast (Solarized's text is faint by design)
    t["fg"] = fg = _ensure(fg, panel, 7)
    t["fg2"] = _ensure(_mix(fg, panel, 0.32), panel, 4.5)
    t["fg3"] = _ensure(_mix(fg, panel, 0.55), panel, 3)
    k = 0.30 if dark else 0.38
    while k > 0.1 and _contrast(fg, _mix(panel, sus, k)) < 4.5:
        k -= 0.04
    t["susp-sel"] = _mix(panel, sus, k)
    t["susp-fg"] = _ensure(t["susp-fg"], t["susp-chip"], 3.5)
    t["accent-fg"] = "#0b0b0b" if _contrast("#0b0b0b", accent) >= _contrast("#ffffff", accent) else "#ffffff"
    if dark and night:      # the page's glow (its own gradients) in the theme's gold, with the bar at full strength
        for k in ("susp-bg", "susp-hover", "susp-sel"):
            del t[k]
        t["susp-rgb"] = "%d, %d, %d" % _rgb(sus)
        t["susp-line"] = sus
    t["st-y"], t["st-e"], t["st-l"] = t["ok"], t["bad"], t["warn"]
    return t


def theme_list(night: bool) -> list:
    """Each theme as the picker shows it: name and three swatches (background, accent, suspended)."""
    _ensure_setup()
    out = [{"key": "elemental", "name": "Elemental",
            "sw": ["#0e1013", "#8199f7", "#e2b443"] if night else ["#ffffff", "#3657d6", "#d9a21b"]}]
    for k, fam in _families.items():
        v = _variants.get(fam["dark" if night else "light"]) or {}
        out.append({"key": k, "name": fam.get("name", k).replace(" (Anki)", ""),
                    "sw": [v.get("bg_primary", "#888"), v.get("selection", "#888"), v.get("text_suspended", "#888")]})
    return out


def _on_theme(*_a) -> None:
    """Anki switched light/dark: the open window takes the matching variant, unless it's set to one."""
    if _win is not None and _alive(_win) and _mode() == "auto":
        _win.retheme()


def enabled() -> bool:
    _ensure_setup()
    try:
        return bool((_get_config() or {}).get("beta_elemental_browser", False))
    except Exception:
        return False


def in_toolbar() -> bool:
    _ensure_setup()
    try:
        from . import touch
        return enabled() and (touch.phone() or bool((_get_config() or {}).get("eb_toolbar", False)))
    except Exception:
        return False


def _toolbar_links(links, toolbar) -> None:
    """A button for this browser in Anki's top bar, just after Browse (when that's turned on).
    On a phone it's always there, in Browse's place: there's room for one."""
    if not in_toolbar():
        return
    try:
        link = toolbar.create_link("elementalbrowse", "Elemental", lambda: show(),
                                   tip=tx("Elemental Browser"), id="elementalbrowse")
    except Exception:
        return
    at = next((i + 1 for i, l in enumerate(links) if 'id="browse"' in str(l)), len(links))
    from . import touch
    if touch.phone() and at and 'id="browse"' in str(links[at - 1]):
        links[at - 1] = link
    else:
        links.insert(at, link)


def install_menu() -> None:
    """Tools → Elemental Browser (beta), shown only while the beta is turned on; and, if chosen,
    a button in the top bar."""
    global _action
    if _action is None:
        _action = QAction(tx("Elemental Browser (beta)…"), mw)
        qconnect(_action.triggered, lambda: show())
        mw.form.menuTools.addAction(_action)
        try:
            gui_hooks.top_toolbar_did_init_links.remove(_toolbar_links)
        except (ValueError, AttributeError):
            pass
        try:
            gui_hooks.top_toolbar_did_init_links.append(_toolbar_links)
        except AttributeError:
            pass
    update_menu()


def update_menu() -> None:
    if _action is not None:
        _action.setVisible(enabled())
    if not enabled():
        close()


# ──────────────────────────────────────────────────────────────
# Text helpers
# ──────────────────────────────────────────────────────────────
_CLOZE = re.compile(r"\{\{c(\d+)::(.*?)(?:::(.*?))?\}\}", re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_SOUND = re.compile(r"\[sound:[^\]]*\]")


def _plain(s: str) -> str:
    s = _CLOZE.sub(lambda m: m.group(2), s or "")
    s = _SOUND.sub("", _TAG_RE.sub(" ", s))
    return re.sub(r"\s+", " ", _html.unescape(s)).strip()


def _row_text(sfld: str, ord_: int, limit: int = 240) -> str:
    """The question as the card list shows it, safe to put in the page: plain text, with this
    card's cloze (c{ord+1}) marked so the row shows what it asks."""
    n = ord_ + 1
    sfld = "" if sfld is None else str(sfld)     # Anki keeps a number-only sort field as an int
    s = _CLOZE.sub(lambda m: ("\x01" + m.group(2) + "\x02") if int(m.group(1)) == n else m.group(2), sfld)
    s = _plain(s)[:limit]
    if s.count("\x01") > s.count("\x02"):
        s += "\x02"
    out, k = _html.escape(s).split("\x01"), 0
    for i in range(1, len(out)):        # each part of the card's cloze gets its own color, in turn
        out[i] = '<span class="czr k%d">' % (k % 5 + 1) + out[i].replace("\x02", "</span>", 1)
        k += 1
    return "".join(out)


_TNOISE = {"class content", "class-content"}


def _tcl(lab: str) -> str:
    """A tag level, shorter for the Tag column: "03 Biliary Physiology" → Biliary Physiology."""
    out = re.sub(r"^\d+[\s_.-]+", "", lab).lstrip("*").strip()
    if " " not in out and "-" in out:
        out = out.replace("-", " ")
    return out or lab


def _lab(seg: str) -> str:
    """A tag part as people read it: "#Pathoma" → Pathoma, "02_Inflammation" → 02 Inflammation."""
    out = re.sub(r"^[#^!]+", "", seg).replace("_", " ").strip()
    return out or seg


def _clean_html(s: str) -> str:
    """Field HTML safe to show: no scripts, inline handlers or sound tags. Images load from the
    collection's media through Anki's own page server."""
    s = re.sub(r"(?is)<script.*?</script>", "", s or "")
    s = re.sub(r"(?i)\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", s)
    s = re.sub(r"(?i)javascript:", "", s)
    return _SOUND.sub("", s)


def _id_leaf(segs: list):
    if len(segs) > 1 and segs[-1].isdigit() and len(segs[-1]) >= ID_MIN_DIGITS:
        return segs[-1]
    return None


def _natural(s: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", s)]


def _tag_color(raw: str):
    try:
        from . import tag_colors
        got = tag_colors.color_of(raw)
        return got[0] if got else None
    except Exception:
        return None


# ──────────────────────────────────────────────────────────────
# Card state
# ──────────────────────────────────────────────────────────────
def _base_state(ctype: int, ivl: int) -> str:
    if ctype == 0:
        return "n"
    if ctype in (1, 3):
        return "l"
    return "m" if ivl >= 21 else "y"


def _state(queue: int, ctype: int, ivl: int, tags_l: str):
    """(state, state before it was suspended or buried). n new, l learning, y young, m mature,
    e leech, s suspended, b buried."""
    if queue == -1:
        return "s", _base_state(ctype, ivl)
    if queue in (-2, -3):
        return "b", _base_state(ctype, ivl)
    if queue == 0:
        return "n", None
    if queue in (1, 3, 4):
        return "l", None
    if " leech " in tags_l:
        return "e", None
    return ("m" if ivl >= 21 else "y"), None


def _due(queue: int, due: int, today: int):
    if queue == 0:
        return tx("New"), ""
    if queue in (1, 3, 4):
        return tx("Learning"), "today"
    if queue == 2:
        d = due - today
        if d < 0:
            return tx("{n}d overdue", n=-d), "over"
        if d == 0:
            return tx("Today"), "today"
        if d == 1:
            return tx("Tomorrow"), ""
        return tx("in {n}d", n=d), ""
    if queue in (-2, -3):
        return tx("Buried"), ""
    return "", ""


# rows: (id, nid, did, odid, queue, type, due, ivl, flags, lapses, sfld, tags, ord, reps, mid, stab, diff, rec,
#        card changed at, note changed at)
(R_ID, R_NID, R_DID, R_ODID, R_QUEUE, R_TYPE, R_DUE, R_IVL, R_FLAGS, R_LAPSES, R_SFLD, R_TAGS, R_ORD,
 R_REPS, R_MID, R_STAB, R_DIFF, R_REC, R_CMOD, R_NMOD) = range(20)
_ROW_BASE = "select c.id, c.nid, c.did, c.odid, c.queue, c.type, c.due, c.ivl, c.flags, c.lapses, n.sfld, n.tags, c.ord, c.reps, n.mid, "
_FSRS = ("extract_fsrs_variable(c.data, 's')", "extract_fsrs_variable(c.data, 'd')",
         "extract_fsrs_retrievability(c.data, case when c.odue != 0 then c.odue else c.due end, c.ivl, {t}, {n}, {now})")
_ROW_FSRS = ", ".join(_FSRS)
_ROW_TAIL = ", c.mod, n.mod from cards c join notes n on n.id = c.nid where c.id in ({ids})"
_fsrs_sql = [True]     # off once this Anki lacks the FSRS functions


def _row_sql(col) -> str:
    if _fsrs_sql[0]:
        try:
            sch = col.sched
            return _ROW_BASE + _ROW_FSRS.format(t=int(sch.today), n=int(sch.day_cutoff), now=int(time.time())) + _ROW_TAIL
        except Exception:
            _fsrs_sql[0] = False
    return _ROW_BASE + "null, null, null" + _ROW_TAIL


def _fetch_rows(col, ids: list) -> list:
    rows, sql = [], _row_sql(col)
    for i in range(0, len(ids), 5000):
        part = ",".join(str(x) for x in ids[i:i + 5000])
        try:
            rows += col.db.all(sql.format(ids=part))
        except Exception:
            if not _fsrs_sql[0]:
                raise
            _fsrs_sql[0] = False
            sql = _row_sql(col)
            rows += col.db.all(sql.format(ids=part))
    order = {cid: k for k, cid in enumerate(ids)}
    rows.sort(key=lambda r: order.get(r[0], 0))
    return rows


# ──────────────────────────────────────────────────────────────
# Decks
# ──────────────────────────────────────────────────────────────
def deck_list(col) -> list:
    """Every regular deck in tree order, with all cards / suspended / due today counted for the
    deck and its subdecks (cards in a filtered deck count for their home deck)."""
    today = col.sched.today
    per = {}
    for did, n, s, d in col.db.all(
            "select case when odid != 0 then odid else did end, count(), sum(queue = -1), "
            "sum(queue in (1, 4) or (queue in (2, 3) and due <= ?)) from cards group by 1", today):
        per[did] = (n, s or 0, d or 0)
    try:
        decks = list(col.decks.all_names_and_ids(skip_empty_default=True, include_filtered=False))
    except TypeError:
        decks = list(col.decks.all_names_and_ids())
    decks.sort(key=lambda d: [_natural(p) for p in d.name.split("::")])
    by_name = {d.name: d.id for d in decks}
    tot = {d.name: [0, 0, 0] for d in decks}
    for d in decks:
        n, s, du = per.get(d.id, (0, 0, 0))
        parts = d.name.split("::")
        for k in range(1, len(parts) + 1):
            t = tot.get("::".join(parts[:k]))
            if t is not None:
                t[0] += n; t[1] += s; t[2] += du
    names = set(by_name)
    out = []
    for d in decks:
        n, s, du = tot[d.name]
        if not n:
            continue
        parts = d.name.split("::")
        parent = by_name.get("::".join(parts[:-1])) if len(parts) > 1 else None
        kids = any(o.startswith(d.name + "::") and tot[o][0] for o in names)
        out.append({"id": str(d.id), "name": parts[-1], "full": d.name, "depth": len(parts) - 1,
                    "parent": str(parent) if parent else None, "kids": kids, "n": n, "s": s, "d": du})
    return out


def _deck_name(col, deck: str):
    try:
        d = col.decks.get(int(deck), default=False)
        return d["name"] if d else None
    except Exception:
        return None


def _deck_search(col, deck: str) -> str:
    if deck == "all":
        return "deck:*"
    from anki.collection import SearchNode
    name = _deck_name(col, deck)
    return col.build_search_string(SearchNode(deck=name)) if name else "deck:*"


# ──────────────────────────────────────────────────────────────
# A deck's cards and tag tree, kept between queries
# ──────────────────────────────────────────────────────────────
class _NodeRows:
    """A node's rows, each card once: the union of its tags' rows, worked out the first time
    it's asked for and kept. A big deck has ~150,000 nodes; a query looks at a few dozen."""

    def __init__(self, data):
        self._d = data
        self._memo = {}

    def get(self, key, default=()):
        got = self._memo.get(key)
        if got is None:
            tags = self._d.key_tags.get(key)
            if not tags:
                return default
            tr = self._d.tag_rows
            if len(tags) == 1:
                got = list(tr[tags[0]])     # its own copy: retag edits it in place
            else:
                seen = set()
                for t in tags:
                    seen.update(tr[t])
                got = sorted(seen)
            self._memo[key] = got
        return got

    def move(self, i: int, gone, new) -> None:
        """Row i left the nodes in gone and joined those in new: fix the lists already made."""
        memo = self._memo
        for k in gone:
            lst = memo.get(k)
            if lst is not None:
                j = bisect.bisect_left(lst, i)
                if j < len(lst) and lst[j] == i:
                    del lst[j]
        for k in new:
            lst = memo.get(k)
            if lst is not None:
                bisect.insort(lst, i)

    def forget(self, keys) -> None:
        for k in keys:
            self._memo.pop(k, None)


def _shared_root(uses: dict):
    """The top tag most of a deck's tags are under ({tag: its cards}), or None."""
    roots, total = {}, 0
    for t, n in uses.items():
        total += n
        if "::" in t:
            k = t.partition("::")[0].lower()
            roots[k] = roots.get(k, 0) + n
    best = max(roots, key=roots.get) if roots else None
    return best if best and roots[best] >= 0.6 * total else None


class DeckData:
    def __init__(self, deck: str, rows: list, hidden=None):
        self.deck = deck
        self.rows = rows
        self.index = {r[R_ID]: i for i, r in enumerate(rows)}
        self.hidden = hidden or None    # the deck's shared tag root, hidden inside the deck
        self._root_known = hidden is not None       # ("" for a deck without one)
        self.meta = {}              # key → (raw, name, parent key)
        self.kids = {None: set()}   # key → child keys (None = top level)
        self.node_ids = {}          # key → question IDs under it
        self.tag_rows = {}          # raw tag → row indexes that carry it, in order
        self.branch = {}            # raw tag → the node keys it falls under
        self.key_tags = {}          # node key → raw tags under it
        self.node_rows = _NodeRows(self)    # key → row indexes, each card once (worked out when asked)
        self._nid_rows = None       # note id → row indexes (for retag)
        self.flags = None           # per-row yes/no for each view, worked out once per day
        self._flags_day = None
        self._tags = {}             # tag → (names, keys, ID, color): AnKing cards carry ~25 tags each
        self._out = {}              # row index → the row as the page shows it
        self._out_pfx = None        # the tag base (and tag column) those rows were made with
        self._tcol = {}             # tag column: node key → {row index: the card's tags under it}
        self._deep = None           # per row: its tags 3+ levels deep, lowercased (for Similar)
        self._uwi = None            # UWorld question ID → rows (AnKing tags), made when first needed
        self._build_tree()

    def uw_index(self) -> dict:
        """UWorld question ID → its rows, from AnKing's #AK_…::#UWorld::…::<ID> tags."""
        if self._uwi is None:
            idx = {}
            for i, r in enumerate(self.rows):
                low = r[R_TAGS].lower()
                if "#uworld::" in low:
                    for t in low.split():
                        m = _UW_TAG.match(t)
                        if m:
                            idx.setdefault(m.group(1).lstrip("0") or "0", set()).add(i)
            self._uwi = idx
        return self._uwi

    def tag_col(self, i: int, key: str) -> tuple:
        """A card's tags under one tag, as the Tag column shows them: the last two levels below it."""
        m = self._tcol.get(key)
        if m is None:
            m = self._tcol[key] = {}
        got = m.get(i)
        if got is None:
            out, meta, br = [], self.meta, self.branch
            for t in self.rows[i][R_TAGS].split():
                keys = br.get(t)
                if not keys or key not in keys:
                    continue
                below = [_tcl(meta[k][1]) for k in keys[keys.index(key) + 1:]]
                below = [b for b in below if b and b.lower() not in _TNOISE]
                if below:
                    v = " › ".join(below[-2:])
                    if v not in out:
                        out.append(v)
            got = m[i] = tuple(out)
        return got

    def find_tags(self, q: str, n: int = 8) -> list:
        """Tags whose name has q in it (any level), best first; the top ones when q is empty."""
        q = q.strip().lower()
        meta, kt = self.meta, self.key_tags
        if q:
            hits = []
            for k, (raw, lab, par) in meta.items():
                ll = lab.lower()
                if q in ll:
                    hits.append((0 if ll.startswith(q) else 1, k.count("::"), -len(kt.get(k, ())), k))
            hits.sort()
            nr = self.node_rows
            top = [(a, b, -len(nr.get(k)), k) for a, b, _, k in hits[:30]]
            top.sort()
            keys = [h[3] for h in top[:n]]
        else:
            keys = sorted(self.kids.get(None, ()), key=lambda k: -len(self.node_rows.get(k)))[:n]
        out = []
        for k in keys:
            path, x = [], k
            while x is not None and x in meta:
                path.append(meta[x][1])
                x = meta[x][2]
            out.append({"key": k, "path": path[::-1], "n": len(self.node_rows.get(k))})
        return out

    def deep_tags(self) -> list:
        if self._deep is None:
            memo = {}

            def deep(s):
                got = memo.get(s)
                if got is None:
                    got = memo[s] = frozenset(t.lower() for t in s.split() if t.count("::") >= 2)
                return got
            self._deep = [deep(r[R_TAGS]) for r in self.rows]
        return self._deep

    def _build_tree(self) -> None:
        # tags repeat a lot (AnKing: ~880,000 uses of ~48,000 tags): each distinct tag keeps its
        # rows, and a node's rows (the union over its tags) are only worked out when asked for
        uses = self.tag_rows
        for idx, r in enumerate(self.rows):
            for t in r[R_TAGS].split():
                lst = uses.get(t)
                if lst is None:
                    uses[t] = [idx]
                elif lst[-1] != idx:
                    lst.append(idx)
        if self.deck != "all" and uses and not self._root_known:
            self.hidden = _shared_root({t: len(lst) for t, lst in uses.items()})
        for t in uses:
            self._add_tag(t)

    def _add_tag(self, t: str) -> list:
        """Put one raw tag's branches in the tree; its node keys."""
        meta, kids, hidden = self.meta, self.kids, self.hidden
        segs = t.split("::")
        leaf = _id_leaf(segs)
        if leaf:
            segs = segs[:-1]
        tl = t.lower()
        start = 2 if hidden and segs[0].lower() == hidden else 1
        keys, key_tags = [], self.key_tags
        if len(tl) == len(t):       # each level's key is a prefix of the lowercased tag
            ends, pos = [], -2
            for sg in segs:
                pos += len(sg) + 2
                ends.append(pos)
        else:
            ends = None
        parent = None
        for j in range(start, len(segs) + 1):
            if ends is not None:
                e = ends[j - 1]
                key = tl[:e]
            else:
                key = "::".join(segs[:j]).lower()
            if key not in meta:
                raw = t[:e] if ends is not None else "::".join(segs[:j])
                meta[key] = (raw, _lab(segs[j - 1]), parent)
                kids.setdefault(parent, set()).add(key)
            keys.append(key)
            kt = key_tags.get(key)
            if kt is None:
                key_tags[key] = [t]
            else:
                kt.append(t)
            parent = key
        if leaf and keys:
            self.node_ids.setdefault(keys[-1], set()).add(leaf)
        self.branch[t] = keys
        return keys

    def _drop_tag(self, t: str) -> None:
        """No card carries this raw tag any more: take it out, and any node left empty."""
        self.tag_rows.pop(t, None)
        for key in reversed(self.branch.pop(t, ())):
            kt = self.key_tags.get(key)
            if kt and t in kt:
                kt.remove(t)
            if not kt:
                self.key_tags.pop(key, None)
                m = self.meta.pop(key, None)
                if m is not None:
                    sib = self.kids.get(m[2])
                    if sib is not None:
                        sib.discard(key)
                self.kids.pop(key, None)
                self.node_ids.pop(key, None)

    def retag(self, col, nids) -> None:
        """These notes' tags changed (one of this window's own tag actions): read their cards
        again and move them between tags, instead of reading the whole deck."""
        if self._nid_rows is None:
            by = {}
            for i, r in enumerate(self.rows):
                by.setdefault(r[R_NID], []).append(i)
            self._nid_rows = by
        idxs = [i for n in nids for i in self._nid_rows.get(n, ())]
        if not idxs:
            return
        fresh = {r[R_ID]: r for r in _fetch_rows(col, [self.rows[i][R_ID] for i in idxs])}
        br = self.branch
        for i in idxs:
            old = self.rows[i]
            new = fresh.get(old[R_ID])
            if new is None:
                continue
            self.rows[i] = new
            self._out.pop(i, None)
            for m in self._tcol.values():
                m.pop(i, None)
            ot, nt = set(old[R_TAGS].split()), set(new[R_TAGS].split())
            if ot == nt:
                continue
            okeys = {k for t in ot for k in br.get(t, ())}
            for t in ot - nt:
                lst = self.tag_rows.get(t)
                if lst is None:
                    continue
                k = bisect.bisect_left(lst, i)
                if k < len(lst) and lst[k] == i:
                    del lst[k]
                if not lst:
                    self._drop_tag(t)
            for t in nt - ot:
                lst = self.tag_rows.get(t)
                if lst is None:
                    lst = self.tag_rows[t] = []
                    self._add_tag(t)
                bisect.insort(lst, i)
            nkeys = {k for t in nt for k in br.get(t, ())}
            self.node_rows.move(i, okeys - nkeys, nkeys - okeys)
            self.node_rows.forget(k for k in okeys - nkeys if k not in self.key_tags)
            if self._deep is not None:
                self._deep[i] = frozenset(x.lower() for x in nt if x.count("::") >= 2)
        self._uwi = None
        self._reflag(idxs)

    def path(self, raw_tag: str):
        """(display names, node keys, ID) for a tag as this deck shows it."""
        segs = raw_tag.split("::")
        leaf = _id_leaf(segs)
        if leaf:
            segs = segs[:-1]
        start = 2 if self.hidden and segs[0].lower() == self.hidden else 1
        names, keys = [], []
        for j in range(start, len(segs) + 1):
            names.append(_lab(segs[j - 1]))
            keys.append("::".join(segs[:j]).lower())
        return names, keys, leaf

    def tag_info(self, raw_tag: str):
        got = self._tags.get(raw_tag)
        if got is None:
            names, keys, leaf = self.path(raw_tag)
            got = self._tags[raw_tag] = (names, keys, leaf, _tag_color(raw_tag))
        return got

    def ancestors(self, key: str) -> list:
        out = []
        while key is not None and key in self.meta:
            out.append(key)
            key = self.meta[key][2]
        return list(reversed(out))

    def prep(self, today: int) -> dict:
        """For each row: suspended, due today, due this week, leech, flagged, new."""
        if self.flags is not None and self._flags_day == today:
            return self.flags
        if self._flags_day != today:
            self._out.clear()           # "in 3d" etc. move with the day
        n = len(self.rows)
        susp, due0, week, leech, flag, new = (bytearray(n) for _ in range(6))
        wk = today + 7
        for i, r in enumerate(self.rows):
            q = r[R_QUEUE]
            if q == -1:
                susp[i] = 1
            elif q in (1, 4):
                due0[i] = week[i] = 1
            elif q in (2, 3):
                d = r[R_DUE]
                if d <= today:
                    due0[i] = 1
                if d <= wk:
                    week[i] = 1
            if r[R_FLAGS] & 7:
                flag[i] = 1
            if r[R_TYPE] == 0:
                new[i] = 1
            tags = r[R_TAGS]
            if "eech" in tags and " leech " in (" " + tags.lower() + " "):
                leech[i] = 1
        self.flags = {"susp": susp, "today": due0, "week": week, "leech": leech, "flag": flag, "new": new}
        self._flags_day = today
        return self.flags

    def _reflag(self, idxs) -> None:
        """Just these rows changed: fix their view flags (worked out as prep does) in place."""
        F = self.flags
        if F is None:
            return
        today = self._flags_day
        wk = today + 7
        for i in idxs:
            r = self.rows[i]
            q, d = r[R_QUEUE], r[R_DUE]
            F["susp"][i] = q == -1
            F["today"][i] = q in (1, 4) or (q in (2, 3) and d <= today)
            F["week"][i] = q in (1, 4) or (q in (2, 3) and d <= wk)
            F["flag"][i] = bool(r[R_FLAGS] & 7)
            F["new"][i] = r[R_TYPE] == 0
            tags = r[R_TAGS]
            F["leech"][i] = "eech" in tags and " leech " in (" " + tags.lower() + " ")

    def refresh_cards(self, col, ids=None) -> None:
        """Card columns re-read (after a suspend, flag or review): just the cards that changed
        when known, else all of them. Notes and tags didn't change, so the tag tree stays."""
        if ids:
            done = []
            for r in _fetch_rows(col, [i for i in ids if i in self.index]):
                idx = self.index[r[R_ID]]
                self.rows[idx] = r
                self._out.pop(idx, None)
                for m in self._tcol.values():
                    m.pop(idx, None)
                done.append(idx)
            self._reflag(done)
        else:
            fresh = {r[R_ID]: r for r in _fetch_rows(col, [r[R_ID] for r in self.rows])}
            self.rows = [fresh.get(r[R_ID], r) for r in self.rows]
            self._out.clear()
            self._tcol.clear()
            self.flags = None


_cache = {"data": None, "stale": False, "dirty": None, "retag": None, "last": None, "check": False}
_roots = {}             # (collection, deck) → its shared tag root, for the first cards (first_page)
KEEP_S = 120            # the cards and tags stay in memory this long after the window closes
KEEP_PHONE_S = 30


def _build(col, deck: str) -> DeckData:
    at = int(time.time()) - 1
    d = DeckData(deck, _fetch_rows(col, list(col.find_cards(_deck_search(col, deck)))))
    d.where, d.at = (col.path, col.sched.today), at
    _roots[(col.path, deck)] = d.hidden or ""
    return d


# a card's schedule in one number: its change time alone misses flags
_CARD_SUM = "c.due * 8388608 + c.ivl * 64 + (c.queue + 4) * 8 + (c.flags & 7)"


def _catch_up(col, d) -> bool:
    """Kept while the window was closed: read again just the cards and notes that changed since
    (reviews, a sync, an undo). False when the whole deck has to be read again."""
    if d.where != (col.path, col.sched.today):
        return False
    cond = ""
    if d.deck != "all":
        if not _deck_name(col, d.deck):
            return False
        ids = ",".join(str(int(x)) for x in col.decks.deck_and_child_ids(int(d.deck)))
        cond = f" where c.did in ({ids}) or c.odid in ({ids})"
    now = col.db.all(f"select c.id, c.mod, n.mod, {_CARD_SUM} from cards c join notes n on n.id = c.nid" + cond)
    if len(now) != len(d.rows):
        return False
    cards, notes, index, rows = set(), set(), d.index, d.rows
    for cid, cm, nm, x in now:
        i = index.get(cid)
        if i is None:
            return False
        r = rows[i]
        # not only newer: an undo or a sync can bring an older one. In the second it was read,
        # it may have changed again
        if r[R_NMOD] != nm or nm >= d.at:
            notes.add(r[R_NID])
        elif r[R_CMOD] != cm or cm >= d.at \
                or r[R_DUE] * 8388608 + r[R_IVL] * 64 + (r[R_QUEUE] + 4) * 8 + (r[R_FLAGS] & 7) != x:
            cards.add(cid)
    if len(cards) + len(notes) > 3000:
        return False
    if notes:
        d.retag(col, notes)
    if cards:
        d.refresh_cards(col, cards)
    d._out.clear()          # deck and note type names may have changed
    return True


def _deck_data(col, deck: str) -> DeckData:
    c = _cache
    d = c["data"]
    check, c["check"] = c["check"], False
    if d is None or d.deck != deck or c["stale"] or (check and not _catch_up(col, d)):
        d = _build(col, deck)
        c["data"], c["stale"], c["dirty"], c["retag"] = d, False, None, None
        return d
    if c["retag"]:
        nids, c["retag"] = c["retag"], None
        d.retag(col, nids)
    if c["dirty"]:
        d.refresh_cards(col, None if c["dirty"] == "all" else c["dirty"])
        c["dirty"] = None
    return d


def invalidate(structure: bool, ids=None) -> None:
    """Something changed. Tags, notes or decks (structure): read the deck again. Only cards:
    re-read those cards (ids), or every card's row when it isn't known which."""
    if structure:
        _cache["stale"] = True
    elif ids and _cache["dirty"] != "all":
        _cache["dirty"] = (_cache["dirty"] or set()) | set(ids)
    else:
        _cache["dirty"] = "all"


def invalidate_tags(nids) -> None:
    """Only these notes' tags changed (this window's own tag actions): move just their cards."""
    if not _cache["stale"]:     # (no lock: this runs on the main thread, maybe mid-query)
        _cache["retag"] = (_cache["retag"] or set()) | {int(n) for n in nids}


# ──────────────────────────────────────────────────────────────
# A query from the page
# ──────────────────────────────────────────────────────────────
VIEWS = ("all", "today", "week", "leech", "flag", "new")
PAGE = 300              # cards per page; more load as the list scrolls


# UWorld question IDs: pasting them (AnKing's "copy question IDs" list) finds their cards.
# Only for collections with AnKing's UWorld tags; anywhere else, numbers search as plain text.
_UW_TAG = re.compile(r"#ak_\S*?::#uworld::(?:[^:\s]+::)*(\d+)$")
_uw_has = {}


def uw_available(col, fresh: bool = False) -> bool:
    key = getattr(col, "path", "")
    if fresh or key not in _uw_has:
        try:
            _uw_has[key] = bool(col.db.scalar(
                "select 1 from tags where tag like '#AK\\_%::#UWorld::%' escape '\\' limit 1"))
        except Exception:
            _uw_has[key] = False
    return _uw_has[key]


def uw_ids(text: str):
    """The question IDs in a pasted list ("12345, 23456 34567"), in order, or None."""
    if not text or not re.fullmatch(r"[\d\s,;]+", text):
        return None
    out = []
    for x in re.findall(r"\d+", text):
        x = x.lstrip("0") or "0"
        if x not in out:
            out.append(x)
    return out[:1000] or None


def query(col, st: dict) -> dict:
    with _lock:
        return _query(col, st)


def _warm(col, deck: str) -> None:
    """Read the deck before the page has asked for it."""
    if deck != "all" and not _deck_name(col, deck):
        deck = "all"
    with _lock:
        _deck_data(col, deck).prep(col.sched.today)


# the list's order in SQL, for the first cards: these match the sorts in _query
_GROUP = "case when c.queue in (1, 3, 4) then 0 when c.queue = 2 then 1 when c.queue = 0 then 2 when c.queue in (-2, -3) then 3 else 4 end"


def _order_sql(col, sort: str, rev: bool):
    d, u = ("desc", "") if rev else ("", "desc")
    if sort == "due":
        return f"{_GROUP} {d}, c.due {d}, c.id {d}"
    if sort == "lapses":
        return f"c.lapses {u}, c.id {d}"
    if sort == "added":
        return f"c.id {u}"
    if sort == "ivl":
        return f"c.ivl <= 0, case when c.ivl > 0 then c.ivl end {d}, c.id"
    if sort == "reps":
        return f"c.reps {u}, c.id"
    if sort in ("diff", "stab", "rec") and _fsrs_sql[0]:
        s, sch = {"stab": 0, "diff": 1, "rec": 2}[sort], col.sched
        v = _FSRS[s].format(t=int(sch.today), n=int(sch.day_cutoff), now=int(time.time()))
        return f"{v} is null, {v} {u if sort == 'diff' else d}, c.id"
    return None             # the rest wait for the whole deck


def first_ok(st: dict) -> bool:
    """The whole deck, unfiltered."""
    return not (st.get("ids") is not None or st.get("sim") is not None
                or any(st.get(k) for k in ("q", "tag", "more", "lec", "set", "keep", "treeOnly", "countOnly"))
                or st.get("view", "all") != "all" or st.get("status", "all") != "all")


def first_page(col, st: dict) -> dict | None:
    """The first cards of a big deck and most of its counts, straight from SQL: shown while the
    whole deck and its tags are read. None when that's quick anyway, or the list is filtered."""
    if not st.get("first") or not first_ok(st):
        return None
    sort, rev = st.get("sort") or "due", bool(st.get("rev"))
    order = _order_sql(col, sort, rev)
    if order is None:
        return None
    decks = deck_list(col)
    deck = str(st.get("deck") or "all")
    if deck != "all" and not any(d["id"] == deck for d in decks):
        deck = "all"
    d = _cache["data"]
    if d is not None and d.deck == deck and not _cache["stale"] and not _cache["check"]:
        return None
    whole = _all_decks(decks)
    if (whole["n"] if deck == "all" else next(d["n"] for d in decks if d["id"] == deck)) < 3000:
        return None
    where = "1"
    if deck != "all":
        ids = ",".join(str(int(x)) for x in col.decks.deck_and_child_ids(int(deck)))
        where = f"(c.did in ({ids}) or c.odid in ({ids}))"
    today = col.sched.today
    n, susp, due, week, flag, new = (x or 0 for x in col.db.first(
        "select count(), sum(queue = -1), sum(queue in (1, 4) or (queue in (2, 3) and due <= ?)), "
        "sum(queue in (1, 4) or (queue in (2, 3) and due <= ?)), sum(flags & 7 > 0), sum(type = 0) "
        f"from cards c where {where}", today, today + 7))
    rows = _fetch_rows(col, col.db.list(f"select c.id from cards c where {where} order by {order} limit {PAGE}"))
    if not rows:
        return None
    root = _roots.get((col.path, deck))
    if root is None and deck != "all":      # from cards all over the deck, not just the first ones
        uses = {}
        for tags in col.db.list(f"select n.tags from cards c join notes n on n.id = c.nid where {where} and c.id % 53 = 7 limit 1500"):
            for t in set(tags.split()):
                uses[t] = uses.get(t, 0) + 1
        root = _shared_root(uses) or ""
    data = DeckData(deck, rows, hidden=root)
    names = _names(col, st, data, decks, deck, None)
    src = _tag_src(data, names["tk"], True)
    key = str(st.get("tsrc") or "").lower()
    if key and not src:     # the Tag column's tag isn't on these cards
        like = key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        tags = col.db.scalar(f"select n.tags from cards c join notes n on n.id = c.nid where {where} "
                             "and (n.tags like ? escape '\\' or n.tags like ? escape '\\') limit 1", f"% {like} %", f"% {like}::%")
        raw = next((t for t in (tags or "").split() if (t.lower() + "::").startswith(key + "::")), None)
        if raw:
            names["tk"] = key
            src = {"key": key, "name": _tcl(_lab(raw.split("::")[key.count("::")])), "pin": True}
    at = st.get("at") if isinstance(st.get("at"), int) else 0
    try:
        card = card_detail(col, rows[max(0, min(at, len(rows) - 1))][R_ID], data)
    except Exception:
        card = None
    return {
        "partial": True, "seq": st.get("seq"), "deck": deck, "tag": None, "more": [], "ftags": [], "decks": decks,
        "tagSrc": src, "allDecks": whole,
        "rows": [_row(data, i, today, names) for i in range(len(rows))], "total": n,
        "counts": {"views": {"all": n, "today": due, "week": week, "leech": None, "flag": flag, "new": new},
                   "status": {"all": n, "active": n - susp, "susp": susp}, "inS": susp, "inA": n - susp},
        "tree": None, "pins": [], "hits": [], "deckPath": _deck_path(decks, deck), "tagPath": [], "error": None,
        "aiError": None, "uw": None, "uwOne": None, "card": card,
    }


def _all_decks(decks: list) -> dict:
    tops = [d for d in decks if d["parent"] is None]
    return {k: sum(d[k] for d in tops) for k in ("n", "s", "d")}


def _deck_path(decks: list, deck: str) -> list:
    out, by_id = [], {d["id"]: d for d in decks}
    d = by_id.get(deck)
    while d:
        out.insert(0, {"id": d["id"], "name": d["name"]})
        d = by_id.get(d["parent"]) if d["parent"] else None
    return out


def _names(col, st: dict, data, decks: list, deck: str, tag) -> dict:
    """What a row needs besides its card: deck and note type names, and the Tag column's tag."""
    try:
        mids = {int(m.id): m.name for m in col.models.all_names_and_ids()}
    except Exception:
        mids = {}
    tsrc = str(st.get("tsrc") or "").lower()
    return {"full": {int(d["id"]): d["full"] for d in decks}, "top": deck == "all", "mids": mids,
            "tk": tsrc if tsrc in data.meta else tag}


def _tag_src(data, key, pin: bool):
    return {"key": key, "name": _tcl(data.meta[key][1]), "pin": pin} if key else None


def _query(col, st: dict) -> dict:
    deck = str(st.get("deck") or "all")
    decks = deck_list(col)
    if deck != "all" and not any(d["id"] == deck for d in decks):
        deck = "all"
    data = _deck_data(col, deck)
    rows, n, today = data.rows, len(data.rows), col.sched.today
    F = data.prep(today)
    susp = F["susp"]

    # search text: Anki's own search syntax, or question IDs
    text, error, tmask, rank = (st.get("q") or "").strip(), None, None, None
    uw = uw_one = uq = None
    uwl = uw_ids(text) if text and uw_available(col) else None
    if uwl and (len(uwl) > 1 or st.get("uw")):
        uw = uwl            # UWorld question IDs: their cards, grouped by question in the pasted order
    elif uwl:
        uw_one = uwl[0]     # one number: a plain search, and the page offers that question too
    ai_ids = None if uw else st.get("ids")
    if isinstance(st.get("sim"), int):  # Similar: cards sharing the most deep tags, best first
        ai_ids = similar_ids(col, data, st["sim"])
    if isinstance(ai_ids, list):        # AI search or Similar results, best match first
        tmask, rank, index = bytearray(n), {}, data.index
        for k, cid in enumerate(ai_ids):
            i = index.get(cid)
            if i is not None and i not in rank:
                tmask[i] = 1
                rank[i] = k
    elif uw:
        tmask, uq, ui = bytearray(n), {}, data.uw_index()
        for k, x in enumerate(uw):
            for i in ui.get(x, ()):
                if i not in uq:
                    uq[i] = k
                    tmask[i] = 1
    elif text:
        s = "(" + text + ")"
        try:
            hit = col.find_cards(f"{_deck_search(col, deck)} {s}")
        except Exception as e:
            error, hit = str(e).splitlines()[0][:200], []
        tmask = bytearray(n)
        index = data.index
        for cid in hit:
            i = index.get(cid)
            if i is not None:
                tmask[i] = 1

    tag = st.get("tag") or None
    if tag and tag not in data.meta:
        tag = None
    # more tags to filter by, in order: each one is left out ("not"), or joins the tags before it
    # with "and", or the one just before it with "or". "or" groups first: (A or B) and C
    more, seen_t = [], {tag}
    for m in (st.get("more") if isinstance(st.get("more"), list) else [])[:30]:
        k = m.get("key") if isinstance(m, dict) else None
        if isinstance(k, str) and k in data.meta and k not in seen_t:
            seen_t.add(k)
            neg = bool(m.get("not"))
            more.append({"key": k, "not": neg, "or": bool(m.get("or")) and not neg})
    view = st.get("view") if st.get("view") in VIEWS else "all"
    status = st.get("status") if st.get("status") in ("all", "active", "susp") else "all"
    vf = None if view == "all" else F[view]
    want_s = None if status == "all" else (1 if status == "susp" else 0)
    # cards just suspended, unsuspended or flagged here stay in the list until the filters change,
    # even if they no longer match the view or Active / Suspended
    keep = st.get("keep") if isinstance(st.get("keep"), list) else []
    keep_i = {data.index[c] for c in keep[:20000] if isinstance(c, int) and c in data.index}

    # cards in the deck that match the search and the tag
    groups = []
    for k, o in ([(tag, False)] if tag else []) + [(m["key"], m["or"]) for m in more if not m["not"]]:
        if o and groups:
            groups[-1].append(k)
        else:
            groups.append([k])
    inc = [k for g in groups for k in g]
    exc = [m["key"] for m in more if m["not"]]
    if len(inc) > 1:
        sets = []
        for g in groups:
            u = set()
            for k in g:
                u.update(data.node_rows.get(k, ()))
            sets.append(u)
        base = sorted(set.intersection(*sorted(sets, key=len)))
    elif inc:
        base = data.node_rows.get(inc[0], [])
    else:
        base = None
    if exc:
        out_ = set()
        for k in exc:
            out_.update(data.node_rows.get(k, ()))
        base = [i for i in (range(n) if base is None else base) if i not in out_]
    if base is None:
        base = range(n) if tmask is None else [i for i in range(n) if tmask[i]]
    elif tmask is not None:
        base = [i for i in base if tmask[i]]

    cv = {v: 0 for v in VIEWS}
    cs = {"all": 0, "active": 0, "susp": 0}
    fd, fw, fl, ff, fn = F["today"], F["week"], F["leech"], F["flag"], F["new"]
    final = []
    held = set()    # kept cards that no longer match: they sort as they did before the change
    for i in base:
        s_ = susp[i]
        ok_s = want_s is None or s_ == want_s
        ok_v = vf is None or vf[i]
        if ok_s:
            cv["all"] += 1
            if fd[i]: cv["today"] += 1
            if fw[i]: cv["week"] += 1
            if fl[i]: cv["leech"] += 1
            if ff[i]: cv["flag"] += 1
            if fn[i]: cv["new"] += 1
        if ok_v:
            cs["all"] += 1
            cs["susp" if s_ else "active"] += 1
        if ok_s and ok_v:
            final.append(i)
        elif keep_i and i in keep_i:
            final.append(i)
            held.add(i)
    in_s = sum(1 for i in final if susp[i])
    if st.get("countOnly"):     # a saved search's card count
        return {"total": len(final)}

    tree_only = bool(st.get("treeOnly"))
    if not tree_only:
        deck_names = _names(col, st, data, decks, deck, tag)
        tk = deck_names["tk"]
        sort = st.get("sort") if st.get("sort") in _SORTS else "due"
        if (sort == "rel" and rank is None) or (sort == "tag" and not tk):
            sort = "due"
        rev = bool(st.get("rev")) and sort != "rel"
        if sort == "rel":
            key = rank.__getitem__
        elif sort == "due":
            def key(i):
                r = rows[i]
                q = r[R_QUEUE]
                if held and i in held and want_s is not None:
                    # just unsuspended: sort as suspended; just suspended: as its queue was
                    q = -1 if not susp[i] else {0: 0, 1: 1, 2: 2, 3: 1}.get(r[R_TYPE], 0)
                grp = 0 if q in (1, 3, 4) else 1 if q == 2 else 2 if q == 0 else 3 if q in (-2, -3) else 4
                return (grp, r[R_DUE], r[R_ID])
        elif sort == "lapses":
            def key(i):
                return (-rows[i][R_LAPSES], rows[i][R_ID])
        elif sort in _COL_SORT:
            k, sign = _COL_SORT[sort]
            sign = -sign if rev else sign
            rev = False         # flipped through the sign so cards without a value stay last
            def key(i):
                v = rows[i][k]
                if v is None or (k == R_IVL and v <= 0):
                    return (1, 0, rows[i][R_ID])
                return (0, sign * v, rows[i][R_ID])
        elif sort == "tag":
            # by the Tag column, A to Z; cards it shows nothing for go last either way
            def tv(i):
                v = data.tag_col(i, tk) if tk else ()
                return v[0].lower() if v else None
            vals = {i: tv(i) for i in final}
            have = sorted((i for i in final if vals[i] is not None), key=lambda i: (vals[i], rows[i][R_ID]), reverse=rev)
            final[:] = have + [i for i in final if vals[i] is None]
            rev = False
            key = None
        elif sort in ("deck", "nt"):
            nm = deck_names["full"] if sort == "deck" else deck_names["mids"]
            def key(i):
                r = rows[i]
                return (nm.get(r[R_ODID] or r[R_DID] if sort == "deck" else r[R_MID], "").lower(), r[R_ID])
        else:
            def key(i):
                return -rows[i][R_ID]
        if key is not None:
            final.sort(key=key, reverse=rev)
        if uq is not None:      # each question's cards together, in the order pasted; the sort holds inside
            final.sort(key=lambda i: uq.get(i, len(uw)))
        _cache["last"] = {"deck": deck, "final": final, "names": deck_names, "uq": uq, "uw": uw}
        limit = max(PAGE, min(int(st.get("limit") or PAGE), 20000))
        out_rows = [_row(data, i, today, deck_names) for i in final[:limit]]
        if uq is not None:
            _uw_mark(out_rows, final, 0, uq, uw)

    # tag tree: the open branches only, counted over the cards in view (or the whole deck).
    # Active / Suspended doesn't change them: it filters the card list, and each tag already
    # shows its suspended count. With several tags (or one left out) they follow the tag filter too.
    if True:     # counts follow the cards in view
        vmask = bytearray(n)
        if more:
            rng = base      # already limited to the search
        else:
            rng = range(n) if tmask is None else (i for i in range(n) if tmask[i])
        for i in rng:
            if vf is None or vf[i]:
                vmask[i] = 1
    else:
        vmask = None

    def count(key):
        c = s = 0
        lst = data.node_rows.get(key, ())
        if vmask is None:
            c = len(lst)
            for i in lst:
                s += susp[i]
        else:
            for i in lst:
                if vmask[i]:
                    c += 1
                    s += susp[i]
        return c, s

    colors = {}
    # with tags chosen, how many of the cards shown also have each tag (what adding it would leave)
    fmask = None
    if inc or exc:
        fmask = bytearray(n)
        for i in final:
            fmask[i] = 1

    def node(key):
        raw, name, parent = data.meta[key]
        c, s = count(key)
        if raw not in colors:
            colors[raw] = _tag_color(raw)
        nd = {"key": key, "raw": raw, "name": name, "parent": parent, "n": c, "s": s,
              "ids": len(data.node_ids.get(key, ())), "kids": bool(data.kids.get(key)), "color": colors[raw]}
        if fmask is not None:
            nd["f"] = sum(1 for i in data.node_rows.get(key, ()) if fmask[i])
        return nd

    want = set(data.kids.get(None, ()))
    focus = st.get("focus") if st.get("focus") in data.meta else None
    open_keys = [k for k in (st.get("expanded") or []) if k in data.meta] + ([focus] if focus else [])
    if tag:
        shut = set(st.get("shut") or [])
        open_keys += [k for k in data.ancestors(tag)[:-1] if k not in shut]
    for k in open_keys:
        want |= data.kids.get(k, set())
    pin_keys = [k for k in (st.get("pins") or []) if k in data.meta]
    nodes = []
    nodes = [node(k) for k in want]
    pins = [node(k) for k in pin_keys]

    hits = []
    tf = (st.get("tfind") or "").strip().lower()
    if tf:
        # tags whose own name matches, best match first, counted over the whole deck: the card
        # search and view don't decide which tags are found
        word = re.compile(r"(^|[^a-z0-9])" + re.escape(tf))

        def rank(name):     # "14 Renal" starts with renal; "Zanki Renal" has it as a word; "Adrenal" inside one
            if re.sub(r"^[\d\s._-]+", "", name).startswith(tf):
                return 0
            return 1 if word.search(name) else 2
        cand = []
        for k, m in data.meta.items():
            nm = m[1].lower()
            if tf in nm:
                lst = data.node_rows.get(k, ())
                cand.append((rank(nm), -len(lst), nm, k))
        cand.sort()
        for _r, _n, _nm, k in cand[:100]:
            nd = node(k)
            lst = data.node_rows.get(k, ())
            nd["n"], nd["s"] = len(lst), sum(susp[i] for i in lst)
            nd["path"] = [data.meta[a][1] for a in data.ancestors(k)[:-1]]
            hits.append(nd)

    tree = {"nodes": nodes, "anyIds": uw_available(col), "focus": focus,
            "focusPath": [{"key": k, "name": data.meta[k][1]} for k in data.ancestors(focus)] if focus else []}
    if tree_only:
        return {"treeOnly": True, "tseq": st.get("tseq"), "tree": tree, "pins": pins, "hits": hits,
                "counts": {"views": cv, "status": cs, "inS": in_s, "inA": len(final) - in_s}}

    tag_path = [{"key": k, "name": data.meta[k][1]} for k in data.ancestors(tag)] if tag else []

    def ftag(k, neg):
        raw, name, parent = data.meta[k]
        return {"key": k, "name": name, "up": data.meta[parent][1] if parent in data.meta else "", "color": _tag_color(raw), "not": neg}
    ftags = ([ftag(tag, False)] if tag else []) + [dict(ftag(m["key"], m["not"]), **{"or": m["or"]}) for m in more]
    found = set(uq.values()) if uq else set()
    pin = str(st.get("tsrc") or "").lower()
    tsk = pin if pin in data.meta else tag
    return {
        "seq": st.get("seq"), "deck": deck, "tag": tag, "more": more, "ftags": ftags, "decks": decks,
        "tagSrc": _tag_src(data, tsk, tsk == pin), "allDecks": _all_decks(decks),
        "rows": out_rows, "total": len(final),
        "counts": {"views": cv, "status": cs, "inS": in_s, "inA": len(final) - in_s},
        "tree": tree, "pins": pins, "hits": hits,
        "deckPath": _deck_path(decks, deck), "tagPath": tag_path, "error": error, "aiError": st.get("aiError"),
        "uw": {"ids": uw, "miss": [x for k, x in enumerate(uw) if k not in found]} if uw else None,
        "uwOne": {"id": uw_one, "n": len(data.uw_index().get(uw_one, ()))} if uw_one else None,
    }


def _uw_mark(out: list, final: list, start: int, uq: dict, uw: list) -> None:
    """Each row's question, and where its question's box starts and ends on the page:
    ug = first card of a question, uf = first card after another question (space above it), ul = last card."""
    n = len(final)
    for k, r in enumerate(out):
        j = start + k
        p = uq.get(final[j])
        if p is None:
            continue
        out[k] = r = dict(r, uq=uw[p])      # rows are cached and shared between searches: mark a copy
        if j == 0 or uq.get(final[j - 1]) != p:
            r["ug"] = 1
            if j > 0:
                r["uf"] = 1
        if j == n - 1 or uq.get(final[j + 1]) != p:
            r["ul"] = 1


def similar_ids(col, data: DeckData, cid: int, top_k: int = 100) -> list:
    """Cards whose tags 3+ levels deep overlap this card's most (by Jaccard), best first."""
    i = data.index.get(cid)
    if i is not None:
        raw = data.rows[i][R_TAGS].split()
    else:
        try:
            raw = col.get_card(cid).note().tags
        except Exception:
            return []
    src = frozenset(t.lower() for t in raw if t.count("::") >= 2)
    if not src:
        return []
    n_src, scored, rows = len(src), [], data.rows
    for j, s in enumerate(data.deep_tags()):
        if s and j != i:
            k = len(src & s)
            if k:
                scored.append((k / (n_src + len(s) - k), j))
    scored.sort(key=lambda x: -x[0])
    return [rows[j][R_ID] for _, j in scored[:top_k]]


def rows_page(col, offset: int, count: int = PAGE) -> list:
    """The next cards of the last query's list, as the page scrolls."""
    with _lock:
        last, data = _cache["last"], _cache["data"]
        if not last or data is None or data.deck != last["deck"]:
            return []
        today = col.sched.today
        data.prep(today)
        out = [_row(data, i, today, last["names"]) for i in last["final"][offset:offset + count]]
        if last.get("uq") is not None:
            _uw_mark(out, last["final"], offset, last["uq"], last["uw"])
        return out


def last_ids() -> list:
    """Every card id in the last query's list (for "Suspend all")."""
    with _lock:
        last, data = _cache["last"], _cache["data"]
        if not last or data is None or data.deck != last["deck"]:
            return []
        return [data.rows[i][R_ID] for i in last["final"]]


# column sorts: row field, 1 = low first, -1 = high first; cards without a value go last
_COL_SORT = {"ivl": (R_IVL, 1), "reps": (R_REPS, -1), "rec": (R_REC, 1), "diff": (R_DIFF, -1), "stab": (R_STAB, 1)}
_SORTS = ("due", "lapses", "added", "rel", "deck", "nt", "tag") + tuple(_COL_SORT)


def _num(v, nd: int):
    try:
        return None if v is None else round(float(v), nd)
    except (TypeError, ValueError):
        return None


def _row(data: DeckData, i: int, today: int, deck_names: dict) -> dict:
    pfx, tk = _mark_pfx, deck_names.get("tk")
    if data._out_pfx != (pfx, tk):
        data._out.clear()
        data._out_pfx = (pfx, tk)
    got = data._out.get(i)
    if got is not None:
        return got
    r = data.rows[i]
    tags_l = " " + r[R_TAGS].lower() + " "
    st, prev = _state(r[R_QUEUE], r[R_TYPE], r[R_IVL], tags_l)
    due, due_cls = _due(r[R_QUEUE], r[R_DUE], today)
    best, colored, count = None, None, 0
    for t in r[R_TAGS].split():
        names, keys, leaf, col = data.tag_info(t)
        if not names:
            continue
        count += 1
        if col and colored is None:
            colored = (names[-1], col)
        if best is None or len(names) > best[0]:
            best = (len(names), names[-1])
    tag = {"name": colored[0], "color": colored[1]} if colored else ({"name": best[1], "color": None} if best else None)
    mark, sb = 0, []        # 1 = has a tag under the base, 2 = one of them is In-Class
    if pfx and pfx in tags_l:
        for t in tags_l.split():
            if t.startswith(pfx):
                mark = 2 if "class-content" in t else max(mark, 1)
                sb.append(t[len(pfx):])
    home = r[R_ODID] or r[R_DID]
    full = deck_names.get("full", {}).get(home, "")
    got = data._out[i] = {
        "id": r[R_ID], "nid": r[R_NID], "q": _row_text(r[R_SFLD], r[R_ORD]), "st": st, "prev": prev,
        "due": due, "dueCls": due_cls, "ivl": r[R_IVL], "lapses": r[R_LAPSES], "flag": r[R_FLAGS] & 7,
        "tag": tag, "more": max(0, count - 1), "deck": full.split("::")[0] if deck_names.get("top") else "",
        "dk": full, "reps": r[R_REPS], "nt": deck_names.get("mids", {}).get(r[R_MID], ""),
        "stab": _num(r[R_STAB], 1), "diff": _num(r[R_DIFF], 2), "rec": _num(r[R_REC], 3)}
    if tk:
        got["tg"] = list(data.tag_col(i, tk))
    if mark:
        got["mk"], got["sb"] = mark, sb
    return got


# ──────────────────────────────────────────────────────────────
# One card's details
# ──────────────────────────────────────────────────────────────
def card_detail(col, cid: int, data=None) -> dict:
    if data is None:
        with _lock:
            data = _cache["data"]
    c = col.get_card(cid)
    note = c.note()
    m = note.note_type()
    names = [f["name"] for f in m["flds"]]
    vals = list(note.fields)
    is_cloze = m.get("type") == 1
    extra_like = lambda i: re.search(r"extra", names[i], re.I) is not None
    fi = next((i for i, v in enumerate(vals) if "{{c" in v), 0) if is_cloze else 0
    bi = None
    if is_cloze:
        n_ = c.ord + 1
        parts = [0]

        def mark(mm):
            if int(mm.group(1)) != n_:
                return '<span class="cz">%s</span>' % mm.group(2)
            parts[0] += 1           # same colors, in the same order, as the card list's chips
            hint = _plain(mm.group(3) or "")
            if hint:                # {{c1::answer::hint}}: a dot on the chip, the hint on hover
                return '<span class="cz on hh k%d" data-hint="%s">%s</span>' % (
                    (parts[0] - 1) % 5 + 1, _html.escape(tx("Hint: {hint}", hint=hint), quote=True), mm.group(2))
            return '<span class="cz on k%d">%s</span>' % ((parts[0] - 1) % 5 + 1, mm.group(2))
        front = _CLOZE.sub(mark, vals[fi])
        back = " · ".join(mm.group(2) for mm in _CLOZE.finditer(vals[fi]) if int(mm.group(1)) == n_)
    else:
        front = vals[fi]
        bi = next((i for i in range(len(vals)) if i != fi and not extra_like(i)), None)
        back = vals[bi] if bi is not None else ""
    xi = next((i for i in range(len(vals)) if i not in (fi, bi) and extra_like(i)), None)
    used = {fi, bi, xi}
    others = [[names[i], _clean_html(vals[i])] for i in range(len(vals))
              if i not in used and vals[i].strip() and not re.search(r"(^|_)id$|guid", names[i], re.I)]

    recall = stab = None
    reviews = lapses = 0
    try:
        s = col.card_stats_data(cid)
        if getattr(s, "fsrs_retrievability", 0):
            recall = round(s.fsrs_retrievability * 100)
        if s.HasField("memory_state"):
            stab = s.memory_state.stability
        reviews, lapses = s.reviews, s.lapses
    except Exception:
        reviews, lapses = c.reps, c.lapses
    hist = [0 if e == 1 else 1 for e in reversed(col.db.list(
        "select ease from revlog where cid = ? and type in (0, 1, 2, 3) and ease > 0 order by id desc limit 12", cid))]

    tags_l = " " + " ".join(note.tags).lower() + " "
    st, prev = _state(c.queue, c.type, c.ivl, tags_l)
    due, _ = _due(c.queue, c.due, col.sched.today)
    tags = []
    pfx = _tag_base_prefix()
    raw = list(note.tags)
    have = {t.lower() for t in raw}
    for t in raw:
        tl = t.lower()
        grp, inc = _tag_group(t, pfx), False
        if grp == "sm":
            if tl.endswith(_CC):
                base = t[:-len(_CC)]
                if base.lower() in have:
                    continue            # shown once, on the plain tag
                t, inc = base, True
            else:
                inc = (tl + _CC) in have
        if data is not None:
            names_, keys, leaf, _c = data.tag_info(t)
            ok = bool(keys) and keys[-1] in data.meta
        else:
            segs = t.split("::")
            leaf = _id_leaf(segs)
            names_ = [_lab(x) for x in (segs[:-1] if leaf else segs)]
            keys, ok = [], False
        if not names_:
            continue
        d = {"path": names_, "keys": keys if ok else [], "id": leaf, "color": _tag_color(t), "grp": grp}
        if grp == "sm":
            d.update(raw=t, inc=inc, depth=len(pfx.split("::")) - 1)
        tags.append(d)
    return {
        "id": cid, "nid": note.id, "deck": col.decks.name(c.odid or c.did), "st": st, "prev": prev,
        "front": _clean_html(front), "back": _clean_html(back), "extra": _clean_html(vals[xi]) if xi is not None else "",
        "frontName": names[fi], "backName": (names[bi] if bi is not None else tx("Answer")),
        "others": others, "flag": c.user_flag() if hasattr(c, "user_flag") else (c.flags & 7),
        "stats": {"recall": recall, "stab": (None if stab is None else (round(stab) if stab >= 1 else "<1")),
                  "next": "–" if st == "s" else due, "reviews": reviews, "lapses": lapses},
        "hist": hist, "tags": tags,
        "fields": [[names[i], vals[i]] for i in range(len(vals))], "cloze": is_cloze,
    }


# ──────────────────────────────────────────────────────────────
# Window
# ──────────────────────────────────────────────────────────────
def _alive(w) -> bool:
    try:
        from . import day_view
        return day_view._alive(w)
    except Exception:
        return w is not None


def _night() -> bool:
    try:
        from aqt.theme import theme_manager
        return bool(theme_manager.night_mode)
    except Exception:
        return False


def _mode() -> str:
    """The browser's own light/dark setting: "auto" follows Anki."""
    _ensure_setup()
    try:
        m = (_get_config() or {}).get("eb_mode", "auto")
    except Exception:
        m = "auto"
    return m if m in ("light", "dark") else "auto"


def _eb_night() -> bool:
    m = _mode()
    return _night() if m == "auto" else m == "dark"


def tagger_on(cfg: dict = None) -> bool:
    """Settings → Elemental Browser → Suggest tags (off until turned on)."""
    if cfg is None:
        _ensure_setup()
        cfg = _get_config() or {}
    return bool(cfg.get("eb_tagger"))


def tag_base_setting(cfg: dict = None) -> str:
    """The parent tag suggestions come from (whether or not they're on)."""
    if cfg is None:
        _ensure_setup()
        cfg = _get_config() or {}
    return str(cfg.get("eb_tag_base") or "").strip().strip(":")


def tag_parents(col, limit: int = 200) -> list:
    """Tags that have subtags, the ones with the most under them first (for the From list)."""
    under = {}
    for t in col.tags.all():
        segs = t.split("::")
        for i in range(1, min(len(segs), 4)):
            k = "::".join(segs[:i])
            under[k] = under.get(k, 0) + 1
    return [k for k, _n in sorted(under.items(), key=lambda x: (-x[1], x[0].lower()))][:limit]


def _tag_base():
    """The parent tag of the tag suggestions, when they're on: its tags get their own group,
    and cards that have one get marked."""
    if not tagger_on():
        return None
    return tag_base_setting() or None


Z_MIN, Z_MAX, Z_DEFAULT = 3.5, 6.0, 4.75     # the strictness slider (standard deviations above a slide's average match)


def _slides_z() -> float:
    try:
        return max(Z_MIN, min(Z_MAX, float((_get_config() or {}).get("eb_slides_z", Z_DEFAULT))))
    except Exception:
        return Z_DEFAULT


def _slides_ok() -> bool:
    """Lecture slides need AI search set up."""
    try:
        from . import ai_search
        return ai_search.installed() and not ai_search.is_ios()
    except Exception:
        return False


def _tag_base_prefix():
    base = _tag_base()
    return (base.lower() + "::") if base else None


_CC = "::class-content"
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\U0001F1E6-\U0001F1FF]")


def _tag_group(tag: str, pfx) -> str:
    """The card panel's tag groups: "sm" the tag suggestions' parent tag, "ak" AnKing, "o" the rest."""
    if pfx and tag.lower().startswith(pfx) and not _EMOJI.search(tag.split("::")[-1]):
        return "sm"
    return "ak" if tag.startswith("#AK_") else "o"


def _tag_cc() -> bool:
    """The tags under the parent use the "::Class-Content" marker (the In-Class buttons)."""
    pfx = _tag_base_prefix()
    if not pfx:
        return False
    try:
        return any(t.lower().startswith(pfx) and t.lower().endswith(_CC) for t in mw.col.tags.all())
    except Exception:
        return False


def _tagger():
    """Tag suggestions (ai_tagger.py), when they're on and AI search is set up; else None."""
    if not _tag_base():
        return None
    from . import ai_search, ai_tagger
    return ai_tagger if ai_search.installed() else None


def _warm_tagger() -> None:
    from . import ai_tagger
    if _tagger() is ai_tagger:
        ai_tagger.warm(_tag_base())


def _ai_info() -> dict:
    """The built-in AI search's status, plus the page's AI settings."""
    from . import ai_search
    s = ai_search.status()
    if s.get("state") in ("ready", "index", "error"):
        s["mb"] = ai_search.disk_mb()
    s.update(skip=ai_search.skip_decks(), ok=ai_search.supported(),
             installed=ai_search.installed(), tagOK=_tagger() is not None)
    if not s["installed"]:
        try:
            s["notes"] = mw.col.db.scalar("select count() from notes")  # for the size and time guess in the offer
        except Exception:
            pass
    return s


def _prefs() -> dict:
    try:
        p = (_get_config() or {}).get("eb_prefs") or {}
        return p if isinstance(p, dict) else {}
    except Exception:
        return {}


class BrowserWindow(QDialog):
    def __init__(self, parent, tour=False, cards=None):
        super().__init__(parent)
        self.setWindowTitle(tx("Elemental Browser (beta)"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        night = _eb_night()
        self._paint_bg(night)
        try:
            from . import brand
            self.setWindowIcon(brand.icon((_get_config() or {}).get("base_color", "#8e44ad"), night))
        except Exception:
            pass
        self.resize(1320, 860)
        from . import browser_phone, touch
        self._edges = browser_phone.edges if browser_phone.take(self) else None
        try:
            from aqt.utils import restoreGeom
            if not self._edges:     # there it fills the screen
                restoreGeom(self, "elementalBrowser")
        except Exception:
            pass
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.web = AnkiWebView(self, title="elemental browser")
        self.web.set_bridge_command(self._on_cmd, self)
        lay.addWidget(self.web)
        self._last = None           # the last query from the page
        self._early = None          # the first cards, read while the page loads (_read_ahead)
        self._ai = {}               # AI search text -> card ids, best first
        self._ai_wait = {}          # search text -> queries waiting for its results
        self._lec = None            # the open lecture's slides and their matches (slides.py)
        self._lec_z = _slides_z()   # how close a card must be to its slide (the page's strictness)
        self._lec_ids = []
        self.table = _TableShim(self)   # AnkiHub's protect / reset call browser.table.reset() when done
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.setInterval(150)
        qconnect(self._refresh.timeout, self._requery)
        from . import elemental_browser_page
        key = theme_key()
        from . import ai_search
        ai_search.listen(self._ai_status)
        init = {"prefs": _prefs(), "ai": ai_search.supported(), "aiB": _ai_info(), "aiTags": bool(_tag_base()), "tagBase": _tag_base(), "tagCC": _tag_cc(), "slides": _slides_ok(), "ankihub": _ankihub() is not None, "uw": bool(mw.col) and uw_available(mw.col, fresh=True),
                "night": night, "mode": _mode(), "theme": key, "tokens": theme_tokens(key, night),
                "themes": theme_list(night), "tour": tour, "open": cards,
                "edges": self._edges(self) if self._edges else None}
        html_ = lang.page(elemental_browser_page.PAGE).replace("__INIT__", json.dumps(init).replace("</", "<\\/"))
        # The page is served from Anki's "_anki/legacyPageData" address, where a card's
        # <img src="paste-1.jpg"> would point into _anki/. Media lives at the server's root.
        try:
            html_ = html_.replace("<head>", f'<head><base href="{mw.serverURL()}">', 1)
        except Exception:
            pass
        if self._edges or touch.phone():
            html_ = html_.replace("</head>", touch.NO_ZOOM + "</head>", 1)
        self.web.setHtml(html_)
        self._watch_drops()
        # AI work (index update, tag suggestions) waits for the first cards, and for any tour
        # to close: it takes the CPU the tour's animation needs
        self._tut, self._tut_gen, self._held, self._warm_set = False, 0, set(), False
        self._read_ahead(str((cards or _prefs()).get("deck") or "all"), not cards)     # last: it keeps the collection busy

    def _paint_bg(self, night: bool) -> None:
        tok = theme_tokens(theme_key(), night)
        bg = tok["panel"] if tok else ("#0e1013" if night else "#ffffff")
        self.setStyleSheet(f"QDialog {{ background: {bg}; }}")

    def retheme(self) -> None:
        night = _eb_night()
        key = theme_key()
        self._paint_bg(night)
        self._js("theme", {"key": key, "night": night, "mode": _mode(), "tokens": theme_tokens(key, night),
                           "themes": theme_list(night)})

    def _c_mode(self, m):
        m = str(m or "")
        if m not in ("auto", "light", "dark"):
            return
        if _write_config is not None:
            cfg = _get_config()
            cfg["eb_mode"] = m
            _write_config(cfg, clear_caches=False)
        self.retheme()

    def _c_theme(self, key):
        key = str(key or "")
        if key != "elemental" and key not in _families:
            return
        if _write_config is not None:
            cfg = _get_config()
            cfg["eb_theme"] = key
            _write_config(cfg, clear_caches=False)
        self.retheme()

    # Esc clears the page's selection; it never closes the window
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            return
        super().keyPressEvent(e)

    def closeEvent(self, e):
        try:
            self._tut = False
            if "index" in self._held:      # paused for a tour: carry on
                self._held = {"index"}
                self._release()
            self._held = set()
        except Exception:
            pass
        try:
            from aqt.utils import saveGeom
            saveGeom(self, "elementalBrowser")
        except Exception:
            pass
        _let_go_soon()
        try:
            from . import ai_search
            ai_search.unlisten(self._ai_status)
        except Exception:
            pass
        super().closeEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._edges_moved()

    def showEvent(self, e):
        super().showEvent(e)
        self._edges_moved()

    def _edges_moved(self) -> None:
        """A phone was turned, or went in or out of full screen since the last time. The edges can
        come a little later than the size."""
        if self._edges:
            for ms in (0, 400):
                QTimer.singleShot(ms, self._send_edges)

    def _send_edges(self) -> None:
        try:
            self._js("edges", self._edges(self))
        except Exception:       # closed meanwhile
            pass

    def _c_close(self, _p) -> None:
        QTimer.singleShot(0, self.close)

    def _js(self, fn: str, payload) -> None:
        self.web.eval(f"window.EB && EB.{fn}({json.dumps(payload)});")

    def toast(self, msg: str, undo: bool = True, act: dict | None = None) -> None:
        self.web.eval(f"window.EB && EB.toast({json.dumps(msg)}, {json.dumps(undo)}, {json.dumps(act)});")

    # queries run off the main thread with Anki's collection
    def _run_query(self, st: dict) -> None:
        from aqt.operations import QueryOp
        global _mark_pfx
        self._last = st
        _mark_pfx = _tag_base_prefix()

        def ok(d):
            if _alive(self):
                self._js("data", d)
                self._warm_soon()

        def failed(err):
            if _alive(self):
                self._js("data", {"seq": st.get("seq"), "fatal": str(err)})
                self._warm_soon()

        early, self._early = self._early, None
        if early is not None and st.get("first") and first_ok(st) \
                and all((st.get(k) or "") == (v or "") for k, v in early["want"].items()):
            early["st"] = st                # opening: the first cards are ready, or on their way
            st["first"] = False
            self._show_early(early)

        def op(col):
            try:
                d = first_page(col, st)
                if d is not None:
                    mw.taskman.run_on_main(lambda: self._first(d))
            except Exception:
                pass                        # they come with the rest
            return query(col, st)

        QueryOp(parent=self, op=op, success=ok).failure(failed).run_in_background()

    def _first(self, d: dict) -> None:
        if _alive(self) and self._last and self._last.get("seq") == d["seq"]:
            self._js("data", d)

    def _read_ahead(self, deck: str, plain: bool) -> None:
        """Opening: read the first cards, then the deck, while the page itself is still loading."""
        from aqt.operations import QueryOp
        p = _prefs()
        early = self._early = {"st": None, "d": None, "want": {
            "deck": deck, "sort": p.get("sort") or "due", "rev": bool(p.get("rev")), "tsrc": p.get("tsrc") or "", "first": plain}}

        def got(d):
            early["d"] = d
            if _alive(self):
                self._show_early(early)

        def op(col):
            try:
                d = first_page(col, early["want"])
                if d is not None:
                    mw.taskman.run_on_main(lambda: got(d))
            except Exception:
                pass
            _warm(col, deck)
        QueryOp(parent=self, op=op, success=lambda _: None).failure(lambda e: None).run_in_background()

    def _show_early(self, early: dict) -> None:
        st, d = early["st"], early["d"]
        if st is not None and d is not None and st is self._last:
            early["d"] = None
            self._js("data", dict(d, seq=st.get("seq")))

    def _warm_soon(self) -> None:
        if self._warm_set:
            return
        self._warm_set = True
        QTimer.singleShot(2500, lambda: _alive(self) and self._ai_work("index"))
        QTimer.singleShot(5000, lambda: _alive(self) and self._ai_work("tagger"))     # the first suggestion is then ready at once

    def _ai_work(self, what: str) -> None:
        if self._tut:
            self._held.add(what)
            return
        from . import ai_search
        if what == "index":
            t = ai_search._idx_thread
            if t is not None and t.is_alive() and ai_search._stop.is_set():      # still winding down from a pause
                QTimer.singleShot(1000, lambda: _alive(self) and self._ai_work("index"))
                return
            ai_search.browser_opened()
        else:
            _warm_tagger()

    def _c_tagwait(self, _p):      # "Not now" on the tag-suggestion notice: try again next time
        from . import ai_tagger
        ai_tagger.stop_warm()

    def _c_tut(self, p):      # a tour or tip opened (1) or closed (0)
        from . import ai_search
        on = str(p) == "1"
        self._tut_gen += 1
        if on and not self._tut:
            t = ai_search._idx_thread
            if t is not None and t.is_alive():      # indexing pauses and picks up after
                ai_search.stop_indexing()
                self._held.add("index")
        self._tut = on
        if not on:
            g = self._tut_gen
            QTimer.singleShot(2000, lambda: _alive(self) and g == self._tut_gen and not self._tut and self._release())

    def _release(self) -> None:
        held, self._held = self._held, set()
        for what in ("index", "tagger"):
            if what in held:
                self._ai_work(what)

    def _requery(self) -> None:
        self.web.eval("window.EB && EB.refresh();")

    def refresh_soon(self) -> None:
        # In the background (say, while typing in Anki's own editor) every save would re-read
        # the deck and hold the collection; wait until this window is in front again.
        if not self.isActiveWindow():
            self._pending = True
            return
        self._refresh.start()

    def changeEvent(self, e):
        super().changeEvent(e)
        try:
            if e.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and getattr(self, "_pending", False):
                self._pending = False
                self._refresh.start()
        except Exception:
            pass

    def _card(self, cid: int) -> None:
        from aqt.operations import QueryOp

        def ok(d):
            if _alive(self):
                self._js("card", d)
        QueryOp(parent=self, op=lambda col: card_detail(col, cid), success=ok).failure(lambda e: None).run_in_background()

    def _on_cmd(self, cmd: str):
        try:
            kind, _, arg = cmd.partition(":")[2].partition(":")
            if not cmd.startswith("eb:"):
                return None
            payload = json.loads(arg) if arg and arg[0] in "[{" else arg
            getattr(self, "_c_" + kind, lambda p: None)(payload)
        except Exception:
            import traceback
            traceback.print_exc()
        return None

    # ---- commands from the page ----
    def _c_copy(self, p):         # "Copy IDs": the UWorld questions that have no cards
        if isinstance(p, str) and p:
            mw.app.clipboard().setText(p)
            self.toast(tx("Copied"), undo=False)

    def _c_device(self, p):       # what WebKit says: an iPhone or iPad turns AI search off
        from . import ai_search
        ai_search.set_ios(bool((p or {}).get("ios")))

    def _c_query(self, st):
        q = (st.get("q") or "").strip()
        if st.get("lec"):      # a lecture's cards: they become the search; filters still apply
            ok = self._lec and st["lec"] == self._lec["key"]
            st["ids"] = list(self._lec_ids) if ok else []
            st.pop("sim", None)
            self._run_query(st)
            return
        if st.get("set"):      # cards opened from elsewhere in Elemental (open_cards)
            st["ids"] = list(_set["ids"]) if _set and st["set"] == _set["key"] else []
            st.pop("sim", None)
            self._run_query(st)
            return
        ids = uw_ids(q) if q else None
        if ids and (len(ids) > 1 or st.get("uw")) and uw_available(mw.col):
            self._run_query(st)     # pasted UWorld IDs: found by tag, even with AI search on
            return
        if st.get("ai") and q:
            if q not in self._ai:
                self._ai_search(q, st)
                return
            st["ids"] = self._ai[q]
        self._run_query(st)

    # AI search: its ranked cards become the search; filters still apply on top
    def _ai_search(self, q: str, st: dict) -> None:
        waiting = self._ai_wait.get(q)
        if waiting is not None:
            waiting.append(st)
            return
        from . import ai_search
        api = ai_search if ai_search.installed() else None
        if api is None:
            st.update(ids=[], aiError=tx("AI search isn't set up yet."))
            self._run_query(st)
            return
        self._ai_wait[q] = [st]

        def got(status, res):
            if not _alive(self):
                return
            if status == "loading":
                self._js("aiLoading", {"seq": st.get("seq")})
                return
            for s in self._ai_wait.pop(q, []):
                if status == "ok":
                    s["ids"] = res
                else:
                    s.update(ids=[], aiError=str(res))
                self._run_query(s)
            if status == "ok":
                if len(self._ai) >= 20:
                    self._ai.pop(next(iter(self._ai)))
                self._ai[q] = res
        api.search(q, got)

    # ---- built-in AI search: download, indexing and settings ----
    def _ai_status(self, _s=None) -> None:
        if _alive(self):
            self._js("aiStatus", _ai_info())

    def _c_ai(self, p):
        from . import ai_search
        if not isinstance(p, dict):
            return
        do = p.get("do")
        if do == "install":
            if p.get("model") in ai_search.MODELS:
                ai_search.save_settings(model=p["model"])
            ai_search.install(p.get("model") if p.get("model") in ai_search.MODELS else None)
        elif do == "cancel":
            ai_search.cancel_install()
        elif do == "pcancel":
            ai_search.cancel_pending()
        elif do == "retry":
            ai_search.start_indexing() if ai_search.installed() else ai_search.install()
        elif do == "pause":
            ai_search.pause()
        elif do == "resume":
            ai_search.resume()
        elif do == "remove":
            ai_search.remove()
            self._ai.clear()
        elif do == "reindex":
            ai_search.reindex()
            self._ai.clear()
        elif do == "model" and p.get("v") in ai_search.MODELS:
            ai_search.set_model(p["v"])
            self._ai.clear()
        elif do == "skip" and isinstance(p.get("v"), list):
            ai_search.save_settings(skip=[int(d) for d in p["v"] if str(d).isdigit()][:200])
            self._ai.clear()
        self._ai_status()

    def _c_rows(self, p):
        from aqt.operations import QueryOp
        seq, offset = p.get("seq"), int(p.get("offset") or 0)

        def ok(rows):
            if _alive(self):
                self._js("rows", {"seq": seq, "offset": offset, "rows": rows})
        QueryOp(parent=self, op=lambda col: rows_page(col, offset), success=ok).failure(lambda e: None).run_in_background()

    # ---- tag colors: right-click a tag for the page's color popover (see tag_colors.py) ----
    def _tag_raw(self, p):
        key = str((p or {}).get("key") or "")
        d = _cache["data"]
        meta = d.meta.get(key) if d is not None else None
        return (key, meta[0], meta[1]) if meta else (key, None, None)

    def _c_tagmenu(self, p):
        from . import tag_colors
        key, raw, name = self._tag_raw(p)
        if raw is None:
            return
        got = tag_colors.color_of(raw)
        src = tag_colors.source_of(raw)
        self._js("tagColor", {
            "key": key, "name": name, "color": got[0] if got else None,
            "own": bool(got and got[1]), "srcName": _lab(src.split("::")[-1]) if src and not (got and got[1]) else None,
            "presets": [list(x) for x in tag_colors.PRESETS], "raw": raw, "n": _tag_note_count(raw)})

    def _c_tagcolor(self, p):
        from . import tag_colors
        _key, raw, _name = self._tag_raw(p)
        if raw is None:
            return
        color = p.get("color")
        if color is not None and not (isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color)):
            return
        if color is None and p.get("inherited"):
            raw = tag_colors.source_of(raw)        # clear the parent's color it takes
            if raw is None:
                return
        tag_colors._set(raw, color, self)

    def _c_tagpick(self, p):
        from . import tag_colors
        _key, raw, _name = self._tag_raw(p)
        if raw is not None:
            QTimer.singleShot(0, lambda: _alive(self) and tag_colors._pick(raw, self))

    def _c_card(self, arg):
        if str(arg).isdigit():
            self._card(int(arg))

    def _c_sscount(self, p):
        """How many cards each saved search has now (only searches in the deck already loaded)."""
        from aqt.operations import QueryOp
        if not isinstance(p, dict):
            return
        specs = [s for s in (p.get("specs") or [])[:30] if isinstance(s, dict)]
        keep = ("deck", "view", "tag", "more", "q", "status", "uw")

        def op(col):
            out = {}
            for s in specs:
                try:
                    st = {k: s.get(k) for k in keep}
                    st["countOnly"] = True
                    out[str(s.get("i"))] = query(col, st)["total"]
                except Exception:
                    pass
            return out

        def ok(n):
            if _alive(self):
                self._js("ssCounts", {"seq": p.get("seq"), "n": n})
        QueryOp(parent=self, op=op, success=ok).failure(lambda e: None).run_in_background()

    def _c_prefs(self, p):
        if _write_config is None or not isinstance(p, dict):
            return
        cfg = _get_config()
        cfg["eb_prefs"] = p
        _write_config(cfg, clear_caches=False)

    def _ids(self, p) -> list:
        return [int(x) for x in (p.get("ids") or []) if str(x).isdigit()]

    def _c_susp(self, p):
        self._suspend(self._ids(p), bool(p.get("on")))

    def _c_tagfind(self, p):
        data = _cache["data"]       # (no lock: a deck may be being read)
        q = str(p.get("q") or "")[:80]
        self._js("tagFind", {"q": q, "items": data.find_tags(q) if data is not None else []})

    def _c_allids(self, p):
        self._js("allIds", {"seq": p.get("seq"), "ids": last_ids()})

    def _c_suspall(self, p):
        on = bool(p.get("on"))
        ids = last_ids()
        if not ids:
            return
        # only the cards that change
        susp = set(mw.col.db.list(f"select id from cards where queue = -1 and id in ({','.join(map(str, ids))})"))
        self._suspend([i for i in ids if (i in susp) != on], on)

    def _suspend(self, ids: list, on: bool):
        if not ids:
            return
        from aqt.operations.scheduling import suspend_cards, unsuspend_cards
        n = len(ids)
        invalidate(False, ids)
        op = (suspend_cards if on else unsuspend_cards)(parent=self, card_ids=ids)
        self._go(op.success(lambda _: self.toast(
            txn(n, "Suspended {n} card", "Suspended {n} cards") if on else txn(n, "Unsuspended {n} card", "Unsuspended {n} cards"))))

    def _go(self, op) -> None:
        """Run one of Anki's operations as this window's, so the refresh after it re-reads only the
        cards it said it would change."""
        try:
            op.run_in_background(initiator=self)
        except TypeError:
            op.run_in_background()

    def _c_flag(self, p):
        ids = self._ids(p)
        if not ids:
            return
        from aqt.operations.card import set_card_flag
        flag = int(p.get("flag") or 0)
        n = len(ids)
        invalidate(False, ids)
        self._go(set_card_flag(parent=self, card_ids=ids, flag=flag).success(
            lambda _: self.toast(
                txn(n, "Flagged {n} card", "Flagged {n} cards") if flag else txn(n, "Unflagged {n} card", "Unflagged {n} cards"))))

    def _c_addtag(self, p):
        ids = self._ids(p)
        tag = re.sub(r"\s+", "_", (p.get("tag") or "").strip()).replace("›", "::")
        tag = re.sub(r"_*::_*", "::", tag)
        if not ids or not tag:
            return
        from aqt.operations.tag import add_tags_to_notes
        nids = mw.col.db.list(f"select distinct nid from cards where id in ({','.join(map(str, ids))})")
        self._own_tags = set(getattr(self, "_own_tags", None) or ()) | set(nids)
        self._go(add_tags_to_notes(parent=self, note_ids=nids, space_separated_tags=tag).success(
            lambda _: self.toast(txn(len(nids), "Tagged {n} note {tag}", "Tagged {n} notes {tag}", tag=tag), act=_ah_offer(nids, tag))))

    # ---- lecture slides: each slide's closest cards ----
    def _c_slides(self, p):
        if not isinstance(p, dict) or not _slides_ok():
            return
        from . import slides
        act = p.get("act")
        if act == "pick":
            self._pick_slides()
        elif act == "open" and re.fullmatch(r"[0-9a-f]{16}", str(p.get("key") or "")):
            self._open_slides(key=p["key"])
        elif act == "recent":
            self._js("slidesRecent", slides.recent())
        elif act == "forget" and re.fullmatch(r"[0-9a-f]{16}", str(p.get("key") or "")):
            slides.forget(p["key"])
            self._js("slidesRecent", slides.recent())
        elif act == "z" and isinstance(p.get("v"), (int, float)):
            self._lec_z = max(Z_MIN, min(Z_MAX, float(p["v"])))
            if _write_config is not None:
                cfg = _get_config()
                cfg["eb_slides_z"] = self._lec_z
                _write_config(cfg, clear_caches=False)
            if self._lec:
                self._send_lecture()
        elif act == "clear":
            self._lec, self._lec_ids = None, []
        elif act == "pic" and self._lec:
            i, key = int(p.get("i") or 0), self._lec["key"]
            lec = self._lec
            if not (0 <= i < len(lec["slides"])) or lec.get("kind") != "pdf":
                return
            cache = lec.setdefault("_pics", {})
            if i in cache:
                self._js("slidePic", {"key": key, "i": i, "uri": cache[i]})
                return

            def got(uri):
                if uri:
                    cache[i] = uri
                if _alive(self):
                    self._js("slidePic", {"key": key, "i": i, "uri": uri})
            slides.picture(lec.get("path"), lec["slides"][i]["page"], got)
        elif act == "hl" and self._lec:
            # the line(s) of a page the card in the panel is about
            lec, key = self._lec, self._lec["key"]
            try:
                i, cid = int(p.get("i")), int(p.get("cid"))
                nid = mw.col.get_card(cid).nid
            except Exception:
                return
            if not (0 <= i < len(lec["slides"])) or lec.get("kind") != "pdf":
                return

            def lit(boxes):
                if _alive(self):
                    self._js("slideHL", {"key": key, "i": i, "cid": cid, "boxes": boxes})
            slides.highlight(lec.get("path"), lec["slides"][i]["page"], nid, lit)

    def _pick_slides(self):
        from aqt.qt import QFileDialog
        cfg = _get_config() or {}
        start = cfg.get("eb_slides_dir") or ""
        path, _ = QFileDialog.getOpenFileName(self, tx("Search by file"), start, tx("PDF or PowerPoint") + " (*.pdf *.pptx)")
        if not path:
            return
        if _write_config is not None:
            import os
            cfg["eb_slides_dir"] = os.path.dirname(path)
            _write_config(cfg, clear_caches=False)
        self._open_slides(path=path)

    def _open_slides(self, path: str = None, key: str = None):
        from . import slides
        if getattr(self, "_lec_busy", False):
            return
        self._lec_busy = True

        def prog(text):
            if _alive(self):
                self._js("slidesBusy", {"text": text})

        def done(lec, err):
            self._lec_busy = False
            if not _alive(self):
                return
            if err:
                self._js("slidesBusy", {"error": err})
                return
            self._lec = lec
            self._send_lecture(new=True)
        slides.open_lecture(path=path, key=key, progress=prog, done=done)

    def _send_lecture(self, new: bool = False):
        """Each slide's close cards, a card only under the slide it matches best; skipped decks left out."""
        lec, zmin = self._lec, self._lec_z
        best = {}
        for j, m in enumerate(lec.get("matches") or []):
            for nid, sc, *z in m:
                if (z[0] if z else 99) < zmin:
                    continue
                if nid not in best or sc > best[nid][1]:
                    best[nid] = (j, sc)
        skip = set()
        try:
            from . import ai_search
            for did in ai_search.skip_decks():
                skip.update(int(x) for x in mw.col.decks.deck_and_child_ids(did))
        except Exception:
            pass
        cards = {}
        if best:
            q = f"select id, nid, did, odid from cards where nid in ({','.join(map(str, best))}) order by ord"
            for cid, nid, did, odid in mw.col.db.all(q):
                if (odid or did) not in skip:
                    cards.setdefault(nid, []).append(cid)
        per = [[] for _ in lec["slides"]]
        for nid, (j, sc) in best.items():
            if nid in cards:
                per[j].append((sc, nid))
        groups, ids = [], []
        for j, lst in enumerate(per):
            cids = [c for _, nid in sorted(lst, reverse=True) for c in cards[nid]]
            groups.append({"i": j, "n": j + 1, "page": lec["slides"][j]["page"] + 1, "ids": cids,   # every page, even with no cards
                           "img": (lec.get("thumbs") or [None] * (j + 1))[j],
                           "text": lec["slides"][j]["text"][:90]})
            ids.extend(cids)
        self._lec_ids = ids
        self._js("slides", {"key": lec["key"], "name": lec["name"], "kind": lec.get("kind"), "z": zmin, "zmin": Z_MIN, "zmax": Z_MAX,
                            "groups": groups, "total": len(ids), "new": new, "tag": self._lecture_tag(best)})

    def _lecture_tag(self, best: dict) -> str:
        """For Tag all: the most common tag from the suggestions' set among the matches."""
        pfx = _tag_base_prefix()
        if not pfx or not best:
            return ""
        count = {}
        for tags in mw.col.db.list(f"select tags from notes where id in ({','.join(map(str, best))})"):
            seen = set()
            for t in tags.split():
                if t.lower().endswith(_CC):
                    t = t[:-len(_CC)]
                if t.lower().startswith(pfx) and t.lower() not in seen:
                    seen.add(t.lower())
                    count[t] = count.get(t, 0) + 1
        if not count:
            return ""
        t, c = max(count.items(), key=lambda x: (x[1], x[0].count("::")))
        return t if c >= max(3, len(best) * 0.15) else ""

    # slides dropped onto the window
    def _watch_drops(self):
        self.setAcceptDrops(True)
        self.web.installEventFilter(self)
        QTimer.singleShot(800, lambda: self.web.focusProxy() and self.web.focusProxy().installEventFilter(self))

    def _drop_path(self, e):
        try:
            md = e.mimeData()
            if md and md.hasUrls():
                for u in md.urls():
                    f = u.toLocalFile()
                    if f.lower().endswith((".pdf", ".pptx")):
                        return f
        except Exception:
            pass
        return None

    def eventFilter(self, obj, e):
        t = e.type()
        if t in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop) and _slides_ok():
            f = self._drop_path(e)
            if f:
                e.acceptProposedAction()
                if t == QEvent.Type.Drop:
                    self._open_slides(path=f)
                return True
        return super().eventFilter(obj, e)

    # a tag from the suggestions' set in the card panel: remove it (with its In-Class copy), or make it In-Class
    def _stanford_tag_op(self, p, remove: bool):
        pfx = _tag_base_prefix()
        nid, tag = p.get("nid"), str(p.get("tag") or "")
        if not pfx or not str(nid).isdigit() or not tag.lower().startswith(pfx):
            return
        try:
            note = mw.col.get_note(int(nid))
        except Exception:
            return
        base = tag[:-len(_CC)] if tag.lower().endswith(_CC) else tag
        cc = base + "::Class-Content"
        before = list(note.tags)
        if remove:
            drop = {base.lower(), cc.lower()}
            note.tags = [t for t in note.tags if t.lower() not in drop]
        elif cc.lower() not in {t.lower() for t in note.tags}:
            note.tags = note.tags + [cc]
        if note.tags == before:
            return
        from aqt.operations.note import update_note
        name = re.sub(r"\s+", " ", _lab(base.split("::")[-1]).replace("-", " ")).strip()

        def ok(_):
            if remove:
                from . import ai_tagger
                ai_tagger.tags_removed()
            self.toast(tx("Removed {name}", name=name) if remove else tx("In-Class: {name}", name=name))
        self._own_tags = set(getattr(self, "_own_tags", None) or ()) | {note.id}
        self._go(update_note(parent=self, note=note).success(ok))

    def _c_tagrm(self, p):
        self._stanford_tag_op(p, True)

    def _c_tagin(self, p):
        self._stanford_tag_op(p, False)

    # tag suggestions for the card in the panel
    def _c_suggest(self, p):
        cid = int(p.get("cid") or 0)
        t, base = _tagger(), _tag_base()
        if not cid or t is None:
            return
        if not p.get("start") and not t.predict_ready(base):
            self._js("sugg", {"cid": cid, "state": "idle"})
            return

        def got(status, res):
            if not _alive(self):
                return
            if status == "loading":
                self._js("sugg", {"cid": cid, "state": "loading"})
            elif status == "error":
                self._js("sugg", {"cid": cid, "state": "error", "msg": str(res)})
            elif not res:
                self._js("sugg", {"cid": cid, "state": "none"})
            else:
                self._js("sugg", {"cid": cid, "state": "ok", "path": res["path"], "tag": res.get("tag") or "",
                                  "confidence": res.get("confidence") or 0, "stopped": bool(res.get("stopped"))})
        skip = [[str(v) for v in x] for x in (p.get("skip") or []) if isinstance(x, list) and x]
        lock = [str(v) for v in p.get("lock")] if isinstance(p.get("lock"), list) else None
        t.predict(base, cid, got, skip=skip, lock=lock)

    # one tag suggestion for a lecture's cards (the slides' Tag button)
    def _c_slidesugg(self, p):
        gid = str(p.get("gid") or "")
        t, base = _tagger(), _tag_base()
        if not gid or t is None or not self._lec:
            return
        ids = list(self._lec_ids)       # the whole lecture votes, so every slide gets the lecture's tag

        def got(status, res):
            if not _alive(self):
                return
            if status == "loading":
                self._js("sugg", {"cid": gid, "state": "loading"})
            elif status == "error":
                self._js("sugg", {"cid": gid, "state": "error", "msg": str(res)})
            elif not res:
                self._js("sugg", {"cid": gid, "state": "none"})
            else:
                self._js("sugg", {"cid": gid, "state": "ok", "path": res["path"], "tag": res.get("tag") or "",
                                  "confidence": res.get("confidence") or 0, "stopped": False})
        skip = [[str(v) for v in x] for x in (p.get("skip") or []) if isinstance(x, list) and x]
        t.predict_group(base, ids, got, skip=skip)

    def _c_lectures(self, _p):
        base = _tag_base()
        if not base:
            self._js("lectures", {"list": [], "cc": False})
            return
        from aqt.operations import QueryOp
        from . import ai_tagger

        def ok(d):
            if _alive(self):
                self._js("lectures", d)
        QueryOp(parent=self, op=lambda col: ai_tagger.tag_tree(col, base), success=ok).failure(
            lambda e: self._js("lectures", {"list": [], "cc": False})).run_in_background()

    def _c_aitag(self, p):
        ids = self._ids(p)
        tag = re.sub(r"\s+", "-", (p.get("tag") or "").strip())
        base = _tag_base()
        if not ids or not tag or not base or not tag.lower().startswith(base.lower() + "::"):
            return
        from aqt.operations import CollectionOp
        from . import ai_tagger
        out = {}

        def ok(_):
            ai_tagger.learn(base, ids)
            n, u = out.get("notes", 0), out.get("unsuspended", 0)
            self.toast(txn(n, "Tagged {n} note", "Tagged {n} notes") + (tx(", unsuspended {n}", n=u) if u else ""), act=_ah_offer(nids, tag))
        nids = mw.col.db.list(f"select distinct nid from cards where id in ({','.join(map(str, ids))})")
        self._own_tags = set(getattr(self, "_own_tags", None) or ()) | set(nids)
        self._go(CollectionOp(parent=self, op=lambda col: ai_tagger.tag_op(col, ids, tag, out)).success(ok))

    def _c_move(self, p):
        ids = self._ids(p)
        did = str(p.get("did") or "")
        if not ids or not did.isdigit():
            return
        from aqt.operations.card import set_card_deck
        name = mw.col.decks.name(int(did))
        invalidate(True)
        set_card_deck(parent=self, card_ids=ids, deck_id=int(did)).success(
            lambda _: self.toast(txn(len(ids), "Moved {n} card to {name}", "Moved {n} cards to {name}", name=name))).run_in_background()

    def _c_reset(self, p):
        ids = self._ids(p)
        if not ids:
            return
        from aqt.operations import CollectionOp

        def op(col):
            return col.sched.schedule_cards_as_new(ids, restore_position=True, reset_counts=False)
        invalidate(False, ids)
        self._go(CollectionOp(parent=self, op=op).success(
            lambda _: self.toast(txn(len(ids), "Reset {n} card to new", "Reset {n} cards to new"))))

    def _c_edit(self, p):
        ids = self._ids(p)
        if ids:
            from aqt import dialogs
            browser = dialogs.open("Browser", mw)
            browser.search_for(f"cid:{','.join(map(str, ids))}")

    def _c_save(self, p):
        """Field edits from the card panel: one undoable note update, then just that note's rows
        and the panel are read again (the tag tree stays as it is)."""
        try:
            nid, cid = int(p.get("nid")), int(p.get("cid"))
            note = mw.col.get_note(nid)
        except Exception:
            return
        changed = False
        for k, v in (p.get("fields") or {}).items():
            i = int(k)
            if 0 <= i < len(note.fields) and isinstance(v, str) and note.fields[i] != v:
                note.fields[i] = v
                changed = True
        if not changed:
            self._js("saved", {"nid": nid})
            return
        from aqt.operations.note import update_note
        before = set(note.card_ids())
        invalidate(False, list(before))
        self._own_text = True

        def done(_):
            try:
                if set(mw.col.card_ids_of_note(nid)) != before:     # a new cloze number made a card
                    invalidate(True)
                    self.refresh_soon()
            except Exception:
                pass
            if _alive(self):
                self._js("saved", {"nid": nid})
                self._card(cid)
        self._go(update_note(parent=self, note=note).success(done))

    # ---- right-click a card: its menu's actions (the page draws the menu and the pickers) ----
    def _nids(self, ids) -> list:
        if not ids:
            return []
        return mw.col.db.list(f"select distinct nid from cards where id in ({','.join(map(str, ids))})")

    def _c_cxdecks(self, _p):
        """Every deck a card can move to, empty ones too (the sidebar lists only decks with cards)."""
        try:
            decks = list(mw.col.decks.all_names_and_ids(skip_empty_default=True, include_filtered=False))
        except TypeError:
            decks = [d for d in mw.col.decks.all_names_and_ids() if not mw.col.decks.is_filtered(d.id)]
        decks.sort(key=lambda d: [_natural(p) for p in d.name.split("::")])
        self._js("cxDecks", [{"id": str(d.id), "full": d.name, "name": d.name.split("::")[-1],
                              "depth": d.name.count("::")} for d in decks])

    def _c_cxtagq(self, p):
        """Existing tags for the Add tag field: every word typed must appear in the tag."""
        q = str(p.get("q") or "")[:80]
        words = [w for w in re.split(r"[\s:_\-›]+", q.lower()) if w]
        out = []
        if words:
            now = time.time()
            if not getattr(self, "_tags_at", 0) or now - self._tags_at > 20:
                self._all_tags = mw.col.tags.all()
                self._tags_at = now
            hits = []
            for t in self._all_tags:
                lo = t.lower().replace("_", " ").replace("-", " ")
                if all(w in lo for w in words):
                    leaf = lo.rsplit("::", 1)[-1]
                    hits.append((0 if words[-1] in leaf else 1, len(t), t))
            hits.sort()
            out = [h[2] for h in hits[:12]]
        self._js("cxTags", {"q": q, "items": out})

    def _c_cxtagson(self, p):
        """The tags on these cards' notes, with how many of the notes have each."""
        nids = self._nids(self._ids(p))
        count = {}
        for chunk in range(0, len(nids), 2000):
            part = nids[chunk:chunk + 2000]
            for tags in mw.col.db.list(f"select tags from notes where id in ({','.join(map(str, part))})"):
                for t in set(tags.split()):
                    count[t] = count.get(t, 0) + 1
        items = sorted(count.items(), key=lambda x: (-x[1], x[0].lower()))[:400]
        self._js("cxOn", {"n": len(nids), "items": items})

    def _c_rmtag(self, p):
        ids, tag = self._ids(p), str(p.get("tag") or "").strip()
        if not ids or not tag or " " in tag:
            return
        from aqt.operations.tag import remove_tags_from_notes
        nids = self._nids(ids)
        self._tags_at = 0
        self._own_tags = set(getattr(self, "_own_tags", None) or ()) | set(nids)
        leaf = _lab(tag.split("::")[-1])
        self._go(remove_tags_from_notes(parent=self, note_ids=nids, space_separated_tags=tag).success(
            lambda out: self.toast(txn(getattr(out, "count", len(nids)), "Removed {tag} from {n} note", "Removed {tag} from {n} notes", tag=leaf))))

    def _c_cxreset(self, p):
        ids = self._ids(p)
        if not ids:
            return
        from aqt.utils import askUser
        n = len(ids)
        if askUser(txn(n, "Reset {n} card to new? Review history is kept.", "Reset {n} cards to new? Review history is kept."),
                   parent=self, title=tx("Reset")):
            self._c_reset({"ids": ids})

    def _c_anki(self, p):
        """Anki's own windows, opened on these cards."""
        ids, act = self._ids(p), p.get("act")
        if not ids:
            return
        try:
            if act == "due":
                from aqt.operations.scheduling import set_due_date_dialog
                try:
                    from anki.collection import Config
                    key = Config.String.SET_DUE_BROWSER
                except Exception:
                    key = None
                op = set_due_date_dialog(parent=self, card_ids=ids, config_key=key)
                if op is not None:
                    invalidate(False, ids)
                    self._go(op)
            elif act == "replace":
                from aqt.browser.find_and_replace import FindAndReplaceDialog
                FindAndReplaceDialog(self, mw=mw, note_ids=self._nids(ids))
            elif act == "ntype":
                from aqt.changenotetype import change_notetype_dialog
                change_notetype_dialog(parent=self, note_ids=self._nids(ids))
            elif act == "info":
                from aqt.browser.card_info import CardInfoDialog
                self._card_info = CardInfoDialog(self, mw, mw.col.get_card(ids[0]))
        except Exception as e:
            from aqt.utils import showWarning
            showWarning(tx("Couldn't open that: {error}", error=e), parent=self)

    def _c_ankihub(self, p):
        """AnkiHub's own windows, opened on these cards' notes, as its menu in Anki's browser does."""
        m = _ankihub()
        if m is None:
            return
        from aqt.utils import showInfo, tooltip
        act = p.get("act")
        nids = [int(x) for x in (p.get("nids") or []) if str(x).isdigit()] or self._nids(self._ids(p))
        if not nids:
            return
        try:
            if act == "suggest":
                m._on_bulk_notes_suggest_action(self, nids)
            elif act == "opt":
                d = m.ankihub_db.anki_nid_to_ah_did_dict(anki_nids=nids)
                if not d:
                    tooltip(tx("These notes aren't from an AnkiHub deck."), parent=self)
                elif len(set(d.values())) > 1:
                    showInfo(tx("Pick notes from one AnkiHub deck at a time."), parent=self)
                else:
                    m.OptionalTagsSuggestionDialog(parent=self, nids=list(d)).exec()
            elif act == "protect":
                m._on_protect_fields_action(self, nids)
            elif act == "reset":
                m._on_reset_local_changes_action(self, nids)
            elif act == "copy":
                ah = m.ankihub_db.ankihub_nid_for_anki_nid(nids[0])
                if not ah:
                    tooltip(tx("This note isn't on AnkiHub."), parent=self)
                else:
                    mw.app.clipboard().setText(str(ah))
                    self.toast(tx("Copied the AnkiHub ID"), undo=False)
        except Exception as e:
            from aqt.utils import showWarning
            showWarning(tx("AnkiHub couldn't open this here ({error}). It still works from Anki's browser.", error=e), parent=self)

    def _ah_changed(self):
        invalidate(True)
        self.refresh_soon()

    # ---- the sidebar tag menu: Rename and Delete ----
    def _c_tagrename(self, p):
        _key, raw, _name = self._tag_raw(p)
        new = re.sub(r"\s+", "_", str(p.get("name") or "").strip()).replace("›", "::")
        new = re.sub(r"_*::_*", "::", new).strip(":")
        if raw is None or not new or new == raw:
            return
        from aqt.operations.tag import rename_tag
        self._tags_at = 0
        self._go(rename_tag(parent=self, current_name=raw, new_name=new).success(
            lambda out: self.toast(txn(getattr(out, "count", 0), "Renamed on {n} notes", "Renamed on {n} notes"))))

    def _c_tagdel(self, p):
        _key, raw, name = self._tag_raw(p)
        if raw is None:
            return
        from aqt.utils import askUser
        n = _tag_note_count(raw)
        if not askUser(txn(n, "Delete the tag “{name}” and its subtags from {n} note?",
                           "Delete the tag “{name}” and its subtags from {n} notes?", name=name), parent=self, title=tx("Delete tag")):
            return
        from aqt.operations.tag import remove_tags_from_all_notes
        self._tags_at = 0
        self._go(remove_tags_from_all_notes(parent=self, space_separated_tags=raw).success(
            lambda out: self.toast(txn(getattr(out, "count", n), "Deleted from {n} notes", "Deleted from {n} notes"))))

    def _c_undo(self, _p):
        try:
            from aqt.operations.collection import undo
            undo(parent=self)
        except Exception:
            mw.undo()


class _TableShim:
    """AnkiHub's browser actions end with browser.table.reset(): here that refreshes the list."""
    def __init__(self, win):
        self._win = win

    def reset(self):
        if _alive(self._win):
            self._win._ah_changed()


def _ankihub():
    """AnkiHub's browser module when AnkiHub is installed and on, else None. Its menu actions are
    what the right-click menu's AnkiHub items open; if a newer AnkiHub renames them, the items hide."""
    import importlib
    import os
    try:
        am = mw.addonManager
        folder = am.addonsFolder()
    except Exception:
        return None
    for pkg in ("1322529746", "ankihub"):
        try:
            if not os.path.isdir(os.path.join(folder, pkg)) or not am.isEnabled(pkg):
                continue
            m = importlib.import_module(pkg + ".gui.browser.browser")
        except Exception:
            continue
        if all(hasattr(m, n) for n in ("_on_bulk_notes_suggest_action", "_on_protect_fields_action",
                                       "_on_reset_local_changes_action", "OptionalTagsSuggestionDialog", "ankihub_db")):
            return m
    return None


def _ah_offer(nids, tag: str):
    """After tagging with an AnkiHub optional tag: a Suggest to AnkiHub button on the message."""
    if not str(tag).lower().startswith("ankihub_optional::"):
        return None
    m = _ankihub()
    if m is None:
        return None
    try:
        d = m.ankihub_db.anki_nid_to_ah_did_dict(anki_nids=list(nids))
    except Exception:
        return None
    if not d or len(set(d.values())) != 1:
        return None
    return {"label": tx("Suggest to AnkiHub"), "cmd": "eb:ankihub:" + json.dumps({"act": "opt", "nids": sorted(d)})}


def _tag_note_count(raw) -> int:
    """Notes that have this tag or one under it."""
    if not raw or mw.col is None:
        return 0
    esc_ = raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    try:
        return mw.col.db.scalar("select count() from notes where tags like ? escape '\\' or tags like ? escape '\\'",
                                f"% {esc_} %", f"% {esc_}::%") or 0
    except Exception:
        return 0


def _on_op(changes, handler) -> None:
    """Anything changed in Anki (here or elsewhere): refresh the open window."""
    if _win is None or not _alive(_win) or not _win.isVisible():
        return                  # what's kept is checked when the browser opens again (_catch_up)
    structure = any(getattr(changes, k, False) for k in ("tag", "deck", "notetype"))
    own_text = handler is _win and getattr(_win, "_own_text", False)
    own_tags = getattr(_win, "_own_tags", None) if handler is _win else None
    if handler is _win:
        _win._own_text = False
        _win._own_tags = None
    if own_tags and not any(getattr(changes, k, False) for k in ("deck", "notetype")):
        # one of this window's tag actions: just those notes' cards move between tags
        invalidate_tags(own_tags)
        _win.refresh_soon()
        return
    if getattr(changes, "note_text", False) and not own_text:
        structure = True
    if structure:
        invalidate(True)
    elif own_text:
        return                  # a field edit from the panel: it reloads the card itself, and the
                                # list catches up when the editor closes
    elif getattr(changes, "card", False) or getattr(changes, "browser_table", False):
        if handler is not _win:     # this window's own ops already named the cards they change
            invalidate(False)
    else:
        return
    _win.refresh_soon()


def tag_colors_changed() -> None:
    """A tag's color changed (here or in Anki's browser): forget the colors kept with the rows
    and tags, then redraw."""
    with _lock:
        d = _cache.get("data")
        if d is not None:
            d._tags.clear()
            d._out.clear()
            d._tcol.clear()
    if _win is not None and _alive(_win):
        _win._requery()


def open_cards(ids, label: str, focus=None, query: str = "", ordered: bool = True) -> None:
    """Show these cards from anywhere in Elemental: here when this browser is on, else in Anki's.
    label names the list; focus is the card to start on; query is what Anki's browser searches
    for instead of the ids; ordered keeps the order given (else the list's usual sort)."""
    _ensure_setup()
    ids = list(dict.fromkeys(int(c) for c in ids or ()))
    focus = int(focus) if focus else None
    if not ids and not query:
        return
    if enabled() and AnkiWebView is not None and mw.col is not None:
        try:
            show(cards=_set_list(ids, label, focus, ordered))
            return
        except Exception:
            import traceback
            traceback.print_exc()       # Anki's browser instead
    from aqt import dialogs
    browser = dialogs.open("Browser", mw)
    browser.search_for(query or "cid:" + ",".join(map(str, [focus] if focus else ids)))


def _set_list(ids: list, label: str, focus, ordered: bool) -> dict:
    """Keep the list for the page's queries, and say what the page needs to show it."""
    global _set
    _set = {"key": (_set["key"] + 1 if _set else 1), "ids": ids}
    now = None
    if _win is not None and _alive(_win) and _win._last:
        now = _win._last.get("deck")
    return {"key": _set["key"], "label": label, "focus": focus, "ordered": ordered,
            "at": ids.index(focus) if ordered and focus in ids else -1,
            "deck": _deck_for(mw.col, ids, str(now or _prefs().get("deck") or "all"))}


def _deck_for(col, ids: list, now: str) -> str:
    """The deck to show the cards in: the one open now if it has them all, else the top deck
    they share, else all decks (slower to read, so only when needed)."""
    dids = set()
    for i in range(0, len(ids), 900):
        part = ",".join(map(str, ids[i:i + 900]))
        dids.update(col.db.list(f"select distinct case when odid != 0 then odid else did end from cards where id in ({part})"))
    names = [n for n in (_deck_name(col, str(d)) for d in dids) if n]
    if now == "all" or not names:
        return now
    here = _deck_name(col, now)
    if here and all(n == here or n.startswith(here + "::") for n in names):
        return now
    tops = {n.split("::")[0] for n in names}
    top = col.decks.id_for_name(tops.pop()) if len(tops) == 1 else None
    return str(top) if top else "all"


def show(tour=False, cards=None) -> None:
    """Open the browser. tour: True runs its tour again, "filter" shows the tag-filter tip (Try it buttons).
    cards: the list to show (open_cards)."""
    global _win
    _ensure_setup()
    if mw.col is None or AnkiWebView is None:
        return
    closed = _win is None or not _alive(_win) or not _win.isVisible()
    if closed:
        _cache["check"] = True
    if _win is None or not _alive(_win):
        _win = BrowserWindow(mw, tour=tour, cards=cards)
    elif cards:
        _win._js("openSet", cards)
        if _win.isMinimized():
            _win.showNormal()
    elif tour:
        _win._js("tour", tour if isinstance(tour, str) else None)
    if closed and not cards and _win._last:
        _win._requery()         # opened again: the list as it was left, then anything that changed since
    _win.show()
    _win.raise_()
    _win.activateWindow()


_leave = 0


def _let_go_soon() -> None:
    """The window closed: keep its cards and tags a little longer, so opening it again is quick."""
    global _leave
    _leave += 1
    n = _leave
    from . import touch
    QTimer.singleShot((KEEP_PHONE_S if touch.phone() else KEEP_S) * 1000,
                      lambda: n == _leave and (_win is None or not _alive(_win) or not _win.isVisible()) and let_go())


def let_go() -> None:
    _cache["data"] = _cache["last"] = None


def close() -> None:
    global _win
    if _win is not None and _alive(_win):
        _win.close()
    _win = None
