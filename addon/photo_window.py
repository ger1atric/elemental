"""
Get more (Settings → Theme): every photo theme and photo there is, to download or remove.

A click downloads one that isn't here, or uses one that is. Using one only changes what's picked in
Settings, saved with its Save button. Downloading and removing happen right away.
"""

from __future__ import annotations

from aqt.qt import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, Qt, QTimer, QVBoxLayout,
                    QWidget)
from aqt.utils import askUser

from . import background, photo_packs, themes, touch
from .lang import tx, txn

CARD = (160, 98)
GAP = 10


def theme_keys() -> list[str]:
    """Photo themes: the built-in ones, then the packs."""
    return [k for k, t in themes.THEMES.items() if t.get("photo") in background.BUILTIN] + list(photo_packs.PACKS)


def photo_keys() -> list[str]:
    """Photos without a theme of their own."""
    return [k for k in background.BUILTIN if k not in themes.THEMES]


def missing(keys: list) -> list[str]:
    return [k for k in keys if (k in photo_packs.PHOTOS or k in photo_packs.offered()) and not photo_packs.here(k)]


class PhotoWindow(QDialog):
    def __init__(self, settings, make_card, css: str):
        super().__init__(settings)
        self.settings = settings
        self.setObjectName("hmSettings")
        self.setStyleSheet(css)
        self.setWindowTitle(tx("Photo themes"))
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 12, 14)
        v.setSpacing(10)
        w, h = CARD
        cols, phone = 4, touch.phone()
        if phone:
            room = (self.screen().availableGeometry().width() if self.screen() else 390) - 18 - 12 - 6 - 14
            cols = max(2, int((room + GAP) // (w + GAP)))
            w = min(210, int((room - GAP * (cols - 1)) // cols))
            h = round(w * CARD[1] / CARD[0])
        inner = QWidget()
        inner.setObjectName("hmPageBody")
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 6, 0)
        iv.setSpacing(GAP)
        self.cards = []
        for title, about, keys in ((tx("Photo themes"), tx("Click one to download it. Click it again to use it."), theme_keys()),
                                   (tx("Photos only"), tx("These change the background and keep your colors."), photo_keys())):
            head = QVBoxLayout()
            head.setSpacing(2)
            head.setContentsMargins(0, 10 if self.cards else 0, 0, 0)
            for text, name in ((title, "hmPageTitle"), (about, "hmPageSub")):
                lab = QLabel(text)
                lab.setObjectName(name)
                lab.setWordWrap(True)
                head.addWidget(lab)
            iv.addLayout(head)
            grid = QGridLayout()
            grid.setSpacing(GAP)
            for n, key in enumerate(keys):
                card = make_card(key, (w, h))
                grid.addWidget(card, n // cols, n % cols)
                self.cards.append(card)
            grid.setColumnStretch(cols, 1)
            iv.addLayout(grid)
        iv.addStretch(1)
        scroll = QScrollArea()
        scroll.setObjectName("hmPage")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        v.addWidget(scroll, 1)
        foot = QHBoxLayout()
        self.note = QLabel()
        self.note.setObjectName("hmPageSub")
        self.note.setWordWrap(True)
        foot.addWidget(self.note, 1)
        self.clear = QPushButton(tx("Remove unused"))
        self.clear.clicked.connect(lambda *_: self._remove_unused())
        done = QPushButton(tx("Done"))
        done.setObjectName("hmPrimary")
        done.clicked.connect(lambda *_: self.accept())
        for b in (self.clear, done):
            b.setAutoDefault(False)
            foot.addWidget(b)
        v.addLayout(foot)
        if phone:
            from . import settings_phone
            settings_phone.swipe(scroll)
            area = self.screen().availableGeometry() if self.screen() else None
            if area is not None:
                self.resize(area.width(), area.height())
        else:
            self.resize(4 * CARD[0] + 3 * GAP + 18 + 12 + 6 + 14, min(690, max(480, settings.height())))
        self._was = None
        self._timer = QTimer(self)          # only while something is downloading
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.tick)
        self.tick()

    def tick(self) -> None:
        """How the downloads are getting on."""
        busy = photo_packs.busy()
        if busy and not self._timer.isActive():
            self._timer.start()
        elif not busy:
            self._timer.stop()
        here = [c.key for c in self.cards if photo_packs.here(c.key)]
        if here != self._was:
            changed, self._was = self._was is not None, here
            if changed:
                self.settings._photos_changed()
            self._numbers()
        elif photo_packs.error() or not busy:
            self._numbers()
        for c in self.cards:
            c.refresh()

    def _unused(self) -> list[str]:
        used = set(self.settings._photos_used())
        return [c.key for c in self.cards if photo_packs.can_remove(c.key) and c.key not in used]

    def _numbers(self) -> None:
        got = [c.key for c in self.cards if photo_packs.can_remove(c.key)]
        self.clear.setEnabled(bool(self._unused()))
        self.note.setText(photo_packs.error() or (tx("{n} downloaded · {mb} MB", n=len(got), mb=photo_packs.mb_text(sum(map(photo_packs.took, got))))
                                                  if got else tx("Nothing downloaded yet.")))

    def _remove_unused(self) -> None:
        keys = self._unused()
        if keys and askUser(txn(len(keys), "Remove {n} photo you're not using? You can download it again later.",
                                "Remove {n} photos you're not using? You can download them again later."), parent=self):
            for key in keys:
                self.settings._drop_photo(key, redraw=False)
            self.tick()
