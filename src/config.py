"""
Read and validate configuration before it reaches the worker processes.
"""

import copy
import json
import math
from datetime import date, timedelta
from pathlib import Path


SHIFTS = ("day", "night")
FILTER_KEYS = {"from", "to", "dates", "weekdays", "shifts"}


class ConfigError(ValueError):
    """
    An input format or configuration error that can be shown to the user.
    """


def require_object(value: object, allowed: set[str], location: str) -> None:
    """
    Check that a value is a dictionary containing only allowed keys.
    :param value: unvalidated value expected to be a dictionary.
    :param allowed: allowed dictionary keys.
    :param location: field name used in user-facing error messages.
    :raises: ConfigError - the value is not a dictionary or contains unknown keys.
    """
    if not isinstance(value, dict):
        raise ConfigError(f"{location}: ocekavan JSON objekt.")
    unknown = set(value) - allowed
    if len(unknown) > 0:
        raise ConfigError(f"{location}: nezname polozky: {unknown}.")


def require_list(value: object, location: str) -> list:
    """
    Check that a value is a list and return it.
    :param value: unvalidated value expected to be a list.
    :param location: field name used in user-facing error messages.
    :returns: the validated list.
    :raises: ConfigError - the value is not a list.
    """
    if not isinstance(value, list):
        raise ConfigError(f"{location}: ocekavan seznam.")
    return value


def integer(value: object, minimum: int, maximum: int, location: str) -> int:
    """
    Check an integer against inclusive bounds; boolean values are rejected.
    :param value: unvalidated value expected to be an int, excluding bool.
    :param minimum: inclusive lower bound.
    :param maximum: inclusive upper bound.
    :param location: field name used in user-facing error messages.
    :returns: the validated integer.
    :raises: ConfigError - the value is not an int, is a bool or is outside the inclusive bounds.
    """
    if type(value) is not int or not minimum <= value <= maximum:
        raise ConfigError(f"{location}: cele cislo {minimum} az {maximum}.")
    return value


def boolean(value: object, location: str) -> bool:
    """
    Check that a value has exactly the bool type and return it.
    :param value: unvalidated value expected to be exactly bool.
    :param location: field name used in user-facing error messages.
    :returns: the validated boolean.
    :raises: ConfigError - the value is not exactly bool.
    """
    if type(value) is not bool:
        raise ConfigError(f"{location}: pouzijte true nebo false.")
    return value


def text(value: object, location: str) -> str:
    """
    Check nonempty text of up to 200 characters without control characters.
    :param value: unvalidated value expected to be a nonempty string without control characters.
    :param location: field name used in user-facing error messages.
    :returns: the validated string.
    :raises: ConfigError - the value is not text, is blank, is too long or contains control characters.
    """
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ConfigError(f"{location}: neprazdny text, nejvyse 200 znaku.")
    for character in value:
        if ord(character) < 32:
            raise ConfigError(f"{location}: text nesmi obsahovat ridici znaky.")
    return value


def string_list(value: object, location: str, choices: list[str] | tuple[str, ...] | None = None) -> None:
    """
    Check a list of strings for duplicates and values outside the allowed choices.
    :param value: unvalidated value expected to be a list of unique nonempty strings.
    :param location: field name used in user-facing error messages.
    :param choices: allowed strings; None disables this check.
    :raises: ConfigError - the value is not a valid string list, contains duplicates or has an unapproved item.
    """
    require_list(value, location)
    for item in value:
        text(item, location)
        if choices is not None and item not in choices:
            raise ConfigError(f"{location}: neznama hodnota '{item}'.")
    if len(set(value)) != len(value):
        raise ConfigError(f"{location}: opakovane hodnoty.")


def parse_date(value: object, location: str) -> date:
    """
    Convert a string in the exact YYYY-MM-DD format to a calendar date.
    :param value: unvalidated value expected to be a date string in YYYY-MM-DD format.
    :param location: field name used in user-facing error messages.
    :returns: the parsed calendar date.
    :raises: ConfigError - the value is not a valid date string in the exact YYYY-MM-DD format.
    """
    try:
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError()
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError()
        return parsed
    except ValueError as error:
        raise ConfigError(f"{location}: datum musi byt YYYY-MM-DD.") from error


