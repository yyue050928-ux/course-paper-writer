"""Generate the Warm Terracotta & Parchment Course Paper Writer desktop icon (.png & .ico)."""

from __future__ import annotations

from pathlib import Path


def generate_icons(output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    png_path = output_dir / "icon.png"
    ico_path = output_dir / "icon.ico"

    import numpy as np
    from PIL import Image, ImageDraw

    out_size = 512
    scale = 2
    size = out_size * scale  # 2x supersampling for crisp anti-aliased edges
    # Warm terracotta diagonal gradient: Apricot Terracotta (#E69173) -> Terracotta (#D97757) -> Burnt Sienna (#B54E2E)
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / (size - 1)
    t = np.clip(0.55 * x + 0.45 * y, 0.0, 1.0)

    c0 = np.array([230, 145, 115], dtype=np.float32)
    c1 = np.array([217, 119, 87], dtype=np.float32)
    c2 = np.array([181, 78, 46], dtype=np.float32)

    rgb = np.zeros((size, size, 3), dtype=np.float32)
    low = t <= 0.5
    s_low = (t[low] / 0.5)[:, None]
    rgb[low] = c0 * (1.0 - s_low) + c1 * s_low
    s_high = ((t[~low] - 0.5) / 0.5)[:, None]
    rgb[~low] = c1 * (1.0 - s_high) + c2 * s_high

    # Subtle warm parchment radial sheen at top-left (#FAF9F5)
    dist = np.sqrt((x - 0.24) ** 2 + (y - 0.19) ** 2)
    sheen = np.clip(1.0 - dist / 0.68, 0.0, 1.0) ** 2 * 0.22
    parchment = np.array([250, 249, 245], dtype=np.float32)
    rgb = np.clip(rgb * (1.0 - sheen[..., None]) + parchment * sheen[..., None], 0, 255)

    base = Image.fromarray(rgb.astype(np.uint8), mode="RGB").convert("RGBA")

    # Rounded squircle mask
    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    pad = 24 * scale
    mask_draw.rounded_rectangle((pad, pad, size - pad, size - pad), radius=112 * scale, fill=255)
    base.putalpha(mask)

    draw = ImageDraw.Draw(base, "RGBA")

    # Subtle warm cream inner rim
    draw.rounded_rectangle(
        (pad + 6 * scale, pad + 6 * scale, size - pad - 6 * scale, size - pad - 6 * scale),
        radius=106 * scale,
        outline=(250, 249, 245, 88),
        width=4 * scale,
    )

    def S(v: float) -> float:
        return v * scale

    # Minimalist academic cap (mortarboard) + sparkle emblem in warm ivory parchment
    ivory = (252, 250, 245, 252)
    ivory_soft = (250, 246, 238, 224)
    cap_top = [(S(256), S(138)), (S(396), S(206)), (S(256), S(274)), (S(116), S(206))]

    # Cap base ribbon (drawn on separate layer so crease is cleanly masked inside ribbon only)
    ribbon_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(ribbon_layer, "RGBA")
    rdraw.rounded_rectangle((S(176), S(246), S(336), S(330)), radius=int(S(26)), fill=ivory_soft)
    # Carve clean subtle V-gap right beneath the cap diamond so cap floats crisply
    rdraw.polygon(
        [(S(168), S(234)), (S(256), S(284)), (S(344), S(234)), (S(344), S(206)), (S(168), S(206))],
        fill=(0, 0, 0, 0),
    )
    base = Image.alpha_composite(base, ribbon_layer)
    draw = ImageDraw.Draw(base, "RGBA")

    # Crisp cap diamond on top
    draw.polygon(cap_top, fill=ivory)

    # Tassel line + warm cream drop on right side
    draw.line([(S(374), S(218)), (S(374), S(316))], fill=(252, 250, 245, 244), width=int(S(11)))
    draw.ellipse((S(359), S(308), S(389), S(344)), fill=(250, 243, 232, 252))

    # Minimal four-point AI sparkle star at lower-left
    sx, sy, sr = S(152), S(346), S(24)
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
    draw.polygon(star, fill=(252, 250, 245, 240))

    final = base.resize((out_size, out_size), Image.Resampling.LANCZOS)
    final.save(png_path, format="PNG")
    final.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return png_path, ico_path


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    png, ico = generate_icons(root / "assets")
    print(f"Generated icons:\n  PNG: {png}\n  ICO: {ico}")
