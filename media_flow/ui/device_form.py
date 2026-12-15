from collections.abc import Callable
from datetime import date
from pathlib import Path

from ..config import config_devices, read_config, save_device
from ..devices.disks import device_mounts
from ..devices.extensions import source_extensions
from ..devices.model import Device
from . import GLib, Gtk
from .background import load_in_background
from .folder_picker import choose_android_folder, choose_local_folder

# Funkcje pomocnicze dla formularza konfiguracji urządzenia
def calendar_date(calendar: Gtk.Calendar) -> date:
    selected = calendar.get_date()
    return date(selected.get_year(), selected.get_month(), selected.get_day_of_month())

# Funkcja budująca formularz konfiguracji urządzenia i zwracająca przewijalne okno z formularzem
def build_device_form(
    window: Gtk.Window, device: Device, path: Path,
    on_saved: Callable[[], None], on_cancel: Callable[[], None],
) -> Gtk.ScrolledWindow:
    form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    form.set_margin_top(16)
    form.set_margin_bottom(16)
    form.set_margin_start(16)
    form.set_margin_end(16)
    title = Gtk.Label(label=device.label, xalign=0, wrap=True)
    title.add_css_class("title-3")
    form.append(title)

    name = Gtk.Entry(placeholder_text=device.name)
    form.append(Gtk.Label(label="Nazwa własna (opcjonalna)", xalign=0))
    form.append(name)

    roles = ("", "source", "archive")
    role = Gtk.DropDown.new_from_strings(["Wybierz rodzaj urządzenia", "Źródło danych", "Dysk archiwalny"])
    role.set_halign(Gtk.Align.START)
    form.append(Gtk.Label(label="Rodzaj urządzenia (wymagany)", xalign=0))
    form.append(role)

    folder_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    folder_fields.append(Gtk.Label(label="Katalog źródłowy (wymagany)", xalign=0))
    folder_value = Gtk.Label(xalign=0, wrap=True, selectable=True)
    folder_fields.append(folder_value)
    folder_buttons = Gtk.Box(spacing=8)
    choose_folder = Gtk.Button(label="Wybierz katalog")
    clear_folder = Gtk.Button(label="Wyczyść")
    folder_buttons.append(choose_folder)
    folder_buttons.append(clear_folder)
    folder_fields.append(folder_buttons)
    extension_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    extension_fields.append(Gtk.Label(label="Rozszerzenia plików do importu", xalign=0))
    extension_status = Gtk.Label(xalign=0, wrap=True)
    extension_fields.append(extension_status)
    extension_choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    extension_fields.append(extension_choices)
    folder_fields.append(extension_fields)
    form.append(folder_fields)

    use_date = Gtk.CheckButton(label="Ustaw datę początkową", visible=False)
    calendar = Gtk.Calendar(visible=False, halign=Gtk.Align.START)
    form.append(use_date)
    form.append(calendar)

    error_label = Gtk.Label(wrap=True, xalign=0, visible=False)
    error_label.add_css_class("error")
    form.append(error_label)
    buttons = Gtk.Box(spacing=8)
    cancel = Gtk.Button(label="Anuluj")
    save = Gtk.Button(label="Zapisz urządzenie", sensitive=False)
    save.add_css_class("suggested-action")
    buttons.append(cancel)
    buttons.append(save)
    form.append(buttons)

    source_folder = None
    ignored_extensions: set[str] = set()
    extension_scan = 0
    # Funkcja ustawiająca katalog źródłowy i inicjalizująca skanowanie rozszerzeń plików
    def set_source_folder(folder: str | None, saved_exclusions: set[str] | None = None) -> None:
        nonlocal source_folder, extension_scan
        if folder != source_folder:
            ignored_extensions.clear()
        if saved_exclusions is not None:
            ignored_extensions.update(saved_exclusions)
        source_folder = folder
        folder_value.set_text(folder or "Nie wybrano katalogu.")
        clear_folder.set_sensitive(bool(folder))
        update_fields()

        extension_scan += 1
        current_scan = extension_scan
        extension_fields.set_visible(bool(folder))
        child = extension_choices.get_first_child()
        while child is not None:
            extension_choices.remove(child)
            child = extension_choices.get_first_child()
        if not folder:
            return
        extension_status.set_text("Wyszukiwanie rozszerzeń…")
        # Funkcja wywoływana w tle w celu pobrania rozszerzeń plików z katalogu źródłowego
        def display_extensions(extensions: list[str], error: str) -> None:
            if current_scan != extension_scan:
                return
            available = sorted(ignored_extensions.union(extensions))
            if error:
                extension_status.set_text(f"Nie udało się odczytać rozszerzeń.\n{error}")
            elif available:
                extension_status.set_text("Odznacz rozszerzenia, które chcesz pominąć.")
            else:
                extension_status.set_text("Brak plików z rozszerzeniami.")
            for extension in available:
                check = Gtk.CheckButton(label=f".{extension}", active=extension not in ignored_extensions)
                check.connect("toggled", toggle_extension, extension)
                extension_choices.append(check)

        load_in_background(lambda: source_extensions(device.id, folder), display_extensions)
    # Funkcja obsługująca zmianę stanu przycisku wyboru rozszerzenia
    def toggle_extension(check: Gtk.CheckButton, extension: str) -> None:
        if check.get_active():
            ignored_extensions.discard(extension)
        else:
            ignored_extensions.add(extension)
    # Funkcja wyświetlająca komunikat o błędzie
    def show_error(error: str) -> None:
        error_label.set_text(error)
        error_label.set_visible(True)
    # Funkcja obsługująca kliknięcie przycisku wyboru katalogu
    def pick_folder(button: Gtk.Button) -> None:
        error_label.set_visible(False)
        if device.id.startswith("adb:"):
            choose_android_folder(window, device.id.removeprefix("adb:"), source_folder, set_source_folder)
            return
        # Funkcja otwierająca okno dialogowe wyboru lokalnego katalogu
        def open_picker(mounts: list[str], error: str) -> None:
            button.set_sensitive(True)
            if not form.get_mapped() or roles[role.get_selected()] != "source":
                return
            if error:
                show_error(error)
                return
            choose_local_folder(window, mounts, source_folder, set_source_folder, show_error)

        button.set_sensitive(False)
        load_in_background(lambda: device_mounts(device.id), open_picker)
    # Funkcja aktualizująca widoczność pól formularza w zależności od wybranej roli i ustawień
    def update_fields() -> None:
        selected_role = roles[role.get_selected()]
        is_source = selected_role == "source"
        folder_fields.set_visible(is_source)
        use_date.set_visible(is_source)
        calendar.set_visible(is_source and use_date.get_active())
        save.set_sensitive(bool(selected_role) and (not is_source or bool(source_folder)))
    # Funkcja obsługująca wysłanie formularza i zapis konfiguracji urządzenia
    def submit(button: Gtk.Button) -> None:
        role_value = roles[role.get_selected()]
        if not role_value:
            return
        date_value = calendar_date(calendar) if role_value == "source" and use_date.get_active() else None
        try:
            save_device(path, device, name.get_text(), role_value, date_value, source_folder, ignored_extensions)
        except (OSError, ValueError) as error:
            show_error(str(error))
            return
        on_saved()

    role.connect("notify::selected", lambda dropdown, prop: update_fields())
    use_date.connect("toggled", lambda button: update_fields())
    choose_folder.connect("clicked", pick_folder)
    clear_folder.connect("clicked", lambda button: set_source_folder(None))
    cancel.connect("clicked", lambda button: on_cancel())
    save.connect("clicked", submit)
    set_source_folder(None)
    try:
        devices = config_devices(read_config(path))
        existing = next((item for item in devices if item.get("id") == device.id), None)
        if existing:
            if isinstance(existing.get("name"), str):
                name.set_text(existing["name"])
            if existing.get("type") in roles:
                role.set_selected(roles.index(existing["type"]))
            if existing.get("type") == "source" and isinstance(existing.get("sourceDirectory"), str):
                saved_extensions = existing.get("ignoredExtensions", [])
                saved_exclusions = {
                    item for item in saved_extensions if isinstance(item, str) and item
                } if isinstance(saved_extensions, list) else set()
                set_source_folder(existing["sourceDirectory"], saved_exclusions)
            if existing.get("type") == "source" and isinstance(existing.get("date"), str) and existing["date"]:
                selected = date.fromisoformat(existing["date"])
                calendar.select_day(GLib.DateTime.new_local(selected.year, selected.month, selected.day, 12, 0, 0))
                use_date.set_active(True)
    except (OSError, ValueError) as error:
        show_error(str(error))

    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_child(form)
    return scroll
