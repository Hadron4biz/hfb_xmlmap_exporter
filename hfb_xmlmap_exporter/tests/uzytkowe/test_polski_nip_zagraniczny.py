from unittest.mock import patch

from lxml import etree

from odoo.tests import tagged

from ..common import KsefTestCommon

ZAPYTANIE = "odoo.addons.hfb_xmlmap_exporter.models.ksef_biala_lista.requests.get"
NIP = "1234563218"
PODMIOT2 = "string(//*[local-name()='Podmiot2']/*[local-name()='DaneIdentyfikacyjne']/*[local-name()='%s'])"


class Odpowiedz:
	status_code = 200
	text = "{}"

	def json(self):
		return {"result": {"accountAssigned": "TAK", "requestDateTime": "02-11-2026 10:00:00", "requestId": "abc-123"}}


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestPolskiNipZagraniczny(KsefTestCommon):
	"""Firma z siedzibą za granicą i polskim NIP-em (#45): import, eksport, ostrzeżenie, biała lista."""

	def _partner(self, kraj, vat):
		return self.env["res.partner"].create({"name": "Kontrahent %s" % vat, "is_company": True, "vat": vat,
			"country_id": self.env.ref("base.%s" % kraj).id, "city": "Miasto"})

	def _faktura(self, partner):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_id = partner
		faktura.action_post()
		return faktura

	def _identyfikator(self, faktura):
		root = etree.fromstring(self.hfb_xml(faktura))
		return tuple(root.xpath(PODMIOT2 % pole) for pole in ("NIP", "KodUE", "NrVatUE"))

	def _komunikat(self, partner):
		wynik = self._faktura(partner).action_validate_template()
		return wynik["params"]

	# ------------------------------------------------------------------
	# Eksport (szablon bez zmian)
	# ------------------------------------------------------------------
	def test_eksport_prefiks_pl_daje_nip(self):
		self.assertEqual(self._identyfikator(self._faktura(self._partner("de", "PL3313130851"))), ("3313130851", "", ""))

	def test_eksport_bez_prefiksu_daje_vat_ue(self):
		"""Odoo przyjmuje 10 cyfr przy kraju DE jako Steuernummer - bez prefiksu PL szablon daje VAT UE."""
		partner = self._partner("de", "3313130851")
		self.assertEqual(partner.vat, "3313130851")
		self.assertEqual(self._identyfikator(self._faktura(partner)), ("", "DE", "3313130851"))

	# ------------------------------------------------------------------
	# Import: nowy partner z pola NIP i zagranicznego adresu
	# ------------------------------------------------------------------
	def _import_od_dostawcy(self, kraj):
		root = etree.fromstring(self.hfb_xml(self.hfb_faktura()))
		root.xpath("//*[local-name()='Podmiot1']/*[local-name()='Adres']/*[local-name()='KodKraju']")[0].text = kraj
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		return self.hfb_importuj(etree.tostring(root), provider)

	def test_import_zagraniczny_dostawca_z_nip(self):
		dostawca = self._import_od_dostawcy("DE").partner_id
		self.assertEqual(dostawca.country_id.code, "DE")
		self.assertEqual(dostawca.vat, "PL" + NIP)
		self.assertEqual(self._identyfikator(self._faktura(dostawca)), (NIP, "", ""))

	def test_import_znajduje_partnera_bez_prefiksu(self):
		istniejacy = self._partner("de", NIP)
		self.assertEqual(self._import_od_dostawcy("DE").partner_id, istniejacy)
		self.assertEqual(istniejacy.vat, NIP)

	def test_import_polski_dostawca(self):
		dostawca = self._import_od_dostawcy("PL").partner_id
		self.assertEqual(dostawca.country_id.code, "PL")
		self.assertEqual(dostawca.vat[-10:], NIP)

	# ------------------------------------------------------------------
	# Ostrzeżenie przy weryfikacji
	# ------------------------------------------------------------------
	def test_weryfikacja_ostrzega_i_nie_blokuje(self):
		faktura = self._faktura(self._partner("de", "3313130851"))
		wynik = faktura.action_validate_template()["params"]
		self.assertEqual(faktura.xsd_validation_state, "valid")
		self.assertEqual(wynik["type"], "warning")
		self.assertIn("PL3313130851", wynik["message"])

	def test_weryfikacja_bez_ostrzezenia(self):
		for kraj, vat in (("de", "PL3313130851"), ("de", "DE136695976"), ("sk", "SK2022000002"), ("pl", "3313130851")):
			with self.subTest(kraj=kraj, vat=vat):
				wynik = self._komunikat(self._partner(kraj, vat))
				self.assertEqual(wynik["type"], "success")
				self.assertNotIn("prefiks", wynik["message"])

	# ------------------------------------------------------------------
	# Biała lista
	# ------------------------------------------------------------------
	def _sprawdz_zakup(self, partner):
		zakup = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": partner.id,
			"invoice_date": "2026-11-02", "invoice_line_ids": [(0, 0, {"name": "Usługa", "quantity": 1, "price_unit": 100.0})]})
		with patch(ZAPYTANIE, return_value=Odpowiedz()) as zapytanie:
			zakup.action_ksef_bl_sprawdz()
		return zakup, zapytanie

	def test_biala_lista_polski_nip_firmy_zagranicznej(self):
		for vat in ("PL3313130851", "3313130851"):
			with self.subTest(vat=vat):
				_zakup, zapytanie = self._sprawdz_zakup(self._partner("de", vat))
				self.assertIn("/nip/3313130851", zapytanie.call_args.args[0])

	def test_biala_lista_numer_zagraniczny_bez_zapytania(self):
		"""SK + 10 cyfr i LU + 8 cyfr (razem 10 znaków) to nie polski NIP - bez zapytania do MF."""
		for kraj, vat in (("sk", "SK2022000002"), ("lu", "LU15027442")):
			with self.subTest(vat=vat):
				zakup, zapytanie = self._sprawdz_zakup(self._partner(kraj, vat))
				zapytanie.assert_not_called()
				self.assertEqual(zakup.ksef_bl_stan, "error")
				self.assertIn(vat, zakup.ksef_bl_ids.komunikat)
