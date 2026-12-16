"""Real-footage VFX: speed ramps with shutter blur, velocity-matched transitions, portals and beat FX."""

import argparse
import csv
import subprocess as sp
import tempfile
from pathlib import Path

from media import aperture, cli, cv, frames, json, np, probe, render, render_sequence, video
from scipy.interpolate import PchipInterpolator


def radial_zoom_blur(img, strength, taps=7):
    """Fast radial zoom blur centered on frame; strength is total fractional scale span."""
    if strength < 0.002:
        return img
    h, w = img.shape[:2]
    cx, cy = (w - 1) * 0.5, (h - 1) * 0.5
    acc = np.zeros((h, w, 3), dtype=np.float32)
    scales = np.linspace(1.0, 1.0 + strength, taps)
    for s in scales:
        M = cv.getRotationMatrix2D((cx, cy), 0.0, float(s))
        acc += cv.warpAffine(img, M, (w, h), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REFLECT_101)
    return np.clip(np.rint(acc / taps), 0, 255).astype(np.uint8)


def directional_blur(img, dx, dy):
    """Apply true 1D linear directional motion blur along pixel displacement (dx, dy)."""
    mag = float(np.hypot(dx, dy))
    k = int(round(mag))
    if k < 3:
        return img
    k = min(k | 1, 61)
    kernel = np.zeros((k, k), dtype=np.float32)
    c = k // 2
    ux, uy = dx / mag, dy / mag
    for step in np.linspace(-c, c, k * 2):
        xi = int(round(c + ux * step))
        yi = int(round(c + uy * step))
        if 0 <= xi < k and 0 <= yi < k:
            kernel[yi, xi] += 1.0
    total = kernel.sum()
    if total <= 0:
        return img
    kernel /= total
    return cv.filter2D(img, -1, kernel, borderType=cv.BORDER_REFLECT_101)


def chromatic_shift(img, px):
    """Horizontal opposing R/B channel shift (px in pixels) with clean border reflect."""
    shift = int(round(px))
    if abs(shift) < 1:
        return img
    h, w = img.shape[:2]
    out = img.copy()
    mr = np.float32([[1, 0, shift], [0, 1, 0]])
    mb = np.float32([[1, 0, -shift], [0, 1, 0]])
    out[:, :, 2] = cv.warpAffine(img[:, :, 2], mr, (w, h), borderMode=cv.BORDER_REFLECT_101)
    out[:, :, 0] = cv.warpAffine(img[:, :, 0], mb, (w, h), borderMode=cv.BORDER_REFLECT_101)
    return out


def scale_frame(img, scale, tx=0.0, ty=0.0, angle_deg=0.0):
    h, w = img.shape[:2]
    M = cv.getRotationMatrix2D(((w - 1) * 0.5, (h - 1) * 0.5), -angle_deg, float(scale))
    M[0, 2] += tx
    M[1, 2] += ty
    return cv.warpAffine(img, M, (w, h), flags=cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT_101)


def parse_keyframes(spec):
    pts = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        f_s, v_s = tok.split(":")
        pts.append((float(f_s), float(v_s)))
    if len(pts) < 2:
        raise ValueError("Provide at least two keyframes as 'frame:speed,frame:speed,...'")
    pts.sort(key=lambda x: x[0])
    if any(b[0] <= a[0] for a, b in zip(pts, pts[1:])) or any(v <= 0.02 or v > 24 for _, v in pts):
        raise ValueError("Keyframes need strictly increasing frames and speed in (0.02, 24]")
    return pts


