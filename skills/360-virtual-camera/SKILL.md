---
name: 360-virtual-camera
description: Designs and verifies the virtual camera move in a 360° clip over time: motivated turn, smooth ease-in/ease-out, angular velocity, hold on the target, horizon, FOV according to aspect ratio, occlusion and distortion of persons.
---
# 360-virtual-camera
## Principle
A move is not mandatory – a static composition is often the best. A move only when motivated (a person points, the
path turns, reveal of a view) and only where the mount allows it.

## Tools (implemented, studio/camera.py)
- `{CLI} plan-camera <project> --start "yaw,pitch,hfov" --target "yaw,pitch,hfov" --duration <s> [--available <s>]`
  Angles may also be negative; you can write `--start -125,33,118` as well as `--start="-125,33,118"` (since 0.2.2; also applies to `--target` and `stills --views`).
  → keyframes with a hold at the start, the move (ease `smoother` = zero velocity and zero acceleration at the ends) and
  a hold on the target; it computes the move duration from the profile limits. When it does not fit: it recommends a longer shot (if the
  source allows it) or a static view – it never silently speeds up. `--reveal` = reveal of the landscape (tilt up ≤ 12°).
- `refine_target` shifts the target (±20° yaw, max +8° pitch, slightly narrower FOV) away from occluded sectors / the sun.
- `{CLI} review` measures every move over time: peak velocity and acceleration in frame widths/s (independent of FOV
  and of aspect ratio), hold at the start/end, stop-and-go, number of moves per minute, tilt (roll), pitch in landscape,
  natural hfov for the class and format, occlusion of the target composition, distortion of a person near the edge (> 38° from center).
  A slow drift (≤ 0.15 widths/s) is not evaluated as a move with holds.
- The limits are in the activity profile (`studio/profiles/activities.json`, `camera`); for a project they can be overridden in
  `project.json → profile_overrides`. They are comfort recommendations (P2), not a ban: in practice users have approved even faster
  turns; individual tolerance is stated in the user profile (`{CLI} profile show` → `camera`).
- Verification on the render: `rendered_activity` / `activity_smoothness` (change of the image over time, peaks) and dense
  frames every 0.25 s – static frames are not enough.

## Rules
1. Keyframes `{t_s, yaw, pitch, roll, hfov, ease?, yaw_path?, arc_pitch?}`, time relative to the clip; yaw by the shortest path across ±180°.
2. FFmpeg v360 accumulates rotations → the render uses reset_rot=1. Animation costs ~3–12 s of computation per 1 s.
3. Person from a close mount: pitch +25…+36, hfov 110–120 (16:9) – the whole helmet in the frame; verify both ends.
   0.3.3: tilting the camera toward a person (even pitch 40–45 with a low mount) is not considered an "up" view by review
   when the person (`subject` or a track) is in the framing; therefore do not expect `look_dir_measured` for such a shot.
4. After the render check the first and the last frame and the dense sequence of the move (occlusion by a hand/brake lever, sun).
5. The view direction is chosen by the content, not by habit (0.3.1): a side view of the dominant motif (valley, rock face, river,
   a view back along the road already traveled) tends to be stronger than yet another forward view of the road. Do not force it – decide
   according to `views_considered` (360-scene-explorer) and sequential diversity (shot-diversity).

## Temporal check and person tracking (0.3.0, studio/tracks.py)
- With tracks (`tracks`), review samples the whole shot every 0.25 s in source time `src_in + t` and in the ASPECT RATIO of the timeline:
  `subject_leaves_frame` / `subject_cut_by_edge` (P2), `subject_drifts_to_edge` (P3), `head_cut` (P2, top of the head above
  the upper edge), `group_does_not_fit` (P2), `subject_dominates` (P3, back/backpack fills the image),
  `occluded_during_shot`, `transit_through_body` (P2, turn across the body/hand/bag), `avoid_in_frame`,
  `subject_unknown` / `subject_uncertain` (P3 – a position outside the keys, a gap > max_gap_s or low confidence is never
  estimated). Without tracks the 0.2.x checks apply unchanged (backward compatibility).
- A deliberate turn from a person to a view (net angle > ½ hfov) is a transition: the motif is evaluated only while the
  camera rests on it; its leaving the image is the point of the shot.
- Gentle tracking (`tracks.plan_follow`): first a static view that holds the person for the whole shot (`compose_static`);
  tracking only when static is not enough – dead zone, smoothing ~1.5 s, ONE smooth pan, profile limits.
  A person walking back and forth or a pan beyond the limits = rejected (static compromise / another segment / another shot).
  Never a nervous camera.
- Transit through the body: `arc_pitch` on the target keyframe raises the view along an arc above the body during a single move
  (without stopping); the compromise = more sky (T01: a 30° arc removed the hand and the bag, but swept across the sky with the
  sun) → often a cut is better than a turn.
