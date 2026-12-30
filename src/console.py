"""
A numbered menu stays responsive while the coordinator works in a thread.
"""

import copy
import os
import signal
import sys
import traceback
from pathlib import Path

from src.config import ConfigError, load_config, validate_config
from src.config_creator import create_config
from src.config_export import export_config
from src.runtime import Planner
from src.search import basic_conflicts, build_slots
from src.storage import default_output, export_csv


ROOT = Path(__file__).resolve().parent.parent
STATE_NAMES = {"idle": "Pripraveno", "running": "Probiha hledani", "paused": "Pozastaveno",
               "complete": "Vsechny moznosti prohledany", "limit": "Dosazen limit rozpisu",
               "timeout": "Vyprsel cas", "stopped": "Zastaveno uzivatelem",
               "exit": "Ukonceno", "restart": "Restartovano", "error": "Chyba"}


def input_path(prompt: str) -> Path:
    """
    Read a nonempty path, strip outer double quotes and expand the user home directory.
    :param prompt: prompt displayed when requesting a path.
    :returns: the entered path as a Path object.
    :raises: ValueError - the entered path is empty.
    :raises: EOFError - console input is closed.
    :raises: KeyboardInterrupt - the user interrupts input.
    :raises: RuntimeError - a home-directory path cannot be expanded.
    """
    value = input(prompt)
    value = value.strip()
    value = value.strip('"')

    if not value:
        raise ValueError("Cesta nesmi byt prazdna.")

    return Path(value).expanduser()


def print_status(planner: Planner) -> None:
    """
    Display the run snapshot, worker details, errors and output directory.
    :param planner: planner controlled by the menu.
    """
    status = planner.snapshot()

    state_name = STATE_NAMES.get(status["state"], status["state"])
    print("\nStav:", state_name)

    count = status["count"]
    elapsed = status["elapsed"]

    print(f"Ulozene rozpisy: {count} | Cas vcetne pauzy: {elapsed:.1f} s")
    print("Predane ulohy:", status["tasks_sent"])

    for number, state in sorted(status["workers"].items()):
        pid = state.get("pid", "-")
        worker_state = state["state"]
        task = state.get("task", "-")
        visited = state.get("visited", 0)
        accepted = state.get("accepted", 0)

        print(f"  Pracovnik {number}: PID={pid} "
              f"stav={worker_state} uloha={task} "
              f"overene tymy~{visited} ulozene={accepted}")

    if status["error"]:
        print("CHYBA:", status["error"])

    if status["directory"]:
        print("Soubory vypoctu:", status["directory"])

    if status["state"] == "complete" and status["count"] == 0:
        print("Neexistuje zadny pripustny rozpis pro zadana pravidla.")

    elif status["state"] not in ("idle", "running", "paused", "complete"):
        print("Hledani neni potvrzeno jako uplne. "
              "Nula nalezu neznamena neexistenci reseni.")


def print_results(planner: Planner) -> None:
    """
    Display up to three saved schedules as a table using doctor names.
    :param planner: planner controlled by the menu.
    """
    status = planner.snapshot()
    if not status["preview"]:
        print("Zatim neni k dispozici zadny ulozeny rozpis.")
        return

    doctors = {}
    for doctor in planner.config["doctors"]:
        doctors[doctor["id"]] = doctor["name"]

    slots = build_slots(planner.config)

    print("Nahled nejvyse prvnich tri rozpisu; vsechny ulozene rozpisy lze exportovat.")

    for number, schedule in enumerate(status["preview"], start=1):
        print(f"\nRozpis {number}")
        print("Datum       | Denni sluzba                  | Nocni sluzba")

        for index in range(0, len(slots), 2):
            day_team = []
            night_team = []
            for identifier in schedule[index]:
                day_team.append(doctors[identifier])
            for identifier in schedule[index + 1]:
                night_team.append(doctors[identifier])

            day_names = ", ".join(day_team)
            night_names = ", ".join(night_team)
            if not day_names:
                day_names = "-"
            if not night_names:
                night_names = "-"

            print(f"{slots[index]['date']}  | {day_names:29} | {night_names}")


def change_options(config: dict, output: Path) -> tuple[dict, Path]:
    """
    Read run options and return a validated copy together with the output directory.
    Empty answers retain previous values. The original configuration is not modified.
    :param config: validated run configuration.
    :param output: parent output directory for new runs.
    :returns: a pair containing the updated configuration and output directory.
    :raises: ValueError - a numeric answer cannot be converted to the required type.
    :raises: ConfigError - the updated settings fail configuration validation.
    :raises: EOFError - console input is closed.
    :raises: KeyboardInterrupt - the user interrupts input.
    :raises: RuntimeError - the output path contains a home directory that cannot be expanded.
    """
    updated = copy.deepcopy(config)
    print("Prazdny vstup ponecha puvodni hodnotu.")
    mode = input(f"Rezim all / limit / timeout [{updated['mode']}]: ").strip().lower()

    if mode:
        updated["mode"] = mode
    if updated["mode"] == "limit":
        limit = input(f"Pocet rozpisu [{updated['limit']}]: ").strip()
        if limit:
            updated["limit"] = int(limit)
    elif updated["mode"] == "timeout":
        timeout = input(f"Cas v sekundach [{updated['timeout_seconds']}]: ").strip()

        if timeout:
            updated["timeout_seconds"] = float(timeout)

    processes = input(f"Pocet procesu [{updated['processes']}], CPU={os.cpu_count()}: ").strip()

    if processes:
        updated["processes"] = int(processes)

    directory = input(f"Slozka vysledku [{output}]: ")
    directory = directory.strip()
    directory = directory.strip('"')

    if directory:
        output = Path(directory).expanduser()

    updated = validate_config(updated)

    return updated, output


