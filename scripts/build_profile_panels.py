"""Build optimized profile panel WebP assets for LumenGG.

Outputs to LumenGG/static/common/panels/:
- blueprint.webp (procedurally rendered high-res technical drafting banner)
- prism.webp, blossom.webp, arena.webp, storm.webp, circuit.webp,
  duel.webp, stadium.webp, stage.webp, champion.webp
- new_lcdcs_1_bg.webp (stone & hologram double-gate backdrop)
- new_lcdcs_1_mark.webp (exact uploaded LCDCS tournament logo + #01 edition emblem)

Usage:
    .venv\\Scripts\\python.exe scripts\\build_profile_panels.py
    .venv\\Scripts\\python.exe scripts\\build_profile_panels.py --preview <output_dir>
"""

from __future__ import annotations

import argparse
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "LumenGG" / "static" / "common" / "panels"
LOGO_MASK = ROOT / "scripts" / "assets" / "lcdcs_logo_mask.png"

BRAIN_DIR = Path.home() / ".gemini/antigravity/brain/fdf2a258-89fd-4f76-9b8a-e8294e73b546"

# Output banner canvas: 1440 x 360 (4:1). Combined with CSS `right center / cover no-repeat`,
# the focal hero art pinned to the right stays visible in wide headers (6.7:1),
# swatches (2.5:1 - 3.6:1), portraits (3:1), and compact unlock toasts (1.75:1).
PANEL_W = 1440
PANEL_H = 360

SOURCES = {
    "prism": {
        "file": BRAIN_DIR / "prism_banner_1798028975275.jpg",
        "crop_y": (0.14, 0.86),
        "bg": "#11081c",
        "accent": "#f3b7ff",
        "blend_width": 0.24,
        "darken_left": 0.28,
        "right_scale_w": 0.68,
    },
    "blossom": {
        "file": BRAIN_DIR / "lumencondensor_banner_blossom_1798028973402.jpg",
        "crop_y": (0.10, 0.90),
        "bg": "#210c1b",
        "accent": "#ffc2d9",
        "blend_width": 0.22,
        "darken_left": 0.22,
        "right_scale_w": 0.66,
    },
    "arena": {
        "file": BRAIN_DIR / "arena_profile_banner_1798028966554.jpg",
        "crop_y": (0.14, 0.90),
        "bg": "#120909",
        "accent": "#ff9a62",
        "blend_width": 0.24,
        "darken_left": 0.25,
        "right_scale_w": 0.68,
    },
    "storm": {
        "file": BRAIN_DIR / "storm_banner_1798028968552.jpg",
        "crop_y": (0.12, 0.88),
        "bg": "#080b19",
        "accent": "#a9c4ff",
        "blend_width": 0.22,
        "darken_left": 0.22,
        "right_scale_w": 0.68,
    },
    "circuit": {
        "file": BRAIN_DIR / "circuit_banner_1798028973574.jpg",
        "crop_y": (0.12, 0.88),
        "bg": "#041413",
        "accent": "#7df0d2",
        "blend_width": 0.22,
        "darken_left": 0.20,
        "right_scale_w": 0.66,
    },
    "duel": {
        "file": BRAIN_DIR / "lumencondensor_duel_banner_1798028980605.jpg",
        "crop_y": (0.12, 0.90),
        "bg": "#0c0c12",
        "accent": "#ffd2c2",
        "blend_width": 0.24,
        "darken_left": 0.26,
        "right_scale_w": 0.68,
    },
    "stadium": {
        "file": BRAIN_DIR / "lumencondensor_stadium_banner_1798028982634.jpg",
        "crop_y": (0.12, 0.88),
        "bg": "#061926",
        "accent": "#bff0ff",
        "blend_width": 0.24,
        "darken_left": 0.22,
        "right_scale_w": 0.68,
    },
    "stage": {
        "file": BRAIN_DIR / "lumen_stage_banner_1798028983029.jpg",
        "crop_y": (0.06, 0.94),
        "bg": "#21070f",
        "accent": "#ffcfa0",
        "blend_width": 0.22,
        "darken_left": 0.22,
        "right_scale_w": 0.66,
    },
    "champion": {
        "file": BRAIN_DIR / "champion_banner_bg_1798028990584.jpg",
        "crop_y": (0.10, 0.90),
        "bg": "#120c04",
        "accent": "#fff0b8",
        "blend_width": 0.22,
        "darken_left": 0.18,
        "right_scale_w": 0.62,
    },
    "new_lcdcs_1_bg": {
        "file": BRAIN_DIR / "gate_opener_banner_1798028984234.jpg",
        "crop_y": (0.02, 0.94),
        "bg": "#0b1012",
        "accent": "#ffe3a3",
        "blend_width": 0.26,
        "darken_left": 0.55,
        "right_scale_w": 0.56,
        "shift_art_left_px": 255,
        "right_scrim": 0.48,
    },
}


def hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont:
    fonts_dir = Path(r"C:\Windows\Fonts")
    for name in candidates:
        path = fonts_dir / name
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def compose_banner(cfg: dict) -> Image.Image:
    """Place a 16:9 artwork into a 4:1 banner with seamless dark-left extension."""
    src = Image.open(cfg["file"]).convert("RGB")
    sw, sh = src.size
    y0 = int(round(sh * cfg["crop_y"][0]))
    y1 = int(round(sh * cfg["crop_y"][1]))
    cropped = src.crop((0, y0, sw, y1))

    # Scale to canvas height so vertical details fit cleanly.
    cw, ch = cropped.size
    scale_h = PANEL_H / ch
    new_w = int(round(cw * scale_h))
    art = cropped.resize((new_w, PANEL_H), Image.Resampling.LANCZOS)

    # Sample calm dark-left edge color to extend left seamlessly.
    arr_art = np.array(art, dtype=np.float32)
    edge_strip = arr_art[:, : max(8, new_w // 25), :]
    left_color = np.median(edge_strip, axis=(0, 1))
    base_rgb = np.array(hex_rgb(cfg["bg"]), dtype=np.float32)
    left_fill = left_color * 0.65 + base_rgb * 0.35

    canvas = np.zeros((PANEL_H, PANEL_W, 3), dtype=np.float32)
    xs = np.linspace(0.0, 1.0, PANEL_W, dtype=np.float32)[None, :]
    ys = np.linspace(0.0, 1.0, PANEL_H, dtype=np.float32)[:, None]

    # Subtle ambient horizontal gradient across the left side.
    grad_t = smoothstep(0.0, 0.72, xs)[..., None]
    canvas[:] = base_rgb * 0.85 * (1.0 - grad_t) + left_fill * grad_t

    shift_left = int(cfg.get("shift_art_left_px", 0))
    paste_x = PANEL_W - new_w - shift_left

    # Place art on canvas with smooth left-edge feathering (and optional right feather if shifted).
    if paste_x < 0:
        crop_l = -paste_x
        art_slice = arr_art[:, crop_l:, :]
        x_start = 0
    else:
        art_slice = arr_art
        x_start = paste_x
    x_end = min(PANEL_W, x_start + art_slice.shape[1])
    art_w = x_end - x_start
    art_slice = art_slice[:, :art_w, :]

    mask_x = np.linspace(0.0, 1.0, art_w, dtype=np.float32)
    alpha = smoothstep(0.0, cfg["blend_width"], mask_x)
    if shift_left > 0:
        # Fill area to the right of shifted art with dark mirrored atmosphere.
        right_edge = np.median(arr_art[:, -14:, :], axis=(0, 1))
        right_bg = right_edge * 0.45 + base_rgb * 0.55
        if x_end < PANEL_W:
            canvas[:, x_end:, :] = right_bg
        # Softly feather right edge of art into dark right logo zone.
        alpha = alpha * (1.0 - smoothstep(0.76, 1.0, mask_x))

    alpha = alpha[None, :, None]
    canvas[:, x_start:x_end, :] = canvas[:, x_start:x_end, :] * (1.0 - alpha) + art_slice * alpha

    # Subtle left readability vignette.
    left_dark = (1.0 - smoothstep(0.0, 0.52, xs)) * cfg["darken_left"]
    canvas *= (1.0 - left_dark[..., None])

    # Optional right scrim (used on new_lcdcs_1_bg so the gold-ivory logo pops cleanly).
    right_scrim = float(cfg.get("right_scrim", 0.0))
    if right_scrim > 0:
        scrim = smoothstep(0.58, 0.90, xs) * right_scrim
        canvas = canvas * (1.0 - scrim[..., None]) + np.array([8.0, 14.0, 20.0]) * scrim[..., None]
        # Subtle cyan-gold ambient glow behind the logo position on the right.
        gx = (xs - 0.80) / 0.16
        gy = (ys - 0.50) / 0.46
        glow = np.exp(-(gx * gx + gy * gy)) * 0.20
        canvas += np.array([62.0, 185.0, 205.0]) * glow[..., None]

    # Very light top/bottom vignette for sleek framing.
    vy = np.abs(ys - 0.5) * 2.0
    vignette = 1.0 - smoothstep(0.74, 1.08, vy) * 0.26
    canvas *= vignette[..., None]

    return Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), mode="RGB")


