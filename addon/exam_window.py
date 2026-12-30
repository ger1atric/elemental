"""
The window for one day's exams and note, opened from a future day on the heatmap and from
Day Details. An exam's color is the dot in its name field, its date can be changed, and
upcoming exams are listed under a small chart of the cards due until then. An exam linked to a
deck or tag also gets a plan (exam_plan.py): new cards a day, then what you miss most.

result() gives back every exam with this day's changes in; __init__._edit_day_note saves it.
"""

from __future__ import annotations

import datetime
import html

from aqt.qt import (QAbstractButton, QAbstractItemView, QColor, QColorDialog, QConicalGradient, QCursor, QDialog,
                    QDialogButtonBox, QEvent, QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout, QIcon, QLabel,
                    QLineEdit, QListWidget, QListWidgetItem, QPainter, QPainterPath, QPen, QPixmap, QPlainTextEdit,
                    QPoint, QPointF, QPushButton, QRectF, QScrollArea, QSize, QSizePolicy, QSpinBox, QStyle, QStyledItemDelegate, Qt,
                    QTimer, QToolButton, QToolTip, QVBoxLayout, QWidget)

from . import exam_plan, lang
from .lang import num, tx, txn

RED = "#e74c3c"
COLORS = (RED, "#e67e22", "#eec044", "#70dd62", "#2bb5a6", "#3498db", "#7c6cf0", "#d65db1")
LIST_MAX = 6            # upcoming exams listed
CHART_MIN, CHART_MAX = 14, 120      # days in the chart
LINKS_MAX = 200         # decks or tags listed at once when linking

_CSS = """
QDialog#hmSettings QLineEdit#hmField {{ padding: 4px 9px 4px 0px; min-height: 22px; border-radius: 7px;
    border: 1px solid {border}; background: {win}; color: {text}; }}
QDialog#hmSettings QLineEdit#hmField:focus, QDialog#hmSettings QPlainTextEdit#hmNote:focus {{ border-color: {accent}; }}
QDialog#hmSettings QPushButton#hmDate {{ padding: 4px 10px; min-height: 22px; border-radius: 7px; text-align: left;
    border: 1px solid {border}; background: {win}; color: {text}; }}
QDialog#hmSettings QPushButton#hmDate:hover {{ border-color: {border2}; }}
QDialog#hmSettings QPlainTextEdit#hmNote {{ background: {card}; border: 1px solid {border}; border-radius: 10px;
    padding: 6px 8px; color: {text}; }}
QLabel#hmSection {{ font-weight: 600; color: {text}; padding-top: 10px; }}
QFrame#hmUp QLabel {{ color: {text}; }}
QFrame#hmUp QLabel#hmUpDate {{ color: {sub}; }}
QLabel#hmWhen, QLabel#hmCap, QLabel#hmMore {{ color: {sub}; }}
QLabel#hmCap {{ font-size: 12px; }}
QLabel#hmMore {{ padding: 2px 9px 6px 28px; }}
QToolButton#hmAdd {{ border: none; color: {accent}; font-weight: 600; padding: 2px 0px; }}
QFrame#hmUp {{ background: transparent; border: none; border-radius: 7px; }}
QFrame#hmUp[hmOn="true"] {{ background: {accent_soft}; }}
QToolButton#hmLink {{ border: none; color: {sub}; padding: 1px 0px; }}
QToolButton#hmLink:hover {{ color: {text}; }}
QToolButton#hmLink[hmNew="true"] {{ color: {accent}; }}
QLabel#hmName, QLabel#hmPace, QLabel#hmPct {{ color: {text}; }}
QLabel#hmBig {{ font-size: 19px; font-weight: 600; color: {text}; }}
QLabel#hmSay, QLabel#hmLeg {{ color: {sub}; }}
QLabel#hmLeg {{ font-size: 12px; }}
QFrame#hmLine {{ background: {border}; border: none; max-height: 1px; min-height: 1px; }}
"""


def as_list(data) -> list:
    """One day's exams as a list, whichever way they were saved."""
    if isinstance(data, list):
        return [e for e in data if isinstance(e, dict)]
    return [data] if isinstance(data, dict) else []


def as_dict(raw) -> dict:
    """{day: its exams as saved}. The oldest configs hold just a list of days."""
    if isinstance(raw, dict):
        return dict(raw)
    return {d: [{"label": "Exam", "color": RED}] for d in raw or ()}


def days_away(d: datetime.date, today: datetime.date) -> str:
    n = (d - today).days
    if n in (0, 1, -1):
        return {0: tx("today"), 1: tx("tomorrow"), -1: tx("yesterday")}[n]
    return txn(n, "in {n} day", "in {n} days") if n > 0 else txn(-n, "{n} day ago", "{n} days ago")


def _short(d: datetime.date, today: datetime.date) -> str:
    return lang.short_day(d, abs((d - today).days) > 300)


def lead_text(n: int) -> str:
    """As a choice in the popup."""
    return tx("The day before") if n == 1 else tx("{n} days before", n=n) if n % 7 else txn(n // 7, "{n} week before", "{n} weeks before")


def _lead_in(n: int) -> str:
    """The same inside "..., 1 week before the exam"."""
    return tx("the day before") if n == 1 else tx("{n} days before|exam", n=n) if n % 7 else txn(n // 7, "{n} week before|exam", "{n} weeks before|exam")


class Swatch(QWidget):
    def __init__(self, color):
        super().__init__()
        self.color = QColor(color)
        self.setFixedSize(7, 7)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        p.drawRoundedRect(QRectF(self.rect()), 2, 2)
        p.end()


class Dot(QAbstractButton):
    """A round color button. ring: circled (the color in use, or its popup is open);
    color None: the color wheel, for picking any color."""

    def __init__(self, color, size: int, parent=None, ring: bool = False):
        super().__init__(parent)
        self.color, self.ring, self._d = color, ring, size
        self.setFixedSize(size + 8, size + 8)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set(self, color=None, ring=None) -> None:
        self.color = color or self.color
        self.ring = self.ring if ring is None else ring
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, r = QPointF(self.width() / 2, self.height() / 2), self._d / 2
        if self.color is None:
            fill = QConicalGradient(c, 90)
            for i in range(7):
                fill.setColorAt(i / 6, QColor.fromHsv(i * 60 % 360, 165, 235))
        else:
            fill = QColor(self.color)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fill)
        p.drawEllipse(c, r, r)
        if self.ring or self.hasFocus() or self.underMouse():
            line = QColor(self.color or "#9aa0ab")
            line.setAlpha(255 if self.ring else 110)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(line, 1.5))
            p.drawEllipse(c, r + 2.75, r + 2.75)
        p.end()

    def enterEvent(self, e) -> None:
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self.update()
        super().leaveEvent(e)


