import json
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .archive_flow import ArchiveFlow
from .devices.model import Device
from .import_flow import ImportFlow
from .sort_flow import SortFlow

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
def save_device(path: Path, device: Device, name: str, role: str) -> None:
    if role == "staging" and not device.id.startswith("disk:"):
        raise ValueError("Wybierz lokalny dysk.")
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
        "type": role,
    })
    for field in ("date", "sourceDirectory", "ignoredExtensions"):
        entry.pop(field, None)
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
    if not flow.staging_directory:
        raise ValueError("Wybierz katalog importu.")
    config = read_config(path)
    devices = config_devices(config)
    if not any(
        device.get("id") == flow.source_device_id and device.get("type") == "source"
        for device in devices
    ):
        raise ValueError("Wybierz zapisane źródło danych.")
    if not flow.staging_device_id.startswith("disk:") or not any(
        device.get("id") == flow.staging_device_id and device.get("type") == "staging"
        for device in devices
    ):
        raise ValueError("Wybierz zapisany dysk lokalny.")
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
        "stagingDeviceId": flow.staging_device_id,
        "stagingDirectory": flow.staging_directory,
        "ignoredExtensions": sorted(flow.ignored_extensions),
        "startDate": flow.start_date.isoformat(timespec="seconds") if flow.start_date is not None else None,
    })
    config["flows"] = flows
    write_config(path, config)


def update_import_cutoff(path: Path, identifier: str, cutoff: datetime) -> None:
    config = read_config(path)
    flow = next((item for item in config_flows(config) if item.get("id") == identifier), None)
    if flow is None:
        raise ValueError("Tego flow nie ma już w konfiguracji.")
    flow["startDate"] = cutoff.isoformat(timespec="seconds")
    write_config(path, config)


def remove_import_flow(path: Path, identifier: str) -> None:
    config = read_config(path)
    flows = config_flows(config)
    remaining = [flow for flow in flows if flow.get("id") != identifier]
    if len(remaining) != len(flows):
        config["flows"] = remaining
        write_config(path, config)


def config_sort_flows(config: dict) -> list[dict]:
    flows = config.get("sortFlows", [])
    if not isinstance(flows, list) or not all(isinstance(item, dict) for item in flows):
        raise ValueError("Pole sortFlows musi być listą obiektów.")
    return flows


def save_sort_flow(path: Path, flow: SortFlow, *, editing: bool = False) -> None:
    name = flow.name.strip()
    if not name or not flow.staging_directory or not flow.destination_directory:
        raise ValueError("Podaj nazwę oraz wybierz katalog staging i katalog docelowy.")
    config = read_config(path)
    if not flow.staging_device_id.startswith("disk:") or not any(
        device.get("id") == flow.staging_device_id and device.get("type") == "staging"
        for device in config_devices(config)
    ):
        raise ValueError("Wybierz zapisany dysk lokalny.")

    flows = config_sort_flows(config)
    if editing:
        entry = next((item for item in flows if item.get("id") == flow.id), None)
        if entry is None:
            raise ValueError("Tego sortowania nie ma już w konfiguracji.")
    else:
        entry = {}
        flows.append(entry)
    entry.update({
        "id": flow.id,
        "name": name,
        "stagingDeviceId": flow.staging_device_id,
        "stagingDirectory": flow.staging_directory,
        "destinationDirectory": flow.destination_directory,
        "method": flow.method.value,
    })
    config["sortFlows"] = flows
    write_config(path, config)


def remove_sort_flow(path: Path, identifier: str) -> None:
    config = read_config(path)
    flows = config_sort_flows(config)
    remaining = [item for item in flows if item.get("id") != identifier]
    if len(remaining) != len(flows):
        config["sortFlows"] = remaining
        write_config(path, config)


def config_archive_flows(config: dict) -> list[dict]:
    flows = config.get("archiveFlows", [])
    if not isinstance(flows, list) or not all(isinstance(item, dict) for item in flows):
        raise ValueError("Pole archiveFlows musi być listą obiektów.")
    return flows


def save_archive_flow(path: Path, flow: ArchiveFlow, *, editing: bool = False) -> None:
    name = flow.name.strip()
    if not name or not flow.source.directory:
        raise ValueError("Podaj nazwę i wybierz katalog na dysku lokalnym.")
    if not 1 <= len(flow.destinations) <= 2 or any(not item.directory for item in flow.destinations):
        raise ValueError("Wybierz katalog dla każdego z jednego lub dwóch dysków archiwalnych.")
    archive_ids = {item.device_id for item in flow.destinations}
    if len(archive_ids) != len(flow.destinations):
        raise ValueError("Wybierz dwa różne dyski archiwalne.")

    config = read_config(path)
    disk_types = {
        item["id"]: item.get("type") for item in config_devices(config)
        if isinstance(item.get("id"), str) and item["id"].startswith("disk:")
    }
    if disk_types.get(flow.source.device_id) != "staging":
        raise ValueError("Wybierz zapisany dysk lokalny.")
    if any(disk_types.get(identifier) != "archive" for identifier in archive_ids):
        raise ValueError("Wybierz zapisane dyski archiwalne.")

    flows = config_archive_flows(config)
    if editing:
        entry = next((item for item in flows if item.get("id") == flow.id), None)
        if entry is None:
            raise ValueError("Tego archiwum nie ma już w konfiguracji.")
    else:
        entry = {}
        flows.append(entry)
    entry.update({
        "id": flow.id,
        "name": name,
        "sourceDeviceId": flow.source.device_id,
        "sourceDirectory": flow.source.directory,
        "destinations": [{"deviceId": item.device_id, "directory": item.directory} for item in flow.destinations],
    })
    config["archiveFlows"] = flows
    write_config(path, config)


def remove_archive_flow(path: Path, identifier: str) -> None:
    config = read_config(path)
    flows = config_archive_flows(config)
    remaining = [item for item in flows if item.get("id") != identifier]
    if len(remaining) != len(flows):
        config["archiveFlows"] = remaining
        write_config(path, config)
