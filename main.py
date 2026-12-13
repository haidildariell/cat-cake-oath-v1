#!/usr/bin/env python3
"""One Image: The Cat Is Innocent.

A solemn orange cat raises one paw in a sworn oath of innocence.
The paw is covered in pink frosting. Beside the cat sits a big
three-layer birthday cake with a giant paw print pressed into
its top and a scoop taken out of its front. No text: the joke
must read at thumbnail size.

Pure standard library. Draws flat vector shapes on a 2x
supersampled buffer, box-downsamples to 1024x1024, and writes a
PNG with a hand-rolled encoder (zlib + struct). Deterministic.
"""

import math
import os
import struct
import zlib

SIZE = 1024
SS = 2                      # supersample factor for anti-aliasing
W = SIZE * SS
H = SIZE * SS

# ---------------------------------------------------------------- palette
TEAL_TOP = (16, 68, 78)
TEAL_BOT = (30, 116, 118)
TEAL_DECO = (24, 92, 98)
WOOD_TOP = (146, 92, 54)
WOOD_BOT = (110, 66, 38)
WOOD_LINE = (92, 54, 32)
CLOTH = (246, 232, 204)
CLOTH_EDGE = (232, 210, 172)
OUTLINE = (66, 38, 26)
CAT = (244, 150, 52)
CAT_DARK = (214, 112, 30)
CAT_LIGHT = (252, 178, 92)
CREAM = (255, 240, 214)
INNER_EAR = (250, 170, 170)
NOSE = (240, 110, 140)
FROST = (250, 120, 170)
FROST_DARK = (206, 62, 118)
FROST_LIGHT = (255, 170, 205)
CAKE_PINK = (248, 168, 196)
CAKE_CREAM = (255, 238, 210)
CAKE_CHOCO = (170, 104, 66)
CAKE_INSIDE = (104, 60, 38)
ICING = (255, 252, 246)
PLATE = (240, 244, 248)
PLATE_SHADE = (196, 208, 220)
SHADOW = (40, 26, 18)
HAT_BLUE = (52, 130, 220)
HAT_YELLOW = (252, 206, 64)
FLAME = (255, 176, 48)
FLAME_CORE = (255, 232, 140)
WHITE = (255, 255, 255)

buf = bytearray(W * H * 3)


# ---------------------------------------------------------------- helpers
def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def blend_px(x, y, color, alpha):
    """Alpha-blend one supersampled pixel."""
    if alpha <= 0.0 or x < 0 or y < 0 or x >= W or y >= H:
        return
    i = (y * W + x) * 3
    if alpha >= 1.0:
        buf[i] = color[0]
        buf[i + 1] = color[1]
        buf[i + 2] = color[2]
    else:
        inv = 1.0 - alpha
        buf[i] = int(buf[i] * inv + color[0] * alpha)
        buf[i + 1] = int(buf[i + 1] * inv + color[1] * alpha)
        buf[i + 2] = int(buf[i + 2] * inv + color[2] * alpha)


def span(y, x0, x1, color, alpha=1.0):
    """Fill a horizontal run on supersampled row y (inclusive)."""
    if y < 0 or y >= H:
        return
    x0 = clamp(int(round(x0)), 0, W - 1)
    x1 = clamp(int(round(x1)), 0, W - 1)
    if x1 < x0:
        return
    if alpha >= 1.0:
        row = bytes(color) * (x1 - x0 + 1)
        i = (y * W + x0) * 3
        buf[i:i + len(row)] = row
    else:
        for x in range(x0, x1 + 1):
            blend_px(x, y, color, alpha)


def vgradient(y0, y1, top, bot):
    """Vertical gradient band across the full width (scene coords)."""
    sy0 = int(y0 * SS)
    sy1 = int(y1 * SS)
    for sy in range(sy0, min(sy1, H)):
        t = (sy - sy0) / max(1, (sy1 - sy0 - 1))
        c = tuple(int(top[k] + (bot[k] - top[k]) * t) for k in range(3))
        span(sy, 0, W - 1, c)