class ColorPopup(QFrame):
    """The eight colors, the last color of your own if there is one, and the color wheel."""

    def __init__(self, parent, now: str, own, pal: dict, night: bool):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.picked = lambda c: None        # a color, or None for the color wheel
        self.closed = lambda: None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 14, 20)         # room for the shadow
        card = QFrame(self)
        card.setObjectName("hmColors")
        card.setStyleSheet(f"#hmColors {{ background: {pal['card']}; border: 1px solid {pal['border2']}; border-radius: 10px; }}")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(0, 0, 0, 120 if night else 60))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)
        grid = QGridLayout(card)
        grid.setContentsMargins(8, 8, 8, 8)
        grid.setSpacing(4)
        self.dots = []
        for i, c in enumerate(list(COLORS) + ([own] if own else []) + [None]):
            dot = Dot(c, 18, card, ring=c is not None and c.lower() == now.lower())
            dot.setAccessibleName("Custom color" if c is None else c)
            if c is None:
                dot.setToolTip("Custom color")
            dot.clicked.connect(lambda _=False, c=c: self._pick(c))
            grid.addWidget(dot, i // 5, i % 5)
            self.dots.append(dot)

    def _pick(self, c) -> None:
        self.close()
        self.picked(c)

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        self.closed()

    def open_under(self, w) -> None:
        self.adjustSize()
        self.move(w.mapToGlobal(QPoint(-14 - 9, w.height() - 3)))
        self.show()


class Note(QPlainTextEdit):
    tall = 102

    def sizeHint(self) -> QSize:        # a few lines; it takes any extra height
        return QSize(200, self.tall)

    def minimumSizeHint(self) -> QSize:
        return QSize(60, 40)


class Name(QLabel):
    """A name cut short with … when it doesn't fit."""

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width()))
        p.end()


class StartedBar(QWidget):
    """Mature, then young or learning, then new cards, as one bar."""

    def __init__(self, parts: tuple, colors: tuple):
        super().__init__()
        self.parts, self.colors = parts, colors
        self.setFixedHeight(6)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, total = self.width(), self.height(), max(1, sum(self.parts))
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        p.setClipPath(shape)
        x = 0.0
        for n, c in zip(self.parts, self.colors):
            p.fillRect(QRectF(x, 0, n / total * w, h), QColor(c))
            x += n / total * w
        p.end()


_ROLE_LINK = int(Qt.ItemDataRole.UserRole) or 0x0100
_ROLE_WHERE = _ROLE_LINK + 1
_ROLE_INDENT = _ROLE_LINK + 2
_ROLE_TREE = _ROLE_LINK + 3
_CHEVRON_W = 18


class _LinkRow(QStyledItemDelegate):
    """A deck or tag in the list: its last part, with where it is in gray after it."""

    def __init__(self, parent, pal: dict):
        super().__init__(parent)
        self.pal = pal

    def sizeHint(self, _o, i) -> QSize:
        return QSize(100, 24 if i.data(_ROLE_LINK) else 26)

    def paint(self, p, o, i) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r, f = o.rect.adjusted(8, 0, -8, 0), o.font
        left = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        text, link, tree = i.data(), i.data(_ROLE_LINK), i.data(_ROLE_TREE)
        if not link:            # a heading, or the line at the end
            f.setPixelSize(11)
            p.setFont(f)
            p.setPen(QColor(self.pal["sub"]))
            p.drawText(r, left, text)
            if tree and tree.get("kind") in ("decks_hdr", "tags_hdr") and tree.get("action"):
                p.setPen(QColor(self.pal["accent"]))
                p.drawText(r, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), tree["action"])
            p.restore()
            return
        on = o.state & QStyle.StateFlag.State_Selected
        if on or o.state & QStyle.StateFlag.State_MouseOver:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.pal["accent_soft" if on else "hover"]))
            p.drawRoundedRect(QRectF(o.rect), 6, 6)
        r.adjust(i.data(_ROLE_INDENT) or 0, 0, 0, 0)
        if tree and tree.get("kind") in ("deck", "tag"):
            if tree.get("parent"):
                cx = r.left() + _CHEVRON_W / 2 - 1
                cy = r.center().y()
                path = QPainterPath()
                if tree.get("collapsed"):
                    path.moveTo(cx - 2, cy - 3.5)
                    path.lineTo(cx + 2.5, cy)
                    path.lineTo(cx - 2, cy + 3.5)
                else:
                    path.moveTo(cx - 3.5, cy - 2)
                    path.lineTo(cx, cy + 2.5)
                    path.lineTo(cx + 3.5, cy - 2)
                p.setPen(QPen(QColor(self.pal["sub"]), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
            r.adjust(_CHEVRON_W, 0, 0, 0)
        if tree and tree.get("parent") and tree.get("collapsed") and tree.get("count"):
            badge = num(tree["count"])
            bf = p.font()
            bf.setPixelSize(11)
            p.setFont(bf)
            bfm = p.fontMetrics()
            bw = bfm.horizontalAdvance(badge) + 8
            br = QRectF(r.right() - bw, r.top(), bw, r.height())
            p.setPen(QColor(self.pal["sub"]))
            p.drawText(br, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), badge)
            r.setRight(r.right() - bw)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(self.pal["text"]))
        fm = p.fontMetrics()
        p.drawText(r, left, fm.elidedText(text, Qt.TextElideMode.ElideRight, r.width()))
        r.setLeft(r.left() + fm.horizontalAdvance(text) + 10)
        where = i.data(_ROLE_WHERE)
        if where and r.width() > 30:
            f.setPixelSize(11)
            p.setFont(f)
            p.setPen(QColor(self.pal["sub"]))
            p.drawText(r, left, p.fontMetrics().elidedText(where, Qt.TextElideMode.ElideLeft, r.width()))
        p.restore()


