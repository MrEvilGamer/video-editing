# Motion doctrine, velocity-matched transitions & hybrid graphics

Motion craft is the difference between a sequence that feels like **one continuous physical camera** and a stack of amateur slides. These laws apply identically to real-footage cuts/speed-ramps (`scripts/fx.py`), DaVinci Fusion/After Effects work, and code-driven motion graphics (HyperFrames / Remotion / Three.js / Manim).

---

## 1. The Vector Law (seam continuity)

> **How Shot A exits determines how Shot B enters: same axis, same direction, matched peak velocity, cut mid-motion on both sides.**

1. **Axis:** X stays X, Y stays Y, Z stays Z. Never swap axes across a cut unless motivated by a visible physical collision or chapter break.
2. **Direction & the Z Scale-Sign Rule:** Never mirror vectors across a cut. On the Z axis, direction is the **sign of `d(scale)/dt`**:
   - **Forward Push (`zoom-through`):** Outgoing GROWS (`1.0 → 1.35`) → cut at peak speed → incoming keeps GROWING (`0.72 → 1.0`).
   - **Backward Pull (`inverse-zoom`):** Outgoing SHRINKS (`1.0 → 0.78`) → cut at peak speed → incoming keeps SHRINKING (`1.30 → 1.0`).
   - **Banned amateur mirror:** Shrinking out into a grow-from-small entrance (or pushing forward into an oversized retraction). When entering a Z-seam, hold the incoming shot/card composed — do not fight the wrapper's Z sign with an opposing scale-in animation.
3. **Matched Velocity:** Mirror the easing curves across the seam — exit accelerates on `power4.in` (or `power3.in`), entry decelerates on `power4.out` (or `expo.out`) with matched distance/duration. Never use `.inOut` on either side of a cut (`.inOut` brakes to zero right at the seam, creating a dead beat).
4. **Mid-Motion Phase:** Never let a move settle to rest, pause 4 frames, then cut. Cut AT peak velocity on both sides.

## 2. The Film's Current & causal motion

Pick **one dominant directional current** for the piece (typically LEFT for forward progress or Z-PUSH for diving deeper). Spend non-current vectors only on meaning:

| Vector | Narrative meaning |
| --- | --- |
| **The Current (e.g. LEFT)** | Neutral forward beat — next thought, next room, next step |
| **Upward** | Elevation — conclusion, insight, status rise |
| **Z Forward (`zoom-through`)** | Pushing deeper into the same subject or proof |
| **Z Backward (`inverse-zoom`)** | Arrival / payoff — zooming out to reveal the whole |
| **Hard Straight Cut** | Default workhorse — honest, confident, invisible |

- Never alternate LEFT → RIGHT → LEFT on consecutive seams (ping-pong reads as a mistake). Flipping direction requires a visible physical cause (hand slap, door close, click, recoil, beat drop) or an intentional chapter boundary.
- **No idle wobble:** Ban generic sine-wave floating/breathing/glow-pulsing just to fill dead seconds. Every frame between entry and exit must perform via one of five sustained routes: **staged reveals** (hold facts back until spoken), **camera with intent** (establish → travel → arrive), **sequenced UI/object life**, **physical action arcs**, or **deliberate stillness**.
- **Stillness before climax:** Schedule a **0.30–0.75 s dramatic hold** right before a major payoff or impact. Fast motion → complete stillness → decisive hit reads expensive; nonstop jitter reads amateur.
- **Same-frame ignition:** Reactions (recoil, highlight glow, particle burst, camera shake) start ON the exact impact frame — never 3–5 frames late.

---

## 3. Velocity-matched transition catalog

Use **at most 2–3 transition types** across an entire piece and repeat them cleanly. Straight cuts remain the baseline; spend kinetic transitions on phrase boundaries or energy lifts. On **house tours and emotional stories**, keep straight cuts and natural physical glides as the backbone — never force flashy whips, glitches or zooms onto quiet emotional rooms (weirdness breaks immersion).

| Style (`scripts/fx.py transition`) | Mechanics & physics | Use for |
| --- | --- | --- |
| `zoom-through` | Out `1.0→1.35` (`power3.in`) + radial blur + subtle CA → hard cut → In `0.72→1.0` (`expo.out`); pass `--border-safe` to stay `≥ 1.0` (`1.0→1.44` / `1.34→1.0`) when HUDs, doorways or edges must never reflect | Diving deeper into detail, proof, UI or next scene |
| `inverse-zoom` | Out `1.0→0.78` (`power3.in`) → hard cut → In `1.30→1.0` (`expo.out`); `--border-safe` keeps scale `≥ 1.0` | Payoff reveal, big conclusion, wide arrival |
| `whip-left/right/up/down` | Border-safe `13%` travel with matched `1.0→1.30` scale overhang (`0.15 > 0.13`, zero mirrored edges!) on mirrored ease + true 1D directional blur kernel | Fast spatial/beat handoff riding the film's current |
| `rack-focus` | Optical Gaussian defocus spike + `1.06` lens breathing + peak-blur single-frame swap (max 1× per ~8 s) | Same-location time jump or DSLR state swap |
| `flash-cut` | Photographic exposure bloom spike peaking right on the cut | High-energy montage, paparazzi/music drop |
| `luma-wipe` | Smooth threshold matte driven by incoming luminance | Organic atmospheric transition between dark/bright scenes |
| `rgb-glitch` | Short opposing R/B split + horizontal scan-slice displacement across cut | Tech/cyber/gaming impact beats (spend sparingly) |
| **Portal (`fx.py portal`)** | 4-corner tracked frame-in-frame live video → `power3.in` perspective dive through frame → `expo.out` settle | Hero transition through TV, mirror, window, phone or poster |

