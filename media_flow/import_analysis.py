import os
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from itertools import count
from pathlib import Path, PurePosixPath
from shutil import disk_usage
from stat import S_ISDIR, S_ISREG

from .devices.adb import android_file_stats
from .devices.disks import device_mounts, folder_on_device, local_files, move_without_overwrite


REVIEW_DIRECTORY = "Do sprawdzenia"


def review_path(path: Path) -> Path:
    return path.parent / REVIEW_DIRECTORY / path.name


@dataclass(frozen=True)
class ImportFile:
    source: str
    destination: Path
    mtime: int
    size: int


@dataclass(frozen=True)
class ImportAnalysis:
    files: list[ImportFile]
    existing_copies: list[Path]
    staging: Path
    staging_device: int
    free_bytes: int
    moved_to_errors: list[str]
    comparison_errors: list[str]
    started_at: datetime

    @property
    def file_count(self) -> int:
        return len(self.files)

    @property
    def total_bytes(self) -> int:
        return sum(file.size for file in self.files)


def _local_file_stats(folder: Path) -> Iterator[tuple[str, int, int]]:
    for entry in local_files(folder):
        metadata = entry.stat(follow_symlinks=False)
        if S_ISREG(metadata.st_mode):
            yield entry.path, metadata.st_mtime_ns // 1_000_000_000, metadata.st_size


def _destination_stat(
    staging: Path, destination: Path, staging_device: int, *, create_parents: bool = False
) -> os.stat_result | None:
    parent = staging
    parents = destination.relative_to(staging).parts[:-1]
    for part in ("", *parents):
        parent /= part
        if part and create_parents:
            parent.mkdir(exist_ok=True)
        try:
            metadata = parent.lstat()
        except FileNotFoundError:
            if part and not create_parents:
                return None
            raise
        if not S_ISDIR(metadata.st_mode) or metadata.st_dev != staging_device:
            raise ValueError(f"Katalog „{parent}” blokuje zapis na wybranym dysku.")

    try:
        metadata = destination.lstat()
    except FileNotFoundError:
        return None
    if not S_ISREG(metadata.st_mode) or metadata.st_dev != staging_device:
        raise ValueError(f"Ścieżka „{destination}” blokuje zapis na wybranym dysku.")
    return metadata


def destination_exists(
    staging: Path, destination: Path, staging_device: int, *, create_parents: bool = False
) -> bool:
    return _destination_stat(staging, destination, staging_device, create_parents=create_parents) is not None


def _copy_differences(file: ImportFile, existing: os.stat_result) -> list[str]:
    differences = []
    if existing.st_size != file.size:
        differences.append(f"rozmiar kopii {existing.st_size} B, rozmiar źródła {file.size} B")
    existing_mtime = existing.st_mtime_ns // 1_000_000_000
    if existing_mtime != file.mtime:
        copied_date = datetime.fromtimestamp(existing_mtime).isoformat(sep=" ")
        source_date = datetime.fromtimestamp(file.mtime).isoformat(sep=" ")
        differences.append(f"mtime kopii {copied_date}, mtime źródła {source_date}")
    return differences


def _move_to_errors(
    path: Path, folder: Path, staging: Path, staging_device: int, reserved: set[Path]
) -> Path:
    if folder in reserved:
        raise ValueError(f"Ścieżka „{folder}” jest zarezerwowana dla pliku źródłowego.")
    destination = folder / path.name
    numbers = count(2)
    while destination in reserved or os.path.lexists(destination):
        destination = folder / f"{path.stem}.{next(numbers)}{path.suffix}"
    if destination_exists(staging, destination, staging_device, create_parents=True):
        raise FileExistsError(f"Ścieżka „{destination}” jest już zajęta.")
    move_without_overwrite(path, destination)
    return destination


