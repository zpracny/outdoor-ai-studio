---
name: 360-virtual-camera
description: Navrhne a ověří pohyb virtuální kamery v 360° klipu v čase: motivované otočení, plynulý rozjezd/dojezd, úhlová rychlost, setrvání na cíli, horizont, FOV podle poměru stran, zakrytí a deformace osob.
---
<!-- translation-of: SKILL.md sha256=d8514d4129093b6a685927e067fc435b1a4af4ce32913db36364b58cf302736f -->
# 360-virtual-camera
## Princip
Pohyb není povinný – statická kompozice je často nejlepší. Pohyb jen motivovaný (osoba ukazuje, cesta zatáčí,
odhalení výhledu) a jen tam, kde ho montáž umožňuje.

## Nástroje (implementováno, studio/camera.py)
- `{CLI} plan-camera <projekt> --start "yaw,pitch,hfov" --target "yaw,pitch,hfov" --duration <s> [--available <s>]`
  Úhly mohou být i záporné, lze psát `--start -125,33,118` i `--start="-125,33,118"` (od 0.2.2; platí i pro `--target` a `stills --views`).
  → keyframes s výdrží na začátku, pohybem (ease `smoother` = nulová rychlost i zrychlení na koncích) a
  výdrží na cíli; délku pohybu spočítá z limitů profilu. Když se nevejde: doporučí delší záběr (zdroj to
  dovoluje) nebo statický pohled – nikdy potichu nezrychlí. `--reveal` = odhalení krajiny (zvednutí ≤ 12°).
- `refine_target` posune cíl (±20° yaw, max +8° pitch, mírně užší FOV) mimo zakryté výseče / slunce.
- `{CLI} review` měří každý pohyb v čase: špičková rychlost a zrychlení v šířkách záběru/s (nezávislé na FOV
  i poměru stran), výdrž na začátku/konci, stop-and-go, počet pohybů za minutu, náklon (roll), pitch v krajině,
  přirozený hfov pro třídu a formát, zakrytí cílové kompozice, deformace osoby u okraje (> 38° od středu).
  Pomalý drift (≤ 0,15 šířky/s) se jako pohyb s výdrží nehodnotí.
- Limity jsou v profilu aktivity (`studio/profiles/activities.json`, `camera`), pro projekt lze přepsat
  `project.json → profile_overrides`. Jsou to komfortní doporučení (P2), ne zákaz: uživatelé v praxi schválili i rychlejší
  otočení; individuální toleranci uvádí profil uživatele (`{CLI} profile show` → `camera`).
- Ověření na renderu: `rendered_activity` / `activity_smoothness` (časový průběh změny obrazu, špičky) a husté
  snímky po 0,25 s – statické snímky nestačí.

## Pravidla
1. Keyframes `{t_s, yaw, pitch, roll, hfov, ease?, yaw_path?, arc_pitch?}`, čas relativně ke klipu; yaw nejkratší cestou přes ±180°.
2. FFmpeg v360 sčítá rotace → render používá reset_rot=1. Animace stojí ~3–12 s výpočtu na 1 s.
3. Osoba z blízké montáže: pitch +25…+36, hfov 110–120 (16:9) – helma celá v obraze; ověř oba konce.
   0.3.3: náklon kamery na osobu (i pitch 40–45 u nízké montáže) review nepovažuje za pohled „up“, když je osoba
   (`subject` nebo stopa) ve výřezu; `look_dir_measured` u takového záběru proto nečekej.
4. Po renderu zkontroluj první a poslední snímek a hustou sekvenci pohybu (zakrytí rukou/pákou, slunce).
5. Směr pohledu volí obsah, ne zvyk (0.3.1): boční pohled na dominantní motiv (údolí, skalní stěna, řeka,
   pohled zpět na ujetou cestu) bývá silnější než další pohled vpřed na silnici. Nevynucuj ho – rozhodni
   podle `views_considered` (360-scene-explorer) a sekvenční rozmanitosti (shot-diversity).

## Časová kontrola a sledování osoby (0.3.0, studio/tracks.py)
- Se stopami (`tracks`) review vzorkuje celý záběr po 0,25 s v čase zdroje `src_in + t` a v POMĚRU STRAN timeline:
  `subject_leaves_frame` / `subject_cut_by_edge` (P2), `subject_drifts_to_edge` (P3), `head_cut` (P2, temeno nad
  horním okrajem), `group_does_not_fit` (P2), `subject_dominates` (P3, záda/batoh vyplňují obraz),
  `occluded_during_shot`, `transit_through_body` (P2, otočení přes tělo/ruku/brašnu), `avoid_in_frame`,
  `subject_unknown` / `subject_uncertain` (P3 – poloha mimo klíče, mezera > max_gap_s nebo nízká jistota se nikdy
  neodhaduje). Bez stop platí beze změny kontroly 0.2.x (zpětná kompatibilita).
- Záměrné otočení od osoby k výhledu (čistý úhel > ½ hfov) je přechod: motiv se hodnotí jen dokud na něm
  kamera stojí; jeho odchod z obrazu je smysl záběru.
- Jemné sledování (`tracks.plan_follow`): nejdřív statický pohled, který drží osobu celý záběr (`compose_static`);
  sledování jen když statika nestačí – klidová zóna, vyhlazení ~1,5 s, JEDEN plynulý přejezd, limity profilu.
  Osoba jdoucí tam a zpět nebo přejezd mimo limity = odmítnuto (statický kompromis / jiný úsek / jiný záběr).
  Nikdy nervózní kamera.
- Průchod přes tělo: `arc_pitch` u cílového keyframu zvedne pohled po oblouku nad tělem během jednoho pohybu
  (bez zastavení); kompromis = víc oblohy (T01: oblouk 30° odstranil ruku a brašnu, ale přejel přes oblohu se
  sluncem) → často lepší střih místo otočení.