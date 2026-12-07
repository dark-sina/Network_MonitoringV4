"""Generate the Network Monitor application icon.

Draws the radar motif at high resolution (4x supersampled) and exports:
  * app_icon_source.png  -- 1024x1024 master artwork
  * app_icon.ico         -- 16/24/32/48/64/128/256 (small sizes use a
                            simplified layout so they stay readable)
  * app_icon.png         -- 64x64 convenience copy (e.g. docs, tray)

Run from the project root:  python scripts/make_icon.py
"""

from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFilter

OUT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Palette ------------------------------------------------------------------
BG_TOP = (63, 169, 245)      # bright blue
BG_BOTTOM = (23, 104, 200)   # deeper blue
PANEL_TOP = (18, 32, 58)     # dark navy panel
PANEL_BOTTOM = (9, 16, 30)
RING_TEAL = (22, 199, 184)
RING_BLUE = (59, 111, 214)
SWEEP = (0, 229, 255)
NODE_CYAN = (41, 224, 255)
NODE_MAGENTA = (255, 79, 216)
NODE_GREEN = (82, 224, 124)
NODE_DIM = (170, 235, 230)

SS = 4  # supersample factor


def _lerp(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _gradient_rect(size: int, top: tuple, bottom: tuple) -> Image.Image:
    img = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(img)
    for y in range(size):
        d.line([(0, y), (size, y)], fill=_lerp(top, bottom, y / (size - 1)))
    return img


def _rounded_mask(size: int, radius: int) -> Image.Image:
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=radius, fill=255
    )
    return m


def _polar(cx: float, cy: float, r: float, deg: float) -> tuple:
    import math

    rad = math.radians(deg)
    return cx + r * math.cos(rad), cy + r * math.sin(rad)


def render(size: int, simple: bool = False) -> Image.Image:
    """Render the icon at ``size`` px (internally supersampled)."""
    S = size * SS
    corner = int(S * 0.225)

    img = _gradient_rect(S, BG_TOP, BG_BOTTOM).convert("RGBA")
    img.putalpha(_rounded_mask(S, corner))

    # Inner dark panel ------------------------------------------------
    inset = int(S * 0.09)
    panel = _gradient_rect(S, PANEL_TOP, PANEL_BOTTOM).convert("RGBA")
    panel.putalpha(_rounded_mask(S, int(S * 0.16)))
    pm = Image.new("L", (S, S), 0)
    ImageDraw.Draw(pm).rounded_rectangle(
        (inset, inset, S - inset, S - inset), radius=int(S * 0.16), fill=255
    )
    img.paste(panel, (0, 0), pm)

    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    cx, cy = S * 0.49, S * 0.53
    max_r = S * 0.29
    lw = max(SS, int(S * 0.012))

    ring_radii = (max_r * 0.42, max_r * 0.72, max_r) if not simple else (max_r * 0.72, max_r)
    ring_colors = (RING_BLUE, RING_TEAL, RING_BLUE) if not simple else (RING_TEAL, RING_BLUE)
    for r, col in zip(ring_radii, ring_colors):
        d.ellipse(
            (cx - r, cy - r, cx + r, cy + r),
            outline=col + (235,),
            width=lw,
        )

    # Radar sweep wedge (top-right sector) ----------------------------
    d.pieslice(
        (cx - max_r, cy - max_r, cx + max_r, cy + max_r),
        start=-85,
        end=-8,
        fill=SWEEP + (64,),
    )
    edge = _polar(cx, cy, max_r, -85)
    d.line([(cx, cy), edge], fill=SWEEP + (255,), width=lw)

    # Nodes with glow --------------------------------------------------
    def node(r: float, deg: float, col: tuple, dot: float) -> None:
        x, y = _polar(cx, cy, r, deg)
        glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse(
            (x - dot * 3, y - dot * 3, x + dot * 3, y + dot * 3),
            fill=col + (140,),
        )
        glow = glow.filter(ImageFilter.GaussianBlur(dot * 1.5))
        layer.alpha_composite(glow)
        d.ellipse((x - dot, y - dot, x + dot, y + dot), fill=col + (255,))

    dot = max(SS * 2, int(S * 0.02))
    if simple:
        node(max_r * 0.72, -42, NODE_CYAN, dot)
        node(max_r, 196, NODE_MAGENTA, dot)
    else:
        node(max_r * 0.72, -42, NODE_CYAN, dot)
        node(max_r, 196, NODE_MAGENTA, dot)
        node(max_r * 0.42, 115, NODE_GREEN, int(dot * 0.8))
        node(max_r * 0.72, 258, NODE_DIM, int(dot * 0.45))

    d.ellipse((cx - dot, cy - dot, cx + dot, cy + dot), fill=NODE_DIM + (255,))

    img.alpha_composite(layer)

    if simple:
        # Thicker outlines so 16/24/32 px stay legible after downscale.
        img = img.resize((size * 2, size * 2), Image.LANCZOS).resize(
            (size, size), Image.LANCZOS
        )
    else:
        img = img.resize((size, size), Image.LANCZOS)
    return img


def main() -> None:
    # Master artwork ---------------------------------------------------
    source = render(1024)
    source.save(os.path.join(OUT_DIR, "app_icon_source.png"))

    # ICO entries ------------------------------------------------------
    ico_frames = {256: source.resize((256, 256), Image.LANCZOS)}
    for s in (128, 64, 48):
        ico_frames[s] = source.resize((s, s), Image.LANCZOS)
    for s in (32, 24, 16):
        ico_frames[s] = render(s, simple=True)

    ico_frames[256].save(
        os.path.join(OUT_DIR, "app_icon.ico"),
        format="ICO",
        append_images=[ico_frames[s] for s in (128, 64, 48, 32, 24, 16)],
    )

    # Convenience PNG --------------------------------------------------
    ico_frames[64].save(os.path.join(OUT_DIR, "app_icon.png"))

    print("Wrote app_icon_source.png (1024), app_icon.ico (7 sizes), app_icon.png (64)")


if __name__ == "__main__":
    main()
