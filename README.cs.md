<!-- translation-of: README.md sha256=3bfa2442216993ae65792ed347fc0ee923c69dcd8221b7090103214b73f3d8a8 -->
# Outdoor AI Studio

**Ze surových záběrů z výletu filmový cestopis – s pomocí AI agentů.**

Outdoor AI Studio je **framework pro střih videa s pomocí AI** zaměřený na outdoorové a cestovní filmy: kolo,
bikepacking, pěší a vysokohorská turistika, rodinné výlety, města a příroda. Ze složky s 360° videi Insta360,
klasickými videi, fotkami a mapovými animacemi vytvoří hotový film s režií v poměru 16:9, 9:16 nebo 1:1.

**Není** to vlastní trénovaný model AI a **není** to samostatná aplikace. Vizuální úsudek – které scény jsou silné,
kam namířit virtuální kameru, jak postavit příběh – dělá externí AI agent, který umí prohlížet obrázky (prakticky
použitý: **Claude Code**). Outdoor AI Studio tomuto agentovi dává 20 skillů, režisérská pravidla a deterministickou
sadu nástrojů v Pythonu a FFmpeg, která měří, renderuje a kontroluje všechno, o čem agent rozhodne.

> **Public Preview.** Jde o ranou veřejnou verzi (0.4.x), ne o verzi 1.0 a ne o produkt připravený pro ostrý provoz.
> Kvalita výběru scén a režie závisí na schopnostech použitého AI agenta; ne každá funkce funguje s každým agentem
> (viz tabulku stavu a [docs/LIMITATIONS.md](docs/LIMITATIONS.md)).

**Hlavní rysy:** 360° video (Insta360) s plánovanou virtuální kamerou · kolo, bikepacking a pěší turistika ·
klasické video a fotky · hotové mapové animace · samostatně režírovaný film pro každý poměr stran (16:9, 9:16, 1:1) ·
render lokálně přes FFmpeg · originály se nikdy nemění · média předávaná poskytovateli AI jsou omezená a auditovaná
([docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md)).

| | |
|---|---|
| Stav | **0.4.0 – Public Preview**: raná veřejná verze, ne 1.0 a ne pro ostrý provoz |
| Renderovací engine | `RENDER_VERSION` 0.2.1 |
| Ověřené prostředí | Windows 11, Python 3.13, FFmpeg 9.1 (gyan.dev full build), Claude Code |
| Částečně ověřeno | Codex CLI 0.179.0 – instalace skillů, vizuální analýza a základní práce s nástroji (jen syntetická testovací média) |
| Neověřeno | Codex: úplný úspěšný pracovní postup a režie skutečného 360° filmu; Linux (v CI na Ubuntu procházejí jen automatické testy; žádný skutečný film), macOS |
| AI agenti | **Claude Code**: podporovaný, použitý u všech filmů z terénních testů, s technickou ochranou předávání médií (hooky). **Codex**: částečně ověřený, jeho média nelze technicky omezit – **na skutečné záběry ho nedoporučujeme** ([docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md)) |
| Licence | [Apache License 2.0](LICENSE) pro kód nástroje, skilly a dokumentaci ([NOTICE](NOTICE)); nevztahuje se na tvá média, filmy, hudbu ani mapy |

## Co umí
- **Katalogizuje média** výletu: probe, otisk, druh média podle obsahu a metadat (360° video, ploché video,
  fotka, mapová animace, grafika, hudba), projekce, orientace a čas pořízení; rozdělí je podle dní a nejisté
  případy označí, místo aby hádal.
- **Připraví materiál pro vizuální analýzu**: časované kontaktní listy 360° klipů v několika směrech pohledu,
  archy fotek, snímky v různých směrech kolem celé sféry a časové archy pro pohybující se osoby.
- **Nechá agenta režírovat film**: agent prohlédne archy a do `annotations.json` zapíše, co skutečně viděl (motivy,
  hodnocení, rušivé prvky, zakryté výseče, hlavní motiv, osoby v čase).
- **Naplánuje virtuální kameru** uvnitř každého 360° klipu: motivovaná, plynulá otočení s rozjezdem a dojezdem,
  výdrž na cíli, horizont a zorné pole podle poměru stran, žádné fyzicky nemožné pohledy.
- **Sestaví ověřenou timeline** v cílové délce a **vyrenderuje** náhled a finální MP4 z originálů
  (FFmpeg `v360`, fotky s decentní výplní, mapové animace bez ořezu, hudba a normalizace hlasitosti).
