#!/usr/bin/env bash
# Uruchamia testy hfb_xmlmap_exporter w jednorazowym Odoo + Postgres (baza w pamięci).
#
# Domyślnie testuje moduł, w którym leży ten skrypt (tests/docker/ -> katalog modułu).
#
#   ./testy.sh [wersja] [tagi]
#   ./testy.sh 20 hfb_ksef                   # wszystkie testy modułu
#   ./testy.sh 20 hfb_ksef_konfiguracja      # jedna grupa
#   HFB_KSEF_ZAPISZ_WZORCE=1 ./testy.sh 20 hfb_ksef_uzytkowe   # zapis wzorców XML
#   MODUL_DIR=/inna/sciezka ./testy.sh 18   # inny katalog modułu
#   POKRYCIE=1 ./testy.sh 20                # + pomiar pokrycia kodu (wyniki/pokrycie-<wersja>/index.html)
#
# Zawsze: wyniki/raport-<wersja>.html - raport w jednym pliku (testy, czasy, znane błędy, pokrycie)
set -euo pipefail
cd "$(dirname "$0")"

WERSJA="${1:-20}"
TAGI="${2:-hfb_ksef}"
# l10n_pl - polski plan kont i podatki, jak u klientów (testy używają ich zamiast własnych)
MODULY="${MODULY:-hfb_xmlmap_exporter,l10n_pl}"
MODUL_DIR="${MODUL_DIR:-$(cd ../.. && pwd)}"
[[ -f "$MODUL_DIR/__manifest__.py" ]] || { echo "brak modułu w $MODUL_DIR" >&2; exit 2; }

export ODOO_VERSION="$WERSJA" MODUL_DIR HOST_UID="$(id -u)" HOST_GID="$(id -g)"
export HFB_KSEF_ZAPISZ_WZORCE="${HFB_KSEF_ZAPISZ_WZORCE:-0}"
PROJEKT="hfbksef$WERSJA"
LOG="$PWD/wyniki/odoo${WERSJA}-$(date +%Y%m%d-%H%M%S).log"
mkdir -p wyniki
rm -f "wyniki/pokrycie-$WERSJA.json"   # raport bez pokrycia, jeśli tym razem nie mierzone

echo "Odoo $WERSJA | moduł: $MODUL_DIR ($(git -C "$MODUL_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null)) | tagi: $TAGI"
trap 'docker compose -p "$PROJEKT" down -v --remove-orphans >/dev/null 2>&1' EXIT

docker compose -p "$PROJEKT" build -q odoo

# Pomiar pokrycia: odoo uruchamiane przez coverage, dane w wyniki/ (katalog modułu jest zamontowany)
W=/mnt/extra-addons/hfb_xmlmap_exporter/tests/docker/wyniki
URUCHOM=(odoo)
if [[ "${POKRYCIE:-0}" == 1 ]]; then
	rm -f wyniki/.coverage*
	URUCHOM=(coverage run --data-file="$W/.coverage" --source=/mnt/extra-addons/hfb_xmlmap_exporter
		--omit='*/tests/*,*/migrations/*,*/__manifest__.py,*/sprawdz-po-instalacji.py' /usr/bin/odoo)
fi

set +e
docker compose -p "$PROJEKT" run --rm odoo "${URUCHOM[@]}" \
	--db_host=db --db_user=odoo --db_password=odoo \
	-d "test_hfb" --data-dir=/tmp/odoo-data \
	--addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons \
	-i "$MODULY" --test-tags "$TAGI" \
	--stop-after-init --log-level=test 2>&1 | tee "$LOG"
KOD=${PIPESTATUS[0]}
set -e

if [[ "${POKRYCIE:-0}" == 1 ]]; then
	docker compose -p "$PROJEKT" run --rm --no-deps odoo sh -c "cd $W && \
		coverage html -q --data-file=.coverage -d pokrycie-$WERSJA && \
		coverage xml -q --data-file=.coverage -o pokrycie-$WERSJA.xml && \
		coverage report --data-file=.coverage --sort=cover --skip-empty && \
		coverage json -q --data-file=.coverage -o pokrycie-$WERSJA.json" | tee "wyniki/pokrycie-$WERSJA.txt"
fi

# Raport w jednym pliku HTML (testy + pokrycie, jeśli mierzone)
python3 junit.py "$LOG" "wyniki/junit-$WERSJA.xml" >/dev/null || true
python3 raport.py "wyniki/junit-$WERSJA.xml" "wyniki/raport-$WERSJA.html" "wyniki/pokrycie-$WERSJA.json" || true

echo
echo "== Podsumowanie (pełny log: $LOG)"
grep -E "Ran [0-9]+ tests|tests? (failed|errors?)|[0-9]+ failed, [0-9]+ error|ERROR|FAIL:|^.*: (FAIL|ERROR):" "$LOG" | grep -v "^.*DEBUG" | tail -40 || true
exit $KOD
