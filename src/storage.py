"""
One writer per run; each application instance gets its own directory.
"""

import csv
import json
import os
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path


def default_output() -> Path:
    """
    Return the results directory under LOCALAPPDATA or the user home directory.
    :returns: the results directory path.
    """
    base = os.environ.get("LOCALAPPDATA")
    if base is not None and base != "":
        return Path(base) / "HospitalPlanner" / "runs"
    return Path.home() / "HospitalPlanner" / "runs"


def atomic_json(path: Path, value: object) -> None:
    """
    Write JSON through a temporary file, synchronization and final replacement.
    The previous file stays intact until replacement succeeds. Write errors propagate to the caller.
    :param path: destination path; its parent directory must already exist.
    :param value: jSON-serializable value to save.
    :raises: OSError - the temporary file cannot be written, synchronized or moved into place.
    :raises: TypeError - the value contains an object that JSON cannot serialize.
    :raises: ValueError - the value contains a circular reference.
    """
    temporary = path.with_suffix(path.suffix + ".tmp")

    with open(temporary, "w", encoding="utf-8") as target:
        json.dump(value, target, ensure_ascii=False, indent=2)
        target.flush()
        os.fsync(target.fileno())
    os.replace(temporary, path)


class RunStorage:
    """
    Manage one run directory; a single coordinator writes results and events.
    """
    def __init__(self, base: str | Path, config: dict) -> None:
        """
        Create a separate run directory and open the event and result files.
        :param base: parent directory for run folders.
        :param config: validated run configuration.
        :raises: OSError - the run directory or its files cannot be created or written.
        """
        base = Path(base).expanduser()
        base.mkdir(parents=True, exist_ok=True)

        self.directory = Path(tempfile.mkdtemp(prefix="run_", dir=base))
        self.events = None
        self.results = None
        self.last_sync = time.perf_counter()

        try:
            atomic_json(self.directory / "config.json", config)
            self.events = open((self.directory / "events.jsonl"), "a", encoding="utf-8")
            self.results = open((self.directory / "results.jsonl"), "a", encoding="utf-8")
            self.log("start", {"pid": os.getpid(), "processes": config["processes"]})
            atomic_json(self.directory / "summary.json", {"state": "running", "complete": False})
        except OSError:
            self.close()
            raise

    def log(self, event: str, details: dict) -> None:
        """
        Append an event with its timestamp and thread name to the JSONL log.
        :param event: event name to record.
        :param details: jSON-serializable dictionary describing the event.
        :raises: OSError - the log cannot be written or flushed.
        :raises: TypeError - event details contain data that JSON cannot serialize.
        :raises: ValueError - event details contain a circular reference.
        """
        record = {
            "time": datetime.now().astimezone().isoformat(),
            "thread": threading.current_thread().name,
            "event": event,
            "details": details
        }
        self.events.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.events.flush()

    def save_result(self, number: int, schedule: tuple) -> None:
        """
        Write one schedule as a JSONL record and flush the Python buffer.
        :param number: sequential schedule number.
        :param schedule: complete schedule as a tuple of doctor-ID tuples, ordered by shift.
        :raises: OSError - the result file cannot be written or flushed.
        """
        record = {"number": number, "teams": schedule}
        self.results.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.results.flush()

    def sync(self, force: bool = False) -> None:
        """
        Request disk synchronization once per second, or immediately when forced.
        :param force: perform the operation immediately rather than waiting for its usual interval.
        :raises: OSError - the files cannot be flushed or synchronized with storage.
        """
        if force or time.perf_counter() - self.last_sync >= 1:
            for stream in (self.events, self.results):
                stream.flush()
                os.fsync(stream.fileno())
            self.last_sync = time.perf_counter()

    def finish(self, summary: dict) -> None:
        """
        Log completion, synchronize data and save the final run summary.
        :param summary: final run state.
        :raises: OSError - the event, result files or final summary cannot be written or synchronized.
        """
        self.log("finish", summary)
        self.sync(force=True)
        atomic_json(self.directory / "summary.json", summary)

    def close(self) -> list[OSError]:
        """
        Close the files and return any closing errors instead of hiding them.
        :returns: closing errors, or an empty list if closing succeeded.
        """
        errors = []
        for stream in (self.events, self.results):
            if stream is not None:
                try:
                    stream.close()
                except OSError as error:
                    errors.append(error)
        return errors


def export_csv(directory: str | Path, destination: str | Path, slots: list[dict], doctors: dict[str, str]) -> int:
    """
    Stream saved schedules into a new CSV file and return their count.
    Do not load the entire result set into memory. An existing destination is not overwritten on Windows.
    :param directory: run directory containing saved results.
    :param destination: path to a new CSV file.
    :param slots: shift descriptions in chronological order.
    :param doctors: mapping from doctor IDs to display names.
    :returns: number of exported schedules.
    :raises: ValueError - the destination is a protected run file or the saved JSON or schedule length is invalid.
    :raises: KeyError - a required record field or doctor ID is missing.
    :raises: TypeError - a saved record has an incompatible data type.
    :raises: FileExistsError - the destination file already exists.
    :raises: OSError - the source or destination storage cannot be read, written or renamed.
    """
    directory = Path(directory)
    source_path = directory / "results.jsonl"
    destination = Path(destination).expanduser().resolve()

    protected_files = [
        source_path.resolve(),
        (directory / "config.json").resolve(),
        (directory / "events.jsonl").resolve(),
        (directory / "summary.json").resolve()
    ]

    if destination in protected_files:
        raise ValueError("Export nesmi prepsat soubory vypoctu.")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix="export_",
        suffix=".tmp",
        dir=destination.parent
    )
    temporary = Path(temporary_name)
    count = 0
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8-sig", newline="") as target:
            writer = csv.writer(target, delimiter=";")
            writer.writerow(["Rozpis", "Datum", "Sluzba", "Lekari"])
            with source_path.open("r", encoding="utf-8") as source:
                for line in source:
                    record = json.loads(line)
                    if len(record["teams"]) != len(slots):
                        raise ValueError("Poskozeny rozpis ve vysledcich.")
                    for slot, team in zip(slots, record["teams"]):
                        names = []
                        for identifier in team:
                            names.append(doctors[identifier])
                        if slot["shift"] == "day":
                            shift = "Denni"
                        else:
                            shift = "Nocni"
                        writer.writerow([
                            record["number"],
                            slot["date"].isoformat(),
                            shift,
                            ", ".join(names)
                        ])
                    count += 1
            target.flush()
            os.fsync(target.fileno())
        if destination.exists():
            raise FileExistsError("Cilovy soubor uz existuje. Zvolte nove jmeno.")
        os.rename(temporary, destination)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
    return count
