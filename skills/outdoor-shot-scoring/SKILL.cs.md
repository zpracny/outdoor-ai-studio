---
name: outdoor-shot-scoring
description: Adaptivně skóruje záběry (estetika, příběh, kompozice, prostředí, technika, přirozenost pohybu, originalita, návaznost) s důkazy a jistotou; rušivé prvky penalizuje jen když bezdůvodně dominují.
---
<!-- translation-of: SKILL.md sha256=ba5a28c1e1ea1fb37b98e295660f9447e7c2b357150a01f18a48880c52b9b511 -->
# outdoor-shot-scoring
## Postup (implementováno: studio/scoring.py, `{CLI} review`)
1. Složky a váhy: estetika 20, příběh 15, kompozice 15, prostředí 15, technika 10, pohyb 10, originalita 10,
   návaznost 5. Estetické složky jen z `annotations.json` (vizuální kontrola); chybějící = `confidence: none`,
   skóre se počítá jen z dostupných složek a `coverage` to přizná. Bez jediné vizuální složky je skóre
   `None` (`unscored`, review P3 `clip_unannotated`) – měřené složky samy obraz nehodnotí. `visual_coverage`
   a `reliability` (none/low/medium/high) říkají, jak moc skóre věřit; při porovnání kandidátů
   `scoring.rank_shots` řadí neohodnocené na konec a málo pokryté za dobře pokryté (od 0.2.2).
2. Rušivé prvky (`distractors`: route_surface, mount, hand, railing, building, people, vehicle, flare,
   stitch_seam): penalizace jen nad tolerancí profilu aktivity, mimo třídy, kde je prvek přirozený (asfalt
   v záběru cesty, ruce v záběru osoby, budovy ve městě, lidé na rodinném výletě), a ne když má roli
   subject/context/leading_line. Zakrytí hlavního motivu se penalizuje vždy.
3. Pohyb kamery: měřené nálezy z 360-virtual-camera snižují složku „pohyb“.
4. Originalita/návaznost: opakovaný motiv a podobný sousední záběr (stejný klip + podobný směr, stejný motiv,
   obrazová korelace z `--video`).
5. Rychlost ≠ atraktivita; klidná krajina se nevyřazuje kvůli malému pohybu.
6. Popředí (0.3.0, kontextově): stopa `role: foreground` s `surface` a `value` z vizuálního posouzení –
   depth (podporuje perspektivu, vede do hloubky) ≤ 55 % obrazu, story (příběhová hodnota) ≤ 45 %, neutral ≤ 30 %,
   clutter ≤ 15 %; nad limitem `foreground_dominant` (P3, P2 o 15 b. výš nebo clutter). Žádný pevný zákaz asfaltu,
   sněhu, trávy… – rozhoduje, zda popředí pomáhá prostoru/příběhu, nebo zbytečně potlačuje hlavní motiv
   (T01 silnice/šotolina, T02 sněhové pole). Bez anotace jen P3 `foreground_unverified` (pohled > 55 % pod horizont)
   v projektech s časovými anotacemi.