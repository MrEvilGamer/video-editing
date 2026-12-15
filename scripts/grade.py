"""Cinematic color grade, 3D .cube LUTs, true optical film halation, bloom, grain and split-screen A/B."""

import argparse
from pathlib import Path

from media import aperture, cli, cv, frames, json, np, probe, render, video

LOOKS = {
    "clean": {"lift": (0, 0, 0), "gamma": (1, 1, 1), "gain": (1, 1, 1), "sat": 1.0, "contrast": 1.0},
    "kodak-warm": {
        "lift": (-0.008, -0.002, 0.006),
        "gamma": (0.98, 1.00, 1.03),
        "gain": (0.97, 1.01, 1.05),
        "sat": 1.08,
        "contrast": 1.06,
    },
    "teal-orange": {
        "lift": (0.025, 0.012, -0.015),
        "gamma": (0.98, 1.00, 1.02),
        "gain": (0.94, 1.01, 1.06),
        "sat": 1.12,
        "contrast": 1.09,
    },
    "noir-contrast": {
        "lift": (-0.02, -0.02, -0.02),
        "gamma": (0.96, 0.96, 0.96),
        "gain": (1.06, 1.06, 1.06),
        "sat": 0.15,
        "contrast": 1.24,
    },
    "bleach-bypass": {
        "lift": (-0.015, -0.01, -0.01),
        "gamma": (0.97, 0.99, 0.98),
        "gain": (1.03, 1.04, 1.02),
        "sat": 0.58,
        "contrast": 1.22,
    },
    "day-for-night": {
        "lift": (0.035, 0.01, -0.02),
        "gamma": (1.06, 0.92, 0.78),
        "gain": (0.85, 0.72, 0.58),
        "sat": 0.72,
        "contrast": 1.12,
    },
}


def load_cube_lut(path):
    """Parse an Adobe/DaVinci 3D .cube LUT into (N, N, N, 3) float32 RGB indexed [b, g, r]."""
    size = None
    dmin = np.array([0.0, 0.0, 0.0], dtype=np.float32)
    dmax = np.array([1.0, 1.0, 1.0], dtype=np.float32)
    rows = []
    for raw in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        head = parts[0].upper()
        if head in ("TITLE", "LUT_1D_SIZE"):
            if head == "LUT_1D_SIZE":
                raise ValueError("1D .cube LUTs not supported; supply a 3D .cube LUT")
            continue
        if head == "LUT_3D_SIZE":
            size = int(parts[1])
            continue
        if head == "DOMAIN_MIN":
            dmin = np.array([float(x) for x in parts[1:4]], dtype=np.float32)
            continue
        if head == "DOMAIN_MAX":
            dmax = np.array([float(x) for x in parts[1:4]], dtype=np.float32)
            continue
        if len(parts) >= 3:
            rows.append([float(parts[0]), float(parts[1]), float(parts[2])])
    if size is None or len(rows) != size**3:
        raise ValueError(f"Invalid 3D .cube LUT: expected {size}^3 entries, found {len(rows)}")
    # Standard .cube order: R varies fastest, then G, then B -> shape (B, G, R, 3)
    table = np.asarray(rows, dtype=np.float32).reshape((size, size, size, 3))
    return table, dmin, dmax


