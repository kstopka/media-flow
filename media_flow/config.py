import json
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from .devices.model import Device

# Funkcja odczytująca konfigurację z pliku JSON i zwracająca ją jako słownik
def read_config(path: Path) -> dict:
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        config = {}
    if not isinstance(config, dict):
        raise ValueError("Konfiguracja musi być obiektem JSON.")
    return config

# Funkcja zapisująca konfigurację do pliku JSON w sposób atomowy
def write_config(path: Path, config: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    file = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary_path = Path(file.name)
    try:
        with file:
            json.dump(config, file, ensure_ascii=False, indent=2)
            file.write("\n")
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)

# Funkcja zwracająca listę zapisanych urządzeń z konfiguracji
def config_devices(config: dict) -> list[dict]:
    devices = config.get("devices", [])
    if not isinstance(devices, list) or not all(isinstance(item, dict) for item in devices):
        raise ValueError("Pole devices musi być listą obiektów.")
    return devices


# Funkcja zapisująca informacje o urządzeniu w konfiguracji
def save_device(
    path: Path, device: Device, name: str, role: str, date_value: date | None,
    source_folder: str | None = None, ignored_extensions: set[str] | None = None,
) -> None:
    if role == "source" and not source_folder:
        raise ValueError("Wybierz katalog źródłowy.")
    config = read_config(path)
    devices = config_devices(config)
    entry = next((item for item in devices if item.get("id") == device.id), None)
    if entry is None:
        entry = {}
        devices.append(entry)
    entry.update({
        "id": device.id,
        "name": name.strip() or device.name,
        "orginalName": device.name,
        "date": date_value.isoformat() if role == "source" and date_value else None,
        "type": role,
    })
    if role == "source":
        entry["sourceDirectory"] = source_folder
        entry["ignoredExtensions"] = sorted(ignored_extensions or ())
    else:
        entry.pop("sourceDirectory", None)
        entry.pop("ignoredExtensions", None)
    config["devices"] = devices
    write_config(path, config)

# Funkcja usuwająca urządzenie z konfiguracji na podstawie jego identyfikatora
def remove_device(path: Path, identifier: str) -> None:
    config = read_config(path)
    devices = config_devices(config)
    remaining = [item for item in devices if item.get("id") != identifier]
    if len(remaining) != len(devices):
        config["devices"] = remaining
        write_config(path, config)
