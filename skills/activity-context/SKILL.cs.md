---
name: activity-context
description: Rozpozná aktivitu (cyklistika, bikepacking, pěší, vysokohorská, rodinný výlet, město, příroda, kombinace), prostředí a charakter výletu a vybere střihový profil.
---
<!-- translation-of: SKILL.md sha256=dea8a6c04f2d4cefe1ebc676a45b91ce10526af8e4a83254a94220291f0df7e8 -->
# activity-context
## Postup (implementováno: studio/context.py, `{CLI} context <projekt>` → analysis/context.json)
1. Pořadí důkazů: (1) uživatel `project.json → activity` (řetězec nebo směs {"cycling":0.7,"hiking":0.3});
   (2) aktivita u médií (`media_labels.json`, `annotations.media.*.activity`); (3) vizuální indicie z anotací
   (`cues`); (4) fakta výletu: průměrná rychlost z délky trasy (`project.route` / `annotations.trip.route`,
   např. statistika z mapy) a času pořízení, stoupání na km, počet dní; více výletů ve složce se nesčítá.
2. Pixelová „rychlost pohybu“ byla na skutečných klipech vyzkoušena a aktivity NEROZLIŠILA – nepoužívá se.
3. Bez důkazů → profil `mixed` s jistotou `none` (neutrální). Nejasný výsledek nahlas uveď; uživatel může
   aktivitu zadat jedním slovem (`prepare --activity`).
4. Odvozený profil (bikepacking ← cycling, alpine ← hiking) není soupeř rodiče: má-li vlastní důkazy
   (indicie, štítky, více dní, stoupání; ne sdílená rychlost) ≥ 1,0, převezme body rodiče, jinak připadne
   rodiči; sdílený fakt se počítá jednou (od 0.2.2). Nesouvisející aktivity se nesčítají → dál `mixed`.
5. Kombinované výlety: směs profilů (vážený průměr limitů a tempa); per-médium aktivita se zachová.
6. 0.3.1 (T03): brašny samy nejsou důkaz vícedenního putování – i jednodenní okruh jezdí s brašnami. Body
   brašen připadnou bikepackingu jen s důkazem přenocování: indicie `tent` / `camp` / `overnight_gear`, nebo
   data pořízení ve DNECH PO SOBĚ. Jinak jsou indicií cyklistiky (evidence to uvede). Samotné různé dny
   pořízení nejsou vícedenní výprava: dny s mezerou (So + Po) i samostatné výlety ve stejné složce se
   neslučují (`facts.consecutive_days`). Zadání uživatele má vždy přednost.