def cmd_ramp(a):
    path, doc = probe(a.source)
    v, fps = video(doc)
    w, h = aperture(v)
    kfs = parse_keyframes(a.keyframes)
    src_frames = [img for _, img in frames(path, v, a.first, a.end)]
    n_src = len(src_frames)
    if n_src < 4:
        raise ValueError("Source segment too short for speed ramp")
    # Build C1 positive speed curve v(s) over source frame index s in [0, n_src - 1]
    xs = [p[0] - a.first for p in kfs]
    ys = [p[1] for p in kfs]
    if xs[0] > 0:
        xs.insert(0, 0.0)
        ys.insert(0, ys[0])
    if xs[-1] < n_src - 1:
        xs.append(float(n_src - 1))
        ys.append(ys[-1])
    interp_v = PchipInterpolator(xs, ys)
    s_grid = np.linspace(0.0, float(n_src - 1), max(n_src * 16, 256))
    v_grid = np.clip(interp_v(s_grid), 0.02, 24.0)
    ds = s_grid[1] - s_grid[0]
    # dt/ds = 1 / v(s) -> integrate to get exact output frame time t(s)
    dt = 0.5 * (1.0 / v_grid[:-1] + 1.0 / v_grid[1:]) * ds
    t_grid = np.concatenate([[0.0], np.cumsum(dt)])
    n_out = max(2, int(round(t_grid[-1])) + 1)
    half_shutter = float(a.shutter) / 720.0
    samples = max(1, int(a.samples))

    def sample_source(sf):
        sf = float(np.clip(sf, 0.0, n_src - 1.0))
        i0 = int(np.floor(sf))
        i1 = min(n_src - 1, i0 + 1)
        frac = sf - i0
        if frac < 1e-4 or i0 == i1:
            return src_frames[i0].astype(np.float32)
        return src_frames[i0].astype(np.float32) * (1.0 - frac) + src_frames[i1].astype(np.float32) * frac

    def gen():
        offsets = np.linspace(-half_shutter, half_shutter, samples) if samples > 1 and half_shutter > 0 else [0.0]
        for k in range(n_out):
            acc = np.zeros((h, w, 3), dtype=np.float32)
            for off in offsets:
                tk = float(np.clip(k + off, 0.0, t_grid[-1]))
                sf = float(np.interp(tk, t_grid, s_grid))
                acc += sample_source(sf)
            yield np.clip(np.rint(acc / len(offsets)), 0, 255).astype(np.uint8)

    out, count = render_sequence(a.destination, fps, (w, h), gen())
    has_audio = any(s["codec_type"] == "audio" for s in doc["streams"])
    print(
        json.dumps(
            {
                "file": out,
                "source_frames": n_src,
                "output_frames": count,
                "fps": str(fps),
                "shutter_deg": a.shutter,
                "samples": samples,
                "speed_range": [round(float(v_grid.min()), 3), round(float(v_grid.max()), 3)],
                "audio": "omitted_variable_speed" if has_audio else "none",
                "note": "Video-only variable-speed proof; blend adjacent frames can double fast edges—inspect at 100%.",
            },
            indent=2,
        )
    )


