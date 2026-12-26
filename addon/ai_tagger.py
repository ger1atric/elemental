"""Tag suggestions for the Elemental Browser, made from the built-in AI search's index.

The tags under one parent tag (Settings → Elemental Browser → Suggest tags) form a tree of any depth.
A suggestion walks down it one level at a time, picking the closest branch by how near the card
is to the notes already tagged there (their nearest few, or their average when there are only a
couple), with a nudge for branches whose notes share the card's other tags. It stops at a tag with
no subtags, or earlier when the next level is close to a tie.
"""
import math
import re
import threading
import time

from aqt import mw

from . import ai_search

from . import lang

VERSION = 1
CC = "class-content"        # a marker some tag sets add as the last part ("…::Class-Content"), not a level
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\U0001F1E6-\U0001F1FF]")   # marker tags, not topics
MIN_FIRST = 3               # notes a top-level branch needs before it's suggested
MIN_DEEPER = 2              # and a branch below that
KNN_MIN = 3                 # from this many notes, score by the nearest few rather than the average
KNN_MAX = 15
MIN_CONFIDENCE = 0.3
STOP_GAP = 0.002            # below this lead over the runner-up, a level isn't guessed. Tested on 15,950 Stanford
                            # notes: about 2% stop a level early, half of which would have been wrong


# ──────────────────────────────────────────────────────────────
# The tree
class _Node:
    __slots__ = ("name", "kids", "rows", "rowset", "cent", "tight", "prof", "dirty")

    def __init__(self, name):
        self.name = name        # as the tag spells it
        self.kids = {}          # lowercase name -> _Node
        self.rows = []          # rows of _Pred.vecs: the notes tagged here or below
        self.rowset = set()
        self.cent = None
        self.tight = 0.5
        self.prof = {}          # the notes' other tags -> share of the notes that have them
        self.dirty = True


def split_tag(tag: str, pfx_l: str):
    """The levels of a tag under the parent (prefix lowercase, ending in ::), or None."""
    if not tag.lower().startswith(pfx_l):
        return None
    segs = tag[len(pfx_l):].split("::")
    if segs and segs[-1].lower() == CC:
        segs = segs[:-1]
    return segs if segs and all(segs) and not any(_EMOJI.search(x) for x in segs) else None


