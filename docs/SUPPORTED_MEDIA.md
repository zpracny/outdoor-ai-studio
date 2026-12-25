# Supported media

Status words: **verified** = used on real trips in field tests; **tested** = covered by automated tests only;
**unverified** = expected to work, never tried on real material; **not supported**.

## Input files
The source folder is scanned recursively. Files are only read; nothing in the source folder is changed.

| Type | Extensions | Status |
|---|---|---|
| video | `.mp4`, `.mov`, `.m4v` | verified (Insta360 X4/X5 exports, H.264/HEVC up to 8K) |
| image | `.jpg`, `.jpeg`, `.png` | verified (phone and camera photos, map screenshots) |
| image | `.heic` | unverified – accepted only if the FFmpeg build decodes it |
| audio | `.mp3`, `.wav`, `.m4a`, `.aac`, `.ogg`, `.oga`, `.flac`, `.opus` | `.mp3` verified (music with CC licence); others tested or unverified |
| raw Insta360 | `.insv`, `.insp` | **not supported** – export stitched equirectangular MP4/JPG from Insta360 Studio first |
| anything else | – | listed as `unsupported` in the catalog report, never used, never deleted |

## Media kinds
`ingest` and `classify` determine the kind of every file from its **content and metadata**; a file name is only a
weak hint. Every kind has a confidence (`high` / `medium` / `low`) and evidence. Uncertain cases are checked
visually by the agent and can be corrected in `media_labels.json` (template:
[templates/media_labels.example.json](../templates/media_labels.example.json)).

| Kind | How it is recognized | Used in the film |
|---|---|---|
| `video_360` | spherical metadata (high), or a 2:1 frame with a continuous left/right seam (medium) | yes – virtual camera, verified |
| `video_flat` | other video | yes – verified on few clips; phone video with sound unverified |
| `map_animation` | many pixels that never change across the clip (rendered graphics), no audio, no camera maker in the metadata; name as a weak hint | yes – used whole, never cropped; finished TrailMetrics 2D/3D exports verified |
| `photo` | still image; camera EXIF raises confidence | yes – verified |
| `photo_360` | XMP GPano equirectangular, or 2:1 with a continuous seam | **recognized but not rendered** |
| `graphic` | image with large flat areas (screenshots, map images) | yes, as an image (whole, on a fill) |
| `audio_music` | audio with music tags (artist, title, album …) | yes – music; licence must be documented |
| `audio_field` | audio without music tags | recorded in the catalog; no automatic use is implemented |
| `unknown` | unreadable or unknown type | no |

3D map fly-overs have few static pixels; they are classified `map_animation` with low confidence ("uncertain")
or as `video_flat`, and must be confirmed by the agent on the contact sheet.

## Metadata used
- **Projection** from spherical metadata; otherwise from the 2:1 frame and the seam test.
- **Orientation** from the stream rotation (video) and EXIF Orientation (JPEG).
- **Capture time**: EXIF `DateTimeOriginal` (photos, high confidence); Insta360 file names (camera clock); container
  `creation_time` (UTC) as a fallback. The source of every time is recorded, because camera clocks and time zones
  differ.
- **Fingerprint** of every original, so that `verify-originals` can prove that nothing was changed.
- Duplicates (the same content under another name, for example a sidecar copy) are reported as warnings, never
  removed automatically.
- Partially recorded 360° clips (one lens covered or missing) are reported as a warning; the diagnostic is
  experimental.

GPS and location tags are not used by the toolkit.

## Music
- Music is chosen by the agent from files the user provides or from sources with a verifiable licence. The licence
  and attribution are stored in `music/music_manifest.json` and `music/credits.txt`.
- Tempo and beat phase are measured (`beats`, standard library only). The agent does not hear the music; the user
  judges the taste.
- Music placed directly in the source folder has not been verified in practice.
- No music is distributed with the tool.

## Output

| Item | Value |
|---|---|
| container | MP4 (`+faststart`) |
| video | H.264 (`libx264` High; optionally `h264_qsv`), yuv420p, 30 fps, SDR Rec.709 |
| audio | AAC 48 kHz stereo, loudness normalized |
| 16:9 | 1920×1080 |
| 9:16 | 1080×1920 |
| 1:1 | 1080×1080 (tested in automated regression only) |
| preview | half size, faster preset |

Full HD is the maximum on purpose (ordinary computers, social networks). HDR input is not tone-mapped; HDR or
10-bit sources are converted as SDR without a dedicated tone mapping and have not been verified.
