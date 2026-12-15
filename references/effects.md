# Practical VFX, planar tracking & illusions that belong to the shot

## Design a moment

Find a real object, an existing force and a specific sound. Write three candidates that differ in mechanism: stopping a moving part, reversing a process, changing a surface, diving through a frame-in-frame portal, putting giant display type behind a moving subject, changing scale or returning to an opening motif under changed circumstances. Choose the one that says something about **this subject**, reads at full speed and has credible evidence to build from. Save normal footage around it. Never stack gimmicks back to back — one earned signature trick beats ten disconnected tricks.

Continuity first. Check the sharpness of the empty frame. Use a genuine moving take for the background when available. Track the intended surface (`similarity` for small parallel moves, `homography` for tilted planes and perspective), keep near objects separate from distant ones and bring the real foreground back over the result via holdout mattes. In motion, verify scale, apparent camera height, contact, shadows, reflected light, shutter softness, grain and object persistence. Compare the frame before each change, the first full frame, the next few frames and the exit. Remove any element that fails at normal size. Describe simulated or AI-assisted features honestly.

---

## Attachment checks on real rendered frames

Start with a clean pass at the final crop, speed, stabilization, grade, resolution and frame grid. Disable only the inserts under test. Keep stochastic effects identical. Export the matching final. If overlapping elements interfere, isolate them in separate passes and recheck the assembled frame. Draw geometry in **display pixels on the first settled frame of each hold**. Review that first placement by eye. The checker measures drift relative to it.

- **plane** for architectural lettering, printed signs and flat inserts. Solve perspective from widely spaced stationary features surrounding the four corners on the same physical plane. A single edge, guessed slope or moving center cannot determine perspective. Check corners and center. A screen showing moving pictures needs a rigid tracked bezel or border for verification.
- **contact** for a pot, cup, book or utensil holder. Mark its true point of contact and a tight, textured rigid patch around its base. The supporting features must lie on the counter or table at that depth. Avoid leaves, soft shadows and moving reflections as tracking targets. Check the rim, silhouette, shadow and reflection separately. An upright volume on a receding plane needs a camera solve or a matched moving plate if its perspective changes. Avoid projecting the entire object flat onto the counter.
- **screen** for captions and HUD elements intended to stay fixed to the output frame. Composite after camera transforms and reframing. A deliberately animated entry or exit has its own local keyframes. Use the checker for the settled portion, review animated frames separately and check both sides of every occlusion.

For a 1920×1080 example, save the following structure as `final.anchors.json` beside the movie. Replace all example geometry, timings, names and counts with measured values. Use one unique entry for every continuous visible hold, including reappearances. Regions are convex quads ordered TL, TR, BR, BL. A support polygon outlines textured surface features on the clean pass.

```json
{
  "clean": "clean.mp4",
  "items": [
    {"name":"sign", "kind":"plane", "first":12, "end":87,
     "region":[[570,265],[1050,245],[1050,392],[570,405]],
     "support":[[400,140],[1200,105],[1200,550],[400,580]]},
    {"name":"pot", "kind":"contact", "first":98, "end":153,
     "region":[[906,606],[999,606],[999,686],[906,686]], "pin":[951,680],
     "support":[[690,615],[1240,610],[1450,807],[505,820]]},
    {"name":"credit", "kind":"screen", "first":162, "end":225,
     "region":[[80,832],[562,832],[562,939],[80,939]]}
  ]
}
```

Run `python scripts/anchors.py final.mp4 final.anchors.json`. The verifier isolates changed pixels, remeasures the actual insert against its reference, and independently tracks support on the clean plate. It checks each frame, including the last. Every pin should stay within **1 output pixel**. A peak over 1 requires review. Over 2 fails. Missing measurements are unverified. Inspect the worst frame and adjacent frames at 100% and loop the entire hold. Never relax thresholds to clear a visible error.

