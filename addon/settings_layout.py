"""The Settings window's building blocks in the Elemental Browser's style: each setting as a row
(name on the left, its control on the right, a thin line between rows), segmented controls,
a deck picker that opens a searchable list, and the sidebar's icons.

The settings themselves are built as before, by the tabs in __init__.py; this only moves their
widgets into rows, so every control keeps its own signals and how it saves."""
import os
import re
import traceback

from aqt.qt import (QAbstractButton, QAbstractItemView, QButtonGroup, QCheckBox, QColor, QComboBox, QEvent,
                    QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QIcon, QLabel, QLayout, QLineEdit, QObject,
                    QPainter, QPixmap, QPushButton, QRectF, QScrollArea, QSize, QSizePolicy, QSlider, QStyle,
                    QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget, Qt)

from . import lang
from .lang import num, tx, txn

_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".switches")

# 24×24 line icons, drawn like the browser's
ICONS = {
    "general": '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    "theme": '<path d="M12 3a9 9 0 1 0 0 18c1 0 1.6-.8 1.6-1.6 0-.5-.2-.8-.4-1.1-.3-.3-.4-.7-.4-1.1 0-.9.7-1.6 1.6-1.6H16a5 5 0 0 0 5-5c0-4.1-4-7.6-9-7.6z"/><circle cx="7.5" cy="11" r="1"/><circle cx="11" cy="7.5" r="1"/><circle cx="15.5" cy="8.5" r="1"/>',
    "decks": '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>',
    "heatmap": '<rect x="4" y="4" width="4" height="4" rx="1"/><rect x="10" y="4" width="4" height="4" rx="1"/><rect x="16" y="4" width="4" height="4" rx="1"/><rect x="4" y="10" width="4" height="4" rx="1"/><rect x="10" y="10" width="4" height="4" rx="1"/><rect x="4" y="16" width="4" height="4" rx="1"/>',
    "decklist": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="5" cy="6" r="1"/><circle cx="5" cy="12" r="1"/><circle cx="5" cy="18" r="1"/>',
    "graphs": '<path d="M4 20V4M4 20h16M8 16v-4M12 16V8M16 16v-6"/>',
    "forecast": '<path d="M3 17l6-6 4 4 8-8M15 7h6v6"/>',
    "live": '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    "time": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3 2"/>',
    "pomodoro": '<circle cx="12" cy="13" r="7.5"/><path d="M12 5.5V3M9 5l3 1.5L15 5"/>',
    "notify": '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 21a2 2 0 0 0 4 0"/>',
    "anking": '<rect x="4" y="6" width="13" height="14" rx="2"/><path d="M8 3h10a2 2 0 0 1 2 2v12"/>',
    "ebrowser": '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/>',
    "abrowser": '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 10h16M10 10v9"/>',
    "feedback": '<path d="M5 5h14v10H9l-4 4z"/>',
    "thumb": '<path d="M7 10v12"/><path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/>',
    "support": '<path d="M7 10v12"/><path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/>',
    "history": '<path d="M4 12a8 8 0 1 0 2.4-5.7M4 4v4h4"/><path d="M12 8v4l3 2"/>',
    "reminders": '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
    "photo": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M21 16l-5-5-8 8"/>',
    "chev": '<path d="M9 6l6 6-6 6"/>',
    "down": '<path d="M7 10l5 5 5-5"/>',
    "up": '<path d="M7 14l5-5 5 5"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
}


_made = set()         # icon files known to be there
_nav_icons = {}       # (name, color, on_color) -> QIcon
_svg_icons = {}       # (name, color, width) -> QIcon (DPR-independent)


def _svg(name, color, width=1.8):
    path = os.path.join(_DIR, "i_%s_%s_%s.svg" % (name, color.lstrip("#"), str(width).replace(".", "")))
    if path not in _made and not os.path.exists(path):
        os.makedirs(_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 24 24" fill="none" '
                    'stroke="%s" stroke-width="%s" stroke-linecap="round" stroke-linejoin="round">%s</svg>'
                    % (color, width, ICONS[name]))
    _made.add(path)
    return path.replace("\\", "/")


def icon_path(name, color, width=1.8):
    try:
        return _svg(name, color, width)
    except Exception:
        return ""


def nav_icon(name, color, on_color):
    """A sidebar icon: gray, and in the accent color on the page you're on."""
    key = (name, color, on_color)
    cached = _nav_icons.get(key)
    if cached is not None:
        return cached
    ic = QIcon()
    try:
        ic.addFile(_svg(name, color), QSize(16, 16), QIcon.Mode.Normal)
        ic.addFile(_svg(name, on_color), QSize(16, 16), QIcon.Mode.Selected)
    except Exception:
        pass
    if not ic.isNull():
        _nav_icons[key] = ic
    return ic


