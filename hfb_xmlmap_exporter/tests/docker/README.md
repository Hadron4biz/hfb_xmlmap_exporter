# Testy w Dockerze i GitLab CI

Pełny opis: **[tests/README.md](../README.md)** – uruchamianie, pisanie testów, wzorce XML,
pokrycie kodu, GitLab CI, runner i rozwiązywanie problemów.

| Plik | Do czego |
|---|---|
| `testy.sh` | testy lokalnie: `./testy.sh 19 [tagi]`, `POKRYCIE=1`, `HFB_KSEF_ZAPISZ_WZORCE=1` |
| `Dockerfile`, `docker-compose.yml` | środowisko dla `testy.sh` (Odoo + Postgres w pamięci) |
| `ci.sh` | skrypt joba GitLab CI (obraz `odoo:<wersja>` + usługa `postgres`); do GitLaba tylko wynik, % pokrycia i `junit.xml` |
| `junit.py` | log Odoo → raport JUnit dla GitLaba, wynik joba |
| `raport.py` | raport w jednym pliku HTML (testy + pokrycie): `wyniki/raport-<wersja>.html` – tylko lokalnie |
| `runner-lokalny.sh` | GitLab Runner w kontenerze (komputer programisty albo VM) |
| `wyniki/` | logi i raporty z uruchomień lokalnych – ignorowane przez git, **nigdy nie commitować** |
