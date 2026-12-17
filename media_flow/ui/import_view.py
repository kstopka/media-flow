from collections.abc import Callable
from datetime import datetime
from math import ceil
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import uuid4

from ..config import (
    config_devices, config_flows, read_config, remove_import_flow, save_import_flow, update_import_cutoff,
)
from ..devices.disks import device_mounts
from ..devices.extensions import source_extensions
from ..import_analysis import ImportAnalysis, analyze_import
from ..import_copy import copy_import, sync_import_destination
from ..import_flow import ImportFlow
from ..import_metadata import MetadataReview, check_import_metadata
from ..import_validation import validate_import
from . import Gio, GLib, Gtk
from .background import load_in_background
from .device_list import highlight_available, list_sections
from .folder_picker import choose_android_folder, choose_local_folder
from .import_device_picker import build_import_device_picker
from .window_size import size_window_for_monitor


def format_size(size: int) -> str:
    for divisor, unit, smaller_unit in (
        (1_000_000_000, "GB", "MB"),
        (1_000_000, "MB", "kB"),
        (1_000, "kB", "B"),
    ):
        if size >= divisor:
            whole, remainder = divmod(size, divisor)
            smaller = remainder // (divisor // 1_000)
            return f"{whole} {unit} {smaller} {smaller_unit}" if smaller else f"{whole} {unit}"
    return f"{size} B"


def estimate_copy_time(copied: int, total: int, elapsed: float) -> str:
    if copied >= total:
        return "0 s"
    if copied == 0 or elapsed < 1:
        return "obliczanie…"
    seconds = ceil((total - copied) * elapsed / copied)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    if hours:
        return f"{hours} godz. {minutes} min"
    if minutes:
        return f"{minutes} min {seconds} s"
    return f"{seconds} s"