def build_joined_audio(
    path_a, path_b, doc_a, doc_b, start_a_s, dur_a_s, start_b_s, dur_b_s, overlap_s, tmp_wav
):
    """Join two audio clips with exact video-locked timing; pads silence if only one input has audio."""
    has_a = any(s["codec_type"] == "audio" for s in doc_a["streams"])
    has_b = any(s["codec_type"] == "audio" for s in doc_b["streams"])
    if not has_a and not has_b:
        return None, "none"
    if dur_a_s <= 0 or dur_b_s <= 0:
        raise ValueError("Positive audio durations required for both sides of a join")

    inputs = []
    idx_a = idx_b = None
    if has_a:
        idx_a = len(inputs) // 2
        inputs += ["-i", str(path_a)]
    if has_b:
        idx_b = len(inputs) // 2
        inputs += ["-i", str(path_b)]

    end_a = start_a_s + dur_a_s
    end_b = start_b_s + dur_b_s
    norm = "aformat=sample_rates=48000:channel_layouts=stereo"
    if has_a:
        src_a = f"[{idx_a}:a:0]atrim=start={start_a_s:.6f}:end={end_a:.6f},asetpts=PTS-STARTPTS,{norm},apad,atrim=0:{dur_a_s:.6f}"
    else:
        src_a = f"anullsrc=r=48000:cl=stereo,atrim=0:{dur_a_s:.6f}"
    if has_b:
        src_b = f"[{idx_b}:a:0]atrim=start={start_b_s:.6f}:end={end_b:.6f},asetpts=PTS-STARTPTS,{norm},apad,atrim=0:{dur_b_s:.6f}"
    else:
        src_b = f"anullsrc=r=48000:cl=stereo,atrim=0:{dur_b_s:.6f}"

    padded = not (has_a and has_b)
    if overlap_s > 0.0:
        if overlap_s >= min(dur_a_s, dur_b_s):
            raise ValueError("Transition overlap must be strictly shorter than both clips")
        filt = f"{src_a}[a0];{src_b}[a1];[a0][a1]acrossfade=d={overlap_s:.6f}:c1=tri:c2=tri[out]"
        mode = "acrossfade_padded_silence" if padded else "acrossfade"
    else:
        # Zero-overlap hard picture join: exact clip B timing (0 ms shift) with 8ms click-free edge fades
        fade = min(0.008, dur_a_s * 0.2, dur_b_s * 0.2)
        filt = (
            f"{src_a},afade=t=out:st={max(0.0, dur_a_s - fade):.6f}:d={fade:.6f}[a0];"
            f"{src_b},afade=t=in:st=0:d={fade:.6f}[a1];"
            f"[a0][a1]concat=n=2:v=0:a=1[out]"
        )
        mode = "concat_padded_silence" if padded else "concat_edge_fade"

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-y",
        *inputs,
        "-filter_complex",
        filt,
        "-map",
        "[out]",
        "-ar",
        "48000",
        "-ac",
        "2",
        str(tmp_wav),
    ]
    sp.run(cmd, check=True)
    return tmp_wav, mode