- **Automaticky zkontroluje režii** (rychlost kamery v čase, zakrytí, useknuté osoby, opakování, monotónnost,
  úvod, vyvrcholení a závěr, tempo) a spustí **technické QA** (délka, snímky, kodeky, hlasitost, černé snímky,
  nezměněné originály).
- **Vyžaduje doloženou vizuální kontrolu** finálního filmu, než ho označí za READY.
- **Nikdy nesahá na originály**: zdroje jsou jen ke čtení, výstupy se nikdy nepřepisují (`_v2`, `_v3`, …).

## Typické použití
- 40–90 s klip pro sociální sítě nebo 2–3 min film z jednoho dne 360° záběrů z kola.
- Vícedenní horský přechod vyprávěný jako příběh se skutečným vyvrcholením a přirozeným závěrem.
- Samostatná vertikální verze (9:16) s vlastní režií pro formát, ne jen ořez z 16:9.
- Film z výletu, který kombinuje 360° klipy, fotky z telefonu a hotovou animaci trasy (například
  z TrailMetrics).

## Jak spolupracuje agent, Python a FFmpeg

| Část | Role |
|---|---|
| **AI agent** (Claude Code; Codex částečně ověřen) | čte skilly, prohlíží kontaktní listy, zapisuje anotace, volí scény, příběh, kameru a hudbu, rozhoduje o nálezech, provádí vizuální kontrolu |
| **20 skillů** (`skills/`) a režisérská pravidla (`docs/EDITORIAL_RULES.md`) | postup a obecná pravidla, kterými se agent řídí |
| **Nástroje v Pythonu** (`run_studio.py`, `studio/`, jen standardní knihovna) | katalog, kontaktní listy, měření, plán kamery, kontrola timeline, review, QA, záznamy |
| **FFmpeg / ffprobe** | dekódování, převod 360° projekce (`v360`), render, hlasitost, analýza |
| **Profil uživatele** (volitelný, `profiles/`) | jazyk uživatele a jeho osobní vkus; nikdy nepřebíjí bezpečnostní ani technická pravidla |

```mermaid
flowchart LR
  A[Zdrojová média] --> B[Katalogizace<br/>media-ingest]
  B --> C[Vizuální analýza<br/>AI agentem]
  C --> D[Anotace]
  D --> E[Výběr scén]
  E --> F[Dramaturgie]
  F --> G[Virtuální kamera]
  G --> H[Timeline]
  H --> I[Render FFmpeg]
  I --> J[Technické a<br/>vizuální QA]
  J --> K[Finální film]
  J -. nálezy .-> E
```

Podrobnosti: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) a [docs/SKILLS.md](docs/SKILLS.md).

## Jak fungují skilly
- **Co je skill.** Skill je soubor s instrukcemi v Markdownu (`skills/<název>/SKILL.md`). Instalátor zkopíruje
  20 skillů do `<pracovní složka>\.claude\skills`, odkud je načítá Claude Code.
- **Kdo vede.** Film vede skill `outdoor-video-director`. Ostatní volá, když jsou potřeba:
  - katalog a chronologie;
  - vizuální analýza kontaktních listů;
  - příběh, tempo a rozmanitost;
  - virtuální kamera a poměr stran;
  - fotky a mapy;
  - zvuk a barvy;
  - kontrola kvality.
- **Co s nimi agent dělá.** Skill agentovi říká, které příkazy `run_studio.py` spustit, na co se dívat a co
  zaznamenat (například `annotations.json`, `shots.json`). Skill sám žádný kód nespouští. Každé rozhodnutí kontroluje
  nástroj: validace timeline, review a technické QA. Jestli je film hotový, rozhoduje závěrečná brána `ready`.
- **Odebrání.** `tools/uninstall.py` odebere jen skilly, které sám nainstaloval a které od instalace nikdo nezměnil.
- **Codex.** S `--codex` instalátor zkopíruje skilly také do `<pracovní složka>\.agents\skills`. Codex na skutečné
  záběry nedoporučujeme (viz tabulka stavu).

Přehled všech 20 skillů: [docs/SKILLS.md](docs/SKILLS.md).

## Instalace (stručně)
Požadavky: Windows 11, Python 3.10+ (žádné balíčky z pip), FFmpeg + ffprobe s filtrem `v360`, AI agent, který umí
číst obrázky (Claude Code).

