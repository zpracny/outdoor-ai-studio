---
name: video-editing
description: Renderuje náhled a finální MP4 z timeline.json z originálů (v360, fotky s výplní, mapy bez ořezu, audio, loudnorm) ve všech třech poměrech stran.
---
<!-- translation-of: SKILL.md sha256=052b1379d10b4b2c2ae758982d7d3f4038b876c58469600a42bd041b2d12e995 -->
# video-editing
## Postup
1. `{CLI} validate <projekt>` → `{CLI} render <projekt> --profile preview [--timeline timeline_9x16.json]`.
   Jiný poměr → výstup `preview_9x16.mp4` / `preview_1x1.mp4`, vlastní cache segmentů.
2. Ploché video/mapa: `fit` pad (výchozí) | blur (`bg` blur_dark…) | cover (+crop_x/y; mapu validátor ořezat nedovolí).
3. Fotky: `fit` blur/cover/pad, `bg`, `zoom`, `zoom_base`, `pan_x/pan_y`.
4. Hotový výstup se nepřepisuje (`_v2`, `_v3`…). Final 1080p ≈ 3 MB/s. Výstup ověř video-quality-control.
5. 0.3.2 – každý render má `render_id` a složku `render/<render_id>/`: `timeline.json` = neměnný snímek použité
   timeline (jen pro čtení), `render.json` = otisk videa, verze nástroje a renderu, parametry, vazby na QA, archy
   a vizuální kontroly. Video NEPŘEJMENOVÁVEJ kvůli verzím (render sám dělá `_v2`…); když už ano, vazby se
   dohledají podle otisku obsahu. Pracovní timeline ručně nezálohuj – snímek je v manifestu.
6. P5.1 – každé dodané video vzniká příkazem `render` (zapíše manifest, který `ready` kontroluje). Výstupy sám
   neskládej, nepřebaluj ani nepřekódovávej; když render selže, oprav vstup nebo nahlas chybu – nouzové řešení
   jen podle outdoor-video-director („Pravidla dokončení“), zdokumentované přes `ready --fallback-note`.
   Zvuk: `"audio_mode": "silent"` v timeline dá digitální ticho bez normalizace hlasitosti; mix, který je tichý,
   aniž by o to někdo požádal, se vyrenderuje bez normalizace a technické QA ho nahlásí (P1).
