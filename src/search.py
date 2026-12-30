"""
Depth-first search. Each queue task is a different prefix of a schedule.
"""

from collections.abc import Callable, Iterator
from datetime import timedelta
from itertools import combinations

from src.config import SHIFTS, matches, parse_date


class SearchStopped(Exception):
    """
    A cooperative search cancellation signal, rather than an algorithm error.
    """


def build_slots(config: dict) -> list[dict]:
    """
    Build chronological shifts with staffing, qualifications and available doctors.
    :param config: validated run configuration.
    :returns: chronological shift descriptions.
    """
    slots = []
    first = parse_date(config["start_date"], "start_date")

    for offset in range(config["days"]):
        day = first + timedelta(days=offset)

        for shift in SHIFTS:
            staffing = dict(config["staffing"][shift])

            for rule in config["staffing"]["overrides"]:
                if matches(rule, day, shift):
                    for key in ("count", "qualifications"):
                        if key in rule:
                            staffing[key] = rule[key]

            available = []
            for doctor in config["doctors"]:
                allowed = True

                for rule in doctor["availability"]:
                    if matches(rule, day, shift):
                        allowed = rule["available"]

                if allowed:
                    available.append(doctor["id"])

            slots.append({"date": day, "shift": shift, "day_index": offset,
                          "count": staffing["count"], "available": available,
                          "qualifications": staffing.get("qualifications", {})})
    return slots


def basic_conflicts(config: dict, slots: list[dict]) -> list[str]:
    """
    Return obvious staffing and qualification conflicts.
    An empty list does not prove that a solution exists; the search checks other constraints.
    :param config: validated run configuration.
    :param slots: shift descriptions in chronological order.
    :returns: messages describing obvious conflicts; an empty list does not guarantee a solution.
    """
    problems = []
    for slot in slots:
        if len(slot["available"]) < slot["count"]:
            problems.append(f"{slot['date']} {slot['shift']}: nedostatek dostupnych lekaru.")

        for qualification, minimum in slot["qualifications"].items():
            qualified = 0
            for doctor in config["doctors"]:
                if doctor["id"] in slot["available"] and qualification in doctor["qualifications"]:
                    qualified += 1
            if min(qualified, slot["count"]) < minimum:
                problems.append(f"{slot['date']} {slot['shift']}: chybi kvalifikace {qualification}.")

    for index in range(0, len(slots), 2):
        capacity = 0

        for doctor in config["doctors"]:
            available_shifts = 0
            for slot in slots[index:index + 2]:
                if doctor["id"] in slot["available"]:
                    available_shifts += 1
            capacity += min(available_shifts, config["rules"]["max_shifts_per_day"])

        needed = slots[index]["count"] + slots[index + 1]["count"]
        if capacity < needed:
            problems.append(f"{slots[index]['date']}: chybi denni personalni kapacita ({capacity} < {needed}).")

    return problems


