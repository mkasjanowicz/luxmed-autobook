<p align="center">
  <img src="app/static/icons/mark.svg" width="84" alt="Logo AutoBook: niebieski kalendarz, turkusowy krzyż i znacznik potwierdzenia">
</p>

# Luxmed AutoBook

Prywatny panel na własnym serwerze, który pilnuje terminów LUX MED i może zarezerwować **jedną** wizytę pasującą do Twoich dni, godzin, placówek i lekarzy. Otwierasz go rano i od razu widzisz najbliższą wizytę, które wyszukiwania właśnie sprawdzają terminy i czy coś wymaga Twojej decyzji.

**Wersja 0.2.0 · Python 3.12+ · FastAPI · SQLite · Docker Compose · MIT**

[English](docs/README.en.md) · [Wdrożenie](docs/DEPLOYMENT.md) · [Architektura](docs/ARCHITECTURE.md) · [Integracja LUX MED](docs/LUXMED_API.md) · [Bezpieczeństwo](SECURITY.md) · [Wygląd panelu](DESIGN.md)

<p align="center">
  <img src="docs/screenshots/desktop-overview-light.png" width="760" alt="Przegląd na komputerze: najbliższa wizyta, wyszukiwania w toku i ostatnie zdarzenia. Dane oznaczone DEMO.">
  &nbsp;
  <img src="docs/screenshots/phone-overview-light.png" width="210" alt="Ten sam przegląd na telefonie, z dolnym paskiem zakładek.">
</p>

To niezależny projekt. Nie jest aplikacją LUX MED ani oficjalnie wspieranym klientem. Adapter korzysta z niepublicznego kontraktu API odtworzonego na podstawie istniejących projektów open source. Panel, tryb demonstracyjny i testy działają bez konta pacjenta. Zgodność z konkretnym kontem i bieżącym portalem trzeba sprawdzić na własnej instancji. Nie deklarujemy udanej rezerwacji na rzeczywistym koncie.

Zrzuty powyżej pochodzą z trybu demonstracyjnego. Nazwiska, placówki i terminy są wymyślone i oznaczone „(DEMO)”.

## Co robi

Jedna instalacja ma jednego właściciela panelu i jedno podłączone konto pacjenta. Dla tego konta możesz prowadzić wiele wyszukiwań naraz. Każde wyszukiwanie rezerwuje najwyżej jedną wizytę i po potwierdzeniu przestaje szukać dalej.

| | |
| --- | --- |
| **Panel** | Przegląd, wyszukiwania, wizyty, historia i ustawienia. Na komputerze pasek boczny, na telefonie dolne zakładki. Motyw jasny, ciemny i systemowy. Da się go zainstalować na ekranie początkowym. |
| **Dostęp** | Jednorazowy token przy pierwszym uruchomieniu, własne hasło panelu, sesje, zmiana hasła. Osobno: logowanie OIDC albo nagłówek z zaufanego reverse proxy. |
| **Konto LUX MED** | Oddzielne od hasła panelu. Logowanie, odnawianie obsługiwanej sesji albo import własnego tokenu. Hasło pacjenta jest szyfrowane na serwerze i nie wraca do przeglądarki. |
| **Czego szuka** | Usługa z katalogu konta: wizyta w placówce, teleporada albo wideokonsultacja, jeśli portal tak ją oznacza. Miasto, wybrane placówki i lekarze, zakres dat, kilka okien dni i godzin, wykluczone daty, minimalne wyprzedzenie. |
| **Rezerwacja** | Albo automatycznie, albo tylko pokazuje terminy i czekasz na Twoje potwierdzenie. Przed zapisem sprawdza aktualną cenę. Domyślnie przyjmuje wyłącznie wizyty bez dopłaty. |
| **Po zapisie** | Potwierdzona wizyta, próba wymagająca sprawdzenia, dziennik zdarzeń, plik `.ics` i link do kalendarza. Wizyty nie da się stąd odwołać. |

Interfejs jest po polsku, działa bez CDN i bez budowania frontendu. Wyszukiwanie i rezerwacja dzieją się na serwerze, także gdy telefon jest offline.

## Uruchomienie

Potrzebny jest Docker z `docker compose` oraz Python 3 do jednorazowego wygenerowania konfiguracji. W katalogu projektu:

```bash
python3 scripts/init_env.py
docker compose up -d --build
```

