# Preserve the camera, shape the look, repair the image

## Diagnose before smoothing

Inspect native cadence at 100% on the original. Check shutter smear, rolling shutter, low-light noise, dropped frames, focus, exposure steps and compression. Find the best clean segment. Cut away a footfall, autofocus search, tripod bump or operator reversal before processing. A longer clip can be worse.

| Observation | Approach | Reject the result if |
| --- | --- | --- |
| Clean intentional move with small vibration | Track stable background across the frame (`motion.py`). Smooth the camera path over a short window while preserving intended pan, push and roll | Edges pulse or travel lags at endpoints |
| Handheld dialogue | Favor a small similarity or translation correction. Exclude moving person, hands and reflections | Face or horizon floats unnaturally |
| Architecture, moving doorway or foreground rails | Hold verticals. Track background and near plane separately for compositing. Prefer rigid transforms over mesh warping | A mullion bows, a column breathes or the far wall slides |
| Rolling shutter or strongly uneven parallax | Use a tested sensor correction or another take. Reduce strength, split at an occlusion or reframe | A rubbery edge survives a full-speed loop |
| A genuinely locked shot | Only lock if subject and background permit it. Check head and tail for drift | A jump occurs after a tracking loss |

Estimate a path per **continuous shot**. Check inlier coverage across quadrants and inspect bad fits. Ignore water, moving blades, foliage and animated text as tracking targets. Smooth the path, then apply only the difference. Compare a light and medium pass in motion. Evaluate peak crop over the whole move. Use one consistent framing reserve or a deliberate eased reframe. Avoid changing zoom every frame to chase borders. If blank pixels or excessive crop remain, trim or reshoot. Report crop and compare the same interval before and after. Low motion alone does not prove a shot is better.

## Smooth travel from source to export

For a float or drone-style move, start on the strongest continuous part of the original. Make a fresh proof and retain the JSON. For example, for frames 40 through 204 inclusive, run

```bash
python scripts/motion.py take.mp4 --first 40 --end 205 --profile glide --render glide.mp4
python scripts/motion.py take.mp4 --first 40 --end 205 --verify
python scripts/motion.py glide.mp4 --verify
```

- The default glide profile tracks distributed, forward/backward-checked features up to 1280 pixels on the long side. A robust similarity fit measures horizontal and vertical movement, roll and log scale. The path penalizes acceleration, including at shot ends, while preserving a linear pan. Each correction is a target transform multiplied by the inverse camera transform. Apply a single constant center zoom sufficient for every output corner. Never cap individual frames to hide a border.
- Glide tries 0.32, 0.24, 0.18, 0.125 and 0.085 second smoothing scales, in that order, at full strength within the default 1.10× crop limit. If framing suffers, use a tighter limit, shorten the shot, change take or do a supervised solve. Use `--profile standard` (0.105 s, 0.76 strength) for a lighter alternative. Explicit `--sigma` and `--strength` override the profile. Compare equally sized proofs.
- `--render` opens the new encoded proof and tracks it again. `--verify` uses the same measurement path up to 960 pixels for comparable before and after figures. The score measures deviation from a short smooth trajectory at the center and four corners, including scale pulses. The 95th percentile must stay at or below **0.12%** of the short edge and the worst frame at or below **0.35%**. These are conservative review thresholds for smooth travel. They cannot certify the aesthetics of a shot. `model_after_p95_pct` is a prediction. Read `verification` on the render and compare actual pixels.
- A failed check returns a nonzero exit code. Any written proof remains diagnostic only. Known edits go in `--cuts` as increasing first frames of new shots. Never disguise a tracking loss as an edit. Unknown motion, irregular timing, intervals shorter than five frames or possible holds require inspection. A whole-frame solve may follow a crowd, moving car or large title. Check the clean pass, then independently inspect static landmarks at several depths on the final render. Mask moving subjects in a dedicated tracker when they dominate.
- Inspect the worst frame, first and last eight frames, every reversal and every transition at 1× and 0.25×. Align a guide to a distant roof or horizon, then watch a nearby post. If only one depth wobbles, examine parallax, rolling shutter and lens distortion. If both jump together, examine the solve and edit timing. If detail smears after correction, replace the take. Do not add a second stabilizer over a stabilized encode. Prevent freezing or excessive damping by comparing direction, distance travelled, entry and exit speeds against the original.

For retiming (`fx.py ramp` or NLE speed ramps), stabilize in source space first, then map source timestamps to output time. Place acceleration in travel and release at the important detail. Use real high-frame-rate frames first. Test optical flow against multi-sample shutter blending around fast limbs, fences, glass, fine spokes and occlusion. Reject invented anatomy, doubled hands, jumping rails and smeared lettering. Avoid stacking smoothing in camera, editor and export.

