# Szablony dostarczane z modułem

W tym katalogu są wyłącznie szablony objęte testami automatycznymi (`tests/`, tag `hfb_ksef`).
Szablon trafia tutaj dopiero wtedy, gdy testy potwierdzą zgodność generowanego XML ze schemą FA(3)
i poprawność importu.

| Plik | Przeznaczenie |
|---|---|
| `ksef-fa3-uniwersalny.xet.json` | KSeF FA(3): eksport faktur sprzedaży VAT, KOR, ZAL, ROZ (także KOR_ZAL, KOR_ROZ) oraz import faktur zakupowych. Zawiera schemę FA(3) i zależne schematy XSD (walidacja bez dostępu do sieci). |

Import: **XET Provider → Kreatory → Import szablonu XET JSON**. Następnie ten sam szablon wskazuje się
u providera dwa razy: jako **Szablon eksportu faktur** (rekord providera – Odoo wstawia go na nowe faktury
sprzedaży, duplikaty i korekty KSeF) oraz jako **Szablon importu faktur** (konfiguracja KSeF lub LocalDir).

## Co sprawdzają testy (Odoo 16 + `l10n_pl`)

- XML faktury VAT, korekty (KOR), zaliczki (ZAL) i faktury końcowej (ROZ) zgodny ze schemą XSD
  i z wzorcami w `tests/data/wzorce/`,
- NIP bez prefiksu kraju, `P_7` z nazwą produktu, `P_12` jako stawka („23”), a nie nazwa podatku,
- podatki o nazwach z `TStawkaPodatku` (`zw`, `0 KR`, `oo`, …): przemianowanie podatków `l10n_pl`,
  utworzenie brakujących, faktura `zw` z `P_13_7` i `P_19A`,
- import zakupu VAT, ZAL i ROZ (powiązanie z zaliczką, kwoty po rozliczeniu zaliczek), korekty KOR.

Znane ograniczenia modułu (nie szablonu) są opisane w testach oznaczonych `@znany_blad`.

**Wersja dla Odoo 16.** Plik na tej gałęzi różni się od szablonu z gałęzi 19.0/20.0 wyrażeniami,
które czytają pola nieistniejące w Odoo 16:

| Węzeł | Odoo 16 (ta gałąź) | Odoo 19/20 |
|---|---|---|
| `P_6` (data dostawy) | `record.ksef_delivery_date or record.invoice_date` | także `record.delivery_date` (pole od Odoo 17) |
| `P_14_1W`–`P_14_4W`, `KursWalutyZ`, `KursWalutyZK`, `KursWaluty` pozycji | kurs z tabeli kursów na dzień faktury: `currency_id._get_conversion_rate(...)` | `1 / invoice_currency_rate` (pole od Odoo 17) |
| `ZamowienieWiersz`: `P_8AZ`, `P_12Z` | `product_uom`, `tax_id` | `product_uom_id`, `tax_ids` |
| `P_19A` (podstawa zwolnienia, podatek `zw`) | stała „art. 43 ust. 1 ustawy o VAT” (Odoo 16 nie ma pola na podstawę prawną) | „Uwagi prawne” podatku (`invoice_legal_notes`, od Odoo 17), domyślnie ta sama stała |

Szablon z gałęzi 19.0/20.0 zaimportowany do Odoo 16 da błąd wyrażenia przy eksporcie.

## Zmiana szablonu

1. Zmień szablon na instancji testowej i wyeksportuj go (**Eksportuj JSON**).
2. Podmień plik w tym katalogu.
3. Uruchom `tests/docker/testy.sh 16`. Różnice w wzorcach XML przejrzyj w `git diff`; świadome
   zmiany zapisz przez `HFB_KSEF_ZAPISZ_WZORCE=1 tests/docker/testy.sh 16 hfb_ksef_uzytkowe`.
