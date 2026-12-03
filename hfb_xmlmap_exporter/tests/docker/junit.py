#!/usr/bin/env python3
"""Log testów Odoo (--log-level=test) -> raport JUnit XML dla GitLab CI.

	python3 junit.py <log> <raport.xml>

Kod wyjścia: 0 - wszystkie testy przeszły; 1 - błędy/niepowodzenia albo brak podsumowania
(np. moduł się nie zainstalował). Testy oznaczone @znany_blad są raportowane jako pominięte.
"""
import re
import sys
from datetime import datetime
from xml.etree import ElementTree as ET

LINIA = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+) \d+ (\w+) \S+ (odoo\.[\w.]+): (.*)$")
START = re.compile(r"Starting (\w+)\.(\w+) \.\.\.")
BLAD = re.compile(r"(FAIL|ERROR): (\w+)\.(\w+)")
POMINIETY = re.compile(r"skipped (\w+)\.(\w+) : (.*)")
PODSUMOWANIE = re.compile(r"(\d+) failed, (\d+) error\(s\) of (\d+) tests")


def czytaj(sciezka):
	testy = {}      # (klasa, metoda) -> {"modul", "wynik", "tresc", "czas"}
	podsumowanie = None
	biezacy = None  # rekord, do którego dopisywany jest traceback
	trwa = None     # (rekord, chwila startu) - czas testu = do startu następnego / podsumowania

	def zamknij(chwila):
		nonlocal trwa
		if trwa:
			rek, start = trwa
			rek["czas"] = max((chwila - start).total_seconds(), 0.0)
			trwa = None
	with open(sciezka, encoding="utf-8", errors="replace") as plik:
		for wiersz in plik:
			m = LINIA.match(wiersz.rstrip("\n"))
			if not m:
				if biezacy is not None:
					biezacy["tresc"] += wiersz
				continue
			biezacy = None
			znacznik, _poziom, logger, tekst = m.groups()
			chwila = datetime.strptime(znacznik, "%Y-%m-%d %H:%M:%S,%f")
			if s := START.search(tekst):
				zamknij(chwila)
				rek = testy.setdefault(s.groups(), {"modul": logger, "wynik": "ok", "tresc": "", "czas": 0.0})
				trwa = (rek, chwila)
			elif b := BLAD.match(tekst):
				rodzaj, klasa, metoda = b.groups()
				rek = testy.setdefault((klasa, metoda), {"modul": logger, "wynik": "ok", "tresc": "", "czas": 0.0})
				rek["wynik"] = "failure" if rodzaj == "FAIL" else "error"
				rek["tresc"] += tekst + "\n"
				biezacy = rek
			elif p := POMINIETY.match(tekst):
				klasa, metoda, powod = p.groups()
				rek = testy.setdefault((klasa, metoda), {"modul": logger, "wynik": "ok", "tresc": "", "czas": 0.0})
				rek["wynik"], rek["tresc"] = "skipped", powod
			elif p := PODSUMOWANIE.search(tekst):
				zamknij(chwila)
				podsumowanie = tuple(int(x) for x in p.groups())
	return testy, podsumowanie


def zapisz(testy, sciezka):
	licz = lambda w: sum(1 for t in testy.values() if t["wynik"] == w)
	suite = ET.Element("testsuite", name="hfb_xmlmap_exporter", tests=str(len(testy)),
		time=f"{sum(t['czas'] for t in testy.values()):.3f}",
		failures=str(licz("failure")), errors=str(licz("error")), skipped=str(licz("skipped")))
	for (klasa, metoda), t in testy.items():
		grupa = t["modul"].split(".tests.", 1)[-1]
		case = ET.SubElement(suite, "testcase", classname=f"{grupa}.{klasa}", name=metoda,
			time=f"{t['czas']:.3f}")
		if t["wynik"] != "ok":
			el = ET.SubElement(case, t["wynik"], message=t["tresc"].splitlines()[0][:300] if t["tresc"] else "")
			el.text = t["tresc"]
	ET.ElementTree(suite).write(sciezka, encoding="utf-8", xml_declaration=True)


def main():
	if len(sys.argv) != 3:
		sys.exit(__doc__)
	testy, podsumowanie = czytaj(sys.argv[1])
	zapisz(testy, sys.argv[2])
	if podsumowanie is None:
		print("Brak podsumowania testów w logu - instalacja modułu albo uruchomienie testów nie powiodło się.")
		return 1
	failed, errors, total = podsumowanie
	pominiete = sum(1 for t in testy.values() if t["wynik"] == "skipped")
	print(f"Testy: {total}, niepowodzenia: {failed}, błędy: {errors}, pominięte (znane błędy, do przeniesienia na 16.0): {pominiete}")
	najwolniejsze = sorted(testy.items(), key=lambda kv: -kv[1]["czas"])[:5]
	print("Najwolniejsze: " + ", ".join(f"{k[0]}.{k[1]} {t['czas']:.1f}s" for k, t in najwolniejsze))
	return 1 if failed or errors or total == 0 else 0


if __name__ == "__main__":
	sys.exit(main())
