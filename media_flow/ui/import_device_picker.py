from collections.abc import Callable

from . import Gtk


def build_import_device_picker(
    change_label: str, empty_message: str, on_select: Callable[[str], None]
) -> tuple[Gtk.Box, Callable[[list[dict], str], None]]:
    picker = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    selected_name = Gtk.Label(xalign=0, wrap=True, visible=False)
    change = Gtk.Button(label=change_label, halign=Gtk.Align.START, visible=False)
    picker.append(options)
    picker.append(selected_name)
    picker.append(change)

    def select(device: dict | None) -> None:
        if device is not None:
            selected_name.set_text(device["name"])
        options.set_visible(device is None)
        selected_name.set_visible(device is not None)
        change.set_visible(device is not None)
        on_select(device["id"] if device is not None else "")

    def load_devices(devices: list[dict], selected_id: str) -> None:
        select(next((device for device in devices if device["id"] == selected_id), None))
        previous = options.get_first_child()
        if previous is not None:
            options.remove(previous)
        if not devices:
            options.append(Gtk.Label(label=empty_message, xalign=0))
            return

        rows = Gtk.ListBox(activate_on_single_click=True)
        rows.add_css_class("boxed-list")
        for device in devices:
            rows.append(Gtk.Label(
                label=device["name"], xalign=0, wrap=True,
                margin_top=10, margin_bottom=10, margin_start=12, margin_end=12,
            ))
        rows.connect("row-activated", lambda box, row: select(devices[row.get_index()]))
        options.append(rows)

    change.connect("clicked", lambda button: select(None))
    return picker, load_devices
