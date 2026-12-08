# Jak pracujemy nad hfb_xmlmap_exporter

Instrukcja dla zespołu: zgłoszenia w GitLabie, poprawki z testami, przenoszenie zmian między
wersjami Odoo, CI i zamykanie zgłoszeń. Zasady licencji i standardy kodu: [CONTRIBUTING.md](../CONTRIBUTING.md).
Szczegóły testów i runnera: [tests/README.md](../tests/README.md).

Projekt: wewnętrzny GitLab firmy (adres: `git remote get-url origin`). Repozytorium bywa
kopiowane na publiczny gitlab.com – **w plikach repozytorium nie zapisujemy adresów serwerów,
nazw instancji, maszyn ani danych klientów**; takie informacje zostają w zgłoszeniach
(nie są kopiowane razem z repozytorium).

---

## 1. Cykl w skrócie

```
zgłoszenie (#N)  →  test, który pokazuje błąd  →  poprawka  →  testy lokalnie
      →  wersja + changelog  →  commit "… (#N)"  →  port na pozostałe gałęzie
      →  push  →  CI zielone  →  gałęzie odhaczone w zgłoszeniu  →  „do weryfikacji”
      →  weryfikacja przez zgłaszającego  →  zamknięcie
```

Zasada: **każda zmiana ma zgłoszenie**, każdy commit wskazuje jego numer, a zgłoszenie
zamykamy dopiero, gdy zgłaszający potwierdzi poprawkę.

---

## 2. Gałęzie i wersje

| Gałąź | Odoo | Wersja modułu | Uwagi |
|---|---|---|---|
| `20.0` | 20 | `20.0.2.x` | gałąź domyślna GitLaba (szablony zgłoszeń, ta instrukcja); zmiany zwykle powstają tutaj |
| `19.0` | 19 | `19.0.2.x` | |
| `18.0` | 18 | `18.0.2.x` | |
| `16.0` | 16 | `16.1.x` | **produkcja u klientów** – osobny kod, część funkcji jeszcze nieprzeniesiona (etykieta ~port) |

- Każda opublikowana zmiana podnosi wersję w `__manifest__.py` i dostaje sekcję w
  `docs/changelog.md` (co się zmienia dla użytkownika, czy trzeba migracji, jakie testy).
- Kilka commitów przed publikacją może trafić do tej samej wersji.

---

## 3. Zgłoszenia

### Kto i jak zakłada

- **Issues → New issue → Choose a template**:
  - **Blad** – coś działa niezgodnie z oczekiwaniem,
  - **Funkcja** – nowa funkcja, zmiana działania albo przeniesienie zmiany na inną gałąź.
- Szablon ustawia etykietę rodzaju; gałęzie dodaje zgłaszający (jeśli wie) albo programista.
- Zgłoszenie z maila, rozmowy lub czatu przepisuje do GitLaba ten, kto je odebrał, i odpisuje
  zgłaszającemu z linkiem.
- Przed założeniem sprawdź listę – może już jest (**Issues**, filtr po etykiecie).

### Co musi być w zgłoszeniu błędu

Instancja i wersja modułu, rola użytkownika, środowisko KSeF, kroki, dosłowny komunikat,
oczekiwany wynik. Przyczyna i propozycja poprawki – mile widziane.

### Czego NIE wklejamy

- prawdziwych NIP-ów, nazw i danych klientów, numerów KSeF z produkcji,
- haseł, tokenów (KSeF, GitLab, runner), certyfikatów i kluczy,
- logów Odoo (zawierają dane i sekrety) – zamiast tego dosłowny komunikat i kroki.

Numery z instancji testowych maskujemy, np. `74920*****-20261202-…`. Zrzuty ekranu – z
zamazanymi danymi.

### Etykiety

| Etykieta | Znaczenie |
|---|---|
| ~"20.0" ~"19.0" ~"18.0" ~"16.0" | gałęzie, których zgłoszenie dotyczy |
| ~"błąd" | działa niezgodnie z oczekiwaniem |
| ~"funkcja" | nowa funkcja / zmiana działania |
| ~"port" | przeniesienie istniejącej zmiany na inną gałąź (głównie 20.0 → 16.0) |
| ~"znany błąd" | potwierdzony testem `@znany_blad`, świadomie odłożony – nie poprawiać bez decyzji |
| ~"do weryfikacji" | poprawione i wypchnięte, czeka na sprawdzenie przez zgłaszającego |

---

## 4. Praca nad zgłoszeniem (programista)

### 4.1. Najpierw test

1. Przypisz zgłoszenie do siebie (**Assignee**).
2. Napisz test, który **odtwarza błąd** (albo opisuje nową funkcję) – w odpowiedniej grupie
   `tests/konfiguracja`, `tests/uzytkowe`, `tests/logika` ([tests/README.md](../tests/README.md), rozdz. 5).
3. Uruchom go na kodzie **bez poprawki** – ma się wywalić tym samym komunikatem co w zgłoszeniu.
   Bez tego nie wiadomo, czy test cokolwiek sprawdza.

