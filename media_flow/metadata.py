import json
import os
import subprocess
from datetime import datetime
from pathlib import Path


def read_metadata(paths: list[Path], *tags: str) -> dict[str, dict]:
    metadata = {}
    for offset in range(0, len(paths), 32):
        batch = paths[offset:offset + 32]
        try:
            result = subprocess.run(
                ["exiftool", "-j", "-G1", "-api", "QuickTimeUTC=1", "-Error",
                 *tags, "--", *map(str, batch)],
                capture_output=True, encoding="utf-8", errors="replace", timeout=120,
                env={**os.environ, "TZ": "UTC"},
            )
        except FileNotFoundError as error:
            raise OSError("Brakuje programu ExifTool.") from error

        # ExifTool może zwrócić częściowy wynik JSON, gdy nie odczyta jednego z plików.
        try:
            records = json.loads(result.stdout)
            metadata.update((record["SourceFile"], record) for record in records)
        except (ValueError, KeyError, TypeError) as error:
            detail = result.stderr.strip() or str(error)
            raise ValueError(f"Nie udało się odczytać wyniku ExifTool.\n{detail}") from error
    return metadata


def parse_metadata_date(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    date_format = "%Y:%m:%d %H:%M:%S"
    if len(value) > 19:
        date_format += "%z"
    try:
        return datetime.strptime(value, date_format)
    except ValueError:
        return None
