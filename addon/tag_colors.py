"""
Tag colors in the browser. Right-click a tag in the sidebar → Set Tag Color (in the Elemental
browser: right-click a tag).

Sidebar: a colored tag's name and icon take its color, and so do the tags under it unless
they have their own (or "tag_colors_inherit" is off: then only the tags you colored). Its row gets a light tint where a color starts (not on a tag colored
the same as its parent), and same-colored neighbors share one band.
Drawn by hand, so a style sheet on the sidebar (Elemental's browser theme, or another
add-on's) can't put the text back to its own color.

Card list: a dot per color before the first column, for the cards whose note carries
a colored tag (or a tag under one, when subtags inherit). Looked up as Anki loads each row, so only the rows
on screen cost anything.

Colors live in the add-on config, "tag_colors": {full tag name: "#rrggbb"}; Settings →
Card Browser turns the sidebar colors ("tag_colors_sidebar") and the dots
("tag_colors_dots") on and off.
"""

from __future__ import annotations

import sys

from aqt import mw, gui_hooks
from aqt.qt import (QColor, QColorDialog, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPointF, QRectF, QSize, QStyle,
                    QStyledItemDelegate, QStyleOptionViewItem, Qt)

from . import config_file

from . import lang
from .lang import num, tx, txn

PRESETS = [
    ("#e74c3c", tx("Red")), ("#e67e22", tx("Orange")), ("#f1c40f", tx("Yellow")), ("#2ecc71", tx("Green")),
    ("#1abc9c", tx("Teal")), ("#3498db", tx("Blue")), ("#9b59b6", tx("Purple")), ("#e91e63", tx("Pink")),
    ("#795548", tx("Brown")), ("#607d8b", tx("Gray")),
]
DOTS_MAX = 3            # dots in a row before a "+"
DOT = 8                 # dot size, px
DOT_GAP = 3
DOTS_W = DOTS_MAX * DOT + (DOTS_MAX - 1) * DOT_GAP + 8     # room the dots take, with the "+"
ROLE = int(Qt.ItemDataRole.UserRole) + 0x7A3     # the card list's dots: a list of colors, None = off

_get_config = lambda: {}
_write_config = lambda c, clear_caches=True: None
_map = None             # {lowercased full tag: color}, in the order you colored them
_names = {}             # {lowercased full tag: the name as you colored it}
_on = None              # (sidebar colors on, dots on, subtags take their parent's color)
_browsers = []          # (browser, row colors {item id: [colors]}), for the dots


def setup(get_config, write_config) -> None:
    global _get_config, _write_config
    _get_config, _write_config = get_config, write_config
    gui_hooks.browser_will_show.append(_on_browser_show)
    gui_hooks.browser_sidebar_will_show_context_menu.append(_on_context_menu)
    gui_hooks.browser_did_fetch_row.append(_on_fetch_row)
    gui_hooks.browser_did_search.append(_on_search)


def _on_search(_context=None) -> None:
    """A new search (or cards/notes switch): Anki drops its rows, so drop ours."""
    for _b, rows in _browsers:
        rows.clear()


# ──────────────────────────────────────────────────────────────
# Colors
# ──────────────────────────────────────────────────────────────
def _load() -> None:
    global _map, _names, _on
    cfg = config_file.read(__name__) or {}
    raw = cfg.get("tag_colors") or {}
    _map = {str(k).lower(): str(v) for k, v in raw.items() if QColor(str(v)).isValid()}
    _names = {str(k).lower(): str(k) for k in raw}
    _on = (bool(cfg.get("tag_colors_sidebar", True)), bool(cfg.get("tag_colors_dots", True)),
           bool(cfg.get("tag_colors_inherit", True)))


def colors() -> dict:
    if _map is None:
        _load()
    return _map


def sidebar_on() -> bool:
    if _on is None:
        _load()
    return _on[0]


def dots_on() -> bool:
    if _on is None:
        _load()
    return _on[1]


