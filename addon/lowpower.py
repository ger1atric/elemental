"""
Low-power mode (Settings → Heatmap): for slow computers, no blur and no motion.

Blur (the frosted glass) has to be worked out again every time anything under or
on it changes, which weak graphics chips, and computers where Anki draws its pages
without the graphics chip, struggle with. Everything else looks the same: blur over
a plain background barely shows, over a background photo the photo is just sharper.
"""

from __future__ import annotations

_get_config = None

# The pages' own blur, wherever it's set: no frosted glass, same colors.
CSS = "*,*::before,*::after{-webkit-backdrop-filter:none!important;backdrop-filter:none!important}"


def setup(get_config) -> None:
    global _get_config
    _get_config = get_config


def software() -> bool:
    """Anki is drawing its pages without the graphics chip (Preferences → Video driver:
    Software, common on Remote Desktop, virtual machines and old graphics drivers)."""
    try:
        from aqt import mw
        from aqt.profiles import VideoDriver
        return mw.pm.video_driver() == VideoDriver.Software
    except Exception:
        return False


def chosen(value) -> bool:
    """The setting's effect: True / False as chosen, or None (never set) = on only when
    Anki draws without the graphics chip, where the blur makes scrolling stutter."""
    return software() if value is None else bool(value)


def on(cfg: dict | None = None) -> bool:
    if cfg is None:
        try:
            cfg = _get_config() or {}
        except Exception:
            return False
    return chosen(cfg.get("low_power"))


def motion(cfg: dict) -> str:
    """The Animations setting ("system" / "on" / "off"), "off" in low-power mode."""
    return "off" if on(cfg) else cfg.get("animations", "system")


GLASS_BLUR, GLASS_BLUR_MAX = 12, 30      # Settings → Theme → Glass blur, in px


def glass_blur(cfg: dict | None = None) -> int:
    """How much the glass boxes blur the background photo, in px."""
    try:
        cfg = (_get_config() or {}) if cfg is None else cfg
        return max(0, min(GLASS_BLUR_MAX, int(cfg.get("glass_blur", GLASS_BLUR))))
    except Exception:
        return GLASS_BLUR


def blur_css(px: int | None = None) -> str:
    """The glass boxes' blur as CSS (px, else the setting); nothing at 0."""
    px = glass_blur() if px is None else px
    return f"-webkit-backdrop-filter:blur({px}px);backdrop-filter:blur({px}px);" if px else ""


def style(cfg: dict | None = None) -> str:
    """A <style> that takes the blur away, or "" when low-power mode is off."""
    return f"<style>{CSS}</style>" if on(cfg) else ""


def into(html: str) -> str:
    """A whole page with the blur taken away (in low-power mode)."""
    s = style()
    if not s:
        return html
    i = html.find("</head>")
    return html[:i] + s + html[i:] if i >= 0 else s + html
