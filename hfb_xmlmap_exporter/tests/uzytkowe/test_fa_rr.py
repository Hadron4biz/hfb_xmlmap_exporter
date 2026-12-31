# -*- coding: utf-8 -*-
"""FA_RR(1) – faktura VAT RR (#49): własny przebieg faktury dostawcy w dzienniku VAT RR.

2.208: formCode sesji KSeF z nagłówka XML faktury w logu (FA(3) bez zmian, FA_RR(1) – FA_RR).
2.209: dziennik VAT RR, rolnik ryczałtowy, podpowiedź dziennika, szablon z dziennika.
2.210: uprawnienie RRInvoicing rolnika (sprawdzenie w KSeF), ostrzeżenia, CredentialsRead przy dzienniku VAT RR.
"""
import datetime
import os
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from ..common import KATALOG_WZORCOW, KsefTestCommon, binarne
from .test_wywolania_http import AtrapaHttp, KsefHttpCommon, Odp

FA3 = {"systemCode": "FA (3)", "schemaVersion": "1-0E", "value": "FA"}
FA_RR = {"systemCode": "FA_RR (1)", "schemaVersion": "1-1E", "value": "FA_RR"}

NAGLOWEK_FA_RR = b"""<?xml version="1.0" encoding="UTF-8"?>
<Faktura xmlns="http://crd.gov.pl/wzor/2026/03/06/14189/">
	<Naglowek>
		<KodFormularza kodSystemowy="FA_RR (1)" wersjaSchemy="1-1E">FA_RR</KodFormularza>
		<WariantFormularza>1</WariantFormularza>
	</Naglowek>
</Faktura>"""


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKodFormularzaSesji(KsefHttpCommon):
	"""formCode w POST /sessions/online z nagłówka XML w logu (2.208)."""

	def _form_code(self, xml_bytes=None):
		vals = {"ksef_access_token": "WAZNY-ACCESS",
			"ksef_access_token_valid_until": fields.Datetime.now() + datetime.timedelta(minutes=30)}
		if xml_bytes is not None:
			vals["file_data"] = binarne(xml_bytes)
		self.log.write(vals)
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/sessions/online")] = [Odp({
			"referenceNumber": "20261230-SO-0000000001-01", "validUntil": "2026-12-30T12:00:00+00:00"})]
		with self._siec(atrapa):
			wynik = self._serwis().open_session()
		self.assertTrue(wynik["success"], wynik)
		return atrapa.wywolania[-1]["json"]["formCode"]

	def test_fa3_z_wzorcowego_xml_bez_zmian(self):
		with open(os.path.join(KATALOG_WZORCOW, "vat_jedna_pozycja.xml"), "rb") as f:
			self.assertEqual(self._form_code(f.read()), FA3)

	def test_fa_rr_z_naglowka(self):
		self.assertEqual(self._form_code(NAGLOWEK_FA_RR), FA_RR)

	def test_log_bez_xml_domyslny(self):
		self.assertEqual(self._form_code(), FA3)

	def test_niepelny_naglowek_domyslny(self):
		bez_wersji = NAGLOWEK_FA_RR.replace(b' wersjaSchemy="1-1E"', b"")
		self.assertEqual(self._form_code(bez_wersji), FA3)

	def test_nieczytelny_xml_domyslny(self):
		self.assertEqual(self._form_code(b"<Faktura><Naglowek>"), FA3)


