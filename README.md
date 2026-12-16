# video-editing — Cinema-Grade Agent Video Editor Skill

A local-first, zero-API-required **real video editor skill** for AI coding agents (**Claude Code, Codex, Antigravity, Cursor, Windsurf, OpenClaw**).

Built around **real footage, editorial craft, deterministic CV/DSP engineering, and verifiable delivery** — combining story-led cinema discipline with high-impact modern editing firepower:

- **1-by-1 Emotional Storytelling & Continuity (`sequence.py`)**: Inspect and catalog every clip in natural order (`catalog-sheet.jpg` + measured lighting/camera motion), enforce house-wise (room-by-room) or clip-wise sequential progression with zero random clip picks or teleportation, guard genuine emotional breathing room and natural pacing, and eliminate jarring lighting/motion/FX weirdness before assembly.
- **Editorial & Story Craft**: Paper cuts, withheld payoffs, match cuts, eyeline/axis continuity, talking-head/vlog/tutorial transcript pacing, alternating jump-cut punch-ins (`100% / 107.5%`), and hook variations.
- **Forensic Reference Style Cloning** (`analyze_ref.py`): Deconstructs any reference reel/commercial into a countable Style Blueprint (cuts/sec by section, shot-length stats, dominant hex color palette, BPM/energy profile, 5×4 contact sheets, cut-landing strip, spectrogram/waveform).
- **Motion Doctrine & Velocity-Matched VFX** (`fx.py`):
  - **C¹ Speed Ramps** with multi-sample optical shutter motion blur (`ramp`)
  - **Cut-the-Curve Transitions** (`zoom-through`, `inverse-zoom`, `whip-left/right/up/down`, `rack-focus`, `flash-cut`, `luma-wipe`, `rgb-glitch`) obeying the Vector Law & Z scale-sign rule
  - **Frame-in-Frame Zoom-Through Portals** (`portal`): track 4 corners on a moving TV/mirror/window/poster, play live incoming footage inside it, then dive straight through into the next scene
  - **Beat-Reactive Optical FX** (`beat`): damped-spring camera slam, radial zoom pulse, exposure flash, RGB burst synced to `rhythm.py` cues (with aesthetic slam caps)
- **Planar Tracking & Practical VFX** (`stage.py`, `anchors.py`, `retime.py`, `captions.py`):
  - **4-DOF similarity & 8-DOF homography** planar tracking, 4-corner perspective screen/wall replacement, moving video plates, blend modes (`normal`/`screen`/`multiply`/`add`), and foreground holdout mattes
  - **Attachment checks** for title corners, fixed captions and prop bases against matched clean footage, with per-hold coverage and worst-frame errors
  - **Single-object time-stop** (`retime.py`): smoothstep brake → hold → restart curves with shutter bounds and unwrapped angular phase
  - **Kinetic Captions & Text-Behind-Subject** (`captions.py`): word-synced karaoke/pop/editorial `.ass` captions with 9:16 safe-zone audits + giant kinetic typography composited behind a moving foreground subject
- **Cinematic Color & Smart Reframing** (`grade.py`, `reframe.py`, `motion.py`, `resize.py`):
  - **3D `.cube` LUT** trilinear engine, calibrated looks, **true optical film halation**, Pro-Mist bloom, deterministic luma-weighted grain, vignette, and **50/50 split-screen A/B proofs**
  - **Glide stabilization** with a single border-safe zoom, robust camera tracking and a second pass measuring the encoded result (`motion.py`)
  - **Subject-tracked auto-reframe** (`16:9 ↔ 9:16 ↔ 4:5 ↔ 1:1`) with damped virtual camera pan, `blur-pad`, and side-by-side `compare` mode
- **Audio, Beat Sync & Procedural Sound Design** (`rhythm.py`, `sound_fx.py`):
  - **Sub-millisecond audio sync & clock drift PPM** estimator + rational-frame cue grids
  - **Offline procedural 48 kHz stereo SFX synthesizer** (`whoosh`, `riser`, `subdrop` with `<120 Hz` sub verification, `impact`, `pop`, `click`, `tick`, `shutter`, `glitch`, `shimmer`, `drone`)
  - **Speed-curve-mapped rotor/engine sound** synced frame-for-frame to `retime.py`
  - **Voice-first sidechain auto-ducking mixer + true two-pass EBU R128 `loudnorm`** mastering
- **4-Layer QA & Universal NLE Interchange** (`check_cut.py`, `seams.py`, `export_nle.py`, `ledger.py`):
  - Technical decode, CFR grid, Rec.709 tags, LUFS/dBTP, `blackdetect`, `freezedetect`, 1-frame flash spikes, **RMS-envelope dead-air lulls**, **butt-splice clicks**, and Layer-4 inspection packets
  - **FCPXML 1.10** (DaVinci Resolve, Final Cut Pro, Premiere Pro) + **OpenTimelineIO (`.otio`)** + battle-tested Resolve 20/21 scripting playbook
  - Private cross-session editing memory (`ledger.py`) kept strictly outside the skill repo

## Setup