class LinkPopup(QFrame):
    """Find the deck or tag an exam is about. picked gets the link, or None to remove it."""

    def __init__(self, parent, choices: tuple, linked: bool, pal: dict, night: bool,
                 current=None, collapsed_decks=None, collapsed_tags=None, all_decks: bool = False):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.picked = lambda link: None
        self.decks, self.tags = choices
        self._deck_names = [n for _d, n in self.decks]
        self._all_decks = all_decks
        self._deck_counts = exam_plan.tree_descendant_counts(self._deck_names)
        self._parents = set(self._deck_counts)
        self._collapsed = collapsed_decks if collapsed_decks is not None else set(self._parents)
        self._collapsed.intersection_update(self._parents)
        self._tag_counts = exam_plan.tree_descendant_counts(self.tags)
        self._tag_parents = set(self._tag_counts)
        self._collapsed_tags = collapsed_tags if collapsed_tags is not None else set(self._tag_parents)
        self._collapsed_tags.intersection_update(self._tag_parents)
        self._swallow_release = False
        if isinstance(current, dict) and current.get("deck") is not None:
            cur_name = next((n for did, n in self.decks if did == current["deck"]), None)
            if cur_name:
                self._collapsed.difference_update(exam_plan.tree_ancestors(cur_name))
        elif isinstance(current, dict) and "tag" in current:
            self._collapsed_tags.difference_update(exam_plan.tree_ancestors(current["tag"]))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 14, 20)         # room for the shadow
        card = QFrame(self)
        card.setObjectName("hmLinks")
        card.setStyleSheet(f"#hmLinks {{ background: {pal['card']}; border: 1px solid {pal['border2']}; border-radius: 10px; }}"
                           "QListWidget { background: transparent; border: none; outline: 0; }")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(0, 0, 0, 120 if night else 60))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)
        v = QVBoxLayout(card)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        self.find = QLineEdit()
        self.find.setObjectName("hmSearch")
        self.find.setPlaceholderText(tx("Switch deck") if not self.tags else tx("Find a deck or tag"))
        self.find.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self.find.setClearButtonEnabled(True)
        self.find.installEventFilter(self)
        self.list = QListWidget()
        self.list.setItemDelegate(_LinkRow(self.list, pal))
        self.list.setMouseTracking(True)
        self.list.viewport().setMouseTracking(True)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.itemClicked.connect(self._choose)
        self.list.viewport().installEventFilter(self)
        v.addWidget(self.find)
        v.addWidget(self.list, 1)
        if linked:
            gone = QPushButton(tx("Remove link"))
            gone.setObjectName("hmGhost")
            gone.setAutoDefault(False)
            gone.clicked.connect(lambda: self._done(None))
            v.addWidget(gone, 0, Qt.AlignmentFlag.AlignLeft)
        self.find.textChanged.connect(self.fill)
        self.fill("", select_link=current)
        if current is not None and self.list.currentItem() is not None:
            self.list.scrollToItem(self.list.currentItem(), QAbstractItemView.ScrollHint.PositionAtCenter)

    def _add(self, text: str, link=None, where: str = "", indent: int = 0, tree=None) -> None:
        it = QListWidgetItem(text)
        if link is None:
            it.setFlags(Qt.ItemFlag.NoItemFlags)
        it.setData(_ROLE_LINK, link)
        it.setData(_ROLE_WHERE, where)
        it.setData(_ROLE_INDENT, indent)
        it.setData(_ROLE_TREE, tree)
        if link:
            it.setToolTip((where + " › " if where else "") + text)
        self.list.addItem(it)

    def fill(self, text: str, keep_scroll: int | None = None, select_name: str | None = None,
             select_kind: str | None = None, select_link=None) -> None:
        self.list.clear()
        q = text.strip()
        parts = lambda n: (n.rsplit("::", 1)[-1], " › ".join(n.split("::")[:-1]))
        all_shown = self._all_decks and (not q or all(w in tx("All decks").lower() for w in q.lower().split()))
        if all_shown:
            self._add(tx("All decks"), {"deck": None})
        if q:
            decks = exam_plan.find(self._deck_names, q, LINKS_MAX)
            tags = exam_plan.find(self.tags, q, LINKS_MAX)
            has_decks = bool(decks)
            if decks:
                self._add(tx("Decks"))
            for i in decks:
                did, n = self.decks[i]
                leaf, where = parts(n)
                self._add(leaf, {"deck": did}, where)
            if tags:
                self._add(tx("Tags"))
            for i in tags:
                leaf, where = parts(self.tags[i])
                self._add(leaf, {"tag": self.tags[i]}, where)
            if not all_shown and not has_decks and not tags:
                self._add(tx("Nothing found"))
            elif len(tags) == LINKS_MAX:
                self._add(tx("Keep typing to narrow this down"))
        else:           # every deck as a tree, and tags as a tree
            shown_decks = exam_plan.visible_decks(self.decks, self._collapsed)
            if shown_decks:
                if self._parents:
                    action = tx("Expand all") if self._collapsed else tx("Collapse all")
                    self._add(tx("Decks"), tree={"kind": "decks_hdr", "action": action})
                else:
                    self._add(tx("Decks"))
                for did, n in shown_decks:
                    leaf, where = parts(n)
                    tree = {"kind": "deck", "name": n, "parent": n in self._parents, "collapsed": n in self._collapsed, "count": self._deck_counts.get(n, 0)} if self._parents else None
                    self._add(leaf, {"deck": did}, "", 14 * n.count("::") if self._parents else 0, tree=tree)
            shown_tags = exam_plan.visible_tags(self.tags, self._collapsed_tags)[:LINKS_MAX] if self.tags else []
            if shown_tags:
                if self._tag_parents:
                    t_action = tx("Expand all") if self._collapsed_tags else tx("Collapse all")
                    self._add(tx("Tags"), tree={"kind": "tags_hdr", "action": t_action})
                else:
                    self._add(tx("Tags"))
                for t in shown_tags:
                    leaf, where = parts(t)
                    tree = {"kind": "tag", "name": t, "parent": t in self._tag_parents, "collapsed": t in self._collapsed_tags, "count": self._tag_counts.get(t, 0)} if self._tag_parents else None
                    self._add(leaf, {"tag": t}, "", 14 * t.count("::") if self._tag_parents else 0, tree=tree)
            if len(shown_tags) == LINKS_MAX:
                self._add(tx("Keep typing to narrow this down"))
            elif self.tags and not q and len(shown_tags) < len(self.tags):
                self._add(tx("Type to find more tags"))
        if select_name:
            for i in range(self.list.count()):
                t = self.list.item(i).data(_ROLE_TREE)
                if t and t.get("name") == select_name and (select_kind is None or t.get("kind") == select_kind):
                    self.list.setCurrentRow(i)
                    break
        elif select_link is not None:
            for i in range(self.list.count()):
                if self.list.item(i).data(_ROLE_LINK) == select_link:
                    self.list.setCurrentRow(i)
                    break
        elif q:
            self._step(1)
        if keep_scroll is not None:
            sb = self.list.verticalScrollBar()
            sb.setValue(min(keep_scroll, sb.maximum()))
        else:
            self.list.scrollToTop()

    def _toggle(self, kind: str, name: str) -> None:
        coll = self._collapsed_tags if kind == "tag" else self._collapsed
        if name in coll:
            coll.discard(name)
        else:
            coll.add(name)
        scroll = self.list.verticalScrollBar().value()
        self.fill(self.find.text(), keep_scroll=scroll, select_name=name, select_kind=kind)

    def _toggle_all(self, kind: str) -> None:
        coll, parents = (self._collapsed_tags, self._tag_parents) if kind == "tag" else (self._collapsed, self._parents)
        if coll:
            coll.clear()
        else:
            coll.update(parents)
        scroll = self.list.verticalScrollBar().value()
        self.fill(self.find.text(), keep_scroll=scroll)

    def _hit_tree_action(self, it, pos):
        tree = it.data(_ROLE_TREE)
        if not tree:
            return None
        rect = self.list.visualItemRect(it)
        kind = tree.get("kind")
        if kind in ("decks_hdr", "tags_hdr") and tree.get("action"):
            aw = max(80, self.list.fontMetrics().horizontalAdvance(tree["action"]) + 16)
            if pos.x() >= rect.right() - aw:
                return ("toggle_all", "tag" if kind == "tags_hdr" else "deck")
        elif kind in ("deck", "tag") and tree.get("parent"):
            indent = it.data(_ROLE_INDENT) or 0
            if pos.x() < rect.left() + 8 + indent + _CHEVRON_W + 2:
                return ("toggle", (kind, tree["name"]))
        return None

    def _step(self, by: int) -> None:
        i = self.list.currentRow() + by
        while 0 <= i < self.list.count():
            if self.list.item(i).data(_ROLE_LINK):
                self.list.setCurrentRow(i)
                return
            i += by

    def _choose(self, it) -> None:
        if it is not None and it.data(_ROLE_LINK):
            self._done(it.data(_ROLE_LINK))

    def _done(self, link) -> None:
        self.close()
        self.picked(link)

    def eventFilter(self, w, e) -> bool:
        if w is self.list.viewport():
            et = e.type()
            if et == QEvent.Type.MouseMove:
                pos = e.position().toPoint() if hasattr(e, "position") else e.pos()
                it = self.list.itemAt(pos)
                act = self._hit_tree_action(it, pos) if it is not None else None
                if act is not None:
                    self.list.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
                else:
                    self.list.viewport().unsetCursor()
                return False
            if et in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick) and e.button() == Qt.MouseButton.LeftButton:
                pos = e.position().toPoint() if hasattr(e, "position") else e.pos()
                it = self.list.itemAt(pos)
                act = self._hit_tree_action(it, pos) if it is not None else None
                if act is not None:
                    self._swallow_release = True
                    if act[0] == "toggle_all":
                        self._toggle_all(act[1])
                    else:
                        self._toggle(act[1][0], act[1][1])
                    return True
                self._swallow_release = False
            elif et == QEvent.Type.MouseButtonRelease and e.button() == Qt.MouseButton.LeftButton:
                if self._swallow_release:
                    self._swallow_release = False
                    return True
            return False
        if e.type() == QEvent.Type.KeyPress:
            k = e.key()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self._step(1 if k == Qt.Key.Key_Down else -1)
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._choose(self.list.currentItem())
                return True
            if k == Qt.Key.Key_Escape:
                self.close()
                return True
            if k in (Qt.Key.Key_Right, Qt.Key.Key_Left) and not self.find.text().strip():
                cur = self.list.currentItem()
                tree = cur.data(_ROLE_TREE) if cur is not None else None
                if tree and tree.get("kind") in ("deck", "tag"):
                    kind, name = tree["kind"], tree["name"]
                    if k == Qt.Key.Key_Right:
                        if tree.get("parent") and tree.get("collapsed"):
                            self._toggle(kind, name)
                            return True
                        if tree.get("parent") and not tree.get("collapsed"):
                            self._step(1)
                            return True
                    if k == Qt.Key.Key_Left:
                        if tree.get("parent") and not tree.get("collapsed"):
                            self._toggle(kind, name)
                            return True
                        for anc in exam_plan.tree_ancestors(name):
                            for i in range(self.list.count()):
                                t = self.list.item(i).data(_ROLE_TREE)
                                if t and t.get("kind") == kind and t.get("name") == anc:
                                    self.list.setCurrentRow(i)
                                    self.list.scrollToItem(self.list.item(i))
                                    return True
        return super().eventFilter(w, e)

    def open_under(self, w, width: int) -> None:
        self.setFixedSize(width + 28, 360)
        p = w.mapToGlobal(QPoint(-14, w.height() - 3))
        scr = w.screen().availableGeometry() if w.screen() else None
        if scr is not None:
            if p.y() + self.height() > scr.bottom():
                p.setY(max(scr.top(), w.mapToGlobal(QPoint(0, 0)).y() - self.height() + 16))
            p.setX(max(scr.left(), min(p.x(), scr.right() - self.width())))
        self.move(p)
        self.show()
        self.find.setFocus()

    def open_at(self, pos, width: int = 300) -> None:
        self.setFixedSize(width + 28, 360)
        p = QPoint(pos.x() - self.width() // 2, pos.y() + 8)
        scr = self.parent().screen().availableGeometry() if self.parent() and self.parent().screen() else None
        if scr is not None:
            if p.y() + self.height() > scr.bottom():
                p.setY(max(scr.top(), pos.y() - self.height() - 8))
            p.setX(max(scr.left(), min(p.x(), scr.right() - self.width())))
        self.move(p)
        self.show()
        self.find.setFocus()


class LeadRow(QAbstractButton):
    """One choice: how long before the exam, the date that is, and a tick on the one in use.
    Faded when that date has passed."""

    def __init__(self, text: str, date: str, on: bool, pal: dict):
        super().__init__()
        self.setText(text)
        self.date, self.on, self.pal = date, on, pal
        self.setFixedHeight(28)
        self.setAccessibleName(f"{text}, {date}")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self) -> QSize:
        return QSize(222, 28)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isEnabled() and (self.on or self.underMouse() or self.hasFocus()):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.pal["accent_soft" if self.on else "hover"]))
            p.drawRoundedRect(QRectF(self.rect()), 6, 6)
        f, r = p.font(), self.rect().adjusted(28, 0, -10, 0)
        mid = Qt.AlignmentFlag.AlignVCenter
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(self.pal["text" if self.isEnabled() else "faint"]))
        p.drawText(r, int(Qt.AlignmentFlag.AlignLeft | mid), self.text())
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor(self.pal["sub" if self.isEnabled() else "faint"]))
        p.drawText(r, int(Qt.AlignmentFlag.AlignRight | mid), self.date)
        if self.on:
            y = self.height() / 2
            p.setPen(QPen(QColor(self.pal["accent"]), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline([QPointF(10, y + .5), QPointF(13.2, y + 3.7), QPointF(19, y - 3.2)])
        p.end()


class LeadPopup(QFrame):
    """How long before the exam to start the last new card: the usual choices, or any number of days."""

    def __init__(self, parent, now: int, exam: datetime.date, today: datetime.date, pal: dict, night: bool):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.picked = lambda n: None
        room = max(1, (exam - today).days)
        now = now if now <= room else 1         # as the plan does once that day has passed
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 14, 20)         # room for the shadow
        card = QFrame(self)
        card.setObjectName("hmLeads")
        card.setStyleSheet(f"#hmLeads {{ background: {pal['card']}; border: 1px solid {pal['border2']}; border-radius: 10px; }}"
                           f"#hmLeads QLabel {{ color: {pal['text']}; font-size: 13px; }}")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(0, 0, 0, 120 if night else 60))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)
        v = QVBoxLayout(card)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(1)
        self.rows = {}
        for n in exam_plan.LEADS:
            text = lead_text(n)
            ok = n <= room
            row = LeadRow(text, _short(exam - datetime.timedelta(days=n), today) if ok else tx("passed"), n == now, pal)
            row.setEnabled(ok)
            row.clicked.connect(lambda _c=False, n=n: self._pick(n))
            v.addWidget(row)
            self.rows[n] = row
        line = QFrame()
        line.setObjectName("hmLine")
        v.addSpacing(5)
        v.addWidget(line)
        v.addSpacing(5)
        own = QHBoxLayout()
        own.setContentsMargins(28, 0, 10, 2)
        own.setSpacing(8)
        self.days = QSpinBox()
        self.days.setRange(1, room)
        self.days.setValue(now)
        self.days.setFixedWidth(62)
        self.days.setAccessibleName(tx("Days before"))
        self.days.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self.unit = QLabel()
        self.days.valueChanged.connect(self._typed)
        self.days.lineEdit().returnPressed.connect(self.close)
        own.addWidget(self.days)
        own.addWidget(self.unit)
        own.addStretch(1)
        v.addLayout(own)
        self._unit(now)

    def _unit(self, n: int) -> None:
        self.unit.setText(txn(n, "day before", "days before"))

    def _typed(self, n: int) -> None:
        """The plan behind follows as the number changes."""
        self._unit(n)
        for k, row in self.rows.items():
            row.on = k == n
            row.update()
        self.picked(n)

    def _pick(self, n: int) -> None:
        self.close()
        self.picked(n)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(e)

    def open_at(self, p: QPoint) -> None:
        self.adjustSize()
        x, y = p.x() - 14 - 28, p.y() - 4
        scr = self.parentWidget().screen()
        if scr is not None:
            a = scr.availableGeometry()
            x = max(a.left(), min(x, a.right() - self.width()))
            y = max(a.top(), min(y, a.bottom() - self.height()))
        self.move(x, y)
        self.show()


