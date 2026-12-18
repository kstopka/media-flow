import errno
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from shutil import disk_usage
from stat import S_ISDIR, S_ISREG
from tempfile import TemporaryFile

from .config import config_devices, read_config
from .devices.disks import folder_on_device, list_disks, local_files
from .import_analysis import destination_stat, move_to_errors


@dataclass(frozen=True)
class ArchiveDirectory:
    device_id: str
    name: str
    directory: Path
    filesystem: int


@dataclass(frozen=True)
class ArchiveValidation:
    source: ArchiveDirectory
    destinations: list[ArchiveDirectory]
    errors: list[str]


@dataclass(frozen=True)
class ArchiveFile:
    source: Path
    destination: Path
    size: int
    mtime_ns: int


@dataclass
class ArchiveAnalysis:
    destination: ArchiveDirectory
    files: list[ArchiveFile] = field(default_factory=list)
    skipped: int = 0
    free_bytes: int | None = None
    moved_to_errors: list[str] = field(default_factory=list)
    removed_empty_directories: int = 0
    errors: list[str] = field(default_factory=list)
    ready: bool = True

    @property
    def total_bytes(self) -> int:
        return sum(file.size for file in self.files)


def _validate_directory(
    identifier: str, directory: str, role: str, devices: dict[str, dict], mounts: dict[str, list[str]]
) -> ArchiveDirectory:
    device = devices.get(identifier, {})
    name = device.get("name") or identifier
    if device.get("type") != role or not identifier.startswith("disk:"):
        raise ValueError(f"Nieprawidłowa rola urządzenia „{name}” w konfiguracji.")
    if not mounts.get(identifier):
        raise ValueError("Urządzenie jest niedostępne. Podłącz i zamontuj dysk.")
    folder = Path(directory)
    if not folder.is_absolute():
        raise ValueError("Wymagana jest ścieżka bezwzględna.")
    resolved = folder_on_device(folder, mounts[identifier])
    if resolved is None:
        raise ValueError("Katalog znajduje się poza wybranym dyskiem.")
    if not os.access(resolved, os.R_OK | os.X_OK):
        raise PermissionError("Brak uprawnień do odczytu katalogu.")
    with os.scandir(resolved):
        pass
    if role == "archive":
        with TemporaryFile(dir=resolved):
            pass
    return ArchiveDirectory(identifier, name, resolved, resolved.stat().st_dev)


def validate_archive(path: Path, flow: dict) -> ArchiveValidation:
    devices = {item["id"]: item for item in config_devices(read_config(path))}
    mounts = {disk.id: list(disk.mounts) for disk in list_disks()}
    source_id = flow["sourceDeviceId"]
    try:
        source = _validate_directory(source_id, flow["sourceDirectory"], "staging", devices, mounts)
    except (OSError, ValueError) as error:
        name = devices.get(source_id, {}).get("name") or source_id
        raise ValueError(f"Źródło „{name}” ({flow['sourceDirectory']}) — {error}") from error
    destinations = []
    errors = []
    for location in flow["destinations"]:
        identifier = location["deviceId"]
        name = devices.get(identifier, {}).get("name") or identifier
        try:
            target = _validate_directory(identifier, location["directory"], "archive", devices, mounts)
            if any(target.directory.is_relative_to(other.directory) or other.directory.is_relative_to(target.directory)
                   for other in (source, *destinations)):
                raise ValueError("Katalogi źródłowy i archiwalne muszą być niezależne.")
        except (OSError, ValueError) as error:
            errors.append(f"{name} ({location['directory']}) — {error}")
            continue
        destinations.append(target)
    return ArchiveValidation(source, destinations, errors)


def check_archive_available(directory: ArchiveDirectory, mounts: list[str]) -> None:
    folder = folder_on_device(directory.directory, mounts)
    if folder is None or folder != directory.directory or folder.stat().st_dev != directory.filesystem:
        raise ValueError(f"Urządzenie „{directory.name}” jest niedostępne.")


