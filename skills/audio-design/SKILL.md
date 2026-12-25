---
name: audio-design
description: Selects legally usable music with a verified license and mixes it with authentic sound (music_manifest.json, credits.txt).
---
# audio-design
## Procedure
1. Modes auto / own / recommend / none. The user's own music takes priority (ingest recognizes it as
   `audio_music`, field recordings as `audio_field`).
2. Sources: Wikimedia Commons (verify the license via API + SHA1), Pixabay Music, FMA, YouTube Audio Library; CC0/CC BY,
   not NC/ND. No stream ripping. `music/music_manifest.json` + `credits.txt`.
3. `{CLI} beats <audio>` (tempo + phase) – VERIFY the result (RMS peaks on the grid). Cut on whole beats,
   end of the spot on the natural final hit of the track.
4. Render: two-pass loudnorm −15 LUFS / TP −1.5; `qa` measures. Admit it if subjective listening did not take place.
5. The user's taste in music: the user profile (`{CLI} profile show` → `music`), if it exists; an explicit request takes
   priority. The profile does not change the licensing rules (step 2).
6. P5.1 – a silent film only when the user asks for it: `"audio_mode": "silent"` in shots.json (build-timeline
   copies it into the timeline; no `music`/audio_tracks then) → digital silence, QA checks the silence. Never create
   an artificial sound (tone, noise) to satisfy the loudness check; muting everything without `audio_mode: silent`
   is NOT READY.