Wskazówka: użytkownik testów z `AccountTestInvoicingCommon` ma rolę Administrator. Błędy
uprawnień („Błąd dostępu”) testuj na osobnym użytkowniku bez tej roli (`with_user(...)`).

### 4.2. Poprawka i testy lokalne

```bash
cd <katalog gałęzi>/hfb_xmlmap_exporter
tests/docker/testy.sh 20        # wersja Odoo = gałąź: 20, 19, 18 albo 16
```

Wynik: `0 failed, 0 error(s) of N tests`. Pominięte testy `ZNANY BŁĄD` i `DO PRZENIESIENIA` są
w porządku. Raport: `tests/docker/wyniki/raport-<wersja>.html` (nie trafia do gita).

### 4.3. Wersja, changelog, dokumentacja

- `__manifest__.py` – nowa wersja (jeśli to pierwsza zmiana po publikacji),
- `docs/changelog.md` – co się zmienia, czy potrzebna migracja, nowe testy,
- `tests/README.md` – liczba testów i opis nowego pliku testów,
- instrukcje użytkownika – jeśli zmienia się coś widocznego.

**Twierdzenia o KSeF – zawsze ze źródłem.** Każde zdanie o wymaganiach KSeF, które piszemy
w dokumentacji, podpowiedziach pól, komunikatach, opisie modułu, README lub materiałach na stronę
(np. „wymagany jest certyfikat…”, „tego nie da się zrobić w…”, „przepisy wymagają…”), musi mieć
co najmniej jedno źródło:

- oficjalna dokumentacja KSeF (przewodnik MF i OpenAPI – lokalna kopia repozytorium
  `CIRFMF/ksef-docs`): plik i sekcja,
- komunikat lub akt prawny MF: tytuł i data,
- miejsce w kodzie, które to robi (`plik:linia`) – dla zdań o tym, co robi moduł.

Źródło podajemy w opisie zgłoszenia albo commita; w dokumentacji – przy zdaniu, jeśli czytelnik
może chcieć je sprawdzić. Twierdzenie bez źródła nie trafia do repozytorium ani na stronę.
Zanim przepiszemy zdanie ze starszego dokumentu, sprawdzamy je w kodzie i w dokumentacji KSeF –
stare notatki mogą opisywać stan, który już się zmienił.

Przykład z historii projektu: przez rok dokumentacja twierdziła, że klient Java wymaga drugiego
certyfikatu (SIGN), a podpisu XAdES nie da się złożyć w Pythonie. Żadne źródło tego nie
potwierdzało – klient Java od początku podpisywał certyfikatem AUTH, a backend Python od lutego
2026 sam podpisuje XAdES. Poprawione w 2.26–2.28 (`docs/changelog.md`).

### 4.4. Commit

```
normal commit:: 20.0.2.2 - <co zmienia, po polsku> (#12)

Testy: 40 testów, 0 failed, 0 error(s) (Odoo 20); nowy test na kodzie sprzed poprawki: <błąd>.
```

- `(#12)` łączy commit ze zgłoszeniem – GitLab pokaże go w zgłoszeniu.
- Linia `Testy:` – co uruchomiono i z jakim wynikiem.
- **Pliki dodawaj z nazwy** (`git add models/upo_pdf.py …`), nie `git add .` ani `git add models/` –
  inaczej trafiają `__pycache__`, logi i pliki lokalne.
- Nie używaj skryptów, które dodają wszystkie pliki naraz (`git add .`) i wypychają na stałą gałąź.

Duże zmiany (nowa funkcja, refaktoring) – na gałęzi roboczej `fix/…` / `feature/…` i merge
request do gałęzi docelowej; CI uruchomi się w MR. Drobne poprawki – bezpośrednio na gałęzi.

---

## 5. Przeniesienie na pozostałe gałęzie

Kolejność zwykle: `20.0 → 19.0 → 18.0 → 16.0`.

```bash
# w katalogu gałęzi docelowej; łatka z gałęzi źródłowej
git -C <źródło> format-patch -1 <commit> --stdout > /tmp/zmiana.patch
git apply --3way --exclude=__manifest__.py --exclude=docs/changelog.md /tmp/zmiana.patch
```

Wersję i changelog uzupełnij ręcznie dla danej gałęzi; konflikty rozwiąż, testy uruchom na
**każdej** wersji Odoo osobno.

### Różnice między wersjami Odoo (najczęstsze)

| Co | Odoo 16–18 | Odoo 19–20 |
|---|---|---|
| grupy użytkownika | `res.users.groups_id` | `group_ids` |
| podatek / jednostka pozycji zamówienia | `sale.order.line.tax_id`, `product_uom` | `tax_ids`, `product_uom_id` |
| wartość pola Binary | base64 (`base64.b64encode(...)`) | 19: base64; 20: `BinaryBytes` – w testach zawsze `binarne()` z `tests/common.py` |

Tylko **16.0**:

