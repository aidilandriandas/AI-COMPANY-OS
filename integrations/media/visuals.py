"""Visual adegan & thumbnail 1080×1920 yang digambar sendiri (Pillow): gradien, bentuk geometris, teks.

Semua aset orisinal (lisensi `owned-procedural`); font DejaVu ikut di repository (`assets/fonts/`,
lisensi bebas).
Area bawah dikosongkan untuk subtitle.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

WIDTH, HEIGHT = 1080, 1920
FONTS_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
FONT_BOLD = FONTS_DIR / "DejaVuSans-Bold.ttf"
FONT_REGULAR = FONTS_DIR / "DejaVuSans.ttf"

PALETTES: list[tuple[str, str, str]] = [
    ("#0f172a", "#4338ca", "#fbbf24"),
    ("#111827", "#0e7490", "#f472b6"),
    ("#1c1917", "#9a3412", "#fde68a"),
    ("#0b1324", "#166534", "#a7f3d0"),
    ("#1e1b4b", "#7e22ce", "#67e8f9"),
    ("#0c0a09", "#b91c1c", "#fef3c7"),
]


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def palette_for(seed: str) -> tuple[str, str, str]:
    return PALETTES[int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(PALETTES)]


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=font) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _background(seed: str, index: int) -> Image.Image:
    dark, mid, accent = (_rgb(c) for c in palette_for(seed))
    img = Image.new("RGB", (WIDTH, HEIGHT), dark)
    px = ImageDraw.Draw(img)
    for y in range(HEIGHT):  # gradien vertikal gelap → warna tengah → gelap
        t = y / HEIGHT
        k = 1 - abs(t - 0.45) * 1.8
        k = max(0.0, min(1.0, k))
        color = tuple(int(dark[i] + (mid[i] - dark[i]) * k) for i in range(3))
        px.line([(0, y), (WIDTH, y)], fill=color)
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    rng = int(hashlib.sha256(f"{seed}:{index}".encode()).hexdigest(), 16)
    for n in range(5):  # cincin & lingkaran dekoratif
        r = 120 + (rng >> (n * 7)) % 260
        cx = (rng >> (n * 11)) % WIDTH
        cy = 200 + (rng >> (n * 13)) % (HEIGHT - 700)
        alpha = 40 + (rng >> (n * 5)) % 50
        if n % 2:
            od.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*accent, alpha), width=10)
        else:
            od.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*accent, alpha // 3))
    overlay = overlay.filter(ImageFilter.GaussianBlur(2))
    return Image.alpha_composite(img.convert("RGBA"), overlay)


def _fit(
    draw: ImageDraw.ImageDraw, text: str, sizes: tuple[int, ...], width: int, max_lines: int
) -> tuple[int, ImageFont.FreeTypeFont, list[str]]:
    """Kecilkan huruf sampai teks muat; bila tetap kepanjangan, potong dengan elipsis (tidak diam-diam)."""
    for size in sizes:
        font = _font(FONT_BOLD, size)
        lines = _wrap(draw, text, font, width)
        if len(lines) <= max_lines:
            return size, font, lines
    lines = lines[:max_lines]
    last = lines[-1]
    while last and draw.textlength(last + "…", font=font) > width:
        last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
    lines[-1] = last + "…"
    return size, font, lines


def scene_card(
    dst: Path, *, seed: str, index: int, total: int, headline: str, footer: str, kind: str
) -> None:
    _, _, accent = palette_for(seed)
    img = _background(seed, index)
    draw = ImageDraw.Draw(img)
    badge = _font(FONT_BOLD, 44)
    label = {"hook": "TAHUKAH KAMU?", "cta": "PENUTUP", "context": "KONTEKS"}.get(kind, f"FAKTA {index - 1}")
    draw.rounded_rectangle([80, 260, 80 + draw.textlength(label, font=badge) + 60, 340], 40, fill=accent)
    draw.text((110, 272), label, font=badge, fill=(15, 23, 42))
    draw.text((WIDTH - 220, 276), f"{index:02d}/{total:02d}", font=_font(FONT_BOLD, 40), fill=(255, 255, 255))
    size, font, lines = _fit(draw, headline, (96 if len(headline) < 40 else 80, 72, 64, 56), WIDTH - 180, 5)
    y = 520
    for line in lines:
        draw.text((90 + 4, y + 4), line, font=font, fill=(0, 0, 0, 160))
        draw.text((90, y), line, font=font, fill=(255, 255, 255))
        y += int(size * 1.22)
    draw.rectangle([90, y + 30, 330, y + 44], fill=accent)
    draw.text((90, HEIGHT - 200), footer[:60], font=_font(FONT_REGULAR, 34), fill=(226, 232, 240))
    dst.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(dst, "PNG", optimize=True)


def thumbnail(dst: Path, *, seed: str, title: str, subtitle: str) -> None:
    _, _, accent = palette_for(seed)
    img = _background(seed, 0)
    draw = ImageDraw.Draw(img)
    _, font, lines = _fit(draw, title.upper(), (112,), WIDTH - 160, 6)
    y = 640
    for line in lines:
        draw.text((80 + 6, y + 6), line, font=font, fill=(0, 0, 0))
        draw.text((80, y), line, font=font, fill=accent)
        y += 136
    draw.text((80, y + 50), subtitle[:48], font=_font(FONT_BOLD, 52), fill=(255, 255, 255))
    dst.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(dst, "PNG", optimize=True)
