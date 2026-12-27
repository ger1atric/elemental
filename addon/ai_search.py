"""
Built-in AI search for the Elemental Browser (optional download).

A small medical text model (MedEmbed-small, Apache-2.0) runs on this computer with ONNX Runtime.
Nothing is installed into Anki: the first time someone turns it on, the model (~35 MB) and three
Python packages built for this computer (numpy, onnxruntime, tokenizers: ~25 MB, from PyPI) are
downloaded into user_files/ai/, each checked against its published SHA-256.

Then every note is turned into a 384-number vector once ("indexing", ~90 notes/s on an M-series
Mac), kept per profile in user_files/ai/index/<profile>/, and kept up to date as notes change.
A search turns the query into a vector the same way and ranks notes by similarity, with a small
boost for notes that contain the query's words.

Everything heavy runs on background threads; ONNX Runtime releases the GIL while it works.
Collection access is read-only (SELECT queries).
"""

from __future__ import annotations

import hashlib
import html as _html
import json
import os
import platform
import re
import shutil
import sys
import threading
import time
import urllib.request
import zipfile

from aqt import gui_hooks, mw

from . import lang
from .lang import num, tx, txn

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "ai")
LIB = os.path.join(ROOT, "lib")
MODEL_ROOT = os.path.join(ROOT, "model")
INSTALLED = os.path.join(ROOT, "installed.json")
REMOVE_MARK = os.path.join(ROOT, ".remove")

DIM = 384
MAX_TOKENS = 256        # ≈ the same results as the model's full 512 (tested), at about half the work
BATCH = 16
SAVE_EVERY = 4000       # notes between saves while indexing
TOP_NOTES = 500         # notes a search returns (their cards, best first)
KEYWORD_BOOST = 0.03    # added to a note's score for containing all of the query's words
BOOST_POOL = 300        # how many of the best notes get checked for the query's words
PHRASE_BOOST = 0.08     # added for containing a two-word query exactly as typed
PHRASE_TIER = 10.0      # three or more words (or a quoted query) found exactly: those notes come first
UNLOAD_AFTER = 600      # seconds without a search before the model leaves memory
PACKAGES_MB = 36        # numpy + onnxruntime + tokenizers, roughly (shown before downloading)

# The models: int8 ONNX exports pinned to exact commits and checked by hash. All three are 12-layer,
# 384-number models, so indexing takes about as long with each.
#   pool: how one vector is made from the token vectors ("cls": the first token, "mean": the average)
#   query / passage: text put before a search / a note, as each model was trained
_TOK_MED = ("tokenizer.json", 711396, "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66", [
    "https://huggingface.co/abhinand/MedEmbed-small-v0.1/resolve/40a5850d046cfdb56154e332b4d7099b63e8d50e/tokenizer.json",
    "https://huggingface.co/Romelianism/MedEmbed-small-v0.1/resolve/eef88ec4da45db1840ec2aad317b404887a7c1d1/tokenizer.json",
    "https://huggingface.co/Xenova/bge-small-en-v1.5/resolve/ea104dacec62c0de699686887e3f920caeb4f3e3/tokenizer.json",
])
MODELS = {
    # abhinand/MedEmbed-small-v0.1 (Apache-2.0); two hosts carry the identical file
    "medical": {"name": tx("Medical|AI model"), "pool": "cls", "query": "", "passage": "", "mb": 35, "files": [
        ("model.onnx", 34053395, "b0114814cebb264a44ad5f95e81ae838e10bf6149fde939011206dc94cf8f3b1", [
            "https://huggingface.co/Romelianism/MedEmbed-small-v0.1/resolve/eef88ec4da45db1840ec2aad317b404887a7c1d1/onnx/model_quantized.onnx",
            "https://huggingface.co/grazh/abhinand-MedEmbed-small-v0.1-onnx/resolve/41a3eac0f3eec92256dbe9d3690bb91a194b7e7b/onnx/model_quantized.onnx",
        ]), _TOK_MED]},
    # BAAI/bge-small-en-v1.5 (MIT): the general English model MedEmbed-small was trained from
    "general": {"name": tx("General|AI model"), "pool": "cls", "query": "Represent this sentence for searching relevant passages: ",
                "passage": "", "mb": 35, "files": [
        ("model.onnx", 34014426, "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4", [
            "https://huggingface.co/Xenova/bge-small-en-v1.5/resolve/ea104dacec62c0de699686887e3f920caeb4f3e3/onnx/model_quantized.onnx",
        ]), _TOK_MED]},
    # intfloat/multilingual-e5-small (MIT): about 90 languages, English included
    "multi": {"name": tx("Multilingual|AI model"), "pool": "mean", "query": "query: ", "passage": "passage: ", "mb": 135, "files": [
        ("model.onnx", 118308185, "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193", [
            "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/onnx/model_quantized.onnx",
        ]),
        ("tokenizer.json", 17082730, "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39", [
            "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/tokenizer.json",
        ])]},
}


def model_dir(key: str) -> str:
    return os.path.join(MODEL_ROOT, key)


def model_tag(key: str) -> str:
    return MODELS[key]["files"][0][2][:12]
# Packages: the tested versions first; otherwise the newest release with a build for this computer.
PACKAGES = [("numpy", "2.5.5", 3), ("onnxruntime", "1.32.0", 2), ("tokenizers", "0.23.3", 1)]
PRUNE = {"onnxruntime": ("transformers", "quantization", "tools", "datasets")}

_get_config = None
_write_config = None
_listeners = []
_st_lock = threading.Lock()
_status = {"state": "none"}
_last_push = 0.0


# ──────────────────────────────────────────────────────────────
# Settings (kept in Elemental's config under "eb_ai")
def setup(get_config, write_config) -> None:
    global _get_config, _write_config
    _get_config, _write_config = get_config, write_config
    _finish_remove()
    _migrate()
    for hook, fn in ((gui_hooks.profile_did_open, _on_profile_open),
                     (gui_hooks.profile_will_close, _on_profile_close),
                     (gui_hooks.operation_did_execute, _on_op)):
        try:
            hook.remove(fn)
        except Exception:
            pass
        hook.append(fn)
    p = settings().get("pending")
    if p and (p not in MODELS or p == current_model() or not packages_ok() or not model_ok(p)):
        save_settings(pending=None)     # its download never finished
    p = pending_model()
    _set(state="ready" if installed() else "none", pend=p, pstate="index" if p else None)
    global _timer
    try:
        from aqt.qt import QTimer
        if _timer is None:
            _timer = QTimer(mw)
            _timer.timeout.connect(maybe_unload)
            _timer.start(60_000)
    except Exception:
        pass