def render_blueprint() -> Image.Image:
    """Render an ultra-crisp 2x supersampled arcane blueprint banner."""
    S = 2
    W, H = PANEL_W * S, PANEL_H * S

    # Base deep royal navy gradient with soft cyan illumination on the right.
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn = xx / W
    yn = yy / H

    c0 = np.array([7.0, 19.0, 44.0])
    c1 = np.array([17.0, 52.0, 108.0])
    c2 = np.array([28.0, 88.0, 158.0])
    t = smoothstep(0.0, 1.0, xn)
    arr = c0 * (1.0 - t[..., None]) + c1 * t[..., None]

    gx = (xn - 0.78) / 0.28
    gy = (yn - 0.50) / 0.62
    glow = np.exp(-(gx * gx + gy * gy))
    arr = arr * (1.0 - glow[..., None] * 0.45) + c2 * (glow[..., None] * 0.72)

    gx2 = (xn - 0.56) / 0.22
    gy2 = (yn - 0.52) / 0.48
    glow2 = np.exp(-(gx2 * gx2 + gy2 * gy2)) * 0.24
    arr += np.array([110.0, 185.0, 255.0]) * glow2[..., None]

    # Subtle paper noise texture.
    rng = np.random.default_rng(20261223)
    noise = rng.normal(0.0, 2.2, (H, W, 1)).astype(np.float32)
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB").convert("RGBA")

    # Drafting grid fading from right to left.
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    minor = 28 * S
    major = minor * 4
    for x in range(0, W, minor):
        fade = max(0.0, min(1.0, (x / W - 0.10) / 0.65))
        if fade <= 0:
            continue
        is_major = (x % major) == 0
        alpha = int((46 if is_major else 19) * fade)
        gd.line([(x, 0), (x, H)], fill=(150, 206, 255, alpha), width=S if is_major else 1)
    for y in range(0, H, minor):
        is_major = (y % major) == 0
        alpha = 34 if is_major else 14
        gd.line([(int(W * 0.12), y), (W, y)], fill=(150, 206, 255, alpha), width=S if is_major else 1)
    # Smooth horizontal fade mask on grid.
    grid_np = np.array(grid)
    gmask = smoothstep(0.12, 0.62, np.linspace(0.0, 1.0, W, dtype=np.float32))
    grid_np[:, :, 3] = (grid_np[:, :, 3].astype(np.float32) * gmask[None, :]).astype(np.uint8)
    img = Image.alpha_composite(img, Image.fromarray(grid_np, "RGBA"))

    # Schematic artwork layer + glow layer.
    line_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(line_layer)

    cx, cy = int(W * 0.77), int(H * 0.50)

    # Concentric compass rings & dashed technical arcs.
    for radius, alpha, width in [(140 * S, 92, 2), (112 * S, 64, 2), (200 * S, 55, 2), (275 * S, 42, 1)]:
        bbox = [cx - radius, cy - radius, cx + radius, cy + radius]
        d.ellipse(bbox, outline=(165, 218, 255, alpha), width=width * S // 2 or 1)

    # Segmented protractor tick marks around r=140*S.
    for deg in range(0, 360, 5):
        rad = math.radians(deg)
        r_in = (132 if deg % 15 == 0 else 136) * S
        r_out = (149 if deg % 45 == 0 else 142) * S
        p0 = (cx + math.cos(rad) * r_in, cy + math.sin(rad) * r_in)
        p1 = (cx + math.cos(rad) * r_out, cy + math.sin(rad) * r_out)
        a = 165 if deg % 45 == 0 else (110 if deg % 15 == 0 else 58)
        d.line([p0, p1], fill=(185, 228, 255, a), width=2 if deg % 15 == 0 else 1)

    # Crosshair axes & diagonal drafting construction lines.
    d.line([(int(W * 0.34), cy), (W, cy)], fill=(155, 214, 255, 95), width=2)
    d.line([(cx, 0), (cx, H)], fill=(155, 214, 255, 85), width=2)
    for angle in (-30, 30, 60, -60):
        rad = math.radians(angle)
        dx, dy = math.cos(rad) * 420 * S, math.sin(rad) * 420 * S
        d.line([(cx - dx, cy - dy), (cx + dx, cy + dy)], fill=(140, 200, 255, 42), width=2)

    # Stylized card-frame wireframe blueprint slanted slightly behind-left of core.
    def draw_dashed(p0, p1, color, dash=14, gap=10, width=2):
        x0, y0 = p0
        x1, y1 = p1
        dist = math.hypot(x1 - x0, y1 - y0)
        if dist == 0:
            return
        step = dash + gap
        ux, uy = (x1 - x0) / dist, (y1 - y0) / dist
        pos = 0.0
        while pos < dist:
            end = min(dist, pos + dash)
            d.line(
                [(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)],
                fill=color,
                width=width,
            )
            pos += step

    # Two overlapping schematic card templates fading leftward.
    for ox, oy, cw, ch, a in [
        (int(W * 0.56), int(H * 0.50), 108 * S, 148 * S, 142),
        (int(W * 0.45), int(H * 0.50), 94 * S, 128 * S, 76),
    ]:
        box = [ox - cw // 2, oy - ch // 2, ox + cw // 2, oy + ch // 2]
        d.rounded_rectangle(box, radius=8 * S, outline=(168, 222, 255, a), width=2 * S // 2 + 1)
        inner = [box[0] + 10 * S, box[1] + 10 * S, box[2] - 10 * S, box[3] - 10 * S]
        d.rounded_rectangle(inner, radius=4 * S, outline=(168, 222, 255, int(a * 0.6)), width=2)
        # Art window & stat lines.
        d.line([(inner[0], oy + 8 * S), (inner[2], oy + 8 * S)], fill=(168, 222, 255, int(a * 0.7)), width=2)
        draw_dashed(
            (inner[0], inner[1]), (inner[2], oy + 8 * S), (168, 222, 255, int(a * 0.4)), dash=10, gap=8, width=2
        )
        # Corner caliper marks.
        m = 12 * S
        for px, py, sx, sy in [
            (box[0] - 8 * S, box[1] - 8 * S, 1, 1),
            (box[2] + 8 * S, box[1] - 8 * S, -1, 1),
            (box[0] - 8 * S, box[3] + 8 * S, 1, -1),
            (box[2] + 8 * S, box[3] + 8 * S, -1, -1),
        ]:
            d.line([(px, py), (px + sx * m, py)], fill=(215, 240, 255, a), width=2)
            d.line([(px, py), (px, py + sy * m)], fill=(215, 240, 255, a), width=2)

    # Dimension callout arrows (purely geometric, no letters/numbers).
    y_dim = int(H * 0.22)
    x_l, x_r = int(W * 0.56) - 54 * S, int(W * 0.56) + 54 * S
    d.line([(x_l, y_dim), (x_r, y_dim)], fill=(195, 232, 255, 130), width=2)
    d.line([(x_l, y_dim - 8 * S), (x_l, int(H * 0.50) - 78 * S)], fill=(160, 212, 255, 70), width=1)
    d.line([(x_r, y_dim - 8 * S), (x_r, int(H * 0.50) - 78 * S)], fill=(160, 212, 255, 70), width=1)
    d.polygon([(x_l, y_dim), (x_l + 8 * S, y_dim - 4 * S), (x_l + 8 * S, y_dim + 4 * S)], fill=(205, 238, 255, 160))
    d.polygon([(x_r, y_dim), (x_r - 8 * S, y_dim - 4 * S), (x_r - 8 * S, y_dim + 4 * S)], fill=(205, 238, 255, 160))

    # Central faceted Lumen Condensor crystal gem wireframe on the right focal axis.
    gem_pts = {
        "top": (cx, cy - 102 * S),
        "ul": (cx - 46 * S, cy - 30 * S),
        "ur": (cx + 44 * S, cy - 38 * S),
        "ml": (cx - 64 * S, cy + 12 * S),
        "mc": (cx - 6 * S, cy - 6 * S),
        "mr": (cx + 60 * S, cy + 6 * S),
        "ll": (cx - 34 * S, cy + 62 * S),
        "lr": (cx + 38 * S, cy + 56 * S),
        "bot": (cx + 4 * S, cy + 104 * S),
    }
    facets = [
        ("top", "ul", "mc"),
        ("top", "mc", "ur"),
        ("ul", "ml", "mc"),
        ("ur", "mc", "mr"),
        ("ml", "ll", "mc"),
        ("mc", "ll", "lr"),
        ("mc", "lr", "mr"),
        ("ll", "bot", "lr"),
    ]
    fills = [
        (135, 210, 255, 34),
        (185, 232, 255, 48),
        (95, 175, 245, 24),
        (150, 220, 255, 38),
        (70, 145, 220, 22),
        (110, 190, 250, 30),
        (165, 226, 255, 34),
        (80, 155, 230, 26),
    ]
    for (a, b, c), col in zip(facets, fills):
        d.polygon([gem_pts[a], gem_pts[b], gem_pts[c]], fill=col)
    edges = {
        tuple(sorted(pair))
        for f in facets
        for pair in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0]))
    }
    for a, b in edges:
        d.line([gem_pts[a], gem_pts[b]], fill=(220, 244, 255, 235), width=3)

    # Outer dashed diamond halo around the crystal.
    r_d = 126 * S
    d_pts = [(cx, cy - r_d), (cx + r_d, cy), (cx, cy + r_d), (cx - r_d, cy)]
    for i in range(4):
        draw_dashed(d_pts[i], d_pts[(i + 1) % 4], (180, 228, 255, 125), dash=12 * S, gap=8 * S, width=2)

    # Glowing node dots at key intersections.
    for px, py in gem_pts.values():
        d.ellipse([px - 5 * S, py - 5 * S, px + 5 * S, py + 5 * S], fill=(235, 248, 255, 245))
        d.ellipse([px - 10 * S, py - 10 * S, px + 10 * S, py + 10 * S], outline=(135, 210, 255, 120), width=2)

    # Secondary faint drafting rings and floating technical nodes sweeping rightward.
    rnd = random.Random(42)
    for _ in range(28):
        nx = rnd.randint(int(W * 0.42), W - 20)
        ny = rnd.randint(int(H * 0.14), int(H * 0.86))
        nr = rnd.randint(2, 5) * S
        alpha = int(rnd.randint(45, 145) * max(0.2, (nx / W - 0.35) / 0.65))
        d.ellipse([nx - nr, ny - nr, nx + nr, ny + nr], fill=(195, 235, 255, alpha))

    # Add soft cyan bloom behind crisp lines.
    bloom = line_layer.filter(ImageFilter.GaussianBlur(radius=9 * S))
    img = Image.alpha_composite(img, bloom)
    img = Image.alpha_composite(img, line_layer)

    # Darken far-left side for clean white text legibility.
    out = np.array(img.convert("RGB"), dtype=np.float32)
    xs = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    ys = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    left_dark = (1.0 - smoothstep(0.0, 0.44, xs)) * 0.42
    out *= (1.0 - left_dark[..., None])
    vy = np.abs(ys - 0.5) * 2.0
    out *= (1.0 - smoothstep(0.75, 1.08, vy) * 0.24)[..., None]

    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode="RGB").resize(
        (PANEL_W, PANEL_H), Image.Resampling.LANCZOS
    )


