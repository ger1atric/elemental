# Elemental (formerly Interactive Heatmap)
# Copyright (c) 2026 Jerry Shen
# License: MIT

import datetime
import functools
import time
import json
import os
import math
import traceback
import html as _html
import re
import sys
import types
import weakref
import aqt
from datetime import timedelta, date
from aqt import mw, gui_hooks
from aqt.qt import *
from aqt.utils import showInfo, askUser, openFolder, tooltip, tr as anki_tr
from . import config_file, device_sync, lang
from .lang import num, tx, txn
try:
    lang.use((config_file.read(__name__) or {}).get("language"))      # before the rest: some of them hold texts
except Exception:
    print(traceback.format_exc())
from . import themes, changelog, brand, startup_cache
from . import photo_packs, photo_window, pictures
photo_packs.load()
if sys.platform in ("darwin", "ios", "android") or os.path.exists(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "mac_themes.json")):
    # (on a phone too: it can show themes that were made on a Mac)
    from . import mac_wallpapers
    mac_wallpapers.load()
else:
    class _NoMacWallpapers:
        ON = False
        state = {"key": None, "name": "", "s": "", "done": 0, "total": 0, "err": ""}

        @staticmethod
        def load():
            pass

        @staticmethod
        def busy(key=None):
            return False

        @staticmethod
        def ready(key=None):
            return False

        @staticmethod
        def forget_error():
            pass

        @staticmethod
        def listed():
            return []

    mac_wallpapers = _NoMacWallpapers


def _log_exc():
    """The current traceback, to stdout: Anki shows anything on stderr as an error
    popup, so this is for errors the add-on already works around."""
    print(traceback.format_exc())


try:
    from PyQt6.QtGui import QPolygonF
except ImportError:
    try:
        from PyQt5.QtGui import QPolygonF
    except ImportError:
        QPolygonF = None

ADDON_NAME = "Elemental"
VERSION = "2.3.2"

_home_dark_now = False      # while the home page draws with "Always dark" on (_HomeDark)


def _is_dark_mode():
    """Check if Anki is in dark mode (or the home page is drawing with "Always dark" on)."""
    if _home_dark_now:
        return True
    try:
        from aqt.theme import theme_manager
        return theme_manager.night_mode
    except:
        return False


def _home_always_dark() -> bool:
    """The "Always dark" setting (read raw: get_config itself asks _is_dark_mode). While a
    config is held (a Settings preview drawing unsaved choices), that one."""
    if _cfg_held is not None:
        return bool(_cfg_held.get("home_always_dark", False))
    try:
        return bool((config_file.read(__name__) or {}).get("home_always_dark", False))
    except Exception:
        return False


class _HomeDark:
    """While the home page draws: dark if Anki is, or if "Always dark" is on."""
    def __enter__(self):
        global _home_dark_now
        self.prev = _home_dark_now
        config_file.hold(True)
        _home_dark_now = _home_always_dark()

    def __exit__(self, *_exc):
        global _home_dark_now
        _home_dark_now = self.prev
        config_file.hold(False)
        return False

def _bullet_indent() -> int:
    """How wide a release-note bullet ("•" and two spaces) is at 12px, so wrapped lines line up."""
    try:
        f = QFont(QApplication.font())
        f.setPixelSize(12)
        return max(8, QFontMetrics(f).horizontalAdvance("\u2022\u00a0\u00a0"))
    except Exception:
        return 12


def _release_notes_html(releases, text, subtext, accent, headings=True):
    """Release notes as rich text: each release's version and date, then its notes."""
    font = "font-family: -apple-system, sans-serif;"
    out = []
    for ri, r in enumerate(releases):
        if headings:
            out.append(f'<p style="{font} font-size: 12px; font-weight: 700; color: {accent}; '
                       f'letter-spacing: .5px; margin: 6px 0 12px 0;">VERSION {r["version"]}'
                       f'<span style="color: {subtext}; font-weight: 400;">&nbsp;&nbsp;·&nbsp;&nbsp;{r["date"]}</span></p>')
        for ni, note in enumerate(r["notes"]):
            title, body = note[0], note[1]
            # No gap after the very last note: the card's own padding ends it
            gap = 0 if (ri == len(releases) - 1 and ni == len(r["notes"]) - 1) else 14
            if not body:
                out.append(f'<p style="{font} font-size: 13px; font-weight: 600; color: {text}; margin: 0 0 {gap}px 0;">{title}</p>')
                continue
            lead, body = body if isinstance(body, tuple) else ("", body)
            lst = isinstance(body, list)
            out.append(f'<p style="{font} font-size: 13px; font-weight: 600; color: {text}; margin: 0 0 {7 if lst and not lead else 3}px 0;">{title}</p>')
            if lead:
                out.append(f'<p style="{font} font-size: 12px; line-height: 135%; color: {subtext}; margin: 0 0 6px 0;">{lead}</p>')
            if lst:     # bullets: one paragraph each, wrapped lines hang under the text
                # (not a table: Qt adds an empty line after every table, and spaces lines in a cell oddly)
                ind = _bullet_indent()
                for bi, b in enumerate(body):
                    out.append(f'<p style="{font} font-size: 12px; color: {subtext}; margin: 0 0 {gap if bi == len(body) - 1 else 3}px {ind}px; '
                               f'text-indent: -{ind}px;">•&nbsp;&nbsp;{b}</p>')
            else:
                out.append(f'<p style="{font} font-size: 12px; line-height: 135%; color: {subtext}; margin: 0 0 {gap}px 0;">{body}</p>')
    return "".join(out)


_WEBP_DECODE_OK = None


def _webp_can_decode():
    """Whether Qt or mac_images can decode WebP in this build (cached once)."""
    global _WEBP_DECODE_OK
    if _WEBP_DECODE_OK is None:
        if sys.platform in ("ios", "darwin"):
            _WEBP_DECODE_OK = True
        else:
            try:
                _WEBP_DECODE_OK = b"webp" in QImageReader.supportedImageFormats()
            except Exception:
                _WEBP_DECODE_OK = False
    return _WEBP_DECODE_OK


def _webp_size(path):
    """Read (width, height) from a WebP header without decoding pixels."""
    try:
        with open(path, "rb") as f:
            h = f.read(30)
        if len(h) < 30 or h[:4] != b"RIFF" or h[8:12] != b"WEBP":
            return None
        chunk = h[12:16]
        if chunk == b"VP8X":
            return QSize(1 + int.from_bytes(h[24:27], "little"),
                         1 + int.from_bytes(h[27:30], "little"))
        if chunk == b"VP8 " and h[23:26] == b"\x9d\x01\x2a":
            return QSize(int.from_bytes(h[26:28], "little") & 0x3FFF,
                         int.from_bytes(h[28:30], "little") & 0x3FFF)
        if chunk == b"VP8L" and h[20] == 0x2F:
            bits = int.from_bytes(h[21:25], "little")
            return QSize((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
    except Exception:
        pass
    return None


class _Shot(QWidget):
    """A screenshot in a release note: as wide as the card, rounded corners, a hairline border.
    Only probes dimensions on construction; full pixmap decoding is deferred until first paint."""

    def __init__(self, path, border):
        super().__init__()
        self._path = path
        self._pix = None
        self._size = self._probe_size(path)
        self.border = QColor(border)
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)
        self.setMinimumWidth(200)

    @staticmethod
    def _probe_size(path):
        if not path or not os.path.exists(path):
            return QSize()
        sz = _webp_size(path) if path.lower().endswith(".webp") and _webp_can_decode() else None
        if sz is not None and sz.isValid() and sz.width() > 0 and sz.height() > 0:
            return sz
        sz = QImageReader(path).size()
        if sz.isValid() and sz.width() > 0 and sz.height() > 0:
            return sz
        small = os.path.join(os.path.dirname(path), pictures.SMALL,
                             os.path.splitext(os.path.basename(path))[0] + ".jpg")
        if os.path.exists(small):
            sz = QImageReader(small).size()
            if sz.isValid() and sz.width() > 0 and sz.height() > 0:
                return sz
        return QSize()

    def _load(self):
        if self._pix is None:
            pm = QPixmap(self._path)
            if pm.isNull():
                pm = QPixmap.fromImage(pictures.read(self._path) or QImage())
            self._pix = pm
            if not pm.isNull() and pm.size() != self._size:
                self._size = pm.size()
                self.updateGeometry()
        return self._pix

    @property
    def pix(self):
        return self._load()

    def ok(self):
        if self._size.isValid() and self._size.width() > 0 and self._size.height() > 0:
            return True
        return not self._load().isNull()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        sz = self._size if self._size.isValid() else self._load().size()
        return round(w * sz.height() / max(1, sz.width()))

    def sizeHint(self):
        return QSize(480, self.heightForWidth(480))

    def paintEvent(self, _e):
        pix = self._load()
        if pix.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        h = r.width() * pix.height() / max(1, pix.width())
        r.setHeight(min(r.height(), h))
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.setClipPath(path)
        p.drawPixmap(r, pix, QRectF(pix.rect()))
        p.setClipping(False)
        p.setPen(QPen(self.border, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.end()


def _try_feature(what, settings=None):
    """The "Try it" button in a release note."""
    if what == "settings":
        if settings is not None:            # already in Settings (Version history): go to General
            try:
                settings.nav.setCurrentItem(settings._pages[0][0])
            except Exception:
                pass
        else:
            HeatmapSettingsDialog._last_page = 0
            open_settings()
        return
    if what in ("elemental_browser", "browser_tour", "browser_filter"):
        cfg = get_config()
        if not cfg.get("beta_elemental_browser"):
            cfg["beta_elemental_browser"] = True
            write_config(cfg, clear_caches=False)
        if settings is not None:            # Settings is open: keep its switch in step, or Save turns it off again
            try:
                settings.cfg["beta_elemental_browser"] = True
                settings.chk_beta_browser.setChecked(True)
            except Exception:
                pass
        try:
            _eb_update_menu()
            _eb().show(tour={"browser_tour": True, "browser_filter": "filter"}.get(what, False))
        except Exception:
            print(traceback.format_exc())


def _in_two(notes, html, width):
    """The notes split where two columns of this width come out most even, in reading order."""
    def tall(part):
        doc = QTextDocument()
        doc.setHtml(html(part))
        doc.setTextWidth(width)
        return doc.size().height()
    at = min(range(1, len(notes)), key=lambda i: max(tall(notes[:i]), tall(notes[i:])))
    return notes[:at], notes[at:]


def _release_card(r, night, installed=False, settings=None, two=False):
    """A release as a settings-style card: its version and date, then its notes (a note may bring a
    screenshot and a Try it button). two: in two columns, for a wide window, if none has a screenshot."""
    c = _settings_palette(night)
    card = QFrame()
    card.setObjectName("hmCard")
    v = QVBoxLayout(card)
    v.setContentsMargins(18, 14, 18, 16)
    v.setSpacing(8)
    head = QLabel(f'<span style="font-size: 16px; font-weight: 700; color: {c["text"]};">{r["version"]}</span>'
                  f'<span style="color: {c["sub"]};">&nbsp;&nbsp;{r["date"]}</span>'
                  + (f'&nbsp;&nbsp;<span style="color: {c["accent"]}; font-weight: 600;">· Installed</span>'
                     if installed else ""))
    head.setTextFormat(Qt.TextFormat.RichText)
    v.addWidget(head)

    def html(notes):
        return _release_notes_html([{"notes": notes}], c["text"], c["sub"], c["accent"], headings=False)

    def text(notes, box=None):
        body = QLabel(html(notes))
        body.setTextFormat(Qt.TextFormat.RichText)
        body.setWordWrap(True)
        body.setOpenExternalLinks(True)
        if box is None:
            v.addWidget(body)
        else:
            body.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            box.addWidget(body, 1)

    if two and len(r["notes"]) > 3 and not any(len(n) > 2 and n[2] for n in r["notes"]):
        row = QHBoxLayout()
        row.setSpacing(28)
        for part in _in_two(r["notes"], html, 350):
            text(part, row)
        v.addLayout(row)
        return card

    run = []
    for note in r["notes"]:
        run.append(note)
        media = note[2] if len(note) > 2 else None
        if not media:
            continue
        text(run)
        run = []
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "whatsnew")
        name = media.get("shot")
        path = os.path.join(folder, f"{name}_dark.webp" if night else f"{name}.webp") if name else ""
        if path and not os.path.exists(path):
            path = os.path.join(folder, f"{name}.webp")
        if path and os.path.exists(path):
            shot = _Shot(path, c["border"])
            if shot.ok():
                v.addWidget(shot)
        if media.get("try"):
            row = QHBoxLayout()
            row.setContentsMargins(0, 2, 0, 6)
            btn = QPushButton(tx("Try it"))
            btn.setAutoDefault(False)           # Return still means "Got it"
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, w=media["try"]: _try_feature(w, settings))
            row.addWidget(btn)
            row.addStretch()
            v.addLayout(row)
    if run:
        text(run)
    return card


class WhatsNewDialog(QDialog):
    """Shown once after an update: every release since the one you last saw, styled
    like the settings window."""

    def __init__(self, parent=None, releases=None, fresh=False):
        super().__init__(parent)
        self.releases = releases or changelog.RELEASES[:1]
        self.fresh = fresh      # a first install: too early to ask for a thumbs up
        self.setObjectName("hmSettings")
        self.setWindowTitle(tx("What's New"))
        night = _is_dark_mode()
        self.setWindowIcon(brand.icon(get_config().get("base_color", "#8e44ad"), night))
        self.setStyleSheet(_settings_css(night))
        self.setMinimumSize(700 if self._wide() else 440, 420)
        self.setup_ui(night)
        self._fit_screen()

    def _wide(self) -> bool:
        try:
            return not touch.phone() and self._room().width() >= 860
        except Exception:
            return False

    def _room(self):
        return (self.parentWidget() or mw or self).screen().availableGeometry()

    def _fit_screen(self):
        """Wide, and as tall as the notes if the screen has room."""
        w, h = 540, 640
        try:
            if self._wide():
                room, w = self._room(), 820
                need = self._body.layout().heightForWidth(w) + self._footer.sizeHint().height() + 8
                h = max(420, min(need, room.height() - 44))     # 44: the title bar and some air
            elif not touch.phone():
                h = max(420, min(h, self._room().height() - 44))
        except Exception:
            _log_exc()
        self.resize(w, h)

    def setup_ui(self, night):
        body = QWidget()
        body.setObjectName("hmPageBody")
        v = QVBoxLayout(body)
        v.setContentsMargins(26, 20, 26, 22)
        v.setSpacing(10)
        cfg = get_config()
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(brand.LogoWidget(46, cfg.get("base_color", "#8e44ad"), night, animate=True,
                                        motion=lowpower.motion(cfg)),
                       0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(2)
        title = QLabel(tx("What's new"))
        title.setObjectName("hmPageTitle")
        words.addWidget(title)
        n = len(self.releases)
        sub = QLabel(tx("Here's what changed in Elemental {version}.", version=self.releases[0]["version"]) if n == 1
                     else tx("Here's what changed in the last {n} updates.", n=n))
        sub.setObjectName("hmPageSub")
        sub.setWordWrap(True)
        words.addWidget(sub)
        head.addLayout(words, 1)
        v.addLayout(head)
        v.addSpacing(4)
        from . import settings_layout
        c = _settings_palette(night)
        for r in self.releases:
            v.addWidget(_release_card(r, night, two=self._wide()))
        if more.show_realm():
            v.addWidget(more.realm_card(c, _Shot, beside=self._wide()))
        if not self.fresh:
            v.addWidget(more.thumb_card(c, settings_layout.icon_path, _thumb_done))
        v.addStretch()

        scroll = QScrollArea()
        scroll.setObjectName("hmPage")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)

        footer = QWidget()
        footer.setObjectName("hmFooter")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 10, 16, 10)
        hint = QLabel(tx("Past updates are in Settings → Version history."))
        hint.setObjectName("hmPageSub")
        fl.addWidget(hint)
        fl.addStretch()
        ok = QPushButton(tx("Got it"))
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        fl.addWidget(ok)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(scroll, 1)
        layout.addWidget(footer)
        self._body, self._footer = body, footer

# The look a brand-new install starts with: the Rolling Hills photo theme (its dark
# version follows Anki's dark mode) and the Aether home layout, whose tour shows once on the
# first deck list. An update keeps the theme, but moves to Aether once (_move_to_aether).
FRESH_INSTALL_LOOK = {"heatmap_theme": "rolling_hills", "background_enabled": True,
                      "background_source": "builtin:rolling_hills",
                      "home_layout": "aether", "aether_tour_pending": True}     # Aether, with its tour once


def _move_to_aether(cfg) -> bool:
    """Aether became everyone's home layout after 2.2: the first update after that switches to it
    and shows its tour, which can switch back. Once only, so Classic stays if it's picked again.
    Left alone: anyone on Aether already, or who turned the deck list's style off."""
    if cfg.get("aether_moved"):
        return False
    cfg["aether_moved"] = True
    if cfg.get("home_layout") in ("aether", "calm") or not cfg.get("modern_deck_theme", True):
        return False
    cfg.update(home_layout="aether", aether_tour_pending=True)
    return True


def _thumb_done():
    """The thumbs up was given, or the reminder closed: it isn't shown again."""
    cfg = get_config()
    if not cfg.get("thumb_done"):
        cfg["thumb_done"] = True
        write_config(cfg, clear_caches=False)


def check_whats_new():
    """Show What's New dialog if version has changed or on first install."""
    cfg = get_config()
    last_version = cfg.get("last_seen_version", "")
    mw.progress.timer(1500, background.fetch, False)        # a photo in use that isn't here

    if last_version != VERSION:
        fresh = not last_version and "heatmap_theme" not in (config_file.read(__name__) or {})
        if fresh:
            cfg.update(FRESH_INSTALL_LOOK)      # first run ever, no theme saved yet
        moved = _move_to_aether(cfg)
        if last_version and changelog._key(last_version) < (1, 9, 5) and cfg.get("low_power") is False:
            # Before 1.9.5 Settings saved "off" whenever it was saved, so off doesn't mean
            # chosen: make it automatic (on only when Anki draws without the graphics chip)
            cfg["low_power"] = None
        cfg["last_seen_version"] = VERSION
        if not cfg.get("thumb_from"):
            cfg["thumb_from"] = int(time.time())        # the home screen asks for a thumbs up from two weeks on (more.py)
        write_config(cfg)
        releases = changelog.since(last_version)

        def show():
            if releases:
                WhatsNewDialog(mw, releases, fresh=not last_version).exec()
            if fresh or moved:
                # the first deck list was drawn before this ran: redraw it in the new look, and
                # the Aether tour starts now that What's New is closed
                try:
                    mw.toolbar.draw()
                    if mw.state == "deckBrowser":
                        mw.deckBrowser.refresh()
                except Exception:
                    _log_exc()
        mw.progress.timer(500, show, False)

gui_hooks.profile_did_open.append(check_whats_new)

_ONE_YEAR_AGO = (date.today() - timedelta(days=365)).strftime("%Y-%m-%d")

DEFAULT_CONFIG = {
    "base_color": "#8e44ad",
    "forecast_color": "#bdc3c7",
    "forecast_shade_color": "#20b2aa",     # future days, shaded by predicted cards
    "forecast_shading": False,             # off: every forecast day in forecast_color, flat
    "today_color": "#2ecc71",
    "empty_color": "#ebedf0",
    "empty_color_night": "#282c34",
    "graph_reviews_color": "#3498db",
    "graph_time_color": "#e67e22",
    "graph_time_studied_color": "#3498db",
    "graph_retention_color": "#f1c40f",
    "graph_forecast_color": "#95a5a6",
    "start_date": _ONE_YEAR_AGO,
    "weeks_back": 26,                      # (before 1.9.5; now weeks_ahead)
    "weeks_ahead": None,                   # empty weeks after this one; None: from weeks_back
    "separate_months": False,              # each month its own block, with a gap between
    "week_start": "sun",                   # the heatmap's weeks start on "sun" or "mon"
    "days_future": 21,
    "cell_size": 10,
    "cell_gap": 2,
    "border_radius": 2,
    "heatmap_width": 540,                   # the heatmap box, in px (540 to 900)
    "animations": "system",                 # deck list animations: system (off with reduce motion) | on | off
    "card_milestones": True,               # a notification at each of milestone_steps cards today
    "milestone_steps": [100, 250, 500, 1000],   # then every 1,000 after the last
    "deck_progress": True,                 # a notification at each of deck_progress_steps % of today's cards in the deck
    "deck_progress_steps": [25, 50, 75],
    "best_day_notify": None,               # a notification on a new best day (None: same as card_milestones)
    "best_day_mark": None,                 # the gold line on the heatmap on a new best day (None: same as card_milestones)
    "session_wrap": True,                  # a summary of the session on the deck screen after reviewing (session_wrap.py)
    "streak_marks": True,                  # a gold glow on the heatmap on every 100th day of a streak and each full year
    "touch_taps": True,                    # phones only (touch.py): tap to show the answer, left for Again, right for Good
    "touch_swipe": True,                   # phones only: swipe right to go back to the decks
    "touch_color": True,                   # iOS only (phone_review.py): a dot on Undo in the rating's color
    "touch_sync": True,                    # phones only: pull the home screens down to sync
    "sync_records": False,                 # exams, journal, tag colors and saved searches on all devices (device_sync.py)
    "sync_settings": False,                # ... and the settings that aren't about one screen
    "sync_theme": False,                   # ... and the theme and photo
    "sync_profile": "",                    # ... in this Anki profile
    "touch_pics": True,                    # phones only: tap the middle of a picture to enlarge it
    "touch_full": True,                    # iPhone only: open in Kioku's full screen
    "low_power": None,                      # Low-power mode: no blur, no animations (lowpower.py); None: only without the graphics chip
    "heatmap_theme": "custom",            # custom ("My colors": the colors below) | a key of themes.THEMES
    "theme_rotation": "off",              # off | days | launch: change to another preset theme (theme_rotation.py)
    "theme_rotation_days": 1,
    "theme_rotation_pool": "photo",       # photo | all | chosen
    "theme_rotation_themes": [],          # the themes for "chosen"
    "theme_turn": {},                     # where every synced device counts the turns from (theme_rotation.start)
    "display_mode": "volume",
    "show_mode_time": True,              # Show Time Studied toggle button
    "show_mode_newcards": True,          # Show New Cards toggle button
    "show_mode_focus": True,             # Show FOCUS (focus score) toggle button; needs Time Left
    "show_mode_retention": True,         # Retention view (Volume is always on; at most VIEWS_MAX views)
    "show_mode_speed": True,             # Speed view
    "show_mode_journal": False,          # Journal view: your day notes and what you did (daily_done)
    "journal_color": "#1d9e75",
    "daily_done": {},                    # {"YYYY-MM-DD": ["Haircut", ...]}: what you did that day
    "journal_deck": 0,                   # the Journal's auto items count in this deck (0 = all decks)
    "journal_days": {},                  # {scope: {"YYYY-MM-DD": ["reviews", "new"]}}: recorded as they happened
    "beta_elemental_browser": False,     # Tools → Elemental Browser (beta), a separate card browser
    "eb_toolbar": False,                 # and a button for it in the top bar, next to Browse
    "eb_prefs": {},                      # that browser's last deck, sort, open tags and pins
    "eb_theme": "elemental",             # its colors: Elemental's own, or a browser theme family
    "custom_time_color": "#e67e22",      # Cell color for time-studied mode
    "custom_newcards_color": "#27ae60",  # Cell color for new-cards mode
    "color_scale_max_time": 0,           # 0 = auto (peak day in minutes)
    "color_scale_max_newcards": 0,       # 0 = auto (peak day count)
    "show_graph": True,
    "monochrome_text": False,
    "enable_shadows": True,
    "enable_glass": True,
    "modern_deck_theme": True,
    "enable_deck_glass": True,
    "show_deck_ratio": True,
    "deck_count_pills": True,              # New / Learning / Due as pills (off: Anki's plain numbers)
    "home_always_dark": False,             # the home page stays dark when Anki is light
    "aether_tour_pending": False,          # the Aether tour shows on the next deck list (new installs, and once on updating)
    "thumb_from": 0,                       # when the two weeks before the thumbs-up reminder began (more.py)
    "thumb_done": False,                   # ... given or closed
    "aether_moved": False,                 # an update has switched this install to Aether, or didn't need to
    "language": "",                        # Elemental's own texts: "" = Anki's language, or en, es, zh, de, pt
    "home_layout": "classic",              # "classic" or "aether" ("calm" is read as aether; a quieter style, with a line on top of the decks)
    "home_greeting": True,                 # Aether layout: "Good afternoon!" and the date above the decks
    "greeting_name": "",                   # ... your name in it: "Good afternoon, Alex!"
    "greeting_line": True,                 # ... now and then a short line under it, mostly from your review history (greetings.py)
    "deck_list_width": 540,
    "replace_stats": True,
    "glass_opacity": 0.4,
    "glass_blur": 12,                      # how much the glass boxes blur the photo behind them (px, 0-30)
    "active_graphs_v14": ["reviews", "time_card", "time_studied", "retention", "forecast"],
    "reviews_rolling_avg": False,
    "reviews_rolling_avg_period": 7,
    "time_rolling_avg": False,
    "time_rolling_avg_period": 7,
    "ret_rolling_avg": False,
    "ret_rolling_avg_period": 7,
    "time_studied_rolling_avg": False,
    "time_studied_rolling_avg_period": 7,
    "forecast_rolling_avg": False,
    "forecast_rolling_avg_period": 7,
    "show_exam_markers": True,
    "exam_countdown": True,                 # deck list: days to your next exam, under the Today pill
    "exam_countdown_days": 14,              # ... once it's this many days away or closer
    "refresh_interval": 60,
    "daily_notes": {},
    "exam_days": {},
    "tag_colors": {},
    "retention_min": 75,
    "retention_max": 95,
    "exclude_new_cards_from_retention": False,    # only cards that have graduated count
    "speed_min": 3.0,
    "speed_max": 15.0,
    "avg_period": "year",  # Options: "week", "month", "year", "all", "custom" (since avg_start)
    "avg_start": "",                       # AVG's first day with avg_period "custom" (YYYY-MM-DD)
    "stats_custom_start": "",              # Stats window's Custom range: its first day (YYYY-MM-DD)
    "stats_custom_end": "",                # ... and its last day ("" = until now)
    "pill_new_color": "#4a90e2",
    "pill_learn_color": "#e74c3c",
    "pill_due_color": "#f1c40f",
    "filtered_deck_color": "#20b2aa",      # Deck-list name color for filtered decks
    "browser_color_theme": "default",
    "enable_editor_theme": True,           # Style the note editor (browser / add cards windows)
    "browser_custom_colors": False,
    "browser_bg_primary": "#1e1e1e",
    "browser_bg_secondary": "#252525",
    "browser_bg_suspended": "#3a2f1a",
    "browser_bg_buried": "#1a2a3a",
    "browser_bg_marked": "#3a1a3a",
    "browser_text_normal": "#e0e0e0",
    "browser_text_suspended": "#d4af37",
    "browser_text_buried": "#6c91b0",
    "browser_text_marked": "#c792ea",
    "browser_selection": "#8e44ad",
    "browser_flag_1": "#e25555",
    "browser_flag_2": "#ff9632",
    "browser_flag_3": "#32cd32",
    "browser_flag_4": "#56b4e9",
    "browser_flag_5": "#ff82ab",
    "browser_flag_6": "#009688",
    "browser_flag_7": "#7c4dff",
    "browser_row_spacing": "comfortable",  # Options: "comfortable", "compact", "tight"
    "browser_state_icons": True,           # ‖ suspended, ● buried, ★ marked before the first column
    "browser_tag_display": "full",         # Tags column: "full", "leaf" (last part only), "arrows" (:: → ›)
    "tag_colors_sidebar": True,            # colored tags in the browser sidebar (tag_colors.py)
    "tag_colors_dots": True,
    "tag_colors_inherit": True,            # subtags take their parent's color
    "anking_text_size": 0,                 # AnKing cards' text size in px on desktop (0 = the theme's own)
    "anking_column": 0,                    # AnKing cards' reading column width in px on desktop (0 = the theme's own)               # a dot per tag color before the card list's first column
    # Deck filtering options
    "heatmap_deck_filter_enabled": False,  # Enable deck filtering on main heatmap
    "heatmap_filtered_decks": [],          # List of deck IDs to show (empty = all)
    "retention_deck_scope_enabled": False, # Scope the retention % to specific deck(s)
    "retention_scope_decks": [],           # Deck IDs used ONLY for retention (empty = all)
    "show_overview_heatmap": True,         # Show heatmap on overview screen
    "overview_filter_current_deck": True,  # Auto-filter to current deck on overview
    # Intensity settings
    "cell_intensity_curve": 0.7,           # Exponent for opacity scaling (0.3-1.0, lower = more visible low activity)
    "cell_min_opacity": 0.05,              # Minimum opacity for cells with reviews (0.05-0.5)
    "color_gradient_mode": "glow",         # always "glow" now (the old opacity/shade modes are gone)
    "glow_inverted": False,                # flip the glow: quiet days strongest
    "glow_contrast": 0.75,                 # Glow mode: how far the quietest and busiest days sit from the base color (0..1)
    "shade_dark_factor": 0.15,             # How dark the low end is in shade mode (0.0=black, 0.5=half brightness)
    # FSRS Simulation Settings (matches Anki's built-in FSRS Simulator)
    "fsrs_simulation_enabled": False,      # Enable FSRS-based smart prediction
    "fsrs_simulation_days": 90,            # Days to simulate
    "fsrs_simulation_new_cards": 0,        # New cards per day in the FSRS forecast
    "fsrs_new_card_days": [0, 1, 2, 3, 4, 5, 6],  # weekdays new cards are added on (0=Mon)
    "fsrs_band_enabled": False,            # confidence band around the FSRS forecast
    "fsrs_band_sd": 1,                     # band width in standard deviations (1 or 2)
    "fsrs_simulation_retention": 0.9,      # Desired retention for simulation (0.7-0.99)
    "new_cards_per_weekday": {"0":0,"1":0,"2":0,"3":0,"4":0,"5":0,"6":0},  # 0=Mon..6=Sun
    "fsrs_simulation_max_reviews": 9999,   # Maximum reviews/day
    "fsrs_simulation_max_interval": 36500, # Maximum interval (days)
    "fsrs_learning_steps": 2,              # Learning step count
    "fsrs_relearning_steps": 1,            # Relearning step count
    "fsrs_simulate_overhead": True,        # count every answer: learning + relearning steps (as the graph does)
    "fsrs_prediction_color": "#9b59b6",    # Color for FSRS forecast line
    "fsrs_use_custom_weights": False,      # Use manually entered weights instead of deck config
    "fsrs_custom_weights": "",             # Custom FSRS weights (comma-separated)
    "fsrs_advanced_expanded": False,       # Whether advanced settings is expanded
    "fsrs_forecast_deck": 0,               # Deck ID for forecast (0 = all decks)
    "color_scale_max": 0,                  # Heatmap color ceiling (0 = auto: use daily max)
    # Stats bar settings
    "streak_display": "streak",            # Options: "streak", "pct_week", "pct_month"
    "show_stats_bar": True,                # Show/hide the stats numerics row
    # Time calculation settings
    "exclude_idle_cards": True,            # Exclude cards where time > idle_threshold from avg time calc
    "idle_threshold_secs": 60,             # Threshold in seconds; cards above this are "idle" and excluded
    # Time left (time_left.py) — off by default
    "time_estimate_enabled": False,        # Estimate how long today's remaining cards will take
    "time_deck_column": True,              # Time column in the deck list
    "time_today_pill": True,               # Today's total as a pill under the decks
    "notice_backlog": True,                # ... which also rolls to: how many cards are overdue
    "notice_tomorrow": True,               # ... tomorrow's reviews, in the evening
    "notice_streak": True,                 # ... your streak, late in the day if you haven't studied
    "notice_learning": True,               # ... learning cards still to come back today, once the rest is done
    "notice_sync": True,                   # ... cards changed since your last sync, and when that was
    "notice_milestone": True,              # ... a streak milestone (every 5, 10, 25 … days), on the day
    "notice_last_week": True,              # ... last week's reviews and retention, on the first day of the week
    "notice_this_week": True,              # ... this week's reviews against last week's, when they differ a lot
    "time_overview": True,                 # Time left on the deck overview
    "time_desk_time": True,                # Include the time between cards
    "time_show_as": "finish",              # finish (clock time) | left (hours and minutes)
    "focus_away_is_lookup": False,         # Focus score: leaving Anki during a card counts as a lookup
    "focus_reading_counts": False,         # Focus score: a card is judged by its question side if you stayed in Anki
    "focus_scroll_left_out": True,         # Focus score: a card you scrolled yourself (read closely) is left out
    "focus_lookup_key": "x",               # Review-screen key that leaves the current card out of the focus score
    # Day view (day_view.py): clicking a day
    "day_topic_tag": "",                   # Tag folder the day view groups topics by ("" = AnKing systems, else subdecks)
    "day_topic_level": 1,                  # How many levels below that folder a topic is
    "stats_topic_level": 0,                # Stats window topics: levels below that folder (0 = auto, at most 2)
    # Review pill (review_pill.py) — off by default
    "review_pill_enabled": False,          # Live retention pill on the review screen
    "review_pill_target": 90,              # Target retention (%)
    "review_pill_shows": "graph",          # graph | time | both | numbers
    "review_pill_window": "today",         # today | all
    "review_pill_show_time": True,         # Finish time in the hover panel
    "review_pill_focus_cue": True,         # Amber cue when you seem to be drifting
    "review_pill_progress": True,          # Today's cards done, as a ring in Live Stats
    "review_pill_focus_ring": True,        # Brief ring after each answer: focused (green) or not (amber)
    "review_pill_ring_style": "draw",      # draw (outline drawn around the pill) | fade
    "review_pill_position": "top-right",   # Default corner
    "review_pill_draggable": False,        # Drag handle (keeps it on the card, below the top bar)
    "review_pill_span": 100,               # Cards the retention graph spans
    "review_pill_smoothing": 2,            # Graph smoothing
    "review_pill_min_reviews": 1,          # Hide until this many reviews
    "pomo_enabled": False,                 # Pomodoro timer in Live Stats
    "pomo_focus_min": 25,                  # ... focus block length
    "pomo_break_min": 5,                   # ... break length
    "pomo_long_min": 15,                   # ... long break length
    "pomo_long_every": 4,                  # ... a long break after this many blocks
    "pomo_pause_away": True,               # ... the block only counts time on the review screen
    "pomo_drift_break": False,             # ... offer a break when focus drifts
    "pomo_notify": True,                   # ... a notification when a break ends
    "pomo_chime": True,                    # ... a chime when a block or a break runs out
    "pomo_chime_volume": 60,               # ... its volume, percent
    "pomo_chime_block": "bloom",         # ... the sound when a block runs out (chime.SOUNDS)
    "pomo_chime_break": "vibes",            # ... and when a break runs out
    # Background photo (background.py) — off by default
    "background_enabled": False,           # A photo behind the main screens
    "background_source": "builtin:dusk",   # mine (your folder) | builtin:<name> (background.BUILTIN)
    "background_rotation": "daily",        # daily | launch | fixed
    "background_image": "",                # The photo for "fixed"
    "background_opacity_main": 0.6,        # Deck list, overview, top and bottom bars
    "background_opacity_review": 0.1,      # Review screen
    "background_in_review": True,          # Also behind the review screen
    "background_on_bars": True,            # Also on the top and bottom bars
}

# Browser color themes
BROWSER_THEMES = {
    "default": {
        "name": tx("Default (follows Anki theme)"),
        "bg_primary": "#1e1e1e",
        "bg_secondary": "#252525",
        "bg_suspended": "#3a2f1a",
        "bg_buried": "#1a2a3a",
        "bg_marked": "#3a1a3a",
        "text_normal": "#e0e0e0",
        "text_suspended": "#d4af37",
        "text_buried": "#6c91b0",
        "text_marked": "#c792ea",
        "selection": "#8e44ad",
        "flag_1": "#e25555",
        "flag_2": "#ff9632",
        "flag_3": "#32cd32",
        "flag_4": "#56b4e9",
        "flag_5": "#ff82ab",
        "flag_6": "#009688",
        "flag_7": "#7c4dff",
    },
    "catppuccin_macchiato": {
        "name": "Catppuccin Macchiato",
        "bg_primary": "#24273a",
        "bg_secondary": "#1e2030",
        "bg_suspended": "#494d64",
        "bg_buried": "#363a4f",
        "bg_marked": "#363a4f",
        "text_normal": "#cad3f5",
        "text_suspended": "#eed49f",
        "text_buried": "#8aadf4",
        "text_marked": "#c6a0f6",
        "selection": "#8aadf4",
        "flag_1": "#ed8796",
        "flag_2": "#f5a97f",
        "flag_3": "#a6da95",
        "flag_4": "#8aadf4",
        "flag_5": "#f5bde6",
        "flag_6": "#8bd5ca",
        "flag_7": "#c6a0f6",
    },
    "catppuccin_mocha": {
        "name": "Catppuccin Mocha",
        "bg_primary": "#1e1e2e",
        "bg_secondary": "#181825",
        "bg_suspended": "#45475a",
        "bg_buried": "#313244",
        "bg_marked": "#313244",
        "text_normal": "#cdd6f4",
        "text_suspended": "#f9e2af",
        "text_buried": "#89b4fa",
        "text_marked": "#cba6f7",
        "selection": "#89b4fa",
        "flag_1": "#f38ba8",
        "flag_2": "#fab387",
        "flag_3": "#a6e3a1",
        "flag_4": "#89b4fa",
        "flag_5": "#f5c2e7",
        "flag_6": "#94e2d5",
        "flag_7": "#cba6f7",
    },
    "nord": {
        "name": "Nord",
        "bg_primary": "#2e3440",
        "bg_secondary": "#3b4252",
        "bg_suspended": "#4c566a",
        "bg_buried": "#434c5e",
        "bg_marked": "#434c5e",
        "text_normal": "#eceff4",
        "text_suspended": "#ebcb8b",
        "text_buried": "#81a1c1",
        "text_marked": "#b48ead",
        "selection": "#5e81ac",
        "flag_1": "#bf616a",
        "flag_2": "#d08770",
        "flag_3": "#a3be8c",
        "flag_4": "#81a1c1",
        "flag_5": "#b48ead",
        "flag_6": "#8fbcbb",
        "flag_7": "#b48ead",
    },
    "dracula": {
        "name": "Dracula",
        "bg_primary": "#282a36",
        "bg_secondary": "#21222c",
        "bg_suspended": "#44475a",
        "bg_buried": "#383a59",
        "bg_marked": "#383a59",
        "text_normal": "#f8f8f2",
        "text_suspended": "#f1fa8c",
        "text_buried": "#8be9fd",
        "text_marked": "#bd93f9",
        "selection": "#6272a4",
        "flag_1": "#ff5555",
        "flag_2": "#ffb86c",
        "flag_3": "#50fa7b",
        "flag_4": "#8be9fd",
        "flag_5": "#ff79c6",
        "flag_6": "#8be9fd",
        "flag_7": "#bd93f9",
    },
    "gruvbox": {
        "name": "Gruvbox Dark",
        "bg_primary": "#282828",
        "bg_secondary": "#1d2021",
        "bg_suspended": "#3c3836",
        "bg_buried": "#32302f",
        "bg_marked": "#32302f",
        "text_normal": "#ebdbb2",
        "text_suspended": "#fabd2f",
        "text_buried": "#83a598",
        "text_marked": "#d3869b",
        "selection": "#458588",
        "flag_1": "#fb4934",
        "flag_2": "#fe8019",
        "flag_3": "#b8bb26",
        "flag_4": "#83a598",
        "flag_5": "#d3869b",
        "flag_6": "#8ec07c",
        "flag_7": "#d3869b",
    },
    "one_dark": {
        "name": "One Dark",
        "bg_primary": "#282c34",
        "bg_secondary": "#21252b",
        "bg_suspended": "#3e4451",
        "bg_buried": "#2c313c",
        "bg_marked": "#2c313c",
        "text_normal": "#abb2bf",
        "text_suspended": "#e5c07b",
        "text_buried": "#61afef",
        "text_marked": "#c678dd",
        "selection": "#3e4451",
        "flag_1": "#e06c75",
        "flag_2": "#d19a66",
        "flag_3": "#98c379",
        "flag_4": "#61afef",
        "flag_5": "#c678dd",
        "flag_6": "#56b6c2",
        "flag_7": "#c678dd",
    },
    "tokyo_night": {
        "name": "Tokyo Night",
        "bg_primary": "#1a1b26",
        "bg_secondary": "#16161e",
        "bg_suspended": "#292e42",
        "bg_buried": "#24283b",
        "bg_marked": "#24283b",
        "text_normal": "#a9b1d6",
        "text_suspended": "#e0af68",
        "text_buried": "#7aa2f7",
        "text_marked": "#bb9af7",
        "selection": "#33467c",
        "flag_1": "#f7768e",
        "flag_2": "#ff9e64",
        "flag_3": "#9ece6a",
        "flag_4": "#7aa2f7",
        "flag_5": "#ff007c",
        "flag_6": "#73daca",
        "flag_7": "#bb9af7",
    },
    "solarized_dark": {
        "name": "Solarized Dark",
        "bg_primary": "#002b36",
        "bg_secondary": "#073642",
        "bg_suspended": "#586e75",
        "bg_buried": "#073642",
        "bg_marked": "#073642",
        "text_normal": "#839496",
        "text_suspended": "#b58900",
        "text_buried": "#268bd2",
        "text_marked": "#d33682",
        "selection": "#2aa198",
        "flag_1": "#dc322f",
        "flag_2": "#cb4b16",
        "flag_3": "#859900",
        "flag_4": "#268bd2",
        "flag_5": "#d33682",
        "flag_6": "#2aa198",
        "flag_7": "#6c71c4",
    },
    "monokai": {
        "name": "Monokai Pro",
        "bg_primary": "#2d2a2e",
        "bg_secondary": "#221f22",
        "bg_suspended": "#403e41",
        "bg_buried": "#353236",
        "bg_marked": "#353236",
        "text_normal": "#fcfcfa",
        "text_suspended": "#ffd866",
        "text_buried": "#78dce8",
        "text_marked": "#ab9df2",
        "selection": "#ff6188",
        "flag_1": "#ff6188",
        "flag_2": "#fc9867",
        "flag_3": "#a9dc76",
        "flag_4": "#78dce8",
        "flag_5": "#ff6188",
        "flag_6": "#78dce8",
        "flag_7": "#ab9df2",
    },
    "github_dark": {
        "name": "GitHub Dark",
        "bg_primary": "#0d1117",
        "bg_secondary": "#161b22",
        "bg_suspended": "#30363d",
        "bg_buried": "#21262d",
        "bg_marked": "#21262d",
        "text_normal": "#c9d1d9",
        "text_suspended": "#e3b341",
        "text_buried": "#58a6ff",
        "text_marked": "#bc8cff",
        "selection": "#1f6feb",
        "flag_1": "#f85149",
        "flag_2": "#d29922",
        "flag_3": "#3fb950",
        "flag_4": "#58a6ff",
        "flag_5": "#db61a2",
        "flag_6": "#39c5cf",
        "flag_7": "#bc8cff",
    },
    "ayu_dark": {
        "name": "Ayu Dark",
        "bg_primary": "#0a0e14",
        "bg_secondary": "#0d1016",
        "bg_suspended": "#1c2028",
        "bg_buried": "#151920",
        "bg_marked": "#151920",
        "text_normal": "#b3b1ad",
        "text_suspended": "#ffb454",
        "text_buried": "#59c2ff",
        "text_marked": "#d2a6ff",
        "selection": "#273747",
        "flag_1": "#f07178",
        "flag_2": "#ff8f40",
        "flag_3": "#aad94c",
        "flag_4": "#59c2ff",
        "flag_5": "#f07178",
        "flag_6": "#95e6cb",
        "flag_7": "#d2a6ff",
    },
    "material_darker": {
        "name": "Material Darker",
        "bg_primary": "#212121",
        "bg_secondary": "#1a1a1a",
        "bg_suspended": "#3a3a3a",
        "bg_buried": "#2c2c2c",
        "bg_marked": "#2c2c2c",
        "text_normal": "#eeffff",
        "text_suspended": "#ffcb6b",
        "text_buried": "#82aaff",
        "text_marked": "#c792ea",
        "selection": "#4a4a4a",
        "flag_1": "#f07178",
        "flag_2": "#f78c6c",
        "flag_3": "#c3e88d",
        "flag_4": "#82aaff",
        "flag_5": "#ff9cac",
        "flag_6": "#89ddff",
        "flag_7": "#c792ea",
    },
    "rose_pine": {
        "name": "Rosé Pine",
        "bg_primary": "#191724",
        "bg_secondary": "#1f1d2e",
        "bg_suspended": "#26233a",
        "bg_buried": "#21202e",
        "bg_marked": "#21202e",
        "text_normal": "#e0def4",
        "text_suspended": "#f6c177",
        "text_buried": "#9ccfd8",
        "text_marked": "#c4a7e7",
        "selection": "#524f67",
        "flag_1": "#eb6f92",
        "flag_2": "#f6c177",
        "flag_3": "#31748f",
        "flag_4": "#9ccfd8",
        "flag_5": "#ebbcba",
        "flag_6": "#31748f",
        "flag_7": "#c4a7e7",
    },
    "everforest_dark": {
        "name": "Everforest Dark",
        "bg_primary": "#2d353b",
        "bg_secondary": "#272e33",
        "bg_suspended": "#3d484d",
        "bg_buried": "#343f44",
        "bg_marked": "#343f44",
        "text_normal": "#d3c6aa",
        "text_suspended": "#dbbc7f",
        "text_buried": "#7fbbb3",
        "text_marked": "#d699b6",
        "selection": "#475258",
        "flag_1": "#e67e80",
        "flag_2": "#e69875",
        "flag_3": "#a7c080",
        "flag_4": "#7fbbb3",
        "flag_5": "#d699b6",
        "flag_6": "#83c092",
        "flag_7": "#d699b6",
    },
    "darkest": {
        "name": "Darkest",
        "bg_primary": "#000000",
        "bg_secondary": "#0a0a0a",
        "bg_suspended": "#1a1500",
        "bg_buried": "#001020",
        "bg_marked": "#180018",
        "text_normal": "#e0e0e0",
        "text_suspended": "#ffc107",
        "text_buried": "#64b5f6",
        "text_marked": "#ce93d8",
        "selection": "#7c4dff",
        "flag_1": "#ff5252",
        "flag_2": "#ffab40",
        "flag_3": "#69f0ae",
        "flag_4": "#40c4ff",
        "flag_5": "#ff80ab",
        "flag_6": "#64ffda",
        "flag_7": "#b388ff",
    },
    # ===== LIGHT THEMES =====
    "catppuccin_latte": {
        "name": "Catppuccin Latte (Light)",
        "bg_primary": "#eff1f5",
        "bg_secondary": "#e6e9ef",
        "bg_suspended": "#dce0e8",
        "bg_buried": "#ccd0da",
        "bg_marked": "#ccd0da",
        "text_normal": "#4c4f69",
        "text_suspended": "#df8e1d",
        "text_buried": "#1e66f5",
        "text_marked": "#8839ef",
        "selection": "#7287fd",
        "flag_1": "#d20f39",
        "flag_2": "#fe640b",
        "flag_3": "#40a02b",
        "flag_4": "#1e66f5",
        "flag_5": "#ea76cb",
        "flag_6": "#179299",
        "flag_7": "#8839ef",
    },
    "github_light": {
        "name": "GitHub Light",
        "bg_primary": "#ffffff",
        "bg_secondary": "#f6f8fa",
        "bg_suspended": "#fff8c5",
        "bg_buried": "#ddf4ff",
        "bg_marked": "#fbefff",
        "text_normal": "#24292f",
        "text_suspended": "#9a6700",
        "text_buried": "#0969da",
        "text_marked": "#8250df",
        "selection": "#0969da",
        "flag_1": "#cf222e",
        "flag_2": "#bf8700",
        "flag_3": "#1a7f37",
        "flag_4": "#0969da",
        "flag_5": "#bf3989",
        "flag_6": "#1b7c83",
        "flag_7": "#8250df",
    },
    "solarized_light": {
        "name": "Solarized Light",
        "bg_primary": "#fdf6e3",
        "bg_secondary": "#eee8d5",
        "bg_suspended": "#e8e1c8",
        "bg_buried": "#d5e8f0",
        "bg_marked": "#f0e5f0",
        "text_normal": "#657b83",
        "text_suspended": "#b58900",
        "text_buried": "#268bd2",
        "text_marked": "#d33682",
        "selection": "#268bd2",
        "flag_1": "#dc322f",
        "flag_2": "#cb4b16",
        "flag_3": "#859900",
        "flag_4": "#268bd2",
        "flag_5": "#d33682",
        "flag_6": "#2aa198",
        "flag_7": "#6c71c4",
    },
    "nord_light": {
        "name": "Nord Light",
        "bg_primary": "#eceff4",
        "bg_secondary": "#e5e9f0",
        "bg_suspended": "#d8dee9",
        "bg_buried": "#d8dee9",
        "bg_marked": "#d8dee9",
        "text_normal": "#2e3440",
        "text_suspended": "#d08770",
        "text_buried": "#5e81ac",
        "text_marked": "#b48ead",
        "selection": "#5e81ac",
        "flag_1": "#bf616a",
        "flag_2": "#d08770",
        "flag_3": "#a3be8c",
        "flag_4": "#5e81ac",
        "flag_5": "#b48ead",
        "flag_6": "#88c0d0",
        "flag_7": "#b48ead",
    },
    "everforest_light": {
        "name": "Everforest Light",
        "bg_primary": "#fdf6e3",
        "bg_secondary": "#f4f0d9",
        "bg_suspended": "#e9e5cf",
        "bg_buried": "#e1ddc9",
        "bg_marked": "#e1ddc9",
        "text_normal": "#5c6a72",
        "text_suspended": "#dfa000",
        "text_buried": "#3a94c5",
        "text_marked": "#df69ba",
        "selection": "#a7c080",
        "flag_1": "#f85552",
        "flag_2": "#f57d26",
        "flag_3": "#8da101",
        "flag_4": "#3a94c5",
        "flag_5": "#df69ba",
        "flag_6": "#35a77c",
        "flag_7": "#df69ba",
    },
    "one_light": {
        "name": "One Light",
        "bg_primary": "#fafafa",
        "bg_secondary": "#f0f0f0",
        "bg_suspended": "#e5e5e6",
        "bg_buried": "#d8eaf9",
        "bg_marked": "#f5e6f5",
        "text_normal": "#383a42",
        "text_suspended": "#c18401",
        "text_buried": "#4078f2",
        "text_marked": "#a626a4",
        "selection": "#4078f2",
        "flag_1": "#e45649",
        "flag_2": "#c18401",
        "flag_3": "#50a14f",
        "flag_4": "#4078f2",
        "flag_5": "#a626a4",
        "flag_6": "#0184bc",
        "flag_7": "#a626a4",
    },
    "ayu_light": {
        "name": "Ayu Light",
        "bg_primary": "#fafafa",
        "bg_secondary": "#f0f0f0",
        "bg_suspended": "#fff3d4",
        "bg_buried": "#d4edfa",
        "bg_marked": "#f5e6f5",
        "text_normal": "#575f66",
        "text_suspended": "#f2ae49",
        "text_buried": "#399ee6",
        "text_marked": "#a37acc",
        "selection": "#399ee6",
        "flag_1": "#f07178",
        "flag_2": "#fa8d3e",
        "flag_3": "#86b300",
        "flag_4": "#399ee6",
        "flag_5": "#f07178",
        "flag_6": "#4cbf99",
        "flag_7": "#a37acc",
    },
    # ── Light counterparts for the dark-only families (so every theme can swap) ──
    "default_light": {
        "name": "Default Light",
        "bg_primary": "#ffffff",
        "bg_secondary": "#f2f2f2",
        "bg_suspended": "#fff3d4",
        "bg_buried": "#e3f0fb",
        "bg_marked": "#f6e9f6",
        "text_normal": "#202124",
        "text_suspended": "#b8860b",
        "text_buried": "#2b6cb0",
        "text_marked": "#8e44ad",
        "selection": "#8e44ad",
        "flag_1": "#d64545",
        "flag_2": "#e07b00",
        "flag_3": "#2e9e2e",
        "flag_4": "#2b7cc9",
        "flag_5": "#d94f8a",
        "flag_6": "#009688",
        "flag_7": "#7c4dff",
    },
    "dracula_light": {
        "name": "Alucard (Dracula Light)",
        "bg_primary": "#fffbeb",
        "bg_secondary": "#f2eedd",
        "bg_suspended": "#f5ecc8",
        "bg_buried": "#dfe7f0",
        "bg_marked": "#efe4f0",
        "text_normal": "#1f1f1f",
        "text_suspended": "#846e15",
        "text_buried": "#036a96",
        "text_marked": "#644ac9",
        "selection": "#644ac9",
        "flag_1": "#cb3a2a",
        "flag_2": "#a34d14",
        "flag_3": "#14710a",
        "flag_4": "#036a96",
        "flag_5": "#a3144d",
        "flag_6": "#036a96",
        "flag_7": "#644ac9",
    },
    "gruvbox_light": {
        "name": "Gruvbox Light",
        "bg_primary": "#fbf1c7",
        "bg_secondary": "#ebdbb2",
        "bg_suspended": "#f2e5bc",
        "bg_buried": "#e3ddcc",
        "bg_marked": "#ecdfd0",
        "text_normal": "#3c3836",
        "text_suspended": "#b57614",
        "text_buried": "#076678",
        "text_marked": "#8f3f71",
        "selection": "#af3a03",
        "flag_1": "#9d0006",
        "flag_2": "#af3a03",
        "flag_3": "#79740e",
        "flag_4": "#076678",
        "flag_5": "#8f3f71",
        "flag_6": "#427b58",
        "flag_7": "#8f3f71",
    },
    "tokyo_night_light": {
        "name": "Tokyo Night Day",
        "bg_primary": "#e1e2e7",
        "bg_secondary": "#d6d8df",
        "bg_suspended": "#e6e0cf",
        "bg_buried": "#d3ddf2",
        "bg_marked": "#e7dcf2",
        "text_normal": "#343b58",
        "text_suspended": "#8c6c3e",
        "text_buried": "#2e7de9",
        "text_marked": "#9854f1",
        "selection": "#2e7de9",
        "flag_1": "#f52a65",
        "flag_2": "#b15c00",
        "flag_3": "#587539",
        "flag_4": "#2e7de9",
        "flag_5": "#9854f1",
        "flag_6": "#007197",
        "flag_7": "#9854f1",
    },
    "rose_pine_dawn": {
        "name": "Rosé Pine Dawn",
        "bg_primary": "#faf4ed",
        "bg_secondary": "#fffaf3",
        "bg_suspended": "#f2e9de",
        "bg_buried": "#dfe5ec",
        "bg_marked": "#f0e6ef",
        "text_normal": "#575279",
        "text_suspended": "#ea9d34",
        "text_buried": "#286983",
        "text_marked": "#907aa9",
        "selection": "#907aa9",
        "flag_1": "#b4637a",
        "flag_2": "#ea9d34",
        "flag_3": "#286983",
        "flag_4": "#56949f",
        "flag_5": "#907aa9",
        "flag_6": "#56949f",
        "flag_7": "#907aa9",
    },
    "monokai_light": {
        "name": "Monokai Light",
        "bg_primary": "#fafaf6",
        "bg_secondary": "#f0f0ea",
        "bg_suspended": "#fbf0cd",
        "bg_buried": "#dcefe8",
        "bg_marked": "#f6e6ef",
        "text_normal": "#2c292d",
        "text_suspended": "#a08a1e",
        "text_buried": "#1a97b0",
        "text_marked": "#7d4fd1",
        "selection": "#c41d5e",
        "flag_1": "#c41d5e",
        "flag_2": "#c9640a",
        "flag_3": "#5c8a00",
        "flag_4": "#1a97b0",
        "flag_5": "#c41d5e",
        "flag_6": "#1a97b0",
        "flag_7": "#7d4fd1",
    },
    "material_light": {
        "name": "Material Light",
        "bg_primary": "#fafafa",
        "bg_secondary": "#f2f2f2",
        "bg_suspended": "#fff3d4",
        "bg_buried": "#e3f2fd",
        "bg_marked": "#f3e5f5",
        "text_normal": "#272727",
        "text_suspended": "#f6a434",
        "text_buried": "#6182b8",
        "text_marked": "#7c4dff",
        "selection": "#6182b8",
        "flag_1": "#e53935",
        "flag_2": "#f76d47",
        "flag_3": "#91b859",
        "flag_4": "#6182b8",
        "flag_5": "#ff5370",
        "flag_6": "#39adb5",
        "flag_7": "#7c4dff",
    },
    "lightest": {
        "name": "Lightest",
        "bg_primary": "#ffffff",
        "bg_secondary": "#f4f4f4",
        "bg_suspended": "#fff3d4",
        "bg_buried": "#e3f0fb",
        "bg_marked": "#f6e9f6",
        "text_normal": "#111111",
        "text_suspended": "#b8860b",
        "text_buried": "#1a6fc0",
        "text_marked": "#8250df",
        "selection": "#1a6fc0",
        "flag_1": "#d64545",
        "flag_2": "#e07b00",
        "flag_3": "#2e9e2e",
        "flag_4": "#1a6fc0",
        "flag_5": "#d94f8a",
        "flag_6": "#009688",
        "flag_7": "#7c4dff",
    },
}

# Each user-facing theme is a family with a dark and a light variant (keys into
# BROWSER_THEMES). The addon picks the variant matching Anki's current mode, so
# the browser/editor never end up light-on-light or dark-on-dark — this is what
# keeps third-party toolbar icons, the sidebar, and the editor readable.
THEME_FAMILIES = {
    "default":     {"name": tx("Default (Anki)"),   "dark": "default",              "light": "default_light"},
    "catppuccin":  {"name": "Catppuccin",       "dark": "catppuccin_mocha",     "light": "catppuccin_latte"},
    "github":      {"name": "GitHub",           "dark": "github_dark",          "light": "github_light"},
    "nord":        {"name": "Nord",             "dark": "nord",                 "light": "nord_light"},
    "solarized":   {"name": "Solarized",        "dark": "solarized_dark",       "light": "solarized_light"},
    "dracula":     {"name": "Dracula",          "dark": "dracula",              "light": "dracula_light"},
    "gruvbox":     {"name": "Gruvbox",          "dark": "gruvbox",              "light": "gruvbox_light"},
    "tokyo_night": {"name": "Tokyo Night",      "dark": "tokyo_night",          "light": "tokyo_night_light"},
    "one":         {"name": "One",              "dark": "one_dark",             "light": "one_light"},
    "ayu":         {"name": "Ayu",              "dark": "ayu_dark",             "light": "ayu_light"},
    "everforest":  {"name": "Everforest",       "dark": "everforest_dark",      "light": "everforest_light"},
    "rose_pine":   {"name": "Rosé Pine",        "dark": "rose_pine",            "light": "rose_pine_dawn"},
    "monokai":     {"name": "Monokai",          "dark": "monokai",              "light": "monokai_light"},
    "material":    {"name": "Material",         "dark": "material_darker",      "light": "material_light"},
    "darkest":     {"name": tx("Darkest / Lightest"),"dark": "darkest",             "light": "lightest"},
}

# Map every variant key (and legacy config value) back to its family, so old
# saved settings like "catppuccin_mocha" or "nord_light" resolve correctly.
_VARIANT_TO_FAMILY = {}
for _fam_key, _fam in THEME_FAMILIES.items():
    _VARIANT_TO_FAMILY[_fam_key] = _fam_key
    _VARIANT_TO_FAMILY[_fam["dark"]] = _fam_key
    _VARIANT_TO_FAMILY[_fam["light"]] = _fam_key
# Legacy keys that aren't a variant of any current family
_VARIANT_TO_FAMILY["catppuccin_macchiato"] = "catppuccin"

def _theme_family_for_key(key):
    """Resolve a stored config value (family key OR legacy variant key) to a family key."""
    if key in THEME_FAMILIES:
        return key
    return _VARIANT_TO_FAMILY.get(key, "default")

def _theme_variant_key(family_key, dark):
    """Return the BROWSER_THEMES key for a family's dark/light variant."""
    fam = THEME_FAMILIES.get(family_key, THEME_FAMILIES["default"])
    return fam["dark"] if dark else fam["light"]

def _resolve_browser_theme_key(config):
    """Resolve the stored theme choice to the BROWSER_THEMES variant that matches
    Anki's current light/dark mode.

    The user picks a theme *family* (e.g. "Dracula"); we return its dark variant
    when Anki is dark and its light variant when Anki is light. This keeps the
    theme's brightness aligned with Anki so the sidebar, menu bar, third-party
    toolbar icons, and the editor stay legible in both modes. Legacy configs that
    stored a specific variant key (e.g. "catppuccin_mocha") are mapped back to
    their family first.
    """
    family_key = _theme_family_for_key(config.get("browser_color_theme", "default"))
    return _theme_variant_key(family_key, _is_dark_mode())

refresh_timer = None

# Short-lived cache for the FSRS simulator result (see get_fsrs_forecast)
_FSRS_FORECAST_CACHE = {}
_NEW_HINT_CACHE = {}     # (day, decks) → what a usual batch of new cards adds (FastEngine._new_card_hint)
_STARTUP_HOLD_UNTIL = 0.0      # until then a saved forecast isn't refreshed (Anki just started)
STARTUP_HOLD_S = 20


def _startup_opened():
    global _STARTUP_HOLD_UNTIL
    startup_cache.reset()
    _STARTUP_HOLD_UNTIL = time.time() + STARTUP_HOLD_S


def _startup_closed():
    startup_cache.reset()


gui_hooks.profile_did_open.append(_startup_opened)
gui_hooks.profile_will_close.append(_startup_closed)
startup_cache.setup(VERSION)

# Cache for the per-day revlog aggregation (see FastEngine._aggregate_revlog);
# keyed by revlog fingerprint so any new/undone review invalidates it.
_REVLOG_AGG_CACHE = {}
_DECK_STATS_CACHE = None     # ((path, col_mod, rev_max, today_int, day_cutoff), next_learn_due, stats_dict)
_JOURNAL_TODAY_CACHE = None  # (path, ds, chosen, col_mod, rev_max)


def _invalidate_deck_stats(*_args, **_kwargs) -> None:
    global _DECK_STATS_CACHE
    _DECK_STATS_CACHE = None


def _invalidate_journal_today(*_args, **_kwargs) -> None:
    global _JOURNAL_TODAY_CACHE
    _JOURNAL_TODAY_CACHE = None

_cfg_held = None     # while the review pill builds: the config, read once (see hold_config)


def get_config():
    if _cfg_held is not None:
        return dict(_cfg_held)
    conf = DEFAULT_CONFIG.copy()
    mgr_conf = config_file.read(__name__)
    if mgr_conf: conf.update(mgr_conf)
    return themes.apply(conf, _is_dark_mode())


def hold_config(on: bool) -> None:
    """Anki reads the config from disk on every call, and one pill update asks for it
    about 20 times; between hold_config(True) and hold_config(False) it's read once.
    Only for code that reads the config, never writes it."""
    global _cfg_held
    _cfg_held = None
    if on:
        _cfg_held = get_config()


get_config.hold = hold_config


def get_saved_colors():
    """The colors saved in the config ("My colors"), whatever theme is chosen."""
    conf = DEFAULT_CONFIG.copy()
    conf.update(config_file.read(__name__) or {})
    return {k: conf[k] for k in themes.THEME_KEYS if k in conf}

def write_config(conf, clear_caches=True):
    # Pass clear_caches=False for changes that can't affect the cached revlog
    # aggregates or FSRS forecast (view mode, daily notes): rebuilding those
    # takes seconds on a large collection.
    if clear_caches:
        _FSRS_FORECAST_CACHE.clear()
        _REVLOG_AGG_CACHE.clear()
        _invalidate_deck_stats()
    _invalidate_journal_today()
    # conf came from get_config(), so it holds the theme's colors: store yours instead.
    themes.keep_saved_colors(conf, config_file.read(__name__) or {})
    mw.addonManager.writeConfig(__name__, conf)
    config_file.forget()
    device_sync.touched()
    global _ak_layout
    _ak_layout = None


def _synced_write(conf):
    """The saved settings with what came from another device, as they are (its saved colors too)."""
    _FSRS_FORECAST_CACHE.clear()
    _REVLOG_AGG_CACHE.clear()
    _invalidate_deck_stats()
    _invalidate_journal_today()
    mw.addonManager.writeConfig(__name__, conf)
    config_file.forget()
    global _ak_layout
    _ak_layout = None


def _synced_show(items):
    """Redraw what another device's changes show on (never during a review: device_sync waits)."""
    kinds = {device_sync.kind(k) for k in items}
    if any(k.startswith("tag/") for k in items) or device_sync.SETTINGS in kinds:
        tag_colors.settings_changed()
    if device_sync.THEME in kinds:
        transitions.cover()
        theme_rotation.follow()
    if mw.state in ("deckBrowser", "overview"):
        _refresh_heatmap_screen()
    if kinds - {device_sync.RECORDS}:
        _eb_update_menu()
        background._redraw_toolbar()
        review_pill.refresh()


def _refresh_heatmap_screen():
    """Redraw just the screen showing the heatmap. mw.reset() would tell every
    open screen and add-on that the whole collection changed."""
    if mw.state == "deckBrowser":
        mw.deckBrowser.refresh()
    elif mw.state == "overview":
        mw.overview.refresh()
    else:
        mw.reset()

from . import time_left
from . import calm_home
from . import greetings
time_left.setup(get_config, write_config, __name__)
from . import journal
from . import lowpower
lowpower.setup(get_config)
from . import transitions
transitions.setup(get_config)
from . import review_pill
from . import pomodoro
from . import chime
review_pill.setup(get_config, write_config, __name__)
from . import background
from . import notch
from . import touch
from . import more
background.setup(get_config, __name__)
from . import companions
companions.setup(lambda: _is_dark_mode() or _home_always_dark())
from . import theme_rotation
photo_packs.moved_out(get_config())     # before the themes take their first turn


def _rotation_redraw():
    # a new theme at the day rollover: redraw the home screens; in review it shows next time
    if mw.state in ("deckBrowser", "overview"):
        background.redraw()


theme_rotation.setup(get_config, write_config, _rotation_redraw)
from . import forecast_band
from . import moments
from .icons import icon, CHEVRON_MASK

_dv_mod = None
_sv_mod = None
_eb_mod = None
_eb_action = None
_AI_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "ai")


def _webview_available() -> bool:
    try:
        from aqt.webview import AnkiWebView
        return AnkiWebView is not None
    except ImportError:
        return False


def _day_view():
    global _dv_mod
    if _dv_mod is None:
        from . import day_view as _m
        _m.setup(get_config, _edit_day_note, write_config,
                 lambda: _refresh_heatmap_screen() if mw.state in ("deckBrowser", "overview") else None)
        _dv_mod = _m
    return _dv_mod


def _stats_view():
    global _sv_mod
    if _sv_mod is None:
        from . import stats_view as _m
        _m.setup(get_config, write_config)
        _sv_mod = _m
    return _sv_mod


def _ai_search():
    from . import ai_search as _m
    if _m._get_config is None:
        _m.setup(get_config, write_config)
    return _m


def _eb_enabled(cfg=None) -> bool:
    try:
        return bool((cfg if cfg is not None else get_config()).get("beta_elemental_browser", False))
    except Exception:
        return False


def _eb_in_toolbar(cfg=None) -> bool:
    try:
        c = cfg if cfg is not None else get_config()
        return _eb_enabled(c) and (touch.phone() or bool(c.get("eb_toolbar", False)))
    except Exception:
        return False


def _eb():
    global _eb_mod
    if _eb_mod is None:
        from . import elemental_browser as _m
        _m.setup(get_config, write_config, THEME_FAMILIES, BROWSER_THEMES)
        if _eb_action is not None:
            _m._action = _eb_action
        _eb_mod = _m
    return _eb_mod


def _eb_toolbar_links(links, toolbar) -> None:
    if not _eb_in_toolbar():
        return
    try:
        link = toolbar.create_link("elementalbrowse", "Elemental", lambda: _eb().show(),
                                   tip=tx("Elemental Browser"), id="elementalbrowse")
    except Exception:
        return
    at = next((i + 1 for i, l in enumerate(links) if 'id="browse"' in str(l)), len(links))
    if touch.phone() and at and 'id="browse"' in str(links[at - 1]):
        links[at - 1] = link
    else:
        links.insert(at, link)


def _eb_install_menu() -> None:
    global _eb_action
    if _eb_action is None:
        _eb_action = QAction(tx("Elemental Browser (beta)…"), mw)
        qconnect(_eb_action.triggered, lambda: _eb().show())
        mw.form.menuTools.addAction(_eb_action)
        try:
            gui_hooks.top_toolbar_did_init_links.remove(_eb_toolbar_links)
        except (ValueError, AttributeError):
            pass
        try:
            gui_hooks.top_toolbar_did_init_links.append(_eb_toolbar_links)
        except AttributeError:
            pass
    _eb_update_menu()


def _eb_update_menu() -> None:
    if _eb_action is not None:
        _eb_action.setVisible(_eb_enabled())
    if not _eb_enabled() and _eb_mod is not None:
        _eb_mod.close()


_ai_sched_gen = 0


def _ai_cancel_schedule() -> None:
    global _ai_sched_gen
    _ai_sched_gen += 1


def _ai_maybe_schedule() -> None:
    """Finish any pending AI removal or schedule background catch-up without importing
    elemental_browser/ai_search on startup."""
    global _ai_sched_gen
    _ai_sched_gen += 1
    gen = _ai_sched_gen
    mod = sys.modules.get(__name__ + ".ai_search")
    if mod is not None and mod._get_config is not None:
        return      # ai_search._on_profile_open is already registered on profile_did_open
    if os.path.exists(os.path.join(_AI_ROOT, ".remove")):
        import shutil
        shutil.rmtree(_AI_ROOT, ignore_errors=True)
        return
    if not (os.path.exists(os.path.join(_AI_ROOT, "installed.json"))
            and os.path.isdir(os.path.join(_AI_ROOT, "lib"))):
        return
    if not _eb_enabled():
        return

    def _start_ai() -> None:
        try:
            if gen != _ai_sched_gen or mw.col is None or not _eb_enabled():
                return
            ai = _ai_search()
            if ai.installed() and (ai._last_sync == 0.0 or ai._dirty):
                ai.start_indexing()
        except Exception:
            _log_exc()

    QTimer.singleShot(30_000, _start_ai)


# ──────────────────────────────────────────────────────────────
# Updates on Windows
# ──────────────────────────────────────────────────────────────
# To update an add-on, Anki moves its user_files folder aside, then deletes the rest.
# Windows refuses either while a file inside is open, and the update fails ("Access is
# denied") every time Anki starts. Nothing here keeps a file open, but a write or the
# daily model fit can have one open for a moment: before Anki moves or deletes this
# add-on's folder, finish the queued writes, and if Windows still refuses, wait and try
# again for a few seconds.
UPDATE_RETRY_S = 10


def _release_files():
    try:
        from . import focus_log
        focus_log._flush()
    except Exception:
        pass
    review_pill.flush_log()


def _patient(fn, module, *args, **kwargs):
    deadline = time.time() + UPDATE_RETRY_S
    _release_files()
    while True:
        try:
            return fn(module, *args, **kwargs)
        except OSError as e:
            busy = isinstance(e, PermissionError) or getattr(e, "winerror", None) in (5, 32)
            if not busy or time.time() >= deadline:
                raise
            time.sleep(0.5)


def _guard_updates():
    am = getattr(mw, "addonManager", None)
    if am is None:
        return
    me = am.addonFromModule(__name__)
    for name in ("backupUserFiles", "deleteAddon"):
        orig = getattr(am, name, None)
        if orig is None or getattr(orig, "_elemental", False):
            continue

        def guarded(module, *args, _orig=orig, **kwargs):
            if module != me:
                return _orig(module, *args, **kwargs)
            return _patient(_orig, module, *args, **kwargs)

        guarded._elemental = True
        setattr(am, name, guarded)


try:
    _guard_updates()
except Exception:
    print(traceback.format_exc())

# FSRS Helper Functions
# FSRS-5 default weights for reference
FSRS_DEFAULT_WEIGHTS = [
    0.4072,  # w0: initial stability for Again
    1.1829,  # w1: initial stability for Hard
    3.1262,  # w2: initial stability for Good
    15.4722, # w3: initial stability for Easy
    7.2102,  # w4: difficulty weight
    0.5316,  # w5: difficulty weight
    1.0651,  # w6: difficulty weight
    0.0234,  # w7: difficulty weight
    1.616,   # w8: stability increase base
    0.1544,  # w9: stability increase decay
    1.0061,  # w10: stability increase retrievability factor
    1.6358,  # w11: fail stability decay
    0.1154,  # w12: fail stability modifier
    0.0,     # w13: hard penalty
    0.0,     # w14: easy bonus
    0.0,     # w15: (reserved)
    2.7488,  # w16: short-term stability
    0.0,     # w17: (reserved)
    0.9325,  # w18: (reserved)
]

# Where Deck Options keeps the optimized parameters, newest FSRS first (Anki uses the
# first that isn't empty). The snake_case names are from older versions of this add-on.
_FSRS_PARAM_KEYS = ("fsrsParams6", "fsrsParams5", "fsrsWeights", "fsrs_params_6", "fsrs_params_5")


def _saved_fsrs_weights(deck_id=None):
    """The optimized FSRS parameters in this deck's preset (no deck: the current deck's),
    or None if it has none."""
    try:
        if not mw.col:
            return None
        if not deck_id:
            deck_id = mw.col.decks.current()["id"]
        conf = mw.col.decks.config_dict_for_deck_id(deck_id)
        for key in _FSRS_PARAM_KEYS:
            w = (conf or {}).get(key)
            if w and len(w) >= 17:
                return [float(x) for x in w]
    except Exception:
        pass
    return None


def _get_fsrs_weights(deck_id=None):
    """The deck preset's optimized FSRS parameters, else FSRS's defaults."""
    return _saved_fsrs_weights(deck_id) or FSRS_DEFAULT_WEIGHTS

def _get_fsrs_params(deck_id=None):
    """Check if FSRS enabled and return parameters from deck config."""
    try:
        if not mw.col or not mw.col.get_config("fsrs"):
            return None

        # Get FSRS weights
        weights = _get_fsrs_weights(deck_id)

        # Get deck-specific desired retention if available
        desired_retention = 0.9  # Default
        if deck_id:
            try:
                conf = mw.col.decks.config_dict_for_deck_id(deck_id)
                if conf and conf.get("desiredRetention"):
                    dr = float(conf.get("desiredRetention"))
                    # Anki stores as decimal (0.9); guard against legacy percentage (90)
                    desired_retention = dr / 100.0 if dr > 1.0 else dr
            except:
                pass

        decay = -0.5  # FSRS decay constant
        factor = 0.9 ** (1/decay) - 1  # ~0.234

        return {
            'decay': decay,
            'factor': factor,
            'desired_retention': desired_retention,
            'weights': weights
        }
    except:
        return None

def _calculate_retrievability(stability, elapsed_days, params):
    """Calculate retrievability using FSRS formula: R = (1 + factor * t / s) ^ decay"""
    if stability <= 0:
        return 0.0
    return (1 + params['factor'] * elapsed_days / stability) ** params['decay']

def _predict_next_review(stability, target_retention, params):
    """Predict days until retrievability drops below target retention."""
    if stability <= 0:
        return 1
    ivl = stability / params['factor'] * (target_retention ** (1/params['decay']) - 1)
    return max(1, int(round(ivl)))

def _fsrs_stability_after_success(stability, difficulty, retrievability, params):
    """
    Calculate new stability after a successful review using FSRS algorithm.

    FSRS formula: S' = S * SInc
    where SInc = 1 + e^w8 * (11-D) * S^(-w9) * (e^(w10*(1-R)) - 1)

    Args:
        stability: Current stability (days)
        difficulty: Card difficulty (1-10)
        retrievability: Retrievability at review time (0-1)
        params: FSRS parameters including weights
    """
    weights = params.get('weights', FSRS_DEFAULT_WEIGHTS)
    w8 = weights[8] if len(weights) > 8 else 1.616
    w9 = weights[9] if len(weights) > 9 else 0.1544
    w10 = weights[10] if len(weights) > 10 else 1.0061

    # Clamp values to valid ranges
    difficulty = max(1, min(10, difficulty))
    retrievability = max(0.01, min(0.99, retrievability))
    stability = max(0.1, stability)

    # FSRS stability increase formula
    stability_increase = 1 + math.exp(w8) * (11 - difficulty) * (stability ** (-w9)) * (math.exp(w10 * (1 - retrievability)) - 1)

    # Allow natural growth; only guard against numerical pathologies
    stability_increase = max(1.0, min(100.0, stability_increase))

    return stability * stability_increase

def _fsrs_stability_after_fail(stability, difficulty, retrievability, params):
    """
    Calculate new stability after a failed review (lapse) using FSRS algorithm.

    FSRS formula: S' = w11 * D^(-w12) * ((S+1)^w13 - 1) * e^(w14*(1-R))
    Simplified: stability drops significantly on lapse
    """
    weights = params.get('weights', FSRS_DEFAULT_WEIGHTS)
    w11 = weights[11] if len(weights) > 11 else 1.6358
    w12 = weights[12] if len(weights) > 12 else 0.1154

    difficulty = max(1, min(10, difficulty))

    # Simplified lapse formula - stability drops to a fraction
    new_stability = w11 * (difficulty ** (-w12)) * (stability ** 0.2)
    return max(0.5, min(stability * 0.5, new_stability))

def _simulate_new_card_reviews(per_day_schedule, simulation_days, params, today_date):
    """
    Simulate future review workload generated by introducing new cards on a per-weekday schedule.

    Uses a min-heap of (due_day, stability, difficulty) tuples.  Cards are always reviewed on
    their scheduled day (retrievability == target_retention at review time), which is how FSRS
    derives the next interval.

    per_day_schedule : {weekday_int: count}  (0=Mon … 6=Sun)
    simulation_days  : how many days forward to simulate
    params           : FSRS params dict from _get_fsrs_params()
    today_date       : date object for "today" (day 0)

    Returns {date_str: review_count} for future days only.
    """
    import heapq

    weights = params.get('weights', FSRS_DEFAULT_WEIGHTS)
    s0 = (weights[2] if len(weights) > 2 else 3.126) * params.get('stability_scale', 1.0)
    d0 = 5.0
    target_retention = params['desired_retention']

    card_heap = []  # (due_day_offset, stability, difficulty)
    reviews_by_day = {}

    for day_offset in range(1, simulation_days + 1):
        day_date = today_date + timedelta(days=day_offset)
        weekday = day_date.weekday()  # 0=Mon … 6=Sun

        new_count = per_day_schedule.get(weekday, 0)
        for _ in range(new_count):
            first_ivl = max(1, int(round(s0)))
            heapq.heappush(card_heap, (day_offset + first_ivl, s0, d0))

        # Review every card that is due on or before today
        due_today = 0
        while card_heap and card_heap[0][0] <= day_offset:
            _, stability, difficulty = heapq.heappop(card_heap)
            due_today += 1
            new_stability = _fsrs_stability_after_success(
                stability, difficulty, target_retention, params)
            next_ivl = _predict_next_review(new_stability, target_retention, params)
            next_due = day_offset + next_ivl
            if next_due <= simulation_days:
                heapq.heappush(card_heap, (next_due, new_stability, difficulty))

        if due_today > 0:
            reviews_by_day[day_date.strftime("%Y-%m-%d")] = due_today

    return reviews_by_day

def _get_initial_stability(deck_id=None, rating="good"):
    """
    Get initial stability for new cards from FSRS weights.

    FSRS weights w[0]-w[3] are initial stabilities for Again, Hard, Good, Easy.
    """
    try:
        weights = _get_fsrs_weights(deck_id)
        rating_index = {"again": 0, "hard": 1, "good": 2, "easy": 3}.get(rating, 2)
        if weights and len(weights) > rating_index:
            return weights[rating_index]
        return 3.0  # Reasonable default
    except:
        return 3.0

def _settings_palette(night):
    """The Elemental Browser's colors, for Settings and the dialogs that share its look."""
    if night:
        return dict(win="#060708", side="#0e1013", card="#0e1013", border="#1d2026", border2="#272b33", inner="#1d2026",
                    text="#e4e6eb", sub="#9aa0ab", sub2="#9aa0ab", faint="#626873", hover="#121418", sunk="#121418",
                    accent="#8199f7", accent_soft="#18203a", seg_on="#272b33", scroll="#272b33",
                    match="rgba(129,153,247,0.28)")
    return dict(win="#eef0f4", side="#ffffff", card="#ffffff", border="#e2e5eb", border2="#cfd4dc", inner="#e2e5eb",
                text="#1a1e26", sub="#555d6b", sub2="#555d6b", faint="#8a919d", hover="#f6f7f9", sunk="#f6f7f9",
                accent="#3657d6", accent_soft="#e9eefc", seg_on="#ffffff", scroll="#c9ced6",
                match="rgba(54,87,214,0.16)")


def _group(title: str) -> QGroupBox:
    """A titled group. The English title stays on it, for looking it up (_ByTitle)."""
    g = QGroupBox(tx(title))
    g.setProperty("hmEn", title)
    return g


class _ByTitle(dict):
    """Groups by title, whatever the case (titles are sentence case, lookups may not be)."""

    def __getitem__(self, k):
        return super().__getitem__(k.lower())


def _row_parts(lay):
    """(label, setting, value label) when lay is a "Label: [setting] value" row, else None."""
    if not isinstance(lay, QHBoxLayout):
        return None
    ws = []
    for i in range(lay.count()):
        it = lay.itemAt(i)
        if it.spacerItem() is not None:
            continue
        if it.widget() is None:
            return None
        ws.append(it.widget())
    if not 2 <= len(ws) <= 3:
        return None
    if not (isinstance(ws[0], QLabel) and ws[0].text().rstrip().endswith(":")):
        return None
    if not isinstance(ws[1], (QSlider, QComboBox, QAbstractSpinBox)):
        return None
    if len(ws) == 3 and not isinstance(ws[2], QLabel):
        return None
    return ws[0], ws[1], ws[2] if len(ws) == 3 else None


def _line_up(vbox):
    """Rows of "Label: [setting] value" in vbox go into one grid, so every label, slider
    and value lines up; checkboxes and anything else span the row in between."""
    if not isinstance(vbox, QVBoxLayout):
        return
    if sum(1 for i in range(vbox.count()) if _row_parts(vbox.itemAt(i).layout())) < 2:
        return
    items = [vbox.takeAt(0) for _ in range(vbox.count())]
    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(10)
    grid.setVerticalSpacing(max(6, vbox.spacing()))
    grid.setColumnStretch(1, 1)
    grid.setProperty("hmHelpCol", 3)
    row, tail = 0, []
    for it in items:
        sub = it.layout()
        parts = _row_parts(sub)
        if parts:
            label, setting, value = parts
            for w in parts:
                if w is not None:
                    sub.removeWidget(w)
            grid.addWidget(label, row, 0)
            if isinstance(setting, QSlider):
                grid.addWidget(setting, row, 1)
            else:
                grid.addWidget(setting, row, 1, Qt.AlignmentFlag.AlignLeft)
            if value is not None:
                grid.addWidget(value, row, 2)
        elif it.widget() is not None:
            grid.addWidget(it.widget(), row, 0, 1, 4)
        elif sub is not None:
            grid.addLayout(sub, row, 0, 1, 4)
        elif it.spacerItem() is not None:
            sp = it.spacerItem()
            if sp.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Expanding:
                tail.append(sp)
                continue
            grid.addItem(sp, row, 0, 1, 4)
        row += 1
    # the spare width goes to the sliders when one can stretch, else to an empty last
    # column, so the labels' column stays as wide as its longest label
    grow = any(isinstance(grid.itemAtPosition(r, 1).widget(), QSlider)
               and grid.itemAtPosition(r, 1).widget().maximumWidth() > 2000
               for r in range(grid.rowCount()) if grid.itemAtPosition(r, 1) is not None
               and grid.itemAtPosition(r, 1).widget() is not None)
    if not grow:
        grid.setColumnStretch(1, 0)
        grid.setColumnStretch(4, 1)
    vbox.addLayout(grid)
    for sp in tail:
        vbox.addItem(sp)


def _tidy_page(body):
    """One spacing for every Settings page, whichever tab it was built in:
    cards get the same inner margins, a group inside a card is a flat section (its rule
    is the CSS's) lined up with the rest of the card, and dropdowns and number boxes in
    a form keep their own width instead of stretching across the card."""
    def nested(g):
        p = g.parentWidget()
        while p is not None and p is not body:
            if isinstance(p, QGroupBox) or p.objectName() == "hmCard":
                return True
            p = p.parentWidget()
        return False
    for g in body.findChildren(QGroupBox):
        lay = g.layout()
        if lay is not None:
            _line_up(lay)
            for i in range(lay.count()):
                _line_up(lay.itemAt(i).layout())
            if nested(g):
                lay.setContentsMargins(0, 6, 0, 0)
            else:
                lay.setContentsMargins(4, 2, 4, 2)
    for f in body.findChildren(QFormLayout):
        f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for row in range(f.rowCount()):
            item = f.itemAt(row, QFormLayout.ItemRole.FieldRole)
            w = item.widget() if item is not None else None
            if isinstance(w, (QComboBox, QAbstractSpinBox)):
                sp = w.sizePolicy()
                sp.setHorizontalPolicy(QSizePolicy.Policy.Fixed)
                w.setSizePolicy(sp)


def _switch_icons(night, accent):
    """{state: path} of the little switch pictures Settings draws its checkboxes as (on in the
    accent color, off in gray, faded when disabled). Drawn at twice the size they show, so they
    stay sharp; paths with forward slashes, since a Qt style sheet reads backslashes as escapes."""
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".switches")
    os.makedirs(folder, exist_ok=True)
    off_track = "#2c3038" if night else "#cfd4dc"
    out = {}
    for state, track, x in (("on", accent, 46), ("off", off_track, 22)):
        for dis, op in (("", 1), ("_dis", 0.4)):
            name = f"{state}{dis}_{'n' if night else 'd'}_{accent.lstrip('#')}.svg"
            path = os.path.join(folder, name)
            if not os.path.exists(path):
                svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="68" height="40" viewBox="0 0 68 40">'
                       f'<g opacity="{op}"><rect x="2" y="2" width="64" height="36" rx="18" fill="{track}"/>'
                       f'<circle cx="{x}" cy="20" r="14" fill="#ffffff"/></g></svg>')
                with open(path, "w", encoding="utf-8") as f:
                    f.write(svg)
            out[state + dis] = path.replace("\\", "/")
    return out


def _settings_css(night):
    """The settings window's look, matching the Elemental Browser: a sidebar, pages of cards made
    of rows, light or dark, checkboxes drawn as switches. The What's New dialog uses it too."""
    from . import settings_layout as _sl
    c = dict(_settings_palette(night))
    c["down"] = _sl.icon_path("down", c["sub"], 2.2)
    c["up"] = _sl.icon_path("up", c["sub"], 2.2)
    c["list"] = "" if touch.phone() else "combobox-popup: 0;"      # a list under the box (settings_layout.ComboMenus)
    try:
        sw = _switch_icons(night, c["accent"])
        cb = _sl.check_box_icons(night, c["accent"])
        switches = (
            "QCheckBox { spacing: 9px; }\n"
            "QCheckBox::indicator { width: 30px; height: 18px; border: none; background: transparent; }\n"
            "QCheckBox::indicator:hover, QCheckBox::indicator:pressed, QCheckBox::indicator:focus "
            "{ border: none; background: transparent; }\n"
            f'QCheckBox::indicator:unchecked {{ image: url("{sw["off"]}"); }}\n'
            f'QCheckBox::indicator:checked {{ image: url("{sw["on"]}"); }}\n'
            f'QCheckBox::indicator:unchecked:disabled {{ image: url("{sw["off_dis"]}"); }}\n'
            f'QCheckBox::indicator:checked:disabled {{ image: url("{sw["on_dis"]}"); }}\n'
            'QCheckBox[hmPlain="true"] { spacing: 7px; }\n'
            'QCheckBox[hmPlain="true"]::indicator { width: 15px; height: 15px; }\n'
            f'QCheckBox[hmPlain="true"]::indicator:unchecked {{ image: url("{cb["off"]}"); }}\n'
            f'QCheckBox[hmPlain="true"]::indicator:checked {{ image: url("{cb["on"]}"); }}\n')
    except Exception:
        switches = ""
    return switches + """
QDialog#hmSettings {{ background: {win}; }}
QWidget#hmSidebar {{ background: {side}; border-right: 1px solid {border}; }}
QWidget#hmTopbar {{ background: {side}; border-bottom: 1px solid {border}; }}
QLineEdit#hmSearch {{ padding: 4px 8px; min-height: 20px; border-radius: 8px; border: 1px solid {border}; background: {sunk}; color: {text}; }}
QLineEdit#hmSearch:focus {{ border-color: {border2}; background: {card}; }}
QListWidget#hmNav {{ background: transparent; border: none; outline: 0; font-size: 13px; }}
QListWidget#hmNav::item {{ padding: 5px 8px; margin: 1px 0px; border-radius: 7px; color: {sub}; }}
QListWidget#hmNav::item:hover:!selected {{ background: {hover}; }}
QListWidget#hmNav::item:selected {{ background: {accent_soft}; color: {text}; }}
QListWidget#hmNav::item:disabled {{ color: {faint}; font-size: 10px; font-weight: 600; padding: 12px 8px 2px 8px; background: transparent; }}
QScrollArea#hmPage, QWidget#hmPageBody {{ background: {win}; border: none; }}
QLabel#hmPageTitle {{ font-size: 20px; font-weight: 600; color: {text}; }}
QLabel#hmBrand {{ font-size: 15px; font-weight: 600; color: {text}; }}
QLabel#hmPageSub {{ color: {sub}; }}
QWidget#hmPageBody QGroupBox {{ background: {card}; border: 1px solid {border}; border-radius: 10px;
    margin-top: 26px; padding: 0px; font-size: 11px; font-weight: 600; }}
QWidget#hmPageBody QGroupBox QWidget {{ font-size: 13px; font-weight: 400; }}
QWidget#hmPageBody QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 4px; top: 6px; color: {faint}; }}
QWidget#hmPageBody QGroupBox[hmSection="true"], QWidget#hmPageBody QGroupBox QGroupBox {{ background: transparent; border: none;
    border-top: 1px solid {border}; border-radius: 0px; margin-top: 30px; padding: 0px; }}
QWidget#hmPageBody QGroupBox QGroupBox::title {{ left: 14px; top: 8px; }}
QFrame#hmRow {{ background: transparent; border: none; border-top: 1px solid {border}; }}
QFrame#hmRow[hmFirst="true"], QFrame#hmRow[hmNote="true"] {{ border-top: none; }}
QFrame#hmRow[hmFeature="true"]:hover {{ background: {hover}; }}
QLabel#hmFeatIcon {{ background: {sunk}; border-radius: 7px; }}
QLabel[hmRowLabel="true"] {{ color: {text}; }}
QLabel[hmRowLabel="true"]:disabled {{ color: {faint}; }}
QLabel[hmRowNote="true"], QWidget#hmPageBody QGroupBox QLabel[hmRowNote="true"] {{ color: {faint}; font-size: 11.5px; }}
QLabel[hmRowNote="true"]:disabled, QLabel[hmUnit="true"]:disabled {{ color: {faint}; }}
QLabel[hmUnit="true"] {{ color: {sub}; }}
QFrame#hmCard {{ background: {card}; border: 1px solid {border}; border-radius: 10px; }}
QWidget#hmCardBody {{ background: transparent; }}
QWidget#hmPageBody QFrame#hmCard QGroupBox {{ background: transparent; border: none; border-top: 1px solid {border};
    border-radius: 0px; margin-top: 30px; padding: 0px; }}
QWidget#hmPageBody QFrame#hmCard QGroupBox::title {{ left: 14px; top: 8px; }}
QWidget#hmPageBody QPlainTextEdit {{ background: {win}; border: 1px solid {border}; border-radius: 8px;
    padding: 6px; color: {text}; }}
QFrame#hmPreview {{ border: 1px solid {border}; border-radius: 8px; background: {win}; }}
QToolButton#hmFold {{ border: none; color: {accent}; font-weight: 600; padding: 4px 2px; }}
QPushButton {{ border: 1px solid {border2}; border-radius: 7px; padding: 4px 11px; background: {card}; color: {text}; min-height: 17px; }}
QPushButton:hover {{ background: {hover}; }}
QPushButton:pressed {{ background: {border}; }}
QPushButton:disabled {{ color: {faint}; }}
QPushButton:default {{ border-color: {border2}; }}
QPushButton#hmPrimary {{ background: {text}; color: {card}; border-color: {text}; font-weight: 600; padding: 4px 18px; }}
QPushButton#hmPrimary:hover {{ background: {sub}; border-color: {sub}; }}
QPushButton#hmGhost {{ border-color: transparent; background: transparent; color: {sub}; }}
QPushButton#hmGhost:hover {{ background: {hover}; color: {text}; }}
QPushButton#hmPick {{ padding: 4px 9px; }}
QPushButton#hmDanger {{ color: #d6453c; }}
QWidget#hmSegBox {{ background: {sunk}; border: 1px solid {border}; border-radius: 8px; }}
QPushButton#hmSegBtn {{ border: 1px solid transparent; border-radius: 6px; padding: 2px 10px; background: transparent; color: {sub}; min-height: 17px; font-size: 12px; }}
QPushButton#hmSegBtn:hover:!checked {{ color: {text}; background: transparent; }}
QPushButton#hmSegBtn:checked {{ background: {seg_on}; color: {text}; border-color: {border}; }}
QPushButton#hmSegBtn:disabled {{ color: {faint}; }}
QFrame#hmStep {{ background: {sunk}; border: 1px solid {border}; border-radius: 11px; }}
QLabel#hmStepText {{ font-size: 12px; font-weight: 600; color: {text}; }}
QLabel#hmStepText:disabled {{ color: {faint}; }}
QToolButton#hmStepX {{ border: none; background: transparent; color: {sub}; font-size: 13px; padding: 0 3px; }}
QToolButton#hmStepX:hover {{ color: {text}; }}
QToolButton#hmStepAdd {{ border: 1px dashed {border2}; border-radius: 11px; background: transparent; color: {accent}; font-size: 13px; font-weight: 600; padding: 1px 9px; }}
QToolButton#hmStepAdd:hover {{ background: {hover}; }}
QToolButton#hmStepAdd:disabled {{ color: {faint}; }}
QLineEdit#hmStepEdit {{ border: 1px solid {accent}; border-radius: 11px; padding: 1px 8px; background: {card}; color: {text}; font-size: 12px; }}
QComboBox {{ border: 1px solid {border2}; border-radius: 7px; padding: 3px 22px 3px 9px; background: {card}; color: {text}; min-height: 19px; {list} }}
QComboBox:hover {{ background: {hover}; }}
QComboBox:disabled {{ color: {faint}; }}
QComboBox::drop-down {{ border: none; width: 20px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url("{down}"); width: 11px; height: 11px; }}
QComboBox QAbstractItemView {{ background: {card}; color: {text}; border: 1px solid {border}; selection-background-color: {accent_soft};
    selection-color: {text}; outline: 0; padding: 4px; }}
QAbstractSpinBox, QLineEdit, QKeySequenceEdit QLineEdit {{ border: 1px solid {border2}; border-radius: 7px; padding: 3px 6px; background: {card};
    color: {text}; min-height: 19px; selection-background-color: {accent_soft}; selection-color: {text}; }}
QAbstractSpinBox:disabled, QLineEdit:disabled {{ color: {faint}; }}
QAbstractSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 16px; border: none; background: transparent; }}
QAbstractSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 16px; border: none; background: transparent; }}
QAbstractSpinBox::up-arrow {{ image: url("{up}"); width: 9px; height: 9px; }}
QAbstractSpinBox::down-arrow {{ image: url("{down}"); width: 9px; height: 9px; }}
QSlider::groove:horizontal {{ height: 4px; background: {border2}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
QSlider::sub-page:horizontal:disabled {{ background: {faint}; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0px; border-radius: 8px; background: #ffffff; border: 1px solid {border2}; }}
QFrame#hmPop {{ background: {card}; border: 1px solid {border2}; border-radius: 0px; }}
QScrollArea#hmPopList, QWidget#hmPopBody {{ background: transparent; border: none; }}
QDialog#hmSettings QScrollBar:vertical {{ width: 12px; background: transparent; margin: 0px; }}
QDialog#hmSettings QScrollBar::handle:vertical {{ background: {scroll}; border-radius: 3px; min-height: 40px; margin: 3px; }}
QDialog#hmSettings QScrollBar::add-line:vertical, QDialog#hmSettings QScrollBar::sub-line:vertical {{ height: 0px; }}
QDialog#hmSettings QScrollBar::add-page:vertical, QDialog#hmSettings QScrollBar::sub-page:vertical {{ background: transparent; }}
QPushButton#hmDay {{ min-width: 26px; padding: 3px 4px; border-radius: 6px; border: 1px solid {border}; background: {card}; color: {text}; }}
QPushButton#hmDay:checked {{ background: {accent}; border-color: {accent}; color: white; }}
QPushButton[hmSeg] {{ padding: 2px 9px; margin: 0px; border: 1px solid {border}; border-left: none;
    border-bottom: 1px solid {border}; border-radius: 0px; outline: none;
    background: {card}; color: {text}; font-size: 12px; }}
QPushButton[hmSeg]:focus {{ margin: 0px; border: 1px solid {border}; border-left: none; }}
QPushButton[hmSeg="first"]:focus {{ border-left: 1px solid {border}; }}
QPushButton[hmSeg="first"] {{ border-left: 1px solid {border}; border-top-left-radius: 6px; border-bottom-left-radius: 6px; }}
QPushButton[hmSeg="last"] {{ border-top-right-radius: 6px; border-bottom-right-radius: 6px; }}
QPushButton[hmSeg]:hover:!checked {{ background: {hover}; }}
QPushButton[hmSeg]:checked {{ background: {accent_soft}; border-color: {border}; color: {text}; font-weight: 600; }}
QPushButton[hmStep="true"] {{ padding: 0px; font-size: 13px; font-weight: 600; color: {accent}; }}
QPushButton[hmStep="true"]:pressed {{ background: {hover}; }}
QPushButton[hmStep="true"]:disabled {{ color: {faint}; }}
QSpinBox#hmStepVal {{ border: 1px solid {border}; border-left: none; border-radius: 0px; margin: 0px; padding: 0px 2px; background: {card};
    color: {text}; font-size: 12px; }}
QToolButton#hmStripArrow {{ border: none; border-radius: 6px; color: {text}; font-size: 22px; padding: 0px; }}
QToolButton#hmStripArrow:hover {{ background: {hover}; }}
QToolButton#hmStripArrow:disabled {{ color: {border}; }}
QFrame#hmRule {{ border: none; border-top: 1px solid {border}; max-height: 1px; }}
QLabel[hmMatch="true"], QCheckBox[hmMatch="true"], QRadioButton[hmMatch="true"], QPushButton[hmMatch="true"] {{ background: {match}; border-radius: 4px; }}
QWidget#hmFooter {{ background: {side}; border-top: 1px solid {border}; }}
QLabel#hmVersion {{ color: {faint}; }}
QLabel#hmHelp {{ color: {faint}; border: 1px solid {faint}; border-radius: 7px; font-size: 10px; font-weight: 700; }}
QLabel#hmHelp:hover {{ color: {accent}; border-color: {accent}; }}
QToolTip {{ background: {card}; color: {text}; border: 1px solid {border}; border-radius: 6px; padding: 2px 4px; }}
""".format(**c)


@functools.lru_cache(maxsize=64)     # the strip's and the picker's sizes of every photo
def _theme_thumb(path, w, h):
    """A theme card's photo, scaled to the card: decoding a full-size photo takes ~30 ms,
    so it's done when the card is first drawn, and once a session."""
    if path.endswith(".heic"):          # a Mac wallpaper: Qt can't always read these
        try:
            from . import mac_images
            return QImage(mac_images.pixels(path, 0, w, h), w, h, w * 4, QImage.Format.Format_RGB32).copy()
        except Exception:
            return None
    img = QImage(path)
    if img.isNull():
        return pictures.read(path, w, h)
    return img.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)


@functools.lru_cache(maxsize=32)
def _day_thumb(paths, w, h):
    """A card's picture for a theme that changes through the day: its sunrise, midday,
    sunset and night pictures side by side, each running into the next. With only a day and
    a night picture it's a clean split down the middle."""
    out = None
    for i, path in enumerate(paths):
        r = QImageReader(path)          # scaled while it's read: much quicker than reading it whole
        size = r.size()
        if size.isEmpty():
            img = pictures.read(path, w, h)
        else:
            r.setScaledSize(size.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
            img = r.read()
        if img is None or img.isNull():
            return None
        img = img.copy((img.width() - w) // 2, (img.height() - h) // 2, w, h)
        img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        if out is None:
            out = img
            continue
        edge = w * i / len(paths)
        if len(paths) == 2:
            p = QPainter(out)
            p.drawImage(QRect(round(edge), 0, w, h), img, QRect(round(edge), 0, w, h))
            p.end()
            continue
        fade = QLinearGradient(edge - w * .1, 0, edge + w * .1, 0)
        fade.setColorAt(0, QColor(0, 0, 0, 0))
        fade.setColorAt(1, QColor(0, 0, 0, 255))
        p = QPainter(img)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.fillRect(img.rect(), fade)
        p.end()
        p = QPainter(out)
        p.drawImage(0, 0, img)
        p.end()
    return out


def _draw_day_mark(p, x, y, color):
    """A small sun and moon, 25 x 12, for a theme that changes through the day."""
    p.setPen(QPen(color, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(color)
    cx, cy = x + 6, y + 6
    p.drawEllipse(QPointF(cx, cy), 2.1, 2.1)
    for i in range(8):
        a = math.pi * i / 4
        p.drawLine(QPointF(cx + 4.1 * math.cos(a), cy + 4.1 * math.sin(a)),
                   QPointF(cx + 5.3 * math.cos(a), cy + 5.3 * math.sin(a)))
    moon, bite = QPainterPath(), QPainterPath()
    moon.addEllipse(QPointF(x + 19.5, cy), 4.6, 4.6)
    bite.addEllipse(QPointF(x + 21.8, cy - 1.7), 3.9, 3.9)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPath(moon.subtracted(bite))


class _FirstShow(QObject):
    def __init__(self, widget, fn):
        super().__init__(widget)
        self.fn = fn
        widget.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Show and self.fn is not None:
            fn, self.fn = self.fn, None
            try:
                fn()
            except Exception:
                pass
            obj.removeEventFilter(self)
        return False


def _when_first_shown(widget, fn):
    """Run fn the first time widget is shown (e.g. its Settings page is opened)."""
    _FirstShow(widget, fn)


class _LazyCombo(QComboBox):
    """An editable combo box whose items (items() -> list of str) are added the first time
    it's opened or focused. Its text can be set before that."""

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self._items = items

    def fill(self):
        if self._items is None:
            return
        items, self._items = self._items, None
        text = self.currentText()
        self.blockSignals(True)     # the text stays what it was; nothing to react to
        try:
            self.addItems(items())
            self.setCurrentText(text)
        finally:
            self.blockSignals(False)

    def showPopup(self):
        self.fill()
        super().showPopup()

    def focusInEvent(self, e):
        self.fill()
        super().focusInEvent(e)


class _ThemeCard(QWidget):
    """A theme in the gallery: a small heatmap, the deck pills, and the name, drawn in the
    theme's colors for Anki's current mode. photo_first (the Settings strip): the photo in
    full, the heatmap fading in over it while the pointer is on the card."""
    W, H = 136, 108
    # cell levels (0 = no reviews … 4 = busiest); the last columns are the forecast
    _LEVELS = ["0123432101", "1234321012", "2343210123", "1232101234", "0121012343"]
    _AHEAD = (0.9, 0.7, 0.8, 0.6, 0.75)    # forecast shading, first forecast column
    shade = False                         # Shade forecast by cards due (set by Settings)
    CELL, GAP = 8, 2.2
    GRID_W, GRID_H = 12 * 8 + 11 * 2.2, 5 * 8 + 4 * 2.2
    FADE_MS = 200

    def __init__(self, key, name, colors, night, on_pick, photo_path=None, parent=None, scale=1.0, size=None,
                 photo_first=False, credit=None, scenes=None, pack=None, mac=None):
        super().__init__(parent)
        if size:
            self.W, self.H = size        # the Settings strip's size
        self.key, self.name, self.colors, self.night, self.on_pick = key, name, colors, night, on_pick
        self.selected = False
        self.check = False              # draw a check badge when selected (rotation picker)
        self.photo = None
        self.photo_path = photo_path     # decoded when first drawn (_theme_thumb), not with the window
        self.scenes = scenes             # the day's pictures, for a theme that changes through it
        self.pack = pack                 # called with the key when the card is a download (photo_packs)
                                         # or a Mac wallpaper not used yet (mac_wallpapers)
        self.mac = mac                   # for one of those: True if this Mac has the full wallpaper
        self.scale = scale               # drawn at W x H, shown this much smaller
        self.photo_first = bool(photo_first and photo_path)
        self.reveal = 0.0 if self.photo_first else 1.0     # how far the heatmap is faded in
        self._anim = None
        self.setFixedSize(round(self.W * scale), round(self.H * scale))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.credit = credit             # the photographer (tooltip; the gallery shows it on hover)
        self.on_hover = None             # called with the key on hover, None on leave
        self.on_remove = None            # called with the key when Remove is clicked; droppable(key) says when it shows
        self.droppable = None
        self.window_card = False         # in the Get more window: no heatmap over it, Remove at the top
        self.over = False                # the pointer is on it
        through = tx("Changes through the day")
        self.setToolTip(f"{name}\n" + tx("Photo by {name} on Unsplash", name=credit) if credit else
                        f"{name}\n{through}\n{photo_packs.PACKS[key]['credit_full']}"
                        if key in photo_packs.PACKS else f"{name}\n{through}" if scenes or mac is not None else name)

    def set_colors(self, colors):
        self.colors = colors
        self.update()

    def set_selected(self, on):
        self.selected = on
        self.update()

    def mousePressEvent(self, e):
        if touch.phone():       # once the finger lifts: until then it may be a swipe
            self._down = not _ThemeStrip.halted
        else:
            self._pick(e)

    def mouseReleaseEvent(self, e):
        if getattr(self, "_down", False):
            self._down = False
            if self.rect().contains(e.position().toPoint()):
                self._pick(e)

    def _remove_rect(self):
        """Where Remove is drawn (in W x H): on hover, always in the window on a touch screen."""
        if self.on_remove is None or not (self.over or (self.window_card and touch.phone())) or not self.droppable(self.key):
            return None
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.DemiBold)
        w = QFontMetricsF(f).horizontalAdvance(tx("Remove")) + 16
        return QRectF(self.W - 8 - w, 8 if self.window_card else self.H - 28, w, 20)

    def _paint_remove(self, p, r):
        f = p.font()
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 185))
        p.drawRoundedRect(r, 10, 10)
        p.setPen(QColor("#ffffff"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, tx("Remove"))

    def refresh(self):
        """In the Get more window: a download came in, or was removed."""
        here = photo_packs.here(self.key)
        if here != (self.pack is None):
            self.pack = None if here else self.get
            self.photo = None
            if self.key in photo_packs.PACKS:
                self.photo_path = background.builtin_file(self.key) if here else photo_packs.preview(self.key)
                self.scenes = background.scenes(self.key) if here else None
        self.update()

    def _pick(self, e):
        r = self._remove_rect()
        if r is not None and r.adjusted(-4, -4, 4, 4).contains(e.position() / self.scale):
            self.on_remove(self.key)
        elif self.pack is None:
            self.on_pick(self.key)
        elif self.mac is not None:
            self.pack(self.key)
        elif not photo_packs.busy(self.key):
            self.pack(self.key)
        elif e.position().x() > self.width() - 34 * self.scale \
                and e.position().y() < 34 * self.scale:
            photo_packs.cancel(self.key)    # the \u00d7
            self.pack(None)

    def set_downloaded(self, photo_path, scenes):
        """The pack is here: an ordinary theme card from now on."""
        self.pack, self.photo_path, self.scenes, self.photo = None, photo_path, scenes, None
        self.update()

    def _paint_mac(self, p):
        """A Mac wallpaper's mark: Not downloaded, or how far along its pictures are."""
        W, H = self.W, self.H
        getting = mac_wallpapers.busy(self.key)
        if self.mac and not getting:
            return
        text = tx("Getting ready") if getting else tx("Not downloaded")
        f = p.font()
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        w = QFontMetricsF(f).horizontalAdvance(text) + 16
        r = QRectF(W - 8 - w, 8, w, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(r, 10, 10)
        p.setPen(QColor("#ffffff"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        if getting:
            self._paint_progress(p, mac_wallpapers.state["done"] / max(1, mac_wallpapers.state["total"]))

    def _paint_progress(self, p, part):
        W, H = self.W, self.H
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(2, 2, W - 4, H - 4), 9, 9)
        p.save()
        p.setClipPath(clip)
        p.fillRect(QRectF(2, H - 6, W - 4, 4), QColor(255, 255, 255, 70))
        p.fillRect(QRectF(2, H - 6, (W - 4) * min(1.0, part), 4), QColor("#0a84ff" if self.night else "#007aff"))
        p.restore()

    def _paint_pack(self, p):
        """A download's mark: its size, then how far along it is with an \u00d7, or Try again."""
        W, H, size = self.W, self.H, photo_packs.size(self.key)
        total = photo_packs.mb_text(size)
        getting, waiting = photo_packs.busy(self.key), photo_packs.waiting(self.key)
        failed = not getting and photo_packs.failed(self.key)
        got = photo_packs.state["got"] if getting and not waiting else 0
        text = tx("Waiting") if waiting else tx("{n} of {of} MB", n=photo_packs.mb_text(got) if got else "0", of=total) if getting \
            else tx("Try again") if failed else f"{total} MB"
        f = p.font()
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        tw = QFontMetricsF(f).horizontalAdvance(text)
        w = tw + 16 + (0 if failed else 15)
        r = QRectF(W - 8 - w, 8, w, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(r, 10, 10)
        pen = QPen(QColor("#ffffff"), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        y = r.center().y()
        if getting:
            x = r.right() - 11
            p.drawLine(QPointF(x - 3, y - 3), QPointF(x + 3, y + 3))
            p.drawLine(QPointF(x - 3, y + 3), QPointF(x + 3, y - 3))
        elif not failed:
            x = r.x() + 12
            for a, b in (((0, -4.5), (0, 1.6)), ((-2.8, -1), (0, 1.8)), ((2.8, -1), (0, 1.8)), ((-4, 4.7), (4, 4.7))):
                p.drawLine(QPointF(x + a[0], y + a[1]), QPointF(x + b[0], y + b[1]))
        p.drawText(QRectF(r.x() + (20 if not (getting or failed) else 8), r.y(), tw + 4, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
        if getting:
            self._paint_progress(p, got / size)

    # the heatmap fades in on hover and out on leave: one short fade each time, never looping
    def enterEvent(self, e):
        self.over = True
        self.update()
        self._fade(1.0)
        if self.on_hover:
            self.on_hover(self.key)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.over = False
        self.update()
        self._fade(0.0)
        if self.on_hover:
            self.on_hover(None)
        super().leaveEvent(e)

    def _fade(self, to):
        if not self.photo_first or self.window_card:
            return
        # one animation per card, reused: a stopped one set to delete itself can't be stopped again
        if self._anim is None:
            self._anim = QVariantAnimation(self)
            self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._anim.valueChanged.connect(lambda v: self._set_reveal(float(v)))
        self._anim.stop()
        try:
            still = lowpower.motion(get_config()) == "off"
        except Exception:
            still = False
        if still or abs(to - self.reveal) < 0.01:
            self._set_reveal(to)
            return
        self._anim.setStartValue(float(self.reveal))
        self._anim.setEndValue(float(to))
        self._anim.setDuration(max(1, int(self.FADE_MS * abs(to - self.reveal))))
        self._anim.start()

    def _set_reveal(self, v):
        self.reveal = v
        self.update()

    def paintEvent(self, e):
        c = self.colors
        night = self.night
        W, H = self.W, self.H
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.scale != 1.0:
            p.scale(self.scale, self.scale)
        bg = QColor("#262629" if night else "#ffffff")
        edge = QColor("#0a84ff" if night else "#007aff") if self.selected else QColor("#3a3a3e" if night else "#dcdce1")
        p.setPen(QPen(edge, 1))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(1.5, 1.5, W - 3, H - 3), 10, 10)
        if self.photo is None and self.photo_path:
            # decoded at the size it's shown (scale, and 2x for sharp screens), drawn into W x H
            tw, th = round(W * self.scale * 2), round(H * self.scale * 2)
            self.photo = (_day_thumb(self.scenes, tw, th) if self.scenes else None) or _theme_thumb(self.photo_path, tw, th)
            if self.photo is None:
                self.photo_path = None
        photo_first = self.photo_first and self.photo is not None
        reveal = self.reveal if photo_first else 1.0
        gw, gh, cell, gap = self.GRID_W, self.GRID_H, self.CELL, self.GAP
        name_h = 16
        if photo_first:
            pad = 8
            pw, ph = gw + 2 * pad, gh + 6 + 14 + 2 * pad
            px0 = (W - pw) / 2
            py0 = max(6.0, (H - name_h - 10 - ph) / 2)
            x0, y0 = px0 + pad, py0 + pad
            name_rect = QRectF(12, H - name_h - 8, W - 24, name_h)
        else:
            x0, y0 = (W - gw) / 2, 11
            px0, py0, pw, ph = x0 - 6, 6, gw + 12, 78
            name_rect = QRectF(x0, 87 + (H - 108), W - 2 * x0, name_h)
        if self.photo is not None:
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(2, 2, W - 4, H - 4), 9, 9)
            p.save()
            p.setClipPath(clip)
            iw, ih = self.photo.width(), self.photo.height()
            k = min(iw / W, ih / H)          # the centered part of the photo with the card's shape
            sw, sh = W * k, H * k
            p.drawImage(QRectF(0, 0, W, H), self.photo, QRectF((iw - sw) / 2, (ih - sh) / 2, sw, sh))
            # a soft shade under the name, so it reads on any photo
            shade = QLinearGradient(0, H - 40, 0, H)
            shade.setColorAt(0, QColor(0, 0, 0, 0))
            shade.setColorAt(1, QColor(0, 0, 0, 140))
            p.fillRect(QRectF(0, H - 40, W, 40), shade)
            p.restore()
            if reveal > 0:
                # the frosted panel, like the heatmap on that background
                panel = QColor(bg)
                panel.setAlphaF(0.82)
                p.setOpacity(reveal)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(panel)
                p.drawRoundedRect(QRectF(px0, py0, pw, ph), 8, 8)
                p.setOpacity(1)
        if reveal > 0:
            empty = QColor(c["empty_color_night"] if night else c["empty_color"])
            base = QColor(c["base_color"])
            p.setPen(Qt.PenStyle.NoPen)
            for r, row in enumerate(self._LEVELS):
                for col, ch in enumerate(row + "00"):
                    x, y = x0 + col * (cell + gap), y0 + r * (cell + gap)
                    if col >= 10 and self.shade:
                        p.setBrush(QColor(c.get("forecast_shade_color") or DEFAULT_CONFIG["forecast_shade_color"]))
                        op = self._AHEAD[r] * (1 if col == 10 else 0.7)
                    elif col >= 10:
                        p.setBrush(QColor(c["forecast_color"]))
                        op = 0.55 if r % 2 else 0.35
                    else:
                        lvl = int(ch)
                        if lvl == 0:
                            p.setBrush(empty)
                            op = 1
                        else:
                            p.setBrush(base)
                            op = (0.28, 0.52, 0.76, 1.0)[lvl - 1]
                    p.setOpacity(op * reveal)
                    p.drawRoundedRect(QRectF(x, y, cell, cell), 2.5, 2.5)
            p.setOpacity(reveal)
            tx, ty = x0 + 9 * (cell + gap), y0 + 2 * (cell + gap)
            p.setPen(QPen(QColor(c["today_color"]), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(tx - 1, ty - 1, cell + 2, cell + 2), 3, 3)
            # the deck list's count pills
            f = p.font()
            f.setPixelSize(9)
            f.setBold(True)
            p.setFont(f)
            px, py = x0, y0 + gh + 6
            for key, n in (("pill_new_color", "24"), ("pill_learn_color", "3"), ("pill_due_color", "180")):
                w = 14 + 6 * len(n)
                col = QColor(c[key])
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(px, py, w, 14), 7, 7)
                p.setPen(QColor(themes.readable_text(c[key])))
                p.drawText(QRectF(px, py, w, 14), Qt.AlignmentFlag.AlignCenter, n)
                px += w + 5
            p.setOpacity(1)
        f = p.font()
        f.setPixelSize(12)
        f.setBold(False)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        if self.photo is not None:
            p.setPen(QColor(0, 0, 0, 170))
            p.drawText(name_rect.translated(0, 1), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.name)
            p.setPen(QColor("#ffffff"))
        else:
            p.setPen(QColor("#e8e8ea" if night else "#1d1d1f"))
        p.drawText(name_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.name)
        drop = self._remove_rect()
        if (self.scenes or (self.pack and self.key not in photo_packs.PHOTOS)) and self.photo is not None \
                and (drop is None or self.window_card):
            mx, my = name_rect.right() - 25, name_rect.center().y() - 6
            _draw_day_mark(p, mx, my + 1, QColor(0, 0, 0, 150))
            _draw_day_mark(p, mx, my, QColor("#ffffff"))
        if self.pack is not None and self.photo is not None:
            self._paint_mac(p) if self.mac is not None else self._paint_pack(p)
        if drop is not None:
            self._paint_remove(p, drop)
        if self.selected:
            p.setPen(QPen(edge, 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(1.5, 1.5, W - 3, H - 3), 10, 10)
        if self.check and self.selected:
            # a picked theme in the rotation picker: a check badge in the corner
            p.setPen(QPen(QColor("#ffffff"), 1.5))
            p.setBrush(QColor("#0a84ff" if night else "#007aff"))
            bx, by = W - 23, 5          # top-right corner, clear of the name
            p.drawEllipse(QRectF(bx, by, 18, 18))
            pen = QPen(QColor("#ffffff"), 2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath()
            path.moveTo(bx + 4.5, by + 9.2)
            path.lineTo(bx + 7.4, by + 12.0)
            path.lineTo(bx + 13.2, by + 5.6)
            p.drawPath(path)
        p.end()


class _MoreCard(QWidget):
    """The end of the photo themes' row: opens every one there is (photo_window)."""
    key = "+more"

    def __init__(self, size, scale, paths, title, sub, night, on_click):
        super().__init__()
        self.W, self.H, self.scale = *size, scale
        self.paths, self.title, self.sub, self.night, self.on_click = paths[:3], title, sub, night, on_click
        self.setFixedSize(round(self.W * scale), round(self.H * scale))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.over = False

    def set_selected(self, on):
        pass

    def enterEvent(self, e):
        self.over = True
        self.update()

    def leaveEvent(self, e):
        self.over = False
        self.update()

    def mousePressEvent(self, e):
        self._down = not (touch.phone() and _ThemeStrip.halted)

    def mouseReleaseEvent(self, e):
        if getattr(self, "_down", False) and self.rect().contains(e.position().toPoint()):
            self.on_click()
        self._down = False

    def set_info(self, paths, title, sub):
        self.paths, self.title, self.sub = paths[:3], title, sub
        self.update()

    def paintEvent(self, e):
        # three of the photos side by side, with the name where the other cards have theirs
        W, H = self.W, self.H
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(self.scale, self.scale)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(1.5, 1.5, W - 3, H - 3), 10, 10)
        p.save()
        p.setClipPath(clip)
        p.fillRect(QRectF(0, 0, W, H), QColor("#262629" if self.night else "#ffffff"))
        n = max(1, len(self.paths))
        w = (W - 3 - 2 * (n - 1)) / n
        for i, path in enumerate(self.paths):
            box = QRectF(1.5 + i * (w + 2), 1.5, w, H - 3)
            img = _theme_thumb(path, round(W * self.scale * 2), round(H * self.scale * 2))
            if img is None or img.isNull():
                continue
            k = min(img.width() / box.width(), img.height() / box.height())
            iw, ih = box.width() * k, box.height() * k
            p.drawImage(box, img, QRectF((img.width() - iw) / 2, (img.height() - ih) / 2, iw, ih))
        dim = QLinearGradient(0, H * .35, 0, H)
        dim.setColorAt(0, QColor(0, 0, 0, 0))
        dim.setColorAt(1, QColor(0, 0, 0, 175))
        p.fillRect(QRectF(0, 0, W, H), dim)
        if self.over:
            p.fillRect(QRectF(0, 0, W, H), QColor(255, 255, 255, 22))
        p.restore()
        p.setPen(QPen(QColor("#3a3a3e" if self.night else "#dcdce1"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(1.5, 1.5, W - 3, H - 3), 10, 10)
        for text, size, weight, side in ((self.title, 12, QFont.Weight.DemiBold, Qt.AlignmentFlag.AlignLeft),
                                         (self.sub, 11, QFont.Weight.Normal, Qt.AlignmentFlag.AlignRight)):
            f = p.font()
            f.setPixelSize(size)
            f.setWeight(weight)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255, 255 if size == 12 else 215))
            p.drawText(QRectF(12, H - 24, W - 24, 16), side | Qt.AlignmentFlag.AlignVCenter, text)
        p.end()


class _ThemeStrip(QWidget):
    """One row of theme cards that scrolls sideways (the arrows, a trackpad swipe, or the
    mouse wheel) and loops: the row is laid out three times, and whenever the view nears
    either end it moves back by exactly one copy, which looks the same, so it never ends. A short
    row, which could show the same card twice at once, doesn't loop."""
    COPIES = 3
    LOOP_FROM = 7
    SPACING = 10
    halted = False      # the finger that's down stopped a moving row: it isn't picking a theme

    def __init__(self, make_card, keys, parent=None):
        super().__init__(parent)
        self.keys = list(keys)
        self.n = len(self.keys)
        self.loop = self.n >= self.LOOP_FROM
        copies = self.COPIES if self.loop else 1
        self.cards = [make_card(k) for _ in range(copies) for k in self.keys]
        self.main = self.cards[self.n:2 * self.n] if self.loop else self.cards    # the middle copy
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        inner = QWidget()
        h = QHBoxLayout(inner)
        h.setContentsMargins(2, 2, 2, 2)
        h.setSpacing(self.SPACING)
        for c in self.cards:
            h.addWidget(c)
        h.addStretch(1)
        self.scroll.setWidget(inner)
        self.scroll.setFixedHeight(max(c.height() for c in self.cards) + 4)
        self.left, self.right = QToolButton(), QToolButton()
        for b, text, step in ((self.left, "\u2039", -1), (self.right, "\u203a", 1)):
            b.setObjectName("hmStripArrow")
            b.setText(text)
            b.setAutoRepeat(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedSize(22, self.scroll.height())
            b.clicked.connect(lambda _c=False, st=step: self._page(st))
        row.addWidget(self.left)
        row.addWidget(self.scroll, 1)
        row.addWidget(self.right)
        self._home = None
        self._wrapping = False
        self._closing = None        # (animation, its last step), while a removed card's gap closes
        bar = self.scroll.horizontalScrollBar()
        bar.valueChanged.connect(self._moved)
        bar.rangeChanged.connect(lambda *_a: self._moved(bar.value()))
        self.scroll.viewport().installEventFilter(self)
        if touch.phone():
            from . import settings_phone
            settings_phone.swipe(self.scroll)
            self._was = None
            QScroller.scroller(self.scroll.viewport()).stateChanged.connect(self._state)
        self._moved(bar.value())

    def _state(self, now):
        if now == QScroller.State.Pressed:
            _ThemeStrip.halted = self._was == QScroller.State.Scrolling
        self._was = now

    def _set_width(self):
        """The width of one copy of the row (0 before it's laid out)."""
        if not self.loop:
            return 0
        return self.cards[self.n].x() - self.cards[0].x()

    def _moved(self, v):
        bar = self.scroll.horizontalScrollBar()
        if not self.loop:
            self.left.setEnabled(v > bar.minimum())
            self.right.setEnabled(v < bar.maximum())
            return
        w = self._set_width()
        if w <= 0 or self._wrapping:
            return
        # keep the view inside the middle copy: past half a copy either way, move by a copy
        if v < w * 0.5 or v > w * 1.5:
            self._wrapping = True
            try:
                bar.setValue(v + w if v < w * 0.5 else v - w)
            finally:
                self._wrapping = False

    def _page(self, step):
        bar = self.scroll.horizontalScrollBar()
        card = self.cards[0].width() + self.SPACING
        n = max(1, round(self.scroll.viewport().width() / card) - 1)    # a page, keeping one card in view
        bar.setValue(bar.value() + step * n * card)

    def _follow(self, e):
        """A finger on the row (phones): the scroller gets many copies to glide over, so the row
        never ends here either. False: a short row, which Qt scrolls by itself."""
        bar, w = self.scroll.horizontalScrollBar(), self._set_width()
        if w <= 0 or bar.maximum() < w * 1.5:
            return False
        if e.type() == QEvent.Type.ScrollPrepare:
            e.setViewportSize(QSizeF(self.scroll.viewport().size()))
            e.setContentPosRange(QRectF(0, 0, w * 40, 0))
            e.setContentPos(QPointF(w * 20 + bar.value() % w, 0))
        else:
            half = w // 2 + 1
            bar.setValue(half + (round(e.contentPos().x()) - half) % w)
        e.accept()
        return True

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.Type.ScrollPrepare, QEvent.Type.Scroll) and self._follow(e):
            return True
        if e.type() == QEvent.Type.Wheel:
            d = e.angleDelta()
            if abs(d.y()) > abs(d.x()):          # a mouse wheel scrolls the row sideways
                bar = self.scroll.horizontalScrollBar()
                bar.setValue(bar.value() - d.y())
                return True
        return super().eventFilter(obj, e)

    # ── cards taken out, and the row made again: neither moves what's in view ──
    CLOSE_MS = 240

    def _lay_out(self):
        """Lay the row out now, so its places and the scroll range are right at once."""
        inner = self.scroll.widget()
        lay = inner.layout()
        lay.invalidate()
        inner.resize(max(lay.sizeHint().width(), self.scroll.viewport().width()), inner.height())
        lay.activate()

    def _in_view(self, cards):
        v = self.scroll.horizontalScrollBar().value()
        return [c for c in cards if c.x() + c.width() > v and c.x() < v + self.scroll.viewport().width()]

    def drop(self, key):
        """Take key's card out: it fades and its gap closes, the cards before it staying put."""
        self._settle()
        gone = [c for c in self.cards if c.key == key]
        if not gone:
            return
        bar, lay = self.scroll.horizontalScrollBar(), self.scroll.widget().layout()
        seen, hit = self._in_view([c for c in self.cards if c.key != key]), self._in_view(gone)
        before = [c for c in seen if hit and c.x() < hit[0].x()]
        anchor = before[-1] if before else seen[0] if seen else None
        at = anchor.x() - bar.value() if anchor else 0
        step, gaps = gone[0].width() + self.SPACING, []
        for c in gone:
            i = lay.indexOf(c)
            lay.takeAt(i)
            gap = QSpacerItem(step, 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
            lay.insertSpacerItem(i, gap)
            gaps.append(gap)
            c.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            c.lower()
            if c in hit:
                fade = QGraphicsOpacityEffect(c)
                c.setGraphicsEffect(fade)
            else:
                c.hide()
        self.cards = [c for c in self.cards if c.key != key]
        self.keys = [k for k in self.keys if k != key]
        self.n = len(self.keys)
        self.main = self.cards[self.n:2 * self.n] if self.loop else self.cards

        def close(t):
            self._wrapping = True       # not to the next copy until it's done
            try:
                for gap in gaps:
                    gap.changeSize(round(step * (1 - t)), 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
                self._lay_out()
                if anchor:
                    bar.setValue(anchor.x() - at)
                for c, gap in zip(gone, gaps):
                    if c in hit:
                        c.move(gap.geometry().x(), c.y())
                        c.graphicsEffect().setOpacity(max(0.0, 1 - 2 * t))
            finally:
                self._wrapping = False

        try:
            still = lowpower.motion(get_config()) == "off"
        except Exception:
            still = False

        def end():
            self._closing = None
            close(1.0)
            for gap in gaps:
                lay.removeItem(gap)
            for c in gone:
                c.hide()
                c.deleteLater()
            self._lay_out()
            if self.loop and self._set_width() < self.scroll.viewport().width():
                self._unloop(still)
            self._moved(bar.value())
        if still or not self.isVisible():
            return end()
        a = QVariantAnimation(self)
        a.setDuration(self.CLOSE_MS)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.Type.InOutCubic)
        a.valueChanged.connect(lambda t: close(float(t)))
        a.finished.connect(end)
        a.finished.connect(a.deleteLater)
        self._closing = (a, end)
        a.start()

    def _settle(self):
        """Finish closing a gap now."""
        if self._closing:
            a, end = self._closing
            a.blockSignals(True)
            a.stop()
            a.deleteLater()
            end()

    def _unloop(self, still=True):
        """Too short to loop now: one copy stays, the one in view. The cards may change places,
        so the row as it was fades out over it."""
        spots, view = self.where(), self.scroll.viewport()
        if not still and self.isVisible():
            was = QLabel(view)
            was.setPixmap(view.grab())
            was.setGeometry(view.rect())
            was.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            fade = QGraphicsOpacityEffect(was)
            was.setGraphicsEffect(fade)
            a = QVariantAnimation(was)
            a.setDuration(self.CLOSE_MS)
            a.setStartValue(1.0)
            a.setEndValue(0.0)
            a.valueChanged.connect(lambda v: fade.setOpacity(float(v)))
            a.finished.connect(was.deleteLater)
            was.show()
            a.start()
        copies = [self.cards[i:i + self.n] for i in range(0, len(self.cards), self.n)]
        keep = max(copies, key=lambda cs: len(self._in_view(cs)))
        lay = self.scroll.widget().layout()
        for c in self.cards:
            if c not in keep:
                lay.removeWidget(c)
                c.hide()
                c.deleteLater()
        self.loop, self.cards, self.main = False, keep, keep
        self._lay_out()
        self.put(spots)

    def where(self):
        """What's in view: [(key, how far into the view)], the nearest to the middle first."""
        v, mid = self.scroll.horizontalScrollBar().value(), self.scroll.viewport().width() / 2
        return sorted(((c.key, c.x() - v) for c in self._in_view(self.cards)),
                      key=lambda s: abs(s[1] + self.cards[0].width() / 2 - mid))

    def put(self, spots):
        """Scroll to where() of the row this one replaces."""
        for key, x in spots:
            card = next((c for c in self.main if c.key == key), None)
            if card is not None:
                self.scroll.horizontalScrollBar().setValue(card.x() - x)
                return

    def show_key(self, key):
        """Center the card for key (its middle copy), once the row is laid out."""
        self._home = key
        QTimer.singleShot(0, self._center_home)

    def _center_home(self):
        card = next((c for c in self.main if c.key == self._home), None)
        if card is None:
            return
        bar = self.scroll.horizontalScrollBar()
        target = card.x() - (self.scroll.viewport().width() - card.width()) // 2
        bar.setValue(max(bar.minimum(), min(bar.maximum(), target)))


class _Segmented(QWidget):
    """A row of joined buttons, one chosen (Settings' segmented control). picked(value) fires
    on every click, the chosen one included (Chosen opens the theme picker each time)."""
    picked = pyqtSignal(str)
    HEIGHT = 24

    def __init__(self, items, current, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.buttons = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        for n, (label, value) in enumerate(items):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setProperty("hmSeg", "first" if n == 0 else ("last" if n == len(items) - 1 else "mid"))
            b.setFixedHeight(self.HEIGHT)
            b.setChecked(value == current)
            b.clicked.connect(lambda _c=False, v=value: self.picked.emit(v))
            group.addButton(b)
            row.addWidget(b)
            self.buttons[value] = b

    def value(self):
        return next((v for v, b in self.buttons.items() if b.isChecked()), None)

    def set_value(self, value):
        if value in self.buttons:
            self.buttons[value].setChecked(True)

    def set_label(self, value, text):
        if value in self.buttons:
            self.buttons[value].setText(text)


class _RotationPicker(QDialog):
    """The themes to rotate through: the gallery's cards, each click adds or removes one."""

    def __init__(self, parent, chosen, night):
        super().__init__(parent)
        self.setWindowTitle(tx("Themes to rotate"))
        self.setObjectName("hmSettings")
        self.setStyleSheet(_settings_css(night))
        self.chosen = [k for k in themes.THEMES if k in set(chosen) and theme_rotation._here(k)]
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(10)
        title = QLabel(tx("Themes to rotate"))
        title.setObjectName("hmPageTitle")
        v.addWidget(title)
        sub = QLabel(tx("Click a theme to add or remove it."))
        sub.setObjectName("hmPageSub")
        v.addWidget(sub)
        inner = QWidget()
        inner.setObjectName("hmPageBody")
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 6, 0)
        iv.setSpacing(12)
        self.cards = []
        groups = ((tx("Photo themes"), [k for k, t in themes.THEMES.items() if t.get("photo") and theme_rotation._here(k)]),
                  (tx("Color themes"), [k for k, t in themes.THEMES.items() if not t.get("photo")]))
        for title_text, keys in groups:
            box = QFrame()
            box.setObjectName("hmCard")
            bv = QVBoxLayout(box)
            bv.setContentsMargins(14, 12, 14, 14)
            bv.setSpacing(8)
            head = QHBoxLayout()
            head.addWidget(QLabel(f"<b>{title_text}</b>"))
            head.addStretch(1)
            for label, on in ((tx("All|themes"), True), (tx("None|themes"), False)):
                link = QToolButton()
                link.setObjectName("hmFold")
                link.setText(label)
                link.setCursor(Qt.CursorShape.PointingHandCursor)
                link.clicked.connect(lambda _c=False, ks=keys, on=on: self._set_many(ks, on))
                head.addWidget(link)
            bv.addLayout(head)
            grid = QGridLayout()
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(10)
            photos = title_text == tx("Photo themes")
            cols = 3 if photos else 4
            for n, key in enumerate(keys):
                t = themes.THEMES[key]
                card = _ThemeCard(key, t["name"], themes.colors(key, night), night, self._toggle,
                                  background.card_file(t["photo"]) if t.get("photo") else None,
                                  size=(210, 120) if photos else None, photo_first=photos,
                                  credit=(background.credit(t["photo"]) or (None,))[0] if t.get("photo") else None,
                                  scenes=background.scenes(t["photo"]) if t.get("photo") else None)
                card.check = True
                card.set_selected(key in self.chosen)
                grid.addWidget(card, n // cols, n % cols)
                self.cards.append(card)
            grid.setColumnStretch(cols, 1)
            bv.addLayout(grid)
            iv.addWidget(box)
        iv.addStretch(1)
        scroll = QScrollArea()
        scroll.setObjectName("hmPage")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inner)
        v.addWidget(scroll, 1)
        self.note = QLabel()
        self.note.setObjectName("hmPageSub")
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.ok = bb.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText(tx("Done"))
        foot = QHBoxLayout()
        foot.addWidget(self.note)
        foot.addStretch(1)
        foot.addWidget(bb)
        v.addLayout(foot)
        self.resize(3 * (210 + 10) + 96, 680)
        self._update()

    def _set_many(self, keys, on):
        keep = set(self.chosen)
        keep = keep | set(keys) if on else keep - set(keys)
        self.chosen = [k for k in themes.THEMES if k in keep]
        for card in self.cards:
            card.set_selected(card.key in self.chosen)
        self._update()

    def _toggle(self, key):
        if key in self.chosen:
            self.chosen.remove(key)
        else:
            self.chosen.append(key)
        self.chosen = [k for k in themes.THEMES if k in set(self.chosen)]
        for card in self.cards:
            card.set_selected(card.key in self.chosen)
        self._update()

    def _update(self):
        n = len(self.chosen)
        self.ok.setEnabled(n >= 2)
        self.note.setText(tx("{n} chosen", n=n) if n >= 2 else tx("Pick at least 2."))

def _glow_inverted(cfg) -> bool:
    """Invert glow; someone who had picked the old "Shade inverted" mode gets it on."""
    if "glow_inverted" in cfg:
        return bool(cfg.get("glow_inverted"))
    return cfg.get("color_gradient_mode") == "shade_inverted"


class _BrowserPreview(QFrame):
    """Sample rows painted by the browser's own row painter (ModernBrowserDelegate), so the
    preview is exactly what the card browser shows: cloze colors, state tints and symbols,
    flags, the selection, row spacing and the tags column."""
    ROWS = [  # sort field, card column, tags, card state
        ("The {{c1::mitral valve}} closes at {{c2::S1}}", tx("Due today"), "#AK_Step1::Cardio::Valves", {}),
        ("{{c1::Staph aureus}} is the top cause of {{c2::acute endocarditis}}", tx("New"), "#AK_Step1::Micro::Bacteria", {}),
        ("Loop diuretics act on the {{c1::thick ascending limb}}", tx("Suspended"), "#AK_Step1::Renal::Diuretics", {"suspended": True}),
        ("{{c1::Ketamine}} is an {{c2::NMDA}} antagonist", tx("Buried"), "#AK_Step1::Pharm::Anesthesia", {"buried": True}),
        ("Kawasaki disease risks {{c1::coronary aneurysms}}", tx("Marked"), "#AK_Step1::Peds::Vasculitis", {"marked": True}),
        ("Most common site of a {{c1::berry aneurysm}}", tx("Red flag"), "#AK_Step1::Neuro::Vascular", {"flag": 1}),
        ("{{c1::B12}} deficiency: {{c2::subacute combined degeneration}}", tx("Blue flag"), "#AK_Step1::Heme::Anemia", {"flag": 4}),
        ("{{c1::Digoxin}} inhibits the {{c2::Na/K ATPase}}", tx("Selected"), "#AK_Step1::Cardio::Pharm", {}),
    ]
    DOTS = [["#e74c3c"], ["#2ecc71", "#3498db"], [], ["#9b59b6"], ["#e74c3c", "#f1c40f", "#3498db", "#2ecc71"],
            [], ["#1abc9c"], ["#e74c3c", "#e67e22"]]      # sample tag colors per row, for the dots
    HEIGHTS = {"comfortable": 38, "compact": 30, "tight": 24}
    HEADER_PAD = {"comfortable": "10px 12px", "compact": "8px 10px", "tight": "6px 8px"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("hmBrowserPreview")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self.table = None
        self.delegate = None
        self._pending = None
        self._col_widths = (108, 170)

    def set_column_widths(self, c1, c2):
        self._col_widths = (c1, c2)
        if self.table is not None:
            self.table.setColumnWidth(1, c1)
            self.table.setColumnWidth(2, c2)

    def _ensure_table(self):
        if self.table is not None:
            return
        self.table = QTableWidget(len(self.ROWS), 3)
        self.table.setHorizontalHeaderLabels([tx("Sort Field"), tx("Card"), tx("Tags")])
        for r, (field, card, tags, _state) in enumerate(self.ROWS):
            for c, text in enumerate((field, card, tags)):
                self.table.setItem(r, c, QTableWidgetItem(text))
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.selectRow(len(self.ROWS) - 1)
        # a picture, not a control: clicks don't change the selection
        self.table.viewport().setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.table.horizontalHeader().setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, self._col_widths[0])
        self.table.setColumnWidth(2, self._col_widths[1])
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._lay.addWidget(self.table)

    def showEvent(self, e):
        super().showEvent(e)
        if self.table is None:
            self._ensure_table()
            if self._pending is not None:
                self.apply(*self._pending)

    def apply(self, colors, spacing, icons, tags, dots=False):
        self._pending = (colors, spacing, icons, tags, dots)
        if self.table is None:
            h = self.HEIGHTS.get(spacing, 38)
            self.setFixedHeight(36 + h * len(self.ROWS))
            return
        rows = self.ROWS
        for r, cols in enumerate(self.DOTS):
            self.table.item(r, 0).setData(tag_colors.ROLE, list(cols) if dots else None)

        class Delegate(ModernBrowserDelegate):
            def _get_card_id_from_index(self, index):
                return index.row()

            def _get_card_state(self, row):
                state = {"suspended": False, "buried": False, "marked": False, "flag": 0}
                state.update(rows[row][3] if row is not None and row < len(rows) else {})
                return state

            def _column_key(self, index):
                return "noteTags" if index.column() == 2 else None

        d = Delegate(self.table, colors.get("selection", "#8e44ad"))
        d.color_theme = colors
        d.show_state_icons = icons
        d.tag_display = tags
        self.delegate = d               # keep a reference: the table doesn't own it
        self.table.setItemDelegate(d)
        h = self.HEIGHTS.get(spacing, 38)
        self.table.verticalHeader().setDefaultSectionSize(h)
        self.table.setStyleSheet(f"""
            QTableWidget {{ font-family: -apple-system, "Segoe UI", Roboto, sans-serif; font-size: 13px;
                background-color: {colors['bg_primary']}; color: {colors['text_normal']};
                border: 1px solid {colors.get('bg_secondary', colors['bg_primary'])}; border-radius: 8px; }}
            QHeaderView {{ background-color: {colors['bg_primary']}; border: none; border-top-left-radius: 8px; border-top-right-radius: 8px; }}
            QHeaderView::section {{ background-color: {colors['bg_primary']}; border: none;
                border-bottom: 2px solid {colors['selection']}; padding: {self.HEADER_PAD.get(spacing, '10px 12px')};
                font-weight: 600; font-size: 11px; color: {colors['text_normal']}; }}
        """)
        header_h = self.table.horizontalHeader().sizeHint().height()
        self.table.setFixedHeight(header_h + h * len(rows) + 4)
        self.setFixedHeight(self.table.height())      # so the page makes room when the spacing changes
        self.table.viewport().update()


class _HtmlPreview(QFrame):
    """A small web view showing make_html(). It's created the first time its page is
    shown (so opening Settings stays quick) and redrawn shortly after a setting changes."""

    def __init__(self, height, make_html, parent=None, base_dir=None, zoom=1.0):
        super().__init__(parent)
        self.setObjectName("hmPreview")
        self.make_html = make_html
        self.zoom = zoom
        self.base_dir = base_dir        # a folder the page's relative links (images) resolve against
        self.view = None
        self.setFixedHeight(height)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(1, 1, 1, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._draw)

    def showEvent(self, e):
        super().showEvent(e)
        if self.view is None:
            try:
                self.view = QWebEngineView(self)
                self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
                self.view.setZoomFactor(self.zoom)
                self._lay.addWidget(self.view)
            except Exception:
                self.view = None
                return
            self._draw()

    def refresh(self, *_args):
        if self.view is not None:
            self._timer.start()

    def _draw(self):
        if self.view is not None:
            try:
                base = self.base_dir() if callable(self.base_dir) else self.base_dir
                if base:
                    self.view.setHtml(self.make_html(), QUrl.fromLocalFile(os.path.join(base, "")))
                else:
                    self.view.setHtml(self.make_html())
            except Exception:
                traceback.print_exc()

    def run_js(self, js):
        if self.view is not None:
            self.view.page().runJavaScript(js)


class _WheelGuard(QObject):
    """Sends a wheel event over an unfocused control to the page's scroll area."""

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.Wheel or obj.hasFocus():
            return False
        area = obj.parent()
        while area is not None and not isinstance(area, QAbstractScrollArea):
            area = area.parent()
        if area is not None:
            QApplication.sendEvent(area.verticalScrollBar(), event)
        return True


SETTINGS_COMPACT_BELOW = 800      # screens narrower than this (px) get the compact Settings layout


def _settings_compact(widget) -> bool:
    """True on a screen too narrow for Settings' sidebar layout (its minimum is 780 px wide)."""
    try:
        scr = widget.screen() or QApplication.primaryScreen()
        return scr is not None and scr.availableGeometry().width() < SETTINGS_COMPACT_BELOW
    except Exception:
        return False


def _settings_phone_width(widget) -> int:
    scr = widget.screen() or QApplication.primaryScreen()
    return scr.availableGeometry().width()


_SYNC_PEER_RE = re.compile(r"_elemental_[0-9a-f]{10}\.json")


def _count_sync_peers(media_dir: str, own_file: str) -> int:
    """Count valid v==1 peer device_sync files in media_dir without touching mw or shared globals."""
    if not media_dir:
        return 0
    files = None
    if sys.platform == "win32":
        try:
            import ctypes
            import ctypes.wintypes as wt

            class _FindData(ctypes.Structure):
                _fields_ = [
                    ("dwFileAttributes", wt.DWORD), ("ftCreationTime", wt.FILETIME),
                    ("ftLastAccessTime", wt.FILETIME), ("ftLastWriteTime", wt.FILETIME),
                    ("nFileSizeHigh", wt.DWORD), ("nFileSizeLow", wt.DWORD),
                    ("dwReserved0", wt.DWORD), ("dwReserved1", wt.DWORD),
                    ("cFileName", wt.WCHAR * 260), ("cAlternateFileName", wt.WCHAR * 14),
                ]

            pattern = os.path.join(media_dir, "_elemental_*.json")
            if len(pattern) < 248:
                k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                k32.FindFirstFileW.argtypes = [wt.LPCWSTR, ctypes.POINTER(_FindData)]
                k32.FindFirstFileW.restype = wt.HANDLE
                k32.FindNextFileW.argtypes = [wt.HANDLE, ctypes.POINTER(_FindData)]
                k32.FindNextFileW.restype = wt.BOOL
                k32.FindClose.argtypes = [wt.HANDLE]
                k32.FindClose.restype = wt.BOOL
                invalid = wt.HANDLE(-1).value
                data = _FindData()
                h = k32.FindFirstFileW(pattern, ctypes.byref(data))
                if h and h == invalid:
                    if ctypes.get_last_error() in (2, 3, 18):
                        files = []
                elif h:
                    found = []
                    try:
                        while True:
                            name = data.cFileName
                            if _SYNC_PEER_RE.fullmatch(name):
                                found.append(os.path.join(media_dir, name))
                            if not k32.FindNextFileW(h, ctypes.byref(data)):
                                if ctypes.get_last_error() == 18:
                                    files = found
                                break
                    finally:
                        k32.FindClose(h)
        except Exception:
            files = None
    if files is None:
        try:
            with os.scandir(media_dir) as it:
                files = [e.path for e in it if e.name.startswith("_elemental_") and _SYNC_PEER_RE.fullmatch(e.name)]
        except OSError:
            return 0
    n = 0
    for f in files:
        if f == own_file:
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                if json.load(fh).get("v") == 1:
                    n += 1
        except Exception:
            pass
    return n


class HeatmapSettingsDialog(QDialog):
    _last_page = 0          # reopen on the page you were last on (this session)
    _phone_width = 0        # how wide a page can be, in the compact layout

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("hmSettings")
        self.setWindowTitle(tx("Elemental Settings"))
        self.setMinimumSize(780, 520)
        self.resize(930, 660)
        self.cfg = get_config()
        self.setWindowIcon(brand.icon(self.cfg.get("base_color", "#8e44ad"), _is_dark_mode()))
        self.color_btns = {}
        self.color_inputs = {}
        self._all_decks = None
        self.setup_ui()

    def _decks_list(self):
        """Fetch the collection's decks once per dialog open as [(id, name, is_filtered), ...]."""
        if self._all_decks is not None:
            return self._all_decks
        out = []
        if mw.col:
            decks = mw.col.decks
            if hasattr(decks, "all"):
                try:
                    for d in decks.all():
                        out.append((d["id"], d["name"], bool(d.get("dyn"))))
                    self._all_decks = out
                    return out
                except Exception:
                    out = []
            try:
                for d in decks.all_names_and_ids():
                    did = d.id if hasattr(d, "id") else d["id"]
                    name = d.name if hasattr(d, "name") else d["name"]
                    try:
                        filt = bool(decks.is_filtered(did))
                    except Exception:
                        filt = False
                    out.append((did, name, filt))
            except Exception:
                out = []
        self._all_decks = out
        return out

    def setup_ui(self):
        night = _is_dark_mode()

        # The sections are built as before (same controls, same saving) and then
        # arranged into the sidebar's pages.
        general = self.create_general_tab()
        appearance = self.create_appearance_tab()
        graphs = self.create_graphs_tab()
        time_tab = self.create_time_tab()
        pill_tab = self.create_review_pill_tab()
        day_tab = self.create_day_tab()
        bg_tab = self.create_background_tab()
        reminders_tab = self.create_reminders_tab()
        browser_tab = self.create_browser_tab()

        def groups(tab):
            inner = tab.widget() if isinstance(tab, QScrollArea) else tab
            return _ByTitle({(g.property("hmEn") or g.title()).lower(): g for g in inner.findChildren(QGroupBox, options=Qt.FindChildOption.FindDirectChildrenOnly)})

        def unwrap(tab):
            """A whole tab, as one card. Its stretch at the end goes (the page has its own),
            and a tab that is just one group is that group's card, not a card holding a box."""
            inner = tab.takeWidget() if isinstance(tab, QScrollArea) else tab
            lay = inner.layout()
            if lay is not None:
                while lay.count() and lay.itemAt(lay.count() - 1).spacerItem() is not None:
                    lay.takeAt(lay.count() - 1)
                items = [lay.itemAt(i) for i in range(lay.count())]
                if len(items) == 1 and isinstance(items[0].widget(), QGroupBox):
                    return items[0].widget()
            inner.setAutoFillBackground(False)
            inner.setObjectName("hmCardBody")       # transparent on the card (only this panel, not its controls)
            card = QFrame()
            card.setObjectName("hmCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 6, 8, 6)
            cl.addWidget(inner)
            return card

        def cards(tab):
            """A tab built as cards (its top-level widgets), each a card on the page."""
            inner = tab.takeWidget() if isinstance(tab, QScrollArea) else tab
            lay = inner.layout()
            return [lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget() is not None]

        def titled(tab, title):
            """A whole tab as one titled group, like the others on a page."""
            inner = tab.takeWidget() if isinstance(tab, QScrollArea) else tab
            inner.setAutoFillBackground(False)
            inner.setObjectName("hmCardBody")
            box = QGroupBox(title)
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.addWidget(inner)
            return box

        from . import settings_layout as SL
        pal = _settings_palette(night)
        G, A, S, B = groups(general), groups(appearance), groups(graphs), groups(browser_tab)
        T, P, D = groups(time_tab), groups(pill_tab), groups(day_tab)
        # the old tabs keep anything not moved alive (and so safe to save) while the window is open
        self._old_tabs = [general, appearance, graphs, time_tab, pill_tab, day_tab, bg_tab, reminders_tab, browser_tab]

        def top(tab):
            inner = tab.widget() if isinstance(tab, QScrollArea) else tab
            lay = inner.layout()
            return [lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget() is not None]

        def previews(tab):
            return [w for w in top(tab) if w.objectName() == "hmCard"]

        def relabel(part, text):
            lay = part if isinstance(part, QLayout) else None
            first = lay.itemAt(0).widget() if lay is not None and lay.count() else None
            if isinstance(first, QLabel):
                first.setText(text)
            return part

        def retitle(g, title):
            g.setTitle(title)
            return g

        # short dropdowns become segmented controls (the dropdown stays, hidden, and holds the value)
        for combo, labels in ((self.cell_shape_combo, None), (self.animations_combo, None), (self.home_layout_combo, None),
                              (self.avg_combo, [tx("Week"), tx("Month"), tx("Year"), tx("All"), tx("Since…")]),
                              (self.time_show_as, [tx("Finish time"), tx("Time left")]),
                              (self.rp_style, [tx("Graph"), tx("Numbers"), tx("On hover")]), (self.rp_window, None),
                              (self.rp_ring, [tx("Outline"), tx("Fade"), tx("Off")]), (self.rp_corner, None),
                              (self.browser_spacing_combo, None), (self.fsrs_band_combo, [tx("±1 SD"), tx("±2 SD")]),
                              (self.week_start_combo, None), (self.fc_mode_combo, None)):
            try:
                SL.segify(combo, labels)
            except Exception:
                traceback.print_exc()

        # General: what's on, and motion
        def go(title):
            for it, *_r in self._pages:
                if it.text() == title:
                    self.nav.setCurrentItem(it)
                    return
        features = SL.card(tx("Features"))
        fv = features.layout()
        fv.setContentsMargins(0, 0, 0, 0)
        fv.setSpacing(0)
        for n, (ic, name, desc, sw, page) in enumerate((
                ("heatmap", tx("Heatmap"), tx("On the home screen and deck overview"), None, tx("Heatmap")),
                ("decklist", tx("Deck list"), tx("Modern deck list with rings and counts"), self.chk_modern, tx("Deck list")),
                ("reminders", tx("Reminders"), tx("A pill under your decks"), None, tx("Deck list")),
                ("live", tx("Live stats"), tx("Retention and time while you review"), self.chk_rp_enabled, tx("Live stats")),
                ("time", tx("Time left"), tx("How long today's cards will take"), self.chk_time_enabled, tx("Time & focus")),
                ("pomodoro", tx("Pomodoro"), tx("Focus blocks and breaks"), self.chk_rp_pomo, tx("Pomodoro")),
                ("photo", tx("Background photo"), tx("Behind the home and review screens"), self.chk_bg_enabled, tx("Theme")),
                ("ebrowser", tx("Elemental Browser"), tx("A faster card browser with AI search"), self.chk_beta_browser,
                 tx("Elemental Browser")))):
            row = SL.FeatureRow(ic, name, desc, sw, lambda p=page: go(p), pal)
            row.setProperty("hmFirst", n == 0)
            fv.addWidget(row)
        features.setProperty("hmRowsDone", True)
        motion = SL.card(tx("Motion"), [SL.take(self.animations_combo), SL.take(self.chk_low_power)])
        touch_card = []
        if touch.phone():       # only there: a computer has no such setting
            self.chk_touch_taps = QCheckBox(tx("Tap to review"))
            self.chk_touch_taps.setChecked(bool(self.cfg.get("touch_taps", True)))
            taps_note = QLabel(tx("Tap the card to show the answer. On the answer, the left side is Again and the right side is Good."))
            self.chk_touch_swipe = QCheckBox(tx("Swipe right for decks"))
            self.chk_touch_swipe.setChecked(bool(self.cfg.get("touch_swipe", True)))
            self.chk_touch_sync = QCheckBox(tx("Pull down to sync"))
            self.chk_touch_sync.setChecked(bool(self.cfg.get("touch_sync", True)))
            self.chk_touch_color = QCheckBox(tx("Dot for your last rating"), self)
            self.chk_touch_color.setVisible(touch.phone_review.ios())
            self.chk_touch_color.setChecked(bool(self.cfg.get("touch_color", True)))
            self.chk_touch_pics = QCheckBox(tx("Tap the middle of a picture to enlarge it"))
            self.chk_touch_pics.setChecked(bool(self.cfg.get("touch_pics", True)))
            self.chk_touch_full = QCheckBox(tx("Open in full screen"), self)
            self.chk_touch_full.setVisible(touch.can_fill())
            self.chk_touch_full.setChecked(bool(self.cfg.get("touch_full", True)))
            touch_card.append(SL.card(tx("Touch"), [*([self.chk_touch_full] if touch.can_fill() else []), self.chk_touch_taps, taps_note, self.chk_touch_swipe, self.chk_touch_sync, *([self.chk_touch_color] if touch.phone_review.ios() else []), self.chk_touch_pics]))

        # Theme (the photo card keeps its own layout: a preview beside its choices)
        glass = SL.card(tx("Glass"), [SL.take(self.chk_glass), SL.take(self.opacity_slider), SL.take(self.blur_slider)])
        photo = titled(bg_tab, tx("Background photo"))
        photo.setProperty("hmRowsDone", True)
        photo.layout().setContentsMargins(14, 10, 14, 10)

        # Decks & counting: every "which decks" choice in one place
        def picker(names, selected, only):
            pk = SL.DeckPicker(names, selected, only, self)
            pk.set_arrow(SL.icon_path("down", pal["sub"], 2.2))
            return pk
        self.heatmap_deck_picker = picker(self._heatmap_deck_names, self._heatmap_deck_selected, self.chk_deck_filter)
        self.retention_deck_picker = picker(self._heatmap_deck_names, self._retention_deck_selected, self.chk_retention_scope)
        deck_rows = QVBoxLayout()
        for label, w in ((tx("Heatmap"), self.heatmap_deck_picker),
                         (tx("Retention"), self.retention_deck_picker)):
            r = QHBoxLayout()
            r.addWidget(QLabel(label))
            r.addWidget(w)
            deck_rows.addLayout(r)
        decks = SL.card(tx("Decks"), [deck_rows, relabel(SL.take(self.fsrs_deck_combo), tx("Forecast")),
                                  relabel(SL.take(self.journal_deck_combo), tx("Journal view"))])

        # Heatmap
        views = retitle(A["Custom Heatmap Modes"], tx("Views"))
        views.layout().insertLayout(0, relabel(SL.take(self.mode_combo), tx("Opens on")))
        self.chk_show_overview.setText(tx("Show the heatmap"))
        self.chk_overview_filter.setText(tx("Only that deck's reviews"))
        look = SL.card(tx("Look"), [SL.take(self.cell_shape_combo), SL.take(self.heatmap_width_slider),
                                SL.take(self.weeks_ahead_spin), SL.take(self.week_start_combo), SL.take(self.avg_combo), SL.take(self.chk_sep_months),
                                SL.take(self.chk_forecast_shading), SL.take(self.chk_glow_invert),
                                SL.take(self.glow_slider)])
        def steps_group(pills, note):
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(24, 0, 0, 4)
            r = QHBoxLayout()
            r.addWidget(QLabel(tx("Notify at")))
            r.addWidget(pills)
            v.addLayout(r)
            n = QLabel(note)
            n.setObjectName("hmPageSub")
            v.addWidget(n)
            return box
        notify_lead = QLabel(tx("Small notifications at the top of the review screen. Each one waits for "
                             "the next question, so it never covers an answer."))
        notify_lead.setObjectName("hmPageSub")
        notify_lead.setWordWrap(True)
        self.notify_lead = notify_lead
        count_box = steps_group(self.milestone_pills, tx("Then every 1,000 cards."))
        prog_box = steps_group(self.progress_pills, tx("Share of today's cards in the deck you're studying."))
        notify = SL.card(tx("Milestones"), [notify_lead, SL.take(self.chk_card_milestones), count_box,
                                                  SL.take(self.chk_deck_progress), prog_box, self.chk_best_notify])
        for chk, box in ((self.chk_card_milestones, count_box), (self.chk_deck_progress, prog_box)):
            box.setEnabled(chk.isChecked())
            chk.toggled.connect(box.setEnabled)
        marks = SL.card(tx("Marks"), [SL.take(self.chk_streak_marks), self.chk_best_mark])
        wrap_note = QLabel(tx("When you stop reviewing, the deck screen shows how the session went."))
        wrap_note.setObjectName("hmPageSub")
        wrap_note.setWordWrap(True)
        after = SL.card(tx("After a session"), [self.chk_session_wrap, wrap_note])
        overview = SL.card(tx("Deck overview"), [SL.take(self.chk_show_overview), SL.take(self.chk_overview_filter)])

        # Deck list (Anki's "Studied N cards" line is the deck list's), and the reminders under it
        deck_list = retitle(A["Deck Browser"], tx("Deck list"))
        deck_list.layout().addWidget(SL.take(self.chk_replace))
        reminders = SL.card(tx("Reminders"), [reminders_tab])
        lay_row = QHBoxLayout()
        lay_row.addWidget(QLabel(tx("Home layout")))
        lay_row.addStretch(1)
        lay_row.addWidget(getattr(self.home_layout_combo, "_hm_seg", None) or self.home_layout_combo)
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel(tx("Your name")))
        name_row.addStretch(1)
        name_row.addWidget(self.greet_name)
        home_layout = SL.card(tx("Aether"), [self.chk_home_greet, name_row, self.chk_greet_line])
        # General: the home screen's look, and its tour
        self.aether_tour_btn = QPushButton(tx("Show me around"))
        look_note = QLabel(tx("Aether is the new layout. Classic is the original."))
        look_note.setObjectName("hmPageSub")
        look_note.setWordWrap(True)
        tour_row = QHBoxLayout()
        tour_row.addWidget(look_note, 1)
        tour_row.addWidget(self.aether_tour_btn)
        appearance = SL.card(tx("Appearance"), [lay_row, tour_row])
        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel(tx("Elemental's language")))
        lang_row.addStretch(1)
        lang_row.addWidget(self.language_combo)
        lang_note = QLabel(tx("Changes when you restart Anki."))
        lang_note.setObjectName("hmPageSub")
        lang_note.setWordWrap(True)
        language = SL.card(tx("Language"), [lang_row, lang_note])
        # one switch for each kind of thing (device_sync.py), for the Anki profile that's open
        self.chk_sync_records = QCheckBox(tx("Exams, journal, tag colors and saved searches"))
        self.chk_sync_settings = QCheckBox(tx("Settings"))
        self.chk_sync_theme = QCheckBox(tx("Theme and photo"))
        self._sync_was = tuple(k in device_sync._on(self.cfg) for k in ("records", "settings", "theme"))
        for chk, on in zip((self.chk_sync_records, self.chk_sync_settings, self.chk_sync_theme), self._sync_was):
            chk.setChecked(on)
        sync_own = QLabel(tx("Sizes, touch and the position of Live Stats stay different on each device."))
        sync_note = QLabel()

        self._sync_gen = 0
        self._sync_status_cache = None

        def _apply_sync_note(now, what, n):
            if what == "on" and now != self._sync_was and any(a and not b for a, b in zip(now, self._sync_was)):
                what = "waiting"
            if what == "media":         # the name of Anki's own switch, in Anki's language
                sync_note.setText(tx("Turn on \u201c{name}\u201d in Anki's preferences first.",
                                     name=anki_tr.preferences_synchronize_audio_and_images_too()))
                return
            sync_note.setText({
                "off": tx("Uses AnkiWeb, like your cards. Each device needs this turned on."),
                "account": tx("Needs an AnkiWeb account. Sync Anki once first."),
                "waiting": tx("Starts with your next sync. Each device needs this turned on."),
                "on": txn(n, "{n} other device has this on.", "{n} other devices have this on.") if n
                      else tx("On. No other device has this on yet."),
            }[what])

        def sync_says(*_a):
            now = tuple(c.isChecked() for c in (self.chk_sync_records, self.chk_sync_settings, self.chk_sync_theme))
            self._sync_gen += 1
            gen = self._sync_gen
            if not any(now):
                _apply_sync_note(now, "off", 0)
                return
            if self._sync_status_cache is not None:
                _apply_sync_note(now, *self._sync_status_cache)
                return
            # Perform all fast Anki / device_sync state checks on the main thread before scanning disk.
            try:
                if not mw.pm.sync_auth():
                    self._sync_status_cache = ("account", 0)
                    _apply_sync_note(now, "account", 0)
                    return
                if not mw.pm.media_syncing_enabled():
                    self._sync_status_cache = ("media", 0)
                    _apply_sync_note(now, "media", 0)
                    return
                on_saved = device_sync._on(self.cfg)
                st = device_sync._load()
                if not on_saved or on_saved - set(st["joined"]):
                    self._sync_status_cache = ("waiting", 0)
                    _apply_sync_note(now, "waiting", 0)
                    return
                if now != self._sync_was and any(a and not b for a, b in zip(now, self._sync_was)):
                    _apply_sync_note(now, "waiting", 0)
                    return
                media_dir = mw.col.media.dir() if mw.col is not None else ""
                own_file = device_sync._file(st) if media_dir else ""
            except Exception:
                _apply_sync_note(now, "on", 0)
                return

            # Scan collection.media/ off the UI thread using only immutable paths (zero mw/global races).
            sync_note.setText("")

            def _bg():
                try:
                    return ("on", _count_sync_peers(media_dir, own_file))
                except Exception:
                    return ("on", 0)

            def _done(fut):
                try:
                    res = fut.result()
                except Exception:
                    res = ("on", 0)
                if gen != self._sync_gen:
                    return
                self._sync_status_cache = res
                try:
                    _apply_sync_note(now, *res)
                except RuntimeError:
                    pass

            try:
                try:
                    mw.taskman.run_in_background(_bg, _done, uses_collection=False)
                except TypeError:       # Anki before 2.1.45
                    mw.taskman.run_in_background(_bg, _done)
            except Exception:
                res = _bg()
                self._sync_status_cache = res
                _apply_sync_note(now, *res)
        for lab in (sync_own, sync_note):
            lab.setObjectName("hmPageSub")
            lab.setWordWrap(True)
        for chk in (self.chk_sync_records, self.chk_sync_settings, self.chk_sync_theme):
            chk.toggled.connect(sync_says)
        sync_says()
        sync_note.setProperty("hmOwnRow", True)     # it's about all three
        share = SL.card(tx("Same on all your devices"), [self.chk_sync_records, self.chk_sync_settings, sync_own, self.chk_sync_theme, sync_note])

        def show_around():
            # saves like Save does, on Aether, and opens the deck list with the tour
            global _aether_tour_next
            _aether_tour_next = True
            self.home_layout_combo.setCurrentIndex(1)
            self._do_save()
            if mw.state != "deckBrowser":
                mw.moveToState("deckBrowser")
        self.aether_tour_btn.clicked.connect(show_around)

        def calm_sync(*_a):
            # Aether sets the width and draws plain numbers itself; it needs the modern deck theme
            calm = self.home_layout_combo.currentIndex() == 1
            modern = self.chk_modern.isChecked()
            for w in (self.chk_count_pills, self.deck_width_slider, self.deck_width_label):
                w.setEnabled(not (calm and modern) and modern)
            seg = getattr(self.home_layout_combo, "_hm_seg", None) or self.home_layout_combo
            seg.setEnabled(modern)
            self.chk_home_greet.setEnabled(modern and calm)
            for w in (self.greet_name, self.chk_greet_line):
                w.setEnabled(modern and calm and self.chk_home_greet.isChecked())
            self.aether_tour_btn.setEnabled(modern)
        self.home_layout_combo.currentIndexChanged.connect(calm_sync)
        self.chk_modern.toggled.connect(calm_sync)
        self.chk_home_greet.toggled.connect(calm_sync)
        calm_sync()

        # Forecast: its check goes with it; its deck is on Decks & counting
        fsrs = retitle(S["FSRS Forecast Simulation"], tx("Forecast"))
        seg = getattr(self.fc_mode_combo, "_hm_seg", None)
        if seg is not None and not self._fsrs_available:
            for b in seg.findChildren(QPushButton):
                if b.text() == tx("FSRS forecast"):
                    b.setEnabled(False)
                    b.setToolTip(self.fc_mode_combo.toolTip())
        self.fc_mode_combo.currentIndexChanged.connect(lambda _i: self._fc_sync())
        fsrs.layout().addLayout(SL.take(self.validate_btn))

        self.chk_exclude_idle.setText(tx("Leave out cards left open longer than"))
        self.idle_threshold_spin.setSuffix(tx(" sec"))

        # Live stats shows the time the way Time & focus says
        self.rp_show_as.hide()

        pages = [
            (None, tx("General"), "general", tx("Turn parts of Elemental on or off."), [appearance, features, motion, *touch_card, share, language], False),
            (None, tx("Theme"), "theme", tx("Colors, background photo, glass and text. Each theme has a light and a "
             "dark version that follows Anki."),
             [self._theme_gallery(night), photo, glass, A["Text"],
              self._colors_fold(A["Colors"])], False),
            (None, tx("Decks & counting"), "decks", tx("Which decks count, and what counts as a pass or a slow card."),
             [decks, retitle(G["Thresholds"], tx("Counting")), D["Topics"]], False),
            (tx("HOME SCREEN"), tx("Heatmap"), "heatmap", tx("What the heatmap shows and how it looks."),
             [views, look, marks, overview], False),
            (tx("HOME SCREEN"), tx("Deck list"), "decklist", tx("The deck list next to the heatmap, and the reminders under it."),
             [home_layout, deck_list, reminders], False),
            (tx("HOME SCREEN"), tx("Graphs & stats"), "graphs", tx("The stats bar above the heatmap and the graphs under it."),
             [G["Stats Bar"], S["Graph Panel"]], False),
            (tx("HOME SCREEN"), tx("Forecast"), "forecast", tx("What the heatmap and graph show for days ahead."), [fsrs], False),
            (tx("REVIEWING"), tx("Live stats"), "live", tx("Your retention, time and focus in a corner of the review screen."),
             previews(pill_tab) + [P["Live Stats"], P["Retention"], P["Finish time"], P["Where it sits"]], False),
            (tx("REVIEWING"), tx("Time & focus"), "time", tx("How long today's cards will take, and your focus score."),
             previews(time_tab) + [T["Time Left"], T["Focus score"]], False),
            (tx("REVIEWING"), tx("Notifications"), "notify", tx("Small notifications while you review, and a summary after."),
             [notify, after], False),
            (tx("REVIEWING"), tx("Pomodoro"), "pomodoro", tx("Focus blocks with breaks in between, shown in Live stats."),
             [retitle(P["Pomodoro timer"], tx("Timer"))], False),
            (tx("REVIEWING"), tx("AnKing cards"), "anking", tx("Restyle your AnKing cards with a cleaner reading layout."),
             lambda: [self.create_anking_page(night)], True) if self._anking_found() else None,
            (tx("BROWSER"), tx("Elemental Browser"), "ebrowser", tx("A faster card browser. Anki's browser stays the same."),
             [retitle(B["Elemental Browser (beta)"], tx("Browser")), self._ai_card], False),
            (tx("BROWSER"), tx("Anki browser"), "abrowser", tx("How Anki's own browser and note editor look."),
             [retitle(B["Browser"], tx("Look")), retitle(B["Theme"], tx("Color scheme")), retitle(B["Tag Colors"], tx("Tag colors"))],
             False),
            (tx("HELP"), tx("Feedback"), "feedback", tx("Found a bug or have an idea? Send it straight to the developer."),
             lambda: [self.create_feedback_page()], True),
            (tx("HELP"), tx("Support Elemental"), "support", tx("Elemental is free. Here's how you can help."),
             lambda: [more.thumb_card(pal, SL.icon_path, lambda: self._thumb_given()),
                      *([more.realm_card(pal, _Shot)] if more.show_realm() else [])], True),
            (tx("HELP"), tx("Version history"), "history", tx("What each update added."), lambda: self.create_history_page(night), True),
        ]

        pages = [p for p in pages if p]
        sidebar = QWidget()
        sidebar.setObjectName("hmSidebar")
        sidebar.setFixedWidth(212 if lang.code == "en" else 226)
        sv = QVBoxLayout(sidebar)
        sv.setContentsMargins(10, 12, 10, 10)
        sv.setSpacing(6)
        _base, _night = self.cfg.get("base_color", "#8e44ad"), _is_dark_mode()
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 2, 6, 8)
        brand_row.setSpacing(9)
        brand_row.addWidget(brand.LogoWidget(26, _base, _night, animate=True,
                                             motion=self.cfg.get("animations", "system")))
        brand_name = QLabel("Elemental")
        brand_name.setObjectName("hmBrand")
        brand_row.addWidget(brand_name)
        brand_row.addStretch()
        sv.addLayout(brand_row)
        self.search = QLineEdit()
        self.search.setObjectName("hmSearch")
        self.search.setPlaceholderText(tx("Search settings"))
        self.search.setClearButtonEnabled(True)
        _find = SL.icon_path("search", pal["faint"])
        if _find:
            self.search.addAction(QIcon(_find), QLineEdit.ActionPosition.LeadingPosition)
        sv.addWidget(self.search)
        self.nav = QListWidget()
        self.nav.setObjectName("hmNav")
        self.nav.setIconSize(QSize(15, 15))
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sv.addWidget(self.nav, 1)

        def rowify(g):
            lay = g.layout()
            if lay is None:
                return
            if not isinstance(lay, QVBoxLayout):
                lay = SL.to_box(g)
            SL.Rows().run(lay, g)
            lay.setContentsMargins(0, 2, 0, 2)
        self._rowify = rowify

        self.stack = QStackedWidget()
        self._pages = []        # (nav item, scroll area, body, section header item)
        self._lazy_parts = {}   # page index -> (parts_fn, raw) populated on first show or search
        self._pending_rowify = {}   # page index -> list of QGroupBox deferred until _mount(n)
        self._defer_help_attach = True  # help marks attach per page inside _mount() / _populate_page()
        header_items = {}
        for section, title, ic, sub, parts, raw in pages:
            if section and section not in header_items:
                h = QListWidgetItem(section)
                h.setFlags(Qt.ItemFlag.NoItemFlags)
                self.nav.addItem(h)
                header_items[section] = h
            item = QListWidgetItem(title)
            item.setIcon(SL.nav_icon(ic, pal["faint"], pal["accent"]))
            self.nav.addItem(item)
            body = QWidget()
            body.setObjectName("hmPageBody")
            v = QVBoxLayout(body)
            v.setContentsMargins(26, 18, 26, 22)
            v.setSpacing(4)
            t = QLabel(title)
            t.setObjectName("hmPageTitle")
            v.addWidget(t)
            d = QLabel(sub)
            d.setObjectName("hmPageSub")
            d.setWordWrap(True)
            v.addWidget(d)
            idx = len(self._pages)
            if ic == "support":
                self._gap_page = idx        # its cards stand a little apart
            if callable(parts):
                self._lazy_parts[idx] = (parts, raw)
                v.addStretch()
            else:
                lazy_items = []
                to_rowify = []
                for part in parts:
                    if callable(part):
                        lazy_items.append(part)
                        continue
                    if not raw and isinstance(part, QGroupBox):
                        if not part.property("hmRowsDone"):
                            to_rowify.append(part)
                        part.setTitle(part.title().upper())
                    v.addWidget(part)
                if to_rowify:
                    self._pending_rowify[idx] = to_rowify
                if lazy_items:
                    self._lazy_parts[idx] = (lambda items=lazy_items: [fn() for fn in items], raw)
                v.addStretch()
                if raw:
                    _tidy_page(body)
            scroll = QScrollArea()
            scroll.setObjectName("hmPage")
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            if touch.phone():
                from . import settings_phone
                settings_phone.swipe(scroll)
            self._pages.append((item, scroll, body, header_items.get(section)))

        self.nav.currentItemChanged.connect(self._on_nav)
        self.search.textChanged.connect(self._on_search)
        footer = QWidget()
        footer.setObjectName("hmFooter")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 10, 16, 10)
        fl.addWidget(brand.LogoWidget(14, _base, _night))
        fl.addSpacing(2)
        ver = QLabel(f"Elemental {VERSION}")
        ver.setObjectName("hmVersion")
        fl.addWidget(ver)
        fl.addStretch()
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.save)
        btns.rejected.connect(self.reject)
        btns.button(QDialogButtonBox.StandardButton.Save).setObjectName("hmPrimary")
        btns.button(QDialogButtonBox.StandardButton.Cancel).setObjectName("hmGhost")
        fl.addWidget(btns)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)
        rv.addWidget(self.stack, 1)
        rv.addWidget(footer)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(sidebar)
        layout.addWidget(right, 1)

        from . import help_text
        help_text.attach(self)
        # Putting a page in the window styles everything on it (half of the time this window took
        # to open): only the page you see mounts now; the others mount on demand in _on_nav / _on_search.
        self._waiting = {}
        for n in range(len(self._pages)):
            self._waiting[n] = QWidget()
            self.stack.addWidget(self._waiting[n])
        self.finished.connect(self._drop_waiting)

        # Scrolling the page with the pointer over a dropdown, number box or slider
        # scrolls the page instead of changing that setting, unless you clicked into it.
        self._wheel_guard = _WheelGuard(self)
        self._combo_menus = SL.ComboMenus(_settings_palette(night), self)

        if _settings_compact(self):
            self._go_compact(sidebar, rv)

        self._fc_sync()
        # Apply the global stylesheet once after building and reparenting widgets (before
        # mounting the initial page so _mount() measures spinboxes with the styled font).
        self.setStyleSheet(_settings_css(night))
        # The Time & focus preview takes the theme, photo and glass from other pages: redraw it on the way back
        self.nav.currentItemChanged.connect(lambda *_a: self.time_preview.refresh())
        # Pages mount on demand in _on_nav() / _on_search() rather than churning the UI thread
        # for ~600 ms right after Settings opens.
        last = min(max(0, HeatmapSettingsDialog._last_page), len(self._pages) - 1)
        self.nav.setCurrentItem(self._pages[last][0])

    def _populate_page(self, n):
        """Build lazy page content (e.g. Version history, AnKing, AI card) before mounting."""
        spec = self._lazy_parts.pop(n, None)
        if spec is None:
            return
        make_parts, raw = spec
        body = self._pages[n][2]
        v = body.layout()
        at = max(0, v.count() - 1)      # before the trailing stretch
        for part in make_parts():
            if n == getattr(self, "_gap_page", None):
                v.insertSpacing(at, 10)
                at += 1
            if not raw and isinstance(part, QGroupBox):
                if not part.property("hmRowsDone"):
                    self._rowify(part)
                part.setTitle(part.title().upper())
            v.insertWidget(at, part)
            at += 1
        if raw:
            _tidy_page(body)

    def _mount(self, n):
        """Put page n in the window, in its placeholder's spot."""
        ph = self._waiting.pop(n, None)
        if ph is None:
            return
        page, body = self._pages[n][1], self._pages[n][2]
        self._populate_page(n)
        for part in self._pending_rowify.pop(n, ()):
            self._rowify(part)
        # A description that opens its card: room above it and a line under it
        for lead in (self.focus_about, self.notify_lead):
            if body.isAncestorOf(lead):
                try:
                    row = lead.parentWidget()
                    row.layout().setContentsMargins(14, 9, 14, 9)
                    lay = row.parentWidget().layout()
                    nxt = lay.itemAt(lay.indexOf(row) + 1).widget()
                    if nxt is not None:
                        nxt.setProperty("hmFirst", False)
                        nxt.style().unpolish(nxt)
                        nxt.style().polish(nxt)
                except Exception:
                    traceback.print_exc()
        from . import help_text as _ht
        _ht.attach(self, root=body)
        if page.widget() is None:
            page.setWidget(body)
        self.stack.insertWidget(n, page)
        self.stack.removeWidget(ph)
        ph.deleteLater()
        for kind in (QComboBox, QAbstractSpinBox, QSlider):
            for w in page.findChildren(kind):
                w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                w.installEventFilter(self._wheel_guard)
                if kind is QComboBox and not touch.phone():
                    w.installEventFilter(self._combo_menus)
        # macOS sizes number boxes for the digits alone, cutting off units like "39 wks":
        # make each one wide enough for its widest value, unit included.
        for box in page.findChildren(QAbstractSpinBox):
            if isinstance(box, QDoubleSpinBox):
                widest = f"{box.prefix()}{box.maximum():.{box.decimals()}f}{box.suffix()}"
            elif isinstance(box, QSpinBox):
                widest = f"{box.prefix()}{box.maximum()}{box.suffix()}"
            else:
                continue
            if box.specialValueText() and len(box.specialValueText()) > len(widest):
                widest = box.specialValueText()
            box.setMinimumWidth(max(box.minimumWidth(), box.fontMetrics().horizontalAdvance(widest) + 46))
        if self._phone_width:
            try:
                from . import settings_phone
                settings_phone.fit(self._pages[n][2], self._phone_width)
            except Exception:
                _log_exc()

    def _drop_waiting(self, _r=None):
        """Closed before every page was in: those have no window to be deleted with."""
        self._sync_gen += 1
        for n in list(self._waiting):
            scroll, body = self._pages[n][1], self._pages[n][2]
            if scroll.widget() is None:
                body.deleteLater()
            scroll.deleteLater()
        self._waiting.clear()
        self._pending_rowify.clear()
        self._lazy_parts.clear()

    def _go_compact(self, sidebar, rv):
        """A narrow screen (a phone, e.g. Anki on iOS through Kioku): no sidebar. A bar on top
        picks the page and holds the search; pages get slimmer margins and scroll sideways
        if something on them still can't fit."""
        sidebar.hide()
        top = QWidget()
        top.setObjectName("hmTopbar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(10, 8, 10, 8)
        tl.setSpacing(8)
        self.page_pick = QComboBox()
        for item, *_rest in self._pages:
            self.page_pick.addItem(item.text())
        self.page_pick.currentIndexChanged.connect(
            lambda i: self.nav.setCurrentItem(self._pages[i][0]) if 0 <= i < len(self._pages) else None)

        def follow(item, _prev=None):       # the search (or anything else) changed page
            for n, (it, *_r) in enumerate(self._pages):
                if it is item and self.page_pick.currentIndex() != n:
                    self.page_pick.blockSignals(True)
                    self.page_pick.setCurrentIndex(n)
                    self.page_pick.blockSignals(False)
        self.nav.currentItemChanged.connect(follow)
        tl.addWidget(self.page_pick, 3)
        tl.addWidget(self.search, 2)
        rv.insertWidget(0, top)
        for _item, scroll, body, _h in self._pages:
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            body.layout().setContentsMargins(14, 12, 14, 16)
        self.setMinimumSize(300, 360)
        scr = self.screen().availableGeometry() if self.screen() else None
        self._phone_width = _settings_phone_width(self) - 14      # less the scroll bar
        if scr is not None:
            self.resize(min(self.width(), scr.width()), min(self.height(), scr.height()))

    # ── version history ─────────────────────────────────────────────
    def create_history_page(self, night):
        return [_release_card(r, night, installed=r is changelog.RELEASES[0], settings=self) for r in changelog.RELEASES]

    # ── AnKing cards ────────────────────────────────────────────────
    def _ai_card(self):
        """AI search on the Elemental Browser page: which model, and buttons to open the browser,
        replay its tour or remove the download."""
        ai_search = _ai_search()
        g = _group("AI search")
        v = QVBoxLayout(g)
        r = QHBoxLayout()
        r.addWidget(QLabel(tx("Model:")))
        self.ai_state = QLabel()
        r.addWidget(self.ai_state)
        v.addLayout(r)
        b = QHBoxLayout()
        self.ai_open = QPushButton(tx("Open the browser"))
        self.ai_tour = QPushButton(tx("Replay the tour"))
        self.ai_remove = QPushButton(tx("Remove…"))
        self.ai_remove.setObjectName("hmDanger")
        for w in (self.ai_open, self.ai_tour, self.ai_remove):
            w.setAutoDefault(False)
            b.addWidget(w)
        v.addLayout(b)

        def refresh():
            try:
                if not ai_search.supported():
                    txt, have = tx("Not available on this device"), False
                elif ai_search.installed():
                    k = ai_search.current_model()
                    txt, have = f"{ai_search.MODELS.get(k, {}).get('name', k)} · {ai_search.disk_mb()} MB", True
                else:
                    txt, have = tx("Not set up. Click AI in the browser's search bar."), False
            except Exception:
                txt, have = "", False
            self.ai_state.setText(txt)
            self.ai_remove.setVisible(have)
        refresh()

        def browser(tour):
            _eb().show(tour=tour)

        def remove():
            if askUser(tx("Remove AI search? This deletes its download and index. You can download it again later."),
                       parent=self):
                try:
                    ai_search.remove()
                except Exception as e:
                    tooltip(tx("Couldn't remove it: {error}", error=e), parent=self)
                refresh()
        self.ai_open.clicked.connect(lambda: browser(False))
        self.ai_tour.clicked.connect(lambda: browser(True))
        self.ai_remove.clicked.connect(remove)

        def on(enabled):
            for w in (self.ai_open, self.ai_tour):
                w.setEnabled(enabled)
            if not enabled:
                self.ai_open.setToolTip(tx("Turn on Elemental Browser and save first."))
        on(bool(self.cfg.get("beta_elemental_browser", False)))
        return g

    def _anking_found(self):
        """AnKingOverhaul note types with notes; the AnKing Cards page only shows up when there are some."""
        if not hasattr(self, "_ak_found"):
            try:
                from . import anking_style
                ok = mw.col is not None and anking_style.available()
                self._ak_found = anking_style.targets(mw.col) if ok else []
            except Exception:
                self._ak_found = []
        return self._ak_found

    def create_anking_page(self, night):
        from . import anking_style
        card = QFrame()
        card.setObjectName("hmCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(10)
        found = self._anking_found()

        self._ak_targets = found
        self._ak_note = None
        self._ak_after = True
        self._ak_back = True

        intro = QLabel(tx("<b>Clean Reading Theme</b> puts the answer and Extra in one calm reading column, centers "
                       "short answers and stacked lists, turns clozes into soft pills, and keeps tags quiet until "
                       "you hover them. <b>Beautify Text Dashes</b> turns lines that start with a dash into "
                       "proper bullets."))
        intro.setWordWrap(True)
        v.addWidget(intro)

        self.ak_parts = {}
        for key, tip in (("theme", tx("The card styling plus the small script in the card templates it needs.")),
                         ("beautify", tx("A small script in the card templates."))):
            chk = QCheckBox(anking_style.PARTS[key]["name"])
            chk.setChecked(True)
            chk.setToolTip(tip)
            self.ak_parts[key] = chk
            v.addWidget(chk)

        self.ak_types = {}
        if len(found) > 1:
            v.addWidget(QLabel(tx("Note types:")))
        for nt, n in found:
            chk = QCheckBox(nt["name"] + "  ·  " + txn(n, "{n} notes", "{n} notes"), card)
            chk.setChecked(True)
            v.addWidget(chk)
            chk.setVisible(len(found) > 1)
            self.ak_types[nt["id"]] = chk
        if len(found) == 1:
            nt, n = found[0]
            one = QLabel(txn(n, "For <b>{name}</b> · {n} notes", "For <b>{name}</b> · {n} notes", name=nt["name"]))
            one.setStyleSheet("color: gray;")
            v.addWidget(one)

        # preview: one of their own cards, now and with the changes
        def chosen_types():
            return [nt for nt, _n in self._ak_targets if self.ak_types[nt["id"]].isChecked()]

        def chosen_parts():
            return [k for k, c in self.ak_parts.items() if c.isChecked()]

        def preview_html():
            types = chosen_types() or [self._ak_targets[0][0]]
            nt = mw.col.models.get(types[0]["id"]) or types[0]
            if self._ak_note is None:
                self._ak_note = anking_style.sample_note(mw.col, nt)
            if self._ak_note is None:
                return "<body style='font:13px sans-serif;color:gray;padding:30px'>No cards of this type to show.</body>"
            use = anking_style.applied(nt, chosen_parts()) if self._ak_after else nt
            html, css = anking_style.render(mw.col, self._ak_note, use, self._ak_back)
            if anking_style.has_theme(css) and hasattr(self, "ak_column"):
                html += anking_style.layout_style(self.ak_size.value(), self.ak_column.value())
            dark = _is_dark_mode()
            return (f"<!doctype html><html class='{'night-mode' if dark else ''}'><head><meta charset='utf-8'>"
                    f"<style>body{{margin:20px;overflow-x:hidden}}</style><style>{css}</style></head>"
                    f"<body class='card card1 isMac {'nightMode night_mode' if dark else ''}'><div id='qa'>{html}</div>"
                    f"<script>function pycmd(){{}}</script></body></html>")

        # zoomed out so a whole card, Extra and its bullets included, fits
        self.ak_preview = _HtmlPreview(460, preview_html, base_dir=lambda: mw.col.media.dir() if mw.col else None,
                                       zoom=0.68)

        def seg(labels, current, on_change):
            row = QHBoxLayout()
            row.setSpacing(0)
            group = QButtonGroup(card)
            for n, label in enumerate(labels):
                b = QPushButton(label)
                b.setCheckable(True)
                b.setChecked(n == current)
                b.setAutoDefault(False)
                group.addButton(b, n)
                row.addWidget(b)
            group.idClicked.connect(on_change)
            return row

        bar = QHBoxLayout()
        bar.addLayout(seg([tx("Now"), tx("With these changes")], 1, lambda i: (setattr(self, "_ak_after", i == 1), self.ak_preview.refresh())))
        bar.addSpacing(12)
        bar.addLayout(seg([tx("Front"), tx("Back")], 1, lambda i: (setattr(self, "_ak_back", i == 1), self.ak_preview.refresh())))
        bar.addStretch()
        v.addLayout(bar)

        # Text size: added when a card shows on desktop, so the note type isn't changed
        own = anking_style.theme_size(found[0][0]["css"]) if found else 36
        self._ak_own_size = own
        sizes = QGridLayout()           # both sliders in one grid, so they line up
        sizes.setHorizontalSpacing(10)
        sizes.setColumnStretch(1, 1)
        sizes.setProperty("hmHelpCol", 3)
        sizes.addWidget(QLabel(tx("Text size:")), 0, 0)
        self.ak_size = QSlider(Qt.Orientation.Horizontal)
        self.ak_size.setRange(anking_style.SIZE_MIN, anking_style.SIZE_MAX)
        self.ak_size.setValue(int(self.cfg.get("anking_text_size", 0) or 0) or own)
        size_lbl = QLabel()
        size_lbl.setFixedWidth(55)
        sizes.addWidget(self.ak_size, 0, 1)
        sizes.addWidget(size_lbl, 0, 2)

        def size_changed(px):
            size_lbl.setText(f"{px}px")
            self.ak_preview.run_js(f"document.body.style.setProperty('--size','{px}px','important')")
        self.ak_size.valueChanged.connect(size_changed)
        size_changed(self.ak_size.value())

        own_col = anking_style.theme_column(found[0][0]["css"]) if found else 760
        self._ak_own_column = own_col
        sizes.addWidget(QLabel(tx("Column width:")), 1, 0)
        self.ak_column = QSlider(Qt.Orientation.Horizontal)
        self.ak_column.setRange(anking_style.COLUMN_MIN, anking_style.COLUMN_MAX)
        self.ak_column.setSingleStep(anking_style.COLUMN_STEP)
        self.ak_column.setPageStep(anking_style.COLUMN_STEP * 5)
        self.ak_column.setValue(int(self.cfg.get("anking_column", 0) or 0) or own_col)
        col_lbl = QLabel()
        col_lbl.setFixedWidth(55)
        sizes.addWidget(self.ak_column, 1, 1)
        sizes.addWidget(col_lbl, 1, 2)

        def column_changed(px):
            snapped = round(px / anking_style.COLUMN_STEP) * anking_style.COLUMN_STEP
            if px != own_col and snapped != px:
                self.ak_column.setValue(snapped)      # comes back here with the snapped value
                return
            col_lbl.setText(f"{px}px")
            self.ak_preview.run_js(
                f"var s=document.body.style;s.setProperty('--column','{px}px','important');"
                f"s.setProperty('max-width','{px + anking_style.CARD_MARGIN}px','important')")
        self.ak_column.valueChanged.connect(column_changed)
        column_changed(self.ak_column.value())
        v.addLayout(sizes)
        self.ak_size_note = QLabel(tx("Needs the Clean Reading Theme on your cards."))
        self.ak_size_note.setStyleSheet("color: gray;")
        v.addWidget(self.ak_size_note)
        v.addWidget(self.ak_preview)

        self.ak_status = QLabel()
        self.ak_status.setWordWrap(True)
        v.addWidget(self.ak_status)

        btns = QHBoxLayout()
        self.ak_apply = QPushButton(tx("Apply to my AnKing cards"))
        self.ak_remove = QPushButton(tx("Remove"))
        for b in (self.ak_apply, self.ak_remove):
            b.setAutoDefault(False)
        btns.addWidget(self.ak_apply)
        btns.addWidget(self.ak_remove)
        btns.addStretch()
        v.addLayout(btns)

        note = QLabel(tx("Changes go below AnkiHub's protected line, so AnKing updates keep them. "
                      "Edit → Undo works right after, Remove takes them out any time, and a backup is saved first."))
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        v.addWidget(note)

        # for the author: the cards that hold the original can refresh the shared copy
        originals = [nt for nt, _n in found if any(anking_style.status(nt, k) == "original" for k in anking_style.PARTS)]
        if originals:
            refresh = QPushButton(tx("Update the shared copy from my cards"))
            refresh.setToolTip(tx("Copies your current Clean Reading Theme and scripts into the add-on,\n"
                               "so the next version you package shares them."))
            refresh.setAutoDefault(False)

            def do_refresh():
                files = anking_style.refresh_bundle(mw.col.models.get(originals[0]["id"]))
                tooltip(tx("Updated {n} files in the add-on.", n=len(files)), parent=self)
                self.ak_preview.refresh()
            refresh.clicked.connect(do_refresh)
            v.addWidget(refresh, 0, Qt.AlignmentFlag.AlignLeft)

        word = {"applied": tx("on your cards"), "original": tx("your own original"), "none": tx("not added")}

        def sync(*_):
            types = [mw.col.models.get(nt["id"]) or nt for nt in chosen_types()]
            parts = chosen_parts()
            lines = []
            for k in anking_style.ORDER:
                states = {anking_style.status(nt, k) for nt in types}
                lines.append(f"{anking_style.PARTS[k]['name']}: " + (", ".join(word[s] for s in sorted(states)) or "–"))
            self.ak_status.setText("\n".join(lines))
            self.ak_status.setStyleSheet("color: gray;")
            can_add = any(anking_style.status(nt, k) != "original" for nt in types for k in parts)
            self.ak_apply.setEnabled(bool(types and parts and can_add))
            self.ak_remove.setEnabled(any(anking_style.status(nt, k) == "applied" for nt in types for k in parts))
            # the sliders always move (the preview shows them with the theme); they only
            # reach real cards once the theme is on them, so say so instead of greying them out
            themed = any(anking_style.has_theme(nt["css"]) for nt in types)
            self.ak_size_note.setVisible(not themed)

        def change(add):
            types = [mw.col.models.get(nt["id"]) for nt in chosen_types()]
            parts = chosen_parts()
            names = f" {tx('and')} ".join(anking_style.PARTS[k]["name"] for k in parts)
            notes = sum(n for nt, n in self._ak_targets if self.ak_types[nt["id"]].isChecked())
            if add and not askUser(txn(len(types), "Add {names} to {n} note type ({notes} notes)?", "Add {names} to {n} note types ({notes} notes)?",
                                       names=names, notes=num(notes)) + "\n\n"
                                   + tx("You can undo it with Edit → Undo, or take it out here with Remove."), parent=self):
                return
            new = []
            for nt in types:
                anking_style.backup(nt)
                new.append(anking_style.applied(nt, parts) if add else anking_style.removed(nt, parts))
            label = tx("Apply {names}", names=names) if add else tx("Remove {names}", names=names)

            def done(*_):
                self._ak_note = None
                sync()
                self.ak_preview.refresh()
                tooltip(tx("Added {names}.", names=names) if add else tx("Removed {names}.", names=names), parent=self)

            try:
                from aqt.operations import CollectionOp
                CollectionOp(parent=self, op=lambda c: anking_style.save(c, new, label)).success(done).run_in_background()
            except Exception:
                anking_style.save(mw.col, new, label)
                done()

        self.ak_apply.clicked.connect(lambda: change(True))
        self.ak_remove.clicked.connect(lambda: change(False))
        for c in list(self.ak_parts.values()) + list(self.ak_types.values()):
            c.toggled.connect(sync)
            c.toggled.connect(self.ak_preview.refresh)
        sync()
        return card

    def _thumb_given(self):
        self.cfg["thumb_done"] = True       # or Save would put the old value back
        _thumb_done()

    # ── feedback ────────────────────────────────────────────────────
    def create_feedback_page(self):
        card = QFrame()
        card.setObjectName("hmCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(10)

        form = QFormLayout()
        form.setHorizontalSpacing(12)
        self.fb_kind = QComboBox()
        self.fb_kind.addItem(tx("Bug"), "bug")
        self.fb_kind.addItem(tx("Idea"), "idea")
        self.fb_kind.addItem(tx("Something else"), "other")
        form.addRow(tx("About:"), self.fb_kind)
        self.fb_contact = QLineEdit()
        self.fb_contact.setPlaceholderText(tx("Only if you'd like a reply"))
        form.addRow(tx("Email:"), self.fb_contact)
        v.addLayout(form)

        self.fb_message = QPlainTextEdit()
        self.fb_message.setPlaceholderText(tx("What happened, or what would you like? For a bug, what you did "
                                           "just before helps a lot."))
        self.fb_message.setMinimumHeight(150)
        v.addWidget(self.fb_message)

        diag_row = QHBoxLayout()
        self.fb_diag = QCheckBox(tx("Include version info and my add-on list"))
        self.fb_diag.setChecked(True)
        self.fb_diag.setToolTip(tx("The add-on, Anki, OS and Qt versions, which of the add-on's features are on,\n"
                                "and your other add-ons. Never your cards, decks or reviews."))
        diag_row.addWidget(self.fb_diag)
        show = QToolButton()
        show.setObjectName("hmFold")
        show.setText(tx("What's sent"))
        show.setCheckable(True)
        diag_row.addWidget(show)
        diag_row.addStretch()
        v.addLayout(diag_row)
        self.fb_diag_view = QLabel()
        self.fb_diag_view.setWordWrap(True)
        self.fb_diag_view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.fb_diag_view.setStyleSheet("color: gray; font-family: Menlo, Consolas, monospace; font-size: 11px;")
        self.fb_diag_view.setVisible(False)
        v.addWidget(self.fb_diag_view)

        send_row = QHBoxLayout()
        self.fb_status = QLabel()
        self.fb_status.setWordWrap(True)
        send_row.addWidget(self.fb_status, 1)
        self.fb_send = QPushButton(tx("Send feedback"))
        self.fb_send.setDefault(False)
        self.fb_send.setAutoDefault(False)
        send_row.addWidget(self.fb_send)
        v.addLayout(send_row)

        def diag_text():
            from . import feedback
            d = feedback.diagnostics(self.cfg, VERSION)
            on = [k.replace("_", " ") for k, val in d.pop("features").items() if val]
            others = d.pop("other_addons")
            lines = [f"{k.replace('_', ' ')}: {val}" for k, val in d.items()]
            lines.append("features on: " + (", ".join(on) or "none"))
            lines.append(f"other add-ons ({len(others)}): " + (", ".join(others) or "none"))
            return "\n".join(lines)

        def toggle_view(on):
            self.fb_diag_view.setText(diag_text())
            self.fb_diag_view.setVisible(on)

        def sync(*_):
            n = len(self.fb_message.toPlainText().strip())
            self.fb_send.setEnabled(n >= 3 and getattr(self, "_fb_sending", False) is False)

        def sent(ok, err):
            self._fb_sending = False
            if ok:
                self.fb_message.clear()
                self.fb_status.setStyleSheet("color: #30a46c;")
                self.fb_status.setText(tx("Sent. Thank you!"))
            else:
                self.fb_status.setStyleSheet("color: #e5484d;")
                self.fb_status.setText(err)
            sync()

        def send():
            msg = self.fb_message.toPlainText().strip()
            if len(msg) < 3:
                return
            self._fb_sending = True
            self.fb_send.setEnabled(False)
            self.fb_status.setStyleSheet("color: gray;")
            self.fb_status.setText(tx("Sending…"))
            from . import feedback
            diag = feedback.diagnostics(self.cfg, VERSION) if self.fb_diag.isChecked() else None
            feedback.send(self.fb_kind.currentData(), msg, self.fb_contact.text().strip(), diag, VERSION, sent)

        show.toggled.connect(toggle_view)
        self.fb_message.textChanged.connect(sync)
        self.fb_send.clicked.connect(send)
        sync()
        return card

    # ── sidebar and search ──────────────────────────────────────────
    def _on_nav(self, item, _prev=None):
        for n, (it, scroll, _body, _h) in enumerate(self._pages):
            if it is item:
                self._mount(n)
                self.stack.setCurrentIndex(n)
                HeatmapSettingsDialog._last_page = n
                self._scroll_to_match(n)
                return

    @staticmethod
    def _search_texts(w):
        if w.objectName() == "hmHelp":
            return ""
        texts = []
        if isinstance(w, QGroupBox):
            texts.append(w.title())
        elif isinstance(w, (QLabel, QAbstractButton)):
            texts.append(w.text())
        elif isinstance(w, QComboBox):
            texts.extend(w.itemText(i) for i in range(w.count()))
        if w.toolTip():
            texts.append(w.toolTip())
        return " ".join(texts).lower()

    def _fc_sync(self):
        """Forecast → Show: with Cards due, the FSRS settings (and the forecast deck and
        shading choices, since cards due are always shaded) are hidden."""
        fsrs = self.fc_mode_combo.currentData() == "fsrs"
        ws = [self.fsrs_days_spin, self.fsrs_ret_slider, self.fsrs_new_cards_spin, *self.fsrs_day_buttons,
              self.fsrs_match_btn, self.fsrs_match_label, self.chk_fsrs_band, self.fsrs_band_combo,
              self.fsrs_max_rev_spin, self.adv_group, self.validate_btn, self.fsrs_deck_combo,
              self.chk_forecast_shading]
        for w in ws:
            w = getattr(w, "_hm_seg", None) or w
            w.setVisible(fsrs)
        self._adv_body.setVisible(fsrs and self.adv_group.isChecked())
        self.fc_status.setText(self._fc_fsrs_note if fsrs else tx("Cards already scheduled for each day."))
        ok = fsrs and self._fsrs_available
        self.fc_status.setStyleSheet(("color: #27ae60;" if ok else "color: #e74c3c;") if fsrs else "color: #8a8f99;")
        _ThemeCard.shade = not fsrs or self.chk_forecast_shading.isChecked()
        for card in getattr(self, "_theme_cards", ()):
            card.update()

    def _on_search(self, text):
        for n in list(self._waiting):
            self._mount(n)
        q = text.strip().lower()
        self._matches = {}
        strong = set()      # pages where the word is in a visible label, not just a tooltip or list item
        for n, (item, _scroll, body, _h) in enumerate(self._pages):
            hits = []
            for w in body.findChildren(QWidget):
                hit = bool(q) and q in self._search_texts(w)
                if w.property("hmMatch") != (hit and isinstance(w, (QLabel, QAbstractButton))):
                    w.setProperty("hmMatch", hit and isinstance(w, (QLabel, QAbstractButton)))
                    w.style().unpolish(w)
                    w.style().polish(w)
                if hit:
                    hits.append(w)
                    if w.isVisibleTo(body) and isinstance(w, (QLabel, QAbstractButton, QGroupBox)) and q in (
                            w.title() if isinstance(w, QGroupBox) else w.text()).lower():
                        strong.add(n)
            self._matches[n] = hits
            item.setHidden(bool(q) and not hits and q not in item.text().lower())
        for _item, _s, _b, header in self._pages:
            if header is not None:
                header.setHidden(all(it.isHidden() for it, _s2, _b2, h in self._pages if h is header))
        cur = self.stack.currentIndex()
        named = [n for n, (it, *_r) in enumerate(self._pages) if q and q in it.text().lower()]
        if named and cur not in named:      # a page called that wins over a mention elsewhere
            self.nav.setCurrentItem(self._pages[named[0]][0])
        elif self._pages[cur][0].isHidden() or (strong and cur not in strong):
            best = [n for n in range(len(self._pages)) if n in strong] or \
                   [n for n, (it, *_r) in enumerate(self._pages) if not it.isHidden()]
            if best:
                self.nav.setCurrentItem(self._pages[best[0]][0])
        else:
            self._scroll_to_match(cur)

    def _scroll_to_match(self, n):
        hits = getattr(self, "_matches", {}).get(n)
        if hits:
            visible = [w for w in hits if isinstance(w, (QLabel, QAbstractButton, QComboBox))] or hits
            self._pages[n][1].ensureWidgetVisible(visible[0], 40, 60)

    # ── theme gallery ───────────────────────────────────────────────
    def _theme_gallery(self, night):
        box = QFrame()
        box.setObjectName("hmCard")
        outer = QVBoxLayout(box)
        outer.setContentsMargins(14, 12, 14, 14)
        outer.setSpacing(8)
        self._night = night
        self._saved_colors = get_saved_colors()
        self._theme_key = self.cfg.get("heatmap_theme", themes.CUSTOM)
        if self._theme_key != themes.CUSTOM and self._theme_key not in themes.THEMES:
            self._theme_key = themes.CUSTOM
        photo_packs.forget_error()
        mac_wallpapers.forget_error()
        self._theme_cards = []
        color_entries = [(themes.CUSTOM, tx("My colors"), self._saved_colors, None)] + \
                        [(k, t["name"], themes.colors(k, night), None)
                         for k, t in themes.THEMES.items() if not t.get("photo")]
        # Photo themes, color themes and (on a Mac) its own wallpapers as tabs, one row
        # showing at a time, opened on the tab with the theme in use
        current = "mac" if mac_wallpapers.ON and mac_wallpapers.ready(self._theme_key) else \
            "photo" if themes.photo(self._theme_key) else "color"
        tabs = QHBoxLayout()
        tabs.setSpacing(10)
        self.theme_tabs = _Segmented([(tx("Photo themes"), "photo"), (tx("Color themes"), "color")] +
                                     ([(tx("From your Mac"), "mac")] if mac_wallpapers.ON else []), current)
        tabs.addWidget(self.theme_tabs)
        note = QLabel()
        note.setStyleSheet("color: gray")
        tabs.addWidget(note)
        tabs.addStretch(1)
        self.theme_credit = QLabel()        # the photographer: the card pointed at, else the theme in use
        self.theme_credit.setStyleSheet("color: gray; font-size: 11px")
        self.theme_credit.setContentsMargins(28, 0, 28, 0)      # under the cards
        outer.addLayout(tabs)

        def show_credit(key=None):
            if self.theme_tabs.value() == "mac":
                self.theme_credit.setText(self._mac_links())
                return
            shown = key or self._theme_key
            if photo_packs.failed(shown) or (key is None and photo_packs.error()):
                self.theme_credit.setText(photo_packs.error(shown) or photo_packs.error())
                return
            stem = shown if shown in photo_packs.PACKS else themes.photo(shown)
            c = background.credit_text(stem) if stem else ""
            if stem in photo_packs.PACKS or (stem and background.scenes(stem)):
                c = " · ".join(x for x in (c, tx("Changes through the day")) if x)
            self.theme_credit.setText(c)
        self._show_credit = show_credit
        self.theme_credit.linkActivated.connect(
            lambda href: self._add_wallpaper() if href == "add" else self._remove_pack(self._theme_key))
        self._pack_timer = QTimer(self)         # only while something is downloading
        self._pack_timer.setInterval(150)
        self._pack_timer.timeout.connect(self._pack_tick)
        self._look_before = None                # the look before a download was picked here
        stack = QStackedWidget()
        self._theme_strips = []
        self._theme_stack = stack
        self._theme_strips.append(None)
        self._fill_photos()
        info = {e[0]: e for e in color_entries}

        def make(key):
            _k, name, colors, _photo = info[key]
            card = _ThemeCard(key, name, colors, night, self._pick_theme, size=(136, 112), scale=1.25)
            if key == themes.CUSTOM:
                card.setToolTip(tx("Your own colors (Customize colors below)."))
            self._theme_cards.append(card)      # every copy: picking one marks them all
            return card
        strip = _ThemeStrip(make, list(info))
        strip.show_key(self._theme_key)
        self._theme_strips.append(strip)
        stack.addWidget(strip)
        if mac_wallpapers.ON:
            self._mac_wanted = None             # the wallpaper to look for: clicked, but not on this Mac yet
            self._mac_from = None               # the theme picked when one was started here
            self._mac_timer = QTimer(self)      # only while one is being made or looked for
            self._mac_timer.timeout.connect(self._mac_tick)
            self._theme_strips.append(None)
            self._fill_mac()

        def tab(val):
            stack.setCurrentIndex(("photo", "color", "mac").index(val))
            note.setText(tx("Dynamic wallpapers on this Mac.") if val == "mac" else tx("Also sets the photo as your background."))
            note.setVisible(val != "color")
            self.theme_credit.setVisible(val != "color")
            self._show_credit()
            if mac_wallpapers.ON:
                self._mac_row_update()
            self._theme_strips[stack.currentIndex()].show_key(self._theme_key)
        outer.addWidget(stack)
        outer.addWidget(self.theme_credit)
        if mac_wallpapers.ON:
            outer.addWidget(self._mac_row)
        self.theme_tabs.picked.connect(tab)
        tab(self.theme_tabs.value())
        for card in self._theme_cards:
            card.set_selected(card.key == self._theme_key)
        if photo_packs.busy():
            self._pack_timer.start()
        if mac_wallpapers.busy():
            self._mac_timer.start(150)
        outer.addLayout(self._rotation_row(box))
        return box

    # ── photo themes: the ones that are here, and Get more (photo_packs, photo_window) ──
    def _photo_card(self, key, size, window=True, scale=1.0):
        """A photo theme's card, or a photo's without a theme (only in the window)."""
        night, t = self._night, themes.THEMES.get(key)
        pack = key in photo_packs.PACKS
        d = t or (photo_packs.definition(key) if pack else {"name": background.BUILTIN.get(key, key)})
        here = photo_packs.here(key) if pack or key in photo_packs.PHOTOS else True
        colors = themes.colors(key, night) if t else themes.colors_of(d, night) if pack else self._saved_colors
        path = photo_packs.preview(key) if pack and not here else background.card_file((t or {}).get("photo") or key)
        card = _ThemeCard(key, d["name"], colors, night, self._pick_theme if t or pack else self._pick_photo, path,
                          size=size, photo_first=True, scale=scale, credit=(background.credit(key) or (None,))[0],
                          scenes=background.scenes(key) if here else None, pack=None if here else self._get_pack)
        card.get, card.window_card = self._get_pack, window
        card.on_remove = lambda k: QTimer.singleShot(0, lambda: self._drop_photo(k))
        card.droppable = lambda k: photo_packs.can_remove(k) and k not in self._photos_used(False)
        card.set_selected(key == self._theme_key or (not (t or pack) and key in self._photos_used(False)))
        return card

    def _photos_used(self, turns=True):
        """The photos and themes that can't be removed: what's picked now, and (turns) the ones that take turns."""
        out = [self._theme_key]
        if hasattr(self, "chk_bg_enabled"):
            out.append(str(self.bg_source.currentData() or "").split(":")[-1] if self.chk_bg_enabled.isChecked() else "")
        if turns and getattr(self, "_rot_mode_val", "off") != "off":
            out += self._rot_chosen if self._rot_pool_val == "chosen" else [k for k, t in themes.THEMES.items() if t.get("photo")]
        return out

    def _more_info(self):
        """Get more's pictures and words: what isn't here yet."""
        kinds = [photo_window.missing(photo_window.theme_keys()), photo_window.missing(photo_window.photo_keys())]
        left = kinds[0] or kinds[1]
        sub = txn(len(left), "{n} theme", "{n} themes") if kinds[0] else txn(len(left), "{n} photo", "{n} photos") if left else ""
        show = [k for k in left if k not in photo_packs.PACKS] or list(photo_packs.PHOTOS)
        return [background.card_file(k) for k in show], tx("Get more") if left else tx("Manage"), sub

    def _fill_photos(self):
        """The row of photo themes, made again when one is downloaded or removed."""
        night, old = self._night, self._theme_strips[0]
        keys = [k for k, t in themes.THEMES.items() if t.get("photo") and not (t.get("mac") and mac_wallpapers.ON)
                and (theme_rotation._here(k) or k == self._theme_key)]
        keys.sort(key=lambda k: k not in photo_packs.PACKS)

        def make(key):
            if key == _MoreCard.key:
                return _MoreCard((210, 120), 1.25, *self._more_info(), night, self._more_photos)
            card = self._photo_card(key, (210, 120), window=False, scale=1.25)
            card.on_hover = lambda k: self._show_credit(k)
            self._theme_cards.append(card)
            return card
        self._swap_strip(0, _ThemeStrip(make, keys + [_MoreCard.key]))
        if old is None:
            self._theme_strips[0].show_key(self._theme_key)

    def _swap_strip(self, n, strip):
        """Put a row in the stack. If it replaces one, it opens where that one was, and the stack
        never shows another row in between."""
        stack, old = self._theme_stack, self._theme_strips[n]
        self._theme_strips[n] = strip
        if old is None:
            stack.insertWidget(n, strip)
            return
        self._theme_cards = [c for c in self._theme_cards if c not in old.cards]
        both = isinstance(old, _ThemeStrip) and isinstance(strip, _ThemeStrip)
        if both:
            old._settle()
        spots, shown = old.where() if both else [], stack.currentWidget() is old
        stack.setUpdatesEnabled(False)
        try:
            strip.setGeometry(old.geometry())
            stack.insertWidget(n, strip)
            if shown:
                stack.setCurrentWidget(strip)
            stack.removeWidget(old)
            old.hide()
            old.deleteLater()
            if both:
                strip.setGeometry(old.geometry())
                strip.layout().activate()
                strip._lay_out()
                strip.put(spots)
        finally:
            stack.setUpdatesEnabled(True)
        if both:
            QTimer.singleShot(0, lambda: strip.put(spots))      # again if the row changed size

    def _more_photos(self):
        """Get more: every photo theme and photo, to download or remove."""
        was = self._theme_key
        dlg = self._photo_window = photo_window.PhotoWindow(self, self._photo_card, _settings_css(self._night))
        dlg.exec()
        self._photo_window = None
        dlg.deleteLater()
        if self._theme_key != was:
            self._theme_strips[0].show_key(self._theme_key)

    def _photos_changed(self, gone=None):
        """A photo was downloaded or removed (gone: from the row itself): the row, the Photo menu
        and the rotation follow."""
        strip = self._theme_strips[0]
        if gone in strip.keys:
            self._theme_cards = [c for c in self._theme_cards if not (c.key == gone and c in strip.cards)]
            strip.drop(gone)
            for card in strip.cards:
                if card.key == _MoreCard.key:
                    card.set_info(*self._more_info())
        else:
            self._fill_photos()
        if hasattr(self, "_fill_sources"):
            self._fill_sources()
        self._rot_chosen = [k for k in self._rot_chosen if theme_rotation._here(k)]
        self._rot_labels()
        self._show_credit()

    def _pick_photo(self, key):
        """A photo without a theme: the background changes, the colors stay."""
        self.chk_bg_enabled.setChecked(True)
        self.bg_source.setCurrentIndex(max(0, self.bg_source.findData(f"builtin:{key}")))
        self._mark_window()

    def _mark_window(self):
        """The Get more window's marks follow what's picked."""
        dlg = getattr(self, "_photo_window", None)
        if dlg is not None:
            used = self._photos_used(False)
            for c in dlg.cards:
                c.set_selected(c.key == self._theme_key if c.key in themes.THEMES else c.key in used)
            dlg._numbers()

    def _drop_photo(self, key, redraw=True):
        """Remove a download. If the saved settings use it, they move to what's picked here now."""
        if not photo_packs.can_remove(key) or key in self._photos_used(False):
            return
        conf = get_config()
        saved = photo_packs.used_by(key, conf)
        if saved:
            now = {"heatmap_theme": self._theme_key, "background_source": self.bg_source.currentData(),
                   "background_enabled": self.chk_bg_enabled.isChecked()}
            conf.update({**get_saved_colors(), **now})      # not the theme's colors as My colors
            write_config(conf, clear_caches=False)
            self.cfg.update(now)
        photo_packs.remove(key)
        dlg = getattr(self, "_photo_window", None)
        if dlg is None:
            self._photos_changed(key)
        elif redraw:
            dlg.tick()
        if saved:
            _rotation_redraw()
            background._redraw_toolbar()
            review_pill.refresh()

    # ── this Mac's own wallpapers (mac_wallpapers) ──────────────────
    def _fill_mac(self):
        """The row of wallpapers, made again when one is added or removed."""
        night, old = self._night, self._theme_strips[2]
        info = {e["key"]: e for e in mac_wallpapers.listed()}

        def make(key):
            e = info[key]
            ready = mac_wallpapers.ready(key)
            card = _ThemeCard(key, e["name"], themes.colors(key, night) if ready else themes.colors_of(e["pals"], night),
                              night, self._pick_theme, background.builtin_file(key) if ready else e["photo"],
                              size=(210, 120), photo_first=True, scale=1.25,
                              scenes=background.scenes(key) if ready else None,
                              pack=None if ready else self._get_mac, mac=e["here"])
            card.set_selected(key == self._theme_key)
            self._theme_cards.append(card)
            return card
        if old is None:
            self._mac_row = QWidget()
            h = QHBoxLayout(self._mac_row)
            h.setContentsMargins(4, 2, 4, 2)
            h.setSpacing(10)
            self._mac_msg = QLabel()
            self._mac_btn = QPushButton(tx("Open System Settings"))
            self._mac_btn.setAutoDefault(False)
            self._mac_btn.clicked.connect(lambda _c=False: mac_wallpapers.open_settings())
            h.addWidget(self._mac_msg)
            h.addWidget(self._mac_btn)
            h.addStretch(1)
        if info:
            strip = _ThemeStrip(make, list(info))
        else:
            strip = QLabel(tx("No dynamic wallpapers found."))
            strip.setStyleSheet("color: gray")
            strip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            strip.cards, strip.show_key = [], lambda _key: None
        self._swap_strip(2, strip)

    def _mac_links(self):
        color = "#0a84ff" if self._night else "#007aff"
        links = [("remove", tx("Remove"))] if mac_wallpapers.ready(self._theme_key) else []
        return " \u00b7 ".join(f'<a href="{href}" style="color:{color};text-decoration:none">{text}</a>'
                               for href, text in links + [("add", tx("Add a wallpaper file\u2026"))])

    def _mac_row_update(self):
        """The line under the row: what to do about a wallpaper that isn't here yet, one
        being added from a file, or what went wrong."""
        st, text = mac_wallpapers.state, ""
        if st["s"] == "error":
            text = st["err"]
        elif st["s"] == "get" and not self._pack_cards(st["key"]):
            text = tx("Getting {name} ready…", name=st["name"])
        elif self._mac_wanted:
            text = self._mac_need(self._mac_wanted)
        self._mac_msg.setText(text)
        self._mac_btn.setVisible(bool(self._mac_wanted) and st["s"] == "")
        self._mac_row.setVisible(bool(text) and self.theme_tabs.value() == "mac")

    def _mac_need(self, key):
        """What to do about one that isn't here: "Tahoe Evening and Night aren't on this Mac yet\u2026\""""
        names, whole = mac_wallpapers.missing(key), mac_wallpapers.name_of(key)
        if not names:                   # all here, just not finished arriving
            return tx("Getting {name} ready…", name=whole)
        names = names[:1] + [n[len(whole):].strip() if n.startswith(whole + " ") else n for n in names[1:]]
        what = ", ".join(names[:-1]) + f" {tx('and')} " + names[-1] if len(names) > 1 else names[0]
        if len(names) > 1:
            return tx("{names} aren't on this Mac yet. Choose each once in System Settings → Wallpaper.", names=what)
        return tx("{names} isn't on this Mac yet. Choose it once in System Settings → Wallpaper.", names=what)

    def _get_mac(self, key):
        """A wallpaper not used before was clicked: make its theme, or say how to get it."""
        if mac_wallpapers.busy():
            return
        mac_wallpapers.forget_error()
        self._mac_from = self._theme_key
        self._mac_wanted = None if mac_wallpapers.start(key) else key
        self._mac_timer.start(1500 if self._mac_wanted else 150)
        self._mac_tick()

    def _mac_tick(self):
        if self._mac_wanted and not mac_wallpapers.busy() and self.isVisible() \
                and mac_wallpapers.start(self._mac_wanted):         # it's here now
            self._mac_wanted = None
            self._mac_timer.start(150)
        if not mac_wallpapers.busy():
            if not (self._mac_wanted and self.isVisible()):
                self._mac_timer.stop()
            for key in [k for k in themes.THEMES if mac_wallpapers.ready(k)]:
                if self.bg_source.findData(f"builtin:{key}") >= 0:
                    continue
                self._fill_sources()
                if self.bg_source.findData(f"builtin:{key}") < 0:
                    continue
                if self._pack_cards(key):
                    for card in self._pack_cards(key):
                        card.set_downloaded(background.builtin_file(key), background.scenes(key))
                else:                       # from a file
                    self._fill_mac()
                    self._theme_strips[2].show_key(key)
                if self._mac_from == self._theme_key:       # still where it was: pick the new one
                    self._pick_theme(key)
                self._mac_from = None
            self._show_credit()
        for card in self._pack_cards(mac_wallpapers.state["key"]):
            card.mac = True
            card.update()
        self._mac_row_update()

    def _add_wallpaper(self):
        if mac_wallpapers.busy():
            return
        path, _filter = QFileDialog.getOpenFileName(self, tx("Add a wallpaper file"), "", tx("Dynamic wallpapers (*.heic *.heif)"))
        if path:
            mac_wallpapers.forget_error()
            self._mac_wanted, self._mac_from = None, self._theme_key
            mac_wallpapers.add_file(path)
            self._mac_timer.start(150)
            self._mac_tick()

    # ── downloads (photo_packs) ─────────────────────────────────────
    def _pack_cards(self, key):
        return [c for c in self._theme_cards if c.key == key]

    def _get_pack(self, key):
        """A download's card was clicked: get it. None: it was canceled."""
        if key is not None:
            photo_packs.start(key)
        dlg = getattr(self, "_photo_window", None)
        if dlg is not None:
            dlg.tick()
            return
        self._pack_timer.start()
        self._pack_tick()

    def _pack_tick(self):
        """One in the row is on its way (the theme in use, after an update)."""
        dlg = getattr(self, "_photo_window", None)
        if not photo_packs.busy() and not (dlg is not None and dlg._timer.isActive()):
            self._pack_timer.stop()
        if dlg is None:
            cards = [c for c in self._theme_strips[0].cards if c.key != _MoreCard.key]
            if any((c.pack is None) != photo_packs.here(c.key) for c in cards if c.key in photo_packs.PHOTOS):
                self._photos_changed()
            for card in cards:
                card.update()
            if not photo_packs.busy():
                self._show_credit()

    def _remove_pack(self, key):
        """Delete a Mac wallpaper's copy, going back to the look before it (also in the saved
        settings, which may already use it)."""
        if not mac_wallpapers.ready(key) or not askUser(
                tx("Remove {name}? This deletes Elemental's copy. The original wallpaper stays.", name=themes.THEMES[key]["name"]), parent=self):
            return
        look = self._look_before or photo_packs.look_before()
        conf = get_config()
        saved = photo_packs.used_by(key, conf)
        if saved:
            back = photo_packs.look_before()
            conf.update({**get_saved_colors(), **back})     # not the theme's colors as My colors
            write_config(conf, clear_caches=False)
            self.cfg.update(back)
        self._pick_theme(look["heatmap_theme"])
        self.bg_source.setCurrentIndex(max(0, self.bg_source.findData(look["background_source"])))
        self.chk_bg_enabled.setChecked(bool(look["background_enabled"]))
        self.bg_source.removeItem(self.bg_source.findData(f"builtin:{key}"))
        self._look_before = None
        self._rot_chosen = [k for k in self._rot_chosen if k != key]
        mac_wallpapers.remove(key)
        self._fill_mac()
        self._show_credit()
        if saved:
            _rotation_redraw()
            background._redraw_toolbar()
            review_pill.refresh()

    def _rotation_row(self, parent=None):
        """Rotate themes: when (Off / every few days / each time Anki opens) and which themes."""
        v = QVBoxLayout()
        v.setSpacing(6)
        v.setContentsMargins(0, 4, 0, 0)
        line = QFrame(parent)
        line.setFrameShape(QFrame.Shape.HLine)
        line.setObjectName("hmRule")
        v.addWidget(line)
        c = theme_rotation._cfg(self.cfg)
        self._rot_mode_val = c["theme_rotation"] if c["theme_rotation"] in theme_rotation.MODES else "off"
        self._rot_pool_val = c["theme_rotation_pool"] if c["theme_rotation_pool"] in ("photo", "all", "chosen") else "photo"
        self._rot_chosen = [k for k in themes.THEMES if k in set(c["theme_rotation_themes"] or []) and theme_rotation._here(k)]
        self._rot_away = [k for k in c["theme_rotation_themes"] or [] if k not in self._rot_chosen and photo_packs.usable(k)]   # chosen on another device, not on this one

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        grid.addWidget(QLabel(f"<b>{tx('Rotate themes')}</b>", parent), 0, 0)
        self.rot_mode = _Segmented([(tx("Off"), "off"), (tx("Every day"), "days"), (tx("Each time Anki opens"), "launch")],
                                   self._rot_mode_val, parent)
        grid.addWidget(self.rot_mode, 0, 1, Qt.AlignmentFlag.AlignLeft)

        self.rot_days_row = QWidget(parent)
        dr = QHBoxLayout(self.rot_days_row)
        dr.setContentsMargins(4, 0, 0, 0)
        dr.setSpacing(0)
        # a stepper: − [3 days] +, the number can be typed too
        self.rot_days = QSpinBox()
        self.rot_days.setObjectName("hmStepVal")
        self.rot_days.setRange(1, 60)
        self.rot_days.setValue(int(c["theme_rotation_days"]))
        self.rot_days.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.rot_days.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rot_days.setFixedSize(62, _Segmented.HEIGHT)
        self.rot_days_less, self.rot_days_more = QPushButton("\u2212"), QPushButton("+")
        for b, pos, step in ((self.rot_days_less, "first", -1), (self.rot_days_more, "last", 1)):
            b.setProperty("hmSeg", pos)
            b.setProperty("hmStep", True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setFixedSize(28, _Segmented.HEIGHT)
            b.setAutoDefault(False)
            b.setAutoRepeat(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, st=step: self.rot_days.setValue(self.rot_days.value() + st))
        dr.addWidget(self.rot_days_less)
        dr.addWidget(self.rot_days)
        dr.addWidget(self.rot_days_more)
        grid.addWidget(self.rot_days_row, 0, 2, Qt.AlignmentFlag.AlignLeft)

        self.rot_pool_label = QLabel(tx("Themes"), parent)
        self.rot_pool = _Segmented([(tx("Photo themes"), "photo"), (tx("All themes"), "all"), (tx("Chosen"), "chosen")],
                                   self._rot_pool_val, parent)
        grid.addWidget(self.rot_pool_label, 1, 0, Qt.AlignmentFlag.AlignRight)
        grid.addWidget(self.rot_pool, 1, 1, 1, 2, Qt.AlignmentFlag.AlignLeft)
        grid.setColumnStretch(3, 1)
        v.addLayout(grid)
        self.rot_note = QLabel()
        self.rot_note.setStyleSheet("color: gray")
        self.rot_note.linkActivated.connect(lambda _href: self._more_photos())
        v.addWidget(self.rot_note)
        self._rot_start = (self._rot_mode_val, self.rot_days.value(), self._rot_pool_val,
                           tuple(self._rot_chosen), self._theme_key)

        def labels():
            n = self.rot_days.value()
            self.rot_days.setSuffix(tx(" day") if n == 1 else tx(" days"))
            self.rot_days_less.setEnabled(n > self.rot_days.minimum())
            self.rot_days_more.setEnabled(n < self.rot_days.maximum())
            self.rot_mode.set_label("days", tx("Every day") if n == 1 else tx("Every {n} days", n=n))
            self.rot_pool.set_label("chosen", tx("Chosen ({n})", n=len(self._rot_chosen)) if self._rot_chosen else tx("Choose…"))
            few = self._rot_mode_val != "off" and self._rot_pool_val == "photo" and \
                sum(bool(t.get("photo")) and theme_rotation._here(k) for k, t in themes.THEMES.items()) < 2
            link = "#0a84ff" if self._night else "#007aff"
            self.rot_note.setText(f'{tx("You only have one photo theme.")} <a href="more" style="color:{link};text-decoration:none">{tx("Get more")}</a>')
            self.rot_note.setVisible(few)
        self._rot_labels = labels

        def shown():
            self.rot_days_row.setVisible(self._rot_mode_val == "days")
            on = self._rot_mode_val != "off"
            self.rot_pool_label.setVisible(on)
            self.rot_pool.setVisible(on)

        def mode_picked(val):
            self._rot_mode_val = val
            shown()
            labels()

        def pool_picked(val):
            if val == "chosen":
                dlg = _RotationPicker(self, self._rot_chosen or
                                      [k for k, t in themes.THEMES.items() if t.get("photo") and theme_rotation._here(k)], self._night)
                if dlg.exec():
                    self._rot_chosen = list(dlg.chosen)
                elif not self._rot_chosen:          # nothing chosen yet: stay where it was
                    self.rot_pool.set_value(self._rot_pool_val)
                    return
            self._rot_pool_val = val
            labels()

        self.rot_mode.picked.connect(mode_picked)
        self.rot_pool.picked.connect(pool_picked)
        self.rot_days.valueChanged.connect(lambda *_a: labels())
        labels()
        shown()
        return v

    def _colors_fold(self, colors_group):
        wrap = QWidget()
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(0)
        btn = QToolButton()
        btn.setObjectName("hmFold")
        btn.setCheckable(True)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        btn.setArrowType(Qt.ArrowType.RightArrow)
        btn.setText(tx("Customize colors"))
        btn.setToolTip(tx("Change any color. Changing one switches the theme to My colors."))
        v.addWidget(btn)
        v.addWidget(colors_group)
        colors_group.setVisible(False)

        def fold(on):
            colors_group.setVisible(on)
            btn.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        btn.toggled.connect(fold)
        # typing or picking a color makes it your own
        for key, inp in self.color_inputs.items():
            inp.textEdited.connect(lambda *_a: self._colors_edited())
        self._colors_fold_btn = btn
        return wrap

    def _pick_theme(self, key):
        if photo_packs.removable(key) and not photo_packs.removable(self._theme_key):
            self._look_before = {"heatmap_theme": self._theme_key, "background_source": self.bg_source.currentData(),
                                 "background_enabled": self.chk_bg_enabled.isChecked()}
        self._theme_key = key
        if hasattr(self, "_show_credit"):
            self._show_credit()
        if getattr(self, "_mac_wanted", None):      # picked something else instead
            self._mac_wanted = None
            self._mac_row_update()
        for card in self._theme_cards:
            card.set_selected(card.key == key)
        self._mark_window()
        vals = self._saved_colors if key == themes.CUSTOM else themes.colors(key, self._night)
        for k, inp in self.color_inputs.items():
            if k in vals and inp.text() != vals[k]:
                inp.setText(vals[k])
                self.on_color_hex_changed(k, vals[k])
        stem = themes.photo(key)
        if stem and background.builtin_file(stem):
            # a photo theme brings its photo: shown on the Background page, saved with Save
            self.bg_source.setCurrentIndex(max(0, self.bg_source.findData(f"builtin:{stem}")))
            self.chk_bg_enabled.setChecked(True)
            self._mark_window()

    def _colors_edited(self):
        """A color was changed by hand: the theme becomes My colors, starting from what's shown."""
        if self._theme_key != themes.CUSTOM:
            self._theme_key = themes.CUSTOM
            for card in self._theme_cards:
                card.set_selected(card.key == themes.CUSTOM)
        mine = {k: inp.text() for k, inp in self.color_inputs.items() if QColor.isValidColor(inp.text())}
        for card in self._theme_cards:
            if card.key == themes.CUSTOM:
                card.set_colors({**self._saved_colors, **mine})

    def create_general_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()

        heatmap_group = _group("Heatmap settings")
        hm_layout = QVBoxLayout()

        combo_layout = QHBoxLayout()
        combo_layout.addWidget(QLabel(tx("Default mode:")))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem(tx("Activity volume"), "volume")
        self.mode_combo.addItem(tx("Retention rate"), "retention")
        self.mode_combo.addItem(tx("Review speed"), "score")
        self.mode_combo.addItem(tx("Time studied"), "time")
        self.mode_combo.addItem(tx("New cards"), "new_cards")
        self.mode_combo.addItem(tx("Focus"), "focus")
        self.mode_combo.addItem(tx("Journal"), "journal")
        # every view is listed, so saving never resets the one you last picked
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(self.cfg.get('display_mode', 'volume'))))
        combo_layout.addWidget(self.mode_combo)
        combo_layout.addStretch()
        hm_layout.addLayout(combo_layout)

        avg_layout = QHBoxLayout()
        avg_layout.addWidget(QLabel(tx("Average period:")))
        self.avg_combo = QComboBox()
        self.avg_combo.addItem(tx("Past week"), "week")
        self.avg_combo.addItem(tx("Past month"), "month")
        self.avg_combo.addItem(tx("Past year"), "year")
        self.avg_combo.addItem(tx("All time"), "all")
        self.avg_combo.addItem(tx("Since a date"), "custom")
        current_avg = self.cfg.get('avg_period', 'year')
        avg_idx = {"week": 0, "month": 1, "year": 2, "all": 3, "custom": 4}.get(current_avg, 2)
        self.avg_combo.setCurrentIndex(avg_idx)
        avg_layout.addWidget(self.avg_combo)
        self.avg_start = QDateEdit(heatmap_group)
        self.avg_start.setCalendarPopup(True)
        self.avg_start.setDisplayFormat({"en": "MMM d, yyyy", "de": "dd.MM.yyyy", "zh": "yyyy-MM-dd"}.get(lang.code, "dd/MM/yyyy"))
        self.avg_start.setMaximumDate(QDate.currentDate())
        start = _avg_start(self.cfg, date.today())
        self.avg_start.setDate(QDate(start.year, start.month, start.day))
        avg_layout.addWidget(self.avg_start)
        self.avg_combo.currentIndexChanged.connect(
            lambda *_a: self.avg_start.setVisible(self.avg_combo.currentData() == "custom"))
        self.avg_start.setVisible(current_avg == "custom")
        avg_layout.addStretch()
        hm_layout.addLayout(avg_layout)

        weeks_layout = QHBoxLayout()
        weeks_lbl = QLabel(tx("Weeks ahead:"))
        weeks_layout.addWidget(weeks_lbl)
        self.weeks_ahead_spin = QSpinBox()
        self.weeks_ahead_spin.setRange(0, 52)
        self.weeks_ahead_spin.setValue(_weeks_ahead(self.cfg))
        self.weeks_ahead_spin.setSuffix(tx(" wks"))
        self.weeks_ahead_spin.setFixedWidth(75)
        weeks_layout.addWidget(self.weeks_ahead_spin)
        weeks_layout.addStretch()
        hm_layout.addLayout(weeks_layout)
        wstart_layout = QHBoxLayout()
        wstart_layout.addWidget(QLabel(tx("Week starts on:")))
        self.week_start_combo = QComboBox()
        self.week_start_combo.addItem(tx("Sunday"), "sun")
        self.week_start_combo.addItem(tx("Monday"), "mon")
        self.week_start_combo.setCurrentIndex(1 if self.cfg.get("week_start") == "mon" else 0)
        wstart_layout.addWidget(self.week_start_combo)
        wstart_layout.addStretch()
        hm_layout.addLayout(wstart_layout)
        self.chk_sep_months = QCheckBox(tx("Separate months"))
        self.chk_sep_months.setChecked(bool(self.cfg.get("separate_months", False)))
        hm_layout.addWidget(self.chk_sep_months)
        self.chk_forecast_shading = QCheckBox(tx("Shade forecast by cards due"))
        self.chk_forecast_shading.setChecked(bool(self.cfg.get("forecast_shading", False)))
        _ThemeCard.shade = self.chk_forecast_shading.isChecked()

        def shading(on):
            _ThemeCard.shade = on or getattr(self, "fc_mode_combo", None) is None or \
                self.fc_mode_combo.currentData() != "fsrs"
            for card in getattr(self, "_theme_cards", ()):
                card.update()
        self.chk_forecast_shading.toggled.connect(shading)
        hm_layout.addWidget(self.chk_forecast_shading)

        heatmap_group.setLayout(hm_layout)
        layout.addWidget(heatmap_group)

        stats_group = _group("Stats bar")
        stats_layout = QVBoxLayout()

        self.chk_show_stats_bar = QCheckBox(tx("Show stats bar"))
        self.chk_show_stats_bar.setToolTip(tx("Toggle visibility of the stats numerics row (DUE, DONE, SPEED, etc.) above the heatmap."))
        self.chk_show_stats_bar.setChecked(self.cfg.get("show_stats_bar", True))
        stats_layout.addWidget(self.chk_show_stats_bar)

        streak_layout = QHBoxLayout()
        streak_layout.addWidget(QLabel(tx("Streak section displays:")))
        self.streak_combo = QComboBox()
        self.streak_combo.addItem(tx("Current streak"), "streak")
        self.streak_combo.addItem(tx("% days studied (past week)"), "pct_week")
        self.streak_combo.addItem(tx("% days studied (past month)"), "pct_month")
        current_streak = self.cfg.get('streak_display', 'streak')
        streak_idx = {"streak": 0, "pct_week": 1, "pct_month": 2}.get(current_streak, 0)
        self.streak_combo.setCurrentIndex(streak_idx)
        streak_layout.addWidget(self.streak_combo)
        streak_layout.addStretch()
        stats_layout.addLayout(streak_layout)

        stats_group.setLayout(stats_layout)
        layout.addWidget(stats_group)

        threshold_group = _group("Thresholds")
        th_layout = QVBoxLayout()

        ret_layout = QHBoxLayout()
        ret_layout.addWidget(QLabel(tx("Retention range (%):")))
        self.ret_min_input = QSpinBox()
        self.ret_min_input.setRange(0, 100)
        self.ret_min_input.setValue(int(self.cfg.get('retention_min', 75)))
        ret_layout.addWidget(self.ret_min_input)
        ret_layout.addWidget(QLabel("-"))
        self.ret_max_input = QSpinBox()
        self.ret_max_input.setRange(0, 100)
        self.ret_max_input.setValue(int(self.cfg.get('retention_max', 95)))
        ret_layout.addWidget(self.ret_max_input)
        ret_layout.addStretch()
        th_layout.addLayout(ret_layout)

        self.chk_exclude_new_retention = QCheckBox(tx("Count only graduated cards in retention"))
        self.chk_exclude_new_retention.setToolTip(tx("Leaves cards out of your retention until they graduate from their learning steps."))
        self.chk_exclude_new_retention.setChecked(self.cfg.get("exclude_new_cards_from_retention", False))
        th_layout.addWidget(self.chk_exclude_new_retention)

        speed_layout = QHBoxLayout()
        speed_layout.addWidget(QLabel(tx("Speed range (sec):")))
        self.speed_min_input = QDoubleSpinBox()
        self.speed_min_input.setRange(0.1, 60.0)
        self.speed_min_input.setSingleStep(0.5)
        self.speed_min_input.setValue(float(self.cfg.get('speed_min', 3.0)))
        speed_layout.addWidget(self.speed_min_input)
        speed_layout.addWidget(QLabel("-"))
        self.speed_max_input = QDoubleSpinBox()
        self.speed_max_input.setRange(0.1, 60.0)
        self.speed_max_input.setSingleStep(0.5)
        self.speed_max_input.setValue(float(self.cfg.get('speed_max', 15.0)))
        speed_layout.addWidget(self.speed_max_input)
        speed_layout.addStretch()
        th_layout.addLayout(speed_layout)

        # --- Idle card exclusion ---
        idle_row = QHBoxLayout()
        self.chk_exclude_idle = QCheckBox(tx("Exclude idle cards from time stats (idled >"))
        self.chk_exclude_idle.setToolTip(
            tx("When enabled, reviews where you spent more than the threshold (e.g. walked away) "
            "are dropped from every time-based figure — the Time/Card average, the total study "
            "time, and the time heatmap and time graphs — so idle time doesn't skew them. "
            "Review counts and retention are unaffected.")
        )
        self.chk_exclude_idle.setChecked(self.cfg.get("exclude_idle_cards", True))
        idle_row.addWidget(self.chk_exclude_idle)
        self.idle_threshold_spin = QSpinBox()
        self.idle_threshold_spin.setRange(5, 600)
        self.idle_threshold_spin.setSuffix(tx(" sec)"))
        self.idle_threshold_spin.setValue(int(self.cfg.get("idle_threshold_secs", 60)))
        self.idle_threshold_spin.setEnabled(self.chk_exclude_idle.isChecked())
        self.chk_exclude_idle.toggled.connect(self.idle_threshold_spin.setEnabled)
        idle_row.addWidget(self.idle_threshold_spin)
        idle_row.addStretch()
        th_layout.addLayout(idle_row)

        threshold_group.setLayout(th_layout)
        layout.addWidget(threshold_group)

        # Deck Filter Settings
        filter_group = _group("Deck filter")
        filter_layout = QVBoxLayout()

        # Overview settings
        self.chk_show_overview = QCheckBox(tx("Show heatmap on overview screen"))
        self.chk_show_overview.setToolTip(tx("Display the heatmap on the screen before studying a deck."))
        self.chk_show_overview.setChecked(self.cfg.get("show_overview_heatmap", True))
        filter_layout.addWidget(self.chk_show_overview)

        self.chk_overview_filter = QCheckBox(tx("Filter to current deck on overview"))
        self.chk_overview_filter.setToolTip(tx("When enabled, only shows reviews from the selected deck and its sub-decks."))
        self.chk_overview_filter.setChecked(self.cfg.get("overview_filter_current_deck", True))
        filter_layout.addWidget(self.chk_overview_filter)

        self.chk_show_overview.toggled.connect(self.chk_overview_filter.setEnabled)
        self.chk_overview_filter.setEnabled(self.chk_show_overview.isChecked())

        filter_layout.addSpacing(10)

        self.chk_deck_filter = QCheckBox(tx("Enable deck filtering on main heatmap"))
        self.chk_deck_filter.setToolTip(tx("Filter the main deck browser heatmap to only show selected decks."))
        self.chk_deck_filter.setChecked(self.cfg.get("heatmap_deck_filter_enabled", False))
        filter_layout.addWidget(self.chk_deck_filter)

        deck_names = {d_id: d_name for d_id, d_name, _is_filt in sorted(self._decks_list(), key=lambda d: d[1])}
        filtered_decks = set(self.cfg.get("heatmap_filtered_decks", []))
        self._heatmap_deck_names = deck_names
        self._heatmap_deck_selected = set(deck_names) if not filtered_decks else (filtered_decks & set(deck_names))

        filter_group.setLayout(filter_layout)
        layout.addWidget(filter_group)

        # Retention Deck Scope — retention % from a specific deck, other stats from all
        ret_scope_group = _group("Retention deck scope")
        ret_scope_layout = QVBoxLayout()

        self.chk_retention_scope = QCheckBox(tx("Calculate retention from specific decks only"))
        self.chk_retention_scope.setToolTip(
            tx("When enabled, the retention percentage is calculated only from the decks "
            "selected below (and their sub-decks). Reviews, study time, and new-card counts "
            "still reflect all of your studying — only the retention line is scoped."))
        self.chk_retention_scope.setChecked(self.cfg.get("retention_deck_scope_enabled", False))
        ret_scope_layout.addWidget(self.chk_retention_scope)

        scoped_decks = set(self.cfg.get("retention_scope_decks", []))
        self._retention_deck_selected = scoped_decks & set(deck_names)

        ret_scope_group.setLayout(ret_scope_layout)
        layout.addWidget(ret_scope_group)

        layout.addStretch()
        widget.setLayout(layout)
        return widget

    def create_reminders_tab(self):
        """Reminders: the pill under your decks that rolls through these, in this order.
        Only with the modern deck theme (it looks out of place on Anki's own deck list)."""
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        off = QLabel(tx("Needs the modern deck theme, above."))
        off.setObjectName("hmPageSub")
        off.setContentsMargins(6, 2, 0, 0)
        outer.addWidget(off)
        body = QWidget()
        body.setObjectName("hmCardBody")
        outer.addWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(4)

        def check(key, text, tip=""):
            c = QCheckBox(text)
            c.setChecked(self.cfg.get(key, True))
            if tip:
                c.setToolTip(tip)
            v.addWidget(c)
            return c

        self.notice_more = {}
        self.notice_more["notice_sync"] = check("notice_sync", tx("Cards not synced yet, and when you last synced"))
        self.chk_time_pill.setToolTip(tx("How long today's cards will take. It needs Time left (Time & focus)."))
        v.addWidget(self.chk_time_pill)
        self.chk_time_pill.setEnabled(self.chk_time_enabled.isChecked())
        self.chk_time_enabled.toggled.connect(self.chk_time_pill.setEnabled)

        self.notice_more["notice_milestone"] = check("notice_milestone", tx("Streak milestones, on the day you reach them"))
        self.chk_exam_countdown = check("exam_countdown", tx("Your next exam"))
        ahead_row = QHBoxLayout()
        ahead_row.setContentsMargins(22, 0, 0, 2)
        ahead_row.addWidget(QLabel(tx("Show it from")))
        self.exam_countdown_days = QSpinBox()
        self.exam_countdown_days.setRange(1, 120)
        self.exam_countdown_days.setSuffix(tx(" days before"))
        self.exam_countdown_days.setValue(int(self.cfg.get("exam_countdown_days", 14) or 14))
        ahead_row.addWidget(self.exam_countdown_days)
        ahead_row.addStretch()
        v.addLayout(ahead_row)
        self.exam_countdown_days.setEnabled(self.chk_exam_countdown.isChecked())
        self.chk_exam_countdown.toggled.connect(self.exam_countdown_days.setEnabled)

        self.chk_notice_backlog = check("notice_backlog", tx("Overdue cards"), tx("When 20 or more review cards are past their due date."))
        self.notice_more["notice_learning"] = check("notice_learning", tx("Learning cards still coming back today"),
                                                    tx("Once nothing else is due."))
        self.chk_notice_tomorrow = check("notice_tomorrow", tx("Tomorrow's reviews, in the evening"))
        self.chk_notice_streak = check("notice_streak", tx("Your streak, in the evening if you haven't studied"))
        self.notice_more["notice_last_week"] = check("notice_last_week", tx("Last week, on Mondays"))
        self.notice_more["notice_this_week"] = check("notice_this_week", tx("This week against last week"),
                                                     tx("From Wednesday, when it's 15% or more above or below."))
        outer.addStretch()

        def modern(on):
            body.setEnabled(on)
            off.setVisible(not on)
        self.chk_modern.toggled.connect(modern)
        modern(self.chk_modern.isChecked())
        return w

    def create_appearance_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()

        heatmap_group = _group("Heatmap")
        hm_layout = QVBoxLayout()

        self.chk_glass = QCheckBox(tx("Enable glass effect"))
        self.chk_glass.setChecked(self.cfg.get("enable_glass", True))
        hm_layout.addWidget(self.chk_glass)

        shape_row = QHBoxLayout()
        shape_row.addWidget(QLabel(tx("Cell shape:")))
        self.cell_shape_combo = QComboBox()
        self.cell_shape_combo.addItem(tx("Square"), "square")
        self.cell_shape_combo.addItem(tx("Rounded"), "rounded")
        self.cell_shape_combo.addItem(tx("Circle"), "circle")
        self.cell_shape_combo.setCurrentIndex(max(0, self.cell_shape_combo.findData(_cell_shape(self.cfg))))
        shape_row.addWidget(self.cell_shape_combo)
        shape_row.addStretch()
        hm_layout.addLayout(shape_row)

        hw_row = QHBoxLayout()
        hw_row.addWidget(QLabel(tx("Width:")))
        self.heatmap_width_slider = QSlider(Qt.Orientation.Horizontal)
        self.heatmap_width_slider.setRange(540, 900)
        self.heatmap_width_slider.setSingleStep(10)
        self.heatmap_width_slider.setPageStep(20)
        self.heatmap_width_slider.setValue(int(self.cfg.get("heatmap_width", 540) or 540))
        hw_row.addWidget(self.heatmap_width_slider)
        hw_label = QLabel(f"{self.heatmap_width_slider.value()}px")
        hw_label.setFixedWidth(45)
        hw_row.addWidget(hw_label)
        self.heatmap_width_slider.valueChanged.connect(lambda v: hw_label.setText(f"{v}px"))
        hm_layout.addLayout(hw_row)

        anim_row = QHBoxLayout()
        anim_row.addWidget(QLabel(tx("Animations:")))
        self.animations_combo = QComboBox()
        self.animations_combo.addItem(tx("Follow system"), "system")
        self.animations_combo.addItem(tx("Always"), "on")
        self.animations_combo.addItem(tx("Off"), "off")
        self.animations_combo.setToolTip(tx("Follow system: off when your computer is set to reduce motion."))
        self.animations_combo.setCurrentIndex(max(0, self.animations_combo.findData(self.cfg.get("animations", "system"))))
        anim_row.addWidget(self.animations_combo)
        anim_row.addStretch()
        hm_layout.addLayout(anim_row)

        from . import card_milestones as _cm
        from .settings_layout import StepPills
        self.chk_card_milestones = QCheckBox(tx("Cards reviewed today"))
        self.chk_card_milestones.setChecked(bool(self.cfg.get("card_milestones", True)))
        hm_layout.addWidget(self.chk_card_milestones)
        self.milestone_pills = StepPills(_cm.count_steps(self.cfg), 1, 100000)
        self.milestone_pills.setToolTip(tx("Card counts that get a notification."))

        self.chk_deck_progress = QCheckBox(tx("Deck progress"))
        self.chk_deck_progress.setChecked(bool(self.cfg.get("deck_progress", True)))
        hm_layout.addWidget(self.chk_deck_progress)
        self.progress_pills = StepPills(_cm.prog_steps(self.cfg), 1, 99, "%")
        self.progress_pills.setToolTip(tx("Shares of today's cards in a deck that get a notification."))

        self.chk_best_notify = QCheckBox(tx("New best day"))
        self.chk_best_notify.setChecked(_cm._best_on(self.cfg, "best_day_notify"))
        self.chk_session_wrap = QCheckBox(tx("Session summary"))
        self.chk_session_wrap.setChecked(bool(self.cfg.get("session_wrap", True)))
        self.chk_best_mark = QCheckBox(tx("Mark new best days"))
        self.chk_best_mark.setChecked(_cm._best_on(self.cfg, "best_day_mark"))

        self.chk_streak_marks = QCheckBox(tx("Mark streak milestones"))
        self.chk_streak_marks.setToolTip(tx("A gold glow on the heatmap every 100 days of a streak and each full year."))
        self.chk_streak_marks.setChecked(bool(self.cfg.get("streak_marks", True)))
        hm_layout.addWidget(self.chk_streak_marks)

        self.chk_low_power = QCheckBox(tx("Low-power mode"))
        self.chk_low_power.setToolTip(tx("For slower computers: no blur and no animations."))
        self._low_power_auto = lowpower.chosen(self.cfg.get("low_power")) if self.cfg.get("low_power") is None else None
        self.chk_low_power.setChecked(lowpower.chosen(self.cfg.get("low_power")))
        hm_layout.addWidget(self.chk_low_power)
        self.chk_low_power.toggled.connect(lambda on: self.animations_combo.setEnabled(not on))
        self.animations_combo.setEnabled(not self.chk_low_power.isChecked())

        slider_layout = QHBoxLayout()
        slider_layout.addWidget(QLabel(tx("Glass opacity:")))
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        current_opacity = int(self.cfg.get('glass_opacity', 0.4) * 100)
        self.opacity_slider.setValue(current_opacity)
        self.opacity_slider.valueChanged.connect(self.update_opacity_label)
        self.opacity_label = QLabel(f"{current_opacity}%")
        self.opacity_label.setFixedWidth(35)
        slider_layout.addWidget(self.opacity_slider)
        slider_layout.addWidget(self.opacity_label)
        hm_layout.addLayout(slider_layout)

        blur_layout = QHBoxLayout()
        blur_layout.addWidget(QLabel(tx("Glass blur:")))
        self.blur_slider = QSlider(Qt.Orientation.Horizontal)
        self.blur_slider.setRange(0, lowpower.GLASS_BLUR_MAX)
        self.blur_slider.setValue(lowpower.glass_blur(self.cfg))
        self.blur_label = QLabel()
        self.blur_label.setFixedWidth(35)
        show_blur = lambda v: self.blur_label.setText(f"{v} px" if v else tx("None"))
        self.blur_slider.valueChanged.connect(show_blur)
        show_blur(self.blur_slider.value())
        blur_layout.addWidget(self.blur_slider)
        blur_layout.addWidget(self.blur_label)
        hm_layout.addLayout(blur_layout)
        # low-power mode takes all blur away
        self.chk_low_power.toggled.connect(lambda on: self.blur_slider.setEnabled(not on))
        self.blur_slider.setEnabled(not self.chk_low_power.isChecked())

        self.chk_replace = QCheckBox(tx("Hide Anki default stats"))
        self.chk_replace.setToolTip(tx("Hides the default 'Studied X cards in Y minutes' message."))
        self.chk_replace.setChecked(self.cfg.get("replace_stats", True))
        hm_layout.addWidget(self.chk_replace)

        hm_layout.addSpacing(10)

        # Colors: Glow only (days placed by rank, quiet to busy); it can be flipped
        self.chk_glow_invert = QCheckBox(tx("Invert glow"))
        self.chk_glow_invert.setChecked(_glow_inverted(self.cfg))
        hm_layout.addWidget(self.chk_glow_invert)

        glow_layout = QHBoxLayout()
        glow_layout.addWidget(QLabel(tx("Glow contrast:")))
        self.glow_slider = QSlider(Qt.Orientation.Horizontal)
        self.glow_slider.setRange(0, 100)
        self.glow_slider.setValue(int(round(float(self.cfg.get('glow_contrast', themes.GLOW_CONTRAST)) * 100)))
        self.glow_label = QLabel(f"{self.glow_slider.value()}%")
        self.glow_label.setFixedWidth(35)
        self.glow_slider.valueChanged.connect(lambda v: self.glow_label.setText(f"{v}%"))
        glow_layout.addWidget(self.glow_slider)
        glow_layout.addWidget(self.glow_label)
        hm_layout.addLayout(glow_layout)

        heatmap_group.setLayout(hm_layout)
        layout.addWidget(heatmap_group)

        deck_group = _group("Deck browser")
        deck_layout = QVBoxLayout()

        self.chk_modern = QCheckBox(tx("Enable modern deck theme"))
        self.chk_modern.setChecked(self.cfg.get("modern_deck_theme", True))
        deck_layout.addWidget(self.chk_modern)

        # Home layout (its own card on the Deck list page)
        # Elemental's language: Anki's own, or one picked here (read when Anki starts)
        self.language_combo = QComboBox()
        self.language_combo.addItem(tx("Same as Anki"), "")
        self.language_combo.addItem("English", "en")
        for lang_code, lang_name in lang.LANGS.items():
            self.language_combo.addItem(lang_name, lang_code)
        self.language_combo.setCurrentIndex(max(0, self.language_combo.findData(self.cfg.get("language") or "")))
        self.home_layout_combo = QComboBox()
        self.home_layout_combo.addItems([tx("Classic"), tx("Aether")])
        self.home_layout_combo.setCurrentIndex(1 if self.cfg.get("home_layout") in ("aether", "calm") else 0)
        self.chk_home_greet = QCheckBox(tx("Greeting above the decks"))
        self.chk_home_greet.setChecked(self.cfg.get("home_greeting", True))
        self.greet_name = QLineEdit(str(self.cfg.get("greeting_name", "") or ""))
        self.greet_name.setPlaceholderText(tx("Optional"))
        self.greet_name.setMaxLength(40)
        self.greet_name.setFixedWidth(180)
        self.chk_greet_line = QCheckBox(tx("Short messages under the greeting"))
        self.chk_greet_line.setChecked(bool(self.cfg.get("greeting_line", True)))

        sub_layout = QVBoxLayout()
        sub_layout.setContentsMargins(20, 0, 0, 0)

        self.chk_deck_glass = QCheckBox(tx("Liquid glass background"))
        self.chk_deck_glass.setChecked(self.cfg.get("enable_deck_glass", True))
        sub_layout.addWidget(self.chk_deck_glass)

        self.chk_ratio = QCheckBox(tx("Activity ratio ring"))
        self.chk_ratio.setChecked(self.cfg.get("show_deck_ratio", True))
        sub_layout.addWidget(self.chk_ratio)

        self.chk_count_pills = QCheckBox(tx("Count pills"))
        self.chk_count_pills.setChecked(self.cfg.get("deck_count_pills", True))
        sub_layout.addWidget(self.chk_count_pills)

        width_row = QHBoxLayout()
        width_row.addWidget(QLabel(tx("Width:")))
        self.deck_width_slider = QSlider(Qt.Orientation.Horizontal)
        self.deck_width_slider.setRange(400, 900)
        self.deck_width_slider.setValue(self.cfg.get("deck_list_width", 540))
        self.deck_width_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.deck_width_slider.setTickInterval(100)
        width_row.addWidget(self.deck_width_slider)
        self.deck_width_label = QLabel(f"{self.cfg.get('deck_list_width', 540)}px")
        self.deck_width_label.setFixedWidth(45)
        width_row.addWidget(self.deck_width_label)
        self.deck_width_slider.valueChanged.connect(lambda v: self.deck_width_label.setText(f"{v}px"))
        sub_layout.addLayout(width_row)

        deck_layout.addLayout(sub_layout)

        self.chk_home_dark = QCheckBox(tx("Always dark"))
        self.chk_home_dark.setChecked(self.cfg.get("home_always_dark", False))
        deck_layout.addWidget(self.chk_home_dark)

        self.chk_modern.toggled.connect(self.chk_deck_glass.setEnabled)
        self.chk_modern.toggled.connect(self.chk_ratio.setEnabled)
        self.chk_modern.toggled.connect(self.chk_count_pills.setEnabled)
        self.chk_modern.toggled.connect(self.deck_width_slider.setEnabled)
        self.chk_modern.toggled.connect(self.deck_width_label.setEnabled)
        self.chk_deck_glass.setEnabled(self.chk_modern.isChecked())
        self.chk_ratio.setEnabled(self.chk_modern.isChecked())
        self.chk_count_pills.setEnabled(self.chk_modern.isChecked())
        self.deck_width_slider.setEnabled(self.chk_modern.isChecked())
        self.deck_width_label.setEnabled(self.chk_modern.isChecked())

        deck_group.setLayout(deck_layout)
        layout.addWidget(deck_group)

        text_group = _group("Text")
        text_layout = QVBoxLayout()

        self.chk_monochrome = QCheckBox(tx("High contrast text (disable colors)"))
        self.chk_monochrome.setChecked(self.cfg.get("monochrome_text", False))
        text_layout.addWidget(self.chk_monochrome)

        self.chk_shadows = QCheckBox(tx("Enable text shadows"))
        self.chk_shadows.setChecked(self.cfg.get("enable_shadows", True))
        text_layout.addWidget(self.chk_shadows)

        text_group.setLayout(text_layout)
        layout.addWidget(text_group)

        # Colors Section
        colors_group = _group("Colors")
        colors_layout = QVBoxLayout()

        # Card Counts
        pill_colors = _group("Deck list")
        pc_layout = QGridLayout()
        pill_color_defs = [
            ("pill_new_color", tx("New:"), "#4a90e2"),
            ("pill_learn_color", tx("Learning:"), "#e74c3c"),
            ("pill_due_color", tx("Due:"), "#f1c40f"),
            ("filtered_deck_color", tx("Filtered decks:"), "#20b2aa"),
        ]
        for row, (key, label, default) in enumerate(pill_color_defs):
            pc_layout.addWidget(QLabel(label), row, 0)
            color_input = QLineEdit()
            color_input.setText(self.cfg.get(key, default))
            color_input.setFixedWidth(80)
            self.color_inputs[key] = color_input
            pc_layout.addWidget(color_input, row, 1)
            color_btn = QPushButton()
            color_btn.setFixedSize(24, 24)
            color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            color_btn.setStyleSheet(f"background-color: {self.cfg.get(key, default)}; border: 1px solid #bdc3c7; border-radius: 4px;")
            color_btn.clicked.connect(lambda checked, k=key: self.pick_graph_color(k))
            self.color_btns[key] = color_btn
            pc_layout.addWidget(color_btn, row, 2)
        pill_colors.setLayout(pc_layout)
        colors_layout.addWidget(pill_colors)

        # Heatmap Colors
        heatmap_colors = _group("Heatmap")
        hc_layout = QGridLayout()
        color_defs = [
            ("base_color", tx("Volume color:"), "#8e44ad"),
            ("today_color", tx("Today cell border:"), "#2ecc71"),
            ("forecast_color", tx("Forecast color:"), "#bdc3c7"),
            ("forecast_shade_color", tx("Forecast shading:"), "#20b2aa"),
            ("empty_color", tx("Empty cell (light):"), "#ebedf0"),
            ("empty_color_night", tx("Empty cell (dark):"), "#282c34"),
        ]
        for row, (key, label, default) in enumerate(color_defs):
            hc_layout.addWidget(QLabel(label), row, 0)
            color_input = QLineEdit()
            color_input.setText(self.cfg.get(key, default))
            color_input.setFixedWidth(80)
            color_input.setPlaceholderText("#RRGGBB")
            color_input.textChanged.connect(lambda t, k=key: self.on_color_hex_changed(k, t))
            self.color_inputs[key] = color_input
            hc_layout.addWidget(color_input, row, 1)
            color_btn = QPushButton()
            color_btn.setFixedSize(24, 24)
            color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            color_btn.setStyleSheet(f"background-color: {self.cfg.get(key, default)}; border: 1px solid #bdc3c7; border-radius: 4px;")
            color_btn.clicked.connect(lambda checked, k=key: self.pick_graph_color(k))
            self.color_btns[key] = color_btn
            hc_layout.addWidget(color_btn, row, 2)
        heatmap_colors.setLayout(hc_layout)
        colors_layout.addWidget(heatmap_colors)

        # Graph Colors
        graph_colors = _group("Graph lines")
        gc_layout = QGridLayout()
        graph_color_defs = [
            ("graph_reviews_color", tx("Reviews:"), "#3498db"),
            ("graph_time_color", tx("Time/Card:"), "#e67e22"),
            ("graph_time_studied_color", tx("Time studied:"), "#3498db"),
            ("graph_retention_color", tx("Retention:"), "#f1c40f"),
            ("graph_forecast_color", tx("Forecast:"), "#95a5a6"),
            ("fsrs_prediction_color", tx("FSRS forecast:"), "#9b59b6"),
        ]
        for row, (key, label, default) in enumerate(graph_color_defs):
            gc_layout.addWidget(QLabel(label), row, 0)
            color_input = QLineEdit()
            color_input.setText(self.cfg.get(key, default))
            color_input.setFixedWidth(80)
            color_input.setPlaceholderText("#RRGGBB")
            color_input.textChanged.connect(lambda t, k=key: self.on_color_hex_changed(k, t))
            self.color_inputs[key] = color_input
            gc_layout.addWidget(color_input, row, 1)
            color_btn = QPushButton()
            color_btn.setFixedSize(24, 24)
            color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            color_btn.setStyleSheet(f"background-color: {self.cfg.get(key, default)}; border: 1px solid #bdc3c7; border-radius: 4px;")
            color_btn.clicked.connect(lambda checked, k=key: self.pick_graph_color(k))
            self.color_btns[key] = color_btn
            gc_layout.addWidget(color_btn, row, 2)
        graph_colors.setLayout(gc_layout)
        colors_layout.addWidget(graph_colors)

        colors_group.setLayout(colors_layout)
        layout.addWidget(colors_group)

        # ── Custom Heatmap Modes ──────────────────────────────────────────────
        custom_modes_group = _group("Custom heatmap modes")
        cm_layout = QVBoxLayout()
        cm_layout.setSpacing(6)

        cm_top = QHBoxLayout()
        cm_note = QLabel(tx("Pick up to {n}. Volume is always on.", n=VIEWS_MAX))
        cm_note.setStyleSheet("color: gray;")
        cm_top.addWidget(cm_note)
        cm_top.addStretch()
        self.views_count = QLabel()
        self.views_count.setStyleSheet("color: gray;")
        cm_top.addWidget(self.views_count)
        cm_layout.addLayout(cm_top)

        chk_volume = QCheckBox(tx("Volume"))
        chk_volume.setChecked(True)
        chk_volume.setEnabled(False)
        chk_volume.setToolTip(tx("Always on"))
        cm_layout.addWidget(chk_volume)
        self.chk_show_ret_mode = QCheckBox(tx("Retention"))
        self.chk_show_ret_mode.setChecked(bool(self.cfg.get("show_mode_retention", True)))
        cm_layout.addWidget(self.chk_show_ret_mode)
        self.chk_show_speed_mode = QCheckBox(tx("Speed"))
        self.chk_show_speed_mode.setChecked(bool(self.cfg.get("show_mode_speed", True)))
        cm_layout.addWidget(self.chk_show_speed_mode)

        # ─ Time Studied mode ─
        time_header = QHBoxLayout()
        self.chk_show_time_mode = QCheckBox(tx("Time studied"))
        self.chk_show_time_mode.setChecked(bool(self.cfg.get("show_mode_time", True)))
        time_header.addWidget(self.chk_show_time_mode)
        time_header.addStretch()
        cm_layout.addLayout(time_header)

        time_detail = QHBoxLayout()
        time_detail.setContentsMargins(20, 0, 0, 0)
        time_detail.addWidget(QLabel(tx("Color:")))
        self.time_color_input = QLineEdit()
        self.time_color_input.setText(self.cfg.get("custom_time_color", "#e67e22"))
        self.time_color_input.setFixedWidth(80)
        self.time_color_input.textChanged.connect(lambda t: self.on_color_hex_changed("custom_time_color", t))
        self.color_inputs["custom_time_color"] = self.time_color_input
        time_detail.addWidget(self.time_color_input)
        time_color_btn = QPushButton()
        time_color_btn.setFixedSize(24, 24)
        time_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        time_color_btn.setStyleSheet(f"background-color: {self.cfg.get('custom_time_color','#e67e22')}; border:1px solid #bdc3c7; border-radius:4px;")
        time_color_btn.clicked.connect(lambda: self.pick_graph_color("custom_time_color"))
        self.color_btns["custom_time_color"] = time_color_btn
        time_detail.addWidget(time_color_btn)
        time_detail.addSpacing(12)
        time_detail.addWidget(QLabel(tx("Scale max (min):")))
        self.time_scale_spin = QSpinBox()
        self.time_scale_spin.setRange(0, 9999)
        self.time_scale_spin.setSpecialValueText(tx("Auto"))
        self.time_scale_spin.setValue(int(self.cfg.get("color_scale_max_time", 0)))
        self.time_scale_spin.setToolTip(tx("0 = auto (peak day sets the ceiling). Otherwise minutes studied = full color."))
        time_detail.addWidget(self.time_scale_spin)
        time_detail.addStretch()
        cm_layout.addLayout(time_detail)

        # ─ New Cards mode ─
        nc_header = QHBoxLayout()
        self.chk_show_nc_mode = QCheckBox(tx("New cards"))
        self.chk_show_nc_mode.setChecked(bool(self.cfg.get("show_mode_newcards", True)))
        nc_header.addWidget(self.chk_show_nc_mode)
        nc_header.addStretch()
        cm_layout.addLayout(nc_header)

        nc_detail = QHBoxLayout()
        nc_detail.setContentsMargins(20, 0, 0, 0)
        nc_detail.addWidget(QLabel(tx("Color:")))
        self.nc_color_input = QLineEdit()
        self.nc_color_input.setText(self.cfg.get("custom_newcards_color", "#27ae60"))
        self.nc_color_input.setFixedWidth(80)
        self.nc_color_input.textChanged.connect(lambda t: self.on_color_hex_changed("custom_newcards_color", t))
        self.color_inputs["custom_newcards_color"] = self.nc_color_input
        nc_detail.addWidget(self.nc_color_input)
        nc_color_btn = QPushButton()
        nc_color_btn.setFixedSize(24, 24)
        nc_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        nc_color_btn.setStyleSheet(f"background-color: {self.cfg.get('custom_newcards_color','#27ae60')}; border:1px solid #bdc3c7; border-radius:4px;")
        nc_color_btn.clicked.connect(lambda: self.pick_graph_color("custom_newcards_color"))
        self.color_btns["custom_newcards_color"] = nc_color_btn
        nc_detail.addWidget(nc_color_btn)
        nc_detail.addSpacing(12)
        nc_detail.addWidget(QLabel(tx("Scale max (cards):")))
        self.nc_scale_spin = QSpinBox()
        self.nc_scale_spin.setRange(0, 9999)
        self.nc_scale_spin.setSpecialValueText(tx("Auto"))
        self.nc_scale_spin.setValue(int(self.cfg.get("color_scale_max_newcards", 0)))
        self.nc_scale_spin.setToolTip(tx("0 = auto (peak day sets the ceiling). Otherwise N new cards = full color."))
        nc_detail.addWidget(self.nc_scale_spin)
        nc_detail.addStretch()
        cm_layout.addLayout(nc_detail)

        # ─ Focus mode ─
        self.chk_show_focus_mode = QCheckBox(tx("Focus"))
        self.chk_show_focus_mode.setToolTip(
            tx("Colors each day by the share of cards answered within one standard deviation\n"
            "of that card's usual time (each card has its own spread). A new card's first view\n"
            "gets two standard deviations of your new-card times, since you're reading it.\n"
            "Needs Time Left (Settings → Time Left)."))
        self.chk_show_focus_mode.setChecked(bool(self.cfg.get("show_mode_focus", True)))
        cm_layout.addWidget(self.chk_show_focus_mode)

        # ─ Journal mode ─
        self.chk_show_journal_mode = QCheckBox(tx("Journal"))
        self.chk_show_journal_mode.setChecked(bool(self.cfg.get("show_mode_journal", False)))
        cm_layout.addWidget(self.chk_show_journal_mode)
        j_detail = QHBoxLayout()
        j_detail.setContentsMargins(20, 0, 0, 0)
        j_detail.addWidget(QLabel(tx("Color:")))
        self.journal_color_input = QLineEdit()
        self.journal_color_input.setText(self.cfg.get("journal_color", "#1d9e75"))
        self.journal_color_input.setFixedWidth(80)
        self.journal_color_input.textChanged.connect(lambda t: self.on_color_hex_changed("journal_color", t))
        self.color_inputs["journal_color"] = self.journal_color_input
        j_detail.addWidget(self.journal_color_input)
        j_color_btn = QPushButton()
        j_color_btn.setFixedSize(24, 24)
        j_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        j_color_btn.setStyleSheet(f"background-color: {self.cfg.get('journal_color', '#1d9e75')}; border:1px solid #bdc3c7; border-radius:4px;")
        j_color_btn.clicked.connect(lambda: self.pick_graph_color("journal_color"))
        self.color_btns["journal_color"] = j_color_btn
        j_detail.addWidget(j_color_btn)
        j_detail.addStretch()
        cm_layout.addLayout(j_detail)
        j_scope = QHBoxLayout()
        j_scope.setContentsMargins(20, 0, 0, 0)
        j_scope.addWidget(QLabel(tx("Finished reviews and new cards in:")))
        self.journal_deck_combo = QComboBox()
        self.journal_deck_combo.addItem(tx("All decks"), 0)
        try:
            for d_id, d_name, is_filt in sorted(self._decks_list(), key=lambda d: d[1].lower()):
                if not is_filt:
                    self.journal_deck_combo.addItem(d_name.replace("::", " › "), d_id)
        except Exception:
            pass
        self.journal_deck_combo.setCurrentIndex(max(0, self.journal_deck_combo.findData(int(self.cfg.get("journal_deck", 0) or 0))))
        j_scope.addWidget(self.journal_deck_combo)
        j_scope.addStretch()
        cm_layout.addLayout(j_scope)

        # at most VIEWS_MAX views, Volume included: when full, the others can't be turned on
        self._view_checks = [self.chk_show_ret_mode, self.chk_show_speed_mode, self.chk_show_time_mode,
                             self.chk_show_nc_mode, self.chk_show_focus_mode, self.chk_show_journal_mode]

        def views_changed(*_a):
            n = 1 + sum(c.isChecked() for c in self._view_checks)
            self.views_count.setText(tx("{n} of {of}", n=n, of=VIEWS_MAX))
            for c in self._view_checks:
                full = n >= VIEWS_MAX and not c.isChecked()
                c.setEnabled(not full)
                c.setProperty("hmFullTip", full)
        # an older config with more on than fit: keep the first ones, as the heatmap does
        on = [c for c in self._view_checks if c.isChecked()]
        for c in on[VIEWS_MAX - 1:]:
            c.setChecked(False)
        for c in self._view_checks:
            c.toggled.connect(views_changed)
        views_changed()

        custom_modes_group.setLayout(cm_layout)
        layout.addWidget(custom_modes_group)

        widget.setLayout(layout)
        return widget

    def create_graphs_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()

        gb = _group("Graph panel")
        gl = QVBoxLayout()

        self.chk_show_graph = QCheckBox(tx("Show bottom graph panel"))
        self.chk_show_graph.setChecked(self.cfg.get("show_graph", True))
        gl.addWidget(self.chk_show_graph)

        gl.addWidget(QLabel(tx("Active metrics:")))

        metrics_layout = QVBoxLayout()
        metrics_layout.setContentsMargins(20, 0, 0, 0)

        self.chk_rev = QCheckBox(tx("Review count"))
        self.chk_time = QCheckBox(tx("Time/card"))
        self.chk_time_studied = QCheckBox(tx("Time studied"))
        self.chk_ret = QCheckBox(tx("Retention %"))
        self.chk_fut = QCheckBox(tx("Forecast"))

        active = self.cfg.get("active_graphs_v14", [])
        self.chk_rev.setChecked("reviews" in active)
        self.chk_time.setChecked("time_card" in active)
        self.chk_time_studied.setChecked("time_studied" in active)
        self.chk_ret.setChecked("retention" in active)
        self.chk_fut.setChecked("forecast" in active)

        self.chk_rev_rolling = QCheckBox(tx("Rolling average"))
        self.chk_rev_rolling.setChecked(self.cfg.get("reviews_rolling_avg", False))
        self.chk_rev_rolling.setEnabled(self.chk_rev.isChecked())
        self.chk_rev.toggled.connect(self.chk_rev_rolling.setEnabled)

        self.rev_rolling_period = QSpinBox()
        self.rev_rolling_period.setRange(2, 30)
        self.rev_rolling_period.setValue(self.cfg.get("reviews_rolling_avg_period", 7))
        self.rev_rolling_period.setSuffix(tx(" days"))
        self.rev_rolling_period.setEnabled(self.chk_rev.isChecked() and self.chk_rev_rolling.isChecked())
        self.chk_rev.toggled.connect(lambda on: self.rev_rolling_period.setEnabled(on and self.chk_rev_rolling.isChecked()))
        self.chk_rev_rolling.toggled.connect(lambda on: self.rev_rolling_period.setEnabled(on and self.chk_rev.isChecked()))

        rolling_row = QHBoxLayout()
        rolling_row.setContentsMargins(0, 0, 0, 0)
        rolling_row.addWidget(self.chk_rev_rolling)
        rolling_row.addWidget(self.rev_rolling_period)
        rolling_row.addStretch()

        rev_sub_layout = QVBoxLayout()
        rev_sub_layout.setContentsMargins(20, 0, 0, 0)
        rev_sub_layout.addLayout(rolling_row)

        def _make_rolling_row(parent_chk, cfg_on_key, cfg_period_key):
            """Return (checkbox, spinbox, sub_layout) for a rolling-average sub-row."""
            chk = QCheckBox(tx("Rolling average"))
            chk.setChecked(self.cfg.get(cfg_on_key, False))
            chk.setEnabled(parent_chk.isChecked())
            parent_chk.toggled.connect(chk.setEnabled)

            spin = QSpinBox()
            spin.setRange(2, 30)
            spin.setValue(self.cfg.get(cfg_period_key, 7))
            spin.setSuffix(tx(" days"))
            spin.setEnabled(parent_chk.isChecked() and chk.isChecked())
            parent_chk.toggled.connect(lambda on, c=chk, s=spin: s.setEnabled(on and c.isChecked()))
            chk.toggled.connect(lambda on, p=parent_chk, s=spin: s.setEnabled(on and p.isChecked()))

            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(chk)
            row.addWidget(spin)
            row.addStretch()

            sub = QVBoxLayout()
            sub.setContentsMargins(20, 0, 0, 0)
            sub.addLayout(row)
            return chk, spin, sub

        self.chk_time_rolling, self.time_rolling_period, time_sub = _make_rolling_row(
            self.chk_time, "time_rolling_avg", "time_rolling_avg_period")
        self.chk_time_studied_rolling, self.time_studied_rolling_period, time_studied_sub = _make_rolling_row(
            self.chk_time_studied, "time_studied_rolling_avg", "time_studied_rolling_avg_period")
        self.chk_ret_rolling, self.ret_rolling_period, ret_sub = _make_rolling_row(
            self.chk_ret, "ret_rolling_avg", "ret_rolling_avg_period")
        self.chk_fut_rolling, self.fut_rolling_period, fut_sub = _make_rolling_row(
            self.chk_fut, "forecast_rolling_avg", "forecast_rolling_avg_period")

        metrics_layout.addWidget(self.chk_rev)
        metrics_layout.addLayout(rev_sub_layout)
        metrics_layout.addWidget(self.chk_time)
        metrics_layout.addLayout(time_sub)
        metrics_layout.addWidget(self.chk_time_studied)
        metrics_layout.addLayout(time_studied_sub)
        metrics_layout.addWidget(self.chk_ret)
        metrics_layout.addLayout(ret_sub)
        metrics_layout.addWidget(self.chk_fut)
        metrics_layout.addLayout(fut_sub)

        gl.addLayout(metrics_layout)

        self.chk_exam_markers = QCheckBox(tx("Show exam date markers"))
        self.chk_exam_markers.setChecked(self.cfg.get("show_exam_markers", True))
        gl.addWidget(self.chk_exam_markers)

        gb.setLayout(gl)
        layout.addWidget(gb)

        # FSRS Forecast Simulation Settings (matches Anki's FSRS Simulator)
        fsrs_group = _group("FSRS forecast simulation")
        fsrs_layout = QVBoxLayout()

        # Check FSRS status and get parameters
        fsrs_available = False
        fsrs_weights = None
        try:
            fsrs_available = bool(mw.col.get_config("fsrs")) if mw.col else False
            if fsrs_available:
                fsrs_weights = _saved_fsrs_weights(self._fsrs_weights_deck())
        except:
            pass

        # What future days show: the cards already due on them, or the FSRS forecast
        self._fsrs_available = fsrs_available
        self.fc_mode_combo = QComboBox()
        self.fc_mode_combo.addItem(tx("Cards due"), "due")
        self.fc_mode_combo.addItem(tx("FSRS forecast"), "fsrs")
        self.fc_mode_combo.setCurrentIndex(
            1 if fsrs_available and self.cfg.get("fsrs_simulation_enabled", False) else 0)
        if not fsrs_available:
            self.fc_mode_combo.setToolTip(tx("The FSRS forecast needs FSRS on in Anki's deck options."))
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel(tx("Show:")))
        mode_row.addWidget(self.fc_mode_combo)
        fsrs_layout.addLayout(mode_row)

        # Under it: what Cards due counts, or which FSRS parameters the forecast uses
        self.fc_status = status = QLabel()
        status.setProperty("hmFullRow", True)      # its text may already be in when the page is built
        if fsrs_available:
            self._fc_fsrs_note = (tx("Using your optimized FSRS parameters") if fsrs_weights
                                  else tx("Using the default FSRS parameters"))
        else:
            self._fc_fsrs_note = tx("FSRS is off in Anki's deck options")
        fsrs_layout.addWidget(status)

        # Main settings
        settings_layout = QVBoxLayout()
        settings_layout.setContentsMargins(20, 5, 0, 0)

        # Days to simulate
        days_row = QHBoxLayout()
        days_row.addWidget(QLabel(tx("Days to simulate:")))
        self.fsrs_days_spin = QSpinBox()
        self.fsrs_days_spin.setRange(7, 365)
        self.fsrs_days_spin.setValue(self.cfg.get("fsrs_simulation_days", 90))
        days_row.addWidget(self.fsrs_days_spin)
        days_row.addStretch()
        settings_layout.addLayout(days_row)

        # Desired retention slider
        ret_row = QHBoxLayout()
        ret_row.addWidget(QLabel(tx("Desired retention:")))
        self.fsrs_ret_slider = QSlider(Qt.Orientation.Horizontal)
        self.fsrs_ret_slider.setRange(70, 99)
        self.fsrs_ret_slider.setValue(int(self.cfg.get("fsrs_simulation_retention", 0.9) * 100))
        self.fsrs_ret_slider.valueChanged.connect(self._update_fsrs_ret_label)
        self.fsrs_ret_slider.setFixedWidth(120)
        ret_row.addWidget(self.fsrs_ret_slider)
        self.fsrs_ret_label = QLabel(f"{self.fsrs_ret_slider.value()}%")
        self.fsrs_ret_label.setFixedWidth(35)
        ret_row.addWidget(self.fsrs_ret_label)
        ret_row.addStretch()
        settings_layout.addLayout(ret_row)

        # New cards per day (flat rate fed directly to the FSRS simulator)
        new_cards_row = QHBoxLayout()
        new_cards_row.addWidget(QLabel(tx("New cards/day:")))
        self.fsrs_new_cards_spin = QSpinBox()
        self.fsrs_new_cards_spin.setRange(0, 9999)
        # Migrate from old per-weekday config: use the highest weekday value as the flat rate
        try:
            legacy = self.cfg.get("new_cards_per_weekday", {})
            legacy_flat = max(int(v) for v in legacy.values()) if legacy else 0
        except (TypeError, ValueError, AttributeError):
            legacy_flat = 0
        try:
            flat_val = int(self.cfg.get("fsrs_simulation_new_cards", legacy_flat))
        except (TypeError, ValueError):
            flat_val = legacy_flat
        self.fsrs_new_cards_spin.setValue(flat_val)
        self.fsrs_new_cards_spin.setToolTip(
            tx("New cards you add on each chosen day, in the FSRS forecast.\n"
            "Set to 0 to forecast only your existing scheduled cards.")
        )
        new_cards_row.addWidget(self.fsrs_new_cards_spin)
        new_cards_row.addSpacing(6)
        new_cards_row.addWidget(QLabel(tx("on|the days new cards are added")))
        new_cards_row.addSpacing(4)
        chosen = forecast_band.clean_days(self.cfg.get("fsrs_new_card_days", forecast_band.ALL_DAYS))
        self.fsrs_day_buttons = []
        days_row = QHBoxLayout()
        days_row.setSpacing(3)
        for wd, label in enumerate(forecast_band.WEEKDAYS):
            b = QPushButton(label)
            b.setObjectName("hmDay")
            b.setCheckable(True)
            b.setChecked(wd in chosen)
            b.setAutoDefault(False)
            b.setToolTip(tx(("Add new cards on Mondays", "Add new cards on Tuesdays", "Add new cards on Wednesdays",
                             "Add new cards on Thursdays", "Add new cards on Fridays", "Add new cards on Saturdays",
                             "Add new cards on Sundays")[wd]))
            self.fsrs_day_buttons.append(b)
            days_row.addWidget(b)
        new_cards_row.addLayout(days_row)
        new_cards_row.addStretch()
        settings_layout.addLayout(new_cards_row)

        match_row = QHBoxLayout()
        self.fsrs_match_btn = match_btn = QPushButton(tx("Match my last {n} weeks", n=forecast_band.MATCH_WEEKS))
        match_btn.setAutoDefault(False)
        match_btn.setToolTip(tx("Fill in the days you usually add new cards on, and how many,\n"
                             "from the forecast deck's last few weeks."))
        match_btn.clicked.connect(self._match_new_card_days)
        match_row.addWidget(match_btn)
        self.fsrs_match_label = QLabel("")
        self.fsrs_match_label.setObjectName("hmPageSub")
        self.fsrs_match_label.setWordWrap(True)
        match_row.addWidget(self.fsrs_match_label, 1)
        settings_layout.addLayout(match_row)

        # Confidence band
        band_row = QHBoxLayout()
        self.chk_fsrs_band = QCheckBox(tx("Show a confidence band"))
        self.chk_fsrs_band.setChecked(bool(self.cfg.get("fsrs_band_enabled", False)))
        self.chk_fsrs_band.setToolTip(
            tx("A shaded range around the forecast, in standard deviations from your own data:\n"
            "how far your new cards strayed from the plan over the last {n} weeks (wider above\n"
            "the line, since an extra batch adds a lot), and how far past forecasts were off,\n"
            "rebuilt from your review history at first, then from the add-on's saved forecasts.\n"
            "Tested on past months, ±1 SD held about 2 in 3 days and ±2 SD about 6 in 7.\n"
            "It can't foresee breaks, exam weeks or starting a new block.", n=forecast_band.BAND_WEEKS)
        )
        band_row.addWidget(self.chk_fsrs_band)
        self.fsrs_band_combo = QComboBox()
        self.fsrs_band_combo.addItem(tx("±1 SD (about 2 in 3 days)"), 1)
        self.fsrs_band_combo.addItem(tx("±2 SD (about 6 in 7 days)"), 2)
        self.fsrs_band_combo.setCurrentIndex(1 if int(self.cfg.get("fsrs_band_sd", 1) or 1) >= 2 else 0)
        self.fsrs_band_combo.setEnabled(self.chk_fsrs_band.isChecked())
        self.chk_fsrs_band.toggled.connect(self.fsrs_band_combo.setEnabled)
        band_row.addWidget(self.fsrs_band_combo)
        band_row.addStretch()
        settings_layout.addLayout(band_row)

        # Maximum reviews/day
        max_rev_row = QHBoxLayout()
        max_rev_row.addWidget(QLabel(tx("Maximum reviews/day:")))
        self.fsrs_max_rev_spin = QSpinBox()
        self.fsrs_max_rev_spin.setRange(1, 9999)
        self.fsrs_max_rev_spin.setValue(self.cfg.get("fsrs_simulation_max_reviews", 9999))
        max_rev_row.addWidget(self.fsrs_max_rev_spin)
        max_rev_row.addStretch()
        settings_layout.addLayout(max_rev_row)

        fsrs_layout.addLayout(settings_layout)

        # Advanced settings: a fold, like Customize colors (a checkable group's box
        # doesn't show under the window's style sheet)
        self.adv_group = QToolButton()
        self.adv_group.setObjectName("hmFold")
        self.adv_group.setCheckable(True)
        self.adv_group.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.adv_group.setText(tx("Advanced settings"))
        self._adv_body = adv_body = QWidget(fsrs_group)
        adv_body.setObjectName("hmCardBody")
        adv_layout = QVBoxLayout()
        adv_layout.setContentsMargins(16, 2, 0, 4)

        def _adv_fold(on):
            adv_body.setVisible(on)
            self.adv_group.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.adv_group.toggled.connect(_adv_fold)
        self.adv_group.setChecked(bool(self.cfg.get("fsrs_advanced_expanded", False)))
        _adv_fold(self.adv_group.isChecked())

        # Maximum interval
        max_ivl_row = QHBoxLayout()
        max_ivl_row.addWidget(QLabel(tx("Maximum interval (days):")))
        self.fsrs_max_ivl_spin = QSpinBox()
        self.fsrs_max_ivl_spin.setRange(1, 36500)
        self.fsrs_max_ivl_spin.setValue(self.cfg.get("fsrs_simulation_max_interval", 36500))
        max_ivl_row.addWidget(self.fsrs_max_ivl_spin)
        max_ivl_row.addStretch()
        adv_layout.addLayout(max_ivl_row)

        # Learning steps
        learn_row = QHBoxLayout()
        learn_row.addWidget(QLabel(tx("Learning step count:")))
        self.fsrs_learn_spin = QSpinBox()
        self.fsrs_learn_spin.setRange(1, 10)
        self.fsrs_learn_spin.setValue(self.cfg.get("fsrs_learning_steps", 2))
        self.fsrs_learn_spin.setToolTip(tx("Number of learning reviews before graduation"))
        learn_row.addWidget(self.fsrs_learn_spin)
        learn_row.addStretch()
        adv_layout.addLayout(learn_row)

        # Relearning steps
        relearn_row = QHBoxLayout()
        relearn_row.addWidget(QLabel(tx("Relearning step count:")))
        self.fsrs_relearn_spin = QSpinBox()
        self.fsrs_relearn_spin.setRange(1, 10)
        self.fsrs_relearn_spin.setValue(self.cfg.get("fsrs_relearning_steps", 1))
        self.fsrs_relearn_spin.setToolTip(tx("Number of relearning reviews after a lapse"))
        relearn_row.addWidget(self.fsrs_relearn_spin)
        relearn_row.addStretch()
        adv_layout.addLayout(relearn_row)

        # Overhead calibration checkbox
        self.chk_fsrs_overhead = QCheckBox(tx("Count learning and relearning steps"))
        self.chk_fsrs_overhead.setChecked(self.cfg.get("fsrs_simulate_overhead", True))
        self.chk_fsrs_overhead.setToolTip(
            tx("Counts every answer, as the heatmap and graph do: the learning steps of new cards\n"
            "and the relearning steps after a lapse, from your own last weeks of reviews.\n"
            "Off: only reviews of cards already learned, as in Anki's FSRS simulator.")
        )
        adv_layout.addWidget(self.chk_fsrs_overhead)

        # Show observed lapse rate and relearn fail rate so the user knows what's being applied.
        # A few revlog counts (~0.1 s on a big collection): worked out when this section is first
        # shown, not every time Settings opens.
        def observed_text():
            try:
                _cutoff_ms = int(time.time() * 1000) - (90 * 86400 * 1000)
                _n_mature      = mw.col.db.scalar(f"SELECT count() FROM revlog WHERE type=1 AND id > {_cutoff_ms}") if mw.col else 0
                _n_lapse       = mw.col.db.scalar(f"SELECT count() FROM revlog WHERE type=1 AND ease=1 AND id > {_cutoff_ms}") if mw.col else 0
                _n_relearn      = mw.col.db.scalar(f"SELECT count() FROM revlog WHERE type=2 AND id > {_cutoff_ms}") if mw.col else 0
                _n_relearn_fail = mw.col.db.scalar(f"SELECT count() FROM revlog WHERE type=2 AND ease=1 AND id > {_cutoff_ms}") if mw.col else 0
                _lapse_rate        = _n_lapse / _n_mature if _n_mature > 0 else None
                _relearn_fail_rate = _n_relearn_fail / _n_relearn if _n_relearn > 0 else None
            except:
                _lapse_rate = None
                _relearn_fail_rate = None
            _lr_str  = lang.dec(f"{_lapse_rate:.1%}")        if _lapse_rate        is not None else tx("n/a")
            _rfr_str = lang.dec(f"{_relearn_fail_rate:.1%}") if _relearn_fail_rate is not None else tx("n/a")
            try:
                _rollover = mw.col.conf.get('rollover', 4)
                _today = datetime.datetime.fromtimestamp(time.time() - _rollover * 3600).date()
                _profile = forecast_band.learning_profile(mw.col, None, _today, _rollover, 0)
                _learn_str = lang.dec(f"{sum(_profile):.1f}") if sum(_profile) else tx("n/a")
            except Exception:
                _learn_str = "n/a"
            return tx("  Observed: lapse rate {lapse}  ·  relearn fail rate {relearn}  ·  {learn} learning answers per new card",
                      lapse=_lr_str, relearn=_rfr_str, learn=_learn_str)

        lapse_info = QLabel(tx("  Observed: …"))
        _when_first_shown(lapse_info, lambda: lapse_info.setText(observed_text()))
        lapse_info.setStyleSheet("color: #7f8c8d; font-size: 10px;")
        adv_layout.addWidget(lapse_info)

        # Separator
        sep = QFrame()
        sep.setObjectName("hmRule")
        adv_layout.addSpacing(4)
        adv_layout.addWidget(sep)

        # Custom FSRS weights section
        weights_header = QLabel(tx("FSRS parameters"))
        weights_header.setStyleSheet("font-weight: bold; margin-top: 5px;")
        adv_layout.addWidget(weights_header)

        # Show auto-detected weights
        if fsrs_weights:
            auto_label = QLabel(tx("From Deck Options: {values}", values=f"[{', '.join(f'{w:.4f}' for w in fsrs_weights[:5])}...]"))
            auto_label.setStyleSheet("color: #7f8c8d; font-size: 9px;")
            auto_label.setToolTip(tx("The forecast deck's preset:") + "\n" + ", ".join(f"{w:.4f}" for w in fsrs_weights))
            adv_layout.addWidget(auto_label)

        # Use custom weights checkbox
        self.chk_custom_weights = QCheckBox(tx("Use custom FSRS parameters"))
        self.chk_custom_weights.setChecked(self.cfg.get("fsrs_use_custom_weights", False))
        self.chk_custom_weights.setToolTip(tx("Enter your own FSRS weights instead of using deck config"))
        adv_layout.addWidget(self.chk_custom_weights)

        # Custom weights input
        weights_input_layout = QVBoxLayout()
        weights_input_layout.setContentsMargins(20, 0, 0, 0)

        weights_hint = QLabel(tx("Paste weights from deck options → FSRS parameters:"))
        weights_hint.setStyleSheet("color: #7f8c8d; font-size: 9px;")
        weights_input_layout.addWidget(weights_hint)

        self.fsrs_weights_input = QLineEdit()
        self.fsrs_weights_input.setPlaceholderText("e.g., 0.4, 0.6, 2.4, 5.8, 4.93, 0.94, 0.86, 0.01, 1.49, ...")
        self.fsrs_weights_input.setText(self.cfg.get("fsrs_custom_weights", ""))
        self.fsrs_weights_input.setToolTip(
            tx("Enter 17 to 21 comma-separated numbers.\n"
            "Copy from: Deck Options → FSRS parameters\n"
            "Example: 0.4, 0.6, 2.4, 5.8, 4.93, 0.94, 0.86, 0.01, 1.49, 0.14, 0.94, 2.18, 0.05, 0.34, 1.26, 0.29, 2.61")
        )
        weights_input_layout.addWidget(self.fsrs_weights_input)

        # Copy from deck button
        copy_btn_row = QHBoxLayout()
        self.fsrs_copy_weights_btn = QPushButton(tx("Copy from forecast deck"))
        self.fsrs_copy_weights_btn.clicked.connect(self._copy_deck_weights)
        self.fsrs_copy_weights_btn.setToolTip(tx("Copy the parameters from the Forecast Deck's preset in Deck Options."))
        copy_btn_row.addWidget(self.fsrs_copy_weights_btn)
        copy_btn_row.addStretch()
        weights_input_layout.addLayout(copy_btn_row)

        adv_layout.addLayout(weights_input_layout)

        adv_body.setLayout(adv_layout)
        fsrs_layout.addWidget(self.adv_group)
        fsrs_layout.addWidget(adv_body)

        fsrs_group.setLayout(fsrs_layout)
        layout.addWidget(fsrs_group)

        # Forecast Deck Selector
        forecast_group = _group("Forecast deck")
        fc_layout = QVBoxLayout()

        deck_row = QHBoxLayout()
        deck_row.addWidget(QLabel(tx("Deck:")))
        self.fsrs_deck_combo = QComboBox()
        self.fsrs_deck_combo.addItem(tx("Most recent deck (auto)"), 0)
        for d_id, d_name, _is_filt in sorted(self._decks_list(), key=lambda d: d[1]):
            self.fsrs_deck_combo.addItem(d_name, d_id)
        saved_deck = self.cfg.get("fsrs_forecast_deck", 0)
        for i in range(self.fsrs_deck_combo.count()):
            if self.fsrs_deck_combo.itemData(i) == saved_deck:
                self.fsrs_deck_combo.setCurrentIndex(i)
                break
        self.fsrs_deck_combo.setToolTip(tx("Select deck for forecast. 'Most recent' automatically uses the deck you last studied."))
        self.fsrs_deck_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.fsrs_deck_combo.setMinimumContentsLength(28)
        deck_row.addWidget(self.fsrs_deck_combo)
        deck_row.addStretch()
        fc_layout.addLayout(deck_row)

        validate_btn = QPushButton(tx("Check forecast against history…"))
        self.validate_btn = validate_btn
        validate_btn.setToolTip(tx("How close the forecast came to what you actually reviewed."))
        validate_btn.clicked.connect(self._open_backtest_dialog)
        vrow = QHBoxLayout()
        vrow.addWidget(validate_btn)
        vrow.addStretch()
        fc_layout.addLayout(vrow)

        forecast_group.setLayout(fc_layout)
        layout.addWidget(forecast_group)

        layout.addStretch()
        widget.setLayout(layout)
        return widget

    def _open_backtest_dialog(self):
        """The forecast check for the deck chosen above ("Most recent": the deck you last
        studied, as the forecast picks it)."""
        if not mw.col:
            return
        from . import forecast_check
        did = int(self.fsrs_deck_combo.currentData() or 0)
        if not did:
            try:
                did = int(FastEngine()._get_most_recent_deck() or 0)
            except Exception:
                did = 0
        forecast_check.open_dialog(self, did, self.fsrs_learn_spin.value(), self.fsrs_relearn_spin.value())

    def _match_new_card_days(self):
        """Set the new-card count and days from the forecast deck's last few weeks."""
        if not mw.col:
            return
        did = int(self.fsrs_deck_combo.currentData() or 0)
        if not did:
            try:
                did = FastEngine(cache_only=True)._get_most_recent_deck() or 0
            except Exception:
                did = 0
        dids = forecast_band.scope_dids(mw.col, [did] if did else None)
        rollover = mw.col.conf.get('rollover', 4)
        today = datetime.datetime.fromtimestamp(time.time() - rollover * 3600).date()
        try:
            counts = forecast_band.weekday_counts(mw.col, dids, today, rollover, forecast_band.MATCH_WEEKS)
        except Exception:
            traceback.print_exc()
            self.fsrs_match_label.setText(tx("Couldn't read your review history."))
            return
        per_day, days = forecast_band.match(counts)
        if per_day == 0:
            self.fsrs_match_label.setText(tx("No new cards in the last {n} weeks.", n=forecast_band.MATCH_WEEKS))
            return
        self.fsrs_new_cards_spin.setValue(per_day)
        for wd, b in enumerate(self.fsrs_day_buttons):
            b.setChecked(wd in days)
        avg = " · ".join(f"{forecast_band.WEEKDAYS[w]} {round(sum(v) / len(v))}"
                         for w, v in counts.items() if v)
        self.fsrs_match_label.setText(tx("Average new cards: {list}", list=avg))

    def _update_fsrs_ret_label(self, value):
        self.fsrs_ret_label.setText(f"{value}%")

    def _fsrs_weights_deck(self):
        """The deck whose preset the forecast's parameters come from: the Forecast Deck
        choice, else the deck you studied last (else, later, the current deck)."""
        combo = getattr(self, "fsrs_deck_combo", None)
        did = int((combo.currentData() if combo is not None else self.cfg.get("fsrs_forecast_deck", 0)) or 0)
        if not did:
            try:
                did = FastEngine(cache_only=True)._get_most_recent_deck() or 0
            except Exception:
                did = 0
        return did or None

    def _copy_deck_weights(self):
        """Copy the forecast deck's optimized FSRS parameters into the custom field."""
        did = self._fsrs_weights_deck()
        weights = _saved_fsrs_weights(did)
        if not weights:
            QMessageBox.warning(self, tx("No parameters found"),
                tx("This deck's preset has no optimized FSRS parameters. Optimize them in Deck Options first."))
            return
        name = ""
        try:
            name = mw.col.decks.name(did) if did else mw.col.decks.current()["name"]
        except Exception:
            pass
        self.fsrs_weights_input.setText(", ".join(f"{w:.4f}" for w in weights))
        self.chk_custom_weights.setChecked(True)
        QMessageBox.information(self, tx("Copied"),
            tx("Copied {n} FSRS parameters from {name}.", n=len(weights), name=name) if name
            else tx("Copied {n} FSRS parameters.", n=len(weights)))

    def update_opacity_label(self, value):
        self.opacity_label.setText(f"{value}%")

    def on_color_hex_changed(self, key, text):
        if QColor.isValidColor(text) and key in self.color_btns:
            self.color_btns[key].setStyleSheet(f"background-color: {text}; border: 1px solid #bdc3c7; border-radius: 4px;")

    def pick_graph_color(self, key):
        current = self.color_inputs[key].text()
        c = QColorDialog.getColor(QColor(current), self)
        if c.isValid() and c.name() != current:
            self.color_inputs[key].setText(c.name())
            self.color_btns[key].setStyleSheet(f"background-color: {c.name()}; border: 1px solid #bdc3c7; border-radius: 4px;")
            if hasattr(self, "_theme_cards"):
                self._colors_edited()

    def create_time_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()

        self.chk_time_enabled = QCheckBox(tx("Estimate time left"))
        self.chk_time_enabled.setToolTip(
            tx("Learns how long your cards take from your own review history and estimates how long\n"
            "today's remaining cards will take, with a likely range. It improves itself each day."))
        self.chk_time_enabled.setChecked(self.cfg.get("time_estimate_enabled", False))
        time_card = _group("Time Left")
        tl = QVBoxLayout(time_card)
        layout.addWidget(time_card)
        tl.addWidget(self.chk_time_enabled)

        group = QWidget()           # where it shows, under the switch
        g = QVBoxLayout()
        g.setContentsMargins(24, 0, 0, 4)
        self.chk_time_column = QCheckBox(tx("Time column in the deck list"))
        self.chk_time_column.setChecked(self.cfg.get("time_deck_column", True))
        self.chk_time_pill = QCheckBox(tx("Today's finish time"))
        self.chk_time_pill.setChecked(self.cfg.get("time_today_pill", True))
        self.chk_time_overview = QCheckBox(tx("On the deck overview"))
        self.chk_time_overview.setChecked(self.cfg.get("time_overview", True))
        self.chk_time_desk = QCheckBox(tx("Include the time between cards"))
        self.chk_time_desk.setToolTip(tx("Counts the few seconds you spend between answers, so times match the clock."))
        self.chk_time_desk.setChecked(self.cfg.get("time_desk_time", True))
        g.addWidget(self.chk_time_column)
        g.addWidget(self.chk_time_overview)
        where = QLabel(tx("Today's finish time under your decks is in Reminders."))
        where.setObjectName("hmPageSub")
        g.addWidget(where)
        group.setLayout(g)
        tl.addWidget(group)
        tl.addWidget(self.chk_time_desk)
        focus_card = _group("Focus score")
        fl_ = QVBoxLayout(focus_card)
        layout.addWidget(focus_card)
        about = QLabel(tx("Your focus score is based on how long you take to answer each card. Every card is "
                       "compared with your own history on that card, so if one takes much longer than usual, "
                       "your score goes down. There's some room built in, so being a little slower won't "
                       "count against you."))
        about.setObjectName("hmPageSub")
        about.setWordWrap(True)
        self.focus_about = about
        fl_.addWidget(about)
        self.chk_away_lookup = QCheckBox(tx("Count leaving Anki during a card as a lookup"))
        self.chk_away_lookup.setToolTip(
            tx("Cards where you open the editor or browser are always left out of the focus score.\n"
            "Switching to another app could be a lookup or a video, so by default it still counts.\n"
            "Tick this if you only leave Anki to look things up."))
        self.chk_away_lookup.setChecked(self.cfg.get("focus_away_is_lookup", False))
        fl_.addWidget(self.chk_away_lookup)
        self.chk_reading_counts = QCheckBox(tx("Don't count time spent reading the answer"))
        self.chk_reading_counts.setToolTip(
            tx("Judges a card by how long the question side took, as long as Anki stayed in front.\n"
            "Off by default: reading the back carefully and staring at it look the same."))
        self.chk_reading_counts.setChecked(self.cfg.get("focus_reading_counts", False))
        fl_.addWidget(self.chk_reading_counts)
        self.chk_scroll_out = QCheckBox(tx("Leave out cards I scroll"))
        self.chk_scroll_out.setToolTip(tx("Scrolling means you're reading the card closely."))
        self.chk_scroll_out.setChecked(self.cfg.get("focus_scroll_left_out", True))
        fl_.addWidget(self.chk_scroll_out)
        sf = QFormLayout()
        fl_.addLayout(sf)
        self.focus_lookup_key = QKeySequenceEdit(QKeySequence(time_left.lookup_key()))
        if hasattr(self.focus_lookup_key, "setMaximumSequenceLength"):
            self.focus_lookup_key.setMaximumSequenceLength(1)
        if hasattr(self.focus_lookup_key, "setClearButtonEnabled"):
            self.focus_lookup_key.setClearButtonEnabled(True)
        self.focus_lookup_key.setMaximumWidth(120)
        self.focus_lookup_key.setToolTip(tx("Press it during review to leave that card out of the focus score."))
        sf.addRow(tx("Leave a card out of focus:"), self.focus_lookup_key)
        key_taken = QLabel(tx("Anki already uses this key."), focus_card)
        key_taken.setStyleSheet("color: #d1383d;")
        key_taken.hide()
        sf.addRow("", key_taken)
        # Keys a review-screen shortcut can't share: Anki's menus (F is Create Filtered
        # Deck) and its reviewer keys. Two shortcuts on one key both stop working.
        taken = {"E", "M", "R", "V", "O", "I", "U", "5", "6", "7", "*", "=", "-", "!", "@",
                 "1", "2", "3", "4", "Space", "Return", "Enter"}
        menus = []

        def check_key():
            k = self.focus_lookup_key.keySequence().toString()
            if k and not menus:         # Anki's menus are only gone through when there's a key to check
                menus.append(True)
                try:
                    taken.update(a.shortcut().toString() for a in mw.findChildren(QAction) if not a.shortcut().isEmpty())
                except Exception:
                    pass
            key_taken.setVisible(bool(k) and k in taken)
        self.focus_lookup_key.keySequenceChanged.connect(lambda _s: check_key())
        _when_first_shown(self.focus_lookup_key, check_key)
        self.time_show_as = self._show_as_combo()
        tf = QFormLayout()
        tf.addRow(tx("Show today's time as:"), self.time_show_as)
        tl.addLayout(tf)

        btn = QPushButton(tx("Accuracy check…"))
        btn.setToolTip(tx("How close the estimate has been on your recent days."))
        btn.clicked.connect(lambda: time_left.show_accuracy())
        row = QHBoxLayout()
        row.addWidget(btn)
        row.addStretch()
        tl.addLayout(row)

        def sync(on):
            group.setEnabled(on)
            self.chk_time_desk.setEnabled(on)
            self.chk_away_lookup.setEnabled(on)
            self.chk_reading_counts.setEnabled(on)
            self.chk_scroll_out.setEnabled(on)
            self.focus_lookup_key.setEnabled(on)
            self.time_show_as.setEnabled(on)
            btn.setEnabled(on and time_left.enabled())
        self.chk_time_enabled.toggled.connect(sync)
        sync(self.chk_time_enabled.isChecked())

        # Preview: each place it shows up, with sample numbers
        def time_html():
            def color(key):
                inp = self.color_inputs.get(key) if hasattr(self, "color_inputs") else None
                c = inp.text() if inp is not None else self.cfg.get(key, "")
                return c if QColor.isValidColor(c) else "#888888"
            night = _is_dark_mode()
            photo = None
            try:        # the home screen's photo, as picked on the Theme page (not yet saved)
                if self.chk_bg_enabled.isChecked():
                    src = str(self.bg_source.currentData() or "")
                    if src.startswith("builtin:"):
                        path = background.photo_rel(src[len("builtin:"):])
                    else:
                        path = background.current_path()
                    photo = (path, self.bg_main.value() / 100.0) if path else None
            except Exception:
                photo = None
            try:
                glass = (self.chk_glass.isChecked(), self.opacity_slider.value() / 100.0, self.blur_slider.value())
            except Exception:
                glass = (True, 0.4)
            try:
                focus = review_pill.focus_preview()
            except Exception:
                focus = ""
            return time_left.preview_page(self.chk_time_column.isChecked(), self.chk_time_pill.isChecked(),
                                          self.chk_time_overview.isChecked(),
                                          self.time_show_as.currentData() == "left", night,
                                          (color("pill_new_color"), color("pill_learn_color"), color("pill_due_color")),
                                          photo, glass, focus)

        self.time_preview = _HtmlPreview(404, time_html, base_dir=os.path.dirname(os.path.abspath(__file__)))
        cap = QLabel(tx("Preview, with sample numbers."))
        cap.setStyleSheet("color: gray;")
        prev_card = QFrame()
        prev_card.setObjectName("hmCard")
        pcl = QVBoxLayout(prev_card)
        pcl.setContentsMargins(12, 12, 12, 10)
        pcl.setSpacing(8)
        pcl.addWidget(self.time_preview)
        pcl.addWidget(cap)
        layout.insertWidget(0, prev_card)
        for sig in (self.chk_time_column.toggled, self.chk_time_pill.toggled, self.chk_time_overview.toggled,
                    self.time_show_as.currentIndexChanged):
            sig.connect(self.time_preview.refresh)

        layout.addStretch()
        widget.setLayout(layout)
        return widget

    def create_day_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()
        group = _group("Topics")
        form = QFormLayout()
        # Tag folders with at least one level under them, as choices; any folder can be typed.
        self._day_tags = None

        def _all_tags():
            if self._day_tags is None:
                try:
                    self._day_tags = mw.col.tags.all() if mw.col else []
                except Exception:
                    self._day_tags = []
            return self._day_tags

        def folders():
            out = set()
            for t in _all_tags():
                parts = t.split("::")
                for k in range(1, min(len(parts), 4)):
                    out.add("::".join(parts[:k]))
            return [""] + sorted(out, key=str.lower)

        # Thousands of folders on a big collection (AnKing): listed the first time the box
        # is opened or typed in, not every time Settings opens.
        self.day_topic_tag = _LazyCombo(folders)
        self.day_topic_tag.setEditable(True)
        self.day_topic_tag.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.day_topic_tag.lineEdit().setPlaceholderText(tx("AnKing systems, else subdecks"))
        comp = self.day_topic_tag.completer()
        if comp is not None:
            comp.setFilterMode(Qt.MatchFlag.MatchContains)
            comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.day_topic_tag.setCurrentText(self.cfg.get("day_topic_tag", ""))
        self.day_topic_tag.setMinimumWidth(320)
        form.addRow(tx("Group by tags under:"), self.day_topic_tag)
        self.day_topic_level = QSpinBox()
        self.day_topic_level.setRange(1, 6)
        self.day_topic_level.setValue(int(self.cfg.get("day_topic_level", 1) or 1))
        form.addRow(tx("Levels below it:"), self.day_topic_level)
        self.day_topic_example = QLabel()
        self.day_topic_example.setStyleSheet("color: gray;")
        self.day_topic_example.setWordWrap(True)
        form.addRow("", self.day_topic_example)
        self.stats_topic_level = QSpinBox()
        self.stats_topic_level.setRange(0, 6)
        self.stats_topic_level.setSpecialValueText(tx("Auto"))
        self.stats_topic_level.setValue(int(self.cfg.get("stats_topic_level", 0) or 0))
        self.stats_topic_level.setToolTip(tx("Auto: the same as above, at most 2. Exams and finals fold into their course."))
        form.addRow(tx("Levels in Stats:"), self.stats_topic_level)
        group.setLayout(form)
        layout.addWidget(group)

        def example():
            prefix = [p.lower() for p in self.day_topic_tag.currentText().strip().strip(":").split("::") if p]
            level = self.day_topic_level.value()
            self.day_topic_level.setEnabled(bool(prefix))
            self.stats_topic_level.setEnabled(bool(prefix))
            if not prefix:
                self.day_topic_example.setText(tx("Leave it blank to group AnKing cards by system, and other cards by subdeck."))
                return
            _all_tags()
            under = "::".join(prefix) + "::"
            for t in self._day_tags:
                if not t.lower().startswith(under):
                    continue
                parts = t.split("::")
                if len(parts) >= len(prefix) + level and [p.lower() for p in parts[:len(prefix)]] == prefix:
                    sub = parts[len(prefix):len(prefix) + level]
                    dv = _day_view()
                    label = dv._tidy(sub[-1]) + (f" ({dv._tidy(sub[-2])})" if level > 1 else "")
                    self.day_topic_example.setText(tx("A topic would look like: {name}", name=label))
                    return
            self.day_topic_example.setText(tx("No tags go that deep under this folder."))

        self.day_topic_tag.currentTextChanged.connect(lambda _t: example())
        self.day_topic_level.valueChanged.connect(lambda _v: example())
        has_prefix = bool(self.day_topic_tag.currentText().strip().strip(":"))
        self.day_topic_level.setEnabled(has_prefix)
        self.stats_topic_level.setEnabled(has_prefix)
        if has_prefix:
            _when_first_shown(self.day_topic_example, example)
        else:
            example()
        layout.addStretch()
        widget.setLayout(layout)
        return widget

    def _show_as_combo(self):
        # Finish clock or hours left. The Time Left and Live Stats tabs each have one,
        # kept in step, since it's one setting.
        c = QComboBox()
        c.addItem(tx("Finish time (Finish ~9:40 PM)"), "finish")
        c.addItem(tx("Time left (~1h 20m left)"), "left")
        c.setCurrentIndex(1 if self.cfg.get("time_show_as") == "left" else 0)
        c.setToolTip(tx("Hover Live Stats for the other one."))
        twin = getattr(self, "time_show_as", None)
        if twin is not None:
            c.currentIndexChanged.connect(twin.setCurrentIndex)
            twin.currentIndexChanged.connect(c.setCurrentIndex)
        return c

    def create_review_pill_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()
        rp = review_pill._cfg()      # current choices, including ones saved by older versions

        def combo(items, current):
            c = QComboBox()
            for label, value in items:
                c.addItem(label, value)
            c.setCurrentIndex(next((n for n, (_, v) in enumerate(items) if v == current), 0))
            return c

        def spin(lo, hi, value, suffix=""):
            sp = QSpinBox()
            sp.setRange(lo, hi)
            sp.setValue(int(value))
            if suffix:
                sp.setSuffix(suffix)
            return sp

        def card(title):
            """A titled card on the page (the page takes this tab's widgets as its cards)."""
            g = _group(title)
            v = QVBoxLayout(g)
            layout.addWidget(g)
            return v

        main_card = card("Live Stats")
        self.chk_rp_enabled = QCheckBox(tx("Show Live Stats while you review"))
        self.chk_rp_enabled.setToolTip(tx("Your stats in a corner of the review screen. Hover it for the details."))
        self.chk_rp_enabled.setChecked(self.cfg.get("review_pill_enabled", False))
        main_card.addWidget(self.chk_rp_enabled)

        def indented(child_layout):
            box = QWidget()
            child_layout.setContentsMargins(24, 0, 0, 6)
            box.setLayout(child_layout)
            return box

        # Part 1: retention
        ret_card = card("Retention")
        self.chk_rp_retention = QCheckBox(tx("Show retention"))
        self.chk_rp_retention.setToolTip(tx("Your retention for the deck you're studying and how far you are from your target."))
        self.chk_rp_retention.setChecked(rp["show_retention"])
        ret_card.addWidget(self.chk_rp_retention)
        rf = QFormLayout()
        self.rp_style = combo([(tx("Graph"), "graph"), (tx("Numbers (margin and %)"), "numbers"),
                               (tx("Only when I hover"), "hover")], rp["retention_style"])
        self.rp_style.setToolTip(tx("What Live Stats shows for retention. The hover panel always has the full numbers."))
        rf.addRow(tx("Shows:"), self.rp_style)
        self.rp_target = spin(50, 99, rp["target_retention"], "%")
        self.rp_target.setToolTip(tx("Live Stats tells you how many more you can miss, or how many you need right, to stay at it."))
        rf.addRow(tx("Target retention:"), self.rp_target)
        self.rp_window = combo([(tx("Today"), "today"), (tx("All time"), "all")], rp["window"])
        rf.addRow(tx("Count it over:"), self.rp_window)
        self.rp_span = spin(10, 2000, rp["rolling_window"], tx(" cards"))
        self.rp_span.setToolTip(tx("How many of today's recent cards the graph spans."))
        rf.addRow(tx("Graph spans the last:"), self.rp_span)
        self.rp_smooth = spin(0, 10, rp["smoothing"])
        self.rp_smooth.setToolTip(tx("0 = card-by-card steps; higher = smoother. The end point is never smoothed."))
        rf.addRow(tx("Graph smoothing:"), self.rp_smooth)
        ret = indented(rf)
        ret_card.addWidget(ret)

        # Part 2: when you'll finish
        fin_card = card("Finish time")
        self.chk_rp_time = QCheckBox(tx("Show when you'll finish"))
        self.chk_rp_time.setToolTip(tx("When you'll be done, as a finish time or time left. Hover for the other one."))
        self.chk_rp_time.setChecked(bool(rp["show_time_left"]))
        fin_card.addWidget(self.chk_rp_time)
        ff = QVBoxLayout()
        sf = QFormLayout()
        self.rp_show_as = self._show_as_combo()
        sf.addRow(tx("Show as:"), self.rp_show_as)
        self.chk_rp_focus = QCheckBox(tx("Show a cue when you seem to be drifting"))
        self.chk_rp_focus.setToolTip(tx("Amber when several recent cards took far longer than they usually take you."))
        self.chk_rp_focus.setChecked(bool(rp["focus_cue"]))
        self.rp_ring = QComboBox()
        self.rp_ring.addItem(tx("Drawn outline"), "draw")
        self.rp_ring.addItem(tx("Gentle fade"), "fade")
        self.rp_ring.addItem(tx("Off"), "off")
        self.rp_ring.setToolTip(tx("Green around Live Stats when the card took no longer than its usual time plus one\n"
                                "of its standard deviations, amber when it took longer. No ring for lookups."))
        ring_now = rp.get("ring_style", "draw") if rp.get("focus_ring", True) else "off"
        self.rp_ring.setCurrentIndex(max(0, self.rp_ring.findData(ring_now)))
        sf.addRow(tx("Ring after each answer:"), self.rp_ring)
        ff.addLayout(sf)
        ff.addWidget(self.chk_rp_focus)
        note = QLabel(tx("Needs Time Left switched on."))
        note.setStyleSheet("color: gray;")
        ff.addWidget(note)
        fin = indented(ff)
        fin_card.addWidget(fin)

        self.chk_rp_progress = QCheckBox(tx("Show progress through today's cards"))
        self.chk_rp_progress.setToolTip(tx("How many of today's cards in this deck you've done."))
        self.chk_rp_progress.setChecked(bool(rp.get("progress", True)))
        main_card.addWidget(self.chk_rp_progress)

        # Part 3: a pomodoro timer
        pc = pomodoro.cfg()
        pomo_card = card("Pomodoro timer")
        self.chk_rp_pomo = QCheckBox(tx("Use a pomodoro timer"))
        self.chk_rp_pomo.setToolTip(tx("A focus timer at the end of Live Stats, with breaks in between."))
        self.chk_rp_pomo.setChecked(bool(self.cfg.get("pomo_enabled", False)))
        pomo_card.addWidget(self.chk_rp_pomo)
        pv = QVBoxLayout()
        pform = QFormLayout()
        self.rp_pomo_focus = spin(5, 120, pc["pomo_focus_min"], tx(" min"))
        pform.addRow(tx("Focus blocks:"), self.rp_pomo_focus)
        self.rp_pomo_break = spin(1, 60, pc["pomo_break_min"], tx(" min"))
        pform.addRow(tx("Breaks:"), self.rp_pomo_break)
        long_row = QHBoxLayout()
        self.rp_pomo_long = spin(1, 90, pc["pomo_long_min"], tx(" min"))
        self.rp_pomo_every = spin(2, 12, pc["pomo_long_every"])
        long_row.addWidget(self.rp_pomo_long)
        long_row.addWidget(QLabel(tx("after every")))
        long_row.addWidget(self.rp_pomo_every)
        long_row.addWidget(QLabel(tx("blocks")))
        long_row.addStretch()
        pform.addRow(tx("Long breaks:"), long_row)
        pv.addLayout(pform)
        self.chk_rp_pomo_pause = QCheckBox(tx("Pause when I leave reviews"))
        self.chk_rp_pomo_pause.setChecked(bool(pc["pomo_pause_away"]))
        pv.addWidget(self.chk_rp_pomo_pause)
        self.chk_rp_pomo_drift = QCheckBox(tx("Offer a break when my focus drifts"))
        self.chk_rp_pomo_drift.setChecked(bool(pc["pomo_drift_break"]))
        pv.addWidget(self.chk_rp_pomo_drift)
        self.chk_rp_pomo_notify = QCheckBox(tx("Notify me when a break ends"))
        self.chk_rp_pomo_notify.setChecked(bool(pc["pomo_notify"]))
        pv.addWidget(self.chk_rp_pomo_notify)
        self.chk_rp_pomo_chime = QCheckBox(tx("Play a chime when a block or break ends"))
        self.chk_rp_pomo_chime.setChecked(bool(pc.get("pomo_chime", True)))
        pv.addWidget(self.chk_rp_pomo_chime)
        # which sound for each, a Play button to hear it (picking one plays it too), and the volume
        chime_grid = QGridLayout()
        chime_grid.setContentsMargins(24, 0, 0, 0)
        chime_grid.setHorizontalSpacing(10)
        self.rp_chime_pick = {}
        vol = lambda: self.rp_chime_vol.value() / 100
        for row, (kind, label) in enumerate((("block", tx("When a block ends:")), ("break", tx("When a break ends:")))):
            pick = QComboBox()
            for key, name in chime.SOUNDS[kind]:
                pick.addItem(name, key)
            pick.setCurrentIndex(max(0, pick.findData(pc.get(f"pomo_chime_{kind}"))))
            pick.activated.connect(lambda _i, k=kind, p=pick: chime.play(k, vol(), p.currentData()))
            play = QPushButton(tx("Play"))
            play.setAutoDefault(False)
            play.clicked.connect(lambda _c=False, k=kind, p=pick: chime.play(k, vol(), p.currentData()))
            chime_grid.addWidget(QLabel(label), row, 0)
            chime_grid.addWidget(pick, row, 1)
            chime_grid.addWidget(play, row, 2, Qt.AlignmentFlag.AlignLeft)
            self.rp_chime_pick[kind] = pick
        chime_grid.addWidget(QLabel(tx("Volume:")), 2, 0)
        self.rp_chime_vol = QSlider(Qt.Orientation.Horizontal)
        self.rp_chime_vol.setRange(5, 100)
        self.rp_chime_vol.setValue(int(pc.get("pomo_chime_volume", 60) or 60))
        vol_lbl = QLabel(f"{self.rp_chime_vol.value()}%")
        self.rp_chime_vol.valueChanged.connect(lambda val: vol_lbl.setText(f"{val}%"))
        vol_row = QHBoxLayout()
        vol_row.setSpacing(10)
        vol_row.addWidget(self.rp_chime_vol, 1)
        vol_row.addWidget(vol_lbl)
        chime_grid.addLayout(vol_row, 2, 1, 1, 2)
        chime_grid.setColumnStretch(3, 1)
        chime_box = QWidget()
        chime_box.setLayout(chime_grid)
        pv.addWidget(chime_box)
        self.chk_rp_pomo_chime.toggled.connect(chime_box.setEnabled)
        chime_box.setEnabled(self.chk_rp_pomo_chime.isChecked())
        pomo_box = indented(pv)
        pomo_card.addWidget(pomo_box)

        place = _group("Where it sits")
        pf = QFormLayout()
        self.rp_corner = combo([(tx("Top right"), "top-right"), (tx("Top left"), "top-left"),
                                (tx("Bottom right"), "bottom-right"), (tx("Bottom left"), "bottom-left")], rp["position"])
        pf.addRow(tx("Corner:"), self.rp_corner)
        self.chk_rp_drag = QCheckBox(tx("Drag it with the ⋮ handle (double-click the handle to reset)"))
        self.chk_rp_drag.setChecked(bool(rp["draggable"]))
        if not touch.narrow():          # the handle needs a mouse
            pf.addRow(self.chk_rp_drag)
        place.setLayout(pf)
        layout.addWidget(place)

        def sync(*_):
            on = self.chk_rp_enabled.isChecked()
            for w in (self.chk_rp_retention, self.chk_rp_time, self.chk_rp_progress, self.chk_rp_pomo, place):
                w.setEnabled(on)
            ret.setEnabled(on and self.chk_rp_retention.isChecked())
            fin.setEnabled(on and self.chk_rp_time.isChecked())
            pomo_box.setEnabled(on and self.chk_rp_pomo.isChecked())
            self.chk_rp_pomo_drift.setEnabled(self.chk_time_enabled.isChecked())
            graph_on = self.rp_style.currentData() == "graph"
            self.rp_span.setEnabled(graph_on)
            self.rp_smooth.setEnabled(graph_on)
            note.setVisible(not self.chk_time_enabled.isChecked())
        for sig in (self.chk_rp_enabled.toggled, self.chk_rp_retention.toggled, self.chk_rp_time.toggled,
                    self.chk_time_enabled.toggled, self.rp_style.currentIndexChanged, self.chk_rp_pomo.toggled):
            sig.connect(sync)
        # At least one part stays on: switching one off while the other is off turns that one on.
        self.chk_rp_retention.toggled.connect(
            lambda on: None if on or self.chk_rp_time.isChecked() else self.chk_rp_time.setChecked(True))
        self.chk_rp_time.toggled.connect(
            lambda on: None if on or self.chk_rp_retention.isChecked() else self.chk_rp_retention.setChecked(True))
        sync()

        # Preview: the real pill and its hover panel, drawn from sample numbers
        self._ring_n = 0

        def pill_html():
            overrides = {
                "show_retention": self.chk_rp_retention.isChecked(),
                "retention_style": self.rp_style.currentData(),
                "target_retention": self.rp_target.value(),
                "window": self.rp_window.currentData(),
                "rolling_window": self.rp_span.value(),
                "smoothing": self.rp_smooth.value(),
                "show_time_left": self.chk_rp_time.isChecked(),
                "focus_cue": self.chk_rp_focus.isChecked(),
                "min_reviews_to_show": 0,
                "pomo": self.chk_rp_pomo.isChecked(),
                "progress": self.chk_rp_progress.isChecked(),
            }
            night = _is_dark_mode()
            payload = review_pill.preview_payload(overrides, night, self.rp_show_as.currentData() == "left")
            photo = None
            try:      # the background photo, if it shows behind reviews
                bc = background._cfg()
                if bc["background_enabled"] and bc["background_in_review"]:
                    photo = (background.current_path(), bc["background_opacity_review"])
            except Exception:
                photo = None
            return review_pill.preview_page(payload, self.rp_corner.currentData(), night, photo)

        self.rp_preview = _HtmlPreview(372, pill_html, base_dir=os.path.dirname(os.path.abspath(__file__)))
        head = QHBoxLayout()
        cap = QLabel(tx("Preview, with sample numbers. Hovering Live Stats opens this panel."))
        cap.setStyleSheet("color: gray;")
        head.addWidget(cap, 1)
        ring_btn = QPushButton(tx("Show the ring"))
        ring_btn.setToolTip(tx("The ring drawn around Live Stats after each answer: green when the card took no\n"
                            "longer than usual, amber when it did."))

        def play_ring():
            style = self.rp_ring.currentData()
            if style == "off":
                return
            self._ring_n += 1
            kind = "focus" if self._ring_n % 2 else "slow"
            self.rp_preview.run_js(review_pill.preview_ring_js(kind, style, self._ring_n))
        ring_btn.clicked.connect(play_ring)
        self.rp_ring.currentIndexChanged.connect(lambda *_: ring_btn.setEnabled(self.rp_ring.currentData() != "off"))
        ring_btn.setEnabled(self.rp_ring.currentData() != "off")
        head.addWidget(ring_btn)
        prev_card = QFrame()
        prev_card.setObjectName("hmCard")
        pcl = QVBoxLayout(prev_card)
        pcl.setContentsMargins(12, 12, 12, 10)
        pcl.setSpacing(8)
        pcl.addWidget(self.rp_preview)
        pcl.addLayout(head)
        layout.insertWidget(0, prev_card)
        for sig in (self.chk_rp_retention.toggled, self.rp_style.currentIndexChanged, self.rp_target.valueChanged,
                    self.rp_window.currentIndexChanged, self.rp_span.valueChanged, self.rp_smooth.valueChanged,
                    self.chk_rp_time.toggled, self.chk_rp_focus.toggled, self.rp_show_as.currentIndexChanged,
                    self.rp_corner.currentIndexChanged, self.chk_rp_pomo.toggled, self.chk_rp_progress.toggled):
            sig.connect(self.rp_preview.refresh)

        layout.addStretch()
        widget.setLayout(layout)
        return widget

    def create_background_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()
        layout.setSpacing(10)

        self.chk_bg_enabled = QCheckBox(tx("Show a background photo"))
        self.chk_bg_enabled.setToolTip(tx("A faint photo behind the deck list, overview and review screen."))
        self.chk_bg_enabled.setChecked(bool(self.cfg.get("background_enabled", False)))
        layout.addWidget(self.chk_bg_enabled)

        PW, PH = 232, 130               # the preview: the photo at the strength chosen
        night = _is_dark_mode()

        def slider(key, default):
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(0, 100)
            sl.setValue(int(round(float(self.cfg.get(key, default)) * 100)))
            lab = QLabel(f"{sl.value()}%")
            lab.setFixedWidth(38)
            lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            sl.valueChanged.connect(lambda v: lab.setText(f"{v}%"))
            return sl, lab

        body = QWidget()
        bl = QHBoxLayout(body)
        bl.setContentsMargins(24, 2, 0, 0)
        bl.setSpacing(20)

        left = QVBoxLayout()
        left.setSpacing(6)
        self.bg_preview = QLabel()
        self.bg_preview.setFixedSize(PW, PH)
        left.addWidget(self.bg_preview)
        self.bg_today = QLabel()            # the photographer, or today's photo from your folder
        self.bg_today.setStyleSheet("color: gray; font-size: 11px")
        self.bg_today.setFixedWidth(PW)
        left.addWidget(self.bg_today)
        left.addStretch(1)
        bl.addLayout(left)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        r = 0
        self.bg_source = QComboBox()

        def sources(now=None):
            """The photos that are here, and the one picked even if it isn't yet."""
            now = now or self.bg_source.currentData()
            names = background.named_photos()
            stem = str(now).split(":")[-1]
            if stem in background.BUILTIN and stem not in dict(names):
                names.append((stem, background.BUILTIN[stem]))
            self.bg_source.blockSignals(True)
            self.bg_source.clear()
            self.bg_source.addItem(tx("My photos"), "mine")
            self.bg_source.insertSeparator(1)
            for key, label in names:
                self.bg_source.addItem(label, f"builtin:{key}")
            self.bg_source.insertSeparator(self.bg_source.count())
            self.bg_source.addItem(tx("Get more…"), "more")
            self.bg_source.setCurrentIndex(max(0, self.bg_source.findData(now)))
            self.bg_source.blockSignals(False)
        self._fill_sources = sources
        self.bg_source.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.bg_source.setMinimumContentsLength(12)
        sources(self.cfg.get("background_source", "builtin:dusk"))
        self.bg_source.setToolTip(tx("A built-in photo, or your own photos from the folder (Open folder)."))
        grid.addWidget(QLabel(tx("Photo")), r, 0)
        grid.addWidget(self.bg_source, r, 1, 1, 2)
        r += 1
        self.bg_rotation = QComboBox()
        self.bg_rotation.addItem(tx("Every day"), "daily")
        self.bg_rotation.addItem(tx("Each time Anki opens"), "launch")
        self.bg_rotation.addItem(tx("Keep one photo"), "fixed")
        self.bg_rotation.setToolTip(tx("Every day: changes when your next day starts (Preferences › Review),\n"
                                    "and shows every photo once before repeating any."))
        self.bg_rotation.setCurrentIndex(max(0, self.bg_rotation.findData(self.cfg.get("background_rotation", "daily"))))
        rot_label = QLabel(tx("New photo"))
        grid.addWidget(rot_label, r, 0)
        grid.addWidget(self.bg_rotation, r, 1, 1, 2)
        r += 1
        self.bg_image = QComboBox()
        image_label = QLabel(tx("Keep"))
        grid.addWidget(image_label, r, 0)
        grid.addWidget(self.bg_image, r, 1, 1, 2)
        r += 1
        self.bg_main, main_val = slider("background_opacity_main", 0.6)
        self.bg_main.setToolTip(tx("The deck list, overview, and top and bottom bars."))
        grid.addWidget(QLabel(tx("Home screens")), r, 0)
        grid.addWidget(self.bg_main, r, 1)
        grid.addWidget(main_val, r, 2)
        r += 1
        self.chk_bg_review = QCheckBox(tx("Review screen"))
        self.chk_bg_review.setChecked(bool(self.cfg.get("background_in_review", True)))
        self.bg_review, review_val = slider("background_opacity_review", 0.1)
        self.bg_review.setToolTip(tx("Kept low so cards stay easy to read."))
        grid.addWidget(self.chk_bg_review, r, 0)
        grid.addWidget(self.bg_review, r, 1)
        grid.addWidget(review_val, r, 2)
        r += 1
        self.chk_bg_bars = QCheckBox(tx("Top and bottom bars"))
        self.chk_bg_bars.setChecked(bool(self.cfg.get("background_on_bars", True)))
        grid.addWidget(self.chk_bg_bars, r, 0, 1, 3)
        r += 1
        mine_btns = QHBoxLayout()
        mine_btns.addStretch(1)
        self.bg_next = QPushButton(tx("Next photo"))
        self.bg_next.setToolTip(tx("Switch now. The new photo stays for the rest of the day."))
        folder_btn = QPushButton(tx("Open folder"))
        folder_btn.setToolTip(tx("Add or remove photos here (JPG, PNG, WebP)."))
        for btn in (self.bg_next, folder_btn):
            btn.setAutoDefault(False)
            mine_btns.addWidget(btn)
        grid.addLayout(mine_btns, r, 0, 1, 3)
        right = QVBoxLayout()
        right.addLayout(grid)
        right.addStretch(1)
        bl.addLayout(right, 1)
        layout.addWidget(body)

        self.bg_copy = QPushButton(widget)
        layout.addWidget(self.bg_copy, 0, Qt.AlignmentFlag.AlignLeft)
        self.bg_note = QLabel(widget)
        self.bg_note.setWordWrap(True)
        self.bg_note.setStyleSheet("color: gray;")
        layout.addWidget(self.bg_note)

        def fill():
            files = background.photos()
            keep = self.bg_image.currentData() or self.cfg.get("background_image", "")
            self.bg_image.blockSignals(True)
            self.bg_image.clear()
            for f in files:
                self.bg_image.addItem(f, f)
            self.bg_image.setCurrentIndex(max(0, self.bg_image.findData(keep)))
            self.bg_image.blockSignals(False)
            other = background.other_addon()
            n = len(other["photos"]) if other else 0
            self.bg_copy.setText(txn(n, "Copy {n} photo from {name}", "Copy {n} photos from {name}", name=other["name"] if other else ""))
            self.bg_copy.setVisible(n > 0)
            notes = []
            if not files and self.bg_source.currentData() == "mine":
                notes.append(tx("The folder is empty. Add photos to it with Open folder."))
            if other and other["enabled"]:
                notes.append(tx("Turn off {name} in Tools › Add-ons so the two photos don't stack.", name=other["name"]))
            self.bg_note.setText("\n".join(notes))
            self.bg_note.setVisible(bool(notes))
            sync()

        scaled = {}         # path -> the photo cropped to the preview (at 2x, for sharp screens)
        shown = {"path": None, "visible": False}

        def draw_preview():
            if not shown["visible"]:
                return
            path = shown["path"]
            img = None
            if self.chk_bg_enabled.isChecked():
                if path not in scaled:
                    raw = QImage()
                    if path:
                        r = QImageReader(path)      # scaled while it's read: much quicker than reading it whole
                        size = r.size()
                        if size.isValid():
                            r.setScaledSize(size.scaled(PW * 2, PH * 2, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
                            raw = r.read()
                        else:
                            raw = pictures.read(path, PW * 2, PH * 2) or raw
                    scaled[path] = None if raw.isNull() else raw
                img = scaled[path]
            pm = QPixmap(PW * 2, PH * 2)
            pm.setDevicePixelRatio(2)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(0, 0, PW, PH), 9, 9)
            p.setClipPath(clip)
            p.fillRect(QRectF(0, 0, PW, PH), QColor("#2c2c2c" if night else "#f5f5f5"))   # Anki's canvas
            if img is not None and self.chk_bg_enabled.isChecked():
                p.setOpacity(self.bg_main.value() / 100.0)
                sw, sh = img.width(), img.height()
                k = min(sw / PW, sh / PH)
                p.drawImage(QRectF(0, 0, PW, PH), img, QRectF((sw - PW * k) / 2, (sh - PH * k) / 2, PW * k, PH * k))
                p.setOpacity(1)
            p.setClipping(False)
            p.setPen(QPen(QColor("#3a3a3e" if night else "#dcdce1"), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(0.5, 0.5, PW - 1, PH - 1), 9, 9)
            p.end()
            self.bg_preview.setPixmap(pm)

        def show_preview(path):
            shown["path"] = path
            draw_preview()

        def _on_preview_shown():
            shown["visible"] = True
            draw_preview()
        _when_first_shown(self.bg_preview, _on_preview_shown)

        def sync(*_):
            on = self.chk_bg_enabled.isChecked()
            mine = self.bg_source.currentData() == "mine"
            have = bool(background.photos())
            fixed = self.bg_rotation.currentData() == "fixed"
            for w in (self.bg_source, self.bg_rotation, self.bg_image, self.bg_main, self.chk_bg_review,
                      self.bg_review, self.chk_bg_bars, self.bg_next, folder_btn):
                w.setEnabled(on)
            for w in (self.bg_rotation, rot_label):         # only your own photos rotate
                w.setVisible(mine)
            for w in (self.bg_image, image_label):
                w.setVisible(mine and fixed)
            self.bg_review.setEnabled(on and self.chk_bg_review.isChecked())
            review_val.setEnabled(on and self.chk_bg_review.isChecked())
            self.bg_next.setVisible(mine and not fixed)
            self.bg_next.setEnabled(on and have)
            folder_btn.setVisible(mine)
            if not mine:
                stem = self.bg_source.currentData().split(":", 1)[1]
                self.bg_today.setText(background.credit_text(stem))
                show_preview(background.card_file(stem))
                return
            st = None if fixed else background.current()    # None until switched on and saved
            if fixed and self.bg_image.currentData():
                st = self.bg_image.currentData()
            if not have:
                self.bg_today.setText("")
            elif st in background.photos():
                self.bg_today.setText(st if fixed else tx("Today: {name}", name=st))
            else:
                self.bg_today.setText(txn(len(background.photos()), "{n} photos in the folder", "{n} photos in the folder"))
            show_preview(os.path.join(background.FOLDER, st) if st in background.photos() else None)

        def next_photo():
            if not self.cfg.get("background_enabled"):
                return
            background.next_photo()
            sync()

        def copy():
            n = background.copy_from_other()
            tooltip(txn(n, "Copied {n} photo.", "Copied {n} photos."), parent=self)
            fill()

        self.bg_next.clicked.connect(next_photo)
        folder_btn.clicked.connect(lambda: openFolder(background.FOLDER))
        self.bg_copy.clicked.connect(copy)
        for sig in (self.chk_bg_enabled.toggled, self.chk_bg_review.toggled, self.bg_rotation.currentIndexChanged,
                    self.bg_image.currentIndexChanged):
            sig.connect(sync)
        self.bg_main.valueChanged.connect(lambda *_: draw_preview())
        picked = [self.bg_source.currentData()]

        def source_changed(*_):
            if self.bg_source.currentData() == "more":      # not a photo: back to the one picked, and open the window
                self.bg_source.blockSignals(True)
                self.bg_source.setCurrentIndex(max(0, self.bg_source.findData(picked[0])))
                self.bg_source.blockSignals(False)
                QTimer.singleShot(0, self._more_photos)
                return
            picked[0] = self.bg_source.currentData()
            fill()
        self.bg_source.currentIndexChanged.connect(source_changed)
        fill()

        layout.addStretch()
        widget.setLayout(layout)
        return widget

    def create_browser_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()

        # Each part is its own card on the page (see the page list): Browser, Tag Colors, Theme
        browser_group = _group("Browser")
        bl = QVBoxLayout()
        browser_group.setLayout(bl)
        layout.addWidget(browser_group)

        # Enable browser theme checkbox
        self.chk_browser_theme = QCheckBox(tx("Enable card browser theme"))
        self.chk_browser_theme.setToolTip(tx("Apply modern theme styling to the card browser window."))
        self.chk_browser_theme.setChecked(self.cfg.get("enable_browser_theme", True))
        bl.addWidget(self.chk_browser_theme)

        # Enable editor theme checkbox (browser edit panel + add cards window)
        self.chk_editor_theme = QCheckBox(tx("Enable note editor theme"))
        self.chk_editor_theme.setToolTip(tx("Style the note editor fields (browser edit panel and Add Cards window).\nTakes effect for newly opened editors."))
        self.chk_editor_theme.setChecked(self.cfg.get("enable_editor_theme", True))
        bl.addWidget(self.chk_editor_theme)

        self.chk_state_icons = QCheckBox(tx("Show card state symbols (‖ suspended, ● buried, ★ marked)"))
        self.chk_state_icons.setToolTip(tx("Drawn before the first column. Takes effect for newly opened browsers."))
        self.chk_state_icons.setChecked(self.cfg.get("browser_state_icons", True))
        bl.addWidget(self.chk_state_icons)

        bform = QFormLayout()
        bform.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        bform.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        bform.setContentsMargins(0, 4, 0, 0)
        bl.addLayout(bform)

        # Row spacing option
        self.browser_spacing_combo = QComboBox()
        self.browser_spacing_combo.addItem(tx("Comfortable"), "comfortable")
        self.browser_spacing_combo.addItem(tx("Compact"), "compact")
        self.browser_spacing_combo.addItem(tx("Tight"), "tight")
        current_spacing = self.cfg.get("browser_row_spacing", "comfortable")
        spacing_index = {"comfortable": 0, "compact": 1, "tight": 2}.get(current_spacing, 0)
        self.browser_spacing_combo.setCurrentIndex(spacing_index)
        bform.addRow(tx("Row spacing:"), self.browser_spacing_combo)

        self.browser_tags_combo = QComboBox()
        self.browser_tags_combo.addItem(tx("Full tags (A::B::C)"), "full")
        self.browser_tags_combo.addItem(tx("Last part only (C)"), "leaf")
        self.browser_tags_combo.addItem(tx("Arrows (A › B › C)"), "arrows")
        tags_index = self.browser_tags_combo.findData(self.cfg.get("browser_tag_display", "full"))
        self.browser_tags_combo.setCurrentIndex(max(tags_index, 0))
        self.browser_tags_combo.setToolTip(tx("Takes effect for newly opened browsers."))
        bform.addRow(tx("Tags column:"), self.browser_tags_combo)

        # Elemental Browser (beta): a separate browser, see elemental_browser.py
        beta_group = _group("Elemental Browser (beta)")
        beta_layout = QVBoxLayout()
        self.chk_beta_browser = QCheckBox(tx("Turn on Elemental Browser"))
        self.chk_beta_browser.setChecked(self.cfg.get("beta_elemental_browser", False))
        beta_layout.addWidget(self.chk_beta_browser)
        self.chk_eb_toolbar = QCheckBox(tx("Show in the top bar"))
        self.chk_eb_toolbar.setChecked(self.cfg.get("eb_toolbar", False))
        self.chk_eb_toolbar.setEnabled(self.chk_beta_browser.isChecked())
        self.chk_beta_browser.toggled.connect(self.chk_eb_toolbar.setEnabled)
        if not touch.phone():       # there it takes Browse's place
            beta_layout.addWidget(self.chk_eb_toolbar)
        # Tag suggestions in the card panel (ai_tagger.py): on/off, and the parent tag they come from
        self.chk_eb_tagger = QCheckBox(tx("Suggest tags"))
        self.chk_eb_tagger.setChecked(bool(self.cfg.get("eb_tagger")))
        beta_layout.addWidget(self.chk_eb_tagger)
        tag_row = QWidget()
        trl = QHBoxLayout(tag_row)
        trl.setContentsMargins(28, 0, 0, 0)
        trl.addWidget(QLabel(tx("Your tags:")))
        cur_base = str(self.cfg.get("eb_tag_base") or "").strip().strip(":")

        def parents():
            try:
                out = _eb().tag_parents(mw.col) if mw.col else []
            except Exception:
                out = []
            if cur_base and cur_base.lower() not in {x.lower() for x in out}:
                out = [cur_base] + out
            return out
        self.eb_tag_base_combo = _LazyCombo(parents)     # goes through every tag: only once it's opened
        self.eb_tag_base_combo.setEditable(True)
        self.eb_tag_base_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.eb_tag_base_combo.setMinimumWidth(300)
        self.eb_tag_base_combo.setCurrentText(cur_base)
        if self.eb_tag_base_combo.lineEdit() is not None:
            self.eb_tag_base_combo.lineEdit().setPlaceholderText(tx("Pick a tag"))
        comp = self.eb_tag_base_combo.completer()
        if comp is not None:
            comp.setFilterMode(Qt.MatchFlag.MatchContains)
            comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        trl.addWidget(self.eb_tag_base_combo)
        trl.addStretch(1)
        beta_layout.addWidget(tag_row)
        tag_note = QLabel(tx("For adding your own tags to a deck, like your school's lectures. "
                          "Learns from the ones you add. Needs AI search."))
        tag_note.setWordWrap(True)
        tag_note.setStyleSheet("color: gray; margin-left: 28px;")
        beta_layout.addWidget(tag_note)

        def tagger_enabled():
            on = self.chk_beta_browser.isChecked()
            self.chk_eb_tagger.setEnabled(on)
            tag_row.setEnabled(on and self.chk_eb_tagger.isChecked())
            tag_note.setEnabled(on and self.chk_eb_tagger.isChecked())
        self.chk_beta_browser.toggled.connect(lambda _v: tagger_enabled())
        self.chk_eb_tagger.toggled.connect(lambda _v: tagger_enabled())
        tagger_enabled()
        beta_note = QLabel(tx("Opens from Tools → Elemental Browser, or the top bar. Anki's browser stays the same."))
        beta_note.setWordWrap(True)
        beta_note.setStyleSheet("color: gray;")
        beta_layout.addWidget(beta_note)
        beta_group.setLayout(beta_layout)
        layout.addWidget(beta_group)

        # Tag colors (right-click a tag in the sidebar → Set Tag Color); see tag_colors.py
        tag_group = _group("Tag colors")
        tag_layout = QVBoxLayout()
        self.chk_tag_sidebar = QCheckBox(tx("Color tags in the sidebar"))
        self.chk_tag_sidebar.setChecked(self.cfg.get("tag_colors_sidebar", True))
        tag_layout.addWidget(self.chk_tag_sidebar)
        self.chk_tag_dots = QCheckBox(tx("Color dots in the card list"))
        self.chk_tag_dots.setChecked(self.cfg.get("tag_colors_dots", True))
        tag_layout.addWidget(self.chk_tag_dots)
        self.chk_tag_inherit = QCheckBox(tx("Subtags use their parent's color"))
        self.chk_tag_inherit.setChecked(self.cfg.get("tag_colors_inherit", True))
        tag_layout.addWidget(self.chk_tag_inherit)
        tag_group.setLayout(tag_layout)
        layout.addWidget(tag_group)

        # Theme selection group
        theme_group = _group("Theme")
        theme_layout = QVBoxLayout()

        # Theme dropdown — lists theme families; each swaps between a dark and a
        # light variant automatically to match Anki's current mode.
        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel(tx("Theme:")))
        self.browser_theme_combo = QComboBox()
        current_family = _theme_family_for_key(self.cfg.get("browser_color_theme", "default"))
        theme_index = 0
        for i, (key, fam) in enumerate(THEME_FAMILIES.items()):
            self.browser_theme_combo.addItem(fam["name"], key)
            if key == current_family:
                theme_index = i
        self.browser_theme_combo.setCurrentIndex(theme_index)
        self.browser_theme_combo.currentIndexChanged.connect(self._update_theme_preview)
        self.browser_theme_combo.currentIndexChanged.connect(self._load_theme_to_custom)
        theme_row.addWidget(self.browser_theme_combo)
        theme_row.addStretch()
        theme_layout.addLayout(theme_row)

        # Preview: sample rows drawn the way the browser draws them
        self.browser_preview = _BrowserPreview()
        theme_layout.addWidget(self.browser_preview)
        preview_note = QLabel(tx("Clozes are colored by number. Suspended, buried and marked cards get a tint and a "
                              "symbol, flags tint the whole row. Follows Anki's light/dark mode."))
        preview_note.setWordWrap(True)
        preview_note.setStyleSheet("color: gray;")
        theme_layout.addWidget(preview_note)
        for sig in (self.browser_spacing_combo.currentIndexChanged, self.chk_state_icons.toggled,
                    self.browser_tags_combo.currentIndexChanged, self.chk_tag_dots.toggled):
            sig.connect(lambda *_a: self._update_theme_preview())

        theme_group.setLayout(theme_layout)
        layout.addWidget(theme_group)

        # Custom colors: folded away under the theme, like the main Theme page's
        self.chk_custom_colors = QCheckBox(tx("Use custom colors (override preset theme)"))
        self.chk_custom_colors.setChecked(self.cfg.get("browser_custom_colors", False))
        custom_group = QWidget()
        custom_group.setObjectName("hmCardBody")
        custom_layout = QVBoxLayout()
        custom_layout.setContentsMargins(0, 0, 0, 0)

        # Initialize browser color inputs dict
        self.browser_color_inputs = {}
        self.browser_color_btns = {}

        # Card state colors
        state_colors = _group("Card states")
        state_layout = QGridLayout()
        state_color_defs = [
            ("browser_bg_primary", tx("Background:"), self.cfg.get("browser_bg_primary", "#1e1e1e")),
            ("browser_bg_secondary", tx("Alt row:"), self.cfg.get("browser_bg_secondary", "#252525")),
            ("browser_text_normal", tx("Text:"), self.cfg.get("browser_text_normal", "#e0e0e0")),
            ("browser_selection", tx("Selection:"), self.cfg.get("browser_selection", "#8e44ad")),
        ]
        for row, (key, label, default) in enumerate(state_color_defs):
            state_layout.addWidget(QLabel(label), row, 0)
            color_input = QLineEdit()
            color_input.setText(self.cfg.get(key, default))
            color_input.setFixedWidth(70)
            color_input.textChanged.connect(lambda t, k=key: self._on_browser_color_changed(k, t))
            self.browser_color_inputs[key] = color_input
            state_layout.addWidget(color_input, row, 1)
            color_btn = QPushButton()
            color_btn.setFixedSize(24, 24)
            color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            color_btn.setStyleSheet(f"background-color: {self.cfg.get(key, default)}; border: 1px solid #888; border-radius: 4px;")
            color_btn.clicked.connect(lambda checked, k=key: self._pick_browser_color(k))
            self.browser_color_btns[key] = color_btn
            state_layout.addWidget(color_btn, row, 2)
        state_colors.setLayout(state_layout)
        custom_layout.addWidget(state_colors)

        # Suspended/Buried/Marked colors
        special_colors = _group("Suspended / buried / marked")
        special_layout = QGridLayout()
        special_color_defs = [
            ("browser_bg_suspended", tx("Suspended BG:"), self.cfg.get("browser_bg_suspended", "#3a2f1a")),
            ("browser_text_suspended", tx("Suspended text:"), self.cfg.get("browser_text_suspended", "#d4af37")),
            ("browser_bg_buried", tx("Buried BG:"), self.cfg.get("browser_bg_buried", "#1a2a3a")),
            ("browser_text_buried", tx("Buried text:"), self.cfg.get("browser_text_buried", "#6c91b0")),
            ("browser_bg_marked", tx("Marked BG:"), self.cfg.get("browser_bg_marked", "#3a1a3a")),
            ("browser_text_marked", tx("Marked text:"), self.cfg.get("browser_text_marked", "#c792ea")),
        ]
        for row, (key, label, default) in enumerate(special_color_defs):
            special_layout.addWidget(QLabel(label), row, 0)
            color_input = QLineEdit()
            color_input.setText(self.cfg.get(key, default))
            color_input.setFixedWidth(70)
            color_input.textChanged.connect(lambda t, k=key: self._on_browser_color_changed(k, t))
            self.browser_color_inputs[key] = color_input
            special_layout.addWidget(color_input, row, 1)
            color_btn = QPushButton()
            color_btn.setFixedSize(24, 24)
            color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            color_btn.setStyleSheet(f"background-color: {self.cfg.get(key, default)}; border: 1px solid #888; border-radius: 4px;")
            color_btn.clicked.connect(lambda checked, k=key: self._pick_browser_color(k))
            self.browser_color_btns[key] = color_btn
            special_layout.addWidget(color_btn, row, 2)
        special_colors.setLayout(special_layout)
        custom_layout.addWidget(special_colors)

        # Flag colors
        flag_colors = _group("Flag colors")
        flag_layout = QGridLayout()
        flag_color_defs = [
            ("browser_flag_1", tx("Flag 1 (red):"), self.cfg.get("browser_flag_1", "#e25555")),
            ("browser_flag_2", tx("Flag 2 (orange):"), self.cfg.get("browser_flag_2", "#ff9632")),
            ("browser_flag_3", tx("Flag 3 (green):"), self.cfg.get("browser_flag_3", "#32cd32")),
            ("browser_flag_4", tx("Flag 4 (blue):"), self.cfg.get("browser_flag_4", "#56b4e9")),
            ("browser_flag_5", tx("Flag 5 (pink):"), self.cfg.get("browser_flag_5", "#ff82ab")),
            ("browser_flag_6", tx("Flag 6 (teal):"), self.cfg.get("browser_flag_6", "#009688")),
            ("browser_flag_7", tx("Flag 7 (purple):"), self.cfg.get("browser_flag_7", "#7c4dff")),
        ]
        for row, (key, label, default) in enumerate(flag_color_defs):
            flag_layout.addWidget(QLabel(label), row, 0)
            color_input = QLineEdit()
            color_input.setText(self.cfg.get(key, default))
            color_input.setFixedWidth(70)
            color_input.textChanged.connect(lambda t, k=key: self._on_browser_color_changed(k, t))
            self.browser_color_inputs[key] = color_input
            flag_layout.addWidget(color_input, row, 1)
            color_btn = QPushButton()
            color_btn.setFixedSize(24, 24)
            color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            color_btn.setStyleSheet(f"background-color: {self.cfg.get(key, default)}; border: 1px solid #888; border-radius: 4px;")
            color_btn.clicked.connect(lambda checked, k=key: self._pick_browser_color(k))
            self.browser_color_btns[key] = color_btn
            flag_layout.addWidget(color_btn, row, 2)
        flag_colors.setLayout(flag_layout)
        custom_layout.addWidget(flag_colors)

        custom_group.setLayout(custom_layout)
        fold_btn = QToolButton()
        fold_btn.setObjectName("hmFold")
        fold_btn.setCheckable(True)
        fold_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        fold_btn.setArrowType(Qt.ArrowType.RightArrow)
        fold_btn.setText(tx("Customize colors"))
        fold_body = QWidget(theme_group)
        fold_body.setObjectName("hmCardBody")
        fbl = QVBoxLayout(fold_body)
        fbl.setContentsMargins(0, 0, 0, 0)
        fbl.addWidget(self.chk_custom_colors)
        fbl.addWidget(custom_group)
        fold_body.setVisible(self.chk_custom_colors.isChecked())
        if self.chk_custom_colors.isChecked():
            fold_btn.setChecked(True)
            fold_btn.setArrowType(Qt.ArrowType.DownArrow)

        def _fold(on):
            fold_body.setVisible(on)
            fold_btn.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        fold_btn.toggled.connect(_fold)
        theme_layout.addWidget(fold_btn)
        theme_layout.addWidget(fold_body)

        # Enable/disable based on checkboxes
        self.chk_browser_theme.toggled.connect(theme_group.setEnabled)
        self.chk_browser_theme.toggled.connect(self.chk_custom_colors.setEnabled)
        self.chk_browser_theme.toggled.connect(lambda checked: custom_group.setEnabled(checked and self.chk_custom_colors.isChecked()))
        self.chk_custom_colors.toggled.connect(custom_group.setEnabled)
        self.chk_custom_colors.toggled.connect(self._update_theme_preview)

        theme_group.setEnabled(self.chk_browser_theme.isChecked())
        self.chk_custom_colors.setEnabled(self.chk_browser_theme.isChecked())
        custom_group.setEnabled(self.chk_browser_theme.isChecked() and self.chk_custom_colors.isChecked())

        self._update_theme_preview()

        layout.addStretch()
        widget.setLayout(layout)
        return widget

    def _load_theme_to_custom(self):
        """Load selected preset theme colors into custom color inputs.

        The combo holds a family key; load the variant matching Anki's mode so
        the custom fields start from what the user actually sees.
        """
        family_key = self.browser_theme_combo.currentData()
        theme_key = _theme_variant_key(family_key, _is_dark_mode())
        if theme_key and theme_key in BROWSER_THEMES:
            theme = BROWSER_THEMES[theme_key]
            mappings = {
                "browser_bg_primary": "bg_primary",
                "browser_bg_secondary": "bg_secondary",
                "browser_bg_suspended": "bg_suspended",
                "browser_bg_buried": "bg_buried",
                "browser_bg_marked": "bg_marked",
                "browser_text_normal": "text_normal",
                "browser_text_suspended": "text_suspended",
                "browser_text_buried": "text_buried",
                "browser_text_marked": "text_marked",
                "browser_selection": "selection",
                "browser_flag_1": "flag_1",
                "browser_flag_2": "flag_2",
                "browser_flag_3": "flag_3",
                "browser_flag_4": "flag_4",
                "browser_flag_5": "flag_5",
                "browser_flag_6": "flag_6",
                "browser_flag_7": "flag_7",
            }
            for cfg_key, theme_key_name in mappings.items():
                if cfg_key in self.browser_color_inputs:
                    color = theme.get(theme_key_name, "#888888")
                    self.browser_color_inputs[cfg_key].setText(color)
                    if cfg_key in self.browser_color_btns:
                        self.browser_color_btns[cfg_key].setStyleSheet(f"background-color: {color}; border: 1px solid #888; border-radius: 4px;")

    def _on_browser_color_changed(self, key, text):
        if QColor.isValidColor(text) and key in self.browser_color_btns:
            self.browser_color_btns[key].setStyleSheet(f"background-color: {text}; border: 1px solid #888; border-radius: 4px;")
            self._update_theme_preview()

    def _pick_browser_color(self, key):
        current = self.browser_color_inputs[key].text()
        c = QColorDialog.getColor(QColor(current), self)
        if c.isValid():
            self.browser_color_inputs[key].setText(c.name())
            self.browser_color_btns[key].setStyleSheet(f"background-color: {c.name()}; border: 1px solid #888; border-radius: 4px;")

    def _update_theme_preview(self):
        # Check if using custom colors
        use_custom = hasattr(self, 'chk_custom_colors') and self.chk_custom_colors.isChecked()

        if use_custom and hasattr(self, 'browser_color_inputs'):
            # Use custom colors from inputs
            colors = {
                'bg_primary': self.browser_color_inputs.get('browser_bg_primary', QLineEdit()).text() or "#1e1e1e",
                'bg_secondary': self.browser_color_inputs.get('browser_bg_secondary', QLineEdit()).text() or "#252525",
                'bg_suspended': self.browser_color_inputs.get('browser_bg_suspended', QLineEdit()).text() or "#3a2f1a",
                'bg_buried': self.browser_color_inputs.get('browser_bg_buried', QLineEdit()).text() or "#1a2a3a",
                'bg_marked': self.browser_color_inputs.get('browser_bg_marked', QLineEdit()).text() or "#3a1a3a",
                'text_normal': self.browser_color_inputs.get('browser_text_normal', QLineEdit()).text() or "#e0e0e0",
                'text_suspended': self.browser_color_inputs.get('browser_text_suspended', QLineEdit()).text() or "#d4af37",
                'text_buried': self.browser_color_inputs.get('browser_text_buried', QLineEdit()).text() or "#6c91b0",
                'text_marked': self.browser_color_inputs.get('browser_text_marked', QLineEdit()).text() or "#c792ea",
                'selection': self.browser_color_inputs.get('browser_selection', QLineEdit()).text() or "#8e44ad",
                'flag_1': self.browser_color_inputs.get('browser_flag_1', QLineEdit()).text() or "#e25555",
                'flag_2': self.browser_color_inputs.get('browser_flag_2', QLineEdit()).text() or "#ff9632",
                'flag_3': self.browser_color_inputs.get('browser_flag_3', QLineEdit()).text() or "#32cd32",
                'flag_4': self.browser_color_inputs.get('browser_flag_4', QLineEdit()).text() or "#56b4e9",
                'flag_5': self.browser_color_inputs.get('browser_flag_5', QLineEdit()).text() or "#ff82ab",
                'flag_6': self.browser_color_inputs.get('browser_flag_6', QLineEdit()).text() or "#009688",
                'flag_7': self.browser_color_inputs.get('browser_flag_7', QLineEdit()).text() or "#7c4dff",
            }
        else:
            # Use preset theme colors — resolve the family to the variant that
            # matches Anki's current mode, so the preview shows what will apply.
            family_key = self.browser_theme_combo.currentData()
            theme_key = _theme_variant_key(family_key, _is_dark_mode())
            colors = BROWSER_THEMES.get(theme_key, BROWSER_THEMES["default"])

        if hasattr(self, "browser_preview"):
            self.browser_preview.apply(colors, self.browser_spacing_combo.currentData(),
                                       self.chk_state_icons.isChecked(), self.browser_tags_combo.currentData(),
                                       self.chk_tag_dots.isChecked())

    def _set_all_deck_checks(self, checked):
        """Set all deck selections to checked or unchecked."""
        if hasattr(self, "heatmap_deck_picker"):
            self.heatmap_deck_picker.set_all(checked)

    def _set_all_retention_deck_checks(self, checked):
        """Set all retention-scope deck selections to checked or unchecked."""
        if hasattr(self, "retention_deck_picker"):
            self.retention_deck_picker.set_all(checked)

    def save(self):
        try:
            self._do_save()
            touch.forget_decks()
        except Exception as e:
            traceback.print_exc()
            showInfo(tx("Elemental could not save settings:") + f"\n\n{e}\n\n"
                     + tx("Your other settings were not changed. Please report this on AnkiWeb."))

    def _do_save(self):
        ag = []
        if self.chk_rev.isChecked(): ag.append("reviews")
        if self.chk_time.isChecked(): ag.append("time_card")
        if self.chk_time_studied.isChecked(): ag.append("time_studied")
        if self.chk_ret.isChecked(): ag.append("retention")
        if self.chk_fut.isChecked(): ag.append("forecast")

        self.cfg['active_graphs_v14'] = ag
        self.cfg['reviews_rolling_avg']        = self.chk_rev_rolling.isChecked()
        self.cfg['reviews_rolling_avg_period'] = self.rev_rolling_period.value()
        self.cfg['time_rolling_avg']           = self.chk_time_rolling.isChecked()
        self.cfg['time_rolling_avg_period']    = self.time_rolling_period.value()
        self.cfg['time_studied_rolling_avg']        = self.chk_time_studied_rolling.isChecked()
        self.cfg['time_studied_rolling_avg_period'] = self.time_studied_rolling_period.value()
        self.cfg['ret_rolling_avg']            = self.chk_ret_rolling.isChecked()
        self.cfg['ret_rolling_avg_period']     = self.ret_rolling_period.value()
        self.cfg['forecast_rolling_avg']       = self.chk_fut_rolling.isChecked()
        self.cfg['forecast_rolling_avg_period']= self.fut_rolling_period.value()
        self.cfg['show_exam_markers'] = self.chk_exam_markers.isChecked()
        self.cfg['exam_countdown'] = self.chk_exam_countdown.isChecked()
        self.cfg['exam_countdown_days'] = self.exam_countdown_days.value()
        self.cfg['show_graph'] = self.chk_show_graph.isChecked()
        self.cfg['monochrome_text'] = self.chk_monochrome.isChecked()
        self.cfg['enable_shadows'] = self.chk_shadows.isChecked()
        self.cfg['enable_glass'] = self.chk_glass.isChecked()
        self.cfg['cell_shape'] = self.cell_shape_combo.currentData()
        self.cfg['heatmap_width'] = self.heatmap_width_slider.value()
        self.cfg['animations'] = self.animations_combo.currentData()
        self.cfg['card_milestones'] = self.chk_card_milestones.isChecked()
        self.cfg['deck_progress'] = self.chk_deck_progress.isChecked()
        self.cfg['milestone_steps'] = self.milestone_pills.values()
        self.cfg['deck_progress_steps'] = self.progress_pills.values()
        self.cfg['best_day_notify'] = self.chk_best_notify.isChecked()
        self.cfg['best_day_mark'] = self.chk_best_mark.isChecked()
        self.cfg['session_wrap'] = self.chk_session_wrap.isChecked()
        self.cfg['streak_marks'] = self.chk_streak_marks.isChecked()
        # never set and left as it was: stays automatic (on only without the graphics chip)
        if touch.phone():
            self.cfg["touch_taps"] = self.chk_touch_taps.isChecked()
            self.cfg["touch_full"] = self.chk_touch_full.isChecked()
            self.cfg["touch_swipe"] = self.chk_touch_swipe.isChecked()
            self.cfg["touch_sync"] = self.chk_touch_sync.isChecked()
            self.cfg["touch_color"] = self.chk_touch_color.isChecked()
            self.cfg["touch_pics"] = self.chk_touch_pics.isChecked()
        lp = self.chk_low_power.isChecked()
        self.cfg['low_power'] = None if self._low_power_auto is not None and lp == self._low_power_auto else lp
        self.cfg['enable_browser_theme'] = self.chk_browser_theme.isChecked()
        self.cfg['beta_elemental_browser'] = self.chk_beta_browser.isChecked()
        self.cfg['eb_toolbar'] = self.chk_eb_toolbar.isChecked()
        self.cfg['eb_tagger'] = self.chk_eb_tagger.isChecked()
        self.cfg['eb_tag_base'] = re.sub(r"\s+", "_", self.eb_tag_base_combo.currentText().strip()).strip(":")
        self.cfg['enable_editor_theme'] = self.chk_editor_theme.isChecked()
        self.cfg['browser_color_theme'] = self.browser_theme_combo.currentData()
        self.cfg['browser_row_spacing'] = self.browser_spacing_combo.currentData()
        self.cfg['browser_state_icons'] = self.chk_state_icons.isChecked()
        self.cfg['browser_tag_display'] = self.browser_tags_combo.currentData()
        self.cfg['browser_custom_colors'] = self.chk_custom_colors.isChecked()
        self.cfg['tag_colors_sidebar'] = self.chk_tag_sidebar.isChecked()
        self.cfg['tag_colors_dots'] = self.chk_tag_dots.isChecked()
        self.cfg['tag_colors_inherit'] = self.chk_tag_inherit.isChecked()
        if hasattr(self, "ak_size"):
            px = self.ak_size.value()
            self.cfg['anking_text_size'] = 0 if px == getattr(self, "_ak_own_size", 36) else px
            w = self.ak_column.value()
            self.cfg['anking_column'] = 0 if w == getattr(self, "_ak_own_column", 760) else w
        # colors set from the sidebar while this window was open: keep them
        self.cfg['tag_colors'] = (config_file.read(__name__) or {}).get('tag_colors', self.cfg.get('tag_colors', {}))

        # Save custom browser colors
        for key, inp in self.browser_color_inputs.items():
            color = inp.text().strip()
            if QColor.isValidColor(color):
                self.cfg[key] = color

        self.cfg['modern_deck_theme'] = self.chk_modern.isChecked()
        self.cfg['enable_deck_glass'] = self.chk_deck_glass.isChecked()
        self.cfg['show_deck_ratio'] = self.chk_ratio.isChecked()
        self.cfg['home_layout'] = "aether" if self.home_layout_combo.currentIndex() == 1 else "classic"
        self.cfg['language'] = self.language_combo.currentData() or ""
        share = tuple(c.isChecked() for c in (self.chk_sync_records, self.chk_sync_settings, self.chk_sync_theme))
        if share != self._sync_was:         # (left alone otherwise: they may be on in another Anki profile)
            self.cfg.update(zip(("sync_records", "sync_settings", "sync_theme"), share), sync_profile=mw.pm.name)
        self.cfg['home_greeting'] = self.chk_home_greet.isChecked()
        self.cfg['greeting_name'] = " ".join(self.greet_name.text().split())
        self.cfg['greeting_line'] = self.chk_greet_line.isChecked()
        self.cfg['deck_count_pills'] = self.chk_count_pills.isChecked()
        self.cfg['home_always_dark'] = self.chk_home_dark.isChecked()
        self.cfg['deck_list_width'] = self.deck_width_slider.value()
        self.cfg['replace_stats'] = self.chk_replace.isChecked()

        self.cfg['display_mode'] = self.mode_combo.currentData()
        self.cfg['avg_period'] = self.avg_combo.currentData()
        d = self.avg_start.date()
        self.cfg['avg_start'] = date(d.year(), d.month(), d.day()).isoformat()
        self.cfg['glass_opacity'] = self.opacity_slider.value() / 100.0
        self.cfg['glass_blur'] = self.blur_slider.value()

        # Intensity settings - convert slider back to exponent
        # Slider: 30-100, where higher = more visible low activity
        # Exponent: 1.0-0.3, where lower = more visible low activity
        self.cfg['color_gradient_mode'] = 'glow'
        self.cfg['glow_inverted'] = self.chk_glow_invert.isChecked()
        self.cfg['glow_contrast'] = self.glow_slider.value() / 100.0

        self.cfg['weeks_ahead'] = self.weeks_ahead_spin.value()
        self.cfg['week_start'] = self.week_start_combo.currentData() or "sun"
        self.cfg['separate_months'] = self.chk_sep_months.isChecked()
        self.cfg['forecast_shading'] = self.chk_forecast_shading.isChecked()

        self.cfg['retention_min'] = self.ret_min_input.value()
        self.cfg['retention_max'] = self.ret_max_input.value()
        self.cfg['exclude_new_cards_from_retention'] = self.chk_exclude_new_retention.isChecked()
        self.cfg['speed_min'] = self.speed_min_input.value()
        self.cfg['speed_max'] = self.speed_max_input.value()
        self.cfg['exclude_idle_cards'] = self.chk_exclude_idle.isChecked()
        self.cfg['idle_threshold_secs'] = self.idle_threshold_spin.value()

        for key, inp in self.color_inputs.items():
            color = inp.text().strip()
            if QColor.isValidColor(color):
                self.cfg[key] = color
        self.cfg['heatmap_theme'] = self._theme_key    # write_config keeps My colors while a theme is chosen
        rot = (self._rot_mode_val, self.rot_days.value(), self._rot_pool_val,
               tuple(self._rot_chosen), self._theme_key)
        self.cfg['theme_rotation'], self.cfg['theme_rotation_days'], self.cfg['theme_rotation_pool'] = rot[:3]
        self.cfg['theme_rotation_themes'] = list(self._rot_chosen) + self._rot_away
        if rot[0] != "off" and rot != self._rot_start:
            theme_rotation.restart(self.cfg)     # count from the theme chosen now
            self._rot_start = rot

        # Save custom heatmap mode settings
        self.cfg['show_mode_time']           = self.chk_show_time_mode.isChecked()
        self.cfg['show_mode_newcards']       = self.chk_show_nc_mode.isChecked()
        self.cfg['show_mode_focus']          = self.chk_show_focus_mode.isChecked()
        self.cfg['show_mode_retention']      = self.chk_show_ret_mode.isChecked()
        self.cfg['show_mode_speed']          = self.chk_show_speed_mode.isChecked()
        self.cfg['show_mode_journal']        = self.chk_show_journal_mode.isChecked()
        self.cfg['journal_deck']             = int(self.journal_deck_combo.currentData() or 0)
        self.cfg['color_scale_max_time']     = self.time_scale_spin.value()
        self.cfg['color_scale_max_newcards'] = self.nc_scale_spin.value()

        # Save deck filter settings
        self.cfg['show_overview_heatmap'] = self.chk_show_overview.isChecked()
        self.cfg['overview_filter_current_deck'] = self.chk_overview_filter.isChecked()
        self.cfg['heatmap_deck_filter_enabled'] = self.chk_deck_filter.isChecked()

        # Save selected decks for filtering
        hm_sel = self.heatmap_deck_picker.selected()
        self.cfg['heatmap_filtered_decks'] = [d_id for d_id in self.heatmap_deck_picker.names if d_id in hm_sel]

        # Save retention deck scope
        self.cfg['retention_deck_scope_enabled'] = self.chk_retention_scope.isChecked()
        ret_sel = self.retention_deck_picker.selected()
        self.cfg['retention_scope_decks'] = [d_id for d_id in self.retention_deck_picker.names if d_id in ret_sel]

        # Save FSRS simulation settings
        if getattr(self, "_fsrs_available", False):       # FSRS off in Anki: keep what was chosen
            self.cfg['fsrs_simulation_enabled'] = self.fc_mode_combo.currentData() == "fsrs"
        self.cfg['fsrs_simulation_days'] = self.fsrs_days_spin.value()
        self.cfg['fsrs_simulation_retention'] = self.fsrs_ret_slider.value() / 100.0
        self.cfg['fsrs_simulation_max_reviews'] = self.fsrs_max_rev_spin.value()
        self.cfg['fsrs_simulation_max_interval'] = self.fsrs_max_ivl_spin.value()
        self.cfg['fsrs_learning_steps'] = self.fsrs_learn_spin.value()
        self.cfg['fsrs_relearning_steps'] = self.fsrs_relearn_spin.value()
        self.cfg['fsrs_simulate_overhead'] = self.chk_fsrs_overhead.isChecked()
        self.cfg['fsrs_use_custom_weights'] = self.chk_custom_weights.isChecked()
        self.cfg['fsrs_custom_weights'] = self.fsrs_weights_input.text().strip()
        self.cfg['fsrs_advanced_expanded'] = self.adv_group.isChecked()
        try:
            self.cfg['fsrs_forecast_deck'] = int(self.fsrs_deck_combo.currentData() or 0)
        except (TypeError, ValueError):
            self.cfg['fsrs_forecast_deck'] = 0
        self.cfg['fsrs_simulation_new_cards'] = self.fsrs_new_cards_spin.value()
        self.cfg['fsrs_new_card_days'] = [i for i, b in enumerate(self.fsrs_day_buttons) if b.isChecked()]
        self.cfg['fsrs_band_enabled'] = self.chk_fsrs_band.isChecked()
        self.cfg['fsrs_band_sd'] = int(self.fsrs_band_combo.currentData() or 1)


        # Time left
        self.cfg['time_estimate_enabled'] = self.chk_time_enabled.isChecked()
        self.cfg['time_deck_column'] = self.chk_time_column.isChecked()
        self.cfg['time_today_pill'] = self.chk_time_pill.isChecked()
        self.cfg['notice_backlog'] = self.chk_notice_backlog.isChecked()
        self.cfg['notice_tomorrow'] = self.chk_notice_tomorrow.isChecked()
        self.cfg['notice_streak'] = self.chk_notice_streak.isChecked()
        for key, c in self.notice_more.items():
            self.cfg[key] = c.isChecked()
        self.cfg['time_overview'] = self.chk_time_overview.isChecked()
        self.cfg['time_desk_time'] = self.chk_time_desk.isChecked()
        if (bool(self.cfg.get('focus_away_is_lookup', False)) != self.chk_away_lookup.isChecked()
                or bool(self.cfg.get('focus_reading_counts', False)) != self.chk_reading_counts.isChecked()
                or bool(self.cfg.get('focus_scroll_left_out', True)) != self.chk_scroll_out.isChecked()):
            time_left.refit()       # past days' focus scores use these too
        self.cfg['focus_away_is_lookup'] = self.chk_away_lookup.isChecked()
        self.cfg['focus_reading_counts'] = self.chk_reading_counts.isChecked()
        self.cfg['focus_scroll_left_out'] = self.chk_scroll_out.isChecked()
        self.cfg['focus_lookup_key'] = self.focus_lookup_key.keySequence().toString()
        self.cfg['time_show_as'] = self.time_show_as.currentData()
        self.cfg['day_topic_tag'] = self.day_topic_tag.currentText().strip().strip(":")
        self.cfg['day_topic_level'] = self.day_topic_level.value()
        self.cfg['stats_topic_level'] = self.stats_topic_level.value()

        # Review pill
        self.cfg['review_pill_enabled'] = self.chk_rp_enabled.isChecked()
        self.cfg['review_pill_show_retention'] = self.chk_rp_retention.isChecked()
        self.cfg['review_pill_retention_style'] = self.rp_style.currentData()
        self.cfg['review_pill_show_time'] = self.chk_rp_time.isChecked()
        self.cfg['review_pill_target'] = self.rp_target.value()
        self.cfg['review_pill_window'] = self.rp_window.currentData()
        self.cfg['review_pill_focus_cue'] = self.chk_rp_focus.isChecked()
        self.cfg['review_pill_progress'] = self.chk_rp_progress.isChecked()
        ring = self.rp_ring.currentData()
        self.cfg['review_pill_focus_ring'] = ring != "off"
        if ring != "off":
            self.cfg['review_pill_ring_style'] = ring
        self.cfg['review_pill_position'] = self.rp_corner.currentData()
        self.cfg['review_pill_draggable'] = self.chk_rp_drag.isChecked()
        self.cfg['review_pill_span'] = self.rp_span.value()
        self.cfg['review_pill_smoothing'] = self.rp_smooth.value()
        self.cfg['pomo_enabled'] = self.chk_rp_pomo.isChecked()
        self.cfg['pomo_focus_min'] = self.rp_pomo_focus.value()
        self.cfg['pomo_break_min'] = self.rp_pomo_break.value()
        self.cfg['pomo_long_min'] = self.rp_pomo_long.value()
        self.cfg['pomo_long_every'] = self.rp_pomo_every.value()
        self.cfg['pomo_pause_away'] = self.chk_rp_pomo_pause.isChecked()
        self.cfg['pomo_drift_break'] = self.chk_rp_pomo_drift.isChecked()
        self.cfg['pomo_notify'] = self.chk_rp_pomo_notify.isChecked()
        self.cfg['pomo_chime'] = self.chk_rp_pomo_chime.isChecked()
        self.cfg['pomo_chime_volume'] = self.rp_chime_vol.value()
        for kind, pick in self.rp_chime_pick.items():
            self.cfg[f'pomo_chime_{kind}'] = pick.currentData()

        # Background photo
        self.cfg['background_enabled'] = self.chk_bg_enabled.isChecked()
        self.cfg['background_source'] = self.bg_source.currentData()
        self.cfg['background_rotation'] = self.bg_rotation.currentData()
        if self.bg_image.currentData():
            self.cfg['background_image'] = self.bg_image.currentData()
        self.cfg['background_opacity_main'] = self.bg_main.value() / 100.0
        self.cfg['background_opacity_review'] = self.bg_review.value() / 100.0
        self.cfg['background_in_review'] = self.chk_bg_review.isChecked()
        self.cfg['background_on_bars'] = self.chk_bg_bars.isChecked()
        if self.cfg['background_enabled'] and self.cfg['background_source'] == "mine" and not background.photos():
            other = background.other_addon()
            if other and other["photos"] and askUser(
                    tx("Your background folder is empty. Copy the {n} photos from {name}?", n=len(other["photos"]), name=other["name"]), parent=self):
                background.copy_from_other()

        # Stats bar settings
        self.cfg['show_stats_bar'] = self.chk_show_stats_bar.isChecked()
        self.cfg['streak_display'] = self.streak_combo.currentData()

        before = get_config()
        photo_packs.remember(before, self.cfg)
        new_look = background.look(before) != background.look(self.cfg)
        write_config(self.cfg)
        background.fetch()              # a photo that's picked but isn't here
        if share != self._sync_was:
            device_sync.switched()
        tag_colors.settings_changed()   # open browsers redraw with the new tag color choices
        _eb_update_menu()  # Tools → Elemental Browser shows only while it's on
        self.accept()
        if new_look:
            transitions.cover()         # another theme or photo: fade to it
        mw.reset()
        if new_look:
            background.redraw_now()
        background._redraw_toolbar()    # mw.reset() leaves the top bar as it was
        review_pill.refresh()

def get_deck_and_children_ids(deck_id):
    """Get a deck ID and all its children deck IDs for hierarchical filtering."""
    deck_ids = [deck_id]
    try:
        all_decks = mw.col.decks.all_names_and_ids()
        parent_name = mw.col.decks.name(deck_id)

        for deck in all_decks:
            d_id = deck.id if hasattr(deck, 'id') else deck['id']
            d_name = deck.name if hasattr(deck, 'name') else deck['name']
            # Check if this deck is a child of the parent
            if d_name.startswith(parent_name + "::"):
                deck_ids.append(d_id)
    except:
        pass
    return deck_ids

def _cards_due(col, deck_ids, today_int, now_int):
    """The heatmap's DUE number: reviews due today and learning cards due now."""
    deck_filter = f"AND did IN ({','.join(map(str, deck_ids))})" if deck_ids else ""
    rev = col.db.scalar(f"SELECT count() FROM cards WHERE queue = 2 AND due <= {today_int} {deck_filter}")
    # queue 1's due is a time, queue 3's (steps of a day or more) a day number
    lrn = col.db.scalar(f"SELECT count() FROM cards WHERE ((queue = 1 AND due <= {now_int}) "
                        f"OR (queue = 3 AND due <= {today_int})) {deck_filter}")
    return rev + lrn


def _ret_rule(exclude_new):
    """The retention rule in cache keys: "graduated" (only cards that have graduated
    count), or False (all but each card's first answer). Not True, the key the old
    first-day rule's saved totals carry, so those are worked out again."""
    return "graduated" if exclude_new else False


def _merge_day_rows(rows):
    """Per-day total rows added up by day (pieces of the history can share a day at their
    edges, e.g. across a clock change). Every field after the day is a count or a sum."""
    out = {}
    for r in rows:
        if r[0] in out:
            out[r[0]] = (r[0],) + tuple((a or 0) + (b or 0) for a, b in zip(out[r[0]][1:], r[1:]))
        else:
            out[r[0]] = tuple(r)
    return [out[d] for d in sorted(out)]


class FastEngine:
    def __init__(self, cache_only=False):
        self.col = mw.col
        self.cfg = get_config()
        self.rollover = self.col.conf.get('rollover', 4)
        # cache_only: never run the slow parts (full revlog history, FSRS
        # simulation). Missing history renders empty and a missing forecast falls
        # back to the simple one (self.missing); an expired forecast is served
        # anyway (self.stale). _heatmap_html then computes them in the background.
        self.cache_only = cache_only
        self.missing = False
        self.stale = False
        self._forecast_key = None
        # {date_str: (low, high)} around the FSRS forecast when the band is on
        self.fsrs_band = {}
        # what adding your usual batch of new cards adds to a day, for the day tooltip
        self.new_hint = None
        # {date_str: (review, learn, relearn)} reviews by kind, for the day tooltip
        self.kinds = {}
        # Set by the background job: a read-only sqlite connection of its own for
        # the long history statements (see _hist_all).
        self._hist_db = None

    @staticmethod
    def simple_forecast(col, today, deck_ids):
        """{day: cards due}. One row per due day (not per card), and the scheduler's day asked
        once: each sched.today is a call into Anki."""
        out = {}
        sched_today = col.sched.today
        deck_filter = f"AND did IN ({','.join(map(str, deck_ids))})" if deck_ids else ""
        for due, n in col.db.all(f"SELECT due, count() FROM cards WHERE queue IN (2,3) "
                                 f"AND due >= {sched_today} {deck_filter} GROUP BY due"):
            try:
                day = (today + timedelta(days=due - sched_today)).isoformat()
                out[day] = out.get(day, 0) + n
            except Exception:
                pass
        return out

    def _hist_all(self, sql):
        """col.db.all() for the full-history aggregation. In the background job it
        runs on its own read-only connection, so its second-long statements don't
        hold Anki's collection lock (which would stall anything the UI asks of the
        collection meanwhile). Falls back to col.db, quietly, if that connection
        fails. (On Windows there's none: Anki's lock shuts it out, see estimator.connect.)"""
        if self._hist_db is not None:
            try:
                return [list(row) for row in self._hist_db.execute(sql)]
            except Exception as e:
                # No traceback: anything printed to stderr pops up Anki's error window.
                print("Elemental: reading history through Anki instead:", e)
                try:
                    self._hist_db.close()
                except Exception:
                    pass
                self._hist_db = None
        return self.col.db.all(sql)
    
    def get_start_date(self):
        """The first day (a Sunday, or a Monday) of the heatmap as it opens: 53 weeks, ending
        weeks_ahead weeks after this one. Older weeks load as you scroll back."""
        today = date.today()
        this_week = today - timedelta(days=(today.weekday() - _week_first(self.cfg)) % 7)
        return this_week - timedelta(weeks=52 - _weeks_ahead(self.cfg))

    def _aggregate_revlog(self, deck_ids, rollover_ms, exclude_new, exclude_idle, idle_threshold_ms, id_hi=None, id_lo=None):
        """Per-day revlog aggregates, computed fully in SQL.

        Returns rows of (day_str, revs, time_sum, new_cards, ret_total,
        ret_pass, non_idle_revs, non_idle_time, learn_revs, relearn_revs). Semantics match the original
        per-row Python loop:
          - a card's "first review" is its earliest type<4 row within the same
            deck filter (the old seen_cards logic)
          - retention counts reviews/relearns/filtered plus non-first learning
            reviews; exclude_new counts only cards that have graduated: no
            learning-step answers (type 0) at all, whatever day they fall on

        id_hi: when set, only rows with id < id_hi are considered (both the
        aggregated rows and the first-review lookup). This yields the immutable
        "everything before today" slice, which can be cached for the session;
        today's rows are aggregated separately by _aggregate_today().
        """
        day_expr = f"strftime('%Y-%m-%d', (r.id - {rollover_ms}) / 1000, 'unixepoch', 'localtime')"
        idle_cond = f"r.time <= {idle_threshold_ms}" if exclude_idle else "1"
        # Optional upper id bound (historical slice)
        r_hi = f"AND r.id < {int(id_hi)}" if id_hi is not None else ""
        fr2_hi = f"AND fr2.id < {int(id_hi)}" if id_hi is not None else ""
        r2_hi = f"AND r2.id < {int(id_hi)}" if id_hi is not None else ""
        # Optional lower bound: only rows from id_lo on (a stretch to add to saved totals,
        # or one piece of the history done a piece at a time). Whether a row is a card's
        # first answer still looks at all its earlier answers; the first-answer lookup
        # only needs the cards answered in the stretch.
        r_lo = f"AND r.id >= {int(id_lo)}" if id_lo is not None else ""
        fr2_lo = (f"AND fr2.cid IN (SELECT cid FROM revlog WHERE id >= {int(id_lo)}"
                  + (f" AND id < {int(id_hi)}" if id_hi is not None else "") + ")") if id_lo is not None else ""

        if deck_ids:
            did_list = ",".join(str(int(d)) for d in deck_ids)
            deck_join = "JOIN cards c ON r.cid = c.id"
            deck_where = f"AND c.did IN ({did_list})"
            first_join = "JOIN cards fc ON fr2.cid = fc.id"
            first_where = f"AND fc.did IN ({did_list})"
        else:
            deck_join = deck_where = first_join = first_where = ""

        # Default path: a review is excluded from retention only when it is a
        # card's first-ever review in learning mode. Those rows are exactly the
        # "new card" rows, so retention = totals minus new-card rows — no big
        # join needed, just one scan plus a first-review lookup.
        totals = self._hist_all(f"""
            SELECT
                {day_expr} AS day,
                COUNT(*),
                SUM(r.time),
                SUM(CASE WHEN r.ease > 1 THEN 1 ELSE 0 END),
                SUM(CASE WHEN {idle_cond} THEN 1 ELSE 0 END),
                SUM(CASE WHEN {idle_cond} THEN r.time ELSE 0 END),
                SUM(CASE WHEN r.type = 0 THEN 1 ELSE 0 END),
                SUM(CASE WHEN r.type = 2 THEN 1 ELSE 0 END),
                SUM(CASE WHEN r.type = 0 AND r.ease > 1 THEN 1 ELSE 0 END)
            FROM revlog r {deck_join}
            WHERE r.type < 4 {deck_where} {r_hi} {r_lo}
            GROUP BY day
        """)
        if deck_ids:
            ne_join = "JOIN cards c2 ON r2.cid = c2.id"
            ne_where = f"AND c2.did IN ({did_list})"
        else:
            ne_join = ne_where = ""
        new_rows = self._hist_all(f"""
            SELECT
                {day_expr} AS day,
                COUNT(*),
                SUM(CASE WHEN r.ease > 1 THEN 1 ELSE 0 END)
            FROM revlog r {deck_join}
            WHERE r.type = 0 {deck_where} {r_hi} {r_lo}
            AND NOT EXISTS (
                SELECT 1 FROM revlog r2 {ne_join}
                WHERE r2.cid = r.cid AND r2.id < r.id AND r2.type < 4 {ne_where}
            )
            GROUP BY day
        """)
        new_by_day = {d: (n, p) for (d, n, p) in new_rows}
        rows = []
        for (d_str, revs, t_sum, pass_cnt, ni_revs, ni_time, n_learn, n_relearn, learn_pass) in totals:
            n_new, new_pass = new_by_day.get(d_str, (0, 0))
            if exclude_new:     # graduated cards only: leave out every learning-step answer
                ret_total, ret_pass = revs - n_learn, pass_cnt - learn_pass
            else:               # leave out each card's first answer
                ret_total, ret_pass = revs - n_new, pass_cnt - new_pass
            rows.append((d_str, revs, t_sum, n_new,
                         ret_total, ret_pass, ni_revs, ni_time, n_learn, n_relearn))
        return rows

    def _aggregate_today(self, deck_ids, rollover_ms, exclude_new, exclude_idle, idle_threshold_ms, id_lo):
        """Aggregate only the rows with id >= id_lo (today), in Python.

        Today's rows are few (tens–hundreds), so a Python pass is trivially cheap
        and lets us reuse the cached immutable history for everything before today.
        Whether a today-card is "new" is decided by looking for any earlier
        (id < id_lo) review — matching _aggregate_revlog's global first-review rule.
        Output rows use the exact same 10-tuple shape as _aggregate_revlog.
        """
        if deck_ids:
            # Each of today's answers' deck, looked up: a join walks every card in the
            # decks instead (~30 ms on AnKing, not ~1).
            did_list = ",".join(str(int(d)) for d in deck_ids)
            deck_where = f"AND (SELECT c.did FROM cards c WHERE c.id = r.cid) IN ({did_list})"
        else:
            deck_where = ""

        day_expr = f"strftime('%Y-%m-%d', (r.id - {rollover_ms}) / 1000, 'unixepoch', 'localtime')"
        today_rows = self.col.db.all(f"""
            SELECT r.id, r.cid, r.ease, r.time, r.type, {day_expr} AS day
            FROM revlog r
            WHERE r.type < 4 AND r.id >= {int(id_lo)} {deck_where}
            ORDER BY r.id
        """)
        if not today_rows:
            return []

        # Which of today's cards already had a review before today? Those are NOT
        # "new" today. One grouped query instead of a per-row EXISTS check.
        cids = {row[1] for row in today_rows}
        cid_list = ",".join(str(int(c)) for c in cids)
        has_history = set(self.col.db.list(f"""
            SELECT DISTINCT cid FROM revlog
            WHERE type < 4 AND id < {int(id_lo)} AND cid IN ({cid_list})
        """))

        # First today-row per card (its id and type) — only matters for cards
        # without earlier history, to identify the introduction review.
        first_today = {}
        for (rid, cid, ease, t, rtype, day) in today_rows:
            if cid not in first_today:
                first_today[cid] = (rid, rtype)

        agg = {}  # day -> [revs, time, new, ret_total, ret_pass, ni_revs, ni_time, learn, relearn]
        for (rid, cid, ease, t, rtype, day) in today_rows:
            a = agg.get(day)
            if a is None:
                a = [0, 0, 0, 0, 0, 0, 0, 0, 0]
                agg[day] = a
            a[0] += 1
            a[1] += t or 0
            introduced_today = cid not in has_history
            f_rid, f_rtype = first_today.get(cid, (None, None))
            is_first_ever = introduced_today and rid == f_rid
            if is_first_ever and rtype == 0:
                a[2] += 1  # new card introduced
            # Retention: each card's first answer left out, or with exclude_new every
            # learning-step answer (only cards that have graduated count)
            if (rtype > 0) if exclude_new else (rtype > 0 or not is_first_ever):
                a[3] += 1
                if ease > 1:
                    a[4] += 1
            # Non-idle counters (for today's avg time/card)
            if (not exclude_idle) or (t <= idle_threshold_ms):
                a[5] += 1
                a[6] += t or 0
            if rtype == 0:
                a[7] += 1
            elif rtype == 2:
                a[8] += 1

        return [(day, *a) for day, a in agg.items()]

    def _fingerprint(self, bound):
        """(newest answer id, number of answers) before bound: changes only if the review
        log before it changes (an answer undone or deleted). Counted as all rows minus
        those after it: SQLite counts a whole table from its pages, a range row by row."""
        return tuple(self._hist_all(
            f"SELECT (SELECT MAX(id) FROM revlog WHERE id < {int(bound)}), "
            f"(SELECT COUNT(*) FROM revlog) - (SELECT COUNT(*) FROM revlog WHERE id >= {int(bound)})")[0]
            or (0, 0))

    def _history_rows(self, hist_key, deck_ids, rollover_ms, exclude_new, exclude_idle, idle_ms,
                      today_start_ms, hist_fp, compute=True):
        """The per-day totals before today: from this session's cache, else saved from an
        earlier run (startup_cache), else (with compute) saved totals topped up with the
        days since, else worked out in full. None when not cached and not computing."""
        rows = _REVLOG_AGG_CACHE.get(hist_key)
        if rows is not None:
            return rows
        col_path = self.col.path
        base = [sorted(int(d) for d in deck_ids) if deck_ids else None, _ret_rule(exclude_new),
                bool(exclude_idle), int(idle_ms), int(rollover_ms)]
        rows = startup_cache.history_exact(col_path, base, today_start_ms, hist_fp)
        if rows is None and compute:
            for entry in startup_cache.history_older(col_path, base, today_start_ms)[:1]:
                try:
                    if self._fingerprint(entry["bound"]) != tuple(entry["fp"]):
                        continue        # an earlier day's answers changed: start over
                    new = self._aggregate_revlog(deck_ids, rollover_ms, exclude_new, exclude_idle, idle_ms,
                                                 id_hi=today_start_ms, id_lo=entry["bound"])
                    rows = _merge_day_rows([tuple(r) for r in entry["rows"]] + [tuple(r) for r in new])
                except Exception:
                    rows = None
            if rows is None:
                rows = self._aggregate_history_full(deck_ids, rollover_ms, exclude_new, exclude_idle, idle_ms,
                                                    today_start_ms)
            startup_cache.history_put(col_path, base, today_start_ms, hist_fp, rows)
        if rows is not None:
            if len(_REVLOG_AGG_CACHE) > 8:
                _REVLOG_AGG_CACHE.clear()
            _REVLOG_AGG_CACHE[hist_key] = rows
        return rows

    def _aggregate_history_full(self, deck_ids, rollover_ms, exclude_new, exclude_idle, idle_ms, id_hi):
        """All the per-day totals before id_hi. Through Anki's own connection (Windows),
        a stretch of 30 days at a time: each statement holds Anki's database while it runs,
        and in one go that froze the window for a second or more on a big collection."""
        from . import estimator
        if not isinstance(self._hist_db, estimator.AnkiReader):
            return self._aggregate_revlog(deck_ids, rollover_ms, exclude_new, exclude_idle, idle_ms, id_hi=id_hi)
        first = self._hist_all("SELECT MIN(id) FROM revlog")[0][0]
        if first is None:
            return []
        step, hi, rows = 30 * 86400 * 1000, int(id_hi), []
        while hi > first:
            lo = hi - step
            rows += [tuple(r) for r in self._aggregate_revlog(
                deck_ids, rollover_ms, exclude_new, exclude_idle, idle_ms,
                id_hi=hi, id_lo=lo if lo > first else None)]
            hi = lo
        return _merge_day_rows(rows)

    def prepare_history(self, deck_ids=None, retention_deck_ids=None):
        """The slow part of get_data, ahead of it and off Anki's collection queue: the
        per-day totals before today, for the heatmap's decks (and the retention decks).
        Everything through this job's own connection (_hist_db)."""
        rollover_ms = self.rollover * 3600 * 1000
        today_date = datetime.datetime.fromtimestamp(time.time() - self.rollover * 3600).date()
        today_str = today_date.strftime("%Y-%m-%d")
        today_start_ms = int(time.mktime(today_date.timetuple())) * 1000 + rollover_ms
        exclude_new = self.cfg.get("exclude_new_cards_from_retention", False)
        exclude_idle = self.cfg.get("exclude_idle_cards", True)
        idle_ms = int(self.cfg.get("idle_threshold_secs", 60) * 1000)
        fp = self._fingerprint(today_start_ms)
        scopes = [deck_ids]
        if retention_deck_ids and not (deck_ids and sorted(deck_ids) == sorted(retention_deck_ids)):
            scopes.append(retention_deck_ids)
        for dids in scopes:
            key = (tuple(dids) if dids else None, _ret_rule(exclude_new), bool(exclude_idle), idle_ms,
                   rollover_ms, today_str, fp)
            self._history_rows(key, dids, rollover_ms, exclude_new, exclude_idle, idle_ms, today_start_ms, fp)

    def _compute_rows(self, deck_ids, rollover_ms, exclude_new, exclude_idle,
                      idle_threshold_ms, today_start_ms, today_str):
        """Per-day 10-tuple aggregates for one deck filter, using the split
        history/today cache. Extracted so it can be run twice — once for the main
        stats and once, with a different deck filter, purely for the retention %.
        See get_data for why the today/history split exists.
        """
        if today_start_ms is None:
            return self._aggregate_revlog(deck_ids, rollover_ms, exclude_new,
                                          exclude_idle, idle_threshold_ms)
        # Historical fingerprint only changes if pre-today rows change (e.g.
        # undoing a review from an earlier day), so this cache holds all day.
        # (Counted as all rows minus today's: SQLite counts a whole table from its
        # page counts, but a range row by row — ~1 ms instead of ~10-30.)
        hist_fp = tuple(self.col.db.first(
            f"SELECT (SELECT MAX(id) FROM revlog WHERE id < {today_start_ms}), "
            f"(SELECT COUNT(*) FROM revlog) - (SELECT COUNT(*) FROM revlog WHERE id >= {today_start_ms})")
            or (0, 0))
        hist_key = (
            tuple(deck_ids) if deck_ids else None,
            _ret_rule(exclude_new), bool(exclude_idle), idle_threshold_ms,
            rollover_ms, today_str, hist_fp,
        )
        hist_rows = self._history_rows(hist_key, deck_ids, rollover_ms, exclude_new, exclude_idle,
                                       idle_threshold_ms, today_start_ms, hist_fp, compute=not self.cache_only)
        if hist_rows is None:
            self.missing = True
            hist_rows = []
        today_agg = self._aggregate_today(
            deck_ids, rollover_ms, exclude_new, exclude_idle,
            idle_threshold_ms, id_lo=today_start_ms)
        return hist_rows + today_agg

    def _compute_deck_stats(self, today_int, day_cutoff, now_int):
        global _DECK_STATS_CACHE
        path = getattr(self.col, "path", None)
        use_cache = path is not None and hasattr(gui_hooks, "operation_did_execute")
        key = None
        if use_cache:
            try:
                stamp = self.col.db.first("SELECT (SELECT mod FROM col), (SELECT MAX(id) FROM revlog)")
                if stamp and stamp[0] is not None:
                    key = (path, stamp[0], stamp[1], int(today_int), int(day_cutoff))
            except Exception:
                key = None
        if (key is not None and _DECK_STATS_CACHE is not None
                and _DECK_STATS_CACHE[0] == key
                and (_DECK_STATS_CACHE[1] is None or now_int < _DECK_STATS_CACHE[1])):
            return _DECK_STATS_CACHE[2]

        deck_stats = {}
        def add_stat(did, key_, val):
            d_str = str(did)
            if d_str not in deck_stats: deck_stats[d_str] = {'n':0, 'l':0, 'd':0, 'done':0}
            deck_stats[d_str][key_] = val

        rows = self.col.db.all("SELECT did, count() FROM cards WHERE queue=0 GROUP BY did")
        for did, cnt in rows: add_stat(did, 'n', cnt)
        rows = self.col.db.all(f"SELECT did, count() FROM cards WHERE (queue = 1 AND due <= {now_int}) "
                               f"OR (queue = 3 AND due <= {today_int}) GROUP BY did")
        for did, cnt in rows: add_stat(did, 'l', cnt)
        rows = self.col.db.all(f"SELECT did, count() FROM cards WHERE queue=2 AND due <= {today_int} GROUP BY did")
        for did, cnt in rows: add_stat(did, 'd', cnt)

        today_start_ts = int(day_cutoff - 86400) * 1000
        # Today's cards first, then each one looked up (a join walks every card instead).
        done_rows = self.col.db.all(f"""
            SELECT c.did, count()
            FROM cards c
            WHERE c.id IN (SELECT cid FROM revlog WHERE id > {today_start_ts})
            AND (
                (c.queue IN (2, 3) AND c.due > {today_int})
                OR
                (c.queue IN (0, 1) AND c.due > {day_cutoff})
                OR
                (c.queue < 0)
            )
            GROUP BY c.did
        """)
        for did, cnt in done_rows: add_stat(did, 'done', cnt)

        all_decks = self.col.decks.all_names_and_ids()
        id_to_name = { (d.id if hasattr(d,'id') else d['id']): (d.name if hasattr(d,'name') else d['name']) for d in all_decks }
        name_to_id = { name: did for did, name in id_to_name.items() }

        snapshot = list(deck_stats.items())
        for did_str, stats in snapshot:
            try: did_int = int(did_str)
            except: continue
            if did_int in id_to_name:
                parts = id_to_name[did_int].split("::")
                current = ""
                for i in range(len(parts) - 1):
                    if i > 0: current += "::"
                    current += parts[i]
                    if current in name_to_id:
                        pid = str(name_to_id[current])
                        if pid not in deck_stats: deck_stats[pid] = {'n':0, 'l':0, 'd':0, 'done':0}
                        deck_stats[pid]['n'] += stats['n']
                        deck_stats[pid]['l'] += stats['l']
                        deck_stats[pid]['d'] += stats['d']
                        deck_stats[pid]['done'] += stats['done']

        if key is not None:
            try:
                next_learn_due = self.col.db.scalar(
                    "SELECT MIN(due) FROM cards WHERE queue = 1 AND due > ? AND due <= ?",
                    now_int, day_cutoff
                )
                nld = int(next_learn_due) if next_learn_due is not None else None
            except Exception:
                nld = now_int  # avoid stale caching on query failure
            _DECK_STATS_CACHE = (key, nld, deck_stats)
        return deck_stats

    def get_data(self, deck_ids=None, retention_deck_ids=None, need_deck_stats=True):
        rollover_ms = self.rollover * 3600 * 1000
        now_ts = time.time()
        anki_today_dt = datetime.datetime.fromtimestamp(now_ts - (self.rollover * 3600))
        today_str = anki_today_dt.strftime("%Y-%m-%d")
        today_date = anki_today_dt.date()
        start_date = self.get_start_date()
        cutoff_ts = int(time.mktime(start_date.timetuple()) * 1000)

        history = {}
        time_history = {}       # per-day study time (idle-filtered when exclude_idle is on)
        time_revs_history = {}   # per-day review count for the time/card denominator (idle-filtered)
        new_cards_history = {}
        retention = {}
        today_revs = 0
        today_time_ms = 0
        today_revs_retention = 0
        today_pass_retention = 0
        # Separate counters for avg time/card calculation (respects idle + back-time filters)
        today_time_revs = 0       # cards counted toward avg time
        today_time_ms_filtered = 0  # time sum for those cards
        exclude_new = self.cfg.get("exclude_new_cards_from_retention", False)
        exclude_idle = self.cfg.get("exclude_idle_cards", True)
        idle_threshold_ms = int(self.cfg.get("idle_threshold_secs", 60) * 1000)

        # Aggregate the revlog in SQL instead of streaming every row into Python.
        # This runs on every deck-browser render (including every return from the
        # reviewer), so we split it: everything BEFORE today is immutable, so it's
        # computed once and cached for the session; only today's handful of rows —
        # which change as you review — is recomputed each render. That turns a
        # ~0.5s recompute-on-every-return into a one-time-per-day cost.
        # (deck stats / due counts below are NOT cached — they must stay fresh.)
        # Boundary between "history" and "today", derived from the SAME day
        # formula the SQL uses (strftime of (id - rollover_ms) as a local date),
        # so it lands exactly on the day edge: a row has day == today_str iff its
        # id >= today_start_ms. This guarantees history and today never share a
        # day (no split-day double counting).
        try:
            today_start_ms = int(time.mktime(today_date.timetuple())) * 1000 + rollover_ms
        except Exception:
            today_start_ms = None

        rows = self._compute_rows(deck_ids, rollover_ms, exclude_new, exclude_idle,
                                  idle_threshold_ms, today_start_ms, today_str)

        # Optionally scope the retention % to a different set of decks than the
        # rest of the stats. When active we run the same aggregation a second time
        # for the retention decks and use ONLY its per-day ret_total/ret_pass; all
        # other counters (reviews, time, new cards) still come from `rows` above.
        ret_by_day = None
        if retention_deck_ids:
            same_scope = bool(deck_ids) and sorted(deck_ids) == sorted(retention_deck_ids)
            if not same_scope:
                ret_rows = self._compute_rows(
                    retention_deck_ids, rollover_ms, exclude_new, exclude_idle,
                    idle_threshold_ms, today_start_ms, today_str)
                ret_by_day = {r[0]: (r[4], r[5]) for r in ret_rows}  # day -> (total, pass)

        for (d_str, revs, t_sum, n_new, ret_total, ret_pass, ni_revs, ni_time, n_learn, n_relearn) in rows:
            history[d_str] = revs
            self.kinds[d_str] = (revs - (n_learn or 0) - (n_relearn or 0), n_learn or 0, n_relearn or 0)
            # Study time (and its per-card denominator) honor the idle-card
            # threshold, so the time heatmap / time graphs match the Time/Card
            # average. When exclude_idle is off, ni_time == t_sum and ni_revs ==
            # revs, so this is identical to the raw totals.
            time_history[d_str] = ni_time or 0
            time_revs_history[d_str] = ni_revs
            if n_new:
                new_cards_history[d_str] = n_new
            if ret_by_day is None and ret_total:
                retention[d_str] = [ret_pass, ret_total]
            if d_str == today_str:
                today_revs = revs
                today_time_ms = t_sum or 0
                if ret_by_day is None:
                    today_revs_retention = ret_total
                    today_pass_retention = ret_pass
                today_time_revs = ni_revs
                today_time_ms_filtered = ni_time or 0

        # Retention scoped to its own deck subset: overwrite the retention series
        # (and today's retention counters) from the scoped aggregation.
        if ret_by_day is not None:
            for d_str, (ret_total, ret_pass) in ret_by_day.items():
                if ret_total:
                    retention[d_str] = [ret_pass, ret_total]
                if d_str == today_str:
                    today_revs_retention = ret_total
                    today_pass_retention = ret_pass

        try:
            today_int = self.col.sched.today
            day_cutoff = self.col.sched.day_cutoff 
            now_int = int(time.time())
        except:
            today_int = 0
            day_cutoff = int(time.time()) + 86400
            now_int = int(time.time())

        deck_stats = self._compute_deck_stats(today_int, day_cutoff, now_int) if need_deck_stats else {}

        forecast = {}
        # Check if FSRS simulation is enabled and FSRS is available
        fsrs_enabled = self.cfg.get('fsrs_simulation_enabled', False) and _get_fsrs_params() is not None

        if fsrs_enabled:
            # Use FSRS smart prediction with your personal optimized parameters
            # Check if a specific deck is selected for forecast
            forecast_deck_id = self.cfg.get('fsrs_forecast_deck', 0)
            if forecast_deck_id and forecast_deck_id != 0:
                # Use the selected forecast deck
                forecast = self.get_fsrs_forecast(deck_ids=[forecast_deck_id])
            else:
                # Default to most recently studied deck instead of all decks
                recent_deck_id = self._get_most_recent_deck()
                if recent_deck_id:
                    forecast = self.get_fsrs_forecast(deck_ids=[recent_deck_id])
                else:
                    # Fall back to deck_ids from filter (or all decks if none)
                    forecast = self.get_fsrs_forecast(deck_ids=deck_ids)
            if forecast is None:
                # Simulator unavailable (old Anki version) or failed —
                # fall back to the simple due-count forecast below.
                fsrs_enabled = False
        if not fsrs_enabled:
            forecast = self.simple_forecast(self.col, datetime.date.fromisoformat(today_str), deck_ids)

        today_rate = round((today_pass_retention/today_revs_retention)*100, 1) if today_revs_retention > 0 else 0.0
        avg_time = round((today_time_ms_filtered/today_time_revs)/1000, 1) if today_time_revs > 0 else 0
        # Total study minutes today also drops idle time so it agrees with the
        # time heatmap/graph (today_time_ms_filtered == today_time_ms when the
        # idle filter is off).
        total_mins = int(round((today_time_ms_filtered/1000)/60))

        # Calculate daily average based on selected period
        avg_period = self.cfg.get("avg_period", "year")
        if avg_period == "week":
            period_start = today_date - timedelta(days=7)
        elif avg_period == "month":
            period_start = today_date - timedelta(days=30)
        elif avg_period == "year":
            period_start = today_date - timedelta(days=365)
        elif avg_period == "custom":
            period_start = _avg_start(self.cfg, today_date)
        else:  # "all"
            period_start = start_date

        period_revs = sum(v for k, v in history.items()
                         if datetime.date.fromisoformat(k) >= period_start)
        period_days = max(1, (today_date - period_start).days + 1)
        daily_avg = int(period_revs / period_days)
        
        cards_due = 0
        try:
            cards_due = _cards_due(self.col, deck_ids, today_int, now_int)
        except: pass

        streak = 0
        dates = sorted(history.keys())
        ords = [datetime.date.fromisoformat(d).toordinal() for d in dates]
        today_ord = today_date.toordinal()
        if ords and (today_ord - ords[-1]) <= 1:
            streak = 1
            for i in range(len(ords)-1, 0, -1):
                if ords[i] == ords[i-1] + 1: streak += 1
                elif ords[i] == ords[i-1]: continue
                else: break

        # Compute percentage of days studied over past week and month
        date_set = set(dates)
        pct_week = round(sum(1 for d in range(7) if (today_date - timedelta(days=d)).strftime("%Y-%m-%d") in date_set) / 7 * 100)
        pct_month = round(sum(1 for d in range(30) if (today_date - timedelta(days=d)).strftime("%Y-%m-%d") in date_set) / 30 * 100)

        return history, time_history, time_revs_history, new_cards_history, retention, forecast, today_revs, today_rate, avg_time, total_mins, cards_due, daily_avg, streak, pct_week, pct_month, today_str, start_date, deck_stats, avg_period

    def _get_most_recent_deck(self):
        """Get the deck ID of the most recently studied card."""
        try:
            # Get the most recent review and find its deck
            result = self.col.db.first("""
                SELECT c.did FROM revlog r
                JOIN cards c ON r.cid = c.id
                ORDER BY r.id DESC
                LIMIT 1
            """)
            if result:
                return result[0]
        except:
            pass
        return None

    def get_fsrs_forecast(self, deck_ids=None):
        """
        Generate FSRS-based forecast using Anki's built-in simulator — identical to
        the Stats → FSRS Simulator tab.  A single SimulateFsrsReviewRequest handles
        both existing scheduled cards and the hypothetical new-card ramp-up in one pass.

        Returns a {date_str: reviews} dict, or None when the simulator is
        unavailable/fails so the caller can fall back to the simple due-count
        forecast instead of showing an empty line (or crashing on older Anki
        versions where the protobuf API differs).
        """
        try:
            out = self._get_fsrs_forecast_inner(deck_ids)
            if out is not None:
                try:
                    self.new_hint = self._new_card_hint(deck_ids)
                except Exception:
                    _log_exc()
            return out
        except Exception:
            _log_exc()      # the caller falls back to the plain due-count forecast
            # Remember the failure like a result, so it isn't retried (seconds of
            # work) on every render; it's tried again once the entry expires.
            if self._forecast_key is not None:
                _FSRS_FORECAST_CACHE[self._forecast_key] = (time.time(), None, {})
            return None

    def _new_card_hint(self, deck_ids=None):
        """{"batch", "day", "next"}: your usual batch of new cards (the median of your new-card
        days in the last 4 weeks) and the answers it adds on the day you add it and the day
        after (learning steps, from your own recent new cards). The forecast doesn't guess
        which days you'll add a batch (you add them in irregular batches, so a guess made the
        daily forecast worse); the day tooltip shows this instead. None when the forecast
        already plans new cards, or you haven't added any lately. Worked out once a day."""
        try:
            if int(self.cfg.get("fsrs_simulation_new_cards", 0) or 0) > 0:
                return None
            steps = int(self.cfg.get("fsrs_learning_steps", 2))
        except (TypeError, ValueError):
            steps = 2
        today = datetime.datetime.fromtimestamp(time.time() - self.rollover * 3600).date()
        dids = forecast_band.scope_dids(self.col, deck_ids)
        key = (today, tuple(dids) if dids else None, steps)
        if key in _NEW_HINT_CACHE:
            return _NEW_HINT_CACHE[key]
        if self.cache_only:
            return None
        by_day = forecast_band.new_cards_by_day(self.col, dids, today, self.rollover, forecast_band.MATCH_WEEKS * 7)
        batches = sorted(v for v in by_day.values() if v > 0)
        hint = None
        if batches:
            mid = len(batches) // 2
            batch = int(round(batches[mid] if len(batches) % 2 else (batches[mid - 1] + batches[mid]) / 2))
            prof = forecast_band.learning_profile(self.col, dids, today, self.rollover, steps)
            if batch > 0:
                hint = {"batch": batch, "day": int(round(batch * prof[0])),
                        "next": int(round(batch * (prof[1] if len(prof) > 1 else 0)))}
        _NEW_HINT_CACHE.clear()
        _NEW_HINT_CACHE[key] = hint
        return hint

    def _get_fsrs_forecast_inner(self, deck_ids=None):
        import anki.errors
        import anki.scheduler_pb2

        first_deck = deck_ids[0] if deck_ids else None
        params = _get_fsrs_params(first_deck)
        if params is None:
            return None

        # Resolve weights (custom override or deck config)
        use_custom = self.cfg.get("fsrs_use_custom_weights", False)
        custom_weights_str = self.cfg.get("fsrs_custom_weights", "")
        if use_custom and custom_weights_str:
            try:
                weights = [float(w.strip()) for w in custom_weights_str.split(",") if w.strip()]
                if len(weights) < 17:
                    weights.extend(FSRS_DEFAULT_WEIGHTS[len(weights):])
            except:
                weights = params.get('weights', FSRS_DEFAULT_WEIGHTS)
        else:
            weights = params.get('weights', FSRS_DEFAULT_WEIGHTS)

        def _cfg_int(key, default):
            try:
                return int(self.cfg.get(key, default))
            except (TypeError, ValueError):
                return default

        simulation_days  = _cfg_int("fsrs_simulation_days", 90)
        try:
            target_retention = float(self.cfg.get("fsrs_simulation_retention", 0.9))
        except (TypeError, ValueError):
            target_retention = 0.9
        max_reviews      = _cfg_int("fsrs_simulation_max_reviews", 9999)
        max_interval     = _cfg_int("fsrs_simulation_max_interval", 36500)
        learning_steps   = _cfg_int("fsrs_learning_steps", 2)
        relearning_steps = _cfg_int("fsrs_relearning_steps", 1)
        new_cards_per_day = _cfg_int("fsrs_simulation_new_cards", 0)
        new_card_days    = forecast_band.clean_days(self.cfg.get("fsrs_new_card_days", forecast_band.ALL_DAYS))
        band_on          = bool(self.cfg.get("fsrs_band_enabled", False))
        band_k           = 2 if _cfg_int("fsrs_band_sd", 1) >= 2 else 1

        today_str = datetime.datetime.fromtimestamp(
            time.time() - (self.rollover * 3600)
        ).strftime("%Y-%m-%d")
        today_date = datetime.datetime.strptime(today_str, "%Y-%m-%d").date()

        # Simulation is expensive (blocks the main thread for hundreds of ms on
        # large collections) and runs on every deck browser render, so cache the
        # result briefly. Config changes clear the cache via write_config().
        cache_key = (
            today_str,
            tuple(deck_ids) if deck_ids else None,
            tuple(weights),
            simulation_days, target_retention, max_reviews, max_interval,
            learning_steps, relearning_steps, new_cards_per_day,
            bool(self.cfg.get('fsrs_simulate_overhead', True)),
            tuple(new_card_days), band_on, band_k,
        )
        cached = _FSRS_FORECAST_CACHE.get(cache_key)
        if cached is None:
            # saved by an earlier run (startup_cache): shown now, refreshed in the background
            cached = startup_cache.forecast_get(self.col.path, cache_key)
            if cached is not None:
                _FSRS_FORECAST_CACHE[cache_key] = cached
        if cached is not None:
            self.fsrs_band = cached[2]
            if (time.time() - cached[0]) < 600:
                return cached[1]
            if self.cache_only or time.time() < _STARTUP_HOLD_UNTIL:
                # (just after startup the simulation waits: it holds Anki's backend for a second or more)
                self.stale = True
                return cached[1]
        if self.cache_only:
            self.missing = True
            return None
        self._forecast_key = cache_key

        # Overhead calibration factors
        simulate_overhead = bool(self.cfg.get('fsrs_simulate_overhead', True))
        lapse_rate = 1.0 - target_retention
        relearn_fail_rate = 0.0
        if simulate_overhead:
            try:
                _cutoff_ms = int(time.time() * 1000) - (90 * 86400 * 1000)
                _n_mature       = self.col.db.scalar(f"SELECT count() FROM revlog WHERE type=1 AND id > {_cutoff_ms}")
                _n_lapse        = self.col.db.scalar(f"SELECT count() FROM revlog WHERE type=1 AND ease=1 AND id > {_cutoff_ms}")
                _n_relearn      = self.col.db.scalar(f"SELECT count() FROM revlog WHERE type=2 AND id > {_cutoff_ms}")
                _n_relearn_fail = self.col.db.scalar(f"SELECT count() FROM revlog WHERE type=2 AND ease=1 AND id > {_cutoff_ms}")
                if _n_mature > 0:
                    lapse_rate = _n_lapse / _n_mature
                if _n_relearn > 0:
                    relearn_fail_rate = min(_n_relearn_fail / _n_relearn, 0.99)
            except:
                pass

        search = ""
        if deck_ids:
            deck_names = []
            for did in deck_ids:
                deck = self.col.decks.get(did)
                if deck:
                    name = deck["name"].replace('"', '\\"')
                    deck_names.append(f'"deck:{name}"')
            if deck_names:
                search = " OR ".join(deck_names)

        backend = getattr(self.col, "_backend", None)
        if backend is None:
            backend = self.col.backend
        available = anki.scheduler_pb2.SimulateFsrsReviewRequest.DESCRIPTOR.fields_by_name

        def run_sim(sim_search, deck_size, new_limit, review_limit=max_reviews):
            # Only pass fields that exist in this Anki version's protobuf schema —
            # e.g. learning_step_count/relearning_step_count are missing on older
            # versions, and unknown kwargs raise ValueError.
            req_kwargs = {
                "params": weights,
                "desired_retention": target_retention,
                "deck_size": deck_size,
                "days_to_simulate": simulation_days,
                "new_limit": new_limit,
                "review_limit": review_limit,
                "max_interval": max_interval,
                "search": sim_search,
                "learning_step_count": learning_steps,
                "relearning_step_count": relearning_steps,
            }
            req_kwargs = {k: v for k, v in req_kwargs.items() if k in available}
            request = anki.scheduler_pb2.SimulateFsrsReviewRequest(**req_kwargs)
            try:
                return list(backend.simulate_fsrs_review(request).daily_review_count)
            except anki.errors.InvalidInput as e:
                # an empty deck with no new cards planned: nothing is due, so nothing to forecast
                if "no cards" in str(e).lower():
                    return [0] * simulation_days
                raise

        # New cards on only some weekdays: Anki's simulator takes one count for every
        # day, so simulate your cards without new ones and add the reviews of each
        # day's new cards from a run on a batch of new cards alone.
        some_days = new_cards_per_day > 0 and len(new_card_days) < 7
        curve = None
        if (new_cards_per_day > 0 and some_days) or band_on:
            curve = forecast_band.batch_curve(
                lambda s, size, limit: run_sim(s, size, limit, review_limit=9999), simulation_days)
        intro = forecast_band.intro_schedule(today_date, simulation_days, new_cards_per_day,
                                             new_card_days if some_days else forecast_band.ALL_DAYS)
        if some_days:
            review_counts = run_sim(search, 0, 0)
            review_counts += [0] * (simulation_days - len(review_counts))
            review_counts = [min(max_reviews, v)
                             for v in forecast_band.add_new_cards(review_counts[:simulation_days], curve, intro)]
        else:
            # deck_size = total new card pool; large enough to last the full window
            deck_size = new_cards_per_day * simulation_days if new_cards_per_day > 0 else 0
            review_counts = run_sim(search, deck_size, new_cards_per_day)

        scope = forecast_band.scope_key(deck_ids)
        dids = forecast_band.scope_dids(self.col, deck_ids)

        # The simulator puts every overdue card on today, but a backlog gets cleared over
        # several days: spread it at the rate you've cleared yours in recent weeks.
        try:
            deck_where = f"AND did IN ({','.join(map(str, dids))})" if dids else ""
            backlog = self.col.db.scalar(
                f"SELECT count() FROM cards WHERE queue = 2 AND due < {self.col.sched.today} {deck_where}") or 0
            if backlog:
                rate = forecast_band.backlog_rate(self.col, dids, today_date, self.rollover)
                review_counts = forecast_band.spread_backlog(review_counts, backlog, rate)
        except Exception:
            _log_exc()

        # Counting every answer, as the graph does: relearning steps scale the reviews, and
        # each new card's learning steps (which the simulator leaves out) come from your
        # own recent new cards.
        relearn_multiplier = relearning_steps / max(1e-9, 1.0 - relearn_fail_rate)
        scale = (1 + lapse_rate * relearn_multiplier) if simulate_overhead else 1.0
        profile = [0.0] * forecast_band.LEARN_DAYS
        learn = [0.0] * len(intro)
        if simulate_overhead:
            profile = forecast_band.learning_profile(self.col, dids, today_date, self.rollover, learning_steps)
            # today: the planned new cards, or the ones you've already started if more
            started = forecast_band.started_recently(self.col, dids, today_date, self.rollover)
            intro_now = list(intro)
            if intro_now:
                intro_now[0] = max(intro_now[0], started[2])
            learn = forecast_band.add_learning(intro_now, profile)
            # steps still to come from the cards you started the last two days
            for d in range(min(2, len(learn))):
                for back, n in ((1, started[1]), (2, started[0])):
                    if d + back < len(profile):
                        learn[d] += n * profile[d + back]
            # today shows what's left: take off the learning answers already done
            if learn:
                learn[0] = max(0.0, learn[0] - forecast_band.learning_done_today(
                    self.col, dids, today_date, self.rollover))

        fsrs_forecast = {}
        values = []
        for day_offset, reviews in enumerate(review_counts):
            reviews = int(round(reviews * scale + (learn[day_offset] if day_offset < len(learn) else 0)))
            values.append(reviews)
            if reviews <= 0:
                continue
            date_str = (today_date + timedelta(days=day_offset)).strftime("%Y-%m-%d")
            fsrs_forecast[date_str] = fsrs_forecast.get(date_str, 0) + reviews

        try:
            forecast_band.log_forecast(scope, today_date, values)
        except Exception:
            _log_exc()

        band = {}
        if band_on:
            try:
                if curve is not None:
                    # each new card's answers on each later day: reviews (scaled) + learning
                    curve = [scale * c + (profile[t] if t < len(profile) else 0) for t, c in enumerate(curve)]
                band = self._fsrs_band(values, curve, today_date, scope, dids, new_cards_per_day,
                                       new_card_days, band_k, simulate_overhead)
            except Exception:
                _log_exc()
        self.fsrs_band = band

        _FSRS_FORECAST_CACHE.clear()
        _FSRS_FORECAST_CACHE[cache_key] = (time.time(), fsrs_forecast, band)
        if fsrs_forecast is not None:
            startup_cache.forecast_put(self.col.path, cache_key, time.time(), fsrs_forecast, band)
        return fsrs_forecast

    def _fsrs_band(self, values, curve, today_date, scope, dids, per_day, days, k, every_answer):
        """{date_str: (low, high)}: the forecast ± k standard deviations. Each day's spread
        combines how far your new cards have strayed from the plan (carried through to the
        answers they cause; wider above than below, since an extra batch adds a lot) with
        how far past forecasts this far ahead were off, as a share of the forecast, so the
        band grows with the forecast and further out. Until enough forecasts are saved,
        past forecasts are rebuilt from your review history."""
        n = min(len(values), 91)    # the graph and heatmap show at most the next few weeks
        up = down = [0.0] * n
        if curve is not None:
            counts = forecast_band.weekday_counts(self.col, dids, today_date, self.rollover,
                                                  forecast_band.BAND_WEEKS)
            up, down = forecast_band.habit_spread(curve, today_date, n, per_day, days, counts)
        logged = forecast_band.forecast_errors(self.col, scope, dids, today_date, self.rollover,
                                               every_answer)
        rebuilt = None
        band = {}
        for d in range(1, n):
            rel = forecast_band.error_rel(logged, d)
            if rel:
                # past forecasts already include new-card swings: take the larger
                err = rel * values[d]
                hi, lo = max(up[d], err), max(down[d], err)
            else:
                if rebuilt is None:
                    rebuilt = forecast_band.schedule_errors(self.col, dids, today_date, self.rollover)
                # rebuilt schedules leave out new cards: add their spread
                err = forecast_band.error_rel(rebuilt, d) * values[d]
                hi, lo = math.hypot(up[d], err), math.hypot(down[d], err)
            if hi <= 0 and lo <= 0:
                continue
            date_str = (today_date + timedelta(days=d)).strftime("%Y-%m-%d")
            band[date_str] = (max(0, int(round(values[d] - k * lo))), int(round(values[d] + k * hi)))
        return band

    @staticmethod
    def _band_path(lo, hi, color, mx, x_offset, x_span, h, pad=5):
        """A soft filled area between lo and hi on the graph's scale (the confidence band)."""
        if len(lo) < 2:
            return ""
        step = x_span / (len(lo) - 1)
        y = lambda v: (h - pad) - (max(0, min(v, mx)) / (mx or 1)) * (h - 2 * pad)
        top = [f"{x_offset + i * step:.1f},{y(v):.1f}" for i, v in enumerate(hi)]
        bottom = [f"{x_offset + i * step:.1f},{y(v):.1f}" for i, v in reversed(list(enumerate(lo)))]
        return (f'<path class="hm-fill" d="M {" L ".join(top + bottom)} Z" fill="{color}" fill-opacity="0.3" '
                f'stroke="none" />')

    def get_graph_points(self, history, time_hist, time_revs_hist, retention, forecast, today_str):
        days = 30
        w, h = 530, 60
        today = datetime.datetime.strptime(today_str, "%Y-%m-%d").date()
        active = self.cfg.get("active_graphs_v14", ["reviews", "time_card", "retention", "forecast"])
        is_extended = "forecast" in active

        # Collect historical data (past 30 days)
        raw_rev, raw_time, raw_ret, raw_time_studied = [], [], [], []
        hist_meta = []
        for i in range(days-1, -1, -1):
            d = today - timedelta(days=i)
            d_s = d.strftime("%Y-%m-%d")
            r = history.get(d_s, 0)
            t = time_hist.get(d_s, 0)
            rt = time_revs_hist.get(d_s, r)  # idle-filtered count for time/card
            s = round((t/rt)/1000, 1) if rt > 0 else 0
            ts_mins = round(t / 1000 / 60, 1)  # total study time in minutes
            ret_data = retention.get(d_s, [0, 0])
            ret_pct = round((ret_data[0] / ret_data[1]) * 100, 1) if ret_data[1] > 0 else 0.0
            raw_rev.append(r)
            raw_time.append(s)
            raw_ret.append(ret_pct)
            raw_time_studied.append(ts_mins)
            hist_meta.append({"label": lang.cap_day(d), "rev": r, "time": s, "ret": ret_pct, "fut": 0, "ts_mins": ts_mins})

        # Backfill rolling averages into hist_meta (always computed so hover reflects plotted line)
        def _rolling(arr, period):
            return [round(sum(arr[max(0, i - period + 1):i + 1]) / len(arr[max(0, i - period + 1):i + 1]), 1)
                    for i in range(len(arr))]

        for _i, _avg in enumerate(_rolling(raw_rev,  self.cfg.get('reviews_rolling_avg_period', 7))):
            hist_meta[_i]['rev_avg']  = _avg
        for _i, _avg in enumerate(_rolling(raw_time, self.cfg.get('time_rolling_avg_period', 7))):
            hist_meta[_i]['time_avg'] = _avg
        for _i, _avg in enumerate(_rolling(raw_ret,  self.cfg.get('ret_rolling_avg_period', 7))):
            hist_meta[_i]['ret_avg']  = _avg
        for _i, _avg in enumerate(_rolling(raw_time_studied, self.cfg.get('time_studied_rolling_avg_period', 7))):
            hist_meta[_i]['ts_avg'] = _avg

        # Collect future forecast data (next 30 days)
        raw_fut = []
        fut_meta = []
        for j in range(1, days + 1):
            f_d = today + timedelta(days=j)
            f_s = f_d.strftime("%Y-%m-%d")
            f = forecast.get(f_s, 0)
            raw_fut.append(f)
            fut_meta.append({"label": lang.cap_day(f_d), "rev": 0, "time": 0, "ret": 0, "fut": f,
                             "rev_avg": 0, "time_avg": 0, "ret_avg": 0, "fut_avg": 0, "ts_mins": 0, "ts_avg": 0, "exams": []})
            if f_s in self.fsrs_band:
                fut_meta[-1]["fut_lo"], fut_meta[-1]["fut_hi"] = self.fsrs_band[f_s]

        # Backfill forecast rolling average
        for _i, _avg in enumerate(_rolling(raw_fut, self.cfg.get('forecast_rolling_avg_period', 7))):
            fut_meta[_i]['fut_avg'] = _avg

        # In extended mode the hover covers all 60 days; in 30-day mode only history
        meta_data = hist_meta + (fut_meta if is_extended else [])

        def get_path(arr, invert=False, fill=False, is_retention=False, line_color=None, smooth=True, auto_scale=False, shared_max=None, x_offset=0.0, x_span=None):
            if not arr: return ""
            clean_arr = [x if x is not None else 0 for x in arr]
            eff_w = x_span if x_span is not None else w
            if shared_max is not None:
                mx = shared_max
                min_v = 0
            else:
                mx = max(clean_arr) if max(clean_arr) > 0 else 1
                min_v = 0
                if is_retention:
                    valid = [v for v in clean_arr if v > 0]
                    if valid:
                        true_min = min(valid)
                        true_max = max(valid)
                        rng = true_max - true_min
                        if rng > 0:
                            padding = max(2, rng * 0.25)
                            min_v = max(0, true_min - padding)
                            mx = min(100, true_max + padding)
                        else:
                            min_v = max(0, true_min - 5)
                            mx = min(100, true_max + 5)
                    else:
                        min_v = 0
                        mx = 100
                elif auto_scale:
                    valid = [v for v in clean_arr if v > 0]
                    if valid:
                        true_min = min(valid)
                        true_max = max(valid)
                        rng = true_max - true_min
                        if rng > 0:
                            min_v = max(0, true_min - rng * 0.1)
                            mx = true_max + rng * 0.1
            pts = []
            step = eff_w / (len(clean_arr) - 1) if len(clean_arr) > 1 else eff_w
            pad = 5
            draw_h = h - (2 * pad)
            for i, val in enumerate(clean_arr):
                x = x_offset + i * step
                v_clamped = val
                if is_retention:
                    if v_clamped < min_v: v_clamped = min_v
                    if v_clamped > mx: v_clamped = mx
                rng = mx - min_v
                if rng <= 0: rng = 1
                ratio = (v_clamped - min_v) / rng
                if invert: y = pad + (ratio * draw_h)
                else: y = (h - pad) - (ratio * draw_h)
                pts.append(f"{x:.1f},{y:.1f}")
            d = f"M {pts[0]}"
            # smooth can be True (default tension), False (no smoothing), or a float (custom tension)
            if smooth:
                tension = smooth if isinstance(smooth, float) else 0.2
                for i in range(len(pts)-1):
                    p0 = pts[max(0, i - 1)]
                    p1 = pts[i]
                    p2 = pts[i + 1]
                    p3 = pts[min(len(pts) - 1, i + 2)]
                    def pc(s): return [float(v) for v in s.split(',')]
                    c0, c1, c2, c3 = pc(p0), pc(p1), pc(p2), pc(p3)
                    cp1x = c1[0] + (c2[0] - c0[0]) * tension
                    cp1y = c1[1] + (c2[1] - c0[1]) * tension
                    cp2x = c2[0] - (c3[0] - c1[0]) * tension
                    cp2y = c2[1] - (c3[1] - c1[1]) * tension
                    d += f" C {cp1x:.1f},{cp1y:.1f} {cp2x:.1f},{cp2y:.1f} {c2[0]:.1f},{c2[1]:.1f}"
            else:
                for pt in pts[1:]:
                    d += f" L {pt}"
            if fill:
                d_fill = d + f" L {x_offset + eff_w:.1f},{h} L {x_offset:.1f},{h} Z"
                stroke_c = line_color or self.cfg['base_color']
                # Generate a unique gradient per fill color so each filled graph
                # uses its own line_color for the shading, not the base theme color.
                import hashlib
                grad_id = "gfill_" + hashlib.md5(stroke_c.encode()).hexdigest()[:8]
                grad_def = (f'<linearGradient id="{grad_id}" x1="0%" y1="0%" x2="0%" y2="100%">'
                            f'<stop offset="0%" style="stop-color:{stroke_c};stop-opacity:0.3" />'
                            f'<stop offset="100%" style="stop-color:{stroke_c};stop-opacity:0" />'
                            f'</linearGradient>')
                return (f'<defs>{grad_def}</defs><path class="hm-fill" d="{d_fill}" fill="url(#{grad_id})" stroke="none" /> '
                        f'<path class="hm-line" pathLength="1" d="{d}" fill="none" stroke="{stroke_c}" stroke-width="2" />')
            color = line_color or "#95a5a6"
            return f'<path class="hm-line" pathLength="1" d="{d}" fill="none" stroke="{color}" stroke-width="2" />'

        svg_layers = ""
        legend_items = []

        if is_extended:
            # ── Extended 60-day view ─────────────────────────────────────────────
            # Reviews fill the left half (x=0→265), forecast the right (x=265→530).
            # Both share the same y-scale so the lines connect smoothly at today.
            x_mid = w / 2.0
            band_hi = [m.get("fut_hi", f) for m, f in zip(fut_meta, raw_fut)]
            shared_max = max(max(raw_rev) if raw_rev else 0, max(raw_fut) if raw_fut else 0,
                             max(band_hi) if self.fsrs_band and band_hi else 0) or 1

            # _rev_plot tracks whichever version of reviews data is actually drawn,
            # so the forecast bridge always starts exactly where the reviews line ends.
            _rev_plot = raw_rev
            if "reviews" in active:
                rev_color = self.cfg.get('graph_reviews_color', '#3498db')
                if self.cfg.get('reviews_rolling_avg', False):
                    window = self.cfg.get('reviews_rolling_avg_period', 7)
                    _rev_plot = [
                        sum(raw_rev[max(0, i - window + 1):i + 1]) / len(raw_rev[max(0, i - window + 1):i + 1])
                        for i in range(len(raw_rev))
                    ]
                    rev_label = tx("REVIEWS ({n}d avg)", n=window)
                else:
                    rev_label = tx("REVIEWS|graph")
                svg_layers += get_path(_rev_plot, False, True, line_color=rev_color,
                                       shared_max=shared_max, x_offset=0.0, x_span=x_mid)
                legend_items.append(f'<span style="color:{rev_color}">■ {rev_label}</span>')

            fsrs_active = self.cfg.get('fsrs_simulation_enabled', False) and _get_fsrs_params() is not None
            fut_color = self.cfg.get('fsrs_prediction_color', '#9b59b6') if fsrs_active else self.cfg.get('graph_forecast_color', '#95a5a6')
            smooth_val = 0.08 if fsrs_active else True
            if self.cfg.get('forecast_rolling_avg', False):
                fw = self.cfg.get('forecast_rolling_avg_period', 7)
                fut_draw = [sum(raw_fut[max(0,i-fw+1):i+1])/len(raw_fut[max(0,i-fw+1):i+1]) for i in range(len(raw_fut))]
                fut_label = tx("FSRS FORECAST ({n}d avg)", n=fw) if fsrs_active else tx("DUE ({n}d avg)", n=fw)
            else:
                fut_draw = raw_fut
                fut_label = tx("FSRS FORECAST") if fsrs_active else tx("DUE|graph")
            # Bridge: use the last plotted reviews value so the forecast begins exactly
            # where the reviews line ends — continuous even when rolling avg is on.
            bridge = _rev_plot[-1] if _rev_plot else 0
            if self.fsrs_band and fsrs_active:
                lo = [m.get("fut_lo", f) for m, f in zip(fut_meta, raw_fut)]
                hi = band_hi
                if self.cfg.get('forecast_rolling_avg', False):
                    lo = [sum(lo[max(0, i-fw+1):i+1]) / len(lo[max(0, i-fw+1):i+1]) for i in range(len(lo))]
                    hi = [sum(hi[max(0, i-fw+1):i+1]) / len(hi[max(0, i-fw+1):i+1]) for i in range(len(hi))]
                svg_layers += self._band_path([bridge] + lo, [bridge] + hi, fut_color, shared_max,
                                              x_mid, w - x_mid, h)
            svg_layers += get_path([bridge] + fut_draw, False, False, line_color=fut_color,
                                    smooth=smooth_val, shared_max=shared_max,
                                    x_offset=x_mid, x_span=w - x_mid)
            legend_items.append(f'<span style="color:{fut_color}">■ {fut_label}</span>')

            if "time_card" in active:
                time_color = self.cfg.get('graph_time_color', '#e67e22')
                if self.cfg.get('time_rolling_avg', False):
                    tw = self.cfg.get('time_rolling_avg_period', 7)
                    time_data = [sum(raw_time[max(0,i-tw+1):i+1])/len(raw_time[max(0,i-tw+1):i+1]) for i in range(len(raw_time))]
                    time_lbl = tx("TIME/CARD ({n}d avg)", n=tw)
                else:
                    time_data = raw_time
                    time_lbl = tx("TIME/CARD|graph")
                svg_layers += get_path(time_data, True, False, line_color=time_color,
                                       x_offset=0.0, x_span=x_mid)
                legend_items.append(f'<span style="color:{time_color}">■ {time_lbl}</span>')

            if "time_studied" in active:
                ts_color = self.cfg.get('graph_time_studied_color', '#3498db')
                if self.cfg.get('time_studied_rolling_avg', False):
                    tsw = self.cfg.get('time_studied_rolling_avg_period', 7)
                    ts_data = [sum(raw_time_studied[max(0,i-tsw+1):i+1])/len(raw_time_studied[max(0,i-tsw+1):i+1]) for i in range(len(raw_time_studied))]
                    ts_lbl = tx("TIME STUDIED ({n}d avg)", n=tsw)
                else:
                    ts_data = raw_time_studied
                    ts_lbl = tx("TIME STUDIED|graph")
                svg_layers += get_path(ts_data, False, True, line_color=ts_color,
                                       x_offset=0.0, x_span=x_mid)
                legend_items.append(f'<span style="color:{ts_color}">■ {ts_lbl}</span>')

            if "retention" in active:
                ret_color = self.cfg.get('graph_retention_color', '#f1c40f')
                if self.cfg.get('ret_rolling_avg', False):
                    rw = self.cfg.get('ret_rolling_avg_period', 7)
                    ret_data = [sum(raw_ret[max(0,i-rw+1):i+1])/len(raw_ret[max(0,i-rw+1):i+1]) for i in range(len(raw_ret))]
                    ret_lbl = tx("RETENTION ({n}d avg)", n=rw)
                else:
                    ret_data = raw_ret
                    ret_lbl = tx("RETENTION|graph")
                svg_layers += get_path(ret_data, False, False, is_retention=True,
                                       line_color=ret_color, x_offset=0.0, x_span=x_mid)
                legend_items.append(f'<span style="color:{ret_color}">■ {ret_lbl}</span>')

            # Subtle "today" centre divider
            svg_layers += (f'<line x1="{x_mid:.1f}" y1="5" x2="{x_mid:.1f}" y2="55"'
                           f' stroke="white" stroke-width="0.5" stroke-opacity="0.25" stroke-dasharray="2,3"/>')
        else:
            # ── Original 30-day historical view ─────────────────────────────────
            if "reviews" in active:
                rev_color = self.cfg.get('graph_reviews_color', '#3498db')
                if self.cfg.get('reviews_rolling_avg', False):
                    window = self.cfg.get('reviews_rolling_avg_period', 7)
                    rev_data = [
                        sum(raw_rev[max(0, i - window + 1):i + 1]) / len(raw_rev[max(0, i - window + 1):i + 1])
                        for i in range(len(raw_rev))
                    ]
                    rev_label = tx("REVIEWS ({n}d avg)", n=window)
                else:
                    rev_data = raw_rev
                    rev_label = tx("REVIEWS|graph")
                svg_layers += get_path(rev_data, False, True, line_color=rev_color)
                legend_items.append(f'<span style="color:{rev_color}">■ {rev_label}</span>')
            if "time_card" in active:
                time_color = self.cfg.get('graph_time_color', '#e67e22')
                if self.cfg.get('time_rolling_avg', False):
                    tw = self.cfg.get('time_rolling_avg_period', 7)
                    time_data = [sum(raw_time[max(0,i-tw+1):i+1])/len(raw_time[max(0,i-tw+1):i+1]) for i in range(len(raw_time))]
                    time_lbl = tx("TIME/CARD ({n}d avg)", n=tw)
                else:
                    time_data = raw_time
                    time_lbl = tx("TIME/CARD|graph")
                svg_layers += get_path(time_data, True, False, line_color=time_color)
                legend_items.append(f'<span style="color:{time_color}">■ {time_lbl}</span>')
            if "time_studied" in active:
                ts_color = self.cfg.get('graph_time_studied_color', '#3498db')
                if self.cfg.get('time_studied_rolling_avg', False):
                    tsw = self.cfg.get('time_studied_rolling_avg_period', 7)
                    ts_data = [sum(raw_time_studied[max(0,i-tsw+1):i+1])/len(raw_time_studied[max(0,i-tsw+1):i+1]) for i in range(len(raw_time_studied))]
                    ts_lbl = tx("TIME STUDIED ({n}d avg)", n=tsw)
                else:
                    ts_data = raw_time_studied
                    ts_lbl = tx("TIME STUDIED|graph")
                svg_layers += get_path(ts_data, False, True, line_color=ts_color)
                legend_items.append(f'<span style="color:{ts_color}">■ {ts_lbl}</span>')
            if "retention" in active:
                ret_color = self.cfg.get('graph_retention_color', '#f1c40f')
                if self.cfg.get('ret_rolling_avg', False):
                    rw = self.cfg.get('ret_rolling_avg_period', 7)
                    ret_data = [sum(raw_ret[max(0,i-rw+1):i+1])/len(raw_ret[max(0,i-rw+1):i+1]) for i in range(len(raw_ret))]
                    ret_lbl = tx("RETENTION ({n}d avg)", n=rw)
                else:
                    ret_data = raw_ret
                    ret_lbl = tx("RETENTION|graph")
                svg_layers += get_path(ret_data, False, False, is_retention=True, line_color=ret_color)
                legend_items.append(f'<span style="color:{ret_color}">■ {ret_lbl}</span>')

        return svg_layers, meta_data, "".join(legend_items), is_extended      # spaced by .spark-header's gap

def hex_to_rgb(hex_color):
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

def rgb_to_hex(rgb):
    return '#{:02x}{:02x}{:02x}'.format(int(rgb[0]), int(rgb[1]), int(rgb[2]))

def interpolate_color(color_start, color_end, ratio):
    ratio = max(0, min(1, ratio))
    r = int(color_start[0] + (color_end[0] - color_start[0]) * ratio)
    g = int(color_start[1] + (color_end[1] - color_start[1]) * ratio)
    b = int(color_start[2] + (color_end[2] - color_start[2]) * ratio)
    return f"#{r:02x}{g:02x}{b:02x}"

def blend_colors(c1_hex, c2_hex, ratio):
    r1, g1, b1 = hex_to_rgb(c1_hex)
    r2, g2, b2 = hex_to_rgb(c2_hex)
    r = r1 + (r2 - r1) * ratio
    g = g1 + (g2 - g1) * ratio
    b = b1 + (b2 - b1) * ratio
    return rgb_to_hex((r, g, b))

def _shade_color(hex_color, brightness):
    """Scale hex_color toward black by brightness factor (0.0=black, 1.0=full color)."""
    r, g, b = hex_to_rgb(hex_color)
    brightness = max(0.0, min(1.0, brightness))
    return rgb_to_hex((int(r * brightness), int(g * brightness), int(b * brightness)))

c_bad = (255, 85, 85)    # Red
c_mid = (255, 204, 0)    # Bright Yellow
c_good = (0, 204, 51)    # Green

def get_speed_color(seconds, cfg=None):
    if cfg is None: cfg = get_config()
    best_sec = float(cfg.get('speed_min', 3.0))
    worst_sec = float(cfg.get('speed_max', 15.0))
    if seconds <= best_sec: return rgb_to_hex(c_good)
    if seconds >= worst_sec: return rgb_to_hex(c_bad)
    ratio = (worst_sec - seconds) / (worst_sec - best_sec)
    if ratio < 0.5:
        local_ratio = ratio * 2
        return interpolate_color(c_bad, c_mid, local_ratio)
    else:
        local_ratio = (ratio - 0.5) * 2
        return interpolate_color(c_mid, c_good, local_ratio)

def _focus_color(score, rng):
    """Red → yellow → green across your own usual range of focus scores"""
    lo, hi = rng
    ratio = 0.5 if hi <= lo else max(0.0, min(1.0, (score - lo) / (hi - lo)))
    if ratio < 0.5:
        return interpolate_color(c_bad, c_mid, ratio * 2)
    return interpolate_color(c_mid, c_good, (ratio - 0.5) * 2)

def get_retention_color(percentage, cfg=None):
    if cfg is None: cfg = get_config()
    min_threshold = float(cfg.get('retention_min', 75)) / 100.0
    max_threshold = float(cfg.get('retention_max', 95)) / 100.0
    if percentage <= min_threshold: ratio = 0.0
    elif percentage >= max_threshold: ratio = 1.0
    else: ratio = (percentage - min_threshold) / (max_threshold - min_threshold)
    if ratio < 0.5:
        local_ratio = ratio * 2
        return interpolate_color(c_bad, c_mid, local_ratio)
    else:
        local_ratio = (ratio - 0.5) * 2
        return interpolate_color(c_mid, c_good, local_ratio)

def setup_timer():
    global refresh_timer
    cfg = get_config()
    interval = cfg.get('refresh_interval', 60) * 1000
    if refresh_timer:
        # Called on every deck browser render — keep the existing timer unless
        # the configured interval actually changed.
        try:
            if refresh_timer.interval() == interval:
                return
            refresh_timer.stop()
        except RuntimeError:
            pass
        refresh_timer = None
    refresh_timer = QTimer()
    refresh_timer.timeout.connect(on_refresh_timer)
    refresh_timer.start(interval)

_drawn_key = None      # _refresh_key() when the deck list's heatmap was last drawn


def _refresh_key():
    """What the deck list's heatmap is drawn from: the collection's last change, the
    latest answer, the Anki day and the theme. While it's the same, the minute's refresh
    has nothing new to show."""
    try:
        mod_, last = mw.col.db.first("SELECT (SELECT mod FROM col), (SELECT MAX(id) FROM revlog)")
        return (mod_, last, mw.col.sched.today, _is_dark_mode() or _home_always_dark())
    except Exception:
        return None


def on_refresh_timer():
    with _HomeDark():
        _on_refresh_timer()


def _on_refresh_timer():
    global _drawn_key
    if mw.state == "deckBrowser":
        key = _refresh_key()
        if key is not None and key == _drawn_key:
            return
        try:
            # Same scope as the deck screen, and never the slow parts: if they're
            # missing, warm them and leave the current heatmap up until next time.
            status = {}
            args = _main_heatmap_args(get_config())
            html_body = get_html_body_content(cache_only=QueryOp is not None, status=status, **args)
            if status.get("missing") or status.get("stale"):
                _warm_in_background("deckBrowser", args["deck_ids"], args["retention_deck_ids"], None)
            if status.get("missing"):
                return
            safe_html = json.dumps(html_body)
            js = (
                f"var root = document.getElementById('heatmap-root'); if(root) {{ "
                f"root.outerHTML = {safe_html}; "
                f"var hh = document.getElementById('hm-heatmap-head'), nr = document.getElementById('heatmap-root'); "
                f"if(hh && nr) {{ var ns = nr.querySelector('style'); if(ns) {{ hh.textContent = ns.textContent; ns.remove(); }} }} "
                f"if(window.initHeatmap) window.initHeatmap(); }}"
            )
            mw.deckBrowser.web.eval(js)
            _drawn_key = key
        except: pass

def _exam_countdown(exam_days, today_str, ahead_days=14):
    """The next exam, once it's ahead_days away or closer: a small calendar page with its
    date, then the name and how many days away it is."""
    today = datetime.datetime.strptime(today_str, "%Y-%m-%d").date()
    ahead = sorted(d for d in exam_days if today_str <= d)
    if not ahead:
        return ""
    day_s = ahead[0]
    exam_day = datetime.datetime.strptime(day_s, "%Y-%m-%d")
    days = (exam_day.date() - today).days
    if days > ahead_days:
        return ""
    names = f" {tx('and')} ".join(_html.escape(e.get("label", "Exam")) for e in exam_days[day_s])
    when = tx("today") if days == 0 else tx("tomorrow") if days == 1 else tx("in {n} days", n=days)
    new = ""
    if days and any(e.get("link") for e in exam_days[day_s]):      # with a plan (exam_window): today's new cards
        try:
            from . import exam_plan
            left, done = exam_plan.left_today(mw.col, exam_days[day_s], today, exam_day.date())
            if left:
                words = (txn(left, "{n} more new card today", "{n} more new cards today") if done else
                         txn(left, "{n} new card today", "{n} new cards today"))
                new = f'<span class="hm-exam-p">{words}</span>'
        except Exception:
            _log_exc()
    page = (f'<div class="hm-cal"><div class="hm-cal-m">{lang.cap_month(exam_day)}</div>'
            f'<div class="hm-cal-d">{exam_day.day}</div></div>')
    return f'{page}<b class="hm-exam-n">{names}</b><span class="hm-exam-w">{when}</span>{new}'


_home_facts = {}        # numbers from the last deck-list heatmap, for the notices (render())
_last_forecast = ("", {})       # (today, {day: cards due}) of the last heatmap drawn, for the exam window


def _streak_runs(hist):
    """(day, length of the streak through that day) for each studied day, in order."""
    out, run, prev = [], 0, None
    for d in sorted(k for k, v in hist.items() if v):
        try:
            o = datetime.date.fromisoformat(d).toordinal()
        except ValueError:
            continue
        run = run + 1 if prev is not None and o == prev + 1 else 1
        prev = o
        out.append((d, run))
    return out


def _longest_streak(hist):
    return max((n for _d, n in _streak_runs(hist)), default=0)


def _milestone_days(hist):
    """{day: label} for the days a streak reached 100 days (or a multiple), 365 or 500."""
    return {d: moments.milestone_label(n) for d, n in _streak_runs(hist)
            if moments.milestone(n) in ("100", "500", "year")}
_EXAM_CSS = """
.hm-notes { display: flex; flex-direction: column; align-items: center; gap: 4px; margin: 0 auto 14px; }
.glass-deck-container .hm-notes { margin: 10px auto 2px; }
.hm-note { display: flex; align-items: center; justify-content: center; gap: 7px; font-size: 12.5px; }
.hm-note-ic { display: flex; }
.hm-note-a { text-decoration: underline; text-underline-offset: 2px; cursor: pointer; }
.hm-note-x { opacity: .6; font-size: 15px; line-height: 1; cursor: pointer; padding: 0 4px; }
.hm-note-x:hover { opacity: 1; }
.hm-note-ic.amber { color: #d08a1e; }
.hm-note-ic.flame { color: #e0772e; }
.hm-note-ic.gold { color: #e2b03f; }
.hm-note-ic.gray { opacity: .6; }
.hm-note-ic.blue { color: #3a8ee6; }
.hm-note-ic.green { color: #3bab5a; }
.hm-note-ic.teal { color: #2aa892; }
/* a calendar page: the month on red over a white page with the day in black */
.hm-cal { width: 24px; flex: none; border-radius: 5px; overflow: hidden; background: #fff; text-align: center;
  box-shadow: 0 1px 3px rgba(0,0,0,.22), 0 0 0 1px rgba(0,0,0,.06); }
.hm-cal-m { background: #e5484d; color: #fff; font-size: 6.5px; font-weight: 700; letter-spacing: .6px; line-height: 9px; }
.hm-cal-d { color: #111; font-size: 12px; font-weight: 700; line-height: 15px; }
.hm-exam-n { font-size: 12.5px; font-weight: 600; color: var(--txt); }
.hm-exam-w { font-size: 12px; }
.hm-exam-p { border-left: 1px solid var(--border); padding-left: 8px; margin-left: 1px; font-weight: 500; }
.hm-note-pill .hm-exam-p { flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
/* With the Today pill: one pill that rolls between the finish time and the exam */
.hm-car { display: flex; flex-direction: column; align-items: center; }
/* The sides are stacked in one grid cell, so the window is always as wide as the widest
   side, whenever and however its text changes (an update, the time rolling, a font arriving
   late), with nothing to measure. The column can shrink to the box on a phone. */
.hm-car-win { position: relative; height: 32px; overflow: hidden; display: grid; grid-template-columns: minmax(0, auto); }
/* Each side stays on its own layer, resting at blur(0) rather than none: otherwise the
   browser moves it onto a layer as a slide starts and back off as it ends, and its text
   is drawn differently on and off a layer, so it flashes as it arrives and dims as it settles. */
.hm-car-s { grid-area: 1 / 1; align-self: start; min-width: 0; margin-top: 3px; padding: 0 3px;
  display: flex; justify-content: center;
  transform: translateY(0); opacity: 1; filter: blur(0);
  will-change: transform, opacity, filter; backface-visibility: hidden;
  transition: transform .55s cubic-bezier(.3,.7,.3,1), opacity .55s ease, filter .55s ease; }
.hm-car-s.below { transform: translateY(100%); opacity: 0; filter: blur(2px); }
.hm-car-s.above { transform: translateY(-100%); opacity: 0; filter: blur(2px); }
.hm-car.still .hm-car-s { transition: none; }
.hm-car-dots { display: flex; gap: 4px; margin-top: 1px; }
.hm-car-dots i { width: 4px; height: 4px; border-radius: 50%; background: currentColor; opacity: .2; transition: opacity .3s; }
.hm-car-dots i.on { opacity: .55; }
.hm-note-pill > span { display: flex; align-items: center; gap: 7px; }
.hm-note-pill .hm-cal, .hm-note .hm-cal { width: 18px; border-radius: 3.5px; }
.hm-note-pill .hm-cal-m, .hm-note .hm-cal-m { font-size: 5px; letter-spacing: .4px; line-height: 6.5px; }
.hm-note-pill .hm-cal-d, .hm-note .hm-cal-d { font-size: 9.5px; line-height: 11.5px; }
.hm-exam-w, .hm-note-w { font-weight: 500; opacity: .8; }
.hm-note-pill .hm-exam-n { font-size: inherit; }
/* Never wider than the deck list's box (a phone): a pill shrinks, its icon and label stay
   whole and the faded detail after them is cut short with an ellipsis */
.hm-notes, .hm-car, .hm-car-win { max-width: 100%; }
.hm-note { flex-wrap: wrap; text-align: center; }
.hm-car-s .rt-pill { max-width: 100%; min-width: 0; }
.hm-note-pill > span { min-width: 0; overflow: hidden; }
.hm-note-pill > span > * { flex: none; }
.hm-note-pill .hm-note-w, .hm-note-pill .hm-exam-w { flex: 0 1 auto; min-width: 0; overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; }
.hm-car-s .rt-pill > span:not(:only-child) { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
"""


def _fmt_mins(ms):
    m = ms / 60000
    if m >= 60:
        return tx("{h}h {m}m", h=int(m // 60), m=int(m % 60))
    return tx("{m}m", m=int(m)) if m >= 1 else "<" + tx("{m}m", m=1)


def _rgb(hex_color):
    h = str(hex_color or "").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except (ValueError, IndexError):
        return None


def _rgba(hex_color, alpha, fallback="rgba(255,255,255,0.12)"):
    rgb = _rgb(hex_color)
    return f"rgba({rgb[0]},{rgb[1]},{rgb[2]},{alpha})" if rgb else fallback


def _toward_white(hex_color, t):
    """The color moved a share t of the way to white, for lighter tints on the dark tooltip."""
    rgb = _rgb(hex_color)
    if not rgb:
        return f"rgba(255,255,255,{1 - 0.6 * t:.2f})"
    return "#%02x%02x%02x" % tuple(round(c + (255 - c) * t) for c in rgb)


# Review / learn / relearn segments: the heatmap color, then lighter tints of it.
_KIND_TINTS = ((0.0, tx("review|kind of answer")), (0.45, tx("learn|kind of answer")), (0.78, tx("relearn|kind of answer")))


# A small four-point star, for a milestone day's line in its tooltip
_STAR_SVG = ('<svg viewBox="0 0 10 10" width="1em" height="1em" style="display:inline-block;vertical-align:-0.12em">'
             '<path d="M5 0.8 L6.1 3.9 L9.2 5 L6.1 6.1 L5 9.2 L3.9 6.1 L0.8 5 L3.9 3.9 Z" fill="currentColor"/></svg>')


def _day_tip(day, count, ms, spd, new, ret, focus, fut, band, is_today, avg, kinds, color, note, exams, mile=None,
             done=None, hint=None, due=False):
    """A heatmap day's tooltip: the date and time spent, reviews with a chip against your
    average, a bar split into review / learn / relearn, retention, focus, speed and new
    cards, then the forecast, your note and exams."""
    esc = _html.escape
    head = lang.short_day(day, weekday=True)
    out = [f'<div class="tt-h"><b>{head}</b>' + (f'<span>{_fmt_mins(ms)}</span>' if ms else "") + "</div>"]
    if count:
        vs = ""
        if avg:
            d = round(100 * (count - avg) / avg)
            if abs(d) >= 5:
                up = d > 0
                bg = _rgba(color, 0.3) if up else "rgba(255,255,255,0.1)"
                vs = (f'<span class="tt-chip{"" if up else " tt-low"}" style="background:{bg}">'
                      f'{icon("up" if up else "down", "1em", 2.2)}{tx("{n}% above avg", n=abs(d)) if up else tx("{n}% below avg", n=abs(d))}</span>')
        out.append(f'<div class="tt-r"><span>{txn(count, "{n} reviews", "{n} reviews")}</span>{vs}</div>')
        parts = [(n, _toward_white(color, t), label) for n, (t, label) in zip(kinds or (), _KIND_TINTS) if n > 0]
        if len(parts) > 1:
            out.append('<div class="tt-split">' + "".join(
                f'<i style="flex:{n};background:{c}"></i>' for n, c, _ in parts) + "</div>")
            out.append('<div class="tt-key">' + "".join(
                f'<span><i style="background:{c}"></i>{num(n)} {label}</span>' for n, c, label in parts) + "</div>")
        cells = [tx("Retention {n}%", n=f"{ret:.0f}") if ret is not None else None,
                 tx("Focus {n}%", n=round(100 * focus)) if focus is not None else None,
                 tx("{n} s a card", n=lang.dec(spd)) if spd else None,
                 txn(new, "{n} new", "{n} new") if new else None]
        cells = [c for c in cells if c]
        out.append('<div class="tt-g">' + "".join(f"<span>{c}</span>" for c in cells) + "</div>")
    elif not fut:
        out.append(f'<div class="tt-m">{tx("No reviews")}</div>')
    if fut:
        rng = f" ({band[0]}–{band[1]})" if band else ""
        out.append(f'<div class="tt-r tt-m"><span>{tx("{n} left", n=num(fut)) if is_today else tx("{n} due", n=num(fut)) if due else tx("{n} forecast", n=num(fut))}{rng}</span></div>')
        if hint and hint.get("day"):
            nxt = " · " + tx("+{n} next day", n=num(hint["next"])) if hint.get("next", 0) >= 5 else ""
            out.append(f'<div class="tt-m">{tx("+{n} if you add {new} new", n=num(hint["day"]), new=num(hint["batch"]))}{nxt}</div>')
    if mile:
        out.append(f'<div class="tt-ex"><span style="color:#e2b03f">{_STAR_SVG}</span>{esc(mile)}</div>')
    if note:
        out.append(f'<div class="tt-note">{esc(note)}</div>')
    if done:
        out.append('<div class="tt-done">' + "".join(f'<div>✓ {esc(t)}</div>' for t in done[:8])
                   + (f'<div class="tt-m">{tx("+{n} more", n=len(done) - 8)}</div>' if len(done) > 8 else "") + '</div>')
    for ex in exams:
        out.append(f'<div class="tt-ex"><span style="color:{esc(ex.get("color", "#e74c3c"))}">{icon("flag")}</span>'
                   f'{esc(ex.get("label", "Exam"))}</div>')
    return "".join(out)


def _cell_shape(cfg):
    """'square' | 'rounded' | 'circle'. Configs from before the Cell Shape setting
    only have border_radius, so infer the shape from it (circle once the radius
    reaches half the cell) and nobody's heatmap changes on update."""
    shape = cfg.get("cell_shape")
    if shape in ("square", "rounded", "circle"):
        return shape
    r, size = cfg.get("border_radius", 2), cfg.get("cell_size", 10)
    if r * 2 >= size:
        return "circle"
    return "square" if r <= 0 else "rounded"


def _avg_start(cfg, today) -> date:
    """AVG's first day with avg_period "custom": the date you picked (never after today),
    else a year back."""
    try:
        d = date.fromisoformat(str(cfg.get("avg_start") or ""))
    except ValueError:
        d = None
    return min(d, today) if d else today - timedelta(days=365)


def _avg_title(cfg, today) -> str:
    """What the AVG number averages over, for its tooltip."""
    p = cfg.get("avg_period", "year")
    if p == "custom":
        d = _avg_start(cfg, today)
        return tx("Reviews a day since {date}", date=lang.short_day(d, year=True))
    return {"week": tx("Reviews a day, past week"), "month": tx("Reviews a day, past month"),
            "all": tx("Reviews a day, all time")}.get(p, "Reviews a day, past year")


def _narrow_css(hud_width: int) -> str:
    """Narrow screens (a phone, e.g. Anki on iOS through Kioku, or a slim window): the card
    and deck list give up their fixed widths and fit the screen, and below 520px the stats
    row, view buttons, legend and deck list tighten so nothing runs off the edge. Placed
    after the rules it loosens, so the same !important ones lose to it."""
    return f"""
        @media (max-width: {hud_width + 40}px) {{
            .hud {{ width: auto !important; min-width: 0 !important; max-width: none !important;
                    margin: 8px 6px !important; box-sizing: border-box; }}
            .glass-deck-container {{ width: auto !important; min-width: 0 !important; margin: 12px 6px !important;
                                     box-sizing: border-box; }}
            .overview-glass-container {{ width: auto !important; min-width: 0 !important; max-width: none !important;
                                         margin: 12px 6px !important; box-sizing: border-box; }}
            /* Anki's overview is a table 400px wide (counts | Study Now): let it fit the box instead */
            .overview-glass-container table {{ width: 100% !important; max-width: 100%; }}
            /* Anki's own deck list CSS: name column at least 15em, counts 4em, 1rem table padding */
            .glass-deck-container table {{ padding: 4px !important; }}
            .glass-deck-container .decktd {{ min-width: 8em !important; max-width: none !important; }}
        }}
        @media (max-width: 600px) {{
            /* Deck list, fixed layout: the header row sets the small columns' widths, spaced evenly
               (New, Learn, Due, Ratio, then a slim gear column), and the name column gets the rest.
               With auto layout WebKit (iOS, Kioku) handed the spare width to the Ratio column and
               squeezed the names to a few letters. */
            .glass-deck-container table {{ padding: 0 !important; table-layout: fixed !important; width: 100% !important; }}
            .glass-deck-container th.count {{ width: 46px !important; }}
            .glass-deck-container th.heatmap-ratio-header {{ width: 42px !important; }}
            .glass-deck-container th.optscol {{ width: 22px !important; }}
            .glass-deck-container td, .glass-deck-container th {{ padding-left: 2px !important; padding-right: 2px !important; }}
            .glass-deck-container th:first-child, .glass-deck-container td:first-child {{ padding-left: 6px !important; }}
            .glass-deck-container .count {{ min-width: 0 !important; }}
            .glass-deck-container .decktd {{ min-width: 0 !important; max-width: none !important; overflow: hidden;
                                             white-space: nowrap !important; }}
            .glass-deck-container .decktd a.deck {{ max-width: calc(100% - 1.3em); overflow: hidden;
                                                    text-overflow: ellipsis; white-space: nowrap; vertical-align: middle; }}
            .glass-deck-container .decktd .rt-inline {{ overflow: hidden; text-overflow: ellipsis; }}
        }}
        @media (max-width: 520px) {{
            .hud {{ padding: 12px 10px !important; border-radius: 14px; }}
            .mid {{ height: auto; margin-bottom: 16px; }}
            .stat-group {{ min-width: 0; }}
            .stat-val {{ font-size: 18px; letter-spacing: -0.4px; }}
            .divider {{ margin: 0 5px; }}
            .spacer {{ min-width: 4px; }}
            .toggle-wrapper {{ flex-wrap: wrap; row-gap: 6px; }}
            .mode-toggle {{ max-width: 100%; overflow-x: auto; scrollbar-width: none; }}
            .mode-toggle::-webkit-scrollbar {{ display: none; }}
            .toggle-opt {{ padding: 0 8px; white-space: nowrap; }}
            .h-divider {{ display: none; }}
            .stats-link {{ margin-left: auto; }}
            .spark-header {{ display: block; text-align: center; text-wrap: balance; white-space: normal;
                             height: auto; min-height: 14px; line-height: 14px; }}
            .spark-header > span {{ display: inline-block; white-space: nowrap; margin: 0 5px; }}
            body {{ margin-left: 4px !important; margin-right: 4px !important; }}
            .glass-deck-container {{ padding: 10px 6px !important; }}
            .glass-deck-container th.count {{ width: 38px !important; }}
            .glass-deck-container th.heatmap-ratio-header {{ width: 32px !important; }}
            .glass-deck-container th.optscol {{ width: 18px !important; }}
            .glass-deck-container th {{ font-size: 9px !important; letter-spacing: .5px; }}
            .glass-deck-container a {{ font-size: 13px !important; }}
            .stat-badge {{ width: 34px; font-size: 11px; padding: 2px 0; }}
            .activity-ring-svg {{ width: 20px; height: 20px; }}
            .overview-glass-container {{ padding: 14px 16px !important; }}
            .overview-glass-container td {{ padding: 6px 8px !important; font-size: 14px !important; }}
            .overview-glass-container td:last-child {{ font-size: 17px !important; }}
        }}
        @media (max-width: 360px) {{
            .stat-val {{ font-size: 16px; }}
            .divider {{ margin: 0 3px; }}
        }}
    """


def _hz(px) -> str:
    """A heatmap measure in px that grows with --hz (Aether at phone width; 1 elsewhere)."""
    return f"calc({px}px * var(--hz, 1))"


def _month_gap(cfg) -> int:
    """Extra space between months with separate_months, in px (on top of the cell gap)."""
    return max(2, round(cfg['cell_size'] * 0.3))


def _cell_radius_css(cfg):
    # Percentages of the cell, so each shape looks the same at any cell size.
    # Square keeps a slight softening; rounded sits between it and the circle.
    return {"square": "12%", "rounded": "30%", "circle": "50%"}[_cell_shape(cfg)]


def _week_first(cfg) -> int:
    """The weekday (date.weekday(), 0 = Monday) the heatmap's weeks start on."""
    return 0 if (cfg or {}).get("week_start") == "mon" else 6


def _weeks_ahead(cfg) -> int:
    """Empty weeks after this one when the heatmap opens (0-52). Before 1.9.5 the setting
    was weeks of history in a one-year window; that's carried over."""
    v = cfg.get("weeks_ahead")
    try:
        v = int(v) if v is not None else 52 - int(cfg.get("weeks_back", 26))
    except (TypeError, ValueError):
        v = 26
    return max(0, min(52, v))


_OLDER = {}             # page token -> how that heatmap draws its older weeks
_older_seq = 0
OLDER_WEEKS = 26        # weeks per load when scrolling back


def _older_register(start, end, hist, cells, labels, cell_w) -> str:
    """Remember how this heatmap draws its cells, for the older weeks it loads as you
    scroll back. The page's token, or "" when there's no older history."""
    global _older_seq
    days = [d for d, v in hist.items() if v]
    if not days:
        return ""
    try:
        first = date.fromisoformat(min(days))
    except ValueError:
        return ""
    first -= timedelta(days=(first.weekday() - start.weekday()) % 7)       # the start of its week
    if first >= start:
        return ""
    _older_seq += 1
    tok = str(_older_seq)
    _OLDER[tok] = {"start": start, "end": end, "first": first, "cells": cells,
                   "labels": labels, "cell_w": cell_w}
    for old in list(_OLDER)[:-4]:
        _OLDER.pop(old, None)
    return tok


_TIPS = {}              # page token -> how that heatmap writes a day's hover text
_tips_seq = 0
TIP_DAYS = 14           # days either side sent along with the one asked for, so moving on is instant


def _tips_register(fn) -> str:
    """Remember how this heatmap writes a day's hover text: the page asks for it on hover
    (it was three quarters of the page when every square carried its own)."""
    global _tips_seq
    _tips_seq += 1
    _TIPS[str(_tips_seq)] = fn
    for old in list(_TIPS)[:-4]:
        _TIPS.pop(old, None)
    return str(_tips_seq)


def _send_tips(tok: str, day: str, web) -> None:
    fn = _TIPS.get(tok)
    if fn is None or web is None:
        return
    mid, out = date.fromisoformat(day), {}
    for k in range(-TIP_DAYS, TIP_DAYS + 1):
        d = mid + timedelta(days=k)
        out[d.isoformat()] = fn(d)
    web.eval("window.hmTips && hmTips(%s, %s);" % (json.dumps(tok), json.dumps(out)))


def _older_weeks(tok: str, web) -> None:
    """The next OLDER_WEEKS weeks before what the heatmap shows, added to its left."""
    o = _OLDER.get(tok)
    if not o or web is None:
        return
    start = max(o["first"], o["start"] - timedelta(weeks=OLDER_WEEKS))
    cells = o["cells"](start, o["start"] - timedelta(days=1)) if start < o["start"] else ""
    o["start"] = start
    labels, width = o["labels"](start, o["end"])
    web.eval("window.hmOlder && hmOlder(%s, %s, %d, %s);" % (
        json.dumps(cells), json.dumps(labels), width,
        "true" if start <= o["first"] else "false"))


@functools.lru_cache(maxsize=4096)
def _rgba_css(hex_color, alpha: str) -> str:
    """'#rrggbb' at this opacity as rgba(); the same few colors come up for every cell."""
    try:
        a = float(alpha)
        if a >= 0.995 and isinstance(hex_color, str) and hex_color.startswith("#"):
            return hex_color
        h_clean = hex_color.lstrip('#')
        r, g, b = tuple(int(h_clean[i:i+2], 16) for i in (0, 2, 4))
        a_str = f"{a:.2f}".rstrip("0").rstrip(".") or "0"
        return f"rgba({r},{g},{b},{a_str})"
    except Exception:
        return hex_color


# Order of the per-view colors in each heatmap cell's data-bgs attribute.
HEATMAP_MODES = ('volume', 'retention', 'score', 'time', 'new_cards', 'focus', 'journal')
VIEWS_MAX = 5           # views in the heatmap's toggle bar, Volume included
_VIEW_FLAGS = (("retention", "show_mode_retention", tx("RETENTION|heatmap view")), ("score", "show_mode_speed", tx("SPEED|heatmap view")),
               ("time", "show_mode_time", tx("TIME|heatmap view")), ("new_cards", "show_mode_newcards", tx("NEW|heatmap view")),
               ("focus", "show_mode_focus", tx("FOCUS|heatmap view")), ("journal", "show_mode_journal", tx("JOURNAL|heatmap view")))


def _enabled_views(cfg, focus_ok=True) -> list:
    """The views in the toggle bar, in order: Volume, then the ones turned on (Focus only with
    a focus score), at most VIEWS_MAX in all. Older configs could have more on: the first win."""
    out = ["volume"]
    for mode, key, _label in _VIEW_FLAGS:
        if cfg.get(key, DEFAULT_CONFIG.get(key, True)) and (mode != "focus" or focus_ok):
            out.append(mode)
    return out[:VIEWS_MAX]

def get_html_body_content(deck_ids=None, is_overview=False, retention_deck_ids=None,
                          cache_only=False, status=None):
    """Heatmap HTML. With cache_only, skips the slow parts (see FastEngine) and
    fills status with 'missing' / 'stale' so the caller can compute them later."""
    cfg = get_config()
    eng = FastEngine(cache_only=cache_only)
    # Forecast off (the default): future days show the cards already scheduled for them
    fc_due = not (cfg.get('fsrs_simulation_enabled', False) and _get_fsrs_params() is not None)
    
    active_graphs = cfg.get("active_graphs_v14", [])
    show_graph = cfg.get("show_graph", True)
    
    try: opacity = float(cfg.get("glass_opacity", 0.4))
    except: opacity = 0.4
        
    monochrome = cfg.get("monochrome_text", False)
    enable_shadows = cfg.get("enable_shadows", True)
    
    modern_theme = cfg.get("modern_deck_theme", True)
    enable_glass_bg = cfg.get("enable_deck_glass", True)
    show_ratio = cfg.get("show_deck_ratio", True)

    # Pill colors
    pill_new = cfg.get("pill_new_color", "#4a90e2")
    pill_learn = cfg.get("pill_learn_color", "#e74c3c")
    pill_due = cfg.get("pill_due_color", "#f1c40f")
    filtered_color = cfg.get("filtered_deck_color", "#20b2aa")

    # Deck list width
    deck_width = cfg.get("deck_list_width", 60)

    enable_glass = cfg.get("enable_glass", True)

    notes = cfg.get('daily_notes', {})
    base_c = cfg.get('base_color', "#8e44ad") 
    
    # Normalize exam data to list format per day
    raw_exams = cfg.get("exam_days", {})
    exam_days = {}
    if isinstance(raw_exams, list):
        # Very old format: list of date strings
        for ex_date in raw_exams:
            exam_days[ex_date] = [{"label": "Exam", "color": "#e74c3c"}]
    else:
        for ex_date, ex_data in raw_exams.items():
            if isinstance(ex_data, list):
                exam_days[ex_date] = ex_data
            else:
                # Old format: single dict per day
                exam_days[ex_date] = [ex_data]

    need_deck_stats = bool(not is_overview and modern_theme and show_ratio)
    hist, time_hist, time_revs_hist, new_cards_hist, retention, forecast, today_revs, today_rate, avg_time, total_mins, cards_due, daily_avg, streak, pct_week, pct_month, today_str, start_dt, deck_stats, avg_period = eng.get_data(deck_ids=deck_ids, retention_deck_ids=retention_deck_ids, need_deck_stats=need_deck_stats)
    global _last_forecast
    _last_forecast = (today_str, forecast or {})
    
    if is_overview or not modern_theme or not show_ratio:
        deck_stats_json = "{}"
    else:
        compact_stats = {k: {fk: fv for fk, fv in v.items() if fv} for k, v in deck_stats.items() if any(v.values())}
        deck_stats_json = json.dumps(compact_stats, separators=(",", ":"))
    if status is not None:
        status.update(missing=eng.missing, stale=eng.stale)
    exam_inner = (_exam_countdown(exam_days, today_str, int(cfg.get('exam_countdown_days', 14) or 14))
                  if cfg.get('exam_countdown', True) and not is_overview else "")
    hud_class = "hud hm-loading" if eng.missing else "hud"
    # Elemental's logo: its dots orbit while the history loads (shown only if that takes a
    # moment), and it sits over the grid of a profile with no reviews yet
    _bnight = _is_dark_mode()
    loadmark_html = ""
    if eng.missing:
        _still = brand.still_js(lowpower.motion(cfg))
        loadmark_html = (
            f'<div class="hm-loadmark" id="hm-loadmark">{brand.svg(base_c, _bnight, 16)}'
            f'<span>{tx("Loading your history")}</span></div>'
            f'<script>{brand.SCRIPT}(function(){{var m=document.getElementById("hm-loadmark");'
            f'if(!m)return;var still={_still};'
            f'setTimeout(function(){{m.classList.add("on")}},still?0:400);'
            f'window.hmLogo(m.querySelector("svg"),true,still);}})();</script>')
    try:
        _no_reviews = not eng.missing and not any(hist.values()) and not int(today_revs or 0)
    except (TypeError, ValueError):
        _no_reviews = False
    empty_html = (f'<div class="hm-empty">{brand.svg(base_c, _bnight, 34)}'
                  f'<div>{tx("Do a review and your first square lights up.")}</div></div>') if _no_reviews else ""
    
    svg_paths, meta_data, legend_html, is_extended_forecast = eng.get_graph_points(hist, time_hist, time_revs_hist, retention, forecast, today_str)

    # Inject exam info and ensure exams field exists on historical entries
    _meta_today = datetime.datetime.strptime(today_str, "%Y-%m-%d").date()
    for _mi, _me in enumerate(meta_data):
        if is_extended_forecast:
            _md = _meta_today - timedelta(days=(29 - _mi)) if _mi < 30 else _meta_today + timedelta(days=(_mi - 29))
        else:
            _md = _meta_today - timedelta(days=(29 - _mi))
        _ex_list = exam_days.get(_md.strftime("%Y-%m-%d"), [])
        _me.setdefault('rev_avg', 0)
        _me['exams'] = [{'label': _ex.get('label', 'Exam'), 'color': _ex.get('color', '#e74c3c')} for _ex in _ex_list]

    _today_dt = _meta_today

    # Exam days on the graph (graph_marks.py draws them)
    exam_marks = bool(cfg.get('show_exam_markers', True)) and any(_me['exams'] for _me in meta_data)

    # Total window is always 365 days from start; snap end to the last day of that week
    raw_end_dt = start_dt + timedelta(days=364)
    days_to_end = (start_dt.weekday() + 6 - raw_end_dt.weekday()) % 7
    end_dt = raw_end_dt + timedelta(days=days_to_end)

    cell_w = cfg['cell_size'] + cfg['cell_gap']
    total_days = (end_dt - start_dt).days + 1
    num_weeks = (total_days // 7)
    total_width_px = num_weeks * cell_w
    
    sep_months = bool(cfg.get("separate_months", False))
    month_gap = _month_gap(cfg)     # between months, with separate_months

    def _month_name(day):
        name = lang.cap_month(day)
        return name + day.strftime(" ’%y") if day.month == 1 else name    # JAN ’26: years apart once you scroll back

    def _month_labels(a, b):
        """Month labels for the weeks from a (the first day of a week) to b, and the grid's width. With
        separate months, the week a month starts in is split in two columns, plus a gap
        (as _cells_between lays it out), and each name is centered over its month."""
        month_html = ""
        temp_curr = a
        col_idx = 0
        x = 0
        last_label_end_pos = -50
        blocks = []         # separate months: [name, left, right] of each month's block

        while temp_curr <= b:
            m_label = ""
            left_pos = x
            for d in range(7):
                check_day = temp_curr + timedelta(days=d)
                if check_day.day == 1:
                    m_label = _month_name(check_day)
                    if sep_months:
                        if d:       # the old month keeps this column
                            if blocks:
                                blocks[-1][2] = x + cfg['cell_size']
                            x += cell_w
                        left_pos = x + month_gap
                        x = left_pos        # the next week's column comes right after this one
                        blocks.append([m_label, left_pos, left_pos + cfg['cell_size']])
                    break
            if sep_months:
                if not blocks:      # the first block: whatever month the grid starts in
                    blocks.append([_month_name(temp_curr), x, x])
                blocks[-1][2] = x + cfg['cell_size']
            else:
                if not m_label and col_idx == 0:
                    m_label = _month_name(temp_curr)
                if m_label and left_pos > last_label_end_pos + 10:
                    month_html += f'<div style="position:absolute; left:calc({left_pos}px * var(--hz, 1));">{m_label}</div>'
                    last_label_end_pos = left_pos + (38 if "’" in m_label else 25)
            temp_curr += timedelta(days=7)
            col_idx += 1
            x += cell_w

        for name, lo, hi in blocks:
            w = len(name) * 6 + 2               # about how wide the name is (9px bold)
            if hi - lo >= w:
                left = round((lo + hi - w) / 2)
            elif lo + w <= x:                   # a month only partly shown: from its left edge
                left = lo
            else:
                continue
            if left > last_label_end_pos + 6:
                month_html += (f'<div style="position:absolute; left:calc({left}px * var(--hz, 1)); width:calc({w}px * var(--hz, 1)); '
                               f'text-align:center; white-space:nowrap;">{name}</div>')
                last_label_end_pos = left + w
        return month_html, x

    month_html, total_width_px = _month_labels(start_dt, end_dt)

    _custom_max = int(cfg.get('color_scale_max', 0))
    max_rev = _custom_max if _custom_max > 0 else (max(hist.values()) if hist else 1)
    max_score = 1
    for d_key, r_data in retention.items():
        if r_data[0] > max_score: max_score = r_data[0]

    curr_mode = cfg.get('display_mode', 'volume')
    # FOCUS view: each day's focus score (Time Left's model; all decks). Without
    # Time Left there's no score, so the view is hidden and falls back to volume.
    focus_days, focus_range = {}, (0.6, 0.85)
    if cfg.get("show_mode_focus", True):
        try:
            got = time_left.lock_days() if time_left.enabled() else None
            if got:
                focus_days, focus_range = got
        except Exception:
            pass
    views = _enabled_views(cfg, bool(focus_days))
    if curr_mode not in views:       # turned off (or Focus without a score): back to Volume
        curr_mode = 'volume'
    # Journal: your day note, what you did (daily_done) and the days you saw all your reviews
    j_done = cfg.get('daily_done') or {}
    j_color = cfg.get('journal_color') or DEFAULT_CONFIG['journal_color']
    try:
        _j_today = datetime.datetime.fromtimestamp(int(mw.col.sched.day_cutoff) - 86400).date()
        journal.ensure(cfg, mw.col.conf.get('rollover', 4), _j_today,
                       then=lambda: _refresh_heatmap_screen() if mw.state in ("deckBrowser", "overview") else None)
    except Exception:
        pass
    j_auto = lambda ds: journal.auto_items(cfg, ds)
    # Every view's color is computed for every cell and stored on it (data-bgs,
    # in HEATMAP_MODES order), so switching views is a recolor in the page.
    intensity_curve = cfg.get('cell_intensity_curve', 0.7)
    gradient_mode = 'glow'      # the only mode now; the old opacity/shade ones were dropped
    glow_flip = _glow_inverted(cfg)
    dark_factor = max(0.0, min(1.0, cfg.get('shade_dark_factor', 0.15)))
    min_opacity = cfg.get('cell_min_opacity', 0.05)

    glow_night = _is_dark_mode()
    # Streak milestones (every 100th day of a streak, each full year): a gold hairline with a
    # soft warm light around the day, the same days the tooltip gives its star. Still, no motion.
    mark_miles = bool(cfg.get("streak_marks", True))
    mile_gold, mile_light = (("#f0c35a", "rgba(240,195,90,.55)") if glow_night
                             else ("#c48f17", "rgba(196,143,23,.45)"))
    glow_contrast = cfg.get('glow_contrast', themes.GLOW_CONTRAST)
    glow_rank = {}
    if gradient_mode == 'glow':
        # Rank against the days on the heatmap only: the history goes back further,
        # and older, lighter years would push every day shown up into the top shades.
        lo_s = start_dt.strftime("%Y-%m-%d") if hasattr(start_dt, "strftime") else str(start_dt)

        def shown(h):
            return [v for d, v in h.items() if lo_s <= d <= today_str]
        glow_rank = {'volume': themes.glow_ranker(shown(hist)),
                     'time': themes.glow_ranker(shown(time_hist)),
                     'new_cards': themes.glow_ranker(shown(new_cards_hist))}

    # Journal: a day is shaded by how much you wrote (words in its note and in the things
    # you added), against your longer days on the heatmap (the 90th percentile, at least
    # J_REF_MIN words, is the darkest). A square root, so short entries still show.
    # Days with only Anki's own items (nothing written) get the faintest tint.
    J_REF_MIN = 25
    def j_words(ds):
        txt = " ".join([notes.get(ds, "")] + [str(x) for x in (j_done.get(ds) or [])])
        return len(re.findall(r"\w+", txt))
    _j_lo = lo_s if gradient_mode == 'glow' else "0000"
    _j_ws = sorted(w for w in (j_words(d) for d in set(notes) | set(j_done) if _j_lo <= d <= today_str) if w)
    j_ref = max(J_REF_MIN, _j_ws[min(len(_j_ws) - 1, int(len(_j_ws) * 0.9))] if _j_ws else 0)

    def scaled_fill(color, ratio, view=None, value=0):
        """(hex, alpha) for a single-color gradient at ratio 0..1. Glow places the
        value by rank among that view's days instead (see themes.glow)."""
        if gradient_mode == 'glow' and view in glow_rank:
            t = glow_rank[view](value)
            return themes.glow(color, 1.0 - t if glow_flip else t, glow_night, glow_contrast), 1.0
        scaled = ratio ** intensity_curve
        if gradient_mode in ('shade', 'shade_inverted'):
            if gradient_mode == 'shade':
                brightness = dark_factor + (1.0 - dark_factor) * scaled
            else:
                brightness = 1.0 - (1.0 - dark_factor) * scaled
            return _shade_color(color, brightness), 1.0
        return color, max(min_opacity, scaled)

    # Forecast days: shaded by predicted cards in their own color, on the same scale as
    # past days (glow: placed among the days shown). Off: one flat forecast color.
    shade_fc = fc_due or bool(cfg.get('forecast_shading', False))
    shade_c = cfg.get('forecast_shade_color') or DEFAULT_CONFIG['forecast_shade_color']

    # Before the history has loaded (the first draw), scale against the forecast itself.
    has_hist = any(v > 0 for v in hist.values())
    fc_max = max_rev if has_hist else max(list(forecast.values()) + [1])

    # Cards due: the days ahead are shaded against each other (they're nearly always lighter
    # than past days, so on the past's scale they'd all look the same)
    fc_own = max(list(forecast.values()) + [1]) if fc_due else 0

    def forecast_fill(f):
        if not shade_fc:
            return cfg['forecast_color'], 0.5
        if fc_own:
            t = min(1.0, f / fc_own) ** 0.75
            if gradient_mode == 'glow':
                return themes.glow(shade_c, 1.0 - t if glow_flip else t, glow_night, glow_contrast), 1.0
            return scaled_fill(shade_c, t)
        if gradient_mode == 'glow':
            t = glow_rank['volume'](f) if has_hist and 'volume' in glow_rank else min(1.0, f / fc_max)
            if glow_flip:
                t = 1.0 - t
            return themes.glow(shade_c, t, glow_night, glow_contrast), 1.0
        return scaled_fill(shade_c, min(1.0, f / max(fc_max, 1)))

    # Pre-compute scale ceilings for the two custom solid-color modes
    _time_max_cfg = int(cfg.get('color_scale_max_time', 0))
    _nc_max_cfg   = int(cfg.get('color_scale_max_newcards', 0))
    max_time_mins = _time_max_cfg if _time_max_cfg > 0 else (
        max((v / 1000 / 60) for v in time_hist.values()) if time_hist else 1)
    max_nc = _nc_max_cfg if _nc_max_cfg > 0 else (
        max(new_cards_hist.values()) if new_cards_hist else 1)
    # Colors for custom modes
    time_cell_color = cfg.get('custom_time_color', '#e67e22')
    nc_cell_color   = cfg.get('custom_newcards_color', '#27ae60')

    # Days a streak reached 100 (or a multiple), a year or 500: a line in that day's tooltip,
    # and a warm gold glow on the cell (.hm-mile)
    try:
        mile_days = _milestone_days(hist)
    except Exception:
        mile_days = {}

    def _hover_text(day):
        """[tooltip, the line above the graph] for a day (see _tips_register)."""
        d_s = day.strftime("%Y-%m-%d")
        count = hist.get(d_s, 0)
        t_val = time_hist.get(d_s, 0)
        t_rev = time_revs_hist.get(d_s, count)  # idle-filtered count for time/card
        spd = round((t_val/t_rev)/1000, 1) if t_rev > 0 else 0
        ret_data = retention.get(d_s, [0, 0])
        ret_pct = round((ret_data[0]/ret_data[1])*100, 1) if ret_data[1] > 0 else 0.0
        f_val = forecast.get(d_s, 0)
        exam_list = exam_days.get(d_s, [])
        tip = _day_tip(day, count, t_val, spd, new_cards_hist.get(d_s, 0), ret_pct if ret_data[1] else None,
                       focus_days[d_s][0] if d_s in focus_days else None, f_val,
                       None if fc_due else eng.fsrs_band.get(d_s), d_s == today_str, daily_avg,
                       eng.kinds.get(d_s), base_c, notes.get(d_s, "").strip(), exam_list, mile_days.get(d_s),
                       done=j_auto(d_s) + list(j_done.get(d_s) or []),
                       hint=None if fc_due else getattr(eng, "new_hint", None), due=fc_due)
        rev_c = cfg.get('graph_reviews_color', '#3498db')
        time_c = cfg.get('graph_time_color', '#e67e22')
        ret_c = cfg.get('graph_retention_color', '#f1c40f')
        fut_c = cfg.get('graph_forecast_color', '#95a5a6')
        line = f"<span>{lang.cap_day(day)}</span><span style='color:{rev_c}'>{count} {tx('REV')}</span>"
        if count > 0:
            line += f"<span style='color:{time_c}'>{lang.dec(spd)} {tx('S/C')}</span>"
            line += f"<span style='color:{ret_c}'>{lang.dec(ret_pct)}% {tx('RET')}</span>"
        if f_val > 0:
            line += f"<span style='color:{fut_c}'>{f_val} {tx('DUE|graph') if fc_due else tx('FUT')}</span>"
        for ex in exam_list:
            line += f"<span style='color:{ex.get('color', '#e74c3c')}'>{icon('flag')} {ex.get('label', 'Exam').upper()}</span>"
        return [tip, line]

    # Colors only for the views in the toggle bar (the others can't be picked on this page)
    on_views = set(views) | {curr_mode}
    empty_alpha = 0.2 if enable_glass else 0.4
    empty_bg = _rgba_css(cfg['empty_color'], f"{empty_alpha:.2f}")
    today_c = cfg.get('today_color', '#2ecc71')

    def _cells_between(a, b):
        """The grid's cells for the days from a to b."""
        curr, cells_html = a, ""
        m1_until = None
        while curr <= b:
            d_s = curr.strftime("%Y-%m-%d")
            m1 = ""
            if sep_months:
                # a month starts: blanks finish this week's column and start the next one at
                # the 1st's weekday; that column (class m1) sits after the gap
                wd = (curr.weekday() - start_dt.weekday()) % 7
                if curr.day == 1:
                    if wd:
                        cells_html += '<div class="hm-pad"></div>' * (7 - wd) + '<div class="hm-pad m1"></div>' * wd
                    m1_until = curr + timedelta(days=6 - wd)
                if m1_until is not None and curr <= m1_until:
                    m1 = " m1"
            mile = mile_days.get(d_s)
            count = hist.get(d_s, 0)
            is_today = (d_s == today_str)
            is_fut = curr > _today_dt
            exam_list = exam_days.get(d_s, [])
            is_exam = len(exam_list) > 0

            bg_hex = cfg['empty_color']

            alpha = empty_alpha

            inner_content = ""

            t_val  = time_hist.get(d_s, 0)
            nc_val = new_cards_hist.get(d_s, 0)
            ret_data = retention.get(d_s, [0, 0])
            correct_count = ret_data[0]
            f_val = forecast.get(d_s, 0)

            is_future_exam = is_exam and (is_fut or is_today)

            if is_future_exam:
                # Use first exam's color for cell background
                ex_color = exam_list[0].get("color", "#e74c3c")
                bg_hex = ex_color
                alpha = 1.0
                inner_content = "<div style='display:flex;justify-content:center;align-items:center;height:100%;font-size:8px;color:#fff;font-weight:bold;'>!</div>"

            # Shaded by cards due in Volume; the other views keep the flat forecast color.
            fc_flat = (cfg['forecast_color'], 0.5) if is_fut and f_val > 0 else None
            fc_fill = forecast_fill(f_val) if fc_flat else None

            def mode_bg(mode):
                """This cell's background (CSS color) in one heatmap view"""
                m_hex, m_alpha = bg_hex, alpha
                if mode == 'journal':
                    if not is_fut:
                        jw = j_words(d_s)
                        if jw or j_auto(d_s):
                            jt = max(0.15, min(1.0, (jw / j_ref) ** 0.5)) if jw else 0.0
                            m_hex, m_alpha = themes.glow(j_color, jt, glow_night, glow_contrast), 1.0
                elif mode == 'focus':
                    if not is_future_exam and d_s in focus_days:
                        m_hex, m_alpha = _focus_color(focus_days[d_s][0], focus_range), 1.0
                    elif not is_future_exam and fc_flat:
                        m_hex, m_alpha = fc_flat
                elif not is_future_exam:
                    if count > 0 or (mode == 'time' and t_val > 0) or (mode == 'new_cards' and nc_val > 0):
                        if mode == 'retention':
                            rate = (correct_count / ret_data[1]) if ret_data[1] > 0 else 0
                            m_hex, m_alpha = get_retention_color(rate, cfg), 1.0
                        elif mode == 'score':
                            real_sec = (t_val / count) / 1000 if count > 0 else 0
                            m_hex, m_alpha = get_speed_color(real_sec, cfg), 1.0
                        elif mode == 'time':
                            # Solid-color gradient scaled by minutes studied
                            time_mins = t_val / 1000 / 60
                            m_hex, m_alpha = scaled_fill(time_cell_color, min(1.0, time_mins / max(max_time_mins, 1)), 'time', t_val)
                        elif mode == 'new_cards':
                            # Solid-color gradient scaled by new cards done
                            m_hex, m_alpha = scaled_fill(nc_cell_color, min(1.0, nc_val / max(max_nc, 1)), 'new_cards', nc_val)
                        else:
                            m_hex, m_alpha = scaled_fill(base_c, count / max_rev, 'volume', count)
                    elif fc_flat:
                        m_hex, m_alpha = fc_fill if mode == 'volume' else fc_flat
                if is_today and count == 0 and f_val == 0 and not is_exam and not (mode == 'journal' and m_hex != bg_hex):
                    return "transparent"
                return _rgba_css(m_hex, f"{m_alpha:.2f}")

            mode_bgs = [mode_bg(m) if m in on_views else "" for m in HEATMAP_MODES]
            uniq_bgs = {bg for bg in mode_bgs if bg}
            bgs_html = f' data-bgs="{";".join(mode_bgs)}"' if len(uniq_bgs) > 1 else ""
            rgba_bg = mode_bgs[HEATMAP_MODES.index(curr_mode)] if curr_mode in HEATMAP_MODES else mode_bgs[0]
            style_attr = f' style="background:{rgba_bg}"' if rgba_bg != empty_bg else ""

            today_id = ' id="hm-today"' if is_today else ''
            cells_html += f'<div{today_id} class="cell{m1}{" hm-mile" if mile and mark_miles and not is_fut else ""}"{style_attr} data-day="{d_s}"{bgs_html}>{inner_content}</div>'
            curr += timedelta(days=1)
        return cells_html

    cells_html = _cells_between(start_dt, end_dt)
    tips_token = _tips_register(_hover_text)
    older_token = _older_register(start_dt, end_dt, hist, _cells_between, _month_labels, cell_w)

    if total_mins >= 60:
        display_time = lang.dec(f"{total_mins/60:.1f}")
        time_unit = tx("h|hours")
    else:
        display_time = str(total_mins)
        time_unit = tx("m|minutes")

    workload = today_revs + cards_due
    ratio = today_revs / max(1, workload)
    
    if monochrome:
        c_today = "var(--txt)"
        c_time = "var(--txt)"
        c_qual = "var(--txt)"
        base_text_color = "var(--txt)"
    else:
        c_today = "#2ecc71" if ratio >= 0.8 else ("#f1c40f" if ratio >= 0.5 else "#e74c3c")
        c_time = get_speed_color(avg_time)
        c_qual = get_retention_color(today_rate / 100.0)
        base_text_color = base_c

    # Streak / percentage toggle
    streak_mode = cfg.get("streak_display", "streak")
    if streak_mode == "pct_week":
        streak_val = f"{pct_week}<span style=\"font-size:10px\">%</span>"
        streak_label = tx("7D ACT")
    elif streak_mode == "pct_month":
        streak_val = f"{pct_month}<span style=\"font-size:10px\">%</span>"
        streak_label = tx("30D ACT")
    else:
        streak_val = str(streak)
        streak_label = tx("STREAK")

    # Stats bar visibility
    stats_bar_display = "" if cfg.get("show_stats_bar", True) else "display:none"

    meta_json = json.dumps(meta_data).replace('</', '<\\/')

    labels = {"volume": tx("VOLUME"), **{m: lab for m, _k, lab in _VIEW_FLAGS}}
    view_btns_html = "".join(
        f'<div class="toggle-opt {"active" if m == curr_mode else ""}" data-mode="{m}" '
        f'onclick="hmSetMode(\'{m}\')">{labels[m]}</div>' for m in views)
    stats_link_html = ('<div class="stats-link" onclick="pycmd(\'heatmap:stats\')" title="' + _html.escape(tx("Your stats over weeks and months")) + tx('"'
                       ' onmouseenter="window.hmLogoTurn&&hmLogoTurn(this.querySelector(\'svg\'),') + _html.escape(brand.still_js(lowpower.motion(cfg))) + ')">'
                       + brand.svg(base_c, _bnight, 12, 'hm-stats-logo') + tx("STATS") + '</div>'
                       + '<script>' + brand.TURN_SCRIPT + '</script>'
                       if _webview_available() else "")
    graph_display_style = "display: block;" if show_graph else "display: none;"
    if is_extended_forecast:
        graph_x_labels = f'<div>{tx("30 DAYS AGO")}</div><div>{tx("TODAY")}</div><div>{tx("30 DAYS FROM NOW")}</div>'
    else:
        graph_x_labels = f'<div>{tx("30 DAYS AGO")}</div><div>{tx("TODAY")}</div>'

    _letters = tx("M T W T F S S|the heatmap's rows").split()
    mono_js = "true" if monochrome else "false"
    
    if enable_glass:
        base_glass = f"""
            background: linear-gradient(135deg, rgba(255,255,255,{opacity}) 0%, rgba(255,255,255,{max(0, opacity-0.2)}) 100%);
            {lowpower.blur_css(lowpower.glass_blur(cfg))}
            border: 1px solid rgba(255,255,255,0.18);
            box-shadow: 0 8px 32px 0 rgba(0,0,0,0.1), inset 0 0 0 1px rgba(255,255,255,0.05);
        """
        night_glass = f"""
            background: linear-gradient(135deg, rgba(30,30,30,{opacity}) 0%, rgba(10,10,10,{max(0, opacity-0.2)}) 100%);
            border: 1px solid rgba(255,255,255,0.08);
            box-shadow: 0 8px 32px 0 rgba(0,0,0,0.4), inset 0 0 0 1px rgba(255,255,255,0.02);
        """
    else:
        base_glass = f"""
            background: rgba(255,255,255,{opacity});
            border: 1px solid var(--border); box-shadow: 0 2px 5px rgba(0,0,0,0.05);
        """
        night_glass = f"""
            background: rgba(30,30,30,{opacity});
            border: 1px solid var(--border); box-shadow: 0 2px 5px rgba(0,0,0,0.2);
        """

    if not is_overview:
        # for the deck list's notices (render() builds them)
        global _home_facts
        tomorrow_s = (datetime.datetime.strptime(today_str, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        _home_facts = {"exam": exam_inner, "tomorrow": forecast.get(tomorrow_s, 0), "streak": streak,
                       "today_revs": today_revs, "cards_due": cards_due, "deck_ids": deck_ids,
                       "missing": eng.missing, "today_str": today_str, "hist": hist, "retention": retention,
                       "total_mins": total_mins, "today_rate": today_rate}

    try:
        hud_width = max(540, min(900, int(cfg.get("heatmap_width", 540))))
    except (TypeError, ValueError):
        hud_width = 540
    deck_css = ""
    if modern_theme and not is_overview:
        if enable_glass_bg:
            cont_bg_light = base_glass
            cont_bg_dark = night_glass
        else:
            cont_bg_light = "background: transparent; border: none; box-shadow: none;"
            cont_bg_dark = "background: transparent; border: none; box-shadow: none;"

        deck_css = f"""
        .glass-deck-container {{
            {cont_bg_light}
            border-radius: 16px !important;
            margin: 30px auto !important;
            padding: 15px !important;
            width: {deck_width}px !important; min-width: fit-content !important;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
        }}
        .night_mode .glass-deck-container {{
            {cont_bg_dark}
        }}
        .glass-deck-container table {{
            background: transparent !important;
            border: none !important;
            /* Anki's default "fancy" deck list styles the <table> itself with a
               border, rounded corners, a translucent fill AND a drop shadow. We
               already null the border/fill, but the leftover border-radius + shadow
               rendered as a second rounded outline peeking out from under our glass
               panel. Clear them so the glass container is the only frame. */
            border-radius: 0 !important;
            box-shadow: none !important;
            border-collapse: separate !important;
            border-spacing: 0 1px !important;
            width: 100% !important;
            table-layout: auto !important;
        }}
        .glass-deck-container tr {{
            background: transparent !important;
        }}
        .glass-deck-container th {{
            padding: 0px 5px 8px 5px !important;
            border: none !important;
            border-bottom: 1px solid rgba(140, 140, 140, 0.15) !important;
            font-weight: 700 !important;
            font-size: 10px !important;
            text-transform: uppercase;
            letter-spacing: 1px;
            opacity: 0.5;
            vertical-align: bottom !important;
        }}
        .glass-deck-container td {{
            padding: 5px 5px !important;
            border: none !important;
            vertical-align: middle !important;
        }}
        .glass-deck-container th:first-child,
        .glass-deck-container td:first-child {{
            text-align: left !important;
            width: auto !important;
            padding-left: 10px !important;
        }}
        .glass-deck-container th:nth-child(2), .glass-deck-container td:nth-child(2),
        .glass-deck-container th:nth-child(3), .glass-deck-container td:nth-child(3),
        .glass-deck-container th:nth-child(4), .glass-deck-container td:nth-child(4) {{
            text-align: center !important;
            width: 60px !important;
        }}
        .glass-deck-container th:nth-child(5),
        .glass-deck-container td:nth-child(5) {{
            text-align: center !important;
            width: 45px !important;
        }}
        /* Anki's deck-options gear lives in a trailing column. Keep it in normal
           flow with a slim reserved width. An earlier version collapsed this column
           to zero width and floated the gear absolutely at the right edge; because
           the RATIO ring is inserted just before it, the gear then rendered on top
           of the ring on the current/hovered row. Reserving real width makes an
           overlap structurally impossible, while staying narrower than Anki's
           default so the row still reaches close to the frame edge. */
        .glass-deck-container th:last-child,
        .glass-deck-container td:last-child {{
            width: 28px !important;
            padding: 0 2px !important;
            text-align: center !important;
        }}
        .stat-badge {{
            display: inline-block;
            padding: 3px 0px;
            width: 42px;
            border-radius: 12px;
            font-size: 12px;
            font-weight: 600;
            text-align: center;
            transition: all 0.2s ease;
        }}
        /* "N later" pill from the Later-button addon: its inline styles leave it
           sitting low next to the deck name. Middle-align the name, the +/- and
           the pill together so they center on each other at any font size. */
        .glass-deck-container td.decktd > a {{
            vertical-align: middle !important;
        }}
        /* Rows: a soft highlight under the mouse, and a small chevron after the name. */
        .glass-deck-container tr.deck > td {{ transition: background-color .15s ease; }}
        .glass-deck-container tr.deck:hover > td {{ background: rgba(0, 0, 0, 0.05) !important; }}
        .night_mode .glass-deck-container tr.deck:hover > td, .nightMode .glass-deck-container tr.deck:hover > td,
        .night-mode .glass-deck-container tr.deck:hover > td {{ background: rgba(255, 255, 255, 0.08) !important; }}
        .glass-deck-container tr.deck:hover > td:first-child {{ border-radius: 8px 0 0 8px; }}
        .glass-deck-container tr.deck:hover > td:last-child {{ border-radius: 0 8px 8px 0; }}
        .glass-deck-container a.deck::after {{
            content: ''; display: inline-block; width: .7em; height: .7em; margin-left: 5px; vertical-align: -0.02em;
            background: currentColor; -webkit-mask: {CHEVRON_MASK} center / contain no-repeat; mask: {CHEVRON_MASK} center / contain no-repeat;
            opacity: 0; transform: translateX(-3px); transition: opacity .15s ease, transform .15s ease;
        }}
        .glass-deck-container tr.deck:hover a.deck::after {{ opacity: .45; transform: none; }}
        .glass-deck-container .later-pill {{
            display: inline-block !important;
            line-height: 16px !important;
            padding: 1px 8px !important;
            vertical-align: middle !important;
        }}
        .badge-dim {{ color: currentColor; opacity: 0.15; font-weight: 400; }}
        .badge-new {{ color: {pill_new}; background: {pill_new}38; border: 1px solid {pill_new}80; }}
        .badge-lrn {{ color: {pill_learn}; background: {pill_learn}38; border: 1px solid {pill_learn}80; }}
        .badge-due {{ color: {pill_due}; background: {pill_due}38; border: 1px solid {pill_due}80; }}
        {PLAIN_COUNTS_CSS if not cfg.get("deck_count_pills", True) else ""}
        .activity-ring-svg {{
            width: 24px;
            height: 24px;
            transform: rotate(-90deg);
            display: block; 
            margin: 0 auto;
        }}
        .ring-bg {{ fill: none; stroke: currentColor; opacity: 0.1; }}
        .ring-seg {{ fill: none; stroke-linecap: round; transition: stroke-dasharray 0.5s ease; }}
        .ring-checkmark {{ fill: none; stroke: #2ecc71; stroke-width: 2.5; stroke-linecap: round; stroke-linejoin: round; }}
        .glass-deck-container a {{
            font-family: system-ui, -apple-system, sans-serif !important;
            color: var(--link) !important;
            text-decoration: none !important;
            font-weight: 500 !important; 
            font-size: 14px !important;
            letter-spacing: -0.2px !important;
        }}
        /* Anki marks filtered decks with a.deck.filtered and tints them, but the
           rule above (more specific, also !important) painted every deck name the
           same. Give filtered decks their own color back. */
        .glass-deck-container a.deck.filtered {{
            color: {filtered_color} !important;
        }}
        body .deck-browser tr:hover td {{
            background-color: rgba(255, 255, 255, 0.3) !important;
        }}
        .night_mode body .deck-browser tr:hover td {{
            background-color: rgba(255, 255, 255, 0.05) !important;
        }}

        """

    # Overview glass CSS - only emitted on overview
    overview_css = f"""
        /* Overview screen glass container */
        .overview-glass-container {{
            {base_glass}
            border-radius: 16px !important;
            margin: 20px auto !important;
            padding: 20px 30px !important;
            width: fit-content !important;
            min-width: 300px !important;
        }}
        .night_mode .overview-glass-container {{
            {night_glass}
        }}
        .overview-glass-container table {{
            background: transparent !important;
            border: none !important;
            border-collapse: collapse !important;
        }}
        .overview-glass-container td {{
            padding: 8px 15px !important;
            border: none !important;
            font-size: 16px !important;
        }}
        .overview-glass-container td:first-child {{
            font-weight: 500 !important;
            opacity: 0.8;
        }}
        .overview-glass-container td:last-child {{
            font-weight: 700 !important;
            font-size: 20px !important;
        }}
        .overview-glass-container button, .overview-glass-container .btn {{
            margin-top: 15px !important;
        }}
    """ if is_overview else ""

    if monochrome or not enable_shadows:
        shadow_style = "none"
        night_shadow_style = "none"
    else:
        shadow_style = "0 4px 10px rgba(0,0,0,0.1)"
        night_shadow_style = "0 2px 5px rgba(0,0,0,0.5)"

    _gm = None
    if exam_marks:
        from . import graph_marks as _gm

    style = f"""
    <style>
        :root {{ --bg-empty: {cfg["empty_color"]}; --txt: #24292e; --sub: #95a5a6; --border: #dfe6e9; }}
        .night_mode {{ --bg-empty: {cfg["empty_color_night"]}; --txt: #ecf0f1; --sub: #7f8c8d; --border: #34495e; }}
        
        #heatmap-root {{ --hz-phone: {max(1, min(1.4, 14 / max(1, cfg['cell_size']))):.3f}; }}     /* phone width in Aether: bigger squares */
        #heatmap-root {{ width: 100%; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; cursor: default; }}
        #heatmap-root, .leaderboard-wrapper, .ankileaderboard {{ display: block !important; }}
        
        .hud {{
            padding: 15px;
            width: {hud_width}px !important; min-width: {hud_width}px !important; max-width: {hud_width}px !important;
            margin: 10px auto;
            border-radius: 16px;
            {base_glass}
        }}
        
        /* Shown while the full history / forecast is computed in the background */
        .hm-loading .graph-container, .hm-loading .spark-wrapper, .hm-loading .mid {{ opacity: 0.35; transition: opacity 0.3s; }}
        .night_mode .hud {{
            {night_glass}
        }}
        
        {deck_css}
        {overview_css}

        .top {{ display: flex; justify-content: flex-end; margin-bottom: 5px; }}
        .sets {{ cursor: pointer; color: var(--sub); font-size: 14px; opacity: 0.5; transition: 0.2s; display: flex; }}
        .sets:hover {{ opacity: 1; transform: rotate(90deg); }}
        
        .mid {{ display: flex; align-items: center; margin-bottom: 25px; height: 50px; }}
        .stat-group {{ display: flex; flex-direction: column; align-items: center; min-width: 35px; }}
        
        .stat-val {{ 
            font-size: 22px; 
            font-weight: 400; 
            color: var(--txt); 
            line-height: 1.1; 
            letter-spacing: -0.5px;
            text-shadow: {shadow_style};
        }}
        
        .night_mode .stat-val {{ text-shadow: {night_shadow_style}; }}
        
        .stat-lbl {{ font-size: 8px; font-weight: 700; color: var(--sub); margin-top: 2px; letter-spacing: 0.5px; text-shadow: none; opacity: 0.8; }}
        .divider {{ width: 1px; height: 25px; background: var(--border); margin: 0 10px; opacity: 0.5; }}
        .spacer {{ flex-grow: 1; }}

        .toggle-wrapper {{ display: flex; align-items: center; margin-bottom: 2px; width: 100%; }}
        .mode-toggle {{ display: flex; background: rgba(0,0,0,0.1); border-radius: 12px; padding: 2px; height: 18px; flex-shrink: 0; border: 1px solid rgba(255,255,255,0.1); }}
        .toggle-opt {{ font-size: 9px; padding: 0 12px; border-radius: 10px; cursor: pointer; line-height: 18px; color: var(--sub); font-weight: 700; }}
        .toggle-opt:hover {{ color: var(--txt); }}
        .toggle-opt.active {{ background: {cfg['base_color']}; color: {themes.readable_text(cfg['base_color'])}; box-shadow: 0 1px 4px rgba(0,0,0,0.2); }}
        .h-divider {{ border-bottom: 1px solid var(--border); flex-grow: 1; margin-left: 15px; height: 0px; opacity: 0.5; }}
        .stats-link {{ display: inline-flex; align-items: center; gap: 4px; font-size: 9px; font-weight: 700; color: var(--sub); cursor: pointer; margin-left: 10px; padding: 0 4px; line-height: 18px; letter-spacing: 0.3px; }}
        .stats-link .hm-icon {{ width: 11px; height: 11px; vertical-align: 0; }}
        .stats-link:hover {{ color: var(--txt); }}
        .stats-link .hm-stats-logo {{ opacity: .75; transition: opacity .2s; }}
        .stats-link:hover .hm-stats-logo {{ opacity: 1; }}
        
        .graph-container {{ margin-bottom: 15px; display: flex; gap: 5px; position: relative; }}
        .hm-loadmark {{ margin-right: auto; display: flex; align-items: center; gap: 6px; font-size: 10px; font-weight: 700; letter-spacing: .3px; color: var(--sub); opacity: 0; transition: opacity .3s; }}
        .hm-loadmark.on {{ opacity: .9; }}
        .hm-empty {{ position: absolute; inset: 0; z-index: 2; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 7px; pointer-events: none; }}
        .hm-empty > div {{ font-size: 12px; font-weight: 600; color: var(--sub); background: rgba(127,127,127,.14); -webkit-backdrop-filter: blur(6px); backdrop-filter: blur(6px); padding: 3px 10px; border-radius: 8px; }}
        .day-labels {{ display: grid; grid-template-rows: repeat(7, {_hz(cfg['cell_size'])}); gap: {_hz(cfg['cell_gap'])}; padding-top: 21px; }}
        .day-labels div {{ font-size: 9px; line-height: {_hz(cfg['cell_size'])}; color: var(--sub); width: 12px; text-align: center; font-weight: 600; text-shadow: none; }}
        
        .scroll-wrapper {{ overflow: hidden; flex-grow: 1; position: relative; }}
        .scroll {{ overflow-x: auto; padding: 4px; }}
        .scroll::-webkit-scrollbar {{ height: 0px; }}
        .grid {{ display: grid; grid-auto-flow: column; }}
        
        .cell {{ width: {_hz(cfg['cell_size'])}; height: {_hz(cfg['cell_size'])}; border-radius: {_cell_radius_css(cfg)}; box-sizing: border-box; background: {empty_bg}; border: 1px solid transparent; outline-offset: -1px; }}
        #hm-today {{ outline: 2px solid {today_c}; }}
        .hm-pad {{ width: {_hz(cfg['cell_size'])}; height: {_hz(cfg['cell_size'])}; }}
        .grid .m1 {{ margin-left: {_hz(_month_gap(cfg))}; }}
        #heatmap-root.hm-fade .cell {{ transition: background-color .2s ease; }}
        .cell:hover {{ transform: scale(1.2); transition: 0.1s; z-index: 10; }}
        .cell.hm-mile {{ border-color: {mile_gold} !important; box-shadow: 0 0 3px 1px {mile_light}; position: relative; z-index: 1; }}
        
        #heatmap-tooltip {{
            position: fixed; 
            top: 0; left: 0;
            background: rgba(0,0,0,0.92);
            color: #fff;
            padding: 9px 11px;
            border-radius: 10px;
            font-size: 11px;
            font-weight: 500;
            line-height: 1.45;
            min-width: 170px;
            width: max-content;
            max-width: 280px;
            word-wrap: break-word;
            z-index: 9999;
            pointer-events: none;
            display: none;
            text-align: left;
            font-variant-numeric: tabular-nums;
            box-shadow: 0 4px 10px rgba(0,0,0,0.3);
            border: 1px solid rgba(255,255,255,0.1);
            text-shadow: none;
        }}
        #heatmap-tooltip .tt-h, #heatmap-tooltip .tt-r {{ display: flex; justify-content: space-between; gap: 14px; }}
        #heatmap-tooltip .tt-h b {{ font-weight: 700; }}
        #heatmap-tooltip .tt-h span, #heatmap-tooltip .tt-m {{ color: rgba(255,255,255,0.6); }}
        #heatmap-tooltip .tt-r {{ margin-top: 5px; }}
        #heatmap-tooltip .tt-r {{ align-items: center; white-space: nowrap; }}
        #heatmap-tooltip .tt-chip {{ display: inline-flex; align-items: center; gap: 3px; padding: 0 6px; border-radius: 6px; font-size: 0.92em; line-height: 1.6; color: rgba(255,255,255,0.92); white-space: nowrap; }}
        #heatmap-tooltip .tt-chip.tt-low {{ color: rgba(255,255,255,0.7); }}
        #heatmap-tooltip .tt-split {{ display: flex; gap: 2px; height: 5px; margin: 6px 0 4px; border-radius: 3px; overflow: hidden; }}
        #heatmap-tooltip .tt-split i {{ display: block; min-width: 3px; }}
        #heatmap-tooltip .tt-key {{ display: flex; gap: 0 8px; font-size: 0.88em; white-space: nowrap; color: rgba(255,255,255,0.6); margin-bottom: 4px; }}
        #heatmap-tooltip .tt-key span {{ display: inline-flex; align-items: center; gap: 4px; }}
        #heatmap-tooltip .tt-key i {{ width: 7px; height: 7px; border-radius: 2px; }}
        #heatmap-tooltip .tt-g {{ display: grid; grid-template-columns: 1fr auto; gap: 1px 14px; color: rgba(255,255,255,0.6); }}
        #heatmap-tooltip .tt-g span:nth-child(even) {{ text-align: right; }}
        #heatmap-tooltip .tt-note {{ margin-top: 7px; padding-top: 6px; border-top: 1px solid rgba(255,255,255,0.12); white-space: pre-wrap; }}
        #heatmap-tooltip .tt-done {{ margin-top: 6px; padding-top: 5px; border-top: 1px solid rgba(255,255,255,0.12); line-height: 1.5; }}
        #heatmap-tooltip .tt-ex {{ margin-top: 5px; display: flex; align-items: center; gap: 6px; font-weight: 700; }}

        .spark-wrapper {{ width: 100%; }}
        .spark-header {{ display: flex; justify-content: center; column-gap: 12px; white-space: nowrap; height: 14px; font-size: 9px; font-weight: 700; color: var(--sub); letter-spacing: 0.5px; margin-bottom: 2px; text-shadow: {shadow_style}; }}
        .night_mode .spark-header {{ text-shadow: {night_shadow_style}; }}
        
        .svg-container {{ position: relative; width: 100%; height: 60px; }}
        /* where pointing at the graph works: the lines, and the exam names and dates around them */
        #heatmap-touch {{ position: absolute; z-index: 1; left: 0; right: 0; top: -8px; bottom: -22px; cursor: crosshair; touch-action: pan-y; }}
        .gx-on #heatmap-touch {{ top: -32px; }}
        .graph-labels {{ display: flex; justify-content: space-between; font-size: 8px; color: var(--sub); font-weight: 700; margin-top: 4px; padding: 0 2px; opacity: 0.6; text-shadow: none; }}
        #heatmap-legend.gx-under {{ margin: 10px 0 0; }}
        {_gm.CSS if _gm else ''}
        {_narrow_css(hud_width)}
    </style>
    """
    
    deck_enhance_js = "" if is_overview else f"""
                    function applyDeckGlass() {{
                        if (!modernTheme) return;
                        const tables = document.getElementsByTagName('table');
                        if (tables.length === 0) return;
                        const table = tables[0];
                        if (table.parentElement.classList.contains('glass-deck-container')) {{ enhanceDeckRows(table); return; }}
                        const wrapper = document.createElement('div');
                        wrapper.className = 'glass-deck-container';
                        table.parentNode.insertBefore(wrapper, table);
                        wrapper.appendChild(table);
                        enhanceDeckRows(table);
                    }}
                    
                    function enhanceDeckRows(table) {{
                        const rows = table.getElementsByTagName('tr');
                        if (showRatio) {{
                            const headerRow = rows[0];
                            if (headerRow) {{
                                if (!headerRow.querySelector('.heatmap-ratio-header')) {{
                                    const th = document.createElement('th');
                                    th.innerText = '{tx("Ratio").upper()}';
                                    th.className = 'heatmap-ratio-header';
                                    headerRow.insertBefore(th, headerRow.lastElementChild);
                                }}
                            }}
                        }}
                        // Anki's own counts for each deck, passed from Python (render()).
                        // Preferred over reading the cell text, which comes out empty
                        // if anything has cleared or not yet filled the cell.
                        const knownCounts = window.hmDeckCounts || {{}};
                        // The counts at the last deck list: ones that went down tick down to
                        // their new value (back from reviewing). Off with reduced motion.
                        const prevCounts = window.hmPrevCounts || {{}};
                        const still = window.hmStill ? window.hmStill() : false;
                        const drain = (span, from, to, type) => {{
                            span.className = 'stat-badge ' + type;
                            span.innerText = from;
                            let t0 = null;
                            const step = (now) => {{
                                if (t0 === null) t0 = now;
                                const p = Math.max(0, Math.min(1, (now - t0) / 700));
                                span.innerText = Math.round(from + (to - from) * (1 - Math.pow(1 - p, 3)));
                                if (p < 1) requestAnimationFrame(step);
                                else span.className = 'stat-badge ' + (to > 0 ? type : 'badge-dim');
                            }};
                            // once the page is on screen (moments.py), after a short beat on the old number
                            (window.hmWhenShown || ((f) => f()))(() => setTimeout(() => requestAnimationFrame(step), 300));
                        }};
                        const fillRowList = (rowList, animate) => {{
                        for (let i = 0; i < rowList.length; i++) {{
                            const row = rowList[i];
                            const cells = row.getElementsByTagName('td');
                            if (cells.length < 5) continue;
                            const nameLink = row.querySelector('a.deck');   // narrow screens cut long names short
                            if (nameLink && !nameLink.title) nameLink.title = nameLink.textContent.trim();

                            const did = row.id.replace('deck-', '');
                            const known = knownCounts[did];
                            const before = animate ? prevCounts[did] : null;

                            const wrap = (cell, type, knownVal, fromVal) => {{
                                if (cell.querySelector('.stat-badge')) return;
                                let val = knownVal;
                                if (typeof val !== 'number') {{
                                    const raw = cell.textContent.replace(/[^0-9]/g, '');
                                    val = parseInt(raw, 10) || 0;
                                }}
                                const span = document.createElement('span');
                                span.innerText = val;
                                span.className = 'stat-badge ' + (val > 0 ? type : 'badge-dim');
                                cell.innerHTML = '';
                                cell.appendChild(span);
                                if (!still && typeof fromVal === 'number' && fromVal > val) drain(span, fromVal, val, type);
                            }};

                            wrap(cells[1], 'badge-new', known && known[0], before && before[0]);
                            wrap(cells[2], 'badge-lrn', known && known[1], before && before[1]);
                            wrap(cells[3], 'badge-due', known && known[2], before && before[2]);

                            if (!showRatio) continue;

                            // No cards due or done: still gets its (empty) cell, or the gear would sit in the ring's column
                            const stats = fullDeckStats[did] || {{}};

                            const done = stats.done || 0;
                            // Nothing left today by Anki's own counts (its limits included):
                            // a full ring if cards were done, no ring if none were.
                            const clear = !!known && !(known[0] + known[1] + known[2]);
                            const n = clear ? 0 : stats.n || 0;
                            const l = clear ? 0 : stats.l || 0;
                            const d = clear ? 0 : stats.d || 0;
                            const total = n + l + d + done;
                            
                            let ringTd = row.querySelector('.heatmap-ring-cell');
                            if (!ringTd) {{
                                ringTd = document.createElement('td');
                                ringTd.className = 'heatmap-ring-cell';
                                row.insertBefore(ringTd, row.lastElementChild);
                            }}
                            
                            const RING = 'd="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831" stroke-width="4"';
                            const ringSvg = (n, l, d, done) => {{
                                if (total <= 0) return '<svg class="activity-ring-svg" viewBox="0 0 36 36"></svg>';    // keeps the row's height
                                const n_pct = (n / total) * 100;
                                const l_pct = (l / total) * 100;
                                const d_pct = (d / total) * 100;
                                const done_pct = (done / total) * 100;

                                const off_n = done_pct;
                                const off_l = done_pct + n_pct;
                                const off_d = done_pct + n_pct + l_pct;

                                let paths = `<path class="ring-bg" ${{RING}} />`;
                                if (done > 0) paths += `<path class="ring-seg" stroke="#2ecc71" stroke-dasharray="${{done_pct}}, 100" ${{RING}} />`;
                                if (n > 0) paths += `<path class="ring-seg" stroke="{pill_new}" stroke-dasharray="${{n_pct}}, 100" stroke-dashoffset="-${{off_n}}" ${{RING}} />`;
                                if (l > 0) paths += `<path class="ring-seg" stroke="{pill_learn}" stroke-dasharray="${{l_pct}}, 100" stroke-dashoffset="-${{off_l}}" ${{RING}} />`;
                                if (d > 0) paths += `<path class="ring-seg" stroke="{pill_due}" stroke-dasharray="${{d_pct}}, 100" stroke-dashoffset="-${{off_d}}" ${{RING}} />`;

                                // Add checkmark when all reviews are complete
                                if (done >= total - 1e-6) {{
                                    paths += `<path class="ring-checkmark" d="M12 18.5 l 4 4 l 8.5 -8.5" transform="rotate(90 18 18)" />`;
                                }}
                                return `<svg class="activity-ring-svg" viewBox="0 0 36 36">${{paths}}</svg>`;
                            }};
                            if (ringTd.dataset.hmRing !== '1') ringTd.innerHTML = ringSvg(n, l, d, done);

                            // Back from studying this deck: the ring fills from where it was at
                            // the last deck list (its counts then) to where it is now.
                            if (!still && total > 0 && before && known) {{
                                const from = [n + before[0] - known[0], l + before[1] - known[1], d + before[2] - known[2]]
                                    .map((v) => Math.max(0, v));
                                const doneFrom = Math.max(0, total - from[0] - from[1] - from[2]);
                                if (doneFrom < done) {{
                                    ringTd.innerHTML = ringSvg(from[0], from[1], from[2], doneFrom);
                                    let t0 = null;
                                    const grow = (now) => {{
                                        if (t0 === null) t0 = now;
                                        const p = Math.max(0, Math.min(1, (now - t0) / 650));
                                        const e = 1 - Math.pow(1 - p, 3), at = (a, b) => a + (b - a) * e;
                                        ringTd.innerHTML = ringSvg(at(from[0], n), at(from[1], l), at(from[2], d), at(doneFrom, done));
                                        if (p < 1) requestAnimationFrame(grow);
                                    }};
                                    (window.hmWhenShown || ((f) => f()))(() => requestAnimationFrame(grow));
                                }}
                            }}
                        }}
                        }};
                        window.hmFillRows = (rowList) => fillRowList(rowList, false);
                        const alreadyEnhanced = table.dataset.hmEnhanced === '1';
                        table.dataset.hmEnhanced = '1';
                        fillRowList(Array.prototype.slice.call(rows, 1), !alreadyEnhanced);
                    }}
"""

    return f"""
    <div id="heatmap-root">
        <div id="heatmap-tooltip"></div>
        <script>
            // Switch heatmap views in place: each cell carries every view's color.
            window.hmDay = function (e, el) {{      // a day clicked: its page, or with Ctrl/Cmd its cards
                pycmd((e.ctrlKey || e.metaKey ? 'heatmap:browse:' : 'heatmap:note:') + el.getAttribute('data-day'));
            }};
            window.hmSetMode = function(mode) {{
                const modes = {json.dumps(list(HEATMAP_MODES))};
                const i = modes.indexOf(mode);
                if (i < 0) return;
                // The colors fade across (0.2 s) rather than snap, unless motion is off
                const anim = {json.dumps(lowpower.motion(cfg))};
                const still = window.hmStill ? window.hmStill() : (anim === 'off' ||
                    (anim === 'system' && !!window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches));
                const root = document.getElementById('heatmap-root');
                if (root && !still) {{
                    root.classList.add('hm-fade');
                    clearTimeout(window.hmFadeT);
                    window.hmFadeT = setTimeout(function () {{ root.classList.remove('hm-fade'); }}, 260);
                }}
                window.hmModeIdx = i;
                document.querySelectorAll('#heatmap-root .cell[data-bgs]').forEach(function(cell) {{
                    const bg = cell.getAttribute('data-bgs').split(';')[i];
                    if (bg) cell.style.background = bg;
                }});
                document.querySelectorAll('#heatmap-root .toggle-opt[data-mode]').forEach(function(btn) {{
                    btn.classList.toggle('active', btn.getAttribute('data-mode') === mode);
                }});
                pycmd('heatmap:savemode:' + mode);
            }};
        </script>
        {style}
        <div class="{hud_class}">
            <div class="top">
                {loadmark_html}
                <div class="sets" onclick="pycmd('heatmap:settings')" title="{tx("Settings")}">{icon('settings', '14px', 1.8)}</div>
            </div>
            <div class="mid" style="{stats_bar_display}">
                <div class="stat-group"><div class="stat-val" style="color:{base_text_color}">{cards_due}</div><div class="stat-lbl">{tx("DUE|stats bar")}</div></div>
                <div class="divider"></div>
                <div class="stat-group sg-main"><div class="stat-val" style="color:{c_today}">{today_revs}</div><div class="stat-lbl">{tx("DONE|stats bar")}</div></div>
                <div class="divider"></div>
                <div class="stat-group"><div class="stat-val" style="color:{c_time}">{lang.dec(avg_time)}<span style="font-size:10px">{tx("s|seconds")}</span></div><div class="stat-lbl">{tx("SPEED|stats bar")}</div></div>
                <div class="divider"></div>
                <div class="stat-group sg-main"><div class="stat-val">{display_time}<span style="font-size:10px">{time_unit}</span></div><div class="stat-lbl">{tx("TIME|stats bar")}</div></div>
                <div class="divider"></div>
                <div class="stat-group sg-main"><div class="stat-val" style="color:{c_qual}">{lang.dec(today_rate)}<span style="font-size:10px">%</span></div><div class="stat-lbl">{tx("RET|stats bar")}</div></div>
                <div class="spacer"></div>
                <div class="stat-group" title="{_avg_title(cfg, date.fromisoformat(today_str))}"><div class="stat-val">{daily_avg}</div><div class="stat-lbl">{tx("AVG|stats bar")}</div></div>
                <div class="divider"></div>
                <div class="stat-group sg-main"><div class="stat-val"{' id="hm-streak"' if streak_mode not in ("pct_week", "pct_month") else ""}>{streak_val}</div><div class="stat-lbl">{streak_label}</div></div>
            </div>

            <div class="toggle-wrapper">
                <div class="mode-toggle">
                    {view_btns_html}
                </div>
                <div class="h-divider"></div>
                {stats_link_html}
            </div>
            
            <div class="graph-container">
                {empty_html}
                <div class="day-labels">{''.join('<div>' + c + '</div>' for c in (_letters if _week_first(cfg) == 0 else _letters[-1:] + _letters[:-1]))}</div>
                <div class="scroll-wrapper">
                    <div class="scroll" id="heatmap-scroll">
                        <div id="hm-months" style="width: {_hz(total_width_px)}; position:relative; height:15px; margin-bottom:2px; font-size:9px; font-weight:700; color:#95a5a6; display:flex;">
                            {month_html}
                        </div>
                        <div class="grid" style="width: max-content; grid-template-rows:repeat(7,{_hz(cfg["cell_size"])}); gap:{_hz(cfg["cell_gap"])}">
                            {cells_html}
                        </div>
                    </div>
                </div>
            </div>

            <div class="spark-wrapper" style="{graph_display_style}">
                <div class="svg-container{' gx-on' if exam_marks else ''}" id="heatmap-graph-container">
                    <svg width="100%" height="100%" preserveAspectRatio="none" viewBox="0 0 530 66">
                        <defs>
                            <linearGradient id="grad" x1="0%" y1="0%" x2="0%" y2="100%">
                                <stop offset="0%" style="stop-color:{cfg['base_color']};stop-opacity:0.3" />
                                <stop offset="100%" style="stop-color:{cfg['base_color']};stop-opacity:0" />
                            </linearGradient>
                        </defs>
                        {svg_paths}
                    </svg>
                    {_gm.HTML if _gm else ''}
                    <div id="heatmap-touch"></div>
                </div>
                <div class="graph-labels">{graph_x_labels}</div>
                <div id="heatmap-legend" class="spark-header gx-under">{legend_html}</div>
            </div>
        </div>

        <script>{lang.js(_gm.JS) if _gm else ''}</script>
        <script>
            (function() {{
                window.initHeatmap = function() {{
                    const meta = {meta_json};
                    const fullDeckStats = {deck_stats_json}; 
                    
                    const touch = document.getElementById('heatmap-touch');
                    const legend = document.getElementById('heatmap-legend');
                    const scrollBox = document.getElementById('heatmap-scroll');
                    const tooltip = document.getElementById('heatmap-tooltip');
                    const baseColor = "{cfg['base_color']}";
                    const revColor = "{cfg.get('graph_reviews_color', '#3498db')}";
                    const timeColor = "{cfg.get('graph_time_color', '#e67e22')}";
                    const tsColor = "{cfg.get('graph_time_studied_color', '#3498db')}";
                    const retColor = "{cfg.get('graph_retention_color', '#f1c40f')}";
                    const futColor = "{cfg.get('graph_forecast_color', '#95a5a6') if fc_due else cfg.get('fsrs_prediction_color', '#9b59b6')}";
                    const futLabel = "{tx('DUE|graph') if fc_due else tx('FSRS')}";
                    const dec = v => String(v).replace('.', '{"," if lang.dec(0.5) == "0,5" else "."}');
                    const defaultHTML = legend ? legend.innerHTML : "";
                    const isMono = {mono_js};
                    const revRolling  = {'true' if cfg.get('reviews_rolling_avg',  False) else 'false'};
                    const revPeriod   = {cfg.get('reviews_rolling_avg_period',  7)};
                    const timeRolling = {'true' if cfg.get('time_rolling_avg',    False) else 'false'};
                    const timePeriod  = {cfg.get('time_rolling_avg_period',  7)};
                    const retRolling  = {'true' if cfg.get('ret_rolling_avg',     False) else 'false'};
                    const retPeriod   = {cfg.get('ret_rolling_avg_period',   7)};
                    const futRolling  = {'true' if cfg.get('forecast_rolling_avg',False) else 'false'};
                    const futPeriod   = {cfg.get('forecast_rolling_avg_period',  7)};
                    const tsRolling   = {'true' if cfg.get('time_studied_rolling_avg', False) else 'false'};
                    const tsPeriod    = {cfg.get('time_studied_rolling_avg_period', 7)};
                    const activeGraphs = {json.dumps(cfg.get('active_graphs_v14', ['reviews', 'time_card', 'retention', 'forecast']))};

                    const modernTheme = {str(modern_theme).lower()};
                    const showRatio = {str(show_ratio).lower()};

                    // A day's hover text comes from Python on the first hover near it, with the days around it
                    const tips = {{}};
                    let over = null, asked = {{}};
                    window.hmTips = function (tok, got) {{
                        if (tok !== '{tips_token}') return;
                        Object.assign(tips, got);
                        if (over && got[over.day]) showDay(over.at, over.day);
                    }};
                    function showDay(at, day) {{
                        over = {{ at: at, day: day }};
                        const t = tips[day];
                        if (!t) {{
                            if (!asked[day]) {{ asked[day] = 1; pycmd('heatmap:tips:{tips_token}:' + day); }}
                            return;
                        }}
                        showTooltip(at, t[0]);
                        if (t[1] && legend) legend.innerHTML = t[1];
                    }}
                    function showTooltip(evt, text) {{
                        if(!text || !tooltip) return;
                        tooltip.innerHTML = text;
                        tooltip.style.display = 'block';
                        
                        let x = evt.clientX - (tooltip.offsetWidth / 2);
                        x = Math.max(10, Math.min(x, document.documentElement.clientWidth - tooltip.offsetWidth - 10));
                        let y = evt.clientY - tooltip.offsetHeight - 15;
                        if (y < 5) y = evt.clientY + 18;
                        tooltip.style.left = x + 'px';
                        tooltip.style.top = y + 'px';
                    }}

                    if (scrollBox) {{
                        scrollBox.onclick = function(e) {{
                            const cell = e.target.closest('.cell');
                            if (cell) window.hmDay(e, cell);
                        }};
                        scrollBox.onmouseover = function(e) {{
                            const cell = e.target.closest('.cell');
                            if (cell) showDay({{ clientX: e.clientX, clientY: e.clientY }}, cell.getAttribute('data-day'));
                        }};
                        scrollBox.onmouseout = function() {{
                            over = null;
                            if(tooltip) tooltip.style.display = 'none';
                            if(legend) legend.innerHTML = defaultHTML;
                        }};
                    }}

                    const exams = window.hmExams ? hmExams(document.getElementById('heatmap-graph-container'), meta, 29) : null;
                    if (touch && legend) {{
                        touch.onmousemove = function(e) {{
                            const rect = touch.getBoundingClientRect();
                            const x = e.clientX - rect.left;
                            const exam = exams ? exams.at(x) : -1;
                            if (exams) exams.show(exam);
                            const idx = exam >= 0 ? exam : Math.floor((x / rect.width) * meta.length);
                            if (idx >= 0 && idx < meta.length) {{
                                const d = meta[idx];
                                
                                const c_rev = isMono ? "var(--txt)" : revColor;
                                const c_time = isMono ? "var(--txt)" : timeColor;
                                const c_ts   = isMono ? "var(--txt)" : tsColor;
                                const c_ret  = isMono ? "var(--txt)" : retColor;
                                const c_fut  = isMono ? "var(--txt)" : futColor;

                                let html = `<span>${{d.label}}</span>`;

                                // Review count — skip for pure-future days (rev=0, fut>0)
                                const showRev = activeGraphs.includes("reviews") && (d.rev > 0 || (revRolling && d.rev_avg > 0 && d.fut === 0));
                                if (showRev) {{
                                    const revVal    = (revRolling && d.rev_avg > 0) ? d.rev_avg : d.rev;
                                    const revSuffix = " {tx("REV")}";
                                    html += `<span style="color:${{c_rev}}">${{dec(revVal)}}${{revSuffix}}</span>`;
                                }}

                                // Time per card
                                const timeVal = (timeRolling && d.time_avg > 0) ? d.time_avg : d.time;
                                if (activeGraphs.includes("time_card") && timeVal > 0) {{
                                    const timeSuffix = " {tx("S/C")}";
                                    html += `<span style="color:${{c_time}}">${{dec(timeVal)}}${{timeSuffix}}</span>`;
                                }}

                                // Time studied
                                const tsRaw = (tsRolling && d.ts_avg > 0) ? d.ts_avg : (d.ts_mins || 0);
                                if (activeGraphs.includes("time_studied") && tsRaw > 0) {{
                                    let tsFmt;
                                    if (tsRaw >= 60) {{
                                        const tsH = Math.floor(tsRaw / 60);
                                        const tsM = Math.round(tsRaw % 60);
                                        tsFmt = tsH + ` {tx('h|hours')} ` + tsM + ` {tx('m|minutes')}`;
                                    }} else if (tsRaw >= 1) {{
                                        tsFmt = Math.round(tsRaw) + ` {tx('m|minutes')}`;
                                    }} else {{
                                        tsFmt = `< 1 {tx('m|minutes')}`;
                                    }}
                                    const tsSuffix = ``;
                                    html += `<span style="color:${{c_ts}}">${{tsFmt}}${{tsSuffix}}</span>`;
                                }}

                                // Retention
                                if (activeGraphs.includes("retention") && d.rev > 0) {{
                                    const retVal    = (retRolling && d.ret_avg > 0) ? d.ret_avg : d.ret;
                                    const retSuffix = "% {tx("RET")}";
                                    html += `<span style="color:${{c_ret}}">${{dec(retVal)}}${{retSuffix}}</span>`;
                                }}

                                // Forecast
                                if (activeGraphs.includes("forecast") && d.fut > 0) {{
                                    const futVal    = (futRolling && d.fut_avg > 0) ? d.fut_avg : d.fut;
                                    const futSuffix = ` ${{futLabel}}`;
                                    const futRange  = (!futRolling && d.fut_hi !== undefined) ? ` (${{d.fut_lo}}–${{d.fut_hi}})` : "";
                                    html += `<span style="color:${{c_fut}}">${{dec(futVal)}}${{futSuffix}}${{futRange}}</span>`;
                                }}
                                if (!exams && d.exams && d.exams.length > 0) {{
                                    for (const ex of d.exams) {{
                                        html += `<span style="color:${{ex.color}}">{icon('flag')} ${{ex.label.toUpperCase()}}</span>`;
                                    }}
                                }}

                                legend.innerHTML = html;
                            }}
                        }};
                        const clear = function() {{ legend.innerHTML = defaultHTML; if (exams) exams.show(-1); }};
                        touch.onmouseleave = clear;
                        // A finger sends no mouse moves: follow it along the graph (up and down still
                        // scrolls the page). The last day stays up until the next touch elsewhere.
                        touch.onpointerdown = touch.onpointermove = function(e) {{ if (e.pointerType !== 'mouse') touch.onmousemove(e); }};
                        document.addEventListener('pointerdown', function(e) {{
                            if (e.pointerType !== 'mouse' && !touch.contains(e.target)) clear();
                        }});
                    }}

                    {deck_enhance_js};

                    function cleanStats() {{
                        const ov = document.getElementById('overview');
                        if(!ov) return;
                        ov.childNodes.forEach(n => {{
                            if(n.textContent && (n.id === 'studiedToday' || n.textContent.includes('Studied') && n.textContent.includes('cards'))) {{
                                if(n.nodeType === 3) n.textContent = '';
                                else n.style.display = 'none';
                            }}
                        }});
                    }}
                    cleanStats();
                    const isOverview = {str(is_overview).lower()};
                    if (!isOverview) {{
                        applyDeckGlass();
                    }} else {{
                        // Apply glass styling to overview content
                        applyOverviewGlass();
                    }}
                    // Opens at the newest weeks. On a narrow screen (a phone) the weeks ahead can fill the
                    // whole box, so there today sits about two thirds across instead
                    setTimeout(() => {{
                        if (!scrollBox) return;
                        let left = scrollBox.scrollWidth;
                        const t = document.getElementById('hm-today'), w = scrollBox.clientWidth;
                        if (t && window.matchMedia && matchMedia('(max-width: 520px)').matches) {{
                            const x = t.getBoundingClientRect().left - scrollBox.getBoundingClientRect().left + scrollBox.scrollLeft;
                            if (scrollBox.scrollWidth - x > w * 0.4) left = x - w * 0.65;
                        }}
                        scrollBox.scrollLeft = left;
                    }}, 50);

                    // Older weeks load as you scroll back near the left edge (heatmap:older)
                    if (scrollBox && "{older_token}" && !scrollBox.hmOlderOn) {{
                        scrollBox.hmOlderOn = true;
                        const grid = scrollBox.querySelector('.grid');
                        const months = document.getElementById('hm-months');
                        let busy = false, finished = false, lastLeft = scrollBox.scrollLeft;
                        scrollBox.addEventListener('scroll', function () {{
                            // only on scrolling left (not the jump to the right end as it opens)
                            const left = scrollBox.scrollLeft, back = left < lastLeft;
                            lastLeft = left;
                            if (busy || finished || !back || left > 300) return;
                            busy = true;
                            pycmd('heatmap:older:{older_token}');
                        }}, {{passive: true}});
                        window.hmOlder = function (cells, labels, width, last) {{
                            const t = document.createElement('template');
                            t.innerHTML = cells;
                            if (window.hmModeIdx !== undefined) {{
                                t.content.querySelectorAll('.cell[data-bgs]').forEach(function (cell) {{
                                    const bg = cell.getAttribute('data-bgs').split(';')[window.hmModeIdx];
                                    if (bg) cell.style.background = bg;
                                }});
                            }}
                            const before = scrollBox.scrollWidth, left = scrollBox.scrollLeft;
                            grid.prepend(t.content);
                            if (months) {{ months.innerHTML = labels; months.style.width = 'calc(' + width + 'px * var(--hz, 1))'; }}
                            scrollBox.scrollLeft = lastLeft = left + (scrollBox.scrollWidth - before);
                            finished = !!last;
                            busy = false;
                        }};
                    }}

                    function applyOverviewGlass() {{
                        const tables = document.getElementsByTagName('table');
                        if (tables.length === 0) return;
                        const table = tables[0];
                        if (table.closest('.overview-glass-container')) return;

                        // Create glass wrapper for the overview table
                        const wrapper = document.createElement('div');
                        wrapper.className = 'overview-glass-container';
                        table.parentNode.insertBefore(wrapper, table);
                        wrapper.appendChild(table);
                    }}
                }};
                window.initHeatmap();
            }})();
        </script>
    </div>
    """

try:
    from aqt.operations import QueryOp
except ImportError:         # very old Anki: everything is computed on the spot
    QueryOp = None

# Background jobs by screen key -> refresh to run when done (None = just fill caches)
_WARMING = {}
# Screens whose next render should compute anything still missing on the spot,
# so a render after a background job can never start another one.
_FORCE_FULL_RENDER = set()
# Screens showing the dimmed heatmap while the background job runs (it redraws them after).
_PLACEHOLDER = set()


def _heatmap_html(screen_key, refresh, **kwargs):
    """Heatmap HTML built from cached data only. The slow parts (full review
    history, FSRS forecast) take seconds on a big collection, so when they're
    missing the heatmap shows dimmed, they're computed in the background, and
    refresh() redraws the screen. An expired forecast is shown as is and renewed
    in the background without a redraw."""
    full = QueryOp is None or screen_key in _FORCE_FULL_RENDER
    _FORCE_FULL_RENDER.discard(screen_key)
    status = {}
    html = get_html_body_content(cache_only=not full, status=status, **kwargs)
    _PLACEHOLDER.discard(screen_key)
    if status.get("missing") or status.get("stale"):
        started = _warm_in_background(screen_key, kwargs.get("deck_ids"), kwargs.get("retention_deck_ids"),
                                      refresh if status.get("missing") else None)
        if status.get("missing") and not started:
            # No background job possible: compute it here, the old way.
            html = get_html_body_content(**kwargs)
        elif status.get("missing"):
            _PLACEHOLDER.add(screen_key)
    return html


def _warm_in_background(screen_key, deck_ids, retention_deck_ids, refresh):
    """Start (or join) the background job for this screen; False if it can't run."""
    if screen_key in _WARMING:
        if refresh:
            _WARMING[screen_key] = refresh
        return True
    _WARMING[screen_key] = refresh
    eng = FastEngine()      # reads config here, on the main thread

    def done(_result=None):
        if eng.stale and time.time() < _STARTUP_HOLD_UNTIL:
            # the forecast was left as saved, to refresh once startup has settled
            QTimer.singleShot(int((_STARTUP_HOLD_UNTIL - time.time()) * 1000) + 500,
                              lambda: _warm_in_background(screen_key, deck_ids, retention_deck_ids, None))
        then = _WARMING.pop(screen_key, None)
        if then:
            _FORCE_FULL_RENDER.add(screen_key)
            if screen_key == "deckBrowser" and time_left.fitting():
                # Time Left is still learning your pace and redraws when it's done: one
                # redraw for both at startup instead of two
                time_left.after_fit(then)
                return
            then()

    def failed(err):
        _WARMING.pop(screen_key, None)
        print("Elemental: background update failed:", err)
        _end_loading(screen_key)

    # Two steps. First the slow part, the per-day totals of the whole review log, on the
    # job's own read-only connection (Anki's on Windows, a stretch at a time) and off
    # Anki's collection queue, so opening a deck or syncing doesn't wait behind it. Then
    # the rest (fingerprints, today's rows, the FSRS simulation) as a QueryOp on
    # Anki's queue, as before: quick now the totals are ready.
    path = mw.col.path

    def history():
        from . import estimator
        try:
            eng._hist_db = estimator.connect(path)
        except Exception:
            eng._hist_db = None
            return
        try:
            eng.prepare_history(deck_ids, retention_deck_ids)
        finally:
            try:
                eng._hist_db.close()
            except Exception:
                pass
            eng._hist_db = None

    def op(col):
        from . import estimator
        try:
            eng._hist_db = estimator.connect(col.path, fallback=False)
        except Exception:
            eng._hist_db = None
        try:
            return eng.get_data(deck_ids=deck_ids, retention_deck_ids=retention_deck_ids)
        finally:
            if eng._hist_db is not None:
                eng._hist_db.close()

    def rest(_fut=None):
        if mw.col is None or mw.col.path != path:
            _WARMING.pop(screen_key, None)
            return
        try:
            QueryOp(parent=mw, op=op, success=done).failure(failed).run_in_background()
        except Exception:
            # no background job possible: redraw, working it out there, the old way
            _log_exc()
            then = _WARMING.pop(screen_key, None)
            if then:
                _FORCE_FULL_RENDER.add(screen_key)
                then()

    try:
        time_left._background(history, rest)
    except Exception:
        _log_exc()
        _WARMING.pop(screen_key, None)
        return False
    return True


_END_LOADING_JS = """(function(){
  var m = document.getElementById('hm-loadmark'); if (m) m.remove();
  [].forEach.call(document.querySelectorAll('.hm-loading'), function (e) { e.classList.remove('hm-loading'); });
})();"""


def _end_loading(screen_key):
    """A background job failed, so no redraw is coming: take the screen out of its loading
    look. The next time it's drawn, the job is tried again."""
    _PLACEHOLDER.discard(screen_key)
    try:
        if screen_key == "deckBrowser" and mw.state == "deckBrowser":
            mw.deckBrowser.web.eval(_END_LOADING_JS)
        elif isinstance(screen_key, tuple) and screen_key[0] == "overview" and mw.state == "overview":
            mw.overview.web.eval(_END_LOADING_JS)
    except Exception:
        _log_exc()


def _main_heatmap_args(cfg):
    """deck_ids / retention_deck_ids for the deck-screen heatmap"""
    # Determine deck filter for main heatmap
    deck_ids = None
    if cfg.get('heatmap_deck_filter_enabled', False):
        filtered = cfg.get('heatmap_filtered_decks', [])
        if filtered:
            deck_ids = filtered

    # Determine the (separate) deck scope for the retention % only. Selected decks
    # are expanded to include their sub-decks so picking a parent covers its tree.
    retention_deck_ids = None
    if cfg.get('retention_deck_scope_enabled', False):
        scoped = cfg.get('retention_scope_decks', [])
        if scoped:
            expanded = set(scoped)
            try:
                all_decks = [
                    (d.id if hasattr(d, 'id') else d['id'], d.name if hasattr(d, 'name') else d['name'])
                    for d in mw.col.decks.all_names_and_ids()
                ]
                by_id = {d_id: d_name for d_id, d_name in all_decks}
                prefixes = tuple(by_id[d] + "::" for d in scoped if d in by_id)
                if prefixes:
                    for d_id, d_name in all_decks:
                        if d_name.startswith(prefixes):
                            expanded.add(d_id)
            except Exception:
                pass
            retention_deck_ids = sorted(expanded)
    return dict(deck_ids=deck_ids, retention_deck_ids=retention_deck_ids)


def _refresh_deck_browser():
    if mw.state == "deckBrowser":
        mw.deckBrowser.refresh()


def _request_deck_refresh():
    """Time Left's redraw of the deck list: while the heatmap's background job runs, it waits
    and redraws with it (one redraw for both at startup)."""
    if "deckBrowser" in _WARMING:
        _WARMING["deckBrowser"] = _refresh_deck_browser
        return
    _refresh_deck_browser()


time_left.deck_refresh = _request_deck_refresh


def _refresh_overview():
    if mw.state == "overview":
        if _on_congrats(mw.overview.web):
            _congrats_heatmap(mw.overview.web)     # redraw just the heatmap, not Anki's page
        else:
            mw.overview.refresh()


BACKLOG_MIN = 20        # overdue cards before they count as a backlog worth a notice


TODAY_SLOT = "TODAY"    # where today's finish time (Time Left's pill) goes among the reminders


def _deck_notices(cfg, today_pill=False):
    """The deck list's reminders, one pill's worth of HTML each, in the order they roll in:
    cards not synced yet, today's finish time (TODAY_SLOT, when Time Left shows it), the next
    exam, an overdue backlog, learning cards coming back, tomorrow's reviews in the evening,
    your streak late in the day before you've studied, and the week's numbers."""
    f = _home_facts
    if not f or f.get("missing"):
        return []
    out = [f["exam"]] if f.get("exam") else []
    roll = mw.col.conf.get('rollover', 4)
    now = datetime.datetime.now()
    evening = now.hour >= 18 or now.hour < roll
    if cfg.get("notice_backlog", True):
        try:
            dids = forecast_band.scope_dids(mw.col, f.get("deck_ids"))
            where = f"AND did IN ({','.join(map(str, dids))})" if dids else ""
            n = mw.col.db.scalar(f"SELECT count() FROM cards WHERE queue = 2 AND due < {mw.col.sched.today} {where}") or 0
            if n >= BACKLOG_MIN:
                out.append(f'<span class="hm-note-ic amber">{icon("layers")}</span>'
                           f'<span>{tx("{n} overdue", n=num(n))}</span><span class="hm-note-w">{txn(n, "card", "cards")}</span>')
        except Exception:
            _log_exc()
    unsynced = False
    done = f.get("cards_due") == 0 and f.get("today_revs", 0) > 0
    nothing_now = f.get("cards_due") == 0
    if cfg.get("notice_learning", True) and nothing_now:
        # learning steps still to come back today: Anki hides them until they're due
        try:
            dids = forecast_band.scope_dids(mw.col, f.get("deck_ids"))
            where = f"AND did IN ({','.join(map(str, dids))})" if dids else ""
            n, last = mw.col.db.first(f"SELECT count(), max(due) FROM cards WHERE queue = 1 AND due > {int(time.time())} "
                                      f"AND due < {mw.col.sched.day_cutoff} {where}") or (0, 0)
            if n:
                t = datetime.datetime.fromtimestamp(last)
                out.append(f'<span class="hm-note-ic blue">{icon("clock")}</span>'
                           f'<span>{txn(n, "{n} learning card", "{n} learning cards")}</span>'
                           f'<span class="hm-note-w">{tx("back by {time}", time=lang.clock(t))}</span>')
        except Exception:
            _log_exc()
    if cfg.get("notice_tomorrow", True) and (evening or done) and f.get("tomorrow", 0) > 0:
        out.append(f'<span class="hm-note-ic gray">{icon("sunrise")}</span>'
                   f'<span>{tx("Tomorrow")}</span><span class="hm-note-w">{tx("~{n} due", n=num(round(f["tomorrow"])))}</span>')
    if cfg.get("notice_streak", True) and evening and not f.get("today_revs") and f.get("streak", 0) >= 3:
        out.append(f'<span class="hm-note-ic flame">{icon("flame")}</span>'
                   f'<span>{tx("{n}-day streak", n=f["streak"])}</span><span class="hm-note-w">{tx("no reviews yet today")}</span>')
    if cfg.get("notice_milestone", True) and f.get("today_revs") and moments.milestone(f.get("streak", 0)):
        # inserted first, so it lands just after the sync note and the finish time
        out.insert(0, f'<span class="hm-note-ic gold">{icon("flame")}</span>'
                      f'<span>{moments.milestone_label(f["streak"])}</span>')
    if cfg.get("notice_sync", True):
        # cards changed here that haven't gone to AnkiWeb yet, and when you last synced:
        # the time if that was today, else the date (never shown if you don't sync)
        try:
            ls = mw.col.db.scalar("SELECT ls FROM col") or 0
            n = mw.col.db.scalar("SELECT count() FROM cards WHERE usn = -1") or 0 if ls else 0
            if n:
                d = datetime.datetime.fromtimestamp(ls / 1000)
                since = lang.clock(d) if d.date() == now.date() else lang.short_day(d)
                unsynced = True
                out.insert(0, f'<span class="hm-note-ic gray">{icon("cloud-off")}</span>'
                              f'<span>{tx("Not synced since {when}", when=since)}</span>'
                              f'<span class="hm-note-w">{txn(n, "{n} card unsynced", "{n} cards unsynced")}</span>')
        except Exception:
            _log_exc()
    out += _week_notices(cfg, f)
    ask = more.ask_line(cfg)
    if ask:
        out.append(ask)
    if today_pill and out:
        synced = 1 if unsynced else 0
        out.insert(synced, TODAY_SLOT)
    pomo = _pomo_notice()
    if pomo:
        out.insert(0, pomo)
    return out


def _pomo_notice():
    """The pomodoro's reminder on the deck list: a break counting down (it turns into
    'Break over' when it ends, without a redraw), a break that's over, or a paused block.
    Nothing when it's stopped."""
    if not pomodoro.enabled():
        return None
    st = pomodoro.state()
    ph = st.get("phase")
    if ph == "brk":
        end = st["brk_end_ms"]
        left = max(0, end / 1000 - time.time())
        nxt = st["block"] % st["of"] + 1        # after the long break, block 1 of a new set
        over = (f'<span class="hm-note-ic teal">{icon("play")}</span><span>{tx("Break over")}</span>'
                f'<span class="hm-note-w">{tx("block {n} of {of}", n=nxt, of=st["of"])}</span>')
        return (f'<span class="hm-note-ic teal">{icon("coffee")}</span><span>{tx("Break")}</span>'
                + '<span class="hm-note-w">' + tx("{time} left · back at {clock}", clock=pomodoro.clock(end / 1000),
                    time=f'<span class="hm-pomo-t" data-end="{end}" data-over="{_html.escape(over)}">{pomodoro.mmss(left)}</span>')
                + "</span>" + _POMO_JS)
    if ph == "over":
        return (f'<span class="hm-note-ic teal">{icon("play")}</span><span>{tx("Break over")}</span>'
                f'<span class="hm-note-w">{tx("block {n} of {of}", n=st["next"], of=st["of"])}</span>')
    if ph == "focus" and not st.get("running") and st.get("left", 0) > 0:
        return (f'<span class="hm-note-ic teal">{icon("clock")}</span><span>{tx("Block {n} paused", n=st["block"])}</span>'
                f'<span class="hm-note-w">{tx("{time} left", time=pomodoro.mmss(st["left"]))}</span>')
    return None


# Counts the break down wherever the roll has put it; at the end the reminder reads Break over.
_POMO_JS = """<script>(function(){
  if (window.hmPomoTick) return;
  window.hmPomoTick = setInterval(function () {
    var now = Date.now();
    [].forEach.call(document.querySelectorAll('.hm-pomo-t[data-end]'), function (e) {
      var s = Math.max(0, Math.round((+e.getAttribute('data-end') - now) / 1000));
      if (s > 0) { e.textContent = Math.floor(s / 60) + ':' + ('0' + s % 60).slice(-2); return; }
      var box = e.parentNode && e.parentNode.parentNode;
      if (box) box.innerHTML = e.getAttribute('data-over');
    });
  }, 1000);
})();</script>"""


WEEK_CHANGE = 0.15      # this week against last week: shown once they differ by this much


def _week_notices(cfg, f):
    """Last week's reviews and retention on the first day of the week (Monday), and this
    week so far against the same days last week when they differ a lot (from Wednesday, so
    there are at least two whole days to compare)."""
    out = []
    try:
        today = datetime.datetime.strptime(f["today_str"], "%Y-%m-%d").date()
    except (KeyError, ValueError):
        return out
    hist, ret = f.get("hist") or {}, f.get("retention") or {}
    day = lambda d: d.strftime("%Y-%m-%d")
    monday = today - timedelta(days=today.weekday())
    if cfg.get("notice_last_week", True) and today.weekday() == 0:
        days = [monday - timedelta(days=i) for i in range(1, 8)]
        n = sum(hist.get(day(d), 0) for d in days)
        ok = sum(ret.get(day(d), [0, 0])[0] for d in days)
        seen = sum(ret.get(day(d), [0, 0])[1] for d in days)
        if n:
            bits = [txn(n, "{n} reviews", "{n} reviews")] + ([f"{round(100 * ok / seen)}%"] if seen else [])
            out.append(f'<span class="hm-note-ic gray">{icon("calendar")}</span>'
                       f'<span>{tx("Last week")}</span><span class="hm-note-w">{" · ".join(bits)}</span>')
    if cfg.get("notice_this_week", True) and today.weekday() >= 2:
        # through yesterday, so a day in progress doesn't count as a slow one
        this = sum(hist.get(day(monday + timedelta(days=i)), 0) for i in range(today.weekday()))
        last = sum(hist.get(day(monday - timedelta(days=7 - i)), 0) for i in range(today.weekday()))
        if last >= 50 and abs(this - last) / last >= WEEK_CHANGE:
            pct = round(100 * (this - last) / last)
            out.append(f'<span class="hm-note-ic gray">{icon("up" if pct > 0 else "down")}</span>'
                       f'<span>{tx("This week")}</span><span class="hm-note-w">{tx("{n}% reviews vs last", n=("+" if pct > 0 else "−") + str(abs(pct)))}</span>')
    return out


# The deck list's reminders: one pill that rolls up every few seconds through each in turn,
# one dot per side (held while the mouse is on it; without the slide when animations are
# off). Today's finish time, when Time Left shows it, is one of them (its slot in the order
# is marked data-today); a single reminder just sits as a line.
_EXAM_JS = """<script>(function(){
  var n = 0, EVERY = 4000, built = false;
  function build() {
    var e = document.getElementById('hm-notes'), t = document.getElementById('rt-today'),
        b = document.querySelector('.glass-deck-container');
    if (built || !e) return;
    if (!(b && (!t || t.parentNode === b))) { if (++n < 60) setTimeout(build, 60); return; }
    var pill = t && t.querySelector('.rt-pill'), notes = [].slice.call(e.children);
    built = true;
    if (!pill) {
      notes.filter(function (x) { return x.hasAttribute('data-today'); }).forEach(function (x) { x.remove(); });
      notes = notes.filter(function (x) { return !x.hasAttribute('data-today'); });
    } else if (!notes.some(function (x) { return x.hasAttribute('data-today'); })) {
      notes.unshift(null);                      // no slot given: the finish time goes first
    }
    if (!pill && notes.length < 2) { b.appendChild(e); return; }
    var host = t || e;
    if (!t) b.appendChild(e);
    var sides = notes.map(function (x) {
      if (!x || x.hasAttribute('data-today')) return pill;
      var p = document.createElement('span');
      p.className = 'rt-pill hm-note-pill';
      p.innerHTML = '<span>' + x.innerHTML + '</span>';
      return p;
    });
    // The window's width is CSS's (the sides share one grid cell), so it follows the text.
    if (t) e.remove();
    var car = document.createElement('div'), win = document.createElement('div'), dots = document.createElement('div');
    car.className = 'hm-car'; win.className = 'hm-car-win'; dots.className = 'hm-car-dots';
    var slides = sides.map(function (p, i) {
      var s = document.createElement('div');
      s.className = 'hm-car-s' + (i ? ' below' : '');
      s.appendChild(p); win.appendChild(s);
      dots.appendChild(document.createElement('i'));
      return s;
    });
    var titles = sides.map(function (p) { return p === pill ? t.title : ''; });
    car.appendChild(win); car.appendChild(dots);
    host.innerHTML = ''; host.appendChild(car);
    var cur = 0, hold = false;
    function show(i) {
      [].forEach.call(dots.children, function (d, k) { d.className = k === i ? 'on' : ''; });
      if (t) t.title = titles[i];
    }
    show(cur);
    car.addEventListener('mouseenter', function () { hold = true; });
    car.addEventListener('mouseleave', function () { hold = false; });
    setInterval(function () {
      if (hold || document.visibilityState !== 'visible') return;
      car.classList.toggle('still', !!(window.hmStill && window.hmStill()));
      var next = (cur + 1) % slides.length, a = slides[cur], z = slides[next];
      z.style.transition = 'none'; z.className = 'hm-car-s below'; void z.offsetWidth; z.style.transition = '';
      z.className = 'hm-car-s'; a.className = 'hm-car-s above';
      cur = next; show(cur);
    }, EVERY);
  }
  (window.hmAfterGlass = window.hmAfterGlass || []).push(build);
  setTimeout(build, 0);
})();</script>"""

# After the heatmap's script has built the deck list's glass box: runs what was waiting to go
# into it (the Today pill, the notices) right away, before the page first shows, so nothing
# jumps into place afterwards.
_AFTER_GLASS = """<script>(function(){
  var q = window.hmAfterGlass || [];
  window.hmAfterGlass = { push: function (f) { f(); } };
  q.forEach(function (f) { try { f(); } catch (e) {} });
})();</script>"""
_last_counts = None     # {deck id: [new, learn, due]} at the last finished deck list
_last_rows = None       # deck ids shown at the last deck list, in order
_ROW_ID = re.compile(r"<tr class='deck[^']*' id='(\d+)'")


def _row_enter_css(mode):
    css = ("@keyframes hmRowIn { from { opacity: 0 } to { opacity: 1 } }"
           "tr.hm-enter > td { animation: hmRowIn .28s ease-out both }")
    return f"<style>{css}</style>" if mode == "on" else f"<style>@media (prefers-reduced-motion: no-preference) {{{css}}}</style>"


def _note_journal_today(tree=None) -> None:
    """Today's automatic Journal items from Anki's live counts (see journal.note_today)."""
    global _JOURNAL_TODAY_CACHE
    try:
        if mw.col is None:
            return
        cfg = get_config()
        today = datetime.datetime.fromtimestamp(int(mw.col.sched.day_cutoff) - 86400).date()
        ds = today.isoformat()
        chosen = int(cfg.get("journal_deck", 0) or 0)
        if chosen and not mw.col.decks.get(chosen, default=False):
            chosen = 0
        have = set(((cfg.get("journal_days") or {}).get(str(chosen)) or {}).get(ds) or ())
        if "reviews" in have and "new" in have:
            return
        use_cache = hasattr(gui_hooks, "operation_did_execute")
        key = None
        if use_cache:
            try:
                row = mw.col.db.first("SELECT (SELECT mod FROM col), (SELECT MAX(id) FROM revlog)")
                if row and row[0] is not None:
                    key = (getattr(mw.col, "path", None), ds, chosen, row[0], row[1])
            except Exception:
                key = None
        if tree is None:
            if key is not None and _JOURNAL_TODAY_CACHE == key:
                return
            if chosen == 0:
                cur = mw.col.decks.current()
                if cur and not cur.get("dyn"):
                    counts = list(mw.col.sched.counts())
                    if (len(counts) >= 3
                            and ("reviews" in have or int(counts[2]) > 0)
                            and ("new" in have or int(counts[0]) > 0)):
                        if key is not None:
                            _JOURNAL_TODAY_CACHE = key
                        return
            tree = mw.col.sched.deck_due_tree()
        journal.note_today(cfg, tree, today, write_config)
        if key is not None:
            _JOURNAL_TODAY_CACHE = key
    except Exception:
        _log_exc()


def render(deck_browser, content):
    with _HomeDark():
        _note_journal_today(getattr(getattr(deck_browser, "_render_data", None), "tree", None))
        _render(deck_browser, content)


def _render(deck_browser, content):
    global _drawn_key, _page_key
    _page_key = None
    cfg = get_config()
    setup_timer()

    hide_studied_css = lowpower.style(cfg)
    if cfg.get('replace_stats', True):
        hide_studied_css += "<style>#studiedToday { display: none !important; }</style>"

    # Done for today: nothing left in any deck, after studying some today.
    done = False
    try:
        tree = deck_browser._render_data.tree
        left = sum(c.new_count + c.learn_count + c.review_count for c in tree.children)
        done = not left and bool(mw.col.db.scalar(
            "SELECT 1 FROM revlog WHERE id > ? LIMIT 1", (mw.col.sched.day_cutoff - 86400) * 1000))
    except Exception:
        pass

    # Time left: adds the deck list's Time column, and returns today's total pill
    # to sit between the deck list and the heatmap.
    try:
        time_html = time_left.deck_browser(deck_browser, content, done)
    except Exception:
        time_html = ""

    # Subdecks you just opened (rows that weren't there last time, none gone) ease in.
    global _last_rows
    try:
        rows = _ROW_ID.findall(content.tree or "")
        shown = set(_last_rows or ())
        new = [r for r in rows if r not in shown]
        if (_last_rows and new and shown.issubset(rows) and lowpower.motion(cfg) != 'off'):
            new = set(new)
            content.tree = _ROW_ID.sub(lambda mo: mo.group(0).replace("class='deck", "class='deck hm-enter", 1)
                                       if mo.group(1) in new else mo.group(0), content.tree)
            hide_studied_css += _row_enter_css(lowpower.motion(cfg))
        _last_rows = rows
    except Exception:
        pass

    # The deck list's badges take their numbers from here (Anki's own tree, the
    # same data the table was rendered from) rather than parsing the cells.
    counts_js = ""
    try:
        counts = {}
        def walk(node):
            for child in node.children:
                counts[str(child.deck_id)] = [child.new_count, child.learn_count, child.review_count]
                walk(child)
        walk(deck_browser._render_data.tree)
        counts_js = f"<script>window.hmDeckCounts = {json.dumps(counts)};</script>"
    except Exception:
        counts = None

    try:
        heatmap_html = _heatmap_html("deckBrowser", _refresh_deck_browser, **_main_heatmap_args(cfg))
        # Drawn in full: the minute's refresh can skip until something changes. (A
        # dimmed placeholder or a forecast still renewing leaves it on.)
        _drawn_key = None if "deckBrowser" in _PLACEHOLDER or "deckBrowser" in _WARMING else _refresh_key()
        existing = content.stats or ""

        # The deck list's animations, only on one with final numbers (not the dimmed one
        # shown while the background job runs, which is redrawn when it's done).
        moments_css = ""
        if "deckBrowser" not in _PLACEHOLDER:
            try:
                f = _home_facts
                rolls = (cfg.get("streak_display", "streak") not in ("pct_week", "pct_month")
                         and cfg.get("show_stats_bar", True) and f.get("today_revs", 0) > 0)
                moments_css = moments.deck_browser(str(mw.col.sched.today), done, cfg.get('today_color', '#2ecc71'),
                                                   lowpower.motion(cfg),
                                                   streak=int(f.get("streak", 0) or 0) if rolls else 0,
                                                   longest=_longest_streak(f.get("hist") or {}) if rolls else 0,
                                                   best=card_milestones.best_today(f) if card_milestones.best_mark_enabled(cfg) else None)
                if lowpower.motion(cfg) != 'off':
                    moments_css += time_left.finish_roll()
                else:
                    time_left.finish_roll()     # still remember what this deck list shows
            except Exception:
                pass
            # last deck list's counts, for the ones that went down to tick down
            global _last_counts
            if counts:
                if _last_counts and _last_counts != counts and lowpower.motion(cfg) != 'off':
                    moments_css += f"<script>window.hmPrevCounts = {json.dumps(_last_counts)};</script>"
                _last_counts = counts
                _page_key = _refresh_key()

        exam_html = ""
        notes = (_deck_notices(cfg, today_pill='id="rt-today"' in time_html)
                 if "deckBrowser" not in _PLACEHOLDER and cfg.get("modern_deck_theme", True) else [])
        if notes:
            exam_html = (f'<style>{_EXAM_CSS}</style><div class="hm-notes" id="hm-notes">'
                         + "".join('<div class="hm-note" data-today></div>' if n == TODAY_SLOT else f'<div class="hm-note">{n}</div>'
                                   for n in notes) + "</div>" + _EXAM_JS)

        # Aether layout: a quieter style over the same deck list and heatmap, with a line on top
        calm_html = ""
        _calm_fallback.discard("deckBrowser")
        if calm_home.enabled(cfg):
            try:
                tree = deck_browser._render_data.tree
                totals = _top_counts(tree)
                left_n = sum(totals)
                done_n = int((_home_facts or {}).get("today_revs", 0) or 0)
                secs = time_left.last_today
                if not secs and left_n:
                    ms = mw.col.db.scalar("SELECT avg(time) FROM revlog WHERE id > ? AND time > 0",
                                          (mw.col.sched.day_cutoff - 14 * 86400) * 1000)
                    secs = left_n * ms / 1000 if ms else None
                try:
                    deck_name = mw.col.decks.current()["name"].split("::")[-1]
                except Exception:
                    deck_name = ""
                icons = calm_home.greet_icons(_eb_in_toolbar(cfg), _bar_extras, touch.phone()) if _calm_fold_bar(cfg) else ""
                try:
                    hi = greetings.lines(cfg, left_n, done)
                except Exception:
                    hi = None
                    traceback.print_exc()
                calm_html = calm_home.html(cfg, left_n, done_n, secs, not time_left.show_left(), done, deck_name, icons, hi,
                                           totals, *_cards_today())
                global _aether_tour_next
                if _aether_tour_next or cfg.get("aether_tour_pending"):
                    _aether_tour_next = False
                    calm_html += lang.page(calm_home.TOUR)
            except Exception:
                _calm_fallback.add("deckBrowser")
                traceback.print_exc()

        content.stats = hide_studied_css + counts_js + moments_css + time_html + exam_html + calm_html + heatmap_html + _AFTER_GLASS + existing

    except Exception as e:
        _calm_fallback.add("deckBrowser")
        import traceback
        error_msg = f"<div style='color:red; padding:10px;'>HEATMAP ERROR: {str(e)}<br>{traceback.format_exc()}</div>"
        content.stats += error_msg

_aether_tour_next = False     # "Show me around" in Settings: the next deck list opens the tour


def _aether_tour_end(kind: str) -> None:
    """The tour is over: shown for good; "classic" also switches the home screen back."""
    cfg = get_config()
    cfg["aether_tour_pending"] = False
    if kind == "classic":
        cfg["home_layout"] = "classic"
    write_config(cfg)
    if kind == "classic":
        mw.toolbar.draw()
        mw.deckBrowser.refresh()


_collapse_gen = {}


def _calm_expand_rows_html(db, node, cfg) -> str:
    """Render only the newly expanded descendant rows of `node`, styled with Aether classes
    and any cached time_left labels (no DB queries, no full stdHtml() reload)."""
    from aqt.deckbrowser import RenderDeckNodeContext
    ctx = RenderDeckNodeContext(current_deck_id=db._render_data.current_deck_id)
    rows_html = "".join(db._render_deck_node(child, ctx) for child in node.children)
    if cfg.get("time_deck_column"):
        cache = getattr(time_left, "_db_cache", None)
        if cache is not None:
            payload = cache[1]
            is_dict = isinstance(payload, dict)
            beside = payload.get("beside", {}) if is_dict else (payload[2] if len(payload) > 2 else {})
            inline = payload.get("inline", {}) if is_dict else (payload[1] if len(payload) > 1 else {})
            raw = payload.get("raw", {}) if is_dict else {}
            if is_dict and raw:
                # PR 8 populates beside/inline lazily for visible rows only: compute missing expanded rows on demand.
                try:
                    from . import estimator
                    fixed = payload.setdefault("fixed", {})
                    factor, p, left, table = payload["factor"], payload["p"], payload["left"], payload["table"]
                    for s_did in _ROW_ID.findall(rows_html):
                        d_id = int(s_did)
                        if d_id in beside or d_id not in raw:
                            continue
                        pair = fixed.get(d_id)
                        if pair is None:
                            rw, rn = raw[d_id]
                            pair = (
                                estimator.corrected(estimator.summarize(rw, factor), p, left, table),
                                estimator.corrected(estimator.summarize(rn, factor), p, left, table),
                            )
                            fixed[d_id] = pair
                        if d_id not in inline:
                            inline[d_id] = time_left._time_inline(pair[0], pair[1])
                        beside[d_id] = time_left._time_beside(pair[0], pair[1])
                except Exception:
                    _log_exc()
            if beside or inline:
                def _add_beside(mo):
                    d_id = int(mo.group(2))
                    row = mo.group(1)
                    if beside.get(d_id):
                        row = row.replace("</td>", beside[d_id] + inline.get(d_id, "") + "</td>", 1)
                    return row + mo.group(3)
                rows_html = re.sub(
                    r"(<tr class='deck[^']*' id='(\d+)'.*?)(<td align=center class=opts>)",
                    _add_beside,
                    rows_html,
                    flags=re.S,
                )
    show_ratio = bool(cfg.get("show_deck_ratio", True) and cfg.get("modern_deck_theme", True))
    return calm_home.style_deck_rows(rows_html, cfg=cfg, show_ratio=show_ratio, full_stats=None, convert_badges=False)      # (the page fills in the counts: its own are the newest)


def _calm_handle_collapse(did: int, cfg: dict) -> bool:
    """Toggle deck collapse state in-place on Aether DeckBrowser without reloading the page."""
    global _last_rows
    node = prev_collapsed = None
    try:
        from aqt.deckbrowser import DeckCollapseScope, set_deck_collapsed
        db = getattr(mw, "deckBrowser", None)
        if db is None or getattr(db, "_render_data", None) is None:
            return False
        node = mw.col.decks.find_deck_in_tree(db._render_data.tree, did)
        if node is None:
            return False
        prev_collapsed = node.collapsed
        node.collapsed = not prev_collapsed
        try:
            _last_rows = _tree_rows(db._render_data.tree)[0]
        except Exception:
            pass
        gen = _collapse_gen.get(did, 0) + 1
        _collapse_gen[did] = gen
        op = set_deck_collapsed(
            parent=mw,
            deck_id=did,
            collapsed=node.collapsed,
            scope=DeckCollapseScope.REVIEWER,
        )

        def _on_fail(_err):
            global _last_rows
            if _collapse_gen.get(did) == gen:
                node.collapsed = prev_collapsed
                try:
                    _last_rows = _tree_rows(db._render_data.tree)[0]
                except Exception:
                    pass
                try:
                    mw.deckBrowser.refresh()
                except Exception:
                    pass

        if hasattr(op, "failure"):
            op = op.failure(_on_fail)
        op.run_in_background(initiator=db)
        if node.collapsed:
            mw.web.eval(f"window.hmDeckToggle && window.hmDeckToggle({did}, true);")
        else:
            def _maybe_insert(ok):
                try:
                    if ok or _collapse_gen.get(did) != gen or node.collapsed or mw.state != "deckBrowser":
                        return
                    html = _calm_expand_rows_html(db, node, cfg)
                    mw.web.evalWithCallback(f"!!(window.hmDeckInsert && window.hmDeckInsert({did}, {json.dumps(html)}))",
                                            lambda put: put or mw.state != "deckBrowser" or mw.deckBrowser.refresh())
                except Exception:
                    _log_exc()
            mw.web.evalWithCallback(f"window.hmDeckToggle ? window.hmDeckToggle({did}, false) : false", _maybe_insert)
        return True
    except Exception:
        _log_exc()
        if prev_collapsed is not None:
            node.collapsed = prev_collapsed     # Anki's own collapse runs next and turns it itself
        return False


def on_msg(h, m, c):
    if isinstance(m, str) and m.startswith("collapse:") and getattr(mw, "state", "") == "deckBrowser":
        cfg = get_config()
        if calm_home.enabled(cfg) and not touch.phone():
            try:
                did = int(m.split(":", 1)[1])
            except ValueError:
                return h
            if _calm_handle_collapse(did, cfg):
                return True, None
    if m == "heatmap:settings": open_settings(); return True, None
    if m in ("heatmap:atour:done", "heatmap:atour:classic"):
        try:
            _aether_tour_end(m.rsplit(":", 1)[1])
        except Exception:
            _log_exc()
        return True, None
    if m == "heatmap:study":     # Aether layout's Study button: the current deck, straight to its cards
        try:
            mw.col.startTimebox()
            mw.moveToState("review")
        except Exception:
            mw.moveToState("overview")
        return True, None
    if m.startswith("heatmap:rvbase:"):     # the card's background colour, for the review bar
        try:
            parts = m.split(":", 3)
            if len(parts) == 4:
                _calm_rv_base(parts[3], int(parts[2]) if parts[2] else None)
            else:
                _calm_rv_base(parts[2], None)
        except Exception:
            _log_exc()
        return True, None
    if m.startswith("heatmap:thumb:"):     # the thumbs-up reminder: opened or closed
        try:
            more.thumbs_up(_thumb_done) if m.endswith(":up") else _thumb_done()
            if mw.state == "deckBrowser":
                mw.deckBrowser.refresh()
        except Exception:
            _log_exc()
        return True, None
    if m.startswith("heatmap:greet:"):     # a line came up under the greeting
        greetings.popped(m[14:])
        return True, None
    if m.startswith("heatmap:tbnarrow:"):     # the window crossed phone width on the deck list
        try:
            if m.endswith("1") and mw.toolbar.web.height() < 5:
                mw.toolbar.web.setFixedHeight(40)        # its page needs some height to follow the new width
            QTimer.singleShot(60, _calm_toolbar_fit)
        except Exception:
            _log_exc()
        return True, None
    if m == "heatmap:tbfit":     # the top bar's transition ended: fit its height
        _calm_toolbar_fit()
        return True, None
    if m.startswith("heatmap:tbx:"):     # another add-on's top bar button, copied beside the greeting
        try:
            mw.toolbar.web.eval(calm_home.press_extra_js(int(m.split(":", 2)[2])))
        except Exception:
            _log_exc()
        return True, None
    if m.startswith("heatmap:tb:"):      # Aether layout: the top bar's buttons, beside the greeting
        k = m.split(":", 2)[2]
        try:
            if k == "elemental":
                _eb().show()
            else:
                name = {"add": "onAddCard", "browse": "onBrowse", "stats": "onStats",
                        "sync": "on_sync_button_clicked"}.get(k)
                act = getattr(mw, name, None) if name else None
                if act:
                    act()
        except Exception:
            _log_exc()
        return True, None
    if m.startswith("heatmap:wrap:"):
        try:
            session_wrap.on_msg(m)
        except Exception:
            _log_exc()
        return True, None
    if m == "heatmap:rt:missing":
        review_pill.marker_missing()
        return True, None
    if m.startswith("heatmap:rt:shown:"):
        review_pill.card_shown(m[len("heatmap:rt:shown:"):])
        return True, None
    if m.startswith("heatmap:ls:"):      # Live Stats, level with the top bar
        try:
            review_pill.on_bar_message(m[len("heatmap:ls:"):])
        except Exception:
            _log_exc()
        return True, None
    if m.startswith("heatmap:ringlog:"):
        review_pill.on_ring_report(m[len("heatmap:ringlog:"):])
        return True, None
    if m.startswith("heatmap:older:"):
        try:
            _older_weeks(m[len("heatmap:older:"):], getattr(c, "web", None))
        except Exception:
            _log_exc()
        return True, None
    if m.startswith("heatmap:tips:"):    # a square on the heatmap was hovered: its text, and its neighbours
        try:
            _p, _t, tok, day = m.split(":", 3)
            _send_tips(tok, day, getattr(c, "web", None))
        except Exception:
            _log_exc()
        return True, None
    if m == "heatmap:pomo:click":
        pomodoro.click()
        return True, None
    if m == "heatmap:pomo:stop":
        pomodoro.stop()
        return True, None
    if m == "heatmap:pomo:start":
        pomodoro.start()
        return True, None
    if m.startswith("heatmap:savemode:"):
        # The page already recolored itself (hmSetMode); just remember the view.
        new_mode = m.split(":")[2]
        if new_mode in HEATMAP_MODES:
            cfg = get_config()
            cfg['display_mode'] = new_mode
            write_config(cfg, clear_caches=False)
        return True, None
    if m.startswith("heatmap:setmode:"):
        new_mode = m.split(":")[2]
        cfg = get_config()
        cfg['display_mode'] = new_mode
        write_config(cfg, clear_caches=False)
        _refresh_heatmap_screen()
        return True, None

    if m.startswith("heatmap:moment:"):
        try:
            moments.mark(m.split(":")[2], str(mw.col.sched.today))
        except Exception:
            pass
        return True, None
    if m == "heatmap:stats":
        _open_stats()
        return True, None
    if m.startswith("heatmap:browse:"):
        _browse_day(m.split(":")[2])
        return True, None
    if m.startswith("heatmap:note:"):
        date_str = m.split(":")[2]
        if _webview_available() and _open_day_view(date_str):
            return True, None
        _edit_day_note(date_str)
        return True, None
    return h


def _heatmap_scope():
    """(deck ids, label) of the heatmap on screen: the overview's deck, else the deck
    browser's deck filter."""
    cfg = get_config()
    if mw.state == "overview":
        deck = mw.col.decks.current()
        deck_ids = get_deck_and_children_ids(deck['id']) if cfg.get('overview_filter_current_deck', True) else None
        return deck_ids, (deck['name'] if deck_ids else tx("All decks"))
    deck_ids = _main_heatmap_args(cfg)["deck_ids"]
    return deck_ids, (tx("Selected decks") if deck_ids else tx("All decks"))


def _open_day_view(date_str):
    """Past days and today open the day view, in the scope of the heatmap that was
    clicked; future days (exam dates) go straight to the note dialog."""
    try:
        roll = int(mw.col.get_config("rollover", 4))
        if date_str > (datetime.datetime.now() - datetime.timedelta(hours=roll)).date().isoformat():
            return False
        deck_ids, scope = _heatmap_scope()
        _day_view().show(date_str, deck_ids, scope)
        return True
    except Exception:
        _log_exc()
        return False


def _browse_day(date_str):
    """Ctrl/Cmd-click on a day: the Browser with the cards due that day (today: everything
    due now), or for a past day the cards you answered, in the heatmap's decks."""
    try:
        roll = int(mw.col.get_config("rollover", 4))
        today = (datetime.datetime.now() - datetime.timedelta(hours=roll)).date()
        n = (datetime.date.fromisoformat(date_str) - today).days
        if n > 0:
            query = f"prop:due={n}"
        elif n == 0:
            query = "is:due"
        else:
            query = f"prop:rated={n}"
        deck_ids, _scope = _heatmap_scope()
        if deck_ids:
            query = f"did:{','.join(str(int(d)) for d in deck_ids)} {query}"
        ids = mw.col.find_cards(query) if _eb_enabled() else []
        when = _day_view().short_date(datetime.date.fromisoformat(date_str))
        _eb().open_cards(ids, tx("Due now") if n == 0 else tx("Due {date}", date=when) if n > 0 else tx("Studied on {date}", date=when),
                         query=query, ordered=False)
    except Exception:
        _log_exc()


def _open_stats():
    if mw.col is None or not _webview_available():
        return
    try:
        deck_ids, scope = _heatmap_scope()
    except Exception:
        _log_exc()
        deck_ids, scope = None, tx("All decks")
    _stats_view().show(deck_ids, scope)


def _due_by_day(days):
    """Cards due on each of the next days, today first: the heatmap's own forecast, else
    counted from the cards in its decks."""
    dv = _day_view()
    today = dv._today(dv._rollover())
    try:
        day_s, forecast = _last_forecast
        if not forecast or day_s != today.isoformat():
            forecast = FastEngine.simple_forecast(mw.col, today, _heatmap_scope()[0])
        return [int(forecast.get((today + timedelta(days=i)).isoformat(), 0)) for i in range(days)]
    except Exception:
        _log_exc()
        return [0] * days


def _edit_day_note(date_str):
    """The note and exam window for one day; True when it saved."""
    from . import exam_window
    dv = _day_view()
    cfg = get_config()
    night = _is_dark_mode()
    dlg = exam_window.ExamWindow(
        date_str, cfg.get("daily_notes", {}).get(date_str, ""), exam_window.as_dict(cfg.get("exam_days", {})),
        dv._today(dv._rollover()), _due_by_day, night, _settings_palette(night), _settings_css(night),
        cfg.get("base_color", "#8e44ad"), mw)
    if not dlg.exec():
        return False
    cfg = get_config()      # read again: something else may have saved while it was open
    notes = cfg.get("daily_notes", {})
    if dlg.note():
        notes[date_str] = dlg.note()
    else:
        notes.pop(date_str, None)
    cfg["daily_notes"] = notes
    cfg["exam_days"] = dlg.result(cfg.get("exam_days", {}))
    write_config(cfg, clear_caches=False)
    _refresh_heatmap_screen()
    if dlg.see:
        _eb().open_cards(*dlg.see)
    return True

gui_hooks.webview_did_receive_js_message.append(on_msg)
from . import editor_compat
editor_compat.install()
from . import card_milestones
card_milestones.setup(get_config, lambda: _home_facts)
from . import session_wrap
session_wrap.setup(get_config)
gui_hooks.profile_did_open.append(_ai_maybe_schedule)
gui_hooks.profile_will_close.append(_ai_cancel_schedule)


_settings_dialog = None


def open_settings():
    # A plain window, not exec(): the Time Left tab opens a web view (the accuracy
    # window), and on macOS a web view created inside a modal exec() loop breaks it,
    # leaving Anki unable to take clicks. One Settings window at a time.
    global _settings_dialog
    try:
        if _settings_dialog is not None and _settings_dialog.isVisible():
            _settings_dialog.raise_()
            _settings_dialog.activateWindow()
            return
    except RuntimeError:        # already deleted
        pass
    _settings_dialog = HeatmapSettingsDialog(mw)
    _settings_dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    _settings_dialog.finished.connect(_settings_dialog.deleteLater)     # Save and Cancel only hide it
    _settings_dialog.show()
    _settings_dialog.raise_()
    _settings_dialog.activateWindow()


mw.addonManager.setConfigAction(__name__, open_settings)
try:
    _settings_action = QAction(tx("Elemental Settings…"), mw)
    try:
        _settings_action.setIcon(brand.icon(get_config().get("base_color", "#8e44ad"), _is_dark_mode()))
    except Exception:
        pass
    qconnect(_settings_action.triggered, lambda: open_settings())
    mw.form.menuTools.addAction(_settings_action)
    _stats_action = QAction(tx("Your Stats…"), mw)
    qconnect(_stats_action.triggered, lambda: _open_stats())
    mw.form.menuTools.addAction(_stats_action)
    _eb_install_menu()
except Exception:
    pass
try: gui_hooks.deck_browser_will_render_content.remove(render)
except: pass
gui_hooks.deck_browser_will_render_content.append(render)


# Anki redraws the deck list every 10 minutes (onRefreshTimer) so learning cards that came
# due show up. That reloads the whole page (photo, glass, heatmap, notices) and shows as a
# flash. For that redraw only, the numbers are changed in place: the counts, the Time
# column and the Today pill. The page still reloads when more changed (a new day, an
# answer or edit, the theme, the decks shown) or when it went from done to not done.
_page_key = None        # _refresh_key() when the deck list on screen got its final numbers

_QUIET_JS = lang.js("""(function (d) {
  window.hmDeckCounts = d.counts;
  if (typeof d.due === 'number') [].forEach.call(document.querySelectorAll('.stat-group'), function (g) {
    var l = g.querySelector('.stat-lbl'), v = g.querySelector('.stat-val');
    if (l && v && l.textContent.trim() === TX("DUE|stats bar")) v.textContent = d.due;
  });
  // Aether's line on top: all decks' total, and at phone width the three numbers
  var tot = d.tot, b = document.querySelector('.calm-head .calm-study') && document.querySelector('.calm-head .w b');
  if (tot && b) b.textContent = TX("{n} left today").replace('{n}', (tot[0] + tot[1] + tot[2]).toLocaleString(__NL__ || 'en-US'));
  if (tot) [].forEach.call(document.querySelectorAll('.calm-ovh .ovn > div'), function (g, i) {
    var v = g.querySelector('.ovv'); if (i > 2) return;
    v.textContent = tot[i].toLocaleString(__NL__ || 'en-US'); g.className = tot[i] ? '' : 'dim';
    v.style.color = tot[i] ? ['var(--cn)', 'var(--cl)', 'var(--cr)'][i] : '';
  });
  var kinds = [['badge-new', 'new-count'], ['badge-lrn', 'learn-count'], ['badge-due', 'review-count']];
  Object.keys(d.changed).forEach(function (did) {
    var row = document.getElementById(did), v = d.changed[did];
    var cells = row ? row.getElementsByTagName('td') : [];
    if (cells.length < 5) return;
    for (var k = 0; k < 3; k++) {
      var span = cells[k + 1].querySelector('.stat-badge');
      if (span) { span.innerText = v[k]; span.className = 'stat-badge ' + (v[k] > 0 ? kinds[k][0] : 'badge-dim'); }
      else cells[k + 1].innerHTML = '<span class="' + (v[k] ? kinds[k][1] : 'zero-count') + '">' + v[k] + '</span>';
    }
  });
  Object.keys(d.cells).forEach(function (did) {
    var row = document.getElementById(did), old = row && row.querySelector('td.rt-time');
    if (!old || !d.cells[did]) return;
    var t = document.createElement('table'); t.innerHTML = '<tbody><tr>' + d.cells[did] + '</tr></tbody>';
    var td = t.querySelector('td'); if (td) old.replaceWith(td);
  });
  // The Today pill may sit in the notices' carousel: change just its text, not the box
  // (the carousel's width follows it by CSS).
  var t = document.getElementById('rt-today'), old = t && t.querySelector('.rt-pill:not(.hm-note-pill)');
  if (old && d.pill) {
    var w = document.createElement('div'); w.innerHTML = d.pill;
    var nt = w.querySelector('#rt-today'), np = nt && nt.querySelector('.rt-pill');
    if (np) {
      old.className = np.className; old.innerHTML = np.innerHTML;
      if (t.title && nt.title) t.title = nt.title;
    }
  }
})(%s);""")


def _top_counts(tree):
    """[new, learn, due] over all decks."""
    return [sum(c.new_count for c in tree.children), sum(c.learn_count for c in tree.children),
            sum(c.review_count for c in tree.children)]


def _tree_rows(tree):
    """(deck ids shown, in order; {deck id: [new, learn, due]} for every deck)"""
    rows, counts = [], {}

    def walk(node, shown):
        for c in node.children:
            did = str(c.deck_id)
            counts[did] = [c.new_count, c.learn_count, c.review_count]
            if shown:
                rows.append(did)
            walk(c, shown and not c.collapsed)
    walk(tree, True)
    return rows, counts


def _quiet_refresh(full):
    if QueryOp is None or _page_key is None or "deckBrowser" in _PLACEHOLDER or "deckBrowser" in _WARMING:
        return full()

    deck_ids = _main_heatmap_args(get_config())["deck_ids"]

    def op(col):
        try:
            due = _cards_due(col, deck_ids, col.sched.today, int(time.time()))
        except Exception:
            due = None
        return col.sched.deck_due_tree(), due

    def done(result):
        global _last_counts
        if mw.state != "deckBrowser":
            return
        tree, due = result
        try:
            rows, counts = _tree_rows(tree)
            if (_refresh_key() != _page_key or rows != _last_rows or not _last_counts
                    or not any(sum(v) for v in _last_counts.values())
                    or not any(sum(counts[r]) for r in rows)):
                return full()
            changed = {did: v for did, v in counts.items() if _last_counts.get(did) != v}
            cells, pill = {}, ""
            try:
                fake = types.SimpleNamespace(tree="<th class=optscol></th>" + "".join(
                    f"<tr class='deck' id='{r}'><td align=center class=opts>" for r in rows))
                pill = time_left.deck_browser(types.SimpleNamespace(
                    _render_data=types.SimpleNamespace(tree=tree)), fake, False)
                time_left.finish_roll()     # what the pill shows now, so the next redraw rolls from it
                cells = dict(re.findall(r"<tr class='deck' id='(\d+)'>(.*?)<td align=center class=opts>",
                                        fake.tree, flags=re.S))
            except Exception:
                _log_exc()
            mw.deckBrowser.web.eval(_QUIET_JS % json.dumps(
                {"counts": counts, "changed": changed, "cells": cells, "pill": pill, "due": due,
                 "tot": _top_counts(tree)}))
            _last_counts = counts
        except Exception:
            _log_exc()
            full()

    def drawn(result):
        with _HomeDark():
            done(result)

    QueryOp(parent=mw, op=op, success=drawn) \
        .failure(lambda _e: full()).run_in_background()


def _patch_timer_refresh():
    """Route Anki's 10-minute redraw of the deck list to _quiet_refresh. Anki set its timer
    up before add-ons load, so the deck list's refresh is wrapped and only a call from
    onRefreshTimer goes the quiet way; every other redraw is Anki's own."""
    db = getattr(mw, "deckBrowser", None)
    if db is None or getattr(db.refresh, "_hm_quiet", False):
        return
    full = db.refresh

    def refresh(*args, **kwargs):
        try:
            from_timer = sys._getframe(1).f_code.co_name == "onRefreshTimer"
        except Exception:
            from_timer = False
        if from_timer and mw.state == "deckBrowser" and not args and not kwargs:
            try:
                return _quiet_refresh(full)
            except Exception:
                _log_exc()
        return full(*args, **kwargs)
    refresh._hm_quiet = True
    db.refresh = refresh


_patch_timer_refresh()


_HOME_SCREENS = ("deckBrowser", "overview")

# Anki's own dark/light marks on a page that's already up (as Anki does on a theme change)
_DARK_MARKS_JS = """(function(dark){
    var doc = document.documentElement, body = document.body;
    doc.classList.toggle('night-mode', dark);
    doc.dataset.bsTheme = dark ? 'dark' : 'light';
    if (body) { body.classList.toggle('nightMode', dark); body.classList.toggle('night_mode', dark); }
})(%s);"""


def _home_forced() -> bool:
    """"Always dark" is on and Anki is light: the home screens are drawn dark by us."""
    try:
        from aqt.theme import theme_manager
        return _home_always_dark() and not theme_manager.night_mode
    except Exception:
        return False


def _web_backdrop(web, forced: bool) -> None:
    """The web view's own color (what shows before its page paints). Only touched when
    forced, or to undo an earlier forced one; otherwise it's Anki's."""
    if not forced and not getattr(web, "_hm_forced", False):
        return
    from aqt.theme import theme_manager
    from aqt import colors
    web.page().setBackgroundColor(QColor(colors.CANVAS["dark"]) if forced else theme_manager.qcolor(colors.CANVAS))
    web._hm_forced = forced


def _home_dark_page(web_content, context):
    """With "Always dark" on and Anki light: the deck list, the overview and their top and
    bottom bars get Anki's own dark-mode marks (so its CSS and ours turn dark) before
    anything paints, and a dark backdrop. The review screen and its bottom bar stay light."""
    try:
        from aqt.deckbrowser import DeckBrowser, DeckBrowserBottomBar
        from aqt.overview import Overview, OverviewBottomBar
        from aqt.reviewer import Reviewer, ReviewerBottomBar
        from aqt.toolbar import TopToolbar
        if isinstance(context, (DeckBrowser, Overview)):
            web, home = mw.web, True
        elif isinstance(context, Reviewer):
            web, home = mw.web, False
        elif isinstance(context, (DeckBrowserBottomBar, OverviewBottomBar)):
            web, home = mw.bottomWeb, True
        elif isinstance(context, ReviewerBottomBar):
            web, home = mw.bottomWeb, False
        elif isinstance(context, TopToolbar):
            web, home = mw.toolbar.web, mw.state in _HOME_SCREENS
        else:
            return
        forced = home and _home_forced()
        _web_backdrop(web, forced)
        if forced:
            web_content.head += ("<script>document.documentElement.classList.add('night-mode');"
                                 "document.documentElement.dataset.bsTheme = 'dark';</script>")
            web_content.body = ("<script>document.body.classList.add('nightMode', 'night_mode');</script>"
                                + web_content.body)
    except Exception:
        _log_exc()


def _home_dark_marks(web, forced: bool) -> None:
    """Switch a page that's already up between our dark and Anki's own theme."""
    if not forced and not getattr(web, "_hm_forced", False):
        return
    from aqt.theme import theme_manager
    _web_backdrop(web, forced)
    web.eval(_DARK_MARKS_JS % ("true" if forced or theme_manager.night_mode else "false"))


def _home_dark_toolbar(new_state, old_state):
    """The top bar isn't redrawn with each screen: dark on the home screens, light in review."""
    try:
        _home_dark_marks(mw.toolbar.web, new_state in _HOME_SCREENS and _home_forced())
    except Exception:
        _log_exc()


def _home_dark_congrats(web):
    """The overview's "Congratulations" page is one Anki loads itself (no set-content hook)."""
    try:
        if web is mw.web and mw.state == "overview" and _home_forced():
            _home_dark_marks(web, True)
    except Exception:
        _log_exc()


try: gui_hooks.webview_will_set_content.remove(_home_dark_page)
except Exception: pass
gui_hooks.webview_will_set_content.append(_home_dark_page)
try: gui_hooks.state_did_change.remove(_home_dark_toolbar)
except Exception: pass
gui_hooks.state_did_change.append(_home_dark_toolbar)
try: gui_hooks.webview_did_inject_style_into_page.remove(_home_dark_congrats)
except Exception: pass
gui_hooks.webview_did_inject_style_into_page.append(_home_dark_congrats)


_bar_has_others = False     # another add-on has panel content in the top bar's trays (then it stays on the deck list)
_bar_extras = []            # other add-ons' top bar buttons, copied beside the greeting


def _calm_fold_bar(cfg=None) -> bool:
    """Aether: on the deck list, the top bar folds away and its buttons sit beside the greeting,
    unless the greeting is off or another add-on has panel content in the bar's trays."""
    cfg = cfg or get_config()
    return calm_home.enabled(cfg) and bool(cfg.get("home_greeting", True)) and not _bar_has_others


_calm_fallback = set()     # screens whose Aether render raised and fell back to classic


def _calm_bars(web_content, context):
    """Aether layout: the top bar (icon and name) and the home screens' bottom bars restyled to
    match the page."""
    global _bar_has_others, _bar_extras
    try:
        cfg = get_config()
        if not calm_home.enabled(cfg):
            return
        from aqt.deckbrowser import DeckBrowser, DeckBrowserBottomBar
        from aqt.overview import Overview, OverviewBottomBar
        from aqt.toolbar import TopToolbar
        if isinstance(context, (DeckBrowser, Overview)):
            is_overview = isinstance(context, Overview)
            screen = "overview" if is_overview else "deckBrowser"
            if screen in _calm_fallback:
                _calm_fallback.discard(screen)
                return
            hoisted_css, body = calm_home.hoist_heatmap_style(web_content.body)
            if is_overview:
                body = calm_home.strip_overview_dup_styles(body)
            else:
                body = calm_home.pre_wrap_deck_browser(body, cfg=cfg)
            web_content.head += hoisted_css + calm_home.early_css(overview=is_overview)
            web_content.body = calm_home.early_body_js(cfg, greet=not is_overview) + body
        elif isinstance(context, TopToolbar):
            was = (_bar_has_others, _bar_extras)
            web_content.body, _bar_extras = calm_home.bar_extras(web_content.body)
            _bar_has_others = calm_home.bar_has_others(web_content.body)
            if was != (_bar_has_others, _bar_extras) and mw.state == "deckBrowser":
                QTimer.singleShot(0, mw.deckBrowser.refresh)     # the greeting's buttons follow
            web_content.head += calm_home.TOOLBAR_CSS
            gone = mw.state == "deckBrowser" and _calm_fold_bar(cfg)
            tb_blur = calm_home.toolbar_blur(cfg, state=mw.state)
            web_content.body += "<script>%s</script>" % (calm_home.toolbar_state_js(mw.state, gone, blur=tb_blur) + calm_home.TOOLBAR_JS
                                                         + (calm_home.sync_spin_js(*_sync_turn) if _calm_turning() else ""))
        elif isinstance(context, (DeckBrowserBottomBar, OverviewBottomBar)):
            web_content.head += calm_home.BOTTOM_CSS
        else:
            from aqt.reviewer import ReviewerBottomBar
            if isinstance(context, ReviewerBottomBar):
                web_content.head += calm_home.REVIEW_BOTTOM_CSS + calm_home.review_bar_base_css(_rv_base)
    except Exception:
        _log_exc()


# Space on the deck list or a deck's screen starts studying the current deck (as Study does).
# Not while typing, on a focused button (it presses the button) or with the Aether tour open.
SPACE_STUDY_JS = r"""<script>(function () {
  if (window.hmSpaceStudy) return; window.hmSpaceStudy = 1;
  document.addEventListener('keydown', function (e) {
    if (e.key !== ' ' || e.repeat || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.defaultPrevented) return;
    var t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(t.tagName))) return;
    if (document.querySelector('.at-dim, .at-card')) return;
    e.preventDefault();
    pycmd('heatmap:study');
  });
})();</script>"""


def _space_study(web_content, context):
    try:
        from aqt.deckbrowser import DeckBrowser
        from aqt.overview import Overview
        if isinstance(context, (DeckBrowser, Overview)):
            web_content.body += SPACE_STUDY_JS
    except Exception:
        _log_exc()


try: gui_hooks.webview_will_set_content.remove(_space_study)
except Exception: pass
gui_hooks.webview_will_set_content.append(_space_study)


_rv_base = None     # the card's background colour, last seen (the review bar's base under the photo)


def _calm_card_bg(web_content, context):
    """Aether: the review bar's base follows the card's background, so the bar has no band.
    A screen change waits for the first card's colour."""
    try:
        from aqt.reviewer import Reviewer
        if isinstance(context, Reviewer) and calm_home.enabled(get_config()):
            tok = transitions.hold("card colour")
            try:
                web_content.body += calm_home.card_bg_watch(tok)
            except Exception:
                transitions.release("card colour", tok)
                raise
    except Exception:
        _log_exc()


def _calm_rv_base(color, tok=None):
    """The review page sent its card's background colour."""
    global _rv_base
    try:
        if calm_home.enabled(get_config()) and calm_home.review_bar_base_css(color):
            _rv_base = color
            if mw.state == "review":
                mw.bottomWeb.eval(calm_home.review_bar_base_js(color))
    finally:
        transitions.release("card colour", tok)


try: gui_hooks.webview_will_set_content.remove(_calm_card_bg)
except Exception: pass
gui_hooks.webview_will_set_content.append(_calm_card_bg)


def _calm_toolbar_state(new_state, old_state):
    """The top bar isn't redrawn with each screen: mark it, and fold it on the deck list."""
    try:
        notch.check(new_state)
        cfg = get_config()
        if calm_home.enabled(cfg):
            gone = new_state == "deckBrowser" and _calm_fold_bar(cfg)
            tb_blur = calm_home.toolbar_blur(cfg, state=new_state)
            if transitions.active():
                # crossfading: the bar changes at once and its new height is set under the picture
                tb = mw.toolbar.web
                js = calm_home.toolbar_state_js(new_state, gone, instant=True, blur=tb_blur)
                tok = transitions.hold("toolbar")

                def fit(h):
                    try:
                        if h is not None and (int(h) > 0 or gone):
                            tb._onHeight(int(h))
                    finally:
                        transitions.release("toolbar", tok)
                # as Anki's own fit: its page is stretched to the main view's height on resize
                # (for its background image), so that stretch comes off before measuring
                try:
                    tb.evalWithCallback(
                        js + ';document.body&&document.body.style.setProperty("min-height","0px");'
                        'document.documentElement.offsetHeight;',
                        fit,
                    )
                except Exception:
                    transitions.release("toolbar", tok)
                    raise
                return
            mw.toolbar.web.eval(calm_home.toolbar_state_js(new_state, gone, instant=touch.phone(), blur=tb_blur))
            mw.toolbar.web.adjustHeightToFit()
            QTimer.singleShot(320, _calm_toolbar_fit)      # again once the bar's transition has ended
    except Exception:
        _log_exc()


def _calm_toolbar_fit():
    try:
        mw.toolbar.web.adjustHeightToFit()
    except Exception:
        pass


_sync_busy = {"press": False, "col": False, "media": False}
_sync_turn = [0, 0]     # when the Sync icon started turning and when the sync ended (ms; 0: still syncing)


def _calm_syncing() -> bool:
    return any(_sync_busy.values())


def _calm_turning() -> bool:
    """Is the icon turning now, or finishing its last turn?"""
    t0, off = _sync_turn
    return bool(t0) and (not off or time.time() * 1000 < calm_home.spin_end(t0, off) + calm_home.SPIN_OUT)


def _calm_sync_set(part, on):
    """Sync turns from the press until the collection and media are both done (Anki's own spinner
    only shows for the media step)."""
    try:
        was = _calm_syncing()
        _sync_busy[part] = bool(on)
        now = _calm_syncing()
        if was == now:
            return
        ms = int(time.time() * 1000)
        if now:
            t0, off = _sync_turn
            end = calm_home.spin_end(t0, off) if off else 0
            # a second sync right after the first keeps the same turn going, or waits for it to end
            _sync_turn[:] = [t0 if ms < end else max(ms, end + calm_home.SPIN_OUT) if ms < end + calm_home.SPIN_OUT else ms, 0]
            mine = _sync_turn[0]

            def give_up():      # a sync that never reports back stops turning after two minutes
                if _sync_turn == [mine, 0]:
                    for p in _sync_busy:
                        _calm_sync_set(p, False)
            QTimer.singleShot(120000, give_up)
        else:
            _sync_turn[1] = ms
        if not calm_home.enabled(get_config()):
            return
        mw.toolbar.web.eval(calm_home.sync_spin_js(*_sync_turn))
        if mw.state == "deckBrowser":
            _calm_sync_page()
    except Exception:
        _log_exc()


def _calm_sync_page():
    mw.web.eval("window.hmCalmSyncActive && hmCalmSyncActive(%d, %d)" % tuple(_sync_turn))


def _calm_sync_start():
    _calm_sync_set("col", True)


def _calm_sync_done():
    _calm_sync_set("press", False)
    _calm_sync_set("col", False)


def _calm_sync_press(*args, **kwargs):
    """Anki's _sync_collection_and_media, noting when it's called. AnkiHub wraps it to sync first
    with its own window, for seconds, before Anki says that a sync will start."""
    def ended(done):
        def after(*a, **k):
            _calm_sync_set("press", False)
            return done(*a, **k)
        return after
    if callable(kwargs.get("after_sync")):
        kwargs["after_sync"] = ended(kwargs["after_sync"])
    elif args and callable(args[0]):
        args = (ended(args[0]), *args[1:])
    _calm_sync_set("press", True)
    try:
        return type(mw)._sync_collection_and_media(mw, *args, **kwargs)
    except BaseException:
        _calm_sync_set("press", False)
        raise


def _calm_media_sync(running):
    _calm_sync_set("media", running)


def _calm_sync_dot(deck_browser):
    """The deck list's Sync button gets Anki's sync state (blue dot: changes; red: full sync)."""
    try:
        if not _calm_fold_bar():
            return
        from aqt.sync import get_sync_status

        if _calm_turning():         # the deck list was redrawn mid-turn
            _calm_sync_page()

        def done(status):
            try:
                mw.web.eval("window.hmCalmSync && hmCalmSync(%d)" % int(status.required))
            except Exception:
                pass
        get_sync_status(mw, done)
    except Exception:
        _log_exc()


try: gui_hooks.deck_browser_did_render.remove(_calm_sync_dot)
except Exception: pass
gui_hooks.deck_browser_did_render.append(_calm_sync_dot)
for _h, _f in ((gui_hooks.sync_will_start, _calm_sync_start), (gui_hooks.sync_did_finish, _calm_sync_done),
               (gui_hooks.media_sync_did_start_or_stop, _calm_media_sync)):
    try: _h.remove(_f)
    except Exception: pass
    _h.append(_f)
# on the window itself, so it stays outside what other add-ons put around Anki's own, whenever they do
if hasattr(type(mw), "_sync_collection_and_media"):
    mw._sync_collection_and_media = _calm_sync_press


try: gui_hooks.webview_will_set_content.remove(_calm_bars)
except Exception: pass
gui_hooks.webview_will_set_content.append(_calm_bars)
try: gui_hooks.state_did_change.remove(_calm_toolbar_state)
except Exception: pass
gui_hooks.state_did_change.append(_calm_toolbar_state)
notch.setup(get_config, lambda: _bar_has_others)
touch.setup(get_config)


def _note_return_home(new_state, old_state):
    # before the deck list draws, so that drawing knows it's a return (the graph draws on)
    if new_state == "deckBrowser" and old_state != "deckBrowser":
        moments.came_home()
        greetings.came_home()


try: gui_hooks.state_will_change.remove(_note_return_home)
except Exception: pass
gui_hooks.state_will_change.append(_note_return_home)

def render_overview(overview, content):
    with _HomeDark():
        _note_journal_today()
        _render_overview(overview, content)


def _render_overview(overview, content):
    """Render heatmap on the overview screen (before studying a deck)."""
    cfg = get_config()

    # Aether layout: the deck's name, one card (today's ring, the counts, Study), then the heatmap
    _calm_fallback.discard("overview")
    if calm_home.enabled(cfg):
        try:
            if hasattr(time_left, "_ov_cancel"):
                time_left._ov_cancel()
            card = _calm_overview_html(cfg, content.table or "")
            content.table = (calm_home.layer(cfg) + card + lowpower.style(cfg) + session_wrap.html_for_screen(cfg)
                             + (_deck_heatmap_html(cfg) if cfg.get('show_overview_heatmap', True) else ""))
            return
        except Exception:
            _calm_fallback.add("overview")
            _log_exc()      # fall back to the classic screen

    _calm_ov_cancel()
    # Time left goes right under the counts table, above everything appended below.
    try:
        time_left.overview(overview, content)
    except Exception:
        pass

    # Always inject pill styling for the count badges (New / Learning / Due)
    pill_new   = cfg.get('pill_new_color',   '#4a90e2')
    pill_learn = cfg.get('pill_learn_color', '#e74c3c')
    pill_due   = cfg.get('pill_due_color',   '#f1c40f')
    pill_inject = rf"""
<style>
.ov-pill {{
    display: inline-block;
    padding: 3px 10px;
    border-radius: 12px;
    font-size: 13px;
    font-weight: 600;
    min-width: 42px;
    text-align: center;
}}
.ov-pill-dim {{ opacity: 0.15; font-weight: 400; }}
.ov-pill-new {{ color: {pill_new};   background: {pill_new}38;   border: 1px solid {pill_new}80; }}
.ov-pill-lrn {{ color: {pill_learn}; background: {pill_learn}38; border: 1px solid {pill_learn}80; }}
.ov-pill-due {{ color: {pill_due};   background: {pill_due}38;   border: 1px solid {pill_due}80; }}
/* Row labels ("To Review:") stay on one line */
.overview-glass-container td:first-child {{ white-space: nowrap; }}
/* Keep "Study Now" on one line */
#study, .overview-glass-container button {{ white-space: nowrap !important; }}
</style>
<script>
(function() {{
    function applyOvPills() {{
        var bolds = Array.from(document.querySelectorAll('b'));
        var numBolds = bolds.filter(function(b) {{
            return !b.querySelector('.later-count') && /^\s*\d+\s*$/.test(b.innerText);
        }});
        applyLaterPill();
        var types = ['ov-pill-new', 'ov-pill-lrn', 'ov-pill-due'];
        for (var j = 0; j < Math.min(3, numBolds.length); j++) {{
            var b = numBolds[j];
            if (b.querySelector('.ov-pill')) return;
            var val = parseInt(b.innerText.trim(), 10);
            var span = document.createElement('span');
            span.innerText = val;
            span.className = 'ov-pill ' + (val > 0 ? types[j] : 'ov-pill-dim');
            b.innerHTML = '';
            b.appendChild(span);
        }}
    }}
    // Later-button addon adds a 4th row: <b><span class=later-count>N</span></b>
    // followed by "(next one back in about X cards)". Match the other pills.
    function applyLaterPill() {{
        var lc = document.querySelector('span.later-count');
        if (!lc || lc.classList.contains('ov-pill')) return;
        var val = parseInt(lc.innerText.trim(), 10) || 0;
        var c = lc.style.color || '#9b7ede';
        lc.className = 'later-count ov-pill' + (val > 0 ? '' : ' ov-pill-dim');
        if (val > 0) {{
            lc.style.cssText = 'color:' + c + ';background:color-mix(in srgb,' + c + ' 13%,transparent);'
                + 'border:1px solid color-mix(in srgb,' + c + ' 31%,transparent)';
        }}
        // Drop the "(next one back in about X cards)" estimate.
        var b = lc.closest('b');
        var note = b && b.nextElementSibling;
        if (note && note.tagName === 'SPAN') note.remove();
    }}
    applyOvPills();
    setTimeout(applyOvPills, 80);
}})();
</script>"""
    if not cfg.get("deck_count_pills", True):     # Anki's own plain numbers: keep only the layout fixes
        pill_inject = pill_inject[:pill_inject.index("<script>")]
    content.table = (content.table or "") + pill_inject + lowpower.style(cfg)
    # The session you just finished, above the heatmap
    content.table += session_wrap.html_for_screen(cfg)

    if not cfg.get('show_overview_heatmap', True):
        return
    # Append heatmap below the study button and card counts
    content.table = (content.table or "") + _deck_heatmap_html(cfg)


def _cards_today(ids: str = "") -> tuple:
    """(done, waiting): cards answered today with no learning step left today, so they add up
    with the cards left however many steps someone uses; and cards on a step too far ahead for
    Anki to count as left yet (Preferences' learn ahead limit). ids: these decks only."""
    where = f" AND did IN ({ids})" if ids else ""
    day = int(mw.col.sched.day_cutoff)
    done = mw.col.db.scalar("SELECT count() FROM cards WHERE id IN (SELECT cid FROM revlog WHERE id > ? AND type < 4) "
                            "AND queue != 1" + where, (day - 86400) * 1000)
    waiting = mw.col.db.scalar("SELECT count() FROM cards WHERE queue = 1 AND due > ? AND due < ?" + where,
                               int(time.time()) + int(mw.col.get_config("collapseTime", 1200) or 0), day)
    return int(done or 0), int(waiting or 0)


_DECK_COUNT_CACHE = None  # (col_path, ts, {did: count})
_DECK_COUNT_TTL = 60.0 if hasattr(gui_hooks, "operation_did_execute") else 0.0


def _invalidate_deck_counts(*_args, **_kwargs) -> None:
    global _DECK_COUNT_CACHE
    _DECK_COUNT_CACHE = None


def _on_deck_count_op(changes, _handler) -> None:
    """Clear cached deck totals, deck stats, journal check, and overview estimates when collection structure or cards change."""
    if changes is None or any(getattr(changes, k, False) for k in (
        "card", "deck", "study_queues", "notetype", "note", "importer"
    )):
        _invalidate_deck_counts()
        _invalidate_deck_stats()
    if changes is None or any(getattr(changes, k, False) for k in (
        "card", "deck", "deck_config", "study_queues", "note", "importer"
    )):
        _invalidate_journal_today()
    if changes is None or any(getattr(changes, k, False) for k in (
        "card", "deck", "deck_config", "study_queues", "notetype", "importer"
    )):
        _CALM_OV_EST_CACHE.clear()


def _invalidate_render_caches(*_args, **_kwargs) -> None:
    _invalidate_deck_counts()
    _invalidate_deck_stats()
    _invalidate_journal_today()


def _deck_total_cards(deck_ids) -> int:
    """Total card count across deck_ids from a cached GROUP BY did map."""
    global _DECK_COUNT_CACHE
    col = mw.col
    if col is None or col.db is None:
        return 0
    path = getattr(col, "path", None)
    now = time.monotonic()
    if (_DECK_COUNT_CACHE is None or _DECK_COUNT_CACHE[0] != path
            or (now - _DECK_COUNT_CACHE[1]) >= _DECK_COUNT_TTL):
        rows = col.db.all("SELECT did, count() FROM cards GROUP BY did")
        _DECK_COUNT_CACHE = (path, now, {int(did): int(cnt) for did, cnt in (rows or ())})
    counts = _DECK_COUNT_CACHE[2]
    return sum(counts.get(i, 0) for i in {int(d) for d in deck_ids})


for _h, _f in ((getattr(gui_hooks, "operation_did_execute", None), _on_deck_count_op),
               (gui_hooks.sync_did_finish, _invalidate_render_caches),
               (gui_hooks.profile_will_close, _invalidate_render_caches),
               (gui_hooks.profile_did_open, _invalidate_render_caches)):
    if _h is None:
        continue
    try:
        _h.remove(_f)
    except Exception:
        pass
    _h.append(_f)


_CALM_OV_GEN = 0
_CALM_OV_EST_CACHE = {}   # (path, did, counts, cutoff, est_on, desk, model_tok, cal_key) -> (ts, secs)
_CALM_OV_EST_TTL = 60.0
_CALM_OV_EST_MAX = 256
_CALM_OV_PENDING = None   # (gen, path, did, txt, fade)

_CALM_OV_FIN_JS = r"""(function (gen, txt, fade) {
  var el = document.getElementById('hm-ov-fin');
  if (!el) return;
  var g = el.dataset.gen;
  if (g && Number(g) !== gen) return;
  var waiting = el.classList.contains('wait');
  if (txt) {
    if (!waiting && el.textContent === txt && el.style.display !== 'none') return;
    if (fade && waiting) {
      el.style.opacity = '0';
      el.style.transition = 'opacity .16s ease';
    }
    el.textContent = txt;
    el.classList.remove('wait');
    el.style.display = '';
    if (fade && waiting) {
      requestAnimationFrame(function () {
        requestAnimationFrame(function () { el.style.opacity = '1'; });
      });
    }
  } else {
    el.textContent = '';
    el.classList.remove('wait');
    el.style.display = 'none';
  }
})(%d, %s, %s);"""


def _calm_ov_secs_from_est(est):
    if not est:
        return None
    return sum(est[k]["mean"] for k in ("reviews", "new") if est[k]["n"]) or None


def _calm_ov_fallback_secs(left: int, cutoff: int, path: str | None = None):
    if not left:
        return None
    since = (cutoff - 14 * 86400) * 1000
    if path is not None:
        conn = time_left.estimator.connect(path)
        try:
            row = conn.execute("SELECT avg(time) FROM revlog WHERE id > ? AND time > 0", (since,)).fetchone()
            ms = row[0] if row else None
        finally:
            conn.close()
    else:
        ms = mw.col.db.scalar("SELECT avg(time) FROM revlog WHERE id > ? AND time > 0", since)
    return left * ms / 1000 if ms else None


def _calm_ov_cache_put(key, secs) -> None:
    if len(_CALM_OV_EST_CACHE) >= _CALM_OV_EST_MAX:
        _CALM_OV_EST_CACHE.clear()
    _CALM_OV_EST_CACHE[key] = (time.monotonic(), secs)


def _inject_calm_ov_fin(web, gen: int, txt: str, fade: bool) -> None:
    if web is None:
        return
    try:
        web.eval(_CALM_OV_FIN_JS % (int(gen), json.dumps(txt), "true" if fade else "false"))
    except Exception:
        pass


def _calm_ov_cancel() -> None:
    global _CALM_OV_GEN, _CALM_OV_PENDING
    _CALM_OV_GEN += 1
    _CALM_OV_PENDING = None


def _calm_ov_inject_on_load(web) -> None:
    p = _CALM_OV_PENDING
    if p is None or web is not getattr(mw, "web", None) or mw.state != "overview" or _on_congrats(web):
        return
    gen, path, did, txt, fade = p
    if gen != _CALM_OV_GEN or mw.col is None or getattr(mw.col, "path", None) != path:
        return
    try:
        if int(mw.col.decks.current()["id"]) != did:
            return
    except Exception:
        return
    _inject_calm_ov_fin(web, gen, txt, fade)


def _calm_ov_on_state(new_state, old_state) -> None:
    if old_state == "overview" and new_state != "overview":
        _calm_ov_cancel()


def _calm_ov_clear_cache(*_args, **_kwargs) -> None:
    _calm_ov_cancel()
    _CALM_OV_EST_CACHE.clear()


for _h, _f in ((gui_hooks.state_will_change, _calm_ov_on_state),
               (gui_hooks.webview_did_inject_style_into_page, _calm_ov_inject_on_load),
               (gui_hooks.sync_did_finish, _calm_ov_clear_cache),
               (gui_hooks.profile_will_close, _calm_ov_clear_cache),
               (gui_hooks.profile_did_open, _calm_ov_clear_cache)):
    try:
        _h.remove(_f)
    except Exception:
        pass
    _h.append(_f)


def _start_calm_ov_estimate(gen: int, cache_key, path: str, did: int, left: int, cutoff: int,
                            prep, finish_clock: bool, fade: bool, had_cached: bool) -> bool:
    col_ref = mw.col

    def work():
        est = time_left.estimate_run(prep, raise_errors=True)
        s = _calm_ov_secs_from_est(est)
        if not s and path is not None:
            s = _calm_ov_fallback_secs(left, cutoff, path=path)
        return s

    def done(fut) -> None:
        global _CALM_OV_PENDING
        if gen != _CALM_OV_GEN:
            try:
                fut.exception()
            except Exception:
                pass
            return
        ok = True
        try:
            s = fut.result()
        except Exception:
            _log_exc()
            if had_cached:
                return      # transient failure: keep valid stale estimate on screen
            s = None
            ok = False
        if mw.col is None or mw.col is not col_ref or getattr(mw.col, "path", None) != path:
            return
        if ok:
            _calm_ov_cache_put(cache_key, s)
        if mw.state != "overview":
            return
        try:
            if int(mw.col.decks.current()["id"]) != did:
                return
        except Exception:
            return
        txt = calm_home.finish_text(s, finish_clock)
        _CALM_OV_PENDING = (gen, path, did, txt, fade)
        _inject_calm_ov_fin(getattr(mw, "web", None), gen, txt, fade)

    try:
        mw.taskman.run_in_background(work, done, uses_collection=False)
        return True
    except TypeError:
        try:
            mw.taskman.run_in_background(work, done)
            return True
        except Exception:
            _log_exc()
            return False
    except Exception:
        _log_exc()
        return False


def _calm_overview_html(cfg, table: str) -> str:
    _calm_ov_cancel()
    gen = _CALM_OV_GEN
    deck = mw.col.decks.current()
    did = deck["id"]
    counts = list(mw.col.sched.counts())
    deck_ids = get_deck_and_children_ids(did)
    ids = ",".join(str(int(i)) for i in deck_ids)
    done, waiting = _cards_today(ids)
    total = _deck_total_cards(deck_ids)
    left = sum(counts[:3])
    if total == 0 and left > 0:
        _invalidate_deck_counts()
        total = _deck_total_cards(deck_ids)
    finish_clock = not time_left.show_left()
    secs = None
    fin_pending = False
    if left:
        path = getattr(mw.col, "path", None)
        cutoff = int(mw.col.sched.day_cutoff)
        tl_cfg = time_left._conf()
        est_on = bool(tl_cfg.get("time_estimate_enabled"))
        desk = bool(tl_cfg.get("time_desk_time", True))
        def _model_tok():
            return (time_left._ov_model_token() if hasattr(time_left, "_ov_model_token")
                    else getattr(time_left, "_model_gen", id(getattr(time_left, "_model", None))))

        def _cal_key():
            if hasattr(time_left, "_ov_cal_key"):
                return time_left._ov_cal_key()
            src = getattr(time_left, "_calib", None) or getattr(time_left, "_acc", None)
            if not isinstance(src, dict):
                return ("", False)
            res = src.get("result")
            return (str(src.get("key", "")), bool(src.get("calib") or (isinstance(res, dict) and res.get("calib"))))

        cache_key = (path, int(did), tuple(int(x) for x in counts[:3]), cutoff, est_on, desk, _model_tok(), _cal_key())
        cached = _CALM_OV_EST_CACHE.get(cache_key)
        fresh = cached is not None and (time.monotonic() - cached[0]) < _CALM_OV_EST_TTL
        if fresh:
            secs = cached[1]
        elif est_on:
            had_cached = cached is not None
            if had_cached:
                secs = cached[1]
            try:
                prep = time_left.estimate_prep(did, counts)
            except Exception:
                prep = None
            if prep is not None:
                # estimate_prep() may lazily load _model (from startup_cache) and _acc/_calib on first visit.
                cache_key = (path, int(did), tuple(int(x) for x in counts[:3]), cutoff, est_on, desk, _model_tok(), _cal_key())
                fade = bool(brand.motion_ok(lowpower.motion(cfg)))
                started = _start_calm_ov_estimate(gen, cache_key, path, int(did), left, cutoff,
                                                  prep, finish_clock, fade, had_cached)
                if started:
                    fin_pending = not had_cached
                elif not had_cached:
                    secs = _calm_ov_fallback_secs(left, cutoff)
            elif not had_cached:
                secs = _calm_ov_fallback_secs(left, cutoff)
        else:
            secs = _calm_ov_fallback_secs(left, cutoff)
            _calm_ov_cache_put(cache_key, secs)
    m = re.search(r"class=later-count[^>]*>\s*(\d+)", table)
    return calm_home.overview_html(cfg, deck["name"], total, counts, done, secs, finish_clock,
                                   int(m.group(1)) if m else None, waiting,
                                   fin_id="hm-ov-fin", fin_pending=fin_pending, fin_gen=gen)


def _deck_heatmap_html(cfg):
    """The open deck's heatmap (with its subdecks, unless the overview shows all decks)."""
    try:
        current_deck_id = mw.col.decks.current()['id']
        deck_ids = None
        if cfg.get('overview_filter_current_deck', True):
            deck_ids = get_deck_and_children_ids(current_deck_id)
        return _heatmap_html(("overview", current_deck_id), _refresh_overview,
                             deck_ids=deck_ids, is_overview=True)
    except Exception as e:
        import traceback
        return f"<div style='color:red; padding:10px;'>HEATMAP ERROR: {str(e)}<br>{traceback.format_exc()}</div>"


# ──────────────────────────────────────────────────────────────
# Congratulations screen
# ──────────────────────────────────────────────────────────────
# Once a deck is finished, Anki shows its own "Congratulations" page instead of the
# overview, so overview_will_render_content never runs. The deck's heatmap is added to
# that page once it has loaded, under Anki's message.
_CONGRATS_JS = r"""(function (html, own) {
  var old = document.getElementById('hm-congrats'); if (old) old.remove();
  var box = document.createElement('div'); box.id = 'hm-congrats';
  box.innerHTML = html;
  function mount(msg) {
    // after the message's centered column, so it sits under the message, not beside it
    var at = msg && (msg.closest('.col') || msg);
    if (own) document.body.appendChild(box);
    else if (at) at.parentNode.insertBefore(box, at.nextSibling);
    else document.body.appendChild(box);
    // Scripts added through innerHTML don't run: swap each for a fresh copy, in order.
    [].forEach.call(box.querySelectorAll('script'), function (old) {
      if (old.closest('.description')) return;      // a deck's own text: Anki doesn't run scripts in it either
      var s = document.createElement('script');
      [].forEach.call(old.attributes, function (a) { s.setAttribute(a.name, a.value); });
      s.textContent = old.textContent;
      old.parentNode.replaceChild(s, old);
    });
    // Pick up any async session wrap that arrived before .congrats mounted #hm-wrap-slot.
    var p = window.__hmWrapPending;
    if (p) {
      var slot = box.querySelector('#hm-wrap-slot');
      if (slot && !slot.firstChild && (!slot.dataset.hmWrapGen || Number(slot.dataset.hmWrapGen) === p.gen)) {
        window.__hmWrapPending = null;
        slot.innerHTML = p.html;
        var w = slot.querySelector('#hm-wrap');
        if (w && p.fade) {
          w.style.opacity = '0';
          w.style.transition = 'opacity .18s ease';
          requestAnimationFrame(function () {
            requestAnimationFrame(function () { w.style.opacity = '1'; });
          });
        }
      }
    }
  }
  if (own) { mount(null); return; }     // Aether: our own page, Anki's message is hidden
  var msg = document.querySelector('.congrats');
  if (msg) { mount(msg); return; }
  // Anki fills in its message after asking for it: draw the heatmap once it's there,
  // so it's laid out in its final place.
  var done = false;
  var mo = new MutationObserver(function () {
    var m = document.querySelector('.congrats');
    if (m && !done) { done = true; mo.disconnect(); mount(m); }
  });
  mo.observe(document.body, {childList: true, subtree: true});
  setTimeout(function () { if (!done) { done = true; mo.disconnect(); mount(null); } }, 3000);
})(%s, %s);"""

# The congrats page carries Bootstrap's reset (border-box sizing, 1.5 line height, svg
# middle-aligned), which squashes the view buttons. Undo just those inside the box, as the
# overview page has them; :where() keeps it below the heatmap's own rules.
_CONGRATS_CSS = """<style>
#hm-congrats { width: 100%; margin: 24px auto 32px; line-height: normal; }
:where(#hm-congrats), :where(#hm-congrats) *, :where(#hm-congrats) *::before,
:where(#hm-congrats) *::after { box-sizing: content-box; }
:where(#hm-congrats) img, :where(#hm-congrats) svg { vertical-align: baseline; }
</style>"""


def _on_congrats(web) -> bool:
    try:
        return os.path.basename(web.page().url().path()) in ("congrats", "congrats.html")
    except Exception:
        return False


def _calm_finished_html(cfg) -> str:
    """Aether's finished-deck card: today in this deck, and what Anki's page would have said."""
    deck = mw.col.decks.current()
    filtered = bool(deck.get("dyn"))
    ids = get_deck_and_children_ids(deck["id"])
    sql = ",".join(str(int(i)) for i in ids)
    i = mw.col.sched.congratulations_info()
    learn = int(i.learn_remaining) if 0 <= i.secs_until_next_learn < 86400 else 0
    info = {"learn": learn, "learn_due": time.time() + i.secs_until_next_learn,
            "learn_ahead": mw.col.get_config("collapseTime", 1200),
            "new_limit": i.new_remaining, "review_limit": i.review_remaining,
            "can_unbury": i.have_sched_buried or i.have_user_buried, "filtered": filtered, "desc": i.deck_description,
            "buried": int(mw.col.db.scalar(f"SELECT count() FROM cards WHERE did IN ({sql}) AND queue IN (-2, -3)") or 0),
            "tomorrow": None if filtered else int(mw.col.db.scalar(
                f"SELECT count() FROM cards WHERE did IN ({sql}) AND queue IN (2, 3) AND due <= ?",
                int(mw.col.sched.today) + 1) or 0)}
    if not filtered:
        info["done"], info["waiting"] = _cards_today(sql)
    # a filtered deck's cards go back to their own decks once answered: use the session just done
    if session_wrap.is_pending(cfg) and (filtered or not session_wrap.has_today_cache()):
        session_wrap.on_ready(cfg, _refresh_congrats_if_open)
        w = None
    else:
        w = session_wrap.current(cfg) if filtered else session_wrap.today(ids)
    details = ""
    if w and session_wrap.enabled(cfg):
        details = session_wrap.details_html(w, _is_dark_mode(), cfg.get("base_color", "#8e44ad"),
                                            bool(time_left._backdrop()), time_left._glass_opacity())
    return calm_home.finished_html(deck["name"], w, info, details)


def _refresh_congrats_if_open() -> None:
    if mw.state == "overview" and getattr(mw, "web", None) and _on_congrats(mw.web):
        _congrats_heatmap(mw.web)


def _congrats_heatmap(web):
    """Anki's "Congratulations" page just loaded: add the deck's heatmap under it."""
    try:
        if web is not mw.web or mw.state != "overview" or not _on_congrats(web):
            return
        _note_journal_today()           # finishing a deck lands here: today may just have counted
        with _HomeDark():
            cfg = get_config()
            wrap, own = "", False
            if calm_home.enabled(cfg):
                try:
                    dark = _DARK_MARKS_JS % ("true" if _is_dark_mode() else "false")
                    wrap = f"<script>{dark}</script>" + calm_home.layer(cfg) + _calm_finished_html(cfg)
                    own = True
                except Exception:
                    _log_exc()      # fall back to Anki's own message
            if not own:
                wrap = session_wrap.html_for_screen(cfg)
            if not cfg.get('show_overview_heatmap', True) and not wrap:
                transitions.late_ready()
                return
            html = _CONGRATS_CSS + lowpower.style(cfg) + wrap + (
                _deck_heatmap_html(cfg) if cfg.get('show_overview_heatmap', True) else "")
            html += transitions.late_page("#hm-congrats" if own else "#hm-congrats, .congrats")
        web.eval(_CONGRATS_JS % (json.dumps(html), "true" if own else "false"))
    except Exception:
        _log_exc()
        transitions.late_ready()


try: gui_hooks.webview_did_inject_style_into_page.remove(_congrats_heatmap)
except Exception: pass
gui_hooks.webview_did_inject_style_into_page.append(_congrats_heatmap)

try: gui_hooks.overview_will_render_content.remove(render_overview)
except: pass
gui_hooks.overview_will_render_content.append(render_overview)


def _plain_later_button():
    """The Later-button addon gives its reviewer button purple text and a purple
    hover/press fill via an inline <style>. Strip it so the button uses Anki's
    default look, same as Again/Hard/Good/Easy. Wrapped after all addons load so
    it sits on top of Later's own _answerButtons patch."""
    from aqt.reviewer import Reviewer
    orig = Reviewer._answerButtons
    if getattr(orig, "_hm_plain_later", False):
        return

    def _answerButtons(self):
        html = orig(self)
        return re.sub(r"<style>#laterbut\{.*?</style>", "", html, count=1, flags=re.S)

    _answerButtons._hm_plain_later = True
    Reviewer._answerButtons = _answerButtons

try: gui_hooks.main_window_did_init.remove(_plain_later_button)
except: pass
gui_hooks.main_window_did_init.append(_plain_later_button)

from aqt import mw, gui_hooks
from aqt.qt import *
from anki.cards import Card
import re
import sys
import types

# Count pills off: the counts look like Anki's own (its colors, plain text, faint zeros).
PLAIN_COUNTS_CSS = """
        .stat-badge { padding: 0; width: auto; min-width: 0; border-radius: 0; font-size: 14px; font-weight: 400;
                      background: none !important; border: none !important; }
        .badge-new { color: var(--state-new, #3b82f6); }
        .badge-lrn { color: var(--state-learn, #dc2626); }
        .badge-due { color: var(--state-review, #16a34a); }
        .badge-dim { color: var(--fg-faint, #afafaf); opacity: 1; }
        html body.calm .stat-badge.stat-badge.stat-badge { background: none !important; }
        @media (max-width: 520px) { html body.calm .stat-badge.stat-badge.stat-badge { font-size: 15px !important; } }
"""


class ModernBrowserDelegate(QStyledItemDelegate):
    def __init__(self, browser, theme_color="#8e44ad"):
        super().__init__(browser)
        try:
            self._browser = weakref.ref(browser)    # a strong one kept every closed browser in memory
        except TypeError:
            self._browser = lambda: browser
        self.theme_color = theme_color

        # Load color theme from config
        try:
            config = config_file.read(__name__)
            use_custom = config.get("browser_custom_colors", False)

            if use_custom:
                # Use custom colors from config
                self.color_theme = {
                    "bg_primary": config.get("browser_bg_primary", "#1e1e1e"),
                    "bg_secondary": config.get("browser_bg_secondary", "#252525"),
                    "bg_suspended": config.get("browser_bg_suspended", "#3a2f1a"),
                    "bg_buried": config.get("browser_bg_buried", "#1a2a3a"),
                    "bg_marked": config.get("browser_bg_marked", "#3a1a3a"),
                    "text_normal": config.get("browser_text_normal", "#e0e0e0"),
                    "text_suspended": config.get("browser_text_suspended", "#d4af37"),
                    "text_buried": config.get("browser_text_buried", "#6c91b0"),
                    "text_marked": config.get("browser_text_marked", "#c792ea"),
                    "selection": config.get("browser_selection", "#8e44ad"),
                    "flag_1": config.get("browser_flag_1", "#e25555"),
                    "flag_2": config.get("browser_flag_2", "#ff9632"),
                    "flag_3": config.get("browser_flag_3", "#32cd32"),
                    "flag_4": config.get("browser_flag_4", "#56b4e9"),
                    "flag_5": config.get("browser_flag_5", "#ff82ab"),
                    "flag_6": config.get("browser_flag_6", "#009688"),
                    "flag_7": config.get("browser_flag_7", "#7c4dff"),
                }
            else:
                # Use preset theme (default follows Anki's light/dark mode)
                theme_key = _resolve_browser_theme_key(config)
                self.color_theme = BROWSER_THEMES.get(theme_key, BROWSER_THEMES["default"])
        except:
            self.color_theme = BROWSER_THEMES["default"]

        try:
            config = config_file.read(__name__) or {}
        except Exception:
            config = {}
        self.show_state_icons = config.get("browser_state_icons", True)
        self.tag_display = config.get("browser_tag_display", "full")

        # Cloze colors optimized for both dark and suspended backgrounds
        self.cloze_colors = [
            "#3b82f6",  # Bright blue
            "#10b981",  # Emerald
            "#FFB8FA",  # Pink
            "#8b5cf6",  # Purple
            "#ec4899",  # Hot pink
            "#14b8a6",  # Teal
            "#f97316",  # Orange
            "#06b6d4",  # Cyan
        ]

        # Cache for card IDs
        self._card_cache = {}

    @property
    def browser(self):
        return self._browser()

    def _get_card_id_from_index(self, index):
        """Get card ID from index"""
        try:
            row = index.row()
            if hasattr(self.browser, 'table'):
                table = self.browser.table
                if hasattr(table, 'get_card_id'):
                    return table.get_card_id(row)
                if hasattr(table, '_model') and hasattr(table._model, '_items'):
                    items = table._model._items
                    if row < len(items):
                        return items[row]
        except:
            pass
        return None

    def _get_card_state(self, card_id):
        """Get card state: suspended, buried, marked, flag"""
        default_state = {"suspended": False, "buried": False, "marked": False, "flag": 0}
        if card_id is None:
            return default_state

        cache_key = f"state_{card_id}"
        if cache_key in self._card_cache:
            return self._card_cache[cache_key]

        if len(self._card_cache) > 1000:
            self._card_cache.clear()

        try:
            if not mw or not mw.col:
                return default_state
            card = mw.col.get_card(card_id)
            if not card:
                return default_state

            is_marked = False
            try:
                note = card.note()
                if note and hasattr(note, 'has_tag'):
                    is_marked = note.has_tag("marked")
                elif note:
                    is_marked = any(t.lower().startswith("marked") for t in note.tags)
            except:
                pass

            state = {
                "suspended": card.queue == -1,
                "buried": card.queue in (-2, -3),
                "marked": is_marked,
                "flag": card.flags if hasattr(card, 'flags') else 0
            }
            self._card_cache[cache_key] = state
            return state
        except:
            return default_state
    
    def paint(self, painter, option, index):
        """Custom paint with modern dark styling"""
        try:
            self._custom_paint(painter, option, index)
        except Exception:
            # Fallback to default painting if custom paint fails
            super().paint(painter, option, index)

    def _custom_paint(self, painter, option, index):
        """Internal custom paint implementation"""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Get card state
        card_id = self._get_card_id_from_index(index)
        card_state = self._get_card_state(card_id)
        is_suspended = card_state.get("suspended", False)
        is_buried = card_state.get("buried", False)
        is_marked = card_state.get("marked", False)
        flag = card_state.get("flag", 0)
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)

        # Flag colors from theme
        flag_colors = {
            1: self.color_theme.get("flag_1", "#e25555"),
            2: self.color_theme.get("flag_2", "#ff9632"),
            3: self.color_theme.get("flag_3", "#32cd32"),
            4: self.color_theme.get("flag_4", "#56b4e9"),
            5: self.color_theme.get("flag_5", "#ff82ab"),
            6: self.color_theme.get("flag_6", "#009688"),
            7: self.color_theme.get("flag_7", "#7c4dff"),
        }

        # Determine background color based on state priority (using theme colors)
        if is_selected:
            bg_color = QColor(self.color_theme.get("selection", self.theme_color))
        elif flag > 0 and flag in flag_colors:
            # Subtle flag tint
            fc = QColor(flag_colors[flag])
            fc.setAlpha(40)
            bg_color = fc
        elif is_suspended:
            bg_color = QColor(self.color_theme.get("bg_suspended", "#3a2f1a"))
        elif is_buried:
            bg_color = QColor(self.color_theme.get("bg_buried", "#1a2a3a"))
        elif is_marked:
            bg_color = QColor(self.color_theme.get("bg_marked", "#3a1a3a"))
        else:
            # Subtle alternating rows
            if index.row() % 2 == 0:
                bg_color = QColor(self.color_theme.get("bg_primary", "#1e1e1e"))
            else:
                bg_color = QColor(self.color_theme.get("bg_secondary", "#252525"))

        # Paint background
        rect = QRectF(option.rect)
        rect.adjust(2, 1, -2, -1)
        painter.fillRect(rect, bg_color)

        # Draw state icon in first column. Its slot is kept on every row (symbol or not),
        # so the text (and the tag dots) start in the same place down the column.
        icon_offset = 0
        if index.column() == 0 and self.show_state_icons:
            icon_offset = 24
            icon_size = 14
            icon_x = rect.x() + 8
            icon_y = rect.y() + (rect.height() - icon_size) / 2

            if is_suspended:
                # Pause bars (‖). Drawn in the suspended color even on flagged rows,
                # where the flag tint replaces the suspended background and text
                # color — the bars are then the only sign the card is suspended.
                bar_color = QColor(self.color_theme.get("text_suspended", "#d4af37"))
                if is_selected:
                    bar_color = QColor("#ffffff")
                painter.setBrush(bar_color)
                painter.setPen(Qt.PenStyle.NoPen)
                bar_w, bar_h = 3, 11
                bar_y = icon_y + (icon_size - bar_h) / 2
                painter.drawRoundedRect(QRectF(icon_x + 3, bar_y, bar_w, bar_h), 1, 1)
                painter.drawRoundedRect(QRectF(icon_x + 8, bar_y, bar_w, bar_h), 1, 1)
                icon_offset = 24
            elif is_buried:
                # Draw a buried indicator (blue circle)
                painter.setBrush(QColor(self.color_theme.get("text_buried", "#6c91b0")))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(icon_x + icon_size/2, icon_y + icon_size/2), 5, 5)
                icon_offset = 24
            elif is_marked:
                # Draw a star icon for marked cards
                marked_color = QColor(self.color_theme.get("text_marked", "#c792ea"))
                painter.setBrush(marked_color)
                painter.setPen(Qt.PenStyle.NoPen)
                cx, cy = icon_x + icon_size/2, icon_y + icon_size/2
                if QPolygonF:
                    # Draw a 5-point star
                    outer_r, inner_r = 7, 3
                    points = []
                    for i in range(10):
                        angle = math.pi/2 + i * math.pi/5
                        r = outer_r if i % 2 == 0 else inner_r
                        points.append(QPointF(cx + r * math.cos(angle), cy - r * math.sin(angle)))
                    painter.drawPolygon(QPolygonF(points))
                else:
                    # Fallback: draw a simple diamond
                    painter.drawEllipse(QPointF(cx, cy), 6, 6)
                icon_offset = 24

        # Tag color dots: tag_colors.py hands the first column's colors over (None = off)
        dot_cols = index.data(tag_colors.ROLE)
        if isinstance(dot_cols, list):
            tag_colors.draw_dots(painter, rect.x() + 10 + icon_offset, rect, dot_cols, _is_dark_mode())
            icon_offset += tag_colors.DOTS_W + 2

        # Process text with cloze styling
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if text:
            text = str(text)
            text = self._clean_text(text)
            if self.tag_display != "full" and self._column_key(index) == "noteTags":
                text = self._format_tags(text)

            # Determine text color based on state (using theme colors)
            if is_selected:
                text_color = QColor(themes.readable_text(self.color_theme.get("selection", self.theme_color)))
            elif flag > 0 and flag in flag_colors:
                text_color = QColor(flag_colors[flag])
            elif is_suspended:
                text_color = QColor(self.color_theme.get("text_suspended", "#d4af37"))
            elif is_buried:
                text_color = QColor(self.color_theme.get("text_buried", "#6c91b0"))
            elif is_marked:
                text_color = QColor(self.color_theme.get("text_marked", "#c792ea"))
            else:
                text_color = QColor(self.color_theme.get("text_normal", "#e0e0e0"))
            
            text_x = rect.x() + icon_offset + 12
            text_width = rect.width() - icon_offset - 24
            text_y = rect.y() + (rect.height() - option.fontMetrics.height()) / 2

            if "{{c" in text:
                self._paint_text_with_clozes(painter, text, text_x, text_y, text_width, 
                                            option, text_color, is_selected, is_suspended)
            else:
                painter.setPen(text_color)
                painter.setFont(option.font)
                plain_text = re.sub(r'<[^>]+>', '', text)
                elided_text = option.fontMetrics.elidedText(
                    plain_text, 
                    Qt.TextElideMode.ElideRight, 
                    int(text_width)
                )
                # Center text vertically properly
                text_rect = QRectF(text_x, rect.y(), text_width, rect.height())
                painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_text)
        
        painter.restore()
    
    def _column_key(self, index):
        """Browser column key ('noteTags', 'deck', ...) for this cell, or None"""
        try:
            return self.browser.table._state.column_key_at(index.column())
        except Exception:
            return None

    def _format_tags(self, text):
        """Shorten hierarchical tags: last part only ('leaf') or '::' shown as ' › '"""
        tags = text.split()
        if self.tag_display == "leaf":
            seen, out = set(), []
            for t in tags:
                leaf = t.rstrip(":").split("::")[-1] or t
                if leaf not in seen:
                    seen.add(leaf)
                    out.append(leaf)
            return "  ".join(out)
        if self.tag_display == "arrows":
            return "   ".join(t.replace("::", " › ") for t in tags)
        return text

    def _clean_text(self, text):
        """Clean HTML and formatting from text"""
        text = text.replace("&nbsp;", " ")
        text = re.sub(r'<br\s*/?>', ' ', text, flags=re.IGNORECASE)
        text = re.sub(r'<div[^>]*>', ' ', text, flags=re.IGNORECASE)
        text = re.sub(r'</div>', '', text, flags=re.IGNORECASE)
        text = re.sub(r'<p[^>]*>', ' ', text, flags=re.IGNORECASE)
        text = re.sub(r'</p>', '', text, flags=re.IGNORECASE)
        text = ' '.join(text.split())
        return text
    
    def _paint_text_with_clozes(self, painter, text, x, y, max_width, option, base_color, is_selected, is_suspended):
        """Paint text with minimal styled clozes"""
        # Parse clozes and regular text
        parts = []
        last_end = 0
        
        for match in re.finditer(r'\{\{c(\d+)::(.*?)(?:::.*?)?\}\}', text):
            # Add text before cloze
            if match.start() > last_end:
                before_text = text[last_end:match.start()]
                before_text = re.sub(r'<[^>]+>', '', before_text)
                parts.append(('text', before_text))
            
            # Add cloze
            cloze_num = int(match.group(1))
            cloze_content = match.group(2)
            cloze_content = re.sub(r'<[^>]+>', '', cloze_content)
            parts.append(('cloze', cloze_content, cloze_num))
            
            last_end = match.end()
        
        # Add remaining text
        if last_end < len(text):
            after_text = text[last_end:]
            after_text = re.sub(r'<[^>]+>', '', after_text)
            parts.append(('text', after_text))
        
        # Draw parts
        current_x = x
        font = option.font
        metrics = QFontMetrics(font)
        line_height = metrics.height()
        baseline_y = y + metrics.ascent()
        
        for part in parts:
            if current_x >= x + max_width:
                break
            
            if part[0] == 'text':
                # Regular text
                painter.setFont(font)
                painter.setPen(base_color)
                
                text_content = part[1]
                text_width = metrics.horizontalAdvance(text_content)
                
                if current_x + text_width > x + max_width:
                    # Truncate
                    available = x + max_width - current_x
                    text_content = metrics.elidedText(text_content, Qt.TextElideMode.ElideRight, int(available))
                    text_width = available
                
                painter.drawText(QPointF(current_x, baseline_y), text_content)
                current_x += text_width
                
            elif part[0] == 'cloze':
                # Minimal cloze styling - just colored text with subtle background
                cloze_text = part[1]
                cloze_num = part[2]
                
                painter.setFont(font)
                
                # Choose color based on cloze number
                color_idx = (cloze_num - 1) % len(self.cloze_colors)
                cloze_color = QColor(self.cloze_colors[color_idx])
                
                # Measure text
                text_width = metrics.horizontalAdvance(cloze_text)
                
                if current_x + text_width > x + max_width:
                    # Truncate if needed
                    available = x + max_width - current_x
                    cloze_text = metrics.elidedText(cloze_text, Qt.TextElideMode.ElideRight, int(available))
                    text_width = available
                
                # Draw very subtle background highlight with slight padding
                padding = 4
                bg_rect = QRectF(current_x - padding, y - 1, text_width + padding * 2, line_height + 2)
                
                # Adjust background based on selection state
                if is_selected:
                    # On selected background, use darker tinted background
                    bg_color = QColor(cloze_color)
                    bg_color.setAlpha(50)  # More visible on selection
                else:
                    bg_color = QColor(cloze_color)
                    bg_color.setAlpha(30)  # Very subtle
                
                painter.setBrush(bg_color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(bg_rect, 3, 3)
                
                # Draw colored text - MUCH brighter on selected rows
                if is_selected:
                    # white or dark, whichever reads on the selection color
                    text_color = QColor(themes.readable_text(self.color_theme.get("selection", self.theme_color)))
                elif QColor(self.color_theme.get("bg_primary", "#1e1e1e")).lightnessF() > 0.5:
                    # light theme: a deeper shade, or pale clozes vanish on light rows
                    text_color = cloze_color.darker(135)
                else:
                    # Use bright color for unselected
                    text_color = cloze_color.lighter(120)
                
                painter.setPen(text_color)
                painter.drawText(QPointF(current_x, baseline_y), cloze_text)
                
                current_x += text_width + 4  # Small spacing after cloze
        
        # Add ellipsis if text was cut off
        if parts and last_end > 0 and current_x >= x + max_width - 20:
            painter.setFont(font)
            painter.setPen(base_color)
            painter.drawText(QPointF(x + max_width - 20, baseline_y), "...")


class BrowserEnhancer:
    """Main enhancer class"""
    
    def __init__(self):
        self._views = []        # weak references to the open browsers' card lists
        gui_hooks.browser_will_show.append(self.on_browser_will_show)
        # once each, for every browser: one per window opened kept them all in memory
        gui_hooks.state_did_change.append(self._redraw)
        if hasattr(gui_hooks, "browser_did_search"):
            gui_hooks.browser_did_search.append(self._redraw)
    
    def on_browser_will_show(self, browser):
        self.install_enhancements(browser)
    
    def _redraw(self, *_args):
        """Card states may have changed (a review, a search, a mark): read them again."""
        for ref in list(self._views):
            view = ref()
            try:
                if view is None:
                    raise RuntimeError
                self._refresh_view(view)
            except RuntimeError:        # closed
                self._views.remove(ref)
            except Exception:
                pass

    @staticmethod
    def _refresh_view(view):
        cache = getattr(view.itemDelegate(), "_card_cache", None)
        if cache is not None:
            cache.clear()
        view.viewport().update()

    def install_enhancements(self, browser, force=False):
        if getattr(browser, "_hm_look", False) and not force:
            return

        try:
            config = config_file.read(__name__)
            if not config.get('enable_browser_theme', True):
                return
        except:
            pass

        browser._hm_look = True
        theme_color = self._get_theme_color()

        self._apply_styles(browser, theme_color)
        self._install_table_delegate(browser, theme_color, force=force)
    
    def _get_theme_color(self):
        try:
            return get_config().get('base_color', '#8e44ad')      # the heatmap theme's, if one is chosen
        except:
            return '#8e44ad'
    
    def _get_arrow_paths(self, color):
        """Create SVG arrow and indentation guide files, return their paths for stylesheet use"""
        # Use addon directory for arrow files (persistent)
        addon_dir = os.path.dirname(__file__)
        arrows_dir = os.path.join(addon_dir, ".arrows")
        os.makedirs(arrows_dir, exist_ok=True)

        # Create a color-safe filename
        color_safe = color.replace("#", "").lower()

        closed_path = os.path.join(arrows_dir, f"arrow_closed_{color_safe}.svg")
        open_path = os.path.join(arrows_dir, f"arrow_open_{color_safe}.svg")
        vline_path = os.path.join(arrows_dir, f"vline_{color_safe}.svg")
        branch_more_path = os.path.join(arrows_dir, f"branch_more_{color_safe}.svg")
        branch_end_path = os.path.join(arrows_dir, f"branch_end_{color_safe}.svg")

        # SVG for right-pointing arrow (closed)
        closed_svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">
            <path fill="{color}" d="M4 2l4 4-4 4z"/>
        </svg>'''

        # SVG for down-pointing arrow (open)
        open_svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">
            <path fill="{color}" d="M2 4l4 4 4-4z"/>
        </svg>'''

        # Indentation guide SVGs - subtle lines for tree structure
        vline_svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="16" height="24">
            <line x1="8" y1="0" x2="8" y2="24" stroke="{color}" stroke-width="1" opacity="0.2"/>
        </svg>'''

        branch_more_svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="16" height="24">
            <line x1="8" y1="0" x2="8" y2="24" stroke="{color}" stroke-width="1" opacity="0.2"/>
            <line x1="8" y1="12" x2="16" y2="12" stroke="{color}" stroke-width="1" opacity="0.2"/>
        </svg>'''

        branch_end_svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="16" height="24">
            <line x1="8" y1="0" x2="8" y2="12" stroke="{color}" stroke-width="1" opacity="0.2"/>
            <line x1="8" y1="12" x2="16" y2="12" stroke="{color}" stroke-width="1" opacity="0.2"/>
        </svg>'''

        # Write files
        with open(closed_path, 'w') as f:
            f.write(closed_svg)
        with open(open_path, 'w') as f:
            f.write(open_svg)
        with open(vline_path, 'w') as f:
            f.write(vline_svg)
        with open(branch_more_path, 'w') as f:
            f.write(branch_more_svg)
        with open(branch_end_path, 'w') as f:
            f.write(branch_end_svg)

        # These go into Qt stylesheet url("...") strings, where a backslash starts a
        # CSS escape: on Windows "C:\Users\...\AppData" became garbage ("\A" is a
        # newline), Qt dropped every arrow/guide rule, and the tree lost its
        # expand arrows. Qt accepts forward slashes on every platform.
        return tuple(p.replace("\\", "/") for p in
                     (closed_path, open_path, vline_path, branch_more_path, branch_end_path))

    def _apply_styles(self, browser, theme_color):
        """Apply modern dark mode styles using selected theme"""

        # Get color theme from config
        try:
            config = config_file.read(__name__)
            use_custom = config.get("browser_custom_colors", False)

            if use_custom:
                # Use custom colors
                color_theme = {
                    "bg_primary": config.get("browser_bg_primary", "#1e1e1e"),
                    "bg_secondary": config.get("browser_bg_secondary", "#252525"),
                    "text_normal": config.get("browser_text_normal", "#e0e0e0"),
                    "selection": config.get("browser_selection", "#8e44ad"),
                }
            else:
                # Use preset theme (default follows Anki's light/dark mode)
                theme_key = _resolve_browser_theme_key(config)
                color_theme = BROWSER_THEMES.get(theme_key, BROWSER_THEMES["default"])
        except:
            color_theme = BROWSER_THEMES["default"]

        bg_primary = color_theme.get("bg_primary", "#1e1e1e")
        bg_secondary = color_theme.get("bg_secondary", "#252525")
        text_normal = color_theme.get("text_normal", "#e0e0e0")
        selection = color_theme.get("selection", theme_color)
        # Scroll handles: mixed from the text color so they show on every theme
        # (bg_secondary is often almost the background itself, e.g. Ayu Dark)
        try:
            scroll_handle = blend_colors(bg_primary, text_normal, 0.35)
            scroll_hover = blend_colors(bg_primary, text_normal, 0.5)
        except Exception:
            scroll_handle, scroll_hover = bg_secondary, selection

        # Third-party toolbars (e.g. Fastbar) color their icons for Anki's own
        # light/dark mode, not for this addon's theme. If the chosen theme's
        # brightness disagrees with Anki's mode (light theme while Anki is dark,
        # or vice versa), painting the toolbar with the theme background makes
        # those icons invisible (white-on-white / black-on-black). In that case
        # keep toolbars colored for Anki's mode so foreign icons stay legible.
        def _is_light_color(hex_c):
            try:
                r, g, b = hex_to_rgb(hex_c)
                return (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.5
            except Exception:
                return False
        anki_dark = _is_dark_mode()
        theme_dark = not _is_light_color(bg_primary)
        if theme_dark == anki_dark:
            toolbar_bg, toolbar_fg, toolbar_hover = bg_primary, text_normal, bg_secondary
        elif anki_dark:
            toolbar_bg, toolbar_fg, toolbar_hover = "#2c2c2c", "#e0e0e0", "#3d3d3d"
        else:
            toolbar_bg, toolbar_fg, toolbar_hover = "#f2f2f2", "#202020", "#e2e2e2"

        # Get arrow and indentation guide image paths for tree view
        arrow_closed, arrow_open, guide_vline, guide_branch_more, guide_branch_end = self._get_arrow_paths(text_normal)

        # Get row spacing setting
        try:
            row_spacing = config.get("browser_row_spacing", "comfortable")
        except:
            row_spacing = "comfortable"

        # Padding values based on spacing
        spacing_values = {
            "comfortable": ("10px 12px", "10px 12px"),  # (item_padding, header_padding)
            "compact": ("6px 10px", "8px 10px"),
            "tight": ("3px 8px", "6px 8px"),
        }
        item_padding, header_padding = spacing_values.get(row_spacing, spacing_values["comfortable"])

        stylesheet = f"""
        /* ===== MAIN BROWSER WINDOW ===== */
        QMainWindow {{
            background-color: {bg_primary};
        }}

        /* ===== SIDEBAR TREE VIEW ===== */
        QTreeView {{
            font-size: 13px;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background-color: {bg_primary};
            alternate-background-color: {bg_primary};
            color: {text_normal};
            border: none;
            outline: none;
            padding: 8px 4px;
        }}

        QTreeView::item {{
            padding: 5px 8px;
            border: none;
            border-radius: 4px;
            margin: 0px 4px;
            background-color: transparent;
            color: {text_normal};
        }}

        QTreeView::item:hover {{
            background-color: {bg_secondary};
            color: {text_normal};
        }}

        QTreeView::item:selected {{
            background-color: {selection};
            color: white;
        }}

        QTreeView::item:selected:hover {{
            background-color: {selection};
            color: white;
        }}

        /* Branch indicators - fix selection boxes and show arrows */
        QTreeView::branch {{
            background: transparent;
        }}

        QTreeView::branch:selected,
        QTreeView::branch:hover,
        QTreeView::branch:selected:hover {{
            background: transparent;
        }}

        /* Arrow indicators for expandable items */
        QTreeView::branch:has-children:!has-siblings:closed,
        QTreeView::branch:closed:has-children:has-siblings {{
            image: url("{arrow_closed}");
        }}

        QTreeView::branch:open:has-children:!has-siblings,
        QTreeView::branch:open:has-children:has-siblings {{
            image: url("{arrow_open}");
        }}

        /* Indentation guides - subtle vertical lines for tree structure */
        QTreeView::branch:has-siblings:!adjoins-item {{
            border-image: url("{guide_vline}") 0;
        }}
        QTreeView::branch:has-siblings:adjoins-item {{
            border-image: url("{guide_branch_more}") 0;
        }}
        QTreeView::branch:!has-siblings:adjoins-item {{
            border-image: url("{guide_branch_end}") 0;
        }}

        /* ===== CARD TABLE ===== */
        QTableView {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            font-size: 13px;
            background-color: {bg_primary};
            color: {text_normal};
            selection-background-color: {selection};
            gridline-color: transparent;
            border: none;
            outline: none;
            show-decoration-selected: 0;
        }}
        
        QTableView::item {{
            padding: {item_padding};
            border: none;
        }}

        QTableView::item:selected {{
            background-color: {selection};
            color: white;
        }}

        /* ===== TABLE HEADERS ===== */
        QHeaderView {{
            background-color: {bg_primary};
            border: none;
        }}

        QHeaderView::section {{
            background-color: {bg_primary};
            border: none;
            border-bottom: 2px solid {selection};
            padding: {header_padding};
            font-weight: 600;
            font-size: 11px;
            text-transform: uppercase;
            letter-spacing: 0.8px;
            color: {text_normal};
            opacity: 0.7;
        }}

        QHeaderView::section:hover {{
            background-color: {bg_secondary};
            color: {selection};
        }}

        /* ===== SCROLLBARS ===== */
        QScrollBar:vertical {{
            background-color: {bg_primary};
            width: 12px;
            border: none;
        }}

        QScrollBar::handle:vertical {{
            background-color: {scroll_handle};
            border-radius: 6px;
            min-height: 30px;
        }}

        QScrollBar::handle:vertical:hover {{
            background-color: {scroll_hover};
        }}

        QScrollBar:horizontal {{
            background-color: {bg_primary};
            height: 12px;
            border: none;
        }}

        QScrollBar::handle:horizontal {{
            background-color: {scroll_handle};
            border-radius: 6px;
            min-width: 30px;
        }}

        QScrollBar::handle:horizontal:hover {{
            background-color: {scroll_hover};
        }}

        QScrollBar::add-line, QScrollBar::sub-line {{
            border: none;
            background: none;
        }}

        /* ===== SEARCH BAR & INPUT FIELDS ===== */
        QLineEdit {{
            background-color: {bg_secondary};
            color: {text_normal};
            border: 1px solid {bg_secondary};
            border-radius: 6px;
            padding: 8px 12px;
            font-size: 13px;
            selection-background-color: {selection};
        }}

        QLineEdit:focus {{
            border: 1px solid {selection};
        }}

        /* Inline editor for renaming tags/decks in sidebar */
        QTreeView QLineEdit {{
            padding: 2px 4px;
            border-radius: 3px;
            margin: 0px;
        }}

        /* ===== COMBO BOXES ===== */
        QComboBox {{
            background-color: {bg_secondary};
            color: {text_normal};
            border: 1px solid {bg_secondary};
            border-radius: 6px;
            padding: 6px 12px;
            font-size: 13px;
        }}

        QComboBox:hover {{
            border: 1px solid {selection};
        }}

        QComboBox::drop-down {{
            border: none;
            padding-right: 8px;
        }}

        QComboBox QAbstractItemView {{
            background-color: {bg_secondary};
            color: {text_normal};
            selection-background-color: {selection};
            selection-color: white;
            border: 1px solid {bg_secondary};
            border-radius: 6px;
        }}

        /* ===== SPLITTER ===== */
        QSplitter::handle {{
            background-color: {bg_secondary};
        }}

        QSplitter::handle:horizontal {{
            width: 2px;
        }}

        QSplitter::handle:vertical {{
            height: 2px;
        }}

        /* ===== TOOL BUTTONS ===== */
        QToolButton {{
            background-color: transparent;
            color: {text_normal};
            border: none;
            border-radius: 4px;
            padding: 6px;
        }}

        QToolButton:hover {{
            background-color: {bg_secondary};
        }}

        QToolButton:pressed {{
            background-color: {selection};
        }}

        /* ===== MENU BAR ===== */
        QMenuBar {{
            background-color: {bg_primary};
            color: {text_normal};
            border: none;
        }}

        QMenuBar::item {{
            background-color: transparent;
            color: {text_normal};
            padding: 6px 12px;
        }}

        QMenuBar::item:selected {{
            background-color: {bg_secondary};
        }}

        /* ===== MENUS ===== */
        QMenu {{
            background-color: {bg_secondary};
            color: {text_normal};
            border: 1px solid {bg_primary};
            border-radius: 6px;
            padding: 4px;
        }}

        QMenu::item {{
            padding: 6px 24px;
            border-radius: 4px;
        }}

        QMenu::item:selected {{
            background-color: {selection};
            color: white;
        }}

        QMenu::separator {{
            height: 1px;
            background-color: {bg_primary};
            margin: 4px 8px;
        }}

        /* ===== STATUS BAR ===== */
        QStatusBar {{
            background-color: {bg_primary};
            color: {text_normal};
            border-top: 1px solid {bg_secondary};
        }}

        /* ===== PUSH BUTTONS ===== */
        QPushButton {{
            background-color: {bg_secondary};
            color: {text_normal};
            border: none;
            border-radius: 6px;
            padding: 8px 16px;
            font-size: 13px;
        }}

        QPushButton:hover {{
            background-color: {selection};
            color: white;
        }}

        QPushButton:pressed {{
            background-color: {selection};
        }}

        /* ===== LABELS ===== */
        QLabel {{
            color: {text_normal};
        }}

        /* ===== FRAME & WIDGET BACKGROUNDS ===== */
        QFrame {{
            background-color: {bg_primary};
            border: none;
        }}

        QWidget {{
            background-color: {bg_primary};
            color: {text_normal};
        }}

        /* ===== TOOLBARS (third-party addons like Fastbar) =====
           Placed after the QWidget rule so it wins; colored for whichever
           mode the toolbar icons were drawn for (see toolbar_bg above). */
        QToolBar {{
            background-color: {toolbar_bg};
            border: none;
            spacing: 2px;
        }}
        QToolBar QToolButton {{
            background-color: transparent;
            color: {toolbar_fg};
            border: none;
            border-radius: 4px;
            padding: 6px;
        }}
        QToolBar QToolButton:hover {{
            background-color: {toolbar_hover};
        }}
        QToolBar QToolButton:pressed {{
            background-color: {toolbar_hover};
        }}

        /* ===== TAB WIDGET ===== */
        QTabWidget::pane {{
            background-color: {bg_primary};
            border: none;
        }}

        QTabBar::tab {{
            background-color: {bg_secondary};
            color: {text_normal};
            padding: 8px 16px;
            border: none;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            margin-right: 2px;
        }}

        QTabBar::tab:selected {{
            background-color: {selection};
            color: white;
        }}

        QTabBar::tab:hover:!selected {{
            background-color: {bg_primary};
        }}

        /* ===== CHECKBOXES ===== */
        QCheckBox {{
            color: {text_normal};
            spacing: 8px;
        }}

        QCheckBox::indicator {{
            width: 18px;
            height: 18px;
            border-radius: 4px;
            border: 2px solid {bg_secondary};
            background-color: {bg_primary};
        }}

        QCheckBox::indicator:checked {{
            background-color: {selection};
            border-color: {selection};
        }}

        QCheckBox::indicator:hover {{
            border-color: {selection};
        }}

        /* ===== RADIO BUTTONS ===== */
        QRadioButton {{
            color: {text_normal};
            spacing: 8px;
        }}

        QRadioButton::indicator {{
            width: 18px;
            height: 18px;
            border-radius: 9px;
            border: 2px solid {bg_secondary};
            background-color: {bg_primary};
        }}

        QRadioButton::indicator:checked {{
            background-color: {selection};
            border-color: {selection};
        }}

        /* ===== SPIN BOX ===== */
        QSpinBox, QDoubleSpinBox {{
            background-color: {bg_secondary};
            color: {text_normal};
            border: 1px solid {bg_secondary};
            border-radius: 6px;
            padding: 6px 8px;
        }}

        QSpinBox:focus, QDoubleSpinBox:focus {{
            border-color: {selection};
        }}

        /* ===== GROUP BOX ===== */
        QGroupBox {{
            background-color: {bg_primary};
            color: {text_normal};
            border: 1px solid {bg_secondary};
            border-radius: 6px;
            margin-top: 12px;
            padding-top: 8px;
        }}

        QGroupBox::title {{
            color: {text_normal};
            subcontrol-origin: margin;
            subcontrol-position: top left;
            padding: 0 8px;
            background-color: {bg_primary};
        }}

        /* ===== TOOLTIPS ===== */
        QToolTip {{
            background-color: {bg_secondary};
            color: {text_normal};
            border: 1px solid {selection};
            border-radius: 4px;
            padding: 4px 8px;
        }}

        /* ===== PROGRESS BAR ===== */
        QProgressBar {{
            background-color: {bg_secondary};
            border: none;
            border-radius: 4px;
            text-align: center;
            color: {text_normal};
        }}

        QProgressBar::chunk {{
            background-color: {selection};
            border-radius: 4px;
        }}

        /* ===== TEXT EDITORS (Popup Editor) ===== */
        QTextEdit, QPlainTextEdit {{
            background-color: {bg_primary};
            color: {text_normal};
            border: 1px solid {bg_secondary};
            border-radius: 6px;
            padding: 8px;
            selection-background-color: {selection};
            selection-color: white;
        }}

        QTextEdit:focus, QPlainTextEdit:focus {{
            border-color: {selection};
        }}

        /* ===== WEB VIEW (Editor Content) ===== */
        QWebEngineView {{
            background-color: {bg_primary};
        }}

        /* ===== DOCK WIDGETS ===== */
        QDockWidget {{
            background-color: {bg_primary};
            color: {text_normal};
            titlebar-close-icon: none;
            titlebar-normal-icon: none;
        }}

        QDockWidget::title {{
            background-color: {bg_secondary};
            color: {text_normal};
            padding: 8px;
            border: none;
        }}

        /* ===== STACKED WIDGET ===== */
        QStackedWidget {{
            background-color: {bg_primary};
        }}

        /* ===== DIALOG BACKGROUNDS ===== */
        QDialog {{
            background-color: {bg_primary};
            color: {text_normal};
        }}
        """
        
        browser.setStyleSheet(stylesheet)
        
        # Fix tree view - minimal indentation for narrow sidebars
        try:
            sidebar = None
            if hasattr(browser, 'sidebarTree'):
                sidebar = browser.sidebarTree
            elif hasattr(browser, 'sidebar') and hasattr(browser.sidebar, 'tree'):
                sidebar = browser.sidebar.tree
            
            if sidebar:
                # Set indentation for arrows to show properly
                sidebar.setRootIsDecorated(True)
                sidebar.setIndentation(16)  # Need enough space for arrow indicators
                sidebar.setWordWrap(True)  # Allow text wrapping for long names
                sidebar.setTextElideMode(Qt.TextElideMode.ElideMiddle)  # Show start and end of long names

                # Apply direct sidebar styling for consistency
                sidebar_style = f"""
                QTreeView {{
                    background-color: {bg_primary};
                    alternate-background-color: {bg_primary};
                    color: {text_normal};
                    border: none;
                    outline: none;
                }}
                QTreeView::item {{
                    background-color: transparent;
                    color: {text_normal};
                    padding: 5px 8px;
                    border-radius: 4px;
                    margin: 0px 4px;
                }}
                QTreeView::item:hover {{
                    background-color: {bg_secondary};
                }}
                QTreeView::item:selected {{
                    background-color: {selection};
                    color: white;
                }}
                QTreeView::branch {{
                    background: transparent;
                }}
                QTreeView::branch:selected,
                QTreeView::branch:hover {{
                    background: transparent;
                }}
                QTreeView::branch:has-children:!has-siblings:closed,
                QTreeView::branch:closed:has-children:has-siblings {{
                    image: url("{arrow_closed}");
                }}
                QTreeView::branch:open:has-children:!has-siblings,
                QTreeView::branch:open:has-children:has-siblings {{
                    image: url("{arrow_open}");
                }}
                QTreeView::branch:has-siblings:!adjoins-item {{
                    border-image: url("{guide_vline}") 0;
                }}
                QTreeView::branch:has-siblings:adjoins-item {{
                    border-image: url("{guide_branch_more}") 0;
                }}
                QTreeView::branch:!has-siblings:adjoins-item {{
                    border-image: url("{guide_branch_end}") 0;
                }}
                QScrollBar:vertical {{
                    background-color: {bg_primary};
                    width: 10px;
                }}
                QScrollBar::handle:vertical {{
                    background-color: {scroll_handle};
                    border-radius: 5px;
                    min-height: 20px;
                }}
                QScrollBar::handle:vertical:hover {{
                    background-color: {scroll_hover};
                }}
                QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                    border: none;
                    background: none;
                    height: 0px;
                }}
                QTreeView QLineEdit {{
                    padding: 2px 4px;
                    border-radius: 3px;
                    margin: 0px;
                    background-color: {bg_secondary};
                    color: {text_normal};
                    border: 1px solid {selection};
                }}
                """
                sidebar.setStyleSheet(sidebar_style)
        except:
            pass
    
    def _install_table_delegate(self, browser, theme_color, force=False):
        """Install the custom delegate"""

        table_view = None
        try:
            if hasattr(browser, 'table') and hasattr(browser.table, '_view'):
                table_view = browser.table._view
            elif hasattr(browser, 'form') and hasattr(browser.form, 'tableView'):
                table_view = browser.form.tableView
        except:
            pass

        if not table_view:
            return

        current_delegate = table_view.itemDelegate()
        if isinstance(current_delegate, ModernBrowserDelegate) and not force:
            return

        delegate = ModernBrowserDelegate(browser, theme_color)
        table_view.setItemDelegate(delegate)
        try:
            table_view.viewport().update()
        except Exception:
            pass
        
        # Configure table
        table_view.setWordWrap(False)
        table_view.setAlternatingRowColors(False)
        table_view.setTextElideMode(Qt.TextElideMode.ElideRight)
        table_view.setShowGrid(False)
        
        # Set row height based on spacing setting
        if hasattr(table_view, 'verticalHeader'):
            try:
                config = config_file.read(__name__)
                row_spacing = config.get("browser_row_spacing", "comfortable")
            except:
                row_spacing = "comfortable"

            # Row heights for each spacing option
            row_heights = {
                "comfortable": 38,
                "compact": 30,
                "tight": 24,
            }
            row_height = row_heights.get(row_spacing, 38)

            v_header = table_view.verticalHeader()
            v_header.setDefaultSectionSize(row_height)
            v_header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        
        # Connect to changes (once per card list; it holds the list only weakly)
        if any(r() is table_view for r in self._views):
            return
        ref = weakref.ref(table_view)
        self._views.append(ref)

        def refresh_view(*_args):
            view = ref()
            if view is not None:
                try:
                    self._refresh_view(view)
                except RuntimeError:        # closed
                    pass
        try:
            model = table_view.model()
            if model:
                model.layoutChanged.connect(refresh_view)
                model.modelReset.connect(refresh_view)
                model.dataChanged.connect(refresh_view)
        except Exception:
            pass


enhancer = BrowserEnhancer()

class EditorEnhancer:
    def __init__(self):
        gui_hooks.editor_did_init.append(self.on_editor_init)

    def on_editor_init(self, editor):
        try:
            self._apply_editor_theme(editor)
        except Exception:
            traceback.print_exc()

    def _apply_editor_theme(self, editor):
        cfg = get_config()
        if not cfg.get('enable_editor_theme', True):
            return
        base_color = cfg.get('base_color', "#8e44ad")
        cloze_color = "#f1c40f"

        # Resolve the SAME color theme the browser window uses, so the editor
        # matches the rest of the addon's styling.
        try:
            if cfg.get("browser_custom_colors", False):
                bg_primary   = cfg.get("browser_bg_primary", "#1e1e1e")
                bg_secondary = cfg.get("browser_bg_secondary", "#252525")
                text_normal  = cfg.get("browser_text_normal", "#e0e0e0")
                selection    = cfg.get("browser_selection", base_color)
            else:
                theme = BROWSER_THEMES.get(_resolve_browser_theme_key(cfg), BROWSER_THEMES["default"])
                bg_primary   = theme["bg_primary"]
                bg_secondary = theme["bg_secondary"]
                text_normal  = theme["text_normal"]
                selection    = theme.get("selection", base_color)
        except Exception:
            theme = BROWSER_THEMES["default"]
            bg_primary, bg_secondary = theme["bg_primary"], theme["bg_secondary"]
            text_normal, selection = theme["text_normal"], theme["selection"]

        # Derived shades so borders/muted text fit the theme
        try:
            border_c    = blend_colors(bg_primary, text_normal, 0.18)
            border_sub  = blend_colors(bg_primary, text_normal, 0.10)
            fg_subtle   = blend_colors(text_normal, bg_primary, 0.35)
            canvas_code = blend_colors(bg_secondary, bg_primary, 0.5)
        except Exception:
            border_c = border_sub = bg_secondary
            fg_subtle = text_normal
            canvas_code = bg_secondary
        try:
            _r, _g, _b = hex_to_rgb(selection)
        except Exception:
            _r, _g, _b = (142, 68, 173)
        accent_glow = f"rgba({_r},{_g},{_b},0.18)"

        # Re-theme the whole editor page by overriding Anki's own CSS variables
        # with the addon theme's colors. Everything Anki draws (fields, labels,
        # tag editor — including shadow DOM content, since custom properties
        # inherit through shadow boundaries) follows automatically, and the body
        # gets an OPAQUE theme background — never `transparent`, which is what
        # previously exposed the raw black webview background in dark mode.
        # `:root:root` outranks Anki's `:root` / `:root.night-mode` rules.
        css = f"""
        :root:root {{
            --hm-accent: {selection};
            --hm-cloze: {cloze_color};
            --canvas: {bg_primary};
            --canvas-elevated: {bg_secondary};
            --canvas-inset: {bg_secondary};
            --canvas-code: {canvas_code};
            --canvas-overlay: {bg_secondary};
            --fg: {text_normal};
            --fg-subtle: {fg_subtle};
            --border: {border_c};
            --border-subtle: {border_sub};
            --border-strong: {border_c};
            --border-focus: {selection};
            --button-bg: {bg_secondary};
            --button-gradient-start: {bg_secondary};
            --button-gradient-end: {bg_secondary};
        }}

        body {{
            background: {bg_primary} !important;
            color: {text_normal} !important;
        }}

        /* --- FIELD GRID: a little more breathing room --- */
        .fields {{
            grid-gap: 10px !important;
            padding: 6px 4px 10px !important;
        }}

        /* --- FLOATING FIELD CARDS (colors stay native) --- */
        .field-container {{
            border-radius: 10px !important;
        }}
        .editor-field {{
            border-radius: 10px !important;
            border: 1px solid var(--border-subtle) !important;
            box-shadow: 0 1px 3px var(--shadow-subtle, rgba(0,0,0,0.08)) !important;
            transition: border-color 0.15s ease, box-shadow 0.15s ease;
        }}
        .editor-field:focus-within {{
            outline: none !important;
            border-color: var(--hm-accent) !important;
            box-shadow: 0 2px 10px {accent_glow} !important;
        }}

        /* --- FIELD LABELS: small-caps section headers --- */
        .label-name {{
            font-size: 11px !important;
            font-weight: 600 !important;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            color: var(--fg-subtle) !important;
        }}
        .label-container {{
            padding: 3px 8px 2px !important;
        }}

        /* --- EDITABLE AREA: roomier padding --- */
        .rich-text-input {{
            padding: 10px 12px !important;
        }}

        /* --- CLOZE INDICATOR (class added by JS below) --- */
        .field-container.has-cloze .editor-field {{
            border-left: 3px solid var(--hm-cloze) !important;
        }}
        .field-container.has-cloze .label-container::after {{
            content: "{tx("CLOZE")}";
            font-size: 9px;
            font-weight: 800;
            letter-spacing: 1px;
            color: var(--hm-cloze);
            opacity: 0.7;
            align-self: center;
            pointer-events: none;
        }}

        /* --- LEGACY EDITOR (Anki <2.1.50) --- */
        .field {{
            border-radius: 10px;
            padding: 16px !important;
            margin-bottom: 16px !important;
            transition: border 0.2s ease, box-shadow 0.2s ease;
            position: relative;
        }}
        .field:focus-within {{
            border-color: var(--hm-accent) !important;
            box-shadow: 0 2px 10px {accent_glow} !important;
        }}
        .field.has-cloze {{
            border-left: 3px solid var(--hm-cloze) !important;
        }}
        .fname {{
            font-size: 11px !important;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            font-weight: 600 !important;
            color: var(--fg-subtle, #95a5a6) !important;
        }}
        """

        # JAVASCRIPT: Detects Cloze Syntax as you type and toggles .has-cloze
        # on the field container. The editable lives inside a shadow root in
        # modern Anki, so we resolve the real target via composedPath() and
        # find the container through the shadow host.
        # Note: this must be eval'd directly — <script> tags added via
        # insertAdjacentHTML are never executed by the browser.
        js = """
        (function() {
            function containerFor(editable) {
                var root = editable.getRootNode();
                var base = root.host ? root.host : editable;
                return base.closest('.field-container') || editable.parentElement;
            }
            function checkCloze(editable) {
                var container = containerFor(editable);
                if (!container) return;
                container.classList.toggle('has-cloze', editable.innerHTML.includes('{{c'));
            }
            function scanAll() {
                // Light-DOM editables (legacy editor)
                document.querySelectorAll('.rich-text-editable').forEach(checkCloze);
                // Shadow-DOM editables (modern editor)
                document.querySelectorAll('.rich-text-input, .rich-text-input *').forEach(function(el) {
                    if (el.shadowRoot) {
                        el.shadowRoot.querySelectorAll('.rich-text-editable').forEach(checkCloze);
                    }
                });
            }
            function targetOf(e) {
                var path = e.composedPath ? e.composedPath() : [e.target];
                return path[0];
            }
            document.body.addEventListener('input', function(e) {
                var t = targetOf(e);
                if (t && t.classList && t.classList.contains('rich-text-editable')) {
                    checkCloze(t);
                }
            });
            // Rescan when focus moves (covers note switches in the browser)
            document.body.addEventListener('focusin', function() { setTimeout(scanAll, 50); });
            setTimeout(scanAll, 300);
        })();
        """

        safe_css = css.replace('\n', ' ')

        # Combine CSS and JS injection. The <style> carries a stable id and any
        # previous copy is removed first, so re-injecting on a theme change swaps
        # the colors instead of stacking duplicate style tags. The cloze-detection
        # listeners are only wired up once (guarded by a window flag).
        injection = f"""
        (function() {{
            var old = document.getElementById('hm-editor-theme');
            if (old) old.remove();
            var style = document.createElement('style');
            style.id = 'hm-editor-theme';
            style.innerHTML = `{safe_css}`;
            document.head.appendChild(style);
            if (!window.__hmEditorClozeWired) {{
                window.__hmEditorClozeWired = true;
                {js}
            }}
        }})();
        """

        editor.web.eval(injection)

editor_enhancer = EditorEnhancer()


def _iter_open_editors():
    """Yield every live Editor currently on screen (browser edit pane, Add
    Cards, Edit Current) so their theme CSS can be refreshed in place."""
    seen = set()
    try:
        widgets = list(mw.app.topLevelWidgets())
    except Exception:
        return
    for w in widgets:
        for attr in ("editor",):
            ed = getattr(w, attr, None)
            if ed is not None and id(ed) not in seen and getattr(ed, "web", None) is not None:
                seen.add(id(ed))
                yield ed


def _on_theme_did_change(*args):
    """Re-apply all of the addon's theming when Anki's light/dark mode changes,
    so the user doesn't have to reopen Settings to force an update."""
    try:
        _FSRS_FORECAST_CACHE.clear()
        _REVLOG_AGG_CACHE.clear()
    except Exception:
        pass

    # 1. Deck browser (colors are baked into its HTML, so re-render it)
    try:
        if mw.state == "deckBrowser":
            mw.deckBrowser.refresh()
    except Exception:
        pass

    # 2. Open browser windows: restyle + rebuild the row delegate for the new mode
    try:
        from aqt.browser import Browser
        for w in mw.app.topLevelWidgets():
            if isinstance(w, Browser):
                enhancer.install_enhancements(w, force=True)
    except Exception:
        traceback.print_exc()

    # 3. Open note editors: re-inject the theme CSS (idempotent via style id)
    for ed in _iter_open_editors():
        try:
            editor_enhancer._apply_editor_theme(ed)
        except Exception:
            pass


try:
    gui_hooks.theme_did_change.remove(_on_theme_did_change)
except Exception:
    pass
gui_hooks.theme_did_change.append(_on_theme_did_change)


# ===== ANKING TEXT SIZE =====
# Settings → AnKing Cards → Text size / Column width: on desktop, cards with the Clean Reading
# Theme get its --size / --column overridden as they show (review, preview, browser); the note type isn't changed.
_ak_layout = None       # cached (text size, column width) settings (cleared by write_config)


def _anking_text_size(text, card, kind):
    global _ak_layout
    try:
        if _ak_layout is None:
            c = config_file.read(__name__) or {}
            _ak_layout = (int(c.get("anking_text_size", 0) or 0), int(c.get("anking_column", 0) or 0))
        if any(_ak_layout) and "CLEAN READING THEME" in card.note_type()["css"]:
            from . import anking_style
            return text + anking_style.layout_style(*_ak_layout)
    except Exception:
        pass
    return text


try:
    gui_hooks.card_will_show.remove(_anking_text_size)
except Exception:
    pass
gui_hooks.card_will_show.append(_anking_text_size)


# AnKing cards' wide tables stay inside their box.
def _anking_tables(text, card, kind):
    try:
        nt = card.note_type()
        if "AnKingOverhaul" in nt["name"] or "ANKINGOVERHAUL" in nt["css"][:400]:
            from . import anking_style
            return anking_style.fit_tables(text)
    except Exception:
        pass
    return text


try:
    gui_hooks.card_will_show.remove(_anking_tables)
except Exception:
    pass
gui_hooks.card_will_show.append(_anking_tables)


# With the background photo behind the cards, the same theme's Extra, Personal Notes and hint
# boxes are glass instead of solid. Review only (previews have no photo); the note type isn't changed.
def _anking_glass(text, card, kind):
    try:
        if kind in ("reviewQuestion", "reviewAnswer") and background.in_review() \
                and "CLEAN READING THEME" in card.note_type()["css"]:
            from . import anking_style
            return text + anking_style.glass_style(blur=not lowpower.on(get_config()), px=lowpower.glass_blur())
    except Exception:
        pass
    return text


try:
    gui_hooks.card_will_show.remove(_anking_glass)
except Exception:
    pass
gui_hooks.card_will_show.append(_anking_glass)


def _anking_glass_once(web_content, context):
    """The glass's blur made once instead of every frame (not on a phone)."""
    try:
        from aqt.reviewer import Reviewer
        if isinstance(context, Reviewer) and background.in_review() and not lowpower.on(get_config()) and not touch.phone():
            from . import anking_style
            web_content.body += anking_style.GLASS_ONCE
    except Exception:
        _log_exc()


try:
    gui_hooks.webview_will_set_content.remove(_anking_glass_once)
except Exception:
    pass
gui_hooks.webview_will_set_content.append(_anking_glass_once)


# ===== TAG COLORS =====
# Right-click a tag in the browser sidebar to color it; see tag_colors.py
from . import tag_colors
tag_colors.setup(get_config, write_config)


def _usual_settings():
    """What a new install starts with (Anki reads config.json's over DEFAULT_CONFIG's)."""
    try:
        return {**DEFAULT_CONFIG, **(mw.addonManager.addonConfigDefaults(__name__.split(".")[0]) or {})}
    except Exception:
        return dict(DEFAULT_CONFIG)


device_sync.setup(_usual_settings(), lambda: config_file.read(__name__), _synced_write, _synced_show)
