# Szablony dostarczane z modułem

W tym katalogu są wyłącznie szablony objęte testami automatycznymi (`tests/`, tag `hfb_ksef`).
Szablon trafia tutaj dopiero wtedy, gdy testy potwierdzą zgodność generowanego XML ze schemą FA(3)
i poprawność importu.

| Plik | Przeznaczenie |
|---|---|
| `ksef-fa3-uniwersalny.xet.json` | Szablon **20.0.1** (Odoo 20). KSeF FA(3): eksport faktur sprzedaży VAT, KOR, ZAL, ROZ (także KOR_ZAL, KOR_ROZ) oraz import faktur zakupowych. Zawiera schemę FA(3) i zależne schematy XSD (walidacja bez dostępu do sieci). |

Import: **XET Provider → Kreatory → Import szablonu XET JSON**. Następnie ten sam szablon wskazuje się
u providera dwa razy: jako **Szablon eksportu faktur** (rekord providera – Odoo wstawia go na nowe faktury
sprzedaży, duplikaty i korekty KSeF) oraz jako **Szablon importu faktur** (konfiguracja KSeF lub LocalDir).

## Co sprawdzają testy (Odoo 20 + `l10n_pl`)

- XML faktury VAT, korekty (KOR), zaliczki (ZAL) i faktury końcowej (ROZ) zgodny ze schemą XSD
  i z wzorcami w `tests/data/wzorce/`,
- NIP bez prefiksu kraju, `P_7` z nazwą produktu, `P_12` jako stawka („23”), a nie nazwa podatku,
- podatki o nazwach z `TStawkaPodatku` (`zw`, `0 KR`, `oo`, …): przemianowanie podatków `l10n_pl`,
  utworzenie brakujących, faktura `zw` z `P_13_7` (opis: `USER_GUIDE.md`, 5.7),
- rachunek bankowy (`NrRB`), zapłata całości i częściowa, `P_6` tylko gdy data dostawy różni się od daty
  wystawienia, nabywca z UE z 10-cyfrowym numerem VAT (`KodUE` + `NrVatUE`, nie `NIP`), `PrefiksPodatnika` przy WDT,
- import zakupu VAT, ZAL i ROZ (powiązanie z zaliczką, kwoty po rozliczeniu zaliczek), korekty KOR.

Znane ograniczenia modułu (nie szablonu) są opisane w testach oznaczonych `@znany_blad`.

## Zmiana szablonu

1. Zmień szablon na instancji testowej i wyeksportuj go (**Eksportuj JSON**).
2. Podmień plik w tym katalogu.
3. Uruchom `tests/docker/testy.sh 20`. Różnice w wzorcach XML przejrzyj w `git diff`; świadome
   zmiany zapisz przez `HFB_KSEF_ZAPISZ_WZORCE=1 tests/docker/testy.sh 20 hfb_ksef_uzytkowe`.
