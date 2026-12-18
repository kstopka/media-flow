from collections.abc import Callable
from pathlib import Path
from threading import Event
from uuid import uuid4

from ..archive_analysis import ArchiveAnalysis, ArchiveValidation, analyze_archive, validate_archive
from ..archive_copy import ArchiveCopyResult, ArchiveProgress, copy_archive
from ..archive_flow import ArchiveFlow, ArchiveLocation
from ..config import config_archive_flows, config_devices, read_config, remove_archive_flow, save_archive_flow
from ..devices.disks import device_mounts
from . import Gio, GLib, Gtk
from .background import load_in_background
from .device_list import highlight_available, list_sections
from .folder_picker import choose_local_folder
from .import_device_picker import build_import_device_picker
from .import_view import estimate_copy_time, format_size
from .window_size import size_window_for_monitor


def build_archive_view(window: Gtk.Window, path: Path) -> tuple[Gtk.Stack, Callable[[set[str]], None]]:
    view = Gtk.Stack()
    overview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    add = Gtk.Button(label="Dodaj", halign=Gtk.Align.START, margin_top=16, margin_start=16)
    overview.append(add)
    overview.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL, margin_top=12))
    flows_view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    overview.append(flows_view)
    view.add_named(overview, "overview")
    available_ids: set[str] = set()
    flow_rows: list[tuple[Gtk.ListBoxRow, str, set[str]]] = []

    def show_overview() -> None:
        view.set_visible_child_name("overview")
        refresh_flows()

    def show_form(existing: dict | None = None) -> None:
        try:
            devices = config_devices(read_config(path))
        except (OSError, ValueError) as error:
            Gtk.AlertDialog(message="Nie udało się odczytać dysków", detail=str(error)).show(window)
            return
        old_form = view.get_child_by_name("form")
        if old_form is not None:
            view.remove(old_form)
        form = _build_archive_form(window, path, devices, existing, show_overview)
        view.add_named(form, "form")
        view.set_visible_child_name("form")

    def confirm_removal(flow: dict) -> None:
        dialog = Gtk.AlertDialog(message=f"Usunąć archiwum „{flow['name']}” z konfiguracji?")
        dialog.set_buttons(["Anuluj", "Usuń"])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)

        def finish(dialog: Gtk.AlertDialog, result: Gio.AsyncResult) -> None:
            try:
                if dialog.choose_finish(result) != 1:
                    return
            except GLib.Error:
                return
            try:
                remove_archive_flow(path, flow["id"])
            except (OSError, ValueError) as error:
                Gtk.AlertDialog(message="Nie udało się usunąć archiwum", detail=str(error)).show(window)
                return
            refresh_flows()

        dialog.choose(window, None, finish)

    def refresh_flows() -> None:
        flow_rows.clear()
        sections = list_sections(flows_view)
        try:
            flows = config_archive_flows(read_config(path))
        except (OSError, ValueError) as error:
            sections.append(Gtk.Label(label=f"Nie udało się odczytać archiwów.\n{error}", xalign=0, wrap=True))
            return
        if not flows:
            sections.append(Gtk.Label(label="Brak zapisanych archiwów.", xalign=0))
            return

        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.add_css_class("boxed-list")
        for flow in flows:
            row = Gtk.Box(spacing=12, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
            row.append(Gtk.Label(label=flow["name"], xalign=0, wrap=True, hexpand=True))
            check = Gtk.Button(label="Sprawdź", valign=Gtk.Align.CENTER)
            archive = Gtk.Button(label="Archiwizuj", valign=Gtk.Align.CENTER)
            edit = Gtk.Button(label="Edytuj", valign=Gtk.Align.CENTER)
            remove = Gtk.Button(label="Usuń", valign=Gtk.Align.CENTER)
            check.connect("clicked", lambda button, entry=flow: _start_archive(window, path, entry, check_only=True))
            archive.connect("clicked", lambda button, entry=flow: _start_archive(window, path, entry, check_only=False))
            edit.connect("clicked", lambda button, entry=flow: show_form(entry))
            remove.connect("clicked", lambda button, entry=flow: confirm_removal(entry))
            row.append(check)
            row.append(archive)
            row.append(edit)
            row.append(remove)
            item = Gtk.ListBoxRow(child=row, activatable=False)
            source_id = flow.get("sourceDeviceId", "")
            destination_ids = {location["deviceId"] for location in flow.get("destinations", [])}
            flow_rows.append((item, source_id, destination_ids))
            highlight_available(item, source_id in available_ids and not destination_ids.isdisjoint(available_ids))
            rows.append(item)
        sections.append(rows)

    def update_availability(identifiers: set[str]) -> None:
        nonlocal available_ids
        available_ids = identifiers
        for row, source_id, destinations in flow_rows:
            highlight_available(row, source_id in available_ids and not destinations.isdisjoint(available_ids))

    add.connect("clicked", lambda button: show_form())
    refresh_flows()
    return view, update_availability


def _archive_summary(analysis: ArchiveAnalysis, copied: ArchiveCopyResult | None = None) -> str:
    lines = [analysis.destination.name, str(analysis.destination.directory)]
    lines.append(f"Pliki do skopiowania: {len(analysis.files)}")
    skipped = analysis.skipped + (copied.skipped if copied is not None else 0)
    lines.append(f"Pominięte pliki: {skipped}")
    lines.append(f"Łączny rozmiar: {format_size(analysis.total_bytes)}")
    if analysis.free_bytes is not None:
        lines.append(f"Wolne miejsce przed kopiowaniem: {format_size(analysis.free_bytes)}")
        if analysis.total_bytes > analysis.free_bytes:
            lines.append(f"Za mało miejsca. Brakuje {format_size(analysis.total_bytes - analysis.free_bytes)}.")
    if not analysis.ready:
        lines.append("Dysk pominięty.")
    if analysis.removed_empty_directories:
        lines.append(f"Usunięto pustych katalogów errors: {analysis.removed_empty_directories}")
    if analysis.moved_to_errors:
        lines.append(f"Przeniesiono do errors: {len(analysis.moved_to_errors)}")
        lines.extend(f"• {item}" for item in analysis.moved_to_errors)
    lines.extend(f"• {problem}" for problem in analysis.errors)
    if copied is not None and analysis.ready:
        lines.append(f"Skopiowano: {copied.copied_files} plików ({format_size(copied.copied_bytes)})")
        if copied.cancelled:
            lines.append("Kopiowanie anulowane.")
    if copied is not None:
        lines.extend(f"• {problem}" for problem in copied.errors)
    return "\n".join(lines)


def _start_archive(window: Gtk.Window, path: Path, flow: dict, *, check_only: bool) -> None:
    title = "Sprawdzanie archiwum" if check_only else "Archiwizacja"
    dialog = Gtk.Window(title=f"{title} — {flow['name']}", transient_for=window, modal=True, deletable=False)
    dialog.set_default_size(420, -1)
    dialog.connect_after("realize", size_window_for_monitor, 0.6)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin_top=16, margin_bottom=16, margin_start=16, margin_end=16)
    dialog.set_child(content)
    status = Gtk.Label(label="Walidacja urządzeń", xalign=0)
    spinner = Gtk.Spinner(spinning=True, halign=Gtk.Align.START)
    result = Gtk.Label(xalign=0, wrap=True, selectable=True, valign=Gtk.Align.START)
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=result)
    buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    cancel_requested = Event()
    cancel = Gtk.Button(label="Anuluj", visible=False)
    close = Gtk.Button(label="Zamknij", halign=Gtk.Align.END, sensitive=False)
    close.connect("clicked", lambda button: dialog.destroy())
    content.append(status)
    content.append(spinner)
    content.append(scroll)
    buttons.append(cancel)
    buttons.append(close)
    content.append(buttons)

    def request_cancel(button: Gtk.Button) -> None:
        cancel_requested.set()
        button.set_sensitive(False)
        status.set_text("Anulowanie po zakończeniu bieżącej operacji…")

    cancel.connect("clicked", request_cancel)

    def show_result(title: str, message: str) -> None:
        status.set_text(title)
        result.set_text(message)
        spinner.stop()
        spinner.set_visible(False)
        cancel.set_visible(False)
        close.set_sensitive(True)
        dialog.set_deletable(True)

    def finish_validation(validation: ArchiveValidation | None, error: str) -> None:
        if validation is None:
            show_result("Błąd walidacji", error)
            return
        if not validation.destinations:
            show_result("Brak dostępnych dysków archiwalnych", "\n".join(validation.errors))
            return

        def finish_analysis(analyses: list[ArchiveAnalysis] | None, error: str) -> None:
            sections = list(validation.errors)
            if analyses is None:
                sections.append(f"Nie udało się przeprowadzić analizy.\n{error}")
                show_result("Błąd analizy", "\n\n".join(sections))
                return
            sections.extend(_archive_summary(analysis) for analysis in analyses)
            if check_only:
                show_result("Analiza zakończona", "\n\n".join(sections))
                return

            def show_progress(progress: ArchiveProgress) -> None:
                if progress.syncing:
                    status.set_text(f"Zapisywanie na dysk — {progress.disk}…")
                    result.set_text(f"Skopiowano {progress.copied_files} plików ({format_size(progress.copied_bytes)}).")
                    return
                elif not cancel_requested.is_set():
                    status.set_text(f"Kopiowanie — {progress.disk}…")
                lines = [
                    f"{progress.copied_files} / {progress.file_count} plików",
                    f"{format_size(progress.copied_bytes)} / {format_size(progress.total_bytes)}",
                ]
                if not cancel_requested.is_set():
                    remaining = estimate_copy_time(progress.copied_bytes, progress.total_bytes, progress.elapsed)
                    lines.append(f"Szacowany czas do końca kopiowania na ten dysk: {remaining}")
                if progress.current:
                    lines.append(progress.current)
                result.set_text("\n".join(lines))

            def report_progress(progress: ArchiveProgress) -> None:
                GLib.idle_add(show_progress, progress)

            def finish_copy(results: list[ArchiveCopyResult] | None, error: str) -> None:
                if results is None:
                    show_result("Błąd archiwizacji", "\n\n".join([*sections, error]))
                    return
                summary = [*validation.errors, *(_archive_summary(item.analysis, item) for item in results)]
                if cancel_requested.is_set():
                    title = "Archiwizacja anulowana"
                elif validation.errors or any(not item.analysis.ready or item.analysis.errors or item.errors for item in results):
                    title = "Archiwizacja zakończona z błędami"
                else:
                    title = "Archiwizacja zakończona"
                show_result(title, "\n\n".join(summary))

            status.set_text("Kopiowanie plików…")
            result.set_text("\n\n".join(sections))
            cancel.set_visible(any(item.ready and item.files for item in analyses))
            load_in_background(lambda: copy_archive(validation, analyses, report_progress, cancel_requested), finish_copy)

        status.set_text("Analiza plików…")
        result.set_text("\n".join(validation.errors))
        load_in_background(lambda: analyze_archive(validation), finish_analysis)

    dialog.present()
    load_in_background(lambda: validate_archive(path, flow), finish_validation)


