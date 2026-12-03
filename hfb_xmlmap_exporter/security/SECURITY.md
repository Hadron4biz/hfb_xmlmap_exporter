# Bezpieczeństwo modułu hfb_xmlmap_exporter (Odoo 18)

Dokument opisuje grupy użytkowników, prawa dostępu do modeli oraz zasady
postępowania z danymi wrażliwymi (certyfikaty, tokeny KSeF).

## Pliki

	security/
	├── security.xml          – kategoria, obszary uprawnień, grupy i reguły rekordów (ir.rule)
	└── ir.model.access.csv   – prawa dostępu do modeli (ir.model.access)

## Grupy użytkowników

Grupy są widoczne w formularzu użytkownika, w sekcji **XET / KSeF**.

| Grupa | Identyfikator | Obszar | Przeznaczenie |
|---|---|---|---|
| Administrator szablonów XET | `hfb_xmlmap_exporter.group_xml_export_admin` | Szablony XET | pełna konfiguracja szablonów i węzłów; dostęp do danych technicznych logów komunikacji |
| Wysyłka faktur do KSeF | `hfb_xmlmap_exporter.group_communication_log_reader` | Komunikacja KSeF | weryfikacja, wysyłka i śledzenie statusu faktur; odczyt logów komunikacji faktur (bez danych technicznych) |

Grupa **Wysyłka faktur do KSeF** dziedziczy grupę `base.group_user`.

Konfiguracja providerów (KSeF, LocalDir), typy i elementy XSD, kreator importu XSD
oraz pełny dostęp do logów komunikacji są zarezerwowane dla `base.group_system`
(administrator systemu).

## Prawa dostępu (ir.model.access.csv)

Oznaczenia operacji: `c` – tworzenie, `r` – odczyt, `u` – modyfikacja, `d` – usuwanie.

### Szablony XET

| Model | Użytkownik (`base.group_user`) | Administrator szablonów XET |
|---|---|---|
| `xml.template.exporter` | r | crud |
| `xml.export.template` | r | crud |
| `xml.export.node` | r | crud |
| `xml.export.namespace` | r | crud |

### Kreatory

| Model | Grupa | Operacje |
|---|---|---|
| `xml.template.name.wizard` | `base.group_user` | cr |
| `xml.template.xsd.upload.wizard` | `base.group_user` | cr |
| `ksef.certificate.import.wizard` | `base.group_user` / `base.group_system` | cru / crud |
| `xml.xsd.import.wizard`, `xml.xsd.import.line` | `base.group_system` | crud |
| `xml.template.import_json.wizard` | `base.group_system` | crud |

### Walidacja i XSD

| Model | Grupa | Operacje |
|---|---|---|
| `xml.validation.log` | `base.group_user` / `base.group_system` | r / crud |
| `xml.xsd.type`, `xml.xsd.element` | `base.group_system` | crud |

### Komunikacja

| Model | Grupa | Operacje |
|---|---|---|
| `communication.log` | `base.group_system` | crud |
| `communication.log` | Wysyłka faktur do KSeF | r |
| `ir.model` | Wysyłka faktur do KSeF | r |
| `communication.provider` | `base.group_system` | crud |
| `communication.provider` | `base.group_user` | r |
| `communication.provider.ksef`, `communication.provider.localdir`, `communication.provider.ksef.offline` | `base.group_system` / `base.group_user` | crud / r |
| `ksef.gtu` | `base.group_user` / `base.group_system` | r / crud |

## Reguły rekordów (ir.rule)

| Reguła | Model | Grupa | Domena |
|---|---|---|---|
| `rule_communication_log_account_move_read` | `communication.log` | Wysyłka faktur do KSeF | logi faktur (`document_model = account.move`) z firm użytkownika, tylko odczyt |
| `rule_communication_provider_read` | `communication.provider` | `base.group_user` | firmy użytkownika, tylko odczyt |
| `rule_communication_log_system_full` | `communication.log` | `base.group_system` | bez ograniczeń |

## Dane wrażliwe

### Gdzie są przechowywane

| Dane | Pole | Dostęp |
|---|---|---|
| Certyfikaty AUTH i SIGN (.p12) | `auth_keystore_p12`, `sign_keystore_p12` (załączniki) | konfiguracja providera – administrator systemu |
| Hasła do certyfikatów | `auth_keystore_password`, `sign_keystore_password` | `groups="base.group_system"` |
| Klucz i token JET API | `jet_api_key`, `jet_api_token` | `groups="base.group_system"` |
| Tokeny dostępowe KSeF | `ksef_access_token`, `ksef_refresh_token` i pokrewne w `communication.log` | `groups="base.group_system"` |
| Treść żądań i odpowiedzi API | `payload_request`, `payload_response`, `payload_context` | zakładki techniczne logu – tylko Administrator szablonów XET |

### Maskowanie

Moduł maskuje tokeny KSeF, certyfikaty, hasła i klucze API (`***`) w:

- logu serwera Odoo,
- plikach diagnostycznych klienta Java (`/tmp/odoo_ksef_debug`, tworzone wyłącznie
  przy poziomie logowania `DEBUG`, z uprawnieniami `0600`),
- polu `payload_request` (podgląd treści żądania w logu komunikacji).

Pole `payload_response` nie jest maskowane, ponieważ moduł odczytuje z niego tokeny
w kolejnych krokach procesu.

Funkcje maskujące znajdują się w `models/ksef_secrets.py` (`mask_secrets`,
`mask_text`, `safe_json`). Nowy kod, który loguje odpowiedzi API lub dane
konfiguracyjne, powinien z nich korzystać.

## Zalecenia

### Dla administratorów

- Grupę **Administrator szablonów XET** przydzielaj tylko zaufanym osobom – daje wgląd
  w dane techniczne komunikacji.
- Użytkownikom wysyłającym faktury przydzielaj grupę **Wysyłka faktur do KSeF**.
- Nie włączaj na stałe poziomu `DEBUG` na produkcji; po zakończeniu diagnozy usuń
  katalog `/tmp/odoo_ksef_debug`.
- Jeżeli log serwera lub pliki diagnostyczne mogły trafić do osób trzecich, wykonaj
  ponowne uwierzytelnienie w KSeF (nowe tokeny), a w razie potrzeby zmień hasła
  certyfikatów.
- Hasła i pliki certyfikatów przechowuj poza repozytorium.

### Dla programistów

- Nie loguj tokenów, certyfikatów, haseł ani pełnych odpowiedzi API – używaj
  funkcji z `models/ksef_secrets.py`.
- Nowe pola z danymi wrażliwymi oznaczaj `groups="base.group_system"`.
- Używaj `sudo()` tylko tam, gdzie jest to konieczne – omija prawa dostępu.

## Wiele firm

Reguły rekordów dla `communication.provider` i odczytu `communication.log` przez grupę
**Wysyłka faktur do KSeF** ograniczają dostęp do firm użytkownika (`company_ids`).
Szablon XET (`xml.export.template`) ma wymagane pole **Firma** (`company_id`),
ale dla szablonów nie ma reguły rekordów ograniczającej firmę – użytkownik widzi
szablony wszystkich firm w bazie.

## Powiązana dokumentacja

- [Bezpieczeństwo w Odoo – dokumentacja dla programistów](https://www.odoo.com/documentation/master/developer/reference/backend/security.html)
