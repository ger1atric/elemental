"""Shared zero-Anki test harness for the Elemental Anki add-on.

Provides lightweight stubs for ``aqt``, ``anki``, and ``PyQt6``, a virtual
``elemental`` package loader that avoids running ``addon/__init__.py``, a
temporary SQLite collection fixture builder, and ``user_files`` isolation.
"""

from __future__ import annotations

import pathlib
import sqlite3
import sys
import types
from typing import Any, Callable

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
ADDON_DIR = REPO_ROOT / "addon"
THEMES_DIR = REPO_ROOT / "themes"

_STUB_MODULE_PREFIXES = ("aqt", "anki", "PyQt6")
_FAKE_HOOKS: dict[str, FakeHook] = {}


class FakeHook:
    """Minimal stand-in for Anki's ``aqt.gui_hooks`` hook objects."""

    def __init__(self, name: str = "") -> None:
        self.name = name
        self._callbacks: list[Callable[..., Any]] = []

    def append(self, fn: Callable[..., Any]) -> None:
        if fn not in self._callbacks:
            self._callbacks.append(fn)

    def remove(self, fn: Callable[..., Any]) -> None:
        try:
            self._callbacks.remove(fn)
        except ValueError:
            pass

    def clear(self) -> None:
        self._callbacks.clear()

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        result = args[0] if args else None
        for fn in list(self._callbacks):
            out = fn(*args, **kwargs)
            if out is not None:
                result = out
        return result

    def __iter__(self):
        return iter(list(self._callbacks))

    def __len__(self) -> int:
        return len(self._callbacks)

    def __contains__(self, fn: Any) -> bool:
        return fn in self._callbacks


class FakeSignal:
    """Minimal Qt signal stub supporting connect/disconnect/emit."""

    def __init__(self, *args: Any) -> None:
        self._slots: list[Callable[..., Any]] = []

    def connect(self, fn: Callable[..., Any]) -> None:
        if fn not in self._slots:
            self._slots.append(fn)

    def disconnect(self, fn: Callable[..., Any] | None = None) -> None:
        if fn is None:
            self._slots.clear()
        else:
            try:
                self._slots.remove(fn)
            except ValueError:
                pass

    def emit(self, *args: Any, **kwargs: Any) -> None:
        for fn in list(self._slots):
            fn(*args, **kwargs)


class FakeWebView:
    """Lightweight stand-in for ``aqt.webview.AnkiWebView``."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.html: str = ""
        self.js_calls: list[str] = []
        self.url: str = ""
        self.title: str = ""
        self._visible: bool = True

    def eval(self, js: str) -> None:
        self.js_calls.append(js)

    def evalWithCallback(self, js: str, cb: Callable[[Any], Any] | None = None) -> None:
        self.js_calls.append(js)
        if cb is not None:
            cb(None)

    def stdHtml(self, body: str, *args: Any, **kwargs: Any) -> None:
        self.html = body

    def setHtml(self, html: str, *args: Any, **kwargs: Any) -> None:
        self.html = html

    def setVisible(self, visible: bool) -> None:
        self._visible = bool(visible)

    def isVisible(self) -> bool:
        return self._visible

    def page(self) -> Any:
        return self

    def mainFrame(self) -> Any:
        return self


class FakeQTimer:
    """Synchronous stand-in for ``PyQt6.QtCore.QTimer``."""

    def __init__(self, parent: Any = None) -> None:
        self.parent = parent
        self.timeout = FakeSignal()
        self.interval: int = 0
        self.active: bool = False
        self._single_shot: bool = False

    def setInterval(self, msec: int) -> None:
        self.interval = int(msec)

    def setSingleShot(self, single: bool) -> None:
        self._single_shot = bool(single)

    def isSingleShot(self) -> bool:
        return self._single_shot

    def isActive(self) -> bool:
        return self.active

    def start(self, msec: int | None = None) -> None:
        if msec is not None:
            self.interval = int(msec)
        self.active = True

    def stop(self) -> None:
        self.active = False

    def fire(self) -> None:
        if self._single_shot:
            self.active = False
        self.timeout.emit()

    @staticmethod
    def singleShot(msec: int, fn: Callable[[], Any]) -> None:
        # Do not auto-fire unexpectedly in unit tests unless caller invokes fn directly.
        pass


class FakeQueryOp:
    """Minimal synchronous stand-in for ``aqt.operations.QueryOp``."""

    def __init__(
        self,
        *,
        parent: Any = None,
        op: Callable[[Any], Any],
        success: Callable[[Any], Any] | None = None,
    ) -> None:
        self.parent = parent
        self.op = op
        self.success_cb = success
        self.failure_cb: Callable[[Exception], Any] | None = None

    def failure(self, fn: Callable[[Exception], Any]) -> "FakeQueryOp":
        self.failure_cb = fn
        return self

    def with_progress(self, *args: Any, **kwargs: Any) -> "FakeQueryOp":
        return self

    def run_in_background(self, *args: Any, **kwargs: Any) -> Any:
        try:
            col = getattr(self.parent, "col", None)
            result = self.op(col)
        except Exception as exc:
            if self.failure_cb is not None:
                return self.failure_cb(exc)
            raise
        if self.success_cb is not None:
            return self.success_cb(result)
        return result


class _DummyMeta(type):
    """Metaclass allowing class-level attribute access (e.g. ``QEvent.Type``, ``Qt.ItemDataRole``)."""

    def __getattr__(cls, name: str) -> Any:
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        val = _DummyBase()
        setattr(cls, name, val)
        return val


class _DummyBase(metaclass=_DummyMeta):
    """Permissive base class for stubbed Qt/Anki widgets and types."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def __call__(self, *args: Any, **kwargs: Any) -> "_DummyBase":
        return self

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return _DummyBase()

    def __int__(self) -> int:
        return 0


