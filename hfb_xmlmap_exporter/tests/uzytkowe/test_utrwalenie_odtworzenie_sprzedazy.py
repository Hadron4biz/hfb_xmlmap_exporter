import base64
import hashlib

from lxml import etree

from odoo.tests import tagged

from ..common import KsefTestCommon, binarne


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestUtrwalenieOdtworzeniaZakupu(KsefTestCommon):
	"""Testy utrwalające odtworzenie faktury zakupu przed #44 (odtwarzanie faktur sprzedaży z KSeF).

	Utrwalają obecne zachowanie `action_restore_ksef_invoice` dla zakupów, które po zmianie
	(kierunek odtworzenia zależny od typu podmiotu) ma pozostać bez zmian.
	"""

	NUMER_KSEF = "1234563218-20261102-000000000001-00"

	def _importuj_z_numerem(self, xml_bytes, provider, numer, nazwa="faktura.xml"):
		"""Jak po pobraniu z KSeF: log importu z numerem KSeF."""
		log = self.env["communication.log"].sudo().create({
			"direction": "import",
			"provider_id": provider.id,
			"file_name": nazwa,
			"file_data": binarne(xml_bytes),
			"ksef_invoice_number": numer,
		})
		return log.action_restore_ksef_invoice()

	def _korekta(self):
		"""Faktura 2x10 + 1x100 netto i korekta ceny 100 -> 80 (zatwierdzone, z numerem KSeF)."""
		faktura = self.hfb_faktura(pozycje=((2, 10.0), (1, 100.0)))
		self.hfb_nadaj_numer_ksef(faktura)
		korekta = self.env["account.move"].browse(faktura.action_create_ksef_correction()["res_id"])
		korekta.write({
			"invoice_date": "2026-11-10",
			"ref": "Rabat po sprzedaży",
			"ksef_correction_type": "2",
		})
		korekta.invoice_line_ids.sorted("sequence")[1].price_unit = 80.0
		korekta.action_post()
		return faktura, korekta

	def test_zakup_projekt_dziennik_numer_skrot_zalacznik(self):
		"""VAT z numerem KSeF: projekt w dzienniku zakupów, numer KSeF, skrót XML, załącznik KSeF_<nr>.xml."""
		xml = self.hfb_xml(self.hfb_faktura())
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()

		zakup = self._importuj_z_numerem(xml, provider, self.NUMER_KSEF)

		self.assertEqual(zakup.move_type, "in_invoice")
		self.assertEqual(zakup.state, "draft")
		self.assertEqual(zakup.journal_id.type, "purchase")
		self.assertEqual(zakup.ksef_number, self.NUMER_KSEF)
		self.assertEqual(zakup.ksef_invoice_hash, base64.b64encode(hashlib.sha256(xml).digest()).decode("ascii"))
		zalacznik = self.env["ir.attachment"].search([
			("res_model", "=", "account.move"), ("res_id", "=", zakup.id),
			("name", "=", f"KSeF_{self.NUMER_KSEF}.xml"),
		])
		self.assertEqual(len(zalacznik), 1)
		self.assertEqual(getattr(zalacznik.raw, "content", zalacznik.raw), xml)
		self.assertEqual(zakup.ksef_log_id.import_move_id, zakup)

	def test_partner_sprzedawcy_odtworzony_z_podmiot1(self):
		"""Sprzedawcy (Podmiot1) nie ma w bazie – partner utworzony z danych XML (nazwa, NIP)."""
		xml = self.hfb_xml(self.hfb_faktura())
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		Partner = self.env["res.partner"].with_context(active_test=False)
		self.assertFalse(Partner.search([("vat", "ilike", "1234563218")]))

		zakup = self.hfb_importuj(xml, provider)

		partner = Partner.search([("vat", "ilike", "1234563218")])
		self.assertEqual(len(partner), 1)
		self.assertEqual(zakup.partner_id, partner)
		self.assertEqual(partner.name, "Firma Testowa Sp. z o.o.")
		self.assertNotEqual(partner, self.env.company.partner_id)

	def test_korekta_bez_faktury_zrodlowej_projekt(self):
		"""KOR, której faktury korygowanej nie ma w Odoo: in_refund, projekt, bez powiązania."""
		faktura, korekta = self._korekta()
		xml_korekta = self.hfb_xml(korekta)
		# w bazie nie ma faktury z numerem KSeF faktury korygowanej
		faktura.with_context(ksef_bez_blokady=True).ksef_number = False
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()

		zakup_kor = self.hfb_importuj(xml_korekta, provider, "kor.xml")

		self.assertEqual(zakup_kor.move_type, "in_refund")
		self.assertEqual(zakup_kor.state, "draft")
		self.assertEqual(zakup_kor.ksef_rodzaj_faktury, "KOR")
		self.assertFalse(zakup_kor.reversed_entry_id)
		self.assertEqual(zakup_kor.journal_id.type, "purchase")

	def test_korekta_wiazana_z_faktura_o_numerze_ksef_dowolnego_typu(self):
		"""Faktura korygowana szukana po numerze KSeF w firmie bez względu na typ – tu faktura sprzedaży.

		Stan przed #44: w zakupie nie występuje (faktura o tym numerze byłaby wystawiona przez firmę),
		przy odtwarzaniu sprzedaży wiąże korektę z fakturą źródłową.
		"""
		faktura, korekta = self._korekta()
		xml_korekta = self.hfb_xml(korekta)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()

		zakup_kor = self.hfb_importuj(xml_korekta, provider, "kor.xml")

		self.assertEqual(zakup_kor.move_type, "in_refund")
		self.assertEqual(zakup_kor.reversed_entry_id, faktura)

	def _xml_z_rodzajem(self, xml_bytes, rodzaj):
		root = etree.fromstring(xml_bytes)
		root.xpath("//*[local-name()='RodzajFaktury']")[0].text = rodzaj
		return etree.tostring(root, xml_declaration=True, encoding="UTF-8")

	def test_korekty_zaliczki_i_rozliczenia_jako_in_refund(self):
		"""KOR_ZAL i KOR_ROZ (rodzaj podmieniony w XML korekty): in_refund z rodzajem z XML, projekt."""
		_faktura, korekta = self._korekta()
		xml_korekta = self.hfb_xml(korekta)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()

		for rodzaj in ("KOR_ZAL", "KOR_ROZ"):
			with self.subTest(rodzaj=rodzaj):
				zakup = self.hfb_importuj(self._xml_z_rodzajem(xml_korekta, rodzaj), provider, f"{rodzaj}.xml")
				self.assertEqual(zakup.move_type, "in_refund")
				self.assertEqual(zakup.state, "draft")
				self.assertEqual(zakup.ksef_rodzaj_faktury, rodzaj)

	def test_sprzedaz_z_tym_samym_numerem_nie_jest_duplikatem_zakupu(self):
		"""Faktura sprzedaży z numerem KSeF w firmie nie blokuje zakupu z tym numerem (szukane tylko in_*)."""
		sprzedaz = self.hfb_faktura()
		self.hfb_nadaj_numer_ksef(sprzedaz)
		xml = self.hfb_xml(sprzedaz)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()

		zakup = self._importuj_z_numerem(xml, provider, sprzedaz.ksef_number)
		ponownie = self._importuj_z_numerem(xml, provider, sprzedaz.ksef_number, "b.xml")

		self.assertEqual(zakup.move_type, "in_invoice")
		self.assertNotEqual(zakup, sprzedaz)
		self.assertEqual(ponownie, zakup)
