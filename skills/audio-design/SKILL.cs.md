---
name: audio-design
description: Vybírá legálně použitelnou hudbu s ověřenou licencí a mixuje ji s autentickým zvukem (music_manifest.json, credits.txt).
---
<!-- translation-of: SKILL.md sha256=26591b1f8f6fa25a80371107ba08cf0b23259eb5b16b114df6737835f4d532ae -->
# audio-design
## Postup
1. Režimy auto / own / recommend / none. Vlastní hudba uživatele má přednost (ingest ji rozpozná jako
   `audio_music`, terénní nahrávky jako `audio_field`).
2. Zdroje: Wikimedia Commons (ověř licenci API + SHA1), Pixabay Music, FMA, YouTube Audio Library; CC0/CC BY,
   ne NC/ND. Žádný stream ripping. `music/music_manifest.json` + `credits.txt`.
3. `{CLI} beats <audio>` (tempo + fáze) – výsledek OVĚŘ (RMS špičky na mřížce). Střih v celých dobách,
   konec spotu na přirozeném závěrečném úderu skladby.
4. Render: dvouprůchodový loudnorm −15 LUFS / TP −1,5; `qa` měří. Subjektivní poslech přiznej, pokud neproběhl.
5. Vkus uživatele k hudbě: profil uživatele (`{CLI} profile show` → `music`), pokud existuje; výslovné zadání má
   přednost. Licenční pravidla (bod 2) profil nemění.
6. P5.1 – tichý film jen tehdy, když o něj uživatel požádá: `"audio_mode": "silent"` v shots.json (build-timeline
   ho přenese do timeline; pak žádné `music`/audio_tracks) → digitální ticho, QA ověří ticho. Nikdy nevytvářej
   umělý zvuk (tón, šum) jen kvůli testu hlasitosti; ztlumení všeho bez `audio_mode: silent` je NOT READY.
