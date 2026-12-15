# -*- coding: utf-8 -*-
# vim: tabstop=4 softtabstop=0 shiftwidth=4 smarttab expandtab fileformat=unix
#################################################################################
#
# Odoo, Open ERP Source Management Solution
# Copyright (C) 2014-2027 Hadron for Business sp. z o.o. (http://hadronforbusiness.com)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
#################################################################################
# UWAGA / NOTICE:
# "XET" oraz nazwa "Hadron for Business" są zastrzeżonymi znakami towarowymi
# "XET" and "Hadron for Business" are trademarks of Hadron for Business sp. z o.o.
#
# Sam kod jest objęty licencją AGPLv3, ale koncepcje, pomysły i rozwiązania
# biznesowe w nim zawarte nie są objęte tą licencją i pozostają własnością
# autora.
# The code is licensed under AGPLv3, but the concepts, ideas and business
# solutions contained herein are not covered by this license and remain the
# property of the author.
#################################################################################
"""Limity API KSeF (#33).

Etap 3: tabela limitów MF na środowisko (zapas, udział importu), zakładka „Limity API” w konfiguracji KSeF,
licznik wywołań z rezerwacją przed każdym żądaniem (okna przesuwne 1 s / 60 s / 60 min), blokada po 429
zawężona do grupy endpointów.
Etap 2: blokada po HTTP 429. KSeF nalicza limity dla pary kontekst (NIP) i adres IP, osobno na każdym
środowisku (ksef-docs `limity/limity-api.md`). Po odpowiedzi 429 wszystkie żądania tej pary (środowisko,
NIP) czekają do terminu z nagłówka `Retry-After` – powtarzane przekroczenia wydłużają blokadę po stronie
KSeF. Na razie blokada obejmuje cały NIP; etap 3 zawęża ją do grupy endpointów.
"""
import logging
import re
import zlib
from contextlib import contextmanager
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields, models
from odoo.modules import module as odoo_module

_logger = logging.getLogger(__name__)

# Limity produkcyjne MF (ksef-docs `limity/limity-api.md`, 14.09.2026; KSeF TE ma 10× wyższe – moduł stosuje
# produkcyjne także na TE). Każdy endpoint ma własny licznik; „Pozostałe” – limit domyślny, osobno dla każdego
# innego chronionego endpointu (m.in. logowanie i odświeżanie tokenu, odczyt tokenu).
# (grupa, opis, metoda, ścieżka, req/s, req/min, req/h, udział importu % – None: nie dotyczy)
LIMITY_MF = [
	("sesja_online_otwarcie", "Otwarcie sesji interaktywnej", "POST", "/sessions/online", 10, 30, 120, None),
	("sesja_online_faktura", "Wysłanie faktury", "POST", "/sessions/online/{ref}/invoices", 10, 30, 180, None),
	("sesja_online_zamkniecie", "Zamknięcie sesji interaktywnej", "POST", "/sessions/online/{ref}/close", 20, 60, 240, None),
	("sesja_wsadowa_otwarcie", "Otwarcie sesji wsadowej", "POST", "/sessions/batch", 10, 20, 60, None),
	("sesja_wsadowa_zamkniecie", "Zamknięcie sesji wsadowej", "POST", "/sessions/batch/{ref}/close", 20, 40, 120, None),
	("status_faktury", "Status faktury w sesji", "GET", "/sessions/{ref}/invoices/{invoiceRef}", 30, 120, 1200, None),
	("lista_sesji", "Lista sesji", "GET", "/sessions", 5, 10, 60, None),
	("faktury_sesji", "Faktury sesji", "GET", "/sessions/{ref}/invoices", 10, 20, 200, None),
	("faktury_sesji_bledne", "Faktury sesji przetworzone z błędem", "GET", "/sessions/{ref}/invoices/failed", 10, 20, 200, None),
	("sesje_pozostale", "Pozostałe zapytania o sesje (status sesji, UPO)", "GET", "/sessions/*", 10, 120, 1200, None),
	("lista_metadanych", "Lista metadanych faktur", "POST", "/invoices/query/metadata", 8, 16, 20, 100),
	("eksport", "Eksport paczki faktur", "POST", "/invoices/exports", 8, 16, 20, 100),
	("eksport_status", "Status eksportu paczki faktur", "GET", "/invoices/exports/{ref}", 10, 60, 600, 100),
	("faktura_po_numerze", "Pobranie faktury po numerze KSeF", "GET", "/invoices/ksef/{ksefNumber}", 8, 16, 64, 100),
	("pozostale", "Pozostałe – każdy endpoint osobno (m.in. logowanie, odświeżanie i odczyt tokenu)", "*", "/*", 10, 30, 120, 50),
]
ZAPAS_MF = 80		# % limitu wykorzystywany przez moduł
SRODOWISKA = [("test", "Środowisko testowe API v2"), ("production", "Środowisko produkcyjne API v2")]

