"""Check rendered titles and prop contacts against independent clean-plate or surveyed motion."""

import argparse
import sys
from pathlib import Path

from media import aperture, cli, cv, frames, json, np, probe, timing, video
from stage import distributed_points, fit, polygon


def project(matrix, xy):
    return cv.perspectiveTransform(xy[None], matrix)[0]


def check_quad(points):
    if len(points) != 4 or not cv.isContourConvex(points) or cv.contourArea(points, oriented=True) <= 0:
        raise ValueError("Use a convex region in TL, TR, BR, BL order")


def features(gray, region, support):
    mask = np.zeros_like(gray)
    cv.fillPoly(mask, [np.rint(region).astype(np.int32)], 255)
    # Keep LK windows away from the adjacent plane. Changed pixels isolate insert edges.
    if support:
        mask = cv.erode(mask, np.ones((13, 13), np.uint8))
    else:
        mask[cv.dilate(gray, np.ones((3, 3), np.uint8)) < 35] = 0
    pts = distributed_points(gray, mask, cols=7, rows=5, per_cell=15)
    if pts is None or len(pts) < 14:
        raise ValueError("Insufficient distinct texture")
    extent = np.ptp(region, axis=0)
    if (np.ptp(pts[:, 0], axis=0) < extent * 0.45).any():
        raise ValueError("Features clustered on one edge")
    hull = cv.convexHull(pts)
    if cv.contourArea(hull) < max(24, cv.contourArea(region) * 0.2):
        raise ValueError("Features do not span the region")
    return pts


class Track:
    def __init__(self, image, region, pins, support, contact=False):
        self.ref = image
        self.pts = features(image, region, support)
        self.mode = "similarity" if contact else "homography"
        self.support = support
        self.pins = pins
        self.previous = None
        self.minimum = 1.0
        # An upright object can extend off the plane. Its support must surround the foot.
        hull = cv.convexHull(self.pts)
        margin = 0.08 * np.linalg.norm(np.ptp(region, axis=0))
        if support and any(cv.pointPolygonTest(hull, tuple(p), True) < -margin for p in pins):
            raise ValueError("Attachment lies outside the measured surface")

    def measure(self, image):
        pair = fit(
            self.ref,
            image,
            self.pts,
            self.mode,
            seed=self.previous,
            check=self.pins,
            support_pins=self.pins if self.support else None,
        )
        if pair is None:
            # Fast pushes can outrun the LK pyramid. Estimate a coarse shift in reference
            # space, then require the same full bidirectional solve on real pixels.
            seed = self.previous if self.previous is not None else np.eye(3)
            x, y, w, h = cv.boundingRect(self.pts)
            local = np.float64([[1, 0, x], [0, 1, y], [0, 0, 1]])
            patch = cv.warpPerspective(
                image, seed @ local, (w, h), flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP
            )
            (dx, dy), score = cv.phaseCorrelate(
                self.ref[y : y + h, x : x + w].astype(np.float32),
                patch.astype(np.float32),
                cv.createHanningWindow((w, h), cv.CV_32F),
            )
            if score > 0.08 and np.isfinite([dx, dy]).all():
                seed = seed @ np.float64([[1, 0, dx], [0, 1, dy], [0, 0, 1]])
                pair = fit(
                    self.ref,
                    image,
                    self.pts,
                    self.mode,
                    seed=seed,
                    check=self.pins,
                    support_pins=self.pins if self.support else None,
                )
        if pair is None:
            raise ValueError("Reference match lost, ambiguous or distorted")
        matrix, quality = pair
        result = project(matrix, self.pins)
        if not np.isfinite(result).all() or (result < 0).any() or (result >= image.shape[::-1]).any():
            raise ValueError("Anchor outside frame")
        self.previous = matrix
        self.minimum = min(self.minimum, quality)
        return result


def prepare(item, size):
    mode = item["kind"]
    if mode not in ("plane", "contact", "screen"):
        raise ValueError("kind must be plane, contact or screen")
    region = polygon(item["region"], *size)
    check_quad(region)
    if mode == "contact":
        pins = np.asarray([item["pin"]], dtype=np.float32)
        if (
            pins.shape != (1, 2)
            or not np.isfinite(pins).all()
            or cv.pointPolygonTest(region, tuple(pins[0]), False) < 0
        ):
            raise ValueError("Place pin [x,y] inside the contact patch")
    else:
        pins = np.vstack((region, region.mean(axis=0)))
    support = None
    expected = None
    if mode == "screen":
        if "support" in item or "expected" in item:
            raise ValueError("Screen-fixed holds use the first frame as reference")
    elif ("support" in item) == ("expected" in item):
        raise ValueError("Supply exactly one support polygon or independent expected path")
    elif "support" in item:
        support = polygon(item["support"], *size)
    else:
        # Full per-frame coordinates from independently surveyed landmarks or a 3D solve.
        data = np.asarray(item["expected"], dtype=np.float32)
        count = item["end"] - item["first"]
        if (
            data.shape != (count, 1 if mode == "contact" else 4, 2)
            or not np.isfinite(data).all()
            or (data < 0).any()
            or (data >= size).any()
        ):
            raise ValueError("Provide all visible expected points in output pixels on every frame")
        if not np.allclose(data[0], pins[: data.shape[1]], atol=0.01, rtol=0):
            raise ValueError("Expected path must start at the reference points")
        expected = data
        if mode == "plane":
            for dest in data:
                check_quad(dest)
            expected = [project(cv.getPerspectiveTransform(region, dest), pins) for dest in data]
    return dict(
        spec=item,
        region=region,
        pins=pins,
        support=support,
        expected=expected,
        errors=[],
        issues=[],
        obj=None,
        surface=None,
    )


