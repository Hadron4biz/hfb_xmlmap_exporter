# Scenariusz: zamknięcie miesiąca – czy wszystko jest w KSeF

**Sytuacja:** koniec miesiąca lub przed rozliczeniem VAT. Chcesz mieć pewność, że każda faktura sprzedaży jest w KSeF i ma UPO.
**Kto:** księgowa.

## Przebieg
1. Otwórz listę faktur sprzedaży: **Księgowość** → **Klienci** → **Faktury**.
2. Zawęź listę do zamykanego miesiąca (filtr daty faktury) i do faktur zatwierdzonych.
3. Włącz kolumny **Nr KSeF** i **Status obsługi** ikoną ustawień kolumn na końcu nagłówka listy, jeśli ich nie widać.
   ![Lista faktur sprzedaży z kolumnami Nr KSeF i Status obsługi](img/lista-status-obslugi.png)
4. Pogrupuj listę według **Status obsługi** (w wyszukiwarce: grupowanie, własna grupa **Status obsługi**). Zobaczysz, ile faktur jest w każdym stanie.
5. Przejrzyj każdą grupę inną niż **Poświadczenie Odbioru** według tabeli poniżej.

| **Status obsługi** | Co oznacza na koniec miesiąca | Co zrobić |
|---|---|---|
| **Poświadczenie Odbioru** | Faktura w KSeF, UPO jest. | Nic. |
| **Brak procesu** | Faktura nie była wysyłana – formalnie nie jest wystawiona. | Wyślij ją – [Wysyłanie faktury](02-wysylka.md). Jeśli to faktura, której nie wysyła się do KSeF (np. sprzedaż na rzecz własnej firmy), wyjaśnij to z administratorem. |
| **W kolejce**, **W trakcie wysyłki**, **Oczekiwanie na MF** | Wysyłka trwa albo utknęła. | Otwórz fakturę, kliknij **Wyślij Teraz 🚀**. Jeśli stan się nie zmienia – zgłoś administratorowi. |
| **Błąd** | Wysyłka się nie udała. | Zgłoś administratorowi – numer faktury i datę z panelu. |
| **Offline** | Faktura wystawiona w trybie offline. | Upewnij się, że została dosłana do KSeF w terminie. |
| **Zaimportowany** | Faktura pobrana z KSeF. | Nic. |

## Gdy coś pójdzie nie tak
| Sytuacja | Co zrobić |
|---|---|
| Faktura ma **Nr KSeF**, ale krok **Potwierdzenie Odbioru** jest czerwony | Faktura jest w KSeF. Brakuje tylko UPO – zgłoś administratorowi. |
| Faktura z poprzedniego miesiąca wciąż bez **Nr KSeF** | Nie wystawiaj nowej. Ustal z administratorem, czy pierwsza nie trafiła do KSeF, i dopiero wtedy wyślij. |

> **Efekt:** wszystkie faktury miesiąca mają status **Poświadczenie Odbioru** (albo **Zaimportowany**), a lista nie zawiera grup **Brak procesu**, **Błąd** ani **W kolejce**.
