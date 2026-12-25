---
name: outdoor-storytelling
description: Sestaví autentický příběh výletu a validní timeline.json v cílové délce: silný úvod, cesta, rozvoj, skutečné vyvrcholení, přirozený závěr.
---
<!-- translation-of: SKILL.md sha256=e8428433058470da8afbafe546af5dd6157919e240949eee2ce9f19f8556cea5 -->
# outdoor-storytelling
## Postup
1. Struktura (pacing.json → structure): otevření nejsilnějším obrazem výletu (mapa ≤ ~10 % a hned silný obraz),
   odjezd/start, rozvoj, vyvrcholení (nejsilnější místo, delší záběr), přirozený závěr (mapa/přehled ≤ ~3–5 s).
   Review (0.3.0) hodnotí ODDĚLENĚ: úvod `weak_opening` (první skutečný záběr pod Q75), vyvrcholení
   `no_distinct_climax` (P3, žádný záběr výrazně nad mediánem; poloha vrcholu se NEPŘEDEPISUJE – ani poslední
   záběr, ani pevné procento stopáže; výslovně lze označit `"climax": true` u klipu/anotace) a zakončení
   `weak_ending` (jen zřetelně slabý závěr ≤ Q25; P3 u záměrně klidného závěru `"ending": "calm"`),
   `short_ending` (useknutý závěr), `long_map_intro/outro`. Klidný chronologický závěr (sestup, poslední výhled,
   dojezd) je režisérsky správný (potvrzeno T01 + T02, closing-vs-climax). Nevymýšlej události, které v
   materiálu nejsou.
2. `analysis/shots.json` (generuj skriptem `analysis/make_shots.py`) → `{CLI} build-timeline` (délky v dobách
   hudby nebo sekundách, střih na mřížce snímků bez driftu) → `validate`.
3. Klip: `{id, kind: 360|flat|photo, media_id, src_in | duration_s, view_class, keyframes | fit/bg/zoom/pan,
   grade?, exceptional?, motifs?}`. Třídy: landscape, route, person_front/side/rear, group, detail, event,
   photo, map, architecture (staré rider_*/road se převádějí).
4. Cílová délka ±1 s; když materiál nestačí, navrhni kratší film (neopakuj materiál).
