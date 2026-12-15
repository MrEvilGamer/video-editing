"""Scan for cut, still, shake and reversal candidates or stabilize ONE continuous shot."""

import argparse

from media import aperture, cli, cv, frames, json, np, probe, render, video
from scipy.sparse import diags, eye
from scipy.sparse.linalg import spsolve
from stage import distributed_points


P95_LIMIT = 0.12
PEAK_LIMIT = 0.35


def refine(A, B, M):
    """Keep RANSAC's consensus but taper its cutoff to avoid switching planes abruptly."""
    z = A[:, 0].astype(float) + 1j * A[:, 1]
    t = B[:, 0].astype(float) + 1j * B[:, 1]
    gain = M[0, 0] + 1j * M[1, 0]
    bias = M[0, 2] + 1j * M[1, 2]
    for _ in range(6):
        err = np.abs(gain * z + bias - t)
        weights = 1 / (1 + (err / 2.1) ** 2)
        weights /= weights.sum()
        p, q = weights @ z, weights @ t
        gain = np.sum(weights * (z - p).conj() * (t - q)) / np.sum(weights * np.abs(z - p) ** 2)
        bias = q - gain * p
    return np.array(
        [[gain.real, -gain.imag, bias.real], [gain.imag, gain.real, bias.imag], [0.0, 0.0, 1.0]]
    )


def track(a, b):
    h, w = a.shape
    pts = distributed_points(a, np.full_like(a, 255), per_cell=18)
    if pts is None or len(pts) < 14:
        return None
    dst, ok, _ = cv.calcOpticalFlowPyrLK(a, b, pts, None, winSize=(21, 21), maxLevel=3)
    ret, ok2, _ = cv.calcOpticalFlowPyrLK(b, a, dst, None, winSize=(21, 21), maxLevel=3)
    valid = (ok[:, 0] > 0) & (ok2[:, 0] > 0) & (np.linalg.norm(pts - ret, axis=2)[:, 0] < 1.4)
    valid &= ((dst[:, 0] >= 0) & (dst[:, 0] < [w, h])).all(axis=1)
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
    if cv.contourArea(cv.convexHull(p)) < 0.08 * w * h:
        return None
    if score < 0.3 or not 0.78 < np.linalg.norm(M[0, :2]) < 1.28:
        return None
    refined = refine(A, B, M)
    error = np.linalg.norm(A @ refined[:2, :2].T + refined[:2, 2] - B, axis=1)
    if not np.isfinite(refined).all() or np.median(error[m.ravel() > 0]) > 2.1:
        return None
    return refined, float(score)


def pose(M, mid):
    d = (M @ mid - mid)[:2]
    return np.array([*d, np.arctan2(M[1, 0], M[0, 0]), np.log(np.linalg.norm(M[0, :2]))])


def matrix(p, mid):
    x, y, a, s = p
    m = cv.getRotationMatrix2D(tuple(mid[:2]), -np.degrees(a), np.exp(s))
    m[:, 2] += [x, y]
    return np.vstack([m, [0, 0, 1]])


def smoothed(p, sigma):
    """Penalize acceleration, including at both ends, while preserving linear motion."""
    n = len(p)
    if n < 3:
        return p.copy()
    d = diags([1.0, -2.0, 1.0], [0, 1, 2], shape=(n - 2, n), format="csc")
    return spsolve(eye(n, format="csc") + (0.72 * sigma) ** 4 * (d.T @ d), p)


def jitter(p, mid, fps):
    """Worst displacement at center or corner from a short, fixed smooth path."""
    err = smoothed(p, max(1.0, float(fps) * 0.085)) - p
    # Relative similarity about the current frame center. Correct accumulated
    # translation when rotating or zooming about a moving origin.
    delta = np.exp(err[:, 3] + 1j * err[:, 2]) - 1
    translation = err[:, 0] + 1j * err[:, 1] - delta * (p[:, 0] + 1j * p[:, 1])
    points = np.array([0, *[x + 1j * y for x in (-mid[0], mid[0]) for y in (-mid[1], mid[1])]])
    displacement = np.abs(translation[:, None] + delta[:, None] * points)
    return displacement.max(axis=1) * 100 / (2 * min(mid[:2]) + 1)


