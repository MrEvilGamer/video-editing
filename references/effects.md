# Practical VFX, planar tracking & illusions that belong to the shot

## Design a moment

Find a real object, an existing force and a specific sound. Write three candidates that differ in mechanism: stopping a moving part, reversing a process, changing a surface, diving through a frame-in-frame portal, putting giant display type behind a moving subject, changing scale or returning to an opening motif under changed circumstances. Choose the one that says something about **this subject**, reads at full speed and has credible evidence to build from. Save normal footage around it. Never stack gimmicks back to back — one earned signature trick beats ten disconnected tricks.

Continuity first. Check the sharpness of the empty frame. Use a genuine moving take for the background when available. Track the intended surface (`similarity` for small parallel moves, `homography` for tilted planes and perspective), keep near objects separate from distant ones and bring the real foreground back over the result via holdout mattes. In motion, verify scale, apparent camera height, contact, shadows, reflected light, shutter softness, grain and object persistence. Compare the frame before each change, the first full frame, the next few frames and the exit. Remove any element that fails at normal size. Describe simulated or AI-assisted features honestly.

---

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
