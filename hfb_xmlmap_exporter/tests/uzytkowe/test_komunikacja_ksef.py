import ast
import json
import os

from odoo.tests import tagged

from ..common import KsefTestCommon, binarne


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKomunikacjaKsef(KsefTestCommon):
	"""Obsługa wyników operacji KSeF w logu komunikacji (#20)."""

	def test_restore_invoice_wynik_zapisywalny_jako_json(self):
		"""Wynik restore_invoice trafia do payload_response jako JSON - bez obiektów date."""
		sprzedaz = self.hfb_faktura()
		xml = self.hfb_xml(sprzedaz)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		log = self.env["communication.log"].sudo().create({
			"direction": "import",
			"provider_id": provider.id,
			"file_name": "faktura.xml",
			"file_data": binarne(xml),
		})

		wynik = log._execute_python_restore_invoice(None, {})

		self.assertTrue(wynik.get("success"), wynik.get("error"))
		odczyt = json.loads(json.dumps(wynik))
		zakup = self.env["account.move"].browse(odczyt["data"]["move_id"])
		self.assertEqual(odczyt["data"]["invoice_date"], zakup.invoice_date.isoformat())

	def test_mark_error_tylko_dozwolone_operacje(self):
		"""Każde mark_error(..., operation='X') w kodzie modułu używa wartości pola operation.

		Wartość spoza listy kończy przetwarzanie błędem „Wrong value for
		communication.log.operation” i gubi właściwy komunikat (np. odrzucenie faktury przez KSeF).
		"""
		dozwolone = {
			wartosc for wartosc, _etykieta in
			self.env["communication.log"]._fields["operation"].selection
		}
		katalog = os.path.join(os.path.dirname(__file__), "..", "..", "models")
		bledne = []
		for nazwa in sorted(os.listdir(katalog)):
			if not nazwa.endswith(".py"):
				continue
			sciezka = os.path.join(katalog, nazwa)
			with open(sciezka, encoding="utf-8") as plik:
				drzewo = ast.parse(plik.read(), filename=nazwa)
			for wezel in ast.walk(drzewo):
				if not (isinstance(wezel, ast.Call) and isinstance(wezel.func, ast.Attribute)
						and wezel.func.attr == "mark_error"):
					continue
				for argument in wezel.keywords:
					if (argument.arg == "operation" and isinstance(argument.value, ast.Constant)
							and argument.value.value not in dozwolone):
						bledne.append("%s:%s operation=%r" % (nazwa, wezel.lineno, argument.value.value))
		self.assertFalse(bledne, "Wartości spoza %s: %s" % (sorted(dozwolone), ", ".join(bledne)))
