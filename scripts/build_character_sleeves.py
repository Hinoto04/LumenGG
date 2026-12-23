"""Build cohesive art-deco character card sleeves for LumenGG.

Outputs 19 WebP sleeves (392 x 532, exact 784:1064 card ratio) to
LumenGG/static/common/sleeves/char-<character_id>.webp.

Each sleeve crops only the clean upper portrait artwork (removing -FP/+FP tags,
HAND diamonds, and rules text), wraps it inside an ornate dark-velvet & metallic
frame matching lumen.webp, tops it with a faceted Lumen crystal crest, and places
the character's official English name in wide-tracked serif caps below.

Usage:
    .venv\\Scripts\\python.exe scripts\\build_character_sleeves.py --preview <output_dir>
"""

from __future__ import annotations

import argparse
import colorsys
import math
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "LumenGG" / "static" / "common" / "sleeves"
DEFAULT_CACHE = Path.home() / ".gemini/antigravity/brain/fdf2a258-89fd-4f76-9b8a-e8294e73b546/scratch"

# Output size: exact half of 784 x 1064 (crisp 2x-4x on 78px-160px card backs, tiny file size).
OUT_W, OUT_H = 392, 532
SUPERSAMPLE = 2
W, H = OUT_W * SUPERSAMPLE, OUT_H * SUPERSAMPLE  # 784 x 1064

# Character color palette matching LumenGG/common/cosmetics.py CHARACTER_COLORS.
CHARACTERS = [
    # (id, label, color, local_path_or_None, cdn_url_or_None, crop_box_norm=(l, t, r, b), anchor_y)
    (2, "NYA", "#55c98a", "imgs/original/ST1-CH1.jpg", None, (0.04, 0.09, 0.96, 0.61), 0.16),
    (3, "ROUTE", "#d3332b", "imgs/original/ST2-CH1.jpg", None, (0.05, 0.04, 0.95, 0.59), 0.06),
    (4, "DELPHI", "#1ea5b8", "imgs/original/ST3-CH1.jpg", None, (0.05, 0.06, 0.95, 0.60), 0.14),
    (5, "KISS", "#e38f1c", "imgs/original/ST4-CH1.jpg", None, (0.05, 0.05, 0.95, 0.60), 0.10),
    (6, "WOLF", "#8195bd", "imgs/original/ST5-CH1.jpg", None, (0.05, 0.07, 0.95, 0.61), 0.16),
    (7, "VIOLA", "#9a62dd", "imgs/original/ST6-CH1.jpg", None, (0.04, 0.05, 0.96, 0.60), 0.12),
    (8, "TAO", "#ee8fbe", "imgs/original/UNC-CH-001.jpg", None, (0.08, 0.06, 0.92, 0.64), 0.18),
    (9, "LITA", "#e8cd72", "imgs/original/LMI-CH-001.jpg", None, (0.08, 0.08, 0.92, 0.66), 0.22),
    (10, "REVE", "#6b2f8a", "imgs/original/AWL-CH-001.jpg", None, (0.06, 0.04, 0.94, 0.60), 0.14),
    (11, "RIN", "#ea5f24", "imgs/original/CRS-CH-001.jpg", None, (0.07, 0.08, 0.93, 0.65), 0.20),
    (12, "YOHANN", "#9b9385", "imgs/original/CRS-CH-002.jpg", None, (0.08, 0.065, 0.92, 0.65), 0.14),
    (13, "EZEBEL", "#97202f", "imgs/original/PMP-CH-001.jpg", None, (0.06, 0.07, 0.94, 0.65), 0.16),
    (14, "EOMONG", "#8ecdf0", "iomong_ch.webp", "https://images.hinoto.kr/lumendb/webp/CB01-CH-001.webp", (0.04, 0.07, 0.96, 0.65), 0.18),
    (15, "CHIMERA", "#6d2c22", "chimera_ch.webp", "https://images.hinoto.kr/lumendb/webp/CB02-CH-001.webp", (0.05, 0.065, 0.95, 0.65), 0.16),
    (16, "MUYOUNG", "#2f6196", "imgs/webp/RFS-CH-001.webp", None, (0.05, 0.08, 0.95, 0.68), 0.20),
    (17, "PINP", "#748a2e", "imgs/webp/RFS-CH-002.webp", None, (0.08, 0.08, 0.92, 0.66), 0.20),
    # CMYK uses the group card art (all 4 members in frame) with frame border trimmed cleanly.
    (19, "CMYK", "#c93f86", "cmyk_ps.webp", "https://images.hinoto.kr/lumendb/webp/DFR-PS-001.webp", (0.10, 0.145, 0.90, 0.565), 0.30),
    (20, "MINYEONGI", "#5f83e6", "imgs/original/미녕이port.png", None, (0.04, 0.02, 0.96, 0.92), 0.28),
    (24, "BUKUKI", "#d3dff2", "bukuki_ch.webp", "https://images.hinoto.kr/lumendb/webp/CB04-CH-001.webp", (0.06, 0.06, 0.94, 0.65), 0.16),
]


