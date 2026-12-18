import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from shutil import copystat, disk_usage
from stat import S_ISREG
from threading import Event
from time import monotonic

from .archive_analysis import ArchiveAnalysis, ArchiveDirectory, ArchiveFile, ArchiveValidation, check_archive_available
from .devices.commands import run_discovery
from .devices.disks import device_mounts
from .import_analysis import destination_stat


@dataclass
class ArchiveCopyResult:
    analysis: ArchiveAnalysis
    copied_files: int = 0
    copied_bytes: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)
    cancelled: bool = False
    changed: bool = False


@dataclass(frozen=True)
class ArchiveProgress:
    disk: str
    current: str
    copied_files: int
    file_count: int
    copied_bytes: int
    total_bytes: int
    elapsed: float
    syncing: bool = False


def _check_source(file: ArchiveFile, metadata: os.stat_result) -> None:
    if not S_ISREG(metadata.st_mode) or metadata.st_size != file.size or metadata.st_mtime_ns != file.mtime_ns:
        raise OSError("Plik źródłowy zmienił się od czasu analizy.")


def _copy_archive_file(file: ArchiveFile, progress: Callable[[int], None]) -> None:
    created = None
    complete = False
    try:
        with file.source.open("rb") as source:
            _check_source(file, os.fstat(source.fileno()))
            with file.destination.open("xb") as target:
                created = os.fstat(target.fileno())
                written = 0
                while chunk := source.read(1024 * 1024):
                    if written + len(chunk) > file.size:
                        raise OSError(f"Kopia przekroczyła oczekiwany rozmiar {file.size} B.")
                    written += target.write(chunk)
                    progress(written)
                target.flush()
                size = os.fstat(target.fileno()).st_size
                if size != file.size:
                    raise OSError(f"Rozmiar kopii wynosi {size} B, oczekiwano {file.size} B.")
                original = os.fstat(source.fileno())
                current = file.source.stat(follow_symlinks=False)
                _check_source(file, original)
                _check_source(file, current)
                if not os.path.samestat(original, current):
                    raise OSError("Plik źródłowy został zastąpiony podczas kopiowania.")
                copystat(file.source, file.destination)
        complete = True
    finally:
        if created is not None and not complete:
            try:
                current = file.destination.stat(follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                if os.path.samestat(created, current):
                    file.destination.unlink(missing_ok=True)


def _copy_destination(
    source: ArchiveDirectory, result: ArchiveCopyResult, progress: Callable[[ArchiveProgress], None],
    cancel_requested: Event,
) -> None:
    analysis = result.analysis
    target = analysis.destination
    check_archive_available(source, device_mounts(source.device_id))
    check_archive_available(target, device_mounts(target.device_id))
    total_bytes = analysis.total_bytes
    file_count = len(analysis.files)
    missing = total_bytes - disk_usage(target.directory).free
    if missing > 0:
        raise ValueError(f"Za mało miejsca na dysku. Brakuje {missing} B.")

    started = monotonic()
    last_update = float("-inf")
    for file in analysis.files:
        if cancel_requested.is_set():
            result.cancelled = True
            break
        name = str(file.destination.relative_to(target.directory))

        def report(current_bytes: int) -> None:
            nonlocal last_update
            now = monotonic()
            if now - last_update >= 0.1:
                progress(ArchiveProgress(target.name, name, result.copied_files, file_count,
                                         result.copied_bytes + current_bytes, total_bytes, now - started))
                last_update = now

        try:
            report(0)
            current_source = destination_stat(source.directory, file.source, source.filesystem)
            if current_source is None:
                raise FileNotFoundError("Brakuje pliku źródłowego.")
            _check_source(file, current_source)
            result.changed = True
            existing = destination_stat(target.directory, file.destination, target.filesystem, create_parents=True)
            if existing is not None:
                if existing.st_size != file.size:
                    raise FileExistsError("Po analizie pojawił się plik docelowy o innym rozmiarze.")
                result.skipped += 1
                file_count -= 1
                total_bytes -= file.size
                continue
            _copy_archive_file(file, report)
        except (OSError, ValueError) as error:
            raise OSError(f"Nie udało się skopiować „{name}”.\n{error}") from error
        result.copied_files += 1
        result.copied_bytes += file.size


def copy_archive(
    validation: ArchiveValidation, analyses: list[ArchiveAnalysis], progress: Callable[[ArchiveProgress], None],
    cancel_requested: Event,
) -> list[ArchiveCopyResult]:
    results = []
    for analysis in analyses:
        result = ArchiveCopyResult(analysis)
        results.append(result)
        target = analysis.destination
        needs_sync = bool(analysis.moved_to_errors or analysis.removed_empty_directories)
        if analysis.ready and analysis.files:
            if cancel_requested.is_set():
                result.cancelled = True
            else:
                try:
                    _copy_destination(validation.source, result, progress, cancel_requested)
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    result.errors.append(str(error))
                needs_sync = needs_sync or result.changed

        if needs_sync:
            progress(ArchiveProgress(target.name, "", result.copied_files,
                                     len(analysis.files) - result.skipped, result.copied_bytes,
                                     analysis.total_bytes, 0, syncing=True))
            try:
                check_archive_available(target, device_mounts(target.device_id))
                run_discovery("sync", "-f", "--", str(target.directory), timeout=None)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                detail = (error.stderr or "").strip() if isinstance(error, subprocess.CalledProcessError) else ""
                result.errors.append(f"Nie udało się zsynchronizować dysku. {detail or error}")
    return results