class _Page(QScrollArea):
    """The window's page: as tall as what's in it, scrolling only when the screen is shorter."""

    def sizeHint(self) -> QSize:
        w, lay = self.widget(), self.widget().layout()
        hint = w.sizeHint()
        if lay.hasHeightForWidth():         # wrapped text: as tall as it is at this width
            hint.setHeight(lay.totalHeightForWidth(self.window().width()))
        return hint


class DueChart(QWidget):
    """Cards due each day from today on, with a dot under each exam."""

    H, FOOT = 56, 26

    def __init__(self, pal: dict, night: bool):
        super().__init__()
        self.pal, self.bar = pal, QColor("#4a5fb8" if night else "#8fa2ea")
        self.due, self.marks, self.today = [], [], None
        self.setFixedHeight(self.H + self.FOOT)
        self.setMouseTracking(True)

    def set(self, due: list, marks: list, today: datetime.date) -> None:
        """due: a count per day; marks: [(day number, color)]"""
        self.due, self.marks, self.today = due, marks, today
        self.update()

    def labels(self, fm) -> list:
        """[(left, text)] under the chart: today, the exams that fit, and the last day."""
        n, w = len(self.due), self.width()
        name = lambda i: tx("Today") if i == 0 else _short(self.today + datetime.timedelta(days=i), self.today)
        last = w - fm.horizontalAdvance(name(n - 1))
        out, edge = [(0, tx("Today"))], fm.horizontalAdvance(tx("Today")) + 8
        for i in sorted({i for i, _c in self.marks if 0 < i < n - 1}):
            tw = fm.horizontalAdvance(name(i))
            x = (i + .5) * w / n - tw / 2
            if x >= edge and x + tw + 8 <= last:
                out.append((x, name(i)))
                edge = x + tw + 8
        return out + [(last, name(n - 1))]

    def paintEvent(self, _e) -> None:
        if not self.due:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n, w = len(self.due), self.width()
        step, top = w / n, max(max(self.due), 1)
        gap = min(1.8, step * .3)
        on = {i for i, _c in self.marks}
        soft = QColor(self.bar)
        soft.setAlphaF(.62)
        p.setPen(Qt.PenStyle.NoPen)
        for i, v in enumerate(self.due):
            if v > 0:
                h = max(2.0, v / top * (self.H - 2))
                p.setBrush(self.bar if i in on else soft)
                p.drawRoundedRect(QRectF(i * step + gap / 2, self.H - h, step - gap, h), 1.4, 1.4)
        for i, c in self.marks:
            p.setBrush(QColor(c))
            p.drawEllipse(QPointF(min(max((i + .5) * step, 3), w - 3), self.H + 6), 3, 3)
        f = p.font()
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(self.pal["sub"]))
        for x, text in self.labels(p.fontMetrics()):
            p.drawText(QPointF(x, self.H + self.FOOT - 4), text)
        p.end()

    def mouseMoveEvent(self, e) -> None:
        i = int(e.position().x() / max(1, self.width()) * len(self.due)) if self.due else -1
        if 0 <= i < len(self.due):
            d = self.today + datetime.timedelta(days=i)
            v = self.due[i]
            QToolTip.showText(e.globalPosition().toPoint(), lang.short_day(d, weekday=True) + ": " + txn(v, "{n} card", "{n} cards"), self)