class _Pred:
    def __init__(self, base: str):
        self.base = base
        self.pfx = base.lower() + "::"
        self.root = _Node("")
        self.np = ai_search.numpy_mod()
        self.vecs = self.np.zeros((0, ai_search.DIM), self.np.float32)
        self.row_of = {}        # note id -> row
        self.others = []        # row -> the note's tags outside the parent (lowercase)
        self.state = None       # the index it was made from

    def _rows_for(self, nids: list, tags: dict) -> None:
        new = [n for n in nids if n not in self.row_of]
        if not new:
            return
        have, v = ai_search.note_vectors(new)
        hs = set(have)
        missing = [n for n in new if n not in hs]
        if missing:                                 # not indexed yet: read them now
            texts = dict(mw.col.db.all(f"select id, flds from notes where id in ({','.join(map(str, missing))})"))
            got = [(n, ai_search.note_text(texts.get(n, ""))) for n in missing]
            got = [(n, t) for n, t in got if t]
            if got:
                tx = [t for _n, t in got]
                if len(tx) < BUSY_MIN:
                    ev = ai_search.embed_texts(tx)
                else:       # a lot of notes: in parts, with progress for the browser
                    parts = []
                    try:
                        for s in range(0, len(tx), 256):
                            if _warm_stop.is_set():
                                raise _Stopped("Stopped.")
                            ai_search._set(force=s == 0, tagw={"todo": len(tx), "done": s})
                            parts.append(ai_search.embed_texts(tx[s:s + 256]))
                    finally:
                        ai_search._set(tagw=None)
                    ev = self.np.vstack(parts)
                have = have + [n for n, _t in got]
                v = self.np.vstack([v, ev]) if len(v) else ev
        if not have:
            return
        start = len(self.vecs)
        self.vecs = self.np.vstack([self.vecs, v.astype(self.np.float32)]) if start else v.astype(self.np.float32)
        for k, n in enumerate(have):
            self.row_of[n] = start + k
            self.others.append({t.lower() for t in tags.get(n, ()) if not t.lower().startswith(self.pfx)})

    def add(self, notes: dict) -> None:
        """notes: note id -> its tags. Puts each note in every branch it's tagged under."""
        self._rows_for(list(notes), notes)
        for nid, tags in notes.items():
            r = self.row_of.get(nid)
            if r is None:
                continue
            self.others[r] = {t.lower() for t in tags if not t.lower().startswith(self.pfx)}
            for t in tags:
                segs = split_tag(t, self.pfx)
                if not segs:
                    continue
                node = self.root
                for s in segs:
                    k = s.lower()
                    node = node.kids.setdefault(k, _Node(s))
                    if r not in node.rowset:
                        node.rowset.add(r)
                        node.rows.append(r)
                        node.dirty = True

    def _stats(self, node: _Node) -> None:
        if not node.dirty:
            return
        np = self.np
        m = self.vecs[node.rows]
        c = m.mean(0)
        c /= (np.linalg.norm(c) + 1e-9)
        node.cent = c
        node.tight = float((m @ c).mean()) if len(node.rows) > 1 else 0.5
        cnt = {}
        for r in node.rows:
            for t in self.others[r]:
                cnt[t] = cnt.get(t, 0) + 1
        node.prof = {t: n / len(node.rows) for t, n in cnt.items()}
        node.dirty = False

    def _score(self, node: _Node, sims, other: set) -> float:
        self._stats(node)
        np, n = self.np, len(node.rows)
        if n >= KNN_MIN:
            s = sims[node.rows]
            k = max(3, min(KNN_MAX, int(n ** 0.5)))
            k = k if k % 2 else k + 1
            sim = float(s.mean()) if k >= n else float(np.partition(s, -k)[-k:].mean())
        else:
            sim = float(self.qv @ node.cent)
        tc = 1.0
        if other and node.prof:
            tc = 0.55 + 0.9 * sum(node.prof.get(t, 0.0) for t in other) / len(other)
        rel = 0.5 * min(1.0, math.log1p(n) / 5.0) + 0.5 * node.tight
        return 0.50 * sim + 0.15 * rel * sim + 0.35 * tc * sim

    def predict(self, qv, other: set, skip: set, lock: list, stop_gap: float = STOP_GAP):
        """The suggested levels, or None. skip: lowercase paths ("a::b") never to suggest."""
        if not self.root.kids:
            return None
        self.qv = qv
        sims = self.vecs @ qv
        node, path, conf, gaps = self.root, [], None, []
        lock_l = [s.lower() for s in lock or []]
        stopped = False
        while True:
            depth = len(path)
            need = MIN_FIRST if depth == 0 else MIN_DEEPER
            here = "::".join(s.lower() for s in path)
            cands = [(k, ch) for k, ch in node.kids.items() if len(ch.rows) >= need
                     and (here + "::" + k if here else k) not in skip]
            if depth < len(lock_l):                     # a locked level: follow it
                ch = node.kids.get(lock_l[depth])
                if ch is None:
                    return None
                if depth == 0:                          # the confidence is still the model's own view
                    conf = self._first(cands, sims, other)
                node, path = ch, path + [ch.name]
                continue
            if not cands:
                stopped = bool(node.kids) and depth > 0
                break
            scored = sorted(((self._score(ch, sims, other), ch) for _k, ch in cands), key=lambda x: -x[0])
            gaps.append(scored[0][0] - scored[1][0] if len(scored) > 1 else None)
            if depth == 0:
                conf = self._first(cands, sims, other, scored)
                if conf < MIN_CONFIDENCE:
                    return None
            elif len(scored) > 1 and scored[0][0] - scored[1][0] < stop_gap:
                stopped = True                          # too close to call: stop at the level above
                break
            node, path = scored[0][1], path + [scored[0][1].name]
        if not path:
            return None
        return {"path": path, "tag": self.base + "::" + "::".join(path),
                "confidence": round(float(conf or 0), 3), "stopped": stopped, "gaps": gaps}

    def _first(self, cands, sims, other, scored=None) -> float:
        if scored is None:
            scored = sorted(((self._score(ch, sims, other), ch) for _k, ch in cands), key=lambda x: -x[0])
        if not scored:
            return 0.0
        mg = 0.9 if len(scored) < 2 else min(1.0, 0.6 + (scored[0][0] - scored[1][0]) * 2.0)
        return scored[0][0] * mg


# ──────────────────────────────────────────────────────────────
# Building, kept up to date
_lock = threading.RLock()
_pred = None
_warm_stop = threading.Event()      # "Not now" on the browser's busy notice
BUSY_MIN = 300      # this many notes to embed: the browser says Anki may be slow


