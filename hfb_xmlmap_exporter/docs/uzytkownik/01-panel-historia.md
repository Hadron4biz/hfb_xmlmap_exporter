# Panel Historia komunikacji

Panel **Historia komunikacji** pokazuje, na jakim etapie jest wysyłka faktury do KSeF. Widzisz go
na fakturze sprzedaży po prawej stronie, obok numeru faktury.

![Panel Historia komunikacji – wszystkie cztery kroki zielone](img/panel-historia-zielony.png)

## Jak czytać panel
1. Patrz od góry do dołu – kroki idą w kolejności wysyłki.
2. Sprawdź kolor kropki przy każdym kroku:
   - szara (○) – ten etap jeszcze się nie odbył,
   - zielona (✓) – etap zakończony poprawnie,
   - czerwona (✗) – etap zatrzymał się z błędem.
3. Pod nazwą zielonego albo czerwonego kroku przeczytaj datę i godzinę.

| Krok | Zielony – napis | Czerwony – napis | Co to znaczy |
|---|---|---|---|
| **Weryfikacja** | **Pozytywna** | **Błędna** | Odoo sprawdziło fakturę przed wysłaniem. |
| **Wysłanie do KSeF** | **Wysłano** | **Błąd wysyłki** | Faktura została przesłana do KSeF. Ta data to data wystawienia faktury. |
| **Przyjęcie przez KSeF** | **Przyjęto przez KSeF** | **Błąd przyjęcia przez KSeF** | KSeF przyjął fakturę i nadał jej numer. Od tej chwili nabywca ma ją w KSeF. |
| **Potwierdzenie Odbioru** | **UPO pobrane** | **Błąd pobrania UPO** | Odoo pobrało z KSeF potwierdzenie przyjęcia (UPO). Gdy faktura ma **Nr KSeF**, a UPO nie ma, zamiast nazwy kroku widać przycisk **Pobierz UPO**. |

> **Efekt:** cztery zielone kroki oznaczają, że faktura jest w KSeF, a potwierdzenie przyjęcia jest zapisane w Odoo.

## Co zrobić, gdy krok jest czerwony
| Czerwony krok | Co zrobić |
|---|---|
| **Weryfikacja** – **Błędna** | Popraw fakturę według listy błędów i kliknij **Błędy Weryfikacji POWTÓRZ** – [Wysyłanie faktury](02-wysylka.md). |
| **Wysłanie do KSeF** – **Błąd wysyłki** | Faktura nie trafiła do KSeF i nie jest wystawiona. Nie wystawiaj nowej faktury na tę samą sprzedaż – zgłoś administratorowi numer faktury i datę z panelu. |
| **Przyjęcie przez KSeF** – **Błąd przyjęcia przez KSeF** | KSeF nie przyjął faktury. Zgłoś administratorowi – sprawdzi powód w **Dziennik Komunikacji**. |
| **Pobierz UPO** w miejscu kroku **Potwierdzenie Odbioru** | Faktura jest w KSeF, brakuje tylko potwierdzenia (np. faktura [odtworzona z KSeF](08-odtworzenie-sprzedazy.md)). Kliknij **Pobierz UPO**. Gdy się nie uda, przyczynę zobaczysz w komunikacie i w historii faktury – [Coś nie działa](20-cos-nie-dziala.md). |

## Dobrze wiedzieć
- Panel widać tylko na fakturze, która ma ustawienia KSeF. Jeśli go nie ma, zobacz [Coś nie działa](20-cos-nie-dziala.md).
- Panel nie odświeża się sam. Po kliknięciu **Wyślij Teraz 🚀** odśwież stronę klawiszem F5.
- Faktury wysłane przed włączeniem panelu mogą pokazywać szare kroki, mimo że mają **Nr KSeF**. O tym, czy faktura jest w KSeF, rozstrzyga **Nr KSeF**. UPO takiej faktury pobierzesz przyciskiem **Pobierz UPO**.
