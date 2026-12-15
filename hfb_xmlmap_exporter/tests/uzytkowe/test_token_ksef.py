"""
Uwierzytelnianie w KSeF (#30): certyfikat KSeF (XAdES) i token KSeF (Aplikacja Podatnika KSeF / POST /tokens).

Atrapa API KSeF zamiast sieci. Przebieg wg ksef-docs `uwierzytelnianie.md`: challenge → (podpis XAdES albo
zaszyfrowany `token|timestampMs`) → status `/auth/{ref}` → `/auth/token/redeem`. Uprawnienia tokenu – odczyt
`GET /tokens/rev2/{ref}` (zwraca dane tokenu użytego do logowania bez CredentialsRead, changelog 2.10.1).
Wartości tokenów i haseł są testowe.
"""
import base64
import datetime
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import urlparse

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from lxml import etree

import importlib.util

from odoo.tests import tagged
from odoo.tools.misc import file_path

from ..common import MODULE, KsefTestCommon

API = "https://api-test.ksef.mf.gov.pl/v2"
NIP = "1234563218"					# NIP firmy testowej z KsefTestCommon
REF_TOKENU = "20261213-EC-0000000000-0000000000-00"
TOKEN = REF_TOKENU + "|nip-" + NIP + "|test-token|" + "0" * 64		# budowa jak token z KSeF TE
TIMESTAMP_MS = 1765650000000
NAZWY = {
	"InvoiceWrite": "Wystawianie faktur", "InvoiceRead": "Przeglądanie faktur",
	"Introspection": "Przeglądanie historii sesji i generowanie UPO", "CredentialsRead": "Przeglądanie uprawnień",
	"CredentialsManage": "Zarządzanie uprawnieniami", "SubunitManage": "Zarządzanie jednostkami podrzędnymi",
}


def _cert(klucz, cn):
	nazwa = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
	teraz = datetime.datetime.now(datetime.timezone.utc)
	return (x509.CertificateBuilder().subject_name(nazwa).issuer_name(nazwa).public_key(klucz.public_key())
		.serial_number(x509.random_serial_number()).not_valid_before(teraz - datetime.timedelta(days=1))
		.not_valid_after(teraz + datetime.timedelta(days=365)).sign(klucz, hashes.SHA256()))


class Odpowiedz:
	def __init__(self, dane, kod=200):
		self.status_code = kod
		self._dane = dane
		self.ok = kod < 400
		self.content = b"x"
		self.text = str(dane)

	def json(self):
		return self._dane

	def raise_for_status(self):
		if not self.ok:
			import requests
			raise requests.exceptions.HTTPError("HTTP %s" % self.status_code, response=self)