class DziennikVatRrCommon(KsefTestCommon):
	"""Dziennik VAT RR z szablonem i rolnik ryczałtowy – wspólne dane testów VAT RR."""

	def setUp(self):
		super().setUp()
		self.szablon_rr = self.szablony["VAT"]  # szablon FA_RR(1) – etap 4; tu dowolny szablon XET
		self.dziennik_rr = self.env["account.journal"].create({
			"name": "Faktury VAT RR", "code": "VRR", "type": "purchase", "sequence": 1,
			"ksef_vat_rr": True, "ksef_vat_rr_template_id": self.szablon_rr.id,
		})
		self.rolnik = self.env["res.partner"].create({
			"name": "Gospodarstwo Rolne Testowe", "vat": "PL7777777777", "ksef_rolnik_ryczaltowy": True,
		})

	def _formularz(self, move_type="in_invoice"):
		return Form(self.env["account.move"].with_context(default_move_type=move_type))


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestDziennikVatRr(DziennikVatRrCommon):
	"""Dziennik VAT RR i rolnik ryczałtowy (2.209)."""

	def test_tylko_dziennik_zakupow(self):
		with self.assertRaises(ValidationError):
			self.env["account.journal"].create({
				"name": "Sprzedaż RR", "code": "SRR", "type": "sale", "ksef_vat_rr": True})

	def test_zwykla_faktura_dostawcy_bez_dziennika_vat_rr(self):
		formularz = self._formularz()
		self.assertFalse(formularz.journal_id.ksef_vat_rr)
		formularz.partner_id = self.klient
		self.assertFalse(formularz.journal_id.ksef_vat_rr)
		self.assertFalse(formularz.ksef_vat_rr)

	def test_rolnik_podpowiada_dziennik_vat_rr_i_szablon(self):
		formularz = self._formularz()
		formularz.partner_id = self.rolnik
		self.assertEqual(formularz.journal_id, self.dziennik_rr)
		self.assertTrue(formularz.ksef_vat_rr)
		self.assertEqual(formularz.xml_export_template_id, self.szablon_rr)
		# użytkownik może wrócić do zwykłego dziennika
		formularz.journal_id = self.company_data["default_journal_purchase"]
		self.assertFalse(formularz.ksef_vat_rr)

	def test_rolnik_na_fakturze_sprzedazy_bez_zmian(self):
		formularz = self._formularz("out_invoice")
		dziennik = formularz.journal_id
		formularz.partner_id = self.rolnik
		self.assertEqual(formularz.journal_id, dziennik)

	def test_utworzenie_w_dzienniku_vat_rr(self):
		Move = self.env["account.move"]
		faktura = Move.create({"move_type": "in_invoice", "partner_id": self.rolnik.id,
			"journal_id": self.dziennik_rr.id})
		nota = Move.create({"move_type": "in_refund", "partner_id": self.rolnik.id,
			"journal_id": self.dziennik_rr.id})
		zwykla = Move.create({"move_type": "in_invoice", "partner_id": self.rolnik.id,
			"journal_id": self.company_data["default_journal_purchase"].id})
		self.assertEqual((faktura.ksef_vat_rr, nota.ksef_vat_rr, zwykla.ksef_vat_rr), (True, True, False))
		self.assertEqual(faktura.xml_export_template_id, self.szablon_rr)
		self.assertEqual(nota.xml_export_template_id, self.szablon_rr)
		self.assertFalse(zwykla.xml_export_template_id)

	def test_pola_w_formularzach(self):
		for model, pole in (("account.journal", "ksef_vat_rr"), ("account.journal", "ksef_vat_rr_template_id"),
				("res.partner", "ksef_rolnik_ryczaltowy"), ("account.move", "ksef_vat_rr")):
			with self.subTest(model=model, pole=pole):
				self.assertIn(f'name="{pole}"', self.env[model].get_view(view_type="form")["arch"])


class _OdpUprawnienia:
	def __init__(self, status=200, dane=None):
		self.status_code = status
		self._dane = dane
		self.content = b"{}"
		self.headers = {}
		self.text = ""

	def json(self):
		return self._dane


