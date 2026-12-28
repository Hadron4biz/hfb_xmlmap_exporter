# Gdy KSeF nie działa – faktura w trybie offline

Gdy wysłanie faktury do KSeF się nie udaje (awaria KSeF albo problem po Twojej stronie), możesz
wystawić fakturę w trybie offline. Nabywca dostaje wydruk z kodem QR, a faktura musi zostać dosłana
do KSeF w terminie.

## Zanim zaczniesz
- Faktura jest zatwierdzona i przeszła weryfikację (**Weryfikacja Poprawna**).
- Kliknąłeś już **Zatwierdź wysłanie**, ale wysyłka się nie udała (czerwony krok w panelu albo faktura długo nie dostaje **Nr KSeF**).
- Wiesz, dlaczego wystawiasz offline – musisz to wpisać.

> **Ważne:** Decyzji o trybie offline nie da się cofnąć. Jeśli KSeF działa, a problem dotyczy tylko jednej faktury (np. błąd danych), nie używaj trybu offline – zgłoś problem administratorowi.

## Krok po kroku
1. Otwórz fakturę i przejdź na zakładkę **KSeF**.
2. W sekcji **Tryb wysyłki** wybierz **Rodzaj trybu OFFLINE (KSeF)**:
   - **Awaria KSeF (MF)** – KSeF nie działa (awaria ogłoszona przez Ministerstwo Finansów),
   - **Awaria po stronie podatnika** – problem jest u Ciebie (internet, serwer, certyfikat),
   - **Tryb uzgodniony / organizacyjny** – inne przyczyny przewidziane w przepisach (ustal z księgową).
3. W polu **Uzasadnienie wystawienia w trybie OFFLINE** opisz krótko przyczynę, np. „KSeF niedostępny od 10:15, komunikat MF”.
   ![Zakładka KSeF – sekcja Tryb wysyłki z polami Tryb wystawienia KSeF, Rodzaj trybu OFFLINE (KSeF) i Uzasadnienie](img/offline-zakladka-ksef.png)
4. Kliknij **Wystaw fakturę OFFLINE** i potwierdź ostrzeżenie.
   > **Efekt:** pole **Tryb wystawienia KSeF** zmienia się na **KSeF – offline**, a na liście faktur **Status obsługi** to **Offline**. W historii faktury pojawia się wpis o wystawieniu w trybie offline.
5. Przekaż nabywcy wydruk z kodem QR: menu **⋮** obok numeru faktury → **Drukuj** → **Drukuj fakturę KSeF z kodem QR**.
6. Dopilnuj dosłania faktury do KSeF (zob. niżej). Po dosłaniu faktura dostaje **Nr KSeF**.

## Dosłanie do KSeF
- Jeśli administrator włączył automatyczne dosyłanie, Odoo samo wyśle fakturę, gdy KSeF znów będzie dostępny.
- Jeśli nie – po usunięciu awarii zgłoś administratorowi listę faktur ze statusem **Offline**.
- Odoo liczy termin dosłania jako koniec następnego dnia roboczego po dacie faktury. Przy ogłoszonej awarii KSeF przepisy dają więcej czasu – termin podaje komunikat Ministerstwa Finansów.

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| „Wybierz rodzaj trybu OFFLINE (KSeF).” albo „Podaj uzasadnienie wystawienia w trybie OFFLINE.” | Nie wypełniono kroku 2 lub 3. | Uzupełnij pola na zakładce **KSeF**. |
| „Faktura została już skutecznie wysłana do KSeF.” | Faktura jest w KSeF – tryb offline niepotrzebny. | Sprawdź **Nr KSeF**. |
| „Dla tej faktury istnieje już aktywny proces OFFLINE.” | Faktura już jest w trybie offline. | Nic nie rób, czekaj na dosłanie. |
| „Brak logu źródłowego ONLINE.” albo „Brak XML w logu źródłowym — nie można wystawić faktury offline.” | Faktura nie przeszła wcześniej **Zatwierdź wysłanie**. | Wykonaj weryfikację i **Zatwierdź wysłanie**, potem spróbuj ponownie. |
| Faktura wiele godzin ma status **Offline** po usunięciu awarii | Automatyczne dosyłanie nie działa albo nie jest włączone. | Zgłoś administratorowi – termin dosłania biegnie. |