def apply_cube_lut(bgr_f32, lut_tuple, intensity=1.0):
    """Vectorized trilinear interpolation on float32 BGR in [0, 1]."""
    table, dmin, dmax = lut_tuple
    n = table.shape[0]
    rgb = bgr_f32[:, :, ::-1]
    norm = np.clip((rgb - dmin) / np.maximum(dmax - dmin, 1e-6), 0.0, 1.0) * (n - 1)
    r0 = np.floor(norm[:, :, 0]).astype(np.int32)
    g0 = np.floor(norm[:, :, 1]).astype(np.int32)
    b0 = np.floor(norm[:, :, 2]).astype(np.int32)
    r1 = np.minimum(r0 + 1, n - 1)
    g1 = np.minimum(g0 + 1, n - 1)
    b1 = np.minimum(b0 + 1, n - 1)
    dr = (norm[:, :, 0] - r0)[:, :, None]
    dg = (norm[:, :, 1] - g0)[:, :, None]
    db = (norm[:, :, 2] - b0)[:, :, None]

    c000 = table[b0, g0, r0]
    c001 = table[b0, g0, r1]
    c010 = table[b0, g1, r0]
    c011 = table[b0, g1, r1]
    c100 = table[b1, g0, r0]
    c101 = table[b1, g0, r1]
    c110 = table[b1, g1, r0]
    c111 = table[b1, g1, r1]

    c00 = c000 * (1 - dr) + c001 * dr
    c01 = c010 * (1 - dr) + c011 * dr
    c10 = c100 * (1 - dr) + c101 * dr
    c11 = c110 * (1 - dr) + c111 * dr
    c0 = c00 * (1 - dg) + c01 * dg
    c1 = c10 * (1 - dg) + c11 * dg
    out_rgb = c0 * (1 - db) + c1 * db
    out_bgr = out_rgb[:, :, ::-1]
    return bgr_f32 * (1.0 - intensity) + out_bgr * intensity


def apply_halation(bgr_f32, amount, thresh=0.72):
    """True optical motion-picture halation: red-orange scatter around bright highlight edges."""
    if amount <= 0:
        return bgr_f32
    lin = np.power(np.clip(bgr_f32, 0.0, 1.0), 2.2)
    luma = 0.0722 * lin[:, :, 0] + 0.7152 * lin[:, :, 1] + 0.2126 * lin[:, :, 2]
    mask = np.clip((luma - thresh) / max(1e-4, 1.0 - thresh), 0.0, 1.0)
    h, w = luma.shape
    r_tight = max(1.5, min(w, h) * 0.006)
    r_wide = max(4.0, min(w, h) * 0.022)
    scatter = 0.65 * cv.GaussianBlur(mask, (0, 0), r_tight) + 0.35 * cv.GaussianBlur(mask, (0, 0), r_wide)
    # Emulate film-base anti-halation layer bleed (strong red, warm subtle green, minimal blue)
    tint = np.array([0.04, 0.24, 1.0], dtype=np.float32)[None, None, :]
    halo = scatter[:, :, None] * tint * float(amount) * 0.85
    combined = np.clip(lin + halo * (1.0 - lin * 0.35), 0.0, 1.0)
    return np.power(combined, 1.0 / 2.2)


