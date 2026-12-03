# Korekta otrzymana od dostawcy

Gdy dostawca poprawia swoją fakturę, wystawia w KSeF fakturę korygującą (**KOR**). Odoo pobiera ją tak
jak każdą inną fakturę zakupu.

## Krok po kroku
1. Na liście faktur zakupu znajdź pobraną fakturę z **Rodzaj faktury** = **KOR** (albo **KOR_ZAL**, **KOR_ROZ** – korekta zaliczki lub faktury końcowej).
2. Otwórz ją i sprawdź, którą fakturę koryguje: numer faktury korygowanej jest w podglądzie z KSeF i na zakładce **KSeF**.
3. Sprawdź, czy faktura korygowana jest w Odoo i jest zatwierdzona.
4. Porównaj kwoty korekty z podglądem z KSeF – korekta pokazuje zmianę (różnicę) wartości.
5. Sprawdź konta i podatki, zatwierdź przyciskiem **Potwierdź**.

> **Efekt:** po zatwierdzeniu korekty saldo dostawcy i VAT w Odoo odpowiadają fakturze po korekcie.

## Dobrze wiedzieć
- Korekta zmniejszająca kwotę obniża VAT do odliczenia w okresie jej otrzymania – ustal z księgową, w którym miesiącu ją ująć.
- Jeśli korekta dotyczy faktury zaliczkowej lub końcowej, sprawdź też powiązania zaliczek – [Zaliczka i faktura końcowa od dostawcy](12-zaliczki-zakup.md).

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Faktury korygowanej nie ma w Odoo | Pierwotna faktura nie została pobrana albo wprowadzono ją ręcznie. | Zgłoś administratorowi z numerem KSeF faktury korygowanej. |
| Kwoty korekty nie zgadzają się z podglądem z KSeF | Odoo inaczej zinterpretowało pozycje korekty. | Nie zatwierdzaj; zgłoś administratorowi. |
