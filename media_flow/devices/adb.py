import shlex
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from tempfile import TemporaryFile
from typing import BinaryIO

from .commands import run_discovery
from .model import Device

# Funkcja zwracająca listę podłączonych telefonów Android jako obiekty Device
def list_phones(*, ready_only: bool = False) -> list[Device]:
    output = run_discovery("adb", "devices", "-l")
    statuses = {
        "device": "Połączony",
        "unauthorized": "Wymaga autoryzacji",
        "offline": "Offline",
        "no permissions": "Brak uprawnień",
    }
    phones = []
    for line in output.partition("List of devices attached")[2].splitlines():
        fields = line.split()
        if len(fields) < 2:
            continue
        serial, state, *attributes = fields
        if state == "no" and attributes[:1] == ["permissions"]:
            state = "no permissions"
        if ready_only and state != "device":
            continue
        model = next((value[6:] for value in attributes if value.startswith("model:")), "")
        name = model.replace("_", " ") or serial
        phones.append(Device(f"adb:{serial}", name, f"{serial} · {statuses.get(state, state)}"))
    return phones

# Funkcja zwracająca listę podkatalogów i plików w katalogu Android jako krotki (ścieżka, czy_folder)
def list_android_directory(serial: str, folder: str) -> list[tuple[str, bool]]:
    find = f"find -H {shlex.quote(folder)} -mindepth 1 -maxdepth 1"
    command = f"{find} -type d -print0 && printf '\\000' && {find} -type f -print0"
    output = run_discovery("adb", "-s", serial, "shell", "-T", command)
    entries = output.split("\0")
    # An empty record separates the directory and file lists.
    boundary = entries.index("")
    folders = sorted(entries[:boundary], key=str.casefold)
    files = sorted(filter(None, entries[boundary + 1:]), key=str.casefold)
    return [(path, True) for path in folders] + [(path, False) for path in files]

# Funkcja zwracająca listę plików i folderów w katalogu Android jako krotki (ścieżka, czy_folder)
def list_android_files(serial: str, folder: str) -> list[str]:
    command = f"find -H {shlex.quote(folder)} -type f -print0"
    return run_discovery("adb", "-s", serial, "shell", "-T", command, timeout=60).split("\0")


def android_file_stats(serial: str, folder: str) -> list[tuple[str, int, int]]:
    read_stats = '''stat -c '%Y %s' "$@" && printf '\\000' && printf '%s\\000' "$@"'''
    command = f"find -H {shlex.quote(folder)} -type f -exec sh -c {shlex.quote(read_stats)} sh {{}} +"
    output = run_discovery("adb", "-s", serial, "shell", "-T", command, timeout=60, preserve_paths=True)
    records = output.split("\0")
    if records.pop():
        raise ValueError("ADB zwróciło niepełne dane o plikach.")

    files = []
    remaining = iter(records)
    for batch in remaining:
        try:
            if not batch:
                raise ValueError
            # Każda partia zawiera wiersze z atrybutami, a po nich ścieżki w tej samej kolejności.
            for metadata in batch.splitlines():
                mtime, size = map(int, metadata.split())
                path = next(remaining)
                if not path or size < 0:
                    raise ValueError
                files.append((path, mtime, size))
        except (ValueError, StopIteration) as error:
            raise ValueError("ADB zwróciło nieprawidłowe dane o plikach.") from error
    return files


@contextmanager
def open_android_file(serial: str, path: str) -> Iterator[BinaryIO]:
    command = ["adb", "-s", serial, "shell", "-T", f"exec cat {shlex.quote(path)}"]
    with TemporaryFile() as errors, subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors
    ) as process:
        assert process.stdout is not None
        try:
            yield process.stdout
        except BaseException:
            process.kill()
            raise

        if process.wait():
            errors.seek(0)
            message = errors.read().decode(errors="replace").strip()
            raise OSError(message or "ADB nie ukończyło odczytu pliku.")
