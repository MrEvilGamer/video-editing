"""Build a continuous source-time curve for an isolated object's brake, pause and return."""

import argparse
import csv
import json
from fractions import Fraction


def integral(t, start, end):
    """Integral of smoothstep, with constant velocity after end."""
    if t <= start:
        return 0.0
    if t >= end:
        return t - (start + end) / 2
    u = (t - start) / (end - start)
    return (end - start) * u**3 * (1 - u * 0.5)


def speed(t, start, end):
    u = min(1, max(0, (t - start) / (end - start)))
    return u * u * (3 - 2 * u)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fps", type=Fraction, required=True)
    p.add_argument("--source-fps", type=Fraction, required=True)
    p.add_argument("--source-in", type=int, default=0)
    p.add_argument("--minimum", type=float, default=0, help="Speed fraction during hold")
    p.add_argument("--rpm", type=float, help="Measured signed revolutions per minute at full speed")
    p.add_argument("--shutter", type=float, default=180, help="Angle in degrees")
    for name in ("first", "brake", "hold", "restart", "free", "end"):
        p.add_argument("--" + name, type=int, required=True)
    p.add_argument("--csv", required=True)
    a = p.parse_args()
    if not (
        0 <= a.first <= a.brake < a.hold <= a.restart < a.free < a.end
        and 0 <= a.minimum <= 1
        and a.fps > 0
        and a.source_fps > 0
        and a.source_in >= 0
        and 0 <= a.shutter <= 360
    ):
        p.error("Check rates, speed, shutter and order of frame landmarks")

    def elapsed(t):
        return (
            t
            - a.first
            - (1 - a.minimum) * (integral(t, a.brake, a.hold) - integral(t, a.restart, a.free))
        )

    def src(t):
        return round(a.source_in + elapsed(t) * float(a.source_fps / a.fps), 6)

    half = a.shutter / 720
    with open(a.csv, "x", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["frame", "speed", "source_frame", "open_frame", "close_frame", "phase_degrees"])
        for i in range(a.first, a.end):
            velocity = 1 - (1 - a.minimum) * (
                speed(i, a.brake, a.hold) - speed(i, a.restart, a.free)
            )
            phase = "" if a.rpm is None else round(6 * a.rpm * elapsed(i) / float(a.fps), 6)
            w.writerow([i, round(velocity, 7), src(i), src(i - half), src(i + half), phase])
    print(
        json.dumps(
            {
                "frames": a.end - a.first,
                "source_with_shutter": [src(a.first - half), src(a.end - 1 + half)],
                "note": "Use handles for shutter samples. Composite over the unretimed background.",
            }
        )
    )


if __name__ == "__main__":
    main()
