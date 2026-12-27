"""
Settings on a phone: makes each page as narrow as the screen.

The pages are laid out for a wide window: a label on the left and its controls on the right. Here a
row that's too wide wraps its label, and if that isn't enough its controls go on the next line.
Only used in the compact layout (HeatmapSettingsDialog._go_compact).
"""

from __future__ import annotations

from .settings_layout import FeatureRow
from aqt.qt import (QScroller, QScrollerProperties, QAbstractScrollArea, QApplication, QEvent, QCheckBox, QComboBox, QFontMetrics, QGridLayout, QHBoxLayout, QBoxLayout, QLabel,
                    QLayout, QLineEdit, QPushButton, QSizePolicy, QTextDocumentFragment, QWidget, Qt)


def _min(item) -> int:
    """The narrowest a layout item can be (a hidden one takes no room)."""
    w = item.widget()
    if w is not None:
        if w.isHidden():
            return 0
        return min(max(w.minimumWidth(), w.minimumSizeHint().width()), w.maximumWidth())
    return item.minimumSize().width() if item.spacerItem() is None else 0


def _natural(label: QLabel) -> int:
    text = label.text()
    if Qt.mightBeRichText(text):
        text = QTextDocumentFragment.fromHtml(text).toPlainText()
    fm = QFontMetrics(label.font())
    return max((fm.horizontalAdvance(t) for t in text.split("\n")), default=0) + 6


def _shorten(combo: QComboBox, chars: int) -> None:
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(chars)
    QApplication.sendEvent(combo, QEvent(QEvent.Type.StyleChange))      # it keeps its old least width otherwise


def _wrap(label: QLabel, room: int) -> None:
    """Let a label wrap, as wide as it needs up to the room there is."""
    label.setWordWrap(True)
    label.setMinimumWidth(max(40, min(_natural(label), room)))


def _room(w: QWidget, body: QWidget, width: int) -> int:
    """How wide the inside of w's parent can be: the page, less every margin on the way to it."""
    p = w.parentWidget()
    while p is not None:
        m = p.contentsMargins()
        width -= m.left() + m.right()
        if p.layout() is not None:
            m = p.layout().contentsMargins()
            width -= m.left() + m.right()
        if p is body:
            return width
        p = p.parentWidget()
    return width


def _lines(items, room: int, gap: int) -> list:
    """Items in order, as many to a line as fit. A caption stays with what comes after it."""
    groups = []
    for it in items:
        w = groups[-1][-1].widget() if groups else None
        if isinstance(w, QLabel) and w.text().rstrip().endswith(":"):
            groups[-1].append(it)
        else:
            groups.append([it])
    out, used = [], 0
    for g in groups:
        n = sum(_min(it) for it in g) + gap * (len(g) - 1)
        if out and used + gap + n <= room:
            out[-1] += g
            used += gap + n
        else:
            out.append(list(g))
            used = n
    return out


def _add(lay: QBoxLayout, item) -> None:
    if item.widget() is not None:
        lay.addWidget(item.widget(), 0, Qt.AlignmentFlag.AlignVCenter)
    elif item.layout() is not None:
        lay.addLayout(item.layout())


def _stack(lay: QHBoxLayout, lines) -> None:
    """Turn a row's layout into lines, one under the other. A line is (items, last at the right)."""
    lay.setDirection(QBoxLayout.Direction.TopToBottom)
    for items, right in lines:
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        if len(items) == 1 and isinstance(items[0].widget(), QComboBox):    # a list on its own line fills it
            items[0].widget().setMaximumWidth(16777215)
            h.addWidget(items[0].widget(), 1)
            lay.addLayout(h)
            continue
        for i, it in enumerate(items):
            if right and i == len(items) - 1:
                h.addStretch(1)
            _add(h, it)
        if not right:
            h.addStretch(1)
        lay.addLayout(h)


