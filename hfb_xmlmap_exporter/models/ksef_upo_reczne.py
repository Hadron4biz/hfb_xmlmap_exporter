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
"""Ręczne pobranie UPO faktury sprzedaży z KSeF (#44, 2.110).

Przycisk „Pobierz UPO” w „Historii komunikacji” faktury z numerem KSeF bez pobranego UPO (np. faktura odtworzona
z KSeF – metadane KSeF nie zawierają numeru sesji wysyłki). Pobranie tylko na żądanie użytkownika:
1. UPO już jest jako załącznik faktury – tylko stan kroku,
2. log faktury zna sesję – UPO po numerze KSeF z tej sesji,
3. w przeciwnym razie wyszukanie sesji (`GET /sessions`: Online, potem Batch) utworzonej od 1 dnia przed datą
   przesłania do tej daty, dopasowanie faktury po numerze KSeF (`GET /sessions/{ref}/invoices`) i UPO.
Niepowodzenie – powiadomienie i wpis w historii faktury, stan kroku bez zmian (można ponowić).
"""
import logging
from datetime import timedelta

from odoo import _, fields, models
from odoo.exceptions import UserError

from .communication_provider_ksef_apiservice import ProviderKsefApiService, ksef_utc_iso

_logger = logging.getLogger(__name__)

UPO_OKNO_PRZED = timedelta(days=1)		# sesja utworzona najwcześniej dzień przed przesłaniem faktury
UPO_OKNO_PO = timedelta(minutes=5)		# zapas na różnice zegarów
UPO_SESJE_MAKS = 20						# sesji sprawdzanych w jednym typie (limit API listy faktur sesji)
UPO_TYPY_SESJI = ("Online", "Batch")


class KsefUpoBlad(Exception):
	"""Przyczyna niepowodzenia pobrania UPO – treść dla użytkownika."""


