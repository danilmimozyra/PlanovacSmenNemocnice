# Hospital Planner — plánování směn v malé nemocnici

## Identifikace

- Student: **Danylo Lazurko**.
- Kontakt: **danyllaz40@gmail.com**
- Škola: **SPŠE Ječná**.
- Předmět: PV, 4. ročník, školní rok 2026/2027.
- Datum vypracování: **25. 12. 2026**.

## Zadání a rozsah

Školní aplikace hledá přípustné rozpisy denních a nočních služeb o délce 12 hodin.
Podporuje dostupnost a kvalifikace lékařů, limity služeb, odpočinek a pravidla společné práce.
Nastavení se mění v JSON nebo pomocí konzolního průvodce. Preference jsou pouze informativní.
Pravidla jsou modelová; skutečné zdravotnické a pracovněprávní předpisy se automaticky neposuzují.

## Instalace a ovládání

Windows 10/11, CPython **3.12.9** a více jader CPU pro paralelní hledání.
Používá se pouze standardní knihovna; není potřeba pip, databáze, server ani přístup k síti.
Uživatel potřebuje právo číst vstupy a zapisovat výstupy.

Z adresáře projektu spustit `py -3.12 main.py`. Alternativně `python main.py` po kontrole `python --version`.
Ke spuštění stačí `main.py`, celá složka `src` a příklady v `examples`; virtuální prostředí `venv` se nekopíruje.
Po startu se načte `examples/01_simple.json`, ale hledání začne až volbou 2. Při chybě výchozího souboru lze použít volbu 1.

| Volba | Funkce |
|---|---|
| 1 | Načíst JSON; úspěšné načtení zastaví původní hledání a změní konfiguraci. |
| 2 | Spustit hledání podle aktuálních nastavení. |
| 3 | Zobrazit stav, PID pracovníků, počty výsledků, chyby a adresář běhu. |
| 4 | Pozastavit hledání; potvrzení pracovníků je vidět ve stavu. |
| 5 | Pokračovat ze stejného místa. |
| 6 | Restart od začátku v nové složce. |
| 7 | Zobrazit nejvýše první tři rozpisy. |
| 8 | Export uložených rozpisů do nového CSV po zastavení nebo dokončení. |
| 9 | Změnit režim, limit/čas, počet procesů a výstupní adresář pro další běh. |
| 10 | Zastavit hledání a zůstat v menu. |
| 11 | Vytvořit konfiguraci krok za krokem s okamžitou kontrolou vstupů. |
| 12 | Exportovat aktuální konfiguraci do nového JSON souboru. |
| 0 | Ukončit aplikaci a pracovní procesy. |

Režimy: `all` hledá všechna řešení; `limit` nejvýše N různých řešení (nebo všechna, existuje-li jich méně);
`timeout` hledá do vypršení času. Čas zahrnuje spuštění procesů i pauzy, po limitu následuje úklid.
Pořadí výsledků není zaručené. Ctrl+C a konec vstupu požádají o ukončení.

### Průvodce a export konfigurace

Volba 11 je individuální rozšíření. Chybná odpověď se opakuje na stejném kroku; `/cancel` zachová původní konfiguraci.
Lékaře lze zadat ručně nebo importovat z objektu `{"doctors": [...]}` či z úplného příkladu konfigurace.
Z importu se převezmou jen lékaři; jejich datumová omezení musí odpovídat novému období.
Ruční průvodce umožňuje nejvýše 1000 pravidel jednoho druhu.
Starý výpočet může během tvorby pokračovat; zastaví se až po úspěšném přijetí nové konfigurace.
Nový výpočet je nutné spustit volbou 2.

Volba 12 ukládá aktuální nastavení, nikoliv nutně konfiguraci probíhajícího výpočtu.
Cíl musí být nový soubor `.json` v existující složce. Existující soubory se nepřepisují.
Export neovlivní běžící hledání; při chybě lze opravit cestu a volbu opakovat.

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

`console.py` obsluhuje menu, `config.py` validuje vstupy a `search.py` hledá metodou backtracking.
`runtime.py` spravuje procesy, události a fronty; `storage.py` zajišťuje soubory a CSV.
`config_creator.py` obsahuje průvodce a import lékařů, `config_export.py` export konfigurace.
Použité principy: oddělení odpovědností, producent–konzument, skupina pracovníků a jediný zapisovatel.

Hledání postupně obsazuje směny chronologicky. `combinations` vytváří neuspořádané týmy;
porušení omezení ukončí větev. Minima se kontrolují podle již přiřazených a zbývajících možností.
Producent vytvoří přípustné prefixy nejvýše prvních šesti směn. Každý prefix převezme právě jeden pracovník.
Různé prefixy určují nepřekrývající se podstromy, takže úplná řešení nevznikají dvakrát.

Fronta úloh má kapacitu `2*processes`, fronta zpráv 64. Krátké timeouty při čekání umožňují kontrolovat zastavení.
`running` povoluje práci; jeho zrušení znamená pauzu. `stop` žádá ukončení a zároveň probudí pozastavené pracovníky.
`threading.Lock` chrání sdílený stav rodičovských vláken; mezi procesy se používají fronty a události `multiprocessing`.
Výsledky zapisuje a počítá pouze koordinátor, který nepřijme více než N výsledků. V paměti zůstávají tři náhledy.

## Průběh aplikace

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

Po `None` v úlohách pracovník odešle `done`. Úplnost se potvrdí až po zprávě všech pracovníků;
neočekávaný odchod se rozpozná pomocí `exitcode` a vede k chybě. Při ukončení se nejprve čeká
na dobrovolný konec, potom se zbývající procesy ukončí pomocí `terminate` nebo `kill`.
Pauza uchovává pozici hledání, restart začíná znovu.

