"""
Reading a Mac's dynamic wallpapers: one .heic file holding several pictures and, in its
metadata, the sun position or time of day each picture is for.

Qt only sees the first picture, so this asks macOS itself (ImageIO, through ctypes). Only
imported on a Mac, or on an iPhone for a picture Qt can't read (pictures.py). Everything here can run outside the main thread, and nothing is written
but the copies asked for. It also takes a still from one of macOS's video wallpapers, and
mixes two pictures of the same view.
"""

from __future__ import annotations

import base64
import contextlib
import ctypes
import math
import plistlib
import re

_P, _N, _D = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_double


class _Rect(ctypes.Structure):
    _fields_ = [("x", _D), ("y", _D), ("w", _D), ("h", _D)]


class _Time(ctypes.Structure):          # CMTime
    _fields_ = [("value", ctypes.c_int64), ("scale", ctypes.c_int32), ("flags", ctypes.c_uint32), ("epoch", ctypes.c_int64)]


def _lib(path: str, table: dict):
    lib = ctypes.CDLL(path)
    for name, (res, args) in table.items():
        f = getattr(lib, name)
        f.restype, f.argtypes = res, args
    return lib


_FW = "/System/Library/Frameworks/%s.framework/%s"
_CF = _lib(_FW % ("CoreFoundation", "CoreFoundation"), {
    "CFRelease": (None, [_P]),
    "CFURLCreateFromFileSystemRepresentation": (_P, [_P, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool]),
    "CFStringCreateWithCString": (_P, [_P, ctypes.c_char_p, ctypes.c_uint32]),
    "CFNumberCreate": (_P, [_P, ctypes.c_long, _P]),
    "CFDictionaryCreateMutable": (_P, [_P, ctypes.c_long, _P, _P]),
    "CFDictionarySetValue": (None, [_P, _P, _P]),
    "CFDataGetLength": (ctypes.c_long, [_P]),
    "CFDataGetBytePtr": (_P, [_P]),
})
_IO = _lib(_FW % ("ImageIO", "ImageIO"), {
    "CGImageSourceCreateWithURL": (_P, [_P, _P]),
    "CGImageSourceGetCount": (_N, [_P]),
    "CGImageSourceCreateThumbnailAtIndex": (_P, [_P, _N, _P]),
    "CGImageSourceCopyMetadataAtIndex": (_P, [_P, _N, _P]),
    "CGImageMetadataCreateXMPData": (_P, [_P, _P]),
    "CGImageDestinationCreateWithURL": (_P, [_P, _P, _N, _P]),
    "CGImageDestinationAddImage": (None, [_P, _P, _P]),
    "CGImageDestinationFinalize": (ctypes.c_bool, [_P]),
})
_CG = _lib(_FW % ("CoreGraphics", "CoreGraphics"), {
    "CGImageGetWidth": (_N, [_P]),
    "CGImageGetHeight": (_N, [_P]),
    "CGColorSpaceCreateWithName": (_P, [_P]),
    "CGColorSpaceCreateDeviceGray": (_P, []),
    "CGBitmapContextCreate": (_P, [_P, _N, _N, _N, _N, _P, ctypes.c_uint32]),
    "CGBitmapContextCreateImage": (_P, [_P]),
    "CGContextSetInterpolationQuality": (None, [_P, ctypes.c_int]),
    "CGContextDrawImage": (None, [_P, _Rect, _P]),
    "CGContextClipToMask": (None, [_P, _Rect, _P]),
})
_OBJC = _lib("/usr/lib/libobjc.A.dylib", {
    "objc_autoreleasePoolPush": (_P, []),
    "objc_autoreleasePoolPop": (None, [_P]),
    "objc_getClass": (_P, [ctypes.c_char_p]),
    "sel_registerName": (_P, [ctypes.c_char_p]),
})


def _const(lib, name: str) -> int:
    return _P.in_dll(lib, name).value


def _address(lib, name: str) -> int:
    return ctypes.addressof(ctypes.c_char.in_dll(lib, name))