def icon_pixmap(name, color, px, width=1.8):
    """Render a sidebar/row SVG icon via a DPR-independent cached QIcon."""
    key = (name, color, width)
    ic = _svg_icons.get(key)
    if ic is None:
        p = icon_path(name, color, width)
        ic = QIcon(p) if p else QIcon()
        if not ic.isNull():
            _svg_icons[key] = ic
    return ic.pixmap(px, px) if not ic.isNull() else QPixmap()


def check_box_icons(night, accent):
    """{state: path} of a plain square checkbox (for the few checkboxes that aren't switches)."""
    os.makedirs(_DIR, exist_ok=True)
    edge = "#3a3f48" if night else "#c3c8d0"
    out = {}
    for state in ("on", "off"):
        name = "cb_%s_%s_%s.svg" % (state, "n" if night else "d", accent.lstrip("#"))
        path = os.path.join(_DIR, name)
        if not os.path.exists(path):
            if state == "on":
                body = ('<rect x="1" y="1" width="30" height="30" rx="8" fill="%s"/>'
                        '<path d="M9 16.5l5 5 9-11" fill="none" stroke="#fff" stroke-width="3.4" '
                        'stroke-linecap="round" stroke-linejoin="round"/>' % accent)
            else:
                body = '<rect x="2" y="2" width="28" height="28" rx="7" fill="none" stroke="%s" stroke-width="2.4"/>' % edge
            with open(path, "w", encoding="utf-8") as f:
                f.write('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">%s</svg>' % body)
        out[state] = path.replace("\\", "/")
    return out


def _xhidden(w):
    """Hidden on purpose (not just because a parent isn't showing yet)."""
    return w.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide) and \
        w.testAttribute(Qt.WidgetAttribute.WA_WState_Hidden)


class _Follow(QObject):
    """A row shows while any of its settings does, and a row's name greys out with its switch."""

    def __init__(self, row, keys, label=None, switch=None):
        super().__init__(row)
        self.row, self.keys, self.label, self.switch = row, keys, label, switch

    def sync(self):
        self.row.setVisible(any(not _xhidden(k) for k in self.keys))

    def eventFilter(self, obj, e):
        t = e.type()
        if t in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self.sync()
        elif t == QEvent.Type.EnabledChange and self.label is not None:
            self.grey()
        return False

    def grey(self):
        if self.switch is not None:
            self.label.setEnabled(self.switch.isEnabled())
        else:
            ks = [k for k in self.keys if k is not self.label]
            if ks:
                self.label.setEnabled(any(k.isEnabled() for k in ks))


class _Click(QObject):
    """Clicking a row's name flips its switch."""

    def __init__(self, label, switch):
        super().__init__(label)
        self.switch = switch

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.MouseButtonRelease and self.switch.isEnabled():
            self.switch.click()
            return True
        return False


def _flatten(item_or_layout, out):
    """The widgets of a layout item, in order, taking them out of any nested layouts."""
    lay = item_or_layout if isinstance(item_or_layout, QLayout) else item_or_layout.layout()
    w = None if isinstance(item_or_layout, QLayout) else item_or_layout.widget()
    if w is not None:
        out.append(w)
        return out
    if lay is None:
        return out
    if isinstance(lay, QGridLayout):
        cells = []
        for i in range(lay.count()):
            r, c, _rs, _cs = lay.getItemPosition(i)
            cells.append((r, c, lay.itemAt(i)))
        for _r, _c, it in sorted(cells, key=lambda x: (x[0], x[1])):
            _flatten(it, out)
    else:
        for i in range(lay.count()):
            _flatten(lay.itemAt(i), out)
    return out


