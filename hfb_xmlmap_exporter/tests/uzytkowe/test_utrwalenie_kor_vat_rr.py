# -*- coding: utf-8 -*-
"""
Testy utrwalające przed korektą KOR_VAT_RR (2.221, #49). Utrwalają OBECNE zachowanie miejsc, które
korekta faktury VAT RR rozszerzy – poza fakturą VAT RR nic nie może się zmienić:

- zwykła faktura dostawcy (poza dziennikiem VAT RR) z numerem KSeF – bez korekty KSeF (odmowa, przycisk ukryty),
- kreator korekty FA(3): typy skutku 1–3, dzienniki sprzedaży, domyślne dzienniki z ustawień,
- mapowanie rodzaju faktury korygowanej na rodzaj korekty FA(3).

Już utrwalone gdzie indziej: XML VAT_RR (wzorce fa_rr_vat_*.xml w test_szablon_fa_rr), wydruk VAT RR
(wydruk_tekst_fa_rr_vat_*.txt w test_wydruk_fa_rr), korekta FA(3) z notą techniczną i wzorcem
kor_zmiana_ceny (test_korekta).
"""
from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import tagged

from ..common import KsefTestCommon
from ...wizard.ksef_korekta_wizard import TYPY_KOREKTY


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestUtrwalenieKorektyPrzedKorVatRr(KsefTestCommon):
	"""Korekta KSeF przed 2.221: tylko faktury sprzedaży FA(3)."""

	def _zwykla_faktura_dostawcy_w_ksef(self):
		faktura = self.env["account.move"].create({
			"move_type": "in_invoice", "partner_id": self.klient.id,
			"invoice_date": "2026-11-02", "date": "2026-11-02",
			"invoice_line_ids": [(0, 0, {"product_id": self.produkt.id, "quantity": 1, "price_unit": 100.0,
				"tax_ids": [(5, 0, 0)]})],
		})
		faktura.action_post()
		faktura.with_context(ksef_bez_blokady=True).sudo().ksef_number = "1234563218-20261102-000000000001-00"
		return faktura

	def test_zwykla_faktura_dostawcy_bez_korekty(self):
		faktura = self._zwykla_faktura_dostawcy_w_ksef()
		self.assertFalse(faktura.ksef_vat_rr)
		with self.assertRaisesRegex(UserError, "faktury sprzedażowej"):
			faktura.action_open_ksef_korekta_wizard()
		with self.assertRaisesRegex(UserError, "faktury sprzedażowej"):
			faktura.action_create_ksef_correction(przyczyna="x", typ_korekty="1")

	def test_przycisk_ukryty_dla_zwyklej_faktury_dostawcy(self):
		arch = etree.fromstring(self.env["account.move"].get_view(
			self.env.ref("account.view_move_form").id, "form")["arch"])
		przycisk = arch.xpath("//button[@name='action_open_ksef_korekta_wizard']")
		self.assertTrue(przycisk)
		self.assertIn("in_invoice", przycisk[0].get("invisible"))

	def test_kreator_fa3_typy_i_dzienniki_sprzedazy(self):
		self.assertEqual([k for k, _ in TYPY_KOREKTY], ["1", "2", "3"])
		faktura = self.hfb_faktura()
		faktura.with_context(ksef_bez_blokady=True).sudo().ksef_number = "1234563218-20261102-000000000001-00"
		kreator = self.env["ksef.korekta.wizard"].with_context(default_move_id=faktura.id).create({
			"przyczyna": "Rabat", "typ_korekty": "2"})
		self.assertEqual(kreator.dziennik_id.type, "sale")
		self.assertEqual(kreator.dziennik_noty_id.type, "sale")
		# 2.221: dziedzina dzienników wg typ_dziennika (wcześniej stała 'sale') – dla FA(3) nadal sprzedaż
		self.assertEqual(getattr(kreator, "typ_dziennika", "sale"), "sale")
		self.assertEqual(kreator.rodzaj_korekty, "KOR")

	def test_rodzaj_korekty_fa3(self):
		faktura = self.hfb_faktura()
		for rodzaj, korekta in (("VAT", "KOR"), ("ZAL", "KOR_ZAL"), ("ROZ", "KOR_ROZ"), ("KOR", "KOR"),
				("KOR_ZAL", "KOR_ZAL"), ("KOR_ROZ", "KOR_ROZ"), ("UPR", "KOR")):
			faktura.with_context(ksef_bez_blokady=True).sudo().ksef_rodzaj_faktury = rodzaj
			self.assertEqual(faktura._get_ksef_correction_type(), korekta, rodzaj)
