"""Smart subject-tracked aspect ratio reframing (crop, blur-pad or side-by-side compare)."""

import argparse
from pathlib import Path

from media import aperture, cli, cv, frames, json, np, probe, render, video
from scipy.ndimage import gaussian_filter1d

ASPECTS = {
    "9:16": (9, 16),
    "4:5": (4, 5),
    "1:1": (1, 1),
    "16:9": (16, 9),
    "4:3": (4, 3),
}


def load_face_cascade():
    data_dir = getattr(cv, "data", None)
    if data_dir and hasattr(data_dir, "haarcascades"):
        p = Path(data_dir.haarcascades) / "haarcascade_frontalface_default.xml"
        if p.is_file():
            cas = cv.CascadeClassifier(str(p))
            if not cas.empty():
                return cas
    return None


def smooth_1d(arr, sigma):
    if len(arr) < 3 or sigma <= 0.5:
        return arr.copy()
    pad = min(len(arr) - 1, max(3, int(round(sigma * 3))))
    padded = np.pad(arr, pad, mode="edge")
    return gaussian_filter1d(padded, sigma)[pad:-pad]


def detect_centers(seq_small, cascade):
    """Return normalized subject center (cx, cy) in [0,1] per frame using face -> motion -> edge saliency."""
    n = len(seq_small)
    sh, sw = seq_small[0].shape[:2]
    cx = np.full(n, 0.5, dtype=np.float64)
    cy = np.full(n, 0.45, dtype=np.float64)
    conf = np.zeros(n, dtype=np.float64)
    prev = None
    for i, g in enumerate(seq_small):
        found = False
        if cascade is not None:
            faces = cascade.detectMultiScale(g, scaleFactor=1.12, minNeighbors=4, minSize=(24, 24))
            if len(faces) > 0:
                x, y, fw, fh = max(faces, key=lambda b: b[2] * b[3])
                cx[i] = (x + fw * 0.5) / sw
                cy[i] = (y + fh * 0.48) / sh
                conf[i] = 2.0
                found = True
        if not found:
            # Edge + motion energy centroid fallback (tracks cars, products, action without faces)
            gx = cv.Sobel(g, cv.CV_32F, 1, 0, ksize=3)
            gy = cv.Sobel(g, cv.CV_32F, 0, 1, ksize=3)
            sal = np.hypot(gx, gy)
            if prev is not None:
                sal = sal * 0.45 + cv.absdiff(g, prev).astype(np.float32) * 1.4
            thresh = float(np.percentile(sal, 88))
            wmap = np.maximum(0.0, sal - thresh)
            s = float(wmap.sum())
            if s > 1e-3:
                yy, xx = np.mgrid[0:sh, 0:sw]
                cx[i] = float((xx * wmap).sum() / s) / sw
                cy[i] = float((yy * wmap).sum() / s) / sh
                conf[i] = 0.8
        prev = g
    # Interpolate through zero-confidence frames cleanly
    good = np.where(conf > 0)[0]
    if len(good) >= 2:
        idx = np.arange(n)
        cx = np.interp(idx, good, cx[good])
        cy = np.interp(idx, good, cy[good])
    return cx, cy, int((conf >= 2.0).sum())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--aspect", choices=sorted(ASPECTS), default="9:16")
    p.add_argument("--mode", choices=["crop", "blur-pad", "compare"], default="crop")
    p.add_argument("--height", type=int, help="Optional target output height (even)")
    p.add_argument("--smooth", type=float, default=0.55, help="Virtual camera damping sigma in seconds")
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--end", type=int)
    a = p.parse_args()

    path, doc = probe(a.source)
    v, fps = video(doc)
    w, h = aperture(v)
    aw, ah = ASPECTS[a.aspect]
    target_ratio = aw / ah

    # Compute target output dimensions (even pixels)
    if a.height:
        out_h = 2 * round(a.height / 2)
        out_w = 2 * round(out_h * target_ratio / 2)
    else:
        if w / h >= target_ratio:
            out_h = h - (h % 2)
            out_w = 2 * round(out_h * target_ratio / 2)
        else:
            out_w = w - (w % 2)
            out_h = 2 * round(out_w / target_ratio / 2)
    if min(out_w, out_h) < 16:
        raise ValueError("Computed output dimensions too small")

    # Pass 1: proxy scan for subject tracking
    seq_small = [g for _, g in frames(path, v, a.first, a.end, small=360)]
    if not seq_small:
        raise ValueError("Empty frame range")
    end_f = a.first + len(seq_small)
    cascade = load_face_cascade()
    raw_cx, raw_cy, face_hits = detect_centers(seq_small, cascade)
    sigma = max(1.0, float(fps) * a.smooth)
    sm_cx = np.clip(smooth_1d(raw_cx, sigma), 0.0, 1.0)
    sm_cy = np.clip(smooth_1d(raw_cy, sigma), 0.0, 1.0)

    # Crop rectangle inside source matching target_ratio
    if w / h >= target_ratio:
        crop_h = h
        crop_w = max(2, int(round(h * target_ratio)))
    else:
        crop_w = w
        crop_h = max(2, int(round(w / target_ratio)))

    def make_crop(idx, img):
        k = idx - a.first
        x0 = int(round(sm_cx[k] * w - crop_w * 0.5))
        y0 = int(round(sm_cy[k] * h - crop_h * 0.5))
        x0 = max(0, min(w - crop_w, x0))
        y0 = max(0, min(h - crop_h, y0))
        sub = img[y0 : y0 + crop_h, x0 : x0 + crop_w]
        interp = cv.INTER_AREA if crop_w > out_w else cv.INTER_LANCZOS4
        return cv.resize(sub, (out_w, out_h), interpolation=interp)

    def make_blur_pad(img):
        # Blurred fill background + centered full original foreground
        bg = cv.resize(img, (out_w, out_h), interpolation=cv.INTER_AREA)
        bg = cv.GaussianBlur(bg, (0, 0), max(9.0, min(out_w, out_h) * 0.035))
        bg = (bg.astype(np.float32) * 0.55).astype(np.uint8)
        scl = min(out_w / w, out_h / h)
        fw, fh = max(2, int(round(w * scl))), max(2, int(round(h * scl)))
        fg = cv.resize(img, (fw, fh), interpolation=cv.INTER_AREA if scl < 1 else cv.INTER_LANCZOS4)
        ox, oy = (out_w - fw) // 2, (out_h - fh) // 2
        bg[oy : oy + fh, ox : ox + fw] = fg
        return bg

    final_wh = (out_w * 2, out_h) if a.mode == "compare" else (out_w, out_h)

    def draw(idx, img):
        if a.mode == "crop":
            return make_crop(idx, img)
        if a.mode == "blur-pad":
            return make_blur_pad(img)
        left = make_crop(idx, img)
        right = make_blur_pad(img)
        combo = np.hstack([left, right])
        cv.line(combo, (out_w, 0), (out_w, out_h - 1), (240, 240, 240), 2)
        return combo

    out = render(path, doc, a.destination, a.first, end_f, draw, wh=final_wh)
    print(
        json.dumps(
            {
                "file": out,
                "mode": a.mode,
                "aspect": a.aspect,
                "output_size": list(final_wh),
                "frames": len(seq_small),
                "face_tracked_frames": face_hits,
                "pan_range_x": [round(float(sm_cx.min()), 3), round(float(sm_cx.max()), 3)],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    cli(main)
