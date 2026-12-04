# Changelog

## [16.1.20] – 2026-12-04

Wersja modułu: `16.1.20`. Bez migracji. Zgłoszenie #20.

### Duplikat faktury

- KSeF zgłasza duplikat (ten sam numer faktury u tego samego sprzedawcy) w statusie **faktury**
  (kod 440), a sesja dostaje 445 „Błąd weryfikacji, brak poprawnych faktur”. Dotąd moduł
  przy backendzie Python uznawał każdy duplikat za sukces, a przy backendzie Java pokazywał tylko
  ogólny błąd 445.
- Teraz (oba backendy): duplikat to sukces tylko przy **ponownej wysyłce tej samej faktury** –
  faktura ma już numer KSeF z wcześniejszej wysyłki i jest to numer wskazany przez KSeF.
  W każdym innym przypadku błąd „Duplikat faktury – numer … jest już w KSeF” z numerem
  istniejącej faktury w KSeF.
- Backend Java: moduł czyta listę odrzuconych faktur (`data.failedInvoices`) zwracaną przez
  `ksef-check-status.jar` z gałęzi 2.0 klienta (`xet-ksef-java-client`); komunikat zawiera
  numer faktury, kod i opis KSeF. Starszy klient (bez listy) – jak dotąd błąd z kodem sesji.

### Ponowne „Wyślij” na zakończonym logu

- Przycisk ręcznej wysyłki na logu zakończonym błędem (`ksef_operation = failed`) uruchamiał
  krok KSeF, który nie istnieje: komunikat (np. o duplikacie) był zastępowany przez
  „Retry 1/3 in 5min: Unknown KSeF operation: failed”. Teraz ręczne wywołanie pomija logi
  zakończone (`completed`, `failed`) – komunikat zostaje. Ponowna wysyłka – z faktury
  (nowy log komunikacji).

### Oś faktury: „Przyjęcie przez KSeF”

- Krok był zielony („Przyjęto przez KSeF”) po każdym udanym odczycie statusu – także gdy KSeF
  fakturę odrzucił (sesja 445, faktura 440 „Duplikat faktury”). Teraz decyduje kod statusu
  KSeF: 200 – przyjęto, kod błędu – „Błąd przyjęcia przez KSeF”, przetwarzanie w toku – krok bez
  zmian. Duplikat przy ponownej wysyłce tej samej faktury – przyjęto. Oba backendy.

### UPO: usunięty martwy namespace

- Odczyt `NumerKSeFDokumentu` z pobranego UPO miał drugą próbę z przykładową przestrzenią nazw
  (`http://crd.gov.pl/wzor/2023/12/13/12648/`), która nie pasuje do żadnej wersji UPO. Usunięta –
  numer jest szukany po nazwie elementu, niezależnie od wersji (KSeF zwraca domyślnie UPO v4-3).
  Bez zmiany działania.

### Testy

- `tests/uzytkowe/test_komunikacja_ksef.py`: sesja 445 bez listy faktur, duplikat nowej faktury
  (błąd), ponowna wysyłka tej samej faktury (sukces), duplikat z innym numerem KSeF (błąd),
  ręczna wysyłka zakończonego logu nie uruchamia kroku KSeF, krok osi „Przyjęcie przez KSeF”
  wg kodu statusu (445, 440, ponowna wysyłka, 200, w toku, status faktury backendu Python).

## [16.1.19] – 2026-12-04

Wersja modułu: `16.1.19`. Bez migracji. Zgłoszenie #20.

### Poprawki

- Odrzucenie faktury przez KSeF (status sesji np. 445 „Błąd weryfikacji, brak poprawnych faktur”)
  kończyło się komunikatem „Wrong value for communication.log.operation: 'check_status'”, a opis
  błędu KSeF przepadał. Moduł przekazywał do pola `operation` wartość spoza listy – teraz
  `status`. Dotyczy każdego backendu (Java i Python).
- `restore_invoice` (odtworzenie faktury zakupowej po imporcie): wynik zawierał datę jako obiekt,
  przez co odpowiedź nie była zapisywana jako JSON („JSON parse error”, „Attempted to handle success
  for already completed operation”). Data jest teraz tekstem ISO. Faktura zakupowa powstawała
  poprawnie także wcześniej.

### Testy

