# 4-layer QA, private memory & NLE handoff

## 1. Private learning (`scripts/ledger.py`)

Read relevant history before cutting (`python scripts/ledger.py show`). Keep private logs (`~/.codex/video-editing/history.jsonl` or `VIDEO_EDITING_LOG`) and client footage strictly **outside** the reusable skill repo.

- Record dated entries for meaningful lessons, explicit user reactions or reviewed drafts (`test`, `feedback`, `candidate`).
- Distinguish a user's literal statement from an editor's interpretation. Complimenting one shot does not approve the whole film.
- Promote a cut with `--kind approved --confirmed` **only** after explicit full-version approval. A user's latest direction always overrides older entries.
- Before each new cut, name **one strength to protect** and **one weakness to improve**. Record regressions honestly rather than overwriting benchmarks.

---

## 2. The 4-Layer QA Ladder (`scripts/check_cut.py`)

Start with the **actual encoded file**. Inspect the picture in motion and listen for clipped words, unintended pauses, clicks, missing hits and mix changes.

For a smooth edit, use `python scripts/check_cut.py final.mp4 --strict --cuts 90,158 --holds 3 --anchors final.anchors.json` with the cut list and hold count from the timeline. Include the delivery settings from L1 where applicable. Review [camera motion](camera.md) and [the attachment manifest](effects.md) before sign-off. If the edit has intentionally rough motion, still run the deep check, audit all attachments and verify each smooth span with `motion.py --first F --end E --verify`. Document the intentional exceptions.

- Reconcile the manifest with each title, physical insert, base contact and reappearance on the timeline. The software cannot discover an omitted layer by itself. Independently inspect the first placement, reveal, settled hold, occluder edges and last visible frame. A tracker can follow the wrong surface confidently.
- Log each shot's source interval, zoom, measured before/after p95, peak frame, weak frames and each insert's peak error and coverage. Repair any failure and repeat on the newly encoded output. A basic technical pass or a smooth model prediction leaves motion and attachment quality open.
- Play all seams at normal speed, then step through the last and first frames. Match the subject's position, apparent speed and direction. Remove a stutter frame or change the edit point before trying a transition. Protect dialogue sync, sung syllables, ambience and musical tails. Check face detail, focus, color shifts, exposure pulses, masks, shadows and grain after the final scale and grade.

```text
L1  Technical & Signal  check_cut.py <export.mp4> --deep --audio --peak -1 --lufs -14
                        → Full decode, CFR grid, Rec.709 color tags, LUFS & dBTP,
                          blackdetect, freezedetect, 1-frame flash spikes,
                          RMS-envelope dead-air lulls (-28..-38 dB), butt-splice clicks
L2  Seam & Intent       sequence.py audit plan.json --strict + seams.py <export.mp4> --cuts ... + rhythm.py sync
                        → 1-by-1 house-wise/clip-wise order (no random jumps or room ping-pong),
                          overall emotional arc & breathing room, lighting/motion continuity,
                          4+4 seam strips (velocity vectors, angle delta, luma step),
                          audio/video clock offset, transcript cut boundaries & safe zones
L3  Audience Feel       Play at 1× normal speed (and 0.25× on suspicious motion), then
                        muted pass + eyes-closed audio pass. Confirm zero spatial confusion
                        ("where am I?"), zero unnatural weirdness, and a genuine emotional arc
                        from opening arrival to final exhale
L4  Inspection Packet   check_cut.py <export.mp4> --inspect START:END --out packet-dir
                        → High-res frame contact sheet + waveform PNG + window dB stats
                          before editing any suspect moment blindly
```

### Severity verdict & auto-fix loop
- **CRITICAL (`FAIL`):** Corrupt/unreadable stream, missing expected audio, hard 0 dBFS clipping, frame count/cadence mismatch, >1 s duration mismatch. Never ship.
- **HIGH (`FAIL`):** Confirmed clipped spoken word, accidental duplicate take, unexpected black or frozen frames (static full-frame takeovers trigger `freezedetect` — give them slow `1→1.05` drift), 1-frame flash glitch at a seam.
- **MEDIUM (`PASS_WITH_WARNINGS`):** Breathy RMS dead-air lull, butt-splice click, loudness >2.5 LU off target, incomplete color tags, safe-zone intrusion.
- **LOW:** Informational notes or deliberate stylistic holds. Never "fix" intentional stillness.

**Auto-fix whitelist (apply cleanly without stopping the user, max 3 fix → re-render → re-check rounds):**
- Nudge a cut point `≤ 500 ms` to clean a seam or clipped consonant
- Retime a caption to its true spoken window or nudge out of a 9:16 UI safe zone
- Add `15–30 ms` edge audio fades to eliminate a butt-splice click
- Adjust stem gain `≤ 3 dB` or re-run two-pass `loudnorm` to land on LUFS target
- Remove an unmistakable exact duplicate segment

Anything structural (dropping scenes, rewriting story order, changing creative direction) goes to the user with a concise report and Layer-4 inspection evidence.

### When the checks disagree

