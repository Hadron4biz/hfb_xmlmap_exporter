from odoo.tests import tagged

from ..common import KsefTestCommon, do_przeniesienia


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestZaliczkiSprzedaz(KsefTestCommon):
	"""Zaliczka (ZAL) i faktura końcowa (ROZ) z zamówienia sprzedaży (strona 07, scenariusz 33)."""

	def _zamowienie(self):
		zamowienie = self.env["sale.order"].create({
			"partner_id": self.klient.id,
			"date_order": "2026-11-02",
			"order_line": [(0, 0, {
				"product_id": self.produkt.id,
				"product_uom_qty": 2,
				"price_unit": 500.0,
				"tax_id": [(6, 0, self.vat23.ids)],  # Odoo 18: tax_id (od 19: tax_ids)
			})],
		})
		zamowienie.action_confirm()
		return zamowienie

	def _podatek_zaliczki(self):
		"""Odoo 16: podatek zaliczki wybiera się w kreatorze (pole Podatki) - nie jest brany z zamówienia.

		Bez niego zaliczka procentowa liczona jest od brutto i nie ma VAT (369 zamiast 300 + 69).
		"""
		return {"deposit_taxes_id": [(6, 0, self.vat23.ids)]}

	def _fakturuj(self, zamowienie, **wartosci):
		kreator = self.env["sale.advance.payment.inv"].with_context(
			active_model="sale.order", active_ids=zamowienie.ids,
		).create(wartosci)
		przed = zamowienie.invoice_ids
		kreator.create_invoices()
		faktura = zamowienie.invoice_ids - przed
		faktura.write({
			"invoice_date": "2026-11-02",
			"xml_export_template_id": self.szablony["VAT"].id,
		})
		return faktura

	def _zal_i_roz(self):
		"""Zamówienie 2 x 500 netto; zaliczka 30% (ZAL), potem faktura końcowa (ROZ); obie zatwierdzone."""
		zamowienie = self._zamowienie()
		zal = self._fakturuj(zamowienie, advance_payment_method="percentage", amount=30, **self._podatek_zaliczki())
		zal.action_post()
		self.hfb_nadaj_numer_ksef(zal)
		roz = self._fakturuj(zamowienie, advance_payment_method="delivered")
		roz.action_post()
		self.hfb_nadaj_numer_ksef(roz)
		return zal, roz

	def test_import_zaliczki_i_faktury_koncowej(self):
		"""ZAL i ROZ od dostawcy (strona 12): ROZ łączy się z ZAL po numerze KSeF, kwoty jak w dokumencie."""
		zal, roz = self._zal_i_roz()
		xml_zal, xml_roz = self.hfb_xml(zal), self.hfb_xml(roz)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()

		zakup_zal = self.hfb_importuj(xml_zal, provider, "zal.xml")
		zakup_zal.ksef_number = zal.ksef_number  # jak po pobraniu z KSeF
		zakup_roz = self.hfb_importuj(xml_roz, provider, "roz.xml")

		self.assertEqual(zakup_zal.ksef_rodzaj_faktury, "ZAL")
		self.assertAlmostEqual(zakup_zal.amount_untaxed, 300.0, places=2)
		self.assertAlmostEqual(zakup_zal.amount_tax, 69.0, places=2)
		self.assertEqual(zakup_roz.ksef_rodzaj_faktury, "ROZ")
		self.assertEqual(zakup_roz.ksef_related_zal_ids, zakup_zal)
		# do zapłaty i do odliczenia tylko część nieobjęta zaliczką
		self.assertAlmostEqual(zakup_roz.amount_untaxed, 700.0, places=2)
		self.assertAlmostEqual(zakup_roz.amount_tax, 161.0, places=2)
		self.assertAlmostEqual(zakup_roz.amount_total, 861.0, places=2)

	@do_przeniesienia("ZAL: pozycje zamówienia na fakturze (account.move.sale_order_line_ids, węzeł ZamowienieWiersz)")
	def test_zaliczka_i_faktura_koncowa(self):
		zamowienie = self._zamowienie()

		zal = self._fakturuj(zamowienie, advance_payment_method="percentage", amount=30, **self._podatek_zaliczki())
		self.assertEqual(zal.ksef_rodzaj_faktury, "ZAL")
		self.assertTrue(zal.sale_order_line_ids, "ZAL bez pozycji zamówienia")
		zal.action_post()
		self.assertEqual(self.hfb_bledy_xsd(zal), [])
		self.assertXmlZgodnyZeWzorcem("zal_30_procent", self.hfb_xml(zal))
		self.hfb_nadaj_numer_ksef(zal)

		roz = self._fakturuj(zamowienie, advance_payment_method="delivered")
		self.assertEqual(roz.ksef_rodzaj_faktury, "ROZ")
		self.assertEqual(roz.ksef_related_zal_ids, zal)
		roz.action_post()
		self.assertEqual(self.hfb_bledy_xsd(roz), [])
		self.assertXmlZgodnyZeWzorcem("roz_po_zaliczce", self.hfb_xml(roz))
