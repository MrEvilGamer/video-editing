# Forensic style cloning: reverse-engineer any reference video

An editing style is **not a vibe** — it is a countable, nameable system: cut-density curve, internal build rate, conditional typography/framing registers, named recurring devices, color/light statistics, audio energy arc and one signature trick. Extract the system honestly, then apply its grammar to completely different footage without blindly copying content.

---

## 1. Run forensic extraction first

Keep the reference video local (if the user shares only a platform URL, ask them to supply the local file). Run:

```sh
python scripts/analyze_ref.py reference.mp4 --out ref-evidence --sample-fps 2
```

This produces:
- `blueprint.json`: hard-cut timestamps, **cuts/sec overall + Hook (first 20%) / Body (middle 60%) / Outro (last 20%)**, shot-length distribution (`min / median / p90 / max`), camera motion energy, **dominant 5-swatch hex color palette** + mean luma/contrast/saturation/warmth, BPM candidates, onset rate and RMS level.
- `sheet-01.jpg`, `sheet-02.jpg`, …: **5×4 contact sheets** (20 frames = 10 s per sheet at 2 fps) so you can inspect the entire arc visually in a handful of image reads.
- `cuts-strip.jpg`: first frame after every detected cut (reveals shot-alternation grammar and flash/transition tricks).
- `audio-profile.png`: stacked frequency spectrogram + waveform (reveals music bed entry/drops, kick spacing, sub-drops, SFX accents and quiet breaks).

If the reference has speech, also transcribe it locally (`whisper-cli` / `faster-whisper`) to see how cuts and graphic builds align to spoken clauses.

---

## 2. Five forensic extraction laws

These five distinctions separate a shallow summary ("fast cuts, bold text") from a real replicable system:

1. **Catch conditional mode/register rules.** Strong editors switch looks based on *condition*, not randomness — e.g. *lowercase sans-serif rail while the speaker is on camera → uppercase serif centered full-screen when a proof card takes over*. Record the **trigger condition**, not just the two fonts.
2. **Count internal builds, not only hard cuts.** Perceived pace is typically **1.5×–2.5× the hard-cut rate** because visual state changes *inside* a shot (word pops, punch-in zooms, highlight swipes, B-roll PiP, prop entries). Matching hard cuts/sec without matching internal builds/sec produces a sluggish clone.
3. **Identify the once-per-video signature trick — and spend it once.** Almost every great reel or ad has ONE standout spike (a zoom-through portal, a time-stop fan, an inverted flash frame, a heavy speed ramp, a dramatic drop to dead silence). Using it once makes it memorable; repeating it five times turns it into a cheap gimmick.
4. **Name every recurring visual device.** Give concrete names to reusable mechanics so build directives can call them cleanly — e.g.:
   - *Screenshot-over-own-blur* (`reframe.py --mode blur-pad`): any aspect-ratio evidence floated over a darkened, blurred blow-up of itself.
   - *Reading-highlight swipe*: translucent accent sweep highlighting a phrase on a document as the voice reads it.
   - *Behind-head apex word* (`captions.py behind`): single bold word occluded behind the speaker on a punchline.
   - *Paparazzi 3-flash crop*: three rapid flash cuts cycling tighter crops on a single number or object.
5. **Document the FUNCTION of every overlay, not just its appearance.** Write *"AUTHORITY register (white serif caps on deep charcoal) — deployed whenever stating a hard claim or statistic"*, not *"white text on black"*. Functional definitions let you place overlays intelligently on a brand-new script.

---

## 3. Seven-section Style Blueprint template

Write `style-blueprint.md` in the project working directory (outside the skill) with exactly these seven sections before cutting:

1. **PACING & RHYTHM:** Overall cuts/sec, Hook vs Body vs Outro cuts/sec, median shot length, internal builds/sec, stillness/hold cadence, opening movement frame (`≤ frame 15` for social hooks).
2. **MODE & REGISTER GRAMMAR:** Table of conditional looks (`Trigger → Framing → Typography → Background → Exit`).
3. **CAPTIONS & TYPE:** Tier split (Drop / Rail / Embed), font personality/weight/case, words per page, active-word emphasis, exact vertical position & safe-zone margin.
4. **NAMED GRAPHIC & VFX DEVICES:** Exact list of recurring mechanics + their narrative function + which local script (`fx.py`, `stage.py`, `captions.py`, `reframe.py`) or motion engine executes each.
5. **COLOR, LIGHT & TEXTURE:** Extracted hex swatches, contrast/luma profile, warm/cool cast, halation/bloom/grain level (`grade.py` starting params), and how skin tones are protected.
6. **SOUND DESIGN & ENERGY ARC:** BPM / pulse, bed entry & drop timestamps, opener hook (e.g. sub-drop vs cold voice), SFX density & restraint (which transitions get hits vs silence), music-under-VO separation.
7. **ONCE-PER-VIDEO SIGNATURE + PER-BEAT BUILD DIRECTIVES:** A beat-by-beat table mapping the **user's** footage/script to the extracted grammar:
   `| Beat | Time / Cue | Source Take | Framing / Zoom | Transition In | Graphic / VFX Device | SFX Hit |`

---

## 4. Adapt, never plagiarize

- **Re-skin to the user's subject and brand:** Inherit pacing, motion grammar, camera cadence and structural rhythm from the reference; derive actual colors, fonts, copy and visual metaphors from the user's own footage and brand identity.
- **Check material honesty:** If the user's footage cannot physically support a reference trick (e.g. insufficient resolution for a 2× punch-in, or no continuous camera take for a portal dive), substitute a mechanism the real footage supports and state the trade-off clearly.
