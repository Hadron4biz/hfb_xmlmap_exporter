import ast
import os

from lxml import etree

from odoo.modules.module import get_module_path
from odoo.tests import tagged

from ..common import KsefTestCommon

KREATORY = ["ksef.certificate.import.wizard", "ksef.korekta.wizard", "ksef.offline.wizard",
	"ksef.korekta.techniczna.wizard", "ksef.wysylka.wizard"]
PREFIKS = "/hfb_xmlmap_exporter/"


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestPomocKontekstowa(KsefTestCommon):
	"""Pomoc kontekstowa (2.61): w każdym kreatorze KSeF blok .o_hfb_pomoc z odnośnikiem do istniejącej strony."""

	def test_kreatory_maja_pomoc_z_dzialajacym_odnosnikiem(self):
		modul = get_module_path("hfb_xmlmap_exporter")
		for model in KREATORY:
			arch = etree.fromstring(self.env[model].get_view(view_type="form")["arch"])
			bloki = arch.xpath("//div[hasclass('o_hfb_pomoc')]")
			self.assertEqual(len(bloki), 1, model)
			linki = bloki[0].xpath(".//a[hasclass('o_hfb_pomoc_link')]")
			self.assertEqual(len(linki), 1, model)
			href = linki[0].get("href").split("#")[0]
			self.assertTrue(href.startswith(PREFIKS), href)
			self.assertTrue(os.path.isfile(os.path.join(modul, href[len(PREFIKS):])), "%s: brak %s" % (model, href))

	def test_dziennik_not_niewidoczny_w_kreatorze_korekty(self):
		arch = etree.fromstring(self.env["ksef.korekta.wizard"].get_view(view_type="form")["arch"])
		pole = arch.xpath("//field[@name='dziennik_noty_id']")[0]
		# 2.221: przy fakturze VAT RR dziennik noty wybierany w kreatorze; korekta FA(3) (vat_rr = False) – ukryty
		self.assertTrue(pole.get("invisible") in ("1", "True", "true", "not vat_rr"), pole.get("invisible"))


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestListyFakturKsef(KsefTestCommon):
	"""Filtry i grupowanie wg rodzaju KSeF, menu „Faktury KSeF” w Klienci i Dostawcy (2.61)."""

	def test_filtry_i_grupowanie(self):
		for widok in ("account.view_account_invoice_filter", "account.view_account_bill_filter"):
			arch = etree.fromstring(self.env["account.move"].get_view(self.env.ref(widok).id, "search")["arch"])
			nazwy = set(arch.xpath("//filter/@name"))
			for nazwa in ("ksef_rodzaj_vat", "ksef_rodzaj_kor", "ksef_rodzaj_zal", "ksef_rodzaj_roz", "ksef_korekty",
					"ksef_z_numerem", "ksef_bez_numeru", "group_ksef_rodzaj"):
				self.assertIn(nazwa, nazwy, widok)

	def test_filtr_korekt_i_grupowanie_dzialaja(self):
		vat = self.hfb_faktura(zatwierdz=False)
		kor = self.hfb_faktura(zatwierdz=False)
		kor.ksef_rodzaj_faktury = "KOR"
		ids = [("id", "in", (vat | kor).ids)]
		self.assertEqual(self.env["account.move"].search(ids + [("ksef_rodzaj_faktury", "in", ["KOR", "KOR_ZAL", "KOR_ROZ"])]), kor)
		grupy = self.env["account.move"]._read_group(ids, ["ksef_rodzaj_faktury"], ["__count"])
		self.assertEqual({rodzaj for rodzaj, _ile in grupy}, {"VAT", "KOR"})

	def test_menu_faktury_ksef_pierwsze(self):
		for menu, rodzic in (("menu_ksef_faktury_sprzedaz", "account.menu_finance_receivables"),
				("menu_ksef_faktury_zakup", "account.menu_finance_payables")):
			pozycja = self.env.ref("hfb_xmlmap_exporter." + menu)
			self.assertEqual(pozycja.parent_id, self.env.ref(rodzic))
			self.assertEqual(pozycja.name, "Faktury KSeF")
			self.assertEqual(pozycja.parent_id.child_id.sorted(lambda m: (m.sequence, m.id))[0], pozycja)

	def test_faktury_ksef_sprzedaz_bez_not_technicznych(self):
		akcja = self.env.ref("hfb_xmlmap_exporter.action_ksef_faktury_sprzedaz")
		faktura = self.hfb_faktura(zatwierdz=False)
		nota = self.hfb_faktura(zatwierdz=False)
		nota.ksef_nota_techniczna = True
		znalezione = self.env["account.move"].search(ast.literal_eval(akcja.domain) + [("id", "in", (faktura | nota).ids)])
		self.assertEqual(znalezione, faktura)
