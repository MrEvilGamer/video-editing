"""Shared local media I/O for SDR shot proofs. No project or source mutation."""

import json
import os
import subprocess as sp
import sys
import uuid
from fractions import Fraction
from pathlib import Path

import cv2 as cv
import numpy as np

cv.setNumThreads(3)


def run(args):
    return sp.run(args, check=True, stdout=sp.PIPE).stdout


def probe(path):
    p = Path(path).resolve(strict=True)
    doc = json.loads(
        run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(p)])
    )
    return p, doc


def video(doc):
    v = next(
        (
            s
            for s in doc["streams"]
            if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if not v:
        raise ValueError("No video found")
    for field in ("avg_frame_rate", "r_frame_rate"):
        if v.get(field) not in (None, "0/0", "0/1"):
            fps = Fraction(v[field])
            if fps > 0:
                return v, fps
    raise ValueError("Unknown frame rate")


def timing(path, v, fps):
    data = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            str(v["index"]),
            "-show_frames",
            "-show_entries",
            "frame=best_effort_timestamp_time",
            "-of",
            "csv=p=0",
            str(path),
        ]
    )
    ts = []
    for row in data.splitlines():
        try:
            ts.append(float(row.split(b",")[0]))
        except ValueError:
            continue
    if len(ts) < 2:
        return {"frames": len(ts), "irregular": None, "max_grid_error_frames": None}
    err = (np.asarray(ts) - ts[0]) * float(fps) - np.arange(len(ts))
    return {
        "frames": len(ts),
        "irregular": int(np.sum(np.abs(np.diff(err)) > 0.12)),
        "max_grid_error_frames": round(float(max(abs(err))), 4),
    }


def aperture(v):
    rot = next((x["rotation"] for x in v.get("side_data_list", []) if "rotation" in x), 0)
    wh = (v["width"], v["height"])
    return wh[::-1] if int(rot) % 180 else wh


def frames(path, v, first, stop, small=0):
    """Count decoded frames, including preroll. End is exclusive."""
    w, h = aperture(v)
    factor = min(1, small / max(w, h)) if small else 1
    W, H = max(1, round(w * factor)), max(1, round(h * factor))
    trim = f"trim=start_frame={first}" + (f":end_frame={stop}" if stop is not None else "")
    matrix = ":in_color_matrix=bt709" if v.get("color_space") == "bt709" else ""
    fmt = "gray" if small else "bgr24"
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "4",
        "-i",
        str(path),
        "-map",
        "0:" + str(v["index"]),
        "-vf",
        f"{trim},scale={W}:{H}:flags=area{matrix}",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-pix_fmt",
        fmt,
        "pipe:1",
    ]
    proc = sp.Popen(cmd, stdout=sp.PIPE)
    shape = (H, W) if small else (H, W, 3)
    n = int(np.prod(shape))
    try:
        i = first
        while True:
            buf = proc.stdout.read(n)
            if not buf:
                break
            if len(buf) != n:
                raise ValueError("Short frame")
            yield i, np.frombuffer(buf, dtype=np.uint8).reshape(shape)
            i += 1
        if proc.wait() != 0 or i == first or (stop is not None and i != stop):
            raise ValueError(f"Decode failed or source too short. Stopped at {i}")
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        proc.wait()


def render(path, doc, dest, first, stop, draw, wh=None):
    """Write a fresh MP4, preserving CFR and first audio when suitable."""
    v, fps = video(doc)
    out = Path(dest).resolve()
    if out.exists() or out.suffix.lower() != ".mp4" or not out.parent.is_dir():
        raise ValueError("Choose a NEW .mp4 in an existing directory")
    if first < 0 or stop <= first:
        raise ValueError("Invalid range")
    if (
        v.get("color_space") != "bt709"
        or v.get("color_transfer") != "bt709"
        or v.get("color_primaries") != "bt709"
    ):
        raise ValueError(
            "Proof output needs explicitly tagged Rec.709. Confirm and conform in the editor."
        )
    if v.get("pix_fmt") not in (
        "yuv420p",
        "yuvj420p",
        "yuv422p",
        "yuvj422p",
        "yuv444p",
        "yuvj444p",
    ) or v.get("sample_aspect_ratio", "1:1") not in ("1:1", "N/A"):
        raise ValueError("Use a managed 8-bit square-pixel SDR copy for these proofs")
    if v.get("field_order", "progressive") not in ("progressive", "unknown"):
        raise ValueError("Deinterlace source first")
    rate = timing(path, v, fps)
    if rate["irregular"] != 0 or rate["max_grid_error_frames"] > 0.12 or stop > rate["frames"]:
        raise ValueError("Check range, timestamp gaps or variable frame rate before rendering")
    audio = next((a for a in doc["streams"] if a["codec_type"] == "audio"), None)
    w, h = wh or aperture(v)
    if w % 2 or h % 2:
        raise ValueError("Output width and height must be even")
    tmp = out.with_name("." + uuid.uuid4().hex + ".mp4")
    args = [
        "ffmpeg",
        "-nostdin",
        "-n",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{w}x{h}",
        "-framerate",
        str(fps),
        "-i",
        "pipe:0",
    ]
    if audio:
        if abs(float(audio.get("start_time", 0)) - float(v.get("start_time", 0))) > 0.005:
            raise ValueError("Resolve source start offsets before rendering")
        args += [
            "-ss",
            str(float(first / fps)),
            "-t",
            str(float((stop - first) / fps)),
            "-i",
            str(path),
            "-map",
            "0:v",
            "-map",
            "1:a:0",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
        ]
    args += [
        "-vf",
        (
            "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
            "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
        ),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "15",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    try:
        with sp.Popen(args, stdin=sp.PIPE) as proc:
            for i, x in frames(path, v, first, stop):
                img = draw(i, x)
                if img.shape != (h, w, 3) or img.dtype != np.uint8:
                    raise ValueError("Bad output frame")
                proc.stdin.write(np.ascontiguousarray(img))
            proc.stdin.close()
            if proc.wait() != 0:
                raise ValueError("Encoder failed")
        ev, ef = video(probe(tmp)[1])
        if int(ev.get("nb_frames", 0)) != stop - first or ef != fps:
            raise ValueError("Encoded frame count or cadence differs")
        if any(ev.get(k) != "bt709" for k in ("color_space", "color_transfer", "color_primaries")):
            raise ValueError("Incorrect Rec.709 proof metadata")
        os.link(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    return str(out)


def cli(fn):
    try:
        fn()
    except (
        ValueError,
        OSError,
        sp.CalledProcessError,
        KeyError,
        ZeroDivisionError,
        cv.error,
    ) as ex:
        sys.exit(str(ex))
