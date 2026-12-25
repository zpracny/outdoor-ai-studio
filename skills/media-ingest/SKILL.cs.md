---
name: media-ingest
description: Katalogizuje média výletu (probe, fingerprint, druh média podle obsahu a metadat, projekce, orientace, čas pořízení) do media.json.
---
<!-- translation-of: SKILL.md sha256=b71441d18be43826dd93e5c761ae2e6265b1185d31fcef56baaeed8d908b3ad1 -->
# media-ingest
## Postup
1. `{CLI} ingest <projekt>` → `media.json` (fingerprint, probe, `kind` + `kind_confidence` + `kind_evidence`).
   Druhy: video_360, video_flat, map_animation, photo, photo_360, graphic, audio_music, audio_field, unknown.
2. Rozpoznání (studio/classify.py, implementováno a testováno): 360 = spherical metadata / XMP GPano / test
   švu (levý a pravý okraj navazují) ; foto = EXIF fotoaparátu ; grafika = mnoho shodných sousedních pixelů ;
   mapová animace = statické pixely mezi snímky + bez zvuku + bez značky kamery. Název souboru je jen slabá
   indicie. 3D průlety mapou jsou pixelově nerozlišitelné od kamery → `low`, ověř na kontaktním listu.
3. Uživatel/agent může druh vynutit: `media_labels.json` {"labels":[{"match": "<id|glob>", "kind", "activity",
   "exclude", "note"}]} → `classify <projekt>` (cache dle fingerprintu, `--force` přepočítá).
4. Nepodporované formáty (např. DNG) nahlas oznam. `missing_kinds` = co ve výletu chybí (např. bez map).
5. Ochrana originálů: `{CLI} verify-originals <projekt>`. GPS/lokace z metadat se do media.json nekopíruje.
6. Stejné číslo záběru dvakrát = duplicitní export → použij jeden. Přesunuté originály najdi, re-ingestuj a
   porovnej fingerprinty; nic nemaž ani nepřesouvej.
7. 0.3.2 – `ingest` vypíše VAROVÁNÍ ZDROJŮ (`media.json → duplicates`, `source_warnings`); nic se nevyřazuje samo:
   - duplicity: `certain` (shodný obsah, plný SHA-256) → `duplicate_of`; `probable` (stejný záznam v jiném exportu:
     čas ±1 s, délka ±0,1 s, rozměr, téměř shodné snímky) → `possible_duplicate_of` + doporučení kvalitnější
     varianty; `similar` = jen vizuální podobnost. Rozhodni sám a vyřazení zapiš `media_labels.json exclude`.
   - `projection_warning: resolution_outlier` = 360 záznam s nižším rozlišením než ostatní ve složce – varovný
     signál možného neúplného záznamu (ostrý jen výsek), NE důkaz. Sektory ověř vizuálně (`stills --ring 6`,
     `--views`), nevhodné směry zapiš do `occluders` / `avoid`. `stills … --sectors` je jen experimentální údaj
     (uloží se do `analysis/sector_profiles.json`), nerozhoduje a neomezuje směry kamery.
   - Arch fotek `contact/photos.jpg` (víc fotek → `photos_p02.jpg` …) obsahuje celé fotky; `contact/index.json →
     photos` říká, na kterém archu a v které buňce je každá fotka, `photos_failed` = nedekódované.
