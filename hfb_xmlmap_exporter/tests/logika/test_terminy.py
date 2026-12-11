from datetime import date, datetime, time

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ...models.ksef_termin_doslania import dni_robocze_po, koniec_dnia_utc, nastepny_dzien_roboczy, swieta, wielkanoc


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_logika")
class TestTerminOffline(TransactionCase):
	"""Termin dosłania faktury offline: następny dzień roboczy, 23:59:59 (strona 06)."""

	def termin(self, d):
		return self.env["communication.provider.ksef.offline"]._compute_legal_deadline(d)

	def test_dzien_powszedni(self):
		# czwartek -> piątek
		self.assertEqual(self.termin(date(2026, 11, 26)), datetime.combine(date(2026, 11, 27), time.max))

	def test_piatek_na_poniedzialek(self):
		self.assertEqual(self.termin(date(2026, 11, 27)), datetime.combine(date(2026, 11, 30), time.max))

	def test_sobota_na_poniedzialek(self):
		self.assertEqual(self.termin(date(2026, 11, 28)).date(), date(2026, 11, 30))

	def test_swieta_pomijane(self):
		"""23.12.2026 (środa) -> 24-26.12 wolne -> 28.12."""
		self.assertEqual(self.termin(date(2026, 12, 23)).date(), date(2026, 12, 28))

	def test_wielkanoc_i_swieta_ruchome(self):
		self.assertEqual(wielkanoc(2025), date(2025, 4, 20))
		self.assertEqual(wielkanoc(2026), date(2026, 4, 5))
		self.assertEqual(wielkanoc(2027), date(2027, 3, 28))
		dni = swieta(2026)
		self.assertIn(date(2026, 4, 6), dni)		# Poniedziałek Wielkanocny
		self.assertIn(date(2026, 6, 4), dni)		# Boże Ciało
		self.assertIn(date(2026, 12, 24), dni)		# Wigilia (od 2025)
		self.assertNotIn(date(2024, 12, 24), swieta(2024))

	def test_boze_cialo_i_swieta_majowe(self):
		self.assertEqual(nastepny_dzien_roboczy(date(2026, 6, 3)), date(2026, 6, 5))
		self.assertEqual(nastepny_dzien_roboczy(date(2026, 4, 30)), date(2026, 5, 4))

	def test_siedem_dni_roboczych_przyklad_z_dokumentacji(self):
		"""tryby-offline.md: awaria usunięta 2025-07-12 (sobota) - termin 7 dni roboczych upływa 2025-07-22."""
		self.assertEqual(dni_robocze_po(date(2025, 7, 12), 7), date(2025, 7, 22))

	def test_koniec_dnia_w_czasie_polskim(self):
		self.assertEqual(koniec_dnia_utc(date(2026, 12, 28)), datetime(2026, 12, 28, 22, 59, 59))	# zima UTC+1
		self.assertEqual(koniec_dnia_utc(date(2026, 7, 1)), datetime(2026, 7, 1, 21, 59, 59))		# lato UTC+2
