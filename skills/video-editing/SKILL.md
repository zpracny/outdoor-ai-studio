---
name: video-editing
description: Renders the preview and the final MP4 from timeline.json from the originals (v360, photos with fill, maps without cropping, audio, loudnorm) in all three aspect ratios.
---
# video-editing
## Procedure
1. `{CLI} validate <project>` → `{CLI} render <project> --profile preview [--timeline timeline_9x16.json]`.
   Another ratio → output `preview_9x16.mp4` / `preview_1x1.mp4`, its own segment cache.
2. Flat video/map: `fit` pad (default) | blur (`bg` blur_dark…) | cover (+crop_x/y; the validator does not allow
   cropping a map).
3. Photos: `fit` blur/cover/pad, `bg`, `zoom`, `zoom_base`, `pan_x/pan_y`.
4. A finished output is not overwritten (`_v2`, `_v3`…). Final 1080p ≈ 3 MB/s. Verify the output with
   video-quality-control.
5. 0.3.2 – every render has a `render_id` and a folder `render/<render_id>/`: `timeline.json` = an immutable
   snapshot of the timeline used (read-only), `render.json` = video fingerprint, tool and render version,
   parameters, links to QA, contact sheets and visual checks. Do NOT RENAME the video because of versions (render
   itself creates `_v2`…); if you already did, the links are traced by the content fingerprint. Do not back up the
   working timeline manually – the snapshot is in the manifest.
6. P5.1 – every delivered video comes from `render` (it writes the manifest that `ready` checks). Do not assemble,
   re-mux or re-encode outputs yourself; when the render fails, fix the input or report the bug – an emergency
   fallback only according to outdoor-video-director ("Finishing rules"), documented with `ready --fallback-note`.
   Audio: `"audio_mode": "silent"` in the timeline gives digital silence without loudness normalization; a mix that
   is silent without being requested is rendered without normalization and technical QA reports it (P1).
