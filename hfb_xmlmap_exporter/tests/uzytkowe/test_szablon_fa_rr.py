"""2.212 (#49): szablon FA_RR(1) dostarczany z modułem – templates/ksef-fa_rr-1.xet.json.

Szablon powstaje z XSD FA_RR(1) kreatorem „Import schematu XSD” (struktura, typy, pliki zależne)
i z mapowania MAPOWANIE poniżej. Test porównuje szablon w templates/ z wygenerowanym;
HFB_KSEF_ZAPISZ_WZORCE=1 zapisuje szablon i wzorce XML.

Mapowanie: faktura VAT RR = faktura dostawcy w dzienniku VAT RR; Podmiot1 = rolnik (dostawca),
Podmiot2 = firma (nabywca, wystawca). Korekta KOR_VAT_RR (2.221): RodzajFaktury z pola, DaneFaKorygowanej,
sumy jako różnica, wiersze „przed” (StanPrzed) i „po”; Podmiot1K/Podmiot2K, NrFaKorygowany i faktura
korygowana spoza KSeF (NrKSeFN) – wyłączone.
"""
import ast
import json
import os
import uuid
from unittest.mock import patch

from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import Form, tagged
from odoo.tools.misc import file_path

from ..common import MODULE, binarne
from .test_fa_rr import DziennikVatRrCommon

FA_RR_XSD = "schemat_FA_RR(1)_v1-1E.xsd"
PLIK_SZABLONU = "ksef-fa_rr-1.xet.json"
NAZWA_SZABLONU = "ksef-fa_rr-1"
OPIS_SZABLONU = (
	"Szablon KSeF FA_RR(1) – faktura VAT RR (art. 116 ustawy o VAT) wystawiana przez nabywcę "
	"produktów rolnych od rolnika ryczałtowego; faktura dostawcy w dzienniku VAT RR, PLN i waluta obca"
)
UUID_NS = uuid.UUID("6f1d9c52-49a0-4e7a-9b1e-fa0000000001")

WYLACZONY = "False"
WALUTA_OBCA = "record.currency_id.name != 'PLN'"
WALUTA_OBCA_WIERSZ = "record.move_id.currency_id.name != 'PLN'"
ROLNIK = "record.partner_id.commercial_partner_id"
# 2.221: korekta KOR_VAT_RR – sumy jako różnica „korekta − faktura korygowana” (bez korekty: odjemna 0)
KOREKTA = "record.ksef_rodzaj_faktury == 'KOR_VAT_RR'"
KORYGOWANA = "record.ksef_corrects_move_id"


def stala(wartosc):
	return {"value_source": "constant", "value_constant": wartosc}


def pole(sciezka):
	return {"value_source": "field", "src_rel_path": sciezka}


def wyrazenie(kod, **inne):
	return dict({"value_source": "expression", "value_expr": kod}, **inne)


def kwota(kod):
	return wyrazenie("'%%.2f' %% (round(%s, 2) + 0.0)" % kod)


def warunek(kod):
	return {"condition_expr": kod}


def liczba(kod, miejsca):
	"""Liczba bez zbędnych zer (TIlosci – do 6, TKwotowy2 – do 8 miejsc po kropce)."""
	return wyrazenie("('%%.%df' %% (%s)).rstrip('0').rstrip('.')" % (miejsca, kod))


