"""Scan for cut, still, shake and reversal candidates or stabilize ONE continuous shot."""

import argparse

from media import aperture, cli, cv, frames, json, np, probe, render, video
from scipy.ndimage import gaussian_filter1d


def track(a, b):
    h, w = a.shape
    mask = None
    pts = cv.goodFeaturesToTrack(a, 380, 0.009, 8, mask=mask, blockSize=5)
    if pts is None or len(pts) < 14:
        return None
    dst, ok, _ = cv.calcOpticalFlowPyrLK(a, b, pts, None, winSize=(21, 21), maxLevel=3)
    ret, ok2, _ = cv.calcOpticalFlowPyrLK(b, a, dst, None, winSize=(21, 21), maxLevel=3)
    valid = (ok[:, 0] > 0) & (ok2[:, 0] > 0) & (np.linalg.norm(pts - ret, axis=2)[:, 0] < 1.4)
    if valid.sum() < 12:
        return None
    A, B = pts[valid, 0, :], dst[valid, 0, :]
    M, m = cv.estimateAffinePartial2D(A, B, ransacReprojThreshold=2.1)
    if M is None or m.sum() < 12:
        return None
    p = A[m.ravel() > 0]
    if np.ptp(p[:, 0]) < w * 0.24 or np.ptp(p[:, 1]) < h * 0.21:
        return None
    score = m.sum() / len(pts)
    if score < 0.25 or not 0.78 < np.linalg.norm(M[0, :2]) < 1.28:
        return None
    return np.vstack([M, [0, 0, 1]]), float(score)


def pose(M, mid):
    d = (M @ mid - mid)[:2]
    return np.array([*d, np.arctan2(M[1, 0], M[0, 0]), np.log(np.linalg.norm(M[0, :2]))])


def matrix(p, mid):
    x, y, a, s = p
    m = cv.getRotationMatrix2D(tuple(mid[:2]), -np.degrees(a), np.exp(s))
    m[:, 2] += [x, y]
    return np.vstack([m, [0, 0, 1]])


def smoothed(p, sigma):
    # Extrapolate end velocity. Zero padding would brake a steady pan.
    count = min(max(2, round(2 * sigma)), len(p) - 1)
    n = max(3, round(4 * sigma))
    ext = np.arange(1, n + 1)[:, None]
    left = p[0] + (p[0] - p[count]) / count * ext[::-1]
    right = p[-1] + (p[-1] - p[-1 - count]) / count * ext
    return gaussian_filter1d(np.vstack([left, p, right]), sigma, axis=0)[n:-n]


def analyse(seq, mid, fps, offset, sigma, strength):
    stack = [np.eye(3)]
    for m in seq:
        stack.append(m @ stack[-1])
    p = np.array([pose(m, mid) for m in stack])
    p[:, 2] = np.unwrap(p[:, 2])
    target = p + strength * (smoothed(p, sigma) - p)
    fixes = np.array([matrix(q, mid) @ np.linalg.inv(t) for q, t in zip(target, stack)])

    # Score high frequency translation and roll in percent of the short side.
    def jitter(a):
        err = a - smoothed(a, max(1, float(fps) * 0.09))
        return (
            np.linalg.norm(np.column_stack([err[:, :2], err[:, 2] * min(mid[:2])]), axis=1)
            * 50
            / min(mid[:2])
        )

    j = jitter(p)
    vel = np.diff(p[:, :2], axis=0)
    gap = max(1, round(0.09 * float(fps)))
    turns = []
    for i in range(gap, len(p) - gap):
        before = p[i, :2] - p[i - gap, :2]
        after = p[i + gap, :2] - p[i, :2]
        norm = np.linalg.norm(before) * np.linalg.norm(after)
        if (
            norm > max(3, min(mid[:2]) * 0.025) ** 2
            and before @ after < -0.75 * norm
            and (not turns or i + offset - turns[-1] > gap)
        ):
            turns.append(i + offset)
    return fixes, {
        "start": offset,
        "end": offset + len(p),
        "peak_frame": offset + int(j.argmax()),
        "residual_p95_pct": round(float(np.percentile(j, 95)), 4),
        "model_after_p95_pct": round(float(np.percentile(jitter(target), 95)), 4),
        "reversals": turns[:12],
        "in_velocity": np.round(vel[:gap].mean(0), 2).tolist(),
        "out_velocity": np.round(vel[-gap:].mean(0), 2).tolist(),
    }


