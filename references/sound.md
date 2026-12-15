# Edit by ear, verify against the recording

## Separate the clocks

- Work in source timestamps. Keep original sample rate, channel layout, timecode and any start offset in the conform notes. Decode a working copy at a consistent rate, often 48 kHz. Verify VFR phone material against real timestamps when conforming to a fixed timeline. Drop-frame timecode changes how time is labeled.
- Align external dialogue with a slate, impact or common scratch audio. Compare at the head, middle and tail. In the sync tool a positive lag means the second recording is late. Advance it by that amount. A consistent slope indicates clock drift. A step suggests a cut or dropout. Low confidence, a repeated chorus or different microphones demand an independent landmark.
- For a late clock that gains d seconds over T seconds, try a duration multiplier T/(T+d) on that continuous section. Use pitch-preserving stretch for dialogue. Recheck mouth closures and consonants at both ends. Never stretch across a missing section.
- Check audio start offsets after muxing. AAC priming, a mismatched time base and a one-frame conform error can each shift a correct mix. Compare exported mix against its reference, then inspect actual mouth movement separately.

## Map the real song

1. Listen at speed. Mark pickup, first downbeat, sections, drum fill, vocal entrance, breaths, quiet break, count, chorus and last decay. Record both **source** time and **edited timeline** time when rearranging. Identify a strong recurring sound and the exception to it.
2. Use spectral peaks for possible accents. Count by hand over several bars, check half and double tempo. Anchor a verified beat in each section. For variable tempo or swung phrasing, mark the performed notes. Test by clapping to playback.
3. Calculate each event from absolute time. For a fixed section at B BPM, t = anchor + beat × 60 / B. Quantize once to the nearest display frame using the rational frame rate. Keep sound at sample precision. Avoid repeated addition of rounded frames. If events collide, simplify or use different subdivisions.
4. On sung responses, place the empty setup before the first syllable. Mark the start of each audible vowel individually. Let one prop or physically linked unit arrive on each chosen note. An anticipatory move may start earlier. Land the first readable state on the accent. Watch it at final speed.
5. Cut music at compatible phrase boundaries. Line up bass phase and rhythm, carry the tail under the join, crossfade off the attack and protect the downbeat. Check for double kicks, lyric fragments, abrupt ambience and impossible breaths. If a long phrase must go, preview the join by ear before committing picture.

## Give the track depth

Preserve the performance. Choose the cleaner mic, remove distractions with conservative filtering, reduce sibilance or rumble only where audible and use clip gain before compression. Listen for watery denoising and voice pumping. Automate the music under speech. Recover its presence in a natural gap. Keep music, sync, ambience and effects on separate lanes where possible.

Design the sound of the actual material. A plate has a small ceramic transient followed by a quieter room response. A cloth barely makes a sound. A rotor slows in pitch with the picture while the room continues. A moving camera alone usually needs no whoosh. Use location reflections, distance, gentle perspective panning and silence to make one main accent stand out.

Mix to the destination spec. Compare references at matched loudness. With no brief, a starting web audition around −14 LUFS integrated with a true peak below −1 dBTP is a working choice. Preserve dynamics and use more headroom if the encoded version overshoots. Check mono compatibility, phase, bass on small speakers, speech at low level, channel routing and the last tail. Measure the exported audio, including after any editor import. Do not claim music clearance from possession of a track.