def measure(state, i, clean, delta):
    item = state["spec"]
    first = item["first"]
    pins = state["pins"]
    label = "insert"
    try:
        if i == first:
            state["obj"] = Track(delta, state["region"], pins, False, item["kind"] == "contact")
            if state["support"] is not None:
                label = "support"
                state["surface"] = Track(clean, state["support"], pins, True)
            state["errors"].append((i, np.zeros(len(pins))))
            return
        label = "support"
        if state["surface"] is not None:
            target = state["surface"].measure(clean)
        elif state["expected"] is not None:
            target = state["expected"][i - first]
        else:
            target = pins
        label = "insert"
        actual = state["obj"].measure(delta)
        state["errors"].append((i, np.linalg.norm(actual - target, axis=1)))
    except (ValueError, cv.error) as exc:
        state["issues"].append({"frame": i, "layer": label, "reason": str(exc)})


def summarize(state, fps, target, limit):
    spec = state["spec"]
    issues = state["issues"]
    errors = state["errors"]
    result = dict(
        name=spec["name"],
        kind=spec["kind"],
        first=spec["first"],
        end=spec["end"],
        verified_frames=len(errors),
        required_frames=spec["end"] - spec["first"],
        missing_frames=spec["end"] - spec["first"] - len(errors),
        issues=issues[:4],
    )
    for key in ("surface", "obj"):
        if state[key] is not None:
            result[key + "_min_inlier_fraction"] = round(state[key].minimum, 3)
    status = "PASS"
    if len(errors) > 1:
        worst, dist = max(errors, key=lambda r: r[1].max())
        peaks = np.array([d.max() for _, d in errors])
        over = [i for i, d in errors if d.max() > limit]
        result.update(
            peak_px=round(float(dist.max()), 3),
            worst_frame=worst,
            worst_seconds=round(float(worst / fps), 5),
            worst_points_px=np.round(dist.astype(float), 3).tolist(),
            p95_px=round(float(np.percentile(peaks, 95)), 3),
            first_over_limit=over[0] if over else None,
            frames_over_limit=len(over),
        )
        if over:
            status = "FAIL"
        elif peaks.max() > target:
            status = "REVIEW"
    if status != "FAIL" and (issues or result["missing_frames"]):
        status = "UNVERIFIED"
    result["status"] = status
    return result


def audit(path, v, fps, grid, manifest):
    spec = json.loads(Path(manifest).read_text(encoding="utf-8-sig"))
    if not isinstance(spec, dict) or not isinstance(spec.get("items"), list) or not spec["items"]:
        raise ValueError("List each settled title, prop or screen hold in items")
    target = float(spec.get("target_px", 1.0))
    limit = float(spec.get("limit_px", 2.0))
    if not 0 < target <= limit < float("inf"):
        raise ValueError("Expected 0 < target_px <= limit_px in output pixels")
    size = aperture(v)
    base, doc = probe(Path(manifest).resolve().parent / spec["clean"])
    bv, rate = video(doc)
    if base.samefile(path) or aperture(bv) != size or rate != fps:
        raise ValueError("Need separate clean and final passes with identical display size and rate")
    bg = timing(base, bv, rate)
    if bg["frames"] != grid["frames"] or any(
        g["irregular"] != 0 or g["max_grid_error_frames"] > 0.12 for g in (grid, bg)
    ):
        raise ValueError("Conform passes to identical frame counts and a uniform frame grid")
    cv.setRNGSeed(71)
    states = []
    names = set()
    for item in spec["items"]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
            raise ValueError("Every attachment needs a name")
        first, end = item["first"], item["end"]
        if (
            type(first) is not int
            or type(end) is not int
            or not 0 <= first < end - 1 < grid["frames"]
            or item["name"] in names
        ):
            raise ValueError("Use unique names and at least two visible frames per valid [first,end) hold")
        names.add(item["name"])
        states.append(prepare(item, size))
    start = min(s["spec"]["first"] for s in states)
    end = max(s["spec"]["end"] for s in states)
    batches = [frames(p, stream, start, end, small=max(size)) for p, stream in ((base, bv), (path, v))]
    output = {}
    for (i, a), (j, b) in zip(*batches, strict=True):
        if i != j:
            raise ValueError("Unpaired clean and final frame")
        active = [s for s in states if s["spec"]["first"] <= i < s["spec"]["end"]]
        if not active:
            continue
        # Suppress codec noise. Retain detail inside opaque objects alongside their silhouettes.
        diff = cv.absdiff(a, b)
        matte = cv.multiply(cv.subtract(diff, 12), 5)
        delta = cv.GaussianBlur(cv.addWeighted(matte, 0.65, cv.min(b, matte), 0.35, 0), (5, 5), 0.85)
        for s in active:
            item = s["spec"]
            if not s["issues"] or s["issues"][0]["frame"] != item["first"]:
                measure(s, i, a, delta)
            if i == item["end"] - 1:
                output[item["name"]] = summarize(s, fps, target, limit)
                s["obj"] = s["surface"] = None
    results = [output[r["name"]] for r in spec["items"]]
    rank = ("PASS", "REVIEW", "UNVERIFIED", "FAIL")
    status = max((r["status"] for r in results), key=rank.index)
    return dict(status=status, fps=str(fps), target_px=target, limit_px=limit, items=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    path, doc = probe(args.source)
    v, fps = video(doc)
    result = audit(path, v, fps, timing(path, v, fps), args.manifest)
    print(json.dumps(result, indent=2))
    if result["status"] in ("FAIL", "UNVERIFIED"):
        sys.exit(1)


if __name__ == "__main__":
    cli(main)
