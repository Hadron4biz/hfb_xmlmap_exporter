# Przygotowanie certyfikatów .p12 dla integracji z KSeF

Dokument opisuje przygotowanie certyfikatów PKCS#12 (.p12) na potrzeby integracji
z KSeF po pobraniu plików certyfikatu i klucza z aplikacji Ministerstwa Finansów.

Dotyczy certyfikatów:

- **AUTH** – uwierzytelnienie w KSeF podpisem XAdES (wymagany dla obu backendów),
- **SIGN** – certyfikat KSeF typu Offline do KOD II na fakturach offline; opcjonalny w kreatorze
  **Importuj certyfikaty** (sekcja „Certyfikat OFFLINE”).

KSeF wydaje certyfikaty dwóch typów: `Authentication` (uwierzytelnienie w API – to jest AUTH)
i `Offline` (wyłącznie kod QR II na fakturach wystawianych w trybie offline – to jest SIGN).
Jeden certyfikat ma tylko jeden typ.

Zamiast ręcznej konwersji można użyć kreatora **Importuj certyfikaty** w konfiguracji
KSeF (zakładka **Certyfikat Podstawowy**) – przyjmuje klucz prywatny, certyfikat i hasło klucza
dla AUTH i opcjonalnie OFFLINE, tworzy pliki `.p12` z jednym hasłem i zapisuje je w konfiguracji (punkt 5).

## 1. Algorytm klucza

Aplikacja MF KSeF 2.0 generuje certyfikaty z kluczem **ECDSA** (krzywa prime256v1).
Moduł obsługuje klucze **ECDSA i RSA** – podpis XAdES dobierany jest automatycznie
do rodzaju klucza.

Sprawdzenie algorytmu (opcjonalnie):

	openssl x509 -in certyfikat-api-auth.crt -noout -text | grep "Public Key Algorithm"

Wynik:

- `id-ecPublicKey` – ECDSA,
- `rsaEncryption` – RSA.

## 2. Pliki wejściowe

Po pobraniu z aplikacji MF w katalogu roboczym powinny znajdować się:

| Certyfikat | Plik certyfikatu | Klucz prywatny |
|---|---|---|
| AUTH | `certyfikat-api-auth.crt` | `certyfikat-api-auth.key` |
| SIGN | `certyfikat-api-sign.crt` | `certyfikat-api-sign.key` |

## 3. Tworzenie pliku .p12 – AUTH

	openssl pkcs12 -export \
	  -inkey certyfikat-api-auth.key \
	  -in certyfikat-api-auth.crt \
	  -name ksef-auth \
	  -out certyfikat-api-auth.p12

Podczas wykonywania polecenia ustaw hasło keystore – będzie wymagane w konfiguracji
providera.

### Weryfikacja

	keytool -list -v -storetype PKCS12 -keystore certyfikat-api-auth.p12

Sprawdź:

- `Entry type: PrivateKeyEntry`,
- `Alias name: ksef-auth`,
- algorytm podpisu zgodny z kluczem (`SHA256withECDSA` lub `SHA256withRSA`).

## 4. Tworzenie pliku .p12 – SIGN (opcjonalnie)

Potrzebne tylko, gdy wgrywasz certyfikaty kreatorem w wariancie **Java Client**; sam moduł
i klient Java certyfikatu SIGN nie używają.

	openssl pkcs12 -export \
	  -inkey certyfikat-api-sign.key \
	  -in certyfikat-api-sign.crt \
	  -name ksef-sign \
	  -out certyfikat-api-sign.p12

Weryfikacja analogiczna jak dla AUTH (alias `ksef-sign`).

## 5. Wgrywanie certyfikatów do konfiguracji

**XET Base → Konfiguracja → Konfiguracja Dostawców → Provider KSeF**,
zakładki **Certyfikat Podstawowy** i **Tryb Offline** (przy **Typie autoryzacji** `Certyfikat .p12/.pfx`):

| Pole | Wartość |
|---|---|
| NIP Firmy | NIP podmiotu (10 cyfr) |
| AUTH keystore (.p12) | `certyfikat-api-auth.p12` |
| hasło AUTH | hasło z `openssl pkcs12 -export` |
| SIGN keystore (.p12) – zakładka **Tryb Offline** | `certyfikat-api-sign.p12` (certyfikat typu Offline, KOD II; opcjonalnie) |
| hasło SIGN | hasło z `openssl pkcs12 -export` |
| Klucz publiczny MF (PEM) | przycisk **Pobierz klucze publiczne MF** |

Moduł używa aliasów `ksef-auth` i `ksef-sign`.

## 6. Najczęstsze problemy

### Błąd: No certificate found / błąd odczytu keystore

- niepoprawnie utworzony plik `.p12` (np. klucz nie pasuje do certyfikatu),
- alias inny niż `ksef-auth` / `ksef-sign` (parametr `-name`),
- błędne hasło keystore w konfiguracji providera.

### Uwierzytelnienie nie działa mimo poprawnego .p12

- certyfikat wystawiony dla innego środowiska (testowe / produkcyjne) niż ustawione
  w providerze,
- **NIP Firmy** niezgodny z podmiotem certyfikatu,
- brak lub nieaktualny **Klucz publiczny MF** – pobierz go ponownie,
- plik `.p12` pochodzi z innej konfiguracji – utwórz go ponownie z plików z aplikacji MF.

## 7. Bezpieczeństwo

- Pliki `.p12`, klucze i hasła przechowuj poza repozytorium.
- Hasła do certyfikatów w konfiguracji providera widzi tylko administrator systemu.
- Moduł nie zapisuje certyfikatów ani haseł w logu serwera (maskowanie) – patrz
  [security/SECURITY.md](../security/SECURITY.md).