def analyse(seq, mid, fps, offset, sigma, strength):
    stack = [np.eye(3)]
    for m in seq:
        stack.append(m @ stack[-1])
    p = np.array([pose(m, mid) for m in stack])
    p[:, 2] = np.unwrap(p[:, 2])
    target = p + strength * (smoothed(p, sigma) - p)
    fixes = np.array([matrix(q, mid) @ np.linalg.inv(t) for q, t in zip(target, stack)])

    j = jitter(p, mid, fps)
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
        "peak_pct": round(float(j.max()), 5),
        "peak_frame": offset + int(j.argmax()),
        "residual_p95_pct": round(float(np.percentile(j, 95)), 4),
        "model_after_p95_pct": round(float(np.percentile(jitter(target, mid, fps), 95)), 4),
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


def parse_cuts(raw):
    cuts = [int(x) for x in raw.split(",") if x.strip()]
    if cuts != sorted(set(cuts)):
        raise ValueError("Give unique increasing cut frames")
    return set(cuts)


def scan(path, v, fps, first=0, end=None, cuts=None, proxy=960):
    """Measure the decoded pixels. Missing tracking never constitutes a cut or a pass."""
    cv.setRNGSeed(50)
    forced = cuts or set()
    segments, short, lost, candidates, still, freezes = [], [], [], [], [], []
    start = first
    prev = None
    seq = []
    run = 0

    def finish(stop):
        if len(seq) < 4:
            short.append([start, stop])
        else:
            _, stats = analyse(seq, mid, fps, start, max(1, float(fps) * 0.18), 1)
            del stats["model_after_p95_pct"]  # Only show a prediction for an actual correction plan.
            stats["status"] = (
                "FAIL"
                if stats["residual_p95_pct"] > P95_LIMIT or stats["peak_pct"] > PEAK_LIMIT
                else "PASS"
            )
            segments.append(stats)

    for i, x in frames(path, v, first, end, small=proxy):
        if prev is None:
            h, w = x.shape
            mid = np.array([(w - 1) * 0.5, (h - 1) * 0.5, 1])
        elif i in forced:
            finish(i)
            start, seq, run = i, [], 0
        else:
            delta = float(cv.absdiff(x, prev).mean())
            if delta < 0.22:
                still.append(i)
                run += 1
                if run == max(2, round(0.2 * float(fps))):
                    freezes.append(i - run)
            else:
                run = 0
            fit = track(prev, x)
            if fit is None:
                finish(i)
                lost.append(i)
                if delta > 20:
                    candidates.append(i)
                start, seq, run = i, [], 0
            else:
                seq.append(fit[0])
        prev = x
    finish(i + 1)
    if any(c <= first or c > i for c in forced):
        raise ValueError("Cuts must be strictly inside the selected interval")
    segments.sort(key=lambda s: -s["residual_p95_pct"])
    failed = [s for s in segments if s["status"] == "FAIL"]
    status = "UNVERIFIED" if lost or short else "FAIL" if failed else "REVIEW" if freezes else "PASS"
    report = {
        "status": status,
        "first": first,
        "end": i + 1,
        "fps": str(fps),
        "known_cuts": sorted(forced),
        "cut_candidates": candidates[:150],
        "cut_count": len(candidates) + len(forced),
        "weak_frames": lost[:75],
        "weak_count": len(lost),
        "unmeasured_ranges": short,
        "freeze_candidates": freezes,
        "near_still_frames": still[:75],
        "near_still_count": len(still),
        "units": "zero-based frames, exclusive ends, velocity in proxy px/frame, jitter in % short edge",
        "proxy": [w, h],
        "limits_pct": {"p95": P95_LIMIT, "peak": PEAK_LIMIT},
        "highest_residual_segments": segments[:18],
        "segment_count": len(segments),
        "failures": [
            {k: s[k] for k in ("start", "end", "peak_frame", "peak_pct", "residual_p95_pct")}
            for s in failed
        ],
    }
    return report, (None if lost or forced or short else (seq, mid))