def inherit_on() -> bool:
    if _on is None:
        _load()
    return _on[2]


def forget() -> None:
    """Read the colors and settings again next time (they were changed)."""
    global _map, _on
    _map = _on = None


def settings_changed() -> None:
    """Settings saved: redraw open browsers with the new on/off choices, no restart."""
    forget()
    for b, rows in list(_browsers):
        rows.clear()
        try:
            tree = _sidebar(b)
            if tree is not None:
                tree.viewport().update()
        except Exception:
            pass
    _redraw_tables()


def source_of(tag: str):
    """The tag a tag's color comes from (itself or a parent), as you named it; None if uncolored."""
    m = colors()
    parts = tag.lower().split("::")
    low = len(parts) if not inherit_on() else 1
    for n in range(len(parts), low - 1, -1):
        k = "::".join(parts[:n])
        if k in m:
            return _names.get(k, "::".join(tag.split("::")[:n]))
    return None


def color_of(tag: str):
    """(color, own) for a tag: its own color, else its nearest parent's (when subtags inherit);
    None when neither."""
    m = colors()
    if not m:
        return None
    parts = tag.lower().split("::")
    low = len(parts) if not inherit_on() else 1
    for n in range(len(parts), low - 1, -1):
        c = m.get("::".join(parts[:n]))
        if c:
            return c, n == len(parts)
    return None


def _night() -> bool:
    try:
        from aqt.theme import theme_manager
        return bool(theme_manager.night_mode)
    except Exception:
        return False


def _lum(c: QColor) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def readable(color: str, night: bool) -> QColor:
    """The color, darkened (light mode) or lightened (dark mode) until text in it reads
    on the sidebar's background: yellow names stay readable on white."""
    c = QColor(color)
    bg = 0.02 if night else 0.93
    toward = QColor(255, 255, 255) if night else QColor(0, 0, 0)
    for _ in range(12):
        hi, lo = max(_lum(c), bg), min(_lum(c), bg)
        if (hi + 0.05) / (lo + 0.05) >= 3.6:
            break
        c = QColor(round(c.red() + (toward.red() - c.red()) * 0.15),
                   round(c.green() + (toward.green() - c.green()) * 0.15),
                   round(c.blue() + (toward.blue() - c.blue()) * 0.15))
    return c