- Keep signal integrity, motion, attachment, sequence and live editor import as separate results. A clean decode and zero audio lag say nothing about a sliding title. A `NOT_CHECKED` or `UNVERIFIED` interval remains open. Keep the measured peak, missing frames, time range and next action in the report.
- Declare transitions and deliberate accelerations from the edit plan before checking. Measure surrounding steady spans, inspect the transition at speed and step across both ends. If changing light, parallax or stationary type confuses the global tracker, compare the matched clean pass and follow independent features such as light mounts, jambs and roof corners. Check forward and backward agreement. Record exactly what the local evidence covers. Never exclude a bump just to get a pass.
- Run `python scripts/screen.py final.mp4 holds.json` as a second measurement for fixed titles against the clean pass. Inspect low confidence or ambiguous peaks and keep the original anchor report. This check covers integer displacement only. A disagreement stays open until you check the actual pixels. Check the entire word across cut boundaries, including when the layout changes on the next shot.
- For a screen label, compare a distinctive patch of glyph edges on every settled frame of the encoded movie. Check correlation confidence, competing peaks, clipping and occlusion. A fixed position at integer resolution leaves subpixel movement unresolved. A plane still needs all four corners, and a prop still needs its own contact. Never downgrade a failing plane to one point or shorten a hold to hide a lost track.
- For a sequence warning, check room progression and the actual incoming and outgoing images. Camera file order can disagree with a narrated tour. Preserve the reason for a justified reorder and report the warning. Keep callbacks tied to a real story return.
- After a repair, rebuild affected derivatives from that revision, including clean and mobile copies, the timeline and its referenced shots. Recheck the exact handoff files. Compare decoded audio against the master at several points, then verify lips, syllables and visual cues separately. Validate frame counts, contiguous timeline offsets, paths, marker locations and stereo lanes. List simulations, baked effects, editable elements and any untested import.

### Final human-eye checklist
- Confirm spellings, proper nouns, addresses, credits and disclosures at **1:1 resolution** (300 px contact tiles hide glyph errors).
- Verify 9:16 safe zones (top 220 px, bottom 450 px, right UI column below y=1155 at 1080×1920) and zero face coverage by cards/captions.
- Check dark gradients and fast motion for H.264 banding or blocking.
- Report clearly: delivered file path(s), material choices, editable vs baked effects, simulated/AI-assisted shots, measured loudness/QA verdict, and any unverified checks (e.g. mono/phone speaker).

---

## 3. Universal NLE handoff & DaVinci Resolve 20/21 scripting traps

### Universal timeline interchange (`scripts/export_nle.py`)
Export any EDL + `rhythm.py` cue markers + music bed directly to:
- **FCPXML 1.10 (`.fcpxml`)**: Standards-compliant interchange targeting DaVinci Resolve, Final Cut Pro and Adobe Premiere Pro with exact rational frame rates, trim in/out, punch-in zoom transforms, named markers and audio lanes (confirm live import in the target NLE before sign-off).
- **OpenTimelineIO (`.otio`)**: Official `Clip.2` / `media_references` JSON schema (round-trip verified with `opentimelineio 0.18.1`) for Resolve, Kdenlive, Premiere adapters and custom studio pipelines.
- **CapCut / JianYing**: When handing off to CapCut/JianYing drafts (e.g. `pyJianYingDraft`), always open and verify the draft in the target app — schema fields shift across versions.

### Native DaVinci Resolve (Studio 20/21) rules & hard-won traps
1. **Only add; never mutate creator originals.** Duplicate a template timeline (`DuplicateTimeline(name)`) to preserve track Fairlight FX chains, empty the copy, and version every new timeline (`Name v2`). Never overwrite timelines, switch/close projects or modify source media. Save before and after every change.
2. **Verify every API write by reading it back.** Multiple Resolve scripting setters return `True` while silently doing nothing.
3. **Grade application trap (Resolve 21):** `Timeline.ApplyGradeFromDRX` fails in Resolve 21 — apply per clip via `item.GetNodeGraph().ApplyGradeFromDRX(path, 0)`, retry once on failure, and verify node counts. Never apply a log grade to non-log media (verify profile from camera metadata).
4. **Frame-rate & timecode traps:**
   - Set timeline frame rate *before* assembly (`useCustomSettings=1`, `timelineFrameRate`, `timelinePlaybackFrameRate`). For custom frames (e.g. 4:3 or 9:16), set input scaling to **`scaleToCrop`** rather than default `scaleToFit` (which letterboxes).
   - `AppendToTimeline`: `endFrame` is **exclusive**, and audio-only clips count frames at the *clip's own rate* (WAV often defaults to 23.976), not the timeline rate. At 23.976 fps, timecode counts **24** integer frames/sec (`seconds = ((h*3600+m*60+s)*24 + f) / 23.976`).
5. **External headless render traps:**
   - Start rendering with `StartRendering([job], False)` (`isInteractiveMode=False`) — other forms leave jobs stuck in "Ready".
   - Render into a folder path **without spaces**.
   - Poll `GetRenderJobStatus(job)` until `"Complete"`, not `IsRenderingInProgress()`.
   - `AddRenderJob` switches to the Deliver page; `SetTrackEnable` silently fails off the Edit page — always call `OpenPage("edit")` first, and **restore** the user's Deliver settings afterward.
6. **Silent audio track traps:**
   - A template track with **AI Music Remixer** or certain track FX enabled can silently mute newly appended music while the same WAV plays fine on a clean track. Verify rendered audio with cross-correlation (`rhythm.py sync`) against source when diagnosing silence.
   - An XML title lane sourced from a muxed movie can silently import duplicate audio even with video-only XML flags. Solo tracks and check meters; mute only the redundant lane.
7. **Subtitle & media-cache traps:**
   - `AppendToTimeline` with `.srt` ignores `recordFrame` and can crash Resolve 21.1 — use **File > Import > Subtitle** with the first cue starting at `00:00:00,000` (or verify offset against playhead).
   - Re-rendering an overlay to the **same filename** can serve stale cached frames in Resolve — always bump version filenames (`overlay-v2.mov`) and replace the clip on the first free unlocked track from V2 upward.
8. **Distinguish XML validation from live import:** Never claim an NLE handoff succeeded from XML generation alone — confirm actual import, offline-media status, first/middle/last cuts, markers, audio meters and viewer playback.
