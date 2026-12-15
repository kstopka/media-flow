from collections.abc import Callable
from pathlib import Path

from ..config import config_devices, read_config, save_device
from ..devices.model import Device
from . import Gtk

# Funkcja budująca formularz konfiguracji urządzenia i zwracająca przewijalne okno z formularzem
def build_device_form(
    device: Device, path: Path,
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

    role_options = [("", "Wybierz rodzaj urządzenia"), ("source", "Źródło danych")]
    if device.id.startswith("disk:"):
        role_options.append(("staging", "Dysk lokalny"))
    role_options.append(("archive", "Dysk archiwalny"))
    roles = tuple(value for value, _ in role_options)
    role = Gtk.DropDown.new_from_strings([label for _, label in role_options])
    role.set_halign(Gtk.Align.START)
    form.append(Gtk.Label(label="Rodzaj urządzenia (wymagany)", xalign=0))
    form.append(role)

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

    def update_save() -> None:
        save.set_sensitive(bool(roles[role.get_selected()]))

    # Funkcja obsługująca wysłanie formularza i zapis konfiguracji urządzenia
    def submit(button: Gtk.Button) -> None:
        role_value = roles[role.get_selected()]
        if not role_value:
            return
        try:
            save_device(path, device, name.get_text(), role_value)
        except (OSError, ValueError) as error:
            error_label.set_text(str(error))
            error_label.set_visible(True)
            return
        on_saved()

    role.connect("notify::selected", lambda dropdown, prop: update_save())
    cancel.connect("clicked", lambda button: on_cancel())
    save.connect("clicked", submit)
    try:
        devices = config_devices(read_config(path))
        existing = next((item for item in devices if item.get("id") == device.id), None)
        if existing:
            if isinstance(existing.get("name"), str):
                name.set_text(existing["name"])
            if existing.get("type") in roles:
                role.set_selected(roles.index(existing["type"]))
    except (OSError, ValueError) as error:
        error_label.set_text(str(error))
        error_label.set_visible(True)

    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_child(form)
    return scroll
