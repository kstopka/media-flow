import json
import os
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

from .commands import run_discovery
from .model import Device

# Funkcja zwracająca listę punktów montowania dla danego urządzenia
def mountpoints(device: dict) -> list[str]:
    paths = [path for path in device.get("mountpoints") or [] if path]
    for child in device.get("children", []):
        paths.extend(mountpoints(child))
    return paths

# Funkcja generująca unikalny identyfikator dysku na podstawie jego właściwości
def disk_id(disk: dict) -> str:
    if disk["name"].startswith("mmcblk"):
        try:
            cid = (Path("/sys/class/block") / disk["name"] / "device/cid").read_text().strip()
        except OSError:
            cid = ""
        if cid:
            return f"disk:cid:{cid}"
    if disk["tran"] == "usb" or disk["rm"]:
        keys = ("wwn", "ptuuid", "uuid", "serial")
    else:
        keys = ("wwn", "serial", "ptuuid", "uuid")
    for key in keys:
        if disk[key]:
            return f"disk:{key}:{disk[key]}"
    return f"disk:path:{disk['path']}"

# Funkcja zwracająca listę dostępnych dysków jako obiekty Device
def list_disks() -> list[Device]:
    output = run_discovery(
        "lsblk", "--json", "--bytes", "--output",
        "NAME,PATH,TYPE,SIZE,MODEL,TRAN,RM,WWN,SERIAL,PTUUID,UUID,MOUNTPOINTS",
    )
    disks = [disk for disk in json.loads(output)["blockdevices"] if disk["type"] == "disk" and disk["size"]]
    ids = [disk_id(disk) for disk in disks]
    counts = Counter(ids)
    devices = []
    for disk, identifier in zip(disks, ids):
        path = disk["path"]
        details = [path, f"{disk['size'] / 1_000_000_000:.1f} GB"]
        if disk["tran"]:
            details.append(disk["tran"].upper())
        mounts = tuple(dict.fromkeys(mountpoints(disk)))
        mounted_at = ", ".join(mounts) or "Brak montowania"
        if counts[identifier] > 1:
            identifier = f"disk:path:{path}"
        devices.append(Device(identifier, disk["model"] or path, f"{' · '.join(details)}\n{mounted_at}", mounts=mounts))
    return devices

# Funkcja zwracająca listę punktów montowania dla danego dysku na podstawie jego identyfikatora
def device_mounts(identifier: str) -> list[str]:
    disk = next((disk for disk in list_disks() if disk.id == identifier), None)
    return list(disk.mounts) if disk else []

# Funkcja sprawdzająca, czy dany folder znajduje się na jednym z punktów montowania dysku i zwracająca jego ścieżkę względną do punktu montowania
def folder_on_device(folder: Path, mounts: list[str]) -> Path | None:
    candidate = folder.resolve(strict=True)
    if not candidate.is_dir():
        return None
    filesystem = candidate.stat().st_dev
    for location in mounts:
        try:
            mount = Path(location).resolve(strict=True)
            if candidate.is_relative_to(mount) and filesystem == mount.stat().st_dev:
                return candidate
        except OSError:
            continue
    return None


def local_files(folder: Path, *, skip_directory: Callable[[Path], bool] | None = None) -> Iterator[os.DirEntry[str]]:
    pending = [folder]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    child = Path(entry.path)
                    if skip_directory is None or not skip_directory(child):
                        pending.append(child)
                elif entry.is_file(follow_symlinks=False):
                    yield entry


def move_without_overwrite(source: Path, destination: Path) -> None:
    run_discovery("mv", "-nT", "--", str(source), str(destination))
    if source.exists():
        raise FileExistsError(f"Ścieżka „{destination}” jest już zajęta.")
