---
name: video-vision
description: Vytvoří časované kontaktní listy z 360° videí a skutečně je vizuálně analyzuje do annotations.json (motivy, hodnocení, rušivé prvky, zakrytí, hlavní motiv).
---
<!-- translation-of: SKILL.md sha256=843b90fca10315435a295432f4c8f552cb72647be15178c390a95e1ce634c119 -->
# video-vision
## Postup
1. `{CLI} contact <projekt> [--step 4] [--only <id>...]` → `analysis/contact/`. Řádek = čas, sloupce yaw 0, 60, 120, 180, -120, -60.
2. Kandidáty ověř: `{CLI} stills <projekt> <media_id> <t> --views="yaw,pitch,hfov;…"` (záporné úhly i `--views -40,0,95;…`) – vždy OBA konce záběru.
   Celé okolí najednou (0.3.1): `{CLI} stills <projekt> <media_id> <t> --ring 6 [--ring-pitch "0,45,-45"]
   [--hfov 100] [--aspect 9:16]` → N pohledů dokola od směru jízdy (`travel_yaw`) v cílovém poměru stran,
   případně i řady vzhůru/dolů (místo vlastních pomocných skriptů).
3. Zapiš `analysis/annotations.json` (DATA_CONTRACTS) jen z toho, co jsi viděl:
   - media: `cues` (bicycle, handlebar, hiking_poles, children, old_town …), `environment`, `occluders`
     [{yaw:[od,do], pitch:[lo,hi], what, is_subject_body}], `avoid` (slunce/flare), `subjects`, `available_views`.
     Polohu na sféře spočítej: yaw = view_yaw + (x/šířka − 0,5)·hfov (ne yaw pohledu!).
   - clips (klíč `<media_id>@<src_in po 0,5 s>` nebo `<media_id>@photo`): `motifs` (konkrétní opakovatelné prvky –
     tunel, most, kříž, konkrétní štít; NE „hory/les“), `aesthetic`, `story`, `environment_interest`,
     `composition`, `technical` (0–5), `distractors` [{type, area, role, covers_subject}], `subject`, `subject_box`.
   - `leitmotifs`: cíl/dominanta výletu, která se smí vracet. `timelines.<stem>.clips.<id>`: rámování konkrétní verze.
   - 0.3.1 u médií 360: `travel_yaw` (směr jízdy/chůze na sféře) – u statické scény `"motion": "static"` +
     `reference_yaw` (neutrální reference: čelo kamery, hlavní motiv) nebo nic (= neznámý; neodhaduj).
   - 0.3.1 u použitých klipů: vizuální formule SKUTEČNÉHO výřezu ve filmu `look` {dir forward|side|back|up|down,
     fg [popředí], main [hlavní motivy – víc hodnot je v pořádku], depth near|mid|far, uncertain [pole]};
     nejistotu zapiš `"unknown"` nebo do `uncertain`. Formule platí pro poměr stran projektu; jiný formát má
     vlastní `looks: {"9:16": {…}}` (užší rám = jiný obraz). Slovník: DATA_CONTRACTS. Popisuj, co je VIDĚT
     na snímku finálního výřezu, ne název místa. `views_considered: [{yaw, pitch, note}]` = které další
     existující pohledy jsi zvážil a proč ne.
   - 0.3.2 – typy: `trip.route` objekt {distance_km, ascent_m, duration_h}, `subject` objekt {yaw, pitch, kind}
     (slovní popis jen do `note`), hodnocení čísla 0–5, `subject_box` 4 čísla 0–1. Po zápisu spusť
     `{CLI} validate <projekt> --annotations`: neplatný typ zastaví context / review / stills / adapt-aspect /
     tracks a vypíše všechny chyby najednou (pole, očekávaný a skutečný typ, příklad). Soubor se sám nemění.
4. Časové anotace (0.3.0) – pohyblivé objekty (osoba, tělo/ruka/brašna u kamery bez zamčeného směru, slunce)
   a popředí: `{CLI} track-sheet <projekt> <media_id> --times 12.5:15.5:1 --yaw -170,10 --pitch -70,50 --step 15`
   → ekvirektangulární snímky v čase ZDROJE s mřížkou yaw/pitch (yaw/pitch odečti přímo z mřížky, žádný přepočet
   z pohledu). Zapiš `media.<id>.tracks[]` (DATA_CONTRACTS): role subject/occluder/avoid/foreground, kind
   person (horní okraj boxu = temeno hlavy)/group/body/object/sun, klíče `{t, yaw, pitch, half_w, half_h, conf}`
   po ~1–2 s na použitém úseku (+ okraje), `max_gap_s`, `confidence`. Popředí: `surface` + kontextová `value`
   depth (vede do hloubky) / story (nese příběh) / neutral / clutter – žádný povrch není zakázaný sám o sobě.
   Nepravidelnou plochu (svažité sněhové pole) zapiš jako `boxes`. Klip může jmenovat motiv `"track": "<id>"`
   (např. skupina). Přidání se zálohou: `{CLI} tracks <projekt> --add stopy.json` (kontrola: `{CLI} tracks <projekt>`).
   0.3.3: stopy se ukládají i do `analysis/tracks/_store.json` a po přepisu annotations.json skriptem se obnoví;
   záměrně odstranit `--remove MEDIA:ID --reason …`, opravit `--replace`. Box osoby (`kind: person`) = CELÁ
   postava od temene po kola/chodidla, ne jen hlava (box na hlavu dává falešné `head_cut`); samotná hlava =
   `kind: object`. Klíče klipů piš přesně na mřížce 0,5 s s jedním desetinným místem (`@18.5`, `@18.0`);
   `validate --annotations` jinak vypíše varování s opravou. track-sheet s mnoha časy si dávky rozdělí sám.
   Ověřeno T02: statický yaw z „pohled + posun“ byl o 25° vedle; track-sheet to odstranil.
5. Uveď, kdo a kdy hodnotil (`rated_by`). Bez skutečného obrazu NEHODNOŤ – review pak hlásí chybějící složky.