# xpath -> wartości węzła XET; węzły spoza listy – bez wartości (opcjonalne puste są pomijane)
MAPOWANIE = {
	# --- Naglowek ---
	"Faktura/Naglowek/KodFormularza": stala("FA_RR"),
	"Faktura/Naglowek/KodFormularza/kodSystemowy": stala("FA_RR (1)"),
	"Faktura/Naglowek/KodFormularza/wersjaSchemy": stala("1-1E"),
	"Faktura/Naglowek/WariantFormularza": stala("1"),
	"Faktura/Naglowek/DataWytworzeniaFa": wyrazenie(
		"record.create_date.strftime('%Y-%m-%dT%H:%M:%SZ') if record.create_date else False"),
	"Faktura/Naglowek/SystemInfo": stala("Odoo XET Base"),
	# --- Podmiot1: dostawca = rolnik ryczałtowy ---
	"Faktura/Podmiot1/DaneIdentyfikacyjne/NIP": wyrazenie(
		"''.join(c for c in (%s.vat or '') if c.isdigit())[-10:]" % ROLNIK),
	"Faktura/Podmiot1/DaneIdentyfikacyjne/Nazwa": pole("partner_id.commercial_partner_id.name"),
	"Faktura/Podmiot1/Adres/KodKraju": pole("partner_id.commercial_partner_id.country_id.code"),
	"Faktura/Podmiot1/Adres/AdresL1": pole("partner_id.commercial_partner_id.ksef_address_line"),
	"Faktura/Podmiot1/AdresKoresp": warunek(WYLACZONY),
	"Faktura/Podmiot1/DaneKontaktowe": warunek("%s.email or %s.phone" % (ROLNIK, ROLNIK)),
	"Faktura/Podmiot1/DaneKontaktowe/Email": pole("partner_id.commercial_partner_id.email"),
	"Faktura/Podmiot1/DaneKontaktowe/Telefon": pole("partner_id.commercial_partner_id.phone"),
	# --- Podmiot2: nabywca = firma (wystawca faktury VAT RR) ---
	"Faktura/Podmiot2/DaneIdentyfikacyjne/NIP": pole("company_id.vat_clean"),
	"Faktura/Podmiot2/DaneIdentyfikacyjne/Nazwa": pole("company_id.name"),
	"Faktura/Podmiot2/Adres/KodKraju": pole("company_id.country_id.code"),
	"Faktura/Podmiot2/Adres/AdresL1": pole("company_id.ksef_address_line"),
	"Faktura/Podmiot2/AdresKoresp": warunek(WYLACZONY),
	"Faktura/Podmiot2/DaneKontaktowe": warunek(WYLACZONY),
	"Faktura/Podmiot3": warunek(WYLACZONY),
	# --- FakturaRR ---
	"Faktura/FakturaRR/KodWaluty": pole("currency_id.name"),
	"Faktura/FakturaRR/P_1M": pole("company_id.city"),
	"Faktura/FakturaRR/P_4A": pole("ksef_rr_p4a"),
	"Faktura/FakturaRR/P_4B": pole("invoice_date"),
	"Faktura/FakturaRR/P_4C": pole("name"),
	"Faktura/FakturaRR/P_11_1": kwota("record.amount_untaxed - %s.amount_untaxed" % KORYGOWANA),
	# kwoty w PLN: faktura dostawcy ma kwoty *_signed ujemne – zmiana znaku (bez korekty = abs)
	"Faktura/FakturaRR/P_11_1W": dict(kwota("-(record.amount_untaxed_signed - %s.amount_untaxed_signed)" % KORYGOWANA),
		**warunek(WALUTA_OBCA)),
	"Faktura/FakturaRR/P_11_2": kwota("record.amount_tax - %s.amount_tax" % KORYGOWANA),
	"Faktura/FakturaRR/P_11_2W": dict(kwota("-(record.amount_tax_signed - %s.amount_tax_signed)" % KORYGOWANA),
		**warunek(WALUTA_OBCA)),
	"Faktura/FakturaRR/P_12_1": kwota("record.amount_total - %s.amount_total" % KORYGOWANA),
	"Faktura/FakturaRR/P_12_1W": dict(kwota("-(record.amount_total_signed - %s.amount_total_signed)" % KORYGOWANA),
		**warunek(WALUTA_OBCA)),
	"Faktura/FakturaRR/P_12_2": pole("ksef_rr_kwota_slownie"),
	"Faktura/FakturaRR/RodzajFaktury": wyrazenie("'KOR_VAT_RR' if %s else 'VAT_RR'" % KOREKTA),
	# korekta KOR_VAT_RR (2.221)
	"Faktura/FakturaRR/PrzyczynaKorekty": dict(pole("ksef_przyczyna_korekty"), **warunek(KOREKTA)),
	"Faktura/FakturaRR/TypKorekty": dict(pole("ksef_correction_type"), **warunek(KOREKTA)),
	"Faktura/FakturaRR/DaneFaKorygowanej": warunek(KOREKTA),
	"Faktura/FakturaRR/DaneFaKorygowanej/DataWystFaKorygowanej": wyrazenie("%s.invoice_date" % KORYGOWANA),
	"Faktura/FakturaRR/DaneFaKorygowanej/NrFaKorygowanej": wyrazenie("%s.name" % KORYGOWANA),
	"Faktura/FakturaRR/DaneFaKorygowanej/NrKSeF": stala("1"),
	"Faktura/FakturaRR/DaneFaKorygowanej/NrKSeFFaKorygowanej": pole("ksef_numer_korygowanej"),
	"Faktura/FakturaRR/DaneFaKorygowanej/NrKSeFN": warunek(WYLACZONY),
	"Faktura/FakturaRR/NrFaKorygowany": warunek(WYLACZONY),
	"Faktura/FakturaRR/Podmiot1K": warunek(WYLACZONY),
	"Faktura/FakturaRR/Podmiot2K": warunek(WYLACZONY),
	"Faktura/FakturaRR/DokumentZaplaty": warunek(WYLACZONY),
	"Faktura/FakturaRR/DodatkowyOpis": warunek(WYLACZONY),
	# --- FakturaRRWiersz: pozycje (record = pozycja faktury) ---
	"Faktura/FakturaRR/FakturaRRWiersz": {
		"loop_mode": "one2many", "loop_rel_field": "invoice_line_ids",
	},
	"Faktura/FakturaRR/FakturaRRWiersz/NrWierszaFa": pole("ksef_rr_nr_wiersza"),
	"Faktura/FakturaRR/FakturaRRWiersz/P_4AA": pole("ksef_rr_p4aa"),
	"Faktura/FakturaRR/FakturaRRWiersz/P_5": wyrazenie("record.name or record.product_id.display_name"),
	"Faktura/FakturaRR/FakturaRRWiersz/P_6A": wyrazenie("record.product_uom_id.name or 'szt'"),
	"Faktura/FakturaRR/FakturaRRWiersz/P_6B": liczba("record.quantity", 6),
	"Faktura/FakturaRR/FakturaRRWiersz/P_6C": pole("ksef_rr_klasa"),
	"Faktura/FakturaRR/FakturaRRWiersz/P_7": liczba(
		"record.price_subtotal / record.quantity if record.quantity else record.price_unit", 8),
	"Faktura/FakturaRR/FakturaRRWiersz/P_8": kwota("record.price_subtotal"),
	"Faktura/FakturaRR/FakturaRRWiersz/P_9": pole("ksef_rr_stawka"),
	"Faktura/FakturaRR/FakturaRRWiersz/P_10": kwota("record.price_total - record.price_subtotal"),
	"Faktura/FakturaRR/FakturaRRWiersz/P_11": kwota("record.price_total"),
	# wiersz „stan przed” – pozycja faktury korygowanej w pętli korekty (_ksef_rr_korekta_pozycje, kontekst
	# ksef_rr_korekta_id); XML samej faktury korygowanej – bez StanPrzed
	"Faktura/FakturaRR/FakturaRRWiersz/StanPrzed": dict(stala("1"),
		**warunek("record.move_id.id != record.env.context.get('ksef_rr_korekta_id', record.move_id.id)")),
	"Faktura/FakturaRR/FakturaRRWiersz/KursWaluty": dict(
		liczba("1 / record.move_id.invoice_currency_rate if record.move_id.invoice_currency_rate else 0", 6),
		**warunek(WALUTA_OBCA_WIERSZ)),
	"Faktura/FakturaRR/Rozliczenie": warunek(WYLACZONY),
	# --- Platnosc: przelew na rachunek rolnika (gdy jest na fakturze) ---
	"Faktura/FakturaRR/Platnosc": warunek("record.partner_bank_id"),
	"Faktura/FakturaRR/Platnosc/FormaPlatnosci": stala("1"),
	"Faktura/FakturaRR/Platnosc/PlatnoscInna": warunek(WYLACZONY),
	"Faktura/FakturaRR/Platnosc/OpisPlatnosci": warunek(WYLACZONY),
	"Faktura/FakturaRR/Platnosc/RachunekBankowy1/NrRB": wyrazenie("record.partner_bank_id.sanitized_account_number"),
	"Faktura/FakturaRR/Platnosc/RachunekBankowy1/SWIFT": pole("partner_bank_id.bank_id.bic"),
	"Faktura/FakturaRR/Platnosc/RachunekBankowy1/NazwaBanku": pole("partner_bank_id.bank_id.name"),
	"Faktura/FakturaRR/Platnosc/RachunekBankowy2": warunek(WYLACZONY),
	"Faktura/Stopka": warunek(WYLACZONY),
}


