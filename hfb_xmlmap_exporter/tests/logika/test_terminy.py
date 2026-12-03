from datetime import date, datetime, time

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..common import znany_blad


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

	@znany_blad("termin offline nie pomija świąt")
	def test_swieta_pomijane(self):
		"""23.12.2026 (środa) -> 24-26.12 wolne -> 28.12."""
		self.assertEqual(self.termin(date(2026, 12, 23)).date(), date(2026, 12, 28))
