# Historia zmian

## [2.222] – 2026-12-31

Wersja modułu: `20.0.2.222`. Instrukcja użytkownika – faktury VAT RR i biała lista VAT.

- Nowe strony instrukcji: **„Faktura VAT RR – zakup od rolnika ryczałtowego”** i **„Korekta faktury VAT RR”** – kroki, wydruk, komunikaty i co z nimi zrobić; zrzuty ekranu.
- Strona „Biała lista VAT i podzielona płatność (MPP)”: okno szczegółów sprawdzenia, nowe zrzuty ekranu, adres API ustawiany przez administratora.
- Spis stron, odnośnik ze strony o korekcie, słowniczek (VAT_RR, KOR_VAT_RR, rolnik ryczałtowy, ZZP).

## [2.221] – 2026-12-31

Wersja modułu: `20.0.2.221`. Korekta faktury VAT RR (KOR_VAT_RR, #49).

- Przycisk **„Korekta KSeF”** na fakturze VAT RR przyjętej przez KSeF. Kreator jak przy korekcie FA(3): przyczyna, typ skutku korekty (dla VAT RR także **4 – w dacie dokonania zwrotu całości lub części należności**), data, dziennik korekty i dziennik noty technicznej.
- Powstają: **nota techniczna** odwracająca fakturę VAT RR (dziennik zakupów spoza VAT RR – nie zabiera numeru z numeracji faktur VAT RR, nie trafia do KSeF) i **faktura korygująca w szkicu** w dzienniku VAT RR (ta sama numeracja co faktury VAT RR) z pozycjami powiązanymi z pozycjami faktury korygowanej i z datami nabycia.
- XML FA_RR(1): `RodzajFaktury` KOR_VAT_RR, `PrzyczynaKorekty`, `TypKorekty`, `DaneFaKorygowanej` z numerem KSeF; `P_11_1`, `P_11_2`, `P_12_1` (i …W) oraz słownie `P_12_2` jako różnica względem faktury korygowanej; wiersze „przed” (`StanPrzed`) i „po” z numerem pozycji korygowanej (pozycja dodana – kolejny numer, usunięta – sam wiersz „przed”). XML samej faktury korygowanej bez zmian.
- Wydruk „Faktura VAT RR KOREKTA”: dane faktury korygowanej, kolumna „Stan przed”, dopisek przy sumach, że to różnica.
- Bez obsługi (zgodnie z decyzją w #49): korekta faktury VAT RR wystawionej poza KSeF (`NrKSeFN`), korekta danych stron (`Podmiot1K`/`Podmiot2K`) i błędnego numeru (`NrFaKorygowany`).

## [2.220] – 2026-12-31

Wersja modułu: `20.0.2.220`. Zakładka „Documentation” w Odoo Apps.

- Nowy plik `doc/index.rst` (reStructuredText) – Odoo Apps buduje z niego zakładkę „Documentation”: opis modułu, najważniejsze funkcje, wymagania, instalacja, gdzie szukać dokumentacji, licencja.

## [2.219] – 2026-12-30

Wersja modułu: `20.0.2.219`. Biała lista VAT – czytelny wynik sprawdzenia.

- Okno sprawdzenia na białej liście: na górze wynik jednym zdaniem (zielony / czerwony / żółty), np. „ACME SP. Z O.O. (NIP …) – czynny podatnik VAT na dzień 10.12.2026. Faktura bez rachunku – rachunku nie sprawdzano.”
- Faktura bez rachunku: wynik „Czynny podatnik VAT (bez rachunku)” zamiast mylącego „Rachunek na białej liście” (zapisany stan, ostrzeżenia i progi bez zmian).
- Zakładka „Dane z wykazu podatników VAT”: nazwa, NIP, status VAT, REGON, KRS, adresy, data rejestracji i rachunki z wykazu (rachunek z faktury oznaczony).
- Zakładka „Szczegóły techniczne” (tylko administrator): identyfikator zapytania, czas odpowiedzi, komunikat techniczny i sformatowana odpowiedź MF (zawijana, bez poziomego przewijania).
- Błędy po polsku: brak połączenia z MF, niedostępność serwisu (HTTP 5xx), odrzucenie zapytania z kodem WL-xxx; treść techniczna – w zakładce administratora.
- Lista sprawdzeń: kolumna „Wynik” z tą samą etykietą. Pełna odpowiedź MF zapisywana do 50 000 znaków (wcześniej 4 000 – długa lista rachunków była ucinana).

## [2.218] – 2026-12-30

Wersja modułu: `20.0.2.218`. Biała lista VAT – nowy adres API MF (pilne).

- **Biała lista VAT**: zapytania do API wykazu podatników VAT pod nowym adresem MF `https://wykazpodatnikowvat.mf.gov.pl` (te same ścieżki `/api/check/...`, `/api/search/...`). Poprzedni adres `wl-api.mf.gov.pl` MF wyłączył – sprawdzenie kończyło się błędem „Brak połączenia z API MF … Failed to resolve 'wl-api.mf.gov.pl'”.
- **Ustawienia → Księgowość → Biała lista VAT i MPP → API białej listy VAT**: *Produkcja* (domyślnie), *Test* (`wykazpodatnikowvat-test.mf.gov.pl`, wynik nie potwierdza rachunków do prawdziwych płatności) albo *Inny adres* (https) – na wypadek kolejnej zmiany adresu przez MF. Ustawienie wspólne dla całej bazy.
- Faktura VAT RR: przy wyniku sprawdzenia innym niż pozytywny dopisek, że rolnik ryczałtowy zwykle nie figuruje na białej liście jako czynny podatnik VAT (przycisk „Sprawdź na białej liście” bez zmian).

## [2.217] – 2026-12-30

Wersja modułu: `20.0.2.217`. Wydruk faktury VAT RR (#49).

- **Faktura KSeF** (wydruk PDF) dla faktury VAT RR z XML FA_RR(1) – układ jak wydruk KSeF: „Faktura VAT RR”, **Sprzedawca** (rolnik ryczałtowy) i **Nabywca** (wystawca faktury), data i miejsce wystawienia, data nabycia, waluta; pozycje z kolumnami *Opis klasy lub jakości*, *Wartość bez ZZP*, *Stawka ZZP*, *Kwota ZZP*, *Wartość z ZZP* (oraz data nabycia i kurs waluty w pozycjach, gdy występują); wartość nabytych produktów, kwota zryczałtowanego zwrotu podatku, kwota należności ogółem (przy walucie obcej także w PLN), słownie; płatność (forma, rachunki rolnika i nabywcy); kod QR jak dotąd. Wcześniej wydruk faktury VAT RR był pusty („Brak w XML”, „Brak pozycji”).
- Stopka wydruków: wersja modułu XET Base (wcześniej wersja modułu `base` Odoo) i źródło XML – FA3 albo FA_RR(1).
- Wydruk faktur FA(3) bez zmian.

## [2.216] – 2026-12-30

Wersja modułu: `20.0.2.216`. Status faktury KSeF – odrzucenie zamiast ponawiania; poprawki faktury VAT RR po teście KSeF TE (#49).

- Sprawdzanie statusu faktury (KSeF 2.0) kończy się błędem dla każdego kodu oznaczającego koniec przetwarzania bez przyjęcia: 405, 410, 415, 430, 435, 440, 450, 500, 550 (wcześniej tylko część kodów – pozostałe, np. 410 „Nieprawidłowy zakres uprawnień” czy 450 „Błąd weryfikacji semantyki”, powodowały ponawianie co kilka minut i log w stanie „Wysłano”). Kody 100 i 150 – oczekiwanie, jak dotąd. Duplikat (440) przy ponownej wysyłce tej samej faktury – bez zmian.
- Komunikat błędu w logu i na fakturze zawiera opis i szczegóły KSeF.
- Faktura VAT RR odrzucona kodem 410: komunikat, że rolnik nie nadał firmie uprawnienia do wystawiania faktur VAT RR (RRInvoicing); stan uprawnienia u rolnika ustawiany na „Brak”.
- Faktura VAT RR przyjęta przez KSeF (numer KSeF): stan uprawnienia u rolnika „Nadane” z datą, bez ostrzeżeń o uprawnieniu na fakturze.
- Podatki „7% RR” i „6,5% RR” we własnych grupach podatków „VAT RR 7%” i „VAT RR 6,5%” (wcześniej grupa 23% – podsumowanie faktury pokazywało „VAT 23%”). **Uzupełnij podatki KSeF** przenosi także istniejące podatki RR.
- Faktura VAT RR: pole „Rodzaj faktury KSeF” ukryte (rodzaj VAT_RR wynika z szablonu FA_RR); odnośnik płatności po zatwierdzeniu – numer faktury (nie numer KSeF).

## [2.215] – 2026-12-30

Wersja modułu: `20.0.2.215`. Faktura VAT RR (#49) – poprawki po pierwszym teście.

- Kontrahent, sekcja „Dane KSeF”: pole **Uprawnienie do faktur VAT RR w KSeF** w pełnej szerokości, przycisk **Sprawdź w KSeF** w osobnym wierszu pod polem (wcześniej lista i przycisk łamały się w wąskiej kolumnie).
- Polskie etykiety pól: **Adres w KSeF** (kontrahent, firma), **Podmiot zagraniczny** (kontrahent), **NIP bez prefiksu** (firma).
- Zaksięgowana faktura dostawcy poza dziennikiem VAT RR – od rolnika ryczałtowego albo z szablonem FA_RR – pokazuje ostrzeżenie, że nie zostanie wysłana do KSeF jako faktura VAT RR; faktury VAT RR wystawia się w dzienniku zakupów z zaznaczonym „Faktury VAT RR (KSeF)”.

## [2.214] – 2026-12-30

Wersja modułu: `20.0.2.214`. Import XSD (#48) – jeden kreator „Import schematu XSD”.

- Szablon ze schematu XSD tworzy się wyłącznie kreatorem **Kreatory → Import schematu XSD** (pliki zależne, typy i struktura w jednym kroku). Szablon bez schematu: przycisk **Wgraj schemat XSD** w formularzu szablonu otwiera ten sam kreator; **Aktualizuj schemat XSD** – bez zmian.
- Usunięte: kreator **Konwersja XSD → XET** (menu Kreatory), przyciski **Wgraj schemę (XSD)**, **Import struktury z XSD**, **Import typów XSD** (także **Importuj typy XSD** w zakładce „Typy XSD”) i kreator pobierania plików zależnych XSD otwierany z tych przycisków.
- Zabezpieczenia pobierania plików zależnych bez zmian (tylko publiczne adresy http(s), bez danych logowania, do 3 przekierowań, do 10 MB na plik) – teraz w kreatorze importu schematu.
- Istniejące szablony, węzły i faktury bez zmian. Bez migracji (usunięte modele są tymczasowe).

## [2.213] – 2026-12-30

Wersja modułu: `20.0.2.213`. Faktura VAT RR (FA_RR(1), #49) – wysyłka do KSeF i blokada edycji.

- Faktura VAT RR (faktura dostawcy w dzienniku VAT RR) przechodzi ten sam przebieg co faktura sprzedaży: przyciski weryfikacji, **Zatwierdź wysłanie**, stan Latarni KSeF przed wysyłką, oś KSeF z UPO, **Pobierz UPO**. Do wysyłki szablon FA_RR musi mieć wskazanego providera KSeF (pole **Provider** szablonu).
- Blokada edycji jak dla sprzedaży (#37): po zatwierdzeniu dane faktury i pozycji tylko do odczytu, przed wysłaniem – **Przywróć do projektu**; po wysłaniu (numer KSeF) – tylko korekta. Tytuł płatności pozostaje edytowalny.
- Menu **Dostawcy → Faktury VAT RR**: faktury i noty w dziennikach VAT RR; nowa faktura z tego menu – w dzienniku VAT RR.
- Zwykłe faktury dostawcy i faktury sprzedaży bez zmian. Bez migracji.

## [2.212] – 2026-12-30

Wersja modułu: `20.0.2.212`. Faktura VAT RR (FA_RR(1), #49) – szablon FA_RR(1) dostarczany z modułem.

- Nowy szablon `templates/ksef-fa_rr-1.xet.json` (import: **Kreatory → Import szablonu XET JSON**, następnie wskazanie w dzienniku VAT RR jako **Szablon FA_RR**). Zawiera schemę FA_RR(1) i schematy zależne (walidacja bez sieci).
- Mapowanie: Podmiot1 – rolnik (NIP, nazwa, adres, opcjonalnie e-mail i telefon), Podmiot2 – firma; data wystawienia i numer faktury z dziennika VAT RR; wartość, zwrot podatku i należność (P_11_1, P_11_2, P_12_1) oraz kwota słownie (P_12_2); pozycje: nazwa, jednostka, ilość, klasa/jakość, cena, wartość, stawka i kwota zwrotu; data nabycia wspólna (P_4A) albo na pozycjach (P_4AA); przelew na rachunek rolnika, gdy jest na fakturze.
- Waluta obca: kwoty w PLN (P_11_1W, P_11_2W, P_12_1W) i kurs na pozycjach (KursWaluty) według kursu faktury.
- Rodzaj faktury VAT_RR; korekta KOR_VAT_RR – w kolejnej wersji.
- Szablon powstaje z XSD i mapowania (test generatora); XML faktury VAT RR zgodny ze schemą FA_RR(1) i z wzorcami w testach.
- Bez migracji (pola wyliczane bez zapisu w bazie).

## [2.211] – 2026-12-30

Wersja modułu: `20.0.2.211`. Faktura VAT RR (FA_RR(1), #49) – dane faktury i kontrole przed wysyłką.

- Podatki zryczałtowanego zwrotu: **Uzupełnij podatki KSeF** tworzy podatki zakupu **7% RR** i **6,5% RR**, gdy firma ma dziennik VAT RR (na wzór podatku zakupu 23% z planu kont l10n_pl – sprawdź konta i znaczniki raportu VAT). Podatek ma oznaczenie **Zryczałtowany zwrot podatku (VAT RR)**.
- Produkt: pole **Klasa/jakość (VAT RR)**; na pozycji faktury VAT RR podpowiadane z produktu, do zmiany na pozycji.
- Faktura VAT RR: **Data nabycia (P_4A)** – faktyczna data nabycia (zwykle dzień odbioru albo wydania towaru), nieobowiązkowa. Gdy pozycje mają różne daty – **Data nabycia (P_4AA)** na pozycji; pozycja bez daty bierze datę z faktury.
- Kwota należności słownie (P_12_2), np. „tysiąc siedemdziesiąt zł 00/100”; waluta obca – kod waluty.
- Kontrole przed wysyłką faktury VAT RR: NIP (10 cyfr) i adres rolnika, rolnik inny niż firma, szablon FA_RR w dzienniku, na każdej pozycji jeden podatek zwrotu RR i klasa/jakość, komplet dat nabycia przy różnych datach, kurs przy fakturze w walucie obcej.
- Bez migracji (nowe pola).

## [2.210] – 2026-12-30

Wersja modułu: `20.0.2.210`. Faktura VAT RR (FA_RR(1), #49) – uprawnienie rolnika w KSeF i ostrzeżenia.

- Kontrahent – rolnik ryczałtowy: pole **Uprawnienie do faktur VAT RR w KSeF** (nie wiadomo / nadane / brak, osobno dla każdej firmy) i przycisk **Sprawdź w KSeF**. Sprawdzenie odczytuje w KSeF, czy rolnik nadał firmie uprawnienie do wystawiania faktur VAT RR (`RRInvoicing`); wynik i data trafiają na kartę, wpis w historii kontrahenta. Stan można też ustawić ręcznie.
- Faktura VAT RR: przycisk **Sprawdź uprawnienie VAT RR** i ostrzeżenia (bez blokady) – uprawnienie nieznane albo brak, dostawca nieoznaczony jako rolnik; zwykła faktura dostawcy od rolnika – „czy to faktura VAT RR?”. Ostrzeżenia także przy weryfikacji faktury.
- Sprawdzenie wymaga uprawnienia tokenu KSeF **przeglądanie uprawnień** (CredentialsRead) albo logowania certyfikatem właściciela. Gdy firma ma dziennik VAT RR, sprawdzenie tokenu nie zgłasza CredentialsRead jako nadmiarowego, a przy jego braku podpowiada je jako zalecane.
- Bez migracji (nowe pola).

## [2.209] – 2026-12-30

Wersja modułu: `20.0.2.209`. Faktura VAT RR (FA_RR(1), #49) – dziennik VAT RR i rolnik ryczałtowy.

- Dziennik zakupów: pole **Faktury VAT RR (KSeF)** i **Szablon FA_RR**. Faktura i nota dostawcy w takim dzienniku są fakturą VAT RR (pole **Faktura VAT RR** w formularzu); szablon XET pochodzi z dziennika. Pole tylko dla dzienników zakupów.
- Kontrahent: pole **Rolnik ryczałtowy (faktury VAT RR)** (sekcja „Dane KSeF”). Na nowej fakturze dostawcy wybór rolnika podpowiada dziennik VAT RR – można go zmienić.
- Dziennik VAT RR nie jest wybierany domyślnie dla zwykłych faktur dostawcy (także gdy jest pierwszy na liście dzienników).
- Przebieg wysyłki faktury VAT RR – w kolejnych wersjach. Faktury FA(3) bez zmian. Bez migracji (nowe pola).

## [2.208] – 2026-12-30

Wersja modułu: `20.0.2.208`. FA_RR(1) (#49) – kod formularza sesji KSeF z faktury.

- Sesja KSeF dla faktury otwierana jest z kodem formularza z nagłówka XML tej faktury (`Naglowek/KodFormularza`: kod systemowy, wersja schematu, wartość) – np. `FA (3)` / `1-0E` / `FA` albo `FA_RR (1)` / `1-1E` / `FA_RR`. Dotąd zawsze `FA (3)`.
- Gdy XML nie ma pełnego nagłówka (albo zadanie nie ma pliku) – jak dotąd `FA (3)` / `1-0E` / `FA`. Faktury FA(3) bez zmian. Bez migracji.

## [2.207] – 2026-12-30

Wersja modułu: `20.0.2.207`. Testy utrwalające przed obsługą FA_RR(1) (#49). Bez zmian w działaniu modułu.

- Wynik parsera wydruku „Faktura KSeF” dla wzorcowych faktur FA(3) zapisany we wzorcach (`tests/data/wzorce/wydruk_*.json`).
- Utrwalone zachowanie faktury dostawcy: eksport do KSeF tylko dla faktur sprzedaży, zatwierdzona faktura dostawcy bez numeru KSeF bez blokady edycji.

## [2.206] – 2026-12-29

Wersja modułu: `20.0.2.206`. Kreator „Import schematu XSD” – aktualizacja istniejącego szablonu.

- Przycisk **Aktualizuj schemat XSD** w formularzu szablonu (uprawnienie **Szablony XET**) otwiera kreator dla tego szablonu; w kreatorze pole **Aktualizuj szablon** (puste – nowy szablon).
- **Aktualizuj szablon** wczytuje nowe pliki schematu i typy XSD oraz buduje strukturę z nowego schematu. Ustawienia węzłów o tej samej ścieżce zostają: źródło wartości, pola, stałe, wyrażenia, warunki, pętle, emisja pustych, formatowanie.
- Węzły, których nie ma w nowym schemacie, są usuwane; historia szablonu wymienia te z mapowaniem (ścieżka i źródło wartości).
- Gałęzie rozwinięte przyciskiem **Rozwiń** (duże schematy) są po aktualizacji rozwijane ponownie.
- Poprzednie pliki schematu szablonu są usuwane, jeśli nie korzysta z nich inny szablon. Bez migracji.

## [2.205] – 2026-12-29

Wersja modułu: `20.0.2.205`. Import struktury z XSD – sekwencje zagnieżdżone i atrybuty.

- **Import struktury z XSD** tworzy także elementy z sekwencji zagnieżdżonych w sekwencji i w wariancie wyboru. W FA(3) m.in. blok korekty (`DaneFaKorygowanej`, `TypKorekty`, `Podmiot1K`, `Podmiot2K`…), `P_13_x`/`P_14_x`, `Nazwa` nabywcy i podmiotu trzeciego, `RachunekBankowy/NrRB`, część `WarunkiTransakcji` i `Zalacznik/BlokDanych/Tabela`; w FA_RR(1) m.in. `P_11_x`/`P_12_x` i blok korekty.
- Atrybuty elementów o treści prostej (np. `kodSystemowy` i `wersjaSchemy` w `KodFormularza`) są importowane także z głównego pliku XSD.
- Obsługa `complexContent/restriction`.
- Import FA(3) obejmuje wszystkie ścieżki szablonu FA(3) dostarczanego z modułem. Istniejące szablony bez zmian (zmienia się dopiero ponowny import struktury). Bez migracji.

## [2.204] – 2026-12-29

Wersja modułu: `20.0.2.204`. Kreator „Import schematu XSD”.

- Nowy kreator **XET Base → Kreatory → Import schematu XSD**: wybór pliku XSD, **Analizuj**, **Utwórz szablon**. Szablon powstaje z plikami schematu, typami XSD i strukturą w jednym kroku.
- Analiza pokazuje przestrzeń nazw, element główny, wielkość struktury (import pełny albo do 3 poziomów) i listę plików zależnych ze stanem: **wczytany**, **w bazie**, **pobrany**, **brak**.
- Pliki zależne są brane kolejno: z plików wczytanych w kreatorze, z innych szablonów w bazie, z adresu w schemacie albo – dla ścieżek względnych – ze znanego źródła schematu (PEF(3): repozytorium MF CIRFMF/ksef-api). Brakujące pliki można wczytać w kreatorze (kilka naraz) i ponowić analizę.
- Nazwa szablonu jest podpowiadana z kodu formularza w schemacie MF (`FA (3)` → `fa-3`, `FA_RR (1)` → `fa_rr-1`) albo z nazwy pliku (np. `Schemat_PEF(3)` → `pef-3`) i z kierunku dokumentu.
- Kreator jest dostępny dla użytkowników z uprawnieniem **XET / KSeF → Szablony XET** (Administrator szablonów XET); ta grupa ma też dostęp do typów XSD szablonów. Bez migracji.

## [2.203] – 2026-12-29

Wersja modułu: `20.0.2.203`. XML – ustawienie „Emisja pustych” w węzłach.

- Element bez wartości, atrybutów i dzieci jest wypisywany zgodnie z polem węzła **Emisja pustych**:
  - **Jeśli wymagane (XSD)** (domyślne) – pomijany, gdy schemat dopuszcza jego brak (minOccurs = 0); wymagany zostaje,
  - **Nigdy** – pomijany zawsze,
  - **Zawsze** – wypisywany zawsze.
- Węzeł bez wartości minOccurs (np. dodany ręcznie) jest traktowany jak wymagany.
- Szablony zbudowane importem z XSD (np. PEF, FA_RR) nie wypisują pustych elementów opcjonalnych. Bez migracji.

## [2.202] – 2026-12-29

Wersja modułu: `20.0.2.202`. Import struktury dużych schematów XSD – ograniczona głębokość i „Rozwiń”.

- **Import struktury z XSD** najpierw liczy węzły. Schemat do 5000 węzłów (np. FA(3), FA_RR(1)) importuje się w całości, jak dotąd.
- Większy schemat (np. UBL/PEF) importuje się do 3 poziomów pod elementem głównym; węzły złożone na ostatnim poziomie są oznaczone **Do rozwinięcia**, a historia szablonu podaje ich liczbę.
- Przycisk **Rozwiń** przy węźle na liście węzłów dodaje z XSD jeden poziom dzieci i atrybutów tego węzła; pozostałe węzły i ich mapowania zostają bez zmian.
- Nowe pole węzła **Do rozwinięcia** (domyślnie puste). Bez migracji.

## [2.201] – 2026-12-29

Wersja modułu: `20.0.2.201`. Import struktury z XSD – schematy wieloplikowe i przestrzenie nazw.

- **Import struktury z XSD** korzysta także z plików w zakładce „Pliki Typów XSD”: elementy wskazane przez `ref=` z innych plików (np. UBL/PEF – `cbc:`, `cac:`) tworzą węzły razem z ich dziećmi i atrybutami.
- Węzeł z innej przestrzeni nazw niż szablon dostaje **URI NS** i **Prefiks**; XML używa tej przestrzeni, a element główny deklaruje jej prefiks.
- Pusty **Główny XMLNS** szablonu jest uzupełniany przestrzenią nazw schematu.
- Odwołania bez definicji w dołączonych plikach są wymieniane w historii szablonu (zamiast pomijania bez komunikatu).
- Import przerywa się z komunikatem, gdy schemat dałby ponad 10 000 węzłów.
- Szablony FA(3) i FA_RR(1) importują się bez zmian. Bez migracji.

## [2.200] – 2026-12-29

Wersja modułu: `20.0.2.200`. Testy importu schematu XSD do szablonu XET.

- Testy importu struktury i typów dla schematów FA(3) i FA_RR(1) – wynik porównywany z wzorcami.
- Testy schematu wieloplikowego z elementami z innych przestrzeni nazw (jak UBL).
- Bez zmian w działaniu modułu.

## [2.121] – 2026-12-29

Wersja modułu: `20.0.2.121`. Kreator „Konwersja XSD → XET” – wersja Odoo 20.

- Pole **Odoo major** ma pozycję `20` i domyślnie ją podpowiada (lista kończyła się na 19).
- Wartość wpływa tylko na nazwę tworzonego szablonu. Bez migracji.

## [2.120] – 2026-12-28

Wersja modułu: `20.0.2.120`. Firma zagraniczna z polskim NIP-em (#45).

- Import: nowy kontrahent z polem `NIP` w XML i krajem innym niż Polska jest zapisywany z prefiksem `PL`. Bez prefiksu
  Odoo przyjmowało numer np. jako niemiecki, a faktura sprzedaży dla tej firmy miała w XML VAT UE zamiast NIP.
- Weryfikacja faktury ostrzega (bez blokowania), gdy numer nabywcy zagranicznego bez prefiksu wygląda na polski NIP.
- Biała lista VAT: numer z prefiksem innego kraju nie jest wysyłany do MF jako polski NIP.
- Istniejący kontrahenci bez zmian – prefiks `PL` trzeba dopisać na karcie. Bez migracji.

## [2.119] – 2026-12-28

Wersja modułu: `20.0.2.119`. `AUTHOR.md` napisany od nowa.

- Tekst od autora dla wersji 2.x: format XET, otwarty kod (AGPL-3), zakres modułu.
- `USER_GUIDE.md` i komentarz w kodzie importu z katalogu: przykładowy numer KSeF z NIP-em fikcyjnej firmy ACME.
- Usunięta nieaktualna notatka `docs/other/import.info`.
- Diagramy BPMN trybu offline: poprawiona przestrzeń nazw plików.
- Bez zmian w kodzie, bez migracji.

## [2.118] – 2026-12-28

Wersja modułu: `20.0.2.118`. Instrukcja użytkownika – aktualny zrzut filtra importu (#47).

- Strona 10 „Pobieranie zakupów”: zrzut zakładki **Filtr importu** z ostrzeżeniem w brzmieniu z 2.117.

## [2.117] – 2026-12-28

Wersja modułu: `20.0.2.117`. Filtr importu – ostrzeżenie zgodne z działaniem pobierania (#47).

- Faktury odrzucone przez filtr mogą zostać pobrane po jego zmianie albo wyłączeniu, jeśli mieszczą się w okresie
  **Dni wstecz**; starsze zwykle nie zostaną już pobrane. Wcześniejszy tekst mówił, że nie wrócą. Poprawione:
  zakładka, podpowiedź pola **Użyj filtra importu**, USER_GUIDE 5.5 i instrukcja użytkownika (strona 10).
- Działanie pobierania bez zmian. Bez migracji.

## [2.116] – 2026-12-22

Wersja modułu: `20.0.2.116`. Instrukcja użytkownika – zrzuty ekranu odtworzenia sprzedaży, menu Drukuj i filtra importu (#44, #46).

- Strona 08 „Odtworzenie faktur sprzedaży z KSeF”: zrzuty przycisku **Odtwórz sprzedaż z KSeF** i okna kreatora.
- Strona 03 „Czy faktura dotarła”: zrzut podmenu **Drukuj** z akcjami KSeF; usunięty nieużywany `menu-akcji-upo.png`.
- Strona 10 „Pobieranie zakupów”: zrzut zakładki **Filtr importu**.

## [2.115] – 2026-12-22

Wersja modułu: `20.0.2.115`. Konfiguracja KSeF – czytelniejszy filtr importu i polski nagłówek ustawień importu (#46).

- Zakładka **Filtr importu**: pole **Dostawcy** z etykietą i podpowiedzią „Wybierz dostawców…” (puste pole było
  niewidoczne); nagłówek grupy **Sprzedawcy (faktury zakupowe)**.
- Zakładka **Konfiguracja importu**: nagłówek „Automatic Import Settings” przetłumaczony – **Automatyczne
  pobieranie faktur** (`i18n/pl.po`).
- Bez migracji (widok i tłumaczenie).

## [2.114] – 2026-12-22

Wersja modułu: `20.0.2.114`. Filtr importu faktur z KSeF i lista nabywców w kreatorze odtworzenia sprzedaży (#46).

- Konfiguracja KSeF, nowa zakładka **Filtr importu** (po „Konfiguracji importu”): przełącznik **Użyj filtra
  importu**, **Rodzaje faktur** (filtr KSeF `invoiceTypes`) i **Dostawcy** – lista partnerów z polskim NIP-em
  (tylko faktury zakupowe, filtr KSeF `sellerNip`). Filtr działa w zwykłym (automatycznym) pobieraniu.
- KSeF przyjmuje jeden NIP sprzedawcy w zapytaniu: jeden dostawca – filtr w zapytaniu (lista i paczka); kilku –
  zadanie pyta o każdego dostawcę osobno, zawsze w trybie listy faktur; **Lista pobrana do** = najwcześniejsza
  data z zapytań (dostawca przerwany limitem stron nie traci faktur).
- Zmiana filtra – wpis w historii konfiguracji (było / jest); komunikat zadania importu podaje użyty filtr;
  ostrzeżenie na zakładce: faktury odrzucone przez filtr nie wracają po jego zmianie.
- Kreator „Odtwórz sprzedaż z KSeF”: **Nabywcy** – lista partnerów; zadanie na każdą parę okno dat × nabywca.
  Odtworzenie nie używa filtra importu.
- Bez migracji (nowe pola). Dokumentacja: USER_GUIDE 5.5, strony użytkownika 08 i 10.
- Testy: `TestFiltrImportu` (nowe), `TestKreatorOdtworzeniaSprzedazy.test_kilku_nabywcow_zadanie_na_okno_i_nabywce`;
  kolejność zakładek w `TestTabelaLimitowApi.test_zakladka_w_formularzu`.

## [2.113] – 2026-12-22

Wersja modułu: `20.0.2.113`. Dokumentacja użytkownika: odtworzenie faktur sprzedaży z KSeF i ręczne pobranie UPO (#44).

- Nowa strona **Odtworzenie faktur sprzedaży z KSeF** (`08-odtworzenie-sprzedazy`): uprawnienia, kreator „Odtwórz
  sprzedaż z KSeF” krok po kroku (daty wystawienia, dziennik, daty blokady i czasowy wyjątek, zawężenie), sprawdzenie
  wyniku filtrami, korekty, faktury pomijane, UPO odtworzonych faktur, komunikaty kreatora.
- Panel Historia komunikacji, „Czy faktura dotarła”, „Coś nie działa”: przycisk **Pobierz UPO** zamiast zgłaszania
  braku UPO administratorowi; komunikaty ręcznego pobrania UPO.
- Strona startowa (mapa stron, filtr **Odtworzone z KSeF**) i słowniczek.
- Kod modułu bez zmian.

## [2.112] – 2026-12-22

Wersja modułu: `20.0.2.112`. Filtr nabywcy kreatora odtworzenia sprzedaży – firma zagraniczna z polskim NIP (#45).

- Kreator „Odtwórz sprzedaż z KSeF”, filtr **Nabywca** (#45): numer 10 cyfr bez prefiksu to polski NIP niezależnie
  od kraju adresu (firma zagraniczna zarejestrowana do VAT w Polsce) – dotąd przy kraju innym niż PL szedł jako VAT UE
  z kodem kraju i KSeF nie znajdował faktur. Prefiks `PL` – NIP (bez zmian), prefiks innego kraju UE – VAT UE.
  Szablony eksportu FA(3) bez zmian.
- Test `test_wyjatek_odwolany_po_zakonczeniu_zadan` nie zależy już od godziny uruchomienia (zamrożona data
  w teście, stan wyjątku od daty blokady Odoo liczy z zegara bazy).
- Test: `TestKreatorOdtworzeniaSprzedazy.test_nabywca_zagraniczny_z_polskim_nip`.
- Test „nabywca spoza bazy” (#44) na fikcyjnym NIP `7777777777` – `PL1111111111` zostaje w bazie po teście importu
  z katalogu (jak na 19.0 i 18.0 od 2.86).

## [2.111] – 2026-12-22

Wersja modułu: `20.0.2.111`. Wydruki KSeF faktury w podmenu „Drukuj”, nowe nazwy.

- Akcje „🖨 Drukuj fakturę KSeF (z QR)” i „📎 UPO KSeF (pobierz)” przeniesione z listy akcji (menu ⋮) do podmenu
  **Drukuj** formularza faktury (`binding_type = report`) jako **Drukuj fakturę KSeF z kodem QR** i **Drukuj
  potwierdzenie odbioru (UPO)** – bez emoji; „pobierz” nie myli się z przyciskiem „Pobierz UPO” (2.110). Działanie
  bez zmian.
- Aktualizacja istniejącej bazy (z językiem polskim) zmienia nazwy i miejsce bez migracji.
- Dokumentacja użytkownika (UPO, offline, scenariusz „nabywca pyta”): ścieżka ⋮ → Drukuj → …; nieaktualny zrzut
  menu akcji usunięty ze strony UPO.
- Test: `TestUpoIPodglad.test_wydruki_ksef_w_podmenu_drukuj`.

## [2.110] – 2026-12-22

Wersja modułu: `20.0.2.110`. Ręczne pobranie UPO faktury z numerem KSeF bez UPO (#44).

- „Historia komunikacji” faktury sprzedaży: przy numerze KSeF bez pobranego UPO (także po błędzie pobrania) w miejscu
  „Potwierdzenie Odbioru” przycisk **Pobierz UPO** – pobranie tylko na żądanie użytkownika (bez automatycznego
  pobierania dla faktur odtworzonych z KSeF).
- Pobranie: UPO zapisane już przy fakturze – tylko stan kroku; sesja znana z logu – UPO po numerze KSeF z tej sesji;
  w przeciwnym razie wyszukanie sesji (`GET /sessions`, Online, potem Batch) utworzonej od 1 dnia przed datą
  przesłania do tej daty i aktywnej po przesłaniu, dopasowanie po numerze KSeF (`GET /sessions/{ref}/invoices`),
  UPO z `GET /sessions/{ref}/invoices/ksef/{numer}/upo`.
- Zapis jak przy wysyłce: załącznik `UPO_<numer KSeF>.xml` (wydruk UPO bez zmian), stan i data kroku, numer sesji
  w zakończonym logu faktury bez sesji, wpis w historii faktury.
- Niepowodzenie (brak sesji, HTTP 403 – uprawnienie `InvoiceWrite`/`Introspection`, limit API, błąd logowania):
  powiadomienie i wpis w historii faktury; stan kroku bez zmian, przycisk zostaje.
- Bez migracji. Testy: `TestUpoReczne` (10).

## [2.109] – 2026-12-22

Wersja modułu: `20.0.2.109`. Kreator odtworzenia sprzedaży – zawężenie (filtry KSeF), etykiety typu faktur do importu (#44).

- Kreator „Odtwórz sprzedaż z KSeF”: bez pól „Tryb pobierania” i „Liczba zadań”; sekcja „Zawęź” – rodzaje faktur
  (VAT, KOR, ZAL, ROZ, UPR, KOR_ZAL, KOR_ROZ; `invoiceTypes`), nabywca (NIP albo VAT UE partnera;
  `buyerIdentifier`), numer faktury (`invoiceNumber`) albo numer KSeF (`ksefNumber`); zawężenie we wpisie
  w historii konfiguracji.
- Zadania odtworzenia: filtry w parametrach zadania, zawsze `formType = FA`; przekazywane do listy faktur
  i do zlecenia paczki, kontynuacja po limicie je przejmuje. Import zakupów bez zmian.
- Pole „Typ faktur do importu”: „Faktury zakupowe (otrzymane)” / „Faktury sprzedażowe (wystawione)” (klucze bez
  zmian) i podpowiedź: faktury sprzedażowe w automatycznym imporcie są odtwarzane jako zaksięgowane faktury
  sprzedaży, odtworzenie za okres – kreatorem; `i18n/pl.po`, `USER_GUIDE.md`.
- Testy: `TestKreatorOdtworzeniaSprzedazy` – 9 nowych (24).

## [2.108] – 2026-12-22

Wersja modułu: `20.0.2.108`. Odtwarzanie sprzedaży z KSeF – pomijanie faktur już obecnych w Odoo bez numeru KSeF (#44, etap 3).

- Faktura sprzedaży firmy bez numeru KSeF, zaksięgowana albo anulowana, jest „już w Odoo”, gdy numer (`name` albo
  `ref`) = P_2 (bez spacji na brzegach i wielkości liter) i kontrahent = nabywca: NIP / VAT UE partnera
  (z prefiksem kraju albo bez), a gdy nabywca nie ma NIP ani VAT UE – nazwa partnera = nazwa nabywcy.
- Lista faktur i paczka: zlecenie nie powstaje (metadane `invoiceNumber`, `buyer`), powód „istnieje w Odoo bez
  numeru KSeF” w statystyce zadania.
- Odtworzenie: ta sama kontrola na XML (P_2, Podmiot2) – log powiązany z fakturą z Odoo, nowa faktura nie powstaje.
- Na fakturze z Odoo wpis w historii „W KSeF jest faktura o tym numerze – nie została odtworzona” (numer KSeF,
  data przyjęcia, zadanie), raz na numer KSeF; pola faktury bez zmian.
- Tylko odtwarzanie sprzedaży – import zakupów bez zmian.
- Testy: `TestOdtworzenieSprzedazyPomijanie` (10).

## [2.107] – 2026-12-22

Wersja modułu: `20.0.2.107`. Kreator „Odtwórz sprzedaż z KSeF” (#44, etap 2).

- Konfiguracja KSeF → karta „Konfiguracja importu” → „Odtwórz sprzedaż z KSeF” (Księgowość – Administrator):
  okres dat wystawienia, dziennik sprzedaży; zadania odtworzenia w oknach najwyżej 99 dni (granice dni w czasie
  polskim), parametry: faktury wystawione (Subject1), data wystawienia (Issue), dziennik z kreatora.
- Daty blokady: twarda obejmująca okres – bez zadań; miękka (globalna, deklaracji VAT, sprzedaży) – zadania tylko
  z czasowym wyjątkiem od daty blokady (`account.lock_exception`, wszyscy użytkownicy, dzień przed początkiem
  okresu, ważność domyślnie 24 h); wyjątek odwoływany przez harmonogram po zakończeniu zadań i zleceń.
- Wpis w historii konfiguracji KSeF: kto, okres, dziennik, liczba zadań, wyjątki.
- Zadania odtworzenia nie zmieniają stanu importu zakupów (znacznik, kontynuacja, data ostatniego importu)
  i nie wstrzymują harmonogramu importu zakupów.
- Limit stron albo paczka ucięta: następne zadanie odtworzenia od początku dnia wystawienia ostatniej faktury
  (paczka: `lastIssueDate`); gdy jeden dzień przekracza limit – bez kontynuacji, opis w zadaniu.
- Nowe pola logu: `ksef_odtworzenie`, `ksef_wyjatek_blokady_ids` (bez migracji).
- Testy: `TestKreatorOdtworzeniaSprzedazy` (15), w tym księgowanie faktury z datą wcześniejszą niż ostatnia
  w dzienniku (Odoo przyjmuje, numer z sekwencji – wyższy niż faktury późniejszej).

## [2.106] – 2026-12-21

Wersja modułu: `20.0.2.106`. Kierunek korekty przy odtwarzaniu faktury z KSeF (zakup i sprzedaż, #44).

- Korekta zmniejszająca (zmiana wartości ≤ 0): korekta Odoo (`in_refund` / `out_refund`) z kwotą dodatnią –
  pozycje „stan przed” dodatnie, „stan po” ujemne. Dotąd znaki były odwrotne: rabat 20 zł dawał korektę
  −20,00 / −4,60 / −24,60 (w zakupie zwiększała koszt i zobowiązanie, w sprzedaży Odoo jej nie księgował).
- Korekta zwiększająca (zmiana > 0): faktura (`in_invoice` / `out_invoice`) z rodzajem KOR, bez powiązania
  `reversed_entry_id` (numer faktury korygowanej w polu „Numer faktury korygowanej”).
- Dotyczy KOR, KOR_ZAL i KOR_ROZ (`_ksef_ustaw_kierunek_korekty`).
- Testy: zdjęte oznaczenia znanego błędu (`test_import_korekty_kierunek_ksiegowania`, korekta sprzedaży),
  nowe testy korekty zwiększającej dla zakupu i sprzedaży.

## [2.105] – 2026-12-21

Wersja modułu: `20.0.2.105`. Odtwarzanie faktur sprzedaży z KSeF – etap 1: odtworzenie faktury (#44).
Wymaga aktualizacji modułu (nowe pola), bez migracji danych.

- Kierunek odtworzenia z zadania importu: typ podmiotu `Subject1` (faktury wystawione) – faktura sprzedaży
  (`out_invoice` / `out_refund`); pozostałe zadania, katalog lokalny i import ręczny – zakup bez zmian.
- Sprzedaż: sprzedawcą (Podmiot1) musi być firma, nabywca (Podmiot2) – inny podmiot (faktura wystawiona samemu
  sobie odrzucana); kontrahent z Podmiot2 (odtwarzany z XML, gdy go nie ma); dziennik z zadania albo pierwszy
  dziennik sprzedaży; podatki sprzedaży; faktura korygowana i istniejąca faktura szukane wśród faktur sprzedaży
  firmy; dopasowanie VAT do P_14_x, linie rozliczenia ROZ i kontrola P_15 także dla sprzedaży.
- Stan po odtworzeniu: numer z sekwencji dziennika (numer z dokumentu w `ref`), data księgowania = data
  wystawienia (P_1); faktura zaksięgowana i oznaczona jako wysłana do KSeF – numer KSeF, data przesłania
  (`invoicingDate`) i przyjęcia (`acquisitionDate`) z metadanych listy / paczki (nowe pole zlecenia
  `ksef_metadane_faktury`).
- Data wystawienia w okresie zamkniętym (data blokady) albo inny błąd księgowania: faktura nie jest księgowana
  z inną datą – pozostaje projektem z opisem w historii i zadaniem „Odtworzenie z KSeF – do wyjaśnienia”.
  Po odblokowaniu okresu (np. wyjątek od daty blokady) księgowana z datą wystawienia.
- Oznaczenie: wpis „Faktura odtworzona z KSeF” w historii (numer KSeF, data przyjęcia, P_2, zadanie), pole
  „Odtworzona z KSeF”, status obsługi „Faktura odtworzona z KSeF”, filtry „Odtworzone z KSeF” i „Odtworzone
  z KSeF – niezaksięgowane”.
- Znany błąd (poprawiony w 2.106): korekta zmniejszająca ma pozycje „przed” ujemne i „po” dodatnie –
  w sprzedaży nie daje się zaksięgować (projekt z zadaniem), w zakupie ma odwrotny kierunek księgowania.
- Testy: `tests/uzytkowe/test_odtworzenie_sprzedazy.py` (15).

## [2.104] – 2026-12-21

Wersja modułu: `20.0.2.104`. Testy utrwalające odtworzenie faktury zakupu przed odtwarzaniem faktur sprzedaży
z KSeF (#44); bez zmian w działaniu modułu.

- Nowy plik `tests/uzytkowe/test_utrwalenie_odtworzenie_sprzedazy.py` (6 testów): zakup jako projekt w dzienniku
  zakupów z numerem KSeF, skrótem XML i załącznikiem `KSeF_<nr>.xml`; partner sprzedawcy odtwarzany z `Podmiot1`;
  korekta bez faktury źródłowej (projekt, bez powiązania); KOR_ZAL i KOR_ROZ jako `in_refund`; faktura korygowana
  szukana po numerze KSeF bez względu na typ; faktura sprzedaży z tym samym numerem KSeF nie jest duplikatem zakupu.

## [2.103] – 2026-12-17

Wersja modułu: `20.0.2.103`. Opis modułu: numer wydania na początku strony.

- `static/description/index.html`: pod podtytułem linia „Wydanie 20.0.2.103 · 17.12.2026” (mniejsza czcionka) – portal
  Odoo Apps pokazuje tylko gałąź, nie pełny numer wydania.
- Test `TestOpisModulu`: numer i data na stronie zgodne z `__manifest__.py` i najnowszym wpisem changelogu
  (przy podnoszeniu wersji zmieniać też tę linię).

## [2.102] – 2026-12-17

Wersja modułu: `20.0.2.102`. Opis modułu (`static/description/index.html`).

- Lista funkcji: podmioty trzecie (Podmiot3) – role, identyfikatory, import, wydruk, wysyłka szablonem
  „+ Podmiot3 list”.
- Nowa sekcja o module XET Identyfikator zbiorczy płatności (rozszerzenie XET Base dla Odoo 20 Enterprise),
  z grafiką, bez linków.

## [2.101] – 2026-12-17

Wersja modułu: `20.0.2.101`. Wydruk: układ bloków podmiotów trzecich (#35).

- Każdy blok podmiotu trzeciego (Podmiot3) zaczyna się od „Rola: …”, pod nią nazwa i pozostałe dane (dotąd rola
  pod nazwą).
- Sekcja „Podmioty trzecie” oddzielona linią od bloków Wystawca / Nabywca, jak pozostałe sekcje wydruku.

## [2.100] – 2026-12-17

Wersja modułu: `20.0.2.100`. Odnowienie tokenu KSeF bez „Sprawdź nowy token” – aktywacja w tle, certyfikat KSeF (#30).

- **Odnowienie z certyfikatem KSeF firmy:** gdy w Odoo jest konfiguracja KSeF z ważnym certyfikatem tej samej firmy
  i środowiska, „Odnów token” generuje nowy token po zalogowaniu certyfikatem (XAdES) – KSeF nie wymaga wtedy
  zatwierdzania (open-api.json, `POST /tokens/rev2`). Nowy token od razu trafia do konfiguracji, poprzedni jest
  unieważniany. Pole **Certyfikat do odnawiania** (zakładka „Token”) – wybór konfiguracji; puste – pierwsza z ważnym
  certyfikatem. Tak samo działa automatyczne odnawianie (bez zadania „Zatwierdź nowy token KSeF”).
- **Bez certyfikatu:** nowy token generowany dotychczasowym `POST /tokens` – aktywny od razu, bez zatwierdzania,
  ważny 90 dni (open-api.json); podmiana i unieważnienie poprzedniego od razu. Dotąd `POST /tokens/rev2` w sesji
  tokenu – token czekał na zatwierdzenie, a komunikat błędnie odsyłał do Aplikacji Podatnika KSeF (nie ma tam
  zatwierdzania). Wybór ważności i początku ważności – tylko z certyfikatem. Po wycofaniu `POST /tokens` (30.09.2027)
  moduł sam przejdzie na `rev2`: token czeka na zatwierdzenie (24 godziny, podpis XAdES albo profil zaufany),
  komunikat podaje termin i podpowiada dodanie certyfikatu KSeF.
- **Aktywacja w tle:** nowe zadanie zaplanowane „aktywacja nowego tokenu KSeF” (co 15 minut, łączy się z KSeF tylko,
  gdy odnowienie jest w toku) podmienia token po zatwierdzeniu albo w dniu początku ważności i ponawia unieważnienie
  poprzedniego. Stan nowego tokenu odczytywany z KSeF (`GET /tokens/rev2/{ref}` w sesji certyfikatu): oczekuje na
  zatwierdzenie, zacznie obowiązywać, minął termin zatwierdzenia (wtedy nowy token jest usuwany z konfiguracji).
- Przycisk **„Sprawdź nowy token”** usunięty. **„Aktywuj”** – gdy nowy token czeka na zatwierdzenie, a w Odoo jest
  certyfikat KSeF firmy: zatwierdzenie certyfikatem (`POST /tokens/{ref}/approve`) i podmiana.
- Okno „Odnów token”: **Ważny od końca bieżącego tokenu** (`validFrom` godzinę przed końcem bieżącego, najwyżej
  60 dni naprzód) i **Dodaj: obsługa identyfikatorów zbiorczych**.
- **Uprawnienia tokenu:** nowe pola „Obsługa identyfikatorów zbiorczych” (CollectiveIdentifierManage) i „Wykonywanie
  operacji egzekucyjnych” (EnforcementOperations). Odnowienie kopiuje wszystkie uprawnienia bieżącego tokenu – dotąd
  te dwa ginęły. Operacje egzekucyjne – uwaga „uprawnienie, którego moduł nie używa”.
- Produkcja do 1.01.2027 (bez `rev2`) przy odnawianiu certyfikatem: `POST /tokens` – nowy token aktywny od razu,
  podmiana bez kliknięć.

## [2.99] – 2026-12-16

Wersja modułu: `20.0.2.99`. Szablon z listą Podmiot3: adres dla każdej roli (#35).

- `templates/ksef-fa3-uniwersalny-podmiot3.xet.json`: element `Podmiot3/Adres` wysyłany dla każdej roli, gdy
  podmiot ma adres (linia adresu wiersza albo adres partnera) i kraj. Dotąd tylko dla roli 2 (odbiorca) i 8 (JST
  odbiorca) – m.in. dodatkowy nabywca (rola 4), faktor (1) i dokonujący płatności (6) trafiali do KSeF bez adresu
  (Podręcznik KSeF 2.0 cz. II, rozdz. 2.2). Podmiot bez adresu albo kraju – bez elementu `Adres` (XSD: opcjonalny).
- Szablony już wczytane do bazy nie zmieniają się przy aktualizacji modułu. Aby wysyłać adres dla każdej roli:
  wczytaj plik ponownie (**Importuj JSON** – tworzy nowy szablon) i wskaż go w konfiguracji KSeF / na fakturach
  zamiast poprzedniego. Szablon uniwersalny bez zmian (rozwijany osobno).

## [2.98] – 2026-12-16

Wersja modułu: `20.0.2.98`. Import paczkami: przepustowość odtwarzania, ustawienia paczki, mniej odczytów statusu (#32).

- **„Odtworzenia faktur na przebieg kolejki”** (konfiguracja KSeF, karta „Konfiguracja importu”, domyślnie 5, od 1
  do 200): odtworzenia faktur z pobranego XML (bez połączenia z KSeF) wykonywane po krokach z KSeF, osobno dla każdej
  konfiguracji i poza limitem 5 udanych kroków. Dotąd łącznie najwyżej 5 kroków na przebieg (ok. 300 faktur na
  godzinę); np. 50 → ok. 3000 faktur na godzinę.
- **Ustawienia paczki w konfiguracji** (widoczne w trybie „Paczki do pobrania”): współczynnik rozmiaru XML
  (domyślnie 10), zapas wolnego miejsca w MB (256), maks. stopień kompresji (200) – dotąd stałe w kodzie. Zapisywane
  w parametrach zadania jak pozostałe ustawienia importu; zadania utworzone wcześniej – wartości domyślne.
- **Status paczki odczytywany tylko do gotowości:** status gotowej paczki (z linkami do części) zapamiętany w katalogu
  paczki; kolejne etapy (części, kontrola, zlecenia, zamknięcie) bez odczytu statusu z KSeF i bez logowania, dopóki
  link do następnej części jest ważny dłużej niż 5 min. Link wygasa albo błąd pobrania części – status z KSeF
  (nowe linki).

## [2.97] – 2026-12-16

Wersja modułu: `20.0.2.97`. Blokada edycji zatwierdzonej faktury – także „Dokument źródłowy” (#37).

- „Dokument źródłowy” (`invoice_origin`) – pole tylko do odczytu w Odoo, do tej pory zmienne zapisem bezpośrednim –
  po zatwierdzeniu odrzucane jak pozostałe dane faktury.

## [2.96] – 2026-12-16

Wersja modułu: `20.0.2.96`. Blokada edycji zatwierdzonej faktury (#37).

- **Faktura sprzedaży po zatwierdzeniu** (firma z krajem podatkowym PL): dane faktury tylko do odczytu – nagłówek
  (m.in. uwagi, numer referencyjny, termin płatności, tytuł płatności, adnotacje i pozostałe pola KSeF), pozycje
  (opis, produkt, ilość, cena, rabat, jednostka, VAT, kolejność, pola KSeF pozycji) i Podmiot3. Wcześniej po
  zatwierdzeniu, a nawet po wysłaniu do KSeF, dało się je zmienić (cena i ilość pozycji bez zmiany sumy faktury).
- **Lista dozwolonych, nie zabronionych:** po zatwierdzeniu można zmieniać tylko płatności i rozliczenia, sprzedawcę
  i zespół, załączniki i wiadomości, dekretację pozycji (konto, analityka) oraz pola procesu KSeF zapisywane przez
  moduł. Pozostałe pola Odoo (account) i modułu – odrzucane po stronie serwera i tylko do odczytu w formularzu;
  nowe pola nie są otwarte. Pola innych modułów – bez zmian.
- **Numer KSeF:** nadanie dozwolone, zmiana nadanego numeru – nie.
- **„Przywróć do projektu” przed wysłaniem do KSeF** – dozwolone (wpis w historii faktury), poprawka i ponowne
  zatwierdzenie. **Po wysłaniu** (numer KSeF), po wystawieniu offline i w trakcie wysyłki: przycisk ukryty,
  przywrócenie do projektu i anulowanie odrzucone – zmiana tylko fakturą korygującą (Korekta KSeF).
- **Faktura zakupu z numerem KSeF** (import z KSeF) po zatwierdzeniu: dane z faktury zablokowane; dekretacja
  (konto, analityka, produkt, odliczenie), tytuł płatności i przywrócenie do projektu – dozwolone.
- Zapis systemowy modułu poza blokadą: kontekst `ksef_bez_blokady` (np. oznaczenie pozycji faktury pierwotnej przy
  tworzeniu korekty).

## [2.95] – 2026-12-16

Wersja modułu: `20.0.2.95`. Certyfikat KSeF: wpis po pierwszym certyfikacie bez zdania o poprzednim (#36).

- Wpis w historii po zapisaniu nowego certyfikatu: zdanie „Poprzedni plik … pozostaje w załącznikach” tylko,
  gdy był poprzedni plik (wcześniej przy pierwszym certyfikacie OFFLINE – „Poprzedni plik (-) …”).

## [2.94] – 2026-12-16

Wersja modułu: `20.0.2.94`. Certyfikat KSeF: przypomnienie o końcu ważności i wniosek o nowy certyfikat z Odoo (#36).

- **Przypomnienie:** nowy harmonogram „ważność certyfikatu KSeF” (raz dziennie, bez połączenia z KSeF). Certyfikat
  AUTH (konfiguracje z logowaniem certyfikatem) albo OFFLINE wygasa w ciągu 30 dni albo jest nieważny (np. złe hasło)
  – zadanie dla administratora „Certyfikat KSeF AUTH/OFFLINE wygasa” / „… nieważny” (jedno na rodzaj, treść
  aktualizowana); certyfikat ważny albo usunięty – zadanie zamknięte.
- **„Wnioskuj o nowy certyfikat”** (administrator; zakładki „Certyfikat Podstawowy” i „Tryb Offline” – AUTH i OFFLINE
  osobno): logowanie bieżącym certyfikatem AUTH, limity, dane do wniosku z KSeF, nowy klucz EC P-256, wniosek,
  odczyt statusu (do 30 s; dłużej – ramka z przyciskiem „Sprawdź wniosek”), pobranie certyfikatu (ważny 2 lata).
  Nowy certyfikat zapisany w konfiguracji jako plik .p12 z hasłem bieżącego pliku (OFFLINE bez hasła – hasło AUTH).
- **Poprzedni certyfikat zostaje** – bez unieważniania w KSeF (ważny do końca), poprzedni plik .p12 w załącznikach.
- Wniosek niedostępny przy logowaniu tokenem (KSeF przyjmuje wnioski tylko po logowaniu podpisem / certyfikatem).
  Test na KSeF TE (ACME): wniosek po logowaniu certyfikatem KSeF – certyfikat wydany. Bez automatycznego odnawiania
  (decyzja użytkownika).
- ProviderKsefApiService: logowanie certyfikatem wydzielone do `_auth_xades()` (bez zmiany zachowania – testy
  utrwalające), `zaloguj_certyfikatem`, metody `/certificates*`.

## [2.93] – 2026-12-16

Wersja modułu: `20.0.2.93`. Token KSeF: zadanie „Token KSeF wygasa” wstrzymane w czasie zatwierdzania (#30).

- Gdy nowy token czeka na zatwierdzenie w Aplikacji Podatnika KSeF (automatyczne albo ręczne „Odnów token”),
  harmonogram nie tworzy zadania „Token KSeF wygasa”, a otwarte zamyka z adnotacją – administrator ma jedno
  zadanie: „Zatwierdź nowy token KSeF” (przy automacie). Nowy token odrzucony (niezatwierdzony w 24 godziny)
  i brak kolejnej próby – zadanie „Token KSeF wygasa” wraca przy następnym uruchomieniu.
- Zadanie „Token KSeF nieważny” – bez zmian (bez wstrzymania).

## [2.92] – 2026-12-16

Wersja modułu: `20.0.2.92`. Token KSeF: automatyczne odnawianie (#30, etap C).

- Zakładka „Token”, sekcja **„Automatyczne odnawianie”** (administrator): „Odnawiaj automatycznie” (domyślnie
  wyłączone), „Dni przed końcem ważności” (domyślnie 30), „Ważność nowego tokenu” (domyślnie 90, najwyżej 365).
- Harmonogram „ważność tokenu KSeF” (raz dziennie): gdy włączone, token aktywny i do końca ważności zostało najwyżej
  podaną liczbę dni – generuje nowy token jak „Odnów token” (te same uprawnienia) i tworzy dla administratora zadanie
  **„Zatwierdź nowy token KSeF”** (termin: 24 godziny). Zatwierdzenie w Aplikacji Podatnika KSeF – po zalogowaniu
  podpisem albo profilem zaufanym; podmiana tokenu i unieważnienie poprzedniego – przy kolejnym uruchomieniu
  harmonogramu (albo „Sprawdź nowy token”), zadanie zamykane.
- Token niezatwierdzony w 24 godziny – kolejna próba następnego dnia, **najwyżej 3** na jedno odnowienie (limit
  100 tokenów na podmiot); potem w zadaniu „Token KSeF wygasa” informacja o ręcznym odnowieniu. Licznik prób
  zerowany po podmianie tokenu.
- Środowisko bez `POST /tokens/rev2` (stary `POST /tokens`, token aktywny od razu) – pełny automat: podmiana
  i unieważnienie poprzedniego w tym samym uruchomieniu, bez zadania.

## [2.91] – 2026-12-16

Wersja modułu: `20.0.2.91`. Token KSeF: odnowienie z Odoo (#30, etap B).

- Zakładka „Token”: przycisk **„Odnów token”** (administrator). Okno z ważnością nowego tokenu (domyślnie 90 dni,
  najwyżej 365) i opisem. Moduł loguje się bieżącym tokenem i generuje w KSeF nowy token z tymi samymi
  uprawnieniami (`POST /tokens/rev2` z `validTo`; gdy środowisko nie ma jeszcze rev2 – `POST /tokens`, 90 dni).
- Nowy token wygenerowany po logowaniu tokenem KSeF trzeba **zatwierdzić w Aplikacji Podatnika KSeF w ciągu
  24 godzin** (po zalogowaniu podpisem albo profilem zaufanym, nie tokenem). Do tego czasu bieżący token działa
  bez zmian, a nowy czeka w osobnym polu (tylko administrator) – ramka „Nowy token czeka na zatwierdzenie”
  z przyciskiem **„Sprawdź nowy token”**.
- Po pierwszym udanym logowaniu nowym tokenem moduł zapisuje go w konfiguracji i **unieważnia poprzedni token**
  w KSeF (w sesji zalogowanej poprzednim tokenem – token bez uprawnienia „zarządzanie uprawnieniami” może
  unieważnić tylko siebie). Nieudane unieważnienie – ostrzeżenie i ponowienie. Token niezatwierdzony w 24 h
  KSeF odrzuca – moduł usuwa go z konfiguracji (bieżący działa dalej).
- Harmonogram „ważność tokenu KSeF” (2.90) sprawdza też raz dziennie odnowienie w toku: zatwierdzony nowy
  token, nieunieważniony poprzedni.
- Sekrety tokenów (nowego i poprzedniego) nie trafiają do wpisów w historii ani do logów.

## [2.90] – 2026-12-15

Wersja modułu: `20.0.2.90`. Token KSeF: przypomnienie o wygasaniu (#30, etap A).

- Nowy harmonogram **„🔑 Provider KSeF – ważność tokenu KSeF”** (raz dziennie, aktywny): dla konfiguracji
  z tokenem KSeF, gdy token wygasa w ciągu 30 dni albo jest nieważny (po terminie, unieważniony, nieaktywny),
  tworzy na konfiguracji KSeF jedno zadanie dla administratora („Token KSeF wygasa” / „Token KSeF nieważny”);
  kolejne dni aktualizują treść zamiast tworzyć nowe zadania, a po wymianie tokenu na ważny zadanie jest
  zamykane. Harmonogram nie łączy się z KSeF – korzysta z danych zapisanych przy ostatnim logowaniu albo
  „Sprawdź token”. Zadanie dostaje autor konfiguracji (gdy jest administratorem), inaczej użytkownik admin.
- Status tokenu spoza słownika KSeF (`FutureValue`): zapisywany jest rzeczywisty kod z `rawCode`; bez niego –
  opis „nieznany (status spoza słownika KSeF)”. Taki token jest traktowany jak nieaktywny.

## [2.89] – 2026-12-15

Wersja modułu: `20.0.2.89`. Porządki w dokumentacji.

- Przykład nazwy pliku XML eksportu (opis `_ksef_export_file_name` i wpis w changelogu) z NIP-em fikcyjnej firmy
  ACME zamiast NIP-u rzeczywistego podmiotu. Bez zmian w działaniu.

## [2.88] – 2026-12-15

Wersja modułu: `20.0.2.88`. Import paczkami: rozmiar w komunikatach (#32).

- Rozmiar części i paczki w komunikatach (np. „pobrano część 1/1 (…)”, brak miejsca na dysku): poniżej 1 MB
  w kB, poniżej 1 kB w bajtach. Dotąd każdy rozmiar poniżej 1 MB był opisany jako „1 MB” (na KSeF TE część
  z dwiema fakturami). MB i GB bez zmian.

## [2.87] – 2026-12-15

Wersja modułu: `20.0.2.87`. Import paczkami: pobranie części bez tokenu (#32).

- Pobranie części paczki zawsze bez tokenu dostępu i poza limitami API, niezależnie od hosta adresu
  (`_make_request(..., poza_limitami=True)`). Dotąd „poza API” rozpoznawane było po hoście – na KSeF TE link
  do części był na hoście API, więc moduł doklejał token i liczył wywołanie w limitach, a magazyn odpowiadał
  HTTP 403 (import paczkami nie kończył się). Dokumentacja KSeF: link do części „nie wymaga przesyłania tokenu”
  i „nie podlega limitom API”.

## [2.86] – 2026-12-15

Wersja modułu: `20.0.2.86`. Poprawka układu Podmiot3 na wydruku (#35).

- Wydruk **Faktura KSeF**: sekcja „Podmioty trzecie” z 2.85 w PDF (wkhtmltopdf) była w jednym wierszu – nagłówek
  pod wystawcą, podmioty wypchnięte za prawy margines i obcięte, drugi poza stroną. wkhtmltopdf nie zawija kolumn;
  teraz nagłówek w osobnym wierszu, podmioty po dwa w wierszu (jak Wystawca / Nabywca). Sprawdzone na PDF
  z faktury z dwoma Podmiot3 z KSeF TE.
- Wydruk utworzony w 2.85 (załącznik `KSeF-<numer>.pdf`) trzeba usunąć, żeby powstał ponownie.

## [2.85] – 2026-12-15

Wersja modułu: `20.0.2.85`. Podmiot3 na wydruku i partner bez identyfikatora (#35).

- Wydruk **Faktura KSeF** z XML (`action_preview_ksef_pdf`, sprzedaż i zakup): nowa sekcja „Podmioty trzecie” –
  każdy Podmiot3 z XML z nazwą, rolą (kod i opis albo opis roli innej), udziałem, identyfikatorem (NIP / VAT UE /
  NrID / brak), EORI, nr klienta, ID nabywcy, adresem i danymi kontaktowymi. Dotąd Podmiot3 nie był drukowany.
  Wydruk utworzony wcześniej (załącznik `KSeF-<numer>.pdf`) jest otwierany bez ponownego generowania – nowa
  sekcja pojawi się po usunięciu tego załącznika.

- Podmiot bez identyfikatora w XML (`BrakID` – np. Podmiot3 pracownik, osoba fizyczna) – przy imporcie zawsze nowy
  partner z danych XML; dotąd wyszukiwany po samej nazwie, przez co trafiał przypadkowy kontakt o tej samej nazwie
  (np. użytkownik). Podmioty z NIP / VAT UE / NrID – wyszukiwanie po identyfikatorze bez zmian.

## [2.84] – 2026-12-15

Wersja modułu: `20.0.2.84`. Szablon z listą Podmiot3 (#35).

- Nowy szablon `templates/ksef-fa3-uniwersalny-podmiot3.xet.json`: kopia szablonu uniwersalnego 20.0.1, w której
  `Podmiot3` jest pętlą po `ksef_podmiot3_ids` – w XML wszystkie podmioty trzecie z faktury (do 100), także rola
  inna z opisem, udział (rola 4), nr klienta, ID nabywcy, linia adresu z wiersza. Poza Podmiot3 bez zmian.
- Szablon uniwersalny bez zmian (wysyła pierwszy Podmiot3).
- Testy `TestSzablonPodmiot3`: zmiany tylko w poddrzewie Podmiot3, wzorce XML jak z szablonu uniwersalnego,
  trzy Podmiot3 zgodne z XSD, wysyłka i import tych samych wierszy.

## [2.83] – 2026-12-15

Wersja modułu: `20.0.2.83`. Podmiot3 – wiele podmiotów trzecich na fakturze (#35).

- Nowy model `account.move.ksef.podmiot3` i pole faktury `ksef_podmiot3_ids` (zakładka KSeF – lista
  „Podmioty trzecie (Podmiot3)”): partner, rola 1–11 albo rola inna z opisem, udział, nr klienta, ID nabywcy,
  linia adresu (domyślnie z partnera). Kontrole: najwyżej 100 podmiotów, suma udziałów do 100%, opis roli
  innej, udział 0–100%.
- Dotychczasowe pola `ksef_podmiot3_partner_id`, `ksef_podmiot3_role`, `ksef_podmiot3_address_line` – wyliczane
  z pierwszego wiersza; zapis tworzy albo zmienia pierwszy wiersz. Obecny szablon FA(3) działa bez zmian
  (wysyła pierwszy Podmiot3); wysyłka wszystkich wymaga pętli po `ksef_podmiot3_ids` w szablonie.
- Import faktur: wszystkie Podmiot3 z XML jako wiersze (rola, rola inna z opisem, udział, nr klienta,
  ID nabywcy, adres); partner wyszukiwany po NIP / VAT UE, a gdy go nie ma – odtwarzany z danych XML.
  Do 2.82 Podmiot3 nie był odczytywany.
- Migracja 20.0.2.83: faktury z Podmiot3 dostają jeden wiersz z dotychczasowych danych.

## [2.82] – 2026-12-15

Wersja modułu: `20.0.2.82`. Podmiot3 (#35) – testy utrwalające przed obsługą wielu podmiotów trzecich; bez zmian w działaniu.

- Nowy wzorzec XML `vat_podmiot3_jst` (jeden Podmiot3 – JST, odbiorca) i testy `TestPodmiot3`: dane, rola,
  adres tylko dla ról 2 i 8, `BrakID` bez NIP, linia adresu z partnera.
- Import utrwalony w obecnym stanie: Podmiot3 nie jest odczytywany (rola domyślna, partner pusty), kolejne
  wystąpienia giną – do zmiany w #35.

## [2.81] – 2026-12-15

Wersja modułu: `20.0.2.81`. Import faktur paczkami (#32) – poprawka z testu na KSeF TE.

- Kolejka KSeF nie kończy już zadania importu paczkami po zleceniu paczki: etap odłożony (oczekiwanie na
  przygotowanie, kolejna część, porcja zleceń) zostaje na bieżącej operacji zamiast przejść do „zakończone”.

## [2.80] – 2026-12-15

Wersja modułu: `20.0.2.80`. Import faktur paczkami (#32) – krok 6: zlecenia z paczki i zamknięcie importu.

- Po kontroli paczki zadanie tworzy zlecenia odtworzenia faktur porcjami (do 200 na wykonanie); zlecenie zawiera
  od razu XML z paczki – bez pobierania faktury i bez logowania. Faktury już importowane albo w toku – pominięte
  (jak przy liście faktur). Przerwanie w trakcie – wznowienie bez podwójnych zleceń.
- Zamknięcie: znacznik „Lista pobrana do” przesuwany po ostatniej porcji; paczka ucięta przez KSeF – kontynuacja
  przy następnym imporcie (jak po limicie stron listy); pliki paczki i klucz usuwane; komunikat z liczbą faktur,
  nowych i pominiętych.
- Odtworzenie faktury z pobranym już XML (lista albo paczka) bez logowania do KSeF.
- Kolejka KSeF: pierwszeństwo wysyłki i pozostałych kroków – odtworzenia faktur z importu tylko na wolne miejsca
  przebiegu (najwyżej 10 kandydatów).
- Zadanie planujące import usuwa katalogi paczek zadań zakończonych.

## [2.79] – 2026-12-15

Wersja modułu: `20.0.2.79`. Import faktur paczkami (#32) – krok 5: pobranie paczki.

- Gotowa paczka z fakturami pobierana etapami – jedna część (do 50 MB) na wykonanie zadania, odszyfrowanie
  strumieniowe do jednego archiwum ZIP w katalogu danych Odoo (`ksef_paczki/<baza>/<log>/`); sprawdzenie
  rozmiarów i skrótów części; przerwanie w połowie części – wznowienie od tej części.
- Wolne miejsce sprawdzane przed pobraniem (szacunek) i po złożeniu paczki (dokładnie). Brak miejsca kończy import
  bez ponawiania, z komunikatem ile miejsca potrzeba i ile jest dostępne oraz wskazówką: zmniejsz zakres importu
  albo zwolnij miejsce; znacznik „Lista pobrana do” bez zmian.
- Kontrola archiwum przed użyciem: nazwy i typy plików, liczba plików, stopień kompresji, zgodność `_metadata.json`
  z plikami XML. Archiwum nie do użycia kończy import bez ponawiania.
- Części paczki pobierane bez tokenu dostępu i poza limitami API (adres spoza API KSeF – ksef-docs).
- Tworzenie zleceń odtworzenia faktur z paczki – w następnej wersji; do tego czasu zadanie po kontroli paczki
  kończy się komunikatem o braku obsługi kolejnego etapu.

## [2.78] – 2026-12-15

Wersja modułu: `20.0.2.78`. Import faktur paczkami (#32) – krok 4: sprawdzanie przygotowania paczki.

- Zadanie importu z numerem paczki sprawdza jej status w KSeF (`GET /invoices/exports/{numer}`):
  - w przygotowaniu (100) – kolejne sprawdzenie po 1, 2, 4, 8, a dalej co 10 minut;
  - gotowa bez faktur (200) – zadanie kończy się, znacznik „Lista pobrana do” przesuwa się;
  - brak nowych danych (420) – zadanie kończy się bez błędu, znacznik bez zmian;
  - paczka wygasła, błąd klucza, błąd albo anulowanie po stronie KSeF (210, 415, 500, 550) – nowe zlecenie
    z nowym kluczem, najwyżej 3 razy.
- Odpowiedź KSeF w logu bez adresów części paczki (podpisane linki); w trybie paczek odpowiedź i status zapisywane
  także przy błędzie.
- Klucz paczki usuwany z logu po zakończeniu zadania.
- Pobieranie paczki z fakturami – w następnej wersji; do tego czasu zadanie kończy się komunikatem o braku
  obsługi kolejnego etapu.

## [2.77] – 2026-12-15

Wersja modułu: `20.0.2.77`. Import faktur paczkami (#32) – krok 3: tryb importu i zlecenie paczki.

- Konfiguracja KSeF, karta „Konfiguracja importu”: nowe ustawienie „Tryb importu” – „Interaktywny (lista faktur)”
  (domyślnie, bez zmian w działaniu) albo „Paczki do pobrania”. Tryb zapisywany w parametrach zadania importu.
- Tryb paczek: zadanie importu zleca w KSeF przygotowanie paczki faktur (`POST /invoices/exports`, filtr jak dla
  listy, paczka szyfrowana nowym kluczem AES-256), zapisuje numer paczki i klucz (pola dostępne tylko dla
  administratora; żądanie w logu bez klucza) i czeka minutę na kolejny etap.
- Kolejne etapy (sprawdzenie przygotowania, pobranie, zlecenia odtworzenia) – w następnych wersjach; do tego
  czasu zadanie z numerem paczki kończy się komunikatem o braku obsługi kolejnego etapu.

## [2.76] – 2026-12-15

Wersja modułu: `20.0.2.76`. Wydzielenie metod wspólnych przed importem faktur paczkami (#32) – bez zmian w działaniu modułu.

- Zlecenia importu z metadanych faktur: `_ksef_wartosci_zlecenia_importu`, `_ksef_utworz_zlecenia_importu`
  (dotąd krok 7 importu listy).
- Stan importu w konfiguracji (data ostatniego importu, znacznik pobrania, kontynuacja): `_ksef_zapisz_stan_importu`
  (dotąd krok 9 importu listy).
- Klucz AES i IV z kluczem zaszyfrowanym kluczem MF: `_nowy_klucz_symetryczny` (dotąd w `open_session`).

## [2.75] – 2026-12-15

Wersja modułu: `20.0.2.75`. Testy utrwalające przed importem faktur paczkami (#32) – bez zmian w działaniu modułu.

- Utrwalone: pola zleceń importu tworzonych z listy faktur, szyfrowanie klucza sesji (`open_session`),
  wymaganie tokenu przy odtworzeniu faktury, kolejność i liczba logów w przebiegu kolejki, żądanie do innego
  hosta przez `_make_request`.

## [2.74] – 2026-12-14

Wersja modułu: `20.0.2.74`. Import faktur z KSeF bez zdublowanych zadań.

- Import listy faktur: najpierw sprawdzane są logi importu numeru KSeF w firmie, potem faktury w Odoo. Bez nowego
  zadania, gdy faktura jest już zaimportowana, import trwa albo odtworzenie faktury skończyło się błędem (XML pobrany,
  np. faktura własna w liście) – ponowienie ręcznie z istniejącego logu. Nowe zadanie tylko po błędzie pobrania
  (log bez XML). Wcześniej każdy import listy tworzył nowy wpis z błędem dla takiej faktury.
- Sprawdzenie faktury w Odoo: każdy typ dokumentu (zakup, korekta, sprzedaż własna) w firmie importu – wcześniej
  tylko faktura zakupu, bez podziału na firmy.
- Komunikat importu listy podaje powody pominięcia.
- Testy: import listy bez zdublowanych zadań.

## [2.73] – 2026-12-14

Wersja modułu: `20.0.2.73`. Bezpieczeństwo danych w logu komunikacji. Migracja – wymaga aktualizacji modułu.

- „Dane techniczne KSeF”: token dostępu tylko jako skrót (początek…koniec, długość, termin ważności) – wcześniej
  pełny token był widoczny dla administratora.
- Podgląd payloadu i log serwera: podpis w linkach z dostępem bez logowania (np. `upoDownloadUrl` – parametr `sig`)
  ukryty; reszta adresu czytelna.
- Tokeny KSeF usuwane z logu po zakończeniu (operacja zakończona albo nieudana): token dostępu, token odświeżania
  i klucz `tokens` w kontekście wykonania i Session Runtime. Migracja czyści istniejące zakończone logi.
- Testy: dane wrażliwe w logu komunikacji.

## [2.72] – 2026-12-14

Wersja modułu: `20.0.2.72`. Nowe modele, dane i widok – wymaga aktualizacji modułu. Zgłoszenie #33 (etap 3 – limity API KSeF).

- Zakładka „Limity API” w konfiguracji KSeF (administrator): tabela limitów MF dla środowiska konfiguracji
  (wspólna dla wszystkich konfiguracji tego środowiska) – limity na sekundę, minutę i godzinę, zapas % (domyślnie 80),
  udział importu % (operacje importu 100, „Pozostałe” 50), przełącznik kontroli, „Wykorzystanie (60 min)”
  z kolorami (zielone – poniżej zapasu, żółte – zapas wyczerpany, czerwone – limit MF albo blokada) i „Zablokowane do”.
  Przycisk „Przywróć limity MF”. Wartości MF uzupełniane przy instalacji i aktualizacji; zmienione ręcznie zostają.
- Licznik wywołań: przed każdym żądaniem rezerwacja w oknach 1 s / 60 s / 60 min wobec progu (limit × zapas,
  dla importu także udział); brak miejsca – żądanie nie wychodzi, log w kolejce odkładany do zwolnienia miejsca
  (jak przy HTTP 429, bez błędu i bez licznika prób). Zasoby publiczne (wyzwanie logowania, klucze MF) bez licznika.
- Blokada po HTTP 429 obejmuje tylko grupę endpointu (np. lista faktur nie wstrzymuje wysyłki); 429 na zasobie
  publicznym – cały NIP.
- Testy: tabela limitów, zakładka, licznik, udział importu, blokada grupy.

## [2.71] – 2026-12-14

Wersja modułu: `20.0.2.71`. Nowy model – wymaga aktualizacji modułu. Zgłoszenie #33 (etap 2 – limity API KSeF).

- Odpowiedź KSeF HTTP 429 (przekroczony limit zapytań): blokada pary środowisko + NIP do terminu z nagłówka
  `Retry-After` (brak albo inny format – 60 s); do tego czasu żadne żądanie tego NIP-u nie jest wysyłane, także
  logowanie. Termin blokady tylko się wydłuża. Blokada zapisywana w osobnej transakcji.
- Log w kolejce przy limicie nie kończy się błędem: status „Oczekuje na opóźnienie MF”, termin następnej próby
  z `Retry-After`, przyczyna w komunikacie i historii kroków, licznik prób bez zmian (wcześniej: błąd, ponowienie
  za 5 min, +1 próba). Faktura nie jest oznaczana jako błędna.
- Status logowania (`/auth/{ref}`) przy 429 bez ponowień co 2 s. Przyciski (np. „Sprawdź token”): komunikat
  „Limit KSeF – spróbuj po HH:MM”.
- Testy: limity API (blokada, termin, odkładanie logów wysyłki i importu listy, kolejka).

## [2.70] – 2026-12-14

Wersja modułu: `20.0.2.70`. Bez migracji. Zgłoszenie #33 (etap 1 – przygotowanie kontroli limitów API KSeF).

- Wszystkie żądania do API KSeF z backendu Python przechodzą przez jedną metodę (`_make_request`): także
  logowanie (challenge, klucze publiczne, podpis XAdES, token KSeF, status logowania, wymiana i odświeżanie
  tokenów, odczyt tokenu). Działanie bez zmian – każde żądanie wysyła ten sam token co wcześniej, komunikaty
  błędów i ponowienia statusu logowania bez zmian. Usunięta nieużywana metoda `_make_headers`.
- Testy: wywołania HTTP do API KSeF (kolejność żądań, token w nagłówku, limity czasu, ponowienia, błędy HTTP,
  stan obecny obsługi HTTP 429); testy tokenu na wspólnej atrapie sieci.

## [2.69] – 2026-12-13

Wersja modułu: `20.0.2.69`.

- Opis modułu: usunięta powtórzona sekcja „Integracja z Krajowym Systemem e-Faktur (KSeF)” – jej akapity o backendzie
  komunikacji (w tym token KSeF) i rejestrowaniu wysyłki i UPO przeniesione do pierwszej sekcji.
- Token KSeF: dane tokenu w ramce z kolorem ważności jak przy certyfikatach – zielona (ważny), żółta (wygasa
  w ciągu 30 dni), czerwona (nieaktywny albo po terminie); komunikat przycisku „Sprawdź token” uwzględnia ważność.

## [2.68] – 2026-12-13

Wersja modułu: `20.0.2.68`. Zgłoszenie #30.

- Opis modułu: uwierzytelnianie tokenem KSeF (Aplikacja Podatnika KSeF) z kontrolą uprawnień, statusu i ważności;
  token przechowywany w konfiguracji providera; token obsługuje backend Python.
- Spis dokumentacji: numer wersji modułu.

## [2.67] – 2026-12-13

Wersja modułu: `20.0.2.67`. Zgłoszenie #30.

- Token KSeF (Aplikacja Podatnika KSeF) jako druga metoda uwierzytelniania obok certyfikatu KSeF: typ autoryzacji
  „Token KSeF” zamiast zaślepki „Token JET API” (migracja), pole tokenu tylko dla administratora, logowanie
  `/auth/ksef-token` (token i znacznik czasu szyfrowane kluczem MF), zawsze przez backend Python.
- Uprawnienia tokenu odczytywane z KSeF po każdym logowaniu (status, ważność, uprawnienia w konfiguracji):
  wysyłka wymaga „wystawianie faktur”, pobieranie zakupów – „przeglądanie faktur”; brak – operacja kończy się
  komunikatem. „Przeglądanie historii sesji” zalecane, uprawnienia administracyjne – ostrzeżenie.
- Przycisk „Sprawdź token”, kontrola NIP-u tokenu z NIP-em firmy; usunięte pola JET i martwa zakładka „Token sesyjny”.

## [2.66] – 2026-12-11

Wersja modułu: `20.0.2.66`.

- Spis dokumentacji: usunięte zapowiedzi – wyszarzony kafelek „Dla wdrożeniowca”, stopka o kolejnych
  stronach i zakomentowany kafelek „Dla developera”. Spis pokazuje tylko istniejące części dokumentacji.

## [2.65] – 2026-12-11

Wersja modułu: `20.0.2.65`. Dokumentacja użytkownika (strony HTML) uzupełniona o wydania 2.57–2.64.

- Nowa strona **Biała lista VAT i podzielona płatność (MPP)** (`doc/uzytkownik/14-biala-lista-mpp.html`):
  sprawdzenie rachunku i samego NIP, wyniki, ostrzeżenia, znacznik zał. 15 na produkcie i pozycji.
- Zaktualizowane: start (menu **Faktury KSeF**, filtry KSeF, ramka pomocy), korekta (kreator **Korekta KSeF**),
  faktury zakupowe (menu, rachunek dostawcy z KSeF, sprawdzenie przed zatwierdzeniem), scenariusze korekty
  i faktury od dostawcy, „Coś nie działa” (biała lista i MPP), słowniczek (biała lista, identyfikator zapytania MF,
  MPP, zał. 15).
- Zrzuty ekranu z instancji testowej Odoo 20 (dane kontrahentów, NIP-y i numery KSeF zamazane).
- Ramka pomocy w ustawieniach **Biała lista VAT i MPP** prowadzi do nowej strony.
- Spis dokumentacji: wersja modułu zaktualizowana.

## [2.64] – 2026-12-11

Wersja modułu: `20.0.2.64`.

- Biała lista VAT: faktura bez rachunku – przycisk (i tryb automatyczny) sprawdza sam NIP:
  `GET /api/search/nip/{nip}?date=`, status VAT podmiotu (Czynny / Zwolniony / Niezarejestrowany, brak w wykazie)
  z `requestId`; nowe pole **Status VAT (MF)** w rejestrze. Ostrzeżenie progu dla faktury bez rachunku
  zostaje (rachunku nie da się potwierdzić) – z podpowiedzią, co zrobić.
- MPP: znacznik **Zał. 15 (MPP)** na produkcie (obok podatków); faktura z takim produktem liczy się jak
  faktura z pozycjami z zał. 15. Ostrzeżenie MPP z sugestią czynności: sprzedaż – ustawić P_18A = 1 na zakładce
  KSeF, zakup – zapłacić w MPP, nieoznaczone pozycje – zaznaczyć „Zał. 15 (MPP)”. Bez automatycznych zmian.
- Testy: sam NIP (czynny, zwolniony, brak w wykazie), ostrzeżenie bez rachunku, MPP ze znacznika produktu.

## [2.63] – 2026-12-11

Wersja modułu: `20.0.2.63`.

- Biała lista VAT: przycisk **Sprawdź na białej liście** widoczny na fakturach sprzedaży i zakupu (także
  korektach) zawsze, oprócz anulowanych – wcześniej znikał bez wybranego rachunku. Bez rachunku: komunikat
  „wybierz rachunek (sprzedaż: rachunek firmy, zakup: rachunek dostawcy) i sprawdź ponownie”.
- Testy: widoczność przycisku i komunikat bez rachunku (bez zapytania do MF).

## [2.62] – 2026-12-11

Wersja modułu: `20.0.2.62`. Biała lista VAT (API MF) i ostrzeżenia MPP – stały element providera KSeF
(zamiast osobnego modułu hfb_mf_white_list, napisane od nowa).

- Przycisk **Sprawdź na białej liście** na fakturze: NIP i rachunek (sprzedaż – firma, zakup – dostawca) na dzień
  faktury; zapytanie `GET /api/check/nip/{nip}/bank-account/{rachunek}?date=` z limitem czasu; wynik z `requestId`
  w rejestrze **Dostawcy → Biała lista VAT** (tylko do odczytu), na zakładce faktury i w historii.
- Ustawienia per firma: automatyczne sprawdzanie osobno dla sprzedaży (przy zatwierdzeniu) i zakupów (przy
  imporcie z KSeF i zatwierdzeniu); progi ostrzeżeń – biała lista i MPP (domyślnie 15 000).
- Ostrzeżenia bez blokad: formularz faktury i okno **Zarejestruj płatność** (zakupy). Błąd sieci / MF nie
  blokuje importu ani zatwierdzenia.
- Import z KSeF: rachunek dostawcy z `Platnosc/RachunekBankowy/NrRB` przypisany do faktury (brakujący
  zakładany u dostawcy).
- Filtry: **Biała lista: brak pozytywnego sprawdzenia**, **MPP: zał. 15 bez P_18A**.
- Poprawka: import szablonu z JSON odtwarza zależne pliki XSD (`KodyKrajow`, `ElementarneTypyDanych`,
  `StrukturyDanych`) zapisane w eksporcie. Wcześniej walidacja pobierała je z sieci (crd.gov.pl) - przy braku
  połączenia schema się nie wczytywała (także losowe błędy testów XSD).
- Testy: 11 testów białej listy i MPP na podstawionych odpowiedziach MF; import szablonu odtwarza zależne XSD
  (schema wczytana bez sieci).

## [2.61] – 2026-12-11

Wersja modułu: `20.0.2.61`. Pomoc kontekstowa, listy faktur KSeF.

- **Pomoc kontekstowa** – stały element: ramka `.o_hfb_pomoc` (znak „?” rysowany w CSS – ten sam wygląd w Odoo
  18, 19 i 20), krótki tekst i odnośnik **Dokumentacja →**. W kreatorach: certyfikaty, Korekta KSeF, wystawienie
  OFFLINE, korekta techniczna, KSeF niedostępny.
  Odnośniki prowadzą do stron dokumentacji użytkownika (`doc/uzytkownik/`) i „przygotowanie certyfikatów”.
- Kreator **Korekta KSeF**: pole **Dziennik not technicznych** niewidoczne (wartość z ustawień #24).
- Listy faktur: filtry **KSeF: VAT / KOR / ZAL / ROZ / KOR_ZAL / KOR_ROZ / UPR**, **KSeF: korekty**,
  **Z numerem KSeF**, **Bez numeru KSeF** i grupowanie **Rodzaj faktury KSeF** (sprzedaż i zakupy).
- Menu: **Klienci → Faktury KSeF** (faktury sprzedaży wszystkich rodzajów KSeF, bez not technicznych) i
  **Dostawcy → Faktury KSeF** (zakupy z numerem KSeF) – pierwsze pozycje, nad standardowymi.
- Testy: pomoc w kreatorach (odnośnik do istniejącego pliku), dziennik not niewidoczny, filtry i grupowanie,
  menu, lista sprzedaży bez not technicznych.

## [2.60] – 2026-12-11

Wersja modułu: `20.0.2.60`. Kreator „Korekta KSeF”.

- Przycisk **Korekta KSeF** otwiera kreator zamiast pytania „Czy chcesz kontynuować?” – dokumenty powstają dopiero
  po **Utwórz korektę**, **Odrzuć** zamyka bez zmian. W kreatorze: dane faktury korygowanej (numer, data, numer
  KSeF, rodzaj korekty KOR/KOR_ZAL/KOR_ROZ), **Przyczyna korekty** (wymagana), **Typ skutku korekty** 1/2/3
  (wymagany, bez wartości domyślnej; schemat FA(3) `TTypKorekty`), **Data faktury korygującej**, **Dziennik korekt
  KSeF** i **Dziennik not technicznych** (domyślnie z ustawień #24, do zmiany).
- Ustawienia trafiają na dokumenty: przyczyna – `ref` (z niego szablon bierze `PrzyczynaKorekty`) i „Przyczyna
  korekty”, typ – „Typ korekty” (`TypKorekty`), data – data faktury korygującej i noty technicznej, dzienniki.
  Dotąd korekta dostawała typ „0 – To nie jest korekta”, przez co XML nie miał wierszy przed/po do czasu ręcznej
  zmiany typu.
- `action_create_ksef_correction` przyjmuje ustawienia kreatora jako parametry; bez nich działa jak dotąd.
- Dokumentacja: `USER_GUIDE.md` (6.5), strona użytkownika „Korekta faktury” (05).
- Testy: kreator (otwarcie bez tworzenia dokumentów, brak potwierdzenia na przycisku, odmowa bez numeru KSeF, pola
  wymagane, dzienniki z ustawień, korekta z ustawieniami kreatora i XML z `TypKorekty`, `PrzyczynaKorekty`,
  `StanPrzed`).

## [2.59] – 2026-12-11

Wersja modułu: `20.0.2.59`. Poprawka podglądu certyfikatów w formularzu konfiguracji KSeF.

- Odoo 18 i 19: **Dane certyfikatu AUTH/OFFLINE** pokazywały „Nie można otworzyć pliku .p12” mimo poprawnych
  certyfikatów, a zakładka Tryb Offline – fałszywe ostrzeżenie o braku certyfikatu Offline (od 2.46). Przyczyna:
  klient WWW czyta formularz z kontekstem `bin_size=True`, w którym załącznik zwraca rozmiar pliku zamiast
  zawartości. Odczyt pliku .p12 wymusza teraz zawartość (`bin_size=False`). Wysyłka i wydruk KOD II nie były
  dotknięte; certyfikatów nie trzeba importować ponownie.
- Dokładniejszy komunikat w ramce: plik, który nie jest plikiem .p12, oraz złe hasło albo uszkodzony plik;
  plik zapisany podwójnie w base64 – odczytywany jak przy wysyłce.
- Testy: odczyt danych certyfikatów tak jak formularz (`bin_size=True`), plik, który nie jest .p12, złe hasło.

## [2.58] – 2026-12-11

Wersja modułu: `20.0.2.58`. Dane certyfikatów w konfiguracji KSeF, porządki formularza.

- Konfiguracja KSeF: **Dane certyfikatu AUTH** (zakładka Certyfikat Podstawowy) i **Dane certyfikatu OFFLINE**
  (zakładka Tryb Offline) – informacyjnie, z wgranego pliku .p12: typ (Authentication/Offline wg keyUsage),
  właściciel, wystawca, numer seryjny, ważność, klucz. Ramka zielona – ważny, żółta – wygasa w ciągu 30 dni,
  czerwona – wygasł, zły typ, brak klucza, nie da się otworzyć pliku lub hasła. **Identyfikator właściciela**
  (PESEL/NIP z certyfikatu) – tylko dla administratora.
- Usunięta zakładka **Sesja KSeF v2** (sam nieaktualny opis, bez pól).
- Kreator **Importuj certyfikaty**: hasło .p12 w osobnej sekcji **Plik .p12** (z linią, jak sekcje AUTH i OFFLINE).
- Testy: dane certyfikatu (brak, po imporcie, wygasa, zły typ, złe hasło), identyfikator tylko dla administratora,
  brak zakładki Sesja KSeF v2, sekcje kreatora.

## [2.57] – 2026-12-11

Wersja modułu: `20.0.2.57`. Kreator certyfikatów i zakładki konfiguracji KSeF.

- Kreator **Importuj certyfikaty** od nowa: bez wyboru backendu (Python/Java); sekcje **Certyfikat AUTH**
  (klucz prywatny, certyfikat, hasło klucza – wymagany) i **Certyfikat OFFLINE (SIGN)** do KOD II (opcjonalny),
  **Hasło dla wygenerowanego certyfikatu .p12** (bez powtórzenia); przyciski tylko **Import** i **Odrzuć**
  (dotąd: Importuj i konwertuj, Anuluj, Zapisz, Odrzuć). Bez stanów, logu i pola „Nadpisz istniejące”.
- Import: kontrola typu certyfikatu po keyUsage (AUTH – Digital Signature, OFFLINE – Non-Repudiation; ksef-docs
  `certyfikaty-KSeF.md`) i ważności AUTH; wpis w chatterze konfiguracji (nr seryjny, ważność), powiadomienie
  i zamknięcie kreatora. Naprawione: import samego AUTH kasował certyfikat OFFLINE i przestawiał backend
  komunikacji – teraz certyfikat offline zostaje, backend bez zmian. Bez `commit` w trakcie importu.
- Przycisk **Importuj certyfikaty**: jedna ikona certyfikatu (`verified`, ikony Odoo 20), bez emoji.
- Konfiguracja KSeF – kolejność zakładek: **Certyfikat Podstawowy** | **Tryb Offline** | **Konfiguracja importu**
  (typ autoryzacji certyfikat) albo **Token** | **Tryb Offline** | **Konfiguracja importu** (token); dalej Opcje
  i Sesja KSeF v2. Dotychczasowe nazwy: Certyfikat, JET API Token, Import Configuration.
- Zakładka **Token**: „Wybierz uprawnienia powiązane z tokenem” – 6 pól (wystawianie faktur, przeglądanie faktur,
  przeglądanie uprawnień, zarządzanie uprawnieniami, zarządzanie jednostkami podrzędnymi, przeglądanie historii
  sesji – generowanie UPO), kody `TokenPermissionType` z `open-api.json`. Zaślepka: zapisywane, jeszcze
  niesprawdzane – do implementacji tokenów.
- Odoo 20: ikony przycisków „Uzupełnij podatki KSeF” i „Logi” Latarni (`fa-percent`, `fa-list`) nie wyświetlały się –
  zamienione na `percent` i `format_list_bulleted` (ikony Odoo 20 bez prefiksu `fa-`).
- Dokumentacja: `USER_GUIDE.md`, `docs/przygotowanie-certyfikatow.md`, strona „przygotowanie certyfikatów”
  (nowy kreator, bez nieistniejących obrazków), `JAVA-CLIENT.md`; usunięte zdania „SIGN obecnie nieużywany”.
- Testy: kreator (pola, przyciski, import AUTH z zachowaniem OFFLINE, import z OFFLINE, zamienione i wygasłe
  certyfikaty), kolejność zakładek, uprawnienia tokenu.

## [2.56] – 2026-12-10

Wersja modułu: `20.0.2.56`. Dokumentacja trybu offline KSeF – porządki (#27, etap 7).

- Strony `doc/offline/`: usunięte notatki robocze i numery linii w kodzie;
  przy zadaniach automatycznych – zalecenia: kolejka KSeF musi być aktywna, rola Latarni KSeF.

## [2.55] – 2026-12-10

Wersja modułu: `20.0.2.55`. Dokumentacja trybu offline KSeF – UML i BPMN (#27, etap 7).

- Nowe strony `static/description/doc/offline/` (podlinkowane ze spisu dokumentacji): przegląd (rodzaje trybu, terminy,
  zadania automatyczne, przyciski), stany logu i faktury z regułą terminu dosłania,
  sekwencje (wystawienie, monitor, kolejka, korekta techniczna, dni wolne), procesy BPMN.
- Pliki BPMN 2.0 dla Camunda Modeler w `static/description/doc/offline/bpmn/`.
- Bez zmian w kodzie.

## [2.54] – 2026-12-10

Wersja modułu: `20.0.2.54`. Tryb offline KSeF – korekta techniczna (#27, etap 6; ksef-docs `offline/korekta-techniczna.md`).

- Przycisk „Korekta techniczna KSeF” na fakturze offline odrzuconej przez KSeF (bez numeru KSeF, po poprawnej
  weryfikacji). Kreator pokazuje przyczynę odrzucenia, zasady z dokumentacji (bez zmiany treści faktury, nie dla braku
  uprawnień) i wymaga potwierdzenia.
- Korekta: nowy XML z szablonu (zgodny z XSD; identyczny z odrzuconym – zatrzymana), nowy log „oczekuje na dosłanie”
  ze skrótem faktury pierwotnej; odrzucony log – zastąpiony; wysyłka przez monitor offline i kolejkę (2.53); wpis
  w chatterze z oboma skrótami. Kolejna korekta (po odrzuceniu poprzedniej) wskazuje nadal fakturę pierwotną.
- Żądanie wysyłki korekty: `offlineMode: true` i `hashOfCorrectedInvoice` (sesja interaktywna).
- Logi offline (dosłanie i korekta) wysyłane zawsze przez backend Python – backend Java nie przekazywał
  `offlineMode`, więc faktura offline trafiała do KSeF jak zwykła faktura online. Oba backendy uwierzytelniają się
  tym samym certyfikatem AUTH. Zwykła wysyłka – według ustawienia backendu, bez zmian.
- `invoicingMode` – usunięte już w 2.39.

## [2.53] – 2026-12-10

Wersja modułu: `20.0.2.53`. Tryb offline KSeF – kolejka i dosłanie (#27, etap 5).

- Faktura offline czeka na monitor offline: kolejka KSeF nie bierze logu offline, dopóki monitor go nie zwolni
  (Latarnia nie zgłasza niedostępności/awarii i udaje się uwierzytelnienie). Wcześniej log offline był wysyłany przez
  kolejkę od razu, z pominięciem monitora i Latarni.
- Błąd techniczny dosłania (połączenie, uwierzytelnienie, sesja) – faktura wraca do „Offline – oczekuje na dosłanie”
  (historia prób w logu) i jest ponawiana przez monitor bez limitu prób, także po terminie (oznaczenie i zadanie
  z 2.50). Wcześniej backend Java po 3 próbach kończył w błędzie, a monitor takich faktur nie obsługiwał.
- Odrzucenie faktury offline przez KSeF (błąd merytoryczny) – stan błędu bez ponawiania, wpis w chatterze i zadanie
  „Faktura offline odrzucona przez KSeF” (dalej: korekta techniczna – etap 6).
- W dniu terminu dosłania, gdy faktury nie ma jeszcze w KSeF – wpis w chatterze i zadanie „Termin dosłania do KSeF
  mija dziś” (raz na termin).
- Migracja: logi offline czekające na dosłanie przechodzą pod monitor; logi, które utknęły w błędzie po wyczerpaniu
  prób (backend Java), wracają do oczekiwania. Wysyłka online bez zmian.

## [2.52] – 2026-12-10

Wersja modułu: `20.0.2.52`. Tryb offline KSeF – weryfikacja przed wystawieniem (#27).

- „Wystaw fakturę OFFLINE” tylko dla faktury po poprawnej weryfikacji („Weryfikacja Poprawna”), jak „Zatwierdź
  wysłanie”: przycisk ukryty, a kreator i wystawienie blokowane z komunikatem. Warunek wypadł w 2.41 przy zmianie
  warunków widoczności przycisku.
- XML zamrażany przy wystawieniu offline (z próby online albo wygenerowany) walidowany XSD – przy błędach wystawienie
  zatrzymane z listą błędów (KOD I liczony jest z tego XML, a KSeF odrzuciłby fakturę dopiero przy dosłaniu).
- Cofnięcie faktury do szkicu kasuje wynik weryfikacji – po zmianach trzeba zweryfikować fakturę ponownie (dotyczy
  też wysyłki online; wcześniej „Weryfikacja Poprawna” zostawała po edycji).

## [2.51] – 2026-12-10

Wersja modułu: `20.0.2.51`.

- Manifest: nazwa „XET Base – KSeF 2.0, XML i EDI dla Odoo 20”, opis (summary): KSeF 2.0, wysyłka i import FA(3),
  UPO, kody QR OFFLINE i CERTYFIKAT, tryby offline24, offline, awaryjny i awaria całkowita z Latarnią KSeF.
- Opis modułu w Aplikacjach (`static/description/index.html`): nagłówek zgodny z nową nazwą, nowa sekcja
  „KSeF 2.0 w Odoo – funkcje” (wysyłka i import FA(3), UPO, KOD I i KOD II, tabela trybów offline z terminami
  dosłania, Latarnia KSeF, termin dosłania i dni ustawowo wolne, KOR, GTU, XAdES, XSD, LocalDir).

## [2.50] – 2026-12-10

Wersja modułu: `20.0.2.50`. Tryb offline KSeF – terminy dosłania (#27, etap 4).

- Termin dosłania wg `tryby-offline.md`: offline24 – następny dzień roboczy po dacie wystawienia; offline – następny
  dzień roboczy po zakończeniu niedostępności; awaryjny – 7 dni roboczych od zakończenia awarii (kolejna awaria
  w tym okresie liczy termin od nowa); awaria ogłoszona w okresie dosyłania – 7 dni roboczych od jej zakończenia;
  awaria całkowita – bez terminu. Zdarzenie trwające – termin nieznany do czasu ogłoszenia końca.
- Dni robocze bez sobót, niedziel i dni z nowej tabeli **Dni ustawowo wolne (KSeF)** (Księgowość → Konfiguracja):
  wspólna dla firm (termin jest ustawowy – wolne dni firmy go nie wydłużają), wypełniana wyliczeniem dla roku
  bieżącego i 2 kolejnych (święta stałe, Wielkanoc i święta od niej, Wigilia od 2025) przy instalacji, aktualizacji,
  co miesiąc i przyciskiem „Uzupełnij lata”; administrator dodaje wpisy ręczne albo wyłącza wpis (dzień roboczy) –
  wyliczenie nie przywraca wyłączonych. Koniec dnia w czasie polskim (wcześniej: tylko weekendy, czas UTC, termin
  liczony raz przy wystawieniu).
- Pola „Termin dosłania do KSeF” i „Podstawa terminu dosłania” w zakładce KSeF; liczone na nowo przy każdym
  przebiegu monitora offline; zmiana terminu – wpis w chatterze.
- Po upływie terminu monitor nie wysyła na siłę (wcześniej: wysyłka mimo niedostępnego KSeF): faktura oznaczona
  „termin przekroczony”, wpis w chatterze, zadanie dla osoby odpowiedzialnej, ostrzeżenie w zakładce KSeF.
- Filtry listy faktur: „KSeF: do dosłania”, „KSeF: termin dosłania mija dziś”, „KSeF: termin dosłania przekroczony”.

## [2.49] – 2026-12-10

Wersja modułu: `20.0.2.49`. Poprawka aktualizacji.

- Aktualizacja z wersji sprzed Latarni KSeF (< 2.36) przerywała się błędem `relation
  "communication_provider_ksef_latarnia" does not exist`: wartość domyślna pola `latarnia_config_id` (2.39) była
  liczona dla istniejących konfiguracji KSeF, zanim powstała tabela Latarni. Teraz w tej sytuacji pole zostaje puste
  (= Latarnia produkcyjna). Sprawdzone testem aktualizacji 2.35 → 2.49 w Dockerze.

## [2.48] – 2026-12-10

Wersja modułu: `20.0.2.48`. Tryb offline KSeF – wydruki (#27).

- Kody QR: KOD I z lewej (pod nim „OFFLINE” albo numer KSeF), opis i link pośrodku, KOD II z prawej (pod nim
  „CERTYFIKAT”); bez obramowań tabeli z CSS raportu. Jeden wspólny blok dla wydruku faktury Odoo (Drukuj/Wyślij)
  i wydruku **Faktura KSeF** z XML (wcześniej osobny blok z `display: flex` i bez KOD II).
- **Faktura KSeF** (z XML) dla faktury wystawionej offline: przycisk widoczny po wystawieniu offline (poza awarią
  całkowitą), PDF z zamrożonego XML zapisany jako załącznik `KSeF-OFFLINE-<numer faktury>.pdf`; w nagłówku „Numer
  KSeF: OFFLINE”, rodzaj trybu offline i data wystawienia. Bez ważnego certyfikatu Offline – komunikat zamiast PDF.
  Po nadaniu numeru KSeF załącznik offline zostaje bez zmian; przycisk tworzy osobny `KSeF-<numer KSeF>.pdf`.

## [2.47] – 2026-12-10

Wersja modułu: `20.0.2.47`.

- Wydruk faktury z kodami QR KSeF: układ tabelą – KOD I i KOD II obok siebie, napisy „OFFLINE”/numer KSeF
  i „CERTYFIKAT” pod kodami, link i opis z prawej. W 2.46 układ oparty na `display: flex` (nieobsługiwany przez
  wkhtmltopdf) dawał kody jeden pod drugim i napisy na środku strony.
- Instrukcja: fakturę offline przekazujemy klientowi przez **Wyślij** (oficjalny PDF); **Drukuj** przed **Wyślij**
  daje w Odoo proformę. Zapisany oficjalny PDF nie zmienia się po dosłaniu do KSeF (pozostaje „OFFLINE” – tak
  faktura została wystawiona).

## [2.46] – 2026-12-10

Wersja modułu: `20.0.2.46`. Tryb offline KSeF – KOD II i wydruk faktury offline (#25, #27).

- Certyfikat KSeF typu Offline (pole „SIGN keystore”) na nowej karcie **Tryb offline** konfiguracji KSeF – widoczny
  także przy logowaniu tokenem. Kontrola przy zapisie: plik i hasło, klucz prywatny, keyUsage Non-Repudiation
  (certyfikat uwierzytelniający odrzucany), RSA min. 2048 albo EC P-256, ważność. Stan: nr seryjny, ważność, klucz.
- KOD II (`kody-qr.md`): link `…/certificate/Nip/{NIP}/{NIP sprzedawcy}/{nr seryjny}/{skrót}/{podpis}`, podpis
  RSASSA-PSS (SHA-256, MGF1, sól 32) albo ECDSA P-256 (IEEE P1363), Base64URL; skrót ten sam co w KOD I.
- Wydruk i e-mail faktury offline od chwili wystawienia: KOD I z napisem „OFFLINE” (po nadaniu numeru – numer
  KSeF) i KOD II z napisem „CERTYFIKAT”. Bez ważnego certyfikatu Offline wydruk zatrzymany z komunikatem.
  Awaria całkowita – wydruk bez kodów QR.
- Kreator „Wystaw fakturę OFFLINE”: ostrzeżenie o braku ważnego certyfikatu Offline.

## [2.45] – 2026-12-10

Wersja modułu: `20.0.2.45`. Migracja: `migrations/20.0.2.45/post-migrate.py` (włączenie monitora offline).
Tryb offline KSeF – dosłanie (#27).

- Monitor offline KSeF domyślnie włączony, także po aktualizacji z wcześniejszej wersji.
- Warunek dosłania: Latarnia KSeF (wskazana w providerze KSeF) nie zgłasza trwającej niedostępności ani awarii
  **i** udaje się uwierzytelnienie. Bez aktualnych danych z Latarni decyduje uwierzytelnienie.
- Przebieg Latarni bez trwającej niedostępności/awarii uruchamia monitor offline od razu (bez czekania na jego cykl).
- Awaria całkowita: bez dosłania (brak obowiązku przesłania do KSeF); status „Awaria całkowita – bez obowiązku
  przesłania do KSeF”.
- „Zatwierdź wysłanie” przy niedostępności lub awarii wg Latarni: wybór „Wystaw fakturę OFFLINE” / „Wyślij mimo to”.
- Zakładka KSeF faktury offline: ostrzeżenie, gdy monitor offline jest wyłączony.
- Poprawka: monitor offline przerywał pracę przy odczycie terminu dosłania (zapis `isoformat()` nieczytany
  przez `Datetime.from_string`), gdy KSeF był niedostępny – terminowe „bezpiecznikowe” dosłanie nie działało.

## [2.44] – 2026-12-10

Wersja modułu: `20.0.2.44`.

- Okienko z opisem stanu KSeF (po najechaniu myszką na znacznik nad „Historią komunikacji”): nieprzezroczyste tło
  i kolor tekstu motywu (`static/src/scss/ksef_latarnia.scss`, zmienne Odoo – jasny i ciemny motyw). W 2.43 tło
  było przezroczyste i treść nieczytelna.

## [2.43] – 2026-12-10

Wersja modułu: `20.0.2.43`. Tryb offline KSeF (#27).

- Wystawienie offline – wpis w chatterze jako zapis decyzji (podstawa wystawienia w danym trybie): rodzaj trybu,
  uzasadnienie, zdarzenie KSeF z Latarni (okres, rodzaj, ID zdarzenia w Latarni albo wpis ręczny, środowisko),
  stan KSeF wg Latarni w chwili wystawienia, hash XML. Zastępuje wpis „Użytkownik potwierdził…”.
- Stan KSeF z Latarni na fakturze: kompaktowy znacznik nad „Historią komunikacji” (ta sama szerokość) zamiast
  banera na całą szerokość – „KSeF dostępny” / „KSeF – planowana niedostępność” / „KSeF niedostępny” / „Stan KSeF
  nieznany”; powód i podpowiedź trybu offline po najechaniu myszką.

## [2.42] – 2026-12-10

Wersja modułu: `20.0.2.42`. Tryb offline KSeF – obsługa przez użytkownika (#27).

- „Wystaw fakturę OFFLINE” otwiera kreator: stan KSeF z Latarni, rodzaj trybu, zdarzenie KSeF (lista i podpowiedź –
  zdarzenia rodzaju trybu obejmujące datę wystawienia faktury), uzasadnienie. Zastępuje okienko potwierdzenia
  i komunikat „Wybierz rodzaj trybu OFFLINE” zgłaszany po kliknięciu.
- „Tryb wystawienia KSeF” tylko do odczytu – zmienia go wyłącznie wystawienie offline. Wcześniej ręczna zmiana
  ukrywała przycisk i wymagała powrotu do „online”.
- Zakładka KSeF: rodzaj trybu, zdarzenie i uzasadnienie widoczne (tylko do odczytu) po wystawieniu offline.
- Faktura sprzedaży przed wysyłką: baner ze stanem KSeF z Latarni providera KSeF (dostępny / niedostępność /
  awaria / brak danych), przy niedostępności i awarii z podpowiedzią trybu offline. Wysyłki nie blokuje.
- Nowy model `ksef.offline.wizard` (uprawnienia: Fakturowanie).

## [2.41] – 2026-12-10

Wersja modułu: `20.0.2.41`. Tryb offline KSeF – etap 2 (#27).

- „Wystaw fakturę OFFLINE” bez wcześniejszej próby online: XML jest generowany przy wystawieniu (te same kontrole
  co „Zatwierdź wysłanie”, w tym reguły biznesowe) i zamrażany w logu offline – kolejka wysyła dokładnie ten plik.
  Po nieudanej próbie online – jak dotąd kopia XML z tej próby.
- Hash KOD I liczony z zamrożonego XML logu offline; nadpisuje wartość zapamiętaną wcześniej na fakturze.
- Warunki: faktura sprzedaży zaksięgowana, bez numeru KSeF, niewysłana; przycisk widoczny tylko wtedy.
- Poprawka: wystawienie offline po prawdziwej próbie online przerywał zapis operacji `send_invoice`
  (wartość spoza pola „Operacja”; log eksportu nie ma operacji).
- `account.move._ksef_przygotuj_xml()` – wspólne przygotowanie XML dla eksportu i trybu offline.

## [2.40] – 2026-12-10

Wersja modułu: `20.0.2.40`.

- Szablon źródłowy FA(3): `FaWiersz/P_7` = opis pozycji, a gdy pusty – `product_id.display_name` (nazwa z kodem
  produktu) zamiast `product_id.name`. Odoo 20 nie wpisuje nazwy produktu do opisu pozycji, gdy produkt nie ma
  opisu sprzedaży. Szablony już zaimportowane na instancjach nie zmieniają się – wymagają aktualizacji osobno.
- Weryfikacja i wysyłka: pozycja bez opisu i bez produktu blokuje dokument komunikatem „brak nazwy towaru lub
  usługi (P_7)” zamiast błędu XSD.
- Nowe testy w `tests/uzytkowe/test_wzorce_xml.py`.

## [2.39] – 2026-12-10

Wersja modułu: `20.0.2.39`. Migracja: `migrations/20.0.2.39/pre-migrate.py` (rodzaje trybu offline).

### Tryb offline KSeF – etap 1: rodzaje trybu wg ustawy (#27)

- **Rodzaj trybu OFFLINE** wg ustawy i `tryby-offline.md`: **Offline24**, **Niedostępność KSeF – tryb offline**,
  **Awaria KSeF – tryb awaryjny**, **Awaria całkowita KSeF** (zamiast „Awaria KSeF (MF)”, „Awaria po stronie
  podatnika”, „Tryb uzgodniony / organizacyjny”). Migracja: „Awaria KSeF (MF)” → niedostępność KSeF, pozostałe →
  Offline24 (na fakturach i w logach offline).
- **Zdarzenie KSeF (Latarnia) na fakturze:** niedostępność i awarie wymagają wskazania zdarzenia z rejestru Latarni
  (lub wpisu ręcznego) pasującego do trybu; trwające zdarzenie podpowiada się przy wyborze trybu. Na fakturze
  widać początek i koniec zdarzenia (podstawa terminów – kolejny etap).
- **Latarnia KSeF w providerze KSeF:** nowe pole wskazujące konfigurację Latarni (domyślnie produkcyjną, także dla
  KSeF test); z niej pochodzą baner stanu i zdarzenia dla faktur. Do testu trybów offline wystarczy przełączyć
  Latarnię na środowisko testowe; provider produkcyjny KSeF z Latarnią testową – czerwone ostrzeżenie.
- **Poprawki wystawienia offline:** log źródłowy zamykany ze statusem „Ostrzeżenie” (wcześniej nieistniejący status
  `superseded` – zapis kończył się błędem); nieudana wysyłka online (stan „Błąd”) nie blokuje już „Wystaw offline”
  jako „aktywny proces OFFLINE”. Oba błędy wykrył test utrwalający przed zmianą; nie były zgłaszane z instancji.
- **Zapytanie do KSeF bez `invoicingMode`** (pola nie ma w `SendInvoiceRequest`); tryb offline zgłasza `offlineMode`.
- Termin dosłania bez zmian (następny dzień roboczy) – kolejne etapy #27.
- Lista logów komunikacji: kolumna **Status** (wynik operacji: sukces / ostrzeżenie / błąd) zamiast statusu KSeF.
- Nowe testy: `tests/uzytkowe/test_tryb_offline.py`.

## [2.38] – 2026-12-10

Wersja modułu: `20.0.2.38`. Migracja: `migrations/20.0.2.38/post-migrate.py` (środowisko przebiegów Latarni).

### Latarnia KSeF – poprawki po testach 2.37 (#27)

- **Dane formularza z bieżącego środowiska:** po zmianie środowiska konfiguracji zakładka „Zdarzenia” pokazywała
  zdarzenia poprzedniego środowiska, a „Ostatni stan KSeF” – jego stan. Teraz zakładka pokazuje zdarzenia
  wybranego środowiska (z Latarni i ręczne), a zmiana środowiska czyści ostatni stan.
- **Stan KSeF tylko z przebiegów tego samego środowiska:** przebieg ma zapisane środowisko (`lat_environment`,
  widoczne w zakładce „Latarnia KSeF” logu); przebieg innego środowiska nie potwierdza dostępności. Migracja
  uzupełnia środowisko istniejących przebiegów (z adresu żądania, a bez niego z konfiguracji).
- **Środowisko testowe:** baner (konfiguracja Latarni, provider KSeF) i pomoc pola „Środowisko KSeF” informują, że
  środowisko testowe Latarni służy do testowania integracji, a jego komunikaty nie muszą odpowiadać dostępności
  KSeF test. Stan 2026-12-10: Latarnia testowa zwraca stałe komunikaty ze stycznia 2026 (awaria i awaria całkowita
  bez zakończenia), produkcja – `AVAILABLE`.
- Nowe testy w `tests/uzytkowe/test_latarnia_ksef.py`.

## [2.37] – 2026-12-09

Wersja modułu: `20.0.2.37`. Migracja: `migrations/20.0.2.37/post-migrate.py` (przeliczenie `provider_model`).

### Latarnia KSeF – poprawki po testach 2.36 (#27)

- **Formularz providera: pole „Konfiguracja” nieaktywne dla Latarni** – `provider_model` jest teraz liczony
  z `_provider_model_map()` (także słownik awaryjny przy wywołaniu pluginu). Moduł, który nadpisywał
  `_compute_provider_model` mapą typów (np. `hfb_xet_products`), dawał Latarni puste `provider_model`; teraz
  wystarczy rozszerzyć mapę. Migracja przelicza `provider_model` istniejących providerów.
- **Jedna konfiguracja Latarni = jeden provider** – drugi provider wskazujący tę samą konfigurację jest odrzucany
  z komunikatem (przebiegi używają providera tworzonego automatycznie z konfiguracją).
- **Baner stanu KSeF** na formularzu konfiguracji Latarni i na formularzu providera KSeF: KSeF dostępny
  (z zapowiedziami na 7 dni), planowana niedostępność – tryb offline, awaria – tryb awaryjny, awaria całkowita
  (z terminem dosłania faktur) albo brak aktualnych danych z Latarni (dane starsze niż godzina).
- **„Sprawdź stan KSeF”** pokazuje także tytuły aktywnych komunikatów z `/status`.
- Nowe testy w `tests/uzytkowe/test_latarnia_ksef.py`.

**Po aktualizacji:** jeśli provider typu Latarnia KSeF został utworzony ręcznie (bez konfiguracji), połącz go
z konfiguracją bez innego providera albo usuń – konfiguracja ma już providera utworzonego automatycznie.

## [2.36] – 2026-12-09

Wersja modułu: `20.0.2.36`. Bez migracji (nowe modele, pola i zadania dodaje aktualizacja modułu).

### Latarnia KSeF – komunikaty o niedostępności i awariach KSeF (#27)

Pierwszy krok planu zgodności trybu offline z wymogami ustawowymi: terminy dosłania faktur offline liczy się
od zakończenia niedostępności lub awarii KSeF, które Ministerstwo Finansów publikuje w Latarni KSeF
(publiczne API bez autoryzacji, `GET /messages`, `GET /status`).

- Nowy typ providera **`ksef_latarnia`** i konfiguracja **Latarnia KSeF** (XET Base → Konfiguracja →
  Konfiguracja Dostawców): środowisko testowe/produkcyjne, limity prób i blokady; każda konfiguracja ma swój
  rekord `communication.provider`. Przyciski **Sprawdź stan KSeF** i **Pobierz komunikaty teraz**.
- **Każde pobranie to jeden przebieg w `communication.log`** (etapy: pobranie komunikatów → zapis zdarzeń →
  zakończenie): odpowiedź Latarni w `payload_response`, liczniki, wynik, ponowienia z opóźnieniem, najwyżej
  jeden aktywny przebieg na konfigurację, odzyskiwanie przerwanego etapu. Przebiegi Latarni nie trafiają do
  kolejki KSeF.
- Rejestr **Komunikaty Latarni KSeF** (Faktury → Konfiguracja): planowana niedostępność, awaria, awaria
  całkowita – jedno zdarzenie na `eventId` i środowisko (początek i koniec awarii łączone), trwała historia,
  wpisy ręczne.
- Zadania **Latarnia KSeF – inicjowanie przebiegów** (15 min) i **– przetwarzanie przebiegów** (1 min),
  domyślnie wyłączone.
- Rejestr nie zmienia jeszcze wystawiania ani terminów faktur offline – kolejne etapy #27.
- Nowe testy: `tests/uzytkowe/test_latarnia_ksef.py`.

**Po aktualizacji:** utwórz konfigurację Latarni dla używanego środowiska KSeF i włącz oba zadania; serwer
Odoo musi mieć dostęp do `api-latarnia(-test).ksef.mf.gov.pl`.

## [2.35] – 2026-12-09

Wersja modułu: `20.0.2.35`. Bez migracji (nowe pole dodaje aktualizacja modułu). Testy: 131/131 na 20/19/18.

### Import listy faktur: faktury nieudane wracają na listę (#26)

W 2.34 kolejny import listy zaczynał się od „Lista pobrana do”. Znacznik przesuwał się po pobraniu
listy, a nie po imporcie faktur, więc faktura, której pobranie skończyło się błędem (np. po przekroczeniu
limitu zapytań KSeF i wyczerpaniu prób), nie wracała na listę i nie była importowana.

- Każdy import listy obejmuje co najmniej ostatnie **„Dni wstecz”** (× 24 h). Faktury, których pobranie
  się nie udało, wracają na listę i dostają nowe zadanie pobrania; faktury już zaimportowane są pomijane.
- **„Lista pobrana do”** wyznacza początek zakresu tylko wtedy, gdy jest starsza niż „Dni wstecz”
  (np. po przerwie w imporcie) – faktury z tego okresu nie zostaną pominięte.
- Nowe pole **„Kontynuacja listy od”**: po osiągnięciu „Maksymalnej ilości stron” kolejny import
  kontynuuje listę od miejsca przerwania (wcześniej tę rolę pełniła „Lista pobrana do”); czyszczone
  po pobraniu pełnej listy.

**Po aktualizacji:** „Dni wstecz” określa, jak długo nieudane faktury wracają na listę. Większa wartość
to więcej stron w każdym imporcie listy (KSeF: 20 zapytań o listę na godzinę).

## [2.34] – 2026-12-09

Wersja modułu: `20.0.2.34`. Bez migracji (nowe pole dodaje aktualizacja modułu). Testy: 129/129 na 20/19/18.

### Import listy faktur z KSeF zgodny z konfiguracją (#26)

Zapytanie o listę faktur (`POST /invoices/query/metadata`) było wykonywane niezgodnie z konfiguracją KSeF:
rozmiar strony z pola zadania (50) zamiast z konfiguracji, tylko pierwsza strona wyniku, zakres obcięty
do pełnych dni, typ podmiotu na stałe w kodzie, a częstotliwość z konfiguracji nie działała. Gdy w zakresie
było więcej faktur niż rozmiar strony, nowsze faktury nie były importowane.

- **Jedno źródło parametrów – konfiguracja KSeF** (zakładka Import Configuration). Zadanie importu
  listy zapisuje komplet parametrów przy utworzeniu (`ksef_import_params`, także pola zadania „Rozmiar
  strony paginacji” i „Importuj z ostatnich (dni)”), wykonanie używa wyłącznie ich. Log pokazuje
  dokładnie to, co wysłano do KSeF.
- **Wszystkie strony wyniku:** `pageOffset` do `hasMore = false`, limit „Maksymalna ilość stron”,
  przy `isTruncated = true` wznowienie od daty ostatniej faktury – wg scenariusza przyrostowego KSeF.
  Po osiągnięciu limitu stron kolejny import kontynuuje od miejsca przerwania (ostrzeżenie w komunikacie).
- **Typ podmiotu z konfiguracji** („Typ faktur do importu”) zamiast stałej w kodzie.
- **Zakres według daty trwałego zapisu w KSeF** (`PermanentStorage`), sortowanie rosnące, z ograniczeniem
  do `permanentStorageHwmDate`; daty w UTC (sufiks `Z`) bez obcinania do pełnych dni.
- Nowe pole **„Lista pobrana do”**: data, do której lista została pobrana w całości; kolejny import
  zaczyna od niej. Puste pole – zakres od chwili sprzed „Dni wstecz” (× 24 h).
- **Częstotliwość importu działa:** po udanym imporcie zapisywana jest „Data ostatniego udanego
  importu” (chwila zaplanowania zadania), więc harmonogram stosuje „Częstotliwość importu (godziny)”,
  a „Następny zaplanowany import” pokazuje prawdziwą datę. Tolerancja 5 min – cron co godzinę startuje
  kilka sekund przed upływem pełnej godziny.
- Komunikat i log: faktyczna liczba faktur (wcześniej zawsze 0 – pole `invoiceCount` nie występuje
  w tej odpowiedzi KSeF), liczba stron, nowych i pominiętych.
- Opisy pól rozmiaru strony: KSeF przyjmuje od 10 do 250 faktur na stronę.
- Daty z KSeF z dowolną liczbą cyfr ułamka sekundy (Python 3.10 w Odoo 18 przyjmował tylko 3 albo 6).
- Nowe testy: `tests/uzytkowe/test_import_listy_ksef.py`.

**Po aktualizacji:** sprawdź „Częstotliwość importu (godziny)” w konfiguracji KSeF – zaczyna obowiązywać
(wcześniej import uruchamiał się co godzinę niezależnie od tej wartości).

## [2.33] – 2026-12-09

Wersja modułu: `20.0.2.33`. Bez migracji. Poprawki tekstów.

- Kreator importu certyfikatów: komunikat o algorytmie – KSeF przyjmuje certyfikaty z kluczem RSA albo EC
  (krzywa P-256), zamiast nieprawdziwego „KSeF wymaga algorytmu RSA” (dokumentacja KSeF: certyfikaty KSeF).
- Pole SIGN keystore (.p12): opis „Wymagany do obsługi trybu Offline”.
- JAVA-CLIENT.md: usunięte nieprawdziwe i nadmiarowe treści (tryb offline, odoo.sh, obietnice, historia wersji).
- Usunięty test `test_pole_sign_opisane_jako_nieuzywane` (utrwalał nieaktualny opis pola).

## [2.32] – 2026-12-09

Wersja modułu: `20.0.2.32`. Bez migracji. Testy: 117/117 na 20/19/18.

### PDF UPO: czas „Wygenerowano” w strefie użytkownika (#23)

- Stopka PDF z UPO pokazywała czas serwera w UTC (o 1 h zimą / 2 h latem wcześniej niż czas polski),
  przez co PDF wyglądał na „wygenerowany” przed podpisaniem UPO. Teraz czas jest w strefie użytkownika
  (`fields.Datetime.context_timestamp`), format bez zmian.
- Nowy test `test_pdf_upo_czas_wygenerowania_w_strefie_uzytkownika` (zima i lato, Europe/Warsaw).

## [2.31] – 2026-12-09

Wersja modułu: `20.0.2.31`. Bez migracji. Tylko porządki w kodzie – działanie bez zmian.

- `models/communication_provider_ksef.py`: usunięty zakomentowany warunek `_check_certificate_credentials`
  z komunikatem „Dla autoryzacji certyfikatem wymagane są oba keystore (AUTH i SIGN)” – martwy kod
  z nieprawdziwą tezą (certyfikat SIGN nie jest używany w komunikacji z KSeF).

## [2.30] – 2026-12-09

Wersja modułu: `20.0.2.30`. Migracja: podpis aplikacji w istniejących szablonach
(`migrations/20.0.2.30/post-migrate.py`).

### Nazwa modułu: XET Base

- Menu główne modułu: **XET Base** (wcześniej „XET Provider”); dokumentacja i opisy ścieżek menu
  zaktualizowane.
- Podpis aplikacji w XML FA(3) – element `Naglowek/SystemInfo`: **Odoo XET Base** (wcześniej
  „Aplikacja Podatnika Odoo”). Zmieniona stała w szablonach dostarczanych z modułem.
- Migracja zmienia ten podpis także w szablonach już zaimportowanych do bazy – tylko tam, gdzie
  była dawna wartość domyślna; podpis ustawiony ręcznie przez wdrożeniowca zostaje.

## [2.29] – 2026-12-08

Wersja modułu: `20.0.2.29`. Bez migracji. Tylko plik tłumaczeń.

- `i18n/pl.po`: usunięte 2 nieaktualne wpisy z dawnymi komunikatami kreatora importu
  („Dla backendu Java wymagany jest również certyfikat / klucz prywatny SIGN”) – kreator od 2.28
  nie wymaga SIGN, a komunikaty nie występują już w kodzie.

## [2.28] – 2026-12-08

Wersja modułu: `20.0.2.28`. Bez migracji.

### Kreator importu certyfikatów: SIGN opcjonalny także dla Java Client

- Kreator **Importuj certyfikaty** w wariancie **Java Client** wymaga już tylko certyfikatu AUTH.
  Pola SIGN są opcjonalne; podane muszą być kompletną parą (certyfikat + klucz). Klient Java
  nigdy nie odczytywał SIGN, a wymóg zmuszał do wgrywania zbędnego pliku i drugiej kopii klucza.
  Dotychczasowe obejście (import w wariancie Python i zmiana backendu) nie jest już potrzebne.
- Istniejące providery bez zmian – zapisany SIGN zostaje.

### Usunięte nieprawdziwe opisy

- Podpowiedź pola **Użyj Python** (`use_python_http`): zamiast „Java JAR nadal używany dla
  autoryzacji (XAdES signing)” – opis rzeczywistego podziału operacji; Python sam podpisuje XAdES.
- Komunikaty kreatora po imporcie: bez „Java JAR będzie używał SIGN do podpisywania dokumentów”.
- `przygotowanie-certyfikatow.html`, krok 2: warianty kreatora to Python / Java Client
  (nie „AUTH / SIGN”).
- `i18n/pl.po`: usunięte nieaktualne wpisy z tezą o dwóch certyfikatach dla Javy i o podpisywaniu dokumentów certyfikatem SIGN.
- `JAVA-CLIENT.md`, `USER_GUIDE.md`, `docs/przygotowanie-certyfikatow.md`: bez obejścia przez
  wariant Python.

## [2.27] – 2026-12-08

Wersja modułu: `20.0.2.27`. Bez migracji. Tylko dokumentacja.

### Dokumentacja: XAdES w obu backendach (uzupełnienie 2.26)

- `AUTHOR.md`: zamiast „pełna obsługa XAdES” (Java) i „uproszczona obsługa XAdES” (Python) –
  oba klienty uwierzytelniają się podpisem XAdES certyfikatem KSeF; klient Java na oficjalnym SDK MF.
- Podpowiedź pola „Backend komunikacji” w kreatorze importu: klient Java używa tylko AUTH.
- Opis modułu (`static/description/index.html`): podpis XAdES nie odróżnia backendów – oba
  uwierzytelniają się jednym certyfikatem KSeF.

## [2.26] – 2026-12-08

Wersja modułu: `20.0.2.26`. Bez migracji. Bez zmian w działaniu.

### Dokumentacja: certyfikat SIGN i XAdES

- Sprostowanie: podpis XAdES nie jest cechą wyłącznie klienta Java – oba backendy uwierzytelniają
  się w KSeF podpisem XAdES certyfikatem **AUTH**. Certyfikat **SIGN** jest obecnie nieużywany
  (moduł przekazuje go klientowi Java, ale klient go nie odczytuje), a KSeF 2.0 nie przewiduje
  podpisywania dokumentów drugim certyfikatem. Drugi typ certyfikatu KSeF – `Offline` – służy
  wyłącznie do kodu QR II w trybie offline, którego moduł nie obsługuje.
- `JAVA-CLIENT.md`: nowe uzasadnienie wyboru klienta Java (oficjalne SDK MF, druga niezależna
  implementacja, przyszły tryb offline) i sekcja „Certyfikaty AUTH i SIGN” z obejściem wymogu SIGN
  w kreatorze importu (wariant Python, potem zmiana backendu na Java Client).
- `docs/przygotowanie-certyfikatow.md`, `static/description/przygotowanie-certyfikatow.html`,
  `USER_GUIDE.md`, `ARCHITECTURE.md`: SIGN opcjonalny i nieużywany, typy certyfikatów KSeF.
- Pole **SIGN keystore (.p12)** z podpowiedzią „obecnie nieużywany”; teksty kreatora **Importuj
  certyfikaty** mówią, że SIGN jest wymagany przez kreator, ale nieużywany w komunikacji.

### Testy

- `tests/konfiguracja/test_provider.py`: podpowiedź pola SIGN; kreator w wariancie Java Client
  wymaga SIGN, w wariancie Python – nie.

## [2.25] – 2026-12-08

Wersja modułu: `20.0.2.25`. Bez migracji.

### Klient Java: bez limitu pamięci workerów Odoo

- Proces Javy nie dziedziczy już miękkiego limitu przestrzeni adresowej workera Odoo
  (`limit_memory_hard`, domyślnie 2,5 GB), w którym JVM nie startowała. Przed uruchomieniem Javy
  moduł podnosi miękki limit do twardego (`preexec_fn`); workery Odoo zachowują swój limit, a pamięć
  Javy ograniczają `-Xmx2g` i `-XX:MaxMetaspaceSize=512m`. Zwiększanie `limit_memory_hard` do 6 GB
  nie jest już potrzebne – poza twardym limitem ustawionym w systemie (opis: `JAVA-CLIENT.md`,
  „Limit pamięci workerów Odoo”).

### Testy

- `tests/uzytkowe/test_komunikacja_ksef.py`: prawdziwy proces uruchomiony jak Java ma miękki limit
  równy twardemu przy limicie Odoo w procesie testów; podnoszony jest tylko miękki limit, do twardego.

## [2.24] – 2026-12-08

Wersja modułu: `20.0.2.24`. Bez migracji.

### Klient Java: środowisko z modułu dodatkowego

- Nowa metoda providera KSeF `_ksef_java_srodowisko()` – punkt zaczepienia dla modułu dodatkowego
  z gotową paczką klienta Java (polecenie Java, katalog plików JAR, wspólny JAR). Bez modułu
  dodatkowego wartości pochodzą z pól **Polecenie Java** i **Ścieżka do plików JAR** – bez zmian.
- Tryb „jeden JAR + klasa główna”: zamiast siedmiu identycznych plików JAR (~22 MB każdy) wystarcza
  jeden, uruchamiany `java -cp <JAR> <klasa główna operacji>` (`KSEF_JAVA_KLASY_GLOWNE`). Operacja
  bez klasy (np. `download_upo`) kończy się czytelnym błędem bez uruchamiania Javy.
- Opis: `JAVA-CLIENT.md`, „Środowisko Java z modułu dodatkowego”.

### Testy

- `tests/uzytkowe/test_komunikacja_ksef.py`: środowisko z pól providera, polecenie Java ze
  środowiska, tryb „jeden JAR” (klasa główna, wysyłka bez argumentów JSON, klasy wszystkich operacji,
  operacja bez klasy), wybór pliku JAR ze środowiska.

## [2.23] – 2026-12-07

Wersja modułu: `20.0.2.23`. Bez migracji. Tylko dokumentacja.

### Klient Java na odoo.sh – status

- `JAVA-CLIENT.md`, sekcja „Odoo.sh”: uwaga, że Odoo nie potwierdziło jeszcze, czy na odoo.sh wolno
  uruchamiać przenośne JRE 17 spoza obrazu kontenera. Do czasu potwierdzenia na odoo.sh zalecany
  jest backend Python; backend Java – po potwierdzeniu w zgłoszeniu do pomocy technicznej Odoo.

## [2.22] – 2026-12-07

Wersja modułu: `20.0.2.22`. Bez migracji.

### Korekta KSeF: przypomnienie o dziennikach (#24)

- **Ustawienia → Fakturowanie → XET Base**: przy pustym polu dziennika podpowiedź – korekty
  w numeracji faktur sprzedaży; noty techniczne w dzienniku faktur dają luki w numeracji not
  kredytowych na liście (zalecany osobny dziennik).
- **Zalecenie dla wdrożeń aktualizowanych do 2.21+:** ustaw „Dziennik korekt KSeF” i „Dziennik not
  technicznych KSeF” (dwa dzienniki typu Sprzedaż, np. `KOR` i `NTK`). Bez nich korekty działają
  jak przed 2.21, ale ukryte noty techniczne zużywają numery not kredytowych w dzienniku faktur.
  Opis: `USER_GUIDE.md` (6.5).

### Testy

- `tests/uzytkowe/test_korekta.py`: podpowiedzi przy pustych dziennikach w ustawieniach.

## [2.21] – 2026-12-07

Wersja modułu: `20.0.2.21`. Migracja: znacznik „Nota techniczna KSeF” dla not utworzonych
przy wcześniejszych korektach KSeF.

### Korekta KSeF: nota techniczna i dzienniki (#24)

- Korekta KSeF tworzy – kreatorem Odoo „Odwróć i utwórz nową” – notę kredytową na całą fakturę
  korygowaną (nota techniczna, nie idzie do KSeF) i nową fakturę (korekta KSeF). Nota ma teraz
  znacznik **Nota techniczna KSeF** (`ksef_nota_techniczna`).
- Nowa sekcja **Ustawienia → Fakturowanie → XET Base**:
  - **Ukryj noty techniczne korekt KSeF** (domyślnie włączone) – noty techniczne znikają z list
    faktur i not kredytowych; filtr **Noty techniczne KSeF** pokazuje je mimo to; księgowanie,
    rozrachunki, raporty i numeracja bez zmian,
  - **Dziennik korekt KSeF** – korekty KSeF w osobnym dzienniku (osobna numeracja),
  - **Dziennik not technicznych KSeF** – noty techniczne w osobnym dzienniku.
  Puste dzienniki: jak dotąd, dziennik faktury korygowanej.
- Poprawka: nota techniczna jest wiązana z korektą także w trybie „Odwróć i utwórz nową”
  (dotąd kod szukał jej w wyniku kreatora, który zawiera tylko nową fakturę).
- `USER_GUIDE.md` (6.5): opis noty technicznej i ustawień.

### Wygląd

- Nowa ikona modułu (`static/description/icon.png`, kafelek w menu i w Aplikacjach): logo XET Base.

### Testy

- `tests/uzytkowe/test_korekta.py`: znacznik noty, ukrycie na listach (domyślnie, filtr,
  wyłączenie przełącznika), dzienniki z ustawień (XML korekty zgodny z XSD), dzienniki domyślne,
  oznaczenie istniejących not (migracja).

## [2.20] – 2026-12-07

Wersja modułu: `20.0.2.20`. Bez migracji (nowe pole ma wartość domyślną `java` – zachowanie bez zmian).

### Backend Java: Java spoza PATH (np. odoo.sh)

- Nowe pole providera KSeF **Polecenie Java** (widoczne przy backendzie Java): `java` albo pełna
  ścieżka do programu, np. przenośnego JRE 17 w `~/data/java` na odoo.sh, gdzie Javy nie ma
  w systemie i nie można jej zainstalować.
- Brak Javy pod wskazaną ścieżką: komunikat „Java not found: <ścieżka> (pole „Polecenie Java”…)”
  zamiast ogólnego „Java execution failed”.
- `JAVA-CLIENT.md`: pole **Polecenie Java** i instalacja JRE oraz plików JAR na odoo.sh.

### Testy

- `tests/uzytkowe/test_komunikacja_ksef.py`: polecenie Java z providera, wartość domyślna,
  czytelny błąd przy braku Javy.

## [2.19] – 2026-12-07

Wersja modułu: `20.0.2.19`. Bez migracji (nowe pola podglądu są wyliczane, nie zapisywane w bazie).

### Tokeny KSeF w logu komunikacji (#20, punkt 3)

- Zakładka **Payload** logu komunikacji pokazuje podgląd bez danych wrażliwych: tokeny KSeF
  skrócone do początku i końca (np. `eyJh…X9kQ (1234 zn.)`), klucz AES sesji i wektor IV ukryte,
  metadane (ważność tokenów, numery referencyjne) czytelne.
- Pełne dane (Request/Response JSON, Kontekst wykonania, Session Runtime) – tylko dla administratora
  systemu, w osobnej zakładce **Payload – pełne dane**. Dotąd pola były ukryte tylko w widoku:
  użytkownik z rolą „Wysyłka faktur do KSeF” mógł je odczytać przez API.
- Maskowanie w logu serwera obejmuje też klucz AES i IV (`aesKeyBase64`, `ivBase64`, `iv`).
- Moduł nadal przechowuje pełne dane w bazie – są potrzebne w kolejnych krokach wysyłki.

### Testy

- `tests/uzytkowe/test_komunikacja_ksef.py`: podgląd logu bez tokenów i klucza AES; pełne dane
  niedostępne dla użytkownika bez roli administratora systemu.

## [2.18] – 2026-12-07

Wersja modułu: `20.0.2.18`. Bez migracji. Tylko dokumentacja.

### JAVA-CLIENT.md

- Gotowe pliki JAR klienta Java: wydanie
  [v2.0.0](https://github.com/Hadron4biz/xet-ksef-java-client/releases/tag/v2.0.0) projektu
  xet-ksef-java-client (z sumami SHA-256) – instalacja bez budowania.
- Nowa sekcja „Limit pamięci workerów Odoo”: przy `workers > 0` JVM nie startuje z domyślnym
  `limit_memory_hard` (2,5 GB); objaw w logu i zalecane wartości `limit_memory_hard` /
  `limit_memory_soft`.

## [2.17] – 2026-12-07

Wersja modułu: `20.0.2.17`. Bez migracji.

### Log serwera przy backendzie Java

- Komunikaty diagnostyczne klienta Java (stderr: kroki, kody HTTP) trafiały do logu Odoo jako
  ERROR przy każdym wywołaniu, także udanym. Teraz na poziomie DEBUG; ERROR tylko, gdy proces Java
  kończy się błędem (kod wyjścia różny od 0).
- Błąd startu Javy wypisany na stdout (np. za mało pamięci przy `limit_memory_hard`) – przyczyna
  w komunikacie zamiast „No error message”.

### Testy

- `tests/uzytkowe/test_komunikacja_ksef.py`: udane wywołanie Javy bez ostrzeżeń w logu, błąd JVM
  z przyczyną na stdout.

## [2.16] – 2026-12-07

Wersja modułu: `20.0.2.16`. Bez migracji.

### Logowanie do KSeF przed każdym krokiem

- Przed każdym krokiem wysyłki (otwarcie sesji, wysyłka, zamknięcie, status) moduł logował się do
  KSeF od nowa („Tokens invalid, running auth”), choć token jest ważny 15 minut. Przyczyna:
  porównanie daty ważności z KSeF (ze strefą czasową, `…+00:00`) z czasem bez strefy kończyło się
  błędem, a ten był traktowany jak nieważny token. Teraz porównanie w UTC – ważny token jest
  używany ponownie. To samo przy planowaniu importu listy faktur (tokeny providera).
- Odczyt daty ważności przyjmuje 7 cyfr ułamka sekundy (format KSeF) także w Pythonie 3.10.
- Komunikat „Tokens invalid” w logu serwera podaje przyczynę.

### Testy

- `tests/uzytkowe/test_komunikacja_ksef.py`: token ważny (format KSeF i „Z”), token wygasły,
  tokeny providera przy planowaniu importu (ważne i w buforze 5 minut).

## [2.15] – 2026-12-07

Wersja modułu: `20.0.2.15`. Migracja: przeliczenie komunikatu KSeF na fakturach odrzuconych
przed tą wersją (`migrations/20.0.2.15/post-migrate.py`). Zgłoszenie #20.

### Przyczyna odrzucenia na formularzu faktury

- Przy odrzuceniu faktury przez KSeF formularz faktury pokazywał tylko ogólny błąd (dane sesji
  albo „Operacja zakończona błędem”), a przyczyna – np. „Duplikat faktury – numer FV/… jest już
  w KSeF” z numerem KSeF istniejącej faktury – była tylko w logu komunikacji. Teraz komunikat
  faktury (`ksef_process_message`) przy błędzie bierze komunikat z logu; widoczny na osi „Historia komunikacji” pod „Błąd przyjęcia przez KSeF”.
  Gdy log nie ma komunikatu – jak dotąd dane sesji z odpowiedzi KSeF.

### Testy

- `tests/uzytkowe/test_komunikacja_ksef.py`: komunikat faktury przy duplikacie (numer faktury
  i numer KSeF), log bez komunikatu (dane sesji), migracja przelicza komunikat faktur odrzuconych
  wcześniej.

## [2.14] – 2026-12-04

Wersja modułu: `20.0.2.14`. Bez migracji. Zgłoszenie #20. Zmiany przygotowane jako 2.12 – wersja nieopublikowana, równolegle z 2.13 (szablon FA(3)); publikowane razem jako 2.14.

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

## [2.13] – 2026-12-04

Wersja modułu: `20.0.2.13`. Zgłoszenie #15. Bez migracji – zmiana pliku
`templates/ksef-fa3-uniwersalny.xet.json`; szablony już zaimportowane w bazie się nie zmieniają
(nowy plik trzeba zaimportować: **XET Provider → Kreatory → Import szablonu XET JSON**).

### Szablon FA(3) 20.0.1

Szablon z modułu ujednolicony z `arkusz-szablonow` 18.0.0 (46 faktur wszystkich typów przyjętych
przez KSeF test 2026-12-01), w nazwie wersja Odoo:

- **`P_6`** (data dostawy) tylko, gdy jest podana i różni się od daty wystawienia (objaśnienia
  FA(3)); wcześniej zawsze, także równa dacie wystawienia.
- **Nabywca z UE z 10-cyfrowym numerem VAT** (np. SK) trafiał do `NIP` – teraz `NIP` tylko dla
  nabywcy z Polski (kraj PL, prefiks PL albo 10 cyfr bez kraju); pozostali `KodUE` + `NrVatUE`
  lub `KodKraju` + `NrID`. Tak samo `Podmiot3`.
- **`PrefiksPodatnika` PL** przy WDT (`0 WDT`) i `np II`.
- **Płatność:** stany `paid`, `reconciled` i `in_process` (ten sam szablon działa w Odoo 18/19,
  gdzie płatność nieuzgodniona z wyciągiem ma stan `in_process`, i w Odoo 20).
- **`NrRB`** z pola rachunku właściwego dla wersji Odoo (`sanitized_account_number` w 20,
  `sanitized_acc_number` w 18 i 19). Na gałęziach 18.0/19.0 szablon miał nazwę pola z Odoo 20 –
  faktura z rachunkiem bankowym nie dawała się wygenerować.
- Węzeł `Podmiot3/DaneIdentyfikacyjne/IDWew` bez stanu `error` (nieużywany).
- Bez zmian: numeracja `NrWierszaFa` w korekcie (1, 1, 2, 2 – wiersz po korekcie ma numer wiersza
  korygowanego), `NrWierszaZam` 1..n, `ZamowienieWiersz`.

### Testy

- Nowy `tests/uzytkowe/test_szablon_pola.py` (8 testów): rachunek bankowy, zapłata całości
  i częściowa, `P_6` równa/różna od daty wystawienia, nabywca SK z 10-cyfrowym VAT UE,
  `PrefiksPodatnika` przy WDT i bez niego. Na szablonie sprzed zmiany 3 padają (`P_6`, SK, WDT),
  na 19.0/18.0 także rachunek bankowy.
- Wzorce XML: bez `P_6` (data dostawy = data wystawienia) – jedyna zmiana w 5 wzorcach.
## [2.11] – 2026-12-04

Wersja modułu: `20.0.2.11`. Bez migracji. Zgłoszenie #20.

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

## [2.10] – 2026-12-04

Wersja modułu: `20.0.2.10`. Bez migracji – zmiany tylko w plikach dokumentacji i opisu modułu.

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

## [2.9] – 2026-12-03

Wersja modułu: `20.0.2.9`. Aktualizacja uruchamia migrację (nazwa pliku raportu). Zgłoszenie #14.

### Poprawki

- **Drukuj → „Faktura XML-KSeF” nie działał** – pole `print_report_name` (nazwa pobieranego pliku)
  miało zwykły tekst `Faktura KSeF-XML`, a Odoo oblicza je jako wyrażenie Python → błąd raportu.
  Teraz `'KSeF-%s' % (object.ksef_number or object.name)` (plik `KSeF-<numer KSeF>.pdf`, jak w 16.0).
  Migracja `20.0.2.9` poprawia wartość we wszystkich aktywnych językach. Przycisk „Faktura KSeF”
  działał bez zmian.

### Testy

- `test_nazwa_pliku_przy_drukowaniu_z_menu` bez `@znany_blad`; test migracji sprawdza też
  `print_report_name` w pl_PL. Razem 55 testów.

## [2.8] – 2026-12-03

Wersja modułu: `20.0.2.8`. Aktualizacja uruchamia migrację (nazwa raportu). Zgłoszenie #2.

### Poprawki

- **Nazwa raportu „Faktura XML-KSeF” po aktualizacji** – wersje do 2.1 przy każdym podglądzie
  („Faktura KSeF”) zapisywały nazwę raportu `KSeF-<numer>` w języku użytkownika. Wersja 2.2 przestała
  to robić, ale aktualizacja z XML przywracała tylko wartość źródłową (en_US), więc np. w pl_PL
  w Ustawienia → Techniczne → Raporty i w menu Drukuj zostawała stara nazwa. Migracja `20.0.2.8`
  przywraca „Faktura XML-KSeF” we wszystkich aktywnych językach.

### Testy

- `tests/uzytkowe/test_upo_i_podglad.py`: przywrócenie nazwy raportu w pl_PL. Razem 54 testów.

## [2.7] – 2026-12-03

Wersja modułu: `20.0.2.7`. Aktualizacja nie wymaga migracji danych. Zgłoszenie #13.

### Poprawki

- **Formatowanie wartości według typów XSD** (`models/xml_xsd_value_formatter.py`): brakujący import
  `time` – węzeł `xsd:dateTime` z samą datą i węzeł `xsd:time` przerywały generowanie XML
  (`NameError`). Szablony FA(3) tego nie wywoływały (`DataWytworzeniaFa` ma pattern).

### Testy

- `tests/logika/test_formatowanie_xsd.py` – 4 testy. Razem 53 testów.

## [2.6] – 2026-12-03

Wersja modułu: `20.0.2.6`. Aktualizacja nie wymaga migracji danych. Zgłoszenie #10.

### Poprawki

- **Podgląd PDF faktury zakupu w firmie bez providera KSeF** (np. firma zagraniczna, do której
  import z katalogu skierował fakturę): podgląd nie powstawał – „Brak skonfigurowanego providera
  KSeF dla tej firmy” (kod QR). Teraz adres QR (KOD I wystawcy) pochodzi z providera KSeF innej
  firmy w bazie; bez żadnego providera podgląd powstaje bez kodu QR. Faktura sprzedaży nadal
  wymaga providera KSeF swojej firmy.

## [2.5] – 2026-12-03

Wersja modułu: `20.0.2.5`. Aktualizacja nie wymaga migracji danych. Zgłoszenie #10.

### Poprawki

- **Import zakupu – nabywca z innego kraju UE** (np. firma czeska w tej samej bazie): w XML nabywca
  ma `KodUE` + `NrVatUE` zamiast `NIP`, więc wersja 2.4 go nie rozpoznawała i faktura trafiała do
  firmy konfiguracji LocalDir. Teraz firma jest ustalana także po numerze VAT UE, porównywanym
  z NIP-em firmy w Odoo (także zapisanym bez kodu kraju – wtedy z kodem kraju firmy).
- Log serwera `[LocalDir] Zaimportowano …` podaje firmę, do której trafiła faktura.

### Testy

- `test_import_wiele_firm.py`: nabywca z UE (`KodUE` + `NrVatUE`). Razem 49 testów.

## [2.4] – 2026-12-03

Wersja modułu: `20.0.2.4`. Aktualizacja nie wymaga migracji danych. Zgłoszenie #10.

### Poprawki

- **Import z katalogu (LocalDir) w bazie z kilkoma firmami** – faktura zakupu powstawała zawsze
  w firmie konfiguracji LocalDir, także gdy była wystawiona na inną firmę. Teraz trafia do firmy
  nabywcy (NIP z `Podmiot2`, także `Podmiot3`); firma konfiguracji ma pierwszeństwo, gdy jej NIP
  pasuje. Gdy żadna firma nie ma NIP-u nabywcy – plik trafia do katalogu błędów z komunikatem.
  Import przyciskiem wymaga dostępu użytkownika do firmy nabywcy.
- **Kontrola nabywcy przy imporcie** (`action_restore_ksef_invoice`): faktura wystawiona na inną
  firmę niż firma logu jest odrzucana z nazwą właściwej firmy (dotąd sprawdzany był tylko sprzedawca).
- Faktury zaimportowane wcześniej do niewłaściwej firmy trzeba poprawić ręcznie (usunąć lub anulować
  i zaimportować plik ponownie).

### Testy

- `tests/uzytkowe/test_import_wiele_firm.py` – 3 testy. Razem 48 testów.

## [2.3] – 2026-12-03

Wersja modułu: `20.0.2.3`. Aktualizacja uruchamia migrację, która **zmienia nazwy podatków**
(niżej). Zgłoszenie #9.

### Podatki KSeF

- Stawkę w XML (`P_12`, `P_13_x`) identyfikuje nazwa podatku zgodna z typem `TStawkaPodatku`
  z definicji typów szablonu: `23`, `8`, `5`, `0 KR`, `0 WDT`, `0 EX`, `zw`, `oo`, `np I`, `np II`.
- Przy instalacji, aktualizacji i z przycisku **Uzupełnij podatki KSeF** (konfiguracja KSeF)
  moduł dla firm z polskim planem kont:
  - przemianowuje podatki `l10n_pl` (ten sam rekord – konta, grupa i znaczniki raportu VAT
    zostają): „23% G”, „23% S” → `23`, „8%” → `8`, „5%” → `5`, „0%” → `0 KR`, „0% Exempt” → `zw`,
    „0% EU G” → `0 WDT`, „0% EX G” → `0 EX` (sprzedaż; po stronie zakupu odpowiednio
    `23`, `8`, `5`, `0 KR`, `zw`); nazwa ustawiana we wszystkich językach,
  - tworzy brakujące (`oo`, `np I`, `np II`; sprzedaż i zakup) na wzór podatku 0% –
    **konta i znaczniki raportu VAT do sprawdzenia przez księgową**,
  - niczego nie usuwa; gdy podatek o docelowej nazwie już istnieje – pomija i zapisuje w raporcie.
- Stawek historycznych `22`, `7`, `4`, `3` nie tworzy. Przypisanie `np I`, `np II`, `oo` do
  podatków `l10n_pl` czeka na decyzję księgowej (#9).
- Import faktur zakupu szuka najpierw podatku o nazwie równej stawce z XML (`P_12`).
- Skutek dla XML: faktury z podatkami 0%, zw, WDT i eksportu dostają właściwe pola `P_13_6_x`,
  `P_13_7` (wcześniej szablon nie rozpoznawał nazw z planu kont `l10n_pl`).

### Dokumentacja

- `USER_GUIDE.md` – nowy rozdział 5.7 „Podatki KSeF” (zasada nazw, tabela przemianowań,
  przycisk, co sprawdza księgowa, uwaga przy aktualizacji) i wiersz w „Rozwiązywaniu problemów”.
- `docs/pola_podatkow.md` – nazwy podatków = stawki KSeF i odpowiadające im pola `P_13_x`.
- Instrukcja użytkownika (scenariusz błędów weryfikacji) – błąd stawki VAT: przycisk
  **Uzupełnij podatki KSeF**.

### Testy

- `tests/konfiguracja/test_podatki_ksef.py` – 5 testów. Razem 45 testów.

## [2.2] – 2026-12-02

Wersja modułu: `20.0.2.2`. Aktualizacja nie wymaga migracji danych.

### Poprawki

- **„📎 UPO KSeF (pobierz)” – „Brak załącznika UPO.”** mimo pobranego UPO. Załącznik dostawał nazwę
  `UPO_False.xml` (numer KSeF trafiał do faktury dopiero po zapisie UPO) i typ `text/plain` (bez jawnego
  mimetype), a wyszukiwanie wymagało `application/xml`. Teraz najpierw zapisywany jest numer KSeF, UPO
  ma nazwę `UPO_<numer KSeF>.xml` i typ `application/xml`. Pobranie działa też dla faktur wysłanych
  wcześniej (stare `UPO_False.xml` z typem `text/plain`).
- **Przycisk „Faktura KSeF” – „Błąd dostępu”** dla użytkownika bez roli Administrator. Podgląd zmieniał
  nazwę raportu (`ir.actions.report`) na `KSeF-<numer>` – zapis wymagał praw administratora i zmieniał
  nazwę raportu wszystkim. Zmiana usunięta; aktualizacja modułu przywraca nazwę „Faktura XML-KSeF”.

### Testy

- `tests/uzytkowe/test_upo_i_podglad.py` – 3 testy (UPO po sprawdzeniu statusu, UPO zapisane przed
  poprawką, podgląd przez księgową bez roli Administrator). Razem 40 testów.

## [2.1] – 2026-11-26

Wersja modułu: `20.0.2.1`. Aktualizacja nie wymaga migracji danych.

### Dokumentacja

- Nowa instrukcja użytkownika (księgowa, fakturzystka) w `static/description/doc/uzytkownik/`,
  podlinkowana z opisu modułu: start, panel „Historia komunikacji”, wysyłka faktury, sprawdzenie,
  czy faktura dotarła (Nr KSeF, UPO, podgląd), „Coś nie działa” oraz scenariusze: zwykła sprzedaż,
  błędy weryfikacji, zamknięcie miesiąca, pytanie nabywcy. Strony korekty faktury wysłanej do KSeF i trybu offline
  wraz ze scenariuszami (pomyłka na wysłanej fakturze, awaria KSeF). Zaliczka i faktura
  końcowa w sprzedaży (ZAL/ROZ) ze scenariuszem. Faktury zakupowe z KSeF: pobieranie, sprawdzenie przed
  zatwierdzeniem (wpisy dopasowania VAT i kontroli kwoty), zaliczka i faktura końcowa od dostawcy,
  korekta od dostawcy, scenariusze 35–37 oraz słowniczek. Zrzuty ekranu z Odoo 20 (dane
  zamaskowane). Źródła Markdown w `docs/uzytkownik/`.

### Testy

- Testy automatyczne w `tests/` w grupach (tagi Odoo): `hfb_ksef_konfiguracja` (dane po instalacji,
  szablony, zgodność ze schemą), `hfb_ksef_uzytkowe` (XML faktury VAT porównywany z wzorcami
  w `tests/data/wzorce/`, numeracja pozycji, korekta), `hfb_ksef_logika` (termin offline, rodzaj
  korekty). Uruchamianie wszystkich: `--test-tags hfb_ksef`.
- Środowisko w Dockerze `tests/docker/testy.sh` – jednorazowe Odoo + Postgres z `l10n_pl`.
- Znane, niepoprawione błędy są oznaczone `@znany_blad` (test pominięty z opisem; po naprawie
  zgłasza się jako FAIL): termin offline bez świąt.
- Usunięty pusty `tests/test_basic.py` i klucz `test` w manifeście.
- Pomiar pokrycia kodu: `POKRYCIE=1 tests/docker/testy.sh 20` (raport HTML, tabela, Cobertura).
- GitLab CI (`.gitlab-ci.yml`): testy przy każdym pushu i w merge requestach (`tests/docker/ci.sh`,
  obraz `odoo:<wersja>` + `postgres:16`), raport testów JUnit (`tests/docker/junit.py`, znane błędy
  jako pominięte) i procent pokrycia.
- Raport testów w jednym pliku HTML (`tests/docker/raport.py`): wyniki, czasy, znane błędy
  i pokrycie plików; tylko lokalnie: `tests/docker/wyniki/raport-<wersja>.html`.
- GitLab CI nie wysyła logów ani raportów: do GitLaba trafia tylko wynik joba, procent pokrycia
  i `junit.xml` (zakładka **Tests**); log Odoo i dane pokrycia zostają w kontenerze joba.
- Czasy testów w raporcie JUnit (zakładka **Tests** w GitLabie) i 5 najwolniejszych testów w logu joba.
- `tests/docker/runner-lokalny.sh` – GitLab Runner (executor Docker) w kontenerze na komputerze
  programisty albo na VM (`RESTART=always`).
- `tests/README.md` – pełny opis testów: uruchamianie, pisanie testów, wzorce XML, pokrycie,
  GitLab CI, wymagania wobec runnera, rozwiązywanie problemów.
- Testy KOR, ZAL i ROZ (zgodność ze schemą i wzorce XML) oraz importu zakupów VAT, ZAL+ROZ i KOR
  (faktura do importu pochodzi z eksportu tym samym szablonem). Nowy znany błąd: import korekty zakupu księguje rabat w odwrotnym kierunku (in_refund z kwotami ujemnymi).

### Szablony

- Szablon eksportu z konfiguracji providera: pole **Szablon eksportu faktur** (dotąd nieużywane
  i niewidoczne „Domyślny szablon”) na formularzu providera. Nowe faktury sprzedaży (ręczne,
  z zamówień, ZAL/ROZ) i duplikaty dostają ten szablon, jeśli nie wskazano innego; noty korygujące
  i faktury zakupu – nie. Korekta z przycisku **Korekta KSeF** dostaje szablon providera, przez
  którego wysłano fakturę korygowaną (dotąd korekta i duplikat były bez szablonu – brak panelu
  KSeF i komunikat „Przypisz szablon XET” przy weryfikacji). Opis w `USER_GUIDE.md` (5.6), `README.md`,
  `templates/README.md`, `docs/szablony-xet.md` i w instrukcji użytkownika (wysyłka, korekta, zaliczki,
  „Coś nie działa”, scenariusze 30–31, słowniczek).

- Szablony dostarczane z modułem przeniesione do `templates/`; trafiają tam wyłącznie szablony
  objęte testami. Nowy `ksef-fa3-uniwersalny.xet.json` (VAT, KOR, ZAL, ROZ i import zakupów)
  z zależnymi schematami XSD.
- Usunięte wadliwe szablony z `data/` (`XET.KSeF.FA3.OUT.VAT/KOR/ROZ.PROD.xet.json`,
  `odoo-18.0-szablon-importu.xet.json`): na czystym Odoo 20 z `l10n_pl` dawały XML niezgodny ze
  schemą (DataWytworzeniaFa bez czasu, NIP z prefiksem PL, puste P_7, P_12 = nazwa podatku).
- W szablonie uniwersalnym węzeł `ZamowienieWiersz` (pętla po pozycjach zamówienia) nie czyta już
  pola z wiersza zamówienia – znika błąd w logu przy eksporcie ZAL; XML bez zmian.

### Eksport i import faktur

- Weryfikacja i eksport blokują fakturę sprzedaży (i korektę), w której nabywca ma ten
  sam NIP co sprzedawca – faktura wystawiona samemu sobie nie dokumentuje sprzedaży.
  Reguła działa przed generowaniem XML i walidacją XSD (metoda `_ksef_business_errors`
  na fakturze; docelowo reguły walidacyjne w szablonie XET).
- Import z KSeF odrzuca fakturę, w której sprzedawcą jest firma importująca (tak jak
  import z katalogu LocalDir).
- Wyszukiwanie duplikatu przy imporcie obejmuje wyłącznie dokumenty zakupu tej samej
  firmy. Wcześniej faktura sprzedaży z tym samym numerem KSeF była uznawana za już
  zaimportowaną, a log importu był podpinany pod fakturę sprzedaży.
- Rodzaj faktury (`RodzajFaktury`) jest odczytywany niezależnie od prefiksu przestrzeni
  nazw. Pliki z prefiksem (np. `<tns:Faktura xmlns:tns="…">`) były dotąd rozpoznawane
  zastępczo, po strukturze dokumentu.
- Mniej ostrzeżeń w logu importu: ścieżki relacyjne (np. `partner_id.vat`) i pola pozycji
  z szablonu są logowane na poziomie DEBUG; ostrzeżenie zostaje dla nieistniejącego pola
  nagłówka. Log utworzenia faktury podaje „wersja robocza” zamiast `False`.
- Numeracja pozycji (`NrWierszaFa`): kolejne numery 1..n według kolejności pozycji na
  fakturze, bez sekcji, notatek i pozycji zaliczek; nadawane przy księgowaniu
  i generowaniu XML (także weryfikacja wersji roboczej). Wcześniej metoda nadająca
  numery nie była wywoływana i w XML trafiało ID pozycji. Po wysłaniu faktury numery
  się nie zmieniają; faktury wysłane wcześniej zachowują numery = ID (zgodnie z KSeF).
  Korekta: pozycja „stan po” ma numer pozycji korygowanej, pozycje dodane w korekcie
  dostają kolejne numery. `NrWierszaZam`: numer pozycji w obrębie zamówienia, nadany raz.
  Numer jest zapisywany w `ksef_line_no` i `ksef_nr_wiersza_fa` (szablony dostarczane
  z modułem czytają `ksef_nr_wiersza_fa`), więc szablony nie wymagają zmian.
- Import faktur VAT i ZAL: kwota VAT faktury zakupu dopasowana do dokumentu (`P_14_1`–`P_14_4`),
  gdy różnica na stawkę nie przekracza 0,05 – linia podatku dostaje kwotę z faktury,
  zobowiązanie przelicza Odoo, wpis w historii faktury. Nabywca odlicza VAT wykazany
  w fakturze (art. 86 ust. 2 pkt 1 lit. a ustawy o VAT); w fakturze zaliczkowej VAT
  liczony jest „w stu” od brutto (art. 106f ust. 1 pkt 3), więc VAT wyliczony przez
  Odoo od netto różnił się o grosz (np. 936,00 brutto: 175,02 w dokumencie, 175,03
  w Odoo). Większa różnica – tylko ostrzeżenie w historii. Obejmuje też faktury
  rozliczeniowe (po dodaniu linii rozliczenia zaliczek). Korekty bez zmian (tam `P_14_x`
  to różnica i nie odpowiada wprost liniom podatku), faktury w walucie obcej również.
- Import faktury rozliczeniowej (ROZ): linie „Rozliczenie zaliczki – stawka X% (KSeF: …)”.
  W ROZ pozycje `FaWiersz` obejmują całą dostawę (art. 106f ust. 3), a `P_13_x`/`P_14_x`/`P_15`
  – tylko kwotę pozostałą po odjęciu zaliczek. Wcześniej faktura dostawała pełną wartość
  zamówienia, a VAT z zaliczek był odliczany drugi raz (np. 1170,00 zamiast 234,00 przy
  zaliczce 936,00). Rozliczenie na stawkę = netto pozycji − `P_13_x`; linia ujemna z tym samym
  podatkiem, konto z pozycji zaimportowanej faktury ZAL (przy jej braku konto domyślne
  i ostrzeżenie w historii). Obsługiwane stawki 23/8/5/4%.
- Import: ostrzeżenie w historii faktury, gdy kwota do zapłaty w Odoo różni się od `P_15`
  (faktury VAT, ZAL, ROZ).
- Powiązanie ROZ z fakturami zaliczkowymi tylko z tą samą stroną obrotu (ROZ zakupu → ZAL
  zakupu, bez anulowanych); wpis „Przekazono informacje o fakturach zaliczkach” tylko
  przy fakturach z odwołaniem do zaliczek.
- Import faktury zaliczkowej (ZAL): kwoty faktury zakupu zawsze z podsumowania
  `P_13_x`/`P_14_x` (lub `P_15`), czyli kwota zaliczki z dokumentu. Wcześniej, gdy plik
  zawierał `ZamowienieWiersz`, pozycje powstawały z wierszy zamówienia – faktura dostawała
  wartość całego zamówienia zamiast zaliczki (poprawnie tylko przy zaliczce 100%).
  `ZamowienieWiersz` są teraz notatkami na fakturze (opis, ilość, cena, wartość netto,
  stawka), zgodnie z FA(3) i opisem raportów.
- Import korekty (KOR, KOR_ZAL, KOR_ROZ): `PrzyczynaKorekty` trafia do nowego pola
  „Przyczyna korekty” (`ksef_przyczyna_korekty`), `P_15ZK` do `ksef_p15zk`, `TypKorekty`
  także do pola „Typ korekty” (`ksef_correction_type`, wcześniej zostawało „0 – To nie
  jest korekta”), a numer KSeF faktury korygowanej także do `ksef_numer_korygowanej` –
  sekcja korekty w formularzu jest widoczna dla korekt importowanych. W formularzu pole
  typu korekty miało etykietę „Przyczyna korekty” – poprawione na „Typ korekty”.
  Wymaga aktualizacji modułu (nowe pole).
- Korekta: numery wierszy faktury korygowanej są odczytywane z pliku XML wysłanego do
  KSeF (log komunikacji) – plik decyduje niezależnie od szablonu, którym powstał (ID
  pozycji, kolejność, przesunięcie) i od wartości w bazie; dotyczy też faktur wysłanych
  przed wprowadzeniem numeracji. Pozycje są dopasowywane po opisie, ilości i wartości
  netto, a potem po kolejności. Bez pliku zostają numery z bazy (lub ID pozycji),
  a korekta dostaje ostrzeżenie w historii.
- Korekta: pozycja faktury korygowanej usunięta z korekty trafia do XML jako wiersz
  „stan przed” (`StanPrzed`) bez wiersza „po” – wcześniej znikała z pliku, choć kwoty
  `P_13_x`/`P_15` (różnica) ją uwzględniały. Wiersze korekty są uporządkowane według
  `NrWierszaFa`.
- Pozycje `FaWiersz` są wypisywane w kolejności z faktury (wcześniej według ID
  pozycji – po zmianie kolejności na fakturze wiersze XML jej nie odzwierciedlały).
- Komunikat błędu weryfikacji XSD wskazuje węzeł szablonu po ścieżce elementu
  (z numeru linii błędu), a nie pierwszy węzeł o tej samej nazwie. Wcześniej błąd
  `NIP` nabywcy (`Podmiot2`) był opisywany jako pole NIP sprzedawcy
  (`company_id.vat_clean`).

### Provider LocalDir

- Import z katalogu: faktura zakupu ma **Status obsługi** „Zaimportowany” z komunikatem „Faktura
  zaimportowana z katalogu LocalDir” (dotąd „Brak procesu”). Zaimportowana faktura jest powiązana
  z logiem importu (`ksef_log_id`), z którego liczony jest stan – tak samo przy imporcie z KSeF.
  Faktury zaimportowane wcześniej zachowują dotychczasowy status.

- Ostrzeżenie dla katalogów w `/tmp` i `/var/tmp`: stała informacja w formularzu
  konfiguracji oraz pozycja „OSTRZEŻENIE” w teście konfiguracji. Test odczytuje stan
  faktyczny z `/proc/self/mountinfo`: prywatny `/tmp` usługi (systemd `PrivateTmp`),
  `tmpfs` (pamięć RAM), a także przypomina o usuwaniu starych plików przez
  `systemd-tmpfiles` i widoczności katalogu dla innych użytkowników serwera.
- Wysyłka z logu komunikacji („Wyślij teraz”) kończy operację po zapisie pliku: log
  dostaje `ksef_operation = completed` i `ksef_status = success` (wcześniej zostawały
  „Autoryzacja” / „Oczekuje na wykonanie”, przycisk wysyłki był nadal widoczny, a faktura
  pokazywała „Przetwarzanie operacji KSeF”). Faktura pokazuje „Faktura zapisana
  w katalogu LocalDir”, a oś czasu faktury – krok „Wysłanie” (`ksef_sent_state`,
  `ksef_sent_date`). Błąd zapisu ustawia `failed` / `failed` w logu i błąd kroku
  „Wysłanie” na fakturze.
- „Wyślij teraz” (log i faktura): nieudana wysyłka pokazuje powiadomienie zamiast
  `UserError` – wcześniej wycofanie transakcji kasowało zapisane statusy błędu.
  Przycisk na fakturze wysyła log podpięty do faktury (`ksef_log_id`), a nie
  najnowszy log dokumentu; po wysyłce formularz jest odświeżany.
- Przycisk „Sprawdź status LocalDir” pojawia się po wysyłce (warunek widoczności był
  zapisany starą składnią domeny i przycisk był zawsze ukryty).
- Nazwa pliku XML eksportu w logu komunikacji: NIP sprzedawcy, rodzaj faktury i numer
  faktury, np. `3313130851_VAT_FV_2026_00003.xml` (wcześniej nazwa szablonu i ID
  faktury). Znaki spoza `A-Z a-z 0-9 . -` są zamieniane na `_`.
- Po zapisie log dostaje faktyczną nazwę pliku z katalogu (wg „Nazewnictwa plików”)
  i pełną ścieżkę – także gdy przy istniejącym pliku dopisano sufiks `_1`, `_2`
  (wcześniej `external_id` wskazywał wtedy stary plik). Opcja „Oryginalna nazwa
  z logu” usuwa z nazwy katalogi i znaki niebezpieczne.

### Logowanie

- Błędy w blokach `except` (38 miejsc) logowane przez `log_error` z `ksef_secrets`:
  domyślnie jedna linia ERROR jak dotąd; po włączeniu DEBUG dla modułu
  (`--log-handler=odoo.addons.hfb_xmlmap_exporter:DEBUG`) także stack trace. Komunikat
  i stack trace przechodzą przez maskowanie danych wrażliwych (tokeny JWT, Bearer,
  pola typu `token`/`password`).

### Interfejs

- Formularz konfiguracji KSeF: ramki informacyjne na kartach „Sesja KSeF v2”, JET API i token
  sesyjny na pełnej szerokości (były w `<group>`, przez co zajmowały pół formularza).

- Formularz faktury, zakładka „Szablon Eksportu”: pole szablonu i historia walidacji
  zajmują pełną szerokość formularza.
- Lista logów komunikacji: kolumna „Provider” na początku; nowy widok wyszukiwania
  z filtrami KSeF / LocalDir, Eksport / Import, Błędy, wyszukiwaniem po numerze KSeF,
  nazwie pliku i providerze oraz grupowaniem po providerze, kierunku i stanie.
- Formularz logu komunikacji: usunięty przycisk „Wyślij do LocalDir” (był zawsze ukryty
  i dublował „Wyślij teraz”). Metoda `action_send_localdir` zostaje jako zaślepka
  wywołująca „Wyślij teraz” – bez niej aktualizacja modułu kończyła się błędem walidacji
  widoku (widok w bazie z dawnym przyciskiem jest sprawdzany przed przeładowaniem pliku).
- Formularz szablonu: przycisk „Eksportuj JSON” dostępny także dla szablonu bez
  załadowanego XSD.

### Dokumentacja i opis modułu

- Instrukcja instalacji: sekcja „Usługa systemd i katalog `/tmp`” (sprawdzenie
  i wyłączenie `PrivateTmp`, uwaga o `tmpfs`).
- `USER_GUIDE_🍀.md` przemianowany na `USER_GUIDE.md`.
- Nowy baner modułu (`static/description/Banner.png`).

### Porządki w kodzie

- Usunięte nieużywane zaślepki `NotImplementedError` w `ProviderKsefApiService`.
- Usunięty nieużywany plik `models/xml_xsd_node_type_repair.py`.
- Usunięta nieużywana, starsza logika KSeF w `communication_provider_ksef.py` (12 metod,
  m.in. `_save_invoice_as_attachment`, `_determine_next_operation`, `_can_process_ksef_step`,
  `_find_provider`, `_get_base_url`) – zastąpiona wcześniej przez obecny przepływ.
- Usunięte nieużywane metody faktury i wydruku: `_create_user_friendly_error`
  (zastąpiona obecnym komunikatem walidacji XSD), `_get_fa_xml_data`/`_get_fa_line_data`
  (eksport odbywa się przez szablony XET), `_assign_ksef_line_numbers` (zamówienie
  sprzedaży), pomocnicze metody parsera wydruku oraz `_extract_kor_zal_special_fields`
  (pozostałość po pracach nad importem KOR_ZAL; jej pola obsługuje aktywny kod importu).
- Usunięte niepodpięte akcje i metody pomocnicze: `mark_generated`, `mark_validated`,
  `action_check_status`, `action_import_from_localdir` (zastąpiona przez „Importuj teraz”),
  `_ksef_timeline_set_sent`/`_accepted` (kroki osi czasu ustawia obsługa API KSeF),
  `base_action_show_ksef_upo` (zastąpiona przez `action_show_ksef_upo`),
  `action_import_template_json` (import szablonu odbywa się kreatorem),
  `action_open_node_form_edit`, `get_type_constraints`, `resolve_xsd_type`.
- Usunięte nieużywane metody sesji i tokenów w `ProviderKsefApiService` (`_store_tokens`,
  `_is_access_token_expired`, `session_is_active`, `_store_session`, `_clear_session`) –
  tokeny i sesję zapisuje bezpośrednio aktywna obsługa API.
- Usunięte nieużywane pola: `communication.log` – `ksef_invoice_list`, `ksef_target_number`,
  `ksef_source_list_id`, `ksef_import_mode`, `ksef_import_date` (pozostałość starego importu
  listy faktur); `communication.provider.ksef` – `api_mode`; `account.move.line` –
  `ksef_raw_json`; `xml.export.template` – `json_attachment_id` (wraz z plikiem
  `models/xml_import_template.py`). Kolumny i dane w bazie pozostają nietknięte.
- Etykieta pola `ksef_p_10`: „P_10 Kwota opustów/obniżek” (w FA(3) `P_10` to kwota
  opustów, nie ilość).

## [2.0] – 2026-11-26

Wersja modułu: `20.0.2.0`. Aktualizacja uruchamia migrację, która przelicza zapisany
adres KSeF (`ksef_address_line`) kontaktów i firm do nowego formatu.

### Eksport

- Adres KSeF (`AdresL1`) składany wyłącznie z niepustych członów – bez przecinka na
  końcu przy pustym kodzie i mieście oraz bez „False False” w adresie firmy.
- Weryfikacja XSD: komunikat z błędami jest wyświetlany (wcześniej niewidoczny),
  etykieta pola pochodzi z modelu pętli (np. opis pozycji zamiast numeru faktury),
  a komunikat zawiera oryginalny tekst walidatora.

### Import faktur zakupowych

- Faktura zaliczkowa (ZAL) bez pozycji `ZamowienieWiersz`: kwota zaliczki jest
  odtwarzana jako jawne pozycje według stawek VAT z `P_13_x`/`P_14_x`, a przy ich braku
  jako jedna pozycja z `P_15`. Rozbieżności z `P_14_x`/`P_15` są zapisywane w logu.
- Adnotacje FA(3) są przenoszone 1:1 do pól `ksef_p*` i nie zmieniają rodzaju faktury:
  - `P_16` (metoda kasowa) nie oznacza już faktury jako zaliczkowej,
  - `P_18A` (mechanizm podzielonej płatności) nie oznacza już faktury jako rozliczeniowej,
  - `P_23` (procedura trójstronna) nie ustawia już procedury marży,
  - procedura marży jest rozpoznawana z `PMarzy/P_PMarzy`,
  - dodano przenoszenie `P_18` (odwrotne obciążenie).
- Brak `RodzajFaktury`: rodzaj jest rozpoznawany ze struktury dokumentu
  (`DaneFaKorygowanej`, `Zamowienie`, `FakturaZaliczkowa`).
- Szablon importu: węzły wskazujące pola nieistniejące na `account.move` są pomijane
  z ostrzeżeniem w logu zamiast przerywać import.
- Import faktur XML KSeF z katalogu na serwerze (provider LocalDir): pola
  „Szablon importu faktur”, „Import automatyczny”, katalogi przetworzonych i błędów,
  przycisk „Importuj teraz”, zadanie CRON co 15 minut. Każdy plik ma własny log;
  pliki są przenoszone dopiero po zapisie w bazie. Faktury sprzedaży własnej firmy
  są odrzucane.
- Wykrywanie duplikatów: numer KSeF albo skrót SHA-256 pliku XML (zapisywany w
  `ksef_invoice_hash` faktury). Usunięty błąd, w którym log bez numeru KSeF był
  podpinany pod dowolną fakturę bez numeru KSeF.
- Szablon importu jest pobierany z konfiguracji providera logu (KSeF lub LocalDir).

### Bezpieczeństwo

- Tokeny KSeF, certyfikaty `.p12`, hasła i klucze API są maskowane w logu serwera,
  w plikach diagnostycznych i w polu `payload_request` (nowy plik `models/ksef_secrets.py`).
  Wcześniej log po uwierzytelnieniu zawierał access i refresh token jawnym tekstem.
- Pliki diagnostyczne `/tmp/odoo_ksef_debug` są tworzone wyłącznie przy poziomie
  logowania `DEBUG`, z uprawnieniami `0600`. Wcześniej powstawały przy każdym wywołaniu
  klienta Java i zawierały certyfikaty z hasłami.
- Odświeżanie tokenu: odpowiedź `401` z KSeF jest poprawnie rozpoznawana i prowadzi do
  ponownego uwierzytelnienia; w komunikacie błędu widoczna jest treść odpowiedzi KSeF.

### Logowanie

- Poziom `INFO` tylko dla zdarzeń biznesowych; szczegóły techniczne na `DEBUG`.
- Podsumowania zadań CRON kolejki i importu na `INFO` tylko, gdy coś przetworzono.
- Jednolity prefiks `[KSeF]`, leniwe formatowanie komunikatów, bez emoji.

### Porządki w kodzie

- Usunięte zdublowane definicje pól: `provider_id`, `qr_report_template_id`,
  `qr_code_url`, `mf_certificate_pem`, `ksef_sent_date`, wartość `superseded` pola `state`.
- Usunięte z `account.move` pola używane wyłącznie na wierszach faktury:
  `ksef_stan_przed`, `ksef_wartosc_zamowienia`, `ksef_is_advance_line`,
  `ksef_is_before_correction`, `ksef_correction_info`, `ksef_line_correction_type`
  (pozostają na `account.move.line`). Kolumny w bazie danych pozostają po aktualizacji
  modułu.
- Usunięta nieużywana, błędna definicja `map_invoice_type` w `communication_provider_ksef.py`.
- Pole `ksef_sent_date` ma etykietę „Data przesłania”.

### Dokumentacja

- Dokumentacja wyłącznie w języku polskim, zaktualizowana do Odoo 20 i stanu kodu
  (instrukcja użytkownika, klient Java, bezpieczeństwo, certyfikaty).
- `docs/architecture.md` przemianowany na `docs/xet-dla-wdrozeniowcow.md`.
- Usunięty nieaktualny `security/README.md`.

### Repozytorium

- Katalog `.claude/` dodany do `.gitignore`.

---

## Zmiany wcześniejsze

### Dodane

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

### Architektura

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

### Uwagi techniczne

Zmiany przygotowują system do:

- obsługi backendu Python (pełnej lub hybrydowej),
- rozdzielenia statusów HTTP i statusów logicznych API,
- bezpiecznej obsługi równoległych sesji,
- spójnego modelu retry i harmonogramowania.


