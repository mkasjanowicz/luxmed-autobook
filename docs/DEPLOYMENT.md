# Wdrożenie i utrzymanie

## 1. Pierwsze uruchomienie

Projekt uruchamia pojedynczy proces aplikacji z panelem i workerem. Potrzebuje zapisywalnego katalogu danych oraz połączeń wychodzących do usług LUX MED. Nie wymaga Node, Redis ani zewnętrznej bazy danych.

Z katalogu projektu:

```bash
python3 scripts/init_env.py
docker compose up -d --build
docker compose ps
```

Otwórz `http://localhost:8000`, podaj token instalacyjny wypisany przez generator i utwórz konto panelu. Jeśli projekt działa na zdalnym serwerze, użyj tunelu SSH opisanego w głównym README albo HTTPS. Nie zmieniaj mapowania portu na wszystkie interfejsy tylko po to, aby ominąć konfigurację dostępu.

Generator nie nadpisuje istniejącej konfiguracji. Klucz `APP_SECRET_KEY` musi przetrwać restart i aktualizacje. W kontenerze dane są w `/data`, a Compose przechowuje je w nazwanym wolumenie `autobook-data`. Nazwa rzeczywistego wolumenu zawiera zwykle prefiks projektu Compose.

Obraz działa jako użytkownik `10001:10001`, z systemem plików tylko do odczytu poza `/data` i `/tmp`, bez dodatkowych capabilities. Jeśli zastępujesz nazwany wolumen katalogiem hosta, nadaj temu katalogowi prawa zapisu dla UID 10001 i nie udostępniaj go innym użytkownikom.

## 2. Dostęp HTTPS

Panel sprawdza pochodzenie żądań. Ustaw `APP_URL` na adres, który faktycznie wpisujesz w przeglądarce — z właściwym protokołem i portem. `http://localhost:8000` i `http://127.0.0.1:8000` to różne originy.

Przykład konfiguracji dla reverse proxy działającego na tym samym serwerze:

```dotenv
APP_URL=https://wizyty.example.org
APP_COOKIE_SECURE=true
APP_PORT=8000
```

Przykładowy blok Caddy:

```caddyfile
wizyty.example.org {
    reverse_proxy 127.0.0.1:8000
}
```

To przykład dla Caddy na hoście. Jeżeli proxy jest w osobnym kontenerze, połącz oba kontenery prywatną siecią i ustaw upstream na usługę `app:8000`; `127.0.0.1` z kontenera proxy wskazuje na samo proxy. Zadbaj o certyfikat, DNS i reguły sieciowe odpowiednie dla swojej instalacji.

Po zmianie `.env` odtwórz kontener:

```bash
docker compose up -d --force-recreate
```

Samo `docker compose restart` nie wczytuje nowych zmiennych z `env_file` do już utworzonego kontenera. Zestawianie tunelu lub konfiguracja HTTPS nie zmienia konta panelu i historii w bazie.

### Instalacja na telefonie

Przeglądarki pozwalają zainstalować panel jako aplikację tylko przez HTTPS (wyjątkiem jest `localhost`). Na iPhonie i iPadzie otwórz adres w Safari, wybierz „Udostępnij”, potem „Do ekranu początkowego”. Na Androidzie użyj menu Chrome i opcji „Zainstaluj aplikację”. Instrukcja jest też w panelu: Ustawienia → Wygląd i aplikacja. Reverse proxy nie może buforować `/sw.js` ani `/api/`; aplikacja wysyła dla nich nagłówki `no-cache` / `no-store`, więc wystarczy ich nie nadpisywać.

## 3. Wyszukiwanie i limity

Domyślne `APP_POLL_SECONDS=300` oznacza 5 minut dla nowego wyszukiwania. `APP_MIN_POLL_SECONDS=120` ustala minimalny odstęp między kolejnymi sprawdzeniami konta. Przy kilku aktywnych regułach są one obsługiwane kolejno. Przycisk sprawdzenia nie ma omijać wspólnego limitu.

