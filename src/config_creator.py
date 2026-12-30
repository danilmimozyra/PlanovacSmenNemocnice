"""
Create a configuration through console prompts with immediate input validation.
"""

import copy
import json
import math
from datetime import date, timedelta
from pathlib import Path

from src.config import ConfigError, SHIFTS, boolean, integer, parse_date
from src.config import require_list, string_list, text, unique_keys
from src.config import validate_config, validate_filter, validate_staffing
from src.search import basic_conflicts, build_slots


class CreationCancelled(Exception):
    """
    Signal that the user cancelled the configuration wizard.
    """


def read_answer(prompt: str) -> str:
    """
    Read an answer or interrupt the wizard on /cancel.
    :param prompt: text displayed before reading input.
    :returns: the stripped answer.
    :raises: CreationCancelled - the user enters /cancel.
    :raises: EOFError - console input is closed.
    :raises: KeyboardInterrupt - the user interrupts input.
    """
    answer = input(prompt).strip()
    if answer.lower() == "/cancel":
        raise CreationCancelled()
    return answer


def ask_text(prompt: str, location: str, default: str = "") -> str:
    """
    Request text repeatedly until the existing text validator accepts it.
    :param prompt: input prompt.
    :param location: field name for validation errors.
    :param default: value used for an empty answer; empty means no default.
    :returns: validated text.
    :raises: CreationCancelled - the user cancels the wizard.
    """
    while True:
        answer = read_answer(prompt)
        if answer == "" and default != "":
            answer = default
        try:
            return text(answer, location)
        except ConfigError as error:
            print(error)


def ask_integer(prompt: str, minimum: int, maximum: int) -> int:
    """
    Request an integer inside inclusive bounds, retrying invalid answers.
    :param prompt: input prompt.
    :param minimum: inclusive lower bound.
    :param maximum: inclusive upper bound.
    :returns: the validated integer.
    :raises: CreationCancelled - the user cancels the wizard.
    """
    while True:
        answer = read_answer(prompt)
        try:
            value = int(answer)
            return integer(value, minimum, maximum, prompt)
        except (ValueError, ConfigError):
            print(f"Zadejte cele cislo od {minimum} do {maximum}.")


def ask_choice(prompt: str, choices: tuple[str, ...]) -> str:
    """
    Request one of the listed choices, ignoring letter case.
    :param prompt: input prompt.
    :param choices: accepted lowercase choices.
    :returns: the selected choice.
    :raises: CreationCancelled - the user cancels the wizard.
    """
    while True:
        answer = read_answer(prompt).lower()
        if answer in choices:
            return answer
        print("Povolene hodnoty:", ", ".join(choices))


def ask_boolean(prompt: str) -> bool:
    """
    Request true or false using Czech, English or numeric answers.
    :param prompt: input prompt.
    :returns: the selected boolean value.
    :raises: CreationCancelled - the user cancels the wizard.
    """
    answer = ask_choice(prompt, ("ano", "ne", "yes", "no", "true", "false", "1", "0"))
    value = answer in ("ano", "yes", "true", "1")
    return value


def ask_strings(prompt: str, choices: list[str] | tuple[str, ...] | None = None) -> list[str]:
    """
    Request comma-separated unique strings; an empty answer produces an empty list.
    :param prompt: input prompt.
    :param choices: allowed strings, or None to accept any valid text.
    :returns: the validated list of strings.
    :raises: CreationCancelled - the user cancels the wizard.
    """
    while True:
        answer = read_answer(prompt)
        values = []
        if answer != "":
            for item in answer.split(","):
                values.append(item.strip())
        try:
            string_list(values, prompt, choices)
            return values
        except ConfigError as error:
            print(error)