**Blur & border-safe discipline:** Scale blur to subject size (~8–10 px on text-scale graphics, ~16–20 px on full-frame video/cards). On real-world footage with architectural edges, doors or game/UI HUDs, never allow translation or zoom-out to expose reflected/doubled borders (`abs(shift) < (scale - 1) * dim / 2`, `scale >= 1.0`, `--border-safe`).

---

## 4. Speed-ramp physics (`scripts/fx.py ramp`)

- **Stabilize in source space BEFORE retiming.** Never speed-ramp shaky footage.
- **Place speed in travel, release on detail:** Accelerate (`3×–8×`) across dead corridors, whip moves, or transitional walking; ease smoothly down (`0.3×–0.5×`) right as the hero subject, expression or action peaks.
- **C¹ continuous speed + real optical shutter blur:** Use `fx.py ramp --shutter 180 --samples 5` (or `360` for dreamy streak ramps). Multi-sample shutter accumulation blends fractional sub-frames across the shutter window so high-speed surges carry realistic motion smear instead of choppy frame skipping.
- **Slam cap:** Limit full-frame camera slams (`fx.py beat --mode slam`) to **≤ 3 per piece**. Use element-level cues, light flashes or clean cuts on ordinary beats so the true drops actually hit.

---

## 5. Hybrid code-driven motion graphics & 3D

When real footage needs sharp animated UI, kinetic typography, data counters, 3D product views, animated maps or mathematical diagrams, pick the right engine and composite cleanly — never force one tool to do everything:

| Engine | Best for | Output & integration |
| --- | --- | --- |
| **Local Python (`stage.py`, `fx.py`, `captions.py`)** | Real-footage tracking, portals, speed ramps, LUTs/halation, behind-subject text, ASS captions | Direct CFR Rec.709 MP4 / tracked proofs |
| **HyperFrames** (HTML + CSS + GSAP) | Launch reels, kinetic typography (`cut-the-curve`, waterfall word cuts), web/UI demos, SVG rigs | Deterministic MP4 or transparent overlays via headless Chrome |
| **Remotion** (React + TS + Three.js) | Data-driven explainers, reusable component kits, 3D maps (Cesium/MapLibre), brand templates | Transparent **ProRes 4444** (`.mov`) or VP9 alpha (`.webm`) dropped on V2+ in Resolve/FFmpeg |
| **Manim** (Python) | Exact equations, technical algorithms, geometric proofs | Transparent PNG/MOV overlays (`-t --format=mov`) |
| **Blender** (`bpy` headless) | True 3D lighting, camera-tracked CG props, glossy product orbits | EXR / ProRes 4444 alpha + shadow-catcher pass |

### Non-negotiable craft rules for motion graphics
1. **Zero linear interpolation** for layout moves — use `spring()` physics or mirrored cubic/power/expo beziers.
2. **Multi-property entrances:** Combine 2–3 properties (e.g. `translateY` + `scale` + `opacity`) and stagger children by **3–6 frames** (shrinking gaps ×0.84 for waterfall word cascades). Exits run faster than entrances (~65–75%).
3. **5-layer stack** for standalone graphics scenes: subtle dynamic background mesh/surface → assets/footage → typography/UI → unifying color grade → micro-grain + vignette.
4. **60 / 30 / 10 one-hero-color rule:** 60% base ground, 30% neutral surface, 10% hero color — hero glow on **at most one element per frame**. Never use generic platform emojis as icons (draw crisp theme-matched SVGs).
5. **Deterministic renders:** Ban `Math.random()` and `Date.now()`; seed all procedural noise/particles from frame/element index so every frame is reproducible.
6. **Check overlays on REAL frames before placing:** Grab the actual underlying footage frame, composite the graphic still plus caption band, and inspect at 1:1 for face cover, line widows (glue punctuation with `nowrap`) and contrast.

---

## 6. Captions: Drop / Rail / Embed & platform safe zones

Classify every spoken phrase before styling captions:

| Tier | What goes here | Visual treatment |
| --- | --- | --- |
| **Drop** | Filler (`um`, `uh`), stutters, false starts | Cut in rough-cut or omitted from captions |
| **Rail** (default) | Ordinary verbatim speech | Clean, readable 2–4 word karaoke/editorial overlay (`captions.py ass`); highlight only active/emphasis words |
| **Embed** (scarce peak) | One headline word per beat/section | Giant bold display word composited **behind the subject** (`captions.py behind`) — **≤ 1 per beat**, never two adjacent, ≥ 70% of each letter visible |

### Platform UI safe zones (9:16 Reels / TikTok / Shorts at 1080×1920)
- **Top keep-out:** `y < 220 px` (~11.5% — camera notch, header, search)
- **Bottom keep-out:** `y > 1470 px` (~23.5% / bottom 450 px — handle, caption, audio pill, progress bar)
- **Right keep-out:** `x > 980 px` below `y = 1155 px` (like/comment/share buttons)
- **Left/right padding:** `≥ 35–60 px`
- Never cover the speaker's face or eyes with rail captions or UI cards. Always fix Whisper mishearings of proper nouns/technical terms before rendering, and strip stray em-dashes from on-screen copy.
