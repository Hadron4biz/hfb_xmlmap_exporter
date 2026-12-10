from lxml import etree

from odoo.tests import tagged

from ..common import KsefTestCommon


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestWzorceXml(KsefTestCommon):
	"""XML wysyłany do KSeF porównany z plikami wzorcowymi (tests/data/wzorce/).

	Strony instrukcji: 02-wysylka, scenariusz 30. W refaktoringu wzorce nie mogą się zmieniać.
	"""

	def test_vat_jedna_pozycja(self):
		faktura = self.hfb_faktura(pozycje=((1, 100.0),))
		self.assertXmlZgodnyZeWzorcem("vat_jedna_pozycja", self.hfb_xml(faktura))

	def test_vat_trzy_pozycje(self):
		faktura = self.hfb_faktura(pozycje=((2, 10.0), (1, 99.99), (3, 0.33)))
		self.assertXmlZgodnyZeWzorcem("vat_trzy_pozycje", self.hfb_xml(faktura))

	def test_numeracja_pozycji_od_1(self):
		faktura = self.hfb_faktura(pozycje=((1, 10.0), (1, 20.0), (1, 30.0)))
		self.hfb_xml(faktura)
		numery = faktura.invoice_line_ids.sorted("sequence").mapped("ksef_nr_wiersza_fa")
		self.assertEqual([int(n) for n in numery], [1, 2, 3])

	def test_faktura_samemu_sobie_blokowana(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_id = self.env.company.partner_id
		self.assertTrue(faktura._ksef_business_errors())

	def test_p7_nazwa_produktu_gdy_brak_opisu(self):
		'''Odoo 20 zostawia pusty opis pozycji, gdy produkt nie ma opisu sprzedaży - P_7 = nazwa produktu
		z kodem (display_name), jak opis pozycji w Odoo 18.'''
		self.produkt.default_code = "USL-1"
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.invoice_line_ids.name = False
		faktura.action_post()
		self.assertFalse(faktura._ksef_business_errors())
		root = etree.fromstring(self.hfb_xml(faktura))
		self.assertEqual(root.xpath("//*[local-name()='FaWiersz']/*[local-name()='P_7']/text()"), ["[USL-1] Usługa testowa"])

	def test_pozycja_bez_nazwy_blokowana(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.invoice_line_ids.write({"product_id": False, "name": False})
		bledy = faktura._ksef_business_errors()
		self.assertEqual(len(bledy), 1)
		self.assertIn("P_7", bledy[0])
