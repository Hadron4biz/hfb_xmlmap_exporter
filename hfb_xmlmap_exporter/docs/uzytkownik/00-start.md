# KSeF w Odoo – od czego zacząć

Od 2026 roku faktury sprzedaży wystawiasz przez KSeF – państwowy system, przez który wysyła się
i odbiera faktury. Faktura jest wystawiona dopiero wtedy, gdy wyślesz ją do KSeF. Nabywca ją
otrzymuje, gdy KSeF nada jej numer.

W Odoo nadal tworzysz i zatwierdzasz fakturę tak jak dotąd. Dochodzą dwa przyciski w górnej części
faktury i panel **Historia komunikacji**, który pokazuje, na jakim etapie jest wysyłka.

## Gdzie na fakturze widać KSeF

![Zatwierdzona faktura sprzedaży z numerem KSeF: przyciski nad fakturą, Nr KSeF pod numerem i panel Historia komunikacji po prawej](img/faktura-ksef-cala.png)

| Co | Gdzie | Po co |
|---|---|---|
| Przyciski **Wymaga Weryfikacji**, **Zatwierdź wysłanie**, **Wyślij Teraz 🚀** | pasek przycisków nad fakturą | sprawdzenie i wysłanie faktury |
| Panel **Historia komunikacji** | po prawej stronie, obok numeru faktury | cztery kroki wysyłki: zielony = gotowe, czerwony = błąd – [Panel Historia komunikacji](01-panel-historia.md) |
| **Nr KSeF** | pod numerem faktury, po przyjęciu przez KSeF | dowód, że faktura jest w KSeF |
| Przycisk **Faktura KSeF** | pasek nad fakturą, obok **Dziennik Komunikacji** | podgląd faktury w takiej postaci, w jakiej jest w KSeF (PDF) |
| Zakładka **KSeF** | na dole faktury, obok **Pozycje faktury** | numer KSeF, data przesłania i inne dane z KSeF |

## Strony tej instrukcji

| Strona | Kiedy tu zajrzeć |
|---|---|
| [Panel Historia komunikacji](01-panel-historia.md) | Chcesz wiedzieć, co znaczą kroki i kolory w panelu na fakturze. |
| [Wysyłanie faktury sprzedaży do KSeF](02-wysylka.md) | Masz zatwierdzoną fakturę i chcesz ją wysłać do KSeF. |
| [Jak sprawdzić, że faktura dotarła do KSeF](03-czy-dotarla.md) | Chcesz się upewnić, że faktura jest w KSeF, pobrać UPO albo obejrzeć fakturę KSeF. |
| [Korekta faktury wysłanej do KSeF](05-korekta.md) | Na wysłanej fakturze jest pomyłka. |
| [Gdy KSeF nie działa – tryb offline](06-offline.md) | Wysyłka do KSeF nie przechodzi, a faktura jest potrzebna teraz. |
| [Zaliczka i faktura końcowa w sprzedaży](07-zaliczki-sprzedaz.md) | Klient płaci przed dostawą. |
| [Odtworzenie faktur sprzedaży z KSeF](08-odtworzenie-sprzedazy.md) | Zaczynasz pracę w nowej bazie Odoo, a faktury sprzedaży były wysyłane do KSeF wcześniej. |
| [Faktury zakupowe z KSeF](10-pobieranie-zakupow.md) | Szukasz faktur od dostawców. |
| [Sprawdzenie faktury zakupowej](11-sprawdzenie-zakupu.md) | Zatwierdzasz fakturę pobraną z KSeF. |
| [Zaliczka i faktura końcowa od dostawcy](12-zaliczki-zakup.md) | Dostałeś fakturę zaliczkową lub końcową. |
| [Korekta od dostawcy](13-korekta-od-dostawcy.md) | Dostawca przysłał korektę. |
| [Biała lista VAT i podzielona płatność (MPP)](14-biala-lista-mpp.md) | Przed zapłatą chcesz sprawdzić rachunek albo widzisz ostrzeżenie o białej liście lub MPP. |
| [Faktura VAT RR – zakup od rolnika ryczałtowego](15-faktura-vat-rr.md) | Kupujesz od rolnika ryczałtowego i wystawiasz fakturę VAT RR. |
| [Korekta faktury VAT RR](16-korekta-vat-rr.md) | Na fakturze VAT RR wysłanej do KSeF jest pomyłka. |
| [Coś nie działa](20-cos-nie-dziala.md) | Widzisz komunikat, czerwony krok albo brakuje przycisku. |
| [Słowniczek](90-slowniczek.md) | Nie wiesz, co znaczy słowo albo skrót. |

