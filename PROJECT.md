# Hospital Planner — plánování směn v malé nemocnici

## Identifikace

- Student: **Danylo Lazurko**.
- Kontakt:
- Škola: **SPŠE Ječná**.
- Předmět: PV, 4. ročník, školní rok 2026/2027.
- Datum vypracování: **25. 12. 2026**.
- Verze: **0.2.0**, školní projekt.
- Implementace, testy a dokumentace této verze byly vytvořeny s pomocí **OpenAI Codex** podle požadavků studenta.
- Kontakt studenta se doplní před odevzdáním. Rozšíření: průvodce tvorbou konfigurace s okamžitou validací a importem lékařů.

## Zadání a rozsah

Zdrojem požadavků je [zadání projektu v Moodle](https://moodle.spsejecna.cz/mod/page/view.php?id=20328)
a pravidla sekce Projects kurzu PV C4abc.
Aplikace hledá přípustné rozpisy denních a nočních služeb o délce 12 hodin.
Je určena pro modelové školní plánování, nikoliv pro skutečný provoz nemocnice.
Pracovněprávní a zdravotnické předpisy se automaticky neposuzují.

Uživatel může zadat různé lékaře, termíny, kvalifikace, personální požadavky a vztahy.
Program podporuje úplný výčet, omezení počtem výsledků a časový limit.
Po spuštění čeká na pokyn. Během výpočtu funguje stav, pauza, pokračování, restart a ukončení.
Výsledky jsou různé rozpisy splňující tvrdá omezení; nehledá se jediné „nejlepší“ řešení.
Nezávazné preference lze evidovat, ale neřadí výsledky a nic nevylučují.

| Požadavek | Realizace |
|---|---|
| Univerzální konfigurace | JSON, výběr souboru v menu, filtry pravidel |
| Fyzický paralelismus | Samostatné procesy `multiprocessing`, kontext `spawn` |
| ALL / LIMIT N / TIMEOUT X | `mode`, `limit`, `timeout_seconds` |
| Interaktivní ovládání | Hlavní vlákno s konzolním menu |
| Pauza a pokračování | Sdílený `Event` pro pracovníky i producenta úloh |
| Restart | Ukončení původního běhu a nový běh v nové složce |
| Stav pracovníků | PID, úloha, stav, přibližný počet ověření, uložené výsledky |
| Historie a diagnostika | `events.jsonl`, konfigurace a závěrečný souhrn |
| Ochrana před duplicitami | Neuspořádané týmy a disjunktní podstromy hledání |
| Individuální funkce navíc | Interaktivní tvorba konfigurace, průběžná validace a import lékařů |

## Instalace a použití

Cílová platforma: Windows 10/11 a CPython **3.12.9**, více jader CPU pro skutečný paralelismus.
Externí balíčky, síťové služby, databáze a server nejsou potřeba.
Program nevyžaduje administrátorská práva. Uživatel potřebuje právo číst konfiguraci a zapisovat výstupy.

Spuštění z adresáře projektu: `py -3.12 main.py`, případně `start.cmd`.
Je-li Python dostupný pod jiným příkazem, lze použít `python main.py` po kontrole verze.
Celý projekt se kopíruje bez `venv`, `.idea` a `__pycache__`. Všechny moduly `src` a příklady mají zůstat spolu.
V dodaném prostředí PyCharm bylo původně Python 3.14; školní verzi je nutné nastavit samostatně.

| Volba | Význam |
|---|---|
| 1 | Načíst JSON. Nejprve se ověří nový soubor; až úspěšné načtení zastaví původní běh. |
| 2 | Spustit výpočet. Druhý současný výpočet v jedné instanci se odmítne. |
| 3 | Aktuální stav, adresář, chyby a údaje pracovníků. |
| 4 | Požádat o pauzu. Potvrzení pracovníků je vidět ve stavu. |
| 5 / resume | Pokračovat ze stejného místa. |
| 6 | Restart s aktuálně načtenou konfigurací; staré soubory se zachovají. |
| 7 | Zobrazit nejvýše první tři uložené rozpisy jako tabulku. |
| 8 | Export všech uložených rozpisů do nového CSV po skončení výpočtu. |
| 9 | Režim, N nebo čas, počet procesů a výstupní adresář pro příští běh. |
| 10 | Zastavit hledání a zůstat v menu. |
| 11 | Vytvořit konfiguraci krok za krokem; chybný vstup se opakuje na stejném kroku. |
| 12 | Export aktuální konfigurace do nového JSON souboru. |
| 0 | Ukončit celou aplikaci včetně pracovních procesů. |

Průvodce je implementován v `src/config_creator.py`, export konfigurace v `src/config_export.py`.
Průvodce používá existující validátory. Lékaře lze zadat ručně nebo načíst z objektu `{"doctors": [...]}`;
přijímá i celý příklad konfigurace, ze kterého převezme jen lékaře. Datumová omezení lékařů musí patřit do nového období.
V ručním režimu lze zadávat všechny podporované druhy pravidel, nejvýše 1000 pravidel jednoho druhu.
Příkaz `/cancel` zruší tvorbu bez změny původní konfigurace. Starý výpočet během průvodce může pokračovat;
zastaví se až po úspěšném dokončení a přijetí nové konfigurace. Nový výpočet se nespustí automaticky.
Export ukládá ověřenou kopii aktuálních nastavení, nikoliv nutně konfiguraci již probíhajícího běhu.
Cílem musí být nový soubor s příponou `.json` v existující složce. Zápis používá existující `atomic_json`
a dočasnou složku na cílovém disku; ve Windows existující soubor nepřepíše. Export neovlivní běžící výpočet.

Ctrl+C nebo konec konzolního vstupu požádá o ukončení. Po dokončení hledání menu zůstane otevřené.
Pozastavení a ukončení jsou kooperativní: pracovníci pravidelně kontrolují události.
Zprávy vytvořené těsně před pauzou se mohou ještě zpracovat. Po potvrzené pauze se nové týmy nehledají.
Timeout měří skutečný uplynulý čas **včetně pauzy a spuštění procesů**.
Je to mez hledání, nikoliv záruka ukončení celého procesu přesně na milisekundu; následuje úklid.

## Formát konfigurace

Kódování: UTF-8, povolen je úvodní BOM. Formát: standardní JSON bez komentářů a koncových čárek.
Neznámé položky a opakované klíče se odmítají, aby překlep tiše nevypnul pravidlo.
Soubor má nejvýše 2 097 152 znaků. Data se načtou a zkontrolují před výpočtem; soubor nemusí zůstat připojený.

Základní příklad:

```json
{
  "name": "Dva lekari, dva dny",
  "start_date": "2027-01-04",
  "days": 2,
  "processes": 2,
  "mode": "all",
  "doctors": [{"id": "adam", "name": "Adam"}, {"id": "barbora", "name": "Barbora"}],
  "staffing": {"day": {"count": 1}, "night": {"count": 1}},
  "rules": {"max_shifts_per_day": 1, "rest_after_night": false}
}
```

| Pole | Povinné | Význam / výchozí hodnota |
|---|---|---|
| `name` | ano | Neprázdný název, nejvýše 200 znaků |
| `start_date` | ano | První den ve formátu `YYYY-MM-DD` |
| `days` | ano | 1–180 dnů včetně prvního dne |
| `doctors` | ano | 1–100 lékařů, unikátní textová `id` |
| `staffing` | ano | Objekty `day` a `night`, každý obsahuje `count` |
| `processes` | ne | 1–64, výchozí 2; obvykle přibližně počet jader CPU |
| `mode` | ne | `all`, `limit` (výchozí), `timeout` |
| `limit` | ne | Kladné celé N, výchozí 10, nejvýše 10^12 |
| `timeout_seconds` | ne | Kladné konečné číslo sekund, výchozí 30 |
| `rules` | ne | `max_shifts_per_day`: 1 nebo 2 (výchozí 1); `rest_after_night`: true/false (výchozí false) |
| `pairs` | ne | Seznam pravidel společných služeb, výchozí prázdný |

`limit` a `timeout_seconds` se kontrolují, i když právě nejsou aktivním režimem.
Změny v menu 9 jsou pouze v paměti; každý nový běh je zaznamená v jeho `config.json`.

### Společné filtry pravidel

Pravidla mohou obsahovat `from`, `to`, `dates`, `weekdays`, `shifts`.
Všechny uvedené filtry platí současně (logické AND).
`from` a `to` jsou včetně mezí, implicitně celé plánované období; datum mimo období je chyba.
`dates` je seznam konkrétních dat, `weekdays` seznam čísel **0=pondělí až 6=neděle**,
`shifts` seznam z `day`, `night`. Chybějící filtr nic neomezuje; prázdný seznam nevybere žádnou směnu.
Texty a ID nesmějí obsahovat řídicí znaky.

### Lékař

Povinné je pouze `id`. `name` má výchozí hodnotu ID. Další volitelné položky:

- `qualifications`: seznam kvalifikací, např. `["surgery", "intensive_care"]`, implicitně prázdný.
- `availability`: seznam filtrovaných pravidel s povinným `available: true/false`.
  Výchozí dostupnost je všude true. **Poslední odpovídající pravidlo vyhrává**, takže lze povolit výjimku z dovolené či pondělků.
- `limits`: seznam filtrovaných pravidel s `min` (výchozí 0), `max` (výchozí počet všech směn).
  Počítají se služby tohoto lékaře odpovídající filtru. Počet je 0 až `days*2`, minimum nesmí překročit maximum.
  Pravidla platí současně. Týdenní limity se vyjádří samostatným rozsahem `from`–`to` pro každý týden.
- `max_consecutive_days`: nejvýše kolik kalendářních dnů za sebou smí pracovat; 0 až `days`, výchozí `days`.
- `max_consecutive_nights`: analogicky pro noční služby. Denní služba sama nepřeruší sérii nočních v sousedních datech.
- `preferred_shifts`: informativní seznam oblíbených směn. Neomezuje ani neoptimalizuje hledání.

Příklad: dva až tři denní výkony v prvním týdnu a zákaz víkendů:

```json
{
  "id": "hana",
  "availability": [{"weekdays": [5, 6], "available": false}],
  "limits": [{"from": "2027-01-04", "to": "2027-01-10", "shifts": ["day"], "min": 2, "max": 3}]
}
```

### Obsazení a kvalifikace

`staffing.day` a `staffing.night` mají povinný počet `count` (0 až počet lékařů)
a volitelný objekt `qualifications`, např. `{"surgery": 1}`: nejméně jeden člen týmu musí mít chirurgii.
Jeden lékař může splnit více různých kvalifikací současně.
`staffing.overrides` je seznam filtrovaných pravidel s volitelným `count` a `qualifications`.
Pravidla se aplikují v pořadí: poslední nastavená hodnota konkrétní položky vyhrává.
Nový objekt `qualifications` nahrazuje celý starý objekt; `{}` požadavky odstraní.

Např. `{"weekdays":[5,6],"shifts":["day"],"count":2}` změní víkendový denní počet na dva.
Počet 0 znamená, že se tato služba neobsazuje. Ani permutace členů týmu nevytváří další řešení.

### Vztahy lékařů

V `pairs` je povinné `doctor` a volitelně `with_any` / `not_with` se známými ID a společné filtry.
`with_any` znamená, že je-li uvedený lékař ve službě, musí v témže týmu být alespoň jeden uvedený partner.
Pravidlo je směrové: David potřebuje Adama, ale Adam nemusí mít Davida.
`not_with` zakazuje společný tým; stačí zákaz uvést z jedné strany.
Partnerem nemůže být lékař sám. `with_any` nesmí být prázdné.

```json
[
  {"doctor": "david", "with_any": ["adam", "gabriela"]},
  {"doctor": "barbora", "not_with": ["cyril"]},
  {"doctor": "eva", "not_with": ["filip"], "weekdays": [0,1,2,3,4]}
]
```

## Architektura a synchronizace

```mermaid
flowchart LR
    User[Uživatel] --> Console[Hlavní vlákno: menu]
    Console --> Planner[Planner: řízení běhu]
    Planner --> Events[Event stop / running]
    Producer[Vlákno producenta: Search.walk do hloubky dělení] --> Tasks[Omezená fronta úloh]
    Tasks --> Workers[Procesy: Search.solutions]
    Events --> Producer
    Events --> Workers
    Workers --> Messages[Omezená fronta výsledků a stavů]
    Messages --> Coordinator[Vlákno koordinátoru]
    Coordinator --> Storage[RunStorage: jediný zapisovatel]
    Coordinator --> Snapshot[Stav chráněný threading.Lock]
    Console --> Snapshot
    Storage --> Disk[JSONL + JSON + CSV]
```

Vlastní třídy: `Search` kontroluje omezení a prohledává podstrom, `WorkerControl` provádí kontrolní body,
`Planner` spravuje procesy, události a vlákna, `RunStorage` zapisuje data.
Modul `config` nezná procesy a `search` nezná konzoli ani soubory. Každá část má jednu hlavní odpovědnost.
Použité principy: oddělení odpovědností, producent–konzument, skupina pracovníků, fronta zpráv a jediný zapisovatel.

Hledání je **prohledávání do hloubky s návratem (backtracking)**.
Směny se obsazují chronologicky: denní a noční, další den atd.
`itertools.combinations` postupně vytváří neuspořádané týmy dostupných lékařů.
Vadná větev se opustí hned při porušení maxima, odpočinku, kvalifikace nebo vztahu.
Minima se kontrolují i pomocí horního odhadu počtu zbývajících možností; na úplném rozpisu už musejí být splněna.

Producent vygeneruje přípustné prefixy do zvolené hloubky (nejvýše prvních šest směn).
Hloubka se odhaduje z počtu kombinací, cílem je přibližně osm úloh na proces.
Každý prefix má vlastní číslo a je předán frontou právě jednomu pracovníkovi.
Různé prefixy určují disjunktní podstromy: žádný úplný rozpis nemůže patřit do dvou úloh.
Producent provádí pouze začátek stromu, pracovníci jeho dokončení.
Sdílený prefix není znovu prohledáván každým pracovníkem; ten od něj pokračuje.
Přidělování úloh je dynamické, rychlejší pracovník si vyzvedne další úlohu.

Fronta úloh má kapacitu `2*processes`, fronta zpráv 64. Nepoužívá se nespolehlivé rozhodování podle `Queue.empty()`.
Čtení a zápis používají krátké timeouty a kontrolu `stop`, aby plná/prázdná fronta neznemožnila ukončení.
`running` je nastaven při běhu a zrušen při pauze; `stop` se při zastavení nastaví a `running` uvolní čekající.
`threading.Lock` chrání pouze krátké operace se stavem mezi menu a koordinátorem; nezamyká dlouhé hledání ani diskové operace.
Fronty a události pro procesy pocházejí z `multiprocessing`, nikoliv z `threading`.

Počet výsledků zvyšuje pouze koordinátor po úspěšném zápisu. V režimu LIMIT nepřijme více než N výsledků,
i kdyby pracovníci už měli další výsledky ve frontě. V RAM zůstávají pouze tři náhledy.
Přibližné počty zkoušených týmů jsou poslední hlášení pracovníka, nikoliv přesné procento dokončení.
Přesné procento se nezobrazuje, protože velikost přípustného stromu není předem známá.
Požadavek na všechny výsledky proto může trvat velmi dlouho a spotřebovat velké místo na disku.

## Chování při běhu

```mermaid
stateDiagram-v2
    [*] --> Pripraveno
    Pripraveno --> Hledani: spustit
    Hledani --> Pauza: pause
    Pauza --> Hledani: resume
    Hledani --> Dokonceno: vsechny ulohy potvrzeny
    Hledani --> Neuplne: limit / timeout / stop
    Pauza --> Neuplne: timeout / stop
    Hledani --> Chyba: selhani procesu nebo zapisu
    Pauza --> Chyba: selhani procesu nebo zapisu
    Dokonceno --> Hledani: restart
    Neuplne --> Hledani: restart
    Chyba --> Hledani: opravena konfigurace / vystup a novy start
    Hledani --> [*]: exit a uklid
    Pauza --> [*]: exit a uklid
    Pripraveno --> [*]: exit
```

```mermaid
sequenceDiagram
    actor U as Uživatel
    participant M as Menu
    participant P as Producent
    participant W as Pracovníci
    participant C as Koordinátor
    participant D as Disk
    U->>M: načíst JSON, spustit
    M->>D: vytvořit unikátní složku, uložit konfiguraci
    M->>W: spawn procesů
    P->>W: prefixy přes frontu
    W->>C: výsledky a stavy přes frontu
    C->>D: průběžný zápis
    U->>M: pauza / resume / stav
    M->>W: sdílené události
    W->>C: potvrzení dokončení
    C->>D: synchronizace a summary.json
    U->>M: náhled / export / konec
```

Po `None` ve frontě úloh pracovník potvrdí `done`. Úplnost se vyhlásí až po potvrzení všech pracovníků;
jejich dřívější zprávy včetně výsledků už byly přijaty. Neočekávaný odchod se rozpozná pomocí `exitcode`.
Při ukončení se nejprve požádá o spolupráci, po omezeném čekání následuje `terminate`, případně `kill`.
Pracovníci ignorují Ctrl+C, aby centrální úklid řídil rodič. Kontrolují i život rodičovského procesu.

## Výstupní formáty a odolnost souborů

Každý běh vytváří samostatnou náhodně pojmenovanou složku v nastavitelném adresáři.
Výchozí adresář ve Windows je `%LOCALAPPDATA%/HospitalPlanner/runs`; bez LOCALAPPDATA domovská složka.
Tím mohou dvě instance běžet současně bez společného souborového zámku.

- `config.json`: úplný normalizovaný vstup. Povinná/volitelná pole jsou popsána výše.
- `results.jsonl`: každý úplný řádek má `number` (pořadí od 1) a `teams` (seznam týmů ID pro chronologické směny).
  I neobsazovaná směna má prázdný tým. Denní směna je vždy před noční.
- `events.jsonl`: čas s lokálním UTC posunem, jméno rodičovského vlákna, událost a podrobnosti.
  Pracovníci hlásí PID, číslo úlohy, stav a čítače; záznamy ukládá koordinátor.
- `summary.json`: `state`, `reason`, `error`, `count`, uplynulý čas, počet předaných úloh, poslední stavy pracovníků,
  adresář a `complete`. Před dokončením obsahuje pouze úvodní stav `running`, `complete:false`.
- Export CSV: UTF-8 s BOM, oddělovač středník, hlavička `Rozpis;Datum;Sluzba;Lekari`.
  Jeden řádek představuje jednu směnu. Datum je ISO, jména jsou oddělena čárkou; CSV knihovna escapuje uvozovky a oddělovače.
  CSV samo neprokazuje úplnost, vždy patří k souhrnu příslušného běhu.

Po každém záznamu se provede `flush`; přibližně každou sekundu koordinátor volá `os.fsync`.
Konfigurace a konečný souhrn se zapisují do dočasného souboru, synchronizují a nahrazují pomocí `os.replace`.
CSV se nejprve vytvoří jako dočasný soubor v cílové složce a poté přejmenuje; ve Windows se existující cíl nepřepíše.
Neúspěšný export tedy nezmění původní soubor. Při chybě odstranění může zůstat dočasný soubor.
Automatické pokračování po pádu OS tato verze neprovádí. Restart znamená nové hledání od začátku.

## Očekávané chyby a jejich řešení

| Situace | Reakce a postup |
|---|---|
| Neplatná volba / číslo / režim | Chyba v konzoli; vstup opakovat. Předchozí nastavení se zachová. |
| Chybějící soubor, chybná JSON syntaxe/kódování, duplicitní klíč | Vstup se odmítne; opravit nebo vybrat jiný soubor. |
| Neznámé ID, špatné datum, rozsah, záporný limit, překlep pole | Konkrétní chyba konfigurace; hledání s tímto vstupem nezačne. |
| Výchozí příklad chybí | Menu zůstane dostupné a lze načíst vlastní JSON. |
| Pravidla nemají řešení | Některé zjevné konflikty se vypíšou při načtení. Úplný nulový výsledek se hlásí až po dokončení. |
| Vytažení flash disku při čtení | OSError/chyba načítání se zobrazí; neúplný vstup se nepoužije. |
| Vytažení flash disku po načtení | Hledání používá data v paměti; výstup na lokálním disku může pokračovat. |
| Plný disk, odpojený výstup, zakázaný zápis | Hledání se zastaví a označí chybou; opravit úložiště nebo zvolit nový adresář a začít znovu. |
| Selhání exportu nebo poškozený JSONL | Úspěch se nehlásí. Připojit zdroj, zvolit platný nový cíl a opakovat export. |
| Pád pracovního procesu / producenta / neočekávaná výjimka | Diagnostika, zastavení zbytku a neúplný výsledek. Žádné tiché vynechání úlohy. |
| Výpadek napájení / tvrdý restart OS | Není možný úklid. Zkontrolovat úplné řádky žurnálu; poslední řádek může být useknutý a poslední zápisy ztraceny. |
| Dvě instance / restart | Samostatné složky, staré výsledky se nemíchají s novými. |
| Plná fronta / pauza / stop během čekání | Časově omezené čekání a pravidelné kontrolní body. |

Program nemůže vynutit odezvu porouchaného OS ovladače disku ani garantovat neztracení posledních dat při výpadku proudu.
Při zablokovaném diskovém volání zůstává menu v hlavním vlákně; ukončení po omezeném čekání zastaví procesy
a upozorní na neúplné soubory. Export a načítání jsou uživatelské synchronní diskové operace a také závisejí na odezvě OS.
Testy chyb I/O jsou simulované; fyzické odpojení zařízení na konkrétním školním PC se musí ověřit zvlášť.

## Ověření a testování

Příkaz: `py -3.12 -m unittest discover -s test -v`.
Ověřeno na Windows a skutečném CPython **3.12.9** (oficiální embeddable distribuce použitá pouze pro ověření).
Sada obsahuje automatické kontroly konfigurace, hledání, procesů, pozastavení, limitů, souborů a exportu.
Přesný aktuální protokol je v `doc/TEST_RESULTS.txt`.

Významné nezávislé kontroly správnosti:

- VO1: dva lékaři, dva dny, přesně jeden na denní a jeden na noční, nejvýše jedna služba denně:
  každý den má dvě možnosti, celkem `2*2=4`. Test porovnává přímo celé čtyři rozpisy.
- Při přidaném odpočinku po noční zůstávají dva rozpisy.
- Tři dny a čtyři lékaři bez dalších omezení: `4*3=12` možností denně, celkem `12^3=1728`.
  Kontroluje se úplnost a účast obou procesů, nejen spuštění dvou PID.
- Malý kombinovaný scénář s dostupností, minimem, maximem, kvalifikací a odpočinkem je porovnán
  s nezávislým úplným výčtem všech přiřazení pomocí `itertools.product`.
- LIMIT se kontroluje při třech procesech: uloží se přesně sedm rozpisů, nikoliv více.
- Záměrně se ukončí pracovní proces a vyvolá OSError při zápisu; výsledek nesmí být označen `complete`.

Pět příkladů odpovídá modelovým scénářům zadání a mají vlastní JSON soubory.
VO1 vrací čtyři výsledky. VU3 je nastaven na deset výsledků a O4V na jeden.
R5X prokazatelně nemá řešení: v pátek jsou dostupní jen dva lékaři, ale potřeba jsou čtyři služby při denním maximu jedna.
VT2 je nastaven na úplný výčet; může produkovat velmi mnoho rozpisů a nelze očekávat okamžité dokončení.
Příklady nejsou pevně zabudovány do hledacího algoritmu.

Ruční přejímka na školním PC: spustit bez IDE, změnit JSON na nové zadání, ověřit tři režimy,
pauzu/resume/restart, čitelnost CSV a chování při nedostupném úložišti.

## Licence, autorství, závislosti a verze

V této verzi nebyl vložen cizí publikovaný zdrojový kód ani přidány knihovny třetích stran.
Všechny zdrojové soubory a testy této verze mají stejný původ: generování s OpenAI Codex podle požadavků studenta.
Student musí kód samostatně zkontrolovat, porozumět mu a uvádět použití AI pravdivě.
Pokud se později přidá cizí kód, musí být oddělen do `vendor`/`lib` a mít uvedený původ a licenci.
Veřejná licence vlastního projektu zatím nebyla stanovena; není automaticky uděleno obecné oprávnění k dalšímu šíření.
Python a jeho standardní knihovna jsou samostatná závislost pod licencí PSF, distribuce Pythonu není součástí tohoto repozitáře.
Nepoužívají se externí služby, síťová komunikace, databáze ani grafické materiály.

Verze 0.1.0: konzolní aplikace, JSON pravidla, paralelní hledání, průběžné soubory, CSV a testy.
Verze 0.2.0: průvodce konfigurací (11), import lékařů a export aktuálního JSON (12).
Nové funkce byly ověřeny 12 samostatnými kontrolami na Pythonu 3.12.9, včetně ručního vstupu,
importu, opakování chybného vstupu, zrušení, vyhledávání a chyb exportu.
Git je inicializován lokálně. Vzdálený repozitář a přístup učitele je potřeba doplnit před odevzdáním.

Známá omezení a otevřené položky:

- Kontakt autora je úmyslně prázdný.
- Podporovaná konfigurace má 1–180 dnů, 1–100 lékařů a 1–64 procesů. Nejde o univerzální jazyk pro libovolná pravidla.
- Nový typ omezení může vyžadovat rozšíření validátoru a hledání. Stávající pravidla se mění přes JSON a restart.
- Přidělování se nevyvažuje uvnitř již běžící úlohy; velmi nerovnoměrné podstromy mohou snížit využití jader.
- Hledání je kombinatorické. Více procesů nezaručuje zrychlení malého příkladu ani rychlé vypsání miliard řešení.
- Výsledky se ukládají průběžně; režim ALL může zaplnit disk. Použít LIMIT nebo TIMEOUT pro rozsáhlé scénáře.
- Preference se pouze evidují. Historie služeb před začátkem období ani směny po jeho konci se neposuzují.
- Obnova rozpracovaného prohledávání po pádu není implementována; zachované soubory slouží k analýze.
- Úspěch testů nenahrazuje ověření na školním počítači a vlastní schopnost kód vysvětlit.
