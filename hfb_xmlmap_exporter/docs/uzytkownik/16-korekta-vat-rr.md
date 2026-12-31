# Korekta faktury VAT RR

Pomyłkę na fakturze VAT RR przyjętej przez KSeF (cena, ilość, pozycja) poprawiasz fakturą korygującą
VAT RR. Odoo przygotuje ją jednym przyciskiem – tak jak korektę faktury sprzedaży.

## Zanim zaczniesz
- Faktura VAT RR ma **Nr KSeF** pod numerem faktury.
- Wiesz, jakie wartości są prawidłowe (po korekcie).

> **Ważne:** Do faktur VAT RR wysłanych do KSeF używaj przycisku **Korekta KSeF**. Nie używaj **Nota Kredytowa**
> ani **Przywróć do wersji roboczej** – zmienią fakturę w Odoo, ale nie w KSeF.

## Krok po kroku
1. Otwórz fakturę VAT RR, którą chcesz skorygować.
2. Kliknij **Korekta KSeF**. W oknie **Korekta KSeF** wpisz **Przyczyna korekty** i wybierz **Typ skutku korekty**
   (jeśli nie wiesz, zapytaj księgową). Dla faktur VAT RR jest też typ **4 – w dacie dokonania zwrotu całości
   lub części należności**.
3. Sprawdź **Data faktury korygującej**, **Dziennik korekt KSeF** (dziennik VAT RR – ta sama numeracja co
   faktury VAT RR) i **Dziennik not technicznych** (dziennik zakupów spoza VAT RR). Kliknij **Utwórz korektę**.
   **Odrzuć** zamyka okno bez żadnych zmian.
   ![Okno Korekta KSeF dla faktury VAT RR: faktura korygowana, rodzaj korekty KOR_VAT_RR, przyczyna, typ skutku korekty 1–4, dziennik korekt i dziennik not technicznych](img/korekta-vat-rr-kreator.png)
   > **Efekt:** Odoo tworzy notę techniczną, która w księgach odwraca fakturę VAT RR, i otwiera fakturę
   > korygującą w wersji roboczej. Korekta ma pozycje i daty nabycia skopiowane z faktury korygowanej oraz pola
   > **Nr Faktury Korygowanej**, **Korygowany dokument**, **Typ korekty** i **Przyczyna korekty**.
4. Popraw pozycje na fakturze korygującej. Wpisz prawidłowe wartości po korekcie (np. właściwą cenę), a nie
   samą różnicę. Pozycję możesz też dodać albo usunąć.
5. Kliknij **Potwierdź**.
   ![Faktura korygująca VAT RR: Nr Faktury Korygowanej, Korygowany dokument, Typ korekty, Przyczyna korekty i pozycje po korekcie](img/korekta-vat-rr-faktura.png)
6. Wyślij korektę do KSeF: **Wymaga Weryfikacji**, potem **Zatwierdź wysłanie** – [Wysyłanie faktury](02-wysylka.md).

> **Efekt:** faktura korygująca ma własny **Nr KSeF**, a w panelu **Historia komunikacji** wszystkie cztery
> kroki są zielone.

## Co trafia do KSeF
Odoo wysyła różnicę między fakturą po korekcie a fakturą korygowaną. Każda zmieniona pozycja idzie dwa razy:
jako stan przed korektą i po korekcie. Na wydruku („Faktura VAT RR KOREKTA” pod przyciskiem **Faktura KSeF**)
widać to w kolumnie „Stan przed”, a sumy są opisane jako różnica.

![Wydruk Faktura VAT RR KOREKTA: dane faktury korygowanej, przyczyna i typ skutku, pozycje przed i po korekcie, kwoty korekty jako różnica (dane przykładowe)](img/korekta-vat-rr-wydruk.png)

## Dobrze wiedzieć
- Notę techniczną Odoo zapisuje w dzienniku zakupów spoza VAT RR, więc nie zabiera numeru z numeracji faktur
  VAT RR. Do KSeF wysyłasz tylko fakturę korygującą.
- Korektę też można skorygować – tym samym przyciskiem **Korekta KSeF** na fakturze korygującej.
- Typ skutku 4 jest tylko dla faktur VAT RR – przy fakturze sprzedaży Odoo go odrzuci.

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Korektę można utworzyć tylko dla zatwierdzonej faktury VAT RR przyjętej przez KSeF (z numerem KSeF). | Faktura nie ma **Nr KSeF** albo nie jest zatwierdzona. | Najpierw wyślij fakturę do KSeF. Fakturę wystawioną poza KSeF koryguje się poza Odoo – zapytaj księgową. |
| Faktura korygująca VAT RR musi być w dzienniku VAT RR … | W polu **Dziennik korekt KSeF** wybrano inny dziennik. | Wybierz dziennik **Faktury VAT RR (KSeF)**. |
| Nota techniczna korekty VAT RR musi być w dzienniku zakupów spoza VAT RR … | W polu **Dziennik not technicznych** wybrano dziennik VAT RR albo dziennik sprzedaży. | Wybierz zwykły dziennik zakupów. |