def _build_archive_form(
    window: Gtk.Window, path: Path, devices: list[dict], existing: dict | None, on_done: Callable[[], None]
) -> Gtk.ScrolledWindow:
    form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=16,
                   margin_bottom=16, margin_start=16, margin_end=16)
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=form)
    name = Gtk.Entry(text=existing["name"] if existing is not None else "")
    form.append(Gtk.Label(label="Nazwa (wymagana)", xalign=0, mnemonic_widget=name))
    form.append(name)
    form.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    disks = [item for item in devices if str(item.get("id", "")).startswith("disk:")]
    staging_disks = [item for item in disks if item.get("type") == "staging"]
    archive_disks = [item for item in disks if item.get("type") == "archive"]
    saved = existing or {}
    saved_destinations = saved.get("destinations", [])
    add_second = Gtk.CheckButton(label="Dodaj drugi dysk archiwalny", active=len(saved_destinations) == 2)
    error_label = Gtk.Label(xalign=0, wrap=True, visible=False)
    error_label.add_css_class("error")
    duplicate_label = Gtk.Label(label="Wybierz dwa różne dyski archiwalne.", xalign=0, wrap=True, visible=False)
    duplicate_label.add_css_class("error")
    save = Gtk.Button(label="Zapisz", sensitive=False)
    save.add_css_class("suggested-action")

    def selected_destinations() -> tuple[ArchiveLocation, ...]:
        return (first(), second()) if add_second.get_active() else (first(),)

    def update_save() -> None:
        error_label.set_visible(False)
        source = staging()
        destinations = selected_destinations()
        identifiers = [item.device_id for item in destinations if item.device_id]
        duplicate = len(identifiers) != len(set(identifiers))
        duplicate_label.set_visible(duplicate)
        save.set_sensitive(
            bool(name.get_text().strip() and source.device_id and source.directory)
            and not duplicate and all(item.device_id and item.directory for item in destinations)
        )

    def show_error(message: str) -> None:
        error_label.set_text(message)
        error_label.set_visible(True)

    def saved_destination(index: int) -> ArchiveLocation:
        if index < len(saved_destinations):
            item = saved_destinations[index]
            return ArchiveLocation(item["deviceId"], item["directory"])
        return ArchiveLocation("", "")

    staging_section, staging = _location_picker(
        window, staging_disks, "Dysk lokalny", "Wybierz katalog źródłowy",
        ArchiveLocation(saved.get("sourceDeviceId", ""), saved.get("sourceDirectory", "")), update_save, show_error,
    )
    first_section, first = _location_picker(
        window, archive_disks, "Dysk archiwalny", "Wybierz katalog docelowy", saved_destination(0), update_save, show_error,
    )
    second_section, second = _location_picker(
        window, archive_disks, "Drugi dysk archiwalny", "Wybierz drugi katalog docelowy",
        saved_destination(1), update_save, show_error,
    )
    form.append(staging_section)
    form.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    form.append(first_section)
    form.append(add_second)
    form.append(second_section)
    form.append(duplicate_label)
    form.append(error_label)
    buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    cancel = Gtk.Button(label="Anuluj")
    buttons.append(cancel)
    buttons.append(save)
    form.append(buttons)

    def toggle_second(button: Gtk.CheckButton) -> None:
        second_section.set_visible(button.get_active())
        update_save()

    def save_flow(_button: Gtk.Button) -> None:
        flow = ArchiveFlow(
            id=saved["id"] if existing is not None else str(uuid4()), name=name.get_text(),
            source=staging(), destinations=selected_destinations(),
        )
        try:
            save_archive_flow(path, flow, editing=existing is not None)
        except (OSError, ValueError) as error:
            show_error(f"Nie udało się zapisać archiwum.\n{error}")
            return
        on_done()

    name.connect("changed", lambda entry: update_save())
    add_second.connect("toggled", toggle_second)
    cancel.connect("clicked", lambda button: on_done())
    save.connect("clicked", save_flow)
    toggle_second(add_second)
    return scroll


