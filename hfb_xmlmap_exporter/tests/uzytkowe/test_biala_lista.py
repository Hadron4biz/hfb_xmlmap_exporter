from unittest.mock import patch

import requests

from odoo.tests import tagged

from ..common import KsefTestCommon

ZAPYTANIE = "odoo.addons.hfb_xmlmap_exporter.models.ksef_biala_lista.requests.get"
RACHUNEK = "61109010140000071219812874"


class Odpowiedz:
	def __init__(self, status_code, dane):
		self.status_code = status_code
		self.dane = dane
		self.text = str(dane)

	def json(self):
		return self.dane


def tak(*a, **k):
	return Odpowiedz(200, {"result": {"accountAssigned": "TAK", "requestDateTime": "02-11-2026 10:00:00", "requestId": "abc-123"}})


def nie(*a, **k):
	return Odpowiedz(200, {"result": {"accountAssigned": "NIE", "requestDateTime": "02-11-2026 10:00:00", "requestId": "abc-456"}})


def blad_mf(*a, **k):
	return Odpowiedz(400, {"code": "WL-113", "message": "Pole 'NIP' ma nieprawidłową długość."})


def brak_sieci(*a, **k):
	raise requests.ConnectionError("brak sieci")


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestBialaLista(KsefTestCommon):
	"""Biała lista VAT (API MF, odpowiedzi podstawione - bez sieci) i ostrzeżenia MPP (2.62)."""

	def _rachunek(self, partner, numer="PL61 1090 1014 0000 0712 1981 2874"):
		pola = self.env["res.partner.bank"]._fields
		pole = "account_number" if "account_number" in pola else "acc_number"
		istniejacy = self.env["res.partner.bank"].sudo().search([("partner_id", "=", partner.id), (pole, "=", numer)], limit=1)
		if istniejacy:
			return istniejacy
		wartosci = {"partner_id": partner.id, "account_number" if "account_number" in pola else "acc_number": numer}
		if "allow_out_payment" in pola:
			wartosci["allow_out_payment"] = True
		return self.env["res.partner.bank"].sudo().create(wartosci)

	def _sprzedaz(self, kwota=100.0, zatwierdz=True):
		faktura = self.hfb_faktura(pozycje=((1, kwota),), zatwierdz=False)
		faktura.partner_bank_id = self._rachunek(self.env.company.partner_id)
		if zatwierdz:
			faktura.action_post()
		return faktura

	def test_sprawdzenie_tak(self):
		faktura = self._sprzedaz()
		with patch(ZAPYTANIE, side_effect=tak) as zap:
			faktura.action_ksef_bl_sprawdz()
		self.assertEqual(faktura.ksef_bl_stan, "correct")
		spr = faktura.ksef_bl_ids
		self.assertEqual((spr.request_id, spr.rachunek, spr.nip), ("abc-123", RACHUNEK, "1234563218"))
		self.assertIn("/api/check/nip/1234563218/bank-account/%s" % RACHUNEK, zap.call_args.args[0])
		self.assertEqual(zap.call_args.kwargs["params"], {"date": "2026-11-02"})
		self.assertTrue(zap.call_args.kwargs["timeout"])

	def test_sprawdzenie_nie_blad_brak_sieci(self):
		faktura = self._sprzedaz()
		for odp, stan in ((nie, "incorrect"), (blad_mf, "error"), (brak_sieci, "error")):
			with patch(ZAPYTANIE, side_effect=odp):
				faktura.action_ksef_bl_sprawdz()
			self.assertEqual(faktura.ksef_bl_stan, stan, odp.__name__)
		self.assertTrue(any("WL-113" in (k or "") for k in faktura.ksef_bl_ids.mapped("komunikat")))
		self.assertEqual(len(faktura.ksef_bl_ids), 3)

	def test_rachunek_zagraniczny_bez_zapytania(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_bank_id = self._rachunek(self.env.company.partner_id, "DE89370400440532013000")
		with patch(ZAPYTANIE, side_effect=tak) as zap:
			faktura.action_ksef_bl_sprawdz()
		zap.assert_not_called()
		self.assertEqual(faktura.ksef_bl_stan, "error")

	def test_zmiana_rachunku_zeruje_stan(self):
		faktura = self._sprzedaz(zatwierdz=False)
		with patch(ZAPYTANIE, side_effect=tak):
			faktura.action_ksef_bl_sprawdz()
		self.assertEqual(faktura.ksef_bl_stan, "correct")
		faktura.partner_bank_id = self._rachunek(self.env.company.partner_id, "PL10105000997603123456789123")
		self.assertEqual(faktura.ksef_bl_stan, "brak")

	def test_automatycznie_przy_zatwierdzeniu_wg_przelacznika(self):
		with patch(ZAPYTANIE, side_effect=tak) as zap:
			self._sprzedaz()
			zap.assert_not_called()
			self.env.company.ksef_bl_auto_sprzedaz = True
			faktura = self._sprzedaz()
		self.assertEqual(faktura.ksef_bl_stan, "correct")
		self.assertEqual(zap.call_count, 1)

	def test_automatycznie_brak_sieci_nie_blokuje(self):
		self.env.company.ksef_bl_auto_sprzedaz = True
		with patch(ZAPYTANIE, side_effect=brak_sieci):
			faktura = self._sprzedaz()
		self.assertEqual(faktura.state, "posted")
		self.assertEqual(faktura.ksef_bl_stan, "error")

	def test_ostrzezenie_progu(self):
		self.env.company.ksef_bl_prog = 1000.0
		mala = self._sprzedaz(kwota=100.0)
		duza = self._sprzedaz(kwota=1000.0)
		self.assertFalse(mala.ksef_bl_ostrzezenie)
		self.assertIn("1000.00", duza.ksef_bl_ostrzezenie)
		with patch(ZAPYTANIE, side_effect=tak):
			duza.action_ksef_bl_sprawdz()
		self.assertFalse(duza.ksef_bl_ostrzezenie)
		self.env.company.ksef_bl_prog = 0.0
		duza.invalidate_recordset(["ksef_bl_ostrzezenie"])
		self.assertFalse(self._sprzedaz(kwota=5000.0).ksef_bl_ostrzezenie)

	def test_ostrzezenie_mpp(self):
		self.env.company.ksef_mpp_prog = 1000.0
		faktura = self.hfb_faktura(pozycje=((1, 1000.0),), zatwierdz=False)
		self.assertFalse(faktura.ksef_mpp_ostrzezenie)
		faktura.invoice_line_ids.ksef_p_12_zal_15 = True
		self.assertTrue(faktura.ksef_mpp_zal15)
		self.assertIn("P_18A", faktura.ksef_mpp_ostrzezenie)
		faktura.ksef_p18a = "1"
		self.assertFalse(faktura.ksef_mpp_ostrzezenie)

	def test_import_z_ksef_przypisuje_rachunek_i_sprawdza(self):
		sprzedaz = self._sprzedaz()
		xml = self.hfb_xml(sprzedaz)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		self.env.company.ksef_bl_auto_zakup = True
		with patch(ZAPYTANIE, side_effect=tak) as zap:
			zakup = self.hfb_importuj(xml, provider)
		self.assertEqual(zakup.move_type, "in_invoice")
		pole = "account_number" if "account_number" in self.env["res.partner.bank"]._fields else "acc_number"
		self.assertEqual(zakup.partner_bank_id[pole].replace(" ", "").replace("PL", ""), RACHUNEK)
		self.assertEqual(zakup.partner_bank_id.partner_id, zakup.commercial_partner_id)
		self.assertEqual(zakup.ksef_bl_stan, "correct")
		self.assertEqual(zap.call_count, 1)

	def test_ostrzezenie_przy_platnosci(self):
		self.env.company.ksef_bl_prog = 100.0
		dostawca = self.env["res.partner"].create({"name": "Dostawca BL", "vat": "PL5260250274"})
		zakup = self.env["account.move"].create({
			"move_type": "in_invoice", "partner_id": dostawca.id, "invoice_date": "2026-11-02",
			"partner_bank_id": self._rachunek(dostawca).id,
			"invoice_line_ids": [(0, 0, {"name": "Usługa", "quantity": 1, "price_unit": 500.0})],
		})
		zakup.action_post()
		kreator = self.env["account.payment.register"].with_context(
			active_model="account.move", active_ids=zakup.ids).create({})
		self.assertIn("biał", kreator.ksef_ostrzezenia)
		with patch(ZAPYTANIE, side_effect=tak):
			zakup.action_ksef_bl_sprawdz()
		kreator = self.env["account.payment.register"].with_context(
			active_model="account.move", active_ids=zakup.ids).create({})
		self.assertFalse(kreator.ksef_ostrzezenia)

	def test_rejestr_tylko_do_odczytu(self):
		faktura = self._sprzedaz()
		with patch(ZAPYTANIE, side_effect=tak):
			faktura.action_ksef_bl_sprawdz()
		ksiegowy = self.env["res.users"].create({
			"name": "Fakturzysta BL", "login": "fakturzysta_bl",
			"group_ids" if "group_ids" in self.env["res.users"]._fields else "groups_id":
				[(6, 0, [self.env.ref("account.group_account_invoice").id])],
		})
		spr = faktura.ksef_bl_ids.with_user(ksiegowy)
		self.assertEqual(spr.request_id, "abc-123")
		from odoo.exceptions import AccessError
		for operacja in ("write", "unlink", "create"):
			with self.assertRaises(AccessError, msg=operacja):
				spr.check_access(operacja) if hasattr(spr, "check_access") else spr.check_access_rights(operacja)

	def test_przycisk_zawsze_widoczny(self):
		"""2.63: przycisk widoczny także bez rachunku."""
		from lxml import etree
		arch = etree.fromstring(self.env["account.move"].get_view(self.env.ref("account.view_move_form").id, "form")["arch"])
		przycisk = arch.xpath("//button[@name='action_ksef_bl_sprawdz']")[0]
		self.assertNotIn("partner_bank_id", przycisk.get("invisible"))

	def _bez_rachunku(self, kwota=100.0):
		faktura = self.hfb_faktura(pozycje=((1, kwota),), zatwierdz=False)
		faktura.partner_bank_id = False
		return faktura

	def test_sam_nip_bez_rachunku(self):
		"""2.64: faktura bez rachunku - sprawdzenie samego NIP (status VAT)."""
		for status_vat, stan in (("Czynny", "correct"), ("Zwolniony", "incorrect")):
			faktura = self._bez_rachunku()
			odp = lambda *a, **k: Odpowiedz(200, {"result": {"subject": {"nip": "1234563218", "statusVat": status_vat},
				"requestDateTime": "02-11-2026 10:00:00", "requestId": "nip-1"}})
			with patch(ZAPYTANIE, side_effect=odp) as zap:
				faktura.action_ksef_bl_sprawdz()
			self.assertIn("/api/search/nip/1234563218", zap.call_args.args[0])
			self.assertEqual(zap.call_args.kwargs["params"], {"date": "2026-11-02"})
			spr = faktura.ksef_bl_ids
			self.assertEqual((spr.status, spr.status_vat, spr.rachunek, spr.request_id), (stan, status_vat, "", "nip-1"))
			self.assertEqual(faktura.ksef_bl_stan, stan)

	def test_sam_nip_brak_w_wykazie(self):
		faktura = self._bez_rachunku()
		with patch(ZAPYTANIE, side_effect=lambda *a, **k: Odpowiedz(200, {"result": {"subject": None, "requestId": "nip-2"}})):
			faktura.action_ksef_bl_sprawdz()
		self.assertEqual(faktura.ksef_bl_stan, "incorrect")
		self.assertIn("nie ma w wykazie", faktura.ksef_bl_ids.komunikat)

	def test_bez_rachunku_ostrzezenie_mimo_czynnego_nip(self):
		self.env.company.ksef_bl_prog = 50.0
		faktura = self._bez_rachunku()
		odp = lambda *a, **k: Odpowiedz(200, {"result": {"subject": {"statusVat": "Czynny"}, "requestId": "nip-3"}})
		with patch(ZAPYTANIE, side_effect=odp):
			faktura.action_ksef_bl_sprawdz()
		self.assertIn("nie ma rachunku", faktura.ksef_bl_ostrzezenie)

	def test_mpp_z_produktu_z_sugestiami(self):
		"""2.64: znacznik zał. 15 na produkcie; ostrzeżenie z sugestią czynności."""
		self.env.company.ksef_mpp_prog = 1000.0
		self.produkt.product_tmpl_id.ksef_zal_15 = True
		faktura = self.hfb_faktura(pozycje=((1, 1000.0),), zatwierdz=False)
		self.assertTrue(faktura.ksef_mpp_zal15)
		self.assertIn("zakładce KSeF", faktura.ksef_mpp_ostrzezenie)
		self.assertIn("Zaznacz „Zał. 15 (MPP)”", faktura.ksef_mpp_ostrzezenie)
		faktura.invoice_line_ids.ksef_p_12_zal_15 = True
		self.assertNotIn("Zaznacz", faktura.ksef_mpp_ostrzezenie)
		faktura.ksef_p18a = "1"
		self.assertFalse(faktura.ksef_mpp_ostrzezenie)

	def test_produkt_ma_pole_zal15(self):
		from lxml import etree
		arch = etree.fromstring(self.env["product.template"].get_view(view_type="form")["arch"])
		self.assertTrue(arch.xpath("//field[@name='ksef_zal_15']"))
