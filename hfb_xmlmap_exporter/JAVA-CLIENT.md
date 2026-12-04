# Klient Java dla integracji z KSeF 2.0

Moduł `hfb_xmlmap_exporter` (XET Base) komunikuje się z API KSeF 2.0 na jeden z dwóch sposobów
(pole **KSeF API Backend** w konfiguracji providera):

- **Java Client** – zestaw plików JAR zbudowanych na bazie oficjalnego SDK Ministerstwa Finansów
  (`pl.akmf.ksef-sdk:ksef-client`), z pełną obsługą podpisu XAdES,
- **Python HTTP Client** – klient wbudowany w moduł, bez zależności od Javy.

Jeżeli korzystasz z backendu Python, nie musisz instalować Javy ani klienta Java.

## Osobny projekt

Klient Java jest rozwijany jako **osobny projekt**:

**https://github.com/Hadron4biz/xet-ksef-java-client**

Tam znajdziesz kod źródłowy, instrukcję instalacji Javy, budowania i instalacji plików JAR,
testowania oraz rozwiązywania problemów. Moduł nie zawiera kodu źródłowego klienta.

## Kiedy potrzebny jest klient Java

Backend Java obsługuje podpis XAdES dokumentów w komunikacji z KSeF drugim certyfikatem
(SIGN), zarejestrowanym w KSeF. Podpis XAdES jest dostępny w Javie i .NET, nie w Pythonie.
Obecnie KSeF nie wymaga tego podpisu, ale wymóg może wrócić – wtedy backend Java będzie
jedyną działającą drogą.

## Czego oczekuje moduł

| Element | Wartość |
|---|---|
| Java | JDK/JRE 17 dostępna dla użytkownika systemowego, na którym działa Odoo (`odoo`) |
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

## Konfiguracja w Odoo

W konfiguracji providera KSeF, w sekcji **Środowisko i autoryzacja**:

- **KSeF API Backend**: `Java Client`,
- **Ścieżka do plików JAR**: katalog z plikami JAR (domyślnie `/opt/ksef/client/`),
- **Typ autoryzacji**: `Certyfikat .p12/.pfx`.

Klient Java wymaga dwóch certyfikatów: **AUTH** i **SIGN** (.p12) wraz z hasłami. Najwygodniej
wgrać je kreatorem **Importuj certyfikaty** – patrz
[przygotowanie certyfikatów](docs/przygotowanie-certyfikatow.md). Uzupełnij też klucz publiczny
MF (PEM).

Test: ustaw provider na środowisko **testowe**, wyślij fakturę i sprawdź wynik w logach
komunikacji. Jeżeli pojawi się błąd `Java not found` lub `JAR file not found`, sprawdź
`sudo -u odoo java -version` i zawartość katalogu wskazanego w providerze.
