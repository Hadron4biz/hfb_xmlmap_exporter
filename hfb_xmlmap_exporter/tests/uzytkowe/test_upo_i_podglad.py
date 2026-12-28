from odoo.tests import tagged

from ..common import KsefTestCommon, binarne

# Minimalne UPO (struktura jak z KSeF, dane fikcyjne)
# (bez deklaracji XML - Odoo rozpoznaje wtedy text/plain, jak przy UPO z KSeF u testera)
UPO_XML = b"""<Potwierdzenie xmlns="http://upo.schematy.mf.gov.pl/KSeF/v4-3">
	<NazwaPodmiotuPrzyjmujacego>Ministerstwo Finansow</NazwaPodmiotuPrzyjmujacego>
	<NumerReferencyjnySesji>20261202-SE-0000000000-0000000000-00</NumerReferencyjnySesji>
	<Dokument>
		<NipSprzedawcy>1234563218</NipSprzedawcy>
		<NumerKSeFDokumentu>{numer}</NumerKSeFDokumentu>
		<NumerFaktury>{faktura}</NumerFaktury>
	</Dokument>
</Potwierdzenie>"""


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestUpoIPodglad(KsefTestCommon):
	"""UPO i podgląd faktury KSeF u zwykłego księgowego (zgłoszenie testera 2026-12-02)."""

	def _wyslana(self):
		faktura = self.hfb_nadaj_numer_ksef(self.hfb_faktura())
		log = self.env["communication.log"].sudo().create({
			"direction": "export",
			"provider_id": self.hfb_provider_importu().id,
			"document_model": "account.move",
			"document_id": faktura.id,
			"file_name": "faktura.xml",
			"file_data": binarne(self.hfb_xml(faktura)),
		})
		return faktura, log

	def _upo(self, faktura):
		return UPO_XML.replace(b"{numer}", faktura.ksef_number.encode()).replace(b"{faktura}", faktura.name.encode())

	def test_upo_zalacznik_i_pobranie(self):
		"""UPO po sprawdzeniu statusu: nazwa z numerem KSeF, typ XML, akcja „Drukuj potwierdzenie odbioru (UPO)” je znajduje."""
		faktura, log = self._wyslana()
		numer = faktura.ksef_number
		upo = self._upo(faktura)
		faktura.with_context(ksef_bez_blokady=True).ksef_number = False  # przed odpowiedzią KSeF faktura nie ma jeszcze numeru (#37: poza blokadą)
		log._store_upo_after_status({"ksefNumber": numer}, upo)
		self.assertEqual(faktura.ksef_number, numer)
		zalacznik = self.env["ir.attachment"].search([
			("res_model", "=", "account.move"), ("res_id", "=", faktura.id), ("name", "=like", "UPO%"),
		])
		self.assertEqual(zalacznik.name, f"UPO_{numer}.xml")
		self.assertEqual(zalacznik.mimetype, "application/xml")
		self.assertEqual(faktura._get_ksef_upo_data()["numer_ksef"], numer)

	def test_upo_zapisane_przed_poprawka(self):
		"""Faktury już wysłane: UPO_False.xml z typem text/plain też da się pobrać."""
		faktura, _log = self._wyslana()
		self.env["ir.attachment"].create({
			"name": "UPO_False.xml",
			"raw": self._upo(faktura),
			"res_model": "account.move",
			"res_id": faktura.id,
			"mimetype": "text/plain",
		})
		self.assertEqual(faktura._get_ksef_upo_data()["numer_ksef"], faktura.ksef_number)

	def test_podglad_faktury_ksef_bez_roli_administratora(self):
		"""Przycisk 'Faktura KSeF' działa bez roli Administrator i nie zmienia nazwy raportu."""
		ksiegowa = self.env["res.users"].create({
			"name": "Księgowa testowa",
			"login": "ksiegowa_testowa",
			"company_id": self.env.company.id,
			"company_ids": [(6, 0, self.env.company.ids)],
			"groups_id": [(6, 0, [  # Odoo 18 (od 19: group_ids)
				self.env.ref("account.group_account_manager").id,
				self.env.ref("hfb_xmlmap_exporter.group_communication_log_reader").id,
			])],
		})
		self.assertFalse(ksiegowa.has_group("base.group_system"))
		raport = self.env.ref("hfb_xmlmap_exporter.action_report_ksef_invoice").sudo()
		nazwa = raport.name
		faktura, _log = self._wyslana()
		akcja = faktura.with_user(ksiegowa).action_preview_ksef_pdf()
		self.assertEqual(akcja["type"], "ir.actions.act_url")
		self.assertEqual(raport.name, nazwa)

	def test_aktualizacja_przywraca_nazwe_raportu_we_wszystkich_jezykach(self):
		"""Stara wersja zapisywała nazwę raportu 'KSeF-<numer>' w języku użytkownika (pl_PL);
		aktualizacja z XML przywracała tylko en_US. Migracja przywraca nazwę we wszystkich językach (#2)."""
		self.env["res.lang"]._activate_lang("pl_PL")
		raport = self.env.ref("hfb_xmlmap_exporter.action_report_ksef_invoice").sudo()
		raport.with_context(lang="pl_PL").name = "KSeF-1234563218-20261202-0000000000-00.pdf"
		raport.with_context(lang="pl_PL").print_report_name = "Faktura KSeF-XML"  # wartość do 2.8 (#14)
		self.assertNotEqual(raport.with_context(lang="pl_PL").name, "Faktura XML-KSeF")

		self.env["account.move"]._ksef_przywroc_nazwe_raportu()

		self.assertEqual(raport.with_context(lang="pl_PL").name, "Faktura XML-KSeF")
		self.assertEqual(raport.with_context(lang="en_US").name, "Faktura XML-KSeF")
		for jezyk in ("pl_PL", "en_US"):
			self.assertEqual(raport.with_context(lang=jezyk).print_report_name,
				"'KSeF-%s' % (object.ksef_number or object.name)")

	def test_nazwa_pliku_przy_drukowaniu_z_menu(self):
		"""Menu Drukuj -> „Faktura XML-KSeF”: Odoo oblicza print_report_name jako wyrażenie Python
		(web/controllers/report.py: safe_eval(print_report_name, {'object': ..., 'time': time}))."""
		from odoo.tools.safe_eval import safe_eval, time  # jak kontroler Odoo (moduł time opakowany)
		raport = self.env.ref("hfb_xmlmap_exporter.action_report_ksef_invoice")
		faktura, _log = self._wyslana()
		try:
			nazwa = safe_eval(raport.print_report_name, {"object": faktura, "time": time})
		except Exception as e:  # noqa: BLE001 - kontroler Odoo łapie każdy wyjątek i zwraca błąd raportu
			self.fail(f"print_report_name „{raport.print_report_name}” nie jest poprawnym wyrażeniem: {e!r}")
		self.assertEqual(nazwa, f"KSeF-{faktura.ksef_number}")

	def test_wydruki_ksef_w_podmenu_drukuj(self):
		"""2.111: wydruk faktury z kodem QR i UPO w podmenu „Drukuj” formularza faktury (binding_type report),
		nie na liście akcji; nazwy bez emoji."""
		oczekiwane = {
			"hfb_xmlmap_exporter.action_ksef_invoice_print": "Drukuj fakturę KSeF z kodem QR",
			"hfb_xmlmap_exporter.action_show_ksef_upo": "Drukuj potwierdzenie odbioru (UPO)",
		}
		przypiecia = self.env["ir.actions.actions"].get_bindings("account.move")
		drukuj = {a["id"]: a for a in przypiecia.get("report", [])}
		akcje = {a["id"] for a in przypiecia.get("action", [])}
		for xmlid, nazwa in oczekiwane.items():
			akcja = self.env.ref(xmlid)
			self.assertEqual(akcja.binding_type, "report", xmlid)
			self.assertIn(akcja.id, drukuj, xmlid)
			self.assertNotIn(akcja.id, akcje, xmlid)
			self.assertEqual(drukuj[akcja.id]["name"], nazwa)
			self.assertEqual(drukuj[akcja.id]["binding_view_types"], "form")
			self.assertNotIn("domain", drukuj[akcja.id])		# akcja serwerowa – bez filtra raportów w menu

	def test_numer_ksef_z_upo_v4_3(self):
		"""download_upo (Python) czyta NumerKSeFDokumentu z UPO v4-3 (przestrzeń nazw MF) i zapisuje go na fakturze."""
		from unittest.mock import MagicMock, patch
		faktura, log = self._wyslana()
		numer = faktura.ksef_number
		faktura.with_context(ksef_bez_blokady=True).ksef_number = False  # stan sprzed odpowiedzi KSeF (#37)
		odpowiedz = MagicMock(content=UPO_XML.replace(b"{numer}", numer.encode()).replace(b"{faktura}", faktura.name.encode()))
		dane = {"context": {"upo": {"url": "https://ksef.invalid/upo", "referenceNumber": numer}}}

		with patch("odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef.requests.get",
				   return_value=odpowiedz):
			wynik = log._execute_python_download_upo(None, dane)

		self.assertEqual(wynik["data"]["numer_ksef_dokumentu"], numer)
		self.assertEqual(faktura.ksef_number, numer)

	def test_pdf_upo_czas_wygenerowania_w_strefie_uzytkownika(self):
		"""PDF UPO, stopka „Wygenerowano”: czas w strefie użytkownika, nie UTC serwera (#23)."""
		from datetime import datetime
		from unittest.mock import patch
		faktura, log = self._wyslana()
		log._store_upo_after_status({"ksefNumber": faktura.ksef_number}, self._upo(faktura))
		raport = self.env["report.hfb_xmlmap_exporter.report_ksef_upo"].with_context(tz="Europe/Warsaw")
		for utc, polski in (
			(datetime(2026, 12, 7, 12, 9, 23), "07.12.2026 13:09:23"),  # zima: UTC+1
			(datetime(2026, 7, 1, 10, 0, 0), "01.07.2026 12:00:00"),    # lato: UTC+2
		):
			with patch("odoo.fields.Datetime.now", return_value=utc):
				wartosci = raport._get_report_values(faktura.ids)
			self.assertEqual(wartosci["wygenerowano"], polski)
		szablon = self.env.ref("hfb_xmlmap_exporter.report_ksef_upo").arch_db
		self.assertNotIn("datetime.datetime.now()", szablon)
		self.assertRegex(szablon, r't-(out|esc)="wygenerowano"')