def required_zoom(mats, w, h):
    # The inverse of each frame must contain the entire output raster.
    center = np.array([(w - 1) / 2, (h - 1) / 2])
    corners = np.array([[-1, -1], [-1, 1], [1, -1], [1, 1]]) * center
    inv = np.linalg.inv(mats)

    def fits(z):
        points = inv @ np.vstack([(corners / z + center).T, np.ones(4)])
        return np.all(np.abs(points[:, :2, :] - center[None, :, None]) <= center[None, :, None] - 2)

    lo, hi = 1.0, 2.0
    if not fits(hi):
        raise ValueError("Excessive motion. Trim first.")
    for _ in range(20):
        z = (lo + hi) / 2
        if fits(z):
            hi = z
        else:
            lo = z
    return hi


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--end", type=int, help="Exclusive frame")
    p.add_argument("--cuts", default="", help="Known cut frame numbers separated by commas")
    p.add_argument("--sigma", type=float, default=0.105, help="Path sigma, seconds")
    p.add_argument("--strength", type=float, default=0.76)
    p.add_argument("--max-zoom", type=float, default=1.10)
    p.add_argument("--render", help="New stabilization proof.mp4")
    args = p.parse_args()
    if not (
        0 <= args.strength <= 1
        and 0.005 <= args.sigma <= 1
        and args.first >= 0
        and 1 <= args.max_zoom <= 2
    ):
        raise ValueError("Check smoothing, frame range and zoom")
    path, doc = probe(args.source)
    v, fps = video(doc)
    forced = {int(x) for x in args.cuts.split(",") if x.strip()}
    sigma = max(0.5, float(fps) * args.sigma)
    cv.setRNGSeed(50)
    segments = []
    cuts = []
    still = []
    weak = []
    seq = []
    prev = None
    start = args.first
    after = None
    mid = None
    for i, x in frames(path, v, start, args.end, small=540):
        if prev is not None:
            delta = float(cv.absdiff(x, prev).mean())
            if delta < 0.22:
                still.append(i)
            fit = track(prev, x)
            if fit is None or i in forced:
                if len(seq) >= 4:
                    after, stats = analyse(seq, mid, fps, start, sigma, args.strength)
                    segments.append(stats)
                if i in forced or delta > 20:
                    cuts.append(i)
                else:
                    weak.append(i)
                seq = []
                start = i
            else:
                seq.append(fit[0])
        else:
            h, w = x.shape
            mid = np.array([(w - 1) * 0.5, (h - 1) * 0.5, 1])
        prev = x
    if len(seq) >= 4:
        after, stats = analyse(seq, mid, fps, start, sigma, args.strength)
        segments.append(stats)
    segments.sort(key=lambda s: -s["residual_p95_pct"])
    report = {
        "first": args.first,
        "end": i + 1,
        "fps": str(fps),
        "cut_candidates": cuts[:150],
        "cut_count": len(cuts),
        "weak_frames": weak[:75],
        "weak_count": len(weak),
        "near_still_frames": still[:75],
        "near_still_count": len(still),
        "units": "zero-based frames, exclusive ends, translation in proxy pixels/frame, residual in percent of short edge",
        "proxy": [w, h],
        "highest_residual_segments": segments[:18],
    }
    if not cuts and not weak and after is not None:
        W, H = aperture(v)
        scale = np.diag([W / w, H / h, 1])
        mats = scale @ after @ np.linalg.inv(scale)
        zoom = required_zoom(mats, W, H)
        report["constant_zoom"] = round(zoom, 5)
        if args.render:
            if zoom > args.max_zoom:
                raise ValueError(f"Need {zoom:.3f}x zoom. Trim, reduce strength or evaluate crop.")
            push = matrix([0, 0, 0, np.log(zoom)], np.array([(W - 1) * 0.5, (H - 1) * 0.5, 1]))

            def draw(idx, x):
                M = push @ mats[idx - start]
                return cv.warpAffine(x, M[:2], (W, H), flags=cv.INTER_CUBIC)

            report["render"] = render(path, doc, args.render, start, i + 1, draw)
    elif args.render:
        print(json.dumps(report, indent=2))
        raise ValueError(
            "Select one clean tracked shot, at least five frames. Never smooth across an edit or track loss."
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    cli(main)
