---
name: map-storytelling
description: Rozpozná a začlení uživatelem dodané mapové animace a přehledy (úvod, průběh, závěr), chrání popisky, trasu a statistiky, nevymýšlí geografii.
---
<!-- translation-of: SKILL.md sha256=fda347a104afae00edc93eae5af28b2d6807d933cc90a8f77d965724ffb64081 -->
# map-storytelling
## Postup (implementováno: studio/maps.py, `{CLI} maps <projekt>` → analysis/maps.json)
1. Mapové animace rozpozná ingest (`map_animation`, `graphic`); nejistý 3D průlet ověř na listu.
2. `maps` změří průběh (změna obrazu v čase, jas): klidný úvod, animovaná část, klidný konec, stmívačka.
   Doporučí in/out: úvod = začátek kreslení trasy (~2–3 s), závěr = posledních ~3 s před stmívačkou
   (hotová trasa + statistiky), případně celý průlet.
3. Mapové animace jsou HOTOVÁ uživatelská média: nepřevádět, neořezávat, nic nedokreslovat. Export v poměru
   filmu = celoobrazovkově; jiný poměr = celá mapa na pozadí (`fit: blur`, `bg: blur_dark`, nebo pad) a v reportu
   doporučení vygenerovat ji v aplikaci (TrailMetrics) přímo v cílovém poměru (`maps` → `format.note`,
   review `map_format_differs` P3). Popisky, atribuce, trasa a čísla musí zůstat čitelné.
4. Mapa je rám filmu, ne obsah: podíl ≤ `map_share_max` (25 %), závěr ~3 s (review: `long_map_outro`).
   Průběžná mapa (mezi dny) jen krátce a jen z dodaného materiálu.
5. Nevymýšlej údaje: žádné vlastní popisky vzdáleností, názvů či tras – jen to, co je v exportu nebo od uživatele.