When a surface is too plain, choose better same-plane landmarks, shoot a reference, shorten the hold or use independently surveyed points. Replace `support` with `expected` for that last option. Provide one entry per frame, each containing one [x,y] pair for a contact or four ordered [x,y] pairs for a plane. Frame one must match the reference geometry. Never copy the animation's own transforms as proof. For a long push, reseed on overlapping ranges and verify continuity against the original landmarks across the join. When no solve holds, use the untouched take or a deliberately screen-fixed design that fits the brief. Disclose any unresolved span.

## High-impact VFX toolkit recipes

### 1. 8-DOF Planar Homography & live screen / wall replacement (`scripts/stage.py`)

When projecting graphics, environmental signage or live video onto a tilted wall, monitor, TV, billboard, mirror or phone screen on a moving camera:
- Set `"mode": "homography"` in `props.json` and define `"track"` on a rich textured border/plane coplanar with the surface (never track inside a blank glossy screen).
- Use `"quad": [[tl_x,tl_y],[tr_x,tr_y],[br_x,br_y],[bl_x,bl_y]]` with either `"plate"` (RGBA PNG for environmental text/signage) or `"video"` (moving clip for live screen replacement!).
- Match real optics: use `"blend": "screen"` (or low-opacity glass reflection), slightly soften edges (`"feather": 1.0–1.5`), match black levels to the real room shadows, and supply `"holdout"` mattes whenever a hand, person or foreground object passes in front of the screen.

### 2. Frame-in-Frame Zoom-Through Portal (`scripts/fx.py portal`)

A mirror, poster, TV, picture frame, laptop or window can open straight into the next world:
- Choose an incoming shot that visually rhymes with the frame's subject and matches horizon/travel direction.
- Measure the four interior corners (`TL;TR;BR;BL`) on a clean reference frame.
- Run `fx.py portal clipA.mp4 clipB.mp4 out.mp4 --quad "..." --zoom-start F --zoom-frames 18 --reflection 0.08`:
  - Tracks the frame's surrounding wall via homography so live moving clip B sits locked inside the frame early enough to register.
  - Preserves subtle glass reflection (`--reflection`) during approach so it reads as physical glass, not a pasted sticker.
  - Accelerates into the portal on `power3.in` perspective warp with radial motion blur, crossing seamlessly into full-res clip B at the exact synchronized frame cursor with a matched Z-push `expo.out` settle.
- Disclose as an editorial transition if it implies a real physical view (e.g. out a window) that does not exist.

### 3. Text-Behind-Subject & Rotoscoping (`scripts/captions.py behind`)

Placing giant bold display typography, glows or orbiting cards **behind** a moving speaker or vehicle creates instant depth:
- **Best matte quality:** Generate crisp per-frame grayscale holdout mattes (`mattes/000000.png`, white = foreground subject, black = background) using local neural matting (**SAM2**, **Robust Video Matting / RVM**, **BiRefNet / rembg**) or Resolve Magic Mask / Fusion roto, then pass `--holdout "mattes/{frame}.png"`.
- **Fast local key fallback:** For green/blue backdrops or dark-background subjects, use `--matte green|blue|luma-fg`.
- **Readability law:** Keep **≥ 70% of each letterform unobstructed** (`captions.py behind` automatically reports `mean_letter_visibility` and warns below 0.65). Never park text directly across eyes when in front; when behind, anchor high behind the shoulders/head (`--y 0.30..0.38`) and obey the Drop/Rail/Embed rule (≤ 1 behind-subject apex per beat).

### 4. Stop time for one object while the camera keeps moving (`scripts/retime.py` + `scripts/sound_fx.py rotor`)

In a moving shot of a spinning ceiling fan, wheel, turntable or flowing detail, float the camera continuously while the isolated object brakes, holds on a musical gap, and restarts:
- Track the hub and projected ellipse independently of camera motion. Preserve the real motor, stem, ceiling and foreground occluders.
- Compute the smooth C¹ brake → hold → restart source curve and unwrapped angular phase with `scripts/retime.py`. Never spin an entire ceiling or wheel background as a flat disc.
- Use `open_frame` and `close_frame` to gather real shutter-blur samples (avoid adding blur twice).
- **Lock the sound to the physics:** Feed the exact same `rotor.csv` into `scripts/sound_fx.py rotor` (either synthesizing aerodynamic hum or pitch-bending the real recording) so the object's pitch and air rush slow and accelerate in exact sync while room tone stays alive.
- Inspect every frame for doubled tips, inverted rotation and impossible specular highlights.

