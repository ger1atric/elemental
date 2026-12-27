"""
Daily card milestones.

- On the review screen: the first time a question shows after you pass one of your card-count
  steps today (milestone_steps, by default 100, 250, 500 and 1,000; then every 1,000 after the
  last), or beat your best day (best_day_notify), a small chip drops in at the top, a
  light sweeps across it, and it slides away (2.6 s). It waits for the next question, so it
  never covers an answer you're reading. Bigger days add a few gold sparks.
- Deck progress: the same chip at each of deck_progress_steps (by default 25%, 50% and 75%) of today's cards in the deck you're
  studying (with its subdecks), counted like Live Stats' Cards today. Each step plays once per
  deck a day; opening a deck already past a step shows only the highest one, and a step never
  plays again if new cards push you back under it. Days under 20 cards get none. When a card
  count chip shows, this one waits for the next question.
- On the deck list (moments.deck_browser plays it; best_day_mark): on a day that beats your best, a gold line
  runs on the heatmap from your old best day to today, then a short burst of confetti and a
  "New best" chip. It plays once, the first time you look.

Today's count and your best day come from the same reviews the heatmap counts (its decks,
every answer but manual reschedules), so the chip, the heatmap and its tooltip agree. Each
milestone plays once a day (user_files/moments.json). Animations follow the Animations
setting: off shows nothing; with reduced motion the chip only fades in and out.

During review the collection is only read with plain SELECTs (anything else clears Undo).
"""

from __future__ import annotations

import json

from aqt import mw, gui_hooks
from aqt.qt import QTimer

from . import moments, lowpower
from .icons import icon

from . import lang
from .lang import num, tx, txn

STEPS = (100, 250, 500, 1000)
BEST_MIN = 50           # a best day counts only once your best is at least this many cards ...
BEST_DAYS = 14          # ... and you've studied on at least this many days before today
PROG_STEPS = (25, 50, 75)
PROG_MIN = 20           # no deck progress chips on a day with fewer cards than this

_UNSET = object()
_get_config = None
_facts = None           # () -> the deck list's latest numbers (today's count, history, decks)
_pending = False        # a coalesced QTimer.singleShot(0, ...) is already queued
_pending_gen = 0        # bumped on reviewer end / profile reset to discard stale timers
_pending_cid = None     # latest card.id from reviewer_did_show_question
_pending_col = None     # mw.col identity when _on_question ran
_last_card_deck = None  # (card.id, card.did) captured synchronously on question show
_today_cache = None     # ((col_path, int(day_cutoff), scope_key), count) or None
_answer_op_pending = False  # True while an answer_card CollectionOp is in flight / completing
_answer_op_tok = 0          # monotonic token for _expire_answer_op / _clear_answer_op


def _cache_enabled() -> bool:
    """Only cache today_count when invalidation and answer hooks are available."""
    return (
        getattr(gui_hooks, "operation_did_execute", None) is not None
        and getattr(gui_hooks, "reviewer_did_answer_card", None) is not None
    )


def _invalidate_today_count(*_args) -> None:
    global _today_cache
    _today_cache = None


def _reset_answer_op() -> None:
    global _answer_op_pending, _answer_op_tok
    _answer_op_pending = False
    _answer_op_tok += 1


def _expire_answer_op(tok: int) -> None:
    global _answer_op_pending
    if tok == _answer_op_tok and _answer_op_pending:
        if getattr(getattr(mw, "reviewer", None), "state", None) != "transition":
            _answer_op_pending = False
        else:
            try:
                QTimer.singleShot(5000, lambda t=tok: _clear_answer_op(t))
            except Exception:
                _answer_op_pending = False


def _clear_answer_op(tok: int) -> None:
    global _answer_op_pending
    if tok == _answer_op_tok:
        _answer_op_pending = False


