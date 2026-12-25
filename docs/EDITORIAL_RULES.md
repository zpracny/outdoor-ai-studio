# Director rules (general, for all activities)

Specific numbers are not in this text but in the machine profiles: `studio/profiles/activities.json`
(shot lengths, camera limits, distractor tolerances, shares) and `aspects.json` (FOV, photo crops).
The profile is selected by activity (`context`) and by film length and aspect ratio (`pacing`). General lessons
from specific films are in `knowledge/` (anonymized case studies `knowledge/case_studies/`); the taste
of a specific user is in their profile (`profiles/README.md`). Priority: the user's current explicit instructions >
user profile > these general rules > default values; the profile does not change safety and technical rules.

1. Story: strong opening, start, development, genuine climax, natural ending. Do not invent events.
   Opening, climax and ending are assessed SEPARATELY (0.3.0): the climax can be anywhere (it is not the last shot
   nor a fixed percentage of the running time); a calm chronological ending is correct, only a clearly weak or cut-off
   ending is a problem.
2. Diversity without quotas: shot classes (landscape, route, person_front/side/rear, group, detail, event, photo,
   map, architecture) alternate according to the material; review reports runs of the same class, a predominance of
   front-facing person shots, a predominance of map, machine-like rhythm, repeated specific motifs, similar adjacent
   shots and (0.3.1) a section where one visual shot type predominates within a 15–30 s window (`sequence_monotony`).
3. Distractors (road/asphalt, mount, hands, railing, buildings, people, cars, flare, seam) are a problem only when they
   dominate without reason or occlude the main subject; in some classes and activities they are natural.
   Foreground is assessed in context (0.3.0): it supports the perspective / carries the story / is neutral / distracts –
   no surface (asphalt, snow, grass…) is forbidden in itself.
4. 360 camera: movement is not mandatory; only motivated, smooth (ease-in and ease-out), with a hold on the target, with
   a natural horizon and FOV, without occluding the target and without distorting people at the edge. No physically
   impossible perspectives – what the mount allows is stated by `available_views` from the visual check. The length of
   the move is computed by `plan-camera`.
   A moving motif is checked throughout the whole shot (temporal annotations), not only at the ends; tracking of a person
   is only gentle; static composition takes precedence.
5. Photos: protect the main subject; full screen only without losing anything essential, otherwise the whole photo on
   a subtle background. Gentle zoom/pan, no animating of objects in the photo.
6. Maps: supplied animations as a frame (opening, ending), never cropped, legible labels and statistics, without
   invented data.
7. Formats: 16:9, 9:16 and 1:1 are composed separately (aspect-ratio-director), max Full HD. Every shot is
   reassessed in the target format; the vertical film may have a different selection of scenes, lengths and
   perspectives, the original edit is kept where it works.
8. Mark and justify exceptions (a longer exceptional shot, a faster approved turn).
9. Limits are warnings, not a target (0.3.1): meeting a limit by a hair is not quality. Respond to a finding with
   selection, order or a different perspective – not by tweaking shot durations, renaming the motif or shifting the shot
   just past the window. Review reports a narrow pass (`near_limit`, P3). Whatever is to stay, deliberately accept with a
   reason and the alternatives considered (`shots.json → accepted`); an accepted finding remains in the review and the
   report, P0/P1 cannot be accepted.
10. Diversity over time (0.3.1): what is assessed is what the viewer sees in the resulting framing (view direction,
   foreground, main subject, depth), not motif names or classes. A view in the direction of travel is legitimate, but it
   should be a choice: for a 360 shot also explore the other available views (side, back, up, down) – without quotas.
