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
"""Ręczne pobranie UPO z KSeF (#44, 2.110): przycisk „Pobierz UPO” w „Historii komunikacji” faktury z numerem
KSeF bez UPO – UPO z sesji znanej z logu albo z sesji wyszukanej po dacie przesłania i numerze KSeF; niepowodzenie
(brak sesji, 403, limit API) – powiadomienie i wpis w historii, stan kroku bez zmian."""
from datetime import datetime
from unittest.mock import patch

from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import tagged

from ..common import KsefTestCommon
from ...models.communication_provider_ksef_apiservice import KsefLimitException, ProviderKsefApiService

UPO = b"<Potwierdzenie><NumerKSeFDokumentu>X</NumerKSeFDokumentu></Potwierdzenie>"
PRZESLANO = datetime(2026, 11, 2, 10, 0, 0)


class Odp:
	def __init__(self, status=200, dane=None, content=b""):
		self.status_code = status
		self._dane = dane
		self.content = content
		self.headers = {}
		self.text = ""

	def json(self):
		return self._dane


class AtrapaKsef:
	"""Odpowiedzi GET API KSeF według ścieżki; zapis wywołań (ścieżka, parametry)."""

	def __init__(self, sesje=None, faktury_sesji=None, upo=None, status_sesji=200):
		self.sesje = sesje or {}				# typ sesji -> lista sesji
		self.faktury_sesji = faktury_sesji or {}	# numer sesji -> numery KSeF
		self.upo = upo or {}					# (sesja, numer KSeF) -> XML
		self.status_sesji = status_sesji
		self.wywolania = []

	def __call__(self, serwis, method, sciezka, bearer=None, surowa=False, params=None, headers=None, **kw):
		self.wywolania.append((sciezka, dict(params or {})))
		if sciezka == "/sessions":
			if self.status_sesji != 200:
				return Odp(self.status_sesji)
			return Odp(dane={"sessions": self.sesje.get(params["sessionType"], [])})
		czesci = sciezka.strip("/").split("/")
		if czesci[-1] == "upo":
			xml = self.upo.get((czesci[1], czesci[4]))
			return Odp(200, content=xml) if xml else Odp(400)
		if czesci[-1] == "invoices":
			return Odp(dane={"invoices": [{"ksefNumber": n} for n in self.faktury_sesji.get(czesci[1], [])]})
		raise AssertionError(sciezka)

	def sciezki(self):
		return [s for s, _p in self.wywolania]


