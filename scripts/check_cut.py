"""Verify a movie, its timestamps, audio and color. No media is written."""

import argparse
import re

from media import Fraction, cli, json, probe, sp, sys, timing, video


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("--fps", type=Fraction)
    p.add_argument("--frames", type=int)
    p.add_argument("--audio", action="store_true")
    p.add_argument("--size")
    p.add_argument("--peak", type=float, help="Warn above this measured true peak in dBTP")
    a = p.parse_args()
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
        elif a.peak is not None and metrics["dBTP"] > a.peak:
            review.append(f"Audio {j} exceeds peak target")
        notes.append(metrics)
    print(
        json.dumps(
            {
                "file": path.name,
                "stored_size": size,
                "fps": str(fps),
                "timing": grid,
                "color": color,
                "decoded": result.returncode == 0,
                "audio": notes,
                "errors": bad,
                "review": review,
            },
            indent=2,
        )
    )
    if bad:
        sys.exit(1)


if __name__ == "__main__":
    cli(main)
