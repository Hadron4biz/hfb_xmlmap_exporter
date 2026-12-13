from odoo.tests import Form, tagged

from ..common import KsefTestCommon, SZABLON_UNIWERSALNY


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestSzablonProvidera(KsefTestCommon):
	"""Szablon eksportu z konfiguracji providera ('Domyślny szablon') trafia na faktury sprzedaży."""

	def _faktura_bez_szablonu(self, move_type="out_invoice", **wartosci):
		return self.env["account.move"].create({
			"move_type": move_type,
			"partner_id": self.klient.id,
			"invoice_date": "2026-11-02",
			"invoice_line_ids": [(0, 0, {"product_id": self.produkt.id, "quantity": 1, "price_unit": 10.0})],
			**wartosci,
		})

	def test_bez_providera_brak_szablonu(self):
		self.assertFalse(self._faktura_bez_szablonu().xml_export_template_id)

	def test_nowa_faktura_dostaje_szablon_providera(self):
		self.hfb_provider_eksportu()
		self.assertEqual(self._faktura_bez_szablonu().xml_export_template_id, self.szablony["VAT"])

	def test_formularz_nowej_faktury_pokazuje_szablon(self):
		"""Przycisk Nowa: szablon widoczny w formularzu przed zapisem (wartość domyślna)."""
		self.hfb_provider_eksportu()
		form = Form(self.env["account.move"].with_context(default_move_type="out_invoice"))
		self.assertEqual(form.xml_export_template_id, self.szablony["VAT"])
		form.partner_id = self.klient
		with form.invoice_line_ids.new() as linia:
			linia.product_id = self.produkt
		self.assertEqual(form.save().xml_export_template_id, self.szablony["VAT"])

	def test_formularz_noty_bez_szablonu(self):
		self.hfb_provider_eksportu()
		form = Form(self.env["account.move"].with_context(default_move_type="out_refund"))
		self.assertFalse(form.xml_export_template_id)

	def test_jawny_szablon_nie_jest_nadpisywany(self):
		self.hfb_provider_eksportu()
		inny = self._hfb_wczytaj_szablon(SZABLON_UNIWERSALNY)
		faktura = self._faktura_bez_szablonu(xml_export_template_id=inny.id)
		self.assertEqual(faktura.xml_export_template_id, inny)

	def test_nota_i_zakup_bez_szablonu(self):
		"""Nota korygująca (out_refund, np. RFV z korekty) i faktura zakupu nie są wysyłane do KSeF."""
		self.hfb_provider_eksportu()
		self.assertFalse(self._faktura_bez_szablonu("out_refund").xml_export_template_id)
		self.assertFalse(self._faktura_bez_szablonu("in_invoice").xml_export_template_id)

	def test_provider_innej_firmy_pomijany(self):
		provider = self.hfb_provider_eksportu()
		inna = self.setup_other_company(name="Inna firma")["company"]
		provider.sudo().company_id = inna
		self.assertFalse(self._faktura_bez_szablonu().xml_export_template_id)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestKreatorCertyfikatow(KsefTestCommon):
	"""
	Kreator „Importuj certyfikaty” (2.57): AUTH (wymagany) i OFFLINE/SIGN do KOD II (opcjonalny), jedno hasło .p12,
	bez wyboru backendu. Typ certyfikatu po keyUsage (ksef-docs certyfikaty-KSeF.md): Authentication – Digital
	Signature, Offline – Non-Repudiation.
	"""

	HASLO_P12 = "test-haslo-p12"		# wartość testowa

	def setUp(self):
		super().setUp()
		self.konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF kreator", "code": "ksef_kreator", "auth_type": "certificate", "api_backend": "java",
		})

	@staticmethod
	def _pem(offline=False, dni=(-1, 365), identyfikator=None, p12=None):
		"""Para (klucz PEM, certyfikat PEM) w base64 – certyfikat testowy typu Authentication albo Offline."""
		import base64
		import datetime
		from cryptography import x509
		from cryptography.hazmat.primitives import hashes, serialization
		from cryptography.hazmat.primitives.asymmetric import ec
		from cryptography.x509.oid import NameOID
		klucz = ec.generate_private_key(ec.SECP256R1())
		atrybuty = [x509.NameAttribute(NameOID.COMMON_NAME, "Test %s" % ("Offline" if offline else "Auth"))]
		if identyfikator:
			atrybuty.append(x509.NameAttribute(NameOID.SERIAL_NUMBER, identyfikator))
		nazwa = x509.Name(atrybuty)
		teraz = datetime.datetime.now(datetime.timezone.utc)
		cert = (x509.CertificateBuilder().subject_name(nazwa).issuer_name(nazwa).public_key(klucz.public_key())
			.serial_number(x509.random_serial_number())
			.not_valid_before(teraz + datetime.timedelta(days=dni[0]))
			.not_valid_after(teraz + datetime.timedelta(days=dni[1]))
			.add_extension(x509.KeyUsage(digital_signature=not offline, content_commitment=offline,
				key_encipherment=False, data_encipherment=False, key_agreement=False, key_cert_sign=False,
				crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
			.sign(klucz, hashes.SHA256()))
		if p12:		# gotowy plik .p12 z hasłem p12
			from cryptography.hazmat.primitives.serialization import pkcs12
			return pkcs12.serialize_key_and_certificates(b"ksef", klucz, cert, None,
				serialization.BestAvailableEncryption(p12.encode()))
		klucz_pem = klucz.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
			serialization.NoEncryption())
		return (base64.b64encode(klucz_pem).decode(),
			base64.b64encode(cert.public_bytes(serialization.Encoding.PEM)).decode())

	def _kreator(self, auth=None, sign=None, **wartosci):
		auth = auth or self._pem()
		vals = {"config_id": self.konfiguracja.id, "auth_key_file": auth[0], "auth_cert_file": auth[1],
			"p12_password": self.HASLO_P12, **wartosci}
		if sign:
			vals.update({"sign_key_file": sign[0], "sign_cert_file": sign[1]})
		return self.env["ksef.certificate.import.wizard"].create(vals)

	def test_bez_wyboru_backendu(self):
		pola = self.env["ksef.certificate.import.wizard"]._fields
		for pole in ("api_backend", "p12_password_confirm", "overwrite_existing", "state", "validation_log"):
			self.assertNotIn(pole, pola)

	def test_formularz_tylko_import_i_odrzuc(self):
		from lxml import etree
		arch = self.env["ksef.certificate.import.wizard"].get_view(view_type="form")["arch"]
		przyciski = etree.fromstring(arch).xpath("//button")
		self.assertEqual([b.get("string") for b in przyciski], ["Import", "Odrzuć"])
		self.assertEqual(przyciski[0].get("name"), "action_import")
		self.assertEqual(przyciski[1].get("special"), "cancel")
		self.assertEqual([g.get("string") for g in etree.fromstring(arch).xpath("//sheet/group[@string]")],
			["Certyfikat AUTH – uwierzytelnienie (wymagany)", "Certyfikat OFFLINE (SIGN) – do KOD II (opcjonalny)",
			"Plik .p12"])

	def test_walidacja_plikow(self):
		from odoo.exceptions import UserError
		kreator = self._kreator()
		kreator._validate_required_files()
		self.assertFalse(kreator._z_certyfikatem_sign())
		kreator.sign_cert_file = self._pem(offline=True)[1]
		with self.assertRaisesRegex(UserError, "OFFLINE"):
			kreator._validate_required_files()
		kreator.sign_cert_file = False
		kreator.p12_password = "abc"
		with self.assertRaisesRegex(UserError, "4 znaki"):
			kreator._validate_required_files()

	def test_import_auth_zostawia_offline_i_backend(self):
		"""Import samego AUTH nie usuwa certyfikatu OFFLINE i nie zmienia backendu (przed 2.57 – czyścił SIGN)."""
		self._kreator(sign=self._pem(offline=True)).action_import()
		offline = self.konfiguracja.sign_keystore_p12
		self.assertTrue(offline)
		self._kreator().action_import()
		self.assertEqual(self.konfiguracja.sign_keystore_p12, offline)
		self.assertTrue(self.konfiguracja.auth_keystore_p12)
		self.assertEqual(self.konfiguracja.api_backend, "java")
		self.assertIn("certyfikat AUTH", self.konfiguracja.message_ids[0].body)

	def test_import_z_offline(self):
		wynik = self._kreator(sign=self._pem(offline=True)).action_import()
		self.assertEqual(wynik["params"]["next"]["type"], "ir.actions.act_window_close")
		self.konfiguracja.invalidate_recordset(["sign_certyfikat_ok"])
		self.assertTrue(self.konfiguracja.sign_certyfikat_ok)
		self.assertEqual(self.konfiguracja.sudo().auth_keystore_password, self.HASLO_P12)
		self.assertEqual(self.konfiguracja.sudo().sign_keystore_password, self.HASLO_P12)
		self.assertIn("OFFLINE", self.konfiguracja.message_ids[0].body)

	def test_zamienione_certyfikaty(self):
		from odoo.exceptions import UserError
		# assertRaises w testach Odoo cofa zmiany do punktu zapisu - konfiguracja zostaje bez certyfikatów
		with self.assertRaises(UserError) as blad:
			self._kreator(auth=self._pem(offline=True)).action_import()
		self.assertIn("Digital Signature", str(blad.exception))
		with self.assertRaises(UserError) as blad:
			self._kreator(sign=self._pem()).action_import()
		self.assertIn("typu Offline", str(blad.exception))
		self.assertFalse(self.konfiguracja.auth_keystore_p12)

	def test_wygasly_auth(self):
		from odoo.exceptions import UserError
		with self.assertRaisesRegex(UserError, "wygasł"):
			self._kreator(auth=self._pem(dni=(-30, -1))).action_import()

	# Dane certyfikatów w konfiguracji - informacyjnie (2.58)

	def _odswiez(self):
		self.konfiguracja.invalidate_recordset()

	def test_dane_certyfikatu_brak(self):
		self.assertEqual(self.konfiguracja.auth_certyfikat_stan, "brak")
		self.assertEqual(self.konfiguracja.sign_certyfikat_stan, "brak")
		self.assertIn("Brak wgranego certyfikatu", self.konfiguracja.auth_certyfikat_info)

	def test_dane_certyfikatu_po_imporcie(self):
		self._kreator(auth=self._pem(identyfikator="TINPL-1234563218"), sign=self._pem(offline=True)).action_import()
		self._odswiez()
		k = self.konfiguracja
		self.assertEqual((k.auth_certyfikat_stan, k.sign_certyfikat_stan), ("ok", "ok"))
		self.assertIn("alert-success", k.auth_certyfikat_info)
		for tekst in ("Authentication", "Test Auth", "EC P-256", "Numer seryjny"):
			self.assertIn(tekst, k.auth_certyfikat_info)
		self.assertIn("Offline", k.sign_certyfikat_info)
		self.assertEqual(k.sudo().auth_certyfikat_identyfikator, "TINPL-1234563218")
		self.assertFalse(k.sudo().sign_certyfikat_identyfikator)

	def test_dane_certyfikatu_wygasa(self):
		self._kreator(auth=self._pem(dni=(-1, 10))).action_import()
		self._odswiez()
		self.assertEqual(self.konfiguracja.auth_certyfikat_stan, "wygasa")
		self.assertIn("alert-warning", self.konfiguracja.auth_certyfikat_info)
		self.assertIn("wygasa za", self.konfiguracja.auth_certyfikat_info)

	def test_dane_certyfikatu_zly_typ_i_haslo(self):
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "auth.p12", "raw": self._pem(offline=True, p12="haslo-1")})
		self.konfiguracja.sudo().write({"auth_keystore_p12": zalacznik.id, "auth_keystore_password": "haslo-1"})
		self._odswiez()
		self.assertEqual(self.konfiguracja.auth_certyfikat_stan, "blad")
		self.assertIn("typu Offline", self.konfiguracja.auth_certyfikat_info)
		self.konfiguracja.sudo().auth_keystore_password = "zle-haslo"
		self._odswiez()
		self.assertEqual(self.konfiguracja.auth_certyfikat_stan, "blad")
		self.assertIn("złe hasło", self.konfiguracja.auth_certyfikat_info)

	def test_dane_certyfikatu_jak_w_formularzu(self):
		"""Klient WWW Odoo 18/19 czyta formularz z bin_size=True - podgląd i kontrola Offline czytają mimo to plik (2.59)."""
		self._kreator(sign=self._pem(offline=True)).action_import()
		self._odswiez()
		formularz = self.konfiguracja.with_context(bin_size=True)
		wynik = formularz.read(["auth_certyfikat_stan", "sign_certyfikat_stan", "sign_certyfikat_ok"])[0]
		self.assertEqual((wynik["auth_certyfikat_stan"], wynik["sign_certyfikat_stan"]), ("ok", "ok"))
		self.assertTrue(wynik["sign_certyfikat_ok"])

	def test_dane_certyfikatu_plik_nie_p12(self):
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "auth.p12", "raw": b"to nie jest certyfikat"})
		self.konfiguracja.sudo().write({"auth_keystore_p12": zalacznik.id, "auth_keystore_password": "haslo-1"})
		self._odswiez()
		self.assertEqual(self.konfiguracja.auth_certyfikat_stan, "blad")
		self.assertIn("nie jest plikiem .p12", self.konfiguracja.auth_certyfikat_info)

	def test_identyfikator_tylko_dla_administratora(self):
		pola = self.env["communication.provider.ksef"]._fields
		for pole in ("auth_certyfikat_identyfikator", "sign_certyfikat_identyfikator"):
			self.assertEqual(pola[pole].groups, "base.group_system")

	def test_podpowiedz_backendu_bez_xades_tylko_w_javie(self):
		"""Podpis XAdES robi także Python - podpowiedź pola nie może twierdzić inaczej."""
		pole = self.env["communication.provider.ksef"]._fields["use_python_http"]
		self.assertNotIn("XAdES signing", pole.help)
		self.assertNotIn("wymaga dwóch", pole.help.lower())


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestFormularzKonfiguracjiKsef(KsefTestCommon):
	"""Zakładki konfiguracji KSeF (2.57) i zaślepka uprawnień tokenu (open-api.json, TokenPermissionType)."""

	def test_kolejnosc_zakladek(self):
		from lxml import etree
		arch = self.env["communication.provider.ksef"].get_view(view_type="form")["arch"]
		zakladki = [p.get("string") for p in etree.fromstring(arch).xpath("//notebook/page")]
		for typ in ("Token", "Certyfikat Podstawowy"):
			self.assertLess(zakladki.index(typ), zakladki.index("Tryb Offline"))
		self.assertEqual(zakladki.index("Konfiguracja importu"), zakladki.index("Tryb Offline") + 1)
		self.assertNotIn("Sesja KSeF v2", zakladki)		# usunięta w 2.58

	def test_uprawnienia_tokenu(self):
		"""Uprawnienia tokenu zapisywane z odpowiedzi KSeF (#30; dawniej zaznaczane ręcznie)."""
		konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF token", "code": "ksef_token", "auth_type": "ksef_token",
		})
		self.assertEqual(konfiguracja._ksef_token_uprawnienia(), [])
		konfiguracja._ksef_token_zapisz({"status": {"code": "Active"}, "requestedPermissions": [
			{"code": "InvoiceWrite"}, {"code": "Introspection"}]})
		self.assertEqual(konfiguracja._ksef_token_uprawnienia(), ["InvoiceWrite", "Introspection"])


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestNazwaXetBase(KsefTestCommon):
	"""
	Moduł nazywa się „XET Base”: menu główne i podpis aplikacji w XML FA(3)
	(Naglowek/SystemInfo = „Odoo XET Base”). Szablony zaimportowane wcześniej z dawną stałą
	„Aplikacja Podatnika Odoo” aktualizuje migracja 2.30; wartości zmienione przez wdrożeniowca zostają.
	"""

	def test_menu_glowne_xet_base(self):
		self.assertEqual(self.env.ref("hfb_xmlmap_exporter.menu_xml_export_root").name, "XET Base")

	def test_szablon_podpisuje_xml_odoo_xet_base(self):
		wezly = self.szablony["VAT"].node_ids.filtered(lambda w: w.name == "SystemInfo")
		self.assertEqual(wezly.mapped("value_constant"), ["Odoo XET Base"])

	def test_aktualizacja_dawnego_podpisu(self):
		wezly = self.env["xml.export.node"].sudo().search([("name", "=", "SystemInfo")])
		self.assertTrue(wezly)
		dawny, wlasny = wezly[0], wezly[1:2]
		dawny.value_constant = "Aplikacja Podatnika Odoo"
		if wlasny:
			wlasny.value_constant = "Mój system"
		zmienione = self.env["xml.export.node"]._xet_aktualizuj_podpis_systeminfo()
		self.assertIn(dawny, zmienione)
		self.assertEqual(dawny.value_constant, "Odoo XET Base")
		if wlasny:
			self.assertEqual(wlasny.value_constant, "Mój system")