```
winget install Python.Python.3.13
winget install Gyan.FFmpeg
powershell -ExecutionPolicy Bypass -File <složka nástroje>\install.ps1 -ProjectsDir <složka projektů> -Workspace <pracovní složka>
```
Instalátor zkontroluje prostředí, zapíše konfiguraci jen tehdy, když žádná neexistuje, nainstaluje skilly pro
Claude Code do `<pracovní složka>\.claude\skills` a ochranu předávání médií (originály a zvuk se poskytovateli AI
nikdy neposílají, kontaktní archy jen ze schválených složek, každá příloha se audituje). Nepotřebuje práva správce
a lze ho bezpečně spustit znovu; `python tools/uninstall.py --workspace <pracovní složka>` odebere jen to, co
přidal. Úplný návod: [INSTALL.md](INSTALL.md).

## První film
1. Nainstaluj nástroj (výše) a spusť `python run_studio.py doctor`. Musí skončit
   `RESULT: OK` (česky `VÝSLEDEK: OK`).
2. Média jednoho výletu dej do jedné složky. Může jít o 360° MP4 exportované z Insta360 Studia, videa a fotky z
   telefonu a volitelně hotové mapové animace a hudbu, ke které máš práva. Složka se jen čte.
3. Otevři novou relaci Claude Code v pracovní složce a ověř, že nabízí skill `outdoor-video-director`.
4. Napiš minimální prompt níže. Agent:
   - založí projekt;
   - prohlédne kontaktní listy a sestaví příběh a kameru;
   - vyrenderuje a zkontroluje náhled;
   - vyrenderuje `output\final.mp4`.
5. Film je hotový, jen když závěrečná brána `ready` řekne READY (nebo READY WITH KNOWN LIMITATIONS). Film si vždy
   pusť a posuď: agent hudbu neslyší a vkus je na tobě.

Krok za krokem, s výstupy a tím, kde je najdeš: [QUICKSTART.cs.md](QUICKSTART.cs.md).

## Minimální prompt
Otevři novou relaci Claude Code v pracovní složce a napiš:

```
Použij Outdoor AI Studio. Zdroj: D:\Výlety\<složka výletu>. Poměr stran: 16:9.
```

To stačí: agent navrhne délku z materiálu, rozpozná aktivitu, vyrenderuje maximální rozlišení pro daný poměr
stran, film sám zkontroluje a opraví (režim Autonomous, výchozí; `Mode: Interactive` pro posouzení náhledu
předem) a vypíše své předpoklady i výsledek závěrečné brány `ready`. Další příklady: [QUICKSTART.cs.md](QUICKSTART.cs.md).

## Příklady
```
Použij Outdoor AI Studio. Zdroj: D:\Výlety\Hory-2025. Délka: 3 min. Poměr stran: 16:9.
Použij Outdoor AI Studio. Zdroj: D:\Výlety\Den-na-kole. Poměr stran: 9:16. Aktivita: kolo. Přání: víc výhledů, méně mapy.
Použij Outdoor AI Studio. Zdroj: D:\Výlety\Pobřeží. Délka: 60 s. Poměr stran: 1:1. Hudba: D:\Hudba\track.mp3 (mám práva).
```
Nástroje lze použít i přímo, například `python run_studio.py prepare <projekt> --source <složka>
--aspect 16:9` nebo `python run_studio.py --help`.

## Podporované formáty
- **Vstup:** video `.mp4`, `.mov`, `.m4v` (spojené ekvirektangulární 360° z Insta360 Studio, nebo ploché);
  fotky `.jpg`, `.jpeg`, `.png` (`.heic`, pokud ho build FFmpeg dekóduje – na skutečném materiálu netestováno);
  zvuk `.mp3`, `.wav`, `.m4a`, `.aac`, `.ogg`, `.oga`, `.flac`, `.opus`; mapové animace jako hotová videa.
- **Nepodporováno:** surové soubory `.insv` / `.insp` (nejdřív je exportuj z Insta360 Studio) a 360° fotky
  v timeline (rozpoznají se, ale nerenderují).
- **Výstup:** MP4, H.264 + AAC 48 kHz stereo, 30 fps (výchozí), SDR Rec.709; 16:9 1920×1080, 9:16 1080×1920, 1:1 1080×1080
  (nejvýš Full HD); náhled v poloviční velikosti.

Podrobnosti: [docs/SUPPORTED_MEDIA.md](docs/SUPPORTED_MEDIA.md).

