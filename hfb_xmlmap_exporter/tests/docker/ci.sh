#!/usr/bin/env bash
# Testy hfb_xmlmap_exporter w GitLab CI: uruchamiane w obrazie odoo:<wersja> z usługą postgres (alias db).
# Lokalnie używaj testy.sh (Docker Compose); ten skrypt nie potrzebuje Dockera w środku joba.
#
# Do GitLaba trafia TYLKO: wynik joba, procent pokrycia (jedna linia na konsoli) i junit.xml
# (zakładka Tests). Log Odoo i dane pokrycia zostają w /tmp kontenera joba i znikają razem z nim -
# nie są artefaktami ani nie są wypisywane na konsolę joba. Raporty HTML: lokalnie przez testy.sh.
set -euo pipefail

REPO="${CI_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
WYNIKI="${WYNIKI:-/tmp/wyniki-ci}"     # poza katalogiem projektu - nic stąd nie jest wysyłane
TAGI="${TAGI:-hfb_ksef}"
MODULY="${MODULY:-hfb_xmlmap_exporter,l10n_pl}"
DB_HOST="${DB_HOST:-db}"

# Odoo szuka modułu po nazwie katalogu - repozytorium podpinamy jako addons/hfb_xmlmap_exporter
ADDONS=/tmp/addons
mkdir -p "$ADDONS" "$WYNIKI"
ln -sfn "$REPO" "$ADDONS/hfb_xmlmap_exporter"

# Zależności modułu (requirements.txt) brakujące w obrazie + coverage; bez roota - do ~/.local
export HOME="${HOME:-/tmp}" PATH="${HOME:-/tmp}/.local/bin:$PATH"
pip3 install --user --quiet --no-cache-dir --break-system-packages qrcode cryptography requests coverage 2>/dev/null \
	|| pip3 install --user --quiet --no-cache-dir qrcode cryptography requests coverage

# Ścieżki w raporcie względne do katalogu głównego repo - GitLab dopasowuje pokrycie do diffu MR
cat > /tmp/coveragerc <<KONFIG
[run]
relative_files = True
source = $REPO
omit = */tests/*, */migrations/*, */__manifest__.py, */sprawdz-po-instalacji.py
KONFIG
export COVERAGE_RCFILE=/tmp/coveragerc

echo "Odoo $(odoo --version 2>/dev/null | tail -1) | tagi: $TAGI"
cd "$REPO"
set +e
coverage run --data-file="$WYNIKI/.coverage" /usr/bin/odoo \
	--db_host="$DB_HOST" --db_user="${POSTGRES_USER:-odoo}" --db_password="${POSTGRES_PASSWORD:-odoo}" \
	-d test_hfb --data-dir=/tmp/odoo-data \
	--addons-path=/usr/lib/python3/dist-packages/odoo/addons,"$ADDONS" \
	-i "$MODULY" --test-tags "$TAGI" \
	--stop-after-init --log-level=test > "$WYNIKI/odoo.log" 2>&1
set -e

# Procent pokrycia - jedyna informacja o pokryciu w GitLabie (regex "coverage" w .gitlab-ci.yml)
echo "Pokrycie kodu: $(coverage report --data-file="$WYNIKI/.coverage" --format=total 2>/dev/null || echo 0)%"

# Wynik joba z podsumowania testów w logu (nie z kodu wyjścia Odoo); junit.xml -> zakładka Tests
mkdir -p "$REPO/wyniki-ci"
set +e
python3 "$REPO/tests/docker/junit.py" "$WYNIKI/odoo.log" "$REPO/wyniki-ci/junit.xml"
KOD=$?
set -e
exit $KOD