class AccountMoveKsefUpoReczne(models.Model):
	_inherit = "account.move"

	# ------------------------------------------------------------------
	# Przycisk
	# ------------------------------------------------------------------

	def action_ksef_pobierz_upo(self):
		self.ensure_one()
		if not self.env.user.has_group("account.group_account_invoice"):
			raise UserError(_("Pobranie UPO wymaga uprawnień do faktur (Księgowość – Fakturowanie)."))
		if not self.ksef_number:
			raise UserError(_("Faktura nie ma numeru KSeF – brak UPO do pobrania."))
		if self.move_type in ("in_invoice", "in_refund") and not self._ksef_wystawiana():
			raise UserError(_("UPO otrzymuje wystawca faktury – dla faktury zakupu nie jest dostępne."))

		zalacznik = self._ksef_upo_zalacznik()
		if zalacznik:
			self.write({"ksef_upo_state": "success", "ksef_upo_date": zalacznik.create_date})
			return self._ksef_upo_powiadomienie(_("UPO jest już zapisane przy fakturze (%s).") % zalacznik.name, "info")

		try:
			upo, sesja = self._ksef_upo_pobierz()
		except (KsefUpoBlad, UserError) as e:		# UserError: także logowanie i limit API (KsefLimitException)
			return self._ksef_upo_niepowodzenie(str(e))

		self._ksef_upo_zapisz(upo, sesja)
		return self._ksef_upo_powiadomienie(_("Pobrano UPO z KSeF."), "success")

	# ------------------------------------------------------------------
	# Pobranie
	# ------------------------------------------------------------------

	def _ksef_upo_zalacznik(self):
		return self.env["ir.attachment"].search([
			("res_model", "=", "account.move"), ("res_id", "=", self.id),
			("mimetype", "in", ("application/xml", "text/xml", "text/plain")),
			("name", "=ilike", "UPO\\_%.xml"),
		], order="create_date desc", limit=1)

	def _ksef_upo_konfiguracja(self):
		log = self.ksef_log_id
		konfiguracja = log.provider_id._get_ksef_config() if log and log.provider_id else None
		if not konfiguracja:
			konfiguracja = self.env["communication.provider.ksef"].sudo().search(
				[("company_id", "=", self.company_id.id)], order="id desc", limit=1)
		if not konfiguracja:
			raise KsefUpoBlad(_("Brak konfiguracji KSeF dla firmy %s.") % self.company_id.name)
		return konfiguracja.sudo()

	def _ksef_upo_serwis(self):
		"""Serwis API bez logu i token dostępu (logowanie tokenem albo certyfikatem z konfiguracji)."""
		konfiguracja = self._ksef_upo_konfiguracja()
		serwis = ProviderKsefApiService.bez_logu(konfiguracja)
		access = serwis.zaloguj_tokenem() if konfiguracja.auth_type == "ksef_token" else serwis.zaloguj_certyfikatem()
		return serwis, access

	@staticmethod
	def _ksef_upo_get(serwis, access, sciezka, params=None, accept="application/json", token_kontynuacji=None):
		naglowki = {"Accept": accept}
		if token_kontynuacji:
			naglowki["x-continuation-token"] = token_kontynuacji
		return serwis._make_request("GET", sciezka, bearer=access, surowa=True, params=params, headers=naglowki)

	@staticmethod
	def _ksef_upo_opis_http(response, co):
		if response.status_code == 403:
			return _("KSeF odmówił dostępu (%s, HTTP 403). Token KSeF potrzebuje uprawnienia InvoiceWrite (sesje "
				"wysłane tym podmiotem) albo Introspection (wszystkie sesje firmy).") % co
		return _("KSeF: %s – HTTP %s.") % (co, response.status_code)

	def _ksef_upo_pobierz(self):
		"""(UPO XML, numer sesji); KsefUpoBlad z przyczyną, gdy się nie da."""
		serwis, access = self._ksef_upo_serwis()
		numer = self.ksef_number
		log = self.ksef_log_id.sudo()
		sesja = log.ksef_session_token if log else False
		if sesja:
			upo = self._ksef_upo_z_sesji(serwis, access, sesja, numer)
			if upo:
				return upo, sesja
		sesja = self._ksef_upo_szukaj_sesji(serwis, access, numer)
		upo = self._ksef_upo_z_sesji(serwis, access, sesja, numer)
		if not upo:
			raise KsefUpoBlad(_("KSeF nie zwrócił UPO faktury %s z sesji %s.") % (numer, sesja))
		return upo, sesja

	def _ksef_upo_z_sesji(self, serwis, access, sesja, numer):
		r = self._ksef_upo_get(serwis, access, f"/sessions/{sesja}/invoices/ksef/{numer}/upo", accept="application/xml")
		if r.status_code == 200 and r.content:
			return r.content
		if r.status_code == 403:
			raise KsefUpoBlad(self._ksef_upo_opis_http(r, _("pobranie UPO")))
		_logger.info("[KSeF] UPO %s z sesji %s: HTTP %s", numer, sesja, r.status_code)
		return None

	def _ksef_upo_przeslano(self):
		przeslano = self.ksef_sent_date or self.ksef_accepted_date
		if not przeslano:
			raise KsefUpoBlad(_("Faktura nie ma daty przesłania do KSeF – nie można wyszukać sesji wysyłki."))
		return przeslano

	def _ksef_upo_szukaj_sesji(self, serwis, access, numer):
		przeslano = self._ksef_upo_przeslano()
		od, do = przeslano - UPO_OKNO_PRZED, przeslano + UPO_OKNO_PO
		sprawdzone = 0
		for typ in UPO_TYPY_SESJI:
			for ref in self._ksef_upo_sesje(serwis, access, typ, od, do, przeslano)[:UPO_SESJE_MAKS]:
				sprawdzone += 1
				if self._ksef_upo_sesja_ma_fakture(serwis, access, ref, numer):
					return ref
		raise KsefUpoBlad(_(
			"Nie znaleziono w KSeF sesji wysyłki faktury %(numer)s (sprawdzono sesji: %(n)s, utworzonych od %(od)s "
			"do %(do)s UTC). Faktura mogła zostać wysłana z innego systemu albo innym podmiotem – wtedy UPO jest "
			"w systemie, z którego ją wysłano.") % {
				"numer": numer, "n": sprawdzone, "od": od.strftime("%Y-%m-%d %H:%M"), "do": do.strftime("%Y-%m-%d %H:%M")})

	def _ksef_upo_sesje(self, serwis, access, typ, od, do, przeslano):
		"""Numery sesji danego typu utworzonych w oknie, aktywnych przy przesłaniu – od najbliższej przesłaniu."""
		params = {"sessionType": typ, "dateCreatedFrom": ksef_utc_iso(od), "dateCreatedTo": ksef_utc_iso(do),
			"pageSize": 100}
		sesje, token = [], None
		while True:
			r = self._ksef_upo_get(serwis, access, "/sessions", params=params, token_kontynuacji=token)
			if r.status_code != 200:
				raise KsefUpoBlad(self._ksef_upo_opis_http(r, _("lista sesji")))
			dane = r.json() or {}
			sesje += dane.get("sessions") or []
			token = dane.get("continuationToken")
			if not token:
				break
		granica = przeslano - UPO_OKNO_PO
		wynik = []
		for s in sesje:
			aktywnosc = serwis._parse_ksef_date(s.get("dateUpdated"))
			if aktywnosc and aktywnosc < granica:
				continue		# sesja bez aktywności po przesłaniu faktury
			wynik.append((serwis._parse_ksef_date(s.get("dateCreated")) or od, s.get("referenceNumber")))
		wynik.sort(key=lambda w: w[0], reverse=True)
		return [ref for _utw, ref in wynik if ref]

	def _ksef_upo_sesja_ma_fakture(self, serwis, access, ref, numer):
		token = None
		while True:
			r = self._ksef_upo_get(serwis, access, f"/sessions/{ref}/invoices", params={"pageSize": 100},
				token_kontynuacji=token)
			if r.status_code != 200:
				if r.status_code == 403:
					raise KsefUpoBlad(self._ksef_upo_opis_http(r, _("faktury sesji")))
				return False
			dane = r.json() or {}
			if any(f.get("ksefNumber") == numer for f in dane.get("invoices") or []):
				return True
			token = dane.get("continuationToken")
			if not token:
				return False

	# ------------------------------------------------------------------
	# Zapis i komunikaty
	# ------------------------------------------------------------------

	def _ksef_upo_zapisz(self, upo, sesja):
		self.env["ir.attachment"].create({
			"company_id": self.company_id.id,
			"name": f"UPO_{self.ksef_number}.xml",
			"type": "binary",
			"raw": upo,
			"res_model": "account.move",
			"res_id": self.id,
			"mimetype": "application/xml",
		})
		self.write({"ksef_upo_state": "success", "ksef_upo_date": fields.Datetime.now()})
		log = self.ksef_log_id.sudo()
		if log and not log.ksef_session_token and log.ksef_operation == "completed":
			log.ksef_session_token = sesja
		self.message_post(body=_("Pobrano UPO z KSeF (sesja %s).") % sesja)

	def _ksef_upo_niepowodzenie(self, przyczyna):
		self.message_post(body=_("Nie pobrano UPO z KSeF: %s") % przyczyna)
		return self._ksef_upo_powiadomienie(przyczyna, "warning", tytul=_("Nie pobrano UPO"))

	def _ksef_upo_powiadomienie(self, tresc, typ, tytul=None):
		return {
			"type": "ir.actions.client",
			"tag": "display_notification",
			"params": {
				"title": tytul or _("UPO"),
				"message": tresc,
				"type": typ,
				"sticky": typ == "warning",
				"next": {"type": "ir.actions.client", "tag": "soft_reload"},
			},
		}

#EoF