def _cancel_pending() -> None:
    global _pending, _pending_gen, _pending_cid, _pending_col, _last_card_deck
    _pending_gen += 1
    _pending = False
    _pending_cid = None
    _pending_col = None
    _last_card_deck = None


def _on_reviewer_end() -> None:
    _cancel_pending()
    _reset_answer_op()


def _on_profile_reset(*_args) -> None:
    _cancel_pending()
    _reset_answer_op()
    _invalidate_today_count()


def _on_undo(*_args) -> None:
    _reset_answer_op()
    _invalidate_today_count()


def _on_will_answer(pair, reviewer, card):
    global _answer_op_pending, _answer_op_tok
    try:
        if pair and pair[0]:
            _answer_op_pending = True
            _answer_op_tok += 1
            tok = _answer_op_tok
            QTimer.singleShot(0, lambda t=tok: _expire_answer_op(t))
    except Exception:
        pass
    return pair


def _on_op(changes, handler=None) -> None:
    global _answer_op_pending
    if (
        _answer_op_pending
        and handler is not None
        and handler is getattr(mw, "reviewer", None)
        and changes is not None
        and not any(getattr(changes, k, False) for k in ("deck", "note", "notetype", "importer"))
    ):
        _answer_op_pending = False
        return
    if changes is None or any(getattr(changes, k, False) for k in (
        "card", "deck", "note", "study_queues", "importer", "mtime"
    )):
        _invalidate_today_count()


def _on_answer(reviewer, card, ease: int) -> None:
    global _today_cache, _last_card_deck
    prev_card_deck = _last_card_deck
    _last_card_deck = None
    if _answer_op_pending:
        tok = _answer_op_tok
        try:
            QTimer.singleShot(0, lambda t=tok: _clear_answer_op(t))
        except Exception:
            _reset_answer_op()
    if _today_cache is None:
        return
    try:
        col = mw.col
        if col is None:
            _today_cache = None
            return
        key, count = _today_cache
        c_path, c_cutoff, c_scope = key
        path = getattr(col, "path", "") or ""
        cutoff = int(col.sched.day_cutoff)
        if path != c_path or cutoff != c_cutoff:
            _today_cache = None
            return
        if c_scope is None:
            _today_cache = (key, count + 1)
            return
        if card is None or getattr(card, "did", None) is None:
            _today_cache = None
            return
        did = int(card.did)
        raw_cid = getattr(card, "id", None)
        cid = int(raw_cid) if raw_cid is not None else None
        if prev_card_deck is not None and cid is not None and prev_card_deck[0] == cid:
            if prev_card_deck[1] != did:
                # Card changed decks on answer (e.g. graduated out of a filtered deck):
                # all of its today revlog rows now belong to the new deck in SQL.
                _today_cache = None
                return
        else:
            decks = getattr(col, "decks", None)
            if decks is not None and hasattr(decks, "get_current_id") and hasattr(decks, "is_filtered"):
                cur_did = decks.get_current_id()
                if cur_did is not None and decks.is_filtered(cur_did):
                    _today_cache = None
                    return
        if did in c_scope:
            _today_cache = (key, count + 1)
    except Exception:
        _today_cache = None


def setup(get_config, facts) -> None:
    global _get_config, _facts
    _get_config, _facts = get_config, facts
    for name, fn in (
        ("reviewer_did_show_question", _on_question),
        ("reviewer_will_answer_card", _on_will_answer),
        ("reviewer_did_answer_card", _on_answer),
        ("reviewer_will_end", _on_reviewer_end),
        ("operation_did_execute", _on_op),
        ("state_did_undo", _on_undo),
        ("sync_did_finish", _invalidate_today_count),
        ("profile_will_close", _on_profile_reset),
        ("profile_did_open", _on_profile_reset),
    ):
        hook = getattr(gui_hooks, name, None)
        if hook is None:
            continue
        try:
            hook.remove(fn)
        except Exception:
            pass
        hook.append(fn)


