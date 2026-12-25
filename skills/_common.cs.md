<!-- translation-of: _common.md sha256=54c9c93dbca75a0eecaaefa7d4784105b833a6816ec94ec93c4da7d02a6804b6 -->
## Kontext (platí pro všechny skilly Outdoor AI Studio)
- Zdroj tohoto skillu: `{R}/skills/<název>/SKILL.md` (kanonická angličtina; kontrolovaný český překlad `SKILL.cs.md`;
  instalace `python "{R}/tools/install_skills.py" <cíl>`).
- Pravidla: `{R}/AGENTS.md`, režie `{R}/docs/EDITORIAL_RULES.md`, kontrakty `{R}/docs/DATA_CONTRACTS.md`,
  zvuk `docs/AUDIO.md`, QA `docs/QA.md`. Profily: `{R}/studio/profiles/activities.json`, `aspects.json`.
- Znalostní báze: `{R}/knowledge/` – obecná pravidla, aktivity, známá omezení, anonymizované případové studie.
  Poznatek z jednoho filmu není obecné pravidlo (viz knowledge/README.md).
- Profil uživatele (osobní preference, jazyk komunikace): `{CLI} profile show`. Priorita: aktuální výslovné zadání
  uživatele > profil uživatele > obecná režisérská doporučení > výchozí hodnoty. Bez profilu platí obecná
  pravidla. Profil nikdy nepřebije bezpečnostní pravidla, ochranu originálů, nepřepisování výstupů, licence
  hudby, technické požadavky, technické QA ani vizuální kontrolu.
- Nástroj: `{CLI} <příkaz> <projekt>` (Python stdlib + FFmpeg, bez placených API).
  Příkazy: init, ingest, classify, context, maps, pacing, prepare, contact, stills [--ring], plan-camera, beats,
  build-timeline, validate, adapt-aspect, render --profile preview|final [--timeline], qa, review, verify-originals,
  frames, track-sheet, tracks, compare, visual-check, ready, fieldtest, profile, config, doctor.
- JSON měň jen Pythonem (json.load/dump), nikdy sedem. Po změně logiky renderu zvyš TOOL_VERSION a přidej test.
- Technické QA ani review „OK“ nestačí: prohlédni arch finálu a husté snímky scén ze seznamu review a
  posouzení dolož `visual-check` (0.3.1) – bez něj film není READY.
  Film je hotový jen tehdy, když závěrečná brána `{CLI} ready <projekt>` hlásí READY nebo READY WITH KNOWN
  LIMITATIONS (P5.1); výchozí režim Autonomous – na schválení náhledu nečekej (AGENTS.md).
- Originály jen ke čtení; projekt mimo zdrojovou složku. Hotový výstup nepřepisuj (_v2, _v3…).
- Jazyk komunikace: jak uživatel výslovně požádá; jinak `language` z profilu uživatele; jinak jazyk zprávy
  uživatele. Jazyk skillů ho neurčuje a nemění žádné pravidlo.
  Nepředstírej vizuální analýzu ani poslech – hodnoť jen to, co jsi skutečně otevřel.
