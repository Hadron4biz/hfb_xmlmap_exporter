from odoo.tests import Form, tagged

from ..common import KsefTestCommon, SZABLON_UNIWERSALNY, do_przeniesienia


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestSzablonProvidera(KsefTestCommon):
	"""Szablon eksportu z konfiguracji providera ('Domyślny szablon') trafia na faktury sprzedaży."""

	def _faktura_bez_szablonu(self, move_type="out_invoice", **wartosci):
		return self.env["account.move"].create({
			"move_type": move_type,
			"partner_id": self.klient.id,
			"invoice_date": "2026-11-02",
			"invoice_line_ids": [(0, 0, {"product_id": self.produkt.id, "quantity": 1, "price_unit": 10.0})],
			**wartosci,
		})

	def test_bez_providera_brak_szablonu(self):
		self.assertFalse(self._faktura_bez_szablonu().xml_export_template_id)

	def test_nowa_faktura_dostaje_szablon_providera(self):
		self.hfb_provider_eksportu()
		self.assertEqual(self._faktura_bez_szablonu().xml_export_template_id, self.szablony["VAT"])

	def test_formularz_nowej_faktury_pokazuje_szablon(self):
		"""Przycisk Nowa: szablon widoczny w formularzu przed zapisem (wartość domyślna)."""
		self.hfb_provider_eksportu()
		form = Form(self.env["account.move"].with_context(default_move_type="out_invoice"))
		self.assertEqual(form.xml_export_template_id, self.szablony["VAT"])
		form.partner_id = self.klient
		with form.invoice_line_ids.new() as linia:
			linia.product_id = self.produkt
		self.assertEqual(form.save().xml_export_template_id, self.szablony["VAT"])

	def test_formularz_noty_bez_szablonu(self):
		self.hfb_provider_eksportu()
		form = Form(self.env["account.move"].with_context(default_move_type="out_refund"))
		self.assertFalse(form.xml_export_template_id)

	def test_jawny_szablon_nie_jest_nadpisywany(self):
		self.hfb_provider_eksportu()
		inny = self._hfb_wczytaj_szablon(SZABLON_UNIWERSALNY)
		faktura = self._faktura_bez_szablonu(xml_export_template_id=inny.id)
		self.assertEqual(faktura.xml_export_template_id, inny)

	def test_nota_i_zakup_bez_szablonu(self):
		"""Nota korygująca (out_refund, np. RFV z korekty) i faktura zakupu nie są wysyłane do KSeF."""
		self.hfb_provider_eksportu()
		self.assertFalse(self._faktura_bez_szablonu("out_refund").xml_export_template_id)
		self.assertFalse(self._faktura_bez_szablonu("in_invoice").xml_export_template_id)

	def test_provider_innej_firmy_pomijany(self):
		provider = self.hfb_provider_eksportu()
		# Odoo 16: setup_company_data (od 17: setup_other_company)
		inna = self.setup_company_data("Inna firma", chart_template=self.env.ref("l10n_pl.pl_chart_template"))["company"]
		# 16.0: firma providera = firma jego konfiguracji (provider nie ma pola company_id)
		self.env["communication.provider.ksef"].sudo().browse(provider.provider_config_id).company_id = inna
		self.assertFalse(self._faktura_bez_szablonu().xml_export_template_id)
