# Pliki wzorcowe XML

Test `uzytkowe/test_wzorce_xml.py` porównuje XML generowany z faktur testowych z plikami w tym katalogu.
Zmienne elementy (np. `DataWytworzeniaFa`) są przed porównaniem zastępowane stałą.

- Brak pliku wzorca: test jest pomijany z komunikatem.
- Zapisanie / odświeżenie wzorców: uruchom testy ze zmienną środowiskową `HFB_KSEF_ZAPISZ_WZORCE=1`
  (pliki trafiają do tego katalogu), przejrzyj różnice w `git diff` i zacommituj.

Zmiana wzorca = świadoma zmiana pliku wysyłanego do KSeF. W refaktoringu wzorce nie mogą się zmieniać.

## Wydruk „Faktura KSeF” (parser)

Test `uzytkowe/test_utrwalenie_fa_rr.py` (#49) porównuje pełny wynik parsera wydruku (`KSeFParserFA3.parse`)
dla wzorcowych XML FA(3) z plikami `wydruk_<nazwa>.json`. Zapis i odświeżenie – jak wyżej.

## Import XSD

Pliki `import_xsd_*_struktura.txt` i `import_xsd_*_typy.txt` – test `konfiguracja/test_import_xsd.py` (#48).

## Faktura VAT RR (FA_RR(1))

Pliki `fa_rr_vat_*.xml` – test `uzytkowe/test_szablon_fa_rr.py` (#49): XML faktury VAT RR z szablonu
`templates/ksef-fa_rr-1.xet.json` (dane jak przykład 8 broszury MF do FA_RR(1)): `fa_rr_vat_pln` – różne daty
nabycia pozycji (`P_4AA`), `fa_rr_vat_pln_rachunek` – wspólna data (`P_4A`) i rachunek rolnika, `fa_rr_vat_eur` –
waluta obca (`P_11_1W`, `P_11_2W`, `P_12_1W`, `KursWaluty`). Zapis i odświeżenie – jak wyżej (zapisuje też szablon).

## Tekst wydruku „Faktura KSeF”

Pliki `wydruk_tekst_*.txt` – test `uzytkowe/test_wydruk_fa_rr.py` (2.217, #49): tekst wydruku (HTML bez znaczników,
białe znaki scalone, wersja modułu w stopce zastąpiona `<wersja>`). Dla wzorcowych XML FA(3) – utrwalenie (wydruk
FA(3) bez zmian), dla `fa_rr_vat_*` – wydruk faktury VAT RR. Zapis: `HFB_KSEF_ZAPISZ_WZORCE=1 ./testy.sh 20 hfb_ksef_wydruk`
(PDF do obejrzenia – `tests/docker/wyniki/wydruk_*.pdf`, poza gitem).
