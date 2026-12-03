#!/usr/bin/env python3
"""Raport testów w jednym pliku HTML (bez zależności): wyniki testów + pokrycie kodu.

	python3 raport.py <junit.xml> <raport.html> [pokrycie.json]

junit.xml - z junit.py; pokrycie.json - z `coverage json` (opcjonalnie).
Dane o pipeline (gałąź, commit, adres) z zmiennych GitLab CI, jeśli są.
"""
import json
import os
import sys
from datetime import datetime
from html import escape
from xml.etree import ElementTree as ET

WYNIKI = {
	"failure": ("Niepowodzenie", "zly"),
	"error": ("Błąd", "zly"),
	"skipped": ("Znany błąd", "uwaga"),
	"przeniesienie": ("Do przeniesienia", "szary"),
	"ok": ("OK", "ok"),
}


def czytaj_junit(sciezka):
	suite = ET.parse(sciezka).getroot()
	testy = []
	for case in suite.iter("testcase"):
		wynik, tresc = "ok", ""
		for rodzaj in ("failure", "error", "skipped"):
			el = case.find(rodzaj)
			if el is not None:
				wynik, tresc = rodzaj, (el.text or el.get("message") or "")
				if rodzaj == "skipped" and "DO PRZENIESIENIA" in tresc:
					wynik = "przeniesienie"  # gałąź 16.0: funkcja 2.x jeszcze nieprzeniesiona
		grupa, _, klasa = case.get("classname", "").rpartition(".")
		testy.append({
			"grupa": grupa.split(".")[0] if grupa else "",
			"plik": grupa,
			"klasa": klasa,
			"nazwa": case.get("name", ""),
			"czas": float(case.get("time") or 0),
			"wynik": wynik,
			"tresc": tresc.strip(),
		})
	return testy


def zakresy(linie):
	"""[1,2,3,7,9,10] -> '1-3, 7, 9-10'"""
	wynik, start, poprz = [], None, None
	for n in sorted(linie):
		if start is None:
			start = poprz = n
		elif n == poprz + 1:
			poprz = n
		else:
			wynik.append(f"{start}-{poprz}" if start != poprz else str(start))
			start = poprz = n
	if start is not None:
		wynik.append(f"{start}-{poprz}" if start != poprz else str(start))
	return ", ".join(wynik)


def kolor_pokrycia(procent):
	return "zly" if procent < 30 else "uwaga" if procent < 60 else "ok"


def html_testy(testy):
	wiersze = []
	kolejnosc = {"failure": 0, "error": 0, "skipped": 1, "przeniesienie": 2, "ok": 3}
	for t in sorted(testy, key=lambda t: (kolejnosc[t["wynik"]], t["plik"], t["klasa"], t["nazwa"])):
		etykieta, klasa_css = WYNIKI[t["wynik"]]
		szczegoly = ""
		if t["tresc"]:
			szczegoly = f"<details><summary>szczegóły</summary><pre>{escape(t['tresc'])}</pre></details>"
		wiersze.append(
			f"<tr><td><span class='znacznik {klasa_css}'>{etykieta}</span></td>"
			f"<td>{escape(t['grupa'])}</td>"
			f"<td><code>{escape(t['klasa'])}</code><br><b>{escape(t['nazwa'])}</b>{szczegoly}</td>"
			f"<td class='liczba'>{t['czas']:.1f} s</td></tr>"
		)
	return "\n".join(wiersze)


def html_pokrycie(dane):
	pliki = dane.get("files", {})
	wiersze = []
	for nazwa, f in sorted(pliki.items(), key=lambda kv: kv[1]["summary"]["percent_covered"]):
		s = f["summary"]
		if not s["num_statements"]:
			continue
		procent = s["percent_covered"]
		brak = zakresy(f.get("missing_lines", []))
		szczegoly = f"<details><summary>linie bez testu</summary><pre>{escape(brak)}</pre></details>" if brak else ""
		wiersze.append(
			f"<tr><td><code>{escape(nazwa)}</code>{szczegoly}</td>"
			f"<td class='liczba'>{s['num_statements']}</td><td class='liczba'>{s['missing_lines']}</td>"
			f"<td><div class='pasek'><div class='{kolor_pokrycia(procent)}' style='width:{procent:.0f}%'></div></div></td>"
			f"<td class='liczba'>{procent:.0f}%</td></tr>"
		)
	return "\n".join(wiersze)


