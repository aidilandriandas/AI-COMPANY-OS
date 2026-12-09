"""Gambar Open Graph 1200×630 yang digambar sendiri (Pillow) — aset orisinal, lisensi `owned-procedural`."""

from __future__ import annotations

import hashlib
from io import BytesIO

from PIL import Image, ImageDraw

from integrations.media.visuals import FONT_BOLD, FONT_REGULAR, _font, _rgb, _wrap, palette_for

WIDTH, HEIGHT = 1200, 630


def render(title: str, subtitle: str, *, seed: str) -> bytes:
    """PNG deterministik (seed + teks sama → byte sama)."""
    dark, mid, accent = (_rgb(c) for c in palette_for(seed))
    img = Image.new("RGB", (WIDTH, HEIGHT), dark)
    draw = ImageDraw.Draw(img)
    for x in range(WIDTH):  # gradien horizontal gelap → warna tengah
        t = x / WIDTH
        draw.line(
            [(x, 0), (x, HEIGHT)], fill=tuple(int(dark[i] + (mid[i] - dark[i]) * t * 0.8) for i in range(3))
        )
    rng = int(hashlib.sha256(seed.encode()).hexdigest(), 16)
    for n in range(3):
        r = 90 + (rng >> (n * 9)) % 160
        cx = WIDTH - 120 - (rng >> (n * 7)) % 360
        cy = 80 + (rng >> (n * 5)) % (HEIGHT - 160)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=accent, width=6)
    draw.rectangle([60, 70, 200, 82], fill=accent)
    size = 68
    while True:
        font = _font(FONT_BOLD, size)
        lines = _wrap(draw, title, font, WIDTH - 220)
        if len(lines) <= 3 or size <= 40:
            break
        size -= 6
    lines = lines[:3]
    y = 120
    for line in lines:
        draw.text((60, y), line, font=font, fill=(255, 255, 255))
        y += int(size * 1.2)
    if subtitle:
        small = _font(FONT_REGULAR, 32)
        for line in _wrap(draw, subtitle, small, WIDTH - 220)[:2]:
            y += 8
            draw.text((60, y), line, font=small, fill=accent)
            y += 40
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
