"""Dual-pass silence/RMS + transcript rough-cut planner, word timestamp remapper and EDL assembler."""

import argparse
import re
import subprocess as sp
import tempfile
from pathlib import Path

from media import aperture, cli, decode_audio_f32, json, np, probe, video

PRESETS = {
    "reel": {"max_pause": 0.35, "pause_keep": 0.14, "pad_before": 0.06, "pad_after": 0.08, "scene_in": 0.12, "scene_out": 0.18},
    "tutorial": {"max_pause": 0.50, "pause_keep": 0.30, "pad_before": 0.08, "pad_after": 0.12, "scene_in": 0.35, "scene_out": 0.45},
    "vlog": {"max_pause": 1.00, "pause_keep": 0.60, "pad_before": 0.08, "pad_after": 0.12, "scene_in": 0.50, "scene_out": 0.60},
    "doc": {"max_pause": 1.40, "pause_keep": 0.85, "pad_before": 0.10, "pad_after": 0.15, "scene_in": 0.60, "scene_out": 0.75},
}


def merge_intervals(spans, tol=0.02):
    if not spans:
        return []
    spans = sorted(spans, key=lambda x: x[0])
    out = [list(spans[0])]
    for s, e in spans[1:]:
        if s <= out[-1][1] + tol:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(round(s, 4), round(e, 4)) for s, e in out]


def detect_silences(path, noise_db=-40.0, min_dur=0.25):
    """Combine FFmpeg silencedetect AND RMS-envelope lull detection (catches breathy gaps)."""
    res = sp.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-nostats",
            "-i",
            str(path),
            "-af",
            f"silencedetect=noise={noise_db}dB:d={min_dur}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    txt = res.stderr.decode(errors="replace")
    starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", txt)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", txt)]
    spans = [(s, ends[i]) for i, s in enumerate(starts) if i < len(ends)]

    # Pass 2: RMS-envelope lull detection at 25ms steps
    sr = 16000
    y, _ = decode_audio_f32(path, rate=sr, channels=1)
    hop = int(sr * 0.025)
    if len(y) >= hop * 8:
        n_b = len(y) // hop
        blocks = y[: n_b * hop].reshape(n_b, hop)
        rms = np.sqrt(np.mean(blocks * blocks, axis=1) + 1e-12)
        db = 20.0 * np.log10(rms)
        active = float(np.percentile(db, 85))
        thresh = max(noise_db, min(-28.0, active - 18.0))
        low = db < thresh
        st = None
        for idx, is_low in enumerate(low):
            if is_low and st is None:
                st = idx
            elif not is_low and st is not None:
                dur = (idx - st) * 0.025
                if dur >= min_dur:
                    spans.append((st * 0.025, idx * 0.025))
                st = None
        if st is not None and (len(low) - st) * 0.025 >= min_dur:
            spans.append((st * 0.025, len(low) * 0.025))
    return merge_intervals(spans, tol=0.03), len(y) / sr


def load_words(words_path):
    """Accept flat list [{word,start,end}], {words:[...]}, or Whisper {segments:[{words:[...]}]}."""
    data = json.loads(Path(words_path).read_text(encoding="utf-8-sig"))
    raw = []
    if isinstance(data, list):
        raw = data
    elif "words" in data:
        raw = data["words"]
    elif "segments" in data:
        for seg in data["segments"]:
            raw.extend(seg.get("words", []))
    words = []
    for item in raw:
        text = str(item.get("word") or item.get("text") or "").strip()
        if not text:
            continue
        words.append({"word": text, "start": float(item["start"]), "end": float(item["end"])})
    return sorted(words, key=lambda w: w["start"])


def silence_overlap_fraction(t0, t1, silences):
    span = max(1e-6, t1 - t0)
    ov = 0.0
    for s0, s1 in silences:
        a = max(t0, s0)
        b = min(t1, s1)
        if b > a:
            ov += b - a
    return ov / span


def plan_from_words(words, silences, dur, cfg):
    if not words:
        return plan_from_silences(silences, dur, cfg)
    cuts = []
    seg_start = max(0.0, words[0]["start"] - cfg["scene_in"])
    for a, b in zip(words, words[1:]):
        gap = b["start"] - a["end"]
        if gap > cfg["max_pause"] and silence_overlap_fraction(a["end"], b["start"], silences) >= 0.70:
            # 40% before / 60% after kept pause split
            left_keep = max(cfg["pad_after"], cfg["pause_keep"] * 0.40)
            right_keep = max(cfg["pad_before"], cfg["pause_keep"] * 0.60)
            seg_end = min(b["start"], a["end"] + left_keep)
            if seg_end > seg_start + 0.08:
                cuts.append((seg_start, seg_end))
            seg_start = max(a["end"], b["start"] - right_keep)
    seg_end = min(dur, words[-1]["end"] + cfg["scene_out"])
    if seg_end > seg_start + 0.08:
        cuts.append((seg_start, seg_end))
    return cuts


def plan_from_silences(silences, dur, cfg):
    """Shorten every silence longer than max_pause down to pause_keep (40/60 split)."""
    keeps = []
    cursor = 0.0
    for s0, s1 in silences:
        gap = s1 - s0
        if gap > cfg["max_pause"]:
            end_here = min(s1, s0 + cfg["pause_keep"] * 0.40)
            if end_here > cursor + 0.08:
                keeps.append((cursor, end_here))
            cursor = max(s0, s1 - cfg["pause_keep"] * 0.60)
    if dur > cursor + 0.08:
        keeps.append((cursor, dur))
    return keeps or [(0.0, dur)]