def hex_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))


def mix(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(round(a + (b - a) * t)) for a, b in zip(c1, c2))


def shift_lightness(rgb: tuple[int, int, int], light_target: float, sat_mul: float = 1.0) -> tuple[int, int, int]:
    h, l, s = colorsys.rgb_to_hls(*(v / 255.0 for v in rgb))
    s = min(1.0, max(0.0, s * sat_mul))
    l = min(1.0, max(0.0, light_target))
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont:
    fonts_dir = Path(r"C:\Windows\Fonts")
    for name in candidates:
        path = fonts_dir / name
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def resolve_source(path_str: str, url: str | None, cache_dir: Path) -> Path:
    repo_path = ROOT / path_str
    if repo_path.exists():
        return repo_path
    cached = cache_dir / path_str
    if cached.exists():
        return cached
    if url:
        cache_dir.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            cached.write_bytes(resp.read())
        return cached
    raise FileNotFoundError(f"Missing source art: {path_str}")


def cover_crop(img: Image.Image, tw: int, th: int, anchor_y: float = 0.30) -> Image.Image:
    sw, sh = img.size
    scale = max(tw / sw, th / sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - tw) // 2
    y0 = int(round((nh - th) * anchor_y))
    y0 = max(0, min(nh - th, y0))
    return resized.crop((x0, y0, x0 + tw, y0 + th))


def draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    cx: float,
    y: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    tracking: float = 6.0,
) -> None:
    advances = []
    total_w = 0.0
    for idx, ch in enumerate(text):
        w = draw.textlength(ch, font=font)
        advances.append((ch, w))
        total_w += w + (tracking if idx < len(text) - 1 else 0.0)
    x = cx - total_w / 2.0
    for ch, w in advances:
        draw.text((x, y), ch, font=font, fill=fill)
        x += w + tracking


def draw_lumen_gem(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, accent: tuple[int, int, int], gold: tuple[int, int, int]) -> None:
    """Crisp faceted diamond gem echoing the LumenCondensor logo."""
    outer = [(cx, cy - r * 1.25), (cx + r * 0.92, cy), (cx, cy + r * 1.25), (cx - r * 0.92, cy)]
    # Dark outer socket.
    pad = r * 0.24
    socket = [(cx, cy - r * 1.25 - pad), (cx + r * 0.92 + pad, cy), (cx, cy + r * 1.25 + pad), (cx - r * 0.92 - pad, cy)]
    draw.polygon(socket, fill=(10, 12, 16, 255), outline=(*gold, 255))
    # Faceted fill.
    light = mix(accent, (255, 255, 255), 0.55)
    mid = mix(accent, (255, 255, 255), 0.22)
    dark = mix(accent, (10, 12, 18), 0.35)
    core = (cx - r * 0.08, cy - r * 0.16)
    draw.polygon([outer[0], outer[1], core], fill=(*light, 255))
    draw.polygon([outer[0], core, outer[3]], fill=(*mid, 255))
    draw.polygon([outer[1], outer[2], core], fill=(*dark, 255))
    draw.polygon([outer[3], core, outer[2]], fill=(*accent, 255))
    draw.line(outer + [outer[0]], fill=(*gold, 255), width=3)


