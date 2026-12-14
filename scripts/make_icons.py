"""Generate PyTodo icon set (option D: tick + cursor) from one geometry definition.

Usage: python make_icons.py <output_dir>
"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(sys.argv[1])
GREEN = (63, 185, 80, 255)   # #3FB950
BLACK = (0, 0, 0, 255)
WHITE = (255, 255, 255, 255)

# Geometry on a 512 canvas: polylines drawn with round caps and joins.
STROKE = 52
TICK = [(118, 262), (194, 336), (318, 186)]
CURSOR = [(346, 344), (392, 344)]
# Visual centre of the mark, used when shrinking for the maskable safe zone.
CX, CY = 255, 265


def svg(scale=1.0, bg=True, color="#3FB950"):
    def tf(pts):
        return " ".join(
            f"{'M' if i == 0 else 'L'}{round(256 + (x - CX) * scale, 1)} {round(256 + (y - CY) * scale, 1) if scale != 1 else y}"
            for i, (x, y) in enumerate(pts)
        ) if scale != 1 else " ".join(f"{'M' if i == 0 else 'L'}{x} {y}" for i, (x, y) in enumerate(pts))
    sw = round(STROKE * scale, 1)
    rect = '<rect width="512" height="512" fill="#000"/>' if bg else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        f'{rect}<g fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round">'
        f'<path d="{tf(TICK)}"/><path d="{tf(CURSOR)}"/></g></svg>\n'
    )


def render(size, scale=1.0, bg=True, color=GREEN, stroke_boost=1.0):
    ss = 8  # supersample for smooth edges
    big = size * ss
    k = big / 512
    img = Image.new("RGBA", (big, big), BLACK if bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = STROKE * scale * stroke_boost * k
    for line in (TICK, CURSOR):
        pts = [((256 + (x - CX) * scale) * k, (256 + (y - CY) * scale) * k) if scale != 1 else (x * k, y * k)
               for x, y in line]
        d.line(pts, fill=color, width=round(w))
        for p in pts:  # round caps + joins
            r = w / 2
            d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=color)
    return img.resize((size, size), Image.LANCZOS)


OUT.mkdir(parents=True, exist_ok=True)
(OUT / "favicon.svg").write_text(svg(), encoding="utf-8")

for s in (192, 512):
    render(s).convert("RGB").save(OUT / f"icon-{s}.png", optimize=True)
    # Maskable: mark shrunk into the 80% safe circle so round/squircle crops never clip it.
    render(s, scale=0.78).convert("RGB").save(OUT / f"icon-maskable-{s}.png", optimize=True)

render(180).convert("RGB").save(OUT / "apple-touch-icon.png", optimize=True)

# Android notification badge: white silhouette on transparent (Android masks it to one colour).
render(96, scale=0.9, bg=False, color=WHITE).save(OUT / "badge-96.png", optimize=True)

# favicon.ico: small sizes get slightly heavier strokes so the tick survives at 16px.
ico = [render(16, stroke_boost=1.2), render(32, stroke_boost=1.1), render(48)]
ico[2].save(OUT / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)], append_images=ico[:2])

# Preview sheet for review (not shipped).
sheet = Image.new("RGB", (900, 240), (40, 40, 40))
x = 20
for im in (render(192), render(192, scale=0.78), render(96, scale=0.9, bg=False, color=WHITE), render(48), render(32), render(16)):
    sheet.paste(im, (x, 24), im if im.mode == "RGBA" else None)
    x += im.width + 24
sheet.save(OUT.parent / "icon-preview.png") if OUT.name == "out" else None
print("done")