- `tests/uzytkowe/test_komunikacja_ksef.py`: wynik `restore_invoice` zapisywalny jako JSON;
  każde `mark_error(..., operation=...)` w kodzie modułu używa wartości dozwolonej dla pola `operation`.

## [16.1.18] – 2026-12-04

Wersja modułu: `16.1.18`. Bez migracji – zmiany tylko w plikach dokumentacji i opisu modułu.

### Klient Java – osobny projekt

- Usunięty katalog `static/src/java` (kod źródłowy klienta Java). Był to stary etap klienta
  (argumenty wiersza poleceń, bez `--json-input`), niezgodny z wywołaniem z modułu, i nie dawał
  się zbudować (układ katalogów niezgodny z `build.gradle.kts`, brak `gradlew`).
- Klient Java jest rozwijany jako osobny projekt:
  https://github.com/Hadron4biz/xet-ksef-java-client
- `JAVA-CLIENT.md` opisuje teraz tylko to, czego oczekuje moduł: Java 17, katalog plików JAR
  (domyślnie `/opt/ksef/client/`), wywołanie `--json-input -out stdout`, lista plików JAR,
  certyfikaty AUTH i SIGN, zalecane uprawnienia (Odoo czyta pliki JAR, ale nie może ich zapisać).
- Backend **Java Client** jest nadal w pełni obsługiwany – kod modułu bez zmian.

### Opis modułu

- `static/description/index.html`: zamiast „dołączony klient Java” – klient Java jako osobny
  projekt z linkiem. Poprawione zdanie, że Odoo i XET nie przechowują kluczy i nie podpisują:
  certyfikaty i tokeny są w konfiguracji providera w bazie Odoo, a podpis wykonuje klient Java
  albo (backend Python) sam moduł.

## [16.1.17] – 2026-12-03

Zmienia zapis liczb w XML wysyłanym do KSeF (niżej). Zgłoszenie #3.

### Formatowanie wartości według typów XSD (z 20.0)

- Wartości w XML są formatowane jak na 18.0–20.0 (`models/xml_xsd_value_formatter.py`): pierwszeństwo
  ma `pattern` typu XSD, potem typ bazowy (`xsd:decimal`, `xsd:date` …), a dla węzła bez typu –
  opcje formatowania węzła.
- Dotąd 16.0 rozpoznawało nazwy typów `TKwota`, `TProcent`, `TIlosc`, których schema FA(3) nie ma,
  i obcinało zera: kwoty `20.00` → `20`, ilości `2.0` → `2`. Teraz kwoty zostają z dwoma miejscami
  po przecinku (`20.00`, `-20.00`), ilości i ceny jak w 20.0 (`2.0`, `10.0`). Oba zapisy są zgodne ze
  schemą; XML z 16.0 jest teraz taki sam jak z 20.0 (wspólne wzorce w `tests/data/wzorce/`).
- Węzeł `xml.export.node`: nowe pola `fmt_decimal_precision_enabled`, `fmt_decimal_rounding`
  (precyzja i zaokrąglanie dla węzłów bez typu XSD; domyślnie wyłączone).
- Poprawka względem 20.0: brakujący import `time` (węzeł `xsd:dateTime` z wartością typu data).

### Testy

- Włączone testy oznaczone dotąd „DO PRZENIESIENIA NA 16.0”: `test_vat_jedna_pozycja`,
  `test_vat_trzy_pozycje`, `test_korekta_ceny_zgodna_z_xsd_i_wzorcem`; `P_13_7` w teście podatków
  porównywane jako `100.00`. Razem 45 testów.

## [16.1.16] – 2026-12-03

Aktualizacja uruchamia migrację, która **zmienia nazwy podatków** (niżej). Zgłoszenie #9.

### Podatki KSeF

- Stawkę w XML (`P_12`, `P_13_x`) identyfikuje nazwa podatku zgodna z typem `TStawkaPodatku`
  z definicji typów szablonu: `23`, `8`, `5`, `0 KR`, `0 WDT`, `0 EX`, `zw`, `oo`, `np I`, `np II`.
