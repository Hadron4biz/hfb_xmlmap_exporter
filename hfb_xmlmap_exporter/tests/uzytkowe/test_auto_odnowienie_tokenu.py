"""
Automatyczne odnowienie tokenu KSeF (#30, etap C, 2.92): harmonogram „ważność tokenu KSeF” generuje nowy token
(POST /tokens/rev2, te same uprawnienia, ważność z konfiguracji), gdy włączone „Odnawiaj automatycznie” i do końca
ważności zostało najwyżej N dni; zadanie „Zatwierdź nowy token KSeF”; po zatwierdzeniu – podmiana i unieważnienie
poprzedniego; niezatwierdzony w 24 h – kolejna próba, najwyżej 3. W czasie zatwierdzania zadanie „Token KSeF wygasa”
wstrzymane (2.93). Atrapa API KSeF z kilkoma tokenami; wartości testowe.
"""
import datetime
from contextlib import contextmanager
from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .test_odnowienie_tokenu import REF_NOWY, TOKEN_NOWY, AtrapaTokeny, siec_tokeny
from .test_token_ksef import REF_TOKENU, TOKEN, TestUwierzytelnianieTokenem

ZATWIERDZ = "Zatwierdź nowy token KSeF"
START = datetime.datetime(2027, 2, 20, 8, 0)		# token ważny do 2027-03-13 – 21 dni


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestAutoOdnowienieTokenu(TestUwierzytelnianieTokenem):
	"""#30, etap C: automatyczne odnowienie z harmonogramu (decyzje: rev2 z zatwierdzeniem, pole w konfiguracji
	domyślnie wyłączone, najwyżej 3 próby)."""

	def setUp(self):
		super().setUp()
		self.atrapa = AtrapaTokeny()
		self.atrapa.bez_starego = True		# ścieżka z zatwierdzaniem – po wycofaniu POST /tokens (2.100)
		with siec_tokeny(self.atrapa):
			self.konfiguracja.action_ksef_token_sprawdz()

	@contextmanager
	def _czas(self, kiedy):
		with patch("odoo.fields.Datetime.now", return_value=kiedy):
			yield

	def _harmonogram(self, kiedy=START):
		with self._czas(kiedy), siec_tokeny(self.atrapa):
			self.env["communication.provider.ksef"].cron_ksef_token_waznosc()
		self.konfiguracja.invalidate_recordset()

	def _wlacz(self, **pola):
		self.konfiguracja.write(dict({"ksef_token_auto": True}, **pola))

	def _generowania(self):
		return [w for w in self.atrapa.wywolania if w[0] == "POST" and (w[1] == "/tokens/rev2"
			or w[1] == "/tokens" and not self.atrapa.bez_starego)]		# bez odrzuconych próśb do POST /tokens

	def _zadania(self, tytul=ZATWIERDZ):
		return self.konfiguracja.activity_ids.filtered(lambda a: a.summary == tytul)

	def test_domyslnie_wylaczone(self):
		k = self.konfiguracja
		self.assertEqual((k.ksef_token_auto, k.ksef_token_auto_dni, k.ksef_token_auto_waznosc), (False, 30, 90))
		self._harmonogram()
		self.assertFalse(self._generowania())

	def test_za_wczesnie_bez_odnowienia(self):
		self._wlacz()
		self._harmonogram(datetime.datetime(2026, 12, 16, 8, 0))		# 87 dni do końca
		self.assertFalse(self._generowania())

	def test_generuje_token_i_zadanie_zatwierdzenia(self):
		self._wlacz(ksef_token_auto_waznosc=120)
		self._harmonogram()
		zadanie = self._generowania()
		self.assertEqual(len(zadanie), 1)
		self.assertEqual(zadanie[0][1], "/tokens/rev2")
		self.assertEqual(zadanie[0][2]["validTo"], "2027-06-20T08:00:00.000Z")		# START + 120 dni
		self.assertEqual(zadanie[0][2]["permissions"], ["InvoiceWrite", "InvoiceRead"])
		self.assertIn("automatyczne odnowienie 2027-02-20", zadanie[0][2]["description"])
		k = self.konfiguracja
		self.assertEqual((k.ksef_token_nowy_ref, k.ksef_token_auto_proby), (REF_NOWY, 1))
		self.assertEqual(k.sudo().ksef_token, TOKEN)
		self.assertEqual(len(self._zadania()), 1)
		self.assertEqual(self._zadania().date_deadline, datetime.date(2027, 2, 21))
		self.assertNotIn("1" * 64, self._zadania().note)		# sekret nowego tokenu poza zadaniem

	def test_zadanie_wygasa_wstrzymane_w_czasie_zatwierdzania(self):
		self._harmonogram()		# automat wyłączony – zadanie „Token KSeF wygasa”
		self.assertEqual(len(self._zadania("Token KSeF wygasa")), 1)
		self._wlacz()
		self._harmonogram()
		self.assertFalse(self._zadania("Token KSeF wygasa"))		# wstrzymane – nowy token czeka
		self.assertEqual(len(self._zadania()), 1)
		self._harmonogram(START + datetime.timedelta(days=1))		# nadal czeka
		self.assertFalse(self._zadania("Token KSeF wygasa"))
		self.assertIn("czeka na zatwierdzenie", " ".join(self.konfiguracja.message_ids.mapped("body")))

	def test_zadanie_wygasa_wstrzymane_przy_recznym_odnowieniu(self):
		kreator = self.env["ksef.token.odnow.wizard"].create({"konfiguracja_id": self.konfiguracja.id, "dni": 90,
			"opis": "Odoo – test odnowienia"})
		with self._czas(START), siec_tokeny(self.atrapa):
			kreator.action_odnow()
		self._harmonogram()
		self.assertFalse(self._zadania("Token KSeF wygasa"))

	def test_token_niewazny_zadanie_bez_wstrzymania(self):
		self._wlacz()
		self._harmonogram()
		self.konfiguracja.ksef_token_waznosc_do = START - datetime.timedelta(days=1)		# token już nieważny
		self._harmonogram()
		self.assertEqual(len(self._zadania("Token KSeF nieważny")), 1)

	def test_zatwierdzony_podmiana_i_zamkniecie_zadania(self):
		self._wlacz()
		self._harmonogram()
		self.atrapa.zatwierdz()
		self._harmonogram(START + datetime.timedelta(days=1))
		k = self.konfiguracja
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertEqual((k.ksef_token_ref, k.ksef_token_auto_proby), (REF_NOWY, 0))
		self.assertEqual(self.atrapa.tokeny[REF_TOKENU]["status"], "Revoked")
		self.assertFalse(self._zadania())
		self.assertEqual(len(self._generowania()), 1)		# nowy token nie kwalifikuje się do odnowienia

	def test_niezatwierdzony_ponowienie_do_trzech_prob(self):
		self._wlacz()
		for dzien in range(0, 9):
			self._harmonogram(START + datetime.timedelta(days=dzien))
		k = self.konfiguracja
		self.assertEqual(len(self._generowania()), 3)
		self.assertEqual(k.ksef_token_auto_proby, 3)
		self.assertFalse(k.ksef_token_nowy_ref)
		self.assertEqual(k.sudo().ksef_token, TOKEN)		# bieżący działa dalej
		self.assertFalse(self._zadania())
		wygasa = self._zadania("Token KSeF wygasa")
		self.assertEqual(len(wygasa), 1)
		self.assertIn("3 próby", wygasa.note)

	def test_bez_rev2_pelny_automat(self):
		self.atrapa.bez_rev2, self.atrapa.bez_starego = True, False
		self._wlacz()
		self._harmonogram()
		k = self.konfiguracja
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertEqual(self.atrapa.tokeny[REF_TOKENU]["status"], "Revoked")
		self.assertFalse(self._zadania())

	def test_token_nieaktywny_pominiety(self):
		self._wlacz()
		self.konfiguracja.ksef_token_status = "Revoked"
		self._harmonogram()
		self.assertFalse(self._generowania())

	def test_blad_logowania_wpis_i_proba(self):
		self._wlacz()
		self.atrapa.tokeny[REF_TOKENU]["status"] = "Revoked"		# w KSeF już nieaktywny, w Odoo jeszcze nie
		self._harmonogram()
		k = self.konfiguracja
		self.assertEqual(k.ksef_token_auto_proby, 1)
		self.assertFalse(k.ksef_token_nowy_ref)
		self.assertIn("nie powiodło się", " ".join(k.message_ids.mapped("body")))

	def test_walidacja_ustawien(self):
		with self.assertRaises(ValidationError):
			self._wlacz(ksef_token_auto_waznosc=400)
		with self.assertRaises(ValidationError):
			self._wlacz(ksef_token_auto_dni=90, ksef_token_auto_waznosc=90)

	def test_nowy_token_recznie_zeruje_proby(self):
		self.konfiguracja.sudo().write({"ksef_token_auto_proby": 3})
		self.konfiguracja.sudo().write({"ksef_token": TOKEN_NOWY})
		self.assertEqual(self.konfiguracja.ksef_token_auto_proby, 0)


for _nazwa in dir(TestUwierzytelnianieTokenem):		# testy klasy bazowej sprawdzane tam
	if _nazwa.startswith("test_") and callable(getattr(TestUwierzytelnianieTokenem, _nazwa)):
		setattr(TestAutoOdnowienieTokenu, _nazwa, None)