Otwórz **http://localhost:8000**. Skrypt wypisze token instalacyjny. Wpisz go przy pierwszym uruchomieniu i ustaw własny login oraz hasło panelu. Ten sam token jest w prywatnym pliku `.env` jako `APP_SETUP_TOKEN`. Pliku `.env` nie commituj i nie wklejaj do zgłoszeń.

Potem:

1. W **Ustawieniach** połącz konto LUX MED. To inne dane niż login do panelu.
2. Utwórz wyszukiwanie i wybierz usługę z pobranego katalogu.
3. Ustal formę wizyty, daty i godziny. Dwa okna mogą znaczyć na przykład poniedziałek–czwartek 17:00–20:00 oraz piątek 12:00–16:00.
4. Zostaw warunek „tylko bez dopłat” albo, jeśli zgadzasz się na wizytę odpłatną, ustaw maksymalną kwotę.
5. Zapisz wyszukiwanie z automatyczną rezerwacją albo w trybie „tylko pokazuj terminy”.

Domyślnie jedno wyszukiwanie jest sprawdzane co 5 minut, a kolejne sprawdzenie tego samego konta nie ruszy częściej niż co 2 minuty, także po kliknięciu „Sprawdź”. Przy kilku wyszukiwaniach odstęp bywa dłuższy. To ustawienia tej aplikacji, nie limity ogłoszone przez LUX MED.

Compose publikuje port tylko na `127.0.0.1`. Na zdalny serwer najprościej wejść tunelem:

```bash
ssh -L 8000:127.0.0.1:8000 użytkownik@serwer
```

i otworzyć `http://localhost:8000`. Stały adres HTTPS opisuje [instrukcja wdrożenia](docs/DEPLOYMENT.md): `APP_URL` musi być dokładnym adresem z przeglądarki, a `APP_COOKIE_SECURE=true`.

### Tryb demonstracyjny

```bash
python3 scripts/init_env.py
docker compose -f compose.demo.yaml up -d --build
```

Jeśli `.env` już istnieje, pomiń pierwsze polecenie. Demo jest pod **http://localhost:8001**, ma osobną bazę i baner w panelu. Symuluje katalog, terminy i wynik rezerwacji. Nie łączy się z LUX MED i nie zapisuje prawdziwej wizyty. Konto demonstracyjne podłącza się samo przy starcie. Po rozłączeniu w ustawieniach łączysz je ponownie dowolnymi niepustymi danymi, bez prawdziwego hasła. Konto właściciela panelu zakładasz tak samo jak w trybie rzeczywistym.

## Zanim podłączysz prawdziwe konto

Godziny są w strefie **Europe/Warsaw**, także przy zmianie czasu. Liczy się **godzina rozpoczęcia** wizyty: okno `17:00–20:00` przyjmuje start od 17:00 włącznie i odrzuca start o 20:00. Wizyta z 19:50 może skończyć się później. Zakres dat obejmuje oba końce. Każde okno ma własne dni tygodnia. Przedział przez północ rozpisz na dwa okna. Możesz wykluczyć konkretne daty, na przykład urlop, i ustawić minimalne wyprzedzenie.

Teleporada i wideokonsultacja są osobnymi usługami z katalogu. Aplikacja nie zamienia wizyty w placówce na rozmowę zdalną. Ścieżka telefoniczna używa numeru z profilu pacjenta i **tego numeru nie zmienia**. Sprawdź go w portalu, zanim włączysz takie wyszukiwanie.

Znaleziony termin nie jest jeszcze wizytą. Program zapisuje próbę, sprawdza warunki, blokuje termin zgodnie z mechanizmem API, odczytuje aktualną wycenę i dopiero wtedy zatwierdza.

- **Potwierdzona.** API zwróciło potwierdzenie i identyfikator. To wyszukiwanie nie rezerwuje kolejnych terminów.
- **Niedostępny albo odrzucony.** Zostaje komunikat. Próba nie jest oznaczana jako udana.
- **Wymaga weryfikacji.** Zatwierdzenie wyszło, ale odpowiedź jest niejednoznaczna, na przykład po timeout. Dalsze rezerwacje na tym koncie stoją, dopóki wynik nie zostanie wyjaśniony. Przycisk weryfikacji tylko odczytuje listę wizyt i nie wysyła zatwierdzenia drugi raz.

Jeśli weryfikacja nadal nic nie rozstrzygnie, sprawdź wizyty w oficjalnym portalu. Dopiero gdy wizyty tam nie ma, możesz oznaczyć próbę jako niezarezerwowaną. Wyszukiwanie zostaje wtedy wstrzymane, aż sam je wznowisz.