# ──────────────────────────────────────────────────────────────
# Sidebar
# ──────────────────────────────────────────────────────────────
class SidebarDelegate(QStyledItemDelegate):
    """Draws colored tags itself: tint, then the row as usual without its text, then the
    text in the tag's color."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._icons = {}

    def _tag_color(self, index):
        """(color, tinted): tinted when the tag starts a new color, not when it has the
        same one its parent would give it anyway."""
        try:
            from aqt.browser.sidebar import SidebarItemType
            item = index.model().item_for_index(index)
            if item is not None and item.item_type == SidebarItemType.TAG:
                tc = color_of(item.full_name)
                if tc is None:
                    return None
                color, own = tc
                if own and "::" in item.full_name and inherit_on():
                    up = color_of(item.full_name.rsplit("::", 1)[0])
                    own = up is None or up[0].lower() != color.lower()
                return color, own
        except Exception:
            pass
        return None

    def _joins(self, index, rect, color: str) -> tuple:
        """(above, below): the rows right above and below are tinted the same color at
        the same level, so the tints run together as one band."""
        out = []
        tree = self.parent()
        for nb in (tree.indexAbove(index), tree.indexBelow(index)) if tree is not None else ():
            ok = False
            if nb.isValid():
                tc = self._tag_color(nb)
                ok = (tc is not None and tc[1] and tc[0].lower() == color.lower()
                      and not tree.selectionModel().isSelected(nb)
                      and tree.visualRect(nb).left() == rect.left())
            out.append(ok)
        return tuple(out) if out else (False, False)

    def _icon(self, icon: QIcon, color: QColor, size: QSize, dpr: float = 2.0) -> QIcon:
        """The icon in one color, at the screen's scale. icon.pixmap(size, dpr) already
        comes at that scale, so it's colored as it is, never scaled a second time."""
        key = (icon.cacheKey(), color.name(), size.width(), size.height(), dpr)
        got = self._icons.get(key)
        if got is None:
            try:
                src = icon.pixmap(size, dpr)
            except TypeError:           # older PyQt: no ratio argument
                src = icon.pixmap(size)
            pm = src.copy()
            p = QPainter(pm)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            p.fillRect(QRectF(0, 0, pm.width(), pm.height()), color)     # every pixel; SourceIn keeps the shape
            p.end()
            got = self._icons[key] = QIcon(pm)
        return got

    def paint(self, painter, option, index):
        tc = self._tag_color(index) if sidebar_on() else None
        if tc is None:
            return super().paint(painter, option, index)
        color, own = tc
        night = _night()
        ink = readable(color, night)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget = opt.widget
        style = widget.style() if widget is not None else None
        if style is None:
            return super().paint(painter, option, index)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        painter.save()
        if own and not selected:
            tint = QColor(color)
            tint.setAlphaF(0.22 if night else 0.16)
            up, down = self._joins(index, opt.rect, color)
            r = QRectF(opt.rect).adjusted(4, 0 if up else 1, -4, 0 if down else -1)
            path = QPainterPath()
            path.addRoundedRect(r, 5, 5)
            if up:              # square top corners: it carries on from the row above
                sq = QPainterPath()
                sq.addRect(QRectF(r.x(), r.y(), r.width(), r.height() / 2))
                path = path.united(sq)
            if down:
                sq = QPainterPath()
                sq.addRect(QRectF(r.x(), r.y() + r.height() / 2, r.width(), r.height() / 2))
                path = path.united(sq)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.fillPath(path, tint)
        text = opt.text
        text_rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, widget)
        if not opt.icon.isNull():
            try:
                dpr = max(1.0, float(widget.devicePixelRatioF()))
            except Exception:
                dpr = 2.0
            opt.icon = self._icon(opt.icon, QColor("#ffffff") if selected else ink, opt.decorationSize, dpr)
        opt.text = ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        painter.setPen(QColor("#ffffff") if selected else ink)
        painter.setFont(opt.font)
        try:
            elide = widget.textElideMode()          # Anki's sidebar cuts long names in the middle
        except Exception:
            elide = Qt.TextElideMode.ElideRight
        shown = opt.fontMetrics.elidedText(text, elide, text_rect.width())
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), shown)
        painter.restore()


def _on_context_menu(sidebar, menu, item, index) -> None:
    try:
        from aqt.browser.sidebar import SidebarItemType
        if item.item_type != SidebarItemType.TAG:
            return
    except (ImportError, AttributeError):
        return
    if not (sidebar_on() or dots_on()):
        return
    menu.addSeparator()
    fill_menu(menu.addMenu(tx("Set Tag Color")), item.full_name, sidebar)


def fill_menu(sub, tag: str, parent) -> None:
    """The Set Tag Color menu for a tag; parent is the window it's opened from."""
    for color, name in PRESETS:
        a = sub.addAction(_swatch(color), name)
        a.triggered.connect(lambda _=False, c=color: _set(tag, c, parent))
    sub.addSeparator()
    sub.addAction(tx("Custom Color…")).triggered.connect(lambda _=False: _pick(tag, parent))
    src = source_of(tag)
    if src is not None or colors():
        sub.addSeparator()
    if src is not None and src.lower() == tag.lower():
        sub.addAction(tx("Clear Tag Color")).triggered.connect(lambda _=False: _set(tag, None, parent))
    elif src is not None:
        short = src.split("::")[-1]
        a = sub.addAction(tx("Clear Color from {name}", name=short))
        a.setToolTip(src)
        a.triggered.connect(lambda _=False: _set(src, None, parent))
    if colors():
        sub.addAction(tx("Clear All Tag Colors…")).triggered.connect(lambda _=False: _clear_all(parent))


