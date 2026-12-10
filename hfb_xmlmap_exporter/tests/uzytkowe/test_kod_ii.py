import base64
import datetime

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .test_tryb_offline import TestTrybOffline

HASLO = "test-haslo-sign"		# wartość testowa


def _z_base64url(tekst):
	return base64.urlsafe_b64decode(tekst + "=" * (-len(tekst) % 4))


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKodII(TestTrybOffline):
	"""Certyfikat KSeF typu Offline (SIGN) i KOD II faktury offline (#25, 2.46) - wg kody-qr.md."""

	@staticmethod
	def _p12(klucz=None, non_repudiation=True, dni=(-1, 365), haslo=HASLO, serial=0x01F20A5D352AE590):
		klucz = klucz or rsa.generate_private_key(public_exponent=65537, key_size=2048)
		nazwa = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Offline")])
		teraz = datetime.datetime.now(datetime.timezone.utc)
		cert = (x509.CertificateBuilder().subject_name(nazwa).issuer_name(nazwa).public_key(klucz.public_key())
			.serial_number(serial).not_valid_before(teraz + datetime.timedelta(days=dni[0]))
			.not_valid_after(teraz + datetime.timedelta(days=dni[1]))
			.add_extension(x509.KeyUsage(digital_signature=not non_repudiation, content_commitment=non_repudiation,
				key_encipherment=False, data_encipherment=False, key_agreement=False, key_cert_sign=False,
				crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
			.sign(klucz, hashes.SHA256()))
		szyfr = serialization.BestAvailableEncryption(haslo.encode()) if haslo else serialization.NoEncryption()
		return klucz, pkcs12.serialize_key_and_certificates(b"offline", klucz, cert, None, szyfr)

	def _wgraj(self, p12, haslo=HASLO):
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "offline.p12", "raw": p12})
		self.konfiguracja.sudo().write({"sign_keystore_p12": zalacznik.id, "sign_keystore_password": haslo})

	def test_certyfikat_sign_kontrola(self):
		self.konfiguracja.invalidate_recordset(["sign_certyfikat_ok", "sign_certyfikat_opis"])
		self.assertFalse(self.konfiguracja.sign_certyfikat_ok)
		self.assertIn("Brak certyfikatu", self.konfiguracja.sign_certyfikat_opis)
		_klucz, p12 = self._p12()
		self._wgraj(p12)
		self.konfiguracja.invalidate_recordset(["sign_certyfikat_ok", "sign_certyfikat_opis"])
		self.assertTrue(self.konfiguracja.sign_certyfikat_ok)
		self.assertIn("01F20A5D352AE590", self.konfiguracja.sign_certyfikat_opis)

	def test_certyfikat_sign_odrzucany(self):
		"""Przy zapisie: certyfikat uwierzytelniający, wygasły, złe hasło, klucz RSA 1024."""
		przypadki = {
			"uwierzytelniający": (self._p12(non_repudiation=False)[1], HASLO),
			"wygasły": (self._p12(dni=(-30, -1))[1], HASLO),
			"złe hasło": (self._p12()[1], "inne-haslo"),
			"RSA 1024": (self._p12(rsa.generate_private_key(public_exponent=65537, key_size=1024))[1], HASLO),
		}
		for opis, (p12, haslo) in przypadki.items():
			with self.subTest(opis), self.assertRaises(ValidationError):
				self._wgraj(p12, haslo)

	def _faktura_offline(self):
		faktura = self.hfb_faktura()
		self._proba_online(faktura, state="error")
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu"})
		faktura.action_issue_ksef_offline()
		return faktura

	def _sprawdz_link(self, faktura, url):
		kod_i = faktura._build_ksef_qr_invoice_url()
		baza, reszta = kod_i.split("/invoice/")
		nip, _data, skrot = reszta.split("/")
		sciezka, podpis = url.rsplit("/", 1)
		self.assertEqual(sciezka, "%s/certificate/Nip/%s/%s/01F20A5D352AE590/%s" % (baza, nip, nip, skrot))
		return sciezka.split("://", 1)[1].encode(), _z_base64url(podpis)

	def test_kod_ii_rsa_pss(self):
		klucz, p12 = self._p12()
		self._wgraj(p12)
		faktura = self._faktura_offline()
		kod_ii = faktura._ksef_kod_ii()
		dane, podpis = self._sprawdz_link(faktura, kod_ii["url"])
		klucz.public_key().verify(podpis, dane, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32),
			hashes.SHA256())
		self.assertTrue(base64.b64decode(kod_ii["img"]).startswith(b"\x89PNG"))

	def test_kod_ii_ecdsa_p1363(self):
		klucz, p12 = self._p12(ec.generate_private_key(ec.SECP256R1()))
		self._wgraj(p12)
		faktura = self._faktura_offline()
		dane, podpis = self._sprawdz_link(faktura, faktura._ksef_kod_ii()["url"])
		self.assertEqual(len(podpis), 64)
		der = encode_dss_signature(int.from_bytes(podpis[:32], "big"), int.from_bytes(podpis[32:], "big"))
		klucz.public_key().verify(der, dane, ec.ECDSA(hashes.SHA256()))

	def test_przyklad_z_dokumentacji(self):
		"""Ścieżka do podpisu jak w kody-qr.md (NIP 1111111111, nr 01F20A5D352AE590, skrót z przykładu)."""
		klucz, p12 = self._p12()
		self._wgraj(p12)
		skrot = "UtQp9Gpc51y-u3xApZjIjgkpZ01js-J8KflSPW8WzIE"
		url = self.konfiguracja._ksef_link_kod_ii("https://qr-test.ksef.mf.gov.pl", "1111111111", "1111111111", skrot)
		sciezka = "qr-test.ksef.mf.gov.pl/certificate/Nip/1111111111/1111111111/01F20A5D352AE590/" + skrot
		self.assertTrue(url.startswith("https://" + sciezka + "/"))
		klucz.public_key().verify(_z_base64url(url.rsplit("/", 1)[1]), sciezka.encode(),
			padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())

	def test_wydruk_faktury_offline(self):
		"""Wydruk faktury offline: KOD I z napisem OFFLINE i KOD II z napisem CERTYFIKAT."""
		_klucz, p12 = self._p12()
		self._wgraj(p12)
		faktura = self._faktura_offline()
		html = self.env["ir.actions.report"]._render_qweb_html("account.report_invoice", faktura.ids)[0].decode()
		self.assertIn("KOD II KSeF", html)
		self.assertIn("CERTYFIKAT", html)
		self.assertIn("OFFLINE", html)
		# 2.47: kody i napisy w tabeli (wkhtmltopdf nie obsługuje flex)
		blok = html[html.index("o_ksef_kody"):]
		blok = blok[:blok.index("</table>")]
		self.assertIn("KOD II KSeF", blok)
		self.assertNotIn("display: flex", blok)
		# 2.48: KOD I z lewej, opis i link pośrodku, KOD II z prawej
		self.assertLess(blok.index("QR KSeF"), blok.index("Zeskanuj"))
		self.assertLess(blok.index("Zeskanuj"), blok.index("KOD II KSeF"))

	def test_wydruk_zatrzymany_bez_certyfikatu(self):
		faktura = self._faktura_offline()
		with self.assertRaises(UserError):
			faktura._ksef_kod_ii()
		with self.assertRaises(Exception):
			self.env["ir.actions.report"]._render_qweb_html("account.report_invoice", faktura.ids)

	def test_wydruk_awaria_calkowita_bez_kodow(self):
		calkowita = self.Zdarzenie.create({"name": "Awaria całkowita", "category": "TOTAL_FAILURE",
			"environment": "production", "start": "2026-11-01 00:00:00"})
		faktura = self.hfb_faktura()
		self._proba_online(faktura, state="error")
		faktura.write({"ksef_offline_mode": "calkowita", "ksef_offline_reason": "Awaria całkowita",
			"ksef_latarnia_zdarzenie_id": calkowita.id})
		faktura.action_issue_ksef_offline()
		html = self.env["ir.actions.report"]._render_qweb_html("account.report_invoice", faktura.ids)[0].decode()
		self.assertNotIn("QR KSeF", html)

	def test_kreator_pokazuje_stan_certyfikatu(self):
		faktura = self.hfb_faktura()
		kreator = self._kreator(faktura)
		self.assertFalse(kreator.certyfikat_ok)
		_klucz, p12 = self._p12()
		self._wgraj(p12)
		self.assertTrue(self._kreator(faktura).certyfikat_ok)

	def test_wydruk_ksef_z_xml_offline(self):
		"""Faktura KSeF (z XML) dla faktury offline: załącznik KSeF-OFFLINE-<numer>, OFFLINE i oba kody (2.48)."""
		_klucz, p12 = self._p12()
		self._wgraj(p12)
		faktura = self._faktura_offline()
		akcja = faktura.action_preview_ksef_pdf()
		self.assertEqual(akcja["type"], "ir.actions.act_url")
		nazwa = ("KSeF-OFFLINE-%s.pdf" % faktura.name).replace("/", "_")
		zalacznik = self.env["ir.attachment"].search([("res_model", "=", "account.move"),
			("res_id", "=", faktura.id), ("name", "=", nazwa)])
		self.assertEqual(len(zalacznik), 1)
		tresc = getattr(zalacznik.raw, "content", zalacznik.raw).decode()
		for tekst in ("OFFLINE", "Faktura wystawiona w trybie offline KSeF", "QR KSeF", "KOD II KSeF", "CERTYFIKAT"):
			self.assertIn(tekst, tresc)
		self.assertEqual(faktura.action_preview_ksef_pdf()["url"], akcja["url"])  # drugi raz ten sam plik

	def test_wydruk_ksef_z_xml_offline_bez_certyfikatu(self):
		faktura = self._faktura_offline()
		with self.assertRaises(UserError):
			faktura.action_preview_ksef_pdf()

	def test_przycisk_faktura_ksef_dla_offline(self):
		widok = self.env.ref("hfb_xmlmap_exporter.view_move_form_ksef_preview")
		self.assertIn("ksef_issue_mode == 'offline' and ksef_invoice_hash", widok.arch_db)


# Dziedziczymy przygotowanie i pomocnicze metody TestTrybOffline, ale nie jego testy (nie uruchamiać ich drugi raz)
for _nazwa in [n for n in vars(TestTrybOffline) if n.startswith("test_") and n not in vars(TestKodII)]:
	setattr(TestKodII, _nazwa, None)