# Zasoby publiczne – bez limitów chronionych (limity-api.md: `/auth/challenge` ma własną ochronę, 60/s na IP)
PUBLICZNE = {("POST", "/auth/challenge"), ("GET", "/security/public-key-certificates")}
OKNA = ((1, "req_s", "sekundę"), (60, "req_min", "minutę"), (3600, "req_h", "godzinę"))


def _wzorzec(endpoint):
	if endpoint == "/*":
		return None
	if endpoint.endswith("/*"):
		return re.compile("^" + re.escape(endpoint[:-2]) + "/.+$")
	return re.compile("^" + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(endpoint)) + "$")


# Kolejność dopasowania: najpierw ścieżki z mniejszą liczbą zmiennych (np. .../invoices/failed przed
# .../invoices/{invoiceRef}), dłuższe przed krótszymi, `/sessions/*` na końcu
_WZORCE = sorted(
	[(grupa, metoda, _wzorzec(endpoint), endpoint) for grupa, _o, metoda, endpoint, *_r in LIMITY_MF if endpoint != "/*"],
	key=lambda w: (w[3].endswith("/*"), w[3].count("{"), -len(w[3])))


def sciezka_api(sciezka):
	"""Ścieżka endpointu bez prefiksu wersji API (`/v2`, `/api/v2`)."""
	return re.sub(r"^/(api/)?v2(?=/|$)", "", sciezka or "") or "/"


def _szablon(sciezka):
	"""Ścieżka z numerami referencyjnymi i numerami KSeF zamienionymi na {ref} – klucz licznika „Pozostałe”."""
	return "/".join("{ref}" if (re.search(r"\d", s) and ("-" in s or len(s) >= 10)) else s
		for s in sciezka.split("/"))


def klasyfikuj(metoda, sciezka):
	"""(grupa, klucz) wywołania; (None, None) – zasób publiczny bez limitu. Klucz rozróżnia endpointy
	w grupie „Pozostałe” (każdy ma własny licznik)."""
	metoda = (metoda or "").upper()
	sciezka = sciezka_api(sciezka)
	if (metoda, sciezka) in PUBLICZNE:
		return None, None
	for grupa, m, wzorzec, _e in _WZORCE:
		if m == metoda and wzorzec.match(sciezka):
			return grupa, grupa
	return "pozostale", f"{metoda} {_szablon(sciezka)}"


@contextmanager
def osobna_transakcja(env):
	"""Środowisko w osobnej, od razu zatwierdzanej transakcji (superużytkownik). Podczas testów Odoo
	(`odoo.modules.module.current_test`) – bieżąca transakcja: osobny kursor zatwierdziłby dane na stałe
	w bazie testowej i przeniósł je do kolejnych testów."""
	if getattr(odoo_module, "current_test", None):
		yield env(su=True)
		return
	with env.registry.cursor() as cr:
		yield api.Environment(cr, SUPERUSER_ID, {})


