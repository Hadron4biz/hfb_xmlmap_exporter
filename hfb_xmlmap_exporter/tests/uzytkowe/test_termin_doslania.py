from datetime import date, datetime

from odoo.tests import tagged

from .test_tryb_offline import TestTrybOffline


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestTerminDoslania(TestTrybOffline):
	"""Termin dosłania faktury offline wg rodzaju trybu i zdarzeń Latarni (tryby-offline.md, #27 etap 4, 2.50)."""

	def setUp(self):
		super().setUp()
		(self.awaria | self.niedostepnosc).unlink()		# zdarzenia z TestTrybOffline - każdy test tworzy własne

	def _zdarzenie(self, kategoria, start, koniec=None, nazwa=None):
		return self.Zdarzenie.create({"name": nazwa or kategoria, "category": kategoria, "environment": "production",
			"start": start, "end": koniec})

	def _faktura(self, tryb, data="2026-12-23", zdarzenie=None):
		faktura = self.hfb_faktura(data=data)
		faktura.write({"ksef_offline_mode": tryb, "ksef_offline_reason": "Test",
			"ksef_latarnia_zdarzenie_id": zdarzenie.id if zdarzenie else False})
		return faktura

	def test_offline24_nastepny_dzien_roboczy_po_swietach(self):
		"""23.12.2026 -> 24-27.12 wolne -> 28.12.2026, 23:59:59 czasu polskiego; wpis w chatterze."""
		faktura = self._faktura("offline24")
		self._proba_online(faktura, state="error")
		faktura.action_issue_ksef_offline()
		self.assertEqual(faktura.ksef_termin_doslania, datetime(2026, 12, 28, 22, 59, 59))
		self.assertIn("dzień roboczy po dacie wystawienia", faktura.ksef_termin_doslania_opis)
		self.assertIn("Termin dosłania do KSeF", " ".join(faktura.message_ids.mapped("body")))
		self.assertTrue(faktura.ksef_log_id.context_json["legal_deadline_at"].startswith("2026-12-28T22:59:59"))

	def test_offline_po_zakonczeniu_niedostepnosci(self):
		prace = self._zdarzenie("MAINTENANCE", datetime(2026, 12, 23, 20, 0), datetime(2026, 12, 24, 7, 0))
		self.assertEqual(self._faktura("offline", zdarzenie=prace)._ksef_wylicz_termin_doslania()[0], date(2026, 12, 28))

	def test_awaryjny_siedem_dni_i_reset_licznika(self):
		"""Awaria do 03.11 -> 7 dni roboczych (11.11 wolne) -> 13.11; kolejna awaria w tym okresie (do 16.11)
		liczy termin od nowa -> 25.11."""
		awaria = self._zdarzenie("FAILURE", datetime(2026, 11, 2, 8, 0), datetime(2026, 11, 3, 9, 0), "Awaria 1")
		faktura = self._faktura("awaryjny", data="2026-11-02", zdarzenie=awaria)
		self.assertEqual(faktura._ksef_wylicz_termin_doslania()[0], date(2026, 11, 13))
		self._zdarzenie("FAILURE", datetime(2026, 11, 10, 8, 0), datetime(2026, 11, 16, 9, 0), "Awaria 2")
		termin, opis = faktura._ksef_wylicz_termin_doslania()
		self.assertEqual(termin, date(2026, 11, 25))
		self.assertIn("Awaria 2", opis)

	def test_przyklad_z_dokumentacji_offline24_z_awaria(self):
		"""tryby-offline.md: offline24 08.07.2025, awaria 09.07-12.07 -> termin 22.07.2025."""
		self._zdarzenie("FAILURE", datetime(2025, 7, 9, 8, 0), datetime(2025, 7, 12, 10, 0))
		self.assertEqual(self._faktura("offline24", data="2025-07-08")._ksef_wylicz_termin_doslania()[0], date(2025, 7, 22))

	def test_awaria_po_terminie_nie_przesuwa(self):
		self._zdarzenie("FAILURE", datetime(2026, 12, 29, 8, 0), datetime(2026, 12, 29, 10, 0))
		self.assertEqual(self._faktura("offline24")._ksef_wylicz_termin_doslania()[0], date(2026, 12, 28))

	def test_zdarzenie_trwa_termin_nieznany(self):
		prace = self._zdarzenie("MAINTENANCE", datetime(2026, 12, 23, 8, 0))
		termin, opis = self._faktura("offline", zdarzenie=prace)._ksef_wylicz_termin_doslania()
		self.assertFalse(termin)
		self.assertIn("trwa", opis)

	def test_awaria_calkowita_w_okresie_dosylania(self):
		self._zdarzenie("TOTAL_FAILURE", datetime(2026, 12, 24, 8, 0), datetime(2026, 12, 25, 8, 0))
		termin, opis = self._faktura("offline24")._ksef_wylicz_termin_doslania()
		self.assertFalse(termin)
		self.assertIn("bez obowiązku", opis)

	def test_termin_przesuniety_zdejmuje_przekroczenie(self):
		faktura = self._faktura("offline24", data="2026-11-02")
		self._proba_online(faktura, state="error")
		faktura.action_issue_ksef_offline()
		self.assertTrue(faktura.ksef_termin_przekroczony)
		self._zdarzenie("FAILURE", datetime(2026, 11, 3, 8, 0))		# awaria w okresie dosyłania, trwa
		faktura._ksef_aktualizuj_termin_doslania()
		self.assertFalse(faktura.ksef_termin_doslania)
		self.assertFalse(faktura.ksef_termin_przekroczony)

	def test_filtry_listy_faktur(self):
		arch = self.env.ref("hfb_xmlmap_exporter.view_account_invoice_filter_ksef_nota_techniczna").arch_db
		for nazwa in ("ksef_do_doslania", "ksef_termin_dzis", "ksef_termin_przekroczony"):
			self.assertIn(nazwa, arch)
		self.assertEqual(self.env["account.move"].search_count([("ksef_termin_przekroczony", "=", True)]) >= 0, True)

	# --- tabela dni ustawowo wolnych ---
	def test_tabela_wypelniona_przy_instalacji(self):
		Dni = self.env["ksef.dzien.wolny"]
		rok = date.today().year
		self.assertTrue(Dni.search_count([("data", "=", date(rok, 12, 25)), ("zrodlo", "=", "wyliczony")]))
		self.assertTrue(Dni.search_count([("data", "=", date(rok + 2, 1, 1))]))
		self.assertEqual(Dni.search([("data", "=", date(2026, 6, 4))]).name, "Boże Ciało")

	def test_wylaczony_dzien_jest_roboczy_i_nie_wraca(self):
		"""Wyłączenie Wigilii 2026 - termin faktury z 23.12.2026 to 24.12; wyliczenie nie przywraca wpisu."""
		Dni = self.env["ksef.dzien.wolny"].sudo()
		Dni.search([("data", "=", date(2026, 12, 24))]).active = False
		self.assertEqual(self._faktura("offline24")._ksef_wylicz_termin_doslania()[0], date(2026, 12, 24))
		Dni._ksef_uzupelnij_rok(2026)
		self.assertFalse(Dni.search_count([("data", "=", date(2026, 12, 24))]))

	def test_wpis_reczny_wydluza_termin(self):
		self.env["ksef.dzien.wolny"].sudo().create({"data": date(2026, 12, 28), "name": "Dzień wolny (ustawa)"})
		self.assertEqual(self._faktura("offline24")._ksef_wylicz_termin_doslania()[0], date(2026, 12, 29))

	def test_dzien_jednokrotnie(self):
		from odoo.exceptions import ValidationError
		with self.assertRaises(ValidationError):
			self.env["ksef.dzien.wolny"].sudo().create({"data": date(2026, 12, 25), "name": "Duplikat"})

	def test_rok_bez_wpisow_uzupelniany(self):
		Dni = self.env["ksef.dzien.wolny"].sudo().with_context(active_test=False)
		Dni.search([("data", ">=", date(2031, 1, 1)), ("data", "<=", date(2031, 12, 31))]).unlink()
		self.assertIn(date(2031, 12, 24), Dni._ksef_dni_wolne([2031]))


# Dziedziczymy przygotowanie i pomocnicze metody TestTrybOffline, ale nie jego testy (nie uruchamiać ich drugi raz)
for _nazwa in [n for n in vars(TestTrybOffline) if n.startswith("test_") and n not in vars(TestTerminDoslania)]:
	setattr(TestTerminDoslania, _nazwa, None)
