# Scenariusz: płacisz dostawcy zaliczkę

**Sytuacja:** płacisz dostawcy przed dostawą; dostajesz fakturę zaliczkową, a po dostawie końcową.
**Kto:** księgowa.

## Przebieg
1. Po wpłacie dostawca wystawia fakturę zaliczkową – sprawdź ją i zatwierdź – [Faktura zaliczkowa od dostawcy](12-zaliczki-zakup.md#faktura-zaliczkowa-od-dostawcy-zal).
2. Rozlicz zapłatę zaliczki z fakturą zaliczkową (standardowo w Odoo).
3. Po dostawie przyjdzie faktura końcowa – sprawdź, czy rozlicza wszystkie zaliczki i czy kwoty się zgadzają – [Faktura końcowa od dostawcy](12-zaliczki-zakup.md#faktura-końcowa-od-dostawcy-roz).
4. Zatwierdź fakturę końcową i zapłać pozostałą kwotę.

## Terminy i prawo
- VAT z faktury zaliczkowej odliczasz w okresie jej otrzymania; z faktury końcowej – tylko VAT od części nieobjętej zaliczkami.
- Faktura zaliczkowa musi być w Odoo przed fakturą końcową – inaczej Odoo nie rozliczy zaliczki automatycznie.

## Gdy coś pójdzie nie tak
| Sytuacja | Co zrobić |
|---|---|
| Faktura końcowa pokazuje do odliczenia VAT od całej dostawy | Zaliczka nie została rozliczona – [Zaliczka i faktura końcowa od dostawcy](12-zaliczki-zakup.md#jeśli-coś-nie-działa). |
| Brak faktury zaliczkowej, a końcowa już jest | Zgłoś administratorowi – trzeba pobrać zaliczkę; potem sprawdź linie rozliczenia. |

> **Efekt:** VAT z zaliczki i z faktury końcowej razem równa się VAT od całej dostawy; saldo dostawcy po zapłacie wynosi zero.