## Hardware
Navrženo pro běžný počítač s integrovanou grafikou. Měřeno na Intel Core i5-8500 s 32 GB RAM a Intel UHD 630:
dekódování 8K HEVC ≈ 1× reálný čas na CPU, ≈ 2.4× s Intel Quick Sync (QSV). Render animovaného 360° záběru trvá
zhruba 3–12 s na sekundu filmu; náhled je rychlejší než finál.
- QSV je volitelné; bez něj vše běží na CPU (`libx264`).
- Samostatná grafická karta není potřeba a nepoužívá se.
- Minimální RAM a CPU nebyly stanoveny; měřená je jen konfigurace výše.
- Disk: renderované segmenty se ukládají do cache ve složce každého projektu.

## Stav schopností
Prakticky ověřeno = použito na skutečných výletech v terénních testech (šest filmů, Claude Code, Windows 11).

| Stav | Schopnosti |
|---|---|
| **Prakticky ověřeno** | katalogizace a druhy médií 360° videa, fotek a mapových animací; kontaktní listy a vizuální analýza agentem; rozpoznání aktivity u kola a vysokohorské turistiky; plán virtuální kamery a časové stopy osob; filmy 16:9 o délce 40–180 s; samostatně režírovaná verze 9:16; review, technické QA a doložená vizuální kontrola; hudba s ověřenými licencemi CC; hotové mapové animace TrailMetrics; instalace na jiný disk a profil uživatele |
| **Ověřeno jen na syntetických testovacích médiích** (nejde o terénní test) | čistá instalace z veřejného exportu s Claude Code a Codexem; Codex: instalace skillů, vizuální analýza a základní práce s nástroji |
| **Implementováno, ověřeno jen automatickými testy** | výstup 1:1 (renderován jen v regresních testech); rozpoznání duplicitních zdrojů; kontrola vstupních cest; konfigurace, doctor a instalátor na čistém profilu Windows |
| **Experimentální** | anizotropie sektorů neúplně zaznamenaných 360° klipů; odhad délky `--duration auto` (kalibrováno na 2 filmech); prahy monotónnosti vizuálních formulí (`proposed`) |
| **Zatím neověřeno** | Codex: úplný úspěšný pracovní postup a režie skutečného 360° filmu; Linux (nad rámec automatických testů v CI) a macOS; video z telefonu se zvukem; HEIC; hudba umístěná ve zdrojové složce; rodinné výlety, města a příroda; kombinované aktivity; filmy delší než 3 min |
| **Neimplementováno** | 360° fotky v timeline; neuronové / automatické sledování objektů (osoby se sledují z anotací agenta); surové soubory `.insv`; tone mapping HDR; podržení posledního snímku ploché mapové animace; hlášky CLI v jiných jazycích než angličtině a češtině |
| **Plánováno** | 360° fotky; film ze skutečného výletu s Codexem |

Vizuální rozhodnutí dělá AI agent. Nástroje nemají vlastní neuronový model a bez agenta neumějí posoudit estetiku.
Agent hudbu neslyší: tempo a doby se měří, vkus musí posoudit uživatel.

## Testy
`python tools/run_tests.py` vypisuje úspěšné, neúspěšné a přeskočené testy zvlášť a přeskočený test nikdy
nepočítá jako úspěšný. Některé testy potřebují soukromé referenční projekty původního vývojového počítače;
veřejná kopie je přeskočí s uvedením důvodu. Výsledky v době psaní:

| Prostředí | Spuštěno | Úspěšné | Neúspěšné | Přeskočené |
|---|---|---|---|---|
| vývojový repozitář se soukromými referenčními daty | 394 | 393 | 0 | 1 (soukromé referenční projekty) |
| exportovaná veřejná kopie (bez soukromých dat a bez Gitu), anglicky i česky | 394 | 386 | 0 | 8 (7 soukromá referenční data, 1 kontrola jen pro Git) |
| CI (GitHub Actions): Windows a Ubuntu, anglicky i česky, veřejný režim | 394 | 387 (Windows) / 386 (Ubuntu) | 0 | 7 / 8 (7 soukromá referenční data; na Ubuntu navíc 1 kontrola jen pro Windows) |

Tato čísla jsou interní výsledky vývojového repozitáře, ne výsledky nezávislých uživatelů.
Viz [docs/TESTING.md](docs/TESTING.md).

## Přehled architektury
- `run_studio.py`, `studio/` – nástroj (CLI `python run_studio.py <příkaz>`), profily aktivit a formátů
  ve `studio/profiles/*.json`.