def ellipse(cx, cy, rx, ry, color, alpha=1.0, rot=0.0):
    """Filled ellipse in scene coords; rot in radians."""
    if rot == 0.0:
        sy0 = int((cy - ry) * SS)
        sy1 = int((cy + ry) * SS)
        for sy in range(max(0, sy0), min(H, sy1 + 1)):
            dy = (sy / SS - cy) / ry
            if dy * dy >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - dy * dy)
            span(sy, (cx - dx) * SS, (cx + dx) * SS, color, alpha)
        return
    cosr = math.cos(rot)
    sinr = math.sin(rot)
    reach = math.sqrt(rx * rx + ry * ry)
    x0 = int((cx - reach) * SS)
    x1 = int((cx + reach) * SS)
    y0 = int((cy - reach) * SS)
    y1 = int((cy + reach) * SS)
    for sy in range(max(0, y0), min(H, y1 + 1)):
        py = sy / SS - cy
        for sx in range(max(0, x0), min(W, x1 + 1)):
            px = sx / SS - cx
            u = (px * cosr + py * sinr) / rx
            v = (-px * sinr + py * cosr) / ry
            d = u * u + v * v
            if d < 1.0:
                edge = clamp((1.0 - math.sqrt(d)) * min(rx, ry) * SS, 0.0, 1.0)
                blend_px(sx, sy, color, alpha * edge)


def circle(cx, cy, r, color, alpha=1.0):
    ellipse(cx, cy, r, r, color, alpha)


def rounded_rect(x0, y0, x1, y1, rad, color, alpha=1.0):
    sy0 = int(y0 * SS)
    sy1 = int(y1 * SS)
    for sy in range(max(0, sy0), min(H, sy1 + 1)):
        py = sy / SS
        inset = 0.0
        if py < y0 + rad:
            d = (y0 + rad - py) / rad
            inset = rad - rad * math.sqrt(max(0.0, 1.0 - d * d))
        elif py > y1 - rad:
            d = (py - (y1 - rad)) / rad
            inset = rad - rad * math.sqrt(max(0.0, 1.0 - d * d))
        span(sy, (x0 + inset) * SS, (x1 - inset) * SS, color, alpha)


def polygon(points, color, alpha=1.0):
    """Scanline polygon fill, points in scene coords."""
    ys = [p[1] for p in points]
    sy0 = int(min(ys) * SS)
    sy1 = int(max(ys) * SS)
    n = len(points)
    for sy in range(max(0, sy0), min(H, sy1 + 1)):
        py = sy / SS + 0.5 / SS
        nodes = []
        for i in range(n):
            ax, ay = points[i]
            bx, by = points[(i + 1) % n]
            if (ay <= py < by) or (by <= py < ay):
                t = (py - ay) / (by - ay)
                nodes.append(ax + t * (bx - ax))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            span(sy, nodes[i] * SS, nodes[i + 1] * SS, color, alpha)


def capsule(x0, y0, x1, y1, rad, color, alpha=1.0):
    """Thick round-capped segment in scene coords."""
    minx = int((min(x0, x1) - rad - 1) * SS)
    maxx = int((max(x0, x1) + rad + 1) * SS)
    miny = int((min(y0, y1) - rad - 1) * SS)
    maxy = int((max(y0, y1) + rad + 1) * SS)
    dx = x1 - x0
    dy = y1 - y0
    length2 = dx * dx + dy * dy or 1.0
    for sy in range(max(0, miny), min(H, maxy + 1)):
        py = sy / SS
        for sx in range(max(0, minx), min(W, maxx + 1)):
            px = sx / SS
            t = clamp(((px - x0) * dx + (py - y0) * dy) / length2, 0.0, 1.0)
            qx = x0 + t * dx
            qy = y0 + t * dy
            dist = math.hypot(px - qx, py - qy)
            if dist < rad:
                edge = clamp((rad - dist) * SS, 0.0, 1.0)
                blend_px(sx, sy, color, alpha * edge)


