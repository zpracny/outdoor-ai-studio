---
name: color-grading
description: Sjednotí expozici, kontrast a barvy záběrů a fotek přirozeně, bez stylizace.
---
<!-- translation-of: SKILL.md sha256=b0ec02225c183c666e9a4cee72dc9d27cb9a0ad3de16796854016f21cc34e783 -->
# color-grading
## Postup
1. Změř záběry (signalstats YAVG/YLOW/YHIGH/SATAVG na středních snímcích) a najdi odlehlé (přepal, vybledlé, tmavé fotky).
2. Korekce per klip `grade: {brightness, contrast, saturation, gamma}` (render: ffmpeg eq; validátor povolí
   jas ±0,15, kontrast 0,8–1,25, sytost 0,7–1,3, gamma 0,8–1,25). Doporučeno držet se menších hodnot
   (jas ±0,05, sytost 0,9–1,25) a ověřit, že krajina zůstane přirozená.
3. Po renderu změř znovu (rozptyl jasu se má zmenšit) a prohlédni sousední záběry.
