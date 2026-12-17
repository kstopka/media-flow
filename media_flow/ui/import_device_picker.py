from collections.abc import Callable

from . import Gtk
from .device_list import highlight_available


def build_import_device_picker(
    change_label: str, empty_message: str, on_select: Callable[[str], None]
) -> tuple[Gtk.Box, Callable[[list[dict], str], None], Callable[[set[str]], None]]:
    picker = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    selected_name = Gtk.Label(xalign=0, wrap=True, visible=False)
    change = Gtk.Button(label=change_label, halign=Gtk.Align.START, visible=False)
    picker.append(options)
    picker.append(selected_name)
    picker.append(change)
    available_ids: set[str] = set()
    selected_id = ""
    device_rows: dict[str, Gtk.ListBoxRow] = {}

    def select(device: dict | None) -> None:
        nonlocal selected_id
        selected_id = device["id"] if device is not None else ""
        if device is not None:
            selected_name.set_text(device["name"])
        highlight_available(selected_name, selected_id in available_ids)
        options.set_visible(device is None)
        selected_name.set_visible(device is not None)
        change.set_visible(device is not None)
        on_select(selected_id)

    def load_devices(devices: list[dict], identifier: str) -> None:
        select(next((device for device in devices if device["id"] == identifier), None))
        device_rows.clear()
        previous = options.get_first_child()
        if previous is not None:
            options.remove(previous)
        if not devices:
            options.append(Gtk.Label(label=empty_message, xalign=0))
            return

        rows = Gtk.ListBox(activate_on_single_click=True)
        rows.add_css_class("boxed-list")
        for device in devices:
            label = Gtk.Label(
                label=device["name"], xalign=0, wrap=True,
                margin_top=10, margin_bottom=10, margin_start=12, margin_end=12,
            )
            row = Gtk.ListBoxRow(child=label)
            device_rows[device["id"]] = row
            highlight_available(row, device["id"] in available_ids)
            rows.append(row)
        rows.connect("row-activated", lambda box, row: select(devices[row.get_index()]))
        options.append(rows)

    def update_availability(identifiers: set[str]) -> None:
        nonlocal available_ids
        available_ids = identifiers
        for identifier, row in device_rows.items():
            highlight_available(row, identifier in available_ids)
        highlight_available(selected_name, selected_id in available_ids)

    change.connect("clicked", lambda button: select(None))
    return picker, load_devices, update_availability
