# Scenariusz: pomyłka na wysłanej fakturze

**Sytuacja:** klient zgłasza błąd na fakturze, która jest już w KSeF – zła cena, ilość, stawka VAT albo rabat udzielony po sprzedaży.
**Kto:** fakturzystka; księgowa decyduje o typie korekty.

## Przebieg
1. Sprawdź, czy faktura ma **Nr KSeF**. Jeśli nie ma – nie jest w KSeF; popraw ją zwyczajnie i wyślij ([Wysyłanie faktury](02-wysylka.md)).
2. Ustal z klientem prawidłowe wartości.
3. Ustal z księgową przyczynę i **Typ skutku korekty** (kiedy korekta ma skutek podatkowy).
4. Kliknij **Korekta KSeF**, w oknie wpisz przyczynę, wybierz typ i kliknij **Utwórz korektę**; potem popraw pozycje na fakturze korygującej i zatwierdź ją – [Korekta faktury](05-korekta.md).
5. Wyślij ją do KSeF – [Wysyłanie faktury](02-wysylka.md).
6. Przekaż klientowi **Nr KSeF** faktury korygującej – [Czy faktura dotarła](03-czy-dotarla.md).

## Terminy i prawo
- Faktura korygująca jest wystawiona w dniu wysłania do KSeF – tak jak każda faktura.
- Korekta in minus nie wymaga już potwierdzenia odbioru przez nabywcę – nabywca otrzymuje ją przez KSeF. Warunki rozliczenia korekty u siebie ustal z księgową.

## Gdy coś pójdzie nie tak
| Sytuacja | Co zrobić |
|---|---|
| Pomyłka w NIP nabywcy | Faktura trafiła do innej firmy. Ustal z księgową sposób korekty – zwykle korekta do zera i nowa faktura na właściwy NIP. |
| Korekta ma błąd | Skoryguj korektę – **Korekta KSeF** na fakturze korygującej. |
| Weryfikacja korekty pokazuje błędy | [Faktura nie przechodzi weryfikacji](31-scenariusz-bledy-weryfikacji.md). |

> **Efekt:** faktura korygująca (**KOR**) ma własny **Nr KSeF** i wskazuje fakturę pierwotną w polu **Nr Faktury Korygowanej**; faktura pierwotna ma status **Odwrócone**.
