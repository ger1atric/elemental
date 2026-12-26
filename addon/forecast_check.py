"""
Forecast check: how close the FSRS forecast comes to what you actually did.

Two things per past day:

- Rebuilt forecast (hindcast): the forecast's own pieces, worked out from only what was
  known the night before, with the new cards you actually added. Your review history is
  read once and replayed card by card:
    - the cards due that day (each review records the interval it set; "Set due date",
      Reschedule and Forget move or clear a card's day),
    - the part of an overdue pile you get to, at the rate you'd been clearing yours (as the
      live forecast spreads a backlog),
    - relearning answers from lapses, at your lapse rates over the 90 days before,
    - learning answers for the new cards started that day and the two before, from how
      many answers your new cards took in the weeks before.
  It tests the model itself, not the new-card plan.
- Saved forecast: what the heatmap actually showed the day before, from the small log the
  forecast keeps (forecast_band.log_forecast), where there is one.

Both are compared with every answer you gave that day (as the heatmap counts them).
"""

from __future__ import annotations

import datetime
import math
import time
from datetime import timedelta

from . import forecast_band

from . import lang
from .lang import num, tx, txn

LAPSE_DAYS = 90         # lapse rates from the days before (as the live forecast)
BACKLOG_DAYS = 56       # backlog clearing rate from the days before (forecast_band.backlog_rate)
LEARN_FROM = 56         # learning answers per new card from cards started 8 weeks to 1 week before
LEARN_SKIP = 7
WINDOWS = (30, 60, 90, 180)


def _ordinal(ms: int, rollover: int) -> int:
    return datetime.datetime.fromtimestamp(ms / 1000 - rollover * 3600).date().toordinal()


