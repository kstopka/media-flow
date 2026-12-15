from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from shutil import disk_usage

from .devices.adb import android_file_stats
from .devices.disks import device_mounts, folder_on_device, local_files


@dataclass(frozen=True)
class ImportAnalysis:
    file_count: int
    total_bytes: int
    free_bytes: int


def _local_file_stats(folder: Path) -> Iterator[tuple[str, int, int]]:
    for entry in local_files(folder):
        metadata = entry.stat(follow_symlinks=False)
        yield entry.name, metadata.st_mtime_ns // 1_000_000_000, metadata.st_size


def analyze_import(flow: dict) -> ImportAnalysis:
    source_id = flow["sourceDeviceId"]
    source_directory = flow["sourceDirectory"]
    start_date = flow.get("startDate")
    cutoff = datetime.fromisoformat(start_date).timestamp() if start_date else None
    ignored = {extension.casefold() for extension in flow.get("ignoredExtensions", [])}

    local_source = None
    if source_id.startswith("adb:"):
        files = android_file_stats(source_id.removeprefix("adb:"), source_directory)
    else:
        local_source = folder_on_device(Path(source_directory), device_mounts(source_id))
        if local_source is None:
            raise ValueError("Katalog źródłowy jest niedostępny na wybranym urządzeniu.")
        files = _local_file_stats(local_source)

    count = total = 0
    for name, mtime, size in files:
        if cutoff is not None and mtime < cutoff:
            continue
        if PurePosixPath(name).suffix[1:].casefold() in ignored:
            continue
        count += 1
        total += size

    if local_source is not None and folder_on_device(local_source, device_mounts(source_id)) is None:
        raise ValueError("Katalog źródłowy jest niedostępny na wybranym urządzeniu.")
    staging = folder_on_device(Path(flow["stagingDirectory"]), device_mounts(flow["stagingDeviceId"]))
    if staging is None:
        raise ValueError("Katalog importu jest niedostępny na wybranym dysku lokalnym.")
    return ImportAnalysis(count, total, disk_usage(staging).free)
