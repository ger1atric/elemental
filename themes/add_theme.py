#!/usr/bin/env python3
"""Add a photo theme to list.json, for every Elemental out there. See README.md."""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import types
import unicodedata

from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(os.path.dirname(HERE), "addon")
LIST = os.path.join(HERE, "list.json")
WIDE, SMALL = 2560, 540


def addon(name):
    """One of the add-on's modules that don't need Anki."""
    if "elemental" not in sys.modules:
        pkg = types.ModuleType("elemental")
        pkg.__path__ = [ADDON]
        sys.modules["elemental"] = pkg
    return __import__(f"elemental.{name}", fromlist=["x"])


def key_of(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def encoded(im, kind, most, quality):
    """The picture as bytes, at the best quality that fits."""
    while True:
        out = io.BytesIO()
        im.save(out, kind, quality=quality, **({"method": 6} if kind == "WEBP" else {"optimize": True, "progressive": True}))
        if out.tell() <= most or quality <= 40:
            return out.getvalue()
        quality -= 6


def look(im):
    """How a photo looks: its colors in a 4 x 4 grid."""
    return [c for px in im.convert("RGB").resize((4, 4), Image.BOX).getdata() for c in px]


def nearest(im, themes):
    mine, best = look(im), None
    for key, t in themes.THEMES.items():
        path = os.path.join(ADDON, "builtin_backgrounds", "small", key + ".jpg")
        if t.get("photo") == key and os.path.isfile(path):
            far = sum((a - b) ** 2 for a, b in zip(mine, look(Image.open(path))))
            if best is None or far < best[0]:
                best = (far, key)
    return best[1]


def read():
    try:
        with open(LIST, encoding="utf-8") as f:
            return json.load(f)["themes"]
    except FileNotFoundError:
        return []


def write(entries):
    with open(LIST, "w", encoding="utf-8") as f:
        json.dump({"themes": entries}, f, ensure_ascii=False, indent=1)
        f.write("\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("photo", nargs="?")
    p.add_argument("--name")
    p.add_argument("--by", help="the photographer")
    p.add_argument("--page", help="https://unsplash.com/photos/…")
    p.add_argument("--like", help="copy this built-in theme's colors")
    p.add_argument("--colors", help="a JSON file with light and dark colors")
    p.add_argument("--photo-only", action="store_true")
    p.add_argument("--upload", action="store_true", help="add the photo to the themes release")
    p.add_argument("--remove", metavar="NAME")
    a = p.parse_args()
    entries = read()
    if a.remove:
        key = key_of(a.remove)
        if all(e["key"] != key for e in entries):
            sys.exit(f"No theme called {a.remove}.")
        write([e for e in entries if e["key"] != key])
        os.remove(os.path.join(HERE, "small", key + ".jpg"))
        return print(f"{a.remove} is off the list.")
    if not (a.photo and a.name and a.by and a.page):
        p.error("a photo, --name, --by and --page are needed")
    themes = addon("themes")
    key = key_of(a.name)
    if key in themes.THEMES or os.path.isfile(os.path.join(ADDON, "builtin_backgrounds", "small", key + ".jpg")):
        sys.exit(f"{a.name} comes with the add-on already.")
    old = next((e for e in entries if e["key"] == key), None)
    version = old["version"] + 1 if old else 1
    im = ImageOps.exif_transpose(Image.open(a.photo)).convert("RGB")
    if im.width < 1920 or im.width < im.height:
        sys.exit("The photo should be a wide one, at least 1920 pixels across.")
    im.thumbnail((WIDE, WIDE), Image.LANCZOS)
    small = im.copy()
    small.thumbnail((SMALL, SMALL), Image.LANCZOS)
    big, little = encoded(im, "WEBP", 900_000, 82), encoded(small, "JPEG", 70_000, 82)
    entry = {"key": key, "name": a.name, "by": a.by, "page": a.page, "version": version,
             "size": len(big), "sha256": hashlib.sha256(big).hexdigest(),
             "small_size": len(little), "small_sha256": hashlib.sha256(little).hexdigest()}
    if a.colors:
        with open(a.colors, encoding="utf-8") as f:
            entry.update({k: v for k, v in json.load(f).items() if k in ("light", "dark")})
    elif not a.photo_only:
        like = a.like or nearest(im, themes)
        entry.update({m: themes.THEMES[like][m] for m in ("light", "dark")})
        print(f"Colors from {themes.THEMES[like]['name']}.")
    out = os.path.join(HERE, f"{key}_{version}.webp")
    with open(out, "wb") as f:
        f.write(big)
    os.makedirs(os.path.join(HERE, "small"), exist_ok=True)
    with open(os.path.join(HERE, "small", key + ".jpg"), "wb") as f:
        f.write(little)
    write([entry] + [e for e in entries if e["key"] != key])
    print(f"{a.name}: {os.path.basename(out)}, {len(big) / 1e6:.1f} MB")
    if a.upload:
        subprocess.run(["gh", "release", "upload", "themes", out, "--repo", "ger1atric/elemental"], check=True)
        os.remove(out)
        print("Uploaded. Commit and push the themes folder to publish it.")


if __name__ == "__main__":
    main()
