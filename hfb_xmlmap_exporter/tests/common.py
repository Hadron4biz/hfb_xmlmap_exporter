"""Wspólne przygotowanie testów KSeF: firma z NIP, kontrahenci, podatek 23%, szablony z templates/."""
import functools
import logging
import os
import re

from lxml import etree

from odoo.tools.misc import file_path

try:  # Odoo 20+: pola Binary przyjmują BinaryValue
	from odoo.tools.binary import BinaryBytes
except ImportError:  # starsze wersje: base64
	BinaryBytes = None
from odoo.addons.account.tests.common import AccountTestInvoicingCommon

_logger = logging.getLogger(__name__)

MODULE = "hfb_xmlmap_exporter"

# Szablony dostarczane z modułem (katalog templates/). Jeden szablon obsługuje
# eksport VAT, KOR, ZAL, ROZ (KOR_ZAL, KOR_ROZ) i import faktur zakupowych.
SZABLON_UNIWERSALNY = "ksef-fa3-uniwersalny.xet.json"
SZABLONY = {
	"VAT": SZABLON_UNIWERSALNY,
	"KOR": SZABLON_UNIWERSALNY,
	"ZAL": SZABLON_UNIWERSALNY,
	"ROZ": SZABLON_UNIWERSALNY,
}

# Elementy zależne od chwili uruchomienia - zastępowane stałą przed porównaniem
ZMIENNE_ELEMENTY = ("DataWytworzeniaFa",)

KATALOG_WZORCOW = os.path.join(os.path.dirname(__file__), "data", "wzorce")


def znany_blad(opis):
	"""Test opisujący znany, niepoprawiony błąd (Odoo nie obsługuje unittest.expectedFailure).

	Test nie przechodzi -> pominięty z opisem błędu; przechodzi -> FAIL z informacją,
	że błąd naprawiono i dekorator trzeba usunąć.
	"""
	def dekorator(metoda):
		@functools.wraps(metoda)
		def opakowanie(self, *args, **kwargs):
			try:
				metoda(self, *args, **kwargs)
			except AssertionError as e:
				self.skipTest(f"ZNANY BŁĄD: {opis} ({e})")
			self.fail(f"Znany błąd naprawiony - usuń @znany_blad: {opis}")
		return opakowanie
	return dekorator


def do_przeniesienia(opis):
	"""Gałąź 16.0: test funkcji z wersji 2.x (18.0-20.0), której na 16.0 jeszcze nie ma.

	Test jest pomijany z opisem; po przeniesieniu funkcji dekorator się usuwa.
	"""
	def dekorator(metoda):
		@functools.wraps(metoda)
		def opakowanie(self, *args, **kwargs):
			self.skipTest(f"DO PRZENIESIENIA NA 16.0: {opis}")
		return opakowanie
	return dekorator


def binarne(raw):
	"""Wartość pola Binary zgodna z wersją Odoo."""
	if BinaryBytes is not None:
		return BinaryBytes(raw)
	import base64
	return base64.b64encode(raw)


