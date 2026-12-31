# -*- coding: utf-8 -*-
"""2.221 (#49): korekta faktury VAT RR (KOR_VAT_RR, schemat FA_RR(1)).

Jak korekta FA(3): kreator „Korekta KSeF” → nota techniczna (odwrócenie faktury VAT RR, dziennik zakupów spoza
VAT RR, poza KSeF) i faktura korygująca w szkicu w dzienniku VAT RR z pozycjami „po” powiązanymi z pozycjami
faktury korygowanej. XML: RodzajFaktury KOR_VAT_RR, PrzyczynaKorekty, TypKorekty (1–4), DaneFaKorygowanej
z numerem KSeF, sumy jako różnica, wiersze „przed” (StanPrzed) i „po” z numerem pozycji korygowanej.
"""
from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_szablon_fa_rr import SzablonFaRrCommon

NR_KSEF = "7777777777-20260412-0A1B2C3D4E5F-01"


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKorektaVatRr(SzablonFaRrCommon):

	def setUp(self):
		super().setUp()
		self.dziennik_noty = self.env["account.journal"].create({
			"name": "Noty techniczne VAT RR", "code": "NTRR", "type": "purchase", "sequence": 1})

	def _w_ksef(self, faktura):
		faktura.with_context(ksef_bez_blokady=True).sudo().ksef_number = NR_KSEF
		return faktura

	def _kreator(self, faktura, **wartosci):
		return self.env["ksef.korekta.wizard"].with_context(default_move_id=faktura.id).create(dict({
			"przyczyna": "Zmiana ceny ziemniaków", "typ_korekty": "2", "data": "2026-04-20"}, **wartosci))

	def _korekta(self, faktura, **wartosci):
		akcja = self._kreator(faktura, **wartosci).action_confirm()
		return self.env["account.move"].browse(akcja["res_id"])

	def _ns(self, root):
		return {"rr": root.nsmap[None] if None in root.nsmap else root.nsmap.get("ns")}

	def test_kreator_domyslne_dla_vat_rr(self):
		faktura = self._w_ksef(self._faktura())
		kreator = self._kreator(faktura)
		self.assertTrue(kreator.vat_rr)
		self.assertEqual(kreator.typ_dziennika, "purchase")
		self.assertEqual(kreator.rodzaj_korekty, "KOR_VAT_RR")
		self.assertEqual(kreator.dziennik_id, self.dziennik_rr)
		self.assertEqual(kreator.dziennik_noty_id.type, "purchase")
		self.assertFalse(kreator.dziennik_noty_id.ksef_vat_rr)

	def test_korekta_wymaga_numeru_ksef(self):
		with self.assertRaisesRegex(UserError, "faktury VAT RR przyjętej przez KSeF"):
			self._faktura().action_open_ksef_korekta_wizard()

	def test_korekta_tworzy_note_techniczna_i_korekte(self):
		faktura = self._w_ksef(self._faktura())
		korekta = self._korekta(faktura, dziennik_noty_id=self.dziennik_noty.id, typ_korekty="4")
		nota = faktura.reversal_move_ids.filtered(lambda m: m.move_type == "in_refund")
		self.assertEqual(len(nota), 1)
		self.assertEqual((nota.state, nota.journal_id, nota.ksef_nota_techniczna), ("posted", self.dziennik_noty, True))
		self.assertFalse(nota.ksef_vat_rr)
		self.assertEqual((korekta.move_type, korekta.state, korekta.journal_id), ("in_invoice", "draft", self.dziennik_rr))
		self.assertEqual(korekta.ksef_rodzaj_faktury, "KOR_VAT_RR")
		self.assertEqual(korekta.ksef_corrects_move_id, faktura)
		self.assertEqual(korekta.ksef_numer_korygowanej, NR_KSEF)
		self.assertEqual(korekta.ksef_correction_type, "4")
		self.assertEqual(korekta.ksef_przyczyna_korekty, "Zmiana ceny ziemniaków")
		self.assertNotEqual(korekta.ref, "Zmiana ceny ziemniaków")
		self.assertEqual(korekta.xml_export_template_id, self.szablon_fa_rr)
		self.assertEqual(str(korekta.invoice_date), "2026-04-20")
		self.assertEqual(korekta.invoice_line_ids.mapped("ksef_corrected_line_id"), faktura.invoice_line_ids)
		self.assertEqual([str(d) for d in korekta.invoice_line_ids.mapped("ksef_rr_data_nabycia")],
			["2026-04-10", "2026-04-11"])

	def test_xml_korekty_ceny_pln(self):
		faktura = self._w_ksef(self._faktura())
		korekta = self._korekta(faktura)
		korekta.invoice_line_ids.sorted("sequence")[0].price_unit = 1300.0
		korekta.action_post()
		xml = self._xml(korekta)
		self.assertXmlZgodnyZeWzorcem("fa_rr_kor_pln", xml)
		root = etree.fromstring(xml)
		ns = self._ns(root)
		tekst = lambda xp: root.xpath(xp + "/text()", namespaces=ns)
		self.assertEqual(tekst("//rr:RodzajFaktury"), ["KOR_VAT_RR"])
		self.assertEqual(tekst("//rr:PrzyczynaKorekty"), ["Zmiana ceny ziemniaków"])
		self.assertEqual(tekst("//rr:TypKorekty"), ["2"])
		self.assertEqual(tekst("//rr:DaneFaKorygowanej/rr:NrFaKorygowanej"), [faktura.name])
		self.assertEqual(tekst("//rr:DaneFaKorygowanej/rr:DataWystFaKorygowanej"), ["2026-04-12"])
		self.assertEqual(tekst("//rr:DaneFaKorygowanej/rr:NrKSeF"), ["1"])
		self.assertEqual(tekst("//rr:DaneFaKorygowanej/rr:NrKSeFFaKorygowanej"), [NR_KSEF])
		self.assertEqual((tekst("//rr:P_11_1"), tekst("//rr:P_11_2"), tekst("//rr:P_12_1")),
			(["-200.00"], ["-14.00"], ["-214.00"]))
		self.assertTrue(tekst("//rr:P_12_2")[0].startswith("minus"), tekst("//rr:P_12_2"))
		self.assertEqual(tekst("//rr:FakturaRRWiersz/rr:NrWierszaFa"), ["1", "1", "2", "2"])
		self.assertEqual(tekst("//rr:FakturaRRWiersz/rr:P_8"), ["2800.00", "2600.00", "6000.00", "6000.00"])
		self.assertEqual(len(root.xpath("//rr:FakturaRRWiersz[rr:StanPrzed='1']", namespaces=ns)), 2)
		self.assertEqual(tekst("//rr:FakturaRRWiersz/rr:P_4AA"), ["2026-04-10", "2026-04-10", "2026-04-11", "2026-04-11"])

	def test_xml_faktury_korygowanej_bez_stan_przed(self):
		faktura = self._w_ksef(self._faktura())
		self._korekta(faktura)
		xml = self.hfb_xml(faktura)
		self.assertXmlZgodnyZeWzorcem("fa_rr_vat_pln", xml)

	def test_xml_korekty_pozycja_dodana_i_usunieta(self):
		faktura = self._w_ksef(self._faktura())
		korekta = self._korekta(faktura)
		pozycje = korekta.invoice_line_ids.sorted("sequence")
		korekta.write({"invoice_line_ids": [(2, pozycje[1].id), (0, 0, {
			"product_id": self.marchew.id, "name": "marchew klasa II", "quantity": 1, "price_unit": 1000.0,
			"product_uom_id": self.marchew.uom_id.id, "tax_ids": [(6, 0, self.rr7.ids)],
			"ksef_rr_data_nabycia": "2026-04-15"})]})
		korekta.action_post()
		root = etree.fromstring(self._xml(korekta))
		ns = self._ns(root)
		self.assertEqual(root.xpath("//rr:FakturaRRWiersz/rr:NrWierszaFa/text()", namespaces=ns), ["1", "1", "2", "3"])
		self.assertEqual(root.xpath("//rr:FakturaRRWiersz[rr:StanPrzed='1']/rr:NrWierszaFa/text()", namespaces=ns),
			["1", "2"])
		self.assertEqual(root.xpath("//rr:P_11_1/text()", namespaces=ns), ["-5000.00"])

	def test_xml_korekty_waluta_obca(self):
		eur = self.env.ref("base.EUR")
		eur.active = True
		self.env["res.currency.rate"].create({"name": "2026-04-10", "rate": 0.25, "currency_id": eur.id,
			"company_id": self.env.company.id})
		faktura = self._w_ksef(self._faktura(waluta=eur))
		korekta = self._korekta(faktura)
		korekta.invoice_line_ids.sorted("sequence")[0].price_unit = 1300.0
		korekta.action_post()
		xml = self._xml(korekta)
		self.assertXmlZgodnyZeWzorcem("fa_rr_kor_eur", xml)
		root = etree.fromstring(xml)
		ns = self._ns(root)
		self.assertEqual(root.xpath("//rr:P_11_1/text()", namespaces=ns), ["-200.00"])
		self.assertEqual(root.xpath("//rr:P_11_1W/text()", namespaces=ns), ["-800.00"])
		self.assertEqual(root.xpath("//rr:P_12_1W/text()", namespaces=ns), ["-856.00"])

	def test_dzienniki_korekty_vat_rr(self):
		faktura = self._w_ksef(self._faktura())
		with self.assertRaisesRegex(UserError, "spoza VAT RR"):
			faktura.action_create_ksef_correction(przyczyna="x", typ_korekty="2", dziennik_noty=self.dziennik_rr)
		with self.assertRaisesRegex(UserError, "w dzienniku VAT RR"):
			faktura.action_create_ksef_correction(przyczyna="x", typ_korekty="2", dziennik=self.dziennik_noty,
				dziennik_noty=self.dziennik_noty)

	def test_typ_4_tylko_dla_vat_rr(self):
		faktura = self.hfb_faktura()
		faktura.with_context(ksef_bez_blokady=True).sudo().ksef_number = "1234563218-20261102-000000000001-00"
		kreator = self.env["ksef.korekta.wizard"].with_context(default_move_id=faktura.id).create({
			"przyczyna": "Rabat", "typ_korekty": "4"})
		self.assertFalse(kreator.vat_rr)
		with self.assertRaisesRegex(UserError, "tylko dla faktur VAT RR"):
			kreator.action_confirm()
		with self.assertRaisesRegex(UserError, "tylko dla faktur VAT RR"):
			faktura.action_create_ksef_correction(przyczyna="x", typ_korekty="4")

	def test_przycisk_korekty_dla_faktury_vat_rr(self):
		arch = etree.fromstring(self.env["account.move"].get_view(
			self.env.ref("account.view_move_form").id, "form")["arch"])
		przycisk = arch.xpath("//button[@name='action_open_ksef_korekta_wizard']")[0]
		self.assertIn("not ksef_vat_rr", przycisk.get("invisible"))
