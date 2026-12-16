# Build an emotionally true story the footage can support

## 1. Understand the whole first — 1-by-1 order, house-wise flow & genuine emotion (`scripts/sequence.py`)

Never grab clips randomly, shuffle rooms for variety, or chop footage mechanically to a beat grid without feeling what the material actually says. An edit only feels human when the viewer **always knows where they are**, moves smoothly **1 by 1** with zero disorienting weirdness, and **genuinely feels an emotional arc** build and land.

### Step 1: Catalog every single clip 1-by-1 before choosing anything

```sh
python scripts/sequence.py catalog /path/to/source-folders --recursive --mode house-tour --out catalog-dir
```

Use the source tree only. Keep exports, references and proxies separate. Compare the count and paths against the original inventory, including camera subfolders, unsupported formats and unreadable files. Follow every path in `catalog.json → contact_sheets`. The singular key points to page one. The default samples near 15%, 50% and 85% leave both ends and most of the motion unseen. A short middle motion estimate cannot rule out a bumped entrance, a focus hunt or the best gesture near the end.

1. **Screen first, choose second.** Inspect every take in order. Listen to all dialogue and the supplied score through the ending. Group alternatives by room, action or line. Expand ambiguous, long, multi-action or near-duplicate clips to full playback. If the user asks for all footage watched in full, give every clip that treatment and state any gaps.
2. **Compare like with like.** Play plausible alternatives at normal speed through the action and both joins. Inspect real focus on the face or detail at delivery size, usable lead-in and exit, motion axis, foreground parallax, window exposure, sound and the emotional read. Save the best interval and a fallback when available. Prefer a clean entrance and a convincing landing over a dramatic middle frame. Record one concrete reason the winner serves the adjacent shots better.
3. **Keep the evidence.** Copy `plan.template.json` to a working plan. Retain one `reviews` row per catalog ID, including rejects. A sample-only rejection needs a visible reason. Every chosen shot needs a source interval reviewed in motion plus its real edit handles where available. Record skips in `unused_clips` with a reason and preserve the catalog IDs for same-named camera files.

```json
{
  "reviews": [
    {"clip_index": 1, "coverage": "ranges", "ranges_s": [[1.0, 6.5]], "observation": "Hinge visible through the push, settles before the turn."},
    {"clip_index": 2, "coverage": "samples", "ranges_s": [], "observation": "The porch post obscures the doorway in all three views."},
    {"clip_index": 3, "coverage": "full", "ranges_s": [], "observation": "Cleanest delivery of the last line, with a usable pause."}
  ]
}
```

Use ascending source seconds in each half-open interval even for reverse moves. `full` means the entire clip was actually played. Keep `pending` until reviewed. The audit checks the written observations and interval coverage. It cannot witness playback, judge the quality of a take or check a file that was never inventoried. Give separate counts when asked how much was watched.

### Step 2: Walk 1-by-1 — house-wise (spatial) or clip-wise (chronological)

- **House-wise / space-wise progression (`mode: "house-tour"`):** Guide the viewer the way a real person actually arrives at and walks through the place — never teleporting randomly between rooms:
  1. **Arrival (`exterior`)** — approach, curb, street light, architecture, the feeling of arriving.
  2. **Threshold (`entry`)** — front door, foyer, stepping inside from outdoor light to interior warmth.
  3. **Public heart (`living`, `dining`, `kitchen`)** — where people gather; establish the room wide, hold a lived-in sensory detail (light on a table, warm wood, morning coffee), then exit cleanly along the room's natural flow.
  4. **Connecting passage (`hallway`, stairs, doorway)** — earn major spatial moves so the viewer never wonders how they got upstairs or across the house.
  5. **Private sanctuary (`bedroom`, `bath`, study)** — slow the cadence slightly; let calm, softness and quiet light register.
  6. **Expansion & exhale (`outdoor`, patio, twilight, `aerial`)** — widen back out into evening warmth, garden air or a final lingering view that leaves a feeling behind.