_timer = None


def _migrate() -> None:
    """The first build kept one model in model/ and each profile's index in index/<profile>/:
    those belong to the Medical model."""
    try:
        old = os.path.join(MODEL_ROOT, "model.onnx")
        if os.path.exists(old):
            os.makedirs(model_dir("medical"), exist_ok=True)
            for f in ("model.onnx", "tokenizer.json"):
                if os.path.exists(os.path.join(MODEL_ROOT, f)):
                    os.replace(os.path.join(MODEL_ROOT, f), os.path.join(model_dir("medical"), f))
        base = os.path.join(ROOT, "index")
        for prof in (os.listdir(base) if os.path.isdir(base) else []):
            d = os.path.join(base, prof)
            if os.path.exists(os.path.join(d, "meta.json")):
                os.makedirs(os.path.join(d, "medical"), exist_ok=True)
                for f in ("vectors.i8", "meta.json"):
                    if os.path.exists(os.path.join(d, f)):
                        os.replace(os.path.join(d, f), os.path.join(d, "medical", f))
    except Exception:
        pass


def current_model() -> str:
    """The model searches use; before one is chosen, the one suggested for this collection."""
    k = settings().get("model")
    if k in MODELS:
        if model_ok(k) or not packages_ok():
            return k
        for o in MODELS:            # an older build saved a model whose download didn't finish
            if model_ok(o):
                return o
        return k
    if packages_ok() and model_ok("medical"):
        return "medical"            # installed by the first build
    return suggested_model()


def pending_model():
    """A model being downloaded or indexed to replace the current one (searches keep the current
    one until it's done), or None."""
    k = settings().get("pending")
    return k if k in MODELS and k != current_model() else None


def _target() -> str:
    """The model the indexer works on: the pending one once it's downloaded."""
    p = pending_model()
    return p if p and packages_ok() and model_ok(p) else current_model()


_suggest = {}


def suggested_model() -> str:
    """"multi" when most notes aren't English, else "medical". Read once per profile from 400 notes."""
    try:
        name = mw.pm.name
    except Exception:
        name = None
    if name in _suggest:
        return _suggest[name]
    k = "medical"
    try:
        rows = mw.col.db.list("select flds from notes order by random() limit 400")
        other = sum(1 for f in rows if not _looks_english(note_text(f)))
        if rows and other / len(rows) > 0.4:
            k = "multi"
    except Exception:
        return k
    _suggest[name] = k
    return k


_EN = set("the of and to in is a an for with that are by as on or from which this be it was at not "
          "what how most can its after due".split())


def _looks_english(t: str) -> bool:
    letters = [c for c in t if c.isalpha()]
    if not letters:
        return True
    if sum(1 for c in letters if ord(c) > 0x24F) / len(letters) > 0.3:     # CJK, Cyrillic, Arabic…
        return False
    words = re.findall(r"[a-zA-Z\u00C0-\u024F]+", t.lower())
    if len(words) < 6:
        return True
    return sum(1 for w in words if w in _EN) / len(words) >= 0.04


def browser_opened() -> None:
    """The browser opened: bring the index up to date now (it reports real counts)."""
    global _dirty
    if installed() and not settings().get("paused"):
        if _idx_thread is None or not _idx_thread.is_alive():
            _dirty = True
            start_indexing()


def settings() -> dict:
    try:
        s = (_get_config() or {}).get("eb_ai") or {}
        return s if isinstance(s, dict) else {}
    except Exception:
        return {}


def save_settings(**kw) -> None:
    if _write_config is None:
        return
    cfg = _get_config()
    s = dict(cfg.get("eb_ai") or {})
    s.update(kw)
    cfg["eb_ai"] = s
    _write_config(cfg, clear_caches=False)


def skip_decks() -> list:
    return [int(d) for d in (settings().get("skip") or []) if str(d).isdigit()]


# ──────────────────────────────────────────────────────────────
# Status, pushed to the open browser window
def listen(fn) -> None:
    if fn not in _listeners:
        _listeners.append(fn)


def unlisten(fn) -> None:
    if fn in _listeners:
        _listeners.remove(fn)


def status() -> dict:
    with _st_lock:
        s = dict(_status)
    s["paused"] = bool(settings().get("paused"))
    s["model"] = current_model()
    extra = 0 if packages_ok() else PACKAGES_MB
    s["models"] = [{"key": k, "name": m["name"], "dl": (0 if model_ok(k) else m["mb"]) + extra} for k, m in MODELS.items()]
    return s


def _set(force: bool = True, **kw) -> None:
    global _last_push
    with _st_lock:
        _status.update(kw)
    now = time.time()
    if not force and now - _last_push < 0.5:
        return
    _last_push = now
    s = status()

    def push():
        for fn in list(_listeners):
            try:
                fn(s)
            except Exception:
                pass
    try:
        mw.taskman.run_on_main(push)
    except Exception:
        pass


# ──────────────────────────────────────────────────────────────
# Which builds of the packages fit this computer
def _py_tag() -> str:
    return f"cp{sys.version_info[0]}{sys.version_info[1]}"


def _plat_ok():
    """A function telling whether a wheel's platform tag runs here, or None (not supported)."""
    m = platform.machine().lower()
    if sys.maxsize < 2 ** 32:
        return None
    if sys.platform == "darwin":
        arch = "arm64" if m in ("arm64", "aarch64") else "x86_64"
        try:
            have = tuple(int(x) for x in (platform.mac_ver()[0] or "10.15").split(".")[:2])
        except Exception:
            have = (10, 15)
        if len(have) == 1:
            have = (have[0], 0)

        def ok(tag):
            g = re.fullmatch(r"macosx_(\d+)_(\d+)_(\w+)", tag)
            if not g or g.group(3) not in (arch, "universal2"):
                return False
            return (int(g.group(1)), int(g.group(2))) <= have
        return ok
    if sys.platform == "win32":
        want = "win_arm64" if m in ("arm64", "aarch64") else "win_amd64"
        return lambda tag: tag == want
    if sys.platform.startswith("linux"):
        arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(m, m)
        try:
            lib, ver = os.confstr("CS_GNU_LIBC_VERSION").split()
            glibc = tuple(int(x) for x in ver.split(".")[:2])
        except Exception:
            return None     # musl and others: no manylinux builds
        legacy = {"manylinux1": (2, 5), "manylinux2010": (2, 12), "manylinux2014": (2, 17)}

        def ok(tag):
            g = re.fullmatch(r"manylinux_(\d+)_(\d+)_(\w+)", tag)
            if g:
                return g.group(3) == arch and (int(g.group(1)), int(g.group(2))) <= glibc
            for name, need in legacy.items():
                if tag == f"{name}_{arch}":
                    return need <= glibc
            return False
        return ok
    return None