- Przy instalacji, aktualizacji i z przycisku **Uzupełnij podatki KSeF** (konfiguracja KSeF)
  moduł dla firm z polskim planem kont przemianowuje podatki `l10n_pl` (ten sam rekord – konta,
  grupa i znaczniki raportu VAT zostają): „VAT-23%”, „VAT usł-23%” → `23`, „VAT-8%” → `8`,
  „VAT-5%” → `5`, „VAT-0%” → `0 KR`, „VAT-ZW” → `zw`, „Dost tow. unia” → `0 WDT`, „Eksp Tow” → `0 EX`
  (po stronie zakupu odpowiednio `23`, `8`, `5`, `0 KR`, `zw`), i tworzy brakujące `oo`, `np I`,
  `np II` na wzór `0 KR` – **konta i znaczniki raportu VAT do sprawdzenia przez księgową**.
  Niczego nie usuwa; stawek historycznych nie tworzy.
- Import faktur zakupu szuka najpierw podatku o nazwie równej stawce z XML (`P_12`).
- Szablon `templates/ksef-fa3-uniwersalny.xet.json`: `P_19A` (podstawa zwolnienia) bez pola
  `invoice_legal_notes`, którego Odoo 16 nie ma – faktura z podatkiem `zw` dawała błąd wyrażenia.
  Wartość: „art. 43 ust. 1 ustawy o VAT”.
- Skutek dla XML: faktury z podatkami 0%, zw, WDT i eksportu dostają właściwe pola `P_13_6_x`,
  `P_13_7` (wcześniej szablon nie rozpoznawał nazw z planu kont `l10n_pl`).
- Dokumentacja: `USER_GUIDE_🍀.md` – Krok 5 „Podatki KSeF” i błąd stawki VAT w „Rozwiązywaniu problemów”.

### Testy

- `tests/konfiguracja/test_podatki_ksef.py` – 5 testów. Razem 45 testów.

## [16.1.15] – 2026-12-02

Aktualizacja nie wymaga migracji danych (wystarczy restart).

### UPO

- „UPO KSeF (pobierz)” i podgląd UPO kończyły się komunikatem „Brak załącznika UPO.”, mimo że UPO
  było pobrane: załącznik zapisywany po sprawdzeniu statusu miał nazwę `UPO.xml` bez typu
  (Odoo rozpoznawało `text/plain`), a wyszukiwanie wymagało `UPO_…` i `application/xml`. Teraz
  najpierw zapisywany jest numer KSeF faktury, a UPO dostaje nazwę `UPO_<numer KSeF>.xml` i typ
  `application/xml`. Pobranie działa też dla faktur wysłanych wcześniej (`UPO.xml`, `text/plain`).
- Ten sam błąd zgłoszony na 20.0 (tam `UPO_False.xml`); drugi błąd z tego zgłoszenia (przycisk
  „Faktura KSeF” bez roli Administrator) na 16.0 nie występuje.

### Testy

- `tests/uzytkowe/test_upo_i_podglad.py` – 3 testy (UPO po sprawdzeniu statusu, UPO zapisane przed
  poprawką, podgląd faktury KSeF przez księgową bez roli Administrator). Razem 40 testów.

## [16.1.14] – 2026-12-02

Aktualizacja nie wymaga migracji danych (wystarczy restart).

### Korekta KSeF

- Rodzaj korekty zgodny z rodzajem faktury korygowanej (FA(3)): korekta faktury zaliczkowej
  dostaje `KOR_ZAL`, korekta faktury rozliczeniowej – `KOR_ROZ`, pozostałe – `KOR`. Dotąd każda
  korekta miała `KOR` (jak w 18.0–20.0). Utworzone wcześniej korekty bez zmian.

## [16.1.13] – 2026-12-02

Wymaga aktualizacji modułu (widok providera). Bez migracji danych.

### Szablon eksportu z konfiguracji providera (jak w 18.0–20.0)

- Pole providera **Szablon eksportu faktur** (dotąd „Domyślny szablon”, niewidoczne w formularzu)
  wskazuje szablon wstawiany na nowe faktury sprzedaży – wystawione ręcznie (widoczny w formularzu
  „Nowa” przed zapisem), z zamówień i duplikaty. Noty korygujące i faktury zakupu – bez szablonu.
- **Korekta KSeF** dostaje szablon providera, przez którego wysłano fakturę korygowaną; bez niego
  – providera firmy, w ostateczności szablon faktury korygowanej. Dotąd korekta była bez szablonu
  (komunikat „Brak przypisanego szablonu eksportu XML” przy weryfikacji).