def _grant(nip, zakres="RRInvoicing"):
	return {"id": "P1", "authorizationScope": zakres, "description": "VAT RR",
		"authorizingEntityIdentifier": {"type": "Nip", "value": nip},
		"authorizedEntityIdentifier": {"type": "Nip", "value": "1234563218"}, "startDate": "2026-04-01T00:00:00Z"}


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestUprawnienieVatRr(DziennikVatRrCommon):
	"""Uprawnienie RRInvoicing rolnika i ostrzeżenia faktury VAT RR (2.210)."""

	def setUp(self):
		super().setUp()
		self.konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF RR", "code": "ksef_rr", "company_id": self.env.company.id,
		})
		self.wywolania = []

	def _sprawdz(self, odpowiedz, rekord=None):
		from ...models.communication_provider_ksef_apiservice import ProviderKsefApiService

		def atrapa(_serwis, method, sciezka, **kw):
			self.wywolania.append((method, sciezka, kw.get("json"), kw.get("bearer")))
			return odpowiedz

		with patch.object(ProviderKsefApiService, "_make_request", autospec=True, side_effect=atrapa), \
				patch.object(ProviderKsefApiService, "zaloguj_certyfikatem", return_value="dostep"), \
				patch.object(ProviderKsefApiService, "zaloguj_tokenem", return_value="dostep"):
			return (rekord or self.rolnik).action_ksef_rr_sprawdz_uprawnienie()

	def _faktura_rr(self):
		return self.env["account.move"].create({"move_type": "in_invoice", "partner_id": self.rolnik.id,
			"journal_id": self.dziennik_rr.id})

	def test_domyslnie_nie_wiadomo(self):
		self.assertEqual(self.rolnik.ksef_rr_uprawnienie, "nieznane")

	def test_nadane(self):
		akcja = self._sprawdz(_OdpUprawnienia(dane={"authorizationGrants": [_grant("7777777777")], "hasMore": False}))
		self.assertEqual(self.rolnik.ksef_rr_uprawnienie, "nadane")
		self.assertTrue(self.rolnik.ksef_rr_uprawnienie_data)
		self.assertEqual(akcja["params"]["type"], "success")
		metoda, sciezka, cialo, bearer = self.wywolania[0]
		self.assertEqual((metoda, sciezka, bearer), ("POST", "/permissions/query/authorizations/grants", "dostep"))
		self.assertEqual(cialo, {"queryType": "Received", "authorizingIdentifier": {"type": "Nip", "value": "7777777777"},
			"permissionTypes": ["RRInvoicing"]})
		self.assertIn("Nadane", " ".join(self.rolnik.message_ids.mapped("body")))

	def test_brak(self):
		odp = _OdpUprawnienia(dane={"authorizationGrants": [_grant("1111111111"), _grant("7777777777", "SelfInvoicing")],
			"hasMore": False})
		self.assertEqual(self._sprawdz(odp)["params"]["type"], "warning")
		self.assertEqual(self.rolnik.ksef_rr_uprawnienie, "brak")

	def test_403_komunikat_credentials_read(self):
		with self.assertRaisesRegex(UserError, "CredentialsRead"):
			self._sprawdz(_OdpUprawnienia(status=403))
		self.assertEqual(self.rolnik.ksef_rr_uprawnienie, "nieznane")

	def test_stan_zalezny_od_firmy(self):
		self.rolnik.ksef_rr_uprawnienie = "nadane"
		inna = self.env["res.company"].create({"name": "Inna firma RR"})
		# Odoo 20: domyślna wartość pola zależnego od firmy nie obowiązuje w innej firmie (puste = nie wiadomo)
		self.assertIn(self.rolnik.with_company(inna).ksef_rr_uprawnienie, (False, "nieznane"))
		self.assertEqual(self.rolnik.ksef_rr_uprawnienie, "nadane")
		# pusty stan na fakturze – ostrzeżenie jak przy „nie wiadomo”
		self.rolnik.ksef_rr_uprawnienie = False
		self.assertIn("Nie wiadomo", "\n".join(self._faktura_rr()._ksef_vat_rr_ostrzezenia()))

	def test_przycisk_na_fakturze(self):
		faktura = self._faktura_rr()
		self._sprawdz(_OdpUprawnienia(dane={"authorizationGrants": [_grant("7777777777")], "hasMore": False}), faktura)
		self.assertEqual(self.rolnik.ksef_rr_uprawnienie, "nadane")

	def test_ostrzezenia_faktury_vat_rr(self):
		faktura = self._faktura_rr()
		self.assertIn("Nie wiadomo", faktura.ksef_vat_rr_ostrzezenie)
		self.rolnik.ksef_rr_uprawnienie = "brak"
		faktura.invalidate_recordset(["ksef_vat_rr_ostrzezenie"])
		self.assertIn("nie wskazał", faktura.ksef_vat_rr_ostrzezenie)
		self.rolnik.ksef_rr_uprawnienie = "nadane"
		faktura.invalidate_recordset(["ksef_vat_rr_ostrzezenie"])
		self.assertFalse(faktura.ksef_vat_rr_ostrzezenie)
		self.rolnik.ksef_rr_uprawnienie = "nieznane"
		self.assertIn("nie wiadomo", " ".join(self._faktura_rr()._ksef_business_warnings()).lower())

	def test_ostrzezenie_rolnik_w_zwyklym_dzienniku_i_nie_rolnik_w_vat_rr(self):
		zwykla = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": self.rolnik.id,
			"journal_id": self.company_data["default_journal_purchase"].id})
		self.assertIn("czy to faktura VAT RR", zwykla.ksef_vat_rr_ostrzezenie)
		nie_rolnik = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": self.klient.id,
			"journal_id": self.dziennik_rr.id})
		self.assertIn("nie jest oznaczony jako rolnik", nie_rolnik.ksef_vat_rr_ostrzezenie)
		zwykly_dostawca = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": self.klient.id,
			"journal_id": self.company_data["default_journal_purchase"].id})
		self.assertFalse(zwykly_dostawca.ksef_vat_rr_ostrzezenie)

	def test_ostrzezenie_zaksiegowana_poza_dziennikiem_vat_rr(self):
		"""2.215: zaksięgowana faktura rolnika albo z szablonem FA_RR poza dziennikiem VAT RR – ostrzeżenie."""
		dziennik = self.company_data["default_journal_purchase"]

		def zaksiegowana(partner, **pola):
			faktura = self.env["account.move"].create(dict({
				"move_type": "in_invoice", "partner_id": partner.id, "journal_id": dziennik.id,
				"invoice_date": "2026-12-30",
				"invoice_line_ids": [(0, 0, {"name": "Ziemniaki", "quantity": 1, "price_unit": 10})],
			}, **pola))
			faktura.action_post()
			return faktura

		self.assertIn("nie jest w dzienniku VAT RR", zaksiegowana(self.rolnik).ksef_vat_rr_ostrzezenie)
		z_szablonem = zaksiegowana(self.klient)
		self.assertFalse(z_szablonem.ksef_vat_rr_ostrzezenie)
		z_szablonem.xml_export_template_id = self.szablon_rr  # szablon dziennika VAT RR
		self.assertIn("nie jest w dzienniku VAT RR", z_szablonem.ksef_vat_rr_ostrzezenie)
		self.assertFalse(z_szablonem.ksef_vat_rr)

	def test_widok_kontrahenta_przycisk_pod_polem(self):
		"""2.215: „Sprawdź w KSeF” jako osobny wiersz pod polem uprawnienia (wąska kolumna „Dane KSeF”)."""
		from lxml import etree
		arch = etree.fromstring(self.env["res.partner"].get_view(
			self.env.ref("base.view_partner_form").id, "form")["arch"])
		przycisk = arch.xpath("//button[@name='action_ksef_rr_sprawdz_uprawnienie']")[0]
		self.assertEqual(przycisk.getparent().tag, "group")
		self.assertEqual(przycisk.get("colspan"), "2")
		self.assertEqual(arch.xpath("//field[@name='ksef_rr_uprawnienie']")[0].getparent().tag, "group")
		pola = self.env["res.partner"]._fields
		self.assertEqual(pola["ksef_address_line"].string, "Adres w KSeF")
		self.assertEqual(pola["ksef_is_foreign"].string, "Podmiot zagraniczny")

	def test_odrzucenie_410_brak_uprawnienia(self):
		"""2.216: KSeF 410 „Nieprawidłowy zakres uprawnień” przy fakturze VAT RR – komunikat RRInvoicing,
		stan uprawnienia rolnika „Brak”."""
		self.rolnik.ksef_rr_uprawnienie = "nadane"
		faktura = self._faktura_rr()
		log = self.env["communication.log"].sudo().create({
			"direction": "export", "provider_id": self.hfb_provider_importu().id,
			"document_model": "account.move", "document_id": faktura.id,
			"ksef_operation": "check_status", "state": "sent",
		})
		opis = log._ksef_opis_odrzucenia(410, "Nieprawidłowy zakres uprawnień",
			["Kontekst nie jest uprawniony do wystawienia faktury w imieniu sprzedawcy"])
		self.assertIn("RRInvoicing", opis)
		self.assertIn("Nieprawidłowy zakres uprawnień (Kontekst nie jest uprawniony", opis)
		self.assertEqual(self.rolnik.ksef_rr_uprawnienie, "brak")

	def test_credentials_read_przy_dzienniku_vat_rr(self):
		self.assertNotIn("CredentialsRead", self.konfiguracja._ksef_token_nadmiarowe())
		self.assertIn("CredentialsManage", self.konfiguracja._ksef_token_nadmiarowe())
		self.assertTrue(self.konfiguracja._ksef_token_uwagi_dodatkowe(["InvoiceWrite", "InvoiceRead"]))
		self.assertFalse(self.konfiguracja._ksef_token_uwagi_dodatkowe(["InvoiceWrite", "CredentialsRead"]))
		self.dziennik_rr.ksef_vat_rr = False
		self.assertIn("CredentialsRead", self.konfiguracja._ksef_token_nadmiarowe())
		self.assertFalse(self.konfiguracja._ksef_token_uwagi_dodatkowe(["InvoiceWrite", "InvoiceRead"]))


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestDaneVatRr(DziennikVatRrCommon):
	"""Dane faktury VAT RR (2.211): podatki zwrotu RR, P_6C, P_4A, kwota słownie, kontrole przed wysyłką."""

	def setUp(self):
		super().setUp()
		self.rolnik.write({
			"street": "Wieś 12", "zip": "00-950", "city": "Kłodzko", "country_id": self.env.ref("base.pl").id,
		})
		self.env.company._ksef_uzupelnij_podatki()
		self.rr7 = self._podatek_rr("7% RR")
		self.produkt_rr = self.env["product.product"].create({
			"name": "Pszenica", "type": "consu", "ksef_rr_klasa": "klasa I",
		})

	def _podatek_rr(self, nazwa):
		return self.env["account.tax"].search([
			("company_id", "=", self.env.company.id), ("type_tax_use", "=", "purchase"), ("name", "=", nazwa)])

	def _faktura_rr(self, **pozycja):
		wartosci = {"product_id": self.produkt_rr.id, "quantity": 10, "price_unit": 100.0,
			"tax_ids": [(6, 0, self.rr7.ids)]}
		wartosci.update(pozycja)
		return self.env["account.move"].create({
			"move_type": "in_invoice", "journal_id": self.dziennik_rr.id, "partner_id": self.rolnik.id,
			"invoice_date": "2026-11-02", "invoice_line_ids": [(0, 0, wartosci)],
		})

	# --- podatki zwrotu RR -------------------------------------------------

	def test_podatki_rr_utworzone_przy_dzienniku_vat_rr(self):
		rr65 = self._podatek_rr("6,5% RR")
		self.assertEqual((len(self.rr7), len(rr65)), (1, 1))
		self.assertEqual((self.rr7.amount, rr65.amount), (7.0, 6.5))
		self.assertTrue(self.rr7.ksef_zwrot_rr and rr65.ksef_zwrot_rr)
		self.assertEqual(self.rr7.type_tax_use, "purchase")
		self.assertTrue(self.rr7.invoice_repartition_line_ids.filtered(lambda r: r.repartition_type == "tax").account_id)

	def test_podatki_rr_drugie_uruchomienie_bez_zmian(self):
		raport = self.env.company._ksef_uzupelnij_podatki()
		self.assertNotIn("VAT RR", raport)
		self.assertEqual(len(self._podatek_rr("7% RR")), 1)

	def test_grupy_podatkow_rr(self):
		"""2.216: podatki RR we własnych grupach („VAT RR 7%”, „VAT RR 6,5%”), nie w grupie 23%;
		istniejący podatek RR w innej grupie – przeniesiony przy uzupełnianiu podatków."""
		rr65 = self._podatek_rr("6,5% RR")
		self.assertEqual(self.rr7.tax_group_id.name, "VAT RR 7%")
		self.assertEqual(rr65.tax_group_id.name, "VAT RR 6,5%")
		wzor = self.env.company._ksef_podatek_planu("vz_kraj_23")
		self.assertNotEqual(self.rr7.tax_group_id, wzor.tax_group_id)
		self.rr7.tax_group_id = wzor.tax_group_id  # stan sprzed 2.216
		raport = self.env.company._ksef_uzupelnij_podatki()
		self.assertEqual(self.rr7.tax_group_id.name, "VAT RR 7%")
		self.assertIn("grupa podatków", raport)

	def test_przyjeta_przez_ksef_uprawnienie_nadane_i_odnosnik(self):
		"""2.216: numer KSeF na fakturze VAT RR – rolnik ma uprawnienie („Nadane”), bez ostrzeżeń o uprawnieniu;
		odnośnik płatności po zatwierdzeniu – numer faktury."""
		self.rolnik.ksef_rr_uprawnienie = "brak"
		faktura = self._faktura_rr()
		faktura.action_post()
		self.assertEqual(faktura.payment_reference, faktura.name)
		self.assertIn("nie wskazał", faktura.ksef_vat_rr_ostrzezenie)
		faktura.ksef_number = "5555555555-20261230-0A1B2C3D4E5F-01"
		self.assertEqual(self.rolnik.ksef_rr_uprawnienie, "nadane")
		self.assertTrue(self.rolnik.ksef_rr_uprawnienie_data)
		self.assertFalse(faktura.ksef_vat_rr_ostrzezenie)
		self.assertEqual(faktura.payment_reference, faktura.name)

	def test_rodzaj_faktury_ukryty_na_fakturze_vat_rr(self):
		from lxml import etree
		arch = etree.fromstring(self.env["account.move"].get_view(
			self.env.ref("account.view_move_form").id, "form")["arch"])
		pole = arch.xpath("//field[@name='ksef_rodzaj_faktury']")[0]
		self.assertIn("ksef_vat_rr", pole.get("invisible"))

	def test_bez_dziennika_vat_rr_bez_podatkow_rr(self):
		self.rr7.unlink()
		self.dziennik_rr.ksef_vat_rr = False
		self.env.company._ksef_uzupelnij_podatki()
		self.assertFalse(self._podatek_rr("7% RR"))

	# --- P_6C, P_4A, słownie -------------------------------------------------

	def test_klasa_z_produktu_i_zmiana_na_pozycji(self):
		faktura = self._faktura_rr()
		linia = faktura.invoice_line_ids
		self.assertEqual(linia.ksef_rr_klasa, "klasa I")
		linia.ksef_rr_klasa = "klasa II"
		self.assertEqual(linia.ksef_rr_klasa, "klasa II")
		self.assertEqual(self.produkt_rr.ksef_rr_klasa, "klasa I")

	def test_data_nabycia_nieobowiazkowa(self):
		faktura = self._faktura_rr()
		self.assertFalse(faktura.ksef_rr_data_nabycia)
		self.assertEqual(faktura._ksef_vat_rr_bledy(), [])
		faktura.ksef_rr_data_nabycia = "2026-10-30"
		self.assertEqual(faktura.ksef_rr_data_nabycia, fields.Date.to_date("2026-10-30"))

	def test_daty_nabycia_wspolna_i_rozne(self):
		faktura = self._faktura_rr()
		faktura.invoice_line_ids = [(0, 0, {"product_id": self.produkt_rr.id, "quantity": 3, "price_unit": 200.0,
			"tax_ids": [(6, 0, self.rr7.ids)]})]
		l1, l2 = faktura._ksef_rr_pozycje()
		d10, d11 = fields.Date.to_date("2026-04-10"), fields.Date.to_date("2026-04-11")
		# bez dat – bez P_4A i P_4AA
		self.assertEqual(faktura._ksef_rr_daty_nabycia(), (False, {}))
		# data w nagłówku – P_4A
		faktura.ksef_rr_data_nabycia = d10
		self.assertEqual(faktura._ksef_rr_daty_nabycia(), (d10, {}))
		# ta sama data na pozycjach – nadal P_4A
		l1.ksef_rr_data_nabycia = d10
		self.assertEqual(faktura._ksef_rr_daty_nabycia(), (d10, {}))
		# różne daty – P_4AA, pozycja bez daty z nagłówka (jak przykład 8 broszury FA_RR(1))
		l2.ksef_rr_data_nabycia = d11
		self.assertEqual(faktura._ksef_rr_daty_nabycia(), (False, {l1: d10, l2: d11}))
		l1.ksef_rr_data_nabycia = False
		self.assertEqual(faktura._ksef_rr_daty_nabycia(), (False, {l1: d10, l2: d11}))
		self.assertEqual(faktura._ksef_vat_rr_bledy(), [])
		# różne daty, pozycja bez daty i nagłówek pusty – błąd
		faktura.ksef_rr_data_nabycia = False
		self.assertIn("P_4AA", " ".join(faktura._ksef_vat_rr_bledy()))

	def test_kwota_slownie(self):
		from ...models.ksef_vat_rr import kwota_slownie
		self.assertEqual(kwota_slownie(1234.56), "tysiąc dwieście trzydzieści cztery zł 56/100")
		self.assertEqual(kwota_slownie(1070.0), "tysiąc siedemdziesiąt zł 00/100")
		self.assertEqual(kwota_slownie(0.05), "zero zł 05/100")
		self.assertEqual(kwota_slownie(-107.0), "minus sto siedem zł 00/100")
		self.assertEqual(kwota_slownie(250.1, "EUR"), "dwieście pięćdziesiąt EUR 10/100")
		faktura = self._faktura_rr()
		self.assertEqual(faktura.amount_total, 1070.0)
		self.assertEqual(faktura._ksef_rr_kwota_slownie(), "tysiąc siedemdziesiąt zł 00/100")

	# --- kontrole -------------------------------------------------------------

	def test_poprawna_faktura_bez_bledow(self):
		faktura = self._faktura_rr()
		self.assertEqual(faktura._ksef_vat_rr_bledy(), [])
		self.assertEqual(faktura.amount_tax, 70.0)

	def test_bledy_rolnika(self):
		self.rolnik.write({"vat": False, "street": False, "city": False, "zip": False})
		bledy = " ".join(self._faktura_rr()._ksef_vat_rr_bledy())
		self.assertIn("10-cyfrowego NIP", bledy)
		self.assertIn("adresu", bledy)

	def test_firma_nie_jest_rolnikiem(self):
		self.rolnik.vat = self.env.company.vat
		self.assertIn("ten sam NIP", " ".join(self._faktura_rr()._ksef_vat_rr_bledy()))

	def test_dziennik_bez_szablonu(self):
		faktura = self._faktura_rr()
		self.dziennik_rr.ksef_vat_rr_template_id = False
		self.assertIn("szablonu FA_RR", " ".join(faktura._ksef_vat_rr_bledy()))

	def test_pozycja_bez_podatku_rr_i_klasy(self):
		faktura = self._faktura_rr(tax_ids=[(6, 0, self.company_data["default_tax_purchase"].ids)])
		faktura.invoice_line_ids.ksef_rr_klasa = False
		bledy = " ".join(faktura._ksef_vat_rr_bledy())
		self.assertIn("podatek zryczałtowanego zwrotu", bledy)
		self.assertIn("P_6C", bledy)

	def test_waluta_obca_wymaga_kursu(self):
		eur = self.env.ref("base.EUR")
		eur.active = True
		self.env["res.currency.rate"].create({"name": "2026-10-30", "rate": 0.23, "currency_id": eur.id,
			"company_id": self.env.company.id})
		faktura = self._faktura_rr()
		faktura.currency_id = eur
		self.assertTrue(faktura.invoice_currency_rate)
		self.assertEqual(faktura._ksef_vat_rr_bledy(), [])
		with patch.object(type(faktura), "invoice_currency_rate", 0.0):
			self.assertIn("brak kursu", " ".join(faktura._ksef_vat_rr_bledy()))

	def test_bledy_w_kontroli_biznesowej(self):
		self.rolnik.vat = False
		faktura = self._faktura_rr()
		self.assertIn("10-cyfrowego NIP", " ".join(faktura._ksef_business_errors()))

	def test_zwykla_faktura_dostawcy_bez_kontroli_rr(self):
		faktura = self.env["account.move"].create({
			"move_type": "in_invoice", "partner_id": self.klient.id, "invoice_date": "2026-11-02",
			"invoice_line_ids": [(0, 0, {"name": "x", "quantity": 1, "price_unit": 10})],
		})
		self.assertFalse(faktura.ksef_vat_rr)
		self.assertEqual(faktura._ksef_vat_rr_bledy(), [])

	def test_pola_w_widokach(self):
		def arch(model, ref):
			return self.env[model].get_view(self.env.ref(ref).id, "form")["arch"]
		self.assertIn("ksef_rr_klasa", arch("product.template", "product.product_template_form_view"))
		self.assertIn("ksef_zwrot_rr", arch("account.tax", "account.view_tax_form"))
		faktura = arch("account.move", "account.view_move_form")
		self.assertIn("ksef_rr_data_nabycia", faktura)
		self.assertIn("ksef_rr_klasa", faktura)
		self.assertEqual(faktura.count("ksef_rr_data_nabycia"), 2)  # nagłówek (P_4A) i pozycja (P_4AA)
