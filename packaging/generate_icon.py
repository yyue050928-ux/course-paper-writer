"""Generate the Blue-Violet-Pink-White Course Paper Writer desktop icon (.png & .ico)."""

from __future__ import annotations

from pathlib import Path


def generate_icons(output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    png_path = output_dir / "icon.png"
    ico_path = output_dir / "icon.ico"

    import numpy as np
    from PIL import Image, ImageDraw

    size = 512
    # Smooth diagonal aurora gradient: Glacial Blue (#5B8DEF) -> Velvet Violet (#8B7CF6) -> Silk Pink (#EC8AB8)
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / (size - 1)
    t = np.clip(0.55 * x + 0.45 * y, 0.0, 1.0)

    c0 = np.array([91, 141, 239], dtype=np.float32)
    c1 = np.array([139, 124, 246], dtype=np.float32)
    c2 = np.array([236, 138, 184], dtype=np.float32)

    rgb = np.zeros((size, size, 3), dtype=np.float32)
    low = t <= 0.5
    s_low = (t[low] / 0.5)[:, None]
    rgb[low] = c0 * (1.0 - s_low) + c1 * s_low
    s_high = ((t[~low] - 0.5) / 0.5)[:, None]
    rgb[~low] = c1 * (1.0 - s_high) + c2 * s_high

    # Soft pearl sheen radial highlight at top-left
    dist = np.sqrt((x - 0.25) ** 2 + (y - 0.20) ** 2)
    sheen = np.clip(1.0 - dist / 0.65, 0.0, 1.0) ** 2 * 0.28
    rgb = np.clip(rgb * (1.0 - sheen[..., None]) + 255.0 * sheen[..., None], 0, 255)

    base = Image.fromarray(rgb.astype(np.uint8), mode="RGB").convert("RGBA")

    # Rounded squircle mask
    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    pad = 24
    mask_draw.rounded_rectangle((pad, pad, size - pad, size - pad), radius=112, fill=255)
    base.putalpha(mask)

    draw = ImageDraw.Draw(base)

    # Subtle inner glass rim
    draw.rounded_rectangle(
        (pad + 6, pad + 6, size - pad - 6, size - pad - 6),
        radius=106,
        outline=(255, 255, 255, 105),
        width=4,
    )

    # Minimalist academic cap (mortarboard) + sparkle emblem in crisp pearl white
    cap_top = [(256, 138), (396, 206), (256, 274), (116, 206)]
    draw.polygon(cap_top, fill=(255, 255, 255, 245))

    # Cap base arc / ribbon
    draw.rounded_rectangle((176, 254, 336, 330), radius=26, fill=(255, 255, 255, 215))
    # Carve slight crescent smile at bottom-top overlap via subtle violet tint
    draw.polygon([(176, 252), (256, 290), (336, 252), (336, 232), (176, 232)], fill=(139, 124, 246, 0))

    # Re-draw crisp cap diamond on top for razor-sharp edge
    draw.polygon(cap_top, fill=(255, 255, 255, 252))

    # Tassel line + pearl drop on right side
    draw.line([(374, 218), (374, 316)], fill=(255, 255, 255, 240), width=11)
    draw.ellipse((359, 308, 389, 344), fill=(255, 242, 248, 250))

    # Minimal four-point AI sparkle star at lower-left
    sx, sy, sr = 152, 346, 24
    star = [
        (sx, sy - sr),
        (sx + sr * 0.30, sy - sr * 0.30),
        (sx + sr, sy),
        (sx + sr * 0.30, sy + sr * 0.30),
        (sx, sy + sr),
        (sx - sr * 0.30, sy + sr * 0.30),
        (sx - sr, sy),
        (sx - sr * 0.30, sy - sr * 0.30),
    ]
    draw.polygon(star, fill=(255, 255, 255, 235))

    base.save(png_path, format="PNG")
    base.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return png_path, ico_path


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    png, ico = generate_icons(root / "assets")
    print(f"Generated icons:\n  PNG: {png}\n  ICO: {ico}")
