"""2.204 (#48): kreator „Import schematu XSD” – plik XSD → szablon XET.

Bez sieci: pobieranie (_download_xsd) zastępowane plikami z tests/data/xsd/.
"""
import socket
from unittest.mock import patch

from lxml import etree

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from odoo.addons.hfb_xmlmap_exporter.wizard import wizard_xsd_schema

from ..common import KsefTestCommon, binarne
from . import test_import_xsd as import_xsd

FA_RR_XSD = import_xsd.FA_RR_XSD
_plik_testowy = import_xsd._plik_testowy
_surowe = import_xsd._surowe

UBL_MINI_BAZA = "https://example.test/ubl-mini/"


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestKreatorImportuXsd(KsefTestCommon):

	def setUp(self):
		super().setUp()
		# kreator jest dla grupy „Szablony XET”
		self.env.user.group_ids += self.env.ref("hfb_xmlmap_exporter.group_xml_export_admin")
		self.pobrane = []

		def pobierz(model, url):
			self.pobrane.append(url)
			if url.startswith(UBL_MINI_BAZA):
				sciezka = "ubl-mini/" + url[len(UBL_MINI_BAZA):]
				raw = _plik_testowy(sciezka)
				return raw, url, etree.fromstring(raw)
			raise UserError("brak sieci w testach: %s" % url)

		self.patch(type(self.env["xml.xsd.schema.wizard"]), "_download_xsd", pobierz)

	def _kreator(self, nazwa, raw, **wartosci):
		return self.env["xml.xsd.schema.wizard"].create(dict({
			"xsd_file": binarne(raw),
			"xsd_filename": nazwa,
		}, **wartosci))

	def _utworz(self, kreator):
		kreator.action_analyze()
		akcja = kreator.action_create_template()
		return self.env["xml.export.template"].browse(akcja["res_id"])

	def _stany(self, kreator):
		return {linia.name: linia.state for linia in kreator.line_ids}

	def _fa3(self):
		vat = self.szablony["VAT"].sudo()
		return vat.xsd_attachment_id.name, _surowe(vat.xsd_attachment_id)

	# ------------------------------------------------------------------
	def test_fa3_pliki_z_bazy_i_struktura_jak_import(self):
		nazwa, raw = self._fa3()
		kreator = self._kreator(nazwa, raw)
		kreator.action_analyze()
		self.assertEqual(kreator.state, "ready")
		self.assertEqual(kreator.root_tag, "Faktura")
		self.assertEqual(
			self._stany(kreator),
			{
				"StrukturyDanych_v10-0E.xsd": "database",
				"ElementarneTypyDanych_v10-0E.xsd": "database",
				"KodyKrajow_v10-0E.xsd": "database",
			},
		)
		self.assertEqual(self.pobrane, [])
		self.assertIn("import pełny", kreator.estimated_nodes)
		self.assertRegex(kreator.name, r"^odoo-[\d.]+-fa-3-invoice-1\.0\.0$")

		szablon = self._utworz(kreator)
		self.assertEqual(szablon.root_tag, "Faktura")
		self.assertEqual(szablon.namespace, kreator.target_namespace)
		self.assertEqual(len(szablon.xsd_type_attachment_ids), 3)
		self.assertTrue(szablon.xsd_type_ids)
		self.assertTrue(szablon._is_valid_template_name(szablon.name))
		# ta sama struktura co import z formularza szablonu (wzorzec 2.200)
		self.assertTekstZgodnyZeWzorcem("import_xsd_fa3_struktura", import_xsd.TestImportXsd._opis_struktury(szablon))

	def test_fa_rr_nazwa_i_struktura(self):
		kreator = self._kreator(FA_RR_XSD, _plik_testowy(FA_RR_XSD), doc_direction="in_invoice")
		szablon = self._utworz(kreator)
		self.assertRegex(szablon.name, r"^odoo-20\.0-fa_rr-1-bill-1\.0\.0$")
		self.assertEqual(szablon.doc_direction, "in_invoice")
		self.assertTekstZgodnyZeWzorcem("import_xsd_fa_rr_struktura", import_xsd.TestImportXsd._opis_struktury(szablon))

	def test_sciezki_wzgledne_z_katalogu_zrodel(self):
		self.patch(wizard_xsd_schema, "XSD_SOURCE_CATALOG", {"urn:test:dokument": UBL_MINI_BAZA})
		kreator = self._kreator("dokument.xsd", _plik_testowy("ubl-mini/dokument.xsd"))
		kreator.action_analyze()
		self.assertEqual(self._stany(kreator), {"cac.xsd": "downloaded", "cbc.xsd": "downloaded"})
		self.assertEqual(
			sorted(self.pobrane),
			[UBL_MINI_BAZA + "bazowe/cac.xsd", UBL_MINI_BAZA + "bazowe/cbc.xsd"],
		)
		szablon = self._utworz(kreator)
		self.assertEqual(
			sorted(szablon.node_ids.mapped("xpath")),
			sorted([
				"Dokument", "Dokument/ID", "Dokument/Strona", "Dokument/Strona/Nazwa",
				"Dokument/Kwota", "Dokument/Kwota/currencyID",
			]),
		)

	def test_brakujace_pliki_i_wczytanie(self):
		kreator = self._kreator("dokument.xsd", _plik_testowy("ubl-mini/dokument.xsd"))
		kreator.action_analyze()
		self.assertEqual(self._stany(kreator), {"cac.xsd": "missing", "cbc.xsd": "missing"})
		self.assertEqual(kreator.missing_count, 2)

		zalaczniki = self.env["ir.attachment"].create([
			{"name": "cac.xsd", "raw": _plik_testowy("ubl-mini/bazowe/cac.xsd")},
			{"name": "cbc.xsd", "raw": _plik_testowy("ubl-mini/bazowe/cbc.xsd")},
		])
		kreator.extra_file_ids = [(6, 0, zalaczniki.ids)]
		kreator.action_analyze()
		self.assertEqual(self._stany(kreator), {"cac.xsd": "uploaded", "cbc.xsd": "uploaded"})
		szablon = self._utworz(kreator)
		self.assertEqual(len(szablon.node_ids), 6)

	def test_brak_pliku_nie_blokuje_szablonu(self):
		"""Brakujące pliki: szablon z dostępną częścią struktury i komunikatem w historii."""
		kreator = self._kreator("dokument.xsd", _plik_testowy("ubl-mini/dokument.xsd"))
		szablon = self._utworz(kreator)
		self.assertEqual(szablon.node_ids.mapped("xpath"), ["Dokument"])
		notatki = " ".join(szablon.message_ids.mapped("body"))
		self.assertIn("brak", notatki)
		self.assertIn("cbc:ID", notatki)

	def test_niepoprawny_plik(self):
		kreator = self._kreator("x.xsd", b"<a/>")
		with self.assertRaises(UserError):
			kreator.action_analyze()

	def test_utworzenie_wymaga_analizy(self):
		nazwa, raw = self._fa3()
		kreator = self._kreator(nazwa, raw, name="odoo-20.0-fa-3-invoice-1.0.0")
		with self.assertRaises(UserError):
			kreator.action_create_template()

	# ------------------------------------------------------------------
	# Uprawnienia: grupa „Szablony XET” (Administrator szablonów XET)
	# ------------------------------------------------------------------
	def _uzytkownik(self, grupy):
		return self.env["res.users"].create({
			"name": "Test kreatora XSD",
			"login": "test-kreator-xsd-%s" % len(grupy),
			"group_ids": [(6, 0, [self.env.ref(g).id for g in grupy])],
		})

	def test_uprawnienia_szablony_xet(self):
		uzytkownik = self._uzytkownik(["base.group_user", "hfb_xmlmap_exporter.group_xml_export_admin"])
		nazwa, raw = self._fa3()
		kreator = self.env["xml.xsd.schema.wizard"].with_user(uzytkownik).create({
			"xsd_file": binarne(raw),
			"xsd_filename": nazwa,
		})
		szablon = self._utworz(kreator)
		self.assertTrue(szablon.node_ids)
		self.assertTrue(szablon.xsd_type_ids)

	def test_bez_grupy_brak_dostepu(self):
		uzytkownik = self._uzytkownik(["base.group_user"])
		with self.assertRaises(AccessError):
			self.env["xml.xsd.schema.wizard"].with_user(uzytkownik).create({
				"xsd_filename": "x.xsd",
			})

	assertTekstZgodnyZeWzorcem = import_xsd.TestImportXsd.assertTekstZgodnyZeWzorcem


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestKreatorAktualizacjaSzablonu(KsefTestCommon):
	"""2.205 (#48): „Aktualizuj szablon” – nowa struktura z XSD, mapowania wg ścieżki."""

	def setUp(self):
		super().setUp()
		self.env.user.group_ids += self.env.ref("hfb_xmlmap_exporter.group_xml_export_admin")

	def _aktualizuj(self, szablon, nazwa, raw, zalezne=None):
		akcja = szablon.action_open_xsd_schema_wizard()
		kreator = self.env["xml.xsd.schema.wizard"].with_context(akcja["context"]).create({
			"xsd_file": binarne(raw),
			"xsd_filename": nazwa,
		})
		self.assertEqual(kreator.template_id, szablon)
		if zalezne:
			kreator.extra_file_ids = [(6, 0, self.env["ir.attachment"].create([
				{"name": n, "raw": r} for n, r in zalezne
			]).ids)]
		kreator.action_analyze()
		self.assertEqual(kreator.name, szablon.name)
		wynik = kreator.action_create_template()
		self.assertEqual(wynik["res_id"], szablon.id)
		return kreator

	def _notatka(self, szablon):
		return szablon.message_ids.sorted("id")[-1].body or ""

	def test_fa3_tym_samym_schematem_xml_bez_zmian(self):
		"""Szablon FA(3) z modułu zaktualizowany własnym XSD – XML faktury jak we wzorcu."""
		szablon = self.szablony["VAT"].sudo()
		przed = set(szablon.node_ids.mapped("xpath"))
		self._aktualizuj(szablon, szablon.xsd_attachment_id.name, _surowe(szablon.xsd_attachment_id))
		po = set(szablon.node_ids.mapped("xpath"))
		self.assertEqual(sorted(przed - po), [], "węzły szablonu spoza XSD zostały usunięte")
		self.assertIn("w tym z mapowaniem: 0", self._notatka(szablon))
		self.assertXmlZgodnyZeWzorcem("vat_jedna_pozycja", self.hfb_xml(self.hfb_faktura(pozycje=((1, 100.0),))))

	def _ubl_mini(self, dokument=None):
		zalezne = [
			("cac.xsd", _plik_testowy("ubl-mini/bazowe/cac.xsd")),
			("cbc.xsd", _plik_testowy("ubl-mini/bazowe/cbc.xsd")),
		]
		kreator = self.env["xml.xsd.schema.wizard"].create({
			"xsd_file": binarne(dokument or _plik_testowy("ubl-mini/dokument.xsd")),
			"xsd_filename": "dokument.xsd",
			"extra_file_ids": [(6, 0, self.env["ir.attachment"].create([
				{"name": n, "raw": r} for n, r in zalezne
			]).ids)],
		})
		kreator.action_analyze()
		return self.env["xml.export.template"].browse(kreator.action_create_template()["res_id"]), zalezne

	def test_mapowania_przeniesione_i_lista_usunietych(self):
		szablon, zalezne = self._ubl_mini()
		wezly = {n.xpath: n for n in szablon.node_ids}
		wezly["Dokument/ID"].write({"value_source": "constant", "value_constant": "FV/1", "emit_empty": "never"})
		wezly["Dokument/Kwota"].write({"value_source": "constant", "value_constant": "10.00"})
		stare_id = wezly["Dokument/ID"].id

		# nowa wersja schematu: bez Kwota
		nowy = _plik_testowy("ubl-mini/dokument.xsd").replace(
			b'\n\t\t\t<xsd:element ref="cbc:Kwota" minOccurs="0"/>', b"")
		self.assertNotIn(b"Kwota", nowy)
		self._aktualizuj(szablon, "dokument.xsd", nowy, zalezne)

		wezly = {n.xpath: n for n in szablon.node_ids}
		self.assertNotIn("Dokument/Kwota", wezly)
		self.assertNotEqual(wezly["Dokument/ID"].id, stare_id)
		self.assertEqual(
			(wezly["Dokument/ID"].value_source, wezly["Dokument/ID"].value_constant, wezly["Dokument/ID"].emit_empty),
			("constant", "FV/1", "never"),
		)
		notatka = self._notatka(szablon)
		self.assertIn("Przeniesione mapowania: 1", notatka)
		self.assertIn("Dokument/Kwota – constant", notatka)
		self.assertNotIn("currencyID –", notatka)
		self.assertEqual(_surowe(szablon.xsd_attachment_id), nowy)
		self.assertEqual(sorted(szablon.xsd_type_attachment_ids.mapped("name")), ["cac.xsd", "cbc.xsd"])

	def test_aktualizacja_zachowuje_rozwiniete_galezie(self):
		"""Import ograniczony: węzły rozwinięte przed aktualizacją są rozwijane ponownie."""
		self.patch(type(self.env["xml.export.template"]), "_XSD_IMPORT_FULL_MAX_NODES", 3)
		self.patch(type(self.env["xml.export.template"]), "_XSD_IMPORT_LIMITED_LEVELS", 1)
		szablon, zalezne = self._ubl_mini()
		strona = szablon.node_ids.filtered(lambda n: n.xpath == "Dokument/Strona")
		strona.action_expand_xsd_node()
		nazwa = szablon.node_ids.filtered(lambda n: n.xpath == "Dokument/Strona/Nazwa")
		nazwa.write({"value_source": "constant", "value_constant": "ACME"})

		self._aktualizuj(szablon, "dokument.xsd", _plik_testowy("ubl-mini/dokument.xsd"), zalezne)
		nazwa = szablon.node_ids.filtered(lambda n: n.xpath == "Dokument/Strona/Nazwa")
		self.assertEqual(nazwa.value_constant, "ACME")
		self.assertIn("w tym z mapowaniem: 0", self._notatka(szablon))

	def test_przycisk_tylko_dla_szablony_xet(self):
		uzytkownik = self.env["res.users"].create({
			"name": "Bez szablonów",
			"login": "test-bez-szablonow-xet",
			"group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
		})
		with self.assertRaises(AccessError):
			self.env["xml.xsd.schema.wizard"].with_user(uzytkownik).with_context(
				default_template_id=self.szablony["VAT"].id,
			).create({"xsd_filename": "x.xsd"})