def cmd_transition(a):
    pa, doc_a = probe(a.clip_a)
    pb, doc_b = probe(a.clip_b)
    va, fps_a = video(doc_a)
    vb, fps_b = video(doc_b)
    if fps_a != fps_b:
        raise ValueError(f"Frame rates differ ({fps_a} vs {fps_b}). Conform first.")
    w, h = aperture(va)
    wb, hb = aperture(vb)
    seq_a = [img for _, img in frames(pa, va, 0, None)]
    seq_b = [
        cv.resize(img, (w, h), interpolation=cv.INTER_AREA if wb > w else cv.INTER_LANCZOS4)
        if (wb, hb) != (w, h)
        else img
        for _, img in frames(pb, vb, 0, None)
    ]
    half = max(3, int(round(a.duration * float(fps_a) * 0.5)))
    if len(seq_a) <= half + 1 or len(seq_b) <= half + 1:
        raise ValueError("Clips too short for requested transition duration")
    style = a.style
    travel_x = w * 0.13
    travel_y = h * 0.13
    border_safe = bool(getattr(a, "border_safe", False))
    if style == "luma-wipe":
        overlap = half * 2
        if overlap >= min(len(seq_a), len(seq_b)):
            raise ValueError(
                f"Luma-wipe overlap ({overlap} frames) must be strictly shorter than both clips "
                f"({len(seq_a)} and {len(seq_b)} frames). Reduce --duration."
            )
    else:
        overlap = 0

    def out_fx(img, u):
        # u in (0, 1] ramps toward the cut at u=1 with peak velocity at u=1
        if style == "zoom-through":
            e = u**3
            z = 1.0 + (0.44 if border_safe else 0.35) * e
            return chromatic_shift(radial_zoom_blur(scale_frame(img, z), 0.14 * e), 4.0 * e)
        if style == "inverse-zoom":
            e = u**3
            z = (1.0 + 0.24 * e) if border_safe else (1.0 - 0.22 * e)
            return radial_zoom_blur(scale_frame(img, z), 0.10 * e)
        if style.startswith("whip-"):
            e = u**3.5
            d_axis = style.split("-")[1]
            dx = {"left": -travel_x, "right": travel_x}.get(d_axis, 0.0) * e
            dy = {"up": -travel_y, "down": travel_y}.get(d_axis, 0.0) * e
            vel_dx = {"left": -1, "right": 1}.get(d_axis, 0) * 32.0 * (u**3)
            vel_dy = {"up": -1, "down": 1}.get(d_axis, 0) * 32.0 * (u**3)
            # Keep scale overhang (0.15 * dim) strictly above travel (0.13 * dim) so borders never reflect
            return directional_blur(scale_frame(img, 1.0 + 0.30 * e, dx, dy), vel_dx, vel_dy)
        if style == "rack-focus":
            e = u**2
            sig = 0.5 + 14.0 * e
            return cv.GaussianBlur(scale_frame(img, 1.0 + 0.06 * e), (0, 0), sig)
        if style == "flash-cut":
            e = u**3
            return np.clip(img.astype(np.float32) + 195.0 * e, 0, 255).astype(np.uint8)
        if style == "rgb-glitch":
            e = u**2
            g = chromatic_shift(img, 14.0 * e)
            rng = np.random.default_rng(int(u * 1000) + 17)
            for _ in range(4):
                y0 = int(rng.integers(0, max(1, h - 24)))
                bh = int(rng.integers(6, min(28, h - y0)))
                sh = int(rng.integers(-int(24 * e) - 1, int(24 * e) + 2))
                g[y0 : y0 + bh] = np.roll(g[y0 : y0 + bh], sh, axis=1)
            return g
        return img

    def in_fx(img, u):
        # u in [0, 1) decelerates from cut peak at u=0 to rest at u=1 (mirrored ease!)
        rem = 1.0 - u
        if style == "zoom-through":
            e = rem**3.5
            z = (1.0 + 0.34 * e) if border_safe else (1.0 - 0.28 * e)
            return chromatic_shift(radial_zoom_blur(scale_frame(img, z), 0.14 * e), 4.0 * e)
        if style == "inverse-zoom":
            e = rem**3.5  # Z sign STILL SHRINKING (1.30 -> 1.0)
            z = 1.0 + 0.30 * e
            return radial_zoom_blur(scale_frame(img, z), 0.10 * e)
        if style.startswith("whip-"):
            e = rem**3.5
            d_axis = style.split("-")[1]
            dx = {"left": travel_x, "right": -travel_x}.get(d_axis, 0.0) * e
            dy = {"up": travel_y, "down": -travel_y}.get(d_axis, 0.0) * e
            vel_dx = {"left": -1, "right": 1}.get(d_axis, 0) * 32.0 * (rem**3)
            vel_dy = {"up": -1, "down": 1}.get(d_axis, 0) * 32.0 * (rem**3)
            return directional_blur(scale_frame(img, 1.0 + 0.30 * e, dx, dy), vel_dx, vel_dy)
        if style == "rack-focus":
            e = rem**2
            sig = 0.5 + 14.0 * e
            return cv.GaussianBlur(scale_frame(img, 1.0 + 0.06 * e), (0, 0), sig)
        if style == "flash-cut":
            e = rem**3
            return np.clip(img.astype(np.float32) + 195.0 * e, 0, 255).astype(np.uint8)
        if style == "rgb-glitch":
            e = rem**2
            g = chromatic_shift(img, -14.0 * e)
            rng = np.random.default_rng(int(u * 1000) + 91)
            for _ in range(4):
                y0 = int(rng.integers(0, max(1, h - 24)))
                bh = int(rng.integers(6, min(28, h - y0)))
                sh = int(rng.integers(-int(24 * e) - 1, int(24 * e) + 2))
                g[y0 : y0 + bh] = np.roll(g[y0 : y0 + bh], sh, axis=1)
            return g
        return img

    def gen():
        if style == "luma-wipe":
            for img in seq_a[: len(seq_a) - overlap]:
                yield img
            for k in range(overlap):
                u = (k + 1) / (overlap + 1)
                fa = seq_a[len(seq_a) - overlap + k].astype(np.float32)
                fb = seq_b[k].astype(np.float32)
                luma = cv.cvtColor(seq_b[k], cv.COLOR_BGR2GRAY).astype(np.float32) / 255.0
                edge = 0.14
                alpha = np.clip((luma - (1.0 - u) * (1.0 + edge) + edge) / edge, 0.0, 1.0)
                alpha = cv.GaussianBlur(alpha, (0, 0), 2.5)[:, :, None]
                yield np.clip(np.rint(fa * (1.0 - alpha) + fb * alpha), 0, 255).astype(np.uint8)
            for img in seq_b[overlap:]:
                yield img
            return
        # Cut-the-curve hard-seam transitions (zero crossfade mud; exact frame & audio sync!)
        for idx, img in enumerate(seq_a):
            tail = len(seq_a) - idx
            if tail <= half:
                u = (half - tail + 1) / half
                yield out_fx(img, u)
            else:
                yield img
        for idx, img in enumerate(seq_b):
            if idx < half:
                u = idx / half
                yield in_fx(img, u)
            else:
                yield img

    with tempfile.TemporaryDirectory() as td:
        overlap_s = overlap / float(fps_a)
        wav_path, audio_mode = build_joined_audio(
            pa,
            pb,
            doc_a,
            doc_b,
            0.0,
            len(seq_a) / float(fps_a),
            0.0,
            len(seq_b) / float(fps_a),
            overlap_s,
            Path(td) / "mix.wav",
        )
        out, count = render_sequence(a.destination, fps_a, (w, h), gen(), audio_path=wav_path)
    print(
        json.dumps(
            {
                "file": out,
                "style": style,
                "fps": str(fps_a),
                "cut_frame": len(seq_a) - overlap,
                "total_frames": count,
                "audio_mode": audio_mode,
            },
            indent=2,
        )
    )


