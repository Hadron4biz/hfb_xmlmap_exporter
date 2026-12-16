"""
Certyfikat KSeF (#36, 2.94): A – przypomnienie z harmonogramu o końcu ważności certyfikatu AUTH / OFFLINE,
B – „Wnioskuj o nowy certyfikat”: logowanie certyfikatem AUTH (XAdES), limity, dane do CSR, klucz EC P-256, CSR,
wniosek, status, pobranie, zapis .p12 z hasłem bieżącego pliku; poprzedni certyfikat zostaje (bez unieważniania).
Atrapa API KSeF (`/certificates*`) wystawia certyfikat z klucza publicznego CSR; wartości testowe (ACME).
"""
import base64
import datetime
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_odnowienie_tokenu import siec_tokeny
from .test_token_ksef import AtrapaKsef, Odpowiedz, TestUwierzytelnianieCertyfikatem, _cert

DANE_DN = {"commonName": "Jan Testowy", "countryName": "PL", "givenName": "Jan", "surname": "Testowy",
	"serialNumber": "TINPL-3313130851"}
NUMER = "01AB"
MODUL = "odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef_certodnow"


class AtrapaCertyfikaty(AtrapaKsef):
	"""API KSeF z wnioskami certyfikacyjnymi: wystawia certyfikat (2 lata) z klucza publicznego CSR."""

	def __init__(self):
		super().__init__()
		self.klucz_cck = ec.generate_private_key(ec.SECP256R1())
		self.moze = True
		self.statusy = [100, 200]		# kolejne odpowiedzi GET status (ostatnia się powtarza)
		self.blad_statusu = False
		self.wniosek = None

	def zadanie(self, metoda, url, json=None, headers=None):
		sciezka = self._sciezka(url)
		if not sciezka.startswith("/certificates"):
			return self.post(url, data=None, json=json, headers=headers) if metoda == "POST" else \
				self.get(url, headers=headers)
		self.wywolania.append((metoda, sciezka, json))
		assert (headers or {}).get("Authorization") == "Bearer ACCESS-TEST", headers
		if sciezka == "/certificates/limits":
			return Odpowiedz({"canRequest": self.moze, "enrollment": {"remaining": 0 if not self.moze else 299,
				"limit": 300}, "certificate": {"remaining": 99, "limit": 100}})
		if sciezka == "/certificates/enrollments/data":
			return Odpowiedz(dict(DANE_DN))
		if metoda == "POST" and sciezka == "/certificates/enrollments":
			self.wniosek = dict(json, csr_obj=x509.load_der_x509_csr(base64.b64decode(json["csr"])))
			return Odpowiedz({"referenceNumber": "REF-CERT", "timestamp": "2026-12-16T08:00:00Z"}, 202)
		if sciezka == "/certificates/enrollments/REF-CERT":
			if self.blad_statusu:
				return Odpowiedz({"exception": "błąd"}, 500)
			kod = self.statusy.pop(0) if len(self.statusy) > 1 else self.statusy[0]
			odp = {"requestDate": "2026-12-16T08:00:00Z", "status": {"code": kod, "description": "test %s" % kod}}
			if kod == 200:
				odp["certificateSerialNumber"] = NUMER
			if kod == 400:
				odp["status"]["details"] = ["Osiągnięto dopuszczalny limit posiadanych certyfikatów."]
			return Odpowiedz(odp)
		if sciezka == "/certificates/retrieve":
			assert json == {"certificateSerialNumbers": [NUMER]}
			offline = self.wniosek["certificateType"] == "Offline"
			teraz = datetime.datetime.now(datetime.timezone.utc)
			cert = (x509.CertificateBuilder().subject_name(self.wniosek["csr_obj"].subject)
				.issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TEST CCK KSeF")]))
				.public_key(self.wniosek["csr_obj"].public_key()).serial_number(int(NUMER, 16))
				.not_valid_before(teraz - datetime.timedelta(minutes=5)).not_valid_after(teraz + datetime.timedelta(days=730))
				.add_extension(x509.KeyUsage(digital_signature=not offline, content_commitment=offline,
					key_encipherment=False, data_encipherment=False, key_agreement=False, key_cert_sign=False,
					crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
				.sign(self.klucz_cck, hashes.SHA256()))
			return Odpowiedz({"certificates": [{"certificate": base64.b64encode(cert.public_bytes(
				serialization.Encoding.DER)).decode(), "certificateName": self.wniosek["certificateName"],
				"certificateSerialNumber": NUMER, "certificateType": self.wniosek["certificateType"]}]})
		raise AssertionError("Nieobsłużone %s %s" % (metoda, sciezka))


def _p12_z_dniami(haslo, dni, offline=False):
	klucz = ec.generate_private_key(ec.SECP256R1())
	teraz = datetime.datetime.now(datetime.timezone.utc)
	nazwa = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test")])
	budowa = (x509.CertificateBuilder().subject_name(nazwa).issuer_name(nazwa).public_key(klucz.public_key())
		.serial_number(x509.random_serial_number()).not_valid_before(teraz - datetime.timedelta(days=1))
		.not_valid_after(teraz + datetime.timedelta(days=dni)))
	if offline:
		budowa = budowa.add_extension(x509.KeyUsage(digital_signature=False, content_commitment=True,
			key_encipherment=False, data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
			encipher_only=False, decipher_only=False), critical=True)
	return pkcs12.serialize_key_and_certificates(b"t", klucz, budowa.sign(klucz, hashes.SHA256()), None,
		serialization.BestAvailableEncryption(haslo.encode()))


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestCertyfikatKsef(TestUwierzytelnianieCertyfikatem):

	def setUp(self):
		super().setUp()
		self.atrapa = AtrapaCertyfikaty()
		self.poprzedni = self.konfiguracja.auth_keystore_p12

	def _wnioskuj(self, rodzaj="auth"):
		with siec_tokeny(self.atrapa):
			return self.konfiguracja._ksef_cert_wnioskuj(rodzaj)

	def _otworz(self, zalacznik, haslo):
		surowe = zalacznik.with_context(bin_size=False).raw
		return pkcs12.load_key_and_certificates(getattr(surowe, "content", surowe), haslo.encode())

	def _zadania(self, tytul):
		return self.konfiguracja.activity_ids.filtered(lambda a: a.summary == tytul)

	# ------------------------------------------------------------------ B: wniosek

	def test_wniosek_auth_nowy_p12_poprzedni_zostaje(self):
		stan, tresc = self._wnioskuj()
		self.assertEqual(stan, "wydany", tresc)
		k = self.konfiguracja
		self.assertNotEqual(k.auth_keystore_p12, self.poprzedni)
		self.assertTrue(self.poprzedni.exists())		# poprzedni plik zostaje w załącznikach
		klucz, cert, _inne = self._otworz(k.auth_keystore_p12, self.HASLO)		# hasło bieżącego pliku
		self.assertIsInstance(klucz, ec.EllipticCurvePrivateKey)
		self.assertEqual(klucz.curve.name, "secp256r1")
		self.assertEqual(cert.serial_number, int(NUMER, 16))
		w = self.atrapa.wniosek
		self.assertEqual(w["certificateType"], "Authentication")
		self.assertRegex(w["certificateName"], r"^[a-zA-Z0-9_\- ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]{5,100}$")
		self.assertEqual(w["csr_obj"].subject.get_attributes_for_oid(NameOID.SERIAL_NUMBER)[0].value, "TINPL-3313130851")
		self.assertTrue(w["csr_obj"].is_signature_valid)
		self.assertFalse(k.ksef_cert_wniosek_ref)
		self.assertFalse(k.sudo().ksef_cert_wniosek_klucz)
		self.assertFalse([s for _m, s, _j in self.atrapa.wywolania if "revoke" in s])		# bez unieważniania
		self.assertEqual(k.auth_certyfikat_stan, "ok")
		self.assertIn("pozostaje", " ".join(k.message_ids.mapped("body")))

	def test_wniosek_offline_osobno_haslo_auth(self):
		stan, _tresc = self._wnioskuj("sign")
		self.assertEqual(stan, "wydany")
		k = self.konfiguracja
		self.assertEqual(self.atrapa.wniosek["certificateType"], "Offline")
		self.assertEqual(k.auth_keystore_p12, self.poprzedni)		# AUTH bez zmian
		self.assertEqual(k.sudo().sign_keystore_password, self.HASLO)		# OFFLINE bez hasła – hasło AUTH
		self.assertNotIn("Poprzedni plik", _tresc)		# pierwszy certyfikat OFFLINE – bez poprzedniego (2.95)
		self.assertTrue(k.sign_certyfikat_ok)
		self.assertEqual(k.sign_certyfikat_stan, "ok")

	def test_wniosek_w_toku_potem_sprawdz(self):
		self.atrapa.statusy = [100]
		with patch(MODUL + ".PROBY_STATUSU", 3):		# bez czekania – mniej prób (limit API na sekundę)
			stan, _tresc = self._wnioskuj()
		self.assertEqual(len([s for _m, s, _j in self.atrapa.wywolania if s == "/certificates/enrollments/REF-CERT"]), 3)
		self.assertEqual(stan, "w_toku")
		k = self.konfiguracja
		self.assertEqual((k.ksef_cert_wniosek_ref, k.ksef_cert_wniosek_rodzaj), ("REF-CERT", "auth"))
		self.assertTrue(k.sudo().ksef_cert_wniosek_klucz)
		self.assertEqual(k.auth_keystore_p12, self.poprzedni)
		self.atrapa.statusy = [200]
		with siec_tokeny(self.atrapa):
			stan, _tresc = k._ksef_cert_wniosek_sprawdz()
		self.assertEqual(stan, "wydany")
		self.assertNotEqual(k.auth_keystore_p12, self.poprzedni)
		self.assertFalse(k.ksef_cert_wniosek_ref)

	def test_wniosek_odrzucony_certyfikat_bez_zmian(self):
		self.atrapa.statusy = [400]
		stan, tresc = self._wnioskuj()
		self.assertEqual(stan, "odrzucony")
		self.assertIn("limit", tresc)
		self.assertEqual(self.konfiguracja.auth_keystore_p12, self.poprzedni)
		self.assertFalse(self.konfiguracja.ksef_cert_wniosek_ref)

	def test_blad_odczytu_statusu_zachowuje_wniosek(self):
		self.atrapa.blad_statusu = True
		stan, _tresc = self._wnioskuj()
		self.assertEqual(stan, "w_toku")
		self.assertEqual(self.konfiguracja.ksef_cert_wniosek_ref, "REF-CERT")
		self.assertTrue(self.konfiguracja.sudo().ksef_cert_wniosek_klucz)

	def test_limit_bez_wniosku(self):
		self.atrapa.moze = False
		with self.assertRaises(UserError):
			self._wnioskuj()
		self.assertIsNone(self.atrapa.wniosek)

	def test_drugi_wniosek_zablokowany(self):
		self.atrapa.statusy = [100]
		with patch(MODUL + ".PROBY_STATUSU", 3):
			self._wnioskuj()
		with self.assertRaises(UserError):
			self._wnioskuj("sign")

	def test_logowanie_tokenem_bez_wniosku(self):
		self.konfiguracja.auth_type = "ksef_token"
		with self.assertRaises(UserError):
			self._wnioskuj()
		self.assertFalse(self.atrapa.wywolania)

	def test_klucz_wniosku_tylko_dla_administratora(self):
		self.assertEqual(self.konfiguracja._fields["ksef_cert_wniosek_klucz"].groups, "base.group_system")

	def test_nazwa_certyfikatu_dozwolone_znaki(self):
		nazwa = self.konfiguracja._ksef_cert_nazwa("Odoo KSeF (ACME) / AUTH 2026-12-16")
		self.assertRegex(nazwa, r"^[a-zA-Z0-9_\- ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]{5,100}$")
		self.assertEqual(len(self.konfiguracja._ksef_cert_nazwa("x" * 300)), 100)

	# ------------------------------------------------------------------ A: przypomnienie

	def test_przypomnienie_auth_wygasa_i_zamkniecie(self):
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "a.p12", "raw": _p12_z_dniami(self.HASLO, 10)})
		self.konfiguracja.auth_keystore_p12 = zalacznik
		self.env["communication.provider.ksef"].cron_ksef_certyfikat_waznosc()
		zadanie = self._zadania("Certyfikat KSeF AUTH wygasa")
		self.assertEqual(len(zadanie), 1)
		self.assertIn("Wnioskuj o nowy certyfikat", zadanie.note)
		self.env["communication.provider.ksef"].cron_ksef_certyfikat_waznosc()		# bez duplikatu
		self.assertEqual(len(self._zadania("Certyfikat KSeF AUTH wygasa")), 1)
		self.konfiguracja.auth_keystore_p12 = self.poprzedni		# ważny rok
		self.env["communication.provider.ksef"].cron_ksef_certyfikat_waznosc()
		self.assertFalse(self._zadania("Certyfikat KSeF AUTH wygasa"))

	def test_przypomnienie_offline_osobne_zadanie(self):
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "s.p12",
			"raw": _p12_z_dniami(self.HASLO, 10, offline=True)})
		self.konfiguracja.write({"sign_keystore_p12": zalacznik.id, "sign_keystore_password": self.HASLO})
		self.env["communication.provider.ksef"].cron_ksef_certyfikat_waznosc()
		self.assertEqual(len(self._zadania("Certyfikat KSeF OFFLINE wygasa")), 1)
		self.assertFalse(self._zadania("Certyfikat KSeF AUTH wygasa"))

	def test_przypomnienie_auth_bledne_haslo(self):
		self.konfiguracja.auth_keystore_password = "zle-haslo"
		self.env["communication.provider.ksef"].cron_ksef_certyfikat_waznosc()
		self.assertEqual(len(self._zadania("Certyfikat KSeF AUTH nieważny")), 1)

	def test_przypomnienie_auth_pominiete_przy_tokenie(self):
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "a.p12", "raw": _p12_z_dniami(self.HASLO, 10)})
		self.konfiguracja.write({"auth_keystore_p12": zalacznik.id, "auth_type": "ksef_token"})
		self.env["communication.provider.ksef"].cron_ksef_certyfikat_waznosc()
		self.assertFalse(self._zadania("Certyfikat KSeF AUTH wygasa"))


for _nazwa in dir(TestUwierzytelnianieCertyfikatem):		# testy klasy bazowej sprawdzane tam
	if _nazwa.startswith("test_") and callable(getattr(TestUwierzytelnianieCertyfikatem, _nazwa)):
		setattr(TestCertyfikatKsef, _nazwa, None)