## Scenariusze – typowe sytuacje od początku do końca
| Scenariusz | Kiedy |
|---|---|
| [Zwykła sprzedaż – od faktury do UPO](30-scenariusz-sprzedaz.md) | Wystawiasz zwykłą fakturę sprzedaży. |
| [Faktura nie przechodzi weryfikacji](31-scenariusz-bledy-weryfikacji.md) | Weryfikacja pokazała błędy. |
| [Pomyłka na wysłanej fakturze](32-scenariusz-korekta.md) | Klient zgłasza błąd na fakturze, która jest w KSeF. |
| [Klient płaci zaliczkę przed dostawą](33-scenariusz-zaliczka-sprzedaz.md) | Wpłata przed dostawą, potem faktura końcowa. |
| [KSeF nie działa](34-scenariusz-awaria-ksef.md) | Awaria KSeF, a klient czeka na fakturę. |
| [Przyszła faktura od dostawcy](35-scenariusz-faktura-od-dostawcy.md) | Księgujesz fakturę zakupu z KSeF. |
| [Płacisz dostawcy zaliczkę](36-scenariusz-zaliczka-zakup.md) | Zaliczka i faktura końcowa w zakupach. |
| [Pomyłka dostawcy – korekta](37-scenariusz-korekta-od-dostawcy.md) | Faktura od dostawcy ma błąd. |
| [Zamknięcie miesiąca](38-scenariusz-zamkniecie-miesiaca.md) | Sprawdzasz, czy wszystkie faktury miesiąca są w KSeF. |
| [Nabywca pyta, czy faktura dotarła](39-scenariusz-nabywca-pyta.md) | Klient prosi o potwierdzenie albo nie widzi faktury. |



## Faktury KSeF w menu i na listach
- **Księgowość** → **Klienci** → **Faktury KSeF** – faktury sprzedaży wszystkich rodzajów KSeF (bez not
  technicznych przy korektach). **Księgowość** → **Dostawcy** → **Faktury KSeF** – faktury zakupu pobrane
  z KSeF. Obie pozycje są na początku menu, nad zwykłymi fakturami.
- Na listach faktur w wyszukiwarce są filtry **KSeF: VAT**, **KSeF: KOR**, **KSeF: ZAL**, **KSeF: ROZ** i
  pozostałe rodzaje, **KSeF: korekty (KOR, KOR_ZAL, KOR_ROZ)**, **Z numerem KSeF**, **Bez numeru KSeF**,
  **Odtworzone z KSeF** oraz grupowanie **Rodzaj faktury KSeF**.
  ![Menu Klienci: pozycja Faktury KSeF na początku, nad zwykłymi Fakturami](img/menu-faktury-ksef.png)
  ![Filtry KSeF w wyszukiwarce listy faktur: rodzaje faktur, korekty, z numerem i bez numeru KSeF, biała lista i MPP](img/filtry-ksef.png)
- Okna KSeF (np. korekta, wystawienie offline, import certyfikatów) mają u góry ramkę ze znakiem „?”
  i odnośnikiem **Dokumentacja →** do właściwej strony tej instrukcji.

> **Wskazówka:** Jeśli na fakturze nie widzisz panelu **Historia komunikacji**, faktura nie ma
> jeszcze ustawień KSeF. Zobacz [Wysyłanie faktury sprzedaży do KSeF](02-wysylka.md), część
> „Zanim zaczniesz”.

## Słowa, które spotkasz

| Słowo | Co znaczy |
|---|---|
| KSeF | Krajowy System e-Faktur – państwowy system, przez który wysyła się i odbiera faktury. |
| Numer KSeF | Numer nadany fakturze przez KSeF. Potwierdza, że faktura jest w systemie i nabywca ją otrzymał. |
| UPO | Urzędowe Poświadczenie Odbioru – potwierdzenie z KSeF, że faktura została przyjęta. Dokument do archiwum. |
| Weryfikacja | Sprawdzenie faktury przed wysłaniem, żeby KSeF jej nie odrzucił. |
