---
name: outdoor-anti-monotony
description: Kontroluje délky záběrů podle aktivity a délky filmu, řady stejné třídy, podíl záběrů osoby a mapy, strojový rytmus a opakování.
---
<!-- translation-of: SKILL.md sha256=e89a220f8361f8a75ef4783fc3ab19fbe07eb9845a07a2f74bd8afc33557b147 -->
# outdoor-anti-monotony
## Postup (implementováno: studio/pacing.py review + review)
1. Rozsahy délek = adaptive-pacing (`shot_range`): aktivita × délka filmu × poměr stran. Výjimečný záběr
   označ `exceptional: true` (pak delší záběr není nález).
2. Nálezy: `shot_too_short/long`, `same_class_run` (> max_same_class_run), `person_front_share`, `map_share`,
   `metronomic` (všechny záběry skoro stejně dlouhé), `motif_repeated`, `similar_neighbours`.
3. Každý nález buď oprav, nebo vědomě přijmi (`shots.json → accepted`, viz níže) – nikdy neschovávej.
4. 0.3.1: `sequence_monotony` (P2) = jedna vizuální formule pokrývá ≥ 60 % okna 15–30 s (aspoň 3 záběry);
   `sequence_unassessed` (P3) = chybí `look` pro tento poměr stran (nelze posoudit, není to „OK“).
5. Limity jsou upozornění, ne cíl (EDITORIAL_RULES 9): `near_limit` (P3) ukazuje těsné splnění (motiv těsně za
   oknem, podíl na hranici, pokrytí formulí těsně pod hranicí). Neupravuj stopáž ani názvy, aby nález zmizel
   (T03: tunel posunutý na 60,02 s) – rozhodni výběrem, nebo nález vědomě přijmi.
6. Vědomé přijetí P2/P3: `shots.json → "accepted": [{"code", "clips": [přesně záběry nálezu], "reason",
   "alternatives": [zvažované varianty], "kind": "director_decision" | "source_limitation"}]` (u verze formátu
   `aspects.<a>.accepted`). Jedna položka = jeden konkrétní nález; zástupné znaky, prázdný důvod nebo nadmnožina
   záběrů se odmítnou. P0/P1 přijmout nelze. Verdikt: OK / OK WITH ACCEPTED FINDINGS / NEEDS WORK; přijaté
   nálezy zůstávají v review i v reportu.