def parse_quad(s):
    pts = []
    for pair in s.split(";"):
        x, y = pair.strip().split(",")
        pts.append([float(x), float(y)])
    if len(pts) != 4:
        raise ValueError("Provide 4 corners as 'x1,y1;x2,y2;x3,y3;x4,y4' (TL,TR,BR,BL)")
    return np.array(pts, dtype=np.float32)


def fit_portal_homography(ref_gray, cur_gray, pts):
    """Strict forward-backward LK + RANSAC homography check matching stage.py standards."""
    q, ok, _ = cv.calcOpticalFlowPyrLK(ref_gray, cur_gray, pts, None, winSize=(23, 23), maxLevel=3)
    r, ok2, _ = cv.calcOpticalFlowPyrLK(cur_gray, ref_gray, q, None, winSize=(23, 23), maxLevel=3)
    good = (ok[:, 0] > 0) & (ok2[:, 0] > 0) & (np.linalg.norm(pts - r, axis=2)[:, 0] < 1.2)
    if good.sum() < 14:
        return None
    src = pts[good, 0, :]
    dst = q[good, 0, :]
    H, inliers = cv.findHomography(src, dst, cv.RANSAC, 2.0)
    if H is None or inliers is None or inliers.sum() < max(14, 0.40 * len(pts)):
        return None
    keep = inliers.ravel() > 0
    if (np.ptp(src[keep], axis=0) < np.ptp(pts[:, 0], axis=0) * 0.45).any():
        return None
    proj = cv.perspectiveTransform(src[keep][None, :, :], H)[0]
    if np.median(np.linalg.norm(proj - dst[keep], axis=1)) > 1.2:
        return None
    det = np.linalg.det(H[:2, :2])
    if not 0.35 < abs(det) < 3.0 or abs(H[2, 2]) < 1e-6:
        return None
    return H / H[2, 2], float(inliers.sum() / len(pts))


