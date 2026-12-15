import json
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from .devices.model import Device
from .import_flow import ImportFlow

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

def config_flows(config: dict) -> list[dict]:
    flows = config.get("flows", [])
    if not isinstance(flows, list) or not all(isinstance(item, dict) for item in flows):
        raise ValueError("Pole flows musi być listą obiektów.")
    return flows


# Funkcja dodająca lub aktualizująca import flow w konfiguracji
def save_import_flow(path: Path, flow: ImportFlow, *, editing: bool = False) -> None:
    name = flow.name.strip()
    if not name:
        raise ValueError("Nazwa flow jest wymagana.")
    if not flow.source_directory:
        raise ValueError("Wybierz katalog źródłowy.")
    if not flow.destination_directory:
        raise ValueError("Wybierz katalog docelowy.")
    config = read_config(path)
    devices = config_devices(config)
    if not any(
        device.get("id") == flow.source_device_id and device.get("type") == "source"
        for device in devices
    ):
        raise ValueError("Wybierz zapisane źródło danych.")
    if not flow.destination_device_id.startswith("disk:") or not any(
        device.get("id") == flow.destination_device_id and device.get("type") == "archive"
        for device in devices
    ):
        raise ValueError("Wybierz zapisany dysk archiwalny.")
    flows = config_flows(config)
    if editing:
        entry = next((item for item in flows if item.get("id") == flow.id), None)
        if entry is None:
            raise ValueError("Tego flow nie ma już w konfiguracji.")
    else:
        entry = {}
        flows.append(entry)
    entry.update({
        "id": flow.id,
        "name": name,
        "sourceDeviceId": flow.source_device_id,
        "sourceDirectory": flow.source_directory,
        "destinationDeviceId": flow.destination_device_id,
        "destinationDirectory": flow.destination_directory,
        "ignoredExtensions": sorted(flow.ignored_extensions),
        "startDate": flow.start_date.isoformat(timespec="seconds") if flow.start_date is not None else None,
    })
    config["flows"] = flows
    write_config(path, config)


def remove_import_flow(path: Path, identifier: str) -> None:
    config = read_config(path)
    flows = config_flows(config)
    remaining = [flow for flow in flows if flow.get("id") != identifier]
    if len(remaining) != len(flows):
        config["flows"] = remaining
        write_config(path, config)
