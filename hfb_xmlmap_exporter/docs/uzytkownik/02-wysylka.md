# Wysyłanie faktury sprzedaży do KSeF

Fakturę sprzedaży wysyłasz do KSeF po jej zatwierdzeniu w Odoo. Najpierw Odoo sprawdza fakturę
(weryfikacja), potem wysyłasz ją jednym przyciskiem. Dopiero numer KSeF oznacza, że faktura
została wystawiona i nabywca ją otrzymał.

## Zanim zaczniesz
- Faktura jest zatwierdzona – w prawym górnym rogu widać status **Zaksięgowano**.
- Na fakturze, po prawej stronie obok numeru, widać panel **Historia komunikacji**.
- Nabywca ma wpisany NIP i pełny adres.

> **Ważne:** Wysyłaj tylko zatwierdzone faktury. Przyciski KSeF są widoczne także na fakturze
> w wersji roboczej, ale faktura bez numeru nie powinna trafić do KSeF.

> **Uwaga:** Ustawienia KSeF (pole **Szablon eksportu XML** na zakładce **Szablon Eksportu**) Odoo
> wstawia na nową fakturę samo – z konfiguracji przygotowanej przez administratora. Jeśli nie widzisz
> panelu **Historia komunikacji**, to pole jest puste: administrator nie ustawił jeszcze szablonu
> eksportu. Zgłoś mu to; do czasu poprawki możesz wybrać wpis, który wskaże.

## Krok po kroku
1. Otwórz fakturę: **Księgowość** → **Klienci** → **Faktury** i kliknij fakturę na liście.
2. W górnym pasku faktury kliknij zielony przycisk **Wymaga Weryfikacji**.
   ![Zatwierdzona faktura przed weryfikacją: zielony przycisk Wymaga Weryfikacji, wszystkie kroki panelu szare](img/wysylka-1-przed-weryfikacja.png)
   > **Efekt:** w prawym górnym rogu ekranu pojawia się komunikat „Weryfikacja XSD. ✅ Dokument spełnia wymagania schemy XSD.”. Przycisk zmienia się na **Weryfikacja Poprawna**, a krok **Weryfikacja** w panelu robi się zielony z napisem **Pozytywna**.
3. Zamknij komunikat krzyżykiem. Komunikat nie znika sam.
4. Kliknij zielony przycisk **Zatwierdź wysłanie**. Przycisk pojawia się dopiero po poprawnej weryfikacji.
   ![Po weryfikacji: przyciski Weryfikacja Poprawna i Zatwierdź wysłanie, krok Weryfikacja zielony, komunikat w prawym górnym rogu](img/wysylka-2-po-weryfikacji.png)
   > **Efekt:** pojawia się komunikat „Plik XML wygenerowany i umieszczony w kolejce do wysyłki.”. Faktura czeka teraz w kolejce do wysłania. Przycisk **Zatwierdź wysłanie** znika, a w górnym pasku pojawia się czerwony przycisk **Wyślij Teraz 🚀**.
5. Poczekaj na wysłanie. Jeśli administrator włączył automatyczną wysyłkę, faktura wyśle się sama w ciągu około minuty. Jeśli nie chcesz czekać albo automatyczna wysyłka nie jest włączona, kliknij **Wyślij Teraz 🚀**.
6. Odśwież stronę (klawisz F5), żeby zobaczyć aktualny stan panelu **Historia komunikacji**.
   > **Efekt:** po kolei zielenieją kroki **Wysłanie do KSeF** (napis **Wysłano**), **Przyjęcie przez KSeF** (napis **Przyjęto przez KSeF**) i **Potwierdzenie Odbioru** (napis **UPO pobrane**). Pod numerem faktury pojawia się **Nr KSeF**.
   ![Faktura po wysłaniu: cztery zielone kroki w panelu i Nr KSeF pod numerem faktury](img/faktura-ksef-cala.png)

> **Wskazówka:** Przyjęcie przez KSeF i pobranie UPO mogą potrwać od kilku sekund do kilku minut.
> Dopóki trwają, przycisk **Wyślij Teraz 🚀** jest widoczny. Znika, gdy wysyłka się zakończy
> albo gdy wystąpi błąd.

## Jak sprawdzić, że się udało
Wszystkie cztery kroki panelu **Historia komunikacji** są zielone, a pod numerem faktury widać
**Nr KSeF**. Szczegóły, UPO i podgląd faktury: [Jak sprawdzić, że faktura dotarła do KSeF](03-czy-dotarla.md).

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Żółty przycisk **Błędy Weryfikacji POWTÓRZ**, krok **Weryfikacja** czerwony z napisem **Błędna** | Faktura ma błędy i KSeF by jej nie przyjął. | Przeczytaj listę błędów w komunikacie albo na zakładce **Szablon Eksportu**, w sekcji **Historia walidacji** (kliknij ostatni wiersz). Popraw fakturę i kliknij **Błędy Weryfikacji POWTÓRZ**. |
| Komunikat „Nabywca … ma ten sam NIP co sprzedawca …” | Nabywcą jest Twoja własna firma. Takiej faktury nie wysyła się do KSeF. | Sprawdź, czy na fakturze wybrano właściwego klienta. |
| Komunikat „Przypisz szablon XET dla tego dokumentu.” | Faktura nie ma ustawień KSeF. | Sprawdź pole **Szablon eksportu XML** na zakładce **Szablon Eksportu** albo zgłoś administratorowi. |
| Nie widzisz przycisku **Zatwierdź wysłanie** | Weryfikacja nie była jeszcze wykonana albo wykryła błędy – albo faktura została już wysłana. | Zrób weryfikację (krok 2). Jeśli faktura była już wysłana, sprawdź jej stan: [Jak sprawdzić, że faktura dotarła do KSeF](03-czy-dotarla.md). |
| Krok **Wysłanie do KSeF** czerwony z napisem **Błąd wysyłki** albo krok **Przyjęcie przez KSeF** czerwony z napisem **Błąd przyjęcia przez KSeF** | Faktura nie trafiła do KSeF albo KSeF jej nie przyjął. Faktura nie jest wystawiona. | Nie wystawiaj nowej faktury na tę samą sprzedaż. Zgłoś administratorowi numer faktury i datę z panelu. |
| Kroki długo pozostają szare, a przycisk **Wyślij Teraz 🚀** jest widoczny | Faktura czeka w kolejce albo KSeF jeszcze ją przetwarza. | Kliknij **Wyślij Teraz 🚀** i odśwież stronę. Jeśli po kilkunastu minutach nic się nie zmienia, zgłoś administratorowi. |

Więcej sytuacji: [Coś nie działa](20-cos-nie-dziala.md).

> **Uwaga:** Faktury, która ma już numer KSeF, nie wolno poprawiać ani usuwać (nie używaj **Przywróć do wersji roboczej**). Zmiany wprowadza się
> fakturą korygującą – [Korekta faktury](05-korekta.md).