- **Finish each room before moving on:** Group clips from the same room together (`wide establish → medium/detail → clean exit`) rather than scattering one room across three disconnected parts of the cut. Never revisit an already-left room unless it is a rare, explicit **story callback** (`callback: true` + `callback_reason`, e.g. returning to the morning table now glowing at dusk — strictly capped).
- **Clip-wise / chronological progression (`mode: "chronological"` / `"narrative"`):** Follow natural capture and causal order (`#01 → #02 → #03…`) so time, effort, weather and emotion accumulate honestly. Every shot must answer: *"Where are we right now, what did the viewer just feel, and why does THIS exact next clip belong right after it?"*

### Step 3: Zero weirdness — protect human immersion

Weirdness breaks emotion instantly. Before adding a single effect, audit and eliminate every unnatural jar:
- **No spatial teleportation:** Never imply two distant, unrelated rooms share a doorway or jump straight from an exterior approach to a bathroom without a bridge.
- **No lighting or mood whiplash mid-room:** Do not cut abruptly between bright noon light and dark twilight (or warm gold and cold blue) inside the same room unless it is an explicit, motivated day-to-night beat (`lighting_change_reason`).
- **No opposing motion ping-pong:** Do not butt a left pan directly into a right pan (or push-in into pull-out) without a doorway bridge, motivated stillness or visual cause.
- **No forced gimmicks on emotional scenes:** Keep straight cuts, natural camera glides and gentle sound bridges as the backbone of tours and stories. Never slap flashy whips, glitches, split-screens, mirrored-border warps or toy-like fake graphics onto calm, heartfelt rooms.

### Step 4: Edit for genuine emotion, not mechanical checklists

1. **Name the overall feeling first:** Write `overall_emotion` in plain human language (e.g. *"Quiet curiosity on arrival opening into the warmth of a lived-in home, settling into golden evening peace"*). Every cut must serve that feeling.
2. **Shape an emotional arc, not one flat mood:** Move intentionally across phases — `arrival` → `curiosity` → `warmth` → `breath` → `momentum` / `wonder` → `payoff` → `exhale`.
3. **Let emotional shots breathe:** Protect `>= 1.8 s` on breathing/emotional beats (`arrival`, `warmth`, `breath`, `wonder`, `payoff`, `exhale`) in tours and narrative films (and `>= 1.2 s` on stillness/exhale beats even in fast montages). Vary shot lengths with the music's **emotional phrasing** (quiet verses, vocal lifts, breaths, silence, chorus swell, natural decay) — never chop 5+ shots into identical mechanical durations.
4. **Audit before assembling:**
   ```sh
   python scripts/sequence.py audit plan.json --strict --require-review
   ```
   Fix every `FAIL` (missing overall emotion, random clip order, room backtracking/revisit, duplicate source spans, excessive callbacks) and resolve `REVIEW` flags (unaccounted catalog clips, abrupt skipped rooms, lighting whiplash, motion ping-pong, rushed emotional holds, robotic uniform cut lengths, unmotivated flashy transitions) before building the rough cut.
5. **The Human Feel Test:** Watch the rough cut start to finish with zero graphs or HUDs on screen. Ask honestly: *(1) Did I always know where I was? (2) Did every clip lead 1-by-1 without any weird jump? (3) Did I genuinely feel something build and stay with me at the end?*

---

## 2. The paper cut

In work notes, compress the brief into a promise, a question and a final image. For each candidate use columns for source in/out with handles, purpose, focal point, incoming and outgoing movement, audio lead, and reason to cut. Include a quiet option and one wildcard. A wildcard earns its place by revealing information, changing the stakes or releasing tension. Reverse a process, interrupt a repeated pattern, change scale or pay off an earlier detail. Select from the material. Avoid random effects chosen by a dice roll.

