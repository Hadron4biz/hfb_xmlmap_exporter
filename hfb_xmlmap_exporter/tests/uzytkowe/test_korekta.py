from odoo.exceptions import UserError
from odoo.tests import tagged

from ..common import KsefTestCommon, SZABLON_UNIWERSALNY


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKorekta(KsefTestCommon):
	"""Korekta faktury wysłanej do KSeF (strona 05, scenariusz 32)."""

	def test_korekta_wymaga_numeru_ksef(self):
		faktura = self.hfb_faktura(zatwierdz=True)
		with self.assertRaises(UserError):
			faktura.action_create_ksef_correction()

	def test_korekta_wymaga_zatwierdzonej_faktury(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.ksef_number = "1234563218-20261102-000000000000-00"
		with self.assertRaises(UserError):
			faktura.action_create_ksef_correction()

	def _korekta(self, faktura):
		self.hfb_nadaj_numer_ksef(faktura)
		action = faktura.action_create_ksef_correction()
		return self.env["account.move"].browse(action["res_id"])

	def test_korekta_tworzy_kor_powiazana(self):
		faktura = self.hfb_faktura(zatwierdz=True)
		korekta = self._korekta(faktura)
		self.assertEqual(korekta.ksef_rodzaj_faktury, "KOR")
		self.assertEqual(korekta.ksef_corrects_move_id, faktura)
		self.assertEqual(korekta.state, "draft")

	def test_korekta_dostaje_szablon_providera_wysylki(self):
		"""Szablon eksportu providera, przez którego wysłano fakturę korygowaną (jej log wysyłki)."""
		szablon_providera = self._hfb_wczytaj_szablon(SZABLON_UNIWERSALNY)
		provider = self.hfb_provider_eksportu(szablon_providera)
		faktura = self.hfb_faktura()  # z jawnie wskazanym, innym szablonem
		faktura.ksef_log_id = self.env["communication.log"].sudo().create({
			"direction": "export", "provider_id": provider.id,
		})
		self.assertEqual(self._korekta(faktura).xml_export_template_id, szablon_providera)

	def test_korekta_bez_providera_dostaje_szablon_faktury(self):
		faktura = self.hfb_faktura()
		self.assertEqual(self._korekta(faktura).xml_export_template_id, faktura.xml_export_template_id)

	def test_korekta_ceny_zgodna_z_xsd_i_wzorcem(self):
		faktura = self.hfb_faktura(pozycje=((2, 10.0), (1, 100.0)))
		korekta = self._korekta(faktura)
		korekta.invoice_line_ids.sorted("sequence")[1].price_unit = 80.0
		korekta.invoice_date = "2026-11-10"
		korekta.ref = "Rabat po sprzedaży"  # PrzyczynaKorekty
		korekta.ksef_correction_type = "2"  # TypKorekty: w dacie wystawienia korekty
		korekta.action_post()
		self.assertEqual(self.hfb_bledy_xsd(korekta), [])
		self.assertXmlZgodnyZeWzorcem("kor_zmiana_ceny", self.hfb_xml(korekta))

	def test_duplikat_dostaje_szablon_providera(self):
		self.hfb_provider_eksportu()
		faktura = self.hfb_faktura(zatwierdz=False)
		self.assertEqual(faktura.copy().xml_export_template_id, self.szablony["VAT"])

	# --- nota techniczna korekty KSeF i dzienniki (#24) ---

	def _nota(self, faktura):
		"""Nota kredytowa odwracająca fakturę korygowaną (wyszukiwanie bez kontekstu listy faktur)."""
		return self.env["account.move"].search([("reversed_entry_id", "=", faktura.id)])

	def _lista(self, rodzaj, ids, domena=None):
		"""Wyszukiwanie jak z menu Faktury / Noty kredytowe (kontekst akcji: default_move_type)."""
		Move = self.env["account.move"].with_context(default_move_type=rodzaj)
		return Move.search([("id", "in", ids)] + (domena or []))

	def _ustaw(self, **wartosci):
		self.env["res.config.settings"].create(wartosci).execute()

	def _dziennik(self, nazwa, kod):
		return self.env["account.journal"].create({
			"name": nazwa, "code": kod, "type": "sale", "company_id": self.env.company.id,
		})

	def test_korekta_oznacza_note_techniczna(self):
		faktura = self.hfb_faktura()
		korekta = self._korekta(faktura)
		nota = self._nota(faktura)
		self.assertEqual(len(nota), 1)
		self.assertEqual(nota.move_type, "out_refund")
		self.assertTrue(nota.ksef_nota_techniczna)
		self.assertFalse(korekta.ksef_nota_techniczna)
		self.assertFalse(faktura.ksef_nota_techniczna)

	def test_nota_techniczna_ukryta_na_listach_domyslnie(self):
		"""Domyślnie (przełącznik włączony) nota techniczna nie jest widoczna na listach faktur i not."""
		self.assertTrue(self.env["res.config.settings"].create({}).ksef_ukryj_noty_techniczne)
		faktura = self.hfb_faktura()
		korekta = self._korekta(faktura)
		nota = self._nota(faktura)
		ids = [faktura.id, korekta.id, nota.id]
		self.assertEqual(self._lista("out_invoice", ids), faktura | korekta)
		self.assertEqual(self._lista("out_refund", ids), faktura | korekta)
		# filtr „Noty techniczne KSeF” pokazuje je mimo przełącznika
		self.assertEqual(self._lista("out_invoice", ids, [("ksef_nota_techniczna", "=", True)]), nota)
		# poza listami faktur (np. raporty, rozrachunki) nota jest widoczna
		self.assertEqual(self.env["account.move"].search([("id", "in", ids)]), faktura | korekta | nota)

	def test_nota_techniczna_widoczna_po_wylaczeniu(self):
		faktura = self.hfb_faktura()
		self._korekta(faktura)
		nota = self._nota(faktura)
		self._ustaw(ksef_ukryj_noty_techniczne=False)
		self.assertFalse(self.env["res.config.settings"].create({}).ksef_ukryj_noty_techniczne)
		self.assertEqual(self._lista("out_invoice", [nota.id]), nota)
		self._ustaw(ksef_ukryj_noty_techniczne=True)
		self.assertFalse(self._lista("out_invoice", [nota.id]))

	def test_korekta_i_nota_w_dziennikach_z_ustawien(self):
		dziennik_korekt = self._dziennik("Korekty KSeF", "KOR")
		dziennik_not = self._dziennik("Noty techniczne KSeF", "NTK")
		self._ustaw(ksef_correction_journal_id=dziennik_korekt.id,
					ksef_technical_refund_journal_id=dziennik_not.id)
		faktura = self.hfb_faktura()
		korekta = self._korekta(faktura)
		nota = self._nota(faktura)
		self.assertEqual(korekta.journal_id, dziennik_korekt)
		self.assertEqual(nota.journal_id, dziennik_not)
		self.assertEqual(nota.state, "posted")
		korekta.invoice_line_ids[0].price_unit = 80.0
		korekta.invoice_date = "2026-11-10"
		korekta.ref = "Rabat po sprzedaży"
		korekta.ksef_correction_type = "2"
		korekta.action_post()
		self.assertTrue(korekta.name.startswith("KOR"), korekta.name)
		self.assertEqual(self.hfb_bledy_xsd(korekta), [])

	def test_korekta_bez_ustawien_w_dzienniku_faktury(self):
		faktura = self.hfb_faktura()
		korekta = self._korekta(faktura)
		self.assertEqual(korekta.journal_id, faktura.journal_id)
		self.assertEqual(self._nota(faktura).journal_id, faktura.journal_id)

	def test_oznaczenie_istniejacych_not_technicznych(self):
		"""Migracja: noty odwracające faktury z korektą KSeF dostają znacznik; inne noty - nie."""
		faktura = self.hfb_faktura()
		self._korekta(faktura)
		nota = self._nota(faktura)
		nota.ksef_nota_techniczna = False
		zwykla = self.hfb_faktura()
		self.env["account.move.reversal"].with_context(
			active_ids=zwykla.ids, active_model="account.move",
		).create({"journal_id": zwykla.journal_id.id, "reason": "zwrot"}).refund_moves()
		zwykla_nota = self._nota(zwykla)
		self.assertTrue(zwykla_nota)

		self.env["account.move"]._ksef_oznacz_noty_techniczne()

		self.assertTrue(nota.ksef_nota_techniczna)
		self.assertFalse(zwykla_nota.ksef_nota_techniczna)

	def test_ustawienia_podpowiadaja_puste_dzienniki(self):
		"""Puste dzienniki: w sekcji XET Base podpowiedź (dziennik faktur, luki w numeracji not)."""
		arch = self.env["res.config.settings"].get_views([(False, "form")])["views"]["form"]["arch"]
		for id_podpowiedzi in ("ksef_correction_journal_hint", "ksef_technical_refund_journal_hint"):
			self.assertIn(id_podpowiedzi, arch)
		self.assertIn("luki w numeracji", arch)