class _Pool:
    """Releases everything made through it at the end, in reverse order."""

    def __enter__(self):
        self._made, self._pool = [], _OBJC.objc_autoreleasePoolPush()
        return self

    def __call__(self, ref):
        if not ref:
            raise ValueError("unreadable picture")
        self._made.append(ref)
        return ref

    def __exit__(self, *_exc):
        for ref in reversed(self._made):
            _CF.CFRelease(ref)
        _OBJC.objc_autoreleasePoolPop(self._pool)

    def url(self, path: str):
        raw = path.encode()
        return self(_CF.CFURLCreateFromFileSystemRepresentation(None, raw, len(raw), False))

    def text(self, s: str):
        return self(_CF.CFStringCreateWithCString(None, s.encode(), 0x08000100))      # UTF-8

    def options(self, pairs: dict):
        """A dictionary of ImageIO options: {constant name: True | int | float}."""
        d = self(_CF.CFDictionaryCreateMutable(None, 0, _address(_CF, "kCFTypeDictionaryKeyCallBacks"),
                                               _address(_CF, "kCFTypeDictionaryValueCallBacks")))
        for name, v in pairs.items():
            if v is True or v is False:
                ref = _const(_CF, "kCFBooleanTrue" if v else "kCFBooleanFalse")
            elif isinstance(v, int):
                ref = self(_CF.CFNumberCreate(None, 4, ctypes.byref(ctypes.c_int64(v))))
            else:
                ref = self(_CF.CFNumberCreate(None, 6, ctypes.byref(_D(v))))
            _CF.CFDictionarySetValue(d, _const(_IO, name), ref)
        return d


def _source(pool: _Pool, path: str):
    return pool(_IO.CGImageSourceCreateWithURL(pool.url(path), None))


def count(path: str) -> int:
    """How many pictures the file holds; 0 if it isn't a picture macOS can read."""
    try:
        with _Pool() as pool:
            return int(_IO.CGImageSourceGetCount(_source(pool, path)))
    except ValueError:
        return 0


def _picture(pool: _Pool, src, index: int, side: int):
    """The picture, at most side pixels along its longer edge."""
    return pool(_IO.CGImageSourceCreateThumbnailAtIndex(src, index, pool.options({
        "kCGImageSourceCreateThumbnailFromImageAlways": True, "kCGImageSourceCreateThumbnailWithTransform": True,
        "kCGImageSourceThumbnailMaxPixelSize": int(side), "kCGImageSourceShouldCache": False})))


def _drawn(pool: _Pool, src, index: int, w: int, h: int, buf=None):
    """A context with the middle of the picture filling w x h, in sRGB. Smaller if the
    picture is (the shape is kept)."""
    probe = _picture(pool, src, index, 64)
    pw, ph = _CG.CGImageGetWidth(probe), _CG.CGImageGetHeight(probe)
    img = _picture(pool, src, index, math.ceil(max(pw, ph) * max(w / pw, h / ph)) + 2)
    return _filled(pool, img, w, h, buf)


def _filled(pool: _Pool, img, w: int, h: int, buf=None):
    iw, ih = _CG.CGImageGetWidth(img), _CG.CGImageGetHeight(img)
    k = max(w / iw, h / ih)
    if k > 1.02 and buf is None:
        w, h, k = round(w / k), round(h / k), 1.0
    space = pool(_CG.CGColorSpaceCreateWithName(_const(_CG, "kCGColorSpaceSRGB")))
    ctx = pool(_CG.CGBitmapContextCreate(buf, w, h, 8, w * 4, space, 2 | 2 << 12))   # BGRA, as QImage's RGB32
    _CG.CGContextSetInterpolationQuality(ctx, 3)
    _CG.CGContextDrawImage(ctx, _Rect((w - iw * k) / 2, (h - ih * k) / 2, iw * k, ih * k), img)
    return ctx


def save_jpeg(path: str, index: int, dest: str, w: int, h: int, quality: float = 0.86) -> None:
    """Save one of the pictures as a JPEG that fills w x h."""
    with _Pool() as pool:
        _write(pool, _drawn(pool, _source(pool, path), index, w, h), dest, quality)


def _write(pool: _Pool, ctx, dest: str, quality: float) -> None:
    img = pool(_CG.CGBitmapContextCreateImage(ctx))
    out = pool(_IO.CGImageDestinationCreateWithURL(pool.url(dest), pool.text("public.jpeg"), 1, None))
    _IO.CGImageDestinationAddImage(out, img, pool.options({"kCGImageDestinationLossyCompressionQuality": float(quality)}))
    if not _IO.CGImageDestinationFinalize(out):
        raise OSError("couldn't save " + dest)


class _Plane(ctypes.Structure):         # vImage_Buffer
    _fields_ = [("data", _P), ("height", _N), ("width", _N), ("row", _N)]