def _plik_szablonu():
	return os.path.join(os.path.dirname(file_path(f"{MODULE}/__manifest__.py")), "templates", PLIK_SZABLONU)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestGeneratorSzablonuFaRr(DziennikVatRrCommon):
	"""Szablon w templates/ = XSD FA_RR(1) (kreator) + MAPOWANIE."""

	def _xsd(self):
		with open(file_path(f"{MODULE}/tests/data/xsd/{FA_RR_XSD}"), "rb") as f:
			return f.read()

	def _zbuduj(self):
		self.env.user.group_ids += self.env.ref("hfb_xmlmap_exporter.group_xml_export_admin")

		def bez_sieci(model, url):
			raise UserError("brak sieci w testach: %s" % url)

		self.patch(type(self.env["xml.xsd.schema.wizard"]), "_download_xsd", bez_sieci)
		kreator = self.env["xml.xsd.schema.wizard"].create({
			"xsd_file": binarne(self._xsd()), "xsd_filename": FA_RR_XSD, "doc_direction": "in_invoice",
		})
		kreator.action_analyze()
		kreator.name = NAZWA_SZABLONU
		akcja = kreator.action_create_template()
		szablon = self.env["xml.export.template"].sudo().browse(akcja["res_id"])
		szablon.write({
			"uuid": str(uuid.uuid5(UUID_NS, NAZWA_SZABLONU)),
			"description": OPIS_SZABLONU,
			"model_id": self.env["ir.model"]._get_id("account.move"),
			"validate_on_export": True,
		})
		linie = self.env["ir.model.fields"]._get("account.move", "invoice_line_ids")
		wezly = {w.xpath: w for w in szablon.node_ids}
		brak = sorted(set(MAPOWANIE) - set(wezly))
		self.assertFalse(brak, "MAPOWANIE: brak węzłów w strukturze FA_RR(1): %s" % brak)
		for xpath, wezel in wezly.items():
			wartosci = dict(MAPOWANIE.get(xpath, {}))
			if wartosci.pop("loop_rel_field", None):
				wartosci.update({"loop_model_id": linie.model_id.id, "loop_rel_field_id": linie.id})
			wartosci.update({"uuid": str(uuid.uuid5(UUID_NS, xpath)), "state": "validated"})
			wezel.write(wartosci)
		return szablon

	def test_szablon_zgodny_z_generatorem(self):
		szablon = self._zbuduj()
		wygenerowany = self.env["xml.template.exporter"].export_template_json(szablon)
		sciezka = _plik_szablonu()
		if os.environ.get("HFB_KSEF_ZAPISZ_WZORCE") == "1":
			with open(sciezka, "w", encoding="utf-8") as f:
				f.write(wygenerowany + "\n")
			return
		if not os.path.exists(sciezka):
			self.skipTest(f"brak {PLIK_SZABLONU} – uruchom z HFB_KSEF_ZAPISZ_WZORCE=1")
		with open(sciezka, encoding="utf-8") as f:
			zapisany = json.load(f)
		self.maxDiff = None
		self.assertEqual(json.loads(wygenerowany), zapisany,
			f"templates/{PLIK_SZABLONU} różni się od generatora (MAPOWANIE)")