class Rows:
    """Turns the layouts of a card into rows, in place."""

    INDENT = 22

    def __init__(self):
        self.n = 0          # rows made so far in this card (the first has no line above it)

    # ── row kinds ─────────────────────────────────────────────────
    def _frame(self, owner, indent, note=False):
        row = QFrame(owner)
        row.setObjectName("hmRow")
        if note:
            row.setProperty("hmNote", True)
        else:
            row.setProperty("hmFirst", self.n == 0)
            self.n += 1
        h = QHBoxLayout(row)
        left = 14 + indent * self.INDENT
        h.setContentsMargins(left, 0 if note else 7, 14, 7)
        h.setSpacing(8)
        return row, h

    def _place_controls(self, h, controls, label):
        for c in controls:
            c._hm_lbl = label
            seg = getattr(c, "_hm_seg", None)
            if seg is not None:
                seg._hm_lbl = label
            if isinstance(c, QSlider) and c.maximumWidth() > 2000:
                c.setFixedWidth(190)
            if isinstance(c, QLabel):
                c.setProperty("hmUnit", True)
            if isinstance(c, QLineEdit) and c.maximumWidth() > 2000:
                c.setMaximumWidth(260)
            if isinstance(c, QComboBox) and (c.count() > 25 or c.sizeHint().width() > 300):
                # long deck or tag names: a set width, the full name in the list
                c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                c.setMinimumContentsLength(22)
                c.setMaximumWidth(300)
            h.addWidget(c, 0, Qt.AlignmentFlag.AlignVCenter)

    def label_row(self, owner, label, controls, indent):
        row, h = self._frame(owner, indent)
        txt = label.text().rstrip()
        if txt.endswith(":"):
            label.setText(txt[:-1])
        label.setProperty("hmRowLabel", True)
        label.setWordWrap(False)
        h.addWidget(label)
        h.addStretch(1)
        self._place_controls(h, controls, label)
        keys = [c for c in controls if not isinstance(c, QLabel)] or [label]
        f = self._follow(row, keys, label if keys != [label] else None)
        if keys != [label]:
            f.grey()
        return row

    def check_row(self, owner, cb, extras, indent):
        row, h = self._frame(owner, indent)
        label = QLabel(cb.text().replace("&&", "&"))
        label.setProperty("hmRowLabel", True)
        label.setToolTip(cb.toolTip())
        label.setEnabled(cb.isEnabled())
        cb.setText("")
        cb.setAccessibleName(label.text())
        cb._hm_lbl = label
        label.installEventFilter(_Click(label, cb))
        h.addWidget(label)
        h.addStretch(1)
        self._place_controls(h, extras, label)
        h.addWidget(cb, 0, Qt.AlignmentFlag.AlignVCenter)
        self._follow(row, [cb] + [c for c in extras if not isinstance(c, QLabel)], label, cb)
        return row

    def note_row(self, owner, labels, indent):
        # a note under its setting, or one about the whole card (hmOwnRow), with the line above it
        row, h = self._frame(owner, indent, note=not labels[0].property("hmOwnRow"))
        for lab in labels:
            lab.setProperty("hmRowNote", True)
            lab.setWordWrap(True)
            h.addWidget(lab, 1 if lab is labels[0] else 0)
        self._follow(row, labels)
        return row

    def plain_row(self, owner, widgets, indent):
        """Buttons and anything else, left to right."""
        row, h = self._frame(owner, indent)
        for w in widgets:
            h.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addStretch(1)
        self._follow(row, widgets)
        return row

    def full_row(self, owner, w, indent):
        row, h = self._frame(owner, indent)
        h.addWidget(w)
        self._follow(row, [w])
        return row

    def _follow(self, row, keys, label=None, switch=None):
        f = _Follow(row, keys, label, switch)
        for k in keys:
            k.installEventFilter(f)
        f.sync()
        return f

    # ── layouts ───────────────────────────────────────────────────
    def from_widgets(self, owner, ws, indent):
        if not ws:
            return None
        if all(isinstance(w, QLabel) for w in ws) and not (len(ws) == 2 and ws[0].text().rstrip().endswith(":")):
            return self.note_row(owner, ws, indent)
        first = ws[0]
        if isinstance(first, QCheckBox) and first.text():
            return self.check_row(owner, first, ws[1:], indent)
        if isinstance(first, QLabel) and len(ws) > 1:
            return self.label_row(owner, first, ws[1:], indent)
        if len(ws) == 1 and not isinstance(first, QAbstractButton):
            return self.full_row(owner, first, indent)
        return self.plain_row(owner, ws, indent)

    def run(self, lay, owner, indent=0):
        """Rebuild lay (a box layout) as rows."""
        items = [lay.takeAt(0) for _ in range(lay.count())]
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        for it in items:
            for out in self.item(it, owner, indent):
                if isinstance(out, QLayout):
                    lay.addLayout(out)
                else:
                    lay.addWidget(out)

    def item(self, it, owner, indent):
        if it.spacerItem() is not None:
            return []
        w = it.widget()
        if w is not None:
            return self.widget(w, owner, indent)
        sub = it.layout()
        return self.layout(sub, owner, indent) if sub is not None else []

    def widget(self, w, owner, indent):
        if isinstance(w, QCheckBox) and w.text():
            return [self.check_row(owner, w, [], indent)]
        if isinstance(w, QLabel):
            return [self.note_row(owner, [w], indent)] if (w.text().strip() or w.property("hmOwnRow") or w.pixmap() is not None and not w.pixmap().isNull()) and w.objectName() != "hmPreviewImg" and not w.property("hmFullRow") else [self.full_row(owner, w, indent)]
        if isinstance(w, QGroupBox):
            w.setProperty("hmSection", True)
            if isinstance(w.layout(), QVBoxLayout):
                Rows().run(w.layout(), w)
            elif isinstance(w.layout(), (QGridLayout, QFormLayout)):
                inner = to_box(w)
                Rows().run(inner, w)
            return [w]
        if type(w) is QWidget and w.layout() is not None:
            lay = w.layout()
            ind = indent + (1 if lay.contentsMargins().left() > 0 else 0)
            if not isinstance(lay, QVBoxLayout):
                lay = to_box(w)
            self.run(lay, w, ind)
            return [w]
        if isinstance(w, QAbstractButton):
            return [self.plain_row(owner, [w], indent)]
        return [self.full_row(owner, w, indent)]

    def layout(self, sub, owner, indent):
        ind = indent + (1 if sub.contentsMargins().left() > 0 else 0)
        if isinstance(sub, QHBoxLayout):
            ws = _flatten(sub, [])
            row = self.from_widgets(owner, ws, ind)
            return [row] if row is not None else []
        if isinstance(sub, QVBoxLayout):
            self.run(sub, owner, ind)
            return [sub]
        if isinstance(sub, QFormLayout):
            out = []
            for r in range(sub.rowCount()):
                li = sub.itemAt(r, QFormLayout.ItemRole.LabelRole)
                fi = sub.itemAt(r, QFormLayout.ItemRole.FieldRole)
                si = sub.itemAt(r, QFormLayout.ItemRole.SpanningRole)
                if si is not None:
                    out.append(("span", si))
                else:
                    out.append(("pair", li, fi))
            rows = []
            for entry in out:
                if entry[0] == "span":
                    rows += self.item(entry[1], owner, ind)
                else:
                    ws = (_flatten(entry[1], []) if entry[1] is not None else []) + \
                         (_flatten(entry[2], []) if entry[2] is not None else [])
                    row = self.from_widgets(owner, ws, ind)
                    if row is not None:
                        rows.append(row)
            return rows
        if isinstance(sub, QGridLayout):
            by_row = {}
            for i in range(sub.count()):
                r, c, _rs, _cs = sub.getItemPosition(i)
                by_row.setdefault(r, []).append((c, sub.itemAt(i)))
            rows = []
            for r in sorted(by_row):
                ws = []
                for _c, it in sorted(by_row[r], key=lambda x: x[0]):
                    _flatten(it, ws)
                row = self.from_widgets(owner, ws, ind)
                if row is not None:
                    rows.append(row)
            return rows
        return []


