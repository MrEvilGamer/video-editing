"""Cue photographed plates, 4-corner perspective inserts or moving video screens on tracked surfaces."""

import argparse
import csv
from fractions import Fraction
from itertools import islice
from pathlib import Path

from media import aperture, cli, cv, frames, json, np, probe, render, video


def polygon(points, w, h):
    p = np.array(points, dtype=float)
    if p.ndim != 2 or p.shape[0] < 3 or p.shape[1] != 2 or not np.isfinite(p).all():
        raise ValueError("Use at least three [x,y] pixel points")
    if (p < 0).any() or (p > [w - 1, h - 1]).any() or cv.contourArea(p.astype("float32")) < 9:
        raise ValueError("Check polygon area and bounds")
    return p.astype("float32")


def bitmap(path, w=None, h=None):
    im = cv.imdecode(np.fromfile(path, dtype=np.uint8), cv.IMREAD_UNCHANGED)
    if im is None or im.dtype != np.uint8:
        raise ValueError(f"Expected an 8-bit image or matte at {path}")
    if w is not None and h is not None and im.shape[:2] != (h, w):
        raise ValueError(f"Expected an 8-bit {w}x{h} plate or matte at {path}")
    return im


def distributed_points(gray, mask, cols=6, rows=4, per_cell=20):
    """Retain features across the plane even when one logo has the strongest contrast."""
    x, y, w, h = cv.boundingRect(mask)
    if w == 0 or h == 0:
        return None
    sl = np.s_[y:y+h, x:x+w]
    pts = cv.goodFeaturesToTrack(gray[sl], 4000, 0.005, 4, mask=mask[sl], blockSize=7)
    if pts is None:
        return None
    cells = (pts[:, 0, :] * [cols / w, rows / h]).astype(int)
    counts = np.zeros((cols, rows), int)
    selected = []
    for i, (u, v) in enumerate(cells):
        if counts[u, v] < per_cell:
            selected.append(i)
            counts[u, v] += 1
    return pts[selected] + np.float32([x, y])


def supported(points, pins):
    if pins is None or len(pins) == 0:
        return True
    hull = cv.convexHull(points)
    margin = 0.08 * np.linalg.norm(np.ptp(points, axis=0))
    return all(cv.pointPolygonTest(hull, tuple(pin), True) >= -margin for pin in pins)


def fit(a, b, p, mode="similarity", seed=None, check=None, support_pins=None):
    """Always measure from the reference. A previous fit may seed LK, never replace a lost solve."""
    args = dict(winSize=(23, 23), maxLevel=3)
    guess = None
    if seed is not None:
        guess = cv.perspectiveTransform(p, seed)
        args["flags"] = cv.OPTFLOW_USE_INITIAL_FLOW
    q, ok, _ = cv.calcOpticalFlowPyrLK(a, b, p, guess, **args)
    r, back, _ = cv.calcOpticalFlowPyrLK(b, a, q, p.copy() if seed is not None else None, **args)
    good = (ok[:, 0] > 0) & (back[:, 0] > 0) & (np.linalg.norm(p - r, axis=2)[:, 0] < 1.1)
    good &= ((q[:, 0] >= 0) & (q[:, 0] < b.shape[::-1])).all(axis=1)
    if good.sum() < 12:
        return None
    src = p[good, 0, :]
    dst = q[good, 0, :]
    if mode == "homography":
        H, inliers = cv.findHomography(src, dst, cv.RANSAC, 2.0)
        if H is None or inliers is None or inliers.sum() < max(14, 0.40 * len(p)):
            return None
        keep = inliers.ravel() > 0
        if (np.ptp(src[keep], axis=0) < np.ptp(p[:, 0], axis=0) * 0.45).any():
            return None
        hull = cv.convexHull(src[keep])
        if cv.contourArea(hull) < max(24, 0.3 * cv.contourArea(cv.convexHull(p))):
            return None
        if not supported(src[keep], support_pins):
            return None
        proj = cv.perspectiveTransform(src[keep][None, :, :], H)[0]
        if np.median(np.linalg.norm(proj - dst[keep], axis=1)) > 1.2:
            return None
        if not np.isfinite(H).all() or abs(H[2, 2]) < 1e-6:
            return None
        # Test local scale and handedness on the actual surface, not at image origin.
        samples = src[keep] if check is None else np.vstack([src[keep], check])
        denom = samples @ H[2, :2] + H[2, 2]
        if np.min(abs(denom)) < 1e-6:
            return None
        jac = np.linalg.det(H) / denom**3
        if not np.all((jac > 0.35) & (jac < 3.0)):
            return None
        return H / H[2, 2], float(inliers.sum() / len(p))
    # Default: similarity (4-DOF) for small, low-perspective camera moves.
    m, inliers = cv.estimateAffinePartial2D(src, dst, ransacReprojThreshold=1.6)
    if m is None or inliers.sum() < max(12, 0.42 * len(p)):
        return None
    keep = inliers.ravel() > 0
    if not supported(src[keep], support_pins):
        return None
    if (np.ptp(src[keep], axis=0) < np.ptp(p[:, 0], axis=0) * 0.5).any():
        return None
    residual = np.linalg.norm(src[keep] @ m[:, :2].T + m[:, 2] - dst[keep], axis=1)
    if np.median(residual) > 0.9 or not 0.82 < np.linalg.norm(m[0, :2]) < 1.22:
        return None
    return np.vstack([m, [0, 0, 1]]), float(inliers.sum() / len(p))