def validate_filter(rule: dict, location: str, first: date, last: date) -> None:
    """
    Validate the dates, weekdays and shift types in a rule filter.
    :param rule: rule dictionary containing filters and constraints.
    :param location: field name used in user-facing error messages.
    :param first: first date in the planning period.
    :param last: last date in the planning period.
    :raises: ConfigError - a filter has an invalid type, date, range, weekday or shift type.
    """
    start = parse_date(rule.get("from", first.isoformat()), location + ".from")
    end = parse_date(rule.get("to", last.isoformat()), location + ".to")

    if start > end or start < first or end > last:
        raise ConfigError(f"{location}: rozsah musi lezet v planovanem obdobi.")

    for item in require_list(rule.get("dates", []), location + ".dates"):
        day = parse_date(item, location + ".dates")
        if not first <= day <= last:
            raise ConfigError(f"{location}: datum {item} je mimo obdobi.")

    if "weekdays" in rule:
        weekdays = require_list(rule["weekdays"], location + ".weekdays")
        for weekday in weekdays:
            integer(weekday, 0, 6, location + ".weekdays")
        if len(set(weekdays)) != len(weekdays):
            raise ConfigError(f"{location}: opakovane dny tydne.")

    if "shifts" in rule:
        string_list(rule["shifts"], location + ".shifts", SHIFTS)


def matches(rule: dict, day: date, shift: str) -> bool:
    """
    Return whether a shift matches every filter specified in a rule.
    Missing filters impose no restriction. Weekdays range from Monday=0 to Sunday=6.
    :param rule: validated rule whose optional filters are checked; other fields are ignored.
    :param day: date of the shift being checked.
    :param shift: shift type: day or night.
    :returns: True if every specified filter matches.
    """
    value = day.isoformat()
    if "from" in rule and value < rule["from"]:
        return False

    if "to" in rule and value > rule["to"]:
        return False

    if "dates" in rule and value not in rule["dates"]:
        return False

    if "weekdays" in rule and day.weekday() not in rule["weekdays"]:
        return False

    if "shifts" in rule and shift not in rule["shifts"]:
        return False

    return True


def validate_staffing(value: object, location: str, doctor_count: int, is_override: bool = False) -> None:
    """
    Validate the team size and qualification requirements.
    :param value: unvalidated staffing or staffing-override object.
    :param location: field name used in user-facing error messages.
    :param doctor_count: total number of doctors.
    :param is_override: True to allow filter keys and an omitted count in a staffing override.
    :raises: ConfigError - a staffing key, team size or qualification requirement is invalid.
    """
    allowed = {"count", "qualifications"}
    if is_override:
        allowed = allowed | FILTER_KEYS
    require_object(value, allowed, location)
    if "count" in value or not is_override:
        integer(value.get("count"), 0, doctor_count, location + ".count")
    qualifications = value.get("qualifications", {})
    if not isinstance(qualifications, dict):
        raise ConfigError(f"{location}.qualifications: ocekavan objekt.")
    for qualification, count in qualifications.items():
        text(qualification, location)
        integer(count, 0, doctor_count, location + ".qualifications")