class _Odpowiedz:
	"""Atrapa odpowiedzi requests (stream)."""

	def __init__(self, status=200, tresc=b"", naglowki=None):
		self.status_code = status
		self.ok = 200 <= status < 300
		self.headers = naglowki or {}
		self._tresc = tresc

	def iter_content(self, chunk_size=1):
		for i in range(0, len(self._tresc), chunk_size):
			yield self._tresc[i:i + chunk_size]

	def close(self):
		pass


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestKreatorPobieranieXsd(KsefTestCommon):
	"""2.214 (#48): zabezpieczenia pobierania plików zależnych w kreatorze „Import schematu XSD”
	(utrwalenie przed przeniesieniem z usuwanego kreatora pobierania XSD)."""

	XSD = b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"/>'

	def setUp(self):
		super().setUp()
		self.kreator = self.env["xml.xsd.schema.wizard"]
		publiczny = [(2, 1, 6, "", ("93.184.216.34", 443))]
		self.patch(socket, "getaddrinfo", lambda *a, **k: publiczny)

	def test_xml_i_xs_schema(self):
		self.assertEqual(etree.QName(self.kreator._parse_xsd(self.XSD, "a.xsd")).localname, "schema")
		with self.assertRaisesRegex(UserError, "nie jest poprawnym XML"):
			self.kreator._parse_xsd(b"<a>", "a.xsd")
		with self.assertRaisesRegex(UserError, "xs:schema"):
			self.kreator._parse_xsd(b"<a/>", "a.xsd")

	def test_tylko_http_bez_logowania(self):
		with self.assertRaisesRegex(UserError, "http://"):
			self.kreator._download("ftp://example.test/a.xsd")
		with self.assertRaisesRegex(UserError, "danych logowania"):
			self.kreator._download("https://u:p@example.test/a.xsd")

	def test_siec_prywatna_niedozwolona(self):
		for adres in ("127.0.0.1", "10.1.2.3", "192.168.1.1", "169.254.1.1"):
			self.patch(socket, "getaddrinfo", lambda *a, ip=adres, **k: [(2, 1, 6, "", (ip, 443))])
			with self.assertRaisesRegex(UserError, "niedozwolonej sieci"):
				self.kreator._download("https://example.test/a.xsd")

	def test_pobranie_przekierowania_i_limit_rozmiaru(self):
		with patch("requests.get", return_value=_Odpowiedz(tresc=self.XSD)):
			tresc, root = self.kreator._download("https://example.test/a.xsd")
		self.assertEqual(tresc, self.XSD)
		self.assertEqual(etree.QName(root).localname, "schema")
		petla = _Odpowiedz(302, naglowki={"Location": "/b.xsd"})
		with patch("requests.get", return_value=petla), self.assertRaisesRegex(UserError, "limit przekierowań"):
			self.kreator._download("https://example.test/a.xsd")
		duzy = _Odpowiedz(naglowki={"Content-Length": str(11 * 1024 * 1024)})
		with patch("requests.get", return_value=duzy), self.assertRaisesRegex(UserError, "10 MB"):
			self.kreator._download("https://example.test/a.xsd")
		bez_naglowka = _Odpowiedz(tresc=b" " * (10 * 1024 * 1024 + 1))
		with patch("requests.get", return_value=bez_naglowka), self.assertRaisesRegex(UserError, "10 MB"):
			self.kreator._download("https://example.test/a.xsd")
		with patch("requests.get", return_value=_Odpowiedz(404)), self.assertRaisesRegex(UserError, "HTTP 404"):
			self.kreator._download("https://example.test/a.xsd")