def polyline(points, rad, color, alpha=1.0):
    for i in range(len(points) - 1):
        capsule(points[i][0], points[i][1],
                 points[i + 1][0], points[i + 1][1], rad, color, alpha)


def arc(cx, cy, rx, ry, a0, a1, rad, color, alpha=1.0, steps=24):
    pts = []
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    polyline(pts, rad, color, alpha)


def blob(cx, cy, r, color, seed=0):
    """Irregular frosting blob: cluster of overlapping circles."""
    circle(cx, cy, r, color)
    for i in range(6):
        a = seed + i * 1.047
        rr = r * (0.55 + 0.18 * math.sin(seed * 3.1 + i * 2.3))
        circle(cx + rr * math.cos(a), cy + rr * math.sin(a) * 0.85,
               r * 0.52, color)


# ---------------------------------------------------------------- scene
def draw_room():
    vgradient(0, 706, TEAL_TOP, TEAL_BOT)
    # soft deco circles on the wall
    for (cx, cy, r) in ((90, 150, 70), (950, 110, 84), (880, 300, 46),
                        (70, 420, 52), (520, 90, 40)):
        circle(cx, cy, r, TEAL_DECO, alpha=0.55)
    # party bunting across the top
    cols = [FROST, HAT_YELLOW, HAT_BLUE, CAKE_PINK, (120, 220, 170)]
    for strand, sag in ((26, 66), (74, 52)):
        prev = None
        for i in range(13):
            x = -20 + i * 88
            y = strand + sag * math.sin(math.pi * (i % 6) / 6.0) \
                if i % 6 else strand
            if prev is not None:
                capsule(prev[0], prev[1], x, y, 2.2, (240, 240, 230), 0.8)
                mx = (prev[0] + x) / 2
                my = (prev[1] + y) / 2
                polygon([(prev[0] + 8, prev[1] + 2), (x - 8, y + 2),
                         (mx, my + 44)], cols[i % len(cols)])
            prev = (x, y)
    # table
    vgradient(700, SIZE, WOOD_TOP, WOOD_BOT)
    for y in (760, 836, 916):
        rounded_rect(0, y, SIZE, y + 5, 2, WOOD_LINE, alpha=0.5)
    # tablecloth: wide rounded runner across the table
    rounded_rect(36, 742, 988, 962, 46, CLOTH_EDGE)
    rounded_rect(48, 734, 976, 950, 42, CLOTH)
    rounded_rect(84, 758, 940, 926, 34, (250, 240, 218))
    for x in range(96, 950, 54):
        circle(x, 946, 13, CLOTH_EDGE)


