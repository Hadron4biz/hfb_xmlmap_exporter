from odoo.tests import Form, tagged

from ..common import KsefTestCommon, SZABLON_UNIWERSALNY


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
		inna = self.setup_other_company(name="Inna firma")["company"]
		provider.sudo().company_id = inna
		self.assertFalse(self._faktura_bez_szablonu().xml_export_template_id)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestCertyfikatSign(KsefTestCommon):
	"""
	Certyfikat SIGN jest obecnie nieużywany (oba backendy uwierzytelniają się podpisem XAdES
	certyfikatem AUTH). Od 2.28 kreator importu nie wymaga go także w wariancie Java Client;
	podany - musi być kompletną parą (certyfikat + klucz). JAVA-CLIENT.md, „Certyfikaty AUTH i SIGN”.
	"""

	def _kreator(self, backend):
		return self.env["ksef.certificate.import.wizard"].new({
			"api_backend": backend, "auth_cert_file": "Y2VydA==", "auth_key_file": "a2V5",
		})

	def test_pole_sign_opisane_jako_nieuzywane(self):
		pole = self.env["communication.provider.ksef"]._fields["sign_keystore_p12"]
		self.assertIn("nieużywany", pole.help)

	def test_kreator_java_bez_sign(self):
		kreator = self._kreator("java")
		kreator._validate_required_files()
		self.assertFalse(kreator._z_certyfikatem_sign())

	def test_kreator_java_niepelny_sign(self):
		from odoo.exceptions import UserError
		kreator = self._kreator("java")
		kreator.sign_cert_file = "Y2VydA=="
		with self.assertRaisesRegex(UserError, "SIGN"):
			kreator._validate_required_files()

	def test_kreator_java_z_pelnym_sign(self):
		kreator = self._kreator("java")
		kreator.sign_cert_file = "Y2VydA=="
		kreator.sign_key_file = "a2V5"
		kreator._validate_required_files()
		self.assertTrue(kreator._z_certyfikatem_sign())

	def test_podpowiedzi_bez_xades_tylko_w_javie(self):
		"""Podpis XAdES robi także Python - żadna podpowiedź nie może twierdzić inaczej."""
		pola = [
			self.env["communication.provider.ksef"]._fields["use_python_http"],
			self.env["ksef.certificate.import.wizard"]._fields["api_backend"],
		]
		for pole in pola:
			self.assertNotIn("XAdES signing", pole.help)
			self.assertNotIn("wymaga dwóch", pole.help.lower())

	def test_kreator_python_bez_sign(self):
		self._kreator("python")._validate_required_files()
