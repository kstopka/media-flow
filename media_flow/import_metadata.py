import subprocess
from dataclasses import dataclass

from .devices.disks import move_without_overwrite
from .import_analysis import REVIEW_DIRECTORY, ImportAnalysis, destination_exists, review_path
from .metadata import parse_metadata_date, read_metadata


@dataclass
class MetadataReview:
    moved: list[str]
    errors: list[str]


def check_import_metadata(analysis: ImportAnalysis) -> MetadataReview:
    paths = [file.destination for file in analysis.files] + analysis.existing_copies
    metadata = read_metadata(paths, "-ExifIFD:DateTimeOriginal", "-QuickTime:CreateDate")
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
        if parse_metadata_date(record.get("ExifIFD:DateTimeOriginal")) is not None:
            continue
        if (path.suffix.casefold() in {".mp4", ".mov"}
                and parse_metadata_date(record.get("QuickTime:CreateDate")) is not None):
            continue

        destination = review_path(path)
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