def blend_layer(base, fg_rgb, alpha, mode):
    """Composite premultiplied or straight fg_rgb with alpha (H,W,1) onto float32 BGR base."""
    a = np.clip(alpha, 0.0, 1.0)
    if mode == "normal":
        return base * (1.0 - a) + fg_rgb * a
    if mode == "screen":
        b = base / 255.0
        f = fg_rgb / 255.0
        out = (1.0 - (1.0 - b) * (1.0 - f)) * 255.0
        return base * (1.0 - a) + out * a
    if mode == "multiply":
        out = (base * fg_rgb) / 255.0
        return base * (1.0 - a) + out * a
    if mode == "add":
        return np.clip(base + fg_rgb * a, 0.0, 255.0)
    raise ValueError(f"Unsupported blend mode: {mode}")


def warp_insert(rgb, alpha, transform, size, feather):
    """Filter color in premultiplied form so invisible RGB cannot bleed into a moving edge."""
    rgba = np.dstack((rgb * alpha[:, :, None], alpha))
    warped = cv.warpPerspective(rgba, transform, size, flags=cv.INTER_LINEAR)
    if feather > 0:
        soft = cv.GaussianBlur(warped, (0, 0), feather)
        edge = (soft[:, :, 3] < 0.99999) & (soft[:, :, 3] > 0)
        warped[edge] = soft[edge]
    a = warped[:, :, 3:]
    return warped[:, :, :3] / np.maximum(a, 1e-6), a


