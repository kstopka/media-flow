import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .devices.disks import move_without_overwrite
from .import_analysis import ImportAnalysis, destination_exists


REVIEW_DIRECTORY = "Do sprawdzenia"


@dataclass
class MetadataReview:
    moved: list[str]
    errors: list[str]


def _read_metadata(paths: list[Path]) -> dict[str, dict]:
    metadata = {}
    for offset in range(0, len(paths), 32):
        batch = paths[offset:offset + 32]
        try:
            result = subprocess.run(
                ["exiftool", "-j", "-G1", "-api", "QuickTimeUTC=1",
                 "-ExifIFD:DateTimeOriginal", "-QuickTime:CreateDate", "-Error",
                 "--", *map(str, batch)],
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


def _valid_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    date_format = "%Y:%m:%d %H:%M:%S"
    if len(value) > 19:
        date_format += "%z"
    try:
        datetime.strptime(value, date_format)
    except ValueError:
        return False
    return True


def check_import_metadata(analysis: ImportAnalysis) -> MetadataReview:
    paths = [file.destination for file in analysis.files]
    metadata = _read_metadata(paths)
    review = MetadataReview(moved=[], errors=[])
    for path in paths:
        relative = path.relative_to(analysis.staging)
        record = metadata.get(str(path))
        if record is None:
            review.errors.append(f"{relative} — brak wyniku odczytu metadanych.")
            continue
        error = record.get("ExifTool:Error")
        if error and error not in {"Unknown file type", "File is empty", "File format error"}:
            review.errors.append(f"{relative} — {error}")
            continue
        if _valid_date(record.get("ExifIFD:DateTimeOriginal")):
            continue
        if path.suffix.casefold() in {".mp4", ".mov"} and _valid_date(record.get("QuickTime:CreateDate")):
            continue

        destination = path.parent / REVIEW_DIRECTORY / path.name
        try:
            if not destination_exists(analysis.staging, path, analysis.staging_device):
                raise FileNotFoundError("Brakuje skopiowanego pliku.")
            if destination_exists(analysis.staging, destination, analysis.staging_device, create_parents=True):
                raise FileExistsError(f"Plik już istnieje w katalogu „{REVIEW_DIRECTORY}”.")
            move_without_overwrite(path, destination)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            detail = (error.stderr or "").strip() if isinstance(error, subprocess.CalledProcessError) else ""
            review.errors.append(f"{relative} — {detail or error}")
        else:
            review.moved.append(str(destination.relative_to(analysis.staging)))
    return review
