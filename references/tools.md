# Local tool recipes

For a revision of the same shoot use `python scripts/revision.py previous.json proposed.json --fps 30000/1001`. See [creative review](creative-review.md) for the supported plan fields, comparison method and limits.

## Setup & ground rules

- **Dependencies:** Python 3.10+ with `numpy`, `scipy`, `opencv-python-headless` (`python -m pip install -r requirements.txt`) and `ffmpeg` + `ffprobe` on `PATH` (`libx264`, `aac`, `ebur128`, `loudnorm`, `ass`, `fps_mode`). Optional: `Pillow` (custom TTF fonts for `captions.py behind`). Zero API keys required.
- **Paths & safety:** Run from this skill folder; pass absolute paths pointing to a **private working directory outside the skill**. Every writer refuses to overwrite existing files — always supply fresh versioned filenames.
- **Verify installation:** `python tests/smoke.py` tests every script end-to-end on synthetic video/audio with zero private media or network.
- **Frame conventions:** Zero-based frames with **exclusive ends** in decoded display order after rotation. Pass exact rational frame rates (`24000/1001`, `30000/1001`, `30`). Proof renderers enforce CFR, square pixels, progressive 8-bit Rec.709; use the host NLE for HDR, interlace, log or 10-bit mastering.

---

## 0. 1-by-1 clip cataloging & house-wise / emotional sequence audit (`sequence.py`)

```sh
# 1. Inspect EVERY clip 1-by-1 in natural order before choosing anything:
python scripts/sequence.py catalog /path/to/clips --recursive --mode house-tour --project "Example Tour" --out catalog-dir

# 2. Save plan.template.json as plan.json. Complete reviews, story, selected shots and unused_clips.
# 3. Audit spatial/chronological continuity, zero weirdness, and emotional breathing room:
python scripts/sequence.py audit plan.json --strict --require-review
```

Read all `contact_sheets` paths in `catalog.json`. The lighting and middle-window motion estimates guide review. Record the actual [coverage per take](story.md) in the generated plan. The audit checks source identity, covered intervals, unused takes, geographic progression, pace and continuity. It validates `reviews` whenever present. Use `--require-review` to reject a missing log too. Older plans without reviews otherwise retain their original audit behavior. `--recursive` includes subfolders, so give it only original source trees.

---

## 1. Forensic reference style cloning (`analyze_ref.py`)

```sh
python scripts/analyze_ref.py reference.mp4 --full --out ref-evidence --sample-fps 2 --cut-threshold 0.42
```

Read `blueprint.json` for pacing, motion, color, audio and `coverage`. Inspect all pages in `evidence.contact_sheets` and `evidence.cuts_strips`. Audio sources also produce `audio-profile.png`. The default preview is 120 seconds. Choose `--max-seconds N` for a bounded preview or `--full` to include the ending. See [reference analysis](style-clone.md).

---

## 2. Hear the beat & check audio clock sync (`rhythm.py`)

```sh
python scripts/rhythm.py cues mix.wav --fps 30 --start 20 --duration 10 --csv accents.csv
python scripts/rhythm.py cues mix.wav --fps 30 --start 20 --duration 10 --bpm 100 --anchor 24 --division 2 --cue "24.007=linen" --cue "24.306=cup" --cue "25.21=lift" --csv listened.csv
python scripts/rhythm.py sync mix.wav export.mp4 --start 0 --duration 60 --window 1.8 --search 1
```

First pass finds spectral-flux onset candidates; second labels confirmed heard events on exact rational frames. `sync` cross-correlates up to 7 windows at 12 kHz mono to measure offset (ms), polarity and clock drift (PPM). Positive lag = comparison is late. See [sound](sound.md).

---

## 3. Transcript + dual-pass silence/RMS rough cut (`cut_plan.py`)

```sh
# Audio-only silence + RMS lull tightening with jump-cut zoom alternation:
python scripts/cut_plan.py raw.mp4 --preset vlog --edl edl.json --assemble rough-v1.mp4

# Word-level Whisper JSON + remapped captions words:
python scripts/cut_plan.py raw.mp4 --preset reel --words transcript.json --zoom-alt 1.075 --edl edl.json --out-words words-remapped.json --assemble rough-v1.mp4
```