def draw_cake():
    # contact shadow + plate
    ellipse(770, 852, 248, 40, SHADOW, alpha=0.30)
    ellipse(770, 838, 238, 44, PLATE_SHADE)
    ellipse(770, 830, 238, 44, PLATE)
    ellipse(770, 828, 196, 33, (228, 236, 244))

    # three layers, outline first then fill
    layers = [
        (588, 692, 952, 832, CAKE_CHOCO),
        (608, 592, 932, 706, CAKE_PINK),
        (628, 498, 912, 606, CAKE_CREAM),
    ]
    for (x0, y0, x1, y1, col) in layers:
        rounded_rect(x0 - 4, y0 - 2, x1 + 4, y1 + 4, 26, OUTLINE)
        rounded_rect(x0, y0, x1, y1, 24, col)
        # two-tone side shading
        rounded_rect(x1 - 74, y0 + 8, x1 - 6, y1 - 8, 20,
                     tuple(int(c * 0.88) for c in col), alpha=0.65)
        rounded_rect(x0 + 8, y0 + 8, x0 + 44, y1 - 8, 16,
                     tuple(min(255, int(c * 1.07)) for c in col), alpha=0.7)

    # scoop gouged out of the front-left of the middle layer:
    # dark cake interior ringed by torn pink frosting
    circle(646, 656, 58, FROST_DARK)
    circle(646, 656, 52, FROST)
    circle(646, 656, 44, CAKE_INSIDE)
    circle(630, 640, 26, (140, 88, 56))
    circle(662, 672, 18, (122, 74, 46))
    for (cx, cy, r) in ((622, 668, 6), (652, 634, 5), (668, 656, 6),
                        (638, 684, 5)):
        circle(cx, cy, r, (92, 54, 34))
    blob(600, 612, 16, FROST, seed=1.1)
    blob(596, 700, 14, FROST, seed=2.9)
    circle(610, 724, 12, CAKE_INSIDE)
    circle(668, 730, 9, CAKE_INSIDE)

    # icing drips along each layer top edge
    for (x0, x1, y, col) in ((636, 904, 508, ICING),
                             (616, 924, 602, FROST_LIGHT),
                             (596, 944, 702, ICING)):
        rounded_rect(x0, y - 12, x1, y + 8, 9, col)
        x = x0 + 16
        k = 0
        while x < x1 - 8:
            drip = 16 + 13 * abs(math.sin(k * 2.7 + y))
            ellipse(x, y + drip * 0.55, 11, drip * 0.62, col)
            x += 34
            k += 1

    # sprinkles on the pink layer (deterministic scatter)
    sprinkle_cols = [HAT_BLUE, HAT_YELLOW, (90, 200, 140),
                     FROST_DARK, WHITE]
    seed = 7
    for i in range(46):
        seed = (seed * 1103515245 + 12345) % 2147483648
        sx = 640 + (seed % 262)
        seed = (seed * 1103515245 + 12345) % 2147483648
        sy = 636 + (seed % 52)
        a = (seed % 628) / 100.0
        capsule(sx, sy, sx + 13 * math.cos(a), sy + 13 * math.sin(a),
                3.4, sprinkle_cols[i % len(sprinkle_cols)])

    # top surface with the giant paw print pressed in
    ellipse(770, 500, 146, 46, OUTLINE)
    ellipse(770, 496, 142, 44, ICING)
    ellipse(770, 494, 128, 37, (255, 246, 232))
    # main pad, pressed toward the front edge of the top
    ellipse(772, 514, 60, 22, FROST_DARK)
    ellipse(772, 511, 52, 18, FROST)
    # four toes fanning above the pad
    for (tx, ty, trx, try_) in ((696, 494, 18, 12), (740, 484, 20, 13),
                                (788, 484, 20, 13), (832, 494, 18, 12)):
        ellipse(tx, ty, trx, try_, FROST_DARK)
        ellipse(tx, ty - 2, trx - 4, try_ - 4, FROST)
    # frosting smear trailing off the print toward the cat
    blob(648, 512, 17, FROST, seed=1.3)
    blob(622, 526, 12, FROST, seed=2.6)

    # candles: two straight, one leaning
    for (cx, lean) in ((676, 0), (770, 0), (862, 16)):
        top_x = cx + lean
        polygon([(cx - 11, 486), (cx + 11, 486),
                 (top_x + 11, 404), (top_x - 11, 404)], HAT_BLUE)
        for s in range(4):
            yy = 472 - s * 19
            xx = cx + lean * (486 - yy) / 82.0
            capsule(xx - 10, yy, xx + 10, yy - 8, 4.5, WHITE)
        capsule(top_x, 404, top_x, 392, 2.6, OUTLINE)
        ellipse(top_x, 372, 13, 22, FLAME)
        ellipse(top_x, 378, 7, 13, FLAME_CORE)


