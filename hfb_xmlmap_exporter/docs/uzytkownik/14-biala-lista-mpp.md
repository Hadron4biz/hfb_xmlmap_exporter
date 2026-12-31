# Biała lista VAT i podzielona płatność (MPP)

Przed zapłatą większej faktury sprawdź, czy rachunek z faktury jest na białej liście VAT – w wykazie
podatników VAT prowadzonym przez Ministerstwo Finansów. Odoo robi to jednym przyciskiem i zapisuje
wynik razem z identyfikatorem zapytania z Ministerstwa – to dowód, że rachunek był sprawdzony.

Ta sama strona opisuje ostrzeżenie o podzielonej płatności (MPP) dla towarów i usług z załącznika nr 15.

## Zanim zaczniesz
- Faktura ma wybrany rachunek bankowy: na fakturze zakupu – rachunek dostawcy, na fakturze sprzedaży –
  rachunek Twojej firmy (pole **Bank Odbiorcy** na zakładce **Inne informacje**). Faktura pobrana z KSeF dostaje rachunek
  dostawcy z KSeF sama.
- Kontrahent ma wpisany NIP.

## Krok po kroku – sprawdzenie rachunku
1. Otwórz fakturę.
2. Kliknij **Sprawdź na białej liście** w pasku przycisków nad fakturą.
   ![Przycisk Sprawdź na białej liście w pasku nad fakturą i żółta ramka ostrzeżenia Biała lista VAT](img/biala-lista-ostrzezenie.png)
3. Odoo pokazuje wynik w okienku w rogu ekranu, a na zakładce **Biała lista VAT** faktury dopisuje
   wiersz: dzień, na który sprawdzono, NIP, rachunek, wynik i **Identyfikator zapytania MF**.
   ![Zakładka Biała lista VAT na fakturze: stan i lista sprawdzeń z wynikiem i identyfikatorem zapytania MF](img/biala-lista-zakladka.png)
4. Kliknij wiersz sprawdzenia, żeby zobaczyć szczegóły: wynik w jednym zdaniu i zakładkę **Dane z wykazu podatników VAT**
   (nazwa, status VAT, REGON, KRS, adres i rachunki z wykazu).
   ![Okno sprawdzenia na białej liście: wynik Czynny podatnik VAT (bez rachunku), sprawdzone dane i dane z wykazu podatników VAT](img/biala-lista-wynik.png)

> **Efekt:** **Biała lista VAT** = **Rachunek na białej liście**. Wpis o sprawdzeniu jest też w historii
> faktury i w rejestrze **Księgowość** → **Dostawcy** → **Biała lista VAT**.

| Wynik | Co znaczy | Co zrobić |
|---|---|---|
| **Rachunek na białej liście** | Rachunek należy do czynnego podatnika VAT z tym NIP-em. | Możesz płacić. |
| **Rachunku nie ma na białej liście** | Rachunek nie jest przypisany do tego NIP-u na dzień faktury. | Nie płać. Ustal rachunek z kontrahentem i sprawdź ponownie. |
| **Błąd sprawdzenia** | Ministerstwo nie odpowiedziało albo dane są niepoprawne (np. zagraniczny rachunek, zły NIP). Treść jest w kolumnie **Komunikat**. | Popraw dane albo spróbuj później. |

## Faktura bez rachunku – sprawdzenie samego NIP
Jeśli na fakturze nie ma rachunku, przycisk **Sprawdź na białej liście** sprawdza sam NIP: czy kontrahent
jest czynnym podatnikiem VAT. Wynik widać w kolumnie **Status VAT (MF)** (**Czynny**, **Zwolniony**,
**Niezarejestrowany** albo brak w wykazie).

> **Uwaga:** Sprawdzenie samego NIP nie potwierdza rachunku. Przed przelewem wybierz rachunek na fakturze
> i sprawdź ponownie.

## Ostrzeżenia na fakturze
Nad fakturą może pojawić się żółta ramka. Ostrzeżenie niczego nie blokuje – podpowiada, co zrobić.

| Ramka | Kiedy | Co zrobić |
|---|---|---|
| **Biała lista VAT:** kwota przekracza próg … | Kwota faktury jest co najmniej taka jak próg ustawiony przez administratora (zwykle 15 000 zł), a rachunek nie ma pozytywnego sprawdzenia albo faktura nie ma rachunku. | Wybierz rachunek i kliknij **Sprawdź na białej liście**. |
| **MPP:** faktura zawiera pozycje z zał. 15 … | Faktura ma towary lub usługi z załącznika nr 15, kwota przekracza próg MPP, a faktura nie ma oznaczenia podzielonej płatności. | Sprzedaż: ustaw **Mechanizm podzielonej płatności (MPP)** = **1 – TAK (mechanizm podzielonej płatności)** na zakładce **KSeF** faktury. Zakup: zapłać w podzielonej płatności (komunikat przelewu VAT). |

Te same ostrzeżenia dla faktur zakupu widać w oknie płatności (przycisk **Zapłać**).

## Towary i usługi z załącznika nr 15
Odoo rozpoznaje je po znaczniku **Zał. 15 (MPP)**:
- na produkcie – administrator zaznacza go raz, w karcie produktu na zakładce **Informacje ogólne**, pod
  podatkami;
  ![Karta produktu: pole Zał. 15 (MPP) pod Podatki od zakupu](img/produkt-zal15.png)
- na pozycji faktury – kolumna **Zał. 15 (MPP)** (ukryta; włączysz ją ikoną ustawień kolumn na końcu
  nagłówka pozycji). Faktury zakupu pobrane z KSeF mają ją ustawioną według faktury dostawcy.

Jeśli produkt ma znacznik, a pozycja nie, ostrzeżenie MPP podpowie, które pozycje zaznaczyć.

## Dobrze wiedzieć
- Sprawdzenie dotyczy dnia faktury (jeśli data jest w przyszłości – dnia dzisiejszego).
- Po zmianie rachunku na fakturze wynik wraca do **Nie sprawdzono** – sprawdź ponownie.
- Administrator może włączyć sprawdzanie automatyczne – osobno dla sprzedaży i zakupów. Odoo sprawdza
  wtedy fakturę przy zatwierdzeniu, a fakturę zakupu z KSeF także przy pobraniu.
- Odoo łączy się z wykazem Ministerstwa Finansów pod adresem ustawionym przez administratora (zwykle produkcyjnym).
- Filtry na liście faktur: **Biała lista: brak pozytywnego sprawdzenia**, **MPP: zał. 15 bez P_18A**.

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Faktura sprzedaży nie ma rachunku, choć firma ma rachunek | Rachunek dodano do firmy po utworzeniu faktury – Odoo nie dopisuje go na istniejące faktury. | Wybierz rachunek w polu **Bank Odbiorcy** (zakładka **Inne informacje**). Jeśli faktura nie poszła jeszcze do KSeF i pole jest zablokowane: **Przywróć do wersji roboczej**, wybierz rachunek, zatwierdź. |
| **Błąd sprawdzenia** z komunikatem o braku połączenia z Ministerstwem | Odoo nie połączyło się z Ministerstwem. | Spróbuj później. Jeśli wraca – zgłoś administratorowi. |
| **Błąd sprawdzenia** z „nie jest polskim numerem NRB” | Rachunek zagraniczny – biała lista obejmuje tylko polskie rachunki. | Nic – zagranicznego rachunku nie sprawdzisz na białej liście. |