| Form | Opening question | Escalation | Payoff |
| --- | --- | --- | --- |
| Home tour | What would mornings here feel like? | A front door opens into lived-in details, then the view widens | Two cups recall the morning, or evening lights show someone coming home |
| Short ad / Reel | What frustration or bold claim grabs attention in 1.5s? | Movement within first 15 frames; show the effort, then the actual mechanism | The result works in one uninterrupted proof shot + calm CTA |
| Interview or documentary | What might this person lose? | Let the voice set stakes. Alternate evidence, contradiction and reaction | Hold the consequence or an unresolved look. Preserve factual chronology and meaning |
| Vlog / Talking-head | Why care right now? | Clean transcript arc, alternating visual states, B-roll proof on claims | Emotional or practical resolution + reprise of opening question |
| Event or travel | Who are we following? | Return to the person between wide context and sensory details | Reprise the opening gesture or sound with a changed meaning |
| Music or sport | What motion defines the performance? | Build a repeated action, break it with a pause and let effort read | Land on a real contact, breath, expression or crowd response |
| Tutorial | What will change on screen? | Demonstrate the hard decision at legible speed. Compress repetition | Show the result and a way to check it |

If a host introduces a property, keep a strong single angle with both entrance and presenter legible. Save a tighter view for sharp coverage. Let the host's question carry into evidence of the answer. Three poor crops in a split screen weaken the composition. Establish geography before compressing a walkthrough. Do not imply two distant rooms are adjacent.

## Talking-head, vlog & transcript pacing (`scripts/cut_plan.py`)

A pure volume-based silence cut (`silencedetect` alone) chops recordings into hundreds of jarring jump cuts and still misses breathy `−28..−36 dB` lulls. Combine **word-level timestamps** (local `whisper.cpp` / `faster-whisper`) with **dual silence + RMS-envelope** refinement:

1. **Pick the cleanest take first:** Speakers repeat lines until one lands. Default to the **last complete clean take** unless an earlier take has clearly stronger energy or eye contact. Flag false starts and retakes before tightening pauses.
2. **Protect word edges:** Pad spoken cuts **−0.08 s before** the first word and **+0.12 s after** the last word, refined to the nearest silence edge so soft consonants (`s`, `t`, `p`) never clip. Give scene/clip edges extra room (`0.35–0.60 s` lead-in/tail) — check frames so you stop before the speaker reaches for the camera.
3. **Choose a pause budget by format** (split kept air **40% before / 60% after** the cut so each thought lands before the next breath):

| Format (`--preset`) | Shorten pauses longer than (`max_pause`) | Keep (`pause_keep`) | Feel |
| --- | --- | --- | --- |
| `reel` (TikTok/Shorts/Ads) | `0.35 s` | `0.14 s` | Fast, punchy, zero dead air |
| `tutorial` (Class/Demo) | `0.50 s` | `0.30 s` | Crisp, legible, zero popping |
| `vlog` (Personal/YouTube) | `1.00 s` | `0.60 s` | Natural breathing room |
| `doc` (Interview/Story) | `1.40 s` | `0.85 s` | Emotional weight & subtext |

4. **Jump-cut punch-in grammar:**
   - Alternate **100% / 107.5%** (or up to **1.3×–1.6×** when cutting from 4K into 1080p) on consecutive jump cuts *within the same camera angle* so the edit reads as an intentional angle shift rather than a glitch.
   - Always reset to **100%** on a new scene or returning from B-roll.
   - Reserve **115%+ punch-ins** for a single punchline sentence — split cleanly at its first word AND right after its last word so the punch-in never lingers accidentally.
5. **Remap downstream timelines automatically:** Whenever you tighten an EDL (`cut_plan.py --out-words`), remap word timestamps, captions, graphic beats and SFX cues through the exact same EDL so nothing drifts out of sync.
6. **Hook variations:** When testing multiple hooks on one approved body, lock and loudness-match the body first, swap only the opening 1.5–4 s hook (with identical color/loudness), and name variants explicitly by hook slug.