Presets: `reel` (`0.35→0.14s`), `tutorial` (`0.50→0.30s`), `vlog` (`1.00→0.60s`), `doc` (`1.40→0.85s`). Combines FFmpeg `silencedetect` AND RMS-envelope lull scanning, snaps to frame boundaries, adds 15 ms splice fades when assembling (zero clicks), and remaps word timestamps through the EDL. See [story](story.md).

---

## 4. Diagnose cuts, inspect seams & stabilize (`motion.py`, `seams.py`)

```sh
python scripts/motion.py cut.mp4 --cuts 90,135,300
python scripts/seams.py cut.mp4 --cuts 90,135,300 --out review-seams
python scripts/motion.py take.mp4 --first 40 --end 205 --profile glide --max-zoom 1.07 --render steady.mp4
python scripts/motion.py steady.mp4 --verify
```

`seams.py` generates 4+4 contact strips with measured outgoing/incoming velocity vectors, angle delta (deg) and luma jump. Use `--verify` to test the actual encoded glide against p95 and peak thresholds. Without a render or verify flag, the scan is diagnostic. `--render` needs one continuous shot, uses constant zoom, and checks the new encode again. Read the nested `verification` result. Only a passing proof moves on to visual review. See [camera setup and troubleshooting](camera.md).

---

## 5. Speed ramps, Cut-the-Curve transitions, portals & beat FX (`fx.py`)

```sh
# C1 smooth speed ramp with 180-deg 5-sample optical shutter motion blur (short selects; video-only proof):
python scripts/fx.py ramp take.mp4 ramped.mp4 --keyframes "0:1,15:1,25:5,45:0.35,60:1" --shutter 180 --samples 5

# Velocity-matched Cut-the-Curve transitions (hard-seam styles preserve 0ms audio sync via concat+edge-fade; whip-* is border-safe by default; pass --border-safe on zoom-through/inverse-zoom for HUD/framed footage; luma-wipe uses exact video-matched acrossfade; single-sided audio is preserved with silence padding):
python scripts/fx.py transition shotA.mp4 shotB.mp4 joined.mp4 --style zoom-through --duration 0.55 --border-safe
python scripts/fx.py transition shotA.mp4 shotB.mp4 whip.mp4 --style whip-left --duration 0.45

# Frame-in-frame tracked zoom-through portal (strict homography tracking refuses featureless/lost tracks and short Clip B without full-screen reveal; pass --static for locked shots; preserves synced audio):
python scripts/fx.py portal room.mp4 drone.mp4 portal.mp4 --quad "520,210;980,220;975,640;515,630" --zoom-start 24 --zoom-frames 18 --reflection 0.08

# Cue-driven beat-reactive FX (slam | pulse | flash | rgb; slams capped by --max-slams):
python scripts/fx.py beat montage.mp4 punchy.mp4 --cues listened.csv --mode slam --strength 0.9 --max-slams 3
```

`ramp` and `portal` buffer decoded frames in memory—run them on short selects, inspect fast moving edges (hands, blades, text) at 100% for shutter-blend doubling, and handle variable-speed ramp sound on the timeline or via `sound_fx.py`. See [motion](motion.md) and [effects](effects.md) for Vector Law Z scale-sign discipline and restraint caps.

---

## 6. Planar tracking, props & 4-corner perspective screen inserts (`stage.py`)

Supports both `"mode": "similarity"` (default for masked plates) and `"mode": "homography"` (8-DOF full perspective, default for quads), static RGBA `"plate"` OR moving `"video"` inserts, 4-corner `"quad"` corner-pinning, `"blend"` (`normal`/`screen`/`multiply`/`add`), `"opacity"`, `"fade_in"`/`"fade_out"`, and `"holdout"` foreground mattes:

```json
{
  "first": 0, "end": 90, "reference": 42, "mode": "homography",
  "cue_csv": "listened.csv", "cue_zero_frame": -690,
  "holdout": "mattes/{frame}.png",
  "items": [
    {
      "plate": "linen.png", "in": "linen",
      "track": [[295,615],[1200,600],[1510,920],[240,962]],
      "mask": [[451,693],[935,684],[1073,822],[435,837]], "feather": 1.4
    },
    {
      "video": "screen_feed.mp4", "in": 10, "out": 85, "blend": "screen", "opacity": 0.92,
      "track": [[100,100],[700,100],[700,500],[100,500]],
      "quad": [[220,160],[580,175],[572,410],[215,402]], "feather": 1.0
    }
  ]
}
```

