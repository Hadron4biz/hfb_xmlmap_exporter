# Scenariusz: nabywca pyta, czy faktura do niego dotarła

**Sytuacja:** klient dzwoni albo pisze, że nie widzi faktury, albo prosi o potwierdzenie jej wysłania.
**Kto:** fakturzystka, księgowa.

## Przebieg
1. Znajdź fakturę na liście i otwórz ją.
2. Sprawdź, czy pod numerem faktury jest **Nr KSeF**.
   ![Górna część faktury: numer faktury, Rodzaj faktury KSeF i Nr KSeF](img/nr-ksef-pod-numerem.png)
3. Jeśli jest – faktura dotarła. Podaj klientowi **Nr KSeF**: po nim znajdzie fakturę w swoim KSeF albo w swoim programie księgowym.
4. Jeśli klient chce dokumentu, wybierz w menu **⋮** obok numeru faktury → **Drukuj**:
   - **Drukuj potwierdzenie odbioru (UPO)** – urzędowe potwierdzenie przyjęcia faktury przez KSeF,
   - **Drukuj fakturę KSeF z kodem QR** – wydruk z kodem QR, którym klient sprawdzi fakturę w KSeF.
5. Jeśli **Nr KSeF** nie ma – faktura nie dotarła. Sprawdź [panel Historia komunikacji](01-panel-historia.md) i dokończ wysyłkę albo zgłoś problem administratorowi.

## Terminy i prawo
- Faktura jest otrzymana w dniu nadania numeru KSeF – także wtedy, gdy klient jej jeszcze nie pobrał.
- Wydruk z kodem QR to nie jest osobna faktura. Fakturą jest dokument w KSeF; wydruk tylko go pokazuje.

## Gdy coś pójdzie nie tak
| Sytuacja | Co zrobić |
|---|---|
| Klient twierdzi, że nie widzi faktury, a ona ma **Nr KSeF** | Sprawdź NIP nabywcy na fakturze. Faktura trafia do firmy o tym NIP-ie. Jeśli NIP jest błędny – potrzebna jest korekta. |
| Komunikat „Brak załącznika UPO.” | Faktura jest w KSeF, brakuje tylko UPO. Podaj **Nr KSeF**, a brak UPO zgłoś administratorowi. |
| Komunikat „Ta faktura nie ma wygenerowanego kodu QR KSeF.” | Zgłoś administratorowi. Klientowi wystarczy **Nr KSeF**. |

> **Efekt:** klient ma **Nr KSeF** (i na życzenie UPO albo wydruk z kodem QR) i może znaleźć fakturę w KSeF.