---

### When a pan springs back just before a cut

Check the sign of the frame-to-frame movement along the pan direction on a fixed wall or furnishing. Look through the last half second, including any frames the whole-frame tracker classifies as possible cuts. A small slowdown can be intentional. If the landmarks move backward for several frames, inspect the original handle to locate the turn. A transition blur can hide it on stills.

For an unintended reversal on a music cue, shorten the source range to finish before the turn. Refit the speed curve and the stabilization over the new range while keeping the edit point and soundtrack fixed. Check both sides of the seam again. Compare the direction of travel on the final export and verify the audio timing against the prior mix. For an isolated fix, compare packet hashes on stream-copied intervals or decoded frames on re-encoded intervals to catch unrelated changes.

## Color, 3D LUTs & cinematic film finishing (`scripts/grade.py`)

Identify the source transform from camera and metadata (log profile, range, primaries, transfer, orientation, actual exposure). Never drop a log-to-Rec.709 LUT onto already-Rec.709 footage — check camera sidecar metadata, not luma guesses. Keep high-bit-depth or HDR in a managed NLE pipeline; apply input normalization only once.

### Correct finishing order
1. **Primary balance first:** Match exposure, white balance and black levels across adjacent shots using scopes and shared neutrals. Match drone and interior cameras separately.
2. **Composite in scene light:** Match added VFX props (`stage.py`) to the local shot's exposure and color cast *before* applying the shared creative look.
3. **Creative look & 3D `.cube` LUT:** Apply calibrated lift/gamma/gain or a standard 3D `.cube` LUT (`grade.py --lut look.cube --lut-strength 0.75`) — dial LUT intensity back below 100% so shadows never crush and skin stays honest.
4. **Optical film texture (restrained, never gimmicky):**
   - **True optical halation (`--halation 0.25–0.45`):** Simulates motion-picture film base red-orange highlight scatter around bright practicals, windows and neon. Gives digital video immediate cinema depth when kept subtle.
   - **Highlight bloom / Pro-Mist (`--bloom 0.15–0.30`):** Softens harsh digital highlight clipping on lights and specular reflections.
   - **Luma-weighted organic grain (`--grain 0.15–0.35`):** Lives naturally in midtones (never dirtying pure blacks or highlights) and unifies mixed cameras or VFX composites. Skip grain entirely when the client/platform brief asks for ultra-clean digital commercial aesthetics.
   - **Vignette (`--vignette 0.15–0.30`):** Gently holds the viewer's eye inside the frame without dark corner rings.
5. **Verify side-by-side:** Render a quick 50/50 Before/After proof (`grade.py --split`) and compare skin tones, white fabrics, wall paint, sky and dark gradients at full display size. Deliver the intended display transform once and verify exported color tags (`check_cut.py`).

---

## Smart aspect-ratio reframing (`scripts/reframe.py`)

Never blindly center-crop 16:9 footage into 9:16 Reels/Shorts or 4:5 feeds — center crops routinely slice off faces, gestures and off-center action.

- **Tracked virtual camera (`--mode crop`):** Runs face detection with motion/edge-saliency fallback and fits a heavily damped Gaussian virtual pan path (`--smooth 0.55`) so the crop glides like a real tripod/gimbal operator rather than jittering around bounding boxes.
- **Full-frame blurred self-backdrop (`--mode blur-pad`):** Preserves 100% of a wide composition (essential for screen recordings, architecture wides, split actions or multi-person shots) floated over a darkened, blurred blow-up of itself.
- **Audition both (`--mode compare`):** When unsure whether a shot survives vertical punch-in, render a side-by-side `crop` vs `blur-pad` proof and pick the framing that preserves both eye contact and context.

---

## Upscale only with a purpose (`scripts/resize.py`)

Check the tightest crop in **source pixels**. Compare a better take, a wider crop and an upscale at the same displayed size. A distant backlit face with little original detail should get a shorter wide and a true close-up. Avoid fabricating features, changing identity or making a blurred sign legible by guessing it.

Denoise only where necessary. Compare a conventional Lanczos resize (`resize.py --detail 0`) against halo-clamped luma detail gain (`--detail 0.15`) or learned super-resolution at 100% and normal speed. Inspect lashes, leaves, wall grain, type, repeating tiles and edges for plastic texture, halos, shimmer or crawl. Render titles and vector graphics directly at delivery resolution. Keep the native version if it looks truer — a larger file cannot restore absent information.
