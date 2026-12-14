import shlex

from .commands import run_discovery
from .model import Device

# Funkcja zwracająca listę podłączonych telefonów Android jako obiekty Device
def list_phones() -> list[Device]:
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
