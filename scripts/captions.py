"""Kinetic word-synced ASS captions with safe-zone checks AND Text-Behind-Subject compositing."""

import argparse
import subprocess as sp
from pathlib import Path

from media import aperture, cli, cv, frames, json, np, probe, render, video

STYLES = {
    "karaoke": {"font": "Arial", "size": 74, "primary": "&H00FFFFFF", "highlight": "&H003CE0FF", "outline": 4, "bold": -1, "upper": True},
    "editorial": {"font": "Georgia", "size": 64, "primary": "&H00F4F4F5", "highlight": "&H005777D9", "outline": 3, "bold": 0, "upper": False},
    "cinema": {"font": "Arial", "size": 48, "primary": "&H00F0F0F0", "highlight": "&H00FFFFFF", "outline": 2, "bold": 0, "upper": False},
    "pop": {"font": "Impact", "size": 84, "primary": "&H00FFFFFF", "highlight": "&H0038D9FF", "outline": 5, "bold": -1, "upper": True},
}


def ass_time(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def load_words(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    raw = data if isinstance(data, list) else data.get("words", [])
    if not raw and isinstance(data, dict) and "segments" in data:
        for seg in data["segments"]:
            raw.extend(seg.get("words", []))
    out = []
    for item in raw:
        w = str(item.get("word") or item.get("text") or "").strip()
        if w:
            out.append({"word": w, "start": float(item["start"]), "end": float(item["end"])})
    if not out:
        raise ValueError("No words found in transcript JSON")
    return sorted(out, key=lambda x: x["start"])


def group_pages(words, max_words=4, max_gap=0.75):
    pages = []
    cur = []
    for w in words:
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > max_gap):
            pages.append(cur)
            cur = []
        cur.append(w)
    if cur:
        pages.append(cur)
    return pages


def safe_zone_check(w, h, margin_v, font_size):
    """Audit vertical 9:16 Reels/TikTok/Shorts UI safe zones (top 11.5%, bottom 23.5%)."""
    warnings = []
    if h > w:
        top_ui = round(h * (220 / 1920))
        bot_ui = round(h * (450 / 1920))
        text_bottom = h - margin_v
        text_top = text_bottom - font_size * 1.4
        if text_bottom > h - bot_ui:
            warnings.append(f"Caption bottom y={int(text_bottom)} enters 9:16 bottom UI zone (>{h - bot_ui}px)")
        if text_top < top_ui:
            warnings.append(f"Caption top y={int(text_top)} enters 9:16 top UI zone (<{top_ui}px)")
    return warnings


def cmd_ass(a):
    words = load_words(a.words)
    w, h = 1080, 1920
    if a.video:
        vp, doc = probe(a.video)
        w, h = aperture(video(doc)[0])
    elif a.size:
        w, h = (int(x) for x in a.size.lower().split("x"))
    st = STYLES[a.style]
    scale = min(w, h) / 1080.0
    fsize = max(24, int(round(st["size"] * scale)))
    # Default safe vertical margin: 28% up on 9:16 Reels (above bottom 450px UI), 8% on 16:9
    margin_v = a.margin_v if a.margin_v is not None else (int(round(h * 0.27)) if h > w else int(round(h * 0.08)))
    margin_lr = int(round(w * (0.09 if h > w else 0.06)))
    pages = group_pages(words, max_words=a.max_words)

    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {w}",
            f"PlayResY: {h}",
            "WrapStyle: 2",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Default,{st['font']},{fsize},{st['primary']},{st['highlight']},&H00121212,&H64000000,{st['bold']},0,0,0,100,100,0,0,1,{st['outline']},2,2,{margin_lr},{margin_lr},{margin_v},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )
    events = []
    for page in pages:
        p_start = page[0]["start"]
        p_end = page[-1]["end"]
        if a.style in ("karaoke", "pop"):
            # Active-word highlight event per spoken token so active word pops in hero color
            for idx, tok in enumerate(page):
                t0 = tok["start"]
                t1 = page[idx + 1]["start"] if idx + 1 < len(page) else max(tok["end"], p_end)
                parts = []
                for j, wd in enumerate(page):
                    label = wd["word"].upper() if st["upper"] else wd["word"]
                    if j == idx:
                        pop_tag = r"\fscx112\fscy112\t(0,110,\fscx100\fscy100)" if a.style == "pop" else ""
                        parts.append(f"{{\\c{st['highlight']}{pop_tag}}}{label}{{\\c{st['primary']}\\fscx100\\fscy100}}")
                    else:
                        parts.append(label)
                events.append(f"Dialogue: 0,{ass_time(t0)},{ass_time(t1)},Default,,0,0,0,,{' '.join(parts)}")
        else:
            line = " ".join(w["word"].upper() if st["upper"] else w["word"] for w in page)
            events.append(f"Dialogue: 0,{ass_time(p_start)},{ass_time(p_end)},Default,,0,0,0,,{line}")

    ass_out = Path(a.ass).resolve()
    if ass_out.exists():
        raise ValueError("Choose a NEW .ass output path")
    ass_out.write_text(header + "\n" + "\n".join(events) + "\n", encoding="utf8")
    warnings = safe_zone_check(w, h, margin_v, fsize)

    burned = None
    if a.burn:
        if not a.video:
            raise ValueError("Supply --video when using --burn")
        burn_out = Path(a.burn).resolve()
        if burn_out.exists() or burn_out.suffix.lower() != ".mp4":
            raise ValueError("Choose a NEW .mp4 for --burn")
        # Escape Windows drive colon and backslashes for libass filter
        esc = ass_out.as_posix().replace(":", r"\:")
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-n",
                "-i",
                str(Path(a.video).resolve()),
                "-vf",
                f"ass='{esc}',scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "15",
                "-c:a",
                "copy",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-colorspace",
                "bt709",
                "-movflags",
                "+faststart",
                str(burn_out),
            ],
            check=True,
        )
        burned = str(burn_out)

    print(
        json.dumps(
            {
                "ass": str(ass_out),
                "style": a.style,
                "pages": len(pages),
                "events": len(events),
                "canvas": [w, h],
                "safe_zone_warnings": warnings,
                "burned": burned,
            },
            indent=2,
        )
    )


