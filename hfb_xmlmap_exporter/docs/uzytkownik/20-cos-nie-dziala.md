# Coś nie działa

Znajdź w tabeli to, co widzisz na ekranie. Komunikaty są zapisane tak, jak pokazuje je Odoo
(fragment w miejscu „…” zależy od faktury). Jeśli Twojej sytuacji tu nie ma, zgłoś ją
administratorowi – podaj numer faktury, treść komunikatu i godzinę.

## Na fakturze czegoś brakuje
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Brak panelu **Historia komunikacji** i przycisków KSeF | Faktura nie ma ustawień KSeF – administrator nie ustawił szablonu eksportu, który Odoo wstawia na nowe faktury. | Zgłoś administratorowi. Do czasu poprawki wybierz w polu **Szablon eksportu XML** (zakładka **Szablon Eksportu**) wpis, który wskaże. |
| Brak przycisku **Zatwierdź wysłanie** | Weryfikacja nie była wykonana albo wykryła błędy – albo faktura była już wysłana. | Kliknij **Wymaga Weryfikacji**. Jeśli faktura była wysłana, sprawdź ją: [Czy faktura dotarła](03-czy-dotarla.md). |
| Brak przycisku **Faktura KSeF** | Faktura nie ma jeszcze numeru KSeF. | Poczekaj na przyjęcie przez KSeF i odśwież stronę. |
| Brak **Nr KSeF** pod numerem faktury | KSeF jeszcze nie przyjął faktury. Bez numeru faktura nie jest wystawiona. | Sprawdź [panel Historia komunikacji](01-panel-historia.md). |

## Komunikaty przy weryfikacji i wysyłce
| Komunikat | Co to znaczy | Co zrobić | Zgłoś administratorowi, gdy… |
|---|---|---|---|
| „Przypisz szablon XET dla tego dokumentu.” albo „Nie przypisano szablonu eksportu XML.” | Faktura nie ma ustawień KSeF. | Wybierz wpis w polu **Szablon eksportu XML** (zakładka **Szablon Eksportu**). | zawsze – Odoo powinno wstawiać szablon samo; brak oznacza niedokończone ustawienia. |
| „Nabywca … ma ten sam NIP co sprzedawca …” | Nabywcą jest Twoja firma. Takiej faktury nie wysyła się do KSeF. | Sprawdź, czy wybrano właściwego klienta. | klient jest właściwy, a komunikat wraca. |
| Lista błędów po **Wymaga Weryfikacji**, przycisk **Błędy Weryfikacji POWTÓRZ** | Faktura ma braki, przez które KSeF by jej nie przyjął (np. NIP, adres, stawka VAT). | Popraw fakturę według listy i kliknij **Błędy Weryfikacji POWTÓRZ**. Listę znajdziesz też na zakładce **Szablon Eksportu** w **Historia walidacji**. | błąd dotyczy danych, których nie możesz zmienić. |
| „Wybrany szablon XML nie ma przypisanego provider'a.” | Ustawienia KSeF nie są dokończone. | – | zawsze. |
| „Brak skonfigurowanego providera KSeF dla tej firmy.” | Połączenie z KSeF nie jest ustawione dla Twojej firmy. | – | zawsze. |
| „Nie udało się wygenerować pliku XML z szablonu.” albo „Błąd podczas generowania XML: …” | Odoo nie potrafiło przygotować faktury dla KSeF. | – | zawsze – podaj pełną treść komunikatu. |
| „Faktura została już skutecznie wysłana do KSeF.” | Faktura jest już w KSeF. | Nie wysyłaj jej ponownie. Sprawdź **Nr KSeF**. | – |

## Komunikaty przy UPO i podglądzie
| Komunikat | Co to znaczy | Co zrobić |
|---|---|---|
| „Faktura nie posiada numeru KSeF.” | KSeF jeszcze nie przyjął faktury. | Sprawdź [panel Historia komunikacji](01-panel-historia.md). |
| „Brak załącznika UPO.” | Faktura jest w KSeF, ale Odoo nie ma jeszcze potwierdzenia. | Kliknij **Pobierz UPO** w panelu **Historia komunikacji**. |
| „Nie znaleziono w KSeF sesji wysyłki faktury …” (po **Pobierz UPO**) | Faktura została wysłana do KSeF z innego systemu albo przez inny podmiot. UPO jest w systemie, z którego ją wysłano. | Poproś o UPO tam, skąd faktura była wysyłana. |
| „KSeF odmówił dostępu (… HTTP 403). …” (po **Pobierz UPO**) | Połączenie z KSeF nie ma uprawnienia do odczytu wysyłek. | Zgłoś administratorowi – token KSeF potrzebuje uprawnienia podanego w komunikacie. |
| „Limit KSeF – spróbuj po …” | KSeF chwilowo ogranicza liczbę zapytań. | Kliknij ponownie po podanej godzinie. |
| „Faktura nie ma daty przesłania do KSeF …” | Odoo nie wie, kiedy faktura trafiła do KSeF, więc nie znajdzie potwierdzenia. | Zgłoś administratorowi. |
| „Nie znaleziono pliku XML KSeF dla tej faktury.” | Odoo nie ma zapisanej treści faktury z KSeF. | Zgłoś administratorowi. |
| „Ta faktura nie ma wygenerowanego kodu QR KSeF.” | Wydruk z kodem QR wymaga wcześniejszego przygotowania kodu. | Zgłoś administratorowi. |

## Biała lista VAT i MPP
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Żółta ramka **Biała lista VAT:** nad fakturą | Kwota przekracza próg, a rachunek nie jest potwierdzony na białej liście (albo faktura nie ma rachunku). | Wybierz rachunek i kliknij **Sprawdź na białej liście** – [Biała lista VAT i MPP](14-biala-lista-mpp.md). |
| Żółta ramka **MPP:** nad fakturą | Pozycje z zał. 15 powyżej progu bez oznaczenia podzielonej płatności. | Sprzedaż: ustaw MPP na zakładce **KSeF**; zakup: zapłać w podzielonej płatności. |
| **Błąd sprawdzenia** z komunikatem o braku połączenia z Ministerstwem | Odoo nie połączyło się z Ministerstwem Finansów. | Spróbuj później; jeśli wraca – zgłoś administratorowi. |
| Faktura sprzedaży bez rachunku, choć firma ma rachunek | Rachunek dodano po utworzeniu faktury. | Wybierz go w polu **Bank Odbiorcy** (zakładka **Inne informacje**). |

## Czerwony krok w panelu
Opis każdego czerwonego kroku i co zrobić: [Panel Historia komunikacji](01-panel-historia.md#co-zrobić-gdy-krok-jest-czerwony).

> **Ważne:** Gdy wysyłka się nie udała, nie wystawiaj drugiej faktury na tę samą sprzedaż. Najpierw ustal z administratorem, czy pierwsza faktura nie trafiła jednak do KSeF.
