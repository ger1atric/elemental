"""
The ? marks in Settings: what each setting does, in plain words. Each key names the
settings window's control (an attribute, or "dict.key" for one kept in a dict), and
attach() puts a small ? after that control that shows the text when you hover it.
"""

from __future__ import annotations

from aqt.qt import (QSlider, QAbstractButton, QBoxLayout, QEvent, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QObject,
                    QPoint, QToolTip, QWidget, Qt)

from . import lang
from .lang import num, tx, txn

# Only the settings whose name doesn't already say what they do.
HELP = {
    # General
    "avg_combo": ("Your daily average is worked out over this stretch of time. When you hover a day, "
                  "it's compared against this average."),
    "chk_sep_months": "Each month in its own block, with a gap between.",
    "chk_forecast_shading": "In Volume view, future days in their own color, darker on days with more cards due.",
    "weeks_ahead_spin": "Empty weeks after this one when the heatmap opens. Scroll left for older history.",
    "time_scale_spin": "How many minutes it takes for a day to show up in full color. At Auto, your longest day sets the top.",
    "nc_scale_spin": "How many new cards it takes for a day to show up in full color. At Auto, your biggest day sets the top.",
    "journal_deck_combo": ("Where the Journal's automatic items count. Finished all reviews shows on a day you left "
                           "no reviews to study (or reached the deck's daily limit), and Finished all new cards the "
                           "same for new cards. Past days are worked out from your review history."),
    "chk_show_journal_mode": ("Adds a Journal view. The more you write in a day's note and list, the darker the day. "
                              "Click a day to add what you did."),
    "chk_show_focus_mode": ("Adds a Focus view, where each day is colored by how focused you were. A card counts "
                            "as focused if you answered it in about the time it normally takes you. "
                            "This needs Time Left turned on."),

    # Theme
    "chk_glass": "Makes the box around the heatmap look like frosted glass, so the background softly shows through.",
    "chk_low_power": ("For slower computers. Turns off the frosted-glass blur and all animations, here and in Live Stats. "
                      "On by itself when Anki's video driver is set to Software."),
    "animations_combo": ("Little touches like the graph drawing itself in, or today's square glowing when you "
                         "finish. Follow system turns them off if your computer is set to reduce motion, and "
                         "Always plays them regardless."),
    "chk_streak_marks": "A gold glow on the heatmap on every 100th day of a streak and each full year. The tooltip still notes them.",
    "chk_card_milestones": ("While you review, a small notification shows when you pass each number of cards "
                            "you pick for the day, then every 1,000 after the last. Click + to add a number "
                            "and × to remove one. Each plays once a day and follows the Animations setting."),
    "chk_deck_progress": ("While you review, a small notification shows when you're through each share of today's cards "
                          "in the deck (and its subdecks) that you pick, with how many are left. Each plays once per deck a day."),
    "chk_best_notify": "A small notification when today passes your best day so far. Plays once a day.",
    "chk_session_wrap": ("When you leave the review screen, the deck screen shows a summary of that session: "
                         "cards, time, retention and focus, your weaker topics, and missed cards you've forgotten "
                         "4 or more times. Close it with ×; it also goes away when you start reviewing again."),
    "chk_best_mark": "On a new best day, the heatmap draws a gold line from your old best day to today.",
    "blur_slider": "How blurry the background photo looks through the glass boxes. This includes the AnKing card boxes.",
    "opacity_slider": "How see-through the glass box is. Lower it to let more of the background show.",
    "ak_size": ("The size of your AnKing card text. Only in Anki on your computer; AnkiMobile and "
                "AnkiWeb keep the size set in the card styling."),
    "ak_column": "How wide the text can run before it wraps. Widen it if big text leaves only a few words per line.",
    "chk_glow_invert": "Flips the colors, so your quietest days stand out most.",
    "glow_slider": ("How far apart your quietest and busiest days look. Turn it up for bolder "
                    "differences, or down for a softer look that stays closer to your theme color. "
                    "It changes the Stats window's grid too."),
    "chk_monochrome": "Shows the stats bar numbers in your normal text color instead of green, yellow and red.",

    # Deck List
    "chk_modern": "Gives the deck list a fresh look, with rounded rows and colored badges for your New, Learning and Due counts.",
    "chk_deck_glass": "Puts your deck list in the same frosted-glass box as the heatmap.",
    "greet_name": "Shown in the greeting, like \"Good morning, Alex!\"",
    "chk_greet_line": "Now and then, something from your own reviews, like your biggest day or how many more cards you know than a year ago.",
    "chk_ratio": "Adds a little ring next to each deck that fills in as you get through today's cards.",
    "chk_count_pills": "Shows New, Learning and Due as colored pills. Turn it off for Anki's plain numbers.",
    "chk_home_dark": "Keeps the deck list dark when Anki is in light mode.",
    "chk_replace": ("Hides Anki's own \"Studied 120 cards in 25 minutes today\" line, since the heatmap "
                    "already tells you that."),

    # Reminders
    "chk_time_pill": "Shows when you'll be done with today's cards. You'll need Time Left turned on for this one.",
    "notice_more.notice_milestone": ("On the day your streak reaches a milestone (every 5, 10, 25, 50 or 100 days, "
                                     "a year, or 500 days), a short note says so. It stays all day, in case you "
                                     "missed the animation."),
    "chk_exam_countdown": "Counts down to your next exam. To add one, click a day on the heatmap and choose Add exam.",
    "chk_notice_backlog": "Lets you know how many review cards are overdue, but only once there are 20 or more.",
    "notice_more.notice_learning": ("Reminds you about learning cards that are coming back later today, "
                                    "once there's nothing else left to do."),
    "chk_notice_tomorrow": "Gives you a heads-up on tomorrow's reviews in the evening, or as soon as you're done for the day.",
    "notice_more.notice_this_week": ("Starting Wednesday, lets you know if this week is running well ahead of "
                                     "or behind last week, by 15% or more."),

    # Data
    "ret_min_input": ("Sets the color range for the Retention view. Days at or below the first number get the "
                      "lowest color, days at or above the second get the highest, and everything in between blends."),
    "chk_exclude_new_retention": "Leaves cards out of your retention until they graduate from their learning steps.",
    "speed_min_input": ("Sets the color range for the Speed view, in seconds per card. Anything faster than the "
                        "first number gets the best color, and anything slower than the second gets the worst."),
    "chk_exclude_idle": ("If you walk away in the middle of a card, the time it sat there can throw off your "
                         "stats. Cards that took longer than this are left out of your study time and seconds "
                         "per card. Your review count and retention don't change."),
    "chk_show_overview": "Also shows the heatmap on the screen you see after clicking a deck, the one with the Study Now button.",
    "chk_retention_scope": ("Works out retention from just the decks you pick below, while everything else still "
                            "counts all your decks. Handy when one deck, like a language deck, would pull your "
                            "retention up or down."),

    # Forecast
    "chk_fsrs_enabled": ("Uses FSRS, the memory model built into Anki, to predict your upcoming reviews. It "
                         "accounts for cards you'll forget and new cards you'll add. With it off, the forecast "
                         "just counts cards that are already scheduled. FSRS has to be turned on in Anki for "
                         "this to work."),
    "fsrs_ret_slider": ("The retention you're aiming for. Aiming higher means more reviews. It's best to match "
                        "what's set in your deck options."),
    "fsrs_new_cards_spin": ("How many new cards you plan to start on each of the days you pick. Set it to 0 to "
                            "only forecast cards you've already started."),
    "chk_fsrs_band": ("Shades in the range your reviews will probably fall in, based on how much your days "
                      "usually vary. It can't know about breaks or exam weeks ahead of time."),
    "fsrs_band_combo": ("How wide the shaded range is. The narrower one catches about 2 out of 3 days, and the "
                        "wider one about 6 out of 7."),
    "chk_fsrs_overhead": ("Counts every answer, including the extra steps for new and forgotten cards, so the "
                          "forecast lines up with the heatmap. With it off, only reviews of cards you've already "
                          "learned are counted, the same as Anki's own simulator."),
    "chk_custom_weights": ("Lets you type in your own FSRS parameters instead of using the ones from your deck "
                           "options. Most people won't need this."),
    "fsrs_deck_combo": "Picks which deck's FSRS settings the forecast uses. Most recent uses whichever deck you studied last.",

    # Day Details
    "day_topic_tag": ("When you click a day, your cards are grouped into topics by these tags. Leave it blank "
                      "to use AnKing's systems if you have them, or your subdecks if you don't."),
    "day_topic_level": ("How far down under that tag to go. At 1, cards are grouped by the tags right under it, "
                        "and 2 goes one level further."),
    "stats_topic_level": "How far down the topics go in the Stats window. Auto matches the setting above, up to 2.",

    # Time Left & Focus
    "chk_time_enabled": ("Estimates how long the rest of today's cards will take, based on how long your cards "
                         "have taken you in the past. It gets more accurate the more you review."),
    "chk_time_desk": "Includes the few seconds between cards, so the estimate matches what the clock actually says.",
    "chk_away_lookup": ("Your focus score already skips cards where you opened the editor or browser. Turn this "
                        "on to also skip cards where you switched to another app, if you only ever do that to "
                        "look things up."),
    "chk_reading_counts": ("Judges each card only by how long you spent on the question, so taking your time "
                           "with the answer won't hurt your focus score. It's off by default, because carefully "
                           "reading the back and zoning out look the same from the outside."),
    "chk_scroll_out": ("When you scroll a card yourself, you're reading it closely, so that card is left out "
                       "of your focus score. Anki's own jump to the answer doesn't count as scrolling."),
    "focus_lookup_key": ("Press this during a review to leave that card out of your focus score, like when you "
                         "stop to look something up."),

    # Review Pill
    "rp_style": ("Graph shows a small line of how your recent answers went. Numbers shows your percentage and "
                 "how many you can still miss. Only when I hover keeps Live Stats quiet until you hover over it."),
    "rp_target": ("The retention you're aiming for. Live Stats tells you how many more cards you can miss, or "
                  "how many you need to get right, to stay there."),
    "rp_window": "Whether your retention counts just today's reviews, or every review you've done in this deck.",
    "chk_rp_progress": ("A small ring in Live Stats that fills as you finish today's cards in "
                        "this deck and its subdecks. Hover Live Stats to see the count."),
    "chk_rp_focus": ("Live Stats turns amber when several recent cards took you a lot longer than usual. That can "
                     "be a sign your mind is wandering."),
    "rp_ring": ("A quick ring around Live Stats after each answer. It's green if the card took about as long as "
                "usual, and amber if it took longer. Cards you looked something up for don't get one."),
    "chk_rp_pomo": ("A countdown at the end of Live Stats. When a block ends, the break starts by itself, and "
                    "the next block starts when it's over. After the long break, a new set begins. Click Live Stats "
                    "to pause a block or end a break early. Hover it to end the session, or start a new one."),
    "rp_corner": ("With the Aether layout, the top corners are level with the top bar. If there isn't enough room, "
                  "Live Stats goes just below it."),
    "chk_rp_drag": "Live Stats stays below the top bar while this is on.",
    "chk_rp_pomo_pause": "The block only counts time on the review screen, so stepping away doesn't use it up.",
    "chk_rp_pomo_drift": ("When several cards in a row take much longer than usual, Live Stats offers a break "
                          "early. Needs Time Left turned on."),
    "chk_rp_pomo_chime": "A soft chime when a focus block runs out and when a break runs out. Ending one early from the pill stays quiet.",
    "chk_rp_pomo_notify": "A notification when a break ends, if you've switched away from Anki.",

    # Feedback
    "fb_diag": ("Sends along the add-on, Anki and system versions, which features you use, and your list of "
                "add-ons, so problems are easier to track down. It never includes your cards, decks or reviews."),

    # Card Browser
    "chk_tag_sidebar": "Tags you color stand out in the browser sidebar. Right-click a tag → Set Tag Color.",
    "chk_tag_dots": "Cards with a colored tag get a dot in that color at the start of their row.",
    "chk_beta_browser": ("A separate card browser built for suspending and unsuspending cards: decks or tags on "
                         "the left, suspended cards in yellow, and the card's Front, Back and Extra on the right. "
                         "Still being tested."),
    "chk_eb_tagger": ("For adding your own tags to a deck you already have, like your school's lecture tags. Pick the "
                      "tag yours sit under, and the Elemental Browser's card panel suggests one for each card. It "
                      "learns from the tags you've added so far and gets better as you go. Needs AI search."),
    "chk_tag_inherit": ("Color a tag and every tag under it gets the same color, unless it has its own. "
                        "Turn off to color only the tags you picked."),
}


