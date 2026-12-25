---
name: photo-storytelling
description: Places photos into the story, protects their main subject, chooses a full-screen framing only when nothing essential disappears, otherwise the whole photo on a subtle background; gentle zoom/pan.
---
# photo-storytelling
## Procedure (implemented: studio/aspect.py photo_fit, render)
1. Few photos and only strong ones; chronologically at their place in the video.
2. Mark the main subject in video-vision: `subject_box` [x0,y0,x1,y1] (0–1). `photo_fit` chooses:
   - `fit: cover` + `crop_x/crop_y` only when the subject (+3 % margin, also at the end of the zoom) fits and the
     crop does not exceed the format limit (16:9 40 %, 1:1 50 %, 9:16 70 %);
   - otherwise `fit: blur` with `bg: blur_dark` (default, subtle), `blur`, `neutral` (dark gray) or `black`.
   Without `subject_box` there is never any cropping. Review reports `photo_subject_cropped` (P2) and
   `photo_subject_unknown`.
3. Motion: `zoom` 0.03–0.06, optionally `zoom_base` + `pan_x/pan_y` (−1…1, panning only within the zoom margin –
   never reveals the edge); subpixel, without pulsing. No artificial motion of objects, no generative edits.
4. Portrait-orientation photos in 16:9: blur/pad; in 9:16 often cover with the subject.
