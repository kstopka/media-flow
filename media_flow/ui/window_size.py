from . import Gdk, Gtk


def size_window_for_monitor(window: Gtk.Window, height_fraction: float) -> None:
    surface = window.get_surface()
    if surface is None:
        return
    display = window.get_display()
    monitors = display.get_monitors()
    parent = window.get_transient_for()
    parent_surface = parent.get_surface() if parent is not None else None
    monitor = display.get_monitor_at_surface(parent_surface or surface) or monitors.get_item(0)

    def apply_height(monitor: Gdk.Monitor) -> None:
        width, _ = window.get_default_size()
        window.set_default_size(width, round(monitor.get_geometry().height * height_fraction))

    if monitor is not None:
        apply_height(monitor)

    if monitors.get_n_items() > 1:
        def on_enter_monitor(surface: Gdk.Surface, monitor: Gdk.Monitor) -> None:
            surface.disconnect(handler)
            apply_height(monitor)

        handler = surface.connect("enter-monitor", on_enter_monitor)