class SzablonFaRrCommon(DziennikVatRrCommon):
	"""Szablon FA_RR(1) z templates/ w dzienniku VAT RR, rolnik z adresem, podatek 7% RR, produkty."""

	def setUp(self):
		super().setUp()
		if not os.path.exists(_plik_szablonu()):
			self.skipTest(f"brak {PLIK_SZABLONU}")
		self.szablon_fa_rr = self._hfb_wczytaj_szablon(PLIK_SZABLONU)
		self.dziennik_rr.ksef_vat_rr_template_id = self.szablon_fa_rr
		self.rolnik.write({
			"street": "Wieś 12", "zip": "57-300", "city": "Kłodzko", "country_id": self.env.ref("base.pl").id,
		})
		self.env.company._ksef_uzupelnij_podatki()
		self.rr7 = self.env["account.tax"].search([
			("company_id", "=", self.env.company.id), ("type_tax_use", "=", "purchase"), ("name", "=", "7% RR")])
		tona = self.env.ref("uom.product_uom_ton")
		self.ziemniaki = self.env["product.product"].create({
			"name": "ziemniaki", "type": "consu", "ksef_rr_klasa": "1", "uom_id": tona.id})
		self.marchew = self.env["product.product"].create({
			"name": "marchew", "type": "consu", "ksef_rr_klasa": "1", "uom_id": tona.id})

	def _faktura(self, waluta=None, daty=("2026-04-10", "2026-04-11"), rachunek=False):
		pozycje = []
		for produkt, ilosc, cena, data in ((self.ziemniaki, 2, 1400.0, daty[0]), (self.marchew, 3, 2000.0, daty[1])):
			pozycje.append((0, 0, {
				"product_id": produkt.id, "name": produkt.name, "quantity": ilosc, "price_unit": cena,
				"product_uom_id": produkt.uom_id.id, "tax_ids": [(6, 0, self.rr7.ids)],
				"ksef_rr_data_nabycia": data,
			}))
		wartosci = {
			"move_type": "in_invoice", "journal_id": self.dziennik_rr.id, "partner_id": self.rolnik.id,
			"invoice_date": "2026-04-12", "date": "2026-04-12", "invoice_line_ids": pozycje,
		}
		if waluta:
			wartosci["currency_id"] = waluta.id
		if rachunek:
			wartosci["partner_bank_id"] = self.env["res.partner.bank"].create({
				"account_number": "PL61109010140000071219812874", "partner_id": self.rolnik.id}).id
		faktura = self.env["account.move"].create(wartosci)
		faktura.action_post()
		return faktura

	def _xml(self, faktura):
		self.assertEqual(faktura._ksef_vat_rr_bledy(), [])
		xml = self.hfb_xml(faktura)
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])
		return xml


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestSzablonFaRr(SzablonFaRrCommon):
	"""XML faktury VAT RR z szablonu FA_RR(1) – zgodny z XSD i z wzorcami (przykład 8 broszury MF)."""

	def test_vat_rr_pln_rozne_daty_nabycia(self):
		faktura = self._faktura()
		self.assertEqual((faktura.amount_untaxed, faktura.amount_tax, faktura.amount_total), (8800.0, 616.0, 9416.0))
		xml = self._xml(faktura)
		self.assertXmlZgodnyZeWzorcem("fa_rr_vat_pln", xml)
		root = etree.fromstring(xml)
		ns = {"rr": root.nsmap[None] if None in root.nsmap else root.nsmap.get("ns")}
		self.assertEqual(root.xpath("//rr:P_10/text()", namespaces=ns), ["196.00", "420.00"])
		self.assertEqual(root.xpath("//rr:P_4AA/text()", namespaces=ns), ["2026-04-10", "2026-04-11"])
		self.assertFalse(root.xpath("//rr:P_4A", namespaces=ns))
		self.assertEqual(root.xpath("//rr:P_12_2/text()", namespaces=ns),
			["dziewięć tysięcy czterysta szesnaście zł 00/100"])

	def test_vat_rr_wspolna_data_i_rachunek_rolnika(self):
		faktura = self._faktura(daty=("2026-04-10", "2026-04-10"), rachunek=True)
		xml = self._xml(faktura)
		self.assertXmlZgodnyZeWzorcem("fa_rr_vat_pln_rachunek", xml)
		root = etree.fromstring(xml)
		ns = {"rr": root.nsmap[None] if None in root.nsmap else root.nsmap.get("ns")}
		self.assertEqual(root.xpath("//rr:P_4A/text()", namespaces=ns), ["2026-04-10"])
		self.assertFalse(root.xpath("//rr:P_4AA", namespaces=ns))
		self.assertEqual(root.xpath("//rr:NrRB/text()", namespaces=ns), ["PL61109010140000071219812874"])

	def test_vat_rr_waluta_obca(self):
		eur = self.env.ref("base.EUR")
		eur.active = True
		self.env["res.currency.rate"].create({"name": "2026-04-10", "rate": 0.25, "currency_id": eur.id,
			"company_id": self.env.company.id})
		faktura = self._faktura(waluta=eur)
		xml = self._xml(faktura)
		self.assertXmlZgodnyZeWzorcem("fa_rr_vat_eur", xml)
		root = etree.fromstring(xml)
		ns = {"rr": root.nsmap[None] if None in root.nsmap else root.nsmap.get("ns")}
		self.assertEqual(root.xpath("//rr:KodWaluty/text()", namespaces=ns), ["EUR"])
		self.assertEqual(root.xpath("//rr:P_11_1W/text()", namespaces=ns), ["35200.00"])
		self.assertEqual(root.xpath("//rr:P_12_1W/text()", namespaces=ns), ["37664.00"])
		self.assertEqual(root.xpath("//rr:KursWaluty/text()", namespaces=ns), ["4", "4"])

	def test_vat_rr_kod_formularza_sesji(self):
		"""Nagłówek XML daje kod formularza sesji FA_RR (2.208)."""
		root = etree.fromstring(self._xml(self._faktura()))
		kod = root.find("{*}Naglowek/{*}KodFormularza")
		self.assertEqual((kod.get("kodSystemowy"), kod.get("wersjaSchemy"), kod.text), ("FA_RR (1)", "1-1E", "FA_RR"))


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestPrzebiegVatRr(SzablonFaRrCommon):
	"""Przebieg faktury VAT RR jak faktury sprzedaży (2.213): weryfikacja, wysyłka, UPO, blokada edycji."""

	def setUp(self):
		super().setUp()
		self.provider = self.hfb_provider_importu()
		self.szablon_fa_rr.sudo().provider_id = self.provider

	def _wyslij(self, faktura):
		Log = type(self.env["communication.log"])
		with patch.object(Log, "queue_for_sending", autospec=True, return_value=True):
			faktura.action_validate_template()
			self.assertEqual(faktura.xsd_validation_state, "valid")
			faktura.action_zatwierdz_wyslanie()
		return self.env["communication.log"].sudo().search([
			("document_model", "=", "account.move"), ("document_id", "=", faktura.id)], order="id desc", limit=1)

	def _w_ksef(self, faktura):
		faktura.with_context(ksef_bez_blokady=True).sudo().ksef_number = "7777777777-20260412-0A1B2C3D4E5F-01"
		return faktura

	def test_faktura_vat_rr_wystawiana_przez_firme(self):
		faktura = self._faktura()
		self.assertTrue(faktura.ksef_wystawiana)
		self.assertTrue(self.hfb_faktura().ksef_wystawiana)
		zwykla = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": self.klient.id,
			"invoice_date": "2026-04-12", "invoice_line_ids": [(0, 0, {"name": "x", "quantity": 1, "price_unit": 10})]})
		self.assertFalse(zwykla.ksef_wystawiana)

	def test_przyciski_wysylki_dla_faktury_vat_rr(self):
		arch = self.env["account.move"].get_view(self.env.ref("account.view_move_form").id, "form")["arch"]
		wezel = etree.fromstring(arch)
		for przycisk in ("action_validate_template", "action_zatwierdz_wyslanie"):
			for b in wezel.xpath("//button[@name='%s']" % przycisk):
				self.assertIn("not ksef_wystawiana", b.get("invisible"), przycisk)
		upo = wezel.xpath("//button[@name='action_ksef_pobierz_upo']")
		self.assertTrue(upo)
		self.assertIn("not ksef_wystawiana", upo[0].get("invisible"))

	def test_wysylka_tworzy_log_z_xml_fa_rr(self):
		faktura = self._faktura()
		log = self._wyslij(faktura)
		self.assertTrue(log)
		self.assertEqual(log.provider_id, self.provider)
		self.assertEqual(log.template_id, self.szablon_fa_rr)
		dane = log.file_data
		root = etree.fromstring(getattr(dane, "content", dane))
		kod = root.find("{*}Naglowek/{*}KodFormularza")
		self.assertEqual((kod.get("kodSystemowy"), kod.text), ("FA_RR (1)", "FA_RR"))
		self.assertEqual(root.find("{*}Podmiot1/{*}DaneIdentyfikacyjne/{*}NIP").text, "7777777777")

	def test_kontrole_blokuja_wysylke(self):
		faktura = self._faktura()
		self.rolnik.vat = False
		with self.assertRaisesRegex(UserError, "10-cyfrowego NIP"):
			faktura.action_zatwierdz_wyslanie()

	def test_blokada_po_zatwierdzeniu_i_przywrocenie(self):
		faktura = self._faktura()
		self.assertTrue(faktura.ksef_blokada_edycji)
		self.assertFalse(faktura.ksef_po_wysylce)
		with self.assertRaisesRegex(UserError, "Przywróć do projektu"):
			faktura.ref = "inny numer"
		with self.assertRaises(UserError):
			faktura.invoice_line_ids[0].quantity = 5
		with self.assertRaises(UserError):
			faktura.invoice_line_ids[0].product_id = self.marchew
		# przed wysyłką – przywrócenie do projektu
		self.assertTrue(faktura.show_reset_to_draft_button)
		faktura.button_draft()
		self.assertEqual(faktura.state, "draft")
		self.assertIn("przywrócona do projektu", faktura.message_ids[0].body)

	def test_po_wysylce_tylko_korekta(self):
		faktura = self._w_ksef(self._faktura())
		self.assertTrue(faktura.ksef_po_wysylce)
		self.assertFalse(faktura.show_reset_to_draft_button)
		with self.assertRaisesRegex(UserError, "jest w KSeF"):
			faktura.button_draft()
		# tytuł płatności (dane do przelewu) – jak zakup, poza blokadą
		faktura.payment_reference = "przelew rolnik"

	def test_upo_dla_faktury_vat_rr(self):
		faktura = self._w_ksef(self._faktura())
		zalacznik = self.env["ir.attachment"].create({"name": "UPO.xml", "raw": b"<UPO/>",
			"res_model": "account.move", "res_id": faktura.id})
		with patch.object(type(faktura), "_ksef_upo_zalacznik", return_value=zalacznik):
			faktura.action_ksef_pobierz_upo()
		self.assertEqual(faktura.ksef_upo_state, "success")

	def test_zwykla_faktura_dostawcy_bez_zmian(self):
		zwykla = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": self.klient.id,
			"invoice_date": "2026-04-12", "invoice_line_ids": [(0, 0, {"name": "x", "quantity": 1, "price_unit": 10})]})
		zwykla.action_post()
		self.assertFalse(zwykla.ksef_blokada_edycji)
		zwykla.ref = "FV/1"
		self._w_ksef(zwykla)
		with self.assertRaisesRegex(UserError, "UPO otrzymuje wystawca"):
			zwykla.action_ksef_pobierz_upo()

	def test_menu_faktury_vat_rr(self):
		akcja = self.env.ref("hfb_xmlmap_exporter.action_ksef_faktury_vat_rr")
		faktura = self._faktura()
		self.assertIn(faktura, self.env["account.move"].search(ast.literal_eval(akcja.domain)))
		formularz = Form(self.env["account.move"].with_context(default_move_type="in_invoice", ksef_vat_rr_domyslny=True))
		self.assertEqual(formularz.journal_id, self.dziennik_rr)
