import os
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

from .adb import list_android_files
from .disks import device_mounts, folder_on_device

# Funkcja zwracająca nazwy plików w lokalnym katalogu, rekurencyjnie przeszukując podkatalogi
def local_file_names(folder: Path) -> Iterator[str]:
    pending = [folder]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    yield entry.name

# Funkcja zwracająca listę rozszerzeń plików w katalogu źródłowym urządzenia lub lokalnym katalogu
def source_extensions(device_id: str, folder: str) -> list[str]:
    if device_id.startswith("adb:"):
        serial = device_id.removeprefix("adb:")
        files = list_android_files(serial, folder)
    else:
        mounts = device_mounts(device_id)
        local_folder = folder_on_device(Path(folder), mounts) if mounts else None
        if local_folder is None:
            raise ValueError("Katalog źródłowy jest niedostępny na tym urządzeniu.")
        files = local_file_names(local_folder)
    extensions = {PurePosixPath(file).suffix[1:].casefold() for file in files}
    extensions.discard("")
    return sorted(extensions)
