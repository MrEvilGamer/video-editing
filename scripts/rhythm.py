"""Measure audio accents, mark confirmed events and compare clocks. Times in seconds."""

import argparse
import csv
import math
from fractions import Fraction
from pathlib import Path

from media import cli, json, np, probe, run
from scipy.signal import correlate, find_peaks

RATE = 12000


def audio(path, start, duration):
    if start < 0 or duration <= 0 or duration > 1800:
        raise ValueError("Choose a positive section up to 30 minutes")
    path, doc = probe(path)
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
        str(path),
        "-map",
        "0:a:0",
        "-t",
        str(float(duration)),
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-f",
        "f32le",
        "pipe:1",
    ]
    return np.frombuffer(run(cmd), "<f4"), float(track.get("start_time", 0))


def onsets(x):
    if len(x) < RATE // 4:
        raise ValueError("Section too short to analyze")
    # 5ms hop and 32ms Hann window. Positive changes in log spectral magnitude.
    v = np.lib.stride_tricks.sliding_window_view(x, 384)[::60]
    window = np.hanning(384)
    last = None
    rows = []
    for j in range(0, len(v), 1500):
        z = np.log1p(abs(np.fft.rfft(v[j : j + 1500] * window)) * 8)
        bands = z[:, 1:]
        change = np.diff(bands, axis=0, prepend=last if last is not None else bands[:1])
        last = bands[-1:]
        rows.append(np.maximum(change, 0).mean(1))
    energy = np.concatenate(rows)
    d = np.percentile(energy, 90)
    peaks = find_peaks(energy, distance=14, prominence=max(0.00001, d * 0.48))[0]
    strengths = energy[peaks] / max(0.00001, d)
    guesses = []
    if len(energy) > 800 and d > 0:
        sig = energy - energy.mean()
        ac = correlate(sig, sig, method="fft")[len(sig) - 1 :]
        idx = find_peaks(ac)[0]
        idx = [int(j) for j in idx if 60 <= j <= 200 and ac[j] > 0]
        for j in sorted(idx, key=lambda i: -ac[i])[:5]:
            guesses.append(
                {"bpm": round(12000 / j, 2), "relative_correlation": round(float(ac[j] / ac[0]), 3)}
            )
    return (peaks * 60 + 192) / RATE, strengths, guesses