class _StubGuiHooksModule(types.ModuleType):
    """Module subclass that lazily creates a ``FakeHook`` for any hook name."""

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        if name not in _FAKE_HOOKS:
            _FAKE_HOOKS[name] = FakeHook(name)
        return _FAKE_HOOKS[name]


class _LazyStubModule(types.ModuleType):
    """Module subclass that provides dummy symbols for unenumerated imports."""

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        if name[:1].isupper():
            cls = type(name, (_DummyBase,), {"__module__": self.__name__})
            setattr(self, name, cls)
            return cls
        fn = lambda *args, **kwargs: None  # noqa: E731
        setattr(self, name, fn)
        return fn


def reset_hooks() -> None:
    """Clear all callbacks registered on ``FakeHook`` instances."""
    for hook in _FAKE_HOOKS.values():
        hook.clear()


def make_fake_mw(col: Any = None, profile_name: str = "TestProfile") -> types.SimpleNamespace:
    """Create a lightweight fake ``aqt.mw`` main window namespace."""
    pm = types.SimpleNamespace(
        name=profile_name,
        profileFolder=lambda: str(REPO_ROOT),
        profile={},
        meta={},
    )
    addon_manager = types.SimpleNamespace(
        getConfig=lambda name, default=None: {},
        writeConfig=lambda name, data: None,
        setWebExports=lambda name, pattern: None,
        addonsFolder=lambda name="": str(ADDON_DIR),
        allAddons=lambda: [],
        addonName=lambda name: name,
    )
    return types.SimpleNamespace(
        col=col,
        pm=pm,
        state="deckBrowser",
        web=FakeWebView(),
        toolbar=types.SimpleNamespace(web=FakeWebView(), link_handlers={}, redraw=lambda: None),
        bottomWeb=FakeWebView(),
        deckBrowser=types.SimpleNamespace(web=FakeWebView(), show=lambda: None, refresh=lambda: None),
        overview=types.SimpleNamespace(web=FakeWebView(), show=lambda: None, refresh=lambda: None),
        reviewer=types.SimpleNamespace(web=FakeWebView(), card=None, state="question"),
        form=types.SimpleNamespace(menuTools=types.SimpleNamespace(addAction=lambda a: None)),
        addonManager=addon_manager,
        progress=types.SimpleNamespace(
            busy=lambda: False,
            start=lambda *a, **kw: None,
            finish=lambda *a, **kw: None,
            update=lambda *a, **kw: None,
        ),
        taskman=types.SimpleNamespace(
            run_on_main=lambda fn: fn(),
            run_in_background=lambda fn, on_done=None: on_done(fn()) if on_done else fn(),
        ),
        reset=lambda: None,
        moveToState=lambda state, *a, **kw: None,
        requireReset=lambda: None,
        maybeReset=lambda: None,
    )


