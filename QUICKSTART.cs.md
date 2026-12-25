<!-- translation-of: QUICKSTART.md sha256=cfb6c4a7ce2b2fa26b99131cb68b2f23022706b49da72ee9b7343826a63a956f -->
# Rychlý start – první film

Předpoklad: instalace proběhla ([INSTALL.md](INSTALL.md)) a `python run_studio.py doctor` končí
`RESULT: OK` (česky `VÝSLEDEK: OK`). Hlášky CLI jsou anglicky; `--lang cs` nebo `OAS_LANG=cs` je přepne do češtiny
([docs/LANGUAGES.md](docs/LANGUAGES.md)).

V tomto návodu je `<projects>` složka projektů z konfigurace a `<workspace>` pracovní složka s nainstalovanými
skilly.

## 1. Připrav zdroj
Jedna složka s médii jednoho výletu:
- 360° videa exportovaná z Insta360 Studio jako ekvirektangulární MP4 (surové soubory `.insv` nejsou podporované);
- videa a fotky z telefonu nebo fotoaparátu;
- volitelně hotové mapové animace (například exporty TrailMetrics 2D/3D) a hudba s licencí, kterou máš.

Originály se jen čtou; ve zdrojové složce se nic nemění, nepřesouvá ani nemaže. Podporované formáty:
[docs/SUPPORTED_MEDIA.md](docs/SUPPORTED_MEDIA.md).

## 2. Otevři relaci agenta
Otevři novou relaci **Claude Code** v `<workspace>` a ověř, že vypisuje skill `outdoor-video-director`.

## 3. Minimální prompt
```
Použij Outdoor AI Studio. Zdroj: D:\Výlety\<složka výletu>. Poměr stran: 16:9.
```
Víc není potřeba:
- **délku** navrhne agent z materiálu (`--duration auto`) a zdůvodní ji;
- **aktivitu** rozpozná agent;
- **rozlišení** je maximální pro daný poměr stran (16:9 = 1920×1080, 9:16 = 1080×1920, 1:1 = 1080×1080).

Rozšířený prompt (vše volitelné):
```
Použij Outdoor AI Studio. Zdroj: D:\Výlety\<složka>. Délka: 90 s. Poměr stran: 9:16.
Aktivita: kolo. Hudba: D:\Hudba\<soubor>.mp3 (mám práva). Přání: víc výhledů, méně mapy.
```
- Délka, kterou zadáš, má vždy přednost; agent ji sám nemění.
- Výchozí režim je **Autonomous**: agent náhled sám zkontroluje, opraví zjištěné a finál dodá bez čekání na tebe.
  Napiš `Mode: Interactive`, pokud chceš náhled před finálem posoudit.
- Když chceš jen náhled bez finálu, napiš to.

## 4. Co agent udělá (skill outdoor-video-director)
1. `prepare` založí projekt v `<projects>\<název>`: katalog médií, druhy médií a aktivita, kontaktní listy
   a navržená délka. Originály jen čte. Chybná cesta skončí zprávou `INPUT ERROR [input.…]`
   (česky `CHYBA VSTUPU`) a nic nevytvoří.
2. Agent prohlédne listy a zapíše anotace (motivy, hodnocení, směry pohledu, časové stopy osob).
3. Ověří délku: návrh potvrdí nebo změní podle kvality, rozmanitosti scén a charakteru výletu a důvod zapíše
   do `project.json → duration_history`. U dlouhého vícedenního výletu může délka jít i výrazně nad 90 s.
4. Sestaví příběh (`shots.json` → `timeline.json`), naplánuje kameru uvnitř 360° klipů a spustí `review`.
5. Vyrenderuje **náhled** (`output\preview.mp4`), sám ho zkontroluje (technické QA, review, vizuální kontrola)
   a zjištěné opraví jako novou verzi (`_v2` …). V režimu Interactive ti náhled ukáže a počká na připomínky.
6. Vyrenderuje **finál** (`output\final.mp4`), spustí technické QA, doloží vizuální kontrolu a uzavře
   závěrečnou branou `ready`. Film je hotový, jen když `ready` hlásí READY (nebo READY WITH KNOWN LIMITATIONS);
   jinak agent ohlásí NOT READY i s důvody. Ptá se tě jen tehdy, když je rozhodnutí skutečně na tobě.

## 5. Kde co najdeš (v projektové složce)

| Co | Kde |
|---|---|
| hotový film | `output\final.mp4` (náhled `output\preview.mp4`; starší verze se nikdy nepřepisují, mají `_v2` …) |
| arch snímků filmu, jeden snímek za sekundu | `qa\*_frames_1s.jpg` |
| délka filmu a proč | `project.json` → `target_duration_s`, `duration_auto`, `duration_history` |
| hudba a licence | `music\music_manifest.json`, `music\credits.txt` |
| režijní kontrola a technické QA | `review_*.json`, `qa\qa_*.json` |

## 6. Užitečné pokyny během práce
- „Zkrať / prodluž film na X s“ – agent uloží délku jako tvůj pokyn
  (`pacing --duration X --save --by user`).
- „Udělej i verzi 9:16“ – samostatně režírovaný formát (`adapt-aspect --direct`), ne mechanický ořez.
- „Tenhle záběr ne / chci víc …“ – nová verze timeline; předchozí zůstává.
- Hotové mapové animace (například z TrailMetrics) vlož do zdrojové složky; použijí se celé, bez ořezu,
  v poměru stran, ve kterém byly exportované.

## 7. Pravidla, která agent dodržuje
- Originály se nikdy nemění ani nemažou. Výstupy se nikdy nepřepisují.
- Žádné povinné placené API. Nástroje samy nic neodesílají; AI agent posílá kontaktní listy a snímky, které si
  prohlíží, svému poskytovateli – viz [SECURITY.md](SECURITY.md).
- Agent hodnotí jen to, co skutečně viděl. Hudbu neposlouchá – vybírá podle metadat, změřeného tempa a licence;
  vkus posuzuješ ty.
- Poznatek z jednoho filmu není obecné pravidlo. Režisérská pravidla mění jen rozhodnutí člověka, nikdy agent
  sám.

## 8. Když něco nejde
- `INPUT ERROR [input.…]: …` (česky `CHYBA VSTUPU`): zpráva říká, co je špatně (cesta neexistuje, je to složka místo videa, nesprávný typ
  souboru, není to projekt, neznámé ID média) a co zadat.
- Neplatné anotace: příkaz vypíše všechny chyby najednou; agent je opraví a příkaz zopakuje.
- Pomalý render: výpočet 360° trvá zhruba 3–12 s na 1 s animovaného záběru; náhled je rychlejší než finál.

Více: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## 9. Použití nástrojů bez agenta
CLI lze používat přímo (všechny příkazy: `python run_studio.py --help`). Bez agenta nikdo nedělá vizuální
rozhodnutí, takže hlavní využití je kontrola instalace nebo zopakování jednoho kroku:
```
python run_studio.py prepare <projects>\test --source <složka> --aspect 16:9
python run_studio.py validate <projects>\test
python run_studio.py frames <video.mp4> --interval 1
```