def render_lcdcs_mark(edition: int = 1) -> Image.Image:
    """Render exact uploaded LCDCS logo + crisp faceted edition badge (`#01`, `#02`, ...)."""
    # Supersampled transparent canvas.
    H = 512
    logo_raw = Image.open(LOGO_MASK).convert("RGBA")
    bbox = logo_raw.getbbox()
    logo_crop = logo_raw.crop(bbox)
    logo_alpha = logo_crop.split()[3]

    # Fit logo height comfortably.
    logo_h = int(H * 0.88)
    logo_w = int(round(logo_alpha.width * (logo_h / logo_alpha.height)))
    logo_alpha = logo_alpha.resize((logo_w, logo_h), Image.Resampling.LANCZOS)

    # Layout: [LOGO]  |  [#01 EDITION CREST]
    badge_w = 270
    gap_left = 34
    gap_right = 34
    pad_x = 34
    W = pad_x + logo_w + gap_left + 4 + gap_right + badge_w + pad_x

    # Build metallic champagne-gold-to-ivory gradient for the logo.
    ly, _lx = np.mgrid[0:logo_h, 0:logo_w].astype(np.float32)
    t = ly / max(logo_h - 1, 1)
    # Bright pearl-gold crystal top -> warm ivory middle -> rich antique gold bottom.
    stops = [
        (0.00, np.array([255.0, 248.0, 224.0])),
        (0.24, np.array([255.0, 232.0, 175.0])),
        (0.48, np.array([255.0, 251.0, 240.0])),
        (0.76, np.array([242.0, 206.0, 128.0])),
        (1.00, np.array([218.0, 168.0, 82.0])),
    ]
    grad = np.zeros((logo_h, logo_w, 3), dtype=np.float32)
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        mask = (t >= p0) & (t <= p1)
        f = np.clip((t - p0) / (p1 - p0), 0.0, 1.0)[..., None]
        grad = np.where(mask[..., None], c0 * (1.0 - f) + c1 * f, grad)

    # Subtle cyan-white shimmer on top crystal gem (top 22% of logo).
    gem_band = (1.0 - smoothstep(0.0, 0.25, t))[..., None]
    grad = grad * (1.0 - gem_band * 0.26) + np.array([215.0, 248.0, 255.0]) * (gem_band * 0.26)

    logo_rgba = np.zeros((logo_h, logo_w, 4), dtype=np.uint8)
    logo_rgba[:, :, :3] = np.clip(grad, 0, 255).astype(np.uint8)
    logo_rgba[:, :, 3] = np.array(logo_alpha, dtype=np.uint8)
    logo_img = Image.fromarray(logo_rgba, mode="RGBA")

    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    logo_x = pad_x
    logo_y = (H - logo_h) // 2

    # Crisp dark drop shadow + soft warm gold aura behind logo for maximum legibility.
    shadow_alpha = logo_alpha.filter(ImageFilter.GaussianBlur(radius=14))
    shadow = Image.new("RGBA", (logo_w, logo_h), (4, 8, 12, 230))
    shadow.putalpha(shadow_alpha)
    canvas.alpha_composite(shadow, (logo_x, logo_y + 8))

    tight_shadow = Image.new("RGBA", (logo_w, logo_h), (4, 8, 12, 210))
    tight_shadow.putalpha(logo_alpha.filter(ImageFilter.GaussianBlur(radius=4)))
    canvas.alpha_composite(tight_shadow, (logo_x, logo_y + 3))

    aura = Image.new("RGBA", (logo_w, logo_h), (255, 224, 150, 95))
    aura.putalpha(logo_alpha.filter(ImageFilter.GaussianBlur(radius=22)))
    canvas.alpha_composite(aura, (logo_x, logo_y))

    canvas.alpha_composite(logo_img, (logo_x, logo_y))

    # Divider hairline with small diamond center knot.
    div_x = logo_x + logo_w + gap_left
    div_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(div_layer)
    for y in range(int(H * 0.16), int(H * 0.84)):
        d_norm = abs((y / H) - 0.5) / 0.34
        alpha = int(max(0.0, 1.0 - d_norm * d_norm) * 210)
        dd.line([(div_x, y), (div_x + 2, y)], fill=(255, 226, 155, alpha))
    cy = H // 2
    dd.polygon(
        [(div_x + 1, cy - 12), (div_x + 11, cy), (div_x + 1, cy + 12), (div_x - 9, cy)],
        fill=(255, 240, 198, 255),
        outline=(110, 82, 34, 220),
    )
    canvas = Image.alpha_composite(canvas, div_layer)

    # Faceted hex/diamond edition badge (`#01` / `NO.01`) on the right.
    bx = div_x + 4 + gap_right + badge_w // 2
    by = H // 2
    bw = badge_w // 2 - 8
    bh = 166
    chamfer = 46

    outer = [
        (bx, by - bh),
        (bx + bw, by - bh + chamfer + 26),
        (bx + bw, by + bh - chamfer - 26),
        (bx, by + bh),
        (bx - bw, by + bh - chamfer - 26),
        (bx - bw, by - bh + chamfer + 26),
    ]
    inner_scale = 0.89
    inner = [(bx + (x - bx) * inner_scale, by + (y - by) * inner_scale) for x, y in outer]

    badge_shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bsd = ImageDraw.Draw(badge_shadow)
    bsd.polygon([(x, y + 7) for x, y in outer], fill=(0, 0, 0, 215))
    badge_shadow = badge_shadow.filter(ImageFilter.GaussianBlur(radius=14))
    canvas = Image.alpha_composite(canvas, badge_shadow)

    badge = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(badge)

    # Dark obsidian-teal fill with subtle cyan shimmer rim.
    bd.polygon(outer, fill=(14, 22, 30, 236))
    bd.polygon(outer, outline=(255, 222, 146, 255))
    # Thicker metallic rim.
    bd.line(outer + [outer[0]], fill=(255, 224, 150, 255), width=7, joint="curve")
    bd.line(inner + [inner[0]], fill=(120, 232, 245, 190), width=3, joint="curve")

    # Small glowing cyan crystal pip at top & bottom of badge.
    for py_tip in (by - bh + 22, by + bh - 22):
        bd.polygon(
            [(bx, py_tip - 10), (bx + 9, py_tip), (bx, py_tip + 10), (bx - 9, py_tip)],
            fill=(165, 246, 255, 255),
        )

    # Top micro label: "NO." and crisp large edition numeral: "01".
    f_label = load_font(["bahnschrift.ttf", "georgiab.ttf", "segoeuib.ttf"], 36)
    f_num = load_font(["georgiab.ttf", "constanb.ttf", "cambriab.ttf", "timesbd.ttf"], 130)
    f_sub = load_font(["bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf"], 25)

    label_text = "NO."
    num_text = f"{edition:02d}"
    sub_text = "EDITION"

    lb = bd.textbbox((0, 0), label_text, font=f_label)
    nb = bd.textbbox((0, 0), num_text, font=f_num)
    sb = bd.textbbox((0, 0), sub_text, font=f_sub)

    bd.text(
        (bx - (lb[2] + lb[0]) / 2, by - 104 - lb[1]),
        label_text,
        font=f_label,
        fill=(152, 232, 242, 245),
    )
    # Shadow + gold numeral (optically centered between NO. and divider).
    num_x = bx - (nb[2] + nb[0]) / 2
    num_y = by - 54 - nb[1]
    bd.text((num_x, num_y + 4), num_text, font=f_num, fill=(0, 0, 0, 185))
    bd.text((num_x, num_y), num_text, font=f_num, fill=(255, 236, 182, 255))

    # Tiny bottom divider line & label (well inside hexagon border).
    bd.line([(bx - 56, by + 68), (bx + 56, by + 68)], fill=(255, 222, 146, 145), width=2)
    bd.text(
        (bx - (sb[2] + sb[0]) / 2, by + 80 - sb[1]),
        sub_text,
        font=f_sub,
        fill=(228, 212, 178, 230),
    )

    canvas = Image.alpha_composite(canvas, badge)

    # Trim with generous padding so outer shadows/glows never clip on any edge, then resize to 280px height.
    final_bbox = canvas.getbbox()
    trimmed = canvas.crop(final_bbox)
    safe_pad = 14
    padded = Image.new("RGBA", (trimmed.width + safe_pad * 2, trimmed.height + safe_pad * 2), (0, 0, 0, 0))
    padded.alpha_composite(trimmed, (safe_pad, safe_pad))
    out_h = 280
    out_w = int(round(padded.width * (out_h / padded.height)))
    return padded.resize((out_w, out_h), Image.Resampling.LANCZOS)