def to_box(w):
    """Give w a vertical box layout holding what its form or grid layout held, so it can be made
    into rows; returns the new layout."""
    old = w.layout()
    box = QVBoxLayout()
    box.setContentsMargins(old.contentsMargins())
    holder = QWidget()
    if isinstance(old, QFormLayout):
        for r in range(old.rowCount()):
            li = old.itemAt(r, QFormLayout.ItemRole.LabelRole)
            fi = old.itemAt(r, QFormLayout.ItemRole.FieldRole)
            si = old.itemAt(r, QFormLayout.ItemRole.SpanningRole)
            row = QHBoxLayout()
            for it in (si,) if si is not None else (li, fi):
                for x in (_flatten(it, []) if it is not None else []):
                    row.addWidget(x)
            box.addLayout(row)
    elif not isinstance(old, QGridLayout):        # a row of its own
        row = QHBoxLayout()
        for x in _flatten(old, []):
            row.addWidget(x)
        box.addLayout(row)
    else:
        by_row = {}
        for i in range(old.count()):
            r, c, _rs, _cs = old.getItemPosition(i)
            by_row.setdefault(r, []).append((c, old.itemAt(i)))
        for r in sorted(by_row):
            row = QHBoxLayout()
            for _c, it in sorted(by_row[r], key=lambda x: x[0]):
                for x in _flatten(it, []):
                    row.addWidget(x)
            box.addLayout(row)
    holder.setLayout(old)       # takes the old layout off w
    w.setLayout(box)
    holder.deleteLater()
    return box


