---
name: 360-scene-explorer
description: Prozkoumá 360° klip ve více směrech: směr pohybu, protagonista, zakryté výseče (montáž, ruce, tělo, tyč), slunce, dostupné perspektivy.
---
<!-- translation-of: SKILL.md sha256=841a3c199612df98e4368f51cc2c7b5d25a6c37963719e2d35aebffa6e7e7735 -->
# 360-scene-explorer
## Postup
1. Z kontaktních listů urči pro klip: směr pohybu, polohu protagonisty, zakryté výseče, slunce/flare a které
   pohledy fyzicky EXISTUJÍ (`available_views`). Ověř na více časech (montáž se může pootočit).
2. Typické montáže (obecně): kamera na řídítkách/brašně = osoba jen zepředu, ruce/páky po stranách;
   selfie tyč = osoba zepředu/z boku, tyč dole; helma/hrudník = pohled vpřed, osoba skoro nikdy.
   Pohled, který montáž neumožňuje (např. zezadu z kamery před jezdcem), NEVYMÝŠLEJ – review ho hlásí jako P1.
3. Výsledek zapiš do `annotations.json → media.<id>` (occluders s `is_subject_body` pro tělo protagonisty).
   0.3.2: médium s `projection_warning: resolution_outlier` (nižší rozlišení než ostatní 360 ve složce) prozkoumej
   dokola (`stills --ring 6`) dřív, než mu uvěříš: neúplný záznam má ostrý jen výsek (T04 780/786). Rozmazané
   sektory zapiš jako `occluders` / `avoid` podle toho, co vidíš – ne podle experimentálního `--sectors`.
4. Když se protagonista/tělo/ruka během klipu na sféře posouvá (kamera bez zamčeného směru, chůze vedle kamery),
   statická výseč nestačí: zapiš časovou stopu (`tracks`, viz video-vision, `track-sheet`). Ruce a brašnu u
   řídítek zapiš jako samostatné stopy `occluder` (ruka `is_subject_body: true`) – review pak měří průchod
   kamery přes tělo (`transit_through_body`, T01 16–20 s).
5. Perspektivy (0.3.1): zapiš `travel_yaw` (statická scéna: `motion: static` + `reference_yaw`, jinak neznámý).
   0.3.3: u statické scény se vpřed/bok/vzad neměří – zapiš `look.dir` sám podle obrazu; svislý směr se měří.
   U kandidátní scény projdi VŠECHNY pohledy, které montáž fyzicky nabízí – dokola i vzhůru/dolů, když to scéna
   žádá (skalní stěna, koruny stromů, řeka pod mostem): `stills --ring 6 --ring-pitch "0,45,-45"`. Zvolený
   i zamítnuté směry zapiš do `views_considered`. Žádná kvóta bočních pohledů ani pohybů: pohled vpřed je
   legitimní, ale má být volbou. Review uvádí podíl pohledů vpřed a hlásí jen nedoložený průzkum
   (`alternatives_unexplored`, P3) u filmu, kde > 80 % stopáže 360 míří vpřed (T03: 11 ze 14 záběrů).
