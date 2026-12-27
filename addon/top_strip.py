"""
The background photo above the top bar, on phones and tablets.

There the window reaches up under the clock, with Anki's menus below that (unless it's full
screen), and Anki's pages start under them: all of it plain window color. Here it gets the top
of the photo, the same picture the pages show, or the page's color when there's no photo. On a
computer nothing is made.
"""

from __future__ import annotations

import os
import re
import sys

from aqt import colors, mw
from aqt.qt import QColor, QImageReader, QPainter, QPixmap, QPoint, QRect, QSize, Qt, QTimer, QWidget
from aqt.theme import theme_manager

from . import config_file, pictures

_strip = None


def _phone() -> bool:
    global _is_phone
    if _is_phone is None:
        if sys.platform == "ios":
            _is_phone = True
        elif sys.platform != "darwin":
            _is_phone = False
        else:
            hit = False
            try:
                cfg = config_file.read(__package__ or __name__) or {}
                ai_cfg = cfg.get("eb_ai")
                if isinstance(ai_cfg, dict) and ai_cfg.get("ios"):
                    hit = True
            except Exception:
                pass
            if not hit:
                try:
                    if (os.uname().machine or "").startswith(("iPhone", "iPad", "iPod")):
                        hit = True
                except Exception:
                    pass
            if not hit:
                try:
                    home, exe = os.path.expanduser("~"), sys.executable or ""
                    hit = (home.startswith(("/var/mobile/", "/private/var/mobile/"))
                           or "/var/containers/Bundle/" in exe)
                except Exception:
                    pass
            _is_phone = hit
    return _is_phone


_is_phone = None


def height() -> int:
    """How far down the window the pages start on a phone: the clock's strip and the menus.
    0 on a computer. (A phone on its side has no strip for the clock, but can have the menus.)"""
    try:
        if mw.contentsMargins().top() <= 0 and not _phone():
            return 0
        return max(0, mw.form.centralwidget.mapTo(mw, QPoint(0, 0)).y())
    except Exception:
        return 0


def _share(position: str) -> tuple:
    """A CSS background-position as shares (0 to 1) across and down."""
    words = {"left": (0, None), "right": (1, None), "top": (None, 0), "bottom": (None, 1)}
    x = y = None
    for w in str(position).split():
        if w in words:
            a, b = words[w]
            x, y = (a if a is not None else x), (b if b is not None else y)
        elif w.endswith("%") or w == "center":
            v = .5 if w == "center" else float(w[:-1]) / 100
            if x is None:
                x = v
            else:
                y = v
    return (.5 if x is None else x), (.5 if y is None else y)


def _top_of(path: str, area: QSize, strip: int, ratio: float, position: str):
    """The top strip of the photo as it covers an area of that size, like CSS cover."""
    r = QImageReader(path)
    size = r.size()
    want = QSize(round(area.width() * ratio), round(area.height() * ratio))
    if not size.isValid():
        return pictures.read(path, want.width(), want.height(), *_share(position), rows=round(strip * ratio))
    full = size.scaled(want, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
    x, y = _share(position)
    r.setScaledSize(full)
    r.setScaledClipRect(QRect(round((full.width() - want.width()) * x), round((full.height() - want.height()) * y),
                              want.width(), round(strip * ratio)))
    img = r.read()
    return None if img.isNull() else img


class _Strip(QWidget):
    def __init__(self):
        super().__init__(mw)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.key = self.pic = self.under = None
        self.strength = 0.0

    def show_photo(self, files, mix, strength, area: QSize, position) -> None:
        """files: the photo, or the two a time-of-day theme is between, mix of the way."""
        ratio = self.devicePixelRatioF()
        key = (tuple(files), round(mix, 3), area.width(), area.height(), self.height(), ratio, position)
        if key != self.key:
            self.key, self.pic = key, None
            pics = [_top_of(f, area, self.height(), ratio, position) for f in files]
            if pics and all(p is not None for p in pics):
                pic = QPixmap.fromImage(pics[0])
                if len(pics) > 1:
                    p = QPainter(pic)
                    p.setOpacity(mix)
                    p.drawImage(pic.rect(), pics[1])
                    p.end()
                self.pic = pic
        self.strength = strength
        self.update()

    def paintEvent(self, _evt) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), self.under or QColor(theme_manager.var(colors.CANVAS)))
        if self.pic is not None:
            p.setOpacity(self.strength)
            p.drawPixmap(self.rect(), self.pic)
        p.end()


_menu_css = None        # what the menu bar has from us


def _menus(on: bool) -> None:
    """The menu bar: see-through over the strip, its words light on a dark page and dark on a
    light one."""
    global _menu_css
    try:
        css = ""
        if on:
            c = (_strip.under if _strip is not None else None) or QColor(theme_manager.var(colors.CANVAS))
            dark = .299 * c.red() + .587 * c.green() + .114 * c.blue() < 128
            ink, tint = ("#ffffff", "rgba(255,255,255,.18)") if dark else ("#1c1c1e", "rgba(0,0,0,.1)")
            css = (f"QMenuBar {{ background: transparent; border: none; }} QMenuBar::item {{ color: {ink}; }} "
                   f"QMenuBar::item:selected {{ background-color: {tint}; }}")
        if css != (_menu_css or ""):
            _menu_css = css
            mw.form.menubar.setStyleSheet(css)
    except Exception:
        pass


_color_due = False


def match_color() -> None:
    """The color under the photo: what the page below has now. Review pages take the card's own
    color a moment after they're drawn, and the home screen can be dark by itself."""
    global _color_due
    if _strip is None or not _strip.isVisible():
        return

    def got(css) -> None:
        m = re.fullmatch(r"rgb\((\d+), (\d+), (\d+)\)", str(css))
        if m and _strip is not None:
            c = QColor(*(int(v) for v in m.groups()))
            if c != _strip.under:
                _strip.under = c
                _strip.update()
                _menus(True)

    def ask() -> None:
        try:
            web = mw.toolbarWeb if mw.toolbarWeb.height() > 1 else mw.web
            web.evalWithCallback("getComputedStyle(document.body).backgroundColor", got)
        except Exception:
            pass

    def last() -> None:
        global _color_due
        _color_due = False
        ask()

    if not _color_due:
        _color_due = True
        for ms in (0, 120, 350):
            QTimer.singleShot(ms, ask)
        QTimer.singleShot(1000, last)


def sync(photo) -> None:
    """photo() -> (files, mix, strength, position), or None for no photo up there (then it's the
    page's color)."""
    global _strip
    try:
        h = height()
        if not h:
            if _strip is not None:
                _strip.hide()
                _menus(False)
            return
        if _strip is None:
            _strip = _Strip()
        area = mw.form.centralwidget
        _strip.setGeometry(0, 0, mw.width(), h)
        files, mix, strength, position = photo() or ([], 0.0, 0.0, "center")
        _strip.show_photo([os.path.normpath(f) for f in files], mix, strength,
                          QSize(area.width(), area.height() + h), position)
        _strip.lower()
        _strip.show()
        _menus(True)
        match_color()
    except Exception:
        pass
