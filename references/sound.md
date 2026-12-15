# Edit by ear, design with physics, verify in dB

Audio is half of perceived picture quality. Never ship a silent or unmeasured edit unless silence is explicitly requested.

---

## 1. Separate the clocks (`scripts/rhythm.py sync`)

- Work in source timestamps. Keep original sample rate, channel layout, timecode and any start offset in the conform notes. Decode working copies at 48 kHz. Verify VFR phone footage against real timestamps before conforming to a fixed timeline. Remember drop-frame timecode changes labels, not elapsed seconds (and at 23.976 fps, timecode counts **24** integer frames/sec — convert carefully).
- Align external dialogue with a slate, impact or scratch track. Compare head, middle and tail (`rhythm.py sync`). Positive lag means the second recording is late — advance it by that amount. A consistent slope indicates clock drift (in PPM); a step suggests a cut or dropout. Low confidence, a repeated chorus or distant mics demand an independent landmark.
- For a late clock gaining `d` seconds over `T` seconds, apply a duration multiplier `T / (T + d)` on that continuous span using pitch-preserving stretch for dialogue. Recheck mouth closures and plosives at both ends. Never stretch across a missing cut.
- Re-check audio start offsets after muxing: AAC encoder priming, mismatched time bases and a one-frame conform error can each shift an otherwise accurate mix.

---

## 2. Map the real song (`scripts/rhythm.py cues`)

1. Listen at speed. Mark pickup, first downbeat, sections, drum fill, vocal entrance, breaths, quiet break, count, chorus and final decay. Record both **source** time and **edited timeline** time when rearranging. Identify a recurring sound and its exception.
2. Use spectral-flux onsets (`rhythm.py cues`) to locate candidate transients. Count by hand over several bars, check half/double tempo, and anchor a verified beat in each section. For swung phrasing or live tempo, mark the performed notes individually and test by clapping along.
3. Calculate grid events from absolute time: `t = anchor + beat × 60 / BPM`. Quantize **once** to the nearest display frame using exact rational fps (`30000/1001`, `24000/1001`, `30`). Keep audio at sample precision. Never accumulate rounded frame deltas.
4. On sung responses, place the empty visual setup before the first syllable. Mark each audible vowel individually. Land the first readable visual state on the accent; an anticipatory visual move may begin 2–3 frames earlier.
5. **Music surgery:** Cut music only at compatible harmonic/phrase boundaries. Line up bass phase and kick rhythm, carry the reverb tail under the join, crossfade off the attack (protecting the downbeat), and check for double kicks, sliced lyrics or abrupt ambience shifts. Audition the splice with eyes closed before cutting picture to it.

---

## 3. Procedural & physical sound design (`scripts/sound_fx.py`)

No SFX library on disk is never an excuse to ship flat silence. Use `sound_fx.py synth` to generate deterministic, zero-API, 48 kHz stereo WAVs — or layer real field recordings / Freesound CC0 / ElevenLabs SFX:

| Sound role | Tool / technique | Timing & taste rules |
| --- | --- | --- |
| **Transition hit / whoosh** | `synth --kind whoosh` (Doppler stereo sweep) | Start **2–3 frames BEFORE** the visual cut (`pre_frames: 2.5`) — early feels synced, late feels broken. Reserve whooshes for section cuts; never put one on every card or moving camera shot |
| **Build → Drop phrase** | `riser` leading into `impact` or `subdrop` | **Riser → impact → decay** is the strongest cinema phrase. Spend **one biggest swell** per short video (opener sub-drop or climax reveal) — if everything is huge, nothing is |
| **Sub-drop opener** | `synth --kind subdrop` | Verify real low-end energy (`<120 Hz` peak within ~6 dB of full-band peak; laptop speakers hide weak mid-range duds!) |
| **UI / text / counter hits** | `pop`, `click`, `tick`, `shutter` | Match pitch direction to meaning: rising tick for gains, falling pitch for countdowns/losses |
| **Isolated time-stop object** | `sound_fx.py rotor --curve rotor.csv` | Pitch-bends real audio (`--source`) or synthesizes aerodynamic blade hum frame-for-frame along `retime.py`'s speed curve while room tone continues uninterrupted |
| **Physical foley** | Real recordings or subtle tailored transients | A plate has a small ceramic click + quiet room decay; cloth barely whispers. Distance, room reflections and silence make one primary accent feel real |

- **Audit every generated/downloaded SFX:** Check peak level and attack onset (< 0.15 s). Peak-normalize the entire SFX kit to **−3 dBFS** so every gain value means the same loudness.

---

## 4. Voice-first mix math & two-pass EBU R128 mastering (`scripts/sound_fx.py mix`)

The hierarchy never changes: **dialogue leads, SFX punctuate, music is felt (not competing).** Order of operations matters:

1. **Clean & normalize dialogue first:** Pick the cleaner mic, high-pass rumble (70–90 Hz), tame harsh sibilance conservatively, level with clip gain before light compression. Listen for watery AI denoising or pumping. Normalize VO before setting bed or SFX levels.
2. **Music bed under speech:** Sit music **16–20 dB below VO peaks** (typically linear gain `0.13–0.18` against normalized VO) with smooth **envelope-following sidechain auto-ducking** (`sound_fx.py mix` ducks ~−10 to −12 dB during speech and recovers cleanly in natural pauses). Keep dialogue, ambience, music and SFX on separate stems whenever possible.
3. **SFX master gain + cap:** Keep per-hit base gains by role (`whoosh 0.28–0.35`, `pop/tick 0.32`, `impact/subdrop 0.50`), scale with one master kit knob, and **cap peak SFX linear gain ≤ 0.80** so slams never bury spoken words.
4. **Two-pass EBU R128 loudness master (never one-pass dynamic):**
   - Always measure pass 1 (`loudnorm=...:print_format=json`), then apply pass 2 with `measured_*` + `linear=true` (`sound_fx.py mix` automates this cleanly). One-pass dynamic `loudnorm` drifts ±1.5–2 LU on dynamic mixes.
   - **Destination targets:**
     - Web / YouTube / Reels / TikTok / Shorts: **−14 LUFS integrated, ≤ −1.0 dBTP**
     - Podcast / long-form narration: **−16 LUFS integrated, ≤ −1.0 dBTP**
     - Broadcast: **−23 LUFS (EBU R128) or −24 LKFS (ATSC A/85), ≤ −2.0 dBTP**
5. **Verify in dB, not just by ear:** Run `check_cut.py --deep --peak -1 --lufs -14` on the **exported** file to catch LUFS drift, true-peak overshoots, AAC priming sync slips, RMS dead-air lulls and butt-splice clicks. Audition on headphones, mono and small speakers (checking bass translation and low-volume speech intelligibility). Do not claim music clearance from file possession.
