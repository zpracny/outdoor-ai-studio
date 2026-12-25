<!-- translation-of: EDITORIAL_RULES.md sha256=08e7b2e65cb48f8a5c4ca8cf2d126f6001194c1cf1edca707ad9330e99f10d3d -->
# Režijní pravidla (obecná, pro všechny aktivity)

Konkrétní čísla nejsou v tomto textu, ale ve strojových profilech: `studio/profiles/activities.json`
(délky záběrů, limity kamery, tolerance rušivých prvků, podíly) a `aspects.json` (FOV, ořezy fotek).
Profil se volí podle aktivity (`context`) a délky filmu a poměru stran (`pacing`). Obecné poznatky
z konkrétních filmů jsou v `knowledge/` (anonymizované případové studie `knowledge/case_studies/`); vkus
konkrétního uživatele je v jeho profilu (`profiles/README.md`). Priorita: aktuální výslovné zadání uživatele >
profil uživatele > tato obecná pravidla > výchozí hodnoty; bezpečnostní a technická pravidla profil nemění.

1. Příběh: silné otevření, start, rozvoj, skutečné vyvrcholení, přirozený závěr. Nevymýšlej události.
   Úvod, vyvrcholení a zakončení se hodnotí ODDĚLENĚ (0.3.0): vrchol může být kdekoli (není to poslední záběr
   ani pevné procento stopáže); klidný chronologický závěr je správný, vadí jen zřetelně slabý nebo useknutý konec.
2. Rozmanitost bez kvót: třídy záběrů (landscape, route, person_front/side/rear, group, detail, event, photo,
   map, architecture) se střídají podle materiálu; review hlásí řady stejné třídy, převahu záběrů osoby zepředu,
   převahu mapy, strojový rytmus, opakované konkrétní motivy, podobné sousední záběry a (0.3.1) úsek, kde
   jeden vizuální typ záběru převládá v okně 15–30 s (`sequence_monotony`).
3. Rušivé prvky (cesta/asfalt, montáž, ruce, zábradlí, budovy, lidé, auta, flare, šev) vadí jen když
   bezdůvodně dominují nebo zakrývají hlavní motiv; v některých třídách a aktivitách jsou přirozené.
   Popředí se posuzuje kontextově (0.3.0): podporuje perspektivu / nese příběh / je neutrální / ruší – žádný
   povrch (asfalt, sníh, tráva…) není zakázaný sám o sobě.
4. Kamera 360: pohyb není povinný; jen motivovaný, plynulý (rozjezd i dojezd), s výdrží na cíli, s přirozeným
   horizontem a FOV, bez zakrytí cíle a bez deformace osob u okraje. Žádné fyzicky nemožné perspektivy –
   co montáž umožňuje, říká `available_views` z vizuální kontroly. Délku pohybu spočítá `plan-camera`.
   Pohyblivý motiv se kontroluje po celý záběr (časové anotace), ne jen na koncích; sledování osoby jen jemné,
   statická kompozice má přednost.
5. Fotky: chraň hlavní motiv; celoobrazovkově jen bez ztráty podstatného, jinak celé na decentním pozadí.
   Jemný zoom/posun, žádné animování objektů na fotce.
6. Mapy: dodané animace jako rám (úvod, závěr), nikdy ořez, čitelné popisky a statistiky, bez vymyšlených údajů.
7. Formáty: 16:9, 9:16 a 1:1 se komponují samostatně (aspect-ratio-director), max Full HD. Každý záběr se
   v cílovém formátu posoudí znovu; vertikální film smí mít jiný výběr scén, délky a perspektivy, původní střih
   se zachová, kde funguje.
8. Výjimky (delší výjimečný záběr, rychlejší schválené otočení) označ a zdůvodni.
9. Limity jsou upozornění, ne cíl (0.3.1): splnit limit o vlásek není kvalita. Na nález reaguj výběrem, pořadím
   nebo jinou perspektivou – ne laděním stopáže, přejmenováním motivu ani posouváním záběru těsně za okno.
   Těsné splnění review hlásí (`near_limit`, P3). Co má zůstat, vědomě přijmi s důvodem a zvažovanými
   alternativami (`shots.json → accepted`); přijatý nález zůstává v review i reportu, P0/P1 přijmout nelze.
10. Rozmanitost v čase (0.3.1): posuzuje se to, co divák vidí ve výsledném výřezu (směr pohledu, popředí,
   hlavní motiv, hloubka), ne názvy motivů ani třídy. Pohled ve směru jízdy je legitimní, ale má být volbou:
   u 360 záběru prozkoumej i ostatní dostupné pohledy (bok, vzad, vzhůru, dolů) – bez kvót.