def segify(combo, labels=None):
    """A segmented control standing in for a short dropdown. The dropdown stays (hidden) and
    keeps the value, so saving reads it as before."""
    seg = QWidget()
    seg.setObjectName("hmSegBox")
    seg.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    seg.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    h = QHBoxLayout(seg)
    h.setContentsMargins(2, 2, 2, 2)
    h.setSpacing(2)
    group = QButtonGroup(seg)
    group.setExclusive(True)
    for i in range(combo.count()):
        b = QPushButton(labels[i] if labels and i < len(labels) else combo.itemText(i))
        b.setObjectName("hmSegBtn")
        b.setCheckable(True)
        b.setAutoDefault(False)
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        b.setChecked(i == combo.currentIndex())
        group.addButton(b, i)
        h.addWidget(b)
    group.idClicked.connect(combo.setCurrentIndex)
    group.idClicked.connect(lambda i: combo.activated.emit(i))

    def follow(i):
        b = group.button(i)
        if b is not None and not b.isChecked():
            b.setChecked(True)
    combo.currentIndexChanged.connect(follow)
    seg.setToolTip(combo.toolTip())

    class _En(QObject):
        def eventFilter(self, obj, e):
            if e.type() == QEvent.Type.EnabledChange:
                seg.setEnabled(combo.isEnabled())
            return False
    combo._hm_en = _En(seg)
    combo.installEventFilter(combo._hm_en)
    seg.setEnabled(combo.isEnabled())
    combo._hm_seg = seg
    seg._hm_combo = combo
    lay = None
    p = combo.parentWidget()
    if p is not None and p.layout() is not None:
        lay = _holder(p.layout(), combo)
    if lay is not None:
        if isinstance(lay, QFormLayout):
            r, role = lay.getWidgetPosition(combo)
            lay.removeWidget(combo)
            lay.setWidget(r, role, seg)
        else:
            lay.replaceWidget(combo, seg)
    # the dropdown stays beside the control, hidden and out of any layout (not inside the
    # control: a dropdown greyed by its page would then grey the control for good)
    combo.setParent(p)
    combo.hide()
    return seg


def _holder(layout, w):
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


def take(w):
    """Take the row holding w out of its card (the nearest group or card body), whole: the
    returned widget or layout goes into another card as it was."""
    w = getattr(w, "_hm_seg", None) or w
    p = w.parentWidget()
    while p is not None:
        lay = p.layout()
        if lay is not None and isinstance(lay, QVBoxLayout):
            for i in range(lay.count()):
                it = lay.itemAt(i)
                if it.widget() is w or (it.layout() is not None and _holder(it.layout(), w) is not None):
                    got = lay.takeAt(i)
                    return got.widget() if got.widget() is not None else got.layout()
                if it.widget() is not None and it.widget() is not w and it.widget().isAncestorOf(w):
                    # w sits inside a container in this card: take the container's row instead
                    sub = it.widget()
                    if type(sub) is QWidget and sub.layout() is not None and _holder(sub.layout(), w) is not None:
                        inner = sub.layout()
                        for j in range(inner.count()):
                            jt = inner.itemAt(j)
                            if jt.widget() is w or (jt.layout() is not None and _holder(jt.layout(), w) is not None):
                                got = inner.takeAt(j)
                                return got.widget() if got.widget() is not None else got.layout()
        p = p.parentWidget()
    return w


def card(title, parts=()):
    """A titled card (the title sits above it), holding parts: widgets or layouts."""
    g = QGroupBox(title)
    v = QVBoxLayout(g)
    for part in parts:
        if part is None:
            continue
        if isinstance(part, QLayout):
            v.addLayout(part)
        else:
            v.addWidget(part)
    return g


class DeckPicker(QPushButton):
    """A button naming the decks a setting covers, opening a list to pick them from.
    Selection is stored as a set of deck IDs; deck checkboxes are created lazily inside
    _DeckPop on first open()."""

    def __init__(self, names, selected=None, only=None, dlg=None):
        super().__init__()
        self.setObjectName("hmPick")
        self.setAutoDefault(False)
        self.names = dict(names or {})
        self._selected = {d for d in (selected or ()) if d in self.names}
        self.checks = {}
        self.only = only
        self._dlg, self._list = dlg, None
        self.clicked.connect(self.open)
        if only is not None:
            only.setParent(self)
            only.hide()
            only.toggled.connect(self.refresh)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)     # the arrow on the right
        self.setIconSize(QSize(11, 11))
        self.refresh()

    def selected(self):
        """Return a copy of the currently selected deck IDs."""
        return set(self._selected)

    def set_all(self, checked):
        """Select or deselect all decks (works before and after _DeckPop is built)."""
        checked = bool(checked)
        self._selected = set(self.names) if checked else set()
        if self._list is not None:
            for cb in self.checks.values():
                if cb.isChecked() != checked:
                    cb.blockSignals(True)
                    cb.setChecked(checked)
                    cb.blockSignals(False)
        self.refresh()

    @property
    def _pop(self):
        """The list, made the first time it's opened (a row and checkbox for every deck)."""
        if self._list is None:
            self._list = _DeckPop(self, self._dlg)
        return self._list

    def set_arrow(self, path):
        if path:
            self.setIcon(QIcon(path))

    def refresh(self, *_a):
        on = self._selected
        if self.only is not None and not self.only.isChecked():
            t = tx("All decks")
        elif len(on) == len(self.names) and self.names:
            t = tx("All decks")
        elif not on:
            t = tx("No decks")
        elif len(on) == 1:
            d = next(iter(on))
            t = self.names.get(d, "1 deck").split("::")[-1]
        else:
            t = txn(len(on), "{n} deck", "{n} decks")
        self.setText(t)

    def open(self):
        self._pop.show_under(self)


