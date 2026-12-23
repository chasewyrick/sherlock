#!/usr/bin/env python3
"""Generate Sherlock app icons (Windows .ico/.png and the iOS AppIcon).

Brand mark: a gold magnifying glass over deep navy, with a mint "found" dot in
the lens. Everything is drawn procedurally with Pillow so the repo needs no
binary design sources.

Usage:
    python desktop/scripts/make_icons.py [--repo-root PATH]

Outputs:
    desktop/assets/sherlock.ico             Windows icon (16..256 px)
    desktop/assets/sherlock.png             512 px rounded PNG (window icon)
    desktop/assets/sherlock_256.png         256 px rounded PNG
    ios/.../AppIcon.appiconset/Icon-1024.png  opaque 1024 px iOS app icon
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
except ImportError:  # pragma: no cover
    sys.exit("Pillow is required: pip install pillow")


def _vertical_gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    grad = Image.linear_gradient("L").resize((size, size))
    r = Image.new("L", (size, size))
    g = Image.new("L", (size, size))
    b = Image.new("L", (size, size))
    for chan, a, c in ((r, top[0], bottom[0]), (g, top[1], bottom[1]), (b, top[2], bottom[2])):
        lut = [int(a + (c - a) * i / 255.0) for i in range(256)]
        chan.frombytes(grad.point(lut).tobytes())
    return Image.merge("RGB", (r, g, b)).convert("RGBA")


def _radial_gradient(size: int, inner: tuple[int, int, int], outer: tuple[int, int, int]) -> Image.Image:
    """Radial gradient as seen from the centre of a square image."""
    small = 768
    img = Image.new("RGB", (small, small))
    px = img.load()
    for y in range(small):
        dy = (y + 0.5 - small / 2.0) / (small / 2.0)
        for x in range(small):
            dx = (x + 0.5 - small / 2.0) / (small / 2.0)
            d = min(1.0, math.sqrt(dx * dx + dy * dy))
            d = d ** 1.15
            px[x, y] = tuple(int(inner[i] + (outer[i] - inner[i]) * d) for i in range(3))
    return img.resize((size, size), Image.LANCZOS).convert("RGBA")


def _gold_gradient(size: int) -> Image.Image:
    return _vertical_gradient(size, (255, 216, 122), (240, 158, 28))


def _composite_color_mask(size: int, color_img: Image.Image, mask: Image.Image) -> Image.Image:
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    layer.paste(color_img, (0, 0), mask)
    return layer


def render_master(px: int = 1024, rounded: bool = True) -> Image.Image:
    """Render the Sherlock mark at ``px`` pixels (supersampled 2x)."""
    ss = 2
    S = px * ss
    k = S / 1024.0  # design coordinates are for a 1024 canvas

    def c(v: float) -> int:
        return int(round(v * k))

    # ---- background -------------------------------------------------------
    bg = _vertical_gradient(S, (27, 42, 68), (9, 13, 21))
    # soft warm halo behind the lens
    halo = Image.new("L", (S, S), 0)
    ImageDraw.Draw(halo).ellipse(
        [c(422 - 360), c(422 - 360), c(422 + 360), c(422 + 360)], fill=90
    )
    halo = halo.filter(ImageFilter.GaussianBlur(c(90)))
    warm = Image.new("RGBA", (S, S), (245, 180, 70, 255))
    bg = Image.alpha_composite(bg, Image.composite(warm, Image.new("RGBA", (S, S), (0, 0, 0, 0)), halo))
    # subtle cool glow bottom-right for depth
    halo2 = Image.new("L", (S, S), 0)
    ImageDraw.Draw(halo2).ellipse([c(640), c(640), c(1180), c(1180)], fill=70)
    halo2 = halo2.filter(ImageFilter.GaussianBlur(c(110)))
    cool = Image.new("RGBA", (S, S), (56, 189, 248, 255))
    bg = Image.alpha_composite(bg, Image.composite(cool, Image.new("RGBA", (S, S), (0, 0, 0, 0)), halo2))

    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gold = _gold_gradient(S)

    # ---- lens glass -------------------------------------------------------
    cx, cy, outer_r, ring_w = 422.0, 418.0, 216.0, 72.0
    inner_r = outer_r - ring_w

    # shadow under the whole magnifier
    shadow_mask = Image.new("L", (S, S), 0)
    sd = ImageDraw.Draw(shadow_mask)
    sd.ellipse([c(cx - outer_r), c(cy - outer_r + 20), c(cx + outer_r), c(cy + outer_r + 20)], fill=150)
    hx1, hy1, hx2, hy2 = 588.0, 584.0, 772.0, 768.0
    sd.line([c(hx1), c(hy1 + 16), c(hx2), c(hy2 + 16)], fill=150, width=c(92))
    sd.ellipse([c(hx1 - 46), c(hy1 - 30), c(hx1 + 46), c(hy1 + 62)], fill=150)
    sd.ellipse([c(hx2 - 46), c(hy2 - 30), c(hx2 + 46), c(hy2 + 62)], fill=150)
    shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(c(22)))
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 255))
    layer = Image.alpha_composite(layer, Image.composite(shadow, Image.new("RGBA", (S, S), (0, 0, 0, 0)), shadow_mask.point(lambda v: int(v * 0.55))))

    # glass fill (radial, slightly inset)
    glass = _radial_gradient(S, (32, 92, 124), (8, 24, 40))
    glass_mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(glass_mask).ellipse(
        [c(cx - inner_r - 4), c(cy - inner_r - 4), c(cx + inner_r + 4), c(cy + inner_r + 4)], fill=255
    )
    layer = Image.alpha_composite(layer, _composite_color_mask(S, glass, glass_mask))

    # mint glow + found dot in the lens
    glow = Image.new("L", (S, S), 0)
    ImageDraw.Draw(glow).ellipse([c(cx - 120), c(cy - 120), c(cx + 120), c(cy + 120)], fill=190)
    glow = glow.filter(ImageFilter.GaussianBlur(c(46)))
    mint = Image.new("RGBA", (S, S), (52, 211, 153, 255))
    layer = Image.alpha_composite(layer, Image.composite(mint, Image.new("RGBA", (S, S), (0, 0, 0, 0)), glow.point(lambda v: int(v * 0.45))))

    dot_r = 54.0
    dot_grad = _vertical_gradient(S, (110, 245, 196), (24, 186, 128))
    dot_mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(dot_mask).ellipse([c(cx - dot_r), c(cy - dot_r), c(cx + dot_r), c(cy + dot_r)], fill=255)
    layer = Image.alpha_composite(layer, _composite_color_mask(S, dot_grad, dot_mask))
    # glossy highlight on dot
    hl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(hl).ellipse([c(cx - 28), c(cy - 36), c(cx + 8), c(cy - 4)], fill=(255, 255, 255, 110))
    layer = Image.alpha_composite(layer, hl.filter(ImageFilter.GaussianBlur(c(6))))

    # lens reflection streak (upper-left arc)
    refl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    rd = ImageDraw.Draw(refl)
    rr = inner_r - 26
    rd.arc([c(cx - rr), c(cy - rr), c(cx + rr), c(cy + rr)], start=196, end=252, fill=(255, 255, 255, 120), width=c(16))
    layer = Image.alpha_composite(layer, refl.filter(ImageFilter.GaussianBlur(c(2))))

    # ---- gold ring --------------------------------------------------------
    ring_mask = Image.new("L", (S, S), 0)
    rmd = ImageDraw.Draw(ring_mask)
    rmd.ellipse([c(cx - outer_r), c(cy - outer_r), c(cx + outer_r), c(cy + outer_r)], fill=255)
    rmd.ellipse([c(cx - inner_r), c(cy - inner_r), c(cx + inner_r), c(cy + inner_r)], fill=0)
    layer = Image.alpha_composite(layer, _composite_color_mask(S, gold, ring_mask))
    # crisp outer edge shading
    edge = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(edge).ellipse(
        [c(cx - outer_r), c(cy - outer_r), c(cx + outer_r), c(cy + outer_r)],
        outline=(255, 236, 180, 150), width=c(5),
    )
    layer = Image.alpha_composite(layer, edge)

    # ---- handle -----------------------------------------------------------
    handle_mask = Image.new("L", (S, S), 0)
    hd = ImageDraw.Draw(handle_mask)
    cap = 48.0
    hd.line([c(hx1), c(hy1), c(hx2), c(hy2)], fill=255, width=c(cap * 2))
    for hx, hy in ((hx1, hy1), (hx2, hy2)):
        hd.ellipse([c(hx - cap), c(hy - cap), c(hx + cap), c(hy + cap)], fill=255)
    layer = Image.alpha_composite(layer, _composite_color_mask(S, gold, handle_mask))
    # highlight along the top-left edge of the handle
    shine = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shine).line(
        [c(hx1 - 14), c(hy1 - 14), c(hx2 - 14), c(hy2 - 14)], fill=(255, 244, 200, 150), width=c(12)
    )
    shine = shine.filter(ImageFilter.GaussianBlur(c(4)))
    shine_mask = ImageChops.multiply(handle_mask, shine.split()[3])
    layer = Image.alpha_composite(layer, _composite_color_mask(S, shine, shine_mask))

    # ---- clip / round -----------------------------------------------------
    if rounded:
        mask = Image.new("L", (S, S), 0)
        ImageDraw.Draw(mask).rounded_rectangle([c(4), c(4), c(1020), c(1020)], radius=c(228), fill=255)
    else:
        mask = Image.new("L", (S, S), 255)
    result = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    result.paste(Image.alpha_composite(bg, layer), (0, 0), mask)
    return result.resize((px, px), Image.LANCZOS)


def _save_indicator(out_dir: Path, name: str, size: tuple[int, int], painter) -> None:
    """Draw a tiny UI glyph (chevron / check / sort arrow) with 4x supersampling."""
    scale = 4
    big = (size[0] * scale, size[1] * scale)
    img = Image.new("RGBA", big, (0, 0, 0, 0))
    painter(ImageDraw.Draw(img), scale)
    img.resize(size, Image.LANCZOS).save(out_dir / name)


def _stroke_points(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], color, width: float, scale: int) -> None:
    """Polyline with round caps and round joins (Pillow's line has no round caps)."""
    pts = [(x * scale, y * scale) for x, y in points]
    w = max(1, int(round(width * scale)))
    draw.line(pts, fill=color, width=w, joint="curve")
    r = w / 2.0
    for x, y in (pts[0], pts[-1]):
        draw.ellipse([x - r, y - r, x + r, y + r], fill=color)


def make_ui_indicators(out_dir: Path) -> None:
    """Small PNGs referenced from the Qt stylesheet (arrows, checkmarks, sort triangles)."""
    muted = (138, 150, 172, 255)      # #8A96AC
    accent = (245, 185, 66, 255)      # #F5B942
    on_gold = (26, 19, 5, 255)        # #1A1305

    _save_indicator(out_dir, "chevron_down.png", (12, 8), lambda d, s: _stroke_points(d, [(2.2, 2.2), (6, 6), (9.8, 2.2)], muted, 1.7, s))
    _save_indicator(out_dir, "chevron_up.png", (12, 8), lambda d, s: _stroke_points(d, [(2.2, 5.8), (6, 2), (9.8, 5.8)], muted, 1.7, s))
    _save_indicator(out_dir, "check.png", (14, 14), lambda d, s: _stroke_points(d, [(3.2, 7.4), (5.9, 10.1), (10.9, 4.3)], on_gold, 2.2, s))

    def sort_up(d, s):
        d.polygon([(0.6 * s, 5.2 * s), (5.0 * s, 0.6 * s), (9.4 * s, 5.2 * s)], fill=accent)

    def sort_down(d, s):
        d.polygon([(0.6 * s, 0.8 * s), (5.0 * s, 5.4 * s), (9.4 * s, 0.8 * s)], fill=accent)

    _save_indicator(out_dir, "sort_up.png", (10, 6), sort_up)
    _save_indicator(out_dir, "sort_down.png", (10, 6), sort_down)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--size", type=int, default=0, help="also write a single PNG of this size (debug)")
    args = ap.parse_args()

    root = Path(args.repo_root).resolve()
    desktop_assets = root / "desktop" / "assets"
    desktop_assets.mkdir(parents=True, exist_ok=True)
    make_ui_indicators(desktop_assets)

    rounded = render_master(1024, rounded=True)
    opaque = render_master(1024, rounded=False)

    rounded.save(desktop_assets / "sherlock_1024.png")
    rounded.resize((512, 512), Image.LANCZOS).save(desktop_assets / "sherlock.png")
    rounded.resize((256, 256), Image.LANCZOS).save(desktop_assets / "sherlock_256.png")
    rounded.save(
        desktop_assets / "sherlock.ico",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)],
    )

    # iOS app icon: opaque (no alpha), full-bleed square — iOS applies its own mask.
    ios_dir = root / "ios"
    icon_dir = None
    if ios_dir.exists():
        icon_dir = ios_dir / "Sherlock" / "Assets.xcassets" / "AppIcon.appiconset"
        icon_dir.mkdir(parents=True, exist_ok=True)
        opaque.convert("RGB").save(icon_dir / "Icon-1024.png")

        # in-app brand mark (rounded, transparent corners) shown in the header / cards
        mark_dir = ios_dir / "Sherlock" / "Assets.xcassets" / "BrandMark.imageset"
        mark_dir.mkdir(parents=True, exist_ok=True)
        rounded.resize((512, 512), Image.LANCZOS).save(mark_dir / "brand-mark.png")
        (mark_dir / "Contents.json").write_text(
            '{\n  "images" : [\n    {\n      "filename" : "brand-mark.png",\n      "idiom" : "universal"\n    }\n  ],\n  "info" : {\n    "author" : "xcode",\n    "version" : 1\n  }\n}\n',
            encoding="utf-8",
        )

    if args.size:
        out = Path(__file__).resolve().parent / f"preview_{args.size}.png"
        opaque.resize((args.size, args.size), Image.LANCZOS).save(out)
        print("preview:", out)

    print("desktop icon:", desktop_assets / "sherlock.ico")
    if icon_dir is not None:
        print("ios icon:    ", icon_dir / "Icon-1024.png")
        print("ios mark:    ", ios_dir / "Sherlock" / "Assets.xcassets" / "BrandMark.imageset" / "brand-mark.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
