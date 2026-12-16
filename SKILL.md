---
name: video-editing
description: Catalog footage 1-by-1 in order, plan emotionally coherent house-wise or clip-wise stories with zero random clip picks or jarring weirdness, stabilize shaky footage, fix drifting text and props, cut, style-clone, color grade, sound-design, composite VFX, generate hybrid motion graphics, QA and finish story-led video from real footage, dialogue and music. Use for film, commercials, reels, TikToks/Shorts, property tours, vlogs, interviews, podcasts, documentaries, tutorials and performance edits — including 1-by-1 sequence continuity audits, velocity-matched border-safe Cut-the-Curve transitions, speed ramps with optical shutter blur, 8-DOF homography & zoom-through portal VFX, text-behind-subject, forensic reference style cloning, procedural sound design & auto-ducking mix, 3D LUTs + optical film halation, smart auto-reframe, 4-layer QA and DaVinci Resolve / FCPXML / OTIO handoff. Skip unrelated software advice and trivial single-command file format conversions.
---

# Video Editing

Follow the current brief. If asked for an edit, make and verify the edit. If asked for critique, a style breakdown, planning or a skill update, stay at that scope. Preserve originals and approved versions; write every revision to a fresh versioned file. For an explicitly named editor (DaVinci Resolve, Premiere, Final Cut, CapCut, Remotion, HyperFrames), work in it when available and verify the actual project and encoded export.

## When the user rejects a cut

Apply the [creative review](references/creative-review.md) before another assembly and before delivery. Start from the original performances and contact sheets. Develop contrasting openings and select by what the viewer understands, feels and remembers. Compare the new plan to the rejected one with `scripts/revision.py`. Reusing the best take is legitimate. Keeping the same sequence, cue points and duration while changing typography requires a clear editorial reason. Preserve requested dialogue and factual claims. Do not call an edit better on the strength of a technical pass.

## Pick the lane first

Every request enters through one primary lane (combine lanes cleanly when a project spans multiple):

| Lane | When to use | Primary playbooks & tools |
| --- | --- | --- |
| **Story / Film / Ad / Tour / Doc** | Real footage, house-wise or clip-wise progression, emotional narrative arc | [story](references/story.md), [camera](references/camera.md), [sound](references/sound.md), `sequence.py`, `motion.py`, `seams.py`, `grade.py` |
| **Reference-led edit** | One or several examples, including presenter-led tours | [Reference analysis](references/style-clone.md), `analyze_ref.py --full`, [vertical property reels](references/property-reels.md) |
| **Talking-Head / Vlog / Reel / Podcast** | Transcript cuts, dead-air removal, punch-ins, safe captions | [story](references/story.md), [motion](references/motion.md), `cut_plan.py`, `reframe.py`, `captions.py` |
| **Beat-Synced / VFX / Speed-Ramp / Portal** | Practical illusions, speed ramps, portals, text-behind-subject, beat hits | [effects](references/effects.md), [motion](references/motion.md), `rhythm.py`, `stage.py`, `fx.py`, `retime.py`, `captions.py` |
| **Hybrid Motion Graphics & 3D** | Kinetic titles, UI inserts, animated data, 3D/shaders over footage | [motion](references/motion.md) (Remotion / HyperFrames / Three.js / Manim / Blender alpha overlays) |
| **NLE Native Handoff** | Editable timeline in Resolve, Premiere, FCP or CapCut | [review](references/review.md), `export_nle.py` (FCPXML 1.10 + OTIO + Resolve 20/21 scripting) |
| **4-Layer QA & Critique** | Audit any rendered video for visual, audio, seam and pacing flaws | [review](references/review.md), `check_cut.py --deep --inspect`, `seams.py`, `rhythm.py sync` |

## 1. Understand the whole first — never pick clips randomly