def make_art_window_mask(w: int, h: int, inset_x: int, top: int, bottom: int, chamfer: int) -> Image.Image:
    """Elegant chamfered arch/shield window matching art-deco card backs."""
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    x0, x1 = inset_x, w - inset_x
    y0, y1 = top, bottom
    c = chamfer
    # Octagonal jewel-cut frame (sleek & unmistakable card-back silhouette).
    pts = [
        (x0 + c, y0),
        (x1 - c, y0),
        (x1, y0 + c),
        (x1, y1 - c),
        (x1 - c, y1),
        (x0 + c, y1),
        (x0, y1 - c),
        (x0, y0 + c),
    ]
    d.polygon(pts, fill=255)
    return mask


def render_sleeve(
    cid: int,
    label: str,
    hex_color: str,
    src_path: Path,
    crop_box: tuple[float, float, float, float],
    anchor_y: float = 0.22,
) -> Image.Image:
    base = hex_rgb(hex_color)
    deep_bg = shift_lightness(base, 0.10, sat_mul=0.95)
    mid_bg = shift_lightness(base, 0.22, sat_mul=0.90)
    rim_color = shift_lightness(base, 0.72, sat_mul=0.88)
    gold = mix((232, 198, 128), rim_color, 0.28)
    gold_soft = mix(gold, (18, 18, 22), 0.35)

    # 1) Velvet satin outer card-back base with diagonal diamond weave + radial theme glow.
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn, yn = xx / W, yy / H

    dist = np.hypot((xn - 0.5) * 1.15, (yn - 0.42) * 0.92)
    glow = np.exp(-(dist * dist) / 0.34)
    arr = np.zeros((H, W, 3), dtype=np.float32)
    c_deep = np.array(deep_bg, dtype=np.float32)
    c_mid = np.array(mid_bg, dtype=np.float32)
    arr[:] = c_deep * (1.0 - glow[..., None]) + c_mid * glow[..., None]

    # Subtle satin cross-hatch weave (gives rich tactile cloth/foil feel even in borders).
    stripe_a = np.sin((xx + yy) * 0.26) > 0.72
    stripe_b = np.sin((xx - yy) * 0.26) > 0.72
    weave = (stripe_a.astype(np.float32) + stripe_b.astype(np.float32)) * 6.5 - 4.0
    arr += weave[..., None]

    # Subtle dark edge vignette.
    edge_d = np.maximum(np.abs(xn - 0.5) * 2.0, np.abs(yn - 0.5) * 2.0)
    vig = np.clip((edge_d - 0.62) / 0.45, 0.0, 1.0) ** 1.6 * 0.42
    arr *= (1.0 - vig[..., None])

    canvas = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")

    # 2) Cleanly crop character portrait (no -FP/+FP, no HAND diamonds, no rules text).
    raw = Image.open(src_path).convert("RGB")
    sw, sh = raw.size
    cl, ct, cr, cb = crop_box
    art = raw.crop((int(sw * cl), int(sh * ct), int(sw * cr), int(sh * cb)))

    # Slight contrast + saturation polish so portrait reads richly at small card sizes too.
    art = ImageEnhance.Contrast(art).enhance(1.07)
    art = ImageEnhance.Color(art).enhance(1.05)

    win_ix = 58
    win_top = 80
    win_bot = 860
    win_w = W - win_ix * 2
    win_h = win_bot - win_top
    art_fit = cover_crop(art, win_w, win_h, anchor_y=anchor_y).convert("RGBA")

    # Inner dark vignette around portrait edges + rich bottom fade into nameplate.
    ay, ax = np.mgrid[0:win_h, 0:win_w].astype(np.float32)
    axn = ax / win_w
    ayn = ay / win_h
    art_np = np.array(art_fit, dtype=np.float32)

    # Bottom smooth velvet fade so lower edge merges seamlessly into dark nameplate.
    fade_bot = np.clip((ayn - 0.58) / 0.42, 0.0, 1.0) ** 1.45
    art_np[:, :, :3] = art_np[:, :, :3] * (1.0 - fade_bot[..., None] * 0.92) + c_deep * (fade_bot[..., None] * 0.42)

    # Soft top edge fade so tiny corner badges/headers tuck cleanly beneath the crystal crest.
    fade_top = np.clip((0.12 - ayn) / 0.12, 0.0, 1.0) ** 1.5 * 0.52
    art_np[:, :, :3] *= (1.0 - fade_top[..., None])

    # Soft inner edge shadow around all sides of the portrait window.
    side_d = np.minimum(np.minimum(axn, 1.0 - axn), np.minimum(ayn * 1.15, 1.0))
    inner_vig = np.clip((0.10 - side_d) / 0.10, 0.0, 1.0) ** 1.4 * 0.46
    art_np[:, :, :3] *= (1.0 - inner_vig[..., None])

    # Gentle diagonal glossy holographic sheen across the upper-left corner.
    sheen_pos = (axn * 0.85 + ayn * 0.55)
    sheen = np.exp(-((sheen_pos - 0.28) ** 2) / 0.008) * 0.14
    sheen2 = np.exp(-((sheen_pos - 0.44) ** 2) / 0.003) * 0.07
    art_np[:, :, :3] += (np.array(rim_color, dtype=np.float32) * 0.55 + 115.0) * (sheen + sheen2)[..., None]

    # Very subtle theme tint in shadows only (unifies all 19 sleeves as one collection).
    lum = (0.299 * art_np[:, :, 0] + 0.587 * art_np[:, :, 1] + 0.114 * art_np[:, :, 2]) / 255.0
    shadow_w = np.clip(1.0 - lum, 0.0, 1.0) ** 1.8 * 0.22
    art_np[:, :, :3] = art_np[:, :, :3] * (1.0 - shadow_w[..., None]) + c_mid * shadow_w[..., None]

    art_styled = Image.fromarray(np.clip(art_np, 0, 255).astype(np.uint8), mode="RGBA")
    art_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    art_layer.paste(art_styled, (win_ix, win_top))

    chamfer = 84
    win_mask = make_art_window_mask(W, H, win_ix, win_top, win_bot, chamfer=chamfer)
    canvas = Image.composite(art_layer, canvas, win_mask)

    # 3) Ornate art-deco metallic frame & corner flourishes (echoing lumen.webp).
    frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(frame)

    # Outer double rounded border.
    fd.rounded_rectangle([24, 24, W - 24, H - 24], radius=34, outline=(*gold, 235), width=5)
    fd.rounded_rectangle([38, 38, W - 38, H - 38], radius=24, outline=(*rim_color, 130), width=2)

    # Inner octagonal jewel-cut border around portrait window (trims card corner badges cleanly!).
    c = chamfer
    x0, x1, y0, y1 = win_ix, W - win_ix, win_top, win_bot
    win_pts = [
        (x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c),
        (x1 - c, y1), (x0 + c, y1), (x0, y1 - c), (x0, y0 + c),
    ]
    fd.line(win_pts + [win_pts[0]], fill=(*gold, 245), width=6, joint="curve")
    c2 = chamfer - 6
    ix0, ix1, iy0, iy1 = x0 + 9, x1 - 9, y0 + 9, y1 - 9
    in_pts = [
        (ix0 + c2, iy0), (ix1 - c2, iy0), (ix1, iy0 + c2), (ix1, iy1 - c2),
        (ix1 - c2, iy1), (ix0 + c2, iy1), (ix0, iy1 - c2), (ix0, iy0 + c2),
    ]
    fd.line(in_pts + [in_pts[0]], fill=(255, 255, 255, 85), width=2, joint="curve")

    # Art-deco stepped corner accents (echoing lumen.webp's golden corners).
    for sx, sy in [(1, 1), (-1, 1), (1, -1), (-1, -1)]:
        cx_c = 24 if sx == 1 else W - 24
        cy_c = 24 if sy == 1 else H - 24
        # Corner diamond pip.
        dx, dy = cx_c + sx * 34, cy_c + sy * 34
        fd.polygon(
            [(dx, dy - 10), (dx + 10, dy), (dx, dy + 10), (dx - 10, dy)],
            fill=(*gold, 240),
        )
        # Stepped L-accent rays.
        fd.line([(cx_c + sx * 68, cy_c + sy * 18), (cx_c + sx * 124, cy_c + sy * 18)], fill=(*gold_soft, 180), width=3)
        fd.line([(cx_c + sx * 18, cy_c + sy * 68), (cx_c + sx * 18, cy_c + sy * 124)], fill=(*gold_soft, 180), width=3)

    # Bottom ornate nameplate crest.
    ny = 900
    # Subtle dark jewel pill band under portrait.
    fd.rounded_rectangle([96, 888, W - 96, 996], radius=22, fill=(*mix(deep_bg, (6, 8, 12), 0.55), 220), outline=(*gold_soft, 195), width=3)
    # Center divider knot above nameplate.
    fd.line([(160, 860), (W - 160, 860)], fill=(*gold, 220), width=3)
    fd.polygon([(W / 2, 845), (W / 2 + 15, 860), (W / 2, 875), (W / 2 - 15, 860)], fill=(*gold, 255))

    # Official English character display name.
    font_size = 54 if len(label) <= 7 else (46 if len(label) <= 8 else 42)
    font = load_font(["georgiab.ttf", "constanb.ttf", "cambriab.ttf", "timesbd.ttf"], font_size)
    tracking = 9.0 if len(label) <= 6 else (6.5 if len(label) <= 8 else 5.0)
    # Crisp shadow + ivory-gold lettering.
    draw_tracked_text(fd, W / 2, 916, label, font, (0, 0, 0, 210), tracking=tracking)
    draw_tracked_text(fd, W / 2, 912, label, font, (*mix(gold, (255, 252, 244), 0.65), 255), tracking=tracking)

    # Small glowing Lumen crystal crest at top center (matching lumen.webp DNA).
    draw_lumen_gem(fd, W / 2, 68, 28, rim_color, gold)

    # Subtle bloom around metallic frame crest.
    glow_layer = frame.filter(ImageFilter.GaussianBlur(radius=6))
    glow_np = np.array(glow_layer)
    glow_np[:, :, 3] = (glow_np[:, :, 3].astype(np.float32) * 0.35).astype(np.uint8)
    canvas = Image.alpha_composite(canvas, Image.fromarray(glow_np, "RGBA"))
    canvas = Image.alpha_composite(canvas, frame)

    return canvas.convert("RGB").resize((OUT_W, OUT_H), Image.Resampling.LANCZOS)


