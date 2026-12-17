"""
Odnowienie tokenu KSeF (#30, etap B, 2.91; 2.83): „Odnów token” → POST /tokens/rev2 z tymi samymi uprawnieniami
i wybraną ważnością. W sesji tokenu nowy token czeka na zatwierdzenie (AwaitingApproval, 24 h – podpis XAdES albo
profil zaufany); w sesji certyfikatu KSeF firmy (2.83) – bez zatwierdzania. Podmiana w tle (harmonogram co 15 minut)
po pierwszym udanym logowaniu nowym tokenem, poprzedni unieważniony (DELETE /tokens/{ref} w sesji zalogowanej
poprzednim – token bez CredentialsManage unieważnia tylko siebie). „Aktywuj” – zatwierdzenie certyfikatem.
Atrapa API KSeF z kilkoma tokenami; wartości testowe.
"""
import base64
import datetime
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import urlparse

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12

from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_token_ksef import (API, NIP, REF_TOKENU, TOKEN, TIMESTAMP_MS, AtrapaKsef, Odpowiedz,
	TestUwierzytelnianieTokenem, _cert)

REF_NOWY = "20261216-EC-1111111111-1111111111-11"
TOKEN_NOWY = REF_NOWY + "|nip-" + NIP + "|exp-20270316|" + "1" * 64