def _swatch(color: str) -> QIcon:
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(QColor("#555555"))
    p.drawRoundedRect(4, 4, 24, 24, 6, 6)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


def _pick(tag: str, sidebar) -> None:
    cur = color_of(tag)
    c = QColorDialog.getColor(QColor(cur[0] if cur else "#8e44ad"), sidebar, tx("Color for {tag}", tag=tag))
    if c.isValid():
        _set(tag, c.name(), sidebar)


def _clear_all(sidebar) -> None:
    from aqt.utils import askUser
    n = len(colors())
    if askUser(txn(n, "Clear the colors from {n} tag?", "Clear the colors from {n} tags?"), parent=sidebar, defaultno=True):
        cfg = _get_config()
        cfg["tag_colors"] = {}
        _write_config(cfg, clear_caches=False)
        _changed(sidebar)


def _set(tag: str, color, sidebar) -> None:
    """Color a tag (None clears it), then redraw the sidebar and the card list."""
    cfg = _get_config()
    tc = {k: v for k, v in (cfg.get("tag_colors") or {}).items() if k.lower() != tag.lower()}
    if color:
        tc[tag] = color
    cfg["tag_colors"] = tc
    _write_config(cfg, clear_caches=False)
    _changed(sidebar)


def _changed(sidebar) -> None:
    forget()
    for _b, rows in _browsers:
        rows.clear()
    for b, _rows in _browsers:
        try:
            _sidebar(b).viewport().update()
        except Exception:
            pass
    _redraw_tables()
    try:
        mod = sys.modules.get((__package__ + "." if __package__ else "") + "elemental_browser")
        if mod is not None:
            mod.tag_colors_changed()
    except Exception:
        pass


# ──────────────────────────────────────────────────────────────
# Card list
# ──────────────────────────────────────────────────────────────
def _note_tags(item: int, notes_mode: bool) -> str:
    if notes_mode:
        return mw.col.db.scalar("SELECT tags FROM notes WHERE id = ?", item) or ""
    return mw.col.db.scalar("SELECT n.tags FROM cards c JOIN notes n ON n.id = c.nid WHERE c.id = ?", item) or ""


def row_colors(tags: str) -> list:
    """The distinct colors of a note's tags, in the order you colored them."""
    m = colors()
    if not m or not tags.strip():
        return []
    got = set()
    for t in tags.split():
        tc = color_of(t)
        if tc:
            got.add(tc[0].lower())
    if not got:
        return []
    order = {c.lower(): i for i, c in enumerate(dict.fromkeys(m.values()))}
    return sorted(got, key=lambda c: order.get(c, 99))


def _on_fetch_row(item, is_note, row, columns) -> None:
    """Anki loaded a row (first shown, or changed): look up its colors now."""
    if not colors():
        return
    for b, rows in _browsers:
        model = _model(b)
        if model is not None and model._state.is_notes_mode() == bool(is_note):
            try:
                rows[item] = row_colors(_note_tags(item, bool(is_note)))
            except Exception:
                rows[item] = []


def _model(browser):
    try:
        return browser.table._model
    except Exception:
        return None


def draw_dots(painter, x: float, rect, cols: list, night: bool) -> None:
    """Up to DOTS_MAX dots, then a "+", from x, centered in rect. Drawn as shapes, so
    they're sharp at any screen scale."""
    if not cols:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    cy = rect.y() + rect.height() / 2
    ring = QColor(255, 255, 255, 70) if night else QColor(0, 0, 0, 45)
    pen = QPen(ring)
    pen.setWidthF(1.0)
    for i, c in enumerate(cols[:DOTS_MAX]):
        painter.setPen(pen)
        painter.setBrush(QColor(c))
        painter.drawEllipse(QPointF(x + i * (DOT + DOT_GAP) + DOT / 2, cy), DOT / 2 - 0.5, DOT / 2 - 0.5)
    if len(cols) > DOTS_MAX:
        plus = QPen(QColor("#bbbbbb") if night else QColor("#666666"))
        plus.setWidthF(1.4)
        plus.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(plus)
        px = x + DOTS_MAX * (DOT + DOT_GAP) + 2.5
        painter.drawLine(QPointF(px - 2.5, cy), QPointF(px + 2.5, cy))
        painter.drawLine(QPointF(px, cy - 2.5), QPointF(px, cy + 2.5))
    painter.restore()


