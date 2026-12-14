# Media Flow — etap 1. Import z Androida przez ADB

## Cel i kolejność prac

Media Flow będzie programem terminalowym w Pythonie 3 na Linuksa, korzystającym z ADB i ExifTool. Prace dzielimy na **import → organizację → archiwizację na dwa dyski**. Każdy etap kończy się testem na rzeczywistym sprzęcie. Ten plan obejmuje import. Do wymagań organizacji wrócimy po zaakceptowaniu jego działania na telefonie.

## Inicjalizacja urządzenia

- Polecenie `init` wyświetla podłączone i autoryzowane urządzenia ADB. Gdy dostępne jest jedno, wybiera je automatycznie. Przy kilku użytkownik wybiera pozycję z listy. Program zapisuje identyfikator zgłoszony przez ADB i używa go również przy kolejnych połączeniach.
- Użytkownik podaje jedną lub więcej bezwzględnych ścieżek źródłowych na telefonie, listę rozszerzeń oraz datę początkową `YYYY-MM-DD`. Program sprawdza czytelność katalogów i zapisuje ustawienia w jednym lokalnym pliku JSON. Porównuje rozszerzenia bez względu na wielkość liter.
- Konfiguracja zawiera wspólny lokalny katalog roboczy oraz osobne ustawienia dla każdego urządzenia, w tym strefę czasu domyślnie `Europe/Warsaw` i znacznik ostatniego udanego importu. Ponowne `init` dla tego samego identyfikatora pozostawia istniejący wpis na miejscu i wyświetla komunikat.

## Import

- Po podłączeniu telefonu użytkownik wywołuje `import`. Program sprawdza urządzenia z konfiguracji i przetwarza gotowe źródła po kolei. Zgłasza urządzenia niedostępne, nieautoryzowane lub z nieczytelnym katalogiem. Każde polecenie ADB wskazuje konkretny identyfikator urządzenia.
- Program przegląda katalogi rekurencyjnie. Dla zdjęć bierze `EXIF:DateTimeOriginal` w strefie urządzenia. Dla MP4 i MOV odczytuje `QuickTime:CreateDate` z `QuickTimeUTC=1` w procesie ExifTool ustawionym na UTC. Przy braku poprawnej daty osadzonej używa `mtime`, czyli czasu ostatniej modyfikacji pliku na telefonie.
- Pierwszy import obejmuje pliki od północy daty początkowej w strefie urządzenia. Następne używają zapisanego znacznika z dokładnością do sekundy, **włącznie z tą sekundą**. Po pełnym sukcesie urządzenia program atomowo zapisuje datę najnowszego pliku opublikowanego w tym przebiegu. Pusty albo niepełny import pozostawia znacznik bez zmian. Materiał dodany później z datą starszą od znacznika wymaga ręcznego cofnięcia progu.
- Ponieważ datę osadzoną trzeba odczytać z zawartości pliku, ADB przesyła kandydatów do lokalnego obszaru roboczego. Program odrzuca pliki sprzed progu podczas skanowania i wykorzystuje gotowe kopie zakwalifikowanych plików do publikacji. Po skanowaniu pokazuje liczbę nowych plików i tworzy katalog importu urządzenia tylko wtedy, gdy jest co zapisać.
- W katalogu urządzenia program zachowuje ścieżkę źródłową od katalogu głównego telefonu i oryginalną nazwę. Dzięki temu różne katalogi źródłowe mogą zawierać pliki o tej samej nazwie. Istniejący zwykły plik pomija według ścieżki. Katalog lub dowiązanie blokujące zapis zgłasza jako konflikt. Każdą ukończoną kopię publikuje atomowo na tym samym systemie plików bez nadpisywania. Pliki źródłowe pozostają na telefonie.

## Odbiór etapu na telefonie

- Zarejestrować autoryzowany telefon przez USB, wskazać dwa katalogi i sprawdzić, czy ponowne podłączenie pozwala rozpoznać ten sam wpis konfiguracji.
- Sprawdzić zdjęcia z EXIF, film MP4 lub MOV, plik z datą ustaloną przez `mtime`, plik z wykluczonym rozszerzeniem oraz pliki sprzed progu i dokładnie na progu. Porównać liczbę zgłoszoną przed publikacją z zawartością katalogu urządzenia.
- Powtórzyć import, a następnie dodać plik o tym samym czasie co zapisany znacznik. Gotowe kopie mają zostać pominięte, a nowy plik zapisany. Dwa pliki o tej samej nazwie z różnych katalogów mają zachować osobne ścieżki.
- Odłączyć telefon podczas transferu i ponowić import po podłączeniu. Sprawdzić, czy pod ostateczną nazwą nie pojawiła się niepełna kopia, znacznik pozostał na miejscu po błędzie, a ponowienie uzupełniło brakujące pliki.