class AtrapaTokeny(AtrapaKsef):
	"""API KSeF z wieloma tokenami: logowanie tylko aktywnym, generowanie, odczyt, unieważnienie siebie."""

	def __init__(self, uprawnienia=("InvoiceWrite", "InvoiceRead"), bez_rev2=False):
		super().__init__(uprawnienia)
		self.tokeny = {REF_TOKENU: {"token": TOKEN, "status": "Active", "validTo": "2027-03-13T20:48:04+00:00"}}
		self.bez_rev2 = bez_rev2
		self.bez_starego = False		# POST /tokens wycofany (open-api.json: 30.09.2027)
		self.blad_uniewaznienia = False
		self.zalogowany = None

	def zatwierdz(self, ref=REF_NOWY):
		self.tokeny[ref]["status"] = "Active"

	def token_z_naglowka(self, bearer):
		return bearer.replace("Bearer ACCESS-", "", 1)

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
		if metoda == "POST" and sciezka == "/auth/xades-signature":		# logowanie certyfikatem KSeF
			self.zalogowany = "CERT"
			return Odpowiedz({"referenceNumber": "REF-AUTH", "authenticationToken": {"token": "AUTH-TMP"}}, 202)
		if metoda == "POST" and sciezka == "/auth/token/redeem":
			return Odpowiedz({"accessToken": {"token": "ACCESS-" + self.zalogowany, "validUntil": "2099-01-01T10:00:00Z"},
				"refreshToken": {"token": "REFRESH", "validUntil": "2099-01-08T10:00:00Z"}})
		if metoda == "POST" and sciezka in ("/tokens/rev2", "/tokens"):
			if sciezka == "/tokens/rev2" and self.bez_rev2 or sciezka == "/tokens" and self.bez_starego:
				return Odpowiedz({}, 404)
			assert bearer.startswith("Bearer ACCESS-")
			certyfikat = bearer == "Bearer ACCESS-CERT"		# sesja XAdES – bez zatwierdzania (open-api.json)
			if sciezka == "/tokens/rev2" and not certyfikat:
				status = "AwaitingApproval"
			else:
				status = "NotYetActive" if json.get("validFrom") else "Active"
			self.tokeny[REF_NOWY] = {"token": TOKEN_NOWY, "validTo": json.get("validTo"), "status": status,
				"validFrom": json.get("validFrom")}
			return Odpowiedz({"referenceNumber": REF_NOWY, "token": TOKEN_NOWY}, 202)
		if metoda == "POST" and sciezka.startswith("/tokens/") and sciezka.endswith("/approve"):
			ref = sciezka.split("/")[2]
			assert bearer == "Bearer ACCESS-CERT", bearer		# zatwierdzenie tylko po XAdES / Węźle Krajowym
			assert self.tokeny[ref]["status"] == "AwaitingApproval"
			self.tokeny[ref]["status"] = "NotYetActive" if self.tokeny[ref].get("validFrom") else "Active"
			return Odpowiedz({}, 204)
		if metoda == "GET" and sciezka.startswith("/tokens/rev2/"):
			ref = sciezka.rsplit("/", 1)[1]
			# token czyta siebie; sesja certyfikatu – tokeny w kontekście (uproszczenie: autor / CredentialsRead)
			assert bearer in ("Bearer ACCESS-" + ref, "Bearer ACCESS-CERT"), (bearer, ref)
			t = self.tokeny[ref]
			return Odpowiedz({"referenceNumber": ref, "description": "Token testowy",
				"status": {"code": t["status"], "rawCode": t["status"], "displayName": t["status"]},
				"requestedPermissions": [{"code": k, "rawCode": k, "displayName": k} for k in self.uprawnienia],
				"validFrom": t.get("validFrom") or "2026-12-16T08:00:00+00:00", "validTo": t["validTo"]})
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
		# ścieżka z zatwierdzaniem (rev2 w sesji tokenu) – bez certyfikatu tylko po wycofaniu POST /tokens (2.83)
		self.atrapa.bez_starego = True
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
		"""2.83: stary endpoint – token aktywny od razu, podmiana bez kliknięć (wcześniej „Sprawdź nowy token”)."""
		self.atrapa.bez_rev2, self.atrapa.bez_starego = True, False
		self._odnow(dni=200)
		zadanie = [w for w in self.atrapa.wywolania if w[:2] == ("POST", "/tokens")][0][2]
		self.assertNotIn("validTo", zadanie)
		k = self.konfiguracja
		self.assertFalse(k.ksef_token_nowy_ref)
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertEqual(self.atrapa.tokeny[REF_TOKENU]["status"], "Revoked")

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


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestOdnowienieCertyfikatem(TestOdnowienieTokenu):
	"""2.83: odnowienie i aktywacja w tle – certyfikat KSeF firmy w Odoo (XAdES): nowy token bez zatwierdzania,
	„Aktywuj” dla tokenu z sesji tokenu, stan nowego tokenu z KSeF, harmonogram co 15 minut, wszystkie uprawnienia."""

	def _certyfikat(self, nazwa="KSeF certyfikat firmy", **pola):
		klucz = ec.generate_private_key(ec.SECP256R1())
		p12 = pkcs12.serialize_key_and_certificates(b"ksef", klucz, _cert(klucz, "Test Auth"), None,
			serialization.BestAvailableEncryption(self.HASLO.encode()))
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "auth.p12", "raw": p12})
		return self.env["communication.provider.ksef"].sudo().create(dict({
			"name": nazwa, "auth_type": "certificate", "api_backend": "python",
			"base_url": API, "auth_keystore_p12": zalacznik.id, "auth_keystore_password": self.HASLO,
			"code": "ksef_cert_%s" % self.env["communication.provider.ksef"].sudo().search_count([]),
		}, **pola))

	def _kreator(self, **pola):
		kreator = self.env["ksef.token.odnow.wizard"].create(dict({"konfiguracja_id": self.konfiguracja.id, "dni": 90,
			"opis": "Odoo – test odnowienia"}, **pola))
		with siec_tokeny(self.atrapa):
			return kreator.action_odnow()

	def _aktywacja(self, kiedy=None):
		with patch("odoo.fields.Datetime.now", return_value=kiedy or datetime.datetime.now()), siec_tokeny(self.atrapa):
			self.env["communication.provider.ksef"].cron_ksef_token_aktywacja()
		self.konfiguracja.invalidate_recordset()

	def test_certyfikat_bez_zatwierdzania_podmiana_od_razu(self):
		self._certyfikat()
		wynik = self._kreator()
		generowanie = [w for w in self.atrapa.wywolania if w[:2] == ("POST", "/tokens/rev2")]
		self.assertEqual(len(generowanie), 1)
		self.assertIn(("POST", "/auth/xades-signature"), [w[:2] for w in self.atrapa.wywolania])
		k = self.konfiguracja
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertFalse(k.ksef_token_nowy_ref)
		self.assertEqual(self.atrapa.tokeny[REF_TOKENU]["status"], "Revoked")
		self.assertEqual(wynik["params"]["type"], "success")
		self.assertIn("Token odnowiony", wynik["params"]["message"])
		self.assertNotIn("Aplikacji Podatnika", self._wpisy())

	def test_certyfikat_waznosc_od_konca_biezacego(self):
		self._certyfikat()
		start = datetime.datetime(2027, 2, 20, 8, 0)		# bieżący token ważny do 2027-03-13 20:48:04
		with patch("odoo.fields.Datetime.now", return_value=start):
			self._kreator(od_konca=True, dni=120)
		zadanie = [w for w in self.atrapa.wywolania if w[:2] == ("POST", "/tokens/rev2")][0][2]
		self.assertEqual(zadanie["validFrom"], "2027-03-13T19:48:04.000Z")		# godzinę przed końcem bieżącego
		self.assertEqual(zadanie["validTo"], "2027-07-11T19:48:04.000Z")
		k = self.konfiguracja
		self.assertEqual((k.ksef_token_nowy_ref, k.ksef_token_nowy_status), (REF_NOWY, "NotYetActive"))
		self.assertEqual(k.sudo().ksef_token, TOKEN)
		self.assertIn("zacznie obowiązywać", k.ksef_token_nowy_info)
		przed = len(self.atrapa.wywolania)
		self._aktywacja(datetime.datetime(2027, 3, 1, 8, 0))		# przed początkiem ważności – bez połączeń z KSeF
		self.assertEqual(len(self.atrapa.wywolania), przed)
		self.atrapa.zatwierdz()		# KSeF: początek ważności – Active
		self._aktywacja(datetime.datetime(2027, 3, 13, 20, 0))
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertEqual(self.atrapa.tokeny[REF_TOKENU]["status"], "Revoked")

	def test_od_konca_za_daleko(self):
		self._certyfikat()
		with patch("odoo.fields.Datetime.now", return_value=datetime.datetime(2026, 12, 17, 8, 0)), \
				self.assertRaises(UserError):		# do końca bieżącego > 60 dni
			self._kreator(od_konca=True)

	def test_aktywuj_zatwierdza_certyfikatem(self):
		self._odnow()		# bez certyfikatu – token z sesji tokenu czeka na zatwierdzenie
		k = self.konfiguracja
		self.assertFalse(k.ksef_token_aktywacja_certyfikatem)
		self.assertIn("dodaj w Odoo konfigurację KSeF z certyfikatem", k.ksef_token_nowy_info)
		self._certyfikat()
		k.invalidate_recordset()
		self.assertTrue(k.ksef_token_aktywacja_certyfikatem)
		self.assertIn("Kliknij „Aktywuj”", k.ksef_token_nowy_info)
		with siec_tokeny(self.atrapa):
			wynik = k.action_ksef_token_aktywuj()
		self.assertIn(("POST", "/tokens/%s/approve" % REF_NOWY), [w[:2] for w in self.atrapa.wywolania])
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertEqual(wynik["params"]["type"], "success")

	def test_harmonogram_odczytuje_stan_i_odrzuca_przeterminowany(self):
		self._odnow()
		self._certyfikat()
		self._aktywacja()
		k = self.konfiguracja
		self.assertEqual((k.ksef_token_nowy_ref, k.ksef_token_nowy_status), (REF_NOWY, "AwaitingApproval"))
		self.atrapa.tokeny[REF_NOWY]["status"] = "ApprovalExpired"
		self._aktywacja()
		self.assertFalse(k.ksef_token_nowy_ref or k.sudo().ksef_token_nowy)
		self.assertEqual(k.sudo().ksef_token, TOKEN)
		self.assertIn("minął termin zatwierdzenia", self._wpisy())

	def test_harmonogram_podmienia_po_zatwierdzeniu_poza_odoo(self):
		self._odnow()		# bez certyfikatu: stan rozpoznaje próba logowania nowym tokenem
		self._aktywacja()
		self.assertEqual(self.konfiguracja.sudo().ksef_token, TOKEN)
		self.atrapa.zatwierdz()
		self._aktywacja()
		self.assertEqual(self.konfiguracja.sudo().ksef_token, TOKEN_NOWY)

	def test_wszystkie_uprawnienia_i_identyfikatory_zbiorcze(self):
		self.atrapa.uprawnienia = ["InvoiceWrite", "InvoiceRead", "EnforcementOperations"]
		with siec_tokeny(self.atrapa):
			self.konfiguracja.action_ksef_token_sprawdz()
		k = self.konfiguracja
		self.assertTrue(k.ksef_token_enforcement_operations)
		self.assertFalse(k.ksef_token_collective_identifier_manage)
		self.assertIn("wykonywanie operacji egzekucyjnych", k.ksef_token_uwagi)
		self._kreator(dodaj_iz=True)
		zadanie = [w for w in self.atrapa.wywolania if w[:2] == ("POST", "/tokens/rev2")][0][2]
		self.assertEqual(zadanie["permissions"], ["InvoiceWrite", "InvoiceRead", "EnforcementOperations",
			"CollectiveIdentifierManage"])

	def test_wybor_certyfikatu(self):
		k = self.konfiguracja
		self._certyfikat("Inne środowisko", environment="production")
		self.assertFalse(k._ksef_token_konfiguracja_certyfikatu())
		pierwszy = self._certyfikat("Pierwszy")
		drugi = self._certyfikat("Drugi")
		self.assertEqual(k._ksef_token_konfiguracja_certyfikatu(), pierwszy)
		k.ksef_token_certyfikat_id = drugi
		self.assertEqual(k._ksef_token_konfiguracja_certyfikatu(), drugi)
		drugi.auth_keystore_password = "złe-hasło"		# certyfikat nieczytelny – nie do odnawiania
		self.assertFalse(k._ksef_token_konfiguracja_certyfikatu())

	def test_automat_z_certyfikatem_bez_zadania(self):
		self._certyfikat()
		self.konfiguracja.write({"ksef_token_auto": True})
		with patch("odoo.fields.Datetime.now", return_value=datetime.datetime(2027, 2, 20, 8, 0)), \
				siec_tokeny(self.atrapa):
			self.env["communication.provider.ksef"].cron_ksef_token_waznosc()
		k = self.konfiguracja
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertFalse(k.activity_ids.filtered(lambda a: a.summary == "Zatwierdź nowy token KSeF"))
		self.assertFalse(k.activity_ids.filtered(lambda a: a.summary == "Token KSeF wygasa"))

	def test_bez_certyfikatu_stary_endpoint_od_razu(self):
		"""2.83 (decyzja): bez certyfikatu – POST /tokens, aktywny od razu, 90 dni, bez zatwierdzania."""
		self.atrapa.bez_starego = False
		wynik = self._kreator(dni=200)
		generowanie = [w for w in self.atrapa.wywolania if w[0] == "POST" and w[1] in ("/tokens", "/tokens/rev2")]
		self.assertEqual([w[1] for w in generowanie], ["/tokens"])
		self.assertNotIn("validTo", generowanie[0][2])
		k = self.konfiguracja
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertFalse(k.ksef_token_nowy_ref)
		self.assertEqual(self.atrapa.tokeny[REF_TOKENU]["status"], "Revoked")
		self.assertEqual(wynik["params"]["type"], "success")
		self.assertIn("ważny 90 dni", self._wpisy())
		self.assertNotIn("czeka na zatwierdzenie", self._wpisy())

	def test_automat_bez_certyfikatu_od_razu(self):
		self.atrapa.bez_starego = False
		self.konfiguracja.write({"ksef_token_auto": True})
		with patch("odoo.fields.Datetime.now", return_value=datetime.datetime(2027, 2, 20, 8, 0)), \
				siec_tokeny(self.atrapa):
			self.env["communication.provider.ksef"].cron_ksef_token_waznosc()
		k = self.konfiguracja
		self.assertEqual(k.sudo().ksef_token, TOKEN_NOWY)
		self.assertFalse(k.activity_ids.filtered(lambda a: a.summary == "Zatwierdź nowy token KSeF"))

	def test_bez_przycisku_sprawdz_nowy_token(self):
		widok = self.env.ref("hfb_xmlmap_exporter.view_communication_provider_ksef_form", raise_if_not_found=False)
		arch = widok.arch if widok else ""
		self.assertNotIn("Sprawdź nowy token", arch)
		self.assertFalse(hasattr(type(self.konfiguracja), "action_ksef_token_nowy_sprawdz"))


for _nazwa in dir(TestUwierzytelnianieTokenem):		# testy klasy bazowej sprawdzane tam
	if _nazwa.startswith("test_") and callable(getattr(TestUwierzytelnianieTokenem, _nazwa)):
		setattr(TestOdnowienieTokenu, _nazwa, None)

for _nazwa in dir(TestOdnowienieTokenu):		# testy klasy TestOdnowienieTokenu sprawdzane tam
	if _nazwa.startswith("test_") and callable(getattr(TestOdnowienieTokenu, _nazwa)):
		setattr(TestOdnowienieCertyfikatem, _nazwa, None)
