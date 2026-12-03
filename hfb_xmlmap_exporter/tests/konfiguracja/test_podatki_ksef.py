from lxml import etree

from odoo.tests import tagged

from ..common import KsefTestCommon

FA3_NS = "http://crd.gov.pl/wzor/2025/06/25/13775/"

# Nazwy wymagane (TStawkaPodatku bez stawek historycznych 22/7/4/3) - #9
SPRZEDAZ = {"23", "8", "5", "0 KR", "0 WDT", "0 EX", "zw", "oo", "np I", "np II"}
ZAKUP = {"23", "8", "5", "0 KR", "zw", "oo", "np I", "np II"}


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestPodatkiKsef(KsefTestCommon):
	"""Podatki o nazwach z TStawkaPodatku: przemianowanie podatków l10n_pl i utworzenie brakujących (#9)."""

	def _podatek_planu(self, kod):
		return self.env.company._ksef_podatek_planu(kod)  # Odoo 16: bez account.chart.template.ref

	def _nazwy(self, typ):
		return set(self.env["account.tax"].search([
			("company_id", "=", self.env.company.id), ("type_tax_use", "=", typ),
		]).mapped("name"))

	def test_stawki_z_szablonu(self):
		"""Lista wymaganych nazw pochodzi z TStawkaPodatku szablonu."""
		stawki = self.env.company._ksef_stawki_podatku()
		self.assertEqual(stawki, ["23", "22", "8", "7", "5", "4", "3", "0 KR", "0 WDT", "0 EX", "zw", "oo", "np I", "np II"])

	def test_uzupelnienie_podatkow(self):
		zw = self._podatek_planu("vs_kraj_zw")
		usl23 = self._podatek_planu("vs_kraj_usl_23")
		self.env["res.lang"]._activate_lang("pl_PL")
		raport = self.env.company._ksef_uzupelnij_podatki()

		self.assertLessEqual(SPRZEDAZ, self._nazwy("sale"))
		self.assertLessEqual(ZAKUP, self._nazwy("purchase"))
		# istniejące podatki l10n_pl przemianowane (ten sam rekord - konta i znaczniki JPK zostają)
		self.assertEqual(zw.name, "zw")
		self.assertEqual(usl23.name, "23")
		self.assertEqual(self.vat23.name, "23")
		# nazwa we wszystkich językach (nazwa podatku jest tłumaczona)
		self.assertEqual(zw.with_context(lang="pl_PL").name, "zw")
		# bez duplikatów stawek 0% zwolnionych
		self.assertEqual(self.env["account.tax"].search_count([
			("company_id", "=", self.env.company.id), ("type_tax_use", "=", "sale"), ("name", "=", "zw"),
		]), 1)
		# brakujące utworzone na wzór podatku 0% planu kont
		oo = self.env["account.tax"].search([
			("company_id", "=", self.env.company.id), ("type_tax_use", "=", "sale"), ("name", "=", "oo"),
		])
		self.assertEqual(len(oo), 1)
		self.assertEqual(oo.amount, 0)
		self.assertTrue(oo.invoice_repartition_line_ids)
		self.assertIn("zw", raport)
		self.assertIn("oo", raport)

	def test_drugie_uruchomienie_bez_zmian(self):
		self.env.company._ksef_uzupelnij_podatki()
		przed = self.env["account.tax"].with_context(active_test=False).search_count([("company_id", "=", self.env.company.id)])
		raport = self.env.company._ksef_uzupelnij_podatki()
		po = self.env["account.tax"].with_context(active_test=False).search_count([("company_id", "=", self.env.company.id)])
		self.assertEqual(przed, po)
		self.assertIn("Bez zmian", raport)

	def test_faktura_zwolniona_w_xml(self):
		"""Podatek „zw” po uzupełnieniu daje w XML P_12 = zw i P_13_7, zgodnie ze schemą."""
		self.env.company._ksef_uzupelnij_podatki()
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.invoice_line_ids.tax_ids = self._podatek_planu("vs_kraj_zw")
		faktura.action_post()
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])
		root = etree.fromstring(self.hfb_xml(faktura))
		self.assertEqual(root.find(f".//{{{FA3_NS}}}P_12").text, "zw")
		# 16.0: bez formatera liczb XSD (#3) - "100" zamiast "100.00"
		self.assertEqual(root.find(f".//{{{FA3_NS}}}P_13_7").text, "100.00")

	def test_przycisk_w_konfiguracji_ksef(self):
		konfiguracja = self.env["communication.provider.ksef"].new({"company_id": self.env.company.id})
		akcja = konfiguracja.action_ksef_uzupelnij_podatki()
		self.assertEqual(akcja["tag"], "display_notification")
		self.assertIn("zw", self._nazwy("sale"))
