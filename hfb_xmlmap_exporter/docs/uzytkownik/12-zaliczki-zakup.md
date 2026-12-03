# Zaliczka i faktura końcowa od dostawcy

Gdy płacisz dostawcy przed dostawą, dostajesz z KSeF fakturę zaliczkową (**ZAL**), a po dostawie –
fakturę końcową (**ROZ**). Faktura końcowa pokazuje całą dostawę, ale do zapłaty i do odliczenia jest
tylko to, czego nie objęły zaliczki. Odoo rozlicza to samo – Ty sprawdzasz wynik.

## Faktura zaliczkowa od dostawcy (ZAL)
1. Otwórz pobraną fakturę z **Rodzaj faktury** = **ZAL**.
2. Sprawdź kwoty: wartość zaliczki, VAT i do zapłaty muszą być równe fakturze w KSeF. VAT z zaliczki jest liczony od kwoty brutto, dlatego Odoo mogło go dopasować o grosze (wpis „🧮” w historii).
3. Sprawdź konto i podatek na pozycji, zatwierdź przyciskiem **Potwierdź**.

## Faktura końcowa od dostawcy (ROZ)
1. Upewnij się, że faktury zaliczkowe do tej dostawy są już w Odoo (pobrane z KSeF). Odoo łączy fakturę końcową z zaliczkami po ich numerach KSeF.
2. Otwórz pobraną fakturę z **Rodzaj faktury** = **ROZ**.
3. Na zakładce **Zaliczki KSeF** sprawdź, czy są wszystkie zaliczki. W historii faktury jest wpis „🧩 Przekazono informacje o fakturach zaliczkach” z ich numerami KSeF.
4. Na zakładce **Pozycje faktury** zobaczysz pozycje całej dostawy oraz linie „Rozliczenie zaliczki – stawka …” z kwotą ujemną. W historii jest odpowiadający im wpis „➖ Rozliczenie zaliczki”.
5. Sprawdź sumy: netto, VAT i do zapłaty muszą być równe pozostałej kwocie z faktury w KSeF (po odjęciu zaliczek).
6. Zatwierdź przyciskiem **Potwierdź**.

> **Efekt:** VAT odliczony z faktury zaliczkowej i końcowej razem równa się VAT od całej dostawy – bez podwójnego odliczenia.

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| „⚠️ Stawka …: brak zaimportowanej faktury zaliczkowej” | Zaliczki nie ma w Odoo – linia rozliczenia trafiła na konto domyślne. | Sprawdź, czy zaliczka została pobrana. Popraw konto linii rozliczenia na to samo, co na zaliczce. |
| W historii „Nie znaleziono w systemie faktur ZAL o numerach: …” | Faktury zaliczkowej o tym numerze KSeF nie ma w Odoo. | Zgłoś administratorowi – trzeba pobrać zaliczkę. |
| „⚠️ Faktura rozliczeniowa bez podsumowania” | Dostawca nie podał kwot pozostałych do zapłaty. | Odoo nie mogło rozliczyć zaliczek – policz ręcznie z księgową albo poproś dostawcę o korektę. |
| „⚠️ Kwota do zapłaty w Odoo … różni się od kwoty z dokumentu” | Rozliczenie nie zgadza się z fakturą. | Nie zatwierdzaj. Sprawdź linie rozliczenia i zaliczki; w razie wątpliwości – administrator. |