- Na 16.0 provider nie ma pola firmy – firma providera to firma z jego konfiguracji (np. KSeF);
  konfiguracja bez firmy (LocalDir) obowiązuje we wszystkich firmach. Pierwszeństwo ma KSeF.
- Opis: `USER_GUIDE_🍀.md` (Krok 4).

## [16.1.12] – 2026-12-02

Aktualizacja nie wymaga migracji danych (wystarczy restart). Faktury zaimportowane wcześniej
nie są poprawiane – sprawdź ilości w zaimportowanych fakturach zakupu z więcej niż jedną sztuką.

### Import faktur zakupu

- Ilość pozycji czytana z `P_8B` (FA(3)). Wcześniej czytana z `P_10` (kwota rabatu), więc każda
  pozycja dostawała ilość 1, a faktura – zaniżoną kwotę (np. 2 × 10,00 zaimportowane jako 10,00).
- Rabat kwotowy `P_10` przeliczany na rabat % pozycji – wartość pozycji zgodna z `P_11`.
- Status obsługi „Zaimportowany” zostaje po imporcie (faktura powiązana z logiem importu);
  wcześniej wracał do „Brak procesu”.

## [16.1.11] – 2026-12-02

Bez zmian w działaniu modułu (aktualizacja nie jest potrzebna). Testy automatyczne i CI.

### Testy

- Testy automatyczne przeniesione z gałęzi 20.0 (37 testów w grupach `hfb_ksef_konfiguracja`,
  `hfb_ksef_uzytkowe`, `hfb_ksef_logika`), dostosowane do Odoo 16. Uruchamianie:
  `tests/docker/testy.sh 16`, opis w `tests/README.md`.
- GitLab CI (`.gitlab-ci.yml`): testy przy każdym pushu; do GitLaba trafia tylko wynik, procent
  pokrycia i `junit.xml` – bez logów i raportów.
- 14 testów sprawdza funkcje wersji 2.x, których 16.0 jeszcze nie ma – są pomijane z opisem
  „DO PRZENIESIENIA NA 16.0” (szablon eksportu providera, rodzaj korekty, numeracja `NrWierszaFa`,
  formatowanie liczb wg XSD, pozycje zamówienia na fakturze ZAL).
- Testy wykryły dwa błędy importu 16.0 – poprawione w 16.1.12.
- W Odoo 16 podatek faktury zaliczkowej z zamówienia wybiera się w kreatorze (pole „Podatki”);
  bez niego zaliczka procentowa liczona jest od brutto i nie ma VAT. Testy ZAL ustawiają podatek
  tak jak użytkownik.

### Szablony

- `templates/ksef-fa3-uniwersalny.xet.json` – szablon uniwersalny FA(3) (VAT, KOR, ZAL, ROZ
  i import zakupów) w wersji dla Odoo 16: wyrażenia bez pól z Odoo 17+ (`delivery_date`,
  `invoice_currency_rate`) i z polami pozycji zamówienia Odoo 16 (`product_uom`, `tax_id`).
  Opis w `templates/README.md`. Szablony w `data/` bez zmian.

## [16.1.10] – 2026-12-01

Aktualizacja nie wymaga migracji danych (wystarczy restart). Faktury zaimportowane
wcześniej nie są poprawiane – fakturę ROZ w wersji roboczej usuń i zaimportuj ponownie.

### Import faktur zakupu

- Kwota VAT dopasowana do dokumentu (`P_14_1`–`P_14_4`), gdy różnica na stawkę nie przekracza
  0,05 – linia podatku dostaje kwotę z faktury, zobowiązanie przelicza Odoo, wpis w historii.
  Nabywca odlicza VAT wykazany w fakturze (art. 86 ust. 2 pkt 1 lit. a ustawy o VAT);
  w fakturze zaliczkowej VAT liczony jest „w stu” od brutto (art. 106f ust. 1 pkt 3), więc
  VAT wyliczony od netto różnił się o grosz (np. 175,03 zamiast 175,02). Większa różnica –
  tylko ostrzeżenie. Faktury VAT, ZAL i ROZ w walucie firmy; korekty bez zmian.
