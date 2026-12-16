# Szablony dostarczane z modułem

W tym katalogu są wyłącznie szablony objęte testami automatycznymi (`tests/`, tag `hfb_ksef`).
Szablon trafia tutaj dopiero wtedy, gdy testy potwierdzą zgodność generowanego XML ze schemą FA(3)
i poprawność importu.

| Plik | Przeznaczenie |
|---|---|
| `ksef-fa3-uniwersalny-podmiot3.xet.json` | Kopia szablonu **18.0.1** z listą **Podmiot3** (#35): wszystkie podmioty trzecie z faktury (do 100) – pętla po `ksef_podmiot3_ids`, także rola inna z opisem, udział (rola 4), nr klienta, ID nabywcy, linia adresu z wiersza; od 2.82 adres dla każdej roli, gdy podmiot ma adres i kraj (szablon uniwersalny – tylko rola 2 i 8). Poza Podmiot3 identyczna z szablonem uniwersalnym (sprawdza test). Szablon uniwersalny wysyła tylko pierwszy Podmiot3. |
| `ksef-fa3-uniwersalny.xet.json` | Szablon **18.0.1** (Odoo 18). KSeF FA(3): eksport faktur sprzedaży VAT, KOR, ZAL, ROZ (także KOR_ZAL, KOR_ROZ) oraz import faktur zakupowych. Zawiera schemę FA(3) i zależne schematy XSD (walidacja bez dostępu do sieci). |

Import: **XET Base → Kreatory → Import szablonu XET JSON**. Następnie ten sam szablon wskazuje się
u providera dwa razy: jako **Szablon eksportu faktur** (rekord providera – Odoo wstawia go na nowe faktury
sprzedaży, duplikaty i korekty KSeF) oraz jako **Szablon importu faktur** (konfiguracja KSeF lub LocalDir).

## Co sprawdzają testy (Odoo 18 + `l10n_pl`)

- XML faktury VAT, korekty (KOR), zaliczki (ZAL) i faktury końcowej (ROZ) zgodny ze schemą XSD
  i z wzorcami w `tests/data/wzorce/`,
- NIP bez prefiksu kraju, `P_7` z nazwą produktu, `P_12` jako stawka („23”), a nie nazwa podatku,
- podatki o nazwach z `TStawkaPodatku` (`zw`, `0 KR`, `oo`, …): przemianowanie podatków `l10n_pl`,
  utworzenie brakujących, faktura `zw` z `P_13_7` (opis: `USER_GUIDE.md`, 5.7),
- rachunek bankowy (`NrRB`), zapłata całości i częściowa, `P_6` tylko gdy data dostawy różni się od daty
  wystawienia, nabywca z UE z 10-cyfrowym numerem VAT (`KodUE` + `NrVatUE`, nie `NIP`), `PrefiksPodatnika` przy WDT,
- import zakupu VAT, ZAL i ROZ (powiązanie z zaliczką, kwoty po rozliczeniu zaliczek), korekty KOR.

Znane ograniczenia modułu (nie szablonu) są opisane w testach oznaczonych `@znany_blad`.

**Wersja dla Odoo 18.** Plik na tej gałęzi różni się od szablonu z gałęzi 19.0/20.0 dwoma wyrażeniami
w pętli `ZamowienieWiersz` (pozycje zamówienia sprzedaży, faktura ZAL): jednostka `P_8AZ` czyta
`product_uom`, a stawka `P_12Z` – `tax_id` (w Odoo 19+ `product_uom_id` i `tax_ids`). Szablon
z gałęzi 19.0/20.0 zaimportowany do Odoo 18 da błąd wyrażenia przy eksporcie ZAL.

## Zmiana szablonu

1. Zmień szablon na instancji testowej i wyeksportuj go (**Eksportuj JSON**).
2. Podmień plik w tym katalogu.
3. Po zmianie szablonu uniwersalnego odtwórz kopię z listą Podmiot3 skryptem generującym (zmienia tylko poddrzewo
   `Faktura/Podmiot3`) albo przenieś zmianę ręcznie; test `TestSzablonPodmiot3.test_zmiany_tylko_w_podmiot3`
   wskaże rozbieżność.
4. Uruchom `tests/docker/testy.sh 18`. Różnice w wzorcach XML przejrzyj w `git diff`; świadome
   zmiany zapisz przez `HFB_KSEF_ZAPISZ_WZORCE=1 tests/docker/testy.sh 18 hfb_ksef_uzytkowe`.