def supported() -> bool:
    return sys.version_info >= (3, 9) and not is_ios() and _plat_ok() is not None


def is_ios() -> bool:
    """An iPhone or iPad (Anki through Kioku and the like). Python there can say it's macOS, but iOS
    won't load libraries an app downloads, so AI search can't run. The browser page tells us what
    WebKit says (set_ios); the rest are fallbacks for before it has opened."""
    try:
        if settings().get("ios"):
            return True
    except Exception:
        pass
    if sys.platform == "ios":
        return True
    try:
        if (os.uname().machine or "").startswith(("iPhone", "iPad", "iPod")):
            return True
    except Exception:
        pass
    home, exe = os.path.expanduser("~"), sys.executable or ""
    return home.startswith(("/var/mobile/", "/private/var/mobile/")) or "/var/containers/Bundle/" in exe


def set_ios(on: bool) -> None:
    """What the browser page saw: an iPhone or iPad, or not."""
    try:
        if bool(settings().get("ios")) != bool(on):
            save_settings(ios=bool(on))
    except Exception:
        pass


def _wheel_fits(filename: str, plat_ok) -> bool:
    if not filename.endswith(".whl"):
        return False
    parts = filename[:-4].split("-")
    if len(parts) < 5:
        return False
    pys, abis, plats = parts[-3].split("."), parts[-2].split("."), parts[-1].split(".")
    me = _py_tag()
    mine = int(me[2:])
    py_ok = any(p == me or (p.startswith("cp3") and "abi3" in abis and int(p[2:]) <= mine) or p == "py3" for p in pys)
    abi_ok = any(a in (me, "abi3", "none") for a in abis)
    return py_ok and abi_ok and any(plat_ok(p) for p in plats)


def _vtuple(v: str):
    return tuple(int(x) for x in v.split(".")) if re.fullmatch(r"\d+(\.\d+)*", v) else None


def _resolve(name: str, prefer: str, below_major: int, plat_ok) -> dict:
    data = json.loads(_get(f"https://pypi.org/pypi/{name}/json").decode("utf-8"))
    rel = data.get("releases") or {}
    order = [prefer] + sorted((v for v in rel if _vtuple(v) and _vtuple(v)[0] < below_major and v != prefer),
                              key=_vtuple, reverse=True)
    for v in order:
        for f in rel.get(v) or []:
            if f.get("yanked"):
                continue
            if _wheel_fits(f.get("filename", ""), plat_ok):
                return {"name": name, "version": v, "url": f["url"], "size": int(f.get("size") or 0),
                        "sha256": (f.get("digests") or {}).get("sha256", "")}
    raise RuntimeError(tx("No build of {name} for this computer.", name=name))


# ──────────────────────────────────────────────────────────────
# Download and install
_UA = {"User-Agent": "Elemental-Anki-addon"}


def _ssl():
    try:
        import ssl
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return None


def _get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=30, context=_ssl()) as r:
        return r.read()


class _Cancelled(Exception):
    pass


_install_thread = None
_cancel = threading.Event()


def packages_ok() -> bool:
    return os.path.exists(INSTALLED) and os.path.isdir(LIB) and not os.path.exists(REMOVE_MARK)


def model_ok(key: str) -> bool:
    return all(os.path.exists(os.path.join(model_dir(key), f[0])) for f in MODELS[key]["files"])


def installed() -> bool:
    """The packages and the chosen model are here."""
    return packages_ok() and model_ok(current_model())


def install(key: str = None) -> None:
    """Download everything (in the background), then start indexing. With AI search already
    working, another model downloads as the pending one and searches carry on meanwhile."""
    global _install_thread
    if not supported() or (_install_thread is not None and _install_thread.is_alive()):
        return
    key = key or current_model()
    if packages_ok() and model_ok(key):
        start_indexing()
        return
    pend = installed() and key != current_model()
    _cancel.clear()
    size = ((0 if packages_ok() else PACKAGES_MB) + MODELS[key]["mb"]) * 1_000_000
    if pend:
        _set(pend=key, pstate="get", pgot=0, psize=size, perr="")
    else:
        _set(state="get", got=0, size=size, err="")
    _install_thread = threading.Thread(target=_install, args=(key, pend), name="elemental-ai-install", daemon=True)
    _install_thread.start()


def cancel_install() -> None:
    _cancel.set()


def _join_install() -> None:
    _cancel.set()
    t = _install_thread
    if t is not None and t.is_alive():
        t.join(timeout=40)


def _download(urls, size_hint: int, sha256: str, dest: str, progress) -> None:
    last = None
    for url in urls:
        try:
            h = hashlib.sha256()
            req = urllib.request.Request(url, headers=_UA)
            with urllib.request.urlopen(req, timeout=30, context=_ssl()) as r, open(dest + ".part", "wb") as f:
                while True:
                    if _cancel.is_set():
                        raise _Cancelled()
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    progress(len(chunk))
            if sha256 and h.hexdigest() != sha256:
                raise RuntimeError(tx("A downloaded file didn't match its checksum."))
            os.replace(dest + ".part", dest)
            return
        except _Cancelled:
            raise
        except Exception as e:      # try the next host
            last = e
            try:
                os.remove(dest + ".part")
            except OSError:
                pass
    raise RuntimeError(str(last) if last else tx("Download failed."))


