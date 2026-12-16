"""Catalog clips 1-by-1 in order and audit house-wise, clip-wise and emotional sequence continuity."""

import argparse
import math
from fractions import Fraction
import re
from pathlib import Path

from media import aperture, cli, cv, frames, json, np, probe, sys, timing, video

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm", ".mts", ".m2ts"}

DEFAULT_HOUSE_ZONES = [
    "exterior",
    "entry",
    "living",
    "dining",
    "kitchen",
    "hallway",
    "bedroom",
    "bath",
    "outdoor",
    "aerial",
]

BREATHING_EMOTIONS = {
    "arrival",
    "breath",
    "calm",
    "exhale",
    "intimacy",
    "payoff",
    "quiet",
    "reflection",
    "resolve",
    "stillness",
    "warmth",
    "wonder",
}

OPPOSING_MOTIONS = {
    ("pan-left", "pan-right"),
    ("pan-right", "pan-left"),
    ("tilt-up", "tilt-down"),
    ("tilt-down", "tilt-up"),
    ("push-in", "pull-out"),
    ("pull-out", "push-in"),
}

OPPOSING_LIGHTING = {
    ("bright-day", "dark-twilight"),
    ("dark-twilight", "bright-day"),
    ("warm-interior", "cool-interior"),
    ("cool-interior", "warm-interior"),
}

KINETIC_TRANSITIONS = {
    "zoom-through",
    "inverse-zoom",
    "whip-left",
    "whip-right",
    "whip-up",
    "whip-down",
    "flash-cut",
    "rgb-glitch",
}


def natural_key(path):
    parts = re.split(r"(\d+)", Path(path).name.casefold())
    return [int(p) if p.isdigit() else p for p in parts]


def collect_clips(inputs, recursive=False):
    files = []
    for raw in inputs:
        p = Path(raw).expanduser().resolve()
        if p.is_dir():
            entries = p.rglob("*") if recursive else p.iterdir()
            found = [f for f in entries if f.is_file() and f.suffix.lower() in VIDEO_EXTS]
            files.extend(sorted(found, key=lambda f: [natural_key(part) for part in f.relative_to(p).parts]))
        elif p.is_file():
            files.append(p)
        else:
            raise ValueError(f"Clip or folder not found: {raw}")
    seen = set()
    ordered = []
    for f in files:
        key = f
        if key not in seen:
            seen.add(key)
            ordered.append(f)
    if not ordered:
        raise ValueError("No video files found to catalog")
    return ordered


