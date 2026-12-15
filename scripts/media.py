"""Shared local media I/O for SDR shot proofs and synthesized video/audio. No source mutation."""

import json
import os
import subprocess as sp
import sys
import uuid
import wave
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


def decode_audio_f32(path, rate=48000, channels=1, start=0.0, duration=None):
    """Decode first audio stream to float32 numpy array shape (N,) for mono or (N, C)."""
    p, doc = probe(path)
    track = next((s for s in doc["streams"] if s["codec_type"] == "audio"), None)
    if not track:
        raise ValueError("No audio stream")
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-ss",
        str(float(start)),
        "-i",
        str(p),
        "-map",
        "0:a:0",
    ]
    if duration is not None:
        cmd += ["-t", str(float(duration))]
    cmd += ["-ac", str(int(channels)), "-ar", str(int(rate)), "-f", "f32le", "pipe:1"]
    raw = np.frombuffer(run(cmd), "<f4")
    if channels > 1:
        n = (len(raw) // channels) * channels
        raw = raw[:n].reshape(-1, channels)
    return raw.copy(), float(track.get("start_time", 0))


def write_wav_i16(dest, samples, rate=48000):
    """Atomically write a fresh 16-bit PCM WAV file (mono 1D or stereo 2D float in [-1, 1])."""
    out = Path(dest).resolve()
    if out.exists() or out.suffix.lower() != ".wav" or not out.parent.is_dir():
        raise ValueError("Choose a NEW .wav in an existing directory")
    arr = np.asarray(samples, dtype=np.float64)
    if arr.ndim == 1:
        channels = 1
    elif arr.ndim == 2 and arr.shape[1] in (1, 2):
        channels = arr.shape[1]
    else:
        raise ValueError("Expected 1D mono or (N, 2) stereo audio")
    clipped = np.rint(np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2")
    tmp = out.with_name("." + uuid.uuid4().hex + ".wav")
    try:
        with wave.open(str(tmp), "wb") as f:
            f.setnchannels(channels)
            f.setsampwidth(2)
            f.setframerate(int(rate))
            f.writeframes(clipped.tobytes())
        os.link(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    return str(out)


def render_sequence(dest, fps, wh, frame_iter, audio_path=None, audio_offset=0.0, crf=15):
    """Write a fresh Rec.709 H.264 MP4 from any BGR24 uint8 frame iterator."""
    out = Path(dest).resolve()
    if out.exists() or out.suffix.lower() != ".mp4" or not out.parent.is_dir():
        raise ValueError("Choose a NEW .mp4 in an existing directory")
    w, h = int(wh[0]), int(wh[1])
    if w % 2 or h % 2 or w < 16 or h < 16:
        raise ValueError("Output width and height must be even and at least 16px")
    fps = Fraction(fps)
    if fps <= 0:
        raise ValueError("Positive frame rate required")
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
    if audio_path is not None:
        args += [
            "-ss",
            str(float(audio_offset)),
            "-i",
            str(Path(audio_path).resolve(strict=True)),
            "-map",
            "0:v",
            "-map",
            "1:a:0",
            "-af",
            "apad",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-shortest",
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
        str(int(crf)),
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
    count = 0
    try:
        with sp.Popen(args, stdin=sp.PIPE) as proc:
            for img in frame_iter:
                if img.shape != (h, w, 3) or img.dtype != np.uint8:
                    raise ValueError("Bad output frame")
                proc.stdin.write(np.ascontiguousarray(img))
                count += 1
            proc.stdin.close()
            if proc.wait() != 0 or count == 0:
                raise ValueError("Encoder failed or empty frame sequence")
        ev, ef = video(probe(tmp)[1])
        if int(ev.get("nb_frames", 0)) != count or ef != fps:
            raise ValueError("Encoded frame count or cadence differs")
        if any(ev.get(k) != "bt709" for k in ("color_space", "color_transfer", "color_primaries")):
            raise ValueError("Incorrect Rec.709 proof metadata")
        os.link(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    return str(out), count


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