def ask_filter(first: date, last: date) -> dict:
    """
    Build a rule filter, validating each field before requesting the next one.
    :param first: first permitted date.
    :param last: last permitted date.
    :returns: a validated filter; omitted fields impose no restriction.
    :raises: CreationCancelled - the user cancels the wizard.
    """
    print(f"Filtr ({first} az {last}). Prazdne pole = bez omezeni.")
    prompts = {
        "from": "Od (YYYY-MM-DD): ",
        "to": "Do (YYYY-MM-DD): ",
        "dates": "Konkretni data oddelena carkou (YYYY-MM-DD): ",
        "weekdays": "Dny tydne oddelene carkou (0=pondeli, 6=nedele): ",
        "shifts": "Sluzby oddelene carkou (day,night): "
    }
    rule = {}
    for field, prompt in prompts.items():
        while True:
            answer = read_answer(prompt)
            if answer == "":
                break
            updated_rule = dict(rule)
            try:
                if field in ("from", "to"):
                    updated_rule[field] = answer
                else:
                    values = []
                    for item in answer.split(","):
                        item = item.strip()
                        if field == "weekdays":
                            values.append(int(item))
                        else:
                            values.append(item)
                    updated_rule[field] = values
                validate_filter(updated_rule, "filter", first, last)
                rule = updated_rule
                break
            except (ValueError, ConfigError) as error:
                print("Neplatny filtr:", error)
    return rule


def doctor_probe(config: dict, doctors: list) -> list[dict]:
    """
    Validate doctors using the full validator without unrelated staffing constraints.
    :param config: draft containing the planning period and valid basic settings.
    :param doctors: unvalidated doctor records.
    :returns: an independent list of validated doctors with defaults.
    :raises: ConfigError - a doctor record, ID, date or limit is invalid.
    """
    candidate = copy.deepcopy(config)
    candidate["doctors"] = doctors
    candidate["staffing"] = {"day": {"count": 0}, "night": {"count": 0}}
    candidate["pairs"] = []
    return validate_config(candidate)["doctors"]


def import_doctors(path: str | Path, config: dict) -> list[dict]:
    """
    Import the doctors field from a JSON object or a complete example configuration.
    Other top-level fields are ignored; doctor dates are checked against the new period.
    :param path: UTF-8 JSON file containing a doctors list inside an object.
    :param config: draft configuration defining the new planning period.
    :returns: validated doctor records with defaults.
    :raises: ConfigError - reading, JSON decoding or doctor validation fails.
    """
    try:
        path = Path(path).expanduser()
        with path.open("r", encoding="utf-8-sig") as source:
            contents = source.read(2 * 1024 * 1024 + 1)
        if len(contents) > 2 * 1024 * 1024:
            raise ConfigError("Soubor je prilis velky (nejvyse 2 miliony znaku).")
        data = json.loads(contents, object_pairs_hook=unique_keys)
        if not isinstance(data, dict):
            raise ConfigError('Ocekavan objekt {"doctors": [...]} nebo uplny config.')
        doctors = require_list(data.get("doctors"), "doctors")
        return doctor_probe(config, doctors)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ConfigError(f"Nelze importovat lekare: {error}") from error


