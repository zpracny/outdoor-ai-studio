---
name: outdoor-shot-scoring
description: Adaptively scores shots (aesthetics, story, composition, environment, technique, naturalness of motion, originality, continuity) with evidence and confidence; penalizes distractors only when they dominate without reason.
---
# outdoor-shot-scoring
## Procedure (implemented: studio/scoring.py, `{CLI} review`)
1. Components and weights: aesthetics 20, story 15, composition 15, environment 15, technique 10, motion 10,
   originality 10, continuity 5. Aesthetic components only from `annotations.json` (visual check); missing =
   `confidence: none`, the score is computed only from the available components and `coverage` admits it. Without a
   single visual component the score is `None` (`unscored`, review P3 `clip_unannotated`) – measured components
   alone do not assess the image. `visual_coverage` and `reliability` (none/low/medium/high) tell how much to trust
   the score; when comparing candidates, `scoring.rank_shots` ranks unscored ones last and poorly covered ones after
   well-covered ones (since 0.2.2).
2. Distractors (`distractors`: route_surface, mount, hand, railing, building, people, vehicle, flare,
   stitch_seam): penalty only above the activity profile's tolerance, outside classes where the element is natural
   (asphalt in a route shot, hands in a person shot, buildings in a city, people on a family trip), and not when it
   has the role subject/context/leading_line. Occlusion of the main subject is always penalized.
3. Camera move: measured findings from 360-virtual-camera lower the "motion" component.
4. Originality/continuity: repeated motif and similar neighboring shot (same clip + similar direction, same motif,
   image correlation from `--video`).
5. Speed ≠ attractiveness; a calm landscape is not excluded because of little motion.
6. Foreground (0.3.0, contextual): track `role: foreground` with `surface` and `value` from the visual assessment –
   depth (supports perspective, leads into depth) ≤ 55 % of the frame, story (story value) ≤ 45 %, neutral ≤ 30 %,
   clutter ≤ 15 %; above the limit `foreground_dominant` (P3, P2 at 15 points higher or clutter). No fixed ban on
   asphalt, snow, grass… – what decides is whether the foreground helps the space/story or needlessly suppresses
   the main subject (T01 road/gravel, T02 snowfield). Without an annotation only P3 `foreground_unverified`
   (view > 55 % below the horizon) in projects with temporal annotations.
