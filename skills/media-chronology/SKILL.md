---
name: media-chronology
description: Reconstructs the order of the trip's shots and photos by capture time and content, splits the source into separate trips, marks uncertainty.
---
# media-chronology
## Procedure
1. Input `media.json` (capture_time). Insta360 video: time from the file name (camera clock), UTC tag separately;
   photo: EXIF with offset.
2. Device clocks differ (Phase 0: camera vs. phone up to 1 h) – verify by content (the same place in a photo and in
   the video).
3. A source folder can contain multiple trips: gap > 2 days = a different trip (`context` → `trips_in_source`).
   Do not merge without the user's consent.
4. Save `analysis/chronology.json`: order, offsets, confidence, evidence. Do not confuse export time with capture time.
