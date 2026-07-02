"""Generate the ovito-mcp cover image (2560x1280).

Dark canvas with an amber/orange OVITO-flavoured gradient (distinct from the teal sibling),
a particle-field + clathrate-cage wireframe motif (atoms as nodes, pentagon/hexagon cage faces),
bold monospace title with warm glow, rounded corners.
"""

import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 2560, 1280
CORNER_RADIUS = 80

# -- 1. Base canvas (near-black warm) -----------------------------------------
base = Image.new("RGBA", (W, H), (14, 11, 8, 255))  # #0e0b08


# -- 2. Color blobs (amber / orange / gold + one blue accent) -----------------
def make_blob(size, color_rgba, cx, cy, rx, ry):
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=color_rgba)
    return layer


blobs = [
    # (r, g, b, a,      cx,   cy,   rx,  ry,  blur)
    (217, 119, 6, 200, 700, 620, 740, 520, 135),    # amber, centered-left
    (234, 88, 12, 170, 1980, 260, 620, 430, 110),   # orange, top-right
    (245, 158, 11, 150, 1350, 1170, 940, 360, 100),  # gold, bottom
    (37, 99, 235, 95, 1620, 600, 480, 340, 90),     # blue accent, center-right
]
canvas = base.copy()
for r, g, b, a, cx, cy, rx, ry, blur in blobs:
    blob = make_blob((W, H), (r, g, b, a), cx, cy, rx, ry).filter(ImageFilter.GaussianBlur(radius=blur))
    canvas = Image.alpha_composite(canvas, blob)
canvas = canvas.filter(ImageFilter.GaussianBlur(radius=8))


# -- 3. Particle-field + cage-wireframe motif --------------------------------
motif = Image.new("RGBA", (W, H), (0, 0, 0, 0))
mdraw = ImageDraw.Draw(motif)
rng = np.random.default_rng(11)


def polygon(cx, cy, radius, sides, rot, color):
    pts = [(cx + radius * math.cos(rot + 2 * math.pi * k / sides),
            cy + radius * math.sin(rot + 2 * math.pi * k / sides)) for k in range(sides)]
    for k in range(sides):
        mdraw.line([pts[k], pts[(k + 1) % sides]], fill=color, width=2)
    for px, py in pts:
        mdraw.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(255, 214, 170, color[3]))


# scattered atoms (particle field — OVITO's identity)
for _ in range(240):
    px = float(rng.integers(0, W))
    py = float(rng.integers(0, H))
    rad = float(rng.uniform(2, 6))
    a = int(rng.integers(20, 70))
    mdraw.ellipse([px - rad, py - rad, px + rad, py + rad], fill=(255, 190, 120, a))

# cage faces (pentagons + hexagons)
for _ in range(22):
    cx = float(rng.integers(60, W - 60))
    cy = float(rng.integers(60, H - 60))
    radius = float(rng.integers(45, 105))
    sides = int(rng.choice([5, 6]))
    rot = float(rng.uniform(0, math.pi))
    alpha = int(rng.integers(26, 64))
    polygon(cx, cy, radius, sides, rot, (250, 200, 140, alpha))

motif = motif.filter(ImageFilter.GaussianBlur(radius=0.6))
canvas = Image.alpha_composite(canvas, motif)


# -- 4. Film grain -----------------------------------------------------------
noise = rng.integers(0, 255, (H, W), dtype=np.uint8)
grain_alpha = (noise * 0.15).astype(np.uint8)
grain = np.stack([noise, noise, noise, grain_alpha], axis=-1).astype(np.uint8)
canvas = Image.alpha_composite(canvas, Image.fromarray(grain, "RGBA"))


# -- 5. Fonts ----------------------------------------------------------------
TITLE_SIZE, SUB_SIZE, TAG_SIZE = 210, 62, 44
try:
    font_title = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", TITLE_SIZE, index=1)
    font_sub = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", SUB_SIZE, index=0)
    font_tag = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", TAG_SIZE, index=0)
except Exception:
    font_title = ImageFont.truetype("/System/Library/Fonts/Supplemental/Courier New Bold.ttf", TITLE_SIZE)
    font_sub = ImageFont.truetype("/System/Library/Fonts/Supplemental/Courier New Bold.ttf", SUB_SIZE)
    font_tag = font_sub

TITLE = "ovito-mcp"
SUB = "Headless OVITO for GROMACS/LAMMPS trajectory analysis."
TAG = "68 modifiers  •  RDF  •  cages  •  F3/F4  •  Tachyon render"


def measure(text, font):
    return ImageDraw.Draw(Image.new("RGBA", (10, 10))).textbbox((0, 0), text, font=font)


tb = measure(TITLE, font_title)
t_w, t_h = tb[2] - tb[0], tb[3] - tb[1]
sb = measure(SUB, font_sub)
s_w, s_h = sb[2] - sb[0], sb[3] - sb[1]
gb = measure(TAG, font_tag)
g_w = gb[2] - gb[0]

GAP1, GAP2 = 44, 30
total_h = t_h + GAP1 + s_h + GAP2 + (gb[3] - gb[1])
block_top = (H - total_h) // 2 - 20

title_x = (W - t_w) // 2 - tb[0]
title_y = block_top - tb[1]
sub_x = (W - s_w) // 2 - sb[0]
sub_y = title_y + t_h + GAP1
tag_x = (W - g_w) // 2 - gb[0]
tag_y = sub_y + s_h + GAP2


def text_layer(text, x, y, font, color):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((x, y), text, font=font, fill=color)
    return layer


# -- 6. Title with warm amber glow -------------------------------------------
for color, blur_r in [((251, 146, 60, 70), 20), ((253, 186, 116, 95), 10), ((254, 215, 170, 120), 4)]:
    glow = text_layer(TITLE, title_x, title_y, font_title, color).filter(ImageFilter.GaussianBlur(radius=blur_r))
    canvas = Image.alpha_composite(canvas, glow)
canvas = Image.alpha_composite(canvas, text_layer(TITLE, title_x, title_y, font_title, (255, 255, 255, 248)))

# -- 7. Subtitle + tagline ---------------------------------------------------
canvas = Image.alpha_composite(canvas, text_layer(SUB, sub_x, sub_y, font_sub, (236, 222, 208, 220)))
canvas = Image.alpha_composite(canvas, text_layer(TAG, tag_x, tag_y, font_tag, (250, 200, 140, 205)))

# -- 8. Rounded corners + polish ---------------------------------------------
mask = Image.new("L", (W, H), 0)
ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (W - 1, H - 1)], radius=CORNER_RADIUS, fill=255)
canvas.putalpha(mask)
canvas = canvas.filter(ImageFilter.GaussianBlur(radius=1))

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cover.png")
canvas.save(out, "PNG", dpi=(300, 300))
print(f"Saved: {out}  size={canvas.size} mode={canvas.mode}")
