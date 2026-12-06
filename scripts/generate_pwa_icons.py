"""Generate crisp anti-aliased PWA app icons for XoProse in frontend/public/icons/."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ICONS_DIR = ROOT / "frontend" / "public" / "icons"

# Symmetrical 9-bar waveform heights matching XoProse's Floating Pill HUD
WAVEFORM_BARS = (0.28, 0.48, 0.68, 0.86, 1.0, 0.86, 0.68, 0.48, 0.28)


def render_xoprose_icon(size: int, *, maskable: bool = False) -> Image.Image:
    """Render XoProse's dark editorial emblem with teal accent glow and 9-bar waveform."""
    scale = 4
    canvas_px = size * scale
    img = Image.new("RGBA", (canvas_px, canvas_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if maskable:
        # Full-bleed dark slate background so Android adaptive masks never clip corners
        draw.rectangle((0, 0, canvas_px, canvas_px), fill=(15, 17, 19, 255))
        safe_pad = int(canvas_px * 0.21)
    else:
        outer_pad = int(canvas_px * 0.04)
        corner_r = int(canvas_px * 0.24)
        draw.rounded_rectangle(
            (outer_pad, outer_pad, canvas_px - outer_pad, canvas_px - outer_pad),
            radius=corner_r,
            fill=(15, 17, 19, 255),
            outline=(45, 212, 191, 90),
            width=max(2, int(canvas_px * 0.012)),
        )
        safe_pad = int(canvas_px * 0.16)

    # Inner deep-teal subtle halo capsule
    capsule_w = canvas_px - 2 * safe_pad
    capsule_h = int(capsule_w * 0.58)
    cap_x0 = (canvas_px - capsule_w) // 2
    cap_y0 = (canvas_px - capsule_h) // 2
    cap_x1 = cap_x0 + capsule_w
    cap_y1 = cap_y0 + capsule_h
    draw.rounded_rectangle(
        (cap_x0, cap_y0, cap_x1, cap_y1),
        radius=capsule_h // 2,
        fill=(20, 34, 36, 255),
        outline=(15, 118, 110, 220),
        width=max(3, int(canvas_px * 0.014)),
    )

    # 9-bar symmetrical waveform inside the capsule
    inner_w = int(capsule_w * 0.72)
    max_bar_h = int(capsule_h * 0.62)
    bar_count = len(WAVEFORM_BARS)
    bar_w = max(4, int(inner_w / (bar_count * 1.85)))
    gap = (inner_w - bar_w * bar_count) / max(1, bar_count - 1)
    start_x = (canvas_px - inner_w) / 2.0
    center_y = canvas_px / 2.0

    for idx, ratio in enumerate(WAVEFORM_BARS):
        bh = max(bar_w, int(max_bar_h * ratio))
        bx0 = int(round(start_x + idx * (bar_w + gap)))
        bx1 = bx0 + bar_w
        by0 = int(round(center_y - bh / 2))
        by1 = by0 + bh
        # Center peak bar highlighted in warm white; outer bars transition to vibrant teal
        color = (247, 244, 238, 255) if idx in (3, 4, 5) else (45, 212, 191, 255)
        draw.rounded_rectangle((bx0, by0, bx1, by1), radius=bar_w // 2, fill=color)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def write_svg_favicon(path: Path) -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" fill="none">
  <rect x="4" y="4" width="120" height="120" rx="30" fill="#0F1113" stroke="#0F766E" stroke-width="3"/>
  <rect x="18" y="34" width="92" height="60" rx="30" fill="#142224" stroke="#14B8A6" stroke-opacity="0.65" stroke-width="2"/>
  <rect x="30" y="57" width="5" height="14" rx="2.5" fill="#2DD4BF"/>
  <rect x="39" y="51" width="5" height="26" rx="2.5" fill="#2DD4BF"/>
  <rect x="48" y="46" width="5" height="36" rx="2.5" fill="#2DD4BF"/>
  <rect x="57" y="42" width="5" height="44" rx="2.5" fill="#F7F4EE"/>
  <rect x="66" y="39" width="5" height="50" rx="2.5" fill="#F7F4EE"/>
  <rect x="75" y="42" width="5" height="44" rx="2.5" fill="#F7F4EE"/>
  <rect x="84" y="46" width="5" height="36" rx="2.5" fill="#2DD4BF"/>
  <rect x="93" y="51" width="5" height="26" rx="2.5" fill="#2DD4BF"/>
</svg>
"""
    path.write_text(svg, encoding="utf-8")


def main() -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    targets = [
        ("icon-192.png", 192, False),
        ("icon-512.png", 512, False),
        ("icon-maskable-512.png", 512, True),
        ("apple-touch-icon.png", 180, True),
    ]
    for filename, px, maskable in targets:
        out_path = ICONS_DIR / filename
        render_xoprose_icon(px, maskable=maskable).save(out_path, format="PNG", optimize=True)
        print(f"Generated {out_path} ({px}x{px}, maskable={maskable})")

    svg_path = ICONS_DIR / "favicon.svg"
    write_svg_favicon(svg_path)
    print(f"Generated {svg_path}")

    ico_path = ROOT / "scripts" / "xoprose.ico"
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    render_xoprose_icon(256, maskable=False).save(ico_path, format="ICO", sizes=ico_sizes)
    print(f"Generated {ico_path}")


if __name__ == "__main__":
    main()