def load_video_frames(path, start, count, loop=True):
    """Decode needed frames from a video insert into memory (for short <=12s proof inserts)."""
    vp, vdoc = probe(path)
    vv, _ = video(vdoc)
    seq = [img.copy() for _, img in islice(frames(vp, vv, start, None), count)]
    if not seq:
        raise ValueError(f"Empty video plate at {path}")
    if len(seq) < count and not loop:
        raise ValueError(f"Video plate {path} has {len(seq)} frames, need {count}")
    return seq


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
    default_mode = spec.get("mode")
    if default_mode is not None and default_mode not in ("similarity", "homography"):
        raise ValueError("mode must be similarity or homography")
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
    # Keep tracking thresholds in output pixels, including on UHD shots.
    ((_, reference),) = frames(path, v, ref, ref + 1, small=max(w, h))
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
        mode = item.get("mode", default_mode or ("homography" if "quad" in item else "similarity"))
        if mode not in ("similarity", "homography"):
            raise ValueError("Item mode must be similarity or homography")
        blend = item.get("blend", "normal")
        if blend not in ("normal", "screen", "multiply", "add"):
            raise ValueError("Blend must be normal, screen, multiply or add")
        opacity = float(item.get("opacity", 1.0))
        if not 0.0 <= opacity <= 1.0:
            raise ValueError("Opacity must be in [0, 1]")
        fade_in = int(item.get("fade_in", 0))
        fade_out = int(item.get("fade_out", 0))
        if fade_in < 0 or fade_out < 0:
            raise ValueError("Fade durations must be non-negative")
        track = polygon(item["track"], w, h)
        key = (mode, track.tobytes())
        if key not in tracks:
            region = np.zeros_like(reference)
            cv.fillPoly(region, [np.rint(track).astype(np.int32)], 255)
            pts = distributed_points(reference, region)
            if pts is None or len(pts) < 14:
                raise ValueError("Select a broader texture patch on the same plane")
            tracks[key] = {"mode": mode, "points": pts, "mats": {}, "minimum": 1.0, "check": [], "pins": []}
        feather = float(item.get("feather", 1))
        if not 0 <= feather <= 20:
            raise ValueError("Use a feather sigma from 0 to 20 display pixels")
        if "quad" in item:
            # 4-corner perspective insert (image or moving video plate) into tracked plane.
            quad = polygon(item["quad"], w, h)
            if quad.shape[0] != 4 or not cv.isContourConvex(quad) or cv.contourArea(quad, oriented=True) <= 0:
                raise ValueError("quad requires exactly four [x,y] corners (TL, TR, BR, BL)")
            tracks[key]["check"].extend(quad)
            tracks[key]["pins"].extend(quad)
            if "video" in item:
                vframes = load_video_frames(
                    base / item["video"],
                    int(item.get("video_start", 0)),
                    stop - start,
                    bool(item.get("loop", True)),
                )
                ih, iw = vframes[0].shape[:2]
                src_corners = np.array([[0, 0], [iw - 1, 0], [iw - 1, ih - 1], [0, ih - 1]], np.float32)
                qmat = cv.getPerspectiveTransform(src_corners, quad)
                layers.append(
                    {
                        "kind": "quad_video",
                        "start": start,
                        "stop": stop,
                        "track": tracks[key],
                        "frames": vframes,
                        "qmat": qmat,
                        "feather": feather,
                        "blend": blend,
                        "opacity": opacity,
                        "fade_in": fade_in,
                        "fade_out": fade_out,
                    }
                )
            else:
                im = bitmap(base / item["plate"])
                if im.ndim != 3 or im.shape[2] not in (3, 4):
                    raise ValueError("Use RGB or straight-alpha RGBA for quad plate")
                ih, iw = im.shape[:2]
                src_corners = np.array([[0, 0], [iw - 1, 0], [iw - 1, ih - 1], [0, ih - 1]], np.float32)
                qmat = cv.getPerspectiveTransform(src_corners, quad)
                alpha_src = (
                    (im[:, :, 3].astype(np.float32) / 255.0)
                    if im.shape[2] == 4
                    else np.ones((ih, iw), np.float32)
                )
                layers.append(
                    {
                        "kind": "quad_image",
                        "start": start,
                        "stop": stop,
                        "track": tracks[key],
                        "rgb": im[:, :, :3].astype(np.float32),
                        "alpha": alpha_src,
                        "qmat": qmat,
                        "feather": feather,
                        "blend": blend,
                        "opacity": opacity,
                        "fade_in": fade_in,
                        "fade_out": fade_out,
                    }
                )
        else:
            # Classic full-frame photographed prop plate with reference-frame polygon mask.
            mask = polygon(item["mask"], w, h)
            tracks[key]["check"].extend(mask)
            if "pin" in item:
                pin = np.asarray(item["pin"], dtype=np.float32)
                if (pin.shape != (2,) or not np.isfinite(pin).all()
                        or cv.pointPolygonTest(mask, tuple(pin), False) < 0):
                    raise ValueError("Place the contact pin inside the prop mask")
                tracks[key]["pins"].append(pin)
            im = bitmap(base / item["plate"], w, h)
            if im.ndim != 3 or im.shape[2] not in (3, 4):
                raise ValueError("Use RGB or straight-alpha RGBA")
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
                {
                    "kind": "plate",
                    "start": start,
                    "stop": stop,
                    "track": tracks[key],
                    "patch": patch,
                    "offset": np.array([[1, 0, left], [0, 1, top], [0, 0, 1]], dtype=np.float64),
                    "blend": blend,
                    "opacity": opacity,
                    "fade_in": fade_in,
                    "fade_out": fade_out,
                }
            )

    for i, b in frames(path, v, first, end, small=max(w, h)):
        for j, t in enumerate(tracks.values()):
            pair = fit(reference, b, t["points"], mode=t["mode"], check=t["check"],
                       support_pins=t["pins"])
            if pair is None:
                raise ValueError(
                    f"Track {j + 1} lost at frame {i}. Shorten, retrack or use a manual planar solve."
                )
            m, score = pair
            t["minimum"] = min(t["minimum"], score)
            t["mats"][i] = m

    def envelope(i, layer):
        gain = layer["opacity"]
        fi, fo = layer["fade_in"], layer["fade_out"]
        if fi > 0 and i - layer["start"] < fi:
            gain *= (i - layer["start"] + 1) / (fi + 1)
        if fo > 0 and layer["stop"] - 1 - i < fo:
            gain *= (layer["stop"] - i) / (fo + 1)
        return float(np.clip(gain, 0.0, 1.0))

    def draw(i, x):
        image = x.astype("float32")
        for layer in layers:
            if not (layer["start"] <= i < layer["stop"]):
                continue
            gain = envelope(i, layer)
            if gain <= 0:
                continue
            tr = layer["track"]
            Hmat = tr["mats"][i]
            if layer["kind"] == "plate":
                m = Hmat @ layer["offset"]
                if tr["mode"] == "homography":
                    rgba = cv.warpPerspective(layer["patch"], m, (w, h), flags=cv.INTER_LINEAR)
                else:
                    rgba = cv.warpAffine(layer["patch"], m[:2], (w, h), flags=cv.INTER_LINEAR)
                a_ch = rgba[:, :, 3:] * gain
                if layer["blend"] == "normal":
                    image = image * (1.0 - a_ch) + rgba[:, :, :3] * gain
                else:
                    safe_a = np.maximum(rgba[:, :, 3:], 1e-5)
                    straight = np.clip(rgba[:, :, :3] / safe_a, 0.0, 255.0)
                    image = blend_layer(image, straight, a_ch, layer["blend"])
            else:
                m = Hmat @ layer["qmat"]
                if layer["kind"] == "quad_video":
                    idx = (i - layer["start"]) % len(layer["frames"])
                    src_rgb = layer["frames"][idx].astype(np.float32)
                    src_a = np.ones(src_rgb.shape[:2], np.float32)
                else:
                    src_rgb = layer["rgb"]
                    src_a = layer["alpha"]
                warped_rgb, warped_a = warp_insert(src_rgb, src_a, m, (w, h), layer["feather"])
                image = blend_layer(image, warped_rgb, warped_a * gain, layer["blend"])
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
                "attachment_check": "NOT_CHECKED: verify rendered pixels separately with check_cut.py --anchors",
                "modes": [t["mode"] for t in tracks.values()],
                "intervals": [[r["start"], r["stop"]] for r in layers],
                "minimum_inlier_fraction": [round(t["minimum"], 3) for t in tracks.values()],
            }
        )
    )


if __name__ == "__main__":
    cli(main)