def _row(lay: QHBoxLayout, room: int) -> None:
    m, gap = lay.contentsMargins(), max(0, lay.spacing())
    room -= m.left() + m.right()
    items = [lay.itemAt(i) for i in range(lay.count())]
    real = [it for it in items if it.spacerItem() is None]
    for it in real:
        w = it.widget()
        if isinstance(w, QLabel) and w.text() and not w.isHidden() and _min(it) > room:
            _wrap(w, room)
    shown = [it for it in real if _min(it) > 0]
    if sum(_min(it) for it in shown) + gap * max(0, len(items) - 1) <= room and not any(
            getattr(it.widget(), "_hm_long", False) for it in shown):
        return
    first = real[0].widget() if real else None
    label = first if isinstance(first, QLabel) and len(real) > 1 else None
    long_list = any(getattr(it.widget(), "_hm_long", False) for it in shown)     # gets a line of its own
    if label is not None and not long_list:
        rest = sum(_min(it) for it in shown if it is not real[0]) + gap * (len(items) - 1)
        if room - rest >= max(96, _natural(label) * .5):        # two lines of label beside its control
            _wrap(label, room - rest)
            return
    while lay.count():
        lay.takeAt(0)
    if label is None:
        _stack(lay, [(ln, False) for ln in _lines(real, room, gap)])
        return
    head = [real[0]]            # the label, its help mark, and the switch at the end if there is one
    tail = real[1:]
    if tail and type(tail[0].widget()).__name__ == "HelpMark":
        head.append(tail.pop(0))
    last = tail[-1].widget() if tail else None
    switch = isinstance(last, QCheckBox) and not last.text()
    if switch:
        head.append(tail.pop())
    _wrap(label, room - sum(_min(it) + gap for it in head[1:]) - (gap if switch else 0))
    _stack(lay, [(head, switch)] + [(ln, False) for ln in _lines(tail, room, gap)])


def _segments(seg: QWidget) -> None:
    """A segmented control that's too wide: two lines of segments."""
    lay = seg.layout()
    items = [lay.takeAt(0) for _ in range(lay.count())]
    half = (len(items) + 1) // 2
    lay.setDirection(QBoxLayout.Direction.TopToBottom)
    for part in (items[:half], items[half:]):
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        for it in part:
            it.widget().setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            h.addWidget(it.widget(), 1)
        lay.addLayout(h)


def _grid(lay: QGridLayout) -> None:
    """A grid that's too wide: one column."""
    cells = []
    while lay.count():
        r, c, _rs, _cs = lay.getItemPosition(0)
        cells.append((r, c, lay.takeAt(0)))
    for n, (_r, _c, it) in enumerate(sorted(cells, key=lambda x: x[:2])):
        if it.widget() is not None:
            lay.addWidget(it.widget(), n, 0, it.alignment())
        elif it.layout() is not None:
            lay.addLayout(it.layout(), n, 0)


def _break(w, room: int) -> None:
    """A checkbox or button can't wrap by itself: put its words on more lines."""
    fm, text = QFontMetrics(w.font()), w.text()
    extra = w.minimumSizeHint().width() - max(fm.horizontalAdvance(t) for t in text.split("\n"))
    lines = [""]
    for word in text.split():
        longer = (lines[-1] + " " + word).strip()
        if lines[-1] and fm.horizontalAdvance(longer) + extra > room:
            lines.append(word)
        else:
            lines[-1] = longer
    w.setToolTip(w.toolTip() or text)
    w.setText("\n".join(lines))


def _inner_scroll(w: QWidget, body: QWidget) -> bool:
    """Inside something on the page that scrolls by itself."""
    p = w.parentWidget()
    while p is not None and p is not body:
        if isinstance(p, QAbstractScrollArea):
            return True
        p = p.parentWidget()
    return False


def _hboxes(lay: QLayout):
    for i in range(lay.count()):
        sub = lay.itemAt(i).layout()
        if sub is not None:
            yield from _hboxes(sub)
    if isinstance(lay, QHBoxLayout) and lay.direction() in (QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.RightToLeft):
        yield lay


