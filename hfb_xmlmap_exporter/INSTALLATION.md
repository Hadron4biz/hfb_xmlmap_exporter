# Weryfikacja środowiska – skrypt `sprawdz-po-instalacji.py`

Skrypt sprawdza system operacyjny, zasoby, Javę, strukturę modułu, pakiety Python
i biblioteki systemowe. Uruchamiaj go z katalogu modułu.
Pełny opis instalacji: [USER_GUIDE.md](USER_GUIDE.md).

> Odoo uruchomione jako usługa systemd z `PrivateTmp=true` widzi własny `/tmp`.
> Jeżeli provider LocalDir ma korzystać z katalogów w `/tmp` serwera, ustaw
> `PrivateTmp=false` – zob. USER_GUIDE, sekcja „Usługa systemd i katalog `/tmp`”.

## Pełna weryfikacja dla trybu host
	python3 sprawdz-po-instalacji.py . --mode host

## Weryfikacja dla odoo.sh
	python3 sprawdz-po-instalacji.py . --mode odoo.sh

## Generowanie requirements.txt
	python3 sprawdz-po-instalacji.py . --mode host --generate-requirements

## Zapis raportu do pliku
	python3 sprawdz-po-instalacji.py . --mode host --save-report raport.json

## Raport w formacie JSON
	python3 sprawdz-po-instalacji.py . --mode host --output json

## Pominięcie dodatkowych lokalnych modułów
	python3 sprawdz-po-instalacji.py . --mode host --ignore my_custom_module --ignore another_module
