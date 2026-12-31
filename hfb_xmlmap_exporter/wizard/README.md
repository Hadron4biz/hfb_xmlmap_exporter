# wizard/

Kreatory (TransientModel) modułu.

| Plik | Model | Przeznaczenie |
|---|---|---|
| `wizard_xsd_schema.py` | `xml.xsd.schema.wizard`, `xml.xsd.schema.wizard.line` | **Import schematu XSD** (Kreatory) i **Wgraj / Aktualizuj schemat XSD** (formularz szablonu): plik XSD → szablon XET z plikami zależnymi, typami i strukturą; aktualizacja z przeniesieniem mapowań. Pobieranie plików zależnych: tylko publiczne adresy http(s), bez danych logowania, do 3 przekierowań i 10 MB na plik. |
| `wizard_template_import_json.py` | `xml.template.import_json.wizard` | **Import szablonu XET JSON** (Kreatory). |
| `ksef_certificate_import_wizard.py` | `ksef.certificate.import.wizard` | Import certyfikatu KSeF. |
| `ksef_token_odnow_wizard.py` | `ksef.token.odnow.wizard` | Odnowienie tokenu KSeF. |
| `ksef_korekta_wizard.py` | `ksef.korekta.wizard` | Korekta KSeF – ustawienia korekty. |
| `ksef_offline_wizard.py` | `ksef.offline.wizard`, `ksef.korekta.techniczna.wizard` | Wystawienie faktury w trybie OFFLINE, korekta techniczna faktury offline. |
| `ksef_wysylka_wizard.py` | `ksef.wysylka.wizard` | Wysyłka w czasie niedostępności lub awarii KSeF (Latarnia). |
| `ksef_odtworzenie_sprzedazy_wizard.py` | `ksef.odtworzenie.sprzedazy.wizard` | Odtworzenie faktur sprzedaży z KSeF. |

Nazwa szablonu: `odoo-<wersja Odoo>-<system>-<wersja systemu>-<dokument>-<wersja szablonu>`
(np. `odoo-20.0-fa_rr-1-bill-1.0.0`) – podpowiadana przez kreator importu schematu, opis w `docs/szablony-xet.md`.
