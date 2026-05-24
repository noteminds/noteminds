"""Generate static/icon.ico from the brand mark, in pure PIL.

The brand SVG (static/mnemo-mark.svg) is a rounded orange square with a
white "M" formed by two vertical lines, two top arcs, and a centered V.
PIL doesn't read SVG, so we replicate the geometry directly — same
viewBox coordinates (0..64) scaled to the target raster size.

Output: static/icon.ico containing 16/32/48/64/128/256 px frames.
Windows picks the right frame for each context (taskbar, desktop, alt-tab).

Run:
    .venv\\Scripts\\python.exe tools\\make_icon.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "icon.ico"

# Colors lifted verbatim from static/mnemo-mark.svg
BG = (0xC9, 0x64, 0x42, 0xFF)     # #C96442 — brand orange
FG = (0xFD, 0xFC, 0xF6, 0xFF)     # #FDFCF6 — cream stroke

# Multi-resolution frames Windows expects. 256 is the largest the ICO
# format addresses without going to PNG-in-ICO.
SIZES = [16, 32, 48, 64, 128, 256]


def _q_bezier(p0, p1, p2, steps=40):
    """Sample a quadratic Bezier as a list of (x, y) tuples."""
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        out.append((x, y))
    return out


def _scale(points, k):
    return [(x * k, y * k) for (x, y) in points]


def _build_m_path():
    """Return the polyline (in 64x64 viewBox coords) tracing the brand M.

    Mirrors the SVG path:
      M 12 50 L 12 22 Q 12 14 20 14 Q 26 14 30 22 L 32 26 L 34 22
      Q 38 14 44 14 Q 52 14 52 22 L 52 50
    """
    pts: list[tuple[float, float]] = []
    pts.append((12.0, 50.0))
    pts.append((12.0, 22.0))
    pts += _q_bezier((12.0, 22.0), (12.0, 14.0), (20.0, 14.0))
    pts += _q_bezier((20.0, 14.0), (26.0, 14.0), (30.0, 22.0))
    pts.append((32.0, 26.0))
    pts.append((34.0, 22.0))
    pts += _q_bezier((34.0, 22.0), (38.0, 14.0), (44.0, 14.0))
    pts += _q_bezier((44.0, 14.0), (52.0, 14.0), (52.0, 22.0))
    pts.append((52.0, 50.0))
    return pts


def _render(size: int) -> Image.Image:
    """Render one frame at the requested pixel size.

    We render at 4x and downsample for clean anti-aliased edges at small
    sizes (16/32 especially benefit). 256 renders 1:1 since SSAA at 1024
    is wasteful and bumps the build time.
    """
    ssaa = 4 if size <= 64 else 1
    canvas = size * ssaa
    img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Background rounded square. Radius 14 in the 64-unit viewBox.
    scale = canvas / 64.0
    radius = round(14 * scale)
    draw.rounded_rectangle(
        [(0, 0), (canvas - 1, canvas - 1)],
        radius=radius,
        fill=BG,
    )

    # M stroke. SVG stroke-width=7 in 64-unit space → 7 * scale px,
    # with rounded line joins to match stroke-linejoin="round".
    stroke_w = max(2, round(7 * scale))
    path = _scale(_build_m_path(), scale)
    draw.line(path, fill=FG, width=stroke_w, joint="curve")

    # Round the endpoints: PIL's line() draws square caps regardless of
    # the `joint` arg. Stamp a circle at each end for stroke-linecap="round".
    r = stroke_w / 2
    for (x, y) in (path[0], path[-1]):
        draw.ellipse([(x - r, y - r), (x + r, y + r)], fill=FG)

    if ssaa > 1:
        img = img.resize((size, size), Image.Resampling.LANCZOS)
    return img


def main():
    frames = [_render(s) for s in SIZES]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    # Pass `sizes=` so PIL embeds every frame instead of just the base.
    frames[-1].save(
        OUT,
        format="ICO",
        sizes=[(s, s) for s in SIZES],
        append_images=frames[:-1],
    )
    # Also write the 256 PNG for installer banner / future web use.
    png_path = OUT.with_suffix(".png")
    frames[-1].save(png_path)
    kb = OUT.stat().st_size // 1024
    print(f"wrote {OUT} ({kb} KB, frames: {SIZES})")
    print(f"wrote {png_path} (256x256 PNG)")


if __name__ == "__main__":
    main()
