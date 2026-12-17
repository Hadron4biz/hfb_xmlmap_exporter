import copy
import json
import importlib.util

from lxml import etree

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools.misc import file_path

from ...reports.invoice_report import KSeFParserFA3
from ..common import KsefTestCommon, binarne


def _wezly(xml_bytes, sciezka):
	"""Elementy wg ścieżki z nazw lokalnych, np. 'Podmiot3/Rola'."""
	xpath = "//" + "/".join(f"*[local-name()='{n}']" for n in sciezka.split("/"))
	return etree.fromstring(xml_bytes).xpath(xpath)


class Podmiot3Common(KsefTestCommon):
	"""Podmiot3 – testy utrwalające zachowanie sprzed obsługi wielu podmiotów trzecich (#35).

	Do 2.82 faktura miała jeden Podmiot3 (ksef_podmiot3_partner_id / _role / _address_line); FA(3) dopuszcza 100.
	Od 2.83 wiersze Podmiot3 – XML faktury z jednym podmiotem bez zmian (wzorzec); import odczytuje wszystkie
	wystąpienia (zmiana zamierzona – do 2.82 Podmiot3 nie był odczytywany).
	"""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		pl = cls.env.ref("base.pl")
		cls.jst = cls.env["res.partner"].create({
			"name": "Gmina Testowa",
			"is_company": True,
			"vat": "PL3333333333",
			"street": "ul. Urzędowa 3",
			"zip": "00-003",
			"city": "Warszawa",
			"country_id": pl.id,
		})
		cls.nabywca2 = cls.env["res.partner"].create({
			"name": "Nabywca Dodatkowy Sp. z o.o.",
			"is_company": True,
			"vat": "PL4444444444",
			"street": "ul. Boczna 4",
			"zip": "00-004",
			"city": "Kraków",
			"country_id": pl.id,
		})

	def _faktura_z_podmiotem3(self, partner, rola):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.write({"ksef_podmiot3_partner_id": partner.id, "ksef_podmiot3_role": rola})
		faktura.action_post()
		return faktura

	def _xml_dwa_podmioty3(self, nip2, nazwa2, rola2="4", udzial2=None):
		"""XML faktury z Podmiot3 JST (rola 8) i drugim Podmiot3 (bez adresu) dopisanym w XML."""
		xml = self.hfb_xml(self._faktura_z_podmiotem3(self.jst, "8"))
		root = etree.fromstring(xml)
		p3 = root.xpath("//*[local-name()='Podmiot3']")[0]
		drugi = copy.deepcopy(p3)
		for el in drugi.iter():
			nazwa = etree.QName(el).localname if isinstance(el.tag, str) else ""
			if nazwa == "NIP":
				el.text = nip2
			elif nazwa == "Nazwa":
				el.text = nazwa2
			elif nazwa == "Rola":
				el.text = rola2
				if udzial2 is not None:
					udzial = etree.SubElement(drugi, etree.QName(el).namespace and f"{{{etree.QName(el).namespace}}}Udzial" or "Udzial")
					udzial.text = udzial2
		for a in drugi.xpath("*[local-name()='Adres']"):
			drugi.remove(a)
		p3.addnext(drugi)
		return etree.tostring(root, xml_declaration=True, encoding="UTF-8")