def build_edl(source_path, segments, fps_f, words, zoom_alt):
    edl = []
    out_cursor = 0.0
    for idx, (s0, s1) in enumerate(segments):
        # Snap to frame boundaries (floor start, ceil end)
        f0 = max(0, int(np.floor(s0 * fps_f)))
        f1 = max(f0 + 1, int(np.ceil(s1 * fps_f)))
        t0, t1 = f0 / fps_f, f1 / fps_f
        z = zoom_alt if (zoom_alt > 1.0 and idx % 2 == 1) else 1.0
        edl.append(
            {
                "id": f"seg_{idx + 1:03d}",
                "source": str(source_path),
                "in": round(t0, 6),
                "out": round(t1, 6),
                "in_frame": f0,
                "out_frame": f1,
                "timeline_in": round(out_cursor, 6),
                "timeline_out": round(out_cursor + (t1 - t0), 6),
                "zoom": z,
            }
        )
        out_cursor += t1 - t0

    # Remap word timestamps through the EDL so captions/SFX stay frame-locked!
    remapped = []
    for w in words:
        mid = 0.5 * (w["start"] + w["end"])
        for seg in edl:
            if seg["in"] <= mid <= seg["out"]:
                off = seg["timeline_in"] - seg["in"]
                remapped.append(
                    {
                        "word": w["word"],
                        "start": round(max(seg["timeline_in"], w["start"] + off), 4),
                        "end": round(min(seg["timeline_out"], w["end"] + off), 4),
                        "segment_id": seg["id"],
                    }
                )
                break
    return edl, remapped, round(out_cursor, 4)


def assemble_edl(edl, dest, w, h, fps):
    """Frame-accurate assembly with optional zoom punch-ins and 20ms audio crossfades (zero clicks)."""
    out = Path(dest).resolve()
    if out.exists() or out.suffix.lower() != ".mp4" or not out.parent.is_dir():
        raise ValueError("Choose a NEW .mp4 for --assemble")
    src = edl[0]["source"]
    with tempfile.TemporaryDirectory() as td:
        part_files = []
        for idx, seg in enumerate(edl):
            part = Path(td) / f"p{idx:04d}.mp4"
            dur = seg["out"] - seg["in"]
            vf_parts = [f"trim=start={seg['in']:.6f}:end={seg['out']:.6f},setpts=PTS-STARTPTS"]
            if seg["zoom"] > 1.001:
                z = seg["zoom"]
                cw = 2 * round(w / z / 2)
                ch = 2 * round(h / z / 2)
                vf_parts.append(f"crop={cw}:{ch}:(iw-{cw})/2:(ih-{ch})/2,scale={w}:{h}:flags=lanczos")
            vf_parts.append(
                "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
            )
            fade = min(0.015, dur * 0.25)
            af = (
                f"atrim=start={seg['in']:.6f}:end={seg['out']:.6f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d={fade:.4f},afade=t=out:st={max(0.0, dur - fade):.4f}:d={fade:.4f}"
            )
            sp.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-nostdin",
                    "-y",
                    "-i",
                    src,
                    "-vf",
                    ",".join(vf_parts),
                    "-af",
                    af,
                    "-r",
                    str(fps),
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "15",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "256k",
                    "-ar",
                    "48000",
                    "-color_primaries",
                    "bt709",
                    "-color_trc",
                    "bt709",
                    "-colorspace",
                    "bt709",
                    str(part),
                ],
                check=True,
            )
            part_files.append(part)
        lst = Path(td) / "concat.txt"
        lst.write_text("\n".join(f"file '{p.as_posix()}'" for p in part_files), encoding="utf8")
        sp.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-n", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out)],
            check=True,
        )
    return str(out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("--preset", choices=sorted(PRESETS), default="vlog")
    p.add_argument("--words", type=Path, help="Optional word-level Whisper JSON")
    p.add_argument("--noise-db", type=float, default=-40.0)
    p.add_argument("--zoom-alt", type=float, default=1.075, help="Alternating jump-cut punch-in zoom (1.0 disables)")
    p.add_argument("--edl", required=True, type=Path, help="New JSON path for planned EDL")
    p.add_argument("--out-words", type=Path, help="Optional new JSON path for remapped word timestamps")
    p.add_argument("--assemble", type=Path, help="Optional new .mp4 path to render the assembled cut")
    a = p.parse_args()

    path, doc = probe(a.source)
    v, fps = video(doc)
    w, h = aperture(v)
    if a.edl.exists():
        raise ValueError("Choose a NEW path for --edl")
    silences, audio_dur = detect_silences(path, noise_db=a.noise_db)
    words = load_words(a.words) if a.words else []
    cfg = PRESETS[a.preset]
    segments = plan_from_words(words, silences, audio_dur, cfg) if words else plan_from_silences(silences, audio_dur, cfg)
    edl, remapped, out_dur = build_edl(path, segments, float(fps), words, a.zoom_alt)
    payload = {
        "preset": a.preset,
        "fps": str(fps),
        "size": [w, h],
        "source_duration_s": round(audio_dur, 4),
        "edited_duration_s": out_dur,
        "time_saved_s": round(max(0.0, audio_dur - out_dur), 4),
        "segments": edl,
    }
    a.edl.write_text(json.dumps(payload, indent=2), encoding="utf8")
    if a.out_words:
        if a.out_words.exists():
            raise ValueError("Choose a NEW path for --out-words")
        a.out_words.write_text(json.dumps(remapped, indent=2), encoding="utf8")
    assembled = assemble_edl(edl, a.assemble, w, h, fps) if a.assemble else None
    print(
        json.dumps(
            {
                "edl": str(a.edl.resolve()),
                "preset": a.preset,
                "segments": len(edl),
                "source_duration_s": payload["source_duration_s"],
                "edited_duration_s": out_dur,
                "time_saved_s": payload["time_saved_s"],
                "remapped_words": len(remapped),
                "assembled": assembled,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    cli(main)