def apply_bloom(bgr_f32, amount, thresh=0.78):
    """Subtle optical Pro-Mist highlight diffusion."""
    if amount <= 0:
        return bgr_f32
    lin = np.power(np.clip(bgr_f32, 0.0, 1.0), 2.2)
    hi = np.clip(lin - thresh, 0.0, 1.0) / max(1e-4, 1.0 - thresh)
    rad = max(3.0, min(bgr_f32.shape[:2]) * 0.018)
    glow = cv.GaussianBlur(hi, (0, 0), rad)
    out = np.clip(lin + glow * float(amount) * 0.65, 0.0, 1.0)
    return np.power(out, 1.0 / 2.2)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--look", choices=sorted(LOOKS), default="clean")
    p.add_argument("--lut", type=Path, help="Optional 3D .cube LUT file")
    p.add_argument("--lut-strength", type=float, default=0.85)
    p.add_argument("--exposure", type=float, default=0.0, help="Stops (-2..2)")
    p.add_argument("--contrast", type=float, default=1.0, help="Multiplier (0.5..2.0)")
    p.add_argument("--saturation", type=float, default=1.0, help="Multiplier (0..2.0)")
    p.add_argument("--temp", type=float, default=0.0, help="Warm(+) / Cool(-) (-1..1)")
    p.add_argument("--tint", type=float, default=0.0, help="Magenta(+) / Green(-) (-1..1)")
    p.add_argument("--halation", type=float, default=0.0, help="Optical film halation (0..1)")
    p.add_argument("--bloom", type=float, default=0.0, help="Highlight bloom (0..1)")
    p.add_argument("--grain", type=float, default=0.0, help="Luma film grain strength (0..1)")
    p.add_argument("--vignette", type=float, default=0.0, help="Edge vignette strength (0..1)")
    p.add_argument("--split", action="store_true", help="50/50 split-screen Before (left) / After (right)")
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--end", type=int)
    a = p.parse_args()

    path, doc = probe(a.source)
    v, _ = video(doc)
    w, h = aperture(v)
    lut = load_cube_lut(a.lut) if a.lut else None
    preset = LOOKS[a.look]
    lift = np.array(preset["lift"], dtype=np.float32)[None, None, :]
    gamma = np.array(preset["gamma"], dtype=np.float32)[None, None, :]
    gain = np.array(preset["gain"], dtype=np.float32)[None, None, :]
    total_sat = float(preset["sat"] * a.saturation)
    total_con = float(preset["contrast"] * a.contrast)
    exp_mul = float(2.0 ** a.exposure)
    wb = np.array(
        [1.0 - 0.14 * a.temp + 0.08 * a.tint, 1.0 - 0.10 * a.tint, 1.0 + 0.14 * a.temp + 0.08 * a.tint],
        dtype=np.float32,
    )[None, None, :]

    vig_mask = None
    if a.vignette > 0:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        rx = (xx - w * 0.5) / max(1.0, w * 0.5)
        ry = (yy - h * 0.5) / max(1.0, h * 0.5)
        r2 = np.clip(rx * rx + ry * ry, 0.0, 2.0)
        vig_mask = np.clip(1.0 - a.vignette * 0.42 * np.maximum(0.0, r2 - 0.35), 0.25, 1.0)[:, :, None]

    total_frames = len(list(frames(path, v, a.first, a.end, small=16)))
    end_f = a.end if a.end is not None else a.first + total_frames

    def draw(i, x):
        f = x.astype(np.float32) / 255.0
        # 1. Exposure + White Balance
        f = np.clip(f * exp_mul * wb, 0.0, 1.0)
        # 2. Lift / Gamma / Gain + S-pivot Contrast
        f = np.clip((f + lift) * gain, 0.0, 1.0)
        f = np.power(np.maximum(f, 1e-6), 1.0 / np.maximum(gamma, 0.2))
        if abs(total_con - 1.0) > 1e-4:
            f = np.clip((f - 0.5) * total_con + 0.5, 0.0, 1.0)
        # 3. Saturation (Rec.709 luma preserving)
        if abs(total_sat - 1.0) > 1e-4:
            luma = (0.0722 * f[:, :, 0] + 0.7152 * f[:, :, 1] + 0.2126 * f[:, :, 2])[:, :, None]
            f = np.clip(luma + (f - luma) * total_sat, 0.0, 1.0)
        # 4. 3D .cube LUT
        if lut is not None:
            f = apply_cube_lut(f, lut, float(np.clip(a.lut_strength, 0.0, 1.0)))
        # 5. Optical Film Halation & Highlight Bloom
        if a.halation > 0:
            f = apply_halation(f, a.halation)
        if a.bloom > 0:
            f = apply_bloom(f, a.bloom)
        # 6. Vignette
        if vig_mask is not None:
            f = f * vig_mask
        # 7. Deterministic luma-weighted organic film grain (strongest in midtones)
        if a.grain > 0:
            rng = np.random.default_rng(10007 + i * 7919)
            noise = rng.normal(0.0, 0.032 * a.grain, (h, w)).astype(np.float32)
            luma = 0.0722 * f[:, :, 0] + 0.7152 * f[:, :, 1] + 0.2126 * f[:, :, 2]
            mid_weight = np.clip(4.0 * luma * (1.0 - luma), 0.15, 1.0)
            f = np.clip(f + (noise * mid_weight)[:, :, None], 0.0, 1.0)
        out = np.clip(np.rint(f * 255.0), 0, 255).astype(np.uint8)
        if a.split:
            mid = w // 2
            out[:, :mid] = x[:, :mid]
            cv.line(out, (mid, 0), (mid, h - 1), (240, 240, 240), 2)
        return out

    result = render(path, doc, a.destination, a.first, end_f, draw)
    print(
        json.dumps(
            {
                "file": result,
                "look": a.look,
                "lut": str(a.lut) if a.lut else None,
                "halation": a.halation,
                "bloom": a.bloom,
                "grain": a.grain,
                "vignette": a.vignette,
                "split_ab": a.split,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    cli(main)