- brak `account.move.delivery_date` i `invoice_currency_rate` (kurs: `_get_conversion_rate`),
- `communication.provider` bez `company_id` – firma z konfiguracji providera KSeF,
- import faktur zakupu tylko przez providera KSeF (LocalDir bez importu),
- testy: `setUpClass(chart_template_ref="l10n_pl.pl_chart_template")` – bez tego klasa testów
  jest **po cichu pomijana**,
- zaliczka z zamówienia: podatek wybiera się w kreatorze (`deposit_taxes_id`).

Funkcje z 20.0, których na 16.0 jeszcze nie ma, mają zgłoszenia z etykietą ~port, a ich testy
na 16.0 są oznaczone `@do_przeniesienia` (pomijane z opisem).

Po przeniesieniu zgłoszenie dostaje commit z każdej gałęzi (`… (#12)`), a gałąź, której zmiana
nie dotyczy, opisujemy w zgłoszeniu („na 16.0 błąd nie występuje”).

---

## 6. Push i CI

- Push na gałąź uruchamia pipeline (`.gitlab-ci.yml`): instalacja modułu w czystym Odoo
  i wszystkie testy `hfb_ksef`, ok. 1–2 min na gałąź.
- Do GitLaba trafia **tylko** wynik joba, procent pokrycia i `junit.xml` (zakładka **Tests**).
  Logów Odoo i raportów **nie publikujemy** (nie dodawać `artifacts:paths`).
- Joby wykonuje runner lokalny na komputerze programisty (`tests/docker/runner-lokalny.sh`) – jeden job naraz.
  Gdy runner jest wyłączony, pipeline czeka jako *Pending*. Docelowo runner na osobnej VM
  ([tests/README.md](../tests/README.md), rozdz. 9).
- Czerwony pipeline: otwórz zakładkę **Tests** w pipeline, odtwórz lokalnie
  `tests/docker/testy.sh <wersja>`, popraw i wypchnij ponownie. Nie zostawiamy czerwonej gałęzi.

---

## 7. Odhaczenie, weryfikacja, zamknięcie

1. Po pushu i zielonym CI odhacz w zgłoszeniu gałęzie (commit + wersja), np.
   `- [x] 20.0 – 72e07a2 (20.0.2.2)`.
2. Dodaj etykietę ~"do weryfikacji" i napisz w komentarzu, **co i gdzie sprawdzić** (instancja,
   wersja, kroki). Oznacz zgłaszającego (`@login`).
3. Zgłaszający sprawdza na instancji testowej i odpisuje w komentarzu.
4. Działa → usuń ~"do weryfikacji" i **zamknij** zgłoszenie. Nie działa → komentarz z wynikiem,
   wracamy do kroku 4.

`Closes #12` w opisie commita zamyka zgłoszenie automatycznie tylko przy commicie na gałęzi domyślnej (`20.0`).
Poprawki idą na kilka gałęzi i wymagają weryfikacji, dlatego **zamykamy ręcznie**.

---

## 8. Znane błędy i odłożone funkcje

- Błąd potwierdzony, ale świadomie odłożony: zgłoszenie z ~"znany błąd" i test z dekoratorem
  `@znany_blad("opis (#7)")`. Test jest pomijany z opisem; po naprawie zgłasza FAIL
  z prośbą o usunięcie dekoratora – wtedy zamykamy zgłoszenie.
- Funkcja jeszcze nieprzeniesiona na 16.0: zgłoszenie ~port i test `@do_przeniesienia("…")`.

---

## 9. Bezpieczeństwo

- Testujemy wyłącznie na **środowisku testowym KSeF** i instancjach testowych – nic nie wysyłamy
  na produkcję KSeF.
- Hasła i tokeny wpisuje tylko ich właściciel, we własnym terminalu lub przeglądarce; nie trafiają
  do zgłoszeń, commitów, czatów ani zrzutów ekranu. Ujawniony token – natychmiast zresetować.
- Logi i raporty testów zostają lokalnie (`tests/docker/wyniki/` i `wyniki-ci/` są w `.gitignore`).
- Dane klientów w dokumentacji i zgłoszeniach – zamaskowane.

---

## 10. Ściąga

Interfejs WWW wystarcza do wszystkiego. Z terminala – `glab` (logowanie raz, własnym tokenem:
`glab auth login --hostname <adres GitLaba>`):

| Polecenie | Działanie |
|---|---|
| `glab issue list` | otwarte zgłoszenia |
| `glab issue list --label "16.0,port"` | filtr po etykietach |
| `glab issue view 12` | szczegóły zgłoszenia |
| `glab issue note 12 -m "Poprawione w 20.0.2.2 (72e07a2)…"` | komentarz |
| `glab issue update 12 --label "do weryfikacji"` | dodanie etykiety |
| `glab issue update 12 --unlabel "do weryfikacji"` | usunięcie etykiety |
| `glab issue close 12` | zamknięcie |
| `glab ci list` | ostatnie pipeline'y |
| `tests/docker/testy.sh 20` | testy lokalnie (Odoo 20) |
| `tests/docker/runner-lokalny.sh start` / `stop` / `status` | runner CI |
