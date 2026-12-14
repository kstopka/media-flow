import sys
from pathlib import Path

from .ui import Gtk
from .ui.window import build_window

# Główny punkt wejścia aplikacji
def main() -> int:
    path = Path.home() / ".config" / "media-flow" / "config.json"
    application = Gtk.Application(application_id="mediaflow.App")
    # Funkcja aktywacji aplikacji, tworząca główne okno, jeśli jeszcze nie istnieje
    def activate(application: Gtk.Application) -> None:
        window = application.get_active_window()
        if window is None:
            window = build_window(application, path)
        window.present()
    # Połączenie sygnału aktywacji z funkcją activate
    application.connect("activate", activate)
    return application.run(sys.argv)
