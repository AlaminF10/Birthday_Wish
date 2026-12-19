"""
Make a Wish - an interactive birthday surprise, made with pygame.

    pip install pygame numpy
    python make_a_wish.py

Controls
    ENTER / click      start
    hold SPACE / mouse make your wish (blow out the candles)
    R                  restart
    F                  toggle fullscreen
    ESC                quit
"""

import math
import random
import sys

import numpy as np
import pygame


# Constants & palette

W, H = 800, 1200
FPS = 60

IVORY = (246, 237, 217)
CHAMPAGNE = (236, 208, 140)
GOLD = (214, 178, 96)
NAVY = (24, 34, 96)
FROST = (252, 248, 238)

CW, CH = 560, 540               # cake surface size
CAKE_X = (W - CW) // 2          # screen x of cake surface (centres cake)
CAKE_Y = 330                    # final screen y of cake surface
N_CANDLES = 9

SPARK_COLORS = [
    (255, 208, 110),  # gold
    (255, 244, 225),  # white
    (255, 170, 150),  # rose
    (170, 205, 255),  # blue
    (255, 150, 60),   # amber
    (245, 222, 160),  # champagne
]
CONFETTI_COLORS = [GOLD, CHAMPAGNE, IVORY, (255, 255, 255), (190, 150, 70), (250, 230, 170)]


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def clamp(v, a=0.0, b=1.0):
    return a if v < a else b if v > b else v


def lerp(a, b, t):
    return a + (b - a) * t


def smooth(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def ease_out_cubic(t):
    t = clamp(t)
    return 1 - (1 - t) ** 3


def ease_out_back(t, s=1.6):
    t = clamp(t) - 1.0
    return 1 + t * t * ((s + 1) * t + s)


def approach(cur, target, rate, dt):
    return cur + (target - cur) * (1.0 - math.exp(-rate * dt))


def window(t, a, b, c, d):
    """0 before a, ramps to 1 at b, holds until c, back to 0 at d."""
    if t < a or t > d:
        return 0.0
    if t < b:
        return smooth((t - a) / (b - a))
    if t <= c:
        return 1.0
    return 1.0 - smooth((t - c) / (d - c))


def surf_rgba(arr):
    arr = np.ascontiguousarray(np.clip(arr, 0, 255).astype(np.uint8))
    h, w = arr.shape[:2]
    return pygame.image.frombuffer(arr.tobytes(), (w, h), "RGBA").convert_alpha()


def surf_rgb(arr):
    arr = np.ascontiguousarray(np.clip(arr, 0, 255).astype(np.uint8))
    h, w = arr.shape[:2]
    return pygame.image.frombuffer(arr.tobytes(), (w, h), "RGB").convert()


def shade(nx):
    """Cylinder shading across x in [-1, 1] (light from the upper left)."""
    nx = np.clip(nx, -1, 1)
    lam = np.sqrt(1 - nx * nx)
    s = 0.58 + 0.40 * lam - 0.10 * nx
    s += 0.14 * np.exp(-((nx + 0.45) / 0.16) ** 2)      # soft specular streak
    return s


def font(size, bold=False, italic=False):
    names = "georgia,palatinolinotype,bookantiqua,timesnewroman,dejavuserif,liberationserif,serif"
    return pygame.font.SysFont(names, size, bold=bold, italic=italic)


# Pre-rendered art

class Glow:
    """Additive radial glow, cached at a few intensity levels."""

    def __init__(self, radius, color, sharp=2.2, levels=24):
        r = radius
        yy, xx = np.mgrid[-r:r, -r:r].astype(np.float32) + 0.5
        d = np.sqrt(xx * xx + yy * yy) / r
        f = np.clip(1 - d, 0, 1) ** sharp
        self.base = f[..., None] * np.array(color, np.float32)
        self.r = r
        self.levels = levels
        self.cache = {}

    def draw(self, target, x, y, k=1.0):
        i = int(round(clamp(k) * (self.levels - 1)))
        if i <= 0:
            return
        if i not in self.cache:
            self.cache[i] = surf_rgb(self.base * (i / (self.levels - 1)))
        target.blit(self.cache[i], (int(x - self.r), int(y - self.r)), special_flags=pygame.BLEND_ADD)


def radial_bg(c0, c1, cx, cy, radius, power=1.3):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt((xx - cx) ** 2 + ((yy - cy) * 0.85) ** 2) / radius
    t = (np.clip(d, 0, 1) ** power)[..., None]
    rgb = np.array(c0, np.float32) * (1 - t) + np.array(c1, np.float32) * t
    rgb += np.random.default_rng(3).normal(0, 1.2, rgb.shape[:2])[..., None]   # dither
    return surf_rgb(rgb)


def make_spotlight():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    hw = 40 + 0.36 * yy
    cone = np.exp(-((xx - W / 2) / hw) ** 2 * 2.2)
    ang = np.arctan2(xx - W / 2, yy + 80)
    rays = 0.8 + 0.2 * np.sin(ang * 46) * np.sin(ang * 17 + 1.3)
    fall = np.clip(1 - yy / 1050, 0, 1) ** 0.8
    a = cone * rays * fall * 120
    a += 55 * np.exp(-((xx - W / 2) / 320) ** 2 - ((yy - 560) / 230) ** 2)
    rgba = np.zeros((H, W, 4), np.float32)
    rgba[..., :3] = (215, 205, 255)
    rgba[..., 3] = a
    return surf_rgba(rgba)


def make_reveal_glow():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - W / 2) / 430) ** 2 + ((yy - 560) / 560) ** 2)
    a = np.exp(-(d / 0.62) ** 2) * 215
    rgba = np.zeros((H, W, 4), np.float32)
    rgba[..., 0] = 236
    rgba[..., 1] = 206 + 14 * np.clip(1 - d, 0, 1)
    rgba[..., 2] = 210
    rgba[..., 3] = a
    return surf_rgba(rgba)


