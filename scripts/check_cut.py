"""Verify a movie's timestamps, audio, color, black/freeze/flash defects, RMS lulls and clicks."""

import argparse
import re
from pathlib import Path

from media import (
    Fraction,
    cli,
    cv,
    decode_audio_f32,
    frames,
    json,
    np,
    probe,
    sp,
    sys,
    timing,
    video,
)


def parse_intervals(stderr_text, start_pat, end_pat, dur_pat):
    starts = [float(m) for m in re.findall(start_pat, stderr_text)]
    ends = [float(m) for m in re.findall(end_pat, stderr_text)]
    durs = [float(m) for m in re.findall(dur_pat, stderr_text)]
    out = []
    for idx, st in enumerate(starts):
        en = ends[idx] if idx < len(ends) else None
        du = durs[idx] if idx < len(durs) else (round(en - st, 3) if en is not None else None)
        out.append({"start": round(st, 3), "end": round(en, 3) if en is not None else None, "duration": du})
    return out


def deep_scan(path, v, fps, has_audio):
    """Run L1 deep QA: blackdetect, freezedetect, 1-frame flash spikes, RMS lulls, splice clicks."""
    deep = {}
    # 1. Black & frozen frames via ffmpeg filters
    vf = "blackdetect=d=0.06:pix_th=0.05,freezedetect=n=0.002:d=0.6"
    res = sp.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path), "-vf", vf, "-f", "null", "-"],
        capture_output=True,
    )
    txt = res.stderr.decode(errors="replace")
    deep["black_frames"] = parse_intervals(
        txt, r"black_start:([0-9.]+)", r"black_end:([0-9.]+)", r"black_duration:([0-9.]+)"
    )
    deep["frozen_runs"] = parse_intervals(
        txt, r"freeze_start:\s*([0-9.]+)", r"freeze_end:\s*([0-9.]+)", r"freeze_duration:\s*([0-9.]+)"
    )

    # 2. Single-frame flash / luma spike detector (catches 1-2 frame white/black edit glitches)
    lumas = []
    for _, g in frames(path, v, 0, None, small=160):
        lumas.append(float(g.mean()))
    flashes = []
    if len(lumas) >= 3:
        arr = np.asarray(lumas, dtype=np.float64)
        for i in range(1, len(arr) - 1):
            nbr = 0.5 * (arr[i - 1] + arr[i + 1])
            step_l = abs(arr[i] - arr[i - 1])
            step_r = abs(arr[i] - arr[i + 1])
            if step_l > 42 and step_r > 42 and abs(arr[i] - nbr) > 42:
                flashes.append({"frame": i, "seconds": round(i / float(fps), 3), "luma_spike": round(float(arr[i] - nbr), 1)})
    deep["flash_frames"] = flashes[:30]

    # 3. Audio RMS-envelope lull scan + butt-splice click detection
    deep["rms_lulls"] = []
    deep["splice_clicks"] = []
    if has_audio:
        sr = 24000
        y, _ = decode_audio_f32(path, rate=sr, channels=1)
        win = int(sr * 0.05)  # 50ms windows
        if len(y) >= win * 4:
            n_win = len(y) // win
            blocks = y[: n_win * win].reshape(n_win, win)
            rms = np.sqrt(np.mean(blocks * blocks, axis=1) + 1e-12)
            db = 20.0 * np.log10(rms)
            # Active speech/music level = 85th percentile; flag lulls > 0.65s sitting below -32 dBFS & 16 dB under active
            active_db = float(np.percentile(db, 85))
            lull_thresh = min(-30.0, active_db - 16.0)
            low = db < lull_thresh
            run_start = None
            lulls = []
            for idx, is_low in enumerate(low):
                if is_low and run_start is None:
                    run_start = idx
                elif not is_low and run_start is not None:
                    dur = (idx - run_start) * 0.05
                    if dur >= 0.65:
                        lulls.append(
                            {
                                "start": round(run_start * 0.05, 3),
                                "end": round(idx * 0.05, 3),
                                "duration": round(dur, 3),
                                "mean_db": round(float(db[run_start:idx].mean()), 1),
                            }
                        )
                    run_start = None
            deep["rms_lulls"] = lulls[:30]

            # Butt-splice click detector: sharp 1-sample derivative discontinuity exceeding local 20ms neighborhood
            dy = np.abs(np.diff(y))
            local_win = int(sr * 0.02)
            kernel = np.ones(local_win) / local_win
            local_mad = np.convolve(dy, kernel, mode="same") + 1e-4
            ratio = dy / local_mad
            cand = np.where((dy > 0.18) & (ratio > 26.0))[0]
            clicks = []
            last_c = -sr
            for c in cand:
                if c - last_c > int(sr * 0.08):
                    clicks.append({"seconds": round(float(c / sr), 4), "jump": round(float(dy[c]), 4), "ratio": round(float(ratio[c]), 1)})
                    last_c = int(c)
            deep["splice_clicks"] = clicks[:30]
    return deep