class _Stopped(Exception):
    pass


def stop_warm() -> None:
    _warm_stop.set()
_dirty = False          # tags were removed somewhere: rebuild before the next suggestion
_built_at = 0.0


def _profile() -> str:
    try:
        return mw.pm.name or ""
    except Exception:
        return ""


def _fresh(base: str) -> bool:
    p = _pred
    if p is None or _dirty or p.base.lower() != base.lower() or p.state is None:
        return False
    if p.state[0] != _profile() or p.state[1] != ai_search.current_model():
        return False
    try:
        st = ai_search.index_state()
    except Exception:
        return False
    # the index changes as notes are added or edited: rebuild now and then, not on every note
    return st == p.state[2] or time.time() - _built_at < 300


def _build(base: str) -> "_Pred":
    global _pred, _dirty, _built_at
    _warm_stop.clear()
    p = _Pred(base)
    rows = mw.col.db.all("select id, tags from notes where tags like ?", f"%{base}::%")
    notes = {nid: tags.split() for nid, tags in rows}
    notes = {n: t for n, t in notes.items() if any(split_tag(x, p.pfx) for x in t)}
    p.add(notes)
    p.state = (_profile(), ai_search.current_model(), ai_search.index_state())
    _pred, _dirty, _built_at = p, False, time.time()
    return p


def warm(base: str) -> None:
    """Set the suggestions up in the background (the browser just opened)."""
    if not base or not available() or _fresh(base):
        return

    def run():
        try:
            with _lock:
                if not _fresh(base):
                    _build(base)
        except Exception:
            pass
    threading.Thread(target=run, name="elemental-tagger-warm", daemon=True).start()


def available() -> bool:
    return ai_search.installed()


def predict_ready(base: str = None) -> bool:
    return bool(base) and _fresh(base)


def predict(base: str, card_id: int, callback, skip=(), lock=None) -> None:
    """Suggest a tag under base for one card. Calls callback(status, result) on the main thread:
    ("loading", None) when the suggestions have to be set up first, then ("ok", None) for no
    suggestion, ("ok", {"path", "tag", "confidence", "stopped"}), or ("error", message)."""
    if not available():
        callback("error", lang.tx("AI search isn't set up yet."))
        return
    if not _fresh(base):
        callback("loading", None)
    lock = [str(x) for x in (lock or []) if str(x)]
    skip = {"::".join(str(s).strip().replace(" ", "-") for s in x).lower() for x in skip or () if x}

    def run():
        try:
            res = _predict(base, int(card_id), skip, lock)
            mw.taskman.run_on_main(lambda: callback("ok", res))
        except Exception as e:
            msg = ai_search._short(e)
            mw.taskman.run_on_main(lambda: callback("error", lang.tx("Couldn't suggest a tag: {error}", error=msg)))
    threading.Thread(target=run, name="elemental-tagger", daemon=True).start()


def _predict(base: str, cid: int, skip: set, lock: list):
    with _lock:
        p = _pred if _fresh(base) else _build(base)
        nid, flds, tags = mw.col.db.first("select n.id, n.flds, n.tags from cards c join notes n on c.nid = n.id where c.id = ?", cid)
        tags = tags.split()
        np = p.np
        have, v = ai_search.note_vectors([nid])
        qv = v[0] if have else None
        if qv is None:                              # not indexed yet (or an image-only note)
            text = ai_search.note_text(flds)
            if not text:
                return None
            qv = ai_search.embed_texts([text])[0]   # (mixing in the cloze answers' vector made it worse)
        qv = (qv / (np.linalg.norm(qv) + 1e-9)).astype(np.float32)
        on = {"::".join(segs).lower() for segs in (split_tag(t, p.pfx) for t in tags) if segs}
        other = {t.lower() for t in tags if not t.lower().startswith(p.pfx)}
        return p.predict(qv, other, skip | on, lock)


GROUP_MAX = 400         # cards that vote on a group's tag


