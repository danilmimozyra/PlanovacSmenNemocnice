"""
Validate and export the current configuration to a new JSON file.
"""

import os
import tempfile
from pathlib import Path

from src.config import validate_config
from src.storage import atomic_json


def export_config(config: dict, destination: str | Path) -> None:
    """
    Save an independent validated configuration through a temporary file.
    Existing destination files are not overwritten on the supported Windows platform.
    :param config: current in-memory configuration; it is not modified.
    :param destination: path to a new JSON file in an existing directory.
    :raises: ConfigError - the current configuration is invalid.
    :raises: ValueError - the destination does not have a .json extension.
    :raises: FileExistsError - the destination already exists.
    :raises: OSError - storage is unavailable or the file cannot be saved.
    """
    validated = validate_config(config)
    destination = Path(destination).expanduser().resolve()

    if destination.suffix.lower() != ".json":
        raise ValueError("Cilovy soubor musi mit priponu .json.")

    if destination.exists():
        raise FileExistsError("Soubor uz existuje. Zvolte nove jmeno.")

    with destination.open("x", encoding="utf-8") as target:
        json.dump(validated, target, ensure_ascii=False, indent=2)
