from datetime import date, datetime, time

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_logika")
class TestFormatowanieXsd(TransactionCase):
	"""Formatowanie wartości węzła według typu bazowego XSD (xml_xsd_value_formatter.py)."""

	def _wartosc(self, typ_bazowy, wartosc):
		typ = self.env["xml.xsd.type"].new({"name": "TTest", "category": "simple", "base_type": typ_bazowy})
		wezel = self.env["xml.export.node"].new({"name": "Test", "type_id": typ})
		return self.env["xml.export.template"]._format_xsd_value(wezel, wartosc)

	def test_datetime_z_daty(self):
		"""xsd:dateTime z samą datą -> początek dnia (wcześniej NameError: brak importu time)."""
		self.assertEqual(self._wartosc("xsd:dateTime", date(2026, 12, 3)), "2026-12-03T00:00:00")

	def test_datetime_z_daty_i_czasu(self):
		self.assertEqual(self._wartosc("xsd:dateTime", datetime(2026, 12, 3, 10, 5, 0)), "2026-12-03T10:05:00")

	def test_czas(self):
		"""xsd:time z obiektem time (wcześniej NameError)."""
		self.assertEqual(self._wartosc("xsd:time", time(10, 5)), "10:05:00")
		self.assertEqual(self._wartosc("xsd:time", "10:05:00"), "10:05:00")

	def test_kwota_bez_obcinania_zer(self):
		"""xsd:decimal zachowuje zapis wartości (20.00 zostaje 20.00)."""
		self.assertEqual(self._wartosc("xsd:decimal", "20.00"), "20.00")