class AtrapaKsef:
	"""Minimalne API KSeF: logowanie certyfikatem i tokenem, odczyt tokenu."""

	def __init__(self, uprawnienia=("InvoiceWrite", "InvoiceRead"), status_tokenu="Active"):
		self.klucz_mf = rsa.generate_private_key(public_exponent=65537, key_size=2048)
		self.uprawnienia = list(uprawnienia)
		self.status_tokenu = status_tokenu
		self.wywolania = []			# (metoda, ścieżka, ciało)

	def _sciezka(self, url):
		return urlparse(url).path.replace("/v2", "", 1)

	def post(self, url, data=None, json=None, headers=None, timeout=None, **kw):
		sciezka = self._sciezka(url)
		self.wywolania.append(("POST", sciezka, json if json is not None else data))
		if sciezka == "/auth/challenge":
			return Odpowiedz({"challenge": "20261213-CR-TEST", "timestamp": "2026-12-13T20:00:00Z",
				"timestampMs": TIMESTAMP_MS})
		if sciezka == "/auth/xades-signature":
			return Odpowiedz({"referenceNumber": "REF-AUTH", "authenticationToken": {"token": "AUTH-TMP"}}, 202)
		if sciezka == "/auth/ksef-token":
			jawny = self.klucz_mf.decrypt(base64.b64decode(json["encryptedToken"]), padding.OAEP(
				mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)).decode()
			if jawny != "%s|%s" % (TOKEN, TIMESTAMP_MS):
				return Odpowiedz({"exception": "zły token"}, 400)
			return Odpowiedz({"referenceNumber": "REF-AUTH", "authenticationToken": {"token": "AUTH-TMP"}}, 202)
		if sciezka == "/auth/token/redeem":
			return Odpowiedz({
				"accessToken": {"token": "ACCESS-TEST", "validUntil": "2099-01-01T10:00:00.000+00:00"},
				"refreshToken": {"token": "REFRESH-TEST", "validUntil": "2099-01-08T10:00:00.000+00:00"}})
		raise AssertionError("Nieobsłużone POST %s" % sciezka)

	def get(self, url, headers=None, timeout=None, **kw):
		sciezka = self._sciezka(url)
		self.wywolania.append(("GET", sciezka, None))
		if sciezka == "/auth/REF-AUTH":
			return Odpowiedz({"status": {"code": 200, "description": "Uwierzytelnianie zakończone sukcesem"}})
		if sciezka == "/security/public-key-certificates":
			cert = _cert(self.klucz_mf, "MF test")
			der = base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()
			return Odpowiedz([{"certificate": der, "usage": ["KsefTokenEncryption", "SymmetricKeyEncryption"]}])
		if sciezka == "/tokens/rev2/" + REF_TOKENU:
			assert headers.get("Authorization") == "Bearer ACCESS-TEST"
			return Odpowiedz({
				"referenceNumber": REF_TOKENU, "description": "Token testowy",
				"status": {"code": self.status_tokenu, "rawCode": self.status_tokenu, "displayName": self.status_tokenu},
				"requestedPermissions": [{"code": k, "rawCode": k, "displayName": NAZWY[k]} for k in self.uprawnienia],
				"validFrom": "2026-12-13T20:48:04.4682813+00:00", "validTo": "2027-03-13T20:48:04.4682813+00:00"})
		raise AssertionError("Nieobsłużone GET %s" % sciezka)

	def sciezki(self):
		return [(m, s) for m, s, _ in self.wywolania]


@contextmanager
def siec(atrapa):
	"""Atrapa zamiast sieci: każde wywołanie `requests` (get, post, request) przechodzi przez
	`Session.request` i trafia do `atrapa.post` albo `atrapa.get`; bez czekania między próbami."""
	def zadanie(_sesja, method, url, **kw):
		if method.upper() == "POST":
			return atrapa.post(url, data=kw.get("data"), json=kw.get("json"), headers=kw.get("headers"),
				timeout=kw.get("timeout"))
		return atrapa.get(url, headers=kw.get("headers"), timeout=kw.get("timeout"))
	with patch("requests.sessions.Session.request", new=zadanie), \
		patch("odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef_apiservice.time.sleep"):
		yield

