from collections.abc import Callable

from ..devices.model import Device
from . import Gtk

# Funkcja tworząca sekcje dla listy urządzeń w przewijalnym oknie
def device_sections(scroll: Gtk.ScrolledWindow) -> Gtk.Box:
    sections = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    sections.set_margin_top(16)
    sections.set_margin_bottom(16)
    sections.set_margin_start(16)
    sections.set_margin_end(16)
    scroll.set_child(sections)
    return sections

# Funkcja dodająca sekcję urządzeń do istniejącej listy sekcji
def append_device_section(
    sections: Gtk.Box, heading: str, devices: list[Device], empty: str,
    on_select: Callable[[Device], None] | None = None,
    actions: tuple[tuple[str, Callable[[Device], None]], ...] = (),
) -> None:
    label = Gtk.Label(label=heading, xalign=0)
    label.add_css_class("heading")
    sections.append(label)
    if not devices:
        sections.append(Gtk.Label(label=empty, xalign=0, wrap=True))
        return

    mode = Gtk.SelectionMode.SINGLE if on_select else Gtk.SelectionMode.NONE
    rows = Gtk.ListBox(selection_mode=mode, activate_on_single_click=True)
    rows.add_css_class("boxed-list")
    if on_select is not None:
        rows.connect("row-activated", lambda box, row: on_select(devices[row.get_index()]))
    for device in devices:
        row = Gtk.Box(spacing=12)
        row.set_margin_top(10)
        row.set_margin_bottom(10)
        row.set_margin_start(12)
        row.set_margin_end(12)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        text.append(Gtk.Label(label=device.label, xalign=0, wrap=True))
        caption = Gtk.Label(label=device.details, xalign=0, wrap=True)
        caption.add_css_class("dim-label")
        text.append(caption)
        row.append(text)
        for label, action in actions:
            button = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda button, device=device, action=action: action(device))
            row.append(button)
        rows.append(Gtk.ListBoxRow(child=row, activatable=on_select is not None))
    sections.append(rows)
