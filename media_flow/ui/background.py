import subprocess
from collections.abc import Callable
from threading import Thread
from typing import TypeVar

from . import GLib


Result = TypeVar("Result")

# Funkcja uruchamiająca zapytanie w tle i wywołująca callback po zakończeniu
def load_in_background(query: Callable[[], Result], done: Callable[[Result | None, str], None]) -> None:
    # Funkcja uruchamiająca zapytanie w tle i wywołująca callback po zakończeniu
    def run() -> None:
        try:
            result = query()
        except subprocess.CalledProcessError as error:
            GLib.idle_add(done, None, (error.stderr or "").strip() or str(error))
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            GLib.idle_add(done, None, str(error))
        else:
            GLib.idle_add(done, result, "")

    Thread(target=run, daemon=True).start()
