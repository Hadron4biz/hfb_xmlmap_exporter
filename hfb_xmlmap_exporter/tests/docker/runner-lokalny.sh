#!/usr/bin/env bash
# GitLab Runner na własnym komputerze (w kontenerze) - do uruchamiania testów CI, zanim powstanie
# runner na serwerze. Executor Docker: joby działają w obrazie odoo:<wersja> z usługą postgres.
#
#   ./runner-lokalny.sh rejestruj   # jednorazowo: pyta o token glrt-... (bez echa), rejestruje runner
#   ./runner-lokalny.sh start       # uruchamia runner (joby są pobierane tylko, gdy działa)
#   ./runner-lokalny.sh stop        # zatrzymuje runner (joby czekają jako "pending")
#   ./runner-lokalny.sh status      # stan kontenera, ostatnie wpisy logu
#   ./runner-lokalny.sh usun        # wyrejestrowuje runner i usuwa kontener z konfiguracją
#
# Na serwerze / VM (runner startuje z systemem):  RESTART=always ./runner-lokalny.sh rejestruj
#
# Token: GitLab -> projekt -> Settings -> CI/CD -> Runners -> New project runner
# (zaznacz "Run untagged jobs", Maximum job timeout 30 min albo puste).
#
# Uwaga: runner dostaje gniazdo Dockera tego komputera (/var/run/docker.sock) - joby CI mogą
# uruchamiać dowolne kontenery. Uruchamiaj go tylko dla zaufanych projektów i zatrzymuj, gdy
# nie jest potrzebny.
set -euo pipefail

# Adres GitLaba z remote "origin" repozytorium (git@host:…, https://host/…); można podać GITLAB_URL
if [[ -z "${GITLAB_URL:-}" ]]; then
	HOST_GITLABA=$(git -C "$(dirname "$0")" remote get-url origin 2>/dev/null \
		| sed -E 's#^[a-z+]+://##; s#^[^@/]*@##; s#[:/].*##')
	[[ -n "$HOST_GITLABA" ]] || { echo "Brak remote origin - podaj GITLAB_URL=https://<adres GitLaba>" >&2; exit 2; }
	GITLAB_URL="https://$HOST_GITLABA"
fi
NAZWA="hfb-gitlab-runner"
KONFIG="hfb-gitlab-runner-config"           # wolumen Dockera z config.toml (token runnera)
OBRAZ="gitlab/gitlab-runner:latest"
RESTART="${RESTART:-no}"                    # no - komputer programisty; always - serwer / VM

uruchom_kontener() {
	if docker ps -a --format '{{.Names}}' | grep -qx "$NAZWA"; then
		docker start "$NAZWA" >/dev/null
	else
		docker run -d --name "$NAZWA" --restart "$RESTART" \
			-v "$KONFIG":/etc/gitlab-runner \
			-v /var/run/docker.sock:/var/run/docker.sock \
			"$OBRAZ" >/dev/null
	fi
}

case "${1:-}" in
	rejestruj)
		uruchom_kontener
		read -r -s -p "Token runnera (glrt-...): " TOKEN; echo
		[[ "$TOKEN" == glrt-* ]] || { echo "To nie wygląda na token runnera (glrt-...)." >&2; exit 2; }
		docker exec "$NAZWA" gitlab-runner register --non-interactive \
			--url "$GITLAB_URL" --token "$TOKEN" \
			--name "$(hostname)-hfb" \
			--executor docker --docker-image odoo:18 \
			--docker-pull-policy if-not-present
		unset TOKEN
		# jeden job naraz - testy Odoo zajmują sporo pamięci
		docker exec "$NAZWA" sed -i 's/^concurrent = .*/concurrent = 1/' /etc/gitlab-runner/config.toml
		docker restart "$NAZWA" >/dev/null
		echo "Zarejestrowany. W GitLabie (Settings -> CI/CD -> Runners) powinien być zielony."
		;;
	start)
		uruchom_kontener
		echo "Runner działa ($NAZWA)."
		;;
	stop)
		docker stop "$NAZWA" >/dev/null && echo "Runner zatrzymany."
		;;
	status)
		docker ps -a --filter "name=^${NAZWA}$" --format 'table {{.Names}}\t{{.Status}}\t{{.Image}}'
		docker logs --tail 15 "$NAZWA" 2>&1 || true
		;;
	usun)
		docker start "$NAZWA" >/dev/null 2>&1 && docker exec "$NAZWA" gitlab-runner unregister --all-runners || true
		docker rm -f "$NAZWA" >/dev/null 2>&1 || true
		docker volume rm "$KONFIG" >/dev/null 2>&1 || true
		echo "Runner usunięty. Usuń go też w GitLabie, jeśli nadal jest na liście."
		;;
	*)
		sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'
		exit 1
		;;
esac
