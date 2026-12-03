from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_logika")
class TestRodzajKorekty(TransactionCase):
	"""Rodzaj korekty wg rodzaju faktury korygowanej."""

	def test_mapowanie(self):
		oczekiwane = {
			"VAT": "KOR",
			"ZAL": "KOR_ZAL",
			"ROZ": "KOR_ROZ",
			"KOR": "KOR",
			"KOR_ZAL": "KOR_ZAL",
			"KOR_ROZ": "KOR_ROZ",
			False: "KOR",
		}
		for rodzaj, korekta in oczekiwane.items():
			with self.subTest(rodzaj=rodzaj):
				move = self.env["account.move"].new({"ksef_rodzaj_faktury": rodzaj})
				self.assertEqual(move._get_ksef_correction_type(), korekta)