@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_token")
class TestUwierzytelnianieCertyfikatem(KsefTestCommon):
	"""Utrwalenie logowania certyfikatem (stan przed #30) – nie może się zmienić po dodaniu tokenu."""

	HASLO = "test-haslo-p12"		# wartość testowa

	def setUp(self):
		super().setUp()
		klucz = ec.generate_private_key(ec.SECP256R1())
		p12 = pkcs12.serialize_key_and_certificates(b"ksef", klucz, _cert(klucz, "Test Auth"), None,
			serialization.BestAvailableEncryption(self.HASLO.encode()))
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "auth.p12", "raw": p12})
		self.konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF cert", "code": "ksef_cert", "auth_type": "certificate", "api_backend": "python",
			"base_url": API, "auth_keystore_p12": zalacznik.id, "auth_keystore_password": self.HASLO,
		})
		self.provider = self.env["communication.provider"].sudo().create({
			"name": "KSeF cert", "code": "ksef_cert", "provider_type": "ksef",
			"provider_config_id": self.konfiguracja.id,
		})
		self.log = self.env["communication.log"].sudo().create({
			"company_id": self.env.company.id, "provider_id": self.provider.id, "direction": "export"})

	def _serwis(self):
		from ...models.communication_provider_ksef_apiservice import ProviderKsefApiService
		return ProviderKsefApiService(self.konfiguracja, self.log)

	def _zaloguj(self, atrapa):
		with siec(atrapa):
			return self._serwis().auth()

	def test_logowanie_certyfikatem(self):
		atrapa = AtrapaKsef()
		wynik = self._zaloguj(atrapa)
		self.assertTrue(wynik["success"], wynik)
		self.assertEqual(atrapa.sciezki(), [("POST", "/auth/challenge"), ("POST", "/auth/xades-signature"),
			("GET", "/auth/REF-AUTH"), ("POST", "/auth/token/redeem")])
		podpisany = etree.fromstring(atrapa.wywolania[1][2])
		ns = {"a": "http://ksef.mf.gov.pl/auth/token/2.0", "ds": "http://www.w3.org/2000/09/xmldsig#"}
		self.assertEqual(podpisany.findtext("a:Challenge", namespaces=ns), "20261213-CR-TEST")
		self.assertEqual(podpisany.findtext("a:ContextIdentifier/a:Nip", namespaces=ns), NIP)
		self.assertTrue(podpisany.find("ds:Signature", ns) is not None)
		self.assertEqual(self.log.ksef_access_token, "ACCESS-TEST")
		self.assertEqual(self.log.ksef_refresh_token, "REFRESH-TEST")
		self.assertTrue(self.log.ksef_access_token_valid_until)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_token")
