from collections.abc import Callable
from pathlib import Path, PurePosixPath

from ..devices.adb import list_android_directory
from ..devices.disks import folder_on_device
from . import Gio, GLib, Gtk
from .background import load_in_background

# Funkcja wyświetlająca okno dialogowe wyboru lokalnego katalogu
def choose_local_folder(
    window: Gtk.Window, mounts: list[str], initial: str | None,
    accept: Callable[[str], None], show_error: Callable[[str], None],
    *, title: str = "Wybierz katalog źródłowy",
) -> None:
    if not mounts:
        show_error("Podłącz i zamontuj urządzenie przed wyborem katalogu.")
        return
    initial_folder = mounts[0]
    if initial:
        try:
            valid = folder_on_device(Path(initial), mounts)
        except (OSError, ValueError):
            valid = None
        if valid is not None:
            initial_folder = str(valid)

    dialog = Gtk.FileDialog(title=title, accept_label="Wybierz")
    dialog.set_initial_folder(Gio.File.new_for_path(initial_folder))
    # Funkcja obsługująca zakończenie wyboru katalogu i walidację jego lokalizacji
    def finish(dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            selection = dialog.select_folder_finish(result)
        except GLib.Error as error:
            if not any(error.matches(Gtk.dialog_error_quark(), response) for response in (
                Gtk.DialogError.CANCELLED, Gtk.DialogError.DISMISSED,
            )):
                show_error(error.message)
            return
        try:
            location = selection.get_path()
            candidate = folder_on_device(Path(location), mounts) if location else None
        except (OSError, ValueError) as error:
            show_error(str(error))
            return
        if candidate is None:
            show_error("Wybierz katalog znajdujący się na tym urządzeniu.")
            return
        accept(str(candidate))

    dialog.select_folder(window, None, finish)

# Funkcja wyświetlająca okno dialogowe wyboru katalogu na telefonie Android
def choose_android_folder(
    window: Gtk.Window, serial: str, initial: str | None, accept: Callable[[str], None]
) -> None:
    dialog = Gtk.Window(title="Katalog źródłowy na telefonie", transient_for=window, modal=True)
    dialog.set_default_size(480, 360)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    content.set_margin_top(16)
    content.set_margin_bottom(16)
    content.set_margin_start(16)
    content.set_margin_end(16)
    dialog.set_child(content)
    header = Gtk.Box(spacing=8)
    up = Gtk.Button(label="W górę")
    path_label = Gtk.Label(xalign=0, wrap=True, selectable=True, hexpand=True)
    header.append(up)
    header.append(path_label)
    content.append(header)

    scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
    content.append(scroll)
    buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    cancel = Gtk.Button(label="Anuluj")
    select = Gtk.Button(label="Wybierz ten katalog")
    select.add_css_class("suggested-action")
    buttons.append(cancel)
    buttons.append(select)
    content.append(buttons)
    current = initial if initial and initial.startswith("/") else "/storage/emulated/0"
    # Funkcja nawigująca do wybranego katalogu i aktualizująca widok listy jego zawartości
    def navigate(folder: str) -> None:
        nonlocal current
        current = folder
        path_label.set_text(folder)
        up.set_sensitive(False)
        select.set_sensitive(False)
        scroll.set_child(Gtk.Label(label="Odczytywanie zawartości…", valign=Gtk.Align.START))

        # Funkcja wyświetlająca zawartość katalogu w widoku listy
        def display_entries(entries: list[tuple[str, bool]] | None, error: str) -> None:
            if not dialog.get_visible():
                return
            up.set_sensitive(folder != "/")
            select.set_sensitive(entries is not None)
            if not entries:
                message = f"Nie udało się odczytać katalogu.\n{error}" if entries is None else "Ten katalog jest pusty."
                scroll.set_child(Gtk.Label(label=message, xalign=0, wrap=True, valign=Gtk.Align.START))
                return
            rows = Gtk.ListBox(activate_on_single_click=True)
            for entry, is_folder in entries:
                row = Gtk.Box(spacing=8)
                row.set_margin_top(6)
                row.set_margin_bottom(6)
                row.set_margin_start(8)
                icon = "folder-symbolic" if is_folder else "text-x-generic-symbolic"
                row.append(Gtk.Image.new_from_icon_name(icon))
                label = Gtk.Label(label=PurePosixPath(entry).name, xalign=0, wrap=True)
                row.append(label)
                rows.append(Gtk.ListBoxRow(child=row, activatable=is_folder, selectable=is_folder))
            # Funkcja obsługująca kliknięcie na wiersz listy i nawigująca do katalogu, jeśli jest to folder
            def open_entry(box: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
                entry, is_folder = entries[row.get_index()]
                if is_folder:
                    navigate(entry)

            rows.connect("row-activated", open_entry)
            scroll.set_child(rows)

        load_in_background(lambda: list_android_directory(serial, folder), display_entries)
    # Funkcja potwierdzająca wybór katalogu i zamykająca okno dialogowe
    def confirm(button: Gtk.Button) -> None:
        accept(current)
        dialog.destroy()

    up.connect("clicked", lambda button: navigate(str(PurePosixPath(current).parent)))
    cancel.connect("clicked", lambda button: dialog.destroy())
    select.connect("clicked", confirm)
    dialog.present()
    navigate(current)
