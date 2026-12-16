"""Forensic reference video deconstructor: pacing, palette, cuts, audio profile and contact sheets."""

import argparse
import subprocess as sp
from math import gcd, isfinite
from pathlib import Path

from media import aperture, cli, cv, decode_audio_f32, frames, json, np, probe, video
from rhythm import onsets


def dominant_palette(bgr_samples, k=5):
    """Extract k dominant hex swatches + overall luma, contrast, saturation and warmth."""
    if not bgr_samples:
        return [], {}
    pixels = np.vstack([cv.resize(im, (64, 64), interpolation=cv.INTER_AREA).reshape(-1, 3) for im in bgr_samples])
    hsv = cv.cvtColor(pixels.reshape(-1, 1, 3), cv.COLOR_BGR2HSV).reshape(-1, 3)
    bgr_f = pixels.astype(np.float32)
    luma = 0.0722 * bgr_f[:, 0] + 0.7152 * bgr_f[:, 1] + 0.2126 * bgr_f[:, 2]
    stats = {
        "mean_luma": round(float(luma.mean()), 1),
        "contrast_std": round(float(luma.std()), 1),
        "mean_saturation": round(float(hsv[:, 1].mean() / 255.0), 3),
        "warmth_r_minus_b": round(float((bgr_f[:, 2] - bgr_f[:, 0]).mean()), 1),
    }
    criteria = (cv.TERM_CRITERIA_EPS + cv.TERM_CRITERIA_MAX_ITER, 15, 1.0)
    cv.setRNGSeed(19)
    _, labels, centers = cv.kmeans(bgr_f, k, None, criteria, 3, cv.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.ravel(), minlength=k)
    order = np.argsort(-counts)
    swatches = []
    total = float(counts.sum())
    for idx in order:
        b, g, r = [int(np.clip(round(c), 0, 255)) for c in centers[idx]]
        swatches.append({"hex": f"#{r:02x}{g:02x}{b:02x}", "share": round(float(counts[idx] / total), 3)})
    return swatches, stats


