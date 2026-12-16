"""Compare source selections and editorial timing of two cuts from the same shoot."""

import argparse
import json
import math
from difflib import SequenceMatcher
from fractions import Fraction
from itertools import groupby
from pathlib import Path


def read_plan(filename, fallback=None):
    path = Path(filename).resolve()
    plan = json.loads(path.read_text(encoding="utf-8-sig"))
    fps = Fraction(str(plan.get("timeline_fps") or fallback))
    shots = plan["shots"]
    if fps <= 0 or not shots:
        raise ValueError("Supply a positive timeline rate and an ordered list of shots")
    end = 0
    for index, shot in enumerate(shots, 1):
        start, stop = shot["start"], shot["stop"]
        if type(start) is not int or type(stop) is not int or start != end or stop <= start:
            raise ValueError(f"Check the timeline range on shot {index}")
        end = stop
        a, b = float(shot["in_s"]), float(shot["out_s"])
        if not 0 <= a < b or not math.isfinite(b) or not str(shot["source"]).strip():
            raise ValueError(f"Check the source and range on shot {index}")
        shot["range"] = (a, b)
        shot["key"] = (path.parent / shot["source"]).resolve()
    return shots, fps


def compare(previous, proposed, fps=None):
    old, old_rate = read_plan(previous, fps)
    new, rate = read_plan(proposed, fps)
    seen = {}
    for shot in old:
        seen.setdefault(shot["key"], []).append(shot["range"])
    total = reused = 0.0
    for shot in new:
        a, b = shot["range"]
        total += b - a
        # Count the union of previous intervals exactly once for each new use.
        cursor = a
        for left, right in sorted(seen.get(shot["key"], [])):
            reused += max(0, min(b, right) - max(cursor, left))
            cursor = max(cursor, right)
    match = SequenceMatcher(None, [s["key"] for s in old], [s["key"] for s in new],
                            autojunk=False).find_longest_match()
    cuts = [s["start"] / old_rate for s in old[1:]]
    shared = []
    for shot in new[1:]:
        when = shot["start"] / rate
        if cuts:
            nearest = min(cuts, key=lambda t: abs(t - when))
            if abs(nearest - when) * rate <= 1:
                shared.append(shot["start"])
                cuts.remove(nearest)
    graphics = []
    for name, group in groupby(new, lambda s: s.get("graphic_family")):
        block = list(group)
        if name and len(block) >= 2:
            graphics.append([name, block[0]["start"], block[-1]["stop"]])
    return {
        "previous_seconds": round(float(old[-1]["stop"] / old_rate), 3),
        "proposed_seconds": round(float(new[-1]["stop"] / rate), 3),
        "source_overlap_percent": round(100 * reused / total, 2),
        "new_cuts": len(new) - 1,
        "same_time_within_one_frame": shared,
        "longest_same_source_order": {
            "shots": match.size,
            "previous_first_shot": match.a + 1 if match.size else None,
            "proposed_first_shot": match.b + 1 if match.size else None,
        },
        "repeated_graphics": graphics,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous")
    parser.add_argument("proposed")
    parser.add_argument("--fps", help="Common rate when timeline_fps is absent")
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.previous, args.proposed, args.fps), indent=2))
    except (TypeError, ValueError, ZeroDivisionError, KeyError, OSError) as exc:
        parser.error(str(exc))
