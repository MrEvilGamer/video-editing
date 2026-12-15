"""Export EDL JSON + cue markers to universal FCPXML 1.10 (Resolve/FCP/Premiere) and OpenTimelineIO (.otio)."""

import argparse
import csv
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from media import cli, json


def rational_str(frames, fps):
    """Exact FCPXML rational time string '<num>/<den>s'."""
    val = Fraction(frames) / Fraction(fps)
    if val == 0:
        return "0s"
    return f"{val.numerator}/{val.denominator}s"


def load_markers(cues_path, fps):
    if not cues_path:
        return []
    out = []
    with Path(cues_path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("kind") == "manual":
                frame = int(row["frame"])
                out.append({"label": row["label"], "frame": frame, "seconds": float(row["seconds"])})
    return out


def write_fcpxml(edl_doc, markers, dest, project_name, music_path=None):
    fps = Fraction(edl_doc["fps"])
    w, h = edl_doc["size"]
    segs = edl_doc["segments"]
    if not segs:
        raise ValueError("EDL contains no segments")

    fcpxml = ET.Element("fcpxml", version="1.10")
    resources = ET.SubElement(fcpxml, "resources")
    frame_dur = Fraction(1) / fps
    ET.SubElement(
        resources,
        "format",
        id="r1",
        name=f"FFVideoFormat{h}p{round(float(fps))}",
        frameDuration=f"{frame_dur.numerator}/{frame_dur.denominator}s",
        width=str(w),
        height=str(h),
        colorSpace="1-1-1 (Rec. 709)",
    )

    # Deduplicate source media assets
    asset_ids = {}
    next_id = 2
    for seg in segs:
        src = str(Path(seg["source"]).resolve())
        if src not in asset_ids:
            rid = f"r{next_id}"
            next_id += 1
            asset_ids[src] = rid
            src_dur_f = max(seg["out_frame"], int(round(edl_doc.get("source_duration_s", seg["out"]) * float(fps))))
            asset = ET.SubElement(
                resources,
                "asset",
                id=rid,
                name=Path(src).name,
                start="0s",
                duration=rational_str(src_dur_f, fps),
                hasVideo="1",
                hasAudio="1",
                format="r1",
            )
            ET.SubElement(asset, "media-rep", kind="original-media", src=Path(src).as_uri())

    music_rid = None
    if music_path:
        mp = Path(music_path).resolve(strict=True)
        music_rid = f"r{next_id}"
        next_id += 1
        total_f = sum(s["out_frame"] - s["in_frame"] for s in segs)
        ma = ET.SubElement(
            resources,
            "asset",
            id=music_rid,
            name=mp.name,
            start="0s",
            duration=rational_str(total_f, fps),
            hasVideo="0",
            hasAudio="1",
        )
        ET.SubElement(ma, "media-rep", kind="original-media", src=mp.as_uri())

    lib = ET.SubElement(fcpxml, "library")
    ev = ET.SubElement(lib, "event", name=project_name)
    proj = ET.SubElement(ev, "project", name=project_name)
    total_frames = sum(s["out_frame"] - s["in_frame"] for s in segs)
    seq = ET.SubElement(
        proj,
        "sequence",
        format="r1",
        duration=rational_str(total_frames, fps),
        tcStart="0s",
        tcFormat="NDF",
    )
    spine = ET.SubElement(seq, "spine")

    cursor_f = 0
    for seg in segs:
        dur_f = seg["out_frame"] - seg["in_frame"]
        rid = asset_ids[str(Path(seg["source"]).resolve())]
        clip = ET.SubElement(
            spine,
            "asset-clip",
            name=seg.get("id", "clip"),
            ref=rid,
            offset=rational_str(cursor_f, fps),
            start=rational_str(seg["in_frame"], fps),
            duration=rational_str(dur_f, fps),
            tcFormat="NDF",
        )
        if float(seg.get("zoom", 1.0)) > 1.001:
            z = float(seg["zoom"])
            ET.SubElement(clip, "adjust-transform", scale=f"{z:.4f} {z:.4f}")
        # Attach timeline markers that fall inside this clip
        for mk in markers:
            if cursor_f <= mk["frame"] < cursor_f + dur_f:
                rel_f = seg["in_frame"] + (mk["frame"] - cursor_f)
                ET.SubElement(
                    clip,
                    "marker",
                    start=rational_str(rel_f, fps),
                    duration=rational_str(1, fps),
                    value=mk["label"],
                )
        if music_rid and cursor_f == 0:
            ET.SubElement(
                clip,
                "asset-clip",
                name="Music Bed",
                ref=music_rid,
                lane="-1",
                offset=rational_str(seg["in_frame"], fps),
                start="0s",
                duration=rational_str(total_frames, fps),
                role="music",
            )
        cursor_f += dur_f

    ET.indent(fcpxml, space="  ")
    tree = ET.ElementTree(fcpxml)
    with Path(dest).open("xb") as f:
        f.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n')
        tree.write(f, encoding="utf-8", xml_declaration=False)
    return str(Path(dest).resolve())


def write_otio(edl_doc, markers, dest, project_name, music_path=None):
    """Write standard OpenTimelineIO (.otio) JSON using Python stdlib only."""
    fps = float(Fraction(edl_doc["fps"]))
    segs = edl_doc["segments"]

    def rtime(frames):
        return {"OTIO_SCHEMA": "RationalTime.1", "rate": fps, "value": float(frames)}

    def trange(start_f, dur_f):
        return {
            "OTIO_SCHEMA": "TimeRange.1",
            "start_time": rtime(start_f),
            "duration": rtime(dur_f),
        }

    v_children = []
    cursor_f = 0
    for seg in segs:
        dur_f = seg["out_frame"] - seg["in_frame"]
        clip_markers = []
        for mk in markers:
            if cursor_f <= mk["frame"] < cursor_f + dur_f:
                clip_markers.append(
                    {
                        "OTIO_SCHEMA": "Marker.2",
                        "name": mk["label"],
                        "color": "CYAN",
                        "marked_range": trange(seg["in_frame"] + (mk["frame"] - cursor_f), 1),
                        "metadata": {},
                    }
                )
        effects = []
        if float(seg.get("zoom", 1.0)) > 1.001:
            effects.append(
                {
                    "OTIO_SCHEMA": "Effect.1",
                    "name": "PunchInZoom",
                    "effect_name": "Transform",
                    "metadata": {"scale": float(seg["zoom"])},
                }
            )
        src = str(Path(seg["source"]).resolve())
        v_children.append(
            {
                "OTIO_SCHEMA": "Clip.2",
                "name": seg.get("id", "clip"),
                "source_range": trange(seg["in_frame"], dur_f),
                "media_reference": {
                    "OTIO_SCHEMA": "ExternalReference.1",
                    "target_url": Path(src).as_uri(),
                },
                "markers": clip_markers,
                "effects": effects,
                "metadata": {},
            }
        )
        cursor_f += dur_f

    tracks = [
        {"OTIO_SCHEMA": "Track.1", "name": "V1", "kind": "Video", "children": v_children, "metadata": {}},
        {"OTIO_SCHEMA": "Track.1", "name": "A1-Dialogue", "kind": "Audio", "children": v_children, "metadata": {}},
    ]
    if music_path:
        mp = Path(music_path).resolve(strict=True)
        tracks.append(
            {
                "OTIO_SCHEMA": "Track.1",
                "name": "A2-Music",
                "kind": "Audio",
                "children": [
                    {
                        "OTIO_SCHEMA": "Clip.2",
                        "name": mp.name,
                        "source_range": trange(0, cursor_f),
                        "media_reference": {
                            "OTIO_SCHEMA": "ExternalReference.1",
                            "target_url": mp.as_uri(),
                        },
                        "markers": [],
                        "effects": [],
                        "metadata": {},
                    }
                ],
                "metadata": {},
            }
        )

    timeline = {
        "OTIO_SCHEMA": "Timeline.1",
        "name": project_name,
        "global_start_time": rtime(0),
        "tracks": {
            "OTIO_SCHEMA": "Stack.1",
            "name": "tracks",
            "children": tracks,
            "metadata": {},
        },
        "metadata": {"size": edl_doc["size"], "fps": edl_doc["fps"]},
    }
    out = Path(dest).resolve()
    if out.exists():
        raise ValueError("Choose a NEW .otio output path")
    out.write_text(json.dumps(timeline, indent=2), encoding="utf8")
    return str(out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("edl", type=Path, help="EDL JSON from cut_plan.py or manual edit")
    p.add_argument("--fcpxml", type=Path, help="New .fcpxml (v1.10) output path")
    p.add_argument("--otio", type=Path, help="New .otio (OpenTimelineIO JSON) output path")
    p.add_argument("--cues", type=Path, help="Optional rhythm.py cues CSV for timeline markers")
    p.add_argument("--music", type=Path, help="Optional music bed audio track")
    p.add_argument("--name", default="Edited Timeline")
    a = p.parse_args()
    if not a.fcpxml and not a.otio:
        raise ValueError("Specify --fcpxml and/or --otio output path")
    edl_doc = json.loads(a.edl.read_text(encoding="utf-8-sig"))
    markers = load_markers(a.cues, edl_doc["fps"])
    res = {"project": a.name, "segments": len(edl_doc["segments"]), "markers": len(markers)}
    if a.fcpxml:
        res["fcpxml"] = write_fcpxml(edl_doc, markers, a.fcpxml, a.name, a.music)
    if a.otio:
        res["otio"] = write_otio(edl_doc, markers, a.otio, a.name, a.music)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    cli(main)
