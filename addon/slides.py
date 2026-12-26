"""Lecture slides for the Elemental Browser: reads a PDF or PowerPoint file, finds each slide's
closest cards with AI search, and keeps what it read in user_files/slides so a lecture opens again
at once. Everything stays on this computer."""
import base64
import hashlib
import json
import os
import re
import threading
import time
import zipfile
import xml.etree.ElementTree as ET

from aqt import mw

from . import lang
from .lang import num, tx, txn

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "slides")
RECENT = os.path.join(DIR, "recent.json")
KEEP = 8                # lectures kept in Recent
MIN_WORDS = 8           # a slide with fewer words joins the next one
PIECE = 180             # longer pages are matched in pieces of about this many words (the model reads ~190)
VERSION = 2             # saved lectures from an older version are read again
_SKIP = re.compile(r"^\s*(learning objectives?|objectives|outline|overview|agenda|roadmap|questions\??|"
                   r"references?|acknowledg|thank you|disclosures?)\b", re.I)


class SlideError(Exception):
    pass


# ──────────────────────────────────────────────────────────────
# Reading
def _clean(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def _keep(pages: list) -> list:
    """[(page, text)] -> the slides worth matching: no title, objectives or reference slides,
    short ones joined to the next."""
    out, carry = [], ""
    for k, (p, t) in enumerate(pages):
        t = _clean(t)
        if k == 0 and len(t.split()) < 25:     # the title slide
            continue
        if not t or _SKIP.match(t) or re.search(r"©|all rights reserved", t[:40], re.I):
            continue
        t = (carry + " " + t).strip()
        if len(t.split()) < MIN_WORDS:
            carry = t
            continue
        out.append({"page": p, "text": t[:12000]})
        carry = ""
    return out


def pieces(text: str) -> list:
    """A long page split at sentence ends into parts of about PIECE words, so all of it is read."""
    words = text.split()
    if len(words) <= PIECE + 20:
        return [text]
    n = -(-len(words) // PIECE)
    target = len(words) / n
    out, cur = [], []
    for sent in re.split(r"(?<=[.!?:;])\s+", text):
        w = sent.split()
        if cur and len(cur) + len(w) > target * 1.1:
            out.append(" ".join(cur))
            cur = []
        cur += w
        while len(cur) > target * 1.6:          # a run-on with no sentence ends
            out.append(" ".join(cur[:int(target)]))
            cur = cur[int(target):]
    if cur:
        if out and len(cur) < target * 0.35:
            out[-1] += " " + " ".join(cur)
        else:
            out.append(" ".join(cur))
    return out


def _title(meta: str, first: str, path: str) -> str:
    t = re.sub(r"^(microsoft (powerpoint|word) - )", "", (meta or "").strip(), flags=re.I)
    t = re.sub(r"\.(pptx?|pdf|key)$", "", t, flags=re.I).strip()
    if 3 <= len(t) <= 80 and not re.fullmatch(r"(slide|presentation|untitled)[\s\d]*", t, re.I):
        return t
    line = next((x.strip() for x in (first or "").splitlines() if len(x.strip()) > 2), "")
    if 3 <= len(line) <= 70:
        return line
    return os.path.splitext(os.path.basename(path))[0][:70]


def _read_pdf(path: str) -> dict:
    try:
        from PyQt6.QtPdf import QPdfDocument
    except Exception:
        raise SlideError(tx("This version of Anki can't read PDFs. Try the PowerPoint file."))
    doc = QPdfDocument(None)
    doc.load(path)
    n = doc.pageCount()
    if n <= 0:
        raise SlideError(tx("Couldn't open this PDF."))
    pages = [(p, doc.getAllText(p).text()) for p in range(n)]
    try:
        meta = doc.metaData(QPdfDocument.MetaDataField.Title) or ""
    except Exception:
        meta = ""
    slides = _keep(pages)
    thumbs = [_thumb(doc, s["page"], 192) for s in slides]
    doc.close()
    return {"kind": "pdf", "pages": n, "slides": slides, "thumbs": thumbs,
            "name": _title(str(meta), pages[0][1], path)}


_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}t"
_P = "{http://schemas.openxmlformats.org/drawingml/2006/main}p"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _xml_text(data: bytes) -> str:
    root = ET.fromstring(data)
    return "\n".join("".join(t.text or "" for t in p.iter(_A)) for p in root.iter(_P)).strip()


def _rels(z, part: str) -> dict:
    d, f = os.path.split(part)
    try:
        root = ET.fromstring(z.read(f"{d}/_rels/{f}.rels"))
    except KeyError:
        return {}
    out = {}
    for r in root:
        tgt = r.get("Target") or ""
        out[r.get("Id")] = (r.get("Type") or "", os.path.normpath(os.path.join(d, tgt)).replace("\\", "/"))
    return out


def _read_pptx(path: str) -> dict:
    try:
        z = zipfile.ZipFile(path)
        pres = ET.fromstring(z.read("ppt/presentation.xml"))
    except Exception:
        raise SlideError(tx("Couldn't open this PowerPoint file."))
    rels = _rels(z, "ppt/presentation.xml")
    order = [rels.get(s.get(_R), ("", ""))[1] for s in pres.iter() if s.tag.endswith("}sldId")]
    pages = []
    for k, part in enumerate(p for p in order if p):
        try:
            text = _xml_text(z.read(part))
            for typ, tgt in _rels(z, part).values():
                if typ.endswith("/notesSlide"):
                    note = re.sub(r"^\s*\d+\s*$", "", _xml_text(z.read(tgt)), flags=re.M)
                    text += "\n" + note
        except Exception:
            continue
        pages.append((k, text))
    meta = ""
    try:
        core = ET.fromstring(z.read("docProps/core.xml"))
        meta = next((e.text or "" for e in core if e.tag.endswith("}title")), "")
    except Exception:
        pass
    slides = _keep(pages)
    return {"kind": "pptx", "pages": len(pages), "slides": slides, "thumbs": [None] * len(slides),
            "name": _title(meta, pages[0][1] if pages else "", path)}


def read(path: str) -> dict:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        lec = _read_pdf(path)
    elif ext == ".pptx":
        lec = _read_pptx(path)
    elif ext in (".ppt", ".key"):
        raise SlideError(tx("Save this file as PDF or .pptx first."))
    else:
        raise SlideError(tx("Choose a PDF or PowerPoint file."))
    if not lec["slides"]:
        raise SlideError(tx("This file has no text to read."))
    return lec


# ──────────────────────────────────────────────────────────────
# Pictures of the slides (PDF only)
def _on_white(img):
    from PyQt6.QtGui import QColor, QImage, QPainter
    out = QImage(img.size(), QImage.Format.Format_RGB32)
    out.fill(QColor("white"))
    qp = QPainter(out)
    qp.drawImage(0, 0, img)
    qp.end()
    return out


def _page(doc, p: int, W: int):
    """The whole page drawn W wide, on white."""
    from PyQt6.QtCore import QSize
    sz = doc.pagePointSize(p)
    if sz.width() <= 0:
        return None
    return _on_white(doc.render(p, QSize(W, max(1, int(W * sz.height() / sz.width())))))


def _uri(img, w: int, q: int = 82) -> str:
    from PyQt6.QtCore import QBuffer, QIODevice, Qt
    img = img.scaledToWidth(w, Qt.TransformationMode.SmoothTransformation)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG", q)
    return "data:image/jpeg;base64," + base64.b64encode(bytes(buf.data())).decode()


def _thumb(doc, p: int, w: int):
    try:
        img = _page(doc, p, 520)
        return _uri(img, w) if img is not None else None
    except Exception:
        return None


def picture(path: str, page: int, callback) -> None:
    """A large picture of one PDF page, made in the background: callback(uri or None) on main."""
    def run():
        uri = None
        try:
            if path and os.path.exists(path) and path.lower().endswith(".pdf"):
                from PyQt6.QtPdf import QPdfDocument
                doc = QPdfDocument(None)
                doc.load(path)
                if 0 <= page < doc.pageCount():
                    img = _page(doc, page, 1400)
                    uri = _uri(img, 900, 86) if img is not None else None
                doc.close()
        except Exception:
            uri = None
        mw.taskman.run_on_main(lambda: callback(uri))
    threading.Thread(target=run, name="elemental-slide-picture", daemon=True).start()



# ──────────────────────────────────────────────────────────────
# The line a card is about, on a PDF page
_BUL = "•▪●○◦■□➢►‣✓"
_NOLINE = re.compile(r"^(.{0,40}\s)?(learning )?objectives?\b|photo credit|image (credit|source)|https?://|doi:|©|"
                     r"all rights reserved|et al\.", re.I)
HL_MIN = 0.78           # the best line has to score at least this, or nothing is marked
_lines = {}             # (path, page, model) -> (lines with their boxes, vectors), the last few pages
_lines_lock = threading.Lock()


def _units(raw: str) -> list:
    """Bullets, sentences and lines of a page's text, a wrapped line joined to the one before it.
    -> [(start, end, text)] with offsets into raw."""
    cuts = {0, len(raw)}
    for m in re.finditer("[%s]" % _BUL, raw):
        cuts.add(m.start())
    for m in re.finditer(r"[.?!]\s+(?=[A-Z0-9“\"(])", raw):
        cuts.add(m.end())
    for m in re.finditer(r"\r?\n", raw):
        nxt = raw[m.end():m.end() + 1]
        if nxt and nxt not in _BUL and (nxt.islower() or raw[:m.start()].rstrip().endswith((",", "-", "–", "(", "/"))):
            continue                    # a wrapped line
        cuts.add(m.start())
        cuts.add(m.end())
    cuts, out = sorted(cuts), []
    strip = _BUL + " \t\r\n"
    for a, b in zip(cuts, cuts[1:]):
        seg = raw[a:b]
        t = _clean(seg.strip(strip))
        if len(t.split()) < 5 or _NOLINE.search(t):
            continue                    # titles, labels, objectives and credits are never marked
        out.append((a + len(seg) - len(seg.lstrip(strip)), b - (len(seg) - len(seg.rstrip(" \t\r\n"))), t))
    return out


def _merge(boxes: list) -> list:
    """Boxes on the same row of text become one, so the marks don't overlap."""
    out = []
    for b in sorted(boxes, key=lambda b: (round(b[1], 2), b[0])):
        o = out[-1] if out else None
        if o and abs((o[1] + o[3] / 2) - (b[1] + b[3] / 2)) < min(o[3], b[3]) / 2 and b[0] - (o[0] + o[2]) < 0.03:
            x0, y0 = min(o[0], b[0]), min(o[1], b[1])
            x1, y1 = max(o[0] + o[2], b[0] + b[2]), max(o[1] + o[3], b[1] + b[3])
            out[-1] = [x0, y0, round(x1 - x0, 4), round(y1 - y0, 4)]
        else:
            out.append(list(b))
    return out


def _page_lines(path: str, page: int, model: str):
    with _lines_lock:
        return _page_lines_now(path, page, model)


def _page_lines_now(path: str, page: int, model: str):
    k = (path, page, model)
    if k in _lines:
        return _lines[k]
    from PyQt6.QtPdf import QPdfDocument
    from . import ai_search
    doc = QPdfDocument(None)
    doc.load(path)
    res = ([], None)
    try:
        if 0 <= page < doc.pageCount():
            sz = doc.pagePointSize(page)
            W, H = sz.width(), sz.height()
            raw = doc.getAllText(page).text()
            lines = []
            for a, b, t in _units(raw):
                boxes = []
                for poly in doc.getSelectionAtIndex(page, a, b - a).bounds():
                    r = poly.boundingRect()
                    if r.width() > 0 and r.height() > 0:
                        boxes.append([round((r.x() - 2) / W, 4), round((r.y() - 1.5) / H, 4),
                                      round((r.width() + 4) / W, 4), round((r.height() + 3) / H, 4)])
                if boxes:
                    lines.append((t, _merge(boxes)))
            if lines:
                res = (lines, ai_search.embed_texts([t for t, _ in lines], "passage"))
    finally:
        doc.close()
    if len(_lines) > 40:
        _lines.pop(next(iter(_lines)))
    _lines[k] = res
    return res


def highlight(path: str, page: int, nid: int, callback) -> None:
    """Boxes (fractions of the page: x, y, w, h) around the line(s) a note is about, found in the
    background: callback(boxes) on main, empty when no line stands out or the page has no text."""
    def run():
        boxes = []
        try:
            from . import ai_search
            if path and os.path.exists(path) and path.lower().endswith(".pdf"):
                lines, vecs = _page_lines(path, page, ai_search.current_model())
                have, nv = ai_search.note_vectors([nid])
                if lines and have:
                    sims = vecs @ nv[0]
                    order = sims.argsort()[::-1]
                    if sims[order[0]] >= HL_MIN:
                        pick = [order[0]] + ([order[1]] if len(order) > 1 and sims[order[0]] - sims[order[1]] < 0.01 else [])
                        boxes = [bx for i in pick for bx in lines[int(i)][1]]
        except Exception:
            boxes = []
        mw.taskman.run_on_main(lambda: callback(boxes))
    threading.Thread(target=run, name="elemental-slide-line", daemon=True).start()

# ──────────────────────────────────────────────────────────────
# Saved lectures
def _key(path: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:16]


def _load_json(p: str, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(p: str, obj) -> None:
    os.makedirs(DIR, exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(tmp, p)


def recent() -> list:
    out = []
    for r in _load_json(RECENT, []):
        if isinstance(r, dict) and os.path.exists(os.path.join(DIR, f"{r.get('key')}.json")):
            out.append({k: r.get(k) for k in ("key", "name", "slides", "when")})
    return out


def _remember(lec: dict) -> None:
    rows = [r for r in _load_json(RECENT, []) if isinstance(r, dict) and r.get("key") != lec["key"]]
    rows.insert(0, {"key": lec["key"], "name": lec["name"], "path": lec.get("path"),
                    "slides": len(lec["slides"]), "when": int(time.time())})
    for old in rows[KEEP:]:
        for f in os.listdir(DIR):
            if f.startswith(str(old.get("key")) + "."):
                try:
                    os.remove(os.path.join(DIR, f))
                except OSError:
                    pass
    _save_json(RECENT, rows[:KEEP])


def forget(key: str) -> None:
    rows = [r for r in _load_json(RECENT, []) if isinstance(r, dict) and r.get("key") != key]
    _save_json(RECENT, rows)
    for f in os.listdir(DIR) if os.path.isdir(DIR) else []:
        if f.startswith(key + "."):
            try:
                os.remove(os.path.join(DIR, f))
            except OSError:
                pass


def _vecs_path(key: str, model: str) -> str:
    return os.path.join(DIR, f"{key}.{re.sub(r'[^a-z0-9_-]', '', model.lower())}.npy")


# ──────────────────────────────────────────────────────────────
# Opening a lecture: read (or reopen) it, then match its slides
def open_lecture(path: str = None, key: str = None, progress=None, done=None) -> None:
    """Calls progress(text) and finally done(lecture or None, error) on the main thread.
    lecture: {key, name, path, kind, slides: [{page, text}], thumbs, matches}."""
    from . import ai_search
    progress = progress or (lambda s: None)

    def fail(msg):
        mw.taskman.run_on_main(lambda: done(None, msg))

    def read_it():
        try:
            if key:
                lec = _load_json(os.path.join(DIR, f"{key}.json"), None)
                if not lec:
                    return fail(tx("This file is no longer saved. Open it again."))
                if lec.get("v") != VERSION and lec.get("path") and os.path.exists(lec["path"]):
                    path0 = lec["path"]
                    lec = read(path0)
                    lec.update(key=key, v=VERSION, path=path0)
                    _save_json(os.path.join(DIR, f"{key}.json"), lec)
            else:
                k = _key(path)
                lec = _load_json(os.path.join(DIR, f"{k}.json"), None)
                if not lec or lec.get("v") != VERSION:
                    lec = read(path)
                    lec["key"], lec["v"] = k, VERSION
                lec["path"] = path
                _save_json(os.path.join(DIR, f"{k}.json"), lec)
            mw.taskman.run_on_main(lambda: match(lec))
        except SlideError as e:
            fail(str(e))
        except Exception as e:
            fail(tx("Couldn't read this file: {error}", error=(str(e).splitlines() or [""])[0][:120]))

    def match(lec):
        model = ai_search.current_model()
        vecs = None
        try:
            np = ai_search.numpy_mod()
            p = _vecs_path(lec["key"], model)
            if os.path.exists(p):
                vecs = np.load(p)
        except Exception:
            vecs = None
        parts, owner = [], []          # each slide's text, in pieces when it's long
        for i, s in enumerate(lec["slides"]):
            for t in pieces(s["text"]):
                parts.append(t)
                owner.append(i)
        ns = len(lec["slides"])
        if vecs is not None and len(vecs) != len(parts):
            vecs = None

        def step(d, n):
            progress(tx("Matching pages… {n} of {of}", n=min(ns, round(d * ns / max(1, n))), of=ns))

        def got(status, res):
            if status == "loading":
                progress(tx("Loading AI search…"))
                return
            if status != "ok":
                done(None, str(res))
                return
            try:
                if vecs is None:
                    np = ai_search.numpy_mod()
                    np.save(_vecs_path(lec["key"], res["model"]), res["vecs"])
                _remember(lec)
            except Exception:
                pass
            merged = [{} for _ in range(ns)]   # a slide's pieces pooled: each card at its best score and z
            for i, ms in zip(owner, res["matches"]):
                for nid, sc, z in ms:
                    o = merged[i].get(nid)
                    merged[i][nid] = (nid, max(sc, o[1]), max(z, o[2])) if o else (nid, sc, z)
            lec["matches"] = [sorted(m.values(), key=lambda x: -x[2]) for m in merged]
            done(lec, None)
        progress(tx("Matching pages…") if vecs is not None else tx("Matching pages… {n} of {of}", n=0, of=ns))
        ai_search.match_slides(parts, vecs, step, got)

    progress(tx("Reading the file…"))
    threading.Thread(target=read_it, name="elemental-slides-read", daemon=True).start()
