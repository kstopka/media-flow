import subprocess
from dataclasses import dataclass
from pathlib import Path

from .devices.disks import device_mounts, folder_on_device, local_files, move_without_overwrite
from .import_analysis import REVIEW_DIRECTORY, destination_exists
from .metadata import parse_metadata_date, read_metadata
from .sort_flow import SortMethod


@dataclass
class SortResult:
    moved: int
    undated: int
    errors: list[str]


def sort_files(flow: dict) -> SortResult:
    method = SortMethod(flow.get("method", SortMethod.MEDIA_BY_MONTH))
    mounts = device_mounts(flow["stagingDeviceId"])
    source = folder_on_device(Path(flow["stagingDirectory"]), mounts)
    destination = folder_on_device(Path(flow["destinationDirectory"]), mounts)
    if source is None or destination is None:
        raise ValueError("Katalog staging i katalog docelowy muszą być dostępne na wybranym dysku lokalnym.")

    return _sort_media(source, destination, method)


def _sort_media(source: Path, destination: Path, method: SortMethod) -> SortResult:
    source_device = source.stat().st_dev
    destination_device = destination.stat().st_dev

    def skip_directory(folder: Path) -> bool:
        return folder == destination or folder.name in {REVIEW_DIRECTORY, "errors"}

    paths = [Path(entry.path) for entry in local_files(source, skip_directory=skip_directory)]
    metadata = read_metadata(paths, "-File:MIMEType", "-ExifIFD:DateTimeOriginal", "-QuickTime:CreateDate")
    result = SortResult(moved=0, undated=0, errors=[])
    for path in paths:
        record = metadata.get(str(path))
        if record is None:
            result.errors.append(f"{path.relative_to(source)} — brak wyniku odczytu metadanych.")
            continue
        mime_type = record.get("File:MIMEType", "")
        if mime_type.startswith("image/"):
            date = parse_metadata_date(record.get("ExifIFD:DateTimeOriginal"))
        elif mime_type.startswith("video/"):
            date = parse_metadata_date(record.get("QuickTime:CreateDate"))
            if date is not None and date.tzinfo is not None:
                date = date.astimezone()
        else:
            continue

        if date is None:
            result.undated += 1
            continue

        year = f"{date.year:04d}"
        date_folder = date.date().isoformat() if method is SortMethod.GOPRO_BY_DAY else f"{date.month:02d}.{year}"
        target = destination / year / date_folder / path.name
        if path == target:
            continue
        try:
            if not destination_exists(source, path, source_device):
                raise FileNotFoundError("Brakuje pliku w katalogu staging.")
            if destination_exists(destination, target, destination_device, create_parents=True):
                raise FileExistsError(f"Plik „{target.relative_to(destination)}” już istnieje w katalogu docelowym.")
            move_without_overwrite(path, target)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            detail = (error.stderr or "").strip() if isinstance(error, subprocess.CalledProcessError) else ""
            result.errors.append(f"{path.relative_to(source)} — {detail or error}")
        else:
            result.moved += 1
    return result