def _register_module(name: str, mod: types.ModuleType, is_package: bool = False) -> types.ModuleType:
    if is_package:
        mod.__path__ = []
    sys.modules[name] = mod
    if "." in name:
        parent_name, child_name = name.rsplit(".", 1)
        parent = sys.modules.get(parent_name)
        if parent is not None:
            setattr(parent, child_name, mod)
    return mod


def install_anki_stubs(reset: bool = False) -> dict[str, types.ModuleType]:
    """Install lightweight stubs for ``aqt``, ``anki``, and ``PyQt6`` into ``sys.modules``.

    If ``reset=True``, previously installed stub modules and hook callbacks are cleared.
    """
    if reset:
        reset_hooks()
        _FAKE_HOOKS.clear()
        for key in list(sys.modules):
            if any(key == p or key.startswith(p + ".") for p in _STUB_MODULE_PREFIXES):
                del sys.modules[key]

    if "aqt" in sys.modules and not reset:
        return {k: v for k, v in sys.modules.items() if k.startswith(_STUB_MODULE_PREFIXES)}

    # --- aqt ---
    aqt = _register_module("aqt", _LazyStubModule("aqt"), is_package=True)
    aqt.mw = make_fake_mw()
    aqt.QDialog = _DummyBase
    aqt.QWidget = _DummyBase
    aqt.QMainWindow = _DummyBase

    gui_hooks = _register_module("aqt.gui_hooks", _StubGuiHooksModule("aqt.gui_hooks"))
    aqt.gui_hooks = gui_hooks

    aqt_qt = _register_module("aqt.qt", _LazyStubModule("aqt.qt"))
    aqt_qt.QTimer = FakeQTimer
    aqt_qt.pyqtSignal = FakeSignal
    aqt_qt.QObject = _DummyBase
    aqt_qt.QWidget = _DummyBase
    aqt_qt.QDialog = _DummyBase
    aqt_qt.QApplication = _DummyBase
    aqt_qt.Qt = _DummyBase
    aqt_qt.QAction = _DummyBase
    aqt_qt.QShortcut = _DummyBase
    aqt_qt.QKeySequence = _DummyBase
    aqt_qt.QEvent = _DummyBase
    aqt_qt.QColor = _DummyBase
    aqt_qt.QPainter = _DummyBase
    aqt_qt.QPixmap = _DummyBase
    aqt_qt.QIcon = _DummyBase
    aqt_qt.QFont = _DummyBase
    aqt_qt.QPoint = _DummyBase
    aqt_qt.QRect = _DummyBase
    aqt_qt.QSize = _DummyBase
    aqt_qt.qconnect = lambda sig, slot: sig.connect(slot) if hasattr(sig, "connect") else None

    webview = _register_module("aqt.webview", _LazyStubModule("aqt.webview"))
    webview.AnkiWebView = FakeWebView
    webview.WebContent = _DummyBase

    ops = _register_module("aqt.operations", _LazyStubModule("aqt.operations"), is_package=True)
    ops.QueryOp = FakeQueryOp
    ops.CollectionOp = FakeQueryOp
    for sub in ("card", "collection", "note", "scheduling", "tag"):
        _register_module(f"aqt.operations.{sub}", _LazyStubModule(f"aqt.operations.{sub}"))

    utils = _register_module("aqt.utils", _LazyStubModule("aqt.utils"))
    utils.showInfo = lambda *a, **kw: None
    utils.showWarning = lambda *a, **kw: None
    utils.showCritical = lambda *a, **kw: None
    utils.tooltip = lambda *a, **kw: None
    utils.askUser = lambda *a, **kw: True
    utils.openLink = lambda *a, **kw: None
    utils.tr = lambda *a, **kw: ""

    theme = _register_module("aqt.theme", _LazyStubModule("aqt.theme"))
    theme.theme_manager = types.SimpleNamespace(
        night_mode=False,
        get_night_mode=lambda: False,
        var=lambda name: "#ffffff",
        qcolor=lambda name: _DummyBase(),
    )

    for sub in (
        "aqt.addons",
        "aqt.browser",
        "aqt.browser.card_info",
        "aqt.browser.find_and_replace",
        "aqt.browser.sidebar",
        "aqt.browser.table",
        "aqt.browser.table.table",
        "aqt.changenotetype",
        "aqt.deckbrowser",
        "aqt.editor",
        "aqt.overview",
        "aqt.profiles",
        "aqt.reviewer",
        "aqt.sync",
        "aqt.toolbar",
    ):
        is_pkg = sub in ("aqt.browser", "aqt.browser.table")
        _register_module(sub, _LazyStubModule(sub), is_package=is_pkg)

    # --- anki ---
    _register_module("anki", _LazyStubModule("anki"), is_package=True)
    anki_hooks = _register_module("anki.hooks", _LazyStubModule("anki.hooks"))
    anki_hooks.wrap = lambda old, new, pos="after": new
    anki_hooks.addHook = lambda name, fn: None
    anki_hooks.remHook = lambda name, fn: None

    anki_lang = _register_module("anki.lang", _LazyStubModule("anki.lang"))
    anki_lang.current_lang = "en_US"
    anki_lang.tr = lambda *a, **kw: ""

    anki_buildinfo = _register_module("anki.buildinfo", _LazyStubModule("anki.buildinfo"))
    anki_buildinfo.version = "24.11"

    for sub in (
        "anki.utils",
        "anki.cards",
        "anki.decks",
        "anki.collection",
        "anki.errors",
        "anki.scheduler_pb2",
        "anki.template",
    ):
        _register_module(sub, _LazyStubModule(sub))

    # --- PyQt6 ---
    _register_module("PyQt6", _LazyStubModule("PyQt6"), is_package=True)
    qtcore = _register_module("PyQt6.QtCore", _LazyStubModule("PyQt6.QtCore"))
    qtcore.QTimer = FakeQTimer
    qtcore.pyqtSignal = FakeSignal
    qtcore.QObject = _DummyBase
    qtcore.Qt = _DummyBase
    qtcore.QEvent = _DummyBase
    qtcore.QPoint = _DummyBase
    qtcore.QRect = _DummyBase
    qtcore.QSize = _DummyBase
    qtcore.PYQT_VERSION = 0x060700
    qtcore.PYQT_VERSION_STR = "6.7.0"
    qtcore.QT_VERSION = 0x060700
    qtcore.QT_VERSION_STR = "6.7.0"

    for sub in (
        "PyQt6.QtGui",
        "PyQt6.QtWidgets",
        "PyQt6.QtWebEngineWidgets",
        "PyQt6.QtMultimedia",
        "PyQt6.QtPdf",
    ):
        _register_module(sub, _LazyStubModule(sub))

    return {k: v for k, v in sys.modules.items() if k.startswith(_STUB_MODULE_PREFIXES)}


