# Klient Java dla integracji z KSeF 2.0

Moduł `hfb_xmlmap_exporter` może komunikować się z API KSeF 2.0 na dwa sposoby
(pole **KSeF API Backend** w konfiguracji providera):

- **Java Client** – zestaw plików JAR zbudowanych na bazie oficjalnego SDK Ministerstwa Finansów
  (`pl.akmf.ksef-sdk:ksef-client`), pełna obsługa XAdES,
- **Python HTTP Client** – klient wbudowany w moduł, bez zależności od Javy.

Ten dokument opisuje przygotowanie klienta Java. Jeżeli korzystasz z backendu Python,
nie musisz instalować Javy.

## Spis treści

1. [Wymagania](#1-wymagania)
2. [Instalacja Javy](#2-instalacja-javy)
3. [Kompilacja klienta](#3-kompilacja-klienta)
4. [Konfiguracja w Odoo](#4-konfiguracja-w-odoo)
5. [Testowanie](#5-testowanie)
6. [Rozwiązywanie problemów](#6-rozwiązywanie-problemów)

---

## 1. Wymagania

- Linux (Debian / Ubuntu),
- JDK 17 (projekt używa toolchain Java 17),
- Gradle z obsługą skryptów Kotlin DSL (`build.gradle.kts`) i toolchain – zalecany Gradle 8.x,
- konto GitHub z tokenem dostępu do GitHub Packages (SDK MF jest publikowane w
  `https://maven.pkg.github.com/CIRFMF/ksef-client-java`),
- użytkownik systemowy `odoo` z prawem uruchamiania `java`.

### Pliki źródłowe

Kod klienta znajduje się w katalogu `static/src/java` modułu:

	static/src/java
	├── build.gradle.kts
	├── settings.gradle.kts
	├── klient.info                 – przykłady ręcznego uruchamiania
	└── pl/ksef
	    ├── auth/Main.java          – uwierzytelnienie
	    ├── invoice/
	    │   ├── GetReceivedInvoices.java
	    │   └── Invoice.java
	    └── session/
	        ├── CheckSessionStatus.java
	        ├── DownloadUPO.java
	        ├── Session.java
	        └── SessionClose.java

---

## 2. Instalacja Javy

	sudo apt update
	sudo apt install -y openjdk-17-jdk
	java -version

Jeżeli w systemie jest kilka wersji Javy, wskaż domyślną:

	sudo update-alternatives --config java
	sudo update-alternatives --config javac

Sprawdź, czy Java jest dostępna dla użytkownika `odoo`:

	sudo -u odoo java -version
	sudo -u odoo which java

> Parametry JVM (pamięć, garbage collector) są ustawiane przez moduł przy każdym
> uruchomieniu JAR (`-Xmx2g -Xms512m -XX:MaxMetaspaceSize=512m -XX:+UseSerialGC`).
> Moduł nie odczytuje zewnętrznych plików konfiguracyjnych JVM.

---

## 3. Kompilacja klienta

### 3.1. Dostęp do GitHub Packages

Dane dostępowe do repozytorium SDK podaj w `~/.gradle/gradle.properties`
(nie w repozytorium modułu):

	gpr.user=<login GitHub>
	gpr.key=<token GitHub z uprawnieniem read:packages>

### 3.2. Budowanie plików JAR

	cd /ścieżka/do/addons/hfb_xmlmap_exporter/static/src/java
	gradle fatJar fatJarOpenSession fatJarSendInvoice fatJarCloseSession \
	       fatJarCheckSessionStatus fatJarDownloadUPO fatJarGetReceivedInvoices

Pliki powstają w katalogu `build/libs/`:

| Zadanie Gradle | Plik JAR | Operacja w module |
|---|---|---|
| `fatJar` | `ksef-auth.jar` | `auth` |
| `fatJarOpenSession` | `ksef-open-session.jar` | `open_session` |
| `fatJarSendInvoice` | `ksef-send-invoice.jar` | `send_invoice` |
| `fatJarCloseSession` | `ksef-close-session.jar` | `close_session` |
| `fatJarCheckSessionStatus` | `ksef-check-status.jar` | `check_status` |
| `fatJarDownloadUPO` | `ksef-download-upo.jar` | `download_upo` |
| `fatJarGetReceivedInvoices` | `ksef-get-received-invoices.jar` | `import_list`, `import_invoice` |

### 3.3. Instalacja plików JAR

Domyślny katalog oczekiwany przez moduł to `/opt/ksef/client/`:

	sudo mkdir -p /opt/ksef/client
	sudo cp build/libs/ksef-*.jar /opt/ksef/client/
	sudo chown -R odoo:odoo /opt/ksef/client

---

## 4. Konfiguracja w Odoo

1. Przejdź do **XET Provider → Konfiguracja → Konfiguracja Dostawców → Provider KSeF**.
2. Otwórz lub utwórz konfigurację providera.
3. W sekcji **Środowisko i autoryzacja** ustaw:
   - **KSeF API Backend**: `Java Client`,
   - **Ścieżka do plików JAR**: katalog z punktu 3.3 (domyślnie `/opt/ksef/client/`),
   - **Typ autoryzacji**: `Certyfikat .p12/.pfx`.
4. Na zakładce **Certyfikat** wgraj pliki AUTH i SIGN (.p12) wraz z hasłami albo użyj
   kreatora **Importuj certyfikaty** – patrz [przygotowanie certyfikatów](docs/przygotowanie-certyfikatow.md).
   Klient Java wymaga obu certyfikatów: AUTH i SIGN.
5. Uzupełnij **Klucz publiczny MF (PEM)** przyciskiem **Pobierz klucze publiczne MF**.

Moduł przekazuje do klienta Java dane konfiguracyjne przez standardowe wejście
(JSON) – plik `ksef-auth.yml` nie jest potrzebny do pracy z Odoo.

---

## 5. Testowanie

### 5.1. Ręczne uruchomienie

Przykłady uruchamiania poszczególnych JAR z linii poleceń znajdują się w pliku
`static/src/java/klient.info`. Do testów ręcznych klient korzysta z pliku
konfiguracyjnego YAML, np.:

	ksef:
	  api:
	    publicmfkey: /opt/ksef/certs/ksef-public.pem
	    baseUrl: https://api-test.ksef.mf.gov.pl/v2
	  auth:
	    keystore:
	      path: /opt/ksef/certs/auth/auth.p12
	      password: "<hasło keystore AUTH>"
	      alias: ksef-auth
	  sign:
	    keystore:
	      path: /opt/ksef/certs/sign/sign.p12
	      password: "<hasło keystore SIGN>"
	      alias: ksef-sign
	  context:
	    nip: "<NIP firmy>"

> Nie zapisuj haseł ani prawdziwych danych w repozytorium. Plik YAML trzymaj poza
> katalogiem modułu, z uprawnieniami tylko dla właściciela (`chmod 600`).

### 5.2. Test wysyłki z Odoo

1. Ustaw provider na środowisko **testowe**.
2. Na fakturze wykonaj weryfikację, a następnie **Zatwierdź wysłanie**.
3. Postęp obserwuj w **XET Provider → Logi komunikacji**.
4. Szczegóły techniczne w logu serwera – patrz [Diagnostyka](USER_GUIDE.md#diagnostyka-i-logi).

---

## 6. Rozwiązywanie problemów

| Problem | Rozwiązanie |
|---|---|
| `Java not found` | Sprawdź `sudo -u odoo which java`. |
| `JAR file not found` | Sprawdź pole **Ścieżka do plików JAR** i nazwy plików (tabela w punkcie 3.2). |
| Błąd pobierania zależności przy budowaniu | Sprawdź `gpr.user` i `gpr.key` w `~/.gradle/gradle.properties`. |
| `ClassNotFoundException` | Zbuduj ponownie właściwe zadanie `fatJar…` i skopiuj plik JAR. |
| `Permission denied` | `sudo chown -R odoo:odoo /opt/ksef/client` |
| `OutOfMemoryError` | Moduł uruchamia JVM z `-Xmx2g` – sprawdź dostępną pamięć serwera. |

Po aktualizacji klienta wystarczy ponownie zbudować pliki JAR i skopiować je do
katalogu wskazanego w providerze.
