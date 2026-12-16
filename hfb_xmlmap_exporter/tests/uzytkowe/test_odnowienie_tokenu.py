"""
Odnowienie tokenu KSeF (#30, etap B, 2.91): „Odnów token” → POST /tokens/rev2 z tymi samymi uprawnieniami
i wybraną ważnością; nowy token czeka (AwaitingApproval – zatwierdzenie w Aplikacji Podatnika w 24 h);
„Sprawdź nowy token” – po pierwszym udanym logowaniu nowy token w konfiguracji, poprzedni unieważniony
(DELETE /tokens/{ref} w sesji zalogowanej poprzednim – token bez CredentialsManage unieważnia tylko siebie).
Atrapa API KSeF z kilkoma tokenami; wartości testowe.
"""
import base64
import datetime
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import urlparse

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_token_ksef import (API, NIP, REF_TOKENU, TOKEN, TIMESTAMP_MS, AtrapaKsef, Odpowiedz,
	TestUwierzytelnianieTokenem)

REF_NOWY = "20261216-EC-1111111111-1111111111-11"
TOKEN_NOWY = REF_NOWY + "|nip-" + NIP + "|exp-20270316|" + "1" * 64


class AtrapaTokeny(AtrapaKsef):
	"""API KSeF z wieloma tokenami: logowanie tylko aktywnym, generowanie, odczyt, unieważnienie siebie."""

	def __init__(self, uprawnienia=("InvoiceWrite", "InvoiceRead"), bez_rev2=False):
		super().__init__(uprawnienia)
		self.tokeny = {REF_TOKENU: {"token": TOKEN, "status": "Active", "validTo": "2027-03-13T20:48:04+00:00"}}
		self.bez_rev2 = bez_rev2
		self.blad_uniewaznienia = False
		self.zalogowany = None

	def zatwierdz(self, ref=REF_NOWY):
		self.tokeny[ref]["status"] = "Active"

	def zadanie(self, metoda, url, json=None, headers=None):
		sciezka = self._sciezka(url)
		self.wywolania.append((metoda, sciezka, json))
		bearer = (headers or {}).get("Authorization", "")
		if metoda == "POST" and sciezka == "/auth/ksef-token":
			jawny = self.klucz_mf.decrypt(base64.b64decode(json["encryptedToken"]), padding.OAEP(
				mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)).decode()
			token = jawny.rsplit("|", 1)[0]
			ref = next((r for r, t in self.tokeny.items() if t["token"] == token), None)
			if not ref or self.tokeny[ref]["status"] != "Active" or not jawny.endswith(str(TIMESTAMP_MS)):
				return Odpowiedz({"exception": "token nieaktywny"}, 450)
			self.zalogowany = ref
			return Odpowiedz({"referenceNumber": "REF-AUTH", "authenticationToken": {"token": "AUTH-TMP"}}, 202)
		if metoda == "POST" and sciezka == "/auth/token/redeem":
			return Odpowiedz({"accessToken": {"token": "ACCESS-" + self.zalogowany, "validUntil": "2099-01-01T10:00:00Z"},
				"refreshToken": {"token": "REFRESH", "validUntil": "2099-01-08T10:00:00Z"}})
		if metoda == "POST" and sciezka in ("/tokens/rev2", "/tokens"):
			if sciezka == "/tokens/rev2" and self.bez_rev2:
				return Odpowiedz({}, 404)
			assert bearer.startswith("Bearer ACCESS-")
			self.tokeny[REF_NOWY] = {"token": TOKEN_NOWY, "validTo": json.get("validTo"),
				"status": "AwaitingApproval" if sciezka == "/tokens/rev2" else "Active"}
			return Odpowiedz({"referenceNumber": REF_NOWY, "token": TOKEN_NOWY}, 202)
		if metoda == "GET" and sciezka.startswith("/tokens/rev2/"):
			ref = sciezka.rsplit("/", 1)[1]
			assert bearer == "Bearer ACCESS-" + ref, (bearer, ref)		# token czyta siebie
			t = self.tokeny[ref]
			return Odpowiedz({"referenceNumber": ref, "description": "Token testowy",
				"status": {"code": t["status"], "rawCode": t["status"], "displayName": t["status"]},
				"requestedPermissions": [{"code": k, "rawCode": k, "displayName": k} for k in self.uprawnienia],
				"validFrom": "2026-12-16T08:00:00+00:00", "validTo": t["validTo"]})
		if metoda == "DELETE" and sciezka.startswith("/tokens/"):
			ref = sciezka.rsplit("/", 1)[1]
			if self.blad_uniewaznienia:
				return Odpowiedz({"exception": "błąd"}, 500)
			assert bearer == "Bearer ACCESS-" + ref, (bearer, ref)		# bez CredentialsManage – tylko siebie
			self.tokeny[ref]["status"] = "Revoked"
			return Odpowiedz({}, 204)
		if metoda == "POST":
			return self.post(url, data=None, json=json, headers=headers)
		return self.get(url, headers=headers)


