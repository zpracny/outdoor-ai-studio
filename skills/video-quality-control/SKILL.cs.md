---
name: video-quality-control
description: Nezávisle kontroluje technickou kvalitu i režii vyrenderovaného filmu (QA + review + vizuální kontrola), verdikt READY / NOT READY.
---
<!-- translation-of: SKILL.md sha256=9beba0e4e5e4f2ef19a86052761c4da93673c195562bf5c3a16e8cca4902a22e -->
# video-quality-control
## Postup
1. `{CLI} qa <projekt> --profile preview|final [--timeline …] [--video …]` – 0.3.2: bez `--timeline` použije
   neměnný snímek timeline z manifestu renderu videa; se zadanou timeline ověří shodu s renderem
   (`timeline_matches_render`, P1). Bez `--video` vybere render, který vznikl z obsahu kontrolované timeline
   (otisk sha256); podle ROZMĚRU (0.3.0) jen u renderů před 0.3.2 bez manifestu – s poznámkou v `limitations`. `{CLI} validate <projekt> --timeline timeline_9x16.json` – technika (rozměry, kodeky, FPS, délka, dekódování,
   loudness, true peak, černé snímky, originály).
2. `{CLI} review <projekt> [--timeline …] --video <mp4>` – režie: pohyb kamery v čase, zakrytí, ořez motivu
   fotek, mapy, opakování, tempo, síla úvodu/vyvrcholení.
3. Otevři `qa/<video>_frames.jpg` a husté snímky pohybů (0,25 s) a skutečně zhodnoť. Husté snímky:
   `{CLI} frames <video> --interval 0.25 [--start s --end s] [--cols 8 --rows 8 --width 320]` → `qa/` projektu,
   každý snímek se skutečným časem, delší úsek po stránkách, nikdy nepřepisuje (od 0.2.2). Automatické metriky
   nenahrazují zhlédnutí ani poslech – neprovedené uveď.
4. P0–P3 dle docs/QA.md; READY jen bez P0/P1.
4a. 0.3.1 – vizuální kontrola je POVINNÁ a dokládá se (automatické review ji nenahrazuje, verdikt review „OK“ je
   jen automatická kontrola). Čtyři oddělené kroky:
   (1) arch z TOHOTO renderu: `{CLI} frames <video> --interval 1` (vznikne i `.sheet.json` = důkaz původu);
   (2) skutečné posouzení: prohlédni ho a zapiš, co je vidět, s časy –
       `{CLI} visual-check <projekt> --video <mp4> --timeline <tl> --sheets <archy> [--dense <husté archy>]
       --verdict ok|issues|accepted --observations "38,5 s špička páky u pravého okraje; 58–64 s betonová zeď…"`;
   (3) opravy: verdikt `issues` → oprav (nová verze), nový render, `--fixes "co a jak"`;
   (4) kontrola finálu po opravách: nový arch a `visual-check` přímo na dodávaném videu.
   Husté snímky (0,25–0,5 s) problémových scén: review je vypíše i s příkazy (`HUSTÁ VIZUÁLNÍ KONTROLA`: pohyb
   kamery, pohyblivý motiv, okluder u okraje, nálezy, monotónní úseky). Pouhá existence souboru není kontrola;
   arch z jiného renderu se odmítne. `{CLI} visual-check <projekt> --video <mp4>` bez `--verdict` vypíše stav a
   připravenost: READY jen s TECH PASS, review OK a doloženým posouzením; bez něj NOT READY, s přijatými nálezy
   nebo chybějícími hustými snímky READY WITH KNOWN LIMITATIONS. Technické QA zůstává samostatné.
4b. P5.1 – závazná závěrečná brána: `{CLI} ready <projekt> [--video <finál>] [--fallback-note …]` spojí technické
   QA tohoto videa, review a doloženou vizuální kontrolu a přidá: video vzniklo příkazem `render`, jde o render
   `final` a záznam QA k němu patří. Exit 0 = READY / READY WITH KNOWN LIMITATIONS, exit 1 = NOT READY; záznam
   `qa/ready_<video>.json`. Štítek uveď v reportu; film NOT READY se nikdy nevydává za hotový. Zvukový režim:
   s `audio_mode: silent` QA místo cílů hlasitosti ověří digitální ticho (`audio_silent_as_requested`); tichý mix,
   o který nikdo nežádal, neprojde kontrolou `no_unrequested_silence` (P1).
5. Každý výstup (každý poměr stran) má vlastní technické QA (`qa_<video>.json`), review a obrazové hodnocení.
   Srovnání před/po u opravených záběrů: `{CLI} compare <projekt> --before A.json --after B.json --clips s02,s05`
   → `compare/` (jen problémové záběry, nikdy celý referenční film).
6. Při terénním testu ohodnoť film 1–5 (`fieldtest rate --by agent --scene-selection --composition --camera
   --diversity --dramaturgy --technical`) a každý poznatek zařaď do kategorie (skill_gap, implementation_bug,
   agent_decision, source_limitation, user_preference). Hodnocení uživatele má přednost. Více výstupů:
   `fieldtest output <projekt> 9x16 --aspect 9:16 --timeline … --video …` a `fieldtest rate … --output 9x16
   [--overall 3.7] [--independent]` (nezávislá kontrola po dokončení se nepočítá jako zásah).