def ask_doctors(config: dict, first: date, last: date) -> list[dict]:
    """
    Request doctor records manually or import them from a JSON file.
    :param config: draft defining the planning period.
    :param first: first date in the period.
    :param last: last date in the period.
    :returns: validated doctor records.
    :raises: CreationCancelled - the user cancels the wizard.
    """
    mode = ask_choice("Lekari: 1 = rucne, 2 = import JSON: ", ("1", "2"))
    if mode == "2":
        while True:
            path = read_answer("Cesta k JSON s lekari (/cancel = zrusit): ").strip('"')
            try:
                return import_doctors(path, config)
            except (ConfigError, ValueError, RuntimeError) as error:
                print(error)
                print('Pouzijte platny JSON objekt: {"doctors": [...]} a data v novem obdobi.')

    count = ask_integer("Pocet lekaru (1-100): ", 1, 100)
    doctors = []
    identifiers = set()
    for number in range(1, count + 1):
        print(f"\nLekar {number}/{count}")
        while True:
            identifier = ask_text("Unikatni ID: ", "doctor.id")
            if identifier not in identifiers:
                break
            print("Toto ID uz existuje. Zadejte jine.")
        doctor = {"id": identifier}
        doctor["name"] = ask_text("Jmeno (Enter = ID): ", "doctor.name", identifier)
        doctor["qualifications"] = ask_strings("Kvalifikace oddelene carkou (Enter = zadne): ")
        doctor["preferred_shifts"] = ask_strings("Preferovane sluzby (day,night; Enter = zadne): ", SHIFTS)
        doctor["max_consecutive_days"] = ask_integer("Maximum pracovnich dni za sebou: ", 0, config["days"])
        doctor["max_consecutive_nights"] = ask_integer("Maximum nocnich za sebou: ", 0, config["days"])
        doctor["availability"] = []
        availability_count = ask_integer("Pocet pravidel dostupnosti (0 = vzdy dostupny): ", 0, 1000)
        for index in range(availability_count):
            print(f"Dostupnost {index + 1}. Posledni odpovidajici pravidlo vyhrava.")
            rule = ask_filter(first, last)
            rule["available"] = ask_boolean("Je v techto sluzbach dostupny? (ano/ne): ")
            doctor["availability"].append(rule)
        doctor["limits"] = []
        limits_count = ask_integer("Pocet limitu sluzeb (0 = zadne): ", 0, 1000)
        for index in range(limits_count):
            print(f"Limit {index + 1}")
            rule = ask_filter(first, last)
            rule["min"] = ask_integer("Minimum sluzeb: ", 0, config["days"] * 2)
            rule["max"] = ask_integer("Maximum sluzeb: ", rule["min"], config["days"] * 2)
            doctor["limits"].append(rule)
        doctors.append(doctor)
        doctors = doctor_probe(config, doctors)
        identifiers.add(identifier)
    return doctors


def ask_staffing(doctor_count: int, is_override: bool = False) -> dict:
    """
    Request staffing size and qualification requirements with immediate validation.
    :param doctor_count: maximum allowed team size and qualification count.
    :param is_override: allow an empty count and preserve omitted qualifications.
    :returns: validated staffing settings, without calendar filters.
    :raises: CreationCancelled - the user cancels the wizard.
    """
    staffing = {}
    if is_override:
        while True:
            answer = read_answer("Pocet lekaru (Enter = nemenit): ")
            if answer == "":
                break
            try:
                staffing["count"] = integer(int(answer), 0, doctor_count, "count")
                break
            except (ValueError, ConfigError):
                print(f"Zadejte cele cislo 0 az {doctor_count}, nebo Enter.")
    else:
        staffing["count"] = ask_integer("Pocet lekaru ve sluzbe: ", 0, doctor_count)

    change_qualifications = True
    if is_override:
        change_qualifications = ask_boolean("Nahradit pozadavky na kvalifikace? (ano/ne): ")
    if change_qualifications:
        qualifications = {}
        qualification_count = ask_integer("Pocet pozadovanych kvalifikaci (0 = zadne): ", 0, 1000)
        for index in range(qualification_count):
            while True:
                name = ask_text("Nazev kvalifikace: ", "qualification")
                if name not in qualifications:
                    break
                print("Kvalifikace uz byla zadana.")
            qualifications[name] = ask_integer("Minimalni pocet lekaru s kvalifikaci: ", 0, doctor_count)
        staffing["qualifications"] = qualifications
    validate_staffing(staffing, "staffing", doctor_count, is_override)
    return staffing


def ask_pairs(identifiers: list[str], first: date, last: date) -> list[dict]:
    """
    Request filtered companion and exclusion rules using known doctor IDs.
    :param identifiers: doctor IDs available in the new configuration.
    :param first: first date in the period.
    :param last: last date in the period.
    :returns: validated pair-rule records.
    :raises: CreationCancelled - the user cancels the wizard.
    """
    pairs = []
    pair_count = ask_integer("Pocet pravidel spolecnych sluzeb (0 = zadne): ", 0, 1000)
    print("ID lekaru:", ", ".join(identifiers))
    for index in range(pair_count):
        print(f"Pravidlo vztahu {index + 1}")
        while True:
            identifier = ask_text("ID lekare: ", "pairs.doctor")
            if identifier in identifiers:
                break
            print("Nezname ID. Pouzijte ID ze seznamu.")

        partners = []
        for other in identifiers:
            if other != identifier:
                partners.append(other)
        rule = ask_filter(first, last)
        rule["doctor"] = identifier
        required = ask_strings("Musi mit alespon jednoho z partneru (ID carkou; Enter = bez podminky): ", partners)
        if len(required) > 0:
            rule["with_any"] = required
        rule["not_with"] = ask_strings("Nesmi s temito lekari (ID carkou; Enter = zadni): ", partners)
        pairs.append(rule)
    return pairs


