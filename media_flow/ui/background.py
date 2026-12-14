import subprocess
from collections.abc import Callable
from threading import Thread
from typing import TypeVar

from . import GLib


Entry = TypeVar("Entry")

# Funkcja uruchamiająca zapytanie w tle i wywołująca callback po zakończeniu
def load_in_background(query: Callable[[], list[Entry]], done: Callable[[list[Entry], str], None]) -> None:
    # Funkcja uruchamiająca zapytanie w tle i wywołująca callback po zakończeniu
    def run() -> None:
        try:
            entries = query()
        except subprocess.CalledProcessError as error:
            GLib.idle_add(done, [], (error.stderr or "").strip() or str(error))
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            GLib.idle_add(done, [], str(error))
        else:
            GLib.idle_add(done, entries, "")

    Thread(target=run, daemon=True).start()
