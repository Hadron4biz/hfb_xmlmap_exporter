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
"""Termin dosłania faktury offline do KSeF (#27, etap 4, 2.50) - wg tryby-offline.md:

- offline24: do następnego dnia roboczego po dacie wystawienia,
- offline: do następnego dnia roboczego po zakończeniu niedostępności,
- awaryjny: 7 dni roboczych od zakończenia awarii; kolejna awaria w tym okresie liczy termin od nowa,
- awaria ogłoszona w okresie dosyłania (offline24/offline) - 7 dni roboczych od zakończenia ostatniej awarii,
- awaria całkowita (także ogłoszona w okresie dosyłania) - bez obowiązku przesłania, bez terminu.

Dni robocze: bez sobót, niedziel i dni ustawowo wolnych z tabeli „Dni ustawowo wolne (KSeF)” (ksef.dzien.wolny) -
wspólnej dla firm (termin jest ustawowy, wolne dni firmy go nie wydłużają), wypełnianej wyliczeniem (ustawa o dniach
wolnych od pracy; Wigilia od 2025) i poprawianej przez administratora (wpisy ręczne, wyłączenie wpisu).
Koniec dnia liczony w czasie polskim. Po upływie terminu monitor NIE wysyła na siłę (decyzja 1A): faktura
oznaczona „termin przekroczony”, wpis w chatterze i zadanie dla osoby odpowiedzialnej.
"""
import logging
from datetime import date, datetime, time, timedelta

import pytz
from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

STREFA = pytz.timezone("Europe/Warsaw")
SWIETA_STALE = (
	(1, 1, "Nowy Rok"), (1, 6, "Święto Trzech Króli"), (5, 1, "Święto Pracy"), (5, 3, "Święto Konstytucji 3 Maja"),
	(8, 15, "Wniebowzięcie Najświętszej Maryi Panny"), (11, 1, "Wszystkich Świętych"),
	(11, 11, "Narodowe Święto Niepodległości"), (12, 25, "Boże Narodzenie (pierwszy dzień)"),
	(12, 26, "Boże Narodzenie (drugi dzień)"),
)


def wielkanoc(rok):
	"""Niedziela Wielkanocna (algorytm Meeusa/Jonesa/Butchera, kalendarz gregoriański)."""
	a, b, c = rok % 19, rok // 100, rok % 100
	d, e = b // 4, b % 4
	f = (b + 8) // 25
	g = (b - f + 1) // 3
	h = (19 * a + b - d - g + 15) % 30
	i, k = c // 4, c % 4
	l = (32 + 2 * e + 2 * i - h - k) % 7
	m = (a + 11 * h + 22 * l) // 451
	miesiac = (h + l - 7 * m + 114) // 31
	dzien = (h + l - 7 * m + 114) % 31 + 1
	return date(rok, miesiac, dzien)


def swieta_nazwy(rok):
	"""Dni ustawowo wolne od pracy w Polsce w danym roku: {dzień: nazwa} - wyliczenie do tabeli ksef.dzien.wolny."""
	w = wielkanoc(rok)
	dni = {date(rok, m, d): nazwa for m, d, nazwa in SWIETA_STALE}
	dni.update({w: "Wielkanoc", w + timedelta(days=1): "Poniedziałek Wielkanocny",
		w + timedelta(days=49): "Zielone Świątki", w + timedelta(days=60): "Boże Ciało"})
	if rok >= 2025:
		dni[date(rok, 12, 24)] = "Wigilia Bożego Narodzenia"	# dzień wolny od 2025
	return dni


def swieta(rok):
	return set(swieta_nazwy(rok))


def dzien_roboczy(d, wolne=None):
	"""wolne - zbiór dni wolnych (z tabeli); bez niego - wyliczenie ustawowe."""
	return d.weekday() < 5 and d not in (wolne if wolne is not None else swieta(d.year))


def nastepny_dzien_roboczy(d, wolne=None):
	d += timedelta(days=1)
	while not dzien_roboczy(d, wolne):
		d += timedelta(days=1)
	return d


def dni_robocze_po(d, n, wolne=None):
	"""n-ty dzień roboczy po dniu d (d nie wliczany)."""
	for _i in range(n):
		d = nastepny_dzien_roboczy(d, wolne)
	return d