def make_shadow(w, h, strength=170):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = ((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2
    rgba = np.zeros((h, w, 4), np.float32)
    rgba[..., 3] = np.exp(-d * 2.6) * strength
    return surf_rgba(rgba)


def make_puff(size=64, color=(150, 150, 162)):
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    d = np.sqrt((xx - size / 2) ** 2 + (yy - size / 2) ** 2) / (size / 2)
    rgba = np.zeros((size, size, 4), np.float32)
    rgba[..., :3] = color
    rgba[..., 3] = np.exp(-(d * 1.9) ** 2) * 255
    return surf_rgba(rgba)


def make_cake():
    """Two-tier cake on a gold plate.  Returns (surface, dark_overlay, candle_bases)."""
    S = 2                                    # draw at 2x, then downscale for anti-aliasing
    w, h = CW * S, CH * S
    rgba = np.zeros((h, w, 4), np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx = w / 2
    rng = np.random.default_rng(11)
    noise = rng.normal(0, 1, (h, w)).astype(np.float32)[..., None]
    cols = np.arange(w, dtype=np.float32)

    def cylinder(rx, ry, yt, yb, side_col, top_col, drip=False, band=None):
        rx, ry, yt, yb = rx * S, ry * S, yt * S, yb * S
        nx = (xx - cx) / rx
        sq = np.sqrt(np.clip(1 - nx * nx, 0, 1))
        body = (np.abs(nx) <= 1) & (yy >= yt) & (yy <= yb + ry * sq)
        sh = shade(nx)[..., None]
        vt = np.clip((yy - yt) / (yb - yt), 0, 1)[..., None]
        side = np.array(side_col, np.float32) * sh * (1.0 - 0.14 * vt)
        rel = yy - (yt + ry * sq)                 # depth below the top rim, following the curve
        if drip:
            d = np.full(w, 7.0 * S, np.float32)
            for _ in range(int(rx / S / 7)):
                c = rng.uniform(cx - rx, cx + rx)
                L = rng.uniform(10, 34) * S
                wd = rng.uniform(5, 9) * S
                bump = 7 * S + L * np.sqrt(np.clip(1 - ((cols - c) / wd) ** 2, 0, 1))
                d = np.maximum(d, bump)
            dm = (rel < d[None, :])[..., None]
            frost = np.array(FROST, np.float32) * sh * 1.04
            side = np.where(dm, frost, side)
        if band:
            b0, b1, bcol = band
            bm = ((rel >= b0 * S) & (rel <= b1 * S))[..., None]
            bv = np.clip((rel - b0 * S) / ((b1 - b0) * S), 0, 1)[..., None]
            bshade = 0.85 + 0.3 * np.exp(-((bv - 0.3) / 0.25) ** 2)
            side = np.where(bm, np.array(bcol, np.float32) * sh * bshade, side)
            edge = ((np.abs(rel - b0 * S) < 1.5 * S) | (np.abs(rel - b1 * S) < 1.5 * S))[..., None]
            side = np.where(edge, np.array(GOLD, np.float32) * sh, side)
        side = side + noise * 2.5
        rgba[body, :3] = side[body]
        rgba[body, 3] = 255
        top = ((xx - cx) / rx) ** 2 + ((yy - yt) / ry) ** 2 <= 1
        ty = (yy - yt) / ry
        tcol = np.array(top_col, np.float32) * (0.95 - 0.05 * nx[..., None] + 0.03 * ty[..., None])
        tcol = tcol + noise * 2
        rgba[top, :3] = tcol[top]
        rgba[top, 3] = 255
        return rx, ry, yt, yb

    # plate, bottom tier, top tier (back to front)
    cylinder(268, 50, 468, 482, (170, 128, 52), (226, 190, 110))
    brx, bry, byt, byb = cylinder(222, 46, 330, 458, IVORY, FROST, drip=True, band=(74, 100, NAVY))
    trx, try_, tyt, tyb = cylinder(148, 33, 212, 330, IVORY, FROST, drip=True)

    surf = surf_rgba(rgba)

    # pearls along the visible front rims, dots on the ribbon
    def pearls(rx, ry, yc, r, n, col=(236, 232, 226)):
        for i in range(n + 1):
            a = -math.pi / 2 + math.pi * i / n
            x = cx + rx * math.sin(a) * 0.985
            y = yc + ry * math.cos(a)
            pygame.draw.circle(surf, (150, 145, 140), (x, y + r * 0.4), r)
            pygame.draw.circle(surf, col, (x, y), r)
            pygame.draw.circle(surf, (255, 255, 255), (x - r * 0.35, y - r * 0.35), max(1, r * 0.35))

    pearls(brx, bry, byt, 4.2 * S, 46)
    pearls(trx, try_, tyb + 2 * S, 4.0 * S, 34)
    pearls(brx * 0.99, bry, byt + 87 * S, 1.6 * S, 60, (250, 250, 255))        # ribbon dots
    pearls(trx, try_, tyt, 3.0 * S, 30)

    # a few silver sugar dots on the frosting
    for _ in range(140):
        a = random.uniform(-1.4, 1.4)
        depth = random.uniform(6, 60) * S
        tier = random.random() < 0.5
        rx, ry, yt = (brx, bry, byt) if tier else (trx, try_, tyt)
        x = cx + rx * math.sin(a) * random.uniform(0.85, 0.98)
        y = yt + ry * math.cos(a) + depth
        pygame.draw.circle(surf, (205, 200, 190), (x, y), random.uniform(0.8, 1.6) * S)

    surf = pygame.transform.smoothscale(surf, (CW, CH))

    # darkening overlay: stronger toward the bottom (candles light the top)
    alpha = pygame.surfarray.array_alpha(surf).T.astype(np.float32)
    ty = np.linspace(0, 1, CH, dtype=np.float32)[:, None]
    dark = np.zeros((CH, CW, 4), np.float32)
    dark[..., :3] = (4, 3, 8)
    dark[..., 3] = alpha * (0.45 + 0.55 * ty)
    dark_surf = surf_rgba(dark)

    # candle bases on the top tier
    tcx, tcy, crx, cry = CW / 2, 212, 148 * 0.64, 33 * 0.64
    bases = []
    for k in range(N_CANDLES - 1):
        a = k * 2 * math.pi / (N_CANDLES - 1) + 0.25
        bases.append((tcx + crx * math.cos(a), tcy + cry * math.sin(a)))
    bases.append((tcx + 4, tcy - 2))
    return surf, dark_surf, bases


def make_candle(h, navy, w=10):
    arr = np.zeros((h + 8, w, 4), np.float32)
    xs = np.arange(w, dtype=np.float32)
    nx = (xs - (w - 1) / 2) / (w / 2)
    sh = shade(nx)
    y = np.arange(h, dtype=np.float32)[:, None]
    stripe = (((y + xs[None, :] * 1.1) // 6) % 2 == 0)[..., None]
    a, b = (np.array(NAVY), np.array((40, 54, 130))) if navy else (np.array(IVORY), np.array((226, 210, 175)))
    col = np.where(stripe, a, b) * sh[None, :, None]
    arr[8:, :, :3] = col
    arr[8:, :, 3] = 255
    arr[1:9, w // 2 - 1:w // 2 + 1, :] = (40, 30, 25, 255)        # wick
    return surf_rgba(arr)


def make_balloon(color, rx=40, ry=50):
    S = 2
    w, h = (2 * rx + 6) * S, (2 * ry + 16) * S
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w / 2, (ry + 3) * S
    nx = (xx - cx) / (rx * S)
    ny = (yy - cy) / (ry * S)
    ny = np.where(ny > 0, ny * 1.1, ny)
    d2 = nx * nx + ny * ny
    inside = d2 <= 1
    lam = np.sqrt(np.clip(1 - d2, 0, 1))
    spec = np.exp(-(((nx + 0.38) ** 2 + (ny + 0.42) ** 2) / 0.03))
    rgb = np.array(color, np.float32) * (0.55 + 0.5 * lam)[..., None] + 255 * spec[..., None] * 0.8
    rgba = np.zeros((h, w, 4), np.float32)
    rgba[..., :3] = rgb
    rgba[..., 3] = np.where(inside, 120 + 80 * (1 - lam) + 60 * spec, 0)
    s = surf_rgba(rgba)
    kx, ky = cx, cy + ry * S / 1.1
    pygame.draw.polygon(s, color, [(kx, ky - 2), (kx - 5 * S, ky + 8 * S), (kx + 5 * S, ky + 8 * S)])
    return pygame.transform.smoothscale(s, (w // S, h // S))


def gold_text(fnt, text, spacing=0, shadow=True,
              stops=((255, 242, 196), (236, 196, 108), (170, 120, 46))):
    glyphs = [fnt.render(ch, True, (255, 255, 255)) for ch in text] if spacing else [fnt.render(text, True, (255, 255, 255))]
    tw = sum(g.get_width() for g in glyphs) + spacing * (len(glyphs) - 1)
    th = fnt.get_height()
    mask = pygame.Surface((tw, th), pygame.SRCALPHA)
    x = 0
    for g in glyphs:
        mask.blit(g, (x, 0))
        x += g.get_width() + spacing
    t = np.linspace(0, 1, th, dtype=np.float32)[:, None]
    c0, c1, c2 = (np.array(c, np.float32) for c in stops)
    col = np.where(t < 0.5, c0 * (1 - t * 2) + c1 * (t * 2), c1 * (2 - t * 2) + c2 * (t * 2 - 1))
    col = col + 40 * np.exp(-((t - 0.42) / 0.05) ** 2)            # bright band
    grad = np.zeros((th, tw, 4), np.float32)
    grad[..., :3] = col[:, None, :]
    grad[..., 3] = 255
    gs = surf_rgba(grad)
    gs.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    pad = 8
    out = pygame.Surface((tw + pad * 2, th + pad * 2), pygame.SRCALPHA)
    if shadow:
        sh = mask.copy()
        sh.fill((12, 8, 4, 150), special_flags=pygame.BLEND_RGBA_MULT)
        out.blit(sh, (pad + 2, pad + 5))
    out.blit(gs, (pad, pad))
    return out


def plain_text(fnt, text, color, spacing=0):
    if not spacing:
        return fnt.render(text, True, color)
    glyphs = [fnt.render(ch, True, color) for ch in text]
    tw = sum(g.get_width() for g in glyphs) + spacing * (len(glyphs) - 1)
    s = pygame.Surface((tw, fnt.get_height()), pygame.SRCALPHA)
    x = 0
    for g in glyphs:
        s.blit(g, (x, 0))
        x += g.get_width() + spacing
    return s


def blit_center(dst, surf, x, y, alpha=1.0, scale=1.0):
    if alpha <= 0.003 or scale <= 0.01:
        return
    if abs(scale - 1.0) > 0.002:
        surf = pygame.transform.smoothscale(surf, (max(1, int(surf.get_width() * scale)),
                                                   max(1, int(surf.get_height() * scale))))
    surf.set_alpha(int(255 * clamp(alpha)))
    dst.blit(surf, surf.get_rect(center=(int(x), int(y))))
    surf.set_alpha(255)


# The show

class Candle:
    def __init__(self, bx, by, h, navy):
        self.bx, self.by, self.h = bx, by, h
        self.sprite = make_candle(h, navy)
        self.flame = 0.0
        self.lit = False
        self.out = False
        self.ph = random.uniform(0, 100)


class App:
    def __init__(self, canvas):
        self.canvas = canvas
        self.bg_blue = radial_bg((34, 52, 140), (4, 6, 24), W / 2, 430, 760)
        self.bg_dark = radial_bg((24, 22, 44), (2, 2, 6), W / 2, 600, 760)
        self.bg_party = radial_bg((46, 38, 82), (4, 4, 12), W / 2, 600, 780)
        self.spot = make_spotlight()
        self.reveal_glow = make_reveal_glow()
        self.shadow = make_shadow(640, 110)
        self.puff = make_puff()
        self.cake, self.cake_dark, self.bases = make_cake()
        self.balloons_art = [make_balloon(c) for c in
                             [(210, 214, 230), (236, 208, 140), (240, 180, 170), (230, 225, 215)]]
        self.flame_glow = Glow(70, (255, 150, 60), 1.8)
        self.cake_glow = Glow(300, (110, 70, 28), 1.6)
        self.dot_glow = Glow(26, (255, 210, 120), 2.0)
        self.fx = pygame.Surface((W, H)).convert()
        self.darkness = pygame.Surface((W, H)).convert()
        self.darkness.fill((0, 0, 0))

        f_title = font(76, bold=True)
        f_sub = font(30, italic=True)
        f_small = font(26, italic=True)
        f_hint = font(20)
        f_count = font(230, bold=True)
        self.t_title = gold_text(f_title, "MAKE A WISH", spacing=10)
        self.t_sub = plain_text(f_sub, "an interactive birthday surprise", (220, 214, 200))
        self.t_enter = plain_text(f_small, "Press ENTER to begin", (230, 224, 210))
        self.t_someone = plain_text(f_sub, "Someone special is celebrating today...", (236, 230, 214))
        self.t_hold = plain_text(f_small, "Press and hold SPACE to make your wish", (200, 194, 180))
        self.t_keep = plain_text(f_small, "Keep holding...", (236, 222, 190))
        self.t_count = {n: plain_text(f_count, str(n), (190, 186, 196)) for n in (3, 2, 1)}
        self.t_made = gold_text(font(70, bold=True), "WISH MADE.", spacing=6)
        self.t_begin = plain_text(f_sub, "Now let the beautiful things begin.", (250, 244, 236))
        self.t_tag = plain_text(font(34, italic=True), "May every little wish find its way to you.", (246, 238, 220))
        self.t_replay = plain_text(f_small, "Press R to replay", (220, 214, 200))
        self.t_hint = plain_text(f_hint, "R  restart        F  fullscreen        ESC  exit", (120, 116, 130), spacing=1)

        size = 118
        while True:
            fh = font(size, bold=True)
            if fh.size("BIRTHDAY!")[0] + 8 * 9 < 740:
                break
            size -= 4
        self.letters = []
        idx = 0
        for word, cy in (("HAPPY", 935), ("BIRTHDAY!", 1035)):
            sp = 8
            total = fh.size(word)[0] + sp * (len(word) - 1)
            x0 = W / 2 - total / 2
            for i, ch in enumerate(word):
                cxl = x0 + fh.size(word[:i])[0] + sp * i + fh.size(ch)[0] / 2
                self.letters.append((gold_text(fh, ch), cxl, cy, idx))
                idx += 1

        rng = random.Random(5)
        self.stars = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(0.3, 1.0),
                       rng.uniform(0.5, 2.5), rng.uniform(0, 6.3), rng.random() < 0.15) for _ in range(170)]
        self.reset()

    # state
    def reset(self):
        self.state, self.st, self.t = "title", 0.0, 0.0
        heights = [56, 62, 52, 66, 58, 54, 64, 60, 68]
        self.candles = [Candle(bx, by, heights[i], i % 2 == 0) for i, (bx, by) in enumerate(self.bases)]
        self.draw_order = sorted(self.candles, key=lambda c: c.by)
        self.light_order = sorted(self.candles, key=lambda c: c.bx)
        self.cake_y = H + 60
        self.hold = 0.0
        self.holding = False
        self.prompt_a = 0.0
        self.keep_a = 0.0
        self.mix_dark = 0.0
        self.mix_party = 0.0
        self.cake_dim = 0.0
        self.dark = 0.0
        self.reveal = 0.0
        self.sparks, self.rockets, self.confetti, self.balloons, self.smoke = [], [], [], [], []
        self.next_fw = 0.0
        self.next_balloon = 1.5

    def go(self, state):
        self.state, self.st = state, 0.0
        if state == "celebrate":
            for _ in range(220):
                self.add_confetti(random.uniform(-H * 0.6, 0))
            for x in (220, 580, 400):
                self.launch(x, random.uniform(220, 380))

    def press_start(self):
        if self.state == "title" and self.st > 0.4:
            self.go("intro")

    # particles
    def burst(self, x, y, n, color, speed=(80, 300), life=(1.0, 1.9), size=2, gravity=90):
        for _ in range(n):
            a = random.uniform(0, math.tau)
            v = random.uniform(*speed) * (0.6 + 0.4 * random.random())
            lf = random.uniform(*life)
            col = color if random.random() < 0.8 else (255, 248, 230)
            self.sparks.append([x, y, math.cos(a) * v, math.sin(a) * v, lf, lf, col, size,
                                random.random() < 0.35, gravity])

    def launch(self, x, ty):
        self.rockets.append([x, H + 10, random.uniform(-25, 25), -random.uniform(780, 900), ty,
                             random.choice(SPARK_COLORS)])

    def add_confetti(self, y=None):
        self.confetti.append([random.uniform(-20, W + 20), -20 if y is None else y,
                              random.uniform(-20, 20), random.uniform(70, 170),
                              random.uniform(0, math.tau), random.uniform(-4, 4),
                              random.uniform(0, math.tau), random.uniform(4, 9),
                              random.choice(CONFETTI_COLORS), random.uniform(0.6, 1.8)])

    def add_smoke(self, x, y):
        self.smoke.append([x + random.uniform(-2, 2), y, random.uniform(-10, 10), -random.uniform(35, 60),
                           random.uniform(6, 10), 0.0, random.uniform(1.8, 3.0)])

    # update
    def update(self, dt):
        self.t += dt
        self.st += dt
        s, st = self.state, self.st

        if s == "intro":
            self.cake_y = lerp(H + 60, CAKE_Y, ease_out_back(st / 1.7, 1.1))
            for i, c in enumerate(self.light_order):
                if st > 2.6 + i * 0.22 and not c.lit:
                    c.lit = True
                    self.burst(CAKE_X + c.bx, self.cake_y + c.by - c.h - 6, 14, (255, 200, 110),
                               speed=(30, 110), life=(0.3, 0.7), size=1, gravity=60)
            if st > 2.6 + N_CANDLES * 0.22 + 0.9:
                self.go("countdown")
        elif s == "countdown":
            if st > 3.15:
                self.go("wish")
        elif s == "wish":
            if self.holding:
                self.hold = min(1.0, self.hold + dt / 2.4)
            else:
                self.hold = max(0.0, self.hold - dt * 0.7)
            if self.hold >= 1.0:
                self.go("blow")
        elif s == "blow":
            for i, c in enumerate(self.light_order):
                if st > 0.15 + i * 0.07 and not c.out:
                    c.out = True
            if st > 2.8:
                self.go("reveal")
        elif s == "reveal":
            if st > 3.6:
                self.go("celebrate")
        elif s == "celebrate":
            self.next_fw -= dt
            if self.next_fw <= 0:
                self.launch(random.uniform(140, W - 140), random.uniform(170, 470))
                self.next_fw = random.uniform(0.45, 1.1)
            for _ in range(np.random.poisson(70 * dt)):
                if len(self.confetti) < 520:
                    self.add_confetti()
            self.next_balloon -= dt
            if self.next_balloon <= 0:
                self.balloons.append([random.uniform(90, W - 90), H + 80, -random.uniform(70, 110),
                                      random.uniform(0, 6.3), random.choice(self.balloons_art)])
                self.next_balloon = random.uniform(2.0, 3.6)

        # scene mixes
        dark_states = ("countdown", "wish", "blow", "reveal")
        self.mix_dark = approach(self.mix_dark, 1.0 if s in dark_states else 0.0, 2.0, dt)
        self.mix_party = approach(self.mix_party, 1.0 if s == "celebrate" else 0.0, 1.5, dt)
        dim_t = {"countdown": 0.6, "wish": 0.6, "blow": 0.9}.get(s, 0.0)
        self.cake_dim = approach(self.cake_dim, dim_t, 2.5, dt)
        self.dark = approach(self.dark, 0.9 if (s == "blow" and st > 0.5) else 0.0, 3.0 if s == "blow" else 2.2, dt)
        rv = 1.0 if (s == "reveal" and st > 0.2) else 0.0
        self.reveal = approach(self.reveal, rv, 1.6 if rv else 1.2, dt)
        self.prompt_a = approach(self.prompt_a, 1.0 if (s == "wish" and not self.holding and self.hold < 0.02
                                                         and st > 0.3) else 0.0, 6, dt)
        self.keep_a = approach(self.keep_a, 1.0 if (s == "wish" and self.hold > 0.01) else 0.0, 6, dt)

        # candles
        for c in self.candles:
            target = 1.0 if (c.lit and not c.out) else 0.0
            c.flame = approach(c.flame, target, 7.0 if target else 16.0, dt)
            if c.out and s in ("blow", "reveal", "celebrate") and random.random() < (14 if s == "blow" else 2.5) * dt:
                self.add_smoke(CAKE_X + c.bx, self.cake_y + c.by - c.h - 4)

        # fireworks
        for r in self.rockets[:]:
            r[0] += r[2] * dt
            r[1] += r[3] * dt
            r[3] += 420 * dt
            self.sparks.append([r[0], r[1], random.uniform(-15, 15), random.uniform(20, 60), 0.4, 0.4,
                                (255, 200, 140), 1, False, 40])
            if r[1] <= r[4] or r[3] > -120:
                self.rockets.remove(r)
                self.burst(r[0], r[1], random.randint(110, 150), r[5])
        keep = []
        for p in self.sparks:
            p[4] -= dt
            if p[4] <= 0:
                continue
            drag = math.exp(-1.6 * dt)
            p[2] *= drag
            p[3] = p[3] * drag + p[9] * dt
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            keep.append(p)
        self.sparks = keep

        # confetti
        keep = []
        for c in self.confetti:
            c[6] += c[9] * 4 * dt
            c[4] += c[5] * dt
            c[0] += (c[2] + math.sin(self.t * 1.5 + c[6]) * 25) * dt
            c[1] += c[3] * dt
            if c[1] < H + 30:
                keep.append(c)
        self.confetti = keep

        # balloons
        for b in self.balloons:
            b[1] += b[2] * dt
        self.balloons = [b for b in self.balloons if b[1] > -260]

        # smoke
        keep = []
        for p in self.smoke:
            p[5] += dt
            if p[5] < p[6]:
                p[0] += (p[2] + math.sin(p[5] * 3 + p[1] * 0.05) * 12) * dt
                p[1] += p[3] * dt
                p[4] += 14 * dt
                keep.append(p)
        self.smoke = keep

    # draw
    def draw_flame(self, scr, c, x, y):
        f = c.flame
        if f < 0.02:
            return
        t = self.t
        flick = 1 + 0.09 * math.sin(t * 13 + c.ph) + 0.05 * math.sin(t * 29 + c.ph * 2) + random.uniform(-0.03, 0.03)
        lean = 1.6 * math.sin(t * 2.3 + c.ph)
        if self.state == "wish":
            lean += -14 * self.hold * (0.8 + 0.2 * math.sin(t * 17 + c.ph))
            flick *= 1 - 0.35 * self.hold
        fh = 26 * f * flick
        fw = 5.2 * f

        def shape(k, dy=0.0):
            pts_l, pts_r = [], []
            n = 12
            for i in range(n + 1):
                u = i / n
                hw = fw * k * 2 * math.sqrt(max(0.0, u * (1 - u))) * (1 - u) ** 0.35
                yy = y + 3 - fh * k * u - dy
                xx = x + lean * k * u * u
                pts_l.append((xx - hw, yy))
                pts_r.append((xx + hw, yy))
            return pts_l + pts_r[::-1]

        pygame.draw.polygon(scr, (255, 150, 50), shape(1.0))
        pygame.draw.polygon(scr, (255, 214, 120), shape(0.72))
        pygame.draw.polygon(scr, (255, 250, 228), shape(0.42))
        pygame.draw.polygon(scr, (90, 120, 255), shape(0.18, -1))

    def draw(self):
        scr = self.canvas
        s, st, t = self.state, self.st, self.t

        # background
        scr.blit(self.bg_blue, (0, 0))
        if self.mix_dark > 0.003:
            self.bg_dark.set_alpha(int(255 * self.mix_dark))
            scr.blit(self.bg_dark, (0, 0))
        if self.mix_party > 0.003:
            self.bg_party.set_alpha(int(255 * self.mix_party))
            scr.blit(self.bg_party, (0, 0))

        # stars
        vis = 1.0 - 0.6 * self.mix_party
        for (x, y, b, sp, ph, big) in self.stars:
            k = b * (0.45 + 0.55 * math.sin(t * sp + ph) ** 2) * vis
            c = int(200 * k)
            pygame.draw.circle(scr, (c, c, min(255, c + 20)), (int(x), int(y)), 2 if big else 1)

        if self.reveal > 0.003:
            self.reveal_glow.set_alpha(int(255 * self.reveal))
            scr.blit(self.reveal_glow, (0, 0))
        if self.mix_party > 0.003:
            self.spot.set_alpha(int(255 * self.mix_party * (0.85 + 0.15 * math.sin(t * 1.3))))
            scr.blit(self.spot, (0, 0))

        # fireworks (behind the cake)
        if self.sparks:
            fx = self.fx
            fx.fill((0, 0, 0))
            for p in self.sparks:
                k = (p[4] / p[5]) ** 1.3
                if p[8] and random.random() < 0.35:
                    continue
                col = (int(p[6][0] * k), int(p[6][1] * k), int(p[6][2] * k))
                pygame.draw.line(fx, col, (p[0] - p[2] * 0.06, p[1] - p[3] * 0.06), (p[0], p[1]), p[7] + 1)
                if p[7] > 1 and k > 0.5:
                    pygame.draw.circle(fx, col, (int(p[0]), int(p[1])), 2)
            for r in self.rockets:
                self.dot_glow.draw(fx, r[0], r[1], 0.6)
            scr.blit(fx, (0, 0), special_flags=pygame.BLEND_ADD)

        # balloons
        for b in self.balloons:
            sway = math.sin(t * 1.2 + b[3]) * 14
            bx, by = b[0] + sway, b[1]
            art = b[4]
            scr.blit(art, (bx - art.get_width() / 2, by - art.get_height() / 2))
            pts = [(bx + math.sin(t * 2 + b[3] + i * 0.35) * 4, by + art.get_height() / 2 - 4 + i * 9) for i in range(14)]
            pygame.draw.aalines(scr, (190, 190, 205), False, pts)

        # cake
        if self.cake_y < H + 50:
            cy = self.cake_y
            blit_center(scr, self.shadow, W / 2, cy + 495, 0.9)
            scr.blit(self.cake, (CAKE_X, cy))
            if self.cake_dim > 0.003:
                self.cake_dark.set_alpha(int(255 * self.cake_dim))
                scr.blit(self.cake_dark, (CAKE_X, cy))
            for c in self.draw_order:
                x, y = CAKE_X + c.bx, cy + c.by
                spr = c.sprite
                scr.blit(spr, (x - spr.get_width() / 2, y - spr.get_height() + 3))
                self.draw_flame(scr, c, x, y - c.h - 3)
            total = sum(c.flame for c in self.candles) / N_CANDLES
            if total > 0.01:
                flick = 0.92 + 0.08 * math.sin(t * 7)
                self.cake_glow.draw(scr, W / 2, cy + 170, total * 0.9 * flick)
                for c in self.candles:
                    self.flame_glow.draw(scr, CAKE_X + c.bx, cy + c.by - c.h - 12, c.flame * 0.55 * flick)

        # darkness after the candles go out
        if self.dark > 0.003:
            self.darkness.set_alpha(int(255 * self.dark))
            scr.blit(self.darkness, (0, 0))

        # smoke
        for p in self.smoke:
            life = p[5] / p[6]
            a = (1 - life) * min(1.0, p[5] * 6) * 0.16
            size = int(p[4] * 2)
            spr = pygame.transform.smoothscale(self.puff, (size, size))
            spr.set_alpha(int(255 * a))
            scr.blit(spr, (p[0] - size / 2, p[1] - size / 2))

        # text
        if s == "title":
            blit_center(scr, self.t_title, W / 2, 460, window(st, 0.2, 1.4, 99, 100))
            blit_center(scr, self.t_sub, W / 2, 540, window(st, 1.0, 2.0, 99, 100))
            if st > 2.0:
                blit_center(scr, self.t_enter, W / 2, 650, smooth((st - 2.0) / 0.6) * (0.55 + 0.45 * math.sin(t * 2.4)))
        elif s == "intro":
            blit_center(scr, self.t_title, W / 2, 460, 1 - smooth(st / 0.6))
            blit_center(scr, self.t_sub, W / 2, 540, 1 - smooth(st / 0.6))
            blit_center(scr, self.t_someone, W / 2, 230, window(st, 1.2, 1.9, 4.3, 5.0))
        elif s == "countdown":
            n = 3 - min(2, int(st))
            lt = st - int(st)
            a = window(lt, 0.0, 0.15, 0.65, 0.98) * 0.75
            blit_center(scr, self.t_count[n], W / 2, 330, a, 1.4 - 0.4 * ease_out_cubic(lt / 0.45))
        if self.prompt_a > 0.003:
            blit_center(scr, self.t_hold, W / 2, 1010, self.prompt_a * (0.6 + 0.4 * math.sin(t * 2.4)))
        if self.keep_a > 0.003:
            blit_center(scr, self.t_keep, W / 2, 1000, self.keep_a)
            bw, by = 300, 1050
            x0 = W / 2 - bw / 2
            pygame.draw.line(scr, (70, 62, 46), (x0, by), (x0 + bw, by), 2)
            xe = x0 + bw * self.hold
            if self.hold > 0.005:
                pygame.draw.line(scr, (236, 200, 120), (x0, by), (xe, by), 3)
            self.dot_glow.draw(scr, xe, by, self.keep_a)
            pygame.draw.circle(scr, (255, 240, 200), (int(xe), by), 3)
        if s == "reveal" or (s == "celebrate" and st < 1.0):
            out = smooth(st / 0.8) if s == "celebrate" else 0.0
            a1 = window(st, 0.5, 1.4, 99, 100) if s == "reveal" else 1.0
            a2 = window(st, 1.2, 2.1, 99, 100) if s == "reveal" else 1.0
            blit_center(scr, self.t_made, W / 2, 230, a1 * (1 - out), 1.0 + 0.04 * (1 - ease_out_cubic(st / 1.4)))
            blit_center(scr, self.t_begin, W / 2, 300, a2 * (1 - out))
        if s == "celebrate":
            for (surf, x, y, i) in self.letters:
                lt = (st - 0.9 - 0.07 * i) / 0.55
                if lt > 0:
                    bob = math.sin(t * 2 + i * 0.5) * 3 * smooth(lt - 1)
                    blit_center(scr, surf, x, y + bob, clamp(lt * 3), ease_out_back(lt, 2.0))
            blit_center(scr, self.t_tag, W / 2, 1115, smooth((st - 2.2) / 0.9))
            if st > 7:
                blit_center(scr, self.t_replay, W / 2, 1165, smooth((st - 7) / 0.8) * (0.5 + 0.4 * math.sin(t * 2.4)))

        # confetti (in front of everything)
        for c in self.confetti:
            x, y, ang, flip, sz, col = c[0], c[1], c[4], c[6], c[7], c[8]
            wk = abs(math.cos(flip))
            k = 0.55 + 0.45 * wk
            hw, hh = sz * 0.5, sz * 0.5 * (0.25 + 0.75 * wk)
            ca, sa = math.cos(ang), math.sin(ang)
            pts = [(x + ca * dx - sa * dy, y + sa * dx + ca * dy)
                   for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]
            pygame.draw.polygon(scr, (int(col[0] * k), int(col[1] * k), int(col[2] * k)), pts)

        if s in ("reveal", "celebrate") or (s == "wish" and self.hold == 0 and st > 1.5):
            blit_center(scr, self.t_hint, W / 2, H - 22, 0.8)


# Main loop

def main():
    pygame.init()
    pygame.display.set_caption("Make a Wish")
    try:
        dh = pygame.display.get_desktop_sizes()[0][1]
    except Exception:
        dh = 1080
    scale = min(1.0, (dh - 100) / H)
    win_size = (int(W * scale), int(H * scale))
    win = pygame.display.set_mode(win_size)
    fullscreen = False
    canvas = pygame.Surface((W, H)).convert()
    app = App(canvas)
    clock = pygame.time.Clock()

    while True:
        dt = min(clock.tick(FPS) / 1000.0, 1 / 20)
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                pygame.quit()
                sys.exit()
            if e.type == pygame.KEYDOWN:
                if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    app.press_start()
                elif e.key == pygame.K_SPACE:
                    app.holding = True
                elif e.key == pygame.K_r:
                    app.reset()
                elif e.key == pygame.K_f:
                    fullscreen = not fullscreen
                    win = pygame.display.set_mode((0, 0), pygame.FULLSCREEN) if fullscreen else pygame.display.set_mode(win_size)
            elif e.type == pygame.KEYUP and e.key == pygame.K_SPACE:
                app.holding = False
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                app.press_start()
                app.holding = True
            elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
                app.holding = False

        app.update(dt)
        app.draw()

        ww, wh = win.get_size()
        k = min(ww / W, wh / H)
        size = (int(W * k), int(H * k))
        win.fill((0, 0, 0))
        if size == (W, H):
            win.blit(canvas, ((ww - W) // 2, 0))
        else:
            win.blit(pygame.transform.smoothscale(canvas, size), ((ww - size[0]) // 2, (wh - size[1]) // 2))
        pygame.display.flip()


if __name__ == "__main__":
    main()