@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestPodmiot3(Podmiot3Common):
	"""Podmiot3: XML faktury z jednym podmiotem (wzorzec), import wszystkich wystąpień."""

	# ------------------------------------------------------------------
	# Wysyłka
	# ------------------------------------------------------------------
	def test_wzorzec_podmiot3_jst_odbiorca(self):
		"""Jeden Podmiot3 (JST – odbiorca, rola 8): XML zgodny ze wzorcem i ze schematem FA(3)."""
		faktura = self._faktura_z_podmiotem3(self.jst, "8")
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])
		self.assertXmlZgodnyZeWzorcem("vat_podmiot3_jst", self.hfb_xml(faktura))

	def test_bez_podmiotu3(self):
		faktura = self.hfb_faktura()
		self.assertEqual(_wezly(self.hfb_xml(faktura), "Podmiot3"), [])

	def test_podmiot3_dane_i_rola(self):
		"""Rola 4 (dodatkowy nabywca): NIP, nazwa i rola; bez adresu (adres tylko dla ról 2 i 8), bez udziału."""
		xml = self.hfb_xml(self._faktura_z_podmiotem3(self.nabywca2, "4"))
		self.assertEqual(len(_wezly(xml, "Podmiot3")), 1)
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/DaneIdentyfikacyjne/NIP")], ["4444444444"])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/DaneIdentyfikacyjne/Nazwa")], ["Nabywca Dodatkowy Sp. z o.o."])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/Rola")], ["4"])
		for brak in ("Podmiot3/Adres", "Podmiot3/Udzial", "Podmiot3/RolaInna", "Podmiot3/NrKlienta"):
			self.assertEqual(_wezly(xml, brak), [], brak)

	def test_podmiot3_adres_dla_roli_2(self):
		xml = self.hfb_xml(self._faktura_z_podmiotem3(self.jst, "2"))
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/Adres/KodKraju")], ["PL"])
		self.assertEqual(len(_wezly(xml, "Podmiot3/Adres/AdresL1")), 1)

	def test_podmiot3_bez_nip(self):
		self.nabywca2.vat = False
		xml = self.hfb_xml(self._faktura_z_podmiotem3(self.nabywca2, "4"))
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/DaneIdentyfikacyjne/BrakID")], ["1"])
		self.assertEqual(_wezly(xml, "Podmiot3/DaneIdentyfikacyjne/NIP"), [])

	def test_linia_adresu_z_partnera(self):
		"""Onchange wypełnia linię adresu Podmiot3 z adresu partnera (pole tylko do wyświetlenia)."""
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.ksef_podmiot3_partner_id = self.jst
		faktura._onchange_podmiot3_address()
		self.assertEqual(faktura.ksef_podmiot3_address_line, "ul. Urzędowa 3, 00-003 Warszawa")

	# ------------------------------------------------------------------
	# Import
	# ------------------------------------------------------------------
	def test_import_podmiot3(self):
		"""Import (od 2.83): Podmiot3 jako wiersz – rola z XML, partner istniejący znaleziony po NIP."""
		xml = self.hfb_xml(self._faktura_z_podmiotem3(self.jst, "8"))
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		zakup = self.hfb_importuj(xml, provider)
		self.assertEqual(zakup.move_type, "in_invoice")
		self.assertEqual(len(zakup.ksef_podmiot3_ids), 1)
		self.assertEqual(zakup.ksef_podmiot3_ids.partner_id, self.jst)
		self.assertEqual(zakup.ksef_podmiot3_ids.role, "8")
		self.assertEqual(zakup.ksef_podmiot3_ids.address_line, "ul. Urzędowa 3, 00-003 Warszawa")
		# dotychczasowe pola – z pierwszego wiersza
		self.assertEqual((zakup.ksef_podmiot3_partner_id, zakup.ksef_podmiot3_role), (self.jst, "8"))

	def test_import_dwa_podmioty3(self):
		"""Dwa Podmiot3 w XML (JST rola 8, dodatkowy nabywca rola 4 z udziałem 30%): dwa wiersze w kolejności z XML."""
		xml2 = self._xml_dwa_podmioty3("4444444444", "Nabywca Dodatkowy Sp. z o.o.", udzial2="30")
		self.assertEqual(len(_wezly(xml2, "Podmiot3")), 2)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		zakup = self.hfb_importuj(xml2, provider)
		wiersze = zakup.ksef_podmiot3_ids
		self.assertEqual(wiersze.mapped("partner_id"), self.jst | self.nabywca2)
		self.assertEqual(wiersze.mapped("role"), ["8", "4"])
		self.assertEqual(wiersze.mapped("share"), [0.0, 30.0])

	def test_import_podmiot3_odtworzenie_partnera(self):
		"""Partnera Podmiot3 nie ma w bazie – odtworzony z danych XML (nazwa, NIP)."""
		xml2 = self._xml_dwa_podmioty3("5555555555", "Nabywca Nowy Sp. z o.o.")
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		self.assertFalse(self.env["res.partner"].search([("vat", "ilike", "5555555555")]))
		zakup = self.hfb_importuj(xml2, provider)
		nowy = zakup.ksef_podmiot3_ids[1].partner_id
		self.assertEqual(nowy.name, "Nabywca Nowy Sp. z o.o.")
		self.assertIn("5555555555", nowy.vat or "")
		self.assertTrue(nowy.is_company)


	def test_import_brakid_zawsze_nowy_partner(self):
		"""Podmiot3 bez identyfikatora (BrakID): zawsze nowy partner, bez wyszukiwania po nazwie (decyzja w #35 –
		po nazwie trafiał przypadkowy kontakt, np. użytkownik o tej samej nazwie)."""
		pracownik = self.env["res.partner"].create({"name": "Pracownik Testowy"})
		xml = self.hfb_xml(self._faktura_z_podmiotem3(pracownik, "11"))
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/DaneIdentyfikacyjne/BrakID")], ["1"])
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		zakup = self.hfb_importuj(xml, provider)
		nowy = zakup.ksef_podmiot3_ids.partner_id
		self.assertEqual(len(nowy), 1)
		self.assertNotEqual(nowy, pracownik)
		self.assertEqual(nowy.name, "Pracownik Testowy")
		self.assertEqual(zakup.ksef_podmiot3_ids.role, "11")