def data_lokalna(chwila_utc):
	"""Dzień w czasie polskim dla chwili zapisanej w Odoo (UTC, bez strefy)."""
	return pytz.utc.localize(chwila_utc).astimezone(STREFA).date()


def koniec_dnia_utc(d):
	"""23:59:59 dnia d w czasie polskim jako chwila UTC (bez strefy) - do pól Datetime."""
	return STREFA.localize(datetime.combine(d, time(23, 59, 59))).astimezone(pytz.utc).replace(tzinfo=None)


def poczatek_dnia_utc(d):
	return STREFA.localize(datetime.combine(d, time.min)).astimezone(pytz.utc).replace(tzinfo=None)


class KsefDzienWolny(models.Model):
	_name = "ksef.dzien.wolny"
	_description = "Dzień ustawowo wolny (KSeF)"
	_order = "data"

	data = fields.Date(string="Dzień", required=True)
	name = fields.Char(string="Nazwa", required=True)
	active = fields.Boolean(default=True,
		help="Wyłączony wpis - dzień traktowany jako roboczy (np. po zmianie ustawy). Wyliczenie go nie przywraca.")
	zrodlo = fields.Selection([("wyliczony", "Wyliczony (moduł)"), ("reczny", "Wpis ręczny")], string="Źródło",
		default="reczny", required=True, readonly=True)

	@api.constrains("data")
	def _check_data_unikalna(self):
		for dzien in self:
			if self.with_context(active_test=False).search_count([("data", "=", dzien.data), ("id", "!=", dzien.id)]):
				raise ValidationError(_("Dzień %s jest już na liście dni ustawowo wolnych (także wśród wyłączonych).") % dzien.data)

	@api.model
	def _ksef_uzupelnij_rok(self, rok):
		"""Dopisuje brakujące dni wyliczone dla roku; nie przywraca wpisów wyłączonych ani nie zmienia ręcznych."""
		Model = self.sudo().with_context(active_test=False)
		istniejace = set(Model.search([("data", ">=", date(rok, 1, 1)), ("data", "<=", date(rok, 12, 31))]).mapped("data"))
		nowe = [{"data": d, "name": n, "zrodlo": "wyliczony"} for d, n in sorted(swieta_nazwy(rok).items()) if d not in istniejace]
		if nowe:
			Model.create(nowe)
		return len(nowe)

	@api.model
	def _cron_uzupelnij_lata(self):
		"""Rok bieżący i 2 kolejne (zadanie zaplanowane, instalacja i aktualizacja modułu)."""
		rok = fields.Date.today().year
		for r in range(rok, rok + 3):
			self._ksef_uzupelnij_rok(r)

	def action_uzupelnij_lata(self):
		self._cron_uzupelnij_lata()
		return {"type": "ir.actions.client", "tag": "reload"}

	@api.model
	def _ksef_dni_wolne(self, lata):
		"""Zbiór aktywnych dni wolnych dla lat; rok bez żadnego wpisu - najpierw uzupełniany wyliczeniem."""
		Model = self.sudo().with_context(active_test=False)
		for rok in lata:
			if not Model.search_count([("data", ">=", date(rok, 1, 1)), ("data", "<=", date(rok, 12, 31))]):
				self._ksef_uzupelnij_rok(rok)
		return set(self.sudo().search([("data", ">=", date(min(lata), 1, 1)), ("data", "<=", date(max(lata), 12, 31))]).mapped("data"))


