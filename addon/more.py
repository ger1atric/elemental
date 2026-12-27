"""
The developer's other add-on (Realm Empires) and a thumbs up on AnkiWeb: cards for What's New and
Settings → Support Elemental. The home screen asks for a thumbs up now and then, for a day at a time:
under the greeting (greetings.py) two weeks after an update, among the deck list's reminders ten days
later, and each again every three weeks, until it's clicked or closed. The game's card is left out where the game is installed, and
on a phone, where it hasn't been tried.
"""

from __future__ import annotations

import datetime
import os
import traceback

from aqt import mw
from aqt.qt import *
from aqt.utils import openLink

from . import touch
from .icons import icon
from .lang import tx

ELEMENTAL, REALM = 1782362167, 303879458
WAIT, EVERY, LATER = 14, 21, 10     # days: before the first time, between two in the same place, from the greeting to the reminders
_PICS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "whatsnew")


def show_realm() -> bool:
    if touch.phone():
        return False
    try:
        folder = mw.addonManager.addonsFolder()
        return not any(os.path.isdir(os.path.join(folder, n)) for n in (str(REALM), "realm_empires"))
    except Exception:
        return False


def turn(cfg: dict, today: datetime.date | None = None) -> str:
    """Where the home screen asks today: "greeting", "reminders" or, on most days, ""."""
    start = cfg.get("thumb_from") or 0
    if cfg.get("thumb_done") or not start:
        return ""
    if today is None:
        today = datetime.datetime.fromtimestamp(int(mw.col.sched.day_cutoff) - 86400 + 7200).date()
    days = (today - datetime.date.fromtimestamp(start)).days - WAIT
    return {0: "greeting", LATER: "reminders"}.get(days % EVERY, "") if days >= 0 else ""


def ask_words() -> list:
    return [tx("Enjoying Elemental?"), tx("Give it a thumbs up")]


def ask_line(cfg: dict) -> str:
    """The reminder's HTML on its day, else ""."""
    if turn(cfg) != "reminders":
        return ""
    return (f'<span class="hm-note-ic blue">{icon("thumb")}</span><span>{tx("Enjoying Elemental?")}</span>'
            f'<span class="hm-note-w hm-note-a" role="button" onclick="pycmd(\'heatmap:thumb:up\')">{tx("Give it a thumbs up")}</span>'
            f'<span class="hm-note-x" role="button" aria-label="{tx("Close")}" onclick="pycmd(\'heatmap:thumb:no\')">×</span>')


def thumbs_up(done=None) -> None:
    """Opens the rating page. done: called so the reminder never shows."""
    openLink(f"https://ankiweb.net/shared/review/{ELEMENTAL}")
    if done:
        done()


def _get_realm(btn: QPushButton) -> None:
    """Installs the game with Anki's own installer; its page on AnkiWeb if that can't be used."""
    parent = btn.window()

    def finished(log) -> None:
        try:
            if any(isinstance(entry, aqt_addons.InstallOk) for _id, entry in log):
                btn.setText(tx("Restart Anki to play"))
                btn.setEnabled(False)
            else:
                aqt_addons.show_log_to_user(parent, log)
        except RuntimeError:        # the window was closed meanwhile
            pass

    try:
        import aqt.addons as aqt_addons
        aqt_addons.download_addons(parent, mw.addonManager, [REALM], finished)
    except Exception:
        traceback.print_exc()
        openLink(f"https://ankiweb.net/shared/info/{REALM}")


def _card(margins) -> tuple[QFrame, QVBoxLayout, QHBoxLayout]:
    card = QFrame()
    card.setObjectName("hmCard")
    v = QVBoxLayout(card)
    v.setContentsMargins(*margins)
    v.setSpacing(12)
    row = QHBoxLayout()
    row.setSpacing(12)
    return card, v, row


def _words(row: QHBoxLayout, title: str, body: str, c: dict) -> None:
    # centred by the row: stretches around the text made a card on its own as tall as the page
    v = QVBoxLayout()
    v.setSpacing(2)
    for text, css in ((title, f"font-size: 14px; font-weight: 600; color: {c['text']};"),
                      (body, f"font-size: 12px; color: {c['sub']};")):
        lab = QLabel(text)
        lab.setWordWrap(True)
        lab.setStyleSheet(css)
        v.addWidget(lab)
    row.addLayout(v, 1)
    row.setAlignment(v, Qt.AlignmentFlag.AlignVCenter)


def _button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setAutoDefault(False)         # Return still means "Got it" or Save
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def realm_card(c: dict, Shot, beside: bool = False) -> QFrame:
    """beside: the picture to the left of the words rather than above them (a wide window)."""
    card, v, row = _card((14, 14, 14, 14))
    shot = Shot(os.path.join(_PICS, "realm_empires.webp"), c["border"])
    if shot.ok():
        if beside:
            shot.setFixedSize(290, shot.heightForWidth(290))
            row.addWidget(shot, 0, Qt.AlignmentFlag.AlignVCenter)
            row.setSpacing(16)
        else:
            v.addWidget(shot)
    logo = QPixmap(os.path.join(_PICS, "realm_logo.png"))
    if not logo.isNull() and not beside:
        logo = logo.scaled(88, 88, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        logo.setDevicePixelRatio(2)
        pic = QLabel()
        pic.setPixmap(logo)
        row.addWidget(pic, 0, Qt.AlignmentFlag.AlignVCenter)
    _words(row, "Realm Empires", tx("My other add-on: a strategy game you play by doing your Anki reviews. Build cities, "
                                    "explore the map and play with friends or against the computer. Free, in beta."), c)
    get = _button(tx("Get it"))
    get.setObjectName("hmPrimary")
    get.clicked.connect(lambda *_: _get_realm(get))
    row.addWidget(get, 0, Qt.AlignmentFlag.AlignVCenter)
    v.addLayout(row)
    return card


def thumb_card(c: dict, icon_path, done) -> QFrame:
    card, v, row = _card((16, 14, 14, 14))
    path = icon_path("thumb", c["accent"])
    if path:
        pic = QLabel()
        pic.setPixmap(QIcon(path).pixmap(QSize(22, 22)))
        row.addWidget(pic, 0, Qt.AlignmentFlag.AlignVCenter)
    _words(row, tx("Enjoying Elemental?"), tx("A thumbs up on AnkiWeb helps keep it in development."), c)
    b = _button(tx("Give a thumbs up"))
    b.clicked.connect(lambda *_: thumbs_up(done))
    row.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
    v.addLayout(row)
    return card
