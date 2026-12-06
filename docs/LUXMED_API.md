# Adapter LUX MED: protokół, ograniczenia i utrzymanie

Ten dokument opisuje **zaimplementowany adapter**, a nie oficjalne API LUX MED.
Kod powstał na podstawie wskazanych projektów MIT; dokładne rewizje i informacje
licencyjne znajdują się w [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Stan weryfikacji

- Zaimplementowano prawdziwe żądania HTTP dla logowania, katalogów, wyszukiwania,
  chwilowej blokady, wyceny, finalizacji i listy wizyt.
- Testy adaptera używają `httpx.MockTransport` i syntetycznych danych zgodnych z
  modelami upstream. Nie kontaktują się z LUX MED i nie rezerwują prawdziwej wizyty.
- **Nie przeprowadzono testu na aktywnym koncie pacjenta.** Bieżące działanie
  logowania, cookies, odświeżania sesji, uprawnień pakietu i rezerwacji trzeba
  potwierdzić na własnym koncie po wdrożeniu. Nie publikuj prawdziwych tokenów ani
  zrzutów odpowiedzi zawierających dane pacjenta w issue.
- Tryb demo to osobny dostawca. Powodzenie rezerwacji demo nie jest dowodem
  kompatybilności z serwisem LUX MED.

## Znane endpointy i ich źródło

Wszystkie adresy mają stały host `https://portalpacjenta.luxmed.pl`. Adapter nie
przyjmuje dowolnego hosta z panelu i nie przekazuje danych logowania pod URL-e
podane w odpowiedziach serwisu.

| Operacja | Metoda i ścieżka | Źródło |
| --- | --- | --- |
| Logowanie OAuth | `POST /PatientPortalMobileAPI/api/token` | `LuxmedApi.login` |
| Przejście do portalu | `GET /PatientPortal/Account/LogInToApp?app=search&client=3&lang=pl` | `LuxmedApi.loginToApp` |
| Bootstrap sesji portalu | `GET /PatientPortal/NewPortal/Page/Reservation` | `LuxmedApi.getReservationPage` |
| Alternatywne logowanie web | `POST /PatientPortal/Account/LogIn` | `LuxMedSniper._log_in` |
| Miasta | `GET /PatientPortal/NewPortal/Dictionary/cities` | Oba projekty |
| Usługi i ich rodzaje | `GET /PatientPortal/NewPortal/Dictionary/serviceVariantsGroups` | Oba projekty |
| Placówki i lekarze | `GET /PatientPortal/NewPortal/Dictionary/facilitiesAndDoctors` | Oba projekty |
| Terminy | `GET /PatientPortal/NewPortal/terms/index` | Oba projekty |
| Terminy kolejnego dnia | `GET /PatientPortal/NewPortal/terms/oneDayTerms` | `LuxmedApi.rehabOneDayTerms`; adaptacja do zwykłego wyszukiwania |
| Token XSRF | `GET /PatientPortal/security/getforgerytoken` | `LuxmedApi.getForgeryToken` |
| Blokada i wycena | `POST /PatientPortal/NewPortal/reservation/lockterm` | `LuxmedApi.reservationLockterm` |
| Finalizacja | `POST /PatientPortal/NewPortal/reservation/confirm` | `LuxmedApi.reservationConfirm` |
| Zwolnienie tymczasowej blokady | `POST /PatientPortal/NewPortal/reservation/releaseterm?reservationId=…` | `LuxmedApi.deleteTemporaryReservation` |
| Zarezerwowane wizyty | `GET /PatientPortalMobileAPI/api/Events` | `LuxmedApi.events` |

Żądania do nowego portalu wysyłają `authorization-token: Bearer …`; API mobilne
używa osobnego `Authorization: Bearer …`. Finalizacja i blokada wysyłają także
świeży `xsrf-token` i cookie uzyskane podczas pobierania tego tokenu. Adapter
przechowuje zaktualizowane cookies w zaszyfrowanej sesji aplikacji.

## Logowanie, odświeżanie i MFA

### Domyślny przebieg

1. Logowanie `grant_type=password` z osobnym identyfikatorem klienta.
2. Pobranie sesji web przez `LogInToApp` oraz stronę rezerwacji.
3. Odczyt tokenu portalu z cookie, nagłówka lub rozpoznanej struktury odpowiedzi.
4. Zdalna walidacja tokenu przez katalog usług.

Sam adapter nie zachowuje hasła w `AuthSession`. Decyzję o ponownym logowaniu i
utrwalaniu danych podejmuje warstwa aplikacji. Błędy logowania nie wywołują próby
obejścia ich inną ścieżką logowania. Metoda `login_web` została udostępniona dla
utrzymujących integrację, ale nie jest automatycznym obejściem błędu API mobilnego.

Jeżeli dostępny jest `refresh_token` wraz z pierwotnym `client_id`, adapter wysyła
standardowy grant `refresh_token` do tego samego, znanego endpointu OAuth i
odbudowuje sesję portalu. Upstream dokumentuje obecność refresh tokenu w
odpowiedzi, ale nie udostępnia implementacji tego odświeżenia: **obsługa tego grantu
jest elementem wymagającym weryfikacji na żywym koncie**. Po odmowie aplikacja
wymaga ponownego zalogowania, zamiast zapętlać żądania.

### MFA

W źródłach nie ma zweryfikowanego kontraktu wysłania i potwierdzania kodu SMS lub
innego wyzwania MFA. Adapter rozpoznaje typowe odpowiedzi o wymaganym dodatkowym
uwierzytelnieniu i zgłasza `MFARequired`; nie zgaduje endpointów, nie odczytuje SMS,
nie wyłącza MFA i nie ponawia logowania w nieskończoność.

Opcja importu sesji służy wyłącznie do użycia **własnej sesji po prawidłowym
zalogowaniu w oficjalnym serwisie**. Token portalu (`authorization-token`) pozwala
na pracę z katalogiem i wyszukiwaniem. Osobny token mobilnego API jest potrzebny do
synchronizacji wizyt i bezpiecznego sprawdzania duplikatów przed rezerwacją.
Zwykła sesja web nie gwarantuje dostępu do takiego tokenu: samo wklejenie JWT web
nie oznacza pełnej obsługi konta z MFA. Tokeny wygasają i mogą wymagać ponownego
importu. Nie udostępniaj ich w rozmowie, zgłoszeniu GitHub ani logach.

Nie ma potwierdzonego w źródłach endpointu profilu pacjenta. `patient_id`, jeśli
jest dostępne, pochodzi z rozpoznanego pola zdalnie zaakceptowanego JWT i służy
do powiązania konfiguracji. Akceptowane pola, w kolejności: `patientId`, `sub`,
`userId`, `nameid`, `unique_name` oraz
`http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier`.
Adapter nie uznaje przesłanego przez klienta `patient_id` za potwierdzoną tożsamość.
**Brak rozpoznanego identyfikatora powoduje odmowę zapisania połączenia** — aplikacja
nie zgaduje pacjenta na podstawie wpisanego loginu, nazwy ani cookies. Dotyczy to
również potencjalnego korzystania z kont rodzinnych; zmiana podopiecznego nie jest
obsługiwanym przepływem tej wersji.

Przy imporcie pełnej sesji token mobilny jest używany do uzyskania własnego tokenu
portalu, zamiast łączyć bez sprawdzenia dwa tokeny mogące należeć do różnych kont.

## Teleporady i placówki

**Telefoniczna konsultacja jest konkretną usługą w katalogu LUX MED**, często z
odrębnym `serviceVariantId`. Adapter nie zmienia zwykłego „Internisty” w teleporadę
przez wymyślony parametr sposobu realizacji. Panel pobiera katalog właściwy dla
wybranej formy. Rozpoznanie telefonu opiera się na nazwach `telefoniczna`,
`telephone`, `teleporada` i zgodnym `isTelemedicine`.

Wideo i telefon są rozróżniane. `isTelemedicine=true` bez nazwy jednoznacznie
wskazującej formę otrzymuje `unknown`, a nie domyślnie `phone`. Nieznanej formy nie
rezerwujemy automatycznie.

W udokumentowanych strukturach `lockterm` i `confirm` **nie ma pola zmieniającego
numer telefonu**. Lekarz kontaktuje się pod numerem w oficjalnym profilu pacjenta.
Numer wpisany w aplikacji nie aktualizuje profilu LUX MED i nie jest wysyłany jako
fikcyjne pole API. Aktualizację numeru wykonaj w Portalu Pacjenta.

Katalog placówek zwraca grupy (`facility.id`). Wynik wyszukiwania ma jednocześnie
`clinicGroupId` do filtrowania i `clinicId` do rezerwacji. Nie można stosować tych
identyfikatorów zamiennie. Adapter pokazuje i filtruje grupę, a do potwierdzenia
wysyła właściwy `clinicId` oryginalnego terminu.

## Pełne wyniki i daty

`terms/index` potrafi zwrócić rzeczywiste terminy tylko dla części dni, a dla
pozostałych dni same liczniki. Adapter pobiera wskazane dni przez istniejący
`oneDayTerms`, gdy licznik przekracza liczbę załadowanych rekordów. Zastosowanie
tego endpointu do zwykłych wizyt jest adaptacją ścieżki opisanej przez upstream dla
rehabilitacji i również wymaga testu live. Nieprawidłowa odpowiedź jest błędem
integracji, a nie pustą listą terminów.

Daty bez strefy interpretowane są w `Europe/Warsaw`. Daty z offsetem zachowują
rzeczywistą chwilę. Payload rezerwacji przelicza ją na UTC oraz oddzielnie podaje
lokalną godzinę, zamiast odejmować na sztywno dwie godziny. Niejednoznaczna godzina
podczas zmiany czasu, przekazana bez offsetu, zatrzymuje automatyczną rezerwację.

## Koszt, skierowania i potwierdzenie

Cena terminu w wyszukiwaniu zwykle nie jest podana. Pole `price=None` oznacza
**cenę nieznaną**, nigdy wizytę bez dopłaty. Ostateczne `valuations` otrzymujemy po
krótkiej blokadzie terminu, przed finalizacją.

- Dla polityki „bez dopłat” wybierana jest wyłącznie znana cena `0 PLN`.
- Dla jawnego limitu kosztu wybierana jest najtańsza znana wycena nieprzekraczająca
  limitu. Brak wyceny, nieprawidłowa wartość lub inna waluta nie przechodzą dalej.
- Nie utożsamiamy każdego zerowego kosztu z konkretną umową abonamentową:
  interfejs celowo mówi **bez dopłat**, ponieważ sam model ceny nie dowodzi
  źródła finansowania.
- Skierowania, ostrzeżenia, warunki przygotowania, kolidujące wizyty i propozycje
  zmiany istniejącej rezerwacji nie są automatycznie akceptowane.
- Nieobsługiwany warunek kończy się zwolnieniem wyłącznie tymczasowej blokady.
  Adapter nie odwołuje ani nie przekłada istniejących potwierdzonych wizyt.
- Potwierdzony wynik musi zawierać `value.reservationId`; jego brak po wysłaniu
  zapisu jest stanem niepewnym, a nie porażką uprawniającą do ponownego zapisu.

## Niepewny wynik i zgodność identyfikatorów

Timeout, błąd serwera lub nierozpoznana odpowiedź po wysłaniu `confirm` prowadzą do
`BookingUncertain`. Adapter nie powtarza tego POST-a i nie zwalnia wtedy blokady.
Warstwa aplikacji musi zatrzymać kolejne rezerwacje i sprawdzić historię.

`Events` może nie zawierać identyfikatora usługi. Do uzgodnienia z wyszukanym
terminem użyj potwierdzonego `reservationId`, a gdy go brak: dokładnej chwili
wizyty i zgodnych danych lekarza, rzeczywistej placówki oraz usługi, jeśli są
obecne. **Nie uzgadniaj wyłącznie po dacie kalendarzowej lub nazwie specjalizacji.**
Pole placówki z historii odpowiada `slot.raw.term.clinicId`, a nie grupie
`slot.facility_id`.

Sprawdzenie przed rezerwacją i uzgadnianie niepewnego wyniku mogą przekazać do
`appointments` granice `date_from` i `date_to`. Warstwa aplikacji zawęża historię do
lokalnego dnia konkretnej wizyty oraz sąsiednich dni, korzystając z istniejących
parametrów dat endpointu. Dzięki temu duża, niepowiązana historia nie powinna
utrudniać weryfikacji pojedynczego terminu.

Jeżeli `Events` jawnie zgłasza `IsEndOfList=false`, adapter nie udaje, że otrzymał
kompletną listę. Zgłasza błąd schematu i blokuje automatyczną rezerwację. W
przejrzanych źródłach nie ma potwierdzonego kontraktu stronicowania historii;
obsługa większych historii może wymagać dalszej adaptacji.

## Limity i diagnostyka

Odpowiedź `429` uruchamia przerwę co najmniej tak długą jak `Retry-After`, także gdy
nagłówek zawiera datę HTTP. Normalne interwały i wspólny harmonogram konta należą
do warstwy aplikacji. Dodatkowo adapter wymusza **co najmniej jedną sekundę między
początkami wszystkich żądań HTTP**, także pomiędzy uzupełnieniami kolejnych dni.
Interwał jest konfigurowalny w konstruktorze `LuxmedProvider` przez
`min_request_interval_seconds`; zero jest używane jedynie przez testy z atrapą HTTP.

Pojedynczy przebieg może wykonać kilka albo kilkadziesiąt zapytań (katalog,
uzupełnienie dni, historia, blokada, potwierdzenie); interwał zadania nie jest
synonimem odstępu pomiędzy każdym żądaniem HTTP. Dla zwykłego szukania internisty
praktyczny zakres to 7–14 dni. Obsługiwany maksymalny zakres 90 dni może wymagać
pobrania wielu dni osobno i wydłużyć cały przebieg; aplikacja nie ucina wyników
po cichu. Ani sekundowy odstęp, ani interwał zadania nie stanowią gwarancji
akceptacji przez niepublikowane limity LUX MED. Odpowiedź `429` po wysłaniu finalnego
potwierdzenia zachowuje jednocześnie stan niepewnego zapisu i wymagany czas przerwy.

Wyjątki mają bezpieczne komunikaty bez surowych odpowiedzi. Jeśli diagnozujesz
zmianę schematu, zapisz tylko nazwy pól i zanonimizowane typy. Nie kopiuj pełnych
odpowiedzi pacjenta do publicznych testów. Testy regresyjne muszą być syntetyczne.

```bash
python -m unittest discover -s tests -p test_luxmed_provider.py -v
```