def cover_crop(img: Image.Image, target_w: int, target_h: int, anchor: str = "right") -> Image.Image:
    sw, sh = img.size
    scale = max(target_w / sw, target_h / sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    if anchor == "right":
        x0 = nw - target_w
    elif anchor == "left":
        x0 = 0
    else:
        x0 = (nw - target_w) // 2
    y0 = (nh - target_h) // 2
    return resized.crop((x0, y0, x0 + target_w, y0 + target_h))


def render_preview(preview_dir: Path, panels: dict[str, Image.Image], lcdcs_mark: Image.Image) -> None:
    """Create a multi-viewport preview sheet so we can visually inspect every panel."""
    preview_dir.mkdir(parents=True, exist_ok=True)
    font_b = load_font(["NotoSansKR-Bold.ttf", "malgunbd.ttf", "segoeuib.ttf"], 22)
    font_s = load_font(["NotoSansKR-Bold.ttf", "malgunbd.ttf", "segoeuib.ttf"], 14)

    names = {
        "blueprint": "설계도 (Blueprint)",
        "prism": "프리즘 (Prism)",
        "blossom": "벚꽃 (Blossom)",
        "arena": "투기장 (Arena)",
        "storm": "번개 (Storm)",
        "circuit": "회로 (Circuit)",
        "duel": "결투 (Duel)",
        "stadium": "경기장 (Stadium)",
        "stage": "무대 (Stage)",
        "champion": "챔피언 (Champion)",
        "new_lcdcs_1": "NEW LCDCS 1회",
    }

    order = list(names.keys())
    row_h = 158
    sheet_w = 1360
    sheet_h = 40 + len(order) * row_h
    sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 19, 24))
    sd = ImageDraw.Draw(sheet)

    for idx, key in enumerate(order):
        y = 24 + idx * row_h
        is_lcdcs = key == "new_lcdcs_1"
        bg_img = panels["new_lcdcs_1_bg"] if is_lcdcs else panels[key]

        def paint(w: int, h: int, scrim_alpha: float = 0.65, mark_scale: float = 0.80, mark_right_pct: float = 0.04) -> Image.Image:
            tile = cover_crop(bg_img, w, h, anchor="right").convert("RGBA")
            if is_lcdcs:
                mh = int(round(h * mark_scale))
                mw = int(round(lcdcs_mark.width * (mh / lcdcs_mark.height)))
                m = lcdcs_mark.resize((mw, mh), Image.Resampling.LANCZOS)
                mx = w - mw - int(round(w * mark_right_pct))
                my = (h - mh) // 2
                tile.alpha_composite(m, (mx, my))
            # Left scrim matching profile.css / play styles.
            xs = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
            sc = np.zeros((h, w, 4), dtype=np.uint8)
            a = np.where(xs < 0.45, scrim_alpha + (0.28 - scrim_alpha) * (xs / 0.45), np.maximum(0.0, 0.28 * (1.0 - (xs - 0.45) / 0.30)))
            sc[:, :, :3] = (10, 10, 14)
            sc[:, :, 3] = np.clip(a * 255, 0, 255).astype(np.uint8)
            tile.alpha_composite(Image.fromarray(sc, "RGBA"))
            return tile.convert("RGB")

        # 1) Desktop My Page header simulation (900 x 126 ~ 7.1:1)
        hdr = paint(900, 126, scrim_alpha=0.66, mark_scale=0.80, mark_right_pct=0.03)
        hd = ImageDraw.Draw(hdr)
        hd.ellipse([26, 25, 102, 101], fill=(38, 40, 48), outline=(224, 180, 91), width=3)
        hd.text((120, 26), "PROFILE", font=font_s, fill=(224, 195, 125))
        hd.text((120, 48), "PlayerName", font=font_b, fill=(255, 255, 255))
        hd.rounded_rectangle([120, 82, 200, 106], radius=12, fill=(10, 10, 14))
        hd.text((133, 86), "업적 11", font=font_s, fill=(255, 255, 255))
        sheet.paste(hdr, (24, y))
        sd.rectangle([24, y, 924, y + 126], outline=(60, 62, 70), width=1)

        # 2) Customize swatch (210 x 84)
        sw = paint(210, 84, scrim_alpha=0.25, mark_scale=0.72, mark_right_pct=0.04)
        swd = ImageDraw.Draw(sw)
        label = names[key].split(" (")[0]
        lb = swd.textbbox((0, 0), label, font=font_s)
        swd.rounded_rectangle([8, 54, 24 + lb[2], 76], radius=6, fill=(10, 10, 14))
        swd.text((16, 56), label, font=font_s, fill=(255, 255, 255))
        sheet.paste(sw, (944, y + 20))
        sd.rectangle([944, y + 20, 1154, y + 104], outline=(60, 62, 70), width=1)

        # 3) Unlock toast (84 x 48)
        ut = paint(84, 48, scrim_alpha=0.0, mark_scale=0.72, mark_right_pct=0.05)
        sheet.paste(ut, (1174, y + 38))
        sd.rectangle([1174, y + 38, 1258, y + 86], outline=(60, 62, 70), width=1)

        sd.text((24, y + 131), names[key], font=font_s, fill=(200, 204, 214))

    out_path = preview_dir / "panel_preview_sheet.jpg"
    sheet.save(out_path, quality=92)
    print(f"Saved preview sheet: {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", type=Path, default=None)
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rendered: dict[str, Image.Image] = {}

    bp = render_blueprint()
    bp.save(OUT_DIR / "blueprint.webp", "WEBP", quality=90, method=6)
    rendered["blueprint"] = bp
    print(f"blueprint.webp: {(OUT_DIR / 'blueprint.webp').stat().st_size // 1024} KB")

    for key, cfg in SOURCES.items():
        img = compose_banner(cfg)
        out = OUT_DIR / f"{key}.webp"
        img.save(out, "WEBP", quality=88, method=6)
        rendered[key] = img
        print(f"{out.name}: {out.stat().st_size // 1024} KB")

    mark = render_lcdcs_mark(edition=1)
    mark_path = OUT_DIR / "new_lcdcs_1_mark.webp"
    mark.save(mark_path, "WEBP", quality=88, method=6)
    print(f"new_lcdcs_1_mark.webp: {mark_path.stat().st_size // 1024} KB ({mark.size[0]}x{mark.size[1]})")

    if args.preview:
        render_preview(args.preview, rendered, mark)


if __name__ == "__main__":
    main()
