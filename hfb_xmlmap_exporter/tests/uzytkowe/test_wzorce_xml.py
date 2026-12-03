from odoo.tests import tagged

from ..common import KsefTestCommon, do_przeniesienia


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

	@do_przeniesienia("numeracja NrWierszaFa 1..n zapisywana w ksef_nr_wiersza_fa (20.0: 391f207, 544d1b0, 3ce5b23)")
	def test_numeracja_pozycji_od_1(self):
		faktura = self.hfb_faktura(pozycje=((1, 10.0), (1, 20.0), (1, 30.0)))
		self.hfb_xml(faktura)
		numery = faktura.invoice_line_ids.sorted("sequence").mapped("ksef_nr_wiersza_fa")
		self.assertEqual([int(n) for n in numery], [1, 2, 3])

	def test_faktura_samemu_sobie_blokowana(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_id = self.env.company.partner_id
		self.assertTrue(faktura._ksef_business_errors())
