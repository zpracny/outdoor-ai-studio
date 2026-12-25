---
name: media-chronology
description: Rekonstruuje pořadí záběrů a fotek výletu podle času pořízení a obsahu, rozdělí zdroj na samostatné výlety, označí nejistotu.
---
<!-- translation-of: SKILL.md sha256=964dbf84b8a6b566c08995e288532e329a5d50c0a3dbc5260bbec400c22934fd -->
# media-chronology
## Postup
1. Vstup `media.json` (capture_time). Video Insta360: čas z názvu (hodiny kamery), UTC tag zvlášť; foto: EXIF s offsetem.
2. Hodiny zařízení se liší (Phase 0: kamera vs. telefon až 1 h) – ověř obsahem (stejné místo na fotce i ve videu).
3. Zdrojová složka může obsahovat více výletů: mezera > 2 dny = jiný výlet (`context` → `trips_in_source`).
   Neslučuj bez souhlasu uživatele.
4. Ulož `analysis/chronology.json`: pořadí, offsety, jistota, důkazy. Nezaměňuj čas exportu za čas pořízení.