def predict_group(base: str, card_ids: list, callback, skip=()) -> None:
    """Suggest one tag for a group of cards (a lecture's matches): each card's own suggestion is a
    vote, and the most common wins (on 7 lectures this found the lecture's tag 6 times; their
    average found it 4 times). Calls callback like predict."""
    if not available():
        callback("error", lang.tx("AI search isn't set up yet."))
        return
    if not _fresh(base):
        callback("loading", None)
    skip = {"::".join(str(s).strip().replace(" ", "-") for s in x).lower() for x in skip or () if x}
    cids = [int(c) for c in card_ids][:GROUP_MAX * 3]

    def run():
        try:
            res = _predict_group(base, cids, skip)
            mw.taskman.run_on_main(lambda: callback("ok", res))
        except Exception as e:
            msg = ai_search._short(e)
            mw.taskman.run_on_main(lambda: callback("error", lang.tx("Couldn't suggest a tag: {error}", error=msg)))
    threading.Thread(target=run, name="elemental-tagger-group", daemon=True).start()


def _predict_group(base: str, cids: list, skip: set):
    if not cids:
        return None
    with _lock:
        p = _pred if _fresh(base) else _build(base)
        np = p.np
        rows = mw.col.db.all(f"select distinct n.id, n.tags from cards c join notes n on c.nid = n.id "
                             f"where c.id in ({','.join(map(str, cids))})")[:GROUP_MAX]
        tags = {nid: t.split() for nid, t in rows}
        have, v = ai_search.note_vectors(list(tags))
        votes, paths = {}, {}
        for nid, qv in zip(have, v):
            other = {t.lower() for t in tags[nid] if not t.lower().startswith(p.pfx)}
            r = p.predict(qv.astype(np.float32), other, skip, [])
            if r:
                k = "::".join(r["path"]).lower()
                votes[k] = votes.get(k, 0) + 1
                paths.setdefault(k, r["path"])
        if not votes:
            return None
        k = max(votes, key=lambda x: (votes[x], x.count("::")))
        path = paths[k]
        return {"path": path, "tag": p.base + "::" + "::".join(path),
                "confidence": round(votes[k] / max(1, len(have)), 3), "stopped": False}


def learn(base: str, card_ids: list) -> None:
    """These cards' notes were just tagged: teach the suggestions (in the background)."""
    ids = ",".join(str(int(c)) for c in card_ids)
    if not ids or _pred is None or _pred.base.lower() != (base or "").lower():
        return

    def run():
        try:
            with _lock:
                p = _pred
                if p is None:
                    return
                rows = mw.col.db.all(f"select distinct n.id, n.tags from notes n join cards c on c.nid = n.id where c.id in ({ids})")
                p.add({nid: t.split() for nid, t in rows})
        except Exception:
            pass
    threading.Thread(target=run, name="elemental-tagger-learn", daemon=True).start()


def tags_removed() -> None:
    """A tag came off a note: the next suggestion rebuilds from the collection."""
    global _dirty
    _dirty = True


def reset() -> None:
    global _pred
    with _lock:
        _pred = None


def tag_op(col, card_ids: list, tag: str, out: dict = None):
    """Add tag to these cards' notes and unsuspend their cards, as one undo step (a CollectionOp)."""
    ids = [int(c) for c in card_ids]
    pos = col.add_custom_undo_entry(lang.tx("Add Tag"))
    nids, susp = [], []
    for i in range(0, len(ids), 900):
        chunk = ",".join(map(str, ids[i:i + 900]))
        nids += col.db.list(f"select distinct nid from cards where id in ({chunk})")
    nids = list(dict.fromkeys(nids))
    for i in range(0, len(nids), 900):
        chunk = ",".join(map(str, nids[i:i + 900]))
        susp += col.db.list(f"select id from cards where nid in ({chunk}) and queue = -1")
    col.tags.bulk_add(nids, tag)
    if susp:
        col.sched.unsuspend_cards(susp)
    if out is not None:
        out.update(notes=len(nids), unsuspended=len(susp))
    return col.merge_undo_entries(pos)


def tag_tree(col, base: str) -> dict:
    """Every tag under base, as lists of levels (parents included), and whether the set uses
    the Class-Content marker."""
    pfx = base.lower() + "::"
    seen, out, cc = set(), [], False
    for t in col.tags.all():
        if not t.lower().startswith(pfx):
            continue
        if t.lower().endswith("::" + CC):
            cc = True
        segs = split_tag(t, pfx)
        if not segs:
            continue
        for i in range(1, len(segs) + 1):
            k = "::".join(segs[:i]).lower()
            if k not in seen:
                seen.add(k)
                out.append(segs[:i])
    out.sort(key=lambda s: [x.lower() for x in s])
    return {"list": out, "cc": cc}
