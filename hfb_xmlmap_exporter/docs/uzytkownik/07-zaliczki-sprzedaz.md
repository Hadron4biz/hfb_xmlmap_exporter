# Zaliczka i faktura końcowa w sprzedaży

Gdy klient płaci przed dostawą (całość lub część), wystawiasz fakturę zaliczkową (w KSeF: **ZAL**).
Po dostawie wystawiasz fakturę końcową (**ROZ**), która rozlicza wcześniejsze zaliczki. Obie powstają
z zamówienia sprzedaży i obie wysyłasz do KSeF jak zwykłą fakturę.

## Zanim zaczniesz
- Sprzedaż jest prowadzona przez zamówienie sprzedaży w Odoo – faktury zaliczkowe i końcowe powstają z zamówienia.
- Administrator ustawił szablon, który obsługuje faktury zaliczkowe i końcowe (w nazwie zwykle „ZAL, ROZ”). Odoo wstawia go na fakturę zaliczkową i końcową samo. Jeśli nie wiesz – zapytaj.
- Wpłata od klienta jest zaksięgowana albo przynajmniej znasz jej kwotę.

## Faktura zaliczkowa (ZAL)
1. Otwórz zamówienie sprzedaży i kliknij „Utwórz fakturę”.
2. W oknie, które się otworzy, wybierz zaliczkę – procentową albo kwotową – i wpisz wartość wpłaty.
3. Utwórz fakturę i otwórz ją.
   > **Efekt:** faktura ma **Rodzaj faktury KSeF** = **ZAL**, a zakładka **Wiersze Zamówienia** pokazuje pozycje zamówienia. Te pozycje trafią do KSeF jako opis zamówienia, którego dotyczy zaliczka.
4. Sprawdź kwotę i zatwierdź fakturę przyciskiem **Potwierdź**.
5. Wyślij fakturę do KSeF – [Wysyłanie faktury](02-wysylka.md).

Kolejne wpłaty przed dostawą – kolejne faktury zaliczkowe tą samą drogą.

## Faktura końcowa (ROZ)
1. Po dostawie otwórz to samo zamówienie sprzedaży i kliknij „Utwórz fakturę”, tym razem jako zwykłą fakturę (nie zaliczkę).
   > **Efekt:** Odoo rozpoznaje, że do zamówienia są faktury zaliczkowe, i ustawia **Rodzaj faktury KSeF** = **ROZ**. Na zakładce **Zaliczki KSeF** widać rozliczane faktury zaliczkowe.
2. Sprawdź na zakładce **Zaliczki KSeF**, czy są tam wszystkie zaliczki do tego zamówienia.
3. Sprawdź, czy każda z tych zaliczek ma **Nr KSeF**. Faktura końcowa wskazuje w KSeF numery zaliczek – wysłana przed nimi byłaby niepełna.
4. Zatwierdź fakturę i wyślij ją do KSeF – [Wysyłanie faktury](02-wysylka.md).

> **Wskazówka:** Faktura końcowa pokazuje pełną wartość dostawy, a do zapłaty – kwotę pomniejszoną o zaliczki. To prawidłowe: tak wygląda faktura rozliczająca w KSeF.

## Jak sprawdzić, że się udało
- Każda faktura zaliczkowa i faktura końcowa ma własny **Nr KSeF** i cztery zielone kroki w panelu **Historia komunikacji**.
- Na fakturze końcowej zakładka **Zaliczki KSeF** zawiera wszystkie zaliczki.

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Faktura z zamówienia ma **Rodzaj faktury KSeF** = **VAT** zamiast **ROZ** | Odoo nie znalazło faktur zaliczkowych do tego zamówienia (np. zaliczka wystawiona ręcznie, poza zamówieniem). | Nie wysyłaj. Zgłoś administratorowi. |
| Na zakładce **Zaliczki KSeF** brakuje zaliczki | Zaliczka powstała poza tym zamówieniem albo jest anulowana. | Zgłoś administratorowi przed wysłaniem faktury końcowej. |
| Weryfikacja pokazuje błędy | Brak danych wymaganych dla zaliczek albo szablon ich nie obsługuje. | [Faktura nie przechodzi weryfikacji](31-scenariusz-bledy-weryfikacji.md); błąd szablonu – administrator. |
| Pomyłka na wysłanej zaliczce lub fakturze końcowej | – | Korekta działa tak samo jak dla zwykłej faktury – [Korekta faktury](05-korekta.md). |