class ExamWindow(QDialog):
    def __init__(self, date_str: str, note: str, exams: dict, today: datetime.date, due, night: bool, pal: dict,
                 css: str, accent: str, parent=None):
        """due(days) -> cards due on each of the next days, today first."""
        super().__init__(parent)
        self.setObjectName("hmSettings")
        self.day = datetime.date.fromisoformat(date_str)
        self.exams, self.today, self._due = exams, today, due
        self.night, self.pal, self.accent = night, pal, accent
        self.rows, self._due_n = [], None
        self.col = self._collection()
        self._known, self._recalls, self._choices = {}, {}, None      # linked decks and tags: their numbers
        self._collapsed_decks, self._collapsed_tags = None, None
        self.see = None         # (cards, the list's name): open them once this window has saved
        name = lang.long_day(self.day, abs((self.day - today).days) > 300)
        self.setWindowTitle(name)
        self.resize(444, self.height())
        self.setMinimumWidth(min(444, self.screen().availableGeometry().width()) if self.screen() else 444)
        self.setStyleSheet(css + _CSS.format(**pal))

        body = QWidget()
        body.setObjectName("hmPageBody")
        v = QVBoxLayout(body)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(7)
        head = QHBoxLayout()
        title, when = QLabel(name), QLabel(days_away(self.day, today))
        title.setObjectName("hmPageTitle")
        when.setObjectName("hmWhen")
        head.addWidget(title)
        head.addStretch()
        head.addWidget(when, 0, Qt.AlignmentFlag.AlignBottom)
        v.addLayout(head)
        v.addSpacing(5)

        # this day's exams
        card, box = self._card(12, 11)
        self.box = QVBoxLayout()
        self.box.setSpacing(8)
        box.addLayout(self.box)
        box.setSpacing(8)
        add = QToolButton()
        add.setObjectName("hmAdd")
        add.setText("+ " + tx("Add exam"))
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(lambda: self.add_row(focus=True))
        box.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)
        v.addWidget(card)

        # the plan for exams with a linked deck or tag
        self.plans = QWidget()
        self.plan_box = QVBoxLayout(self.plans)
        self.plan_box.setContentsMargins(0, 0, 0, 0)
        self.plan_box.setSpacing(7)
        v.addWidget(self.plans)

        # what's ahead: the chart, and the exams under it
        self.ahead = QWidget()
        av = QVBoxLayout(self.ahead)
        av.setContentsMargins(0, 0, 0, 0)
        av.setSpacing(7)
        av.addWidget(self._section(tx("Coming up")))
        up, ub = self._card(0, 0)
        ub.setSpacing(0)
        self.chart_box = QWidget()
        cb = QVBoxLayout(self.chart_box)
        cb.setContentsMargins(13, 10, 13, 8)
        cb.setSpacing(7)
        cap = QLabel(tx("Cards due each day"))
        cap.setObjectName("hmCap")
        self.chart = DueChart(pal, night)
        cb.addWidget(cap)
        cb.addWidget(self.chart)
        self.line = QFrame()
        self.line.setObjectName("hmLine")
        ub.addWidget(self.chart_box)
        ub.addWidget(self.line)
        self.list = QVBoxLayout()
        self.list.setContentsMargins(4, 4, 4, 4)
        self.list.setSpacing(0)
        ub.addLayout(self.list)
        av.addWidget(up)
        v.addWidget(self.ahead)

        v.addWidget(self._section(tx("Note")))
        self.text = Note()
        self.text.setObjectName("hmNote")
        self.text.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)       # the border shows focus
        self.text.setPlaceholderText(tx("Add a note for this day"))
        self.text.setPlainText(note)
        self.text.setTabChangesFocus(True)
        self.text.setMinimumHeight(64)
        self.text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        v.addWidget(self.text, 1)

        foot = QWidget()
        foot.setObjectName("hmFooter")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(16, 10, 16, 10)
        fl.addStretch()
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        btns.button(QDialogButtonBox.StandardButton.Save).setObjectName("hmPrimary")
        btns.button(QDialogButtonBox.StandardButton.Cancel).setObjectName("hmGhost")
        fl.addWidget(btns)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.page = _Page()
        self.page.setObjectName("hmPage")
        self.page.setWidgetResizable(True)
        self.page.setFrameShape(QFrame.Shape.NoFrame)
        self.page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.page.setWidget(body)
        layout.addWidget(self.page, 1)
        layout.addWidget(foot)

        for e in as_list(exams.get(date_str)):
            self.add_row(str(e.get("label", "Exam")), e.get("color", RED), extra=e)
        if not self.rows and not note:
            self.add_row(focus=True)
        self.refresh()

    def _card(self, x: int, y: int):
        card = QFrame()
        card.setObjectName("hmCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(x, y, x, y)
        return card, lay

    def _section(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("hmSection")
        return lbl

    def _icon(self, name: str, px: int, color: str = "") -> QIcon:
        """One of the page icons, for a button here."""
        from aqt.qt import QByteArray
        from . import icons
        svg = icons.icon(name).replace("currentColor", color or self.pal["sub"]).replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
        svg = svg.replace('width="1em" height="1em"', f'width="{px * 3}" height="{px * 3}"')
        pm = QPixmap()
        pm.loadFromData(QByteArray(svg.encode()), "SVG")
        return QIcon(pm)

    # --- this day's exams ---
    def add_row(self, label: str = "", color: str = RED, focus: bool = False, extra=None) -> dict:
        w = QWidget()
        both = QVBoxLayout(w)
        both.setContentsMargins(0, 0, 0, 0)
        both.setSpacing(5)
        lay = QHBoxLayout()
        lay.setSpacing(8)
        both.addLayout(lay)
        name = QLineEdit(label)
        name.setObjectName("hmField")
        name.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        name.setPlaceholderText(tx("Exam name"))
        name.setTextMargins(29, 0, 0, 0)
        dot = Dot(color if QColor(str(color)).isValid() else RED, 12, name)
        dot.setToolTip(tx("Color"))
        dot.setAccessibleName(tx("Color"))
        dot.move(6, 6)
        date = QPushButton()
        date.setObjectName("hmDate")
        date.setToolTip(tx("Change the date"))
        date.setIcon(self._icon("calendar", 13))
        date.setIconSize(QSize(13, 13))
        date.setCursor(Qt.CursorShape.PointingHandCursor)
        date.setAutoDefault(False)
        gone = QToolButton()
        gone.setObjectName("hmRemove")
        gone.setIcon(self._cross())
        gone.setIconSize(QSize(11, 11))
        gone.setToolTip(tx("Remove"))
        gone.setAccessibleName(tx("Remove"))
        gone.setCursor(Qt.CursorShape.PointingHandCursor)
        gone.setStyleSheet("QToolButton { border: none; background: transparent; padding: 4px; }")
        lay.addWidget(name, 1)
        lay.addWidget(date)
        lay.addWidget(gone)
        row = {"w": w, "name": name, "dot": dot, "date": date, "day": self.day, "extra": dict(extra or {})}
        both.addWidget(self._link_line(row))
        self._show_date(row)
        dot.clicked.connect(lambda: self._pick_color(row))
        date.clicked.connect(lambda: self._pick_date(row))
        gone.clicked.connect(lambda: self.remove_row(row))
        name.textChanged.connect(lambda _t: self.refresh())
        self.rows.append(row)
        self.box.addWidget(w)
        name.setCursorPosition(0)       # a long name shows its start
        self._show_link(row)
        if focus:
            name.setFocus()
        self.refresh()
        return row

    def remove_row(self, row: dict) -> None:
        self.rows.remove(row)
        self.box.removeWidget(row["w"])
        row["w"].hide()
        row["w"].deleteLater()
        self.refresh()

    # --- the deck or tag an exam is about, and its plan ---
    @staticmethod
    def _collection():
        try:
            from aqt import mw
            return mw.col
        except Exception:
            return None

    def _link(self, row: dict):
        return exam_plan.clean_link(row["extra"].get("link"))

    def _numbers(self, link: dict, recall: bool = False):
        """The link's numbers, read once while this window is open; None when that failed."""
        kept, read = (self._recalls, exam_plan.recall) if recall else (self._known, exam_plan.load)
        key = str(link)
        if key not in kept:
            try:
                kept[key] = read(self.col, link)
            except Exception:
                import traceback
                traceback.print_exc()
                kept[key] = None
        return kept[key]

    def _link_line(self, row: dict) -> QWidget:
        w = row["line"] = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(5, 0, 0, 0)
        lay.setSpacing(7)
        icon = row["link_icon"] = QLabel()
        name = row["link_name"] = Name("")
        name.setObjectName("hmName")
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setMinimumWidth(30)
        change = row["link_btn"] = QToolButton()
        change.setObjectName("hmLink")
        change.setCursor(Qt.CursorShape.PointingHandCursor)
        change.clicked.connect(lambda: self._pick_link(row))
        lay.addWidget(icon)
        lay.addWidget(name)
        lay.addWidget(change)
        lay.addStretch(1)
        return w

    def _show_link(self, row: dict) -> None:
        link = self._link(row)
        text = ""
        if link and self.col is not None:
            text = exam_plan.name(self.col, link) or tx("Deck not found")
        row["line"].setVisible(self.col is not None and row["day"] >= self.today)
        row["link_icon"].setPixmap(self._icon("layers" if link and "deck" in link else "tag", 13,
                                              "" if link else self.pal["accent"]).pixmap(QSize(13, 13)))
        row["link_name"].setText(text)
        row["link_name"].setVisible(bool(text))
        row["link_name"].setToolTip(str(link["tag"]).replace("::", " › ") if link and "tag" in link else text)
        btn = row["link_btn"]
        btn.setText(tx("Change") if link else tx("Link a deck or tag"))
        btn.setProperty("hmNew", not link)
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _pick_link(self, row: dict) -> None:
        if self._choices is None:
            self._choices = exam_plan.choices(self.col)
        cur = self._link(row)
        pop = LinkPopup(self, self._choices, cur is not None, self.pal, self.night,
                        current=cur, collapsed_decks=self._collapsed_decks, collapsed_tags=self._collapsed_tags)
        self._collapsed_decks, self._collapsed_tags = pop._collapsed, pop._collapsed_tags
        pop.picked = lambda link: self.set_link(row, link)
        self._pop = pop
        pop.open_under(row["line"], row["w"].width())

    def set_link(self, row: dict, link) -> None:
        link = exam_plan.clean_link(link)
        if link is None:
            row["extra"].pop("link", None)
            row["extra"].pop("lead", None)
            row["extra"].pop("suspended", None)
        else:
            row["extra"]["link"] = link
            if not row["name"].text().strip():      # an exam without a name isn't saved
                row["name"].setText(exam_plan.name(self.col, link).split(" › ")[-1])
        self._show_link(row)
        self.refresh()

    def set_lead(self, row: dict, days: int) -> None:
        row["extra"]["lead"] = days
        self.refresh()

    def set_suspended(self, row: dict, count: bool) -> None:
        if count:
            row["extra"].pop("suspended", None)
        else:
            row["extra"]["suspended"] = False
        self.refresh()

    def _pick_lead(self, row: dict, by=None, x: int = 0) -> None:
        """by, x: the text it opens under, and how far along it."""
        now = exam_plan.clean_lead(row["extra"].get("lead"))
        pop = LeadPopup(self, now, row["day"], self.today, self.pal, self.night)
        pop.picked = lambda n: self.set_lead(row, n)
        self._pop = pop
        pop.open_at(by.mapToGlobal(QPoint(x, by.height())) if by is not None else QCursor.pos())

    def _show_plans(self) -> None:
        rows = [r for r in self.rows if self._link(r) and r["day"] >= self.today] if self.col is not None else []
        key = [(id(r), str(self._link(r)), r["day"], r["extra"].get("lead"), r["extra"].get("suspended"), r["name"].text() if len(rows) > 1 else "") for r in rows]
        if key == getattr(self, "_plan_key", None):
            return
        self._plan_key = key
        while self.plan_box.count():
            w = self.plan_box.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        cards = [(r, c) for r in rows if (c := self._plan_card(r)) is not None]
        for i, (r, c) in enumerate(cards):
            if len(cards) > 1 or i == 0:
                self.plan_box.addWidget(self._section(tx("Plan") if len(cards) == 1 else tx("Plan for {name}", name=r["name"].text().strip() or tx("this exam"))))
            self.plan_box.addWidget(c)
        self.plans.setVisible(bool(cards))
        self.text.tall = 64 if cards else 102        # room for the plan
        self.text.updateGeometry()

    def _text(self, text: str, name: str, wrap: bool = False) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName(name)
        lbl.setWordWrap(wrap)
        return lbl

    def _plan_card(self, row: dict):
        link = self._link(row)
        d = self._numbers(link)
        if d is None or not exam_plan.name(self.col, link):
            return None
        card, box = self._card(13, 12)
        box.setSpacing(0)
        held, d = d["held"], exam_plan.counted(d, row["extra"])
        if not d["n"]:
            box.addWidget(self._text(tx("Every card here is suspended.") if d["suspended"] else tx("No cards here."), "hmSay", True))
            if held:
                box.addSpacing(4)
                box.addWidget(self._held_line(row, held))
            return card
        p = exam_plan.plan(d, self.today, row["day"], exam_plan.clean_lead(row["extra"].get("lead")))
        say = ""        # with {day} and {lead} still in it
        if not d["new"]:
            big = txn(d["n"], "The only card is started", "All {n} cards started")
        elif p is None:
            big = txn(d["new"], "{n} card not started", "{n} cards not started")
        elif p["few"]:
            big = txn(d["new"], "{n} new card left", "{n} new cards left")
            say = txn(d["new"], "Start it by {day}, {lead} the exam.", "Start the last one by {day}, {lead} the exam.")
        else:
            big = (txn(p["per"], "{n} new card today", "{n} new cards today") if p["end"] == self.today else
                   txn(p["per"], "{n} new card a day", "{n} new cards a day"))
            say = txn(d["new"], "Starts the last one by {day}, {lead} the exam.", "Starts the last {n} by {day}, {lead} the exam.")
        box.addWidget(self._text(big, "hmBig"))
        if say:
            when = tx("today") if p["end"] == self.today else _short(p["end"], self.today)
            say = html.escape(say.replace("{day}", when))
            lead = self._text(say.replace("{lead}", f'<a href="lead" style="color: {self.pal["text"]};">{_lead_in(p["lead"])}</a>'), "hmSay", True)
            lead.setTextFormat(Qt.TextFormat.RichText)
            x = lead.fontMetrics().horizontalAdvance(html.unescape(say.split("{lead}")[0]))
            lead.linkActivated.connect(lambda _l: self._pick_lead(row, lead, x))
            box.addSpacing(3)
            box.addWidget(lead)
        box.addSpacing(11)
        soft = QColor(self.pal["accent"])
        soft.setAlphaF(.42)
        colors = (QColor(self.pal["accent"]), soft, QColor(self.pal["border2"]))
        box.addWidget(StartedBar((d["mature"], d["young"], d["new"]), colors))
        box.addSpacing(7)
        legend = QHBoxLayout()
        legend.setSpacing(5)
        for n, word, c in zip((d["mature"], d["young"], d["new"]), ("{n} mature", "{n} young or learning", "{n} new"), colors):
            mark = Swatch(c)
            legend.addWidget(mark)
            legend.addWidget(self._text(txn(n, word, word), "hmLeg"))
            legend.addSpacing(9)
        legend.addStretch(1)
        box.addLayout(legend)
        if held:
            box.addSpacing(4)
            box.addWidget(self._held_line(row, held))
        if p is not None and d["new"] > exam_plan.FEW * d["n"]:
            self._add_pace(box, d, p)
        else:
            self._add_recall(box, link)
        return card

    def _held_line(self, row: dict, n: int) -> QLabel:
        """New cards still suspended, and whether the plan counts them."""
        on = row["extra"].get("suspended", True)
        text = (txn(n, "Includes {n} new card still suspended.", "Includes {n} new cards still suspended.") if on else
                txn(n, "{n} new card still suspended, not counted.", "{n} new cards still suspended, not counted."))
        lbl = self._text(f'{text} <a href="held" style="color: {self.pal["text"]};">'
                         f'{tx("Leave out") if on else tx("Include")}</a>', "hmLeg", True)
        lbl.setTextFormat(Qt.TextFormat.RichText)
        lbl.linkActivated.connect(lambda _l: self.set_suspended(row, not on))
        return lbl

    def _rule(self, box) -> None:
        line = QFrame()
        line.setObjectName("hmLine")
        box.addSpacing(11)
        box.addWidget(line)
        box.addSpacing(11)

    def _add_pace(self, box, d: dict, p: dict) -> None:
        pace = exam_plan.pace(d, self.today)
        n, end = pace["week"], pace["end"]
        if not n:
            text = tx("You haven't started any of these this past week.")
        else:
            text = txn(round(n / 7), "You started {n} a day this past week.", "You started {n} a day this past week.") if n >= 7 else tx("You started {n} this past week.", n=n)
            far = (end - self.today).days > 366
            text += ("" if lang.code == "zh" else " ") + (tx("At that pace you'd finish in over a year.") if far else
                                 tx("At that pace you'd finish today.") if end == self.today else
                                 tx("At that pace you'd finish on {day}.", day=_short(end, self.today)))
        late = end is None or end > p["end"]
        self._rule(box)
        row = QHBoxLayout()
        row.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(self._icon("clock", 14, ("#e0a33e" if self.night else "#a86a00") if late else "").pixmap(QSize(14, 14)))
        icon.setContentsMargins(0, 1, 0, 0)
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        said = self._text(text, "hmPace", True)
        row.addWidget(said, 1)
        box.addLayout(row)

    def _add_recall(self, box, link: dict) -> None:
        r = self._numbers(link, recall=True)
        if not r:
            return
        self._rule(box)
        pct = lambda x: f"{round(100 * x)}%"
        head = QHBoxLayout()
        head.addWidget(self._text(tx("Lowest recall, last {n} days" if r["topics"] else "Recall, last {n} days", n=exam_plan.RECALL_DAYS), "hmCap"))
        head.addStretch(1)
        head.addWidget(self._text(tx("Overall: {pct}", pct=pct(r["recall"])) if r["topics"] else pct(r["recall"]), "hmCap"))
        box.addLayout(head)
        box.addSpacing(3)
        for t in r["topics"]:
            w = QWidget()
            row = QHBoxLayout(w)
            row.setContentsMargins(0, 4, 0, 4)
            row.setSpacing(10)
            name = Name(t["name"])
            name.setObjectName("hmName")
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            name.setToolTip(t["name"])
            share = self._text(pct(t["recall"]), "hmPct")
            share.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            share.setMinimumWidth(34)
            red = "" if not t["low"] else f"color: {'#ef7d72' if self.night else '#c8463a'};"
            share.setStyleSheet(f"font-weight: 600; {red}")
            row.addWidget(name, 1)
            row.addWidget(self._text(txn(len(t["missed"]), "{n} card missed", "{n} cards missed"), "hmLeg"))
            row.addWidget(share)
            box.addWidget(w)
        n = len(r["missed"])
        if n:
            see = QToolButton()
            see.setObjectName("hmAdd")
            see.setStyleSheet("margin-left: -4px;")     # in line with the rows
            see.setText(txn(n, "See the missed card", "See the {n} missed cards"))
            see.setCursor(Qt.CursorShape.PointingHandCursor)
            see.clicked.connect(lambda: self._see(r["missed"], exam_plan.name(self.col, link)))
            box.addSpacing(3)
            box.addWidget(see, 0, Qt.AlignmentFlag.AlignLeft)

    def _see(self, ids: list, name: str) -> None:
        """Save and close, so the cards can open in a window of their own."""
        self.see = (ids, tx("Missed in {name}", name=name.split(" › ")[-1]))
        self.accept()

    def _cross(self) -> QIcon:
        pm = QPixmap(33, 33)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(self.pal["sub"]), 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(6, 6, 27, 27)
        p.drawLine(27, 6, 6, 27)
        p.end()
        return QIcon(pm)

    def _show_date(self, row: dict) -> None:
        row["date"].setText(" " + _short(row["day"], self.today))

    def _own_color(self):
        """The last color you picked yourself: in this window, else on your latest exam with one."""
        preset = {c.lower() for c in COLORS}
        used = [r["dot"].color for r in reversed(self.rows)]
        for d in sorted(self.exams, reverse=True):
            used += [e.get("color") for e in as_list(self.exams[d])]
        return next((c for c in used if isinstance(c, str) and c.lower() not in preset and QColor(c).isValid()), None)

    def _pick_color(self, row: dict) -> None:
        dot = row["dot"]
        pop = ColorPopup(self, dot.color, self._own_color(), self.pal, self.night)
        dot.set(ring=True)
        pop.closed = lambda: dot.set(ring=False)

        def picked(c):
            if c is None:       # after the popup has closed
                QTimer.singleShot(0, lambda: self._custom(row))
            else:
                self.set_color(row, c)
        pop.picked = picked
        self._pop = pop         # kept while it's open
        pop.open_under(dot)

    def _custom(self, row: dict) -> None:
        c = QColorDialog.getColor(QColor(row["dot"].color), self, tx("Exam color"))
        if c.isValid():
            self.set_color(row, c.name())

    def set_color(self, row: dict, color: str) -> None:
        row["dot"].set(color)
        self.refresh()

    def _pick_date(self, row: dict) -> None:
        from . import stats_view
        far = self.today + datetime.timedelta(days=366 * 5)
        pop = stats_view._DatePopup(self, tx("Exam date"), row["day"], None, max(far, row["day"]), self.night, self.accent)
        pop.picked = lambda d: d and self.set_day(row, d)
        self._pop = pop
        pop.open_at(row["date"].mapToGlobal(QPoint(row["date"].width() // 2, row["date"].height())))

    def set_day(self, row: dict, d: datetime.date) -> None:
        row["day"] = d
        self._show_date(row)
        self._show_link(row)
        self.refresh()

    # --- what's ahead ---
    def upcoming(self) -> list:
        """[(day, name, color, whether it's in the fields above)], soonest first."""
        out = [(r["day"], r["name"].text().strip(), r["dot"].color, True) for r in self.rows if r["name"].text().strip()]
        for k, v in self.exams.items():
            try:
                d = datetime.date.fromisoformat(k)
            except (TypeError, ValueError):
                continue
            if d != self.day:
                out += [(d, str(e.get("label", "Exam")), e.get("color", RED), False) for e in as_list(v)]
        return sorted((e for e in out if e[0] >= self.today), key=lambda e: e[0])

    def refresh(self) -> None:
        if not hasattr(self, "list"):
            return
        self._show_plans()
        ups = self.upcoming()
        self.ahead.setVisible(self.day >= self.today and bool(ups))
        while self.list.count():
            w = self.list.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        shown = ups[:LIST_MAX]
        rest = [e for e in ups[LIST_MAX:] if e[3]]
        if rest:        # this day's own are always in the list
            others = [e for e in shown if not e[3]]
            keep = max(0, LIST_MAX - len(rest) - (len(shown) - len(others)))
            shown = sorted([e for e in shown if e[3]] + others[:keep] + rest, key=lambda e: e[0])
        for d, name, color, here in shown:
            self.list.addWidget(self._up_row(d, name, color, here))
        if len(ups) > len(shown):
            more = QLabel(tx("and {n} more", n=len(ups) - len(shown)))
            more.setObjectName("hmMore")
            self.list.addWidget(more)
        if not self.ahead.isHidden():
            end = max([self.day] + [e[0] for e in shown])
            n = min(CHART_MAX, max(CHART_MIN, (end - self.today).days)) + 1
            if n != self._due_n:
                self._due_n, self._counts = n, self._due(n)
            has = any(self._counts)
            self.chart_box.setVisible(has)
            self.line.setVisible(has)
            self.chart.set(self._counts, [((e[0] - self.today).days, e[2]) for e in ups if (e[0] - self.today).days < n], self.today)
        key = (len(self.rows), self.list.count(), self.ahead.isHidden(), self._plan_key, [r["day"] < self.today for r in self.rows])
        if key != getattr(self, "_size_key", None):
            self._size_key = key
            QTimer.singleShot(0, self._fit)

    def _fit(self) -> None:
        """As tall as its contents, when a row comes or goes."""
        try:
            self.page.widget().layout().activate()
            self.page.updateGeometry()
            self.layout().activate()
            # wider only for a language whose words need it
            need = self.page.widget().minimumSizeHint().width() + self.width() - self.page.viewport().width()
            room = self.screen().availableGeometry().width() if self.screen() else need
            self.resize(max(self.width(), min(need, room)), self.sizeHint().height())
            if self.isVisible():
                from . import day_view
                day_view._fit_on_screen(self)
        except RuntimeError:        # closed meanwhile
            pass

    def _up_row(self, d: datetime.date, name: str, color: str, here: bool) -> QFrame:
        f = QFrame()
        f.setObjectName("hmUp")
        f.setProperty("hmOn", here)
        lay = QHBoxLayout(f)
        lay.setContentsMargins(5, 6, 9, 6)
        lay.setSpacing(6)
        dot = Dot(color if QColor(str(color)).isValid() else RED, 9)
        dot.setEnabled(False)
        dot.setCursor(Qt.CursorShape.ArrowCursor)
        dot.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        text = Name(name)
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        text.setToolTip(name if len(name) > 28 else "")
        day = QLabel(lang.short_day(d, abs((d - self.today).days) > 300, True))
        day.setObjectName("hmUpDate")
        day.setMinimumWidth(92)
        n = (d - self.today).days
        away = QLabel({0: tx("today"), 1: tx("tomorrow")}.get(n) or txn(n, "{n} day", "{n} days"))
        away.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        away.setMinimumWidth(62)
        lay.addWidget(dot)
        lay.addWidget(text, 1)
        lay.addWidget(day)
        lay.addWidget(away)
        return f

    # --- what to save ---
    def note(self) -> str:
        return self.text.toPlainText().strip()

    def result(self, exams=None) -> dict:
        """Every exam with this day's changes in; one moved to another day joins what's there.
        exams: the saved ones, read again just before saving."""
        out = as_dict(self.exams if exams is None else exams)
        out.pop(self.day.isoformat(), None)
        for r in self.rows:
            name = r["name"].text().strip()
            if name:
                k = r["day"].isoformat()
                out[k] = as_list(out.get(k)) + [{**r["extra"], "label": name, "color": r["dot"].color}]
        return out
