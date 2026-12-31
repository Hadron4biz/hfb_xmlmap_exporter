# -*- coding: utf-8 -*-
"""
Testy utrwalające przed obsługą FA_RR(1) (#49). Utrwalają OBECNE zachowanie miejsc, które #49 rozszerzy
o własny przebieg faktury VAT RR (faktura dostawcy w dzienniku VAT RR):

- parser wydruku „Faktura KSeF” (`KSeFParserFA3.parse`) – pełny wynik dla wzorcowych XML FA(3)
  (tests/data/wzorce/*.xml) zapisany we wzorcach `wydruk_<nazwa>.json`; wydruk FA_RR nie może go zmienić;
- faktura dostawcy dziś: eksport do KSeF tylko dla `out_invoice`, brak blokady edycji i stanu
  „po wysyłce” dla zatwierdzonej faktury dostawcy bez numeru KSeF.

Już utrwalone gdzie indziej: `formCode` w `open_session` (test_utrwalenie_import_paczek),
filtr `formType: FA` (test_filtr_importu, test_odtworzenie_sprzedazy_kreator), brak domyślnego
szablonu eksportu na fakturze dostawcy (test_provider).
"""
import json
import logging
import os

from lxml import etree

from odoo.tests import tagged

from ..common import KATALOG_WZORCOW, KsefTestCommon
from ...reports.invoice_report import KSeFParserFA3

_logger = logging.getLogger(__name__)


# wzorcowe XML FA(3) z test_wzorce_xml / test_korekta / test_zaliczki / test_podmiot3 (lista stała –
# późniejsze wzorce, np. FA_RR, nie trafiają do tego testu)
WZORCOWE_XML_FA3 = (
	"kor_zmiana_ceny",
	"roz_po_zaliczce",
	"vat_jedna_pozycja",
	"vat_podmiot3_jst",
	"vat_trzy_pozycje",
	"zal_30_procent",
)


def _nip_wystawcy(xml_bytes):
	root = etree.fromstring(xml_bytes)
	return root.xpath(
		"string(//*[local-name()='Podmiot1']/*[local-name()='DaneIdentyfikacyjne']/*[local-name()='NIP'])"
	)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestUtrwalenieParserWydruku(KsefTestCommon):
	"""Wynik parsera wydruku dla wzorcowych XML FA(3) bez zmian (#49)."""

	def assertWynikParseraZgodny(self, nazwa, wynik):
		aktualny = json.dumps(wynik, indent=1, sort_keys=True, ensure_ascii=False, default=str) + "\n"
		sciezka = os.path.join(KATALOG_WZORCOW, f"wydruk_{nazwa}.json")
		if os.environ.get("HFB_KSEF_ZAPISZ_WZORCE") == "1":
			with open(sciezka, "w", encoding="utf-8") as f:
				f.write(aktualny)
			_logger.info("zapisano wzorzec wydruk_%s.json", nazwa)
			return
		if not os.path.exists(sciezka):
			self.skipTest(f"brak wzorca wydruk_{nazwa}.json - uruchom z HFB_KSEF_ZAPISZ_WZORCE=1")
		with open(sciezka, encoding="utf-8") as f:
			wzorzec = f.read()
		self.maxDiff = None
		self.assertEqual(aktualny, wzorzec, f"wynik parsera wydruku dla {nazwa}.xml różni się od wzorca")

	def test_parser_wzorcowych_xml_fa3(self):
		for nazwa in WZORCOWE_XML_FA3:
			with self.subTest(wzorzec=nazwa):
				with open(os.path.join(KATALOG_WZORCOW, f"{nazwa}.xml"), "rb") as f:
					xml_bytes = f.read()
				wynik = KSeFParserFA3(xml_bytes.decode(), company_nip=_nip_wystawcy(xml_bytes)).parse()
				self.assertEqual(wynik["our_role"], "issuer")
				self.assertWynikParseraZgodny(nazwa, wynik)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestUtrwalenieFakturaDostawcy(KsefTestCommon):
	"""Faktura dostawcy przed #49: poza przebiegiem wysyłki do KSeF."""

	def _faktura_dostawcy(self):
		faktura = self.env["account.move"].create({
			"move_type": "in_invoice",
			"partner_id": self.klient.id,
			"invoice_date": "2026-11-02",
			"date": "2026-11-02",
			"invoice_line_ids": [(0, 0, {
				"product_id": self.produkt.id,
				"quantity": 1,
				"price_unit": 100.0,
				"tax_ids": [(5, 0, 0)],
			})],
		})
		faktura.action_post()
		return faktura

	def test_eksport_tylko_faktur_sprzedazy(self):
		self.assertEqual(self.env["account.move"]._KSEF_EXPORT_MOVE_TYPES, ("out_invoice",))

	def test_zatwierdzona_bez_numeru_ksef_bez_blokady(self):
		faktura = self._faktura_dostawcy()
		self.assertFalse(faktura._ksef_blokada())
		self.assertFalse(faktura._ksef_po_wysylce())
		faktura.ref = "RR/1/2026"
		self.assertEqual(faktura.ref, "RR/1/2026")