Cena bywa nieznana na liście terminów, bo w tym API wiążąca wycena pojawia się przy blokowaniu terminu. „Tylko bez dopłat” wymaga kwoty równej zero. To nie jest osobne potwierdzenie zakresu abonamentu. Wizyta odpłatna wymaga wpisanego limitu. Program nie pobiera płatności, nie odwołuje wizyt i nie zgaduje braków, których nie obsługuje, na przykład skierowania.

Gdy pierwszy termin zostanie jednoznacznie odrzucony albo jest za drogi, aplikacja sprawdza następny, najwyżej trzy kandydatury w jednym przebiegu. Odrzucony termin jest pomijany przez 15 minut. Niejednoznaczny wynik zatrzymuje dalsze próby. Po udanej rezerwacji pozostałe aktywne wyszukiwania tej samej usługi na tym koncie są wstrzymywane.

Panel ma własne hasło, niezależne od LUX MED. Poświadczenia i tokeny sesji pacjenta nie wracają w odpowiedziach API panelu. Sekrety trzymane przez aplikację szyfruje klucz `APP_SECRET_KEY`. Sama baza SQLite nie jest zaszyfrowana w całości: kopię bazy traktuj jak dane osobowe.

Bezpośrednie logowanie do LUX MED obejmuje ścieżki zaimplementowane w adapterze. **Nie ma tu kompletnego, interaktywnego procesu SMS/MFA portalu.** Gdy konto wymaga dodatkowego kroku, logowanie się zatrzymuje i pokazuje komunikat. Można wtedy zalogować się samemu w oficjalnym serwisie i zaimportować własną, aktywną sesję. Sam token webowy pozwala szukać terminów. Do odczytu istniejących wizyt i do automatycznej rezerwacji potrzebny jest także zgodny token mobilnego API tego samego konta. Panel pokazuje, czego sesji brakuje, i nie pozwoli jej rezerwować automatycznie. Nie każde konto z MFA da się w ten sposób zostawić bez nadzoru. Sesja bez obsługiwanego odświeżania wymaga ponownego importu po wygaśnięciu. Granice opisuje [dokumentacja adaptera](docs/LUXMED_API.md).

Nie wyłączaj MFA na koncie po to, żeby uruchomić automat. Projekt nie obchodzi dodatkowego uwierzytelniania, blokad konta ani CAPTCHA.

## Konfiguracja

Plik `.env` tworzy `scripts/init_env.py`. Wartości z `.env.example` nie są prawdziwymi sekretami i nie nadają się do uruchomienia produkcyjnego.

| Zmienna | Znaczenie |
| --- | --- |
| `APP_SECRET_KEY` | Klucz Fernet: 32 losowe bajty jako URL-safe base64. Ma zostać ten sam przy aktualizacji i przy odtwarzaniu kopii. |
| `APP_SETUP_TOKEN` | Losowy token pierwszego konta panelu. Publicznej rejestracji nie ma. |
| `APP_DATA_DIR` | Katalog danych. Lokalnie `./data`, w kontenerze `/data`. |
| `APP_URL` | Dokładny adres z paska przeglądarki, na przykład `http://localhost:8000` albo `https://wizyty.example.org`. Służy do kontroli pochodzenia żądań. |
| `APP_PORT` | Port mapowany przez Compose, domyślnie `8000`. |
| `APP_COOKIE_SECURE` | `true` przy HTTPS. `false` tylko dla lokalnego HTTP albo tunelu SSH. |
| `APP_DEMO` | `true` włącza wyłącznie symulowany adapter i wymaga osobnego katalogu danych. |
| `APP_POLL_SECONDS` | Domyślny odstęp wyszukiwania: `300`. |
| `APP_MIN_POLL_SECONDS` | Najkrótszy odstęp między sprawdzeniami konta: `120`. |
| `APP_WORKER_ENABLED` | `true` uruchamia wyszukiwanie w tle. |
| `APP_TIMEZONE` | Strefa godzin wizyt: `Europe/Warsaw`. |
| `APP_LOG_LEVEL` | Poziom logowania, domyślnie `INFO`. |

Przy starcie lokalnym aplikacja czyta `.env`. Jawnie ustawione zmienne środowiskowe mają pierwszeństwo. Compose wczytuje ten sam plik przez `env_file`. Samo `docker compose restart` nie podmienia zmiennych w już utworzonym kontenerze. Po zmianie `.env` użyj `docker compose up -d --force-recreate`.