class _DeckPop(QFrame):
    def __init__(self, picker, dlg=None):
        super().__init__(dlg if dlg is not None else picker.window(), Qt.WindowType.Popup)
        self.setObjectName("hmPop")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.picker = picker
        self._bulk = False
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        if picker.only is not None:
            seg = QWidget()
            seg.setObjectName("hmSegBox")
            seg.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            sh = QHBoxLayout(seg)
            sh.setContentsMargins(2, 2, 2, 2)
            sh.setSpacing(2)
            grp = QButtonGroup(seg)
            for i, t in enumerate((tx("All decks"), tx("Only these"))):
                b = QPushButton(t)
                b.setObjectName("hmSegBtn")
                b.setCheckable(True)
                b.setAutoDefault(False)
                grp.addButton(b, i)
                sh.addWidget(b)
            grp.button(1 if picker.only.isChecked() else 0).setChecked(True)
            grp.idClicked.connect(lambda i: picker.only.setChecked(i == 1))
            picker.only.toggled.connect(lambda on: grp.button(1 if on else 0).setChecked(True))
            v.addWidget(seg)
        self.find = QLineEdit()
        self.find.setObjectName("hmSearch")
        self.find.setPlaceholderText(tx("Find a deck"))
        self.find.setClearButtonEnabled(True)
        v.addWidget(self.find)
        scroll = QScrollArea()
        scroll.setObjectName("hmPopList")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("hmPopBody")
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(0)
        names = picker.names
        def natural(d):     # "2 HPI" before "10 GU"
            return [p.zfill(6) if p.isdigit() else p for p in re.split(r"(\d+)", names.get(d, "").lower())]
        order = sorted(names, key=natural)
        self.rows = []
        picker.checks = {}
        for d in order:
            full = names[d]
            depth = full.count("::")
            cb = QCheckBox(full.split("::")[-1])
            cb.setChecked(d in picker._selected)
            cb.setProperty("hmPlain", True)
            cb.setToolTip(full.replace("::", " › "))
            picker.checks[d] = cb
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(6 + depth * 16, 3, 6, 3)
            h.addWidget(cb)
            h.addStretch(1)
            self.list.addWidget(row)
            self.rows.append((full.lower(), row, cb, full))
            cb.toggled.connect(lambda on, did=d: self._on_toggle(did, on))
            cb.clicked.connect(lambda on, f=full: self._cascade(f, on))
        self.list.addStretch(1)
        scroll.setWidget(body)
        v.addWidget(scroll, 1)
        self.scroll = scroll
        foot = QHBoxLayout()
        foot.setSpacing(6)
        for t, on in ((tx("All|decks"), True), (tx("None|decks"), False)):
            b = QPushButton(t)
            b.setObjectName("hmGhost")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, on=on: self._all(on))
            foot.addWidget(b)
        foot.addStretch(1)
        done = QPushButton(tx("Done"))
        done.setObjectName("hmPrimary")
        done.setAutoDefault(False)
        done.clicked.connect(self.hide)
        foot.addWidget(done)
        v.addLayout(foot)
        self.find.textChanged.connect(self._filter)
        self._sync_enabled()
        if picker.only is not None:
            picker.only.toggled.connect(self._sync_enabled)

    def _on_toggle(self, did, on):
        if on:
            self.picker._selected.add(did)
        else:
            self.picker._selected.discard(did)
        if not self._bulk:
            self.picker.refresh()

    def _sync_enabled(self, *_a):
        on = self.picker.only is None or self.picker.only.isChecked()
        self.scroll.setEnabled(on)

    def _cascade(self, full, on):
        pre = full + "::"
        self._bulk = True
        try:
            for _k, _row, cb, f in self.rows:
                if f.startswith(pre) and cb.isChecked() != on:
                    cb.setChecked(on)
        finally:
            self._bulk = False
        self.picker.refresh()

    def _all(self, on):
        if self.picker.only is not None and not self.picker.only.isChecked():
            self.picker.only.setChecked(True)
        self._bulk = True
        try:
            for _k, row, cb, _f in self.rows:
                if not row.isHidden() and cb.isChecked() != on:
                    cb.setChecked(on)
        finally:
            self._bulk = False
        self.picker.refresh()

    def _filter(self, text):
        q = text.strip().lower()
        for k, row, _cb, _f in self.rows:
            row.setVisible(not q or q in k)

    def show_under(self, btn):
        w = max(320, btn.width())
        h = min(420, 150 + 26 * len(self.rows))
        p = btn.mapToGlobal(btn.rect().bottomRight())
        self.setFixedSize(w, h)
        x = p.x() - w
        scr = btn.screen().availableGeometry() if btn.screen() else None
        y = p.y() + 4
        if scr is not None:
            if y + h > scr.bottom():
                y = btn.mapToGlobal(btn.rect().topRight()).y() - h - 4
            x = max(scr.left() + 4, x)
        self.move(x, y)
        self.find.clear()
        self.show()
        self.find.setFocus()


