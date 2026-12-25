---
name: shot-diversity
description: Selects diverse, connecting shots without fixed quotas, watches for similar neighboring compositions and repeated motifs.
---
# shot-diversity
## Procedure
1. Neighboring shots should not have the same clip + a similar direction, the same specific motif, or the same
   moment from a different angle without a reason (review: `similar_neighbours`).
2. A specific motif (tunnel, bridge, cross…) at most `motif_max_repeats`× (default 2) per `motif_window_s` (60 s);
   a leitmotif (the goal of the trip) may appear more often, but not in neighboring shots of the same type.
3. No class quotas – the shares from `validate`/`review` are only information; availability of material and the
   story take precedence.
4. Diversity over time (0.3.1): neighbors and classes are not enough. Review compares visual formulas (`look`:
   view direction, foreground, main subject, depth – the actual framing in the target aspect ratio) in a sliding
   window of 15–30 s (`sequence_monotony`, P2, segments are merged). A new motif name is NOT a new scene –
   "gallery, peaks, valley, tunnel" with the same forward view of asphalt with guardrails and mountains behind is
   one image (T03 28–64 s).
5. Resolve a monotonous segment by swapping the scene, by another existing view (side, back, up, down –
   360-scene-explorer) or by a different order; not by shortening and stretching shots or by renaming. Pixel
   similarity is only a supplement.
