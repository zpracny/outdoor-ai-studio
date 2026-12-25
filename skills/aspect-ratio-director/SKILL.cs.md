---
name: aspect-ratio-director
description: Samostatně komponuje a stříhá film pro 16:9 (max 1920×1080), 9:16 (max 1080×1920) a 1:1 (max 1080×1080) – přerámování z 360°, vlastní výřez fotek, mapy bez ořezu.
---
<!-- translation-of: SKILL.md sha256=af35d4345d30a69cc8b8512ae81c2c40108c1f151ef7431aab767b8f4ddbb270 -->
# aspect-ratio-director
## Postup (implementováno: studio/aspect.py + camera.adapt_keyframes, `{CLI} adapt-aspect <projekt> --aspect 9:16`)
1. 360 záběry se přerámují ze zdroje: přirozený hfov třídy pro formát (aspects.json), osoba do středu,
   u krajiny ve vysokém formátu menší náklon nahoru (víc oblohy = riziko slunce), posun uvnitř původní
   kompozice mimo zakryté výseče a `avoid` (slunce). Motiv krajiny bez anotace → poznámka „zkontroluj vizuálně“.
2. Fotky: `photo_fit` znovu pro nový formát (motiv musí přežít ořez, jinak celé na výplni).
3. Mapy/grafika: nikdy ořez ani převod (blur/pad); správný poměr dodá uživatel novým exportem.
   Klasické video: ořez jen s označeným motivem.
4. Stejný střih a hudba jako výchozí verze; tempo lze zrychlit (aspect pace). Pak `review --timeline` a
   SKUTEČNĚ prohlédni každý záběr: užší výřez mění obsah (ověřeno: bez opravy se v 9:16 objevila ruka a skála).
5. Validátor odmítne rozměry mimo 16:9/9:16/1:1 a nad Full HD.

## Samostatná režie formátu (0.3.0, `aspect.direct_aspect`)
`{CLI} adapt-aspect <projekt> --aspect 9:16 --timeline timeline.json --direct [--alternatives <soubor>.json]`
→ `timeline_9x16_directed.json` (nepřepisuje, `_v2`…) + `…_decisions.json`.
1. Každý 360 záběr se znovu posoudí V CÍLOVÉM rámu (motiv po celý záběr, hlava, skupina, dominance, popředí,
   zakrytí, kamera) – verdikt horizontální verze se nedědí.
2. Co funguje, zůstává (`keep`) – původní střih se zachová, kde ho lze kvalitně využít; změny bez důvodu ne.
3. Jinak v pořadí: `reframe_static` (yaw/pitch/hfov v rozsahu třídy, co nejblíž původnímu záměru) → `follow`
   (jemné sledování) → `slip` (jiný úsek téhož záběru, stejná délka) → `reframe_foreground` (zvednout/zúžit
   pohled, když popředí bez přínosu dominuje) → `reroute_camera` (oblouk nad tělem) → `replace` (záložní záběr
   ze `shots.json → alternatives`, stejná délka, posouzený v cílovém formátu) → `unresolved` s důvodem a
   vyzkoušenými náhradami. Přechodové otočení se nemění na sledování.
4. Vertikální film nemusí mít stejný výběr scén: `shots.json → "aspects": {"9:16": {"override": {"s07": {"beats": 6,
   "keyframes": […]}}, "replace": {"s05": {…}}, "skip": ["s09"], "insert_after": {"s04": [{…}]}}}` a
   `{CLI} build-timeline <projekt> --aspect 9:16` → samostatná `timeline_9x16.json` (jiná délka záběru, jiná
   perspektiva, náhrada, vynechání). Hlavní `timeline.json` se nemění.
5. Vizuální formule (0.3.1) popisuje skutečný výřez V CÍLOVÉM formátu: u verze 9:16 zapiš `looks: {"9:16": {…}}`
   (vysoký rám ukáže víc země a oblohy – jiný obraz než 16:9); formule jiného formátu se nepoužije.
6. Ověř: `review --timeline`, `compare <projekt> --before … --after … --clips s02,s05` (krátké render vedle sebe)
   a SKUTEČNĚ prohlédni snímky. T02: 9:16 s02/s05/s06 opraveny staticky; sněhové pole s07 ve vysokém formátu
   nevyřešitelné přerámováním (vysoký rám vždy ukáže zem pod sebou) → náhrada nebo vynechání.