### 5. Beat-cued prop reveals: count-ins, clearing a table & material swaps (`scripts/stage.py`)

- **Count-in using the actual place:** Isolate real architectural hardware (address digits, signs, tiles) with bevels, reconstruct the clean surface underneath from an adjacent frame, anchor each landing to a confirmed manual cue in `rhythm.py`, shorten cast shadows at contact, and carry the shape/color into the next shot.
- **Clear and reset a surface:** Show the complete setting, remove items in deliberate order on heard vocal/musical notes, hold the empty surface, then answer with their return. Capture or reconstruct clean incremental states in matching lens/light. Restore table grain/seams; give glass stems their own depth; keep foreground chair backs above the composite via `"holdout"`; match cast shadow direction to the window. Reject synthetic food, fake flames or cartoon props that break photographic trust.
- **Change material through a continuous move:** Track folds, weave and occluders separately; shift chroma/material response while preserving original shading (e.g. cycling textile palettes on beat accents before settling back to neutral). Real doorway edges must occlude virtual layers as the camera passes.

### 6. Beat-reactive optical hits (`scripts/fx.py beat`)

When a music montage, trailer or hype edit calls for kinetic impact on bass drops or snare hits:
- Feed confirmed manual cues from `rhythm.py` into `fx.py beat`:
  - `--mode slam`: damped-spring shake + zoom punch + brief chromatic split (strictly capped at **≤ 3 slams** per video by `--max-slams` so big moments stay big).
  - `--mode pulse`: restrained radial zoom breath for chorus accents.
  - `--mode flash` / `rgb`: photographic exposure flash or short R/B channel burst.
- Pair every visual hit with a pre-aligned audio hit (`−2..−3` frames early in `sound_fx.py mix`).

### 7. Return under changed circumstances (Day-to-Night & motif reprise)

Revisit the opening shot or framing under transformed light or meaning. For day-into-night, align a matched perspective of the same view, separate sky, roofline, foliage, walls and ground by depth, cool and darken ambient light (`grade.py --look day-for-night` as a starting base), preserve architectural detail, and illuminate practical fixtures in a meaningful beat order with realistic pavement/window spill. Always disclose simulated night transformations honestly.

---

## Selective AI augmentation (anti-slop discipline)

Use generative / neural vision models **surgically to assist real footage**, never to replace photographic truth with hallucinated slop:

| High-leverage surgical use | Why it works | Guardrail |
| --- | --- | --- |
| **Neural rotoscoping & matting** (SAM2, RVM, BiRefNet) | Generates pixel-accurate `holdout` mattes for `stage.py` & `captions.py behind` | Inspect hair/glasses/fast hands at 100%; erode/feather 1 px to kill halo |
| **Depth estimation** (Depth Anything V2) | Creates 2.5D parallax on still photos, depth-of-field rack focus & atmospheric fog | Limit parallax displacement so occluded edges don't tear |
| **Clean-plate object removal / inpainting** | Removes tripod, boom mic or table props cleanly before `stage.py` reveals | Verify static surface grain matches surrounding frames; reject smudged textures |
| **Audio stem separation** (Demucs) | Splits vocals, drums, bass & music for surgical beat sync or clean music cuts | Check for watery phase artifacts; prefer original stems whenever available |
| **Selective B-roll / abstract insert** (Veo, Kling, Omni) | Fills a short conceptual metaphor that cannot be filmed | Match lens focal feel, grain, contrast & color grade (`grade.py`) to real shots; disclose simulated visuals |

**Never** replace a real speaker's room/face with synthetic AI rooms, invent legible text/signs by guessing, or ship uninspected neural artifacts.