def load_addon_module(name: str, reload: bool = False) -> types.ModuleType:
    """Import ``addon/<name>.py`` via a virtual ``elemental`` package without running ``__init__.py``."""
    install_anki_stubs()
    if "elemental" not in sys.modules:
        pkg = types.ModuleType("elemental")
        pkg.__path__ = [str(ADDON_DIR)]
        sys.modules["elemental"] = pkg
    full_name = f"elemental.{name}"
    if reload and full_name in sys.modules:
        del sys.modules[full_name]
    return __import__(full_name, fromlist=["*"])


class FakeDB:
    """Thin wrapper over a ``sqlite3.Connection`` mimicking Anki's ``col.db``."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:
        params = args[0] if len(args) == 1 and isinstance(args[0], (tuple, list, dict)) else args
        return self._conn.execute(sql, params)

    def all(self, sql: str, *args: Any) -> list[Any]:
        return self.execute(sql, *args).fetchall()

    def list(self, sql: str, *args: Any) -> list[Any]:
        return [row[0] for row in self.execute(sql, *args).fetchall()]

    def scalar(self, sql: str, *args: Any) -> Any:
        row = self.execute(sql, *args).fetchone()
        return row[0] if row is not None else None

    def first(self, sql: str, *args: Any) -> Any:
        return self.execute(sql, *args).fetchone()

    def commit(self) -> None:
        self._conn.commit()


class FakeDeckManager:
    """Minimal stand-in for Anki's ``col.decks``."""

    def __init__(self, decks: dict[int, dict[str, Any]] | None = None) -> None:
        self._decks: dict[int, dict[str, Any]] = decks or {
            1: {"id": 1, "name": "Default", "dyn": 0, "conf": 1}
        }
        self._current_id: int = 1

    def all_names_and_ids(self) -> list[types.SimpleNamespace]:
        return [types.SimpleNamespace(id=d["id"], name=d["name"]) for d in self._decks.values()]

    def current(self) -> dict[str, Any]:
        return self._decks[self._current_id]

    def get(self, did: int, default: bool = True) -> dict[str, Any] | None:
        return self._decks.get(int(did), self._decks.get(1) if default else None)

    def id(self, name: str, create: bool = True) -> int | None:
        for d in self._decks.values():
            if d["name"] == name:
                return d["id"]
        if create:
            new_id = max(self._decks.keys(), default=0) + 1
            self._decks[new_id] = {"id": new_id, "name": name, "dyn": 0, "conf": 1}
            return new_id
        return None

    def name(self, did: int) -> str:
        d = self._decks.get(int(did))
        return d["name"] if d else ""

    def is_filtered(self, did: int) -> bool:
        d = self._decks.get(int(did))
        return bool(d and d.get("dyn"))

    def config_dict_for_deck_id(self, did: int) -> dict[str, Any]:
        return {
            "id": 1,
            "name": "Default",
            "new": {"perDay": 20, "delays": [1, 10]},
            "rev": {"perDay": 200},
            "lapse": {"delays": [10]},
            "desiredRetention": 0.9,
        }

    def deck_tree(self) -> types.SimpleNamespace:
        return types.SimpleNamespace(deck_id=0, name="", children=[])