class KsefApiBlokada(models.Model):
	_name = "ksef.api.blokada"
	_description = "Blokada API KSeF po HTTP 429"
	_order = "do desc"

	srodowisko = fields.Char(string="Środowisko KSeF", required=True, index=True)
	nip = fields.Char(string="NIP (kontekst)", required=True, index=True)
	grupa = fields.Char(string="Grupa endpointów", index=True,
		help="Grupa z tabeli limitów; pusta – cały NIP (zasób publiczny, blokady sprzed 2.72).")
	do = fields.Datetime(string="Zablokowane do", required=True)
	przyczyna = fields.Char(string="Przyczyna")

	def _osobna_transakcja(self):
		return osobna_transakcja(self.env)

	@api.model
	def _aktywna(self, srodowisko, nip, grupa=None):
		"""Najdłuższa trwająca blokada dla (środowisko, NIP): grupy `grupa` albo całego NIP-u."""
		return self.sudo().search([
			("srodowisko", "=", srodowisko or ""), ("nip", "=", nip or ""),
			("do", ">", fields.Datetime.now()),
			"|", ("grupa", "=", False), ("grupa", "=", grupa or False),
		], order="do desc", limit=1)

	@api.model
	def _zapisz(self, srodowisko, nip, do, przyczyna, grupa=None):
		"""Zapis blokady w osobnej transakcji – zostaje także wtedy, gdy operacja zostanie wycofana
		(np. komunikat dla użytkownika po kliknięciu przycisku). Termin tylko się wydłuża."""
		with self._osobna_transakcja() as env:
			blokady = env[self._name]
			klucz = [("srodowisko", "=", srodowisko or ""), ("nip", "=", nip or ""), ("grupa", "=", grupa or False)]
			rekord = blokady.search(klucz, limit=1)
			if rekord:
				rekord.write({"do": max(rekord.do, do), "przyczyna": przyczyna})
			else:
				blokady.create({"srodowisko": srodowisko or "", "nip": nip or "", "grupa": grupa or False,
					"do": do, "przyczyna": przyczyna})
		_logger.warning("[KSeF] Limit API: blokada %s/%s/%s do %s (%s)", srodowisko, nip, grupa or "*", do, przyczyna)


