# Local tool recipes

## Setup

Install by placing this folder, with SKILL.md directly inside it, at ~/.codex/skills/video-editing. Start a fresh session and invoke `$video-editing` when needed. The guidance and private history work without a video editor. The history tool uses the Python standard library. For the media tools, use Python 3.10+ with NumPy, SciPy and OpenCV. Use FFmpeg and ffprobe on PATH with libx264, AAC, ebur128 and fps_mode support. An isolated virtual environment can use `python -m pip install -r requirements.txt`. If OpenCV is already available, avoid installing a second distribution over the first.

Run from the skill folder. These examples use paths relative to that folder. Substitute actual absolute paths to a **private working directory outside the skill**. Running `python tests/smoke.py` exercises a generated clip and temporary history. It needs no client material or network. Scripts have `--help`. Provide fresh filenames. Treat every report, contact sheet and cue list derived from private footage as private.

Frame numbers are zero-based with **exclusive ends**, in decoded display order after rotation. Frame 120 at 30 fps starts at 4 s. Use exact fractions like 24000/1001. Account for timeline start timecode separately. Analyze the original before baking any effects. The renderer is for short review copies with constant rate, progressive, square pixels, 8-bit YUV and confirmed Rec.709 tags. It outputs a fresh H.264 MP4 and re-encodes the first audio track as AAC when present. It checks rate, count and color metadata. It needs a filesystem supporting hard links. Keep the original tracks and high-bit-depth grades for mastering. Use the editor for interlace, HDR, log, offset tracks, VFR, compositing in scene light or full-quality conform. Do not relabel an unknown source just to make a check pass.

## Hear the beat and check sync

```sh
python scripts/rhythm.py cues mix.wav --fps 30 --start 20 --duration 10 --csv accents.csv
python scripts/rhythm.py cues mix.wav --fps 30 --start 20 --duration 10 --bpm 100 --anchor 24 --division 2 --cue "24.007=linen" --cue "24.306=cup" --cue "25.21=lift" --csv listened.csv
python scripts/rhythm.py sync mix.wav export.mp4 --start 0 --duration 60 --window 1.8 --search 1
```

Use the first pass to find possible accents. Label the actual heard events on the second. Example numbers are illustrative. All cue times and grid anchors are seconds from decoded file zero, including when using --start. Specify --rate for the **target** sample clock, default 48000. The CSV distinguishes manual labels, detected candidates and a user-anchored grid. A positive frame_error_ms means the chosen picture frame is later. Resolve manual collisions by ear. Check the final frame index fits. Treat labels as data when importing into spreadsheets.

Sync compares up to seven windows of shared audio at 12 kHz mono within ±search seconds. Default analysis spans 180 s. Repeat near the tail of longer material. Account for stream start offsets separately before comparing. Inconclusive, weak or repeated peaks require manual confirmation. Positive lag means the comparison is late. Negative correlation suggests polarity inversion. Drift is estimated in parts per million. Check every fit residual and test different windows. See [sound](sound.md) before changing timing. Never stretch a whole track to hide a single edit.

## Diagnose a join and stabilize

```sh
python scripts/motion.py cut.mp4 --cuts 90,135,300
python scripts/seams.py cut.mp4 --cuts 90,135,300 --out new-review-folder
python scripts/motion.py take.mp4 --first 40 --end 205 --strength .76 --sigma .105 --max-zoom 1.07 --render proof.mp4
python scripts/motion.py proof.mp4
```

Use the first incoming frame for each known cut. Automatic candidates may include whip pans, fades, dark frames, rapid graphics or track failures. A match cut can escape detection. The seam sheets put the outgoing four frames on the left and the incoming four on the right. Read the velocity vectors with the angle and luma step. A near-hold makes the angle unreliable. Play a longer loop around each suspect edit and listen for the sound bridge. Try trimming the tail, sliding an in point, matching screen direction or adding a reaction. Preserve an intentional change of pace.

Motion measures a similarity transform on a small proxy. It ranks short-scale translation and roll residuals by 95th percentile as percent of the short side. Model_after is a prediction. Rerun the scan on the encoded result for the observed change. Compare the **same frames** at equal size. A near-still frame is a clue, including during a legitimate hold or fade. It does not establish a duplicate.

For a single continuous shot, adjust the smoothing window in seconds and strength from 0 to 1. The script refuses a detected break, uncertain track or excessive crop. It uses a constant center zoom. A 1.035x zoom retains about 96.6% of each dimension. Do not increase the budget until subject position, verticals, horizon and corners pass inspection. A moving subject can dominate the fit. Switch to manually selected background features or another take for those shots. See [camera](camera.md).

## Land one prop per confirmed sound