def analyze_import(flow: dict) -> ImportAnalysis:
    started_at = datetime.now().astimezone()
    source_id = flow["sourceDeviceId"]
    source_directory = flow["sourceDirectory"]
    start_date = flow.get("startDate")
    cutoff = datetime.fromisoformat(start_date).timestamp() if start_date else None
    ignored = {extension.casefold() for extension in flow.get("ignoredExtensions", [])}
    staging = folder_on_device(Path(flow["stagingDirectory"]), device_mounts(flow["stagingDeviceId"]))
    if staging is None:
        raise ValueError("Katalog importu jest niedostępny na wybranym dysku lokalnym.")
    staging_device = staging.stat().st_dev

    local_source = None
    if source_id.startswith("adb:"):
        source_root = PurePosixPath(source_directory)
        files = android_file_stats(source_id.removeprefix("adb:"), source_directory)
    else:
        local_source = folder_on_device(Path(source_directory), device_mounts(source_id))
        if local_source is None:
            raise ValueError("Katalog źródłowy jest niedostępny na wybranym urządzeniu.")
        if staging.is_relative_to(local_source) or local_source.is_relative_to(staging):
            raise ValueError("Wybierz osobne, niezagnieżdżone katalogi źródła i importu.")
        source_root = local_source
        files = _local_file_stats(local_source)

    candidates = []
    for name, mtime, size in files:
        source = PurePosixPath(name)
        if cutoff is not None and mtime < cutoff:
            continue
        if source.suffix[1:].casefold() in ignored:
            continue
        relative = source.relative_to(source_root)
        if not relative.parts or ".." in relative.parts:
            raise ValueError(f"Nieprawidłowa ścieżka źródłowa „{name}”.")
        candidates.append(ImportFile(name, staging / relative, mtime, size))

    reserved = {file.destination for file in candidates}
    selected = []
    existing_copies = []
    mismatches = []
    for file in candidates:
        reviewed = review_path(file.destination)
        locations = (file.destination,) if reviewed in reserved else (file.destination, reviewed)
        matches = []
        differing_copies = []
        for location in locations:
            existing = _destination_stat(staging, location, staging_device)
            if existing is None:
                continue
            differences = _copy_differences(file, existing)
            if differences:
                differing_copies.append((location, " oraz ".join(differences)))
            else:
                matches.append(location)
        if differing_copies:
            mismatches.append((file, differing_copies, not matches))
        elif not matches:
            selected.append(file)
        if matches == [file.destination]:
            existing_copies.append(file.destination)

    if local_source is not None and folder_on_device(local_source, device_mounts(source_id)) is None:
        raise ValueError("Katalog źródłowy jest niedostępny na wybranym urządzeniu.")
    if staging.stat().st_dev != staging_device:
        raise ValueError("Katalog importu jest niedostępny na wybranym dysku lokalnym.")

    planned = selected + [file for file, _, needs_copy in mismatches if needs_copy]
    free_bytes = disk_usage(staging).free
    if sum(file.size for file in planned) > free_bytes:
        return ImportAnalysis(planned, existing_copies, staging, staging_device, free_bytes, [], [], started_at)

    moved_to_errors = []
    comparison_errors = []
    for file, differing_copies, needs_copy in mismatches:
        errors_before = len(comparison_errors)
        for existing_path, differences in differing_copies:
            relative = existing_path.relative_to(staging)
            try:
                moved = _move_to_errors(
                    existing_path, file.destination.parent / "errors", staging, staging_device, reserved,
                )
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                detail = (error.stderr or "").strip() if isinstance(error, subprocess.CalledProcessError) else ""
                comparison_errors.append(f"{relative} — {differences}. Nie udało się przenieść kopii. {detail or error}")
            else:
                moved_to_errors.append(f"{relative} → {moved.relative_to(staging)} — {differences}")
        if needs_copy and len(comparison_errors) == errors_before:
            selected.append(file)

    # Przy ponowieniu wcześniej skopiowane pliki mają mtime nie większe niż pliki pozostałe na liście.
    selected.sort(key=lambda file: file.mtime)
    return ImportAnalysis(
        selected, existing_copies, staging, staging_device, disk_usage(staging).free,
        moved_to_errors, comparison_errors, started_at,
    )
