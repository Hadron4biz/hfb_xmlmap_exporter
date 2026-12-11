# Klient Java dla integracji z KSeF 2.0

Moduł `hfb_xmlmap_exporter` (XET Base) komunikuje się z API KSeF 2.0 na jeden z dwóch sposobów
(pole **KSeF API Backend** w konfiguracji providera):

- **Java Client** – zestaw plików JAR zbudowanych na bazie oficjalnego SDK Ministerstwa Finansów
  (`pl.akmf.ksef-sdk:ksef-client`),
- **Python HTTP Client** – klient wbudowany w moduł, bez zależności od Javy.

Jeżeli korzystasz z backendu Python, nie musisz instalować Javy ani klienta Java.

## Osobny projekt

Klient Java jest rozwijany jako **osobny projekt**:

**https://github.com/Hadron4biz/xet-ksef-java-client**

Tam znajdziesz kod źródłowy, instrukcję instalacji Javy, budowania i instalacji plików JAR,
testowania oraz rozwiązywania problemów. Moduł nie zawiera kodu źródłowego klienta.

**Gotowe pliki JAR** (bez budowania, wystarczy Java 17) z sumami SHA-256 są w wydaniach projektu:
[Releases](https://github.com/Hadron4biz/xet-ksef-java-client/releases) – aktualne wydanie
[v2.0.0](https://github.com/Hadron4biz/xet-ksef-java-client/releases/tag/v2.0.0). Instrukcja
pobrania i instalacji:
[README, punkt 5](https://github.com/Hadron4biz/xet-ksef-java-client/tree/2.0#5-instalacja-na-serwerze-odoo).

## Kiedy potrzebny jest klient Java

Oba backendy komunikują się z KSeF tak samo: uwierzytelniają się podpisem XAdES certyfikatem
**AUTH** (`/auth/xades-signature`), a faktury wysyłają w sesji z szyfrowaniem AES. Do typowej
pracy (wysyłka faktur, UPO, import faktur zakupowych) wystarcza backend **Python**.

Klient Java warto wybrać, gdy:

- chcesz korzystać z **oficjalnego SDK Ministerstwa Finansów**,
- potrzebujesz **drugiej implementacji** komunikacji z KSeF – przy problemie z jednym backendem
  można przełączyć się na drugi, o ile problem go nie dotyczy.

### Certyfikaty AUTH i SIGN

- **AUTH** – wymagany przez oba backendy (uwierzytelnienie XAdES).
- **SIGN** – **nieużywany.** Jeśli jest wgrany, moduł przekazuje go klientowi Java, ale klient go nie odczytuje;
  KSeF 2.0 nie przewiduje podpisywania dokumentów drugim certyfikatem. Drugi typ certyfikatu KSeF –
  `Offline` – służy wyłącznie do kodu QR II na fakturach wystawianych w trybie offline
  (dokumentacja KSeF: certyfikaty KSeF, kody QR).

Kreator **Importuj certyfikaty** (od 2.57 bez wyboru backendu) wymaga tylko certyfikatu AUTH;
certyfikat OFFLINE (SIGN) jest opcjonalny i służy modułowi do KOD II (podany – kompletna para certyfikat + klucz).

## Czego oczekuje moduł

| Element | Wartość |
|---|---|
| Java | JDK/JRE 17 dostępna dla użytkownika systemowego, na którym działa Odoo (`odoo`); pole **Polecenie Java** w providerze: `java` (z PATH, domyślnie) albo pełna ścieżka do programu, np. przenośnego JRE |
| Katalog z plikami JAR | pole **Ścieżka do plików JAR** w providerze, domyślnie `/opt/ksef/client/` |
| Wywołanie | `java <opcje JVM> -jar <plik>.jar --json-input -out stdout` (`ksef-send-invoice.jar` bez argumentów), dane wejściowe jako JSON na standardowym wejściu, wynik jako JSON na standardowym wyjściu |
| Opcje JVM | ustawiane przez moduł przy każdym uruchomieniu (`-Xmx2g -Xms512m -XX:MaxMetaspaceSize=512m -XX:+UseSerialGC`); moduł nie czyta zewnętrznych plików konfiguracyjnych JVM |
| Plik konfiguracyjny klienta | niepotrzebny – moduł przekazuje konfigurację w JSON |

Pliki JAR używane przez moduł:

| Plik JAR | Operacja w module |
|---|---|
| `ksef-auth.jar` | `auth` |
| `ksef-open-session.jar` | `open_session` |
| `ksef-send-invoice.jar` | `send_invoice` |
| `ksef-close-session.jar` | `close_session` |
| `ksef-check-status.jar` | `check_status` |
| `ksef-get-received-invoices.jar` | `import_list`, `import_invoice`, `import_invoices` |

Pobranie UPO (`download_upo`) i odtworzenie faktury zakupowej (`restore_invoice`) wykonuje sam
moduł (Python) także przy backendzie Java – przy włączonej opcji **Użyj Python** w providerze
(domyślnie włączona). Klient Java nie ma do tych operacji plików JAR.

Zalecane uprawnienia katalogu z plikami JAR: Odoo ma prawo odczytu, ale nie zapisu
(np. właściciel `root`, grupa `odoo`, katalog `750`, pliki `640`). Dzięki temu proces Odoo
nie może podmienić plików, które sam uruchamia.

### Środowisko Java z modułu dodatkowego

Polecenie Java i pliki JAR może też dostarczyć moduł dodatkowy (gotowa paczka klienta Java).
Moduł nadpisuje metodę `_ksef_java_srodowisko()` providera KSeF i zwraca:

| Klucz | Znaczenie |
|---|---|
| `java` | polecenie uruchamiające Javę |
| `jar_directory` | katalog z plikami JAR operacji (jak pole **Ścieżka do plików JAR**) |
| `jar_wspolny` | jeden plik JAR z klasami wszystkich operacji albo `None` |

Wszystkie pliki JAR klienta mają tę samą zawartość i różnią się tylko klasą główną. Gdy
`jar_wspolny` jest ustawiony, moduł uruchamia `java <opcje JVM> -cp <jar_wspolny> <klasa główna>`
z klasą właściwą dla operacji (np. `pl.ksef.auth.Main` dla `ksef-auth.jar`). Bez modułu dodatkowego
środowisko pochodzi z pól providera – działanie bez zmian.

## Limit pamięci workerów Odoo

Moduł uruchamia Javę z opcją `-Xmx2g` (do 2 GB sterty) i kilkoma innymi obszarami pamięci. Gdy
Odoo działa z workerami (`workers > 0` w konfiguracji), worker ma limit pamięci wirtualnej
`limit_memory_hard` (domyślnie 2,5 GB). JVM rezerwuje przy starcie więcej i w takim limicie nie startuje.

**Moduł znosi ten limit tylko w procesie Javy** – podnosi miękki limit przestrzeni
adresowej do twardego tuż przed uruchomieniem Javy. Workery Odoo zachowują swój limit, a pamięć Javy
ograniczają jej własne opcje (`-Xmx2g`, `-XX:MaxMetaspaceSize=512m`). Zmiana `limit_memory_hard`
nie jest już potrzebna.

Wyjątek: **twardy limit** ustawiony poza Odoo (np. `LimitAS=` w usłudze systemd, `/etc/security/limits.conf`,
`ulimit -H -v` w skrypcie startowym) – tego nie da się podnieść bez uprawnień administratora. Objaw w logu
serwera Odoo i w logu komunikacji:

	[KSeF] Operation failed: Java process error (exit 1): … Could not reserve enough space …

(albo `Could not allocate compressed class space`). Wtedy usuń twardy limit albo podnieś go co najmniej
do 6 GB i zrestartuj Odoo. Backend Python tego nie dotyczy.

## Konfiguracja w Odoo

W konfiguracji providera KSeF, w sekcji **Środowisko i autoryzacja**:

- **KSeF API Backend**: `Java Client`,
- **Ścieżka do plików JAR**: katalog z plikami JAR (domyślnie `/opt/ksef/client/`),
- **Typ autoryzacji**: `Certyfikat .p12/.pfx`.
- **Polecenie Java**: `java`, gdy Java jest zainstalowana w systemie; inaczej pełna ścieżka do
  programu `java`.

Klient Java wymaga certyfikatu **AUTH** (.p12) z hasłem; **SIGN** jest nieużywany (zob.
[Certyfikaty AUTH i SIGN](#certyfikaty-auth-i-sign)). Najwygodniej wgrać certyfikaty kreatorem
**Importuj certyfikaty** – patrz
[przygotowanie certyfikatów](docs/przygotowanie-certyfikatow.md). Uzupełnij też klucz publiczny
MF (PEM).

Test: ustaw provider na środowisko **testowe**, wyślij fakturę i sprawdź wynik w logach
komunikacji. Jeżeli pojawi się błąd `Java not found` lub `JAR file not found`, sprawdź
`sudo -u odoo java -version` i zawartość katalogu wskazanego w providerze. Błąd
`Java process error (exit 1)` z informacją o pamięci – patrz
[Limit pamięci workerów Odoo](#limit-pamięci-workerów-odoo).
