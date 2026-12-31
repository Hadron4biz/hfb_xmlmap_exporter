# Integracja Odoo z KSeF 2.0 – instrukcja użytkownika

Instrukcja dotyczy modułu `hfb_xmlmap_exporter` (eXtensible Exchange Template – XET)
dla Odoo 20 i schematu faktury **FA(3)**.

## Spis treści

1. [Wymagania](#1-wymagania)
2. [Instalacja](#2-instalacja)
3. [Uprawnienia użytkowników](#3-uprawnienia-użytkowników)
4. [Szablony XET](#4-szablony-xet)
5. [Konfiguracja providera KSeF](#5-konfiguracja-providera-ksef) (w tym [5.7. Podatki KSeF](#57-podatki-ksef))
6. [Wysyłka faktury sprzedaży](#6-wysyłka-faktury-sprzedaży)
7. [Import faktur zakupowych](#7-import-faktur-zakupowych)
8. [Automatyzacja (zadania CRON)](#8-automatyzacja-zadania-cron)
9. [Kontrola procesu](#9-kontrola-procesu)
10. [Diagnostyka i logi](#diagnostyka-i-logi)
11. [Rozwiązywanie problemów](#11-rozwiązywanie-problemów)
12. [Struktura repozytorium](#12-struktura-repozytorium)
13. [Wsparcie i licencja](#13-wsparcie-i-licencja)

---

## 1. Wymagania

- Odoo 20 (Community lub Enterprise) wraz z wymaganą przez nie wersją Pythona,
- biblioteki Python z pliku `requirements.txt`: `cryptography`, `lxml`, `markupsafe`,
  `psycopg2`, `qrcode`, `requests`,
- dostęp z serwera do API KSeF (HTTPS, port 443),
- certyfikat KSeF AUTH (uwierzytelnienie) w formacie `.p12`; do faktur offline także certyfikat KSeF typu Offline (SIGN, KOD II),
- opcjonalnie Java 17 – tylko przy wyborze backendu **Java Client**
  (patrz [JAVA-CLIENT.md](JAVA-CLIENT.md)).

---

## 2. Instalacja

1. Skopiuj katalog modułu do katalogu `addons` Odoo, np.:

		cd /ścieżka/do/odoo/addons
		git clone https://github.com/Hadron4biz/hfb_xmlmap_exporter.git

2. Zainstaluj zależności Python:

		pip install -r hfb_xmlmap_exporter/requirements.txt

3. Uruchom ponownie Odoo, w **Aplikacjach** odśwież listę modułów, wyszukaj
   `hfb_xmlmap_exporter` i kliknij **Instaluj**.

### Weryfikacja środowiska

Moduł zawiera skrypt sprawdzający system, Javę, strukturę modułu i pakiety Python:

	cd /ścieżka/do/odoo/addons/hfb_xmlmap_exporter
	python3 sprawdz-po-instalacji.py . --mode host

Wszystkie opcje skryptu (tryb `odoo.sh`, raport JSON, generowanie `requirements.txt`)
opisuje [INSTALLATION.md](INSTALLATION.md).

### Usługa systemd i katalog `/tmp` (provider LocalDir)

Jeżeli Odoo działa jako usługa systemd z ustawieniem `PrivateTmp=true`, proces Odoo
widzi pod `/tmp` własny, prywatny katalog
(`/tmp/systemd-private-…-odoo.service-…/tmp`), a nie `/tmp` serwera. Ścieżki LocalDir
w `/tmp` (np. `/tmp/import`) wskazują wtedy inny katalog niż ten widoczny w powłoce:
pliki z eksportu nie pojawiają się w `/tmp` serwera, a pliki wrzucone do `/tmp`
nie są widoczne dla importu. Prywatny katalog znika przy restarcie usługi.

Sprawdzenie:

	systemctl show odoo -p PrivateTmp

Jeżeli katalogi LocalDir mają leżeć w `/tmp` serwera, wyłącz to ustawienie
w pliku usługi (np. `/etc/systemd/system/odoo.service`):

	[Service]
	PrivateTmp=false

a następnie:

	systemctl daemon-reload
	systemctl restart odoo

Alternatywnie użyj katalogów poza `/tmp`, należących do użytkownika `odoo`
(np. `/var/lib/odoo/ksef_in`). `/tmp` bywa systemem plików `tmpfs` (pamięć RAM,
czyszczony przy restarcie serwera) – sprawdzisz to poleceniem `findmnt /tmp`.

Formularz konfiguracji LocalDir ostrzega, gdy ścieżka leży w `/tmp` lub `/var/tmp`,
a **Testuj konfigurację** podaje stan faktyczny: prywatny `/tmp` usługi (PrivateTmp),
`tmpfs` oraz automatyczne usuwanie starych plików przez `systemd-tmpfiles`.

---

## 3. Uprawnienia użytkowników

W formularzu użytkownika, w sekcji **XET / KSeF**, dostępne są dwie grupy:

- **Administrator szablonów XET** – pełna konfiguracja szablonów, węzłów i providerów
  oraz wgląd w dane techniczne logów komunikacji,
- **Wysyłka faktur do KSeF** – weryfikacja, wysyłka i śledzenie statusu faktur
  (bez dostępu do tokenów, surowych danych API i ustawień providera).

Konfigurację providerów może zmieniać wyłącznie administrator systemu.
Szczegóły: [security/SECURITY.md](security/SECURITY.md).

---

## 4. Szablony XET

Szablon XET (`xml.export.template`) opisuje, jak dane z Odoo trafiają do kolejnych
elementów XML zgodnych ze schematem XSD. Menu: **XET Base → Szablony**.

### 4.1. Szablony dostarczone z modułem

W katalogu `templates/` są szablony objęte testami automatycznymi:

| Plik | Przeznaczenie |
|---|---|
| `ksef-fa3-uniwersalny.xet.json` | KSeF FA(3): eksport VAT, KOR, ZAL, ROZ (także KOR_ZAL, KOR_ROZ) i import faktur zakupowych; z podmiotów trzecich (Podmiot3) wysyła pierwszy |
| `ksef-fa3-uniwersalny-podmiot3.xet.json` | To samo, z listą podmiotów trzecich: wysyła wszystkie Podmiot3 z faktury (do 100) |

Ten sam szablon wybiera się na fakturze (zakładka **Szablon Eksportu**) i jako szablon importu
w konfiguracji providera. Szczegóły: [templates/README.md](templates/README.md).

Import szablonu: **XET Base → Kreatory → Import szablonu XET JSON**.
Konwencję nazw opisuje [docs/szablony-xet.md](docs/szablony-xet.md).

Szablon rozpoznaje stawkę VAT po **nazwie podatku** – patrz [5.7. Podatki KSeF](#57-podatki-ksef).

### 4.2. Tworzenie szablonu ze schematu XSD

1. Otwórz kreator **XET Base → Kreatory → Import schematu XSD** i wskaż plik schematu (np. FA(3), FA_RR(1)).
2. Kliknij **Analizuj** – kreator odczyta przestrzeń nazw i element główny, wyszuka pliki zależne
   (import/include) w bazie albo pobierze je ze strony wydawcy schematu. Brakujące pliki można dodać ręcznie.
3. Uzupełnij nazwę szablonu, kierunek dokumentu i model, kliknij **Utwórz szablon** – powstaje szablon
   z plikami XSD, typami i drzewem węzłów.
4. Uzupełnij w węzłach źródło wartości (pole, stała, wyrażenie) i warunki użycia.
5. Sprawdź szablon przyciskiem **Walidacja pełna**.

Szablon bez schematu: przycisk **Wgraj schemat XSD** w formularzu szablonu otwiera ten sam kreator.
Nowa wersja schematu: **Aktualizuj schemat XSD** – mapowania węzłów o tej samej ścieżce zostają,
węzły spoza nowego schematu są usuwane (lista w historii szablonu).

Gotowy szablon można przenieść do innej instancji przyciskiem **Eksportuj JSON**.

---

## 5. Konfiguracja providera KSeF

Menu: **XET Base → Konfiguracja → Konfiguracja Dostawców → Provider KSeF**.

### 5.1. Podstawowe

- **Nazwa konfiguracji**, **Kod**, **Aktywny**.

### 5.2. Środowisko i autoryzacja

| Pole | Opis |
|---|---|
| **Środowisko API** | `Środowisko testowe API v2` lub `Środowisko produkcyjne API v2` |
| **URL API KSeF** | test: `https://api-test.ksef.mf.gov.pl/api/v2`, produkcja: `https://api.ksef.mf.gov.pl/api/v2` |
| **URL dla QR KSeF** | adres weryfikacji faktury w kodzie QR |
| **KSeF API Backend** | `Java Client` lub `Python HTTP Client` |
| **Typ autoryzacji** | `Certyfikat .p12/.pfx` lub `Token JET API` |
| **Ścieżka do plików JAR** | tylko dla backendu Java (domyślnie `/opt/ksef/client/`) |

### 5.3. Zakładki zależne od typu autoryzacji

Kolejność zakładek: przy typie `Certyfikat .p12/.pfx` – **Certyfikat Podstawowy**, **Tryb Offline**,
**Konfiguracja importu**; przy typie `Token JET API` – **Token**, **Tryb Offline**, **Konfiguracja importu**.
Dalej **Opcje**.

Zakładka **Certyfikat Podstawowy**:

- **NIP Firmy** – 10 cyfr, wymagany do uwierzytelnienia,
- **AUTH keystore (.p12)** i hasło – certyfikat uwierzytelniający,
- **Dane certyfikatu AUTH** – informacyjnie: typ, właściciel, wystawca, numer seryjny, ważność, klucz; ramka zielona
  (ważny), żółta (wygasa w ciągu 30 dni) albo czerwona (wygasł, zły typ, nie da się otworzyć pliku lub hasła);
  **Identyfikator właściciela** (PESEL albo NIP z certyfikatu) widzi tylko administrator,
- **Klucz publiczny MF (PEM)** – uzupełniany przyciskiem **Pobierz klucze publiczne MF**.

Zakładka **Tryb Offline**: **SIGN keystore (.p12)** i hasło – certyfikat KSeF typu Offline do KOD II
na fakturach offline (pkt 6.4), pod nim **Dane certyfikatu OFFLINE** – jak dla AUTH.

Zakładka **Token**: klucz i token oraz **Wybierz uprawnienia powiązane z tokenem** (wystawianie faktur,
przeglądanie faktur, przeglądanie uprawnień, zarządzanie uprawnieniami, zarządzanie jednostkami podrzędnymi,
przeglądanie historii sesji – generowanie UPO). Uprawnienia są na razie tylko zapisywane – moduł ich nie sprawdza.

Zamiast ręcznego wgrywania plików można użyć kreatora **Importuj certyfikaty** (zakładka **Certyfikat Podstawowy**):
certyfikat AUTH (klucz, certyfikat, hasło klucza – wymagany), certyfikat OFFLINE/SIGN (opcjonalny) i hasło dla
wygenerowanego `.p12`; przyciski **Import** i **Odrzuć**. Kreator sprawdza typ certyfikatów (AUTH – uwierzytelniający,
OFFLINE – typu Offline) i ich ważność, tworzy pliki `.p12` i zapisuje je w konfiguracji; bez plików OFFLINE
dotychczasowy certyfikat offline zostaje, backend komunikacji się nie zmienia.
Przygotowanie certyfikatów: [docs/przygotowanie-certyfikatow.md](docs/przygotowanie-certyfikatow.md).

### 5.4. Opcje

- **Kontakt alarmowy** – odbiorca powiadomień z zadań CRON (błędy, raport dzienny),
- **Waliduj przed wysłaniem**, **Automatycznie sprawdzaj status**,
  **Opóźnienie sprawdzania statusu (min)**,
- **Szablon wydruku faktury (QR)**, **Tryb debug**.

### 5.5. Import faktur

Zakładka **Konfiguracja importu**:

- **Szablon importu faktur**, **Import faktur włączony**,
- **Częstotliwość importu (godziny)** – co ile godzin import listy faktur (zadanie cron sprawdza to co godzinę),
- **Lista pobrana do** – data trwałego zapisu w KSeF, do której lista faktur została pobrana w całości;
  gdy jest starsza niż **Dni wstecz (bufor)** (np. po przerwie w imporcie), kolejny import zaczyna od niej,
- **Kontynuacja listy od** – ustawiane po osiągnięciu **Maksymalnej ilości stron**: kolejny import kontynuuje
  listę od tej daty; czyszczone po pobraniu pełnej listy,
- **Dni wstecz (bufor)** – każdy import listy obejmuje co najmniej ostatnie X dni (× 24 h): faktury, których
  pobranie się nie udało (np. po przekroczeniu limitu zapytań KSeF), wracają na listę, istniejące są pomijane,
- **Typ faktur do importu** – `Faktury zakupowe (otrzymane)` lub `Faktury sprzedażowe (wystawione)`;
  przy fakturach sprzedażowych automatyczny import odtwarza je jako zaksięgowane faktury sprzedaży
  (pierwszy dziennik sprzedaży) – jednorazowe odtworzenie za okres: przycisk **Odtwórz sprzedaż z KSeF**,
- **Rozmiar strony API** – od 10 do 250 faktur na stronę (limit KSeF),
- **Maksymalna ilość stron** – po osiągnięciu limitu kolejny import kontynuuje od miejsca przerwania.

Zakładka **Filtr importu** – zawężenie zwykłego (automatycznego) pobierania faktur:

- **Użyj filtra importu** – wyłączony: pobieranie jak dotąd, wszystkie faktury,
- **Rodzaje faktur** – VAT, KOR, ZAL, ROZ, UPR, KOR_ZAL, KOR_ROZ (filtr KSeF `invoiceTypes`); co najmniej jeden,
- **Dostawcy** (tylko przy **Typ faktur do importu** = `Faktury zakupowe (otrzymane)`) – lista partnerów, każdy
  z polskim NIP-em (prefiks `PL` albo 10 cyfr); puste – wszyscy dostawcy. KSeF przyjmuje jeden NIP sprzedawcy
  w zapytaniu (`sellerNip`): przy jednym dostawcy filtr działa w trybie listy i paczek, przy kilku import pyta
  o każdego dostawcę osobno, zawsze w trybie listy faktur (także gdy **Tryb importu** = paczki); **Lista pobrana
  do** = najwcześniejsza data z zapytań.

Faktury odrzucone przez filtr mogą zostać pobrane po jego zmianie albo wyłączeniu, jeśli mieszczą się w okresie
**Dni wstecz** – każde pobieranie obejmuje cały ten okres, także gdy **Lista pobrana do** jest już dalej. Starsze
zwykle nie zostaną już pobrane. Każda zmiana filtra jest zapisywana w historii konfiguracji (było / jest),
a komunikat zadania importu podaje użyty filtr (rodzaje, liczba dostawców i zapytań). Odtworzenie sprzedaży
z KSeF (przycisk **Odtwórz sprzedaż z KSeF**) filtra nie używa – ma własne zawężenie w kreatorze, w tym listę
**Nabywcy** (osobne zadanie na każdego nabywcę).

### 5.6. Szablon eksportu faktur

Na rekordzie providera (**XET Base → Providerzy**) pole **Szablon eksportu faktur** wskazuje
szablon wstawiany automatycznie na nowe faktury sprzedaży firmy: wystawione ręcznie, z zamówień
(także zaliczki ZAL i faktury końcowe ROZ) i duplikaty. Korekta utworzona przyciskiem **Korekta KSeF**
dostaje szablon providera, przez którego wysłano fakturę korygowaną (bez niego – szablon faktury
korygowanej). Szablon wskazany na fakturze ręcznie nie jest nadpisywany. Noty korygujące i faktury
zakupu nie dostają szablonu. Gdy firma ma kilku providerów z szablonem, pierwszeństwo ma provider KSeF.

### 5.7. Podatki KSeF

Stawkę VAT w XML (`P_12` pozycji, `P_13_x`/`P_14_x` podsumowania) szablon ustala na podstawie
**nazwy podatku**. Nazwa musi być jedną z wartości typu `TStawkaPodatku` z definicji typów szablonu
(schema FA(3)): `23`, `22`, `8`, `7`, `5`, `4`, `3`, `0 KR`, `0 WDT`, `0 EX`, `zw`, `oo`, `np I`, `np II`.
Podatek o innej nazwie (np. „0% Exempt”) nie trafi do właściwego pola podsumowania.

**Automatycznie.** Przy instalacji modułu i przy aktualizacji do 20.0.2.3 moduł dla każdej firmy
z polskim planem kont (`l10n_pl`):

1. przemianowuje podatki planu kont na nazwy KSeF – to ten sam podatek, konta, grupa i znaczniki
   raportu VAT zostają; nazwa zmienia się we wszystkich językach:

   | Podatek `l10n_pl` | Sprzedaż | Zakup |
   |---|---|---|
   | 23% G, 23% S | `23` | `23` |
   | 8% | `8` | `8` |
   | 5% | `5` | `5` |
   | 0% | `0 KR` | `0 KR` |
   | 0% Exempt | `zw` | `zw` |
   | 0% EU G | `0 WDT` | – |
   | 0% EX G | `0 EX` | – |

2. tworzy brakujące podatki `oo`, `np I`, `np II` (sprzedaż i zakup) jako kopię podatku `0 KR`;
3. niczego nie usuwa. Jeśli podatek o docelowej nazwie już istnieje (np. utworzony wcześniej ręcznie),
   podatek z planu kont zostaje bez zmian, a raport to odnotowuje.

Stawek historycznych `22`, `7`, `4`, `3` moduł nie tworzy.

**Ręcznie.** **XET Base → Konfiguracja → Konfiguracja Dostawców → Provider KSeF**, rekord firmy → przycisk
**Uzupełnij podatki KSeF** w nagłówku. Używaj po dodaniu nowej firmy, po wczytaniu planu kont albo gdy
ktoś zmienił nazwę podatku. Przycisk można naciskać wielokrotnie; raport pokazuje, co przemianowano,
co utworzono i co pominięto („Bez zmian” – wszystko jest na miejscu).

**Do sprawdzenia przez księgową po pierwszym uruchomieniu:**

- konta i znaczniki raportu VAT (JPK) podatków `oo`, `np I`, `np II` – są skopiowane z `0 KR`
  i zwykle wymagają zmiany,
- czy w firmie są inne podatki używane na fakturach (np. „0% EU S”, „0% EX S”, „0% Steel”) –
  takim trzeba nadać nazwę stawki KSeF ręcznie albo zastąpić je podatkami `np II`, `np I`, `oo`.

**Import faktur zakupu** dobiera podatek pozycji najpierw po nazwie równej stawce z dokumentu
(`P_12`, np. `zw`), potem po wysokości stawki.

**Uwaga przy aktualizacji u klienta:** zmiana nazw jest widoczna dla użytkowników (na fakturach
i w raportach podatek „0% Exempt” będzie się nazywał `zw`). Faktury z podatkami 0%, zw, WDT
i eksportu dostają od tej wersji właściwe pola podsumowania `P_13_6_x` i `P_13_7`.

---

## 6. Wysyłka faktury sprzedaży

Na formularzu faktury (`account.move`) dostępne są zakładki **KSeF** i
**Szablon Eksportu** oraz przyciski w nagłówku.

### 6.1. Weryfikacja

Przycisk **Wymaga Weryfikacji** generuje XML według szablonu i sprawdza go względem XSD.
Wynik:

- **Weryfikacja Poprawna** – dokument jest gotowy do wysyłki,
- **Błędy Weryfikacji POWTÓRZ** – lista błędów znajduje się w **Historii walidacji**
  na zakładce **Szablon Eksportu**; po poprawieniu danych weryfikację należy powtórzyć.

Nabywca z siedzibą za granicą i polskim NIP-em: numer na karcie kontrahenta wpisz z prefiksem `PL`. Bez prefiksu
faktura ma w XML numer VAT UE zamiast NIP; weryfikacja pokazuje wtedy ostrzeżenie, ale nie blokuje faktury.

### 6.2. Wysyłka

1. **Zatwierdź wysłanie** – tworzy log komunikacji i umieszcza fakturę w kolejce.
2. Kolejkę przetwarza zadanie CRON (co minutę). Przycisk **Wyślij Teraz** uruchamia
   przetwarzanie od razu.
3. Moduł wykonuje kolejno: uwierzytelnienie, otwarcie sesji, wysyłkę faktury,
   sprawdzenie statusu, pobranie UPO i zamknięcie sesji.

### 6.3. Status faktury w KSeF

| Status | Znaczenie |
|---|---|
| Brak procesu | faktura nie była wysyłana |
| W kolejce | oczekuje na przetworzenie |
| W trakcie wysyłki | trwa komunikacja z KSeF |
| Oczekiwanie na MF | wysłano, oczekiwanie na przetworzenie przez KSeF |
| Poświadczenie Odbioru | KSeF przyjął fakturę, UPO pobrane |
| Zaimportowany | faktura zaimportowana z KSeF albo z katalogu (LocalDir) |
| Błąd | błąd – szczegóły w logu komunikacji |
| Offline | faktura wystawiona w trybie offline |

Faktura z numerem KSeF bez pobranego UPO (np. faktura odtworzona z KSeF albo wysłana, gdy UPO nie zostało pobrane):
w **Historii komunikacji** zamiast „Potwierdzenie Odbioru” jest przycisk **Pobierz UPO**. Moduł pobiera UPO z sesji
wysyłki zapisanej w logu, a gdy jej nie zna – wyszukuje w KSeF sesję utworzoną do 1 dnia przed datą przesłania
faktury i zawierającą jej numer KSeF. Gdy się nie uda (faktura wysłana z innego systemu albo innym podmiotem, token
bez uprawnienia `InvoiceWrite` / `Introspection`, limit zapytań KSeF), przyczyna jest w powiadomieniu i w historii
faktury – pobranie można ponowić.

### 6.4. Tryb offline

Przycisk **Wystaw fakturę OFFLINE** wystawia fakturę w trybie offline KSeF
(z kodem QR offline). Zadanie CRON **Offline Monitor** (co 15 minut) sprawdza
dostępność KSeF i dosyła faktury po przywróceniu połączenia.

Przycisk jest dostępny dla zaksięgowanej faktury sprzedaży bez numeru KSeF, której jeszcze nie wysłano.
Otwiera kreator: stan KSeF z Latarni, **Rodzaj trybu OFFLINE**, **Zdarzenie KSeF (Latarnia)** i uzasadnienie.
Pola **Tryb wystawienia KSeF** nie zmienia się ręcznie – ustawia go kreator. Stan KSeF widać też nad blokiem
**Historia komunikacji** faktury sprzedaży przed wysyłką (z Latarni wskazanej w providerze KSeF); powód – po
najechaniu myszką. Wystawienie offline zapisuje w chatterze decyzję: rodzaj trybu, uzasadnienie, zdarzenie KSeF,
stan KSeF wg Latarni w chwili wystawienia i hash XML.
Wcześniejsza próba wysyłki online nie jest potrzebna: XML powstaje przy wystawieniu (te same kontrole co
**Zatwierdź wysłanie**) i od tej chwili się nie zmienia – do KSeF trafia dokładnie ten plik, a kod QR (KOD I)
jest liczony z niego. Po nieudanej próbie online wykorzystywany jest XML z tej próby.

Rodzaje trybu (wybór w kreatorze):

| Rodzaj | Kiedy | Termin dosłania (ustawa) |
|---|---|---|
| **Offline24** | KSeF działa, faktura wystawiona offline | następny dzień roboczy po wystawieniu |
| **Niedostępność KSeF – tryb offline** | planowana niedostępność ogłoszona w Latarni KSeF | następny dzień roboczy po jej zakończeniu |
| **Awaria KSeF – tryb awaryjny** | awaria ogłoszona w Latarni KSeF | 7 dni roboczych od zakończenia awarii |
| **Awaria całkowita KSeF** | awaria całkowita | bez obowiązku przesłania do KSeF |

Dla niedostępności i awarii wskaż **Zdarzenie KSeF (Latarnia)** – podpowiada się zdarzenie obejmujące datę wystawienia faktury, lista
pochodzi z Latarni wskazanej w providerze KSeF (pole **Latarnia KSeF**, domyślnie produkcyjna). Brak zdarzenia
w rejestrze – dodaj wpis ręczny (Faktury → Konfiguracja → Komunikaty Latarni KSeF). Termin dosłania wg trybu
i zdarzenia – kolejny etap; do tego czasu termin liczony jak dotąd (następny dzień roboczy).

**Weryfikacja przed wystawieniem offline:** przycisk **Wystaw fakturę OFFLINE** pojawia się dopiero po poprawnej
weryfikacji faktury (**Wymaga Weryfikacji** → **Weryfikacja Poprawna**), a XML faktury jest przy wystawieniu ponownie
sprawdzany ze schemą XSD. Cofnięcie faktury do szkicu kasuje wynik weryfikacji.

**Wydruk dla klienta:** od chwili wystawienia offline **Drukuj** i **Wyślij** dają fakturę z dwoma kodami QR:
KOD I (napis „OFFLINE”, po nadaniu numeru – numer KSeF) i KOD II (napis „CERTYFIKAT”). KOD II wymaga certyfikatu
KSeF typu Offline (Aplikacja Podatnika KSeF – osobny od certyfikatu do uwierzytelnienia), wgranego w konfiguracji KSeF
na karcie **Tryb Offline** (plik .p12 i hasło; także kreatorem **Importuj certyfikaty**). Bez ważnego certyfikatu wydruk faktury offline jest zatrzymany.
Faktura z awarii całkowitej drukuje się bez kodów QR.
Przycisk **Faktura KSeF** (wydruk z XML) działa także dla faktury offline: tworzy załącznik
`KSeF-OFFLINE-<numer faktury>.pdf` z obydwoma kodami; po nadaniu numeru KSeF powstaje osobny `KSeF-<numer KSeF>.pdf`.
Fakturę dla klienta przekazuj przez **Wyślij** – Odoo zapisuje wtedy oficjalny PDF; **Drukuj** przed **Wyślij** daje
proformę. Zapisany PDF nie zmienia się po dosłaniu faktury do KSeF (zostaje napis „OFFLINE” – tak faktura została
wystawiona).

**Termin dosłania:** zakładka KSeF pokazuje termin i jego podstawę – offline24: następny dzień roboczy po dacie
wystawienia; offline: następny dzień roboczy po zakończeniu niedostępności; awaryjny: 7 dni roboczych od zakończenia
awarii (kolejna awaria liczy termin od nowa); awaria ogłoszona w czasie dosyłania przesuwa termin na 7 dni roboczych
od jej zakończenia. Dni robocze bez weekendów i dni z listy **Księgowość → Konfiguracja → Dni ustawowo wolne
(KSeF)** – wyliczanej automatycznie, z możliwością dopisania dnia albo wyłączenia wpisu (wspólnej dla firm: wolne
dni firmy nie wydłużają terminu ustawowego). Termin jest przeliczany przy każdym przebiegu
monitora (zmiana – wpis w chatterze). Po terminie faktura nie jest wysyłana na siłę: dostaje oznaczenie i zadanie
dla osoby odpowiedzialnej; zostanie przesłana, gdy KSeF będzie dostępny. Filtry listy faktur: „KSeF: do dosłania”,
„… mija dziś”, „… przekroczony”.

**Dosłanie – przebieg:** faktura offline czeka na monitor offline (co 15 minut). Gdy Latarnia nie zgłasza
niedostępności ani awarii i udaje się uwierzytelnienie, faktura trafia do kolejki wysyłki. Błąd techniczny (brak
połączenia, sesji) – faktura wraca do oczekiwania i monitor ponowi wysyłkę. Odrzucenie przez KSeF (błąd danych) –
faktura nie jest ponawiana; w historii pojawia się wpis i zadanie „Faktura offline odrzucona przez KSeF”. W dniu
terminu dosłania – zadanie „Termin dosłania do KSeF mija dziś”.

**Korekta techniczna:** gdy KSeF odrzuci fakturę offline z powodu błędu technicznego (np. niezgodność ze
schemą, duplikat), usuń przyczynę (np. w szablonie XML) bez zmiany treści faktury, zweryfikuj fakturę i użyj
przycisku **Korekta techniczna KSeF**. Faktura zostanie wysłana ponownie ze wskazaniem faktury pierwotnej; kod QR
z pierwotnego wydruku poprowadzi klienta do poprawionej faktury. Nie dotyczy odrzucenia z powodu braku uprawnień.

**Dosłanie:** zadanie **Provider KSeF – Offline Monitor** (domyślnie włączone, co 15 minut) dosyła faktury,
gdy Latarnia KSeF nie zgłasza niedostępności ani awarii i KSeF przyjmuje uwierzytelnienie; po pobraniu komunikatów
Latarni bez trwającej awarii rusza od razu. Faktur z awarii całkowitej nie dosyła (brak obowiązku przesłania).
**Zatwierdź wysłanie** w czasie niedostępności lub awarii pyta, czy wystawić fakturę OFFLINE, czy wysłać mimo to.

**Test trybów offline:** w konfiguracji Latarni wskazanej w providerze KSeF przełącz środowisko na testowe
i pobierz komunikaty – Latarnia testowa zgłasza awarie testowe. Na providerze produkcyjnym KSeF baner ostrzega,
że korzysta z Latarni testowej. Po teście przełącz środowisko z powrotem na produkcyjne.

### 6.5. Korekta

Dla faktury z numerem KSeF dostępny jest przycisk **Korekta KSeF**, który otwiera kreator
z ustawieniami korekty: **Przyczyna korekty** (`PrzyczynaKorekty`, wymagana), **Typ skutku korekty**
(`TypKorekty` 1/2/3, wymagany, bez wartości domyślnej), **Data faktury korygującej**, **Dziennik korekt KSeF**
i **Dziennik not technicznych** (domyślnie z ustawień poniżej). Dokumenty powstają dopiero po kliknięciu
**Utwórz korektę**; **Odrzuć** zamyka kreator bez zmian.

Odoo tworzy przy tym dwa dokumenty:

- **notę techniczną** – notę kredytową na całą fakturę korygowaną, zaksięgowaną i rozliczoną
  z oryginałem (nie jest wysyłana do KSeF),
- **korektę KSeF** – nową fakturę (szkic) z wierszami „przed” i „po”, wysyłaną do KSeF.

**Ustawienia → Fakturowanie → XET Base**:

| Ustawienie | Działanie |
|---|---|
| Ukryj noty techniczne korekt KSeF | domyślnie włączone: noty techniczne nie są widoczne na listach faktur i not kredytowych; filtr **Noty techniczne KSeF** pokazuje je mimo to. Księgowanie, rozrachunki i raporty bez zmian. |
| Dziennik korekt KSeF | dziennik (typu Sprzedaż) dla korekt KSeF – osobna numeracja, np. `KOR/2026/…`; puste: dziennik faktury korygowanej |
| Dziennik not technicznych KSeF | dziennik (typu Sprzedaż) dla not technicznych; puste: dziennik faktury korygowanej |

**Zalecenie po aktualizacji do 2.21+:** ustaw oba dzienniki (dwa nowe dzienniki typu Sprzedaż,
np. „Korekty KSeF” z kodem `KOR` i „Noty techniczne KSeF” z kodem `NTK`). Bez nich nic się nie
psuje – korekty i noty trafiają do dziennika faktury korygowanej, jak przed aktualizacją – ale
ukryte noty techniczne zużywają numery not kredytowych w dzienniku faktur, więc na liście not
widać luki w numeracji (np. `RFV/2026/00004`, `RFV/2026/00006`; brakującą pokazuje filtr
**Noty techniczne KSeF**). Sekcja XET Base w ustawieniach przypomina o pustych dziennikach.

---

## 7. Import faktur zakupowych

Po włączeniu importu w providerze zadanie CRON **Schedule Import List** (co godzinę)
pobiera listę faktur z KSeF, tworzy dla każdej nowej faktury log importu, pobiera XML
i tworzy fakturę zakupową w Odoo. Faktury już zaimportowane są pomijane.

Podczas importu:

- rodzaj faktury (VAT, KOR, ZAL, ROZ, KOR_ZAL, KOR_ROZ, UPR) jest odczytywany z
  `RodzajFaktury`; gdy go brak – ze struktury dokumentu,
- adnotacje FA(3) (metoda kasowa, samofakturowanie, odwrotne obciążenie, MPP,
  procedura trójstronna, procedura marży) są przenoszone do pól faktury,
- faktura zaliczkowa (ZAL) dostaje pozycje z kwotą zaliczki według stawek VAT
  z `P_13_x`/`P_14_x` (lub z `P_15`) – tak jak na dokumencie; wiersze zamówienia
  (`ZamowienieWiersz`) trafiają na fakturę jako notatki, bez wpływu na kwoty,
- brakujący kontrahent jest tworzony na podstawie danych z XML.

Fakturę można też odtworzyć ręcznie z zapisanego pliku XML: w logu komunikacji,
na zakładce **Pliki**, przycisk **Odtwórz Fakturę z pliku XML**.

### 7.1. Import z katalogu na serwerze (LocalDir)

Faktury XML KSeF (FA(3)) mogą być importowane z katalogu na serwerze Odoo –
tym samym mechanizmem co przy pobieraniu z KSeF, różni się tylko źródło plików.

1. **XET Base → Konfiguracja → Konfiguracja Dostawców → Provider LocalDir**,
   zakładka **Import**:
   - **Ścieżka wejściowa** – katalog z plikami XML (dostępny dla użytkownika
     systemowego Odoo),
   - **Wzorzec importu** – np. `*.xml`,
   - **Szablon importu faktur** – ten sam szablon co w providerze KSeF,
   - **Import automatyczny** – włącza sprawdzanie katalogu co 15 minut,
   - **Katalog przetworzonych** / **Katalog błędów** – podkatalogi katalogu wejściowego
     (domyślnie `processed` i `error`),
   - **Usuń po imporcie** – zamiast przenosić plik do katalogu przetworzonych.
2. Konfiguracja LocalDir musi być wskazana w providerze komunikacji
   (**Konfiguracja → Dostawcy Usług**, typ LocalDir).
3. Import ręczny: przycisk **Importuj teraz** w nagłówku konfiguracji LocalDir.

Zasady:

- każdy plik tworzy log komunikacji z wynikiem importu,
- po imporcie plik trafia do `processed/`, przy błędzie do `error/`
  (komunikat błędu jest w logu komunikacji),
- duplikaty są rozpoznawane po numerze KSeF w nazwie pliku
  (np. `3313130851-20251222-010040BD5D51-78.xml`) albo po skrócie SHA-256 pliku;
  plik duplikatu trafia do `processed/` bez tworzenia faktury,
- plik, w którym sprzedawcą jest własna firma, jest odrzucany (faktura sprzedaży).
- **kilka firm w jednej bazie:** faktura trafia do firmy, na którą ją wystawiono – po NIP-ie
  nabywcy z XML (`Podmiot2`, także `Podmiot3`) albo numerze VAT UE nabywcy z innego kraju UE
  (`KodUE` + `NrVatUE`, np. firma czeska; porównywany z NIP-em firmy, także zapisanym bez kodu
  kraju – wtedy liczy się kraj firmy), nawet gdy konfiguracja LocalDir należy do innej
  firmy (wspólny katalog). Firma konfiguracji ma pierwszeństwo, gdy jej NIP pasuje. Gdy żadna
  firma w Odoo nie ma NIP-u nabywcy, plik trafia do `error/`. Import przyciskiem wymaga dostępu
  użytkownika do firmy nabywcy (cron działa bez tego ograniczenia),
- firma nabywcy nie musi mieć własnego providera KSeF: podgląd PDF faktury zakupu bierze adres
  kodu QR z providera KSeF innej firmy w bazie (bez żadnego providera – podgląd bez kodu QR),
- import ręczny lub z KSeF faktury wystawionej na inną firmę niż firma logu jest odrzucany
  z nazwą właściwej firmy.

> **Uwaga – katalogi w `/tmp`.** Przy usłudze systemd z `PrivateTmp=true` proces
> Odoo widzi własny `/tmp`, inny niż serwer – zob.
> [Usługa systemd i katalog `/tmp`](#usługa-systemd-i-katalog-tmp-provider-localdir).
> Katalogi muszą należeć do użytkownika `odoo` lub mieć dla niego prawo zapisu.
> Przycisk **Testuj konfigurację** pokazuje, czy Odoo widzi katalog, czy ma do niego
> prawa zapisu i ile plików znalazł.

---

## 8. Automatyzacja (zadania CRON)

Menu: **Ustawienia → Techniczne → Automatyzacja → Zaplanowane akcje**.

| Zadanie | Interwał | Działanie |
|---|---|---|
| Provider KSeF: Communication Queue | 1 minuta | przetwarzanie kolejki operacji KSeF |
| Provider KSeF: Schedule Import List | 1 godzina | planowanie importu faktur |
| Provider KSeF – Offline Monitor | 15 minut | dosyłanie faktur wystawionych offline |
| Latarnia KSeF – inicjowanie przebiegów | 15 minut | zakłada przebieg pobrania komunikatów Latarni KSeF dla aktywnych konfiguracji |
| Latarnia KSeF – przetwarzanie przebiegów (worker) | 1 minuta | wykonuje przebiegi Latarni (pobranie komunikatów, zapis zdarzeń) |
| Provider KSeF – Environment Health Check | 1 godzina | kontrola dostępności środowiska |
| Provider KSeF – Monitor Health Check | 1 godzina | wykrywanie zablokowanych i opóźnionych operacji |
| Provider KSeF – Communication Report | 1 dzień | raport dzienny do kontaktu alarmowego |
| Provider LocalDir: Import faktur z katalogu | 15 minut | import faktur XML z katalogów LocalDir z włączonym importem automatycznym |

### Latarnia KSeF – komunikaty o niedostępności i awariach

Latarnia KSeF (Ministerstwo Finansów) publikuje komunikaty o planowanej niedostępności i awariach KSeF.
Od zakończenia takiego zdarzenia liczy się termin dosłania faktur wystawionych offline.

1. **XET Base → Konfiguracja → Konfiguracja Dostawców → Latarnia KSeF** (administrator): utwórz konfigurację
   – nazwa, kod, **środowisko** (testowe/produkcyjne, zgodne z providerem KSeF). Przycisk **Sprawdź stan KSeF**
   pokazuje bieżący stan, **Pobierz komunikaty teraz** wykonuje pobranie od razu.
2. Włącz zadania **Latarnia KSeF – inicjowanie przebiegów** i **Latarnia KSeF – przetwarzanie przebiegów (worker)**
   (domyślnie wyłączone). Serwer Odoo musi mieć dostęp do `api-latarnia.ksef.mf.gov.pl`
   (test: `api-latarnia-test.ksef.mf.gov.pl`).
3. Każde pobranie to jeden wpis w **Logach komunikacji** (zakładka **Latarnia KSeF**: etap, wynik, liczniki,
   zdarzenia). Odpowiedź Latarni jest w zakładce danych technicznych.
4. **Faktury → Konfiguracja → Komunikaty Latarni KSeF** (kierownik księgowości): rejestr zdarzeń –
   **Planowana niedostępność** (tryb offline, dosłanie do następnego dnia roboczego po zakończeniu),
   **Awaria** (tryb awaryjny, 7 dni roboczych od zakończenia; puste pole **Koniec** – awaria trwa),
   **Awaria całkowita** (bez obowiązku przesłania faktur do KSeF). Latarnia udostępnia komunikaty tylko
   30 dni po zakończeniu – rejestr przechowuje je trwale. Gdy Latarnia nie działa, zdarzenie można dodać ręcznie.
5. **Baner stanu KSeF** na formularzu konfiguracji Latarni i na formularzu **providera KSeF** (dla jego środowiska)
   pokazuje stan w chwili otwarcia: **KSeF dostępny** (z zapowiedziami niedostępności na 7 dni), **Planowana
   niedostępność – tryb offline**, **Awaria – tryb awaryjny**, **Awaria całkowita** – z terminem dosłania faktur –
   albo **Brak aktualnych danych z Latarni** (brak konfiguracji, zadania wyłączone, dane starsze niż godzina).
6. Konfiguracja tworzy swojego providera automatycznie. Jedna konfiguracja może mieć tylko jednego providera;
   w formularzu providera typu „Latarnia KSeF” pole **Konfiguracja** pokazuje konfiguracje Latarni.
7. Zakładka **Zdarzenia** i baner dotyczą środowiska wybranego w konfiguracji; zmiana środowiska czyści ostatni
   stan KSeF. **Środowisko testowe Latarni** służy do testowania integracji – jego komunikaty (np. awaria bez
   zakończenia) nie muszą odpowiadać dostępności KSeF test; baner przypomina o tym na środowisku testowym.

---

## 9. Kontrola procesu

**XET Base → Logi komunikacji** – każda operacja (wysyłka, sprawdzenie statusu,
UPO, import) ma osobny rekord z etapem przetwarzania:

Szkic → Wygenerowano → Zwalidowano → W kolejce → Wysłano → Odebrano / Zaimportowano

oraz stanami **Błąd** i **Zastąpiony inną operacją**. Z faktury do jej logów
przechodzi się przyciskiem w nagłówku formularza.

Dane techniczne logu (tokeny sesji, treść żądań i odpowiedzi, zakładki **Payload**,
**Zaawansowane**, **Historia**) widzi wyłącznie **Administrator szablonów XET**.

**Faktury KSeF** – pierwsza pozycja w menu **Klienci** (faktury sprzedaży wszystkich rodzajów KSeF, bez not
technicznych) i **Dostawcy** (faktury zakupowe z numerem KSeF – pobrane z KSeF).

Na listach faktur (także standardowych) filtry **KSeF: VAT**, **KOR**, **ZAL**, **ROZ**, **KOR_ZAL**, **KOR_ROZ**,
**UPR**, **KSeF: korekty**, **Z numerem KSeF**, **Bez numeru KSeF** i grupowanie **Rodzaj faktury KSeF**.

Kreatory KSeF (certyfikaty, korekta, wystawienie offline, korekta techniczna, KSeF niedostępny) mają u góry
ramkę pomocy ze znakiem „?” i odnośnikiem **Dokumentacja →**.

### Biała lista VAT i MPP

Przycisk **Sprawdź na białej liście** na fakturze (widoczny zawsze; bez wybranego rachunku pokazuje komunikat) sprawdza w Wykazie podatników VAT (API Ministerstwa Finansów)
rachunek z faktury na dzień faktury: przy sprzedaży – NIP firmy i jej rachunek, przy zakupie – NIP i rachunek
dostawcy. Wynik z identyfikatorem zapytania MF (dowód sprawdzenia) trafia na zakładkę **Biała lista VAT**
faktury, do historii faktury i do rejestru **Dostawcy → Biała lista VAT** (tylko do odczytu).

**Ustawienia → Księgowość → Biała lista VAT i MPP** (per firma):

| Ustawienie | Działanie |
|---|---|
| Automatycznie – faktury sprzedaży | sprawdzenie przy zatwierdzeniu faktury sprzedaży |
| Automatycznie – faktury zakupowe | sprawdzenie przy imporcie z KSeF i przy zatwierdzeniu faktury zakupowej |
| Próg ostrzeżenia – biała lista | kwota brutto, od której faktura bez pozytywnego sprawdzenia dostaje ostrzeżenie (domyślnie 15 000) |
| Próg ostrzeżenia – MPP | kwota brutto, od której faktura z pozycjami z zał. 15 bez P_18A dostaje ostrzeżenie (domyślnie 15 000) |

Ostrzeżenia są na formularzu faktury i w oknie **Zarejestruj płatność** (faktury zakupowe) – nie blokują
zatwierdzenia ani płatności. Brak połączenia z MF zapisuje wynik „Błąd sprawdzenia” i nie przerywa importu
ani zatwierdzenia. Import z KSeF przypisuje fakturze rachunek dostawcy z XML (pierwszy
`Platnosc/RachunekBankowy/NrRB`; brakujący rachunek zakłada u dostawcy). Filtry na listach faktur:
**Biała lista: brak pozytywnego sprawdzenia**, **MPP: zał. 15 bez P_18A**.

Faktura bez rachunku: przycisk sprawdza sam NIP (status VAT podmiotu: czynny / zwolniony / niezarejestrowany,
z identyfikatorem zapytania MF). Ostrzeżenie progu zostaje – bez rachunku nie da się potwierdzić rachunku.

**MPP:** znacznik **Zał. 15 (MPP)** na produkcie (zakładka księgowa, obok podatków) albo na pozycji faktury.
Ostrzeżenie MPP podpowiada czynność: sprzedaż – ustawić „Mechanizm podzielonej płatności (MPP)” = 1 na zakładce
KSeF; zakup – zapłacić w MPP; pozycje z produktem z zał. 15 bez znacznika – zaznaczyć „Zał. 15 (MPP)”.

---

## Diagnostyka i logi

Moduł zapisuje w logu serwera Odoo na poziomie `INFO` wyłącznie zdarzenia biznesowe:
wysłanie faktury, uwierzytelnienie, pobranie UPO, import faktur, utworzenie faktury
lub kontrahenta, wysłane powiadomienia. Szczegóły techniczne (kolejne kroki, renderowanie
szablonu, dane pośrednie) są zapisywane na poziomie `DEBUG`.

Włączenie szczegółów tylko dla modułu:

	odoo-bin ... --log-handler=odoo.addons.hfb_xmlmap_exporter:DEBUG

Przy poziomie `DEBUG` moduł zapisuje też pliki diagnostyczne wywołań klienta Java
w katalogu `/tmp/odoo_ksef_debug` (uprawnienia tylko dla właściciela procesu Odoo).

Tokeny KSeF, certyfikaty, hasła i klucze API są maskowane (`***`) w logu serwera,
w plikach diagnostycznych i w podglądzie treści żądania w logu komunikacji.

---

## 11. Rozwiązywanie problemów

| Objaw | Przyczyna i rozwiązanie |
|---|---|
| Błąd uwierzytelnienia | Sprawdź NIP firmy, certyfikat AUTH, hasło keystore i zgodność środowiska (test/produkcja) z certyfikatem. |
| `Brak NIP firmy w konfiguracji KSeF` | Uzupełnij **NIP Firmy** (10 cyfr) w providerze. |
| Błąd szyfrowania lub sesji | Pobierz ponownie **Klucz publiczny MF** przyciskiem **Pobierz klucze publiczne MF**. |
| **Błędy Weryfikacji** na fakturze | Lista błędów w **Historii walidacji**; uzupełnij dane faktury (np. NIP i adres kontrahenta) lub mapowanie w szablonie. |
| Błąd stawki VAT (`P_12`) albo brak pola `P_13_x` w XML | Nazwa podatku na pozycji nie jest stawką KSeF – [5.7. Podatki KSeF](#57-podatki-ksef): przycisk **Uzupełnij podatki KSeF** albo zmiana nazwy podatku. |
| Brak połączenia z KSeF | Sprawdź dostęp z serwera: `curl -I https://api-test.ksef.mf.gov.pl/api/v2` oraz ustawienia proxy i zapory. |
| Faktura długo w stanie „Oczekiwanie na MF” | UPO nie jest jeszcze gotowe – moduł ponawia sprawdzenie zgodnie z **Opóźnieniem sprawdzania statusu**. |
| `JAR file not found` | Patrz [JAVA-CLIENT.md](JAVA-CLIENT.md). |

---

## 12. Struktura repozytorium

	hfb_xmlmap_exporter
	├── bash/        – skrypty pomocnicze
	├── data/        – szablony XET (JSON) i dane początkowe
	├── docs/        – dokumentacja
	├── i18n/        – tłumaczenia
	├── models/      – modele Odoo (silnik XET, providery, KSeF)
	├── reports/     – raport PDF faktury KSeF (FA(3))
	├── security/    – grupy i uprawnienia
	├── static/      – opis modułu, grafika, źródła klienta Java
	├── tests/       – testy
	├── views/       – widoki, menu, zadania CRON
	└── wizard/      – kreatory

---

## 13. Wsparcie i licencja

- Dokumentacja techniczna KSeF: https://www.gov.pl/web/ksef/dokumentacja-techniczna
- Zgłoszenia: https://github.com/Hadron4biz/hfb_xmlmap_exporter/issues
- Kontakt: Hadron for Business sp. z o.o., info@hadronforbusiness.com

Licencja: **AGPL-3** – szczegóły w pliku [LICENSE.md](LICENSE.md).
Historia zmian: [docs/changelog.md](docs/changelog.md).
