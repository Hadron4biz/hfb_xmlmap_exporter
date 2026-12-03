# Scenariusz: klient płaci zaliczkę przed dostawą

**Sytuacja:** klient wpłaca część lub całość ceny, zanim dostanie towar albo usługę.
**Kto:** fakturzystka; księgowa pilnuje terminów.

## Przebieg
1. Zaksięguj wpłatę klienta (albo ustal jej kwotę i datę).
2. Wystaw z zamówienia sprzedaży fakturę zaliczkową na kwotę wpłaty i wyślij ją do KSeF – [Zaliczka i faktura końcowa](07-zaliczki-sprzedaz.md#faktura-zaliczkowa-zal).
3. Przy każdej kolejnej wpłacie przed dostawą – kolejna faktura zaliczkowa.
4. Po dostawie wystaw z tego samego zamówienia fakturę końcową i sprawdź, czy rozlicza wszystkie zaliczki – [Faktura końcowa](07-zaliczki-sprzedaz.md#faktura-końcowa-roz).
5. Wyślij fakturę końcową, gdy wszystkie zaliczki mają **Nr KSeF**.
6. Na koniec miesiąca sprawdź, czy wszystkie faktury zaliczkowe i końcowe są w KSeF – [Zamknięcie miesiąca](38-scenariusz-zamkniecie-miesiaca.md).

## Terminy i prawo
- Fakturę zaliczkową wystawia się najpóźniej 15. dnia miesiąca następującego po miesiącu, w którym wpłynęła zaliczka.
- Jeśli wpłata i dostawa są w tym samym miesiącu, faktura zaliczkowa nie jest wymagana – wystarczy zwykła faktura (ustal z księgową).
- VAT z faktury zaliczkowej rozlicza się w miesiącu otrzymania wpłaty – dlatego zaliczki nie odkłada się do faktury końcowej.

## Gdy coś pójdzie nie tak
| Sytuacja | Co zrobić |
|---|---|
| Faktura końcowa nie widzi zaliczek (rodzaj **VAT** zamiast **ROZ**) | Nie wysyłaj; zgłoś administratorowi. |
| Klient zrezygnował po wpłacie zaliczki | Korekta faktury zaliczkowej – [Korekta faktury](05-korekta.md); szczegóły zwrotu ustal z księgową. |
| Zaliczka była wyższa niż wartość dostawy | Ustal z księgową – zwykle korekta zaliczki. |

> **Efekt:** każda zaliczka i faktura końcowa ma **Nr KSeF**; faktura końcowa wskazuje wszystkie zaliczki i pokazuje do zapłaty pozostałą kwotę.
