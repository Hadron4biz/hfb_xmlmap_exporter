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
| Rolnik ryczałtowy | Rolnik, który nie rozlicza VAT; kupujący od niego wystawia fakturę VAT RR i płaci mu zryczałtowany zwrot podatku. |
| ZZP | Zryczałtowany zwrot podatku – kwota (7% albo 6,5% wartości), którą nabywca płaci rolnikowi ryczałtowemu ponad wartość produktów. |
| Biała lista VAT | Wykaz podatników VAT Ministerstwa Finansów z ich rachunkami bankowymi. Przed zapłatą większej faktury sprawdza się, czy rachunek z faktury jest na tej liście. |
| Identyfikator zapytania MF | Kod zwracany przez Ministerstwo Finansów przy sprawdzeniu na białej liście – dowód, że i kiedy rachunek był sprawdzony. |
| MPP | Mechanizm podzielonej płatności – zapłata z podziałem na kwotę netto i VAT (komunikat przelewu VAT). Obowiązkowy dla faktur powyżej 15 000 zł z towarami lub usługami z zał. 15. |
| Zał. 15 | Załącznik nr 15 do ustawy o VAT – lista towarów i usług objętych obowiązkową podzieloną płatnością. |
| **VAT** | Zwykła faktura. |
| **KOR** | Faktura korygująca – poprawia wcześniejszą fakturę wysłaną do KSeF. |
| **ZAL** | Faktura zaliczkowa – na wpłatę otrzymaną przed dostawą. |
| **ROZ** | Faktura końcowa (rozliczeniowa) – po dostawie, rozlicza wcześniejsze zaliczki. |
| **KOR_ZAL**, **KOR_ROZ** | Korekta faktury zaliczkowej albo końcowej. |
| **VAT_RR** | Faktura VAT RR – wystawia ją nabywca produktów rolnych lub usług rolniczych od rolnika ryczałtowego. |
| **KOR_VAT_RR** | Faktura korygująca VAT RR. |
| Szablon eksportu | Ustawienie na fakturze (pole **Szablon eksportu XML**), które mówi Odoo, jak przygotować fakturę dla KSeF. Administrator wskazuje je raz w ustawieniach; Odoo wstawia je na nowe faktury sprzedaży, duplikaty i korekty samo. |
| Faktura odtworzona z KSeF | Faktura sprzedaży wysłana do KSeF wcześniej (z innego systemu albo poprzedniej bazy) i zapisana w Odoo na podstawie KSeF – filtr **Odtworzone z KSeF** na liście faktur. |
| Dziennik Komunikacji | Przycisk nad fakturą – pełna historia wymiany z KSeF. Przydaje się administratorowi przy zgłoszeniu problemu. |