def cues(a):
    fps = Fraction(a.fps)
    if fps <= 0 or a.rate <= 0 or a.division < 1:
        raise ValueError("Check fps, sample rate and subdivision")
    x, offset = audio(a.source, a.start, a.duration)
    tt, ss, guess = onsets(x)
    begin = Fraction(str(a.start))
    end = begin + Fraction(len(x), RATE)
    tt += float(begin)
    rows = []

    def add(t, kind, label, score=""):
        if t < begin or t >= end:
            raise ValueError(f"Cue outside decoded section: {t}")
        f = round(t * fps)
        rows.append(
            {
                "kind": kind,
                "label": label,
                "fps": str(fps),
                "seconds": round(float(t), 7),
                "frame": f,
                "sample": round(t * a.rate),
                "frame_error_ms": round(float(f / fps - t) * 1000, 3),
                "strength": score,
            }
        )

    if a.bpm:
        bpm = Fraction(a.bpm)
        if bpm <= 0 or a.anchor is None:
            raise ValueError("Supply positive BPM and a confirmed --anchor in seconds")
        step = Fraction(60, 1) / bpm / a.division
        anchor = Fraction(a.anchor)
        first = math.ceil((begin - anchor) / step)
        if (end - begin) / step > 250000:
            raise ValueError("Too many events")
        for i in range(first, math.ceil((end - anchor) / step)):
            add(anchor + i * step, "grid", str(Fraction(i, a.division)))
    for item in a.cue:
        sec, sep, label = item.partition("=")
        if not sep or not label:
            raise ValueError("Use --cue SECONDS=label")
        add(Fraction(sec), "manual", label)
    for t, q in zip(tt, ss):
        if q >= a.minimum:
            add(Fraction(str(t)), "candidate", "accent", round(float(q), 3))
    rows.sort(key=lambda r: r["seconds"])
    groups = {}
    for row in rows:
        if row["kind"] == "manual":
            groups.setdefault(row["frame"], []).append(row["label"])
    if not rows:
        raise ValueError(
            "No accents found. Check channel cancellation or select a different passage."
        )
    with open(a.csv, "x", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(
        json.dumps(
            {
                "tempo_candidates": guess,
                "events": len(rows),
                "source_audio_start": offset,
                "manual_collisions": {k: v for k, v in groups.items() if len(v) > 1},
                "note": "Times measured from decoded file start. Grid uses your anchor. Candidates are peaks, not identified words.",
            },
            indent=2,
        )
    )


def sync(a):
    if a.window < 0.05 or a.search < 0.001:
        raise ValueError("Window must be at least 50 ms and search at least 1 ms")
    x, ox = audio(a.reference, a.start, a.duration)
    y, oy = audio(a.comparison, a.start, a.duration + a.search)
    win = round(a.window * RATE)
    gap = round(a.search * RATE)
    end = min(len(x), len(y)) - win - gap
    if end - gap < max(6, win // 2):
        raise ValueError("Use longer material or reduce --search and --window")
    points = []
    for i in np.linspace(gap, end, 7).astype(int):
        # Pre-emphasis reduces bias from low frequency rumble.
        r = np.diff(x[i : i + win].astype(float))
        s = np.diff(y[i - gap : i + win + gap].astype(float))
        r -= r.mean()
        if np.std(r) < 1e-5:
            continue
        cc = correlate(s, r, mode="valid", method="fft")
        sq = np.r_[0, np.cumsum(s * s)]
        denom = np.sqrt((sq[len(r) :] - sq[: -len(r)]).clip(1e-15) * np.sum(r * r))
        scores = cc / denom
        k = int(np.argmax(abs(scores)))
        other = abs(scores).copy()
        other[max(0, k - 360) : k + 361] = 0
        reliable = (
            abs(scores[k]) > 0.24 and abs(scores[k]) - max(other) > 0.04 and 0 < k < len(cc) - 1
        )
        points.append(
            {
                "t": round(a.start + (i + win / 2) / RATE, 5),
                "lag_ms": round((k - gap) * 1000 / RATE, 4),
                "score": round(float(scores[k]), 4),
                "usable": bool(reliable),
            }
        )
    good = [p for p in points if p["usable"]]
    summary = {
        "reference_audio_start": ox,
        "other_audio_start": oy,
        "windows": points,
        "meaning": "Positive lag means comparison is late. Negative score suggests reversed polarity. Verify against picture.",
    }
    if len(good) >= 3:
        t = np.array([p["t"] for p in good])
        lag = np.array([p["lag_ms"] for p in good])
        slope, intercept = np.polyfit(t, lag, 1)
        residual = float(np.max(abs(lag - slope * t - intercept)))
        summary.update(
            offset_at_zero_ms=round(float(intercept), 3),
            drift_ppm=round(float(slope) * 1000, 2),
            worst_fit_error_ms=round(residual, 3),
            status="inspect discontinuity" if residual > 5 else "consistent",
        )
    else:
        summary["status"] = "inconclusive, manually align common landmarks"
    print(json.dumps(summary, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    c = sub.add_parser("cues")
    s = sub.add_parser("sync")
    for q in (c, s):
        q.add_argument("--start", type=float, default=0)
        q.add_argument("--duration", type=float, default=180)
    c.add_argument("source")
    c.add_argument("--csv", type=Path, required=True)
    c.add_argument("--fps", required=True, help="Timeline rate such as 30000/1001")
    c.add_argument("--rate", type=int, default=48000)
    c.add_argument("--bpm")
    c.add_argument("--anchor")
    c.add_argument("--division", type=int, default=1)
    c.add_argument("--cue", action="append", default=[])
    c.add_argument("--minimum", type=float, default=1.05)
    s.add_argument("reference")
    s.add_argument("comparison")
    s.add_argument("--window", type=float, default=1.8)
    s.add_argument("--search", type=float, default=1.0)
    a = p.parse_args()
    (sync if a.mode == "sync" else cues)(a)


if __name__ == "__main__":
    cli(main)