@contextmanager
def siec_tokeny(atrapa):
	def zadanie(_sesja, method, url, **kw):
		return atrapa.zadanie(method.upper(), url, json=kw.get("json"), headers=kw.get("headers"))
	with patch("requests.sessions.Session.request", new=zadanie), \
		patch("odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef_apiservice.time.sleep"):
		yield


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestOdnowienieTokenu(TestUwierzytelnianieTokenem):

	def setUp(self):
		super().setUp()
		self.atrapa = AtrapaTokeny()
		with siec_tokeny(self.atrapa):
			self.konfiguracja.action_ksef_token_sprawdz()

	def _odnow(self, dni=90):
		kreator = self.env["ksef.token.odnow.wizard"].create({"konfiguracja_id": self.konfiguracja.id, "dni": dni,
			"opis": "Odoo – test odnowienia"})
		with siec_tokeny(self.atrapa):
			return kreator.action_odnow()

	def _sprawdz(self):
		with siec_tokeny(self.atrapa):
			return self.konfiguracja._ksef_token_nowy_sprawdz()

	def _wpisy(self):
		return " ".join(self.konfiguracja.message_ids.mapped("body"))

	def test_odnowienie_te_same_uprawnienia_i_waznosc(self):
		with patch("odoo.fields.Datetime.now", return_value=datetime.datetime(2026, 12, 16, 8, 0)):
			self._odnow(dni=180)
		zadanie = [w for w in self.atrapa.wywolania if w[:2] == ("POST", "/tokens/rev2")][0][2]
		self.assertEqual(zadanie["permissions"], ["InvoiceWrite", "InvoiceRead"])
		self.assertEqual(zadanie["validTo"], "2027-06-14T08:00:00.000Z")
		self.assertEqual(zadanie["description"], "Odoo – test odnowienia")
		k = self.konfiguracja
		self.assertEqual((k.ksef_token_nowy_ref, k.ksef_token_nowy_zatwierdzenie), (REF_NOWY, True))
		self.assertEqual(k.sudo().ksef_token, TOKEN)		# bieżący token bez zmian do zatwierdzenia
		self.assertEqual(k.ksef_token_ref, REF_TOKENU)
		self.assertIn("w ciągu 24 godzin", self._wpisy())

	def test_niezatwierdzony_oczekuje(self):
		self._odnow()
		stan, tresc = self._sprawdz()
		self.assertEqual(stan, "oczekuje")
		self.assertEqual(self.konfiguracja.sudo().ksef_token, TOKEN)
		self.assertEqual(self.konfiguracja.ksef_token_nowy_ref, REF_NOWY)
		self.assertFalse([w for w in self.atrapa.wywolania if w[0] == "DELETE"])

	def test_zatwierdzony_podmiana_i_uniewaznienie_poprzedniego(self):
		self._odnow()
		self.atrapa.zatwierdz()
		stan, tresc = self._sprawdz()
		self.assertEqual(stan, "podmieniony", tresc)
		k = self.konfiguracja
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertEqual((k.ksef_token_ref, k.ksef_token_status), (REF_NOWY, "Active"))
		self.assertFalse(k.ksef_token_nowy_ref or k.sudo().ksef_token_nowy)
		self.assertFalse(k.ksef_token_poprzedni_ref or k.sudo().ksef_token_poprzedni)
		self.assertEqual(self.atrapa.tokeny[REF_TOKENU]["status"], "Revoked")
		# kolejność: najpierw logowanie nowym (udane), dopiero potem unieważnienie poprzedniego
		kolejne = [w[:2] for w in self.atrapa.wywolania if w[1].startswith("/tokens/rev2/") or w[0] == "DELETE"]
		self.assertEqual(kolejne[-2:], [("GET", "/tokens/rev2/" + REF_NOWY), ("DELETE", "/tokens/" + REF_TOKENU)])
		self.assertIn("unieważniony", self._wpisy())

	def test_po_24_godzinach_odrzucony(self):
		with patch("odoo.fields.Datetime.now", return_value=datetime.datetime(2026, 12, 16, 8, 0)):
			self._odnow()
		with patch("odoo.fields.Datetime.now", return_value=datetime.datetime(2026, 12, 17, 9, 0)):
			stan, _tresc = self._sprawdz()
		self.assertEqual(stan, "wygasl")
		k = self.konfiguracja
		self.assertFalse(k.ksef_token_nowy_ref or k.sudo().ksef_token_nowy)
		self.assertEqual(k.sudo().ksef_token, TOKEN)

	def test_nieudane_uniewaznienie_ponowione(self):
		self._odnow()
		self.atrapa.zatwierdz()
		self.atrapa.blad_uniewaznienia = True
		stan, _tresc = self._sprawdz()
		self.assertEqual(stan, "uniewaznienie_blad")
		k = self.konfiguracja
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)		# nowy działa mimo błędu unieważnienia
		self.assertEqual(k.ksef_token_poprzedni_ref, REF_TOKENU)
		self.atrapa.blad_uniewaznienia = False
		with siec_tokeny(self.atrapa):
			self.env["communication.provider.ksef"].cron_ksef_token_waznosc()		# ponowienie z harmonogramu
		self.assertFalse(k.ksef_token_poprzedni_ref or k.sudo().ksef_token_poprzedni)
		self.assertEqual(self.atrapa.tokeny[REF_TOKENU]["status"], "Revoked")

	def test_harmonogram_podmienia_zatwierdzony(self):
		self._odnow()
		self.atrapa.zatwierdz()
		with siec_tokeny(self.atrapa):
			self.env["communication.provider.ksef"].cron_ksef_token_waznosc()
		self.assertEqual(self.konfiguracja.sudo().ksef_token, TOKEN_NOWY)

	def test_bez_rev2_stary_endpoint(self):
		self.atrapa.bez_rev2 = True
		self._odnow(dni=200)
		zadanie = [w for w in self.atrapa.wywolania if w[:2] == ("POST", "/tokens")][0][2]
		self.assertNotIn("validTo", zadanie)
		self.assertFalse(self.konfiguracja.ksef_token_nowy_zatwierdzenie)
		stan, _tresc = self._sprawdz()		# stary endpoint – aktywny bez zatwierdzenia
		self.assertEqual(stan, "podmieniony")

	def test_waznosc_poza_zakresem(self):
		with self.assertRaises(UserError):		# ValidationError dziedziczy po UserError
			self.env["ksef.token.odnow.wizard"].create({"konfiguracja_id": self.konfiguracja.id, "dni": 400,
				"opis": "Odoo – test"})
		with self.assertRaises(UserError):
			self.konfiguracja._ksef_token_odnow(0, "Odoo – test")

	def test_drugie_odnowienie_zablokowane_do_sprawdzenia(self):
		self._odnow()
		with self.assertRaises(UserError):
			self.konfiguracja.action_ksef_token_odnow()

	def test_sekret_nowego_tokenu_poza_chatterem(self):
		self._odnow()
		self.atrapa.zatwierdz()
		self._sprawdz()
		self.assertNotIn("1" * 64, self._wpisy())
		self.assertNotIn("0" * 64, self._wpisy())

	def test_pola_tokenow_tylko_dla_administratora(self):
		for pole in ("ksef_token_nowy", "ksef_token_poprzedni"):
			self.assertEqual(self.konfiguracja._fields[pole].groups, "base.group_system")


for _nazwa in dir(TestUwierzytelnianieTokenem):		# testy klasy bazowej sprawdzane tam
	if _nazwa.startswith("test_") and callable(getattr(TestUwierzytelnianieTokenem, _nazwa)):
		setattr(TestOdnowienieTokenu, _nazwa, None)