### Requirements
- Python 3.10+
- `ffmpeg` and `ffprobe` on `PATH` (with `libx264`, `aac`, `ebur128`, `loudnorm`, `ass`, `fps_mode`)
- Python packages:
  ```bash
  python -m pip install -r requirements.txt
  ```
  *(Only `numpy`, `scipy`, `opencv-python-headless` are required. Optional: `Pillow` for custom TTF fonts in `captions.py behind`, `whisper.cpp` / `faster-whisper` for local speech transcription, `rembg` / SAM2 for neural subject mattes, Remotion / HyperFrames / Blender / DaVinci Resolve for hybrid workflows.)*

### Install as an Agent Skill
Place this folder (with `SKILL.md` at its root) into your agent's skills directory:
- **Codex:** `~/.codex/skills/video-editing` (invoke with `$video-editing`)
- **Claude Code:** `~/.claude/skills/video-editing`
- **Antigravity:** `~/.gemini/antigravity/skills/video-editing`
- **Cursor / Windsurf / OpenClaw:** symlink into `.agents/skills/video-editing`

### Verify Installation (Offline End-to-End Test Suite)
```bash
python tests/smoke.py
```
Generates synthetic video, moving textures, audio delays, LUTs, mattes and transcripts in a temporary folder and verifies every single script end-to-end with zero network calls or private media.

### Verify a smooth edit

Run these examples from the skill directory with your own source paths and frame numbers. Output names must be fresh.

```bash
python scripts/motion.py take.mp4 --first 40 --end 205 --profile glide --render steady.mp4
python scripts/check_cut.py steady.mp4 --strict --holds 0
python scripts/check_cut.py final.mp4 --strict --cuts 90,158 --holds 3 --anchors final.anchors.json
```

Use [camera guidance](references/camera.md) to compare before and after. Build the [attachment manifest](references/effects.md) from the final timeline and a matched clean pass. The strict check stops on warnings, missing evidence or failed measurements. Finish with a full-speed watch and a close inspection of flagged frames. The checks cannot judge creative intent or recognize an undeclared insert.

## Repository Layout

```text
video-editing/
├── SKILL.md                  # Master router & editorial contract
├── README.md                 # Overview & quickstart
├── requirements.txt          # Minimal core dependencies (numpy, scipy, opencv)
├── agents/openai.yaml        # Agent metadata
├── references/
│   ├── story.md              # Paper cut, continuity, transcript pacing, hooks
│   ├── motion.md             # Vector Law, Cut-the-Curve, speed ramps, motion graphics, captions
│   ├── effects.md            # Homography, portals, time-stops, behind-subject, selective AI
│   ├── camera.md             # Stabilization, LUTs, halation, grain, reframing, upscaling
│   ├── sound.md              # Sync/drift, beat maps, procedural SFX, ducking, two-pass loudnorm
│   ├── style-clone.md        # Forensic reference deconstruction & Style Blueprint
│   ├── review.md             # 4-layer QA ladder, auto-fix whitelist, Resolve 20/21 & NLE handoff
│   └── tools.md              # Complete CLI cookbook for all 19 scripts
├── scripts/
│   ├── media.py              # Shared Rec.709 video/audio I/O & atomic rendering
│   ├── sequence.py           # 1-by-1 clip cataloger & house-wise/emotional continuity auditor
│   ├── motion.py             # Per-shot glide stabilization and encoded motion checks
│   ├── seams.py              # 4+4 seam contact sheets with velocity vectors & luma delta
│   ├── rhythm.py             # Beat/onset detection, rational cue grids & PPM clock sync
│   ├── retime.py             # C1 smoothstep single-object brake/hold/restart curve + phase
│   ├── anchors.py            # Verify titles and prop contacts on encoded frames
│   ├── stage.py              # Similarity/Homography planar prop & 4-corner video screen compositing
│   ├── fx.py                 # Speed ramps w/ shutter blur, Cut-the-Curve transitions, portals, beat FX
│   ├── grade.py              # 3D .cube LUTs, calibrated looks, optical halation, bloom, grain, A/B split
│   ├── sound_fx.py           # Procedural SFX synth, rotor pitch-mapper, auto-duck mixer + 2-pass loudnorm
│   ├── analyze_ref.py        # Forensic reference deconstructor (blueprint + contact/cut/audio sheets)
│   ├── reframe.py            # Subject-tracked smart aspect reframing (crop / blur-pad / compare)
│   ├── cut_plan.py           # Dual silence+RMS + transcript rough-cut planner & EDL assembler
│   ├── captions.py           # Kinetic word-synced ASS captions + Text-Behind-Subject compositor
│   ├── export_nle.py         # FCPXML 1.10 (Resolve/FCP/Premiere) & OpenTimelineIO (.otio) exporter
│   ├── resize.py             # Controlled Lanczos/Area resize with halo-free detail comparison
│   ├── check_cut.py          # 4-layer delivery QA (CFR, LUFS, black/freeze/flash/lull/clicks + inspect)
│   └── ledger.py             # Private cross-session editing memory outside the repo
└── tests/
    ├── test_anchors.py       # Plane, screen, contact and edge regressions
    ├── test_sequence.py      # 1-by-1 cataloging, house-wise/clip-wise order & anti-weirdness regressions
    ├── test_stability.py     # Motion, crop, loss and strict QA regressions
    └── smoke.py              # Full offline end-to-end verification suite
```
