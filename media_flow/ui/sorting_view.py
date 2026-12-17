from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from ..config import config_devices, config_sort_flows, read_config, remove_sort_flow, save_sort_flow
from ..devices.disks import device_mounts
from ..sort_flow import SortFlow, SortMethod
from ..sorting import SortResult, sort_files
from . import Gio, GLib, Gtk
from .background import load_in_background
from .device_list import list_sections
from .folder_picker import choose_local_folder
from .import_device_picker import build_import_device_picker


SORT_METHODS = {
    SortMethod.MEDIA_BY_MONTH: "Zdjęcia i filmy według daty wykonania",
    SortMethod.GOPRO_BY_DAY: "GoPro według dnia",
}


def build_sorting_view(window: Gtk.Window, path: Path) -> Gtk.Stack:
    view = Gtk.Stack()
    overview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    add = Gtk.Button(label="Dodaj", halign=Gtk.Align.START, margin_top=16, margin_start=16)
    overview.append(add)
    overview.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL, margin_top=12))
    flows_view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    overview.append(flows_view)
    view.add_named(overview, "overview")

    def show_overview() -> None:
        view.set_visible_child_name("overview")
        refresh_flows()

    def show_form(existing: dict | None = None) -> None:
        try:
            devices = config_devices(read_config(path))
        except (OSError, ValueError) as error:
            Gtk.AlertDialog(message="Nie udało się odczytać dysków lokalnych", detail=str(error)).show(window)
            return
        disks = [device for device in devices if device.get("type") == "staging" and device["id"].startswith("disk:")]
        old_form = view.get_child_by_name("form")
        if old_form is not None:
            view.remove(old_form)
        form = _build_sorting_form(window, path, disks, existing, show_overview)
        view.add_named(form, "form")
        view.set_visible_child_name("form")

    def confirm_removal(flow: dict) -> None:
        dialog = Gtk.AlertDialog(message=f"Usunąć sortowanie „{flow['name']}” z konfiguracji?")
        dialog.set_buttons(["Anuluj", "Usuń"])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)

        def finish(dialog: Gtk.AlertDialog, result: Gio.AsyncResult) -> None:
            try:
                choice = dialog.choose_finish(result)
            except GLib.Error:
                return
            if choice != 1:
                return
            try:
                remove_sort_flow(path, flow["id"])
            except (OSError, ValueError) as error:
                Gtk.AlertDialog(message="Nie udało się usunąć sortowania", detail=str(error)).show(window)
                return
            refresh_flows()

        dialog.choose(window, None, finish)

    def refresh_flows() -> None:
        sections = list_sections(flows_view)
        try:
            flows = config_sort_flows(read_config(path))
        except (OSError, ValueError) as error:
            sections.append(Gtk.Label(label=f"Nie udało się odczytać sortowań.\n{error}", xalign=0, wrap=True))
            return
        if not flows:
            sections.append(Gtk.Label(label="Brak zapisanych sortowań.", xalign=0))
            return

        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.add_css_class("boxed-list")
        for flow in flows:
            row = Gtk.Box(spacing=12, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
            row.append(Gtk.Label(label=flow["name"], xalign=0, wrap=True, hexpand=True))
            sort = Gtk.Button(label="Sortuj", valign=Gtk.Align.CENTER)
            edit = Gtk.Button(label="Edytuj", valign=Gtk.Align.CENTER)
            remove = Gtk.Button(label="Usuń", valign=Gtk.Align.CENTER)
            sort.connect("clicked", lambda button, entry=flow: _start_sorting(window, entry))
            edit.connect("clicked", lambda button, entry=flow: show_form(entry))
            remove.connect("clicked", lambda button, entry=flow: confirm_removal(entry))
            row.append(sort)
            row.append(edit)
            row.append(remove)
            rows.append(Gtk.ListBoxRow(child=row, activatable=False))
        sections.append(rows)

    add.connect("clicked", lambda button: show_form())
    refresh_flows()
    return view


def _build_sorting_form(
    window: Gtk.Window, path: Path, disks: list[dict], existing: dict | None, on_done: Callable[[], None]
) -> Gtk.ScrolledWindow:
    form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=16,
                   margin_bottom=16, margin_start=16, margin_end=16)
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=form)
    name = Gtk.Entry(text=existing["name"] if existing is not None else "")
    form.append(Gtk.Label(label="Nazwa (wymagana)", xalign=0, mnemonic_widget=name))
    form.append(name)
    form.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    form.append(Gtk.Label(label="Dysk lokalny (wymagany)", xalign=0))
    staging_device_id = ""
    directories = {"stagingDirectory": "", "destinationDirectory": ""}
    directory_labels: dict[str, Gtk.Label] = {}
    folders = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
    error_label = Gtk.Label(xalign=0, wrap=True, visible=False)
    error_label.add_css_class("error")
    save = Gtk.Button(label="Zapisz", sensitive=False)
    save.add_css_class("suggested-action")

    def update_save() -> None:
        save.set_sensitive(bool(name.get_text().strip() and staging_device_id and all(directories.values())))

    def set_directory(key: str, directory: str) -> None:
        directories[key] = directory
        directory_labels[key].set_text(directory or "Nie wybrano katalogu.")
        update_save()

    def select_disk(identifier: str) -> None:
        nonlocal staging_device_id
        staging_device_id = identifier
        folders.set_visible(bool(identifier))
        for key in directories:
            set_directory(key, "")

    def show_error(message: str) -> None:
        error_label.set_text(message)
        error_label.set_visible(True)

    def pick_folder(button: Gtk.Button, key: str, title: str) -> None:
        identifier = staging_device_id
        error_label.set_visible(False)

        def open_picker(mounts: list[str] | None, error: str) -> None:
            button.set_sensitive(True)
            if not form.get_mapped() or identifier != staging_device_id:
                return
            if mounts is None:
                show_error(error)
                return

            def accept(directory: str) -> None:
                if form.get_mapped() and identifier == staging_device_id:
                    set_directory(key, directory)

            choose_local_folder(window, mounts, directories[key], accept, show_error, title=title)

        button.set_sensitive(False)
        load_in_background(lambda: device_mounts(identifier), open_picker)

    picker, load_disks, _ = build_import_device_picker("Zmień dysk", "Brak zapisanych dysków lokalnych.", select_disk)
    form.append(picker)
    form.append(folders)
    for key, label, title in (
        ("stagingDirectory", "Katalog staging (wymagany)", "Wybierz katalog staging"),
        ("destinationDirectory", "Katalog docelowy (wymagany)", "Wybierz katalog docelowy"),
    ):
        folders.append(Gtk.Label(label=label, xalign=0))
        directory_labels[key] = Gtk.Label(xalign=0, wrap=True, selectable=True)
        folders.append(directory_labels[key])
        choose = Gtk.Button(label="Wybierz katalog", halign=Gtk.Align.START)
        choose.connect("clicked", pick_folder, key, title)
        folders.append(choose)

    form.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    form.append(Gtk.Label(label="Wybierz sposób sortowania", xalign=0))
    methods = tuple(SORT_METHODS)
    method = Gtk.DropDown.new_from_strings(list(SORT_METHODS.values()))
    method.set_halign(Gtk.Align.START)
    if existing is not None:
        method.set_selected(next((index for index, value in enumerate(methods) if value == existing.get("method")), 0))
    form.append(method)
    form.append(error_label)
    buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    cancel = Gtk.Button(label="Anuluj")
    buttons.append(cancel)
    buttons.append(save)
    form.append(buttons)

    def save_flow(button: Gtk.Button) -> None:
        flow = SortFlow(
            id=existing["id"] if existing is not None else str(uuid4()),
            name=name.get_text(),
            staging_device_id=staging_device_id,
            staging_directory=directories["stagingDirectory"],
            destination_directory=directories["destinationDirectory"],
            method=methods[method.get_selected()],
        )
        try:
            save_sort_flow(path, flow, editing=existing is not None)
        except (OSError, ValueError) as error:
            show_error(f"Nie udało się zapisać sortowania.\n{error}")
            return
        on_done()

    name.connect("changed", lambda entry: update_save())
    cancel.connect("clicked", lambda button: on_done())
    save.connect("clicked", save_flow)
    load_disks(disks, existing["stagingDeviceId"] if existing is not None else "")
    if existing is not None and staging_device_id:
        for key in directories:
            set_directory(key, existing[key])
    return scroll


