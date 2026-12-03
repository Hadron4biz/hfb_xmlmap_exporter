# Zasady współpracy przy rozwoju modułu

## Licencja i prawa

### Licencja kodu

Przekazując zmiany do projektu, zgadzasz się na udostępnienie swojego kodu na licencji
**GNU Affero General Public License v3 (AGPL-3)**.

### Znaki towarowe

**„XET”** i **„Hadron for Business”** są zastrzeżonymi znakami towarowymi. Nie można
ich używać w nazwach forków, modułów ani firm bez pisemnej zgody.

### Koncepcje i pomysły

Koncepcje biznesowe, algorytmy i rozwiązania projektowe pozostają własnością
Hadron for Business. Przekazanie zmian nie przenosi praw do tych koncepcji.

## Proces wprowadzania zmian

### 1. Zgłoszenia

Zgłoszenia prowadzimy w GitLab Issues (szablony **Blad** i **Funkcja**). Pełny opis pracy zespołu –
zgłoszenia, etykiety, commity, przenoszenie zmian między gałęziami, CI i weryfikacja:
[docs/praca-zespolu.md](docs/praca-zespolu.md).

- Sprawdź, czy podobne zgłoszenie już istnieje.
- Opisz problem lub proponowaną funkcjonalność jasno i szczegółowo
  (wersja Odoo, gałąź modułu, kroki do odtworzenia, fragment logu).
- Nie dołączaj do zgłoszeń certyfikatów, haseł, tokenów ani pełnych logów
  z danymi wrażliwymi.

### 2. Gałęzie

Każda wersja Odoo ma własną gałąź modułu (`15.0` … `20.0`; gałąź 18.0 to `main`).
Zmiany przygotowuj na gałęzi roboczej utworzonej z gałęzi docelowej:

	git checkout -b feature/nazwa-funkcjonalnosci
	git checkout -b fix/nazwa-bledu

Zmiana przenoszona na inne wersje Odoo musi zostać sprawdzona osobno w każdej z nich.

### 3. Standardy kodu

**Python**

- zgodność z PEP 8 (wcięcia tabulatorami, jak w istniejących plikach),
- każda metoda publiczna ma docstring,
- nazewnictwo: modele `xet.model`, pola `field_name`, akcje `action_method`,
- logowanie: `info` tylko dla zdarzeń biznesowych, szczegóły na `debug`;
  leniwe formatowanie (`_logger.info("... %s", wartosc)`), bez f-stringów i emoji,
- dane wrażliwe (tokeny, certyfikaty, hasła, pełne odpowiedzi API) logowane wyłącznie
  przez funkcje z `models/ksef_secrets.py`.

**XML**

- atrybuty rekordu w kolejności: `id`, `model`, potem pozostałe,
- złożone elementy zamykane w osobnej linii.

**JavaScript**

- moduły zgodne z konwencją Odoo 18 (OWL, `@odoo-module`),
- komentarze dla metod publicznych.

### 4. Nagłówki plików

Python (`.py`):

	# -*- coding: utf-8 -*-
	#################################################################################
	# Copyright (C) [rok] Hadron for Business sp. z o.o.
	# License AGPLv3 - see LICENSE file for details
	#################################################################################
	# UWAGA / NOTICE: Znaki towarowe i koncepcje - patrz NOTICE
	#################################################################################

XML (`.xml`):

	<?xml version="1.0" encoding="utf-8"?>
	<!--
	#################################################################################
	# Copyright (C) [rok] Hadron for Business sp. z o.o.
	# License AGPLv3 - see LICENSE file for details
	#################################################################################
	# UWAGA / NOTICE: Znaki towarowe i koncepcje - patrz NOTICE
	#################################################################################
	-->

### 5. Commity

Format stosowany w repozytorium:

	normal commit:: <krótki opis zmiany po polsku>

	<opcjonalny opis szczegółowy: dlaczego wprowadzono zmianę>

Przykład:

	normal commit:: 2.0 - maskowanie tokenów KSeF w logach

	Log po uwierzytelnieniu zawierał access i refresh token jawnym tekstem.

Do commitów nie dodawaj plików lokalnych (`.claude/`, `__pycache__/`, certyfikatów,
plików konfiguracyjnych z hasłami).

### 6. Zmiany do scalenia

Opis zmiany powinien:

- wyjaśniać, co zmienia i dlaczego,
- wskazywać powiązane zgłoszenie (jeśli dotyczy),
- zawierać informację, w jakiej wersji Odoo zmiana została sprawdzona,
- aktualizować dokumentację, jeśli zmienia się działanie modułu,
- dodawać wpis do [docs/changelog.md](docs/changelog.md).

### 7. Przegląd

- Odpowiadaj na komentarze w rozsądnym czasie.
- Poprawki wprowadzaj w kolejnych commitach.

## Testy

- Dodawaj testy dla nowych funkcjonalności (`tests/`).
- Upewnij się, że wszystkie testy przechodzą.
- Po zmianach w modelach wykonaj aktualizację modułu (`-u hfb_xmlmap_exporter`).

## Dokumentacja

- Aktualizuj [README.md](README.md) i [USER_GUIDE.md](USER_GUIDE.md), jeśli zmieniasz
  działanie widoczne dla użytkownika.
- Dokumentuj niestandardowe metody w kodzie i dodawaj komentarze do złożonej logiki.
- Dokumentacja projektu jest prowadzona w języku polskim.

## Kontakt

Hadron for Business sp. z o.o.
E-mail: info@hadronforbusiness.com
WWW: http://ksef.odoo.com

Dziękujemy za zainteresowanie rozwojem modułu!