def _install_dots(browser) -> None:
    """The card list's model hands the dots for the first column over under ROLE; a
    delegate draws them (Anki's, wrapped below, or Elemental's browser theme's)."""
    model = _model(browser)
    if model is None or getattr(model, "_hm_dots", False):
        return
    rows = {}
    _browsers.append((browser, rows))
    orig = model.data

    def data(index=None, role=0):
        if index is not None and role == ROLE and index.isValid() and dots_on() and colors():
            try:
                hh = browser.table._view.horizontalHeader()
                if index.column() == hh.logicalIndex(0):
                    item = model.get_item(index)
                    cols = rows.get(item)
                    if cols is None:
                        model.get_row(index)            # loads it (and so its colors)
                        cols = rows.get(item)
                        if cols is None:
                            cols = rows[item] = row_colors(_note_tags(item, model._state.is_notes_mode()))
                    return list(cols)
            except Exception:
                pass
        return orig(index, role) if index is not None else orig()

    model.data = data
    model._hm_dots = True
    try:
        view = browser.table._view
        from aqt.browser.table.table import StatusDelegate
        if type(view.itemDelegate()) is StatusDelegate:     # Elemental's theme draws them itself
            view.setItemDelegate(_dots_delegate(StatusDelegate)(browser, model))
    except Exception:
        pass

    def gone(*_a):
        _browsers[:] = [(b, r) for b, r in _browsers if b is not browser]
    try:
        browser.destroyed.connect(gone)
    except Exception:
        pass


_DotsDelegate = None


def _dots_delegate(base):
    """Anki's row delegate, drawing the dots first and the cell's text after them."""
    global _DotsDelegate
    if _DotsDelegate is None:
        class DotsDelegate(base):
            def paint(self, painter, option, index):
                cols = index.data(ROLE)
                if not isinstance(cols, list):
                    return super().paint(painter, option, index)
                w = DOTS_W
                strip = option.rect.adjusted(0, 0, 0, 0)
                strip.setWidth(int(w + 6))
                painter.save()
                if option.state & QStyle.StateFlag.State_Selected:
                    painter.fillRect(strip, option.palette.highlight())
                else:
                    try:
                        from aqt.theme import theme_manager
                        rc = self._model.get_row(index).color
                        if rc:
                            painter.fillRect(strip, theme_manager.qcolor(rc))
                    except Exception:
                        pass
                painter.restore()
                draw_dots(painter, option.rect.x() + 4, option.rect, cols, _night())
                rest = QStyleOptionViewItem(option)
                rest.rect = option.rect.adjusted(int(w + 6), 0, 0, 0)
                return super().paint(painter, rest, index)
        _DotsDelegate = DotsDelegate
    return _DotsDelegate


def _redraw_tables() -> None:
    for b, _rows in list(_browsers):
        try:
            b.table._view.viewport().update()
        except Exception:
            pass


# ──────────────────────────────────────────────────────────────
# Browser
# ──────────────────────────────────────────────────────────────
def _sidebar(browser):
    if hasattr(browser, "sidebarTree"):
        return browser.sidebarTree
    if hasattr(browser, "sidebar") and hasattr(browser.sidebar, "tree"):
        return browser.sidebar.tree
    return None


def _on_browser_show(browser) -> None:
    forget()                                # pick up a change made in the config editor
    try:
        tree = _sidebar(browser)
        if tree is not None and not isinstance(tree.itemDelegate(), SidebarDelegate):
            tree.setItemDelegate(SidebarDelegate(tree))
    except Exception:
        pass
    try:
        _install_dots(browser)
    except Exception:
        pass