def create_config() -> dict | None:
    """
    Guide the user through all supported configuration fields without starting a search.
    :returns: a validated new configuration, or None if the user enters /cancel.
    :raises: EOFError - console input is closed.
    :raises: KeyboardInterrupt - the user interrupts input.
    """
    print("\nTVORBA KONFIGURACE. /cancel kdykoliv zrusi tvorbu; puvodni config zustane.")
    try:
        config = {}
        config["name"] = ask_text("Nazev konfigurace: ", "name")
        while True:
            answer = read_answer("Prvni den (YYYY-MM-DD): ")
            try:
                first = parse_date(answer, "start_date")
                config["start_date"] = first.isoformat()
                break
            except ConfigError as error:
                print(error)

        maximum_days = min(180, (date.max - first).days + 1)
        config["days"] = ask_integer(f"Pocet dni (1-{maximum_days}): ", 1, maximum_days)

        last = first + timedelta(days=config["days"] - 1)
        config["processes"] = ask_integer("Pocet procesu (1-64): ", 1, 64)
        config["mode"] = ask_choice("Rezim (all/limit/timeout): ", ("all", "limit", "timeout"))
        config["limit"] = 10
        config["timeout_seconds"] = 30
        if config["mode"] == "limit":
            config["limit"] = ask_integer("Limit ruznych rozpisu: ", 1, 10**12)
        if config["mode"] == "timeout":
            while True:
                answer = read_answer("Casovy limit v sekundach (kladne cislo): ")
                try:
                    timeout = float(answer)
                    if not math.isfinite(timeout) or timeout <= 0:
                        raise ValueError()
                    config["timeout_seconds"] = timeout
                    break
                except ValueError:
                    print("Zadejte kladne konecne cislo, napr. 30 nebo 2.5.")
        config["rules"] = {}
        config["rules"]["max_shifts_per_day"] = ask_integer("Maximalni pocet sluzeb lekare denne (1-2): ", 1, 2)
        config["rules"]["rest_after_night"] = ask_boolean("Zakazat denni sluzbu hned po nocni? (ano/ne): ")
        config["doctors"] = ask_doctors(config, first, last)
        doctor_count = len(config["doctors"])
        config["staffing"] = {}
        for shift in SHIFTS:
            print("\nVychozi obsazeni:", shift)
            config["staffing"][shift] = ask_staffing(doctor_count)
        config["staffing"]["overrides"] = []
        amount = ask_integer("Pocet vyjimek obsazeni (vikendy apod.; 0 = zadne): ", 0, 1000)
        for index in range(amount):
            print(f"Vyjimka obsazeni {index + 1}")
            rule = ask_filter(first, last)
            staffing = ask_staffing(doctor_count, True)
            rule.update(staffing)
            config["staffing"]["overrides"].append(rule)
        identifiers = []
        for doctor in config["doctors"]:
            identifiers.append(doctor["id"])
        config["pairs"] = ask_pairs(identifiers, first, last)
        config = validate_config(config)
        for problem in basic_conflicts(config, build_slots(config)):
            print("Konflikt pravidel (config je platny, ale reseni nemusi existovat):", problem)
        print("Konfigurace byla overena. Vypocet spustte volbou 2; JSON ulozte volbou 12.")
        return config
    except CreationCancelled:
        print("Tvorba zrusena. Puvodni konfigurace zustala zachovana.")
        return None