def _unpack(whl: str, into: str, name: str) -> None:
    with zipfile.ZipFile(whl) as z:
        for info in z.infolist():
            top = info.filename.split("/")[0]
            sub = info.filename.split("/")[1] if "/" in info.filename else ""
            if top == name and sub in PRUNE.get(name, ()):
                continue
            if "/tests/" in info.filename:
                continue
            out = os.path.realpath(os.path.join(into, info.filename))
            if not out.startswith(os.path.realpath(into) + os.sep):
                continue        # never write outside the folder
            if info.is_dir():
                os.makedirs(out, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            mode = (info.external_attr >> 16) & 0o777
            if mode:
                os.chmod(out, mode)


def _install(key: str, pend: bool = False) -> None:
    tmp = os.path.join(ROOT, "tmp")
    g, s = ("pgot", "psize") if pend else ("got", "size")
    try:
        plat_ok = _plat_ok()
        if plat_ok is None or sys.version_info < (3, 9):
            raise RuntimeError(tx("AI search doesn't run on this computer."))
        need_lib, need_model = not packages_ok(), not model_ok(key)
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(os.path.join(tmp, "lib"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "model"), exist_ok=True)
        wheels = [_resolve(n, v, m, plat_ok) for n, v, m in PACKAGES] if need_lib else []
        files = MODELS[key]["files"] if need_model else []
        total = sum(w["size"] for w in wheels) + sum(f[1] for f in files)
        got = [0]

        def progress(n):
            got[0] += n
            _set(force=False, **{g: got[0], s: total})
        _set(**{g: 0, s: total})
        for w in wheels:
            whl = os.path.join(tmp, w["url"].rsplit("/", 1)[-1])
            _download([w["url"]], w["size"], w["sha256"], whl, progress)
            _unpack(whl, os.path.join(tmp, "lib"), w["name"])
            os.remove(whl)
        for name, size, sha, urls in files:
            _download(urls, size, sha, os.path.join(tmp, "model", name), progress)
        if need_lib:
            shutil.rmtree(LIB, ignore_errors=True)
            os.replace(os.path.join(tmp, "lib"), LIB)
        if need_model:
            os.makedirs(MODEL_ROOT, exist_ok=True)
            shutil.rmtree(model_dir(key), ignore_errors=True)
            os.replace(os.path.join(tmp, "model"), model_dir(key))
        shutil.rmtree(tmp, ignore_errors=True)
        if pend:
            _peng.unload()
            _peng.load(key)             # make sure it really runs here before calling it done
            _set(pstate="index", pdone=0, ptotal=0, peta=None, perr="")
            mw.taskman.run_on_main(start_indexing)
            return
        _engine.unload()
        _engine.load(key)
        if need_lib:
            with open(INSTALLED, "w") as f:
                json.dump({"packages": {w["name"]: w["version"] for w in wheels}, "at": int(time.time())}, f)
        _set(state="index", done=0, total=0, err="")
        mw.taskman.run_on_main(lambda: _after_install(key))
    except _Cancelled:
        shutil.rmtree(tmp, ignore_errors=True)
        _set(**({"pend": None, "pstate": None} if pend else {"state": "none"}))
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        if pend:                        # searches stay on the current model
            _peng.unload()
            msg = _short(e)
            mw.taskman.run_on_main(lambda: _pending_failed(key, msg))
        else:
            _engine.unload()
            _set(state="error", err=_short(e))


def _after_install(key: str) -> None:
    save_settings(paused=False, model=key, pending=None)
    start_indexing()


def _pending_failed(key: str, err: str) -> None:
    if settings().get("pending") == key:
        save_settings(pending=None)
    _set(pend=key, pstate="error", perr=err)


def _short(e) -> str:
    s = str(e) or e.__class__.__name__
    return s if len(s) < 160 else s[:157] + "…"


def remove() -> None:
    """Delete the download and every profile's index."""
    _join_install()
    stop_indexing(wait=True)
    for e in (_engine, _peng):
        e.unload()
    _index.clear()
    _pidx.clear()
    try:
        shutil.rmtree(ROOT)
    except Exception:
        # Windows keeps loaded libraries locked: finish when Anki next starts
        try:
            os.makedirs(ROOT, exist_ok=True)
            open(REMOVE_MARK, "w").close()
        except Exception:
            pass
    save_settings(engine=None, paused=False, model=None, pending=None)
    _disk[0] = 0.0
    _set(state="none", done=0, total=0, pend=None, pstate=None)


def _finish_remove() -> None:
    if os.path.exists(REMOVE_MARK):
        shutil.rmtree(ROOT, ignore_errors=True)


_disk = [0.0, 0]


def disk_mb() -> int:
    if time.time() - _disk[0] < 30:
        return _disk[1]
    tot = 0
    for base, _dirs, files in os.walk(ROOT):
        for f in files:
            try:
                tot += os.path.getsize(os.path.join(base, f))
            except OSError:
                pass
    _disk[:] = [time.time(), round(tot / 1e6)]
    return _disk[1]


# ──────────────────────────────────────────────────────────────
# The model
class _Engine:
    def __init__(self):
        self.lock = threading.Lock()
        self.sess = None
        self.tok = None
        self.np = None
        self.key = None
        self.used = 0.0

    def load(self, key: str = None):
        key = key or current_model()
        with self.lock:
            if self.sess is not None and self.key == key:
                self.used = time.time()
                return
            self.sess = None
            spec, mdir = MODELS[key], model_dir(key)
            if LIB not in sys.path:
                sys.path.append(LIB)        # appended: a numpy another add-on already loaded wins
            import numpy as np
            import onnxruntime as ort
            from tokenizers import Tokenizer
            tok = Tokenizer.from_file(os.path.join(mdir, "tokenizer.json"))
            tok.enable_truncation(MAX_TOKENS)
            tok.no_padding()
            pad = next((tok.token_to_id(t) for t in ("[PAD]", "<pad>") if tok.token_to_id(t) is not None), 0)
            so = ort.SessionOptions()
            so.intra_op_num_threads = max(1, min(8, (os.cpu_count() or 4) - 2))
            so.inter_op_num_threads = 1
            try:
                so.add_session_config_entry("session.intra_op.allow_spinning", "0")    # no busy-waiting
            except Exception:
                pass
            sess = ort.InferenceSession(os.path.join(mdir, "model.onnx"), so, providers=["CPUExecutionProvider"])
            self.np, self.tok, self.pad, self.spec = np, tok, pad, spec
            self.inputs = {i.name for i in sess.get_inputs()}
            outs = [o.name for o in sess.get_outputs()]
            self.out = "sentence_embedding" if "sentence_embedding" in outs else outs[0]
            self.sess, self.key = sess, key
            self.used = time.time()
            self.embed(["heart failure"])   # a first run, so a broken build fails here

    def unload(self):
        with self.lock:
            self.sess = None
            self.tok = None

    def loaded(self) -> bool:
        return self.sess is not None

    def embed(self, texts: list, kind: str = "passage"):
        """Unit vectors (float32, one row per text). kind: "passage" (a note) or "query" (a search)."""
        np, sess, tok, spec = self.np, self.sess, self.tok, self.spec
        if sess is None:
            raise RuntimeError(tx("The model isn't loaded."))
        self.used = time.time()
        pre = spec[kind]
        enc = tok.encode_batch([pre + t for t in texts] if pre else texts)
        n = max((len(e.ids) for e in enc), default=1)
        ids = np.full((len(enc), n), self.pad, dtype=np.int64)
        mask = np.zeros((len(enc), n), dtype=np.int64)
        for k, e in enumerate(enc):
            ids[k, :len(e.ids)] = e.ids
            mask[k, :len(e.ids)] = 1
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        v = sess.run([self.out], feed)[0]
        if v.ndim == 3:
            if spec["pool"] == "mean":      # the average of the note's tokens
                v = (v * mask[..., None]).sum(1) / np.maximum(mask.sum(1, keepdims=True), 1)
            else:
                v = v[:, 0]                 # the first ([CLS]) token
        v = v.astype(np.float32)
        norm = np.linalg.norm(v, axis=1, keepdims=True)
        norm[norm == 0] = 1
        return v / norm


_engine = _Engine()     # the model searches use
_peng = _Engine()       # a pending model, while it indexes


# ──────────────────────────────────────────────────────────────
# Note text
_CLOZE = re.compile(r"\{\{c\d+::(.*?)(?:::[^}]*)?\}\}", re.S)


def note_text(flds: str) -> str:
    parts = []
    for s in flds.split("\x1f"):
        s = _CLOZE.sub(r"\1", s)
        s = re.sub(r"\[sound:[^\]]*\]", " ", s)
        s = re.sub(r"<(br|div|p|li)[^>]*>", " ", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = re.sub(r"\s+", " ", _html.unescape(s)).strip()
        if len(s) > 2:
            parts.append(s)
    return " | ".join(parts)[:1500]


# ──────────────────────────────────────────────────────────────
# The index: one int8 vector per note, per profile
def _profile_dir(key: str = None):
    try:
        name = mw.pm.name or "default"
    except Exception:
        name = "default"
    safe = re.sub(r"[^\w.-]+", "_", name)[:60] or "default"
    return os.path.join(ROOT, "index", safe, key or current_model())     # each model keeps its own index


class _Index:
    def __init__(self):
        self.lock = threading.Lock()
        self.clear()

    def clear(self):
        self.dir = None
        self.n = 0
        self.nids = None
        self.mods = None
        self.vecs = None
        self.pos = {}
        self.changed = False

    def ensure(self, np, key: str = None):
        d = _profile_dir(key)
        with self.lock:
            if self.dir == d and self.vecs is not None:
                return
            self.clear()
            self.dir = d
            meta_p, vec_p = os.path.join(d, "meta.json"), os.path.join(d, "vectors.i8")
            try:
                with open(meta_p, encoding="utf-8") as f:
                    meta = json.load(f)
                if meta.get("dim") != DIM or meta.get("model") != model_tag(os.path.basename(d)) or meta.get("tokens") != MAX_TOKENS:
                    raise ValueError("made with another model")
                n = len(meta["nids"])
                v = np.fromfile(vec_p, dtype=np.int8)
                if v.size != n * DIM:
                    raise ValueError("size mismatch")
                cap = max(1024, n)
                self.vecs = np.zeros((cap, DIM), dtype=np.int8)
                self.vecs[:n] = v.reshape(n, DIM)
                self.nids = np.zeros(cap, dtype=np.int64)
                self.mods = np.zeros(cap, dtype=np.int64)
                self.nids[:n] = meta["nids"]
                self.mods[:n] = meta["mods"]
                self.n = n
            except Exception:
                self.vecs = np.zeros((1024, DIM), dtype=np.int8)
                self.nids = np.zeros(1024, dtype=np.int64)
                self.mods = np.zeros(1024, dtype=np.int64)
                self.n = 0
            self.pos = {int(x): i for i, x in enumerate(self.nids[:self.n])}

    def put(self, np, nids, mods, vecs):
        q = np.clip(np.rint(vecs * 127), -127, 127).astype(np.int8)
        with self.lock:
            for k, nid in enumerate(nids):
                i = self.pos.get(nid)
                if i is None:
                    if self.n == len(self.nids):
                        cap = len(self.nids) * 2
                        for name in ("vecs", "nids", "mods"):
                            old = getattr(self, name)
                            new = np.zeros((cap,) + old.shape[1:], dtype=old.dtype)
                            new[:self.n] = old[:self.n]
                            setattr(self, name, new)
                    i = self.n
                    self.n += 1
                    self.pos[nid] = i
                    self.nids[i] = nid
                self.mods[i] = mods[k]
                self.vecs[i] = q[k]
            self.changed = True

    def drop(self, np, gone: set):
        if not gone:
            return
        with self.lock:
            keep = np.array([int(x) not in gone for x in self.nids[:self.n]], dtype=bool)
            m = int(keep.sum())
            self.vecs[:m] = self.vecs[:self.n][keep]
            self.nids[:m] = self.nids[:self.n][keep]
            self.mods[:m] = self.mods[:self.n][keep]
            self.n = m
            self.pos = {int(x): i for i, x in enumerate(self.nids[:m])}
            self.changed = True

    def save(self):
        with self.lock:
            if not self.changed or self.dir is None:
                return
            n, d = self.n, self.dir
            vec = self.vecs[:n].copy()
            meta = {"dim": DIM, "model": model_tag(os.path.basename(d)), "tokens": MAX_TOKENS,
                    "nids": [int(x) for x in self.nids[:n]], "mods": [int(x) for x in self.mods[:n]]}
            self.changed = False
        os.makedirs(d, exist_ok=True)
        vec.tofile(os.path.join(d, "vectors.i8.tmp"))
        with open(os.path.join(d, "meta.json.tmp"), "w") as f:
            json.dump(meta, f)
        os.replace(os.path.join(d, "vectors.i8.tmp"), os.path.join(d, "vectors.i8"))
        os.replace(os.path.join(d, "meta.json.tmp"), os.path.join(d, "meta.json"))

    def snapshot(self):
        with self.lock:
            return self.n, self.nids, self.vecs


_index = _Index()       # the current model's
_pidx = _Index()        # a pending model's


# ──────────────────────────────────────────────────────────────
# Indexing: brings the index up to date with the collection, in the background
_idx_thread = None
_idx_key = None         # the model the indexer is working on
_stop = threading.Event()
_dirty = True           # notes may have changed since the last pass
_last_sync = 0.0


def start_indexing() -> None:
    global _idx_thread
    if not installed() or settings().get("paused") or mw.col is None:
        _set(state=_resting_state())
        return
    if _idx_thread is not None and _idx_thread.is_alive():
        if _idx_key in (None, _target()):
            return
        stop_indexing(wait=True)        # a pending model is ready: it goes first
    _stop.clear()
    _idx_thread = threading.Thread(target=_index_pass, name="elemental-ai-index", daemon=True)
    _idx_thread.start()


def stop_indexing(wait: bool = False) -> None:
    _stop.set()
    t = _idx_thread
    if wait and t is not None and t.is_alive():
        t.join(timeout=15)


def pause() -> None:
    save_settings(paused=True)
    stop_indexing()
    _set(state=_resting_state())


def resume() -> None:
    save_settings(paused=False)
    start_indexing()


def reindex() -> None:
    cancel_pending()
    stop_indexing(wait=True)
    with _index.lock:
        d = _profile_dir()
        _index.clear()
    shutil.rmtree(d, ignore_errors=True)
    global _dirty
    _dirty = True
    save_settings(paused=False)
    start_indexing()


def set_model(key: str) -> None:
    """Use another model. With AI search working, the new one downloads and indexes as the
    pending model while searches keep the current one; it takes over once its index is done.
    Every model keeps its own index, so switching back only catches up."""
    global _dirty
    if key not in MODELS:
        return
    if not installed():             # nothing to keep: pick it and set it up
        _join_install()
        stop_indexing(wait=True)
        save_settings(model=key, pending=None)
        _engine.unload()
        with _index.lock:
            _index.clear()
        _dirty = True
        _set(pend=None, pstate=None)
        install(key)
        return
    if key == pending_model() and _status.get("pstate") != "error":
        return                      # already on its way
    cancel_pending(restart=False)
    _dirty = True
    if key == current_model():      # back to the current one: drop the pending one
        start_indexing()
        return
    save_settings(pending=key)
    if model_ok(key):
        _set(pend=key, pstate="index", pdone=0, ptotal=0, peta=None, perr="")
        stop_indexing(wait=True)    # the current model may be catching up
        start_indexing()
    else:
        install(key)


def cancel_pending(restart: bool = True) -> None:
    """Stop preparing a pending model (what it has indexed so far is kept)."""
    _join_install()
    if _idx_key is not None and _idx_key != current_model():
        stop_indexing(wait=True)
    if settings().get("pending"):
        save_settings(pending=None)
    _peng.unload()
    _pidx.clear()
    _set(pend=None, pstate=None, perr="")
    if restart:
        start_indexing()


def _promote(key: str) -> None:
    """A pending model finished indexing: searches use it from now on."""
    global _engine, _peng, _index, _pidx
    if pending_model() != key or not model_ok(key):
        return
    save_settings(model=key, pending=None)
    old = _engine
    _engine, _index, _peng, _pidx = _peng, _pidx, _Engine(), _Index()
    old.unload()
    with _st_lock:
        done, total = _status.get("pdone", 0), _status.get("ptotal", 0)
    _set(state="ready", done=done, total=total, eta=None, err="", pend=None, pstate=None)


def _resting_state() -> str:
    if not installed():
        return "none"
    s = _status
    if s.get("total") and s.get("done", 0) < s.get("total", 0):
        return "index"
    return "ready"


def _read_meta(d: str):
    """{nid: mod} from meta.json on disk when valid and matching vectors.i8, else None."""
    meta_p, vec_p = os.path.join(d, "meta.json"), os.path.join(d, "vectors.i8")
    try:
        with open(meta_p, encoding="utf-8") as f:
            meta = json.load(f)
        if meta.get("dim") != DIM or meta.get("model") != model_tag(os.path.basename(d)) or meta.get("tokens") != MAX_TOKENS:
            return None
        nids, mods = meta.get("nids"), meta.get("mods")
        if not (isinstance(nids, list) and isinstance(mods, list) and len(nids) == len(mods)):
            return None
        if os.path.getsize(vec_p) != len(nids) * DIM:
            return None
        return {int(nid): int(mod) for nid, mod in zip(nids, mods)}
    except Exception:
        return None


def _index_pass() -> None:
    global _dirty, _last_sync, _idx_key
    key = _target()
    pend = key != current_model()
    eng, idx = (_peng, _pidx) if pend else (_engine, _index)
    _idx_key = key

    def upd(force=True, state=None, **kw):      # a pending model reports in its own fields
        if pend:
            kw = {"p" + k: v for k, v in kw.items()}
            if state is not None:
                kw["pstate"] = state
        elif state is not None:
            kw["state"] = state
        _set(force=force, **kw)
    try:
        col = mw.col
        if col is None or _stop.is_set():
            return
        _dirty = False
        rows = col.db.all("select n.id, n.mod, max(c.queue >= 0) from notes n join cards c on c.nid = n.id group by n.id")
        cur = {nid: mod for nid, mod, _a in rows}
        d = _profile_dir(key)
        have = None
        with idx.lock:
            if idx.dir == d and idx.vecs is not None:
                have = {int(idx.nids[i]): int(idx.mods[i]) for i in range(idx.n)}
        if have is None:
            have = _read_meta(d)
        total = len(rows)
        if have is not None:
            gone = {nid for nid in have if nid not in cur}
            todo = [(nid, mod, act) for nid, mod, act in rows if have.get(nid) != mod]
            if not todo:
                ok = True
                if gone:
                    np = numpy_mod()
                    idx.ensure(np, key)
                    with idx.lock:
                        ok = idx.n == len(have)
                    if ok:
                        idx.drop(np, gone)
                        idx.save()
                if ok:
                    _last_sync = time.time()
                    if pend:
                        upd(state="index", done=total, total=total, eta=None, err="", run=0, run0=total)
                        if not _stop.is_set():
                            mw.taskman.run_on_main(lambda: _promote(key))
                    else:
                        upd(state="ready", done=total, total=total, eta=None, err="", run=0, run0=total)
                    return
        eng.load(key)
        np = eng.np
        idx.ensure(np, key)
        _last_sync = time.time()
        with idx.lock:
            gone = {int(x) for x in idx.nids[:idx.n] if int(x) not in cur}
            have = {int(idx.nids[i]): int(idx.mods[i]) for i in range(idx.n)}
        idx.drop(np, gone)
        todo = [(nid, mod, act) for nid, mod, act in rows if have.get(nid) != mod]
        todo.sort(key=lambda r: (-(r[2] or 0), r[0]))      # notes with active cards first
        done = total - len(todo)
        upd(state="index" if todo else "ready", done=done, total=total, eta=None, err="", run=len(todo), run0=done)     # run: notes this pass embeds
        t0, n0, since_save = time.time(), done, 0
        for s in range(0, len(todo), 256):
            if _stop.is_set():
                break
            chunk = todo[s:s + 256]
            mods = {nid: mod for nid, mod, _a in chunk}
            ids = ",".join(str(nid) for nid in mods)
            texts = [(nid, note_text(flds)) for nid, flds in col.db.all(f"select id, flds from notes where id in ({ids})")]
            texts.sort(key=lambda t: len(t[1]))                 # similar lengths batch well
            for b in range(0, len(texts), BATCH):
                if _stop.is_set():
                    break
                part = texts[b:b + BATCH]
                full = [(nid, t) for nid, t in part if t]
                vecs = eng.embed([t for _nid, t in full]) if full else np.zeros((0, DIM), np.float32)
                empty = [nid for nid, t in part if not t]
                if empty:                       # image-only notes: kept as a blank row, so they aren't redone
                    vecs = np.vstack([vecs, np.zeros((len(empty), DIM), np.float32)])
                nids = [nid for nid, _t in full] + empty
                idx.put(np, nids, [mods[nid] for nid in nids], vecs)
                done += len(part)
                since_save += len(part)
                rate = (done - n0) / max(0.5, time.time() - t0)
                upd(force=False, done=done, total=total, eta=round((total - done) / rate) if rate > 0 else None)
            if since_save >= SAVE_EVERY:
                idx.save()
                since_save = 0
        idx.save()
        finished = done >= total and not _stop.is_set()
        if pend:
            upd(state="index", done=done, total=total, eta=None)
            if finished:
                mw.taskman.run_on_main(lambda: _promote(key))
            else:
                eng.unload()
        else:
            upd(state="ready" if finished else ("index" if installed() else "none"), done=done, total=total, eta=None)
    except Exception as e:
        try:
            idx.save()
        except Exception:
            pass
        if pend:
            eng.unload()
            upd(state="error", err=_short(e))
        elif installed():
            _set(state="error", err=_short(e))
    finally:
        _idx_key = None


def _on_op(changes, _handler) -> None:
    global _dirty
    if getattr(changes, "note_text", False):
        _dirty = True


def _catch_up() -> None:
    """Index notes added or edited since the last pass (at most once a minute)."""
    if _dirty and time.time() - _last_sync > 60:
        start_indexing()


def _on_profile_open() -> None:
    global _dirty
    _dirty = True
    if installed() and _beta_on():
        _set(state="ready")
        try:
            from aqt.qt import QTimer
            QTimer.singleShot(30_000, start_indexing)       # let Anki finish starting first
        except Exception:
            pass


def _on_profile_close() -> None:
    stop_indexing(wait=True)
    for idx in (_index, _pidx):
        try:
            idx.save()
        except Exception:
            pass
        idx.clear()
    for e in (_engine, _peng):
        e.unload()


def _beta_on() -> bool:
    try:
        return bool((_get_config() or {}).get("beta_elemental_browser", False))
    except Exception:
        return False


def maybe_unload() -> None:
    """Free the model's memory after a while without searches (not while it's indexing)."""
    t = _idx_thread
    busy = t is not None and t.is_alive() and _idx_key == current_model()
    if _engine.loaded() and not busy and time.time() - _engine.used > UNLOAD_AFTER:
        _engine.unload()


# ──────────────────────────────────────────────────────────────
# Search
_STOP = set("""a an and are as at be by can cause causes caused do does for from how in into is it its
of on or that the their this to was what when where which who why with without after before during
between than then there these those used use using vs""".split())


def numpy_mod():
    """numpy from the download (or one another add-on already loaded)."""
    if LIB not in sys.path:
        sys.path.append(LIB)
    import numpy as np
    return np


def index_state():
    """(folder, notes) of the current model's index, to tell when it has changed."""
    np = numpy_mod()
    _index.ensure(np, current_model())
    with _index.lock:
        return _index.dir, _index.n


def note_vectors(nids):
    """Unit vectors (float32) of these notes from the current model's index, for the notes it has
    (image-only notes, saved as blank rows, are left out). Returns (nids found, matrix)."""
    np = numpy_mod()
    idx = _index
    idx.ensure(np, current_model())
    with idx.lock:
        have = [int(n) for n in nids if int(n) in idx.pos]
        rows = [idx.pos[n] for n in have]
        v = idx.vecs[rows].astype(np.float32) if rows else np.zeros((0, DIM), np.float32)
    norm = np.linalg.norm(v, axis=1)
    keep = norm > 0
    v = v[keep] / norm[keep][:, None]
    return [n for n, k in zip(have, keep) if k], v


def embed_texts(texts: list, kind: str = "passage"):
    """Unit vectors for these texts with the current model (loads it if needed)."""
    key = current_model()
    _engine.load(key)
    return _engine.embed(texts, kind)


def search(query: str, callback) -> None:
    """Rank notes by meaning. Calls callback(status, card_ids) on the main thread:
    ("loading", None) first if the model has to load, then ("ok", ids) or ("error", message)."""
    if not installed():
        callback("error", tx("AI search isn't set up yet."))
        return
    skip = set()
    try:
        for did in skip_decks():
            skip.update(int(x) for x in mw.col.decks.deck_and_child_ids(did))
    except Exception:
        pass
    if not _engine.loaded():
        callback("loading", None)
    _catch_up()

    def run():
        try:
            res = _search(query, skip)
            mw.taskman.run_on_main(lambda: callback("ok", res))
        except Exception as e:
            msg = _short(e)
            mw.taskman.run_on_main(lambda: callback("error", tx("AI search failed: {error}", error=msg)))
    threading.Thread(target=run, name="elemental-ai-search", daemon=True).start()


def _phrase(query: str):
    """The query as a phrase to find exactly: outer quotes and end punctuation dropped.
    Returns (phrase, whether it was quoted)."""
    q = re.sub(r"\s+", " ", query).strip()
    quoted = len(q) > 2 and q[0] in "\"\u201c" and q[-1] in "\"\u201d"
    if quoted:
        q = q[1:-1].strip()
    return q.strip(" .,;:!?"), quoted


def _search(query: str, skip: set) -> list:
    key, eng, idx = current_model(), _engine, _index
    eng.load(key)
    np = eng.np
    idx.ensure(np, key)
    qv = eng.embed([query], "query")[0]
    n, nids, vecs = idx.snapshot()
    if n == 0:
        return []
    scores = np.empty(n, dtype=np.float32)
    for s in range(0, n, 8192):
        e = min(n, s + 8192)
        scores[s:e] = vecs[s:e].astype(np.float32) @ qv
    scores /= 127.0
    k = min(n, TOP_NOTES * 2)
    top = np.argpartition(-scores, k - 1)[:k] if k < n else np.arange(n)
    cand = {int(nids[i]): float(scores[i]) for i in top}
    col = mw.col
    # notes with the query exactly as typed (Anki's own search, so formatting inside a word doesn't
    # hide it): a three-word phrase or a quoted one puts them first, two words give a bump
    phrase, quoted = _phrase(query)
    nw = len(re.findall(r"\w+", phrase))
    if nw >= 2 or (quoted and nw):
        try:
            from anki.collection import SearchNode
            hits = col.find_notes(col.build_search_string(SearchNode(literal_text=phrase)))
        except Exception:
            hits = []
        if hits:
            bonus = PHRASE_TIER if (quoted or nw >= 3) else PHRASE_BOOST
            row = None
            for nid in hits:
                nid = int(nid)
                if nid not in cand:
                    if row is None:
                        row = {int(x): i for i, x in enumerate(nids)}
                    i = row.get(nid)
                    cand[nid] = float(scores[i]) if i is not None else 0.0
                cand[nid] += bonus
    # a small boost for notes that contain the query's words
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2 and w not in _STOP]
    if words and cand:
        pats = [re.compile(r"\b" + re.escape(w)) for w in words]
        ids = ",".join(str(x) for x in sorted(cand, key=cand.get, reverse=True)[:BOOST_POOL])
        for nid, flds in col.db.all(f"select id, flds from notes where id in ({ids})"):
            text = note_text(flds).lower()
            hit = sum(1 for p in pats if p.search(text))
            if hit:
                cand[nid] += KEYWORD_BOOST * hit / len(pats)
    best = sorted(cand, key=cand.get, reverse=True)
    # their cards, best note first, leaving out skipped decks
    ids = ",".join(str(x) for x in best)
    by_note = {}
    for cid, nid, did, odid in col.db.all(f"select id, nid, did, odid from cards where nid in ({ids}) order by ord"):
        if (odid or did) in skip:
            continue
        by_note.setdefault(nid, []).append(cid)
    out = []
    for nid in best:
        if nid in by_note:
            out.extend(by_note[nid])
            if len(out) >= TOP_NOTES * 2:
                break
    return out


# ──────────────────────────────────────────────────────────────
# Lecture slides: each slide's closest notes
SLIDE_TOP = 10          # notes kept per slide
SLIDE_Z = 3.5           # the loosest the page's strictness goes: how far above the slide's average match a note stands


def match_slides(texts: list, vecs, progress, callback) -> None:
    """Find each slide's closest notes in the background. vecs: saved slide vectors for the current
    model, or None to embed the texts. progress(done, total) and callback(status, result) run on
    the main thread; result is {"model", "vecs", "matches": [[(nid, score, z), ...] per slide]}."""
    if not installed():
        callback("error", tx("AI search isn't set up yet."))
        return
    if not _engine.loaded():
        callback("loading", None)
    _catch_up()

    def run():
        try:
            res = _match_slides(texts, vecs, progress)
            mw.taskman.run_on_main(lambda: callback("ok", res))
        except Exception as e:
            msg = _short(e)
            mw.taskman.run_on_main(lambda: callback("error", tx("Couldn't match the file:") + " " + msg))
    threading.Thread(target=run, name="elemental-slides", daemon=True).start()


def _match_slides(texts: list, vecs, progress) -> dict:
    key, eng, idx = current_model(), _engine, _index
    eng.load(key)
    np = eng.np
    idx.ensure(np, key)
    if vecs is None or len(vecs) != len(texts):
        parts = []
        for s in range(0, len(texts), 8):
            parts.append(eng.embed(texts[s:s + 8], "passage"))
            done = min(len(texts), s + 8)
            mw.taskman.run_on_main(lambda d=done: progress(d, len(texts)))
        vecs = np.concatenate(parts) if parts else np.zeros((0, 1), np.float32)
    n, nids, nv = idx.snapshot()
    out = {"model": key, "vecs": vecs, "matches": [[] for _ in texts]}
    if n == 0 or not len(texts):
        return out
    S = np.empty((n, len(texts)), dtype=np.float32)
    for s in range(0, n, 8192):
        e = min(n, s + 8192)
        S[s:e] = nv[s:e].astype(np.float32) @ vecs.T
    S /= 127.0
    mu, sd = S.mean(0), S.std(0) + 1e-6
    k = min(n, SLIDE_TOP)
    for j in range(len(texts)):
        col_ = S[:, j]
        top = np.argpartition(-col_, k - 1)[:k] if k < n else np.arange(n)
        top = top[np.argsort(-col_[top])]
        zs = (col_[top] - mu[j]) / sd[j]
        out["matches"][j] = [(int(nids[i]), float(col_[i]), round(float(z), 2)) for i, z in zip(top, zs) if z >= SLIDE_Z]
    return out