class KsefTestCommon(AccountTestInvoicingCommon):
	"""Baza dla testów konfiguracji i użytkowych.

	Dane stałe (NIP-y fikcyjne, daty ustalone), żeby XML był powtarzalny. Firma w Polsce (PLN),
	plan kont i podatki z lokalizacji l10n_pl (testy wymagają jej instalacji), produkt bez opisu sprzedaży - tak jak
	u klienta bez dodatkowej konfiguracji.
	"""

	country_code = "PL"

	@classmethod
	def setUpClass(cls, chart_template_ref="l10n_pl.pl_chart_template"):
		# Odoo 16: plan kont wskazuje się jawnie - bez tego AccountTestInvoicingCommon szuka
		# l10n_generic_coa i po cichu pomija całą klasę testów
		super().setUpClass(chart_template_ref=chart_template_ref)
		pl = cls.env.ref("base.pl")
		cls.env.company.write({
			"name": "Firma Testowa Sp. z o.o.",
			"vat": "PL1234563218",
			"street": "ul. Testowa 1",
			"zip": "00-001",
			"city": "Warszawa",
			"country_id": pl.id,
		})
		cls.klient = cls.env["res.partner"].create({
			"name": "Klient Testowy Sp. z o.o.",
			"is_company": True,
			"vat": "PL2222222222",
			"street": "ul. Przykładowa 2",
			"zip": "00-002",
			"city": "Warszawa",
			"country_id": pl.id,
		})
		# Podatek 23% z lokalizacji l10n_pl (vs_kraj_23, nazwa "23% G")
		cls.vat23 = cls.company_data["default_tax_sale"]
		cls.produkt = cls.env["product.product"].create({
			"name": "Usługa testowa",
			"type": "service",
			"invoice_policy": "order",
			"list_price": 100.0,
			"taxes_id": [(6, 0, cls.vat23.ids)],
		})
		# Użytkownik testów (księgowy z AccountTestInvoicingCommon) wysyła faktury do KSeF
		# Odoo 18: groups_id (od Odoo 19: group_ids)
		cls.env.user.groups_id += cls.env.ref("hfb_xmlmap_exporter.group_communication_log_reader")
		# ... i wystawia faktury z zamówień sprzedaży (zaliczki ZAL/ROZ)
		cls.env.user.groups_id += cls.env.ref("sales_team.group_sale_salesman_all_leads")
		wczytane = {}
		for plik in set(SZABLONY.values()):
			wczytane[plik] = cls._hfb_wczytaj_szablon(plik)
		cls.szablony = {rodzaj: wczytane[plik] for rodzaj, plik in SZABLONY.items()}

	# ------------------------------------------------------------------
	# Szablony
	# ------------------------------------------------------------------
	@classmethod
	def _hfb_wczytaj_szablon(cls, plik):
		"""Import szablonu z templates/*.xet.json kreatorem modułu - jako administrator (sudo),
		tak jak przy wdrożeniu; użytkownik faktur tylko z nich korzysta."""
		with open(file_path(f"{MODULE}/templates/{plik}"), "rb") as f:
			raw = f.read()
		wizard = cls.env["xml.template.import_json.wizard"].sudo().create({
			"json_file": binarne(raw),
			"json_filename": plik,
		})
		action = wizard.action_import_json()
		return cls.env["xml.export.template"].browse(action["res_id"])  # bez sudo

	# ------------------------------------------------------------------
	# Faktury
	# ------------------------------------------------------------------
	def hfb_faktura(self, pozycje=((1, 100.0),), rodzaj="VAT", zatwierdz=True, data="2026-11-02"):
		"""Faktura sprzedaży (domyślnie zatwierdzona); pozycje = ((ilość, cena netto), ...)."""
		faktura = self.env["account.move"].create({
			"move_type": "out_invoice",
			"partner_id": self.klient.id,
			"invoice_date": data,
			"date": data,
			"xml_export_template_id": self.szablony["KOR" if rodzaj.startswith("KOR") else rodzaj].id,
			"ksef_rodzaj_faktury": rodzaj,
			"invoice_line_ids": [
				(0, 0, {
					"product_id": self.produkt.id,
					"quantity": ilosc,
					"price_unit": cena,
					"tax_ids": [(6, 0, self.vat23.ids)],
				})
				for ilosc, cena in pozycje
			],
		})
		if zatwierdz:
			faktura.action_post()
		return faktura

	def hfb_bledy_xsd(self, faktura):
		"""Walidacja XSD jak przycisk Wymaga Weryfikacji; lista komunikatów (pusta = zgodna)."""
		faktura.action_validate_template()
		if faktura.xsd_validation_state == "valid":
			return []
		log = self.env["xml.validation.log"].sudo().search([("move_id", "=", faktura.id)], order="id desc", limit=1)
		return [faktura.xsd_validation_state, log.error_log]

	def hfb_nadaj_numer_ksef(self, faktura, sufiks="00"):
		"""Udaje przyjęcie przez KSeF (bez wywołań API)."""
		# numer zależny od numeru faktury, nie od ID w bazie - wzorce XML muszą być powtarzalne
		numer = int(re.sub(r"\D", "", (faktura.name or "").rsplit("/", 1)[-1]) or 0)
		faktura.ksef_number = f"1234563218-{faktura.invoice_date:%Y%m%d}-{numer:012d}-{sufiks}"
		return faktura

	# ------------------------------------------------------------------
	# Import faktur zakupowych (provider KSeF z szablonem importu)
	# ------------------------------------------------------------------
	def hfb_provider_importu(self):
		# Odoo 16 (gałąź 16.0): szablon importu jest tylko w konfiguracji KSeF - LocalDir nie importuje.
		# Środowisko testowe MF; testy nie łączą się z API (import z pliku w logu).
		konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "Import testowy",
			"code": "test_import",
			"environment": "test",
			"company_nip": "1234563218",
			# fikcyjne wartości - wymagane przez walidację formularza, testy nie łączą się z API
			"jet_api_key": "TEST-KLUCZ-FIKCYJNY",
			"jet_api_token": "TEST-TOKEN-FIKCYJNY",
			"import_template_id": self.szablony["VAT"].id,
		})
		return self.env["communication.provider"].sudo().create({
			"name": "Import testowy",
			"code": "test_import",
			"provider_type": "ksef",
			"provider_config_id": konfiguracja.id,
		})

	def hfb_provider_eksportu(self, szablon=None):
		"""Provider firmy z szablonem eksportu ('Domyślny szablon')."""
		provider = self.hfb_provider_importu()
		provider.default_template_id = szablon or self.szablony["VAT"]
		return provider

	def hfb_importuj(self, xml_bytes, provider, nazwa="faktura.xml"):
		"""Import XML jako faktury zakupu - rdzeń importu (bez commitów restore_xml_ksef_invoice)."""
		log = self.env["communication.log"].sudo().create({
			"direction": "import",
			"provider_id": provider.id,
			"file_name": nazwa,
			"file_data": binarne(xml_bytes),
		})
		return log.action_restore_ksef_invoice()

	def hfb_jako_nabywca(self):
		"""Firma testowa przejmuje NIP klienta - XML wystawiony przez nią staje się zakupem."""
		self.env.company.sudo().vat = self.klient.vat
		self.klient.sudo().vat = False

	def hfb_xml(self, faktura):
		"""XML z szablonu przypisanego do faktury (bez zapisu załącznika)."""
		return faktura.xml_export_template_id.sudo().generate_xml(faktura, in_memory=True)

	# ------------------------------------------------------------------
	# Porównanie z wzorcem
	# ------------------------------------------------------------------
	@staticmethod
	def hfb_normalizuj(xml_bytes):
		root = etree.fromstring(xml_bytes)
		for el in root.iter():
			if isinstance(el.tag, str) and etree.QName(el).localname in ZMIENNE_ELEMENTY:
				el.text = "STALA"
		tekst = etree.tostring(root, pretty_print=True, encoding="unicode")
		return re.sub(r"[ \t]+\n", "\n", tekst)

	def assertXmlZgodnyZeWzorcem(self, nazwa, xml_bytes):
		"""Porównuje XML z tests/data/wzorce/<nazwa>.xml.

		Brak wzorca -> pominięcie; HFB_KSEF_ZAPISZ_WZORCE=1 -> zapis/odświeżenie wzorca.
		"""
		aktualny = self.hfb_normalizuj(xml_bytes)
		sciezka = os.path.join(KATALOG_WZORCOW, f"{nazwa}.xml")
		if os.environ.get("HFB_KSEF_ZAPISZ_WZORCE") == "1":
			with open(sciezka, "w", encoding="utf-8") as f:
				f.write(aktualny)
			_logger.info("zapisano wzorzec %s.xml", nazwa)
			return  # bez skipTest - kolejne wzorce w tym samym teście też się zapiszą
		if not os.path.exists(sciezka):
			self.skipTest(f"brak wzorca {nazwa}.xml - uruchom z HFB_KSEF_ZAPISZ_WZORCE=1")
		with open(sciezka, encoding="utf-8") as f:
			wzorzec = f.read()
		self.maxDiff = None
		self.assertEqual(aktualny, wzorzec, f"XML różni się od wzorca {nazwa}.xml")
