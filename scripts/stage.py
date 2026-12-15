"""Cue separately photographed layers on a small, moving flat surface in a continuous SDR shot."""

import argparse
import csv
from fractions import Fraction
from pathlib import Path

from media import aperture, cli, cv, frames, json, np, probe, render, video


def polygon(points, w, h):
    p = np.array(points, dtype=float)
    if p.ndim != 2 or p.shape[0] < 3 or p.shape[1] != 2 or not np.isfinite(p).all():
        raise ValueError("Use at least three [x,y] pixel points")
    if (p < 0).any() or (p > [w - 1, h - 1]).any() or cv.contourArea(p.astype("float32")) < 9:
        raise ValueError("Check polygon area and bounds")
    return p.astype("float32")


def bitmap(path, w, h):
    im = cv.imdecode(np.fromfile(path, dtype=np.uint8), cv.IMREAD_UNCHANGED)
    if im is None or im.shape[:2] != (h, w) or im.dtype != np.uint8:
        raise ValueError(f"Expected an 8-bit {w}x{h} plate or matte at {path}")
    return im


def fit(a, b, p):
    q, ok, _ = cv.calcOpticalFlowPyrLK(a, b, p, None, winSize=(23, 23), maxLevel=3)
    r, back, _ = cv.calcOpticalFlowPyrLK(b, a, q, None, winSize=(23, 23), maxLevel=3)
    good = (ok[:, 0] > 0) & (back[:, 0] > 0) & (np.linalg.norm(p - r, axis=2)[:, 0] < 1.1)
    if good.sum() < 12:
        return None
    src = p[good, 0, :]
    dst = q[good, 0, :]
    # Re-register to one reference instead of accumulating small frame-to-frame errors.
    m, inliers = cv.estimateAffinePartial2D(src, dst, ransacReprojThreshold=1.6)
    if m is None or inliers.sum() < max(12, 0.42 * len(p)):
        return None
    keep = inliers.ravel() > 0
    if (np.ptp(src[keep], axis=0) < np.ptp(p[:, 0], axis=0) * 0.5).any():
        return None
    residual = np.linalg.norm(src[keep] @ m[:, :2].T + m[:, 2] - dst[keep], axis=1)
    if np.median(residual) > 0.9 or not 0.82 < np.linalg.norm(m[0, :2]) < 1.22:
        return None
    return np.vstack([m, [0, 0, 1]]), float(inliers.sum() / len(p))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("spec", type=Path)
    p.add_argument("destination")
    a = p.parse_args()
    path, doc = probe(a.source)
    v, fps = video(doc)
    w, h = aperture(v)
    spec = json.loads(a.spec.read_text(encoding="utf-8-sig"))
    base = a.spec.resolve().parent
    first, end, ref = (spec[k] for k in ("first", "end", "reference"))
    if not all(type(i) == int for i in [first, end, ref]) or not (
        0 <= first <= ref < end and end - first <= 12 * fps
    ):
        raise ValueError("Choose a continuous proof up to 12 seconds with an in-range reference")
    if not spec.get("items"):
        raise ValueError("Add at least one item")
    cv.setRNGSeed(12)
    # Bind only events chosen by a listener. A detected transient cannot name a prop.
    cues = {}
    if spec.get("cue_csv"):
        zero = spec.get("cue_zero_frame", 0)
        if type(zero) != int:
            raise ValueError("cue_zero_frame must be an integer")
        with (base / spec["cue_csv"]).open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if row["kind"] != "manual":
                    continue
                if Fraction(row["fps"]) != fps or row["label"] in cues:
                    raise ValueError("Check cue rate and use a unique name per event")
                cues[row["label"]] = int(row["frame"]) + zero
    ((_, reference),) = frames(path, v, ref, ref + 1, small=960)
    H, W = reference.shape
    scale = np.diag([w / W, h / H, 1])
    tracks = {}
    layers = []
    for item in spec["items"]:
        start = item["in"]
        stop = item.get("out", end)
        if isinstance(start, str):
            start = cues[start]
        if isinstance(stop, str):
            stop = cues[stop]
        if not all(type(i) == int for i in [start, stop]) or not first <= start < stop <= end:
            raise ValueError("Check the in and out frames of each prop")
        track = polygon(item["track"], w, h)
        key = track.tobytes()
        if key not in tracks:
            region = np.zeros_like(reference)
            cv.fillPoly(region, [np.rint(track * [W / w, H / h]).astype(np.int32)], 255)
            pts = cv.goodFeaturesToTrack(reference, 300, 0.008, 5, mask=region, blockSize=5)
            if pts is None or len(pts) < 14:
                raise ValueError("Select a broader texture patch on the same plane")
            tracks[key] = {"points": pts, "mats": {}, "minimum": 1.0}
        mask = polygon(item["mask"], w, h)
        feather = float(item.get("feather", 1))
        if not 0 <= feather <= 20:
            raise ValueError("Use a feather sigma from 0 to 20 display pixels")
        im = bitmap(base / item["plate"], w, h)
        if im.ndim != 3 or im.shape[2] not in (3, 4):
            raise ValueError("Use RGB or straight-alpha RGBA")
        # Crop to the supported region before expanding to float. Carry a transparent margin.
        x, y, r, t = cv.boundingRect(mask)
        pad = round(4 * feather + 3)
        left, top = max(0, x - pad), max(0, y - pad)
        sl = np.s_[top : y + t + pad, left : x + r + pad]
        im = im[sl]
        alpha = np.zeros(im.shape[:2], np.float32)
        cv.fillPoly(alpha, [np.rint(mask - [left, top]).astype("int32")], 1.0)
        if feather:
            alpha = cv.GaussianBlur(alpha, (0, 0), feather)
        if im.shape[2] == 4:
            alpha *= im[:, :, 3] / 255.0
        if alpha.max() < 0.01:
            raise ValueError("Empty matte")
        patch = np.dstack((im[:, :, :3] * alpha[:, :, None], alpha))
        layers.append(
            (start, stop, tracks[key], patch, np.array([[1, 0, left], [0, 1, top], [0, 0, 1]]))
        )
    for i, b in frames(path, v, first, end, small=960):
        for j, t in enumerate(tracks.values()):
            pair = fit(reference, b, t["points"])
            if pair is None:
                raise ValueError(
                    f"Track {j + 1} lost at frame {i}. Shorten, retrack or use a manual planar solve."
                )
            m, score = pair
            t["minimum"] = min(t["minimum"], score)
            t["mats"][i] = scale @ m @ np.linalg.inv(scale)

    def draw(i, x):
        image = x.astype("float32")
        for start, stop, track, patch, offset in layers:
            if start <= i < stop:
                m = track["mats"][i] @ offset
                rgba = cv.warpAffine(patch, m[:2], (w, h), flags=cv.INTER_LINEAR)
                image = image * (1 - rgba[:, :, 3:]) + rgba[:, :, :3]
        if spec.get("holdout"):
            matte = bitmap(base / spec["holdout"].replace("{frame}", f"{i:06d}"), w, h)
            if matte.ndim != 2:
                raise ValueError("Use single-channel grayscale holdout frames")
            amount = matte[:, :, None].astype(np.float32) / 255
            image = image * (1 - amount) + x * amount
        return np.clip(np.rint(image), 0, 255).astype("uint8")

    out = render(path, doc, a.destination, first, end, draw)
    print(
        json.dumps(
            {
                "file": out,
                "intervals": [[r[0], r[1]] for r in layers],
                "minimum_inlier_fraction": [round(t["minimum"], 3) for t in tracks.values()],
            }
        )
    )


if __name__ == "__main__":
    cli(main)