def save_mix(under: str, over: str, part: float, dest: str, quality: float = 0.86) -> None:
    """Save a picture part of the way (0 to 1) from one file to another of the same view. The
    top is a little ahead of the bottom.

    It mixes the square roots of the colors. That dims the whole view, the way light goes at
    dusk; mixing the colors themselves turns a bright sky over a dark one gray."""
    acc = _lib(_FW % ("Accelerate", "Accelerate"), {
        "vImageLookupTable_Planar8toPlanarF": (ctypes.c_long, [_P, _P, _P, ctypes.c_uint32]),
        "vDSP_vintb": (None, [_P, ctypes.c_long, _P, ctypes.c_long, _P, _P, ctypes.c_long, _N]),
        "vDSP_vsq": (None, [_P, ctypes.c_long, _P, ctypes.c_long, _N]),
        "vImageConvert_PlanarFtoPlanar8": (ctypes.c_long, [_P, _P, ctypes.c_float, ctypes.c_float, ctypes.c_uint32]),
    })
    lift = 0.05                     # keeps bands out of a sky that's nearly black
    roots = (ctypes.c_float * 256)(*(math.sqrt(v / 255 + lift) for v in range(256)))
    soft = 2.0                      # more: the top and the bottom closer together
    with _Pool() as pool:
        a = _picture(pool, _source(pool, under), 0, 1 << 14)
        w, h = _CG.CGImageGetWidth(a), _CG.CGImageGetHeight(a)
        n = w * 4
        bufs = [ctypes.create_string_buffer(n * h) for _ in range(2)]
        ctx = _filled(pool, a, w, h, bufs[0])
        _filled(pool, _picture(pool, _source(pool, over), 0, 1 << 14), w, h, bufs[1])
        rows = [(ctypes.c_float * n)() for _ in range(2)]
        byte = [_Plane(ctypes.addressof(b), 1, n, n) for b in bufs]
        real = [_Plane(ctypes.addressof(r), 1, n, n * 4) for r in rows]
        refs = [(ctypes.byref(b), ctypes.byref(r)) for b, r in zip(byte, real)]
        x, y = rows
        for r in range(h):
            t = ctypes.c_float(max(0.0, min(1.0, (part * (1 + soft) - r / h) / soft)))
            for b, f in refs:
                acc.vImageLookupTable_Planar8toPlanarF(b, f, roots, 0)
            acc.vDSP_vintb(x, 1, y, 1, ctypes.byref(t), x, 1, n)
            acc.vDSP_vsq(x, 1, x, 1, n)
            acc.vImageConvert_PlanarFtoPlanar8(refs[0][1], refs[0][0], 1 + lift, lift, 0)
            for b in byte:
                b.data += n
        _write(pool, ctx, dest, quality)


def _send(obj, name: str, *args, res=_P, types=()):
    return ctypes.CFUNCTYPE(res, _P, _P, *types)(("objc_msgSend", _OBJC))(obj, _OBJC.sel_registerName(name.encode()), *args)


def save_still(path: str, seconds: float, dest: str, w: int, h: int, quality: float = 0.86) -> None:
    """Save the frame a video shows at that time as a JPEG that fills w x h."""
    ctypes.CDLL(_FW % ("AVFoundation", "AVFoundation"))
    with _Pool() as pool:
        asset = _send(_OBJC.objc_getClass(b"AVURLAsset"), "URLAssetWithURL:options:", pool.url(path), None, types=(_P, _P))
        maker = asset and _send(_OBJC.objc_getClass(b"AVAssetImageGenerator"), "assetImageGeneratorWithAsset:", asset, types=(_P,))
        if not maker:
            raise ValueError("unreadable video")
        exact = _Time(0, 600, 1, 0)
        for name in ("setRequestedTimeToleranceBefore:", "setRequestedTimeToleranceAfter:"):
            _send(maker, name, exact, res=None, types=(_Time,))
        img = pool(_send(maker, "copyCGImageAtTime:actualTime:error:", _Time(round(seconds * 600), 600, 1, 0), None, None,
                         types=(_Time, _P, _P)))
        _write(pool, _filled(pool, img, w, h), dest, quality)


def pixels(path: str, index: int, w: int, h: int):
    """One of the pictures filling w x h, as raw BGRA bytes."""
    with _Pool() as pool:
        buf = ctypes.create_string_buffer(w * h * 4)
        _drawn(pool, _source(pool, path), index, w, h, buf)
        return buf.raw


def part(path: str, w: int, h: int, x: float, y: float, rows: int = 0):
    """(raw BGRA bytes, width, height): the picture covering w x h, or its own size if they're
    0, lined up x and y of the way across and down. rows: only that many from the top."""
    with _Pool() as pool:
        src, side = _source(pool, path), 1 << 14
        if w:
            probe = _picture(pool, src, 0, 64)
            pw, ph = _CG.CGImageGetWidth(probe), _CG.CGImageGetHeight(probe)
            side = math.ceil(max(pw, ph) * max(w / pw, h / ph)) + 2
        img = _picture(pool, src, 0, side)
        iw, ih = _CG.CGImageGetWidth(img), _CG.CGImageGetHeight(img)
        w, h = w or iw, h or ih
        rows = rows or h
        k = max(w / iw, h / ih)
        buf = ctypes.create_string_buffer(w * rows * 4)
        space = pool(_CG.CGColorSpaceCreateWithName(_const(_CG, "kCGColorSpaceSRGB")))
        ctx = pool(_CG.CGBitmapContextCreate(buf, w, rows, 8, w * 4, space, 2 | 2 << 12))
        _CG.CGContextSetInterpolationQuality(ctx, 3)
        _CG.CGContextDrawImage(ctx, _Rect((w - iw * k) * x, rows - ih * k - (h - ih * k) * y, iw * k, ih * k), img)
        return buf.raw, w, rows