1. From this skill directory run `python scripts/ledger.py show` for private [project history](references/review.md) when available. Compare against the closest **user-approved** cut. Keep project facts, personal taste and experiments separate — never turn a past client's genre, song, look or runtime into a universal default.
2. **Review the whole shoot before choosing takes.** Catalog the source folders with `python scripts/sequence.py catalog <source-folder> --recursive --out catalog-dir`. Reconcile the inventory with the supplied files and inspect every page in `contact_sheets`. Follow the [take comparison and coverage log](references/story.md) for every clip. Play competing takes and the selected ranges with handles in motion. Check speech, music, source cadence, orientation and color. Distinguish sampled frames, ranges actually played and full playback in any report. Keep media local unless sharing is requested.
3. For each reference, use `python scripts/analyze_ref.py <reference> --full --out <fresh-folder>`. Inspect through the final frame and listen through the tail. Build a [reference comparison](references/style-clone.md) linking particular moments to the new material. A review-only brief ends with findings. A skills-only request changes the skills without rendering media or opening a project.
4. **Understand the overall emotion and real-world geography.** Write two honest lines in your sequence plan: **the genuine overall emotion** the audience should feel (not just a list of visuals) and **the story promise** (what changes, why it matters, and what final image proves it). Map the natural **1-by-1 path** — for property/space tours walk **house-wise** room by room (arrival → entry → public heart → connecting passage → private rooms → outdoor/payoff) finishing each room before moving on; for stories/docs/events move **clip-wise** in logical chronological/causal order. Account for every cataloged clip (placed intentionally or listed in `unused_clips` with a reason).
   - **Default for property tours: establish the room before cutting to details.** Open each new space on a readable wide or a continuous entry move. Hold until the viewer can orient themselves (roughly 3–4 seconds in a short reel when the footage supports it, not a fixed quota). Cut to a detail only if it reveals a selling point the wide does not show. Keep real room order and let strong reveals breathe. Use faster beat cuts for brief transitions or supporting B-roll, not as the pacing for the whole walkthrough. **A deliberate beat-drop reveal is encouraged when it lands a real payoff:** build anticipation, align the key change with the first strong hit, then hold long enough to read the result. For an outfit or object transformation, use a clean matched pose/framing for the payoff, then vary the next beat with a new action, angle, or location instead of looping the same swap. A hero reveal can use a brief burst of cuts, lighting, or motion if those changes serve the moment; it need not be limited to B-roll. Let an explicitly requested music montage override this default, but don't imply false room adjacency.
   - **Check the rough cut before effects.** Watch it muted: can a first-time viewer identify each space and follow the route? If there is a presenter, map each key property claim to the exact source time range that visibly supports it, or flag it as narration-only/unverified. For an A/B, use the same footage and music so shot order and hold length are what change. Keep an approved cut as a project-specific pacing reference, not a universal beat or duration rule.
5. **Audit before assembly.** Run `python scripts/sequence.py audit plan.json --strict --require-review` on the new shoot plan. Inspect uncovered selections, reversals, exposure jumps, repeated rooms and rushed holds. Preserve a justified narrative reorder in the notes and disclose any unresolved flags. Test the rough cut muted for geography, then audio alone for energy and breathing room. Verify the story works before adding effects.

## 2. Build from the strongest take

- **Story, pacing & transcript cuts:** Use [story and cutting](references/story.md) for paper cuts, seam repairs, varied pacing, talking-head pause budgets (`vlog` vs `tutorial` vs `reel`), alternating jump-cut punch-ins (`100% / 107.5%`) and hook variations. Tighten the take before stabilizing. Inspect both sides of every seam in motion.
- **Motion grammar, transitions & code graphics:** Use [motion doctrine](references/motion.md) for the **Vector Law** (match axis, direction, Z scale-sign and peak velocity across cuts), the Film's Current, Cut-the-Curve velocity-matched transitions, optical shutter-blurred speed ramps, stillness-before-climax (`0.3–0.75s`), the **Drop / Rail / Embed** caption model, platform safe zones and hybrid Remotion / HyperFrames / 3D overlays.
- **Sound design & timing:** Use [sound and timing](references/sound.md) for sync/clock-drift math, listened beat & syllable maps, **pre-hit SFX timing (`−2..−3` frames)**, procedural SFX synthesis (`whoosh`, `riser`, `subdrop`, `impact`, speed-mapped `rotor`), voice-first sidechain auto-ducking and **two-pass EBU R128 loudness mastering** (`−14 LUFS / −1 dBTP` web default).
- **Camera, color & reframing:** Use [camera and image](references/camera.md) for stabilization (separate jitter from intentional camera moves), 3D `.cube` LUTs, **true optical film halation**, bloom, luma-weighted grain, split-screen A/B color proofs, subject-tracked smart reframing (`crop` vs `blur-pad`) and detail-honest resizing.
- **Practical VFX & crazy illusions:** Use [practical effects](references/effects.md) for 8-DOF homography screen/wall inserts, **frame-in-frame zoom-through portals**, isolated single-object time-stops, beat-cued prop reveals with foreground holdout mattes, **text-behind-subject** rotoscoping, beat-reactive optical hits (capped so impact stays rare) and disciplined selective AI augmentation.
- **Restraint test:** Once an effect works, remove one embellishment and audition both versions at matched loudness. Keep the stronger reading — even when it is the simpler one.

