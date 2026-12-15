import os
import shlex
import subprocess
from pathlib import Path
from tempfile import TemporaryFile

from .config import config_devices, read_config
from .devices.commands import run_discovery
from .devices.disks import device_mounts, folder_on_device, list_disks


def _check_android_directory(serial: str, folder: str) -> None:
    directory = shlex.quote(folder)
    command = (
        f"if [ ! -d {directory} ]; then echo missing; "
        f"elif [ ! -r {directory} ] || [ ! -x {directory} ]; then echo denied; "
        "else echo ready; fi"
    )
    status = run_discovery("adb", "-s", serial, "shell", "-T", command).strip()
    if status == "missing":
        raise ValueError("Katalog nie istnieje lub jest niedostępny.")
    if status == "denied":
        raise ValueError("Brak uprawnień do odczytu katalogu.")
    if status != "ready":
        raise ValueError("Telefon nie potwierdził dostępu do katalogu.")


def _check_staging_location(folder: Path, mounts: list[str]) -> None:
    nearest = folder
    while True:
        try:
            nearest.stat()
            break
        except FileNotFoundError:
            if nearest == nearest.parent:
                raise
            nearest = nearest.parent
    if not nearest.is_dir():
        raise NotADirectoryError(f"Ścieżka {nearest} jest zajęta przez plik.")
    if folder_on_device(nearest, mounts) is None:
        raise ValueError("Katalog znajduje się poza wybranym dyskiem lokalnym.")


def _error_detail(error: Exception) -> str:
    if isinstance(error, subprocess.CalledProcessError) and error.stderr:
        return error.stderr.strip() or str(error)
    return str(error)


def validate_import(path: Path, flow: dict) -> list[str]:
    devices = {device["id"]: device for device in config_devices(read_config(path))}
    source_id, staging_id = flow["sourceDeviceId"], flow["stagingDeviceId"]
    errors = []
    try:
        disks = {disk.id: list(disk.mounts) for disk in list_disks()}
        disk_error = ""
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        disks = {}
        disk_error = _error_detail(error)

    for role, identifier, label in (
        ("source", source_id, "źródło danych"),
        ("staging", staging_id, "dysk lokalny"),
    ):
        device = devices.get(identifier, {})
        name = device.get("name") or identifier
        if device.get("type") != role:
            errors.append(f"Brak urządzenia „{name}” w konfiguracji dla roli {label}.")
        elif identifier.startswith("disk:") and disks.get(identifier):
            continue
        elif role == "source" and identifier.startswith("adb:"):
            try:
                status = run_discovery("adb", "-s", identifier.removeprefix("adb:"), "get-state").strip()
                if status != "device":
                    raise ValueError(status or "Telefon nie jest gotowy do pracy przez ADB.")
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                errors.append(f"Urządzenie „{name}” jest niedostępne. {_error_detail(error)}")
        else:
            detail = disk_error or "Podłącz i zamontuj dysk."
            errors.append(f"Urządzenie „{name}” jest niedostępne. {detail}")

    if errors:
        return errors

    source = flow["sourceDirectory"]
    source_name = devices[source_id]["name"]
    try:
        if not Path(source).is_absolute():
            raise ValueError("Wymagana jest ścieżka bezwzględna.")
        if source_id.startswith("adb:"):
            _check_android_directory(source_id.removeprefix("adb:"), source)
        else:
            folder = folder_on_device(Path(source), disks[source_id])
            if folder is None:
                raise ValueError("Ścieżka nie jest katalogiem na wybranym urządzeniu.")
            if not os.access(folder, os.X_OK):
                raise PermissionError("Brak uprawnień do otwarcia katalogu.")
            with os.scandir(folder):
                pass
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        errors.append(
            f"Brak dostępu do katalogu źródłowego „{source}” na urządzeniu „{source_name}”. {_error_detail(error)}"
        )

    staging = Path(flow["stagingDirectory"])
    staging_name = devices[staging_id]["name"]
    try:
        if not staging.is_absolute():
            raise ValueError("Wymagana jest ścieżka bezwzględna.")
        staging_folder = staging.resolve()
        mounts = device_mounts(staging_id)
        if not mounts:
            raise ValueError("Dysk lokalny jest niedostępny. Podłącz go i zamontuj.")
        _check_staging_location(staging_folder, mounts)
        if not errors:
            staging_folder.mkdir(parents=True, exist_ok=True)
            _check_staging_location(staging_folder, mounts)
            with TemporaryFile(dir=staging_folder):
                pass
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        errors.append(
            f"Brak dostępu do katalogu importu „{staging}” na dysku „{staging_name}”. {_error_detail(error)}"
        )

    return errors