def _location_picker(
    window: Gtk.Window, disks: list[dict], title: str, folder_title: str, initial: ArchiveLocation,
    on_change: Callable[[], None], show_error: Callable[[str], None],
) -> tuple[Gtk.Box, Callable[[], ArchiveLocation]]:
    section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    section.append(Gtk.Label(label=title, xalign=0))
    location = initial
    loading = True
    folder_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
    choose = Gtk.Button(label=folder_title, halign=Gtk.Align.START)

    def select_disk(identifier: str) -> None:
        nonlocal location
        if identifier != location.device_id:
            location = ArchiveLocation(identifier, "")
        folder_label.set_text(location.directory or "Nie wybrano katalogu.")
        folder_label.set_visible(bool(identifier))
        choose.set_visible(bool(identifier))
        if not loading:
            on_change()

    def pick_folder(button: Gtk.Button) -> None:
        identifier = location.device_id

        def open_picker(mounts: list[str] | None, error: str) -> None:
            button.set_sensitive(True)
            if not section.get_mapped() or location.device_id != identifier:
                return
            if mounts is None:
                show_error(error)
                return

            def accept(directory: str) -> None:
                nonlocal location
                if section.get_mapped() and location.device_id == identifier:
                    location = ArchiveLocation(identifier, directory)
                    folder_label.set_text(directory)
                    on_change()

            choose_local_folder(window, mounts, location.directory, accept, show_error, title=folder_title)

        button.set_sensitive(False)
        load_in_background(lambda: device_mounts(identifier), open_picker)

    picker, load_disks, _ = build_import_device_picker("Zmień dysk", "Brak zapisanych dysków tego typu.", select_disk)
    section.append(picker)
    section.append(folder_label)
    section.append(choose)
    choose.connect("clicked", pick_folder)
    load_disks(disks, initial.device_id)
    loading = False
    return section, lambda: location
