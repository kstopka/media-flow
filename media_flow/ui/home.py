from collections.abc import Callable
from pathlib import Path

from ..config import config_devices, read_config, remove_device
from ..devices.model import Device
from . import Gio, GLib, Gtk
from .device_list import append_device_section, list_sections

# Funkcje pomocnicze dla strony głównej aplikacji, wyświetlającej zapisane urządzenia i umożliwiającej ich edycję lub usunięcie
def refresh_home(
    scroll: Gtk.ScrolledWindow, path: Path, on_edit: Callable[[Device], None], on_remove: Callable[[Device], None],
    available_ids: set[str],
) -> None:
    sections = list_sections(scroll)
    try:
        devices = config_devices(read_config(path))
    except (OSError, ValueError) as error:
        sections.append(Gtk.Label(label=f"Nie udało się odczytać urządzeń.\n{error}", xalign=0, wrap=True))
        return

    actions = (("Edytuj", on_edit), ("Usuń", on_remove))
    for role, heading, empty in (
        ("source", "Źródła danych", "Brak zainicjowanych źródeł danych."),
        ("staging", "Dyski lokalne", "Brak zainicjalizowanych dysków lokalnych."),
        ("archive", "Dyski archiwalne", "Brak zainicjowanych dysków archiwalnych."),
    ):
        entries = []
        for item in devices:
            if item.get("type") == role:
                identifier = str(item.get("id") or "")
                name = str(item.get("orginalName") or item.get("name") or identifier)
                display_name = str(item.get("name") or name)
                entries.append(Device(identifier, name, identifier, display_name))
        append_device_section(sections, heading, entries, empty, actions=actions, available_ids=available_ids)

# Funkcja wyświetlająca okno dialogowe potwierdzenia usunięcia urządzenia z konfiguracji
def confirm_removal(window: Gtk.Window, path: Path, device: Device, on_removed: Callable[[], None]) -> None:
    dialog = Gtk.AlertDialog(message=f"Usunąć urządzenie „{device.label}” z konfiguracji?")
    dialog.set_buttons(["Anuluj", "Usuń"])
    dialog.set_cancel_button(0)
    dialog.set_default_button(0)
    # Funkcja obsługująca zakończenie wyboru opcji w oknie dialogowym usunięcia urządzenia
    def finish_removal(dialog: Gtk.AlertDialog, result: Gio.AsyncResult) -> None:
        try:
            response = dialog.choose_finish(result)
        except GLib.Error:
            return
        if response != 1:
            return
        try:
            remove_device(path, device.id)
        except (OSError, ValueError) as error:
            Gtk.AlertDialog(message="Nie udało się usunąć urządzenia", detail=str(error)).show(window)
            return
        on_removed()

    dialog.choose(window, None, finish_removal)
