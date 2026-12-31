=============================================
XET Base – KSeF 2.0, XML i EDI dla Odoo 20
=============================================

Moduł ``hfb_xmlmap_exporter`` (XET Base) – konfigurowalne szablony XML zamiast
jednorazowych integracji: wystawianie i wysyłka faktur do KSeF 2.0, UPO, import
faktur zakupowych, eksport i import XML przez katalog.

Strona projektu: https://ksef.odoo.com/

Kod źródłowy i dokumentacja: https://github.com/Hadron4biz/hfb_xmlmap_exporter


Najważniejsze funkcje
=====================

- faktury FA(3) do KSeF 2.0: wysyłka, status, UPO, numer KSeF na fakturze,
  kod QR, tryb offline,
- korekty, faktury zaliczkowe i rozliczeniowe,
- faktury VAT RR (FA_RR) wystawiane przez nabywcę produktów rolnych,
- import faktur zakupowych z KSeF i z katalogu (provider LocalDir),
- wydruk faktury z danych XML KSeF,
- biała lista VAT (API Ministerstwa Finansów) i ostrzeżenia MPP,
- szablony XET oparte na schematach XSD – mapowanie pól Odoo na węzły XML,
  walidacja XSD, import i eksport szablonów.


Wymagania
=========

- Odoo 20,
- biblioteki Python z pliku ``requirements.txt`` modułu,
- dostęp do KSeF: certyfikat (.p12) z aplikacji Ministerstwa Finansów
  albo token KSeF.


Instalacja
==========

1. Umieść katalog modułu w ``addons_path`` Odoo i zainstaluj zależności::

      pip install -r requirements.txt

2. Zaktualizuj listę aplikacji i zainstaluj moduł **XET Base**.
3. Zaimportuj szablon z katalogu ``templates/``
   (**XET Base → Kreatory → Import szablonu XET JSON**).
4. Skonfiguruj providera KSeF: wskaż szablon eksportu i importu faktur,
   środowisko KSeF oraz certyfikat albo token.

Szczegóły: instrukcja ``USER_GUIDE.md`` w katalogu modułu.


Dokumentacja
============

Po instalacji dokumentacja użytkownika (wysyłka faktury, UPO, korekty,
zaliczki, import zakupów, biała lista, co zrobić przy błędzie) jest dostępna
w module: przycisk **Instrukcja użytkownika** w opisie modułu (Aplikacje)
oraz linki **Dokumentacja →** w oknach wysyłki, korekty i trybu offline
i w ustawieniach białej listy VAT.

Dokumentacja w repozytorium:

- ``USER_GUIDE.md`` – instalacja, konfiguracja i praca z modułem,
- ``ARCHITECTURE.md`` – warstwy modułu i przepływ komunikacji,
- ``security/SECURITY.md`` – grupy, prawa dostępu, dane wrażliwe,
- ``docs/onboarding_konsultant.md`` – wprowadzenie dla konsultanta wdrożeniowego,
- ``docs/onboarding-FAQ.md`` – najczęstsze pytania,
- ``docs/changelog.md`` – historia zmian.


Licencja i autor
================

Licencja: AGPL-3.

Hadron for Business sp. z o.o. – https://ksef.odoo.com/