## 3. Keep camera motion and attachments believable

Apply this sequence in Resolve, Fusion, other editors and custom scripts. Keep a shot list with frame ranges, real cuts, intended motion, reveal cues and one entry per visible hold. Frame zero is the first decoded frame. Ends are exclusive.

1. **Get the plate right.** Choose sharp moving footage. Check it at full size before adding anything. For drone-like travel use [glide](references/camera.md) per continuous take before retiming or adding graphics. Check the encoded result. Preserve purposeful travel, straight lines and useful detail. Reject visible bobbing, rolling wobble, zoom pulses, smeared speed changes or borders. Trim, re-solve or replace a bad take. Never carry a failed track forward.
2. **Name the anchor before animating.** Screen labels stay at fixed delivery pixels. Physical type follows all four corners of its own surface. Each standing prop follows the point where it touches the support. Track the pot, cups, utensils and shadow contacts separately from the backsplash, floor or wall. Use [attachment checks](references/effects.md) for perspective and independent verification. Keep camera motion and reveal animation separate. Apply each transform once. Smoothing only the graphic causes lag.
3. **Inspect the entire hold.** Check every settled frame through the last frame before the cut. Inspect entrances, temporary occlusions, reappearances and exits frame by frame. Count separate holds from the timeline before building the manifest. Preserve a matching clean pass. Compare masks, reflections, cast shadows, depth, grain, focus and motion blur in motion. Drop any addition that gives away the composite.
4. **Verify the delivered pixels.** For smooth shots use `python scripts/check_cut.py final.mp4 --strict --cuts 90,210 --holds 3 --anchors final.anchors.json`. Replace the example cuts and count. Omit cuts for a single shot. Use `--holds 0` only when there are no attachments. For intentionally rough moves, verify smooth spans separately and review each exception in motion. Repeat after any reframe, speed change, export or replacement.

Treat missing coverage, drift, shake and warnings as open issues. Locate the worst frame, fix its cause, render a fresh proof and repeat the check. If evidence is unavailable, identify the remaining interval and limitation. Never label an unchecked shot verified.

## 4. Verify, finish and remember

Read [review and handoff](references/review.md) for the **4-Layer QA Ladder**, auto-fix whitelist (max 3 rounds), Resolve 20/21 scripting traps and FCPXML/OTIO delivery:

1. Run `python scripts/check_cut.py <export.mp4> --deep` — verify decode integrity, CFR grid, Rec.709 tags, LUFS/dBTP, black/frozen/flash frames, RMS dead-air lulls and butt-splice clicks.
2. Inspect risky seams (`seams.py`) and build Layer-4 inspection packets (`check_cut.py --inspect START:END`) before editing blindly. Never trust logs or downscaled thumbnails alone — inspect the **actual encoded file** at 1:1 and normal speed.
3. Deliver clean versioned outputs, editable project/interchange files (`export_nle.py`) and honest provenance (what is editable, what is simulated/AI-assisted, what was measured and what still needs human eyes/ears).
4. Record verified lessons or explicit feedback with `python scripts/ledger.py add`. Promote a benchmark with `--confirmed` **only** after explicit user approval of a full version.

## Local toolkit

The local scripts in `scripts/` use Python 3.10+, `numpy`, `scipy`, `opencv-python-headless` and `ffmpeg`/`ffprobe`. See [tool recipes](references/tools.md) for commands, dependencies and limitations. Use the host NLE or motion engine whenever its native tools produce the stronger result.