def render_text_rgba(text, w, h, y_frac, color_hex, scale_frac=0.22):
    """Render bold centered display text onto an (h, w, 4) RGBA uint8 buffer (uses PIL if available)."""
    hx = color_hex.lstrip("#")
    r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    try:
        from PIL import Image, ImageDraw, ImageFont

        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        px = max(28, int(round(min(w, h) * scale_frac)))
        font = None
        for cand in ("arialbd.ttf", "Impact.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"):
            try:
                font = ImageFont.truetype(cand, px)
                break
            except OSError:
                continue
        if font is None:
            font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        # Auto-fit inside 90% of width
        if tw > w * 0.90 and hasattr(font, "path"):
            px = max(20, int(px * (w * 0.90) / max(1, tw)))
            font = ImageFont.truetype(font.path, px)
            bbox = draw.textbbox((0, 0), text, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = (w - tw) // 2 - bbox[0]
        y = int(round(h * y_frac - th * 0.5)) - bbox[1]
        # Subtle dark drop shadow behind letters
        draw.text((x + 3, y + 5), text, font=font, fill=(0, 0, 0, 145))
        draw.text((x, y), text, font=font, fill=(r, g, b, 255))
        arr = np.array(img, dtype=np.uint8)
        # Convert RGBA -> BGRA
        return arr[:, :, [2, 1, 0, 3]]
    except ImportError:
        bgra = np.zeros((h, w, 4), dtype=np.uint8)
        font_cv = cv.FONT_HERSHEY_DUPLEX
        fscale = max(1.0, min(w, h) * scale_frac / 28.0)
        thick = max(2, int(round(fscale * 2.4)))
        (tw, th), _ = cv.getTextSize(text, font_cv, fscale, thick)
        if tw > w * 0.90:
            fscale *= (w * 0.90) / max(1, tw)
            thick = max(2, int(round(fscale * 2.4)))
            (tw, th), _ = cv.getTextSize(text, font_cv, fscale, thick)
        org = ((w - tw) // 2, int(round(h * y_frac + th * 0.5)))
        cv.putText(bgra, text, (org[0] + 3, org[1] + 5), font_cv, fscale, (0, 0, 0, 150), thick + 2, cv.LINE_AA)
        cv.putText(bgra, text, org, font_cv, fscale, (b, g, r, 255), thick, cv.LINE_AA)
        return bgra


def auto_matte(bgr, mode):
    """Fallback foreground matte generator for green/blue chroma screen or dark/bright luma key."""
    hsv = cv.cvtColor(bgr, cv.COLOR_BGR2HSV)
    if mode == "green":
        bg = (hsv[:, :, 0] >= 35) & (hsv[:, :, 0] <= 85) & (hsv[:, :, 1] >= 60) & (hsv[:, :, 2] >= 50)
        fg = (~bg).astype(np.float32)
    elif mode == "blue":
        bg = (hsv[:, :, 0] >= 95) & (hsv[:, :, 0] <= 135) & (hsv[:, :, 1] >= 60) & (hsv[:, :, 2] >= 40)
        fg = (~bg).astype(np.float32)
    elif mode == "luma-fg":
        gray = cv.cvtColor(bgr, cv.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        fg = np.clip((gray - 0.35) / 0.25, 0.0, 1.0)
    else:
        raise ValueError(f"Unknown matte mode: {mode}")
    return cv.GaussianBlur(fg, (0, 0), 1.4)


def cmd_behind(a):
    """Composite kinetic display headline BEHIND a moving foreground subject using holdout mattes."""
    path, doc = probe(a.source)
    v, fps = video(doc)
    w, h = aperture(v)
    if not a.holdout and not a.matte:
        raise ValueError("Supply --holdout 'mattes/{frame}.png' (from SAM2/rembg) or --matte green|blue|luma-fg")
    total_f = len(list(frames(path, v, a.first, a.end, small=16)))
    end_f = a.end if a.end is not None else a.first + total_f
    start_t = a.start_frame if a.start_frame is not None else a.first
    stop_t = a.end_frame if a.end_frame is not None else end_f
    text_bgra = render_text_rgba(a.text, w, h, a.y, a.color, scale_frac=a.scale)
    text_rgb = text_bgra[:, :, :3].astype(np.float32)
    text_a = text_bgra[:, :, 3].astype(np.float32) / 255.0
    text_pixels = float((text_a > 0.2).sum())
    anim_frames = max(1, int(round(0.28 * float(fps))))
    vis_ratios = []

    def draw(i, x):
        if not (start_t <= i < stop_t):
            return x
        # Mirrored power4.out kinetic rise entrance (zero linear interpolation!)
        u = min(1.0, (i - start_t + 1) / anim_frames)
        ease = 1.0 - (1.0 - u) ** 4
        dy = (1.0 - ease) * h * 0.09
        sc = 0.90 + 0.10 * ease
        M = cv.getRotationMatrix2D(((w - 1) * 0.5, (h - 1) * 0.5), 0.0, sc)
        M[1, 2] += dy
        t_rgb = cv.warpAffine(text_rgb, M, (w, h), flags=cv.INTER_LINEAR)
        t_a = cv.warpAffine(text_a, M, (w, h), flags=cv.INTER_LINEAR) * ease

        if a.holdout:
            mp = Path(a.holdout.replace("{frame}", f"{i:06d}"))
            raw_m = cv.imdecode(np.fromfile(mp, dtype=np.uint8), cv.IMREAD_GRAYSCALE)
            if raw_m is None or raw_m.shape[:2] != (h, w):
                raise ValueError(f"Expected grayscale {w}x{h} holdout matte at {mp}")
            fg_m = raw_m.astype(np.float32) / 255.0
        else:
            fg_m = auto_matte(x, a.matte)

        # Text renders BEHIND foreground subject: effective text alpha = text_a * (1 - fg_m)
        eff_a = (t_a * (1.0 - fg_m))[:, :, None]
        if text_pixels > 0 and u >= 1.0:
            vis_ratios.append(float((eff_a[:, :, 0] > 0.2).sum()) / text_pixels)
        base = x.astype(np.float32)
        comp = base * (1.0 - eff_a) + t_rgb * eff_a
        return np.clip(np.rint(comp), 0, 255).astype(np.uint8)

    out = render(path, doc, a.destination, a.first, end_f, draw)
    mean_vis = round(float(np.mean(vis_ratios)), 3) if vis_ratios else None
    report = {
        "file": out,
        "text": a.text,
        "frames": [start_t, stop_t],
        "mean_letter_visibility": mean_vis,
    }
    if mean_vis is not None and mean_vis < 0.65:
        report["warning"] = "Less than 65% of behind-subject lettering is visible. Raise --y or shorten word."
    print(json.dumps(report, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    ca = sub.add_parser("ass", help="Generate kinetic word-synced ASS captions + optional burn-in")
    ca.add_argument("words", type=Path, help="Word-level transcript JSON")
    ca.add_argument("--ass", required=True, type=Path, help="New .ass file path")
    ca.add_argument("--video", type=Path, help="Source video (for dimensions and optional --burn)")
    ca.add_argument("--size", help="Fallback WxH if --video omitted (default 1080x1920)")
    ca.add_argument("--style", choices=sorted(STYLES), default="karaoke")
    ca.add_argument("--max-words", type=int, default=4)
    ca.add_argument("--margin-v", type=int)
    ca.add_argument("--burn", type=Path, help="Optional new .mp4 path to burn captions")

    cb = sub.add_parser("behind", help="Render bold kinetic headline BEHIND a moving subject")
    cb.add_argument("source")
    cb.add_argument("destination")
    cb.add_argument("--text", required=True)
    cb.add_argument("--holdout", help="Grayscale matte sequence pattern, e.g. 'mattes/{frame}.png'")
    cb.add_argument("--matte", choices=["green", "blue", "luma-fg"], help="Built-in chroma/luma key fallback")
    cb.add_argument("--y", type=float, default=0.34, help="Vertical center fraction (default 0.34)")
    cb.add_argument("--scale", type=float, default=0.22, help="Text height fraction of short edge")
    cb.add_argument("--color", default="#FFFFFF")
    cb.add_argument("--first", type=int, default=0)
    cb.add_argument("--end", type=int)
    cb.add_argument("--start-frame", type=int)
    cb.add_argument("--end-frame", type=int)

    a = p.parse_args()
    {"ass": cmd_ass, "behind": cmd_behind}[a.cmd](a)


if __name__ == "__main__":
    cli(main)
