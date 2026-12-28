# Od autora

XET Base powstał, bo jesienią 2025 r. brakowało uniwersalnego narzędzia do wysyłki i odbioru faktur
przez KSeF 2.0 w Odoo. Przepisy podatkowe w Polsce zmieniają się często, zmienia się też samo Odoo.
Dlatego od początku chciałem, aby zmiana struktury dokumentu była zmianą konfiguracji, a nie kodu.

## Format XET

Tak powstał XET – format szablonów, które łączą strukturę opisaną schematem XSD z danymi w Odoo.
Szablon określa dla każdego elementu XML jego miejsce w dokumencie, warunek użycia, sposób ustalenia
wartości i reguły walidacji. Szablony można eksportować, importować i przenosić między instancjami,
a więc także wymieniać się nimi między zespołami wdrożeniowymi.

## Otwarty kod

XET Base jest i pozostaje projektem open source, na licencji AGPL-3.

Moduł, który wysyła faktury do systemu państwowego, powinien dać się sprawdzić. Każdy może przeczytać,
co dokładnie trafia do KSeF, uruchomić moduł u siebie, dostosować go i rozwijać dalej na zasadach licencji.
Firma, która go używa, nie jest uzależniona od jednego dostawcy.

Zgłoszenia błędów, uwagi i propozycje zmian są mile widziane:
https://github.com/Hadron4biz/hfb_xmlmap_exporter

Nazwy „XET” i „Hadron for Business” są zastrzeżonymi znakami towarowymi. Zakres licencji opisują
nagłówki plików źródłowych.

## Wersja 2.x

Wersja 2.x jest rozwijana dla Odoo 18, 19 i 20. Obejmuje między innymi:

- wysyłkę i import faktur FA(3) oraz UPO,
- logowanie certyfikatem albo tokenem KSeF,
- tryby offline z kodami QR, terminami dosłania i stanem KSeF z Latarni,
- import listą i paczkami, z filtrem rodzajów faktur i dostawców,
- odtwarzanie faktur sprzedaży z KSeF,
- korekty, faktury zaliczkowe i rozliczeniowe oraz wiele podmiotów trzecich,
- weryfikację rachunków na białej liście VAT.

KSeF jest pierwszym zastosowaniem formatu XET, ale nie jedynym możliwym. Ten sam mechanizm może służyć
do wymiany innych dokumentów XML i EDI.

Andrzej Wiśniewski
