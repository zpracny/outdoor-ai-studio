---
name: 360-scene-explorer
description: Explores a 360° clip in several directions: direction of travel, protagonist, occluded sectors (mount, hands, body, pole), sun, available perspectives.
---
# 360-scene-explorer
## Procedure
1. From the contact sheets determine for the clip: direction of travel, position of the protagonist, occluded sectors,
   sun/flare and which views physically EXIST (`available_views`). Verify at several times (the mount may rotate slightly).
2. Typical mounts (in general): camera on the handlebar/(handlebar) bag = person only from the front, hands/brake levers
   at the sides; selfie stick = person from the front/side, pole at the bottom; helmet/chest = forward view, person
   almost never. Do NOT INVENT a view the mount does not allow (e.g. from behind with a camera in front of the
   rider) – review reports it as P1.
3. Write the result to `annotations.json → media.<id>` (occluders with `is_subject_body` for the protagonist's body).
   0.3.2: a medium with `projection_warning: resolution_outlier` (lower resolution than the other 360 media in the
   folder) – explore it all around (`stills --ring 6`) before you trust it: an incomplete recording has only one sharp
   sector (T04 780/786). Write blurred sectors as `occluders` / `avoid` according to what you see – not according to
   the experimental `--sectors`.
4. When the protagonist/body/hand moves on the sphere during the clip (camera without a locked direction, walking
   beside the camera), a static sector is not enough: write a temporal track (`tracks`, see video-vision,
   `track-sheet`). Write hands and the bag at the handlebar as separate `occluder` tracks (hand
   `is_subject_body: true`) – review then measures the camera's transit through the body
   (`transit_through_body`, T01 16–20 s).
5. Perspectives (0.3.1): write `travel_yaw` (static scene: `motion: static` + `reference_yaw`, otherwise unknown).
   0.3.3: for a static scene forward/side/back is not measured – write `look.dir` yourself according to the image;
   the vertical direction is measured.
   For a candidate scene go through ALL views the mount physically offers – all around and also up/down when the
   scene calls for it (rock face, tree crowns, river below a bridge): `stills --ring 6 --ring-pitch "0,45,-45"`.
   Write the chosen and the rejected directions to `views_considered`. No quota of side views or of moves: the
   forward view is legitimate, but it should be a choice. Review states the share of forward views and reports
   only undocumented exploration (`alternatives_unexplored`, P3) for a film where > 80 % of the 360 running time
   points forward (T03: 11 of 14 shots).