def draw_cat():
    # contact shadow
    ellipse(372, 884, 236, 42, SHADOW, alpha=0.30)

    # tail curling smoothly around the left side, frosting tip
    tail_pts = [(248, 792), (196, 830), (146, 842), (110, 822),
                (96, 782), (104, 738), (132, 708), (168, 696)]
    polyline(tail_pts, 33, OUTLINE)
    polyline(tail_pts, 28, CAT)
    for (tx, ty) in ((150, 838), (108, 796), (112, 742)):
        capsule(tx - 15, ty + 13, tx + 17, ty - 13, 8, CAT_DARK)
    blob(172, 694, 21, FROST, seed=0.7)

    # sitting body
    ellipse(372, 672, 196, 222, OUTLINE)
    ellipse(372, 668, 190, 216, CAT)
    ellipse(300, 640, 74, 150, CAT_LIGHT, alpha=0.55)
    # haunches
    ellipse(214, 806, 84, 76, OUTLINE)
    ellipse(214, 802, 78, 70, CAT)
    ellipse(530, 806, 84, 76, OUTLINE)
    ellipse(530, 802, 78, 70, CAT)
    # belly
    ellipse(372, 716, 112, 142, CREAM)
    # body stripes
    for (sx, sy, a) in ((222, 600, 0.5), (212, 664, 0.3),
                        (522, 600, -0.5), (532, 664, -0.3)):
        ellipse(sx, sy, 34, 12, CAT_DARK, rot=a)
    # front feet on the cloth
    for fx in (292, 452):
        ellipse(fx, 876, 56, 30, OUTLINE)
        ellipse(fx, 872, 50, 26, CAT)
        for toe in (-20, 0, 20):
            capsule(fx + toe, 856, fx + toe, 872, 3.2, OUTLINE)

    # raised oath arm: thick, near-vertical, beside the head
    capsule(498, 630, 572, 316, 54, OUTLINE)
    capsule(498, 630, 572, 316, 47, CAT)
    capsule(524, 536, 552, 438, 13, CAT_DARK, alpha=0.8)
    capsule(512, 470, 534, 398, 11, CAT_DARK, alpha=0.7)
    # the paw itself stays readable: orange paw, toes up,
    # pink frosting plastered over its top half
    ellipse(584, 256, 66, 76, OUTLINE)
    ellipse(584, 252, 59, 69, CAT)
    for toe in (-30, -10, 10, 30):
        capsule(584 + toe, 196, 584 + toe, 222, 3.4, OUTLINE)
    blob(584, 230, 43, FROST, seed=0.4)
    blob(548, 256, 27, FROST, seed=1.9)
    blob(620, 250, 25, FROST_LIGHT, seed=3.4)
    circle(568, 212, 12, FROST_LIGHT)
    # frosting drips running down the paw + falling drops
    ellipse(560, 330, 13, 36, FROST)
    ellipse(604, 338, 11, 30, FROST)
    circle(560, 372, 10, FROST)
    circle(642, 356, 9, FROST)
    ellipse(642, 340, 7, 13, FROST)
    circle(526, 408, 8, FROST)

    # paw pressed to the chest in solemn innocence
    capsule(300, 640, 344, 596, 38, OUTLINE)
    capsule(300, 640, 344, 596, 32, CAT)
    ellipse(352, 588, 44, 40, OUTLINE)
    ellipse(352, 585, 38, 34, CAT_LIGHT)
    for toe in (-16, 0, 16):
        capsule(352 + toe, 562, 352 + toe, 578, 3.0, OUTLINE)

    # ears
    polygon([(228, 300), (196, 132), (330, 206)], OUTLINE)
    polygon([(234, 288), (210, 152), (318, 210)], CAT)
    polygon([(240, 262), (226, 182), (296, 216)], INNER_EAR)
    polygon([(516, 300), (548, 132), (414, 206)], OUTLINE)
    polygon([(510, 288), (534, 152), (426, 210)], CAT)
    polygon([(504, 262), (518, 182), (448, 216)], INNER_EAR)

    # party hat tilted on the left ear
    polygon([(196, 196), (296, 238), (212, 62)], OUTLINE)
    polygon([(204, 192), (288, 230), (216, 78)], HAT_BLUE)
    capsule(222, 140, 262, 176, 9, HAT_YELLOW)
    capsule(232, 104, 250, 132, 8, HAT_YELLOW)
    circle(212, 60, 24, OUTLINE)
    circle(212, 58, 20, HAT_YELLOW)
    circle(204, 50, 7, (255, 240, 180))

    # head
    ellipse(372, 392, 192, 178, OUTLINE)
    ellipse(372, 388, 186, 172, CAT)
    ellipse(300, 330, 80, 96, CAT_LIGHT, alpha=0.5)
    # forehead stripes
    for (sx, sy) in ((322, 248), (372, 238), (422, 248)):
        capsule(sx, sy - 22, sx, sy + 24, 9, CAT_DARK)
    # cheek stripes
    for (sx, sy, a) in ((206, 420, 0.35), (212, 466, 0.2),
                        (538, 420, -0.35), (532, 466, -0.2)):
        ellipse(sx, sy, 30, 10, CAT_DARK, rot=a)
    # muzzle
    ellipse(372, 478, 104, 68, CREAM)
    ellipse(322, 466, 52, 42, CREAM)
    ellipse(422, 466, 52, 42, CREAM)
    # eyes shut tight in saintly calm: two serene downward arcs
    arc(292, 392, 46, 34, math.radians(18), math.radians(162), 8,
        OUTLINE)
    arc(452, 392, 46, 34, math.radians(18), math.radians(162), 8,
        OUTLINE)
    # raised innocent brows
    arc(292, 338, 40, 26, math.radians(200), math.radians(340), 6,
        CAT_DARK)
    arc(452, 338, 40, 26, math.radians(200), math.radians(340), 6,
        CAT_DARK)
    # nose + small flat mouth of total innocence
    polygon([(352, 452), (392, 452), (372, 474)], NOSE)
    capsule(372, 474, 372, 490, 4, OUTLINE)
    capsule(348, 498, 396, 498, 5, OUTLINE)
    # blush of virtue
    ellipse(248, 472, 30, 17, FROST_LIGHT, alpha=0.65)
    ellipse(496, 472, 30, 17, FROST_LIGHT, alpha=0.65)
    # whiskers
    for side in (-1, 1):
        for i, dy in enumerate((-16, 4, 24)):
            x0 = 372 + side * 78
            capsule(x0, 470 + dy, x0 + side * 128, 458 + dy * 1.7,
                    3.4, WHITE, alpha=0.92)


