# Słowniczek

| Słowo | Co znaczy |
|---|---|
| KSeF | Krajowy System e-Faktur – państwowy system, przez który wysyła się i odbiera faktury. |
| Numer KSeF (**Nr KSeF**) | Numer nadany fakturze przez KSeF. Faktura sprzedaży z numerem KSeF jest wystawiona i otrzymana przez nabywcę. |
| UPO | Urzędowe Poświadczenie Odbioru – potwierdzenie z KSeF, że faktura została przyjęta. Dokument do archiwum. |
| Weryfikacja | Sprawdzenie faktury w Odoo przed wysłaniem, żeby KSeF jej nie odrzucił. |
| Panel **Historia komunikacji** | Cztery kroki wysyłki faktury na formularzu: weryfikacja, wysłanie, przyjęcie przez KSeF, UPO. |
| **Status obsługi** | Kolumna na liście faktur: na jakim etapie jest wysyłka albo czy faktura została pobrana z KSeF. |
| Tryb offline | Wystawienie faktury, gdy KSeF nie działa. Nabywca dostaje wydruk z kodem QR, a fakturę trzeba dosłać do KSeF w terminie. |
| Kod QR | Kod na wydruku faktury, którym każdy może sprawdzić fakturę w KSeF. |
| **VAT** | Zwykła faktura. |
| **KOR** | Faktura korygująca – poprawia wcześniejszą fakturę wysłaną do KSeF. |
| **ZAL** | Faktura zaliczkowa – na wpłatę otrzymaną przed dostawą. |
| **ROZ** | Faktura końcowa (rozliczeniowa) – po dostawie, rozlicza wcześniejsze zaliczki. |
| **KOR_ZAL**, **KOR_ROZ** | Korekta faktury zaliczkowej albo końcowej. |
| Szablon eksportu | Ustawienie na fakturze (pole **Szablon eksportu XML**), które mówi Odoo, jak przygotować fakturę dla KSeF. Administrator wskazuje je raz w ustawieniach; Odoo wstawia je na nowe faktury sprzedaży, duplikaty i korekty samo. |
| Dziennik Komunikacji | Przycisk nad fakturą – pełna historia wymiany z KSeF. Przydaje się administratorowi przy zgłoszeniu problemu. |
