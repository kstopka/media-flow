from datetime import datetime
from pathlib import Path
from uuid import uuid4

from ..config import config_devices, config_flows, read_config, remove_import_flow, save_import_flow
from ..devices.disks import device_mounts
from ..devices.extensions import source_extensions
from ..import_flow import ImportFlow
from . import Gio, GLib, Gtk
from .background import load_in_background
from .device_list import list_sections
from .folder_picker import choose_android_folder, choose_local_folder
from .import_device_picker import build_import_device_picker


def build_import_view(window: Gtk.Window, path: Path) -> Gtk.Stack:
    view = Gtk.Stack()
    overview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    add = Gtk.Button(label="Dodaj", halign=Gtk.Align.START, margin_top=16, margin_start=16)
    overview.append(add)
    overview.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL, margin_top=12))
    flows_view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    overview.append(flows_view)
    view.add_named(overview, "overview")

    form = Gtk.Box(
        orientation=Gtk.Orientation.VERTICAL,
        spacing=10,
        margin_top=16,
        margin_start=16,
        margin_end=16,
    )
    name = Gtk.Entry()
    label = Gtk.Label(label="Nazwa (wymagana)", xalign=0, mnemonic_widget=name)
    form.append(label)
    form.append(name)
    form.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    form.append(Gtk.Label(label="Źródło danych (wymagane)", xalign=0))
    source_picker, load_sources = build_import_device_picker(
        "Zmień źródło", "Brak zapisanych źródeł danych.", lambda identifier: select_source(identifier)
    )
    form.append(source_picker)
    folder_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    folder_fields.append(Gtk.Label(label="Katalog źródłowy (wymagany)", xalign=0))
    folder_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
    folder_fields.append(folder_label)
    choose_folder = Gtk.Button(label="Wybierz katalog", halign=Gtk.Align.START)
    folder_fields.append(choose_folder)
    extension_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    extension_fields.append(Gtk.Label(label="Rozszerzenia plików do importu", xalign=0))
    extension_status = Gtk.Label(xalign=0, wrap=True)
    extension_fields.append(extension_status)
    extension_choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    extension_fields.append(extension_choices)
    folder_fields.append(extension_fields)
    date_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    use_start_date = Gtk.CheckButton(label="Ustaw datę początkową (opcjonalnie)")
    date_fields.append(use_start_date)
    date_picker = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    calendar = Gtk.Calendar(halign=Gtk.Align.START)
    date_picker.append(calendar)
    time_fields = Gtk.Box(spacing=8)
    hours = Gtk.SpinButton.new_with_range(0, 23, 1)
    minutes = Gtk.SpinButton.new_with_range(0, 59, 1)
    seconds = Gtk.SpinButton.new_with_range(0, 59, 1)
    for caption, field in (("Godzina", hours), ("Minuta", minutes), ("Sekunda", seconds)):
        field.set_numeric(True)
        time_fields.append(Gtk.Label(label=caption, mnemonic_widget=field))
        time_fields.append(field)
    date_picker.append(time_fields)
    date_fields.append(date_picker)
    folder_fields.append(date_fields)
    form.append(folder_fields)

    destination_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, visible=False)
    destination_fields.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    destination_fields.append(Gtk.Label(label="Dysk archiwalny (wymagany)", xalign=0))
    destination_picker, load_destinations = build_import_device_picker(
        "Zmień dysk", "Brak zapisanych dysków archiwalnych.", lambda identifier: select_destination(identifier)
    )
    destination_fields.append(destination_picker)
    destination_folder_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    destination_folder_fields.append(Gtk.Label(label="Katalog docelowy (wymagany)", xalign=0))
    destination_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
    destination_folder_fields.append(destination_label)
    choose_destination = Gtk.Button(label="Wybierz katalog docelowy", halign=Gtk.Align.START)
    destination_folder_fields.append(choose_destination)
    destination_fields.append(destination_folder_fields)
    form.append(destination_fields)

    error_label = Gtk.Label(xalign=0, wrap=True, visible=False)
    error_label.add_css_class("error")
    form.append(error_label)

    buttons = Gtk.Box(spacing=8)
    cancel = Gtk.Button(label="Anuluj")
    save = Gtk.Button(label="Zapisz", sensitive=False)
    save.add_css_class("suggested-action")
    buttons.append(cancel)
    buttons.append(save)
    form.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    form.append(buttons)
    form_view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    form_view.set_child(form)
    view.add_named(form_view, "form")

    source_device_id = ""
    source_directory = ""
    destination_device_id = ""
    destination_directory = ""
    editing_id = None
    ignored_extensions: set[str] = set()
    scan_id = 0

    def update_save() -> None:
        save.set_sensitive(bool(
            name.get_text().strip() and source_device_id and source_directory
            and destination_device_id and destination_directory
        ))

    def toggle_extension(check: Gtk.CheckButton, extension: str) -> None:
        if check.get_active():
            ignored_extensions.discard(extension)
        else:
            ignored_extensions.add(extension)

    def set_source_directory(directory: str, saved_exclusions: tuple[str, ...] = ()) -> None:
        nonlocal source_directory, scan_id
        if directory != source_directory:
            ignored_extensions.clear()
        ignored_extensions.update(saved_exclusions)
        source_directory = directory
        folder_label.set_text(directory or "Nie wybrano katalogu.")
        update_save()
        scan_id += 1
        current_scan = scan_id
        extension_fields.set_visible(bool(directory))
        date_fields.set_visible(bool(directory))
        destination_fields.set_visible(bool(directory))
        child = extension_choices.get_first_child()
        while child is not None:
            extension_choices.remove(child)
            child = extension_choices.get_first_child()
        if not directory:
            return

        extension_status.set_text("Wyszukiwanie rozszerzeń…")
        identifier = source_device_id

        def display_extensions(extensions: list[str], error: str) -> None:
            if current_scan != scan_id:
                return
            available = sorted(ignored_extensions.union(extensions))
            if error:
                extension_status.set_text(f"Nie udało się odczytać rozszerzeń.\n{error}")
            elif not available:
                extension_status.set_text("Brak plików z rozszerzeniami.")
            else:
                extension_status.set_text("Odznacz rozszerzenia, które chcesz pominąć.")
            for extension in available:
                check = Gtk.CheckButton(label=f".{extension}", active=extension not in ignored_extensions)
                check.connect("toggled", toggle_extension, extension)
                extension_choices.append(check)

        load_in_background(lambda: source_extensions(identifier, directory), display_extensions)

    def select_source(identifier: str) -> None:
        nonlocal source_device_id
        source_device_id = identifier
        folder_fields.set_visible(bool(identifier))
        set_source_directory("")

    def set_destination_directory(directory: str) -> None:
        nonlocal destination_directory
        destination_directory = directory
        destination_label.set_text(directory or "Nie wybrano katalogu.")
        update_save()

    def select_destination(identifier: str) -> None:
        nonlocal destination_device_id
        destination_device_id = identifier
        destination_folder_fields.set_visible(bool(identifier))
        set_destination_directory("")

    def show_error(message: str) -> None:
        error_label.set_text(message)
        error_label.set_visible(True)

    def pick_folder(button: Gtk.Button, *, destination: bool = False) -> None:
        error_label.set_visible(False)
        if destination:
            identifier, directory = destination_device_id, destination_directory
            accept, title = set_destination_directory, "Wybierz katalog docelowy"
        else:
            identifier, directory = source_device_id, source_directory
            accept, title = set_source_directory, "Wybierz katalog źródłowy"

        if not destination and identifier.startswith("adb:"):
            choose_android_folder(
                window, identifier.removeprefix("adb:"), directory, accept
            )
            return

        def open_picker(mounts: list[str], error: str) -> None:
            button.set_sensitive(True)
            selected = destination_device_id if destination else source_device_id
            if not form.get_mapped() or selected != identifier:
                return
            if error:
                show_error(error)
                return
            choose_local_folder(window, mounts, directory, accept, show_error, title=title)

        button.set_sensitive(False)
        load_in_background(lambda: device_mounts(identifier), open_picker)

    def confirm_removal(identifier: str, name: str) -> None:
        dialog = Gtk.AlertDialog(message=f"Usunąć flow „{name}” z konfiguracji?")
        dialog.set_buttons(["Anuluj", "Usuń"])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)

        def finish_removal(dialog: Gtk.AlertDialog, result: Gio.AsyncResult) -> None:
            try:
                choice = dialog.choose_finish(result)
            except GLib.Error:
                return
            if choice != 1:
                return
            try:
                remove_import_flow(path, identifier)
            except (OSError, ValueError) as error:
                Gtk.AlertDialog(message="Nie udało się usunąć flow", detail=str(error)).show(window)
                return
            refresh_flows()

        dialog.choose(window, None, finish_removal)

    def refresh_flows() -> None:
        sections = list_sections(flows_view)
        try:
            flows = config_flows(read_config(path))
        except (OSError, ValueError) as error:
            sections.append(Gtk.Label(label=f"Nie udało się odczytać flow.\n{error}", xalign=0, wrap=True))
            return
        if not flows:
            sections.append(Gtk.Label(label="Brak zapisanych flow.", xalign=0))
            return

        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.add_css_class("boxed-list")
        for flow in flows:
            identifier = flow.get("id")
            name = flow["name"]
            row = Gtk.Box(
                spacing=12,
                margin_top=10, margin_bottom=10, margin_start=12, margin_end=12,
            )
            row.append(Gtk.Label(label=name, xalign=0, wrap=True, hexpand=True))
            edit = Gtk.Button(label="Edytuj", valign=Gtk.Align.CENTER)
            remove = Gtk.Button(label="Usuń", valign=Gtk.Align.CENTER)
            if isinstance(identifier, str) and identifier:
                edit.connect("clicked", lambda button, flow=flow: show_form(flow))
                remove.connect(
                    "clicked", lambda button, identifier=identifier, name=name: confirm_removal(identifier, name)
                )
            else:
                edit.set_sensitive(False)
                remove.set_sensitive(False)
            row.append(edit)
            row.append(remove)
            rows.append(Gtk.ListBoxRow(child=row, activatable=False))
        sections.append(rows)

    def show_form(existing: dict | None = None) -> None:
        nonlocal editing_id
        editing_id = existing["id"] if existing is not None else None
        name.set_text(existing["name"] if existing is not None else "")
        error_label.set_visible(False)
        use_start_date.set_active(False)
        calendar.select_day(GLib.DateTime.new_now_local())
        for field in (hours, minutes, seconds):
            field.set_value(0)
        try:
            devices = config_devices(read_config(path))
        except (OSError, ValueError) as error:
            devices = []
            show_error(f"Nie udało się odczytać urządzeń.\n{error}")
        sources = [device for device in devices if device.get("type") == "source"]
        load_sources(sources, existing.get("sourceDeviceId", "") if existing else "")
        load_destinations([
            device for device in devices
            if device.get("type") == "archive" and device["id"].startswith("disk:")
        ], existing.get("destinationDeviceId", "") if existing else "")
        if existing is not None:
            if source_device_id:
                saved_exclusions = tuple(existing.get("ignoredExtensions") or ())
                set_source_directory(existing.get("sourceDirectory") or "", saved_exclusions)
            if destination_device_id:
                set_destination_directory(existing.get("destinationDirectory") or "")
            if existing.get("startDate"):
                try:
                    start = datetime.fromisoformat(existing["startDate"])
                except (TypeError, ValueError):
                    show_error("Nie udało się odczytać zapisanej daty początkowej.")
                else:
                    calendar.select_day(GLib.DateTime.new_local(start.year, start.month, start.day, 12, 0, 0))
                    hours.set_value(start.hour)
                    minutes.set_value(start.minute)
                    seconds.set_value(start.second)
                    use_start_date.set_active(True)
        view.set_visible_child_name("form")
        name.grab_focus()

    def save_flow(button: Gtk.Button) -> None:
        start_date = None
        if use_start_date.get_active():
            day = calendar.get_date()
            for field in (hours, minutes, seconds):
                field.update()
            start_date = datetime(
                day.get_year(), day.get_month(), day.get_day_of_month(),
                hours.get_value_as_int(), minutes.get_value_as_int(), seconds.get_value_as_int(),
            )
        flow = ImportFlow(
            id=editing_id if editing_id is not None else str(uuid4()), name=name.get_text(),
            source_device_id=source_device_id, source_directory=source_directory,
            destination_device_id=destination_device_id, destination_directory=destination_directory,
            ignored_extensions=tuple(ignored_extensions),
            start_date=start_date,
        )
        try:
            save_import_flow(path, flow, editing=editing_id is not None)
        except (OSError, ValueError) as error:
            show_error(f"Nie udało się zapisać flow.\n{error}")
            return
        refresh_flows()
        view.set_visible_child_name("overview")

    add.connect("clicked", lambda button: show_form())
    name.connect("changed", lambda entry: update_save())
    choose_folder.connect("clicked", pick_folder)
    choose_destination.connect("clicked", lambda button: pick_folder(button, destination=True))
    use_start_date.connect("toggled", lambda button: date_picker.set_visible(button.get_active()))
    cancel.connect("clicked", lambda button: view.set_visible_child_name("overview"))
    save.connect("clicked", save_flow)
    refresh_flows()
    return view
