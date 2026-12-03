import os
import tempfile

from lxml import etree

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..common import KsefTestCommon, binarne


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestImportWieleFirm(KsefTestCommon):
	"""Import zakupu w bazie z kilkoma firmami: faktura trafia do firmy nabywcy (NIP w Podmiot2)."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# Druga firma z NIP-em klienta testowego - faktury wystawione przez firmę testową są jej zakupem
		cls.firma_b = cls.setup_other_company(name="Firma B Sp. z o.o.")["company"]
		cls.firma_b.vat = "PL2222222222"

	def _plik(self, xml_bytes):
		katalog = tempfile.mkdtemp(prefix="hfb-test-")
		sciezka = os.path.join(katalog, "faktura.xml")
		with open(sciezka, "wb") as f:
			f.write(xml_bytes)
		return sciezka

	def _zakupy(self, firma):
		return self.env["account.move"].search([("company_id", "=", firma.id), ("move_type", "=", "in_invoice")])

	def test_localdir_do_firmy_nabywcy(self):
		"""Katalog firmy testowej, faktura dla firmy B -> zakup w firmie B, nie w firmie konfiguracji."""
		xml = self.hfb_xml(self.hfb_faktura())
		provider = self.hfb_provider_importu()
		log, wynik = self.env["communication.provider.localdir"].sudo().browse(provider.provider_config_id)._import_file(self._plik(xml), provider)
		self.assertEqual(wynik, "imported", log.message)
		self.assertEqual(log.company_id, self.firma_b)
		zakup = self._zakupy(self.firma_b)
		self.assertEqual(len(zakup), 1)
		self.assertAlmostEqual(zakup.amount_total, 123.0, places=2)
		# podgląd PDF powstaje także w firmie bez providera KSeF (bez kodu QR)
		self.assertTrue(self.env["ir.attachment"].search_count([
			("res_model", "=", "account.move"), ("res_id", "=", zakup.id), ("mimetype", "=", "application/pdf"),
		]))
		self.assertFalse(zakup._build_ksef_qr_invoice_url())
		self.assertFalse(self._zakupy(self.env.company))

	def test_localdir_nabywca_z_ue(self):
		"""Nabywca z innego kraju UE (KodUE + NrVatUE zamiast NIP) -> zakup w tej firmie.

		Firma czeska ma w Odoo NIP bez prefiksu kraju - porównanie z kodem kraju firmy.
		"""
		firma_cz = self.setup_other_company(name="Firma CZ s.r.o.")["company"]
		firma_cz.write({"country_id": self.env.ref("base.cz").id, "vat": "10000003"})
		root = etree.fromstring(self.hfb_xml(self.hfb_faktura()))
		nip = root.xpath("//*[local-name()='Podmiot2']/*[local-name()='DaneIdentyfikacyjne']/*[local-name()='NIP']")[0]
		ns = etree.QName(nip).namespace
		kod, nr = etree.Element(f"{{{ns}}}KodUE"), etree.Element(f"{{{ns}}}NrVatUE")
		kod.text, nr.text = "CZ", "10000003"
		nip.addprevious(kod)
		nip.addprevious(nr)
		nip.getparent().remove(nip)
		provider = self.hfb_provider_importu()
		log, wynik = self.env["communication.provider.localdir"].sudo().browse(provider.provider_config_id)._import_file(
			self._plik(etree.tostring(root, xml_declaration=True, encoding="UTF-8")), provider)
		self.assertEqual(wynik, "imported", log.provider_message)
		self.assertEqual(log.company_id, firma_cz)
		self.assertEqual(len(self._zakupy(firma_cz)), 1)
		self.assertFalse(self._zakupy(self.env.company) | self._zakupy(self.firma_b))

	def test_localdir_nabywca_spoza_odoo(self):
		"""Nabywca, którego nie ma wśród firm -> plik odrzucony, żadnej faktury zakupu."""
		inny = self.env["res.partner"].create({
			"name": "Nabywca spoza Odoo", "is_company": True, "vat": "PL1111111111",
			"street": "ul. Inna 3", "zip": "00-003", "city": "Warszawa", "country_id": self.env.ref("base.pl").id,
		})
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_id = inny
		faktura.action_post()
		provider = self.hfb_provider_importu()
		log, wynik = self.env["communication.provider.localdir"].sudo().browse(provider.provider_config_id)._import_file(self._plik(self.hfb_xml(faktura)), provider)
		self.assertEqual(wynik, "error")
		self.assertEqual(log.state, "error")
		self.assertIn("1111111111", log.provider_message or "")
		self.assertFalse(self._zakupy(self.env.company) | self._zakupy(self.firma_b))

	def test_reczny_import_do_innej_firmy_odrzucony(self):
		"""Log firmy B z fakturą wystawioną na nabywcę spoza Odoo -> błąd, bez faktury zakupu."""
		inny = self.env["res.partner"].create({
			"name": "Nabywca spoza Odoo", "is_company": True, "vat": "PL1111111111",
			"street": "ul. Inna 3", "zip": "00-003", "city": "Warszawa", "country_id": self.env.ref("base.pl").id,
		})
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_id = inny
		faktura.action_post()
		log = self.env["communication.log"].sudo().create({
			"direction": "import",
			"provider_id": self.hfb_provider_importu().id,
			"company_id": self.firma_b.id,
			"file_name": "faktura.xml",
			"file_data": binarne(self.hfb_xml(faktura)),
		})
		with self.assertRaisesRegex(ValidationError, "nie jest firmą Firma B"):
			log.with_company(self.firma_b).action_restore_ksef_invoice()
		self.assertFalse(self._zakupy(self.firma_b))