- `skills/` – 20 skillů (kanonická je anglická verze, česká je řízený překlad), instalace přes `tools/install_skills.py`.
- `docs/` – režisérská pravidla, datové kontrakty, QA, zvuk, architektura, konfigurace, média, omezení.
- `knowledge/` – obecná znalostní báze a anonymizované případové studie šesti terénních testů.
- `profiles/` – formát profilu uživatele a vzor; osobní profily zůstávají mimo veřejnou distribuci.
- `templates/`, `tests/`, `tools/` – vzory vstupů, automatické testy, instalátor a kontroly.

## Dokumentace

| Dokument | Obsah |
|---|---|
| [INSTALL.md](INSTALL.md) | instalace, doctor, skilly pro Claude Code a Codex |
| [QUICKSTART.md](QUICKSTART.md) | první film, prompty, co agent dělá, výstupy |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | pracovní postup, moduly, datové soubory, oddělení profilu |
| [docs/SKILLS.md](docs/SKILLS.md) | 20 skillů a jejich role |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | konfigurace, proměnné prostředí, profil uživatele |
| [docs/SUPPORTED_MEDIA.md](docs/SUPPORTED_MEDIA.md) | vstupní a výstupní formáty |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | známá omezení a stav ověření |
| [docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md) | co smí AI agent poslat svému poskytovateli; Claude Code vs. Codex (anglicky) |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | hlášení doctor a časté problémy |
| [docs/EDITORIAL_RULES.md](docs/EDITORIAL_RULES.md) | obecná režisérská pravidla |
| [docs/DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md), [docs/QA.md](docs/QA.md), [docs/AUDIO.md](docs/AUDIO.md) | datové kontrakty, QA, zvuk |
| [docs/FIELD_TEST.md](docs/FIELD_TEST.md), [docs/TESTING.md](docs/TESTING.md) | protokol terénního testu, automatické testy |
| [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | pravidla projektu, bezpečnost a soukromí, změny, software třetích stran |
| [README.md](README.md) | anglická verze této stránky |

Česky jsou k dispozici: tato stránka ([README.cs.md](README.cs.md); anglický originál je README.md),
[QUICKSTART.cs.md](QUICKSTART.cs.md), režisérská pravidla
[docs/EDITORIAL_RULES.cs.md](docs/EDITORIAL_RULES.cs.md) a české překlady skillů (`SKILL.cs.md`). Ostatní
dokumentace je anglicky. Hlášky CLI jsou ve výchozím stavu anglicky a česky s `--lang cs`, `OAS_LANG=cs` nebo
`"language": "cs"` v konfiguraci ([docs/LANGUAGES.md](docs/LANGUAGES.md)).

## Známá omezení (shrnutí)
- Agent musí umět číst obrázky; bez toho nástroj zastaví estetická rozhodnutí a nabídne ruční označení místo
  předstírání.
- Všechny prahy jsou heuristiky kalibrované na výletech jednoho autora (kolo a vysokohorská turistika, Insta360
  X4/X5 na řídítkách, brašně nebo selfie tyči). Jiné aktivity a kamery nejsou ověřené.
- Hlášky CLI jsou jen anglicky (výchozí) a česky; dokumentace a skilly jsou kanonicky anglicky (vybrané
  české překlady existují).
- Kontaktní listy jsou obrázky tvého výletu a když si je agent prohlíží, odesílají se poskytovateli AI agenta.
  Ochrana předávání médií to u Claude Code omezuje; Codex stejně omezit nelze. Viz
  [docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md) a [SECURITY.md](SECURITY.md).
- Ochrana předávání médií pro Claude Code funguje přes hooky a filtry výstupu a má známé mezery:
  - Nativní Windows nemá pro příkazy shellu sandbox operačního systému, takže odhodlaný agent může data zakódovat
    do podoby, kterou filtry nepoznají.
  - Obrázek, který `Read` už doručil, nejde vzít zpět. Selhání po doručení se jen zaznamená jako bezpečnostní
    incident a audit ho ohlásí.
  - Spuštění Claude Code s jiným nastavením hooky projektu obejde.

  Podrobnosti: [docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md) → Known gaps.

Úplný seznam: [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Ochranné známky
Insta360, Claude, Claude Code, Codex, TrailMetrics a FFmpeg jsou ochranné známky příslušných vlastníků. Outdoor AI Studio je
nezávislý projekt a s žádným z nich není spojen ani jimi podporován.