def stop_and_wait(planner: Planner, reason: str) -> None:
    """
    Request a stop and wait up to eight seconds; reject a run still cleaning up.
    :param planner: planner controlled by the menu.
    :param reason: stop reason recorded in the state and log.
    :raises: RuntimeError - the coordinator is still active after the wait.
    """
    planner.request_stop(reason)
    planner.wait(8)
    if planner.active():
        raise RuntimeError("Koordinator jeste ukoncuje praci. Novy vypocet nelze spustit.")


#!!!!!!!!!!!!!!!!!!!!!!!!!
def main() -> None:
    """
    Run the console menu and handle user commands.
    Computation starts only on request. Exit, EOF and Ctrl+C trigger worker cleanup.
    """
    planner = Planner()
    output = default_output()
    config = None
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    print("NEMOCNICE - planovani dennich a nocnich sluzeb (12 hodin)")
    print("Zadny vypocet se nespusti bez volby 2. Rozhrani pouziva ceske texty bez diakritiky.")
    try:
        try:
            config = load_config(ROOT / "examples" / "01_simple.json")
            print("Nacten vychozi priklad:", config["name"])
        except ConfigError as error:
            print("Vychozi konfiguraci nelze nacist. Pouzijte volbu 1:", error)
        while True:
            print("\n1 Nacist JSON     2 Spustit       3 Stav        4 Pauza")
            print("5 Pokracovat      6 Restart       7 Vysledky    8 Export CSV")
            print("9 Rezim a vystup  10 Zastavit     0 Ukoncit aplikaci")
            print("11 Vytvorit config krok za krokem  12 Export configu do JSON")

            if not planner.active() and planner.phase != "idle":
                print("Posledni vypocet:", STATE_NAMES.get(planner.phase, planner.phase))
                if planner.error:
                    print("CHYBA:", planner.error)
            command = input("Volba: ").strip().lower()

            try:
                if command == "0":
                    break
                elif command == "1":
                    path = input_path("Cesta ke konfiguraci JSON: ")
                    updated = load_config(path)
                    stop_and_wait(planner, "stopped")
                    config = updated
                    print("Nacteno:", config["name"], "| Stary vypocet zastaven. Novy spustte volbou 2.")

                    slots = build_slots(config)
                    problems = basic_conflicts(config, slots)

                    for problem in problems:
                        print("Konflikt pravidel:", problem)
                elif command == "2":
                    if config is None:
                        raise ValueError("Nejprve nactete konfiguraci.")
                    planner.start(config, output)

                    state = planner.snapshot()
                    directory = state["directory"]

                    print("Hledani spusteno. Soubory:", directory)
                elif command == "3":
                    print_status(planner)
                elif command == "4":
                    planner.pause()
                    print("Pozadavek na pauzu odeslan. Potvrzeni pracovniku najdete ve stavu.")
                elif command in ("5", "resume"):
                    planner.resume()
                    print("Hledani pokracuje.")
                elif command == "6":
                    if config is None:
                        raise ValueError("Nejprve nactete konfiguraci.")
                    stop_and_wait(planner, "restart")
                    planner.start(config, output)
                    print("Novy vypocet od zacatku; predchozi soubory zustaly zachovany.")
                elif command == "7":
                    print_results(planner)
                elif command == "8":
                    if planner.active():
                        raise ValueError("Pred exportem vypocet dokoncete nebo zastavte volbou 10.")
                    if planner.storage is None or planner.config is None:
                        raise ValueError("Neni zadny vypocet k exportu.")
                    destination = input_path("Cilovy NOVY CSV soubor (napr. C:\\Temp\\rozpisy.csv): ")
                    doctors = {}
                    for doctor in planner.config["doctors"]:
                        doctors[doctor["id"]] = doctor["name"]
                    slots = build_slots(planner.config)
                    count = export_csv(
                        planner.storage.directory,
                        destination,
                        slots,
                        doctors
                    )
                    print(f"Exportovano {count} rozpisu do {destination}.")
                    print("Uplnost hledani overte ve stavu / summary.json.")
                elif command == "9":
                    if planner.active():
                        raise ValueError("Nejprve zastavte vypocet volbou 10.")
                    if config is None:
                        raise ValueError("Nejprve nactete konfiguraci.")
                    config, output = change_options(config, output)
                    print("Nastaveni ulozeno v pameti pro pristi spusteni.")
                elif command == "10":
                    stop_and_wait(planner, "stopped")
                    print_status(planner)
                elif command == "11":
                    updated = create_config()
                    if updated is not None:
                        stop_and_wait(planner, "stopped")
                        config = updated
                        print("Novy config je aktivni:", config["name"])
                elif command == "12":
                    if config is None:
                        raise ValueError("Nejprve nactete nebo vytvorte konfiguraci.")
                    destination = input_path("Cesta k NOVEMU JSON souboru: ")
                    export_config(config, destination)
                    print("Konfigurace ulozena do:", destination)
                else:
                    print("Neznama volba. Pouzijte cislo z nabidky.")
            except (ConfigError, OSError, ValueError, RuntimeError, KeyError) as error:
                print("Akci nelze provest:", error)
                print("Opravte vstup, pripojte disk nebo zvolte jinou cestu a akci opakujte.")
    except (EOFError, KeyboardInterrupt):
        print("\nPozadavek na ukonceni.")
    except ConfigError as error:
        print("Chybi platna vychozi konfigurace:", error)
    except Exception:
        print("Neocekavana chyba aplikace:")
        traceback.print_exc()
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if planner.close():
            print("Aplikace a jeji vypocetni procesy byly ukonceny.")
        else:
            print("Procesy zastaveny; zapis na disk neodpovida. Posledni soubory proverujte jako neuplne.")