def _grids(lay: QLayout):
    for i in range(lay.count()):
        sub = lay.itemAt(i).layout()
        if sub is not None:
            yield from _grids(sub)
    if isinstance(lay, QGridLayout):
        yield lay


def swipe(area) -> None:
    """The scroll area follows a finger and glides on after it. A tap still reaches what's under it;
    a drag the area can't follow (sideways on a page, on a slider) goes to what it started on."""
    view = area.viewport()
    QScroller.grabGesture(view, QScroller.ScrollerGestureType.LeftMouseButtonGesture)
    scroller = QScroller.scroller(view)
    props, off = scroller.scrollerProperties(), QScrollerProperties.OvershootPolicy.OvershootAlwaysOff
    props.setScrollMetric(QScrollerProperties.ScrollMetric.HorizontalOvershootPolicy, off)
    props.setScrollMetric(QScrollerProperties.ScrollMetric.VerticalOvershootPolicy, off)
    # a finger on a page that's still gliding only stops it (Qt would also press what's there)
    props.setScrollMetric(QScrollerProperties.ScrollMetric.MaximumClickThroughVelocity, 0.0)
    scroller.setScrollerProperties(props)


def fit(body: QWidget, width: int) -> None:
    """Make a page fit this width (its scroll bar's already taken off)."""
    kids = [w for w in body.findChildren(QWidget) if not _inner_scroll(w, body)]
    for w in kids:
        w.ensurePolished()
    for w in kids:
        if isinstance(w, QComboBox) and max(w.sizeHint().width(), w.minimumWidth()) > 190:
            _shorten(w, 9)
            w.setMinimumWidth(0)
            w._hm_long = True
            if w.isEditable():
                w.lineEdit().setCursorPosition(0)
        elif isinstance(w, QComboBox) and w.sizeHint().width() > 130 and w.parentWidget().objectName() != "hmRow":
            _shorten(w, 5)
        elif w.objectName() == "hmCardBody" and w.layout() is not None:
            m = w.layout().contentsMargins()
            w.layout().setContentsMargins(0, m.top(), 0, m.bottom())
        elif isinstance(w, QLineEdit) and w.text().startswith("#"):         # a color: all of it in view
            w.setFixedWidth(QFontMetrics(w.font()).horizontalAdvance("#DDDDDD") + 26)
        elif w.objectName() == "hmBrowserPreview":      # its first column is what's left over
            if hasattr(w, "set_column_widths"):
                w.set_column_widths(88, 100)
            elif getattr(w, "table", None) is not None:
                w.table.setColumnWidth(1, 88)
                w.table.setColumnWidth(2, 100)
        elif w.objectName() == "hmSegBox" and w.minimumSizeHint().width() > _room(w, body, width) - 28:
            _segments(w)
        elif isinstance(w, (QCheckBox, QPushButton)) and w.text() and not w.isHidden():
            m = w.parentWidget().layout()
            room = _room(w, body, width) - (0 if m is None else 16)
            if w.minimumSizeHint().width() > room > 80:
                _break(w, room)
        elif isinstance(w, QLabel) and not w.wordWrap() and w.text() and w.parentWidget().objectName() != "hmRow":
            room = _room(w, body, width)
            if _natural(w) > room > 80:
                _wrap(w, room)
    for w in kids:
        lay = w.layout()
        if lay is None or w.objectName() == "hmSegBox":
            continue
        if isinstance(w, FeatureRow):
            for lab in w.findChildren(QLabel):
                if lab.text():
                    lab.setWordWrap(True)
            continue
        own_room = _room(w, body, width) - w.contentsMargins().left() - w.contentsMargins().right()
        for g in _grids(lay):
            if g.minimumSize().width() > own_room:
                _grid(g)
        # innermost first, so a row knows what the rows in it have come down to
        for h in _hboxes(lay):
            own = h is lay
            _row(h, own_room - (0 if own else lay.contentsMargins().left() + lay.contentsMargins().right()))