Uruchamiaj **jeden proces Uvicorn i jedną replikę**. Worker i panel dzielą bazę oraz stan sesji. Więcej workerów tego nie rozdzieli.

## Utrzymanie

```bash
docker compose logs --tail=100 app
docker compose ps
docker compose exec app python scripts/backup.py
```

Kopia SQLite powstaje w `/data/backups`. Zgraj ją poza serwer i trzymaj osobno prywatną kopię `.env` z kluczem szyfrowania. Bez tego klucza kopia bazy nie odszyfruje sesji pacjenta. Odtwarzanie opisuje [instrukcja wdrożenia](docs/DEPLOYMENT.md).

## Aktualizacje

W **Ustawieniach → Informacje** panel porównuje swój numer wersji z najnowszym wydaniem tego repozytorium na GitHubie. Do GitHuba nie idzie token ani żadne dane pacjenta. Gdy wydanie jest nowsze, widać numer, link i polecenie:

```bash
git fetch --tags && git checkout vX.Y.Z && docker compose up -d --build
```

Zastąp `vX.Y.Z` tagiem z panelu. Katalog musi być klonem gita.

Samodzielna przebudowa jest wyłączona, dopóki jej nie włączysz. Zwykły kontener nie widzi Dockera. Profil, który może przebudować instalację:

```bash
docker compose --profile auto-update up -d --build
```

Potem włącz w panelu **Aktualizuj automatycznie**. Kontener przejdzie na tag `vX.Y.Z` tylko z tego repozytorium, tylko gdy nie trwa rezerwacja i tylko gdy w katalogu nie ma lokalnych zmian. Ten profil ma gniazdo Dockera na hoście. Bez niego panel jedynie informuje.

Sprawdzenie działa, gdy wydania są publicznie czytelne. Po przebudowie otwarty panel sam proponuje przeładowanie.

## Rozwój i testy

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/init_env.py --demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

Gdy `.env` już istnieje, nie uruchamiaj generatora ponownie. Do pracy na danych demonstracyjnych ustaw `APP_DEMO=true` i inny `APP_DATA_DIR` niż instalacja z prawdziwym kontem.

```bash
python -m unittest discover -s tests -v
python -m compileall -q app scripts
for f in $(find app/static/js -name '*.js') app/static/sw.js app/static/sso-done.js; do node --check "$f"; done
node --test tests/js/*.test.mjs
```

Testy używają osobnych baz, adaptera demonstracyjnego i kontrolowanych odpowiedzi HTTP. Nie wymagają poświadczeń pacjenta i nie kontaktują się z LUX MED. Ich przejście mówi o zachowaniu kodu w tych scenariuszach, nie o bieżącej zgodności z portalem. Node 22+ jest potrzebny tylko do składni i testów modułów panelu (`node:test`, bez npm).

Przepływ w przeglądarce, też wyłącznie na danych demonstracyjnych:

```bash
python -m pip install -r requirements.txt -r requirements-ui.txt
python -m playwright install chromium
python scripts/ui_smoke.py
```

`--engine webkit` sprawdza silnik Safari, `--output ui-results` zapisuje zrzuty. `python scripts/ui_matrix.py --output ui-matrix` fotografuje ekrany i stany w dziewięciu rozdzielczościach, w motywie jasnym i ciemnym. Zakres ostatniej weryfikacji jest w [VALIDATION.md](docs/VALIDATION.md), wybrane zrzuty w [docs/screenshots](docs/screenshots/).

## Pochodzenie i licencja

Adapter korzysta z wiedzy o protokole i z zaadaptowanych mechanizmów dwóch projektów na licencji MIT:

- [dyrkin/luxmed-bot](https://github.com/dyrkin/luxmed-bot) — logowanie, wyszukiwanie, rezerwacja i odczyt wizyt,
- [pawliczka/LuxmedSniper](https://github.com/pawliczka/LuxmedSniper) — webowe logowanie, katalog i wyszukiwanie terminów.

Rewizje, przypisania i kopie licencji są w [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Kod tego panelu jest na [licencji MIT](LICENSE). Nazwy i znaki LUX MED należą do ich właścicieli. Czcionka Onest jest dołączona na licencji SIL Open Font License, a mapa placówek korzysta z Leaflet (BSD) i kafelków OpenStreetMap.
