# Jak sprawdzić, że faktura dotarła do KSeF

Faktura dotarła do KSeF, gdy ma numer KSeF. Od tego dnia nabywca ma ją w KSeF. Na tej stronie
sprawdzisz numer KSeF, pobierzesz UPO i obejrzysz fakturę w takiej postaci, w jakiej zapisał ją KSeF.

## Zanim zaczniesz
- Faktura została wysłana do KSeF – zobacz [Wysyłanie faktury sprzedaży do KSeF](02-wysylka.md).

## Krok 1. Sprawdź panel Historia komunikacji
1. Otwórz fakturę: **Księgowość** → **Klienci** → **Faktury** i kliknij fakturę na liście.
2. Spójrz na panel **Historia komunikacji** po prawej stronie, obok numeru faktury.
   ![Panel Historia komunikacji – wszystkie cztery kroki zielone](img/panel-historia-zielony.png)

Znaczenie kroków, kolorów i napisów: [Panel Historia komunikacji](01-panel-historia.md).

> **Efekt:** wszystkie cztery kroki są zielone – faktura jest w KSeF, a UPO jest zapisane w Odoo.

## Krok 2. Odczytaj numer KSeF
1. Spójrz pod numer faktury. Po przyjęciu przez KSeF widać tam pole **Nr KSeF**, np. `1234567890-20261201-ABCDEF123456-7A` (przykład).
   ![Górna część faktury: numer faktury, Rodzaj faktury KSeF i Nr KSeF](img/nr-ksef-pod-numerem.png)
2. Ten sam numer znajdziesz na zakładce **KSeF** w sekcji **Informacje z KSeF**, razem z polem **Data przesłania**.

> **Wskazówka:** Numer KSeF podawaj nabywcy, gdy pyta, czy faktura do niego dotarła. Nabywca znajdzie
> po nim fakturę w swoim KSeF.

## Krok 3. Pobierz UPO
UPO (Urzędowe Poświadczenie Odbioru) to potwierdzenie z KSeF, że faktura została przyjęta.
Odoo pobiera je samo po przyjęciu faktury. Możesz je wydrukować jako PDF do archiwum albo wysłać nabywcy.

Jeśli w panelu **Historia komunikacji** w miejscu **Potwierdzenie Odbioru** jest przycisk **Pobierz UPO**,
Odoo nie ma jeszcze UPO tej faktury (np. faktura [odtworzona z KSeF](08-odtworzenie-sprzedazy.md)). Kliknij
**Pobierz UPO**.
> **Efekt:** komunikat „Pobrano UPO z KSeF.”, krok **Potwierdzenie Odbioru** robi się zielony z napisem
> **UPO pobrane**, a w historii faktury pojawia się wpis o pobraniu.

Gdy UPO jest w Odoo:

1. Kliknij ikonę **⋮** (trzy kropki) obok numeru faktury, w lewym górnym rogu.
2. Wybierz **Drukuj** → **Drukuj potwierdzenie odbioru (UPO)**.
   ![Menu ⋮ na fakturze, rozwinięte podmenu Drukuj z pozycjami Drukuj fakturę KSeF z kodem QR i Drukuj potwierdzenie odbioru (UPO)](img/03-menu-drukuj.png)
   > **Efekt:** Odoo otwiera albo pobiera UPO w formacie PDF.

> **Wskazówka:** Oryginalny plik UPO z KSeF jest zapisany jako załącznik faktury o nazwie
> `UPO_<numer KSeF>.xml`. Znajdziesz go w historii faktury, po kliknięciu ikony spinacza.

## Krok 4. Obejrzyj fakturę KSeF
1. W pasku nad fakturą kliknij przycisk **Faktura KSeF** (obok **Dziennik Komunikacji**). Przycisk jest widoczny tylko na fakturze, która ma numer KSeF.
   ![Pasek nad fakturą z przyciskami Dziennik Komunikacji i Faktura KSeF](img/pasek-faktura-ksef.png)
   > **Efekt:** otwiera się PDF z fakturą w takiej postaci, w jakiej została wysłana do KSeF. Porównaj kwoty, NIP nabywcy i daty z fakturą w Odoo.

> **Wskazówka:** Jeśli chcesz wysłać nabywcy wydruk faktury z kodem QR do sprawdzenia w KSeF,
> wybierz w menu **⋮** → **Drukuj** pozycję **Drukuj fakturę KSeF z kodem QR**.

## Sprawdzenie wielu faktur naraz
Na liście faktur (**Księgowość** → **Klienci** → **Faktury**) są kolumny **Nr KSeF** i
**Status obsługi**. Jeśli ich nie widzisz, włącz je ikoną ustawień kolumn na końcu nagłówka listy.

![Lista faktur sprzedaży z kolumnami Nr KSeF i Status obsługi](img/lista-status-obslugi.png)

| **Status obsługi** | Co to znaczy | Co zrobić |
|---|---|---|
| **Poświadczenie Odbioru** | Faktura jest w KSeF, UPO pobrane. | Nic – gotowe. |
| **W kolejce** | Faktura czeka na wysłanie. | Poczekaj albo otwórz fakturę i kliknij **Wyślij Teraz 🚀**. |
| **W trakcie wysyłki** | Trwa wysyłka do KSeF. | Poczekaj kilka minut i odśwież listę. |
| **Oczekiwanie na MF** | Faktura wysłana, KSeF jeszcze ją przetwarza. | Poczekaj kilka minut i odśwież listę. |
| **Błąd** | Wysyłka się nie udała. | Otwórz fakturę i zobacz, który krok panelu jest czerwony. Zgłoś administratorowi. |
| **Zaimportowany** | Faktura została pobrana z KSeF, a nie wysłana z Odoo. | Nic – numer KSeF jest już nadany. |
| **Offline** | Faktura wystawiona w trybie offline (gdy KSeF nie działał). | Faktura zostanie dosłana do KSeF później. |
| **Brak procesu** | Faktura nie była jeszcze wysyłana. | Wyślij ją – [Wysyłanie faktury sprzedaży do KSeF](02-wysylka.md). |

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Nie ma pola **Nr KSeF** pod numerem faktury | KSeF jeszcze nie przyjął faktury. Bez numeru faktura nie jest wystawiona. | Sprawdź panel **Historia komunikacji**. Jeśli krok jest czerwony – zgłoś administratorowi. |
| Nie widzisz przycisku **Faktura KSeF** | Faktura nie ma jeszcze numeru KSeF. | Poczekaj na przyjęcie przez KSeF i odśwież stronę. |
| Komunikat „Brak załącznika UPO.” albo krok **Potwierdzenie Odbioru** czerwony z napisem **Błąd pobrania UPO** | Faktura jest w KSeF, ale Odoo nie pobrało jeszcze UPO. | Faktura jest wystawiona, jeśli ma **Nr KSeF**. Zgłoś administratorowi brak UPO. |
| Komunikat „Faktura nie posiada numeru KSeF.” | Próbujesz pobrać UPO faktury, której KSeF jeszcze nie przyjął. | Sprawdź panel **Historia komunikacji**. |
| Komunikat „Nie znaleziono pliku XML KSeF dla tej faktury.” | Odoo nie ma zapisanej treści faktury wysłanej do KSeF. | Zgłoś administratorowi. |

> **Wskazówka:** Pełną historię wysyłki faktury pokazuje przycisk **Dziennik Komunikacji** w prawym
> górnym rogu. Ten widok przyda się administratorowi, gdy zgłaszasz problem.
