"""Testy utrwalające import XSD → XET (#48).

Import struktury (action_import_from_schema) i katalogu typów
(_import_xsd_types_from_attachments) dla FA(3) i FA_RR porównywany z
wzorcami tekstowymi w tests/data/wzorce/import_xsd_*.txt. Zmiana wzorca
= świadoma zmiana importu. Zapis / odświeżenie: HFB_KSEF_ZAPISZ_WZORCE=1.

Schemat fikcyjny tests/data/xsd/ubl-mini/ (elementy przez ref= z innych
plików i przestrzeni nazw, jak w UBL/PEF): struktura z plików zależnych,
przestrzenie nazw w węzłach i w XML (2.201).
"""
import logging
import os

from lxml import etree

from odoo.tests import tagged
from odoo.tools.misc import file_path

from odoo.exceptions import UserError

from ..common import KsefTestCommon, KATALOG_WZORCOW, MODULE

_logger = logging.getLogger(__name__)

FA_RR_XSD = "schemat_FA_RR(1)_v1-1E.xsd"


def _plik_testowy(sciezka):
	with open(file_path(f"{MODULE}/tests/data/xsd/{sciezka}"), "rb") as f:
		return f.read()


def _surowe(attachment):
	raw = attachment.raw
	return getattr(raw, "content", raw)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestImportXsd(KsefTestCommon):
	"""#48: import struktury i typów z XSD – stan przed przebudową."""

	# ------------------------------------------------------------------
	# Pomocnicze
	# ------------------------------------------------------------------
	def _zalacznik(self, nazwa, raw):
		return self.env["ir.attachment"].sudo().create({
			"name": nazwa,
			"raw": raw,
			"mimetype": "application/xml",
		})

	def _nowy_szablon(self, glowny, zalezne=()):
		"""Szablon z głównym XSD (nazwa, bajty) i plikami zależnymi; bez węzłów i typów."""
		szablon = self.env["xml.export.template"].sudo().create({
			"name": "odoo-20-test-1-bill-1.0.0",
			"xsd_attachment_id": self._zalacznik(*glowny).id,
			"xsd_type_attachment_ids": [
				(6, 0, [self._zalacznik(nazwa, raw).id for nazwa, raw in zalezne])
			],
		})
		self.assertFalse(szablon.node_ids)
		return szablon

	def _importuj(self, szablon):
		"""Kolejność jak w formularzu: najpierw typy, potem struktura."""
		szablon._import_xsd_types_from_attachments()
		szablon.action_import_from_schema()
		return szablon

	def _zalezne_fa3(self):
		"""Pliki zależne (crd.gov.pl) z szablonu FA(3) dostarczanego z modułem."""
		return [
			(att.name, _surowe(att))
			for att in self.szablony["VAT"].sudo().xsd_type_attachment_ids.sorted("name")
		]

	@staticmethod
	def _opis_struktury(szablon):
		wiersze = []
		for node in szablon.node_ids.sorted(lambda n: (n.sequence, n.id)):
			enum = node.xsd_enumeration or ""
			wiersze.append("\t".join(str(v) for v in (
				node.xpath,
				node.node_kind,
				node.xsd_min_occurs,
				node.xsd_max_occurs,
				node.xsd_type_kind or "",
				node.type_id.name or "",
				len(enum.split(",")) if enum else 0,
			)))
		return "\n".join(wiersze) + "\n"

	@staticmethod
	def _opis_typow(szablon):
		wiersze = []
		for typ in szablon.xsd_type_ids.sorted(lambda t: (t.name, t.id)):
			wiersze.append("\t".join(str(v) for v in (
				typ.name,
				typ.category or "",
				typ.namespace_uri or "",
				typ.base_type or "",
				typ.pattern or "",
				typ.min_length,
				typ.max_length,
				len(typ.element_ids),
			)))
		return "\n".join(wiersze) + "\n"

	def assertTekstZgodnyZeWzorcem(self, nazwa, tekst):
		"""Porównanie z tests/data/wzorce/<nazwa>.txt (zapis: HFB_KSEF_ZAPISZ_WZORCE=1)."""
		sciezka = os.path.join(KATALOG_WZORCOW, f"{nazwa}.txt")
		if os.environ.get("HFB_KSEF_ZAPISZ_WZORCE") == "1":
			with open(sciezka, "w", encoding="utf-8") as f:
				f.write(tekst)
			_logger.info("zapisano wzorzec %s.txt", nazwa)
			return
		if not os.path.exists(sciezka):
			self.skipTest(f"brak wzorca {nazwa}.txt - uruchom z HFB_KSEF_ZAPISZ_WZORCE=1")
		with open(sciezka, encoding="utf-8") as f:
			wzorzec = f.read()
		self.maxDiff = None
		self.assertEqual(tekst, wzorzec, f"import różni się od wzorca {nazwa}.txt")

	# ------------------------------------------------------------------
	# FA(3) – schemat z szablonu modułu
	# ------------------------------------------------------------------
	def _szablon_fa3(self):
		vat = self.szablony["VAT"].sudo()
		return self._importuj(self._nowy_szablon(
			(vat.xsd_attachment_id.name, _surowe(vat.xsd_attachment_id)),
			self._zalezne_fa3(),
		))

	def test_fa3_struktura_wzorzec(self):
		szablon = self._szablon_fa3()
		self.assertEqual(szablon.root_tag, "Faktura")
		self.assertTekstZgodnyZeWzorcem("import_xsd_fa3_struktura", self._opis_struktury(szablon))

	def test_fa3_obejmuje_sciezki_szablonu_modulu(self):
		"""2.205: import FA(3) ma wszystkie ścieżki szablonu dostarczanego z modułem
		(m.in. sekwencje zagnieżdżone: blok korekty, P_13_x, Nazwa w Podmiot2)."""
		szablon = self._szablon_fa3()
		brak = set(self.szablony["VAT"].sudo().node_ids.mapped("xpath")) - set(szablon.node_ids.mapped("xpath"))
		self.assertEqual(sorted(brak), [])

	def test_fa3_typy_wzorzec(self):
		szablon = self._szablon_fa3()
		self.assertTekstZgodnyZeWzorcem("import_xsd_fa3_typy", self._opis_typow(szablon))

	def test_fa3_ponowny_import_bez_zmian(self):
		"""Drugi import struktury zastępuje węzły – wynik identyczny."""
		szablon = self._szablon_fa3()
		pierwszy = self._opis_struktury(szablon)
		szablon.action_import_from_schema()
		self.assertEqual(self._opis_struktury(szablon), pierwszy)

	# ------------------------------------------------------------------
	# FA_RR(1) – tests/data/xsd/, zależności jak FA(3)
	# ------------------------------------------------------------------
	def _szablon_fa_rr(self):
		return self._importuj(self._nowy_szablon(
			(FA_RR_XSD, _plik_testowy(FA_RR_XSD)),
			self._zalezne_fa3(),
		))

	def test_fa_rr_struktura_wzorzec(self):
		szablon = self._szablon_fa_rr()
		self.assertEqual(szablon.root_tag, "Faktura")
		self.assertTekstZgodnyZeWzorcem("import_xsd_fa_rr_struktura", self._opis_struktury(szablon))

	def test_fa_rr_typy_wzorzec(self):
		szablon = self._szablon_fa_rr()
		self.assertTekstZgodnyZeWzorcem("import_xsd_fa_rr_typy", self._opis_typow(szablon))

	# ------------------------------------------------------------------
	# Generowany XML FA(3) – przestrzenie nazw w korzeniu
	# ------------------------------------------------------------------
	def test_fa3_xml_deklaracje_przestrzeni_nazw(self):
		"""Korzeń: przestrzeń szablonu domyślna i pod prefiksem szablonu oraz xsi; elementy w przestrzeni szablonu."""
		szablon = self.szablony["VAT"].sudo()
		root = etree.fromstring(self.hfb_xml(self.hfb_faktura()))
		oczekiwane = {None: szablon.namespace, "xsi": "http://www.w3.org/2001/XMLSchema-instance"}
		if szablon.ns_prefix:
			oczekiwane[szablon.ns_prefix] = szablon.namespace
		self.assertEqual(dict(root.nsmap), oczekiwane)
		inne = {
			etree.QName(el).namespace
			for el in root.iter() if isinstance(el.tag, str)
		} - {szablon.namespace}
		self.assertEqual(inne, set())

	# ------------------------------------------------------------------
	# Schemat wieloplikowy w stylu UBL/PEF (2.201)
	# ------------------------------------------------------------------
	def _szablon_ubl_mini(self):
		return self._importuj(self._nowy_szablon(
			("dokument.xsd", _plik_testowy("ubl-mini/dokument.xsd")),
			[
				("cac.xsd", _plik_testowy("ubl-mini/bazowe/cac.xsd")),
				("cbc.xsd", _plik_testowy("ubl-mini/bazowe/cbc.xsd")),
			],
		))

	def test_ubl_mini_typy_z_plikow_zaleznych(self):
		"""Katalog typów już dziś obejmuje pliki zależne (wszystkie przestrzenie nazw)."""
		szablon = self._szablon_ubl_mini()
		self.assertEqual(
			set(szablon.xsd_type_ids.mapped("name")),
			{"DokumentType", "StronaType", "NazwaType", "KwotaType", "KwotaBazowaType"},
		)

	def test_ubl_mini_struktura_z_plikow_zaleznych(self):
		szablon = self._szablon_ubl_mini()
		wezly = szablon.node_ids.sorted(lambda n: (n.sequence, n.id))
		self.assertEqual(
			[(n.xpath, n.node_kind) for n in wezly],
			[
				("Dokument", "element"),
				("Dokument/ID", "element"),
				("Dokument/Strona", "element"),
				("Dokument/Strona/Nazwa", "element"),
				("Dokument/Kwota", "element"),
				("Dokument/Kwota/currencyID", "attribute"),
			],
		)
		self.assertEqual(wezly.filtered(lambda n: n.name == "Strona").xsd_max_occurs, "0")
		self.assertEqual(wezly.filtered(lambda n: n.name == "Kwota").xsd_min_occurs, "0")
		self.assertEqual(wezly.filtered(lambda n: n.name == "currencyID").xsd_min_occurs, "1")
		self.assertEqual(wezly.filtered(lambda n: n.name == "Nazwa").type_id.name, "NazwaType")

	def test_ubl_mini_przestrzen_nazw_wezlow(self):
		szablon = self._szablon_ubl_mini()
		self.assertEqual(szablon.namespace, "urn:test:dokument")
		przestrzenie = {n.xpath: (n.namespace_uri or False, n.ns_prefix or False) for n in szablon.node_ids}
		self.assertEqual(przestrzenie["Dokument"], (False, False))
		self.assertEqual(przestrzenie["Dokument/ID"], ("urn:test:cbc", "cbc"))
		self.assertEqual(przestrzenie["Dokument/Strona"], ("urn:test:cac", "cac"))
		self.assertEqual(przestrzenie["Dokument/Strona/Nazwa"], ("urn:test:cbc", "cbc"))
		self.assertEqual(przestrzenie["Dokument/Kwota/currencyID"], (False, False))

	def test_ubl_mini_brak_pliku_zaleznego_w_komunikacie(self):
		"""Brak pliku zależnego: dostępna część struktury + komunikat w historii szablonu."""
		szablon = self._importuj(self._nowy_szablon(
			("dokument.xsd", _plik_testowy("ubl-mini/dokument.xsd")),
			[("cbc.xsd", _plik_testowy("ubl-mini/bazowe/cbc.xsd"))],
		))
		self.assertEqual(
			szablon.node_ids.sorted(lambda n: (n.sequence, n.id)).mapped("xpath"),
			["Dokument", "Dokument/ID", "Dokument/Kwota", "Dokument/Kwota/currencyID"],
		)
		notatki = " ".join(szablon.message_ids.mapped("body"))
		self.assertIn("cac:Strona", notatki)

	def test_limit_wezlow_importu(self):
		szablon = self._nowy_szablon(
			("dokument.xsd", _plik_testowy("ubl-mini/dokument.xsd")),
			[
				("cac.xsd", _plik_testowy("ubl-mini/bazowe/cac.xsd")),
				("cbc.xsd", _plik_testowy("ubl-mini/bazowe/cbc.xsd")),
			],
		)
		self.patch(type(szablon), "_XSD_IMPORT_MAX_NODES", 3)
		with self.assertRaises(UserError):
			szablon.action_import_from_schema()

	def test_xml_przestrzen_nazw_z_wezla(self):
		"""Węzeł z namespace_uri: element w tej przestrzeni, prefiks zadeklarowany w korzeniu."""
		szablon = self.szablony["VAT"].sudo()
		wezel = szablon.node_ids.filtered(lambda n: n.xpath.endswith("/RodzajFaktury"))[:1]
		self.assertTrue(wezel, "brak węzła RodzajFaktury w szablonie")
		wezel.write({"namespace_uri": "urn:test:inna", "ns_prefix": "inna"})
		root = etree.fromstring(self.hfb_xml(self.hfb_faktura()))
		self.assertIsNotNone(root.find(".//{urn:test:inna}RodzajFaktury"))
		self.assertEqual(root.nsmap.get("inna"), "urn:test:inna")

	# ------------------------------------------------------------------
	# Import ograniczony i „Rozwiń” (2.202)
	# ------------------------------------------------------------------
	def _ograniczony_ubl_mini(self):
		szablon = self._nowy_szablon(
			("dokument.xsd", _plik_testowy("ubl-mini/dokument.xsd")),
			[
				("cac.xsd", _plik_testowy("ubl-mini/bazowe/cac.xsd")),
				("cbc.xsd", _plik_testowy("ubl-mini/bazowe/cbc.xsd")),
			],
		)
		self.patch(type(szablon), "_XSD_IMPORT_FULL_MAX_NODES", 3)
		self.patch(type(szablon), "_XSD_IMPORT_LIMITED_LEVELS", 1)
		return self._importuj(szablon)

	@staticmethod
	def _do_rozwiniecia(szablon):
		return sorted(szablon.node_ids.filtered("xsd_expandable").mapped("xpath"))

	def test_pelny_import_bez_wezlow_do_rozwiniecia(self):
		self.assertEqual(self._do_rozwiniecia(self._szablon_ubl_mini()), [])
		self.assertEqual(self._do_rozwiniecia(self._szablon_fa3()), [])

	def test_import_ograniczony_duzego_schematu(self):
		szablon = self._ograniczony_ubl_mini()
		self.assertEqual(
			sorted(szablon.node_ids.mapped("xpath")),
			["Dokument", "Dokument/ID", "Dokument/Kwota", "Dokument/Strona"],
		)
		self.assertEqual(self._do_rozwiniecia(szablon), ["Dokument/Kwota", "Dokument/Strona"])
		notatki = " ".join(szablon.message_ids.mapped("body"))
		self.assertIn("Rozwiń", notatki)

	def test_rozwin_dodaje_jeden_poziom(self):
		szablon = self._ograniczony_ubl_mini()
		przed = {n.xpath: n.id for n in szablon.node_ids}
		strona = szablon.node_ids.filtered(lambda n: n.xpath == "Dokument/Strona")
		strona.action_expand_xsd_node()
		self.assertFalse(strona.xsd_expandable)
		nowe = szablon.node_ids.filtered(lambda n: n.xpath not in przed)
		self.assertEqual(nowe.mapped("xpath"), ["Dokument/Strona/Nazwa"])
		self.assertEqual(nowe.parent_id, strona)
		self.assertEqual(nowe.namespace_uri, "urn:test:cbc")
		self.assertEqual(nowe.type_id.name, "NazwaType")
		self.assertEqual({n.xpath: n.id for n in szablon.node_ids if n.xpath in przed}, przed)

		kwota = szablon.node_ids.filtered(lambda n: n.xpath == "Dokument/Kwota")
		kwota.action_expand_xsd_node()
		atrybut = szablon.node_ids.filtered(lambda n: n.xpath == "Dokument/Kwota/currencyID")
		self.assertEqual(atrybut.node_kind, "attribute")
		self.assertEqual(self._do_rozwiniecia(szablon), [])
		# po rozwinięciu wszystkiego – te same ścieżki co import pełny
		# (limity są tu obniżone, więc wzorzec podany wprost)
		self.assertEqual(
			sorted(szablon.node_ids.mapped("xpath")),
			sorted([
				"Dokument", "Dokument/ID", "Dokument/Strona", "Dokument/Strona/Nazwa",
				"Dokument/Kwota", "Dokument/Kwota/currencyID",
			]),
		)

	def test_rozwin_wezla_spoza_xsd(self):
		szablon = self._ograniczony_ubl_mini()
		strona = szablon.node_ids.filtered(lambda n: n.xpath == "Dokument/Strona")
		strona.name = "StronaZmieniona"
		with self.assertRaises(UserError):
			strona.action_expand_xsd_node()

	# ------------------------------------------------------------------
	# Emisja pustych elementów w XML (2.203)
	# ------------------------------------------------------------------
	def _xml_ubl_mini(self, szablon):
		root = etree.fromstring(szablon.generate_xml(self.hfb_faktura(), in_memory=True))
		return [
			etree.QName(el).localname
			for el in root.iter() if isinstance(el.tag, str)
		], root

	def _wezel(self, szablon, xpath):
		return szablon.node_ids.filtered(lambda n: n.xpath == xpath)

	def test_xml_pusty_opcjonalny_pomijany(self):
		"""Domyślnie (Jeśli wymagane): pusty element z minOccurs=0 nie trafia do XML, wymagane zostają."""
		szablon = self._szablon_ubl_mini()
		nazwy, unused = self._xml_ubl_mini(szablon)
		self.assertEqual(nazwy, ["Dokument", "ID", "Strona", "Nazwa"])

	def test_xml_opcjonalny_z_wartoscia_zostaje(self):
		szablon = self._szablon_ubl_mini()
		self._wezel(szablon, "Dokument/Kwota").write({"value_source": "constant", "value_constant": "10.00"})
		self._wezel(szablon, "Dokument/Kwota/currencyID").write({"value_source": "constant", "value_constant": "PLN"})
		nazwy, root = self._xml_ubl_mini(szablon)
		self.assertEqual(nazwy, ["Dokument", "ID", "Strona", "Nazwa", "Kwota"])
		kwota = root.find("{urn:test:cbc}Kwota")
		self.assertEqual((kwota.text, kwota.get("currencyID")), ("10.00", "PLN"))

	def test_xml_opcjonalny_z_samym_atrybutem_zostaje(self):
		szablon = self._szablon_ubl_mini()
		self._wezel(szablon, "Dokument/Kwota/currencyID").write({"value_source": "constant", "value_constant": "PLN"})
		nazwy, unused = self._xml_ubl_mini(szablon)
		self.assertIn("Kwota", nazwy)

	def test_xml_emisja_pustych_zawsze_i_nigdy(self):
		szablon = self._szablon_ubl_mini()
		self._wezel(szablon, "Dokument/Kwota").emit_empty = "always"
		self._wezel(szablon, "Dokument/Strona/Nazwa").emit_empty = "never"
		nazwy, unused = self._xml_ubl_mini(szablon)
		self.assertEqual(nazwy, ["Dokument", "ID", "Strona", "Kwota"])

	def test_xml_puste_min_occurs_jak_wymagany(self):
		"""Węzeł bez minOccurs (dodany ręcznie) – pusty zostaje jak przed 2.203."""
		szablon = self._szablon_ubl_mini()
		self._wezel(szablon, "Dokument/Kwota").xsd_min_occurs = False
		nazwy, unused = self._xml_ubl_mini(szablon)
		self.assertIn("Kwota", nazwy)