## Výstupy a ukládání

Výchozí adresář: `%LOCALAPPDATA%/HospitalPlanner/runs`, bez LOCALAPPDATA domovská složka.
Každý běh má vlastní složku, proto se výsledky restartů ani dvou instancí nemíchají.

| Soubor | Obsah |
|---|---|
| `config.json` | Úplná konfigurace konkrétního běhu včetně výchozích hodnot. |
| `results.jsonl` | Jeden rozpis na řádek: `number` od 1 a `teams`, seznam týmů ID pro chronologické směny. |
| `events.jsonl` | Čas s UTC posunem, vlákno, událost a podrobnosti; hlášení pracovníků obsahují PID a číslo úlohy. |
| `summary.json` | Stav, důvod, chyba, počet výsledků, čas, úlohy, pracovníci a příznak `complete`. |

V `teams` je vždy denní směna před noční; neobsazovaná směna má prázdný tým.
Před dokončením obsahuje souhrn `state: running` a `complete: false`.
**Nula výsledků znamená neexistenci řešení pouze po potvrzeném úplném hledání.**
Počet prověřených týmů je poslední hlášení pracovníka, nikoliv přesné procento dokončení.

CSV: UTF-8 s BOM, středník, hlavička `Rozpis;Datum;Sluzba;Lekari`. Jeden řádek představuje směnu,
datum je ISO a jména jsou oddělena čárkou. CSV patří k souhrnu běhu, samo neprokazuje úplnost.

Záznamy se průběžně zapisují a flushují, přibližně každou sekundu se volá `fsync`.
Konfigurace a souhrn používají dočasný soubor a `os.replace`. Exporty se připraví na cílovém disku
a přejmenují; existující cíl se ve Windows nepřepíše. Po chybě úklidu může zůstat dočasný soubor.

## Chyby a řešení

| Situace | Chování a postup |
|---|---|
| Neplatná volba, číslo či konfigurace | Chyba se zobrazí; opravit vstup. Neúspěšné načtení nemění původní konfiguraci. |
| Chybějící soubor, neplatný JSON, kódování nebo duplicitní klíč | Vstup se odmítne; vybrat platný soubor. |
| Nedostatek personálu či rozporná pravidla | Některé konflikty se vypíšou předem; neexistenci řešení potvrzuje až úplný nulový výsledek. |
| Odpojení vstupního disku při čtení | Neúplný vstup se nepoužije. Po úspěšném načtení už hledání používá data v paměti. |
| Plný, odpojený nebo nepřístupný výstupní disk | Hledání skončí chybou; opravit úložiště nebo změnit adresář a začít znovu. |
| Selhání exportu nebo poškozené výsledky | Úspěch se nehlásí; připojit zdroj, opravit cestu a export opakovat. |
| Pád pracovníka či producenta | Ostatní se zastaví a výsledek se označí jako neúplný. |
| Výpadek napájení či tvrdý restart OS | Poslední zápisy se mohou ztratit, poslední řádek může být useknutý. Prohlédnout žurnál a začít nový běh. |

Program negarantuje odezvu porouchaného ovladače disku ani úplnou ochranu posledních zápisů při výpadku proudu.
Po pádu se hledání automaticky neobnovuje. Stav souhrnu `running` bez dokončení znamená neúplný běh.

## Ověření a omezení

Na Windows s CPython 3.12.9 byly provedeny kontroly konfigurace, hledání, řízení procesů, souborů a exportu:

- VO1: přesně čtyři různé rozpisy; po přidání odpočinku po noční dva.
- Čtyři lékaři a tři dny: `12^3 = 1728` rozpisů, k výsledku přispěly oba procesy.
- Nezávislý úplný výčet malého scénáře ověřil kombinovaná omezení.
- LIMIT 7 se třemi procesy uložil přesně sedm rozpisů; zkontrolovány pauza, pokračování, timeout a restart.
- Simulované chyby zápisu a ukončení pracovníka nevytvořily falešný úplný výsledek.
- Pro průvodce a export proběhlo dalších 12 kontrol: opakování chybného vstupu, ruční zadání, import, zrušení a chyby uložení.

Původní sada měla 30 kontrol; její historický protokol je v `doc/TEST_RESULTS.txt`.
Zdrojové soubory původní sady nyní nejsou součástí projektu. Testy I/O simulovaly chyby;
fyzické odpojení zařízení, výpadek proudu a konkrétní školní PC je nutné ověřit zvlášť.
Při školní přejímce ověřit spuštění bez IDE, nové zadání, tři režimy, ovládání a CSV.

Pět konfigurací v `examples` odpovídá scénářům zadání. VU3 hledá deset výsledků a O4V jeden.
R5X nemá řešení kvůli pátečnímu nedostatku personálu. Úplný počet VT2 nebyl stanoven.

Známá omezení: 1–180 dnů, 1–100 lékařů, 1–64 procesů; průvodce má limit 1000 pravidel jednoho druhu.
Nový typ pravidla může vyžadovat úpravu kódu. Preference se neoptimalizují a služby mimo plánované období se neposuzují.
Hledání je kombinatorické, podstromy mohou být nerovnoměrné a ALL může zaplnit disk; pro velké scénáře použít LIMIT/TIMEOUT.

## Licence, závislosti a verze

Projekt používá pouze standardní knihovnu Pythonu; Python se distribuuje samostatně pod licencí PSF.
Nejsou použity externí služby ani cizí publikovaný zdrojový kód. Veřejná licence projektu zatím nebyla stanovena.

- 0.1.0: konzolní aplikace, JSON pravidla, paralelní hledání, žurnál a CSV.
- 0.2.0: průvodce konfigurací (11), import lékařů a export konfigurace (12).
