---
name: video-editing
description: Plan, cut, revise and finish story-led video from footage, dialogue and music. Use for film, property tours, reels, ads, interviews, documentary, event, tutorial and performance edits, including seamless transitions, camera stabilization, audio and beat sync, color, upscaling, tracked VFX and DaVinci Resolve handoff. Also use to review a cut or capture editing feedback. Skip unrelated software advice and simple file conversions.
---

# Video editing

Follow the current brief. If asked for an edit, make and verify the edit. If asked for critique, planning or a skill, stay at that scope. Preserve originals and approved versions. Use a fresh version for each revision. For an explicitly named editor, work in it when available and verify the actual project.

## Start with the audience

1. From this skill directory run `python scripts/ledger.py show` for the private [project history](references/review.md) when available. Filter by project if needed. Compare with the closest **user-approved** film. A more recent draft can be a useful negative example. Keep project facts, personal preferences and experiments separate.
2. Watch the selected takes through their tails. Listen to the actual recording, including silence, breaths, pickups and the ending. Identify sync sound, clean handles, reversals, bad focus, alternate angles and material that can motivate a transition. Probe original frame times, orientation, audio rate and color tags. Keep local media local unless sharing is requested.
3. Write one sentence in working notes about who or what changes, why it matters and what final image will prove it. Pick a visual or sonic detail unique to this footage. Decide what to withhold until the payoff. If it is a tutorial, the change might be the viewer understanding one operation.
4. Build a short sequence without decorative effects. Every cut should answer a question, show new evidence, move the eye, convey a reaction or make time pass. Test the story muted and the argument with eyes closed. Preserve a longer hold wherever feeling, comprehension or a face needs it.

## Build from the strongest take

- Use [story and cutting](references/story.md) for the assembly, cut repairs, example shot decisions and varied pacing. Tighten the take before stabilizing. Check in motion on both sides of every seam.
- Use [sound and timing](references/sound.md) for dialogue sync, drift, beat and syllable maps, music surgery, foley and mix. Choose the accent by ear. A tempo estimate cannot identify words. Keep dialogue, music and design separate.
- Use [camera and image](references/camera.md) for shake, retiming, color, texture, sharpening and enlargement. Solve vibration separately from the intended camera move. Compare before and after at full size and in motion. Protect natural detail and honest faces.
- For an unexpected physical event, use [practical effects](references/effects.md). Find a setup, a surprising exception to it and a consequence. Keep the real camera moving through changes. Anchor every added object to a measured surface with contact, light and occlusion. Vary the mechanism across scenes. Skip the trick if it costs trust.
- Once the effect works, remove one embellishment and audition both versions with matched sound levels. Retain the stronger reading, including the simpler one. A new edit should preserve the last success and improve a specific weakness.

## Finish and remember

Read [review and handoff](references/review.md) for the export, Resolve round trip and feedback. Inspect the **encoded file** at normal speed and step through the risky frames. Compare with the approved reference at the same display size and loudness. Fix regressions and retest. Report the delivered file, material choices, simulations, baked effects and any unverified checks. Preserve the project and assets needed for revisions.

When there is new feedback or a verified lesson, save a concise entry with `python scripts/ledger.py add` as shown in the [tool recipes](references/tools.md). Keep project details outside the skill. Update a benchmark only with the user's approval. Never turn the last client's genre, house, song, visual trick or runtime into a universal template.

## Local toolkit

Use [tool recipes](references/tools.md) for exact commands, dependencies and limitations. Use the host editor when its tools produce the better result. The toolkit inspects both sides of cuts, stabilizes a selected shot, maps beats and vocal cues, compares recordings, projects props, calculates isolated stop-and-restart curves, makes a controlled resize proof and tests the export. A report directs inspection. It cannot decide that a shot feels right.
