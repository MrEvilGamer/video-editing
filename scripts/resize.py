"""Make a controlled SDR detail comparison at a new size without inventing features."""

import argparse

from media import aperture, cli, cv, json, np, probe, render, video


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--end", type=int, required=True, help="Exclusive frame")
    p.add_argument("--long-edge", type=int, required=True)
    p.add_argument("--detail", type=float, default=0, help="0 to .5, luma detail gain, default off")
    a = p.parse_args()
    path, doc = probe(a.source)
    w, h = aperture(video(doc)[0])
    ratio = a.long_edge / max(w, h)
    W, H = [2 * round(d * ratio / 2) for d in (w, h)]
    if a.long_edge % 2 or min(W, H) < 16 or ratio > 4 or not 0 <= a.detail <= 0.5:
        raise ValueError("Use an even long edge up to 4x and detail gain from 0 to 0.5")

    def draw(i, x):
        out = cv.resize(x, (W, H), interpolation=cv.INTER_LANCZOS4 if ratio > 1 else cv.INTER_AREA)
        if not a.detail:
            return out
        # Limit the high frequency addition to local support and avoid lifting noise.
        y = cv.cvtColor(out, cv.COLOR_BGR2GRAY).astype("float32")
        high = y - cv.GaussianBlur(y, (0, 0), 1.1)
        d = np.sign(high) * np.clip((np.abs(high) - 1.5) * a.detail, 0, 4)
        d = np.clip(y + d, cv.erode(y, None), cv.dilate(y, None)) - y
        return np.rint(np.clip(out + d[:, :, None], 0, 255)).astype("uint8")

    result = render(path, doc, a.destination, a.first, a.end, draw, (W, H))
    print(
        json.dumps(
            {"file": result, "source": [w, h], "proof": [W, H], "scale": ratio, "detail": a.detail}
        )
    )


if __name__ == "__main__":
    cli(main)
