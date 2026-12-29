"""Lightweight UI icons drawn with Pillow (zero extra dependencies).

Avoids Unicode symbol glyphs that render as missing-glyph boxes on Linux and
minimal Windows fonts. Returns None cleanly when Pillow or a Tk root is absent
so callers degrade to plain text without crashing page builders.
"""
try:
    from PIL import Image, ImageDraw, ImageTk
except Exception:  # pragma: no cover - optional headless/minimal fallback
    Image = ImageDraw = ImageTk = None

ICON_NAMES = (
    "overview",
    "wallet",
    "chart",
    "layers",
    "settings",
    "refresh",
    "external",
    "grip",
    "up",
    "down",
    "plus",
    "close",
    "edit",
    "star",
)

_CACHE: dict[tuple, object] = {}


def _i(value: float) -> int:
    return int(round(value))


def _draw_icon(name: str, size: int, color: str):
    scale = 4
    s = int(size) * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = max(2, int(s * 0.10))

    if name == "overview":
        pad = s // 6
        gap = s // 10
        cell = (s - 2 * pad - gap) // 2
        for r in range(2):
            for c in range(2):
                x0 = pad + c * (cell + gap)
                y0 = pad + r * (cell + gap)
                d.rounded_rectangle((x0, y0, x0 + cell, y0 + cell), radius=w, outline=color, width=w)
    elif name == "wallet":
        wallet_r = max(1, _i(w * 1.2))
        d.rounded_rectangle(
            (_i(s * 0.12), _i(s * 0.24), _i(s * 0.88), _i(s * 0.80)),
            radius=wallet_r,
            outline=color,
            width=w,
        )
        d.rounded_rectangle(
            (_i(s * 0.56), _i(s * 0.44), _i(s * 0.90), _i(s * 0.62)),
            radius=max(1, w // 2),
            outline=color,
            width=w,
        )
    elif name == "chart":
        d.line((_i(s * 0.14), _i(s * 0.82), _i(s * 0.88), _i(s * 0.82)), fill=color, width=w)
        bars = ((0.22, 0.52), (0.44, 0.30), (0.66, 0.44))
        for bx, top in bars:
            d.rectangle((_i(s * bx), _i(s * top), _i(s * (bx + 0.14)), _i(s * 0.78)), fill=color)
    elif name == "layers":
        d.polygon(
            [
                (_i(s * 0.5), _i(s * 0.18)),
                (_i(s * 0.86), _i(s * 0.38)),
                (_i(s * 0.5), _i(s * 0.58)),
                (_i(s * 0.14), _i(s * 0.38)),
            ],
            outline=color,
            width=w,
        )
        d.line(
            [
                (_i(s * 0.16), _i(s * 0.56)),
                (_i(s * 0.5), _i(s * 0.76)),
                (_i(s * 0.84), _i(s * 0.56)),
            ],
            fill=color,
            width=w,
        )
    elif name == "settings":
        cx = s * 0.5
        cy = s * 0.5
        r_out = s * 0.34
        r_in = s * 0.16
        d.ellipse((_i(cx - r_out), _i(cy - r_out), _i(cx + r_out), _i(cy + r_out)), outline=color, width=w)
        d.ellipse((_i(cx - r_in), _i(cy - r_in), _i(cx + r_in), _i(cy + r_in)), outline=color, width=w)
    elif name == "refresh":
        d.arc((_i(s * 0.18), _i(s * 0.18), _i(s * 0.82), _i(s * 0.82)), start=30, end=315, fill=color, width=w)
        d.polygon(
            [(_i(s * 0.72), _i(s * 0.14)), (_i(s * 0.88), _i(s * 0.34)), (_i(s * 0.64), _i(s * 0.36))],
            fill=color,
        )
    elif name == "external":
        d.line(
            [(_i(s * 0.22), _i(s * 0.26)), (_i(s * 0.22), _i(s * 0.80)), (_i(s * 0.76), _i(s * 0.80))],
            fill=color,
            width=w,
        )
        d.line((_i(s * 0.44), _i(s * 0.56), _i(s * 0.82), _i(s * 0.18)), fill=color, width=w)
        d.line(
            [(_i(s * 0.56), _i(s * 0.18)), (_i(s * 0.82), _i(s * 0.18)), (_i(s * 0.82), _i(s * 0.44))],
            fill=color,
            width=w,
        )
    elif name == "grip":
        r = max(2, int(s * 0.08))
        for cx in (s * 0.36, s * 0.64):
            for cy in (s * 0.24, s * 0.50, s * 0.76):
                d.ellipse((_i(cx - r), _i(cy - r), _i(cx + r), _i(cy + r)), fill=color)
    elif name == "up":
        d.polygon(
            [(_i(s * 0.5), _i(s * 0.26)), (_i(s * 0.22), _i(s * 0.68)), (_i(s * 0.78), _i(s * 0.68))],
            fill=color,
        )
    elif name == "down":
        d.polygon(
            [(_i(s * 0.5), _i(s * 0.74)), (_i(s * 0.22), _i(s * 0.32)), (_i(s * 0.78), _i(s * 0.32))],
            fill=color,
        )
    elif name == "plus":
        d.line((_i(s * 0.5), _i(s * 0.20), _i(s * 0.5), _i(s * 0.80)), fill=color, width=w)
        d.line((_i(s * 0.20), _i(s * 0.5), _i(s * 0.80), _i(s * 0.5)), fill=color, width=w)
    elif name == "close":
        d.line((_i(s * 0.24), _i(s * 0.24), _i(s * 0.76), _i(s * 0.76)), fill=color, width=w)
        d.line((_i(s * 0.76), _i(s * 0.24), _i(s * 0.24), _i(s * 0.76)), fill=color, width=w)
    elif name == "edit":
        edit_w = max(2, _i(w * 1.4))
        d.line(
            (_i(s * 0.22), _i(s * 0.78), _i(s * 0.74), _i(s * 0.26)),
            fill=color,
            width=edit_w,
        )
        d.polygon(
            [(_i(s * 0.16), _i(s * 0.84)), (_i(s * 0.20), _i(s * 0.64)), (_i(s * 0.36), _i(s * 0.80))],
            fill=color,
        )
    elif name == "star":
        d.polygon(
            [
                (_i(s * 0.50), _i(s * 0.14)), (_i(s * 0.61), _i(s * 0.38)), (_i(s * 0.88), _i(s * 0.40)),
                (_i(s * 0.67), _i(s * 0.58)), (_i(s * 0.73), _i(s * 0.84)), (_i(s * 0.50), _i(s * 0.70)),
                (_i(s * 0.27), _i(s * 0.84)), (_i(s * 0.33), _i(s * 0.58)), (_i(s * 0.12), _i(s * 0.40)),
                (_i(s * 0.39), _i(s * 0.38)),
            ],
            outline=color,
            width=w,
        )
    else:
        return None
    return img.resize((size, size), Image.LANCZOS)


def get_icon(name: str, size: int = 14, color: str = "#455a64"):
    """Return a cached PhotoImage for a named icon, or None if unavailable."""
    if Image is None or ImageTk is None:
        return None
    try:
        import tkinter as tk
        root_id = id(getattr(tk, "_default_root", None))
    except Exception:
        root_id = 0
    key = (root_id, name, size, color)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    try:
        pil_img = _draw_icon(name, size, color)
        if pil_img is None:
            return None
        photo = ImageTk.PhotoImage(pil_img)
    except Exception as e:
        try:
            from src.core.paths import log
            log(f"Icon '{name}' ({size}px) failed: {e}")
        except Exception:
            pass
        return None
    _CACHE[key] = photo
    return photo
