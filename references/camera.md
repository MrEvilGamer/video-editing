# Preserve the camera, repair the image

## Diagnose before smoothing

Inspect native cadence at 100% on the original. Check shutter smear, rolling shutter, low-light noise, dropped frames, focus, exposure steps and compression. Find the best clean segment. Cut away a footfall, autofocus search, tripod bump or operator reversal before processing. A longer clip can be worse.

| Observation | Approach | Reject the result if |
| --- | --- | --- |
| Clean intentional move with small vibration | Track stable background across the frame. Smooth the camera path over a short time window. Preserve the pan, push and roll the operator intended | Edges pulse or travel lags at the endpoints |
| Handheld dialogue | Favor a small similarity or translation correction. Exclude the moving person, hands and reflections | Face or horizon floats unnaturally |
| Architecture, moving doorway or foreground rails | Hold verticals. Track the background and near plane separately for compositing. Prefer rigid transforms over mesh correction for the camera | A mullion bows, a column breathes or the far wall slides |
| Rolling shutter or strongly uneven parallax | Use a tested sensor correction or another take. Reduce strength, split at an occlusion or reframe | A rubbery edge survives a full-speed loop |
| A genuinely locked shot | Only lock if the subject and background permit it. Check head and tail for drift | A jump occurs after a tracking loss |

Estimate a path per **continuous shot**. Check inlier coverage across quadrants and inspect bad fits. Ignore water, moving blades, foliage and animated text as tracking targets. Smooth the path, then apply only the difference. Compare a light and medium pass in motion. Evaluate peak crop over the whole move. Use one consistent framing reserve or a deliberate eased reframe. Avoid changing zoom every frame to chase borders. If blank pixels or excessive crop remain, trim or reshoot. Report crop and compare the same interval before and after. Low motion alone does not prove a shot is better.

For retiming, stabilize in source space, then map source timestamps to output time. Place acceleration in travel and release at the important detail. Use real high-frame-rate frames first. Test optical flow against normal sampling around fast limbs, fences, glass, fine spokes and occlusion. Reject invented anatomy, doubled hands, jumping rails and smeared lettering. Avoid stacking smoothing in camera, editor and export.

## Color and finishing order

Identify the source transform from camera and metadata, including log, range, primaries, transfer, orientation and actual exposure. Keep high-bit-depth or HDR in a managed pipeline. Apply input normalization only once. Keep originals available through final conform. Balance exposure, white balance and black levels before building a look. Match adjacent shots using scopes and meaningful shared neutrals. Match drone and interior cameras separately.

Preserve skin, white fabric detail, real wall paint, sky, stainless steel and timber. Neutral walls can carry warm practical light. Compare stills at the same exposure and watch for auto-white-balance stepping and clipped individual channels. Match props in scene light before the shared final look. Composite light in an appropriate working space. Deliver the intended display transform once and tag the exported file to match the actual pixels.

## Upscale only with a purpose

Check the tightest crop in **source pixels**. Compare a better take, a wider crop and an upscale at the same displayed size. A distant backlit face with little original detail should get a shorter wide and a true close-up. Avoid fabricating features, changing identity or making a property sign legible by guessing it.

Denoise only where necessary. Track multiple frames only when registration survives motion and occlusion. Compare a conventional high-quality resize against any learned super-resolution at 100% and normal speed. Inspect lashes, leaves, wall grain, type, repeating tiles and edges for plastic texture, halos, shimmer or crawl. Render type and vector work at delivery resolution. Add restrained sharpening and matched grain once, then inspect the encoded result. Keep the native version if it looks truer. A larger file cannot restore absent information.
