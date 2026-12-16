# Learn from an editing reference

Identify what causes the viewer to notice a detail, anticipate a change or feel a sense of arrival. Measure the cutting rhythm, changes within shots, framing, typography, light and sound. Write down which of those decisions the new footage can support.

---

## 1. Run forensic extraction first

Keep supplied media local. Use a separate evidence directory per reference.

```sh
python scripts/analyze_ref.py reference.mp4 --out ref-evidence --sample-fps 2 --full
```

- `blueprint.json` contains cut candidates, cuts per second in the first 20%, middle 60% and last 20%, shot duration statistics, frame differences, five palette swatches, color statistics and available audio measurements.
- `sheet-01.jpg` and subsequent pages show up to 20 sampled frames per page, including the final analyzed frame.
- `cuts-strip.jpg` and further pages in `evidence.cuts_strips` show the incoming frames at detected cut candidates. Compare the last outgoing frames with these landings.
- `audio-profile.png` combines a spectrogram and waveform when the source has audio.

If the reference has speech, also transcribe it locally (`whisper-cli` / `faster-whisper`) to see how cuts and graphic builds align to spoken clauses.

Check `coverage.truncated`, the final sample, audio duration and all pages. The default preview stops at 120 seconds. Use `--full` for a complete analysis. Sampling and histogram changes alone can miss a masked cut, count a flash twice or overlook typography built between frames. Inspect the hook, each signature moment and the exit at normal speed with audio, then step through the frames on both sides of the action. Use actual presentation timestamps for variable-rate sources.

### Combining references

Analyze each file separately. Keep one row per useful moment with reference, time span, spoken or musical trigger, what stays fixed, what changes inside the shot, when movement peaks and what the next shot reveals. Distinguish detector output from observations and hypotheses. Compare the same story function across examples. A fast presenter reveal and a slower architectural glide can coexist in one cut.

For each proposed borrowing, name the new source take, its audible cue, the visible payoff and the fallback if focus, tracking or coverage fails. Measure hard cuts and internal builds separately. Keep a deliberate hold where the reference lets a viewer read the result. Borrow the timing or optical principle and develop a fresh detail from the shoot. See [the property reel example](property-reels.md) for practical pairings.

---

## 2. Five forensic extraction laws

These five distinctions separate a shallow summary ("fast cuts, bold text") from a real replicable system:

1. **Catch conditional mode/register rules.** Strong editors switch looks based on *condition*, not randomness — e.g. *lowercase sans-serif rail while the speaker is on camera → uppercase serif centered full-screen when a proof card takes over*. Record the **trigger condition**, not just the two fonts.
2. **Count changes within each hold.** Log word arrivals, punch-ins, changing lights and prop reveals separately from cuts. Derive their density from the example and the current performance.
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