class AccountMoveKsefTermin(models.Model):
	_inherit = "account.move"

	ksef_termin_doslania = fields.Datetime(string="Termin dosłania do KSeF", readonly=True, copy=False,
		help="Koniec dnia (czas polski), do którego fakturę offline trzeba przesłać do KSeF - wg rodzaju trybu "
			 "i zdarzeń Latarni KSeF. Liczony na nowo przy każdym przebiegu monitora offline. Puste - termin "
			 "jeszcze nieznany (zdarzenie trwa) albo brak obowiązku przesłania.")
	ksef_termin_doslania_opis = fields.Char(string="Podstawa terminu dosłania", readonly=True, copy=False)
	ksef_termin_przekroczony = fields.Boolean(string="Termin dosłania przekroczony", readonly=True, copy=False)

	def _ksef_srodowisko_latarni(self):
		config = self._ksef_konfiguracja_ksef()
		if config and "latarnia_config_id" in config._fields and config.latarnia_config_id:
			return config.latarnia_config_id.environment
		return "production"

	def _ksef_wylicz_termin_doslania(self):
		"""(dzień terminu albo False, podstawa) dla faktury wystawionej offline."""
		self.ensure_one()
		tryb = self.ksef_offline_mode
		if tryb == "calkowita":
			return False, _("Awaria całkowita – bez obowiązku przesłania do KSeF")
		wlasne = self.ksef_latarnia_zdarzenie_id
		data_wystawienia = self.invoice_date or fields.Date.context_today(self)
		rok = data_wystawienia.year
		wolne = self.env["ksef.dzien.wolny"]._ksef_dni_wolne(range(rok, max(rok, fields.Date.today().year) + 2))
		if tryb == "offline" and wlasne:
			if not wlasne.end:
				return False, _("Następny dzień roboczy po zakończeniu niedostępności „%s” (trwa)") % wlasne.name
			koniec = data_lokalna(wlasne.end)
			termin = nastepny_dzien_roboczy(koniec, wolne)
			opis = _("Następny dzień roboczy po zakończeniu niedostępności „%(z)s” (%(d)s)", z=wlasne.name,
				d=koniec.strftime("%d.%m.%Y"))
			poczatek = wlasne.end
		elif tryb == "awaryjny" and wlasne:
			if not wlasne.end:
				return False, _("7 dni roboczych od zakończenia awarii „%s” (trwa)") % wlasne.name
			koniec = data_lokalna(wlasne.end)
			termin = dni_robocze_po(koniec, 7, wolne)
			opis = _("7 dni roboczych od zakończenia awarii „%(z)s” (%(d)s)", z=wlasne.name, d=koniec.strftime("%d.%m.%Y"))
			poczatek = wlasne.end
		else:
			termin = nastepny_dzien_roboczy(data_wystawienia, wolne)
			opis = _("Następny dzień roboczy po dacie wystawienia (%s)") % data_wystawienia.strftime("%d.%m.%Y")
			poczatek = poczatek_dnia_utc(data_wystawienia)

		# Awaria ogłoszona w okresie dosyłania: termin od zakończenia ostatniej awarii (powtarzane, bo przesunięty
		# termin może objąć kolejną awarię); awaria całkowita - bez obowiązku przesłania
		Zdarzenie = self.env["ksef.latarnia.zdarzenie"].sudo()
		srodowisko = self._ksef_srodowisko_latarni()
		uwzglednione = wlasne
		while True:
			zdarzenia = Zdarzenie.search([
				("environment", "=", srodowisko), ("category", "in", ("FAILURE", "TOTAL_FAILURE")),
				("id", "not in", uwzglednione.ids), ("start", "<=", koniec_dnia_utc(termin)),
				"|", ("end", "=", False), ("end", ">=", poczatek),
			])
			if not zdarzenia:
				return termin, opis
			calkowita = zdarzenia.filtered(lambda z: z.category == "TOTAL_FAILURE")[:1]
			if calkowita:
				return False, _("Awaria całkowita „%s” ogłoszona w okresie dosyłania – bez obowiązku przesłania do KSeF") % calkowita.name
			trwajaca = zdarzenia.filtered(lambda z: not z.end)[:1]
			if trwajaca:
				return False, _("7 dni roboczych od zakończenia awarii „%s” ogłoszonej w okresie dosyłania (trwa)") % trwajaca.name
			ostatnia = max(zdarzenia, key=lambda z: z.end)
			koniec = data_lokalna(ostatnia.end)
			termin = max(termin, dni_robocze_po(koniec, 7, wolne))
			opis = _("Przesunięty: 7 dni roboczych od zakończenia awarii „%(z)s” ogłoszonej w okresie dosyłania (%(d)s)",
				z=ostatnia.name, d=koniec.strftime("%d.%m.%Y"))
			uwzglednione |= zdarzenia

	@staticmethod
	def _ksef_termin_tekst(chwila):
		return data_lokalna(chwila).strftime("%d.%m.%Y") + " 23:59" if chwila else _("brak")

	def _ksef_aktualizuj_termin_doslania(self):
		"""Termin dosłania na fakturze i w logu offline; zmiana i przekroczenie - wpis w chatterze, przekroczenie -
		zadanie dla osoby odpowiedzialnej. Tylko faktury offline jeszcze bez numeru KSeF."""
		teraz = fields.Datetime.now()
		for move in self.filtered(lambda m: m.ksef_issue_mode == "offline" and not m.ksef_number):
			termin, opis = move._ksef_wylicz_termin_doslania()
			chwila = koniec_dnia_utc(termin) if termin else False
			if chwila != move.ksef_termin_doslania or opis != move.ksef_termin_doslania_opis:
				poprzedni = move.ksef_termin_doslania
				move.sudo().write({"ksef_termin_doslania": chwila, "ksef_termin_doslania_opis": opis})
				log = move.ksef_log_id
				if log and log.state == "offline_pending":
					log.sudo().context_json = dict(log.context_json or {}, legal_deadline_at=chwila.isoformat() if chwila else False)
				tresc = Markup("<b>%s</b> %s<br/>%s") % (_("Termin dosłania do KSeF:"), move._ksef_termin_tekst(chwila), opis)
				if poprzedni:
					tresc += Markup("<br/>%s %s") % (_("Poprzednio:"), move._ksef_termin_tekst(poprzedni))
				move.message_post(body=tresc)
			przekroczony = bool(chwila and teraz > chwila)
			if przekroczony and not move.ksef_termin_przekroczony:
				move.sudo().ksef_termin_przekroczony = True
				move.message_post(body=Markup("<b>%s</b> %s") % (
					_("Termin dosłania do KSeF minął"), move._ksef_termin_tekst(chwila)))
				odpowiedzialny = move.invoice_user_id or move.create_uid
				move.sudo().activity_schedule("mail.mail_activity_data_todo",
					summary=_("Termin dosłania do KSeF przekroczony"),
					note=_("Faktura offline nie została przesłana do KSeF w terminie (%(t)s). Prześlij ją, gdy KSeF "
						"będzie dostępny.", t=move._ksef_termin_tekst(chwila)),
					user_id=odpowiedzialny.id)
			elif not przekroczony and move.ksef_termin_przekroczony:
				move.sudo().ksef_termin_przekroczony = False	# termin przesunięty (awaria w okresie dosyłania)
			# ostrzeżenie w dniu terminu - raz na dany termin (2.53)
			log = move.ksef_log_id
			if (chwila and not przekroczony and termin == data_lokalna(teraz) and log
					and (log.context_json or {}).get("ostrzezenie_termin") != termin.isoformat()):
				log.sudo().context_json = dict(log.context_json or {}, ostrzezenie_termin=termin.isoformat())
				move.message_post(body=Markup("<b>%s</b> %s") % (
					_("Termin dosłania do KSeF mija dziś"), move._ksef_termin_tekst(chwila)))
				move.sudo().activity_schedule("mail.mail_activity_data_todo",
					summary=_("Termin dosłania do KSeF mija dziś"),
					note=_("Faktura offline nie jest jeszcze w KSeF; termin mija %(t)s.", t=move._ksef_termin_tekst(chwila)),
					user_id=(move.invoice_user_id or move.create_uid).id)

	def _ksef_offline_odrzucona(self, log):
		"""Faktura offline odrzucona przez KSeF (błąd merytoryczny) - bez ponawiania; wpis i zadanie (2.53)."""
		self.ensure_one()
		self.message_post(body=Markup("<b>%s</b><br/>%s") % (
			_("Faktura offline odrzucona przez KSeF"), log.provider_message or ""))
		self.sudo().activity_schedule("mail.mail_activity_data_todo",
			summary=_("Faktura offline odrzucona przez KSeF"),
			note=_("KSeF odrzucił fakturę wystawioną offline – nie będzie ponawiana. Przyczyna: %s") % (log.provider_message or "-"),
			user_id=(self.invoice_user_id or self.create_uid).id)
