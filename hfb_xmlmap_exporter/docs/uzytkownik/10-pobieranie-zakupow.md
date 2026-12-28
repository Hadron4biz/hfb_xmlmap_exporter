# Faktury zakupowe z KSeF – skąd się biorą i gdzie je znaleźć

Faktury od dostawców trafiają do KSeF. Odoo pobiera je stamtąd samo i zakłada z nich faktury zakupu
w wersji roboczej. Twoje zadanie to sprawdzić każdą i zatwierdzić – nie musisz niczego przepisywać.

## Gdzie je znaleźć
1. Otwórz listę faktur zakupu z KSeF: **Księgowość** → **Dostawcy** → **Faktury KSeF** (pierwsza pozycja menu – tylko faktury pobrane z KSeF). Wszystkie faktury zakupu są w **Księgowość** → **Dostawcy** → **Faktury zakupu**.
2. Faktury pobrane z KSeF rozpoznasz po kolumnach **Nr KSeF** (numer nadany przez KSeF) i **Status obsługi** = **Zaimportowany**. Kolumna **Odnośnik** to numer faktury nadany przez dostawcę.
   ![Lista faktur zakupu: faktury pobrane z KSeF w wersji roboczej, z numerem KSeF, rodzajem faktury i statusem Zaimportowany](img/zakupy-lista.png)
3. Kolumna **Rodzaj faktury** mówi, z jaką fakturą masz do czynienia: **VAT** – zwykła, **ZAL** – zaliczkowa, **ROZ** – końcowa rozliczająca zaliczki, **KOR** – korekta.

> **Efekt:** każda pobrana faktura czeka w stanie **Wersja robocza** na sprawdzenie – [Sprawdzenie faktury zakupowej](11-sprawdzenie-zakupu.md).

## Dobrze wiedzieć
- Pobieranie działa automatycznie co pewien czas (zwykle co godzinę), jeśli administrator je włączył. Faktura wystawiona przez dostawcę rano może pojawić się w Odoo dopiero po pewnym czasie.
- Jeśli dostawcy nie ma jeszcze w Odoo, Odoo zakłada go samo z danych z KSeF (nazwa, NIP, adres). Sprawdź jego kartę przy pierwszej fakturze.
- Do każdej pobranej faktury dołączony jest oryginalny plik z KSeF, a obok formularza widać jej podgląd w takiej postaci, w jakiej jest w KSeF.
- Rachunek bankowy dostawcy z faktury KSeF Odoo wpisuje na fakturę samo (a gdy dostawca nie ma go jeszcze w Odoo – dopisuje do jego karty). Możesz go od razu sprawdzić na białej liście – [Biała lista VAT i MPP](14-biala-lista-mpp.md).
- Ta sama faktura nie zostanie pobrana dwa razy – Odoo rozpoznaje ją po numerze KSeF.
- Faktura, w której sprzedawcą jest Twoja firma, nie jest pobierana jako zakup.
- Administrator może ograniczyć pobieranie do wybranych dostawców albo rodzajów faktur (filtr importu). Faktury spoza filtra nie są pobierane. Po zmianie albo wyłączeniu filtra Odoo może pobrać te z ostatnich dni (okres „Dni wstecz” ustawia administrator); starszych zwykle już nie pobierze.

  ![Zakładka Filtr importu w konfiguracji KSeF: włączony filtr, rodzaje faktur, pole Dostawcy z jednym dostawcą i wpis o zmianie filtra w historii](img/10-filtr-importu.png)

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Dostawca mówi, że wystawił fakturę, a w Odoo jej nie ma | Pobieranie jeszcze nie nastąpiło, nie jest włączone albo filtr importu pomija tego dostawcę lub ten rodzaj faktury. | Poproś dostawcę o **Nr KSeF** i poczekaj do następnego pobrania. Jeśli faktury nadal nie ma – zgłoś administratorowi z numerem KSeF. |
| Faktura zakupu z **Nr KSeF**, ale **Status obsługi** = **Brak procesu** | Faktura wprowadzona ręcznie, nie pobrana z KSeF. | Sprawdź, czy nie dubluje się z fakturą pobraną z KSeF. |
| Na liście nie widać kolumn **Nr KSeF** ani **Status obsługi** | Kolumny są ukryte. | Włącz je ikoną ustawień kolumn na końcu nagłówka listy. |
