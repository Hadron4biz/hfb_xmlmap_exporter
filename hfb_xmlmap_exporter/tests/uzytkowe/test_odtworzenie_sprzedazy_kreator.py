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
"""Kreator „Odtwórz sprzedaż z KSeF” (#44, etap 2): okres, dziennik, daty blokady i wyjątki, zadania w oknach
≤ 99 dni, stan importu zakupów bez zmian, kontynuacja po limicie stron, harmonogram, odwołanie wyjątku."""
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

from odoo.exceptions import UserError
from odoo.tests import tagged

from ..common import KsefTestCommon
from ...models.ksef_odtworzenie_sprzedazy import okna_dat
from ...models.communication_provider_ksef_apiservice import ProviderKsefApiService
from .test_import_listy_ksef import SerwisKsef, strona

TERAZ = datetime(2026, 12, 21, 10, 0, 0)
DZIS = date(2026, 12, 21)


class SerwisFiltry(SerwisKsef):
	"""Jak SerwisKsef, z dodatkowymi filtrami KSeF w zapytaniu."""

	def get_received_invoices(self, date_from, date_to=None, page_size=100, page_offset=0,
			date_type="PermanentStorage", sort_order="Asc", subject_type="Subject2", filtry=None):
		wynik = super().get_received_invoices(date_from, date_to, page_size, page_offset, date_type, sort_order,
			subject_type)
		self.zapytania[-1]["filtry"] = filtry
		return wynik


