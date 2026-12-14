import subprocess
from collections.abc import Callable
from pathlib import Path

from ..config import config_devices, read_config
from ..devices.adb import list_phones
from ..devices.disks import list_disks
from ..devices.model import Device
from . import Gtk
from .background import load_in_background
from .device_list import append_device_section, device_sections

# Funkcje pomocnicze dla strony inicjalizacji urządzeń
def build_devices_page(
    path: Path, on_select: Callable[[Device], None]
) -> tuple[Gtk.ScrolledWindow, Callable[[], None]]:
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scanning = False
    # Funkcja wyświetlająca wyniki skanowania urządzeń w widoku
    def show_results(sections: list[tuple[str, list[Device], str]], scan_error: str) -> None:
        nonlocal scanning
        scanning = False
        results = device_sections(scroll)
        if scan_error:
            results.append(Gtk.Label(label=f"Nie udało się odczytać listy. {scan_error}", xalign=0, wrap=True))
            return
        try:
            saved_ids = {
                item["id"] for item in config_devices(read_config(path)) if isinstance(item.get("id"), str)
            }
        except (OSError, ValueError) as error:
            results.append(Gtk.Label(label=f"Nie udało się odczytać konfiguracji.\n{error}", xalign=0, wrap=True))
            return
        for heading, devices, message in sections:
            available = [device for device in devices if device.id not in saved_ids]
            if devices and not available:
                message = "Wszystkie wykryte urządzenia z tej grupy są już zapisane."
            append_device_section(results, heading, available, message, on_select=on_select)
    # Funkcja odkrywająca dostępne urządzenia i zwracająca sekcje z wynikami
    def discover() -> list[tuple[str, list[Device], str]]:
        sections = []
        for heading, scan, empty in (
            ("Dyski i karty SD", list_disks, "Nie wykryto dysków ani kart SD."),
            ("Telefony przez ADB", list_phones, "Nie wykryto telefonów przez ADB."),
        ):
            try:
                sections.append((heading, scan(), empty))
            except FileNotFoundError as error:
                sections.append((heading, [], f"Brakuje programu {error.filename}."))
            except subprocess.CalledProcessError as error:
                details = (error.stderr or "").strip() or str(error)
                sections.append((heading, [], f"Nie udało się odczytać listy. {details}"))
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                sections.append((heading, [], f"Nie udało się odczytać listy. {error}"))
        return sections
    # Funkcja inicjująca skanowanie urządzeń i aktualizująca widok wyników
    def scan_devices() -> None:
        nonlocal scanning
        if scanning:
            return
        scanning = True
        results = device_sections(scroll)
        results.append(Gtk.Label(label="Wykrywanie urządzeń…", xalign=0))
        load_in_background(discover, show_results)

    return scroll, scan_devices
