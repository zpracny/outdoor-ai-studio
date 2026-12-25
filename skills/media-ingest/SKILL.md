---
name: media-ingest
description: Catalogs the trip's media (probe, fingerprint, media kind by content and metadata, projection, orientation, capture time) into media.json.
---
# media-ingest
## Procedure
1. `{CLI} ingest <project>` → `media.json` (fingerprint, probe, `kind` + `kind_confidence` + `kind_evidence`).
   Kinds: video_360, video_flat, map_animation, photo, photo_360, graphic, audio_music, audio_field, unknown.
2. Detection (studio/classify.py, implemented and tested): 360 = spherical metadata / XMP GPano / seam test (the
   left and right edges connect) ; photo = camera EXIF ; graphic = many identical neighboring pixels ;
   map animation = static pixels between frames + no audio + no camera make. The file name is only a weak
   cue. 3D map fly-throughs are pixel-wise indistinguishable from camera footage → `low`, verify on the contact sheet.
3. The user/agent can force the kind: `media_labels.json` {"labels":[{"match": "<id|glob>", "kind", "activity",
   "exclude", "note"}]} → `classify <project>` (cache by fingerprint, `--force` recomputes).
4. Announce unsupported formats (e.g. DNG) out loud. `missing_kinds` = what is missing in the trip (e.g. no maps).
5. Protection of originals: `{CLI} verify-originals <project>`. GPS/location from metadata is not copied into media.json.
6. The same shot number twice = duplicate export → use one. Find moved originals, re-ingest them and
   compare fingerprints; do not delete or move anything.
7. 0.3.2 – `ingest` prints VAROVÁNÍ ZDROJŮ (source warnings) (`media.json → duplicates`, `source_warnings`); nothing
   is excluded automatically:
   - duplicates: `certain` (identical content, full SHA-256) → `duplicate_of`; `probable` (the same recording in a
     different export: time ±1 s, duration ±0.1 s, dimensions, nearly identical frames) → `possible_duplicate_of` +
     a recommendation of the higher-quality variant; `similar` = visual similarity only. Decide yourself and record
     the exclusion in `media_labels.json exclude`.
   - `projection_warning: resolution_outlier` = a 360 recording with a lower resolution than the others in the folder
     – a warning signal of a possibly incomplete recording (only a sector is sharp), NOT evidence. Verify the sectors
     visually (`stills --ring 6`, `--views`), record unsuitable directions in `occluders` / `avoid`.
     `stills … --sectors` is only an experimental value (saved to `analysis/sector_profiles.json`), it does not
     decide and does not restrict the camera directions.
   - The photo contact sheet `contact/photos.jpg` (more photos → `photos_p02.jpg` …) contains whole photos;
     `contact/index.json → photos` says on which sheet and in which cell each photo is, `photos_failed` = not decoded.
