from datetime import datetime

from lxml import etree

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..common import KsefTestCommon, binarne
from ...models.ksef_odtworzenie_sprzedazy import ZADANIE_DO_WYJASNIENIA


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestOdtworzenieSprzedazy(KsefTestCommon):
	"""Odtwarzanie faktur sprzedaży z KSeF (#44, etap 1): kierunek z zadania importu (Subject1).

	Faktura „wystawiona poza bazą” = XML z szablonu firmy testowej z innym numerem P_2; faktura
	źródłowa w bazie traci numer KSeF, żeby nie była duplikatem odtwarzanej.
	"""

	META = {
		"invoiceNumber": "FV/HIST/1",
		"issueDate": "2026-11-02",
		"invoicingDate": "2026-11-02T10:00:00.1234567+00:00",
		"acquisitionDate": "2026-11-02T10:00:42.7654321+00:00",
	}

	def setUp(self):
		super().setUp()
		self.provider = self.hfb_provider_importu()
		self.zadanie = self.env["communication.log"].sudo().create({
			"direction": "import",
			"provider_id": self.provider.id,
			"ksef_import_params": {"subject_type": "Subject1"},
		})

	# ------------------------------------------------------------------
	def _xml(self, faktura, p2="FV/HIST/1", rodzaj=None, nip_nabywcy=None):
		"""XML faktury jak wystawionej w innym systemie: numer P_2, opcjonalnie rodzaj i NIP nabywcy."""
		root = etree.fromstring(self.hfb_xml(faktura))
		root.xpath("//*[local-name()='Fa']/*[local-name()='P_2']")[0].text = p2
		if rodzaj:
			root.xpath("//*[local-name()='RodzajFaktury']")[0].text = rodzaj
		if nip_nabywcy:
			root.xpath("//*[local-name()='Podmiot2']/*[local-name()='DaneIdentyfikacyjne']"
				"/*[local-name()='NIP']")[0].text = nip_nabywcy
		return etree.tostring(root, xml_declaration=True, encoding="UTF-8")

	def _bez_numeru(self, *faktury):
		for faktura in faktury:
			faktura.with_context(ksef_bez_blokady=True).ksef_number = False

	def _odtworz(self, xml_bytes, numer, zadanie=None, meta=None, nazwa=None):
		log = self.env["communication.log"].sudo().create({
			"direction": "import",
			"provider_id": self.provider.id,
			"parent_id": (zadanie or self.zadanie).id,
			"file_name": nazwa or f"KSeF_{numer}.xml",
			"file_data": binarne(xml_bytes),
			"ksef_invoice_number": numer,
			"ksef_metadane_faktury": meta if meta is not None else self.META,
		})
		return log.action_restore_ksef_invoice()

	def _faktura_z_numerem(self, pozycje=((2, 10.0), (1, 99.99)), sufiks="00"):
		faktura = self.hfb_faktura(pozycje=pozycje)
		self.hfb_nadaj_numer_ksef(faktura, sufiks)
		return faktura

	# ------------------------------------------------------------------
	def test_vat_zaksiegowana_i_oznaczona_jako_wyslana(self):
		zrodlo = self._faktura_z_numerem()
		numer = zrodlo.ksef_number
		xml = self._xml(zrodlo)
		self._bez_numeru(zrodlo)

		f = self._odtworz(xml, numer)

		self.assertEqual(f.move_type, "out_invoice")
		self.assertEqual(f.state, "posted")
		self.assertEqual(f.journal_id.type, "sale")
		self.assertEqual(f.ref, "FV/HIST/1")
		self.assertNotEqual(f.name, "FV/HIST/1")		# numer z sekwencji dziennika
		self.assertEqual(str(f.invoice_date), "2026-11-02")
		self.assertEqual(f.date, f.invoice_date)		# data księgowania = data wystawienia
		self.assertFalse(f.activity_ids)
		self.assertEqual(f.partner_id, self.klient)
		self.assertEqual(f.ksef_number, numer)
		self.assertTrue(f.ksef_odtworzona)
		self.assertEqual(f.ksef_sent_state, "success")
		self.assertEqual(f.ksef_accepted_state, "success")
		self.assertEqual(f.ksef_sent_date, datetime(2026, 11, 2, 10, 0, 0))
		self.assertEqual(f.ksef_accepted_date, datetime(2026, 11, 2, 10, 0, 42))
		self.assertEqual(f.ksef_rodzaj_faktury, "VAT")
		self.assertAlmostEqual(f.amount_untaxed, zrodlo.amount_untaxed, places=2)
		self.assertAlmostEqual(f.amount_tax, zrodlo.amount_tax, places=2)
		self.assertAlmostEqual(f.amount_total, zrodlo.amount_total, places=2)
		podatki = f.invoice_line_ids.tax_ids
		self.assertTrue(podatki)
		self.assertEqual(set(podatki.mapped("type_tax_use")), {"sale"})
		self.assertEqual(f.ksef_process_state, "imported")
		self.assertEqual(f.ksef_process_message, "Faktura odtworzona z KSeF")
		wpis = "\n".join(f.message_ids.mapped("body"))
		self.assertIn("Faktura odtworzona z KSeF", wpis)
		self.assertIn("FV/HIST/1", wpis)
		self.assertIn(numer, wpis)

	def test_przez_kolejke_bez_bledu_blokady(self):
		"""Odtworzenie przez operację restore_invoice (kolejka) – zapis stanu po zaksięgowaniu bez błędu (#37)."""
		zrodlo = self._faktura_z_numerem()
		numer = zrodlo.ksef_number
		xml = self._xml(zrodlo)
		self._bez_numeru(zrodlo)
		log = self.env["communication.log"].sudo().create({
			"direction": "import",
			"provider_id": self.provider.id,
			"parent_id": self.zadanie.id,
			"file_data": binarne(xml),
			"ksef_invoice_number": numer,
			"ksef_metadane_faktury": self.META,
		})

		wynik = log._execute_python_restore_invoice(None, {})

		self.assertTrue(wynik["success"], wynik.get("error"))
		f = self.env["account.move"].browse(wynik["data"]["move_id"])
		self.assertEqual(f.state, "posted")
		self.assertEqual(f.move_type, "out_invoice")

	def test_dziennik_z_zadania(self):
		dziennik = self.env["account.journal"].create({
			"name": "Sprzedaż – odtworzona z KSeF", "code": "KSOD", "type": "sale",
			"company_id": self.env.company.id,
		})
		zadanie = self.env["communication.log"].sudo().create({
			"direction": "import",
			"provider_id": self.provider.id,
			"ksef_import_params": {"subject_type": "Subject1", "journal_id": dziennik.id},
		})
		zrodlo = self._faktura_z_numerem()
		numer = zrodlo.ksef_number
		xml = self._xml(zrodlo)
		self._bez_numeru(zrodlo)

		f = self._odtworz(xml, numer, zadanie=zadanie)

		self.assertEqual(f.journal_id, dziennik)
		self.assertEqual(f.state, "posted")
		self.assertTrue(f.name.startswith("KSOD"), f.name)

	def test_nabywca_spoza_bazy_odtworzony_z_podmiot2(self):
		zrodlo = self._faktura_z_numerem()
		numer = zrodlo.ksef_number
		# NIP fikcyjny, nieużywany w innych testach (import z katalogu zatwierdza partnera PL1111111111)
		xml = self._xml(zrodlo, nip_nabywcy="7777777777")
		self._bez_numeru(zrodlo)
		Partner = self.env["res.partner"].with_context(active_test=False)
		self.assertFalse(Partner.search([("vat", "ilike", "7777777777")]))

		f = self._odtworz(xml, numer)

		self.assertEqual(f.partner_id.vat and f.partner_id.vat[-10:], "7777777777")
		self.assertNotEqual(f.partner_id, self.env.company.partner_id)

	def test_korekta_powiazana_z_odtworzona_faktura(self):
		zrodlo = self.hfb_faktura(pozycje=((2, 10.0), (1, 100.0)))
		self.hfb_nadaj_numer_ksef(zrodlo)
		numer = zrodlo.ksef_number
		korekta = self.env["account.move"].browse(zrodlo.action_create_ksef_correction()["res_id"])
		korekta.write({"invoice_date": "2026-11-10", "ref": "Rabat po sprzedaży", "ksef_correction_type": "2"})
		korekta.invoice_line_ids.sorted("sequence")[1].price_unit = 80.0
		korekta.action_post()
		self.hfb_nadaj_numer_ksef(korekta, "01")
		numer_kor = korekta.ksef_number
		xml, xml_kor = self._xml(zrodlo), self._xml(korekta, p2="FV/HIST/1/K")
		self._bez_numeru(zrodlo, korekta)

		f = self._odtworz(xml, numer)
		k = self._odtworz(xml_kor, numer_kor)

		self.assertEqual(k.move_type, "out_refund")
		self.assertEqual(k.ksef_rodzaj_faktury, "KOR")
		self.assertEqual(k.reversed_entry_id, f)
		self.assertEqual(k.partner_id, self.klient)
		self.assertEqual(k.journal_id.type, "sale")
		self.assertEqual(k.state, "posted")
		self.assertEqual(k.ksef_przyczyna_korekty, "Rabat po sprzedaży")
		self.assertEqual(str(k.date), "2026-11-10")		# data wystawienia korekty, nie data sprzedaży
		self.assertAlmostEqual(k.amount_total, 24.6, places=2)

	def test_korekta_zwiekszajaca_jako_faktura_sprzedazy(self):
		"""Podwyżka ceny 100 -> 120 (2.106): faktura sprzedaży z rodzajem KOR, zaksięgowana, +20 netto."""
		zrodlo = self.hfb_faktura(pozycje=((2, 10.0), (1, 100.0)))
		self.hfb_nadaj_numer_ksef(zrodlo)
		numer = zrodlo.ksef_number
		korekta = self.env["account.move"].browse(zrodlo.action_create_ksef_correction()["res_id"])
		korekta.write({"invoice_date": "2026-11-10", "ref": "Dopłata", "ksef_correction_type": "2"})
		korekta.invoice_line_ids.sorted("sequence")[1].price_unit = 120.0
		korekta.action_post()
		self.hfb_nadaj_numer_ksef(korekta, "01")
		numer_kor = korekta.ksef_number
		xml, xml_kor = self._xml(zrodlo), self._xml(korekta, p2="FV/HIST/1/K")
		self._bez_numeru(zrodlo, korekta)

		self._odtworz(xml, numer)
		k = self._odtworz(xml_kor, numer_kor)

		self.assertEqual(k.move_type, "out_invoice")
		self.assertEqual(k.ksef_rodzaj_faktury, "KOR")
		self.assertEqual(k.state, "posted")
		self.assertEqual(k.ksef_numer_korygowanej, numer)
		self.assertAlmostEqual(k.amount_untaxed, 20.0, places=2)
		self.assertAlmostEqual(k.amount_total, 24.6, places=2)

	def test_korekty_zaliczki_rozliczenia_i_upr(self):
		"""UPR (rodzaj w XML faktury VAT) – out_invoice; KOR_ZAL i KOR_ROZ (rodzaj w XML korekty
		zmniejszającej) – out_refund."""
		zrodlo = self.hfb_faktura(pozycje=((2, 10.0), (1, 100.0)))
		self.hfb_nadaj_numer_ksef(zrodlo)
		korekta = self.env["account.move"].browse(zrodlo.action_create_ksef_correction()["res_id"])
		korekta.write({"invoice_date": "2026-11-10", "ref": "Rabat", "ksef_correction_type": "2"})
		korekta.invoice_line_ids.sorted("sequence")[1].price_unit = 80.0
		korekta.action_post()
		xml, xml_kor = self.hfb_xml(zrodlo), self.hfb_xml(korekta)
		self._bez_numeru(zrodlo)
		for i, (rodzaj, zrodlowy, typ) in enumerate((("UPR", xml, "out_invoice"),
				("KOR_ZAL", xml_kor, "out_refund"), ("KOR_ROZ", xml_kor, "out_refund"))):
			with self.subTest(rodzaj=rodzaj):
				root = etree.fromstring(zrodlowy)
				root.xpath("//*[local-name()='Fa']/*[local-name()='P_2']")[0].text = f"FV/HIST/{rodzaj}"
				root.xpath("//*[local-name()='RodzajFaktury']")[0].text = rodzaj
				f = self._odtworz(etree.tostring(root, xml_declaration=True, encoding="UTF-8"),
					f"1234563218-20261102-00000000009{i}-00")
				self.assertEqual(f.move_type, typ)
				self.assertEqual(f.ksef_rodzaj_faktury, rodzaj)
				self.assertTrue(f.ksef_odtworzona)

	def test_ponowne_odtworzenie_bez_duplikatu(self):
		zrodlo = self._faktura_z_numerem()
		numer = zrodlo.ksef_number
		xml = self._xml(zrodlo)
		self._bez_numeru(zrodlo)

		pierwsza = self._odtworz(xml, numer)
		druga = self._odtworz(xml, numer, nazwa="b.xml")

		self.assertEqual(pierwsza, druga)

	def test_faktura_z_numerem_w_bazie_nie_jest_odtwarzana_ponownie(self):
		"""Faktura sprzedaży wysłana z tej bazy (ten sam numer KSeF) – zwracana istniejąca, bez nowej."""
		zrodlo = self._faktura_z_numerem()

		f = self._odtworz(self.hfb_xml(zrodlo), zrodlo.ksef_number)

		self.assertEqual(f, zrodlo)

	def test_sprzedawca_inny_niz_firma_odrzucony(self):
		"""Zadanie sprzedaży, a w XML sprzedawcą jest inny podmiot (np. faktura zakupu) – błąd."""
		zrodlo = self._faktura_z_numerem()
		xml = self._xml(zrodlo)
		self._bez_numeru(zrodlo)
		self.hfb_jako_nabywca()		# firma ma teraz NIP nabywcy, sprzedawca w XML to ktoś inny

		with self.assertRaisesRegex(ValidationError, "nie jest sprzedażą tej firmy"):
			self._odtworz(xml, "1234563218-20261102-000000000077-00")

	def test_faktura_samemu_sobie_odrzucona(self):
		zrodlo = self._faktura_z_numerem()
		xml = self._xml(zrodlo, nip_nabywcy="1234563218")
		self._bez_numeru(zrodlo)

		with self.assertRaisesRegex(ValidationError, "samemu sobie"):
			self._odtworz(xml, "1234563218-20261102-000000000078-00")

	def test_data_blokady_projekt_z_opisem_i_zadaniem(self):
		"""Data wystawienia w okresie zamkniętym: bez księgowania z przesuniętą datą – projekt, opis, zadanie."""
		zrodlo = self._faktura_z_numerem()
		numer = zrodlo.ksef_number
		xml = self._xml(zrodlo)
		self._bez_numeru(zrodlo)
		self.env.company.sudo().fiscalyear_lock_date = "2026-11-30"

		f = self._odtworz(xml, numer)

		self.assertEqual(f.state, "draft")
		self.assertEqual(str(f.invoice_date), "2026-11-02")
		self.assertEqual(str(f.date), "2026-11-02")
		self.assertTrue(f.ksef_odtworzona)
		self.assertEqual(f.activity_ids.mapped("summary"), [ZADANIE_DO_WYJASNIENIA])
		wpis = "\n".join(f.message_ids.mapped("body"))
		self.assertIn("nie została zaksięgowana", wpis)
		self.assertIn("2026-11-30", wpis)
		self.assertIn(f, self.env["account.move"].search(
			[("ksef_odtworzona", "=", True), ("state", "=", "draft")]))

	def test_po_odblokowaniu_wyjatkiem_ksiegowana_z_data_wystawienia(self):
		"""Okres zamknięty, ale z wyjątkiem od daty blokady (account.lock_exception) – zaksięgowana z P_1."""
		zrodlo = self._faktura_z_numerem()
		numer = zrodlo.ksef_number
		xml = self._xml(zrodlo)
		self._bez_numeru(zrodlo)
		self.env.company.sudo().fiscalyear_lock_date = "2026-11-30"
		self.env["account.lock_exception"].sudo().create({
			"company_id": self.env.company.id, "user_id": False,
			"fiscalyear_lock_date": "2026-10-31", "reason": "test #44",
		})

		f = self._odtworz(xml, numer)

		self.assertEqual(f.state, "posted")
		self.assertEqual(str(f.date), "2026-11-02")
		self.assertFalse(f.activity_ids)

	def test_metadane_w_zleceniu_z_listy(self):
		wartosci = self.zadanie._ksef_wartosci_zlecenia_importu(dict(self.META, ksefNumber="X", inne="pomijane"))
		self.assertEqual(wartosci["ksef_metadane_faktury"], self.META)
		bez = self.zadanie._ksef_wartosci_zlecenia_importu({"ksefNumber": "X"})
		self.assertFalse(bez["ksef_metadane_faktury"])

	def test_zakup_bez_zmian_przy_zadaniu_bez_typu_podmiotu(self):
		"""Zlecenie zadania bez Subject1 (zakupy) – odtworzenie jak dotąd (zakup)."""
		zadanie = self.env["communication.log"].sudo().create({
			"direction": "import", "provider_id": self.provider.id,
			"ksef_import_params": {"subject_type": "Subject2"},
		})
		xml = self.hfb_xml(self.hfb_faktura())
		self.hfb_jako_nabywca()

		f = self._odtworz(xml, "1234563218-20261102-000000000079-00", zadanie=zadanie)

		self.assertEqual(f.move_type, "in_invoice")
		self.assertEqual(f.state, "draft")
		self.assertFalse(f.ksef_odtworzona)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestOdtworzenieSprzedazyZaliczki(KsefTestCommon):
	"""ZAL i ROZ sprzedaży odtworzone z KSeF: ROZ łączy się z odtworzoną ZAL, kwoty jak w dokumencie."""

	def _zal_i_roz(self):
		zamowienie = self.env["sale.order"].create({
			"partner_id": self.klient.id,
			"date_order": "2026-11-02",
			"order_line": [(0, 0, {
				"product_id": self.produkt.id, "product_uom_qty": 2, "price_unit": 500.0,
				"tax_id": [(6, 0, self.vat23.ids)],  # Odoo 18: tax_id (od 19: tax_ids)
			})],
		})
		zamowienie.action_confirm()

		def fakturuj(**wartosci):
			kreator = self.env["sale.advance.payment.inv"].with_context(
				active_model="sale.order", active_ids=zamowienie.ids).create(wartosci)
			przed = zamowienie.invoice_ids
			kreator.create_invoices()
			faktura = zamowienie.invoice_ids - przed
			faktura.write({"invoice_date": "2026-11-02", "xml_export_template_id": self.szablony["VAT"].id})
			faktura.action_post()
			self.hfb_nadaj_numer_ksef(faktura)
			return faktura

		zal = fakturuj(advance_payment_method="percentage", amount=30)
		roz = fakturuj(advance_payment_method="delivered")
		return zal, roz

	def test_zal_i_roz(self):
		zal, roz = self._zal_i_roz()
		numery = zal.ksef_number, roz.ksef_number
		xml_zal, xml_roz = self.hfb_xml(zal), self.hfb_xml(roz)
		for faktura in (zal, roz):
			faktura.with_context(ksef_bez_blokady=True).ksef_number = False
		provider = self.hfb_provider_importu()
		zadanie = self.env["communication.log"].sudo().create({
			"direction": "import", "provider_id": provider.id,
			"ksef_import_params": {"subject_type": "Subject1"},
		})

		def odtworz(xml, numer):
			return self.env["communication.log"].sudo().create({
				"direction": "import", "provider_id": provider.id, "parent_id": zadanie.id,
				"file_data": binarne(xml), "ksef_invoice_number": numer,
			}).action_restore_ksef_invoice()

		o_zal = odtworz(xml_zal, numery[0])
		o_roz = odtworz(xml_roz, numery[1])

		self.assertEqual((o_zal.move_type, o_zal.ksef_rodzaj_faktury, o_zal.state), ("out_invoice", "ZAL", "posted"))
		self.assertAlmostEqual(o_zal.amount_untaxed, 300.0, places=2)
		self.assertAlmostEqual(o_zal.amount_tax, 69.0, places=2)
		self.assertEqual((o_roz.move_type, o_roz.ksef_rodzaj_faktury), ("out_invoice", "ROZ"))
		self.assertEqual(o_roz.ksef_related_zal_ids, o_zal)
		self.assertAlmostEqual(o_roz.amount_untaxed, 700.0, places=2)
		self.assertAlmostEqual(o_roz.amount_tax, 161.0, places=2)
		self.assertAlmostEqual(o_roz.amount_total, 861.0, places=2)
