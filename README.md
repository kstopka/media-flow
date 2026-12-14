# Media Flow

Media Flow to projekt prostego programu do przenoszenia zdjęć, filmów i innych wybranych plików z urządzeń na dysk lokalny, organizowania lokalnych kopii i tworzenia archiwum na dwóch dyskach. Oryginały pozostają na urządzeniu, a archiwizację uruchamia się ręcznie.

## Status projektu

Okno otwiera się w zakładce **Główna**, która pokazuje zapisane źródła danych i dyski archiwalne. Przycisk **Edytuj** otwiera zapisane ustawienia w tym samym formularzu co inicjalizacja. Przycisk **Usuń** usuwa wpis z konfiguracji po potwierdzeniu. Zakładka **Inicjalizacja** wyświetla wykryte dyski, karty SD i telefony ADB, które jeszcze nie są zapisane. Zakładka **Config** zawiera podgląd pliku `config.json`.

Kliknięcie urządzenia otwiera formularz. Możesz nadać mu własną nazwę. Wybór rodzaju (**Źródło danych** lub **Dysk archiwalny**) jest wymagany. Zapis źródła wymaga wskazania katalogu na zamontowanym dysku lub na telefonie połączonym przez ADB. Przeglądarka ADB pokazuje również pliki jako podgląd zawartości. Wybrany katalog zapisuje się w polu `sourceDirectory`. Dla źródła możesz też ustawić opcjonalną datę początkową. Zapis dodaje lub aktualizuje wpis w tablicy `devices`. Pusta nazwa przyjmuje nazwę domyślną. Dysk archiwalny i źródło bez wybranej daty mają w konfiguracji datę `null`.

Ustawienia są zapisywane w `~/.config/media-flow/config.json`.

Po wskazaniu katalogu źródłowego formularz pokazuje rozszerzenia znalezione w nim i w podkatalogach. Domyślnie wszystkie są zaznaczone. Przy zapisie urządzenia odznaczone rozszerzenia trafiają do `ignoredExtensions` jako lista napisów bez kropki, np. `["png", "tmp"]`.

Program używa systemowego Pythona 3 z PyGObject i GTK 4.10 lub nowszym (pakiety `python3-gi` oraz `gir1.2-gtk-4.0` w Ubuntu). Aby otworzyć okno, uruchom polecenie w katalogu projektu.

```sh
./media-flow
```

Z innego katalogu można uruchomić plik `media-flow` przez jego pełną ścieżkę. Plik uruchamiający i katalog `media_flow/` muszą znajdować się obok siebie.

## Układ kodu

- [`media_flow/app.py`](media_flow/app.py) uruchamia aplikację, a [`media_flow/config.py`](media_flow/config.py) obsługuje jej konfigurację.
- [`media_flow/devices/`](media_flow/devices/) zawiera wykrywanie urządzeń, dostęp do katalogów i skanowanie rozszerzeń.
- [`media_flow/ui/`](media_flow/ui/) zawiera okno, zakładki oraz współdzielone elementy, takie jak lista i formularz urządzeń.

## Możliwy wariant instalacji jako paczka Pythona

W przyszłości można dodać `pyproject.toml` z konfiguracją pakowania, listą bibliotek Pythona i definicją polecenia `media-flow`. W tym wariancie jednorazowe `python -m pip install .` z katalogu repozytorium zainstaluje aplikację i jej biblioteki w wybranym środowisku Pythona. Z aktywnego środowiska polecenie `media-flow` otworzy okno z dowolnego katalogu.

Uruchamianie ikoną z menu Linuksa można dodać przez wpis `.desktop` wskazujący zainstalowane polecenie.

## Plan rozwoju

Pierwszym etapem po prototypie okna będzie ręcznie uruchamiany import z Androida przez ADB. Po sprawdzeniu importu na rzeczywistym telefonie wrócimy do zakresu organizacji. Archiwizację doprecyzujemy po odbiorze organizacji.

| Etap | Zakres | Odbiór na sprzęcie |
| --- | --- | --- |
| 1. Import | Rejestracja urządzenia i kopiowanie wybranych plików do jego katalogu roboczego. | Autoryzowany telefon z Androidem podłączony przez USB. |
| 2. Organizacja | Układanie lokalnych kopii w katalogach według daty. | Pliki zaimportowane z telefonu i rzeczywisty dysk lokalny. |
| 3. Archiwizacja | Ręczne kopiowanie brakujących plików ze wskazanego katalogu na dwa dyski archiwalne. | Oba dyski archiwalne, w tym scenariusz z niedostępnym montowaniem. |

## Technologia

- **Python 3, PyGObject i GTK 4 na Linuksie** w prototypie okna.
- **JSON** jako format pliku ustawień.
- **lsblk i ADB** do wykrywania nośników i telefonów. **ExifTool** planowany na etap importu z Androida.

## Dokumentacja

- [Plan etapu 1 i scenariusze odbioru](docs/plan-etap-1-import.md) powstał przed decyzją o interfejsie okienkowym.