def sesja(ref, utworzona, aktywnosc):
	return {"referenceNumber": ref, "dateCreated": utworzona, "dateUpdated": aktywnosc}


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestUpoReczne(KsefTestCommon):

	def setUp(self):
		super().setUp()
		self.konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF UPO", "code": "ksef_upo", "company_id": self.env.company.id,
		})
		self.provider = self.env["communication.provider"].sudo().create({
			"name": "KSeF UPO", "code": "ksef_upo", "provider_type": "ksef",
			"provider_config_id": self.konfiguracja.id, "company_id": self.env.company.id,
		})
		self.faktura = self.hfb_nadaj_numer_ksef(self.hfb_faktura())
		self.faktura.write({"ksef_sent_date": PRZESLANO, "ksef_accepted_date": PRZESLANO,
			"ksef_sent_state": "success", "ksef_accepted_state": "success"})
		self.numer = self.faktura.ksef_number

	def _log(self, sesja_ref=False):
		log = self.env["communication.log"].sudo().create({
			"direction": "export", "provider_id": self.provider.id, "document_model": "account.move", "document_id": self.faktura.id,
			"ksef_operation": "completed", "ksef_session_token": sesja_ref,
		})
		self.faktura.ksef_log_id = log
		return log

	def _pobierz(self, atrapa, faktura=None):
		with patch.object(ProviderKsefApiService, "_make_request", autospec=True, side_effect=atrapa), \
				patch.object(ProviderKsefApiService, "zaloguj_certyfikatem", return_value="dostep"), \
				patch.object(ProviderKsefApiService, "zaloguj_tokenem", return_value="dostep"):
			return (faktura or self.faktura).action_ksef_pobierz_upo()

	def _zalaczniki_upo(self):
		return self.env["ir.attachment"].search([("res_model", "=", "account.move"), ("res_id", "=", self.faktura.id),
			("name", "=ilike", "UPO\\_%.xml")])

	def _historia(self):
		return " ".join(self.faktura.message_ids.mapped("body"))

	def _sprawdz_pobrane(self, wynik, sesja_ref):
		self.assertEqual(wynik["params"]["type"], "success")
		zal = self._zalaczniki_upo()
		self.assertEqual(len(zal), 1)
		self.assertEqual(zal.name, f"UPO_{self.numer}.xml")
		self.assertEqual(getattr(zal.raw, "content", zal.raw), UPO)
		self.assertEqual(self.faktura.ksef_upo_state, "success")
		self.assertTrue(self.faktura.ksef_upo_date)
		self.assertIn(f"Pobrano UPO z KSeF (sesja {sesja_ref})", self._historia())

	def _sprawdz_niepobrane(self, wynik, fragment):
		self.assertEqual(wynik["params"]["type"], "warning")
		self.assertIn(fragment, wynik["params"]["message"])
		self.assertFalse(self._zalaczniki_upo())
		self.assertNotEqual(self.faktura.ksef_upo_state, "success")
		self.assertIn("Nie pobrano UPO z KSeF", self._historia())

	# ------------------------------------------------------------------

	def test_upo_z_sesji_z_logu(self):
		self._log("SESJA-LOG")
		atrapa = AtrapaKsef(upo={("SESJA-LOG", self.numer): UPO})
		wynik = self._pobierz(atrapa)
		self._sprawdz_pobrane(wynik, "SESJA-LOG")
		self.assertEqual(atrapa.sciezki(), [f"/sessions/SESJA-LOG/invoices/ksef/{self.numer}/upo"])

	def test_upo_z_wyszukanej_sesji(self):
		log = self._log()
		atrapa = AtrapaKsef(
			sesje={"Online": [
				sesja("S-PO", "2026-11-02T10:03:00+00:00", "2026-11-02T10:03:30+00:00"),
				sesja("S-STARA", "2026-11-01T12:00:00+00:00", "2026-11-01T12:00:10+00:00"),	# bez aktywności po przesłaniu
				sesja("S-INNA", "2026-11-02T09:59:00+00:00", "2026-11-02T10:01:00+00:00"),
				sesja("S-WLASCIWA", "2026-11-02T09:58:00+00:00", "2026-11-02T10:00:01+00:00"),
			]},
			faktury_sesji={"S-PO": ["inny"], "S-INNA": ["inny-2"], "S-WLASCIWA": [self.numer]},
			upo={("S-WLASCIWA", self.numer): UPO})
		wynik = self._pobierz(atrapa)
		self._sprawdz_pobrane(wynik, "S-WLASCIWA")
		parametry = atrapa.wywolania[0][1]
		self.assertEqual((parametry["sessionType"], parametry["dateCreatedFrom"], parametry["dateCreatedTo"]),
			("Online", "2026-11-01T10:00:00Z", "2026-11-02T10:05:00Z"))
		self.assertNotIn("/sessions/S-STARA/invoices", atrapa.sciezki())
		self.assertNotIn(("Batch",), [(p.get("sessionType"),) for _s, p in atrapa.wywolania])
		self.assertEqual(log.ksef_session_token, "S-WLASCIWA")

	def test_sesja_z_logu_bez_upo_wyszukanie(self):
		self._log("SESJA-ZAMKNIETA")
		atrapa = AtrapaKsef(sesje={"Batch": [sesja("S-B", "2026-11-02T08:00:00+00:00", "2026-11-02T10:00:05+00:00")]},
			faktury_sesji={"S-B": [self.numer]}, upo={("S-B", self.numer): UPO})
		wynik = self._pobierz(atrapa)
		self._sprawdz_pobrane(wynik, "S-B")
		self.assertEqual([p.get("sessionType") for s, p in atrapa.wywolania if s == "/sessions"], ["Online", "Batch"])

	def test_brak_sesji(self):
		wynik = self._pobierz(AtrapaKsef())
		self._sprawdz_niepobrane(wynik, "Nie znaleziono w KSeF sesji wysyłki")

	def test_odmowa_403(self):
		wynik = self._pobierz(AtrapaKsef(status_sesji=403))
		self._sprawdz_niepobrane(wynik, "Introspection")

	def test_limit_api(self):
		def limit(*a, **kw):
			raise KsefLimitException("Limit KSeF – spróbuj po 12:00 (HTTP 429)", PRZESLANO, "HTTP 429")
		wynik = self._pobierz(limit)
		self._sprawdz_niepobrane(wynik, "Limit KSeF")

	def test_bez_daty_przeslania(self):
		self.faktura.write({"ksef_sent_date": False, "ksef_accepted_date": False})
		wynik = self._pobierz(AtrapaKsef())
		self._sprawdz_niepobrane(wynik, "nie ma daty przesłania")

	def test_upo_juz_zapisane(self):
		self.env["ir.attachment"].create({"name": f"UPO_{self.numer}.xml", "raw": UPO, "res_model": "account.move",
			"res_id": self.faktura.id, "mimetype": "application/xml"})
		atrapa = AtrapaKsef()
		wynik = self._pobierz(atrapa)
		self.assertEqual(wynik["params"]["type"], "info")
		self.assertEqual(atrapa.wywolania, [])
		self.assertEqual(self.faktura.ksef_upo_state, "success")
		self.assertEqual(len(self._zalaczniki_upo()), 1)

	def test_bez_numeru_ksef_i_zakup(self):
		bez_numeru = self.hfb_faktura()
		with self.assertRaises(UserError):
			self._pobierz(AtrapaKsef(), bez_numeru)
		self.faktura.with_context(ksef_bez_blokady=True).move_type = "in_invoice"
		with self.assertRaises(UserError):
			self._pobierz(AtrapaKsef())

	def test_przycisk_w_historii_komunikacji(self):
		arch = self.env["account.move"].get_views([(False, "form")])["views"]["form"]["arch"]
		przycisk = etree.fromstring(arch).xpath("//button[@name='action_ksef_pobierz_upo']")
		self.assertEqual(len(przycisk), 1)
		self.assertEqual(przycisk[0].get("string"), "Pobierz UPO")
		self.assertIn("not ksef_number", przycisk[0].get("invisible"))
		self.assertIn("ksef_upo_state == 'success'", przycisk[0].get("invisible"))