```sh
python scripts/stage.py clean.mp4 props.json staged.mp4
```

Use up to 12 seconds per continuous tracked shot. Place a `pin` inside a masked prop at its contact point in reference pixels. The tracker requires support around specified pins and the corners of each quad. An item can override the shot's mode. A successful fit alone leaves attachment accuracy unchecked.

### Verify each visible hold with `anchors.py`

```sh
python scripts/anchors.py final.mp4 final.anchors.json
python scripts/check_cut.py final.mp4 --strict --cuts 90,158 --holds 3 --anchors final.anchors.json
```

Use the [manifest example and workflow](effects.md). The clean and final exports need matching timing, display geometry, crop and color. A measured slip over 2 output pixels or incomplete tracking exits nonzero. Inspect `REVIEW` results above the 1 px target. The strict command treats these as blocking too.

---

## 7. Stop one object while time continues (`retime.py` + `sound_fx.py rotor`)

```sh
python scripts/retime.py --fps 30 --source-fps 60 --source-in 12 --first 0 --brake 12 --hold 30 --restart 42 --free 60 --end 72 --rpm 75 --csv rotor.csv
python scripts/sound_fx.py rotor rotor-sfx.wav --curve rotor.csv --fps 30 --source fan-loop.wav
```

`retime.py` outputs smoothstep speed, continuous `source_frame`, shutter bounds (`open_frame`/`close_frame`) and unwrapped `phase_degrees`. `sound_fx.py rotor` locks real or synthesized audio pitch and air-rush directly to the `speed` column.

---

## 8. Procedural SFX, auto-ducking mix & two-pass loudnorm (`sound_fx.py`)

```sh
# Synthesize 48kHz stereo WAV SFX (whoosh|riser|impact|subdrop|pop|click|tick|shutter|glitch|shimmer|drone):
python scripts/sound_fx.py synth subdrop.wav --kind subdrop --duration 1.1 --freq 90
python scripts/sound_fx.py synth whoosh.wav --kind whoosh --duration 0.42 --pan -0.2

# Mix dialogue + auto-ducked music + cue-locked SFX + two-pass -14 LUFS / -1 dBTP master:
python scripts/sound_fx.py mix mix-spec.json master.wav
```

Example `mix-spec.json`:
```json
{
  "fps": 30,
  "cue_csv": "listened.csv",
  "dialogue": "vo.wav",
  "music": "bed.wav",
  "music_gain": 0.16,
  "auto_duck": true,
  "duck_db": -11.0,
  "sfx_master_gain": 1.0,
  "target_lufs": -14.0,
  "target_peak": -1.0,
  "sfx": [
    { "at": 0.0, "kind": "subdrop", "duration": 1.0, "gain": 0.5 },
    { "at": "cup", "pre_frames": 2, "kind": "pop", "duration": 0.14, "gain": 0.35 }
  ]
}
```

---

## 9. Cinematic color grade, 3D `.cube` LUTs & optical halation (`grade.py`)

```sh
# Look + 3D LUT + optical film halation + bloom + grain + 50/50 split-screen A/B proof:
python scripts/grade.py shot.mp4 proof-ab.mp4 --look kodak-warm --lut film.cube --lut-strength 0.75 --halation 0.35 --bloom 0.2 --grain 0.22 --vignette 0.2 --split
```

Built-in looks: `clean`, `kodak-warm`, `teal-orange`, `noir-contrast`, `bleach-bypass`, `day-for-night`. Always audition `--split` before committing final grade.

---

## 10. Smart subject-tracked reframing & detail-honest resize (`reframe.py`, `resize.py`)

```sh
python scripts/reframe.py wide.mp4 reel-compare.mp4 --aspect 9:16 --mode compare --smooth 0.55
python scripts/reframe.py wide.mp4 reel.mp4 --aspect 9:16 --mode crop --height 1920 --smooth 0.55
python scripts/resize.py take.mp4 larger.mp4 --first 40 --end 205 --long-edge 2560 --detail 0.15
```

`reframe.py` tracks faces (with motion/saliency fallback) on a damped virtual camera (`crop`, `blur-pad`, or side-by-side `compare`). `resize.py` provides Lanczos/Area scaling with local halo-clamped luma detail comparison.

