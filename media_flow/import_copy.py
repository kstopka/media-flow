import os
from collections.abc import Callable
from pathlib import Path
from shutil import disk_usage
from threading import Event
from time import monotonic

from .devices.adb import open_android_file
from .devices.commands import run_discovery
from .devices.disks import device_mounts, folder_on_device
from .import_analysis import ImportAnalysis, ImportFile, destination_exists


def _copy_file(file: ImportFile, source_id: str, progress: Callable[[int], None]) -> None:
    created = complete = False
    try:
        with file.destination.open("xb") as target:
            created = True
            stream = (
                open_android_file(source_id.removeprefix("adb:"), file.source)
                if source_id.startswith("adb:")
                else Path(file.source).open("rb")
            )
            written = 0
            with stream as source:
                while chunk := source.read(1024 * 1024):
                    if written + len(chunk) > file.size:
                        raise OSError(f"Kopia przekroczyła oczekiwany rozmiar {file.size} B.")
                    written += target.write(chunk)
                    progress(written)

            target.flush()
            size = os.fstat(target.fileno()).st_size
            if size != file.size:
                raise OSError(f"Rozmiar kopii wynosi {size} B, oczekiwano {file.size} B.")
            os.utime(target.fileno(), (file.mtime, file.mtime))
        complete = True
    finally:
        if created and not complete:
            file.destination.unlink(missing_ok=True)


def _mounted_staging(flow: dict, analysis: ImportAnalysis) -> Path:
    staging = folder_on_device(analysis.staging, device_mounts(flow["stagingDeviceId"]))
    if staging is None or staging != analysis.staging or staging.stat().st_dev != analysis.staging_device:
        raise ValueError("Katalog importu jest niedostępny na wybranym dysku lokalnym.")
    return staging


def sync_import_destination(flow: dict, analysis: ImportAnalysis) -> None:
    staging = _mounted_staging(flow, analysis)
    run_discovery("sync", "-f", "--", str(staging), timeout=None)


def copy_import(
    flow: dict,
    analysis: ImportAnalysis,
    progress: Callable[[int, int, str], None],
    cancel_requested: Event,
) -> int:
    if not analysis.files or cancel_requested.is_set():
        return 0

    staging = _mounted_staging(flow, analysis)
    missing = analysis.total_bytes - disk_usage(staging).free
    if missing > 0:
        raise ValueError(f"Za mało miejsca na dysku. Brakuje {missing} B.")

    source_id = flow["sourceDeviceId"]
    if not source_id.startswith("adb:"):
        if folder_on_device(Path(flow["sourceDirectory"]), device_mounts(source_id)) is None:
            raise ValueError("Katalog źródłowy jest niedostępny na wybranym urządzeniu.")

    copied_bytes = 0
    last_update = float("-inf")
    for index, file in enumerate(analysis.files):
        if cancel_requested.is_set():
            return index
        name = str(file.destination.relative_to(staging))

        def report(current_bytes: int) -> None:
            nonlocal last_update
            now = monotonic()
            if now - last_update >= 0.1:
                progress(index, copied_bytes + current_bytes, name)
                last_update = now

        try:
            report(0)
            if destination_exists(staging, file.destination, analysis.staging_device, create_parents=True):
                raise FileExistsError("Plik pojawił się w katalogu docelowym po analizie.")
            _copy_file(file, source_id, report)
        except (OSError, ValueError) as error:
            raise OSError(f"Nie udało się skopiować „{name}”.\n{error}") from error
        copied_bytes += file.size
    return analysis.file_count
