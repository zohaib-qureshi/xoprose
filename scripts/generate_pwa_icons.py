"""Generate crisp anti-aliased PWA, favicon, and Windows .ico icons matching XoProseLogo3D."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.brand_icon import render_brand_pil_image  # noqa: E402

ICONS_DIR = ROOT / "frontend" / "public" / "icons"


def write_svg_favicon(path: Path) -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" fill="none">
  <defs>
    <linearGradient id="xo-bg" x1="14" y1="8" x2="106" y2="112" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#19736C"/>
      <stop offset="55%" stop-color="#11534F"/>
      <stop offset="100%" stop-color="#093330"/>
    </linearGradient>
    <linearGradient id="xo-rim" x1="10" y1="6" x2="110" y2="114" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="rgba(255,252,245,0.55)"/>
      <stop offset="48%" stop-color="rgba(255,255,255,0.12)"/>
      <stop offset="100%" stop-color="rgba(6,28,26,0.5)"/>
    </linearGradient>
    <radialGradient id="xo-ambient" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="rgba(153,246,228,0.22)"/>
      <stop offset="100%" stop-color="transparent"/>
    </radialGradient>
    <linearGradient id="xo-arc-under" x1="31" y1="35" x2="92" y2="84" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#99F6E4"/>
      <stop offset="32%" stop-color="#2DD4BF"/>
      <stop offset="48%" stop-color="#0B4F4A"/>
      <stop offset="68%" stop-color="#2DD4BF"/>
      <stop offset="100%" stop-color="#5EEAD4"/>
    </linearGradient>
    <linearGradient id="xo-ribbon" x1="25" y1="83" x2="95" y2="37" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#CCFBF1"/>
      <stop offset="48%" stop-color="#FFFFFF"/>
      <stop offset="100%" stop-color="#F0FDFA"/>
    </linearGradient>
  </defs>
  <rect x="4" y="6.5" width="112" height="112" rx="32" fill="#062220"/>
  <rect x="4" y="4" width="112" height="112" rx="32" fill="url(#xo-bg)" stroke="url(#xo-rim)" stroke-width="2.2"/>
  <circle cx="60" cy="60" r="42" fill="url(#xo-ambient)"/>
  <path d="M31 35 C42 26, 61 31, 69 49 C76 66, 85 77, 92 84" stroke="url(#xo-arc-under)" stroke-width="12.5" stroke-linecap="round"/>
  <path d="M25 83 C36 93, 52 84, 60 61 C68 38, 84 27, 95 37" stroke="url(#xo-ribbon)" stroke-width="13.5" stroke-linecap="round"/>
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
        render_brand_pil_image(px, maskable=maskable).save(out_path, format="PNG", optimize=True)
        print(f"Generated {out_path} ({px}x{px}, maskable={maskable})")

    svg_path = ICONS_DIR / "favicon.svg"
    write_svg_favicon(svg_path)
    print(f"Generated {svg_path}")

    ico_path = ROOT / "scripts" / "xoprose.ico"
    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    ico_frames = [render_brand_pil_image(s, maskable=False) for s in ico_sizes]
    ico_frames[-1].save(
        ico_path,
        format="ICO",
        sizes=[(s, s) for s in ico_sizes],
        append_images=ico_frames[:-1],
    )
    print(f"Generated {ico_path}")


if __name__ == "__main__":
    main()