class FakeSched:
    """Minimal stand-in for Anki's ``col.sched``."""

    def __init__(self, day_cutoff: int = 1_700_000_000, today: int = 1) -> None:
        self.day_cutoff = day_cutoff
        self.today = today

    def deck_due_tree(self) -> types.SimpleNamespace:
        return types.SimpleNamespace(
            deck_id=0,
            name="",
            new_count=0,
            learn_count=0,
            review_count=0,
            children=[],
        )


class FakeCollection:
    """Lightweight Anki-compatible collection backed by a real temporary SQLite DB."""

    def __init__(
        self,
        db_path: pathlib.Path,
        *,
        crt: int = 1_700_000_000,
        day_cutoff: int = 1_700_086_400,
        today: int = 1,
    ) -> None:
        self.path = str(db_path)
        self.conn = sqlite3.connect(self.path)
        self.db = FakeDB(self.conn)
        self.mod = crt * 1000
        self.scm = crt * 1000
        self.crt = crt
        self.decks = FakeDeckManager()
        self.sched = FakeSched(day_cutoff=day_cutoff, today=today)
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS col (
                id integer PRIMARY KEY,
                crt integer NOT NULL,
                mod integer NOT NULL,
                scm integer NOT NULL,
                ver integer NOT NULL,
                dty integer NOT NULL,
                usn integer NOT NULL,
                ls integer NOT NULL,
                conf text NOT NULL,
                models text NOT NULL,
                decks text NOT NULL,
                dconf text NOT NULL,
                tags text NOT NULL
            );
            CREATE TABLE IF NOT EXISTS decks (
                id integer PRIMARY KEY,
                name text NOT NULL,
                mtime_secs integer NOT NULL DEFAULT 0,
                usn integer NOT NULL DEFAULT 0,
                common blob NOT NULL DEFAULT X'',
                kind blob NOT NULL DEFAULT X''
            );
            CREATE TABLE IF NOT EXISTS notes (
                id integer PRIMARY KEY,
                guid text NOT NULL,
                mid integer NOT NULL,
                mod integer NOT NULL,
                usn integer NOT NULL DEFAULT 0,
                tags text NOT NULL DEFAULT '',
                flds text NOT NULL DEFAULT '',
                sfld text NOT NULL DEFAULT '',
                csum integer NOT NULL DEFAULT 0,
                flags integer NOT NULL DEFAULT 0,
                data text NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS cards (
                id integer PRIMARY KEY,
                nid integer NOT NULL,
                did integer NOT NULL,
                ord integer NOT NULL DEFAULT 0,
                mod integer NOT NULL DEFAULT 0,
                usn integer NOT NULL DEFAULT 0,
                type integer NOT NULL DEFAULT 0,
                queue integer NOT NULL DEFAULT 0,
                due integer NOT NULL DEFAULT 0,
                ivl integer NOT NULL DEFAULT 0,
                factor integer NOT NULL DEFAULT 2500,
                reps integer NOT NULL DEFAULT 0,
                lapses integer NOT NULL DEFAULT 0,
                left integer NOT NULL DEFAULT 0,
                odue integer NOT NULL DEFAULT 0,
                odid integer NOT NULL DEFAULT 0,
                flags integer NOT NULL DEFAULT 0,
                data text NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS revlog (
                id integer PRIMARY KEY,
                cid integer NOT NULL,
                usn integer NOT NULL DEFAULT 0,
                ease integer NOT NULL,
                ivl integer NOT NULL,
                lastIvl integer NOT NULL,
                factor integer NOT NULL,
                time integer NOT NULL,
                type integer NOT NULL
            );
            """
        )
        self.conn.execute(
            "INSERT OR IGNORE INTO col (id, crt, mod, scm, ver, dty, usn, ls, conf, models, decks, dconf, tags) "
            "VALUES (1, ?, ?, ?, 18, 0, 0, 0, '{}', '{}', '{}', '{}', '{}')",
            (self.crt, self.mod, self.scm),
        )
        self.conn.execute(
            "INSERT OR IGNORE INTO decks (id, name) VALUES (1, 'Default')"
        )
        self.conn.commit()

    def card_count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM cards") or 0)

    def close(self) -> None:
        self.conn.close()


def make_fake_col(
    tmp_path: pathlib.Path,
    *,
    filename: str = "collection.anki2",
    crt: int = 1_700_000_000,
    day_cutoff: int = 1_700_086_400,
    today: int = 1,
) -> FakeCollection:
    """Create a real temporary SQLite Anki-compatible collection in ``tmp_path``."""
    return FakeCollection(tmp_path / filename, crt=crt, day_cutoff=day_cutoff, today=today)


def patch_user_files(monkeypatch: Any, tmp_path: pathlib.Path) -> pathlib.Path:
    """Redirect ``user_files`` paths for any loaded ``elemental.*`` modules into ``tmp_path``."""
    uf = tmp_path / "user_files"
    uf.mkdir(parents=True, exist_ok=True)
    uf_str = str(uf)

    def _patch(mod_name: str, attr: str, value: Any) -> None:
        mod = sys.modules.get(f"elemental.{mod_name}")
        if mod is not None and hasattr(mod, attr):
            monkeypatch.setattr(mod, attr, value, raising=False)

    _patch("startup_cache", "_dir", uf_str)
    _patch("focus_log", "_dir", uf_str)
    _patch("device_sync", "_dir", uf_str)
    _patch("transitions", "_log_dir", uf_str)
    _patch("background", "_dir", uf_str)
    _patch("background", "FOLDER", str(uf / "backgrounds"))
    _patch("background", "_STATE", str(uf / "background_state.json"))
    _patch("time_left", "_ACC_FILE", str(uf / "time_accuracy.json"))
    _patch("time_left", "_CALIB_FILE", str(uf / "time_calib.json"))
    _patch("themes", "PERSONAL_FILE", str(uf / "photo_themes.json"))
    _patch("themes", "PERSONAL_PHOTOS", str(uf / "theme_photos"))
    _patch("moments", "_STATE", str(uf / "moments.json"))
    _patch("forecast_band", "LOG_PATH", str(uf / "forecast_log.json"))
    _patch("greetings", "_FILE", str(uf / "greetings.json"))
    _patch("theme_rotation", "_STATE", str(uf / "theme_rotation.json"))
    _patch("feedback", "_id_path", str(uf / "feedback_id"))
    _patch("ai_search", "ROOT", str(uf / "ai"))
    _patch("anking_style", "BACKUPS", str(uf / "anking_backups"))
    _patch("mac_wallpapers", "_USER", uf_str)
    _patch("photo_copies", "FOLDER", str(uf / "photo_copies"))
    _patch("photo_packs", "_TMP", str(uf / "theme_download"))
    _patch("photo_packs", "_BEFORE", str(uf / "theme_before.json"))
    _patch("photo_packs", "PHOTO_DIR", str(uf / "photos"))
    _patch("photo_packs", "_STATE", str(uf / "photos.json"))
    _patch("slides", "DIR", str(uf / "slides"))

    # Disable background file-writing threads (e.g. review_pill ring debug log).
    rp = sys.modules.get("elemental.review_pill")
    if rp is not None:
        if hasattr(rp, "_write_ring_log"):
            monkeypatch.setattr(rp, "_write_ring_log", lambda stamped: None, raising=False)
        if hasattr(rp, "ring_log"):
            monkeypatch.setattr(rp, "ring_log", lambda line: None, raising=False)

    return uf
