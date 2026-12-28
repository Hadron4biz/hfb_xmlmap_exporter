# -*- coding: utf-8 -*-
"""Filtr importu faktur z KSeF (#46): zakładka „Filtr importu”, parametry zwykłego pobierania, zapytanie na dostawcę."""
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..common import KsefTestCommon
from ...models.ksef_filtr_importu import nip_polski
from .test_import_listy_ksef import faktura, strona
from .test_odtworzenie_sprzedazy_kreator import SerwisFiltry


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestFiltrImportu(KsefTestCommon):

	TERAZ = datetime(2026, 12, 9, 10, 0, 18)

	def setUp(self):
		super().setUp()
		self.konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF filtr importu",
			"code": "ksef_filtr_importu",
			"import_days_back": 1,
			"import_page_size": 100,
			"import_max_pages": 2,
			"import_subject_type": "SUBJECT2",
			"import_frequency_hours": 1,
		})
		self.provider = self.env["communication.provider"].sudo().create({
			"name": "KSeF filtr importu",
			"code": "ksef_filtr_importu",
			"provider_type": "ksef",
			"provider_config_id": self.konfiguracja.id,
		})
		self.Log = self.env["communication.log"].sudo()
		pl = self.env.ref("base.pl").id
		self.dostawca_a = self.env["res.partner"].create({"name": "Dostawca A", "is_company": True,
			"country_id": pl, "vat": "2222222222"})
		self.dostawca_b = self.env["res.partner"].create({"name": "Dostawca B", "is_company": True,
			"country_id": self.env.ref("base.de").id, "vat": "PL7777777777"})

	def _zadanie(self):
		with patch("odoo.fields.Datetime.now", return_value=self.TERAZ):
			return self.Log._create_import_list_record(self.konfiguracja, self.provider)

	def _filtr(self, **wartosci):
		self.konfiguracja.write({"import_filtr_aktywny": True, **wartosci})

	# --- reguła NIP -----------------------------------------------------------------------------------

	def test_nip_polski(self):
		self.assertEqual(nip_polski("PL 123-456-32-18"), "1234563218")
		self.assertEqual(nip_polski("1234563218"), "1234563218")
		self.assertIsNone(nip_polski("DE136695976"))
		self.assertIsNone(nip_polski("12345"))
		self.assertIsNone(nip_polski(False))

	# --- parametry zadania ----------------------------------------------------------------------------

	def test_filtr_wylaczony_parametry_bez_zmian(self):
		self.konfiguracja.write({"import_filtr_kor": False, "import_filtr_dostawcy_ids": [(6, 0, self.dostawca_a.ids)]})
		params = self._zadanie().ksef_import_params
		self.assertNotIn("filtry", params)
		self.assertNotIn("dostawcy", params)
		self.assertNotIn("filtr_importu", params)

	def test_rodzaje_faktur(self):
		self._filtr(import_filtr_kor=False, import_filtr_kor_zal=False, import_filtr_kor_roz=False)
		params = self._zadanie().ksef_import_params
		self.assertEqual(params["filtry"], {"invoiceTypes": ["Vat", "Zal", "Roz", "Upr"]})
		self.assertTrue(params["filtr_importu"])

	def test_jeden_dostawca_filtr_w_zapytaniu_i_paczce(self):
		self.konfiguracja.import_mode = "package"
		self._filtr(import_filtr_dostawcy_ids=[(6, 0, self.dostawca_b.ids)])
		params = self._zadanie().ksef_import_params
		self.assertEqual(params["filtry"], {"sellerNip": "7777777777"})
		self.assertEqual(params["mode"], "package")
		self.assertNotIn("dostawcy", params)

	def test_kilku_dostawcow_tryb_listy(self):
		self.konfiguracja.import_mode = "package"
		self._filtr(import_filtr_dostawcy_ids=[(6, 0, (self.dostawca_a | self.dostawca_b).ids)])
		params = self._zadanie().ksef_import_params
		self.assertEqual(sorted(params["dostawcy"]), ["2222222222", "7777777777"])
		self.assertNotIn("mode", params)
		self.assertNotIn("filtry", params)

	def test_dostawcy_tylko_dla_zakupow(self):
		self.konfiguracja.import_subject_type = "SUBJECT1"
		self._filtr(import_filtr_dostawcy_ids=[(6, 0, self.dostawca_a.ids)])
		params = self._zadanie().ksef_import_params
		self.assertNotIn("filtry", params)
		self.assertNotIn("dostawcy", params)

	def test_odtworzenie_sprzedazy_bez_filtra_importu(self):
		self._filtr(import_filtr_kor=False, import_filtr_dostawcy_ids=[(6, 0, (self.dostawca_a | self.dostawca_b).ids)])
		dziennik = self.env["account.journal"].search([("type", "=", "sale"), ("company_id", "=", self.env.company.id)],
			limit=1)
		with patch("odoo.fields.Datetime.now", return_value=self.TERAZ):
			zadanie = self.Log._ksef_odtworzenie_utworz_zadanie(self.konfiguracja, self.provider,
				datetime(2026, 11, 1), datetime(2026, 11, 30), dziennik)
		params = zadanie.ksef_import_params
		self.assertEqual(params["filtry"], {"formType": "FA"})
		self.assertNotIn("dostawcy", params)
		self.assertNotIn("filtr_importu", params)

	# --- wykonanie: zapytanie na dostawcę ---------------------------------------------------------------

	def test_zapytanie_na_dostawce_znacznik_najwczesniejszy(self):
		self._filtr(import_filtr_kor=False, import_filtr_dostawcy_ids=[(6, 0, (self.dostawca_a | self.dostawca_b).ids)])
		zadanie = self._zadanie()
		kolejnosc = zadanie.ksef_import_params["dostawcy"]
		serwis = SerwisFiltry([
			strona([faktura(1, "2026-12-08T10:00:00+00:00")], hwm="2026-12-09T09:00:00+00:00"),
			strona([faktura(2, "2026-12-08T11:00:00+00:00")], hwm="2026-12-09T08:00:00+00:00"),
		])

		wynik = zadanie._process_import_list(serwis)

		self.assertTrue(wynik["success"], wynik.get("error"))
		self.assertEqual([z["filtry"]["sellerNip"] for z in serwis.zapytania], kolejnosc)
		for z in serwis.zapytania:
			self.assertEqual(z["filtry"]["invoiceTypes"], ["Vat", "Zal", "Roz", "Upr", "KorZal", "KorRoz"])
			self.assertEqual(z["date_from"], datetime(2026, 12, 8, 10, 0, 18))
		self.assertEqual(wynik["data"]["created"], 2)
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime(2026, 12, 9, 8, 0, 0))
		self.assertIn("filtr importu", wynik["context_updates"]["provider_message"])
		self.assertIn("dostawcy 2", wynik["context_updates"]["provider_message"])

	def test_limit_stron_jednego_dostawcy_znacznik_i_kontynuacja(self):
		"""Dostawca przerwany limitem stron (2) – znacznik i kontynuacja od jego ostatniej faktury."""
		self._filtr(import_filtr_dostawcy_ids=[(6, 0, (self.dostawca_a | self.dostawca_b).ids)])
		zadanie = self._zadanie()
		serwis = SerwisFiltry([
			strona([faktura(1, "2026-12-08T10:00:00+00:00")], has_more=True),
			strona([faktura(2, "2026-12-08T10:30:00+00:00")], has_more=True),
			strona([faktura(3, "2026-12-08T12:00:00+00:00")], hwm="2026-12-09T09:00:00+00:00"),
		])

		wynik = zadanie._process_import_list(serwis)

		self.assertEqual([z["page_offset"] for z in serwis.zapytania], [0, 1, 0])
		self.assertEqual(wynik["data"]["created"], 3)
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime(2026, 12, 8, 10, 30, 0))
		self.assertEqual(self.konfiguracja.import_ksef_resume_date, datetime(2026, 12, 8, 10, 30, 0))
		self.assertIn("Osiągnięto limit 2 stron", wynik["context_updates"]["provider_message"])

	# --- konfiguracja ---------------------------------------------------------------------------------

	def test_dostawca_bez_polskiego_nip(self):
		zagraniczny = self.env["res.partner"].create({"name": "Kunde GmbH", "is_company": True,
			"country_id": self.env.ref("base.de").id, "vat": "DE136695976"})
		with self.assertRaisesRegex(ValidationError, "bez polskiego NIP-u – Kunde GmbH"):
			self._filtr(import_filtr_dostawcy_ids=[(6, 0, zagraniczny.ids)])

	def test_co_najmniej_jeden_rodzaj(self):
		wylacz = {pole: False for pole in ("import_filtr_vat", "import_filtr_kor", "import_filtr_zal", "import_filtr_roz",
			"import_filtr_upr", "import_filtr_kor_zal", "import_filtr_kor_roz")}
		with self.assertRaisesRegex(ValidationError, "co najmniej jeden rodzaj"):
			self._filtr(**wylacz)

	def test_zmiana_filtra_w_historii(self):
		self._filtr(import_filtr_dostawcy_ids=[(6, 0, self.dostawca_a.ids)])
		wpis = self.konfiguracja.message_ids[:1].body
		self.assertIn("Filtr importu", wpis)
		self.assertIn("Było: wyłączony", wpis)
		self.assertIn("Dostawca A (2222222222)", wpis)

		liczba = len(self.konfiguracja.message_ids)
		self.konfiguracja.write({"name": "KSeF filtr importu – inna nazwa"})
		self.assertEqual(len(self.konfiguracja.message_ids), liczba, "zmiana innego pola – bez wpisu o filtrze")