def plan(tracked, size, report, fps, args):
    seq, mid = tracked
    w, h = report["proxy"]
    W, H = size
    scale = np.array([[W / w, 0, (W / w - 1) / 2], [0, H / h, (H / h - 1) / 2], [0, 0, 1]])
    # A single path and crop for the entire shot. Never clamp individual frames.
    windows = (
        [args.sigma]
        if args.sigma
        else ([0.32, 0.24, 0.18, 0.125, 0.085] if args.profile == "glide" else [0.105])
    )
    strength = args.strength if args.strength is not None else (1 if args.profile == "glide" else 0.76)
    options = []
    for window in windows:
        after, stats = analyse(seq, mid, fps, args.first, max(0.5, float(fps) * window), strength)
        mats = scale @ after @ np.linalg.inv(scale)
        try:
            zoom = required_zoom(mats, W, H)
        except ValueError:
            continue
        options.append((zoom, window, mats, stats))
        if zoom <= args.max_zoom:
            break
    if not options:
        raise ValueError("Excessive motion. Trim or replace the shot.")
    zoom, window, mats, stats = (
        options[-1] if options[-1][0] <= args.max_zoom else min(options, key=lambda opt: opt[0])
    )
    report.update(
        profile=args.profile,
        strength=strength,
        sigma_seconds=window,
        constant_zoom=round(zoom, 6),
        crop_allowed=zoom <= args.max_zoom,
    )
    report["highest_residual_segments"][0]["model_after_p95_pct"] = stats["model_after_p95_pct"]
    return zoom, mats


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--end", type=int, help="Exclusive frame")
    p.add_argument("--cuts", default="", help="Known cut frame numbers separated by commas")
    p.add_argument("--profile", choices=("glide", "standard"), default="glide")
    p.add_argument("--sigma", type=float, help="Override smoothing window in seconds")
    p.add_argument("--strength", type=float)
    p.add_argument("--max-zoom", type=float, default=1.10)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--render", help="Render a new single-shot proof.mp4 and recheck its pixels")
    action.add_argument("--verify", action="store_true", help="Require smooth, fully tracked spans")
    args = p.parse_args()
    if not (
        (args.strength is None or 0 <= args.strength <= 1)
        and (args.sigma is None or 0.005 <= args.sigma <= 1)
        and args.first >= 0
        and (args.end is None or args.end > args.first)
        and 1 <= args.max_zoom <= 2
    ):
        raise ValueError("Check smoothing, frame range and zoom")
    path, doc = probe(args.source)
    v, fps = video(doc)
    report, tracked = scan(
        path, v, fps, args.first, args.end, parse_cuts(args.cuts), proxy=960 if args.verify else 1280
    )
    if args.verify:
        from media import timing

        grid = timing(path, v, fps)
        if grid["irregular"] or grid["max_grid_error_frames"] > 0.12:
            report.update(status="UNVERIFIED", timing=grid)
    elif tracked is not None:
        W, H = aperture(v)
        zoom, mats = plan(tracked, (W, H), report, fps, args)
        if args.render:
            if zoom > args.max_zoom:
                raise ValueError(f"Need {zoom:.3f}x zoom. Trim, replace or evaluate crop.")
            push = matrix([0, 0, 0, np.log(zoom)], np.array([(W - 1) * 0.5, (H - 1) * 0.5, 1]))

            def draw(idx, x):
                M = push @ mats[idx - args.first]
                return cv.warpAffine(x, M[:2], (W, H), flags=cv.INTER_CUBIC)

            report["render"] = render(path, doc, args.render, args.first, report["end"], draw)
            proof, info = probe(args.render)
            pv, rate = video(info)
            measured, _ = scan(proof, pv, rate)
            if measured["end"] != report["end"] - args.first or rate != fps or aperture(pv) != (W, H):
                measured.update(status="UNVERIFIED", mismatch="Check proof length, rate or geometry")
            report["source_status"] = report["status"]
            report["verification"] = measured
            report["status"] = measured["status"]
    elif args.render:
        print(json.dumps(report, indent=2))
        raise ValueError(
            "Select one tracked shot of at least five frames. Never smooth through a cut or loss."
        )
    print(json.dumps(report, indent=2))
    if (args.verify or args.render) and report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    cli(main)