class Search:
    """
    Store the current schedule and explore valid assignments using backtracking.
    """
    def __init__(self, config: dict, checkpoint: Callable[[int], None] | None = None) -> None:
        """
        Prepare the shifts, doctor lookup and empty schedule for one search.
        :param config: validated run configuration.
        :param checkpoint: search control callback receiving the number of examined teams.
        """
        self.config = config
        self.slots = build_slots(config)
        self.conflicts = basic_conflicts(config, self.slots)
        self.doctors = {}
        for doctor in config["doctors"]:
            self.doctors[doctor["id"]] = doctor
        self.schedule = []
        self.visited = 0
        self.checkpoint = checkpoint

    def check_control(self) -> None:
        """
        Call the supplied pause/stop callback with the number of examined teams.
        :raises: SearchStopped - the supplied control callback requests cancellation.
        """
        if self.checkpoint is not None:
            self.checkpoint(self.visited)

    def teams(self, slot: dict) -> Iterator[tuple[str, ...]]:
        """
        Yield teams that satisfy qualification and companion rules.
        Doctor order within a team does not create another solution. Daily and total limits are checked separately.
        :param slot: description of one shift.
        :returns: an iterator of teams represented as tuples of doctor IDs.
        :raises: SearchStopped - the control callback cancels iteration.
        """
        for team in combinations(slot["available"], slot["count"]):
            self.check_control()
            self.visited += 1
            valid = True

            for qualification, minimum in slot["qualifications"].items():
                count = 0
                for identifier in team:
                    if qualification in self.doctors[identifier]["qualifications"]:
                        count += 1
                if count < minimum:
                    valid = False
                    break

            if not valid:
                continue

            for rule in self.config["pairs"]:
                if rule["doctor"] not in team or not matches(rule, slot["date"], slot["shift"]):
                    continue

                for partner in rule.get("not_with", []):
                    if partner in team:
                        valid = False
                        break

                if "with_any" in rule:
                    partner_found = False

                    for partner in rule["with_any"]:
                        if partner in team:
                            partner_found = True
                            break

                    if not partner_found:
                        valid = False
            if valid:
                yield team

    def doctor_days(self, identifier: str, nights_only: bool = False) -> set[int]:
        """
        Return day indexes on which the doctor already works in the current schedule.
        :param identifier: doctor ID from the validated configuration.
        :param nights_only: True to count only night shifts.
        :returns: a set of day indexes measured from the start of the period.
        """
        days = set()
        for index, team in enumerate(self.schedule):
            slot = self.slots[index]
            if identifier not in team:
                continue
            if nights_only and slot["shift"] != "night":
                continue
            days.add(slot["day_index"])
        return days

    def limit_count(self, identifier: str, rule: dict) -> int:
        """
        Count assigned shifts for a doctor that match the limit filter.
        :param identifier: doctor ID from the validated configuration.
        :param rule: validated limit whose filters select which assigned shifts to count.
        :returns: number of assigned shifts matching the rule.
        """
        count = 0
        for index, team in enumerate(self.schedule):
            slot = self.slots[index]
            if identifier not in team:
                continue
            if matches(rule, slot["date"], slot["shift"]):
                count += 1
        return count

    def valid_partial(self, team: tuple[str, ...]) -> bool:
        """
        Check constraints after the new team has been appended to self.schedule.
        Check the daily maximum, rest after nights, consecutive days and upper limits.
        :param team: doctors in the team just appended to the schedule.
        :returns: True if the checked upper constraints are satisfied.
        """
        index = len(self.schedule) - 1
        slot = self.slots[index]

        for identifier in team:
            doctor = self.doctors[identifier]
            daily_count = 0

            start_index = max(0, index - 1)
            end_index = index + 1

            for shift_index in range(start_index, end_index):

                previous_date = self.slots[shift_index]["date"]
                current_date = slot["date"]
                previous_team = self.schedule[shift_index]

                if previous_date == current_date and identifier in previous_team:
                    daily_count += 1

            if daily_count > self.config["rules"]["max_shifts_per_day"]:
                return False

            rest_required = self.config["rules"]["rest_after_night"]
            is_day_shift = slot["shift"] == "day"
            if rest_required and is_day_shift and index > 0:
                previous_team = self.schedule[index - 1]
                if identifier in previous_team:
                    return False

            days = self.doctor_days(identifier, False)
            consecutive = 0
            day = slot["day_index"]
            while day in days:
                consecutive += 1
                day -= 1
            if consecutive > doctor["max_consecutive_days"]:
                return False

            if slot["shift"] == "night":
                nights = self.doctor_days(identifier, True)
                consecutive = 0
                day = slot["day_index"]
                while day in nights:
                    consecutive += 1
                    day -= 1
                if consecutive > doctor["max_consecutive_nights"]:
                    return False

            for limit_rule in doctor["limits"]:
                shift_count = self.limit_count(identifier, limit_rule)
                max_allowed = limit_rule["max"]

                if shift_count > max_allowed:
                    return False
        return True

    def minimums_possible(self) -> bool:
        """
        Check whether mandatory minimums are still theoretically reachable.
        This optimistic estimate permits further search; True does not guarantee a solution.
        :returns: False if any mandatory minimum is already unreachable.
        """
        for identifier, doctor in self.doctors.items():
            for rule in doctor["limits"]:
                minimum = rule["min"]
                if minimum == 0:
                    continue

                count = self.limit_count(identifier, rule)
                remaining = 0

                start_index = len(self.schedule)
                end_index = len(self.slots)

                for index in range(start_index, end_index):
                    slot = self.slots[index]
                    if slot["count"] == 0:
                        continue
                    if identifier not in slot["available"]:
                        continue
                    if matches(rule, slot["date"], slot["shift"]):
                        remaining += 1
                possible_count = count + remaining
                if possible_count < minimum:
                    return False
        return True

    def walk(self, depth: int | None = None) -> Iterator[tuple]:
        """
        Yield valid schedule extensions up to the requested depth using backtracking.
        Append a team before recursion and remove it in finally. Results are generated without storing them all.
        :param depth: target number of assigned shifts, from the current prefix length to the total; None means all shifts.
        :returns: an iterator of team tuples representing prefixes or complete schedules.
        :raises: SearchStopped - the control callback cancels iteration.
        """
        self.check_control()
        if len(self.conflicts) > 0:
            return
        if depth is None:
            depth = len(self.slots)
        if not self.minimums_possible():
            return
        if len(self.schedule) == depth:
            yield tuple(self.schedule)
            return

        slot = self.slots[len(self.schedule)]

        for team in self.teams(slot):
            self.schedule.append(team)
            try:
                if self.valid_partial(team):
                    for result in self.walk(depth):
                        yield result
            finally:
                self.schedule.pop()

    def solutions(self, prefix: tuple = ()) -> Iterator[tuple]:
        """
        Yield complete schedules extending an already validated task prefix.
        :param prefix: already validated tuple of teams for consecutive initial shifts; empty starts from scratch.
        :returns: an iterator of complete schedules.
        :raises: SearchStopped - the control callback cancels iteration.
        """
        self.schedule = list(prefix)
        for schedule in self.walk():
            yield schedule


def split_depth(config: dict) -> int:
    """
    Choose a task-splitting depth using an estimate of team combinations.
    Consider at most the first six shifts; the estimate does not include every constraint.
    :param config: validated run configuration.
    :returns: task-splitting depth measured in shifts.
    """
    import math

    target = config["processes"] * 8
    branches = 1
    slots = build_slots(config)

    for index, slot in enumerate(slots):
        branches *= math.comb(len(slot["available"]), slot["count"])
        if branches >= target or index >= 5:
            return index + 1
    return len(slots)
