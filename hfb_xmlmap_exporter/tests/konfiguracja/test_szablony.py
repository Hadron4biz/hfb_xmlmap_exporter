from lxml import etree

from odoo.tests import tagged

from ..common import KsefTestCommon, SZABLONY

FA3_NS = "http://crd.gov.pl/wzor/2025/06/25/13775/"


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestSzablony(KsefTestCommon):
	"""Szablony z templates/ wczytują się i dają XML FA(3) zgodny ze schemą."""

	def test_import_szablonow(self):
		for rodzaj in SZABLONY:
			with self.subTest(rodzaj=rodzaj):
				szablon = self.szablony[rodzaj]
				self.assertTrue(szablon.exists())
				self.assertEqual(szablon.root_tag, "Faktura")
				self.assertEqual(szablon.namespace, FA3_NS)
				self.assertTrue(szablon.node_ids, "szablon bez węzłów")
				self.assertTrue(szablon.xsd_attachment_id, "szablon bez schemy XSD")

	def test_import_odtwarza_zalezne_xsd(self):
		"""2.62: zależne pliki XSD z eksportu szablonu wracają przy imporcie - schema wczytuje się bez sieci."""
		from lxml import etree
		from odoo.addons.hfb_xmlmap_exporter.models.invoice import _XsdAttachmentResolver
		szablon = self.szablony["VAT"].sudo()
		self.assertEqual(set(szablon.xsd_type_attachment_ids.mapped("name")),
			{"KodyKrajow_v10-0E.xsd", "ElementarneTypyDanych_v10-0E.xsd", "StrukturyDanych_v10-0E.xsd"})
		resolver = _XsdAttachmentResolver(szablon.xsd_type_attachment_ids)
		parser = etree.XMLParser(no_network=True, resolve_entities=False)
		parser.resolvers.add(resolver)
		raw = szablon.xsd_attachment_id.raw
		etree.XMLSchema(etree.XML(getattr(raw, "content", raw), parser))
		self.assertEqual(resolver.missing, [])

	def test_vat_generuje_fakture_fa3(self):
		faktura = self.hfb_faktura()
		root = etree.fromstring(self.hfb_xml(faktura))
		self.assertEqual(etree.QName(root).localname, "Faktura")
		self.assertEqual(etree.QName(root).namespace, FA3_NS)
		rodzaj = root.find(f".//{{{FA3_NS}}}RodzajFaktury")
		self.assertIsNotNone(rodzaj)
		self.assertEqual(rodzaj.text, "VAT")

	def test_vat_zgodny_ze_schema_xsd(self):
		faktura = self.hfb_faktura(pozycje=((2, 10.0), (1, 99.99)))
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])

	def test_p12_stawka_z_podatku_l10n_pl(self):
		"""P_12 musi być stawką ze słownika FA(3) ("23"), nie nazwą podatku."""
		faktura = self.hfb_faktura()
		root = etree.fromstring(self.hfb_xml(faktura))
		self.assertEqual(root.find(f".//{{{FA3_NS}}}P_12").text, "23")

	def test_p7_nazwa_towaru(self):
		"""P_7 - nazwa towaru, także gdy produkt nie ma opisu sprzedaży (Odoo 19+: line.name puste)."""
		faktura = self.hfb_faktura()
		root = etree.fromstring(self.hfb_xml(faktura))
		p7 = root.find(f".//{{{FA3_NS}}}P_7")
		self.assertTrue(p7 is not None and p7.text, "brak nazwy towaru w P_7")

