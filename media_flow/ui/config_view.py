from collections.abc import Callable
from pathlib import Path

from . import Gtk


# Funkcja odświeżająca podgląd konfiguracji
def refresh_preview(preview: Gtk.TextView, path: Path) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = "Plik konfiguracji pojawi się po zapisaniu urządzenia."
    except (OSError, UnicodeError) as error:
        text = f"Nie udało się odczytać konfiguracji.\n{error}"
    preview.get_buffer().set_text(text, -1)

# Funkcja budująca widok konfiguracji i zwracająca go wraz z funkcją odświeżania
def build_config_view(path: Path) -> tuple[Gtk.Box, Callable[[], None]]:
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    content.set_margin_top(16)
    content.set_margin_bottom(16)
    content.set_margin_start(16)
    content.set_margin_end(16)

    label = Gtk.Label(label="config.json", xalign=0)
    label.add_css_class("heading")
    content.append(label)

    preview = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
    preview.set_top_margin(12)
    preview.set_bottom_margin(12)
    preview.set_left_margin(12)
    preview.set_right_margin(12)
    scroll = Gtk.ScrolledWindow(vexpand=True, has_frame=True)
    scroll.set_child(preview)
    content.append(scroll)
    # Funkcja odświeżająca podgląd konfiguracji
    def refresh() -> None:
        refresh_preview(preview, path)

    return content, refresh