def cmd_portal(a):
    """Frame-in-frame zoom-through portal: live clip B inside tracked quad in A, then zoom through."""
    pa, doc_a = probe(a.clip_a)
    pb, doc_b = probe(a.clip_b)
    va, fps_a = video(doc_a)
    vb, fps_b = video(doc_b)
    if fps_a != fps_b:
        raise ValueError(f"Frame rates differ ({fps_a} vs {fps_b})")
    w, h = aperture(va)
    wb, hb = aperture(vb)
    seq_a = [img for _, img in frames(pa, va, 0, None)]
    seq_b = [
        cv.resize(img, (w, h), interpolation=cv.INTER_AREA if wb > w else cv.INTER_LANCZOS4)
        if (wb, hb) != (w, h)
        else img
        for _, img in frames(pb, vb, 0, None)
    ]
    quad_ref = parse_quad(a.quad)
    z_start = int(a.zoom_start)
    z_frames = int(a.zoom_frames)
    cut_frame = z_start + z_frames
    if z_start < 0 or z_frames < 4 or cut_frame > len(seq_a):
        raise ValueError("Check --zoom-start and --zoom-frames against clip A length")
    min_reveal = 4
    if len(seq_b) < cut_frame + min_reveal:
        raise ValueError(
            f"Clip B ({len(seq_b)} frames) is too short for a portal reveal at frame {cut_frame}. "
            f"Need at least {cut_frame + min_reveal} frames of Clip B (cut + {min_reveal}-frame minimum reveal)."
        )
    ref_idx = a.reference if a.reference is not None else z_start
    if not 0 <= ref_idx < len(seq_a):
        raise ValueError("--reference out of range")
    cv.setRNGSeed(12)

    # Strict homography tracking: refuse immediately on featureless frames or track loss (never silently revert!)
    quads = {}
    feature_count = 0
    min_inlier_fraction = None
    if a.static:
        for i in range(z_start + z_frames):
            quads[i] = quad_ref.copy()
    else:
        ref_gray = cv.cvtColor(seq_a[ref_idx], cv.COLOR_BGR2GRAY)
        # Mask out portal interior so we track only the surrounding wall/frame
        mask = np.full((h, w), 255, dtype=np.uint8)
        cv.fillPoly(mask, [np.rint(quad_ref).astype(np.int32)], 0)
        pts = cv.goodFeaturesToTrack(ref_gray, 320, 0.008, 6, mask=mask, blockSize=5)
        feature_count = 0 if pts is None else len(pts)
        if pts is None or feature_count < 14:
            raise ValueError(
                f"Insufficient trackable texture around portal on reference frame {ref_idx} "
                f"(found {feature_count}, need >=14). Pass --static for a locked camera."
            )
        min_inlier_fraction = 1.0
        for i in range(z_start + z_frames):
            if i == ref_idx:
                quads[i] = quad_ref.copy()
                continue
            g = cv.cvtColor(seq_a[i], cv.COLOR_BGR2GRAY)
            fit = fit_portal_homography(ref_gray, g, pts)
            if fit is None:
                raise ValueError(
                    f"Portal track lost at frame {i}. Shorten shot, adjust --reference, "
                    "or pass --static for a locked camera."
                )
            H, score = fit
            min_inlier_fraction = min(min_inlier_fraction, score)
            quads[i] = cv.perspectiveTransform(quad_ref[None, :, :], H)[0].astype(np.float32)

    full_corners = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
    settle = min(10, max(4, (len(seq_b) - cut_frame) // 2))

    def gen():
        b_cursor = 0
        # Phase 1: Approach + plunge through tracked portal (Clip B is verified to cover approach + reveal)
        for i in range(cut_frame):
            base = seq_a[i].astype(np.float32)
            fb = seq_b[b_cursor]
            b_cursor += 1
            q = quads[i]
            M_in = cv.getPerspectiveTransform(full_corners, q)
            warped_b = cv.warpPerspective(fb, M_in, (w, h), flags=cv.INTER_LINEAR).astype(np.float32)
            pmask = np.zeros((h, w), dtype=np.float32)
            cv.fillPoly(pmask, [np.rint(q).astype(np.int32)], 1.0)
            pmask = cv.GaussianBlur(pmask, (0, 0), 1.2)[:, :, None]
            refl = float(np.clip(a.reflection, 0.0, 0.5))
            portal_px = warped_b * (1.0 - refl) + np.maximum(warped_b, base) * refl
            comp = np.clip(np.rint(base * (1.0 - pmask) + portal_px * pmask), 0, 255).astype(np.uint8)
            if i < z_start:
                yield comp
            else:
                u = (i - z_start + 1) / z_frames
                e = u**3  # power3.in acceleration into portal
                src_q = full_corners * (1.0 - e) + q * e
                M_dive = cv.getPerspectiveTransform(src_q, full_corners)
                dived = cv.warpPerspective(
                    comp, M_dive, (w, h), flags=cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT_101
                )
                yield radial_zoom_blur(dived, 0.12 * e)
        # Phase 2: Full-res clip B continues at exact frame cursor with matched Z-push expo.out settle
        for k in range(b_cursor, len(seq_b)):
            img = seq_b[k]
            j = k - b_cursor
            if j < settle:
                rem = 1.0 - j / settle
                e = rem**3
                z = 1.0 - 0.10 * e
                yield radial_zoom_blur(scale_frame(img, z), 0.08 * e)
            else:
                yield img

    # Preserve exact 1:1 synced audio across the portal cut (padding silence if only one side has audio)
    with tempfile.TemporaryDirectory() as td:
        b_rem = len(seq_b) - cut_frame
        wav_path, audio_mode = build_joined_audio(
            pa,
            pb,
            doc_a,
            doc_b,
            0.0,
            cut_frame / float(fps_a),
            cut_frame / float(fps_a),
            b_rem / float(fps_a),
            0.0,
            Path(td) / "portal.wav",
        )
        out, count = render_sequence(a.destination, fps_a, (w, h), gen(), audio_path=wav_path)
    print(
        json.dumps(
            {
                "file": out,
                "portal_cut_frame": cut_frame,
                "total_frames": count,
                "tracked": not a.static,
                "feature_count": feature_count,
                "minimum_inlier_fraction": round(min_inlier_fraction, 3) if min_inlier_fraction is not None else None,
                "audio_mode": audio_mode,
            },
            indent=2,
        )
    )


def cmd_beat(a):
    """Apply cue-driven damped-spring slam, zoom pulse, flash or RGB hit with aesthetic slam cap."""
    path, doc = probe(a.source)
    v, fps = video(doc)
    w, h = aperture(v)
    hits = []
    if a.cues:
        with Path(a.cues).open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if a.all_cues or row.get("kind") == "manual":
                    hits.append(int(row["frame"]))
    if a.at:
        for tok in a.at.split(","):
            tok = tok.strip()
            if tok:
                hits.append(int(tok) if tok.isdigit() else int(round(float(tok) * float(fps))))
    hits = sorted(set(hits))
    if not hits:
        raise ValueError("Supply --cues CSV or --at frame/second list")
    if a.mode == "slam" and len(hits) > a.max_slams:
        raise ValueError(
            f"Refusing {len(hits)} full-frame slams (cap --max-slams {a.max_slams}). Reserve slams for peak beats."
        )
    win = max(4, int(round(0.32 * float(fps))))
    strength = float(a.strength)
    rng = np.random.default_rng(42)
    dirs = {hf: (float(rng.choice([-1, 1])), float(rng.choice([-1, 1]))) for hf in hits}

    def draw(i, x):
        active = [hf for hf in hits if 0 <= i - hf < win]
        if not active:
            return x
        hf = active[-1]
        u = (i - hf) / win
        decay = float(np.exp(-5.5 * u))
        if a.mode == "slam":
            sx, sy = dirs[hf]
            osc = float(np.cos(u * np.pi * 3.5))
            tx = sx * decay * osc * min(w, h) * 0.024 * strength
            ty = sy * decay * float(np.sin(u * np.pi * 3.0)) * min(w, h) * 0.024 * strength
            rot = sx * decay * osc * 1.4 * strength
            z = 1.0 + 0.08 * decay * strength
            return chromatic_shift(scale_frame(x, z, tx, ty, rot), 5.0 * decay * strength)
        if a.mode == "pulse":
            z = 1.0 + 0.065 * decay * strength
            return radial_zoom_blur(scale_frame(x, z), 0.04 * decay * strength)
        if a.mode == "flash":
            boost = 115.0 * (decay**1.4) * strength
            return np.clip(x.astype(np.float32) + boost, 0, 255).astype(np.uint8)
        if a.mode == "rgb":
            return chromatic_shift(x, 12.0 * decay * strength)
        return x

    total = len(list(frames(path, v, a.first, a.end, small=16)))
    end_f = a.end if a.end is not None else a.first + total
    out = render(path, doc, a.destination, a.first, end_f, draw)
    print(json.dumps({"file": out, "mode": a.mode, "hits": hits, "strength": strength}, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("ramp", help="C1 smooth speed ramp with optical shutter blur")
    r.add_argument("source")
    r.add_argument("destination")
    r.add_argument("--keyframes", required=True, help="'frame:speed,frame:speed,...'")
    r.add_argument("--first", type=int, default=0)
    r.add_argument("--end", type=int)
    r.add_argument("--shutter", type=float, default=180.0)
    r.add_argument("--samples", type=int, default=5)

    t = sub.add_parser("transition", help="Velocity-matched Cut-the-Curve transitions")
    t.add_argument("clip_a")
    t.add_argument("clip_b")
    t.add_argument("destination")
    t.add_argument(
        "--style",
        choices=[
            "zoom-through",
            "inverse-zoom",
            "whip-left",
            "whip-right",
            "whip-up",
            "whip-down",
            "rack-focus",
            "flash-cut",
            "luma-wipe",
            "rgb-glitch",
        ],
        default="zoom-through",
    )
    t.add_argument("--duration", type=float, default=0.55)
    t.add_argument(
        "--border-safe",
        action="store_true",
        help="Keep scale >= 1.0 throughout zoom transitions so HUDs, doorways and frame edges never reflect",
    )

    po = sub.add_parser("portal", help="Frame-in-frame zoom-through portal VFX")
    po.add_argument("clip_a")
    po.add_argument("clip_b")
    po.add_argument("destination")
    po.add_argument("--quad", required=True, help="'x1,y1;x2,y2;x3,y3;x4,y4' TL,TR,BR,BL")
    po.add_argument("--zoom-start", type=int, required=True)
    po.add_argument("--zoom-frames", type=int, default=18)
    po.add_argument("--reference", type=int)
    po.add_argument("--reflection", type=float, default=0.08)
    po.add_argument("--static", action="store_true")

    b = sub.add_parser("beat", help="Cue-driven beat-reactive camera slam, pulse, flash or RGB")
    b.add_argument("source")
    b.add_argument("destination")
    b.add_argument("--cues", help="rhythm.py cues CSV")
    b.add_argument("--all-cues", action="store_true")
    b.add_argument("--at", help="Comma-separated frame numbers or decimal seconds")
    b.add_argument("--mode", choices=["slam", "pulse", "flash", "rgb"], default="pulse")
    b.add_argument("--strength", type=float, default=1.0)
    b.add_argument("--max-slams", type=int, default=3)
    b.add_argument("--first", type=int, default=0)
    b.add_argument("--end", type=int)

    a = p.parse_args()
    {"ramp": cmd_ramp, "transition": cmd_transition, "portal": cmd_portal, "beat": cmd_beat}[a.cmd](a)


if __name__ == "__main__":
    cli(main)
