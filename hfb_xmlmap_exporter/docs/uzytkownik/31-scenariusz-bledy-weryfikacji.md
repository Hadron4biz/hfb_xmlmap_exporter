# Scenariusz: faktura nie przechodzi weryfikacji

**Sytuacja:** po kliknięciu **Wymaga Weryfikacji** pojawia się lista błędów, a przycisk zmienia się na **Błędy Weryfikacji POWTÓRZ**.
**Kto:** fakturzystka; administrator, gdy błąd dotyczy ustawień.

Weryfikacja zatrzymuje fakturę, zanim trafi do KSeF. Nic nie zostało wysłane – możesz spokojnie poprawić dane.

## Przebieg
1. Przeczytaj listę błędów w komunikacie. Zamknij go krzyżykiem – nie znika sam.
2. Jeśli chcesz wrócić do listy później, znajdziesz ją na zakładce **Szablon Eksportu**, w sekcji **Historia walidacji** (ostatni wiersz).
3. Ustal, czego dotyczy błąd:
   - danych nabywcy (NIP, adres, kraj) – popraw je w karcie klienta,
   - pozycji faktury (stawka VAT, jednostka, ilość) – kliknij **Przywróć do wersji roboczej**, popraw pozycje i zatwierdź fakturę ponownie przyciskiem **Potwierdź**,
   - ustawień KSeF – zgłoś administratorowi (zob. tabela niżej).
4. Kliknij **Błędy Weryfikacji POWTÓRZ**.
5. Gdy przycisk zmieni się na **Weryfikacja Poprawna**, wyślij fakturę – [Wysyłanie faktury](02-wysylka.md), od kroku 4.

## Najczęstsze przyczyny
| Co widzisz | Przyczyna | Kto poprawia |
|---|---|---|
| Błąd dotyczący NIP lub adresu nabywcy | Brak NIP, NIP z błędem albo niepełny adres w karcie klienta. | Fakturzystka |
| „Nabywca … ma ten sam NIP co sprzedawca …” | Na fakturze wybrano własną firmę jako klienta. | Fakturzystka – zmień klienta |
| Błąd dotyczący stawki VAT pozycji | Pozycja bez podatku albo z podatkiem, którego KSeF nie zna (nazwa podatku nie jest stawką KSeF, np. `23`, `zw`, `0 KR`). | Fakturzystka – wybierz właściwy podatek; administrator – w konfiguracji providera KSeF przycisk **Uzupełnij podatki KSeF** |
| „Przypisz szablon XET dla tego dokumentu.” | Puste pole **Szablon eksportu XML** – administrator nie ustawił szablonu eksportu. | Fakturzystka – wybierz wpis wskazany przez administratora; administrator – uzupełnia ustawienia |
| „Nie udało się wygenerować pliku XML z szablonu.” | Problem z ustawieniami KSeF. | Administrator |

> **Uwaga:** Cofnięcie faktury do wersji roboczej jest możliwe tylko, dopóki faktura nie ma **Nr KSeF**. Fakturę wysłaną do KSeF zmienia się wyłącznie korektą.

> **Efekt:** przycisk **Weryfikacja Poprawna**, krok **Weryfikacja** w panelu zielony z napisem **Pozytywna**, widoczny przycisk **Zatwierdź wysłanie**.
