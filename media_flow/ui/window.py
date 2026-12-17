from collections.abc import Callable
from pathlib import Path

from ..devices.availability import available_device_ids
from ..devices.model import Device
from . import Gdk, GLib, Gtk
from .archive_view import build_archive_view
from .background import load_in_background
from .config_view import build_config_view
from .device_form import build_device_form
from .home import confirm_removal, refresh_home
from .import_view import build_import_view
from .initialization import build_devices_page
from .sorting_view import build_sorting_view

# Funkcja dopasowująca rozmiar okna do monitora, na którym się znajduje
def size_window_for_monitor(window: Gtk.ApplicationWindow) -> None:
    surface = window.get_surface()
    display = window.get_display()
    monitors = display.get_monitors()
    monitor = display.get_monitor_at_surface(surface) or monitors.get_item(0)
    # Funkcja pomocnicza do zastosowania wysokości okna w zależności od monitora
    def apply_height(monitor: Gdk.Monitor) -> None:
        width, _ = window.get_default_size()
        window.set_default_size(width, round(monitor.get_geometry().height * 0.8))

    if monitor is not None:
        apply_height(monitor)

    if monitors.get_n_items() > 1:
        # Obsługa zmiany monitora, aby dostosować wysokość okna
        def on_enter_monitor(surface: Gdk.Surface, monitor: Gdk.Monitor) -> None:
            surface.disconnect(handler)
            apply_height(monitor)

        handler = surface.connect("enter-monitor", on_enter_monitor)

# Funkcja budująca główne okno aplikacji Media Flow
def build_window(application: Gtk.Application, path: Path) -> Gtk.ApplicationWindow:
    window = Gtk.ApplicationWindow(application=application, title="Media Flow")
    styles = Gtk.CssProvider()
    styles.load_from_data(b"""
        row.device-available, row.device-available:hover { background-color: rgba(57, 162, 85, 0.18); }
        label.device-available { background-color: rgba(57, 162, 85, 0.18); border-radius: 6px; padding: 4px 8px; }
    """)
    Gtk.StyleContext.add_provider_for_display(window.get_display(), styles, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    window.set_default_size(600, 400)
    window.connect_after("realize", size_window_for_monitor)
    layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.set_child(layout)
    # Tworzenie stosu i nawigacji dla głównych sekcji aplikacji
    stack = Gtk.Stack(vexpand=True)
    navigation = Gtk.StackSwitcher(stack=stack, halign=Gtk.Align.START)
    navigation.set_margin_top(6)
    navigation.set_margin_bottom(6)
    navigation.set_margin_start(16)
    layout.append(navigation)
    layout.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    layout.append(stack)
    # Tworzenie strony głównej i inicjalizacji oraz dodanie ich do stosu
    home = Gtk.Stack()
    home_devices = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    home.add_named(home_devices, "devices")
    initialization = Gtk.Stack()
    import_view, update_import_availability = build_import_view(window, path)
    sorting_view = build_sorting_view(window, path)
    archive_view = build_archive_view(window, path)
    config_view, refresh_config = build_config_view(path)
    stack.add_titled(home, "home", "Główna")
    stack.add_titled(initialization, "initialization", "Inicjalizacja")
    stack.add_titled(import_view, "import", "Import")
    stack.add_titled(sorting_view, "sorting", "Sortowanie")
    stack.add_titled(archive_view, "archive", "Archiwum")
    stack.add_titled(config_view, "config", "Config")
    # Funkcja wyświetlająca formularz urządzenia w wybranej stronie stosu
    def show_device_form(page: Gtk.Stack, device: Device, on_saved: Callable[[], None]) -> None:
        old_form = page.get_child_by_name("device-form")
        if old_form is not None:
            page.remove(old_form)
        # Funkcja obsługująca zakończenie edycji formularza urządzenia i powrót do listy urządzeń
        def finish() -> None:
            page.set_visible_child_name("devices")
            on_saved()

        form = build_device_form(device, path, finish, lambda: page.set_visible_child_name("devices"))
        page.add_named(form, "device-form")
        page.set_visible_child_name("device-form")
    # Funkcja otwierająca stronę główną z listą urządzeń
    def open_home() -> None:
        home.set_visible_child_name("devices")
        stack.set_visible_child_name("home")

    devices_page, scan_devices = build_devices_page(
        path, lambda device: show_device_form(initialization, device, open_home)
    )
    initialization.add_named(devices_page, "devices")
    available_ids: set[str] = set()
    availability_pending = False
    availability_timer = 0

    def finish_availability(identifiers: set[str] | None, _error: str) -> None:
        nonlocal available_ids, availability_pending
        availability_pending = False
        if identifiers is None or identifiers == available_ids or not window.get_mapped():
            return
        available_ids = identifiers
        if home.get_visible_child_name() == "devices":
            render_home()
        update_import_availability(available_ids)

    def scan_availability() -> bool:
        nonlocal availability_pending
        if not availability_pending and stack.get_visible_child_name() in {"home", "import"}:
            availability_pending = True
            load_in_background(available_device_ids, finish_availability)
        return GLib.SOURCE_CONTINUE

    def start_availability(_window: Gtk.Window) -> None:
        nonlocal availability_timer
        scan_availability()
        availability_timer = GLib.timeout_add_seconds(4, scan_availability)

    def stop_availability(_window: Gtk.Window) -> None:
        nonlocal availability_timer
        if availability_timer:
            GLib.source_remove(availability_timer)
            availability_timer = 0

    # Funkcja renderująca stronę główną z listą urządzeń
    def render_home() -> None:
        refresh_home(home_devices, path, edit_device, request_removal, available_ids)
    # Funkcja obsługująca żądanie usunięcia urządzenia z poziomu strony głównej
    def edit_device(device: Device) -> None:
        show_device_form(home, device, render_home)
    # Funkcja obsługująca żądanie usunięcia urządzenia z poziomu strony głównej
    def request_removal(device: Device) -> None:
        confirm_removal(window, path, device, render_home)
    # Funkcja odświeżająca zawartość aktywnej zakładki w stosie
    def refresh_tab(stack: Gtk.Stack, prop) -> None:
        active = stack.get_visible_child_name()
        if active in {"home", "import"} and window.get_mapped():
            scan_availability()
        if active == "home" and home.get_visible_child_name() == "devices":
            render_home()
        elif active == "config":
            refresh_config()
        elif active == "initialization" and initialization.get_visible_child_name() == "devices":
            scan_devices()
    # Inicjalne renderowanie strony głównej i połączenie sygnału zmiany widocznej zakładki
    render_home()
    stack.connect("notify::visible-child-name", refresh_tab)
    window.connect("map", start_availability)
    window.connect("unmap", stop_availability)
    return window