_TIP_DROP = 16


class HelpMark(QLabel):
    """A small ? that shows its text right away on hover."""

    def __init__(self, text, parent=None):
        super().__init__("?", parent)
        self.setObjectName("hmHelp")
        self.help = text
        self.setFixedSize(15, 15)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)

    def _tip(self):
        # Long ones wrap at a comfortable width; short ones stay one line.
        if len(self.help) <= 60:
            return f"<p style='white-space:pre'>{self.help}</p>"
        return f'<table width="280" cellpadding="0" cellspacing="0"><tr><td>{self.help}</td></tr></table>'

    def enterEvent(self, e):
        # Qt drops a tooltip about 16px below the point it's given (to clear the
        # pointer), so aim above it: the tip opens beside the ?, level with it.
        QToolTip.showText(self.mapToGlobal(QPoint(self.width() + 6, -2 - _TIP_DROP)),
                          self._tip(), self, self.rect())
        super().enterEvent(e)

    def leaveEvent(self, e):
        QToolTip.hideText()
        super().leaveEvent(e)

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:     # already showing, from enterEvent
            return True
        return super().event(e)


class _Follow(QObject):
    """Hides a ? along with its setting when the page hides that setting."""

    def __init__(self, mark, parent):
        super().__init__(parent)
        self.mark = mark

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.Hide:
            self.mark.hide()
        elif e.type() == QEvent.Type.Show:
            self.mark.show()
        return False