class TestUwierzytelnianieTokenem(TestUwierzytelnianieCertyfikatem):
	"""Token KSeF (#30): logowanie, odczyt uprawnień z KSeF, blokada bez wymaganego uprawnienia."""

	test_logowanie_certyfikatem = None		# test klasy bazowej dotyczy certyfikatu

	def setUp(self):
		super().setUp()
		self.konfiguracja.write({"auth_type": "ksef_token", "ksef_token": TOKEN})

	def _log(self, kierunek):
		return self.env["communication.log"].sudo().create({
			"company_id": self.env.company.id, "provider_id": self.provider.id, "direction": kierunek})

	def test_logowanie_tokenem(self):
		atrapa = AtrapaKsef(uprawnienia=("InvoiceWrite", "InvoiceRead", "Introspection"))
		wynik = self._zaloguj(atrapa)
		self.assertTrue(wynik["success"], wynik)
		self.assertEqual(atrapa.sciezki(), [("POST", "/auth/challenge"), ("GET", "/security/public-key-certificates"),
			("POST", "/auth/ksef-token"), ("GET", "/auth/REF-AUTH"), ("POST", "/auth/token/redeem"),
			("GET", "/tokens/rev2/" + REF_TOKENU)])
		cialo = atrapa.wywolania[2][2]
		self.assertEqual(cialo["challenge"], "20261213-CR-TEST")
		self.assertEqual(cialo["contextIdentifier"], {"type": "Nip", "value": NIP})
		self.assertEqual(self.log.ksef_access_token, "ACCESS-TEST")
		k = self.konfiguracja
		self.assertEqual((k.ksef_token_status, k.ksef_token_ref, k.ksef_token_opis), ("Active", REF_TOKENU, "Token testowy"))
		self.assertEqual(k._ksef_token_uprawnienia(), ["InvoiceWrite", "InvoiceRead", "Introspection"])
		self.assertEqual(str(k.ksef_token_waznosc_do), "2027-03-13 20:48:04")
		self.assertFalse(k.ksef_token_bledy)
		self.assertFalse(k.ksef_token_uwagi)

	def test_bez_wystawiania_faktur_brak_wysylki(self):
		"""Token loguje się także bez uprawnień (sprawdzone na KSeF TE) – blokuje moduł, z opisem."""
		wynik = self._zaloguj(AtrapaKsef(uprawnienia=("InvoiceRead",)))
		self.assertFalse(wynik["success"])
		self.assertIn("wystawianie faktur", wynik["error"])
		self.assertFalse(self.log.ksef_access_token)
		self.assertIn("wysyłki faktur", self.konfiguracja.ksef_token_bledy)

	def test_import_wymaga_przegladania_faktur(self):
		atrapa = AtrapaKsef(uprawnienia=("InvoiceWrite",))
		self.log = self._log("import")
		wynik = self._zaloguj(atrapa)
		self.assertFalse(wynik["success"])
		self.assertIn("przeglądanie faktur", wynik["error"])
		self.log = self._log("export")		# ten sam token wystarcza do wysyłki
		self.assertTrue(self._zaloguj(atrapa)["success"])

	def test_token_nieaktywny(self):
		wynik = self._zaloguj(AtrapaKsef(status_tokenu="Revoked"))
		self.assertFalse(wynik["success"])
		self.assertIn("nie jest aktywny", wynik["error"])

	def test_token_innego_nipu_bez_polaczenia(self):
		self.konfiguracja.ksef_token = TOKEN.replace("nip-" + NIP, "nip-2222222222")
		atrapa = AtrapaKsef()
		wynik = self._zaloguj(atrapa)
		self.assertFalse(wynik["success"])
		self.assertIn("innego NIP-u", wynik["error"])
		self.assertEqual(atrapa.wywolania, [])

	def test_bez_tokenu(self):
		self.konfiguracja.ksef_token = False
		wynik = self._zaloguj(AtrapaKsef())
		self.assertFalse(wynik["success"])
		self.assertIn("Brak tokenu KSeF", wynik["error"])

	def test_nadmiarowe_uprawnienia_ostrzezenie(self):
		wynik = self._zaloguj(AtrapaKsef(uprawnienia=("InvoiceWrite", "InvoiceRead", "CredentialsManage", "SubunitManage")))
		self.assertTrue(wynik["success"], wynik)
		uwagi = self.konfiguracja.ksef_token_uwagi
		self.assertIn("zarządzanie uprawnieniami", uwagi)
		self.assertIn("zarządzanie jednostkami podrzędnymi", uwagi)
		self.assertIn("przeglądanie historii sesji", uwagi)		# zalecane, brak
		self.assertFalse(self.konfiguracja.ksef_token_bledy)

	def test_sekret_tokenu_nie_trafia_do_logu(self):
		self._zaloguj(AtrapaKsef())
		self.env.flush_all()
		self.env.cr.execute("SELECT row_to_json(l)::text FROM communication_log l WHERE id = %s", (self.log.id,))
		self.assertNotIn("0" * 64, self.env.cr.fetchone()[0])

	def test_przycisk_sprawdz_token(self):
		atrapa = AtrapaKsef(uprawnienia=("InvoiceRead",))
		with siec(atrapa):
			akcja = self.konfiguracja.action_ksef_token_sprawdz()
		self.assertEqual(akcja["params"]["type"], "danger")
		self.assertIn("wystawianie faktur", akcja["params"]["message"])
		self.assertTrue(self.konfiguracja.ksef_token_sprawdzono)
		self.assertFalse(self.log.ksef_access_token)		# przycisk nie zapisuje tokenów dostępowych

	def test_nowy_token_czysci_dane_poprzedniego(self):
		self._zaloguj(AtrapaKsef())
		self.assertTrue(self.konfiguracja.ksef_token_invoice_write)
		self.konfiguracja.ksef_token = TOKEN
		self.assertFalse(self.konfiguracja.ksef_token_sprawdzono)
		self.assertFalse(self.konfiguracja.ksef_token_invoice_write)

	def test_token_zawsze_przez_backend_python(self):
		self.konfiguracja.api_backend = "java"
		with patch.object(type(self.log), "_process_python_flow", return_value={"success": True}) as python, \
			patch.object(type(self.log), "_process_java_flow", return_value={"success": True}) as java:
			self.log._process_single_ksef_step()
		python.assert_called_once()
		java.assert_not_called()

	def test_kolor_waznosci_tokenu(self):
		"""Ramka danych tokenu jak przy certyfikatach: zielona / żółta (≤ 30 dni) / czerwona."""
		k = self.konfiguracja
		self.assertEqual(k.ksef_token_stan, "brak")
		self._zaloguj(AtrapaKsef())		# ważny do 2027-03-13
		with patch("odoo.fields.Datetime.now", return_value=datetime.datetime(2026, 12, 13, 21, 0)):
			k.invalidate_recordset(["ksef_token_stan", "ksef_token_info"])
			self.assertEqual(k.ksef_token_stan, "ok")
			self.assertIn("alert-success", k.ksef_token_info)
			self.assertIn("2027-03-13", k.ksef_token_info)
		with patch("odoo.fields.Datetime.now", return_value=datetime.datetime(2027, 3, 1, 12, 0)):
			k.invalidate_recordset(["ksef_token_stan", "ksef_token_info"])
			self.assertEqual(k.ksef_token_stan, "wygasa")
			self.assertIn("alert-warning", k.ksef_token_info)
			self.assertIn("wygasa za 12 dni", k.ksef_token_info)
		with patch("odoo.fields.Datetime.now", return_value=datetime.datetime(2027, 3, 14, 12, 0)):
			k.invalidate_recordset(["ksef_token_stan", "ksef_token_info"])
			self.assertEqual(k.ksef_token_stan, "blad")
			self.assertIn("alert-danger", k.ksef_token_info)
			self.assertIn("wygasł 2027-03-13", k.ksef_token_info)
		k.sudo().ksef_token_status = "Revoked"
		k.invalidate_recordset(["ksef_token_stan", "ksef_token_info"])
		self.assertEqual(k.ksef_token_stan, "blad")
		self.assertIn("unieważniony", k.ksef_token_info)

	def test_migracja_jet_token(self):
		self.env.flush_all()
		self.env.cr.execute("UPDATE communication_provider_ksef SET auth_type = 'jet_token' WHERE id = %s",
			(self.konfiguracja.id,))
		sciezka = file_path(f"{MODULE}/migrations/20.0.2.67/pre-migrate.py")
		spec = importlib.util.spec_from_file_location("hfb_migracja_267", sciezka)
		migracja = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(migracja)
		migracja.migrate(self.env.cr, "20.0.2.66")
		self.env.invalidate_all()
		self.assertEqual(self.konfiguracja.auth_type, "ksef_token")


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestWaznoscTokenuHarmonogram(TestUwierzytelnianieTokenem):
	"""#30 etap A (2.90): harmonogram raz dziennie – token wygasa w ciągu 30 dni albo nieważny → jedno zadanie
	dla administratora na konfiguracji KSeF; token znów ważny → zadanie zamknięte. Bez połączenia z KSeF."""

	def _zadania(self):
		return self.env["mail.activity"].sudo().search([
			("res_model", "=", "communication.provider.ksef"), ("res_id", "=", self.konfiguracja.id)])

	def _harmonogram(self, teraz):
		with patch("odoo.fields.Datetime.now", return_value=teraz):
			self.env["communication.provider.ksef"].cron_ksef_token_waznosc()

	def test_harmonogram_wazny_bez_zadania(self):
		self._zaloguj(AtrapaKsef())		# ważny do 2027-03-13
		self._harmonogram(datetime.datetime(2026, 12, 13, 21, 0))
		self.assertFalse(self._zadania())

	def test_harmonogram_wygasa_jedno_zadanie(self):
		self._zaloguj(AtrapaKsef())
		self._harmonogram(datetime.datetime(2027, 3, 1, 12, 0))
		zadania = self._zadania()
		self.assertEqual(len(zadania), 1)
		self.assertIn("wygasa", zadania.summary)
		self.assertIn("wygasa za 12 dni", zadania.note)
		self.assertTrue(zadania.user_id.has_group("base.group_system"))
		self._harmonogram(datetime.datetime(2027, 3, 2, 12, 0))		# kolejny dzień – bez duplikatu, treść aktualna
		zadania = self._zadania()
		self.assertEqual(len(zadania), 1)
		self.assertIn("wygasa za 11 dni", zadania.note)

	def test_harmonogram_wygasl_i_nieaktywny(self):
		self._zaloguj(AtrapaKsef())
		self._harmonogram(datetime.datetime(2027, 3, 1, 12, 0))
		self._harmonogram(datetime.datetime(2027, 3, 14, 12, 0))
		zadania = self._zadania()
		self.assertEqual(len(zadania), 1)		# to samo zadanie, zmieniona treść
		self.assertIn("nieważny", zadania.summary)
		self.assertIn("wygasł 2027-03-13", zadania.note)
		self.konfiguracja.sudo().ksef_token_status = "Revoked"
		self._harmonogram(datetime.datetime(2026, 12, 20, 12, 0))
		self.assertIn("unieważniony", self._zadania().note)

	def test_harmonogram_token_znow_wazny_zamyka_zadanie(self):
		self._zaloguj(AtrapaKsef())
		self._harmonogram(datetime.datetime(2027, 3, 1, 12, 0))
		self.assertEqual(len(self._zadania()), 1)
		self._harmonogram(datetime.datetime(2026, 12, 20, 12, 0))		# np. po wymianie tokenu
		self.assertFalse(self._zadania())

	def test_harmonogram_pomija_certyfikat_i_niesprawdzony(self):
		self._harmonogram(datetime.datetime(2027, 3, 1, 12, 0))		# token niesprawdzony w KSeF
		self.assertFalse(self._zadania())
		self._zaloguj(AtrapaKsef())
		self.konfiguracja.write({"auth_type": "certificate"})
		self._harmonogram(datetime.datetime(2027, 3, 1, 12, 0))
		self.assertFalse(self._zadania())

	def test_harmonogram_w_danych_modulu(self):
		cron = self.env.ref(f"{MODULE}.ir_cron_ksef_token_waznosc")
		self.assertTrue(cron.active)
		self.assertEqual((cron.interval_number, cron.interval_type), (1, "days"))

	def test_harmonogram_status_futurevalue(self):
		"""Status spoza słownika (FutureValue) – zapis rzeczywistego kodu `rawCode`, token traktowany jak nieaktywny."""
		k = self.konfiguracja
		k._ksef_token_zapisz({"referenceNumber": "REF", "status": {"code": "FutureValue", "rawCode": "Suspended",
			"displayName": "Token zawieszony"}})
		self.assertEqual(k.ksef_token_status, "Suspended")
		self.assertEqual(k._ksef_token_waznosc()[0], "blad")
		k._ksef_token_zapisz({"referenceNumber": "REF", "status": {"code": "FutureValue", "displayName": "?"}})
		self.assertEqual(k.ksef_token_status, "FutureValue")
		k.invalidate_recordset(["ksef_token_info"])
		self.assertIn("nieznany", k.ksef_token_info)


for _nazwa in dir(TestUwierzytelnianieTokenem):		# testy klasy bazowej sprawdzane tam – tu tylko harmonogram
	if _nazwa.startswith("test_") and callable(getattr(TestUwierzytelnianieTokenem, _nazwa)):
		setattr(TestWaznoscTokenuHarmonogram, _nazwa, None)