def sample_clip_visuals(path, v, fps, n_frames):
    """Sample near 15%, 50% and 85% plus a short middle burst for camera motion."""
    fps_f = max(1.0, float(fps))
    picks = sorted({max(0, int(n_frames * q)) for q in (0.15, 0.50, 0.85)})
    thumbs = []
    lumas, warms, sats = [], [], []
    for idx in picks:
        end_i = min(n_frames, idx + 1)
        got = list(frames(path, v, idx, end_i))
        if not got:
            raise ValueError(f"Missing sample at frame {idx} of {path}")
        img = got[0][1]
        h, w = img.shape[:2]
        scl = min(240 / max(w, h), 1.0)
        th = cv.resize(img, (max(2, round(w * scl)), max(2, round(h * scl))), interpolation=cv.INTER_AREA)
        thumbs.append(th)
        small = th
        hsv = cv.cvtColor(small, cv.COLOR_BGR2HSV)
        b, g, r = cv.split(small.astype(np.float32))
        luma = 0.0722 * b + 0.7152 * g + 0.2126 * r
        lumas.append(float(luma.mean()))
        warms.append(float((r - b).mean()))
        sats.append(float(hsv[:, :, 1].mean()))

    mean_luma = round(float(np.mean(lumas)), 1) if lumas else 0.0
    warmth = round(float(np.mean(warms)), 1) if warms else 0.0
    sat = round(float(np.mean(sats)), 1) if sats else 0.0
    if mean_luma < 65.0:
        lighting = "dark-twilight"
    elif mean_luma > 165.0:
        lighting = "bright-day"
    elif warmth > 14.0:
        lighting = "warm-interior"
    elif warmth < -10.0:
        lighting = "cool-interior"
    else:
        lighting = "balanced"

    # Measure dominant camera motion on a clean 10-frame middle window
    win = min(10, max(2, n_frames))
    mid_start = max(0, (n_frames - win) // 2)
    grays = [g for _, g in frames(path, v, mid_start, mid_start + win, small=240)]
    vx_list, vy_list, zoom_list = [], [], []
    if len(grays) >= 2:
        short_edge = float(min(grays[0].shape[:2]))
        for a, b in zip(grays[:-1], grays[1:]):
            pts = cv.goodFeaturesToTrack(a, maxCorners=120, qualityLevel=0.01, minDistance=8)
            if pts is None or len(pts) < 6:
                continue
            nxt, st, _ = cv.calcOpticalFlowPyrLK(a, b, pts, None)
            if nxt is None or st is None:
                continue
            good = st.ravel() == 1
            if int(good.sum()) < 6:
                continue
            m, _ = cv.estimateAffinePartial2D(pts[good], nxt[good], method=cv.RANSAC, ransacReprojThreshold=2.0)
            if m is None:
                continue
            sc = float(np.hypot(m[0, 0], m[0, 1]))
            vx_list.append(float(m[0, 2]) / short_edge * 100.0 * fps_f)
            vy_list.append(float(m[1, 2]) / short_edge * 100.0 * fps_f)
            zoom_list.append((sc - 1.0) * 100.0 * fps_f)

    vx = round(float(np.median(vx_list)), 2) if vx_list else 0.0
    vy = round(float(np.median(vy_list)), 2) if vy_list else 0.0
    zoom_rate = round(float(np.median(zoom_list)), 2) if zoom_list else 0.0
    speed = float(np.hypot(vx, vy))

    # Apparent scene shift vx < 0 means camera pans right; sc > 1 means camera pushes in
    if speed < 4.0 and abs(zoom_rate) < 3.0:
        motion = "steady"
    elif abs(zoom_rate) >= 3.5 and abs(zoom_rate) >= speed * 0.55:
        motion = "push-in" if zoom_rate > 0 else "pull-out"
    elif abs(vx) >= abs(vy) * 1.4:
        motion = "pan-right" if vx < 0 else "pan-left"
    elif abs(vy) >= abs(vx) * 1.4:
        motion = "tilt-down" if vy < 0 else "tilt-up"
    else:
        motion = "diagonal-glide"

    return {
        "thumbs": thumbs,
        "sample_frames": picks,
        "mean_luma": mean_luma,
        "warmth": warmth,
        "saturation": sat,
        "lighting": lighting,
        "motion": motion,
        "motion_vx_pct_s": vx,
        "motion_vy_pct_s": vy,
        "motion_zoom_pct_s": zoom_rate,
    }


def fit_tile(image, width, height):
    h, w = image.shape[:2]
    ratio = min(width / w, height / h)
    tw, th = max(1, round(w * ratio)), max(1, round(h * ratio))
    left, top = (width - tw) // 2, (height - th) // 2
    tile = np.full((height, width, 3), 24, dtype=np.uint8)
    tile[top:top + th, left:left + tw] = cv.resize(image, (tw, th), interpolation=cv.INTER_AREA)
    return tile


def write_catalog_sheets(rows, thumbs_per_row, out_dir, per_sheet=16):
    tile_w = 240
    label_h = 28
    paths = []
    total_sheets = max(1, (len(rows) + per_sheet - 1) // per_sheet)
    for s_idx in range(total_sheets):
        chunk_rows = rows[s_idx * per_sheet : (s_idx + 1) * per_sheet]
        chunk_thumbs = thumbs_per_row[s_idx * per_sheet : (s_idx + 1) * per_sheet]
        row_imgs = []
        for row, thumbs in zip(chunk_rows, chunk_thumbs):
            tile_h = max([135] + [im.shape[0] for im in thumbs])
            strip = []
            for idx in range(3):
                if idx < len(thumbs):
                    im = fit_tile(thumbs[idx], tile_w, tile_h)
                else:
                    im = np.full((tile_h, tile_w, 3), 24, dtype=np.uint8)
                strip.append(im)
            band = np.hstack(strip)
            header = np.full((label_h, band.shape[1], 3), 18, dtype=np.uint8)
            caption = (
                f"#{row['clip_index']:02d} {row['filename']} | "
                f"{row['duration_s']:.2f}s | {row['motion']} | {row['lighting']}"
            )
            cv.putText(
                header,
                caption[:92],
                (8, 19),
                cv.FONT_HERSHEY_SIMPLEX,
                0.48,
                (175, 230, 255),
                1,
                cv.LINE_AA,
            )
            row_imgs.append(np.vstack([header, band]))
        sheet = np.vstack(row_imgs)
        name = "catalog-sheet.jpg" if total_sheets == 1 else f"catalog-sheet-{s_idx + 1:02d}.jpg"
        sheet_path = out_dir / name
        with sheet_path.open("xb") as f:
            f.write(cv.imencode(".jpg", sheet, [cv.IMWRITE_JPEG_QUALITY, 90])[1].tobytes())
        paths.append(str(sheet_path))
    return paths


def cmd_catalog(a):
    out_dir = Path(a.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=False)
    clips = collect_clips(a.inputs, recursive=a.recursive)
    rows = []
    thumbs_all = []
    for idx, clip_path in enumerate(clips, 1):
        path, doc = probe(clip_path)
        v, fps = video(doc)
        w, h = aperture(v)
        grid = timing(path, v, fps)
        n_frames = max(1, grid["frames"])
        dur_s = round(n_frames / float(fps), 3)
        has_audio = any(s.get("codec_type") == "audio" for s in doc.get("streams", []))
        tags = doc.get("format", {}).get("tags", {}) or {}
        creation = tags.get("creation_time") or (v.get("tags", {}) or {}).get("creation_time")
        vis = sample_clip_visuals(path, v, fps, n_frames)
        thumbs_all.append(vis.pop("thumbs"))
        rows.append(
            {
                "clip_index": idx,
                "filename": path.name,
                "source": str(path),
                "size": f"{w}x{h}",
                "fps": str(fps),
                "frames": n_frames,
                "duration_s": dur_s,
                "has_audio": has_audio,
                "creation_time": creation,
                **vis,
            }
        )

    sheet_paths = write_catalog_sheets(rows, thumbs_all, out_dir)

    catalog = {
        "mode": a.mode,
        "clip_count": len(rows),
        "total_source_s": round(sum(r["duration_s"] for r in rows), 3),
        "contact_sheet": sheet_paths[0],
        "contact_sheets": sheet_paths,
        "clips": rows,
    }
    catalog_path = out_dir / "catalog.json"
    catalog_path.write_text(json.dumps(catalog, indent=2), encoding="utf8")

    template = {
        "project": a.project or out_dir.name,
        "mode": a.mode,
        "catalog_file": str(catalog_path),
        "overall_emotion": "",
        "story_promise": "",
        "zones_order": DEFAULT_HOUSE_ZONES if a.mode == "house-tour" else [],
        "reviews": [
            {"clip_index": r["clip_index"], "coverage": "pending", "ranges_s": [], "observation": ""}
            for r in rows
        ],
        "shots": [
            {
                "clip_index": r["clip_index"],
                "source": r["source"],
                "in_s": 0.0,
                "out_s": r["duration_s"],
                "zone": "",
                "emotion": "",
                "why_next": "",
                "transition": "cut",
                "lighting": r["lighting"],
                "motion": r["motion"],
            }
            for r in rows
        ],
        "unused_clips": [],
    }
    plan_path = out_dir / "plan.template.json"
    plan_path.write_text(json.dumps(template, indent=2), encoding="utf8")

    print(
        json.dumps(
            {
                "clip_count": len(rows),
                "total_source_s": catalog["total_source_s"],
                "catalog": str(catalog_path),
                "plan_template": str(plan_path),
                "contact_sheet": sheet_paths[0],
                "contact_sheets": sheet_paths,
            },
            indent=2,
        )
    )


def _norm_key(value):
    return str(value or "").strip().casefold()


def _source_key(value, base_dir):
    return (base_dir / Path(value)).resolve()


def review_coverage(rows, catalog, selections, issue):
    """Check the editor's log against source time. Decoding alone never marks a clip reviewed."""
    counts = {"samples": 0, "ranges": 0, "full": 0}
    if not isinstance(rows, list) or not catalog:
        issue("FAIL", "missing_review_data", "Supply the source catalog and a reviews list.")
        return counts
    seen = set()
    for row in rows:
        index = row.get("clip_index") if isinstance(row, dict) else None
        if type(index) is not int or index not in catalog or index in seen:
            issue("FAIL", "invalid_review_index", f"Unknown or repeated review index {index}.")
            continue
        seen.add(index)
        mode = _norm_key(row.get("coverage"))
        note = row.get("observation")
        if mode not in counts or not isinstance(note, str) or _norm_key(note) in ("", "todo", "tbd", "pending"):
            issue("FAIL", "unreviewed_clip", f"Record coverage and a take-specific observation for clip #{index}.")
            continue
        spans = row.get("ranges_s", [])
        duration = float(catalog[index]["duration_s"])
        if not isinstance(spans, list) or (mode == "ranges") != bool(spans) or any(
            not isinstance(span, list) or len(span) != 2
            or any(type(n) not in (float, int) or not math.isfinite(n) for n in span)
            or not 0 <= span[0] < span[1] <= duration + 0.001
            for span in spans
        ):
            issue("FAIL", "invalid_review_ranges", f"Check reviewed source intervals for clip #{index}.")
            continue
        counts[mode] += 1
        if mode == "full":
            continue
        for start, end, shot in selections.get(index, []):
            covered = start
            for a, b in sorted(spans):
                if a <= covered + 0.001:
                    covered = max(covered, b)
            if covered < end - 0.001:
                issue("FAIL", "unseen_selection",
                      f"Review clip #{index} in motion from {start:g} to {end:g}s with handles.", shot)
    for index in sorted(catalog.keys() - seen):
        issue("FAIL", "missing_clip_review", f"No review recorded for clip #{index}.")
    return counts


def audit_plan(plan_path, catalog_path=None, require_review=False):
    plan_file = Path(plan_path).expanduser().resolve()
    plan = json.loads(plan_file.read_text(encoding="utf8"))
    base_dir = plan_file.parent

    cat_file = catalog_path or plan.get("catalog_file")
    catalog_by_idx = {}
    catalog_by_name = {}
    catalog_by_path = {}
    catalog_clips = []
    if cat_file:
        cp = Path(cat_file)
        cp = (Path.cwd() if catalog_path else base_dir) / cp
        if cp.is_file():
            cat_doc = json.loads(cp.read_text(encoding="utf8"))
            catalog_clips = cat_doc.get("clips", [])
            for item in catalog_clips:
                key = _source_key(item["source"], cp.parent)
                ci = int(item["clip_index"])
                if ci in catalog_by_idx or key in catalog_by_path:
                    raise ValueError(f"Duplicate catalog ID or path for clip #{ci}")
                catalog_by_idx[ci] = item
                catalog_by_path[key] = item
                catalog_by_name.setdefault(key.name.casefold(), []).append(item)

    mode = _norm_key(plan.get("mode") or "house-tour")
    if mode not in ("house-tour", "chronological", "narrative", "montage"):
        raise ValueError(f"Unsupported sequence mode: {mode}")

    shots = plan.get("shots") or []
    unused = plan.get("unused_clips") or []
    zones_order_raw = plan.get("zones_order") or []
    zones_order = [_norm_key(z) for z in zones_order_raw if str(z).strip()]
    zone_rank = {z: i for i, z in enumerate(zones_order)}

    issues = []

    def add_issue(severity, code, message, shot_index=None):
        entry = {"severity": severity, "code": code, "message": message}
        if shot_index is not None:
            entry["shot_index"] = shot_index
        issues.append(entry)

    if cat_file and not catalog_clips:
        add_issue("FAIL", "missing_catalog", f"Cannot verify coverage from a missing or empty catalog at {cp}.")

    def resolve_clip(row, shot_number=None):
        raw = row.get("clip_index")
        if raw is not None and not re.fullmatch(r"[1-9][0-9]*", str(raw)):
            raise ValueError(f"Invalid clip_index {raw!r}. Use a positive integer.")
        selected = catalog_by_idx.get(int(raw)) if raw is not None else None
        src = str(row.get("source") or "").strip()
        if not catalog_clips:
            return None
        if raw is not None and selected is None:
            add_issue("FAIL", "unknown_clip_index", f"Unknown catalog clip #{raw}.", shot_number)
            return None
        if not src and selected:
            return selected
        matched = catalog_by_path.get(_source_key(src, base_dir)) if src else None
        if not matched and src and Path(src).name == src:
            options = catalog_by_name.get(src.casefold(), [])
            if selected in options:
                matched = selected
            elif len(options) == 1:
                matched = options[0]
        if not matched or (selected and matched != selected):
            add_issue("FAIL", "catalog_identity", f"Check catalog ID and exact source path for {src!r}.", shot_number)
            return None
        return matched

    overall_emotion = str(plan.get("overall_emotion") or "").strip()
    if len(overall_emotion) < 12 or overall_emotion.casefold() in ("none", "tbd", "todo", "n/a"):
        add_issue(
            "FAIL",
            "missing_overall_emotion",
            "Describe the genuine overall emotion of the piece in overall_emotion before cutting.",
        )

    story_promise = str(plan.get("story_promise") or "").strip()
    if len(story_promise) < 10:
        add_issue(
            "REVIEW",
            "missing_story_promise",
            "Add a one-sentence story_promise explaining the journey and final payoff.",
        )

    if not shots:
        add_issue("FAIL", "empty_sequence", "Sequence plan contains zero shots.")

    if mode == "house-tour" and len(zones_order) < 2:
        add_issue(
            "FAIL",
            "missing_zones_order",
            "house-tour mode requires zones_order listing the room-by-room path (1 by 1).",
        )

    # Track state across shots
    seen_spans = {}
    closed_zones = set()
    prev_zone = None
    prev_zone_rank = None
    prev_clip_idx = None
    prev_lighting = None
    prev_luma = None
    prev_motion = None
    callbacks = 0
    kinetic_cuts = 0
    non_callback_order_steps = 0
    non_callback_inversions = 0
    durations = []
    timeline_rate = None
    if "timeline_fps" in plan:
        try:
            timeline_rate = Fraction(str(plan["timeline_fps"]))
            if timeline_rate <= 0:
                raise ValueError
        except (ValueError, ZeroDivisionError):
            add_issue("FAIL", "invalid_timeline_rate", "Use a positive rational timeline_fps.")
            timeline_rate = None
    spans_declared = timeline_rate and any("start" in s or "stop" in s for s in shots)
    emotions = []
    zone_path = []
    used_indices = set()
    selections = {}

    for idx, raw_shot in enumerate(shots):
        s_num = idx + 1
        cat = resolve_clip(raw_shot, s_num)
        c_idx = cat["clip_index"] if cat else raw_shot.get("clip_index")
        if c_idx is not None:
            c_idx = int(c_idx)
            if cat:
                used_indices.add(c_idx)
        src_str = str(raw_shot.get("source") or (cat["source"] if cat else "")).strip()
        if not src_str:
            add_issue("FAIL", "missing_source", "Shot is missing source filename/path.", s_num)

        in_s = float(raw_shot.get("in_s", 0.0))
        out_s = float(raw_shot.get("out_s", cat["duration_s"] if cat else 0.0))
        dur_s = round(out_s - in_s, 4)
        if cat:
            selections.setdefault(c_idx, []).append((in_s, out_s, s_num))
        if not math.isfinite(dur_s) or in_s < 0 or dur_s <= 0.05:
            add_issue("FAIL", "invalid_span", f"Shot span [{in_s}, {out_s}] must have positive duration.", s_num)
        elif cat and out_s > float(cat["duration_s"]) + 0.001:
            add_issue(
                "FAIL",
                "span_exceeds_source",
                f"out_s ({out_s:.2f}s) exceeds cataloged source duration ({cat['duration_s']:.2f}s).",
                s_num,
            )
        # Source bounds stay on the media clock. Pacing uses the record clock.
        if spans_declared:
            a, b = raw_shot.get("start"), raw_shot.get("stop")
            if type(a) is not int or type(b) is not int or not 0 <= a < b:
                add_issue("FAIL", "invalid_record_span", "Use integer start and exclusive stop on each shot.", s_num)
            else:
                dur_s = float((b - a) / timeline_rate)
        durations.append(max(0.0, dur_s))

        zone = _norm_key(raw_shot.get("zone"))
        emotion = _norm_key(raw_shot.get("emotion"))
        why_next = str(raw_shot.get("why_next") or "").strip()
        is_callback = bool(raw_shot.get("callback", False))
        cb_reason = str(raw_shot.get("callback_reason") or "").strip()
        reorder_reason = str(raw_shot.get("reorder_reason") or "").strip()
        bridge_reason = str(raw_shot.get("bridge_reason") or "").strip()
        lighting_reason = str(raw_shot.get("lighting_change_reason") or "").strip()
        trans = _norm_key(raw_shot.get("transition") or "cut")
        beat_accent = bool(raw_shot.get("beat_accent", False))

        if not zone:
            add_issue("FAIL", "missing_zone", "Every shot must declare its room/zone or scene chapter.", s_num)
        if not emotion or emotion in ("random", "filler", "none", "tbd"):
            add_issue("FAIL", "missing_emotion", "Every shot must declare a real emotional role.", s_num)
        else:
            emotions.append(emotion)
        if len(why_next) < 6:
            add_issue(
                "FAIL",
                "missing_why_next",
                "Explain why this exact clip comes next in why_next (no random clip picks).",
                s_num,
            )

        if is_callback:
            callbacks += 1
            if len(cb_reason) < 6:
                add_issue(
                    "FAIL",
                    "unjustified_callback",
                    "callback=true requires a clear callback_reason explaining the narrative payoff.",
                    s_num,
                )

        # Duplicate overlapping source span guard
        if src_str and out_s - in_s > 0.05 and not is_callback:
            sk = c_idx if cat else _source_key(src_str, base_dir)
            for prev_num, (p0, p1) in seen_spans.get(sk, []):
                ov = min(out_s, p1) - max(in_s, p0)
                if ov > 0.25:
                    add_issue(
                        "FAIL",
                        "duplicate_source_span",
                        f"Overlaps shot #{prev_num} ({p0:.2f}-{p1:.2f}s) from the same clip without callback=true.",
                        s_num,
                    )
            seen_spans.setdefault(sk, []).append((s_num, (in_s, out_s)))

        # Zone-wise / House-wise progression rules
        if zone:
            if not zone_path or zone_path[-1] != zone:
                zone_path.append(zone)
            if zones_order:
                if zone not in zone_rank:
                    add_issue(
                        "FAIL",
                        "unknown_zone",
                        f"Zone '{zone}' is not listed in zones_order {zones_order}.",
                        s_num,
                    )
                elif not is_callback:
                    rank = zone_rank[zone]
                    if prev_zone is not None and zone != prev_zone:
                        closed_zones.add(prev_zone)
                        if zone in closed_zones:
                            add_issue(
                                "FAIL",
                                "zone_revisit",
                                f"Returned to already-visited zone '{zone}' after leaving it. Group each room cleanly or mark an intentional callback.",
                                s_num,
                            )
                        elif prev_zone_rank is not None and rank < prev_zone_rank:
                            add_issue(
                                "FAIL",
                                "zone_backtrack",
                                f"Moved backward in zones_order from '{prev_zone}' to '{zone}'. Follow the house 1-by-1.",
                                s_num,
                            )
                        elif (
                            mode == "house-tour"
                            and prev_zone_rank is not None
                            and (rank - prev_zone_rank) >= 3
                            and not bridge_reason
                        ):
                            add_issue(
                                "REVIEW",
                                "abrupt_zone_jump",
                                f"Jumped from '{prev_zone}' to '{zone}' skipping intermediate rooms. Add a connecting shot or bridge_reason.",
                                s_num,
                            )
                    prev_zone_rank = rank
            elif prev_zone is not None and zone != prev_zone and not is_callback:
                closed_zones.add(prev_zone)
                if zone in closed_zones and mode in ("house-tour", "chronological"):
                    add_issue(
                        "FAIL",
                        "zone_revisit",
                        f"Returned to already-visited zone '{zone}' without callback=true.",
                        s_num,
                    )

        # Clip-wise / Sequential order check
        if c_idx is not None and prev_clip_idx is not None and not is_callback:
            non_callback_order_steps += 1
            if c_idx < prev_clip_idx:
                non_callback_inversions += 1
                if mode == "chronological" and not reorder_reason:
                    add_issue(
                        "FAIL",
                        "out_of_order_clip",
                        f"Clip #{c_idx} follows later clip #{prev_clip_idx} in chronological mode without reorder_reason.",
                        s_num,
                    )
                elif mode == "house-tour" and prev_zone == zone and not reorder_reason:
                    add_issue(
                        "REVIEW",
                        "in_zone_clip_jump",
                        f"Inside zone '{zone}', clip #{c_idx} jumps behind clip #{prev_clip_idx}. Confirm the 1-by-1 progression or note reorder_reason.",
                        s_num,
                    )

        # Lighting, motion, and transition weirdness checks
        lighting = _norm_key(raw_shot.get("lighting") or (cat["lighting"] if cat else ""))
        motion = _norm_key(raw_shot.get("motion") or (cat["motion"] if cat else ""))
        cur_luma = raw_shot.get("mean_luma")
        if cur_luma is None and cat is not None:
            cur_luma = cat.get("mean_luma")

        if prev_zone is not None and zone == prev_zone and not is_callback and not lighting_reason:
            if (prev_lighting, lighting) in OPPOSING_LIGHTING:
                add_issue(
                    "REVIEW",
                    "lighting_whiplash",
                    f"Abrupt lighting shift ({prev_lighting} -> {lighting}) inside the same zone '{zone}'. Add lighting_change_reason or match light.",
                    s_num,
                )
            elif prev_luma is not None and cur_luma is not None and abs(float(cur_luma) - float(prev_luma)) > 75.0:
                add_issue(
                    "REVIEW",
                    "lighting_whiplash",
                    f"Large brightness jump ({prev_luma:.0f} -> {cur_luma:.0f}) inside zone '{zone}'.",
                    s_num,
                )

        if prev_motion and motion and (prev_motion, motion) in OPPOSING_MOTIONS and not bridge_reason:
            add_issue(
                "REVIEW",
                "motion_pingpong",
                f"Opposing camera direction ({prev_motion} -> {motion}) across cut. Match travel direction, cut to stillness, or add bridge_reason.",
                s_num,
            )

        if idx > 0 and trans in KINETIC_TRANSITIONS:
            kinetic_cuts += 1
            if mode in ("house-tour", "narrative") and emotion in BREATHING_EMOTIONS and not bridge_reason:
                add_issue(
                    "REVIEW",
                    "unmotivated_fx_weirdness",
                    f"Kinetic transition '{trans}' entering emotional '{emotion}' shot in {mode} mode. Prefer a clean straight cut or doorway glide.",
                    s_num,
                )

        # Emotional breathing hold check
        min_breath = 1.2 if mode == "montage" else 1.8
        if emotion in BREATHING_EMOTIONS and dur_s < min_breath and not beat_accent:
            add_issue(
                "REVIEW",
                "rushed_emotion_hold",
                f"Shot marked '{emotion}' lasts only {dur_s:.2f}s (< {min_breath:.1f}s). Give emotional beats room to breathe.",
                s_num,
            )
        elif mode in ("house-tour", "narrative", "chronological") and dur_s < 1.0 and not beat_accent:
            add_issue(
                "REVIEW",
                "flash_cut_pacing",
                f"Shot lasts {dur_s:.2f}s in {mode} mode without beat_accent=true. Avoid jarring micro-cuts.",
                s_num,
            )

        if not is_callback:
            prev_zone = zone or prev_zone
            if c_idx is not None:
                prev_clip_idx = c_idx
        prev_lighting = lighting or prev_lighting
        prev_luma = cur_luma if cur_luma is not None else prev_luma
        prev_motion = motion or prev_motion

    # Global sequence checks
    max_callbacks = max(1, min(2, int(len(shots) * 0.2))) if shots else 0
    if callbacks > max_callbacks:
        add_issue(
            "FAIL",
            "excessive_callbacks",
            f"Too many callbacks ({callbacks} > {max_callbacks}). Do not mark random out-of-order clips as callbacks.",
        )

    if non_callback_order_steps >= 4 and (non_callback_inversions / non_callback_order_steps) > 0.45:
        sev = "FAIL" if mode in ("chronological", "house-tour") else "REVIEW"
        add_issue(
            sev,
            "random_clip_order",
            f"Clip indices reverse direction on {non_callback_inversions}/{non_callback_order_steps} transitions — sequence feels shuffled rather than 1-by-1.",
        )

    if len(shots) >= 4 and mode in ("house-tour", "narrative") and kinetic_cuts / max(1, len(shots) - 1) > 0.35:
        add_issue(
            "REVIEW",
            "unmotivated_fx_weirdness",
            f"{kinetic_cuts} of {len(shots) - 1} cuts use flashy kinetic transitions in {mode} mode. Let straight cuts and natural motion carry the feeling.",
        )

    # Robotic uniform cut-length check (5+ consecutive cuts with <= 0.18s spread)
    if len(durations) >= 5:
        for i in range(len(durations) - 4):
            win_d = durations[i : i + 5]
            if (max(win_d) - min(win_d)) <= 0.18:
                add_issue(
                    "REVIEW",
                    "robotic_pacing",
                    f"Shots #{i + 1}-#{i + 5} all share nearly identical length ({min(win_d):.2f}-{max(win_d):.2f}s). Vary hold lengths to match emotional phrasing.",
                    i + 1,
                )
                break

    if len(emotions) >= 5 and len(set(emotions)) == 1:
        add_issue(
            "REVIEW",
            "flat_emotional_arc",
            f"All {len(emotions)} shots share one emotion ('{emotions[0]}'). Shape a genuine progression from opening through peak to exhale.",
        )

    # Check catalog coverage so clips aren't ignored without inspection
    unaccounted = []
    if catalog_clips:
        unused_indices = set()
        for u_idx, u in enumerate(unused, 1):
            item = resolve_clip(u)
            if item:
                ci = int(item["clip_index"])
                if ci in used_indices or ci in unused_indices:
                    add_issue("FAIL", "conflicting_disposition", f"Check repeated or contradictory skip for clip #{ci}.")
                unused_indices.add(ci)
            if len(str(u.get("reason") or "").strip()) < 4:
                add_issue("REVIEW", "missing_skip_reason", f"unused_clips entry #{u_idx} needs a brief reason.")
        for item in catalog_clips:
            ci = int(item["clip_index"])
            if ci not in used_indices and ci not in unused_indices:
                unaccounted.append(f"#{ci:02d} {item['filename']}")
        if unaccounted:
            add_issue(
                "REVIEW",
                "unaccounted_catalog_clips",
                f"Clips in catalog not placed or listed in unused_clips: {', '.join(unaccounted[:8])}. Review every clip 1-by-1.",
            )

    coverage = None
    if require_review or "reviews" in plan:
        coverage = review_coverage(plan.get("reviews"), catalog_by_idx, selections, add_issue)
    fails = [x for x in issues if x["severity"] == "FAIL"]
    reviews = [x for x in issues if x["severity"] == "REVIEW"]
    status = "FAIL" if fails else ("REVIEW" if reviews else "PASS")

    return {
        "project": plan.get("project", plan_file.stem),
        "mode": mode,
        "overall_emotion": overall_emotion,
        "shot_count": len(shots),
        "logged_review": coverage,
        "total_duration_s": round(sum(durations), 3),
        "zone_path": zone_path,
        "emotional_arc": emotions,
        "callbacks": callbacks,
        "status": status,
        "issues": issues,
    }


def cmd_audit(a):
    report = audit_plan(a.plan, catalog_path=a.catalog, require_review=a.require_review)
    print(json.dumps(report, indent=2))
    if report["status"] == "FAIL" or (a.strict and report["status"] != "PASS"):
        sys.exit(1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("catalog", help="Inspect and catalog every clip 1-by-1 in order with contact sheet + template")
    c.add_argument("inputs", nargs="+", help="Folder(s) or clip paths to catalog in natural 1-by-1 order")
    c.add_argument("--out", required=True, help="Fresh output directory for catalog.json, plan.template.json and contact sheet")
    c.add_argument("--mode", choices=["house-tour", "chronological", "narrative", "montage"], default="house-tour")
    c.add_argument("--project", help="Project name for the generated plan template")
    c.add_argument("--recursive", action="store_true", help="Include nested camera folders below each input")

    au = sub.add_parser("audit", help="Verify 1-by-1 house-wise/clip-wise order, anti-weirdness and emotional pacing")
    au.add_argument("plan", help="Sequence plan JSON file")
    au.add_argument("--catalog", help="Optional catalog.json override to check full clip coverage and measured descriptors")
    au.add_argument("--strict", action="store_true", help="Exit nonzero on REVIEW warnings as well as FAIL errors")
    au.add_argument("--require-review", action="store_true", help="Require a coverage log and motion review of selects")

    args = p.parse_args()
    if args.cmd == "catalog":
        cmd_catalog(args)
    else:
        cmd_audit(args)


if __name__ == "__main__":
    cli(main)
