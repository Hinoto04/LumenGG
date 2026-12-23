"""카드 연출에 쓰는 빛 그림을 코드로 그린다 → play/public/effects/fx_*.webp

그림은 모두 검은 바탕의 흑백이다. 밝기만 담고, 색·나타나는 방향·흩어지는 모습은 화면(play/src/anim/art.ts)이
카드마다 입힌다. 그래서 그림 하나를 여러 캐릭터가 저마다의 색으로 쓴다.
방향이 있는 그림(베기·찌르기·빔·칼)은 위쪽이 상대 쪽이다.

  .venv\\Scripts\\python.exe scripts\\draw_effects.py            # 전부
  .venv\\Scripts\\python.exe scripts\\draw_effects.py arc burst  # 일부만
  .venv\\Scripts\\python.exe scripts\\draw_effects.py --sheet out.jpg   # 한눈에 보는 표도 저장

목록과 쓰임: docs/PLAY_FX_PACKS.md
"""

import argparse
import math
import random
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'play' / 'public' / 'effects'
N = 512
TAU = math.tau


# ------------------------------------------------------------------ 도구

def grid(w=N, h=N):
    """x 오른쪽, y 위쪽. 짧은 변이 -1~1."""
    m = min(w, h)
    xs = (np.arange(w) + 0.5 - w / 2) / (m / 2)
    ys = -(np.arange(h) + 0.5 - h / 2) / (m / 2)
    return np.meshgrid(xs, ys)


def sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def noise(seed, cells_x, cells_y, w=N, h=N, octaves=4):
    """부드러운 얼룩(0~1). 칸 수를 가로세로 다르게 주면 결이 생긴다."""
    rng = np.random.default_rng(seed)
    total = np.zeros((h, w))
    amp, weight = 1.0, 0.0
    for o in range(octaves):
        cx, cy = max(2, int(cells_x * 2 ** o)), max(2, int(cells_y * 2 ** o))
        if cx > w or cy > h:
            break
        base = Image.fromarray((rng.random((cy + 3, cx + 3)) * 255).astype('uint8')).convert('F')
        big = base.resize((w + 3 * w // cx, h + 3 * h // cy), Image.BICUBIC)
        total += np.asarray(big)[:h, :w] / 255 * amp
        weight += amp
        amp *= 0.5
    return np.clip(total / weight, 0, 1)


def sample(field, u, v):
    """field를 0~1 좌표(u 가로, v 세로)로 읽는다(반복)."""
    h, w = field.shape
    x, y = (u % 1) * (w - 1), (v % 1) * (h - 1)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
    fx, fy = x - x0, y - y0
    return (field[y0, x0] * (1 - fx) + field[y0, x1] * fx) * (1 - fy) + (field[y1, x0] * (1 - fx) + field[y1, x1] * fx) * fy


def blur(a, r):
    image = Image.fromarray(np.clip(a * 255, 0, 255).astype('uint8'))
    return np.asarray(image.filter(ImageFilter.GaussianBlur(r))).astype(float) / 255


def glow(a, near=6, far=26, k1=0.7, k2=0.5):
    return np.clip(a + blur(a, near) * k1 + blur(a, far) * k2, 0, 1)


def vignette(a, start=0.86):
    h, w = a.shape
    x, y = grid(w, h)
    return a * (1 - sm(start, 0.995, np.abs(x) / (w / min(w, h)))) * (1 - sm(start, 0.995, np.abs(y) / (h / min(w, h))))


class Pen:
    """4배로 그려 줄이는 펜. 좌표는 grid와 같다(가운데 0, 위가 +)."""

    def __init__(self, w=N, h=N, k=3):
        self.w, self.h, self.k = w, h, k
        self.image = Image.new('L', (w * k, h * k), 0)
        self.draw = ImageDraw.Draw(self.image)
        self.m = min(w, h) * k / 2

    def p(self, x, y):
        return (self.w * self.k / 2 + x * self.m, self.h * self.k / 2 - y * self.m)

    def line(self, points, width=0.02, fill=255):
        pts = [self.p(*q) for q in points]
        px = max(1, round(width * self.m))
        self.draw.line(pts, fill=fill, width=px, joint='curve')
        for q in (pts[0], pts[-1]):
            self.draw.ellipse([q[0] - px / 2, q[1] - px / 2, q[0] + px / 2, q[1] + px / 2], fill=fill)

    def poly(self, points, fill=255):
        self.draw.polygon([self.p(*q) for q in points], fill=fill)

    def ring(self, x, y, r, width=0.02, fill=255, a0=0, a1=360):
        c = self.p(x, y)
        rr = r * self.m
        self.draw.arc([c[0] - rr, c[1] - rr, c[0] + rr, c[1] + rr], a0, a1, fill=fill, width=max(1, round(width * self.m)))

    def disc(self, x, y, r, fill=255, ry=None):
        c = self.p(x, y)
        rr, ry = r * self.m, (ry or r) * self.m
        self.draw.ellipse([c[0] - rr, c[1] - ry, c[0] + rr, c[1] + ry], fill=fill)

    def path(self, d, scale=0.01, dx=0.0, dy=0.0, fill=255, stroke=0.0, flip=False):
        """SVG 경로(M L C Q Z, 절대 좌표, 아래가 +)를 그린다. 100이 1이다."""
        for pts, closed in flatten(d):
            pts = [((-x if flip else x) * scale + dx, -y * scale + dy) for x, y in pts]
            if stroke:
                self.line(pts + ([pts[0]] if closed else []), stroke, fill)
            else:
                self.poly(pts, fill)

    def done(self):
        return np.asarray(self.image.resize((self.w, self.h), Image.LANCZOS)).astype(float) / 255


def flatten(d, steps=18):
    tokens = re.findall(r'[MLCQZ]|-?\d*\.?\d+(?:e-?\d+)?', d)
    out, pts, i, cmd = [], [], 0, ''
    cur = (0.0, 0.0)
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd == 'Z':
                out.append((pts, True))
                pts = []
                continue
        def take(n):
            nonlocal i
            values = [float(v) for v in tokens[i:i + n]]
            i += n
            return values
        if cmd == 'M':
            if pts:
                out.append((pts, False))
            cur = tuple(take(2))
            pts = [cur]
            cmd = 'L'
        elif cmd == 'L':
            cur = tuple(take(2))
            pts.append(cur)
        elif cmd == 'C':
            a = take(6)
            for s in range(1, steps + 1):
                t = s / steps
                q = [(1 - t) ** 3 * cur[k] + 3 * (1 - t) ** 2 * t * a[k] + 3 * (1 - t) * t * t * a[k + 2] + t ** 3 * a[k + 4] for k in (0, 1)]
                pts.append(tuple(q))
            cur = (a[4], a[5])
        elif cmd == 'Q':
            a = take(4)
            for s in range(1, steps + 1):
                t = s / steps
                pts.append(tuple((1 - t) ** 2 * cur[k] + 2 * (1 - t) * t * a[k] + t * t * a[k + 2] for k in (0, 1)))
            cur = (a[2], a[3])
    if pts:
        out.append((pts, False))
    return out


def spirit(mask, detail=None, fill=0.42, seed=1):
    """실루엣을 빛으로 이루어진 물건처럼: 밝은 테두리, 옅은 속, 번지는 빛."""
    h, w = mask.shape
    # 테두리: 안쪽으로 갈수록 어두워지는 띠(가는 물건은 거의 하얗고, 넓은 물건은 속이 비친다)
    near, deep = blur(mask, 4), blur(mask, 16)
    edge = mask * (np.clip((1 - near) * 2.2, 0, 1) * 0.75 + np.clip((1 - deep) * 1.3, 0, 1) * 0.35)
    a = np.clip(mask * fill * (0.62 + 0.5 * noise(seed, 3, 5, w, h, 3)) + edge, 0, 1)
    if detail is not None:
        # 속의 선도 빛나는 선으로 긋는다
        a = np.clip(a + np.clip(detail + blur(detail, 3) * 0.6, 0, 1) * 0.7 * mask, 0, 1)
    halo = blur(mask, 7) * 0.5 + blur(mask, 22) * 0.38
    return vignette(np.clip(np.maximum(a, halo * (1 - mask * 0.7)), 0, 1))


# ------------------------------------------------------------------ 베기·찌르기

def crescent(inner_power, streaks, seed, thick=0.36, span=1.12, r=1.22, cy=-0.66):
    x, y = grid()
    yy = y - cy
    rad = np.hypot(x, yy)
    th = np.arctan2(x, yy) / span  # -1..1, 0이 위
    taper = np.clip(1 - np.abs(th) ** 2.2, 0, 1)
    w = thick * taper ** 0.9 + 1e-4
    d = (r - rad) / w  # 0 바깥 날, 1 안쪽
    outer = sm(-0.05, 0.02, r - rad)
    body = np.exp(-np.clip(d, 0, None) * inner_power) * outer
    hair = sample(noise(seed, 3, streaks, octaves=3), th * 0.18 + 0.5, np.clip(d, 0, 3) / 3)
    body *= 0.35 + 0.65 * sm(0.3, 0.72, hair + 0.55 * np.exp(-np.clip(d, 0, None) * 5))
    line = np.exp(-((r - rad - 0.012) / (0.016 * taper + 0.002)) ** 2) * taper
    a = np.clip(body * taper ** 0.5 + line, 0, 1) * (np.abs(th) < 1)
    return vignette(glow(a, 5, 22, 0.35, 0.35))


def arc():
    return crescent(3.2, 26, 3)


def sweep():
    """발차기: 굵은 붓결이 여러 줄로 휘어진다."""
    return crescent(1.5, 40, 8, thick=0.56, span=1.25, r=1.2, cy=-0.62)


def cut():
    x, y = grid(N, N // 4)
    t = x / 4
    w = np.clip(1 - np.abs(t) ** 1.6, 0, 1)
    core = np.exp(-(y / (0.10 * w ** 1.3 + 0.004)) ** 2) * (w > 0)
    halo = np.exp(-np.abs(y) / (0.20 * w + 0.01)) * w * 0.5
    hair = noise(5, 5, 26, N, N // 4, 3)
    return vignette(np.clip(core + halo * (0.4 + hair), 0, 1), 0.8)


def thrust():
    w, h = 256, N
    x, y = grid(w, h)
    t = (y / 2 + 1) / 2  # 0 아래 1 위(끝)
    half = 0.5 * np.clip(1 - t, 0, 1) ** 0.75 * sm(0, 0.35, t) + 0.004
    core = np.exp(-(x / (half * 0.34)) ** 2) * sm(0.02, 0.3, t) * (1 - sm(0.965, 0.99, t))
    lines = sm(0.55, 0.85, noise(4, 30, 2, w, h, 2)) * np.exp(-(x / (half * 1.3 + 0.06)) ** 2) * sm(0, 0.25, t) * (1 - sm(0.6, 0.95, t))
    tip = np.exp(-((x / 0.05) ** 2 + ((y - 1.78) / 0.12) ** 2))
    return vignette(glow(np.clip(core + lines * 0.7 + tip, 0, 1), 5, 20, 0.4, 0.4), 0.9)


def claws():
    pen = Pen()
    for i, (dx, s) in enumerate([(-0.46, 0.84), (-0.02, 1.0), (0.42, 0.88)]):
        left, right = [], []
        for k in range(41):
            t = k / 40
            y = (0.92 - 1.84 * t) * s
            bend = 0.20 * math.sin(t * math.pi * 0.9) + dx - 0.12 * (t - 0.5)
            wd = 0.085 * math.sin(math.pi * min(1, t * 1.02)) ** 0.8 * (1.15 - 0.5 * t)
            left.append((bend - wd * 0.35, y))
            right.append((bend + wd, y))
        pen.poly(left + right[::-1])
    m = pen.done()
    grain = noise(9, 5, 40, octaves=3)
    a = m * (0.6 + 0.4 * sm(0.3, 0.6, grain))
    return vignette(glow(a, 5, 22, 0.55, 0.5))


def fangs():
    """윗니 한 줄(끝이 아래). 아랫니는 뒤집어 쓴다."""
    w, h = N, N // 2
    pen = Pen(w, h)
    teeth = [(-1.42, 0.32, 0.75), (-1.02, 0.4, 1.22), (-0.52, 0.3, 0.82), (-0.16, 0.26, 0.7), (0.16, 0.26, 0.7), (0.52, 0.3, 0.82), (1.02, 0.4, 1.22), (1.42, 0.32, 0.75)]
    for cx, half, length in teeth:
        top = 0.62 - 0.12 * (cx / 1.4) ** 2
        lean = -cx * 0.1
        pen.path(f'M {(cx - half * .62) * 100} {-top * 100} Q {(cx - half * .4) * 100} {(-top + length * .55) * 100} {(cx + lean) * 100} {(-top + length) * 100} Q {(cx + half * .4) * 100} {(-top + length * .55) * 100} {(cx + half * .62) * 100} {-top * 100} Z')
    m = pen.done()
    x, y = grid(w, h)
    shade = 0.5 + 0.5 * sm(0.7, -0.6, y)
    return vignette(np.clip(spirit(m, fill=0.55) * (0.55 + 0.6 * shade), 0, 1), 0.9) * sm(0.66, 0.05, y)


# ------------------------------------------------------------------ 충격

def spikes(seed, count, lo, hi, sharp):
    rng = np.random.default_rng(seed)
    x, y = grid()
    r, th = np.hypot(x, y), np.arctan2(y, x)
    a = np.zeros_like(r)
    base = np.linspace(0, TAU, count, endpoint=False) + rng.uniform(-0.12, 0.12, count) * TAU / count * 3
    for ang in base:
        length = rng.uniform(lo, hi)
        width = rng.uniform(0.05, 0.13) * sharp
        d = np.angle(np.exp(1j * (th - ang)))
        across = np.abs(np.sin(d)) * r
        forward = np.cos(d) * r
        prof = width * np.clip(1 - forward / length, 0, 1) * sm(-0.02, 0.06, forward)
        a = np.maximum(a, np.clip((prof - across) / 0.012 + 0.5, 0, 1) * (forward > 0) * (forward < length) * (1 - 0.35 * forward / length))
    return a, r


def burst():
    a, r = spikes(4, 17, 0.42, 0.93, 1.25)
    b, _ = spikes(19, 24, 0.25, 0.6, 0.8)
    fall = np.clip(1.05 - r * 0.95, 0.18, 1)
    core = np.exp(-(r / 0.26) ** 2)
    return vignette(glow(np.clip(np.maximum(a * 0.75, b) * fall + core * 0.8, 0, 1), 4, 26, 0.18, 0.4))


def splash():
    """방울과 물줄기가 둥글게 튄다."""
    rng = random.Random(7)
    pen = Pen()
    for i in range(30):
        ang = i / 30 * TAU + rng.uniform(-0.12, 0.12)
        r0, r1 = rng.uniform(0.18, 0.3), rng.uniform(0.45, 0.88)
        w0 = rng.uniform(0.03, 0.075)
        for k in range(90):
            t = k / 89
            r = r0 + (r1 - r0) * t
            pen.disc(math.cos(ang) * r, math.sin(ang) * r, w0 * (1 - t) ** 1.3 + 0.006)
        pen.disc(math.cos(ang) * (r1 + 0.04), math.sin(ang) * (r1 + 0.04), rng.uniform(0.012, 0.032))
    x, y = grid()
    core = np.exp(-((np.hypot(x, y) - 0.2) / 0.1) ** 2) * 0.8
    return vignette(glow(np.clip(pen.done() * np.clip(1.1 - np.hypot(x, y) * 0.7, 0.3, 1) * 0.8 + core * 0.7, 0, 1), 4, 20, 0.2, 0.35))


def ring():
    x, y = grid()
    r, th = np.hypot(x, y), np.arctan2(y, x)
    u = th / TAU + 0.5
    wob = sample(noise(2, 6, 2, octaves=2), np.abs(u * 2 - 1), 0 * u + 0.3)
    R = 0.80 + 0.03 * (wob - 0.5)
    line = np.exp(-((r - R) / 0.018) ** 2)
    inner = np.exp(-np.clip(R - r, 0, None) / 0.13) * (r < R)
    hair = sm(0.35, 0.75, sample(noise(6, 60, 3, octaves=2), np.abs(u * 2 - 1), r))
    a = np.clip(line + inner * (0.2 + 0.55 * hair), 0, 1)
    return vignette(glow(a, 4, 16, 0.35, 0.3), 0.93)


def crack():
    rng = random.Random(12)
    pen = Pen()
    def branch(x, y, ang, length, width, depth):
        pts = [(x, y)]
        n = max(3, int(length / 0.07))
        for k in range(n):
            ang += rng.uniform(-0.42, 0.42)
            x += math.cos(ang) * length / n
            y += math.sin(ang) * length / n
            pts.append((x, y))
            if depth and rng.random() < 0.33:
                branch(x, y, ang + rng.choice([-1, 1]) * rng.uniform(0.5, 1.0), length * 0.42, width * 0.55, depth - 1)
        for a, b, k in zip(pts, pts[1:], range(n)):
            pen.line([a, b], width * (1 - k / n) + 0.004)
    for i in range(9):
        branch(0, 0, i / 9 * TAU + rng.uniform(-0.25, 0.25), rng.uniform(0.55, 0.92), 0.05, 2)
    x, y = grid()
    core = np.exp(-(np.hypot(x, y) / 0.16) ** 2)
    return vignette(glow(np.clip(pen.done() + core * 0.8, 0, 1), 4, 20, 0.5, 0.45))


def lines():
    """한 점으로 몰리는 집중선."""
    rng = np.random.default_rng(5)
    x, y = grid()
    r, th = np.hypot(x, y), np.arctan2(y, x)
    a = np.zeros_like(r)
    for i in range(54):
        ang = i / 54 * TAU + rng.uniform(-0.05, 0.05)
        start = rng.uniform(0.36, 0.62)
        d = np.angle(np.exp(1j * (th - ang)))
        across = np.abs(np.sin(d)) * r
        width = rng.uniform(0.006, 0.022) * np.clip((r - start) / 0.4, 0, 1)
        a = np.maximum(a, np.clip((width - across) / 0.006, 0, 1) * (np.cos(d) > 0))
    return a * (1 - sm(0.82, 1.0, r))


# ------------------------------------------------------------------ 불·바람·전기·얼음

def flame():
    """휘감기는 불길."""
    x, y = grid()
    r, th = np.hypot(x, y), np.arctan2(y, x)
    base = noise(21, 5, 5)
    warp = sample(noise(22, 4, 4), x * 0.35 + 0.5, y * 0.35 + 0.5) - 0.5
    phase = th / TAU * 3 + 1.55 * np.log(r + 0.12) + warp * 1.1
    arm = 0.5 + 0.5 * np.cos(phase * TAU)
    tongue = sample(base, th / TAU * 1.0 + r * 0.9 + warp, r * 1.3 - th / TAU)
    a = sm(0.38, 0.95, arm * 0.72 + tongue * 0.62) * (1 - sm(0.55, 0.96, r + (tongue - 0.5) * 0.3)) * sm(0.05, 0.22, r + warp * 0.2)
    hot = sm(0.75, 1.1, arm * 0.7 + tongue * 0.6) * (1 - sm(0.35, 0.8, r))
    return vignette(glow(np.clip(a * 0.72 + hot * 0.5, 0, 1), 5, 24, 0.3, 0.45))


def blaze():
    """위로 솟는 불기둥."""
    w, h = 384, N
    x, y = grid(w, h)
    t = (y / (h / w) + 1) / 2
    n1, n2 = noise(31, 3, 3, w, h), noise(32, 6, 5, w, h)
    warp = (sample(n1, x * 0.3 + 0.5, t * 0.8 + 0.1) - 0.5) * (0.25 + t * 0.9)
    xx = x + warp
    half = 0.62 * (1 - t) ** 0.62 * sm(-0.05, 0.22, t) + 0.02
    lick = sample(n2, xx * 0.5 + 0.5, t * 1.2)
    a = sm(1.05, 0.35, np.abs(xx) / half + (lick - 0.5) * 1.1 * (0.4 + t))
    hot = sm(0.62, 0.1, np.abs(xx) / half + (lick - 0.5) * 0.8) * (1 - sm(0.35, 0.8, t))
    return vignette(glow(np.clip(a * (0.62 - 0.2 * t) + hot * 0.55, 0, 1), 5, 22, 0.3, 0.45))


def swirl():
    """붓으로 휘감은 바람·먹 소용돌이."""
    x, y = grid()
    r, th = np.hypot(x, y), np.arctan2(y, x)
    a = np.zeros_like(r)
    hair = noise(41, 40, 4, octaves=3)
    for k, (offset, reach, wide) in enumerate([(0, 0.9, 0.13), (TAU / 3, 0.82, 0.10), (2 * TAU / 3, 0.88, 0.12)]):
        for turn in range(-2, 3):
            ang = th + turn * TAU + offset
            t = np.clip(ang / 4.4, 0, 1)  # 0 안쪽 시작 → 1 바깥 끝
            R = 0.16 + reach * 0.86 * t ** 0.85
            wd = wide * np.sin(np.pi * np.clip(t, 0, 1)) ** 0.7 + 0.004
            d = (r - R) / wd
            s = np.exp(-(np.clip(np.abs(d), 0, None)) ** 2.4) * ((ang > 0) & (ang < 4.4))
            brush = sm(0.25, 0.7, sample(hair, d * 0.14 + 0.5 + k * 0.2, t))
            a = np.maximum(a, s * (0.35 + 0.65 * brush) * (0.45 + 0.55 * np.exp(-((d - 0.4) / 0.5) ** 2)))
    return vignette(glow(a, 4, 18, 0.35, 0.35))


def bolt_points(rng, a, b, depth=6, rough=0.16):
    pts = [a, b]
    for _ in range(depth):
        nxt = []
        for p, q in zip(pts, pts[1:]):
            L = math.hypot(q[0] - p[0], q[1] - p[1])
            nx, ny = -(q[1] - p[1]) / (L + 1e-6), (q[0] - p[0]) / (L + 1e-6)
            o = rng.gauss(0, rough) * L
            nxt += [p, ((p[0] + q[0]) / 2 + nx * o, (p[1] + q[1]) / 2 + ny * o)]
        pts = nxt + [pts[-1]]
    return pts


def volt():
    """사방으로 튀는 전기."""
    rng = random.Random(3)
    pen = Pen()
    for i in range(11):
        ang = i / 11 * TAU + rng.uniform(-0.2, 0.2)
        L = rng.uniform(0.6, 0.93)
        pts = bolt_points(rng, (math.cos(ang) * 0.06, math.sin(ang) * 0.06), (math.cos(ang) * L, math.sin(ang) * L), 5, 0.2)
        for k, (p, q) in enumerate(zip(pts, pts[1:])):
            pen.line([p, q], 0.034 * (1 - k / len(pts)) + 0.007)
        for _ in range(2):
            m = pts[rng.randrange(6, len(pts) - 6)]
            aa = ang + rng.choice([-1, 1]) * rng.uniform(0.5, 1.0)
            pen.line(bolt_points(rng, m, (m[0] + math.cos(aa) * 0.26, m[1] + math.sin(aa) * 0.26), 4, 0.2), 0.009)
    x, y = grid()
    core = np.exp(-(np.hypot(x, y) / 0.15) ** 2)
    return vignette(glow(np.clip(pen.done() + core, 0, 1), 4, 22, 0.75, 0.7))


def lightning():
    """세로로 내리꽂히는 굵은 번개."""
    w, h = 256, N
    rng = random.Random(8)
    pen = Pen(w, h)
    main = bolt_points(rng, (0.1, 1.95), (0, -1.9), 6, 0.13)
    for k, (p, q) in enumerate(zip(main, main[1:])):
        pen.line([p, q], 0.085)
    for _ in range(9):
        m = main[rng.randrange(4, len(main) - 10)]
        side = rng.choice([-1, 1])
        pen.line(bolt_points(rng, m, (m[0] + side * rng.uniform(0.3, 0.75), m[1] - rng.uniform(0.3, 0.9)), 4, 0.18), 0.022)
    return vignette(glow(pen.done(), 5, 20, 0.8, 0.8), 0.9)


def ice():
    """사방으로 뻗은 얼음 결정."""
    rng = random.Random(10)
    img = Image.new('L', (N * 3, N * 3), 0)
    d = ImageDraw.Draw(img)
    c = N * 1.5
    items = sorted(((rng.uniform(0.45, 0.94), i / 15 * TAU + rng.uniform(-0.16, 0.16)) for i in range(15)), key=lambda v: -v[0])
    for L, ang in items:
        wd = rng.uniform(0.07, 0.12)
        ux, uy = math.cos(ang), math.sin(ang)
        nx, ny = -uy, ux
        P = lambda f, s: (c + (ux * f + nx * s) * c, c - (uy * f + ny * s) * c)
        tip, base = P(L, 0), P(0.02, 0)
        l, r = P(L * 0.62, wd), P(L * 0.62, -wd)
        d.polygon([base, l, tip], fill=rng.randint(150, 190))
        d.polygon([base, r, tip], fill=rng.randint(70, 105))
        d.line([base, tip], fill=255, width=7)
        d.line([base, l, tip, r, base], fill=235, width=5)
    a = np.asarray(img.resize((N, N), Image.LANCZOS)).astype(float) / 255
    x, y = grid()
    a = np.clip(a + np.exp(-(np.hypot(x, y) / 0.17) ** 2), 0, 1)
    return vignette(glow(a, 4, 22, 0.3, 0.4))


def snowflake():
    pen = Pen()
    for i in range(6):
        ang = i / 6 * TAU + TAU / 12
        ux, uy = math.cos(ang), math.sin(ang)
        pen.line([(0, 0), (ux * 0.86, uy * 0.86)], 0.036)
        for f, L in ((0.3, 0.17), (0.48, 0.25), (0.66, 0.19), (0.8, 0.1)):
            for s in (-1, 1):
                b = ang + s * TAU / 6
                pen.line([(ux * f, uy * f), (ux * f + math.cos(b) * L, uy * f + math.sin(b) * L)], 0.024)
    pts = [(math.cos(i / 6 * TAU + TAU / 12) * 0.2, math.sin(i / 6 * TAU + TAU / 12) * 0.2) for i in range(7)]
    pen.line(pts, 0.022)
    return vignette(glow(pen.done(), 5, 24, 0.6, 0.6))


def smoke():
    x, y = grid()
    r = np.hypot(x, y)
    n = noise(51, 4, 4, octaves=5)
    puff = np.zeros_like(r)
    rng = random.Random(4)
    for i in range(13):
        ang, rr = rng.uniform(0, TAU), rng.uniform(0.15, 0.5)
        s = rng.uniform(0.2, 0.34)
        puff = np.maximum(puff, np.exp(-(((x - math.cos(ang) * rr) ** 2 + (y - math.sin(ang) * rr) ** 2) / s ** 2)))
    a = sm(0.32, 0.95, puff * 0.75 + n * 0.62) * (1 - sm(0.6, 0.95, r))
    return vignette(a * (0.35 + 0.55 * n))


def beam():
    """아래(쏘는 쪽)에서 위로 뻗는 빛줄기. 길게 늘여 쓴다."""
    w, h = 256, N
    x, y = grid(w, h)
    t = (y / 2 + 1) / 2
    strands = noise(61, 16, 2, w, h, 3)
    half = 0.34 + 0.1 * sm(0, 0.2, t) + 0.05 * (noise(62, 2, 6, w, h, 2) - 0.5)
    core = np.exp(-np.abs(x / (half * 0.5)) ** 2.2)
    halo = np.exp(-np.abs(x) / (half * 0.7))
    a = np.clip(core * (0.75 + 0.35 * strands) + halo * 0.55 * (0.5 + strands), 0, 1)
    return a * sm(0, 0.14, t) * (1 - sm(0.88, 1, t)) * (1 - sm(0.8, 0.98, np.abs(x)))


# ------------------------------------------------------------------ 문양

def seal_base(pen):
    pen.ring(0, 0, 0.93, 0.016)
    pen.ring(0, 0, 0.87, 0.008)
    pen.ring(0, 0, 0.66, 0.012)


def runes(pen, r, count, seed, size=0.075):
    rng = random.Random(seed)
    for i in range(count):
        ang = i / count * TAU
        c, s = math.cos(ang), math.sin(ang)
        def at(u, v):
            return (c * (r + v) - s * u, s * (r + v) + c * u)
        nodes = [(-0.4, -1), (0.4, -1), (-0.4, 0), (0.4, 0), (-0.4, 1), (0.4, 1), (0, 0.5), (0, -0.5)]
        for _ in range(3):
            a, b = rng.sample(nodes, 2)
            pen.line([at(a[0] * size, a[1] * size * 0.7), at(b[0] * size, b[1] * size * 0.7)], 0.012)


def polygon(pen, n, r, step=1, rot=90, width=0.012):
    pts = [(math.cos(math.radians(rot) + i * step / n * TAU) * r, math.sin(math.radians(rot) + i * step / n * TAU) * r) for i in range(n + 1)]
    pen.line(pts, width)


def seal():
    """별 문양 마법진."""
    pen = Pen()
    seal_base(pen)
    runes(pen, 0.765, 20, 5)
    polygon(pen, 8, 0.66, 3, 90, 0.013)
    pen.ring(0, 0, 0.25, 0.012)
    for i in range(8):
        a = i / 8 * TAU
        pen.disc(math.cos(a) * 0.66, math.sin(a) * 0.66, 0.026)
    polygon(pen, 4, 0.25, 1, 90, 0.01)
    return vignette(glow(pen.done(), 4, 18, 0.7, 0.55), 0.96)


def dark_seal():
    """뒤집힌 오각별 문양(그림자·저주)."""
    pen = Pen()
    seal_base(pen)
    runes(pen, 0.765, 15, 11)
    polygon(pen, 5, 0.66, 2, 270, 0.016)
    for i in range(5):
        a = math.radians(270) + i / 5 * TAU
        pen.ring(math.cos(a) * 0.66, math.sin(a) * 0.66, 0.07, 0.012)
    pen.disc(0, 0, 0.05)
    return vignette(glow(pen.done(), 4, 20, 0.7, 0.6), 0.96)


def bloom_seal():
    """꽃잎 문양."""
    pen = Pen()
    pen.ring(0, 0, 0.92, 0.012)
    for i in range(8):
        a = i / 8 * TAU
        pen.ring(math.cos(a) * 0.36, math.sin(a) * 0.36, 0.36, 0.011)
        pen.ring(math.cos(a + TAU / 16) * 0.6, math.sin(a + TAU / 16) * 0.6, 0.16, 0.009)
    pen.disc(0, 0, 0.05)
    return vignette(glow(pen.done(), 4, 18, 0.7, 0.55), 0.96)


def reticle():
    """기계식 조준 문양."""
    pen = Pen()
    for a0, a1 in ((12, 78), (102, 168), (192, 258), (282, 348)):
        pen.ring(0, 0, 0.88, 0.03, a0=a0, a1=a1)
    pen.ring(0, 0, 0.72, 0.008)
    for i in range(60):
        a = i / 60 * TAU
        L = 0.05 if i % 5 else 0.09
        pen.line([(math.cos(a) * 0.72, math.sin(a) * 0.72), (math.cos(a) * (0.72 - L), math.sin(a) * (0.72 - L))], 0.007)
    for i in range(4):
        a = i / 4 * TAU
        c, s = math.cos(a), math.sin(a)
        pen.line([(c * 0.22, s * 0.22), (c * 0.98, s * 0.98)], 0.012)
    for sx in (-1, 1):
        for sy in (-1, 1):
            pen.line([(sx * 0.36, sy * 0.24), (sx * 0.36, sy * 0.36), (sx * 0.24, sy * 0.36)], 0.018)
    pen.disc(0, 0, 0.028)
    return vignette(glow(pen.done(), 4, 16, 0.7, 0.45), 0.96)


def shield():
    """육각 칸으로 된 둥근 방패."""
    x, y = grid()
    r = np.hypot(x, y)
    s = 0.21
    q = (np.sqrt(3) / 3 * x - y / 3) / s
    rr = (2 / 3 * y) / s
    cx, cz = q, rr
    cy = -cx - cz
    rx, ry, rz = np.round(cx), np.round(cy), np.round(cz)
    dx, dy, dz = np.abs(rx - cx), np.abs(ry - cy), np.abs(rz - cz)
    fx = (dx > dy) & (dx > dz)
    fy = ~fx & (dy > dz)
    rx = np.where(fx, -ry - rz, rx)
    ry = np.where(fy, -rx - rz, ry)
    rz = np.where(~fx & ~fy, -rx - ry, rz)
    d = np.maximum(np.maximum(np.abs((cx - rx) - (cy - ry)), np.abs((cy - ry) - (cz - rz))), np.abs((cz - rz) - (cx - rx)))
    edge = sm(0.86, 0.99, d)
    tone = np.sin(rx * 12.9 + rz * 78.2) * 0.5 + 0.5
    dome = sm(0.2, 0.86, r)
    a = (edge * (0.2 + 0.65 * dome) + tone * 0.22 * dome + 0.06) * (r < 0.86)
    rim = np.exp(-((r - 0.86) / 0.022) ** 2)
    return vignette(glow(np.clip(a + rim, 0, 1), 4, 18, 0.4, 0.4), 0.94)


def barrier():
    """상대 쪽을 막는 반원 막."""
    x, y = grid(N, N // 2)
    yy = y + 1.25
    r = np.hypot(x, yy)
    th = np.arctan2(x, yy)
    taper = np.clip(1 - (np.abs(th) / 1.05) ** 3, 0, 1)
    R = 1.95
    line = np.exp(-((r - R) / 0.03) ** 2)
    inner = np.exp(-np.clip(R - r, 0, None) / 0.32) * (r < R)
    cells = sm(0.42, 0.5, np.abs(((th * 9 + np.floor(r * 7) * 0.5) % 1) - 0.5)) + sm(0.42, 0.5, np.abs((r * 7) % 1 - 0.5))
    a = np.clip(line + inner * (0.38 + 0.4 * np.clip(cells, 0, 1)), 0, 1) * taper
    return vignette(glow(a, 4, 16, 0.4, 0.4), 0.92)


def moon():
    x, y = grid()
    r = np.hypot(x, y)
    n = noise(71, 5, 5)
    disc = sm(0.66, 0.645, r)
    crater = sm(0.45, 0.7, n) * 0.35
    a = disc * (0.92 - crater) + np.exp(-((r - 0.655) / 0.02) ** 2) * 0.4
    return vignette(np.clip(a + np.exp(-np.clip(r - 0.6, 0, None) / 0.13) * (r > 0.6) * 0.55, 0, 1))


def crescent_moon():
    x, y = grid()
    r = np.hypot(x, y)
    r2 = np.hypot(x - 0.3, y - 0.16)
    m = sm(0.7, 0.685, r) * sm(0.565, 0.58, r2)
    n = noise(72, 5, 5)
    return vignette(glow(m * (0.75 + 0.25 * n), 7, 34, 0.5, 0.7))


def star():
    """네 갈래로 뻗는 별빛."""
    x, y = grid()
    r = np.hypot(x, y)
    ax, ay = np.abs(x), np.abs(y)
    cross = np.exp(-(ax * 42 * (1 + ay * 1.5))) * np.clip(1 - ay, 0, 1) ** 1.6 + np.exp(-(ay * 42 * (1 + ax * 1.5))) * np.clip(1 - ax, 0, 1) ** 1.6
    d1, d2 = np.abs(x + y) / 1.414, np.abs(x - y) / 1.414
    diag = (np.exp(-d1 * 60) * np.clip(1 - d2 * 1.9, 0, 1) + np.exp(-d2 * 60) * np.clip(1 - d1 * 1.9, 0, 1)) * 0.6
    return vignette(np.clip(cross + diag + np.exp(-(r / 0.13) ** 2) + np.exp(-r / 0.16) * 0.35, 0, 1))


def star5():
    pen = Pen()
    def pts(R, k=0.46):
        return [(math.cos(math.pi / 2 + i * math.pi / 5) * (R if i % 2 == 0 else R * k), math.sin(math.pi / 2 + i * math.pi / 5) * (R if i % 2 == 0 else R * k)) for i in range(10)]
    pen.poly(pts(0.82))
    return spirit(pen.done(), fill=0.5)


def soundwave():
    """둥근 이퀄라이저."""
    rng = random.Random(6)
    pen = Pen()
    n = 64
    level = 0.2
    for i in range(n):
        level = 0.55 * level + 0.45 * rng.uniform(0.05, 0.36)
        a = i / n * TAU
        c, s = math.cos(a), math.sin(a)
        pen.line([(c * 0.5, s * 0.5), (c * (0.54 + level), s * (0.54 + level))], 0.026)
    pen.ring(0, 0, 0.45, 0.014)
    return vignette(glow(pen.done(), 4, 18, 0.6, 0.45))


def staff():
    """출렁이는 오선지와 음표."""
    w, h = N * 2, N // 2
    pen = Pen(w, h)
    wave = lambda x: 0.28 * math.sin(x * 1.05) + 0.06 * math.sin(x * 2.7)
    for k in range(5):
        pen.line([(x / 20, wave(x / 20) + (k - 2) * 0.17) for x in range(-78, 79)], 0.018)
    for x, line, kind in ((-3.0, -1, 0), (-2.1, 1, 1), (-1.0, 0, 0), (0.1, 2, 1), (1.15, -1, 0), (2.1, 1, 1), (3.0, 0, 0)):
        y = wave(x) + line * 0.17
        pen.disc(x, y, 0.125, ry=0.095)
        pen.line([(x + 0.11, y), (x + 0.11, y + 0.62)], 0.03)
        if kind:
            pen.path(f'M {(x + .11) * 100} {-(y + .62) * 100} Q {(x + .2) * 100} {-(y + .42) * 100} {(x + .34) * 100} {-(y + .3) * 100} Q {(x + .3) * 100} {-(y + .22) * 100} {(x + .11) * 100} {-(y + .44) * 100} Z')
    x, _ = grid(w, h)
    return vignette(glow(pen.done(), 4, 16, 0.6, 0.45), 0.95) * (1 - sm(3.1, 3.9, np.abs(x)))


def rooted(a):
    """솟아오르는 그림의 뿌리를 둥글게 흐린다. 아래가 직선으로 잘려 네모나게 보이지 않게."""
    x, y = grid()
    edge = -0.72 + 0.42 * x * x
    return a * sm(edge - 0.24, edge + 0.3, y)


def thorns():
    """바닥에서 솟는 가시 덩굴."""
    rng = random.Random(15)
    pen = Pen()
    for i in range(15):
        x0 = -0.8 + i / 14 * 1.6 + rng.uniform(-0.04, 0.04)
        H = (0.75 + rng.uniform(0, 0.75)) * (1 - 0.35 * abs(x0))
        lean = x0 * 0.35 + rng.uniform(-0.16, 0.16)
        wd = rng.uniform(0.05, 0.085)
        left, right = [], []
        for k in range(25):
            t = k / 24
            x = x0 + lean * t * t + 0.05 * math.sin(t * 5 + i)
            y = -0.9 + H * 1.25 * t
            half = wd * (1 - t) ** 0.8
            left.append((x - half, y))
            right.append((x + half, y))
        pen.poly(left + right[::-1])
    return rooted(spirit(pen.done(), fill=0.4))


def web():
    pen = Pen()
    rng = random.Random(2)
    spokes = [i / 12 * TAU + rng.uniform(-0.07, 0.07) for i in range(12)]
    for a in spokes:
        pen.line([(0, 0), (math.cos(a) * 0.95, math.sin(a) * 0.95)], 0.012)
    for k in range(1, 8):
        r = 0.115 * k + 0.02
        for a, b in zip(spokes, spokes[1:] + [spokes[0] + TAU]):
            pts = []
            for s in range(9):
                t = s / 8
                sag = 1 - 0.2 * math.sin(math.pi * t)
                ang = a + (b - a) * t
                pts.append((math.cos(ang) * r * sag, math.sin(ang) * r * sag))
            pen.line(pts, 0.009)
    return vignette(glow(pen.done(), 3, 16, 0.6, 0.35), 0.95)


# ------------------------------------------------------------------ 물건(빛으로 된 실루엣)

def silhouette(shapes, details=(), w=N, h=N, fill=0.42, seed=1):
    pen, cut_pen = Pen(w, h), Pen(w, h)
    for s in shapes:
        s(pen)
    for s in details:
        s(cut_pen)
    return spirit(pen.done(), cut_pen.done() if details else None, fill, seed)


def P(d, **kw):
    return lambda pen: pen.path(d, **kw)


def sword():
    return silhouette([
        P('M 0 -192 L 17 -160 L 15 80 L -15 80 L -17 -160 Z'),
        P('M -62 74 Q -40 88 0 86 Q 40 88 62 74 Q 58 104 20 104 L -20 104 Q -58 104 -62 74 Z'),
        P('M -9 104 L 9 104 L 8 164 L -8 164 Z'), lambda p: p.disc(0, -1.76, 0.13)],
        [P('M 0 -176 L 0 74', stroke=0.03)], 256, N)


def dagger():
    return silhouette([
        P('M 0 -190 C 34 -130 36 -30 24 60 L -24 60 C -36 -30 -34 -130 0 -190 Z'),
        P('M -58 54 C -30 66 30 66 58 54 L 50 84 C 24 92 -24 92 -50 84 Z'),
        P('M -12 88 L 12 88 L 9 162 L -9 162 Z'), lambda p: p.disc(0, -1.74, 0.14)],
        [P('M 0 -170 L 0 50', stroke=0.035)], 256, N)


def spear():
    return silhouette([
        P('M 0 -196 L 30 -118 L 12 -84 L 7 192 L -7 192 L -12 -84 L -30 -118 Z'),
        P('M -44 -100 L -12 -78 L -12 -52 Z'), P('M 44 -100 L 12 -78 L 12 -52 Z')],
        [P('M 0 -186 L 0 -80', stroke=0.03)], 256, N)


def trident():
    return silhouette([
        P('M -5 -60 L 5 -60 L 6 194 L -6 194 Z'), P('M 0 -194 L 13 -150 L 7 -60 L -7 -60 L -13 -150 Z'),
        P('M -58 -176 L -44 -140 C -46 -92 -30 -76 0 -70 L 0 -48 C -46 -52 -66 -92 -64 -140 Z'),
        P('M 58 -176 L 44 -140 C 46 -92 30 -76 0 -70 L 0 -48 C 46 -52 66 -92 64 -140 Z')], (), 256, N)


def arrow():
    return silhouette([
        P('M 0 -196 L 30 -128 L 8 -140 L 7 150 L -7 150 L -8 -140 L -30 -128 Z'),
        P('M -6 88 L -36 122 L -36 180 L -6 146 Z'), P('M 6 88 L 36 122 L 36 180 L 6 146 Z')], (), 256, N)


def scythe():
    return silhouette([
        P('M 37 -80 L 43 -80 Q 30 10 2 94 L -3 93 Q 24 8 37 -80 Z'), P('M 24 -14 L 40 -10 L 39 -5 L 23 -9 Z'),
        P('M 48 -84 C -6 -98 -66 -74 -92 -6 C -60 -46 -12 -64 40 -66 Z')])


def bird():
    """날개를 편 동그란 오목눈이. 왼쪽을 본다."""
    return silhouette([
        lambda p: p.disc(-0.12, -0.1, 0.46, ry=0.42),
        P('M -54 -2 L -76 10 L -53 18 Z'),
        P('M 22 26 L 88 40 L 74 50 L 84 60 L 12 46 Z'),
        P('M -22 -18 C -22 -58 -2 -84 30 -94 C 28 -86 28 -82 24 -76 C 34 -80 44 -80 52 -78 C 48 -70 44 -66 38 -60 C 48 -62 56 -60 62 -56 C 56 -48 50 -44 42 -40 C 50 -40 56 -36 60 -32 C 46 -14 28 -4 10 0 Z')],
        [lambda p: p.disc(-0.36, -0.04, 0.06), P('M -46 -20 C -30 -30 -12 -30 2 -20', stroke=0.03),
         P('M -6 -16 C -4 -44 8 -64 24 -76', stroke=0.018), P('M 2 -12 C 10 -34 22 -50 38 -60', stroke=0.018), P('M 8 -8 C 18 -22 28 -34 42 -40', stroke=0.018),
         P('M 26 34 L 76 48', stroke=0.018)], fill=0.62)


def feather():
    return silhouette([P('M 0 -188 C 52 -130 58 -20 14 92 L 7 176 L -7 176 L -12 92 C -54 -10 -44 -130 0 -188 Z')],
                      [P('M 0 -170 L 0 168', stroke=0.03)] + [P(f'M 0 {y} L {s * 44} {y - 36}', stroke=0.012) for y in range(-110, 90, 26) for s in (-1, 1)], 256, N)


def wing():
    shapes = []
    for i in range(9):
        a = math.radians(-8 + i * 15)
        L = 84 - i * 5.5
        x0, y0 = -58, 34
        dx, dy = math.cos(a), -math.sin(a)
        nx, ny = -dy, dx
        tip = (x0 + dx * L * 1.75, y0 + dy * L * 1.75)
        mid = (x0 + dx * L, y0 + dy * L)
        shapes.append(P(f'M {x0} {y0} Q {mid[0] + nx * 13} {mid[1] + ny * 13} {tip[0]} {tip[1]} Q {mid[0] - nx * 9} {mid[1] - ny * 9} {x0} {y0} Z'))
    return silhouette(shapes, fill=0.36)


def card():
    pen_shapes = [P('M -56 -88 L 56 -88 L 56 88 L -56 88 Z')]
    return silhouette(pen_shapes, [
        P('M -47 -79 L 47 -79 L 47 79 L -47 79 Z', stroke=0.018),
        P('M 0 -40 L 30 0 L 0 40 L -30 0 Z'), ], fill=0.6)


def pan():
    return silhouette([lambda p: p.disc(0, 0.62, 0.86), P('M -13 20 L 13 20 L 17 188 L -17 188 Z')],
                      [lambda p: p.ring(0, 0.62, 0.7, 0.035), lambda p: p.disc(0, -1.72, 0.06)], 256, N, fill=0.5)


def snake():
    pen, cut_pen = Pen(), Pen()
    n = 150
    for k in range(n):
        t = k / (n - 1)
        a = t * TAU * 1.75 + 0.6
        r = 0.78 - 0.56 * t
        x, y = math.cos(a) * r, math.sin(a) * r * 0.86
        wd = 0.02 + 0.085 * min(1, t * 2.6)
        pen.disc(x, y, wd)
        if k % 5 == 0 and t > 0.12:
            cut_pen.line([(x - math.cos(a) * wd * .7, y - math.sin(a) * wd * .7), (x + math.cos(a) * wd * .7, y + math.sin(a) * wd * .7)], 0.012)
    hx, hy = math.cos(TAU * 1.75 + 0.6) * 0.2, math.sin(TAU * 1.75 + 0.6) * 0.17
    pen.disc(hx + 0.05, hy + 0.02, 0.15, ry=0.115)
    pen.line([(hx + 0.15, hy), (hx + 0.33, hy - 0.02)], 0.018)
    pen.line([(hx + 0.27, hy - 0.01), (hx + 0.37, hy + 0.05)], 0.012)
    cut_pen.disc(hx + 0.08, hy + 0.05, 0.022)
    return spirit(pen.done(), cut_pen.done(), 0.45)


def scissors():
    return silhouette([
        P('M -6 6 L 34 -92 C 40 -86 34 -40 12 12 Z'), P('M 6 6 L -34 -92 C -40 -86 -34 -40 -12 12 Z'),
        P('M -10 4 L 10 4 L 14 26 L -14 26 Z'),
        lambda p: p.ring(-0.3, -0.52, 0.27, 0.09), lambda p: p.ring(0.3, -0.52, 0.27, 0.09)],
        [lambda p: p.disc(0, -0.08, 0.035)], fill=0.5)


def guillotine():
    return silhouette([P('M -72 -60 L 72 -60 L 72 14 L -72 62 Z'), P('M -80 -78 L 80 -78 L 80 -58 L -80 -58 Z')],
                      [P('M -66 48 L 68 4', stroke=0.03), P('M -66 -40 L 66 -40', stroke=0.015)], fill=0.5)


def rose():
    pen, cut_pen = Pen(), Pen()
    for ring_r, count, size, off in ((0.52, 6, 0.34, 0.0), (0.3, 5, 0.27, 0.5)):
        for i in range(count):
            a = (i + off) / count * TAU
            pen.disc(math.cos(a) * ring_r, math.sin(a) * ring_r, size)
            cut_pen.ring(math.cos(a) * ring_r, math.sin(a) * ring_r, size, 0.018, a0=-math.degrees(a) - 78, a1=-math.degrees(a) + 78)
    pts = [(math.cos(t / 9) * (0.02 + t * 0.0042), math.sin(t / 9) * (0.02 + t * 0.0042)) for t in range(60)]
    pen.disc(0, 0, 0.26)
    cut_pen.line(pts, 0.022)
    return spirit(pen.done(), cut_pen.done(), 0.5)


def gear():
    pen = Pen()
    n = 12
    pts = []
    for i in range(n):
        for f, r in ((-0.32, 0.68), (-0.2, 0.86), (0.2, 0.86), (0.32, 0.68)):
            a = (i + f) / n * TAU
            pts.append((math.cos(a) * r, math.sin(a) * r))
    pen.poly(pts)
    cut_pen = Pen()
    pen.disc(0, 0, 0.3, fill=0)
    cut_pen.ring(0, 0, 0.55, 0.03)
    for i in range(6):
        a = i / 6 * TAU
        pen.disc(math.cos(a) * 0.44, math.sin(a) * 0.44, 0.07, fill=0)
    return spirit(pen.done(), cut_pen.done(), 0.45)


def taiji():
    pen, cut_pen = Pen(), Pen()
    R = 0.74
    pen.disc(0, 0, R)
    dark = [(math.cos(t) * R, math.sin(t) * R) for t in np.linspace(-math.pi / 2, math.pi / 2, 60)]
    dark += [(math.cos(t) * R / 2, R / 2 + math.sin(t) * R / 2) for t in np.linspace(math.pi / 2, 3 * math.pi / 2, 40)]
    dark += [(math.cos(t) * R / 2, -R / 2 + math.sin(t) * R / 2) for t in np.linspace(math.pi / 2, -math.pi / 2, 40)]
    cut_pen.poly(dark)
    m, d = pen.done(), cut_pen.done()
    x, y = grid()
    white = np.hypot(x, y + R / 2) < R * 0.13
    black = np.hypot(x, y - R / 2) < R * 0.13
    d = np.clip(np.where(black, 1.0, np.where(white, 0.0, d)), 0, 1)
    d = blur(d, 1)
    rim = np.exp(-((np.hypot(x, y) - R) / 0.02) ** 2)
    brush = noise(81, 6, 30, octaves=3)
    a = m * (1 - d) * (0.62 + 0.3 * brush) + m * d * 0.07 + rim
    return vignette(glow(np.clip(a, 0, 1), 4, 26, 0.3, 0.45))


def eye():
    return silhouette([
        P('M -88 0 Q 0 -66 88 0 Q 0 66 -88 0 Z', stroke=0.045), lambda p: p.disc(0, 0, 0.3),
        *[P(f'M {math.cos(a) * 42} {-abs(math.sin(a)) * 46 - 8} L {math.cos(a) * 66} {-abs(math.sin(a)) * 78 - 8}', stroke=0.03) for a in (math.radians(d) for d in (30, 60, 90, 120, 150))],
        P('M 0 48 L 0 86', stroke=0.03)],
        [P('M 0 -24 Q 9 0 0 24 Q -9 0 0 -24 Z')], fill=0.55)


def fist():
    """앞으로 내지르는 큰 주먹(위에서 본 모양)."""
    return silhouette([
        P('M -58 -40 C -60 -66 -34 -72 -30 -58 C -28 -82 4 -84 4 -62 C 8 -82 36 -80 34 -56 C 40 -70 62 -62 58 -38 L 58 18 C 58 48 38 60 32 92 L -34 92 C -38 62 -58 50 -58 18 Z'),
        P('M -58 -8 C -78 -14 -86 12 -70 26 C -54 40 -30 38 -12 30 L -10 4 Z')],
        [P('M -30 -56 L -30 -12', stroke=0.03), P('M 3 -58 L 3 -10', stroke=0.03), P('M 33 -52 L 33 -12', stroke=0.03),
         P('M -58 -8 C -40 -14 -16 -4 -10 4 L -12 28', stroke=0.03), P('M -34 74 L 32 74', stroke=0.03)], fill=0.5)


def foot():
    """내지르는 신발 바닥."""
    return silhouette([P('M -8 -92 C 26 -94 44 -66 40 -30 C 38 -8 30 8 32 34 C 34 66 22 90 0 90 C -24 90 -34 68 -30 36 C -28 10 -42 -6 -42 -38 C -42 -70 -30 -90 -8 -92 Z')],
                      [P('M -40 -40 L 40 -36', stroke=0.03), P('M -40 -20 L 38 -16', stroke=0.03), P('M -34 -60 L 36 -57', stroke=0.03),
                       P('M -30 40 L 32 40', stroke=0.03), P('M -30 58 L 30 58', stroke=0.03)], fill=0.5)


def rabbit():
    return silhouette([
        lambda p: p.disc(0, -0.28, 0.48, ry=0.44),
        P('M -34 -4 C -58 -50 -46 -96 -28 -92 C -8 -86 -8 -44 -10 -10 Z'), P('M 34 -4 C 58 -50 46 -96 28 -92 C 8 -86 8 -44 10 -10 Z')],
        [lambda p: p.disc(-0.18, -0.22, 0.06), lambda p: p.disc(0.18, -0.22, 0.06), P('M -8 40 L 0 47 L 8 40', stroke=0.03),
         P('M -29 -20 C -40 -46 -34 -74 -28 -76', stroke=0.03), P('M 29 -20 C 40 -46 34 -74 28 -76', stroke=0.03)], fill=0.58)


def cat():
    """경고판 같은 고양이 얼굴."""
    return silhouette([
        P('M -64 -78 L -26 -48 Q 0 -54 26 -48 L 64 -78 L 68 -4 C 68 46 34 66 0 66 C -34 66 -68 46 -68 -4 Z')],
        [P('M -42 -10 L -18 2 L -42 12', stroke=0.045), P('M 42 -10 L 18 2 L 42 12', stroke=0.045),
         P('M -12 26 Q -6 36 0 26 Q 6 36 12 26', stroke=0.035), P('M -84 14 L -56 16', stroke=0.02), P('M 84 14 L 56 16', stroke=0.02)], fill=0.55)


def skull():
    return silhouette([P('M -62 -20 C -62 -96 62 -96 62 -20 C 62 6 46 22 40 30 L 36 74 L -36 74 L -40 30 C -46 22 -62 6 -62 -20 Z')],
                      [lambda p: p.disc(-0.26, 0.08, 0.17), lambda p: p.disc(0.26, 0.08, 0.17), P('M 0 10 L 9 30 L -9 30 Z'),
                       *[P(f'M {x} 50 L {x} 74', stroke=0.025) for x in (-20, 0, 20)]], fill=0.5)


def rocket():
    return silhouette([
        P('M 0 -188 C 40 -140 42 -90 40 -10 L 40 110 L -40 110 L -40 -10 C -42 -90 -40 -140 0 -188 Z'),
        P('M -40 40 L -76 104 L -76 148 L -40 112 Z'), P('M 40 40 L 76 104 L 76 148 L 40 112 Z'), P('M -24 110 L 24 110 L 30 138 L -30 138 Z')],
        [P('M -40 -40 L 40 -40', stroke=0.03), P('M -40 60 L 40 60', stroke=0.03), lambda p: p.disc(0, 0.85, 0.12)], 256, N, fill=0.5)


def dragon():
    """입을 벌리고 솟는 불의 용머리(옆모습)를 이룬 불길."""
    m = silhouette([
        P('M -20 92 C -58 60 -52 14 -20 -8 C -44 -10 -58 -22 -64 -40 C -46 -34 -34 -34 -22 -38 C -34 -54 -34 -72 -26 -90 C -14 -72 0 -64 16 -62 C 42 -60 66 -48 84 -28 L 66 -22 L 74 -10 L 52 -14 C 40 -12 34 -6 30 4 L 60 10 L 66 24 C 44 32 24 26 14 18 C 8 40 22 58 18 92 Z')],
        [lambda p: p.disc(0.2, 0.42, 0.045), P('M 30 -20 L 72 -22', stroke=0.02), P('M -6 -26 C -16 0 -20 30 -8 80', stroke=0.03)], fill=0.5)
    x, y = grid()
    n = noise(91, 5, 7)
    return np.clip(m * (0.75 + 0.4 * n), 0, 1)


def drum():
    pen = Pen()
    for r, w in ((0.9, 0.012), (0.7, 0.03), (0.5, 0.014), (0.3, 0.05), (0.14, 0.012)):
        pen.ring(0, 0, r, w)
    pen.disc(0, 0, 0.07)
    x, y = grid()
    r = np.hypot(x, y)
    return vignette(glow(np.clip(pen.done() + 0.1 * (r < 0.9), 0, 1), 4, 20, 0.6, 0.5), 0.96)


def shards():
    """깨진 조각이 고리로 흩어진다."""
    rng = random.Random(33)
    pen, cut_pen = Pen(), Pen()
    for i in range(34):
        a = rng.uniform(0, TAU)
        r = rng.uniform(0.22, 0.82)
        s = rng.uniform(0.05, 0.15) * (1.2 - r * 0.6)
        cx, cy = math.cos(a) * r, math.sin(a) * r
        pts = []
        for k in range(rng.choice([3, 4])):
            b = a + k / 3.4 * TAU + rng.uniform(-0.4, 0.4)
            L = s * (1.9 if k == 0 else rng.uniform(0.5, 1))
            pts.append((cx + math.cos(b) * L, cy + math.sin(b) * L))
        pen.poly(pts)
        cut_pen.line([pts[0], pts[2]], 0.01)
    return spirit(pen.done(), cut_pen.done(), 0.45)


def petals():
    rng = random.Random(44)
    pen = Pen()
    for i in range(26):
        t = i / 26
        a = t * TAU * 1.6 + rng.uniform(-0.2, 0.2)
        r = 0.2 + 0.66 * t
        cx, cy = math.cos(a) * r, math.sin(a) * r
        b, s = rng.uniform(0, TAU), rng.uniform(0.07, 0.12)
        pts = []
        for k in range(24):
            q = k / 24 * TAU
            u, v = math.cos(q) * s, math.sin(q) * s * 0.55 * (1 - 0.35 * math.cos(q))
            pts.append((cx + u * math.cos(b) - v * math.sin(b), cy + u * math.sin(b) + v * math.cos(b)))
        pen.poly(pts)
    return spirit(pen.done(), fill=0.5)


def splinter():
    """땅에서 솟는 바위·얼음 기둥."""
    rng = random.Random(55)
    img = Image.new('L', (N * 3, N * 3), 0)
    d = ImageDraw.Draw(img)
    c = N * 1.5
    pillars = sorted([(rng.uniform(-0.7, 0.7), rng.uniform(0.07, 0.14)) for _ in range(11)], key=lambda v: -abs(v[0]))
    for x0, wd in pillars:
        H = 1.62 * (1 - 0.55 * abs(x0)) * rng.uniform(0.8, 1.05)
        lean = x0 * 0.4
        Q = lambda x, y: (c + x * c, c - y * c)
        b0, b1 = Q(x0 - wd, -0.94), Q(x0 + wd, -0.94)
        l, r = Q(x0 - wd * 0.9 + lean * 0.7, -0.94 + H * 0.72), Q(x0 + wd * 0.9 + lean * 0.7, -0.94 + H * 0.66)
        tip, mid = Q(x0 + lean, -0.94 + H), Q(x0 + wd * 0.1, -0.94)
        d.polygon([b0, l, tip, mid], fill=rng.randint(140, 185))
        d.polygon([mid, tip, r, b1], fill=rng.randint(60, 95))
        d.line([mid, tip], fill=245, width=6)
        d.line([b0, l, tip, r, b1], fill=225, width=5)
    a = np.asarray(img.resize((N, N), Image.LANCZOS)).astype(float) / 255
    return rooted(vignette(glow(a, 4, 20, 0.3, 0.35)))


# ------------------------------------------------------------------ 효과(회복·강화·금지·되감기 등)

def chain():
    """팽팽한 쇠사슬(가로). 무엇을 못 하게 묶는다."""
    pen = Pen()
    for i in range(-3, 4):
        x = i * 0.29
        if i % 2:
            pen.line([(x - 0.15, 0), (x + 0.15, 0)], 0.075)
        else:
            pen.poly([(x + math.cos(t) * 0.2, math.sin(t) * 0.13) for t in np.linspace(0, TAU, 40)])
            pen.poly([(x + math.cos(t) * 0.115, math.sin(t) * 0.055) for t in np.linspace(0, TAU, 40)], fill=0)
    x, y = grid()
    shine = 0.55 + 0.45 * sm(-0.12, 0.12, y)
    return vignette(glow(pen.done() * shine, 4, 18, 0.35, 0.35), 0.8)


def lock():
    """자물쇠."""
    return silhouette([P('M -46 -6 L 46 -6 C 54 -6 58 -2 58 6 L 58 66 C 58 74 54 78 46 78 L -46 78 C -54 78 -58 74 -58 66 L -58 6 C -58 -2 -54 -6 -46 -6 Z'),
                       lambda p: p.ring(0, 0.2, 0.42, 0.13, a0=180, a1=360), lambda p: p.line([(-0.36, 0.22), (-0.36, 0.02)], 0.13), lambda p: p.line([(0.36, 0.22), (0.36, 0.02)], 0.13)],
                      [lambda p: p.disc(0, -0.3, 0.1), P('M 0 34 L 0 56', stroke=0.06)], fill=0.5)


def rewind():
    """되감는 시계: 왼쪽으로 도는 화살표와 바늘."""
    pen = Pen()
    pen.ring(0, 0, 0.72, 0.055, a0=-50, a1=235)
    a = math.radians(50)
    tip = (math.cos(a) * 0.72, math.sin(a) * 0.72)
    pen.poly([(tip[0] - 0.2, tip[1] + 0.2), (tip[0] + 0.16, tip[1] + 0.12), (tip[0] + 0.0, tip[1] - 0.2)])
    pen.ring(0, 0, 0.5, 0.01)
    for i in range(12):
        t = i / 12 * TAU
        pen.line([(math.cos(t) * 0.5, math.sin(t) * 0.5), (math.cos(t) * (0.38 if i % 3 == 0 else 0.44), math.sin(t) * (0.38 if i % 3 == 0 else 0.44))], 0.02)
    pen.line([(0, 0), (0, 0.33)], 0.035)
    pen.line([(0, 0), (-0.2, 0.1)], 0.035)
    pen.disc(0, 0, 0.05)
    return vignette(glow(pen.done(), 5, 22, 0.6, 0.5), 0.94)


def plus():
    """회복 십자와 둘레의 작은 십자."""
    pen = Pen()
    for x, y, r in ((0, 0, 0.42), (-0.62, 0.42, 0.13), (0.6, 0.5, 0.1), (0.66, -0.36, 0.14), (-0.56, -0.52, 0.09)):
        w = r * 0.36
        pen.poly([(x - w, y + r), (x + w, y + r), (x + w, y + w), (x + r, y + w), (x + r, y - w), (x + w, y - w), (x + w, y - r), (x - w, y - r), (x - w, y - w), (x - r, y - w), (x - r, y + w), (x - w, y + w)])
    return vignette(glow(pen.done(), 7, 34, 0.6, 0.75), 0.92)


def chevron():
    """위로 치솟는 꺾쇠 세 겹(강해진다. 뒤집으면 약해진다)."""
    pen = Pen()
    for i, (y, v) in enumerate(((0.34, 255), (-0.06, 190), (-0.42, 115))):
        w, t = 0.56 - i * 0.05, 0.19
        pen.poly([(-w, y - 0.22), (0, y + 0.26), (w, y - 0.22), (w, y - 0.22 - t), (0, y + 0.26 - t * 1.2), (-w, y - 0.22 - t)], fill=v)
    x, y = grid()
    streak = noise(77, 26, 2)
    trail = np.exp(-(x / 0.5) ** 4) * sm(-0.98, 0.1, y) * (1 - sm(0.1, 0.62, y)) * sm(0.45, 0.8, streak) * 0.4
    return vignette(glow(np.clip(pen.done() + trail, 0, 1), 5, 24, 0.45, 0.5), 0.9)


def mech():
    """두 팔을 벌린 강화 외골격의 정면."""
    return silhouette([
        P('M -20 -92 L 20 -92 L 28 -74 L 22 -56 L -22 -56 L -28 -74 Z'),
        P('M -40 -52 L 40 -52 L 46 -24 L 26 14 L -26 14 L -46 -24 Z'),
        P('M -46 -58 L -84 -52 L -90 -22 L -54 -20 Z'), P('M 46 -58 L 84 -52 L 90 -22 L 54 -20 Z'),
        P('M -88 -16 L -64 -16 L -60 24 L -92 24 Z'), P('M 88 -16 L 64 -16 L 60 24 L 92 24 Z'),
        P('M -96 28 L -56 28 L -60 52 L -90 52 Z'), P('M 96 28 L 56 28 L 60 52 L 90 52 Z'),
        P('M -26 18 L 26 18 L 18 34 L -18 34 Z'),
        P('M -30 34 L -6 38 L -10 72 L -40 72 Z'), P('M 30 34 L 6 38 L 10 72 L 40 72 Z'),
        P('M -46 76 L -6 76 L -4 92 L -54 92 Z'), P('M 46 76 L 6 76 L 4 92 L 54 92 Z')],
        [P('M -16 -74 L 16 -74', stroke=0.05), lambda p: p.ring(0, 0.24, 0.13, 0.03), lambda p: p.disc(0, 0.24, 0.05),
         P('M -40 -44 L -18 -20 L -22 10', stroke=0.022), P('M 40 -44 L 18 -20 L 22 10', stroke=0.022),
         P('M -80 -44 L -60 -40', stroke=0.022), P('M 80 -44 L 60 -40', stroke=0.022)], fill=0.42)


def note():
    """이어진 음표 둘."""
    return silhouette([lambda p: p.disc(-0.42, -0.52, 0.22, ry=0.17), lambda p: p.disc(0.4, -0.38, 0.22, ry=0.17),
                       P('M -28 52 L -28 -62 L -16 -62 L -16 52 Z'), P('M 54 38 L 54 -78 L 66 -78 L 66 38 Z'), P('M -28 -66 L 66 -86 L 66 -58 L -28 -38 Z')], (), fill=0.55)


def droplet():
    """핏방울·물방울."""
    return silhouette([P('M 0 -88 C 14 -46 52 -6 52 32 C 52 64 28 86 0 86 C -28 86 -52 64 -52 32 C -52 -6 -14 -46 0 -88 Z')],
                      [P('M -30 34 C -30 52 -18 66 -4 68', stroke=0.05)], fill=0.5)


def butterfly():
    """날개를 편 나비."""
    up_, lo = 'M 5 -12 C 18 -66 58 -92 82 -78 C 98 -66 88 -26 60 -10 C 40 0 18 -2 5 0 Z', 'M 5 4 C 28 2 62 12 64 40 C 64 66 44 84 30 72 C 16 60 8 34 5 12 Z'
    veins = ['M 6 -8 L 72 -66', 'M 6 -6 L 74 -38', 'M 6 8 L 50 52', 'M 6 8 L 32 66']
    return silhouette([P(up_), P(up_, flip=True), P(lo), P(lo, flip=True), P('M 0 -34 C 8 -24 8 34 0 52 C -8 34 -8 -24 0 -34 Z'),
                       P('M 2 -32 C 6 -50 14 -60 22 -64', stroke=0.018), P('M -2 -32 C -6 -50 -14 -60 -22 -64', stroke=0.018)],
                      [*[P(v, stroke=0.02) for v in veins], *[P(v, stroke=0.02, flip=True) for v in veins]], fill=0.4)


def combo():
    """비스듬히 이어지는 카드 세 장과 화살촉(콤보로 이어진다)."""
    def slip(x):
        return f'M {x - 22} 34 L {x + 10} 34 L {x + 26} -34 L {x - 6} -34 Z'
    face = silhouette([P(slip(-58)), P(slip(-16)), P(slip(26)), P('M 58 -26 L 74 0 L 58 26', stroke=0.05), P('M 74 -26 L 90 0 L 74 26', stroke=0.05)],
                      [P(f'M {x - 9} 22 L {x + 1} -22', stroke=0.02) for x in (-54, -12, 30)], fill=0.4)
    x, y = grid()
    streak = noise(91, 3, 30)
    tail = np.exp(-(y / 0.34) ** 4) * sm(-1.0, -0.4, x) * (1 - sm(-0.4, 0.3, x)) * sm(0.5, 0.85, streak) * 0.35
    return np.clip(face * (0.55 + 0.45 * sm(-0.8, 0.3, x)) + tail, 0, 1)


def dial():
    """속도계: 눈금 있는 반원과 바늘(정해진 속도로 쓴다)."""
    pen = Pen()
    pen.ring(0, -0.12, 0.72, 0.05, a0=-20, a1=200)
    pen.ring(0, -0.12, 0.52, 0.012, a0=-20, a1=200)
    for i in range(11):
        t = math.radians(-20 + i * 22)
        r = 0.5 if i % 5 == 0 else 0.57
        pen.line([(math.cos(t) * 0.68, -0.12 + math.sin(t) * 0.68), (math.cos(t) * r, -0.12 + math.sin(t) * r)], 0.035)
    t = math.radians(52)
    pen.poly([(-0.07, -0.16), (0.05, -0.2), (math.cos(t) * 0.62, -0.12 + math.sin(t) * 0.62)])
    pen.disc(0, -0.12, 0.1)
    return vignette(glow(pen.done(), 5, 22, 0.6, 0.5), 0.94)


def fast():
    """오른쪽으로 빨라지는 겹화살과 속도선(뒤집으면 느려진다)."""
    pen = Pen()
    for x, v in ((-0.42, 80), (0.0, 130), (0.42, 185)):
        pen.poly([(x - 0.2, 0.44), (x + 0.04, 0.44), (x + 0.38, 0), (x + 0.04, -0.44), (x - 0.2, -0.44), (x + 0.12, 0)], fill=v)
    x, y = grid()
    streak = noise(92, 2, 34)
    tail = np.exp(-(y / 0.46) ** 6) * sm(-1.0, -0.5, x) * (1 - sm(-0.4, 0.4, x)) * sm(0.5, 0.85, streak) * 0.6
    return vignette(glow(np.clip(pen.done() + tail, 0, 1), 5, 24, 0.45, 0.5), 0.94)


def swap():
    """맞물려 도는 화살표 둘(판정이 바뀐다)."""
    pen = Pen()
    for turn in (0, 180):
        pen.ring(0, 0, 0.6, 0.12, a0=turn + 28, a1=turn + 158)
        a = math.radians(turn + 24)
        c, s = math.cos(a), math.sin(a)
        tx, ty = s, -c
        pen.poly([(c * 0.36, s * 0.36), (c * 0.84, s * 0.84), (c * 0.6 + tx * 0.34, s * 0.6 + ty * 0.34)])
    pen.poly([(0, 0.2), (0.16, 0), (0, -0.2), (-0.16, 0)])
    return vignette(glow(pen.done(), 5, 24, 0.5, 0.5), 0.94)


def hourglass():
    """모래시계(나중에 얻는다)."""
    return silhouette([P('M -50 -84 L 50 -84 L 50 -70 L -50 -70 Z'), P('M -50 70 L 50 70 L 50 84 L -50 84 Z'),
                       P('M -40 -68 L 40 -68 C 40 -34 12 -16 7 0 C 12 16 40 34 40 68 L -40 68 C -40 34 -12 16 -7 0 C -12 -16 -40 -34 -40 -68 Z')],
                      [P('M -26 -40 L 26 -40', stroke=0.05), P('M 0 -34 L 0 34', stroke=0.035), P('M -22 58 L 0 36 L 22 58', stroke=0.06)], fill=0.42)


def spider():
    """다리를 벌린 거미."""
    legs = ['M 10 -8 L 40 -40 L 58 -78', 'M 12 0 L 56 -20 L 88 -44', 'M 12 8 L 58 20 L 86 58', 'M 10 16 L 38 48 L 48 88']
    return silhouette([lambda p: p.disc(0, -0.28, 0.27, ry=0.34), lambda p: p.disc(0, 0.16, 0.17),
                       *[P(v, stroke=0.05) for v in legs], *[P(v, stroke=0.05, flip=True) for v in legs]],
                      [P('M 0 14 L 12 28 L 0 42 L -12 28 Z', stroke=0.03), lambda p: p.disc(-0.06, 0.22, 0.03), lambda p: p.disc(0.06, 0.22, 0.03)], fill=0.5)


def lantern():
    """은은한 등불(은연)."""
    x, y = grid()
    core = np.exp(-((x / 0.2) ** 2 + ((y + 0.06) / 0.28) ** 2))
    return np.clip(silhouette([P('M -26 -46 L 26 -46 L 34 -34 L -34 -34 Z'), P('M -32 -32 L 32 -32 C 44 -8 44 26 28 48 L -28 48 C -44 26 -44 -8 -32 -32 Z'), P('M -24 50 L 24 50 L 18 62 L -18 62 Z'),
                               lambda p: p.ring(0, 0.58, 0.13, 0.03), P('M 0 62 L 0 90', stroke=0.03)],
                              [P('M -14 -30 C -22 -4 -22 20 -12 46', stroke=0.02), P('M 14 -30 C 22 -4 22 20 12 46', stroke=0.02)], fill=0.36) + core * 0.85, 0, 1)


DRAW = {f.__name__: f for f in (
    arc, sweep, cut, thrust, claws, fangs, burst, splash, ring, crack, lines, flame, blaze, swirl, volt, lightning, ice, snowflake,
    smoke, beam, seal, dark_seal, bloom_seal, reticle, shield, barrier, moon, crescent_moon, star, star5, soundwave, staff, thorns, web,
    sword, dagger, spear, trident, arrow, scythe, bird, feather, wing, card, pan, snake, scissors, guillotine, rose, gear, taiji, eye,
    fist, foot, rabbit, cat, skull, rocket, dragon, drum, shards, petals, splinter,
    chain, lock, rewind, plus, chevron, mech, note, droplet, butterfly,
    combo, dial, fast, swap, hourglass, spider, lantern)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('names', nargs='*')
    parser.add_argument('--sheet', help='모두 모은 표를 이 파일로 저장')
    args = parser.parse_args()
    names = args.names or list(DRAW)
    tiles = []
    total = 0
    for name in names:
        a = np.nan_to_num(DRAW[name]())
        a = np.clip(a, 0, 1)
        a[a < 0.012] = 0
        image = Image.fromarray((a * 255).round().astype('uint8'), 'L')
        path = OUT / f'fx_{name}.webp'
        image.convert('RGB').save(path, 'WEBP', quality=78, method=6)
        total += path.stat().st_size
        tiles.append((name, image))
    print(f'{len(names)}장, {total / 1024:.0f}KB')
    if args.sheet:
        cell, cols = 200, 9
        rows = math.ceil(len(tiles) / cols)
        sheet = Image.new('L', (cols * cell, rows * (cell + 14)), 18)
        d = ImageDraw.Draw(sheet)
        for i, (name, image) in enumerate(tiles):
            image.thumbnail((cell - 8, cell - 8))
            x, y = i % cols * cell, i // cols * (cell + 14)
            sheet.paste(image, (x + (cell - image.width) // 2, y + (cell - image.height) // 2))
            d.text((x + 4, y + cell - 2), name, fill=220)
        sheet.save(args.sheet)


if __name__ == '__main__':
    main()