def clean_steps(vals, lo: int, hi: int) -> list:
    """Whole numbers from lo to hi, sorted, each once; anything else is dropped."""
    out = set()
    for v in vals if isinstance(vals, (list, tuple)) else ():
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if f == f and lo <= f <= hi:
            out.add(int(round(f)))
    return sorted(out)


def count_steps(cfg: dict) -> list:
    v = cfg.get("milestone_steps")
    return list(STEPS) if v is None else clean_steps(v, 1, 100000)


def prog_steps(cfg: dict) -> list:
    v = cfg.get("deck_progress_steps")
    return list(PROG_STEPS) if v is None else clean_steps(v, 1, 99)


def _best_on(cfg: dict, key: str) -> bool:
    """best_day_notify / best_day_mark: before they existed, both went with card_milestones."""
    v = cfg.get(key)
    return bool(cfg.get("card_milestones", True)) if v is None else bool(v)


def enabled(cfg: dict) -> bool:
    """Card-count notifications on."""
    return bool(cfg.get("card_milestones", True)) and lowpower.motion(cfg) != "off"


def best_notify_enabled(cfg: dict) -> bool:
    return _best_on(cfg, "best_day_notify") and lowpower.motion(cfg) != "off"


def best_mark_enabled(cfg: dict) -> bool:
    """The gold line on the heatmap on a new best day."""
    return _best_on(cfg, "best_day_mark") and lowpower.motion(cfg) != "off"


def progress_enabled(cfg: dict) -> bool:
    return bool(cfg.get("deck_progress", True)) and lowpower.motion(cfg) != "off"