def check(col, dids, today, rollover, days_back, learning_steps=2, relearning_steps=1,
          scope=None) -> dict:
    """{"days": [...], "stats": {...}} for the days_back days before today.

    Each day: date, actual answers (and how many were learning answers), new cards started,
    the rebuilt forecast and its parts, and the saved forecast (None when not logged)."""
    t = today.toordinal()
    first = t - days_back
    cutoff = forecast_band._day_bounds(today, rollover, 0)[1]
    # day 0 of the cards table's due numbers (review cards' due is a day number)
    base = datetime.datetime.fromtimestamp(time.time() - rollover * 3600).date().toordinal() - col.sched.today
    # every review of the scope's cards, oldest first per card (deleted cards drop out)
    where = f"AND c.did IN ({','.join(map(str, dids))})" if dids else ""
    rows = col.db.all(f"""
        SELECT r.cid, r.id, r.type, r.ivl, r.ease, r.lastIvl, c.queue, c.type, c.due
        FROM revlog r JOIN cards c ON r.cid = c.id
        WHERE 1 = 1 {where}
        ORDER BY r.cid, r.id
    """)

    n = days_back
    due = [0] * n               # cards due that day
    over = [0] * (n + 1)        # overdue cards at the start of the day (difference array)
    actual = [0] * n
    learn_ans = [0] * n
    # per history day (ordinal → count), for the rolling rates
    rev, rev_fail, rel, rel_fail = {}, {}, {}, {}
    late, late_days = {}, {}
    started, lp = {}, {}        # new cards started; their learning answers on day 0, 1, 2+
    new_win = [0] * n

    def add(dct, k, v=1):
        dct[k] = dct.get(k, 0) + v

    def span(a, b, due_day):
        """State "due on due_day" holds for days a..b (inclusive)."""
        a, b = max(a, first), min(b, t - 1)
        if a > b or due_day is None:
            return
        if a <= due_day <= b:
            due[due_day - first] += 1
        lo = max(a, due_day + 1)
        if lo <= b:
            over[lo - first] += 1
            over[b - first + 1] -= 1

    def card(evs, later, queue, ctype, cdue):
        """Replay one card's reviews before today. later: its first review from today on.

        Cards get rescheduled without a review (FSRS Helper's load balancing and sibling
        spreading, Reschedule on change): the next review's "interval before" (lastIvl), or
        for the last review the card's own due day, says where it really was. The day it
        moved isn't recorded, so it counts from the review before."""
        prev_day = due_day = start_day = None
        for j, (d, rtype, ivl, ease, _last) in enumerate(evs):
            if prev_day is not None:
                span(prev_day + 1, d, due_day)
            if rtype < 4:
                if start_day is None:
                    start_day = d
                    add(started, d)
                    if first <= d < t:
                        new_win[d - first] += 1
                if rtype == 0:
                    k = min(max(d - start_day, 0), 2)
                    lp[(start_day, k)] = lp.get((start_day, k), 0) + 1
                if first <= d < t:
                    actual[d - first] += 1
                    if rtype == 0:
                        learn_ans[d - first] += 1
                if rtype == 1:
                    add(rev, d)
                    if ease == 1:
                        add(rev_fail, d)
                    if due_day is not None and d - due_day >= 1:
                        add(late, d)
                        add(late_days, d, d - due_day)
                elif rtype == 2:
                    add(rel, d)
                    if ease == 1:
                        add(rel_fail, d)
                if ivl > 0:
                    due_day = d + ivl
                elif ivl < 0:           # a learning step: back the next day if not finished today
                    due_day = d + max(1, round(-ivl / 86400))
            elif rtype == 4:            # Forget (new again) or Set due date
                due_day = d + ivl if ivl > 0 else None
                if ivl <= 0:
                    start_day = None
            elif rtype == 5 and ivl > 0:     # rescheduled
                due_day = d + ivl
            if ivl > 0 and rtype != 4:
                nxt = evs[j + 1] if j + 1 < len(evs) else later
                if nxt is not None:
                    if nxt[1] == 1 and nxt[4] > 0:
                        due_day = d + nxt[4]
                elif ctype == 2 and queue in (2, -2, -3):
                    due_day = base + cdue
            prev_day = d
        # a suspended card counts as suspended from its last review on (the day isn't
        # recorded), as the live forecast leaves suspended cards out
        if prev_day is not None and queue != -1:
            span(prev_day + 1, t - 1, due_day)

    cur, evs, later, info = None, [], None, None
    for cid, rid, rtype, ivl, ease, last_ivl, queue, ctype, cdue in rows:
        if cid != cur:
            if evs:
                card(evs, later, *info)
            cur, evs, later, info = cid, [], None, (queue, ctype, cdue)
        if rid >= cutoff:
            if later is None:
                later = (None, rtype, ivl, ease, last_ivl)
            continue
        evs.append((_ordinal(rid, rollover), rtype, ivl, ease, last_ivl))
    if evs:
        card(evs, later, *info)

    def window_sum(dct, lo, hi):
        return sum(v for k, v in dct.items() if lo <= k < hi)

    saved = {}
    if scope:
        entries = forecast_band._load_log()["scopes"].get(scope) or {}
        for made, values in entries.items():
            try:
                m = datetime.date.fromisoformat(made).toordinal()
            except ValueError:
                continue
            if values and first <= m + 1 < t:
                saved[m + 1] = values[0]

    days = []
    run = 0
    cache = {}
    for i in range(n):
        D = first + i
        run += over[i]
        # rates as they were before this day (worked out once a week: they move slowly)
        wk = D - (D - first) % 7
        if wk not in cache:
            nr = window_sum(rev, wk - LAPSE_DAYS, wk)
            lapse = window_sum(rev_fail, wk - LAPSE_DAYS, wk) / nr if nr else 0.1
            nrl = window_sum(rel, wk - LAPSE_DAYS, wk)
            rfail = min(window_sum(rel_fail, wk - LAPSE_DAYS, wk) / nrl, 0.99) if nrl else 0.0
            scale = 1 + lapse * relearning_steps / max(1e-9, 1 - rfail)
            ld = window_sum(late_days, wk - BACKLOG_DAYS, wk)
            rate = min(1.0, window_sum(late, wk - BACKLOG_DAYS, wk) / ld) if ld else 1.0
            lo, hi = wk - LEARN_FROM, wk - LEARN_SKIP
            ns = window_sum(started, lo, hi)
            if ns >= 20:
                prof = [sum(v for (s, k), v in lp.items() if k == j and lo <= s < hi) / ns for j in range(3)]
            else:
                prof = [float(learning_steps), 0.0, 0.0]
            cache[wk] = (scale, rate, prof)
        scale, rate, prof = cache[wk]
        reviews = due[i] + run * rate
        learning = sum(prof[j] * (new_win[i - j] if i - j >= 0 else
                                  started.get(D - j, 0)) for j in range(3))
        pred = reviews * scale + learning
        days.append({
            "date": datetime.date.fromordinal(D).isoformat(),
            "actual": actual[i], "learn": learn_ans[i], "new": new_win[i],
            "pred": round(pred, 1), "due": due[i], "backlog": run, "fromBacklog": round(run * rate, 1),
            "relearn": round(reviews * (scale - 1), 1), "predLearn": round(learning, 1),
            "saved": saved.get(D),
        })
    return {"days": days, "stats": stats(days)}


def _summary(pairs) -> dict | None:
    """Typical miss (median share of the day's answers), bias (answers per day the forecast
    ran low by; negative = ran high) and days within 10%, for (forecast, actual) pairs."""
    pairs = [(f, a) for f, a in pairs if a > 0]
    if not pairs:
        return None
    misses = sorted(abs(a - f) / a for f, a in pairs)
    mid = len(misses) // 2
    median = misses[mid] if len(misses) % 2 else (misses[mid - 1] + misses[mid]) / 2
    return {
        "n": len(pairs),
        "miss": round(median, 4),
        "bias": round(sum(a - f for f, a in pairs) / len(pairs), 1),
        "within10": round(sum(1 for m in misses if m <= 0.10) / len(misses), 3),
    }