class KsefApiWywolanie(models.Model):
	"""Wywołanie chronionego endpointu API KSeF – licznik limitów (okna przesuwne, wpisy z ostatniej godziny)."""
	_name = "ksef.api.wywolanie"
	_description = "Wywołanie API KSeF (licznik limitów)"
	_order = "czas desc, id desc"
	_log_access = False

	srodowisko = fields.Char(string="Środowisko KSeF", required=True, index=True)
	nip = fields.Char(string="NIP (kontekst)", required=True, index=True)
	grupa = fields.Char(string="Grupa", required=True, index=True)
	klucz = fields.Char(string="Endpoint", required=True, index=True)
	czas = fields.Datetime(string="Czas", required=True, index=True)
	import_ = fields.Boolean(string="Import")

	@api.model
	def _ocen(self, srodowisko, nip, grupa, klucz, import_=False):
		"""None – jest miejsce; (termin, przyczyna) – brak miejsca do terminu. Liczy w bieżącym środowisku."""
		limit = self.env["ksef.api.limit"].sudo().search(
			[("srodowisko", "=", srodowisko), ("grupa", "=", grupa)], limit=1)
		if not limit or not limit.aktywny:
			return None
		teraz = fields.Datetime.now()
		baza = [("srodowisko", "=", srodowisko), ("nip", "=", nip), ("klucz", "=", klucz)]
		for sekundy, pole, nazwa in OKNA:
			prog = max(1, limit[pole] * limit.zapas // 100)
			kontrole = [(prog, baza, "")]
			if import_ and limit.dotyczy_importu and limit.udzial_importu < 100:
				kontrole.append((prog * limit.udzial_importu // 100, baza + [("import_", "=", True)], ", udział importu"))
			for dozwolone, domena, dopisek in kontrole:
				ostatnie = self.sudo().search(domena + [("czas", ">", teraz - timedelta(seconds=sekundy))],
					order="czas desc, id desc", limit=max(dozwolone, 1))
				if len(ostatnie) >= max(dozwolone, 1) or dozwolone <= 0:
					termin = (ostatnie[-1].czas + timedelta(seconds=sekundy)) if dozwolone > 0 else teraz + timedelta(hours=1)
					termin = max(termin, teraz + timedelta(seconds=1))
					return termin, f"limit „{limit.name}”: {dozwolone}/{nazwa}{dopisek}"
		return None

	@staticmethod
	def _klucz_blokady(srodowisko, nip, klucz):
		return zlib.crc32(f"ksef_api|{srodowisko}|{nip}|{klucz}".encode())

	@api.model
	def _zarezerwuj(self, srodowisko, nip, grupa, klucz, import_=False):
		"""Rezerwacja przed żądaniem: wpis do licznika albo (termin, przyczyna), gdy brak miejsca. Osobna,
		od razu zatwierdzana transakcja z blokadą doradczą (kilka workerów Odoo) – nie blokuje transakcji faktury."""
		with osobna_transakcja(self.env) as env:
			wywolania = env[self._name]
			env.cr.execute("SELECT pg_advisory_xact_lock(%s)", [self._klucz_blokady(srodowisko, nip, klucz)])
			teraz = fields.Datetime.now()
			env.cr.execute("DELETE FROM ksef_api_wywolanie WHERE czas < %s", [teraz - timedelta(hours=1)])
			wywolania.invalidate_model()
			brak = wywolania._ocen(srodowisko, nip, grupa, klucz, import_)
			if brak:
				return brak
			wywolania.create({"srodowisko": srodowisko, "nip": nip, "grupa": grupa, "klucz": klucz,
				"czas": teraz, "import_": bool(import_)})
		return None


class KsefApiLimit(models.Model):
	_name = "ksef.api.limit"
	_description = "Limit API KSeF"
	_order = "srodowisko, sequence, id"

	srodowisko = fields.Selection(SRODOWISKA, string="Środowisko KSeF", required=True, index=True)
	sequence = fields.Integer(default=10)
	grupa = fields.Char(string="Grupa", required=True, readonly=True)
	name = fields.Char(string="Operacja", required=True, readonly=True)
	metoda = fields.Char(string="Metoda", readonly=True)
	endpoint = fields.Char(string="Endpoint", readonly=True)
	req_s = fields.Integer(string="Na sekundę", required=True)
	req_min = fields.Integer(string="Na minutę", required=True)
	req_h = fields.Integer(string="Na godzinę", required=True)
	aktywny = fields.Boolean(string="Kontrola", default=True,
		help="Wyłączenie – moduł nie pilnuje tego limitu (KSeF nadal go stosuje).")
	zapas = fields.Integer(string="Zapas %", default=ZAPAS_MF,
		help="Jaką część limitu MF moduł wykorzystuje (np. 80 – najwyżej 80% limitu).")
	dotyczy_importu = fields.Boolean(string="Dotyczy importu", readonly=True)
	udzial_importu = fields.Integer(string="Udział importu %",
		help="Jaką część puli tej operacji mogą zużyć operacje importu; reszta zostaje dla wysyłki.")
	zablokowane_do = fields.Datetime(string="Zablokowane do", compute="_compute_zablokowane_do",
		help="Termin z ostatniej odpowiedzi KSeF HTTP 429 dla NIP-u konfiguracji.")
	wykorzystanie_h = fields.Integer(string="Wywołania (60 min)", compute="_compute_wykorzystanie",
		help="Wywołania z tej bazy dla NIP-u konfiguracji w ostatniej godzinie; „Pozostałe” – najczęściej "
			"wywoływany endpoint.")
	prog_h = fields.Integer(string="Próg modułu (60 min)", compute="_compute_wykorzystanie")
	wykorzystanie = fields.Char(string="Wykorzystanie (60 min)", compute="_compute_wykorzystanie",
		help="Wywołania w ostatniej godzinie / próg modułu (limit × zapas). Zielone – poniżej zapasu, żółte – "
			"zapas wyczerpany (moduł wstrzymuje wywołania), czerwone – limit MF osiągnięty albo blokada po 429.")
	stan_wykorzystania = fields.Selection([("ok", "Poniżej zapasu"), ("zapas", "Zapas wyczerpany"),
		("limit", "Limit osiągnięty")], compute="_compute_wykorzystanie")

	_ksef_api_limit_uniq = models.Constraint(
		"UNIQUE(srodowisko, grupa)",
		"Limit dla tej operacji i środowiska już istnieje.",
	)
	_ksef_api_limit_dodatnie = models.Constraint(
		"CHECK(req_s > 0 AND req_min > 0 AND req_h > 0 AND zapas > 0 AND zapas <= 100"
		" AND udzial_importu >= 0 AND udzial_importu <= 100)",
		"Limity muszą być dodatnie, zapas i udział importu w przedziale 1–100% (udział: 0–100%).",
	)

	@api.depends_context("ksef_nip")
	def _compute_zablokowane_do(self):
		"""Blokada po 429 dla NIP-u z kontekstu (zakładka w konfiguracji) – na razie cały NIP (etap 2)."""
		nip = self.env.context.get("ksef_nip")
		Blokada = self.env["ksef.api.blokada"]
		for rekord in self:
			blokada = Blokada._aktywna(rekord.srodowisko, nip, rekord.grupa) if nip else Blokada
			rekord.zablokowane_do = blokada.do if blokada else False

	@api.depends_context("ksef_nip")
	@api.depends("req_h", "zapas", "srodowisko", "grupa")
	def _compute_wykorzystanie(self):
		nip = self.env.context.get("ksef_nip")
		Wywolanie = self.env["ksef.api.wywolanie"].sudo()
		od = fields.Datetime.now() - timedelta(hours=1)
		for rekord in self:
			liczba = 0
			if nip:
				grupy = Wywolanie._read_group([("srodowisko", "=", rekord.srodowisko), ("nip", "=", nip),
					("grupa", "=", rekord.grupa), ("czas", ">", od)], ["klucz"], ["__count"])
				liczba = max([n for _k, n in grupy], default=0)
			prog = max(1, rekord.req_h * rekord.zapas // 100)
			rekord.wykorzystanie_h = liczba
			rekord.prog_h = prog
			rekord.wykorzystanie = f"{liczba} / {prog}"
			if liczba >= rekord.req_h or rekord.zablokowane_do:
				rekord.stan_wykorzystania = "limit"
			elif liczba >= prog:
				rekord.stan_wykorzystania = "zapas"
			else:
				rekord.stan_wykorzystania = "ok"

	@staticmethod
	def _wartosci_mf(poz, kolejnosc):
		grupa, opis, metoda, endpoint, s, m, h, udzial = poz
		return {
			"grupa": grupa, "name": opis, "metoda": metoda, "endpoint": endpoint, "sequence": kolejnosc,
			"req_s": s, "req_min": m, "req_h": h, "zapas": ZAPAS_MF, "aktywny": True,
			"dotyczy_importu": udzial is not None, "udzial_importu": udzial or 0,
		}

	@api.model
	def _uzupelnij_limity_mf(self):
		"""Instalacja i aktualizacja modułu: brakujące wiersze z wartościami MF; zmienione ręcznie – bez zmian."""
		istniejace = {(r.srodowisko, r.grupa) for r in self.sudo().search([])}
		nowe = [dict(self._wartosci_mf(poz, i * 10), srodowisko=srodowisko)
			for srodowisko, _opis in SRODOWISKA for i, poz in enumerate(LIMITY_MF, 1)
			if (srodowisko, poz[0]) not in istniejace]
		if nowe:
			self.sudo().create(nowe)
		return True

	@api.model
	def _przywroc_limity_mf(self, srodowisko):
		"""Przycisk „Przywróć limity MF”: wartości MF (limity, zapas, udział, kontrola) dla środowiska."""
		self._uzupelnij_limity_mf()
		wiersze = {r.grupa: r for r in self.sudo().search([("srodowisko", "=", srodowisko)])}
		for i, poz in enumerate(LIMITY_MF, 1):
			wiersz = wiersze.get(poz[0])
			if wiersz:
				wiersz.write(self._wartosci_mf(poz, i * 10))
		return True


class CommunicationProviderKsefLimity(models.Model):
	_inherit = "communication.provider.ksef"

	ksef_api_limit_ids = fields.Many2many(
		"ksef.api.limit", string="Limity API", compute="_compute_ksef_api_limit_ids",
		inverse="_inverse_ksef_api_limit_ids",
		help="Limity MF dla środowiska tej konfiguracji – wspólne dla wszystkich konfiguracji tego środowiska.")

	@api.depends("environment")
	def _compute_ksef_api_limit_ids(self):
		Limit = self.env["ksef.api.limit"].sudo()
		for rekord in self:
			rekord.ksef_api_limit_ids = Limit.search([("srodowisko", "=", rekord.environment)])

	def _inverse_ksef_api_limit_ids(self):
		"""Zmiany wierszy zapisują się w samych limitach (wspólnych dla środowiska) – nic do zrobienia."""

	def action_ksef_api_limity_przywroc(self):
		self.ensure_one()
		self.env["ksef.api.limit"]._przywroc_limity_mf(self.environment)
		return {
			"type": "ir.actions.client", "tag": "display_notification",
			"params": {"title": "Limity API", "type": "success",
				"message": "Przywrócono limity MF dla środowiska tej konfiguracji.",
				"next": {"type": "ir.actions.client", "tag": "soft_reload"}},
		}

#EoF
