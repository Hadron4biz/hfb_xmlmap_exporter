# -*- coding: utf-8 -*-
"""Wydruk „Faktura KSeF” (2.217, #49).

- utrwalenie: tekst wydruku FA(3) dla wzorcowych XML bez zmian (poza stopką: wersja i data wydruku)
- faktura VAT RR (FA_RR(1)): parser i treść wydruku jak w wydruku KSeF (Aplikacja Podatnika)
"""
import logging
import os
import re

from lxml import etree, html

from odoo.tests import HttpCase, tagged

from ..common import KATALOG_WZORCOW, KsefTestCommon
from ...reports.invoice_report import KSeFParserFA3
from .test_utrwalenie_fa_rr import WZORCOWE_XML_FA3, _nip_wystawcy

_logger = logging.getLogger(__name__)


def _xml(nazwa):
	with open(os.path.join(KATALOG_WZORCOW, f"{nazwa}.xml"), "rb") as f:
		return f.read()


class WydrukCommon(KsefTestCommon):

	def _dane(self, xml_bytes, nip=None):
		return KSeFParserFA3(xml_bytes.decode(), company_nip=nip or _nip_wystawcy(xml_bytes)).parse()

	def _tekst(self, faktura, dane):
		"""Tekst wydruku (HTML bez znaczników, białe znaki scalone), bez wersji i daty wydruku."""
		raport = self.env.ref("hfb_xmlmap_exporter.action_report_ksef_invoice")
		kontekst = {"move_id": faktura.id, "active_id": faktura.id, "active_model": "account.move",
			"ksef_preview_data": dane, "print_datetime": "2026-12-30 12:00:00"}
		tresc, _typ = raport.with_context(**kontekst)._render_qweb_html(
			raport.report_name, faktura.ids,
			data={"ksef_preview_data": dane, "docs": faktura, "doc": faktura, "context": kontekst})
		drzewo = html.fromstring(tresc)
		for zbedne in drzewo.xpath("//style|//script"):
			zbedne.getparent().remove(zbedne)
		tekst = re.sub(r"\s+", " ", drzewo.text_content()).strip()
		return re.sub(r"Dokument wygenerowany w Odoo: \S+ ;", "Dokument wygenerowany w Odoo: <wersja> ;", tekst)

	def assertTekstWzorca(self, nazwa, tekst):
		sciezka = os.path.join(KATALOG_WZORCOW, f"wydruk_tekst_{nazwa}.txt")
		if os.environ.get("HFB_KSEF_ZAPISZ_WZORCE") == "1":
			with open(sciezka, "w", encoding="utf-8") as f:
				f.write(tekst + "\n")
			_logger.info("zapisano wzorzec wydruk_tekst_%s.txt", nazwa)
			return
		if not os.path.exists(sciezka):
			self.skipTest(f"brak wzorca wydruk_tekst_{nazwa}.txt - uruchom z HFB_KSEF_ZAPISZ_WZORCE=1")
		with open(sciezka, encoding="utf-8") as f:
			wzorzec = f.read()
		self.maxDiff = None
		self.assertEqual(tekst + "\n", wzorzec, f"tekst wydruku {nazwa} różni się od wzorca")


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe", "hfb_ksef_wydruk")
class TestUtrwalenieWydrukuFa3(WydrukCommon):
	"""Tekst wydruku FA(3) dla wzorcowych XML – bez zmian przy wydruku VAT RR (2.217)."""

	def test_tekst_wydruku_wzorcowych_xml_fa3(self):
		faktura = self.hfb_faktura()
		for nazwa in WZORCOWE_XML_FA3:
			with self.subTest(wzorzec=nazwa):
				xml_bytes = _xml(nazwa)
				self.assertTekstWzorca(nazwa, self._tekst(faktura, self._dane(xml_bytes)))


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe", "hfb_ksef_wydruk")
class TestWydrukFaRr(WydrukCommon):
	"""2.217: wydruk faktury VAT RR z XML FA_RR(1) – nagłówek, strony, pozycje, sumy, słownie, płatność."""

	def test_parser_pln_rozne_daty(self):
		dane = self._dane(_xml("fa_rr_vat_pln"), nip="1234563218")
		self.assertTrue(dane["is_rr"])
		self.assertEqual(dane["type"], "VAT_RR")
		self.assertEqual(dane["form_label"], "FA_RR(1)")
		self.assertEqual(dane["issuer"]["name"], "Gospodarstwo Rolne Testowe")
		self.assertEqual(dane["recipient"]["nip"], "1234563218")
		faktura = dane["invoice"]
		self.assertTrue(faktura["number"] and faktura["issue_date"])
		self.assertFalse(faktura["purchase_date"])  # różne daty – P_4AA w pozycjach
		self.assertEqual(len(dane["lines"]), 2)
		pierwsza = dane["lines"][0]
		self.assertEqual((pierwsza["name"], pierwsza["unit"], pierwsza["qty"], pierwsza["quality"]),
			("ziemniaki", "t", "2.00", "1"))
		self.assertEqual((pierwsza["price"], pierwsza["net"], pierwsza["rate_label"], pierwsza["refund"], pierwsza["gross"]),
			("1400.00", "2800.00", "7%", "196.00", "2996.00"))
		self.assertEqual(pierwsza["purchase_date"], "2026-04-10")
		sumy = dane["totals"]
		self.assertEqual((sumy["net"], sumy["refund"], sumy["gross"]), ("8800.00", "616.00", "9416.00"))
		self.assertEqual(sumy["in_words"], "dziewięć tysięcy czterysta szesnaście zł 00/100")
		self.assertFalse(dane["payment"])

	def test_parser_rachunek_i_waluta(self):
		dane = self._dane(_xml("fa_rr_vat_pln_rachunek"), nip="1234563218")
		self.assertEqual(dane["payment"]["method_label"], "Przelew")
		self.assertEqual(dane["payment"]["farmer_accounts"][0]["number"], "PL61109010140000071219812874")
		self.assertTrue(dane["invoice"]["purchase_date"])  # wspólna data – P_4A
		eur = self._dane(_xml("fa_rr_vat_eur"), nip="1234563218")
		self.assertEqual(eur["invoice"]["currency"], "EUR")
		self.assertEqual((eur["totals"]["net_pln"], eur["totals"]["gross_pln"]), ("35200.00", "37664.00"))
		self.assertEqual(eur["lines"][0]["exchange_rate"], "4")

	def test_tekst_wydruku_vat_rr(self):
		faktura = self.hfb_faktura()
		for nazwa in ("fa_rr_vat_pln", "fa_rr_vat_pln_rachunek", "fa_rr_vat_eur"):
			with self.subTest(wzorzec=nazwa):
				tekst = self._tekst(faktura, self._dane(_xml(nazwa), nip="1234563218"))
				for fraza in ("Faktura VAT RR", "Sprzedawca", "rolnik ryczałtowy", "Nabywca", "Opis klasy lub jakości",
						"Wartość bez ZZP", "Kwota zryczałtowanego zwrotu podatku", "Kwota należności ogółem",
						"Słownie:", "Źródło: KSeF XML (FA_RR(1))"):
					self.assertIn(fraza, tekst)
				for fraza in ("Brak w XML", "Brak pozycji", "Faktura VAT Numer", "Podsumowanie stawek podatku"):
					self.assertNotIn(fraza, tekst)
				self.assertTekstWzorca(nazwa, tekst)

	def test_parser_korekta_kor_vat_rr(self):
		"""2.221: korekta KOR_VAT_RR – dane faktury korygowanej, wiersze „przed”, sumy jako różnica."""
		dane = self._dane(_xml("fa_rr_kor_pln"), nip="1234563218")
		self.assertEqual(dane["type"], "KOR_VAT_RR")
		korekta = dane["correction"]
		self.assertTrue(korekta["exists"])
		self.assertEqual((korekta["reason"], korekta["type_code"]), ("Zmiana ceny ziemniaków", "2"))
		self.assertEqual(korekta["corrected_invoices"][0]["ksef_id"], "7777777777-20260412-0A1B2C3D4E5F-01")
		self.assertEqual([l["is_before_correction"] for l in dane["lines"]], [True, False, True, False])
		self.assertEqual((dane["totals"]["net"], dane["totals"]["gross"]), ("-200.00", "-214.00"))
		self.assertFalse(self._dane(_xml("fa_rr_vat_pln"), nip="1234563218")["correction"])

	def test_tekst_wydruku_kor_vat_rr(self):
		faktura = self.hfb_faktura()
		for nazwa in ("fa_rr_kor_pln", "fa_rr_kor_eur"):
			with self.subTest(wzorzec=nazwa):
				tekst = self._tekst(faktura, self._dane(_xml(nazwa), nip="1234563218"))
				for fraza in ("Faktura VAT RR KOREKTA", "Dane faktury korygowanej", "Przyczyna korekty:",
						"Zmiana ceny ziemniaków", "Typ skutku korekty:", "Stan przed",
						"Kwoty korekty – różnica względem faktury korygowanej", "7777777777-20260412-0A1B2C3D4E5F-01",
						"Źródło: KSeF XML (FA_RR(1))"):
					self.assertIn(fraza, tekst)
				self.assertNotIn("Brak w XML", tekst)
				self.assertTekstWzorca(nazwa, tekst)

	def test_stopka_wersja_xet_base(self):
		faktura = self.hfb_faktura()
		raport = self.env.ref("hfb_xmlmap_exporter.action_report_ksef_invoice")
		dane = self._dane(_xml("vat_jedna_pozycja"))
		kontekst = {"move_id": faktura.id, "ksef_preview_data": dane, "print_datetime": "2026-12-30 12:00:00"}
		tresc, _typ = raport.with_context(**kontekst)._render_qweb_html(raport.report_name, faktura.ids,
			data={"ksef_preview_data": dane, "docs": faktura, "doc": faktura, "context": kontekst})
		wersja = self.env["ir.module.module"].sudo().search([("name", "=", "hfb_xmlmap_exporter")]).installed_version
		self.assertIn("Dokument wygenerowany w Odoo:", tresc.decode())
		self.assertIn(wersja, re.sub(r"\s+", " ", html.fromstring(tresc).text_content()))



