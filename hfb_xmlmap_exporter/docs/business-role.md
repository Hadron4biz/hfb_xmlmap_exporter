# 👥 Role w projektach XET

XET umożliwia czysty podział pracy: konsultanci konfigurują, integratorzy łączą
systemy, developerzy rozwijają platformę, a użytkownicy biznesowi kontrolują
i zatwierdzają dokumenty.

---

## 🧑‍💼 Użytkownik biznesowy (rola operacyjna)

### Zakres odpowiedzialności
- korzysta z gotowego szablonu XET,
- pracuje na dokumentach (np. fakturach),
- weryfikuje dokument przed wysyłką,
- podejmuje decyzję: wysłać / poprawić / wstrzymać.

### Jak pracuje z XET
- uruchamia weryfikację dokumentu (struktura XSD),
- otrzymuje listę braków i wskazanie błędnych danych,
- dopiero po pozytywnej weryfikacji zatwierdza wysyłkę.

XET działa tu jak **bramka jakości danych**: błędy są wykrywane przed wysyłką,
a użytkownik widzi, co i dlaczego jest niepoprawne.

### Czego NIE robi
- nie konfiguruje szablonów ani providerów,
- nie programuje.

W module odpowiada mu grupa **Wysyłka faktur do KSeF**.

---

## 🧑‍💼 Konsultant wdrożeniowy

### Zakres odpowiedzialności
- analiza wymagań klienta,
- mapowanie pól Odoo do struktury dokumentu,
- konfiguracja szablonów XET, warunków i wariantów,
- testy funkcjonalne,
- wsparcie powdrożeniowe (1 linia).

### Kompetencje
- dobra znajomość Odoo (modele biznesowe),
- rozumienie procesów księgowych i biznesowych,
- podstawowa logika warunkowa (bez programowania).

### Czego NIE robi
- nie pisze kodu Pythona,
- nie implementuje providerów,
- nie zajmuje się kryptografią.

W module odpowiada mu grupa **Administrator szablonów XET**.

---

## 🔌 Integrator systemowy

### Zakres odpowiedzialności
- konfiguracja providerów (np. KSeF): środowiska, certyfikaty, harmonogramy,
- komunikacja z systemami zewnętrznymi,
- nadzór nad procesami asynchronicznymi,
- analiza logów komunikacji (2 linia wsparcia).

### Kompetencje
- techniczna znajomość Odoo,
- rozumienie integracji systemowych,
- podstawy API i protokołów.

### Czego NIE robi
- nie projektuje struktury dokumentów,
- nie mapuje pól biznesowych,
- rzadko modyfikuje kod modułu.

Konfiguracja providerów wymaga uprawnień administratora systemu.

---

## 🧑‍💻 Developer

### Zakres odpowiedzialności
- rozwój silnika XET,
- tworzenie nowych providerów,
- bezpieczeństwo, wydajność i refaktoryzacja,
- wsparcie techniczne (3 linia).

### Kompetencje
- Python i budowa Odoo,
- architektura systemów,
- bezpieczeństwo i wydajność.

### Czego NIE robi
- nie konfiguruje klientów,
- nie dostosowuje szablonów,
- nie pracuje na danych biznesowych.

---

## 📊 Porównanie ról

| Obszar | Użytkownik | Konsultant | Integrator | Developer |
|---|---|---|---|---|
| Weryfikacja i wysyłka dokumentów | ✅ główna rola | ⚠️ testy | ❌ | ❌ |
| Szablony XET | ❌ | ✅ główna rola | ⚠️ pomocniczo | ❌ |
| Providery | ❌ | ❌ | ✅ główna rola | ⚠️ |
| Kod Python | ❌ | ❌ | ⚠️ | ✅ |
| Kontakt z klientem końcowym | ✅ | ✅ | ⚠️ | ❌ |