def tile_grid(thumbs, cols=5, rows=4):
    if not thumbs:
        return None
    h, w = thumbs[0].shape[:2]
    blank = np.full((h, w, 3), 18, dtype=np.uint8)
    sheets = []
    per = cols * rows
    for s in range(0, len(thumbs), per):
        chunk = list(thumbs[s : s + per])
        while len(chunk) < per:
            chunk.append(blank)
        sheets.append(np.vstack([np.hstack(chunk[r * cols : (r + 1) * cols]) for r in range(rows)]))
    return sheets


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference", help="Local reference video file")
    p.add_argument("--out", required=True, type=Path, help="Fresh directory for blueprint and sheets")
    p.add_argument("--sample-fps", type=float, default=2.0, help="Contact sheet sample rate (default 2 fps)")
    p.add_argument("--cut-threshold", type=float, default=0.42, help="Histogram cut sensitivity (0.25..0.75)")
    span = p.add_mutually_exclusive_group()
    span.add_argument("--max-seconds", type=float, default=120.0, help="Preview length in seconds (default 120)")
    span.add_argument("--full", action="store_true", help="Analyze picture and audio through the end")
    a = p.parse_args()
    if not all(isfinite(x) and x > 0 for x in (a.sample_fps, a.max_seconds)):
        p.error("Sample rate and duration must be positive and finite")

    path, doc = probe(a.reference)
    v, fps = video(doc)
    w, h = aperture(v)
    fps_f = float(fps)
    a.out.mkdir(parents=True, exist_ok=False)
    max_f = None if a.full else max(1, int(round(a.max_seconds * fps_f)))
    truncated = False
    scale = min(240 / w, 240 / h, 1.0)
    tile_size = (max(1, round(w * scale)), max(1, round(h * scale)))

    prev_hist = None
    prev_gray = None
    cuts = [0]
    motion_vals = []
    sampled = []
    cut_frames = []
    sample_every = max(1, int(round(fps_f / max(0.25, a.sample_fps))))
    last_i = -1

    for i, bgr in frames(path, v, 0, None):
        if max_f is not None and i >= max_f:
            truncated = True
            break
        last_i = i
        small = cv.resize(bgr, (240, max(16, int(round(240 * h / w)))), interpolation=cv.INTER_AREA)
        gray = cv.cvtColor(small, cv.COLOR_BGR2GRAY)
        hsv = cv.cvtColor(small, cv.COLOR_BGR2HSV)
        hist = cv.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
        cv.normalize(hist, hist)
        is_cut = False
        if prev_hist is not None:
            h_dist = float(cv.compareHist(prev_hist, hist, cv.HISTCMP_BHATTACHARYYA))
            diff_m = float(cv.absdiff(gray, prev_gray).mean())
            motion_vals.append(diff_m)
            if h_dist > a.cut_threshold and diff_m > 16.0 and (i - cuts[-1]) >= max(3, int(round(fps_f * 0.15))):
                cuts.append(i)
                is_cut = True
        # Keep a thumbnail for the last decoded frame, never a stack of full 4K sources.
        last = cv.resize(bgr, tile_size, interpolation=cv.INTER_AREA)
        if is_cut:
            cut_frames.append((i, last))
        if i % sample_every == 0:
            sampled.append((i, last))
        prev_hist = hist
        prev_gray = gray

    if last_i < 0:
        raise ValueError("No decodable reference frames")
    if sampled[-1][0] != last_i:
        sampled.append((last_i, last))
    total_frames = last_i + 1
    dur = total_frames / fps_f
    boundaries = cuts + [total_frames]
    shot_lengths = [round((b - s) / fps_f, 3) for s, b in zip(boundaries[:-1], boundaries[1:])]

    def section_cps(t0, t1):
        span = max(1e-6, t1 - t0)
        n_c = sum(1 for c in cuts[1:] if t0 <= c / fps_f < t1)
        return round(n_c / span, 3)

    pacing = {
        "duration_s": round(dur, 3),
        "hard_cuts": max(0, len(cuts) - 1),
        "cuts_per_sec": round(max(0, len(cuts) - 1) / max(dur, 1e-6), 3),
        "hook_cps_first_20pct": section_cps(0.0, dur * 0.2),
        "body_cps_mid_60pct": section_cps(dur * 0.2, dur * 0.8),
        "outro_cps_last_20pct": section_cps(dur * 0.8, dur + 1e-3),
        "shot_length_s": {
            "min": min(shot_lengths) if shot_lengths else 0,
            "median": round(float(np.median(shot_lengths)), 3) if shot_lengths else 0,
            "p90": round(float(np.percentile(shot_lengths, 90)), 3) if shot_lengths else 0,
            "max": max(shot_lengths) if shot_lengths else 0,
        },
        "cut_timestamps_s": [round(c / fps_f, 3) for c in cuts[1:]],
    }

    def sheets(entries, cuts_only=False):
        paths = []
        for offset in range(0, len(entries), 20):
            tiles = []
            for idx, img in entries[offset : offset + 20]:
                tile = cv.copyMakeBorder(img, 2, 24, 2, 2, cv.BORDER_CONSTANT, value=(18, 18, 18))
                label = f"{idx / fps_f:.2f}s f{idx}"
                cv.putText(tile, label, (5, tile.shape[0] - 7), cv.FONT_HERSHEY_SIMPLEX,
                           0.40, (130, 210, 255) if cuts_only else (220, 220, 220), 1, cv.LINE_AA)
                tiles.append(tile)
            grid = tile_grid(tiles, cols=min(5, len(tiles)), rows=(len(tiles) + 4) // 5)[0]
            page = len(paths) + 1
            name = f"sheet-{page:02d}.jpg"
            if cuts_only:
                name = "cuts-strip.jpg" if page == 1 else f"cuts-strip-{page:02d}.jpg"
            with (a.out / name).open("xb") as f:
                f.write(cv.imencode(".jpg", grid, [cv.IMWRITE_JPEG_QUALITY, 92])[1].tobytes())
            paths.append(name)
        return paths

    sheet_files = sheets(sampled)
    cut_files = sheets(cut_frames, cuts_only=True)
    palette_indices = np.linspace(0, len(sampled) - 1, min(len(sampled), 40), dtype=int)
    swatches, color_stats = dominant_palette([sampled[i][1] for i in palette_indices], k=5)

    # Audio profile (BPM candidates + onset rate + waveform/spectrogram image)
    audio_info = {"present": False}
    has_audio = any(s["codec_type"] == "audio" for s in doc["streams"])
    if has_audio:
        y12, _ = decode_audio_f32(path, rate=12000, channels=1, duration=dur if truncated else None)
        audio_info["present"] = True
        audio_info["analyzed_s"] = round(len(y12) / 12000, 3)
        if len(y12) >= 3000:
            tt, _, guesses = onsets(y12)
            audio_info["tempo_candidates"] = guesses
            audio_info["onsets_per_sec"] = round(len(tt) / max(len(y12) / 12000.0, 1e-6), 3)
            audio_info["rms_dbfs"] = round(float(20 * np.log10(max(1e-9, float(np.sqrt(np.mean(y12 * y12)))))), 2)
        spec_path = a.out / "audio-profile.png"
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-y",
                *(["-t", str(dur)] if truncated else []),
                "-i",
                str(path),
                "-lavfi",
                "[0:a:0]showspectrumpic=s=1024x320:legend=0[s];[0:a:0]showwavespic=s=1024x160:colors=0x66ccff[w];[s][w]vstack[out]",
                "-map",
                "[out]",
                "-frames:v",
                "1",
                str(spec_path),
            ],
            check=True,
        )
        audio_info["profile_image"] = spec_path.name

    blueprint = {
        "source": path.name,
        "resolution": [w, h],
        "aspect": f"{w // gcd(w, h)}:{h // gcd(w, h)}",
        "fps": str(fps),
        "coverage": {
            "truncated": truncated,
            "decoded_frames_analyzed": total_frames,
            "sample_frames": [idx for idx, _ in sampled],
            "cut_frames": cuts[1:],
            "palette_frames": [sampled[i][0] for i in palette_indices],
        },
        "pacing": pacing,
        "motion_energy": {
            "mean_frame_diff": round(float(np.mean(motion_vals)), 2) if motion_vals else 0.0,
            "p90_frame_diff": round(float(np.percentile(motion_vals, 90)), 2) if motion_vals else 0.0,
        },
        "color": {"palette": swatches, "stats": color_stats},
        "audio": audio_info,
        "evidence": {"contact_sheets": sheet_files, "cuts_strip": cut_files[0] if cut_files else None,
                     "cuts_strips": cut_files},
    }
    (a.out / "blueprint.json").write_text(json.dumps(blueprint, indent=2), encoding="utf8")
    print(json.dumps(blueprint, indent=2))


if __name__ == "__main__":
    cli(main)