def draw_clues():
    # frosting blobs trailing across the cloth from cake to cat
    blob(566, 856, 20, FROST, seed=2.2)
    blob(612, 896, 14, FROST, seed=4.1)
    blob(520, 902, 11, FROST_LIGHT, seed=5.0)
    # tiny pink paw print on the cloth
    ellipse(660, 920, 24, 15, FROST_DARK, alpha=0.85)
    for (tx, ty) in ((634, 902), (652, 894), (672, 894), (688, 902)):
        ellipse(tx, ty, 8, 10, FROST_DARK, alpha=0.85)


# ---------------------------------------------------------------- output
def downsample():
    """Box-downsample the supersampled buffer to SIZE x SIZE RGB rows."""
    rows = []
    stride = W * 3
    for y in range(SIZE):
        top = (2 * y) * stride
        bot = top + stride
        row = bytearray(SIZE * 3)
        for x in range(SIZE):
            i = top + x * 6
            j = bot + x * 6
            o = x * 3
            row[o] = (buf[i] + buf[i + 3] + buf[j] + buf[j + 3]) >> 2
            row[o + 1] = (buf[i + 1] + buf[i + 4] +
                          buf[j + 1] + buf[j + 4]) >> 2
            row[o + 2] = (buf[i + 2] + buf[i + 5] +
                          buf[j + 2] + buf[j + 5]) >> 2
        rows.append(bytes(row))
    return rows


def encode_png(rows):
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(raw, 9)) +
            chunk(b"IEND", b""))


def main():
    draw_room()
    draw_cake()
    draw_cat()
    draw_clues()
    png = encode_png(downsample())
    # Grader output first; local copy is best-effort only.
    try:
        os.makedirs("/output", exist_ok=True)
        with open("/output/entry.png", "wb") as fh:
            fh.write(png)
    except OSError:
        pass
    try:
        with open("entry.png", "wb") as fh:
            fh.write(png)
    except OSError:
        pass


if __name__ == "__main__":
    main()