- Faktura rozliczeniowa (ROZ): linie „Rozliczenie zaliczki – stawka X% (KSeF: …)”. Pozycje
  `FaWiersz` obejmują całą dostawę (art. 106f ust. 3), a `P_13_x`/`P_14_x`/`P_15` – kwotę po
  odjęciu zaliczek. Wcześniej faktura dostawała pełną wartość zamówienia, a VAT z zaliczek
  był odliczany drugi raz (np. 1170,00 zamiast 234,00 przy zaliczce 936,00). Rozliczenie na
  stawkę = netto pozycji − `P_13_x`; linia ujemna z tym samym podatkiem, konto z pozycji
  zaimportowanej faktury ZAL (przy jej braku konto domyślne i ostrzeżenie). Stawki 23/8/5/4%.
- Ostrzeżenie w historii, gdy kwota do zapłaty różni się od `P_15` (faktury VAT, ZAL, ROZ).
- Powiązanie ROZ z fakturami zaliczkowymi tylko w tej samej firmie i stronie obrotu
  (ROZ zakupu → ZAL zakupu, bez anulowanych); wpis „Przekazono informacje o fakturach
  zaliczkach” tylko przy fakturach z odwołaniem do zaliczek.

## [16.1.9] – 2026-12-01

Aktualizacja nie wymaga migracji danych (wystarczy restart).

### Podgląd „Faktura KSeF”

- PDF zapisywany jako załącznik faktury `KSeF-<numer KSeF>.pdf` i otwierany z załącznika –
  jak w 18.0–20.0. Wcześniej w Odoo 16 plik pobierał się pod nazwą raportu
  („Faktura KSeF (debug).pdf”), bo wydruk z parametrem `data` nie przekazuje ID faktury
  i nie używa wzorca nazwy `print_report_name`.
- Kolejne kliknięcie otwiera zapisany załącznik bez ponownego generowania; żeby
  wygenerować PDF od nowa, trzeba usunąć załącznik.
- Log podglądu bez treści XML (poziom DEBUG zamiast INFO).

## [16.1.8] – 2026-12-01

Aktualizacja wymaga aktualizacji modułu (widok); nie zmienia danych.

### Formularz faktury

- Przycisk „Faktura KSeF” (podgląd PDF z XML KSeF) widoczny na każdej fakturze z numerem
  KSeF, także na fakturze sprzedaży i korekcie sprzedaży – jak w 18.0–20.0. Wcześniej
  tylko na fakturach zakupu.

## [16.1.7] – 2026-12-01

Aktualizacja wymaga aktualizacji modułu (nowe pola i widok); nie zmienia istniejących danych.

### Historia komunikacji na formularzu faktury

- Panel „Historia komunikacji” (jak w 18.0–20.0) po prawej stronie, obok numeru faktury,
  widoczny, gdy faktura ma szablon eksportu. Cztery etapy: Weryfikacja, Wysłanie do KSeF,
  Przyjęcie przez KSeF, Potwierdzenie Odbioru – każdy z datą i stanem (poprawnie / błąd).
- Nowe pola na fakturze: `xsd_validation_date` (ustawiana przy każdym wyniku weryfikacji),
  `ksef_sent_state`, `ksef_accepted_state`/`_date`, `ksef_upo_state`/`_date`
  (`models/ksef_timeline_helpers.py`). Stany zapisują backend Python
  (`send_invoice`, `check_invoice_status`), backend Java i pobranie UPO.
- Faktury wysłane przed aktualizacją pokazują etapy jako niewykonane – stany nie są
  odtwarzane wstecz.

### Inne

- Manifest: usunięty drugi klucz `"assets": {}`, który wyłączał zasoby modułu;
  usunięty z zasobów `reload_after_notification.js` (składnia Odoo 17+, nie działa w 16).

## [16.1.6] – 2026-11-30

Aktualizacja nie wymaga migracji danych.

### Faktura wystawiona samemu sobie

- Weryfikacja i eksport blokują fakturę sprzedaży (i korektę), w której nabywca ma ten
  sam NIP co sprzedawca – faktura wystawiona samemu sobie nie dokumentuje sprzedaży.
  Reguła działa przed generowaniem XML i walidacją XSD; negatywny wynik trafia do
  historii walidacji (metoda `_ksef_business_errors` na fakturze).