def _resolve(dlg, key):
    name, _, item = key.partition(".")
    w = getattr(dlg, name, None)
    if item and isinstance(w, dict):
        w = w.get(item)
    return w if isinstance(w, QWidget) else None


def _holder(layout, w):
    """The layout directly holding w, searched from layout down."""
    if layout is None:
        return None
    if layout.indexOf(w) >= 0:
        return layout
    for i in range(layout.count()):
        sub = layout.itemAt(i).layout()
        found = _holder(sub, w) if sub is not None else None
        if found is not None:
            return found
    return None


def _wrap(w, mark):
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    row.addWidget(w)
    row.addWidget(mark)
    row.addStretch()
    return row


def _place(w, mark):
    """Put mark just after w, keeping w where it was. False if it can't."""
    lbl = getattr(w, "_hm_lbl", None)       # a setting made into a row: the ? goes after the row's name
    if lbl is not None:
        try:
            row = lbl.parentWidget().layout()
            i = row.indexOf(lbl)
            if i >= 0:
                row.insertWidget(i + 1, mark, 0, Qt.AlignmentFlag.AlignVCenter)
                return True
        except Exception:
            pass
    parent = w.parentWidget()
    lay = None
    while parent is not None and lay is None:
        lay = _holder(parent.layout(), w)
        parent = parent.parentWidget() if lay is None else parent
    if lay is None:
        return False
    if isinstance(lay, QFormLayout):
        row, role = lay.getWidgetPosition(w)
        lay.removeWidget(w)
        box = QWidget()
        box.setLayout(_wrap(w, mark))
        lay.setWidget(row, role, box)
        return True
    if isinstance(lay, QGridLayout):
        idx = lay.indexOf(w)
        r, c, rs, cs = lay.getItemPosition(idx)
        col = lay.property("hmHelpCol")
        if col is not None and isinstance(w, QSlider):
            # a slider row in a lined-up grid: the ? in its own column, after the value
            lay.addWidget(mark, r, int(col), 1, 1, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            return True
        lay.removeWidget(w)
        box = QWidget()
        box.setLayout(_wrap(w, mark))
        lay.addWidget(box, r, c, rs, cs)
        return True
    if isinstance(lay, QBoxLayout):
        idx = lay.indexOf(w)
        if lay.direction() in (QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.RightToLeft):
            # A row: after the setting and the boxes that go with it (a number, a value
            # label), stopping at a gap or the next checkbox or button
            end = idx + 1
            while not isinstance(w, QAbstractButton) and end < lay.count():
                nxt = lay.itemAt(end).widget()
                if nxt is None or isinstance(nxt, QAbstractButton):
                    break
                end += 1
            lay.insertWidget(end, mark, 0, Qt.AlignmentFlag.AlignVCenter)
            return True
        lay.removeWidget(w)
        lay.insertLayout(idx, _wrap(w, mark))
        return True
    return False


def attach(dlg, root=None):
    """Add a ? after each setting in HELP that the settings window has.
    When root is given, only attach to widgets inside root (for deferred per-page mounting)."""
    if root is None and getattr(dlg, "_defer_help_attach", False):
        return
    for key, text in HELP.items():
        w = _resolve(dlg, key)
        if w is None:
            continue
        w = getattr(w, "_hm_seg", None) or w        # a dropdown shown as a segmented control
        if getattr(w, "_hm_help_attached", False):
            continue
        if root is not None and not root.isAncestorOf(w):
            continue
        text = tx(text)
        mark = HelpMark(text)
        if not _place(w, mark):
            mark.deleteLater()
            continue
        w._hm_help_attached = True
        w.setToolTip(text)
        mark.setVisible(not w.isHidden())
        w.installEventFilter(_Follow(mark, w))