class FeatureRow(QFrame):
    """A row on General: a feature's icon, name and line, its switch, and an arrow to its page."""

    def __init__(self, icon, name, desc, switch, go, colors, parent=None):
        super().__init__(parent)
        self.setObjectName("hmRow")
        self.setProperty("hmFeature", True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.go = go
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(12)
        ic = QLabel()
        ic.setObjectName("hmFeatIcon")
        ic.setFixedSize(30, 30)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pm = icon_pixmap(icon, colors["sub2"], 16)
        if not pm.isNull():
            ic.setPixmap(pm)
        h.addWidget(ic)
        txt = QVBoxLayout()
        txt.setSpacing(1)
        n = QLabel(name)
        n.setProperty("hmRowLabel", True)
        d = QLabel(desc)
        d.setProperty("hmRowNote", True)
        txt.addWidget(n)
        txt.addWidget(d)
        h.addLayout(txt, 1)
        self.proxy = None
        if switch is not None:
            px = QCheckBox()
            px.setChecked(switch.isChecked())
            px.setAccessibleName(name)
            px.toggled.connect(lambda on: switch.setChecked(on) if switch.isChecked() != on else None)
            switch.toggled.connect(lambda on: px.setChecked(on) if px.isChecked() != on else None)
            h.addWidget(px, 0, Qt.AlignmentFlag.AlignVCenter)
            self.proxy = px
        arrow = QLabel()
        ap = icon_pixmap("chev", colors["faint"], 14)
        if not ap.isNull():
            arrow.setPixmap(ap)
        h.addWidget(arrow)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.go()
        super().mouseReleaseEvent(e)


class StepPills(QWidget):
    """A short list of numbers as pills: × on a pill removes it, + opens a box to type one.
    The list stays sorted, each number once, within lo..hi."""

    MAX = 10

    def __init__(self, values, lo: int, hi: int, unit: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("hmSteps")
        self.lo, self.hi, self.unit = lo, hi, unit
        self._vals = sorted({int(v) for v in values if lo <= int(v) <= hi})
        self._on_change = []
        self._h = QHBoxLayout(self)
        self._h.setContentsMargins(0, 0, 0, 0)
        self._h.setSpacing(5)
        self._add = QToolButton()
        self._add.setObjectName("hmStepAdd")
        self._add.setText("+")
        self._add.setToolTip(tx("Add a step"))
        self._add.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add.clicked.connect(self._open_box)
        self._box = QLineEdit()
        self._box.setObjectName("hmStepEdit")
        self._box.setPlaceholderText(unit or "#")
        self._box.setFixedWidth(64)
        self._box.setMaxLength(6)
        self._box.editingFinished.connect(self._commit)
        self._box.installEventFilter(self)
        self._box.hide()
        self._pills = []
        self._draw()

    # ── the list ──
    def values(self) -> list:
        return list(self._vals)

    def on_change(self, fn) -> None:
        self._on_change.append(fn)

    def _changed(self) -> None:
        self._draw()
        for fn in self._on_change:
            fn(self.values())

    def remove(self, v: int) -> None:
        if v in self._vals:
            self._vals.remove(v)
            self._changed()

    def add(self, v) -> bool:
        try:
            v = int(round(float(str(v).replace(",", "").replace(self.unit, "").strip())))
        except ValueError:
            return False
        if not (self.lo <= v <= self.hi) or v in self._vals or len(self._vals) >= self.MAX:
            return False
        self._vals = sorted(self._vals + [v])
        self._changed()
        return True

    # ── drawing ──
    def _draw(self) -> None:
        for w in self._pills:
            self._h.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self._pills = []
        self._h.removeWidget(self._box)
        self._h.removeWidget(self._add)
        for v in self._vals:
            pill = QFrame()
            pill.setObjectName("hmStep")
            ph = QHBoxLayout(pill)
            ph.setContentsMargins(9, 1, 3, 1)
            ph.setSpacing(2)
            lab = QLabel(num(v) + self.unit)
            lab.setObjectName("hmStepText")
            x = QToolButton()
            x.setObjectName("hmStepX")
            x.setText("×")
            x.setToolTip(tx("Remove"))
            x.setCursor(Qt.CursorShape.PointingHandCursor)
            x.clicked.connect(lambda _c=False, v=v: self.remove(v))
            ph.addWidget(lab)
            ph.addWidget(x)
            self._h.addWidget(pill)
            pill.show()
            self._pills.append(pill)
        self._h.addWidget(self._box)
        self._h.addWidget(self._add)
        self._add.setVisible(len(self._vals) < self.MAX and not self._box.isVisible())

    def _open_box(self) -> None:
        self._add.hide()
        self._box.clear()
        self._box.show()
        self._box.setFocus()

    def _commit(self) -> None:
        if not self._box.isVisible():
            return
        text = self._box.text().strip()
        self._box.hide()
        if not (text and self.add(text)):
            self._draw()

    def eventFilter(self, obj, e):
        # Enter and Esc stay in the box: the dialog would take them as Save or Close
        if obj is self._box and e.type() == QEvent.Type.KeyPress:
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._commit()
                return True
            if e.key() == Qt.Key.Key_Escape:
                self._box.clear()
                self._box.hide()
                self._draw()
                return True
        return False


# ── the lists that drop down from combo boxes ───────────────────────
class _MenuRow(QStyledItemDelegate):
    """A row of a combo box's list: rounded when the pointer is on it, a check on the chosen one."""

    def __init__(self, combo, pal):
        super().__init__(combo)
        self.combo, self.pal = combo, pal
        self.check = QIcon(icon_path("check", pal["accent"], 2.4))

    @staticmethod
    def _line(index):
        return index.data(Qt.ItemDataRole.AccessibleDescriptionRole) == "separator"

    def sizeHint(self, option, index):
        if self._line(index):
            return QSize(0, 9)
        return QSize(self.combo.view().fontMetrics().horizontalAdvance(str(index.data() or "")) + 52, 28)

    def paint(self, p, option, index):
        r = option.rect
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._line(index):
            p.fillRect(r.x() + 8, r.center().y(), r.width() - 16, 1, QColor(self.pal["border2"]))
            p.restore()
            return
        on = bool(option.state & QStyle.StateFlag.State_Enabled)
        if on and option.state & QStyle.StateFlag.State_Selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.pal["accent_soft"]))
            p.drawRoundedRect(QRectF(r).adjusted(0, 1, 0, -1), 6, 6)
        p.setFont(option.font)
        p.setPen(QColor(self.pal["text"] if on else self.pal["faint"]))
        words = r.adjusted(10, 0, -32, 0)
        p.drawText(words, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   option.fontMetrics.elidedText(str(index.data() or ""), Qt.TextElideMode.ElideRight, words.width()))
        if index.row() == self.combo.currentIndex():
            self.check.paint(p, r.right() - 23, r.center().y() - 6, 14, 14)
        p.restore()


