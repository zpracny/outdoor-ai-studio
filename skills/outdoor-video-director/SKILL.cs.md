---
name: outdoor-video-director
description: Řídí celý sestřih outdoorového filmu (kolo, bikepacking, pěší a vysokohorská turistika, rodinné výlety, města, příroda, kombinace) z 360° videí Insta360, klasických videí, fotek a mapových animací. Použij, když uživatel chce sestříhat výlet nebo spustit Outdoor AI Studio.
---
<!-- translation-of: SKILL.md sha256=2c3e3f54356b163aadf99977c638492a7308986a3e3822436b8c72b5fe0d3cae -->
# outdoor-video-director
## Vstup od uživatele (víc nevyžaduj)
Cesta ke zdroji, délka, poměr stran (16:9 / 9:16 / 1:1). Volitelně vlastní hudba, aktivita, režijní přání, režim:
**Autonomous** (výchozí) nebo **Interactive** (jen když o něj uživatel požádá, např. „Mode: Interactive“ nebo
„nejdřív mi ukaž náhled“).
Vše ostatní odvoď: aktivita (activity-context), tempo (adaptive-pacing), formát (aspect-ratio-director),
preference uživatele z jeho profilu (`{CLI} profile show`; aktuální zadání má přednost před profilem, bez profilu
platí obecná pravidla). Předpoklady napiš, neptej se na ně.

## Postup
0. Terénní test (nový neznámý výlet): přidej `--fieldtest` k prepare a řiď se `docs/FIELD_TEST.md` –
   zásahy uživatele `fieldtest intervention`, improvizaci mimo skilly hned `fieldtest gap`, na konci
   `fieldtest final … --finish`, `fieldtest rate --by agent`, `fieldtest report`, poznatky `fieldtest finding`.
1. `{CLI} prepare <projekt> --source <zdroj> [--duration <s>] --aspect <poměr> [--activity <a>] [--fieldtest]`
   = init + ingest (druh média podle obsahu/metadat) + context + maps + pacing + kontaktní listy.
   Délku zadanou uživatelem předej `--duration` (má vždy přednost). Bez ní (0.3.3) zapíše nástroj orientační
   odhad z množství materiálu – po prohlídce ho potvrď nebo změň s důvodem (`pacing --duration X --save --reason`),
   i nad 90 s, když to kvalitní materiál, rozmanitost scén a charakter výletu unesou. Chybná cesta = `INPUT ERROR [input.…]` (české CLI: `CHYBA VSTUPU`).
   Zkontroluj `media.json` → `kinds`, `missing_kinds`, nízké jistoty (`kind_confidence: low`) ověř na listech;
   oprava uživatelem/agentem = `media_labels.json`.
2. video-vision: SKUTEČNĚ prohlédni listy → `analysis/annotations.json` (DATA_CONTRACTS): u médií cues,
   environment, occluders, avoid, subjects, available_views, `travel_yaw`; u kandidátů motifs, hodnocení 0–5,
   distractors, subject / subject_box, `views_considered` (prozkoumané pohledy, `stills --ring`). Bez schopnosti
   číst obraz estetiku nehodnoť (zastav, nabídni ruční označení).
3. `{CLI} context <projekt>` znovu (s anotacemi) → profil aktivity. `{CLI} pacing <projekt> [--bpm]`.
4. outdoor-storytelling + 360-virtual-camera (`plan-camera`) + photo-storytelling + map-storytelling →
   `analysis/shots.json` (skript `analysis/make_shots.py`) → `build-timeline` → `validate`.
5. U použitých klipů zapiš vizuální formuli skutečného výřezu (`look`, pro jiný formát `looks.<a>`). `{CLI} review
   <projekt>` – řeš P1/P2 (pohyb kamery v čase, zakrytí, ořez motivu, opakování motivů, sekvenční monotónnost,
   síla úvodu a závěru, tempo). Limity jsou upozornění: řeš výběrem, ne laděním stopáže (`near_limit`); P2/P3,
   které má zůstat, vědomě přijmi v `shots.json → accepted` (důvod, alternativy, druh) – P0/P1 nikdy.
6. audio-design → `render --profile preview` → video-quality-control: arch po 1 s + husté snímky scén ze
   seznamu review, posouzení zapiš `visual-check` (verdikt, pozorování s časy); po opravách nový render a nová
   kontrola.
7. Jiný poměr stran = samostatná režie (aspect-ratio-director 0.3.0): `adapt-aspect --aspect 9:16 --direct`
   (nebo `shots.json → aspects` + `build-timeline --aspect 9:16`) → `review --timeline …` → render `--timeline …`
   → `qa --timeline …` → vizuální kontrola každého záběru. U pohyblivých osob a dominantního popředí nejdřív
   časové anotace (`track-sheet`, `tracks --add`).
8. Dokončení podle režimu:
   - **Autonomous (výchozí):** na schválení náhledu nečekej. Oprav, co našly tvé vlastní kontroly náhledu (nová
     verze, nový render, nová kontrola), pak `render --profile final`, `qa` a vizuální kontrolu FINÁLU
     (`frames --interval 1`, husté snímky, `visual-check --verdict …`) a uzavři příkazem
     `{CLI} ready <projekt> [--video <finál>]`. Zastav se a zeptej jen tehdy, když je rozhodnutí uživatele
     skutečně nezbytné (např. žádný použitelný materiál, nejasná práva k hudbě nebo k lidem v obraze, rozporné
     požadavky); otázka vkusu takovým rozhodnutím není – rozhodni a zapiš ji jako předpoklad.
   - **Interactive:** ukaž náhled, připomínky zapracuj jako novou verzi, pak stejné závěrečné kroky.
   Film je hotový jen tehdy, když `ready` hlásí READY nebo READY WITH KNOWN LIMITATIONS (pravidla níže).
9. Report: štítek z `ready` doslova i s důvody, výstupy, provedené vs. neprovedené testy, omezení. Poznatky zapiš do `knowledge/` podle pravidel
   v `knowledge/README.md` (poznatek z jednoho filmu NENÍ obecné pravidlo); osobní vkus uživatele patří do jeho
   profilu, ne do obecné znalostní báze.

## Pravidla dokončení (závazná)
- Každé dodané video vzniká příkazem `{CLI} render`, kontroluje se příkazy `qa` a `visual-check` a uzavírá
  příkazem `ready`. Dodávané video nikdy neskládej, nepřebaluj ani nepřekódovávej vlastními příkazy FFmpeg, dokud
  standardní nástroje fungují.
- Když standardní nástroj selže: oprav vstup (timeline, shots) nebo nahlas chybu (`fieldtest finding`); neobcházej
  kontrolu, která selhala. Nouzové řešení jen tehdy, když jinak dodat nelze: zdokumentuj ho
  (`ready --fallback-note "proč a jak"`, report, `fieldtest gap`) a jeho výstup podrob stejnému `qa` a vizuální
  kontrole; nejvýš je READY WITH KNOWN LIMITATIONS.
- NOT READY – film nikdy neoznačuj za hotový, finální ani dokončený – když technické QA selhalo nebo neproběhlo,
  vizuální kontrola chybí nebo našla vady, zůstal nevyřešený blokující nález (P0/P1, review NEEDS WORK) nebo
  neexistuje požadovaný finální výstup (finální render požadovaného formátu). NOT READY nahlas i s důvody.
- Tichý film jen na přání (`"audio_mode": "silent"` v shots.json, audio-design); nikdy nepřidávej umělý zvuk jen
  kvůli testu hlasitosti.