# ──────────────────────────────────────────────────────────────
# When each picture is for
_META = re.compile(rb"apple_desktop:(solar|h24|apr)\s*(?:=\s*[\"']|>)\s*([A-Za-z0-9+/=\s]+)")
LAT = 37.0              # Apple's sun positions are California's
TWILIGHT = 2.5          # within this many hours of sunrise or sunset, a picture is tied to it


def times(path: str) -> tuple[str, dict]:
    """(kind, details) from the file: "solar" (sun positions), "h24" (times of day), "apr"
    (light and dark only), or "" when it has none."""
    found = {}
    with _Pool() as pool:
        src = _source(pool, path)
        meta = _IO.CGImageSourceCopyMetadataAtIndex(src, 0, None)
        if meta:
            data = _IO.CGImageMetadataCreateXMPData(pool(meta), None)
            if data:
                pool(data)
                xmp = ctypes.string_at(_CF.CFDataGetBytePtr(data), _CF.CFDataGetLength(data))
                for kind, text in _META.findall(xmp):
                    with contextlib.suppress(Exception):
                        found[kind.decode()] = plistlib.loads(base64.b64decode(text))
    for kind in ("solar", "h24", "apr"):
        if isinstance(found.get(kind), dict):
            return kind, found[kind]
    return "", {}


def _anchor(before_noon: bool, from_rise: float, day: float) -> tuple[str, float]:
    """A time as sky.py's anchors. from_rise: hours after sunrise (or, past noon, after
    sunset); day: hours of daylight."""
    kind = "rise" if before_noon else "set"
    if abs(from_rise) <= TWILIGHT:
        return kind, round(from_rise, 2)
    inside = from_rise > 0 if before_noon else from_rise < 0
    if inside:
        return "day", round((from_rise if before_noon else day + from_rise) / day, 3)
    return "night", round((24 - day + from_rise if before_noon else from_rise) / (24 - day), 3)


def _from_sun(altitude: float, azimuth: float) -> tuple[str, float]:
    a, z, la = math.radians(max(-89.9, min(89.9, altitude))), math.radians(azimuth % 360), math.radians(LAT)
    dec = math.asin(max(-1.0, min(1.0, math.sin(la) * math.sin(a) + math.cos(la) * math.cos(a) * math.cos(z))))
    hour = math.degrees(math.atan2(-math.sin(z) * math.cos(a),
                                   (math.sin(a) - math.sin(la) * math.sin(dec)) / math.cos(la))) / 15
    dec = max(-0.41, min(0.41, dec))            # no lower or higher than the sun gets there
    half = math.degrees(math.acos((math.sin(math.radians(-0.833)) - math.sin(la) * math.sin(dec))
                                  / (math.cos(la) * math.cos(dec)))) / 15
    before = hour < 0
    return _anchor(before, hour + half if before else hour - half, 2 * half)


def _from_clock(t: float) -> tuple[str, float]:
    h = (t % 1) * 24
    return _anchor(h < 12, h - 6 if h < 12 else h - 18, 12)


def pair_frames(light, dark) -> list[tuple]:
    """Two pictures, one light and one dark: changing over while the sky does, mostly before
    sunrise and after sunset."""
    return [(dark, "rise", -1.1), (light, "rise", 0.5), (light, "set", -0.5), (dark, "set", 1.1)]


def frames(path: str) -> list[tuple[int, str, float]]:
    """[(picture number, anchor, value)] for sky.py: when in the day each picture shows.
    Empty if the file isn't a dynamic wallpaper."""
    n = count(path)
    if n < 2:
        return []
    kind, info = times(path)
    out = []
    with contextlib.suppress(Exception):
        if kind == "solar":
            out = [(int(s["i"]), *_from_sun(float(s["a"]), float(s["z"]))) for s in info["si"]]
        elif kind == "h24":
            out = [(int(s["i"]), *_from_clock(float(s["t"]))) for s in info["ti"]]
    out = [f for f in dict.fromkeys(out) if 0 <= f[0] < n]
    if len({f[0] for f in out}) >= 2:
        return out
    pair = info if kind == "apr" else info.get("ap")
    if not isinstance(pair, dict) and n > 2:
        return []                       # several pictures, nothing to say when they're for
    light, dark = (int(pair.get("l", 0)), int(pair.get("d", 1))) if isinstance(pair, dict) else (0, 1)
    if light == dark or not (0 <= light < n and 0 <= dark < n):
        return []
    return pair_frames(light, dark)
