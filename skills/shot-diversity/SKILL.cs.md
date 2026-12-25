---
name: shot-diversity
description: Vybírá rozmanité navazující záběry bez pevných kvót, hlídá podobné sousední kompozice a opakované motivy.
---
<!-- translation-of: SKILL.md sha256=507f03d28f7001f426de671d1fb428bad34d1f5bf5b201946a8b08ae9e1869c6 -->
# shot-diversity
## Postup
1. Sousední záběry nemají mít stejný klip + podobný směr, stejný konkrétní motiv ani stejný okamžik z jiného
   úhlu bez důvodu (review: `similar_neighbours`).
2. Konkrétní motiv (tunel, most, kříž…) nejvýš `motif_max_repeats`× (výchozí 2) za `motif_window_s` (60 s);
   leitmotiv (cíl výletu) smí víc, ale ne v sousedních záběrech stejného typu.
3. Žádné kvóty tříd – podíly z `validate`/`review` jsou jen informace; dostupnost materiálu a příběh mají přednost.
4. Rozmanitost v čase (0.3.1): nestačí sousedé ani třídy. Review porovná vizuální formule (`look`: směr pohledu,
   popředí, hlavní motiv, hloubka – skutečný výřez v cílovém poměru stran) v posuvném okně 15–30 s
   (`sequence_monotony`, P2, úseky se slučují). Nový název motivu NENÍ nová scéna – „galerie, štíty, údolí, tunel“
   se stejným pohledem vpřed na asfalt se svodidly a horami vzadu je jeden obraz (T03 28–64 s).
5. Monotónní úsek řeš výměnou scény, jiným existujícím pohledem (bok, vzad, nahoru, dolů – 360-scene-explorer)
   nebo jiným pořadím; ne zkracováním a natahováním záběrů ani přejmenováním. Pixelová podobnost je jen doplněk.
