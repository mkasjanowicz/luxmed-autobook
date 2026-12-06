# Weryfikacja wydania

Data: **2026-12-06** (przebudowa panelu). Python 3.12, Node 24 (CI: Node 22), Playwright 1.62.0, Chromium 151, WebKit 26.5.

Wszystkie testy korzystają z adaptera demonstracyjnego, tymczasowych baz i syntetycznych danych oznaczonych „(DEMO)”. Żaden test nie kontaktuje się z LUX MED i nie rezerwuje prawdziwej wizyty.

## Testy backendu

```bash
python -m unittest discover -s tests -v
```

**101 testów, wynik: OK.**

| Zestaw | Liczba | Istotne scenariusze |
| --- | ---: | --- |
| Adapter LUX MED | 29 | Login i bootstrap, MFA bez zgadywania, odświeżanie, separacja sesji, katalog teleporad, pobranie kolejnych dni, wycena i limity, skierowania, błędy zatwierdzenia, Retry-After, historia wizyt. |
| Harmonogram | 13 | Przedziały godzin, dni tygodnia, daty wykluczone, lokalna strefa, zmiana czasu, minimalne wyprzedzenie, ceny, tryb wizyty, walidacja polityki. |
| Silnik | 21 | Automatyczny/ręczny zapis, jedna rezerwacja przy równoległych żądaniach, nieznany wynik, odtworzenie po przerwaniu, weryfikacja, konflikty, zmiana pacjenta, pomijanie odrzuconych kandydatów, wspólny cooldown. |
| API i bezpieczeństwo | 22 | Konfiguracja właściciela, hasła i sesje, CSRF/origin/Host, szyfrowanie, limity, brak ujawniania sekretów, izolacja kont, blokada drugiej instancji, HTTPS. |
| SSO | 6 | OIDC, nagłówek zaufanego proxy, powiązanie tożsamości, ochrona przed zablokowaniem właściciela. |
| Kalendarz | 3 | Pliki ICS i subskrypcja. |
| PWA i cache | 7 | Nagłówki i znacznik wersji `sw.js`; worker nie obsługuje `/api/` ani `/calendar/`; precache obejmuje wszystkie moduły i tylko istniejące pliki; brak skryptów i stylów inline; manifest; nagłówki cache; przeglądarka przechowuje tylko preferencje. |

## Testy jednostkowe panelu

```bash
for f in $(find app/static/js -name '*.js') app/static/sw.js app/static/sso-done.js; do node --check "$f"; done
node --test tests/js/*.test.mjs
```

**20 testów, wynik: OK.** Escapowanie w szablonach, polskie liczby mnogie, pokrycie kluczy tłumaczeń, dni w strefie Europe/Warsaw przy zmianie czasu, router, walidacja reguł zgodna z limitami serwera, payload API, nazwa sugerowana, odtworzenie szkicu z reguły, kalendarz pokrycia, rytm sprawdzeń, kolejność spraw do uwagi i licznik na ikonie, grupowanie wizyt, zdania o skanach i ton zdarzeń.

## Przeglądarka — przepływy end-to-end

```bash
python scripts/ui_smoke.py --engine chromium
python scripts/ui_smoke.py --engine webkit
```

Rzeczywisty serwer FastAPI na losowym porcie, adapter demonstracyjny, API bez mocków. Wszystkie żądania poza lokalny serwer są blokowane i raportowane.

- Pierwsza konfiguracja właściciela, skrót klawiszowy N.
- Edytor: wybór usługi i miasta, dwie placówki, drugi przedział godzin, wykluczony dzień, tryb „tylko pokazuj terminy”, nazwa.
- Wyszukiwanie teleporady z nazwą sugerowaną.
- Ręczna rezerwacja przez arkusz potwierdzenia; wyszukiwanie oznaczone jako zakończone.
- Wstrzymanie z menu listy i wznowienie ze szczegółów.
- Ochrona niezapisanych zmian i zapis edycji.
- Zmiana motywu; w pamięci przeglądarki tylko preferencje.
- 390×844: pasek zakładek, sekcje ustawień, pełnoekranowy arkusz wyboru, brak poziomego przewijania.
- Wylogowanie i ponowne logowanie z zachowaniem historii.