def render_preview(preview_dir: Path, built: list[tuple[int, str, Image.Image]]) -> None:
    """Create a contact sheet showing all 19 sleeves at card size + miniature hand size."""
    preview_dir.mkdir(parents=True, exist_ok=True)
    font = load_font(["malgunbd.ttf", "segoeuib.ttf"], 15)

    # Also include existing lumen.webp for side-by-side cohesion check!
    lumen_path = OUT_DIR / "lumen.webp"
    items = [(0, "LUMEN", Image.open(lumen_path).convert("RGB"))] + built

    cols = 5
    rows = math.ceil(len(items) / cols)
    cw, ch = 228, 344
    sheet = Image.new("RGB", (cols * cw + 24, rows * ch + 24), (16, 17, 20))
    d = ImageDraw.Draw(sheet)

    for idx, (cid, label, img) in enumerate(items):
        col = idx % cols
        row = idx // cols
        x = 12 + col * cw
        y = 12 + row * ch
        card_lg = img.resize((196, 266), Image.Resampling.LANCZOS)
        sheet.paste(card_lg, (x + 16, y + 8))
        # Tiny 52x70 simulation (like achievement row / opponent hand).
        card_sm = img.resize((44, 60), Image.Resampling.LANCZOS)
        sheet.paste(card_sm, (x + 168, y + 278))
        title = f"{cid:02d} {label}" if cid else "FREE LUMEN"
        d.text((x + 16, y + 286), title, font=font, fill=(230, 232, 238))

    out = preview_dir / "sleeves_preview_sheet.jpg"
    sheet.save(out, quality=92)
    print(f"Saved preview sheet: {out}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--preview", type=Path, default=None)
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    built: list[tuple[int, str, Image.Image]] = []
    total_bytes = 0

    for cid, label, color, local_path, url, crop_box, anchor_y in CHARACTERS:
        src = resolve_source(local_path, url, args.cache_dir)
        img = render_sleeve(cid, label, color, src, crop_box, anchor_y)
        out_path = OUT_DIR / f"char-{cid}.webp"
        img.save(out_path, "WEBP", quality=82, method=6)
        sz = out_path.stat().st_size
        total_bytes += sz
        built.append((cid, label, img))
        print(f"{out_path.name:14s} | {label:10s} | {sz / 1024:5.1f} KB")

    print(f"Total 19 sleeves: {total_bytes / 1024:.1f} KB")
    if args.preview:
        render_preview(args.preview, built)


if __name__ == "__main__":
    main()