def wystawiona(numer, dzien):
	return {
		"ksefNumber": "1234563218-%s-%012X-00" % (dzien.replace("-", ""), numer),
		"invoiceNumber": "FV/%s/2026" % numer,
		"issueDate": dzien,
		"invoicingDate": dzien + "T10:00:00+00:00",
		"acquisitionDate": dzien + "T10:00:42+00:00",
		"permanentStorageDate": dzien + "T10:01:00+00:00",
	}


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKreatorOdtworzeniaSprzedazy(KsefTestCommon):

	def setUp(self):
		super().setUp()
		self.konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF odtworzenie",
			"code": "ksef_odtworzenie",
			"import_days_back": 1,
			"import_page_size": 100,
			"import_max_pages": 10,
			"import_subject_type": "SUBJECT2",
			"import_frequency_hours": 1,
			"company_id": self.env.company.id,
		})
		self.provider = self.env["communication.provider"].sudo().create({
			"name": "KSeF odtworzenie",
			"code": "ksef_odtworzenie",
			"provider_type": "ksef",
			"provider_config_id": self.konfiguracja.id,
			"company_id": self.env.company.id,
		})
		self.Log = self.env["communication.log"].sudo()
		self.dziennik = self.env["account.journal"].search(
			[("type", "=", "sale"), ("company_id", "=", self.env.company.id)], limit=1)

	def _kreator(self, od, do, **wartosci):
		return self.env["ksef.odtworzenie.sprzedazy.wizard"].with_context(
			default_konfiguracja_id=self.konfiguracja.id).create(
			{"konfiguracja_id": self.konfiguracja.id, "data_od": od, "data_do": do,
			 "dziennik_id": self.dziennik.id, **wartosci})

	def _uruchom(self, kreator):
		with patch("odoo.fields.Datetime.now", return_value=TERAZ), \
				patch("odoo.fields.Date.context_today", return_value=DZIS):
			akcja = kreator.action_utworz_zadania()
		return self.Log.browse(akcja["domain"][0][2])

	# --- okres i zadania ------------------------------------------------------------------------------

	def test_okna_najwyzej_99_dni(self):
		self.assertEqual(okna_dat(date(2026, 1, 1), date(2026, 6, 30)), [
			(date(2026, 1, 1), date(2026, 4, 9)), (date(2026, 4, 10), date(2026, 6, 30))])
		self.assertEqual(okna_dat(date(2026, 11, 1), date(2026, 11, 1)), [(date(2026, 11, 1), date(2026, 11, 1))])

	def test_zadania_z_parametrami_odtworzenia(self):
		"""Subject1, data wystawienia, granice dni w czasie polskim (UTC), dziennik; wpis w historii konfiguracji."""
		kreator = self._kreator("2026-01-01", "2026-06-30")

		zadania = self._uruchom(kreator)

		self.assertEqual(len(zadania), 2)
		self.assertTrue(all(zadania.mapped("ksef_odtworzenie")))
		p1, p2 = zadania.sorted("id").mapped("ksef_import_params")
		self.assertEqual((p1["subject_type"], p1["date_type"]), ("Subject1", "Issue"))
		self.assertEqual((p1["date_from"], p1["date_to"]), ("2025-12-31T23:00:00Z", "2026-04-09T21:59:59Z"))
		self.assertEqual((p2["date_from"], p2["date_to"]), ("2026-04-09T22:00:00Z", "2026-06-30T21:59:59Z"))
		self.assertEqual(p1["journal_id"], self.dziennik.id)
		self.assertTrue(p1["odtworzenie"])
		self.assertTrue(self.Log._ksef_import_params_valid(p1))
		wpis = self.konfiguracja.message_ids[:1].body
		self.assertIn("Odtworzenie sprzedaży z KSeF", wpis)
		self.assertIn("Zadania: 2", wpis)

	def test_koniec_zakresu_najwyzej_teraz(self):
		zadania = self._uruchom(self._kreator("2026-12-01", "2026-12-21"))
		self.assertEqual(zadania.ksef_import_params["date_to"], "2026-12-21T10:00:00Z")

	def test_niepoprawny_okres_i_dziennik(self):
		with self.assertRaisesRegex(UserError, "późniejsza niż „Data wystawienia do”"):
			self._uruchom(self._kreator("2026-11-30", "2026-11-01"))
		with self.assertRaisesRegex(UserError, "nie może być późniejsza niż dziś"):
			self._uruchom(self._kreator("2026-11-01", "2026-12-22"))
		zakupy = self.env["account.journal"].search(
			[("type", "=", "purchase"), ("company_id", "=", self.env.company.id)], limit=1)
		with self.assertRaisesRegex(UserError, "Wybierz dziennik sprzedaży"):
			self._uruchom(self._kreator("2026-11-01", "2026-11-30", dziennik_id=zakupy.id))
		self.assertFalse(self.Log.search([("ksef_odtworzenie", "=", True)]))

	def test_tylko_ksiegowosc_administrator(self):
		ksiegowa = self.env["res.users"].create({
			"name": "Fakturzystka", "login": "fakturzystka_44",
			"group_ids": [(6, 0, [self.env.ref("account.group_account_invoice").id])],
			"company_id": self.env.company.id, "company_ids": [(6, 0, self.env.company.ids)],
		})
		with self.assertRaisesRegex(UserError, "Księgowość – Administrator"):
			self.konfiguracja.with_user(ksiegowa).action_ksef_odtworz_sprzedaz()

	# --- daty blokady ----------------------------------------------------------------------------------

	def test_twarda_data_blokady_bez_zadan(self):
		self.env.company.sudo().hard_lock_date = "2026-11-30"
		kreator = self._kreator("2026-11-01", "2026-11-30", utworz_wyjatek=True)
		self.assertTrue(kreator.twarda_blokada)

		with self.assertRaisesRegex(UserError, "twardą datą blokady"):
			self._uruchom(kreator)
		self.assertFalse(self.Log.search([("ksef_odtworzenie", "=", True)]))
		self.assertFalse(self.env["account.lock_exception"].search([("reason", "ilike", "Odtworzenie sprzedaży")]))

	def test_miekka_data_blokady_bez_wyjatku_odrzucona(self):
		self.env.company.sudo().fiscalyear_lock_date = "2026-11-30"
		kreator = self._kreator("2026-11-01", "2026-11-30")
		self.assertTrue(kreator.wymaga_wyjatku)
		self.assertIn("globalna data blokady: 2026-11-30", kreator.blokady_opis)

		with self.assertRaisesRegex(UserError, "Utwórz czasowy wyjątek"):
			self._uruchom(kreator)
		self.assertFalse(self.Log.search([("ksef_odtworzenie", "=", True)]))

	def test_miekka_data_blokady_z_wyjatkiem_dla_wszystkich(self):
		"""Wyjątek dla każdej naruszonej daty: wszyscy użytkownicy, dzień przed początkiem okresu, ważność."""
		self.env.company.sudo().write({"fiscalyear_lock_date": "2026-11-30", "sale_lock_date": "2026-11-15"})

		zadania = self._uruchom(self._kreator("2026-11-01", "2026-11-30", utworz_wyjatek=True, waznosc_godz=24))

		wyjatki = zadania.ksef_wyjatek_blokady_ids
		self.assertEqual(sorted(wyjatki.mapped("lock_date_field")), ["fiscalyear_lock_date", "sale_lock_date"])
		self.assertFalse(wyjatki.user_id)
		self.assertEqual(set(wyjatki.mapped("lock_date")), {date(2026, 10, 31)})
		self.assertEqual(set(wyjatki.mapped("end_datetime")), {TERAZ + timedelta(hours=24)})
		self.assertIn("Odtworzenie sprzedaży z KSeF – 2026-11-01 – 2026-11-30", wyjatki[0].reason)
		self.assertIn("Wyjątki od daty blokady", self.konfiguracja.message_ids[:1].body)

	def test_blokada_przed_okresem_bez_wyjatku(self):
		self.env.company.sudo().fiscalyear_lock_date = "2026-10-31"
		zadania = self._uruchom(self._kreator("2026-11-01", "2026-11-30"))
		self.assertEqual(len(zadania), 1)
		self.assertFalse(zadania.ksef_wyjatek_blokady_ids)

	def test_wyjatek_odwolany_po_zakonczeniu_zadan(self):
		self.env.company.sudo().fiscalyear_lock_date = "2026-11-30"
		zadanie = self._uruchom(self._kreator("2026-11-01", "2026-11-30", utworz_wyjatek=True))
		wyjatek = zadanie.ksef_wyjatek_blokady_ids
		# Wyjątek utworzony w zamrożonym TERAZ wygasłby po 24 h według zegara bazy (stan liczy Odoo z cr.now())
		wyjatek.sudo().end_datetime = datetime.now() + timedelta(days=1)
		zlecenie = self.Log.create({"direction": "import", "provider_id": self.provider.id,
			"parent_id": zadanie.id, "ksef_operation": "import_invoice"})

		zadanie.ksef_operation = "completed"
		self.Log._ksef_odtworzenie_odwolaj_wyjatki()
		self.assertEqual(wyjatek.state, "active", "zlecenie w toku – wyjątek zostaje")

		zlecenie.ksef_operation = "completed"
		self.Log._ksef_odtworzenie_odwolaj_wyjatki()
		self.assertEqual(wyjatek.state, "revoked")

	# --- przetwarzanie ---------------------------------------------------------------------------------

	def test_stan_importu_zakupow_bez_zmian(self):
		self.konfiguracja.write({"import_ksef_hwm_date": datetime(2026, 12, 20, 8, 0, 0),
			"import_last_success_date": datetime(2026, 12, 20, 8, 0, 0)})
		zadanie = self._uruchom(self._kreator("2026-11-01", "2026-11-30"))
		serwis = SerwisFiltry([strona([wystawiona(1, "2026-11-02"), wystawiona(2, "2026-11-03")])])

		wynik = zadanie._process_import_list(serwis)

		self.assertEqual(serwis.zapytania[0]["subject_type"], "Subject1")
		self.assertEqual(serwis.zapytania[0]["date_type"], "Issue")
		self.assertEqual(wynik["data"]["invoice_count"], 2)
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime(2026, 12, 20, 8, 0, 0))
		self.assertEqual(self.konfiguracja.import_last_success_date, datetime(2026, 12, 20, 8, 0, 0))
		self.assertFalse(self.konfiguracja.import_ksef_resume_date)
		self.assertEqual(len(self.Log.search([("ksef_odtworzenie", "=", True)])), 1)

	def test_limit_stron_kolejne_zadanie_od_dnia_ostatniej_faktury(self):
		self.konfiguracja.import_max_pages = 1
		zadanie = self._uruchom(self._kreator("2026-11-01", "2026-11-30"))
		serwis = SerwisFiltry([strona([wystawiona(1, "2026-11-02"), wystawiona(2, "2026-11-05")], has_more=True)])

		zadanie._process_import_list(serwis)

		nastepne = self.Log.search([("ksef_odtworzenie", "=", True), ("id", "!=", zadanie.id)])
		self.assertEqual(len(nastepne), 1)
		self.assertEqual(nastepne.ksef_import_params["date_from"], "2026-11-04T23:00:00Z")
		self.assertEqual(nastepne.ksef_import_params["date_to"], zadanie.ksef_import_params["date_to"])
		self.assertEqual(nastepne.ksef_import_params["journal_id"], self.dziennik.id)
		self.assertFalse(self.konfiguracja.import_ksef_resume_date)

	def test_limit_w_obrebie_jednego_dnia_bez_kontynuacji(self):
		"""Jeden dzień przekracza limit stron – bez nowego zadania (zapętlenie), opis w zadaniu."""
		self.konfiguracja.import_max_pages = 1
		zadanie = self._uruchom(self._kreator("2026-11-01", "2026-11-30"))
		serwis = SerwisFiltry([strona([wystawiona(1, "2026-11-01"), wystawiona(2, "2026-11-01")], has_more=True)])

		zadanie._process_import_list(serwis)

		self.assertFalse(self.Log.search([("ksef_odtworzenie", "=", True), ("id", "!=", zadanie.id)]))
		self.assertIn("bez kontynuacji", zadanie.message)

	def test_harmonogram_zakupow_nie_czeka_na_odtworzenie(self):
		self._uruchom(self._kreator("2026-11-01", "2026-11-30")).ksef_operation = "import_list"
		with patch("odoo.fields.Datetime.now", return_value=TERAZ + timedelta(minutes=5)):
			tak, powod = self.Log._should_create_import_list_job(self.konfiguracja, self.provider)
		self.assertTrue(tak, powod)

	# --- Odoo: kolejność dat w dzienniku ---------------------------------------------------------------

	def test_faktura_z_data_wczesniejsza_niz_ostatnia_w_dzienniku(self):
		"""Odtworzenie zaksięguje fakturę z datą wcześniejszą niż ostatnia w dzienniku (ta sama sekwencja)."""
		faktury = []
		for dzien in ("2026-11-20", "2026-11-02"):
			faktura = self.env["account.move"].create({
				"move_type": "out_invoice", "partner_id": self.klient.id, "journal_id": self.dziennik.id,
				"invoice_date": dzien, "date": dzien,
				"invoice_line_ids": [(0, 0, {"name": "Usługa", "quantity": 1, "price_unit": 100})],
			})
			faktura.action_post()
			faktury.append(faktura)
		pozniejsza, wczesniejsza = faktury
		self.assertEqual(wczesniejsza.state, "posted")
		self.assertEqual(str(wczesniejsza.date), "2026-11-02")
		self.assertGreater(wczesniejsza.sequence_number, pozniejsza.sequence_number)

	# --- zawężenie (filtry KSeF) -----------------------------------------------------------------------

	def test_filtry_domyslnie_tylko_faktury_fa(self):
		zadanie = self._uruchom(self._kreator("2026-11-01", "2026-11-30"))
		self.assertEqual(zadanie.ksef_import_params["filtry"], {"formType": "FA"})
		self.assertNotIn("Zawężenie", self.konfiguracja.message_ids[:1].body)

	def test_filtry_rodzaje_nabywca_numer(self):
		kreator = self._kreator("2026-11-01", "2026-11-30", rodzaj_kor=False, rodzaj_kor_zal=False,
			rodzaj_kor_roz=False, nabywca_ids=[(6, 0, self.klient.ids)], numer_faktury="  FV/7/2026 ")

		zadanie = self._uruchom(kreator)

		self.assertEqual(zadanie.ksef_import_params["filtry"], {
			"formType": "FA",
			"invoiceTypes": ["Vat", "Zal", "Roz", "Upr"],
			"buyerIdentifier": {"type": "Nip", "value": "2222222222"},
			"invoiceNumber": "FV/7/2026",
		})
		wpis = self.konfiguracja.message_ids[:1].body
		self.assertIn("Zawężenie", wpis)
		self.assertIn("2222222222", wpis)

	def test_filtr_numer_ksef(self):
		zadanie = self._uruchom(self._kreator("2026-11-01", "2026-11-30", numer_ksef="1234563218-20261102-0A-00"))
		self.assertEqual(zadanie.ksef_import_params["filtry"]["ksefNumber"], "1234563218-20261102-0A-00")

	def test_nabywca_vat_ue(self):
		niemiecki = self.env["res.partner"].create({"name": "Kunde GmbH", "is_company": True,
			"country_id": self.env.ref("base.de").id, "vat": "DE136695976"})
		zadanie = self._uruchom(self._kreator("2026-11-01", "2026-11-30", nabywca_ids=[(6, 0, niemiecki.ids)]))
		self.assertEqual(zadanie.ksef_import_params["filtry"]["buyerIdentifier"],
			{"type": "VatUe", "value": "DE136695976"})

	def test_kilku_nabywcow_zadanie_na_okno_i_nabywce(self):
		"""#46: lista nabywców – KSeF filtruje jednego nabywcę, więc zadanie na każdą parę okno × nabywca."""
		niemiecki = self.env["res.partner"].create({"name": "Kunde GmbH", "is_company": True,
			"country_id": self.env.ref("base.de").id, "vat": "DE136695976"})
		kreator = self._kreator("2026-01-01", "2026-06-30", rodzaj_kor=False,
			nabywca_ids=[(6, 0, (self.klient | niemiecki).ids)])

		zadania = self._uruchom(kreator)

		self.assertEqual(len(zadania), 4, "2 okna (≤ 99 dni) × 2 nabywców")
		pary = sorted((z.ksef_import_params["date_from"], z.ksef_import_params["filtry"]["buyerIdentifier"]["value"])
			for z in zadania)
		self.assertEqual([p[1] for p in pary], ["2222222222", "DE136695976", "2222222222", "DE136695976"])
		for z in zadania:
			self.assertEqual(z.ksef_import_params["filtry"]["invoiceTypes"], ["Vat", "Zal", "Roz", "Upr", "KorZal", "KorRoz"])
		wpis = self.konfiguracja.message_ids[:1].body
		self.assertIn("Zadania: 4", wpis)
		self.assertIn("nabywcy", wpis)
		self.assertIn("DE136695976", wpis)

	def test_nabywca_zagraniczny_z_polskim_nip(self):
		"""#45: 10 cyfr bez prefiksu = polski NIP niezależnie od kraju adresu; prefiks kraju UE = VAT UE."""
		Kreator = self.env["ksef.odtworzenie.sprzedazy.wizard"]
		de, sk = self.env.ref("base.de"), self.env.ref("base.sk")
		przypadki = [
			({"country_id": de.id, "vat": "1234563218"}, {"type": "Nip", "value": "1234563218"}),
			({"country_id": de.id, "vat": "PL 123-456-32-18"}, {"type": "Nip", "value": "1234563218"}),
			({"country_id": sk.id, "vat": "SK1234567890"}, {"type": "VatUe", "value": "SK1234567890"}),
			({"country_id": de.id, "vat": "136695976"}, {"type": "VatUe", "value": "DE136695976"}),
			({"vat": "1234563218"}, {"type": "Nip", "value": "1234563218"}),
		]
		for dane, oczekiwany in przypadki:
			with self.subTest(dane=dane):
				partner = self.env["res.partner"].new({"name": "Firma", "is_company": True, **dane})
				self.assertEqual(Kreator._identyfikator_nabywcy(partner), oczekiwany)

	def test_bledne_zawezenie(self):
		bez_nip = self.env["res.partner"].create({"name": "Jan Kowalski"})
		with self.assertRaisesRegex(UserError, "nie ma NIP-u ani numeru VAT UE"):
			self._uruchom(self._kreator("2026-11-01", "2026-11-30", nabywca_ids=[(6, 0, bez_nip.ids)]))
		with self.assertRaisesRegex(UserError, "co najmniej jeden rodzaj"):
			self._uruchom(self._kreator("2026-11-01", "2026-11-30", rodzaj_vat=False, rodzaj_kor=False,
				rodzaj_zal=False, rodzaj_roz=False, rodzaj_upr=False, rodzaj_kor_zal=False, rodzaj_kor_roz=False))
		with self.assertRaisesRegex(UserError, "nie oba"):
			self._uruchom(self._kreator("2026-11-01", "2026-11-30", numer_faktury="FV/1", numer_ksef="X"))
		self.assertFalse(self.Log.search([("ksef_odtworzenie", "=", True)]))

	def test_lista_wysyla_filtry_a_kontynuacja_je_przejmuje(self):
		self.konfiguracja.import_max_pages = 1
		zadanie = self._uruchom(self._kreator("2026-11-01", "2026-11-30", rodzaj_kor=False))
		serwis = SerwisFiltry([strona([wystawiona(1, "2026-11-02"), wystawiona(2, "2026-11-05")], has_more=True)])

		zadanie._process_import_list(serwis)

		self.assertEqual(serwis.zapytania[0]["filtry"], zadanie.ksef_import_params["filtry"])
		self.assertIn("invoiceTypes", serwis.zapytania[0]["filtry"])
		nastepne = self.Log.search([("ksef_odtworzenie", "=", True), ("id", "!=", zadanie.id)])
		self.assertEqual(nastepne.ksef_import_params["filtry"], zadanie.ksef_import_params["filtry"])

	def test_import_zakupow_bez_filtrow(self):
		with patch("odoo.fields.Datetime.now", return_value=TERAZ):
			zadanie = self.Log._create_import_list_record(self.konfiguracja, self.provider)
		self.assertNotIn("filtry", zadanie.ksef_import_params)
		serwis = SerwisFiltry([strona([])])
		zadanie._process_import_list(serwis)
		self.assertIsNone(serwis.zapytania[0]["filtry"])

	def test_zapytanie_ksef_lista_i_paczka_z_filtrami(self):
		"""Filtry dokładane do InvoiceQueryFilters – POST /invoices/query/metadata i /invoices/exports."""
		serwis = ProviderKsefApiService.__new__(ProviderKsefApiService)
		serwis.api_url = "https://ksef.example"
		odpowiedz = MagicMock(status_code=200)
		odpowiedz.json.return_value = {"referenceNumber": "R1", "hasMore": False, "invoices": []}
		filtry = {"formType": "FA", "invoiceTypes": ["Vat"]}
		with patch.object(ProviderKsefApiService, "_make_request", return_value=odpowiedz) as zapytanie, \
				patch.object(ProviderKsefApiService, "_nowy_klucz_symetryczny", return_value=(b"k", b"i", {})):
			serwis.get_received_invoices(datetime(2026, 11, 1), datetime(2026, 11, 30), 100,
				date_type="Issue", subject_type="Subject1", filtry=filtry)
			lista = zapytanie.call_args.kwargs["json"]
			serwis.zlec_paczke_faktur(datetime(2026, 11, 1), datetime(2026, 11, 30), "Issue", "Subject1", filtry=filtry)
			paczka = zapytanie.call_args.kwargs["json"]["filters"]

		for zapytanie_ksef in (lista, paczka):
			self.assertEqual(zapytanie_ksef["subjectType"], "Subject1")
			self.assertEqual(zapytanie_ksef["formType"], "FA")
			self.assertEqual(zapytanie_ksef["invoiceTypes"], ["Vat"])

	def test_etykiety_typu_faktur_do_importu(self):
		wybor = dict(self.env["communication.provider.ksef"]._fields["import_subject_type"].selection)
		self.assertEqual(wybor, {"SUBJECT1": "Faktury sprzedażowe (wystawione)",
			"SUBJECT2": "Faktury zakupowe (otrzymane)"})