def main():
	if len(sys.argv) not in (3, 4):
		sys.exit(__doc__)
	testy = czytaj_junit(sys.argv[1])
	pokrycie = None
	if len(sys.argv) == 4 and os.path.exists(sys.argv[3]):
		with open(sys.argv[3], encoding="utf-8") as plik:
			pokrycie = json.load(plik)

	licz = lambda w: sum(1 for t in testy if t["wynik"] == w)
	zle = licz("failure") + licz("error")
	status = ("Testy nie przeszły", "zly") if zle else ("Wszystkie testy przeszły", "ok")
	if not testy:
		status = ("Brak wyników testów – moduł się nie zainstalował? Zobacz odoo.log", "zly")

	env = os.environ.get
	meta = [("Wygenerowano", datetime.now().strftime("%Y-%m-%d %H:%M"))]
	if env("CI_COMMIT_REF_NAME"):
		meta.append(("Gałąź", env("CI_COMMIT_REF_NAME")))
	if env("CI_COMMIT_SHORT_SHA"):
		meta.append(("Commit", f"{env('CI_COMMIT_SHORT_SHA')} – {(env('CI_COMMIT_TITLE') or '')[:120]}"))
	if env("ODOO_VERSION"):
		meta.append(("Odoo", env("ODOO_VERSION")))
	link = ""
	if env("CI_PIPELINE_URL"):
		link = f" · <a href='{escape(env('CI_PIPELINE_URL'))}'>pipeline #{escape(env('CI_PIPELINE_IID') or '')}</a>"

	kafelki = [
		("Testy", len(testy), ""),
		("Zaliczone", licz("ok"), "ok"),
		("Niepowodzenia i błędy", zle, "zly" if zle else ""),
		("Znane błędy (pominięte)", licz("skipped"), "uwaga" if licz("skipped") else ""),
		*([("Do przeniesienia na 16.0", licz("przeniesienie"), "")] if licz("przeniesienie") else []),
		("Czas testów", f"{sum(t['czas'] for t in testy):.0f} s", ""),
	]
	sekcja_pokrycia = ""
	if pokrycie:
		calosc = pokrycie["totals"]["percent_covered"]
		kafelki.append(("Pokrycie kodu", f"{calosc:.0f}%", kolor_pokrycia(calosc)))
		sekcja_pokrycia = f"""
<h2>Pokrycie kodu</h2>
<p class="opis">Które pliki modułu wykonują się w czasie testów – od najsłabiej pokrytych. Pokrycie nie mówi,
czy wynik został sprawdzony; pokazuje miejsca bez testów. Rozwiń „linie bez testu”, by zobaczyć numery linii.</p>
<table><thead><tr><th>Plik</th><th>Instrukcje</th><th>Bez testu</th><th style="width:30%">Pokrycie</th><th></th></tr></thead>
<tbody>{html_pokrycie(pokrycie)}</tbody></table>"""

	html = f"""<!DOCTYPE html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Raport testów – hfb_xmlmap_exporter</title>
<style>
:root {{ --ok:#1f7a3d; --ok-t:#e5f4ea; --zly:#b42318; --zly-t:#fdecea; --uwaga:#9a6700; --uwaga-t:#fff4d6;
  --tekst:#1f2328; --szary:#59636e; --linia:#d8dee4; --tlo:#f6f8fa; }}
* {{ box-sizing:border-box; }}
body {{ font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; color:var(--tekst); margin:0; background:#fff; }}
main {{ max-width:1100px; margin:0 auto; padding:24px; }}
h1 {{ font-size:24px; margin:0 0 4px; }} h2 {{ font-size:19px; margin:32px 0 8px; }}
.meta {{ color:var(--szary); font-size:13px; margin-bottom:16px; }}
.status {{ padding:12px 16px; border-radius:8px; font-weight:600; margin-bottom:16px; }}
.status.ok {{ background:var(--ok-t); color:var(--ok); }} .status.zly {{ background:var(--zly-t); color:var(--zly); }}
.kafelki {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; }}
.kafelek {{ border:1px solid var(--linia); border-radius:8px; padding:12px; }}
.kafelek .wartosc {{ font-size:26px; font-weight:600; }} .kafelek .nazwa {{ color:var(--szary); font-size:13px; }}
.kafelek.ok .wartosc {{ color:var(--ok); }} .kafelek.zly .wartosc {{ color:var(--zly); }} .kafelek.uwaga .wartosc {{ color:var(--uwaga); }}
.opis {{ color:var(--szary); font-size:14px; margin:0 0 8px; }}
table {{ width:100%; border-collapse:collapse; font-size:14px; }}
th {{ text-align:left; font-weight:600; color:var(--szary); border-bottom:2px solid var(--linia); padding:6px 8px; }}
td {{ border-bottom:1px solid var(--linia); padding:6px 8px; vertical-align:top; }}
td.liczba {{ text-align:right; white-space:nowrap; font-variant-numeric:tabular-nums; }}
code {{ font:12px ui-monospace,SFMono-Regular,Menlo,monospace; color:var(--szary); }}
.znacznik {{ display:inline-block; padding:1px 8px; border-radius:10px; font-size:12px; font-weight:600; white-space:nowrap; }}
.znacznik.ok {{ background:var(--ok-t); color:var(--ok); }} .znacznik.zly {{ background:var(--zly-t); color:var(--zly); }}
.znacznik.uwaga {{ background:var(--uwaga-t); color:var(--uwaga); }}
.znacznik.szary {{ background:var(--tlo); color:var(--szary); }}
details summary {{ cursor:pointer; color:var(--szary); font-size:12px; }}
pre {{ background:var(--tlo); padding:8px; border-radius:6px; white-space:pre-wrap; font-size:12px; max-height:320px; overflow:auto; }}
.pasek {{ background:var(--tlo); border-radius:4px; height:10px; margin-top:5px; }}
.pasek div {{ height:10px; border-radius:4px; }}
.pasek .ok {{ background:var(--ok); }} .pasek .uwaga {{ background:#d4a72c; }} .pasek .zly {{ background:var(--zly); }}
</style></head>
<body><main>
<h1>Raport testów – hfb_xmlmap_exporter</h1>
<div class="meta">{" · ".join(f"{escape(k)}: {escape(str(v))}" for k, v in meta)}{link}</div>
<div class="status {status[1]}">{escape(status[0])}</div>
<div class="kafelki">{"".join(f"<div class='kafelek {c}'><div class='wartosc'>{escape(str(w))}</div><div class='nazwa'>{escape(n)}</div></div>" for n, w, c in kafelki)}</div>

<h2>Testy</h2>
<p class="opis">Najpierw niepowodzenia, potem znane błędy (testy oznaczone <code>@znany_blad</code> – opisują błąd modułu,
którego jeszcze nie poprawiono), potem zaliczone. Opis grup i zasad: <code>tests/README.md</code>.</p>
<table><thead><tr><th>Wynik</th><th>Grupa</th><th>Test</th><th>Czas</th></tr></thead>
<tbody>{html_testy(testy)}</tbody></table>
{sekcja_pokrycia}
</main></body></html>
"""
	with open(sys.argv[2], "w", encoding="utf-8") as plik:
		plik.write(html)
	print(f"Raport: {sys.argv[2]}")


if __name__ == "__main__":
	main()
