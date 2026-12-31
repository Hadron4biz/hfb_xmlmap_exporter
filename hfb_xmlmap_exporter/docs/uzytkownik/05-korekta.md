# Korekta faktury wysłanej do KSeF

Faktury, która ma **Nr KSeF**, nie wolno już zmieniać ani usuwać – jest w KSeF i nabywca ją otrzymał.
Pomyłkę (cena, ilość, stawka VAT, dane nabywcy) poprawiasz fakturą korygującą. Odoo przygotuje ją
jednym przyciskiem.

## Zanim zaczniesz
- Faktura ma **Nr KSeF** pod numerem faktury.
- Wiesz, jakie wartości są prawidłowe (po korekcie).

> **Ważne:** Do faktur wysłanych do KSeF używaj przycisku **Korekta KSeF**. Nie używaj **Nota Kredytowa** ani **Przywróć do wersji roboczej** – zmienią fakturę w Odoo, ale nie w KSeF.

## Krok po kroku
1. Otwórz fakturę, którą chcesz skorygować.
2. Kliknij **Korekta KSeF**. W oknie **Korekta KSeF** wpisz **Przyczyna korekty**, wybierz **Typ skutku korekty** (kiedy korekta ma skutek podatkowy – jeśli nie wiesz, zapytaj księgową), sprawdź **Data faktury korygującej** i **Dziennik korekt KSeF**, potem kliknij **Utwórz korektę**. **Odrzuć** zamyka okno bez żadnych zmian.
   ![Okno Korekta KSeF: ramka pomocy z odnośnikiem Dokumentacja, dane faktury korygowanej, Przyczyna korekty, Typ skutku korekty, przyciski Utwórz korektę i Odrzuć](img/korekta-kreator.png)
   > **Efekt:** Odoo otwiera nową fakturę w wersji roboczej – fakturę korygującą. Ma ona **Rodzaj faktury KSeF** = **KOR**, pozycje skopiowane z faktury pierwotnej oraz pola **Nr Faktury Korygowanej** i **Korygowany dokument**. Faktura pierwotna dostaje status **Odwrócone**. Ustawienia KSeF (szablon eksportu) korekta dostaje automatycznie, dlatego od razu widać na niej panel **Historia komunikacji**.
3. Popraw pozycje na fakturze korygującej. Wpisz prawidłowe wartości po korekcie (np. właściwą cenę), a nie samą różnicę. Odoo wyliczy różnicę sam.
4. Sprawdź pole **Typ korekty** – ma wartość wybraną w oknie; przed zatwierdzeniem możesz ją jeszcze zmienić.
5. Zatwierdź fakturę korygującą przyciskiem **Potwierdź**.
6. Wyślij ją do KSeF tak jak zwykłą fakturę: **Wymaga Weryfikacji**, potem **Zatwierdź wysłanie** – [Wysyłanie faktury](02-wysylka.md).
   ![Faktura korygująca po wysłaniu: Rodzaj faktury KSeF KOR, Nr KSeF, Nr Faktury Korygowanej, Korygowany dokument i Typ korekty](img/korekta-dane-kor.png)

## Jak sprawdzić, że się udało
Faktura korygująca ma własny **Nr KSeF**, a w panelu **Historia komunikacji** wszystkie cztery kroki
są zielone. Pole **Nr Faktury Korygowanej** pokazuje numer KSeF faktury pierwotnej.

## Dobrze wiedzieć
- Przy korekcie Odoo tworzy też notę kredytową, która w księgach zeruje fakturę pierwotną (numer zaczyna się zwykle od „RFV”). To zapis księgowy – do KSeF wysyłasz tylko fakturę korygującą (**KOR**).
- Korektę też można skorygować – tym samym przyciskiem **Korekta KSeF** na fakturze korygującej.
- Korekta faktury VAT RR (zakup od rolnika ryczałtowego) – [Korekta faktury VAT RR](16-korekta-vat-rr.md).
- Korekta faktury zaliczkowej albo końcowej działa tak samo; Odoo samo ustawi właściwy rodzaj (**KOR_ZAL**, **KOR_ROZ**).

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| „Korektę można utworzyć tylko dla zakończonej faktury sprzedażowej wysłanej do KSeF.” | Faktura nie ma jeszcze **Nr KSeF** albo nie jest zatwierdzona. | Jeśli faktura nie trafiła do KSeF, popraw ją zwyczajnie (**Przywróć do wersji roboczej**) i wyślij. Korekta jest tylko dla faktur z **Nr KSeF**. |
| Weryfikacja faktury korygującej pokazuje błędy | Brakuje danych korekty albo pozycje są niezgodne z fakturą pierwotną. | Popraw według listy – [Faktura nie przechodzi weryfikacji](31-scenariusz-bledy-weryfikacji.md). |
| Nie widzisz przycisku **Korekta KSeF** | Faktura jest zakupowa albo nie była jeszcze weryfikowana ani wysłana. | Korektę faktury zakupowej wystawia dostawca. |
