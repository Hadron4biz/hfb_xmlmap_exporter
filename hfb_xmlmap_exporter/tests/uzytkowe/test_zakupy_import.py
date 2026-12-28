from odoo.tests import tagged

from ..common import KsefTestCommon


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestZakupyImport(KsefTestCommon):
	"""Import faktur zakupowych z XML (strony 10-13, scenariusze 35-37).

	Faktura do importu pochodzi z eksportu tym samym szablonem: firma testowa wystawia
	fakturę, potem występuje jako nabywca i ją importuje - bez prawdziwych plików z KSeF.
	"""

	def test_import_vat(self):
		sprzedaz = self.hfb_faktura(pozycje=((2, 10.0), (1, 99.99)))
		xml = self.hfb_xml(sprzedaz)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()

		zakup = self.hfb_importuj(xml, provider)

		self.assertEqual(zakup.move_type, "in_invoice")
		self.assertEqual(zakup.ksef_rodzaj_faktury, "VAT")
		self.assertEqual(zakup.ref, sprzedaz.name)
		self.assertEqual(zakup.partner_id.vat and zakup.partner_id.vat[-10:], "1234563218")
		self.assertEqual(len(zakup.invoice_line_ids), 2)
		self.assertAlmostEqual(zakup.amount_untaxed, sprzedaz.amount_untaxed, places=2)
		self.assertAlmostEqual(zakup.amount_tax, sprzedaz.amount_tax, places=2)
		self.assertAlmostEqual(zakup.amount_total, sprzedaz.amount_total, places=2)

	def _korekta_od_dostawcy(self):
		"""Faktura 2x10 + 1x100 netto i korekta ceny 100 -> 80; obie zaimportowane jako zakup."""
		faktura = self.hfb_faktura(pozycje=((2, 10.0), (1, 100.0)))
		self.hfb_nadaj_numer_ksef(faktura)
		korekta = self.env["account.move"].browse(faktura.action_create_ksef_correction()["res_id"])
		korekta.write({
			"invoice_date": "2026-11-10",
			"ref": "Rabat po sprzedaży",
			"ksef_correction_type": "2",
		})
		korekta.invoice_line_ids.sorted("sequence")[1].price_unit = 80.0
		korekta.action_post()
		xml_faktura, xml_korekta = self.hfb_xml(faktura), self.hfb_xml(korekta)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()

		zakup = self.hfb_importuj(xml_faktura, provider, "fv.xml")
		zakup.ksef_number = faktura.ksef_number
		zakup.invoice_date = faktura.invoice_date
		zakup.action_post()
		return zakup, self.hfb_importuj(xml_korekta, provider, "kor.xml")

	def test_import_korekty(self):
		"""Korekta od dostawcy (strona 13): rodzaj, przyczyna, powiązanie z fakturą pierwotną."""
		zakup, zakup_kor = self._korekta_od_dostawcy()
		self.assertEqual(zakup_kor.ksef_rodzaj_faktury, "KOR")
		self.assertEqual(zakup_kor.ksef_przyczyna_korekty, "Rabat po sprzedaży")
		self.assertEqual(zakup_kor.reversed_entry_id, zakup)

	def test_import_korekty_kierunek_ksiegowania(self):
		"""Obniżka ceny o 20 netto: korekta zakupu zmniejsza koszt o 20 i VAT naliczony o 4,60."""
		zakup, zakup_kor = self._korekta_od_dostawcy()
		self.assertEqual(zakup_kor.move_type, "in_refund")
		self.assertAlmostEqual(zakup_kor.amount_untaxed, 20.0, places=2)
		self.assertAlmostEqual(zakup_kor.amount_tax, 4.6, places=2)
		self.assertAlmostEqual(zakup_kor.amount_total, 24.6, places=2)

	def test_import_korekty_zwiekszajacej_jako_faktura(self):
		"""Podwyżka ceny 100 -> 120 (2.106): korekta zwiększająca to faktura zakupu z rodzajem KOR, +20 netto."""
		faktura = self.hfb_faktura(pozycje=((2, 10.0), (1, 100.0)))
		self.hfb_nadaj_numer_ksef(faktura)
		korekta = self.env["account.move"].browse(faktura.action_create_ksef_correction()["res_id"])
		korekta.write({"invoice_date": "2026-11-10", "ref": "Dopłata", "ksef_correction_type": "2"})
		korekta.invoice_line_ids.sorted("sequence")[1].price_unit = 120.0
		korekta.action_post()
		xml_korekta = self.hfb_xml(korekta)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()

		zakup_kor = self.hfb_importuj(xml_korekta, provider, "kor.xml")

		self.assertEqual(zakup_kor.move_type, "in_invoice")
		self.assertEqual(zakup_kor.ksef_rodzaj_faktury, "KOR")
		self.assertFalse(zakup_kor.reversed_entry_id)
		self.assertEqual(zakup_kor.ksef_numer_korygowanej, faktura.ksef_number)
		self.assertAlmostEqual(zakup_kor.amount_untaxed, 20.0, places=2)
		self.assertAlmostEqual(zakup_kor.amount_tax, 4.6, places=2)
		self.assertAlmostEqual(zakup_kor.amount_total, 24.6, places=2)

	def test_import_wlasnej_sprzedazy_odrzucony(self):
		"""Faktura, w której sprzedawcą jest firma importująca, nie jest zakupem."""
		from odoo.exceptions import ValidationError
		xml = self.hfb_xml(self.hfb_faktura())
		with self.assertRaises(ValidationError):
			self.hfb_importuj(xml, self.hfb_provider_importu())

	def test_ponowny_import_bez_duplikatu(self):
		xml = self.hfb_xml(self.hfb_faktura())
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		pierwszy = self.hfb_importuj(xml, provider, "a.xml")
		drugi = self.hfb_importuj(xml, provider, "b.xml")
		self.assertEqual(pierwszy, drugi)

	def test_import_status_zaimportowany(self):
		"""Status obsługi 'Zaimportowany' liczony z logu importu (faktura powiązana z logiem)."""
		xml = self.hfb_xml(self.hfb_faktura())
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		zakup = self.hfb_importuj(xml, provider)
		self.assertEqual(zakup.ksef_process_state, "imported")
		self.assertEqual(zakup.ksef_log_id.direction, "import")
		self.assertEqual(zakup.ksef_process_message, "Faktura zaimportowana z katalogu LocalDir")
