# Rebuilding after a rejected edit

Use this for a fresh creative pass. For a requested correction to an approved cut, keep its timing, tone and successful decisions unless the correction requires a change.

## Before the first cut

1. Separate the user's actual feedback, the editor's diagnosis and unverified ideas. Identify the preferred film and the rejected version. Keep each as evidence with a distinct role. A rejected timeline is useful for finding repeated decisions.
2. Listen to the original takes and the score separately. Note the best complete phrases, breaths, turn in the song, clean landing, and whether any line needs its original lip sync. Write a one-sentence question that a viewer could answer from the pictures. Specify the frame or action that answers it.
3. Sketch two genuinely different openings and a different order or musical entry for the middle. Compare on first-image clarity, anticipation, geographic continuity, host energy and payoff. A change in font or speed alone leaves the same idea intact. Keep an earlier decision when losing it would damage the performance or the brief.
4. Watch the relevant moments of each reference. Capture an observation, underlying purpose, corresponding source take and reason to omit a trick if it cannot be supported. Use the current film's cue timings. Keep property facts, reference assets and client footage separate.

## Check what changed

Run `python scripts/revision.py old.json new.json --fps 30000/1001` for two plans from the same shoot. Each ordered shot needs `source`, `in_s`, `out_s` in ascending source seconds, and contiguous half-open output frames `start`, `stop` from zero. Supply `timeline_fps` on each plan or a common rate on the command line. Use consistent absolute paths or paths relative to each plan. Optional `graphic_family` identifies a repeated treatment on adjacent shots.

Review the longest repeated run, inherited cut times and source overlap together. Source overlap measures selected source seconds before retiming, including repeated uses. Reusing a strong line, verified view or required ending is reasonable. When the same passage has the same timing, ask what improved in the actual viewer experience. Do not optimize for low reuse, move cuts a frame to hide matches or give up a better take to increase variety. The report cannot judge craft.

## Before delivery

- Compare the same narrative jobs side by side with the prior favorite and references, at comparable size and loudness. Review the hook, a complete interior move, the most important reveal and the last sound. Record one specific observable gain and one remaining risk by time. With no access to the preferred cut, name the missing comparison.
- Play the sequence with lettering hidden. Are the key images clear in their own right? Restore the graphics. Retain captions needed for accessibility. Seek a meaningful reason for each display title, such as showing a relationship, scale or identity. If nearby shots all receive the same emphasis, the viewer may miss the real peak.
- Listen without pictures. Preserve phrase endings, intentional space, change of energy and resolving decay. Check the most complex beat with sound and then muted. A transient can disguise a bad join. A moving overlay can disguise a stationary background.
- For deliberate accelerations mark exact ranges in the plan before measuring stability. For every held title keep the intended coordinate system through export. If a measurement fails, fix the cause or disclose the unverified interval. Keep the matched clean reference through the final revision.
- A valid export, an editable handoff and a creative comparison are separate outcomes. Report what was actually seen, heard and measured. Only the user can endorse the new benchmark.