def steps_upto(n: int, steps=STEPS) -> list:
    """The steps at or under n: yours, then every 1,000 past the last one."""
    out = [s for s in steps if s <= n]
    if steps:
        out += list(range((max(steps) // 1000 + 1) * 1000, n + 1, 1000))
    return out


def step_for(n: int, steps=STEPS):
    """The biggest milestone at or under n cards, or None."""
    got = steps_upto(n, steps)
    return got[-1] if got else None


def best_before(hist: dict, today_str: str):
    """(most cards in a day before today, that day) once there's enough history, else None.
    The latest day wins a tie."""
    days = [(v, d) for d, v in (hist or {}).items() if v and d != today_str]
    if len(days) < BEST_DAYS:
        return None
    v, d = max(days)
    return (v, d) if v >= BEST_MIN else None


def best_today(facts: dict):
    """{'from', 'prev', 'n'} when today beats your best day, else None."""
    n = int(facts.get("today_revs") or 0)
    b = best_before(facts.get("hist") or {}, facts.get("today_str") or "")
    if not b or n <= b[0]:
        return None
    return {"from": b[1], "prev": b[0], "n": n}


def _clean_deck_ids(vals):
    if not isinstance(vals, (list, tuple, set, frozenset)):
        return None
    out = []
    for d in vals:
        try:
            out.append(int(d))
        except (TypeError, ValueError):
            continue
    return out or None


def _scope_key(deck_ids):
    cleaned = _clean_deck_ids(deck_ids)
    return frozenset(cleaned) if cleaned else None


def today_count(deck_ids=None) -> int:
    """Today's answers, counted like the heatmap's today (manual reschedules left out)."""
    global _today_cache
    col = mw.col
    if col is None or getattr(col, "db", None) is None:
        return 0
    path = getattr(col, "path", "") or ""
    cutoff = int(col.sched.day_cutoff)
    scope = _scope_key(deck_ids)
    key = (path, cutoff, scope)
    can_cache = _cache_enabled()
    if can_cache and _today_cache is not None and _today_cache[0] == key:
        return _today_cache[1]
    start = (cutoff - 86400) * 1000
    where = ""
    if scope:
        dl = ",".join(str(d) for d in sorted(scope))
        where = f" AND (SELECT c.did FROM cards c WHERE c.id = r.cid) IN ({dl})"
    n = int(col.db.scalar(f"SELECT count() FROM revlog r WHERE r.id >= {int(start)} AND r.type < 4{where}") or 0)
    if can_cache:
        _today_cache = (key, n)
    return n


def _pick(n: int, facts: dict, day: str, steps=STEPS, counts: bool = True, best: bool = True, _best_rec=_UNSET):
    """What the chip should say for n cards today, marking what it covers as played; or None.
    counts / best: whether card-count steps and the new-best chip are on."""
    if not best:
        b = None
    elif _best_rec is not _UNSET:
        b = _best_rec
    else:
        b = best_before(facts.get("hist") or {}, facts.get("today_str") or "")
    unplayed = [s for s in steps_upto(n, steps) if not moments.played(f"cards_{s}", day)] if counts else []
    if b and n > b[0] and not moments.played("best_chip", day):
        moments.mark("best_chip", day)
        for s in unplayed:
            moments.mark(f"cards_{s}", day)
        return {"kind": "best", "n": n, "prev": b[0]}
    if not unplayed:
        return None
    for s in unplayed:
        moments.mark(f"cards_{s}", day)
    return {"kind": "step", "n": unplayed[-1]}


def _deck_prog_last(did: int, day: str) -> int:
    """Highest deck-progress step already played today for did, or 0."""
    was_day, _, was_step = moments.get(f"deck_prog_{int(did)}").partition("|")
    return int(was_step) if was_day == day and was_step.isdigit() else 0


def _deck_scope(cfg: dict, facts: dict):
    """Deck filter scope for today_count, matching _main_heatmap_args(cfg)."""
    if "heatmap_deck_filter_enabled" in cfg:
        if cfg.get("heatmap_deck_filter_enabled"):
            return _clean_deck_ids(cfg.get("heatmap_filtered_decks"))
        return None
    return _clean_deck_ids(facts.get("deck_ids"))


def _next_count_step(steps: list, day: str):
    """Smallest unplayed card-count milestone for today (matching steps_upto)."""
    if not steps:
        return None
    for s in steps:
        if not moments.played(f"cards_{s}", day):
            return s
    n = (max(steps) // 1000 + 1) * 1000
    while moments.played(f"cards_{n}", day):
        n += 1000
    return n


def prog_pick(did: int, done: int, total: int, day: str, steps=PROG_STEPS):
    """The deck progress chip for done of total cards, marking it played; or None."""
    if total < PROG_MIN or done <= 0:
        return None
    passed = [s for s in steps if done * 100 >= s * total]
    if not passed:
        return None
    if passed[-1] <= _deck_prog_last(did, day):
        return None
    moments.mark(f"deck_prog_{int(did)}", f"{day}|{passed[-1]}")
    return {"kind": "prog", "pct": passed[-1], "left": total - done}


def _deck_progress(did=None):
    """(deck id, done, total) for the deck being studied, like Live Stats' Cards today."""
    from . import review_pill
    if did is None:
        did = review_pill._current_deck_id()
    prog = review_pill._progress(did) if did else None
    return (did, prog[0], prog[1]) if prog else None


def _on_question(card) -> None:
    """Defer milestone/progress checks off the synchronous question-show critical path."""
    global _pending, _pending_cid, _pending_col, _last_card_deck
    try:
        cid = getattr(card, "id", None) if card is not None else None
        did = getattr(card, "did", None) if card is not None else None
        cid_i = int(cid) if cid is not None else None
        did_i = int(did) if did is not None else None
        _last_card_deck = (cid_i, did_i) if cid_i is not None and did_i is not None else None
        _pending_cid = cid_i
        _pending_col = mw.col
    except Exception:
        return
    if _pending:
        return
    _pending = True
    gen = _pending_gen
    try:
        QTimer.singleShot(0, lambda g=gen: _run_question(g))
    except Exception:
        _pending = False


def _run_question(gen: int) -> None:
    global _pending, _pending_cid, _pending_col
    if gen != _pending_gen:
        return
    _pending = False
    expected_cid, expected_col = _pending_cid, _pending_col
    _pending_cid = None
    _pending_col = None
    try:
        if mw.state != "review":
            return
        col = mw.col
        if col is None or col is not expected_col:
            return
        reviewer = getattr(mw, "reviewer", None)
        if reviewer is None or getattr(reviewer, "web", None) is None:
            return
        card = getattr(reviewer, "card", None)
        if card is None:
            return
        if expected_cid is not None:
            cur_cid = getattr(card, "id", None)
            if cur_cid is None or int(cur_cid) != expected_cid:
                return
        if getattr(reviewer, "state", None) != "question":
            return
        _check_question()
    except Exception:
        pass


def _check_question() -> None:
    try:
        cfg = _get_config()
        if not isinstance(cfg, dict):
            return
        mode = lowpower.motion(cfg)
        if mode == "off":
            return
        day = str(mw.col.sched.today)
        what = None
        counts, best = enabled(cfg), best_notify_enabled(cfg)
        steps = count_steps(cfg) if counts else []
        need_counts = bool(counts and steps)
        want_best = bool(best) and not moments.played("best_chip", day)
        facts = ((_facts() if _facts else None) or {}
                 if (want_best or (need_counts and "heatmap_deck_filter_enabled" not in cfg)) else {})
        scope = _deck_scope(cfg, facts) if (need_counts or want_best) else None
        best_rec = (best_before(facts.get("hist") or {}, facts.get("today_str") or "")
                    if want_best and facts and _scope_key(facts.get("deck_ids")) == _scope_key(scope) else None)
        need_best = best_rec is not None
        n = None
        if need_counts or need_best:
            n = today_count(scope)
            thresholds = []
            if need_counts:
                nxt = _next_count_step(steps, day)
                if nxt is not None:
                    thresholds.append(nxt)
            if need_best:
                thresholds.append(best_rec[0] + 1)
            if thresholds and n >= min(thresholds):
                what = _pick(n, facts, day, steps, need_counts, need_best, _best_rec=best_rec)
        if not what and progress_enabled(cfg):
            if not (scope is None and n == 0):
                psteps = prog_steps(cfg)
                if psteps:
                    from . import review_pill
                    did = review_pill._current_deck_id()
                    if did and _deck_prog_last(did, day) < psteps[-1]:
                        dp = _deck_progress(did)
                        if dp:
                            what = prog_pick(dp[0], dp[1], dp[2], day, psteps)
        if what:
            mw.reviewer.web.eval(chip_js(what, mode))
    except Exception:
        pass


def _fmt(n: int) -> str:
    return num(n)


def _ring(pct: int) -> str:
    return ('<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.2">'
            '<circle cx="8" cy="8" r="6" stroke-opacity=".28"/>'
            f'<circle cx="8" cy="8" r="6" pathLength="100" stroke-dasharray="{int(pct)} 100" '
            'stroke-linecap="round" transform="rotate(-90 8 8)"/></svg>')


def chip_js(what: dict, mode: str) -> str:
    if what["kind"] == "prog":
        conf = {"html": tx("{pct} done · {n} left", n=_fmt(what["left"])).replace("{pct}", f'<b>{what["pct"]}%</b>'), "icon": _ring(what["pct"]),
                "mode": mode, "sparks": 0, "gold": what["pct"] >= 75}
        return _CHIP_JS.replace("CONF", json.dumps(conf))
    big = what["kind"] == "best" or what["n"] >= 500
    if what["kind"] == "best":
        html = tx("New best · {n} cards").replace("{n}", f'<b>{_fmt(what["n"])}</b>')
        ic = icon("trophy", "14px", 2)
    else:
        html = tx("{n} cards today").replace("{n}", f'<b>{_fmt(what["n"])}</b>')
        ic = icon("star", "14px", 2).replace('fill="none"', 'fill="currentColor"')
    conf = {"html": html, "icon": ic, "mode": mode, "sparks": 12 if big else (6 if what["n"] >= 250 else 0),
            "gold": big}
    return _CHIP_JS.replace("CONF", json.dumps(conf))


# The chip lives on the page's body, over the card, and removes itself when it's done.
_CHIP_JS = """(function(){
  var S = CONF;
  var old = document.getElementById('hm-cm-chip'); if (old) old.remove();
  var still = S.mode === 'off' || (S.mode === 'system' && window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  var b = document.body, night = b.classList.contains('nightMode') || b.classList.contains('night_mode');
  var gold = night ? '#f0c35a' : '#b8860b';
  var bg = S.gold ? (night ? '#3a2f12' : '#f8ecc8') : (night ? '#202329' : '#ffffff');
  var line = S.gold ? (night ? '#7a6223' : '#e2c36e') : (night ? '#33373f' : '#dde0e6');
  var d = document.createElement('div');
  d.id = 'hm-cm-chip';
  d.style.cssText = 'position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:2147483000;display:flex;align-items:center;gap:6px;' +
    'height:28px;padding:0 12px;border-radius:999px;background:' + bg + ';border:1px solid ' + line + ';color:' + (night ? '#e5e7eb' : '#1c1f24') + ';' +
    'box-shadow:0 2px 10px rgba(0,0,0,' + (night ? '.35' : '.10') + ');font:600 12.5px -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;' +
    'white-space:nowrap;overflow:hidden;pointer-events:none;opacity:0;font-variant-numeric:tabular-nums';
  d.innerHTML = '<span style="position:absolute;top:0;bottom:0;left:0;width:40%;transform:translateX(-120%);' +
    'background:linear-gradient(100deg,transparent,rgba(255,255,255,' + (night ? '.18' : '.6') + '),transparent)"></span>' +
    '<span style="display:inline-flex;color:' + gold + '">' + S.icon + '</span><span>' + S.html + '</span>';
  b.appendChild(d);
  var T = 2600;
  if (still) {
    d.animate([{ opacity: 0 }, { opacity: 1, offset: .1 }, { opacity: 1, offset: .85 }, { opacity: 0 }], { duration: T });
  } else {
    d.animate([{ opacity: 0, transform: 'translate(-50%,-14px)' }, { opacity: 1, transform: 'translate(-50%,0)', offset: .12 },
               { opacity: 1, transform: 'translate(-50%,0)', offset: .84 }, { opacity: 0, transform: 'translate(-50%,-8px)' }],
              { duration: T, easing: 'ease-out' });
    d.firstChild.animate([{ transform: 'translateX(-120%)' }, { transform: 'translateX(320%)' }], { duration: 900, delay: 380, easing: 'ease-in-out' });
    if (S.sparks) setTimeout(function () {
      var r = d.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      for (var i = 0; i < S.sparks; i++) {
        var s = document.createElement('span'), a = i / S.sparks * Math.PI * 2 + Math.random() * .4, dist = 40 + Math.random() * 22;
        s.style.cssText = 'position:fixed;width:5px;height:5px;border-radius:50%;pointer-events:none;z-index:2147483000;background:' + gold +
          ';left:' + (cx - 2.5) + 'px;top:' + (cy - 2.5) + 'px';
        b.appendChild(s);
        s.animate([{ opacity: 1, transform: 'translate(0,0) scale(1)' },
                   { opacity: 0, transform: 'translate(' + Math.cos(a) * dist + 'px,' + Math.sin(a) * dist + 'px) scale(.4)' }],
                  { duration: 700 + Math.random() * 250, easing: 'cubic-bezier(.2,.7,.3,1)' }).onfinish = (function (s) { return function () { s.remove(); }; })(s);
      }
    }, 420);
  }
  setTimeout(function () { d.remove(); }, T + 50);
})();"""