@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestPodmiot3Wiersze(Podmiot3Common):
	"""Podmiot3 jako wiersze (#35, 2.83): wiele podmiotów, kontrole, zgodność dotychczasowych pól, migracja."""

	def _wiersz(self, partner, rola="4", **inne):
		return (0, 0, dict(partner_id=partner.id, role=rola, **inne))

	def test_stare_pola_tworza_i_usuwaja_wiersz(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.write({"ksef_podmiot3_partner_id": self.jst.id, "ksef_podmiot3_role": "8"})
		self.assertEqual(len(faktura.ksef_podmiot3_ids), 1)
		self.assertEqual(faktura.ksef_podmiot3_ids.role, "8")
		self.assertEqual(faktura.ksef_podmiot3_address_line, "ul. Urzędowa 3, 00-003 Warszawa")
		faktura.ksef_podmiot3_partner_id = self.nabywca2
		self.assertEqual(len(faktura.ksef_podmiot3_ids), 1)
		self.assertEqual(faktura.ksef_podmiot3_ids.address_line, "ul. Boczna 4, 00-004 Kraków")
		faktura.ksef_podmiot3_partner_id = False
		self.assertFalse(faktura.ksef_podmiot3_ids)

	def test_stare_pola_z_pierwszego_wiersza(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.ksef_podmiot3_ids = [
			self._wiersz(self.nabywca2, "4", sequence=20),
			self._wiersz(self.jst, "8", sequence=10),
		]
		self.assertEqual((faktura.ksef_podmiot3_partner_id, faktura.ksef_podmiot3_role), (self.jst, "8"))

	def test_obecny_szablon_wysyla_pierwszy_podmiot3(self):
		"""Szablon bez pętli Podmiot3 (do zmiany przez autora szablonów): XML z pierwszym wierszem, zgodny z XSD."""
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.ksef_podmiot3_ids = [self._wiersz(self.jst, "8", sequence=1), self._wiersz(self.nabywca2, "4", sequence=2)]
		faktura.action_post()
		xml = self.hfb_xml(faktura)
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/DaneIdentyfikacyjne/NIP")], ["3333333333"])
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])

	def _szablon_z_petla_podmiot3(self):
		"""Szablon z pętlą po ksef_podmiot3_ids – wzór zmiany dla autora szablonów (#35)."""
		szablon = self.szablony["VAT"].sudo()
		wezel = szablon.node_ids.filtered(lambda n: n.name == "Podmiot3")
		self.assertEqual(len(wezel), 1)
		pole = self.env["ir.model.fields"]._get("account.move", "ksef_podmiot3_ids")
		wezel.write({"loop_mode": "one2many", "loop_rel_field_id": pole.id, "condition_expr": "record.ksef_podmiot3_ids"})
		potomkowie = szablon.node_ids.filtered(lambda n: n.xpath and n.xpath.startswith(wezel.xpath + "/"))
		for n in potomkowie:
			zmiany = {}
			for pole_wezla in ("condition_expr", "src_rel_path", "value_expr"):
				wartosc = n[pole_wezla]
				if wartosc and "ksef_podmiot3_" in wartosc:
					zmiany[pole_wezla] = wartosc.replace("ksef_podmiot3_partner_id", "partner_id").replace("ksef_podmiot3_role", "role")
			if n.name == "Udzial" and n.parent_id == wezel:
				zmiany.update({"condition_expr": "record.role == '4' and record.share", "src_rel_path": "share",
					"value_source": "field"})
			if zmiany:
				n.write(zmiany)
		return szablon

	def test_szablon_z_petla_wysyla_wszystkie(self):
		"""Silnik szablonów: węzeł Podmiot3 z pętlą po ksef_podmiot3_ids – każdy wiersz osobno, XML zgodny z XSD."""
		self._szablon_z_petla_podmiot3()
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.ksef_podmiot3_ids = [
			self._wiersz(self.jst, "8", sequence=1),
			self._wiersz(self.nabywca2, "4", sequence=2, share=30.0),
		]
		faktura.action_post()
		xml = self.hfb_xml(faktura)
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/DaneIdentyfikacyjne/NIP")], ["3333333333", "4444444444"])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/Rola")], ["8", "4"])
		self.assertEqual(len(_wezly(xml, "Podmiot3/Adres")), 1)
		self.assertEqual([float(e.text) for e in _wezly(xml, "Podmiot3/Udzial")], [30.0])
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])

	def test_limit_100(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.ksef_podmiot3_ids = [self._wiersz(self.jst, "2") for _ in range(100)]
		with self.assertRaises(ValidationError):
			faktura.ksef_podmiot3_ids = [self._wiersz(self.jst, "2")]

	def test_suma_udzialow_do_100(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		with self.assertRaises(ValidationError):
			faktura.ksef_podmiot3_ids = [self._wiersz(self.nabywca2, share=60.0), self._wiersz(self.jst, share=50.0)]

	def test_rola_inna_wymaga_opisu(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		with self.assertRaises(ValidationError):
			faktura.ksef_podmiot3_ids = [self._wiersz(self.jst, "inna")]
		faktura.ksef_podmiot3_ids = [self._wiersz(self.jst, "inna", role_description="Pełnomocnik")]
		self.assertFalse(faktura.ksef_podmiot3_role)  # rola inna nie ma kodu 1–11

	def test_migracja_2_83(self):
		"""Faktura z Podmiot3 w kolumnach account_move (do 2.82) dostaje jeden wiersz; ponowne uruchomienie bez duplikatów."""
		sciezka = file_path("hfb_xmlmap_exporter/migrations/20.0.2.83/post-migrate.py")
		spec = importlib.util.spec_from_file_location("hfb_migracja_2_83", sciezka)
		migracja = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(migracja)
		faktura = self.hfb_faktura(zatwierdz=False)
		cr = self.env.cr
		cr.execute("ALTER TABLE account_move ADD COLUMN IF NOT EXISTS ksef_podmiot3_partner_id integer, "
			"ADD COLUMN IF NOT EXISTS ksef_podmiot3_role varchar, ADD COLUMN IF NOT EXISTS ksef_podmiot3_address_line varchar")
		cr.execute("UPDATE account_move SET ksef_podmiot3_partner_id = %s, ksef_podmiot3_role = '8', "
			"ksef_podmiot3_address_line = 'Rynek 1, 00-005 Warszawa' WHERE id = %s", (self.jst.id, faktura.id))
		migracja.migrate(cr, "20.0.2.82")
		migracja.migrate(cr, "20.0.2.82")
		self.env.invalidate_all()
		self.assertEqual(len(faktura.ksef_podmiot3_ids), 1)
		self.assertEqual(faktura.ksef_podmiot3_ids.partner_id, self.jst)
		self.assertEqual(faktura.ksef_podmiot3_ids.role, "8")
		self.assertEqual(faktura.ksef_podmiot3_ids.address_line, "Rynek 1, 00-005 Warszawa")


SZABLON_PODMIOT3 = "ksef-fa3-uniwersalny-podmiot3.xet.json"


class SzablonPodmiot3Common(Podmiot3Common):
	"""Szablon z listą Podmiot3 wczytany kreatorem; faktury z wierszami Podmiot3."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.szablon_p3 = cls._hfb_wczytaj_szablon(SZABLON_PODMIOT3)

	def _faktura_p3(self, wiersze=(), pozycje=((1, 100.0),)):
		faktura = self.hfb_faktura(pozycje=pozycje, zatwierdz=False)
		faktura.xml_export_template_id = self.szablon_p3
		if wiersze:
			faktura.ksef_podmiot3_ids = [(0, 0, w) for w in wiersze]
		faktura.action_post()
		return faktura

	@staticmethod
	def _wezly_json(plik):
		with open(file_path(f"hfb_xmlmap_exporter/templates/{plik}"), encoding="utf-8") as f:
			dane = json.load(f)
		wynik = []

		def zbierz(n):
			wynik.append(n)
			for c in n.get("children", []):
				zbierz(c)
		for n in dane["nodes"]:
			zbierz(n)
		return dane, wynik

	def _trzy_podmioty(self):
		return self._faktura_p3([
			dict(partner_id=self.jst.id, role="8", sequence=1),
			dict(partner_id=self.nabywca2.id, role="4", sequence=2, share=30.0, customer_number="K-77", buyer_id="NAB-2"),
			dict(partner_id=self.klient.id, role="inna", sequence=3, role_description="Pełnomocnik"),
		])


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestSzablonPodmiot3(SzablonPodmiot3Common):
	"""Szablon templates/ksef-fa3-uniwersalny-podmiot3.xet.json (#35): kopia uniwersalnego z pętlą Podmiot3
	po ksef_podmiot3_ids – poza poddrzewem Podmiot3 bez zmian, wszystkie Podmiot3 w XML zgodnym z XSD."""

	def test_zmiany_tylko_w_podmiot3(self):
		uniwersalny, a = self._wezly_json("ksef-fa3-uniwersalny.xet.json")
		kopia, b = self._wezly_json(SZABLON_PODMIOT3)
		self.assertEqual([n["xpath"] for n in a], [n["xpath"] for n in b])
		pomin = {"uuid", "parent_uuid", "children"}
		rozne = {
			x["xpath"] for x, y in zip(a, b)
			if {k: v for k, v in x.items() if k not in pomin} != {k: v for k, v in y.items() if k not in pomin}
		}
		self.assertTrue(rozne)
		self.assertTrue(all(p == "Faktura/Podmiot3" or p.startswith("Faktura/Podmiot3/") for p in rozne), rozne)
		self.assertEqual(uniwersalny["xsd_types"], kopia["xsd_types"])
		self.assertNotEqual(uniwersalny["template"]["uuid"], kopia["template"]["uuid"])

	# XML jak z szablonu uniwersalnego (te same wzorce): bez Podmiot3 i z jednym Podmiot3
	def test_wzorzec_vat_jedna_pozycja(self):
		self.assertXmlZgodnyZeWzorcem("vat_jedna_pozycja", self.hfb_xml(self._faktura_p3()))

	def test_wzorzec_vat_trzy_pozycje(self):
		faktura = self._faktura_p3(pozycje=((2, 10.0), (1, 99.99), (3, 0.33)))
		self.assertXmlZgodnyZeWzorcem("vat_trzy_pozycje", self.hfb_xml(faktura))

	def test_wzorzec_vat_podmiot3_jst(self):
		faktura = self._faktura_p3([dict(partner_id=self.jst.id, role="8")])
		self.assertXmlZgodnyZeWzorcem("vat_podmiot3_jst", self.hfb_xml(faktura))

	def test_wiele_podmiotow3(self):
		faktura = self._trzy_podmioty()
		xml = self.hfb_xml(faktura)
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/DaneIdentyfikacyjne/NIP")], ["3333333333", "4444444444", "2222222222"])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/Rola")], ["8", "4"])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/RolaInna")], ["1"])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/OpisRoli")], ["Pełnomocnik"])
		self.assertEqual([float(e.text) for e in _wezly(xml, "Podmiot3/Udzial")], [30.0])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/NrKlienta")], ["K-77"])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/IDNabywcy")], ["NAB-2"])
		# Zmiana zamierzona – 20.0.2.99: adres dla każdej roli, gdy podmiot ma adres (dotąd tylko rola 2 i 8 – sam JST)
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/Adres/AdresL1")],
			["ul. Urzędowa 3, 00-003 Warszawa", "ul. Boczna 4, 00-004 Kraków", "ul. Przykładowa 2, 00-002 Warszawa"])
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/Adres/KodKraju")], ["PL", "PL", "PL"])

	def test_adres_dla_kazdej_roli(self):
		"""2.99 (#35): Adres Podmiot3 dla każdej roli, gdy podmiot ma adres – m.in. dodatkowy nabywca (4),
		faktor (1), dokonujący płatności (6), rola inna; XML zgodny z XSD."""
		for rola in ("1", "3", "4", "5", "6", "11", "inna"):
			with self.subTest(rola=rola):
				wiersz = dict(partner_id=self.nabywca2.id, role=rola)
				if rola == "inna":
					wiersz["role_description"] = "Pełnomocnik"
				faktura = self._faktura_p3([wiersz])
				xml = self.hfb_xml(faktura)
				self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/Adres/AdresL1")], ["ul. Boczna 4, 00-004 Kraków"])
				self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/Adres/KodKraju")], ["PL"])
				self.assertEqual(self.hfb_bledy_xsd(faktura), [])

	def test_bez_adresu_podmiotu(self):
		"""2.99 (#35): podmiot bez adresu (albo bez kraju) – Podmiot3 bez elementu Adres, XML zgodny z XSD."""
		bez_adresu = self.env["res.partner"].create({"name": "Faktor Bez Adresu", "is_company": True,
			"vat": "PL5555555555", "country_id": self.env.ref("base.pl").id})
		bez_kraju = self.env["res.partner"].create({"name": "Płatnik Bez Kraju", "is_company": True,
			"vat": "PL6666666666", "street": "ul. Krótka 6", "zip": "00-006", "city": "Łódź"})
		faktura = self._faktura_p3([dict(partner_id=bez_adresu.id, role="1", sequence=1),
			dict(partner_id=bez_kraju.id, role="6", sequence=2), dict(partner_id=self.jst.id, role="8", sequence=3)])
		xml = self.hfb_xml(faktura)
		self.assertEqual(len(_wezly(xml, "Podmiot3")), 3)
		self.assertEqual([e.text for e in _wezly(xml, "Podmiot3/Adres/AdresL1")], ["ul. Urzędowa 3, 00-003 Warszawa"])
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])

	def test_adres_z_wiersza(self):
		faktura = self._faktura_p3([dict(partner_id=self.jst.id, role="2", address_line="Rynek 1, 00-005 Warszawa")])
		self.assertEqual([e.text for e in _wezly(self.hfb_xml(faktura), "Podmiot3/Adres/AdresL1")], ["Rynek 1, 00-005 Warszawa"])

	def test_import_wielu_podmiotow3(self):
		"""Wysyłka szablonem z listą i import – te same wiersze Podmiot3 (rola, rola inna, udział, nr klienta, ID nabywcy)."""
		xml = self.hfb_xml(self._trzy_podmioty())
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		zakup = self.hfb_importuj(xml, provider)
		w = zakup.ksef_podmiot3_ids
		self.assertEqual(len(w), 3)
		self.assertEqual(w.mapped("role"), ["8", "4", "inna"])
		self.assertEqual(w[0].partner_id, self.jst)
		self.assertEqual(w[1].partner_id, self.nabywca2)
		self.assertEqual((w[1].share, w[1].customer_number, w[1].buyer_id), (30.0, "K-77", "NAB-2"))
		self.assertEqual(w[2].role_description, "Pełnomocnik")


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestPodmiot3Wydruk(SzablonPodmiot3Common):
	"""Wydruk „Faktura KSeF” z XML (action_preview_ksef_pdf) – sekcja „Podmioty trzecie” (#35); sprzedaż i zakup."""

	def _tresc_wydruku(self, faktura):
		akcja = faktura.action_preview_ksef_pdf()
		self.assertEqual(akcja["type"], "ir.actions.act_url")
		zalacznik = self.env["ir.attachment"].browse(int(akcja["url"].split("/web/content/")[1].split("?")[0]))
		return getattr(zalacznik.raw, "content", zalacznik.raw).decode()

	def test_parser_podmioty3(self):
		faktura = self._trzy_podmioty()
		dane = KSeFParserFA3(self.hfb_xml(faktura).decode(), company_nip=self.env.company.vat).parse()
		p3 = dane["third_parties"]
		self.assertEqual([p["name"] for p in p3], ["Gmina Testowa", "Nabywca Dodatkowy Sp. z o.o.", "Klient Testowy Sp. z o.o."])
		self.assertEqual([p["role"] for p in p3], ["8", "4", None])
		self.assertEqual([p["role_label"] for p in p3], ["JST odbiorca", "Dodatkowy nabywca", "Pełnomocnik"])
		self.assertTrue(p3[2]["role_other"])
		self.assertEqual((p3[1]["share"], p3[1]["customer_number"], p3[1]["buyer_id"]), ("30", "K-77", "NAB-2"))
		self.assertEqual(p3[0]["address"]["line1"], "ul. Urzędowa 3, 00-003 Warszawa")
		self.assertEqual(dane["recipient"]["name"], "Klient Testowy Sp. z o.o.")  # Podmiot2 bez zmian

	def test_parser_bez_podmiotu3(self):
		dane = KSeFParserFA3(self.hfb_xml(self.hfb_faktura()).decode(), company_nip=self.env.company.vat).parse()
		self.assertEqual(dane["third_parties"], [])

	def test_wydruk_sprzedazy(self):
		faktura = self.hfb_nadaj_numer_ksef(self._trzy_podmioty())
		self.env["communication.log"].sudo().create({
			"direction": "export",
			"provider_id": self.hfb_provider_importu().id,
			"document_model": "account.move",
			"document_id": faktura.id,
			"file_name": "faktura.xml",
			"file_data": binarne(self.hfb_xml(faktura)),
		})
		tresc = self._tresc_wydruku(faktura)
		for tekst in ("Podmioty trzecie", "Gmina Testowa", "8 – JST odbiorca", "Nabywca Dodatkowy Sp. z o.o.",
				"4 – Dodatkowy nabywca", "Udział: 30%", "Nr klienta: K-77", "ID nabywcy: NAB-2", "Pełnomocnik",
				"NIP: 3333333333", "ul. Urzędowa 3, 00-003 Warszawa"):
			self.assertIn(tekst, tresc)

	def test_wydruk_zakupu(self):
		xml = self.hfb_xml(self._trzy_podmioty())
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		zakup = self.hfb_importuj(xml, provider)
		self.assertEqual(zakup.move_type, "in_invoice")
		tresc = self._tresc_wydruku(zakup)
		for tekst in ("Podmioty trzecie", "Gmina Testowa", "Nabywca Dodatkowy Sp. z o.o.", "Pełnomocnik", "Udział: 30%"):
			self.assertIn(tekst, tresc)

	def test_wydruk_uklad_po_dwa_w_wierszu(self):
		"""wkhtmltopdf nie zawija kolumn (brak flex-wrap): nagłówek w osobnym wierszu, najwyżej dwa podmioty w wierszu
		(2.85: wszystko w jednym wierszu – podmioty za prawym marginesem, drugi poza stroną)."""
		from lxml import html as lhtml
		faktura = self._trzy_podmioty()
		dane = KSeFParserFA3(self.hfb_xml(faktura).decode(), company_nip=self.env.company.vat).parse()
		wynik = self.env["ir.qweb"]._render("hfb_xmlmap_exporter.ksef_report_parties", {"ksef": dane})
		drzewo = lhtml.fromstring(str(wynik))
		naglowek = drzewo.xpath("//div[contains(@class, 'ksef-third-parties-header')]")
		self.assertEqual(len(naglowek), 1)
		self.assertFalse(naglowek[0].xpath(".//div[contains(@class, 'ksef-party-block')]"))
		wiersze = drzewo.xpath("//div[contains(concat(' ', @class, ' '), ' ksef-third-parties ')]")
		bloki = [len(w.xpath("./div[contains(@class, 'ksef-party-block')]")) for w in wiersze]
		self.assertEqual(bloki, [2, 1])

	def test_wydruk_rola_na_poczatku_i_linia(self):
		"""2.101: każdy blok zaczyna się od „Rola: …”, nazwa i dane pod spodem; sekcja oddzielona linią od poprzednich."""
		from lxml import html as lhtml
		dane = KSeFParserFA3(self.hfb_xml(self._trzy_podmioty()).decode(), company_nip=self.env.company.vat).parse()
		drzewo = lhtml.fromstring(str(self.env["ir.qweb"]._render("hfb_xmlmap_exporter.ksef_report_parties",
			{"ksef": dane})))
		bloki = drzewo.xpath("//div[contains(concat(' ', @class, ' '), ' ksef-third-parties ')]"
			"/div[contains(@class, 'ksef-party-block')]/address")
		pierwsze = [[w.strip() for w in b.text_content().splitlines() if w.strip()][:2] for b in bloki]
		self.assertEqual(pierwsze, [["Rola: 8 – JST odbiorca", "Gmina Testowa"],
			["Rola: 4 – Dodatkowy nabywca", "Nabywca Dodatkowy Sp. z o.o."], ["Rola: Pełnomocnik", "Klient Testowy Sp. z o.o."]])
		naglowek = drzewo.xpath("//div[contains(@class, 'ksef-third-parties-header')]")[0]
		self.assertEqual(naglowek.getprevious().tag, "hr")
		bez = KSeFParserFA3(self.hfb_xml(self.hfb_faktura()).decode(), company_nip=self.env.company.vat).parse()
		bez_html = str(self.env["ir.qweb"]._render("hfb_xmlmap_exporter.ksef_report_parties", {"ksef": bez}))
		self.assertEqual(bez_html.count("<hr"), str(self.env["ir.qweb"]._render(
			"hfb_xmlmap_exporter.ksef_report_parties", {"ksef": dane})).count("<hr") - 1)

	def test_wydruk_bez_podmiotu3(self):
		faktura = self.hfb_nadaj_numer_ksef(self.hfb_faktura())
		self.env["communication.log"].sudo().create({
			"direction": "export",
			"provider_id": self.hfb_provider_importu().id,
			"document_model": "account.move",
			"document_id": faktura.id,
			"file_name": "faktura.xml",
			"file_data": binarne(self.hfb_xml(faktura)),
		})
		self.assertNotIn("Podmioty trzecie", self._tresc_wydruku(faktura))
