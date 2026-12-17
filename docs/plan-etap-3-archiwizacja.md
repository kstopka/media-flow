# Media Flow — etap 3. Archiwizacja

## Cel

Aplikacja kopiuje pliki z wybranego katalogu na dysku lokalnym na jeden lub dwa dyski archiwalne. Każdy dysk ma własny katalog docelowy i jest obsługiwany niezależnie.

Ścieżki są obliczane względem wybranych katalogów głównych. Przykładowo plik `Zdjęcia/Drugi/Zdj1.jpg` trafia z katalogu `Zdjęcia` do katalogu archiwum jako `Dane/Drugi/Zdj1.jpg`. Zachowujemy oryginalną nazwę i strukturę podkatalogów.

## Zaimplementowane kroki

- [x] Uruchomienie przyciskiem **Sprawdź** w zakładce **Archiwum**.
- [x] Walidacja dysków, dostępności katalogów i uprawnień.
- [x] Osobna analiza każdego dostępnego dysku archiwalnego.
- [x] Porównanie istniejących plików według ścieżki względnej i rozmiaru w bajtach. Zgodne kopie są pomijane.
- [x] Obliczenie liczby plików do skopiowania, ich rozmiaru i dostępnego miejsca na każdym dysku.
- [x] Po potwierdzeniu dostępności miejsca przeniesienie rozbieżnych kopii do głównego katalogu `errors` na danym dysku, z zachowaniem struktury względnej. Przy kolizji nazwy dodawany jest numer.
- [x] Na początku kolejnej analizy usunięcie pustych podkatalogów `errors` i samego katalogu, jeżeli jest pusty.
- [x] Podsumowanie analizy z liczbą plików, wolnym miejscem, konfliktami i informacjami o niedostępnych dyskach.

## TODO — pełny przebieg archiwizacji

- [ ] Aktywować przycisk **Archiwizuj**. Pełny przebieg rozpoczyna się od walidacji i ponownej analizy.
- [ ] Kopiować brakujące pliki według osobnej listy dla każdego dysku, obsługując dyski po kolei.
- [ ] Tworzyć brakujące katalogi i zachowywać strukturę względną, nazwy, zawartość, osadzone metadane oraz `mtime` plików. Pliki źródłowe pozostają na dysku lokalnym.
- [ ] Weryfikować rozmiar każdej ukończonej kopii co do bajta. Błąd na jednym dysku nie blokuje archiwizacji na drugim.
- [ ] Pokazywać aktualny dysk i plik, liczbę ukończonych kopii, rozmiar oraz szacowany czas pozostały do końca kopiowania.
- [ ] Dodać przycisk **Anuluj**, który zatrzymuje przebieg po dokończeniu bieżącego pliku.
- [ ] Synchronizować zmiany na każdym użytym dysku przez `sync -f` i pokazywać końcowe podsumowanie.

Przycisk **Sprawdź** nadal służy wyłącznie do walidacji i analizy. Archiwizacja obejmuje wszystkie zwykłe pliki w wybranym drzewie katalogów, bez progu daty i filtrowania rozszerzeń.

## TODO — odbiór na rzeczywistym sprzęcie

- [ ] Sprawdzić kopiowanie na dwa dyski oraz utworzenie brakujących podkatalogów.
- [ ] Porównać rozmiary, metadane i `mtime` kopii ze źródłem.
- [ ] Powtórzyć archiwizację i potwierdzić pomijanie zgodnych kopii.
- [ ] Sprawdzić konflikt rozmiaru, zachowanie starej kopii w `errors` oraz czyszczenie katalogu w kolejnym przebiegu.
- [ ] Sprawdzić działanie przy braku miejsca albo odłączeniu jednego dysku.
- [ ] Sprawdzić anulowanie w trakcie kopiowania dużego filmu, ponowienie archiwizacji i czas końcowej synchronizacji.