**Wynik: Chromium i WebKit — wszystkie przepływy przeszły; brak błędów JavaScript, błędów konsoli/CSP i zewnętrznych żądań.**

## Matryca zrzutów

```bash
python scripts/ui_matrix.py --output ui-matrix --engines chromium
# WebKit w obrazie mcr.microsoft.com/playwright/python:v1.62.0-noble — polecenie w nagłówku skryptu
```

Rozdzielczości: 320×568, 375×667, 390×844, 402×874, 440×956, 768×1024, 1024×768, 1440×900, 1920×1080. Motyw jasny i ciemny. Ekrany telefonów i tabletów z emulacją dotyku i skalą 2×.

Stany: pierwsza konfiguracja, puste konto, logowanie, ładowanie (wstrzymane `/api/dashboard`), dane (przegląd, lista i szczegóły wyszukiwania, wyniki, arkusz rezerwacji, edytor, sekcja „Kiedy”, arkusz wyboru, wizyty, potwierdzona rezerwacja, historia, ustawienia, wygląd), offline, błąd startu (503), konto niepołączone.

Każdy zrzut jest sprawdzany pod kątem poziomego przewijania, celów dotykowych mniejszych niż 44×44 px (przyciski dni tygodnia na najwęższych telefonach: min. 24 px szerokości, WCAG 2.5.8) i błędów skryptów.

**Wynik: Chromium 424 zrzuty i WebKit 424 zrzuty — 0 przepełnień, 0 za małych celów, 0 błędów stron, 0 zablokowanych żądań.**

Wybrane zrzuty: [`docs/screenshots/`](screenshots/).

## Service worker i tryb offline

Sprawdzone w Chromium na serwerze demonstracyjnym: rejestracja z zakresem `/`, 43 pliki powłoki w cache i żadnego adresu `/api/`; po odcięciu sieci start pokazuje ekran „Brak połączenia”, a po przywróceniu sieci panel wczytuje się sam. Każde wdrożenie zmienia znacznik workera, więc otwarte panele dostają komunikat o nowej wersji.

## Przegląd projektu

Detektor Impeccable (`impeccable detect app/static`, bez katalogu `vendor/`) nie zgłasza wzorców niedozwolonych; zostają wyłącznie wskazówki o kilku celowych wartościach spoza skali (16 px w polach formularzy przeciw powiększaniu w iOS, elementy mapy). Niezależny przegląd końcowy zakończył się werdyktem „ship” dla zgłoszonych poprawek.

## Pozostałe kontrole

- `python -m compileall -q app scripts` — poprawna składnia Pythona.
- Generator konfiguracji — losowe sekrety, plik z prawami 0600, odmowa nadpisania istniejącego pliku.
- SQLite Online Backup — obejmuje zatwierdzone dane WAL; odczyt i `PRAGMA integrity_check` poprawne.
- Tryby live/demo — oddzielna baza i ciasteczka; próba współdzielenia bazy między trybami jest odrzucana.

## Czego te testy nie potwierdzają

Nie użyto rzeczywistego konta pacjenta i nie przeprowadzono prawdziwej rezerwacji LUX MED. Zgodność bieżącego API, sesji danego konta, wymagań MFA, mobilnego tokenu i formatu danych trzeba zweryfikować podczas pierwszego podłączenia.

WebKit uruchomiono w obrazie Playwright (Linux), nie na fizycznym iPhonie ani w Safari na macOS. Linuxowy WebKit pokazuje w polach godzin sekundy, których iOS nie wyświetla; natywne wybieraki daty i godziny na urządzeniach nie były testowane. Instalację na ekranie początkowym iOS i Androida trzeba sprawdzić na urządzeniu przez HTTPS.