---

## 11. Kinetic captions & Text-Behind-Subject (`captions.py`)

```sh
# Generate safe-zone-audited ASS karaoke/pop/editorial/cinema captions + optional burn-in:
python scripts/captions.py ass words-remapped.json --video reel.mp4 --style karaoke --max-words 4 --ass subs.ass --burn reel-captioned.mp4

# Composite bold kinetic headline BEHIND a moving foreground subject:
python scripts/captions.py behind speaker.mp4 behind.mp4 --text "BUILD" --holdout "mattes/{frame}.png" --y 0.34 --scale 0.24 --color "#FFFFFF"
# Or with built-in green/blue/luma key fallback:
python scripts/captions.py behind speaker.mp4 behind.mp4 --text "FOCUS" --matte green --y 0.34
```

Reports 9:16 UI safe-zone warnings (`ass`) and `mean_letter_visibility` (`behind`, warning if < 65% unobstructed).

---

## 12. Universal NLE timeline export (`export_nle.py`)

```sh
python scripts/export_nle.py edl.json --cues listened.csv --music bed.wav --name "Edit v1" --fcpxml edit-v1.fcpxml --otio edit-v1.otio
# When cue CSV frame rate differs from the timeline rate, pass --resample-cues to convert from exact cue seconds:
python scripts/export_nle.py edl.json --cues cues-24fps.csv --resample-cues --fcpxml edit-v1.fcpxml --otio edit-v1.otio
```

Generates FCPXML 1.10 and OpenTimelineIO (`Clip.2` / `media_references`, verified with official `opentimelineio 0.18.1`) with exact rational frame rates, trim ranges, punch-in transforms, markers and audio tracks. Refuses mismatched cue frame rates by default unless `--resample-cues` is supplied. Confirm actual import inside the target NLE before sign-off.

---

## 13. 4-Layer delivery QA & inspection packets (`check_cut.py`)

```sh
python scripts/check_cut.py export.mp4 --fps 30 --frames 900 --size 1920x1080 --audio --peak -1 --lufs -14 --deep --sequence plan.json
python scripts/check_cut.py export.mp4 --strict --cuts 120,245 --holds 0 --sequence plan.json
python scripts/check_cut.py export.mp4 --inspect 12.0:14.5 --out qa-packet-12s
```

For a smooth export, `--strict` requires the timeline hold count and runs deep, stability and attachment checks. Supply the actual cut frames. `--holds 0` declares no settled titles or props. For a positive count provide `--anchors FILE` or `<export-stem>.anchors.json`. Supply `--sequence FILE` (or `<export-stem>.sequence.json` sidecar with `--deep`) to include 1-by-1 spatial/emotional continuity checks directly in the delivery report. The strict check stops on warnings, count mismatch, incomplete coverage or failures. `--stability` or `--cuts` can run the camera check independently. Unrequested checks show `NOT_CHECKED`. With `--deep`, matching attachment and sequence sidecars are picked up automatically if present.

`--deep` scans decode integrity, CFR grid, Rec.709 tags, LUFS/dBTP, `blackdetect`, `freezedetect`, 1-frame flash spikes, RMS dead-air lulls and butt-splice clicks, returning `verdict`: `PASS` / `PASS_WITH_WARNINGS` / `FAIL`. `--inspect` builds a Layer-4 contact sheet + waveform PNG + window audio stats.

---

## 14. Private editing memory (`ledger.py`)

```sh
python scripts/ledger.py show
python scripts/ledger.py show --project "Example" --limit 8
python scripts/ledger.py add --project "Example" --version "v2" --kind feedback --note "Viewer lost subject after turn" --next "Cut on hand at door and compare at speed"
```

Kinds: `test`, `feedback`, `candidate`, and `approved` (requires `--confirmed` after explicit full-cut user acceptance). Stored outside the skill at `~/.codex/video-editing/history.jsonl` (override via `VIDEO_EDITING_LOG`).

### Retime review

Record the source range as in_s and out_s for each clip. For speed changes include timeline_fps such as "30000/1001" on the plan plus integer start and exclusive stop on every shot. The sequence check will use the record durations for pacing and retain the native ranges for source coverage. For an overlapping dissolve, account for its overlap separately when measuring the finished runtime.