Jedno sprawdzenie może obejmować więcej niż jedno żądanie HTTP: katalog, dostępność, odświeżenie sesji i rezerwacja to różne operacje. Interwału nie należy interpretować jako dokładnego limitu liczby wszystkich żądań. Aplikacja używa buforowania katalogów i reaguje na ograniczenia częstotliwości; przy problemach wydłuża odstęp zamiast agresywnie ponawiać żądania.

Wartości projektu nie pochodzą z oficjalnej deklaracji dozwolonego ruchu LUX MED. Autor [LuxmedSniper](https://github.com/pawliczka/LuxmedSniper#warning) ostrzega, że nadmierna liczba zapytań może prowadzić do blokady konta. Jeśli otrzymasz komunikat o blokadzie, rozwiąż ją z obsługą portalu; nie próbuj obchodzić jej zmianą adresów czy dodatkowymi instancjami.

Uruchamiaj `--workers 1` i jedną replikę. Blokada workera chroni współdzielony katalog danych przed równoległym uruchomieniem, ale nie jest systemem koordynacji rozproszonej. Bazy nie należy umieszczać na udziale sieciowym z niepewną obsługą blokad plików. Ustawienie `APP_WORKER_ENABLED=false` pozwala uruchomić panel bez automatycznych sprawdzeń.

## 4. Połączenie z LUX MED

W **Ustawieniach** użyj swojego konta pacjenta. Konta panelu i LUX MED nie są tym samym kontem. Hasła do LUX MED nie wpisuje się do `.env`.

Sesja przechowuje tylko dane potrzebne do obsługiwanych operacji. Po wygaśnięciu uwierzytelnienia panel pokazuje potrzebę ponownego połączenia; nie udaje, że nadal monitoruje konto.

### MFA i import własnej sesji

Adapter nie implementuje kompletnego formularza SMS/MFA portalu. Jeśli logowanie zatrzyma się na dodatkowym kroku:

1. Zaloguj się samodzielnie w [oficjalnym Portalu Pacjenta](https://portalpacjenta.luxmed.pl/) i dokończ jego dodatkowe uwierzytelnienie.
2. Zaawansowany użytkownik może odczytać własny aktywny token z żądania portalu w narzędziach deweloperskich przeglądarki. Dane z nagłówków autoryzacji mają takie uprawnienia jak zalogowana sesja — nie udostępniaj ich innym osobom ani w zgłoszeniach błędów.
3. W formularzu importu sesji panelu wklej wymagany token. Nie wklejaj całego żądania `curl`, hasła, pliku HAR ani zawartości schowka obejmującej inne dane.
4. Sprawdź komunikat o możliwościach połączenia. Webowy token sam w sobie może wystarczyć do wyszukiwania, ale nie zapewnia wszystkich operacji mobilnego API, odczytu wizyt i automatycznej rezerwacji.

Nie należy zakładać, że dowolny token z portalu pozwoli na nieprzerwane działanie. Ścieżki odświeżania i ograniczenia importu są opisane w [dokumencie adaptera](LUXMED_API.md). Wymagania MFA mogą uniemożliwić pełną automatyzację danego konta bez dalszej pracy nad integracją. Nie wyłączaj zabezpieczeń konta, aby ukryć tę niezgodność.

### Telefon do teleporady

Sprawdź numer telefonu w profilu pacjenta na oficjalnym portalu. Adapter nie ma potwierdzonego endpointu zmiany numeru i nie dodaje nieudokumentowanego pola do rezerwacji. Usługa telefoniczna jest wybierana z katalogu, a kontakt odbywa się na zasadach danej usługi LUX MED.

## 5. Kopie zapasowe

SQLite może korzystać z WAL. Zwykłe kopiowanie samego działającego `app.db` nie musi objąć wszystkich zatwierdzonych danych. Dostarczony skrypt wykonuje kopię przez SQLite Online Backup API i sprawdza integralność wyniku.

```bash
backup_file="app-$(date -u +%Y%m%dT%H%M%SZ).db"
mkdir -p backups
docker compose exec app python scripts/backup.py --output "/data/backups/$backup_file"
docker compose cp "app:/data/backups/$backup_file" "backups/$backup_file"
chmod 600 "backups/$backup_file"
```

Kopia z wolumenu staje się kopią awaryjną dopiero po przeniesieniu jej poza ten sam serwer/nośnik. Nie jest wysyłana automatycznie do zewnętrznej usługi.

Zachowaj także chronioną kopię `.env`, w szczególności `APP_SECRET_KEY`. Bez klucza nie odszyfrujesz zapisanych sekretów, mimo że baza będzie poprawna. Baza zawiera informacje o wizytach w czytelnej postaci. Zaszyfruj backup niezależnie od szyfrowania tokenów w aplikacji.

### Odtwarzanie

Odtwarzanie wykonuj przy całkowicie zatrzymanej aplikacji:

1. Zatrzymaj usługę: `docker compose stop app`.
2. Zachowaj osobną kopię aktualnych danych i konfiguracji przed ich zastąpieniem.
3. Przywróć pasującą konfigurację z pierwotnym kluczem `APP_SECRET_KEY`.
4. Umieść zweryfikowany backup jako `/data/app.db` w wolumenie. Usuń pozostałe pliki `app.db-wal` i `app.db-shm` ze starej, zatrzymanej bazy — nie mogą zostać połączone z inną kopią.
5. Ustaw właściciela plików na `10001:10001` i ogranicz dostęp do katalogu danych.
6. Uruchom aplikację i zaloguj się. Sprawdź stan połączenia z LUX MED przed wznowieniem wyszukiwań.

Nie odtwarzaj dawnej kopii aktywnych automatycznych wyszukiwań bez sprawdzenia rzeczywistych wizyt w portalu. Po wykonaniu backupu bot mógł już zarezerwować wizytę, której w starej bazie jeszcze nie ma. Przy odtwarzaniu można tymczasowo ustawić `APP_WORKER_ENABLED=false`, aby najpierw przejrzeć stan.

Projekt nie dostarcza automatycznej migracji zaszyfrowanych rekordów na nowy klucz. Zastąpienie klucza losową nową wartością nie jest poprawną procedurą jego rotacji.

## 6. Aktualizacja

W **Ustawieniach → Informacje** panel porównuje numer z `app/__init__.py` z publicznym wydaniem `mkasjanowicz/luxmed-autobook` (`releases/latest`). Do GitHuba nie idzie token ani żadne dane pacjenta. Repozytorium jest prywatne, więc sprawdzenie bez tokenu zacznie działać dopiero wtedy, gdy wydania będą publicznie czytelne. Przy 404 albo braku sieci panel zostaje przy obecnej wersji i pisze, że sprawdzenie się nie udało.

Gdy wydanie jest nowsze, sekcja pokazuje „Dostępna wersja …”, link do wydania i polecenie:

```bash
git fetch --tags && git checkout vX.Y.Z && docker compose up -d --build
```

Zastąp `vX.Y.Z` tagiem z panelu. Przed tym wstrzymaj wyszukiwania i zrób kopię bazy oraz `.env`. Katalog musi być klonem gita, nie rozpakowanym zipem. Nie używaj `docker compose down -v` — usuwa ono nazwane wolumeny.

Przełącznik **Aktualizuj automatycznie** sam nic nie przebudowuje. Zwykły kontener aplikacji jest tylko do odczytu, nie ma uprawnień i nie widzi Dockera. Żeby instalacja zrobiła to sama, włącz profil, który domyślnie jest wyłączony:

```bash
docker compose --profile auto-update up -d --build
```

Usługa `updater` widzi gniazdo Dockera i katalog projektu. Aplikacja prosi ją o aktualizację tylko wtedy, gdy przełącznik jest włączony, wydanie jest nowsze i nie ma wizyty w stanie oczekującym albo niepewnym. Updater pobiera wyłącznie tag `vX.Y.Z` z tego jednego repozytorium i uruchamia `docker compose up -d --build`. Nie dostaje tokenu GitHuba, więc pobranie tagu uda się dopiero wtedy, gdy repozytorium jest publicznie czytelne. Do tego czasu użyj polecenia na hoście, gdzie działają Twoje własne poświadczenia gita. Brudne lokalne zmiany zatrzymują aktualizację. Bez tego profilu panel tylko informuje.

To jest osobne od komunikatu „Dostępna nowa wersja AutoBook.” w otwartym panelu. Tamten dotyczy plików interfejsu po przebudowie: service worker dostaje nowy znacznik i proponuje przeładowanie. Nie trzeba czyścić pamięci przeglądarki ani instalować aplikacji ponownie.

Zapoznaj się z opisem zmian przed przejściem między wersjami. Przyszłe zmiany schematu mogą wymagać migracji; powrót do starszego obrazu nie musi być zgodny z nowszą bazą.

## 7. Kalendarz

W **Ustawieniach → Kalendarz** włącz subskrypcję. Panel pokazuje adres kończący się na `.ics`. Skopiuj go albo użyj **Dodaj do Google Calendar** (to otwiera Google z adresem `webcal://`). Apple Calendar i Outlook przyjmują ten sam adres jako subskrypcję.

Adres jest sekretem: kto go zna, widzi potwierdzone wizyty. Po wycieku użyj **Unieważnij i wygeneruj nowy** i usuń starą subskrypcję. Wyłączenie kalendarza sprawia, że adres odpowiada 404.

Instancja musi być dostępna pod publicznym HTTPS, jeśli kalendarz ma ją odpytywać. Google odświeża subskrybowane kalendarze z opóźnieniem, czasem wielu godzin. Przycisk **Google Calendar** przy konkretnej wizycie dodaje ją od razu i nie wymaga tego adresu.

## 8. Logowanie SSO

Hasło właściciela zostaje. Dodatkowo, w **Ustawieniach → Logowanie do panelu**, można włączyć jednego dostawcę OpenID Connect albo nagłówek z reverse proxy. Wartości nie są zaszyte w kodzie: każda instalacja wpisuje własne.

### Pocket ID i inny OIDC

1. U dostawcy utwórz klienta typu confidential (albo public, bez sekretu) z przekierowaniem skopiowanym z pola **Adres przekierowania OIDC**: `https://wizyty.example.org/api/auth/oidc/callback`.
2. W panelu włącz OIDC, wklej adres wystawcy (`https://id.example.org`, bez ukośnika na końcu), identyfikator klienta i opcjonalnie sekret. Zakres musi zawierać `openid`. **Testuj połączenie** pobiera dokument `/.well-known/openid-configuration`.
3. Zapisz, a następnie **Połącz moje konto** i dokończ logowanie u dostawcy. Dopiero powiązana para `iss` + `sub` może wejść do panelu. Sam adres e-mail konta nie wystarcza.
4. Opcjonalne pole grupy sprawdza claim `groups` (albo `roles`). Pocket ID może je wystawić, jeśli grupa jest przypisana użytkownikowi.
5. Hasło da się wyłączyć dopiero po zalogowaniu się przez SSO. Gdy panel przestanie wpuszczać, na serwerze uruchom `python3 scripts/reset_auth.py` (z katalogu projektu, przy tym samym `.env`). Skrypt włącza hasło i wyłącza SSO, nie kasując powiązania.

Dostawca musi ogłaszać `authorization_endpoint` i `token_endpoint` na tym samym hoście co issuer. Aplikacja używa PKCE S256 i odrzuca tokeny bez `nonce`.

### Tinyauth, Authelia, Authentik proxy

Forward-auth zostawia nagłówek tylko zaufanemu proxy. Panel ufa mu wyłącznie wtedy, gdy połączenie TCP przychodzi z adresu wpisanego w ustawieniach. Nie czyta `X-Forwarded-For`. Przy domyślnym Compose aplikacja słucha na `127.0.0.1`, więc proxy na tym samym hoście wpisujesz jako `127.0.0.1`. Proxy w innej sieci Dockera widać jako adres mostka, na przykład `172.16.0.0/12`, a nie jako localhost.

Przykład Caddy z Tinyauth (nagłówek `Remote-User` dokleja sam Tinyauth; poniższy szkic pokazuje tylko, gdzie kończy się ruch):

```caddyfile
wizyty.example.org {
    forward_auth tinyauth:3000 {
        uri /api/authz
        copy_headers Remote-User Remote-Name Remote-Email
    }
    reverse_proxy autobook:8000
}
```

W panelu włącz logowanie nagłówkiem, nazwa `Remote-User`, zaufany adres proxy i dozwolona nazwa użytkownika dokładnie taka, jaką wysyła Tinyauth. Potem wejdź na panel przez ten adres, bez starego ciasteczka hasła (wyloguj się). Dopiero sesja z nagłówka pozwala wyłączyć hasło.

Proxy musi nadpisywać nagłówek, a nie przekazywać wartość przysłaną przez przeglądarkę. Inaczej każdy, kto dosięgnie aplikacji z zaufanego adresu, może podać dowolną nazwę.

## 9. Diagnoza

| Objaw | Co sprawdzić |
| --- | --- |
| Nie można wysłać formularza / błąd origin lub CSRF | Czy adres w przeglądarce odpowiada dokładnie `APP_URL`; czy sesja jest aktualna; czy proxy nie usuwa nagłówków. |
| Logowanie SSO wraca z błędem | Czy przekierowanie u dostawcy jest dokładnie adresem z ustawień; czy issuer jest HTTPS; czy konto zostało połączone przyciskiem w panelu. |
| Nagłówek proxy nie loguje | Czy połączenie do aplikacji wychodzi z adresu wpisanego jako zaufane; czy nazwa użytkownika jest na liście; czy nie ma już ciasteczka hasła. |
| Google nie widzi subskrypcji | Czy adres jest publicznym HTTPS; Google odświeża subskrypcje z opóźnieniem. Pojedynczą wizytę dodaje przycisk Google Calendar. |
| Pętla logowania po przejściu na HTTP | Czy `APP_COOKIE_SECURE=true` nie jest użyte przy zwykłym HTTP. Dla wdrożenia zdalnego napraw HTTPS. |
| Panel nie zna usług lub placówek | Stan połączenia, poprawny rodzaj wizyty, miasto i usługę. Live nie podstawia przykładowego katalogu. |
| Brak wyników mimo wizyt w portalu | Wybraną usługę i jej identyfikator, rodzaj wizyty, przedział dat, czas rozpoczęcia, wykluczenia i minimalne wyprzedzenie. |
| „Wymaga ponownego logowania” | Wygaśnięcie sesji, MFA lub zmianę zachowania API. Zaloguj się ponownie; nie zwiększaj częstotliwości prób. |
| „Wymaga weryfikacji” | Najpierw odczytaj listę wizyt w panelu/portalu. Nie ponawiaj ręcznie tej samej rezerwacji, dopóki wynik jest nieznany. |
| Worker nie działa | `APP_WORKER_ENABLED`, stan procesu i czy inna instancja nie trzyma tego samego katalogu danych. |
| Kontener nie może zapisać danych | Uprawnienia do wolumenu/katalogu dla UID 10001, wolne miejsce i tryb montowania. |

Endpoint `/api/healthz` potwierdza działanie aplikacji, nie dostępność API LUX MED ani skuteczność logowania. Stan połączenia i workera sprawdzaj w panelu.