class ComboMenus(QObject):
    """Gives a combo box's list the window's look, just before it first opens."""

    def __init__(self, pal, parent=None):
        super().__init__(parent)
        self.pal = pal

    def eventFilter(self, combo, e):
        if e.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress) and not combo.property("hmMenu"):
            combo.setProperty("hmMenu", True)
            try:
                self.dress(combo)
            except Exception:
                traceback.print_exc()
        return False

    def dress(self, combo):
        c, view = self.pal, combo.view()
        combo.setItemDelegate(_MenuRow(combo, c))
        combo.setMaxVisibleItems(14)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        view.setStyleSheet(
            f"QAbstractItemView {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['border2']}; border-radius: 10px; padding: 4px; outline: 0; }}"
            "QScrollBar:vertical { width: 8px; background: transparent; margin: 2px 0px; }"
            f"QScrollBar::handle:vertical {{ background: {c['scroll']}; border-radius: 4px; min-height: 28px; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }")
        view.setMinimumWidth(min(420, max(view.sizeHintForColumn(0) + 12, 0)))
        box = view.window()
        if box is not combo.window():       # the list's own window: only the rounded list shows
            box.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
            box.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            box.setObjectName("hmMenuBox")
            box.setStyleSheet("#hmMenuBox { background: transparent; border: none; }")
