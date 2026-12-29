"""Lightweight UI icons drawn with Pillow (zero extra dependencies).

Avoids Unicode symbol glyphs that render as missing-glyph boxes on Linux and
minimal Windows fonts. Returns None cleanly when Pillow or a Tk root is absent
so callers degrade to plain text without failing.
"""
try:
    from PIL import Image, ImageDraw, ImageTk
except Exception:  # pragma: no cover - optional headless/minimal fallback
    Image = ImageDraw = ImageTk = None

_CACHE: dict[tuple, object] = {}


def _draw_icon(name: str, size: int, color: str):
    scale = 4
    s = size * scale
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
        d.rounded_rectangle((s * 0.12, s * 0.24, s * 0.88, s * 0.80), radius=w * 1.2, outline=color, width=w)
        d.rounded_rectangle((s * 0.56, s * 0.44, s * 0.90, s * 0.62), radius=w // 2, outline=color, width=w)
    elif name == "chart":
        d.line((s * 0.14, s * 0.82, s * 0.88, s * 0.82), fill=color, width=w)
        bars = ((0.22, 0.52), (0.44, 0.30), (0.66, 0.44))
        for bx, top in bars:
            d.rectangle((s * bx, s * top, s * (bx + 0.14), s * 0.78), fill=color)
    elif name == "layers":
        d.polygon([(s * 0.5, s * 0.18), (s * 0.86, s * 0.38), (s * 0.5, s * 0.58), (s * 0.14, s * 0.38)], outline=color, width=w)
        d.line((s * 0.16, s * 0.56, s * 0.5, s * 0.76, s * 0.84, s * 0.56), fill=color, width=w)
    elif name == "settings":
        cx = cy = s * 0.5
        r_out = s * 0.34
        r_in = s * 0.16
        d.ellipse((cx - r_out, cy - r_out, cx + r_out, cy + r_out), outline=color, width=w)
        d.ellipse((cx - r_in, cy - r_in, cx + r_in, cy + r_in), outline=color, width=w)
    elif name == "refresh":
        d.arc((s * 0.18, s * 0.18, s * 0.82, s * 0.82), start=30, end=315, fill=color, width=w)
        d.polygon([(s * 0.72, s * 0.14), (s * 0.88, s * 0.34), (s * 0.64, s * 0.36)], fill=color)
    elif name == "external":
        d.line((s * 0.22, s * 0.26, s * 0.22, s * 0.80, s * 0.76, s * 0.80), fill=color, width=w)
        d.line((s * 0.44, s * 0.56, s * 0.82, s * 0.18), fill=color, width=w)
        d.line((s * 0.56, s * 0.18, s * 0.82, s * 0.18, s * 0.82, s * 0.44), fill=color, width=w)
    elif name == "grip":
        r = max(2, int(s * 0.08))
        for cx in (s * 0.36, s * 0.64):
            for cy in (s * 0.24, s * 0.50, s * 0.76):
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
    elif name == "up":
        d.polygon([(s * 0.5, s * 0.26), (s * 0.22, s * 0.68), (s * 0.78, s * 0.68)], fill=color)
    elif name == "down":
        d.polygon([(s * 0.5, s * 0.74), (s * 0.22, s * 0.32), (s * 0.78, s * 0.32)], fill=color)
    elif name == "plus":
        d.line((s * 0.5, s * 0.20, s * 0.5, s * 0.80), fill=color, width=w)
        d.line((s * 0.20, s * 0.5, s * 0.80, s * 0.5), fill=color, width=w)
    elif name == "close":
        d.line((s * 0.24, s * 0.24, s * 0.76, s * 0.76), fill=color, width=w)
        d.line((s * 0.76, s * 0.24, s * 0.24, s * 0.76), fill=color, width=w)
    elif name == "edit":
        d.line((s * 0.22, s * 0.78, s * 0.74, s * 0.26), fill=color, width=w * 1.4)
        d.polygon([(s * 0.16, s * 0.84), (s * 0.20, s * 0.64), (s * 0.36, s * 0.80)], fill=color)
    elif name == "star":
        d.polygon([
            (s * 0.50, s * 0.14), (s * 0.61, s * 0.38), (s * 0.88, s * 0.40),
            (s * 0.67, s * 0.58), (s * 0.73, s * 0.84), (s * 0.50, s * 0.70),
            (s * 0.27, s * 0.84), (s * 0.33, s * 0.58), (s * 0.12, s * 0.40),
            (s * 0.39, s * 0.38),
        ], outline=color, width=w)
    else:
        return None
    return img.resize((size, size), Image.LANCZOS)


def get_icon(name: str, size: int = 14, color: str = "#455a64"):
    """Return a cached PhotoImage for a named icon, or None if unavailable."""
    if Image is None or ImageTk is None:
        return None
    key = (name, size, color)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    pil_img = _draw_icon(name, size, color)
    if pil_img is None:
        return None
    try:
        photo = ImageTk.PhotoImage(pil_img)
    except Exception:
        return None
    _CACHE[key] = photo
    return photo
