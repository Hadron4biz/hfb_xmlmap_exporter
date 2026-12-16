from lxml import etree

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from ..common import KsefTestCommon


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestBlokadaFaktury(KsefTestCommon):
	"""Blokada edycji zatwierdzonej faktury (#37, 2.96).

	Do 2.95 zatwierdzona, a nawet wysłana do KSeF faktura dawała się zmieniać (uwagi, termin płatności, pola KSeF,
	Podmiot3, ceny i ilości pozycji, numer KSeF), a „Przywróć do projektu” i „Anuluj” działały po wysłaniu.
	"""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.podmiot3 = cls.env["res.partner"].create({
			"name": "Gmina Testowa", "is_company": True, "vat": "PL3333333333",
			"street": "ul. Urzędowa 3", "zip": "00-003", "city": "Warszawa", "country_id": cls.env.ref("base.pl").id,
		})

	def _faktura(self, zatwierdz=True):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.write({"ksef_podmiot3_ids": [Command.create({"partner_id": self.podmiot3.id, "role": "8"})]})
		if zatwierdz:
			faktura.action_post()
		return faktura

	# ------------------------------------------------------------------
	# Projekt – bez zmian
	# ------------------------------------------------------------------
	def test_projekt_edytowalny(self):
		faktura = self._faktura(zatwierdz=False)
		self.assertFalse(faktura.ksef_blokada_edycji)
		faktura.write({"narration": "Uwagi", "ksef_p16": "1", "invoice_date_due": "2026-12-31"})
		faktura.invoice_line_ids[:1].write({"price_unit": 250.0, "ksef_gtin": "5901234123457"})
		faktura.ksef_podmiot3_ids.write({"share": 50.0})
		self.assertEqual(faktura.amount_untaxed, 250.0)

	# ------------------------------------------------------------------
	# Zatwierdzona faktura sprzedaży
	# ------------------------------------------------------------------
	def test_naglowek_zablokowany(self):
		faktura = self._faktura()
		self.assertTrue(faktura.ksef_blokada_edycji)
		self.assertFalse(faktura.ksef_po_wysylce)
		zmiany = {
			"narration": "ZMIANA", "ref": "ZMIANA", "invoice_date_due": "2027-01-31", "invoice_origin": "ZMIANA",
			"payment_reference": "ZMIANA", "ksef_p16": "1", "ksef_p18a": "1", "ksef_is_jst": True,
			"ksef_delivery_date": "2026-11-01", "invoice_city": "Radom", "ksef_facontrol": 7,
			"ksef_rodzaj_faktury": "UPR", "ksef_payment_form": "1",
		}
		for pole, wartosc in zmiany.items():
			with self.subTest(pole=pole):
				with self.assertRaisesRegex(UserError, "jest zatwierdzona"):
					faktura.write({pole: wartosc})
		self.assertFalse(faktura.narration)

	def test_dozwolone_po_zatwierdzeniu(self):
		faktura = self._faktura()
		faktura.write({"invoice_user_id": self.env.user.id})
		faktura.message_post(body="Notatka wewnętrzna")
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])			# walidacja zapisuje stan weryfikacji
		self.hfb_nadaj_numer_ksef(faktura)							# nadanie numeru KSeF
		self.assertTrue(faktura.ksef_number)
		faktura.write({"ksef_upo_state": faktura.ksef_upo_state})	# pola procesu KSeF – bez zmian wartości
		faktura.write({"narration": faktura.narration})				# zapis tej samej wartości – bez błędu

	def test_numer_ksef_niezmienny(self):
		faktura = self.hfb_nadaj_numer_ksef(self._faktura())
		numer = faktura.ksef_number
		faktura.write({"ksef_number": numer})
		for wartosc in ("1234563218-20261102-000000000099-00", False):
			with self.subTest(wartosc=wartosc):
				with self.assertRaisesRegex(UserError, "Nr KSeF"):
					faktura.write({"ksef_number": wartosc})
		self.assertEqual(faktura.ksef_number, numer)

	def test_pozycje_zablokowane(self):
		faktura = self._faktura()
		pozycja = faktura.invoice_line_ids[:1]
		for pole, wartosc in {"price_unit": 200.0, "quantity": 3.0, "name": "Inna usługa", "discount": 10.0,
				"ksef_gtin": "5901234123457", "ksef_pkwiu": "62.01"}.items():
			with self.subTest(pole=pole):
				with self.assertRaisesRegex(UserError, "Pozycja"):
					pozycja.write({pole: wartosc})
		self.assertEqual(pozycja.price_unit, 100.0)
		self.assertEqual(faktura.amount_total, 123.0)

	def test_dekretacja_pozycji_dozwolona(self):
		faktura = self._faktura()
		konto = self.company_data["default_account_revenue"].copy({"code": "700900"})
		pozycja = faktura.invoice_line_ids[:1]
		pozycja.write({"account_id": konto.id})
		self.assertEqual(pozycja.account_id, konto)

	def test_podmiot3_zablokowany(self):
		faktura = self._faktura()
		wiersz = faktura.ksef_podmiot3_ids
		with self.assertRaisesRegex(UserError, "Podmiot3"):
			wiersz.write({"share": 50.0})
		with self.assertRaisesRegex(UserError, "Podmiot3"):
			wiersz.unlink()
		with self.assertRaisesRegex(UserError, "Podmiot3"):
			self.env["account.move.ksef.podmiot3"].create({"move_id": faktura.id, "partner_id": self.klient.id,
				"role": "4"})
		with self.assertRaisesRegex(UserError, "Podmiot3"):
			faktura.write({"ksef_podmiot3_ids": [Command.create({"partner_id": self.klient.id, "role": "4"})]})
		with self.assertRaisesRegex(UserError, "Podmiot3"):
			faktura.write({"ksef_podmiot3_role": "4"})					# pole zgodności (pierwszy wiersz)
		self.assertEqual(len(faktura.ksef_podmiot3_ids), 1)
		self.assertEqual(faktura.ksef_podmiot3_ids.role, "8")

	def test_zapis_systemowy(self):
		faktura = self._faktura()
		faktura.with_context(ksef_bez_blokady=True).write({"narration": "Zapis systemowy"})
		self.assertIn("Zapis systemowy", str(faktura.narration))

	def test_platnosc_po_zatwierdzeniu(self):
		faktura = self.hfb_nadaj_numer_ksef(self._faktura())
		self.env["account.payment.register"].with_context(
			active_model="account.move", active_ids=faktura.ids).create({})._create_payments()
		self.assertIn(faktura.payment_state, ("paid", "in_payment"))

	# ------------------------------------------------------------------
	# Przywróć do projektu / Anuluj
	# ------------------------------------------------------------------
	def test_przywroc_przed_wysylka(self):
		faktura = self._faktura()
		self.assertTrue(faktura.show_reset_to_draft_button)
		faktura.button_draft()
		self.assertEqual(faktura.state, "draft")
		self.assertTrue(any("przywrócona do projektu przed wysłaniem" in (m.body or "") for m in faktura.message_ids))
		faktura.write({"narration": "Poprawka"})
		faktura.ksef_podmiot3_ids.write({"share": 50.0})
		faktura.action_post()
		with self.assertRaisesRegex(UserError, "jest zatwierdzona"):
			faktura.write({"narration": "Druga poprawka"})

	def test_anuluj_przed_wysylka(self):
		faktura = self._faktura()
		faktura.button_cancel()
		self.assertEqual(faktura.state, "cancel")

	def test_po_wysylce_tylko_korekta(self):
		faktura = self.hfb_nadaj_numer_ksef(self._faktura())
		self.assertTrue(faktura.ksef_po_wysylce)
		self.assertFalse(faktura.show_reset_to_draft_button)
		with self.assertRaisesRegex(UserError, "jest w KSeF .*Korekta KSeF"):
			faktura.button_draft()
		with self.assertRaisesRegex(UserError, "jest w KSeF"):
			faktura.button_cancel()
		with self.assertRaisesRegex(UserError, "jest w KSeF"):
			faktura.write({"narration": "ZMIANA"})
		self.assertEqual(faktura.state, "posted")

	def test_po_wystawieniu_offline(self):
		faktura = self._faktura()
		faktura.write({"ksef_issue_mode": "offline", "ksef_offline_mode": "offline",	# pola procesu – zapisuje moduł
			"ksef_offline_reason": "Test"})
		self.assertTrue(faktura.ksef_po_wysylce)
		self.assertFalse(faktura.show_reset_to_draft_button)
		with self.assertRaisesRegex(UserError, "trybie offline"):
			faktura.button_draft()

	# ------------------------------------------------------------------
	# Formularz
	# ------------------------------------------------------------------
	def test_formularz_tylko_do_odczytu(self):
		arch = etree.fromstring(self.env["account.move"].get_views([(False, "form")])["views"]["form"]["arch"])

		def readonly(pole):
			return {w.get("readonly") or "" for w in arch.xpath("//field[@name='%s'][not(ancestor::field)]" % pole)}

		for pole in ("narration", "ref", "invoice_date_due", "ksef_p16", "ksef_is_jst", "invoice_city",
				"ksef_podmiot3_ids", "ksef_delivery_date"):
			with self.subTest(pole=pole):
				wartosci = readonly(pole)
				self.assertTrue(wartosci, "pole %s w formularzu" % pole)
				self.assertTrue(all("ksef_blokada_edycji" in w or w in ("1", "True") for w in wartosci), wartosci)
		self.assertFalse(any("ksef_blokada_edycji" in w for w in readonly("invoice_user_id")))
		self.assertTrue(arch.xpath("//field[@name='ksef_blokada_edycji']"))

	# ------------------------------------------------------------------
	# Faktura zakupu z KSeF
	# ------------------------------------------------------------------
	def _zakup(self, numer="2222222222-20261102-000000000001-00"):
		zakup = self.env["account.move"].create({
			"move_type": "in_invoice",
			"partner_id": self.klient.id,
			"invoice_date": "2026-11-02",
			"ref": "FV/1/2026",
			"ksef_number": numer,
			"invoice_line_ids": [Command.create({
				"name": "Usługa", "quantity": 1, "price_unit": 100.0,
				"tax_ids": [Command.set(self.company_data["default_tax_purchase"].ids)],
			})],
		})
		zakup.action_post()
		return zakup

	def test_zakup_z_ksef(self):
		zakup = self._zakup()
		self.assertTrue(zakup.ksef_blokada_edycji)
		self.assertFalse(zakup.ksef_po_wysylce)
		with self.assertRaisesRegex(UserError, "Faktura zakupu"):
			zakup.write({"ref": "INNY"})
		with self.assertRaisesRegex(UserError, "Faktura zakupu"):
			zakup.invoice_line_ids[:1].write({"price_unit": 50.0})
		zakup.write({"payment_reference": "Przelew FV/1/2026"})			# tytuł płatności – dozwolony
		konto = self.company_data["default_account_expense"].copy({"code": "400900"})
		zakup.invoice_line_ids[:1].write({"account_id": konto.id})		# dekretacja – dozwolona
		zakup.button_draft()											# zakup – przywrócenie dozwolone
		zakup.write({"ref": "FV/1/2026-K"})
		self.assertEqual(zakup.state, "draft")

	def test_zakup_bez_numeru_ksef(self):
		zakup = self._zakup(numer=False)
		self.assertFalse(zakup.ksef_blokada_edycji)
		zakup.write({"ref": "INNY"})