@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe", "hfb_ksef_wydruk")
class TestWydrukFaRrPdf(HttpCase):
	"""PDF z wkhtmltopdf (nie tylko HTML) – HttpCase: wkhtmltopdf pobiera style z serwera testowego.
	Przy HFB_KSEF_ZAPISZ_WZORCE=1 PDF trafia do tests/docker/wyniki/ (poza gitem) do obejrzenia."""

	def test_pdf_wkhtmltopdf(self):
		faktura = self.env["account.move"].create({"move_type": "entry"})
		raport = self.env.ref("hfb_xmlmap_exporter.action_report_ksef_invoice")
		for nazwa in ("fa_rr_vat_pln", "fa_rr_vat_eur", "fa_rr_kor_pln", "vat_jedna_pozycja"):
			with self.subTest(wzorzec=nazwa):
				dane = KSeFParserFA3(_xml(nazwa).decode(), company_nip="1234563218").parse()
				kontekst = {"move_id": faktura.id, "ksef_preview_data": dane, "print_datetime": "2026-12-30 12:00:00"}
				pdf, _typ = raport.with_context(force_report_rendering=True, **kontekst)._render_qweb_pdf(
					raport.report_name, faktura.ids,
					data={"ksef_preview_data": dane, "docs": faktura, "doc": faktura, "context": kontekst})
				self.assertTrue(pdf.startswith(b"%PDF"))
				katalog = os.path.join(os.path.dirname(__file__), "..", "docker", "wyniki")
				if os.environ.get("HFB_KSEF_ZAPISZ_WZORCE") == "1" and os.path.isdir(katalog):
					with open(os.path.join(katalog, f"wydruk_{nazwa}.pdf"), "wb") as f:
						f.write(pdf)
