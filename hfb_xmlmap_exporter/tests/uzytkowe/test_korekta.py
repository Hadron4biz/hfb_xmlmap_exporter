from odoo.exceptions import UserError
from odoo.tests import tagged

from ..common import KsefTestCommon, SZABLON_UNIWERSALNY, do_przeniesienia


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKorekta(KsefTestCommon):
	"""Korekta faktury wysłanej do KSeF (strona 05, scenariusz 32)."""

	def test_korekta_wymaga_numeru_ksef(self):
		faktura = self.hfb_faktura(zatwierdz=True)
		with self.assertRaises(UserError):
			faktura.action_create_ksef_correction()

	def test_korekta_wymaga_zatwierdzonej_faktury(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.ksef_number = "1234563218-20261102-000000000000-00"
		with self.assertRaises(UserError):
			faktura.action_create_ksef_correction()

	def _korekta(self, faktura):
		self.hfb_nadaj_numer_ksef(faktura)
		action = faktura.action_create_ksef_correction()
		return self.env["account.move"].browse(action["res_id"])

	def test_korekta_tworzy_kor_powiazana(self):
		faktura = self.hfb_faktura(zatwierdz=True)
		korekta = self._korekta(faktura)
		self.assertEqual(korekta.ksef_rodzaj_faktury, "KOR")
		self.assertEqual(korekta.ksef_corrects_move_id, faktura)
		self.assertEqual(korekta.state, "draft")

	def test_korekta_dostaje_szablon_providera_wysylki(self):
		"""Szablon eksportu providera, przez którego wysłano fakturę korygowaną (jej log wysyłki)."""
		szablon_providera = self._hfb_wczytaj_szablon(SZABLON_UNIWERSALNY)
		provider = self.hfb_provider_eksportu(szablon_providera)
		faktura = self.hfb_faktura()  # z jawnie wskazanym, innym szablonem
		faktura.ksef_log_id = self.env["communication.log"].sudo().create({
			"direction": "export", "provider_id": provider.id,
		})
		self.assertEqual(self._korekta(faktura).xml_export_template_id, szablon_providera)

	def test_korekta_bez_providera_dostaje_szablon_faktury(self):
		faktura = self.hfb_faktura()
		self.assertEqual(self._korekta(faktura).xml_export_template_id, faktura.xml_export_template_id)

	def test_korekta_ceny_zgodna_z_xsd_i_wzorcem(self):
		faktura = self.hfb_faktura(pozycje=((2, 10.0), (1, 100.0)))
		korekta = self._korekta(faktura)
		korekta.invoice_line_ids.sorted("sequence")[1].price_unit = 80.0
		korekta.invoice_date = "2026-11-10"
		korekta.ref = "Rabat po sprzedaży"  # PrzyczynaKorekty
		korekta.ksef_correction_type = "2"  # TypKorekty: w dacie wystawienia korekty
		korekta.action_post()
		self.assertEqual(self.hfb_bledy_xsd(korekta), [])
		self.assertXmlZgodnyZeWzorcem("kor_zmiana_ceny", self.hfb_xml(korekta))

	def test_duplikat_dostaje_szablon_providera(self):
		self.hfb_provider_eksportu()
		faktura = self.hfb_faktura(zatwierdz=False)
		self.assertEqual(faktura.copy().xml_export_template_id, self.szablony["VAT"])