Make an aligned short proof from a **moving clean take**. Prepare a full-frame, color-matched 8-bit RGB or straight-alpha RGBA PNG for each item at the reference camera pose. Photograph the contact and shadow with it. Use the same perspective, shutter, scale and lighting. Save the following structure in a local props.json beside the plates and listened.csv. The example assumes a 1920×1080 take at 30 fps, where take frame zero coincides with mix frame 690. Thus the example linen lands at take frame 30, cup at 39 and lift at 66.

```json
{
  "first": 0, "end": 90, "reference": 42,
  "cue_csv": "listened.csv", "cue_zero_frame": -690,
  "items": [
    {
      "plate": "linen.png", "in": "linen",
      "track": [[295,615],[1200,600],[1510,920],[240,962]],
      "mask": [[451,693],[935,684],[1073,822],[435,837]], "feather": 1.4
    },
    {
      "plate": "cup.png", "in": "cup", "out": "lift",
      "track": [[295,615],[1200,600],[1510,920],[240,962]],
      "mask": [[619,608],[773,609],[797,752],[610,759]], "feather": 0.8
    }
  ]
}
```

```sh
python scripts/stage.py clean.mp4 props.json staged.mp4
```

Use identical source and cue rates with no retime. cue_zero_frame is the signed take frame corresponding to mix zero. Use unique manual cue names or integer absolute take frames for in/out. Omit cue_csv and cue_zero_frame for frame-only work. An omitted out persists to end. Order from back to front. A new interval can restore a removed object. Match edges carefully where one object sits on another.

Track points enclose a textured area on the same plane. Mask points bound the object **and shadow**. Both polygons use display [x,y] pixels at reference. Feather is Gaussian sigma in pixels. A top-level optional `"holdout": "mattes/{frame}.png"` restores original foreground from a same-size grayscale sequence with six-digit absolute frame numbers. White restores, black retains the composite. A matte is required for each selected frame when enabled.

This is a local similarity tracker for small movements up to 12 seconds, with a confidence check on every frame. It composites in display space. It cannot generate a plausible shadow, warp a glass reflection, turn a flat asset into a 3D plant or solve strong perspective automatically. For changing parallax, curved surfaces, large moves or moving shadows, use separate depth passes, a camera solve or practical coverage. Check every first contact and the frames between notes with [effects](effects.md).

## Stop one object while time continues

```sh
python scripts/retime.py --fps 30 --source-fps 60 --source-in 12 --first 0 --brake 12 --hold 30 --restart 42 --free 60 --end 72 --rpm 75 --csv rotor.csv
```

Map the timeline landmarks to real audio accents. This example slows the isolated object over frames 12–30, holds to 42 and regains its original speed at 60. Supply --minimum .04 for a slight drift instead of a dead stop. The curve integrates eased speed to preserve continuous source position. The output is a CSV of keyframe values. It does not change the project automatically.

First remove camera motion from the **isolated pass**. Use source_frame as fractional source time for the object layer, or apply phase_degrees as unwrapped rotation to measured geometry using a known signed RPM. Phase is relative to the first pose. Use open_frame and close_frame to bound shutter sampling with enough source handles. Avoid adding blur twice. Reapply the original camera track at timeline time, restore the stationary hub and foreground, and shape the sound with the speed column. The held pose can lag the live original after restart. Stay on the isolated pass or match phase before rejoining.

## Compare detail and verify delivery

```sh
python scripts/resize.py take.mp4 larger.mp4 --first 40 --end 205 --long-edge 2560 --detail 0
python scripts/check_cut.py export.mp4 --fps 30 --frames 900 --size 1920x1080 --audio --peak -1
```

Use an even long edge up to 4×. The short edge rounds to an even size. The resize uses Lanczos enlargement or area reduction. Compare optional limited luma detail gain around .15 against zero. Check real hair, lettering and movement. The tool cannot recover detail that the lens never captured.

The checker decodes the main video and audio streams, counts presentation timestamps, checks supplied expectations, measures integrated loudness and true peak per audio track and reports color tags. Size means stored raster. Errors cause a nonzero exit. Review notices such as peak overshoot, start differences or incomplete color tags need human inspection even when the exit is zero. Use [review](review.md) for the listening, viewing and editor checks.

## Carry feedback forward

```sh
python scripts/ledger.py show
python scripts/ledger.py show --project "Example" --limit 8
python scripts/ledger.py add --project "Example" --version "v2" --kind feedback --note "Viewer lost the subject after the turn" --next "Cut on the hand at the door and compare at speed"
```

Use test for an observation, feedback for a direct reaction, candidate for a pending review, and approved with --confirmed **only after explicit acceptance of a full version**. Recent entries and last approval are returned separately. Keep client details minimal. The local file is ~/.codex/video-editing/history.jsonl unless VIDEO_EDITING_LOG points to another private .jsonl file outside the skill. These notes persist on this machine. They do not retrain a model or travel with Git. Correct a lesson by adding a dated superseding entry. Never assume permission to publish new footage or feedback.
