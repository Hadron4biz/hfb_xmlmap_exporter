# Scenariusz: przyszła faktura od dostawcy

**Sytuacja:** dostawca wystawił fakturę w KSeF; trzeba ją zaksięgować i zapłacić.
**Kto:** księgowa.

## Przebieg
1. Znajdź fakturę na liście faktur zakupu – jest w wersji roboczej ze **Status obsługi** = **Zaimportowany** – [Faktury zakupowe z KSeF](10-pobieranie-zakupow.md).
2. Sprawdź ją: dane dostawcy, kwoty, VAT, wpisy w historii – [Sprawdzenie faktury zakupowej](11-sprawdzenie-zakupu.md).
3. Popraw konta i podatki, jeśli trzeba, i zatwierdź fakturę.
4. Przed zapłatą sprawdź rachunek dostawcy na białej liście (**Sprawdź na białej liście**) i zwróć uwagę na ostrzeżenie MPP – [Biała lista VAT i MPP](14-biala-lista-mpp.md).
5. Zapłać w terminie z faktury (standardowo w Odoo); przy ostrzeżeniu MPP – w podzielonej płatności.
6. Jeśli faktura jest błędna – nie zmieniaj kwot, poproś dostawcę o korektę ([Pomyłka dostawcy – korekta](37-scenariusz-korekta-od-dostawcy.md)).

## Terminy i prawo
- Faktura jest otrzymana w dniu nadania jej numeru KSeF – także wtedy, gdy Odoo pobierze ją później.
- Prawo do odliczenia VAT powstaje najwcześniej w okresie otrzymania faktury, czyli nadania numeru KSeF.

## Gdy coś pójdzie nie tak
| Sytuacja | Co zrobić |
|---|---|
| Faktury nie ma w Odoo | Poproś dostawcę o **Nr KSeF**; jeśli po kolejnym pobraniu nadal jej nie ma – administrator. |
| Kwoty się nie zgadzają (wpis „⚠️”) | Nie zatwierdzaj – [Sprawdzenie faktury zakupowej](11-sprawdzenie-zakupu.md#jeśli-coś-nie-działa). |
| Rachunku nie ma na białej liście | Nie płać; ustal rachunek z dostawcą – [Biała lista VAT i MPP](14-biala-lista-mpp.md). |
| Ta sama faktura wprowadzona też ręcznie | Usuń wersję ręczną; zostaw pobraną z KSeF. |

> **Efekt:** faktura zaksięgowana z kwotami równymi fakturze w KSeF, gotowa do zapłaty.
