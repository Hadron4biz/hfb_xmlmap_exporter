# Faktura VAT RR – zakup od rolnika ryczałtowego

Kupujesz produkty rolne albo usługę rolniczą od rolnika ryczałtowego? Fakturę VAT RR wystawiasz Ty –
nabywca – w imieniu rolnika. W Odoo to faktura zakupu w osobnym dzienniku **Faktury VAT RR (KSeF)**.
Wysyłasz ją do KSeF tak jak fakturę sprzedaży.

## Zanim zaczniesz
- Administrator założył dziennik zakupów z zaznaczonym polem **Faktury VAT RR (KSeF)** – faktury z niego
  idą do KSeF jako faktury VAT RR i mają własną numerację.
- Rolnik ma na karcie kontrahenta zaznaczone **Rolnik ryczałtowy (faktury VAT RR)**, 10-cyfrowy NIP,
  adres i kraj.
- Rolnik wskazał Twoją firmę w KSeF jako uprawnioną do wystawiania jego faktur VAT RR. Stan widać na
  karcie rolnika w polu **Uprawnienie do faktur VAT RR w KSeF** (**Nadane**, **Brak**, **Nie wiadomo**);
  przycisk **Sprawdź w KSeF** obok odczytuje go z KSeF.

## Krok po kroku
1. Otwórz **Księgowość** → **Dostawcy** → **Faktury zakupu** i kliknij **Nowe**.
2. Wybierz rolnika w polu **Dostawca**. Odoo podpowiada dziennik **Faktury VAT RR (KSeF)** – sprawdź go
   w polu **Dziennik**.
3. Wpisz datę faktury. Jeśli wszystkie produkty kupiłeś tego samego dnia, wpisz go w **Data nabycia (P_4A)**.
4. Dodaj pozycje: produkt, ilość, cenę i podatek zryczałtowanego zwrotu – **7% RR** albo **6,5% RR**.
   W kolumnach **Klasa/jakość (VAT RR)** i **Data nabycia (P_4AA)** wpisz klasę lub jakość produktu
   i – gdy daty są różne – datę nabycia każdej pozycji. Klasa podpowiada się z karty produktu.
5. Kliknij **Potwierdź**.
   ![Faktura VAT RR po zatwierdzeniu: dziennik Faktury VAT RR (KSeF), zaznaczone pole Faktura VAT RR, pozycje z klasą, datą nabycia i podatkiem 7% RR](img/vat-rr-faktura.png)
6. Wyślij fakturę do KSeF tak jak fakturę sprzedaży: **Wymaga Weryfikacji**, potem **Zatwierdź wysłanie** –
   [Wysyłanie faktury](02-wysylka.md).

> **Efekt:** faktura ma **Nr KSeF** pod numerem faktury, a w panelu **Historia komunikacji** wszystkie
> cztery kroki są zielone. Po przyjęciu przez KSeF faktury nie można już zmieniać – pomyłkę poprawiasz
> korektą: [Korekta faktury VAT RR](16-korekta-vat-rr.md).

## Wydruk faktury VAT RR
Przycisk **Faktura KSeF** nad fakturą otwiera wydruk „Faktura VAT RR” z danych wysłanych do KSeF:
rolnik jako sprzedawca, Twoja firma jako nabywca, pozycje ze zwrotem podatku, sumy i kwota słownie.

![Wydruk Faktura VAT RR: sprzedawca – rolnik ryczałtowy, nabywca – wystawca faktury VAT RR, pozycje z ZZP, sumy i słownie (dane przykładowe)](img/vat-rr-wydruk.png)

## Dobrze wiedzieć
- ZZP to zryczałtowany zwrot podatku – kwota, którą płacisz rolnikowi ponad wartość produktów.
- Przycisk **Sprawdź uprawnienie VAT RR** na fakturze odczytuje z KSeF uprawnienie rolnika, tak samo jak
  **Sprawdź w KSeF** na karcie kontrahenta.
- Faktura od rolnika w zwykłym dzienniku zakupów nie idzie do KSeF jako faktura VAT RR. Odoo ostrzega
  o tym w żółtej ramce nad fakturą. Dziennika zatwierdzonej faktury nie można zmienić.
- Rolnik ryczałtowy zwykle nie jest czynnym podatnikiem VAT, więc na białej liście VAT go nie znajdziesz –
  [Biała lista VAT](14-biala-lista-mpp.md).

## Jeśli coś nie działa
Komunikaty pojawiają się w żółtej ramce nad fakturą albo po kliknięciu **Wymaga Weryfikacji**.

| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| **Faktura VAT RR:** Nie wiadomo, czy rolnik … wskazał firmę w KSeF … | Uprawnienie rolnika nie zostało sprawdzone. | Kliknij **Sprawdź uprawnienie VAT RR**. |
| **Faktura VAT RR:** Rolnik … nie wskazał firmy w KSeF … | KSeF nie pokazuje uprawnienia – KSeF może odrzucić fakturę. | Poproś rolnika o nadanie uprawnienia w KSeF i sprawdź ponownie. |
| Dostawca … jest rolnikiem ryczałtowym – czy to faktura VAT RR? | Faktura od rolnika jest w zwykłym dzienniku zakupów. | Zanim zatwierdzisz, zmień **Dziennik** na **Faktury VAT RR (KSeF)**. |
| Pozycja „…”: brak klasy/jakości (P_6C). | Pozycja nie ma klasy lub jakości produktu. | Uzupełnij **Klasa/jakość (VAT RR)** na pozycji. |
| Pozycja „…”: wymagany dokładnie jeden podatek zryczałtowanego zwrotu … | Pozycja ma inny podatek niż **7% RR** / **6,5% RR** albo kilka podatków. | Zostaw na pozycji jeden podatek zryczałtowanego zwrotu. |
| Pozycje mają różne daty nabycia (P_4AA) … | Daty nabycia się różnią, a nie każda pozycja ma swoją datę. | Wpisz **Data nabycia (P_4AA)** na każdej pozycji. |
| Rolnik …: brak 10-cyfrowego NIP / brak adresu albo kraju | Na karcie rolnika brakuje danych. | Uzupełnij NIP, adres i kraj na karcie rolnika. |
| Dziennik … nie ma szablonu FA_RR. | Dziennik VAT RR nie jest skonfigurowany do KSeF. | Zgłoś administratorowi. |