def build_import_view(window: Gtk.Window, path: Path) -> tuple[Gtk.Stack, Callable[[set[str]], None]]:
    view = Gtk.Stack()
    overview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    add = Gtk.Button(label="Dodaj", halign=Gtk.Align.START, margin_top=16, margin_start=16)
    overview.append(add)
    overview.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL, margin_top=12))
    flows_view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    overview.append(flows_view)
    view.add_named(overview, "overview")
    available_ids: set[str] = set()
    flow_rows: list[tuple[Gtk.ListBoxRow, str, str]] = []

    form = Gtk.Box(
        orientation=Gtk.Orientation.VERTICAL,
        spacing=10,
        margin_top=16,
        margin_start=16,
        margin_end=16,
    )
    name = Gtk.Entry()
    label = Gtk.Label(label="Nazwa (wymagana)", xalign=0, mnemonic_widget=name)
    form.append(label)
    form.append(name)
    form.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    form.append(Gtk.Label(label="Źródło danych (wymagane)", xalign=0))
    source_picker, load_sources, highlight_sources = build_import_device_picker(
        "Zmień źródło", "Brak zapisanych źródeł danych.", lambda identifier: select_source(identifier)
    )
    form.append(source_picker)
    folder_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    folder_fields.append(Gtk.Label(label="Katalog źródłowy (wymagany)", xalign=0))
    folder_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
    folder_fields.append(folder_label)
    choose_folder = Gtk.Button(label="Wybierz katalog", halign=Gtk.Align.START)
    folder_fields.append(choose_folder)
    extension_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    extension_fields.append(Gtk.Label(label="Rozszerzenia plików do importu", xalign=0))
    extension_status = Gtk.Label(xalign=0, wrap=True)
    extension_fields.append(extension_status)
    extension_choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    extension_fields.append(extension_choices)
    folder_fields.append(extension_fields)
    date_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    use_start_date = Gtk.CheckButton(label="Ustaw datę początkową (opcjonalnie)")
    date_fields.append(use_start_date)
    date_picker = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    calendar = Gtk.Calendar(halign=Gtk.Align.START)
    date_picker.append(calendar)
    time_fields = Gtk.Box(spacing=8)
    hours = Gtk.SpinButton.new_with_range(0, 23, 1)
    minutes = Gtk.SpinButton.new_with_range(0, 59, 1)
    seconds = Gtk.SpinButton.new_with_range(0, 59, 1)
    for caption, field in (("Godzina", hours), ("Minuta", minutes), ("Sekunda", seconds)):
        field.set_numeric(True)
        time_fields.append(Gtk.Label(label=caption, mnemonic_widget=field))
        time_fields.append(field)
    date_picker.append(time_fields)
    date_fields.append(date_picker)
    folder_fields.append(date_fields)
    form.append(folder_fields)

    staging_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, visible=False)
    staging_fields.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    staging_fields.append(Gtk.Label(label="Dysk lokalny (wymagany)", xalign=0))
    staging_picker, load_staging_disks, highlight_staging_disks = build_import_device_picker(
        "Zmień dysk", "Brak zapisanych dysków lokalnych.", lambda identifier: select_staging(identifier)
    )
    staging_fields.append(staging_picker)
    staging_folder_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
    staging_folder_fields.append(Gtk.Label(label="Katalog importu (wymagany)", xalign=0))
    staging_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
    staging_folder_fields.append(staging_label)
    choose_staging = Gtk.Button(label="Wybierz katalog importu", halign=Gtk.Align.START)
    staging_folder_fields.append(choose_staging)
    staging_fields.append(staging_folder_fields)
    form.append(staging_fields)

    error_label = Gtk.Label(xalign=0, wrap=True, visible=False)
    error_label.add_css_class("error")
    form.append(error_label)

    buttons = Gtk.Box(spacing=8)
    cancel = Gtk.Button(label="Anuluj")
    save = Gtk.Button(label="Zapisz", sensitive=False)
    save.add_css_class("suggested-action")
    buttons.append(cancel)
    buttons.append(save)
    form.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    form.append(buttons)
    form_view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    form_view.set_child(form)
    view.add_named(form_view, "form")

    source_device_id = ""
    source_directory = ""
    staging_device_id = ""
    staging_directory = ""
    editing_id = None
    ignored_extensions: set[str] = set()
    scan_id = 0

    def update_save() -> None:
        save.set_sensitive(bool(
            name.get_text().strip() and source_device_id and source_directory
            and staging_device_id and staging_directory
        ))

    def toggle_extension(check: Gtk.CheckButton, extension: str) -> None:
        if check.get_active():
            ignored_extensions.discard(extension)
        else:
            ignored_extensions.add(extension)

    def set_source_directory(directory: str, saved_exclusions: tuple[str, ...] = ()) -> None:
        nonlocal source_directory, scan_id
        if directory != source_directory:
            ignored_extensions.clear()
        ignored_extensions.update(saved_exclusions)
        source_directory = directory
        folder_label.set_text(directory or "Nie wybrano katalogu.")
        update_save()
        scan_id += 1
        current_scan = scan_id
        extension_fields.set_visible(bool(directory))
        date_fields.set_visible(bool(directory))
        staging_fields.set_visible(bool(directory))
        child = extension_choices.get_first_child()
        while child is not None:
            extension_choices.remove(child)
            child = extension_choices.get_first_child()
        if not directory:
            return

        extension_status.set_text("Wyszukiwanie rozszerzeń…")
        identifier = source_device_id

        def display_extensions(extensions: list[str] | None, error: str) -> None:
            if current_scan != scan_id:
                return
            available = sorted(ignored_extensions.union(extensions or []))
            if extensions is None:
                extension_status.set_text(f"Nie udało się odczytać rozszerzeń.\n{error}")
            elif not available:
                extension_status.set_text("Brak plików z rozszerzeniami.")
            else:
                extension_status.set_text("Odznacz rozszerzenia, które chcesz pominąć.")
            for extension in available:
                check = Gtk.CheckButton(label=f".{extension}", active=extension not in ignored_extensions)
                check.connect("toggled", toggle_extension, extension)
                extension_choices.append(check)

        load_in_background(lambda: source_extensions(identifier, directory), display_extensions)

    def select_source(identifier: str) -> None:
        nonlocal source_device_id
        source_device_id = identifier
        folder_fields.set_visible(bool(identifier))
        set_source_directory("")

    def set_staging_directory(directory: str) -> None:
        nonlocal staging_directory
        staging_directory = directory
        staging_label.set_text(directory or "Nie wybrano katalogu.")
        update_save()

    def select_staging(identifier: str) -> None:
        nonlocal staging_device_id
        staging_device_id = identifier
        staging_folder_fields.set_visible(bool(identifier))
        set_staging_directory("")

    def show_error(message: str) -> None:
        error_label.set_text(message)
        error_label.set_visible(True)

    def pick_folder(button: Gtk.Button, *, staging: bool = False) -> None:
        error_label.set_visible(False)
        if staging:
            identifier, directory = staging_device_id, staging_directory
            accept, title = set_staging_directory, "Wybierz katalog importu"
        else:
            identifier, directory = source_device_id, source_directory
            accept, title = set_source_directory, "Wybierz katalog źródłowy"

        if not staging and identifier.startswith("adb:"):
            choose_android_folder(
                window, identifier.removeprefix("adb:"), directory, accept
            )
            return

        def open_picker(mounts: list[str] | None, error: str) -> None:
            button.set_sensitive(True)
            selected = staging_device_id if staging else source_device_id
            if not form.get_mapped() or selected != identifier:
                return
            if mounts is None:
                show_error(error)
                return
            choose_local_folder(window, mounts, directory, accept, show_error, title=title)

        button.set_sensitive(False)
        load_in_background(lambda: device_mounts(identifier), open_picker)

    def confirm_removal(identifier: str, name: str) -> None:
        dialog = Gtk.AlertDialog(message=f"Usunąć flow „{name}” z konfiguracji?")
        dialog.set_buttons(["Anuluj", "Usuń"])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)

        def finish_removal(dialog: Gtk.AlertDialog, result: Gio.AsyncResult) -> None:
            try:
                choice = dialog.choose_finish(result)
            except GLib.Error:
                return
            if choice != 1:
                return
            try:
                remove_import_flow(path, identifier)
            except (OSError, ValueError) as error:
                Gtk.AlertDialog(message="Nie udało się usunąć flow", detail=str(error)).show(window)
                return
            refresh_flows()

        dialog.choose(window, None, finish_removal)

    def start_import(flow: dict) -> None:
        dialog = Gtk.Window(title=f"Import — {flow['name']}", transient_for=window, modal=True)
        dialog.set_default_size(420, -1)
        dialog.connect_after("realize", size_window_for_monitor, 0.6)
        dialog.set_deletable(False)
        content = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=12,
            margin_top=16, margin_bottom=16, margin_start=16, margin_end=16,
        )
        dialog.set_child(content)
        status = Gtk.Label(label="Walidacja urządzeń", xalign=0)
        content.append(status)
        spinner = Gtk.Spinner(spinning=True, halign=Gtk.Align.START)
        content.append(spinner)
        result = Gtk.Label(xalign=0, wrap=True, selectable=True, valign=Gtk.Align.START)
        result_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, max_content_height=360,
            propagate_natural_height=True, vexpand=True, visible=False,
        )
        result_scroll.set_child(result)
        content.append(result_scroll)
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel_requested = Event()
        cancel_import = Gtk.Button(label="Anuluj", visible=False)
        close = Gtk.Button(label="Zamknij", halign=Gtk.Align.END, sensitive=False)
        close.connect("clicked", lambda button: dialog.destroy())
        buttons.append(cancel_import)
        buttons.append(close)
        content.append(buttons)

        def request_cancel(button: Gtk.Button) -> None:
            cancel_requested.set()
            button.set_sensitive(False)
            status.set_text("Anulowanie po zakończeniu bieżącego pliku…")

        cancel_import.connect("clicked", request_cancel)

        def show_result(message: str) -> None:
            spinner.stop()
            spinner.set_visible(False)
            result.set_text(message)
            result_scroll.set_visible(True)
            close.set_sensitive(True)
            dialog.set_deletable(True)

        def finish_analysis(analysis: ImportAnalysis | None, error: str) -> None:
            status.set_text("Analiza plików")
            if analysis is None:
                show_result(f"Nie udało się przeprowadzić analizy.\n{error}")
                return

            total_bytes = analysis.total_bytes
            comparison_summary = []
            if analysis.moved_to_errors:
                comparison_summary.append(f"Przeniesiono do „errors” plików: {len(analysis.moved_to_errors)}")
                comparison_summary.extend(f"• {file}" for file in analysis.moved_to_errors)
            if analysis.comparison_errors:
                comparison_summary.append(f"Problemy przy przenoszeniu do „errors”: {len(analysis.comparison_errors)}")
                comparison_summary.extend(f"• {error}" for error in analysis.comparison_errors)

            summary = [
                f"Liczba plików: {analysis.file_count}",
                f"Łączny rozmiar: {format_size(total_bytes)}",
                f"Wolne miejsce: {format_size(analysis.free_bytes)}",
            ]
            if not analysis.files and not analysis.existing_copies:
                summary.append("Brak plików do importu.")
                show_result("\n".join(summary + comparison_summary))
                return
            missing = total_bytes - analysis.free_bytes
            if missing > 0:
                summary.append(f"Za mało miejsca na dysku. Brakuje {format_size(missing)}.")
                show_result("\n".join(summary + comparison_summary))
                return

            result_scroll.set_visible(True)
            copied_summary = "\n".join([
                f"Skopiowano {analysis.file_count} plików.",
                f"Łączny rozmiar: {format_size(total_bytes)}",
                *comparison_summary,
            ])

            def show_progress(count: int, copied: int, current: str) -> None:
                lines = [
                    f"{count} / {analysis.file_count} plików",
                    f"{format_size(copied)} / {format_size(total_bytes)}",
                ]
                if not cancel_requested.is_set():
                    remaining = estimate_copy_time(copied, total_bytes, monotonic() - copy_started)
                    lines.append(f"Szacowany czas do końca kopiowania: {remaining}")
                lines.append(current)
                result.set_text("\n".join(lines))

            def report_progress(count: int, copied: int, current: str) -> None:
                GLib.idle_add(show_progress, count, copied, current)

            def finish_metadata(review: MetadataReview | None, error: str) -> None:
                if review is None:
                    status.set_text("Import zakończony z błędem")
                    show_result(f"{copied_summary}\n\nNie udało się sprawdzić metadanych.\n{error}")
                    return

                summary = [copied_summary]
                if review.moved:
                    summary.append(f"Przeniesiono do „Do sprawdzenia” plików: {len(review.moved)}")
                    summary.extend(f"• {file}" for file in review.moved)
                if review.errors:
                    summary.append(f"Problemy podczas sprawdzania dat: {len(review.errors)}")
                    summary.extend(f"• {error}" for error in review.errors)
                if not review.moved and not review.errors:
                    summary.append("Wszystkie sprawdzone pliki mają poprawną datę w metadanych.")
                if review.errors or analysis.comparison_errors:
                    status.set_text("Import zakończony z błędem")
                    show_result("\n".join(summary))
                    return

                def finish_sync(_result: None, sync_error: str) -> None:
                    final_error = ""
                    if sync_error:
                        final_error = f"Nie udało się zsynchronizować dysku.\n{sync_error}"
                    else:
                        try:
                            update_import_cutoff(path, flow["id"], analysis.started_at)
                        except (OSError, ValueError) as error:
                            final_error = f"Nie udało się zapisać daty kolejnego importu.\n{error}"
                        else:
                            refresh_flows()

                    if final_error:
                        summary.append(final_error)
                    status.set_text("Import zakończony z błędem" if final_error else "Import zakończony")
                    show_result("\n".join(summary))

                status.set_text("Zapisywanie na dysk…")
                load_in_background(lambda: sync_import_destination(flow, analysis), finish_sync)

            def start_metadata_review() -> None:
                status.set_text("Sprawdzanie dat plików…")
                result.set_text(copied_summary)
                load_in_background(lambda: check_import_metadata(analysis), finish_metadata)

            def finish_copy(copied_files: int | None, error: str) -> None:
                cancel_import.set_visible(False)
                if copied_files is None:
                    status.set_text("Błąd importu")
                    show_result("\n".join([error, *comparison_summary]))
                    return
                if cancel_requested.is_set():
                    status.set_text("Import anulowany")
                    show_result("\n".join([
                        f"Skopiowano {copied_files} z {analysis.file_count} plików.",
                        *comparison_summary,
                    ]))
                    return
                start_metadata_review()

            if not analysis.files:
                start_metadata_review()
                return

            status.set_text("Kopiowanie plików…")
            cancel_import.set_visible(True)
            copy_started = monotonic()
            show_progress(0, 0, analysis.files[0].destination.name)
            load_in_background(lambda: copy_import(flow, analysis, report_progress, cancel_requested), finish_copy)

        def finish_validation(errors: list[str] | None, unexpected_error: str) -> None:
            if errors is None:
                show_result(f"Nie udało się przeprowadzić walidacji. {unexpected_error}")
            elif errors:
                show_result("\n".join(f"• {error}" for error in errors))
            else:
                status.set_text("Analiza plików…")
                load_in_background(lambda: analyze_import(flow), finish_analysis)

        dialog.present()
        load_in_background(lambda: validate_import(path, flow), finish_validation)

    def refresh_flows() -> None:
        flow_rows.clear()
        sections = list_sections(flows_view)
        try:
            flows = config_flows(read_config(path))
        except (OSError, ValueError) as error:
            sections.append(Gtk.Label(label=f"Nie udało się odczytać flow.\n{error}", xalign=0, wrap=True))
            return
        if not flows:
            sections.append(Gtk.Label(label="Brak zapisanych flow.", xalign=0))
            return

        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.add_css_class("boxed-list")
        for flow in flows:
            identifier = flow.get("id")
            name = flow["name"]
            row = Gtk.Box(
                spacing=12,
                margin_top=10, margin_bottom=10, margin_start=12, margin_end=12,
            )
            row.append(Gtk.Label(label=name, xalign=0, wrap=True, hexpand=True))
            import_button = Gtk.Button(label="Import", valign=Gtk.Align.CENTER)
            edit = Gtk.Button(label="Edytuj", valign=Gtk.Align.CENTER)
            remove = Gtk.Button(label="Usuń", valign=Gtk.Align.CENTER)
            if isinstance(identifier, str) and identifier:
                import_button.connect("clicked", lambda button, flow=flow: start_import(flow))
                edit.connect("clicked", lambda button, flow=flow: show_form(flow))
                remove.connect(
                    "clicked", lambda button, identifier=identifier, name=name: confirm_removal(identifier, name)
                )
            else:
                import_button.set_sensitive(False)
                edit.set_sensitive(False)
                remove.set_sensitive(False)
            row.append(import_button)
            row.append(edit)
            row.append(remove)
            item = Gtk.ListBoxRow(child=row, activatable=False)
            source_id = flow.get("sourceDeviceId", "")
            staging_id = flow.get("stagingDeviceId", "")
            flow_rows.append((item, source_id, staging_id))
            highlight_available(item, source_id in available_ids and staging_id in available_ids)
            rows.append(item)
        sections.append(rows)

    def update_availability(identifiers: set[str]) -> None:
        nonlocal available_ids
        available_ids = identifiers
        for row, source_id, staging_id in flow_rows:
            highlight_available(row, source_id in available_ids and staging_id in available_ids)
        highlight_sources(available_ids)
        highlight_staging_disks(available_ids)

    def show_form(existing: dict | None = None) -> None:
        nonlocal editing_id
        editing_id = existing["id"] if existing is not None else None
        name.set_text(existing["name"] if existing is not None else "")
        error_label.set_visible(False)
        use_start_date.set_active(False)
        calendar.select_day(GLib.DateTime.new_now_local())
        for field in (hours, minutes, seconds):
            field.set_value(0)
        try:
            devices = config_devices(read_config(path))
        except (OSError, ValueError) as error:
            devices = []
            show_error(f"Nie udało się odczytać urządzeń.\n{error}")
        sources = [device for device in devices if device.get("type") == "source"]
        load_sources(sources, existing.get("sourceDeviceId", "") if existing else "")
        saved_staging_id = existing["stagingDeviceId"] if existing is not None else ""
        load_staging_disks([
            device for device in devices
            if device.get("type") == "staging" and device["id"].startswith("disk:")
        ], saved_staging_id)
        if existing is not None:
            if source_device_id:
                saved_exclusions = tuple(existing.get("ignoredExtensions") or ())
                set_source_directory(existing.get("sourceDirectory") or "", saved_exclusions)
            if staging_device_id:
                set_staging_directory(existing["stagingDirectory"])
            if existing.get("startDate"):
                try:
                    start = datetime.fromisoformat(existing["startDate"])
                except (TypeError, ValueError):
                    show_error("Nie udało się odczytać zapisanej daty początkowej.")
                else:
                    calendar.select_day(GLib.DateTime.new_local(start.year, start.month, start.day, 12, 0, 0))
                    hours.set_value(start.hour)
                    minutes.set_value(start.minute)
                    seconds.set_value(start.second)
                    use_start_date.set_active(True)
        view.set_visible_child_name("form")
        name.grab_focus()

    def save_flow(button: Gtk.Button) -> None:
        start_date = None
        if use_start_date.get_active():
            day = calendar.get_date()
            for field in (hours, minutes, seconds):
                field.update()
            start_date = datetime(
                day.get_year(), day.get_month(), day.get_day_of_month(),
                hours.get_value_as_int(), minutes.get_value_as_int(), seconds.get_value_as_int(),
            )
        flow = ImportFlow(
            id=editing_id if editing_id is not None else str(uuid4()), name=name.get_text(),
            source_device_id=source_device_id, source_directory=source_directory,
            staging_device_id=staging_device_id, staging_directory=staging_directory,
            ignored_extensions=tuple(ignored_extensions),
            start_date=start_date,
        )
        try:
            save_import_flow(path, flow, editing=editing_id is not None)
        except (OSError, ValueError) as error:
            show_error(f"Nie udało się zapisać flow.\n{error}")
            return
        refresh_flows()
        view.set_visible_child_name("overview")

    add.connect("clicked", lambda button: show_form())
    name.connect("changed", lambda entry: update_save())
    choose_folder.connect("clicked", pick_folder)
    choose_staging.connect("clicked", lambda button: pick_folder(button, staging=True))
    use_start_date.connect("toggled", lambda button: date_picker.set_visible(button.get_active()))
    cancel.connect("clicked", lambda button: view.set_visible_child_name("overview"))
    save.connect("clicked", save_flow)
    refresh_flows()
    return view, update_availability