def _remove_empty_error_directories(target: ArchiveDirectory) -> int:
    root = target.directory / "errors"
    try:
        metadata = root.lstat()
    except FileNotFoundError:
        return 0
    if not S_ISDIR(metadata.st_mode) or metadata.st_dev != target.filesystem:
        raise ValueError(f"Ścieżka „{root}” blokuje katalog errors.")

    directories = [root]
    for directory in directories:
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False) and entry.stat(follow_symlinks=False).st_dev == target.filesystem:
                    directories.append(Path(entry.path))

    removed = 0
    for directory in reversed(directories):
        try:
            directory.rmdir()
        except FileNotFoundError:
            continue
        except OSError as error:
            if error.errno not in {errno.ENOTEMPTY, errno.EEXIST}:
                raise
        else:
            removed += 1
    return removed


def analyze_archive(validation: ArchiveValidation) -> list[ArchiveAnalysis]:
    if not validation.destinations:
        return []
    mounts = {disk.id: list(disk.mounts) for disk in list_disks()}
    check_archive_available(validation.source, mounts.get(validation.source.device_id, []))
    sources = []
    for entry in local_files(validation.source.directory):
        metadata = entry.stat(follow_symlinks=False)
        if S_ISREG(metadata.st_mode):
            sources.append((Path(entry.path), metadata))
    check_archive_available(validation.source, mounts.get(validation.source.device_id, []))

    analyses = []
    for target in validation.destinations:
        result = ArchiveAnalysis(target)
        try:
            check_archive_available(target, mounts.get(target.device_id, []))
            _analyze_target(validation.source, sources, result)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            result.ready = False
            result.errors.append(str(error))
        analyses.append(result)
    return analyses


def _analyze_target(source: ArchiveDirectory, sources: list[tuple[Path, os.stat_result]], result: ArchiveAnalysis) -> None:
    target = result.destination
    candidates = [
        ArchiveFile(path, target.directory / path.relative_to(source.directory), metadata.st_size, metadata.st_mtime_ns)
        for path, metadata in sources
    ]
    reserved = {file.destination for file in candidates}
    source_has_errors = any(file.destination.relative_to(target.directory).parts[0].casefold() == "errors"
                            for file in candidates)
    if source_has_errors:
        result.errors.append("Katalog errors występuje w źródle. Pominięto automatyczne czyszczenie tego katalogu.")
    else:
        try:
            result.removed_empty_directories = _remove_empty_error_directories(target)
        except (OSError, ValueError) as error:
            result.errors.append(f"Nie udało się wyczyścić katalogu errors. {error}")

    conflicts = []
    for file in candidates:
        relative = file.destination.relative_to(target.directory)
        try:
            existing = destination_stat(target.directory, file.destination, target.filesystem)
        except (OSError, ValueError) as error:
            result.errors.append(f"{relative} — {error}")
            continue
        if existing is None:
            result.files.append(file)
        elif existing.st_size == file.size:
            result.skipped += 1
        else:
            differences = f"rozmiar kopii {existing.st_size} B, rozmiar źródła {file.size} B"
            conflicts.append((file, differences))

    result.free_bytes = disk_usage(target.directory).free
    planned_bytes = result.total_bytes + sum(file.size for file, _ in conflicts)
    if planned_bytes > result.free_bytes:
        result.files.extend(file for file, _ in conflicts)
        result.ready = False
        return

    for file, differences in conflicts:
        relative = file.destination.relative_to(target.directory)
        try:
            if source_has_errors:
                raise ValueError("Katalog errors jest częścią źródła i nie może służyć do przechowywania konfliktów.")
            folder = target.directory / "errors" / relative.parent
            moved = move_to_errors(file.destination, folder, target.directory, target.filesystem, reserved)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            detail = (error.stderr or "").strip() if isinstance(error, subprocess.CalledProcessError) else ""
            result.errors.append(f"{relative} — {differences}. Nie udało się przenieść kopii. {detail or error}")
        else:
            result.files.append(file)
            result.moved_to_errors.append(f"{relative} → {moved.relative_to(target.directory)} — {differences}")
