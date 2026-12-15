"""Inspect four frames either side of selected edits and compare screen motion."""

import argparse
import itertools
from pathlib import Path

from media import aperture, cli, cv, frames, json, np, probe, video
from motion import track


def velocity(group, rate):
    h, w = group[0].shape
    moves = []
    for x, y in itertools.pairwise(group):
        pair = track(x, y)
        if pair is None:
            return None
        center = np.array([(w - 1) / 2, (h - 1) / 2, 1])
        moves.append((pair[0] @ center - center)[:2] * rate * 100 / min(w, h))
    return np.median(moves, axis=0)


def report(dest, c, items, rate):
    images = [items[i] for i in range(c - 4, c + 4)]
    gray = [cv.cvtColor(x, cv.COLOR_BGR2GRAY) for x in images]
    left = velocity(gray[:4], rate)
    right = velocity(gray[4:], rate)
    info = {
        "cut": c,
        "seconds": round(c / rate, 5),
        "luma_change": round(float(gray[4].mean() - gray[3].mean()), 1),
    }
    for k, v in [("outgoing", left), ("incoming", right)]:
        info[k] = None if v is None else v.round(2).tolist()
    if (
        left is not None
        and right is not None
        and min(np.linalg.norm(left), np.linalg.norm(right)) > 2
    ):
        cosine = (left @ right) / np.linalg.norm(left) / np.linalg.norm(right)
        info["angle_deg"] = round(float(np.degrees(np.arccos(np.clip(cosine, -1, 1)))), 1)
    cards = []
    for i, img in enumerate(images):
        h, w = img.shape[:2]
        scl = min(264 / w, 320 / h, 1)
        thumb = cv.resize(img, (round(w * scl), round(h * scl)), interpolation=cv.INTER_AREA)
        tile = cv.copyMakeBorder(thumb, 4, 34, 1, 1, cv.BORDER_CONSTANT, value=(21, 21, 21))
        accent = (220, 197, 129) if i < 4 else (147, 207, 254)
        cv.line(tile, (1, 1), (tile.shape[1] - 1, 1), accent, 2)
        cv.putText(
            tile,
            str(c + i - 4),
            (9, tile.shape[0] - 10),
            cv.FONT_HERSHEY_SIMPLEX,
            0.52,
            accent,
            1,
            cv.LINE_AA,
        )
        cards.append(tile)
    strip = np.hstack(
        cards[:4] + [np.full((cards[0].shape[0], 12, 3), 21, dtype=np.uint8)] + cards[4:]
    )
    file = dest / f"cut-{c:07d}.jpg"
    with file.open("xb") as f:
        f.write(cv.imencode(".jpg", strip, [cv.IMWRITE_JPEG_QUALITY, 94])[1].tobytes())
    info["strip"] = file.name
    return info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("--cuts", required=True, help="First frames after cuts, comma separated")
    p.add_argument(
        "--out", required=True, type=Path, help="Fresh directory for private review strips"
    )
    a = p.parse_args()
    path, doc = probe(a.source)
    v, fps = video(doc)
    cuts = sorted({int(c) for c in a.cuts.split(",")})
    if not cuts or cuts[0] < 4:
        raise ValueError("Choose cuts with four frames each side")
    a.out.mkdir(exist_ok=False)
    w, h = aperture(v)
    sc = min(1, 540 / max(w, h))
    wh = round(w * sc), round(h * sc)
    cache = {}
    j = 0
    rows = []
    for i, x in frames(path, v, cuts[0] - 4, cuts[-1] + 4):
        if i >= cuts[j] - 4:
            cache[i] = cv.resize(x, wh, interpolation=cv.INTER_AREA)
        if i == cuts[j] + 3:
            rows.append(report(a.out, cuts[j], cache, float(fps)))
            j += 1
            if j < len(cuts):
                cache = {k: y for k, y in cache.items() if k >= cuts[j] - 4}
    print(
        json.dumps(
            {
                "units": "Apparent x/y motion in percent of short edge per second, right and down positive. Luma step in 8-bit code values.",
                "warning": "Null velocity means a poor track. A change in direction or brightness can be intentional.",
                "joins": rows,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    cli(main)