def validate_config(raw: object) -> dict:
    """
    Validate the full configuration and return an independent copy with defaults.
    :param raw: unvalidated JSON data.
    :returns: an independent configuration with default values applied.
    :raises: ConfigError - the configuration contains invalid types, values, fields or doctor references.
    """
    require_object(raw, {"name", "start_date", "days", "processes", "mode",
                         "limit", "timeout_seconds", "doctors", "staffing",
                         "rules", "pairs"}, "config")

    config = copy.deepcopy(raw)
    text(config.get("name"), "name")
    first = parse_date(config.get("start_date"), "start_date")
    days = integer(config.get("days"), 1, 180, "days")

    try:
        last = first + timedelta(days=days - 1)
    except OverflowError:
        raise ConfigError("Planovane obdobi presahuje povolene datum.")

    integer(config.setdefault("processes", 2), 1, 64, "processes")

    if config.setdefault("mode", "limit") not in ("all", "limit", "timeout"):
        raise ConfigError("mode: pouzijte all, limit nebo timeout.")

    integer(config.setdefault("limit", 10), 1, 10**12, "limit")

    timeout = config.setdefault("timeout_seconds", 30)

    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ConfigError("timeout_seconds: kladne konecne cislo.")

    doctors = require_list(config.get("doctors"), "doctors")
    integer(len(doctors), 1, 100, "pocet lekaru")
    ids = []

    for doctor in doctors:
        require_object(doctor, {"id", "name", "qualifications", "availability",
                               "limits", "max_consecutive_days",
                               "max_consecutive_nights", "preferred_shifts"}, "doctor")

        identifier = text(doctor.get("id"), "doctor.id")
        if identifier in ids:
            raise ConfigError(f"Opakovane doctor.id: {identifier}.")
        ids.append(identifier)

        text(doctor.setdefault("name", identifier), identifier + ".name")
        string_list(doctor.setdefault("qualifications", []), identifier + ".qualifications")
        string_list(doctor.setdefault("preferred_shifts", []), identifier + ".preferred_shifts", SHIFTS)

        for key in ("max_consecutive_days", "max_consecutive_nights"):
            integer(doctor.setdefault(key, days), 0, days, identifier + "." + key)

        for availability_rule in require_list(doctor.setdefault("availability", []), identifier + ".availability"):
            require_object(availability_rule, FILTER_KEYS | {"available"}, identifier + ".availability")
            validate_filter(availability_rule, identifier + ".availability", first, last)
            boolean(availability_rule.get("available"), identifier + ".available")

        for limit_rule in require_list(doctor.setdefault("limits", []), identifier + ".limits"):
            require_object(limit_rule, FILTER_KEYS | {"min", "max"}, identifier + ".limits")
            validate_filter(limit_rule, identifier + ".limits", first, last)
            minimum = integer(limit_rule.setdefault("min", 0), 0, days * 2, identifier + ".min")
            maximum = integer(limit_rule.setdefault("max", days * 2), 0, days * 2, identifier + ".max")
            if minimum > maximum:
                raise ConfigError(f"{identifier}: min nesmi byt vetsi nez max.")

    staffing = config.get("staffing")
    require_object(staffing, {"day", "night", "overrides"}, "staffing")
    for shift in SHIFTS:
        validate_staffing(staffing.get(shift), "staffing." + shift, len(doctors))
    for override_rule in require_list(staffing.setdefault("overrides", []), "staffing.overrides"):
        validate_staffing(override_rule, "staffing.overrides", len(doctors), is_override=True)
        validate_filter(override_rule, "staffing.overrides", first, last)

    rules = config.setdefault("rules", {})
    require_object(rules, {"max_shifts_per_day", "rest_after_night"}, "rules")
    integer(rules.setdefault("max_shifts_per_day", 1), 1, 2, "rules.max_shifts_per_day")
    boolean(rules.setdefault("rest_after_night", False), "rules.rest_after_night")

    for pair_rule in require_list(config.setdefault("pairs", []), "pairs"):
        require_object(pair_rule, FILTER_KEYS | {"doctor", "with_any", "not_with"}, "pairs")
        validate_filter(pair_rule, "pairs", first, last)
        if pair_rule.get("doctor") not in ids:
            raise ConfigError("pairs.doctor: nezname ID lekare.")
        for key in ("with_any", "not_with"):
            string_list(pair_rule.get(key, []), "pairs." + key, ids)
            if pair_rule["doctor"] in pair_rule.get(key, []):
                raise ConfigError("pairs: lekar nemuze byt vlastnim partnerem.")
        if "with_any" in pair_rule and len(pair_rule["with_any"]) == 0:
            raise ConfigError("pairs.with_any: seznam nesmi byt prazdny.")
    return config


def load_config(path: str | Path) -> dict:
    """
    Read a JSON file and return a validated configuration.
    The file is closed before returning; the search uses the data already loaded into memory.
    :param path: file path.
    :returns: the validated configuration.
    :raises: ConfigError - the file cannot be read or decoded, is too large, or contains invalid JSON or configuration data.
    """
    try:
        path = Path(path).expanduser()

        max_size = 2 * 1024 * 1024

        with open(path, "r", encoding="utf-8-sig") as file:
            contents = file.read(max_size + 1)

        if len(contents) > max_size:
            raise ConfigError("Konfigurace je prilis velka (nejvyse 2 miliony znaku).")

        raw = json.loads(contents, object_pairs_hook=unique_keys)

        return validate_config(raw)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ConfigError(f"Nelze nacist konfiguraci: {error}")


def unique_keys(items: list[tuple[str, object]]) -> dict:
    """
    Build a dictionary from JSON key-value pairs, rejecting duplicate keys.
    :param items: key-value pairs supplied by the JSON decoder.
    :returns: a dictionary without duplicate keys.
    :raises: ConfigError - a JSON object contains a duplicate key.
    """
    result = {}
    for key, value in items:
        if key in result:
            raise ConfigError(f"Opakovany JSON klic: {key}.")
        result[key] = value
    return result