@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestStaryImportXsdUsuniety(KsefTestCommon):
	"""2.214 (#48): stary przebieg importu XSD usunięty – szablon z XSD tylko kreatorem „Import schematu XSD”."""

	assertTekstZgodnyZeWzorcem = import_xsd.TestImportXsd.assertTekstZgodnyZeWzorcem

	def setUp(self):
		super().setUp()
		self.env.user.group_ids += self.env.ref("hfb_xmlmap_exporter.group_xml_export_admin")

		def bez_sieci(model, url):
			raise UserError("brak sieci w testach: %s" % url)

		self.patch(type(self.env["xml.xsd.schema.wizard"]), "_download_xsd", bez_sieci)

	def test_modele_menu_i_przyciski_usuniete(self):
		for model in ("xml.template.name.wizard", "xml.template.xsd.upload.wizard",
				"xml.xsd.import.wizard", "xml.xsd.import.line"):
			self.assertNotIn(model, self.env)
		for xmlid in ("hfb_xmlmap_exporter.menu_xml_template_name_wizard",
				"hfb_xmlmap_exporter.action_xml_template_name_wizard",
				"hfb_xmlmap_exporter.action_xml_template_xsd_upload_wizard"):
			self.assertFalse(self.env.ref(xmlid, raise_if_not_found=False), xmlid)
		arch = self.env["xml.export.template"].get_view(
			self.env.ref("hfb_xmlmap_exporter.view_xml_export_template_form").id, "form")["arch"]
		for przycisk in ("action_open_xsd_upload_wizard", "action_import_from_schema", "action_import_xsd_types"):
			self.assertNotIn('name="%s"' % przycisk, arch)
		wezel = etree.fromstring(arch)
		etykiety = {b.get("string") for b in wezel.xpath("//button[@name='action_open_xsd_schema_wizard']")}
		self.assertEqual(etykiety, {"Wgraj schemat XSD", "Aktualizuj schemat XSD"})

	def test_wgraj_schemat_do_pustego_szablonu(self):
		"""Szablon bez XSD: kreator w trybie aktualizacji dołącza schemat, typy i strukturę."""
		szablon = self.env["xml.export.template"].sudo().create({"name": "odoo-20.0-fa_rr-1-bill-1.0.0"})
		akcja = szablon.action_open_xsd_schema_wizard()
		kreator = self.env["xml.xsd.schema.wizard"].with_context(**akcja["context"]).create({
			"xsd_file": binarne(_plik_testowy(FA_RR_XSD)), "xsd_filename": FA_RR_XSD, "doc_direction": "in_invoice",
		})
		kreator.action_analyze()
		self.assertEqual(kreator.template_id, szablon)
		kreator.action_create_template()
		self.assertEqual(szablon.root_tag, "Faktura")
		self.assertTrue(szablon.xsd_attachment_id)
		self.assertTrue(szablon.xsd_type_ids)
		self.assertTekstZgodnyZeWzorcem("import_xsd_fa_rr_struktura", import_xsd.TestImportXsd._opis_struktury(szablon))