def write_inspect_packet(path, v, fps, has_audio, span, out_dir):
    """Build a Layer-4 inspection packet: contact sheet + waveform PNG + JSON stats."""
    lo, hi = (float(x) for x in span.split(":"))
    if lo < 0 or hi <= lo:
        raise ValueError("Use --inspect START:END in seconds with END > START")
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=False)
    f0 = max(0, int(round(lo * float(fps))))
    f1 = max(f0 + 1, int(round(hi * float(fps))))
    imgs = []
    step = max(1, (f1 - f0) // 12)
    for idx, img in frames(path, v, f0, f1):
        if (idx - f0) % step == 0 and len(imgs) < 12:
            h, w = img.shape[:2]
            scl = min(320 / w, 320 / h, 1.0)
            thumb = cv.resize(img, (round(w * scl), round(h * scl)), interpolation=cv.INTER_AREA)
            tile = cv.copyMakeBorder(thumb, 4, 28, 2, 2, cv.BORDER_CONSTANT, value=(20, 20, 20))
            cv.putText(
                tile,
                f"f{idx} {idx / float(fps):.2f}s",
                (8, tile.shape[0] - 8),
                cv.FONT_HERSHEY_SIMPLEX,
                0.48,
                (160, 220, 255),
                1,
                cv.LINE_AA,
            )
            imgs.append(tile)
    if not imgs:
        raise ValueError("No frames decoded in inspect window")
    cols = min(4, len(imgs))
    rows = (len(imgs) + cols - 1) // cols
    blank = np.full_like(imgs[0], 20)
    while len(imgs) < rows * cols:
        imgs.append(blank)
    grid = np.vstack([np.hstack(imgs[r * cols : (r + 1) * cols]) for r in range(rows)])
    sheet_path = out_dir / "contact-sheet.jpg"
    with sheet_path.open("xb") as f:
        f.write(cv.imencode(".jpg", grid, [cv.IMWRITE_JPEG_QUALITY, 94])[1].tobytes())
    packet = {"window": [lo, hi], "frames": [f0, f1], "contact_sheet": str(sheet_path)}
    if has_audio:
        y, _ = decode_audio_f32(path, rate=24000, channels=1, start=lo, duration=hi - lo)
        W, H = 1000, 220
        canvas = np.full((H, W, 3), 18, dtype=np.uint8)
        cv.line(canvas, (0, H // 2), (W, H // 2), (55, 55, 55), 1)
        if len(y) > 0:
            bins = np.array_split(y, W)
            for x_i, seg in enumerate(bins):
                if len(seg) == 0:
                    continue
                ymin = int(H * (0.5 - 0.45 * float(seg.max())))
                ymax = int(H * (0.5 - 0.45 * float(seg.min())))
                cv.line(canvas, (x_i, ymin), (x_i, ymax), (110, 215, 255), 1)
            peak_db = round(float(20 * np.log10(max(1e-9, float(np.max(np.abs(y)))))), 2)
            rms_db = round(float(20 * np.log10(max(1e-9, float(np.sqrt(np.mean(y * y)))))), 2)
            packet["audio_window"] = {"peak_dbfs": peak_db, "rms_dbfs": rms_db}
        wave_path = out_dir / "waveform.png"
        with wave_path.open("xb") as f:
            f.write(cv.imencode(".png", canvas)[1].tobytes())
        packet["waveform"] = str(wave_path)
    (out_dir / "packet.json").write_text(json.dumps(packet, indent=2), encoding="utf8")
    return packet


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("--fps", type=Fraction)
    p.add_argument("--frames", type=int)
    p.add_argument("--audio", action="store_true")
    p.add_argument("--size")
    p.add_argument("--peak", type=float, help="Warn above this measured true peak in dBTP")
    p.add_argument("--lufs", type=float, help="Target integrated LUFS (warn if >2.5 LU off)")
    p.add_argument("--deep", action="store_true", help="Run black/freeze/flash/RMS-lull/click scan")
    p.add_argument("--anchors", type=Path, help="Verify each declared title and prop against a matched clean pass")
    p.add_argument("--sequence", type=Path, help="Audit 1-by-1 house-wise/clip-wise order and emotional pacing plan JSON")
    p.add_argument("--stability", action="store_true", help="Require a smooth, fully tracked export")
    p.add_argument("--strict", action="store_true",
                   help="Deep scan, stability and attachment inventory. Stop on any warning. Requires --holds.")
    p.add_argument("--holds", type=int, help="Number of settled title and prop holds in the edit, 0 if none")
    p.add_argument("--cuts", help="Comma-separated first frames after cuts. Enables stability verification")
    p.add_argument("--inspect", help="Build Layer-4 packet for START:END seconds")
    p.add_argument("--out", help="Fresh directory for --inspect packet")
    a = p.parse_args()
    if a.strict:
        a.stability = a.deep = True
        if a.holds is None:
            raise ValueError("Count title and prop holds from the timeline. Supply --holds N, 0 for none.")
    if a.holds is not None and a.holds < 0:
        raise ValueError("Hold count cannot be negative")
    path, doc = probe(a.source)
    v, fps = video(doc)
    audio = [x for x in doc["streams"] if x["codec_type"] == "audio"]
    size = f"{v['width']}x{v['height']}"
    bad = []
    review = []
    if a.size and size != a.size.lower():
        bad.append("Check stored frame size")
    if a.fps and abs(float(a.fps - fps)) > 0.0001:
        bad.append("Cadence differs from brief")
    if a.audio and not audio:
        bad.append("Missing audio")
    color = {
        k: v.get(k) for k in ("color_space", "color_transfer", "color_primaries", "color_range")
    }
    if any(
        color[k] in (None, "unknown", "unspecified")
        for k in ("color_space", "color_transfer", "color_primaries")
    ):
        review.append("Incomplete color tags. Verify the intended transform before retagging.")
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-xerror",
        "-i",
        str(path),
        "-map",
        "0:" + str(v["index"]),
        "-map",
        "0:a?",
        "-f",
        "null",
        "-",
    ]
    result = sp.run(cmd, capture_output=True)
    if result.returncode:
        bad.append(result.stderr[-900:].decode(errors="replace") or "Decode failed")
    grid = timing(path, v, fps)
    if grid["irregular"] or (grid["max_grid_error_frames"] or 0) > 0.12:
        review.append("Nonuniform presentation times. Check VFR or dropped frames.")
    if a.frames is not None and a.frames != grid["frames"]:
        bad.append("Frame count differs")
    notes = []
    for j, track in enumerate(audio):
        metrics = {
            k: track.get(k)
            for k in ("codec_name", "channels", "sample_rate", "start_time", "duration")
        }
        for field in ("duration", "start_time"):
            if field in track and field in v:
                delta = float(track[field]) - float(v[field])
                if abs(delta) > 1 / float(fps):
                    review.append(f"Audio {j} {field} differs by {delta:.4f}s")
        m = sp.run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-nostats",
                "-i",
                str(path),
                "-map",
                f"0:a:{j}",
                "-af",
                "ebur128=peak=true:framelog=verbose",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
        )
        summary = m.stderr.decode(errors="replace").split("Summary:")[-1]
        for k, pattern in [("LUFS", r"I:\s+([-.\d]+) LUFS"), ("dBTP", r"Peak:\s+([-.\d]+) dBFS")]:
            match = re.search(pattern, summary)
            if match:
                metrics[k] = float(match[1])
        if m.returncode or "dBTP" not in metrics:
            review.append(f"Audio {j} silent or meter unavailable")
        else:
            if a.peak is not None and metrics["dBTP"] > a.peak:
                review.append(f"Audio {j} exceeds peak target")
            if a.lufs is not None and "LUFS" in metrics and abs(metrics["LUFS"] - a.lufs) > 2.5:
                review.append(f"Audio {j} loudness {metrics['LUFS']} LUFS off target {a.lufs} LUFS")
        notes.append(metrics)

    report = {
        "file": path.name,
        "stored_size": size,
        "fps": str(fps),
        "timing": grid,
        "color": color,
        "decoded": result.returncode == 0,
        "audio": notes,
        "errors": bad,
        "review": review,
    }
    report["stability"] = {"status": "NOT_CHECKED"}
    if a.stability or a.cuts is not None:
        from motion import parse_cuts, scan

        measured, _ = scan(path, v, fps, cuts=parse_cuts(a.cuts or ""))
        if (grid["irregular"] or grid["max_grid_error_frames"] > 0.12
                or measured["end"] != grid["frames"]):
            measured["status"] = "UNVERIFIED"
        report["stability"] = measured
        if measured["status"] != "PASS":
            bad.append(f"Stability {measured['status']}. Check motion, tracking, freezes and cut frames.")
    sidecar = path.with_suffix(".anchors.json")
    manifest = a.anchors or (sidecar if (a.deep or a.holds is not None) and sidecar.is_file() else None)
    report["attachments"] = {"status": "NOT_CHECKED"}
    if a.holds is not None:
        report["expected_holds"] = a.holds
        if manifest is None and a.holds:
            bad.append("Missing attachment manifest. Supply --anchors or a matching .anchors.json sidecar.")
        elif manifest is None:
            report["attachments"] = {"status": "NONE_DECLARED"}
    if manifest is not None:
        from anchors import audit

        result = audit(path, v, fps, grid, manifest)
        report["attachments"] = result
        if a.holds is not None and len(result["items"]) != a.holds:
            bad.append("Attachment count differs from the timeline inventory")
        for item in result["items"]:
            if item["status"] in ("FAIL", "UNVERIFIED"):
                bad.append(f"Attachment {item['name']}: {item['status']}. Inspect drift and missing frames.")
            elif item["status"] == "REVIEW":
                review.append(f"Inspect attachment {item['name']} at frame {item['worst_frame']}")
    seq_sidecar = path.with_suffix(".sequence.json")
    seq_plan = a.sequence or (seq_sidecar if a.deep and seq_sidecar.is_file() else None)
    report["sequence"] = {"status": "NOT_CHECKED"}
    if seq_plan is not None:
        from sequence import audit_plan

        seq_res = audit_plan(seq_plan)
        report["sequence"] = seq_res
        for item in seq_res["issues"]:
            prefix = f"Sequence shot #{item['shot_index']}" if "shot_index" in item else "Sequence"
            msg = f"{prefix} [{item['code']}]: {item['message']}"
            if item["severity"] == "FAIL":
                bad.append(msg)
            else:
                review.append(msg)
    if a.deep:
        deep = deep_scan(path, v, fps, bool(audio))
        report["deep"] = deep
        if deep["black_frames"]:
            review.append(f"Detected {len(deep['black_frames'])} black frame interval(s)")
        if deep["frozen_runs"]:
            review.append(f"Detected {len(deep['frozen_runs'])} frozen frame run(s)")
        if deep["flash_frames"]:
            review.append(f"Detected {len(deep['flash_frames'])} single-frame flash spike(s)")
        if deep["rms_lulls"]:
            review.append(f"Detected {len(deep['rms_lulls'])} RMS dead-air lull(s)")
        if deep["splice_clicks"]:
            review.append(f"Detected {len(deep['splice_clicks'])} potential splice click(s)")
    if a.inspect:
        if not a.out:
            raise ValueError("Supply --out DIR when using --inspect")
        report["inspect_packet"] = write_inspect_packet(path, v, fps, bool(audio), a.inspect, a.out)

    if review and a.strict:
        bad.append("Strict review pending. Resolve the listed warnings before sign-off.")
    report["verdict"] = "FAIL" if bad else ("PASS_WITH_WARNINGS" if review else "PASS")
    print(json.dumps(report, indent=2))
    if bad:
        sys.exit(1)


if __name__ == "__main__":
    cli(main)
