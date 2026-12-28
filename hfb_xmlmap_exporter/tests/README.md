# Testy automatyczne hfb_xmlmap_exporter

Testy sprawdzają, że moduł instaluje się poprawnie, generuje XML faktur zgodny ze schemą KSeF FA(3)
i z zatwierdzonymi wzorcami, poprawnie importuje faktury zakupowe i stosuje ustawienia providera.
Działają bez połączenia z KSeF i bez dostępu do instancji klientów – w jednorazowym Odoo
z bazą w pamięci, lokalnie (Docker) i w GitLab CI przy każdym pushu.

Spis treści

1. [Szybki start](#1-szybki-start)
2. [Co jest testowane](#2-co-jest-testowane)
3. [Uruchamianie lokalne](#3-uruchamianie-lokalne)
4. [Jak czytać wynik](#4-jak-czytać-wynik)
5. [Pisanie testów](#5-pisanie-testów)
6. [Wzorce XML](#6-wzorce-xml)
7. [Pokrycie kodu](#7-pokrycie-kodu)
8. [GitLab CI](#8-gitlab-ci)
9. [Runner GitLaba](#9-runner-gitlaba)
10. [Rozwiązywanie problemów](#10-rozwiązywanie-problemów)
11. [Inne wersje Odoo](#11-inne-wersje-odoo)

---

## 1. Szybki start

Wymagany Docker z `docker compose`, a użytkownik w grupie `docker` (patrz
[Rozwiązywanie problemów](#10-rozwiązywanie-problemów), jeśli pojawia się „permission denied”).

```bash
cd tests/docker
./testy.sh 20                 # wszystkie testy modułu na Odoo 20 (~2 min, pierwszy raz dłużej)
```

Na końcu skrypt pokazuje podsumowanie, np. `0 failed, 0 error(s) of 55 tests`, i kończy się kodem
0 (sukces) albo różnym od zera (błąd).

**Raport:** `tests/docker/wyniki/raport-20.html` – otwórz w przeglądarce (jeden plik: wyniki, czasy,
znane błędy, a po `POKRYCIE=1` także pokrycie kodu). Pełny log: `tests/docker/wyniki/odoo20-<data>.log`.

> **Logi i raporty testów nigdy nie trafiają do gita ani do GitLaba.** `tests/docker/wyniki/`
> jest w `.gitignore`; CI wysyła do GitLaba wyłącznie wynik, procent pokrycia i listę testów
> ([rozdział 8](#8-gitlab-ci)). Nie dodawaj plików z `wyniki/` do commitów ani do zgłoszeń
> w GitLabie.

**Zasada zespołu:** przed każdą zmianą kodu, która nie powinna zmieniać działania (refaktoring,
porządki), najpierw uruchom testy – a jeśli zmieniany fragment nie ma testu, najpierw go dopisz
(utrwal obecne zachowanie, np. wzorcem XML). W opisie commita podaj, które testy przeszły.

---

## 2. Co jest testowane

Testy są podzielone na grupy (tagi Odoo). Każdą grupę można uruchomić osobno.

| Grupa (tag) | Katalog | Co sprawdza |
|---|---|---|
| `hfb_ksef_konfiguracja` | `konfiguracja/` | stan po instalacji (zadania cykliczne), import szablonu z `templates/`, zgodność XML ze schemą, szablon eksportu z konfiguracji providera |
| `hfb_ksef_uzytkowe` | `uzytkowe/` | scenariusze użytkownika: faktura VAT (wzorce XML, numeracja pozycji), korekta KSeF, zaliczka ZAL i faktura końcowa ROZ, import faktur zakupowych (VAT, ZAL+ROZ, KOR, duplikaty) |
| `hfb_ksef_logika` | `logika/` | funkcje bez interfejsu: termin dosłania faktury offline, rodzaj korekty (KOR / KOR_ZAL / KOR_ROZ) |

Wszystkie testy mają też wspólny tag `hfb_ksef`.

| Plik | Testy |
|---|---|
| `konfiguracja/test_instalacja.py` | zadania cykliczne po instalacji |
| `konfiguracja/test_szablony.py` | import szablonu, FA(3), XSD, `P_7`, `P_12` |
| `konfiguracja/test_provider.py` | szablon eksportu providera: nowa faktura, formularz „Nowa”, nota, zakup, inna firma; kreator certyfikatów (2.57): bez wyboru backendu, tylko Import i Odrzuć, walidacja plików i hasła .p12, import AUTH nie usuwa OFFLINE i nie zmienia backendu, import z OFFLINE, zamienione i wygasłe certyfikaty, podpowiedź bez „XAdES tylko w Javie”; zakładki konfiguracji (kolejność, bez Sesja KSeF v2) i uprawnienia tokenu (zaślepka); dane certyfikatów (2.58): brak, po imporcie, wygasa, zły typ i hasło, identyfikator tylko dla administratora; odczyt jak formularz (`bin_size=True`) i plik, który nie jest .p12 (2.59); nazwa XET Base: menu główne, podpis SystemInfo „Odoo XET Base” w szablonie, aktualizacja dawnego podpisu (bez nadpisywania własnego) |
| `konfiguracja/test_pomoc_i_listy.py` | pomoc kontekstowa (2.61): blok `.o_hfb_pomoc` w kreatorach KSeF z odnośnikiem do istniejącego pliku, dziennik not niewidoczny w kreatorze korekty; filtry i grupowanie wg rodzaju KSeF (faktury i zakupy), menu „Faktury KSeF” pierwsze w Klienci i Dostawcy, lista sprzedaży bez not technicznych |
| `uzytkowe/test_biala_lista.py` | biała lista VAT (odpowiedzi MF podstawione, bez sieci): TAK, NIE, błąd MF, brak sieci, rachunek zagraniczny bez zapytania, zmiana rachunku zeruje stan, tryb automatyczny wg przełącznika, brak sieci nie blokuje zatwierdzenia, progi ostrzeżeń (biała lista, MPP), import z KSeF przypisuje rachunek z `NrRB` i sprawdza, ostrzeżenie w oknie płatności, rejestr tylko do odczytu | 2.64: sam NIP bez rachunku (czynny, zwolniony, brak w wykazie), ostrzeżenie progu bez rachunku, MPP ze znacznika produktu z sugestiami, pole na produkcie |
| `konfiguracja/test_szablony.py` (2.62) | `test_import_odtwarza_zalezne_xsd`: po imporcie szablonu z JSON są 3 zależne pliki XSD, schema wczytuje się bez sieci |
| `konfiguracja/test_podatki_ksef.py` | podatki o nazwach z `TStawkaPodatku`: przemianowanie podatków l10n_pl, utworzenie brakujących, drugie uruchomienie bez zmian, faktura `zw` w XML, przycisk w konfiguracji (#9) |
| `uzytkowe/test_wzorce_xml.py` | XML VAT = wzorzec, numeracja pozycji, faktura do własnej firmy zablokowana, P_7 z nazwy produktu przy pustym opisie pozycji, pozycja bez nazwy zablokowana |
| `uzytkowe/test_korekta.py` | Korekta KSeF (warunki, szablon, XML = wzorzec), Duplikuj; nota techniczna (znacznik, ukrycie na listach), dzienniki korekt i not z ustawień; kreator „Korekta KSeF” (2.60): przycisk otwiera kreator bez tworzenia dokumentów, brak `confirm`, odmowa bez numeru KSeF, pola wymagane (typ bez domyślnej), dzienniki z ustawień, korekta z ustawieniami kreatora (przyczyna, typ, data, dzienniki; XML z `TypKorekty`, `PrzyczynaKorekty`, `StanPrzed`) |
| `uzytkowe/test_zaliczki.py` | ZAL 30% i ROZ z zamówienia (XSD, wzorce), import ZAL+ROZ |
| `uzytkowe/test_zakupy_import.py` | import VAT i KOR, brak duplikatu, własna faktura odrzucona, status „Zaimportowany” |
| `uzytkowe/test_upo_i_podglad.py` | UPO po wysyłce (nazwa z numerem KSeF, typ XML, pobranie także starych `UPO_False.xml`), numer KSeF z UPO v4-3 przy pobraniu UPO (`download_upo`), przycisk „Faktura KSeF” bez roli Administrator; nazwa raportu „Faktura XML-KSeF” przywracana we wszystkich językach (#2); nazwa pliku przy drukowaniu z menu Drukuj (`print_report_name`, #14); PDF UPO: czas „Wygenerowano” w strefie użytkownika (#23) |
| `uzytkowe/test_latarnia_ksef.py` | Latarnia KSeF (#27): provider `ksef_latarnia` z rekordem `communication.provider`, przebieg fetch → apply → finalize w `communication.log` (odpowiedź w `payload_response`, liczniki), zakończenie awarii po `eventId`, ponowne pobranie bez zmian i duplikatów, środowiska test/produkcja, wpisy ręczne, ponowienia i błąd po wyczerpaniu prób, najwyżej jeden aktywny przebieg, przebiegi poza kolejką KSeF, stan KSeF z `/status`; 2.37: `provider_model` z mapy typów i migracja, jedna konfiguracja = jeden provider, baner stanu KSeF (dostępny, tryb offline, awaria, brak danych); 2.38: dane formularza i stan tylko z bieżącego środowiska, uwaga dla środowiska testowego, migracja środowiska przebiegów |
| `uzytkowe/test_tryb_offline.py` | Tryb offline (#27, etap 1): rodzaje trybu wg ustawy, wymagany rodzaj i uzasadnienie, wystawienie po nieudanej wysyłce online, zdarzenie Latarni dla niedostępności/awarii (kontrola, podpowiedź wg Latarni providera KSeF), zapytanie bez `invoicingMode`, migracja rodzajów 2.39; wystawienie bez próby online (XML zamrożony w logu offline, hash KOD I z tego pliku), warunki wystawienia (2.41); kreator „Wystaw fakturę OFFLINE”, zdarzenie obejmujące datę wystawienia, stan KSeF na fakturze, tryb wystawienia tylko do odczytu (2.42); zapis decyzji w chatterze, stan KSeF nad Historią komunikacji (2.43); dosłanie z Latarnią, awaria całkowita bez dosłania, start monitora po przebiegu Latarni, wybór przy „Zatwierdź wysłanie”, monitor domyślnie włączony (2.45); tylko faktura zweryfikowana, zamrażany XML zgodny z XSD, cofnięcie do szkicu kasuje weryfikację (2.52) |
| `uzytkowe/test_kod_ii.py` | Certyfikat KSeF typu Offline (SIGN): kontrola przy zapisie (typ, ważność, hasło, długość klucza), KOD II wg `kody-qr.md` (ścieżka, podpis RSA-PSS i ECDSA P1363 weryfikowany kluczem publicznym), wydruk faktury offline (KOD I „OFFLINE”, KOD II „CERTYFIKAT”), awaria całkowita bez kodów, wydruk zatrzymany bez certyfikatu (2.46); układ kodów (KOD I z lewej, KOD II z prawej), Faktura KSeF z XML dla faktury offline (2.48) |
| `uzytkowe/test_termin_doslania.py` | Termin dosłania faktury offline wg `tryby-offline.md`: offline24 (święta), offline (po zakończeniu niedostępności), awaryjny (7 dni roboczych, reset przy kolejnej awarii), przykład z dokumentacji (08.07.2025 → 22.07.2025), awaria całkowita w okresie dosyłania, zdarzenie trwające, przesunięcie zdejmuje przekroczenie, filtry listy; tabela dni ustawowo wolnych: wypełnienie, wyłączenie wpisu, wpis ręczny, jednoznaczność dnia, uzupełnianie roku (2.50) |
| `uzytkowe/test_kolejka_offline.py` | Kolejka i dosłanie faktur offline: kolejka pomija log czekający na monitor, monitor zwalnia log, błąd techniczny – powrót do oczekiwania bez limitu prób (Python i Java), wysyłka online bez zmian, odrzucenie przez KSeF – błąd i zadanie, ostrzeżenie w dniu terminu, migracja (2.53) |
| `uzytkowe/test_korekta_techniczna.py` | Korekta techniczna faktury offline: przycisk tylko po odrzuceniu przez KSeF (nie po wyczerpaniu prób, nie dla faktury online ani z numerem KSeF), kreator z potwierdzeniem, wymagana weryfikacja, identyczny XML zatrzymany, nowy log pod monitorem i log zastąpiony, kolejna korekta wskazuje fakturę pierwotną, `hashOfCorrectedInvoice` i `offlineMode` w żądaniu, logi offline przez backend Python (2.54) |
| `uzytkowe/test_import_listy_ksef.py` | import listy faktur z KSeF: zapytanie zgodne z konfiguracją (rozmiar strony, limit stron, typ podmiotu, pola zadania), parametry zadania jako jedyne źródło wykonania, częstotliwość z konfiguracji (z tolerancją), kolejne strony do `hasMore = false`, wznowienie po `isTruncated`, limit stron z kontynuacją, błąd na kolejnej stronie bez przesunięcia znacznika, zakres od znacznika „Lista pobrana do” albo według „Dni wstecz”, treść zapytania (`pageOffset`, `sortOrder`, `PermanentStorage`, daty UTC), daty KSeF z dowolną liczbą cyfr ułamka sekundy; bez zdublowanych zadań (2.74): błąd odtworzenia faktury (XML pobrany) – kolejne importy listy bez nowego wpisu, faktura własna (sprzedaż tej firmy) pominięta, import w toku i zakończony pominięty z powodem w komunikacie, log innej firmy nie blokuje; pola zlecenia (log podrzędny: operacja, kolejna operacja, rodzic, firma, termin, komunikat; bez tokenu listy – najpierw logowanie) – utrwalenie przed #32 |
| `uzytkowe/test_komunikacja_ksef.py` | wynik `restore_invoice` zapisywalny jako JSON; `mark_error` tylko z dozwolonymi wartościami pola `operation`; `check_status`: odrzucona sesja 445, duplikat faktury – błąd albo sukces przy ponownej wysyłce tej samej faktury; ręczna wysyłka zakończonego logu bez kroku KSeF; oś faktury „Przyjęcie przez KSeF” wg kodu statusu; komunikat faktury z przyczyną odrzucenia (#20); ważność tokenów KSeF (format daty KSeF, strefa UTC); poziom logu i komunikat błędu klienta Java; podgląd logu bez tokenów i klucza AES, pełne dane tylko dla administratora; polecenie Java z konfiguracji providera; środowisko Java z punktu zaczepienia `_ksef_java_srodowisko()` i tryb „jeden JAR + klasa główna”; proces Javy bez limitu pamięci workera Odoo (`limit_memory_hard`) |
| `uzytkowe/test_szablon_pola.py` | węzły szablonu zależne od wersji Odoo i nabywcy: rachunek bankowy (`NrRB`), zapłata całości i częściowa, `P_6` tylko gdy data dostawy różni się od daty wystawienia, nabywca SK z 10-cyfrowym VAT UE (`KodUE`/`NrVatUE`, nie `NIP`), `PrefiksPodatnika` PL przy WDT (#15) |
| `uzytkowe/test_import_wiele_firm.py` | kilka firm w bazie: import LocalDir do firmy nabywcy (NIP w `Podmiot2`; nabywca z UE: `KodUE` + `NrVatUE`), nabywca spoza Odoo odrzucony, import ręczny do niewłaściwej firmy odrzucony (#10) |
| `uzytkowe/test_wywolania_http.py` | wywołania HTTP do API KSeF (#33, testy utrwalające przed kontrolą limitów; atrapa pod `requests.Session.request`): kolejność żądań i token w `Authorization` przy logowaniu certyfikatem i tokenem (challenge i klucze publiczne bez tokenu, `/auth/{ref}` i `redeem` z tokenem tymczasowym, odczyt tokenu z tokenem dostępu), ponowienia `GET /auth/{ref}` (do 5 prób co 2 s przy statusie 100 i błędzie HTTP; 429 – bez ponowień, odłożenie), odrzucone logowanie, błędy challenge, redeem i `/auth/ksef-token`, odczyt tokenu rev2 → v1, odświeżanie tokenu (refresh token w nagłówku, 401, błąd), `_make_request` (token z logu, adres, limit czasu, 401 z ważnym i bez ważnego refresh tokenu, błąd HTTP, 429 bez ponowienia) |
| `uzytkowe/test_limity_api.py` | limity API KSeF (#33, etap 2): 429 zapisuje blokadę pary (środowisko, NIP) z terminem z `Retry-After` (brak albo inny format – 60 s), trwająca blokada – żądanie nie wychodzi (także logowanie), blokada innego NIP-u, środowiska albo wygasła nie dotyczy, termin blokady tylko się wydłuża, komunikat przycisku „Sprawdź token”; log wysyłki i importu listy odłożony bez błędu (status „Oczekuje na opóźnienie MF”, termin w `ksef_next_execution`, licznik prób bez zmian), kolejka bierze odłożony log dopiero po terminie; tabela limitów (etap 3): wiersze MF dla środowisk test i produkcja po instalacji, aktualizacja modułu nie nadpisuje zmian i uzupełnia brakujące, „Przywróć limity MF” tylko dla środowiska konfiguracji, zakładka „Limity API” (miejsce w formularzu, limity środowiska, edycja zapisuje limit, „Zablokowane do” dla NIP-u konfiguracji), wartości spoza zakresu odrzucone; licznik (etap 3): klasyfikacja endpointów do grup, rezerwacja w progu zapasu (żądanie ponad próg nie wychodzi), okna sekundowe i minutowe, kontrola wyłączona, udział importu w „Pozostałych” i osobny licznik endpointu, import rozpoznany z logu, osobny licznik NIP-u, zasoby publiczne bez licznika, 429 blokuje tylko grupę endpointu, kolumna wykorzystania i kolory, usuwanie wpisów starszych niż godzina |
| `uzytkowe/test_dane_wrazliwe_logu.py` | dane wrażliwe w logu komunikacji (2.73): formularz bez pełnego tokenu (skrót z długością), podpis `sig` w linku do pobrania UPO ukryty w podglądzie payloadu i w logu serwera, tokeny i klucz `tokens` w kontekście usuwane po zakończeniu logu (completed/failed), w trakcie zostają, migracja czyści zakończone logi |
| `uzytkowe/test_utrwalenie_import_paczek.py` | utrwalenie przed importem paczkami (#32): szyfrowanie klucza sesji w `open_session` (klucz AES i IV szyfrowane kluczem MF, ten sam klucz w logu, nowy przy każdej sesji); `restore_invoice` – od 2.80 z XML bez logowania, bez XML – logowanie; kolejka – od 2.80 pierwszeństwo wysyłki; od 2.98 kroki z KSeF najwyżej 5 udanych, odtworzenia potem, osobno dla konfiguracji, najwyżej „Odtworzenia faktur na przebieg kolejki” (domyślnie 5) (zmiany wprowadzone); `_make_request` do innego hosta – od 2.79 bez tokenu i poza limitami (zmiana wprowadzona), adres API – token i limit |
| `uzytkowe/test_import_paczki.py` | import faktur paczkami (#32): „Tryb importu” domyślnie interaktywny (parametry zadania bez trybu), tryb paczek zapisany w parametrach zadania; zlecenie paczki `POST /invoices/exports` (filtr jak dla listy, klucz AES zaszyfrowany kluczem MF, numer i klucz w logu, żądanie w logu bez klucza, limit „eksport”), zadanie odłożone o minutę, także przez kolejkę (`_process_single_ksef_step`) – bez przejścia do `completed`; błąd zlecenia bez numeru i klucza. Status paczki (`TestImportPaczkiStatus`): 100 – odstępy 1, 2, 4, 8, 10 min; 200 bez faktur – koniec, znacznik pobrania, klucz usunięty; 420 – koniec bez błędu, znacznik bez zmian; 210/415/500/550 – nowe zlecenie z nowym kluczem, najwyżej 3; liczniki w `payload_context` bez naruszania innych kluczy. Pobranie paczki (`TestImportPaczkiPobranie`): wolne miejsce przed pobraniem i po złożeniu (brak – koniec bez ponawiania, komunikat ze wskazówką, pliki i klucz usunięte, znacznik bez zmian); jedna część na wykonanie, bez tokenu i poza limitami, odszyfrowanie do jednego ZIP; niezgodny skrót – ponowienie od tej samej części; wznowienie po przerwaniu w połowie części; nowe zlecenie usuwa pliki; kontrola archiwum (niedozwolona nazwa i plik, za dużo plików, metadane niezgodne z XML, bomba ZIP); odpowiedź w logu bez adresów części. Zlecenia i zamknięcie: zlecenia `restore_invoice` z XML (pola jak po pobraniu faktury), porcjami, deduplikacja, utracony postęp bez podwójnych zleceń, znacznik i kontynuacja przy paczce uciętej, pliki i klucz usunięte; sprzątanie katalogów zakończonych zadań; część paczki na hoście API (jak na KSeF TE) – bez tokenu i poza limitami (2.87); rozmiar w komunikatach (`TestRozmiarPaczki`): MB/GB bez zmian, poniżej 1 MB – kB / B (2.88); 2.98 (`TestImportPaczkiUstawienia`): ustawienia paczki z konfiguracji w parametrach zadania (zadania bez nich – domyślne), zakresy, zapas i stopień kompresji z ustawień; status gotowej paczki zapamiętany – kolejne etapy bez odczytu statusu i bez tokenu, link wygasa / błąd części – status z KSeF |
| `uzytkowe/test_token_ksef.py` | token KSeF (#30): logowanie tokenem i certyfikatem (atrapa API), uprawnienia z KSeF i blokada bez wymaganego, NIP tokenu, sekret poza logiem, ramka ważności, migracja `jet_token`; `TestWaznoscTokenuHarmonogram` (2.90): harmonogram ważności – ważny bez zadania, wygasa → jedno zadanie (bez duplikatów, treść aktualna), wygasł / unieważniony, znów ważny → zadanie zamknięte, pominięcie certyfikatu i niesprawdzonego tokenu, harmonogram w danych modułu, status `FutureValue` (`rawCode`) |
| `uzytkowe/test_odnowienie_tokenu.py` | odnowienie tokenu KSeF (#30, etap B, 2.91; atrapa API z wieloma tokenami): te same uprawnienia i `validTo` z okna, bieżący token bez zmian do zatwierdzenia; niezatwierdzony – oczekuje; zatwierdzony – podmiana i unieważnienie poprzedniego (po logowaniu nowym, w sesji poprzedniego); po 24 h – odrzucony; nieudane unieważnienie ponowione z harmonogramu; harmonogram podmienia zatwierdzony; bez rev2 – `POST /tokens` bez `validTo`; ważność poza 1–365; drugie odnowienie zablokowane; sekrety poza historią; pola tokenów tylko dla administratora |
| `uzytkowe/test_auto_odnowienie_tokenu.py` | automatyczne odnowienie tokenu z harmonogramu (#30, etap C, 2.92): domyślnie wyłączone; za wcześnie – bez odnowienia; nowy token z ważnością z konfiguracji i zadanie „Zatwierdź nowy token KSeF” (termin 24 h, bez sekretu); zatwierdzony – podmiana, unieważnienie poprzedniego, zamknięcie zadania; niezatwierdzony – najwyżej 3 próby i informacja w zadaniu „Token KSeF wygasa”; bez rev2 – pełny automat; token nieaktywny – pominięty; błąd logowania – wpis i próba; walidacja ustawień; ręczny token zeruje próby; 2.93: zadanie „Token KSeF wygasa” wstrzymane w czasie zatwierdzania (automat i ręczne odnowienie), „Token KSeF nieważny” bez wstrzymania |
| `uzytkowe/test_certyfikat_odnowienie.py` | certyfikat KSeF (#36, 2.94; atrapa `/certificates*` wystawia certyfikat z CSR): wniosek AUTH – nowy .p12 z hasłem bieżącego, klucz EC P-256, CSR z danych KSeF, poprzedni plik zostaje, bez unieważniania; OFFLINE osobno (hasło AUTH); w toku → „Sprawdź wniosek”; odrzucony – bez zmian; błąd odczytu statusu – wniosek zachowany; limit; drugi wniosek zablokowany; token – bez wniosku; klucz tylko dla administratora; nazwa certyfikatu; przypomnienia AUTH/OFFLINE (wygasa, nieważny, zamknięcie, bez duplikatu, pominięte przy tokenie); 2.95: pierwszy certyfikat OFFLINE – wpis bez zdania o poprzednim pliku |
| `uzytkowe/test_blokada_faktury.py` | blokada edycji zatwierdzonej faktury (#37, 2.96): projekt edytowalny; po zatwierdzeniu nagłówek (uwagi, ref, termin płatności, dokument źródłowy, pola KSeF), pozycje (cena, ilość, opis, pola KSeF) i Podmiot3 – odrzucone; dozwolone: sprzedawca, wiadomości, walidacja, nadanie numeru KSeF (zmiana nadanego – nie), dekretacja, płatność, zapis systemowy (`ksef_bez_blokady`); „Przywróć do projektu” przed wysłaniem (wpis w historii) i anulowanie – tak, po wysłaniu / wystawieniu offline – nie (przycisk ukryty); formularz – pola tylko do odczytu; zakup z numerem KSeF – dane z XML zablokowane, tytuł płatności, dekretacja i przywrócenie – tak; zakup bez numeru – bez blokady |
| `uzytkowe/test_polski_nip_zagraniczny.py` | firma zagraniczna z polskim NIP-em (#45): eksport z prefiksem `PL` i bez, import zapisuje `PL` + NIP, ostrzeżenie przy weryfikacji bez blokady, biała lista bez zapytania dla numeru z prefiksem innego kraju |
| `uzytkowe/test_podmiot3.py` | Podmiot3 (#35). `TestPodmiot3`: jeden Podmiot3 (JST – odbiorca) = wzorzec `vat_podmiot3_jst` i XSD; bez Podmiot3 – brak elementu; NIP, nazwa, rola, adres tylko dla ról 2 i 8, BrakID bez NIP; linia adresu z partnera; import – od 2.83 wszystkie Podmiot3 jako wiersze (rola, udział, kolejność), partner istniejący po NIP albo odtworzony z XML, przy `BrakID` zawsze nowy (bez wyszukiwania po nazwie). `TestPodmiot3Wydruk`: wydruk Faktura KSeF z XML – parser (lista Podmiot3: rola, opis roli innej, udział bez zbędnych zer, nr klienta, ID nabywcy, adres; Podmiot2 bez zmian; bez Podmiot3 – pusta lista), sekcja „Podmioty trzecie” na wydruku sprzedaży i zakupu, bez Podmiot3 – bez sekcji; układ dla wkhtmltopdf: nagłówek w osobnym wierszu, najwyżej dwa podmioty w wierszu. `TestPodmiot3Wiersze`: dotychczasowe pola tworzą, zmieniają i usuwają pierwszy wiersz i są z niego wyliczane; obecny szablon wysyła pierwszy Podmiot3; szablon z pętlą po `ksef_podmiot3_ids` – wszystkie (XSD); najwyżej 100 wierszy, suma udziałów do 100%, rola inna z opisem; migracja 2.83 (jeden wiersz, bez duplikatów). `TestSzablonPodmiot3` – szablon `ksef-fa3-uniwersalny-podmiot3.xet.json`: zmiany tylko w poddrzewie Podmiot3, wzorce jak z szablonu uniwersalnego, trzy Podmiot3 (rola, rola inna, udział, nr klienta, ID nabywcy) zgodne z XSD, adres z wiersza; od 2.99 adres dla każdej roli, gdy podmiot ma adres i kraj (role 1, 3, 4, 5, 6, 11, inna), bez adresu albo kraju – bez elementu `Adres`, wysyłka i import tych samych wierszy |
| `logika/test_terminy.py` | termin offline (dni robocze, weekend, święta) |
| `logika/test_rodzaj_korekty.py` | mapowanie rodzaju faktury na rodzaj korekty |
| `logika/test_formatowanie_xsd.py` | formatowanie wartości według typu bazowego XSD: `xsd:dateTime` z datą, `xsd:time`, `xsd:decimal` bez obcinania zer (#13) |

Czego testy (jeszcze) **nie** obejmują: komunikacji z API KSeF (wysyłka, status, UPO, sesje,
certyfikaty), eksportu do katalogu LocalDir, wydruków PDF. Zobacz raport pokrycia
([rozdział 7](#7-pokrycie-kodu)).

---

## 3. Uruchamianie lokalne

`tests/docker/testy.sh` buduje obraz `hfb-ksef-test:<wersja>` (oficjalny `odoo:<wersja>` +
zależności modułu), uruchamia Postgresa w pamięci, instaluje moduł z `l10n_pl` (polski plan kont
i podatki, jak u klientów), wykonuje testy i sprząta kontenery.

```bash
./testy.sh [wersja] [tagi]
```

| Polecenie | Działanie |
|---|---|
| `./testy.sh 20` | wszystkie testy (`hfb_ksef`) |
| `./testy.sh 20 hfb_ksef_konfiguracja` | jedna grupa |
| `./testy.sh 20 /hfb_xmlmap_exporter:TestKorekta` | jedna klasa testów |
| `./testy.sh 20 /hfb_xmlmap_exporter:TestKorekta.test_korekta_bez_providera_dostaje_szablon_faktury` | jeden test |
| `HFB_KSEF_ZAPISZ_WZORCE=1 ./testy.sh 20 hfb_ksef_uzytkowe` | zapis / odświeżenie wzorców XML ([rozdział 6](#6-wzorce-xml)) |
| `POKRYCIE=1 ./testy.sh 20` | testy + raport pokrycia ([rozdział 7](#7-pokrycie-kodu)) |
| `MODUL_DIR=/inna/ścieżka ./testy.sh 18` | moduł z innego katalogu (np. gałąź 18.0) |
| `MODULY=hfb_xmlmap_exporter,l10n_pl,sale ./testy.sh 20` | dodatkowe moduły do instalacji |

Wersja Odoo musi odpowiadać gałęzi modułu (gałąź 20.0 → `20`).

Wyniki trafiają do `tests/docker/wyniki/` (katalog ignorowany przez git):

| Plik | Zawartość |
|---|---|
| `raport-<wersja>.html` | raport ostatniego uruchomienia w jednym pliku ([rozdział 4](#4-jak-czytać-wynik)) |
| `odoo<wersja>-<data>.log` | pełny log każdego uruchomienia |
| `junit-<wersja>.xml` | wyniki w formacie JUnit |
| `pokrycie-<wersja>/`, `.txt`, `.xml`, `.json` | raporty pokrycia (tylko z `POKRYCIE=1`) |

---

## 4. Jak czytać wynik

### Raport HTML

`tests/docker/wyniki/raport-<wersja>.html` – tworzony **tylko lokalnie** przez `testy.sh`
(nie w CI, nie trafia do GitLaba). Jeden plik bez zależności, otwiera się w każdej przeglądarce.
Zawiera:

- status (wszystkie testy przeszły / nie przeszły) i kafelki: liczba testów, zaliczone,
  niepowodzenia, znane błędy, czas, pokrycie,
- listę testów: najpierw niepowodzenia, potem znane błędy, potem zaliczone; przy każdym grupa,
  klasa, czas, a po rozwinięciu „szczegóły” – traceback albo opis znanego błędu,
- tabelę pokrycia plików od najsłabiej pokrytych, z paskiem i numerami linii bez testu (po rozwinięciu).

### Log

Podsumowanie na końcu logu:

```
0 failed, 0 error(s) of 55 tests when loading database 'test_hfb'
```

| W logu | Znaczenie |
|---|---|
| `FAIL: TestKlasa.test_metoda` + traceback | test nie przeszedł – działanie niezgodne z oczekiwanym |
| `ERROR: TestKlasa.test_metoda` + traceback | wyjątek w teście (np. błąd w kodzie, brak uprawnień) |
| `skipped TestKlasa.test_metoda : ZNANY BŁĄD: …` | test opisuje znany, niepoprawiony błąd modułu (`@znany_blad`) – pominięty, nie psuje wyniku |
| `FAIL: … Znany błąd naprawiony - usuń @znany_blad` | błąd z `@znany_blad` został poprawiony – usuń dekorator, test staje się zwykłym testem |
| `Brak pliku wzorca …` (skip) | brak wzorca XML – zapisz go ([rozdział 6](#6-wzorce-xml)) |
| brak linii podsumowania | moduł się nie zainstalował – szukaj pierwszego `ERROR` / `Traceback` w logu |

Logi `ERROR … Nie udało się wygenerować podglądu PDF KSeF` w trakcie testów są oczekiwane
(w środowisku testowym nie ma providera z adresem QR) i nie wpływają na wynik.

---

## 5. Pisanie testów

### Gdzie dodać test

1. Wybierz grupę: `konfiguracja/`, `uzytkowe/` albo `logika/` (albo nowy katalog dla nowej grupy).
2. Plik musi się nazywać `test_*.py`.
3. **Dopisz import w `tests/__init__.py`** – Odoo nie przeszukuje podkatalogów samo. Bez tego test
   nie zostanie uruchomiony (liczba testów w podsumowaniu się nie zmieni).
4. Dla nowego katalogu dodaj `__init__.py` z importami jego modułów.

### Szablon testu

```python
from odoo.tests import tagged

from ..common import KsefTestCommon


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestCosTam(KsefTestCommon):

	def test_faktura_ma_poprawny_xml(self):
		faktura = self.hfb_faktura([(2, 100.0)])          # zatwierdzona faktura VAT
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])  # zgodna ze schemą
		self.assertXmlZgodnyZeWzorcem("vat_dwie_sztuki", self.hfb_xml(faktura))
```

Tagi: zawsze `post_install`, `-at_install`, `hfb_ksef` i tag grupy.

### Środowisko testu (`common.py`, klasa `KsefTestCommon`)

Klasa bazuje na `AccountTestInvoicingCommon` z polskim planem kont (`country_code = "PL"`).
Przygotowuje raz na klasę:

| Atrybut | Zawartość |
|---|---|
| `self.env.company` | „Firma Testowa Sp. z o.o.”, NIP PL1234563218, Warszawa |
| `self.klient` | „Klient Testowy Sp. z o.o.”, NIP PL2222222222 |
| `self.produkt` | „Usługa testowa” (usługa, fakturowanie wg zamówienia) |
| `self.vat23` | podatek sprzedaży 23% z `l10n_pl` |
| `self.szablony` | szablony z `templates/` zaimportowane kreatorem: klucze `VAT`, `KOR`, `ZAL`, `ROZ` |

Użytkownik testów ma uprawnienia księgowe (z klasy bazowej), sprzedawcy i czytelnika logów komunikacji – jak fakturzystka.

| Metoda | Działanie |
|---|---|
| `hfb_faktura(pozycje, rodzaj="VAT", zatwierdz=True, data="2026-11-02")` | faktura sprzedaży; `pozycje` = lista `(ilość, cena)` |
| `hfb_xml(faktura)` | XML wygenerowany szablonem faktury (bajty) |
| `hfb_bledy_xsd(faktura)` | lista błędów walidacji XSD (pusta = zgodny) |
| `hfb_nadaj_numer_ksef(faktura, sufiks="00")` | udawany numer KSeF (z numeru faktury – powtarzalny) |
| `assertXmlZgodnyZeWzorcem(nazwa, xml)` | porównanie z `data/wzorce/<nazwa>.xml` |
| `hfb_provider_importu()` | provider LocalDir z szablonem importu |
| `hfb_provider_eksportu(szablon=None)` | provider z **Szablonem eksportu faktur** |
| `hfb_jako_nabywca()` | firma testowa przyjmuje NIP klienta – do importu własnego eksportu jako zakupu |
| `hfb_importuj(xml, provider, nazwa)` | import pliku XML jako faktury zakupowej |

### Zasady

- **Bez sieci i bez KSeF.** Testy nie mogą łączyć się z API MF ani z instancjami klientów. Gdy
  test dotyczy komunikacji, odpowiedzi API trzeba podstawić (mock).
- **Powtarzalność.** Wynik nie może zależeć od daty uruchomienia ani od identyfikatorów w bazie
  (stąd stałe daty faktur i numery KSeF wyliczane z numeru faktury).
- **Działanie jak użytkownik.** Wywołuj te same akcje, co przyciski (np. `action_create_ksef_correction`,
  kreator zaliczki), zamiast zapisywać pola bezpośrednio – inaczej test nie wykryje błędu w akcji.
- **Bez `cr.commit()`.** Metody, które same commitują transakcję, nie nadają się do testu –
  wywołuj logikę, którą opakowują.
- **Znany błąd = `@znany_blad("opis")`.** Gdy test wykazał błąd modułu, którego teraz nie
  poprawiamy, oznacz test dekoratorem z `common.py`. Odoo nie obsługuje
  `unittest.expectedFailure`, dlatego jest własny dekorator. Po naprawie test sam zgłosi, że
  dekorator trzeba usunąć.
- **Poprawka błędu = najpierw test.** Napisz test, który pokazuje błąd (nie przechodzi), dopiero
  potem popraw kod; w commicie podaj wynik przed i po.

---

## 6. Wzorce XML

Pliki w `tests/data/wzorce/` to zatwierdzony XML, który moduł wysyła do KSeF dla faktur
testowych. Test porównuje z nim XML wygenerowany teraz. Element `DataWytworzeniaFa` (zależny od
chwili uruchomienia) jest przed porównaniem zastępowany stałą.

| Wzorzec | Faktura |
|---|---|
| `vat_jedna_pozycja.xml`, `vat_trzy_pozycje.xml` | faktura VAT |
| `kor_zmiana_ceny.xml` | korekta ceny 100 → 80 |
| `zal_30_procent.xml`, `roz_po_zaliczce.xml` | zaliczka 30% i faktura końcowa |

- **Zmiana wzorca = zmiana pliku wysyłanego do KSeF.** W refaktoringu wzorce nie mogą się zmieniać.
- Świadoma zmiana (np. nowy element w szablonie):
  `HFB_KSEF_ZAPISZ_WZORCE=1 ./testy.sh 20 hfb_ksef_uzytkowe`, potem `git diff tests/data/wzorce/`
  – przejrzyj każdą różnicę i zacommituj razem ze zmianą, która ją spowodowała.
- Nowy wzorzec: wywołaj `assertXmlZgodnyZeWzorcem("nowa_nazwa", xml)` i uruchom testy w trybie zapisu.

---

## 7. Pokrycie kodu

```bash
POKRYCIE=1 ./testy.sh 20
```

Testy uruchamiane przez `coverage`. Wyniki w `tests/docker/wyniki/`:

| Plik | Zawartość |
|---|---|
| `pokrycie-20/index.html` | raport w przeglądarce: każdy plik z zaznaczonymi liniami wykonanymi (zielone) i pominiętymi (czerwone) |
| `pokrycie-20.txt` | tabela plików od najsłabiej pokrytych |
| `pokrycie-20.xml` | format Cobertura (dla narzędzi) |

Pomijane w pomiarze: `tests/`, `migrations/`, `__manifest__.py`. Pokrycie mówi, który kod
**wykonał się** w czasie testów – nie, czy jego wynik został sprawdzony. Służy do znajdowania
miejsc bez testów, nie jako cel sam w sobie.

---

## 8. GitLab CI

Plik `.gitlab-ci.yml` (katalog główny modułu) uruchamia wszystkie testy:

- przy każdym pushu na dowolną gałąź,
- w merge requestach (bez podwójnego pipeline'u dla gałęzi z otwartym MR),
- ręcznie: **Build → Pipelines → New pipeline**.

### Jak to działa

```
push / MR ──► GitLab tworzy pipeline ──► runner (executor Docker) uruchamia job "testy":
                kontener odoo:20 ──────── usługa postgres:16 (nazwa hosta: db)
                  └─ tests/docker/ci.sh
                       1. instaluje zależności modułu i coverage
                       2. instaluje moduł z l10n_pl i uruchamia testy (przez coverage)
                       3. wypisuje procent pokrycia (jedna linia)
                       4. tests/docker/junit.py: log Odoo -> junit.xml, wynik joba
                     log Odoo i dane pokrycia zostają w /tmp kontenera i znikają razem z nim
```

### Co trafia do GitLaba – a co nie

| Do GitLaba | Nie do GitLaba (zostaje na runnerze i znika po jobie) |
|---|---|
| wynik joba (zielony / czerwony) | log Odoo (`odoo.log`) |
| procent pokrycia (linia `Pokrycie kodu: 36%` na konsoli joba) | raporty pokrycia (HTML, tabela plików, Cobertura) |
| `junit.xml`: nazwy testów, czasy, opisy znanych błędów, traceback testu, który nie przeszedł | raport HTML (`raport.py` – tylko lokalnie) |
| podsumowanie i 5 najwolniejszych testów na konsoli joba | |

Zasada: **żadnych logów ani raportów w GitLabie** (ani w repozytorium, ani jako artefakty).
Nie dodawaj `artifacts:paths` do `.gitlab-ci.yml` i nie wypisuj logu Odoo na konsolę joba.
Szczegóły (raport HTML, log, pokrycie plików) – lokalnie: `tests/docker/testy.sh`.

Job nie korzysta z Docker Compose ani z Docker-in-Docker – wystarczy zwykły runner
z executorem Docker ([rozdział 9](#9-runner-gitlaba)).

| Plik | Rola |
|---|---|
| `.gitlab-ci.yml` | definicja pipeline'u: obraz, usługa Postgres, raport JUnit |
| `tests/docker/ci.sh` | skrypt joba (działa w obrazie `odoo:<wersja>`, bez roota) |
| `tests/docker/junit.py` | log Odoo → raport JUnit; decyduje o wyniku joba |

### Co pokazuje GitLab

| Gdzie | Co |
|---|---|
| status pipeline'u / joba | zielony: wszystkie testy przeszły; czerwony: niepowodzenie, błąd albo moduł się nie zainstalował |
| pipeline → zakładka **Tests** | lista testów z czasem, grupą i klasą; znane błędy jako *Skipped* z opisem; przy błędzie – traceback |
| merge request | widżet testów (co się zepsuło / naprawiło względem gałęzi docelowej) i procent pokrycia |
| **Build → Jobs**, kolumna *Coverage* | procent pokrycia każdego przebiegu |
| konsola joba | `Pokrycie kodu: …%`, podsumowanie testów, 5 najwolniejszych testów |

Gdy job jest czerwony, a zakładka **Tests** nie wyjaśnia przyczyny (np. moduł się nie
zainstalował), uruchom te same testy lokalnie (`tests/docker/testy.sh 20`) i sprawdź log
w `tests/docker/wyniki/`.

Czas testu w raporcie to czas od jego startu do startu następnego testu (z logu Odoo) – obejmuje
też przygotowanie klasy testów przy pierwszym teście klasy.

### Ustawienia

| Zmienna | Gdzie | Znaczenie |
|---|---|---|
| `ODOO_VERSION` | `.gitlab-ci.yml` | wersja Odoo (obraz `odoo:<wersja>`); na każdej gałęzi modułu własna |
| `TAGI` | job / uruchomienie ręczne | które testy, np. `hfb_ksef_logika` (domyślnie `hfb_ksef`) |
| `MODULY` | job | moduły instalowane razem z testowanym (domyślnie `hfb_xmlmap_exporter,l10n_pl`) |

Limit czasu joba: 30 minut (`timeout` w `.gitlab-ci.yml`; runner nie może mieć niższego).

### Sprawdzenie skryptu CI bez GitLaba

Odtwarza warunki runnera (obraz `odoo:20` z domyślnym użytkownikiem, usługa `db`):

```bash
cd <katalog modułu>                       # katalog musi być zapisywalny dla kontenera
docker network create hfbci
docker run -d --rm --name hfbci-db --network hfbci --network-alias db \
  -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres postgres:16
docker run --rm --network hfbci -v "$PWD":/builds/m -w /builds/m -e CI_PROJECT_DIR=/builds/m \
  odoo:20 bash tests/docker/ci.sh; echo "wynik joba: $?"
docker rm -f hfbci-db; docker network rm hfbci
```

W katalogu modułu powstaje tylko `wyniki-ci/junit.xml` (ignorowany przez git; plik należy do
użytkownika kontenera – usuniesz go poleceniem `docker run --rm -u 0 -v "$PWD":/m odoo:20 rm -rf /m/wyniki-ci`).

---

## 9. Runner GitLaba

Pipeline wykonuje **runner** – program, który pobiera zadania z GitLaba i uruchamia je na swojej
maszynie. Bez działającego runnera pipeline czeka jako *Pending* (*stuck*).

### Wymagania wobec runnera

| Wymaganie | Dlaczego |
|---|---|
| executor **Docker** | job działa w obrazie `odoo:<wersja>` z usługą Postgres; executor `shell` / `ssh` ignoruje `image:` i `services:` – job się wywali |
| aktualna wersja gitlab-runner (17+) | nowe tokeny `glrt-…`, raport JUnit |
| **Maximum job timeout** ≥ 30 min albo puste | instalacja modułu z testami i pobranie obrazów trwają kilka minut |
| **Run untagged jobs** | job nie ma tagów |
| ok. 2 rdzenie, 4 GB RAM, 10 GB dysku | Odoo + Postgres + obrazy |

Starsze runnery z executorem `shell` lub `ssh` (np. współdzielone z innymi projektami) **nie nadają się**
do tych testów i powinny być wyłączone dla tego projektu (**Settings → CI/CD → Runners → Disable**).

### Runner na komputerze programisty

Skrypt `tests/docker/runner-lokalny.sh` uruchamia gitlab-runner w kontenerze (executor Docker,
jeden job naraz, obrazy z dysku, jeśli już są). Joby wykonują się tylko wtedy, gdy runner działa;
w przeciwnym razie czekają do jego uruchomienia.

1. GitLab → projekt → **Settings → CI/CD → Runners → New project runner**:
   - zaznacz **Run untagged jobs**,
   - **Maximum job timeout**: `30m` (pole przyjmuje sekundy – samo `30` to 30 sekund) albo puste,
   - **Create runner** → zostaw stronę z tokenem `glrt-…` otwartą.
2. W terminalu (nie w narzędziach, które zapisują rozmowę – token jest tajny):
   ```bash
   cd tests/docker
   ./runner-lokalny.sh rejestruj      # wklej token; nie wyświetla się i nie trafia do historii
   ```
   Pierwsze uruchomienie pobiera obraz `gitlab/gitlab-runner:latest` (~100 MB).
3. W GitLabie runner jest zielony (**View runners**). Zadania czekające ruszą same albo po **Retry**.

| Polecenie | Działanie |
|---|---|
| `./runner-lokalny.sh start` | uruchamia runner (np. po restarcie komputera) |
| `./runner-lokalny.sh stop` | zatrzymuje runner; nowe pipeline'y czekają |
| `./runner-lokalny.sh status` | stan kontenera i ostatnie wpisy logu |
| `./runner-lokalny.sh usun` | wyrejestrowuje runner i usuwa jego konfigurację |

### Runner na serwerze / VM (docelowo)

Ten sam skrypt, na maszynie z Dockerem, która ma dostęp do serwera GitLaba projektu – runner startuje razem
z systemem:

```bash
RESTART=always ./runner-lokalny.sh rejestruj
```

Najlepiej osobna VM, nie serwer z Odoo klientów. Po uruchomieniu runnera na VM usuń runner
z komputera programisty (`./runner-lokalny.sh usun`), żeby joby nie trafiały na wyłączony komputer.

### Bezpieczeństwo

- Runner z executorem Docker ma dostęp do gniazda Dockera maszyny (`/var/run/docker.sock`), czyli
  w praktyce uprawnienia administratora tej maszyny. Rejestruj go jako runner **projektowy**
  i tylko na maszynie przeznaczonej do tego celu.
- Tokeny runnerów (`glrt-…`) są tajne: nie wklejaj ich do czatów, zgłoszeń ani zrzutów ekranu.
  Ujawniony token zresetuj w GitLabie i zarejestruj runner ponownie.

---

## 10. Rozwiązywanie problemów

| Objaw | Przyczyna | Co zrobić |
|---|---|---|
| `permission denied while trying to connect to the docker API` | użytkownik nie ma jeszcze grupy `docker` w tej sesji | `sudo usermod -aG docker $USER`, potem `newgrp docker` w terminalu albo wyloguj się i zaloguj ponownie |
| pipeline *Failed* z etykietą *yaml invalid*, 0 jobów | błąd w `.gitlab-ci.yml` | treść błędu na stronie pipeline'u; przed pushem: **Build → Pipeline editor → Validate** |
| pipeline *Pending* / *stuck* | brak działającego runnera dla projektu | uruchom runner (`./runner-lokalny.sh start`) albo zarejestruj nowy ([rozdział 9](#9-runner-gitlaba)) |
| job pada po kilku sekundach, w logu `Using Shell executor` | job wziął stary runner z executorem `shell` | wyłącz ten runner dla projektu i kliknij **Retry** |
| `job execution timeout` po 10 minutach | runner ma za niski **Maximum job timeout** | ustaw `30m` albo puste w ustawieniach runnera |
| `Brak podsumowania testów w logu` | moduł się nie zainstalował (błąd w kodzie, widoku, danych) | uruchom testy lokalnie (`testy.sh 20`) → log w `tests/docker/wyniki/` → pierwszy `ERROR` / `Traceback` |
| liczba testów się nie zmieniła po dodaniu testu | brak importu w `tests/__init__.py` | dopisz import ([rozdział 5](#5-pisanie-testów)) |
| test wzorca XML nie przechodzi | XML różni się od zatwierdzonego | sprawdź różnicę; zmiana niezamierzona = błąd w kodzie, zamierzona = zapisz wzorzec ([rozdział 6](#6-wzorce-xml)) |
| lokalnie zielono, w CI czerwono | inny stan repo (niezacommitowane pliki) albo inna wersja obrazu `odoo:20` | sprawdź `git status`; `docker pull odoo:20` i uruchom testy ponownie |
| `0 tests` po uruchomieniu | błędny tag w `--test-tags` | tagi: `hfb_ksef`, `hfb_ksef_konfiguracja`, `hfb_ksef_uzytkowe`, `hfb_ksef_logika` |

---

## 11. Inne wersje Odoo

Każda gałąź modułu (20.0, 19.0, 18.0, 16.0) ma własne testy i własne `.gitlab-ci.yml` z
odpowiednim `ODOO_VERSION`. Lokalnie: `./testy.sh 19`, `./testy.sh 18`, `./testy.sh 16`
(oficjalne obrazy `odoo:<wersja>`). Kod testów uwzględnia różnice wersji (np. pola Binary w Odoo 20
– funkcja `binarne()` w `common.py`).

Stan: testy i CI działają na gałęziach **20.0**, **19.0**, **18.0** i **16.0**. Na 16.0 część testów jest
pominięta z opisem „DO PRZENIESIENIA NA 16.0” (dekorator `do_przeniesienia` w `common.py`) – sprawdzają
funkcje wersji 2.x, których ta gałąź jeszcze nie ma.
