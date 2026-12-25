---
name: adaptive-pacing
description: Přizpůsobí délky záběrů a tempo střihu aktivitě, příběhu, délce filmu, poměru stran a případně tempu hudby.
---
<!-- translation-of: SKILL.md sha256=d7e3f26803348946e97476714260139705182e8e22cf71f77d035648d7366a9b -->
# adaptive-pacing
## Postup (implementováno: studio/pacing.py, `{CLI} pacing <projekt> [--bpm] [--available]` → analysis/pacing.json)
1. Rozsah délky třídy = základ (EDITORIAL_RULES) × tempo aktivity (kolo 0,85 … vysokohorská 1,2) × délka filmu
   (spot ≤ 45 s 0,7; ≤ 2 min 0,85; ≤ 5 min 1,0; delší 1,15) × poměr stran (9:16 0,9).
2. Výstup: průměrná délka záběru, počet záběrů, rozsahy tříd (s hudbou i v dobách), rozpočet mapy a fotek,
   struktura (úvod 12 %, odjezd 15 %, rozvoj 43 %, vyvrcholení 18 %, závěr 12 %).
3. Málo materiálu → kratší film (poznámka v plánu), ne opakování.
   Délka (0.3.3): `--duration auto` = 0,30 × použitelné video + fotky + mapy (`project.json → duration_auto`), jen
   výchozí bod podle MNOŽSTVÍ materiálu, ne limit. Po prohlídce ji uprav podle kvality, rozmanitosti scén
   a charakteru výletu: `{CLI} pacing <projekt> --duration X --save --reason "…"` (historie). Délku zadanou
   uživatelem neměň.
4. Rytmus nemá být strojový: střídej délky (review `metronomic`), vyvrcholení delší.