def stats(days) -> dict:
    plain = [d for d in days if not d["new"]]
    with_new = [d for d in days if d["new"]]
    saved = [d for d in days if d["saved"] is not None]
    return {
        "rebuilt": {
            "plain": _summary((d["pred"], d["actual"]) for d in plain),
            "new": _summary((d["pred"], d["actual"]) for d in with_new),
        },
        "saved": {
            "plain": _summary((d["saved"], d["actual"]) for d in saved if not d["new"]),
            "new": _summary((d["saved"], d["actual"]) for d in saved if d["new"]),
        },
    }


# ──────────────────────────────────────────────────────────────
# The window
# ──────────────────────────────────────────────────────────────
def open_dialog(parent, did, learning_steps, relearning_steps) -> None:
    """Settings → FSRS forecast → Check forecast against history. did: the forecast's deck
    (0 = all decks)."""
    dlg = ForecastCheckDialog(parent, did, learning_steps, relearning_steps)
    dlg.exec()


def _vivid(color: str, against: str, minimum: float) -> str:
    """color made to stand out on `against` by lightness alone (hue kept, saturation at least
    0.6), so a theme's dim accent still draws a clearly colored line."""
    import colorsys
    from .elemental_browser import _contrast, _lum, _rgb
    r, g, b = _rgb(color)
    h, l, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    sat = max(sat, 0.6)
    step = 0.02 if _lum(against) < 0.5 else -0.02
    out = color
    for _ in range(50):
        out = "#%02x%02x%02x" % tuple(round(v * 255) for v in colorsys.hls_to_rgb(h, l, sat))
        if _contrast(out, against) >= minimum or not 0.0 < l < 1.0:
            break
        l = min(1.0, max(0.0, l + step))
    return out


def _night() -> bool:
    try:
        from aqt.theme import theme_manager
        return bool(theme_manager.night_mode)
    except Exception:
        return False


try:
    from aqt.qt import QDialog as _QDialog
except Exception:       # outside Anki (tests): the calculation above still imports
    _QDialog = object


class ForecastCheckDialog(_QDialog):
    def __init__(self, parent, did, learning_steps, relearning_steps):
        import json
        from aqt import mw
        from aqt.qt import QVBoxLayout, Qt
        from aqt.webview import AnkiWebView
        from . import forecast_check_page
        super().__init__(parent)
        self.setWindowTitle(tx("Forecast check"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        night, tokens = _night(), None
        try:        # the Elemental Browser's look: its light/dark choice and theme
            from . import elemental_browser
            night = elemental_browser._eb_night()
            tokens = elemental_browser.theme_tokens(elemental_browser.theme_key(), night)
            if tokens:      # a theme's accent can be a dim selection color: keep the marks visible
                tokens["c-pred"] = _vivid(tokens["accent"], tokens["panel"], 4.0)
                tokens["c-saved"] = _vivid(tokens["st-l"], tokens["panel"], 3.0)
        except Exception:
            pass
        bg = tokens["panel"] if tokens else ("#0e1013" if night else "#ffffff")
        self.setStyleSheet(f"QDialog {{ background: {bg}; }}")
        self.resize(980, 720)
        try:
            from aqt.utils import restoreGeom
            restoreGeom(self, "forecastCheck")
        except Exception:
            pass
        col = mw.col
        self._dids = forecast_band.scope_dids(col, [did]) if did else None
        self._scope = forecast_band.scope_key([did] if did else None)
        self._steps = (int(learning_steps), int(relearning_steps))
        self._rollover = int(col.conf.get("rollover", 4) if hasattr(col, "conf") else 4)
        name = ""
        if did:
            try:
                name = col.decks.name(did)
            except Exception:
                name = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.web = AnkiWebView(self, title="forecast check")
        self.web.set_bridge_command(self._on_cmd, self)
        lay.addWidget(self.web)
        init = {"night": night, "tokens": tokens, "deck": name, "window": 60, "windows": list(WINDOWS)}
        self.web.setHtml(lang.page(forecast_check_page.PAGE).replace("__INIT__", json.dumps(init)))

    def _on_cmd(self, cmd: str):
        if cmd.startswith("fc:window:"):
            try:
                days = int(cmd.split(":")[2])
            except ValueError:
                return None
            if days in WINDOWS:
                self._run(days)
        return None

    def _run(self, days: int) -> None:
        import json
        from aqt.operations import QueryOp
        today = datetime.datetime.fromtimestamp(time.time() - self._rollover * 3600).date()
        ls, rs = self._steps

        def ok(res):
            try:
                self.web.eval(f"window.FC && FC.data({json.dumps(res)});")
            except RuntimeError:
                pass

        def failed(err):
            try:
                self.web.eval(f"window.FC && FC.error({json.dumps(str(err))});")
            except RuntimeError:
                pass

        QueryOp(parent=self, op=lambda col: check(col, self._dids, today, self._rollover, days, ls, rs, self._scope),
                success=ok).failure(failed).run_in_background()

    def done(self, r):
        try:
            from aqt.utils import saveGeom
            saveGeom(self, "forecastCheck")
        except Exception:
            pass
        super().done(r)