- Import KSeF odrzuca fakturę, w której sprzedawcą jest firma importująca (firma
  z konfiguracji providera KSeF).
- Sprawdzenie, czy faktura była już zaimportowana, obejmuje tylko faktury zakupu
  (`in_invoice`, `in_refund`) tej firmy – wcześniej import mógł uznać za duplikat
  fakturę sprzedaży z tym samym numerem KSeF.

### Inne

- `.gitignore`: `__pycache__/` i `*.pyc`.

## [16.1.5] – 2026-11-30

Aktualizacja uruchamia migrację: usuwa starą nazwę i podsumowanie modułu zapisane w innych
językach (np. pl_PL), żeby w Aplikacjach była widoczna nowa nazwa.

### Opis modułu

- Nazwa „XET Base – integracja KSeF, XML i EDI” i nowe podsumowanie (jak w 18.0–20.0).
- Nowa ikona (256×256), baner i strona opisu z grafiką XET Base KSeF 2.0 i filmem
  instruktażowym; treść dostosowana do 16.0 (LocalDir – eksport do katalogu).

## [16.1.4] – 2026-11-30

Aktualizacja nie wymaga migracji danych.

### Import faktury zaliczkowej (ZAL)

- Kwoty faktury zakupu zawsze z podsumowania `P_13_x`/`P_14_x` (lub `P_15`), czyli kwota
  zaliczki z dokumentu: jedna pozycja „Zaliczka – stawka X%” na stawkę VAT. Wcześniej, gdy
  plik zawierał `ZamowienieWiersz`, pozycje powstawały z wierszy zamówienia – faktura
  dostawała wartość całego zamówienia zamiast zaliczki (poprawnie tylko przy zaliczce 100%).
- `ZamowienieWiersz` trafiają na fakturę jako notatki (opis, ilość, cena, wartość netto,
  stawka), bez wpływu na kwoty. `WartoscZamowienia` jak dotąd w `ksef_order_value`.
- ZAL bez `ZamowienieWiersz` (zmiana z 24.11, wcześniej nieopisana): kwota zaliczki
  odtwarzana z `P_13_x`/`P_14_x`, a przy ich braku jedna pozycja z `P_15`.
- Korekta faktury zaliczkowej (KOR_ZAL) – import bez zmian (pozycje z `ZamowienieWiersz`).

## [Unreleased]

### Added

#### communication.provider.ksef

- Dodano pole `api_backend` (Selection: `java | python`)
  - Umożliwia wybór klienta API KSeF.
  - Domyślna wartość: `java`.

---

#### communication.log

Dodano wsparcie dla danych kryptograficznych sesji oraz technicznych statusów API.

Nowe pola:

- `ksef_session_key` (Binary)  
  Klucz sesji AES-256 wykorzystywany do szyfrowania faktur (backend Python).

- `ksef_session_iv` (Binary)  
  Wektor inicjujący (IV) dla szyfrowania AES.

- `ksef_http_status` (Integer)  
  Kod odpowiedzi HTTP zwracany przez API KSeF.

- `ksef_api_status_code` (Integer)  
  Kod statusu logicznego zwracany przez API KSeF.

- `ksef_api_status_message` (Text)  
  Szczegółowy komunikat odpowiedzi API KSeF.

- `ksef_sent_datetime` (Datetime)  
  Data i czas skutecznego przesłania dokumentu do KSeF.

---

### Architecture

- Zachowano istniejący mechanizm powiązania dokumentu:
  - `document_model`
  - `document_id`
  - `import_move_id`

- Nie wprowadzono duplikacji pól:
  - `ksef_reference_number`
  - `ksef_session_token`
  - `ksef_invoice_number`
  - `ksef_number` (account.move)
  - `ksef_sent_date` (account.move)

- Tokeny (access/refresh) pozostają przechowywane na poziomie firmy.
- `communication.log` pozostaje źródłem prawdy dla stanu procesu KSeF.
- Pola w `account.move` pełnią funkcję odzwierciedlenia biznesowego.

---

### Technical Notes

Zmiany przygotowują system do:

- obsługi backendu Python (pełnej lub hybrydowej),
- rozdzielenia statusów HTTP i statusów logicznych API,
- bezpiecznej obsługi równoległych sesji,
- spójnego modelu retry i harmonogramowania.