def _start_sorting(window: Gtk.Window, flow: dict) -> None:
    dialog = Gtk.Window(title=f"Sortowanie — {flow['name']}", transient_for=window, modal=True, deletable=False)
    dialog.set_default_size(420, -1)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin_top=16, margin_bottom=16, margin_start=16, margin_end=16)
    dialog.set_child(content)
    status = Gtk.Label(label="Sortowanie zdjęć i filmów…", xalign=0, wrap=True, selectable=True)
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, max_content_height=360,
                                propagate_natural_height=True, child=status)
    content.append(scroll)
    close = Gtk.Button(label="Zamknij", halign=Gtk.Align.END, sensitive=False)
    close.connect("clicked", lambda button: dialog.destroy())
    content.append(close)

    def finish(result: SortResult | None, error: str) -> None:
        if result is None:
            status.set_text(f"Nie udało się posortować plików.\n{error}")
        else:
            summary = [f"Przeniesiono plików: {result.moved}"]
            if result.undated:
                summary.append(f"Pliki bez poprawnej daty: {result.undated}")
            summary.extend(f"• {problem}" for problem in result.errors)
            status.set_text("\n".join(summary))
        close.set_sensitive(True)
        dialog.set_deletable(True)

    dialog.present()
    load_in_background(lambda: sort_files(flow), finish)