## Repair a visible cut

Scrub roughly half a second on either side. Track where the eye lands, where a subject looks, which side of the action axis the camera occupies, frame scale and the speed of features crossing the screen. Compare the last four frames with the first four (`scripts/seams.py`). Check room tone and transient placement separately.

| Symptom | First repair | Test |
| --- | --- | --- |
| A gimbal lunges or changes direction just at the seam | Trim the settling tail or backstep. Cut inside matching travel. Choose a different take before increasing crop | Watch the horizon and doorposts at real speed |
| Two similar angles jump | Change angle or size clearly (e.g. 107.5%+ punch-in). Cut through the hand, step or doorway on the same phase of movement | Play a loop. No repeated footfall or missing contact |
| Viewer has to search after a cut | Reframe to carry the subject to the same screen region. Use an eyeline, a reaction or a neutral wide to cross an axis | Pause just after the cut and identify the subject instantly |
| Two pushes meet with different speeds | Match screen displacement per frame near the seam (see [motion](motion.md) Vector Law). Ease the retime upstream, keeping motion blur plausible. Restabilize source before interpolation | Track a shared edge. It should not stall, bounce or double |
| Interior to bright exterior flashes | Protect the outside detail. Transition exposure over the real doorway occlusion or move to a motivated insert | Inspect individual channels for clipped walls and sky |
| Dialogue feels chopped | Keep the thought intact. Start the next voice under the current picture (J-cut) or carry the current voice over a reaction (L-cut). Bridge ambience and add 15–25 ms splice fades | Listen with no picture for changed meaning, doubled syllables, clicks or dead air |
| Transitions feel generic | Try the straight cut first. Use a real edge crossing lens, action match, shape rhyme, velocity-matched Cut-the-Curve (`fx.py transition`) or matched sound when it improves the reading | Show a clean version beside the effect version |

## Rhythm

One useful comparison came from a room tour. In one cut a bright opening traveled right about a quarter of the short edge per second. The incoming room barely drifted left. Try cutting before the outgoing surge or use a doorway to hide the change. A later transition pushed through a picture into a drone shot. The scene changed radically, but screen travel pointed within two degrees of the new direction and brightness barely moved. Preserve that handoff. These measurements describe two examples. A conversation may call for deliberate stillness or opposed eyelines.

Vary density by phrase. A run of small changes reads best after a stable setup and before time to inspect the result. Count **internal visual builds** (caption changes, zoom punches, prop reveals, UI highlights) alongside hard cuts — a cut, a prop change and a loud accent compete if all land together. Pick one primary event. Schedule a **0.3–0.75 s stillness-before-climax** hold right before the biggest reveal so the hit registers. Let the chorus reveal more space or a consequence. On a quiet piece, the payoff can be an unbroken look. For a looping reel, test last-to-first image and sound together. For a stand-alone ending, leave a clean decay and enough time to read the final message.

When revising, distinguish broken continuity from effective contrast. Keep the favorite moments with their approach and release. Work on the weakest transition first and compare one alternate in context.

## Fresh ideas without losing the thread

Identify the repeated pattern in this specific material. Write down what the audience will expect on the third repetition. Try three versions of that moment in the working cut:

1. **Withhold.** Let the audience hear an expected impact over a face, then reveal the result. For a performance, keep a breath where a drum would normally land.
2. **Change the cause.** A movement initiated in one scene completes an action elsewhere. A hand shuts a notebook and the lid of a suitcase lands in the same screen position. Use a sound bridge and keep light direction coherent.
3. **Change the meaning.** Return to the empty seat from the opening. This time someone sits down, the room tone changes, and the shot holds. In a making-of film, match the sketch with the working object.

Keep the version that clarifies the promise and rewards attention. Protect factual order in evidence-based work. Save one promising unused idea in private notes with the footage it would need. Avoid repeating a previous trick by default.
