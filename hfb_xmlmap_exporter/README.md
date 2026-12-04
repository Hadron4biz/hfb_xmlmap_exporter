# 🧩 eXtensible Exchange Template (XET)
## Base Provider dla Odoo 18

🌐 **Strona projektu:** [ksef.odoo.com](https://ksef.odoo.com/)

## 📌 Opis projektu

**eXtensible Exchange Template (XET)** to generyczny, oparty o schematy **XSD** silnik wymiany danych dla Odoo, umożliwiający:

- mapowanie pól modeli Odoo do struktur XML,
- generowanie dokumentów XML zgodnych z XSD,
- import danych z XML do modeli Odoo,
- walidację strukturalną dokumentów,
- komunikację z systemami zewnętrznymi poprzez wymienne providery.

Celem projektu jest **rozszycie na warstwy**:
- struktury danych (XSD),
- logiki mapowania (XET),
- mechanizmu komunikacji (provider).

Dzięki temu możliwe jest budowanie integracji **bez trwałego powiązania logiki biznesowej z jednym formatem lub jednym systemem zewnętrznym**.

---

## 🚀 Kluczowe możliwości

- 📤 eksport XML sterowany schematem XSD,
- 📥 import XML → modele Odoo,
- ✅ walidacja XML względem XSD,
- 🔀 warunkowe renderowanie węzłów,
- 🔁 obsługa pętli (one2many / many2many),
- 🔢 pełna kontrola kolejności elementów (sequence),
- 🔌 warstwa komunikacji niezależna od formatu danych,
- 🧾 rejestrowanie komunikacji i walidacji,
- 🖨️ wizualizacja UPO w postaci PDF,
- 🧩 zarządzanie szablonami i XSD z poziomu UI.

---

## 🏗️ Architektura rozwiązania

## 🧠 1. Silnik XET (Core)

Warstwa odpowiedzialna za definicję struktury danych i mapowanie:

- definicje szablonów XML,
- drzewa węzłów XML zgodne z XSD,
- kolejność elementów (sequence),
- warunki występowania węzłów,
- eksport i import danych,
- walidację oraz diagnostykę.

**Modele bazowe:**
- `xml_template`
- `xml_export_template`
- `xml_validation_log`
- `xml_xsd_import_wizard`

---

## 🔄 2. Framework komunikacyjny

Warstwa pośrednia pomiędzy silnikiem XET a systemami zewnętrznymi:

- wspólny interfejs providerów,
- logi komunikacji i operacji,
- obsługa zadań cyklicznych (cron),
- kanały komunikacyjne.

**Modele:**
- `communication_provider`
- `communication_log`

---

## 🔌 3. Providery (integracje)

Specjalizowane implementacje dziedziczące po bazowym providerze:

- 📁 **LocalDir** – provider referencyjny i testowy,
- 🇵🇱 **KSeF** – integracja z Krajowym Systemem e-Faktur (FA(3), KSeF 2.0),
- 🌍 **PEPPOL / PowerOffice** – providery przygotowane strukturalnie do dalszego rozwoju.

Nowe integracje mogą być dodawane **bez modyfikacji silnika XET**.

---

## 🧾 4. Integracja biznesowa

Modele wykorzystujące warstwę komunikacyjną:

- wysyłka i odbiór faktur,
- przetwarzanie dokumentów przychodzących,
- wizualizacja UPO w formacie PDF.

---

## 🇵🇱 Integracja KSeF (provider referencyjny)

Provider **KSeF** prezentuje pełne możliwości architektury XET:

- generowanie faktur FA(3) na podstawie oficjalnych XSD,
- import faktur przychodzących do `account.move`,
- obsługa sesji i komunikacji z KSeF,
- przetwarzanie oraz wizualizacja UPO,
- wyraźne oddzielenie kryptografii od runtime Odoo.

⚠️ **Uwaga**  
Skrypty bash i certyfikaty zawarte w repozytorium mają charakter **narzędzi integracyjnych / developerskich** i **nie są wymagane** do działania samego modułu Odoo. Klient Java (backend **Java Client**) jest osobnym projektem: [xet-ksef-java-client](https://github.com/Hadron4biz/xet-ksef-java-client).

---

## 🖥️ Interfejs użytkownika

Moduł udostępnia kompletne UI do:

- zarządzania szablonami XET i węzłami XML,
- importu i analizy schematów XSD,
- importu i eksportu szablonów (JSON / XET),
- konfiguracji providerów i kanałów komunikacji,
- przeglądania logów komunikacji i walidacji,
- uruchamiania operacji ręcznych i cyklicznych.

---

## ⚙️ Wymagania

- 🧩 Odoo 18
- 🐍 Python w wersji wymaganej przez Odoo 18 oraz biblioteki z `requirements.txt`
- 🗄️ PostgreSQL

**Opcjonalnie (zależnie od providera):**
- ☕ Java 17 – tylko dla backendu **Java Client** (patrz [JAVA-CLIENT.md](JAVA-CLIENT.md)),
- 🔐 certyfikaty KSeF (.p12) z aplikacji Ministerstwa Finansów lub token.

---

## 📦 Instalacja

1. Umieść moduł w katalogu `addons` Odoo i zainstaluj zależności: `pip install -r requirements.txt`.
2. Zaktualizuj listę aplikacji.
3. Zainstaluj **eXtensible Exchange Template – Base Provider**.
4. Zaimportuj szablon z `templates/` (**XET Provider → Kreatory → Import szablonu XET JSON**) i skonfiguruj
   providera: wskaż ten szablon jako **Szablon eksportu faktur** (rekord providera) oraz **Szablon importu
   faktur** (konfiguracja KSeF / LocalDir). Szablon eksportu trafia na nowe faktury sprzedaży automatycznie.

Pełna instrukcja: [USER_GUIDE.md](USER_GUIDE.md).

---

## 📊 Status projektu

- 🟢 silnik XET – **stabilny**
- 🟢 framework komunikacji – **stabilny**
- 🟢 provider LocalDir – **stabilny**
- 🟡 provider KSeF – **zaawansowany / aktywnie rozwijany**
- 🔧 kolejne providery – **gotowe do rozszerzeń**

---

## 📚 Dokumentacja

**Użytkowanie i wdrożenie**
- [USER_GUIDE.md](USER_GUIDE.md) – instrukcja instalacji, konfiguracji i pracy z modułem,
- [INSTALLATION.md](INSTALLATION.md) – skrypt weryfikacji środowiska,
- [JAVA-CLIENT.md](JAVA-CLIENT.md) – klient Java: wymagania modułu; kod i instrukcja w osobnym projekcie [xet-ksef-java-client](https://github.com/Hadron4biz/xet-ksef-java-client),
- [docs/przygotowanie-certyfikatow.md](docs/przygotowanie-certyfikatow.md) – certyfikaty KSeF (.p12),
- [tests/README.md](tests/README.md) – testy automatyczne, GitLab CI i runner,
- [docs/szablony-xet.md](docs/szablony-xet.md) – konwencja nazw szablonów XET,
- [docs/pola_podatkow.md](docs/pola_podatkow.md) – podatki KSeF (nazwy z `TStawkaPodatku`) i węzły podsumowania VAT w szablonie.

**Architektura i bezpieczeństwo**
- [ARCHITECTURE.md](ARCHITECTURE.md) – warstwy modułu i przepływ komunikacji,
- [security/SECURITY.md](security/SECURITY.md) – grupy, prawa dostępu, dane wrażliwe,
- [reports/README_KSEF_REPORTS.md](reports/README_KSEF_REPORTS.md) – raport PDF faktury FA(3),
- [wizard/README.md](wizard/README.md) – kreator nazwy szablonu.

**Dla zespołów wdrożeniowych**
- [docs/about.md](docs/about.md) – XET z perspektywy biznesowej,
- [docs/xet-dla-wdrozeniowcow.md](docs/xet-dla-wdrozeniowcow.md) – podsumowanie dla zespołów wdrożeniowych,
- [docs/onboarding_konsultant.md](docs/onboarding_konsultant.md) – wprowadzenie dla konsultanta,
- [docs/onboarding-FAQ.md](docs/onboarding-FAQ.md) – najczęstsze pytania,
- [docs/business-role.md](docs/business-role.md) – role w projektach XET.

**Projekt**
- [docs/changelog.md](docs/changelog.md) – historia zmian,
- [CONTRIBUTING.md](CONTRIBUTING.md) – zasady współpracy,
- [AUTHOR.md](AUTHOR.md) – od autora.


![AI Ready](static/description/AI-Ready-optimized.png)

---

## 📄 Licencja

AGPL-3  
© 2014–2027 Hadron for business sp. z o.o.  
[ksef.odoo.com](https://ksef.odoo.com/)

